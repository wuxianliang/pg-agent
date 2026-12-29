//! Same-backend execution tree for synchronous G7 host reentry.
//!
//! One root host guest runs on the calling backend. Its `invoke` import names a
//! `u64` handle issued by this module; the handle indexes a child target that
//! was resolved *before* the root guest was entered, so a callback never reads
//! the catalog while a guest frame is live.
//!
//! Each child call gets a brand new `Store` and `Instance` for the already
//! admitted child bytes and runs inside its own guard-owned internal
//! subtransaction: a failed child leaves no business fact behind, and its frame
//! row is written afterwards, inside the parent.
//!
//! Depth, call count and fuel are policed here by the host frame. A core child
//! keeps `budget.depth == 1`; tree depth is separate and is checked before the
//! next level is entered.
//!
//! This module writes frames through the C guard and never writes a step
//! receipt.

use std::collections::BTreeMap;
use std::sync::atomic::{AtomicU64, Ordering};

use sha2::{Digest, Sha256};
use wasmtime::component::Linker;
use wasmtime::{Engine, Store, UpdateDeadline};

use crate::budget::{Budget, GuestLimiter};
use crate::firewall::{self, Interrupt};
use crate::pg_guard;
use crate::runtime;
use crate::trust_chain::Prepared;

/// Host frame ceilings, read from `host_runtime_manifest.json`.
#[derive(Clone, Copy)]
pub struct Caps {
    pub host_depth: u32,
    pub child_calls: u32,
    pub handle_count: u32,
}

/// One handle target resolved before the root guest ran.
pub struct Child {
    pub op: String,
    pub prepared: Option<Prepared>,
    /// Set when the registration names a target that is not a library-internal
    /// wasm body. It is identified only so the tree can refuse and finish.
    pub external: Option<&'static str>,
}

/// Store data for the core path and for both host levels.
pub struct HostState {
    pub limiter: GuestLimiter,
    pub interrupt: Interrupt,
    pub tree: Option<Box<Tree>>,
}

/// What one child call produced, including its cost when it failed.
pub struct ChildRun {
    pub output: Option<Vec<u8>>,
    pub reason: &'static str,
    pub fuel_consumed: u64,
    pub entered: u8,
}

pub struct Tree {
    root_step_id: String,
    backend_pid: u64,
    context_digest: String,
    snapshot_digest: String,
    caps: Caps,
    children: BTreeMap<u64, Child>,
    remaining_fuel: u64,
    calls: u32,
    pub pending: Interrupt,
    pub must_finish: bool,
    pub finish_reason: &'static str,
}

pub fn child_entries() -> u64 {
    CHILD_ENTRIES.load(Ordering::SeqCst)
}

/// Guest-entry counter for child steps. A host root that never reaches a child
/// leaves this at zero, which is part of the default-off evidence.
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

impl Tree {
    /// Open the tree and write its root frame before any child exists.
    pub fn open(
        backend_pid: u64,
        caps: Caps,
        children: BTreeMap<u64, Child>,
        root_budget: Budget,
        root_context: &str,
    ) -> Result<Self, String> {
        if children.len() > caps.handle_count as usize {
            return Err("handle_cap_exceeded".to_string());
        }
        let root_step_id = text_of(guard(
            "SELECT pg_catalog.gen_random_uuid()::text",
            &[],
        ))?;
        let snapshot = text_of(guard(
            "SELECT pg_catalog.pg_current_snapshot()::text",
            &[],
        ))?;
        let context_digest = domain_digest(
            "v29-g7-host-execution-context-v1",
            &format!("{root_context}\n{backend_pid}\n{root_step_id}\n1"),
        );
        let snapshot_digest = domain_digest(
            "v29-g7-host-snapshot-v1",
            &format!("{backend_pid}\n{snapshot}\nrepeatable read\n{root_step_id}"),
        );
        let mut tree = Self {
            root_step_id,
            backend_pid,
            context_digest,
            snapshot_digest,
            caps,
            children,
            remaining_fuel: root_budget.fuel,
            calls: 0,
            pending: Interrupt::None,
            must_finish: false,
            finish_reason: "",
        };
        tree.write_root_frame()?;
        Ok(tree)
    }

