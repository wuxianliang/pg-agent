//! C1 contract driver (S7). Development stream artifact; not acceptance
//! evidence by itself. Reads a JSONL case stream from argv[1], writes one
//! canonical JSON row per case to argv[2] with O_EXCL/mode 0600. Performs no
//! network access and no live sockets: all provider responses are scripted
//! Fake child processes or pure in-process computation.
//!
//! Input row contract (one JSON object per line):
//!   case_id / id   string case identifier (echoed as case_id)
//!   family         string family token (echoed; null when absent)
//!   kind           dispatch kind. Vector-native aliases are accepted:
//!                  build | interpret | history_next | decimal_quantize |
//!                  quantize | price_arithmetic | price | adapter_price |
//!                  deadline | secret | projection_byte | byte |
//!                  projection_table | table | b0_chain | chain
//!   source         optional frozen source string; for build rows the
//!                  deepseek.lease_ms / deepseek.provider_tool_name sources
//!                  select the reduced oracle output shapes
//!   input          the case input payload (any JSON value)
//!   projection_inputs  optional descriptor pool override for table cases
//!
//! Output row shape: {"case_id":..., "family":..., "output":...} encoded as
//! canonical JSON (sorted keys, compact separators, UTF-8, bytes as hex).

#![forbid(unsafe_code)]

use std::collections::BTreeMap;
use std::io::{BufRead, Write};
use std::os::unix::fs::{DirBuilderExt, OpenOptionsExt};
use std::panic::AssertUnwindSafe;
use std::path::{Path, PathBuf};

use pg_agent_pump::canonical::{PythonPolicy, PythonValue};
use pg_agent_pump::journal::{HostJournal, JournalText};
use pg_agent_pump::provider::deadline::{
    Check, CompletionFact, DriverEpoch, HelperId, LifecycleErrorKind, Mono, Phase, TicketId,
    WriteEvidence,
};
use pg_agent_pump::provider::fake::{
    FakeChildBehavior, FakeScript, FakeTransport, FakeWrite, scan_secret_boundaries,
};
use pg_agent_pump::provider::guard::DeadlineGuard;
use pg_agent_pump::provider::history::build_history;
use pg_agent_pump::provider::interpret::{ProviderOutcome, interpret};
use pg_agent_pump::provider::pricing::{
    Usage, UsageCount, adapter_price, decimal_quantize_case, price_arithmetic,
};
use pg_agent_pump::provider::request::{AdapterConfig, PreparedCall, build};
use pg_agent_pump::provider::tools::{ToolDescriptor, ToolNameMap, build_tool_map, safe_name};
use pg_agent_pump::provider::transport::{
    ResponseFacts, ResponseMeta, Secret, SendContext, SendUncertainty, TransportFacts,
    TransportResult, send_with_clock,
};
use pg_agent_pump::provider::tz::{At, Civil};
use pg_agent_pump::types::{DispatchOutcome, ExactInteger};
use serde_json::{Value as J, json};
use sha2::{Digest, Sha256};

// ---------------------------------------------------------------------------
// small utilities
// ---------------------------------------------------------------------------

fn hex_encode(bytes: &[u8]) -> String {
    bytes.iter().map(|byte| format!("{byte:02x}")).collect()
}

fn hex_decode(text: &str) -> Option<Vec<u8>> {
    if !text.len().is_multiple_of(2) {
        return None;
    }
    (0..text.len())
        .step_by(2)
        .map(|at| u8::from_str_radix(text.get(at..at + 2)?, 16).ok())
        .collect()
}

fn sha256_hex(bytes: &[u8]) -> String {
    hex_encode(&Sha256::digest(bytes))
}

/// serde_json (arbitrary_precision) -> PythonValue. Tokens round-trip
/// verbatim through the serde serialization, so the Python parse sees exactly
/// the lexical forms Python json.loads would see.
fn py(value: &J) -> Option<PythonValue> {
    let raw = serde_json::to_vec(value).ok()?;
    PythonValue::parse_utf8(&raw, PythonPolicy::default()).ok()
}

/// PythonValue -> serde_json through canonical bytes. Canonical output is
/// valid UTF-8 JSON with Python-repr numeric tokens, which arbitrary_precision
/// serde preserves verbatim.
fn sv(value: &PythonValue) -> Option<J> {
    let raw = value.canonical_bytes().ok()?;
    serde_json::from_slice(&raw).ok()
}

/// Exact integer JSON node from a decimal string; never routed through f64.
fn exact_json(decimal: &str) -> J {
    serde_json::from_str(decimal).unwrap_or(J::Null)
}

fn repo_root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .ancestors()
        .nth(4)
        .expect("repo root")
        .to_path_buf()
}

fn error_shape(reason: &str) -> J {
    json!({"ok": false, "reason": reason})
}

// ---------------------------------------------------------------------------
// adapter config / shared build path
// ---------------------------------------------------------------------------

/// Mirror reference merged_config typing exactly: only JSON true keeps
/// credentials present, only real JSON numbers are valid timeout values
/// (bool/string/null are type-invalid), ceiling is integer-or-null.
fn adapter_config(input: &J) -> AdapterConfig {
    let cfg = input.get("adapter_config").filter(|cfg| cfg.is_object());
    let credentials_present = match cfg.and_then(|cfg| cfg.get("credentials_present")) {
        None => true,
        Some(J::Bool(true)) => true,
        Some(_) => false,
    };
    let timeout_s = match cfg.and_then(|cfg| cfg.get("timeout_s")) {
        None => 120.0,
        Some(J::Number(number)) => number.as_f64().unwrap_or(f64::NAN),
        Some(_) => f64::NAN,
    };
    // Prevalidated raw JSON typing: Python compares `body_bytes > ceiling`
    // numerically, where bool is int 0/1, floats compare exactly (integer n
    // n > f is equivalent to n > trunc(f) for the valid positive range), and
    // negative ceilings always exceed (mapped to 0). Non-numeric types have
    // no faithful representation in the provider config; the corpus only
    // exercises integer/null ceilings.
    let body_byte_ceiling = match cfg.and_then(|cfg| cfg.get("body_byte_ceiling")) {
        None | Some(J::Null) => None,
        Some(J::Bool(flag)) => Some(u64::from(*flag)),
        Some(J::Number(number)) => {
            if let Some(value) = number.as_u64() {
                Some(value)
            } else if let Some(value) = number.as_f64()
                && value.is_finite()
            {
                Some(if value <= 0.0 { 0 } else { value as u64 })
            } else {
                Some(0)
            }
        }
        Some(_) => None,
    };
    AdapterConfig {
        credentials_present,
        body_byte_ceiling,
        timeout_s,
    }
}

fn py_list(value: Option<&J>) -> Vec<PythonValue> {
    value
        .and_then(J::as_array)
        .map(|items| items.iter().filter_map(py).collect())
        .unwrap_or_default()
}

fn build_effect(input: &J) -> Option<PythonValue> {
    py(&json!({"request": input.get("request").cloned().unwrap_or(J::Null)}))
}

fn prepared_json(prepared: &PreparedCall) -> J {
    let mut by_provider = serde_json::Map::new();
    let mut by_key = serde_json::Map::new();
    let mut descriptors = serde_json::Map::new();
    let mut tool_order = Vec::new();
    for descriptor in &prepared.tools.descriptors {
        by_provider.insert(
            descriptor.provider_name.clone(),
            J::String(descriptor.key.clone()),
        );
        by_key.insert(
            descriptor.key.clone(),
            J::String(descriptor.provider_name.clone()),
        );
        descriptors.insert(
            descriptor.key.clone(),
            json!({
                "name": descriptor.provider_name,
                "description": descriptor.description,
                "parameters": sv(&descriptor.parameters).unwrap_or(J::Null),
            }),
        );
        tool_order.push(J::String(descriptor.key.clone()));
    }
    json!({
        "admission_required": prepared.admission_required,
        "body": sv(&prepared.body).unwrap_or(J::Null),
        "body_sha256": sha256_hex(&prepared.request_bytes),
        "endpoint": prepared.endpoint.clone(),
        "estimate": prepared.estimate,
        "lease_ms": prepared.lease_ms,
        "max_tokens": exact_json(&prepared.max_tokens.decimal()),
        "messages": prepared.messages.iter().filter_map(sv).collect::<Vec<_>>(),
        "model": prepared.model.clone(),
        "request_bytes_hex": hex_encode(&prepared.request_bytes),
        "reserve_tokens": exact_json(&prepared.reserve_tokens.decimal()),
        "timeout_ms": prepared.timeout_ms,
        "tool_map": {
            "by_provider": by_provider,
            "by_key": by_key,
            "descriptors": descriptors,
        },
        "tool_order": tool_order,
    })
}

