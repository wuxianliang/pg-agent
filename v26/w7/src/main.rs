//! Canonical-JSON CLI boundary for Lane C. All commands read stdin except
//! `batch --harness-config` and `request`, which read named JSON files.
use serde_json::{json, Value};
use std::io::Read;
use std::path::{Path, PathBuf};
use w7_host::ledger::parse_replay_input;
use w7_host::{
    canonical_json, execute_chain_batch, validate_replay, BatchInput, ChainRequest, Error,
    PinSnapshot,
};

const CLI_ERROR_SCHEMA: &str = "v26-w7-cli-error-v1";

fn read_stdin() -> Result<Vec<u8>, Error> {
    let mut bytes = Vec::new();
    std::io::stdin()
        .read_to_end(&mut bytes)
        .map_err(|e| Error::new("stdin_io_error", e.to_string()))?;
    Ok(bytes)
}
fn read_file(path: &str) -> Result<Vec<u8>, Error> {
    std::fs::read(path).map_err(|e| Error::new("input_io_error", format!("{path}: {e}")))
}
fn string<'a>(o: &'a serde_json::Map<String, Value>, key: &str) -> Result<&'a str, Error> {
    o.get(key)
        .and_then(Value::as_str)
        .filter(|s| !s.is_empty())
        .ok_or_else(|| {
            Error::new(
                "missing_or_invalid_field",
                format!("$.{key} must be nonempty string"),
            )
        })
}
fn parse_pin(value: &Value) -> Result<PinSnapshot, Error> {
    PinSnapshot::parse(value)
}

fn parse_batch(bytes: &[u8], repo_override: Option<PathBuf>) -> Result<BatchInput, Error> {
    let value = w7_host::model::parse_duplicate_rejecting(bytes)?;
    let o = w7_host::model::closed_object(
        &value,
        &[
            "schema_version",
            "run_id",
            "repo_root",
            "registry_path",
            "cases",
        ],
        "$",
    )?;
    if o.get("schema_version").and_then(Value::as_str) != Some("v26-w7-batch-input-v1") {
        return Err(Error::new(
            "invalid_schema_version",
            "$.schema_version mismatch",
        ));
    }
    let run_id = match o.get("run_id") {
        None | Some(Value::Null) => None,
        Some(Value::String(s)) if !s.is_empty() => Some(s.clone()),
        _ => return Err(Error::new("invalid_run_id", "$.run_id")),
    };
    let repo_root = match repo_override {
        Some(path) => path,
        None => PathBuf::from(string(o, "repo_root")?),
    };
    let registry_path = string(o, "registry_path")?.to_string();
    let cases = o
        .get("cases")
        .and_then(Value::as_array)
        .ok_or_else(|| Error::new("invalid_shape", "$.cases must be an array"))?;
    if cases.is_empty() {
        return Err(Error::new("invalid_shape", "$.cases must not be empty"));
    }
    let mut parsed = Vec::new();
    for (index, case) in cases.iter().enumerate() {
        let c = w7_host::model::closed_object(
            case,
            &["case_id", "request", "expected_pin"],
            &format!("$.cases[{index}]"),
        )?;
        let case_id = string(c, "case_id")?;
        let request_value = c
            .get("request")
            .ok_or_else(|| Error::new("missing_required_field", "case.request"))?;
        let request_bytes =
            canonical_json(request_value).map_err(|e| Error::new("canonicalization_error", e))?;
        let request = ChainRequest::parse(&request_bytes, Some(case_id))?;
        let expected_pin = parse_pin(c.get("expected_pin").ok_or_else(|| {
            Error::new(
                "missing_required_field",
                "case.expected_pin is required authority",
            )
        })?)?;
        parsed.push((request, expected_pin));
    }
    Ok(BatchInput {
        run_id,
        repo_root,
        registry_path,
        cases: parsed,
    })
}

fn parse_harness_config(bytes: &[u8], path: &str) -> Result<BatchInput, Error> {
    let value = w7_host::model::parse_duplicate_rejecting(bytes)?;
    let o = w7_host::model::closed_object(
        &value,
        &[
            "schema_version",
            "run_id",
            "repo_root",
            "registry_path",
            "override_root",
            "cases",
        ],
        "$",
    )?;
    if o.get("schema_version").and_then(Value::as_str) != Some("v26-w7-harness-config-v1") {
        return Err(Error::new(
            "invalid_schema_version",
            "expected v26-w7-harness-config-v1",
        ));
    }
    if o.contains_key("override_root") && !o.get("override_root").is_some_and(Value::is_null) {
        return Err(Error::new(
            "unsupported_override",
            "W7 does not mutate immutable registry files; use distinct fixture digests/requests",
        ));
    }
    let config_dir = PathBuf::from(path)
        .parent()
        .unwrap_or(Path::new("."))
        .to_path_buf();
    let repo_root = match o.get("repo_root") {
        Some(Value::String(s)) => PathBuf::from(s),
        _ => config_dir.join("../../.."),
    };
    let registry_path = string(o, "registry_path")?.to_string();
    let run_id = string(o, "run_id")?.to_string();
    let cases = o
        .get("cases")
        .and_then(Value::as_array)
        .ok_or_else(|| Error::new("invalid_shape", "$.cases must be an array"))?;
    let mut parsed = Vec::new();
    for (index, case) in cases.iter().enumerate() {
        let c = w7_host::model::closed_object(
            case,
            &[
                "case_id",
                "request_path",
                "base_fixture_id",
                "harness_only",
                "expected_pin",
            ],
            &format!("$.cases[{index}]"),
        )?;
        let case_id = string(c, "case_id")?;
        if c.get("harness_only").and_then(Value::as_bool) != Some(true) {
            return Err(Error::new("invalid_shape", "harness_only must be true"));
        }
        let _ = string(c, "base_fixture_id")?;
        let request_path = string(c, "request_path")?;
        let full = if Path::new(request_path).is_absolute() {
            PathBuf::from(request_path)
        } else {
            repo_root.join(request_path)
        };
        let request = ChainRequest::parse(&read_file(&full.to_string_lossy())?, Some(case_id))?;
        let expected_pin = parse_pin(c.get("expected_pin").ok_or_else(|| {
            Error::new(
                "missing_required_field",
                "case.expected_pin is required authority",
            )
        })?)?;
        parsed.push((request, expected_pin));
    }
    Ok(BatchInput {
        run_id: Some(run_id),
        repo_root,
        registry_path,
        cases: parsed,
    })
}

