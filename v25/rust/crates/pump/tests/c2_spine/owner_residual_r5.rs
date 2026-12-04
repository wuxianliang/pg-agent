use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Path, PathBuf};

use pg_agent_pump::canonical::{PythonPolicy, PythonValue};
use pg_agent_pump::journal::HostJournal;
use serde_json::{Value, json};

use crate::support;

pub const LABELS_FORMAT: &str = "v25-m1-c2-r5-row-labels";
pub const LABELS_SHA256: &str = "0f50b9a88bb8ce70d4b3f2093fa9c7c65fb00b4fa3e8775dfc1da0519b160667";
pub const EVIDENCE_FORMAT: &str = "v25-m1-c2-r5-lifecycle-evidence";
pub const BINDINGS_FORMAT: &str = "v25-m1-c2-r5-postrun-bindings";
pub const VALIDATOR_TEST_ID: &str = "c2_spine::cases_owner_residual::c2_r5_offline_content_validator";
pub const OLD_L3_RECEIPT_SHA256: &str = "14641d3fcd01cf4110086cfda4b855584959e87a1a774bfbe4a55213072c5f07";
pub const OLD_L3_LIFECYCLE_SHA256: &str = "a7024a812ca9d01bfaebabeae108a185d479f1154222826cce555d7a7ae42d32";
pub const IMPLEMENTABLE_EXPIRED_ROW: &str = "C2.RECONCILE-ORPHAN.single_entry_shared_spine.expired_orphan";
pub const STATS_KEYS: [&str; 20] = [
    "rounds", "claimed", "executed", "settled", "reconciled", "recovered", "skipped", "idle",
    "last_reply", "scope_visits", "new_opportunities", "claim_conflicts", "prepared_attempts",
    "orphan_blocked", "recovery_commands", "recovery_applied", "recovery_has_more", "manual_debt_ids",
    "pending_work", "stop_reason",
];
pub const STRICT_OPEN_ROWS: [&str; 4] = [
    "C2.RESUME.single_entry_shared_spine.prepared_missing",
    "C2.RESUME.fair_entry_shared_spine.prepared_missing",
    "C2.NOIO.single_entry_shared_spine.SIGKILL_no_memory_proof",
    "C2.NOIO.fair_entry_shared_spine.SIGKILL_no_memory_proof",
];
const TABLE_KEYS: [&str; 10] = [
    "scopes", "runs", "effects", "pins", "episodes", "fibers", "slots", "installs", "events", "requests",
];
const EFFECT_SNAPSHOT_KEYS: [&str; 15] = [
    "effect_id", "scope_id", "kind", "status", "replay_policy", "attempt_no", "fence", "claim_owner",
    "lease_until", "lease_remaining_ms", "outcome", "settled_at", "request_digest", "request", "xmin",
];
const INSTALL_SNAPSHOT_KEYS: [&str; 7] = [
    "install_id", "identity", "version", "manifest_digest", "artifact_digest", "adapter_digest", "state",
];

fn harness_root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/c2_spine")
}

fn repo_root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .ancestors()
        .nth(4)
        .expect("workspace root")
        .to_path_buf()
}

fn read_json(path: &Path) -> Result<Value, String> {
    let raw = fs::read(path).map_err(|e| format!("read {}: {e}", path.display()))?;
    serde_json::from_slice(&raw).map_err(|e| format!("json {}: {e}", path.display()))
}

fn canonical_bytes(value: &Value) -> Vec<u8> {
    serde_json::to_vec(value).expect("canonical serde json")
}

fn canonical_sha256(value: &Value) -> String {
    support::sha256_hex(&canonical_bytes(value))
}

fn exact_keys(value: &Value, keys: &[&str], what: &str, errors: &mut Vec<String>) {
    let Some(obj) = value.as_object() else {
        errors.push(format!("{what} is not object"));
        return;
    };
    for key in obj.keys() {
        if !keys.contains(&key.as_str()) {
            errors.push(format!("{what} unexpected key {key}"));
        }
    }
    for key in keys {
        if !obj.contains_key(*key) {
            errors.push(format!("{what} missing key {key}"));
        }
    }
}

fn is_hex64(value: &Value) -> bool {
    value.as_str().is_some_and(|s| {
        s.len() == 64 && s.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    })
}

fn string_array(value: &Value) -> Vec<String> {
    value.as_array().cloned().unwrap_or_default().iter().filter_map(Value::as_str).map(str::to_owned).collect()
}

pub fn load_labels() -> Result<(Value, BTreeMap<String, Value>), Vec<String>> {
    let path = harness_root().join("r5_row_labels.json");
    let mut errors = Vec::new();
    if support::sha256_file(&path) != LABELS_SHA256 {
        errors.push("r5 label catalog sha256 mismatch".to_owned());
    }
    let doc = match read_json(&path) {
        Ok(v) => v,
        Err(e) => return Err(vec![e]),
    };
    exact_keys(&doc, &["format", "v", "status", "source_sha256", "semantics_basis", "rows"], "r5 labels", &mut errors);
    if doc.get("format").and_then(Value::as_str) != Some(LABELS_FORMAT) {
        errors.push("r5 labels format mismatch".to_owned());
    }
    if doc.get("v").and_then(Value::as_u64) != Some(2) {
        errors.push("r5 labels version mismatch".to_owned());
    }
    if doc.get("status").and_then(Value::as_str) != Some("pre_run_expectations_not_evidence") {
        errors.push("r5 labels must be pre-run expectations not evidence".to_owned());
    }
    let rows = doc.get("rows").and_then(Value::as_array).cloned().unwrap_or_default();
    if rows.len() != 14 {
        errors.push(format!("r5 labels row count {} != 14", rows.len()));
    }
    let mut out = BTreeMap::new();
    for row in rows {
        exact_keys(&row, &[
            "row_id","python_oracle_ref","done_when","entry_adapter","variant","recipe","kill_point",
            "effect","park_window","recovery","registry","implementation_status","open_reason",
            "expected_predicates","label_is_expectation_not_evidence"
        ], "r5 label row", &mut errors);
        let Some(id) = row.get("row_id").and_then(Value::as_str) else {
            errors.push("r5 label row missing row_id".to_owned());
            continue;
        };
        if out.insert(id.to_owned(), row.clone()).is_some() {
            errors.push(format!("r5 duplicate label {id}"));
        }
        if row.get("label_is_expectation_not_evidence").and_then(Value::as_bool) != Some(true) {
            errors.push(format!("r5 label {id} not marked expectation-only"));
        }
    }
    match out.get(IMPLEMENTABLE_EXPIRED_ROW).and_then(|r| r.get("implementation_status")).and_then(Value::as_str) {
        Some("implementable_candidate") => {}
        _ => errors.push("r5 expired single row is not the sole implementable candidate".to_owned()),
    }
    for (id, row) in &out {
        if id != IMPLEMENTABLE_EXPIRED_ROW
            && row.get("implementation_status").and_then(Value::as_str) == Some("implementable_candidate")
        {
            errors.push(format!("r5 row {id} wrongly marked implementable"));
        }
    }
    if errors.is_empty() { Ok((doc, out)) } else { Err(errors) }
}

