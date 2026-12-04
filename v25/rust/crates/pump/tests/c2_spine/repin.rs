use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Path, PathBuf};

use serde_json::{Value, json};

use crate::support;

pub const REPIN_AUTHORIZATION_SHA256: &str =
    "b6098161bdddd48de31c0598e56f921774ae7819357ca8176da78329775f96d8";
pub const OWNER_RS_PATH: &str = "v25/rust/crates/pump/src/dispatch/owner.rs";
pub const OWNER_RS_W18_SHA256: &str =
    "e2f1c41d787f3b925bdbf22ef5436e1fb85463e9b7dc064eb1c79f6013f3263a";
pub const OWNER_RS_W19_SHA256: &str =
    "9f7e5ff94fe65ca915702acfd098a7ee775c405be5dd7618db43ec1f9b19b0d3";
pub const OWNER_RS_FINAL_SHA256: &str =
    "e61eab0001d746df8b9e2844e48635a7c624c6040a77f55136e40ed388826093";
const LEDGER_FORMAT: &str = "v25-m1-c2-w21-repin-ledger";
const AUTHORIZATION_NEEDLE: &str = "authorization, not evidence";

#[derive(Clone, Debug)]
pub struct MaskRule {
    pub array: String,
    pub select_path: String,
    pub fields: BTreeSet<String>,
}

impl MaskRule {
    pub fn from_value(value: &Value) -> Result<Self, String> {
        let array = value
            .get("array")
            .and_then(Value::as_str)
            .ok_or("mask rule missing array")?;
        let fields = value
            .get("fields")
            .and_then(Value::as_array)
            .ok_or("mask rule missing fields")?
            .iter()
            .filter_map(Value::as_str)
            .map(str::to_owned)
            .collect::<BTreeSet<_>>();
        let select_path = value
            .get("select")
            .and_then(|select| select.get("path"))
            .and_then(Value::as_str)
            .ok_or("mask rule missing select.path")?;
        if array.is_empty()
            || !array.starts_with('/')
            || array.contains('*')
            || array.split('/').any(|part| part.is_empty() && part != "")
        {
            return Err("mask rule array invalid/wildcard".to_owned());
        }
        if select_path != OWNER_RS_PATH || select_path.contains('*') {
            return Err("mask rule select.path invalid/wildcard".to_owned());
        }
        if fields.is_empty()
            || fields
                .iter()
                .any(|field| field.contains('*') || field.is_empty())
            || !fields
                .iter()
                .all(|field| field == "sha256" || field == "bytes")
        {
            return Err("mask rule fields invalid/empty/wildcard".to_owned());
        }
        Ok(Self {
            array: array.to_owned(),
            select_path: select_path.to_owned(),
            fields,
        })
    }
}

fn mask_path<'a>(mut value: &'a Value, array: &str) -> Option<&'a Vec<Value>> {
    for part in array.trim_start_matches('/').split('/') {
        value = value.get(part)?;
    }
    value.as_array()
}

pub fn masked_digest(value: &Value, rules: &[MaskRule]) -> Result<String, String> {
    let mut masked = value.clone();
    for rule in rules {
        let array = rule.array.clone();
        let mut cursor = &mut masked;
        for part in array.trim_start_matches('/').split('/') {
            cursor = cursor
                .get_mut(part)
                .ok_or_else(|| format!("mask array {array} missing"))?;
        }
        let rows = cursor
            .as_array_mut()
            .ok_or_else(|| format!("mask array {array} is not an array"))?;
        let mut matches = 0usize;
        for row in rows {
            if row.get("path").and_then(Value::as_str) == Some(rule.select_path.as_str()) {
                matches += 1;
                let object = row
                    .as_object_mut()
                    .ok_or_else(|| format!("mask selected row in {array} is not object"))?;
                for field in &rule.fields {
                    if !object.contains_key(field) {
                        return Err(format!("mask selected row missing field {field}"));
                    }
                    object.insert(field.clone(), json!("<masked>"));
                }
            }
        }
        if matches != 1 {
            return Err(format!(
                "mask array {array} selected {matches} owner.rs entries"
            ));
        }
    }
    Ok(support::sha256_hex(&support::canonical_json_bytes(&masked)))
}

