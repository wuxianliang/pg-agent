//! Execute one admitted async component under the fixed engine. The PG path
//! prepares only a sealed AOT image; it does not compile caller-supplied Wasm.

use std::pin::Pin;
use std::task::{Context as TaskContext, Poll, Waker};

use std::sync::{Arc, Mutex, atomic::{AtomicU8, Ordering}};
use wasmtime::{Store, StoreContextMut, Trap, component::{Component, Destination, FutureReader, Instance, Linker, StreamProducer, StreamReader, StreamResult, VecBuffer}};
use crate::async_guard::{Request, Suspend, suspend_for};

#[cfg(test)]
use crate::async_guard::Driver;
use crate::async_import::{self, FuelStats, HostState};
use crate::async_runtime;

pub const FUEL_PER_STEP: u64 = 50_000_000;
pub const OUTPUT_LIMIT: usize = 64 * 1024;
const EPOCH_DEADLINE: u64 = 1_000_000;

#[cfg(test)]
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CompiledArtifact {
    pub artifact_sha256: String,
    pub export_count: usize,
    pub engine_fingerprint: String,
}

/// Producer for the Rust qualification probe: two chunks, then EOF.
#[cfg(test)]
struct Chunks(u8);

#[cfg(test)]
impl StreamProducer<HostState> for Chunks {
    type Item = u8;
    type Buffer = VecBuffer<u8>;