fn build_outcome(input: &J, history: &[PythonValue]) -> J {
    let config = adapter_config(input);
    let pins = py_list(input.get("pins"));
    let Some(effect) = build_effect(input) else {
        return error_shape("driver_protocol");
    };
    match build(&effect, history, &pins, &config) {
        Err(failure) => error_shape(failure.reason()),
        Ok(prepared) => {
            if input.get("output_mode").and_then(J::as_str) == Some("prepared") {
                json!({"ok": true, "prepared": prepared_json(&prepared)})
            } else {
                json!({
                    "body": sv(&prepared.body).unwrap_or(J::Null),
                    "body_sha256": sha256_hex(&prepared.request_bytes),
                    "estimate": prepared.estimate,
                    "max_tokens": exact_json(&prepared.max_tokens.decimal()),
                })
            }
        }
    }
}

// ---------------------------------------------------------------------------
// build (plus lease / provider-tool-name reduced shapes)
// ---------------------------------------------------------------------------

fn lease_output(input: &J) -> J {
    let timeout = input.get("timeout_s");
    let valid = match timeout {
        Some(J::Number(number)) => number
            .as_f64()
            .is_some_and(|value| value.is_finite() && value > 0.0 && value <= 239.0),
        _ => false,
    };
    if !valid {
        return error_shape("timeout_invalid");
    }
    let value = timeout.and_then(J::as_f64).unwrap_or(f64::NAN);
    let lease = ((value.ceil() as u64) + 60)
        .saturating_mul(1000)
        .min(300000);
    json!({"lease_ms": lease})
}

fn tool_name_output(input: &J) -> J {
    match input.as_str().and_then(safe_name) {
        Some(name) => json!({"name": name}),
        None => error_shape("pin_invalid"),
    }
}

fn build_case(row: &J, input: &J) -> J {
    let source = row.get("source").and_then(J::as_str).unwrap_or("");
    if source == "deepseek.lease_ms"
        || (input.is_object()
            && input.as_object().map(|object| object.len()) == Some(1)
            && input.get("timeout_s").is_some())
    {
        return lease_output(input);
    }
    if source == "deepseek.provider_tool_name" || input.is_string() {
        return tool_name_output(input);
    }
    let history = py_list(input.get("history"));
    build_outcome(input, &history)
}

// ---------------------------------------------------------------------------
// projection byte / table
// ---------------------------------------------------------------------------

fn projection_byte_case(input: &J) -> J {
    let Some(value) = py(input) else {
        return error_shape("driver_protocol");
    };
    let Some(raw) = value.canonical_bytes().ok() else {
        return error_shape("driver_protocol");
    };
    json!({
        "expected_hex": hex_encode(&raw),
        "expected_length": raw.len(),
        "expected_sha256": sha256_hex(&raw),
        "expected_text": String::from_utf8_lossy(&raw),
    })
}

fn descriptor_pool(row: &J) -> BTreeMap<String, J> {
    if let Some(pool) = row.get("projection_inputs").and_then(J::as_object) {
        return pool
            .iter()
            .map(|(key, value)| (key.clone(), value.clone()))
            .collect();
    }
    let mut pool = BTreeMap::new();
    let path = repo_root().join("v25/vectors/v5/provider/projection.json");
    if let Ok(raw) = std::fs::read(&path)
        && let Ok(vectors) = serde_json::from_slice::<J>(&raw)
        && let Some(cases) = vectors.get("cases").and_then(J::as_array)
    {
        for case in cases {
            if case.get("kind").and_then(J::as_str) != Some("byte") {
                continue;
            }
            if let Some(name) = case
                .get("input")
                .and_then(|input| input.get("name"))
                .and_then(J::as_str)
            {
                pool.insert(
                    name.to_owned(),
                    case.get("input").cloned().unwrap_or(J::Null),
                );
            }
        }
    }
    pool
}

fn pin_value(pin_key: &J, descriptor_key: &J, source: Option<&J>) -> J {
    let descriptor = match source.filter(|source| source.is_object()) {
        Some(data) => json!({
            "v": 2,
            "tool": {
                "key": descriptor_key,
                "description": data.get("description").cloned().unwrap_or(J::Null),
                "parameters": data.get("parameters").cloned().unwrap_or(J::Null),
            }
        }),
        None => J::Null,
    };
    json!({"key": pin_key, "released_at": null, "descriptor": descriptor})
}

/// Returns Ok(projected descriptor object) or Err(reference reason string).
fn validate_projection_pin(pin: &J) -> Result<J, &'static str> {
    let Some(pin_py) = py(pin) else {
        return Err("pin_invalid");
    };
    let map = match build_tool_map(&[pin_py]) {
        Ok(map) => map,
        Err(failure) => {
            return Err(match failure {
                pg_agent_pump::provider::tools::ToolMapFailure::PinInvalid => "pin_invalid",
                pg_agent_pump::provider::tools::ToolMapFailure::DuplicatePinKey => {
                    "duplicate_pin_key"
                }
                pg_agent_pump::provider::tools::ToolMapFailure::DescriptorInvalid => {
                    "descriptor_invalid"
                }
                pg_agent_pump::provider::tools::ToolMapFailure::ToolNameCollision => {
                    "tool_name_collision"
                }
            });
        }
    };
    let key = pin.get("key").and_then(J::as_str).unwrap_or("");
    let Some(descriptor) = map.descriptors.iter().find(|item| item.key == key) else {
        return Err("descriptor_invalid");
    };
    Ok(json!({
        "name": descriptor.provider_name.clone(),
        "description": descriptor.description.clone(),
        "parameters": sv(&descriptor.parameters).unwrap_or(J::Null),
    }))
}

fn safe_name_mapping_table(rows: &[J], pool: &BTreeMap<String, J>) -> J {
    if rows.is_empty() {
        return json!({"projection_keys": []});
    }
    let mut projection_keys: Option<Vec<String>> = None;
    for row in rows {
        if !row.is_object() {
            return json!({"projection_keys": []});
        }
        let descriptor_key = row.get("descriptor_key").cloned().unwrap_or(J::Null);
        let source = descriptor_key.as_str().and_then(|key| pool.get(key));
        let pin = pin_value(
            &row.get("pin_key").cloned().unwrap_or(J::Null),
            &descriptor_key,
            source,
        );
        let result = validate_projection_pin(&pin);
        let actual = match &result {
            Ok(_) => "accepted",
            Err(reason) => reason,
        };
        let expected = row.get("expected").and_then(J::as_str).unwrap_or("");
        let name_matches = result
            .as_ref()
            .ok()
            .and_then(|projected| projected.get("name").and_then(J::as_str))
            .is_some_and(|name| Some(name) == row.get("name").and_then(J::as_str));
        if actual != expected || result.is_err() || !name_matches {
            return json!({"projection_keys": []});
        }
        let current = vec![
            "name".to_owned(),
            "description".to_owned(),
            "parameters".to_owned(),
        ];
        match &projection_keys {
            None => projection_keys = Some(current),
            Some(keys) if *keys == current => {}
            Some(_) => return json!({"projection_keys": []}),
        }
    }
    json!({"projection_keys": projection_keys.unwrap_or_default()})
}

fn key_mismatch_table(rows: &[J], pool: &BTreeMap<String, J>) -> J {
    if rows.is_empty() {
        return json!({"check_before_projection": false});
    }
    let mut checked = true;
    for row in rows {
        if !row.is_object() {
            return json!({"check_before_projection": false});
        }
        let descriptor_key = row.get("descriptor_key").cloned().unwrap_or(J::Null);
        let source = pool.get("read");
        if !source.is_some_and(|source| source.is_object()) {
            checked = false;
            continue;
        }
        let pin = pin_value(
            &row.get("pin_key").cloned().unwrap_or(J::Null),
            &descriptor_key,
            source,
        );
        let result = validate_projection_pin(&pin);
        let actual = match &result {
            Ok(_) => "accepted",
            Err(reason) => reason,
        };
        let expected = row.get("expected").and_then(J::as_str).unwrap_or("");
        if actual != expected || result.is_ok() {
            checked = false;
        }
    }
    json!({"check_before_projection": checked})
}

