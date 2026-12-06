use serde_json::json;
use std::env;
use std::process::ExitCode;
use w6_host::cli_support::{parse_single_args, print_json, run_cli_spec, run_matrix_file};
use w6_host::runtime::HostRuntime;

const USAGE: &str = "usage:\n  w6_host inspect --fixture-id ID --identities PATH --descriptor PATH --expected-abi PATH --component PATH [--cwasm PATH] [--mode cwasm|raw] [--case-id ID] [--allow-host-expectation-mutation]\n  w6_host call --fixture-id ID --identities PATH --descriptor PATH --expected-abi PATH --component PATH --cwasm PATH (--input PATH|--input-hex HEX) [--case-id ID] [--allow-host-expectation-mutation]\n  w6_host matrix --job PATH\n  w6_host runtime-manifest\n  w6_host runtime-features\n  w6_host artifact-features --component PATH\n\nStructured host observations exit 0 even when an artifact is rejected, traps, or returns guest Err. Usage/input errors exit 2; host integrity errors exit 3. Raw mode is a test-only decode path and is not the production or W6 primary mode.";

fn main() -> ExitCode {
    let args: Vec<String> = env::args().skip(1).collect();
    let Some(command) = args.first().cloned() else {
        eprintln!("{USAGE}");
        return ExitCode::from(2);
    };
    if command == "--help" || command == "-h" {
        println!("{USAGE}");
        return ExitCode::SUCCESS;
    }
    let runtime = match HostRuntime::new() {
        Ok(runtime) => runtime,
        Err(error) => {
            print_json(&json!({"error":"host_integrity_error","detail":error}));
            return ExitCode::from(3);
        }
    };
    let result = match command.as_str() {
        "runtime-manifest" => {
            print_json(
                &serde_json::from_str(w6_host::manifest::embedded_manifest())
                    .expect("embedded manifest JSON"),
            );
            return ExitCode::SUCCESS;
        }
        "runtime-features" => {
            print_json(&w6_host::feature_evidence::runtime_feature_evidence());
            return ExitCode::SUCCESS;
        }
        "artifact-features" => {
            let Some(pos) = args.iter().position(|arg| arg == "--component") else {
                eprintln!("{USAGE}");
                return ExitCode::from(2);
            };
            let Some(component_path) = args.get(pos + 1).cloned() else {
                eprintln!("{USAGE}");
                return ExitCode::from(2);
            };
            let component = match std::fs::read(&component_path) {
                Ok(bytes) => bytes,
                Err(error) => {
                    print_json(
                        &json!({"error":"io_error","path":component_path,"detail":error.to_string()}),
                    );
                    return ExitCode::from(2);
                }
            };
            match w6_host::feature_evidence::artifact_instruction_evidence(&component) {
                Ok(evidence) => {
                    print_json(&evidence);
                    return ExitCode::SUCCESS;
                }
                Err(error) => {
                    print_json(
                        &json!({"error":"artifact_feature_inspection_error","detail":error}),
                    );
                    return ExitCode::from(1);
                }
            }
        }
        "inspect" => {
            parse_single_args(&args[1..], false).and_then(|spec| run_cli_spec(&runtime, spec))
        }
        "call" => parse_single_args(&args[1..], true).and_then(|spec| run_cli_spec(&runtime, spec)),
        "matrix" => {
            let Some(pos) = args.iter().position(|a| a == "--job") else {
                eprintln!("w6_host matrix requires --job PATH");
                return ExitCode::from(2);
            };
            let Some(path) = args.get(pos + 1).cloned() else {
                eprintln!("w6_host matrix requires --job PATH");
                return ExitCode::from(2);
            };
            match run_matrix_file(&runtime, &path) {
                Ok(value) => {
                    let assertion_pass = value
                        .get("same_engine_primary_matrix_assertion")
                        .and_then(|v| v.as_str())
                        == Some("pass");
                    print_json(&value);
                    if assertion_pass {
                        return ExitCode::SUCCESS;
                    }
                    return ExitCode::from(3);
                }
                Err(error) => Err(error),
            }
        }
        _ => {
            eprintln!("{USAGE}");
            return ExitCode::from(2);
        }
    };
    match result {
        Ok(value) => {
            print_json(&value);
            ExitCode::SUCCESS
        }
        Err(error) => {
            print_json(&json!({"error":"host_input_error","detail":error}));
            ExitCode::from(2)
        }
    }
}