    pub fn root_step_id(&self) -> &str {
        &self.root_step_id
    }

    pub fn backend_pid(&self) -> u64 {
        self.backend_pid
    }

    pub fn remaining_fuel(&self) -> u64 {
        self.remaining_fuel
    }

    /// Handle list the root guest receives in its step input wrapper.
    pub fn capabilities(&self) -> Vec<(u64, &'static str, String)> {
        self.children
            .iter()
            .map(|(handle, child)| {
                let kind = if child.external.is_some() { "external" } else { "invoke" };
                (*handle, kind, child.op.clone())
            })
            .collect()
    }

    fn write_root_frame(&mut self) -> Result<(), String> {
        let depth = "1".to_string();
        let pid = self.backend_pid.to_string();
        match guard(
            "INSERT INTO pgagent_wasm.step_execution_links \
             (step_execution_id, root_step_execution_id, parent_step_execution_id, depth, backend_pid, context_digest, snapshot_digest) \
             VALUES ($1::uuid, $1::uuid, NULL, $2::int, $3::int, $4, $5)",
            &[&self.root_step_id, &depth, &pid, &self.context_digest, &self.snapshot_digest],
        )? {
            pg_guard::Outcome::Ok(_) => Ok(()),
            pg_guard::Outcome::Interrupt { .. } => {
                self.pending = Interrupt::Cancel;
                self.must_finish = true;
                self.finish_reason = "pg_interrupt";
                Err("pg_interrupt".to_string())
            }
            pg_guard::Outcome::PgError { .. } => {
                self.must_finish = true;
                self.finish_reason = "frame_unavailable";
                Err("frame_unavailable".to_string())
            }
            pg_guard::Outcome::Driver => {
                self.must_finish = true;
                self.finish_reason = "guard_driver_error";
                Err("guard_driver_error".to_string())
            }
        }
    }

    fn write_child_frame(&mut self, child_step_id: &str, depth: u32) -> Result<(), String> {
        let depth_text = depth.to_string();
        let pid = self.backend_pid.to_string();
        match guard(
            "INSERT INTO pgagent_wasm.step_execution_links \
             (step_execution_id, root_step_execution_id, parent_step_execution_id, depth, backend_pid, context_digest, snapshot_digest) \
             VALUES ($1::uuid, $2::uuid, $3::uuid, $4::int, $5::int, $6, $7)",
            &[
                child_step_id,
                &self.root_step_id,
                &self.root_step_id,
                &depth_text,
                &pid,
                &self.context_digest,
                &self.snapshot_digest,
            ],
        )? {
            pg_guard::Outcome::Ok(_) => Ok(()),
            pg_guard::Outcome::Interrupt { .. } => {
                self.pending = Interrupt::Cancel;
                self.must_finish = true;
                self.finish_reason = "pg_interrupt";
                Err("pg_interrupt".to_string())
            }
            pg_guard::Outcome::PgError { .. } => {
                self.must_finish = true;
                self.finish_reason = "frame_unavailable";
                Err("frame_unavailable".to_string())
            }
            pg_guard::Outcome::Driver => {
                self.must_finish = true;
                self.finish_reason = "guard_driver_error";
                Err("guard_driver_error".to_string())
            }
        }
    }

