//! Same-backend execution tree for synchronous G7 host reentry (G7-2 / G7-3).
//!
//! One root host guest runs on the calling backend. Its `invoke` import names a
//! `u64` handle issued by `capability` from a target that was resolved *before*
//! the root guest was entered, so a callback never reads the catalog while a
//! guest frame is live.
//!
//! Every call gets a brand new `Store` and `Instance`. A host child keeps its
//! `invoke`/`query` imports, is linked with the same host linker and receives
//! its own intersected handle set in a fresh `v29-g7-host-step-input-v1`
//! wrapper, so host -> host nesting is real rather than refused. A core child
//! stays a zero-import body and receives raw `call.input`.
//!
//! Each call runs inside its own guard-owned internal subtransaction: a failed
//! child leaves no business fact behind. The child's frame row is written at
//! entry, inside that subtransaction, so a nested grandchild can reference its
//! parent; a rolled-back child takes its whole subtree with it.
//!
//! Budgets narrow down the tree and never widen: memory, table elements, input
//! and output bytes are the element-wise minimum of the parent frame and the
//! target's admitted ceiling, and fuel is a single shared pool charged by every
//! level, including failed and rolled-back children. Nesting is limited by the
//! frame depth, not by a global frame counter.
//!
//! This module writes frames through the C guard and never writes a step
//! receipt.

#[path = "entry_order.rs"]
mod entry_order;

use std::cell::Cell;
use std::collections::BTreeMap;
use std::rc::Rc;
use std::sync::atomic::{AtomicU64, Ordering};

use sha2::{Digest, Sha256};
use wasmtime::component::Linker;
use wasmtime::{Engine, Store, UpdateDeadline};

use crate::budget::{
    Budget, GuestLimiter, BYTE_CEILING, DEPTH_CEILING, FUEL_CEILING, MEMORY_CEILING, TABLE_CEILING,
};
use crate::capability::{self, Grant, Kind, Resolution};
use crate::executor;
use crate::firewall::{self, Interrupt};
use crate::pg_guard;
use crate::query_log::{self, QueryLogRecord, QueryOutcome};
use crate::runtime;
use crate::trust_chain::{HostRequest, Prepared, TargetKind};

/// Host frame ceilings, read from `host_runtime_manifest.json`.
#[derive(Clone, Copy)]
pub struct Caps {
    pub host_depth: u32,
    pub child_calls: u32,
    pub handle_count: u32,
    /// Query rows, serialized bytes and SQL milliseconds one tree may spend.
    pub query_rows: u64,
    pub query_bytes: u64,
    pub query_time_ms: u64,
}

/// What one level may spend. Both fields and the child's ceilings intersect.
#[derive(Clone, Copy)]
pub struct Limits {
    pub memory_bytes: u64,
    pub table_elements: u64,
    pub input_bytes: u64,
    pub output_bytes: u64,
}

impl Limits {
    pub fn from_budget(budget: Budget) -> Self {
        Self {
            memory_bytes: budget.memory_bytes.min(MEMORY_CEILING),
            table_elements: budget.table_elements.min(TABLE_CEILING),
            input_bytes: budget.input_bytes.min(BYTE_CEILING),
            output_bytes: budget.output_bytes.min(BYTE_CEILING),
        }
    }

    /// Parent limits intersected with a target's admitted ceilings.
    pub fn intersect(&self, budget: Budget) -> Self {
        Self {
            memory_bytes: self.memory_bytes.min(budget.memory_bytes).min(MEMORY_CEILING),
            table_elements: self.table_elements.min(budget.table_elements).min(TABLE_CEILING),
            input_bytes: self.input_bytes.min(budget.input_bytes).min(BYTE_CEILING),
            output_bytes: self.output_bytes.min(budget.output_bytes).min(BYTE_CEILING),
        }
    }
}

/// Store data for the core path and for every host level.
pub struct HostState {
    pub limiter: GuestLimiter,
    pub interrupt: Interrupt,
    pub level: Option<Level>,
}

pub fn child_entries() -> u64 {
    CHILD_ENTRIES.load(Ordering::SeqCst)
}

/// Guest-entry counter for child steps, host and core. A root that never
/// reaches a child leaves this at zero, which is part of the refusal evidence.
static CHILD_ENTRIES: AtomicU64 = AtomicU64::new(0);

pub fn domain_digest(domain: &str, body: &str) -> String {
    let mut hasher = Sha256::new();
    hasher.update(domain.as_bytes());
    hasher.update(b"\n");
    hasher.update(body.as_bytes());
    hex_of(hasher.finalize().as_slice())
}

fn hex_of(bytes: &[u8]) -> String {
    const HEX: &[u8] = b"0123456789abcdef";
    let mut out = String::with_capacity(bytes.len() * 2);
    for byte in bytes {
        out.push(HEX[(byte >> 4) as usize] as char);
        out.push(HEX[(byte & 0x0f) as usize] as char);
    }
    out
}

/// State shared by every level of one root execution tree.
pub struct Shared {
    pub root_step_id: String,
    pub backend_pid: u64,
    pub context_digest: String,
    pub snapshot_digest: String,
    pub principal: String,
    pub caps: Caps,
    remaining_fuel: Cell<u64>,
    calls: Cell<u32>,
    pending: Cell<Interrupt>,
    must_finish: Cell<bool>,
    finish_reason: Cell<&'static str>,
    total_consumed: Cell<u64>,
    query_rows: Cell<u64>,
    query_bytes: Cell<u64>,
    query_time_micros: Cell<u64>,
}

impl Shared {
    pub fn pending(&self) -> Interrupt {
        self.pending.get()
    }

    pub fn must_finish(&self) -> bool {
        self.must_finish.get()
    }

