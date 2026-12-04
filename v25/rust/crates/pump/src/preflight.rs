//! Approved artifact preflight and the single consume-once execution handoff.
//!
//! This module is the only B3 production path that resolves and reads runtime
//! or artifact files.  The checks are a trusted-build contract, not a claim of
//! atomic hash-exec or a sandbox against arbitrary concurrent replacement.

use crate::canonical::{CompactValue, PythonPolicy, PythonValue};
use crate::process_io::{
    self, ProcessCompletion, ProcessSpec, STDERR_LIMIT, STDIN_LIMIT, STDOUT_LIMIT,
};
use crate::registry::{RegistryEntry, sha256_hex};
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::fs::{self, Metadata, OpenOptions};
use std::io::{self, Read};
use std::os::unix::fs::{MetadataExt, OpenOptionsExt};
use std::path::{Path, PathBuf};

const STAGE_INPUT: &str = "preflight_input";
const STAGE_STAT: &str = "preflight_stat";
const STAGE_READ: &str = "preflight_read";
const STAGE_VALIDATE: &str = "preflight_validate";
const STAGE_RECHECK: &str = "spawn_recheck";
const STAGE_FINAL_GATE: &str = "final_gate";

pub type Result<T> = std::result::Result<T, PreflightRejection>;

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct PreflightRejection {
    stage: &'static str,
    reason: &'static str,
}

impl PreflightRejection {
    fn new(stage: &'static str, reason: &'static str) -> Self {
        Self { stage, reason }
    }
    pub fn stage(&self) -> &'static str {
        self.stage
    }
    pub fn reason(&self) -> &'static str {
        self.reason
    }
}

