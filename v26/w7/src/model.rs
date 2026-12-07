//! W7 spike-only closed JSON model. No production schema authority.
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};
use sha2::{Digest, Sha256};
use std::collections::BTreeSet;

pub const W7_REQUEST_SCHEMA: &str = "v26-w7-chain-request-v1";
pub const W7_RESPONSE_SCHEMA: &str = "v26-w7-batch-response-v1";
pub const W7_RECEIPT_SCHEMA: &str = "v26-w7-committed-receipt-v1";
pub const W7_ENVELOPE_SCHEMA: &str = "v26-w7-committed-envelope-v1";
pub const W7_REPLAY_SCHEMA: &str = "v26-w7-replay-input-v1";
pub const AUTHORIZATION_BOUNDARY: &str = "spike_only_not_production";

pub fn sha256_hex(bytes: &[u8]) -> String {
    let mut out = String::with_capacity(64);
    for byte in Sha256::digest(bytes) {
        use std::fmt::Write;
        write!(&mut out, "{byte:02x}").expect("writing to String cannot fail");
    }
    out
}

/// Canonical JSON is compact UTF-8 with lexicographically ordered object keys,
/// no insignificant whitespace, no floats, and serde_json's standard escapes.
pub fn canonical_json<T: Serialize>(value: &T) -> Result<Vec<u8>, String> {
    let value = serde_json::to_value(value).map_err(|e| format!("canonicalization: {e}"))?;
    reject_noncanonical_numbers(&value)?;
    serde_json::to_vec(&value).map_err(|e| format!("canonicalization: {e}"))
}

fn reject_noncanonical_numbers(value: &Value) -> Result<(), String> {
    match value {
        Value::Number(n) if n.is_f64() => Err("floating point numbers are forbidden".into()),
        Value::Array(items) => items.iter().try_for_each(reject_noncanonical_numbers),
        Value::Object(fields) => fields.values().try_for_each(reject_noncanonical_numbers),
        _ => Ok(()),
    }
}

pub fn parse_duplicate_rejecting(bytes: &[u8]) -> Result<Value, Error> {
    v26_integration_host::model::parse_json_duplicate_rejecting(bytes).map_err(|e| {
        Error::new(
            if e.kind == "duplicate_object_member" {
                "duplicate_object_member"
            } else {
                "malformed_json"
            },
            e.to_string(),
        )
    })
}

pub fn closed_object<'a>(
    value: &'a Value,
    allowed: &[&str],
    path: &str,
) -> Result<&'a Map<String, Value>, Error> {
    let object = value
        .as_object()
        .ok_or_else(|| Error::new("invalid_shape", format!("{path} must be an object")))?;
    let allowed: BTreeSet<&str> = allowed.iter().copied().collect();
    for key in object.keys() {
        if !allowed.contains(key.as_str()) {
            return Err(Error::new(
                "unknown_field",
                format!("{path}.{key} is not allowed"),
            ));
        }
    }
    Ok(object)
}

pub fn string<'a>(object: &'a Map<String, Value>, key: &str, path: &str) -> Result<&'a str, Error> {
    object
        .get(key)
        .and_then(Value::as_str)
        .filter(|s| !s.is_empty())
        .ok_or_else(|| {
            Error::new(
                "missing_or_invalid_field",
                format!("{path}.{key} must be a nonempty string"),
            )
        })
}

pub fn sha<'a>(object: &'a Map<String, Value>, key: &str, path: &str) -> Result<&'a str, Error> {
    let value = string(object, key, path)?;
    if value.len() == 64
        && value
            .bytes()
            .all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'))
    {
        Ok(value)
    } else {
        Err(Error::new(
            "invalid_digest",
            format!("{path}.{key} must be lowercase sha256"),
        ))
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Error {
    pub code: String,
    pub detail: String,
    pub stage: String,
}

impl Error {
    pub fn new(code: impl Into<String>, detail: impl Into<String>) -> Self {
        Self {
            code: code.into(),
            detail: detail.into(),
            stage: "request_validation".into(),
        }
    }
    pub fn stage(mut self, stage: impl Into<String>) -> Self {
        self.stage = stage.into();
        self
    }
}

impl std::fmt::Display for Error {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{} at {}: {}", self.code, self.stage, self.detail)
    }
}
impl std::error::Error for Error {}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct PinSnapshot {
    pub pin_id: String,
    pub provider_fiber: String,
    pub provider_episode: String,
    pub contract_digest: String,
    pub artifact_digest: String,
    pub epoch: u64,
    pub status: String,
}

