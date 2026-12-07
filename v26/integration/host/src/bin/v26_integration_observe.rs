use std::env;
use std::fs;
use std::path::{Path, PathBuf};
use v26_integration_host::adapter::{
    execute_raw_request, repo_root_from_manifest, RegistryDocument,
};
use v26_integration_host::harness::{
    execute_batch, load_harness_config, HarnessConfig, HarnessError,
};
use w6_host::runtime::HostRuntime;

fn usage() -> &'static str {
    "usage:\n  v26_integration_observe batch --harness-config PATH\n  v26_integration_observe request [--request PATH] [--registry PATH] [--harness-config PATH] [--case-id ID]\n\nNo raw execution mode, SQL mode, server mode, or environment-variable fault backdoor exists."
}

fn opt_value(args: &[String], name: &str) -> Option<String> {
    args.iter()
        .position(|arg| arg == name)
        .and_then(|index| args.get(index + 1))
        .cloned()
}

fn unexpected_args(args: &[String], allowed: &[&str]) -> Option<String> {
    let mut index = 0;
    while index < args.len() {
        let arg = &args[index];
        if let Some(position) = allowed.iter().position(|allowed| allowed == arg) {
            let _ = position;
            index += 2;
        } else {
            return Some(arg.clone());
        }
    }
    None
}

fn path_from(repo_root: &Path, text: &str) -> PathBuf {
    let path = PathBuf::from(text);
    if path.is_absolute() {
        path
    } else {
        repo_root.join(path)
    }
}

fn print_json(value: &impl serde::Serialize) {
    print!(
        "{}",
        serde_json::to_string(value).expect("closed JSON response must serialize")
    );
}

fn selected_case<'a>(
    config: &'a HarnessConfig,
    case_id: Option<&str>,
) -> Result<&'a v26_integration_host::harness::HarnessCase, HarnessError> {
    if let Some(case_id) = case_id {
        return config
            .cases
            .iter()
            .find(|case| case.case_id == case_id)
            .ok_or_else(|| {
                HarnessError::input(format!("harness config has no case_id {case_id}"))
            });
    }
    if config.cases.len() == 1 {
        return Ok(&config.cases[0]);
    }
    Err(HarnessError::input(
        "--case-id is required when the harness config contains multiple cases",
    ))
}

fn run_batch(args: &[String], repo_root: &Path) -> i32 {
    if let Some(unexpected) = unexpected_args(args, &["--harness-config"]) {
        eprintln!("unknown or raw-mode argument {unexpected}\n{}", usage());
        return 2;
    }
    let Some(config_path) = opt_value(args, "--harness-config") else {
        eprintln!("missing --harness-config\n{}", usage());
        return 2;
    };
    let config = match load_harness_config(path_from(repo_root, &config_path)) {
        Ok(config) => config,
        Err(error) => {
            eprintln!("{error}");
            return 2;
        }
    };
    match execute_batch(&config, repo_root) {
        Ok(response) => {
            print_json(&response);
            0
        }
        Err(error) => {
            eprintln!("{error}");
            if error.kind == "host" {
                3
            } else {
                2
            }
        }
    }
}

fn run_request(args: &[String], repo_root: &Path) -> i32 {
    if let Some(unexpected) = unexpected_args(
        args,
        &["--request", "--registry", "--harness-config", "--case-id"],
    ) {
        eprintln!("unknown or raw-mode argument {unexpected}\n{}", usage());
        return 2;
    }
    let harness = match opt_value(args, "--harness-config") {
        Some(path) => match load_harness_config(path_from(repo_root, &path)) {
            Ok(config) => Some(config),
            Err(error) => {
                eprintln!("{error}");
                return 2;
            }
        },
        None => None,
    };
    let case = match (&harness, opt_value(args, "--case-id")) {
        (Some(config), case_id) => match selected_case(config, case_id.as_deref()) {
            Ok(case) => Some(case),
            Err(error) => {
                eprintln!("{error}");
                return 2;
            }
        },
        (None, Some(_)) => {
            eprintln!("--case-id requires --harness-config");
            return 2;
        }
        (None, None) => None,
    };
    let request_path =
        opt_value(args, "--request").or_else(|| case.map(|case| case.request_path.clone()));
    let Some(request_path) = request_path else {
        eprintln!("missing --request\n{}", usage());
        return 2;
    };
    let registry_path = opt_value(args, "--registry")
        .or_else(|| harness.as_ref().map(|config| config.registry_path.clone()));
    let Some(registry_path) = registry_path else {
        eprintln!("missing --registry\n{}", usage());
        return 2;
    };
    let controls = case
        .map(|case| {
            let mut controls = case.controls.clone();
            controls.case_id = Some(case.case_id.clone());
            controls
        })
        .unwrap_or_default();
    if let Some(detail) = &controls.faults.runtime_initialization_failure {
        eprintln!("harness-only injected runtime initialization failure: {detail}");
        return 3;
    }
    let raw_request = match fs::read(path_from(repo_root, &request_path)) {
        Ok(bytes) => bytes,
        Err(error) => {
            eprintln!("failed to read request {request_path}: {error}");
            return 2;
        }
    };
    let runtime = match HostRuntime::new() {
        Ok(runtime) => runtime,
        Err(error) => {
            eprintln!("HostRuntime initialization failed: {error}");
            return 3;
        }
    };
    let registry = RegistryDocument::read(path_from(repo_root, &registry_path));
    match execute_raw_request(&runtime, &registry, &raw_request, repo_root, &controls) {
        Ok(response) => {
            print_json(&response);
            0
        }
        Err(error) => {
            eprintln!("request document failure: {error}");
            2
        }
    }
}

fn main() {
    let repo_root = repo_root_from_manifest(Path::new(env!("CARGO_MANIFEST_DIR")));
    let args: Vec<String> = env::args().skip(1).collect();
    if args.len() == 1 && (args[0] == "--help" || args[0] == "-h") {
        println!("{}", usage());
        return;
    }
    let Some(mode) = args.first() else {
        eprintln!("{}", usage());
        std::process::exit(2);
    };
    let rest = &args[1..];
    let exit = match mode.as_str() {
        "batch" => run_batch(rest, &repo_root),
        "request" => run_request(rest, &repo_root),
        _ => {
            eprintln!("unknown mode {mode}\n{}", usage());
            2
        }
    };
    std::process::exit(exit);
}
