//! Pre-guest trust chain for `v29-wasm-exec-envelope-v1`.
//!
//! Steps 1–10 follow the executor plan. This module never instantiates a
//! guest and never appends a step receipt. A success return is the prepared
//! cwasm, input, and clamped budget. Denial bytes always report entered 0.

use std::ffi::CString;
use std::path::{Component, Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};

use pgrx::guc::GucSetting;
use pgrx::prelude::*;
use pgrx::spi::SpiClient;
use serde_json::Value as Json;
use sha2::{Digest, Sha256};

use crate::budget::{
    Budget, BYTE_CEILING, COMPONENT_LIMIT, DEPTH_CEILING, FUEL_CEILING, MEMORY_CEILING, TABLE_CEILING,
};
use crate::cbor::{self, Value};
use crate::resolver;

pub static CAS_ROOT: GucSetting<Option<CString>> = GucSetting::<Option<CString>>::new(None);

static GUEST_ENTRIES: AtomicU64 = AtomicU64::new(0);

const RESOLVER_DIGEST: &str = "b9cb58e09fae4a82d3fc7dbcb1e496cd1916da7c484b42bfdda17c28545fa507";
const PARSER: &str = "wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0";
const ENGINE_VERSION: &str = "52.0.1";
const ABI: &str = "pgagent:fiber-core@1.0.0#fiber";
const SURFACE_DOMAIN: &str = "v29-wasm-admission-profile-v1/surface";
const WIT_DOMAIN: &str = "v29-wasm-admission-profile-v1/expected-wit";
const CWASM_LIMIT: usize = 1024 * 1024;

const EXPECTED_WIT_BYTES: &[u8] = include_bytes!("../contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit");
const EXPECTED_MANIFEST: &str = include_str!("../expected_contract_manifest.json");
const RUNTIME_MANIFEST: &str = include_str!("../runtime_manifest.json");

const HOST_EXPECTED_WIT_BYTES: &[u8] =
    include_bytes!("../contracts/pgagent-fiber-host-1.1.0-fiber/expected.wit");
const HOST_EXPECTED_MANIFEST: &str = include_str!("../host_expected_contract_manifest.json");
const HOST_RUNTIME_MANIFEST: &str = include_str!("../host_runtime_manifest.json");
const HOST_ABI: &str = "pgagent:fiber-host@1.1.0#fiber";
const HOST_RESOLVER_DIGEST: &str = "223f43658652b372a9e584701659704eb6bbd2aaa3da29ae6a5c33154c05aecb";
const HOST_SURFACE_DOMAIN: &str = "v29-wasm-host-admission-profile-v1/surface";
const HOST_WIT_DOMAIN: &str = "v29-wasm-host-admission-profile-v1/expected-wit";
const HOST_SCHEMA: &str = "v29-g7-host-runtime-manifest-v1";

/// Which approved world an admission is verified against. The core profile is
/// frozen; the host profile is a different package, resolver identity, surface
/// domain and expected-wit file. Neither profile can be reached from the other
/// entry point.
struct Profile {
    abi: &'static str,
    resolver_digest: &'static str,
    expected_manifest: &'static str,
    wit_bytes: &'static [u8],
    surface_domain: &'static str,
    wit_domain: &'static str,
    /// Present only for the host world: its own runtime identity manifest.
    identity_manifest: Option<&'static str>,
    identity_schema: &'static str,
}

const CORE: Profile = Profile {
    abi: ABI,
    resolver_digest: RESOLVER_DIGEST,
    expected_manifest: EXPECTED_MANIFEST,
    wit_bytes: EXPECTED_WIT_BYTES,
    surface_domain: SURFACE_DOMAIN,
    wit_domain: WIT_DOMAIN,
    identity_manifest: None,
    identity_schema: "v29-g5-runtime-manifest-v1",
};

const HOST: Profile = Profile {
    abi: HOST_ABI,
    resolver_digest: HOST_RESOLVER_DIGEST,
    expected_manifest: HOST_EXPECTED_MANIFEST,
    wit_bytes: HOST_EXPECTED_WIT_BYTES,
    surface_domain: HOST_SURFACE_DOMAIN,
    wit_domain: HOST_WIT_DOMAIN,
    identity_manifest: Some(HOST_RUNTIME_MANIFEST),
    identity_schema: HOST_SCHEMA,
};

/// Authoritative execution identity for one host root and its nested tree.
#[derive(Clone)]
pub struct ExecutionIdentity {
    pub principal_id: String,
    pub backend_pid: u64,
    pub run_id: String,
    pub effect_id: String,
    pub attempt_id: String,
    pub attempt: u64,
    pub fence: u64,
    pub fiber_id: String,
    pub episode_id: String,
    pub epoch: u64,
    pub pin_id: String,
    pub approval_id: String,
    pub attestation_id: String,
    pub contract_digest: String,
    pub descriptor_digest: String,
}

impl ExecutionIdentity {
    pub fn principal_scope(&self) -> String {
        format!("principal:{}", self.principal_id)
    }
}

/// A host root request parsed by `host_import` from the closed JSON envelope.
pub struct HostRequest {
    pub admission_id: String,
    pub logical_artifact_id: String,
    pub build_id: String,
    pub input: Vec<u8>,
    pub budget: Budget,
    pub identity: ExecutionIdentity,
}

const REQUIRED_KEYS: &[&str] = &[
    "admission_id",
    "budget",
    "build_id",
    "input",
    "logical_artifact_id",
    "v",
];
const OPTIONAL_KEYS: &[&str] = &["effect_id", "external_execution_id", "run_id"];
const BUDGET_KEYS: &[&str] = &[
    "depth",
    "fuel",
    "input_bytes",
    "memory_bytes",
    "output_bytes",
    "table_elements",
];

struct ChainError {
    code: String,
}

impl ChainError {
    fn new(code: &str) -> Self {
        let code = if safe_code(code) { code } else { "catalog_unreadable" };
        Self { code: code.to_string() }
    }
}

struct Envelope {
    admission_id: String,
    logical_artifact_id: String,
    build_id: String,
    input: Vec<u8>,
    budget: Budget,
    effect_id: Option<String>,
    run_id: Option<String>,
    external_execution_id: Option<String>,
}

