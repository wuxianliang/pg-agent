#![allow(dead_code)]

use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Path, PathBuf};

use serde_json::{Value, json};

use crate::{bindings, support};

pub const OWNER_SIGNOFF_SHA256: &str =
    "2fd88ab06c16ed021ba9b640239d3e8056e05d1f94dd9b59101ac0d74cf29c3a";
pub const OWNER_SCOPE_SHA256: &str =
    "5086b7c8ffdc0b283da4206de023e01273d862f8136fc66aef95fe57e9150917";
pub const OWNER_BASELINE_CLOSURE_SHA256: &str =
    "2f0f44ada8c1436d74671f7543da6f30f3ed781a699632665a0fc46731d9dbcc";

const EXPECTED_RULINGS: [(&str, &str); 7] = [
    ("OD-1", "A waive/reclassify"),
    ("OD-2", "A relocate to L3 SQL"),
    ("OD-3", "A repair as product bugs"),
    ("OD-4", "A accept static+negative controls"),
    ("OD-5", "A approve gate-fake seam"),
    ("OD-H", "A reclassify/waive host-callback rows"),
    ("OD-8", "A waive stricter Rust behavior"),
];

const FROZEN_PYTHON_SOURCES: [(&str, &str); 4] = [
    (
        "v24/host/worker.py",
        "48ad6933360f100615fbb95cd257996dd901f934c93c0dbd4aa5b1534f46a161",
    ),
    (
        "v24/host/plugins.py",
        "49c55e94c8b77b00e43795ef439758bc5ea56c89748b6ae6cb8fba0d7dd8af8a",
    ),
    (
        "v24/host/deepseek.py",
        "4278fb9a55a91e0f809748a07d8dfef7bbc40d76350d351a3820310f1d236620",
    ),
    (
        "v24/host/db.py",
        "72b9e1dae5dce8b63e05ac079f75f9e55f665081b15863afa027f17b8892de1f",
    ),
];

const EVIDENCE_BASES: [&str; 18] = [
    "exact",
    "split",
    "merged_spine",
    "behavioral_equivalent",
    "clock_equality_plus_owner_flow_bracket",
    "behavior_equivalence",
    "representative_many_to_one",
    "exact_behavior",
    "public_surface_inventory",
    "ingress_negative_control",
    "python_callsite_inventory",
    "rust_boundary_inventory",
    "strictness_pin_test",
    "static_audit",
    "detector_sensitivity_control",
    "clean_path_tripwire",
    "l3_bridge",
    "seam_absence_proof",
];

const FORBIDDEN_BASES: [&str; 10] = [
    "owner_judgment",
    "compile_only",
    "type_enforced",
    "compile_probe",
    "compile-fail",
    "compile_fail",
    "trybuild",
    "owner_approved_waiver",
    "owner_approved_reclassification",
    "owner_signoff",
];

const BEHAVIORAL_BASES: [&str; 6] = [
    "exact",
    "split",
    "merged_spine",
    "behavioral_equivalent",
    "behavior_equivalence",
    "exact_behavior",
];

struct DispositionSpec {
    outcome: &'static str,
    why: Option<&'static str>,
    all: &'static [&'static str],
    any: &'static [&'static str],
}

const OD1_REQUIRED: [&str; 3] = [
    "public_surface_inventory",
    "ingress_negative_control",
    "detector_sensitivity_control",
];
const ODH_REQUIRED: [&str; 2] = ["python_callsite_inventory", "rust_boundary_inventory"];
const OD8_REQUIRED: [&str; 1] = ["strictness_pin_test"];
const OD2_REQUIRED: [&str; 1] = ["l3_bridge"];
const OD4_REQUIRED: [&str; 3] = [
    "static_audit",
    "detector_sensitivity_control",
    "clean_path_tripwire",
];
const OD5_REQUIRED: [&str; 1] = ["seam_absence_proof"];
const EMPTY_BASES: [&str; 0] = [];

fn disposition_spec(od: &str, disposition: &str) -> Option<DispositionSpec> {
    match (od, disposition) {
        ("OD-1", "reclassified_typestate") => Some(DispositionSpec {
            outcome: "reclassified",
            why: Some("state_unrepresentable"),
            all: &OD1_REQUIRED,
            any: &EMPTY_BASES,
        }),
        ("OD-H", "reclassified_host_callback") => Some(DispositionSpec {
            outcome: "reclassified",
            why: Some("python_callable_boundary"),
            all: &ODH_REQUIRED,
            any: &EMPTY_BASES,
        }),
        ("OD-8", "waived_stricter_rust") => Some(DispositionSpec {
            outcome: "waived",
            why: Some("strictness_divergence"),
            all: &OD8_REQUIRED,
            any: &EMPTY_BASES,
        }),
        ("OD-2", "relocated_l3") => Some(DispositionSpec {
            outcome: "relocated",
            why: Some("layer_relocated"),
            all: &OD2_REQUIRED,
            any: &EMPTY_BASES,
        }),
        ("OD-3", "covered") => Some(DispositionSpec {
            outcome: "covered",
            why: None,
            all: &EMPTY_BASES,
            any: &BEHAVIORAL_BASES,
        }),
        ("OD-4", "covered") => Some(DispositionSpec {
            outcome: "covered",
            why: None,
            all: &OD4_REQUIRED,
            any: &EMPTY_BASES,
        }),
        ("OD-5", "covered") => Some(DispositionSpec {
            outcome: "covered",
            why: None,
            all: &OD5_REQUIRED,
            any: &BEHAVIORAL_BASES,
        }),
        _ => None,
    }
}

fn allowed_dispositions(od: &str) -> &'static [&'static str] {
    match od {
        "OD-1" => &["reclassified_typestate"],
        "OD-2" => &["relocated_l3"],
        "OD-3" | "OD-4" | "OD-5" => &["covered"],
        "OD-H" => &["reclassified_host_callback"],
        "OD-8" => &["waived_stricter_rust"],
        _ => &[],
    }
}

fn expected_label(od: &str) -> Option<&'static str> {
    EXPECTED_RULINGS
        .iter()
        .find(|(candidate, _)| *candidate == od)
        .map(|(_, label)| *label)
}

fn harness_path(name: &str) -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("tests")
        .join("c2_spine")
        .join(name)
}

fn hex64(text: &str) -> bool {
    text.len() == 64 && text.bytes().all(|byte| byte.is_ascii_hexdigit())
}

fn object_keys_allowed(
    value: &Value,
    allowed: &[&str],
    label: &str,
    errors: &mut Vec<String>,
) -> bool {
    let Some(object) = value.as_object() else {
        errors.push(format!("owner_binding_schema:{label}:expected_object"));
        return false;
    };
    let mut ok = true;
    for key in object.keys() {
        if !allowed.contains(&key.as_str()) {
            errors.push(format!("owner_binding_schema:{label}:unknown_key:{key}"));
            ok = false;
        }
    }
    ok
}

fn required_string(
    value: &Value,
    key: &str,
    label: &str,
    errors: &mut Vec<String>,
) -> Option<String> {
    match value.get(key).and_then(Value::as_str) {
        Some(text) if !text.is_empty() => Some(text.to_owned()),
        _ => {
            errors.push(format!(
                "owner_binding_schema:{label}:missing_nonempty_string:{key}"
            ));
            None
        }
    }
}

fn string_array(
    value: Option<&Value>,
    key: &str,
    label: &str,
    errors: &mut Vec<String>,
) -> Vec<String> {
    let Some(value) = value else {
        errors.push(format!("owner_binding_schema:{label}:missing_array:{key}"));
        return Vec::new();
    };
    let Some(rows) = value.as_array() else {
        errors.push(format!("owner_binding_schema:{label}:not_array:{key}"));
        return Vec::new();
    };
    let mut result = Vec::new();
    let mut seen = BTreeSet::new();
    for (index, row) in rows.iter().enumerate() {
        let Some(text) = row.as_str().filter(|text| !text.is_empty()) else {
            errors.push(format!(
                "owner_binding_schema:{label}:{key}[{index}]:empty_or_nonstring"
            ));
            continue;
        };
        if !seen.insert(text.to_owned()) {
            errors.push(format!("owner_duplicate_array_entry:{label}:{key}:{text}"));
        }
        result.push(text.to_owned());
    }
    result
}

fn validate_provenance(value: Option<&Value>, label: &str, errors: &mut Vec<String>) {
    let Some(value) = value else {
        errors.push(format!("owner_provenance_missing:{label}"));
        return;
    };
    if !object_keys_allowed(
        value,
        &["network", "real_provider", "live_pg"],
        &format!("{label}:provenance"),
        errors,
    ) {
        return;
    }
    for key in ["network", "real_provider", "live_pg"] {
        if value.get(key).and_then(Value::as_bool) != Some(false) {
            errors.push(format!(
                "owner_forbidden_provenance:{label}:{key}_not_explicit_false"
            ));
        }
    }
}

fn validate_test_id(
    test_id: &str,
    passed: &BTreeMap<String, bool>,
    label: &str,
    errors: &mut Vec<String>,
) {
    match passed.get(test_id) {
        Some(true) => {}
        Some(false) => errors.push(format!("owner_required_test_failed:{label}:{test_id}")),
        None => errors.push(format!("owner_required_test_missing:{label}:{test_id}")),
    }
}