fn v1_baseline_rows_match(rows: &[J]) -> bool {
    let path = repo_root().join("v24/b0/golden/provider_requests_v1.json");
    let Ok(raw) = std::fs::read(&path) else {
        return false;
    };
    let Ok(golden) = serde_json::from_slice::<J>(&raw) else {
        return false;
    };
    let Some(cases) = golden.get("cases").and_then(J::as_array) else {
        return false;
    };
    if cases.len() != rows.len() {
        return false;
    }
    let mut golden_ids = cases
        .iter()
        .filter_map(|case| case.get("id").and_then(J::as_str))
        .collect::<Vec<_>>();
    golden_ids.sort_unstable();
    let mut row_ids = rows
        .iter()
        .filter_map(|row| row.get("id").and_then(J::as_str))
        .collect::<Vec<_>>();
    if row_ids.len() != rows.len() {
        return false;
    }
    row_ids.sort_unstable();
    if row_ids != golden_ids {
        return false;
    }
    rows.iter().all(|row| {
        let Some(case) = cases.iter().find(|case| case.get("id") == row.get("id")) else {
            return false;
        };
        let Some(bytes) = case
            .get("expected_hex")
            .and_then(J::as_str)
            .and_then(hex_decode)
        else {
            return false;
        };
        let length_ok = case.get("expected_length").and_then(J::as_u64) == Some(bytes.len() as u64);
        let sha_ok = case
            .get("expected_sha256")
            .and_then(J::as_str)
            .is_some_and(|sha| sha == sha256_hex(&bytes));
        length_ok
            && sha_ok
            && row.get("expected_length") == case.get("expected_length")
            && row.get("expected_sha256") == case.get("expected_sha256")
    })
}

fn projection_table_case(row: &J, input: &J) -> J {
    let case_id = row
        .get("case_id")
        .and_then(J::as_str)
        .or_else(|| row.get("id").and_then(J::as_str))
        .unwrap_or("");
    // Dispatch accepts the canonical frozen case ID either directly or as
    // the final colon-delimited segment of a namespaced driver/scenario ID
    // (for example `fzq:provider.key_mismatch`). The echoed output case_id
    // still remains the untouched input value; only dispatch uses this key.
    let dispatch_id = case_id.rsplit_once(':').map_or(case_id, |(_, tail)| tail);
    let pool = descriptor_pool(row);
    let empty = Vec::new();
    let rows = input.as_array().unwrap_or(&empty);
    match dispatch_id {
        "provider.safe_name_mapping" => safe_name_mapping_table(rows, &pool),
        "provider.key_mismatch" => key_mismatch_table(rows, &pool),
        "provider.v1_bytes_unchanged" => {
            let policy = if input.is_array() && v1_baseline_rows_match(rows) {
                "read_only_baseline"
            } else {
                "baseline_mismatch"
            };
            json!({"policy": policy, "source": "v24/b0/golden/provider_requests_v1.json"})
        }
        _ => error_shape("unknown_projection_table"),
    }
}

// ---------------------------------------------------------------------------
// interpret
// ---------------------------------------------------------------------------

fn synthetic_prepared(tool_map: Option<&J>) -> PreparedCall {
    let mut tools = ToolNameMap::empty();
    if let Some(map) = tool_map
        .and_then(|map| map.get("by_provider"))
        .and_then(J::as_object)
    {
        for (provider_name, key_value) in map {
            let Some(key) = key_value.as_str() else {
                continue;
            };
            let index = tools.descriptors.len();
            tools.descriptors.push(ToolDescriptor {
                key: key.to_owned(),
                provider_name: provider_name.clone(),
                description: String::new(),
                parameters: PythonValue::null(),
            });
            tools.by_provider.insert(provider_name.clone(), index);
            tools.by_key.insert(key.to_owned(), index);
        }
    }
    PreparedCall {
        body: PythonValue::null(),
        request_bytes: b"{}".to_vec(),
        messages: Vec::new(),
        reserve_tokens: ExactInteger::parse("1000").expect("static integer"),
        max_tokens: ExactInteger::parse("256").expect("static integer"),
        estimate: 2,
        timeout_ms: 1000,
        lease_ms: 61000,
        admission_required: 6000,
        tools,
        model: "deepseek-flash".to_owned(),
        endpoint: "https://api.deepseek.com/chat/completions".to_owned(),
    }
}

fn completed_lifecycle() -> pg_agent_pump::provider::deadline::LifecycleFacts {
    let mut ledger = pg_agent_pump::provider::deadline::DeadlineLedger::new(Mono::from_millis(100));
    ledger.record_completion(Mono::from_millis(1));
    ledger.record_write_evidence(WriteEvidence::HttpWriteObserved);
    ledger.lifecycle()
}

fn response_bytes(input: &J) -> Vec<u8> {
    if let Some(hex) = input
        .get("raw_hex")
        .or_else(|| input.get("raw"))
        .and_then(J::as_str)
    {
        return hex_decode(hex).unwrap_or_default();
    }
    if let Some(text) = input.get("raw_text").and_then(J::as_str) {
        return text.as_bytes().to_vec();
    }
    if let Some(object) = input.get("raw_object") {
        // Canonical Python encoding, not serde verbatim serialization.
        if let Some(value) = py(object)
            && let Ok(raw) = value.canonical_bytes()
        {
            return raw;
        }
        return Vec::new();
    }
    Vec::new()
}

fn parse_aware_iso(text: &str) -> At {
    let offset = &text[text.len().saturating_sub(6)..];
    let main = &text[..text.len().saturating_sub(6)];
    let sign = if offset.starts_with('-') {
        -1_i64
    } else {
        1_i64
    };
    let offset_hour: i64 = offset[1..3].parse().unwrap_or(0);
    let offset_minute: i64 = offset[4..6].parse().unwrap_or(0);
    let offset_microseconds = sign * (offset_hour * 3_600 + offset_minute * 60) * 1_000_000;
    let date = &main[..10.min(main.len())];
    let time = &main[11.min(main.len())..];
    let time_clock = time.split('.').next().unwrap_or("");
    let mut date_parts = date.split('-');
    let mut time_parts = time_clock.split(':');
    let microsecond = if let Some((_, fraction)) = time.split_once('.') {
        let mut digits = fraction.to_owned();
        while digits.len() < 6 {
            digits.push('0');
        }
        digits[..6].parse().unwrap_or(0)
    } else {
        0
    };
    At::Fixed {
        local: Civil {
            year: date_parts.next().and_then(|p| p.parse().ok()).unwrap_or(0),
            month: date_parts.next().and_then(|p| p.parse().ok()).unwrap_or(0),
            day: date_parts.next().and_then(|p| p.parse().ok()).unwrap_or(0),
            hour: time_parts.next().and_then(|p| p.parse().ok()).unwrap_or(0),
            minute: time_parts.next().and_then(|p| p.parse().ok()).unwrap_or(0),
            second: time_parts.next().and_then(|p| p.parse().ok()).unwrap_or(0),
            microsecond,
            fold: false,
        },
        offset_microseconds,
    }
}

fn pricing_instant(value: Option<&J>) -> At {
    let Some(value) = value else {
        return At::Naive;
    };
    match value.get("kind").and_then(J::as_str) {
        Some("aware_iso") => value
            .get("value")
            .and_then(J::as_str)
            .map(parse_aware_iso)
            .unwrap_or(At::Naive),
        Some("non_datetime") => At::NotDatetime,
        _ => At::Naive,
    }
}

fn outcome_json(outcome: &ProviderOutcome) -> J {
    let mut reply = outcome.reply.as_ref().and_then(sv).unwrap_or(J::Null);
    // The Python oracle omits peak/cost_usd keys entirely when pricing is
    // unavailable; the Rust metadata value carries them as explicit nulls.
    // Strip the nulls so the shapes are identical under full equality.
    if let Some(metadata) = reply
        .get_mut("provider_metadata")
        .and_then(J::as_object_mut)
    {
        if metadata.get("peak") == Some(&J::Null) {
            metadata.remove("peak");
        }
        if metadata.get("cost_usd") == Some(&J::Null) {
            metadata.remove("cost_usd");
        }
    }
    json!({
        "class": outcome.class.as_str(),
        "result": sv(&outcome.result).unwrap_or(J::Null),
        "reply": reply,
        "assistant_message": outcome.assistant_message.as_ref().and_then(sv).unwrap_or(J::Null),
        "tool_calls": outcome.tool_calls.as_ref().and_then(sv).unwrap_or(J::Null),
        "reason": outcome.reason.clone(),
    })
}

