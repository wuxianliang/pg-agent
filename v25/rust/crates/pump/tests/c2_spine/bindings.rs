#![allow(dead_code)]

use std::collections::{BTreeMap, BTreeSet};

use serde_json::{Value, json};

#[path = "bindings_r2_repairs.rs"]
mod bindings_r2_repairs;
#[path = "bindings_token_repair.rs"]
mod bindings_token_repair;
#[path = "bindings_w1.rs"]
mod bindings_w1;
#[path = "bindings_w10.rs"]
mod bindings_w10;
#[path = "bindings_w11.rs"]
mod bindings_w11;
#[path = "bindings_w12.rs"]
mod bindings_w12;
#[path = "bindings_w13.rs"]
mod bindings_w13;
#[path = "bindings_w2.rs"]
mod bindings_w2;
#[path = "bindings_w3.rs"]
mod bindings_w3;
#[path = "bindings_w4.rs"]
mod bindings_w4;
#[path = "bindings_w5.rs"]
mod bindings_w5;
#[path = "bindings_w6.rs"]
mod bindings_w6;
#[path = "bindings_w7.rs"]
mod bindings_w7;
#[path = "bindings_w8.rs"]
mod bindings_w8;
#[path = "bindings_w9.rs"]
mod bindings_w9;

pub const BASELINE_LEDGER_SHA256: &str =
    "f6e1ba6a644bc991bb5c6f6e0c3ae57b4eafb66589e0ea5cbd6fe9987e921483";

pub const SCHEMA_V2_DECLARATION_STAGE: &str = "candidate_relative_compile_time";
pub const SCHEMA_V2_DECLARATION_PENDING: &str = "pending_missing_required_evidence";
pub const SCHEMA_V2_BASIS_NOT_TRANSLATABLE: &str = "basis_not_directly_translatable";
pub const SCHEMA_V2_MISSING_SUCCESSOR_MAPPING: &str = "missing_python_to_rust_successor_mapping";

const RUNTIME_BOUND_DECLARATION_KEYS: [&str; 4] =
    ["candidate_hash", "run_ids", "artifact_refs", "mutation_witness"];
const CASE_DECLARATION_KEYS: [&str; 16] = [
    "binding_id",
    "obligation_id",
    "kind",
    "schema_v",
    "declaration_stage",
    "closure_kind",
    "test_id",
    "required_test_ids",
    "public_entry",
    "trigger",
    "observable",
    "artifact_requirement_refs",
    "provenance",
    "original_contract_ref",
    "disposition",
    "runtime_hydration_requirements",
];
const BRANCH_DECLARATION_EXTRA_KEYS: [&str; 3] =
    ["rust_site", "original_arm", "mutation_requirement"];
const DISPOSITION_KEYS: [&str; 5] = [
    "disposition_id",
    "status",
    "active_closure",
    "missing_evidence_slots",
    "basis_translation_markers",
];
const KNOWN_PACKETS: [&str; 15] = [
    "bindings_w1",
    "bindings_w2",
    "bindings_w3",
    "bindings_r2_repairs",
    "bindings_token_repair",
    "bindings_w4",
    "bindings_w5",
    "bindings_w6",
    "bindings_w7",
    "bindings_w8",
    "bindings_w9",
    "bindings_w10",
    "bindings_w11",
    "bindings_w12",
    "bindings_w13",
];

const CASE_MISSING_EVIDENCE_SLOTS: [&str; 8] = [
    "public_entry",
    "trigger",
    "observable",
    "artifact_requirement_refs",
    "candidate_hash",
    "run_ids.seed0",
    "run_ids.seed25",
    "artifact_refs",
];
const BRANCH_MISSING_EVIDENCE_EXTRA_SLOTS: [&str; 4] = [
    "rust_site",
    "python_to_rust_successor_mapping",
    "mutation_requirement",
    "mutation_witness",
];

#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub enum DeclarationKind {
    Case,
    Branch,
}

impl DeclarationKind {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Case => "case",
            Self::Branch => "branch",
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub enum DeclarationDisposition {
    PendingMissingEvidence,
}

impl DeclarationDisposition {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::PendingMissingEvidence => SCHEMA_V2_DECLARATION_PENDING,
        }
    }
}

#[derive(Clone, Debug)]
pub struct SchemaV2Declaration {
    pub binding_id: String,
    pub disposition_id: String,
    pub obligation_id: String,
    pub kind: DeclarationKind,
    /// Candidate closure intent only.  A declaration is never active closure
    /// until post-freeze dual-seed runtime hydration validates outside this tree.
    pub closure_kind: &'static str,
    pub test_id: String,
    pub required_test_ids: Vec<String>,
    pub legacy_basis: String,
    pub packet: &'static str,
    pub missing_evidence_slots: Vec<&'static str>,
    pub basis_translation_markers: Vec<&'static str>,
}

pub fn declaration_binding_id(packet: &str, kind: DeclarationKind, obligation_id: &str) -> String {
    format!(
        "schema-v2-declaration|{}|{}|{}",
        packet,
        kind.as_str(),
        obligation_id
    )
}

pub fn declaration_disposition_id(
    packet: &str,
    kind: DeclarationKind,
    obligation_id: &str,
) -> String {
    format!(
        "schema-v2-disposition|{}|{}|{}",
        packet,
        kind.as_str(),
        obligation_id
    )
}

fn runtime_missing_requirement(slot: &'static str) -> Value {
    json!({
        "status": "missing_post_freeze_runtime_hydration",
        "slot": slot,
        "required": true,
    })
}