fn validate_test_ids(
    test_ids: &[String],
    passed: &BTreeMap<String, bool>,
    label: &str,
    errors: &mut Vec<String>,
) {
    for test_id in test_ids {
        validate_test_id(test_id, passed, label, errors);
    }
}

fn simple_artifact_file_name(path: &str) -> bool {
    !path.is_empty()
        && !path.contains('/')
        && !path.contains('\\')
        && path != "."
        && path != ".."
        && !path.contains("..")
}

#[derive(Clone, Debug)]
struct ArtifactInfo {
    generated_by_test_id: String,
}

fn validate_artifacts(
    binding: &Value,
    artifact_root: &Path,
    passed: &BTreeMap<String, bool>,
    label: &str,
    errors: &mut Vec<String>,
) -> BTreeMap<String, ArtifactInfo> {
    let mut artifacts = BTreeMap::new();
    let rows = string_arrayless_array(binding.get("artifacts"), "artifacts", label, errors);
    for (index, artifact) in rows.iter().enumerate() {
        let artifact_label = format!("{label}:artifacts[{index}]");
        if !object_keys_allowed(
            artifact,
            &["id", "path", "sha256", "generated_by_test_id", "provenance"],
            &artifact_label,
            errors,
        ) {
            continue;
        }
        let Some(id) = required_string(artifact, "id", &artifact_label, errors) else {
            continue;
        };
        if artifacts.contains_key(&id) {
            errors.push(format!("owner_duplicate_artifact_id:{artifact_label}:{id}"));
            continue;
        }
        let path = required_string(artifact, "path", &artifact_label, errors).unwrap_or_default();
        let sha256 =
            required_string(artifact, "sha256", &artifact_label, errors).unwrap_or_default();
        let generated_by =
            required_string(artifact, "generated_by_test_id", &artifact_label, errors)
                .unwrap_or_default();
        validate_provenance(
            artifact.get("provenance"),
            &format!("{artifact_label}:{id}"),
            errors,
        );
        if !simple_artifact_file_name(&path) {
            errors.push(format!(
                "owner_artifact_path_invalid:{artifact_label}:{path}"
            ));
            continue;
        }
        if !hex64(&sha256) {
            errors.push(format!("owner_artifact_hash_invalid:{artifact_label}:{id}"));
            continue;
        }
        if generated_by.is_empty() {
            continue;
        }
        match passed.get(&generated_by) {
            Some(true) => {}
            Some(false) => errors.push(format!(
                "owner_artifact_generator_failed:{artifact_label}:{generated_by}"
            )),
            None => errors.push(format!(
                "owner_artifact_generator_missing:{artifact_label}:{generated_by}"
            )),
        }
        let artifact_path = artifact_root.join(&path);
        match fs::symlink_metadata(&artifact_path) {
            Ok(metadata) if metadata.file_type().is_symlink() => {
                errors.push(format!(
                    "owner_artifact_symlink_rejected:{artifact_label}:{path}"
                ));
                continue;
            }
            Ok(_) => {}
            Err(error) => {
                errors.push(format!(
                    "owner_artifact_missing:{artifact_label}:{path}:{error}"
                ));
                continue;
            }
        }
        match fs::read(&artifact_path) {
            Ok(bytes) => {
                let actual = support::sha256_hex(&bytes);
                if actual != sha256 {
                    errors.push(format!(
                        "owner_artifact_hash_drift:{artifact_label}:{id}:expected:{sha256}:actual:{actual}"
                    ));
                }
            }
            Err(error) => errors.push(format!(
                "owner_artifact_missing:{artifact_label}:{path}:{error}"
            )),
        }
        artifacts.insert(
            id,
            ArtifactInfo {
                generated_by_test_id: generated_by,
            },
        );
    }
    artifacts
}

fn string_arrayless_array(
    value: Option<&Value>,
    key: &str,
    label: &str,
    errors: &mut Vec<String>,
) -> Vec<Value> {
    let Some(value) = value else {
        errors.push(format!("owner_binding_schema:{label}:missing_array:{key}"));
        return Vec::new();
    };
    let Some(rows) = value.as_array() else {
        errors.push(format!("owner_binding_schema:{label}:not_array:{key}"));
        return Vec::new();
    };
    rows.clone()
}

fn validate_source_pins(
    binding: &Value,
    label: &str,
    errors: &mut Vec<String>,
) -> BTreeMap<String, String> {
    let mut result = BTreeMap::new();
    let Some(pins) = binding.get("source_pins") else {
        errors.push(format!("owner_source_pins_missing:{label}"));
        return result;
    };
    let Some(object) = pins.as_object() else {
        errors.push(format!("owner_source_pins_invalid:{label}:not_object"));
        return result;
    };
    if object.is_empty() {
        errors.push(format!("owner_source_pins_missing:{label}:empty"));
        return result;
    }
    for (path, expected) in object {
        let Some(expected) = expected.as_str().filter(|text| hex64(text)) else {
            errors.push(format!("owner_source_pin_invalid:{label}:{path}"));
            continue;
        };
        let pathbuf = Path::new(path);
        if pathbuf.is_absolute()
            || pathbuf
                .components()
                .any(|component| matches!(component, std::path::Component::ParentDir))
        {
            errors.push(format!("owner_source_pin_path_invalid:{label}:{path}"));
            continue;
        }
        let full = support::repo_root().join(path);
        match fs::read(&full) {
            Ok(bytes) => {
                let actual = support::sha256_hex(&bytes);
                if actual != expected {
                    errors.push(format!(
                        "owner_source_pin_hash_drift:{label}:{path}:expected:{expected}:actual:{actual}"
                    ));
                }
            }
            Err(error) => errors.push(format!("owner_source_pin_missing:{label}:{path}:{error}")),
        }
        result.insert(path.clone(), expected.to_owned());
    }
    result
}

fn validate_python_oracle(binding: &Value, label: &str, errors: &mut Vec<String>) {
    let Some(oracle) = binding.get("python_oracle") else {
        errors.push(format!("owner_python_oracle_missing:{label}"));
        return;
    };
    if !object_keys_allowed(
        oracle,
        &["ref", "expectation_sha256"],
        &format!("{label}:python_oracle"),
        errors,
    ) {
        return;
    }
    let _ = required_string(oracle, "ref", &format!("{label}:python_oracle"), errors);
    let expectation = required_string(
        oracle,
        "expectation_sha256",
        &format!("{label}:python_oracle"),
        errors,
    );
    if expectation.is_some_and(|text| !hex64(&text)) {
        errors.push(format!(
            "owner_python_oracle_invalid:{label}:expectation_sha256"
        ));
    }
}

fn validate_metadata(binding: &Value, od: &str, label: &str, errors: &mut Vec<String>) {
    let Some(metadata) = binding.get("metadata") else {
        errors.push(format!("owner_metadata_missing:{label}"));
        return;
    };
    let Some(object) = metadata.as_object() else {
        errors.push(format!("owner_metadata_invalid:{label}:not_object"));
        return;
    };
    match od {
        "OD-H" => {
            let Some(guards) = object.get("guards").and_then(Value::as_object) else {
                errors.push(format!("owner_guard_missing:{label}:guards"));
                return;
            };
            for guard in ["H1", "H2", "H3", "H4", "H5"] {
                match guards.get(guard).and_then(Value::as_bool) {
                    Some(true) => {}
                    Some(false) => errors.push(format!("owner_guard_failed:{label}:{guard}")),
                    None => errors.push(format!("owner_guard_missing:{label}:{guard}")),
                }
            }
        }
        "OD-5" => {
            if object.get("seam_id").and_then(Value::as_str)
                != Some("SEAM-OD5-GATEFAKE-PANIC-DUPFACTS")
            {
                errors.push(format!("owner_seam_metadata_invalid:{label}:seam_id"));
            }
            if object.get("feature").and_then(Value::as_str) != Some("gate-fake") {
                errors.push(format!("owner_seam_metadata_invalid:{label}:feature"));
            }
            if object
                .get("g3_disclosure")
                .and_then(Value::as_str)
                .is_none_or(str::is_empty)
            {
                errors.push(format!("owner_seam_metadata_invalid:{label}:g3_disclosure"));
            }
        }
        "OD-3" => {
            let valid = object
                .get("repair")
                .and_then(|repair| repair.get("divergence_record_sha256"))
                .and_then(Value::as_str)
                .is_some_and(hex64);
            if !valid {
                errors.push(format!(
                    "owner_repair_metadata_invalid:{label}:divergence_record_sha256"
                ));
            }
        }
        "OD-2" => {
            let status = object.get("l3_bridge_status").and_then(Value::as_str);
            if !matches!(status, Some("pending_l3") | Some("closed")) {
                errors.push(format!("owner_l3_bridge_status_invalid:{label}"));
            }
        }
        "OD-8" => {
            let valid = object
                .get("divergence_record_sha256")
                .and_then(Value::as_str)
                .is_some_and(hex64);
            if !valid {
                errors.push(format!(
                    "owner_waiver_metadata_invalid:{label}:divergence_record_sha256"
                ));
            }
        }
        _ => {}
    }
}

