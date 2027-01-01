//! K0.4 synchronous native policy runner. No WASI, I/O capabilities, or decision authority.
use sha2::{Digest, Sha256};
use std::{
    sync::mpsc,
    thread,
    time::{Duration, Instant},
};
use wasmtime::{
    Config, Engine, Error, ResourceLimiter, Store, Trap,
    component::{Component, Linker, types::ComponentItem},
};

wasmtime::component::bindgen!({ path: "v30/contracts/wit/harness.wit", world: "agent" });
use exports::pgagent::harness::policy;
mod frame;

const POLICY: &str = "pgagent:harness/policy@0.1.0";
const ABI: &[u8] = include_bytes!(env!("V30_K04_ABI"));
const COMPONENT_MAGIC: &[u8] = b"\0asm\x0d\0\x01\0";

#[derive(Clone, Copy)]
pub struct Profile {
    component_bytes: usize,
    input_bytes: usize,
    state_bytes: usize,
    output_bytes: usize,
    fuel: u64,
    wall_ms: u64,
    memory_bytes: usize,
    memories: usize,
    table_elements: usize,
    tables: usize,
    instances: usize,
    wasm_stack: usize,
    thread_stack: usize,
}
impl Profile {
    pub fn parse(bytes: &[u8]) -> Result<Self, &'static str> {
        if bytes.len() > 4096 {
            return Err("PROFILE_INVALID");
        }
        let root: serde_json::Value =
            serde_json::from_slice(bytes).map_err(|_| "PROFILE_INVALID")?;
        // Profiles are canonical compact JSON (optionally one final LF). Re-serialization
        // also rejects duplicate keys, which plain JSON object parsing would silently drop.
        let raw = bytes.strip_suffix(b"\n").unwrap_or(bytes);
        if serde_json::to_vec(&root).map_err(|_| "PROFILE_INVALID")? != raw {
            return Err("PROFILE_INVALID");
        }
        let o = root.as_object().ok_or("PROFILE_INVALID")?;
        if o.len() != 14
            || o.get("schema").and_then(|v| v.as_str()) != Some("v30-k0-4-host-profile-v1")
        {
            return Err("PROFILE_INVALID");
        }
        let get = |k| {
            o.get(k)
                .and_then(|v| v.as_u64())
                .filter(|n| *n != 0)
                .ok_or("PROFILE_INVALID")
        };
        let usize_at = |k| usize::try_from(get(k)?).map_err(|_| "PROFILE_INVALID");
        let p = Self {
            component_bytes: usize_at("component_bytes")?,
            input_bytes: usize_at("input_bytes")?,
            state_bytes: usize_at("state_bytes")?,
            output_bytes: usize_at("output_bytes")?,
            fuel: get("fuel")?,
            wall_ms: get("wall_ms")?,
            memory_bytes: usize_at("memory_bytes")?,
            memories: usize_at("memories")?,
            table_elements: usize_at("table_elements")?,
            tables: usize_at("tables")?,
            instances: usize_at("instances")?,
            wasm_stack: usize_at("wasm_stack")?,
            thread_stack: usize_at("thread_stack")?,
        };
        if !(8..=1_048_576).contains(&p.component_bytes)
            || p.input_bytes > frame::MAX_INPUT
            || p.state_bytes > frame::MAX_STATE
            || p.output_bytes > frame::MAX_STATE + 52
            || p.memory_bytes > 64 << 20
            || p.memories != 1
            || p.tables > 16
            || p.table_elements > 65536
            || p.instances > 32
            || p.wall_ms > 10000
            || p.wasm_stack > 1 << 20
            || p.thread_stack > 8 << 20
            || p.thread_stack < p.wasm_stack + (1 << 20)
        {
            return Err("PROFILE_INVALID");
        }
        Ok(p)
    }
}

#[derive(Debug, Default)]
pub struct Surface {
    pub imports: Vec<String>,
    pub exports: Vec<String>,
    pub policy_members: Vec<String>,
}
#[derive(Debug)]
pub struct AdmissionError {
    pub code: &'static str,
    pub surface: Surface,
}