#[derive(Clone)]
pub struct Prepared {
    pub cwasm: Vec<u8>,
    pub cwasm_digest: String,
    pub input: Vec<u8>,
    pub budget: Budget,
    pub build_id: String,
    pub attestation_id: String,
    pub approval_id: String,
    pub abi_coordinate: String,
}

struct ArtifactRow {
    admission_id: String,
    cas_digest: String,
    policy_digest: String,
    policy_version: String,
}

struct AdmissionRow {
    resolver_digest: String,
    parser_coordinate: String,
    surface_digest: String,
    context_digest: String,
    contract_id: String,
    wit_digest: String,
    abi: String,
    section_digests: String,
    artifact_digest: String,
}

struct BuildRow {
    logical_artifact_id: String,
    engine_fingerprint: String,
    compiler_options_digest: String,
    cwasm_digest: String,
    approval_id: String,
    builder_identity: String,
    attestation_id: String,
}

struct BindingRow {
    approval_id: String,
    builder: String,
    policy_digest: String,
    policy_version: String,
    logical_artifact_id: String,
    admission_id: String,
}

struct ExpectedContract {
    surface_digest: String,
    wit_digest: String,
    contract_id: String,
}

struct RuntimePins {
    engine_fingerprint: String,
    compiler_options_digest: String,
}

pub fn guest_entries() -> u64 {
    GUEST_ENTRIES.load(Ordering::SeqCst)
}

pub fn prepare(payload: &[u8]) -> Result<Prepared, Vec<u8>> {
    match run(payload) {
        Ok(prepared) => Ok(prepared),
        Err(err) => Err(denial(&err.code)),
    }
}

/// Host root admission. Takes the already parsed closed envelope instead of
/// CBOR bytes because the step-26 SQL gate passes JSON, and verifies the same
/// chain against the host world: different ABI, resolver identity, expected WIT
/// bytes, surface domain and identity manifest. The core profile is not
/// reachable from here and this profile is not reachable from `prepare`.
pub fn prepare_host(request: &HostRequest) -> Result<Prepared, Vec<u8>> {
    let envelope = Envelope {
        admission_id: request.admission_id.clone(),
        logical_artifact_id: request.logical_artifact_id.clone(),
        build_id: request.build_id.clone(),
        input: request.input.clone(),
        budget: request.budget,
        effect_id: Some(request.identity.effect_id.clone()),
        run_id: Some(request.identity.run_id.clone()),
        external_execution_id: None,
    };
    match run_envelope(&envelope, &HOST) {
        Ok(prepared) => Ok(prepared),
        Err(err) => Err(denial(&err.code)),
    }
}

/// Which approved world a resolved callback target belongs to. A host child
/// keeps its `invoke`/`query` imports and is linked with the host linker; a core
/// child stays a zero-import body.
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum TargetKind {
    Core,
    Host,
}

/// One callback target resolved before the root guest ran, with the identity a
/// capability handle is bound to. Nothing here comes from guest input.
#[derive(Clone)]
pub struct ChildTarget {
    pub prepared: Prepared,
    pub kind: TargetKind,
    pub logical_artifact_id: String,
    pub admission_id: String,
    pub abi_coordinate: String,
    /// The artifact row's `world`; the canonical resource key a registration
    /// must name. A registration whose `resource` differs cannot be granted.
    pub world: String,
}

/// Resolve one registered callback target to an admitted child body.
///
/// Called before the host guest runs, so no guest frame is live. A missing
/// binding means the registration names something that is not a library
/// internal wasm body, which the caller reports as an external target.
///
/// The target's own `abi_coordinate` selects the profile: a core artifact is
/// verified against the frozen core world, a host artifact against the host
/// world. A host child therefore resolves here instead of being refused for
/// carrying `invoke`/`query` imports.
fn target_budget(logical_artifact_id: &str) -> Budget {
    let doc: Json = serde_json::from_str(HOST_RUNTIME_MANIFEST).unwrap_or(Json::Null);
    let target = doc.get("target_budgets").and_then(|budgets| budgets.get(logical_artifact_id));
    let value = |key: &str, default: u64| {
        target
            .and_then(|target| target.get(key))
            .and_then(Json::as_u64)
            .unwrap_or(default)
    };
    Budget {
        fuel: value("fuel", FUEL_CEILING).min(FUEL_CEILING),
        memory_bytes: value("memory_bytes", MEMORY_CEILING).min(MEMORY_CEILING),
        table_elements: value("table_elements", TABLE_CEILING).min(TABLE_CEILING),
        input_bytes: value("input_bytes", BYTE_CEILING).min(BYTE_CEILING),
        output_bytes: value("output_bytes", BYTE_CEILING).min(BYTE_CEILING),
        depth: DEPTH_CEILING,
    }
}

pub fn prepare_child(approval_id: &str, _policy_id: &str) -> Result<ChildTarget, String> {
    if !is_uuid(approval_id) {
        return Err("external_target".to_string());
    }
    let binding_sql = format!(
        "SELECT logical_artifact_id::text, admission_id::text FROM v29_cordis.wasm_build_bindings WHERE approval_id = '{approval_id}'::uuid"
    );
    let binding = match sql_rows(&binding_sql, 2) {
        Ok(rows) => rows,
        Err(_) => return Err("external_target".to_string()),
    };
    let Some(row) = binding.first() else {
        return Err("external_target".to_string());
    };
    let logical_artifact_id = row[0].clone();
    let admission_id = row[1].clone();
    let identity_sql = format!(
        "SELECT abi_coordinate, world FROM pgagent_wasm.artifact WHERE logical_artifact_id = '{logical_artifact_id}'::uuid"
    );
    let identity = sql_rows(&identity_sql, 2).map_err(|_| "external_target".to_string())?;
    let Some(identity) = identity.first() else {
        return Err("external_target".to_string());
    };
    let abi_coordinate = identity[0].clone();
    let world = identity[1].clone();
    let (profile, kind) = match abi_coordinate.as_str() {
        HOST_ABI => (&HOST, TargetKind::Host),
        ABI => (&CORE, TargetKind::Core),
        _ => return Err("external_target".to_string()),
    };
    let build_sql = format!(
        "SELECT build_id::text FROM pgagent_wasm.artifact_build_attestation WHERE approval_id = '{approval_id}'::uuid ORDER BY build_id"
    );
    let builds = sql_rows(&build_sql, 1).map_err(|_| "external_target".to_string())?;
    if builds.len() != 1 {
        return Err("external_target".to_string());
    }
    let Some(build) = builds.first() else {
        return Err("external_target".to_string());
    };
    let envelope = Envelope {
        admission_id: admission_id.clone(),
        logical_artifact_id: logical_artifact_id.clone(),
        build_id: build[0].clone(),
        input: Vec::new(),
        budget: target_budget(&logical_artifact_id),
        effect_id: None,
        run_id: None,
        external_execution_id: None,
    };
    let prepared = run_envelope(&envelope, profile).map_err(|err| err.code)?;
    Ok(ChildTarget {
        prepared,
        kind,
        logical_artifact_id,
        admission_id,
        abi_coordinate,
        world,
    })
}