impl PinSnapshot {
    pub fn parse(value: &Value) -> Result<Self, Error> {
        let o = closed_object(
            value,
            &[
                "pin_id",
                "provider_fiber",
                "provider_episode",
                "contract_digest",
                "artifact_digest",
                "epoch",
                "status",
            ],
            "$.pin",
        )?;
        let epoch = o
            .get("epoch")
            .and_then(Value::as_u64)
            .ok_or_else(|| Error::new("invalid_epoch", "$.pin.epoch must be u64"))?;
        let pin = Self {
            pin_id: string(o, "pin_id", "$.pin")?.into(),
            provider_fiber: string(o, "provider_fiber", "$.pin")?.into(),
            provider_episode: string(o, "provider_episode", "$.pin")?.into(),
            contract_digest: sha(o, "contract_digest", "$.pin")?.into(),
            artifact_digest: sha(o, "artifact_digest", "$.pin")?.into(),
            epoch,
            status: string(o, "status", "$.pin")?.into(),
        };
        // Epoch/status policy is intentionally deferred to per-case pin validation
        // so semantic-negative vectors do not abort an otherwise valid batch.
        Ok(pin)
    }
}

#[derive(Clone, Debug)]
pub struct ChainRequest {
    pub case_id: String,
    pub execution_id: String,
    pub attempt: u32,
    pub input_hex: String,
    pub input: Vec<u8>,
    /// Harness-only override for B's input; None preserves normal A-output invoke.
    pub body_b_input_override: Option<Vec<u8>>,
    pub artifact_digest_a: String,
    pub artifact_digest_b: String,
    pub budget: v26_integration_host::model::BudgetContext,
    pub pin: PinSnapshot,
    pub request_sha256: String,
}

impl ChainRequest {
    pub fn parse(bytes: &[u8], expected_case_id: Option<&str>) -> Result<Self, Error> {
        let value = parse_duplicate_rejecting(bytes)?;
        let o = closed_object(
            &value,
            &[
                "schema_version",
                "case_id",
                "execution_id",
                "attempt",
                "input",
                "body_b_input_override_hex",
                "artifact_digest_a",
                "artifact_digest_b",
                "budget_context",
                "pin",
            ],
            "$",
        )?;
        if o.get("schema_version").and_then(Value::as_str) != Some(W7_REQUEST_SCHEMA) {
            return Err(Error::new(
                "invalid_schema_version",
                "$.schema_version mismatch",
            ));
        }
        let case_id = string(o, "case_id", "$")?.to_string();
        if let Some(expected) = expected_case_id {
            if expected != case_id {
                return Err(Error::new(
                    "case_id_mismatch",
                    "request case_id differs from harness case",
                ));
            }
        }
        let execution_id = string(o, "execution_id", "$")?.to_string();
        if !v26_integration_host::model::is_canonical_uuid_text(&execution_id) {
            return Err(Error::new(
                "invalid_execution_id",
                "$.execution_id must be canonical lowercase UUID",
            ));
        }
        let attempt = o
            .get("attempt")
            .and_then(Value::as_u64)
            .and_then(|n| u32::try_from(n).ok())
            .filter(|n| *n > 0)
            .ok_or_else(|| Error::new("invalid_attempt", "$.attempt must be positive u32"))?;
        let input_hex = o
            .get("input")
            .and_then(Value::as_str)
            .ok_or_else(|| {
                Error::new(
                    "invalid_input_hex",
                    "$.input must be a hex string (empty is valid)",
                )
            })?
            .to_string();
        let input = v26_integration_host::model::hex_decode_lower(&input_hex).map_err(|_| {
            Error::new(
                "invalid_input_hex",
                "$.input must be even-length lowercase hex",
            )
        })?;
        let body_b_input_override = match o.get("body_b_input_override_hex") {
            None => None,
            Some(Value::String(text)) => Some(
                v26_integration_host::model::hex_decode_lower(text).map_err(|_| {
                    Error::new(
                        "invalid_input_hex",
                        "$.body_b_input_override_hex must be even-length lowercase hex",
                    )
                })?,
            ),
            Some(_) => {
                return Err(Error::new(
                    "invalid_input_hex",
                    "$.body_b_input_override_hex must be a hex string",
                ))
            }
        };
        let artifact_digest_a = sha(o, "artifact_digest_a", "$")?.to_string();
        let artifact_digest_b = sha(o, "artifact_digest_b", "$")?.to_string();
        let pin = PinSnapshot::parse(
            o.get("pin")
                .ok_or_else(|| Error::new("missing_required_field", "$.pin"))?,
        )?;
        let budget_value = o
            .get("budget_context")
            .cloned()
            .ok_or_else(|| Error::new("missing_required_field", "$.budget_context"))?;
        let budget = parse_budget(&budget_value)?;
        if budget.max_nesting_depth != 0 {
            return Err(Error::new(
                "host_import_forbidden",
                "$.budget_context.max_nesting_depth must be 0",
            ));
        }
        if budget.host_sql_time_limit != 0
            || budget.host_sql_row_limit != 0
            || budget.host_sql_bytes_limit != 0
        {
            return Err(Error::new(
                "host_import_forbidden",
                "host SQL budgets must be zero for zero-import W7",
            ));
        }
        Ok(Self {
            case_id,
            execution_id,
            attempt,
            input_hex,
            input,
            body_b_input_override,
            artifact_digest_a,
            artifact_digest_b,
            budget,
            pin,
            request_sha256: sha256_hex(bytes),
        })
    }
}