struct BindingFacts {
    pin_values: BTreeSet<String>,
    artifact_paths: BTreeMap<String, String>,
    active_rows: BTreeSet<String>,
}

fn harness_root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/c2_spine")
}

fn read_json(path: &Path) -> Result<Value, String> {
    let raw = fs::read(path).map_err(|error| format!("read {}: {error}", path.display()))?;
    serde_json::from_slice(&raw).map_err(|error| format!("parse {}: {error}", path.display()))
}

fn collect_binding_facts() -> Result<BindingFacts, Vec<String>> {
    let mut errors = Vec::new();
    let mut pin_values = BTreeSet::new();
    let mut artifact_paths = BTreeMap::<String, String>::new();
    let mut active_rows = BTreeSet::new();
    let first_path = harness_root().join("owner_ruling_bindings.json");
    let residual_path = harness_root().join("owner_residual_bindings.json");
    let first = read_json(&first_path).map_err(|error| vec![error])?;
    let residual = read_json(&residual_path).map_err(|error| vec![error])?;

    for binding in first
        .get("bindings")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default()
    {
        if let Some(row) = binding
            .get("row")
            .and_then(|row| row.get("id"))
            .and_then(Value::as_str)
        {
            active_rows.insert(row.to_owned());
        }
        if let Some(pins) = binding.get("source_pins").and_then(Value::as_object) {
            for value in pins.values().filter_map(Value::as_str) {
                pin_values.insert(value.to_owned());
            }
        }
        for artifact in binding
            .get("artifacts")
            .and_then(Value::as_array)
            .cloned()
            .unwrap_or_default()
        {
            if let Some(sha) = artifact.get("sha256").and_then(Value::as_str) {
                pin_values.insert(sha.to_owned());
            }
            if let (Some(id), Some(path)) = (
                artifact.get("id").and_then(Value::as_str),
                artifact.get("path").and_then(Value::as_str),
            ) {
                artifact_paths.insert(id.to_owned(), path.to_owned());
            }
        }
    }
    for binding in residual
        .get("entries")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default()
    {
        if let Some(row) = binding.get("row_id").and_then(Value::as_str) {
            active_rows.insert(row.to_owned());
        }
        for pin in binding
            .get("source_pins")
            .and_then(Value::as_array)
            .cloned()
            .unwrap_or_default()
        {
            if let Some(sha) = pin.get("sha256").and_then(Value::as_str) {
                pin_values.insert(sha.to_owned());
            }
        }
        for artifact in binding
            .get("artifacts")
            .and_then(Value::as_array)
            .cloned()
            .unwrap_or_default()
        {
            if let Some(sha) = artifact.get("sha256").and_then(Value::as_str) {
                pin_values.insert(sha.to_owned());
            }
            if let (Some(id), Some(path)) = (
                artifact.get("id").and_then(Value::as_str),
                artifact.get("path").and_then(Value::as_str),
            ) {
                artifact_paths.insert(id.to_owned(), path.to_owned());
            }
        }
    }
    if pin_values.is_empty() {
        errors.push("repin binding pin inventory empty".to_owned());
    }
    if errors.is_empty() {
        Ok(BindingFacts {
            pin_values,
            artifact_paths,
            active_rows,
        })
    } else {
        Err(errors)
    }
}

fn hex64(text: &str) -> bool {
    text.len() == 64 && text.chars().all(|c| c.is_ascii_hexdigit())
}