pub struct Loaded {
    engine: Engine,
    pre: AgentPre<Quota>,
    limits: Profile,
    artifact: [u8; 32],
    healthy: bool,
    pub surface: Surface,
}

pub fn load(bytes: &[u8], expected: [u8; 32], limits: Profile) -> Result<Loaded, AdmissionError> {
    let simple = |code| AdmissionError {
        code,
        surface: Surface::default(),
    };
    if bytes.len() > limits.component_bytes {
        return Err(simple("ARTIFACT_SIZE"));
    }
    if !bytes.starts_with(COMPONENT_MAGIC) {
        return Err(simple("COMPONENT_INVALID"));
    }
    let artifact: [u8; 32] = Sha256::digest(bytes).into();
    if artifact != expected {
        return Err(simple("ARTIFACT_DIGEST"));
    }
    let mut config = Config::new();
    config
        .wasm_component_model(true)
        .concurrency_support(false)
        .wasm_component_model_async(false)
        .wasm_component_model_more_async_builtins(false)
        .wasm_component_model_async_stackful(false)
        .wasm_component_model_threading(false)
        .wasm_multi_memory(false)
        .wasm_memory64(false)
        .consume_fuel(true)
        .epoch_interruption(true)
        .memory_init_cow(false)
        .max_wasm_stack(limits.wasm_stack);
    // `threads` is absent from the pinned compile-time features (default validator disables it).
    let engine = Engine::new(&config).map_err(|_| simple("ENGINE_SETUP"))?;
    let component = Component::new(&engine, bytes).map_err(|_| simple("COMPONENT_INVALID"))?;
    let ty = component.component_type();
    let mut surface = Surface {
        imports: ty.imports(&engine).map(|(n, _)| n.to_owned()).collect(),
        exports: ty.exports(&engine).map(|(n, _)| n.to_owned()).collect(),
        policy_members: Vec::new(),
    };
    surface.imports.sort();
    surface.exports.sort();
    if !surface.imports.is_empty() {
        return Err(AdmissionError {
            code: "IMPORTS_FORBIDDEN",
            surface,
        });
    }
    if surface.exports.as_slice() != [POLICY] {
        return Err(AdmissionError {
            code: "EXPORT_SET",
            surface,
        });
    }
    let Some(actual) = ty.get_export(&engine, POLICY) else {
        return Err(AdmissionError {
            code: "EXPORT_SET",
            surface,
        });
    };
    let ComponentItem::ComponentInstance(actual) = actual.ty else {
        return Err(AdmissionError {
            code: "ABI_MISMATCH",
            surface,
        });
    };
    let actual: std::collections::BTreeMap<_, _> =
        actual.exports(&engine).map(|(n, e)| (n, e.ty)).collect();
    surface.policy_members = actual.keys().map(|n| (*n).to_owned()).collect();
    let reference = Component::new(&engine, ABI).map_err(|_| simple("REFERENCE_ABI"))?;
    let reference_ty = reference.component_type();
    let Some(ComponentItem::ComponentInstance(reference)) =
        reference_ty.get_export(&engine, POLICY).map(|x| x.ty)
    else {
        return Err(simple("REFERENCE_ABI"));
    };
    if reference.exports(&engine).len() != actual.len()
        || reference
            .exports(&engine)
            .any(|(n, e)| !actual.get(n).is_some_and(|a| equiv(a, &e.ty)))
    {
        return Err(AdmissionError {
            code: "ABI_MISMATCH",
            surface,
        });
    }
    let linker = Linker::new(&engine);
    let pre = match linker.instantiate_pre(&component).and_then(AgentPre::new) {
        Ok(value) => value,
        Err(_) => {
            return Err(AdmissionError {
                code: "ABI_MISMATCH",
                surface,
            });
        }
    };
    Ok(Loaded {
        engine,
        pre,
        limits,
        artifact,
        healthy: true,
        surface,
    })
}

fn equiv(a: &ComponentItem, b: &ComponentItem) -> bool {
    match (a, b) {
        (ComponentItem::Type(x), ComponentItem::Type(y)) => x == y,
        (ComponentItem::ComponentFunc(x), ComponentItem::ComponentFunc(y)) => {
            x.params().eq(y.params()) && x.results().eq(y.results())
        }
        _ => false,
    }
}