fn missing_evidence_slot(slot: &'static str) -> Value {
    let runtime = matches!(
        slot,
        "candidate_hash" | "run_ids.seed0" | "run_ids.seed25" | "artifact_refs" | "mutation_witness"
    );
    json!({
        "status": if runtime {
            "missing_post_freeze_runtime_hydration"
        } else {
            "missing_required_machine_exact_evidence"
        },
        "slot": slot,
        "required_for_active_closure": true,
    })
}

impl SchemaV2Declaration {
    pub fn compile_time_json(&self) -> Value {
        let mut runtime_hydration = json!({
            "candidate_hash": runtime_missing_requirement("candidate_hash"),
            "run_ids": {
                "seed0": runtime_missing_requirement("run_ids.seed0"),
                "seed25": runtime_missing_requirement("run_ids.seed25"),
            },
            "artifact_refs": runtime_missing_requirement("artifact_refs"),
        });
        if self.kind == DeclarationKind::Branch {
            runtime_hydration
                .as_object_mut()
                .expect("runtime hydration object")
                .insert(
                    "mutation_witness".to_owned(),
                    runtime_missing_requirement("mutation_witness"),
                );
        }
        let mut row = json!({
            "binding_id": self.binding_id,
            "obligation_id": self.obligation_id,
            "kind": self.kind.as_str(),
            "schema_v": 1,
            "declaration_stage": SCHEMA_V2_DECLARATION_STAGE,
            "closure_kind": self.closure_kind,
            "test_id": self.test_id,
            "required_test_ids": self.required_test_ids.clone(),
            "public_entry": missing_evidence_slot("public_entry"),
            "trigger": missing_evidence_slot("trigger"),
            "observable": missing_evidence_slot("observable"),
            "artifact_requirement_refs": [missing_evidence_slot("artifact_requirement_refs")],
            "provenance": {
                "producer": "wi-c-06-legacy-packet-declaration-migration",
                "migration_version": "schema-v2-declaration-v1",
                "topology_class": "candidate_relative_compile_time_declaration",
                "runtime_bound": false,
                "active_closure": false,
                "legacy_packet": self.packet,
                "legacy_basis": self.legacy_basis,
                "legacy_test_id": self.test_id,
            },
            "original_contract_ref": missing_evidence_slot("original_contract_ref"),
            "disposition": {
                "disposition_id": self.disposition_id,
                "status": self.disposition().as_str(),
                "active_closure": false,
                "missing_evidence_slots": self.missing_evidence_slots.clone(),
                "basis_translation_markers": self.basis_translation_markers.clone(),
            },
            "runtime_hydration_requirements": runtime_hydration,
        });
        if self.kind == DeclarationKind::Branch {
            let object = row.as_object_mut().expect("declaration object");
            object.insert("rust_site".to_owned(), missing_evidence_slot("rust_site"));
            object.insert(
                "original_arm".to_owned(),
                missing_evidence_slot("original_arm"),
            );
            object.insert(
                "mutation_requirement".to_owned(),
                missing_evidence_slot("mutation_requirement"),
            );
        }
        row
    }

    pub const fn disposition(&self) -> DeclarationDisposition {
        DeclarationDisposition::PendingMissingEvidence
    }
}

fn forbidden_migration_basis(basis: &str) -> bool {
    matches!(
        basis,
        "owner_judgment" | "compile_only" | "type_enforced" | "relocated" | "derived_equivalence"
    )
}

fn basis_translation_markers(basis: &str) -> Vec<&'static str> {
    if matches!(basis, "merged_spine" | "representative_many_to_one" | "split") {
        vec![SCHEMA_V2_BASIS_NOT_TRANSLATABLE]
    } else {
        Vec::new()
    }
}

fn migration_closure_kind(basis: &str) -> &'static str {
    if forbidden_migration_basis(basis) {
        "invalid"
    } else {
        "behavioral"
    }
}

fn declaration_from_case(packet: &'static str, binding: &CaseBinding) -> SchemaV2Declaration {
    SchemaV2Declaration {
        binding_id: declaration_binding_id(packet, DeclarationKind::Case, &binding.case_id),
        disposition_id: declaration_disposition_id(packet, DeclarationKind::Case, &binding.case_id),
        obligation_id: binding.case_id.clone(),
        kind: DeclarationKind::Case,
        closure_kind: migration_closure_kind(binding.basis),
        test_id: binding.test_id.clone(),
        required_test_ids: binding.required_test_ids.clone(),
        legacy_basis: binding.basis.to_owned(),
        packet,
        missing_evidence_slots: CASE_MISSING_EVIDENCE_SLOTS.to_vec(),
        basis_translation_markers: basis_translation_markers(binding.basis),
    }
}

fn declaration_from_branch(packet: &'static str, binding: &BranchBinding) -> SchemaV2Declaration {
    let mut missing = CASE_MISSING_EVIDENCE_SLOTS.to_vec();
    missing.extend(BRANCH_MISSING_EVIDENCE_EXTRA_SLOTS);
    SchemaV2Declaration {
        binding_id: declaration_binding_id(packet, DeclarationKind::Branch, &binding.branch_id),
        disposition_id: declaration_disposition_id(
            packet,
            DeclarationKind::Branch,
            &binding.branch_id,
        ),
        obligation_id: binding.branch_id.clone(),
        kind: DeclarationKind::Branch,
        closure_kind: migration_closure_kind(binding.basis.as_str()),
        test_id: binding.test_id.clone(),
        required_test_ids: binding.required_test_ids.clone(),
        legacy_basis: binding.basis.as_str().to_owned(),
        packet,
        missing_evidence_slots: missing,
        basis_translation_markers: basis_translation_markers(binding.basis.as_str()),
    }
}