fn metadata_nonempty_string<'a>(metadata: &'a Value, key: &str) -> Option<&'a str> {
    metadata
        .get(key)
        .and_then(Value::as_str)
        .filter(|text| !text.is_empty())
}

fn validate_od8_machine_evidence(
    binding: &Value,
    context: &ValidationContext,
    label: &str,
    errors: &mut Vec<String>,
) {
    let Some(metadata) = binding.get("metadata") else {
        return;
    };
    let Some(record_test) = metadata_nonempty_string(metadata, "divergence_record_test") else {
        errors.push(format!("owner_od8_divergence_record_test_missing:{label}"));
        return;
    };
    let Some(record_sha256) = metadata_nonempty_string(metadata, "divergence_record_sha256") else {
        return;
    };
    let qualified_suffix = format!("::{record_test}");
    let mut strictness_test_anchored = false;
    if let Some(rows) = binding.get("evidence").and_then(Value::as_array) {
        for item in rows {
            if item.get("basis").and_then(Value::as_str) != Some("strictness_pin_test") {
                continue;
            }
            if let Some(test_ids) = item.get("required_test_ids").and_then(Value::as_array) {
                strictness_test_anchored = test_ids
                    .iter()
                    .filter_map(Value::as_str)
                    .any(|test_id| test_id == record_test || test_id.ends_with(&qualified_suffix));
            }
            if strictness_test_anchored {
                break;
            }
        }
    }
    if !strictness_test_anchored {
        errors.push(format!(
            "owner_od8_strictness_test_anchor_missing:{label}:{record_test}"
        ));
    }
    match context.test_evidence_digests.get(record_test) {
        Some(actual) if actual == record_sha256 => {}
        Some(actual) => errors.push(format!(
            "owner_od8_divergence_record_mismatch:{label}:{record_test}:expected:{record_sha256}:actual:{actual}"
        )),
        None => errors.push(format!(
            "owner_od8_divergence_record_missing:{label}:{record_test}"
        )),
    }
}

fn validate_od2_l3_concrete_evidence(binding: &Value, label: &str, errors: &mut Vec<String>) {
    let Some(metadata) = binding.get("metadata") else {
        return;
    };
    let status = metadata.get("l3_bridge_status").and_then(Value::as_str);
    let mut bridge_tests = BTreeSet::new();
    let mut bridge_artifacts = BTreeSet::new();
    if let Some(rows) = binding.get("evidence").and_then(Value::as_array) {
        for item in rows {
            if item.get("basis").and_then(Value::as_str) != Some("l3_bridge") {
                continue;
            }
            if let Some(test_ids) = item.get("required_test_ids").and_then(Value::as_array) {
                bridge_tests.extend(test_ids.iter().filter_map(Value::as_str));
            }
            if let Some(artifact_ids) = item.get("artifact_ids").and_then(Value::as_array) {
                bridge_artifacts.extend(artifact_ids.iter().filter_map(Value::as_str));
            }
        }
    }
    match status {
        Some("closed") => {
            let test_id = metadata_nonempty_string(metadata, "l3_test_id");
            let artifact_id = metadata_nonempty_string(metadata, "l3_artifact_id");
            if test_id.is_none() && artifact_id.is_none() {
                errors.push(format!(
                    "owner_l3_concrete_evidence_missing:{label}:closed_requires_l3_test_id_or_l3_artifact_id"
                ));
            }
            if let Some(test_id) = test_id {
                if !bridge_tests.contains(test_id) {
                    errors.push(format!("owner_l3_test_not_anchored:{label}:{test_id}"));
                }
            }
            if let Some(artifact_id) = artifact_id {
                if !bridge_artifacts.contains(artifact_id) {
                    errors.push(format!(
                        "owner_l3_artifact_not_anchored:{label}:{artifact_id}"
                    ));
                }
            }
        }
        Some("pending_l3") => {
            if metadata_nonempty_string(metadata, "l3_deferred_marker").is_none() {
                errors.push(format!("owner_l3_deferred_marker_missing:{label}"));
            }
        }
        _ => {}
    }
}

fn validate_waiver_metadata(
    binding: &Value,
    od: &str,
    disposition: &str,
    label: &str,
    errors: &mut Vec<String>,
) {
    let Some(waiver) = binding.get("waiver") else {
        errors.push(format!("owner_waiver_metadata_missing:{label}"));
        return;
    };
    if !object_keys_allowed(
        waiver,
        &[
            "signoff_sha256",
            "scope_file_sha256",
            "exact_selected_label",
            "waiver_name",
        ],
        &format!("{label}:waiver"),
        errors,
    ) {
        return;
    }
    if waiver.get("signoff_sha256").and_then(Value::as_str) != Some(OWNER_SIGNOFF_SHA256) {
        errors.push(format!("owner_signoff_metadata_mismatch:{label}"));
    }
    if waiver.get("scope_file_sha256").and_then(Value::as_str) != Some(OWNER_SCOPE_SHA256) {
        errors.push(format!("owner_scope_metadata_mismatch:{label}"));
    }
    if waiver.get("exact_selected_label").and_then(Value::as_str) != expected_label(od) {
        errors.push(format!("owner_label_metadata_mismatch:{label}"));
    }
    if disposition != "covered" {
        if waiver
            .get("waiver_name")
            .and_then(Value::as_str)
            .is_none_or(str::is_empty)
        {
            errors.push(format!("owner_waiver_name_missing:{label}"));
        }
    } else if let Some(name) = waiver.get("waiver_name") {
        if name.as_str().is_none_or(str::is_empty) {
            errors.push(format!("owner_waiver_name_invalid:{label}"));
        }
    }
}

fn validate_evidence(
    binding: &Value,
    artifacts: &BTreeMap<String, ArtifactInfo>,
    passed: &BTreeMap<String, bool>,
    spec: &DispositionSpec,
    label: &str,
    errors: &mut Vec<String>,
) -> (BTreeSet<String>, BTreeSet<String>, BTreeSet<String>) {
    let mut bases = BTreeSet::new();
    let mut evidence_tests = BTreeSet::new();
    let mut evidence_artifacts = BTreeSet::new();
    let rows = string_arrayless_array(binding.get("evidence"), "evidence", label, errors);
    if rows.is_empty() {
        errors.push(format!("owner_evidence_missing:{label}"));
    }
    for (index, item) in rows.iter().enumerate() {
        let item_label = format!("{label}:evidence[{index}]");
        if !object_keys_allowed(
            item,
            &[
                "basis",
                "artifact_ids",
                "required_test_ids",
                "assertions",
                "provenance",
            ],
            &item_label,
            errors,
        ) {
            continue;
        }
        let Some(basis) = required_string(item, "basis", &item_label, errors) else {
            continue;
        };
        if FORBIDDEN_BASES.contains(&basis.as_str()) {
            errors.push(format!("owner_forbidden_basis:{item_label}:{basis}"));
        } else if !EVIDENCE_BASES.contains(&basis.as_str()) {
            errors.push(format!("owner_unknown_basis:{item_label}:{basis}"));
        }
        validate_provenance(item.get("provenance"), &item_label, errors);
        let artifact_ids = if item.get("artifact_ids").is_some() {
            string_array(
                item.get("artifact_ids"),
                "artifact_ids",
                &item_label,
                errors,
            )
        } else {
            Vec::new()
        };
        for artifact_id in &artifact_ids {
            if !artifacts.contains_key(artifact_id) {
                errors.push(format!(
                    "owner_evidence_artifact_unknown:{item_label}:{artifact_id}"
                ));
            }
            evidence_artifacts.insert(artifact_id.clone());
        }
        let required_tests = if item.get("required_test_ids").is_some() {
            string_array(
                item.get("required_test_ids"),
                "required_test_ids",
                &item_label,
                errors,
            )
        } else {
            Vec::new()
        };
        validate_test_ids(&required_tests, passed, &item_label, errors);
        evidence_tests.extend(required_tests.clone());
        let assertions = if item.get("assertions").is_some() {
            string_array(item.get("assertions"), "assertions", &item_label, errors)
        } else {
            Vec::new()
        };
        if artifact_ids.is_empty() && assertions.is_empty() && required_tests.is_empty() {
            errors.push(format!("owner_evidence_item_empty:{item_label}:{basis}"));
        }
        let anchored = !artifact_ids.is_empty() || !required_tests.is_empty();
        if !anchored {
            errors.push(format!(
                "owner_evidence_item_unanchored:{item_label}:{basis}"
            ));
        } else if !bases.insert(basis.clone()) {
            errors.push(format!(
                "owner_duplicate_evidence_basis:{item_label}:{basis}"
            ));
        }
    }
    for required in spec.all {
        if !bases.contains(*required) {
            errors.push(format!("owner_missing_required_basis:{label}:{required}"));
        }
    }
    if !spec.any.is_empty() && !spec.any.iter().any(|basis| bases.contains(*basis)) {
        errors.push(format!(
            "owner_missing_required_basis:{label}:one_of:{}",
            spec.any.join(",")
        ));
    }
    (bases, evidence_tests, evidence_artifacts)
}

#[derive(Clone, Debug)]
struct ScopeRow {
    od: String,
    kind: String,
    id: String,
}

