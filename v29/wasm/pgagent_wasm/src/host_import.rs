//! Root entry for the synchronous G7 host import (G7-2).
//!
//! `pgagent_wasm.execute_host_step(bytea)` (step 26) is the public gate. It
//! parses the root payload, takes the policy advisory lock, refuses while no
//! enable policy exists, and only then calls
//! `pgagent_wasm._execute_host_step_native(bytea)`, which is this module.
//!
//! This module re-does every check the gate made, because the gate is SQL and
//! the native entry must refuse on its own: closed envelope, policy re-read,
//! environment, the pinned host identity, REPEATABLE READ, and backend pid. It
//! resolves every reachable child target *before* the root guest is entered, so
//! no callback ever reads the catalog with a guest frame live. Handle issuance,
//! the C guard and the tree live in `reentry`; the linker callbacks live here.
//!
//! Nothing here enables production, issues a capability beyond the prefetched
//! set, runs a query, or implements post-commit continuation.

use std::collections::BTreeMap;

use pgrx::prelude::*;
use pgrx::spi::SpiClient;
use serde_json::Value as Json;
use sha2::{Digest, Sha256};
use wasmtime::component::Linker;
use wasmtime::StoreContextMut;

use crate::budget::{Budget, BYTE_CEILING, DEPTH_CEILING, FUEL_CEILING, MEMORY_CEILING, TABLE_CEILING};
use crate::capability::{self, Grant, Handles, Resolution};
use crate::executor;
use crate::firewall::{self, Interrupt};
use crate::pg_guard;
use crate::reentry::{self, Caps, HostState, Level};
use crate::trust_chain::{self, ExecutionIdentity, HostRequest};

const HOST_ABI: &str = "pgagent:fiber-host@1.1.0#fiber";
const HOST_RUNTIME_MANIFEST: &str = include_str!("../host_runtime_manifest.json");
const HOST_RESOLVER_DIGEST: &str = "223f43658652b372a9e584701659704eb6bbd2aaa3da29ae6a5c33154c05aecb";
const STEP_INPUT_DOMAIN: &str = "v29-g7-host-step-input-v1";
const ROOT_KEYS: &[&str] = &[
    "admission_id",
    "approval_id",
    "attempt",
    "attempt_id",
    "attestation_id",
    "backend_pid",
    "budget",
    "build_id",
    "contract_digest",
    "descriptor_digest",
    "effect_id",
    "episode_id",
    "epoch",
    "fence",
    "fiber_id",
    "input_b64",
    "logical_artifact_id",
    "pin_id",
    "policy_id",
    "principal_id",
    "run_id",
    "v",
];
const BUDGET_KEYS: &[&str] = &[
    "depth",
    "fuel",
    "input_bytes",
    "memory_bytes",
    "output_bytes",
    "table_elements",
];
const ENVELOPE_LIMIT: usize = 1024 * 1024;

