#[path = "../../../w2/pgrx/src/runtime_config.rs"]
pub mod runtime_config;

pub mod abi;
pub mod byte_inspect;
pub mod feature_evidence;
pub mod identity;
pub mod manifest;
pub mod runtime;
pub mod util;

pub fn config_include_probe() -> usize {
    runtime_config::MAX_WASM_STACK
}
pub mod cli_support;