fn validate_stats(value: &Value, errors: &mut Vec<String>, what: &str) {
    exact_keys(value, &STATS_KEYS.iter().copied().collect::<Vec<_>>(), what, errors);
    for key in ["rounds","claimed","executed","settled","reconciled","recovered","skipped","scope_visits","new_opportunities","claim_conflicts","prepared_attempts","orphan_blocked","recovery_commands","recovery_applied"] {
        if value.get(key).and_then(Value::as_u64).is_none() {
            errors.push(format!("{what}.{key} is not exact nonnegative integer"));
        }
    }
    for key in ["idle", "pending_work"] {
        if value.get(key).and_then(Value::as_bool).is_none() {
            errors.push(format!("{what}.{key} is not bool"));
        }
    }
    if value.get("recovery_has_more").and_then(Value::as_bool).is_none() {
        errors.push(format!("{what}.recovery_has_more not bool"));
    }
    if value.get("manual_debt_ids").and_then(Value::as_array).is_none() {
        errors.push(format!("{what}.manual_debt_ids not array"));
    }
    if !value.get("stop_reason").is_some_and(|v| v.is_null() || v.is_string()) {
        errors.push(format!("{what}.stop_reason invalid"));
    }
}

fn journal_json_records(path: &Path, expected_sha: &str, expected_events: &[String], errors: &mut Vec<String>, what: &str) -> Vec<Value> {
    if !path.is_file() {
        errors.push(format!("{what} journal archive missing"));
        return Vec::new();
    }
    if support::sha256_file(path) != expected_sha {
        errors.push(format!("{what} journal digest mismatch"));
    }
    let before = support::sha256_file(path);
    let mut out = Vec::new();
    match HostJournal::open(path) {
        Ok(mut journal) => {
            let events = journal.records().iter().map(|r| r.event_type().to_owned()).collect::<Vec<_>>();
            if events != expected_events {
                errors.push(format!("{what} rust journal replay event sequence mismatch"));
            }
            if journal.poisoned() {
                errors.push(format!("{what} journal reader poisoned"));
            }
            for record in journal.records() {
                match serde_json::from_slice(record.raw_bytes()) {
                    Ok(value) => out.push(value),
                    Err(_) => errors.push(format!("{what} journal raw record json parse failed")),
                }
            }
            if journal.close().is_err() {
                errors.push(format!("{what} journal close failed"));
            }
        }
        Err(_) => errors.push(format!("{what} rust journal replay failed")),
    }
    if support::sha256_file(path) != before {
        errors.push(format!("{what} journal mutated by replay"));
    }
    out
}

fn claim_from_effect(effect: &Value) -> Value {
    json!({
        "attempt": effect.get("attempt_no").cloned().unwrap_or(Value::Null),
        "fence": effect.get("fence").cloned().unwrap_or(Value::Null),
        "owner": effect.get("claim_owner").cloned().unwrap_or(Value::Null),
    })
}

fn validate_db_snapshot(db: &Value, what: &str, errors: &mut Vec<String>) {
    exact_keys(db, &["effect", "install", "tables", "captured_by"], what, errors);
    if db.get("captured_by").and_then(Value::as_str) != Some("admin_readonly") {
        errors.push(format!("{what} was not captured by the read-only admin observer"));
    }
    exact_keys(db.get("effect").unwrap_or(&Value::Null), &EFFECT_SNAPSHOT_KEYS.iter().copied().collect::<Vec<_>>(), &format!("{what}.effect"), errors);
    exact_keys(db.get("install").unwrap_or(&Value::Null), &INSTALL_SNAPSHOT_KEYS.iter().copied().collect::<Vec<_>>(), &format!("{what}.install"), errors);
    let tables = db.get("tables").cloned().unwrap_or(Value::Null);
    for table in TABLE_KEYS {
        if tables.get(table).and_then(Value::as_array).is_none() {
            errors.push(format!("{what}.tables missing/non-array {table}"));
        }
    }
}

fn stable_effect_eq(left: &Value, right: &Value) -> bool {
    // xmin proves no row update occurred. lease_remaining_ms is a time-derived
    // observer value and is deliberately excluded; lease_until itself is exact.
    EFFECT_SNAPSHOT_KEYS.iter().filter(|k| **k != "lease_remaining_ms").all(|key| left.get(key) == right.get(key))
}

fn validate_registry(obs: &Value, base: &Path, errors: &mut Vec<String>, what: &str) {
    let registry = obs.get("registry").cloned().unwrap_or(Value::Null);
    exact_keys(&registry, &["raw_path","raw_sha256","revision","origin","declared_input","install_row"], "r5 registry", errors);
    if registry.get("origin").and_then(Value::as_str) != Some("Bootstrap")
        || registry.get("declared_input").and_then(Value::as_bool) != Some(true)
    {
        errors.push(format!("{what} registry Bootstrap/declared-input disclosure invalid"));
    }
    let rel = registry.get("raw_path").and_then(Value::as_str).unwrap_or("");
    let path = if Path::new(rel).is_absolute() { PathBuf::from(rel) } else { base.join(rel) };
    if !path.is_file() {
        errors.push(format!("{what} registry raw document missing"));
        return;
    }
    if support::sha256_file(&path) != registry.get("raw_sha256").and_then(Value::as_str).unwrap_or("") {
        errors.push(format!("{what} registry digest mismatch"));
    }
    let Ok(document) = read_json(&path) else {
        errors.push(format!("{what} registry raw document invalid json"));
        return;
    };
    let entry = document
        .get("entries")
        .and_then(Value::as_array)
        .and_then(|rows| rows.first())
        .and_then(|row| row.get("entry"))
        .cloned()
        .unwrap_or(Value::Null);
    let install = registry.get("install_row").cloned().unwrap_or(Value::Null);
    exact_keys(&install, &INSTALL_SNAPSHOT_KEYS.iter().copied().collect::<Vec<_>>(), &format!("{what}.registry.install_row"), errors);
    for key in ["identity", "version", "manifest_digest", "artifact_digest", "adapter_digest"] {
        if entry.get(key) != install.get(key) {
            errors.push(format!("{what} registry field equality failure {key}"));
        }
    }
    if document.get("revision") != registry.get("revision") {
        errors.push(format!("{what} registry revision mismatch"));
    }
}

fn scan_direct_mutations(log_bytes: &[u8]) -> usize {
    let text = String::from_utf8_lossy(log_bytes).to_lowercase();
    let mut count = 0usize;
    for line in text.lines() {
        let compact: String = line.split_whitespace().collect::<Vec<_>>().join(" ");
        if (compact.contains("update v24.effects") || compact.contains("update v24.effects "))
            || (compact.contains("lease_until") && compact.contains("update "))
        {
            count += 1;
        }
    }
    count
}