    pub fn finish_reason(&self) -> &'static str {
        self.finish_reason.get()
    }

    pub fn remaining_fuel(&self) -> u64 {
        self.remaining_fuel.get()
    }

    pub fn charge_fuel(&self, spent: u64) {
        let remaining = self.remaining_fuel.get();
        let charged = spent.min(remaining);
        if charged < spent {
            self.stop("fuel_exhausted");
        }
        self.remaining_fuel.set(remaining - charged);
        self.total_consumed
            .set(self.total_consumed.get().saturating_add(charged));
    }

    pub fn charge_level(&self, frame: &Frame, remaining: u64) {
        let previous = frame.baseline.get();
        let delta = previous.saturating_sub(remaining);
        frame.baseline.set(remaining);
        frame.charged.set(frame.charged.get().saturating_add(delta));
        let remaining = self.remaining_fuel.get();
        let charged = delta.min(remaining);
        if charged < delta {
            self.stop("fuel_exhausted");
        }
        self.remaining_fuel.set(remaining - charged);
        self.total_consumed
            .set(self.total_consumed.get().saturating_add(charged));
    }

    pub fn total_fuel(&self) -> u64 {
        self.total_consumed.get()
    }

    pub fn calls(&self) -> u32 {
        self.calls.get()
    }

    /// Remaining cumulative SQL allowance of the whole tree. Rows, bytes and
    /// microseconds are charged even when the query fails or is rolled back.
    pub fn remaining_query_rows(&self) -> u64 {
        self.caps.query_rows.saturating_sub(self.query_rows.get())
    }

    pub fn remaining_query_bytes(&self) -> u64 {
        self.caps.query_bytes.saturating_sub(self.query_bytes.get())
    }

    pub fn remaining_query_time_micros(&self) -> u64 {
        self.caps.query_time_ms.saturating_mul(1_000).saturating_sub(self.query_time_micros.get())
    }

    pub fn charge_query(&self, rows: u64, bytes: u64, micros: u64) {
        self.query_rows.set(self.query_rows.get().saturating_add(rows));
        self.query_bytes.set(self.query_bytes.get().saturating_add(bytes));
        self.query_time_micros.set(self.query_time_micros.get().saturating_add(micros));
    }

    pub fn count_call(&self) {
        self.calls.set(self.calls.get().saturating_add(1));
    }

    /// Record a pending interrupt without ever downgrading a stronger one.
    ///
    /// `Die` is a backend termination and outranks `Cancel`: once a `Die` is
    /// pending, a later `Cancel` observation must not turn it back into a
    /// recoverable-looking cancel.
    fn note_pending(&self, kind: Interrupt) {
        if kind == Interrupt::None {
            return;
        }
        match (self.pending.get(), kind) {
            (Interrupt::Die, _) => {}
            _ => self.pending.set(kind),
        }
    }

    /// Terminal refusal. The root cannot succeed once this is set, even if the
    /// guest ignores the returned typed error.
    pub fn stop(&self, reason: &'static str) {
        // Logging and final deadline checks still run after a refusal. They
        // must not replace its cause. A caught interrupt outranks even C05's
        // tree-wide fuel exhaustion; a plain error string is not an interrupt.
        let interrupt = reason == "pg_interrupt" && self.pending() != Interrupt::None;
        let fuel = reason == "fuel_exhausted" && self.finish_reason() != "pg_interrupt";
        if !self.must_finish() || interrupt || fuel {
            self.finish_reason.set(reason);
            self.must_finish.set(true);
        }
    }
}

/// One execution level: the frame row, the intersected grants and the budget a
/// single Store may spend.
pub struct Frame {
    pub step_id: String,
    pub depth: u32,
    pub context_digest: String,
    pub limits: Limits,
    pub fuel_limit: u64,
    pub baseline: Cell<u64>,
    pub charged: Cell<u64>,
    pub descendant: Cell<u64>,
    /// Per-step query sequence. It starts at zero and fails closed at 256, which
    /// is the `step_query_logs` ceiling.
    pub next_query_seq: Cell<i64>,
    grants: BTreeMap<u64, Grant>,
}

impl Frame {
}

pub struct Level {
    pub shared: Rc<Shared>,
    pub frame: Frame,
}

impl Level {
    /// Open the root tree and write its root frame before any child exists.
    pub fn open_root(
        backend_pid: u64,
        caps: Caps,
        grants: BTreeMap<u64, Grant>,
        root_budget: Budget,
        policy_id: &str,
        verified: &HostRequest,
    ) -> Result<Self, String> {
        if grants.len() > caps.handle_count as usize {
            return Err("handle_cap_exceeded".to_string());
        }
        let root_step_id = text_of(guard("SELECT pg_catalog.gen_random_uuid()::text", &[]))?;
        let snapshot = text_of(guard("SELECT pg_catalog.pg_current_snapshot()::text", &[]))?;
        // Every query log joins its root link, including reads from children.
        // Commit the verified attempt here rather than trusting a guest field
        // or reconstructing it later from mutable effect state.
        let identity = &verified.identity;
        let principal = identity.principal_scope();
        let context_digest = domain_digest(
            "v29-g7-host-execution-context-v2",
            &format!(
                "{policy_id}\n{principal}\n{backend_pid}\n{root_step_id}\n1\n{}\n{}\n{}\n{}\n{}\n{}\n{}",
                identity.run_id, identity.effect_id, identity.attempt_id, identity.attempt,
                identity.fence, verified.build_id, identity.pin_id,
            ),
        );
        let snapshot_digest = domain_digest(
            "v29-g7-host-snapshot-v1",
            &format!("{backend_pid}\n{snapshot}\nrepeatable read\n{root_step_id}"),
        );
        let shared = Rc::new(Shared {
            root_step_id,
            backend_pid,
            context_digest: context_digest.clone(),
            snapshot_digest,
            principal,
            caps,
            remaining_fuel: Cell::new(root_budget.fuel),
            calls: Cell::new(0),
            pending: Cell::new(Interrupt::None),
            must_finish: Cell::new(false),
            finish_reason: Cell::new(""),
            total_consumed: Cell::new(0),
            query_rows: Cell::new(0),
            query_bytes: Cell::new(0),
            query_time_micros: Cell::new(0),
        });
        let mut level = Self {
            shared,
            frame: Frame {
                step_id: String::new(),
                depth: 1,
                context_digest: context_digest.clone(),
                limits: Limits::from_budget(root_budget),
                fuel_limit: root_budget.fuel,
                baseline: Cell::new(root_budget.fuel),
                charged: Cell::new(0),
                descendant: Cell::new(0),
                next_query_seq: Cell::new(0),
                grants,
            },
        };
        level.frame.step_id = level.shared.root_step_id.clone();
        level.write_root_frame()?;
        Ok(level)
    }

    pub fn root_step_id(&self) -> &str {
        &self.shared.root_step_id
    }

    pub fn backend_pid(&self) -> u64 {
        self.shared.backend_pid
    }