/// Why the root step did not produce a document.
enum Failure {
    Reason(&'static str),
    /// A pending cancel or backend termination. Raised only after every Store
    /// and Instance of this tree is gone.
    Interrupt(Interrupt),
}

impl Failure {
    fn reason(code: &'static str) -> Self {
        Failure::Reason(code)
    }
}

struct RootRequest {
    policy_id: String,
    request: HostRequest,
    budget: Budget,
}

/// Private native host entry. Declared by extension script 1.1.0 only.
#[pg_extern]
fn _execute_host_step_native(payload: Vec<u8>) -> Vec<u8> {
    match execute(&payload) {
        Ok(document) => document,
        Err(Failure::Reason(code)) => firewall::refusal(code, 0),
        Err(Failure::Interrupt(kind)) => firewall::raise_interrupt(kind),
    }
}

fn execute(payload: &[u8]) -> Result<Vec<u8>, Failure> {
    let root = parse_root(payload)?;
    let isolation = guarded_text("SELECT pg_catalog.current_setting('transaction_isolation')")?;
    if isolation != "repeatable read" {
        return Err(Failure::reason("transaction_isolation_required"));
    }
    let pid_text = guarded_text("SELECT pg_catalog.pg_backend_pid()::text")?;
    let backend_pid = pid_text
        .parse::<u64>()
        .map_err(|_| Failure::reason("backend_identity_unavailable"))?;
    if backend_pid == 0 {
        return Err(Failure::reason("backend_identity_unavailable"));
    }
    verify_identity(&root.request)?;
    let prepared = trust_chain::prepare_host(&root.request)
        .map_err(|denial| Failure::reason(denial_reason(&denial)))?;
    let callback_set = verify_policy(&root.policy_id)?;
    let principal_scope = root.request.identity.principal_scope();
    let caps = caps()?;
    let grants = prefetch(&root.policy_id, &callback_set, &root.request.identity, caps)?;
    // The pre-guest probe may raise directly; run it before the root business
    // subtransaction so no guard state can be left open on that path.
    firewall::host_spi_before_guest();
    // One root business subtransaction owns the whole execution tree. Child
    // releases merge only into this root; a parent failure discards every frame.
    match pg_guard::begin() {
        pg_guard::Outcome::Ok(_) => {}
        pg_guard::Outcome::Interrupt { .. } => return Err(Failure::Interrupt(Interrupt::Cancel)),
        _ => return Err(Failure::reason("root_subtransaction_failed")),
    }
    let level = match Level::open_root(
        backend_pid,
        caps,
        grants,
        prepared.budget,
        &root.policy_id,
        &principal_scope,
    ) {
        Ok(level) => level,
        Err(code) => {
            let _ = pg_guard::rollback();
            return Err(failure_from_code(&code));
        }
    };
    let step_id = level.root_step_id().to_string();
    let input = match step_input(&root.request.input, &level, prepared.budget.input_bytes.min(BYTE_CEILING)) {
        Ok(input) => input,
        Err(failure) => {
            let _ = pg_guard::rollback();
            return Err(failure);
        }
    };
    let ended = executor::execute_host(prepared, Box::new(level), input, step_id, backend_pid);
    if ended.interrupt != Interrupt::None {
        let _ = pg_guard::rollback();
        return Err(Failure::Interrupt(ended.interrupt));
    }
    let reason = ended.committed.as_ref().map(|committed| committed.reason_code).or_else(|| {
        serde_json::from_slice::<Json>(&ended.document)
            .ok()
            .and_then(|doc| doc.get("disposition").and_then(Json::as_str).map(str::to_string))
            .map(|disposition| match disposition.as_str() {
                "ok" => "ok",
                _ => "refused",
            })
    });
    let boundary = if reason == Some("ok") {
        pg_guard::release()
    } else {
        pg_guard::rollback()
    };
    match boundary {
        pg_guard::Outcome::Ok(_) => {}
        pg_guard::Outcome::Interrupt { .. } => return Err(Failure::Interrupt(Interrupt::Cancel)),
        _ => return Err(Failure::reason("root_subtransaction_failed")),
    }
    // Receipts are published only after the root business boundary closes.
    // A denied/trap receipt therefore survives the rolled-back frame tree.
    match ended.committed {
        Some(committed) => Ok(match committed.reason_code {
            "ok" => firewall::commit_ok(&committed),
            "output_too_large" | "guest_error" => firewall::commit_denied(&committed),
            "unknown_export" => firewall::refusal("unknown_export", committed.entered),
            _ => firewall::commit_trap(&committed),
        }),
        None => Ok(ended.document),
    }
}

fn verify_identity(request: &HostRequest) -> Result<(), Failure> {
    let identity = &request.identity;
    let payload = serde_json::json!({
        "v": 1,
        "principal_id": identity.principal_id,
        "backend_pid": identity.backend_pid,
        "run_id": identity.run_id,
        "effect_id": identity.effect_id,
        "attempt_id": identity.attempt_id,
        "attempt": identity.attempt,
        "fence": identity.fence,
        "fiber_id": identity.fiber_id,
        "episode_id": identity.episode_id,
        "epoch": identity.epoch,
        "pin_id": identity.pin_id,
        "approval_id": identity.approval_id,
        "attestation_id": identity.attestation_id,
        "contract_digest": identity.contract_digest,
        "descriptor_digest": identity.descriptor_digest,
        "admission_id": request.admission_id,
        "logical_artifact_id": request.logical_artifact_id,
        "build_id": request.build_id,
    });
    let text = guarded_text_params(
        "SELECT pgagent_wasm.host_execution_identity_get(convert_to($1, 'UTF8'))",
        &[&payload.to_string()],
    )?;
    let doc: Json = serde_json::from_str(&text).map_err(|_| Failure::reason("identity_mismatch"))?;
    if doc.get("found").and_then(Json::as_bool) == Some(true) {
        return Ok(());
    }
    let reason = doc.get("reason").and_then(Json::as_str).unwrap_or("identity_mismatch");
    Err(Failure::reason(match reason {
        "attempt_mismatch" => "attempt_mismatch",
        "pin_identity_mismatch" => "pin_identity_mismatch",
        "invalid_request" => "malformed_envelope",
        _ => "identity_mismatch",
    }))
}

fn failure_from_code(code: &str) -> Failure {
    match code {
        "pg_interrupt" => Failure::Interrupt(Interrupt::Cancel),
        "transaction_isolation_required" => Failure::reason("transaction_isolation_required"),
        "handle_cap_exceeded" => Failure::reason("handle_cap_exceeded"),
        "capability_resource_mismatch" => Failure::reason("capability_resource_mismatch"),
        "principal_unavailable" => Failure::reason("principal_unavailable"),
        _ => Failure::reason("frame_unavailable"),
    }
}

/// A trust-chain denial is already a closed `{"disposition":"refused"...}`
/// document. Keep its reason code and map anything unknown to a closed code.
fn denial_reason(denial: &[u8]) -> &'static str {
    let text = String::from_utf8_lossy(denial);
    const KNOWN: &[&str] = &[
        "admission_unverified",
        "admission_digest_mismatch",
        "approval_absent",
        "association_unverified",
        "binding_absent",
        "builder_mismatch",
        "catalog_conflict",
        "catalog_unreadable",
        "cas_escape",
        "cas_digest_mismatch",
        "cas_miss",
        "cas_root_unset",
        "component_too_large",
        "cwasm_digest_mismatch",
        "depth_exceeded",
        "engine_fingerprint_mismatch",
        "compiler_options_mismatch",
        "expected_contract_mismatch",
        "expected_wit_digest_mismatch",
        "input_too_large",
        "malformed_envelope",
        "manifest_digest_mismatch",
        "policy_mismatch",
        "resolver_digest_mismatch",
        "approval_id_mismatch",
    ];
    for code in KNOWN {
        if text.contains(code) {
            return code;
        }
    }
    "host_artifact_unverified"
}