fn interpret_case(input: &J) -> J {
    let call = synthetic_prepared(input.get("prepared").and_then(|p| p.get("tool_map")));
    let facts = TransportFacts {
        result: TransportResult::Completed,
        response: ResponseFacts {
            status: input
                .get("status")
                .and_then(J::as_u64)
                .and_then(|status| u16::try_from(status).ok()),
            bytes: response_bytes(input),
            complete_body: true,
            metadata: ResponseMeta::default(),
        },
        lifecycle: completed_lifecycle(),
        uncertainty: SendUncertainty::Certain,
        wall_ms: input.get("wall_ms").and_then(J::as_u64).unwrap_or(0),
        authorization_present: true,
    };
    let at = pricing_instant(input.get("priced_at"));
    match interpret(&call, facts, at) {
        DispatchOutcome::Responded { facts, .. } => outcome_json(&facts),
        _ => error_shape("driver_transport_incomplete"),
    }
}

// ---------------------------------------------------------------------------
// history_next (real HostJournal round-trip)
// ---------------------------------------------------------------------------

fn augment_payload(record: &J) -> J {
    let event = record.get("event_type").and_then(J::as_str).unwrap_or("");
    let mut payload = record
        .get("payload")
        .and_then(J::as_object)
        .cloned()
        .unwrap_or_default();
    let kind = payload
        .get("kind")
        .and_then(J::as_str)
        .unwrap_or("model_call")
        .to_owned();
    payload.insert("kind".to_owned(), J::String(kind.clone()));
    payload.entry("request".to_owned()).or_insert(J::Null);
    payload.entry("claim".to_owned()).or_insert(J::Null);
    if event == "effect_prepared" {
        payload.entry("seed_messages".to_owned()).or_insert(J::Null);
        payload
            .entry("appended_messages".to_owned())
            .or_insert(J::Null);
    } else if event == "dispatch_finished" && kind == "model_call" {
        for key in [
            "outcome",
            "http_status",
            "raw_response_base64",
            "wall_ms",
            "mapping",
            "assistant_message",
            "tool_calls",
            "reason",
        ] {
            payload.entry(key.to_owned()).or_insert(J::Null);
        }
    } else if event == "dispatch_finished" && kind == "tool_call" {
        for key in [
            "outcome",
            "tool_result",
            "tool_message",
            "parent_effect_id",
            "ordinal",
            "reason",
        ] {
            payload.entry(key.to_owned()).or_insert(J::Null);
        }
    }
    J::Object(payload)
}

fn journal_history(records_input: &[J], dir: &Path) -> Option<Vec<PythonValue>> {
    // HostJournal requires the parent directory to be owner-private (0700).
    std::fs::DirBuilder::new().mode(0o700).create(dir).ok()?;
    let path = dir.join("journal.jsonl");
    let mut journal = HostJournal::open(&path).ok()?;
    for record in records_input {
        let payload = py(&augment_payload(record))?;
        journal
            .append(
                record.get("event_type").and_then(J::as_str)?,
                record.get("effect_id").and_then(J::as_str)?,
                "0000000000000000000000000000000000000000000000000000000000000000",
                &payload,
                Some("run"),
                None,
            )
            .ok()?;
    }
    let records = journal.records_for_run(&JournalText::from_text("run"));
    journal.close().ok()?;
    Some(build_history(&records))
}

fn history_next_case(input: &J, scratch: &Path, sequence: usize) -> J {
    let history = if let Some(records) = input.get("records").and_then(J::as_array) {
        let dir = scratch.join(format!("history-{sequence}"));
        match journal_history(records, &dir) {
            Some(history) => history,
            None => return error_shape("driver_journal"),
        }
    } else {
        py_list(input.get("history"))
    };
    let config = adapter_config(input);
    let pins = py_list(input.get("pins"));
    let Some(effect) = build_effect(input) else {
        return error_shape("driver_protocol");
    };
    match build(&effect, &history, &pins, &config) {
        Err(failure) => error_shape(failure.reason()),
        Ok(prepared) => {
            if input.get("output_mode").and_then(J::as_str) == Some("prepared") {
                let history_json = PythonValue::array(history)
                    .canonical_bytes()
                    .ok()
                    .and_then(|raw| serde_json::from_slice(&raw).ok())
                    .unwrap_or(J::Null);
                json!({"ok": true, "history": history_json, "prepared": prepared_json(&prepared)})
            } else {
                json!({
                    "body": sv(&prepared.body).unwrap_or(J::Null),
                    "messages": prepared.messages.iter().filter_map(sv).collect::<Vec<_>>(),
                })
            }
        }
    }
}

// ---------------------------------------------------------------------------
// pricing
// ---------------------------------------------------------------------------

fn dec_error_text(error: pg_agent_pump::provider::pydecimal::DecError) -> String {
    format!("ERR:{error:?}")
}

fn quantize_value(input: &J) -> J {
    let value = match input.as_str() {
        Some(text) => decimal_quantize_case(text).unwrap_or_else(dec_error_text),
        None => "ERR:UnsupportedInput".to_owned(),
    };
    J::String(value)
}

fn price_arithmetic_value(input: &J) -> J {
    let value = match (
        input.get("peak").and_then(J::as_bool),
        input.get("hit").and_then(J::as_str),
        input.get("miss").and_then(J::as_str),
        input.get("output").and_then(J::as_str),
    ) {
        (Some(peak), Some(hit), Some(miss), Some(output)) => {
            price_arithmetic(peak, hit, miss, output).unwrap_or_else(dec_error_text)
        }
        _ => "ERR:UnsupportedInput".to_owned(),
    };
    J::String(value)
}

fn usage_count(value: &J) -> UsageCount {
    let J::Number(number) = value else {
        return UsageCount::Invalid;
    };
    let token = number.to_string();
    if token.contains(['.', 'e', 'E']) {
        return UsageCount::Invalid;
    }
    match ExactInteger::parse(&token) {
        Ok(exact) => UsageCount::Exact(exact),
        Err(_) => UsageCount::Invalid,
    }
}

fn adapter_price_value(input: &J) -> J {
    let model = input
        .get("model")
        .and_then(J::as_str)
        .unwrap_or("deepseek-flash");
    let usage_input = input.get("usage").cloned().unwrap_or(J::Null);
    let usage = Usage {
        prompt_tokens: usage_count(&usage_input["prompt_tokens"]),
        prompt_cache_hit_tokens: usage_input.get("prompt_cache_hit_tokens").map(usage_count),
        prompt_cache_miss_tokens: usage_input.get("prompt_cache_miss_tokens").map(usage_count),
        completion_tokens: usage_count(&usage_input["completion_tokens"]),
    };
    let at = pricing_instant(input.get("at"));
    match adapter_price(model, &usage, &at) {
        Some(cost) => json!({"value": cost}),
        None => json!({"value": null}),
    }
}

// ---------------------------------------------------------------------------
// deadline lifecycle matrix replay
// ---------------------------------------------------------------------------

fn error_kind(text: &str) -> LifecycleErrorKind {
    match text {
        "resolve" => LifecycleErrorKind::Resolve,
        "connect" => LifecycleErrorKind::Connect,
        "tls" => LifecycleErrorKind::Tls,
        "write" => LifecycleErrorKind::Write,
        "read" => LifecycleErrorKind::Read,
        "body_buffer" => LifecycleErrorKind::BodyBuffer,
        "shutdown_failed" => LifecycleErrorKind::ShutdownFailed,
        "tls_internal" => LifecycleErrorKind::TlsInternal,
        _ => LifecycleErrorKind::Backend,
    }
}