fn validate_document(
    document: &Value,
    authorization_sha256: &str,
    live_owner_sha256: &str,
    pin_values: &BTreeSet<String>,
    active_rows: &BTreeSet<String>,
    artifact_masked_digest: &mut dyn FnMut(&str, &[MaskRule]) -> Result<String, String>,
) -> Vec<String> {
    let mut errors = Vec::new();
    let top_keys = document
        .as_object()
        .map(|object| object.keys().cloned().collect::<BTreeSet<_>>())
        .unwrap_or_default();
    let want_keys = [
        "format",
        "v",
        "authorization_sha256",
        "source_change",
        "unchanged_pin_values",
        "changes",
        "invalidated",
    ]
    .into_iter()
    .map(str::to_owned)
    .collect::<BTreeSet<_>>();
    if top_keys != want_keys {
        errors.push("repin ledger top-level keys mismatch".to_owned());
    }
    if document.get("format").and_then(Value::as_str) != Some(LEDGER_FORMAT) {
        errors.push("repin ledger format mismatch".to_owned());
    }
    if document.get("v").and_then(Value::as_u64) != Some(1) {
        errors.push("repin ledger version mismatch".to_owned());
    }
    if document.get("authorization_sha256").and_then(Value::as_str) != Some(authorization_sha256) {
        errors.push("repin authorization hash mismatch".to_owned());
    }
    let source = document
        .get("source_change")
        .cloned()
        .unwrap_or(Value::Null);
    if source.get("path").and_then(Value::as_str) != Some(OWNER_RS_PATH) {
        errors.push("repin source path mismatch".to_owned());
    }
    if source.get("new_sha256").and_then(Value::as_str) != Some(live_owner_sha256) {
        errors.push("repin source new hash does not match live owner.rs".to_owned());
    }
    if source.get("diff_sha256").and_then(Value::as_str) != Some("unverified") {
        errors.push("repin source diff is not recorded as unverified".to_owned());
    }
    let mut old_pin_values = BTreeSet::from([
        OWNER_RS_W18_SHA256.to_owned(),
        OWNER_RS_W19_SHA256.to_owned(),
    ]);
    if let Some(old) = source.get("old_sha256").and_then(Value::as_str) {
        old_pin_values.insert(old.to_owned());
    }
    for old in source
        .get("intermediate_sha256s")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default()
        .iter()
        .filter_map(Value::as_str)
    {
        old_pin_values.insert(old.to_owned());
    }

    let unchanged = document
        .get("unchanged_pin_values")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default()
        .iter()
        .filter_map(Value::as_str)
        .map(str::to_owned)
        .collect::<BTreeSet<_>>();
    if unchanged.iter().any(|value| !hex64(value)) {
        errors.push("repin unchanged pin value is not hex64".to_owned());
    }

    let mut new_values = BTreeSet::from([live_owner_sha256.to_owned()]);
    let mut change_old_values = BTreeSet::new();
    let changes = document
        .get("changes")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    for change in &changes {
        let class = change.get("class").and_then(Value::as_str).unwrap_or("");
        if class != "metadata_only" {
            errors.push(format!("repin unknown class {class}"));
            continue;
        }
        if change.get("kind").and_then(Value::as_str) != Some("artifact") {
            errors.push("repin change kind is not artifact".to_owned());
        }
        let artifact_id = change
            .get("artifact_id")
            .and_then(Value::as_str)
            .unwrap_or("");
        let old = change
            .get("old_sha256")
            .and_then(Value::as_str)
            .unwrap_or("");
        let new = change
            .get("new_sha256")
            .and_then(Value::as_str)
            .unwrap_or("");
        if !hex64(old) || !hex64(new) {
            errors.push(format!("repin artifact {artifact_id} old/new sha invalid"));
            continue;
        }
        change_old_values.insert(old.to_owned());
        new_values.insert(new.to_owned());
        let mask_values = change
            .get("mask")
            .and_then(Value::as_array)
            .cloned()
            .unwrap_or_default();
        if mask_values.is_empty() {
            errors.push(format!("repin artifact {artifact_id} mask empty"));
            continue;
        }
        let mut rules = Vec::new();
        for mask in &mask_values {
            match MaskRule::from_value(mask) {
                Ok(rule) => rules.push(rule),
                Err(error) => errors.push(format!("repin artifact {artifact_id} {error}")),
            }
        }
        if !rules.is_empty() && errors.is_empty() {
            match artifact_masked_digest(artifact_id, &rules) {
                Ok(actual) => {
                    let expected = change
                        .get("masked_digest_old")
                        .and_then(Value::as_str)
                        .unwrap_or("");
                    if actual != expected {
                        errors.push(format!(
                            "repin artifact {artifact_id} masked digest mismatch"
                        ));
                    }
                }
                Err(error) => errors.push(format!(
                    "repin artifact {artifact_id} masked digest error: {error}"
                )),
            }
        }
    }

    for pin in pin_values {
        if old_pin_values.contains(pin) || change_old_values.contains(pin) {
            errors.push(format!("repin lingering old pin value {pin}"));
        }
        if !unchanged.contains(pin) && !new_values.contains(pin) {
            errors.push(format!("repin pin value unexplained {pin}"));
        }
    }
    for change in &changes {
        let new = change
            .get("new_sha256")
            .and_then(Value::as_str)
            .unwrap_or("");
        if hex64(new) && !pin_values.contains(new) {
            errors.push(format!("repin new sha matches no pin site {new}"));
        }
    }

    let active_invalidated = document
        .get("invalidated")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default()
        .iter()
        .filter_map(|row| row.get("row_id").and_then(Value::as_str))
        .filter(|row_id| active_rows.contains(*row_id))
        .map(str::to_owned)
        .collect::<Vec<_>>();
    for row_id in active_invalidated {
        errors.push(format!("repin invalidated row still active {row_id}"));
    }
    errors
}