    pub fn remaining_fuel(&self) -> u64 {
        self.shared.remaining_fuel()
    }

    pub fn charge_store(&self, remaining: u64) {
        self.shared.charge_level(&self.frame, remaining);
    }

    pub fn store_fuel(&self) -> u64 {
        self.shared
            .remaining_fuel()
            .min(
                self.frame
                    .fuel_limit
                    .saturating_sub(self.frame.charged.get().saturating_add(self.frame.descendant.get())),
            )
    }

    pub fn set_store_baseline(&self, remaining: u64) {
        self.frame.baseline.set(remaining);
    }

    pub fn total_fuel(&self) -> u64 {
        self.shared.total_fuel()
    }

    pub fn pending(&self) -> Interrupt {
        self.shared.pending()
    }

    pub fn must_finish(&self) -> bool {
        self.shared.must_finish()
    }

    pub fn finish_reason(&self) -> &'static str {
        self.shared.finish_reason()
    }

    /// Handle list this level's guest receives in its step input wrapper.
    ///
    /// Legacy host guests only inspect entry zero and require Invoke. Group
    /// by wire kind first, then by registration identity, never by opaque
    /// handle. Two qualification vectors
    /// deliberately publish a wrong field so the guest's ordinary `invoke` is
    /// exactly the attack under test: `__forged_handle` publishes a
    /// neighbouring handle that was never issued, and `__forged_op` publishes
    /// an operation the handle is not bound to.
    pub fn entries(&self) -> Vec<(u64, u8, String)> {
        let mut granted: Vec<(&Grant, u64)> = self
            .frame
            .grants
            .iter()
            .map(|(handle, grant)| (grant, *handle))
            .collect();
        granted.sort_by_key(|&(grant, _)| entry_order::EntryKey {
            kind: grant.kind().code(),
            registration_id: &grant.registration_id,
            registration_version: grant.registration_version,
            op: &grant.op,
        });
        granted
            .into_iter()
            .map(|(grant, handle)| match grant.op.as_str() {
                "__forged_handle" => (handle ^ 1, grant.kind().code(), grant.op.clone()),
                "__forged_op" => (handle, grant.kind().code(), format!("{}_x", grant.op)),
                _ => (handle, grant.kind().code(), grant.op.clone()),
            })
            .collect()
    }

    fn write_root_frame(&mut self) -> Result<(), String> {
        let depth = "1".to_string();
        let pid = self.shared.backend_pid.to_string();
        let outcome = guard(
            "INSERT INTO pgagent_wasm.step_execution_links \
             (step_execution_id, root_step_execution_id, parent_step_execution_id, depth, backend_pid, context_digest, snapshot_digest) \
             VALUES ($1::uuid, $1::uuid, NULL, $2::int, $3::int, $4, $5)",
            &[
                &self.frame.step_id,
                &depth,
                &pid,
                &self.frame.context_digest,
                &self.shared.snapshot_digest,
            ],
        );
        match outcome {
            pg_guard::Outcome::Ok(_) => Ok(()),
            pg_guard::Outcome::Interrupt { sqlstate } => {
                self.shared.note_pending(pg_guard::interrupt_of(&sqlstate));
                self.shared.stop("pg_interrupt");
                Err("pg_interrupt".to_string())
            }
            pg_guard::Outcome::PgError { .. } => {
                self.shared.stop("frame_unavailable");
                Err("frame_unavailable".to_string())
            }
            pg_guard::Outcome::Driver => {
                self.shared.stop("guard_driver_error");
                Err("guard_driver_error".to_string())
            }
        }
    }

    fn write_child_frame(
        &self,
        child_step_id: &str,
        depth: u32,
        parent_step_id: &str,
        context_digest: &str,
    ) -> Result<(), String> {
        let depth_text = depth.to_string();
        let pid = self.shared.backend_pid.to_string();
        let root = self.shared.root_step_id.clone();
        let outcome = guard(
            "INSERT INTO pgagent_wasm.step_execution_links \
             (step_execution_id, root_step_execution_id, parent_step_execution_id, depth, backend_pid, context_digest, snapshot_digest) \
             VALUES ($1::uuid, $2::uuid, $3::uuid, $4::int, $5::int, $6, $7)",
            &[
                child_step_id,
                &root,
                parent_step_id,
                &depth_text,
                &pid,
                context_digest,
                &self.shared.snapshot_digest,
            ],
        );
        match outcome {
            pg_guard::Outcome::Ok(_) => Ok(()),
            pg_guard::Outcome::Interrupt { sqlstate } => {
                self.shared.note_pending(pg_guard::interrupt_of(&sqlstate));
                self.shared.stop("pg_interrupt");
                Err("pg_interrupt".to_string())
            }
            pg_guard::Outcome::PgError { .. } => {
                self.shared.stop("frame_unavailable");
                Err("frame_unavailable".to_string())
            }
            pg_guard::Outcome::Driver => {
                self.shared.stop("guard_driver_error");
                Err("guard_driver_error".to_string())
            }
        }
    }

    /// Dispatch one `invoke` from the guest of this level.
    pub fn invoke(
        &mut self,
        engine: &Engine,
        handle: u64,
        op: &str,
        payload: &[u8],
        parent_fuel_remaining: u64,
    ) -> Result<Vec<u8>, String> {
        // Charge even a terminal early return; a later callback can never
        // reset the Store to an earlier, larger fuel balance.
        self.shared.charge_level(&self.frame, parent_fuel_remaining);
        if self.shared.must_finish() {
            return Err(self.shared.finish_reason().to_string());
        }
        if self.shared.pending() != Interrupt::None {
            return Err("pg_interrupt".to_string());
        }
        let grant = match capability::authorize(
            &self.frame.grants,
            &self.shared.principal,
            handle,
            op,
            capability::now_micros(),
            Kind::Invoke,
        ) {
            Ok(grant) => grant.clone(),
            Err(refusal) => {
                // A handle that is not in this frame's authoritative set, or a
                // call that reuses one with another op/principal/resource, is an
                // attack: it ends the root.
                self.shared.stop(refusal.code());
                return Err(refusal.code().to_string());
            }
        };
        if let Some(reason) = grant.external_reason() {
            self.shared.stop(reason);
            return Err(reason.to_string());
        }
        if self.shared.calls() >= self.shared.caps.child_calls {
            self.shared.stop("child_call_cap_exceeded");
            return Err("child_call_cap_exceeded".to_string());
        }
        if self.frame.depth >= self.shared.caps.host_depth {
            self.shared.stop("host_depth_exceeded");
            return Err("host_depth_exceeded".to_string());
        }
        if op == "__pg_error" {
            self.shared.count_call();
            return match pg_guard::exec("SELECT 1/0", &[]) {
                pg_guard::Outcome::PgError { sqlstate, .. } => {
                    Ok(format!("pg_callback_error:{sqlstate}").into_bytes())
                }
                pg_guard::Outcome::Interrupt { sqlstate } => {
                    self.shared.note_pending(pg_guard::interrupt_of(&sqlstate));
                    Err("pg_interrupt".to_string())
                }
                _ => Err("pg_callback_error".to_string()),
            };
        }
        if op == "__pg_cancel" {
            self.shared.count_call();
            let probe_step_id = match guard("SELECT pg_catalog.gen_random_uuid()::text", &[]) {
                pg_guard::Outcome::Ok(text) if !text.is_empty() => text,
                pg_guard::Outcome::Interrupt { sqlstate } => {
                    self.shared.note_pending(pg_guard::interrupt_of(&sqlstate));
                    self.shared.stop("pg_interrupt");
                    return Err("pg_interrupt".to_string());
                }
                _ => {
                    self.shared.stop("frame_unavailable");
                    return Err("frame_unavailable".to_string());
                }
            };
            let probe_context = self.frame.context_digest.clone();
            if let Err(reason) = self.write_child_frame(
                &probe_step_id,
                self.frame.depth + 1,
                &self.frame.step_id,
                &probe_context,
            ) {
                return Err(reason);
            }
            return match pg_guard::exec("SELECT pg_catalog.pg_sleep(10)", &[]) {
                pg_guard::Outcome::Interrupt { sqlstate } => {
                    self.shared.note_pending(pg_guard::interrupt_of(&sqlstate));
                    Err("pg_interrupt".to_string())
                }
                _ => Err("pg_cancel_not_observed".to_string()),
            };
        }
        if op == "__guard_depth" {
            self.shared.count_call();
            return Ok(pg_guard::depth().to_string().into_bytes());
        }
        if op == "__frame_error" {
            self.shared.count_call();
            let duplicate = self.shared.root_step_id.clone();
            let probe_context = self.frame.context_digest.clone();
            return match self.write_child_frame(&duplicate, self.frame.depth + 1, &self.frame.step_id, &probe_context)
            {
                Ok(()) => Err("frame_error_unexpected_success".to_string()),
                Err(reason) => Err(reason),
            };
        }
        if op == "__child_entries" {
            self.shared.count_call();
            return Ok(CHILD_ENTRIES.load(Ordering::SeqCst).to_string().into_bytes());
        }
        if op == "__child_trap" {
            self.shared.count_call();
            self.shared.stop("trap");
            return Err("trap".to_string());
        }
        if op == "__burn_fuel" {
            self.shared.count_call();
            let remaining = self.shared.remaining_fuel();
            self.shared.charge_fuel(remaining);
            if remaining == 0 {
                // The pool is empty and is never refilled: a repeated call is a
                // hard budget failure, not a recoverable one.
                self.shared.stop("fuel_exhausted");
                return Err("fuel_exhausted".to_string());
            }
            return Ok(b"0".to_vec());
        }
        if op == "__budget_probe" {
            self.shared.count_call();
            let ceilings = Budget {
                fuel: FUEL_CEILING,
                memory_bytes: MEMORY_CEILING,
                table_elements: TABLE_CEILING,
                input_bytes: BYTE_CEILING,
                output_bytes: BYTE_CEILING,
                depth: DEPTH_CEILING,
            };
            let next = self.frame.limits.intersect(ceilings);
            let fuel = self.shared.remaining_fuel().min(ceilings.fuel);
            return Ok(format!(
                "depth={};fuel={};in={};out={};mem={};table={}",
                self.frame.depth, fuel, next.input_bytes, next.output_bytes,
                next.memory_bytes, next.table_elements
            )
            .into_bytes());
        }
        if op == "__driver_error" {
            self.shared.count_call();
            let params = ["0", "1", "2", "3", "4", "5", "6", "7", "8"];
            return match guard("SELECT 1", &params) {
                pg_guard::Outcome::Ok(_) => Err("driver_error_unexpected_success".to_string()),
                pg_guard::Outcome::Interrupt { sqlstate } => {
                    self.shared.note_pending(pg_guard::interrupt_of(&sqlstate));
                    self.shared.stop("pg_interrupt");
                    Err("pg_interrupt".to_string())
                }
                pg_guard::Outcome::PgError { .. } => {
                    self.shared.stop("frame_unavailable");
                    Err("frame_unavailable".to_string())
                }
                pg_guard::Outcome::Driver => {
                    self.shared.stop("guard_driver_error");
                    Err("guard_driver_error".to_string())
                }
            };
        }
        if op == "__typed_error_with_write" {
            self.shared.count_call();
            match pg_guard::begin() {
                pg_guard::Outcome::Ok(_) => {}
                pg_guard::Outcome::Interrupt { sqlstate } => {
                    self.shared.note_pending(pg_guard::interrupt_of(&sqlstate));
                    return Err("pg_interrupt".to_string());
                }
                _ => {
                    self.shared.stop("child_subtransaction_failed");
                    return Err("child_subtransaction_failed".to_string());
                }
            }
            let probe_step_id = match guard("SELECT pg_catalog.gen_random_uuid()::text", &[]) {
                pg_guard::Outcome::Ok(text) if !text.is_empty() => text,
                pg_guard::Outcome::Interrupt { sqlstate } => {
                    self.shared.note_pending(pg_guard::interrupt_of(&sqlstate));
                    self.shared.stop("pg_interrupt");
                    let _ = pg_guard::rollback();
                    return Err("pg_interrupt".to_string());
                }
                _ => {
                    self.shared.stop("frame_unavailable");
                    let _ = pg_guard::rollback();
                    return Err("frame_unavailable".to_string());
                }
            };
            let probe_context = self.frame.context_digest.clone();
            if let Err(reason) = self.write_child_frame(
                &probe_step_id,
                self.frame.depth + 1,
                &self.frame.step_id,
                &probe_context,
            ) {
                let _ = pg_guard::rollback();
                return Err(reason);
            }
            match pg_guard::rollback() {
                pg_guard::Outcome::Ok(_) => {}
                pg_guard::Outcome::Interrupt { sqlstate } => {
                    self.shared.note_pending(pg_guard::interrupt_of(&sqlstate));
                    return Err("pg_interrupt".to_string());
                }
                _ => {
                    self.shared.stop("child_subtransaction_failed");
                    return Err("child_subtransaction_failed".to_string());
                }
            }
            return Ok(b"typed_child_error".to_vec());
        }

        let Plan {
            target,
            kind,
            limits,
            fuel,
        } = self.plan_child(&grant, payload)?;
        if self.shared.calls() >= self.shared.caps.child_calls {
            self.shared.stop("child_call_cap_exceeded");
            return Err("child_call_cap_exceeded".to_string());
        }
        // The child runs in its own internal subtransaction.
        match pg_guard::begin() {
            pg_guard::Outcome::Ok(_) => {}
            pg_guard::Outcome::Interrupt { sqlstate } => {
                self.shared.note_pending(pg_guard::interrupt_of(&sqlstate));
                return Err("pg_interrupt".to_string());
            }
            _ => {
                self.shared.stop("child_subtransaction_failed");
                return Err("child_subtransaction_failed".to_string());
            }
        }
        self.shared.count_call();
        let child_step_id = match guard("SELECT pg_catalog.gen_random_uuid()::text", &[]) {
            pg_guard::Outcome::Ok(text) if !text.is_empty() => text,
            pg_guard::Outcome::Interrupt { sqlstate } => {
                self.shared.note_pending(pg_guard::interrupt_of(&sqlstate));
                self.shared.stop("pg_interrupt");
                let _ = pg_guard::rollback();
                return Err("pg_interrupt".to_string());
            }
            _ => {
                self.shared.stop("frame_unavailable");
                let _ = pg_guard::rollback();
                return Err("frame_unavailable".to_string());
            }
        };
        let child_depth = self.frame.depth + 1;
        let child_context = grant.context_digest(&self.shared.root_step_id, child_depth);
        if let Err(reason) = self.write_child_frame(&child_step_id, child_depth, &self.frame.step_id, &child_context) {
            let _ = pg_guard::rollback();
            return Err(reason);
        }
        let child_grants = capability::intersect(&self.frame.grants, &grant);
        if child_grants.len() > self.shared.caps.handle_count as usize {
            let _ = pg_guard::rollback();
            self.shared.stop("handle_cap_exceeded");
            return Err("handle_cap_exceeded".to_string());
        }
        let child_level = match kind {
            TargetKind::Host => Some(Level {
                shared: Rc::clone(&self.shared),
                frame: Frame {
                    step_id: child_step_id.clone(),
                    depth: child_depth,
                    context_digest: child_context.clone(),
                    limits,
                    fuel_limit: fuel,
                    baseline: Cell::new(fuel),
                    charged: Cell::new(0),
                    descendant: Cell::new(0),
                    next_query_seq: Cell::new(0),
                    grants: child_grants,
                },
            }),
            TargetKind::Core => None,
        };
        let input = match (&child_level, kind) {
            (Some(level), TargetKind::Host) => match step_input(payload, &level.entries(), limits.input_bytes) {
                Ok(input) => input,
                Err(reason) => {
                    let _ = pg_guard::rollback();
                    self.shared.stop("child_input_too_large");
                    return Err(reason);
                }
            },
            _ => payload.to_vec(),
        };
        let run = call_child(engine, kind, &target.prepared, input, child_level, limits, fuel);
        self.frame
            .descendant
            .set(self.frame.descendant.get().saturating_add(run.subtree_consumed));
        self.shared.charge_fuel(run.fuel_consumed);
        if run.reason == "pg_interrupt" {
            let _ = pg_guard::rollback();
            // The child already recorded the kind it observed. Only fill in a
            // Cancel when nothing stronger is pending, never overwrite a Die.
            if self.shared.pending() == Interrupt::None {
                self.shared.note_pending(Interrupt::Cancel);
            }
            return Err("pg_interrupt".to_string());
        }
        let committed = run.reason == "ok";
        if !committed && run.reason != "guest_error" {
            self.shared.stop(run.reason);
        }
        let released = if committed {
            pg_guard::release()
        } else {
            // A typed child error or trap discards the child's whole subtree.
            pg_guard::rollback()
        };
        match released {
            pg_guard::Outcome::Ok(_) => {}
            pg_guard::Outcome::Interrupt { sqlstate } => {
                self.shared.note_pending(pg_guard::interrupt_of(&sqlstate));
                return Err("pg_interrupt".to_string());
            }
            _ => {
                self.shared.stop("child_subtransaction_failed");
                return Err("child_subtransaction_failed".to_string());
            }
        }
        if !committed && matches!(kind, TargetKind::Core) {
            // R03 retains a parent-side diagnostic for a typed core error.
            // A rolled-back host subtree must not recreate a frame for reads
            // whose query logs were discarded with that subtree.
            self.write_child_frame(&child_step_id, child_depth, &self.frame.step_id, &child_context)?;
        }
        match run.output {
            Some(output) if committed || run.reason == "guest_error" => Ok(output),
            _ => Err(run.reason.to_string()),
        }
    }

    /// Dispatch one `query(handle, params)` from the guest of this level.
    ///
    /// The guest names a handle and a bounded parameter payload. It never
    /// supplies SQL, a role, an isolation level or a snapshot: the statement,
    /// the execution role, the fixed search path, RLS and the caps all come
    /// from the binding behind the handle.
    ///
    /// A recoverable SQL error is returned to the guest as a typed value and
    /// the frame keeps running. A ceiling, a schema fault, an unknown or
    /// wrong-kind handle and a pending interrupt are terminal for the root.
    pub fn query(
        &mut self,
        handle: u64,
        params: &[u8],
        parent_fuel_remaining: u64,
    ) -> Result<Vec<u8>, String> {
        // Charge even a terminal early return; a later callback can never reset
        // the Store to an earlier, larger fuel balance.
        self.shared.charge_level(&self.frame, parent_fuel_remaining);
        if self.shared.must_finish() {
            return Err(self.shared.finish_reason().to_string());
        }
        if self.shared.pending() != Interrupt::None {
            return Err("pg_interrupt".to_string());
        }
        let binding = match capability::authorize(
            &self.frame.grants,
            &self.shared.principal,
            handle,
            "query_rows",
            capability::now_micros(),
            Kind::Query,
        ) {
            Ok(grant) => match grant.resolution.clone() {
                Resolution::Query(binding) => binding,
                _ => {
                    self.shared.stop("capability_kind_mismatch");
                    return Err("capability_kind_mismatch".to_string());
                }
            },
            Err(refusal) => {
                self.shared.stop(refusal.code());
                return Err(refusal.code().to_string());
            }
        };
        if binding.expired(capability::now_micros()) {
            self.shared.stop("capability_expired");
            return Err("capability_expired".to_string());
        }
        if self.shared.calls() >= self.shared.caps.child_calls {
            self.shared.stop("child_call_cap_exceeded");
            return Err("child_call_cap_exceeded".to_string());
        }
        // Per-step sequence. It starts at zero and fails closed at the
        // step_query_logs ceiling, so no log row is ever invented.
        let seq = self.frame.next_query_seq.get();
        if seq >= 256 {
            self.shared.stop("query_log_seq_exceeded");
            return Err("query_log_seq_exceeded".to_string());
        }
        self.frame.next_query_seq.set(seq + 1);
        self.shared.count_call();

        let Some(values) = query_log::decode_params(params, binding.template.params) else {
            self.shared.stop("query_params_invalid");
            return Err("query_params_invalid".to_string());
        };
        let params_commit = query_log::params_digest(&query_log::encode_params(&values));

        // Effective ceilings: the element-wise minimum of the registration, the
        // manifest and what the tree still has left. Missing allowance is a
        // refusal, never a silent narrowing.
        let remaining_rows = self.shared.remaining_query_rows();
        let remaining_bytes = self.shared.remaining_query_bytes();
        let remaining_micros = self.shared.remaining_query_time_micros();
        if remaining_rows == 0 || remaining_bytes < query_log::RESULT_HEADER_BYTES as u64 || remaining_micros == 0 {
            self.shared.stop("query_budget_exhausted");
            return Err("query_budget_exhausted".to_string());
        }
        let max_rows = binding.max_rows.min(remaining_rows as i64);
        let max_bytes = binding
            .max_bytes
            .min(remaining_bytes as i64)
            .min(self.frame.limits.output_bytes as i64);
        let timeout_micros = binding.timeout_ms.saturating_mul(1_000).min(remaining_micros as i64);
        if max_rows <= 0 || max_bytes < query_log::RESULT_HEADER_BYTES as i64 || timeout_micros <= 0 {
            self.shared.stop("query_budget_exhausted");
            return Err("query_budget_exhausted".to_string());
        }

        let approved = pg_guard::ApprovedQuery {
            sql: binding.template.sql,
            params: &values,
            role_oid: binding.role_oid,
            max_rows,
            max_bytes,
            timeout_micros,
            expect_columns: binding.template.columns,
        };
        // Measure once across both C boundaries, including result hashing and
        // log encoding. The original absolute PG deadline bounds blocking SPI.
        let started = std::time::Instant::now();
        let run = pg_guard::query(&approved);
        let charge = || {
            let micros = run.elapsed_micros.max(started.elapsed().as_micros() as u64);
            self.shared.charge_query(run.observed_rows, run.observed_bytes, micros);
            micros
        };
        let (log_outcome, result_digest, row_count, byte_count, answer) = match run.outcome {
            QueryOutcome::Ok { rows, bytes } => (
                "ok",
                Some(query_log::result_digest(&bytes)),
                Some(rows.len() as i64),
                Some(bytes.len() as i64),
                Ok(bytes),
            ),
            // A recoverable SQL error is data the parent may handle. An
            // interrupt SQLSTATE that somehow arrived on this arm is promoted
            // to the typed interrupt path below rather than handed to the guest.
            QueryOutcome::SqlError { sqlstate }
                if !pg_guard::is_interrupt_sqlstate(&sqlstate) =>
            {
                (
                    "error",
                    None,
                    None,
                    None,
                    Ok(format!("query_sql_error:{sqlstate}").into_bytes()),
                )
            }
            QueryOutcome::SqlError { sqlstate } | QueryOutcome::Interrupt { sqlstate } => {
                // Cancel and shutdown keep their own kind and are never a
                // guest-visible value. The outer layer re-raises them only after
                // every Store and Instance of this tree is gone.
                charge();
                self.shared.note_pending(pg_guard::interrupt_of(&sqlstate));
                self.shared.stop("pg_interrupt");
                return Err("pg_interrupt".to_string());
            }
            QueryOutcome::Limit { kind } => {
                self.shared.stop(kind.code());
                ("refused", None, None, None, Err(kind.code().to_string()))
            }
            QueryOutcome::Driver => {
                self.shared.stop("guard_driver_error");
                ("refused", None, None, None, Err("guard_driver_error".to_string()))
            }
        };

        // The log row is appended outside the query-local subtransaction, which
        // the guard has already undone, and inside the frame's own boundary. A
        // frame that later rolls back therefore takes its logs with it, and a
        // failed query can never leave a success row behind.
        let record = QueryLogRecord {
            step_execution_id: self.frame.step_id.clone(),
            query_seq: seq,
            query_id: binding.query_id.clone(),
            handle_digest: binding.handle_digest.clone(),
            params_digest: params_commit,
            result_digest,
            snapshot_digest: self.shared.snapshot_digest.clone(),
            row_count,
            byte_count,
            outcome: log_outcome,
        };
        let logged = append_query_log(&record, run.local_deadline);
        let elapsed = charge();
        if let Err(failure) = logged {
            let reason = match failure {
                LogFailure::Interrupt { sqlstate } => {
                    // SPI may already have consumed the backend flags. Preserve
                    // the caught kind before the linker traps out of this Store.
                    self.shared.note_pending(pg_guard::interrupt_of(&sqlstate));
                    "pg_interrupt"
                }
                LogFailure::Timeout => "query_time_exceeded",
                LogFailure::Unavailable => "query_log_unavailable",
                LogFailure::Driver => "guard_driver_error",
            };
            self.shared.stop(reason);
            return Err(self.shared.finish_reason().to_string());
        }
        // A late release still belongs to the frame, so stopping the tree
        // here rolls back the INSERT and no late value reaches the guest.
        if elapsed >= timeout_micros as u64 {
            self.shared.stop("query_time_exceeded");
            return Err(self.shared.finish_reason().to_string());
        }
        answer
    }

    /// Check depth, budget and input against this frame before a child exists.
    fn plan_child(&self, grant: &Grant, payload: &[u8]) -> Result<Plan, String> {
        let Some(Resolution::Body(target)) = Some(grant.resolution.clone()) else {
            self.shared.stop("host_target_unavailable");
            return Err("host_target_unavailable".to_string());
        };
        let kind = target.kind;
        let limits = self.frame.limits.intersect(target.prepared.budget);
        if payload.len() as u64 > limits.input_bytes {
            self.shared.stop("child_input_too_large");
            return Err("child_input_too_large".to_string());
        }
        let child_depth = self.frame.depth + 1;
        if child_depth > self.shared.caps.host_depth {
            self.shared.stop("host_depth_exceeded");
            return Err("host_depth_exceeded".to_string());
        }
        let fuel = target.prepared.budget.fuel.min(self.store_fuel());
        if fuel == 0 {
            self.shared.stop("fuel_exhausted");
            return Err("fuel_exhausted".to_string());
        }
        Ok(Plan {
            target,
            kind,
            limits,
            fuel,
        })
    }
}