fn reject<T>(stage: &'static str, reason: &'static str) -> Result<T> {
    Err(PreflightRejection::new(stage, reason))
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Role {
    Cwd,
    Runtime,
    Artifact,
}

#[derive(Clone, Copy, Debug)]
enum ReasonKind {
    Missing,
    Unreadable,
    ResolveFailed,
    NotRegular,
    OpenFailed,
    ReadFailed,
    DigestMismatch,
    OwnerExecRequired,
    SetidForbidden,
    NotNative,
    MetadataChanged,
}

fn reason(role: Role, kind: ReasonKind) -> &'static str {
    match (role, kind) {
        (Role::Cwd, ReasonKind::Missing) => "cwd_missing",
        (Role::Cwd, ReasonKind::Unreadable) => "cwd_unreadable",
        (Role::Cwd, ReasonKind::ResolveFailed) => "cwd_resolve_failed",
        (Role::Cwd, ReasonKind::NotRegular) => "cwd_not_directory",
        (Role::Cwd, ReasonKind::OpenFailed) => "cwd_open_failed",
        (Role::Cwd, ReasonKind::ReadFailed) => "cwd_read_failed",
        (Role::Cwd, ReasonKind::DigestMismatch) => "cwd_digest_mismatch",
        (Role::Cwd, ReasonKind::OwnerExecRequired) => "cwd_owner_exec_required",
        (Role::Cwd, ReasonKind::SetidForbidden) => "cwd_setid_forbidden",
        (Role::Cwd, ReasonKind::NotNative) => "cwd_not_native",
        (Role::Cwd, ReasonKind::MetadataChanged) => "cwd_metadata_changed",
        (Role::Runtime, ReasonKind::Missing) => "runtime_missing",
        (Role::Runtime, ReasonKind::Unreadable) => "runtime_unreadable",
        (Role::Runtime, ReasonKind::ResolveFailed) => "runtime_resolve_failed",
        (Role::Runtime, ReasonKind::NotRegular) => "runtime_not_regular",
        (Role::Runtime, ReasonKind::OpenFailed) => "runtime_open_failed",
        (Role::Runtime, ReasonKind::ReadFailed) => "runtime_read_failed",
        (Role::Runtime, ReasonKind::DigestMismatch) => "runtime_digest_mismatch",
        (Role::Runtime, ReasonKind::OwnerExecRequired) => "runtime_owner_exec_required",
        (Role::Runtime, ReasonKind::SetidForbidden) => "runtime_setid_forbidden",
        (Role::Runtime, ReasonKind::NotNative) => "runtime_not_native",
        (Role::Runtime, ReasonKind::MetadataChanged) => "runtime_metadata_changed",
        (Role::Artifact, ReasonKind::Missing) => "artifact_missing",
        (Role::Artifact, ReasonKind::Unreadable) => "artifact_unreadable",
        (Role::Artifact, ReasonKind::ResolveFailed) => "artifact_resolve_failed",
        (Role::Artifact, ReasonKind::NotRegular) => "artifact_not_regular",
        (Role::Artifact, ReasonKind::OpenFailed) => "artifact_open_failed",
        (Role::Artifact, ReasonKind::ReadFailed) => "artifact_read_failed",
        (Role::Artifact, ReasonKind::DigestMismatch) => "artifact_digest_mismatch",
        (Role::Artifact, ReasonKind::OwnerExecRequired) => "artifact_owner_exec_required",
        (Role::Artifact, ReasonKind::SetidForbidden) => "artifact_setid_forbidden",
        (Role::Artifact, ReasonKind::NotNative) => "artifact_not_native",
        (Role::Artifact, ReasonKind::MetadataChanged) => "artifact_metadata_changed",
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
struct NodeIdentity {
    dev: u64,
    ino: u64,
    uid: u32,
    gid: u32,
    mode: u32,
    size: u64,
}

impl NodeIdentity {
    fn of(metadata: &Metadata) -> Self {
        Self {
            dev: metadata.dev(),
            ino: metadata.ino(),
            uid: metadata.uid(),
            gid: metadata.gid(),
            mode: metadata.mode(),
            size: metadata.size(),
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct FileIdentity {
    requested: PathBuf,
    resolved: PathBuf,
    dev: u64,
    ino: u64,
    uid: u32,
    gid: u32,
    mode: u32,
    size: u64,
    sha256: String,
}

impl FileIdentity {
    pub fn requested(&self) -> &Path {
        &self.requested
    }
    pub fn resolved(&self) -> &Path {
        &self.resolved
    }
    pub fn dev(&self) -> u64 {
        self.dev
    }
    pub fn ino(&self) -> u64 {
        self.ino
    }
    pub fn mode(&self) -> u32 {
        self.mode
    }
    pub fn size(&self) -> u64 {
        self.size
    }
    pub fn sha256(&self) -> &str {
        &self.sha256
    }
    fn same_execution_identity(&self, other: &Self) -> bool {
        self.resolved == other.resolved
            && self.dev == other.dev
            && self.ino == other.ino
            && self.sha256 == other.sha256
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct DirectoryIdentity {
    requested: PathBuf,
    resolved: PathBuf,
    dev: u64,
    ino: u64,
}

impl DirectoryIdentity {
    pub fn requested(&self) -> &Path {
        &self.requested
    }
    pub fn resolved(&self) -> &Path {
        &self.resolved
    }
    pub fn dev(&self) -> u64 {
        self.dev
    }
    pub fn ino(&self) -> u64 {
        self.ino
    }
}

struct InitialStat {
    requested: PathBuf,
    resolved: PathBuf,
    metadata: Metadata,
    node: NodeIdentity,
}

fn io_reason(role: Role, error: &io::Error) -> &'static str {
    match error.kind() {
        io::ErrorKind::NotFound => reason(role, ReasonKind::Missing),
        io::ErrorKind::PermissionDenied => reason(role, ReasonKind::Unreadable),
        _ => reason(role, ReasonKind::ResolveFailed),
    }
}

fn initial_stat(path: &Path, role: Role, stage: &'static str) -> Result<InitialStat> {
    if !path.is_absolute() {
        return reject(stage, reason(role, ReasonKind::ResolveFailed));
    }
    fs::symlink_metadata(path)
        .map_err(|error| PreflightRejection::new(stage, io_reason(role, &error)))?;
    let resolved = fs::canonicalize(path)
        .map_err(|error| PreflightRejection::new(stage, io_reason(role, &error)))?;
    let metadata = fs::metadata(&resolved)
        .map_err(|error| PreflightRejection::new(stage, io_reason(role, &error)))?;
    let node = NodeIdentity::of(&metadata);
    Ok(InitialStat {
        requested: path.to_path_buf(),
        resolved,
        metadata,
        node,
    })
}

fn validate_file_shape(initial: &InitialStat, role: Role, stage: &'static str) -> Result<()> {
    if !initial.metadata.is_file() {
        return reject(stage, reason(role, ReasonKind::NotRegular));
    }
    Ok(())
}

fn validate_security(
    node: &NodeIdentity,
    role: Role,
    executable: bool,
    stage: &'static str,
) -> Result<()> {
    if node.mode & 0o6000 != 0 {
        return reject(stage, reason(role, ReasonKind::SetidForbidden));
    }
    if executable && node.mode & 0o100 == 0 {
        return reject(stage, reason(role, ReasonKind::OwnerExecRequired));
    }
    Ok(())
}

fn native_executable_prefix(prefix: &[u8; 4]) -> bool {
    #[cfg(target_os = "macos")]
    {
        // Thin Mach-O (32/64-bit, both endiannesses) and fat Mach-O
        // (including 64-bit fat variants) in their on-disk byte order.
        matches!(
            prefix,
            [0xce, 0xfa, 0xed, 0xfe]
                | [0xfe, 0xed, 0xfa, 0xce]
                | [0xcf, 0xfa, 0xed, 0xfe]
                | [0xfe, 0xed, 0xfa, 0xcf]
                | [0xca, 0xfe, 0xba, 0xbe]
                | [0xbe, 0xba, 0xfe, 0xca]
                | [0xca, 0xfe, 0xba, 0xbf]
                | [0xbf, 0xba, 0xfe, 0xca]
        )
    }
    #[cfg(not(target_os = "macos"))]
    {
        prefix == &[0x7f, b'E', b'L', b'F']
    }
}

fn hash_approved_file(
    initial: InitialStat,
    expected_digest: &str,
    role: Role,
    executable: bool,
    stage: &'static str,
) -> Result<FileIdentity> {
    validate_file_shape(&initial, role, stage)?;
    let mut options = OpenOptions::new();
    options.read(true);
    options.custom_flags(rustix::fs::OFlags::NOFOLLOW.bits() as i32);
    let read_stage = if stage == STAGE_VALIDATE {
        STAGE_READ
    } else {
        stage
    };
    let mut file = options
        .open(&initial.resolved)
        .map_err(|_| PreflightRejection::new(read_stage, reason(role, ReasonKind::OpenFailed)))?;
    let opened = NodeIdentity::of(&file.metadata().map_err(|_| {
        PreflightRejection::new(read_stage, reason(role, ReasonKind::MetadataChanged))
    })?);
    if opened.dev != initial.node.dev || opened.ino != initial.node.ino {
        return reject(read_stage, reason(role, ReasonKind::MetadataChanged));
    }
    let mut hasher = Sha256::new();
    let mut buffer = [0_u8; 65536];
    let mut prefix = [0_u8; 4];
    let mut prefix_len = 0_usize;
    loop {
        let count = file.read(&mut buffer).map_err(|_| {
            PreflightRejection::new(read_stage, reason(role, ReasonKind::ReadFailed))
        })?;
        if count == 0 {
            break;
        }
        if prefix_len < prefix.len() {
            let needed = prefix.len() - prefix_len;
            let copied = needed.min(count);
            prefix[prefix_len..prefix_len + copied].copy_from_slice(&buffer[..copied]);
            prefix_len += copied;
        }
        hasher.update(&buffer[..count]);
    }
    let after_open = NodeIdentity::of(&file.metadata().map_err(|_| {
        PreflightRejection::new(read_stage, reason(role, ReasonKind::MetadataChanged))
    })?);
    let after_path = NodeIdentity::of(&fs::metadata(&initial.resolved).map_err(|_| {
        PreflightRejection::new(read_stage, reason(role, ReasonKind::MetadataChanged))
    })?);
    if opened != after_open || opened != after_path {
        return reject(read_stage, reason(role, ReasonKind::MetadataChanged));
    }
    let digest = hasher.finalize();
    let mut actual = String::with_capacity(64);
    for byte in digest {
        actual.push_str(&format!("{byte:02x}"));
    }
    if actual != expected_digest {
        return reject(stage, reason(role, ReasonKind::DigestMismatch));
    }
    if executable && (prefix_len < prefix.len() || !native_executable_prefix(&prefix)) {
        return reject(stage, reason(role, ReasonKind::NotNative));
    }
    validate_security(&opened, role, executable, stage)?;
    Ok(FileIdentity {
        requested: initial.requested,
        resolved: initial.resolved,
        dev: opened.dev,
        ino: opened.ino,
        uid: opened.uid,
        gid: opened.gid,
        mode: opened.mode,
        size: opened.size,
        sha256: actual,
    })
}

fn directory_identity(initial: InitialStat, stage: &'static str) -> Result<DirectoryIdentity> {
    if !initial.metadata.is_dir() {
        return reject(stage, "cwd_not_directory");
    }
    Ok(DirectoryIdentity {
        requested: initial.requested,
        resolved: initial.resolved,
        dev: initial.node.dev,
        ino: initial.node.ino,
    })
}

fn hex64(raw: &str) -> bool {
    raw.len() == 64
        && raw
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

fn artifact_mode(language: &str) -> Option<&'static str> {
    match language {
        "python" | "javascript" | "typescript" => Some("script"),
        "go" | "rust" | "swift" => Some("executable"),
        _ => None,
    }
}

fn declaration_digest(language: &str, mode: &str, runtime_digest: &str) -> Result<String> {
    let raw = format!(
        "{{\"adapter\":\"v25.line-json\",\"artifact_mode\":\"{mode}\",\"bundle_policy\":\"single-file-v1\",\"language\":\"{language}\",\"protocol\":\"v24.line-json.v2\",\"runtime_digest\":\"{runtime_digest}\",\"version\":1}}"
    );
    let python = PythonValue::parse_utf8(raw.as_bytes(), PythonPolicy::default())
        .map_err(|_| PreflightRejection::new(STAGE_VALIDATE, "declaration_encoding"))?;
    let canonical = python
        .canonical_bytes()
        .map_err(|_| PreflightRejection::new(STAGE_VALIDATE, "declaration_encoding"))?;
    let compact = CompactValue::parse(&canonical)
        .and_then(|value| value.canonical_bytes())
        .map_err(|_| PreflightRejection::new(STAGE_VALIDATE, "declaration_encoding"))?;
    Ok(sha256_hex(&compact))
}

struct EntryConfig<'a> {
    language: &'a str,
    argv: &'a [String; 2],
    cwd: &'a str,
    environment_allowlist: &'a [String],
    timeout_ms: u64,
    stdout_limit: u64,
    stderr_limit: u64,
    artifact_digest: &'a str,
    adapter_digest: &'a str,
}

fn entry_config(entry: &RegistryEntry) -> EntryConfig<'_> {
    match entry {
        RegistryEntry::Adapter(entry) => EntryConfig {
            language: &entry.language,
            argv: &entry.argv,
            cwd: &entry.cwd,
            environment_allowlist: &entry.environment_allowlist,
            timeout_ms: entry.timeout_ms,
            stdout_limit: entry.stdout_limit,
            stderr_limit: entry.stderr_limit,
            artifact_digest: &entry.key.artifact_digest,
            adapter_digest: &entry.key.adapter_digest,
        },
        RegistryEntry::Plugin(entry) => EntryConfig {
            language: &entry.language,
            argv: &entry.argv,
            cwd: &entry.cwd,
            environment_allowlist: &entry.environment_allowlist,
            timeout_ms: entry.timeout_ms,
            stdout_limit: entry.stdout_limit,
            stderr_limit: entry.stderr_limit,
            artifact_digest: &entry.key.artifact_digest,
            adapter_digest: &entry.key.adapter_digest,
        },
    }
}

fn prohibited_env(key: &str) -> bool {
    let upper = key.to_ascii_uppercase();
    upper.starts_with("PG")
        || upper.contains("DSN")
        || upper.contains("BOOTSTRAP")
        || upper.contains("IPC_FD")
        || upper.ends_with("_API_KEY")
        || [
            "DEEPSEEK_API_KEY",
            "OPENAI_API_KEY",
            "ANTHROPIC_API_KEY",
            "GOOGLE_API_KEY",
            "GEMINI_API_KEY",
            "AZURE_OPENAI_API_KEY",
            "PYTHONPATH",
            "PYTHONHOME",
            "NODE_PATH",
            "NODE_OPTIONS",
            "LD_PRELOAD",
            "LD_LIBRARY_PATH",
        ]
        .contains(&upper.as_str())
        || upper.starts_with("DYLD_")
}

fn sanitize_environment(
    allowlist: &[String],
    source: &BTreeMap<String, String>,
    known_secret_values: &[Vec<u8>],
) -> Result<BTreeMap<String, String>> {
    let mut result = BTreeMap::new();
    for key in allowlist {
        if key.is_empty() || key.contains('=') || key.contains('\0') {
            return reject(STAGE_VALIDATE, "env_invalid");
        }
        let Some(value) = source.get(key) else {
            continue;
        };
        if value.contains('\0') {
            return reject(STAGE_VALIDATE, "env_invalid");
        }
        let carries_secret = known_secret_values
            .iter()
            .filter(|secret| !secret.is_empty())
            .any(|secret| {
                value
                    .as_bytes()
                    .windows(secret.len())
                    .any(|window| window == secret)
                    || key
                        .as_bytes()
                        .windows(secret.len())
                        .any(|window| window == secret)
            });
        if !prohibited_env(key) && !carries_secret {
            result.insert(key.clone(), value.clone());
        }
    }
    Ok(result)
}

fn validate_entry<'a>(entry: &'a RegistryEntry, runtime_digest: &str) -> Result<EntryConfig<'a>> {
    let config = entry_config(entry);
    let Some(mode) = artifact_mode(config.language) else {
        return reject(STAGE_VALIDATE, "language_not_in_b3");
    };
    if config
        .argv
        .iter()
        .any(|part| part.is_empty() || part.contains('\0') || !Path::new(part).is_absolute())
        || !Path::new(config.cwd).is_absolute()
        || config.cwd.contains('\0')
    {
        return reject(STAGE_INPUT, "argv_or_cwd_invalid");
    }
    if !hex64(runtime_digest) || !hex64(config.artifact_digest) || !hex64(config.adapter_digest) {
        return reject(STAGE_INPUT, "digest_shape_invalid");
    }
    if declaration_digest(config.language, mode, runtime_digest)? != config.adapter_digest {
        return reject(STAGE_VALIDATE, "declaration_binding");
    }
    if !(1..=300000).contains(&config.timeout_ms) {
        return reject(STAGE_VALIDATE, "timeout_invalid");
    }
    if config.stdout_limit == 0
        || config.stdout_limit > STDOUT_LIMIT as u64
        || config.stderr_limit == 0
        || config.stderr_limit > STDERR_LIMIT as u64
    {
        return reject(STAGE_VALIDATE, "output_limits_invalid");
    }
    Ok(config)
}

pub struct ProcessSpecView<'a> {
    spec: &'a ProcessSpec,
}

impl<'a> ProcessSpecView<'a> {
    pub fn argv(&self) -> &'a [String] {
        &self.spec.argv
    }
    pub fn cwd(&self) -> &'a Path {
        &self.spec.cwd
    }
    pub fn env(&self) -> &'a BTreeMap<String, String> {
        &self.spec.env
    }
    pub fn stdin_len(&self) -> usize {
        self.spec.stdin.len()
    }
    pub fn timeout_ms(&self) -> u64 {
        self.spec.timeout_ms
    }
    pub fn stdout_limit(&self) -> usize {
        self.spec.stdout_limit
    }
    pub fn stderr_limit(&self) -> usize {
        self.spec.stderr_limit
    }
    pub fn excluded_fd_count(&self) -> usize {
        self.spec.excluded_fds.len()
    }
}

