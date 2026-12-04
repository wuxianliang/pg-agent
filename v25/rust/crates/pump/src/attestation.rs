//! Pure M1 artifact-attestation validation.  This module performs no file-system,
//! network, database, launcher, or approval authority access; callers supply the
//! schema and attestation bytes explicitly.

use serde_json::Value;
use std::collections::BTreeSet;
use std::path::Path;

use crate::registry::sha256_hex;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct AttestationRejection {
    pub reason: &'static str,
}

pub type Result<T> = std::result::Result<T, AttestationRejection>;

fn reject<T>(reason: &'static str) -> Result<T> {
    Err(AttestationRejection { reason })
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ValidatedAttestation {
    pub attestation_sha256: String,
    pub schema_sha256: String,
    pub registry_revision: String,
    pub approved_snapshot_sha256: String,
    pub launcher_sha256: String,
    pub languages: Vec<String>,
}

fn type_matches(kind: &str, value: &Value) -> bool {
    match kind {
        "object" => value.is_object(),
        "array" => value.is_array(),
        "string" => value.is_string(),
        "integer" => value.as_i64().is_some() || value.as_u64().is_some(),
        "number" => value.is_number(),
        "boolean" => value.is_boolean(),
        "null" => value.is_null(),
        _ => false,
    }
}

fn sha_shape(text: &str) -> bool {
    text.len() == 64
        && text
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

fn validate_node(
    schema: &Value,
    value: &Value,
    root: &Value,
) -> std::result::Result<(), &'static str> {
    if let Some(reference) = schema.get("$ref").and_then(Value::as_str) {
        let Some(path) = reference.strip_prefix("#/") else {
            return Err("attestation_schema");
        };
        let mut target = root;
        for part in path.split('/') {
            target = target.get(part).ok_or("attestation_schema")?;
        }
        return validate_node(target, value, root);
    }
    if let Some(expected) = schema.get("const") {
        if value != expected {
            return Err("attestation_schema");
        }
    }
    if let Some(choices) = schema.get("enum").and_then(Value::as_array) {
        if !choices.iter().any(|choice| choice == value) {
            return Err("attestation_schema");
        }
    }
    if let Some(choices) = schema.get("oneOf").and_then(Value::as_array) {
        let matches = choices
            .iter()
            .filter(|choice| validate_node(choice, value, root).is_ok())
            .count();
        if matches != 1 {
            return Err("attestation_schema");
        }
    }
    match schema.get("type") {
        Some(Value::String(kind)) if !type_matches(kind, value) => {
            return Err("attestation_schema");
        }
        Some(Value::Array(kinds)) => {
            if !kinds
                .iter()
                .filter_map(Value::as_str)
                .any(|kind| type_matches(kind, value))
            {
                return Err("attestation_schema");
            }
        }
        _ => {}
    }
    if let Some(text) = value.as_str() {
        if let Some(min) = schema.get("minLength").and_then(Value::as_u64) {
            if (text.len() as u64) < min {
                return Err("attestation_schema");
            }
        }
        if schema.get("pattern").and_then(Value::as_str) == Some("^[0-9a-f]{64}$")
            && !sha_shape(text)
        {
            return Err("attestation_schema");
        }
    }
    if let Some(number) = value.as_f64() {
        if let Some(min) = schema.get("minimum").and_then(Value::as_f64) {
            if number < min {
                return Err("attestation_schema");
            }
        }
    }
    if let Some(items) = value.as_array() {
        if let Some(min) = schema.get("minItems").and_then(Value::as_u64) {
            if (items.len() as u64) < min {
                return Err("attestation_schema");
            }
        }
        if let Some(max) = schema.get("maxItems").and_then(Value::as_u64) {
            if (items.len() as u64) > max {
                return Err("attestation_schema");
            }
        }
        if let Some(item_schema) = schema.get("items") {
            for item in items {
                validate_node(item_schema, item, root)?;
            }
        }
    }
    if let Some(object) = value.as_object() {
        if let Some(required) = schema.get("required").and_then(Value::as_array) {
            for key in required.iter().filter_map(Value::as_str) {
                if !object.contains_key(key) {
                    return Err("attestation_schema");
                }
            }
        }
        if schema.get("additionalProperties") == Some(&Value::Bool(false)) {
            if let Some(properties) = schema.get("properties").and_then(Value::as_object) {
                if object.keys().any(|key| !properties.contains_key(key)) {
                    return Err("attestation_schema");
                }
            }
        }
        if let Some(properties) = schema.get("properties").and_then(Value::as_object) {
            for (key, property_schema) in properties {
                if let Some(property) = object.get(key) {
                    validate_node(property_schema, property, root)?;
                }
            }
        }
    }
    Ok(())
}

fn object<'a>(value: &'a Value, key: &str) -> Result<&'a Value> {
    value
        .get(key)
        .filter(|v| (*v).is_object())
        .ok_or(AttestationRejection {
            reason: "attestation_schema",
        })
}
fn text<'a>(value: &'a Value, key: &str) -> Result<&'a str> {
    value
        .get(key)
        .and_then(Value::as_str)
        .ok_or(AttestationRejection {
            reason: "attestation_schema",
        })
}
fn boolean(value: &Value, key: &str) -> Result<bool> {
    value
        .get(key)
        .and_then(Value::as_bool)
        .ok_or(AttestationRejection {
            reason: "attestation_schema",
        })
}
fn integer(value: &Value, key: &str) -> Result<u64> {
    value
        .get(key)
        .and_then(Value::as_u64)
        .ok_or(AttestationRejection {
            reason: "attestation_schema",
        })
}
fn list<'a>(value: &'a Value, key: &str) -> Result<&'a [Value]> {
    value
        .get(key)
        .and_then(Value::as_array)
        .map(Vec::as_slice)
        .ok_or(AttestationRejection {
            reason: "attestation_schema",
        })
}