pub struct RepinValidationContext<'a> {
    pub artifact_root: &'a Path,
}

pub fn validate_repin_ledger(context: &RepinValidationContext<'_>) -> Result<Value, Vec<String>> {
    let mut errors = Vec::new();
    let authorization_path = harness_root().join("repin_authorization.txt");
    let authorization_bytes = fs::read(&authorization_path)
        .map_err(|error| vec![format!("repin authorization read failed: {error}")])?;
    let authorization_sha256 = support::sha256_hex(&authorization_bytes);
    if authorization_sha256 != REPIN_AUTHORIZATION_SHA256 {
        errors.push(format!(
            "repin authorization sha256 mismatch: {authorization_sha256}"
        ));
    }
    let authorization_text = String::from_utf8_lossy(&authorization_bytes);
    if !authorization_text.contains(AUTHORIZATION_NEEDLE) {
        errors.push("repin authorization missing authorization-not-evidence needle".to_owned());
    }
    let owner_sha256 = support::sha256_file(&support::repo_root().join(OWNER_RS_PATH));
    if owner_sha256 != OWNER_RS_FINAL_SHA256 {
        errors.push(format!(
            "repin final owner.rs hash mismatch: {owner_sha256}"
        ));
    }
    let ledger_path = harness_root().join("repin_ledger.json");
    let ledger_bytes = fs::read(&ledger_path)
        .map_err(|error| vec![format!("repin ledger read failed: {error}")])?;
    let ledger_sha256 = support::sha256_hex(&ledger_bytes);
    let document: Value = serde_json::from_slice(&ledger_bytes)
        .map_err(|error| vec![format!("repin ledger json invalid: {error}")])?;
    let facts = collect_binding_facts()?;
    let artifact_paths = facts.artifact_paths.clone();
    errors.extend(validate_document(
        &document,
        REPIN_AUTHORIZATION_SHA256,
        OWNER_RS_FINAL_SHA256,
        &facts.pin_values,
        &facts.active_rows,
        &mut |artifact_id, rules| {
            let artifact_path = artifact_paths
                .get(artifact_id)
                .ok_or_else(|| format!("artifact id {artifact_id} has no binding path"))?;
            let path = context.artifact_root.join(artifact_path);
            let metadata = fs::symlink_metadata(&path)
                .map_err(|error| format!("artifact {artifact_id} missing: {error}"))?;
            if metadata.file_type().is_symlink() || !metadata.is_file() {
                return Err(format!("artifact {artifact_id} is not regular non-symlink"));
            }
            let bytes = fs::read(&path).map_err(|error| format!("artifact read: {error}"))?;
            let value: Value = serde_json::from_slice(&bytes)
                .map_err(|error| format!("artifact json: {error}"))?;
            masked_digest(&value, rules)
        },
    ));
    if errors.is_empty() {
        Ok(json!({
            "format":"v25-m1-c2-w21-repin-validation",
            "v":1,
            "authorization_sha256":REPIN_AUTHORIZATION_SHA256,
            "ledger_sha256":ledger_sha256,
            "owner_rs_sha256":owner_sha256,
            "pin_values":facts.pin_values.len(),
            "metadata_only_changes":document.get("changes").and_then(Value::as_array).map(Vec::len).unwrap_or(0),
            "invalidated_rows":document.get("invalidated").and_then(Value::as_array).map(Vec::len).unwrap_or(0),
            "source_diff":"unverified",
        }))
    } else {
        Err(errors)
    }
}