pub type FinalGate = Box<
    dyn for<'a> Fn(&ProcessSpecView<'a>) -> std::result::Result<(), &'static str>
        + Send
        + Sync
        + 'static,
>;

#[doc(hidden)]
pub struct PreparedInner {
    spec: ProcessSpec,
    runtime: FileIdentity,
    artifact: FileIdentity,
    cwd: DirectoryIdentity,
    runtime_executable: bool,
    artifact_executable: bool,
    final_gate: FinalGate,
}

/// Linear approved execution value.  It is intentionally not Clone and its
/// only construction site is `prepare_execution` in this module.
pub struct PreparedExecution {
    inner: PreparedInner,
}

impl PreparedExecution {
    pub fn process_spec_view(&self) -> ProcessSpecView<'_> {
        ProcessSpecView {
            spec: &self.inner.spec,
        }
    }
    pub fn runtime_identity(&self) -> &FileIdentity {
        &self.inner.runtime
    }
    pub fn artifact_identity(&self) -> &FileIdentity {
        &self.inner.artifact
    }
    pub fn cwd_identity(&self) -> &DirectoryIdentity {
        &self.inner.cwd
    }
}

fn canonical_utf8(path: &Path, role: Role) -> Result<String> {
    path.to_str().map(str::to_owned).ok_or_else(|| {
        PreflightRejection::new(STAGE_VALIDATE, reason(role, ReasonKind::ResolveFailed))
    })
}

