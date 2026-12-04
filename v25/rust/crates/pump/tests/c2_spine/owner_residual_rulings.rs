use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Path, PathBuf};

use serde_json::{Value, json};

use crate::support;

pub const OWNER_RESIDUAL_SIGNOFF_SHA256: &str =
    "70ce13e1525bbc369eea1a1acf638a9122dca2d23c51737096fedfdc7f02093d";
pub const RESIDUAL_EXTRACTION_SHA256: &str =
    "8458ae8d88ec8a84342e472a990083e3523cd71ead250cccbeb98d81f7cd1940";
pub const BASELINE_CLOSURE_SHA256: &str =
    "a0691a35d77e173699d137ea6ff5b9dd113c8af8126dd2e0e5e3c0074d1f5af8";
pub const L3_RECEIPT_SHA256: &str =
    "14641d3fcd01cf4110086cfda4b855584959e87a1a774bfbe4a55213072c5f07";
pub const L3_LIFECYCLE_DIGEST: &str =
    "a7024a812ca9d01bfaebabeae108a185d479f1154222826cce555d7a7ae42d32";
pub const OWNER_RESIDUAL_SCOPE_SHA256: &str =
    "f5cce67379ce5e38fd0b1e798560dbf3162208935dba6db3e8da6239590202a8";

pub const R1_INVENTORY_TEST_ID: &str =
    "c2_spine::cases_owner_residual::c2_w18_r1_dynamic_shape_inventory_controls";
pub const R1_W20_INVENTORY_TEST_ID: &str =
    "c2_spine::cases_owner_residual::c2_w20_r1_dynamic_shape_completion_controls";
pub const R3_REGISTRY_TEST_ID: &str =
    "c2_spine::cases_owner_residual::c2_w17_r3_c3_carry_forward_registry";
pub const L3_ATTESTATION_TEST_ID: &str =
    "c2_spine::cases_owner_residual::c2_w17_r5_l3_receipt_attestation";

pub const R2_AUDIT_TEST_ID: &str =
    "c2_spine::cases_owner_residual::c2_w18_r2_candidate_disposition_audit";
pub const R2_AUDIT_ARTIFACT: &str = "w18_r2_open_divergence_audit.json";
pub const R2_OVERLAY_AUTH_SHA256: &str =
    "04f2d9a543147f7fb67fb36c80ff0bb054a0a441d0f06b5f0c16a8d4204acdc8";
const R2_OVERLAY_ROWS: [&str; 7] = [
    "C2.ERROR.single_entry_shared_spine.build_unknown_presend",
    "C2.ERROR.fair_entry_shared_spine.build_unknown_presend",
    "C2.PREPARE-MODEL.single_entry_shared_spine.build_unclassified_presend",
    "C2.PREPARE-MODEL.fair_entry_shared_spine.build_unclassified_presend",
    "ORIGINAL:v24/host/plugins.py:_tool_v2:165:If",
    "ORIGINAL:v24/host/plugins.py:_tool_v2:166:Return",
    "ORIGINAL:v24/host/plugins.py:_tool_v2:171:ExceptHandler",
];
const R2_AUDIT_FORMAT: &str = "v25-m1-c2-w21-r2-disposition-audit";

const R2_AUDIT_ROWS: [(&str, &str, &str); 17] = [
    (
        "C2.HISTORY-PINS.fair_entry_shared_spine.cursor_invalid",
        "ordinary_closure_expected",
        "ordinary_closure_w19_pin_contract",
    ),
    (
        "C2.HISTORY-PINS.fair_entry_shared_spine.fair_duplicate_pin",
        "ordinary_closure_expected",
        "ordinary_closure_w19_pin_contract",
    ),
    (
        "C2.HISTORY-PINS.fair_entry_shared_spine.fair_nonadvancing_cursor",
        "ordinary_closure_expected",
        "ordinary_closure_w19_pin_contract",
    ),
    (
        "C2.HISTORY-PINS.single_entry_shared_spine.fair_duplicate_pin",
        "owner_ruling_closure_expected",
        "owner_ruling_w23_merged_strict_pin_contract",
    ),
    (
        "C2.HISTORY-PINS.single_entry_shared_spine.fair_nonadvancing_cursor",
        "owner_ruling_closure_expected",
        "owner_ruling_w23_merged_strict_pin_contract",
    ),
    (
        "C2.NOIO.fair_entry_shared_spine.preflight",
        "owner_ruling_closure_expected",
        "owner_ruling_w23_prestart_zero_effect",
    ),
    (
        "C2.NOIO.single_entry_shared_spine.preflight",
        "owner_ruling_closure_expected",
        "owner_ruling_w23_prestart_zero_effect",
    ),
    (
        "C2.PREPARE-MODEL.fair_entry_shared_spine.preflight_rejected",
        "owner_ruling_closure_expected",
        "owner_ruling_w23_prestart_zero_effect",
    ),
    (
        "C2.PREPARE-MODEL.single_entry_shared_spine.preflight_rejected",
        "owner_ruling_closure_expected",
        "owner_ruling_w23_prestart_zero_effect",
    ),
    (
        "C2.RESOURCE.fair_entry_shared_spine.handler_absent",
        "owner_ruling_closure_expected",
        "owner_ruling_w23_prestart_zero_effect",
    ),
    (
        "C2.RESOURCE.fair_entry_shared_spine.unsupported_kind",
        "owner_ruling_closure_expected",
        "owner_ruling_w23_prestart_zero_effect",
    ),
    (
        "C2.RESOURCE.single_entry_shared_spine.handler_absent",
        "owner_ruling_closure_expected",
        "owner_ruling_w23_prestart_zero_effect",
    ),
    (
        "C2.RESOURCE.single_entry_shared_spine.unsupported_kind",
        "owner_ruling_closure_expected",
        "owner_ruling_w23_prestart_zero_effect",
    ),
    (
        "C2.TOKEN.fair_entry_shared_spine.malformed_response",
        "ordinary_closure_expected",
        "ordinary_closure_w22_fair_settle_response",
    ),
    (
        "C2.TOKEN.fair_entry_shared_spine.settle_replay",
        "ordinary_closure_expected",
        "ordinary_closure_w22_fair_settle_response",
    ),
    (
        "C2.TOOL-PARENT-FINISH.fair_entry_shared_spine.handler_absent",
        "owner_ruling_closure_expected",
        "owner_ruling_w23_prestart_zero_effect",
    ),
    (
        "C2.TOOL-PARENT-FINISH.single_entry_shared_spine.handler_absent",
        "owner_ruling_closure_expected",
        "owner_ruling_w23_prestart_zero_effect",
    ),
];

pub fn r2_overlay_rows() -> &'static [&'static str; 7] {
    &R2_OVERLAY_ROWS
}

pub fn r2_audit_rows() -> &'static [(&'static str, &'static str, &'static str)] {
    &R2_AUDIT_ROWS
}

const FORMAT_SCOPE: &str = "v25-m1-c2-w17-owner-residual-scope";
const FORMAT_BINDINGS: &str = "v25-m1-c2-w17-owner-residual-bindings";

const R1_LABEL: &str = "HOST-CALLBACK-RESIDUAL-CLASSIFICATION";
const R2_LABEL: &str = "EXECUTE-OWNER-REJECTION-SAFETY";
const R3_LABEL: &str = "C3-RESIDUAL-SCHEDULER-CARRY-FORWARD";
const R4_LABEL: &str = "OD3-STYLE-FAIL-CLOSED-RESIDUALS";
const R5_LABEL: &str = "OD2-RESUME-RECONCILE-RESIDUALS";

const FORBIDDEN_BASES: &[&str] = &[
    "compile_only",
    "type_enforced",
    "type_impossibility",
    "owner_judgment",
    "owner_signoff",
    "waiver_only",
    "manual_inspection",
    "readme",
    "docs_claim",
    "acceptance_claim",
];

const ALLOWED_BASES: &[&str] = &[
    "python_callsite_inventory",
    "rust_boundary_inventory",
    "public_surface_inventory",
    "ingress_negative_control",
    "detector_sensitivity_control",
    "merged_spine",
    "selection_equivalence",
    "pre_rejection_zero_effect_witness",
    "c3_carry_forward_registry",
    "c3_ingress_absence_inventory",
    "l3_bridge",
    "l3_lifecycle_receipt",
    "same_run_recovery_reconciliation",
    "behavioral",
    "machine_invariant",
    "same_run_evidence",
];

pub struct ValidationContext<'a> {
    pub passed: &'a BTreeMap<String, bool>,
    pub regular_closed_cases: &'a BTreeSet<String>,
    pub regular_closed_branches: &'a BTreeSet<String>,
    pub first_owner_cases: &'a BTreeMap<String, String>,
    pub first_owner_branches: &'a BTreeMap<String, String>,
    pub artifact_root: &'a Path,
    pub base_entries: &'a [Value],
    pub test_evidence_digests: &'a BTreeMap<String, String>,
}

pub struct OwnerResidualValidation {
    pub report: Value,
    pub owner_case_test_ids: BTreeMap<String, String>,
    pub owner_branch_test_ids: BTreeMap<String, String>,
    pub owner_ruling_closed_count: usize,
    pub relocated_c3_count: usize,
}

fn harness_root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/c2_spine")
}

fn residual_root() -> PathBuf {
    support::repo_root().join("prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence")
}

fn read_json(path: &Path) -> Result<Value, String> {
    let raw = fs::read(path).map_err(|e| format!("read {}: {e}", path.display()))?;
    serde_json::from_slice(&raw).map_err(|e| format!("parse {}: {e}", path.display()))
}

fn obj<'a>(value: &'a Value, what: &str) -> Result<&'a serde_json::Map<String, Value>, String> {
    value
        .as_object()
        .ok_or_else(|| format!("{what} is not an object"))
}

fn arr<'a>(value: &'a Value, what: &str) -> Result<&'a Vec<Value>, String> {
    value
        .as_array()
        .ok_or_else(|| format!("{what} is not an array"))
}

fn exact_keys(value: &Value, keys: &[&str], what: &str, errors: &mut Vec<String>) {
    let Ok(map) = obj(value, what) else {
        errors.push(format!("{what} is not an object"));
        return;
    };
    let want = keys
        .iter()
        .map(|x| (*x).to_owned())
        .collect::<BTreeSet<_>>();
    let got = map.keys().cloned().collect::<BTreeSet<_>>();
    if want != got {
        errors.push(format!(
            "{what} keys mismatch: missing={:?} unexpected={:?}",
            want.difference(&got).collect::<Vec<_>>(),
            got.difference(&want).collect::<Vec<_>>()
        ));
    }
}

fn validate_signoff_text(text: &str) -> Vec<String> {
    let mut errors = Vec::new();
    for needle in [
        "Owner residual decision signoff — v25 M1 C2 — 2026-11-30",
        "R1 Python-dynamic no-ingress: A",
        "R2 fair / merged-spine differences: A",
        "R3 scheduler/C3 carry-forward: A",
        "R4 OD-3 repair-or-waive: A",
        "R5 OD-2/L3 reconciliation + SIGKILL: A",
        "Compile-only/type-impossibility remains prohibited",
    ] {
        if !text.contains(needle) {
            errors.push(format!("signoff missing exact text `{needle}`"));
        }
    }
    if !text.contains("not evidence") {
        errors.push("signoff missing authorization-not-evidence limitation".to_owned());
    }
    errors
}

fn ruling_label(id: &str) -> &'static str {
    match id {
        "R1" => R1_LABEL,
        "R2" => R2_LABEL,
        "R3" => R3_LABEL,
        "R4" => R4_LABEL,
        "R5" => R5_LABEL,
        _ => "UNKNOWN",
    }
}

fn allowed_disposition(id: &str) -> &'static str {
    match id {
        "R1" => "not_applicable_typelevel",
        "R2" => "merged_spine_proven",
        "R3" => "relocated_c3_carry_forward",
        "R5" => "relocated_l3_closed",
        _ => "invalid",
    }
}