fn push_check(results: &mut Vec<Value>, name: &str, pass: bool, details: Value) {
    results.push(json!({"name":name,"pass":pass,"details":details}));
}

pub fn negative_self_test() -> Value {
    let mut results = Vec::new();
    let owner_entry = json!({"path":OWNER_RS_PATH,"sha256":"a".repeat(64),"bytes":10});
    let synthetic = json!({
        "source_files":[owner_entry,{"path":"other.rs","sha256":"b".repeat(64),"bytes":20}],
        "stable":true
    });
    let rule = MaskRule {
        array: "/source_files".to_owned(),
        select_path: OWNER_RS_PATH.to_owned(),
        fields: BTreeSet::from(["sha256".to_owned(), "bytes".to_owned()]),
    };
    let digest = masked_digest(&synthetic, &[rule.clone()]).expect("positive mask digest");
    let mut changed = synthetic.clone();
    changed["source_files"][0]["sha256"] = json!("c".repeat(64));
    changed["source_files"][0]["bytes"] = json!(11);
    let same = masked_digest(&changed, &[rule.clone()]).expect("masked owner digest");
    push_check(
        &mut results,
        "mask_owner_sha_bytes_equal",
        same == digest,
        json!({"old":digest,"new":same}),
    );
    let mut changed = synthetic.clone();
    changed["stable"] = json!(false);
    let other = masked_digest(&changed, &[rule.clone()]).expect("unmasked field digest");
    push_check(
        &mut results,
        "mask_unmasked_field_detected",
        other != digest,
        json!({"old":digest,"new":other}),
    );
    let mut changed = synthetic.clone();
    changed["source_files"][1]["sha256"] = json!("d".repeat(64));
    let other_file = masked_digest(&changed, &[rule.clone()]).expect("other file digest");
    push_check(
        &mut results,
        "mask_other_file_detected",
        other_file != digest,
        json!({"old":digest,"new":other_file}),
    );
    let mut changed = synthetic.clone();
    changed["source_files"][0]["path"] = json!("v25/rust/crates/pump/src/dispatch/other.rs");
    push_check(
        &mut results,
        "mask_path_mutation_rejected",
        masked_digest(&changed, &[rule.clone()]).is_err(),
        json!(null),
    );
    let wildcard = json!({"array":"/source_files","select":{"path":"*"},"fields":["sha256"]});
    push_check(
        &mut results,
        "mask_wildcard_rejected",
        MaskRule::from_value(&wildcard).is_err(),
        json!(null),
    );
    let empty_fields = json!({"array":"/source_files","select":{"path":OWNER_RS_PATH},"fields":[]});
    push_check(
        &mut results,
        "mask_empty_fields_rejected",
        MaskRule::from_value(&empty_fields).is_err(),
        json!(null),
    );

    let artifact_new = "c".repeat(64);
    let artifact_old = "b".repeat(64);
    let unchanged_value = "a".repeat(64);
    let digest_old = "e".repeat(64);
    let valid = json!({
        "format":LEDGER_FORMAT,
        "v":1,
        "authorization_sha256":REPIN_AUTHORIZATION_SHA256,
        "source_change":{
            "path":OWNER_RS_PATH,
            "old_sha256":OWNER_RS_W18_SHA256,
            "new_sha256":OWNER_RS_FINAL_SHA256,
            "diff_sha256":"unverified",
            "changed_items":["read_run_pins","fair_settle_response_accepted"],
            "intermediate_sha256s":[OWNER_RS_W19_SHA256]
        },
        "unchanged_pin_values":[unchanged_value.clone()],
        "changes":[{
            "old_sha256":artifact_old.clone(),
            "new_sha256":artifact_new.clone(),
            "kind":"artifact",
            "artifact_id":"synthetic",
            "class":"metadata_only",
            "mask":[{"array":"/source_files","select":{"path":OWNER_RS_PATH},"fields":["sha256","bytes"]}],
            "masked_digest_old":digest_old.clone()
        }],
        "invalidated":[{"binding_file":"owner_ruling_bindings.json","row_id":"C2.X.invalid","reason":"test"}]
    });
    let pin_values = BTreeSet::from([
        unchanged_value.clone(),
        artifact_new.clone(),
        OWNER_RS_FINAL_SHA256.to_owned(),
    ]);
    let active_rows = BTreeSet::new();
    let mut positive = || {
        validate_document(
            &valid,
            REPIN_AUTHORIZATION_SHA256,
            OWNER_RS_FINAL_SHA256,
            &pin_values,
            &active_rows,
            &mut |_artifact, _rules| Ok(digest_old.clone()),
        )
    };
    let errors = positive();
    push_check(
        &mut results,
        "ledger_positive_control_valid",
        errors.is_empty(),
        json!(errors),
    );

    let mut pins_bad = pin_values.clone();
    pins_bad.insert("f".repeat(64));
    let errors = validate_document(
        &valid,
        REPIN_AUTHORIZATION_SHA256,
        OWNER_RS_FINAL_SHA256,
        &pins_bad,
        &active_rows,
        &mut |_a, _r| Ok(digest_old.clone()),
    );
    push_check(
        &mut results,
        "ledger_unexplained_pin_rejected",
        errors.iter().any(|e| e.contains("unexplained")),
        json!(errors),
    );

    let mut pins_bad = pin_values.clone();
    pins_bad.insert(OWNER_RS_W18_SHA256.to_owned());
    let errors = validate_document(
        &valid,
        REPIN_AUTHORIZATION_SHA256,
        OWNER_RS_FINAL_SHA256,
        &pins_bad,
        &active_rows,
        &mut |_a, _r| Ok(digest_old.clone()),
    );
    push_check(
        &mut results,
        "ledger_lingering_old_pin_rejected",
        errors.iter().any(|e| e.contains("lingering old")),
        json!(errors),
    );

    let mut pins_bad = pin_values.clone();
    pins_bad.remove(&artifact_new);
    let errors = validate_document(
        &valid,
        REPIN_AUTHORIZATION_SHA256,
        OWNER_RS_FINAL_SHA256,
        &pins_bad,
        &active_rows,
        &mut |_a, _r| Ok(digest_old.clone()),
    );
    push_check(
        &mut results,
        "ledger_new_sha_without_site_rejected",
        errors.iter().any(|e| e.contains("matches no pin site")),
        json!(errors),
    );

    let errors = validate_document(
        &valid,
        REPIN_AUTHORIZATION_SHA256,
        OWNER_RS_FINAL_SHA256,
        &pin_values,
        &active_rows,
        &mut |_a, _r| Ok("0".repeat(64)),
    );
    push_check(
        &mut results,
        "ledger_masked_digest_mismatch_rejected",
        errors.iter().any(|e| e.contains("masked digest mismatch")),
        json!(errors),
    );

    let mut bad = valid.clone();
    bad["changes"][0]["class"] = json!("semantic_but_passing_tests");
    let errors = validate_document(
        &bad,
        REPIN_AUTHORIZATION_SHA256,
        OWNER_RS_FINAL_SHA256,
        &pin_values,
        &active_rows,
        &mut |_a, _r| Ok(digest_old.clone()),
    );
    push_check(
        &mut results,
        "ledger_unknown_class_rejected",
        errors.iter().any(|e| e.contains("unknown class")),
        json!(errors),
    );

    let errors = validate_document(
        &valid,
        "0".repeat(64).as_str(),
        OWNER_RS_FINAL_SHA256,
        &pin_values,
        &active_rows,
        &mut |_a, _r| Ok(digest_old.clone()),
    );
    push_check(
        &mut results,
        "ledger_authorization_hash_mismatch_rejected",
        errors
            .iter()
            .any(|e| e.contains("authorization hash mismatch")),
        json!(errors),
    );

    let active_bad = BTreeSet::from(["C2.X.invalid".to_owned()]);
    let errors = validate_document(
        &valid,
        REPIN_AUTHORIZATION_SHA256,
        OWNER_RS_FINAL_SHA256,
        &pin_values,
        &active_bad,
        &mut |_a, _r| Ok(digest_old.clone()),
    );
    push_check(
        &mut results,
        "ledger_invalidated_row_still_active_rejected",
        errors.iter().any(|e| e.contains("still active")),
        json!(errors),
    );

    let pass = results
        .iter()
        .all(|row| row.get("pass").and_then(Value::as_bool) == Some(true));
    json!({
        "format":"v25-m1-c2-w21-repin-negative-self-test",
        "v":1,
        "pass":pass,
        "checks":results,
        "check_count":results.len(),
    })
}