fn parse_root(payload: &[u8]) -> Result<RootRequest, Failure> {
    if payload.is_empty() || payload.len() > ENVELOPE_LIMIT {
        return Err(Failure::reason("malformed_envelope"));
    }
    let text = std::str::from_utf8(payload).map_err(|_| Failure::reason("malformed_envelope"))?;
    let doc: Json =
        serde_json::from_str(text).map_err(|_| Failure::reason("malformed_envelope"))?;
    let object = doc
        .as_object()
        .ok_or_else(|| Failure::reason("malformed_envelope"))?;
    let mut keys: Vec<&str> = object.keys().map(String::as_str).collect();
    keys.sort_unstable();
    let mut expected: Vec<&str> = ROOT_KEYS.to_vec();
    expected.sort_unstable();
    if keys != expected {
        return Err(Failure::reason("malformed_envelope"));
    }
    if json_u64(&doc, "v")? != 1 {
        return Err(Failure::reason("unsupported_version"));
    }
    let policy_id = json_uuid(&doc, "policy_id")?;
    let admission_id = json_uuid(&doc, "admission_id")?;
    let logical_artifact_id = json_uuid(&doc, "logical_artifact_id")?;
    let build_id = json_uuid(&doc, "build_id")?;
    let input = json_b64(&doc, "input_b64")?;
    let budget = parse_budget(&doc)?;
    if budget.depth != DEPTH_CEILING {
        return Err(Failure::reason("depth_exceeded"));
    }
    let identity = parse_identity(&doc)?;
    Ok(RootRequest {
        policy_id,
        request: HostRequest {
            admission_id,
            logical_artifact_id,
            build_id,
            input,
            budget,
            identity,
        },
        budget,
    })
}