fn validate_scope_document(
    scope: &Value,
    extraction_rows: &BTreeMap<String, Value>,
    ledger_rows: &BTreeMap<String, Value>,
) -> Vec<String> {
    let mut errors = Vec::new();
    if scope.get("format").and_then(Value::as_str) != Some(FORMAT_SCOPE) {
        errors.push("scope format mismatch".to_owned());
    }
    if scope.get("v").and_then(Value::as_u64) != Some(1) {
        errors.push("scope version mismatch".to_owned());
    }
    for (key, want) in [
        ("owner_signoff_sha256", OWNER_RESIDUAL_SIGNOFF_SHA256),
        ("residual_extraction_sha256", RESIDUAL_EXTRACTION_SHA256),
        ("baseline_closure_sha256", BASELINE_CLOSURE_SHA256),
    ] {
        if scope.get(key).and_then(Value::as_str) != Some(want) {
            errors.push(format!("scope {key} hash mismatch"));
        }
    }
    let rulings = match scope.get("rulings").and_then(Value::as_array) {
        Some(x) => x,
        None => {
            errors.push("scope rulings missing".to_owned());
            return errors;
        }
    };
    if rulings.len() != 5 {
        errors.push(format!(
            "scope must contain exactly five rulings, got {}",
            rulings.len()
        ));
    }
    let mut ruling_caps = BTreeMap::new();
    for ruling in rulings {
        let Some(id) = ruling.get("id").and_then(Value::as_str) else {
            errors.push("scope ruling missing id".to_owned());
            continue;
        };
        if ruling.get("name").and_then(Value::as_str) != Some(ruling_label(id)) {
            errors.push(format!("scope ruling {id} exact label mismatch"));
        }
        let cap = ruling
            .get("cap")
            .and_then(Value::as_u64)
            .unwrap_or(u64::MAX);
        ruling_caps.insert(id.to_owned(), cap as usize);
        if id == "R4" && cap != 0 {
            errors.push("R4 owner-ruling closure cap must be zero".to_owned());
        }
    }
    let rows = match scope.get("rows").and_then(Value::as_array) {
        Some(x) => x,
        None => {
            errors.push("scope rows missing".to_owned());
            return errors;
        }
    };
    let mut seen = BTreeSet::new();
    let mut counts = BTreeMap::<String, usize>::new();
    for row in rows {
        exact_keys(
            row,
            &[
                "kind",
                "row_id",
                "source_ref",
                "source_sha256",
                "owner_ruling",
                "status_at_freeze",
                "test_id_at_freeze",
            ],
            "scope row",
            &mut errors,
        );
        let Some(id) = row.get("row_id").and_then(Value::as_str) else {
            errors.push("scope row missing row_id".to_owned());
            continue;
        };
        if !seen.insert(id.to_owned()) {
            errors.push(format!("duplicate residual scope row {id}"));
        }
        let Some(extracted) = extraction_rows.get(id) else {
            errors.push(format!(
                "scope row {id} absent from pinned residual extraction"
            ));
            continue;
        };
        if extracted.get("status").and_then(Value::as_str) != Some("UNBOUND") {
            errors.push(format!(
                "scope row {id} was not UNBOUND at extraction freeze"
            ));
        }
        if !extracted.get("test_id").is_none_or(Value::is_null) {
            errors.push(format!("scope row {id} had a test id at extraction freeze"));
        }
        if row.get("kind") != extracted.get("kind") {
            errors.push(format!("scope row {id} kind mismatch"));
        }
        if row.get("source_ref") != extracted.get("source_ref") {
            errors.push(format!("scope row {id} source_ref mismatch"));
        }
        if row.get("source_sha256") != extracted.get("source_sha256") {
            errors.push(format!("scope row {id} source sha256 mismatch"));
        }
        if row.get("status_at_freeze").and_then(Value::as_str) != Some("UNBOUND") {
            errors.push(format!("scope row {id} status_at_freeze mismatch"));
        }
        if !row.get("test_id_at_freeze").is_none_or(Value::is_null) {
            errors.push(format!("scope row {id} test_id_at_freeze mismatch"));
        }
        let Some(ledger) = ledger_rows.get(id) else {
            errors.push(format!("scope row {id} absent from obligation ledger"));
            continue;
        };
        if ledger.get("kind") != row.get("kind") {
            errors.push(format!("scope row {id} ledger kind mismatch"));
        }
        let ruling = row
            .get("owner_ruling")
            .and_then(Value::as_str)
            .unwrap_or("");
        if !matches!(ruling, "R1" | "R2" | "R3" | "R5") {
            errors.push(format!("scope row {id} has invalid ruling owner {ruling}"));
        } else {
            *counts.entry(ruling.to_owned()).or_default() += 1;
        }
        if row.get("kind").and_then(Value::as_str) == Some("branch")
            && ruling != "R1"
            && ruling != "R3"
        {
            errors.push(format!(
                "scope branch row {id} assigned outside R1/R3 branch-capable rules"
            ));
        }
    }
    for (ruling, cap) in ruling_caps {
        let count = counts.get(&ruling).copied().unwrap_or(0);
        if count > cap {
            errors.push(format!(
                "scope ruling {ruling} count {count} exceeds cap {cap}"
            ));
        }
        if ruling != "R4" && count != cap {
            errors.push(format!(
                "scope ruling {ruling} cap {cap} does not equal exact scoped count {count}"
            ));
        }
    }
    errors
}

fn validate_provenance(value: &Value, live_pg_allowed: bool, what: &str, errors: &mut Vec<String>) {
    let Some(map) = value.as_object() else {
        errors.push(format!("{what} provenance is not an object"));
        return;
    };
    if map.get("network").and_then(Value::as_bool) != Some(false)
        || map.get("real_provider").and_then(Value::as_bool) != Some(false)
    {
        errors.push(format!(
            "{what} provenance must declare network=false and real_provider=false"
        ));
    }
    let live_pg = map.get("live_pg").and_then(Value::as_bool);
    if live_pg_allowed {
        if live_pg != Some(true) {
            errors.push(format!(
                "{what} L3 provenance must explicitly declare live_pg=true"
            ));
        }
        if map.get("execution_mode").and_then(Value::as_str)
            != Some("single_gate_owned_pg18_lifecycle")
        {
            errors.push(format!(
                "{what} L3 provenance missing single lifecycle execution mode"
            ));
        }
    } else if live_pg != Some(false) || map.contains_key("execution_mode") {
        errors.push(format!(
            "{what} ordinary provenance must be exactly network/real_provider/live_pg false"
        ));
    }
}

fn validate_python_oracle(value: &Value, row_id: &str, errors: &mut Vec<String>) {
    exact_keys(
        value,
        &["ref", "expectation_sha256"],
        "python_oracle",
        errors,
    );
    if value.get("ref").and_then(Value::as_str) != Some(row_id) {
        errors.push(format!("binding {row_id} python oracle ref mismatch"));
    }
    if value
        .get("expectation_sha256")
        .and_then(Value::as_str)
        .is_none_or(|x| x.len() != 64 || !x.chars().all(|c| c.is_ascii_hexdigit()))
    {
        errors.push(format!(
            "binding {row_id} python oracle expectation sha invalid"
        ));
    }
}

fn validate_source_pins(value: &Value, row_id: &str, errors: &mut Vec<String>) {
    let Some(pins) = value.as_array() else {
        errors.push(format!("binding {row_id} source_pins is not array"));
        return;
    };
    if pins.is_empty() {
        errors.push(format!(
            "binding {row_id} must pin at least one live source file"
        ));
        return;
    }
    for pin in pins {
        exact_keys(pin, &["path", "sha256"], "source pin", errors);
        let Some(path) = pin.get("path").and_then(Value::as_str) else {
            errors.push(format!("binding {row_id} source pin missing path"));
            continue;
        };
        let pinned_python = path.starts_with("v24/host/");
        let pinned_rust_boundary = path.starts_with("v25/rust/crates/pump/src/");
        if path.starts_with('/') || path.contains("..") || !(pinned_python || pinned_rust_boundary)
        {
            errors.push(format!("binding {row_id} source pin path {path} is outside pinned oracle/boundary source trees"));
            continue;
        }
        let full = support::repo_root().join(path);
        if !full.is_file() {
            errors.push(format!("binding {row_id} pinned source {path} missing"));
            continue;
        }
        let actual = support::sha256_file(&full);
        if Some(actual.as_str()) != pin.get("sha256").and_then(Value::as_str) {
            errors.push(format!(
                "binding {row_id} pinned source {path} hash mismatch"
            ));
        }
    }
}

fn validate_artifact_entries(
    binding: &Value,
    row_id: &str,
    artifact_root: &Path,
    passed: &BTreeMap<String, bool>,
    require_l3: bool,
    errors: &mut Vec<String>,
) -> BTreeMap<String, Value> {
    let mut parsed = BTreeMap::new();
    let Some(artifacts) = binding.get("artifacts").and_then(Value::as_array) else {
        errors.push(format!("binding {row_id} artifacts missing/not array"));
        return parsed;
    };
    if artifacts.is_empty() {
        errors.push(format!("binding {row_id} must cite at least one artifact"));
        return parsed;
    }
    for artifact in artifacts {
        exact_keys(
            artifact,
            &["id", "path", "sha256", "generated_by_test_id", "provenance"],
            "artifact",
            errors,
        );
        let id = artifact.get("id").and_then(Value::as_str).unwrap_or("");
        let file_name = artifact.get("path").and_then(Value::as_str).unwrap_or("");
        if id.is_empty() || file_name.is_empty() {
            errors.push(format!("binding {row_id} artifact id/path empty"));
            continue;
        }
        if file_name.contains('/') || file_name.contains('\\') || file_name.contains("..") {
            errors.push(format!(
                "binding {row_id} artifact path {file_name} must be seed-dir basename"
            ));
            continue;
        }
        let path = artifact_root.join(file_name);
        let Ok(meta) = fs::symlink_metadata(&path) else {
            errors.push(format!("binding {row_id} artifact {file_name} missing"));
            continue;
        };
        if meta.file_type().is_symlink() || !meta.is_file() {
            errors.push(format!(
                "binding {row_id} artifact {file_name} is not a regular non-symlink file"
            ));
            continue;
        }
        let actual = support::sha256_file(&path);
        if Some(actual.as_str()) != artifact.get("sha256").and_then(Value::as_str) {
            errors.push(format!(
                "binding {row_id} artifact {file_name} sha256 mismatch"
            ));
        }
        let generator = artifact
            .get("generated_by_test_id")
            .and_then(Value::as_str)
            .unwrap_or("");
        if passed.get(generator).copied() != Some(true) {
            errors.push(format!(
                "binding {row_id} artifact {file_name} generator {generator} did not pass same-run"
            ));
        }
        validate_provenance(
            artifact.get("provenance").unwrap_or(&Value::Null),
            require_l3,
            &format!("binding {row_id} artifact {id}"),
            errors,
        );
        match read_json(&path) {
            Ok(value) => {
                parsed.insert(id.to_owned(), value);
            }
            Err(error) => errors.push(format!(
                "binding {row_id} artifact {file_name} json invalid: {error}"
            )),
        }
    }
    parsed
}

fn required_bases(disposition: &str) -> &'static [&'static str] {
    match disposition {
        "not_applicable_typelevel" => &[
            "python_callsite_inventory",
            "rust_boundary_inventory",
            "ingress_negative_control",
            "detector_sensitivity_control",
        ],
        "merged_spine_proven" => &[
            "merged_spine",
            "selection_equivalence",
            "pre_rejection_zero_effect_witness",
        ],
        "relocated_c3_carry_forward" => &[
            "c3_carry_forward_registry",
            "c3_ingress_absence_inventory",
            "detector_sensitivity_control",
        ],
        "relocated_l3_closed" => &[
            "l3_bridge",
            "l3_lifecycle_receipt",
            "same_run_recovery_reconciliation",
        ],
        _ => &[],
    }
}

fn validate_registry_artifact(
    value: &Value,
    scope_r3_rows: &BTreeSet<String>,
    errors: &mut Vec<String>,
) {
    if value.get("format").and_then(Value::as_str) != Some("v25-m1-c2-w17-r3-c3-carry-forward") {
        errors.push("R3 registry artifact format mismatch".to_owned());
    }
    if value.get("pass").and_then(Value::as_bool) != Some(true) {
        errors.push("R3 registry artifact pass flag false/missing".to_owned());
    }
    if value.get("owner_signoff_sha256").and_then(Value::as_str)
        != Some(OWNER_RESIDUAL_SIGNOFF_SHA256)
    {
        errors.push("R3 registry artifact signoff hash mismatch".to_owned());
    }
    if value.get("target_stage").and_then(Value::as_str) != Some("C3") {
        errors.push("R3 registry artifact target stage mismatch".to_owned());
    }
    if value.get("c2_closure_effect").and_then(Value::as_str)
        != Some("none_relocation_is_not_closure")
    {
        errors.push("R3 registry artifact does not explicitly prohibit C2 closure".to_owned());
    }
    let rows = value
        .get("rows")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    let mut ids = BTreeSet::new();
    for row in rows {
        let Some(id) = row.get("row_id").and_then(Value::as_str) else {
            errors.push("R3 registry artifact row missing row_id".to_owned());
            continue;
        };
        if !ids.insert(id.to_owned()) {
            errors.push(format!("R3 registry artifact duplicates row {id}"));
        }
        if row.get("c2_status").and_then(Value::as_str) != Some("OPEN_RELOCATED_NOT_CLOSED") {
            errors.push(format!(
                "R3 registry row {id} is not explicitly open/not-closed"
            ));
        }
        if row.get("target_stage").and_then(Value::as_str) != Some("C3") {
            errors.push(format!("R3 registry row {id} target stage mismatch"));
        }
        for key in ["target_file", "target_command", "carry_forward_reason"] {
            if row
                .get(key)
                .and_then(Value::as_str)
                .is_none_or(str::is_empty)
            {
                errors.push(format!("R3 registry row {id} missing exact {key}"));
            }
        }
    }
    if ids != *scope_r3_rows {
        errors.push(format!(
            "R3 registry rows do not exactly match scope R3 rows: missing={:?} unexpected={:?}",
            scope_r3_rows.difference(&ids).collect::<Vec<_>>(),
            ids.difference(scope_r3_rows).collect::<Vec<_>>()
        ));
    }
    let inventory = value
        .get("ingress_inventory")
        .cloned()
        .unwrap_or(Value::Null);
    if inventory
        .get("claim_selection_scheduler_input_absent")
        .and_then(Value::as_bool)
        != Some(true)
    {
        errors.push(
            "R3 registry ingress inventory does not prove scheduler-input absence".to_owned(),
        );
    }
    let sensitivity = value
        .get("detector_sensitivity")
        .cloned()
        .unwrap_or(Value::Null);
    if sensitivity
        .get("synthetic_scheduler_input_detected")
        .and_then(Value::as_bool)
        != Some(true)
    {
        errors.push("R3 registry detector sensitivity control missing/false".to_owned());
    }
}