struct Plan {
    target: crate::trust_chain::ChildTarget,
    kind: TargetKind,
    limits: Limits,
    fuel: u64,
}

/// Dispatch one host `invoke` through an already-resolved level.
pub fn dispatch(
    level: &mut Level,
    engine: &Engine,
    handle: u64,
    op: &str,
    payload: &[u8],
    parent_fuel_remaining: u64,
) -> Result<Vec<u8>, String> {
    level.invoke(engine, handle, op, payload, parent_fuel_remaining)
}

/// Dispatch one host `query` through an already-resolved level.
pub fn dispatch_query(
    level: &mut Level,
    handle: u64,
    params: &[u8],
    parent_fuel_remaining: u64,
) -> Result<Vec<u8>, String> {
    level.query(handle, params, parent_fuel_remaining)
}

/// Append one `step_query_logs` row through the C guard.
///
/// The insert runs in the frame's own subtransaction, never in the query-local
/// one the guard already rolled back. A failed insert is terminal: a query whose
/// evidence cannot be written must not be reported as a success.
///
/// The record travels as one internally constructed JSON parameter with
/// explicit field extraction, which keeps the statement fixed and stays inside
/// the guard's eight-parameter limit. No guest value reaches this statement.
/// Why the log append failed.
///
/// An interrupt keeps its own kind so the caller can record it as pending and
/// let the outer layer re-raise the original kind after every Store is gone.
/// Flattening it to a reason string would lose that.
enum LogFailure {
    Interrupt { sqlstate: String },
    Timeout,
    Unavailable,
    Driver,
}

