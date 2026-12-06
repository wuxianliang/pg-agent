//! Manual conformance artifact validation and canonical artifact helpers.
//!
//! The JSON Schema files under `schema/` document the frozen shapes, but the
//! checker does not delegate safety to a generic schema library. It parses
//! strict JSON and then manually enforces closed key sets, types, ranges,
//! sorting, uniqueness, and digest cross-references.

use crate::digest::{Sha256Digest, sha256_hex, vector_digest_hex};
use crate::strict_json::{
    JsonObject, JsonValue, ParseLimits, SafeInteger, parse_bytes_with_limits,
};
use std::collections::{BTreeMap, BTreeSet};
use std::error::Error;
use std::fmt;
use std::fs;
use std::path::Path;

#[cfg(unix)]
use std::os::unix::fs::PermissionsExt;

pub const MANIFEST_SCHEMA_VERSION: &str = "v25-conformance-manifest-v1";
pub const RECEIPT_SCHEMA_VERSION: &str = "v25-conformance-receipt-v1";
pub const COVERAGE_SCHEMA_VERSION: &str = "v25-conformance-coverage-v1";

pub const REQUIRED_E1_VECTOR_IDS: &[&str] = &[
    "E1-CLOCK-001",
    "E1-CLOCK-002",
    "E1-CLOCK-003",
    "E1-CLOCK-004",
    "E1-CLOCK-005",
    "E1-DIGEST-001",
    "E1-DIGEST-002",
    "E1-DIGEST-003",
    "E1-DIGEST-004",
    "E1-DIGEST-005",
    "E1-DIGEST-006",
    "E1-EVID-001",
    "E1-EVID-002",
    "E1-EVID-003",
    "E1-EVID-004",
    "E1-FAILOVER-001",
    "E1-FAILOVER-002",
    "E1-FAILOVER-003",
    "E1-FAILOVER-004",
    "E1-FAILOVER-005",
    "E1-FENCE-001",
    "E1-FENCE-002",
    "E1-FENCE-003",
    "E1-FENCE-004",
    "E1-FENCE-005",
    "E1-FENCE-006",
    "E1-FENCE-007",
    "E1-IDLE-001",
    "E1-IDLE-002",
    "E1-IDLE-003",
    "E1-IDLE-004",
    "E1-PERMIT-001",
    "E1-PERMIT-002",
    "E1-PERMIT-003",
    "E1-PERMIT-004",
    "E1-PERMIT-005",
    "E1-PERMIT-006",
    "E1-PERMIT-007",
    "E1-STATE-001",
    "E1-STATE-002",
    "E1-STATE-003",
    "E1-STATE-004",
    "E1-STATE-005",
    "E1-STATE-006",
    "E1-STATE-007",
    "E1-STATE-008",
];

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ConformanceError {
    message: String,
}

impl ConformanceError {
    pub fn new(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
        }
    }

    pub fn message(&self) -> &str {
        &self.message
    }
}

impl fmt::Display for ConformanceError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(&self.message)
    }
}

impl Error for ConformanceError {}

fn error<T>(message: impl Into<String>) -> Result<T, ConformanceError> {
    Err(ConformanceError::new(message))
}

pub fn integer(value: u64) -> JsonValue {
    JsonValue::Integer(
        SafeInteger::new(i64::try_from(value).expect("conformance integer must fit i64"))
            .expect("conformance integer must be safe"),
    )
}

pub fn string(value: &str) -> JsonValue {
    JsonValue::String(value.to_owned())
}

pub fn object(entries: Vec<(&str, JsonValue)>) -> JsonValue {
    JsonValue::Object(
        entries
            .into_iter()
            .map(|(key, value)| (key.to_owned(), value))
            .collect::<JsonObject>(),
    )
}

fn as_object<'a>(value: &'a JsonValue, context: &str) -> Result<&'a JsonObject, ConformanceError> {
    match value {
        JsonValue::Object(object) => Ok(object),
        _ => error(format!("{context} must be an object")),
    }
}

fn as_array<'a>(
    value: &'a JsonValue,
    context: &str,
) -> Result<&'a Vec<JsonValue>, ConformanceError> {
    match value {
        JsonValue::Array(array) => Ok(array),
        _ => error(format!("{context} must be an array")),
    }
}

fn as_string<'a>(value: &'a JsonValue, context: &str) -> Result<&'a str, ConformanceError> {
    match value {
        JsonValue::String(string) => Ok(string),
        _ => error(format!("{context} must be a string")),
    }
}

fn as_u64(value: &JsonValue, context: &str) -> Result<u64, ConformanceError> {
    match value {
        JsonValue::Integer(integer) if integer.as_i64() >= 0 => Ok(integer.as_i64() as u64),
        _ => error(format!("{context} must be a non-negative safe integer")),
    }
}