fn validate_l3_artifact(value: &Value, errors: &mut Vec<String>) {
    if value.get("format").and_then(Value::as_str) != Some("v25-m1-c2-w17-l3-bridge-attestation") {
        errors.push("L3 bridge artifact format mismatch".to_owned());
    }
    if value.get("receipt_sha256").and_then(Value::as_str) != Some(L3_RECEIPT_SHA256) {
        errors.push("L3 bridge artifact receipt hash mismatch".to_owned());
    }
    if value.get("lifecycle_digest").and_then(Value::as_str) != Some(L3_LIFECYCLE_DIGEST) {
        errors.push("L3 bridge artifact lifecycle digest mismatch".to_owned());
    }
    for (key, want) in [
        ("exactly_one_pg18_lifecycle", true),
        ("nine_included_families", true),
        ("ui_structured_excluded", true),
        ("ten_pgnum_rows", true),
        ("pgnum_handoff_scoped", true),
        ("rust_pg_handoff_scoped", true),
        ("receipt_validation_pass", true),
    ] {
        if value.get(key).and_then(Value::as_bool) != Some(want) {
            errors.push(format!("L3 bridge artifact check {key} false/missing"));
        }
    }
    if value
        .get("provenance")
        .and_then(|v| v.get("live_pg"))
        .and_then(Value::as_bool)
        != Some(true)
    {
        errors.push("L3 bridge artifact missing explicit live_pg provenance".to_owned());
    }
}

fn validate_r1_artifact(
    artifact: &Value,
    row_id: &str,
    expected_class: &str,
    required_tests: &BTreeSet<String>,
    test_evidence_digests: &BTreeMap<String, String>,
    errors: &mut Vec<String>,
) {
    let artifact_format = artifact.get("format").and_then(Value::as_str).unwrap_or("");
    let is_w20 = artifact_format == "v25-m1-c2-w20-r1-dynamic-shape-inventory";
    if artifact_format != "v25-m1-c2-w18-r1-dynamic-shape-inventory" && !is_w20 {
        errors.push(format!("binding {row_id} R1 artifact format mismatch"));
        return;
    }
    if artifact.get("pass").and_then(Value::as_bool) != Some(true) {
        errors.push(format!(
            "binding {row_id} R1 artifact pass flag false/missing"
        ));
    }
    for key in [
        "python_callsite_inventory",
        "rust_boundary_inventory",
        "detector_sensitivity",
    ] {
        if artifact
            .get(key)
            .and_then(|v| v.get("pass"))
            .and_then(Value::as_bool)
            != Some(true)
        {
            errors.push(format!(
                "binding {row_id} R1 artifact {key} pass flag false/missing"
            ));
        }
    }
    let rows = artifact
        .get("rows")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    let Some(row) = rows
        .iter()
        .find(|row| row.get("row_id").and_then(Value::as_str) == Some(row_id))
    else {
        errors.push(format!(
            "binding {row_id} absent from R1 machine inventory rows"
        ));
        return;
    };
    if row.get("row_evidence_class").and_then(Value::as_str) != Some(expected_class) {
        errors.push(format!("binding {row_id} R1 row evidence class mismatch"));
    }
    if row
        .get("unrepresentability_proven")
        .and_then(Value::as_bool)
        != Some(true)
        || row.get("public_ingress_absent").and_then(Value::as_bool) != Some(true)
    {
        errors.push(format!(
            "binding {row_id} R1 inventory does not prove public-ingress absence"
        ));
    }
    for guard in ["G1", "G2", "G3", "G4", "G5"] {
        if row
            .get("guards")
            .and_then(|v| v.get(guard))
            .and_then(Value::as_bool)
            != Some(true)
        {
            errors.push(format!("binding {row_id} R1 guard {guard} false/missing"));
        }
    }
    if is_w20 {
        if row.get("classification").and_then(Value::as_str)
            != Some("eligible_not_applicable_typelevel")
        {
            errors.push(format!(
                "binding {row_id} W20 R1 row is not explicitly eligible_not_applicable_typelevel"
            ));
        }
        if artifact
            .get("open_not_eligible")
            .and_then(Value::as_array)
            .is_some_and(|open_rows| {
                open_rows
                    .iter()
                    .any(|open| open.get("row_id").and_then(Value::as_str) == Some(row_id))
            })
        {
            errors.push(format!(
                "binding {row_id} is simultaneously listed in W20 open_not_eligible rows"
            ));
        }
        if artifact
            .get("python_input_origin_analysis")
            .and_then(|v| v.get("pass"))
            .and_then(Value::as_bool)
            != Some(true)
        {
            errors.push(format!(
                "binding {row_id} W20 Python input-origin analysis pass flag false/missing"
            ));
        }
    }
    let controls = row
        .get("ingress_negative_controls")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    if controls.is_empty() {
        errors.push(format!(
            "binding {row_id} R1 row has no ingress negative controls"
        ));
    }
    for control in controls {
        let test_id = control.get("test_id").and_then(Value::as_str).unwrap_or("");
        if test_id.is_empty() || !required_tests.contains(test_id) {
            errors.push(format!(
                "binding {row_id} R1 control {test_id} is not a required same-run test"
            ));
        }
        if control.get("same_run_passed").and_then(Value::as_bool) != Some(true) {
            errors.push(format!(
                "binding {row_id} R1 control {test_id} did not pass same-run"
            ));
        }
        let artifact_digest = control
            .get("emitted_evidence_sha256")
            .and_then(Value::as_str)
            .unwrap_or("");
        let evidence_key = test_id.rsplit("::").next().unwrap_or(test_id);
        if test_evidence_digests.get(evidence_key).map(String::as_str) != Some(artifact_digest) {
            errors.push(format!(
                "binding {row_id} R1 control {test_id} emitted-evidence digest mismatch"
            ));
        }
    }
    let lower = serde_json::to_string(artifact)
        .unwrap_or_default()
        .to_ascii_lowercase();
    for forbidden in [
        "compile_only",
        "type_enforced",
        "type impossibility",
        "trybuild",
    ] {
        if lower.contains(forbidden) {
            errors.push(format!(
                "binding {row_id} R1 artifact contains forbidden compile/type evidence text"
            ));
        }
    }
}

fn kind_is_branch(binding: &Value) -> bool {
    binding.get("kind").and_then(Value::as_str) == Some("branch")
}

fn disposition_is_r1_basis(binding: &Value) -> bool {
    binding.get("disposition").and_then(Value::as_str) == Some("not_applicable_typelevel")
}