fn id_has_wildcard_or_prefix_shape(id: &str) -> bool {
    id.is_empty()
        || id.contains('*')
        || id.contains('?')
        || id.contains('[')
        || id.contains(']')
        || id.ends_with("...")
        || id.ends_with('/')
        || id.ends_with(':')
        || id.ends_with('.')
}

pub fn validate_schema_v2_declarations(declarations: &[SchemaV2Declaration]) -> Vec<String> {
    let mut errors = Vec::new();
    let mut obligations = BTreeSet::new();
    let mut binding_ids = BTreeSet::new();
    let mut disposition_ids = BTreeSet::new();
    for declaration in declarations {
        let label = format!(
            "{}:{}",
            declaration.kind.as_str(),
            declaration.obligation_id
        );
        if !obligations.insert((
            declaration.kind,
            declaration.obligation_id.clone(),
        )) {
            errors.push(format!("duplicate_declaration_obligation:{label}"));
        }
        if !binding_ids.insert(declaration.binding_id.clone()) {
            errors.push(format!("duplicate_declaration_binding_id:{label}"));
        }
        if !disposition_ids.insert(declaration.disposition_id.clone()) {
            errors.push(format!("duplicate_declaration_disposition_id:{label}"));
        }
        if !KNOWN_PACKETS.contains(&declaration.packet) {
            errors.push(format!("unknown_legacy_packet:{label}:{}", declaration.packet));
        }
        if declaration_binding_id(
            declaration.packet,
            declaration.kind,
            &declaration.obligation_id,
        ) != declaration.binding_id
        {
            errors.push(format!("nondeterministic_declaration_binding_id:{label}"));
        }
        if declaration_disposition_id(
            declaration.packet,
            declaration.kind,
            &declaration.obligation_id,
        ) != declaration.disposition_id
        {
            errors.push(format!("nondeterministic_declaration_disposition_id:{label}"));
        }
        if id_has_wildcard_or_prefix_shape(&declaration.obligation_id)
            || id_has_wildcard_or_prefix_shape(&declaration.binding_id)
        {
            errors.push(format!("wildcard_or_prefix_declaration_id:{label}"));
        }
        if forbidden_migration_basis(&declaration.legacy_basis) {
            errors.push(format!(
                "forbidden_basis_not_translatable:{label}:{}",
                declaration.legacy_basis
            ));
        }
        if declaration.closure_kind != "behavioral" {
            errors.push(format!(
                "non_behavioral_legacy_declaration_intent:{label}:{}",
                declaration.closure_kind
            ));
        }
        if matches!(
            declaration.legacy_basis.as_str(),
            "merged_spine" | "representative_many_to_one" | "split"
        ) && !declaration
            .basis_translation_markers
            .iter()
            .any(|marker| *marker == SCHEMA_V2_BASIS_NOT_TRANSLATABLE)
        {
            errors.push(format!("missing_basis_not_directly_translatable:{label}"));
        }
        if declaration.test_id.is_empty() {
            errors.push(format!("empty_test_id:{label}"));
        }
        if declaration.required_test_ids.is_empty() {
            errors.push(format!("empty_required_test_ids:{label}"));
        }
        let mut required_seen = BTreeSet::new();
        for required in &declaration.required_test_ids {
            if required.is_empty() {
                errors.push(format!("empty_required_test_id_entry:{label}"));
            }
            if !required_seen.insert(required.clone()) {
                errors.push(format!("duplicate_required_test_id:{label}:{required}"));
            }
        }
        if !declaration.test_id.is_empty() && !required_seen.contains(&declaration.test_id) {
            errors.push(format!("primary_test_not_required:{label}"));
        }
        if declaration.missing_evidence_slots.is_empty() {
            errors.push(format!("complete_active_declaration_claim:{label}"));
        }
        if declaration.kind == DeclarationKind::Branch {
            for slot in BRANCH_MISSING_EVIDENCE_EXTRA_SLOTS {
                if !declaration.missing_evidence_slots.contains(&slot) {
                    errors.push(format!("missing_branch_pending_slot:{label}:{slot}"));
                }
            }
        }
    }
    errors.sort();
    errors.dedup();
    errors
}

fn json_key_set(value: &Value) -> BTreeSet<String> {
    value
        .as_object()
        .map(|object| object.keys().cloned().collect())
        .unwrap_or_default()
}

fn scan_runtime_bound_keys(
    value: &Value,
    inside_runtime_requirements: bool,
    allow_top_level_runtime_container: bool,
    errors: &mut Vec<String>,
) {
    match value {
        Value::Object(object) => {
            for (key, child) in object {
                let opens_runtime_container = allow_top_level_runtime_container
                    && key == "runtime_hydration_requirements";
                let child_inside = inside_runtime_requirements || opens_runtime_container;
                if RUNTIME_BOUND_DECLARATION_KEYS.contains(&key.as_str()) && !inside_runtime_requirements {
                    errors.push(format!(
                        "runtime_bound_field_in_compile_time_declaration:{key}"
                    ));
                }
                scan_runtime_bound_keys(child, child_inside, false, errors);
            }
        }
        Value::Array(rows) => {
            for child in rows {
                scan_runtime_bound_keys(child, inside_runtime_requirements, false, errors);
            }
        }
        _ => {}
    }
}