fn parse_budget(doc: &Json) -> Result<Budget, Failure> {
    let budget = doc
        .get("budget")
        .and_then(Json::as_object)
        .ok_or_else(|| Failure::reason("malformed_envelope"))?;
    let mut keys: Vec<&str> = budget.keys().map(String::as_str).collect();
    keys.sort_unstable();
    let mut expected: Vec<&str> = BUDGET_KEYS.to_vec();
    expected.sort_unstable();
    if keys != expected {
        return Err(Failure::reason("malformed_envelope"));
    }
    let fuel = json_u64(doc.get("budget").unwrap(), "fuel")?.min(FUEL_CEILING);
    let memory = json_u64(doc.get("budget").unwrap(), "memory_bytes")?.min(MEMORY_CEILING);
    let tables = json_u64(doc.get("budget").unwrap(), "table_elements")?.min(TABLE_CEILING);
    let input_bytes = json_u64(doc.get("budget").unwrap(), "input_bytes")?.min(BYTE_CEILING);
    let output_bytes = json_u64(doc.get("budget").unwrap(), "output_bytes")?.min(BYTE_CEILING);
    let depth = json_u64(doc.get("budget").unwrap(), "depth")?;
    Ok(Budget {
        fuel,
        memory_bytes: memory,
        table_elements: tables,
        input_bytes,
        output_bytes,
        depth,
    })
}

fn json_hex64(doc: &Json, key: &str) -> Result<String, Failure> {
    let value = doc.get(key).and_then(Json::as_str).unwrap_or("");
    if value.len() == 64 && value.bytes().all(|byte| byte.is_ascii_hexdigit() && !byte.is_ascii_uppercase()) {
        Ok(value.to_string())
    } else {
        Err(Failure::reason("malformed_envelope"))
    }
}

fn parse_identity(doc: &Json) -> Result<ExecutionIdentity, Failure> {
    Ok(ExecutionIdentity {
        principal_id: json_uuid(doc, "principal_id")?,
        backend_pid: json_u64(doc, "backend_pid")?,
        run_id: json_uuid(doc, "run_id")?,
        effect_id: json_uuid(doc, "effect_id")?,
        attempt_id: json_uuid(doc, "attempt_id")?,
        attempt: json_u64(doc, "attempt")?,
        fence: json_u64(doc, "fence")?,
        fiber_id: json_uuid(doc, "fiber_id")?,
        episode_id: json_uuid(doc, "episode_id")?,
        epoch: json_u64(doc, "epoch")?,
        pin_id: json_uuid(doc, "pin_id")?,
        approval_id: json_uuid(doc, "approval_id")?,
        attestation_id: json_uuid(doc, "attestation_id")?,
        contract_digest: json_hex64(doc, "contract_digest")?,
        descriptor_digest: json_hex64(doc, "descriptor_digest")?,
    })
}

fn json_u64(doc: &Json, key: &str) -> Result<u64, Failure> {
    doc.get(key)
        .and_then(Json::as_u64)
        .ok_or_else(|| Failure::reason("malformed_envelope"))
}

fn json_uuid(doc: &Json, key: &str) -> Result<String, Failure> {
    let value = doc
        .get(key)
        .and_then(Json::as_str)
        .ok_or_else(|| Failure::reason("malformed_envelope"))?;
    if is_uuid(value) {
        Ok(value.to_string())
    } else {
        Err(Failure::reason("malformed_envelope"))
    }
}

fn json_b64(doc: &Json, key: &str) -> Result<Vec<u8>, Failure> {
    let value = doc
        .get(key)
        .and_then(Json::as_str)
        .ok_or_else(|| Failure::reason("malformed_envelope"))?;
    base64_decode(value).ok_or_else(|| Failure::reason("malformed_envelope"))
}