fn validate_tree_manifest(receipt: &Value, allow_synthetic_fixture: bool, errors: &mut Vec<String>) {
    let manifest = receipt.get("tree_manifest").cloned().unwrap_or(Value::Null);
    exact_keys(&manifest, &["algorithm", "exclude", "entries"], "r5 tree manifest", errors);
    if manifest.get("algorithm").and_then(Value::as_str) != Some("sha256-canonical-path-content-v1") {
        errors.push("r5 tree manifest algorithm mismatch".to_owned());
    }
    let mut canonical_manifest = manifest.clone();
    let digest_input = json!({"algorithm":canonical_manifest.get("algorithm").cloned().unwrap_or(Value::Null),"exclude":canonical_manifest.get("exclude").cloned().unwrap_or(Value::Null),"entries":canonical_manifest.get("entries").cloned().unwrap_or(Value::Null)});
    canonical_manifest["entries"] = digest_input["entries"].clone();
    let computed = canonical_sha256(&digest_input);
    if receipt.get("tree_digest").and_then(Value::as_str) != Some(computed.as_str()) {
        errors.push("r5 frozen tree digest does not match manifest".to_owned());
    }
    if allow_synthetic_fixture {
        return;
    }
    let entries = manifest.get("entries").and_then(Value::as_array).cloned().unwrap_or_default();
    if entries.is_empty() {
        errors.push("r5 real frozen tree manifest empty".to_owned());
    }
    let root = repo_root();
    let mut seen = BTreeSet::new();
    for entry in &entries {
        let path = entry.get("path").and_then(Value::as_str).unwrap_or("");
        let sha = entry.get("sha256").and_then(Value::as_str).unwrap_or("");
        if path.is_empty() || path.starts_with('/') || path.contains("..") || !seen.insert(path.to_owned()) {
            errors.push(format!("r5 tree manifest invalid path {path}"));
            continue;
        }
        if path.ends_with("owner_residual_r5_bindings.json") || path.contains("/target/") || path.contains("prompt-exports/") {
            errors.push(format!("r5 tree manifest contains excluded path {path}"));
        }
        let full = root.join(path);
        if !full.is_file() || support::sha256_file(&full) != sha {
            errors.push(format!("r5 frozen tree file mismatch {path}"));
        }
    }
}

fn validate_receipt(receipt: &Value, allow_synthetic_fixture: bool, errors: &mut Vec<String>) {
    exact_keys(receipt, &[
        "lifecycle_count","replaces","replacement_evidence_dir","disclosure","tree_digest","tree_manifest",
        "owner_process_starts","postmaster","network","build","statement_log"
    ], "r5 receipt", errors);
    if receipt.get("lifecycle_count").and_then(Value::as_u64) != Some(1) {
        errors.push("r5 receipt lifecycle_count != 1".to_owned());
    }
    let replaces = string_array(receipt.get("replaces").unwrap_or(&Value::Null));
    if replaces != vec![OLD_L3_RECEIPT_SHA256.to_owned(), OLD_L3_LIFECYCLE_SHA256.to_owned()] {
        errors.push("r5 receipt wrong replaces count/order/digests".to_owned());
    }
    let disclosure = receipt.get("disclosure").cloned().unwrap_or(Value::Null);
    for key in ["additive_rows","fair_rows_open","strict_noio_open","prepared_missing_open","registry_declared_input"] {
        if disclosure.get(key).and_then(Value::as_bool) != Some(true) {
            errors.push(format!("r5 disclosure missing true {key}"));
        }
    }
    if disclosure.get("owner_child_topology").and_then(Value::as_str) != Some("compiled integration-test owner child; not production outer-host topology")
        || disclosure.get("begin_prepared_boundary").and_then(Value::as_str) != Some("cooperative gate-fake stepping boundary using unchanged begin_prepared_inner")
    {
        errors.push("r5 disclosure topology/boundary wording invalid".to_owned());
    }
    if !is_hex64(receipt.get("tree_digest").unwrap_or(&Value::Null)) {
        errors.push("r5 receipt frozen tree digest invalid/zero".to_owned());
    }
    validate_tree_manifest(receipt, allow_synthetic_fixture, errors);
    if receipt.get("owner_process_starts").and_then(Value::as_u64).unwrap_or(0) < 2 {
        errors.push("r5 receipt owner_process_starts missing".to_owned());
    }
    let postmaster = receipt.get("postmaster").cloned().unwrap_or(Value::Null);
    exact_keys(&postmaster, &["pid","identity","start_time","server_version"], "r5 postmaster", errors);
    if postmaster.get("pid").and_then(Value::as_i64).unwrap_or(0) <= 0
        || postmaster.get("identity").and_then(Value::as_str).is_none_or(str::is_empty)
        || postmaster.get("start_time").and_then(Value::as_str).is_none_or(str::is_empty)
        || !postmaster.get("server_version").and_then(Value::as_str).unwrap_or("").contains("18")
    {
        errors.push("r5 wrong/missing postmaster identity".to_owned());
    }
    let network = receipt.get("network").cloned().unwrap_or(Value::Null);
    exact_keys(&network, &["unix_socket_only","inet_sessions","listen_addresses"], "r5 network", errors);
    if network.get("unix_socket_only").and_then(Value::as_bool) != Some(true)
        || network.get("inet_sessions").and_then(Value::as_u64) != Some(0)
        || network.get("listen_addresses").and_then(Value::as_str) != Some("")
    {
        errors.push("r5 receipt network/non-unix session".to_owned());
    }
    let build = receipt.get("build").cloned().unwrap_or(Value::Null);
    exact_keys(&build, &["binary_sha256","cargo_invocation","features","profile","rustc_version","cargo_lock_sha256","owner_rs_sha256","tree_digest_before_equals_after"], "r5 build", errors);
    if !is_hex64(build.get("binary_sha256").unwrap_or(&Value::Null))
        || !is_hex64(build.get("cargo_lock_sha256").unwrap_or(&Value::Null))
        || !is_hex64(build.get("owner_rs_sha256").unwrap_or(&Value::Null))
        || build.get("tree_digest_before_equals_after").and_then(Value::as_bool) != Some(true)
    {
        errors.push("r5 missing process/build identity".to_owned());
    }
}