fn validate_missing_evidence_value(value: Option<&Value>, label: &str, errors: &mut Vec<String>) {
    let Some(object) = value.and_then(Value::as_object) else {
        errors.push(format!("missing_evidence_slot_invalid:{label}"));
        return;
    };
    if object.get("status").and_then(Value::as_str)
        != Some("missing_required_machine_exact_evidence")
        || object.get("required_for_active_closure").and_then(Value::as_bool) != Some(true)
    {
        errors.push(format!("missing_evidence_slot_not_pending:{label}"));
    }
}

fn validate_runtime_missing_value(value: Option<&Value>, label: &str, errors: &mut Vec<String>) {
    let Some(object) = value.and_then(Value::as_object) else {
        errors.push(format!("runtime_hydration_requirement_invalid:{label}"));
        return;
    };
    if object.get("status").and_then(Value::as_str)
        != Some("missing_post_freeze_runtime_hydration")
        || object.get("required").and_then(Value::as_bool) != Some(true)
    {
        errors.push(format!("runtime_hydration_requirement_not_missing:{label}"));
    }
}

fn validate_runtime_hydration_requirements(
    value: Option<&Value>,
    kind: DeclarationKind,
    errors: &mut Vec<String>,
) {
    let Some(object) = value.and_then(Value::as_object) else {
        errors.push("runtime_hydration_requirements_missing".to_owned());
        return;
    };
    let mut expected = ["candidate_hash", "run_ids", "artifact_refs"]
        .into_iter()
        .map(str::to_owned)
        .collect::<BTreeSet<_>>();
    if kind == DeclarationKind::Branch {
        expected.insert("mutation_witness".to_owned());
    }
    let actual = object.keys().cloned().collect::<BTreeSet<_>>();
    if actual != expected {
        errors.push(format!(
            "runtime_hydration_requirement_keys_invalid:missing={:?}:unexpected={:?}",
            expected.difference(&actual).collect::<Vec<_>>(),
            actual.difference(&expected).collect::<Vec<_>>()
        ));
    }
    validate_runtime_missing_value(
        object.get("candidate_hash"),
        "candidate_hash",
        errors,
    );
    validate_runtime_missing_value(object.get("artifact_refs"), "artifact_refs", errors);
    if kind == DeclarationKind::Branch {
        validate_runtime_missing_value(
            object.get("mutation_witness"),
            "mutation_witness",
            errors,
        );
    }
    let Some(run_ids) = object.get("run_ids").and_then(Value::as_object) else {
        errors.push("runtime_hydration_run_ids_invalid".to_owned());
        return;
    };
    let run_keys = run_ids.keys().cloned().collect::<BTreeSet<_>>();
    let expected_seeds = ["seed0", "seed25"]
        .into_iter()
        .map(str::to_owned)
        .collect::<BTreeSet<_>>();
    if run_keys != expected_seeds {
        errors.push("runtime_hydration_run_ids_seed_keys_invalid".to_owned());
    }
    validate_runtime_missing_value(run_ids.get("seed0"), "run_ids.seed0", errors);
    validate_runtime_missing_value(run_ids.get("seed25"), "run_ids.seed25", errors);
}