fn run(payload: &[u8]) -> Result<Prepared, ChainError> {
    let envelope = decode_envelope(payload)?;
    check_associations(&envelope)?;
    run_envelope(&envelope, &CORE)
}

fn run_envelope(envelope: &Envelope, profile: &Profile) -> Result<Prepared, ChainError> {
    let root = cas_root()?;
    let artifact = load_artifact(&envelope.logical_artifact_id)?;
    let component_len = cas_len(&root, &artifact.cas_digest, "cas_miss")?;
    if component_len > COMPONENT_LIMIT as u64 {
        return Err(ChainError::new("component_too_large"));
    }
    let component = read_cas(
        &root,
        &artifact.cas_digest,
        COMPONENT_LIMIT,
        "cas_miss",
        "cas_digest_mismatch",
    )?;
    let admission = load_admission(&envelope.admission_id)?;
    if artifact.admission_id != envelope.admission_id {
        return Err(ChainError::new("catalog_conflict"));
    }
    if admission.resolver_digest != profile.resolver_digest {
        return Err(ChainError::new("resolver_digest_mismatch"));
    }
    if admission.parser_coordinate != PARSER {
        return Err(ChainError::new("catalog_conflict"));
    }
    let expected = expected_contract(profile)?;
    if admission.contract_id != expected.contract_id
        || admission.wit_digest != expected.wit_digest
        || admission.abi != profile.abi
    {
        return Err(ChainError::new("expected_wit_digest_mismatch"));
    }
    if profile.identity_manifest.is_some() {
        host_identity_pins(profile, &admission)?;
    }
    let surface = if profile.abi == HOST_ABI {
        resolver::canonical_payload_host(&component).map_err(|err| ChainError::new(&err.code))?
    } else {
        resolver::canonical_payload(&component).map_err(|err| ChainError::new(&err.code))?
    };
    let surface_digest = framed(profile.surface_domain, &surface);
    if surface_digest != expected.surface_digest || surface_digest != admission.surface_digest {
        return Err(ChainError::new("expected_contract_mismatch"));
    }
    let artifact_digest = sha256_hex(&component);
    verify_admission(&envelope.admission_id, &component, &surface_digest)?;
    let build = load_build(&envelope.build_id)?;
    if build.logical_artifact_id != envelope.logical_artifact_id {
        return Err(ChainError::new("catalog_conflict"));
    }
    let binding = load_binding(&envelope.admission_id, &envelope.logical_artifact_id)?;
    let Some(binding) = binding else {
        return Err(ChainError::new("binding_absent"));
    };
    if binding.builder != build.builder_identity {
        return Err(ChainError::new("builder_mismatch"));
    }
    if binding.policy_digest != artifact.policy_digest || binding.policy_version != artifact.policy_version {
        return Err(ChainError::new("policy_mismatch"));
    }
    if binding.logical_artifact_id != envelope.logical_artifact_id
        || binding.admission_id != envelope.admission_id
    {
        return Err(ChainError::new("catalog_conflict"));
    }
    let runtime = runtime_pins()?;
    if build.engine_fingerprint != runtime.engine_fingerprint {
        return Err(ChainError::new("engine_fingerprint_mismatch"));
    }
    if build.compiler_options_digest != runtime.compiler_options_digest {
        return Err(ChainError::new("compiler_options_mismatch"));
    }
    let cwasm = read_cas(
        &root,
        &build.cwasm_digest,
        CWASM_LIMIT,
        "cwasm_digest_mismatch",
        "cwasm_digest_mismatch",
    )?;
    lock_and_require(envelope, &artifact, &admission, &build, &binding, &artifact_digest, &surface_digest)?;
    Ok(Prepared {
        cwasm,
        cwasm_digest: build.cwasm_digest,
        input: envelope.input.clone(),
        budget: envelope.budget,
        build_id: envelope.build_id.clone(),
        attestation_id: build.attestation_id,
        approval_id: build.approval_id,
        abi_coordinate: admission.abi,
    })
}

/// Verify the host world's own identity manifest. The engine pins stay the
/// frozen core ones: the backend runs a single Wasmtime engine, so a host
/// artifact that claims a different engine cannot be executed here either.
fn host_identity_pins(profile: &Profile, admission: &AdmissionRow) -> Result<(), ChainError> {
    let Some(text) = profile.identity_manifest else {
        return Ok(());
    };
    let doc: Json = serde_json::from_str(text).map_err(|_| ChainError::new("manifest_digest_mismatch"))?;
    if json_str(&doc, "schema")? != profile.identity_schema
        || json_str(&doc, "abi")? != profile.abi
        || json_str(&doc, "transaction_isolation")? != "repeatable read"
        || json_str(&doc, "declaration_profile")? != "v29-wasm-host-admission-profile-v1"
    {
        return Err(ChainError::new("manifest_digest_mismatch"));
    }
    let origin = doc.get("origin").ok_or_else(|| ChainError::new("manifest_digest_mismatch"))?;
    let resolver = doc
        .get("resolver_identity")
        .ok_or_else(|| ChainError::new("manifest_digest_mismatch"))?;
    if json_str(resolver, "binary_sha256")? != profile.resolver_digest
        || json_str(resolver, "profile_id")? != "v29-wasm-host-admission-profile-v1"
    {
        return Err(ChainError::new("resolver_digest_mismatch"));
    }
    let expected = expected_contract(profile)?;
    if json_str(origin, "expected_surface_digest")? != expected.surface_digest
        || json_str(origin, "expected_wit_source_digest")? != expected.wit_digest
    {
        return Err(ChainError::new("expected_contract_mismatch"));
    }
    if admission.contract_id != profile.abi {
        return Err(ChainError::new("expected_wit_digest_mismatch"));
    }
    Ok(())
}