struct ScopeData {
    rows: BTreeMap<(String, String, String), ScopeRow>,
    row_owner: BTreeMap<(String, String), String>,
    caps: BTreeMap<String, usize>,
    counts: BTreeMap<String, usize>,
    ruling_names: BTreeMap<String, String>,
}

fn ledger_has_kind_id(base_entries: &[Value], kind: &str, id: &str) -> bool {
    base_entries.iter().any(|entry| {
        entry.get("kind").and_then(Value::as_str) == Some(kind)
            && entry.get("id").and_then(Value::as_str) == Some(id)
    })
}

fn parse_scope_rows(
    document: &Value,
    key: &str,
    base_entries: &[Value],
    scope: &mut ScopeData,
    errors: &mut Vec<String>,
) {
    let rows = string_arrayless_array(document.get(key), key, "scope", errors);
    for (index, row) in rows.iter().enumerate() {
        let label = format!("scope:{key}[{index}]");
        if !object_keys_allowed(
            row,
            &[
                "od",
                "kind",
                "id",
                "baseline_status",
                "current_open_in_derivation",
                "producer_only",
                "conditional_inference",
                "wizard_meaning",
            ],
            &label,
            errors,
        ) {
            continue;
        }
        let od = required_string(row, "od", &label, errors).unwrap_or_default();
        let kind = required_string(row, "kind", &label, errors).unwrap_or_default();
        let id = required_string(row, "id", &label, errors).unwrap_or_default();
        if expected_label(&od).is_none() {
            errors.push(format!("owner_scope_invalid:{label}:unknown_od:{od}"));
            continue;
        }
        if !matches!(kind.as_str(), "case" | "branch") {
            errors.push(format!("owner_scope_invalid:{label}:kind:{kind}"));
            continue;
        }
        if id.is_empty() {
            continue;
        }
        if row.get("baseline_status").and_then(Value::as_str) != Some("UNBOUND") {
            errors.push(format!(
                "owner_scope_invalid:{label}:baseline_status_not_UNBOUND"
            ));
        }
        if row
            .get("current_open_in_derivation")
            .and_then(Value::as_bool)
            != Some(true)
        {
            errors.push(format!(
                "owner_scope_invalid:{label}:current_open_in_derivation_not_true"
            ));
        }
        if !matches!(
            row.get("producer_only").and_then(Value::as_bool),
            Some(true) | Some(false)
        ) {
            errors.push(format!(
                "owner_scope_invalid:{label}:producer_only_not_bool"
            ));
        }
        if !matches!(
            row.get("conditional_inference").and_then(Value::as_bool),
            Some(true) | Some(false)
        ) {
            errors.push(format!(
                "owner_scope_invalid:{label}:conditional_inference_not_bool"
            ));
        }
        if row
            .get("wizard_meaning")
            .and_then(Value::as_str)
            .is_none_or(str::is_empty)
        {
            errors.push(format!("owner_scope_invalid:{label}:wizard_meaning_empty"));
        }
        if !ledger_has_kind_id(base_entries, &kind, &id) {
            errors.push(format!("owner_scope_row_unknown_in_ledger:{label}:{id}"));
        }
        let key_tuple = (od.clone(), kind.clone(), id.clone());
        if scope.rows.contains_key(&key_tuple) {
            errors.push(format!("owner_scope_duplicate:{label}:{od}:{kind}:{id}"));
            continue;
        }
        if let Some(previous) = scope
            .row_owner
            .insert((kind.clone(), id.clone()), od.clone())
        {
            errors.push(format!(
                "owner_scope_row_multiple_rulings:{kind}:{id}:{previous}:{od}"
            ));
        }
        *scope.counts.entry(od.clone()).or_insert(0) += 1;
        scope.rows.insert(key_tuple, ScopeRow { od, kind, id });
    }
}

fn validate_scope(base_entries: &[Value]) -> Result<(ScopeData, Value), Vec<String>> {
    let path = harness_path("owner_ruling_scope.json");
    let mut errors = Vec::new();
    let bytes = fs::read(&path).map_err(|error| {
        vec![format!(
            "owner_scope_read_failed:{}:{error}",
            path.display()
        )]
    })?;
    let actual_sha = support::sha256_hex(&bytes);
    if actual_sha != OWNER_SCOPE_SHA256 {
        errors.push(format!(
            "owner_scope_hash_mismatch:expected:{OWNER_SCOPE_SHA256}:actual:{actual_sha}"
        ));
    }
    let document: Value = match serde_json::from_slice(&bytes) {
        Ok(value) => value,
        Err(error) => {
            errors.push(format!("owner_scope_json_invalid:{error}"));
            return Err(errors);
        }
    };
    if document.get("format").and_then(Value::as_str) != Some("v25-m1-c2-owner-ruling-scope")
        || document.get("v").and_then(Value::as_u64) != Some(1)
    {
        errors.push("owner_scope_format_invalid".to_owned());
    }
    if document.get("signoff_sha256").and_then(Value::as_str) != Some(OWNER_SIGNOFF_SHA256) {
        errors.push("owner_scope_signoff_hash_mismatch".to_owned());
    }
    if document
        .get("derived_from")
        .and_then(|row| row.get("closure_sha256"))
        .and_then(Value::as_str)
        != Some(OWNER_BASELINE_CLOSURE_SHA256)
    {
        errors.push("owner_scope_baseline_closure_mismatch".to_owned());
    }
    let mut scope = ScopeData {
        rows: BTreeMap::new(),
        row_owner: BTreeMap::new(),
        caps: BTreeMap::new(),
        counts: BTreeMap::new(),
        ruling_names: BTreeMap::new(),
    };
    parse_scope_rows(&document, "rows", base_entries, &mut scope, &mut errors);
    parse_scope_rows(
        &document,
        "branch_rows",
        base_entries,
        &mut scope,
        &mut errors,
    );
    let rulings = string_arrayless_array(document.get("rulings"), "rulings", "scope", &mut errors);
    let mut seen_rulings = BTreeSet::new();
    for (index, ruling) in rulings.iter().enumerate() {
        let label = format!("scope:rulings[{index}]");
        if !object_keys_allowed(
            ruling,
            &[
                "od",
                "wizard_category",
                "exact_selected_label",
                "ruling_name",
                "allowed_dispositions",
                "cap",
            ],
            &label,
            &mut errors,
        ) {
            continue;
        }
        let Some(od) = required_string(ruling, "od", &label, &mut errors) else {
            continue;
        };
        if !seen_rulings.insert(od.clone()) {
            errors.push(format!("owner_scope_duplicate_ruling:{od}"));
        }
        let Some(expected) = expected_label(&od) else {
            errors.push(format!("owner_scope_unknown_ruling:{od}"));
            continue;
        };
        if ruling.get("exact_selected_label").and_then(Value::as_str) != Some(expected) {
            errors.push(format!("owner_scope_label_mismatch:{od}"));
        }
        let allowed = string_array(
            ruling.get("allowed_dispositions"),
            "allowed_dispositions",
            &label,
            &mut errors,
        );
        let expected_allowed = allowed_dispositions(&od)
            .iter()
            .map(|row| (*row).to_owned())
            .collect::<Vec<_>>();
        if allowed != expected_allowed {
            errors.push(format!(
                "owner_scope_disposition_mismatch:{od}:expected:{expected_allowed:?}:actual:{allowed:?}"
            ));
        }
        let ruling_name =
            required_string(ruling, "ruling_name", &label, &mut errors).unwrap_or_default();
        if !ruling_name.is_empty() {
            scope.ruling_names.insert(od.clone(), ruling_name);
        }
        let cap = ruling.get("cap").and_then(Value::as_u64).unwrap_or(0) as usize;
        scope.caps.insert(od.clone(), cap);
    }
    for (od, _) in EXPECTED_RULINGS {
        if !seen_rulings.contains(od) {
            errors.push(format!("owner_scope_missing_ruling:{od}"));
        }
    }
    for (od, cap) in &scope.caps {
        let count = scope.counts.get(od).copied().unwrap_or(0);
        if *cap != count {
            errors.push(format!(
                "owner_scope_cap_mismatch:{od}:cap:{cap}:rows:{count}"
            ));
        }
    }
    if errors.is_empty() {
        let report = json!({
            "path": "v25/rust/crates/pump/tests/c2_spine/owner_ruling_scope.json",
            "sha256": OWNER_SCOPE_SHA256,
            "baseline_closure_sha256": OWNER_BASELINE_CLOSURE_SHA256,
            "scope_rows_total": scope.rows.len(),
            "caps": scope.caps,
        });
        Ok((scope, report))
    } else {
        Err(errors)
    }
}