fn deadline_case(input: &J) -> J {
    // Mirrors the proven lib-test replay (`deadline_control_facts` in
    // provider/fake.rs) exactly: DeadlineLedger with manual foreign-fact
    // detection; corpus epochs are numeric, tickets are strings.
    let deadline = input.get("deadline_ms").and_then(J::as_u64).unwrap_or(0);
    let mut ledger =
        pg_agent_pump::provider::deadline::DeadlineLedger::new(Mono::from_millis(deadline));
    if input.get("main_registered").and_then(J::as_bool) != Some(false) {
        ledger.register_main();
    }
    let helpers = input
        .get("helpers")
        .and_then(J::as_array)
        .cloned()
        .unwrap_or_default()
        .iter()
        .filter_map(J::as_str)
        .map(HelperId::from)
        .collect::<Vec<_>>();
    for helper in &helpers {
        ledger.register_helper(helper.clone());
    }
    let original_ticket = input
        .get("original_ticket")
        .and_then(J::as_str)
        .unwrap_or("");
    let original_epoch = input.get("driver_epoch").and_then(J::as_u64).unwrap_or(0);
    let mut counts = serde_json::Map::new();
    let mut foreign = 0_u64;
    let empty = Vec::new();
    let events = input.get("events").and_then(J::as_array).unwrap_or(&empty);
    for event in events {
        let Some(kind) = event.get("type").and_then(J::as_str) else {
            continue;
        };
        let entry = counts.entry(kind.to_owned()).or_insert(J::from(0_u64));
        if let Some(count) = entry.as_u64() {
            *entry = J::from(count + 1);
        }
        let at = Mono::from_millis(event.get("at").and_then(J::as_u64).unwrap_or(0));
        match kind {
            "check" => {
                if let Some(phase) = event
                    .get("phase")
                    .and_then(J::as_str)
                    .and_then(Phase::parse)
                {
                    ledger.check(phase, at);
                }
            }
            "completion" => {
                let ticket_matches =
                    event.get("ticket").and_then(J::as_str) == Some(original_ticket);
                let epoch_matches =
                    event.get("driver_epoch").and_then(J::as_u64) == Some(original_epoch);
                if !ticket_matches || !epoch_matches {
                    foreign += 1;
                } else {
                    ledger.record_completion(at);
                }
            }
            "main_termination" => {
                ledger.record_main_termination(at);
            }
            "main_join" => {
                ledger.record_main_join(at);
            }
            "helper_termination" => {
                if let Some(helper) = event.get("helper").and_then(J::as_str) {
                    ledger.record_helper_termination(&HelperId::from(helper), at);
                }
            }
            "helper_join" => {
                if let Some(helper) = event.get("helper").and_then(J::as_str) {
                    ledger.record_helper_join(&HelperId::from(helper), at);
                }
            }
            "write_evidence" => {
                let evidence = match event.get("value").and_then(J::as_str) {
                    Some("zero_http_write_observed") => WriteEvidence::ZeroHttpWriteObserved,
                    Some("http_write_observed") => WriteEvidence::HttpWriteObserved,
                    _ => WriteEvidence::Indeterminate,
                };
                ledger.record_write_evidence(evidence);
            }
            "transport_error" | "tls_error_swallowed" => {
                let text = event.get("kind").and_then(J::as_str).unwrap_or(kind);
                ledger.record_error(Phase::Read, error_kind(text), at);
            }
            "clear_latch_attempt" => {
                ledger.record_clear_latch_attempt();
            }
            "shutdown" => {
                let phase = event
                    .get("phase")
                    .and_then(J::as_str)
                    .and_then(Phase::parse)
                    .unwrap_or(Phase::Write);
                ledger.record_shutdown(
                    phase,
                    at,
                    event.get("ok").and_then(J::as_bool) == Some(true),
                );
            }
            _ => {}
        }
    }
    ledger.finalize(ledger.join_deadline());
    let facts = ledger.lifecycle();
    let completion = match facts.completion {
        CompletionFact::Absent => json!({"timeliness": "absent"}),
        CompletionFact::Timely { at } => json!({"at": at.as_millis(), "timeliness": "timely"}),
        CompletionFact::Late { at } => json!({"at": at.as_millis(), "timeliness": "late"}),
    };
    let accounting = facts.accounting();
    let helper_joins = facts
        .joins
        .iter()
        .map(|(helper, at)| (helper.as_str().to_owned(), J::from(at.as_millis())))
        .collect::<serde_json::Map<_, _>>();
    let helper_terminations = facts
        .helper_terminations
        .iter()
        .map(|(helper, at)| (helper.as_str().to_owned(), J::from(at.as_millis())))
        .collect::<serde_json::Map<_, _>>();
    json!({
        "all_helpers_joined": facts.all_helpers_joined,
        "checks": facts.checks.iter().map(|check| {
            let mut item = json!({"phase": check.phase.as_str(), "at": check.at.as_millis()});
            match check.result {
                Check::Expired => item["result"] = json!("expired"),
                Check::Proceed { remaining_ms } => {
                    item["result"] = json!("proceed");
                    item["remaining_ms"] = json!(remaining_ms);
                }
            }
            item
        }).collect::<Vec<_>>(),
        "completion": completion,
        "event_counts": counts,
        "expired_at_phase": facts.expired_at_phase.map(|phase| phase.as_str()),
        "foreign_facts_ignored": foreign,
        "helper_joins": helper_joins,
        "helper_terminations": helper_terminations,
        "join_deadline_ms": facts.join_deadline.as_millis(),
        "join_timeout": facts.join_timeout,
        "known_not_sent_allowed": facts.known_not_sent_allowed(),
        "latch": {
            "clear_attempts": facts.latch.clear_attempts,
            "error_at": facts.latch.error_at.map(|at| at.as_millis()),
            "error_latched": facts.latch.error_at.is_some(),
            "expiry_at": facts.latch.expiry_at.map(|at| at.as_millis()),
            "expiry_latched": facts.latch.expiry_at.is_some(),
        },
        "lifecycle_accounting": {
            "active_unlock_allowed": accounting.active_unlock_allowed,
            "debt_retention_required": accounting.debt_retention_required,
            "finished_settle_write_allowed": accounting.finished_settle_write_allowed,
            "handle_facts_complete": accounting.handle_facts_complete,
            "permit_return_allowed": accounting.permit_return_allowed,
            "qualification_release_allowed": accounting.qualification_release_allowed,
        },
        "main_join": facts.main_join.map(|at| at.as_millis()),
        "main_termination": facts.main_termination.map(|at| at.as_millis()),
        "missing_confirmations": {
            "helpers": facts.missing_confirmations.helpers.iter().map(|(helper, missing)| json!({
                "helper": helper.as_str(),
                "missing": missing.iter().map(|kind| kind.as_str()).collect::<Vec<_>>(),
            })).collect::<Vec<_>>(),
            "main": facts.missing_confirmations.main.iter().map(|kind| kind.as_str()).collect::<Vec<_>>(),
        },
        "outcome_hint": facts.outcome_hint().as_str(),
        "process_exit_required": facts.process_exit_required(),
        "qualification_release_allowed": facts.release_allowed(),
        "shutdowns": facts.shutdowns.iter().map(|shutdown| json!({
            "at": shutdown.at.as_millis(), "ok": shutdown.ok,
        })).collect::<Vec<_>>(),
        "transport_error_kind": facts.transport_error_kind.map(|kind| kind.as_str()),
        "write_evidence": match facts.write_evidence {
            WriteEvidence::ZeroHttpWriteObserved => "zero_http_write_observed",
            WriteEvidence::HttpWriteObserved => "http_write_observed",
            WriteEvidence::Indeterminate => "indeterminate",
        },
    })
}

// ---------------------------------------------------------------------------
// secret boundaries
// ---------------------------------------------------------------------------

fn secret_case(input: &J) -> J {
    let sentinel = input
        .get("sentinel")
        .and_then(J::as_str)
        .map(str::to_owned)
        .or_else(|| std::env::var("PG_AGENT_C1_SENTINEL_SECRET").ok())
        .unwrap_or_default();
    let artifacts = input
        .get("artifacts")
        .and_then(J::as_array)
        .cloned()
        .unwrap_or_default()
        .iter()
        .map(|artifact| {
            let name = artifact
                .get("name")
                .and_then(J::as_str)
                .unwrap_or("artifact")
                .to_owned();
            let bytes = if let Some(hex) = artifact.get("text_hex").and_then(J::as_str) {
                hex_decode(hex).unwrap_or_default()
            } else {
                artifact
                    .get("text")
                    .and_then(J::as_str)
                    .unwrap_or("")
                    .as_bytes()
                    .to_vec()
            };
            (name, bytes)
        })
        .collect::<Vec<_>>();
    let environment = input
        .get("environment")
        .and_then(J::as_object)
        .map(|object| {
            object
                .iter()
                .filter_map(|(key, value)| {
                    value.as_str().map(|value| (key.clone(), value.to_owned()))
                })
                .collect::<BTreeMap<String, String>>()
        })
        .unwrap_or_default();
    let scan = scan_secret_boundaries(&sentinel, &artifacts, &environment);
    json!({
        "artifact_count": scan.artifact_count,
        "controlled_injection_present": scan.controlled_injection_present,
        "environment_leaks": scan.environment_leaks,
        "matches": scan.matches.iter().map(|(artifact, encoding)| json!({
            "artifact": artifact, "encoding": encoding,
        })).collect::<Vec<_>>(),
        "sentinel_present": scan.sentinel_present,
        "stripped_environment_keys": scan.stripped_environment_keys,
    })
}