/// Re-read the enable policy in native code and bind the pinned host identity.
fn verify_policy(policy_id: &str) -> Result<String, Failure> {
    let sql = format!(
        "SELECT convert_from(pgagent_wasm.host_import_decision('{policy_id}'::uuid), 'UTF8')"
    );
    let body = match pg_guard::exec(&sql, &[]) {
        pg_guard::Outcome::Ok(text) => text,
        pg_guard::Outcome::Interrupt { .. } => return Err(Failure::Interrupt(Interrupt::Cancel)),
        _ => return Err(Failure::reason("catalog_unreadable")),
    };
    let doc: Json = serde_json::from_str(&body).map_err(|_| Failure::reason("catalog_unreadable"))?;
    let reason = doc.get("reason_code").and_then(Json::as_str).unwrap_or("");
    if reason != "host_import_enabled" {
        return Err(Failure::reason(match reason {
            "host_import_disabled" => "host_import_disabled",
            "production_activation_unavailable" => "production_activation_unavailable",
            "qualification_binding_incomplete" => "qualification_binding_incomplete",
            _ => "host_import_disabled",
        }));
    }
    let environment = doc.get("environment").and_then(Json::as_str).unwrap_or("");
    if environment != "qualification" {
        return Err(Failure::reason("production_activation_unavailable"));
    }
    let contract = doc.get("host_contract_id").and_then(Json::as_str).unwrap_or("");
    if contract != HOST_ABI {
        return Err(Failure::reason("host_contract_mismatch"));
    }
    let runtime_digest = doc
        .get("host_runtime_manifest_digest")
        .and_then(Json::as_str)
        .unwrap_or("");
    if runtime_digest != manifest_digest() {
        return Err(Failure::reason("host_runtime_drift"));
    }
    let resolver_digest = doc
        .get("resolver_manifest_digest")
        .and_then(Json::as_str)
        .unwrap_or("");
    if resolver_digest != HOST_RESOLVER_DIGEST {
        return Err(Failure::reason("resolver_digest_mismatch"));
    }
    let native_digest = doc.get("native_build_digest").and_then(Json::as_str).unwrap_or("");
    if native_digest != native_build_digest()? {
        return Err(Failure::reason("native_build_mismatch"));
    }
    let callback_set = doc
        .get("callback_set_digest")
        .and_then(Json::as_str)
        .unwrap_or("")
        .to_string();
    if callback_set.len() != 64 {
        return Err(Failure::reason("callback_set_mismatch"));
    }
    Ok(callback_set)
}

fn canonical_json(value: &Json) -> String {
    match value {
        Json::Null => "null".to_string(),
        Json::Bool(value) => value.to_string(),
        Json::Number(value) => value.to_string(),
        Json::String(value) => serde_json::to_string(value).unwrap_or_else(|_| "\"\"".to_string()),
        Json::Array(values) => format!("[{}]", values.iter().map(canonical_json).collect::<Vec<_>>().join(",")),
        Json::Object(values) => {
            let mut entries: Vec<_> = values.iter().collect();
            entries.sort_by(|left, right| left.0.cmp(right.0));
            let body = entries
                .into_iter()
                .map(|(key, value)| format!("{}:{}", serde_json::to_string(key).unwrap_or_default(), canonical_json(value)))
                .collect::<Vec<_>>()
                .join(",");
            format!("{{{body}}}")
        }
    }
}

fn manifest_digest() -> String {
    let doc: Json = serde_json::from_str(HOST_RUNTIME_MANIFEST).unwrap_or(Json::Null);
    let body = doc
        .as_object()
        .map(|object| {
            Json::Object(
                object
                    .iter()
                    .filter(|(key, _)| key.as_str() != "manifest_digest")
                    .map(|(key, value)| (key.clone(), value.clone()))
                    .collect(),
            )
        })
        .unwrap_or(Json::Null);
    let digest = format!("{:x}", Sha256::digest(canonical_json(&body).as_bytes()));
    if digest != HOST_MANIFEST_DIGEST {
        return "host_manifest_invalid".to_string();
    }
    digest
}

/// SHA-256 of the embedded host runtime manifest bytes.
const HOST_MANIFEST_DIGEST: &str = "ed653bba619059bed647d54576416bf7b2c45c91442b044935fa602998984200";

