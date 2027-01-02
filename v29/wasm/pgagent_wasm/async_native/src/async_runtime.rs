//! Fixed Wasmtime settings for G9-2; the fingerprint and runtime share one list.

use wasmtime::{Config, Engine, InstanceAllocationStrategy, Strategy};

use crate::async_trust_chain::engine_fingerprint;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct EngineIdentity {
    pub fingerprint: String,
    pub config: Vec<(String, String)>,
}

fn configured_engine() -> (Config, Vec<(String, String)>) {
    let mut engine = Config::new();
    let mut settings = Vec::new();
    macro_rules! setting {
        ($method:ident, $value:expr) => {{
            engine.$method($value);
            settings.push((stringify!($method).into(), stringify!($value).into()));
        }};
    }
    setting!(strategy, Strategy::Cranelift);
    setting!(allocation_strategy, InstanceAllocationStrategy::OnDemand);
    setting!(wasm_component_model, true);
    setting!(wasm_component_model_async, true);
    setting!(wasm_component_model_async_stackful, false);
    setting!(wasm_stack_switching, false);
    setting!(wasm_component_model_threading, false);
    setting!(shared_memory, false);
    setting!(concurrency_support, true);
    setting!(consume_fuel, true);
    setting!(epoch_interruption, true);
    setting!(wasm_tail_call, false);
    setting!(signals_based_traps, false);
    setting!(macos_use_mach_ports, false);
    setting!(max_wasm_stack, 524288);
    setting!(async_stack_size, 2097152);
    setting!(async_stack_zeroing, true);
    (engine, settings)
}

pub fn fixed_config() -> Vec<(String, String)> {
    configured_engine().1
}

pub fn build_engine() -> Result<(Engine, EngineIdentity), String> {
    let (wasmtime, config) = configured_engine();
    let engine = Engine::new(&wasmtime).map_err(|err| format!("engine_config_invalid: {err}"))?;
    Ok((engine, EngineIdentity { fingerprint: engine_fingerprint(&config), config }))
}