// ---------------------------------------------------------------------------
// B0 fake full chain: build -> Fake scripted response -> interpret ->
// real HostJournal append/read -> build_history -> next build
// ---------------------------------------------------------------------------

fn append_payload(journal: &mut HostJournal, event: &str, effect: &str, payload: J) -> Option<()> {
    let payload = py(&payload)?;
    journal
        .append(
            event,
            effect,
            "0000000000000000000000000000000000000000000000000000000000000000",
            &payload,
            Some("run"),
            None,
        )
        .ok()?;
    Some(())
}

/// Additive C1 scripted-response evidence. Exactly the ten contract keys;
/// lifecycle timestamps and child-process facts are deliberately absent.
fn response_facts_json(facts: &TransportFacts) -> J {
    let result = match facts.result {
        TransportResult::Completed => "completed",
        TransportResult::DeadlineExceeded => "deadline_exceeded",
        TransportResult::TransportError { .. } => "transport_error",
    };
    let uncertainty = facts.uncertainty.reason().unwrap_or("certain");
    let metadata = &facts.response.metadata;
    let mut meta = serde_json::Map::new();
    meta.insert(
        "finish_reason".to_owned(),
        metadata.finish_reason.clone().map_or(J::Null, J::String),
    );
    meta.insert(
        "model".to_owned(),
        metadata.model.clone().map_or(J::Null, J::String),
    );
    meta.insert(
        "response_id".to_owned(),
        metadata.response_id.clone().map_or(J::Null, J::String),
    );
    meta.insert(
        "pricing_revision".to_owned(),
        metadata.pricing_revision.clone().map_or(J::Null, J::String),
    );
    // peak/cost_usd omitted when absent, exactly like provider metadata.
    if let Some(peak) = metadata.peak {
        meta.insert("peak".to_owned(), J::Bool(peak));
    }
    if let Some(cost) = &metadata.cost_usd {
        meta.insert("cost_usd".to_owned(), J::String(cost.clone()));
    }
    json!({
        "authorization_present": facts.authorization_present,
        "byte_length": facts.response.bytes.len(),
        "bytes_hex": hex_encode(&facts.response.bytes),
        "complete_body": facts.response.complete_body,
        "metadata": J::Object(meta),
        "result": result,
        "sha256": sha256_hex(&facts.response.bytes),
        "status": facts.response.status,
        "uncertainty": uncertainty,
        "wall_ms": facts.wall_ms,
    })
}

fn b0_chain_case(input: &J, scratch: &Path) -> J {
    let chain_id = input.get("id").and_then(J::as_str).unwrap_or("chain");
    let config_input =
        json!({"adapter_config": input.get("adapter_config").cloned().unwrap_or(J::Null)});
    let config = adapter_config(&config_input);
    let pins = py_list(input.get("pins"));
    let sentinel = std::env::var("PG_AGENT_C1_SENTINEL_SECRET").unwrap_or_default();
    let secret = Secret::new(sentinel);

    let Some(start_effect) = input.get("start_effect").and_then(py) else {
        return json!({"ok": false, "stage": "request1_build", "reason": "driver_protocol"});
    };
    let first = match build(&start_effect, &[], &pins, &config) {
        Ok(prepared) => prepared,
        Err(failure) => {
            return json!({"ok": false, "stage": "request1_build", "reason": failure.reason()});
        }
    };

    let safe_id = chain_id
        .chars()
        .map(|ch| {
            if ch.is_ascii_alphanumeric() || ch == '-' {
                ch
            } else {
                '_'
            }
        })
        .collect::<String>();
    let root = scratch.join(format!("chain-{safe_id}"));
    let first_bytes = response_bytes(input.get("first_response").unwrap_or(&J::Null));
    let script = FakeScript::complete(
        input
            .get("first_response")
            .and_then(|r| r.get("status"))
            .and_then(J::as_u64)
            .unwrap_or(200) as u16,
        first_bytes,
    );
    let mut backend = FakeTransport::new(&root, script);
    let mut cx = SendContext::new(DeadlineGuard::new(
        Mono::from_millis(5_000),
        TicketId::from("ticket-c1-driver"),
        DriverEpoch::from("epoch-c1-driver"),
    ));
    // Explicit deterministic monotonic clock: owner deadline 5000ms, ticks
    // start at 10ms and advance 1ms per read; no wall-clock dependence.
    let mut first_tick = 10_u64;
    let mut first_now = || {
        first_tick += 1;
        Mono::from_millis(first_tick)
    };
    let (first_call, mut first_facts) =
        send_with_clock(first, &mut cx, &mut backend, &secret, &mut first_now);
    // Scripted deterministic evidence: wall_ms comes from the explicit case
    // input, never from measured wall-clock/monotonic time.
    first_facts.wall_ms = input
        .get("first_response")
        .and_then(|response| response.get("wall_ms"))
        .and_then(J::as_u64)
        .unwrap_or(0);
    let first_at = pricing_instant(
        input
            .get("first_response")
            .and_then(|response| response.get("priced_at")),
    );
    let first_outcome = match interpret(&first_call, first_facts, first_at) {
        DispatchOutcome::Responded { facts, .. } => facts,
        _ => {
            return json!({"ok": false, "stage": "first_interpret", "reason": "transport_incomplete"});
        }
    };
    let first_tool_calls = first_outcome
        .tool_calls
        .as_ref()
        .is_some_and(|calls| !calls.view().is_null());
    if first_outcome.class.as_str() != "success" || !first_tool_calls {
        return json!({
            "ok": false,
            "stage": "first_interpret",
            "outcome": outcome_json(&first_outcome),
        });
    }

    let journal_path = root.join("history.jsonl");
    let Ok(mut journal) = HostJournal::open(&journal_path) else {
        return json!({"ok": false, "stage": "journal", "reason": "open_failed"});
    };
    let seed_messages = input
        .get("start_effect")
        .and_then(|effect| effect.get("request"))
        .and_then(|request| request.get("input"))
        .and_then(|source| source.get("messages"))
        .cloned()
        .unwrap_or(J::Null);
    let start_record = format!("{chain_id}.start");
    if append_payload(
        &mut journal,
        "effect_prepared",
        &start_record,
        json!({
            "kind": "model_call", "request": null, "claim": null,
            "seed_messages": seed_messages, "appended_messages": [],
        }),
    )
    .is_none()
    {
        return json!({"ok": false, "stage": "journal", "reason": "append_failed"});
    }
    let assistant_json = first_outcome
        .assistant_message
        .as_ref()
        .and_then(sv)
        .unwrap_or(J::Null);
    let parent = input
        .get("parent_effect_id")
        .and_then(J::as_str)
        .map(str::to_owned)
        .unwrap_or_else(|| format!("{chain_id}.model1"));
    if append_payload(
        &mut journal,
        "dispatch_finished",
        &parent,
        json!({
            "kind": "model_call", "request": null, "claim": null, "outcome": null,
            "http_status": null, "raw_response_base64": null, "wall_ms": null, "mapping": null,
            "assistant_message": assistant_json, "tool_calls": null, "reason": null,
        }),
    )
    .is_none()
    {
        return json!({"ok": false, "stage": "journal", "reason": "append_failed"});
    }
    let tool_record = format!("{chain_id}.tool1");
    if append_payload(
        &mut journal,
        "dispatch_finished",
        &tool_record,
        json!({
            "kind": "tool_call", "request": null, "claim": null, "outcome": null,
            "tool_result": null, "tool_message": input.get("tool_message").cloned().unwrap_or(J::Null),
            "parent_effect_id": parent, "ordinal": 0, "reason": null,
        }),
    )
    .is_none()
    {
        return json!({"ok": false, "stage": "journal", "reason": "append_failed"});
    }
    let records = journal.records_for_run(&JournalText::from_text("run"));
    let _ = journal.close();
    let history = build_history(&records);

    let Some(continuation_effect) = input.get("continuation_effect").and_then(py) else {
        return json!({"ok": false, "stage": "request2_build", "reason": "driver_protocol"});
    };
    let second = match build(&continuation_effect, &history, &pins, &config) {
        Ok(prepared) => prepared,
        Err(failure) => {
            return json!({"ok": false, "stage": "request2_build", "reason": failure.reason()});
        }
    };
    let final_bytes = response_bytes(input.get("final_response").unwrap_or(&J::Null));
    let final_script = FakeScript::complete(
        input
            .get("final_response")
            .and_then(|r| r.get("status"))
            .and_then(J::as_u64)
            .unwrap_or(200) as u16,
        final_bytes,
    );
    let mut final_backend = FakeTransport::new(&root, final_script);
    let mut final_cx = SendContext::new(DeadlineGuard::new(
        Mono::from_millis(5_000),
        TicketId::from("ticket-c1-driver"),
        DriverEpoch::from("epoch-c1-driver"),
    ));
    let mut final_tick = 10_u64;
    let mut final_now = || {
        final_tick += 1;
        Mono::from_millis(final_tick)
    };
    let (second_call, mut final_facts) = send_with_clock(
        second,
        &mut final_cx,
        &mut final_backend,
        &secret,
        &mut final_now,
    );
    final_facts.wall_ms = input
        .get("final_response")
        .and_then(|response| response.get("wall_ms"))
        .and_then(J::as_u64)
        .unwrap_or(0);
    let final_at = pricing_instant(
        input
            .get("final_response")
            .and_then(|response| response.get("priced_at")),
    );
    let final_outcome = match interpret(&second_call, final_facts, final_at) {
        DispatchOutcome::Responded { facts, .. } => facts,
        _ => {
            return json!({"ok": false, "stage": "final_interpret", "reason": "transport_incomplete"});
        }
    };

    let history_json = PythonValue::array(history)
        .canonical_bytes()
        .ok()
        .and_then(|raw| serde_json::from_slice(&raw).ok())
        .unwrap_or(J::Null);
    let mut golden_evidence = Vec::new();
    let empty = Vec::new();
    let golden_ids = input
        .get("golden_case_ids")
        .and_then(J::as_array)
        .unwrap_or(&empty);
    for (index, bytes) in [&first_call.request_bytes, &second_call.request_bytes]
        .into_iter()
        .enumerate()
    {
        let case_id = golden_ids.get(index).and_then(J::as_str).unwrap_or("");
        golden_evidence.push(json!({
            "case_id": case_id,
            "byte_length": bytes.len(),
            "sha256": sha256_hex(bytes),
        }));
    }
    json!({
        "ok": true,
        "first_outcome_class": first_outcome.class.as_str(),
        "final_outcome_class": final_outcome.class.as_str(),
        "history": history_json,
        "request1": prepared_json(&first_call),
        "request2": prepared_json(&second_call),
        "first_response_facts": response_facts_json(&first_outcome.transport_facts),
        "final_response_facts": response_facts_json(&final_outcome.transport_facts),
        "golden": golden_evidence,
    })
}