include!(concat!(env!("OUT_DIR"), "/native_build_identity.rs"));

/// Bind policy to the compile-time build identity of the loaded image.
fn native_build_digest() -> Result<String, Failure> {
    Ok(NATIVE_BUILD_DIGEST.to_string())
}

fn caps() -> Result<Caps, Failure> {
    let doc: Json =
        serde_json::from_str(HOST_RUNTIME_MANIFEST).map_err(|_| Failure::reason("host_manifest_invalid"))?;
    let ceilings = doc
        .get("ceilings")
        .and_then(Json::as_object)
        .ok_or_else(|| Failure::reason("host_manifest_invalid"))?;
    let read = |key: &str| -> Result<u64, Failure> {
        ceilings
            .get(key)
            .and_then(Json::as_u64)
            .ok_or_else(|| Failure::reason("host_manifest_invalid"))
    };
    Ok(Caps {
        host_depth: u32::try_from(read("host_depth")?).unwrap_or(0),
        child_calls: u32::try_from(read("host_step_child_calls")?).unwrap_or(0),
        handle_count: u32::try_from(read("handle_count")?).unwrap_or(0),
    })
}

/// The authoritative principal of this backend.
///
/// Read natively from the session identity. The host envelope has no principal
/// field and no guest-supplied identity is ever consulted.
fn principal() -> Result<String, Failure> {
    // `session_user` is an SQL keyword, not a catalog function.
    let role = guarded_text("SELECT session_user::text")?;
    if role.is_empty() {
        return Err(Failure::reason("principal_unavailable"));
    }
    Ok(capability::principal_token(&role))
}

/// Resolve every registered, enabled callback target before the guest runs and
/// issue one handle per grant that this principal may use.
///
/// The callback set digest still binds the whole live registration set, so a
/// revoked or replaced registration changes the policy binding even when the
/// replacement is for another principal. Granting is the intersection of that
/// set with this root's authoritative principal: a registration recorded for
/// another scope is resolved but not handed to the guest, and one whose
/// `resource` is not the target's canonical world is refused outright.
fn prefetch(
    policy_id: &str,
    expected_callback_set: &str,
    identity: &ExecutionIdentity,
    caps: Caps,
) -> Result<BTreeMap<u64, Grant>, Failure> {
    let principal = identity.principal_scope();
    let rows = sql_rows(
        "SELECT registration_id::text, registration_version::text, op, artifact_approval_id, registration_digest, resource, principal_scope, (extract(epoch FROM expires_at) * 1000000)::bigint::text \
         FROM pgagent_wasm.host_callback_registrations AS r \
         WHERE r.target_kind = 'invoke' \
           AND r.status = 'registered' \
           AND r.expires_at > pg_catalog.now() \
           AND r.registration_version = ( \
                 SELECT max(latest.registration_version) \
                   FROM pgagent_wasm.host_callback_registrations AS latest \
                  WHERE latest.registration_id = r.registration_id) \
         ORDER BY r.resource, r.registration_id, r.registration_version",
        8,
    )?;
    let mut binding_digests = Vec::new();
    let mut resolved: Vec<(String, i64, String, String, String, String, i64)> = Vec::new();
    for row in &rows {
        binding_digests.push(row[4].clone());
        resolved.push((
            row[0].clone(),
            row[1].parse::<i64>().unwrap_or(0),
            row[2].clone(),
            row[3].clone(),
            row[5].clone(),
            row[6].clone(),
            row[7].parse::<i64>().unwrap_or(0),
        ));
    }
    binding_digests.sort();
    let actual_callback_set = if binding_digests.len() == 1 {
        format!("{:x}", Sha256::digest(binding_digests[0].as_bytes()))
    } else {
        format!("{:x}", Sha256::digest(binding_digests.join("\n").as_bytes()))
    };
    if actual_callback_set != expected_callback_set {
        return Err(Failure::reason("callback_set_mismatch"));
    }
    let seed = level_seed()?;
    let mut handles = Handles::new(&seed);
    let mut grants = BTreeMap::new();
    let mut resolved_targets: BTreeMap<String, Result<trust_chain::ChildTarget, String>> = BTreeMap::new();
    for (registration_id, registration_version, op, approval, resource, scope, expires) in resolved {
        // Principal intersection: another principal's registration is never a
        // handle this root can name.
        if !capability::scope_matches(&scope, &principal) {
            continue;
        }
        let target = resolved_targets
            .entry(approval.clone())
            .or_insert_with(|| trust_chain::prepare_child(&approval, policy_id));
        let resolution = match target {
            Ok(target) => {
                if !capability::resource_matches(&resource, &target.world) {
                    return Err(Failure::reason("capability_resource_mismatch"));
                }
                Resolution::Body(target.clone())
            }
            Err(code) if code == "external_target" => {
                Resolution::External("external_target_requires_commit")
            }
            Err(_) => Resolution::External("host_target_unavailable"),
        };
        let label = format!("{registration_id}/{registration_version}/{op}");
        let handle = handles.next(&label);
        if handle == 0 {
            return Err(Failure::reason("handle_cap_exceeded"));
        }
        let digest = rows
            .iter()
            .find(|row| row[0] == registration_id && row[1].parse::<i64>().unwrap_or(0) == registration_version)
            .map(|row| row[4].clone())
            .unwrap_or_default();
        grants.insert(
            handle,
            Grant {
                handle,
                op,
                resource,
                principal_scope: scope,
                registration_id,
                registration_version,
                registration_digest: digest,
                expires_micros: expires,
                resolution,
                identity: identity.clone(),
            },
        );
        if grants.len() > caps.handle_count as usize {
            return Err(Failure::reason("handle_cap_exceeded"));
        }
    }
    Ok(grants)
}