fn validate_expired_semantics(obs: &Value, journal_records: &[Value], errors: &mut Vec<String>, what: &str) {
    let witness = obs.get("witness").cloned().unwrap_or(Value::Null);
    exact_keys(&witness, &["at_kill","pre_recovery","post_recovery"], "r5 witness", errors);
    for phase in ["at_kill", "pre_recovery", "post_recovery"] {
        let snap = witness.get(phase).cloned().unwrap_or(Value::Null);
        exact_keys(&snap, &["db","journal","backend"], &format!("{what}.{phase}"), errors);
        validate_db_snapshot(snap.get("db").unwrap_or(&Value::Null), &format!("{what}.{phase}.db"), errors);
        let journal = snap.get("journal").cloned().unwrap_or(Value::Null);
        exact_keys(&journal, &["event_types","sha256"], &format!("{what}.{phase}.journal"), errors);
        let backend = snap.get("backend").cloned().unwrap_or(Value::Null);
        exact_keys(&backend, &["rows","cleanup_absent"], &format!("{what}.{phase}.backend"), errors);
    }
    let at_backend_rows = witness["at_kill"]["backend"].get("rows").and_then(Value::as_array).cloned().unwrap_or_default();
    if at_backend_rows.is_empty() {
        errors.push(format!("{what} missing active backend identity at kill"));
    }
    if at_backend_rows.iter().any(|row| !row.get("client_addr").is_none_or(|v| v.is_null())) {
        errors.push(format!("{what} backend transport has non-null client address"));
    }
    for phase in ["pre_recovery", "post_recovery"] {
        if witness[phase]["backend"].get("cleanup_absent").and_then(Value::as_bool) != Some(true)
            || !witness[phase]["backend"].get("rows").and_then(Value::as_array).is_some_and(|rows| rows.is_empty())
        {
            errors.push(format!("{what} backend still present after kill/recovery phase {phase}"));
        }
    }
    let at_effect = witness["at_kill"]["db"]["effect"].clone();
    let pre_effect = witness["pre_recovery"]["db"]["effect"].clone();
    let post_effect = witness["post_recovery"]["db"]["effect"].clone();
    if at_effect.get("status").and_then(Value::as_str) != Some("claimed") {
        errors.push(format!("{what} at-kill effect is not claimed"));
    }
    if !stable_effect_eq(&at_effect, &pre_effect) {
        errors.push(format!("{what} post-kill/pre-recovery DB row changed before recovery"));
    }
    if witness["at_kill"]["journal"] != witness["pre_recovery"]["journal"] {
        errors.push(format!("{what} journal changed between kill and recovery"));
    }
    if pre_effect.get("lease_remaining_ms").and_then(Value::as_i64).unwrap_or(0) > -5000 {
        errors.push(format!("{what} expired lease is not at least 5s past expiry"));
    }
    if pre_effect.get("lease_until").is_none_or(|v| v.is_null()) || pre_effect.get("claim_owner").is_none_or(|v| v.is_null()) {
        errors.push(format!("{what} pre-recovery claim/lease missing"));
    }
    if post_effect.get("status").and_then(Value::as_str) != Some("ready")
        || post_effect.get("attempt_no") != pre_effect.get("attempt_no")
        || post_effect.get("fence") != pre_effect.get("fence")
        || !post_effect.get("claim_owner").is_some_and(Value::is_null)
        || !post_effect.get("lease_until").is_some_and(Value::is_null)
        || !post_effect.get("outcome").is_some_and(Value::is_null)
        || !post_effect.get("settled_at").is_some_and(Value::is_null)
        || post_effect.get("replay_policy").and_then(Value::as_str) != Some("replay_safe")
    {
        errors.push(format!("{what} wrong outcome transition for expired replay_safe host_prepare"));
    }
    if post_effect.get("xmin") == pre_effect.get("xmin") {
        errors.push(format!("{what} recovery did not update target effect row"));
    }
    for key in EFFECT_SNAPSHOT_KEYS {
        if matches!(key, "status"|"claim_owner"|"lease_until"|"lease_remaining_ms"|"xmin") { continue; }
        if post_effect.get(key) != pre_effect.get(key) {
            errors.push(format!("{what} recovery changed immutable effect field {key}"));
        }
    }
    let events = string_array(witness["post_recovery"]["journal"].get("event_types").unwrap_or(&Value::Null));
    if events != vec!["effect_prepared", "dispatch_started"] {
        errors.push(format!("{what} journal delta is not empty after recover_once"));
    }
    if witness["post_recovery"]["journal"] != witness["pre_recovery"]["journal"] {
        errors.push(format!("{what} journal changed during expired recover_once"));
    }
    let records = journal_records.iter().filter(|r| r.get("event_type").and_then(Value::as_str) == Some("dispatch_started")).collect::<Vec<_>>();
    if records.len() != 1 {
        errors.push(format!("{what} dispatch_started count {} != 1", records.len()));
    } else {
        let record = records[0];
        if record.get("request_digest") != pre_effect.get("request_digest") {
            errors.push(format!("{what} journal/DB request digest mismatch"));
        }
        if record.get("claim") != Some(&claim_from_effect(&pre_effect)) {
            errors.push(format!("{what} journal/DB claim token mismatch"));
        }
        if record.get("effect_id") != pre_effect.get("effect_id") {
            errors.push(format!("{what} journal/DB effect id mismatch"));
        }
    }
    let event_rows = witness["post_recovery"]["db"]["tables"].get("events").and_then(Value::as_array).cloned().unwrap_or_default();
    let recovery_rows = event_rows.iter().filter(|row| {
        row.get("entity_id").and_then(Value::as_str) == pre_effect.get("effect_id").and_then(Value::as_str)
            && row.get("event_kind").and_then(Value::as_str) == Some("effect_recovered_replay")
    }).collect::<Vec<_>>();
    if recovery_rows.len() != 1
        || recovery_rows[0].get("payload").and_then(|p| p.get("action")).and_then(Value::as_str) != Some("reset_ready")
        || recovery_rows[0].get("payload").and_then(|p| p.get("reason")).and_then(Value::as_str) != Some("lease_expired")
    {
        errors.push(format!("{what} missing exact reset_ready/lease_expired recovery event"));
    }
    if event_rows.iter().any(|row| row.get("entity_id").and_then(Value::as_str) == pre_effect.get("effect_id").and_then(Value::as_str)
        && row.get("event_kind").and_then(Value::as_str) == Some("effect_recovered_unknown"))
    {
        errors.push(format!("{what} unexpected unknown recovery event"));
    }
}