pub fn deserialize_closed<T: serde::de::DeserializeOwned>(
    value: &Value,
    path: &str,
) -> Result<T, Error> {
    serde_json::from_value(value.clone())
        .map_err(|e| Error::new("invalid_shape", format!("{path}: {e}")))
}

fn parse_budget(value: &Value) -> Result<v26_integration_host::model::BudgetContext, Error> {
    use v26_integration_host::model::BudgetContext;
    let o = closed_object(value, &BudgetContext::field_names(), "$.budget_context")?;
    let number = |key: &str| -> Result<u64, Error> {
        o.get(key).and_then(Value::as_u64).ok_or_else(|| {
            Error::new(
                "invalid_budget_context",
                format!("$.budget_context.{key} must be u64"),
            )
        })
    };
    let wall_clock_deadline = o
        .get("wall_clock_deadline")
        .and_then(Value::as_i64)
        .ok_or_else(|| {
            Error::new(
                "invalid_budget_context",
                "$.budget_context.wall_clock_deadline must be i64",
            )
        })?;
    let max_nesting_depth = u32::try_from(number("max_nesting_depth")?)
        .map_err(|_| Error::new("invalid_budget_context", "max_nesting_depth exceeds u32"))?;
    Ok(BudgetContext {
        wall_clock_deadline,
        fuel_limit: number("fuel_limit")?,
        guest_memory_limit: number("guest_memory_limit")?,
        table_limit: number("table_limit")?,
        host_sql_time_limit: number("host_sql_time_limit")?,
        host_sql_row_limit: number("host_sql_row_limit")?,
        host_sql_bytes_limit: number("host_sql_bytes_limit")?,
        input_bytes_limit: number("input_bytes_limit")?,
        output_bytes_limit: number("output_bytes_limit")?,
        compile_time_limit: number("compile_time_limit")?,
        instantiation_time_limit: number("instantiation_time_limit")?,
        serialization_bytes_limit: number("serialization_bytes_limit")?,
        max_nesting_depth,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn duplicate_keys_rejected() {
        assert_eq!(
            parse_duplicate_rejecting(br#"{"a":1,"a":2}"#)
                .unwrap_err()
                .code,
            "duplicate_object_member"
        );
    }
    #[test]
    fn canonical_keys_sorted() {
        assert_eq!(
            canonical_json(&serde_json::json!({"b":1,"a":2})).unwrap(),
            br#"{"a":2,"b":1}"#
        );
    }
}