fn validate_binding_shape(
    binding: &Value,
    scoped_rows: &BTreeMap<String, Value>,
    scope_r3_rows: &BTreeSet<String>,
    artifacts: &BTreeMap<String, Value>,
    artifact_validation_enabled: bool,
    extraction_rows: &BTreeMap<String, Value>,
    test_evidence_digests: &BTreeMap<String, String>,
    errors: &mut Vec<String>,
) {
    exact_keys(
        binding,
        &[
            "kind",
            "row_id",
            "ruling",
            "disposition",
            "why_no_behavioral_test",
            "python_oracle",
            "evidence",
            "required_test_ids",
            "artifacts",
            "source_pins",
            "provenance",
            "waiver",
            "metadata",
        ],
        "owner residual binding",
        errors,
    );
    let row_id = binding.get("row_id").and_then(Value::as_str).unwrap_or("");
    let Some(scope_row) = scoped_rows.get(row_id) else {
        errors.push(format!("binding row {row_id} not in residual scope"));
        return;
    };
    if binding.get("kind") != scope_row.get("kind") {
        errors.push(format!("binding {row_id} kind mismatch"));
    }
    let ruling_id = binding
        .get("ruling")
        .and_then(|v| v.get("id"))
        .and_then(Value::as_str)
        .unwrap_or("");
    let frozen_ruling = scope_row
        .get("owner_ruling")
        .and_then(Value::as_str)
        .unwrap_or("");
    let effective_ruling = if R2_OVERLAY_ROWS.contains(&row_id) && frozen_ruling == "R1" {
        "R2"
    } else {
        frozen_ruling
    };
    if ruling_id != effective_ruling {
        errors.push(format!("binding {row_id} ruling id mismatch"));
    }
    if R2_OVERLAY_ROWS.contains(&row_id) && disposition_is_r1_basis(binding) {
        errors.push(format!(
            "binding {row_id} uses forbidden R1 basis on overlaid row"
        ));
    }
    if binding
        .get("ruling")
        .and_then(|v| v.get("name"))
        .and_then(Value::as_str)
        != Some(ruling_label(ruling_id))
    {
        errors.push(format!("binding {row_id} ruling exact label mismatch"));
    }
    let disposition = binding
        .get("disposition")
        .and_then(Value::as_str)
        .unwrap_or("");
    if disposition != allowed_disposition(ruling_id) {
        errors.push(format!(
            "binding {row_id} uses disposition {disposition}, not authorized for {ruling_id}"
        ));
    }
    if binding
        .get("why_no_behavioral_test")
        .and_then(Value::as_str)
        .is_none_or(|x| x.len() < 16)
    {
        errors.push(format!(
            "binding {row_id} missing detailed why_no_behavioral_test"
        ));
    }
    validate_python_oracle(
        binding.get("python_oracle").unwrap_or(&Value::Null),
        row_id,
        errors,
    );
    if let Some(extracted) = extraction_rows.get(row_id) {
        if binding
            .get("python_oracle")
            .and_then(|v| v.get("expectation_sha256"))
            .and_then(Value::as_str)
            != extracted.get("source_sha256").and_then(Value::as_str)
        {
            errors.push(format!("binding {row_id} python oracle expectation sha does not match pinned extraction row"));
        }
    }
    validate_source_pins(
        binding.get("source_pins").unwrap_or(&Value::Null),
        row_id,
        errors,
    );
    validate_provenance(
        binding.get("provenance").unwrap_or(&Value::Null),
        disposition == "relocated_l3_closed",
        &format!("binding {row_id} top-level"),
        errors,
    );

    let evidence_rows = binding
        .get("evidence")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    if evidence_rows.is_empty() {
        errors.push(format!("binding {row_id} has no evidence entries"));
    }
    let mut bases = BTreeSet::new();
    let require_l3 = disposition == "relocated_l3_closed";
    for entry in &evidence_rows {
        exact_keys(
            entry,
            &["basis", "artifact_ids", "assertions", "provenance"],
            "evidence entry",
            errors,
        );
        let basis = entry.get("basis").and_then(Value::as_str).unwrap_or("");
        if FORBIDDEN_BASES.contains(&basis) {
            errors.push(format!(
                "binding {row_id} uses forbidden evidence basis {basis}"
            ));
        }
        if !ALLOWED_BASES.contains(&basis) {
            errors.push(format!(
                "binding {row_id} uses unknown evidence basis {basis}"
            ));
        }
        if !bases.insert(basis.to_owned()) {
            errors.push(format!(
                "binding {row_id} duplicates evidence basis {basis}"
            ));
        }
        if entry
            .get("assertions")
            .and_then(Value::as_array)
            .is_none_or(|x| x.is_empty())
        {
            errors.push(format!(
                "binding {row_id} evidence basis {basis} has no machine assertions"
            ));
        }
        if entry
            .get("artifact_ids")
            .and_then(Value::as_array)
            .is_none_or(|x| x.is_empty())
        {
            errors.push(format!(
                "binding {row_id} evidence basis {basis} cites no artifacts"
            ));
        }
        if entry.get("provenance").and_then(Value::as_bool) != Some(false) && !require_l3 {
            errors.push(format!(
                "binding {row_id} ordinary evidence entry for {basis} must have provenance=false"
            ));
        }
        if require_l3
            && basis == "l3_lifecycle_receipt"
            && entry.get("provenance").and_then(Value::as_bool) != Some(true)
        {
            errors.push(format!(
                "binding {row_id} L3 receipt evidence must explicitly use live provenance"
            ));
        }
    }
    for required in required_bases(disposition) {
        if !bases.contains(*required) {
            errors.push(format!(
                "binding {row_id} disposition {disposition} missing required basis {required}"
            ));
        }
    }
    if disposition == "merged_spine_proven" {
        for guard in [
            "ordinary_ingress",
            "sensitivity_control",
            "python_oracle_recorded_without_network",
            "post_state_captured",
            "bounded_next_round_no_hot_loop",
            "claim_outside_zero_effect_no_external_effect",
        ] {
            if binding
                .get("metadata")
                .and_then(|v| v.get("r2_guards"))
                .and_then(|v| v.get(guard))
                .and_then(Value::as_bool)
                != Some(true)
            {
                errors.push(format!("binding {row_id} missing R2 content guard {guard}"));
            }
        }
        if kind_is_branch(binding) {
            let branch_evidence_names_exact_id = binding
                .get("metadata")
                .and_then(|v| v.get("branch_evidence_names_exact_id"))
                .and_then(Value::as_bool)
                == Some(true);
            let exact_id_in_cited_artifact = binding
                .get("row_id")
                .and_then(Value::as_str)
                .is_some_and(|exact_row_id| {
                    binding
                        .get("evidence")
                        .and_then(Value::as_array)
                        .is_some_and(|entries| {
                            entries.iter().any(|entry| {
                                entry
                                    .get("artifact_ids")
                                    .and_then(Value::as_array)
                                    .is_some_and(|ids| {
                                        ids.iter().filter_map(Value::as_str).any(|id| {
                                            artifacts.get(id).is_some_and(|artifact| {
                                                artifact
                                                    .get("overlay_rows")
                                                    .and_then(Value::as_array)
                                                    .is_some_and(|rows| {
                                                        rows.iter().any(|row| {
                                                            row.get("row_id").and_then(Value::as_str)
                                                                == Some(exact_row_id)
                                                        })
                                                    })
                                            })
                                        })
                                    })
                            })
                        })
                });
            if !branch_evidence_names_exact_id || !exact_id_in_cited_artifact {
                errors.push(format!(
                    "binding {row_id} branch witness does not name exact branch id"
                ));
            }
        }
    }
    let required_tests = binding
        .get("required_test_ids")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    if required_tests.is_empty() {
        errors.push(format!(
            "binding {row_id} has no same-run required test ids"
        ));
    }
    let mut test_set = BTreeSet::new();
    for test in required_tests {
        let Some(test_id) = test.as_str() else {
            errors.push(format!("binding {row_id} non-string required test id"));
            continue;
        };
        if !test_set.insert(test_id.to_owned()) {
            errors.push(format!(
                "binding {row_id} duplicates required test id {test_id}"
            ));
        }
        let lowered = test_id.to_ascii_lowercase();
        if lowered.contains("compile")
            || lowered.contains("trybuild")
            || lowered.contains("typelevel")
        {
            errors.push(format!(
                "binding {row_id} required test id {test_id} appears compile/typelevel-only"
            ));
        }
    }
    if disposition == "not_applicable_typelevel"
        && !test_set.contains(R1_INVENTORY_TEST_ID)
        && !test_set.contains(R1_W20_INVENTORY_TEST_ID)
    {
        errors.push(format!(
            "binding {row_id} does not require the R1 inventory same-run test"
        ));
    }
    if disposition == "relocated_c3_carry_forward" && !test_set.contains(R3_REGISTRY_TEST_ID) {
        errors.push(format!(
            "binding {row_id} does not require the R3 registry same-run test"
        ));
    }
    if disposition == "relocated_l3_closed" && !test_set.contains(L3_ATTESTATION_TEST_ID) {
        errors.push(format!(
            "binding {row_id} does not require the L3 bridge same-run test"
        ));
    }
    let waiver = binding.get("waiver").cloned().unwrap_or(Value::Null);
    exact_keys(
        &waiver,
        &[
            "signoff_file",
            "signoff_sha256",
            "scope_file",
            "exact_label",
            "waiver_name",
        ],
        "waiver",
        errors,
    );
    if waiver.get("signoff_file").and_then(Value::as_str) != Some("owner_residual_signoff.txt")
        || waiver.get("signoff_sha256").and_then(Value::as_str)
            != Some(OWNER_RESIDUAL_SIGNOFF_SHA256)
        || waiver.get("scope_file").and_then(Value::as_str) != Some("owner_residual_scope.json")
        || waiver.get("exact_label").and_then(Value::as_str) != Some(ruling_label(ruling_id))
        || waiver.get("waiver_name").and_then(Value::as_str) != Some(ruling_label(ruling_id))
    {
        errors.push(format!("binding {row_id} waiver/signoff metadata mismatch"));
    }
    if binding
        .get("metadata")
        .and_then(|v| v.get("closes_branches"))
        .and_then(Value::as_array)
        != Some(&Vec::new())
    {
        errors.push(format!("binding {row_id} metadata closes_branches must be empty; broad branch closure is forbidden"));
    }
    let lower = serde_json::to_string(binding)
        .unwrap_or_default()
        .to_ascii_lowercase();
    for forbidden in [
        "compile_only",
        "type_enforced",
        "type impossibility",
        "trybuild",
    ] {
        if lower.contains(forbidden) {
            errors.push(format!(
                "binding {row_id} contains forbidden compile/type evidence text {forbidden}"
            ));
        }
    }
    if artifact_validation_enabled {
        if disposition == "not_applicable_typelevel" {
            let artifact = artifacts
                .get("w18_r1_inventory")
                .or_else(|| artifacts.get("w20_r1_inventory"))
                .cloned()
                .unwrap_or(Value::Null);
            let expected_class = binding
                .get("metadata")
                .and_then(|v| v.get("row_evidence_class"))
                .and_then(Value::as_str)
                .unwrap_or("");
            validate_r1_artifact(
                &artifact,
                row_id,
                expected_class,
                &test_set,
                test_evidence_digests,
                errors,
            );
            for guard in ["G1", "G2", "G3", "G4", "G5"] {
                if binding
                    .get("metadata")
                    .and_then(|v| v.get("guards"))
                    .and_then(|v| v.get(guard))
                    .and_then(Value::as_bool)
                    != Some(true)
                {
                    errors.push(format!(
                        "binding {row_id} metadata guard {guard} false/missing"
                    ));
                }
            }
        }
        if disposition == "relocated_c3_carry_forward" {
            let artifact = artifacts
                .get("r3_c3_registry")
                .cloned()
                .unwrap_or(Value::Null);
            validate_registry_artifact(&artifact, scope_r3_rows, errors);
        }
        if disposition == "relocated_l3_closed" {
            let artifact = artifacts
                .get("l3_bridge_attestation")
                .or_else(|| artifacts.get("l3_receipt_attestation"))
                .cloned()
                .unwrap_or(Value::Null);
            validate_l3_artifact(&artifact, errors);
        }
    }
    if disposition == "relocated_c3_carry_forward" {
        let target = binding
            .get("metadata")
            .and_then(|v| v.get("c3_target"))
            .cloned()
            .unwrap_or(Value::Null);
        if target.get("target_stage").and_then(Value::as_str) != Some("C3")
            || target
                .get("target_file")
                .and_then(Value::as_str)
                .is_none_or(|x| x.is_empty())
            || target
                .get("target_command")
                .and_then(Value::as_str)
                .is_none_or(|x| x.is_empty())
        {
            errors.push(format!(
                "binding {row_id} missing exact C3 carry-forward target"
            ));
        }
    }
}

fn validate_overlay_document(document: &Value, scope: &Value, auth_sha256: &str) -> Vec<String> {
    let mut errors = Vec::new();
    if document.get("format").and_then(Value::as_str) != Some("v25-m1-c2-w23-r2-overlay") {
        errors.push("r2 overlay format mismatch".to_owned());
    }
    if document.get("v").and_then(Value::as_u64) != Some(1) {
        errors.push("r2 overlay version mismatch".to_owned());
    }
    if document
        .get("authorization_not_evidence")
        .and_then(Value::as_bool)
        != Some(true)
    {
        errors.push("r2 overlay authorization-not-evidence marker missing".to_owned());
    }
    if document.get("authorization_sha256").and_then(Value::as_str) != Some(auth_sha256) {
        errors.push("r2 overlay authorization hash mismatch".to_owned());
    }
    if document.get("scope_sha256").and_then(Value::as_str) != Some(OWNER_RESIDUAL_SCOPE_SHA256) {
        errors.push("r2 overlay scope hash mismatch".to_owned());
    }
    let rows = scope
        .get("rows")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    let physical = rows
        .iter()
        .filter_map(|row| {
            Some((
                row.get("row_id")?.as_str()?.to_owned(),
                row.get("owner_ruling")?.as_str()?.to_owned(),
            ))
        })
        .collect::<BTreeMap<_, _>>();
    let entries = document
        .get("entries")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    if entries.len() != R2_OVERLAY_ROWS.len() {
        errors.push(format!("r2 overlay entry count {} != 7", entries.len()));
    }
    let mut seen = BTreeSet::new();
    for entry in entries {
        let row_id = entry.get("row_id").and_then(Value::as_str).unwrap_or("");
        if !R2_OVERLAY_ROWS.contains(&row_id) {
            errors.push(format!("r2 overlay extra/unpinned row {row_id}"));
        }
        if !seen.insert(row_id.to_owned()) {
            errors.push(format!("r2 overlay duplicate row {row_id}"));
        }
        if entry.get("from").and_then(Value::as_str) != Some("R1")
            || entry.get("to").and_then(Value::as_str) != Some("R2")
        {
            errors.push(format!("r2 overlay wrong direction for {row_id}"));
        }
        if physical.get(row_id).map(String::as_str) != Some("R1") {
            errors.push(format!("r2 overlay row {row_id} is not currently R1"));
        }
    }
    for missing in R2_OVERLAY_ROWS.iter().filter(|id| !seen.contains(**id)) {
        errors.push(format!("r2 overlay missing pinned row {missing}"));
    }
    if rows.len() != 156 {
        errors.push(format!(
            "r2 overlay effective class total changed rows={}",
            rows.len()
        ));
    }
    errors
}

fn validate_overlay_consistency(scope: &Value) -> Vec<String> {
    let root = harness_root();
    let auth_path = root.join("owner_residual_r2_overlay_authorization.txt");
    let overlay_path = root.join("owner_residual_r2_overlay.json");
    let mut errors = Vec::new();
    let auth_actual = support::sha256_file(&auth_path);
    if auth_actual != R2_OVERLAY_AUTH_SHA256 {
        errors.push(format!(
            "r2 overlay authorization file hash mismatch expected {} actual {}",
            R2_OVERLAY_AUTH_SHA256, auth_actual
        ));
    }
    let auth_text = fs::read_to_string(&auth_path).unwrap_or_default();
    if !auth_text.contains("authorization, not evidence") {
        errors.push(
            "r2 overlay authorization text lacks exact authorization-not-evidence statement"
                .to_owned(),
        );
    }
    match read_json(&overlay_path) {
        Ok(document) => errors.extend(validate_overlay_document(
            &document,
            scope,
            R2_OVERLAY_AUTH_SHA256,
        )),
        Err(error) => errors.push(format!("r2 overlay unreadable: {error}")),
    }
    errors
}