fn get<'a>(
    object: &'a JsonObject,
    key: &str,
    context: &str,
) -> Result<&'a JsonValue, ConformanceError> {
    object
        .get(key)
        .ok_or_else(|| ConformanceError::new(format!("{context} missing required key {key}")))
}

fn exact_keys(
    object: &JsonObject,
    expected: &[&str],
    context: &str,
) -> Result<(), ConformanceError> {
    let actual = object.keys().map(String::as_str).collect::<BTreeSet<_>>();
    let expected_set = expected.iter().copied().collect::<BTreeSet<_>>();
    if actual == expected_set {
        Ok(())
    } else {
        error(format!(
            "{context} key closure mismatch: actual={actual:?} expected={expected_set:?}"
        ))
    }
}

fn hex64(value: &str) -> bool {
    Sha256Digest::from_hex(value).is_ok()
}

fn validate_path_digest(
    value: &JsonValue,
    context: &str,
    expected_bytes: Option<&[u8]>,
) -> Result<(String, String), ConformanceError> {
    let object = as_object(value, context)?;
    exact_keys(object, &["path", "sha256"], context)?;
    let path = as_string(get(object, "path", context)?, &format!("{context}.path"))?.to_owned();
    let sha = as_string(
        get(object, "sha256", context)?,
        &format!("{context}.sha256"),
    )?
    .to_owned();
    if path.is_empty() {
        return error(format!("{context}.path must be non-empty"));
    }
    if !hex64(&sha) {
        return error(format!("{context}.sha256 must be lowercase hex64"));
    }
    if let Some(bytes) = expected_bytes {
        let actual = sha256_hex(bytes);
        if actual != sha {
            return error(format!(
                "{context}.sha256 mismatch: pinned={sha} actual={actual}"
            ));
        }
    }
    Ok((path, sha))
}

fn valid_milestone(value: &str) -> bool {
    matches!(value, "E1" | "E2" | "E3" | "E4a" | "E4b")
}

fn valid_vector_id(value: &str) -> bool {
    let bytes = value.as_bytes();
    if bytes.len() < 7 || bytes[0] != b'E' || !matches!(bytes[1], b'1'..=b'4') {
        return false;
    }
    let mut index = 2;
    if index < bytes.len() && matches!(bytes[index], b'A' | b'B') {
        index += 1;
    }
    if index >= bytes.len() || bytes[index] != b'-' {
        return false;
    }
    index += 1;
    let middle_start = index;
    while index < bytes.len() && bytes[index].is_ascii_uppercase()
        || index < bytes.len() && bytes[index].is_ascii_digit()
    {
        index += 1;
    }
    if index == middle_start || index >= bytes.len() || bytes[index] != b'-' {
        return false;
    }
    index += 1;
    index + 3 == bytes.len() && bytes[index..].iter().all(|byte| byte.is_ascii_digit())
}

fn valid_run_id(value: &str) -> bool {
    let bytes = value.as_bytes();
    if bytes.len() < 19 || bytes[0] != b'E' || !matches!(bytes[1], b'1'..=b'4') {
        return false;
    }
    let mut index = 2;
    if index < bytes.len() && matches!(bytes[index], b'A' | b'B') {
        index += 1;
    }
    if index >= bytes.len() || bytes[index] != b'-' {
        return false;
    }
    index += 1;
    if index + 16 > bytes.len() {
        return false;
    }
    let datetime = &bytes[index..index + 16];
    if datetime.len() != 16
        || !datetime[0..8].iter().all(|byte| byte.is_ascii_digit())
        || datetime[8] != b'T'
        || !datetime[9..15].iter().all(|byte| byte.is_ascii_digit())
        || datetime[15] != b'Z'
    {
        return false;
    }
    index += 16;
    if index >= bytes.len() || bytes[index] != b'-' {
        return false;
    }
    let suffix = &bytes[index + 1..];
    !suffix.is_empty()
        && suffix.len() <= 64
        && suffix
            .iter()
            .all(|byte| byte.is_ascii_lowercase() || byte.is_ascii_digit() || *byte == b'-')
        && suffix[0] != b'-'
}

fn valid_rfc3339_utc(value: &str) -> bool {
    // E1 artifacts are generated by the runner. This intentionally accepts the
    // fixed shape only; it is not a general timestamp parser.
    let bytes = value.as_bytes();
    bytes.len() == 20
        && bytes[4] == b'-'
        && bytes[7] == b'-'
        && bytes[10] == b'T'
        && bytes[13] == b':'
        && bytes[16] == b':'
        && bytes[19] == b'Z'
        && bytes.iter().enumerate().all(|(index, byte)| {
            matches!(index, 4 | 7 | 10 | 13 | 16 | 19) || byte.is_ascii_digit()
        })
}

