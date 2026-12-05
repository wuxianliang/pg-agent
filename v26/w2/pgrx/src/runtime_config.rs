use wasmtime::{Config, Engine, Strategy};

pub const MAX_WASM_STACK: usize = 524_288;

/// Single source for the wasmtime Config coordinates shared by the offline
/// cwasm compiler binary and the in-extension deserializer/runtime.  The
/// spike intentionally does not enable epoch interruption: W2 validates the
/// wall-clock budget shape but does not claim hard or ticker-backed deadline
/// enforcement.  Fuel remains mandatory and is installed per Store.
pub fn configure_wasmtime(config: &mut Config) {
    config.macos_use_mach_ports(false);
    config.signals_based_traps(false);
    config.consume_fuel(true);
    config.epoch_interruption(false);
    config.max_wasm_stack(MAX_WASM_STACK);
    config.strategy(Strategy::Cranelift);
}

pub fn new_engine() -> wasmtime::Result<Engine> {
    let mut config = Config::new();
    configure_wasmtime(&mut config);
    Engine::new(&config)
}
