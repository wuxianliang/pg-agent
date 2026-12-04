//! Z4 S1 host-external standalone multi-Store/same-Engine probe.
//! Runs outside PostgreSQL and never claims PostgreSQL integration evidence.

use sha2::{Digest, Sha256};
use std::env;
use std::fs;
use std::path::PathBuf;
use std::sync::mpsc;
use std::thread;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
use wasmtime::component::{Component, Linker};
use wasmtime::{Config, Engine, ResourceLimiter, Store, StoreLimits, StoreLimitsBuilder, Strategy};

#[path = "../ticker.rs"]
mod ticker;
use ticker::spawn_ticker;

struct Limiter {
    inner: StoreLimits,
}
impl Limiter {
    fn new() -> Self {
        Self {
            inner: StoreLimitsBuilder::new().memory_size(512 * 1024 * 1024).instances(16).memories(16).tables(16).trap_on_grow_failure(true).build(),
        }
    }
}
impl ResourceLimiter for Limiter {
    fn memory_growing(&mut self, current: usize, desired: usize, maximum: Option<usize>) -> wasmtime::Result<bool> {
        self.inner.memory_growing(current, desired, maximum)
    }
    fn table_growing(&mut self, current: usize, desired: usize, maximum: Option<usize>) -> wasmtime::Result<bool> {
        self.inner.table_growing(current, desired, maximum)
    }
    fn instances(&self) -> usize { self.inner.instances() }
    fn tables(&self) -> usize { self.inner.tables() }
    fn memories(&self) -> usize { self.inner.memories() }
}

fn unix_ms() -> u128 {
    SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_millis()).unwrap_or(0)
}

fn json_escape(input: &str) -> String {
    input.replace('\\', "\\\\").replace('"', "\\\"").replace('\n', "\\n").replace('\r', "\\r").replace('\t', "\\t")
}

fn sha256_file(path: &PathBuf) -> Result<String, String> {
    let bytes = fs::read(path).map_err(|e| format!("read {}: {e}", path.display()))?;
    Ok(hex_encode(&Sha256::digest(&bytes)))
}