fn decode_envelope(payload: &[u8]) -> Result<Envelope, ChainError> {
    let value = cbor::decode(payload).map_err(|_| ChainError::new("malformed_envelope"))?;
    let Value::Map(pairs) = value else {
        return Err(ChainError::new("malformed_envelope"));
    };
    let keys = map_keys(&pairs)?;
    if !closed_keys(&keys, REQUIRED_KEYS, OPTIONAL_KEYS) {
        return Err(ChainError::new("malformed_envelope"));
    }
    let v = uint_field(&pairs, "v")?;
    if v != 1 {
        return Err(ChainError::new("malformed_envelope"));
    }
    let admission_id = text_id(&pairs, "admission_id")?;
    let logical_artifact_id = text_id(&pairs, "logical_artifact_id")?;
    let build_id = text_id(&pairs, "build_id")?;
    let input = match map_get(&pairs, "input") {
        Some(Value::Bytes(bytes)) => bytes.clone(),
        _ => return Err(ChainError::new("malformed_envelope")),
    };
    let Value::Map(budget) = map_get(&pairs, "budget").ok_or_else(|| ChainError::new("malformed_envelope"))? else {
        return Err(ChainError::new("malformed_envelope"));
    };
    let budget_keys = map_keys(budget)?;
    if budget_keys != BUDGET_KEYS {
        return Err(ChainError::new("malformed_envelope"));
    }
    let depth = uint_field(budget, "depth")?;
    if depth > DEPTH_CEILING {
        return Err(ChainError::new("depth_exceeded"));
    }
    let fuel = uint_field(budget, "fuel")?.min(FUEL_CEILING);
    let memory = uint_field(budget, "memory_bytes")?.min(MEMORY_CEILING);
    let tables = uint_field(budget, "table_elements")?.min(TABLE_CEILING);
    let input_budget = uint_field(budget, "input_bytes")?.min(BYTE_CEILING);
    let output_budget = uint_field(budget, "output_bytes")?.min(BYTE_CEILING);
    if input.len() as u64 > input_budget || input.len() as u64 > BYTE_CEILING {
        return Err(ChainError::new("input_too_large"));
    }
    let clamped = Budget {
        fuel,
        memory_bytes: memory,
        table_elements: tables,
        input_bytes: input_budget,
        output_bytes: output_budget,
        depth,
    };
    let effect_id = optional_uuid(&pairs, "effect_id")?;
    let run_id = optional_uuid(&pairs, "run_id")?;
    let external_execution_id = optional_external(&pairs)?;
    Ok(Envelope {
        admission_id,
        logical_artifact_id,
        build_id,
        input,
        budget: clamped,
        effect_id,
        run_id,
        external_execution_id,
    })
}

fn check_associations(envelope: &Envelope) -> Result<(), ChainError> {
    if let Some(effect_id) = &envelope.effect_id {
        let sql = format!(
            "SELECT '1' WHERE EXISTS (SELECT 1 FROM v29_cordis.effects WHERE effect_id = '{effect_id}'::uuid AND request_actor = session_user::text)"
        );
        if !exists(&sql)? {
            return Err(ChainError::new("association_unverified"));
        }
    }
    if let Some(run_id) = &envelope.run_id {
        let sql = format!(
            "SELECT '1' WHERE EXISTS (SELECT 1 FROM v29_cordis.runs AS run WHERE run.run_id = '{run_id}'::uuid AND EXISTS (SELECT 1 FROM v29_cordis.effects AS effect WHERE effect.run_id = run.run_id AND effect.request_actor = session_user::text))"
        );
        if !exists(&sql)? {
            return Err(ChainError::new("association_unverified"));
        }
    }
    if let Some(external) = &envelope.external_execution_id {
        let sql = format!(
            "SELECT '1' WHERE EXISTS (SELECT 1 FROM v29_exec.execution_records WHERE execution_id = '{external}' AND original_owner = session_user::text)"
        );
        if !exists(&sql)? {
            return Err(ChainError::new("association_unverified"));
        }
    }
    Ok(())
}

fn cas_root() -> Result<PathBuf, ChainError> {
    let Some(value) = CAS_ROOT.get() else {
        return Err(ChainError::new("cas_root_unset"));
    };
    let text = value.to_str().map_err(|_| ChainError::new("cas_escape"))?;
    if text.is_empty() {
        return Err(ChainError::new("cas_root_unset"));
    }
    let path = Path::new(text);
    if !path.is_absolute() || path.components().any(|component| matches!(component, Component::ParentDir)) {
        return Err(ChainError::new("cas_escape"));
    }
    Ok(path.to_path_buf())
}

fn cas_canon(root: &Path, digest: &str, missing: &str) -> Result<PathBuf, ChainError> {
    if !is_hex64(digest) {
        return Err(ChainError::new("cas_escape"));
    }
    let path = root.join(&digest[..2]).join(digest);
    let root_canon = std::fs::canonicalize(root).map_err(|_| ChainError::new("cas_escape"))?;
    let canon = match std::fs::canonicalize(&path) {
        Ok(path) => path,
        Err(err) if err.kind() == std::io::ErrorKind::NotFound => return Err(ChainError::new(missing)),
        Err(_) => return Err(ChainError::new("cas_escape")),
    };
    if !canon.starts_with(&root_canon) {
        return Err(ChainError::new("cas_escape"));
    }
    Ok(canon)
}

fn cas_len(root: &Path, digest: &str, missing: &str) -> Result<u64, ChainError> {
    let canon = cas_canon(root, digest, missing)?;
    let meta = std::fs::metadata(&canon).map_err(|_| ChainError::new(missing))?;
    if !meta.is_file() {
        return Err(ChainError::new(missing));
    }
    Ok(meta.len())
}