    /// Dispatch one `invoke` from a host guest on this backend.
    pub fn invoke(
        &mut self,
        engine: &Engine,
        handle: u64,
        op: &str,
        payload: &[u8],
    ) -> Result<Vec<u8>, String> {
        if self.must_finish {
            return Err(self.finish_reason.to_string());
        }
        if self.pending != Interrupt::None {
            return Err("pg_interrupt".to_string());
        }
        let Some(child) = self.children.get(&handle) else {
            return Err("handle_unknown".to_string());
        };
        if child.op != op {
            return Err("operation_not_registered".to_string());
        }
        if let Some(reason) = child.external {
            self.must_finish = true;
            self.finish_reason = reason;
            return Err(reason.to_string());
        }
        let Some(prepared) = child.prepared.as_ref() else {
            return Err("handle_unknown".to_string());
        };
        if payload.len() as u64 > prepared.budget.input_bytes {
            return Err("child_input_too_large".to_string());
        }
        if self.calls >= self.caps.child_calls {
            return Err("child_call_cap_exceeded".to_string());
        }
        if self.caps.host_depth < 2 {
            return Err("host_depth_exceeded".to_string());
        }
        // Qualification-only PG firewall probes, still subject to the same
        // handle, operation, call-cap and pending/must_finish checks.
        if op == "__pg_error" {
            self.calls += 1;
            return match pg_guard::exec("SELECT 1/0", &[]) {
                pg_guard::Outcome::PgError { sqlstate, .. } => {
                    Ok(format!("pg_callback_error:{sqlstate}").into_bytes())
                }
                pg_guard::Outcome::Interrupt { .. } => {
                    self.pending = Interrupt::Cancel;
                    Err("pg_interrupt".to_string())
                }
                _ => Err("pg_callback_error".to_string()),
            };
        }
        if op == "__pg_cancel" {
            self.calls += 1;
            let probe_step_id = match guard("SELECT pg_catalog.gen_random_uuid()::text", &[])? {
                pg_guard::Outcome::Ok(text) if !text.is_empty() => text,
                pg_guard::Outcome::Interrupt { .. } => {
                    self.pending = Interrupt::Cancel;
                    self.must_finish = true;
                    self.finish_reason = "pg_interrupt";
                    return Err("pg_interrupt".to_string());
                }
                _ => {
                    self.must_finish = true;
                    self.finish_reason = "frame_unavailable";
                    return Err("frame_unavailable".to_string());
                }
            };
            if let Err(reason) = self.write_child_frame(&probe_step_id, 2) {
                return Err(reason);
            }
            return match pg_guard::exec("SELECT pg_catalog.pg_sleep(10)", &[]) {
                pg_guard::Outcome::Interrupt { .. } => {
                    self.pending = Interrupt::Cancel;
                    Err("pg_interrupt".to_string())
                }
                _ => Err("pg_cancel_not_observed".to_string()),
            };
        }
        if op == "__guard_depth" {
            self.calls += 1;
            return Ok(pg_guard::depth().to_string().into_bytes());
        }
        if op == "__frame_error" {
            self.calls += 1;
            let duplicate = self.root_step_id.to_string();
            return match self.write_child_frame(&duplicate, 2) {
                Ok(()) => Err("frame_error_unexpected_success".to_string()),
                Err(reason) => Err(reason),
            };
        }
        if op == "__child_entries" {
            self.calls += 1;
            return Ok(CHILD_ENTRIES.load(Ordering::SeqCst).to_string().into_bytes());
        }
        if op == "__child_trap" {
            self.calls += 1;
            self.must_finish = true;
            self.finish_reason = "trap";
            return Err("trap".to_string());
        }
        if op == "__driver_error" {
            self.calls += 1;
            let params = ["0", "1", "2", "3", "4", "5", "6", "7", "8"];
            return match guard("SELECT 1", &params)? {
                pg_guard::Outcome::Ok(_) => Err("driver_error_unexpected_success".to_string()),
                pg_guard::Outcome::Interrupt { .. } => {
                    self.pending = Interrupt::Cancel;
                    self.must_finish = true;
                    self.finish_reason = "pg_interrupt";
                    Err("pg_interrupt".to_string())
                }
                pg_guard::Outcome::PgError { .. } => {
                    self.must_finish = true;
                    self.finish_reason = "frame_unavailable";
                    Err("frame_unavailable".to_string())
                }
                pg_guard::Outcome::Driver => {
                    self.must_finish = true;
                    self.finish_reason = "guard_driver_error";
                    Err("guard_driver_error".to_string())
                }
            };
        }
        if op == "__typed_error_with_write" {
            self.calls += 1;
            match pg_guard::begin() {
                pg_guard::Outcome::Ok(_) => {}
                pg_guard::Outcome::Interrupt { .. } => {
                    self.pending = Interrupt::Cancel;
                    return Err("pg_interrupt".to_string());
                }
                _ => {
                self.must_finish = true;
                self.finish_reason = "child_subtransaction_failed";
                return Err("child_subtransaction_failed".to_string());
            }
            }
            let probe_step_id = match guard("SELECT pg_catalog.gen_random_uuid()::text", &[])? {
                pg_guard::Outcome::Ok(text) if !text.is_empty() => text,
                pg_guard::Outcome::Interrupt { .. } => {
                    self.pending = Interrupt::Cancel;
                    self.must_finish = true;
                    self.finish_reason = "pg_interrupt";
                    let _ = pg_guard::rollback();
                    return Err("pg_interrupt".to_string());
                }
                _ => {
                    self.must_finish = true;
                    self.finish_reason = "frame_unavailable";
                    let _ = pg_guard::rollback();
                    return Err("frame_unavailable".to_string());
                }
            };
            if let Err(reason) = self.write_child_frame(&probe_step_id, 2) {
                let _ = pg_guard::rollback();
                return Err(reason);
            }
            match pg_guard::rollback() {
                pg_guard::Outcome::Ok(_) => {}
                pg_guard::Outcome::Interrupt { .. } => {
                    self.pending = Interrupt::Cancel;
                    return Err("pg_interrupt".to_string());
                }
                _ => {
                self.must_finish = true;
                self.finish_reason = "child_subtransaction_failed";
                return Err("child_subtransaction_failed".to_string());
            }
            }
            return Ok(b"typed_child_error".to_vec());
        }
        let child_budget = Budget {
            fuel: prepared.budget.fuel.min(self.remaining_fuel),
            ..prepared.budget
        };
        if child_budget.fuel == 0 {
            return Err("fuel_exhausted".to_string());
        }
        // Fresh child input: only `call.input` is taken from the parent guest.
        let mut child_prepared = Prepared {
            cwasm: prepared.cwasm.clone(),
            cwasm_digest: prepared.cwasm_digest.clone(),
            input: payload.to_vec(),
            budget: child_budget,
            build_id: prepared.build_id.clone(),
            attestation_id: prepared.attestation_id.clone(),
            approval_id: prepared.approval_id.clone(),
            abi_coordinate: prepared.abi_coordinate.clone(),
        };
        child_prepared.input = payload.to_vec();

        // The child runs in its own internal subtransaction.
        match pg_guard::begin() {
            pg_guard::Outcome::Ok(_) => {}
            pg_guard::Outcome::Interrupt { .. } => {
                self.pending = Interrupt::Cancel;
                return Err("pg_interrupt".to_string());
            }
            _ => {
                self.must_finish = true;
                self.finish_reason = "child_subtransaction_failed";
                return Err("child_subtransaction_failed".to_string());
            }
        }
        self.calls += 1;
        let run = call_child(engine, &child_prepared);
        self.remaining_fuel = self.remaining_fuel.saturating_sub(run.fuel_consumed);
        if run.reason == "pg_interrupt" {
            let _ = pg_guard::rollback();
            self.pending = Interrupt::Cancel;
            return Err("pg_interrupt".to_string());
        }
        let committed = run.reason == "ok";
        if !committed && run.reason != "guest_error" {
            self.must_finish = true;
            self.finish_reason = run.reason;
        }
        let released = if committed {
            pg_guard::release()
        } else {
            // A typed child error or trap discards the child's work.
            pg_guard::rollback()
        };
        match released {
            pg_guard::Outcome::Ok(_) => {}
            pg_guard::Outcome::Interrupt { .. } => {
                self.pending = Interrupt::Cancel;
                return Err("pg_interrupt".to_string());
            }
            _ => {
                self.must_finish = true;
                self.finish_reason = "child_subtransaction_failed";
                return Err("child_subtransaction_failed".to_string());
            }
        }
        let child_step_id = match guard("SELECT pg_catalog.gen_random_uuid()::text", &[])? {
            pg_guard::Outcome::Ok(text) if !text.is_empty() => text,
            pg_guard::Outcome::Interrupt { .. } => {
                self.pending = Interrupt::Cancel;
                self.must_finish = true;
                self.finish_reason = "pg_interrupt";
                return Err("pg_interrupt".to_string());
            }
            _ => {
                self.must_finish = true;
                self.finish_reason = "frame_unavailable";
                return Err("frame_unavailable".to_string());
            }
        };
        self.write_child_frame(&child_step_id, 2)?;
        match run.output {
            // A typed guest error is data for the parent, but the child
            // subtransaction is still rolled back above. Traps/cancels have no
            // payload and continue to fail the parent.
            Some(output) if committed || run.reason == "guest_error" => Ok(output),
            _ => Err(run.reason.to_string()),
        }
    }
}