fn emit(value: &Value) -> Result<(), Error> {
    let bytes = canonical_json(value).map_err(|e| Error::new("canonicalization_error", e))?;
    use std::io::Write;
    std::io::stdout()
        .write_all(&bytes)
        .and_then(|_| std::io::stdout().write_all(b"\n"))
        .map_err(|e| Error::new("stdout_io_error", e.to_string()))
}

fn run(args: Vec<String>) -> Result<Value, Error> {
    match args.get(1).map(String::as_str) {
        Some("batch") if args.get(2).map(String::as_str) == Some("--harness-config") => {
            let path = args.get(3).ok_or_else(|| Error::new("usage", "batch --harness-config <path>"))?;
            if args.len() != 4 { return Err(Error::new("usage", "batch --harness-config <path>")); }
            let input = parse_harness_config(&read_file(path)?, path)?;
            Ok(serde_json::to_value(execute_chain_batch(&input)?).map_err(|e| Error::new("serialization_error", e.to_string()))?)
        }
        Some("batch") if args.len() == 2 => {
            let input = parse_batch(&read_stdin()?, None)?;
            Ok(serde_json::to_value(execute_chain_batch(&input)?).map_err(|e| Error::new("serialization_error", e.to_string()))?)
        }
        Some("batch") if args.iter().skip(2).any(|arg| arg == "--raw") => Err(Error::new(
            "raw_mode_rejected",
            "raw decode/execution mode is not authorized for the W7 host-mediated chain",
        )),
        Some("request") => {
            let request_path = args.iter().position(|a| a == "--request").and_then(|i| args.get(i+1)).ok_or_else(|| Error::new("usage", "request --request <path> --registry <path> [--repo-root <path>] [--expected-pin <path>]"))?.clone();
            let registry = args.iter().position(|a| a == "--registry").and_then(|i| args.get(i+1)).ok_or_else(|| Error::new("usage", "request requires --registry"))?.clone();
            let repo_root = args.iter().position(|a| a == "--repo-root").and_then(|i| args.get(i+1)).map(PathBuf::from).unwrap_or_else(|| PathBuf::from("."));
            let pin_path = args.iter().position(|a| a == "--expected-pin").and_then(|i| args.get(i+1)).ok_or_else(|| Error::new("missing_pin_authority", "request requires --expected-pin; request self-assertion is never authority").stage("pin_validation"))?.clone();
            let request = ChainRequest::parse(&read_file(&request_path)?, None)?;
            let pin_value = w7_host::model::parse_duplicate_rejecting(&read_file(&pin_path)?)?;
            let authority = parse_pin(&pin_value)?;
            let input = BatchInput { run_id: None, repo_root, registry_path: registry, cases: vec![(request, authority)] };
            Ok(serde_json::to_value(execute_chain_batch(&input)?).map_err(|e| Error::new("serialization_error", e.to_string()))?)
        }
        Some("replay") if args.len() == 2 => {
            let (receipt, envelope) = parse_replay_input(&read_stdin()?)?;
            Ok(serde_json::to_value(validate_replay(&receipt, &envelope)).map_err(|e| Error::new("serialization_error", e.to_string()))?)
        }
        _ => Err(Error::new("usage", "expected: w7_observe batch [--harness-config <path>] | request --request <path> --registry <path> --expected-pin <path> | replay")),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn raw_batch_mode_has_typed_rejection() {
        let error = run(vec!["w7_observe".into(), "batch".into(), "--raw".into()]).unwrap_err();
        assert_eq!(error.code, "raw_mode_rejected");
        assert_eq!(error.stage, "request_validation");
    }
}

fn main() {
    let result = run(std::env::args().collect());
    match result {
        Ok(value) => {
            if let Err(e) = emit(&value) {
                eprintln!("{e}");
                std::process::exit(2);
            }
        }
        Err(error) => {
            let value = json!({"schema_version":CLI_ERROR_SCHEMA,"authorization_boundary":"spike_only_not_production","error":{"code":error.code,"stage":error.stage,"detail":error.detail}});
            if let Ok(bytes) = canonical_json(&value) {
                println!("{}", String::from_utf8_lossy(&bytes));
            }
            std::process::exit(2);
        }
    }
}