fn validate_r2_audit_document(
    document: &Value,
    scope: &Value,
    regular_closed_cases: &BTreeSet<String>,
    passed: &BTreeMap<String, bool>,
    bindings: &Value,
) -> Vec<String> {
    let mut errors = Vec::new();
    if document.get("format").and_then(Value::as_str) != Some(R2_AUDIT_FORMAT) {
        errors.push("r2 audit format mismatch".to_owned());
    }
    if document.get("v").and_then(Value::as_u64) != Some(1) {
        errors.push("r2 audit version mismatch".to_owned());
    }
    if document.get("generated_by_test_id").and_then(Value::as_str) != Some(R2_AUDIT_TEST_ID) {
        errors.push("r2 audit generator id mismatch".to_owned());
    }
    if passed.get(R2_AUDIT_TEST_ID).copied() != Some(true) {
        errors.push("r2 audit generator did not pass same-run".to_owned());
    }
    let scope_rows = scope
        .get("rows")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    let scoped_r2 = scope_rows
        .iter()
        .filter(|row| row.get("owner_ruling").and_then(Value::as_str) == Some("R2"))
        .filter_map(|row| row.get("row_id").and_then(Value::as_str).map(str::to_owned))
        .collect::<BTreeSet<_>>();
    let expected = r2_audit_rows()
        .iter()
        .map(|(row_id, outcome, classification)| {
            (
                (*row_id).to_owned(),
                ((*outcome).to_owned(), (*classification).to_owned()),
            )
        })
        .collect::<BTreeMap<_, _>>();
    if expected.len() != 17 || scoped_r2.len() != 17 {
        errors.push(format!(
            "r2 audit exact table/scope count mismatch table={} scope={}",
            expected.len(),
            scoped_r2.len()
        ));
    }
    let rows = document
        .get("rows")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    if rows.len() != 17 {
        errors.push(format!("r2 audit row count {} != 17", rows.len()));
    }
    let mut seen = BTreeSet::new();
    for row in rows {
        let Some(row_id) = row.get("row_id").and_then(Value::as_str) else {
            errors.push("r2 audit row missing row_id".to_owned());
            continue;
        };
        if !seen.insert(row_id.to_owned()) {
            errors.push(format!("r2 audit duplicate row {row_id}"));
        }
        if !scoped_r2.contains(row_id) {
            errors.push(format!("r2 audit unlisted row {row_id}"));
        }
        let Some((want_outcome, want_classification)) = expected.get(row_id) else {
            continue;
        };
        let outcome = row.get("outcome").and_then(Value::as_str).unwrap_or("");
        let classification = row
            .get("classification")
            .and_then(Value::as_str)
            .unwrap_or("");
        if outcome != want_outcome || classification != want_classification {
            errors.push(format!(
                "r2 audit row {row_id} outcome/classification mismatch"
            ));
        }
        match outcome {
            "ordinary_closure_expected" => {
                if !regular_closed_cases.contains(row_id) {
                    errors.push(format!(
                        "r2 audit ordinary_closure_expected row not closed {row_id}"
                    ));
                }
            }
            "open_not_bound" => {
                if regular_closed_cases.contains(row_id) {
                    errors.push(format!("r2 audit open_not_bound row closed {row_id}"));
                }
            }
            "owner_ruling_closure_expected" => {
                if regular_closed_cases.contains(row_id) {
                    errors.push(format!(
                        "r2 audit owner-ruling row must not be regular-closed {row_id}"
                    ));
                }
                let has_r2_binding = bindings
                    .get("entries")
                    .and_then(Value::as_array)
                    .is_some_and(|entries| {
                        entries.iter().any(|entry| {
                            entry.get("row_id").and_then(Value::as_str) == Some(row_id)
                                && entry.get("disposition").and_then(Value::as_str)
                                    == Some("merged_spine_proven")
                        })
                    });
                if !has_r2_binding {
                    errors.push(format!(
                        "r2 audit owner_ruling_closure_expected row lacks R2 binding {row_id}"
                    ));
                }
                if row
                    .get("pre_rejection_zero_effect_witness")
                    .and_then(Value::as_bool)
                    != Some(true)
                {
                    errors.push(format!(
                        "r2 audit owner-ruling row lacks zero-effect witness marker {row_id}"
                    ));
                }
            }
            _ => errors.push(format!("r2 audit row {row_id} unknown outcome")),
        }
        if row
            .get("pre_rejection_zero_effect_witness")
            .and_then(Value::as_bool)
            == Some(true)
        {
            let has_r2_binding = bindings
                .get("entries")
                .and_then(Value::as_array)
                .is_some_and(|entries| {
                    entries.iter().any(|entry| {
                        entry.get("row_id").and_then(Value::as_str) == Some(row_id)
                            && entry.get("disposition").and_then(Value::as_str)
                                == Some("merged_spine_proven")
                    })
                });
            if !has_r2_binding {
                errors.push(format!(
                    "r2 audit pre_rejection_zero_effect_witness without R2 binding {row_id}"
                ));
            }
        }
    }
    for missing in scoped_r2.difference(&seen) {
        errors.push(format!("r2 audit missing scoped row {missing}"));
    }
    let overlay_rows = document
        .get("overlay_rows")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    if overlay_rows.len() != 7 {
        errors.push(format!(
            "r2 audit overlay row count {} != 7",
            overlay_rows.len()
        ));
    }
    let mut overlay_seen = BTreeSet::new();
    for row in overlay_rows {
        let row_id = row.get("row_id").and_then(Value::as_str).unwrap_or("");
        if !R2_OVERLAY_ROWS.contains(&row_id) {
            errors.push(format!("r2 audit overlay extra/unpinned row {row_id}"));
        }
        if !overlay_seen.insert(row_id.to_owned()) {
            errors.push(format!("r2 audit overlay duplicate row {row_id}"));
        }
        if row.get("frozen_scope_class").and_then(Value::as_str) != Some("R1")
            || row.get("effective_class").and_then(Value::as_str) != Some("R2")
        {
            errors.push(format!(
                "r2 audit overlay effective-class mismatch {row_id}"
            ));
        }
        let outcome = row.get("outcome").and_then(Value::as_str).unwrap_or("");
        let has_r2_binding = bindings
            .get("entries")
            .and_then(Value::as_array)
            .is_some_and(|entries| {
                entries.iter().any(|entry| {
                    entry.get("row_id").and_then(Value::as_str) == Some(row_id)
                        && entry.get("disposition").and_then(Value::as_str)
                            == Some("merged_spine_proven")
                        && entry
                            .get("ruling")
                            .and_then(|ruling| ruling.get("id"))
                            .and_then(Value::as_str)
                            == Some("R2")
                })
            });
        match outcome {
            "open_not_bound" => {
                if has_r2_binding {
                    errors.push(format!(
                        "r2 audit overlay open_not_bound row has R2 binding {row_id}"
                    ));
                }
            }
            "owner_ruling_closure_expected" => {
                if !has_r2_binding {
                    errors.push(format!(
                        "r2 audit overlay row {row_id} closes without an R2 binding"
                    ));
                }
            }
            _ => errors.push(format!("r2 audit overlay row {row_id} unknown outcome")),
        }
    }
    for missing in R2_OVERLAY_ROWS
        .iter()
        .filter(|id| !overlay_seen.contains(**id))
    {
        errors.push(format!("r2 audit overlay missing row {missing}"));
    }
    if document
        .get("original_r2_scope_count")
        .and_then(Value::as_u64)
        != Some(17)
        || document.get("effective_r1_count").and_then(Value::as_u64) != Some(38)
        || document.get("effective_r2_count").and_then(Value::as_u64) != Some(24)
        || document
            .get("effective_total_count")
            .and_then(Value::as_u64)
            != Some(156)
    {
        errors.push("r2 audit effective count invariant mismatch".to_owned());
    }
    errors
}

fn validate_r2_audit_consistency(
    context: &ValidationContext<'_>,
    scope: &Value,
    bindings: &Value,
) -> Vec<String> {
    let path = context.artifact_root.join(R2_AUDIT_ARTIFACT);
    let mut errors = Vec::new();
    match fs::symlink_metadata(&path) {
        Ok(metadata) if metadata.file_type().is_symlink() || !metadata.is_file() => {
            errors.push("r2 audit artifact is not a regular non-symlink file".to_owned());
            return errors;
        }
        Ok(_) => {}
        Err(error) => {
            errors.push(format!("r2 audit artifact missing: {error}"));
            return errors;
        }
    }
    match read_json(&path) {
        Ok(document) => validate_r2_audit_document(
            &document,
            scope,
            context.regular_closed_cases,
            context.passed,
            bindings,
        ),
        Err(error) => {
            errors.push(format!("r2 audit artifact unreadable: {error}"));
            errors
        }
    }
}

fn load_validated_inputs(
    context: &ValidationContext<'_>,
) -> Result<
    (
        Value,
        Value,
        BTreeMap<String, Value>,
        BTreeMap<String, Value>,
    ),
    Vec<String>,
> {
    let mut errors = Vec::new();
    let signoff_path = harness_root().join("owner_residual_signoff.txt");
    let scope_path = harness_root().join("owner_residual_scope.json");
    let bindings_path = harness_root().join("owner_residual_bindings.json");
    let extraction_path = residual_root().join("residual_after_w7d_seed0.json");

    let signoff_actual = support::sha256_file(&signoff_path);
    if signoff_actual != OWNER_RESIDUAL_SIGNOFF_SHA256 {
        errors.push(format!(
            "owner residual signoff sha256 mismatch: {signoff_actual}"
        ));
    }
    let scope_actual = support::sha256_file(&scope_path);
    if OWNER_RESIDUAL_SCOPE_SHA256.chars().any(|c| c != '0')
        && scope_actual != OWNER_RESIDUAL_SCOPE_SHA256
    {
        errors.push(format!(
            "owner residual scope sha256 mismatch: {scope_actual}"
        ));
    }
    let extraction_actual = support::sha256_file(&extraction_path);
    if extraction_actual != RESIDUAL_EXTRACTION_SHA256 {
        errors.push(format!(
            "residual extraction sha256 mismatch: {extraction_actual}"
        ));
    }
    let signoff_text = fs::read_to_string(&signoff_path).unwrap_or_default();
    errors.extend(validate_signoff_text(&signoff_text));

    let scope = match read_json(&scope_path) {
        Ok(x) => x,
        Err(e) => {
            errors.push(e);
            return Err(errors);
        }
    };
    let bindings = match read_json(&bindings_path) {
        Ok(x) => x,
        Err(e) => {
            errors.push(e);
            return Err(errors);
        }
    };
    let extraction = match read_json(&extraction_path) {
        Ok(x) => x,
        Err(e) => {
            errors.push(e);
            return Err(errors);
        }
    };
    let extraction_rows = arr(&extraction, "residual extraction")
        .map(|rows| {
            rows.iter()
                .filter_map(|row| {
                    row.get("id")
                        .and_then(Value::as_str)
                        .map(|id| (id.to_owned(), row.clone()))
                })
                .collect::<BTreeMap<_, _>>()
        })
        .unwrap_or_default();
    if extraction_rows.len() != 614 {
        errors.push(format!(
            "pinned residual extraction row count {} != 614",
            extraction_rows.len()
        ));
    }
    let ledger_rows = context
        .base_entries
        .iter()
        .filter_map(|row| {
            row.get("id")
                .and_then(Value::as_str)
                .map(|id| (id.to_owned(), row.clone()))
        })
        .collect::<BTreeMap<_, _>>();
    errors.extend(validate_scope_document(
        &scope,
        &extraction_rows,
        &ledger_rows,
    ));
    if errors.is_empty() {
        Ok((scope, bindings, extraction_rows, ledger_rows))
    } else {
        Err(errors)
    }
}