fn read_cas(
    root: &Path,
    digest: &str,
    limit: usize,
    missing: &str,
    mismatch: &str,
) -> Result<Vec<u8>, ChainError> {
    let canon = cas_canon(root, digest, missing)?;
    let meta = std::fs::metadata(&canon).map_err(|_| ChainError::new(missing))?;
    if !meta.is_file() {
        return Err(ChainError::new(missing));
    }
    if meta.len() > limit as u64 {
        return Err(ChainError::new("component_too_large"));
    }
    let bytes = std::fs::read(&canon).map_err(|_| ChainError::new(missing))?;
    if bytes.len() > limit || sha256_hex(&bytes) != digest {
        return Err(ChainError::new(mismatch));
    }
    Ok(bytes)
}

fn expected_contract(profile: &Profile) -> Result<ExpectedContract, ChainError> {
    let doc: Json = serde_json::from_str(profile.expected_manifest).map_err(|_| ChainError::new("expected_wit_digest_mismatch"))?;
    let parser = json_str(&doc, "parser_coordinate")?;
    if parser != PARSER {
        return Err(ChainError::new("expected_wit_digest_mismatch"));
    }
    let contracts = doc
        .get("contracts")
        .and_then(Json::as_array)
        .ok_or_else(|| ChainError::new("expected_wit_digest_mismatch"))?;
    let contract = contracts.first().ok_or_else(|| ChainError::new("expected_wit_digest_mismatch"))?;
    let file_hash = contract
        .get("files")
        .and_then(|files| files.get("expected.wit"))
        .and_then(Json::as_str)
        .ok_or_else(|| ChainError::new("expected_wit_digest_mismatch"))?;
    if sha256_hex(profile.wit_bytes) != file_hash {
        return Err(ChainError::new("expected_wit_digest_mismatch"));
    }
    let wit_digest = framed(profile.wit_domain, profile.wit_bytes);
    if json_str(contract, "expected_wit_source_digest")? != wit_digest {
        return Err(ChainError::new("expected_wit_digest_mismatch"));
    }
    if json_str(contract, "contract_id")? != profile.abi {
        return Err(ChainError::new("expected_wit_digest_mismatch"));
    }
    Ok(ExpectedContract {
        surface_digest: json_str(contract, "expected_surface_digest")?,
        wit_digest,
        contract_id: json_str(contract, "contract_id")?,
    })
}

fn runtime_pins() -> Result<RuntimePins, ChainError> {
    let doc: Json = serde_json::from_str(RUNTIME_MANIFEST).map_err(|_| ChainError::new("manifest_digest_mismatch"))?;
    if json_str(&doc, "schema")? != "v29-g5-runtime-manifest-v1"
        || json_str(&doc, "resolver_digest")? != RESOLVER_DIGEST
        || json_str(&doc, "parser_coordinate")? != PARSER
        || json_str(&doc, "abi")? != ABI
    {
        return Err(ChainError::new("manifest_digest_mismatch"));
    }
    let ceilings = doc.get("ceilings").ok_or_else(|| ChainError::new("manifest_digest_mismatch"))?;
    if json_u64(ceilings, "fuel")? != FUEL_CEILING
        || json_u64(ceilings, "memory_bytes")? != MEMORY_CEILING
        || json_u64(ceilings, "table_elements")? != TABLE_CEILING
        || json_u64(ceilings, "input_bytes")? != BYTE_CEILING
        || json_u64(ceilings, "output_bytes")? != BYTE_CEILING
        || json_u64(ceilings, "serialization_bytes")? != BYTE_CEILING
        || json_u64(ceilings, "depth")? != DEPTH_CEILING
        || json_u64(ceilings, "component_bytes")? != COMPONENT_LIMIT as u64
    {
        return Err(ChainError::new("manifest_digest_mismatch"));
    }
    let engine = doc.get("engine").ok_or_else(|| ChainError::new("manifest_digest_mismatch"))?;
    if json_str(engine, "name")? != "wasmtime"
        || json_str(engine, "version")? != ENGINE_VERSION
        || json_str(engine, "epoch_interruption")? != "on"
        || json_str(engine, "fuel")? != "on"
        || json_str(engine, "wasi")? != "off"
        || json_str(engine, "epoch")? != "1s"
        || json_str(engine, "epoch_basis")? != "coarse"
    {
        return Err(ChainError::new("manifest_digest_mismatch"));
    }
    let compiler = doc.get("compiler").ok_or_else(|| ChainError::new("manifest_digest_mismatch"))?;
    if json_str(compiler, "name")? != "cranelift" {
        return Err(ChainError::new("manifest_digest_mismatch"));
    }
    let engine_body = serde_json::json!({
        "abi": doc.get("abi").cloned().unwrap_or(Json::Null),
        "ceilings": ceilings.clone(),
        "engine": engine.clone(),
    });
    let compiler_body = serde_json::json!({ "compiler": compiler.clone() });
    let mut manifest_body = doc.as_object().cloned().ok_or_else(|| ChainError::new("manifest_digest_mismatch"))?;
    manifest_body.remove("engine_fingerprint");
    manifest_body.remove("compiler_options_digest");
    manifest_body.remove("manifest_digest");
    let engine_fingerprint = domain_line("v29-g5-engine-fingerprint-v1", &canonical(&engine_body)?)?;
    let compiler_options_digest = domain_line("v29-g5-compiler-options-v1", &canonical(&compiler_body)?)?;
    let manifest_digest = domain_line("v29-g5-runtime-manifest-v1", &canonical(&Json::Object(manifest_body))?)?;
    if engine_fingerprint != json_str(&doc, "engine_fingerprint")?
        || compiler_options_digest != json_str(&doc, "compiler_options_digest")?
        || manifest_digest != json_str(&doc, "manifest_digest")?
    {
        return Err(ChainError::new("manifest_digest_mismatch"));
    }
    Ok(RuntimePins {
        engine_fingerprint,
        compiler_options_digest,
    })
}

fn verify_admission(admission_id: &str, component: &[u8], surface_digest: &str) -> Result<(), ChainError> {
    let body = object(&[
        ("admission_id", json_string(admission_id)),
        ("artifact_b64", json_string(&base64_encode(component))),
        ("surface_digest", json_string(surface_digest)),
        ("v", "1".to_string()),
    ]);
    let response = sql_bytea(&format!(
        "SELECT pgagent_wasm.artifact_admission_verify(decode('{}', 'hex'))",
        hex_encode(body.as_bytes())
    ))?;
    let doc = parse_object(&response)?;
    if json_str(&doc, "verdict").unwrap_or_default() != "verified" {
        return Err(sql_reason(&doc, "admission_unverified"));
    }
    if json_str(&doc, "admission_id").unwrap_or_default() != admission_id {
        return Err(ChainError::new("admission_unverified"));
    }
    Ok(())
}

