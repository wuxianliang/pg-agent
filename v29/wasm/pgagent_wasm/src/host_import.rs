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
use crate::executor;
use crate::firewall::{self, Interrupt};
use crate::pg_guard;
use crate::reentry::{self, Caps, Child, HostState, Tree};
use crate::trust_chain::{self, HostRequest};

const HOST_ABI: &str = "pgagent:fiber-host@1.1.0#fiber";
const HOST_RUNTIME_MANIFEST: &str = include_str!("../host_runtime_manifest.json");
const HOST_RESOLVER_DIGEST: &str = "223f43658652b372a9e584701659704eb6bbd2aaa3da29ae6a5c33154c05aecb";
const STEP_INPUT_DOMAIN: &str = "v29-g7-host-step-input-v1";
const ROOT_KEYS: &[&str] = &[
    "admission_id",
    "budget",
    "build_id",
    "input_b64",
    "logical_artifact_id",
    "policy_id",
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
    let prepared = trust_chain::prepare_host(&root.request)
        .map_err(|denial| Failure::reason(denial_reason(&denial)))?;
    let callback_set = verify_policy(&root.policy_id)?;
    let children = prefetch(&root.policy_id, &callback_set)?;
    let caps = caps()?;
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
    let mut tree = match Tree::open(backend_pid, caps, children, prepared.budget, &root.policy_id) {
        Ok(tree) => tree,
        Err(code) => {
            let _ = pg_guard::rollback();
            return Err(failure_from_code(&code));
        }
    };
    let step_id = tree.root_step_id().to_string();
    let input = step_input(&root.request.input, &tree);
    let ended = executor::execute_host(prepared, Box::new(tree), input, step_id, backend_pid);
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

fn failure_from_code(code: &str) -> Failure {
    match code {
        "pg_interrupt" => Failure::Interrupt(Interrupt::Cancel),
        "transaction_isolation_required" => Failure::reason("transaction_isolation_required"),
        "handle_cap_exceeded" => Failure::reason("handle_cap_exceeded"),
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
    Ok(RootRequest {
        policy_id,
        request: HostRequest {
            admission_id,
            logical_artifact_id,
            build_id,
            input,
            budget,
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
const HOST_MANIFEST_DIGEST: &str = "a1648a79488ea015db9291bab4c9c14e92089dd9b912c034f538ef9e9b11f105";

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

/// Resolve every registered, enabled callback target before the guest runs.
fn prefetch(policy_id: &str, expected_callback_set: &str) -> Result<BTreeMap<u64, Child>, Failure> {
    let rows = sql_rows(
        "SELECT registration_id::text, registration_version::text, op, artifact_approval_id, registration_digest \
         FROM pgagent_wasm.host_callback_registrations AS r \
         WHERE r.target_kind = 'invoke' \
           AND r.status = 'registered' \
           AND r.expires_at > pg_catalog.now() \
           AND r.registration_version = ( \
                 SELECT max(latest.registration_version) \
                   FROM pgagent_wasm.host_callback_registrations AS latest \
                  WHERE latest.registration_id = r.registration_id) \
         ORDER BY r.registration_id, r.registration_version",
        5,
    )?;
    let mut children = BTreeMap::new();
    let mut binding_digests = Vec::new();
    let mut handle = 0u64;
    for row in rows {
        let (version, op, approval) = (row[1].clone(), row[2].clone(), row[3].clone());
        let _ = version;
        binding_digests.push(row[4].clone());
        handle += 1;
        let child = match trust_chain::prepare_child(&approval, policy_id) {
            Ok(prepared) => Child {
                op,
                prepared: Some(prepared),
                external: None,
            },
            Err(code) if code == "external_target" => Child {
                op,
                prepared: None,
                external: Some("external_target_requires_commit"),
            },
            Err(_) => Child {
                op,
                prepared: None,
                external: Some("host_target_unavailable"),
            },
        };
        children.insert(handle, child);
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
    Ok(children)
}

/// The `v29-g7-host-step-input-v1` wrapper the root guest receives.
fn step_input(request: &[u8], tree: &Tree) -> Vec<u8> {
    // v29-g7-host-step-input-v1 binary wrapper: 16-byte domain tag,
    // big-endian u32 input length, raw child input, then capability entries.
    // Each entry is u64 handle, u8 kind (1=invoke, 2=query), u16 op length, op bytes.
    let mut body = Vec::new();
    body.extend_from_slice(&domain_tag(STEP_INPUT_DOMAIN));
    body.extend_from_slice(&(request.len() as u32).to_be_bytes());
    body.extend_from_slice(request);
    for (handle, kind, op) in tree.capabilities() {
        body.extend_from_slice(&handle.to_be_bytes());
        body.push(if kind == "invoke" { 1 } else { 2 });
        body.extend_from_slice(&(op.len() as u16).to_be_bytes());
        body.extend_from_slice(op.as_bytes());
    }
    body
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
                let outcome = match store.data_mut().tree.as_mut() {
                    Some(tree) => reentry::dispatch(tree, &engine, handle, &op, &payload),
                    None => Err("host_tree_absent".to_string()),
                };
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
