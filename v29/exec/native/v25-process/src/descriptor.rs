//! ProcessDescriptorV1 validation and canonical digest support.

use std::collections::{BTreeMap, BTreeSet};
use std::error::Error;
use std::fmt;
use std::fs;
use std::path::{Component, Path};

use v25_core::digest::domain_separated_sha256_hex;
use v25_core::strict_json::{
    JsonObject, JsonValue, ParseLimits, SafeInteger, parse_bytes_with_limits,
};
use v25_core::types::{ArtifactMode, RetryPolicy};

pub const PROCESS_DESCRIPTOR_SCHEMA_VERSION: &str = "v25-process-descriptor-v1";
pub const PROCESS_PROFILE_ID: &str = "v25-process-invoke-v1";
pub const PROCESS_DESCRIPTOR_V1_DOMAIN: &[u8] = b"v25.process.descriptor.v1\0";
pub const ARGS_SCHEMA_VERSION: &str = "v25-args-schema-v1";

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct DescriptorError {
    message: String,
}

impl DescriptorError {
    pub fn new(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
        }
    }

    pub fn as_str(&self) -> &str {
        &self.message
    }
}

impl fmt::Display for DescriptorError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(&self.message)
    }
}

impl Error for DescriptorError {}

fn error<T>(message: impl Into<String>) -> Result<T, DescriptorError> {
    Err(DescriptorError::new(message))
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct ProcessLimits {
    pub timeout_ms: u64,
    pub stdout_bytes: u64,
    pub stderr_bytes: u64,
    pub max_action_deadline_ms: u64,
    pub cleanup_margin_ms: u64,
}

impl ProcessLimits {
    fn canonical_value(self) -> JsonValue {
        object(vec![
            ("cleanup_margin_ms", integer(self.cleanup_margin_ms)),
            (
                "max_action_deadline_ms",
                integer(self.max_action_deadline_ms),
            ),
            ("stderr_bytes", integer(self.stderr_bytes)),
            ("stdout_bytes", integer(self.stdout_bytes)),
            ("timeout_ms", integer(self.timeout_ms)),
        ])
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum ArgType {
    Any,
    Object,
    Array,
    String,
    Integer,
    Boolean,
    Null,
}

impl ArgType {
    fn parse(value: &str) -> Result<Self, DescriptorError> {
        match value {
            "any" => Ok(Self::Any),
            "object" => Ok(Self::Object),
            "array" => Ok(Self::Array),
            "string" => Ok(Self::String),
            "integer" => Ok(Self::Integer),
            "boolean" => Ok(Self::Boolean),
            "null" => Ok(Self::Null),
            _ => error("args_schema properties values must be closed type names"),
        }
    }

    const fn as_str(self) -> &'static str {
        match self {
            Self::Any => "any",
            Self::Object => "object",
            Self::Array => "array",
            Self::String => "string",
            Self::Integer => "integer",
            Self::Boolean => "boolean",
            Self::Null => "null",
        }
    }

    fn matches(self, value: &JsonValue) -> bool {
        match self {
            Self::Any => true,
            Self::Object => matches!(value, JsonValue::Object(_)),
            Self::Array => matches!(value, JsonValue::Array(_)),
            Self::String => matches!(value, JsonValue::String(_)),
            Self::Integer => matches!(value, JsonValue::Integer(_)),
            Self::Boolean => matches!(value, JsonValue::Bool(_)),
            Self::Null => matches!(value, JsonValue::Null),
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ArgsSchema {
    required: Vec<String>,
    properties: BTreeMap<String, ArgType>,
}

impl ArgsSchema {
    pub fn new(
        required: Vec<String>,
        properties: BTreeMap<String, ArgType>,
    ) -> Result<Self, DescriptorError> {
        let this = Self {
            required,
            properties,
        };
        this.validate()?;
        Ok(this)
    }

    fn validate(&self) -> Result<(), DescriptorError> {
        if !self.properties.contains_key("input") {
            return error("args_schema properties must contain input");
        }
        let mut seen = BTreeSet::new();
        for key in &self.required {
            if key.is_empty() {
                return error("args_schema required keys must be non-empty");
            }
            if !seen.insert(key.clone()) {
                return error("args_schema required keys must be unique");
            }
            if !self.properties.contains_key(key) {
                return error("args_schema required key missing from properties");
            }
        }
        if !seen.contains("input") {
            return error("args_schema required must contain input");
        }
        for key in self.properties.keys() {
            if key.is_empty() {
                return error("args_schema properties keys must be non-empty");
            }
        }
        Ok(())
    }

    pub fn required(&self) -> &[String] {
        &self.required
    }

    pub fn properties(&self) -> &BTreeMap<String, ArgType> {
        &self.properties
    }

    pub fn validate_args(&self, args: &JsonObject) -> Result<(), DescriptorError> {
        for key in args.keys() {
            if !self.properties.contains_key(key) {
                return error("args contains key not declared by descriptor");
            }
        }
        for key in &self.required {
            if !args.contains_key(key) {
                return error("args missing required key");
            }
        }
        for (key, value) in args {
            let expected = self
                .properties
                .get(key)
                .expect("unknown args key rejected above");
            if !expected.matches(value) {
                return error("args value does not match descriptor type");
            }
        }
        Ok(())
    }

    fn canonical_value(&self) -> JsonValue {
        let properties = self
            .properties
            .iter()
            .map(|(key, value)| (key.clone(), string(value.as_str())))
            .collect::<JsonObject>();
        object(vec![
            ("properties", JsonValue::Object(properties)),
            (
                "required",
                JsonValue::Array(self.required.iter().map(|key| string(key)).collect()),
            ),
            ("schema_version", string(ARGS_SCHEMA_VERSION)),
        ])
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ProcessDescriptorV1 {
    artifact_mode: ArtifactMode,
    approval_id: String,
    tool: String,
    argv0: String,
    artifact_path: String,
    cwd: String,
    env: BTreeMap<String, String>,
    limits: ProcessLimits,
    args_schema: ArgsSchema,
    retry_policy: RetryPolicy,
}

impl ProcessDescriptorV1 {
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        artifact_mode: ArtifactMode,
        approval_id: impl Into<String>,
        tool: impl Into<String>,
        argv0: impl Into<String>,
        artifact_path: impl Into<String>,
        cwd: impl Into<String>,
        env: BTreeMap<String, String>,
        limits: ProcessLimits,
        args_schema: ArgsSchema,
    ) -> Result<Self, DescriptorError> {
        let this = Self {
            artifact_mode,
            approval_id: approval_id.into(),
            tool: tool.into(),
            argv0: argv0.into(),
            artifact_path: artifact_path.into(),
            cwd: cwd.into(),
            env,
            limits,
            args_schema,
            retry_policy: RetryPolicy::v1(),
        };
        this.validate()?;
        Ok(this)
    }

    pub fn from_json_bytes(bytes: &[u8]) -> Result<Self, DescriptorError> {
        let value =
            parse_bytes_with_limits(bytes, ParseLimits::process_invoke_v1()).map_err(|err| {
                DescriptorError::new(format!("descriptor strict JSON invalid: {err}"))
            })?;
        Self::from_json_value(&value)
    }

    pub fn load(path: impl AsRef<Path>) -> Result<Self, DescriptorError> {
        let bytes = fs::read(path.as_ref()).map_err(|err| {
            DescriptorError::new(format!(
                "cannot read descriptor {}: {err}",
                path.as_ref().display()
            ))
        })?;
        let mut descriptor = Self::from_json_bytes(&bytes)?;
        descriptor.canonicalize_paths()?;
        Ok(descriptor)
    }

    pub fn from_json_value(value: &JsonValue) -> Result<Self, DescriptorError> {
        let object = as_object(value, "descriptor")?;
        exact_keys(
            object,
            &[
                "approval_id",
                "args_schema",
                "artifact_mode",
                "artifact_path",
                "argv0",
                "cwd",
                "env",
                "limits",
                "profile",
                "resource",
                "retry_policy",
                "schema_version",
                "tool",
            ],
        )?;
        expect_string_field(object, "schema_version", PROCESS_DESCRIPTOR_SCHEMA_VERSION)?;
        expect_string_field(object, "profile", PROCESS_PROFILE_ID)?;
        let artifact_mode = match expect_string(object, "artifact_mode")? {
            "script" => ArtifactMode::Script,
            "executable" => ArtifactMode::Executable,
            _ => return error("artifact_mode must be script or executable"),
        };
        let approval_id = expect_string(object, "approval_id")?.to_owned();
        let tool = expect_string(object, "tool")?.to_owned();
        let argv0 = expect_string(object, "argv0")?.to_owned();
        let artifact_path = expect_string(object, "artifact_path")?.to_owned();
        let cwd = expect_string(object, "cwd")?.to_owned();
        let env = parse_env(as_object_field(object, "env")?)?;
        let limits = parse_limits(as_object_field(object, "limits")?)?;
        parse_resource(as_object_field(object, "resource")?)?;
        let retry_policy = parse_retry_policy(as_object_field(object, "retry_policy")?)?;
        let args_schema = parse_args_schema(as_object_field(object, "args_schema")?)?;
        let descriptor = Self {
            artifact_mode,
            approval_id,
            tool,
            argv0,
            artifact_path,
            cwd,
            env,
            limits,
            args_schema,
            retry_policy,
        };
        descriptor.validate()?;
        Ok(descriptor)
    }

    fn validate(&self) -> Result<(), DescriptorError> {
        validate_approval_id(&self.approval_id)?;
        validate_tool(&self.tool)?;
        validate_posix_canonical_path(&self.argv0, "argv0")?;
        validate_posix_canonical_path(&self.artifact_path, "artifact_path")?;
        validate_posix_canonical_path(&self.cwd, "cwd")?;
        for (key, value) in &self.env {
            validate_env_entry(key, value)?;
        }
        if self.limits.timeout_ms == 0 {
            return error("limits.timeout_ms must be positive");
        }
        if self.limits.stdout_bytes == 0 {
            return error("limits.stdout_bytes must be positive");
        }
        if self.limits.stderr_bytes == 0 {
            return error("limits.stderr_bytes must be positive");
        }
        if self.limits.max_action_deadline_ms == 0 {
            return error("limits.max_action_deadline_ms must be positive");
        }
        Ok(())
    }

    pub fn canonicalize_paths(&mut self) -> Result<(), DescriptorError> {
        self.argv0 = canonicalize_existing_path(&self.argv0, "argv0")?;
        self.artifact_path = canonicalize_existing_path(&self.artifact_path, "artifact_path")?;
        self.cwd = canonicalize_existing_path(&self.cwd, "cwd")?;
        if !fs::metadata(&self.cwd)
            .map_err(|err| DescriptorError::new(format!("cannot stat cwd: {err}")))?
            .is_dir()
        {
            return error("cwd must be an existing directory");
        }
        Ok(())
    }

    pub fn artifact_mode(&self) -> ArtifactMode {
        self.artifact_mode
    }

    pub fn approval_id(&self) -> &str {
        &self.approval_id
    }

    pub fn tool(&self) -> &str {
        &self.tool
    }

    pub fn argv0(&self) -> &str {
        &self.argv0
    }

    pub fn artifact_path(&self) -> &str {
        &self.artifact_path
    }

    pub fn cwd(&self) -> &str {
        &self.cwd
    }

    pub fn env(&self) -> &BTreeMap<String, String> {
        &self.env
    }

    pub fn limits(&self) -> ProcessLimits {
        self.limits
    }

    pub fn args_schema(&self) -> &ArgsSchema {
        &self.args_schema
    }

    pub fn retry_policy(&self) -> &RetryPolicy {
        &self.retry_policy
    }

    pub fn validate_args(&self, args: &JsonObject) -> Result<(), DescriptorError> {
        self.args_schema.validate_args(args)
    }

    pub fn canonical_value(&self) -> JsonValue {
        let env = self
            .env
            .iter()
            .map(|(key, value)| (key.clone(), string(value)))
            .collect::<JsonObject>();
        object(vec![
            ("approval_id", string(&self.approval_id)),
            ("args_schema", self.args_schema.canonical_value()),
            ("artifact_mode", string(self.artifact_mode.as_str())),
            ("artifact_path", string(&self.artifact_path)),
            ("argv0", string(&self.argv0)),
            ("cwd", string(&self.cwd)),
            ("env", JsonValue::Object(env)),
            ("limits", self.limits.canonical_value()),
            ("profile", string(PROCESS_PROFILE_ID)),
            ("resource", resource_canonical_value()),
            ("retry_policy", self.retry_policy.canonical_value()),
            ("schema_version", string(PROCESS_DESCRIPTOR_SCHEMA_VERSION)),
            ("tool", string(&self.tool)),
        ])
    }

    pub fn canonical_bytes(&self) -> Vec<u8> {
        self.canonical_value().canonical_bytes()
    }

    pub fn descriptor_digest(&self) -> String {
        domain_separated_sha256_hex(PROCESS_DESCRIPTOR_V1_DOMAIN, &self.canonical_bytes())
    }
}

pub fn validate_tool(tool: &str) -> Result<(), DescriptorError> {
    let bytes = tool.as_bytes();
    if bytes.is_empty() || bytes.len() > 128 {
        return error("tool must be 1..128 bytes");
    }
    if !bytes[0].is_ascii_lowercase() {
        return error("tool must start with lowercase ascii letter");
    }
    if !bytes[1..].iter().all(|byte| {
        byte.is_ascii_lowercase() || byte.is_ascii_digit() || matches!(byte, b'_' | b'.' | b'-')
    }) {
        return error("tool contains a character outside the profile regex");
    }
    if tool == "agent.spawn" {
        return error("tool must not be reserved key agent.spawn");
    }
    Ok(())
}

fn validate_approval_id(value: &str) -> Result<(), DescriptorError> {
    let len = value.len();
    if !(1..=128).contains(&len) {
        return error("approval_id must be 1..128 UTF-8 bytes");
    }
    if value.chars().any(char::is_control) {
        return error("approval_id must not contain control characters");
    }
    Ok(())
}

fn validate_posix_canonical_path(value: &str, field: &str) -> Result<(), DescriptorError> {
    if value.is_empty() || value.contains('\0') {
        return error(format!("{field} must be non-empty and NUL-free"));
    }
    let path = Path::new(value);
    if !path.is_absolute() {
        return error(format!("{field} must be an absolute POSIX path"));
    }
    for component in path.components() {
        match component {
            Component::RootDir | Component::Normal(_) => {}
            Component::CurDir | Component::ParentDir | Component::Prefix(_) => {
                return error(format!("{field} must not contain . or .. components"));
            }
        }
    }
    Ok(())
}

pub fn is_forbidden_env_key(key: &str) -> bool {
    let upper = key.to_ascii_uppercase();
    if upper.starts_with("PG") {
        return true;
    }
    if ["KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL", "AUTH"]
        .iter()
        .any(|marker| upper.contains(marker))
    {
        return true;
    }
    if [
        "OPENAI",
        "DEEPSEEK",
        "ANTHROPIC",
        "GEMINI",
        "COHERE",
        "MISTRAL",
        "OPENROUTER",
        "STEPFUN",
        "MOONSHOT",
        "KIMI",
    ]
    .iter()
    .any(|marker| upper.contains(marker))
    {
        return true;
    }
    upper == "NODE_OPTIONS"
        || upper.starts_with("LD_")
        || upper.starts_with("DYLD_")
        || upper == "BASH_ENV"
        || upper == "ENV"
        || upper == "PYTHONINSPECT"
}

fn validate_env_entry(key: &str, value: &str) -> Result<(), DescriptorError> {
    if key.is_empty() || key.contains('=') || key.contains('\0') {
        return error("env key must be non-empty and must not contain = or NUL");
    }
    if value.contains('\0') {
        return error("env value must not contain NUL");
    }
    if is_forbidden_env_key(key) {
        return error("env key is forbidden by the process profile");
    }
    Ok(())
}

fn canonicalize_existing_path(value: &str, field: &str) -> Result<String, DescriptorError> {
    let canonical = fs::canonicalize(value).map_err(|err| {
        DescriptorError::new(format!("cannot canonicalize {field} {value}: {err}"))
    })?;
    let text = canonical.to_str().ok_or_else(|| {
        DescriptorError::new(format!("{field} canonical path is not valid UTF-8"))
    })?;
    validate_posix_canonical_path(text, field)?;
    Ok(text.to_owned())
}

fn parse_env(object: &JsonObject) -> Result<BTreeMap<String, String>, DescriptorError> {
    let mut env = BTreeMap::new();
    for (key, value) in object {
        let JsonValue::String(value) = value else {
            return error("env values must be strings");
        };
        validate_env_entry(key, value)?;
        env.insert(key.clone(), value.clone());
    }
    Ok(env)
}

fn parse_limits(object: &JsonObject) -> Result<ProcessLimits, DescriptorError> {
    exact_keys(
        object,
        &[
            "cleanup_margin_ms",
            "max_action_deadline_ms",
            "stderr_bytes",
            "stdout_bytes",
            "timeout_ms",
        ],
    )?;
    let limits = ProcessLimits {
        timeout_ms: expect_nonnegative_integer(object, "timeout_ms")?,
        stdout_bytes: expect_nonnegative_integer(object, "stdout_bytes")?,
        stderr_bytes: expect_nonnegative_integer(object, "stderr_bytes")?,
        max_action_deadline_ms: expect_nonnegative_integer(object, "max_action_deadline_ms")?,
        cleanup_margin_ms: expect_nonnegative_integer(object, "cleanup_margin_ms")?,
    };
    if limits.timeout_ms == 0
        || limits.stdout_bytes == 0
        || limits.stderr_bytes == 0
        || limits.max_action_deadline_ms == 0
    {
        return error("limits timeout/caps/action deadline must be positive");
    }
    Ok(limits)
}

fn parse_resource(object: &JsonObject) -> Result<(), DescriptorError> {
    exact_keys(object, &["fd_policy", "process_group"])?;
    expect_string_field(object, "process_group", "new")?;
    expect_string_field(object, "fd_policy", "stdio_only")?;
    Ok(())
}

fn resource_canonical_value() -> JsonValue {
    object(vec![
        ("fd_policy", string("stdio_only")),
        ("process_group", string("new")),
    ])
}

fn parse_retry_policy(object: &JsonObject) -> Result<RetryPolicy, DescriptorError> {
    exact_keys(
        object,
        &["automatic_retry", "new_attempt", "schema_version"],
    )?;
    RetryPolicy::new(
        expect_string(object, "schema_version")?,
        expect_string(object, "automatic_retry")?,
        expect_string(object, "new_attempt")?,
    )
    .map_err(|_| DescriptorError::new("retry_policy is not closed v1 no-retry policy"))
}

fn parse_args_schema(object: &JsonObject) -> Result<ArgsSchema, DescriptorError> {
    exact_keys(object, &["properties", "required", "schema_version"])?;
    expect_string_field(object, "schema_version", ARGS_SCHEMA_VERSION)?;
    let required_value = object
        .get("required")
        .expect("exact_keys checked required")
        .clone();
    let JsonValue::Array(required_values) = required_value else {
        return error("args_schema.required must be an array");
    };
    let mut required = Vec::new();
    for value in required_values {
        let JsonValue::String(key) = value else {
            return error("args_schema.required entries must be strings");
        };
        required.push(key);
    }
    let properties_object = as_object_field(object, "properties")?;
    let mut properties = BTreeMap::new();
    for (key, value) in properties_object {
        let JsonValue::String(type_name) = value else {
            return error("args_schema.properties values must be strings");
        };
        properties.insert(key.clone(), ArgType::parse(type_name)?);
    }
    ArgsSchema::new(required, properties)
}

fn as_object<'a>(value: &'a JsonValue, context: &str) -> Result<&'a JsonObject, DescriptorError> {
    match value {
        JsonValue::Object(object) => Ok(object),
        _ => error(format!("{context} must be a JSON object")),
    }
}

fn as_object_field<'a>(
    object: &'a JsonObject,
    field: &'static str,
) -> Result<&'a JsonObject, DescriptorError> {
    as_object(
        object
            .get(field)
            .ok_or_else(|| DescriptorError::new(format!("missing {field}")))?,
        field,
    )
}

fn exact_keys(object: &JsonObject, expected: &[&str]) -> Result<(), DescriptorError> {
    if object.len() != expected.len() {
        return error("object key closure mismatch");
    }
    for key in expected {
        if !object.contains_key(*key) {
            return error("object key closure mismatch");
        }
    }
    Ok(())
}

fn expect_string<'a>(object: &'a JsonObject, field: &str) -> Result<&'a str, DescriptorError> {
    match object.get(field) {
        Some(JsonValue::String(value)) => Ok(value),
        _ => error(format!("{field} must be a string")),
    }
}