fn lock_and_require(
    envelope: &Envelope,
    artifact: &ArtifactRow,
    admission: &AdmissionRow,
    build: &BuildRow,
    binding: &BindingRow,
    artifact_digest: &str,
    surface_digest: &str,
) -> Result<(), ChainError> {
    let _ = artifact;
    let require_body = object(&[
        ("abi_coordinate", json_string(&admission.abi)),
        ("admission_context_digest", json_string(&admission.context_digest)),
        ("admission_id", json_string(&envelope.admission_id)),
        ("artifact_digest", json_string(artifact_digest)),
        ("expected_contract_id", json_string(&admission.contract_id)),
        ("expected_wit_source_digest", json_string(&admission.wit_digest)),
        ("section_digests", admission.section_digests.clone()),
        ("surface_digest", json_string(surface_digest)),
        ("v", "1".to_string()),
    ]);
    // PostgreSQL treats FOR SHARE as UPDATE. The extension owner has SELECT
    // only, so the table owner takes both share locks and returns the rows.
    let lock_sql = format!(
        "SELECT v29_cordis.wasm_execution_share_lock('{}'::uuid, '{}'::uuid)",
        envelope.admission_id, binding.approval_id
    );
    let require_sql = format!(
        "SELECT v29_cordis.wasm_artifact_approval_require(decode('{}', 'hex'))",
        hex_encode(require_body.as_bytes())
    );
    Spi::connect_mut(|client| {
        let locked_bytes = one_bytea(client, &lock_sql)?;
        let locked_doc = parse_object(&locked_bytes)?;
        let locked_rows = locked_doc
            .get("rows")
            .and_then(Json::as_u64)
            .ok_or_else(|| ChainError::new("catalog_unreadable"))?;
        let locked = match locked_rows {
            0 => None,
            1 => Some(json_str(&locked_doc, "active_approval_id")?),
            _ => return Err(ChainError::new("catalog_conflict")),
        };
        if locked.is_some() {
            let binding_rows = locked_doc
                .get("binding_rows")
                .and_then(Json::as_u64)
                .ok_or_else(|| ChainError::new("catalog_unreadable"))?;
            if binding_rows == 0 {
                return Err(ChainError::new("binding_absent"));
            }
            if binding_rows != 1 {
                return Err(ChainError::new("catalog_conflict"));
            }
            let locked_binding = BindingRow {
                approval_id: json_str(&locked_doc, "approval_id")?,
                builder: json_str(&locked_doc, "approved_builder_identity")?,
                policy_digest: json_str(&locked_doc, "build_policy_digest")?,
                policy_version: json_str(&locked_doc, "build_policy_version")?,
                logical_artifact_id: json_str(&locked_doc, "logical_artifact_id")?,
                admission_id: json_str(&locked_doc, "admission_id")?,
            };
            if locked_binding.builder != build.builder_identity {
                return Err(ChainError::new("builder_mismatch"));
            }
            if locked_binding.policy_digest != binding.policy_digest
                || locked_binding.policy_version != binding.policy_version
                || locked_binding.logical_artifact_id != envelope.logical_artifact_id
                || locked_binding.admission_id != envelope.admission_id
                || locked.as_deref() != Some(locked_binding.approval_id.as_str())
            {
                return Err(ChainError::new("catalog_conflict"));
            }
        }
        let response = one_bytea(client, &require_sql)?;
        let doc = parse_object(&response)?;
        if json_str(&doc, "verdict").unwrap_or_default() != "approved" {
            return Err(sql_reason(&doc, "approval_absent"));
        }
        let returned = json_str(&doc, "approval_id").map_err(|_| ChainError::new("catalog_unreadable"))?;
        if locked.as_deref() != Some(returned.as_str()) {
            return Err(ChainError::new("catalog_conflict"));
        }
        if returned != build.approval_id {
            return Err(ChainError::new("approval_id_mismatch"));
        }
        Ok(())
    })
}

fn load_artifact(logical_artifact_id: &str) -> Result<ArtifactRow, ChainError> {
    let sql = format!(
        "SELECT admission_id::text, cas_digest, build_policy_digest, build_policy_version FROM pgagent_wasm.artifact WHERE logical_artifact_id = '{logical_artifact_id}'::uuid"
    );
    let rows = sql_rows(&sql, 4)?;
    let row = one_row(rows)?;
    Ok(ArtifactRow {
        admission_id: row[0].clone(),
        cas_digest: row[1].clone(),
        policy_digest: row[2].clone(),
        policy_version: row[3].clone(),
    })
}

fn load_admission(admission_id: &str) -> Result<AdmissionRow, ChainError> {
    let sql = format!(
        "SELECT resolver_digest, parser_coordinate, surface_digest, admission_context_digest, expected_contract_id, expected_wit_source_digest, abi_coordinate, pgagent_wasm.canonical_json(section_digests), artifact_digest FROM pgagent_wasm.artifact_admissions WHERE admission_id = '{admission_id}'::uuid"
    );
    let rows = sql_rows(&sql, 9)?;
    let row = match rows.len() {
        1 => &rows[0],
        0 => return Err(ChainError::new("admission_unverified")),
        _ => return Err(ChainError::new("catalog_conflict")),
    };
    let section_digests = row[7].clone();
    if !section_digests.starts_with('{') || !section_digests.ends_with('}') {
        return Err(ChainError::new("catalog_unreadable"));
    }
    Ok(AdmissionRow {
        resolver_digest: row[0].clone(),
        parser_coordinate: row[1].clone(),
        surface_digest: row[2].clone(),
        context_digest: row[3].clone(),
        contract_id: row[4].clone(),
        wit_digest: row[5].clone(),
        abi: row[6].clone(),
        section_digests,
        artifact_digest: row[8].clone(),
    })
}