struct Quota {
    limits: Profile,
    denied: Option<&'static str>,
    peak_memory_requested: usize,
}
impl ResourceLimiter for Quota {
    fn memory_growing(
        &mut self,
        _: usize,
        desired: usize,
        _: Option<usize>,
    ) -> wasmtime::Result<bool> {
        self.peak_memory_requested = self.peak_memory_requested.max(desired);
        if desired > self.limits.memory_bytes {
            self.denied = Some("MEMORY_LIMIT");
            return Err(Error::msg("policy memory budget"));
        }
        Ok(true)
    }
    fn table_growing(
        &mut self,
        _: usize,
        desired: usize,
        _: Option<usize>,
    ) -> wasmtime::Result<bool> {
        if desired > self.limits.table_elements {
            self.denied = Some("TABLE_LIMIT");
            return Err(Error::msg("policy table budget"));
        }
        Ok(true)
    }
    fn instances(&self) -> usize {
        self.limits.instances
    }
    fn tables(&self) -> usize {
        self.limits.tables
    }
    fn memories(&self) -> usize {
        self.limits.memories
    }
}

#[derive(Debug)]
pub enum Outcome {
    Selection(policy::Selection),
    PolicyFault(policy::Fault),
    Refusal(&'static str),
    Trap(&'static str),
}
#[derive(Debug)]
pub struct Decision {
    pub outcome: Outcome,
    pub stage: &'static str,
    pub fuel_used: Option<u64>,
    pub call_started: bool,
    pub watchdog_expired: bool,
    pub typed_interrupt: bool,
    pub memory_requested: usize,
    pub elapsed_us: u128,
}
impl Decision {
    fn refusal(code: &'static str, stage: &'static str) -> Self {
        Self {
            outcome: Outcome::Refusal(code),
            stage,
            fuel_used: None,
            call_started: false,
            watchdog_expired: false,
            typed_interrupt: false,
            memory_requested: 0,
            elapsed_us: 0,
        }
    }
}

impl Loaded {
    pub fn decide(&mut self, bytes: &[u8], expected: &[u8]) -> Decision {
        if bytes.len() > self.limits.input_bytes {
            return Decision::refusal("FRAME_TOO_LARGE", "input");
        }
        match frame::verify(bytes, expected, &self.artifact) {
            Ok(input) => self.decide_typed(input),
            Err(code) => Decision::refusal(code, "input"),
        }
    }

    // With the test driver built as its own crate, only this feature-gated re-export enables the
    // synthetic K0.1 ingress. The deployed lib build has no such entry point.
    #[cfg(k04_fixtures)]
    pub fn fixture(&mut self, input: policy::Input) -> Decision {
        self.decide_typed(input)
    }
    #[cfg(k04_fixtures)]
    pub fn fixture_verify(
        &self,
        raw: &[u8],
        expected: &[u8],
    ) -> Result<policy::Input, &'static str> {
        frame::verify(raw, expected, &self.artifact)
    }

    fn decide_typed(&mut self, input: policy::Input) -> Decision {
        if !self.healthy {
            return Decision::refusal("ENGINE_UNAVAILABLE", "setup");
        }
        if input.state.len() > self.limits.state_bytes {
            return Decision::refusal("STATE_TOO_LARGE", "input");
        }
        let result = thread::scope(|scope| {
            let worker = thread::Builder::new()
                .stack_size(self.limits.thread_stack)
                .spawn_scoped(scope, || self.invoke(input));
            match worker {
                Ok(worker) => worker.join().ok(),
                Err(_) => Some(Decision::refusal("WORKER_SETUP", "setup")),
            }
        });
        match result {
            Some(d) => {
                if matches!(d.outcome, Outcome::Refusal("WATCHDOG_FAILED")) {
                    self.healthy = false;
                }
                d
            }
            None => {
                self.healthy = false;
                Decision::refusal("WORKER_FAILED", "setup")
            }
        }
    }

    fn invoke(&self, input: policy::Input) -> Decision {
        let p = self.limits;
        let mut store = Store::new(
            &self.engine,
            Quota {
                limits: p,
                denied: None,
                peak_memory_requested: 0,
            },
        );
        store.limiter(|q| q);
        if store.set_fuel(p.fuel).is_err() {
            return Decision::refusal("FUEL_SETUP", "setup");
        }
        store.set_epoch_deadline(1);
        store.epoch_deadline_trap();
        let started = Instant::now();
        let wall = Duration::from_millis(p.wall_ms);
        let (cancel, wait) = mpsc::channel::<()>();
        let engine = self.engine.clone();
        let timer = match thread::Builder::new().spawn(move || {
            if matches!(
                wait.recv_timeout(wall.saturating_sub(started.elapsed())),
                Err(mpsc::RecvTimeoutError::Timeout)
            ) {
                engine.increment_epoch();
                true
            } else {
                false
            }
        }) {
            Ok(timer) => timer,
            Err(_) => return Decision::refusal("WATCHDOG_SETUP", "setup"),
        };
        let mut call_started = false;
        let call = self.pre.instantiate(&mut store).and_then(|guest| {
            call_started = true;
            guest
                .pgagent_harness_policy()
                .call_decide(&mut store, &input)
        });
        let late = started.elapsed() >= wall;
        let _ = cancel.send(());
        let expired = match timer.join() {
            Ok(expired) => expired,
            Err(_) => return Decision::refusal("WATCHDOG_FAILED", "setup"),
        };
        let denied = store.data().denied;
        let memory_requested = store.data().peak_memory_requested;
        let fuel_used = store
            .get_fuel()
            .ok()
            .map(|left| p.fuel.saturating_sub(left));
        drop(store);
        let typed_interrupt = call
            .as_ref()
            .err()
            .is_some_and(|e| e.downcast_ref::<Trap>() == Some(&Trap::Interrupt));
        let outcome = match call {
            Err(err) => match (denied, err.downcast_ref::<Trap>()) {
                (Some(reason), _) => Outcome::Refusal(reason),
                (_, Some(Trap::OutOfFuel)) => Outcome::Refusal("FUEL_EXHAUSTED"),
                (_, Some(Trap::Interrupt)) if expired => Outcome::Refusal("WALL_TIMEOUT"),
                (_, Some(Trap::StackOverflow)) => Outcome::Trap("STACK_OVERFLOW"),
                (_, Some(Trap::UnreachableCodeReached)) => Outcome::Trap("UNREACHABLE"),
                _ if call_started => Outcome::Trap("GUEST_TRAP"),
                _ => Outcome::Trap("INSTANTIATION_TRAP"),
            },
            Ok(_) if late || expired => Outcome::Refusal("WALL_LATE_RETURN"),
            Ok(Err(fault)) => Outcome::PolicyFault(fault),
            Ok(Ok(selection)) => validate_result(p, &input, selection),
        };
        Decision {
            outcome,
            stage: if call_started { "call" } else { "instantiate" },
            fuel_used,
            call_started,
            watchdog_expired: expired,
            typed_interrupt,
            memory_requested,
            elapsed_us: started.elapsed().as_micros(),
        }
    }
}

fn validate_result(p: Profile, input: &policy::Input, selection: policy::Selection) -> Outcome {
    let size = 20_usize
        .checked_add(selection.decision.binding.len())
        .and_then(|x| x.checked_add(selection.next_state.len()));
    if selection.next_state.len() > p.state_bytes || size.is_none_or(|n| n > p.output_bytes) {
        return Outcome::Refusal("OUTPUT_LIMIT");
    }
    let q = &selection.decision;
    let i = &input.decision;
    if q.point_no != i.point_no || q.revision != i.revision || q.binding != i.binding {
        return Outcome::Refusal("POINT_ECHO_MISMATCH");
    }
    if !input
        .offers
        .iter()
        .any(|offer| offer.id == selection.offer_id)
    {
        return Outcome::Refusal("OFFER_NOT_PRESENT");
    }
    Outcome::Selection(selection)
}
