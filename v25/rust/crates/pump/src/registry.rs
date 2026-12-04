//! Immutable approved registry and PGNUM approval-source validation.
//!
//! Approval bytes and raw pin bytes are distinct types.  A raw pin can be
//! evidence for a match, but it can never construct an approval source.

use crate::canonical::{
    CompactValue, JsonPath, PgExactSource, PythonPolicy, PythonValue, RawJsonbSnapshot,
};
use crate::descriptor::validate_descriptor;
use crate::renderers::{RendererRef, RendererRegistry};
use crate::schema;
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, BTreeSet};
use std::path::Path;
use std::sync::Arc;

pub type Result<T> = std::result::Result<T, Failure>;

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Failure {
    Legacy {
        stage: &'static str,
        reason: &'static str,
    },
    Diagnostic(&'static str),
}

impl Failure {
    pub fn stage(&self) -> &'static str {
        match self {
            Self::Legacy { stage, .. } => stage,
            Self::Diagnostic(_) => "approval_integrity",
        }
    }
    pub fn reason(&self) -> &'static str {
        match self {
            Self::Legacy { reason, .. } => reason,
            Self::Diagnostic(reason) => reason,
        }
    }
}

pub fn legacy(stage: &'static str, reason: &'static str) -> Failure {
    Failure::Legacy { stage, reason }
}

fn diagnostic(reason: &'static str) -> Failure {
    Failure::Diagnostic(reason)
}

pub fn sha256_hex(raw: &[u8]) -> String {
    let digest = Sha256::digest(raw);
    let mut out = String::with_capacity(64);
    for byte in digest {
        out.push_str(&format!("{byte:02x}"));
    }
    out
}

pub fn hex_decode(raw: &str) -> Result<Vec<u8>> {
    if raw.len() % 2 != 0
        || !raw
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    {
        return Err(diagnostic("snapshot_hex"));
    }
    let digit = |v: u8| if v <= b'9' { v - b'0' } else { v - b'a' + 10 };
    Ok(raw
        .as_bytes()
        .chunks_exact(2)
        .map(|v| (digit(v[0]) << 4) | digit(v[1]))
        .collect())
}

fn sha_field(raw: &str) -> Result<String> {
    if raw.len() != 64 || hex_decode(raw)?.len() != 32 {
        return Err(diagnostic("snapshot_sha"));
    }
    Ok(raw.to_owned())
}

fn cps(raw: &str) -> Vec<u32> {
    raw.chars().map(u32::from).collect()
}

fn text_value(raw: &str) -> Result<PythonValue> {
    PythonValue::from_text(cps(raw)).map_err(|_| diagnostic("snapshot_text"))
}

fn integer_value(raw: &str) -> PythonValue {
    PythonValue::from_integer(raw.to_owned()).expect("fixed positive integer")
}

fn object_value(entries: Vec<(&str, PythonValue)>) -> Result<PythonValue> {
    PythonValue::object(
        entries
            .into_iter()
            .map(|(key, value)| (cps(key), value))
            .collect(),
    )
    .map_err(|_| diagnostic("snapshot_object"))
}

fn field(value: &PythonValue, key: &str) -> Result<PythonValue> {
    value.member(key).ok_or(diagnostic("snapshot_field"))
}

fn optional_text(value: &PythonValue) -> Result<Option<String>> {
    if value.view().is_null() {
        return Ok(None);
    }
    value.text().map(Some).ok_or(diagnostic("snapshot_text"))
}

fn text(value: &PythonValue) -> Result<String> {
    value.text().ok_or(diagnostic("snapshot_text"))
}

fn integer(value: &PythonValue) -> Result<u64> {
    let n = value.number().ok_or(diagnostic("snapshot_integer"))?;
    if n.is_empty() || !n.bytes().all(|b| b.is_ascii_digit()) {
        return Err(diagnostic("snapshot_integer"));
    }
    n.parse().map_err(|_| diagnostic("snapshot_integer"))
}

fn boolean(value: &PythonValue) -> Result<bool> {
    value.boolean().ok_or(diagnostic("snapshot_boolean"))
}

fn array(value: &PythonValue) -> Result<Vec<PythonValue>> {
    let views = value
        .view()
        .array_items()
        .ok_or(diagnostic("snapshot_array"))?;
    views
        .map(|view| value.subtree(view).ok_or(diagnostic("snapshot_arena")))
        .collect()
}

fn closed(value: &PythonValue, keys: &[&str]) -> Result<()> {
    let Some(items) = value.view().object_items() else {
        return Err(diagnostic("snapshot_object"));
    };
    let mut seen = BTreeSet::new();
    for (key, _) in items {
        let key: Option<String> = key.iter().map(|point| char::from_u32(*point)).collect();
        seen.insert(key.ok_or(diagnostic("snapshot_key"))?);
    }
    if seen != keys.iter().map(|key| key.to_string()).collect() {
        return Err(diagnostic("snapshot_fields"));
    }
    Ok(())
}

fn parse_python(raw: &[u8]) -> Result<PythonValue> {
    PythonValue::parse_utf8(raw, PythonPolicy::default()).map_err(|_| diagnostic("snapshot_json"))
}

fn parse_canonical_python(raw: &[u8], reason: &'static str) -> Result<PythonValue> {
    let value = parse_python(raw)?;
    if value
        .canonical_bytes()
        .map_err(|_| diagnostic("snapshot_source_not_canonical"))?
        != raw
    {
        return Err(diagnostic(reason));
    }
    Ok(value)
}

fn parse_pg_exact(raw: &[u8]) -> Result<PgExactSource> {
    PgExactSource::parse(raw).map_err(|_| diagnostic("pg_identity_incompatible"))
}

fn pg_exact_bytes(raw: &[u8]) -> Result<Vec<u8>> {
    parse_pg_exact(raw)?
        .canonical_bytes()
        .map_err(|_| diagnostic("pg_identity_incompatible"))
}

#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct InstallKey {
    pub identity: String,
    pub version: String,
    pub manifest_digest: String,
    pub artifact_digest: String,
    pub adapter_digest: String,
}

impl InstallKey {
    pub fn new(
        identity: &str,
        version: &str,
        manifest_digest: &str,
        artifact_digest: &str,
        adapter_digest: &str,
    ) -> Result<Self> {
        if identity.is_empty() || version.is_empty() {
            return Err(diagnostic("snapshot_identity"));
        }
        Ok(Self {
            identity: identity.to_owned(),
            version: version.to_owned(),
            manifest_digest: sha_field(manifest_digest)?,
            artifact_digest: sha_field(artifact_digest)?,
            adapter_digest: sha_field(adapter_digest)?,
        })
    }