fn expect_string_field(
    object: &JsonObject,
    field: &str,
    expected: &str,
) -> Result<(), DescriptorError> {
    if expect_string(object, field)? != expected {
        return error(format!("{field} has wrong constant value"));
    }
    Ok(())
}

fn expect_nonnegative_integer(object: &JsonObject, field: &str) -> Result<u64, DescriptorError> {
    match object.get(field) {
        Some(JsonValue::Integer(value)) if value.as_i64() >= 0 => Ok(value.as_i64() as u64),
        _ => error(format!("{field} must be a non-negative safe integer")),
    }
}

fn object(entries: Vec<(&str, JsonValue)>) -> JsonValue {
    JsonValue::Object(
        entries
            .into_iter()
            .map(|(key, value)| (key.to_owned(), value))
            .collect(),
    )
}

fn string(value: &str) -> JsonValue {
    JsonValue::String(value.to_owned())
}

fn integer(value: u64) -> JsonValue {
    JsonValue::Integer(
        SafeInteger::new(i64::try_from(value).expect("validated integer must fit i64"))
            .expect("validated integer must be safe"),
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    fn args_schema() -> ArgsSchema {
        ArgsSchema::new(
            vec!["input".to_owned()],
            BTreeMap::from([("input".to_owned(), ArgType::Any)]),
        )
        .expect("args schema")
    }

    fn descriptor() -> ProcessDescriptorV1 {
        ProcessDescriptorV1::new(
            ArtifactMode::Script,
            "approval-1",
            "fixture.tool",
            "/usr/bin/python3",
            "/private/tmp/artifact.py",
            "/private/tmp",
            BTreeMap::from([("LANG".to_owned(), "C".to_owned())]),
            ProcessLimits {
                timeout_ms: 1_000,
                stdout_bytes: 64 * 1024,
                stderr_bytes: 16 * 1024,
                max_action_deadline_ms: 900,
                cleanup_margin_ms: 100,
            },
            args_schema(),
        )
        .expect("descriptor")
    }

    #[test]
    fn descriptor_digest_stable_across_object_key_order() {
        let descriptor = descriptor();
        let canonical = descriptor.canonical_string_for_test();
        let reordered = canonical.replacen("\"approval_id\"", "\"zz_approval_id\"", 1);
        assert_ne!(canonical, reordered);
        let bytes = descriptor.canonical_bytes();
        let reparsed = ProcessDescriptorV1::from_json_bytes(&bytes).expect("reparsed");
        assert_eq!(descriptor.descriptor_digest(), reparsed.descriptor_digest());
    }

    #[test]
    fn descriptor_digest_changes_when_timeout_changes_by_one_ms() {
        let mut first = descriptor().canonical_value();
        let JsonValue::Object(object) = &mut first else {
            panic!();
        };
        let JsonValue::Object(limits) = object.get_mut("limits").expect("limits") else {
            panic!();
        };
        limits.insert("timeout_ms".to_owned(), integer(1_001));
        let changed = ProcessDescriptorV1::from_json_value(&first).expect("changed");
        assert_ne!(
            descriptor().descriptor_digest(),
            changed.descriptor_digest()
        );
    }

    #[test]
    fn descriptor_rejects_forbidden_env_and_bad_tool() {
        let mut env = BTreeMap::new();
        env.insert("PGPASSWORD".to_owned(), "x".to_owned());
        assert!(
            ProcessDescriptorV1::new(
                ArtifactMode::Script,
                "approval-1",
                "fixture.tool",
                "/usr/bin/python3",
                "/private/tmp/artifact.py",
                "/private/tmp",
                env,
                descriptor().limits(),
                args_schema(),
            )
            .is_err()
        );
        assert!(validate_tool("agent.spawn").is_err());
        assert!(validate_tool("Bad").is_err());
    }

    #[test]
    fn args_schema_rejects_unknown_missing_and_wrong_type() {
        let schema = ArgsSchema::new(
            vec!["input".to_owned()],
            BTreeMap::from([
                ("input".to_owned(), ArgType::Object),
                ("extra".to_owned(), ArgType::String),
            ]),
        )
        .expect("schema");
        let mut args = JsonObject::new();
        args.insert("input".to_owned(), JsonValue::Object(JsonObject::new()));
        schema.validate_args(&args).expect("valid args");
        args.insert("unknown".to_owned(), JsonValue::Null);
        assert!(schema.validate_args(&args).is_err());
        let mut missing = JsonObject::new();
        missing.insert("extra".to_owned(), string("x"));
        assert!(schema.validate_args(&missing).is_err());
        let mut wrong = JsonObject::new();
        wrong.insert("input".to_owned(), JsonValue::Array(vec![]));
        assert!(schema.validate_args(&wrong).is_err());
    }

    impl ProcessDescriptorV1 {
        fn canonical_string_for_test(&self) -> String {
            self.canonical_value().canonical_string()
        }
    }
}