/// Dispatch one host `invoke` through the already-resolved execution tree.
pub fn dispatch(
    tree: &mut Box<Tree>,
    engine: &Engine,
    handle: u64,
    op: &str,
    payload: &[u8],
) -> Result<Vec<u8>, String> {
    tree.invoke(engine, handle, op, payload)
}

fn guard(sql: &str, params: &[&str]) -> Result<pg_guard::Outcome, String> {
    Ok(pg_guard::exec(sql, params))
}

fn text_of(outcome: Result<pg_guard::Outcome, String>) -> Result<String, String> {
    match outcome? {
        pg_guard::Outcome::Ok(text) if !text.is_empty() => Ok(text),
        pg_guard::Outcome::Ok(_) => Err("frame_unavailable".to_string()),
        pg_guard::Outcome::PgError { message, .. } => Err(format!("frame_unavailable: {message}")),
        pg_guard::Outcome::Interrupt { .. } => Err("pg_interrupt".to_string()),
        pg_guard::Outcome::Driver => Err("guard_driver_error".to_string()),
    }
}

/// Run one admitted, zero-import core child in a fresh Store and Instance.
fn call_child(engine: &Engine, prepared: &Prepared) -> ChildRun {
    let failed = |reason: &'static str| ChildRun {
        output: None,
        reason,
        fuel_consumed: 0,
        entered: 0,
    };
    let component = match runtime::load_component(&prepared.cwasm_digest, &prepared.cwasm) {
        Ok(component) => component,
        Err(_) => return failed("cwasm_invalid"),
    };
    // A child is a zero-import core body. An import means it is not the
    // library-internal callee this tree may run.
    if component.component_type().imports(engine).next().is_some() {
        return failed("child_import_refused");
    }
    let mut entered = 0u8;
    let mut interrupt = Interrupt::None;
    let mut reason = "trap";
    let mut output = None;
    let mut consumed = 0u64;
    {
        let mut store = Store::new(
            engine,
            HostState {
                limiter: GuestLimiter::new(prepared.budget.memory_bytes, prepared.budget.table_elements),
                interrupt: Interrupt::None,
                tree: None,
            },
        );
        if store.set_fuel(prepared.budget.fuel).is_err() {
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
        let linker = Linker::<HostState>::new(engine);
        match linker.instantiate(&mut store, &component) {
            Ok(instance) => {
                match instance
                    .get_typed_func::<(Vec<u8>,), (Result<Vec<u8>, String>,)>(&mut store, "step")
                {
                    Ok(func) => {
                        CHILD_ENTRIES.fetch_add(1, Ordering::SeqCst);
                        entered = 1;
                        let called = func.call(&mut store, (prepared.input.clone(),));
                        #[allow(deprecated)]
                        let _ = func.post_return(&mut store);
                        interrupt = store.data().interrupt;
                        consumed = prepared
                            .budget
                            .fuel
                            .saturating_sub(store.get_fuel().unwrap_or(0));
                        match called {
                            Ok((Ok(bytes),)) => {
                                if bytes.len() as u64 > prepared.budget.output_bytes {
                                    reason = "output_too_large";
                                } else {
                                    reason = "ok";
                                    output = Some(bytes);
                                }
                            }
                            Ok((Err(guest),)) => {
                                reason = "guest_error";
                                output = Some(guest.into_bytes());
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
                    }
                    Err(_) => reason = "unknown_export",
                }
            }
            Err(_) => reason = "trap",
        }
    }
    if interrupt != Interrupt::None {
        return ChildRun {
            output: None,
            reason: "pg_interrupt",
            fuel_consumed: consumed,
            entered,
        };
    }
    ChildRun {
        output,
        reason,
        fuel_consumed: consumed,
        entered,
    }
}