pub fn validate_negative_self_test() {
    let report = negative_self_test();
    let failed = report
        .get("checks")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default()
        .into_iter()
        .filter(|row| row.get("pass").and_then(Value::as_bool) != Some(true))
        .collect::<Vec<_>>();
    assert!(
        failed.is_empty(),
        "repin negative self-test failed: {}",
        serde_json::to_string_pretty(&failed).unwrap_or_default()
    );
}

fn repin_hex64(value: Option<&Value>) -> bool {
    value
        .and_then(Value::as_str)
        .is_some_and(|text| text.len() == 64 && text.chars().all(|c| c.is_ascii_hexdigit()))
}

fn repin_nonempty(value: Option<&Value>) -> bool {
    value
        .and_then(Value::as_str)
        .is_some_and(|text| !text.is_empty())
}

pub fn validate_repin_identity(repin: Option<&Value>) -> Vec<String> {
    let mut errors = Vec::new();
    let Some(repin) = repin else {
        return vec!["candidate_repin_identity_invalid".to_owned()];
    };
    if !repin_nonempty(repin.get("repin_id")) {
        errors.push("candidate_repin_id_invalid".to_owned());
    }
    if !repin
        .get("base_manifest_hash")
        .is_some_and(|value| value.is_null() || repin_hex64(Some(value)))
    {
        errors.push("candidate_repin_base_invalid".to_owned());
    }
    let lineage_valid = repin
        .get("lineage")
        .and_then(Value::as_array)
        .is_some_and(|rows| rows.iter().all(|row| repin_hex64(Some(row))));
    if !lineage_valid {
        errors.push("candidate_repin_lineage_invalid".to_owned());
    }
    errors.sort();
    errors.dedup();
    errors
}