fn validate_signoff() -> Result<Value, Vec<String>> {
    let path = harness_path("owner_ruling_signoff.txt");
    let bytes = fs::read(&path).map_err(|error| {
        vec![format!(
            "owner_signoff_read_failed:{}:{error}",
            path.display()
        )]
    })?;
    let mut errors = Vec::new();
    let actual_sha = support::sha256_hex(&bytes);
    if actual_sha != OWNER_SIGNOFF_SHA256 {
        errors.push(format!(
            "owner_signoff_hash_mismatch:expected:{OWNER_SIGNOFF_SHA256}:actual:{actual_sha}"
        ));
    }
    let text = String::from_utf8(bytes)
        .map_err(|error| vec![format!("owner_signoff_utf8_invalid:{error}")])?;
    let lines = text.lines().collect::<Vec<_>>();
    if !lines
        .iter()
        .any(|line| line.contains("timed_out=false") && line.contains("skipped=false"))
    {
        errors.push("owner_signoff_completion_flags_missing".to_owned());
    }
    for (index, (od, label)) in EXPECTED_RULINGS.iter().enumerate() {
        let prefix = format!("{od} ");
        let suffix = format!(": {label}");
        let Some(line_index) = lines.iter().position(|line| line.starts_with(&prefix)) else {
            errors.push(format!("owner_signoff_od_missing:{od}"));
            continue;
        };
        if !lines[line_index].ends_with(&suffix) {
            errors.push(format!(
                "owner_signoff_heading_label_mismatch:{od}:{}",
                lines[line_index]
            ));
        }
        let expected_exact = format!("Exact selected label: {label}");
        if lines.get(line_index + 1) != Some(&expected_exact.as_str()) {
            errors.push(format!("owner_signoff_exact_label_mismatch:{od}"));
        }
        if index == 0 && lines[line_index].contains("timed_out=true") {
            errors.push(format!("owner_signoff_timeout_true:{od}"));
        }
    }
    if errors.is_empty() {
        Ok(json!({
            "path": "v25/rust/crates/pump/tests/c2_spine/owner_ruling_signoff.txt",
            "sha256": OWNER_SIGNOFF_SHA256,
            "timed_out": false,
            "skipped": false,
            "labels": EXPECTED_RULINGS.iter().map(|(od, label)| json!({"od": od, "exact_selected_label": label})).collect::<Vec<_>>(),
        }))
    } else {
        Err(errors)
    }
}

fn validate_frozen_python_sources() -> Vec<String> {
    let mut errors = Vec::new();
    for (path, expected) in FROZEN_PYTHON_SOURCES {
        let full = support::repo_root().join(path);
        match fs::read(&full) {
            Ok(bytes) => {
                let actual = support::sha256_hex(&bytes);
                if actual != expected {
                    errors.push(format!(
                        "owner_frozen_source_hash_drift:{path}:expected:{expected}:actual:{actual}"
                    ));
                }
            }
            Err(error) => errors.push(format!("owner_frozen_source_missing:{path}:{error}")),
        }
    }
    errors
}

pub struct ValidationContext<'a> {
    pub passed: &'a BTreeMap<String, bool>,
    pub regular_case_bindings: &'a BTreeMap<String, bindings::CaseBinding>,
    pub regular_branch_bindings: &'a BTreeMap<String, bindings::BranchBinding>,
    pub regular_closed_cases: &'a BTreeSet<String>,
    pub regular_closed_branches: &'a BTreeSet<String>,
    pub artifact_root: &'a Path,
    pub base_entries: &'a [Value],
    pub test_evidence_digests: &'a BTreeMap<String, String>,
}

#[derive(Clone, Debug)]
struct BindingRecord {
    row_kind: String,
    row_id: String,
    od: String,
    ruling_name: String,
    disposition: String,
    outcome: String,
    primary_test_id: String,
    evidence_bases: Vec<String>,
    artifact_ids: Vec<String>,
    closes_branches: Vec<String>,
}

fn regular_binding_failed(
    kind: &str,
    id: &str,
    context: &ValidationContext,
    label: &str,
    errors: &mut Vec<String>,
) {
    let mut required = Vec::new();
    if kind == "case" {
        if let Some(binding) = context.regular_case_bindings.get(id) {
            required.push(binding.test_id.clone());
            required.extend(binding.required_test_ids.clone());
        }
    } else if let Some(binding) = context.regular_branch_bindings.get(id) {
        required.push(binding.test_id.clone());
        required.extend(binding.required_test_ids.clone());
    }
    required.sort();
    required.dedup();
    for test_id in required {
        match context.passed.get(&test_id) {
            Some(true) => {}
            Some(false) => {
                errors.push(format!("owner_regular_bound_test_failed:{label}:{test_id}"))
            }
            None => errors.push(format!(
                "owner_regular_bound_test_missing:{label}:{test_id}"
            )),
        }
    }
}

fn validate_bindings_document(
    document: &Value,
    scope: &ScopeData,
    context: &ValidationContext,
) -> (Vec<BindingRecord>, Vec<String>) {
    let mut errors = Vec::new();
    if document.get("format").and_then(Value::as_str) != Some("v25-m1-c2-owner-ruling-bindings")
        || document.get("v").and_then(Value::as_u64) != Some(1)
    {
        errors.push("owner_bindings_format_invalid".to_owned());
    }
    let rows = string_arrayless_array(
        document.get("bindings"),
        "bindings",
        "bindings",
        &mut errors,
    );
    let mut records = Vec::new();
    let mut rows_seen = BTreeSet::<(String, String)>::new();
    let mut counts_by_od = BTreeMap::<String, usize>::new();
    let mut branch_closers = BTreeMap::<String, String>::new();
    for (index, binding) in rows.iter().enumerate() {
        let label = format!("bindings[{index}]");
        let before = errors.len();
        if !object_keys_allowed(
            binding,
            &[
                "row",
                "ruling",
                "disposition",
                "why_no_behavioral_test",
                "python_oracle",
                "evidence",
                "required_test_ids",
                "artifacts",
                "source_pins",
                "provenance",
                "closes_branches",
                "waiver",
                "metadata",
            ],
            &label,
            &mut errors,
        ) {
            continue;
        }
        let Some(row) = binding.get("row") else {
            errors.push(format!("owner_binding_schema:{label}:missing_row"));
            continue;
        };
        if !object_keys_allowed(row, &["kind", "id"], &format!("{label}:row"), &mut errors) {
            continue;
        }
        let kind =
            required_string(row, "kind", &format!("{label}:row"), &mut errors).unwrap_or_default();
        let id =
            required_string(row, "id", &format!("{label}:row"), &mut errors).unwrap_or_default();
        if !matches!(kind.as_str(), "case" | "branch") {
            errors.push(format!("owner_row_kind_invalid:{label}:{kind}"));
            continue;
        }
        if id.is_empty() {
            continue;
        }
        if !ledger_has_kind_id(context.base_entries, &kind, &id) {
            errors.push(format!("owner_row_unknown_in_ledger:{label}:{id}"));
        }
        if !rows_seen.insert((kind.clone(), id.clone())) {
            errors.push(format!("owner_duplicate_row:{kind}:{id}"));
        }
        let Some(ruling) = binding.get("ruling") else {
            errors.push(format!("owner_binding_schema:{label}:missing_ruling"));
            continue;
        };
        if !object_keys_allowed(
            ruling,
            &["od", "name"],
            &format!("{label}:ruling"),
            &mut errors,
        ) {
            continue;
        }
        let od = required_string(ruling, "od", &format!("{label}:ruling"), &mut errors)
            .unwrap_or_default();
        let ruling_name = required_string(ruling, "name", &format!("{label}:ruling"), &mut errors)
            .unwrap_or_default();
        if expected_label(&od).is_none() {
            errors.push(format!("owner_ruling_unknown:{label}:{od}"));
            continue;
        }
        match scope.ruling_names.get(&od) {
            Some(expected) if ruling_name == *expected => {}
            Some(expected) => errors.push(format!(
                "owner_ruling_name_mismatch:{label}:{od}:expected:{expected}:actual:{ruling_name}"
            )),
            None => errors.push(format!("owner_scope_ruling_name_missing:{label}:{od}")),
        }
        *counts_by_od.entry(od.clone()).or_insert(0) += 1;
        let scope_key = (od.clone(), kind.clone(), id.clone());
        if !scope.rows.contains_key(&scope_key) {
            errors.push(format!("owner_row_out_of_scope:{label}:{od}:{kind}:{id}"));
        }
        let disposition =
            required_string(binding, "disposition", &label, &mut errors).unwrap_or_default();
        let Some(spec) = disposition_spec(&od, &disposition) else {
            errors.push(format!(
                "owner_disposition_not_allowed:{label}:{od}:{disposition}"
            ));
            continue;
        };
        validate_waiver_metadata(binding, &od, &disposition, &label, &mut errors);
        match spec.why {
            Some(expected) => {
                if binding
                    .get("why_no_behavioral_test")
                    .and_then(Value::as_str)
                    != Some(expected)
                {
                    errors.push(format!(
                        "owner_why_no_behavioral_test_invalid:{label}:expected:{expected}"
                    ));
                }
            }
            None => {
                if binding
                    .get("why_no_behavioral_test")
                    .is_some_and(|value| !value.is_null())
                {
                    errors.push(format!("owner_why_no_behavioral_test_forbidden:{label}"));
                }
            }
        }
        validate_python_oracle(binding, &label, &mut errors);
        validate_metadata(binding, &od, &label, &mut errors);
        validate_provenance(binding.get("provenance"), &label, &mut errors);
        let source_pins = validate_source_pins(binding, &label, &mut errors);
        if source_pins.is_empty() {
            errors.push(format!("owner_source_pins_missing:{label}:no_valid_pins"));
        }
        let artifacts = validate_artifacts(
            binding,
            context.artifact_root,
            context.passed,
            &label,
            &mut errors,
        );
        let required_tests = string_array(
            binding.get("required_test_ids"),
            "required_test_ids",
            &label,
            &mut errors,
        );
        validate_test_ids(&required_tests, context.passed, &label, &mut errors);
        let (bases, evidence_tests, evidence_artifacts) = validate_evidence(
            binding,
            &artifacts,
            context.passed,
            &spec,
            &label,
            &mut errors,
        );
        if od == "OD-8" {
            validate_od8_machine_evidence(binding, context, &label, &mut errors);
        }
        if od == "OD-2" {
            validate_od2_l3_concrete_evidence(binding, &label, &mut errors);
        }
        let closes_branches = string_array(
            binding.get("closes_branches"),
            "closes_branches",
            &label,
            &mut errors,
        );
        for branch in &closes_branches {
            if !ledger_has_kind_id(context.base_entries, "branch", branch) {
                errors.push(format!("owner_branch_unknown_in_ledger:{label}:{branch}"));
            }
            let branch_key = (od.clone(), "branch".to_owned(), branch.clone());
            if !scope.rows.contains_key(&branch_key) {
                errors.push(format!("owner_branch_out_of_scope:{label}:{od}:{branch}"));
            }
            if let Some(previous) = branch_closers.insert(branch.clone(), id.clone()) {
                errors.push(format!(
                    "owner_duplicate_closed_branch:{branch}:{previous}:{id}"
                ));
            }
            regular_binding_failed("branch", branch, context, &label, &mut errors);
        }
        regular_binding_failed(&kind, &id, context, &label, &mut errors);
        let regular_closed = if kind == "case" {
            context.regular_closed_cases.contains(&id)
        } else {
            context.regular_closed_branches.contains(&id)
        };
        if errors.len() != before {
            continue;
        }
        let mut ordered_tests = required_tests.clone();
        ordered_tests.extend(evidence_tests.iter().cloned());
        ordered_tests.sort();
        ordered_tests.dedup();
        let primary_test_id = ordered_tests.first().cloned().or_else(|| {
            evidence_artifacts
                .iter()
                .find_map(|artifact_id| artifacts.get(artifact_id))
                .map(|artifact| artifact.generated_by_test_id.clone())
        });
        let Some(primary_test_id) = primary_test_id else {
            errors.push(format!("owner_no_same_run_anchor:{label}"));
            continue;
        };
        let mut outcome = if regular_closed {
            "superseded".to_owned()
        } else {
            spec.outcome.to_owned()
        };
        if od == "OD-2" {
            let status = binding
                .get("metadata")
                .and_then(|metadata| metadata.get("l3_bridge_status"))
                .and_then(Value::as_str);
            if status == Some("pending_l3") && !regular_closed {
                outcome = "relocated_pending_l3".to_owned();
            } else if status == Some("closed") && !regular_closed {
                outcome = "relocated_closed".to_owned();
            }
        }
        records.push(BindingRecord {
            row_kind: kind,
            row_id: id,
            od,
            ruling_name,
            disposition,
            outcome,
            primary_test_id,
            evidence_bases: bases.into_iter().collect(),
            artifact_ids: evidence_artifacts.into_iter().collect(),
            closes_branches,
        });
    }
    for (od, count) in &counts_by_od {
        let cap = scope.caps.get(od).copied().unwrap_or(0);
        if *count > cap {
            errors.push(format!(
                "owner_scope_cap_exceeded:{od}:cap:{cap}:bindings:{count}"
            ));
        }
    }
    (records, errors)
}