fn validate_observation(obs: &Value, labels: &BTreeMap<String, Value>, base: &Path, receipt: &Value, errors: &mut Vec<String>) {
    exact_keys(obs, &[
        "row_id","lifecycle_id","variant","recipe","kill_point","entry_adapter","effect","park_window","runs",
        "witness","registry","recovery","outcome","bridge","archive","stats","synthetic","injected"
    ], "r5 observation", errors);
    let id = obs.get("row_id").and_then(Value::as_str).unwrap_or("");
    let what = format!("r5 observation {id}");
    let Some(label) = labels.get(id) else {
        errors.push(format!("r5 observation without label {id}"));
        return;
    };
    for key in ["variant","recipe","kill_point","entry_adapter"] {
        if obs.get(key) != label.get(key) {
            errors.push(format!("{what} {key} label mismatch"));
        }
    }
    if label.get("implementation_status").and_then(Value::as_str) != Some("implementable_candidate") {
        errors.push(format!("{what} open/unproven row cannot be closed by this evidence class"));
        return;
    }
    if id != IMPLEMENTABLE_EXPIRED_ROW {
        errors.push(format!("{what} implementable candidate identity mismatch"));
    }
    if id.contains("fair_entry_shared_spine") {
        errors.push(format!("{what} single/shared path evidence presented as fair row"));
    }
    if STRICT_OPEN_ROWS.contains(&id) {
        errors.push(format!("{what} strict/open row cannot be closed by this evidence class"));
    }
    if obs.get("injected").and_then(Value::as_bool) != Some(false) {
        errors.push(format!("{what} synthetic injected evidence"));
    }
    let effect = obs.get("effect").cloned().unwrap_or(Value::Null);
    exact_keys(&effect, &["effect_id","scope_id","kind","replay_policy","lease_class","request_digest","created_after_postmaster_start","rows_exactly_one"], "r5 effect", errors);
    if effect.get("effect_id").and_then(Value::as_str).is_none_or(str::is_empty)
        || !is_hex64(effect.get("request_digest").unwrap_or(&Value::Null))
        || effect.get("kind").and_then(Value::as_str) != Some("host_prepare")
        || effect.get("replay_policy").and_then(Value::as_str) != Some("replay_safe")
        || effect.get("lease_class").and_then(Value::as_str) != Some("resource_fixed_30000ms")
        || effect.get("created_after_postmaster_start").and_then(Value::as_bool) != Some(true)
        || effect.get("rows_exactly_one").and_then(Value::as_bool) != Some(true)
    {
        errors.push(format!("{what} effect identity/kind/policy/lease invalid"));
    }
    let park = obs.get("park_window").cloned().unwrap_or(Value::Null);
    exact_keys(&park, &["name","cooperative_stepping_boundary","dispatch_started","execute_captured_marker_absent","child_had_no_descendants","marker"], "r5 park window", errors);
    if park.get("name").and_then(Value::as_str) != Some("after_dispatch_started_before_execute_captured")
        || park.get("cooperative_stepping_boundary").and_then(Value::as_bool) != Some(true)
        || park.get("execute_captured_marker_absent").and_then(Value::as_bool) != Some(true)
        || park.get("child_had_no_descendants").and_then(Value::as_bool) != Some(true)
    {
        errors.push(format!("{what} park window is not exactly after dispatch_started before execute_captured"));
    }
    let marker = park.get("marker").cloned().unwrap_or(Value::Null);
    if marker.get("emitted_after_begin_prepared").and_then(Value::as_bool) != Some(true)
        || marker.get("effect_id") != effect.get("effect_id")
        || marker.get("journal_seq") != park.get("dispatch_started").and_then(|x| x.get("seq"))
    {
        errors.push(format!("{what} park marker ordering/identity invalid"));
    }
    let runs = obs.get("runs").and_then(Value::as_array).cloned().unwrap_or_default();
    if runs.len() != 2 {
        errors.push(format!("{what} owner process starts {} != 2", runs.len()));
    } else {
        for run in &runs {
            exact_keys(run, &["seq","pid","ppid","argv","executable_sha256","start_time","exit","backend_pids","application_names","env_manifest_sha256"], "r5 run", errors);
            if !is_hex64(run.get("executable_sha256").unwrap_or(&Value::Null)) || !is_hex64(run.get("env_manifest_sha256").unwrap_or(&Value::Null)) {
                errors.push(format!("{what} missing process/build identity"));
            }
        }
        let pid0 = runs[0].get("pid").and_then(Value::as_i64).unwrap_or(0);
        let pid1 = runs[1].get("pid").and_then(Value::as_i64).unwrap_or(0);
        if pid0 <= 0 || pid0 == pid1 {
            errors.push(format!("{what} non-fresh/same owner pid"));
        }
        if runs[0].get("exit").and_then(|x| x.get("signal")).and_then(Value::as_u64) != Some(9) {
            errors.push(format!("{what} first owner exit is not SIGKILL"));
        }
        if runs[1].get("exit").and_then(|x| x.get("code")).and_then(Value::as_u64) != Some(0) {
            errors.push(format!("{what} recovery owner did not exit zero"));
        }
        if marker.get("pid") != runs[0].get("pid") {
            errors.push(format!("{what} park marker pid does not match first run"));
        }
    }
    validate_stats(obs.get("stats").unwrap_or(&Value::Null), errors, &format!("{what} stats"));
    let stats = obs.get("stats").cloned().unwrap_or(Value::Null);
    if stats.get("executed").and_then(Value::as_u64) != Some(0)
        || stats.get("recovery_commands").and_then(Value::as_u64) != Some(1)
        || stats.get("recovery_applied").and_then(Value::as_u64) != Some(1)
        || stats.get("recovered").and_then(Value::as_u64) != Some(1)
    {
        errors.push(format!("{what} stats do not prove exactly one bounded recovery command and zero execution"));
    }
    let recovery = obs.get("recovery").cloned().unwrap_or(Value::Null);
    exact_keys(&recovery, &["entrypoint","schedule","call_count","debt_ids"], "r5 recovery", errors);
    if recovery.get("entrypoint").and_then(Value::as_str) != Some("Pump::recover_once")
        || recovery.get("schedule").and_then(Value::as_str) != Some("exactly_one_bounded_recovery_command_then_process_exit")
        || recovery.get("call_count").and_then(Value::as_u64) != Some(1)
    {
        errors.push(format!("{what} recovery entrypoint/round schedule mismatch"));
    }
    if !recovery.get("debt_ids").and_then(Value::as_array).is_some_and(|ids| ids.iter().any(|x| x == effect.get("effect_id").unwrap_or(&Value::Null))) {
        errors.push(format!("{what} recovery debt does not contain target effect"));
    }
    let outcome = obs.get("outcome").cloned().unwrap_or(Value::Null);
    exact_keys(&outcome, &["handler_execution_count","execute_captured_count","dispatch_finished_count","terminal_success"], "r5 outcome", errors);
    if outcome.get("handler_execution_count").and_then(Value::as_u64) != Some(0)
        || outcome.get("execute_captured_count").and_then(Value::as_u64) != Some(0)
        || outcome.get("dispatch_finished_count").and_then(Value::as_u64) != Some(0)
        || outcome.get("terminal_success").and_then(Value::as_bool) != Some(false)
    {
        errors.push(format!("{what} outcome execution/terminal predicates failed"));
    }
    validate_registry(obs, base, errors, &what);
    let archive = obs.get("archive").cloned().unwrap_or(Value::Null);
    exact_keys(&archive, &["journal_path","journal_sha256","journal_event_types","observer_snapshots_sha256","postgres_log_path","postgres_log_sha256","postmaster","transport"], "r5 archive", errors);
    let rel = archive.get("journal_path").and_then(Value::as_str).unwrap_or("");
    if rel.is_empty() || rel.contains("..") {
        errors.push(format!("{what} journal archive path invalid"));
        return;
    }
    let path = if Path::new(rel).is_absolute() { PathBuf::from(rel) } else { base.join(rel) };
    let events = string_array(archive.get("journal_event_types").unwrap_or(&Value::Null));
    let journal_records = journal_json_records(&path, archive.get("journal_sha256").and_then(Value::as_str).unwrap_or(""), &events, errors, &what);
    if archive.get("postmaster") != receipt.get("postmaster") {
        errors.push(format!("{what} wrong postmaster"));
    }
    let transport = archive.get("transport").cloned().unwrap_or(Value::Null);
    if transport.get("unix_socket_only").and_then(Value::as_bool) != Some(true)
        || transport.get("inet_sessions").and_then(Value::as_u64) != Some(0)
        || transport.get("client_addr_null").and_then(Value::as_bool) != Some(true)
    {
        errors.push(format!("{what} network/non-unix session"));
    }
    let log_rel = archive.get("postgres_log_path").and_then(Value::as_str).unwrap_or("");
    let log_path = if Path::new(log_rel).is_absolute() { PathBuf::from(log_rel) } else { base.join(log_rel) };
    if !log_path.is_file() {
        errors.push(format!("{what} postgres statement log missing"));
    } else {
        let bytes = fs::read(&log_path).unwrap_or_default();
        if support::sha256_file(&log_path) != archive.get("postgres_log_sha256").and_then(Value::as_str).unwrap_or("") {
            errors.push(format!("{what} postgres statement log digest mismatch"));
        }
        if scan_direct_mutations(&bytes) != 0 {
            errors.push(format!("{what} direct UPDATE/fixture mutation evidence present"));
        }
    }
    validate_expired_semantics(obs, &journal_records, errors, &what);
    let bridge = obs.get("bridge").cloned().unwrap_or(Value::Null);
    exact_keys(&bridge, &["journal_claim","db_claim","journal_request_digest","db_request_digest"], "r5 bridge", errors);
    if bridge.get("journal_claim") != bridge.get("db_claim") {
        errors.push(format!("{what} token mismatch"));
    }
    if bridge.get("journal_request_digest") != bridge.get("db_request_digest") {
        errors.push(format!("{what} request digest mismatch"));
    }
}