    pub fn lookup_normalized(&self) -> Result<Self> {
        Ok(Self {
            identity: self.identity.clone(),
            version: self.version.clone(),
            manifest_digest: self.manifest_digest.to_lowercase(),
            artifact_digest: self.artifact_digest.to_lowercase(),
            adapter_digest: self.adapter_digest.to_lowercase(),
        })
    }

    fn from_python(value: &PythonValue) -> Result<Self> {
        closed(
            value,
            &[
                "adapter_digest",
                "artifact_digest",
                "identity",
                "manifest_digest",
                "version",
            ],
        )?;
        Self::new(
            &text(&field(value, "identity")?)?,
            &text(&field(value, "version")?)?,
            &text(&field(value, "manifest_digest")?)?,
            &text(&field(value, "artifact_digest")?)?,
            &text(&field(value, "adapter_digest")?)?,
        )
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ApprovalOrigin {
    Bootstrap,
    ReplaceRegistry,
}

#[derive(Clone)]
pub struct ApprovedSource {
    bytes: Arc<[u8]>,
    digest: String,
    revision: String,
    origin: ApprovalOrigin,
}

impl ApprovedSource {
    pub fn capture(
        raw: Vec<u8>,
        digest: &str,
        revision: &str,
        origin: ApprovalOrigin,
    ) -> Result<Self> {
        if sha256_hex(&raw) != digest {
            return Err(diagnostic("snapshot_digest"));
        }
        let parsed = parse_canonical_python(&raw, "snapshot_source_not_canonical")?;
        closed(&parsed, &["entries", "revision", "v"])?;
        if integer(&field(&parsed, "v")?)? != 1
            || text(&field(&parsed, "revision")?)? != revision
            || revision.is_empty()
        {
            return Err(diagnostic("snapshot_revision"));
        }
        array(&field(&parsed, "entries")?)?;
        Ok(Self {
            bytes: raw.into(),
            digest: digest.to_owned(),
            revision: revision.to_owned(),
            origin,
        })
    }

    pub fn revision(&self) -> &str {
        &self.revision
    }
    pub fn digest(&self) -> &str {
        &self.digest
    }
    pub fn bytes(&self) -> &[u8] {
        &self.bytes
    }
    pub fn origin(&self) -> ApprovalOrigin {
        self.origin
    }
    fn document(&self) -> Result<PythonValue> {
        parse_python(&self.bytes)
    }
}

#[derive(Clone)]
pub enum ToolDescriptor {
    V1 {
        value: PythonValue,
        helper_bytes: Arc<[u8]>,
        pg_bytes: Arc<[u8]>,
    },
    V2 {
        value: schema::Value,
    },
}

#[derive(Clone)]
pub struct ApprovedTool {
    key: String,
    descriptor: ToolDescriptor,
    descriptor_digest: String,
    timeout_ms: u64,
    render: Option<RendererRef>,
    output_schema: Option<schema::Value>,
}

impl ApprovedTool {
    /// Checked constructor for the v1 legacy tool shape and the v2 validated shape.
    /// `descriptor_source` is approval input A.  It is never derived from a pin.
    pub fn new_checked(
        key: &str,
        descriptor_source: &[u8],
        descriptor_digest: &str,
        timeout_ms: u64,
    ) -> Result<Self> {
        if key.is_empty() || !(1..=300000).contains(&timeout_ms) {
            return Err(legacy("ApprovedTool", "approved_tool_invalid"));
        }
        sha_field(descriptor_digest)
            .map_err(|_| legacy("ApprovedTool", "approved_tool_invalid"))?;
        let python = parse_python(descriptor_source)
            .map_err(|_| legacy("ApprovedTool", "invalid_descriptor"))?;
        let version = field(&python, "v")
            .ok()
            .and_then(|v| v.number().map(str::to_owned));
        match version.as_deref() {
            Some("1") => {
                let helper = python
                    .legacy_pg_bytes()
                    .map_err(|_| legacy("ApprovedTool", "invalid_descriptor"))?;
                if sha256_hex(&helper) != descriptor_digest {
                    return Err(legacy(
                        "ApprovedTool",
                        "constructor_descriptor_digest_mismatch",
                    ));
                }
                let pg = pg_exact_bytes(descriptor_source)
                    .map_err(|_| legacy("ApprovedTool", "invalid_descriptor"))?;
                Ok(Self {
                    key: key.to_owned(),
                    descriptor: ToolDescriptor::V1 {
                        value: python,
                        helper_bytes: helper.into(),
                        pg_bytes: pg.into(),
                    },
                    descriptor_digest: descriptor_digest.to_owned(),
                    timeout_ms,
                    render: None,
                    output_schema: None,
                })
            }
            Some("2") => {
                let value = schema::Value::parse_j(descriptor_source)
                    .map_err(|_| legacy("ApprovedTool", "invalid_descriptor"))?;
                let renderers = RendererRegistry::builtins();
                let validated = validate_descriptor(value.view(), None, &renderers)
                    .map_err(|_| legacy("ApprovedTool", "invalid_descriptor"))?;
                if validated.key() != key || validated.limits().timeout_ms != timeout_ms as i64 {
                    return Err(legacy("ApprovedTool", "approved_tool_invalid"));
                }
                validated
                    .compile_parameters()
                    .and_then(|_| validated.compile_output())
                    .map_err(|_| legacy("ApprovedTool", "invalid_descriptor"))?;
                let helper = value
                    .legacy_pg_bytes()
                    .map_err(|_| legacy("ApprovedTool", "invalid_descriptor"))?;
                if sha256_hex(&helper) != descriptor_digest {
                    return Err(legacy(
                        "ApprovedTool",
                        "constructor_descriptor_digest_mismatch",
                    ));
                }
                let output = validated
                    .document()
                    .view()
                    .member("tool")
                    .and_then(|tool| tool.member("output_schema"))
                    .ok_or(legacy("ApprovedTool", "invalid_descriptor"))?
                    .own();
                Ok(Self {
                    key: key.to_owned(),
                    descriptor: ToolDescriptor::V2 { value },
                    descriptor_digest: descriptor_digest.to_owned(),
                    timeout_ms,
                    render: Some(validated.render().clone()),
                    output_schema: Some(output),
                })
            }
            _ => Err(legacy("ApprovedTool", "invalid_descriptor")),
        }
    }

    pub fn key(&self) -> &str {
        &self.key
    }
    pub fn descriptor_digest(&self) -> &str {
        &self.descriptor_digest
    }
    pub fn timeout_ms(&self) -> u64 {
        self.timeout_ms
    }
    fn helper_bytes(&self) -> Result<Vec<u8>> {
        match &self.descriptor {
            ToolDescriptor::V1 { helper_bytes, .. } => Ok(helper_bytes.to_vec()),
            ToolDescriptor::V2 { value } => value
                .legacy_pg_bytes()
                .map_err(|_| diagnostic("descriptor_helper_unavailable")),
        }
    }
    fn pg_bytes(&self) -> Result<Vec<u8>> {
        match &self.descriptor {
            ToolDescriptor::V1 { pg_bytes, .. } => Ok(pg_bytes.to_vec()),
            ToolDescriptor::V2 { value } => value
                .legacy_pg_bytes()
                .map_err(|_| diagnostic("descriptor_pg_unavailable")),
        }
    }
}

#[derive(Clone)]
pub struct ApprovedAdapter {
    pub adapter_id: String,
    pub language: String,
    pub key: InstallKey,
    pub descriptor_digest: String,
    pub argv: [String; 2],
    pub cwd: String,
    pub environment_allowlist: Vec<String>,
    pub tool_key: String,
    pub description: String,
    pub timeout_ms: u64,
    pub stdout_limit: u64,
    pub stderr_limit: u64,
    tool: ApprovedTool,
}

pub struct ApprovedAdapterSpec {
    pub adapter_id: String,
    pub language: String,
    pub install: InstallKey,
    pub descriptor_source: Vec<u8>,
    pub descriptor_digest: String,
    pub argv: [String; 2],
    pub cwd: String,
    pub environment_allowlist: Vec<String>,
    pub tool_key: String,
    pub timeout_ms: u64,
    pub stdout_limit: u64,
    pub stderr_limit: u64,
}

impl ApprovedAdapter {
    pub fn new_checked(spec: ApprovedAdapterSpec) -> Result<Self> {
        for value in [
            &spec.adapter_id,
            &spec.language,
            &spec.install.identity,
            &spec.install.version,
            &spec.tool_key,
            &spec.cwd,
        ] {
            if value.is_empty() {
                return Err(legacy("ApprovedAdapter", "approved_adapter_invalid"));
            }
        }
        if spec
            .argv
            .iter()
            .any(|part| part.is_empty() || part.contains('\0') || !Path::new(part).is_absolute())
            || !Path::new(&spec.cwd).is_absolute()
            || spec.cwd.contains('\0')
            || !Path::new(&spec.cwd).is_dir()
        {
            return Err(legacy(
                "ApprovedAdapter",
                "cwd must be an existing absolute directory",
            ));
        }
        if spec.environment_allowlist.iter().any(String::is_empty)
            || !(1..=300000).contains(&spec.timeout_ms)
            || spec.stdout_limit == 0
            || spec.stderr_limit == 0
        {
            return Err(legacy("ApprovedAdapter", "approved_adapter_invalid"));
        }
        let python = parse_python(&spec.descriptor_source)
            .map_err(|_| legacy("ApprovedAdapter", "invalid_descriptor"))?;
        if field(&python, "v")
            .ok()
            .and_then(|v| v.number().map(str::to_owned))
            .as_deref()
            != Some("1")
        {
            return Err(legacy("ApprovedAdapter", "invalid_descriptor"));
        }
        let tool_object =
            field(&python, "tool").map_err(|_| legacy("ApprovedAdapter", "invalid_descriptor"))?;
        let description = text(&field(&tool_object, "description")?)
            .map_err(|_| legacy("ApprovedAdapter", "invalid_descriptor"))?;
        let parameters = field(&tool_object, "parameters")
            .map_err(|_| legacy("ApprovedAdapter", "invalid_descriptor"))?;
        if parameters.view().object_items().is_none() {
            return Err(legacy("ApprovedAdapter", "invalid_descriptor"));
        }
        let helper = python
            .legacy_pg_bytes()
            .map_err(|_| legacy("ApprovedAdapter", "invalid_descriptor"))?;
        if sha256_hex(&helper) != spec.descriptor_digest {
            return Err(legacy(
                "ApprovedAdapter",
                "constructor_descriptor_digest_mismatch",
            ));
        }
        let pg = pg_exact_bytes(&spec.descriptor_source)
            .map_err(|_| legacy("ApprovedAdapter", "invalid_descriptor"))?;
        let tool = ApprovedTool {
            key: spec.tool_key.clone(),
            descriptor: ToolDescriptor::V1 {
                value: python,
                helper_bytes: helper.into(),
                pg_bytes: pg.into(),
            },
            descriptor_digest: spec.descriptor_digest.clone(),
            timeout_ms: spec.timeout_ms,
            render: None,
            output_schema: None,
        };
        Ok(Self {
            adapter_id: spec.adapter_id,
            language: spec.language,
            key: spec.install,
            descriptor_digest: spec.descriptor_digest,
            argv: spec.argv,
            cwd: spec.cwd,
            environment_allowlist: spec.environment_allowlist,
            tool_key: spec.tool_key,
            description,
            timeout_ms: spec.timeout_ms,
            stdout_limit: spec.stdout_limit,
            stderr_limit: spec.stderr_limit,
            tool,
        })
    }

    pub fn tool(&self) -> &ApprovedTool {
        &self.tool
    }
}

#[derive(Clone)]
pub struct ApprovedPlugin {
    pub adapter_id: String,
    pub language: String,
    pub key: InstallKey,
    pub argv: [String; 2],
    pub cwd: String,
    pub environment_allowlist: Vec<String>,
    pub tools: Vec<ApprovedTool>,
    pub workspace_root: String,
    pub timeout_ms: u64,
    pub timeout_cap_ms: u64,
    pub stdout_limit: u64,
    pub stderr_limit: u64,
}

#[derive(Clone)]
pub enum RegistryEntry {
    Adapter(ApprovedAdapter),
    Plugin(ApprovedPlugin),
}

impl RegistryEntry {
    pub fn install_key(&self) -> &InstallKey {
        match self {
            Self::Adapter(entry) => &entry.key,
            Self::Plugin(entry) => &entry.key,
        }
    }
    pub fn adapter_id(&self) -> &str {
        match self {
            Self::Adapter(entry) => &entry.adapter_id,
            Self::Plugin(entry) => &entry.adapter_id,
        }
    }
    fn tool_for(&self, key: &str) -> Option<&ApprovedTool> {
        match self {
            Self::Adapter(entry) => (entry.tool_key == key).then_some(&entry.tool),
            Self::Plugin(entry) => entry.tools.iter().find(|tool| tool.key() == key),
        }
    }
    fn adapter_tool(&self) -> Option<&ApprovedTool> {
        match self {
            Self::Adapter(entry) => Some(&entry.tool),
            Self::Plugin(_) => None,
        }
    }
}

fn string_array(value: &PythonValue) -> Result<Vec<String>> {
    array(value)?.iter().map(text).collect()
}

pub const LEGACY_NODE_DECLARATION_JSON: &str = "{\"adapter\":\"v24.line-json\",\"language\":\"node\",\"protocol\":\"v24.line-json.v2\",\"version\":2}";
pub const LEGACY_NODE_DECLARATION_SHA256: &str =
    "06451360abe502b96b23115973a5797af50954909a9555a8d4e0a0a9fd9a60ec";

fn validate_execution(
    entry_language: &str,
    adapter_digest: &str,
    execution: &PythonValue,
) -> Result<()> {
    closed(execution, &["declaration", "runtime_digest"])?;
    let runtime_digest = sha_field(&text(&field(execution, "runtime_digest")?)?)?;
    let declaration = field(execution, "declaration")?;
    if declaration.view().is_null() {
        if entry_language != "node" {
            return Err(diagnostic("snapshot_legacy_language"));
        }
        // Legacy snapshots retain the adapter digest carried by the approved
        // install identity.  The fixed legacy declaration bytes/digest are
        // exposed separately for declaration-vector verification.
        let _ = adapter_digest;
        return Ok(());
    }
    closed(
        &declaration,
        &[
            "adapter",
            "artifact_mode",
            "bundle_policy",
            "language",
            "protocol",
            "runtime_digest",
            "version",
        ],
    )?;
    if text(&field(&declaration, "adapter")?)? != "v25.line-json"
        || integer(&field(&declaration, "version")?)? != 1
        || text(&field(&declaration, "protocol")?)? != "v24.line-json.v2"
        || text(&field(&declaration, "bundle_policy")?)? != "single-file-v1"
    {
        return Err(diagnostic("snapshot_declaration"));
    }
    let mode = match entry_language {
        "python" | "javascript" | "typescript" | "node" => "script",
        "go" | "rust" | "swift" => "executable",
        _ => return Err(diagnostic("snapshot_language")),
    };
    if text(&field(&declaration, "language")?)? != entry_language
        || text(&field(&declaration, "artifact_mode")?)? != mode
        || text(&field(&declaration, "runtime_digest")?)? != runtime_digest
    {
        return Err(diagnostic("snapshot_execution_binding"));
    }
    let raw = declaration
        .canonical_bytes()
        .map_err(|_| diagnostic("snapshot_declaration"))?;
    let compact = CompactValue::parse(&raw)
        .and_then(|value| value.canonical_bytes())
        .map_err(|_| diagnostic("snapshot_declaration"))?;
    if sha256_hex(&compact) != adapter_digest {
        return Err(diagnostic("snapshot_declaration_digest"));
    }
    Ok(())
}

fn adapter_descriptor_source(description: &str, parameters: &PythonValue) -> Result<Vec<u8>> {
    let tool = object_value(vec![
        ("description", text_value(description)?),
        ("parameters", parameters.clone()),
    ])?;
    let descriptor = object_value(vec![("tool", tool), ("v", integer_value("1"))])?;
    descriptor
        .canonical_bytes()
        .map_err(|_| diagnostic("snapshot_source_not_canonical"))
}

fn decode_adapter(row: &PythonValue, execution: &PythonValue) -> Result<ApprovedAdapter> {
    closed(
        row,
        &[
            "adapter_digest",
            "adapter_id",
            "argv",
            "artifact_digest",
            "cwd",
            "description",
            "descriptor_digest",
            "entry_kind",
            "environment_allowlist",
            "identity",
            "language",
            "manifest_digest",
            "parameters_hex",
            "stderr_limit",
            "stdout_limit",
            "timeout_ms",
            "tool_key",
            "version",
        ],
    )?;
    if text(&field(row, "entry_kind")?)? != "ApprovedAdapter" {
        return Err(diagnostic("snapshot_entry_kind"));
    }
    let language = text(&field(row, "language")?)?;
    let install = InstallKey::new(
        &text(&field(row, "identity")?)?,
        &text(&field(row, "version")?)?,
        &text(&field(row, "manifest_digest")?)?,
        &text(&field(row, "artifact_digest")?)?,
        &text(&field(row, "adapter_digest")?)?,
    )?;
    validate_execution(&language, &install.adapter_digest, execution)?;
    let argv_values = string_array(&field(row, "argv")?)?;
    if argv_values.len() != 2 {
        return Err(diagnostic("snapshot_argv"));
    }
    let parameters = parse_canonical_python(
        &hex_decode(&text(&field(row, "parameters_hex")?)?)?,
        "snapshot_source_not_canonical",
    )
    .map_err(|_| diagnostic("snapshot_original_constructor"))?;
    let description = text(&field(row, "description")?)?;
    let descriptor_source = adapter_descriptor_source(&description, &parameters)?;
    ApprovedAdapter::new_checked(ApprovedAdapterSpec {
        adapter_id: text(&field(row, "adapter_id")?)?,
        language,
        install,
        descriptor_source,
        descriptor_digest: text(&field(row, "descriptor_digest")?)?,
        argv: [argv_values[0].clone(), argv_values[1].clone()],
        cwd: text(&field(row, "cwd")?)?,
        environment_allowlist: string_array(&field(row, "environment_allowlist")?)?,
        tool_key: text(&field(row, "tool_key")?)?,
        timeout_ms: integer(&field(row, "timeout_ms")?)?,
        stdout_limit: integer(&field(row, "stdout_limit")?)?,
        stderr_limit: integer(&field(row, "stderr_limit")?)?,
    })
    .map_err(|_| diagnostic("snapshot_original_constructor"))
}

fn decode_plugin_tool(row: &PythonValue) -> Result<ApprovedTool> {
    closed(
        row,
        &[
            "descriptor_digest",
            "descriptor_hex",
            "key",
            "output_schema_hex",
            "render",
            "timeout_ms",
        ],
    )?;
    let descriptor = hex_decode(&text(&field(row, "descriptor_hex")?)?)?;
    let key = text(&field(row, "key")?)?;
    let timeout = integer(&field(row, "timeout_ms")?)?;
    let tool = ApprovedTool::new_checked(
        &key,
        &descriptor,
        &text(&field(row, "descriptor_digest")?)?,
        timeout,
    )
    .map_err(|_| diagnostic("snapshot_original_constructor"))?;
    let output_hex = optional_text(&field(row, "output_schema_hex")?)?
        .ok_or(diagnostic("snapshot_original_constructor"))?;
    let output_source = hex_decode(&output_hex)?;
    let output = schema::Value::parse_j(&output_source)
        .map_err(|_| diagnostic("snapshot_original_constructor"))?;
    let expected = tool
        .output_schema
        .as_ref()
        .ok_or(diagnostic("snapshot_original_constructor"))?;
    if output
        .view()
        .j_bytes()
        .map_err(|_| diagnostic("snapshot_original_constructor"))?
        != expected
            .view()
            .j_bytes()
            .map_err(|_| diagnostic("snapshot_original_constructor"))?
    {
        return Err(diagnostic("snapshot_original_constructor"));
    }
    let render = field(row, "render")?;
    closed(&render, &["digest", "id", "version"])?;
    let render_ref = tool
        .render
        .as_ref()
        .ok_or(diagnostic("snapshot_original_constructor"))?;
    if text(&field(&render, "id")?)? != render_ref.id
        || integer(&field(&render, "version")?)? as i64 != render_ref.version
        || text(&field(&render, "digest")?)? != render_ref.digest
    {
        return Err(diagnostic("snapshot_original_constructor"));
    }
    Ok(tool)
}

fn decode_plugin(row: &PythonValue, execution: &PythonValue) -> Result<ApprovedPlugin> {
    closed(
        row,
        &[
            "adapter_digest",
            "adapter_id",
            "argv",
            "artifact_digest",
            "cwd",
            "entry_kind",
            "environment_allowlist",
            "identity",
            "language",
            "manifest_digest",
            "protocol",
            "stderr_limit",
            "stdout_limit",
            "timeout_cap_ms",
            "timeout_ms",
            "tools",
            "version",
            "workspace_root",
        ],
    )?;
    if text(&field(row, "entry_kind")?)? != "ApprovedPlugin"
        || integer(&field(row, "protocol")?)? != 2
    {
        return Err(diagnostic("snapshot_entry_kind"));
    }
    let language = text(&field(row, "language")?)?;
    let install = InstallKey::new(
        &text(&field(row, "identity")?)?,
        &text(&field(row, "version")?)?,
        &text(&field(row, "manifest_digest")?)?,
        &text(&field(row, "artifact_digest")?)?,
        &text(&field(row, "adapter_digest")?)?,
    )?;
    validate_execution(&language, &install.adapter_digest, execution)?;
    let argv_values = string_array(&field(row, "argv")?)?;
    if argv_values.len() != 2
        || argv_values
            .iter()
            .any(|part| !Path::new(part).is_absolute() || part.contains('\0'))
    {
        return Err(diagnostic("snapshot_argv"));
    }
    let cwd = text(&field(row, "cwd")?)?;
    let workspace_root = text(&field(row, "workspace_root")?)?;
    if !Path::new(&cwd).is_absolute()
        || !Path::new(&workspace_root).is_absolute()
        || cwd.contains('\0')
        || workspace_root.contains('\0')
    {
        return Err(diagnostic("snapshot_original_constructor"));
    }
    let timeout_ms = integer(&field(row, "timeout_ms")?)?;
    let timeout_cap_ms = integer(&field(row, "timeout_cap_ms")?)?;
    if !(1..=300000).contains(&timeout_ms) || !(1..=25000).contains(&timeout_cap_ms) {
        return Err(diagnostic("snapshot_original_constructor"));
    }
    let tools = array(&field(row, "tools")?)?
        .iter()
        .map(decode_plugin_tool)
        .collect::<Result<Vec<_>>>()?;
    if tools.is_empty() || tools.len() > 16 {
        return Err(diagnostic("snapshot_original_constructor"));
    }
    let mut keys = BTreeSet::new();
    for tool in &tools {
        if !keys.insert(tool.key().to_owned()) || tool.timeout_ms() > timeout_cap_ms {
            return Err(diagnostic("snapshot_original_constructor"));
        }
    }
    Ok(ApprovedPlugin {
        adapter_id: text(&field(row, "adapter_id")?)?,
        language,
        key: install,
        argv: [argv_values[0].clone(), argv_values[1].clone()],
        cwd,
        environment_allowlist: string_array(&field(row, "environment_allowlist")?)?,
        tools,
        workspace_root,
        timeout_ms,
        timeout_cap_ms,
        stdout_limit: integer(&field(row, "stdout_limit")?)?,
        stderr_limit: integer(&field(row, "stderr_limit")?)?,
    })
}

#[derive(Clone)]
pub struct RegistryRevision {
    source: ApprovedSource,
    entries: Vec<RegistryEntry>,
    by_key: BTreeMap<InstallKey, usize>,
    by_id: BTreeMap<String, usize>,
}

impl RegistryRevision {
    pub fn validate(source: ApprovedSource) -> Result<Self> {
        let document = source.document()?;
        let mut entries = Vec::new();
        let mut by_key = BTreeMap::new();
        let mut by_id = BTreeMap::new();
        for item in array(&field(&document, "entries")?)? {
            closed(&item, &["entry", "execution"])?;
            let entry_row = field(&item, "entry")?;
            let execution = field(&item, "execution")?;
            let kind = text(&field(&entry_row, "entry_kind")?)?;
            let entry = match kind.as_str() {
                "ApprovedAdapter" => {
                    RegistryEntry::Adapter(decode_adapter(&entry_row, &execution)?)
                }
                "ApprovedPlugin" => RegistryEntry::Plugin(decode_plugin(&entry_row, &execution)?),
                _ => return Err(diagnostic("snapshot_entry_kind")),
            };
            let index = entries.len();
            if by_key.insert(entry.install_key().clone(), index).is_some() {
                return Err(legacy(
                    "registry",
                    "ambiguous approved adapter for install key",
                ));
            }
            if by_id.insert(entry.adapter_id().to_owned(), index).is_some() {
                return Err(legacy("registry", "duplicate adapter_id"));
            }
            entries.push(entry);
        }
        Ok(Self {
            source,
            entries,
            by_key,
            by_id,
        })
    }

    pub fn revision(&self) -> &str {
        self.source.revision()
    }
    pub fn source(&self) -> &ApprovedSource {
        &self.source
    }
    pub fn entries(&self) -> &[RegistryEntry] {
        &self.entries
    }
    pub fn by_id(&self, adapter_id: &str) -> Option<&RegistryEntry> {
        self.by_id
            .get(adapter_id)
            .map(|index| &self.entries[*index])
    }
    pub fn lookup_install(&self, install: &InstallKey) -> Result<&RegistryEntry> {
        let normalized = install
            .lookup_normalized()
            .map_err(|_| legacy("lookup_install", "install_invalid"))?;
        self.by_key
            .get(&normalized)
            .map(|index| &self.entries[*index])
            .ok_or(legacy("lookup_install", "adapter_not_approved"))
    }
}

#[derive(Clone)]
pub struct ReaderPin {
    pub capture_id: String,
    pub wire: Vec<u8>,
    pub descriptor: Vec<u8>,
    pub semantic_bytes: Vec<u8>,
    pub digest: String,
    pub descriptor_span: (usize, usize),
}

impl ReaderPin {
    /// Raw reader facts only.  This constructor records bytes; it grants no approval.
    pub fn from_parts(
        capture_id: String,
        wire: Vec<u8>,
        descriptor: Vec<u8>,
        semantic_bytes: Vec<u8>,
        digest: String,
        descriptor_span: (usize, usize),
    ) -> Self {
        Self {
            capture_id,
            wire,
            descriptor,
            semantic_bytes,
            digest,
            descriptor_span,
        }
    }
}

#[derive(Clone)]
pub struct PinView {
    pub key: Option<String>,
    pub descriptor: PythonValue,
    pub descriptor_digest: String,
}

impl PinView {
    pub fn from_parts(
        key: Option<String>,
        descriptor_source: &[u8],
        descriptor_digest: &str,
    ) -> Result<Self> {
        Ok(Self {
            key,
            descriptor: parse_python(descriptor_source)
                .map_err(|_| legacy("pin", "descriptor_missing"))?,
            descriptor_digest: descriptor_digest.to_owned(),
        })
    }
}

pub struct ToolBinding<'a> {
    pub entry: &'a RegistryEntry,
    pub tool: &'a ApprovedTool,
}

fn compare_tool(tool: &ApprovedTool, pin: &PinView, stage: &'static str) -> Result<()> {
    let pin_helper = pin
        .descriptor
        .legacy_pg_bytes()
        .map_err(|_| legacy(stage, "descriptor_mismatch"))?;
    if tool.helper_bytes()? != pin_helper {
        return Err(legacy(stage, "descriptor_mismatch"));
    }
    if tool.descriptor_digest() != pin.descriptor_digest.to_lowercase() {
        return Err(legacy(stage, "descriptor_digest_mismatch"));
    }
    Ok(())
}

impl RegistryRevision {
    pub fn match_pin<'a>(&'a self, install: &InstallKey, pin: &PinView) -> Result<ToolBinding<'a>> {
        let entry = self
            .lookup_install(install)
            .map_err(|failure| match failure {
                Failure::Legacy { reason, .. } => legacy("match_pin", reason),
                other => other,
            })?;
        let tool = entry
            .adapter_tool()
            .ok_or(legacy("match_pin", "protocol_mismatch"))?;
        compare_tool(tool, pin, "match_pin")?;
        Ok(ToolBinding { entry, tool })
    }

    pub fn match_tool<'a>(
        &'a self,
        install: &InstallKey,
        pin: &PinView,
        key: &str,
    ) -> Result<ToolBinding<'a>> {
        let entry = self
            .lookup_install(install)
            .map_err(|failure| match failure {
                Failure::Legacy { reason, .. } => legacy("match_tool", reason),
                other => other,
            })?;
        if pin.key.as_deref() != Some(key) {
            return Err(legacy("match_tool", "pin_key_mismatch"));
        }
        let tool = entry
            .tool_for(key)
            .ok_or(legacy("match_tool", "tool_not_approved"))?;
        compare_tool(tool, pin, "match_tool")?;
        Ok(ToolBinding { entry, tool })
    }
}