fn append_query_log(record: &QueryLogRecord, deadline: i64) -> Result<(), LogFailure> {
    let document = serde_json::json!({
        "query_id": record.query_id,
        "handle_digest": record.handle_digest,
        "params_digest": record.params_digest,
        "result_digest": record.result_digest.clone().unwrap_or_default(),
        "snapshot_digest": record.snapshot_digest,
        "row_count": record.row_count.map(|value| value.to_string()).unwrap_or_default(),
        "byte_count": record.byte_count.map(|value| value.to_string()).unwrap_or_default(),
    });
    let seq = record.query_seq.to_string();
    let document_text = document.to_string();
    let params = [
        record.step_execution_id.as_str(),
        seq.as_str(),
        document_text.as_str(),
        record.outcome,
    ];
    let sql = "INSERT INTO pgagent_wasm.step_query_logs \
               (step_execution_id, query_seq, query_id, handle_digest, params_digest, \
                result_digest, snapshot_digest, row_count, byte_count, outcome) \
               VALUES ($1::uuid, $2::smallint, ($3::jsonb ->> 'query_id')::uuid, \
                       $3::jsonb ->> 'handle_digest', $3::jsonb ->> 'params_digest', \
                       NULLIF($3::jsonb ->> 'result_digest', ''), $3::jsonb ->> 'snapshot_digest', \
                       NULLIF($3::jsonb ->> 'row_count', '')::integer, \
                       NULLIF($3::jsonb ->> 'byte_count', '')::bigint, $4)";
    match pg_guard::exec_log(sql, &params, deadline).map_err(|_| LogFailure::Timeout)? {
        pg_guard::Outcome::Ok(_) => Ok(()),
        pg_guard::Outcome::Interrupt { sqlstate } => Err(LogFailure::Interrupt { sqlstate }),
        pg_guard::Outcome::PgError { .. } => Err(LogFailure::Unavailable),
        pg_guard::Outcome::Driver => Err(LogFailure::Driver),
    }
}