pub fn prepare_execution(
    entry: &RegistryEntry,
    runtime_digest: &str,
    source_env: &BTreeMap<String, String>,
    known_secret_values: &[Vec<u8>],
    stdin: Vec<u8>,
    final_gate: FinalGate,
) -> Result<PreparedExecution> {
    if stdin.len() > STDIN_LIMIT {
        return reject(STAGE_INPUT, "stdin_limit");
    }
    let config = validate_entry(entry, runtime_digest)?;
    let mode = artifact_mode(config.language).expect("language validated");
    let executable = mode == "executable";

    // Stat and resolve every mutable filesystem input before opening or
    // reading any one of them.  No per-file fallback or partial acceptance is
    // possible: the first failure exits the entire preflight.
    let cwd_initial = initial_stat(Path::new(config.cwd), Role::Cwd, STAGE_STAT)?;
    let artifact_initial = initial_stat(Path::new(&config.argv[1]), Role::Artifact, STAGE_STAT)?;
    let runtime_initial = initial_stat(Path::new(&config.argv[0]), Role::Runtime, STAGE_STAT)?;

    let cwd = directory_identity(cwd_initial, STAGE_VALIDATE)?;
    if !artifact_initial.resolved.starts_with(&cwd.resolved) {
        return reject(STAGE_VALIDATE, "artifact_outside_cwd");
    }
    let artifact = hash_approved_file(
        artifact_initial,
        config.artifact_digest,
        Role::Artifact,
        executable,
        STAGE_VALIDATE,
    )?;
    let runtime = hash_approved_file(
        runtime_initial,
        runtime_digest,
        Role::Runtime,
        true,
        STAGE_VALIDATE,
    )?;
    let env = sanitize_environment(
        config.environment_allowlist,
        source_env,
        known_secret_values,
    )?;

    let argv = vec![
        canonical_utf8(runtime.resolved(), Role::Runtime)?,
        canonical_utf8(artifact.resolved(), Role::Artifact)?,
    ];
    let mut spec = ProcessSpec::bounded(argv, cwd.resolved.clone(), env, stdin);
    spec.timeout_ms = config.timeout_ms;
    spec.stdout_limit = config.stdout_limit as usize;
    spec.stderr_limit = config.stderr_limit as usize;
    spec.known_secret_values = known_secret_values.to_vec();
    Ok(PreparedExecution {
        inner: PreparedInner {
            spec,
            runtime,
            artifact,
            cwd,
            runtime_executable: true,
            artifact_executable: executable,
            final_gate,
        },
    })
}