// ---------------------------------------------------------------------------

fn fake_lifecycle_case(input: &J, scratch: &Path) -> J {
    let scenario = input.get("scenario").and_then(J::as_str).unwrap_or("");
    if !matches!(
        scenario,
        "baseline_completion"
            | "delayed_completion"
            | "no_completion_hang"
            | "eof_no_output"
            | "eof_partial_output"
            | "foreign_ticket"
            | "foreign_epoch"
            | "join_timeout_residual_pipe"
    ) {
        return error_shape("unknown_fake_lifecycle_scenario");
    }
    let body_hex = input
        .get("response_body_hex")
        .and_then(J::as_str)
        .unwrap_or("");
    let Some(body) = hex_decode(body_hex) else {
        return error_shape("fake_lifecycle_bad_body");
    };
    let status = input
        .get("response_status")
        .and_then(J::as_u64)
        .unwrap_or(0) as u16;
    if !(100..=599).contains(&status) {
        return error_shape("fake_lifecycle_bad_status");
    }
    let mut script = FakeScript::complete(status, body);
    let Some(exit_code) = input.get("exit_code").and_then(J::as_u64) else {
        return error_shape("fake_lifecycle_missing_exit_code");
    };
    let Some(delay_ms_input) = input.get("delay_ms").and_then(J::as_u64) else {
        return error_shape("fake_lifecycle_missing_delay");
    };
    script.exit_code = exit_code as i32;
    script.delay_ms = delay_ms_input;
    script.stdout_prefix = input
        .get("stdout_prefix")
        .and_then(J::as_u64)
        .map(|v| v as usize);
    script.consumes_stdin = input.get("consumes_stdin").and_then(J::as_bool) == Some(true);
    script.write = match input.get("write").and_then(J::as_str) {
        Some("full") => FakeWrite::Full,
        Some("zero") => FakeWrite::Zero,
        Some("indeterminate") => FakeWrite::Indeterminate,
        _ => return error_shape("fake_lifecycle_bad_write"),
    };
    script.behavior = match input.get("behavior").and_then(J::as_str) {
        Some("complete_response") => FakeChildBehavior::CompleteResponse,
        Some("nonzero_exit") => FakeChildBehavior::NonzeroExit,
        Some("no_output") => FakeChildBehavior::NoOutput,
        Some("hang") => FakeChildBehavior::Hang,
        Some("residual_pipe") => FakeChildBehavior::CompleteResponseWithResidualPipe,
        _ => return error_shape("fake_lifecycle_bad_behavior"),
    };
    script.completion_ticket = input
        .get("completion_ticket")
        .and_then(J::as_str)
        .map(str::to_owned);
    script.completion_driver_epoch = input
        .get("completion_epoch")
        .and_then(J::as_str)
        .map(str::to_owned);
    let Some(deadline_ms) = input.get("deadline_ms").and_then(J::as_u64) else {
        return error_shape("fake_lifecycle_missing_deadline");
    };
    let original_ticket = input
        .get("original_ticket")
        .and_then(J::as_str)
        .unwrap_or("");
    let original_epoch = input
        .get("original_epoch")
        .and_then(J::as_str)
        .unwrap_or("");
    let provenance = input
        .get("completion_provenance")
        .and_then(J::as_str)
        .unwrap_or("");
    if deadline_ms == 0
        || original_ticket.is_empty()
        || original_epoch.is_empty()
        || (!matches!(scenario, "foreign_ticket" | "foreign_epoch") && provenance != "original")
        || (scenario == "delayed_completion" && script.delay_ms == 0)
        || (scenario == "join_timeout_residual_pipe"
            && script.behavior != FakeChildBehavior::CompleteResponseWithResidualPipe)
        || (scenario == "foreign_ticket"
            && (provenance != "foreign_ticket"
                || script.completion_ticket.is_none()
                || script.completion_driver_epoch.is_none()
                || script.completion_ticket.as_deref() == Some(original_ticket)
                || script.completion_driver_epoch.as_deref() != Some(original_epoch)))
        || (scenario == "foreign_epoch"
            && (provenance != "foreign_epoch"
                || script.completion_ticket.is_none()
                || script.completion_driver_epoch.is_none()
                || script.completion_ticket.as_deref() != Some(original_ticket)
                || script.completion_driver_epoch.as_deref() == Some(original_epoch)))
        || (!matches!(scenario, "foreign_ticket" | "foreign_epoch")
            && (script.completion_ticket.is_some() || script.completion_driver_epoch.is_some()))
        || (matches!(scenario, "baseline_completion" | "delayed_completion")
            && script.behavior != FakeChildBehavior::CompleteResponse)
        || (scenario == "no_completion_hang" && script.behavior != FakeChildBehavior::Hang)
        || (scenario == "eof_no_output" && script.behavior != FakeChildBehavior::NoOutput)
        || (scenario == "eof_partial_output"
            && (script.behavior != FakeChildBehavior::NonzeroExit
                || script.stdout_prefix.is_none()
                || script.stdout_prefix >= Some(script.stdout.len())))
        || (script.behavior == FakeChildBehavior::CompleteResponse && script.exit_code != 0)
        || (script.behavior == FakeChildBehavior::CompleteResponseWithResidualPipe
            && script.exit_code != 0)
        || (script.behavior == FakeChildBehavior::NonzeroExit && script.exit_code == 0)
        || script.write != FakeWrite::Full
        || !script.consumes_stdin
    {
        return error_shape("fake_lifecycle_bad_combination");
    }
    let effect_value = json!({"request":{"cause":"start","input":{"messages":[{"role":"user","content":"x"}]},"reserve":{"tokens":10000}}});
    let Some(effect) = py(&effect_value) else {
        return error_shape("fake_lifecycle_effect");
    };
    let config = AdapterConfig {
        credentials_present: true,
        body_byte_ceiling: None,
        timeout_s: 30.0,
    };
    let prepared = match build(&effect, &[], &[], &config) {
        Ok(prepared) => prepared,
        Err(failure) => return error_shape(failure.reason()),
    };
    let root = scratch.join(format!("fake-lifecycle-{scenario}"));
    let mut backend = FakeTransport::new(&root, script);
    let mut cx = SendContext::new(DeadlineGuard::new(
        Mono::from_millis(deadline_ms),
        TicketId::from(original_ticket),
        DriverEpoch::from(original_epoch),
    ));
    let mut tick = 10_u64;
    let mut now = || {
        tick += 1;
        Mono::from_millis(tick)
    };
    let sentinel = std::env::var("PG_AGENT_C1_SENTINEL_SECRET").unwrap_or_default();
    let secret = Secret::new(sentinel);
    let (_call, facts) = send_with_clock(prepared, &mut cx, &mut backend, &secret, &mut now);
    let lifecycle = facts.lifecycle;
    let accounting = lifecycle.accounting();
    let result = match facts.result {
        TransportResult::Completed => "completed",
        TransportResult::DeadlineExceeded => "deadline_exceeded",
        TransportResult::TransportError { .. } => "transport_error",
    };
    let uncertainty = match facts.uncertainty {
        SendUncertainty::Certain => "certain",
        SendUncertainty::DeadlineExpired => "deadline_exceeded",
        SendUncertainty::TransportError => "transport_error",
        SendUncertainty::LifecycleIncomplete => "lifecycle_incomplete",
        SendUncertainty::JoinTimeout => "join_timeout",
        SendUncertainty::WriteIndeterminate => "write_indeterminate",
        SendUncertainty::BackendContradiction => "backend_outcome_contradictory",
        SendUncertainty::ResponseIncomplete => "response_incomplete",
        SendUncertainty::InterpretPreExpired => "interpret_pre_deadline_exceeded",
        SendUncertainty::InterpretPostExpired => "interpret_post_deadline_exceeded",
    };
    let completion = match lifecycle.completion {
        CompletionFact::Absent => "absent",
        CompletionFact::Timely { .. } => "timely",
        CompletionFact::Late { .. } => "late",
    };
    let registered = lifecycle
        .registered_helpers
        .iter()
        .map(|h| h.as_str().to_owned())
        .collect::<Vec<_>>();
    let helper_joined = lifecycle
        .joins
        .keys()
        .map(|h| h.as_str().to_owned())
        .collect::<Vec<_>>();
    let helper_terminated = lifecycle
        .helper_terminations
        .keys()
        .map(|h| h.as_str().to_owned())
        .collect::<Vec<_>>();
    json!({
        "scenario": scenario,
        "transport_result": result,
        "uncertainty": uncertainty,
        "write_evidence": lifecycle.write_evidence.as_str(),
        "completion": completion,
        "expired_at_phase": lifecycle.expired_at_phase.map(|phase| phase.as_str()),
        "foreign_facts_ignored": lifecycle.foreign_facts_ignored,
        "main_registered": lifecycle.main_registered,
        "main_termination_present": lifecycle.main_termination.is_some(),
        "main_join_present": lifecycle.main_join.is_some(),
        "registered_helpers": registered,
        "helper_terminations_present": helper_terminated,
        "helper_joins_present": helper_joined,
        "all_helpers_joined": lifecycle.all_helpers_joined,
        "handle_facts_complete": lifecycle.handle_facts_complete(),
        "join_timeout": lifecycle.join_timeout,
        "process_exit_required": lifecycle.process_exit_required(),
        "lifecycle_accounting": {
            "active_unlock_allowed": accounting.active_unlock_allowed,
            "debt_retention_required": accounting.debt_retention_required,
            "finished_settle_write_allowed": accounting.finished_settle_write_allowed,
            "handle_facts_complete": accounting.handle_facts_complete,
            "permit_return_allowed": accounting.permit_return_allowed,
            "qualification_release_allowed": accounting.qualification_release_allowed,
        },
        "shutdown_present": !lifecycle.shutdowns.is_empty(),
        "response": {
            "status": facts.response.status,
            "byte_length": facts.response.bytes.len(),
            "sha256": sha256_hex(&facts.response.bytes),
            "complete_body": facts.response.complete_body,
        },
        "authorization_present": facts.authorization_present,
    })
}