    fn poll_produce<'a>(
        mut self: Pin<&mut Self>,
        _context: &mut TaskContext<'_>,
        _store: StoreContextMut<HostState>,
        mut destination: Destination<'a, u8, Self::Buffer>,
        _finish: bool,
    ) -> Poll<wasmtime::Result<StreamResult>> {
        let data = match self.0 {
            0 => vec![1u8, 2, 3],
            1 => vec![4u8, 5, 6, 7],
            _ => return Poll::Ready(Ok(StreamResult::Dropped)),
        };
        self.0 += 1;
        destination.set_buffer(data.into());
        Poll::Ready(Ok(StreamResult::Completed))
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum StepOutcome {
    Ok(Vec<u8>),
    Err(Vec<u8>),
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct StepResult {
    pub outcome: StepOutcome,
    pub fuel_remaining: u64,
    pub invoke_calls: u64,
    pub query_calls: u64,
    pub suspend_events: u64,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ExecError(pub &'static str);

#[cfg(test)]
fn compile(component: &[u8]) -> Result<CompiledArtifact, String> {
    let (engine, identity) = async_runtime::build_engine()?;
    let compiled = Component::new(&engine, component)
        .map_err(|_| "component_compile_failed".to_string())?;
    let exports = compiled.component_type().exports(&engine).count();
    Ok(CompiledArtifact {
        artifact_sha256: crate::async_trust_chain::sha256(component),
        export_count: exports,
        engine_fingerprint: identity.fingerprint,
    })
}

pub(crate) fn prepare_step_role(component: &[u8], suspend: Suspend, query_handle: Option<u64>, role: crate::async_import::ChildRole, fuel_stats: std::sync::Arc<FuelStats>) -> Result<(Store<HostState>, Linker<HostState>, Component), ExecError> {
    let artifact = crate::async_trust_chain::sha256(component);
    prepare_step_digest_role(&artifact, suspend, query_handle, role, fuel_stats)
}

pub(crate) fn prepare_step_digest_role(raw_sha: &str, suspend: Suspend, query_handle: Option<u64>, role: crate::async_import::ChildRole, fuel_stats: std::sync::Arc<FuelStats>) -> Result<(Store<HostState>, Linker<HostState>, Component), ExecError> {
    let image = crate::async_trust_chain::sealed_image(raw_sha).map_err(ExecError)?;
    let (engine, identity) = async_runtime::build_engine().map_err(|_| ExecError("engine_config_invalid"))?;
    let compiled = image.load(&engine, &identity).map_err(ExecError)?;
    prepare_runtime(&engine, compiled, suspend, query_handle, role, FUEL_PER_STEP, fuel_stats)
}

pub(crate) fn prepare_child_with_fuel(raw_sha: &str, suspend: Suspend, query_handle: Option<u64>, fuel: u64) -> Result<(Store<HostState>, Linker<HostState>, Component), ExecError> {
    let image = crate::async_trust_chain::sealed_image(raw_sha).map_err(ExecError)?;
    let (engine, identity) = async_runtime::build_engine().map_err(|_| ExecError("engine_config_invalid"))?;
    let compiled = image.load(&engine, &identity).map_err(ExecError)?;
    prepare_runtime(&engine, compiled, suspend, query_handle, crate::async_import::ChildRole::ChildLeaf, fuel, std::sync::Arc::new(crate::async_import::FuelStats::default()))
}

#[cfg(test)]
fn prepare_fixture(component: &[u8], suspend: Suspend) -> Result<(Store<HostState>, Linker<HostState>, Component), ExecError> {
    let (engine, _) = async_runtime::build_engine().map_err(|_| ExecError("engine_config_invalid"))?;
    let compiled = Component::new(&engine, component).map_err(|_| ExecError("component_compile_failed"))?;
    prepare_runtime(&engine, compiled, suspend, None, crate::async_import::ChildRole::V1Root, FUEL_PER_STEP, std::sync::Arc::new(crate::async_import::FuelStats::default()))
}

fn prepare_runtime(engine: &wasmtime::Engine, compiled: Component, suspend: Suspend, query_handle: Option<u64>, role: crate::async_import::ChildRole, fuel: u64, fuel_stats: std::sync::Arc<FuelStats>) -> Result<(Store<HostState>, Linker<HostState>, Component), ExecError> {
    let mut linker = Linker::new(engine);
    async_import::attach(&mut linker, engine).map_err(|_| ExecError("import_attach_failed"))?;
    let mut store = Store::new(engine, HostState { suspend, query_handle, child_role: role, fuel_stats, ..HostState::default() });
    store.set_fuel(fuel).map_err(|_| ExecError("fuel_unavailable"))?;
    store.fuel_async_yield_interval(Some(1_000_000)).map_err(|_| ExecError("fuel_unavailable"))?;
    store.set_epoch_deadline(EPOCH_DEADLINE);
    store.data_mut().limits = wasmtime::StoreLimitsBuilder::new()
        .memory_size(16 * 1024 * 1024)
        .instances(4)
        .tables(16)
        .memories(4)
        .table_elements(4096)
        .build();
    store.limiter(|state: &mut HostState| &mut state.limits);
    Ok((store, linker, compiled))
}

#[cfg(test)]
fn prepare(component: &[u8]) -> Result<(Store<HostState>, Instance, Driver), ExecError> {
    let suspend = Suspend::default();
    let mut driver = Driver::new(suspend.clone());
    let (mut store, linker, compiled) = prepare_fixture(component, suspend)?;
    let instance = driver.run(linker.instantiate_async(&mut store, &compiled))
        .map_err(ExecError)?.map_err(classify_trap)?;
    Ok((store, instance, driver))
}

fn classify_trap(error: wasmtime::Error) -> ExecError {
    match error.downcast_ref::<Trap>() {
        Some(Trap::Interrupt) => ExecError("epoch_interrupted"),
        Some(Trap::OutOfFuel) => ExecError("fuel_exhausted"),
        _ => ExecError("guest_trap"),
    }
}

fn finish(store: &Store<HostState>, result: Result<Vec<u8>, Vec<u8>>) -> Result<StepResult, ExecError> {
    let outcome = match result {
        Ok(bytes) if bytes.len() <= OUTPUT_LIMIT => StepOutcome::Ok(bytes),
        Err(bytes) if bytes.len() <= OUTPUT_LIMIT => StepOutcome::Err(bytes),
        _ => return Err(ExecError("output_limit")),
    };
    let state = store.data();
    Ok(StepResult {
        outcome,
        fuel_remaining: store.get_fuel().map_err(|_| ExecError("fuel_unavailable"))?,
        invoke_calls: state.invoke_calls,
        query_calls: state.query_calls,
        suspend_events: state.suspend_events,
    })
}

type Step = wasmtime::component::TypedFunc<(Vec<u8>,), (Result<Vec<u8>, Vec<u8>>,)>;

fn step_export(store: &mut Store<HostState>, instance: Instance) -> Result<Step, ExecError> {
    instance.get_typed_func(store, "step").map_err(|_| ExecError("step_export_invalid"))
}

/// Own the store and instance inside one pinned request future. The C runner
/// polls this future once per backend turn; its imports enqueue owned bytes.
pub(crate) async fn step_future(
    prepared: (Store<HostState>, Linker<HostState>, Component),
    input: Vec<u8>,
    phase: Arc<AtomicU8>,
    spent: Arc<std::sync::atomic::AtomicU64>,
) -> Result<StepResult, ExecError> {
    let (mut store, linker, compiled) = prepared;
    let initial = store.get_fuel().map_err(|_| ExecError("fuel_unavailable"))?;
    let outcome = async {
        phase.store(1, Ordering::Relaxed);
        let instance = linker.instantiate_async(&mut store, &compiled).await.map_err(classify_trap)?;
        let step = step_export(&mut store, instance)?;
        phase.store(2, Ordering::Relaxed);
        let (result,) = step.call_async(&mut store, (input,)).await.map_err(classify_trap)?;
        finish(&store, result)
    }.await;
    let remaining = store.get_fuel().unwrap_or(0);
    spent.store(initial.saturating_sub(remaining), std::sync::atomic::Ordering::Relaxed);
    outcome
}

#[cfg(test)]
fn run_step(component: &[u8], input: &[u8]) -> Result<StepResult, ExecError> {
    let suspend = Suspend::default();
    if input.len() > async_import::PAYLOAD_LIMIT {
        return Err(ExecError("input_limit"));
    }
    let prepared = prepare_fixture(component, suspend.clone())?;
    Driver::new(suspend)
        .run(step_future(prepared, input.to_vec(), Arc::new(AtomicU8::new(0)), Arc::new(std::sync::atomic::AtomicU64::new(0))))
        .map_err(ExecError)?
}

#[cfg(test)]
#[derive(Clone, Copy)]
enum Probe {
    Future,
    Stream(u32),
    Epoch,
    Fuel,
}

#[cfg(test)]
fn run_vector(
    component: &[u8],
    mode: Probe,
) -> Result<StepResult, ExecError> {
    let (mut store, instance, mut driver) = prepare(component)?;
    let store = &mut store;
    let outcome = match mode {
        Probe::Future => {
            let reader = FutureReader::new(&mut *store, async move { Ok::<u32, wasmtime::Error>(41) })
                .map_err(|_| ExecError("future_export_invalid"))?;
            let bounce = instance
                .get_typed_func::<(FutureReader<u32>,), (FutureReader<u32>,)>(&mut *store, "bounce")
                .map_err(|_| ExecError("bounce_export_invalid"))?;
            let reader = driver.run(bounce.call_async(&mut *store, (reader,)))
                .map_err(|_| ExecError("driver_bound"))?
                .map_err(|_| ExecError("guest_trap"))?
                .0;
            let consume = instance
                .get_typed_func::<(FutureReader<u32>,), (u32,)>(&mut *store, "consume-future")
                .map_err(|_| ExecError("consume_future_export_invalid"))?;
            let (value,) = driver.run(consume.call_async(&mut *store, (reader,)))
                .map_err(|_| ExecError("driver_bound"))?
                .map_err(|_| ExecError("guest_trap"))?;
            StepOutcome::Ok(value.to_le_bytes().to_vec())
        }
        Probe::Stream(grain) => {
            let producer = Chunks(0);
            let reader = StreamReader::new(&mut *store, producer).map_err(|_| ExecError("stream_export_invalid"))?;
            let relay = instance
                .get_typed_func::<(StreamReader<u8>,), (StreamReader<u8>,)>(&mut *store, "relay")
                .map_err(|_| ExecError("relay_export_invalid"))?;
            let reader = driver.run(relay.call_async(&mut *store, (reader,)))
                .map_err(|_| ExecError("driver_bound"))?
                .map_err(|_| ExecError("guest_trap"))?
                .0;
            let consume = instance
                .get_typed_func::<(StreamReader<u8>, u32), (Vec<u8>,)>(&mut *store, "consume-stream")
                .map_err(|_| ExecError("consume_stream_export_invalid"))?;
            let (value,) = driver.run(consume.call_async(&mut *store, (reader, grain)))
                .map_err(|_| ExecError("driver_bound"))?
                .map_err(|_| ExecError("guest_trap"))?;
            if value.len() > OUTPUT_LIMIT {
                return Err(ExecError("output_limit"));
            }
            StepOutcome::Ok(value)
        }
        Probe::Epoch | Probe::Fuel => {
            let step = step_export(store, instance)?;
            let engine = store.engine().clone();
            let result = if matches!(mode, Probe::Epoch) {
                store.set_epoch_deadline(1);
                driver.run_epoch_probe(step.call_async(&mut *store, (vec![4],)), &engine)
            } else {
                store.set_fuel(1_000).map_err(|_| ExecError("fuel_unavailable"))?;
                driver.run(step.call_async(&mut *store, (vec![4],)))
            };
            let (result,) = result.map_err(ExecError)?.map_err(classify_trap)?;
            return finish(store, result);
        }
    };
    match outcome {
        StepOutcome::Ok(bytes) => finish(store, Ok(bytes)),
        StepOutcome::Err(bytes) => finish(store, Err(bytes)),
    }
}


pub(crate) const VECTOR_FUTURE: u8 = 2;
pub(crate) const VECTOR_FUTURE_QUIESCENT: u8 = 3;
pub(crate) const VECTOR_STREAM: u8 = 4;
pub(crate) const VECTOR_STREAM_EARLY_CLOSE: u8 = 5;
pub(crate) const VECTOR_EMPTY_WAKE: u8 = 6;
pub(crate) const VECTOR_SELF_WAKE: u8 = 7;
pub(crate) const VECTOR_STREAM_TRACE: u8 = 8;

pub struct PacedState {
    pub chunks: Vec<Vec<u8>>,
    pub next_idx: usize,
    pub available: bool,
    pub closed: bool,
    pub pending_polls: u32,
    pub emitted_chunks: u32,
    pub eof_count: u32,
    pub produce_calls: u32,
    pub produced_bytes: u32,
    pub min_remaining: u32,
    pub max_remaining: u32,
    pub capacity_samples: u32,
    pub over_capacity_chunks: u32,
    pub waker: Option<Waker>,
}

pub struct PacedProducer {
    pub shared: Arc<Mutex<PacedState>>,
}

impl StreamProducer<HostState> for PacedProducer {
    type Item = u8;
    type Buffer = VecBuffer<u8>;

    fn poll_produce<'a>(
        self: Pin<&mut Self>,
        cx: &mut TaskContext<'_>,
        store: StoreContextMut<'a, HostState>,
        mut destination: Destination<'a, u8, Self::Buffer>,
        _finish: bool,
    ) -> Poll<wasmtime::Result<StreamResult>> {
        let capacity = match destination.remaining(store) {
            Ok(Some(n)) => Some(n as u32),
            _ => None,
        };
        let Ok(mut st) = self.shared.lock() else {
            return Poll::Ready(Err(wasmtime::Error::msg("stream_state_poisoned")));
        };
        st.produce_calls = st.produce_calls.saturating_add(1);
        if let Some(cap) = capacity {
            st.capacity_samples = st.capacity_samples.saturating_add(1);
            st.min_remaining = st.min_remaining.min(cap);
            st.max_remaining = st.max_remaining.max(cap);
        }
        if st.available && st.next_idx < st.chunks.len() {
            let data = st.chunks[st.next_idx].clone();
            st.next_idx += 1;
            st.available = false;
            st.emitted_chunks = st.emitted_chunks.saturating_add(1);
            st.produced_bytes = st.produced_bytes.saturating_add(data.len() as u32);
            if let Some(cap) = capacity {
                if data.len() > cap as usize {
                    st.over_capacity_chunks = st.over_capacity_chunks.saturating_add(1);
                }
            }
            destination.set_buffer(data.into());
            return Poll::Ready(Ok(StreamResult::Completed));
        }
        if st.closed {
            st.eof_count = st.eof_count.saturating_add(1);
            return Poll::Ready(Ok(StreamResult::Dropped));
        }
        st.pending_polls = st.pending_polls.saturating_add(1);
        st.waker = Some(cx.waker().clone());
        Poll::Pending
    }
}

/// Producer that intentionally closes after two chunks, exercising an early
/// producer close through the real component-model stream path.
pub struct EarlyCloseProducer(pub u8);

impl StreamProducer<HostState> for EarlyCloseProducer {
    type Item = u8;
    type Buffer = VecBuffer<u8>;

    fn poll_produce<'a>(
        mut self: Pin<&mut Self>,
        _cx: &mut TaskContext<'_>,
        _store: StoreContextMut<'a, HostState>,
        mut destination: Destination<'a, u8, Self::Buffer>,
        _finish: bool,
    ) -> Poll<wasmtime::Result<StreamResult>> {
        let data = match self.0 {
            0 => b"abc".to_vec(),
            1 => b"defgh".to_vec(),
            _ => return Poll::Ready(Ok(StreamResult::Dropped)),
        };
        self.0 += 1;
        destination.set_buffer(data.into());
        Poll::Ready(Ok(StreamResult::Completed))
    }
}

fn new_paced_state() -> PacedState {
    PacedState {
        chunks: vec![b"abc".to_vec(), b"defgh".to_vec(), b"ijkl".to_vec(), b"mnop".to_vec()],
        next_idx: 0,
        available: false,
        closed: false,
        pending_polls: 0,
        emitted_chunks: 0,
        eof_count: 0,
        produce_calls: 0,
        produced_bytes: 0,
        min_remaining: u32::MAX,
        max_remaining: 0,
        capacity_samples: 0,
        over_capacity_chunks: 0,
        waker: None,
    }
}

/// Qualification vector probes run in their own single root frame with a strict
/// host role (no child recursion and no query handle) and only via sealed AOT.
pub(crate) async fn vector_future(
    prepared: (Store<HostState>, Linker<HostState>, Component),
    vector_kind: u8,
    grain: u32,
    phase: Arc<AtomicU8>,
    spent: Arc<std::sync::atomic::AtomicU64>,
    suspend: Suspend,
) -> Result<StepResult, ExecError> {
    let (mut store, linker, compiled) = prepared;
    let initial = store.get_fuel().map_err(|_| ExecError("fuel_unavailable"))?;
    let outcome: Result<Vec<u8>, ExecError> = async {
        phase.store(0, Ordering::Relaxed);
        let instance = linker.instantiate_async(&mut store, &compiled).await.map_err(classify_trap)?;
        match vector_kind {
            VECTOR_FUTURE => {
                let producer_fut = async move {
                    suspend_for(&suspend, Request::Yield)
                        .await
                        .map(|_| 41u32)
                        .map_err(|_| wasmtime::Error::msg("future_yield_unavailable"))
                };
                let reader = FutureReader::new(&mut store, producer_fut)
                    .map_err(|_| ExecError("future_create_failed"))?;
                let bounce = instance
                    .get_typed_func::<(FutureReader<u32>,), (FutureReader<u32>,)>(&mut store, "bounce")
                    .map_err(|_| ExecError("bounce_export_invalid"))?;
                let (bounced,) = bounce.call_async(&mut store, (reader,)).await.map_err(classify_trap)?;
                let consume = instance
                    .get_typed_func::<(FutureReader<u32>,), (u32,)>(&mut store, "consume-future")
                    .map_err(|_| ExecError("consume_future_export_invalid"))?;
                let (value,) = consume.call_async(&mut store, (bounced,)).await.map_err(classify_trap)?;
                Ok(value.to_le_bytes().to_vec())
            }
            VECTOR_FUTURE_QUIESCENT => {
                let reader = FutureReader::new(
                    &mut store,
                    std::future::pending::<Result<u32, wasmtime::Error>>(),
                ).map_err(|_| ExecError("future_create_failed"))?;
                let consume = instance
                    .get_typed_func::<(FutureReader<u32>,), (u32,)>(&mut store, "consume-future")
                    .map_err(|_| ExecError("consume_future_export_invalid"))?;
                let _ = consume.call_async(&mut store, (reader,)).await.map_err(classify_trap)?;
                Ok(Vec::new())
            }
            VECTOR_EMPTY_WAKE => {
                let mut woke = false;
                let _never: u32 = std::future::poll_fn(move |cx| {
                    if !woke {
                        woke = true;
                        cx.waker().wake_by_ref();
                    }
                    Poll::<u32>::Pending
                }).await;
                Ok(Vec::new())
            }
            VECTOR_SELF_WAKE => {
                let mut remaining = 8u32;
                let _never: u32 = std::future::poll_fn(move |cx| {
                    if remaining > 0 {
                        remaining -= 1;
                        cx.waker().wake_by_ref();
                    }
                    Poll::<u32>::Pending
                }).await;
                Ok(Vec::new())
            }
            VECTOR_STREAM_EARLY_CLOSE => {
                let reader = StreamReader::new(&mut store, EarlyCloseProducer(0))
                    .map_err(|_| ExecError("stream_create_failed"))?;
                let consume = instance
                    .get_typed_func::<(StreamReader<u8>, u32), (Vec<u8>,)>(&mut store, "consume-stream")
                    .map_err(|_| ExecError("consume_stream_export_invalid"))?;
                let (out,) = consume.call_async(&mut store, (reader, 4u32)).await.map_err(classify_trap)?;
                Ok(out)
            }
            VECTOR_STREAM | VECTOR_STREAM_TRACE => {
                let shared = Arc::new(Mutex::new(new_paced_state()));
                let trace_shared = Arc::clone(&shared);
                let reader = StreamReader::new(&mut store, PacedProducer { shared: Arc::clone(&shared) })
                    .map_err(|_| ExecError("stream_create_failed"))?;
                let relay = instance
                    .get_typed_func::<(StreamReader<u8>,), (StreamReader<u8>,)>(&mut store, "relay")
                    .map_err(|_| ExecError("relay_export_invalid"))?;
                let (relayed,) = relay.call_async(&mut store, (reader,)).await.map_err(classify_trap)?;
                let consume = instance
                    .get_typed_func::<(StreamReader<u8>, u32), (Vec<u8>,)>(&mut store, "consume-stream")
                    .map_err(|_| ExecError("consume_stream_export_invalid"))?;
                let mut consume_fut = Box::pin(consume.call_async(&mut store, (relayed, grain)));
                let mut ticks: u32 = 0;
                let out: Vec<u8> = std::future::poll_fn(move |cx| {
                    match consume_fut.as_mut().poll(cx) {
                        Poll::Ready(Ok((v,))) => return Poll::Ready(Ok(v)),
                        Poll::Ready(Err(e)) => {
                            let err = classify_trap(e);
                            return Poll::Ready(Err(err));
                        }
                        Poll::Pending => {}
                    }
                    let mut st = shared.lock().map_err(|_| ExecError("stream_state_lock"))?;
                    ticks += 1;
                    if ticks >= 3 {
                        ticks = 0;
                        if st.next_idx < st.chunks.len() {
                            if !st.available {
                                st.available = true;
                            }
                        } else if !st.closed {
                            st.closed = true;
                        }
                        if let Some(w) = st.waker.take() {
                            w.wake();
                        }
                    }
                    cx.waker().wake_by_ref();
                    Poll::Pending
                }).await?;
                if vector_kind == VECTOR_STREAM_TRACE {
                    let st = trace_shared.lock().map_err(|_| ExecError("stream_state_lock"))?;
                    let min_remaining = if st.capacity_samples == 0 { 0 } else { st.min_remaining };
                    let mut wire = Vec::with_capacity(12 + out.len() + 9 * 4);
                    wire.extend_from_slice(b"G9TR");
                    wire.extend_from_slice(&(out.len() as u32).to_be_bytes());
                    wire.extend_from_slice(&out);
                    for value in [
                        st.produce_calls, st.emitted_chunks, st.pending_polls, st.eof_count,
                        st.produced_bytes, min_remaining, st.max_remaining, st.capacity_samples,
                        st.over_capacity_chunks,
                    ] {
                        wire.extend_from_slice(&value.to_be_bytes());
                    }
                    Ok(wire)
                } else {
                    Ok(out)
                }
            }
            _ => Err(ExecError("vector_kind_invalid")),
        }
    }.await;
    let remaining = store.get_fuel().unwrap_or(0);
    spent.store(initial.saturating_sub(remaining), std::sync::atomic::Ordering::Relaxed);
    match outcome {
        Ok(bytes) => finish(&store, Ok(bytes)),
        Err(error) => Err(error),
    }
}

#[cfg(test)]
mod tests {
    use super::compile;

    // Component-model binary header, without sections.
    const MINIMAL: &[u8] = b"\0asm\x0d\0\x01\0";

    #[test]
    fn compiles_minimal_component() {
        let facts = compile(MINIMAL).expect("minimal component compiles");
        assert_eq!(facts.export_count, 0);
        assert_eq!(facts.artifact_sha256, crate::async_trust_chain::sha256(MINIMAL));
        assert_eq!(facts.engine_fingerprint.len(), 64);
    }

    #[test]
    fn refuses_truncated_component() {
        assert_eq!(compile(&MINIMAL[..MINIMAL.len() - 1]).unwrap_err(), "component_compile_failed");
    }

    #[test]
    #[ignore = "requires G9_ASYNC_REFERENCE pointing at the 0E reference guest"]
    fn probes_reference_guest_protocol() {
        let path = std::env::var("G9_ASYNC_REFERENCE").expect("G9_ASYNC_REFERENCE");
        let bytes = std::fs::read(path).expect("read component");
        use super::{Probe, StepOutcome, ExecError, run_step, run_vector};
        let resumed = run_step(&bytes, &[4]).expect("suspended step runs");
        assert_eq!(resumed.suspend_events, 1);
        assert!(matches!(resumed.outcome, StepOutcome::Ok(value) if value == [4]));
        let future = run_vector(&bytes, Probe::Future).expect("future probe runs");
        assert!(matches!(future.outcome, StepOutcome::Ok(value) if value == 42u32.to_le_bytes()));
        for grain in [1, 2, 7] {
            let stream = run_vector(&bytes, Probe::Stream(grain)).expect("stream probe runs");
            assert!(matches!(stream.outcome, StepOutcome::Ok(value) if value == [1, 2, 3, 4, 5, 6, 7]));
        }
        assert!(matches!(run_vector(&bytes, Probe::Epoch), Err(ExecError("epoch_interrupted"))));
        assert!(matches!(run_vector(&bytes, Probe::Fuel), Err(ExecError("fuel_exhausted"))));
    }

    /// Runs a real admitted component supplied by the qualification harness.
    #[test]
    fn child_missing_sealed_aot_refuses_without_jit_fallback() {
        let unknown_sha = "00".repeat(32);
        let suspend = crate::async_guard::Suspend::default();
        match super::prepare_child_with_fuel(
            &unknown_sha, suspend, None, super::FUEL_PER_STEP.min(1_000_000),
        ) {
            Ok(_) => panic!("unsealed child digest must refuse"),
            Err(err) => assert_eq!(err.0, "aot_missing"),
        }
    }

    #[test]
    #[ignore = "requires G9_ASYNC_COMPONENT pointing at a real declared component"]
    fn runs_real_component_step() {
        let path = std::env::var("G9_ASYNC_COMPONENT").expect("G9_ASYNC_COMPONENT");
        let bytes = std::fs::read(path).expect("read component");
        // C17 probe protocol: op 0 is the deterministic echo mode; the first
        // byte of the reply is 0xb0 and the rest is the input tail.
        let result = super::run_step(&bytes, &[0x00, 0x61, 0x62, 0x63]).expect("step runs");
        assert!(matches!(result.outcome, super::StepOutcome::Ok(value) if value == [0xb0, 0x61, 0x62, 0x63]));
        assert!(result.fuel_remaining < super::FUEL_PER_STEP);
        assert_eq!((result.invoke_calls, result.query_calls), (0, 0));
    }
}