#[derive(Clone, Copy)]
pub struct ApprovalBinding<'a> {
    pub install: &'a InstallKey,
    pub descriptor_source: &'a [u8],
    pub descriptor_digest: &'a str,
}

impl RegistryRevision {
    /// Validate a frozen snapshot, then bind each legacy adapter entry to its
    /// independent approval-source bytes A.  The descriptor's Python/helper
    /// semantics must be identical; lexical PG source scale is deliberately
    /// retained in A and is not flattened into the canonical snapshot fields.
    pub fn validate_with_approval_bindings(
        source: ApprovedSource,
        bindings: &[ApprovalBinding<'_>],
    ) -> Result<Self> {
        let base = Self::validate(source)?;
        if base.entries.len() != bindings.len() {
            return Err(diagnostic("approval_binding_count"));
        }
        let mut entries = base.entries.clone();
        for (index, entry) in entries.iter_mut().enumerate() {
            let RegistryEntry::Adapter(existing) = entry else {
                return Err(diagnostic("approval_binding_entry_kind"));
            };
            let binding = bindings[index];
            if binding.install != &existing.key
                || binding.descriptor_digest != existing.descriptor_digest
            {
                return Err(diagnostic("approval_binding_identity"));
            }
            let rebound = ApprovedAdapter::new_checked(ApprovedAdapterSpec {
                adapter_id: existing.adapter_id.clone(),
                language: existing.language.clone(),
                install: existing.key.clone(),
                descriptor_source: binding.descriptor_source.to_vec(),
                descriptor_digest: binding.descriptor_digest.to_owned(),
                argv: existing.argv.clone(),
                cwd: existing.cwd.clone(),
                environment_allowlist: existing.environment_allowlist.clone(),
                tool_key: existing.tool_key.clone(),
                timeout_ms: existing.timeout_ms,
                stdout_limit: existing.stdout_limit,
                stderr_limit: existing.stderr_limit,
            })?;
            if rebound.tool.helper_bytes()? != existing.tool.helper_bytes()? {
                return Err(diagnostic("approval_binding_descriptor_semantics"));
            }
            *entry = RegistryEntry::Adapter(rebound);
        }
        Ok(Self {
            source: base.source,
            entries,
            by_key: base.by_key,
            by_id: base.by_id,
        })
    }
}

pub struct Registry {
    current: Arc<RegistryRevision>,
    used: BTreeSet<String>,
}

impl Registry {
    pub fn initial(source: ApprovedSource) -> Result<Self> {
        let current = Arc::new(RegistryRevision::validate(source)?);
        Ok(Self {
            used: BTreeSet::from([current.revision().to_owned()]),
            current,
        })
    }