// dispatch / protocol
// ---------------------------------------------------------------------------

fn dispatch(row: &J, scratch: &Path, sequence: usize) -> J {
    let input = row.get("input").unwrap_or(row);
    let kind = row.get("kind").and_then(J::as_str).unwrap_or("");
    match kind {
        "build" => build_case(row, input),
        "projection_byte" | "byte" => projection_byte_case(input),
        "projection_table" | "table" => projection_table_case(row, input),
        "interpret" => interpret_case(input),
        "history_next" => history_next_case(input, scratch, sequence),
        "decimal_quantize" => json!({"value": quantize_value(input)}),
        "quantize" => quantize_value(input),
        "price_arithmetic" => json!({"value": price_arithmetic_value(input)}),
        "price" => price_arithmetic_value(input),
        "adapter_price" => adapter_price_value(input),
        "deadline" => deadline_case(input),
        "fake_lifecycle" => fake_lifecycle_case(input, scratch),
        "secret" => secret_case(input),
        "b0_chain" | "chain" => b0_chain_case(input, scratch),
        _ => error_shape("unknown_control_kind"),
    }
}

fn scratch_root(output: &Path) -> PathBuf {
    let nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|duration| duration.as_nanos())
        .unwrap_or(0);
    let name = output
        .file_name()
        .and_then(|name| name.to_str())
        .unwrap_or("c1");
    output.with_file_name(format!("{name}.c1scratch-{}-{nanos}", std::process::id()))
}

fn run() -> Result<(), String> {
    let args = std::env::args().collect::<Vec<_>>();
    if args.len() != 3 {
        return Err("usage: c1_contract_driver <input.jsonl> <output.jsonl>".to_owned());
    }
    let input_path = Path::new(&args[1]);
    let output_path = Path::new(&args[2]);
    let source = std::fs::File::open(input_path).map_err(|_| "input_open_failed".to_owned())?;
    let mut sink = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(output_path)
        .map_err(|_| "output_exists_or_unwritable".to_owned())?;
    let scratch = scratch_root(output_path);
    std::fs::DirBuilder::new()
        .recursive(true)
        .mode(0o700)
        .create(&scratch)
        .map_err(|_| "scratch_create_failed".to_owned())?;

    let mut reader = std::io::BufReader::new(source);
    let mut sequence = 0_usize;
    loop {
        let mut line = Vec::new();
        let read = reader
            .read_until(b'\n', &mut line)
            .map_err(|_| "input_read_failed".to_owned())?;
        if read == 0 {
            break;
        }
        if line.len() > 64 * 1024 * 1024 {
            return Err("input_line_budget".to_owned());
        }
        while matches!(line.last(), Some(b'\n' | b'\r')) {
            line.pop();
        }
        if line.iter().all(|byte| byte.is_ascii_whitespace()) {
            continue;
        }
        sequence += 1;
        let row = serde_json::from_slice::<J>(&line).unwrap_or(J::Null);
        let case_id = row
            .get("case_id")
            .and_then(J::as_str)
            .or_else(|| row.get("id").and_then(J::as_str))
            .map(str::to_owned);
        let family = row.get("family").cloned().unwrap_or(J::Null);
        let output = std::panic::catch_unwind(AssertUnwindSafe(|| {
            if row.is_object() {
                dispatch(&row, &scratch, sequence)
            } else {
                error_shape("driver_protocol")
            }
        }))
        .unwrap_or_else(|_| error_shape("driver_panic"));
        let frame = json!({"case_id": case_id, "family": family, "output": output});
        let mut raw = serde_json::to_vec(&frame).map_err(|_| "output_encode_failed".to_owned())?;
        raw.push(b'\n');
        sink.write_all(&raw)
            .map_err(|_| "output_write_failed".to_owned())?;
    }
    sink.sync_all()
        .map_err(|_| "output_sync_failed".to_owned())?;
    Ok(())
}

fn main() {
    match run() {
        Ok(()) => std::process::exit(0),
        Err(reason) => {
            eprintln!("c1_contract_driver: {reason}");
            std::process::exit(2);
        }
    }
}