fn validate_bindings(doc: &DocumentValidationContext, errors: &mut Vec<String>) {
    let bindings = doc.doc.get("bindings").cloned().unwrap_or(Value::Null);
    exact_keys(&bindings, &["format","v","post_run_only","entries","omitted_open_rows"], "r5 bindings", errors);
    if bindings.get("format").and_then(Value::as_str) != Some(BINDINGS_FORMAT)
        || bindings.get("v").and_then(Value::as_u64) != Some(1)
        || bindings.get("post_run_only").and_then(Value::as_bool) != Some(true)
    {
        errors.push("r5 bindings format/post-run marker invalid".to_owned());
    }
    let entries = bindings.get("entries").and_then(Value::as_array).cloned().unwrap_or_default();
    let valid_rows = doc.valid_observation_rows.iter().map(String::as_str).collect::<BTreeSet<_>>();
    let entry_rows = entries.iter().filter_map(|e| e.get("row_id").and_then(Value::as_str)).collect::<BTreeSet<_>>();
    if valid_rows != entry_rows {
        errors.push("r5 bindings entries do not exactly match independently valid observations".to_owned());
    }
    for entry in &entries {
        exact_keys(&entry, &["row_id","basis","observation_sha256","postmaster_identity"], "r5 binding entry", errors);
        let row = entry.get("row_id").and_then(Value::as_str).unwrap_or("");
        if entry.get("basis").and_then(Value::as_str) != Some("l3_lifecycle_observation") {
            errors.push(format!("r5 binding {row} wrong basis"));
        }
        let Some(obs) = doc.observations.iter().find(|o| o.get("row_id").and_then(Value::as_str) == Some(row)) else {
            errors.push(format!("r5 binding {row} has no observation"));
            continue;
        };
        if entry.get("observation_sha256").and_then(Value::as_str) != Some(canonical_sha256(obs).as_str()) {
            errors.push(format!("r5 binding {row} observation digest mismatch"));
        }
        if entry.get("postmaster_identity") != doc.doc.get("receipt").and_then(|r| r.get("postmaster")).and_then(|p| p.get("identity")) {
            errors.push(format!("r5 binding {row} wrong postmaster"));
        }
    }
    let omitted = bindings.get("omitted_open_rows").and_then(Value::as_array).cloned().unwrap_or_default();
    let omitted_rows = omitted.iter().filter_map(|row| row.get("row_id").and_then(Value::as_str)).collect::<BTreeSet<_>>();
    for (id, label) in &doc.labels {
        if id != IMPLEMENTABLE_EXPIRED_ROW && !omitted_rows.contains(id.as_str()) {
            errors.push(format!("r5 open row {id} missing explicit omission"));
        }
        if id != IMPLEMENTABLE_EXPIRED_ROW && entry_rows.contains(id.as_str()) {
            errors.push(format!("r5 bindings for open/failed row {id}"));
        }
        if id != IMPLEMENTABLE_EXPIRED_ROW && label.get("implementation_status").and_then(Value::as_str) == Some("implementable_candidate") {
            errors.push(format!("r5 label implementation status inconsistent for {id}"));
        }
    }
}

struct DocumentValidationContext<'a> {
    doc: &'a Value,
    labels: BTreeMap<String, Value>,
    observations: Vec<Value>,
    valid_observation_rows: Vec<String>,
}

pub fn validate_lifecycle_document(doc: &Value, base: &Path, allow_synthetic_fixture: bool) -> Vec<String> {
    let mut errors = Vec::new();
    exact_keys(doc, &["format","v","synthetic","receipt","observations","bindings"], "r5 lifecycle document", &mut errors);
    if doc.get("format").and_then(Value::as_str) != Some(EVIDENCE_FORMAT) {
        errors.push("r5 evidence format mismatch".to_owned());
    }
    if doc.get("v").and_then(Value::as_u64) != Some(2) {
        errors.push("r5 evidence version mismatch".to_owned());
    }
    let synthetic = doc.get("synthetic").and_then(Value::as_bool) == Some(true);
    if synthetic && !allow_synthetic_fixture {
        errors.push("r5 synthetic injected evidence forbidden outside negative fixture".to_owned());
    }
    let receipt = doc.get("receipt").cloned().unwrap_or(Value::Null);
    validate_receipt(&receipt, allow_synthetic_fixture, &mut errors);
    let labels = match load_labels() {
        Ok((_, labels)) => labels,
        Err(mut e) => {
            errors.append(&mut e);
            BTreeMap::new()
        }
    };
    let observations = doc.get("observations").and_then(Value::as_array).cloned().unwrap_or_default();
    let mut seen = BTreeSet::new();
    let mut valid_rows = Vec::new();
    for obs in &observations {
        let id = obs.get("row_id").and_then(Value::as_str).unwrap_or("").to_owned();
        if !seen.insert(id.clone()) {
            errors.push(format!("r5 duplicate observation {id}"));
        }
        let before = errors.len();
        validate_observation(obs, &labels, base, &receipt, &mut errors);
        if errors.len() == before {
            valid_rows.push(id);
        }
    }
    let context = DocumentValidationContext { doc, labels, observations, valid_observation_rows: valid_rows };
    validate_bindings(&context, &mut errors);
    errors
}