/// The `v29-g7-host-step-input-v1` wrapper one host level receives.
pub fn step_input(request: &[u8], entries: &[(u64, u8, String)], input_limit: u64) -> Result<Vec<u8>, String> {
    // 16-byte domain tag, big-endian u32 input length, raw child input, then
    // capability entries: u64 handle, u8 kind (1=invoke, 2=query), u16 op
    // length, op bytes. The serialized wrapper, not just raw payload, is capped.
    let request_len = u32::try_from(request.len()).map_err(|_| "child_input_too_large".to_string())?;
    let mut body = Vec::new();
    body.extend_from_slice(&domain_tag("v29-g7-host-step-input-v1"));
    body.extend_from_slice(&request_len.to_be_bytes());
    body.extend_from_slice(request);
    for (handle, kind, op) in entries {
        let op_len = u16::try_from(op.len()).map_err(|_| "child_input_too_large".to_string())?;
        body.extend_from_slice(&handle.to_be_bytes());
        body.push(*kind);
        body.extend_from_slice(&op_len.to_be_bytes());
        body.extend_from_slice(op.as_bytes());
        if body.len() as u64 > input_limit || body.len() as u64 > BYTE_CEILING {
            return Err("child_input_too_large".to_string());
        }
    }
    if body.len() as u64 > input_limit || body.len() as u64 > BYTE_CEILING {
        return Err("child_input_too_large".to_string());
    }
    Ok(body)
}