fn recheck_execution(inner: &PreparedInner) -> Result<()> {
    // Repeat the same all-inputs-before-content order immediately before the
    // spawn handoff.  Directories are re-contained only; file identity is
    // content SHA plus (dev,ino), with no ancestor-mtime comparison.
    let cwd_initial = initial_stat(inner.cwd.resolved(), Role::Cwd, STAGE_RECHECK)?;
    let artifact_initial = initial_stat(inner.artifact.resolved(), Role::Artifact, STAGE_RECHECK)?;
    let runtime_initial = initial_stat(inner.runtime.resolved(), Role::Runtime, STAGE_RECHECK)?;
    let cwd = directory_identity(cwd_initial, STAGE_RECHECK)?;
    if !artifact_initial.resolved.starts_with(cwd.resolved()) {
        return reject(STAGE_RECHECK, "artifact_outside_cwd");
    }
    let artifact = hash_approved_file(
        artifact_initial,
        inner.artifact.sha256(),
        Role::Artifact,
        inner.artifact_executable,
        STAGE_RECHECK,
    )?;
    let runtime = hash_approved_file(
        runtime_initial,
        inner.runtime.sha256(),
        Role::Runtime,
        inner.runtime_executable,
        STAGE_RECHECK,
    )?;
    if !artifact.same_execution_identity(&inner.artifact)
        || !runtime.same_execution_identity(&inner.runtime)
    {
        return reject(STAGE_RECHECK, "execution_identity_changed");
    }
    Ok(())
}