fn false_provenance() -> Value {
    json!({"network": false, "real_provider": false, "live_pg": false})
}

fn negative_fixture_base(artifact_sha256: &str) -> Value {
    json!({
        "row": {"kind": "case", "id": "C2.OWNER.single_entry_shared_spine.detached_db_denied"},
        "ruling": {"od": "OD-1", "name": "RECLASS-OD1-OWNERSHIP-TYPESTATE"},
        "disposition": "reclassified_typestate",
        "why_no_behavioral_test": "state_unrepresentable",
        "python_oracle": {
            "ref": "proposed-cases-02.json#/496",
            "expectation_sha256": "0000000000000000000000000000000000000000000000000000000000000001"
        },
        "evidence": [
            {
                "basis": "public_surface_inventory",
                "artifact_ids": ["surface"],
                "assertions": ["no_public_constructor"],
                "provenance": false_provenance()
            },
            {
                "basis": "ingress_negative_control",
                "required_test_ids": ["owner-negative-pass"],
                "assertions": ["journal_replay_rejected"],
                "provenance": false_provenance()
            },
            {
                "basis": "detector_sensitivity_control",
                "artifact_ids": ["surface"],
                "assertions": ["synthetic_public_constructor_rejected"],
                "provenance": false_provenance()
            }
        ],
        "required_test_ids": ["owner-negative-pass"],
        "artifacts": [{
            "id": "surface",
            "path": "surface.json",
            "sha256": artifact_sha256,
            "generated_by_test_id": "owner-negative-pass",
            "provenance": false_provenance()
        }],
        "source_pins": {
            "v24/host/worker.py": "48ad6933360f100615fbb95cd257996dd901f934c93c0dbd4aa5b1534f46a161"
        },
        "provenance": false_provenance(),
        "closes_branches": [],
        "waiver": {
            "signoff_sha256": OWNER_SIGNOFF_SHA256,
            "scope_file_sha256": OWNER_SCOPE_SHA256,
            "exact_selected_label": "A waive/reclassify",
            "waiver_name": "RECLASS-OD1-OWNERSHIP-TYPESTATE"
        },
        "metadata": {}
    })
}

fn negative_od8_fixture_base() -> Value {
    let test_id = "c2_spine::cases_w8::c2_w8b_token_settle_response_waiver_and_divergence_table";
    json!({
        "row": {"kind": "case", "id": "C2.TOKEN.single_entry_shared_spine.settle_replay"},
        "ruling": {"od": "OD-8", "name": "WAIVE-OD8-STRICTER-RUST"},
        "disposition": "waived_stricter_rust",
        "why_no_behavioral_test": "strictness_divergence",
        "python_oracle": {
            "ref": "proposed-cases-02.json#/287",
            "expectation_sha256": "b3d7b3f21e67a81e12858cbe22aceff10b129763bfecaf6921ecef7460991b62"
        },
        "evidence": [
            {
                "basis": "strictness_pin_test",
                "required_test_ids": [test_id],
                "assertions": ["strictness_divergence_machine_evidence"],
                "provenance": false_provenance()
            }
        ],
        "required_test_ids": [test_id],
        "artifacts": [],
        "source_pins": {
            "v24/host/worker.py": "48ad6933360f100615fbb95cd257996dd901f934c93c0dbd4aa5b1534f46a161"
        },
        "provenance": false_provenance(),
        "closes_branches": [],
        "waiver": {
            "signoff_sha256": OWNER_SIGNOFF_SHA256,
            "scope_file_sha256": OWNER_SCOPE_SHA256,
            "exact_selected_label": "A waive stricter Rust behavior",
            "waiver_name": "WAIVE-OD8-STRICTER-RUST"
        },
        "metadata": {
            "divergence_record_test": "c2_w8b_token_settle_response_waiver_and_divergence_table",
            "divergence_record_sha256": "d52b0b6f64d219a7dcfa70d528d245c99ec32f314c9a568bebeabbb3438b8f3e"
        }
    })
}

fn negative_od2_fixture_base() -> Value {
    json!({
        "row": {"kind": "case", "id": "C2.RECONCILE-ORPHAN.single_entry_shared_spine.corrupt_claim"},
        "ruling": {"od": "OD-2", "name": "RELOCATE-OD2-L3-SQL"},
        "disposition": "relocated_l3",
        "why_no_behavioral_test": "layer_relocated",
        "python_oracle": {
            "ref": "proposed-cases-02.json#/270",
            "expectation_sha256": "b3d7b3f21e67a81e12858cbe22aceff10b129763bfecaf6921ecef7460991b62"
        },
        "evidence": [
            {
                "basis": "l3_bridge",
                "required_test_ids": ["l3.bridge.corrupt_claim"],
                "assertions": ["pg18_l3_bridge_recomputes_classification"],
                "provenance": false_provenance()
            }
        ],
        "required_test_ids": ["l3.bridge.corrupt_claim"],
        "artifacts": [],
        "source_pins": {
            "v24/host/worker.py": "48ad6933360f100615fbb95cd257996dd901f934c93c0dbd4aa5b1534f46a161"
        },
        "provenance": false_provenance(),
        "closes_branches": [],
        "waiver": {
            "signoff_sha256": OWNER_SIGNOFF_SHA256,
            "scope_file_sha256": OWNER_SCOPE_SHA256,
            "exact_selected_label": "A relocate to L3 SQL",
            "waiver_name": "RELOCATE-OD2-L3-SQL"
        },
        "metadata": {
            "l3_bridge_status": "closed",
            "l3_test_id": "l3.bridge.corrupt_claim"
        }
    })
}

fn negative_document(binding: Value) -> Value {
    json!({
        "format": "v25-m1-c2-owner-ruling-bindings",
        "v": 1,
        "bindings": [binding]
    })
}