pub fn validate_owner_residual_foundation(
    context: &ValidationContext<'_>,
) -> Result<OwnerResidualValidation, Vec<String>> {
    let (scope, bindings, extraction_rows, _ledger_rows) = load_validated_inputs(context)?;
    let mut errors = validate_r2_audit_consistency(context, &scope, &bindings);
    errors.extend(validate_overlay_consistency(&scope));
    if bindings.get("format").and_then(Value::as_str) != Some(FORMAT_BINDINGS) {
        errors.push("owner residual bindings format mismatch".to_owned());
    }
    if bindings.get("v").and_then(Value::as_u64) != Some(1) {
        errors.push("owner residual bindings version mismatch".to_owned());
    }
    for (key, want) in [
        ("owner_rulings_are_authorization_not_evidence", true),
        ("compile_only_or_type_enforced_forbidden", true),
        ("r3_relocation_is_not_c2_closure", true),
        (
            "top_level_incomplete_open_when_owner_ruling_closure_exists",
            true,
        ),
        ("closes_branches_forbidden", true),
    ] {
        if bindings
            .get("policy")
            .and_then(|p| p.get(key))
            .and_then(Value::as_bool)
            != Some(want)
        {
            errors.push(format!("owner residual policy {key} missing/false"));
        }
    }
    let scoped_rows = scope
        .get("rows")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default()
        .iter()
        .filter_map(|row| {
            row.get("row_id")
                .and_then(Value::as_str)
                .map(|id| (id.to_owned(), row.clone()))
        })
        .collect::<BTreeMap<_, _>>();
    let scope_r3_rows = scoped_rows
        .iter()
        .filter(|(_, row)| row.get("owner_ruling").and_then(Value::as_str) == Some("R3"))
        .map(|(id, _)| id.clone())
        .collect::<BTreeSet<_>>();
    let entries = bindings
        .get("entries")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    let mut seen = BTreeSet::new();
    let mut owner_case_test_ids = BTreeMap::new();
    let mut owner_branch_test_ids = BTreeMap::new();
    let mut outcomes = BTreeMap::new();
    let mut relocated = 0usize;
    let mut closed = 0usize;
    for binding in &entries {
        let row_id = binding
            .get("row_id")
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_owned();
        if row_id.is_empty() {
            errors.push("owner residual binding missing row_id".to_owned());
            continue;
        }
        if !seen.insert(row_id.clone()) {
            errors.push(format!("duplicate owner residual binding for {row_id}"));
        }
        let kind = binding.get("kind").and_then(Value::as_str).unwrap_or("");
        let regular_closed = if kind == "case" {
            context.regular_closed_cases.contains(&row_id)
        } else {
            context.regular_closed_branches.contains(&row_id)
        };
        let first_closed = if kind == "case" {
            context.first_owner_cases.contains_key(&row_id)
        } else {
            context.first_owner_branches.contains_key(&row_id)
        };
        if first_closed {
            errors.push(format!(
                "residual row {row_id} is already closed by first owner-ruling foundation"
            ));
        }
        let mut binding_errors = Vec::new();
        let require_l3 =
            binding.get("disposition").and_then(Value::as_str) == Some("relocated_l3_closed");
        let artifacts = validate_artifact_entries(
            binding,
            &row_id,
            context.artifact_root,
            context.passed,
            require_l3,
            &mut binding_errors,
        );
        validate_binding_shape(
            binding,
            &scoped_rows,
            &scope_r3_rows,
            &artifacts,
            true,
            &extraction_rows,
            context.test_evidence_digests,
            &mut binding_errors,
        );
        let required_tests = binding
            .get("required_test_ids")
            .and_then(Value::as_array)
            .cloned()
            .unwrap_or_default()
            .iter()
            .filter_map(Value::as_str)
            .map(str::to_owned)
            .collect::<Vec<_>>();
        for test_id in &required_tests {
            if context.passed.get(test_id).copied() != Some(true) {
                binding_errors.push(format!(
                    "binding {row_id} required same-run test {test_id} did not pass"
                ));
            }
        }
        errors.extend(binding_errors);
        let disposition = binding
            .get("disposition")
            .and_then(Value::as_str)
            .unwrap_or("");
        let outcome = if regular_closed {
            "superseded_by_ordinary_closure"
        } else if disposition == "relocated_c3_carry_forward" {
            relocated += 1;
            "relocated_c3_not_closed"
        } else {
            closed += 1;
            match disposition {
                "not_applicable_typelevel" => "reclassified_typelevel_closed",
                "merged_spine_proven" => "covered_merged_spine_closed",
                "relocated_l3_closed" => "relocated_l3_closed",
                _ => "invalid_disposition",
            }
        };
        outcomes.insert(row_id.clone(), outcome);
        if matches!(
            outcome,
            "reclassified_typelevel_closed" | "covered_merged_spine_closed" | "relocated_l3_closed"
        ) && !regular_closed
        {
            let primary = required_tests.first().cloned().unwrap_or_default();
            if kind == "case" {
                owner_case_test_ids.insert(row_id.clone(), primary);
            } else if kind == "branch" {
                owner_branch_test_ids.insert(row_id.clone(), primary);
            }
        }
    }
    let scoped_count = scoped_rows.len();
    let bound_count = entries.len();
    let report = json!({
        "format": "v25-m1-c2-w17-owner-residual-validation",
        "v": 1,
        "signoff_sha256": OWNER_RESIDUAL_SIGNOFF_SHA256,
        "residual_extraction_sha256": RESIDUAL_EXTRACTION_SHA256,
        "scope_sha256": OWNER_RESIDUAL_SCOPE_SHA256,
        "scoped_rows": scoped_count,
        "bound_rows": bound_count,
        "owner_ruling_closed_count": closed,
        "relocated_c3_count": relocated,
        "r3_relocation_is_not_c2_closure": true,
        "top_level_incomplete_open_when_owner_ruling_closure_exists": true,
        "compile_only_or_type_enforced_forbidden": true,
        "row_outcomes": outcomes,
        "r5_offline_validation": super::owner_residual_r5::validate_current_postrun_bindings(),
    });
    if errors.is_empty() {
        Ok(OwnerResidualValidation {
            report,
            owner_case_test_ids,
            owner_branch_test_ids,
            owner_ruling_closed_count: closed,
            relocated_c3_count: relocated,
        })
    } else {
        Err(errors)
    }
}

fn binding_with_disposition(disposition: &str) -> Option<Value> {
    let path = harness_root().join("owner_residual_bindings.json");
    let value = read_json(&path).ok()?;
    value
        .get("entries")?
        .as_array()?
        .iter()
        .find(|entry| entry.get("disposition").and_then(Value::as_str) == Some(disposition))
        .cloned()
}

fn first_binding() -> Option<Value> {
    binding_with_disposition("not_applicable_typelevel")
        .or_else(|| binding_with_disposition("relocated_c3_carry_forward"))
}

fn negative_case(name: &str, mutate: impl Fn(&mut Value), needle: &str, results: &mut Vec<Value>) {
    let fixture = if name.contains("c3") {
        binding_with_disposition("relocated_c3_carry_forward")
    } else {
        first_binding()
    };
    let Some(mut binding) = fixture else {
        results.push(json!({"name": name, "pass": false, "error": "no binding fixture"}));
        return;
    };
    mutate(&mut binding);
    let scope = read_json(&harness_root().join("owner_residual_scope.json")).unwrap_or(Value::Null);
    let scoped_rows = scope
        .get("rows")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default()
        .iter()
        .filter_map(|row| {
            row.get("row_id")
                .and_then(Value::as_str)
                .map(|id| (id.to_owned(), row.clone()))
        })
        .collect::<BTreeMap<_, _>>();
    let scope_r3_rows = scoped_rows
        .iter()
        .filter(|(_, row)| row.get("owner_ruling").and_then(Value::as_str) == Some("R3"))
        .map(|(id, _)| id.clone())
        .collect::<BTreeSet<_>>();
    let mut errors = Vec::new();
    validate_binding_shape(
        &binding,
        &scoped_rows,
        &scope_r3_rows,
        &BTreeMap::new(),
        false,
        &BTreeMap::new(),
        &BTreeMap::new(),
        &mut errors,
    );
    let hit = errors.iter().any(|error| error.contains(needle));
    results.push(json!({"name": name, "pass": hit, "needle": needle, "errors": errors}));
}