/// OG-8 additive synchronous pre-first-await spawn begin.
pub struct PreparedSpawn {
    begin: process_io::BeginOnce,
}

impl PreparedSpawn {
    pub async fn join(self) -> ProcessCompletion {
        process_io::join_once(self.begin).await
    }
}

fn begin_spawn_inner(prepared: PreparedExecution) -> Result<PreparedSpawn> {
    let inner = prepared.inner;
    recheck_execution(&inner)?;
    {
        let view = ProcessSpecView { spec: &inner.spec };
        if let Err(reason) = (inner.final_gate)(&view) {
            return reject(STAGE_FINAL_GATE, reason);
        }
    }
    let spec = inner.spec;
    Ok(PreparedSpawn {
        begin: process_io::begin_once(spec, process_io::CancelSignal::default()),
    })
}

pub enum AdmittedBeginError {
    Preflight(PreflightRejection),
    Admission(crate::dispatch::ToolAdmissionFailure),
}

impl AdmittedBeginError {
    pub fn reason(&self) -> String {
        match self {
            Self::Preflight(rejection) => rejection.reason().to_owned(),
            Self::Admission(crate::dispatch::ToolAdmissionFailure::Insufficient { .. }) => {
                "lease_insufficient".to_owned()
            }
            Self::Admission(crate::dispatch::ToolAdmissionFailure::Clock(error)) => {
                format!("tool_admission_{error:?}")
            }
        }
    }
}