// ---- synthetic fixtures used only by the negative-fixture machine ----

pub fn fixture_stats() -> Value {
    json!({
        "rounds":0,"claimed":0,"executed":0,"settled":0,"reconciled":0,"recovered":1,
        "skipped":0,"idle":true,"last_reply":null,"scope_visits":0,"new_opportunities":0,
        "claim_conflicts":0,"prepared_attempts":0,"orphan_blocked":0,"recovery_commands":1,
        "recovery_applied":1,"recovery_has_more":false,"manual_debt_ids":[],"pending_work":false,"stop_reason":null
    })
}

fn fixture_claim() -> Value {
    json!({"attempt":1,"fence":1,"owner":"r5-owner-1"})
}

pub fn write_fixture_journal(path: &Path) {
    let mut journal = HostJournal::open(path).expect("r5 fixture journal open");
    let digest = "0".repeat(64);
    let claim_json = fixture_claim();
    let claim = PythonValue::parse_utf8(&serde_json::to_vec(&claim_json).unwrap(), PythonPolicy::default()).unwrap();
    let prepared_payload = json!({"kind":"host_prepare","request":{"install_id":"install-1","reservation":"res-1"},"claim":claim_json});
    let prepared_payload = PythonValue::parse_utf8(&serde_json::to_vec(&prepared_payload).unwrap(), PythonPolicy::default()).unwrap();
    journal.append("effect_prepared", "effect-1", &digest, &prepared_payload, None, Some(&claim)).expect("r5 fixture prepared append");
    let started_payload = json!({"kind":"host_prepare","request":{"install_id":"install-1","reservation":"res-1"},"claim":fixture_claim()});
    let started_payload = PythonValue::parse_utf8(&serde_json::to_vec(&started_payload).unwrap(), PythonPolicy::default()).unwrap();
    journal.append("dispatch_started", "effect-1", &digest, &started_payload, None, Some(&claim)).expect("r5 fixture started append");
    journal.close().expect("r5 fixture journal close");
}

fn fixture_effect(status: &str, claim: bool, xmin: &str, lease_remaining: i64) -> Value {
    json!({
        "effect_id":"effect-1","scope_id":"scope-1","kind":"host_prepare","status":status,
        "replay_policy":"replay_safe","attempt_no":1,"fence":1,
        "claim_owner":if claim { Value::String("r5-owner-1".into()) } else { Value::Null },
        "lease_until":if claim { Value::String("2000-01-01T00:00:30+00:00".into()) } else { Value::Null },
        "lease_remaining_ms":lease_remaining,"outcome":null,"settled_at":null,
        "request_digest":"0".repeat(64),"request":{"install_id":"install-1","reservation":"res-1"},"xmin":xmin
    })
}

fn fixture_install() -> Value {
    json!({
        "install_id":"install-1","identity":"c2.r5.host.expired_orphan","version":"1",
        "manifest_digest":"1".repeat(64),"artifact_digest":"2".repeat(64),"adapter_digest":"3".repeat(64),"state":"preparing"
    })
}

fn fixture_db(status: &str, claim: bool, xmin: &str, lease_remaining: i64, recovered: bool) -> Value {
    let mut events = Vec::new();
    if recovered {
        events.push(json!({"entity_id":"effect-1","event_kind":"effect_recovered_replay","payload":{"action":"reset_ready","reason":"lease_expired"}}));
    }
    let mut tables = serde_json::Map::new();
    for table in TABLE_KEYS { tables.insert(table.into(), json!([])); }
    tables.insert("effects".into(), json!([{"effect_id":"effect-1"}]));
    tables.insert("events".into(), json!(events));
    json!({"effect":fixture_effect(status,claim,xmin,lease_remaining),"install":fixture_install(),"tables":tables,"captured_by":"admin_readonly"})
}

fn fixture_snapshot(status: &str, claim: bool, xmin: &str, lease_remaining: i64, recovered: bool, journal_sha: &str) -> Value {
    json!({
        "db":fixture_db(status,claim,xmin,lease_remaining,recovered),
        "journal":{"event_types":["effect_prepared","dispatch_started"],"sha256":journal_sha},
        "backend":{"rows":[],"cleanup_absent":true}
    })
}

fn fixture_registry(base: &Path) -> Value {
    let install = fixture_install();
    let entry = json!({
        "adapter_digest":install["adapter_digest"],"adapter_id":"fixture-adapter","argv":["/bin/launcher","/bin/artifact"],
        "artifact_digest":install["artifact_digest"],"cwd":"/tmp","entry_kind":"ApprovedPlugin","environment_allowlist":[],
        "identity":install["identity"],"language":"rust","manifest_digest":install["manifest_digest"],"protocol":2,
        "stderr_limit":16384,"stdout_limit":65536,"timeout_cap_ms":5000,"timeout_ms":5000,"tools":[],
        "version":install["version"],"workspace_root":"/tmp"
    });
    let doc = json!({"entries":[{"entry":entry,"execution":{"declaration":null,"runtime_digest":"4".repeat(64)}}],"revision":"fixture-revision","v":1});
    let path = base.join("registry.raw.json");
    support::write_private_new(&path, &canonical_bytes(&doc)).expect("write fixture registry");
    json!({"raw_path":path.to_string_lossy(),"raw_sha256":support::sha256_file(&path),"revision":"fixture-revision","origin":"Bootstrap","declared_input":true,"install_row":install})
}

fn fixture_run(seq: u64, pid: u64, exit: Value) -> Value {
    json!({"seq":seq,"pid":pid,"ppid":99,"argv":["fixture-binary","r5_owner_child"],"executable_sha256":"5".repeat(64),"start_time":"2000-01-01T00:00:00Z","exit":exit,"backend_pids":[100+pid],"application_names":[format!("r5-child-{seq}")],"env_manifest_sha256":"6".repeat(64)})
}

fn fixture_receipt() -> Value {
    let manifest = json!({"algorithm":"sha256-canonical-path-content-v1","exclude":["owner_residual_r5_bindings.json","target","prompt-exports"],"entries":[]});
    let digest = canonical_sha256(&manifest);
    json!({
        "lifecycle_count":1,"replaces":[OLD_L3_RECEIPT_SHA256,OLD_L3_LIFECYCLE_SHA256],"replacement_evidence_dir":"fixture-evidence",
        "disclosure":{"additive_rows":true,"fair_rows_open":true,"strict_noio_open":true,"prepared_missing_open":true,"registry_declared_input":true,"owner_child_topology":"compiled integration-test owner child; not production outer-host topology","begin_prepared_boundary":"cooperative gate-fake stepping boundary using unchanged begin_prepared_inner"},
        "tree_digest":digest,"tree_manifest":manifest,"owner_process_starts":2,
        "postmaster":{"pid":777,"identity":"synthetic-postmaster","start_time":"2000-01-01T00:00:00Z","server_version":"PostgreSQL 18"},
        "network":{"unix_socket_only":true,"inet_sessions":0,"listen_addresses":""},
        "build":{"binary_sha256":"5".repeat(64),"cargo_invocation":"fixture","features":["gate-fake"],"profile":"debug","rustc_version":"fixture","cargo_lock_sha256":"7".repeat(64),"owner_rs_sha256":"8".repeat(64),"tree_digest_before_equals_after":true},
        "statement_log":{"path":"postgres.log","sha256":"9".repeat(64),"direct_update_or_fixture_mutation_count":0,"scan_complete":true}
    })
}