fn validate_semantics(value: &Value) -> Result<Vec<String>> {
    let limitations = list(value, "limitations")?
        .iter()
        .filter_map(Value::as_str)
        .collect::<BTreeSet<_>>();
    for required in [
        "trusted_build_contract_not_sandbox",
        "artifact_digest_does_not_cover_system_runtime",
        "xattr_and_security_flags_out_of_scope",
    ] {
        if !limitations.contains(required) {
            return reject("attestation_limitations");
        }
    }

    let rows = list(value, "languages")?;
    let expected = BTreeSet::from(["python", "javascript", "typescript", "go", "rust", "swift"]);
    let actual = rows
        .iter()
        .filter_map(|row| row.get("language"))
        .filter_map(Value::as_str)
        .collect::<BTreeSet<_>>();
    if rows.len() != 6 || actual != expected {
        return reject("attestation_six_unique_languages");
    }

    let launcher = object(value, "launcher")?;
    let launcher_resolved = text(launcher, "resolved")?;
    let launcher_sha = text(launcher, "sha256")?;
    let mut out = Vec::new();
    for row in rows {
        let language = text(row, "language")?.to_owned();
        let mode = text(row, "mode")?;
        let expected_mode = match language.as_str() {
            "python" | "javascript" | "typescript" => "script",
            "go" | "rust" | "swift" => "executable",
            _ => return reject("attestation_six_unique_languages"),
        };
        if mode != expected_mode {
            return reject("attestation_language_mode");
        }
        if language == "typescript" {
            if text(row, "type_check")? != "not_performed" {
                return reject("attestation_ts_typecheck");
            }
        } else if text(row, "type_check")? != "not_applicable" {
            return reject("attestation_ts_typecheck");
        }
        if !boolean(row, "no_runtime_build")? {
            return reject("attestation_runtime_build");
        }
        let guard = object(row, "network_guard")?;
        if !boolean(guard, "build_guarded")? || !boolean(guard, "invoke_guarded")? {
            return reject("attestation_network_guard");
        }
        let runtime = object(row, "runtime")?;
        let artifact = object(row, "artifact")?;
        let argv = list(row, "argv")?;
        if argv.len() != 2
            || argv[0].as_str() != Some(text(runtime, "resolved")?)
            || argv[1].as_str() != Some(text(artifact, "resolved")?)
            || !Path::new(argv[0].as_str().unwrap_or("")).is_absolute()
            || !Path::new(argv[1].as_str().unwrap_or("")).is_absolute()
        {
            return reject("attestation_argv_binding");
        }
        let isolated = object(row, "isolated_directory")?;
        let isolated_path = text(isolated, "path")?;
        if text(row, "cwd")? != isolated_path || integer(isolated, "mode")? != 0o700 {
            return reject("attestation_isolation");
        }
        let artifact_path = Path::new(text(artifact, "resolved")?);
        let artifact_name = artifact_path.file_name().and_then(|name| name.to_str());
        let entries = list(isolated, "exact_entry_names")?;
        if artifact_path.parent() != Some(Path::new(isolated_path))
            || entries.len() != 1
            || entries[0].as_str() != artifact_name
        {
            return reject("attestation_artifact_location");
        }
        if integer(runtime, "mode")? & 0o100 == 0 {
            return reject("attestation_runtime_not_executable");
        }
        if mode == "executable" {
            if integer(artifact, "mode")? & 0o100 == 0 {
                return reject("attestation_artifact_not_executable");
            }
            if text(runtime, "resolved")? != launcher_resolved
                || text(runtime, "sha256")? != launcher_sha
            {
                return reject("attestation_launcher_binding");
            }
        } else if text(runtime, "resolved")? == launcher_resolved {
            return reject("attestation_script_not_native");
        }
        let dependencies = object(row, "dependencies")?;
        if !list(dependencies, "external_dependencies")?.is_empty() {
            return reject("attestation_external_dependency");
        }
        for dependency in list(dependencies, "dynamic_libraries")? {
            let resolved = text(dependency, "resolved")?;
            if !boolean(dependency, "allowed_prefix")?
                || !(resolved.starts_with("/usr/lib/") || resolved.starts_with("/System/Library/"))
            {
                return reject("attestation_undeclared_dynamic_library");
            }
        }
        out.push(language);
    }
    Ok(out)
}