pub fn validate_declaration_json(row: &Value) -> Vec<String> {
    let mut errors = Vec::new();
    let Some(object) = row.as_object() else {
        return vec!["declaration_not_object".to_owned()];
    };
    let kind = match object.get("kind").and_then(Value::as_str) {
        Some("case") => Some(DeclarationKind::Case),
        Some("branch") => Some(DeclarationKind::Branch),
        _ => {
            errors.push("declaration_kind_invalid".to_owned());
            None
        }
    };
    for key in RUNTIME_BOUND_DECLARATION_KEYS {
        if object.contains_key(key) {
            errors.push(format!(
                "runtime_bound_field_in_compile_time_declaration:{key}"
            ));
        }
    }
    scan_runtime_bound_keys(row, false, true, &mut errors);
    if let Some(kind) = kind {
        let mut expected = CASE_DECLARATION_KEYS
            .into_iter()
            .map(str::to_owned)
            .collect::<BTreeSet<_>>();
        if kind == DeclarationKind::Branch {
            expected.extend(BRANCH_DECLARATION_EXTRA_KEYS.into_iter().map(str::to_owned));
        }
        let actual = json_key_set(row);
        for missing in expected.difference(&actual) {
            errors.push(format!("declaration_key_missing:{missing}"));
        }
        for unexpected in actual.difference(&expected) {
            if !RUNTIME_BOUND_DECLARATION_KEYS.contains(&unexpected.as_str()) {
                errors.push(format!("declaration_key_unknown:{unexpected}"));
            }
        }
    }

    if object.get("schema_v").and_then(Value::as_u64) != Some(1) {
        errors.push("declaration_schema_version_invalid".to_owned());
    }
    if object.get("declaration_stage").and_then(Value::as_str)
        != Some(SCHEMA_V2_DECLARATION_STAGE)
    {
        errors.push("declaration_stage_invalid".to_owned());
    }
    if object.get("closure_kind").and_then(Value::as_str) != Some("behavioral") {
        errors.push("active_or_non_behavioral_closure_claim".to_owned());
    }
    if object.get("status").and_then(Value::as_str) == Some("CLOSED")
        || object.get("covered").and_then(Value::as_bool) == Some(true)
    {
        errors.push("active_closure_claim".to_owned());
    }

    let obligation_id = object
        .get("obligation_id")
        .and_then(Value::as_str)
        .unwrap_or("");
    let binding_id = object
        .get("binding_id")
        .and_then(Value::as_str)
        .unwrap_or("");
    if id_has_wildcard_or_prefix_shape(obligation_id)
        || id_has_wildcard_or_prefix_shape(binding_id)
    {
        errors.push("wildcard_or_prefix_declaration_id".to_owned());
    }
    let packet = object
        .get("provenance")
        .and_then(|provenance| provenance.get("legacy_packet"))
        .and_then(Value::as_str)
        .unwrap_or("");
    if !KNOWN_PACKETS.contains(&packet) {
        errors.push("declaration_legacy_packet_unknown".to_owned());
    }
    if let Some(kind) = kind {
        if !obligation_id.is_empty()
            && KNOWN_PACKETS.contains(&packet)
            && binding_id != declaration_binding_id(packet, kind, obligation_id)
        {
            errors.push("nondeterministic_declaration_binding_id".to_owned());
        }
    }

    let test_id = object.get("test_id").and_then(Value::as_str).unwrap_or("");
    if test_id.is_empty() {
        errors.push("empty_test_id".to_owned());
    }
    let mut required_seen = BTreeSet::new();
    let mut required_count = 0usize;
    if let Some(required) = object
        .get("required_test_ids")
        .and_then(Value::as_array)
    {
        required_count = required.len();
        for entry in required {
            let Some(text) = entry.as_str().filter(|text| !text.is_empty()) else {
                errors.push("empty_required_test_id_entry".to_owned());
                continue;
            };
            if !required_seen.insert(text.to_owned()) {
                errors.push(format!("duplicate_required_test_id:{text}"));
            }
        }
    }
    if required_count == 0 {
        errors.push("empty_required_test_ids".to_owned());
    }
    if !test_id.is_empty() && !required_seen.contains(test_id) {
        errors.push("primary_test_not_required".to_owned());
    }

    for key in ["public_entry", "trigger", "observable"] {
        validate_missing_evidence_value(object.get(key), key, &mut errors);
    }
    match object
        .get("artifact_requirement_refs")
        .and_then(Value::as_array)
    {
        Some(rows) if !rows.is_empty() => {
            for (index, artifact_requirement) in rows.iter().enumerate() {
                validate_missing_evidence_value(
                    Some(artifact_requirement),
                    &format!("artifact_requirement_refs[{index}]"),
                    &mut errors,
                );
            }
        }
        _ => errors.push("artifact_requirement_refs_missing_pending_slot".to_owned()),
    }

    let provenance = object.get("provenance").and_then(Value::as_object);
    if provenance.is_none() {
        errors.push("declaration_provenance_missing".to_owned());
    }
    if let Some(provenance) = provenance {
        if provenance.get("runtime_bound").and_then(Value::as_bool) != Some(false)
            || provenance.get("active_closure").and_then(Value::as_bool) != Some(false)
            || provenance.get("topology_class").and_then(Value::as_str)
                != Some("candidate_relative_compile_time_declaration")
        {
            errors.push("declaration_provenance_active_or_runtime_bound".to_owned());
        }
        let legacy_basis = provenance
            .get("legacy_basis")
            .and_then(Value::as_str)
            .unwrap_or("");
        if forbidden_migration_basis(legacy_basis) {
            errors.push(format!(
                "forbidden_basis_not_translatable:{legacy_basis}"
            ));
        }
    }

    let contract_ref = object.get("original_contract_ref");
    let contract_valid = contract_ref.is_some_and(|value| {
        value.get("reference_status").and_then(Value::as_str)
            == Some("exact_frozen_ledger_entry")
            || value.get("status").and_then(Value::as_str)
                == Some("missing_required_machine_exact_evidence")
    });
    if !contract_valid {
        errors.push("original_contract_ref_not_exact_or_pending".to_owned());
    }

    let Some(disposition) = object.get("disposition").and_then(Value::as_object) else {
        errors.push("declaration_disposition_missing".to_owned());
        errors.sort();
        errors.dedup();
        return errors;
    };
    let expected_disposition_keys = DISPOSITION_KEYS
        .into_iter()
        .map(str::to_owned)
        .collect::<BTreeSet<_>>();
    let actual_disposition_keys = disposition.keys().cloned().collect::<BTreeSet<_>>();
    if actual_disposition_keys != expected_disposition_keys {
        errors.push("declaration_disposition_keys_invalid".to_owned());
    }
    if disposition.get("status").and_then(Value::as_str)
        != Some(SCHEMA_V2_DECLARATION_PENDING)
        || disposition.get("active_closure").and_then(Value::as_bool) != Some(false)
    {
        errors.push("active_closure_claim".to_owned());
    }
    let missing_slots_valid = disposition
        .get("missing_evidence_slots")
        .and_then(Value::as_array)
        .is_some_and(|slots| {
            !slots.is_empty()
                && slots
                    .iter()
                    .all(|slot| slot.as_str().is_some_and(|text| !text.is_empty()))
        });
    if !missing_slots_valid {
        errors.push("declaration_missing_evidence_slots_invalid".to_owned());
    }
    let markers_valid = disposition
        .get("basis_translation_markers")
        .and_then(Value::as_array)
        .is_some_and(|markers| markers.iter().all(|marker| marker.is_string()));
    if !markers_valid {
        errors.push("basis_translation_markers_invalid".to_owned());
    }
    if let (Some(kind), Some(obligation)) = (
        kind,
        object.get("obligation_id").and_then(Value::as_str),
    ) {
        if KNOWN_PACKETS.contains(&packet)
            && disposition.get("disposition_id").and_then(Value::as_str)
                != Some(declaration_disposition_id(packet, kind, obligation).as_str())
        {
            errors.push("nondeterministic_declaration_disposition_id".to_owned());
        }
    }
    if let Some(legacy_basis) = object
        .get("provenance")
        .and_then(|provenance| provenance.get("legacy_basis"))
        .and_then(Value::as_str)
    {
        if matches!(legacy_basis, "merged_spine" | "representative_many_to_one" | "split") {
            let has_marker = disposition
                .get("basis_translation_markers")
                .and_then(Value::as_array)
                .is_some_and(|markers| {
                    markers
                        .iter()
                        .any(|marker| marker.as_str() == Some(SCHEMA_V2_BASIS_NOT_TRANSLATABLE))
                });
            if !has_marker {
                errors.push("missing_basis_not_directly_translatable".to_owned());
            }
        }
    }

    if let Some(kind) = kind {
        validate_runtime_hydration_requirements(
            object.get("runtime_hydration_requirements"),
            kind,
            &mut errors,
        );
        if kind == DeclarationKind::Branch {
            validate_missing_evidence_value(object.get("rust_site"), "rust_site", &mut errors);
            validate_missing_evidence_value(
                object.get("mutation_requirement"),
                "mutation_requirement",
                &mut errors,
            );
            match object.get("original_arm") {
                Some(value)
                    if value.get("status").and_then(Value::as_str)
                        == Some("missing_required_machine_exact_evidence") => {}
                Some(value) if value.is_object() => {
                    for field in [
                        "file",
                        "function",
                        "line",
                        "branch_type",
                        "predicate_text_or_exact_semantic_paraphrase",
                        "arm_direction",
                        "successor_mapping_status",
                    ] {
                        if value.get(field).is_none() {
                            errors.push(format!("original_arm_fields_missing:{field}"));
                        }
                    }
                    if value.get("successor_mapping_status").and_then(Value::as_str)
                        != Some(SCHEMA_V2_MISSING_SUCCESSOR_MAPPING)
                    {
                        errors.push("original_arm_successor_mapping_invented".to_owned());
                    }
                    let arm_direction = value.get("arm_direction").and_then(Value::as_str);
                    let unresolved = value.get("direction_unresolved").and_then(Value::as_bool);
                    if arm_direction == Some("both_directions") && unresolved != Some(true) {
                        errors.push("unresolved_if_direction_collapsed".to_owned());
                    }
                    if unresolved == Some(true) && arm_direction != Some("both_directions") {
                        errors.push("original_arm_direction_inconsistent".to_owned());
                    }
                }
                _ => errors.push("original_arm_missing".to_owned()),
            }
        } else {
            for key in BRANCH_DECLARATION_EXTRA_KEYS {
                if object.contains_key(key) {
                    errors.push(format!("case_declaration_has_branch_field:{key}"));
                }
            }
        }
    }

    errors.sort();
    errors.dedup();
    errors
}