fn hex_encode(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

fn arg_value(args: &[String], key: &str) -> Option<String> {
    args.windows(2).find(|w| w[0] == key).map(|w| w[1].clone())
}

fn error_json(reason: &str) -> String {
    format!("{{\"schema\":\"v26-z4-s1-host-probe-v1\",\"infrastructure_error\":\"{}\",\"postgresql_integration_evidence\":false}}", json_escape(reason))
}

fn main() {
    let args: Vec<String> = env::args().collect();
    let output = match run(&args) {
        Ok((json, capture_complete)) => {
            if let Some(path) = arg_value(&args, "--output") {
                let _ = fs::write(&path, &json);
            }
            println!("{json}");
            if capture_complete { 0 } else { 3 }
        }
        Err(e) => {
            let json = error_json(&e);
            if let Some(path) = arg_value(&args, "--output") {
                let _ = fs::write(&path, &json);
            }
            println!("{json}");
            2
        }
    };
    std::process::exit(output);
}

fn run(args: &[String]) -> Result<(String, bool), String> {
    let spin_path = PathBuf::from(arg_value(args, "--spin-artifact").unwrap_or_else(|| "v26/z4/component/artifacts/z4-spin-component.wasm".to_string()));
    let finite_path = PathBuf::from(arg_value(args, "--finite-artifact").unwrap_or_else(|| "v26/z4/component/artifacts/z4-finite-work-component.wasm".to_string()));
    let spin_expected = arg_value(args, "--spin-sha256").ok_or_else(|| "missing --spin-sha256".to_string())?;
    let finite_expected = arg_value(args, "--finite-sha256").ok_or_else(|| "missing --finite-sha256".to_string())?;
    let spin_actual = sha256_file(&spin_path)?;
    let finite_actual = sha256_file(&finite_path)?;
    if spin_actual != spin_expected || finite_actual != finite_expected {
        return Err(format!("artifact digest mismatch spin={spin_actual} finite={finite_actual}"));
    }
    let spin_bytes = fs::read(&spin_path).map_err(|e| format!("read spin artifact: {e}"))?;

    let mut config = Config::new();
    config.macos_use_mach_ports(false);
    config.signals_based_traps(false);
    config.epoch_interruption(true);
    config.consume_fuel(false);
    config.max_wasm_stack(524_288);
    config.strategy(Strategy::Cranelift);
    let engine = Engine::new(&config).map_err(|e| format!("engine: {e:#}"))?;
    let component = Component::new(&engine, &spin_bytes).map_err(|e| format!("component: {e:#}"))?;
    let ticker_control = spawn_ticker(engine.clone(), 10, format!("s1-host-ticker-{}", unix_ms()), None);

    let base = Instant::now();
    let (tx, rx) = mpsc::channel();
    let mut handles = Vec::new();
    for (label, deadline) in [("worker_a", 5_u64), ("worker_b", 30_u64)] {
        let engine = engine.clone();
        let component = component.clone();
        let tx = tx.clone();
        let handle = thread::Builder::new().name(format!("z4-s1-{label}")).spawn(move || {
            let thread_id = format!("{:?}", thread::current().id());
            let start_unix = unix_ms();
            let start_rel = base.elapsed().as_millis();
            let linker = Linker::<Limiter>::new(&engine);
            let mut store = Store::new(&engine, Limiter::new());
            store.limiter(|state| state);
            store.epoch_deadline_trap();
            store.set_epoch_deadline(deadline);
            let call_result = (|| -> wasmtime::Result<()> {
                let instance = linker.instantiate(&mut store, &component)?;
                let probe = instance.get_typed_func::<(Vec<u8>,), (Vec<u8>,)>(&mut store, "probe")?;
                let _ = probe.call(&mut store, (Vec::new(),))?;
                Ok(())
            })();
            let end_rel = base.elapsed().as_millis();
            let end_unix = unix_ms();
            let (trap, root_trap, message) = match call_result {
                Ok(()) => ("unexpected_success".to_string(), false, "typed call returned normally".to_string()),
                Err(e) => (
                    e.downcast_ref::<wasmtime::Trap>().map(|t| format!("{t:?}")).unwrap_or_else(|| "none".to_string()),
                    e.root_cause().is::<wasmtime::Trap>(),
                    format!("{e:#}"),
                ),
            };
            let _ = tx.send((label.to_string(), thread_id, deadline, start_unix, start_rel, end_unix, end_rel, trap, root_trap, message));
        }).map_err(|e| format!("spawn {label}: {e}"))?;
        handles.push(handle);
    }
    drop(tx);

    let mut workers = Vec::new();
    let wait_start = Instant::now();
    while workers.len() < 2 && wait_start.elapsed() < Duration::from_millis(5000) {
        match rx.recv_timeout(Duration::from_millis(100)) {
            Ok(row) => workers.push(row),
            Err(mpsc::RecvTimeoutError::Timeout) => {}
            Err(mpsc::RecvTimeoutError::Disconnected) => break,
        }
    }
    let capture_complete = workers.len() == 2;
    let mut join_errors = Vec::new();
    if capture_complete {
        for handle in handles {
            if handle.join().is_err() {
                join_errors.push("worker_join_error".to_string());
            }
        }
    }
    let ticker_shutdown = ticker_control.shutdown();

    workers.sort_by(|a, b| a.0.cmp(&b.0));
    let mut worker_json = Vec::new();
    for (label, thread_id, deadline, start_unix, start_rel, end_unix, end_rel, trap, root_trap, message) in &workers {
        worker_json.push(format!(
            "{{\"label\":\"{}\",\"thread_id\":\"{}\",\"deadline_ticks\":{},\"input_bytes_hex\":\"\",\"start_unix_ms\":{},\"start_rel_ms\":{},\"end_unix_ms\":{},\"end_rel_ms\":{},\"trap_variant\":\"{}\",\"root_cause_is_trap\":{},\"error_message\":\"{}\"}}",
            json_escape(label), json_escape(thread_id), deadline, start_unix, start_rel, end_unix, end_rel,
            json_escape(trap), root_trap, json_escape(message)
        ));
    }
    let a_end = workers.iter().find(|w| w.0 == "worker_a").map(|w| w.6);
    let b_end = workers.iter().find(|w| w.0 == "worker_b").map(|w| w.6);
    let a_first = match (a_end, b_end) { (Some(a), Some(b)) => a < b, _ => false };
    let json = format!(
        "{{\"schema\":\"v26-z4-s1-host-probe-v1\",\"evidence_shape\":\"host-external-multi-store-same-engine\",\"postgresql_integration_evidence\":false,\"postgresql_contact\":\"none\",\"artifact_validation\":{{\"spin_sha256\":\"{}\",\"finite_sha256\":\"{}\",\"matched_frozen_digests\":true}},\"wasmtime_config\":{{\"crate\":\"44.0.0\",\"macos_use_mach_ports\":false,\"signals_based_traps\":false,\"epoch_interruption\":true,\"consume_fuel\":false,\"async_effective\":false,\"parallel_compilation_effective\":false,\"compiler\":\"cranelift\",\"max_wasm_stack_bytes\":524288}},\"ticker\":{{\"interval_ms\":10,\"ticks\":{},\"join_error\":{},\"join_latency_ms\":{},\"signal_mask_rc\":{}}},\"workers\":[{}],\"capture_complete\":{},\"worker_join_errors\":{:?},\"worker_a_finished_before_worker_b\":{},\"interpretation_boundary\":\"wasmtime primitive isolation evidence only; not PostgreSQL backend lifecycle, nested-shape, reentry, or in-backend-threaded-worker evidence\"}}",
        spin_actual,
        finite_actual,
        ticker_shutdown.ticks,
        ticker_shutdown.join_error,
        ticker_shutdown.join_latency_ms,
        ticker_shutdown.signal_mask_rc.map(|x| x.to_string()).unwrap_or_else(|| "null".to_string()),
        worker_json.join(","),
        capture_complete,
        join_errors,
        a_first
    );
    Ok((json, capture_complete))
}