fn load_build(build_id: &str) -> Result<BuildRow, ChainError> {
    let sql = format!(
        "SELECT build.logical_artifact_id::text, build.engine_fingerprint, build.compiler_options_digest, build.cwasm_digest, attestation.approval_id::text, attestation.builder_identity, attestation.attestation_id::text FROM pgagent_wasm.artifact_build AS build JOIN pgagent_wasm.artifact_build_attestation AS attestation ON attestation.build_id = build.build_id AND attestation.logical_artifact_id = build.logical_artifact_id AND attestation.cwasm_digest = build.cwasm_digest WHERE build.build_id = '{build_id}'::uuid"
    );
    let rows = sql_rows(&sql, 7)?;
    let row = one_row(rows)?;
    Ok(BuildRow {
        logical_artifact_id: row[0].clone(),
        engine_fingerprint: row[1].clone(),
        compiler_options_digest: row[2].clone(),
        cwasm_digest: row[3].clone(),
        approval_id: row[4].clone(),
        builder_identity: row[5].clone(),
        attestation_id: row[6].clone(),
    })
}

fn load_binding(admission_id: &str, logical_artifact_id: &str) -> Result<Option<BindingRow>, ChainError> {
    let sql = format!(
        "SELECT approval_id::text, approved_builder_identity, build_policy_digest, build_policy_version, logical_artifact_id::text, admission_id::text FROM v29_cordis.wasm_build_bindings WHERE admission_id = '{admission_id}'::uuid AND logical_artifact_id = '{logical_artifact_id}'::uuid"
    );
    let rows = sql_rows(&sql, 6)?;
    if rows.is_empty() {
        return Ok(None);
    }
    let row = one_row(rows)?;
    Ok(Some(BindingRow {
        approval_id: row[0].clone(),
        builder: row[1].clone(),
        policy_digest: row[2].clone(),
        policy_version: row[3].clone(),
        logical_artifact_id: row[4].clone(),
        admission_id: row[5].clone(),
    }))
}

fn exists(sql: &str) -> Result<bool, ChainError> {
    let rows = sql_rows(sql, 1).map_err(|_| ChainError::new("association_unverified"))?;
    Ok(rows.len() == 1)
}

fn one_row(rows: Vec<Vec<String>>) -> Result<Vec<String>, ChainError> {
    match rows.len() {
        1 => Ok(rows.into_iter().next().unwrap_or_default()),
        0 => Err(ChainError::new("catalog_conflict")),
        _ => Err(ChainError::new("catalog_conflict")),
    }
}

fn sql_rows(sql: &str, cols: usize) -> Result<Vec<Vec<String>>, ChainError> {
    Spi::connect_mut(|client| query_rows(client, sql, cols))
}

fn sql_bytea(sql: &str) -> Result<Vec<u8>, ChainError> {
    Spi::connect_mut(|client| one_bytea(client, sql))
}

fn query_rows(client: &mut SpiClient, sql: &str, cols: usize) -> Result<Vec<Vec<String>>, ChainError> {
    let table = client
        .update(sql, Some(2), &[])
        .map_err(|_| ChainError::new("catalog_unreadable"))?;
    let mut rows = Vec::new();
    for tuple in table {
        if rows.len() == 1 {
            return Err(ChainError::new("catalog_conflict"));
        }
        let mut row = Vec::with_capacity(cols);
        for ordinal in 1..=cols {
            let value = tuple
                .get::<String>(ordinal)
                .map_err(|_| ChainError::new("catalog_unreadable"))?
                .ok_or_else(|| ChainError::new("catalog_unreadable"))?;
            row.push(value);
        }
        rows.push(row);
    }
    Ok(rows)
}

fn one_bytea(client: &mut SpiClient, sql: &str) -> Result<Vec<u8>, ChainError> {
    let table = client
        .update(sql, Some(2), &[])
        .map_err(|_| ChainError::new("catalog_unreadable"))?;
    let mut found = None;
    for tuple in table {
        if found.is_some() {
            return Err(ChainError::new("catalog_conflict"));
        }
        found = Some(
            tuple
                .get::<Vec<u8>>(1)
                .map_err(|_| ChainError::new("catalog_unreadable"))?
                .ok_or_else(|| ChainError::new("catalog_unreadable"))?,
        );
    }
    found.ok_or_else(|| ChainError::new("catalog_unreadable"))
}

fn map_keys(pairs: &[(String, Value)]) -> Result<Vec<&str>, ChainError> {
    let mut keys: Vec<&str> = pairs.iter().map(|(key, _)| key.as_str()).collect();
    keys.sort_unstable();
    if keys.windows(2).any(|window| window[0] == window[1]) {
        return Err(ChainError::new("malformed_envelope"));
    }
    Ok(keys)
}

fn closed_keys(keys: &[&str], required: &[&str], optional: &[&str]) -> bool {
    keys.iter().all(|key| required.contains(key) || optional.contains(key))
        && required.iter().all(|key| keys.contains(key))
}

fn map_get<'a>(pairs: &'a [(String, Value)], key: &str) -> Option<&'a Value> {
    pairs.iter().find(|(candidate, _)| candidate == key).map(|(_, value)| value)
}

fn uint_field(pairs: &[(String, Value)], key: &str) -> Result<u64, ChainError> {
    match map_get(pairs, key) {
        Some(Value::Uint(value)) => Ok(*value),
        _ => Err(ChainError::new("malformed_envelope")),
    }
}

fn text_field(pairs: &[(String, Value)], key: &str) -> Result<String, ChainError> {
    match map_get(pairs, key) {
        Some(Value::Text(value)) if !value.contains('/') && !value.contains('\\') && !value.contains("..") => {
            Ok(value.clone())
        }
        _ => Err(ChainError::new("malformed_envelope")),
    }
}

fn text_id(pairs: &[(String, Value)], key: &str) -> Result<String, ChainError> {
    let value = text_field(pairs, key)?;
    if is_uuid(&value) { Ok(value) } else { Err(ChainError::new("malformed_envelope")) }
}

fn optional_uuid(pairs: &[(String, Value)], key: &str) -> Result<Option<String>, ChainError> {
    if map_get(pairs, key).is_none() {
        return Ok(None);
    }
    Ok(Some(text_id(pairs, key)?))
}

fn optional_external(pairs: &[(String, Value)]) -> Result<Option<String>, ChainError> {
    let Some(value) = map_get(pairs, "external_execution_id") else {
        return Ok(None);
    };
    let Value::Text(text) = value else {
        return Err(ChainError::new("malformed_envelope"));
    };
    let bytes = text.as_bytes();
    let token = !bytes.is_empty()
        && bytes.len() <= 256
        && !text.contains("..")
        && !text.contains('/')
        && !text.contains('\\')
        && bytes.iter().all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b'_' | b'.' | b':' | b'-'));
    if token { Ok(Some(text.clone())) } else { Err(ChainError::new("malformed_envelope")) }
}