pub fn validate_canonical_candidate_manifest(candidate: &Value) -> Vec<String> {
    let mut errors = Vec::new();
    if !candidate.is_object() {
        return vec!["candidate_not_object".to_owned()];
    }
    for key in [
        "format",
        "v",
        "tree_digest",
        "file_hashes",
        "repin_identity",
        "build",
        "artifacts",
        "schemas",
        "vectors",
        "provenance",
        "manifest_hash",
    ] {
        if candidate.get(key).is_none() {
            errors.push("candidate_missing_fields".to_owned());
            break;
        }
    }
    if candidate.get("format").and_then(Value::as_str) != Some("v25-c2-candidate-manifest") {
        errors.push("candidate_format".to_owned());
    }
    if candidate.get("v").and_then(Value::as_u64) != Some(1) {
        errors.push("candidate_version".to_owned());
    }
    if !repin_hex64(candidate.get("tree_digest")) || !repin_hex64(candidate.get("manifest_hash")) {
        errors.push("candidate_hash_invalid".to_owned());
    }
    let files_valid = candidate
        .get("file_hashes")
        .and_then(Value::as_object)
        .is_some_and(|rows| {
            !rows.is_empty()
                && rows.iter().all(|(path, digest)| {
                    !path.is_empty()
                        && !path.starts_with('/')
                        && !path.contains('*')
                        && repin_hex64(Some(digest))
                })
        });
    if !files_valid {
        errors.push("candidate_file_hashes_invalid".to_owned());
    }
    for key in ["owner_rs_sha256", "cargo_lock_sha256", "binary_sha256"] {
        if !repin_hex64(candidate.get("artifacts").and_then(|row| row.get(key))) {
            errors.push("candidate_artifact_hash_invalid".to_owned());
        }
    }
    if candidate
        .get("file_hashes")
        .and_then(|row| row.get(OWNER_RS_PATH))
        != candidate
            .get("artifacts")
            .and_then(|row| row.get("owner_rs_sha256"))
    {
        errors.push("candidate_owner_hash_inconsistent".to_owned());
    }
    if candidate
        .get("file_hashes")
        .and_then(|row| row.get("v25/rust/Cargo.lock"))
        != candidate
            .get("artifacts")
            .and_then(|row| row.get("cargo_lock_sha256"))
    {
        errors.push("candidate_lock_hash_inconsistent".to_owned());
    }
    errors.extend(validate_repin_identity(candidate.get("repin_identity")));
    if let Some(build) = candidate.get("build") {
        if !repin_nonempty(build.get("rustc_version"))
            || !repin_nonempty(build.get("cargo_version"))
            || !repin_nonempty(build.get("target_triple"))
            || !repin_nonempty(build.get("profile"))
        {
            errors.push("candidate_build_identity_invalid".to_owned());
        }
        if build.get("locked").and_then(Value::as_bool) != Some(true)
            || build.get("offline").and_then(Value::as_bool) != Some(true)
        {
            errors.push("candidate_build_not_locked_offline".to_owned());
        }
    } else {
        errors.push("candidate_build_invalid".to_owned());
    }
    if let Some(provenance) = candidate.get("provenance") {
        if provenance
            .get("exported_clean_tree")
            .and_then(Value::as_bool)
            != Some(true)
            || provenance.get("dirty_overlay").and_then(Value::as_bool) != Some(false)
        {
            errors.push("candidate_dirty_or_not_exported".to_owned());
        }
    } else {
        errors.push("candidate_provenance_invalid".to_owned());
    }
    if !candidate.get("schemas").is_some_and(Value::is_object)
        || !candidate.get("vectors").is_some_and(Value::is_object)
    {
        errors.push("candidate_schema_vector_maps_invalid".to_owned());
    }
    if errors.is_empty() {
        let mut without_hash = candidate.clone();
        if let Some(object) = without_hash.as_object_mut() {
            object.remove("manifest_hash");
        }
        if support::sha256_hex(&support::canonical_json_bytes(&without_hash))
            != candidate
                .get("manifest_hash")
                .and_then(Value::as_str)
                .unwrap_or("")
        {
            errors.push("candidate_manifest_hash_mismatch".to_owned());
        }
    }
    errors.sort();
    errors.dedup();
    errors
}

#[test]
fn c2_candidate_manifest_schema_positive_vector() {
    let raw = fs::read(
        support::repo_root().join("v25/tests/fixtures/c2_algebra/GV-A001-full-pass-miniature.json"),
    )
    .expect("read positive algebra vector");
    let vector: Value = serde_json::from_slice(&raw).expect("parse positive algebra vector");
    let errors =
        validate_canonical_candidate_manifest(vector.get("candidate").unwrap_or(&Value::Null));
    assert!(errors.is_empty(), "candidate manifest errors: {errors:?}");
}