pub fn validate_declaration_json_rows(rows: &[Value]) -> Vec<String> {
    let mut errors = Vec::new();
    let mut obligations = BTreeSet::new();
    let mut binding_ids = BTreeSet::new();
    let mut disposition_ids = BTreeSet::new();
    for (index, row) in rows.iter().enumerate() {
        errors.extend(
            validate_declaration_json(row)
                .into_iter()
                .map(|error| format!("declarations[{index}]:{error}")),
        );
        let kind = row.get("kind").and_then(Value::as_str).unwrap_or("");
        let obligation = row
            .get("obligation_id")
            .and_then(Value::as_str)
            .unwrap_or("");
        if !obligation.is_empty() && !obligations.insert((kind.to_owned(), obligation.to_owned())) {
            errors.push(format!(
                "declarations[{index}]:duplicate_declaration_obligation:{kind}:{obligation}"
            ));
        }
        if let Some(binding_id) = row.get("binding_id").and_then(Value::as_str) {
            if !binding_ids.insert(binding_id.to_owned()) {
                errors.push(format!(
                    "declarations[{index}]:duplicate_declaration_binding_id:{binding_id}"
                ));
            }
        }
        if let Some(disposition_id) = row
            .get("disposition")
            .and_then(|disposition| disposition.get("disposition_id"))
            .and_then(Value::as_str)
        {
            if !disposition_ids.insert(disposition_id.to_owned()) {
                errors.push(format!(
                    "declarations[{index}]:duplicate_declaration_disposition_id:{disposition_id}"
                ));
            }
        }
    }
    errors.sort();
    errors.dedup();
    errors
}

#[derive(Clone, Debug)]
pub struct CaseBinding {
    pub case_id: String,
    pub test_id: String,
    pub basis: &'static str,
    pub required_test_ids: Vec<String>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum BranchBindingBasis {
    ExactBehavior,
    BehaviorEquivalence,
    MergedSpine,
}

impl BranchBindingBasis {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::ExactBehavior => "exact_behavior",
            Self::BehaviorEquivalence => "behavior_equivalence",
            Self::MergedSpine => "merged_spine",
        }
    }
}