/// Validate both the JSON-schema shape and the semantic M1 attestation rules.
/// The exact schema bytes are part of the binding: `schema_sha256` in the
/// attestation must be the SHA-256 of the supplied schema bytes.
pub fn validate_attestation(
    schema_bytes: &[u8],
    attestation_bytes: &[u8],
) -> Result<ValidatedAttestation> {
    if schema_bytes.windows(10).any(|w| w == b"planned_M1")
        || attestation_bytes.windows(10).any(|w| w == b"planned_M1")
    {
        return reject("attestation_planned_m1");
    }
    let schema: Value = serde_json::from_slice(schema_bytes).map_err(|_| AttestationRejection {
        reason: "attestation_schema",
    })?;
    let value: Value =
        serde_json::from_slice(attestation_bytes).map_err(|_| AttestationRejection {
            reason: "attestation_schema",
        })?;
    validate_node(&schema, &value, &schema).map_err(|_| AttestationRejection {
        reason: "attestation_schema",
    })?;
    let schema_sha = sha256_hex(schema_bytes);
    if text(&value, "schema_sha256")? != schema_sha {
        return reject("attestation_schema_binding");
    }
    let languages = validate_semantics(&value)?;
    Ok(ValidatedAttestation {
        attestation_sha256: sha256_hex(attestation_bytes),
        schema_sha256: schema_sha,
        registry_revision: text(&value, "registry_revision")?.to_owned(),
        approved_snapshot_sha256: text(&value, "approved_snapshot_sha256")?.to_owned(),
        launcher_sha256: text(object(&value, "launcher")?, "sha256")?.to_owned(),
        languages,
    })
}

/// Verify that a validated attestation is bound to the approval snapshot and
/// launcher identity supplied by the registry/preflight integration layer.
pub fn verify_registry_binding(
    validated: &ValidatedAttestation,
    registry_revision: &str,
    approved_snapshot_sha256: &str,
    launcher_sha256: &str,
) -> Result<()> {
    if validated.registry_revision != registry_revision
        || validated.approved_snapshot_sha256 != approved_snapshot_sha256
        || validated.launcher_sha256 != launcher_sha256
    {
        return reject("attestation_registry_binding");
    }
    Ok(())
}