/// Fresh per-root handle seed. It is read from the catalog before the guest
/// runs and never appears in the step input, so a guest cannot derive a
/// neighbouring handle from the ones it holds.
fn level_seed() -> Result<String, Failure> {
    match pg_guard::exec("SELECT pg_catalog.gen_random_uuid()::text", &[]) {
        pg_guard::Outcome::Ok(text) if !text.is_empty() => Ok(text),
        pg_guard::Outcome::Interrupt { .. } => Err(Failure::Interrupt(Interrupt::Cancel)),
        pg_guard::Outcome::PgError { .. } => Err(Failure::reason("level_seed_unavailable")),
        pg_guard::Outcome::Driver => Err(Failure::reason("guard_driver_error")),
        pg_guard::Outcome::Ok(_) => Err(Failure::reason("level_seed_unavailable")),
    }
}

/// The checked wrapper the root guest receives.
fn step_input(request: &[u8], level: &Level, input_limit: u64) -> Result<Vec<u8>, Failure> {
    reentry::step_input(request, &level.entries(), input_limit)
        .map_err(|_| Failure::reason("child_input_too_large"))
}

fn domain_tag(domain: &str) -> [u8; 16] {
    let mut hasher = Sha256::new();
    hasher.update(domain.as_bytes());
    let digest = hasher.finalize();
    let mut tag = [0u8; 16];
    tag.copy_from_slice(&digest[..16]);
    tag
}

/// Host linker: exactly the two approved imports, no WASI and no wildcard.
pub(crate) fn link_host(linker: &mut Linker<HostState>) -> Result<(), String> {
    linker
        .root()
        .func_wrap(
            "invoke",
            |mut store: StoreContextMut<'_, HostState>,
             (handle, op, payload): (u64, String, Vec<u8>)|
             -> wasmtime::Result<(Result<Vec<u8>, String>,)> {
                let engine = store.engine().clone();
                let parent_fuel_remaining = store.get_fuel().unwrap_or(0);
                let outcome = match store.data_mut().level.as_mut() {
                    Some(level) => reentry::dispatch(level, &engine, handle, &op, &payload, parent_fuel_remaining),
                    None => Err("host_tree_absent".to_string()),
                };
                let current_store_fuel = store.get_fuel().unwrap_or(0);
                let remaining = store
                    .data()
                    .level
                    .as_ref()
                    .map(|level| current_store_fuel.min(level.store_fuel()))
                    .unwrap_or(0);
                if let Some(level) = store.data().level.as_ref() {
                    level.set_store_baseline(remaining);
                }
                store
                    .set_fuel(remaining)
                    .map_err(|err| wasmtime::Error::msg(format!("fuel_sync_failed: {err}")))?;
                Ok((outcome,))
            },
        )
        .map_err(|err| err.to_string())?;
    linker
        .root()
        .func_wrap(
            "query",
            |_store: StoreContextMut<'_, HostState>,
             (_handle, _params): (u64, Vec<u8>)|
             -> wasmtime::Result<(Result<Vec<u8>, String>,)> {
                // Restricted read-only query registration is G7-4. Until then
                // the import exists and refuses with a typed value.
                Ok((Err("query_not_available".to_string()),))
            },
        )
        .map_err(|err| err.to_string())?;
    Ok(())
}