fn sql_reason(doc: &Json, fallback: &str) -> ChainError {
    match doc.get("reason_code").and_then(Json::as_str) {
        Some(code) if safe_code(code) => ChainError::new(code),
        _ => ChainError::new(fallback),
    }
}

fn parse_object(bytes: &[u8]) -> Result<Json, ChainError> {
    let value: Json = serde_json::from_slice(bytes).map_err(|_| ChainError::new("catalog_unreadable"))?;
    if value.as_object().is_none() {
        return Err(ChainError::new("catalog_unreadable"));
    }
    Ok(value)
}

fn json_str(value: &Json, key: &str) -> Result<String, ChainError> {
    value
        .get(key)
        .and_then(Json::as_str)
        .map(str::to_string)
        .ok_or_else(|| ChainError::new("catalog_unreadable"))
}

fn json_u64(value: &Json, key: &str) -> Result<u64, ChainError> {
    value
        .get(key)
        .and_then(Json::as_u64)
        .ok_or_else(|| ChainError::new("manifest_digest_mismatch"))
}

fn object(pairs: &[(&str, String)]) -> String {
    let mut out = String::from("{");
    for (index, (key, value)) in pairs.iter().enumerate() {
        if index > 0 {
            out.push(',');
        }
        out.push_str(&json_string(key));
        out.push(':');
        out.push_str(value);
    }
    out.push('}');
    out
}

fn canonical(value: &Json) -> Result<String, ChainError> {
    match value {
        Json::Object(map) => {
            let mut keys: Vec<&String> = map.keys().collect();
            keys.sort();
            let mut out = String::from("{");
            for (index, key) in keys.iter().enumerate() {
                if index > 0 {
                    out.push(',');
                }
                out.push_str(&json_string(key));
                out.push(':');
                out.push_str(&canonical(&map[*key])?);
            }
            out.push('}');
            Ok(out)
        }
        Json::String(text) => Ok(json_string(text)),
        Json::Number(number) if number.is_i64() || number.is_u64() => Ok(number.to_string()),
        _ => Err(ChainError::new("manifest_digest_mismatch")),
    }
}

fn json_string(text: &str) -> String {
    let mut out = String::from("\"");
    for ch in text.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\u{0008}' => out.push_str("\\b"),
            '\u{000c}' => out.push_str("\\f"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            other if (other as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", other as u32)),
            other => out.push(other),
        }
    }
    out.push('"');
    out
}

fn domain_line(domain: &str, body: &str) -> Result<String, ChainError> {
    let mut hasher = Sha256::new();
    hasher.update(domain.as_bytes());
    hasher.update(b"\n");
    hasher.update(body.as_bytes());
    Ok(hex_of(hasher.finalize().as_slice()))
}

fn framed(domain: &str, payload: &[u8]) -> String {
    let mut hasher = Sha256::new();
    hasher.update(domain.as_bytes());
    hasher.update([0u8]);
    hasher.update(payload);
    hex_of(hasher.finalize().as_slice())
}

fn sha256_hex(bytes: &[u8]) -> String {
    let mut hasher = Sha256::new();
    hasher.update(bytes);
    hex_of(hasher.finalize().as_slice())
}

fn hex_of(bytes: &[u8]) -> String {
    const HEX: &[u8] = b"0123456789abcdef";
    let mut out = String::with_capacity(bytes.len() * 2);
    for byte in bytes {
        out.push(HEX[(byte >> 4) as usize] as char);
        out.push(HEX[(byte & 0x0f) as usize] as char);
    }
    out
}

fn hex_encode(bytes: &[u8]) -> String {
    hex_of(bytes)
}

fn base64_encode(bytes: &[u8]) -> String {
    const TABLE: &[u8] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::new();
    let mut index = 0;
    while index + 3 <= bytes.len() {
        let chunk = ((bytes[index] as u32) << 16) | ((bytes[index + 1] as u32) << 8) | bytes[index + 2] as u32;
        out.push(TABLE[((chunk >> 18) & 63) as usize] as char);
        out.push(TABLE[((chunk >> 12) & 63) as usize] as char);
        out.push(TABLE[((chunk >> 6) & 63) as usize] as char);
        out.push(TABLE[(chunk & 63) as usize] as char);
        index += 3;
    }
    if index < bytes.len() {
        let remain = bytes.len() - index;
        let mut chunk = (bytes[index] as u32) << 16;
        if remain == 2 {
            chunk |= (bytes[index + 1] as u32) << 8;
        }
        out.push(TABLE[((chunk >> 18) & 63) as usize] as char);
        out.push(TABLE[((chunk >> 12) & 63) as usize] as char);
        if remain == 2 {
            out.push(TABLE[((chunk >> 6) & 63) as usize] as char);
            out.push('=');
        } else {
            out.push('=');
            out.push('=');
        }
    }
    out
}

fn denial(code: &str) -> Vec<u8> {
    let code = if safe_code(code) { code } else { "catalog_unreadable" };
    format!(r#"{{"disposition":"refused","entered":0,"reason_code":"{code}"}}"#).into_bytes()
}

fn safe_code(code: &str) -> bool {
    let mut chars = code.chars();
    match chars.next() {
        Some(first) if first.is_ascii_lowercase() => {}
        _ => return false,
    }
    let rest_ok = chars.all(|ch| ch.is_ascii_lowercase() || ch.is_ascii_digit() || ch == '_');
    rest_ok && code.len() <= 64
}

fn is_uuid(value: &str) -> bool {
    let bytes = value.as_bytes();
    if bytes.len() != 36 {
        return false;
    }
    bytes.iter().enumerate().all(|(index, byte)| match index {
        8 | 13 | 18 | 23 => *byte == b'-',
        _ => byte.is_ascii_hexdigit() && !byte.is_ascii_uppercase(),
    })
}

fn is_hex64(value: &str) -> bool {
    value.len() == 64 && value.bytes().all(|byte| byte.is_ascii_hexdigit() && !byte.is_ascii_uppercase())
}
