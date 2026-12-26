//! One Wasmtime engine for the backend process that loaded this module.
//!
//! The engine is created on first use, after the backend has started. A
//! component is cached only by its cwasm digest, and only after deserialize
//! succeeds. This file does not reference pgrx, so a scratch helper can include
//! it and precompile with the same Config. WASI is not linked here.

use std::collections::HashMap;
use std::sync::{Mutex, OnceLock};

use wasmtime::component::Component;
use wasmtime::{Config, Engine, Strategy};

const MAX_WASM_STACK: usize = 524_288;

static ENGINE: OnceLock<Engine> = OnceLock::new();
static CACHE: Mutex<Option<HashMap<String, Component>>> = Mutex::new(None);

pub enum RuntimeError {
    Engine,
    Invalid,
}

pub fn configure(config: &mut Config) {
    config.wasm_component_model(true);
    config.consume_fuel(true);
    config.epoch_interruption(true);
    config.signals_based_traps(false);
    config.macos_use_mach_ports(false);
    config.strategy(Strategy::Cranelift);
    config.max_wasm_stack(MAX_WASM_STACK);
}

pub fn engine() -> Result<&'static Engine, RuntimeError> {
    if let Some(engine) = ENGINE.get() {
        return Ok(engine);
    }
    let mut config = Config::new();
    configure(&mut config);
    let created = Engine::new(&config).map_err(|_| RuntimeError::Engine)?;
    Ok(ENGINE.get_or_init(|| created))
}

/// Precompile a component with this process's engine Config.
///
/// The extension dylib does not call this. The scratch helper does, so the
/// cwasm bytes match the engine that later deserializes them.
#[allow(dead_code)]
pub fn compile_component(bytes: &[u8]) -> Result<Vec<u8>, String> {
    let engine = engine().map_err(|_| "engine".to_string())?;
    engine.precompile_component(bytes).map_err(|err| err.to_string())
}

pub fn load_component(digest: &str, bytes: &[u8]) -> Result<Component, RuntimeError> {
    let engine = engine()?;
    {
        let guard = CACHE.lock().unwrap_or_else(|poison| poison.into_inner());
        if let Some(hit) = guard.as_ref().and_then(|cache| cache.get(digest)) {
            return Ok(hit.clone());
        }
    }
    // SAFETY: the caller passes bytes the trust chain already hashed to
    // `digest`. `Component::deserialize` copies those bytes and wasmtime
    // validates the blob before publishing code. A bad blob returns Err and
    // is not inserted into the cache.
    let component = unsafe { Component::deserialize(engine, bytes) }.map_err(|_| RuntimeError::Invalid)?;
    let mut guard = CACHE.lock().unwrap_or_else(|poison| poison.into_inner());
    let cache = guard.get_or_insert_with(HashMap::new);
    Ok(cache.entry(digest.to_string()).or_insert_with(|| component.clone()).clone())
}
