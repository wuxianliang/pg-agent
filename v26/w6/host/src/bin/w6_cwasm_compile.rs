use serde_json::json;
use std::env;
use std::fs::OpenOptions;
use std::io::Write;
use std::process::ExitCode;
use w6_host::cli_support::{print_json, read_bytes};
use w6_host::runtime::HostRuntime;
use w6_host::util::sha256_hex;

const USAGE: &str = "usage: w6_cwasm_compile --component PATH --output PATH\nCompiles exact component bytes twice with the W6 shared Engine configuration, requires double-compile byte identity, and writes cwasm with O_EXCL. Emits structured JSON coordinates on stdout.";

fn main() -> ExitCode {
    let args: Vec<String> = env::args().skip(1).collect();
    if args.iter().any(|a| a == "--help" || a == "-h") {
        println!("{USAGE}");
        return ExitCode::SUCCESS;
    }
    fn opt(args: &[String], name: &str) -> Option<String> {
        args.iter()
            .position(|a| a == name)
            .and_then(|i| args.get(i + 1))
            .cloned()
    }
    let (Some(component_path), Some(output_path)) =
        (opt(&args, "--component"), opt(&args, "--output"))
    else {
        eprintln!("{USAGE}");
        return ExitCode::from(2);
    };
    let runtime = match HostRuntime::new() {
        Ok(runtime) => runtime,
        Err(error) => {
            print_json(&json!({"error":"host_integrity_error","detail":error}));
            return ExitCode::from(3);
        }
    };
    let component = match read_bytes(&component_path) {
        Ok(bytes) => bytes,
        Err(error) => {
            print_json(&json!({"error":"host_input_error","detail":error}));
            return ExitCode::from(2);
        }
    };
    let first = match runtime.engine.precompile_component(&component) {
        Ok(bytes) => bytes,
        Err(error) => {
            print_json(
                &json!({"error":"compile_error","stage":"cwasm_compile","component_sha256":sha256_hex(&component),"detail":error.to_string()}),
            );
            return ExitCode::from(1);
        }
    };
    let second = match runtime.engine.precompile_component(&component) {
        Ok(bytes) => bytes,
        Err(error) => {
            print_json(
                &json!({"error":"compile_error","stage":"cwasm_double_compile","component_sha256":sha256_hex(&component),"detail":error.to_string()}),
            );
            return ExitCode::from(1);
        }
    };
    if first != second {
        print_json(
            &json!({"error":"compile_nondeterminism","stage":"cwasm_double_compile","component_sha256":sha256_hex(&component),"double_compile_byte_equal":false}),
        );
        return ExitCode::from(1);
    }
    let mut file = match OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&output_path)
    {
        Ok(file) => file,
        Err(error) => {
            print_json(
                &json!({"error":"output_error","detail":format!("failed to create {output_path} with O_EXCL: {error}")}),
            );
            return ExitCode::from(2);
        }
    };
    if let Err(error) = file.write_all(&first) {
        print_json(
            &json!({"error":"output_error","detail":format!("failed to write {output_path}: {error}")}),
        );
        return ExitCode::from(2);
    }
    print_json(&json!({
        "schema_version": "w6-cwasm-compile-result-v1",
        "stage": {"name":"cwasm_compile","outcome":"accepted"},
        "component_sha256": sha256_hex(&component),
        "cwasm_sha256": sha256_hex(&first),
        "component_len": component.len(),
        "cwasm_len": first.len(),
        "output_path": output_path,
        "double_compile_byte_equal": true,
        "engine": runtime.engine_json(),
        "authorization_boundary": "spike_only_not_production"
    }));
    ExitCode::SUCCESS
}