    pub fn capture(&self) -> Arc<RegistryRevision> {
        Arc::clone(&self.current)
    }

    /// Validate the complete replacement before publishing it.  Every error path
    /// returns before mutation, so a captured or current old revision is unchanged.
    pub fn replace_registry(
        &mut self,
        expected_revision: &str,
        source: ApprovedSource,
    ) -> Result<()> {
        if expected_revision != self.current.revision() {
            return Err(diagnostic("snapshot_expected_revision"));
        }
        let candidate = Arc::new(RegistryRevision::validate(source)?);
        if self.used.contains(candidate.revision()) {
            return Err(diagnostic("snapshot_revision_reuse"));
        }
        self.used.insert(candidate.revision().to_owned());
        self.current = candidate;
        Ok(())
    }
}

#[derive(Clone)]
pub struct ApprovalRow {
    pub index: usize,
    pub id: String,
    pub origin: String,
    pub digest_kind: String,
    pub a_hex: String,
    pub d: String,
    pub install: InstallKey,
    pub token: String,
}

impl ApprovalRow {
    pub fn approval_bytes(&self) -> Result<Vec<u8>> {
        hex_decode(&self.a_hex)
    }
}

#[derive(Clone)]
pub struct ApprovalBatch {
    pub capture_id: String,
    pub source_bytes: Vec<u8>,
    pub digest: String,
    pub revision: String,
    pub fixture_identity: String,
    rows: Vec<ApprovalRow>,
}

impl ApprovalBatch {
    pub fn rows(&self) -> &[ApprovalRow] {
        &self.rows
    }
    pub fn row_by_id(&self, id: &str) -> Option<&ApprovalRow> {
        self.rows.iter().find(|row| row.id == id)
    }
    pub fn row_for_target(&self, index: usize, target_capture: &str) -> Result<&ApprovalRow> {
        if self.capture_id != format!("reference-{}", self.fixture_identity)
            || !target_capture.starts_with("target-")
            || target_capture == format!("target-{}", self.fixture_identity)
        {
            return Err(diagnostic("approval_source_unproven"));
        }
        if sha256_hex(&self.source_bytes) != self.digest
            || self.revision != format!("reference:{}", self.digest)
        {
            return Err(diagnostic("approval_revision_integrity"));
        }
        self.rows.get(index).ok_or(diagnostic("approval_index"))
    }
}

pub enum ApprovalSnapshot {
    ReferenceBatch(ApprovalBatch),
    BootstrapMatrix(BootstrapApprovalMatrix),
}

fn parse_approval_row(value: &PythonValue, index: usize) -> Result<ApprovalRow> {
    closed(
        value,
        &[
            "A_hex",
            "D",
            "I",
            "digest_kind",
            "id",
            "origin",
            "reference_descriptor_hex",
            "reference_wire_hex",
            "source_capture_id",
            "token",
        ],
    )?;
    Ok(ApprovalRow {
        index,
        id: text(&field(value, "id")?)?,
        origin: text(&field(value, "origin")?)?,
        digest_kind: text(&field(value, "digest_kind")?)?,
        a_hex: text(&field(value, "A_hex")?)?,
        d: sha_field(&text(&field(value, "D")?)?)?,
        install: InstallKey::from_python(&field(value, "I")?)?,
        token: text(&field(value, "token")?)?,
    })
}

fn load_reference_batch(artifact: &PythonValue) -> Result<ApprovalBatch> {
    closed(
        artifact,
        &[
            "capture_id",
            "digest",
            "fixture_identity",
            "reference_fixture_closed",
            "revision",
            "source_hex",
        ],
    )?;
    let source_bytes = hex_decode(&text(&field(artifact, "source_hex")?)?)?;
    let digest = sha256_hex(&source_bytes);
    let recorded_digest = text(&field(artifact, "digest")?)?;
    let revision = text(&field(artifact, "revision")?)?;
    let capture_id = text(&field(artifact, "capture_id")?)?;
    let fixture_identity = text(&field(artifact, "fixture_identity")?)?;
    if recorded_digest != digest
        || revision != format!("reference:{digest}")
        || capture_id != format!("reference-{fixture_identity}")
        || !boolean(&field(artifact, "reference_fixture_closed")?)?
    {
        return Err(diagnostic("approval_revision_integrity"));
    }
    let rows_value = parse_python(&source_bytes)?;
    let rows = array(&rows_value)?
        .iter()
        .enumerate()
        .map(|(index, row)| parse_approval_row(row, index))
        .collect::<Result<Vec<_>>>()?;
    Ok(ApprovalBatch {
        capture_id,
        source_bytes,
        digest,
        revision,
        fixture_identity,
        rows,
    })
}

pub struct BootstrapApprovalMatrix {
    pub cases: Vec<BootstrapApprovalCase>,
}

pub struct BootstrapApprovalCase {
    pub id: String,
    pub source_capture_id: String,
    pub constructor_status: String,
    pub stage: String,
    pub digest: Option<String>,
    pub snapshot: Option<ApprovedSource>,
}

fn load_bootstrap_matrix(artifact: &PythonValue) -> Result<BootstrapApprovalMatrix> {
    closed(
        artifact,
        &["cases", "format", "milestone_acceptance", "scope", "v"],
    )?;
    if text(&field(artifact, "format")?)? != "v25-m1-p0-approved-snapshot-sources"
        || integer(&field(artifact, "v")?)? != 1
        || boolean(&field(artifact, "milestone_acceptance")?)?
    {
        return Err(diagnostic("snapshot_matrix_source_binding"));
    }
    let mut cases = Vec::new();
    for row in array(&field(artifact, "cases")?)? {
        closed(
            &row,
            &[
                "constructor_status",
                "digest",
                "id",
                "snapshot",
                "source_capture_id",
                "stage",
            ],
        )?;
        let status = text(&field(&row, "constructor_status")?)?;
        let stage = text(&field(&row, "stage")?)?;
        if stage != "ApprovedAdapter" {
            return Err(diagnostic("snapshot_matrix_source_binding"));
        }
        let digest = optional_text(&field(&row, "digest")?)?;
        let snapshot_value = field(&row, "snapshot")?;
        let snapshot = if snapshot_value.view().is_null() {
            if status != "rejected" || digest.is_some() {
                return Err(diagnostic("snapshot_matrix_source_binding"));
            }
            None
        } else {
            if status != "accepted" {
                return Err(diagnostic("snapshot_matrix_source_binding"));
            }
            let raw = snapshot_value
                .canonical_bytes()
                .map_err(|_| diagnostic("snapshot_matrix_source_binding"))?;
            let digest = digest
                .clone()
                .ok_or(diagnostic("snapshot_matrix_source_binding"))?;
            let revision = text(&field(&snapshot_value, "revision")?)?;
            let source =
                ApprovedSource::capture(raw, &digest, &revision, ApprovalOrigin::Bootstrap)?;
            RegistryRevision::validate(source.clone())?;
            Some(source)
        };
        cases.push(BootstrapApprovalCase {
            id: text(&field(&row, "id")?)?,
            source_capture_id: text(&field(&row, "source_capture_id")?)?,
            constructor_status: status,
            stage,
            digest,
            snapshot,
        });
    }
    Ok(BootstrapApprovalMatrix { cases })
}

/// Load a frozen approval-source artifact.  This function consumes only the
/// artifact bytes supplied by the caller; it does not read private drafts,
/// target pins, the filesystem, or a database.
pub fn load_approval_snapshot(raw_artifact: &[u8]) -> Result<ApprovalSnapshot> {
    let artifact = parse_python(raw_artifact)?;
    if artifact.member("source_hex").is_some() {
        return Ok(ApprovalSnapshot::ReferenceBatch(load_reference_batch(
            &artifact,
        )?));
    }
    if artifact.member("cases").is_some() {
        return Ok(ApprovalSnapshot::BootstrapMatrix(load_bootstrap_matrix(
            &artifact,
        )?));
    }
    Err(diagnostic("approval_source_unproven"))
}

fn descriptor_span_from_wire(wire: &[u8]) -> Result<(usize, usize)> {
    let snapshot =
        RawJsonbSnapshot::capture(wire).map_err(|_| diagnostic("pin_exact_source_missing"))?;
    let (span, _) = snapshot
        .exact_at(&[
            JsonPath::Key("items"),
            JsonPath::Index(0),
            JsonPath::Key("descriptor"),
        ])
        .map_err(|_| diagnostic("pin_exact_source_binding"))?;
    Ok((span.start, span.end))
}

fn install_key_matches(left: &InstallKey, right: &InstallKey) -> bool {
    left.identity == right.identity
        && left.version == right.version
        && left.manifest_digest.to_lowercase() == right.manifest_digest.to_lowercase()
        && left.artifact_digest.to_lowercase() == right.artifact_digest.to_lowercase()
        && left.adapter_digest.to_lowercase() == right.adapter_digest.to_lowercase()
}

/// Validate the raw-pin/source integrity predicate after the frozen legacy
/// constructor and match sequence.  The legacy result is never moved earlier.
pub fn validate_recorded_pin<'a>(
    revision: &'a RegistryRevision,
    approval: &ApprovalRow,
    pin: &ReaderPin,
    install: &InstallKey,
    method: &'static str,
) -> Result<ToolBinding<'a>> {
    if pin.wire.first() != Some(&1) {
        return Err(diagnostic("pin_exact_source_missing"));
    }
    let semantic =
        parse_python(&pin.semantic_bytes).map_err(|_| diagnostic("pin_exact_source_binding"))?;
    let envelope =
        parse_python(&pin.wire[1..]).map_err(|_| diagnostic("pin_exact_source_binding"))?;
    let items = array(&field(&envelope, "items")?)?;
    if items.len() != 1 {
        return Err(diagnostic("pin_exact_source_binding"));
    }
    let key = text(&field(&items[0], "key")?).ok();
    let pin_view = PinView {
        key: key.clone(),
        descriptor: semantic,
        descriptor_digest: pin.digest.clone(),
    };
    let binding = if method == "match_pin" {
        revision.match_pin(install, &pin_view)?
    } else {
        revision.match_tool(install, &pin_view, key.as_deref().unwrap_or(""))?
    };
    if !install_key_matches(install, &approval.install) {
        return Err(diagnostic("install_identity_mismatch"));
    }
    let item_descriptor = field(&items[0], "descriptor")?;
    if item_descriptor
        .canonical_bytes()
        .map_err(|_| diagnostic("pin_exact_source_binding"))?
        != pin.semantic_bytes
        || text(&field(&items[0], "descriptor_digest")?)? != pin.digest
    {
        return Err(diagnostic("pin_exact_source_binding"));
    }
    let pg_document = parse_pg_exact(&pin.wire[1..])?;
    if pg_document
        .canonical_bytes()
        .map_err(|_| diagnostic("pin_wire_not_pg_text"))?
        != pin.wire[1..]
    {
        return Err(diagnostic("pin_wire_not_pg_text"));
    }
    if descriptor_span_from_wire(&pin.wire)? != pin.descriptor_span {
        return Err(diagnostic("pin_exact_source_binding"));
    }
    let (start, end) = pin.descriptor_span;
    if start == 0
        || start >= end
        || end > pin.wire.len()
        || pin.wire[start..end] != pin.descriptor[..]
    {
        return Err(diagnostic("pin_exact_source_binding"));
    }
    let tool = binding.tool;
    let helper = tool.helper_bytes()?;
    let pg = tool.pg_bytes()?;
    if helper != pg || pg != pin.descriptor {
        return Err(diagnostic("pg_identity_incompatible"));
    }
    let digest = sha256_hex(&pin.descriptor);
    if approval.d != digest
        || sha256_hex(&helper) != digest
        || sha256_hex(&pg) != digest
        || pin.digest != digest
    {
        return Err(diagnostic("pin_digest_integrity_error"));
    }
    Ok(binding)
}