fn guarded_text(sql: &str) -> Result<String, Failure> {
    match pg_guard::exec(sql, &[]) {
        pg_guard::Outcome::Ok(text) => Ok(text),
        pg_guard::Outcome::Interrupt { .. } => Err(Failure::Interrupt(Interrupt::Cancel)),
        pg_guard::Outcome::PgError { .. } => Err(Failure::reason("catalog_unreadable")),
        pg_guard::Outcome::Driver => Err(Failure::reason("guard_driver_error")),
    }
}

fn guarded_text_params(sql: &str, params: &[&str]) -> Result<String, Failure> {
    match pg_guard::exec(sql, params) {
        pg_guard::Outcome::Ok(text) => Ok(text),
        pg_guard::Outcome::Interrupt { .. } => Err(Failure::Interrupt(Interrupt::Cancel)),
        pg_guard::Outcome::PgError { .. } => Err(Failure::reason("catalog_unreadable")),
        pg_guard::Outcome::Driver => Err(Failure::reason("guard_driver_error")),
    }
}

fn sql_rows(sql: &str, cols: usize) -> Result<Vec<Vec<String>>, Failure> {
    let found = Spi::connect_mut(|client| query_rows(client, sql, cols));
    match found {
        Ok(rows) => Ok(rows),
        Err(_) => Err(Failure::reason("catalog_unreadable")),
    }
}

fn query_rows(client: &mut SpiClient, sql: &str, cols: usize) -> Result<Vec<Vec<String>>, pgrx::spi::SpiError> {
    let table = client.update(sql, Some(64), &[])?;
    let mut rows = Vec::new();
    for tuple in table {
        let mut row = Vec::with_capacity(cols);
        for ordinal in 1..=cols {
            row.push(tuple.get::<String>(ordinal)?.unwrap_or_default());
        }
        rows.push(row);
    }
    Ok(rows)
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

fn base64_decode(text: &str) -> Option<Vec<u8>> {
    const TABLE: &[u8] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let bytes = text.as_bytes();
    if bytes.len() % 4 != 0 {
        return None;
    }
    let mut out = Vec::with_capacity(bytes.len() / 4 * 3);
    for (chunk_index, chunk) in bytes.chunks(4).enumerate() {
        let last = (chunk_index + 1) * 4 == bytes.len();
        let padding = chunk.iter().filter(|byte| **byte == b'=').count();
        if padding > 2 || (!last && padding > 0) {
            return None;
        }
        let mut values = [0u32; 4];
        for (index, byte) in chunk.iter().enumerate() {
            if *byte == b'=' {
                if !last || index < 4 - padding {
                    return None;
                }
                values[index] = 0;
            } else {
                values[index] = TABLE.iter().position(|candidate| candidate == byte)? as u32;
            }
        }
        if padding == 1 && values[2] & 0b11 != 0 || padding == 2 && values[1] & 0b1111 != 0 {
            return None;
        }
        out.push(((values[0] << 2) | (values[1] >> 4)) as u8);
        if padding < 2 {
            out.push(((values[1] << 4) | (values[2] >> 2)) as u8);
        }
        if padding == 0 {
            out.push(((values[2] << 6) | values[3]) as u8);
        }
    }
    Some(out)
}