fn mutated(base: &Value, mutate: impl FnOnce(&mut Value)) -> Value {
    let mut value = base.clone();
    mutate(&mut value);
    value
}

fn negative_validation_context<'a>(
    passed: &'a BTreeMap<String, bool>,
    case_bindings: &'a BTreeMap<String, bindings::CaseBinding>,
    branch_bindings: &'a BTreeMap<String, bindings::BranchBinding>,
    closed_cases: &'a BTreeSet<String>,
    closed_branches: &'a BTreeSet<String>,
    artifact_root: &'a Path,
    base_entries: &'a [Value],
    test_evidence_digests: &'a BTreeMap<String, String>,
) -> ValidationContext<'a> {
    ValidationContext {
        passed,
        regular_case_bindings: case_bindings,
        regular_branch_bindings: branch_bindings,
        regular_closed_cases: closed_cases,
        regular_closed_branches: closed_branches,
        artifact_root,
        base_entries,
        test_evidence_digests,
    }
}

fn run_negative_self_tests(scope: &ScopeData, base_entries: &[Value]) -> (Vec<String>, usize) {
    let scratch = support::scratch("owner-ruling-selftest", "negative-fixtures");
    let artifact_bytes = b"owner ruling negative fixture artifact\n";
    fs::write(scratch.join("surface.json"), artifact_bytes)
        .expect("owner negative fixture artifact");
    let artifact_sha = support::sha256_hex(artifact_bytes);
    let passed = BTreeMap::from([
        ("owner-negative-pass".to_owned(), true),
        ("owner-negative-fail".to_owned(), false),
        (
            "c2_spine::cases_w8::c2_w8b_token_settle_response_waiver_and_divergence_table"
                .to_owned(),
            true,
        ),
        ("l3.bridge.corrupt_claim".to_owned(), true),
    ]);
    let case_bindings = BTreeMap::new();
    let branch_bindings = BTreeMap::new();
    let closed_cases = BTreeSet::new();
    let closed_branches = BTreeSet::new();
    let test_evidence_digests = BTreeMap::from([(
        "c2_w8b_token_settle_response_waiver_and_divergence_table".to_owned(),
        "d52b0b6f64d219a7dcfa70d528d245c99ec32f314c9a568bebeabbb3438b8f3e".to_owned(),
    )]);
    let context = negative_validation_context(
        &passed,
        &case_bindings,
        &branch_bindings,
        &closed_cases,
        &closed_branches,
        &scratch,
        base_entries,
        &test_evidence_digests,
    );
    let base = negative_fixture_base(&artifact_sha);
    let mut failures = Vec::new();
    let (_positive_records, positive_errors) =
        validate_bindings_document(&negative_document(base.clone()), scope, &context);
    if !positive_errors.is_empty() {
        failures.push(format!(
            "owner_negative_fixture_positive_control_failed:{positive_errors:?}"
        ));
    }
    let od8_base = negative_od8_fixture_base();
    let od2_base = negative_od2_fixture_base();
    for (fixture_name, fixture) in [("od8", od8_base.clone()), ("od2", od2_base.clone())] {
        let (_records, fixture_errors) =
            validate_bindings_document(&negative_document(fixture), scope, &context);
        if !fixture_errors.is_empty() {
            failures.push(format!(
                "owner_negative_fixture_positive_control_failed:{fixture_name}:{fixture_errors:?}"
            ));
        }
    }
    let zero_hash = "0".repeat(64);
    let cases: Vec<(&str, &str, Value)> = vec![
        (
            "owner_judgment",
            "owner_forbidden_basis",
            mutated(&base, |binding| {
                binding["evidence"][0]["basis"] = json!("owner_judgment")
            }),
        ),
        (
            "compile_only",
            "owner_forbidden_basis",
            mutated(&base, |binding| {
                binding["evidence"][0]["basis"] = json!("compile_only")
            }),
        ),
        (
            "type_enforced",
            "owner_forbidden_basis",
            mutated(&base, |binding| {
                binding["evidence"][0]["basis"] = json!("type_enforced")
            }),
        ),
        (
            "out_of_scope_row",
            "owner_row_out_of_scope",
            mutated(&base, |binding| {
                binding["row"]["id"] =
                    json!("C2.TOKEN.fair_entry_shared_spine.settlement_marker_duplicate")
            }),
        ),
        (
            "missing_required_test",
            "owner_required_test_missing",
            mutated(&base, |binding| {
                binding["required_test_ids"] = json!(["owner-negative-missing"])
            }),
        ),
        (
            "failing_required_test",
            "owner_required_test_failed",
            mutated(&base, |binding| {
                binding["required_test_ids"] = json!(["owner-negative-fail"])
            }),
        ),
        (
            "artifact_hash_drift",
            "owner_artifact_hash_drift",
            mutated(&base, |binding| {
                binding["artifacts"][0]["sha256"] = json!(zero_hash.clone())
            }),
        ),
        (
            "artifact_path_outside_seed",
            "owner_artifact_path_invalid",
            mutated(&base, |binding| {
                binding["artifacts"][0]["path"] = json!("../surface.json")
            }),
        ),
        (
            "network_provenance",
            "owner_forbidden_provenance",
            mutated(&base, |binding| {
                binding["provenance"]["network"] = json!(true)
            }),
        ),
        (
            "real_provider_provenance",
            "owner_forbidden_provenance",
            mutated(&base, |binding| {
                binding["provenance"]["real_provider"] = json!(true)
            }),
        ),
        (
            "live_pg_provenance",
            "owner_forbidden_provenance",
            mutated(&base, |binding| {
                binding["provenance"]["live_pg"] = json!(true)
            }),
        ),
        (
            "disposition_mismatch",
            "owner_disposition_not_allowed",
            mutated(&base, |binding| binding["disposition"] = json!("covered")),
        ),
        (
            "missing_required_basis",
            "owner_missing_required_basis",
            mutated(&base, |binding| {
                binding["evidence"]
                    .as_array_mut()
                    .expect("negative evidence array")
                    .retain(|item| item["basis"].as_str() != Some("detector_sensitivity_control"))
            }),
        ),
        (
            "branch_out_of_scope",
            "owner_branch_out_of_scope",
            mutated(&base, |binding| {
                binding["closes_branches"] =
                    json!(["ORIGINAL:v24/host/worker.py:_reconcile:906:If"])
            }),
        ),
        (
            "scope_metadata_mismatch",
            "owner_scope_metadata_mismatch",
            mutated(&base, |binding| {
                binding["waiver"]["scope_file_sha256"] = json!(zero_hash.clone())
            }),
        ),
        (
            "source_pin_drift",
            "owner_source_pin_hash_drift",
            mutated(&base, |binding| {
                binding["source_pins"]["v24/host/worker.py"] = json!(zero_hash.clone())
            }),
        ),
        (
            "stale_w19_owner_source_pin_drift",
            "owner_source_pin_hash_drift",
            mutated(&base, |binding| {
                binding["source_pins"]["v25/rust/crates/pump/src/dispatch/owner.rs"] =
                    json!("e2f1c41d787f3b925bdbf22ef5436e1fb85463e9b7dc064eb1c79f6013f3263a")
            }),
        ),
        (
            "assertions_only_evidence",
            "owner_evidence_item_unanchored",
            mutated(&base, |binding| {
                binding["evidence"][0]
                    .as_object_mut()
                    .expect("negative evidence object")
                    .remove("artifact_ids");
            }),
        ),
        (
            "artifact_generator_missing",
            "owner_artifact_generator_missing",
            mutated(&base, |binding| {
                binding["artifacts"][0]["generated_by_test_id"] = json!("owner-negative-missing")
            }),
        ),
        (
            "artifact_generator_failed",
            "owner_artifact_generator_failed",
            mutated(&base, |binding| {
                binding["artifacts"][0]["generated_by_test_id"] = json!("owner-negative-fail")
            }),
        ),
        (
            "malformed_missing_row",
            "owner_binding_schema",
            mutated(&base, |binding| {
                binding
                    .as_object_mut()
                    .expect("negative binding object")
                    .remove("row");
            }),
        ),
        (
            "ruling_name_mismatch",
            "owner_ruling_name_mismatch",
            mutated(&base, |binding| {
                binding["ruling"]["name"] = json!("RECLASS-OD1-WRONG-NAME")
            }),
        ),
        (
            "od8_divergence_record_test_missing",
            "owner_od8_divergence_record_test_missing",
            mutated(&od8_base, |binding| {
                binding["metadata"]
                    .as_object_mut()
                    .expect("od8 metadata object")
                    .remove("divergence_record_test");
            }),
        ),
        (
            "od8_divergence_record_mismatch",
            "owner_od8_divergence_record_mismatch",
            mutated(&od8_base, |binding| {
                binding["metadata"]["divergence_record_sha256"] = json!(zero_hash.clone())
            }),
        ),
        (
            "od8_strictness_anchor_missing",
            "owner_od8_strictness_test_anchor_missing",
            mutated(&od8_base, |binding| {
                binding["evidence"][0]["required_test_ids"] = json!(["owner-negative-pass"])
            }),
        ),
        (
            "od2_closed_missing_concrete_evidence",
            "owner_l3_concrete_evidence_missing",
            mutated(&od2_base, |binding| {
                binding["metadata"]
                    .as_object_mut()
                    .expect("od2 metadata object")
                    .remove("l3_test_id");
            }),
        ),
        (
            "od2_test_not_anchored",
            "owner_l3_test_not_anchored",
            mutated(&od2_base, |binding| {
                binding["metadata"]["l3_test_id"] = json!("l3.bridge.not_cited")
            }),
        ),
        (
            "od2_pending_missing_deferred_marker",
            "owner_l3_deferred_marker_missing",
            mutated(&od2_base, |binding| {
                binding["metadata"]["l3_bridge_status"] = json!("pending_l3");
                binding["metadata"]
                    .as_object_mut()
                    .expect("od2 metadata object")
                    .remove("l3_test_id");
            }),
        ),
    ];
    let static_case_count = cases.len() + 4;
    for (name, expected, binding) in cases {
        let (_records, errors) =
            validate_bindings_document(&negative_document(binding), scope, &context);
        if errors.is_empty() || !errors.iter().any(|error| error.contains(expected)) {
            failures.push(format!(
                "owner_negative_fixture_failed:{name}:expected:{expected}:errors:{errors:?}"
            ));
        }
    }
    let duplicate_document = json!({
        "format": "v25-m1-c2-owner-ruling-bindings",
        "v": 1,
        "bindings": [base.clone(), base.clone()]
    });
    let (_records, duplicate_errors) =
        validate_bindings_document(&duplicate_document, scope, &context);
    if duplicate_errors.is_empty()
        || !duplicate_errors
            .iter()
            .any(|error| error.contains("owner_duplicate_row"))
    {
        failures.push(format!(
            "owner_negative_fixture_failed:duplicate_row:expected:owner_duplicate_row:errors:{duplicate_errors:?}"
        ));
    }
    support::cleanup(&scratch);
    (failures, static_case_count)
}