#[derive(Clone, Debug)]
pub struct BranchBinding {
    pub branch_id: String,
    pub test_id: String,
    pub basis: BranchBindingBasis,
    pub required_test_ids: Vec<String>,
}

fn oracle_approved_basis(basis: &str) -> bool {
    matches!(
        basis,
        "exact"
            | "split"
            | "merged_spine"
            | "behavioral_equivalent"
            | "clock_equality_plus_owner_flow_bracket"
    )
}

fn approved_case_basis(basis: &str) -> bool {
    oracle_approved_basis(basis)
        || matches!(basis, "behavior_equivalence" | "representative_many_to_one")
}

fn approved_branch_basis(basis: &str) -> bool {
    oracle_approved_basis(basis) || matches!(basis, "exact_behavior" | "behavior_equivalence")
}

fn append_packet_cases(
    packet: &'static str,
    append: fn(&mut Vec<CaseBinding>),
    rows: &mut Vec<(&'static str, CaseBinding)>,
) {
    let mut packet_rows = Vec::new();
    append(&mut packet_rows);
    rows.extend(packet_rows.into_iter().map(|binding| (packet, binding)));
}

fn append_packet_branches(
    packet: &'static str,
    append: fn(&mut Vec<BranchBinding>),
    rows: &mut Vec<(&'static str, BranchBinding)>,
) {
    let mut packet_rows = Vec::new();
    append(&mut packet_rows);
    rows.extend(packet_rows.into_iter().map(|binding| (packet, binding)));
}

fn duplicate_details(ids: &BTreeMap<String, BTreeMap<&'static str, usize>>) -> String {
    ids.iter()
        .filter(|(_, packets)| packets.values().copied().sum::<usize>() > 1)
        .map(|(id, packets)| {
            let packets = packets
                .iter()
                .map(|(packet, count)| format!("{packet}={count}"))
                .collect::<Vec<_>>()
                .join(",");
            format!("{id}[{packets}]")
        })
        .collect::<Vec<_>>()
        .join("; ")
}

fn validate_case_bindings(rows: &[(&'static str, CaseBinding)]) {
    let mut invalid = BTreeMap::<String, Vec<(&'static str, &'static str)>>::new();
    let mut ids = BTreeMap::<String, BTreeMap<&'static str, usize>>::new();
    for (packet, binding) in rows {
        *ids.entry(binding.case_id.clone())
            .or_default()
            .entry(*packet)
            .or_insert(0) += 1;
        if !approved_case_basis(binding.basis) {
            invalid
                .entry(binding.case_id.clone())
                .or_default()
                .push((*packet, binding.basis));
        }
    }
    if !invalid.is_empty() {
        let details = invalid
            .iter()
            .map(|(case_id, entries)| {
                let entries = entries
                    .iter()
                    .map(|(packet, basis)| format!("{packet}:{basis}"))
                    .collect::<Vec<_>>()
                    .join(",");
                format!("{case_id}[{entries}]")
            })
            .collect::<Vec<_>>()
            .join("; ");
        panic!(
            "invalid case binding basis entries; compile_only and type_enforced are rejected outright, owner_judgment is not evidence, and approved bases are exact, split, merged_spine, behavioral_equivalent, clock_equality_plus_owner_flow_bracket plus existing schema representations behavior_equivalence and representative_many_to_one: {details}"
        );
    }
    let duplicates = duplicate_details(&ids);
    if !duplicates.is_empty() {
        panic!("duplicate case binding ids across packets: {duplicates}");
    }
}

fn validate_branch_bindings(rows: &[(&'static str, BranchBinding)]) {
    let mut invalid = BTreeMap::<String, Vec<(&'static str, &'static str)>>::new();
    let mut ids = BTreeMap::<String, BTreeMap<&'static str, usize>>::new();
    for (packet, binding) in rows {
        *ids.entry(binding.branch_id.clone())
            .or_default()
            .entry(*packet)
            .or_insert(0) += 1;
        if !approved_branch_basis(binding.basis.as_str()) {
            invalid
                .entry(binding.branch_id.clone())
                .or_default()
                .push((*packet, binding.basis.as_str()));
        }
    }
    if !invalid.is_empty() {
        let details = invalid
            .iter()
            .map(|(branch_id, entries)| {
                let entries = entries
                    .iter()
                    .map(|(packet, basis)| format!("{packet}:{basis}"))
                    .collect::<Vec<_>>()
                    .join(",");
                format!("{branch_id}[{entries}]")
            })
            .collect::<Vec<_>>()
            .join("; ");
        panic!(
            "invalid branch binding basis entries; compile_only and type_enforced are rejected outright, owner_judgment is not evidence, and approved bases are exact, split, merged_spine, behavioral_equivalent, clock_equality_plus_owner_flow_bracket plus existing schema representations exact_behavior and behavior_equivalence: {details}"
        );
    }
    let duplicates = duplicate_details(&ids);
    if !duplicates.is_empty() {
        panic!("duplicate branch binding ids across packets: {duplicates}");
    }
}

fn test_id(module: &str, case: &str) -> String {
    format!("c2_spine::{module}::{case}")
}

fn exact(case_id: &str, module: &str, case: &str) -> CaseBinding {
    let test_id = test_id(module, case);
    CaseBinding {
        case_id: case_id.to_owned(),
        required_test_ids: vec![test_id.clone()],
        test_id,
        basis: "exact",
    }
}

fn matrix_representative(mode: &str, class: &str, boundary: &str) -> String {
    let boundary_id = if boundary == "required-1" {
        "required_minus1_capture_stage_no_io_zero_spawn"
    } else {
        "required_plus1_reaches_spawn"
    };
    format!("c2_toollease_matrix_{mode}_{class}_{boundary_id}")
}

pub const LEGACY_CASE_PACKET_ROW_COUNT: usize = 689;
pub const LEGACY_BRANCH_PACKET_ROW_COUNT: usize = 366;

fn legacy_case_packet_rows() -> Vec<(&'static str, CaseBinding)> {
    let mut rows = Vec::new();
    append_packet_cases("bindings_w1", bindings_w1::append_cases, &mut rows);
    append_packet_cases("bindings_w2", bindings_w2::append_cases, &mut rows);
    append_packet_cases("bindings_w3", bindings_w3::append_cases, &mut rows);
    append_packet_cases(
        "bindings_r2_repairs",
        bindings_r2_repairs::append_cases,
        &mut rows,
    );
    append_packet_cases(
        "bindings_token_repair",
        bindings_token_repair::append_cases,
        &mut rows,
    );
    append_packet_cases("bindings_w4", bindings_w4::append_cases, &mut rows);
    append_packet_cases("bindings_w5", bindings_w5::append_cases, &mut rows);
    append_packet_cases("bindings_w6", bindings_w6::append_cases, &mut rows);
    append_packet_cases("bindings_w7", bindings_w7::append_cases, &mut rows);
    append_packet_cases("bindings_w8", bindings_w8::append_cases, &mut rows);
    append_packet_cases("bindings_w9", bindings_w9::append_cases, &mut rows);
    append_packet_cases("bindings_w10", bindings_w10::append_cases, &mut rows);
    append_packet_cases("bindings_w11", bindings_w11::append_cases, &mut rows);
    append_packet_cases("bindings_w12", bindings_w12::append_cases, &mut rows);
    append_packet_cases("bindings_w13", bindings_w13::append_cases, &mut rows);
    validate_case_bindings(&rows);
    rows
}

fn legacy_branch_packet_rows() -> Vec<(&'static str, BranchBinding)> {
    let mut rows = Vec::new();
    append_packet_branches("bindings_w1", bindings_w1::append_branches, &mut rows);
    append_packet_branches("bindings_w2", bindings_w2::append_branches, &mut rows);
    append_packet_branches("bindings_w3", bindings_w3::append_branches, &mut rows);
    append_packet_branches(
        "bindings_r2_repairs",
        bindings_r2_repairs::append_branches,
        &mut rows,
    );
    append_packet_branches(
        "bindings_token_repair",
        bindings_token_repair::append_branches,
        &mut rows,
    );
    append_packet_branches("bindings_w4", bindings_w4::append_branches, &mut rows);
    append_packet_branches("bindings_w5", bindings_w5::append_branches, &mut rows);
    append_packet_branches("bindings_w6", bindings_w6::append_branches, &mut rows);
    append_packet_branches("bindings_w7", bindings_w7::append_branches, &mut rows);
    append_packet_branches("bindings_w8", bindings_w8::append_branches, &mut rows);
    append_packet_branches("bindings_w9", bindings_w9::append_branches, &mut rows);
    append_packet_branches("bindings_w10", bindings_w10::append_branches, &mut rows);
    append_packet_branches("bindings_w11", bindings_w11::append_branches, &mut rows);
    append_packet_branches("bindings_w12", bindings_w12::append_branches, &mut rows);
    append_packet_branches("bindings_w13", bindings_w13::append_branches, &mut rows);
    validate_branch_bindings(&rows);
    rows
}

pub fn case_bindings() -> Vec<CaseBinding> {
    legacy_case_packet_rows()
        .into_iter()
        .map(|(_, binding)| binding)
        .collect()
}

pub fn branch_bindings() -> Vec<BranchBinding> {
    legacy_branch_packet_rows()
        .into_iter()
        .map(|(_, binding)| binding)
        .collect()
}

/// Migrate every legacy packet row into exactly one candidate-relative
/// schema-v2 declaration-stage disposition.  These declarations deliberately
/// remain pending: the in-tree packets contain same-run test requirements, but
/// they do not contain adjudicated public entries, triggers, observables,
/// Python-to-Rust successor mappings, exact Rust branch sites, or post-freeze
/// dual-seed runtime hydration.
pub fn schema_v2_declarations() -> Vec<SchemaV2Declaration> {
    let case_rows = legacy_case_packet_rows();
    let branch_rows = legacy_branch_packet_rows();
    assert_eq!(
        case_rows.len(),
        LEGACY_CASE_PACKET_ROW_COUNT,
        "legacy case packet row count changed; WI-C-06 migration inventory must remain exact"
    );
    assert_eq!(
        branch_rows.len(),
        LEGACY_BRANCH_PACKET_ROW_COUNT,
        "legacy branch packet row count changed; WI-C-06 migration inventory must remain exact"
    );
    let mut declarations = Vec::with_capacity(case_rows.len() + branch_rows.len());
    declarations.extend(
        case_rows
            .iter()
            .map(|(packet, binding)| declaration_from_case(packet, binding)),
    );
    declarations.extend(
        branch_rows
            .iter()
            .map(|(packet, binding)| declaration_from_branch(packet, binding)),
    );
    let errors = validate_schema_v2_declarations(&declarations);
    assert!(
        errors.is_empty(),
        "schema-v2 declaration migration validation failed closed: {errors:?}"
    );
    declarations
}
