use std::env;
use std::fs;
use std::process::ExitCode;

#[path = "../runtime_config.rs"]
mod runtime_config;

fn usage(program: &str) -> String {
    format!("usage: {program} <input-component.wasm> <output.cwasm>")
}

fn main() -> ExitCode {
    let mut args = env::args();
    let program = args
        .next()
        .unwrap_or_else(|| "w2_cwasm_compile".to_string());
    let (Some(input), Some(output), None) = (args.next(), args.next(), args.next()) else {
        eprintln!("{}", usage(&program));
        return ExitCode::from(2);
    };

    let input_bytes = match fs::read(&input) {
        Ok(bytes) => bytes,
        Err(error) => {
            eprintln!("w2_cwasm_compile: unable to read input component {input}: {error}");
            return ExitCode::from(1);
        }
    };

    let engine = match runtime_config::new_engine() {
        Ok(engine) => engine,
        Err(error) => {
            eprintln!("w2_cwasm_compile: unable to create pinned wasmtime engine: {error:#}");
            return ExitCode::from(1);
        }
    };

    // Engine::precompile_component is the exact serializer named by the W2
    // spike-local runtime manifest.  The Engine/Config coordinates come from
    // the same runtime_config module used by the extension deserializer.
    let cwasm = match engine.precompile_component(&input_bytes) {
        Ok(cwasm) => cwasm,
        Err(error) => {
            eprintln!("w2_cwasm_compile: component compilation/serialization failed: {error:#}");
            return ExitCode::from(1);
        }
    };

    if let Err(error) = fs::write(&output, cwasm) {
        eprintln!("w2_cwasm_compile: unable to write output cwasm {output}: {error}");
        return ExitCode::from(1);
    }
    ExitCode::SUCCESS
}