pub struct OwnerRulingValidation {
    pub report: Value,
    pub owner_case_test_ids: BTreeMap<String, String>,
    pub owner_branch_test_ids: BTreeMap<String, String>,
    pub owner_ruling_closed_count: usize,
}

pub fn validate_owner_ruling_foundation(
    context: &ValidationContext,
) -> Result<OwnerRulingValidation, Vec<String>> {
    let mut errors = Vec::new();
    let signoff_report = match validate_signoff() {
        Ok(report) => Some(report),
        Err(signoff_errors) => {
            errors.extend(signoff_errors);
            None
        }
    };
    errors.extend(validate_frozen_python_sources());
    let scope = match validate_scope(context.base_entries) {
        Ok((scope, _report)) => Some(scope),
        Err(scope_errors) => {
            errors.extend(scope_errors);
            None
        }
    };
    if !errors.is_empty() {
        return Err(errors);
    }
    let scope = scope.expect("scope present after empty errors");
    let (negative_errors, negative_static_cases) =
        run_negative_self_tests(&scope, context.base_entries);
    errors.extend(negative_errors);
    let bindings_path = harness_path("owner_ruling_bindings.json");
    let bindings_bytes = fs::read(&bindings_path).map_err(|error| {
        vec![format!(
            "owner_bindings_read_failed:{}:{error}",
            bindings_path.display()
        )]
    })?;
    let bindings_sha256 = support::sha256_hex(&bindings_bytes);
    let bindings_document: Value = serde_json::from_slice(&bindings_bytes)
        .map_err(|error| vec![format!("owner_bindings_json_invalid:{error}")])?;
    let (records, binding_errors) = validate_bindings_document(&bindings_document, &scope, context);
    errors.extend(binding_errors);
    if !errors.is_empty() {
        return Err(errors);
    }

    let mut owner_case_test_ids = BTreeMap::<String, String>::new();
    let mut owner_branch_test_ids = BTreeMap::<String, String>::new();
    let mut counts = BTreeMap::<&'static str, usize>::new();
    for key in [
        "covered",
        "reclassified",
        "waived",
        "relocated_closed",
        "relocated_pending_l3",
        "superseded",
    ] {
        counts.insert(key, 0);
    }
    for record in &records {
        if let Some(counter) = counts.get_mut(record.outcome.as_str()) {
            *counter += 1;
        }
        let closes_row = matches!(
            record.outcome.as_str(),
            "covered" | "reclassified" | "waived" | "relocated_closed"
        );
        if closes_row {
            if record.row_kind == "case" {
                owner_case_test_ids.insert(record.row_id.clone(), record.primary_test_id.clone());
            } else {
                owner_branch_test_ids.insert(record.row_id.clone(), record.primary_test_id.clone());
            }
        }
        if closes_row || record.outcome == "relocated_closed" {
            for branch in &record.closes_branches {
                owner_branch_test_ids.insert(branch.clone(), record.primary_test_id.clone());
            }
        }
    }
    let owner_ruling_closed_count = owner_case_test_ids.len() + owner_branch_test_ids.len();
    let owner_rows_also_plain_closed = owner_case_test_ids
        .keys()
        .filter(|row_id| context.regular_closed_cases.contains(*row_id))
        .count()
        + owner_branch_test_ids
            .keys()
            .filter(|row_id| context.regular_closed_branches.contains(*row_id))
            .count();
    let mut open_scope_rows = 0usize;
    for row in scope.rows.values() {
        let closed = if row.kind == "case" {
            context.regular_closed_cases.contains(&row.id)
                || owner_case_test_ids.contains_key(&row.id)
        } else {
            context.regular_closed_branches.contains(&row.id)
                || owner_branch_test_ids.contains_key(&row.id)
        };
        if !closed {
            open_scope_rows += 1;
        }
    }
    let row_reports = records
        .iter()
        .map(|record| {
            json!({
                "row": {"kind": record.row_kind, "id": record.row_id},
                "ruling": {"od": record.od, "name": record.ruling_name},
                "disposition": record.disposition,
                "outcome": record.outcome,
                "primary_test_id": record.primary_test_id,
                "evidence_bases": record.evidence_bases,
                "artifact_ids": record.artifact_ids,
                "closes_branches": record.closes_branches,
            })
        })
        .collect::<Vec<_>>();
    let result = if records.is_empty() {
        "empty_foundation_no_owner_ruling_closure"
    } else {
        "incomplete_open"
    };
    let report = json!({
        "format": "v25-m1-c2-owner-ruling-validation",
        "v": 1,
        "result": result,
        "owner_rulings_are_authorization_not_evidence": true,
        "plain_complete_forbidden_when_owner_ruling_closure_exists": true,
        "signoff": signoff_report.expect("signoff validated"),
        "scope_file_sha256": OWNER_SCOPE_SHA256,
        "bindings_file_sha256": bindings_sha256,
        "counts": {
            "scope_rows_total": scope.rows.len(),
            "scope_rows_open": open_scope_rows,
            "bindings_total": records.len(),
            "covered": counts.get("covered").copied().unwrap_or(0),
            "reclassified": counts.get("reclassified").copied().unwrap_or(0),
            "waived": counts.get("waived").copied().unwrap_or(0),
            "relocated_closed": counts.get("relocated_closed").copied().unwrap_or(0),
            "relocated_pending_l3": counts.get("relocated_pending_l3").copied().unwrap_or(0),
            "superseded": counts.get("superseded").copied().unwrap_or(0),
            "owner_ruling_closed_rows": owner_ruling_closed_count,
            "plain_closed_cases": context.regular_closed_cases.len(),
            "plain_closed_branches": context.regular_closed_branches.len(),
            "owner_closed_cases": owner_case_test_ids.len(),
            "owner_closed_branches": owner_branch_test_ids.len(),
            "owner_rows_also_plain_closed": owner_rows_also_plain_closed
        },
        "rows": row_reports,
        "negative_fixtures": {
            "positive_control": "pass",
            "static_cases": negative_static_cases,
            "result": "pass"
        },
        "validation_rules": {
            "implemented": ["V1", "V2", "V3_partial", "V4_partial", "V5", "V6", "V7_same_run", "V8", "V9", "V11_fail_closed_empty_branch_scope", "V12", "V13"],
            "deliberate_simplifications": [
                "V3 baseline openness is enforced through the hash-pinned scope derivation metadata rather than by rereading the private post-W4b closure artifact",
                "V7 requires same-run passing outcomes in each seed; dual-seed equality is established by the external seed comparison rather than inside one seed",
                "V10 baseline test-set anti-weakening is not implemented in this packet because existing CaseBinding semantics were not changed",
                "V11 branch scope is empty, so all branch closes fail closed; the multi-family branch completion rule is deferred",
                "V14 guard failure is a hard validation error identifying the row; no separate escalation artifact is written in this packet",
                "inventory, AST, static-audit, and seam-absence artifacts are hash/provenance/source-pin checked and must be generated by same-run passing tests; the validator does not independently regenerate their semantic scanners",
                "because the frozen gate accepts only pass/incomplete_open, any owner-ruling closure conservatively suppresses a plain top-level pass rather than introducing complete_with_owner_rulings here"
            ]
        }
    });
    Ok(OwnerRulingValidation {
        report,
        owner_case_test_ids,
        owner_branch_test_ids,
        owner_ruling_closed_count,
    })
}