/// Consume the linear non-Send admission after filesystem recheck/final gate
/// and synchronously at the actual pre-spawn boundary. The final check uses
/// clock.rs arithmetic; no lease arithmetic exists in this file.
pub fn begin_spawn_admitted(
    prepared: PreparedExecution,
    admission: crate::dispatch::ToolSpawnAdmission,
    observation: &crate::clock::LeaseObservation,
    effect_id: &str,
    token: &crate::types::ClaimToken,
    epoch: &crate::clock::OwnerEpoch,
    timeout_ms: i64,
) -> std::result::Result<PreparedSpawn, AdmittedBeginError> {
    let inner = prepared.inner;
    recheck_execution(&inner).map_err(AdmittedBeginError::Preflight)?;
    {
        let view = ProcessSpecView { spec: &inner.spec };
        if let Err(reason) = (inner.final_gate)(&view) {
            return Err(AdmittedBeginError::Preflight(PreflightRejection::new(
                STAGE_FINAL_GATE,
                reason,
            )));
        }
    }
    let _facts = admission
        .verify_now(
            observation,
            effect_id,
            token,
            epoch,
            timeout_ms,
            std::time::Instant::now(),
        )
        .map_err(AdmittedBeginError::Admission)?;
    let spec = inner.spec;
    Ok(PreparedSpawn {
        begin: process_io::begin_once(spec, process_io::CancelSignal::default()),
    })
}

/// Consume the linear permit exactly once.  Any pre-spawn refusal is the
/// caller's KnownNotSent input; no process mechanism is invoked on that path.
/// This remains the original behavior-preserving composition of the OG-8 split.
pub async fn spawn_prepared(prepared: PreparedExecution) -> Result<ProcessCompletion> {
    Ok(begin_spawn_inner(prepared)?.join().await)
}