pub fn synthetic_valid_document(base: &Path) -> Value {
    let journal = base.join("journal-host.jsonl");
    write_fixture_journal(&journal);
    let sha = support::sha256_file(&journal);
    let log = base.join("postgres.log");
    support::write_private_new(&log, b"SELECT v24.command_recover($1,$2,$3)\n").expect("write fixture postgres log");
    let registry = fixture_registry(base);
    let mut at = fixture_snapshot("claimed", true, "10", 1000, false, &sha);
    at["backend"] = json!({"rows":[{"pid":1101,"application_name":"r5-child-1","client_addr":null}],"cleanup_absent":false});
    let mut pre = fixture_snapshot("claimed", true, "10", -6000, false, &sha);
    // lease_remaining changes with time; every persisted field, including xmin, remains equal.
    let post = fixture_snapshot("ready", false, "11", -6000, true, &sha);
    let claim = fixture_claim();
    let obs = json!({
        "row_id":IMPLEMENTABLE_EXPIRED_ROW,"lifecycle_id":"r5-synthetic","variant":"expired_orphan",
        "recipe":"reconcile_orphan_expired_orphan","kill_point":"KP_DISPATCH","entry_adapter":"single_entry_shared_spine",
        "effect":{"effect_id":"effect-1","scope_id":"scope-1","kind":"host_prepare","replay_policy":"replay_safe","lease_class":"resource_fixed_30000ms","request_digest":"0".repeat(64),"created_after_postmaster_start":true,"rows_exactly_one":true},
        "park_window":{"name":"after_dispatch_started_before_execute_captured","cooperative_stepping_boundary":true,"dispatch_started":{"seq":2,"attempt":1,"fence":1,"journal_tail_offset":2,"journal_file_size":2},"execute_captured_marker_absent":true,"child_had_no_descendants":true,"marker":{"pid":1001,"effect_id":"effect-1","attempt":1,"fence":1,"journal_seq":2,"emitted_after_begin_prepared":true}},
        "runs":[fixture_run(1,1001,json!({"signal":9})),fixture_run(2,2001,json!({"code":0}))],
        "witness":{"at_kill":at,"pre_recovery":pre,"post_recovery":post},
        "registry":registry,
        "recovery":{"entrypoint":"Pump::recover_once","schedule":"exactly_one_bounded_recovery_command_then_process_exit","call_count":1,"debt_ids":["effect-1"]},
        "outcome":{"handler_execution_count":0,"execute_captured_count":0,"dispatch_finished_count":0,"terminal_success":false},
        "bridge":{"journal_claim":claim,"db_claim":claim,"journal_request_digest":"0".repeat(64),"db_request_digest":"0".repeat(64)},
        "archive":{"journal_path":journal.to_string_lossy(),"journal_sha256":sha,"journal_event_types":["effect_prepared","dispatch_started"],"observer_snapshots_sha256":"1".repeat(64),"postgres_log_path":log.to_string_lossy(),"postgres_log_sha256":support::sha256_file(&log),"postmaster":{"pid":777,"identity":"synthetic-postmaster","start_time":"2000-01-01T00:00:00Z","server_version":"PostgreSQL 18"},"transport":{"unix_socket_only":true,"inet_sessions":0,"client_addr_null":true}},
        "stats":fixture_stats(),"synthetic":true,"injected":false
    });
    pre["db"]["effect"]["lease_remaining_ms"] = json!(-6000);
    let observation_sha = canonical_sha256(&obs);
    let omitted = [
        "C2.RECONCILE-ORPHAN.single_entry_shared_spine.live_orphan",
        "C2.RECONCILE-ORPHAN.single_entry_shared_spine.manual_orphan",
        "C2.RECONCILE-ORPHAN.single_entry_shared_spine.terminal_no_outcome",
        "C2.RECONCILE-ORPHAN.single_entry_shared_spine.corrupt_claim",
        "C2.RECONCILE-ORPHAN.fair_entry_shared_spine.live_orphan",
        "C2.RECONCILE-ORPHAN.fair_entry_shared_spine.expired_orphan",
        "C2.RECONCILE-ORPHAN.fair_entry_shared_spine.manual_orphan",
        "C2.RECONCILE-ORPHAN.fair_entry_shared_spine.terminal_no_outcome",
        "C2.RECONCILE-ORPHAN.fair_entry_shared_spine.corrupt_claim",
        "C2.RESUME.single_entry_shared_spine.prepared_missing",
        "C2.RESUME.fair_entry_shared_spine.prepared_missing",
        "C2.NOIO.single_entry_shared_spine.SIGKILL_no_memory_proof",
        "C2.NOIO.fair_entry_shared_spine.SIGKILL_no_memory_proof",
    ].iter().map(|id| json!({"row_id":id,"reason":"open per pinned label"})).collect::<Vec<_>>();
    json!({
        "format":EVIDENCE_FORMAT,"v":2,"synthetic":true,
        "receipt":fixture_receipt(),
        "observations":[obs],
        "bindings":{"format":BINDINGS_FORMAT,"v":1,"post_run_only":true,"entries":[{"row_id":IMPLEMENTABLE_EXPIRED_ROW,"basis":"l3_lifecycle_observation","observation_sha256":observation_sha,"postmaster_identity":"synthetic-postmaster"}],"omitted_open_rows":omitted}
    })
}

pub fn validate_current_postrun_bindings() -> Value {
    let path = harness_root().join("owner_residual_r5_bindings.json");
    if !path.exists() {
        return json!({"present":false,"valid":false,"rows_closed":0,"open_reason":"missing post-run bindings; all R5 rows remain open"});
    }
    match read_json(&path) {
        Ok(doc) => {
            let base = path.parent().unwrap_or_else(|| Path::new("."));
            let errors = validate_lifecycle_document(&doc, base, false);
            let rows_closed = if errors.is_empty() {
                doc.get("bindings").and_then(|b| b.get("entries")).and_then(Value::as_array).map_or(0, Vec::len)
            } else { 0 };
            json!({"present":true,"valid":errors.is_empty(),"errors":errors,"rows_closed":rows_closed})
        }
        Err(error) => json!({"present":true,"valid":false,"errors":[error],"rows_closed":0}),
    }
}