fn domain_tag(domain: &str) -> [u8; 16] {
    let mut hasher = Sha256::new();
    hasher.update(domain.as_bytes());
    let digest = hasher.finalize();
    let mut tag = [0u8; 16];
    tag.copy_from_slice(&digest[..16]);
    tag
}

fn guard(sql: &str, params: &[&str]) -> pg_guard::Outcome {
    pg_guard::exec(sql, params)
}

fn text_of(outcome: pg_guard::Outcome) -> Result<String, String> {
    match outcome {
        pg_guard::Outcome::Ok(text) if !text.is_empty() => Ok(text),
        pg_guard::Outcome::Ok(_) => Err("frame_unavailable".to_string()),
        pg_guard::Outcome::PgError { message, .. } => Err(format!("frame_unavailable: {message}")),
        pg_guard::Outcome::Interrupt { .. } => Err("pg_interrupt".to_string()),
        pg_guard::Outcome::Driver => Err("guard_driver_error".to_string()),
    }
}

/// What one child call produced, including its cost when it failed.
pub struct ChildRun {
    pub output: Option<Vec<u8>>,
    pub reason: &'static str,
    pub fuel_consumed: u64,
    pub subtree_consumed: u64,
    pub entered: u8,
}

/// Run one admitted child in a fresh Store and Instance.
///
/// A host child is instantiated with the full host linker and its own level, so
/// its `invoke` reaches the tree instead of being refused for carrying imports.
fn call_child(
    engine: &Engine,
    kind: TargetKind,
    prepared: &Prepared,
    input: Vec<u8>,
    level: Option<Level>,
    limits: Limits,
    fuel: u64,
) -> ChildRun {
    let failed = |reason: &'static str| ChildRun {
        output: None,
        reason,
        fuel_consumed: 0,
        subtree_consumed: 0,
        entered: 0,
    };
    let component = match runtime::load_component(&prepared.cwasm_digest, &prepared.cwasm) {
        Ok(component) => component,
        Err(_) => return failed("cwasm_invalid"),
    };
    match kind {
        // A core child is a zero-import body. An import means it is not the
        // library-internal callee this tree may run.
        TargetKind::Core => {
            if component.component_type().imports(engine).next().is_some() {
                return failed("child_import_refused");
            }
        }
        // A host child must be exactly the approved host surface.
        TargetKind::Host => {
            if !executor::child_surface(engine, &component, true) {
                return failed("child_surface_mismatch");
            }
        }
    }
    let mut entered = 0u8;
    let mut interrupt = Interrupt::None;
    let mut reason = "trap";
    let mut output = None;
    let mut consumed = 0u64;
    let mut subtree_consumed = 0u64;
    {
        let mut store = Store::new(
            engine,
            HostState {
                limiter: GuestLimiter::new(limits.memory_bytes, limits.table_elements),
                interrupt: Interrupt::None,
                level,
            },
        );
        if store.set_fuel(fuel).is_err() {
            return failed("trap");
        }
        store.limiter(|state| &mut state.limiter);
        store.epoch_deadline_callback(|mut ctx| {
            let kind = firewall::observe_interrupt();
            if kind != Interrupt::None {
                ctx.data_mut().interrupt = kind;
                return Ok(UpdateDeadline::Interrupt);
            }
            Ok(UpdateDeadline::Continue(1))
        });
        store.set_epoch_deadline(1);
        let mut linker = Linker::<HostState>::new(engine);
        if kind == TargetKind::Host && crate::host_import::link_host(&mut linker).is_err() {
            return failed("child_linker_failed");
        }
        match linker.instantiate(&mut store, &component) {
            Ok(instance) => {
                match instance
                    .get_typed_func::<(Vec<u8>,), (Result<Vec<u8>, String>,)>(&mut store, "step")
                {
                    Ok(func) => {
                        CHILD_ENTRIES.fetch_add(1, Ordering::SeqCst);
                        entered = 1;
                        let called = func.call(&mut store, (input,));
                        #[allow(deprecated)]
                        let _ = func.post_return(&mut store);
                        interrupt = store.data().interrupt;
                        if let Some(level) = store.data().level.as_ref() {
                            if interrupt == Interrupt::None {
                                interrupt = level.shared.pending();
                            }
                        }
                        match called {
                            Ok((Ok(bytes),)) => {
                                if bytes.len() as u64 > limits.output_bytes {
                                    reason = "output_too_large";
                                } else {
                                    reason = "ok";
                                    output = Some(bytes);
                                }
                            }
                            Ok((Err(guest),)) => {
                                if guest.len() as u64 > limits.output_bytes {
                                    reason = "output_too_large";
                                    output = None;
                                } else {
                                    reason = "guest_error";
                                    output = Some(guest.into_bytes());
                                }
                            }
                            Err(err) => {
                                let pending = firewall::observe_interrupt();
                                if pending != Interrupt::None {
                                    interrupt = pending;
                                } else {
                                    reason = firewall::classify_trap(&err);
                                }
                            }
                        }
                        if interrupt == Interrupt::None {
                            if let Some(level) = store.data().level.as_ref() {
                                if level.shared.must_finish() {
                                    reason = level.shared.finish_reason();
                                    output = None;
                                }
                            }
                        }
                    }
                    Err(_) => reason = "unknown_export",
                }
            }
            // An instantiation failure is still a closed, terminal answer: a
            // child whose own minimum memory or table does not fit the
            // intersected budget never runs.
            Err(err) => reason = firewall::classify_trap(&err),
        }
        consumed = if let Some(level) = store.data().level.as_ref() {
            // The Store may have been deliberately capped to the shared pool
            // after a callback. Only the tail since that baseline is uncharged;
            // the grandchild's fuel was already charged by its own Level.
            level.frame.baseline.get().saturating_sub(store.get_fuel().unwrap_or(0))
        } else {
            fuel.saturating_sub(store.get_fuel().unwrap_or(0))
        };
        subtree_consumed = if let Some(level) = store.data().level.as_ref() {
            level.frame.charged.get().saturating_add(consumed).saturating_add(level.frame.descendant.get())
        } else {
            consumed
        };
    }
    if interrupt != Interrupt::None {
        return ChildRun {
            output: None,
            reason: "pg_interrupt",
            fuel_consumed: consumed,
            subtree_consumed,
            entered,
        };
    }
    ChildRun {
        output,
        reason,
        fuel_consumed: consumed,
        subtree_consumed,
        entered,
    }
}