fn validate_string_array(
    value: &JsonValue,
    context: &str,
    non_empty: bool,
) -> Result<Vec<String>, ConformanceError> {
    let array = as_array(value, context)?;
    if non_empty && array.is_empty() {
        return error(format!("{context} must be non-empty"));
    }
    let mut output = Vec::new();
    for (index, item) in array.iter().enumerate() {
        output.push(as_string(item, &format!("{context}[{index}]"))?.to_owned());
    }
    Ok(output)
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct VectorDefinition {
    pub vector_id: String,
    pub title: String,
    pub kind: String,
    pub harness: String,
    pub requirement_ids: Vec<String>,
    pub faults: Vec<JsonValue>,
    pub expected: JsonObject,
    pub vector_digest: String,
    pub entry_without_digest: JsonValue,
    pub manifest_entry: JsonValue,
}

pub fn validate_vector_entry(value: &JsonValue) -> Result<VectorDefinition, ConformanceError> {
    let object = as_object(value, "vector entry")?;
    let mut without_digest = object.clone();
    let embedded_digest = without_digest.remove("vector_digest");
    let expected_keys = if embedded_digest.is_some() {
        &[
            "vector_id",
            "title",
            "kind",
            "harness",
            "requirement_ids",
            "faults",
            "expected",
            "vector_digest",
        ][..]
    } else {
        &[
            "vector_id",
            "title",
            "kind",
            "harness",
            "requirement_ids",
            "faults",
            "expected",
        ][..]
    };
    exact_keys(object, expected_keys, "vector entry")?;

    let vector_id = as_string(
        get(object, "vector_id", "vector entry")?,
        "vector entry.vector_id",
    )?
    .to_owned();
    if !valid_vector_id(&vector_id) {
        return error(format!(
            "vector_id {vector_id} does not match the closed v25 shape"
        ));
    }
    let title = as_string(get(object, "title", "vector entry")?, "vector entry.title")?.to_owned();
    if title.is_empty()
        || title.len() > 160
        || title.chars().any(|character| character.is_control())
    {
        return error("vector title must be 1..160 UTF-8 bytes without control characters");
    }
    let kind = as_string(get(object, "kind", "vector entry")?, "vector entry.kind")?.to_owned();
    if !matches!(
        kind.as_str(),
        "positive" | "negative" | "fault" | "recovery" | "seam"
    ) {
        return error(format!("vector {vector_id} has invalid kind"));
    }
    let harness = as_string(
        get(object, "harness", "vector entry")?,
        "vector entry.harness",
    )?
    .to_owned();
    if !matches!(
        harness.as_str(),
        "core_fake" | "process_fixture" | "owner_crash" | "v24_neutral_fixture" | "v26_gate_review"
    ) {
        return error(format!("vector {vector_id} has invalid harness"));
    }
    let requirement_ids = validate_string_array(
        get(object, "requirement_ids", "vector entry")?,
        "vector entry.requirement_ids",
        true,
    )?;
    if requirement_ids.iter().collect::<BTreeSet<_>>().len() != requirement_ids.len() {
        return error(format!(
            "vector {vector_id} requirement_ids contain duplicates"
        ));
    }
    let faults = as_array(
        get(object, "faults", "vector entry")?,
        "vector entry.faults",
    )?
    .clone();
    for (index, fault) in faults.iter().enumerate() {
        let fault_object = as_object(fault, &format!("vector {vector_id} fault[{index}]"))?;
        exact_keys(
            fault_object,
            &["at", "action", "args"],
            &format!("vector {vector_id} fault[{index}]"),
        )?;
        as_string(get(fault_object, "at", "fault")?, "fault.at")?;
        as_string(get(fault_object, "action", "fault")?, "fault.action")?;
        as_object(get(fault_object, "args", "fault")?, "fault.args")?;
    }
    let expected = as_object(
        get(object, "expected", "vector entry")?,
        "vector entry.expected",
    )?
    .clone();
    for required in [
        "final_outcome",
        "terminal_state",
        "external_io_count",
        "retry_count",
    ] {
        get(&expected, required, "vector expected")?;
    }
    as_string(
        get(&expected, "final_outcome", "vector expected")?,
        "expected.final_outcome",
    )?;
    as_string(
        get(&expected, "terminal_state", "vector expected")?,
        "expected.terminal_state",
    )?;
    as_u64(
        get(&expected, "external_io_count", "vector expected")?,
        "expected.external_io_count",
    )?;
    as_u64(
        get(&expected, "retry_count", "vector expected")?,
        "expected.retry_count",
    )?;

    let canonical_without_digest = JsonValue::Object(without_digest.clone()).canonical_bytes();
    let computed_digest = vector_digest_hex(&canonical_without_digest);
    if let Some(embedded) = embedded_digest {
        let embedded = as_string(&embedded, "vector entry.vector_digest")?;
        if embedded != computed_digest {
            return error(format!(
                "vector {vector_id} digest mismatch embedded={embedded} computed={computed_digest}"
            ));
        }
    }
    let mut manifest_object = without_digest.clone();
    manifest_object.insert("vector_digest".to_owned(), string(&computed_digest));
    Ok(VectorDefinition {
        vector_id,
        title,
        kind,
        harness,
        requirement_ids,
        faults,
        expected,
        vector_digest: computed_digest,
        entry_without_digest: JsonValue::Object(without_digest),
        manifest_entry: JsonValue::Object(manifest_object),
    })
}

pub fn load_vector_file(bytes: &[u8]) -> Result<Vec<VectorDefinition>, ConformanceError> {
    let value = parse_bytes_with_limits(bytes, ParseLimits::conformance_artifact()).map_err(
        |parse_error| {
            ConformanceError::new(format!("vector file strict JSON invalid: {parse_error}"))
        },
    )?;
    let array = as_array(&value, "vector file")?;
    if array.is_empty() {
        return error("vector file must be a non-empty array");
    }
    let mut vectors = Vec::new();
    for (index, entry) in array.iter().enumerate() {
        vectors.push(
            validate_vector_entry(entry).map_err(|err| {
                ConformanceError::new(format!("vector[{index}]: {}", err.message()))
            })?,
        );
    }
    let mut previous: Option<&str> = None;
    for vector in &vectors {
        if let Some(previous) = previous
            && previous >= vector.vector_id.as_str()
        {
            return error(
                "vector file entries must be sorted by vector_id UTF-8 byte order and unique",
            );
        }
        previous = Some(&vector.vector_id);
    }
    Ok(vectors)
}

pub fn build_manifest_value(
    design_path: &str,
    design_bytes: &[u8],
    vector_path: &str,
    vector_bytes: &[u8],
    vectors: &[VectorDefinition],
) -> Result<JsonValue, ConformanceError> {
    if vectors.is_empty() {
        return error("cannot build manifest with zero vectors");
    }
    let mut requirements = BTreeSet::new();
    for vector in vectors {
        for requirement in &vector.requirement_ids {
            requirements.insert(requirement.clone());
        }
    }
    Ok(object(vec![
        (
            "coverage_requirements",
            JsonValue::Array(
                requirements
                    .into_iter()
                    .map(|requirement| string(&requirement))
                    .collect(),
            ),
        ),
        (
            "design",
            object(vec![
                ("path", string(design_path)),
                ("sha256", string(&sha256_hex(design_bytes))),
            ]),
        ),
        ("milestone", string("E1")),
        ("schema_version", string(MANIFEST_SCHEMA_VERSION)),
        (
            "vector_file",
            object(vec![
                ("path", string(vector_path)),
                ("sha256", string(&sha256_hex(vector_bytes))),
            ]),
        ),
        (
            "vectors",
            JsonValue::Array(
                vectors
                    .iter()
                    .map(|vector| vector.manifest_entry.clone())
                    .collect(),
            ),
        ),
    ]))
}

pub fn validate_manifest(
    value: &JsonValue,
    design_bytes: &[u8],
    vector_bytes: &[u8],
    vector_definitions: &[VectorDefinition],
) -> Result<(), ConformanceError> {
    let object = as_object(value, "manifest")?;
    exact_keys(
        object,
        &[
            "schema_version",
            "milestone",
            "design",
            "vector_file",
            "vectors",
            "coverage_requirements",
        ],
        "manifest",
    )?;
    if get(object, "schema_version", "manifest")? != &string(MANIFEST_SCHEMA_VERSION) {
        return error("manifest schema_version mismatch");
    }
    let milestone = as_string(get(object, "milestone", "manifest")?, "manifest.milestone")?;
    if !valid_milestone(milestone) {
        return error("manifest milestone invalid");
    }
    validate_path_digest(
        get(object, "design", "manifest")?,
        "manifest.design",
        Some(design_bytes),
    )?;
    validate_path_digest(
        get(object, "vector_file", "manifest")?,
        "manifest.vector_file",
        Some(vector_bytes),
    )?;
    let coverage_requirements = validate_string_array(
        get(object, "coverage_requirements", "manifest")?,
        "manifest.coverage_requirements",
        true,
    )?;
    let coverage_set = coverage_requirements.iter().collect::<BTreeSet<_>>();
    if coverage_set.len() != coverage_requirements.len() {
        return error("manifest coverage_requirements contain duplicates");
    }
    let vectors = as_array(get(object, "vectors", "manifest")?, "manifest.vectors")?;
    if vectors.is_empty() {
        return error("manifest vectors must be non-empty");
    }
    let mut previous: Option<String> = None;
    let mut manifest_ids = BTreeSet::new();
    let mut definition_by_id = BTreeMap::new();
    for definition in vector_definitions {
        definition_by_id.insert(definition.vector_id.clone(), definition);
    }
    if definition_by_id.len() != vector_definitions.len() {
        return error("vector definitions contain duplicate vector_id");
    }
    for (index, entry) in vectors.iter().enumerate() {
        let validated = validate_vector_entry(entry).map_err(|err| {
            ConformanceError::new(format!("manifest vector[{index}]: {}", err.message()))
        })?;
        for requirement in &validated.requirement_ids {
            if !coverage_set.contains(requirement) {
                return error(format!(
                    "manifest vector {} references requirement outside coverage_requirements",
                    validated.vector_id
                ));
            }
        }
        if let Some(previous) = &previous
            && previous.as_str() >= validated.vector_id.as_str()
        {
            return error("manifest vectors must be sorted and unique");
        }
        previous = Some(validated.vector_id.clone());
        manifest_ids.insert(validated.vector_id.clone());
        let Some(definition) = definition_by_id.get(&validated.vector_id) else {
            return error(format!(
                "manifest vector {} missing from vector file",
                validated.vector_id
            ));
        };
        if definition.entry_without_digest != validated.entry_without_digest {
            return error(format!(
                "manifest vector {} content does not match pinned vector file",
                validated.vector_id
            ));
        }
    }
    if manifest_ids.len() != vector_definitions.len() {
        return error("manifest vector count does not match pinned vector file");
    }
    if milestone == "E1" {
        let required = REQUIRED_E1_VECTOR_IDS
            .iter()
            .copied()
            .collect::<BTreeSet<_>>();
        let actual = manifest_ids
            .iter()
            .map(String::as_str)
            .collect::<BTreeSet<_>>();
        if actual != required {
            let missing = required.difference(&actual).copied().collect::<Vec<_>>();
            let unexpected = actual.difference(&required).copied().collect::<Vec<_>>();
            return error(format!(
                "E1 vector closed set mismatch missing={missing:?} unexpected={unexpected:?}"
            ));
        }
    }
    Ok(())
}

pub fn validate_receipt(
    value: &JsonValue,
    manifest_bytes: &[u8],
    vector_bytes: &[u8],
) -> Result<(), ConformanceError> {
    let object = as_object(value, "receipt")?;
    exact_keys(
        object,
        &[
            "schema_version",
            "milestone",
            "run_id",
            "started_at",
            "finished_at",
            "manifest",
            "vector_file",
            "command",
            "environment",
            "counts",
            "results",
            "verdict",
            "redaction",
        ],
        "receipt",
    )?;
    if get(object, "schema_version", "receipt")? != &string(RECEIPT_SCHEMA_VERSION) {
        return error("receipt schema_version mismatch");
    }
    let milestone = as_string(get(object, "milestone", "receipt")?, "receipt.milestone")?;
    if !valid_milestone(milestone) {
        return error("receipt milestone invalid");
    }
    let run_id = as_string(get(object, "run_id", "receipt")?, "receipt.run_id")?;
    if !valid_run_id(run_id) {
        return error("receipt run_id invalid");
    }
    for key in ["started_at", "finished_at"] {
        let timestamp = as_string(get(object, key, "receipt")?, "receipt timestamp")?;
        if !valid_rfc3339_utc(timestamp) {
            return error(format!("receipt {key} must be RFC3339 UTC Z fixed shape"));
        }
    }
    validate_path_digest(
        get(object, "manifest", "receipt")?,
        "receipt.manifest",
        Some(manifest_bytes),
    )?;
    validate_path_digest(
        get(object, "vector_file", "receipt")?,
        "receipt.vector_file",
        Some(vector_bytes),
    )?;
    let command =
        validate_string_array(get(object, "command", "receipt")?, "receipt.command", true)?;
    if command.iter().any(|part| part.is_empty()) {
        return error("receipt command entries must be non-empty");
    }
    let environment = as_object(
        get(object, "environment", "receipt")?,
        "receipt.environment",
    )?;
    let environment_keys = environment
        .keys()
        .map(String::as_str)
        .collect::<BTreeSet<_>>();
    let required_environment = ["os", "arch", "rustc", "cargo"]
        .into_iter()
        .collect::<BTreeSet<_>>();
    let allowed_environment = ["os", "arch", "rustc", "cargo", "python"]
        .into_iter()
        .collect::<BTreeSet<_>>();
    if !required_environment.is_subset(&environment_keys)
        || !environment_keys.is_subset(&allowed_environment)
    {
        return error("receipt environment key closure invalid");
    }
    for key in environment.keys() {
        as_string(environment.get(key).unwrap(), "receipt.environment value")?;
    }

    let counts = as_object(get(object, "counts", "receipt")?, "receipt.counts")?;
    exact_keys(
        counts,
        &["total", "pass", "fail", "missing", "not_applicable"],
        "receipt.counts",
    )?;
    let total = as_u64(get(counts, "total", "counts")?, "counts.total")?;
    let pass = as_u64(get(counts, "pass", "counts")?, "counts.pass")?;
    let fail = as_u64(get(counts, "fail", "counts")?, "counts.fail")?;
    let missing = as_u64(get(counts, "missing", "counts")?, "counts.missing")?;
    let not_applicable = as_u64(
        get(counts, "not_applicable", "counts")?,
        "counts.not_applicable",
    )?;
    if total != pass + fail + missing + not_applicable {
        return error("receipt counts.total must equal sum of status counts");
    }

    let results = as_array(get(object, "results", "receipt")?, "receipt.results")?;
    if results.len() as u64 != total {
        return error("receipt results length must equal counts.total");
    }
    let mut previous: Option<String> = None;
    let mut all_pass = true;
    for (index, result) in results.iter().enumerate() {
        let result_object = as_object(result, &format!("receipt result[{index}]"))?;
        exact_keys(
            result_object,
            &[
                "vector_id",
                "status",
                "elapsed_ms",
                "external_io_count",
                "retry_count",
                "evidence_refs",
                "error",
            ],
            "receipt result",
        )?;
        let vector_id = as_string(
            get(result_object, "vector_id", "result")?,
            "result.vector_id",
        )?;
        if !valid_vector_id(vector_id) {
            return error("receipt result vector_id invalid");
        }
        if let Some(previous) = &previous
            && previous.as_str() >= vector_id
        {
            return error("receipt results must be sorted and unique");
        }
        previous = Some(vector_id.to_owned());
        let status = as_string(get(result_object, "status", "result")?, "result.status")?;
        if !matches!(status, "pass" | "fail" | "missing" | "not_applicable") {
            return error("receipt result status invalid");
        }
        if status != "pass" {
            all_pass = false;
        }
        as_u64(
            get(result_object, "elapsed_ms", "result")?,
            "result.elapsed_ms",
        )?;
        as_u64(
            get(result_object, "external_io_count", "result")?,
            "result.external_io_count",
        )?;
        as_u64(
            get(result_object, "retry_count", "result")?,
            "result.retry_count",
        )?;
        validate_string_array(
            get(result_object, "evidence_refs", "result")?,
            "result.evidence_refs",
            false,
        )?;
        match get(result_object, "error", "result")? {
            JsonValue::Null => {}
            JsonValue::String(error)
                if error.len() <= 256 && !error.chars().any(|c| c.is_control()) => {}
            _ => return error("receipt result error must be null or bounded safe classification"),
        }
    }
    let verdict = as_string(get(object, "verdict", "receipt")?, "receipt.verdict")?;
    if !matches!(verdict, "pass_green" | "fail" | "incomplete") {
        return error("receipt verdict invalid");
    }
    if verdict == "pass_green" && !(fail == 0 && missing == 0 && all_pass) {
        return error("receipt pass_green requires zero fail/missing and all results pass");
    }
    let redaction = as_object(get(object, "redaction", "receipt")?, "receipt.redaction")?;
    exact_keys(
        redaction,
        &["secrets", "provider_content", "raw_prompt"],
        "receipt.redaction",
    )?;
    for key in ["secrets", "provider_content", "raw_prompt"] {
        if get(redaction, key, "redaction")? != &string("excluded") {
            return error("receipt redaction constants invalid");
        }
    }
    Ok(())
}

pub fn validate_coverage(value: &JsonValue) -> Result<(), ConformanceError> {
    let object = as_object(value, "coverage")?;
    exact_keys(
        object,
        &[
            "schema_version",
            "milestone",
            "manifest",
            "receipt",
            "rows",
            "totals",
            "verdict",
        ],
        "coverage",
    )?;
    if get(object, "schema_version", "coverage")? != &string(COVERAGE_SCHEMA_VERSION) {
        return error("coverage schema_version mismatch");
    }
    let milestone = as_string(get(object, "milestone", "coverage")?, "coverage.milestone")?;
    if !valid_milestone(milestone) {
        return error("coverage milestone invalid");
    }
    validate_path_digest(
        get(object, "manifest", "coverage")?,
        "coverage.manifest",
        None,
    )?;
    validate_path_digest(
        get(object, "receipt", "coverage")?,
        "coverage.receipt",
        None,
    )?;
    let rows = as_array(get(object, "rows", "coverage")?, "coverage.rows")?;
    if rows.is_empty() {
        return error("coverage rows must be non-empty");
    }
    let mut previous: Option<String> = None;
    let mut covered = 0u64;
    let mut missing = 0u64;
    let mut not_applicable = 0u64;
    for (index, row) in rows.iter().enumerate() {
        let row_object = as_object(row, &format!("coverage row[{index}]"))?;
        exact_keys(
            row_object,
            &[
                "requirement_id",
                "design_ref",
                "vector_ids",
                "status",
                "evidence_refs",
                "notes",
            ],
            "coverage row",
        )?;
        let requirement_id = as_string(
            get(row_object, "requirement_id", "coverage row")?,
            "coverage row.requirement_id",
        )?;
        if let Some(previous) = &previous
            && previous.as_str() >= requirement_id
        {
            return error("coverage rows must be sorted and unique");
        }
        previous = Some(requirement_id.to_owned());
        as_string(
            get(row_object, "design_ref", "coverage row")?,
            "coverage row.design_ref",
        )?;
        let vector_ids = validate_string_array(
            get(row_object, "vector_ids", "coverage row")?,
            "coverage row.vector_ids",
            false,
        )?;
        let status = as_string(
            get(row_object, "status", "coverage row")?,
            "coverage row.status",
        )?;
        match status {
            "covered" => {
                if vector_ids.is_empty() {
                    return error("covered coverage row requires at least one passing vector id");
                }
                covered += 1;
            }
            "missing" => missing += 1,
            "not_applicable" => not_applicable += 1,
            _ => return error("coverage row status invalid"),
        }
        validate_string_array(
            get(row_object, "evidence_refs", "coverage row")?,
            "coverage row.evidence_refs",
            false,
        )?;
        let notes = as_string(
            get(row_object, "notes", "coverage row")?,
            "coverage row.notes",
        )?;
        if notes.len() > 512 {
            return error("coverage row notes exceed 512 UTF-8 bytes");
        }
    }
    let totals = as_object(get(object, "totals", "coverage")?, "coverage.totals")?;
    exact_keys(
        totals,
        &["covered", "missing", "not_applicable"],
        "coverage.totals",
    )?;
    if as_u64(get(totals, "covered", "totals")?, "totals.covered")? != covered
        || as_u64(get(totals, "missing", "totals")?, "totals.missing")? != missing
        || as_u64(
            get(totals, "not_applicable", "totals")?,
            "totals.not_applicable",
        )? != not_applicable
    {
        return error("coverage totals do not match rows");
    }
    let verdict = as_string(get(object, "verdict", "coverage")?, "coverage.verdict")?;
    if !matches!(verdict, "complete" | "incomplete") {
        return error("coverage verdict invalid");
    }
    if verdict == "complete" && missing != 0 {
        return error("coverage complete verdict cannot have missing required rows");
    }
    Ok(())
}

pub fn parse_artifact(bytes: &[u8], context: &str) -> Result<JsonValue, ConformanceError> {
    parse_bytes_with_limits(bytes, ParseLimits::conformance_artifact())
        .map_err(|err| ConformanceError::new(format!("{context} strict JSON invalid: {err}")))
}

fn reject_sensitive_markers(bytes: &[u8], context: &str) -> Result<(), ConformanceError> {
    let lower = String::from_utf8_lossy(bytes).to_lowercase();
    for marker in [
        "begin private key",
        "bearer ",
        "sk-",
        "xoxb-",
        "deepseek_api_key",
        "openai_api_key",
        "pgpassword",
        "authorization\":",
    ] {
        if lower.contains(marker) {
            return error(format!(
                "{context} contains a forbidden secret/provider marker"
            ));
        }
    }
    Ok(())
}

pub fn validate_generated_artifact_security(
    path: impl AsRef<Path>,
    bytes: &[u8],
) -> Result<(), ConformanceError> {
    reject_sensitive_markers(bytes, "conformance artifact")?;
    #[cfg(unix)]
    {
        let mode = fs::metadata(path.as_ref())
            .map_err(|err| {
                ConformanceError::new(format!(
                    "cannot stat artifact {}: {err}",
                    path.as_ref().display()
                ))
            })?
            .permissions()
            .mode()
            & 0o777;
        if mode != 0o600 {
            return error(format!(
                "conformance artifact {} mode is {mode:o}, expected 600",
                path.as_ref().display()
            ));
        }
    }
    Ok(())
}

pub fn write_canonical_artifact(
    path: impl AsRef<Path>,
    value: &JsonValue,
) -> Result<(), ConformanceError> {
    if let Some(parent) = path.as_ref().parent() {
        fs::create_dir_all(parent).map_err(|err| {
            ConformanceError::new(format!(
                "cannot create artifact directory {}: {err}",
                parent.display()
            ))
        })?;
    }
    let bytes = value.canonical_bytes();
    reject_sensitive_markers(&bytes, "conformance artifact")?;
    fs::write(path.as_ref(), &bytes).map_err(|err| {
        ConformanceError::new(format!(
            "cannot write artifact {}: {err}",
            path.as_ref().display()
        ))
    })?;
    #[cfg(unix)]
    fs::set_permissions(path.as_ref(), fs::Permissions::from_mode(0o600)).map_err(|err| {
        ConformanceError::new(format!(
            "cannot set artifact permissions {}: {err}",
            path.as_ref().display()
        ))
    })?;
    validate_generated_artifact_security(path.as_ref(), &bytes)
}

pub fn read_artifact(path: impl AsRef<Path>) -> Result<Vec<u8>, ConformanceError> {
    fs::read(path.as_ref()).map_err(|err| {
        ConformanceError::new(format!(
            "cannot read artifact {}: {err}",
            path.as_ref().display()
        ))
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn expected() -> JsonValue {
        object(vec![
            ("external_io_count", integer(0)),
            ("final_outcome", string("none")),
            ("retry_count", integer(0)),
            ("terminal_state", string("PLANNED")),
        ])
    }

    fn vector(id: &str) -> JsonValue {
        object(vec![
            ("expected", expected()),
            ("faults", JsonValue::Array(vec![])),
            ("harness", string("core_fake")),
            ("kind", string("negative")),
            (
                "requirement_ids",
                JsonValue::Array(vec![string("R-CORE-STATE")]),
            ),
            ("title", string("test vector")),
            ("vector_id", string(id)),
        ])
    }

    #[test]
    fn conformance_vector_digest_is_inserted_and_verified() {
        let definition = validate_vector_entry(&vector("E1-STATE-001")).unwrap();
        assert_eq!(definition.vector_id, "E1-STATE-001");
        assert!(hex64(&definition.vector_digest));
        let reparsed = validate_vector_entry(&definition.manifest_entry).unwrap();
        assert_eq!(reparsed.vector_digest, definition.vector_digest);
    }

    #[test]
    fn conformance_vector_rejects_malformed_missing_fields_and_bad_digest() {
        let mut missing = vector("E1-STATE-001");
        if let JsonValue::Object(object) = &mut missing {
            object.remove("expected");
        }
        assert!(validate_vector_entry(&missing).is_err());

        let definition = validate_vector_entry(&vector("E1-STATE-001")).unwrap();
        let mut bad = definition.manifest_entry.clone();
        if let JsonValue::Object(object) = &mut bad {
            object.insert("vector_digest".to_owned(), string(&"0".repeat(64)));
        }
        assert!(validate_vector_entry(&bad).is_err());
    }

    #[test]
    fn conformance_vector_file_requires_sorted_unique_ids() {
        let first = vector("E1-STATE-002");
        let second = vector("E1-STATE-001");
        let bytes = JsonValue::Array(vec![first, second]).canonical_bytes();
        assert!(load_vector_file(&bytes).is_err());
    }

    #[test]
    fn conformance_required_e1_vector_count_is_frozen() {
        assert_eq!(REQUIRED_E1_VECTOR_IDS.len(), 46);
        let sorted = REQUIRED_E1_VECTOR_IDS
            .iter()
            .copied()
            .collect::<BTreeSet<_>>();
        assert_eq!(sorted.len(), 46);
    }

    #[test]
    fn conformance_run_and_vector_id_validation() {
        assert!(valid_vector_id("E1-STATE-001"));
        assert!(valid_vector_id("E4A-SEAM-001"));
        assert!(!valid_vector_id("E5-STATE-001"));
        assert!(!valid_vector_id("E1-state-001"));
        assert!(valid_run_id("E1-20261207T010203Z-local-run"));
        assert!(!valid_run_id("E1-20261207T010203-local"));
        assert!(valid_rfc3339_utc("2026-12-07T01:02:03Z"));
        assert!(!valid_rfc3339_utc("2026-12-07 01:02:03Z"));
    }
}