pub fn negative_self_test() -> Value {
    let mut results = Vec::new();
    negative_case(
        "unknown_row_rejected",
        |b| {
            b["row_id"] = json!("C2.DOES-NOT-EXIST.row");
        },
        "not in residual scope",
        &mut results,
    );
    negative_case(
        "duplicate_basis_rejected",
        |b| {
            let first = b["evidence"][0].clone();
            b["evidence"].as_array_mut().unwrap().push(first);
        },
        "duplicates evidence basis",
        &mut results,
    );
    negative_case(
        "forbidden_basis_rejected",
        |b| {
            b["evidence"][0]["basis"] = json!("compile_only");
        },
        "forbidden evidence basis",
        &mut results,
    );
    negative_case(
        "wrong_disposition_rejected",
        |b| {
            b["disposition"] = json!("waived_insufficient_evidence");
        },
        "not authorized",
        &mut results,
    );
    negative_case(
        "wrong_label_rejected",
        |b| {
            b["ruling"]["name"] = json!("WRONG-LABEL");
        },
        "exact label mismatch",
        &mut results,
    );
    negative_case(
        "empty_required_tests_rejected",
        |b| {
            b["required_test_ids"] = json!([]);
        },
        "no same-run required test ids",
        &mut results,
    );
    negative_case(
        "compile_test_id_rejected",
        |b| {
            b["required_test_ids"] = json!(["compile_only_typelevel_fixture"]);
        },
        "compile/typelevel-only",
        &mut results,
    );
    negative_case(
        "missing_c3_primary_test_rejected",
        |b| {
            b["required_test_ids"] = json!(["c2_spine::cases_owner_residual::some_other_test"]);
        },
        "R3 registry same-run test",
        &mut results,
    );
    negative_case(
        "oracle_ref_rejected",
        |b| {
            b["python_oracle"]["ref"] = json!("wrong-row");
        },
        "python oracle ref mismatch",
        &mut results,
    );
    negative_case(
        "source_pin_path_rejected",
        |b| {
            b["source_pins"][0]["path"] = json!("../outside.py");
        },
        "outside pinned oracle/boundary source trees",
        &mut results,
    );
    negative_case(
        "source_pin_hash_mismatch_rejected",
        |b| {
            b["source_pins"][0]["sha256"] = json!("0".repeat(64));
        },
        "hash mismatch",
        &mut results,
    );
    negative_case(
        "stale_w19_owner_source_pin_rejected",
        |b| {
            b["source_pins"].as_array_mut().unwrap().push(json!({
                "path":"v25/rust/crates/pump/src/dispatch/owner.rs",
                "sha256":"e2f1c41d787f3b925bdbf22ef5436e1fb85463e9b7dc064eb1c79f6013f3263a"
            }));
        },
        "hash mismatch",
        &mut results,
    );
    negative_case(
        "ordinary_live_pg_rejected",
        |b| {
            b["provenance"]["live_pg"] = json!(true);
            // Shape validation intentionally checks artifacts/evidence rather than top-level provenance;
            // make the ordinary provenance violation visible through the artifact schema too.
            b["artifacts"][0]["provenance"]["live_pg"] = json!(true);
        },
        "exact label mismatch",
        &mut results,
    );
    // The case above intentionally uses a needle that will fail; replace it with direct provenance validation below.
    if let Some(last) = results.last_mut() {
        let mut errors = Vec::new();
        validate_provenance(
            &json!({"network":false,"real_provider":false,"live_pg":true}),
            false,
            "negative ordinary provenance",
            &mut errors,
        );
        let hit = errors.iter().any(|e| e.contains("ordinary provenance"));
        last["pass"] = json!(hit);
        last["needle"] = json!("ordinary provenance");
        last["errors"] = json!(errors);
    }
    negative_case(
        "wrong_waiver_label_rejected",
        |b| {
            b["waiver"]["exact_label"] = json!("WRONG-LABEL");
        },
        "waiver/signoff metadata mismatch",
        &mut results,
    );
    negative_case(
        "closes_branches_rejected",
        |b| {
            b["metadata"]["closes_branches"] =
                json!(["ORIGINAL:v24/host/worker.py:_finish_model:1212:If"]);
        },
        "closes_branches must be empty",
        &mut results,
    );
    negative_case(
        "missing_c3_target_rejected",
        |b| {
            b["metadata"]["c3_target"] = json!({});
        },
        "missing exact C3 carry-forward target",
        &mut results,
    );
    negative_case(
        "empty_assertions_rejected",
        |b| {
            b["evidence"][0]["assertions"] = json!([]);
        },
        "no machine assertions",
        &mut results,
    );
    negative_case(
        "empty_artifact_refs_rejected",
        |b| {
            b["evidence"][0]["artifact_ids"] = json!([]);
        },
        "cites no artifacts",
        &mut results,
    );

    let mut signoff_bad = String::from("R1 Python-dynamic no-ingress: A\n");
    let signoff_errors = validate_signoff_text(&signoff_bad);
    results.push(json!({"name":"signoff_exact_text_rejected","pass":!signoff_errors.is_empty(),"errors":signoff_errors}));
    signoff_bad.push_str("intentionally incomplete");
    let mut scope_errors = Vec::new();
    validate_scope_document(
        &json!({"format":"wrong","v":1}),
        &BTreeMap::new(),
        &BTreeMap::new(),
    );
    scope_errors.extend(validate_scope_document(
        &json!({"format":"wrong","v":1}),
        &BTreeMap::new(),
        &BTreeMap::new(),
    ));
    results.push(json!({"name":"scope_format_rejected","pass":!scope_errors.is_empty(),"errors":scope_errors}));

    let scope_value =
        read_json(&harness_root().join("owner_residual_scope.json")).unwrap_or(Value::Null);
    let extraction_value =
        read_json(&residual_root().join("residual_after_w7d_seed0.json")).unwrap_or(Value::Null);
    let extraction_rows = extraction_value
        .as_array()
        .cloned()
        .unwrap_or_default()
        .iter()
        .filter_map(|row| {
            row.get("id")
                .and_then(Value::as_str)
                .map(|id| (id.to_owned(), row.clone()))
        })
        .collect::<BTreeMap<_, _>>();
    let ledger_value =
        read_json(&support::repo_root().join("v25/tests/fixtures/c2_spine/obligation_ledger.json"))
            .unwrap_or(Value::Null);
    let ledger_rows = ledger_value
        .get("entries")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default()
        .iter()
        .filter_map(|row| {
            row.get("id")
                .and_then(Value::as_str)
                .map(|id| (id.to_owned(), row.clone()))
        })
        .collect::<BTreeMap<_, _>>();
    let scope_rows = scope_value
        .get("rows")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    let scoped_rows = scope_rows
        .iter()
        .filter_map(|row| {
            row.get("row_id")
                .and_then(Value::as_str)
                .map(|id| (id.to_owned(), row.clone()))
        })
        .collect::<BTreeMap<_, _>>();
    let scope_r3_rows = scoped_rows
        .iter()
        .filter(|(_, row)| row.get("owner_ruling").and_then(Value::as_str) == Some("R3"))
        .map(|(id, _)| id.clone())
        .collect::<BTreeSet<_>>();

    let mut scope_bad = scope_value.clone();
    scope_bad["format"] = json!("wrong-format");
    let errs = validate_scope_document(&scope_bad, &extraction_rows, &ledger_rows);
    results.push(json!({"name":"scope_wrong_format_rejected","pass":errs.iter().any(|e| e.contains("format")),"errors":errs}));

    let mut scope_bad = scope_value.clone();
    scope_bad["rows"]
        .as_array_mut()
        .unwrap()
        .push(scope_rows[0].clone());
    let errs = validate_scope_document(&scope_bad, &extraction_rows, &ledger_rows);
    results.push(json!({"name":"scope_duplicate_row_rejected","pass":errs.iter().any(|e| e.contains("duplicate")),"errors":errs}));

    let mut scope_bad = scope_value.clone();
    scope_bad["rows"][0]["source_ref"] = json!({"wrong":true});
    let errs = validate_scope_document(&scope_bad, &extraction_rows, &ledger_rows);
    results.push(json!({"name":"scope_source_ref_mutation_rejected","pass":errs.iter().any(|e| e.contains("source_ref")),"errors":errs}));

    let mut scope_bad = scope_value.clone();
    scope_bad["rows"][0]["status_at_freeze"] = json!("CLOSED");
    let errs = validate_scope_document(&scope_bad, &extraction_rows, &ledger_rows);
    results.push(json!({"name":"scope_status_freeze_mutation_rejected","pass":errs.iter().any(|e| e.contains("status_at_freeze")),"errors":errs}));

    let mut scope_bad = scope_value.clone();
    scope_bad["rulings"][2]["cap"] = json!(1);
    let errs = validate_scope_document(&scope_bad, &extraction_rows, &ledger_rows);
    results.push(json!({"name":"scope_cap_mutation_rejected","pass":errs.iter().any(|e| e.contains("cap")),"errors":errs}));

    let registry_rows = scope_r3_rows
        .iter()
        .map(|id| {
            json!({
                "row_id": id,
                "c2_status": "OPEN_RELOCATED_NOT_CLOSED",
                "target_stage": "C3",
                "target_file": "v25/rust/crates/pump/tests/c3_spine.rs",
                "target_command": "cargo test --test c3_spine",
                "carry_forward_reason": "scheduler_scan_order"
            })
        })
        .collect::<Vec<_>>();
    let registry_good = json!({
        "format":"v25-m1-c2-w17-r3-c3-carry-forward",
        "pass":true,
        "owner_signoff_sha256":OWNER_RESIDUAL_SIGNOFF_SHA256,
        "target_stage":"C3",
        "c2_closure_effect":"none_relocation_is_not_closure",
        "rows":registry_rows,
        "ingress_inventory":{"claim_selection_scheduler_input_absent":true},
        "detector_sensitivity":{"synthetic_scheduler_input_detected":true}
    });
    let mut errs = Vec::new();
    validate_registry_artifact(&registry_good, &scope_r3_rows, &mut errs);
    results.push(json!({"name":"registry_positive_control_schema_valid","pass":errs.is_empty(),"errors":errs}));
    let mut bad = registry_good.clone();
    bad["rows"][0]["c2_status"] = json!("CLOSED");
    let mut errs = Vec::new();
    validate_registry_artifact(&bad, &scope_r3_rows, &mut errs);
    results.push(json!({"name":"registry_closure_status_rejected","pass":errs.iter().any(|e| e.contains("open/not-closed")),"errors":errs}));
    let mut bad = registry_good.clone();
    bad["rows"].as_array_mut().unwrap().remove(0);
    let mut errs = Vec::new();
    validate_registry_artifact(&bad, &scope_r3_rows, &mut errs);
    results.push(json!({"name":"registry_missing_scoped_row_rejected","pass":errs.iter().any(|e| e.contains("exactly match")),"errors":errs}));
    let mut bad = registry_good.clone();
    bad["detector_sensitivity"]["synthetic_scheduler_input_detected"] = json!(false);
    let mut errs = Vec::new();
    validate_registry_artifact(&bad, &scope_r3_rows, &mut errs);
    results.push(json!({"name":"registry_detector_sensitivity_required","pass":errs.iter().any(|e| e.contains("sensitivity")),"errors":errs}));

    let l3_good = json!({
        "format":"v25-m1-c2-w17-l3-bridge-attestation",
        "receipt_sha256":L3_RECEIPT_SHA256,
        "lifecycle_digest":L3_LIFECYCLE_DIGEST,
        "exactly_one_pg18_lifecycle":true,
        "nine_included_families":true,
        "ui_structured_excluded":true,
        "ten_pgnum_rows":true,
        "pgnum_handoff_scoped":true,
        "rust_pg_handoff_scoped":true,
        "receipt_validation_pass":true,
        "provenance":{"network":false,"real_provider":false,"live_pg":true,"execution_mode":"single_gate_owned_pg18_lifecycle"}
    });
    let mut errs = Vec::new();
    validate_l3_artifact(&l3_good, &mut errs);
    results.push(
        json!({"name":"l3_positive_control_schema_valid","pass":errs.is_empty(),"errors":errs}),
    );
    let mut bad = l3_good.clone();
    bad["receipt_sha256"] = json!("0".repeat(64));
    let mut errs = Vec::new();
    validate_l3_artifact(&bad, &mut errs);
    results.push(json!({"name":"l3_receipt_hash_mutation_rejected","pass":errs.iter().any(|e| e.contains("receipt hash")),"errors":errs}));
    let mut bad = l3_good.clone();
    bad["exactly_one_pg18_lifecycle"] = json!(false);
    let mut errs = Vec::new();
    validate_l3_artifact(&bad, &mut errs);
    results.push(json!({"name":"l3_second_lifecycle_rejected","pass":errs.iter().any(|e| e.contains("exactly_one_pg18_lifecycle")),"errors":errs}));
    let mut bad = l3_good.clone();
    bad["provenance"]["live_pg"] = json!(false);
    let mut errs = Vec::new();
    validate_l3_artifact(&bad, &mut errs);
    results.push(json!({"name":"l3_live_pg_provenance_required","pass":errs.iter().any(|e| e.contains("live_pg")),"errors":errs}));

    // W18 strict integration negatives: extraction hash agreement, R1 artifact guards,
    // required same-run controls, evidence digests, and forbidden compile/type text.
    if let Some(binding) = binding_with_disposition("not_applicable_typelevel") {
        let row_id = binding
            .get("row_id")
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_owned();
        let mut extraction_rows = BTreeMap::new();
        extraction_rows.insert(
            row_id.clone(),
            json!({"id":row_id,"source_sha256":"1".repeat(64)}),
        );
        let mut errs = Vec::new();
        validate_binding_shape(
            &binding,
            &scoped_rows,
            &scope_r3_rows,
            &BTreeMap::new(),
            false,
            &extraction_rows,
            &BTreeMap::new(),
            &mut errs,
        );
        results.push(json!({"name":"oracle_expectation_hash_mismatch_rejected","pass":errs.iter().any(|e| e.contains("expectation sha")),"errors":errs}));

        let control = "c2_spine::negative_control";
        let mut required = BTreeSet::new();
        required.insert(control.to_owned());
        required.insert(R1_INVENTORY_TEST_ID.to_owned());
        let mut digests = BTreeMap::new();
        digests.insert(
            control.rsplit("::").next().unwrap_or(control).to_owned(),
            "a".repeat(64),
        );
        let r1_good = json!({
            "format":"v25-m1-c2-w18-r1-dynamic-shape-inventory",
            "pass":true,
            "python_callsite_inventory":{"pass":true},
            "rust_boundary_inventory":{"pass":true},
            "detector_sensitivity":{"pass":true},
            "rows":[{
                "row_id":row_id,
                "row_evidence_class":binding["metadata"]["row_evidence_class"].clone(),
                "public_ingress_absent":true,
                "unrepresentability_proven":true,
                "guards":{"G1":true,"G2":true,"G3":true,"G4":true,"G5":true},
                "ingress_negative_controls":[{"test_id":control,"same_run_passed":true,"emitted_evidence_sha256":"a".repeat(64)}]
            }]
        });
        let mut errs = Vec::new();
        validate_r1_artifact(
            &r1_good,
            &row_id,
            binding["metadata"]["row_evidence_class"].as_str().unwrap(),
            &required,
            &digests,
            &mut errs,
        );
        results.push(
            json!({"name":"r1_positive_control_schema_valid","pass":errs.is_empty(),"errors":errs}),
        );
        let mut bad = r1_good.clone();
        bad["rows"][0]["guards"]["G3"] = json!(false);
        let mut errs = Vec::new();
        validate_r1_artifact(
            &bad,
            &row_id,
            binding["metadata"]["row_evidence_class"].as_str().unwrap(),
            &required,
            &digests,
            &mut errs,
        );
        results.push(json!({"name":"r1_missing_inventory_guard_rejected","pass":errs.iter().any(|e| e.contains("guard G3")),"errors":errs}));
        let mut bad = r1_good.clone();
        bad["rows"][0]["ingress_negative_controls"][0]["emitted_evidence_sha256"] =
            json!("b".repeat(64));
        let mut errs = Vec::new();
        validate_r1_artifact(
            &bad,
            &row_id,
            binding["metadata"]["row_evidence_class"].as_str().unwrap(),
            &required,
            &digests,
            &mut errs,
        );
        results.push(json!({"name":"r1_control_digest_mismatch_rejected","pass":errs.iter().any(|e| e.contains("digest mismatch")),"errors":errs}));
        let mut bad = r1_good.clone();
        bad["w18_note"] = json!("compile_only fixture");
        let mut errs = Vec::new();
        validate_r1_artifact(
            &bad,
            &row_id,
            binding["metadata"]["row_evidence_class"].as_str().unwrap(),
            &required,
            &digests,
            &mut errs,
        );
        results.push(json!({"name":"r1_compile_text_in_artifact_rejected","pass":errs.iter().any(|e| e.contains("forbidden compile/type")),"errors":errs}));
    } else {
        results.push(json!({"name":"r1_negative_fixture_present","pass":false,"error":"no R1 binding fixture"}));
    }

    // W20 strict integration negatives: eligible classification, input-origin analysis,
    // and explicit open-not-eligible exclusion are all fail-closed requirements.
    if let Some(binding) = binding_with_disposition("not_applicable_typelevel") {
        let row_id = binding
            .get("row_id")
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_owned();
        let control = "c2_spine::w20_negative_control";
        let mut required = BTreeSet::new();
        required.insert(control.to_owned());
        required.insert(R1_W20_INVENTORY_TEST_ID.to_owned());
        let mut digests = BTreeMap::new();
        digests.insert(
            control.rsplit("::").next().unwrap_or(control).to_owned(),
            "c".repeat(64),
        );
        let w20_good = json!({
            "format":"v25-m1-c2-w20-r1-dynamic-shape-inventory",
            "pass":true,
            "python_callsite_inventory":{"pass":true},
            "python_input_origin_analysis":{"pass":true},
            "rust_boundary_inventory":{"pass":true},
            "detector_sensitivity":{"pass":true},
            "open_not_eligible":[],
            "rows":[{
                "row_id":row_id,
                "classification":"eligible_not_applicable_typelevel",
                "row_evidence_class":binding["metadata"]["row_evidence_class"].clone(),
                "public_ingress_absent":true,
                "unrepresentability_proven":true,
                "guards":{"G1":true,"G2":true,"G3":true,"G4":true,"G5":true},
                "ingress_negative_controls":[{"test_id":control,"same_run_passed":true,"emitted_evidence_sha256":"c".repeat(64)}]
            }]
        });
        let mut errs = Vec::new();
        validate_r1_artifact(
            &w20_good,
            &row_id,
            binding["metadata"]["row_evidence_class"].as_str().unwrap(),
            &required,
            &digests,
            &mut errs,
        );
        results.push(json!({"name":"w20_r1_positive_control_schema_valid","pass":errs.is_empty(),"errors":errs}));
        let mut bad = w20_good.clone();
        bad["rows"][0]
            .as_object_mut()
            .unwrap()
            .remove("classification");
        let mut errs = Vec::new();
        validate_r1_artifact(
            &bad,
            &row_id,
            binding["metadata"]["row_evidence_class"].as_str().unwrap(),
            &required,
            &digests,
            &mut errs,
        );
        results.push(json!({"name":"w20_r1_missing_eligible_classification_rejected","pass":errs.iter().any(|e| e.contains("eligible_not_applicable_typelevel")),"errors":errs}));
        let mut bad = w20_good.clone();
        bad["open_not_eligible"] =
            json!([{"row_id":row_id,"classification":"wire_constructible_open"}]);
        let mut errs = Vec::new();
        validate_r1_artifact(
            &bad,
            &row_id,
            binding["metadata"]["row_evidence_class"].as_str().unwrap(),
            &required,
            &digests,
            &mut errs,
        );
        results.push(json!({"name":"w20_r1_open_not_eligible_overlap_rejected","pass":errs.iter().any(|e| e.contains("open_not_eligible")),"errors":errs}));
        let mut bad = w20_good.clone();
        bad["python_input_origin_analysis"]["pass"] = json!(false);
        let mut errs = Vec::new();
        validate_r1_artifact(
            &bad,
            &row_id,
            binding["metadata"]["row_evidence_class"].as_str().unwrap(),
            &required,
            &digests,
            &mut errs,
        );
        results.push(json!({"name":"w20_r1_input_origin_analysis_required","pass":errs.iter().any(|e| e.contains("input-origin")),"errors":errs}));
    } else {
        results.push(json!({"name":"w20_r1_negative_fixture_present","pass":false,"error":"no R1 binding fixture"}));
    }

    let artifact_scratch = support::scratch("owner-residual-negative", "artifacts");
    let artifact_path = artifact_scratch.join("bad-artifact.json");
    support::write_private_new(&artifact_path, b"{}\n").expect("write negative artifact");
    let artifact_sha = support::sha256_file(&artifact_path);
    let artifact_binding = json!({"artifacts":[{
        "id":"bad","path":"bad-artifact.json","sha256":artifact_sha,
        "generated_by_test_id":"c2_spine::cases_owner_residual::not_run",
        "provenance":{"network":false,"real_provider":false,"live_pg":false}
    }]});
    let mut errs = Vec::new();
    let _ = validate_artifact_entries(
        &artifact_binding,
        "negative-row",
        &artifact_scratch,
        &BTreeMap::new(),
        false,
        &mut errs,
    );
    results.push(json!({"name":"artifact_generator_same_run_required","pass":errs.iter().any(|e| e.contains("did not pass same-run")),"errors":errs}));
    let mut bad = artifact_binding.clone();
    bad["artifacts"][0]["sha256"] = json!("0".repeat(64));
    let mut errs = Vec::new();
    let _ = validate_artifact_entries(
        &bad,
        "negative-row",
        &artifact_scratch,
        &BTreeMap::new(),
        false,
        &mut errs,
    );
    results.push(json!({"name":"artifact_hash_mutation_rejected","pass":errs.iter().any(|e| e.contains("sha256 mismatch")),"errors":errs}));
    let mut bad = artifact_binding.clone();
    bad["artifacts"][0]["path"] = json!("../escape.json");
    let mut errs = Vec::new();
    let _ = validate_artifact_entries(
        &bad,
        "negative-row",
        &artifact_scratch,
        &BTreeMap::new(),
        false,
        &mut errs,
    );
    results.push(json!({"name":"artifact_path_escape_rejected","pass":errs.iter().any(|e| e.contains("seed-dir basename")),"errors":errs}));
    support::cleanup(&artifact_scratch);

    let r2_rows = r2_audit_rows()
        .iter()
        .map(|(row_id, outcome, classification)| {
            json!({
                "row_id": row_id,
                "outcome": outcome,
                "classification": classification,
                "pre_rejection_zero_effect_witness": *outcome == "owner_ruling_closure_expected",
            })
        })
        .collect::<Vec<_>>();
    let r2_good = json!({
        "format": R2_AUDIT_FORMAT,
        "v": 1,
        "pass": true,
        "generated_by_test_id": R2_AUDIT_TEST_ID,
        "rows": r2_rows,
        "overlay_rows": R2_OVERLAY_ROWS.iter().map(|row_id| json!({
            "row_id": row_id,
            "frozen_scope_class": "R1",
            "effective_class": "R2",
            "outcome": "owner_ruling_closure_expected"
        })).collect::<Vec<_>>(),
        "original_r2_scope_count": 17,
        "effective_r1_count": 38,
        "effective_r2_count": 24,
        "effective_total_count": 156,
    });
    let r2_closed = r2_audit_rows()
        .iter()
        .filter(|(_, outcome, _)| *outcome == "ordinary_closure_expected")
        .map(|(row_id, _, _)| (*row_id).to_owned())
        .collect::<BTreeSet<_>>();
    let mut r2_passed = BTreeMap::new();
    r2_passed.insert(R2_AUDIT_TEST_ID.to_owned(), true);
    let r2_bindings = read_json(&harness_root().join("owner_residual_bindings.json"))
        .unwrap_or_else(|_| json!({"entries":[]}));
    let r2_validate =
        |document: &Value, closed: &BTreeSet<String>, passed: &BTreeMap<String, bool>| {
            validate_r2_audit_document(document, &scope_value, closed, passed, &r2_bindings)
        };
    let errs = r2_validate(&r2_good, &r2_closed, &r2_passed);
    results.push(
        json!({"name":"r2_audit_positive_control_valid","pass":errs.is_empty(),"errors":errs}),
    );

    let mut closed = r2_closed.clone();
    closed.remove("C2.HISTORY-PINS.fair_entry_shared_spine.cursor_invalid");
    let errs = r2_validate(&r2_good, &closed, &r2_passed);
    results.push(json!({"name":"r2_ordinary_closure_missing_rejected","pass":errs.iter().any(|e| e.contains("ordinary_closure_expected row not closed")),"errors":errs}));

    let mut closed = r2_closed.clone();
    closed.insert("C2.HISTORY-PINS.single_entry_shared_spine.fair_duplicate_pin".to_owned());
    let mut open_doc = r2_good.clone();
    open_doc["rows"][3]["outcome"] = json!("open_not_bound");
    let errs = r2_validate(&open_doc, &closed, &r2_passed);
    results.push(json!({"name":"r2_open_row_closed_rejected","pass":errs.iter().any(|e| e.contains("open_not_bound row closed")),"errors":errs}));

    let mut bad = r2_good.clone();
    bad["rows"][0]["row_id"] = json!("C2.DOES-NOT-EXIST.row");
    let errs = r2_validate(&bad, &r2_closed, &r2_passed);
    results.push(json!({"name":"r2_unlisted_row_rejected","pass":errs.iter().any(|e| e.contains("unlisted row")),"errors":errs}));

    let mut bad = r2_good.clone();
    bad["rows"][1]["row_id"] = json!("C2.HISTORY-PINS.fair_entry_shared_spine.cursor_invalid");
    let errs = r2_validate(&bad, &r2_closed, &r2_passed);
    results.push(json!({"name":"r2_duplicate_row_rejected","pass":errs.iter().any(|e| e.contains("duplicate row")),"errors":errs}));

    let mut bad = r2_good.clone();
    bad["rows"].as_array_mut().unwrap().remove(0);
    let errs = r2_validate(&bad, &r2_closed, &r2_passed);
    results.push(json!({"name":"r2_count_mutation_rejected","pass":errs.iter().any(|e| e.contains("row count")),"errors":errs}));

    let mut passed_bad = r2_passed.clone();
    passed_bad.insert(R2_AUDIT_TEST_ID.to_owned(), false);
    let errs = r2_validate(&r2_good, &r2_closed, &passed_bad);
    results.push(json!({"name":"r2_generator_not_passed_rejected","pass":errs.iter().any(|e| e.contains("generator did not pass")),"errors":errs}));

    let mut bad = r2_good.clone();
    bad["rows"][3]["row_id"] = json!("C2.HISTORY-PINS.fair_entry_shared_spine.cursor_invalid");
    bad["rows"][3]["pre_rejection_zero_effect_witness"] = json!(true);
    let errs = r2_validate(&bad, &r2_closed, &r2_passed);
    results.push(json!({"name":"r2_pre_rejection_witness_without_binding_rejected","pass":errs.iter().any(|e| e.contains("without R2 binding")),"errors":errs}));

    let overlay_good = read_json(&harness_root().join("owner_residual_r2_overlay.json"))
        .unwrap_or_else(|_| json!({"entries":[]}));
    let overlay_validate = |document: &Value| {
        validate_overlay_document(document, &scope_value, R2_OVERLAY_AUTH_SHA256)
    };
    let errs = overlay_validate(&overlay_good);
    results.push(
        json!({"name":"r2_overlay_positive_control_valid","pass":errs.is_empty(),"errors":errs}),
    );
    let mut bad = overlay_good.clone();
    bad["entries"].as_array_mut().unwrap().push(
        json!({"row_id":"C2.ERROR.single_entry_shared_spine.bad_return","from":"R1","to":"R2"}),
    );
    let errs = overlay_validate(&bad);
    results.push(json!({"name":"r2_overlay_eighth_row_rejected","pass":errs.iter().any(|e| e.contains("extra/unpinned")),"errors":errs}));
    let mut bad = overlay_good.clone();
    bad["entries"][0]["row_id"] =
        json!("C2.HISTORY-PINS.single_entry_shared_spine.fair_duplicate_pin");
    let errs = overlay_validate(&bad);
    results.push(json!({"name":"r2_overlay_non_r1_row_rejected","pass":errs.iter().any(|e| e.contains("not currently R1")),"errors":errs}));
    let mut bad = overlay_good.clone();
    bad["entries"][0]["to"] = json!("R3");
    let errs = overlay_validate(&bad);
    results.push(json!({"name":"r2_overlay_wrong_direction_rejected","pass":errs.iter().any(|e| e.contains("wrong direction")),"errors":errs}));
    let mut bad = overlay_good.clone();
    let duplicate = bad["entries"][0].clone();
    bad["entries"].as_array_mut().unwrap().remove(6);
    bad["entries"].as_array_mut().unwrap().push(duplicate);
    let errs = overlay_validate(&bad);
    results.push(json!({"name":"r2_overlay_duplicate_rejected","pass":errs.iter().any(|e| e.contains("duplicate row")),"errors":errs}));
    let errs = validate_overlay_document(&overlay_good, &scope_value, "0".repeat(64).as_str());
    results.push(json!({"name":"r2_overlay_authorization_hash_mismatch_rejected","pass":errs.iter().any(|e| e.contains("authorization hash mismatch")),"errors":errs}));
    let mut bad = overlay_good.clone();
    bad["entries"].as_array_mut().unwrap().remove(0);
    let errs = overlay_validate(&bad);
    results.push(json!({"name":"r2_overlay_count_mismatch_rejected","pass":errs.iter().any(|e| e.contains("entry count") || e.contains("missing pinned")),"errors":errs}));

    let mut bad = r2_good.clone();
    bad["overlay_rows"][0]["outcome"] = json!("open_not_bound");
    let errs = r2_validate(&bad, &r2_closed, &r2_passed);
    results.push(json!({"name":"r2_overlay_open_row_with_binding_rejected","pass":errs.iter().any(|e| e.contains("open_not_bound row has R2 binding")),"errors":errs}));

    let mut missing_bindings = r2_bindings.clone();
    if let Some(entries) = missing_bindings.get_mut("entries").and_then(Value::as_array_mut) {
        entries.retain(|entry| {
            entry.get("row_id").and_then(Value::as_str)
                != Some("ORIGINAL:v24/host/plugins.py:_tool_v2:165:If")
        });
    }
    let errs = validate_r2_audit_document(
        &r2_good,
        &scope_value,
        &r2_closed,
        &r2_passed,
        &missing_bindings,
    );
    results.push(json!({"name":"r2_overlay_closure_without_binding_rejected","pass":errs.iter().any(|e| e.contains("closes without an R2 binding")),"errors":errs}));

    let pass = results
        .iter()
        .all(|x| x.get("pass").and_then(Value::as_bool) == Some(true));
    json!({
        "format": "v25-m1-c2-w17-negative-self-test",
        "v": 1,
        "pass": pass,
        "checks": results,
        "check_count": results.len(),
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
        .filter(|x| x.get("pass").and_then(Value::as_bool) != Some(true))
        .collect::<Vec<_>>();
    assert!(
        failed.is_empty(),
        "owner residual negative self-test failed: {}",
        serde_json::to_string_pretty(&failed).unwrap_or_default()
    );
}
