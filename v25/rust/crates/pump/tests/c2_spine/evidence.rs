#![allow(dead_code)]

use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::os::unix::fs::PermissionsExt;
use std::panic::{AssertUnwindSafe, catch_unwind};
use std::path::{Path, PathBuf};
use std::sync::{Mutex, OnceLock};

use serde_json::{Value, json};

use crate::{bindings, owner_rulings, support};

pub mod repin {
    include!("repin.rs");
}

pub mod owner_residual_rulings {
    include!("owner_residual_rulings.rs");
}

pub mod owner_residual_r5 {
    include!("owner_residual_r5.rs");
}

pub struct Case {
    pub module: &'static str,
    pub id: &'static str,
    pub test_id: &'static str,
    pub run: fn(),
}

impl Case {
    pub const fn new(
        module: &'static str,
        id: &'static str,
        test_id: &'static str,
        run: fn(),
    ) -> Self {
        Self {
            module,
            id,
            test_id,
            run,
        }
    }
}

#[derive(Clone, Debug)]
pub struct CaseOutcome {
    pub module: String,
    pub test_id: String,
    pub status: String,
    pub panic: Option<String>,
}

impl CaseOutcome {
    pub fn pass(case: &Case) -> Self {
        Self {
            module: case.module.to_owned(),
            test_id: case.test_id.to_owned(),
            status: "pass".to_owned(),
            panic: None,
        }
    }

    pub fn fail(case: &Case, panic: String) -> Self {
        Self {
            module: case.module.to_owned(),
            test_id: case.test_id.to_owned(),
            status: "fail".to_owned(),
            panic: Some(panic),
        }
    }
}

#[derive(Default)]
struct Collector {
    test_evidence: BTreeMap<String, Value>,
    sections: BTreeMap<String, Value>,
}

static COLLECTOR: OnceLock<Mutex<Collector>> = OnceLock::new();
static CASE_OUTCOMES: OnceLock<Mutex<BTreeMap<String, bool>>> = OnceLock::new();

pub fn install_collector() {
    let _ = COLLECTOR.set(Mutex::new(Collector::default()));
    let _ = CASE_OUTCOMES.set(Mutex::new(BTreeMap::new()));
}

fn collector_snapshot() -> Option<Collector> {
    COLLECTOR.get().map(|collector| {
        let guard = collector
            .lock()
            .unwrap_or_else(|poisoned| poisoned.into_inner());
        Collector {
            test_evidence: guard.test_evidence.clone(),
            sections: guard.sections.clone(),
        }
    })
}

fn store_test_evidence(test: &str, value: &Value) -> bool {
    let Some(collector) = COLLECTOR.get() else {
        return false;
    };
    let mut guard = collector
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner());
    guard.test_evidence.insert(test.to_owned(), value.clone());
    true
}

fn store_section(section: &str, value: &Value) -> bool {
    let Some(collector) = COLLECTOR.get() else {
        return false;
    };
    let mut guard = collector
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner());
    guard.sections.insert(section.to_owned(), value.clone());
    true
}

fn seed_dir() -> Option<PathBuf> {
    std::env::var_os("PG_AGENT_C2_SEED_DIR").map(PathBuf::from)
}

fn legacy_write(name: &str, value: &Value) {
    let Some(dir) = seed_dir() else {
        return;
    };
    fs::create_dir_all(&dir).expect("c2 evidence dir create");
    let _ = fs::set_permissions(&dir, fs::Permissions::from_mode(0o700));
    let path = dir.join(name);
    fs::write(&path, support::json_bytes(value)).expect("c2 evidence write");
    let _ = fs::set_permissions(&path, fs::Permissions::from_mode(0o600));
}

pub fn emit_test_evidence(test: &str, value: Value) {
    if !store_test_evidence(test, &value) {
        legacy_write(&format!("{test}.json"), &value);
    }
}

pub fn test_evidence(test: &str) -> Option<Value> {
    COLLECTOR.get().and_then(|collector| {
        let guard = collector
            .lock()
            .unwrap_or_else(|poisoned| poisoned.into_inner());
        guard.test_evidence.get(test).cloned()
    })
}

pub fn test_passed(test: &str) -> Option<bool> {
    CASE_OUTCOMES.get().and_then(|outcomes| {
        let guard = outcomes
            .lock()
            .unwrap_or_else(|poisoned| poisoned.into_inner());
        guard.get(test).copied()
    })
}

pub fn emit_section_evidence(section: &str, legacy_file: &str, value: Value) {
    if !store_section(section, &value) {
        legacy_write(legacy_file, &value);
    }
}

pub fn run_module_filtered(module: &str, cases: &[Case]) {
    let filter = std::env::var("C2_CASE").ok();
    for case in cases {
        if filter
            .as_deref()
            .is_some_and(|wanted| !case.id.contains(wanted) && !case.test_id.contains(wanted))
        {
            continue;
        }
        println!("c2 debug mirror {module} {}", case.test_id);
        (case.run)();
    }
}

fn panic_text(payload: &(dyn std::any::Any + Send)) -> String {
    if let Some(text) = payload.downcast_ref::<&str>() {
        (*text).to_owned()
    } else if let Some(text) = payload.downcast_ref::<String>() {
        text.clone()
    } else {
        "non-string panic".to_owned()
    }
}

pub fn run_case(case: &Case) -> CaseOutcome {
    let outcome = match catch_unwind(AssertUnwindSafe(case.run)) {
        Ok(()) => CaseOutcome::pass(case),
        Err(payload) => CaseOutcome::fail(case, redact_temp_paths(&panic_text(&*payload))),
    };
    if let Some(outcomes) = CASE_OUTCOMES.get() {
        let mut guard = outcomes
            .lock()
            .unwrap_or_else(|poisoned| poisoned.into_inner());
        guard.insert(case.test_id.to_owned(), outcome.status == "pass");
    }
    outcome
}

fn load_json_repo(path: &str) -> Value {
    let full = support::repo_root().join(path);
    serde_json::from_slice(&fs::read(&full).unwrap_or_else(|error| panic!("read {path}: {error}")))
        .unwrap_or_else(|error| panic!("json {path}: {error}"))
}

fn ledger_path() -> PathBuf {
    support::repo_root().join("v25/tests/fixtures/c2_spine/obligation_ledger.json")
}

fn insert(object: &mut Value, key: &str, value: Value) {
    object
        .as_object_mut()
        .expect("closure object")
        .insert(key.to_owned(), value);
}

fn string_array(value: &Value) -> Vec<String> {
    value
        .as_array()
        .into_iter()
        .flatten()
        .filter_map(Value::as_str)
        .map(str::to_owned)
        .collect()
}

fn value_contains_string(array: &Value, wanted: &str) -> bool {
    array
        .as_array()
        .is_some_and(|rows| rows.iter().any(|item| item.as_str() == Some(wanted)))
}

fn rollup_child_closed(
    kind: &str,
    id: &str,
    closed_cases: &BTreeSet<String>,
    closed_branches: &BTreeSet<String>,
) -> bool {
    match kind {
        "case" => closed_cases.contains(id),
        "branch" => closed_branches.contains(id),
        _ => false,
    }
}

type SourceKey = (String, String, u64, u64);

fn source_key(original: &Value) -> Option<SourceKey> {
    Some((
        original.get("file")?.as_str()?.to_owned(),
        original.get("function")?.as_str()?.to_owned(),
        original.get("start")?.as_u64()?,
        original.get("end")?.as_u64()?,
    ))
}

fn count_strings(counts: &BTreeMap<&'static str, usize>) -> Value {
    json!({
        "done_when": format!("{}/12", counts.get("done_when").copied().unwrap_or(0)),
        "families": format!("{}/23", counts.get("family").copied().unwrap_or(0)),
        "cases": format!("{}/798", counts.get("case").copied().unwrap_or(0)),
        "branches": format!("{}/516", counts.get("branch").copied().unwrap_or(0)),
        "refs": format!("{}/4488", counts.get("function_ref").copied().unwrap_or(0)),
    })
}

pub struct ClosureArtifacts {
    pub summary: Value,
    pub counts: Value,
    pub closure_complete: bool,
    pub exact_required_closed_count: usize,
    pub owner_rulings: Value,
    pub owner_ruling_closed_count: usize,
    pub owner_residual_rulings: Value,
    pub owner_residual_closed_count: usize,
    pub owner_residual_relocated_c3_count: usize,
    pub legacy_diagnostic_projection: Value,
}

const W13_CLOCK_MATRIX_TEST_ID: &str =
    "c2_spine::cases_w13::c2_w13_clock_matrix_required_per_key_bracket";
const W13_COLLAPSE_WITNESS_TEST_ID: &str =
    "c2_spine::cases_w13::c2_w13_required_collapse_witness_machine_determinants";
const W12_CLOCK_BRACKET_TEST_ID: &str =
    "c2_spine::cases_w12::c2_w12_clock_bracket_required_minus1_equal_plus1";
const W12_COLLAPSE_WITNESS_TEST_ID: &str =
    "c2_spine::cases_w12::c2_w12_witness_collapse_records_machine_determinants";
const W12_STABILITY_TEST_ID: &str =
    "c2_spine::cases_w12::c2_w12_zz_stability_matrix_20_repetitions_controlled_load";
const W12_AUTHORITY_TEST_ID: &str = "c2_spine::cases_w12::c2_w12_authority_citations_f1_f2_f3";
const W12_PARTITION_TEST_ID: &str =
    "c2_spine::cases_w12::c2_w12_partition_witness_required_plus_category";
const TOOLLEASE_SELECTION_EQ_TEST_ID: &str =
    "c2_spine::cases_toollease::c2_toollease_matrix_selection_equivalence_single_fair_owner_stub";
const TOOLLEASE_LANGUAGE_EQ_TEST_ID: &str =
    "c2_spine::cases_toollease::c2_toollease_matrix_per_language_declaration_digest_artifact_mode";

fn exact_required_matrix_parts(case_id: &str) -> Option<(&str, &str, &str)> {
    let suffix = case_id.strip_prefix("C2.TOOLLEASE.MATRIX.")?;
    let parts = suffix.split('.').collect::<Vec<_>>();
    if parts.len() != 4 || parts[3] != "required" {
        return None;
    }
    let selection = parts[0];
    let mode = parts[1];
    let language = parts[2];
    if !matches!(selection, "single" | "fair") {
        return None;
    }
    if !matches!(
        mode,
        "v1_invoke" | "v2_invoke" | "prepare" | "release" | "inspect"
    ) {
        return None;
    }
    if !matches!(
        language,
        "python" | "javascript" | "typescript" | "go" | "rust" | "swift"
    ) {
        return None;
    }
    Some((selection, mode, language))
}

fn exact_required_artifact_class(language: &str) -> &'static str {
    match language {
        "python" | "javascript" | "typescript" => "script",
        "go" | "rust" | "swift" => "executable",
        _ => unreachable!("exact required matrix language was validated"),
    }
}

fn expected_exact_required_test_ids(mode: &str, artifact_class: &str) -> BTreeSet<String> {
    [
        W13_CLOCK_MATRIX_TEST_ID.to_owned(),
        W13_COLLAPSE_WITNESS_TEST_ID.to_owned(),
        W12_CLOCK_BRACKET_TEST_ID.to_owned(),
        format!("c2_spine::cases_w12::c2_w12_matrix_{mode}_{artifact_class}_required_minus1"),
        format!("c2_spine::cases_w12::c2_w12_matrix_{mode}_{artifact_class}_required_plus1"),
        W12_COLLAPSE_WITNESS_TEST_ID.to_owned(),
        W12_STABILITY_TEST_ID.to_owned(),
        W12_AUTHORITY_TEST_ID.to_owned(),
        W12_PARTITION_TEST_ID.to_owned(),
        TOOLLEASE_SELECTION_EQ_TEST_ID.to_owned(),
        TOOLLEASE_LANGUAGE_EQ_TEST_ID.to_owned(),
    ]
    .into_iter()
    .collect()
}

struct SchemaV2DeclarationMigration {
    section: Value,
    links: BTreeMap<String, (String, String)>,
    declarations: Vec<bindings::SchemaV2Declaration>,
}

fn validate_declarations_against_ledger(
    declarations: &[bindings::SchemaV2Declaration],
    base_entries: &[Value],
) -> Vec<String> {
    let mut errors = Vec::new();
    let ledger = base_entries
        .iter()
        .filter_map(|entry| {
            Some((
                entry.get("id").and_then(Value::as_str)?.to_owned(),
                entry.get("kind").and_then(Value::as_str)?.to_owned(),
            ))
        })
        .collect::<BTreeMap<_, _>>();
    for declaration in declarations {
        let label = format!(
            "{}:{}",
            declaration.kind.as_str(),
            declaration.obligation_id
        );
        match ledger.get(&declaration.obligation_id) {
            None => errors.push(format!("unknown_ledger_obligation_id:{label}")),
            Some(kind) if kind != declaration.kind.as_str() => errors.push(format!(
                "ledger_obligation_kind_mismatch:{label}:ledger:{kind}"
            )),
            Some(_) => {}
        }
    }
    errors.sort();
    errors.dedup();
    errors
}

fn declaration_original_contract_ref(base: &Value) -> Value {
    let source_ref = base.get("source_ref").cloned().unwrap_or(Value::Null);
    json!({
        "reference_status": "exact_frozen_ledger_entry",
        "ledger_sha256": bindings::BASELINE_LEDGER_SHA256,
        "ledger_entry_id": base.get("id").cloned().unwrap_or(Value::Null),
        "ledger_entry_kind": base.get("kind").cloned().unwrap_or(Value::Null),
        "ledger_json_pointer": source_ref.get("json_pointer").cloned().unwrap_or(Value::Null),
        "archive_member": source_ref.get("archive_member").cloned().unwrap_or(Value::Null),
        "source_sha256": base.get("source_sha256").cloned().unwrap_or(Value::Null),
        "source_ref": source_ref,
    })
}

fn declaration_original_arm_from_extraction(extracted: &Value) -> Result<Value, String> {
    let source = extracted
        .get("source")
        .filter(|value| value.is_object())
        .ok_or_else(|| "branch extraction source missing".to_owned())?;
    let extraction = extracted
        .get("extraction")
        .filter(|value| value.is_object())
        .ok_or_else(|| "branch extraction payload missing".to_owned())?;
    let obligation = extraction
        .get("obligation_extraction")
        .filter(|value| value.is_object())
        .ok_or_else(|| "branch obligation extraction missing".to_owned())?;
    let arm_direction = obligation
        .get("arm_direction")
        .and_then(Value::as_str)
        .ok_or_else(|| "branch arm direction missing".to_owned())?;
    let node_text = extraction
        .get("node_text")
        .and_then(Value::as_str)
        .or_else(|| extraction.get("statement_text").and_then(Value::as_str))
        .ok_or_else(|| "branch exact node text missing".to_owned())?;
    let direction_unresolved = arm_direction == "both_directions";
    let spec = algebra_extraction_spec("branch_arm_obligations");
    Ok(json!({
        "extraction_status": extraction.get("status").cloned().unwrap_or(Value::Null),
        "file": source.get("file").cloned().unwrap_or(Value::Null),
        "function": source.get("function").cloned().unwrap_or(Value::Null),
        "line": source.get("line").cloned().unwrap_or(Value::Null),
        "branch_type": source.get("branch_type").cloned().unwrap_or(Value::Null),
        "predicate_text_or_exact_semantic_paraphrase": node_text,
        "arm_direction": arm_direction,
        "successor_mapping_status": bindings::SCHEMA_V2_MISSING_SUCCESSOR_MAPPING,
        "arm_direction_status": obligation.get("arm_direction_status").cloned().unwrap_or(Value::Null),
        "successor_predicate": obligation.get("successor_predicate").cloned().unwrap_or(Value::Null),
        "direction_unresolved": direction_unresolved,
        "unresolved_reason": if direction_unresolved {
            obligation.get("basis").cloned().unwrap_or(Value::Null)
        } else {
            Value::Null
        },
        "behavioral_observables_status": obligation
            .get("behavioral_observables_status")
            .cloned()
            .unwrap_or(Value::Null),
        "exact_line_text": source.get("exact_line_text").cloned().unwrap_or(Value::Null),
        "source_extraction_sha256": extraction
            .get("source_extraction_sha256")
            .cloned()
            .unwrap_or(Value::Null),
        "extraction_artifact": {
            "path": format!("v25/tests/fixtures/c2_contract/{}", spec.filename),
            "sha256": spec.sha256,
        },
    }))
}

fn validate_original_arm_against_extraction(
    original_arm: &Value,
    extracted: &Value,
) -> Vec<String> {
    match declaration_original_arm_from_extraction(extracted) {
        Ok(expected) if expected == *original_arm => Vec::new(),
        Ok(_) => vec!["original_arm_extraction_mismatch".to_owned()],
        Err(error) => vec![error],
    }
}

fn declaration_migration_summary(section: &Value) -> Value {
    let mut summary = section.clone();
    if let Some(object) = summary.as_object_mut() {
        object.remove("declarations");
    }
    summary
}

fn expected_case_basis_counts() -> BTreeMap<String, usize> {
    BTreeMap::from([
        ("exact".to_owned(), 449usize),
        ("representative_many_to_one".to_owned(), 120),
        (
            "clock_equality_plus_owner_flow_bracket".to_owned(),
            62,
        ),
        ("behavioral_equivalent".to_owned(), 34),
        ("behavior_equivalence".to_owned(), 9),
        ("split".to_owned(), 8),
        ("merged_spine".to_owned(), 7),
    ])
}

fn expected_branch_basis_counts() -> BTreeMap<String, usize> {
    BTreeMap::from([
        ("behavior_equivalence".to_owned(), 325usize),
        ("merged_spine".to_owned(), 40),
        ("exact_behavior".to_owned(), 1),
    ])
}

fn build_schema_v2_declaration_migration(
    base_entries: &[Value],
) -> SchemaV2DeclarationMigration {
    let declarations = bindings::schema_v2_declarations();
    let ledger_errors = validate_declarations_against_ledger(&declarations, base_entries);
    assert!(
        ledger_errors.is_empty(),
        "schema-v2 declaration ledger validation failed closed: {ledger_errors:?}"
    );
    let branch_extraction = algebra_contract_artifact_for(&json!({}), "branch_arm_obligations");
    assert_eq!(
        branch_extraction.status, "validated_exact",
        "schema-v2 declaration migration requires exact branch extraction: {:?}",
        branch_extraction.errors
    );
    let ledger_index = base_entries
        .iter()
        .filter_map(|entry| {
            Some((
                entry.get("id").and_then(Value::as_str)?.to_owned(),
                entry,
            ))
        })
        .collect::<BTreeMap<_, _>>();

    let mut rows = Vec::with_capacity(declarations.len());
    let mut links = BTreeMap::new();
    let mut case_basis_counts = BTreeMap::<String, usize>::new();
    let mut branch_basis_counts = BTreeMap::<String, usize>::new();
    let mut branch_type_counts = BTreeMap::<String, usize>::new();
    let mut missing_slot_counts = BTreeMap::<String, usize>::new();
    let mut both_directions_count = 0usize;
    let mut successor_predicate_count = 0usize;
    let mut exact_original_arm_count = 0usize;
    let mut case_nontranslatable_count = 0usize;
    let mut branch_nontranslatable_count = 0usize;
    let mut original_arm_errors = Vec::new();

    for declaration in &declarations {
        let mut row = declaration.compile_time_json();
        let base = ledger_index
            .get(&declaration.obligation_id)
            .copied()
            .expect("declaration ledger entry validated");
        if let Some(object) = row.as_object_mut() {
            object.insert(
                "original_contract_ref".to_owned(),
                declaration_original_contract_ref(base),
            );
        }
        match declaration.kind {
            bindings::DeclarationKind::Case => {
                *case_basis_counts
                    .entry(declaration.legacy_basis.clone())
                    .or_insert(0) += 1;
                if declaration
                    .basis_translation_markers
                    .contains(&bindings::SCHEMA_V2_BASIS_NOT_TRANSLATABLE)
                {
                    case_nontranslatable_count += 1;
                }
            }
            bindings::DeclarationKind::Branch => {
                *branch_basis_counts
                    .entry(declaration.legacy_basis.clone())
                    .or_insert(0) += 1;
                if declaration
                    .basis_translation_markers
                    .contains(&bindings::SCHEMA_V2_BASIS_NOT_TRANSLATABLE)
                {
                    branch_nontranslatable_count += 1;
                }
                let extracted = branch_extraction
                    .entries
                    .get(&declaration.obligation_id)
                    .unwrap_or_else(|| {
                        panic!(
                            "schema-v2 declaration branch extraction missing for {}",
                            declaration.obligation_id
                        )
                    });
                let original_arm = declaration_original_arm_from_extraction(extracted)
                    .unwrap_or_else(|error| {
                        panic!(
                            "schema-v2 declaration original arm extraction invalid for {}: {error}",
                            declaration.obligation_id
                        )
                    });
                original_arm_errors.extend(
                    validate_original_arm_against_extraction(&original_arm, extracted)
                        .into_iter()
                        .map(|error| format!("{}:{error}", declaration.obligation_id)),
                );
                exact_original_arm_count += 1;
                let branch_type = original_arm
                    .get("branch_type")
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .to_owned();
                *branch_type_counts.entry(branch_type).or_insert(0) += 1;
                let both_directions = original_arm
                    .get("arm_direction")
                    .and_then(Value::as_str)
                    == Some("both_directions");
                if both_directions {
                    both_directions_count += 1;
                } else if original_arm.get("arm_direction").and_then(Value::as_str)
                    == Some("successor_predicate")
                {
                    successor_predicate_count += 1;
                }
                if let Some(object) = row.as_object_mut() {
                    object.insert("original_arm".to_owned(), original_arm);
                    if both_directions {
                        if let Some(slots) = object
                            .get_mut("disposition")
                            .and_then(|disposition| disposition.get_mut("missing_evidence_slots"))
                            .and_then(Value::as_array_mut)
                        {
                            let slot = "original_arm_direction_adjudication";
                            if !slots.iter().any(|value| value.as_str() == Some(slot)) {
                                slots.push(json!(slot));
                            }
                        }
                    }
                }
            }
        }
        if let Some(slots) = row
            .get("disposition")
            .and_then(|disposition| disposition.get("missing_evidence_slots"))
            .and_then(Value::as_array)
        {
            for slot in slots.iter().filter_map(Value::as_str) {
                *missing_slot_counts.entry(slot.to_owned()).or_insert(0) += 1;
            }
        }
        links.insert(
            declaration.obligation_id.clone(),
            (
                declaration.binding_id.clone(),
                declaration.disposition_id.clone(),
            ),
        );
        rows.push(row);
    }

    assert!(
        original_arm_errors.is_empty(),
        "schema-v2 declaration original-arm validation failed closed: {original_arm_errors:?}"
    );
    let declaration_errors = bindings::validate_declaration_json_rows(&rows);
    assert!(
        declaration_errors.is_empty(),
        "schema-v2 declaration json validation failed closed: {declaration_errors:?}"
    );
    assert_eq!(
        case_basis_counts,
        expected_case_basis_counts(),
        "legacy case basis migration counts diverged from the frozen packet inventory"
    );
    assert_eq!(
        branch_basis_counts,
        expected_branch_basis_counts(),
        "legacy branch basis migration counts diverged from the frozen packet inventory"
    );
    assert_eq!(
        both_directions_count, 166,
        "legacy packet conservative If rows must remain explicit"
    );
    assert_eq!(
        successor_predicate_count, 200,
        "legacy packet terminal/handler successor rows count diverged"
    );
    assert_eq!(
        exact_original_arm_count,
        bindings::LEGACY_BRANCH_PACKET_ROW_COUNT,
        "every legacy packet branch must join the exact extraction artifact"
    );

    let pending_count = rows
        .iter()
        .filter(|row| {
            row.get("disposition")
                .and_then(|disposition| disposition.get("status"))
                .and_then(Value::as_str)
                == Some(bindings::SCHEMA_V2_DECLARATION_PENDING)
        })
        .count();
    let active_count = rows
        .iter()
        .filter(|row| {
            row.get("disposition")
                .and_then(|disposition| disposition.get("active_closure"))
                .and_then(Value::as_bool)
                == Some(true)
        })
        .count();
    assert_eq!(pending_count, rows.len(), "every migrated declaration pending");
    assert_eq!(active_count, 0, "migrated declarations never active");
    let nontranslatable_total = case_nontranslatable_count + branch_nontranslatable_count;
    assert_eq!(
        (case_nontranslatable_count, branch_nontranslatable_count, nontranslatable_total),
        (135, 40, 175),
        "basis_not_directly_translatable marker counts diverged"
    );

    let section = json!({
        "format": "v25-c2-schema-v2-declaration-migration",
        "v": 1,
        "authority": "candidate-relative declarations only; this section is not closure evidence",
        "active_closure": false,
        "post_freeze_runtime_hydration_required": true,
        "counts": {
            "declarations": rows.len(),
            "cases": case_basis_counts.values().sum::<usize>(),
            "branches": branch_basis_counts.values().sum::<usize>(),
            "pending_missing_required_evidence": pending_count,
            "candidate_relative_complete": 0,
            "historical_only": 0,
            "active_closure_declarations": active_count,
        },
        "legacy_basis_counts": {
            "case": case_basis_counts,
            "branch": branch_basis_counts,
        },
        "basis_not_directly_translatable": {
            "case": case_nontranslatable_count,
            "branch": branch_nontranslatable_count,
            "total": nontranslatable_total,
        },
        "missing_evidence_slot_counts": missing_slot_counts,
        "branch_original_arm_counts": {
            "extracted_exact_source": exact_original_arm_count,
            "conservative_both_directions_unresolved": both_directions_count,
            "successor_predicate": successor_predicate_count,
            "branch_type_counts": branch_type_counts,
        },
        "acceptance_effect": {
            "active_closed_cases": 0,
            "active_closed_branches": 0,
            "counts_or_acceptance_improved_by_declarations": false,
        },
        "validation": {
            "status": "pass",
            "declaration_json_errors": declaration_errors,
            "ledger_errors": ledger_errors,
        },
        "declarations": rows,
    });
    SchemaV2DeclarationMigration {
        section,
        links,
        declarations,
    }
}

fn annotate_diagnostic_owner_report(report: &mut Value) {
    if let Some(object) = report.as_object_mut() {
        object.insert(
            "legacy_closed_count_interpretation".to_owned(),
            json!("diagnostic_only_not_schema_v2_closure"),
        );
        object.insert(
            "diagnostic_projection_note".to_owned(),
            json!("plain_closed case/branch counts are a read-only same-run projection of legacy packets retained only for immutable owner-validator compatibility; they are not active schema-v2 closure"),
        );
    }
}

fn validate_exact_required_case_binding(binding: &bindings::CaseBinding) {
    if !binding.case_id.ends_with(".required") {
        return;
    }
    let Some((_selection, mode, language)) = exact_required_matrix_parts(&binding.case_id) else {
        panic!(
            "unauthorized .required case binding outside the OQ-2A exact TOOLLEASE matrix allowlist: {}",
            binding.case_id
        );
    };
    assert_eq!(
        binding.basis, "clock_equality_plus_owner_flow_bracket",
        "exact required matrix binding for {} uses forbidden basis {}",
        binding.case_id, binding.basis
    );
    assert_eq!(
        binding.test_id, W13_CLOCK_MATRIX_TEST_ID,
        "exact required matrix binding for {} must use the W13 per-key clock matrix test as its primary test",
        binding.case_id
    );

    let artifact_class = exact_required_artifact_class(language);
    let expected = expected_exact_required_test_ids(mode, artifact_class);
    let mut actual = BTreeSet::new();
    let mut duplicates = Vec::new();
    for required_test_id in &binding.required_test_ids {
        if required_test_id.is_empty() {
            panic!(
                "exact required matrix binding for {} has an empty required test id",
                binding.case_id
            );
        }
        if !actual.insert(required_test_id.clone()) {
            duplicates.push(required_test_id.clone());
        }
    }
    assert!(
        duplicates.is_empty(),
        "exact required matrix binding for {} duplicates required test ids: {:?}",
        binding.case_id,
        duplicates
    );
    let missing = expected.difference(&actual).cloned().collect::<Vec<_>>();
    let unexpected = actual.difference(&expected).cloned().collect::<Vec<_>>();
    assert!(
        missing.is_empty() && unexpected.is_empty(),
        "exact required matrix binding for {} must require exactly the OQ-2A clock-plus-bracket evidence set; missing={:?}; unexpected={:?}",
        binding.case_id,
        missing,
        unexpected
    );
}

pub fn generate_closure(seed_dir: &Path, outcomes: &[CaseOutcome]) -> ClosureArtifacts {
    let ledger = ledger_path();
    let baseline_sha_before = support::sha256_file(&ledger);
    assert_eq!(
        baseline_sha_before,
        bindings::BASELINE_LEDGER_SHA256,
        "C2 obligation ledger baseline hash mismatch before closure"
    );
    let raw = fs::read(&ledger).expect("obligation ledger read");
    let baseline: Value = serde_json::from_slice(&raw).expect("obligation ledger json");
    let baseline_sha_after = support::sha256_file(&ledger);
    assert_eq!(
        baseline_sha_after,
        bindings::BASELINE_LEDGER_SHA256,
        "C2 obligation ledger baseline hash mismatch after closure read"
    );
    let base_entries = baseline["entries"]
        .as_array()
        .expect("obligation ledger entries");

    let mut passed = BTreeMap::<&str, bool>::new();
    for outcome in outcomes {
        assert!(
            passed
                .insert(outcome.test_id.as_str(), outcome.status == "pass")
                .is_none(),
            "duplicate same-run outcome for test {}",
            outcome.test_id
        );
    }
    let mut binding_by_case = BTreeMap::<String, bindings::CaseBinding>::new();
    for binding in bindings::case_bindings() {
        assert_ne!(
            binding.basis, "owner_judgment",
            "owner judgment is not evidence"
        );
        assert_ne!(
            binding.basis, "compile_only",
            "compile-only case evidence is not approved: {}",
            binding.case_id
        );
        assert_ne!(
            binding.basis, "type_enforced",
            "type-enforced case evidence is not approved: {}",
            binding.case_id
        );
        validate_exact_required_case_binding(&binding);
        assert!(
            base_entries.iter().any(|entry| {
                entry["id"].as_str() == Some(binding.case_id.as_str())
                    && entry["kind"].as_str() == Some("case")
            }),
            "binding names unknown case {}",
            binding.case_id
        );
        assert!(
            binding_by_case
                .insert(binding.case_id.clone(), binding.clone())
                .is_none(),
            "duplicate binding for {}",
            binding.case_id
        );
    }

    let branch_ids = base_entries
        .iter()
        .filter(|entry| entry["kind"].as_str() == Some("branch"))
        .filter_map(|entry| entry["id"].as_str())
        .collect::<BTreeSet<_>>();
    let mut binding_by_branch = BTreeMap::<String, bindings::BranchBinding>::new();
    for binding in bindings::branch_bindings() {
        assert_ne!(
            binding.basis.as_str(),
            "owner_judgment",
            "owner judgment is not evidence for branch {}",
            binding.branch_id
        );
        assert_ne!(
            binding.basis.as_str(),
            "type_enforced",
            "type_enforced branch evidence is not approved under OQ-3 A for branch {}",
            binding.branch_id
        );
        assert!(
            matches!(
                binding.basis.as_str(),
                "exact_behavior" | "behavior_equivalence" | "merged_spine"
            ),
            "branch binding for {} uses forbidden non-evidence basis {}",
            binding.branch_id,
            binding.basis.as_str()
        );
        assert!(
            !binding.branch_id.is_empty(),
            "branch binding has an empty branch id"
        );
        assert!(
            branch_ids.contains(binding.branch_id.as_str()),
            "branch binding names unknown branch {}",
            binding.branch_id
        );
        assert!(
            binding_by_branch
                .insert(binding.branch_id.clone(), binding.clone())
                .is_none(),
            "duplicate branch binding for {}",
            binding.branch_id
        );
        assert!(
            !binding.test_id.is_empty(),
            "branch binding for {} has an empty test id",
            binding.branch_id
        );
        assert!(
            passed.contains_key(binding.test_id.as_str()),
            "branch binding for {} names test_id {} without a same-run outcome",
            binding.branch_id,
            binding.test_id
        );
        let mut required_seen = BTreeSet::new();
        for required_test_id in &binding.required_test_ids {
            assert!(
                !required_test_id.is_empty(),
                "branch binding for {} has an empty required test id",
                binding.branch_id
            );
            assert!(
                required_seen.insert(required_test_id.as_str()),
                "branch binding for {} duplicates required test {}",
                binding.branch_id,
                required_test_id
            );
            assert!(
                passed.contains_key(required_test_id.as_str()),
                "branch binding for {} requires test {} without a same-run outcome",
                binding.branch_id,
                required_test_id
            );
        }
    }

    let declaration_migration = build_schema_v2_declaration_migration(base_entries);

    let mut closed_cases = BTreeSet::<String>::new();
    for (case_id, binding) in &binding_by_case {
        let close = binding
            .required_test_ids
            .iter()
            .all(|test_id| passed.get(test_id.as_str()).copied() == Some(true));
        if close {
            closed_cases.insert(case_id.clone());
        }
    }

    let mut closed_branches = BTreeSet::<String>::new();
    for (branch_id, binding) in &binding_by_branch {
        let close = passed.get(binding.test_id.as_str()).copied() == Some(true)
            && binding
                .required_test_ids
                .iter()
                .all(|test_id| passed.get(test_id.as_str()).copied() == Some(true));
        if close {
            closed_branches.insert(branch_id.clone());
        }
    }

    // The immutable owner-ruling/residual validators historically require a
    // read-only projection of what the legacy packets would have closed in
    // this same run.  Preserve that projection only for those validators.  It
    // is deliberately not the active schema-v2 closure: runtime-hydrated
    // candidate-bound bindings do not exist in-tree, so the authoritative
    // closed sets below remain empty.
    let diagnostic_closed_cases = closed_cases.clone();
    let diagnostic_closed_branches = closed_branches.clone();
    closed_cases.clear();
    closed_branches.clear();
    let legacy_diagnostic_projection = json!({
        "status": "diagnostic_only_not_schema_v2_closure",
        "authoritative_closure": false,
        "read_only_owner_validator_compatibility_projection": true,
        "legacy_closed_case_count": diagnostic_closed_cases.len(),
        "legacy_closed_branch_count": diagnostic_closed_branches.len(),
        "schema_v2_active_closed_case_count": closed_cases.len(),
        "schema_v2_active_closed_branch_count": closed_branches.len(),
        "reason": "legacy packet rows are declaration-stage pending until exact post-freeze dual-seed runtime hydration; this projection is never emitted as active closure",
    });

    let passed_by_string = passed
        .iter()
        .map(|(test_id, status)| ((*test_id).to_owned(), *status))
        .collect::<BTreeMap<String, bool>>();
    let test_evidence_digests = collector_snapshot()
        .map(|collector| {
            collector
                .test_evidence
                .into_iter()
                .map(|(test, value)| (test, value_digest(&value)))
                .collect::<BTreeMap<String, String>>()
        })
        .unwrap_or_default();
    let owner_context = owner_rulings::ValidationContext {
        passed: &passed_by_string,
        regular_case_bindings: &binding_by_case,
        regular_branch_bindings: &binding_by_branch,
        regular_closed_cases: &diagnostic_closed_cases,
        regular_closed_branches: &diagnostic_closed_branches,
        artifact_root: seed_dir,
        base_entries,
        test_evidence_digests: &test_evidence_digests,
    };
    let repin_context = repin::RepinValidationContext {
        artifact_root: seed_dir,
    };
    let _repin_validation = match repin::validate_repin_ledger(&repin_context) {
        Ok(validation) => validation,
        Err(errors) => panic!(
            "repin-ledger validation failed closed: {}",
            errors.join("; ")
        ),
    };

    let owner_validation = match owner_rulings::validate_owner_ruling_foundation(&owner_context) {
        Ok(validation) => validation,
        Err(errors) => panic!(
            "owner-ruling validation failed closed: {}",
            errors.join("; ")
        ),
    };

    let residual_context = owner_residual_rulings::ValidationContext {
        passed: &passed_by_string,
        regular_closed_cases: &diagnostic_closed_cases,
        regular_closed_branches: &diagnostic_closed_branches,
        first_owner_cases: &owner_validation.owner_case_test_ids,
        first_owner_branches: &owner_validation.owner_branch_test_ids,
        artifact_root: seed_dir,
        base_entries,
        test_evidence_digests: &test_evidence_digests,
    };
    let residual_validation =
        match owner_residual_rulings::validate_owner_residual_foundation(&residual_context) {
            Ok(validation) => validation,
            Err(errors) => panic!(
                "owner-residual validation failed closed: {}",
                errors.join("; ")
            ),
        };
    let mut owner_report = owner_validation.report.clone();
    annotate_diagnostic_owner_report(&mut owner_report);
    let mut residual_report = residual_validation.report.clone();
    annotate_diagnostic_owner_report(&mut residual_report);

    let mut case_family = BTreeMap::<String, String>::new();
    let mut case_done_when = BTreeMap::<String, String>::new();
    let mut branch_family = BTreeMap::<String, Vec<String>>::new();
    let mut branch_done_when = BTreeMap::<String, Vec<String>>::new();
    let mut case_ids_by_source = BTreeMap::<SourceKey, BTreeSet<String>>::new();

    for entry in base_entries {
        let id = entry["id"].as_str().expect("ledger id").to_owned();
        let kind = entry["kind"].as_str().expect("ledger kind").to_owned();
        let source_ref = &entry["source_ref"];
        match kind.as_str() {
            "case" => {
                case_family.insert(
                    id.clone(),
                    source_ref["family"]
                        .as_str()
                        .expect("case family")
                        .to_owned(),
                );
                case_done_when.insert(
                    id.clone(),
                    source_ref["done_when"]
                        .as_str()
                        .expect("case done_when")
                        .to_owned(),
                );
            }
            "branch" => {
                branch_family.insert(id.clone(), string_array(&source_ref["family_ids"]));
                branch_done_when.insert(id.clone(), string_array(&source_ref["done_when_ids"]));
            }
            "function_ref" => {
                let occurrence = &source_ref["occurrence"];
                if occurrence["parent_kind"].as_str() == Some("case") {
                    if let Some(key) = source_key(&source_ref["original_source"]) {
                        case_ids_by_source.entry(key).or_default().insert(
                            occurrence["parent_id"]
                                .as_str()
                                .expect("function_ref parent")
                                .to_owned(),
                        );
                    }
                }
            }
            _ => {}
        }
    }

    let mut output_entries = Vec::with_capacity(base_entries.len());
    let mut closed_counts = BTreeMap::<&'static str, usize>::new();
    for kind in ["done_when", "family", "case", "branch", "function_ref"] {
        closed_counts.insert(kind, 0);
    }
    let mut unbound_count = 0usize;
    let mut historical_dispositions = Vec::<Value>::new();
    if let Some(rows) = owner_report
        .get("rows")
        .and_then(Value::as_array)
    {
        for (index, row) in rows.iter().enumerate() {
            let obligation_id = row
                .get("row")
                .and_then(|value| value.get("id"))
                .and_then(Value::as_str)
                .unwrap_or("")
                .to_owned();
            let row_kind = row
                .get("row")
                .and_then(|value| value.get("kind"))
                .and_then(Value::as_str)
                .unwrap_or("")
                .to_owned();
            historical_dispositions.push(json!({
                "disposition_id": format!("owner-ruling-{index}"),
                "disposition_kind": "owner_ruling",
                "obligation_id": obligation_id,
                "kind": row_kind,
                "original_outcome": row.get("outcome").cloned().unwrap_or(Value::Null),
                "artifact_refs": row.get("artifact_ids").cloned().unwrap_or_else(|| json!([])),
                "source_report": "owner_rulings",
                "superseded_by_active_binding": false,
            }));
        }
    }
    if let Some(rows) = residual_report
        .get("row_outcomes")
        .and_then(Value::as_object)
    {
        for (index, (row_id, outcome)) in rows.iter().enumerate() {
            let row_kind = base_entries
                .iter()
                .find(|entry| entry.get("id").and_then(Value::as_str) == Some(row_id.as_str()))
                .and_then(|entry| entry.get("kind"))
                .and_then(Value::as_str)
                .unwrap_or("")
                .to_owned();
            historical_dispositions.push(json!({
                "disposition_id": format!("owner-residual-{index}"),
                "disposition_kind": "owner_residual",
                "obligation_id": row_id,
                "kind": row_kind,
                "original_outcome": outcome,
                "artifact_refs": [],
                "source_report": "owner_residual_rulings",
                "superseded_by_active_binding": false,
            }));
        }
    }
    let mut historical_by_row = BTreeMap::<String, Vec<String>>::new();
    for row in &historical_dispositions {
        if let (Some(obligation), Some(disposition)) = (
            row.get("obligation_id").and_then(Value::as_str),
            row.get("disposition_id").and_then(Value::as_str),
        ) {
            historical_by_row
                .entry(obligation.to_owned())
                .or_default()
                .push(disposition.to_owned());
        }
    }

    for base in base_entries {
        let mut entry = base.clone();
        let id = entry["id"].as_str().expect("ledger id").to_owned();
        let kind = entry["kind"].as_str().expect("ledger kind").to_owned();
        let mut close = false;
        let mut test_id = None::<String>;
        let mut references = Vec::<String>::new();

        match kind.as_str() {
            "case" => {
                if closed_cases.contains(&id) {
                    close = true;
                    test_id = binding_by_case
                        .get(&id)
                        .map(|binding| binding.test_id.clone())
                        .or_else(|| owner_validation.owner_case_test_ids.get(&id).cloned())
                        .or_else(|| residual_validation.owner_case_test_ids.get(&id).cloned());
                }
            }
            "branch" => {
                if closed_branches.contains(&id) {
                    close = true;
                    test_id = owner_validation
                        .owner_branch_test_ids
                        .get(&id)
                        .cloned()
                        .or_else(|| residual_validation.owner_branch_test_ids.get(&id).cloned())
                        .or_else(|| {
                            binding_by_branch
                                .get(&id)
                                .map(|binding| binding.test_id.clone())
                        });
                }
            }
            "family" => {
                let mut children = Vec::<(String, &'static str)>::new();
                for candidate in base_entries {
                    match candidate["kind"].as_str() {
                        Some("case")
                            if candidate["source_ref"]["family"].as_str() == Some(id.as_str()) =>
                        {
                            children.push((
                                candidate["id"].as_str().expect("case id").to_owned(),
                                "case",
                            ));
                        }
                        Some("branch")
                            if value_contains_string(
                                &candidate["source_ref"]["family_ids"],
                                id.as_str(),
                            ) =>
                        {
                            children.push((
                                candidate["id"].as_str().expect("branch id").to_owned(),
                                "branch",
                            ));
                        }
                        _ => {}
                    }
                }
                children.sort();
                close = !children.is_empty()
                    && children.iter().all(|(child, child_kind)| {
                        rollup_child_closed(child_kind, child, &closed_cases, &closed_branches)
                    });
                if close {
                    references = children
                        .into_iter()
                        .map(|(child, _child_kind)| child)
                        .collect();
                }
            }
            "done_when" => {
                let mut children = Vec::<(String, &'static str)>::new();
                for candidate in base_entries {
                    match candidate["kind"].as_str() {
                        Some("case")
                            if candidate["source_ref"]["done_when"].as_str()
                                == Some(id.as_str()) =>
                        {
                            children.push((
                                candidate["id"].as_str().expect("case id").to_owned(),
                                "case",
                            ));
                        }
                        Some("branch")
                            if value_contains_string(
                                &candidate["source_ref"]["done_when_ids"],
                                id.as_str(),
                            ) =>
                        {
                            children.push((
                                candidate["id"].as_str().expect("branch id").to_owned(),
                                "branch",
                            ));
                        }
                        _ => {}
                    }
                }
                children.sort();
                close = !children.is_empty()
                    && children.iter().all(|(child, child_kind)| {
                        rollup_child_closed(child_kind, child, &closed_cases, &closed_branches)
                    });
                if close {
                    references = children
                        .into_iter()
                        .map(|(child, _child_kind)| child)
                        .collect();
                }
            }
            "function_ref" => {
                let occurrence = &entry["source_ref"]["occurrence"];
                let parent_kind = occurrence["parent_kind"].as_str().unwrap_or("");
                let parent_id = occurrence["parent_id"].as_str().unwrap_or("");
                if parent_kind == "case" && closed_cases.contains(parent_id) {
                    close = true;
                    references = vec![parent_id.to_owned()];
                } else if parent_kind == "branch" && closed_branches.contains(parent_id) {
                    close = true;
                    references = vec![parent_id.to_owned()];
                } else if matches!(parent_kind, "family" | "done_when") {
                    if let Some(key) = source_key(&entry["source_ref"]["original_source"]) {
                        let mut mapped = Vec::new();
                        if let Some(candidates) = case_ids_by_source.get(&key) {
                            for candidate in candidates {
                                if !closed_cases.contains(candidate) {
                                    continue;
                                }
                                let member = if parent_kind == "family" {
                                    case_family.get(candidate) == Some(&parent_id.to_owned())
                                } else {
                                    case_done_when.get(candidate) == Some(&parent_id.to_owned())
                                };
                                if member {
                                    mapped.push(candidate.clone());
                                }
                            }
                        }
                        mapped.sort();
                        mapped.dedup();
                        close = !mapped.is_empty();
                        if close {
                            references = mapped;
                        }
                    }
                }
            }
            _ => unreachable!("unknown ledger kind"),
        }

        if close {
            insert(&mut entry, "status", json!("CLOSED"));
            insert(&mut entry, "covered", json!(true));
            if matches!(kind.as_str(), "case" | "branch") {
                insert(
                    &mut entry,
                    "test_id",
                    Value::String(test_id.expect("closed case/branch test id")),
                );
            } else if matches!(kind.as_str(), "family" | "done_when") {
                insert(
                    &mut entry,
                    "closure_evidence",
                    Value::Array(references.into_iter().map(Value::String).collect()),
                );
            } else {
                insert(
                    &mut entry,
                    "mapped_obligation_ids",
                    Value::Array(references.into_iter().map(Value::String).collect()),
                );
            }
            *closed_counts.get_mut(kind.as_str()).expect("count kind") += 1;
        } else {
            unbound_count += 1;
        }
        let history_ids = historical_by_row.get(&id).cloned().unwrap_or_default();
        if !entry
            .as_object()
            .is_some_and(|object| object.contains_key("covered"))
        {
            insert(&mut entry, "covered", json!(false));
        }
        insert(
            &mut entry,
            "closure_kind",
            json!(if close {
                if matches!(kind.as_str(), "case" | "branch") {
                    "behavioral"
                } else {
                    "rollup"
                }
            } else {
                "unbound"
            }),
        );
        insert(&mut entry, "binding_id", Value::Null);
        let declaration_links = if matches!(kind.as_str(), "case" | "branch") {
            declaration_migration.links.get(&id).cloned()
        } else {
            None
        };
        insert(
            &mut entry,
            "schema_v2_declaration_id",
            declaration_links
                .as_ref()
                .map(|(binding_id, _)| json!(binding_id))
                .unwrap_or(Value::Null),
        );
        insert(
            &mut entry,
            "schema_v2_declaration_disposition_id",
            declaration_links
                .as_ref()
                .map(|(_, disposition_id)| json!(disposition_id))
                .unwrap_or(Value::Null),
        );
        if !entry
            .as_object()
            .is_some_and(|object| object.contains_key("closure_evidence"))
        {
            insert(&mut entry, "closure_evidence", Value::Null);
        }
        if !entry
            .as_object()
            .is_some_and(|object| object.contains_key("mapped_obligation_ids"))
        {
            insert(&mut entry, "mapped_obligation_ids", Value::Null);
        }
        insert(
            &mut entry,
            "historical_disposition_ids",
            Value::Array(history_ids.into_iter().map(Value::String).collect()),
        );
        insert(&mut entry, "proof_refs", json!([]));
        output_entries.push(entry);
    }

    let counts = count_strings(&closed_counts);
    let closure_complete = closed_counts.get("done_when").copied().unwrap_or(0) == 12
        && closed_counts.get("family").copied().unwrap_or(0) == 23
        && closed_counts.get("case").copied().unwrap_or(0) == 798
        && closed_counts.get("branch").copied().unwrap_or(0) == 516
        && closed_counts.get("function_ref").copied().unwrap_or(0) == 4488
        && unbound_count == 0
        && owner_validation.owner_ruling_closed_count == 0
        && residual_validation.owner_ruling_closed_count == 0;
    let exact_required_closed_count = closed_cases
        .iter()
        .filter(|case_id| {
            exact_required_matrix_parts(case_id).is_some()
                && !owner_validation.owner_case_test_ids.contains_key(*case_id)
                && !residual_validation
                    .owner_case_test_ids
                    .contains_key(*case_id)
        })
        .count();

    let open_count = output_entries
        .iter()
        .filter(|entry| entry.get("status").and_then(Value::as_str) != Some("CLOSED"))
        .count();
    let document = json!({
        "format": "v25-m1-c2-obligation-ledger-closure",
        "v": 2,
        "baseline_state": "input_initial_UNBOUND",
        "closure_state": "final_evolution_evidence",
        "baseline_ledger_sha256": bindings::BASELINE_LEDGER_SHA256,
        "candidate_hash": Value::Null,
        "closure_algorithm_version": "schema-v2-foundation-1",
        "entries": output_entries,
        "counts": counts,
        "status_counts": {
            "CLOSED": output_entries.iter().filter(|entry| entry.get("status").and_then(Value::as_str) == Some("CLOSED")).count(),
            "UNBOUND": open_count,
        },
        "non_ordinary_counts": {
            "active_owner_ruling": 0,
            "active_relocated": 0,
            "active_derived_equivalence": 0,
            "historical_dispositions": historical_dispositions.len(),
        },
        "historical_dispositions": historical_dispositions,
        "owner_isolation": {
            "state": "not_proven",
            "inventory_sha256": Value::Null,
            "candidate_hash": Value::Null,
            "reason": "WI-E owner-isolation inventory not implemented"
        },
        "external_io": {
            "state": "not_proven",
            "inventory_sha256": Value::Null,
            "candidate_hash": Value::Null,
            "reason": "WI-E external-I/O inventory not implemented"
        },
        "l3": {
            "receipt_valid": false,
            "handoffs": {
                "PGNUM/i_live_reader_readback": "open",
                "LANG-LIFECYCLE/rust_pg": "open"
            },
            "reason": "replacement L3 receipt not implemented or authorized"
        },
        "seeds": {
            "byte_equal": Value::Null,
            "reason": "single-seed document; authoritative equality is computed across seed0/seed25 outputs"
        },
        "result": {
            "state": "incomplete_open",
            "acceptance": false,
            "error_code": Value::Null,
            "open_count": open_count,
            "invalid_binding_ids": [],
            "rebind_required": historical_dispositions.iter().filter_map(|row| row.get("obligation_id").and_then(Value::as_str)).collect::<Vec<_>>(),
        },
        "schema_v2_declaration_migration": declaration_migration.section.clone(),
        "legacy_diagnostic_projection": legacy_diagnostic_projection.clone(),
        "owner_rulings": owner_report.clone(),
        "owner_residual_rulings": residual_report.clone(),
    });
    let bytes = support::json_bytes(&document);
    let file_name = "c2-ledger-closure.json";
    let path = seed_dir.join(file_name);
    support::write_private_new(&path, &bytes).expect("write c2 ledger closure");
    let closure_file_sha256 = support::sha256_file(&path);
    let summary = json!({
        "baseline_sha256": bindings::BASELINE_LEDGER_SHA256,
        "baseline_state": "input_initial_UNBOUND",
        "closure_file": file_name,
        "closure_file_sha256": closure_file_sha256,
        "counts": counts,
        "closure_complete": closure_complete,
        "schema_v2_declaration_migration": declaration_migration_summary(&declaration_migration.section),
        "legacy_diagnostic_projection": legacy_diagnostic_projection.clone(),
        "owner_rulings": owner_report,
        "owner_residual_rulings": residual_report,
        "schema_v": 2,
        "result": {"state": "incomplete_open", "acceptance": false},
    });
    let owner_rulings = summary["owner_rulings"].clone();
    let owner_residual_rulings = summary["owner_residual_rulings"].clone();
    ClosureArtifacts {
        summary,
        counts,
        closure_complete,
        exact_required_closed_count,
        owner_rulings,
        owner_ruling_closed_count: owner_validation.owner_ruling_closed_count,
        owner_residual_rulings,
        owner_residual_closed_count: residual_validation.owner_ruling_closed_count,
        owner_residual_relocated_c3_count: residual_validation.relocated_c3_count,
        legacy_diagnostic_projection,
    }
}

fn collect_test_array(test_evidence: &BTreeMap<String, Value>, key: &str) -> Vec<Value> {
    let mut rows = Vec::new();
    for value in test_evidence.values() {
        if let Some(array) = value.get(key).and_then(Value::as_array) {
            rows.extend(array.iter().cloned());
        }
    }
    rows
}

fn status_map(rows: &[Value], id_key: &str) -> BTreeMap<String, BTreeSet<String>> {
    let mut result = BTreeMap::<String, BTreeSet<String>>::new();
    for row in rows {
        let Some(id) = row.get(id_key).and_then(Value::as_str) else {
            continue;
        };
        let status = row
            .get("status")
            .and_then(Value::as_str)
            .unwrap_or("status_absent")
            .to_owned();
        result.entry(id.to_owned()).or_default().insert(status);
    }
    result
}

fn boundary_status_covered(status: &str) -> bool {
    matches!(
        status,
        "behaviorally_proven"
            | "boundary_parse_behaviorally_proven"
            | "malformed_behaviorally_proven"
            | "duplicate_rejection_behaviorally_proven"
    ) || status.starts_with("phase_equivalent_behaviorally_proven")
        || status.starts_with("same_owner_sequence_constructible")
}

fn fault_matrix_section(collector: &Collector) -> Value {
    let fixture = load_json_repo("v25/tests/fixtures/c2_spine/fault_matrix.json");
    let cells = fixture["cells"].as_array().expect("fault cells");
    let all_ids = cells
        .iter()
        .map(|cell| cell["id"].as_str().expect("fault cell id").to_owned())
        .collect::<Vec<_>>();
    let meaningful_ids = cells
        .iter()
        .filter(|cell| cell["applicability"].as_str() == Some("meaningful"))
        .map(|cell| cell["id"].as_str().expect("fault cell id").to_owned())
        .collect::<Vec<_>>();
    let na_ids = cells
        .iter()
        .filter(|cell| cell["applicability"].as_str() == Some("na"))
        .map(|cell| cell["id"].as_str().expect("fault cell id").to_owned())
        .collect::<Vec<_>>();
    let meaningful_set = meaningful_ids.iter().cloned().collect::<BTreeSet<_>>();
    let mut statuses = BTreeMap::<String, String>::new();
    if let Some(coverage) = collector.sections.get("fault_matrix_coverage") {
        for row in coverage["cells"].as_array().into_iter().flatten() {
            if let (Some(id), Some(status)) = (row["id"].as_str(), row["status"].as_str()) {
                statuses.insert(id.to_owned(), status.to_owned());
            }
        }
    }
    let mut executed = Vec::new();
    let mut open = Vec::new();
    let mut cell_statuses = serde_json::Map::new();
    for id in &all_ids {
        let status = statuses.get(id).cloned().unwrap_or_else(|| {
            if na_ids.iter().any(|na| na == id) {
                "na".to_owned()
            } else {
                "not_constructible".to_owned()
            }
        });
        cell_statuses.insert(id.clone(), json!(status.clone()));
        if meaningful_set.contains(id) {
            if status == "pass" {
                executed.push(id.clone());
            } else {
                open.push(id.clone());
            }
        }
    }
    executed.sort();
    open.sort();
    let executed_meaningful_cells = executed.len();
    let mut sorted_na = na_ids.clone();
    sorted_na.sort();
    let result = if open.is_empty() {
        "pass"
    } else {
        "incomplete_open"
    };
    json!({
        "result": result,
        "accounted_cell_ids": all_ids,
        "executed_cell_ids": executed,
        "not_covered_cell_ids": open,
        "na_cell_ids": sorted_na,
        "executed_meaningful_cells": executed_meaningful_cells,
        "cells_accounted": 60,
        "cell_statuses": Value::Object(cell_statuses),
        "coverage_evidence_present": collector.sections.contains_key("fault_matrix_coverage"),
        "open_semantics": "only meaningful cells with same-run pass evidence are executed; not_constructible, failed, and unexecuted cells remain open",
    })
}

fn boundary_cases_section(collector: &Collector) -> Value {
    let fixture = load_json_repo("v25/tests/fixtures/c2_spine/boundary_cases.json");
    let all_ids = fixture["cases"]
        .as_array()
        .expect("boundary cases")
        .iter()
        .map(|row| row["id"].as_str().expect("boundary id").to_owned())
        .collect::<Vec<_>>();
    let open_requirement_ids = fixture["open"]
        .as_array()
        .expect("boundary open")
        .iter()
        .map(|row| row["id"].as_str().expect("boundary open id").to_owned())
        .collect::<Vec<_>>();
    let rows = collect_test_array(&collector.test_evidence, "boundary_cases");
    let statuses = status_map(&rows, "id");
    let mut executed = Vec::new();
    let mut open = Vec::new();
    let mut row_statuses = serde_json::Map::new();
    for id in &all_ids {
        let status_set = statuses.get(id).cloned().unwrap_or_default();
        row_statuses.insert(
            id.clone(),
            Value::Array(status_set.iter().cloned().map(Value::String).collect()),
        );
        if status_set
            .iter()
            .any(|status| boundary_status_covered(status))
        {
            executed.push(id.clone());
        } else {
            open.push(id.clone());
        }
    }
    executed.sort();
    open.sort();
    let executed_count = executed.len();
    let mut open_requirements = open_requirement_ids.clone();
    open_requirements.sort();
    let result = if open.is_empty() && open_requirements.is_empty() {
        "pass"
    } else {
        "incomplete_open"
    };
    json!({
        "result": result,
        "accounted_case_ids": all_ids,
        "executed_case_ids": executed,
        "not_covered_case_ids": open,
        "executed": executed_count,
        "accounted": 54,
        "open_requirements_accounted_ids": open_requirement_ids,
        "covered_open_requirement_ids": [],
        "open_not_covered_ids": open_requirements,
        "row_statuses": Value::Object(row_statuses),
        "coverage_rule": "partial numeric-only, not-applicable, product-falsification, not-constructible, and fixture-open rows are not counted as covered",
    })
}

fn delta_section(collector: &Collector) -> Value {
    let rows = collect_test_array(&collector.test_evidence, "delta_per_case");
    let mut by_delta = BTreeMap::<String, Vec<Value>>::new();
    for row in rows {
        if let Some(id) = row.get("id").and_then(Value::as_str) {
            by_delta.entry(id.to_owned()).or_default().push(row);
        }
    }
    let delta_ids = [
        "D-LEASE",
        "D-RECOVER",
        "D-TOKEN",
        "D-NOIO",
        "D-ERROR",
        "D-TOOLLEASE",
    ];
    let mut per_case = Vec::new();
    let mut any_falsification = false;
    let mut any_missing = false;
    for delta_id in delta_ids {
        let rows = by_delta.get(delta_id).cloned().unwrap_or_default();
        if rows.is_empty() {
            any_missing = true;
        }
        let mut status_counts = BTreeMap::<String, usize>::new();
        let mut falsified_cases = Vec::new();
        let mut open_cases = Vec::new();
        for row in &rows {
            let status = row
                .get("status")
                .and_then(Value::as_str)
                .unwrap_or("status_absent");
            *status_counts.entry(status.to_owned()).or_insert(0) += 1;
            let case = row
                .get("case")
                .cloned()
                .unwrap_or_else(|| json!("case_absent"));
            if status == "product_falsification" {
                any_falsification = true;
                falsified_cases.push(case);
            } else if !status.contains("behaviorally_proven") {
                open_cases.push(case);
            }
        }
        let complete_behavior = !rows.is_empty()
            && falsified_cases.is_empty()
            && open_cases.is_empty()
            && rows.iter().all(|row| {
                row.get("status")
                    .and_then(Value::as_str)
                    .is_some_and(|status| status.contains("behaviorally_proven"))
            });
        per_case.push(json!({
            "delta_id": delta_id,
            "row_count": rows.len(),
            "status_counts": status_counts,
            "complete_behavioral_evidence": complete_behavior,
            "product_falsification_cases": falsified_cases,
            "open_or_not_constructible_cases": open_cases,
        }));
    }
    let complete = !any_missing
        && !any_falsification
        && per_case
            .iter()
            .all(|row| row["complete_behavioral_evidence"].as_bool() == Some(true));
    json!({
        "per_case": per_case,
        "target_behavior_ok": complete,
        "expected_rust_ok": complete,
        "result": if complete { "pass" } else { "incomplete_open" },
        "truthfulness_note": "false means complete same-run target/expected-Rust behavior was not proven; it does not by itself distinguish a product counterexample from open rows",
    })
}

fn phase_equivalence_section(collector: &Collector) -> Value {
    let fixture = load_json_repo("v25/tests/fixtures/c2_spine/phase_equivalence_sequence.json");
    let scenario_ids = fixture["sequence"]["scenarios"]
        .as_array()
        .expect("phase scenarios")
        .iter()
        .map(|row| row["id"].as_str().expect("scenario id").to_owned())
        .collect::<Vec<_>>();
    let rows = collect_test_array(&collector.test_evidence, "phase_equivalence");
    let statuses = status_map(&rows, "scenario_id");
    let mut scenario_statuses = serde_json::Map::new();
    let mut all_proven = true;
    for id in &scenario_ids {
        let set = statuses.get(id).cloned().unwrap_or_default();
        scenario_statuses.insert(
            id.clone(),
            Value::Array(set.iter().cloned().map(Value::String).collect()),
        );
        if !set.iter().any(|status| status == "behaviorally_proven") {
            all_proven = false;
        }
    }
    let open_ids = fixture["open"]
        .as_array()
        .expect("phase open")
        .iter()
        .map(|row| row["id"].as_str().expect("phase open id").to_owned())
        .collect::<Vec<_>>();
    let result = if all_proven && open_ids.is_empty() {
        "pass"
    } else {
        "incomplete_open"
    };
    json!({
        "result": result,
        "scenario_ids": scenario_ids,
        "open_not_covered_ids": open_ids,
        "scenario_statuses": Value::Object(scenario_statuses),
        "open_semantics": "selection-stub equality is owner-level evidence only; C3 fair scheduling and stats equality are not discharged",
    })
}

fn outcome_passed(outcomes: &[CaseOutcome], test_id: &str) -> bool {
    outcomes
        .iter()
        .any(|outcome| outcome.test_id == test_id && outcome.status == "pass")
}

fn passing_subset(outcomes: &[CaseOutcome], test_ids: &[&str]) -> Vec<String> {
    test_ids
        .iter()
        .filter(|test_id| outcome_passed(outcomes, test_id))
        .map(|test_id| (*test_id).to_owned())
        .collect()
}

fn owner_isolation_section(outcomes: &[CaseOutcome]) -> Value {
    let evidence = passing_subset(
        outcomes,
        &[
            "c2_spine::cases_owner_flow::duplicate_finish_same_token_replays_one_original_settle_without_second_finish",
            "c2_spine::cases_owner_flow::duplicate_finish_replacement_token_records_conflict_and_never_settles_old_token",
            "c2_spine::cases_owner_flow::recovery_replays_same_token_and_records_replacement_conflict_exactly_once",
            "c2_spine::cases_red_falsifiers::recovery_request_key_is_scoped_and_owner_nonced_across_owner_instances",
        ],
    );
    json!({
        "result": "incomplete_open",
        "state": "not_proven",
        "evidence_test_ids": evidence,
        "open": [{
            "id": "C2-OWNER-ISOLATION-NOT-COMPREHENSIVE",
            "reason": "owner scope, reentrancy, detached DB, busy/second-effect, and other OWNER family variants remain unbound; passing tests are partial evidence only"
        }]
    })
}

fn external_io_section(outcomes: &[CaseOutcome]) -> Value {
    let evidence = passing_subset(
        outcomes,
        &[
            "c2_spine::cases_owner_flow::no_io_adapter_absent_prepares_finishes_and_settles_without_dispatch_started",
            "c2_spine::cases_owner_flow::f3_stop_before_dispatch_started_requires_empty_debt_and_no_external_io",
            "c2_spine::cases_owner_flow::recovery_unfinished_dispatch_records_exact_effect_debt_without_new_external_io",
            "c2_spine::cases_red_falsifiers::run_pins_error_never_sends_a_silently_toolless_model_request",
            "c2_spine::cases_red_falsifiers::preseeded_dispatch_finished_reconciles_without_second_execution_or_start",
            "c2_spine::cases_red_falsifiers::preseeded_dispatch_started_only_records_debt_without_reexecution",
        ],
    );
    json!({
        "result": "incomplete_open",
        "state": "not_proven",
        "no_unauthorized_external_io": false,
        "boolean_meaning": "false is the absence of a comprehensive negative proof, not an observed unauthorized IO violation",
        "observed_violation_count": 0,
        "zero_or_conserved_io_evidence_test_ids": evidence,
        "open": [{
            "id": "C2-EXTERNAL-IO-NEGATIVE-PROOF-INCOMPLETE",
            "reason": "executed tests assert zero/new-attempt bounds at named boundaries, but there is no comprehensive proof over every OWNER, PHASE, TOOLLEASE, and fault-matrix row"
        }]
    })
}

fn toollease_machine_section(
    collector: &Collector,
    outcomes: &[CaseOutcome],
    closure: &ClosureArtifacts,
) -> Value {
    let binding_evidence = collector
        .test_evidence
        .get("c2_toollease_matrix_180_row_representative_binding_is_explicit")
        .cloned()
        .unwrap_or_else(|| json!({"binding_missing": true}));
    let selection = "c2_spine::cases_toollease::c2_toollease_matrix_selection_equivalence_single_fair_owner_stub";
    let language = "c2_spine::cases_toollease::c2_toollease_matrix_per_language_declaration_digest_artifact_mode";
    let clock = "c2_spine::cases_toollease::not_constructible_exact_equality_multi_admission";
    let closed_count = closure.exact_required_closed_count;
    let status = if closed_count == 60 {
        "closed_under_oq2a_clock_plus_owner_flow_bracket"
    } else if closed_count == 0 {
        "open"
    } else {
        "partially_closed"
    };
    let open_reason = if closed_count == 60 {
        Value::Null
    } else {
        json!(
            "not every structurally authorized exact .required row has passing required evidence in this run"
        )
    };
    json!({
        "binding_evidence": binding_evidence,
        "binding_evidence_interpretation": "diagnostic_only_not_schema_v2_closure",
        "binding_evidence_interpretation_reason": "legacy representative-binding rows are declaration-stage candidate evidence only; they do not count as active schema-v2 closure without exact post-freeze dual-seed runtime hydration",
        "exact_required_closed_count": closed_count,
        "exact_required_closed_count_interpretation": "authoritative_schema_v2_active_closure_count",
        "equivalence_tests": {
            "selection": {"test_id": selection, "passed": outcome_passed(outcomes, selection)},
            "language": {"test_id": language, "passed": outcome_passed(outcomes, language)},
            "clock_exact": {"test_id": clock, "passed": outcome_passed(outcomes, clock)},
        },
        "exact_required_rows": {
            "count": 60,
            "closed_count": closed_count,
            "status": status,
            "basis": "OQ-2A clock-level equality plus strict owner-flow required-1/required+1 bracket",
            "not_claimed": "owner-flow remaining == R; this section is not C2 acceptance evidence",
            "open_reason": open_reason
        },
        "axis_honesty": {
            "selection": "representative collapse uses owner-level selection-stub equivalence, not C3 fair scheduler execution",
            "language": "representative collapse uses script/executable artifact-class equivalence evidence",
            "mode": "not collapsed; each mode has its own representatives",
            "boundary": "required-1 and required+1 owner-flow rows are not collapsed; exact .required rows use per-key clock evidence plus same-key strict bracket witnesses without owner-flow equality claims"
        }
    })
}

fn redact_temp_paths(text: &str) -> String {
    let temp = std::env::temp_dir();
    let mut prefix = temp.to_string_lossy().to_string();
    if !prefix.ends_with('/') {
        prefix.push('/');
    }
    let mut output = String::new();
    let mut rest = text;
    while let Some(position) = rest.find(&prefix) {
        output.push_str(&rest[..position]);
        output.push_str("<temp-path>");
        let after = &rest[position + prefix.len()..];
        let end = after
            .find(|character: char| {
                character.is_whitespace()
                    || matches!(character, '"' | '\'' | ',' | ')' | ']' | '}' | ':')
            })
            .unwrap_or(after.len());
        rest = &after[end..];
    }
    output.push_str(rest);
    output
}

fn sanitize_json(value: &Value) -> Value {
    match value {
        Value::Object(object) => {
            let mut clean = serde_json::Map::new();
            for (key, item) in object {
                if matches!(
                    key.as_str(),
                    "seed"
                        | "wall_seconds"
                        | "duration_s"
                        | "duration"
                        | "elapsed_ms"
                        | "pid"
                        | "artifact_digest"
                ) {
                    continue;
                }
                clean.insert(key.clone(), sanitize_json(item));
            }
            Value::Object(clean)
        }
        Value::Array(rows) => Value::Array(rows.iter().map(sanitize_json).collect()),
        Value::String(text) => Value::String(redact_temp_paths(text)),
        other => other.clone(),
    }
}

pub fn value_digest(value: &Value) -> String {
    support::sha256_hex(&support::canonical_json_bytes(&sanitize_json(value)))
}

fn normalized_trace(
    outcomes: &[CaseOutcome],
    collector: &Collector,
    sections: &BTreeMap<&'static str, Value>,
    closure: &ClosureArtifacts,
) -> Value {
    let mut ordered = outcomes.to_vec();
    ordered.sort_by(|left, right| {
        left.module
            .cmp(&right.module)
            .then(left.test_id.cmp(&right.test_id))
    });
    let case_rows = ordered
        .iter()
        .map(|outcome| {
            json!({
                "module": outcome.module,
                "test_id": outcome.test_id,
                "status": outcome.status,
                "panic": outcome.panic,
            })
        })
        .collect::<Vec<_>>();
    let test_evidence = collector
        .test_evidence
        .iter()
        .map(|(test, value)| {
            json!({
                "test": test,
                "sha256": value_digest(value),
                "result": value.get("result").cloned().unwrap_or(Value::Null),
            })
        })
        .collect::<Vec<_>>();
    let section_digests = sections
        .iter()
        .map(|(name, value)| json!({"section": name, "sha256": value_digest(value)}))
        .collect::<Vec<_>>();
    json!({
        "format": "v25-c2-normalized-trace",
        "v": 1,
        "ordering": "module/test sorted; execution order and wall clock excluded",
        "case_outcomes": case_rows,
        "test_evidence": test_evidence,
        "coverage_section_digests": section_digests,
        "fault_matrix_coverage_sha256": collector
            .sections
            .get("fault_matrix_coverage")
            .map(value_digest),
        "ledger_closure": closure.summary,
    })
}

pub fn write_driver_result(
    seed_dir: &Path,
    seed: u64,
    wall_seconds: f64,
    outcomes: &[CaseOutcome],
    closure: &ClosureArtifacts,
) -> Value {
    let collector = collector_snapshot().unwrap_or_default();
    let fault_matrix = fault_matrix_section(&collector);
    let boundary_cases = boundary_cases_section(&collector);
    let delta = delta_section(&collector);
    let phase_equivalence = phase_equivalence_section(&collector);
    let owner_isolation = owner_isolation_section(outcomes);
    let external_io = external_io_section(outcomes);
    let toollease_machine = toollease_machine_section(&collector, outcomes, closure);
    let sections = BTreeMap::from([
        ("fault_matrix", fault_matrix.clone()),
        ("boundary_cases", boundary_cases.clone()),
        ("delta", delta.clone()),
        ("phase_equivalence", phase_equivalence.clone()),
    ]);
    let normalized = normalized_trace(outcomes, &collector, &sections, closure);
    let failed = outcomes
        .iter()
        .filter(|outcome| outcome.status != "pass")
        .count();
    let final_complete = closure.closure_complete
        && delta["result"].as_str() == Some("pass")
        && fault_matrix["result"].as_str() == Some("pass")
        && phase_equivalence["result"].as_str() == Some("pass")
        && boundary_cases["result"].as_str() == Some("pass")
        && owner_isolation["result"].as_str() == Some("pass")
        && external_io["no_unauthorized_external_io"].as_bool() == Some(true)
        && failed == 0
        && closure.owner_ruling_closed_count == 0
        && closure.owner_residual_closed_count == 0;
    let result = if final_complete {
        "pass"
    } else {
        "incomplete_open"
    };
    let case_rows = outcomes
        .iter()
        .map(|outcome| {
            json!({
                "module": outcome.module,
                "test_id": outcome.test_id,
                "status": outcome.status,
                "panic": outcome.panic,
            })
        })
        .collect::<Vec<_>>();
    let document = json!({
        "format": "v25-c2-driver-result",
        "v": 1,
        "seed": seed,
        "result": result,
        "normalized_trace": normalized,
        "ledger_closure": closure.summary,
        "delta": delta,
        "fault_matrix": fault_matrix,
        "phase_equivalence": phase_equivalence,
        "boundary_cases": boundary_cases,
        "owner_isolation": owner_isolation,
        "external_io": external_io,
        "owner_rulings": closure.owner_rulings,
        "owner_residual_rulings": closure.owner_residual_rulings,
        "legacy_diagnostic_projection": closure.legacy_diagnostic_projection,
        "wall_seconds": wall_seconds,
        "scenario_rows_discharged": false,
        "case_outcomes": case_rows,
        "case_counts": {
            "total": outcomes.len(),
            "passed": outcomes.len() - failed,
            "failed": failed,
        },
        "toollease_machine": toollease_machine,
    });
    let bytes = support::json_bytes(&document);
    support::write_private_new(&seed_dir.join("c2-driver-result.json"), &bytes)
        .expect("write c2 driver result");
    document
}

#[derive(Clone, Debug)]
struct AlgebraInventoryInfo {
    entries: Vec<Value>,
    index: BTreeMap<String, Value>,
    counts: BTreeMap<String, usize>,
    sha256: String,
}

fn algebra_sha(value: &Value) -> String {
    support::sha256_hex(&support::canonical_json_bytes(value))
}

fn algebra_hex64(value: Option<&Value>) -> bool {
    value
        .and_then(Value::as_str)
        .is_some_and(|text| text.len() == 64 && text.chars().all(|c| c.is_ascii_hexdigit()))
}

fn algebra_nonempty(value: Option<&Value>) -> bool {
    value
        .and_then(Value::as_str)
        .is_some_and(|text| !text.is_empty())
}

fn algebra_unique_sorted(mut rows: Vec<String>) -> Vec<String> {
    rows.sort();
    rows.dedup();
    rows
}

fn algebra_id_has_wildcard(value: &str) -> bool {
    value.contains('*') || value.contains('?') || value.contains('[') || value.contains(']')
}

fn algebra_object_keys(value: &Value) -> BTreeSet<String> {
    value
        .as_object()
        .map(|object| object.keys().cloned().collect())
        .unwrap_or_default()
}

fn algebra_validate_inventory(
    inventory: &Value,
    pinned_sha256: Option<&str>,
) -> (AlgebraInventoryInfo, Vec<String>) {
    let mut errors = Vec::new();
    let mut entries = Vec::new();
    let mut index = BTreeMap::new();
    let mut counts = BTreeMap::new();
    for kind in ["done_when", "family", "case", "branch", "function_ref"] {
        counts.insert(kind.to_owned(), 0usize);
    }
    if !inventory.is_object() {
        errors.push("inventory_not_object".to_owned());
    } else {
        if inventory.get("format").and_then(Value::as_str) != Some("v25-c2-algebra-mini-inventory")
            && inventory.get("format").and_then(Value::as_str)
                != Some("v25-m1-c2-obligation-ledger")
        {
            errors.push("inventory_format".to_owned());
        }
        if inventory.get("v").and_then(Value::as_u64) != Some(1) {
            errors.push("inventory_version".to_owned());
        }
        if let Some(rows) = inventory.get("entries").and_then(Value::as_array) {
            entries = rows.clone();
        } else {
            errors.push("inventory_entries_missing".to_owned());
        }
    }
    let wanted_keys = [
        "id",
        "kind",
        "source_ref",
        "source_sha256",
        "status",
        "test_id",
    ]
    .into_iter()
    .map(str::to_owned)
    .collect::<BTreeSet<_>>();
    for entry in &entries {
        if !entry.is_object() {
            errors.push("inventory_entry_not_object".to_owned());
            continue;
        }
        if algebra_object_keys(entry) != wanted_keys {
            errors.push("inventory_entry_fields".to_owned());
            continue;
        }
        let entry_id = entry.get("id").and_then(Value::as_str).unwrap_or("");
        let kind = entry.get("kind").and_then(Value::as_str).unwrap_or("");
        if entry_id.is_empty() || algebra_id_has_wildcard(entry_id) {
            errors.push("inventory_entry_id_invalid".to_owned());
        }
        if index.contains_key(entry_id) {
            errors.push("inventory_duplicate_id".to_owned());
        } else {
            index.insert(entry_id.to_owned(), entry.clone());
        }
        if !counts.contains_key(kind) {
            errors.push("inventory_entry_kind".to_owned());
        } else {
            *counts.get_mut(kind).expect("inventory count kind") += 1;
        }
        if entry.get("status").and_then(Value::as_str) != Some("UNBOUND")
            || !entry.get("test_id").is_some_and(Value::is_null)
        {
            errors.push("inventory_entry_not_initial_unbound".to_owned());
        }
        if !entry.get("source_ref").is_some_and(Value::is_object)
            || !algebra_hex64(entry.get("source_sha256"))
        {
            errors.push("inventory_entry_source_ref".to_owned());
        }
    }
    if let Some(expected) = inventory.get("expected_counts") {
        let mut mismatch = !expected.is_object();
        if let Some(object) = expected.as_object() {
            for (kind, count) in &counts {
                if object.get(kind).and_then(Value::as_u64) != Some(*count as u64) {
                    mismatch = true;
                }
            }
        }
        if mismatch {
            errors.push("inventory_expected_counts_mismatch".to_owned());
        }
    }
    let actual_sha = algebra_sha(inventory);
    if pinned_sha256 != Some(actual_sha.as_str()) {
        errors.push("inventory_sha256_mismatch".to_owned());
    }
    (
        AlgebraInventoryInfo {
            entries,
            index,
            counts,
            sha256: actual_sha,
        },
        algebra_unique_sorted(errors),
    )
}

fn algebra_validate_candidate(candidate: &Value) -> Vec<String> {
    let mut errors = Vec::new();
    if !candidate.is_object() {
        return vec!["candidate_not_object".to_owned()];
    }
    let required = [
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
    ]
    .into_iter()
    .map(str::to_owned)
    .collect::<BTreeSet<_>>();
    if !required.iter().all(|key| candidate.get(key).is_some()) {
        errors.push("candidate_missing_fields".to_owned());
    }
    if candidate.get("format").and_then(Value::as_str) != Some("v25-c2-candidate-manifest") {
        errors.push("candidate_format".to_owned());
    }
    if candidate.get("v").and_then(Value::as_u64) != Some(1) {
        errors.push("candidate_version".to_owned());
    }
    if !algebra_hex64(candidate.get("tree_digest")) {
        errors.push("candidate_tree_digest_invalid".to_owned());
    }
    if !algebra_hex64(candidate.get("manifest_hash")) {
        errors.push("candidate_manifest_hash_invalid".to_owned());
    }
    let file_hashes = candidate.get("file_hashes").and_then(Value::as_object);
    if file_hashes.is_none() || file_hashes.is_some_and(|rows| rows.is_empty()) {
        errors.push("candidate_file_hashes_invalid".to_owned());
    }
    if let Some(rows) = file_hashes {
        for (path, digest) in rows {
            if path.is_empty() || algebra_id_has_wildcard(path) || path.starts_with('/') {
                errors.push("candidate_file_path_invalid".to_owned());
            }
            if !algebra_hex64(Some(digest)) {
                errors.push("candidate_file_hash_invalid".to_owned());
            }
        }
    }
    let artifacts = candidate.get("artifacts").and_then(Value::as_object);
    if artifacts.is_none() {
        errors.push("candidate_artifacts_invalid".to_owned());
    }
    for key in ["owner_rs_sha256", "cargo_lock_sha256", "binary_sha256"] {
        if !algebra_hex64(candidate.get("artifacts").and_then(|row| row.get(key))) {
            errors.push("candidate_artifact_hash_invalid".to_owned());
        }
    }
    let owner_path = "v25/rust/crates/pump/src/dispatch/owner.rs";
    let lock_path = "v25/rust/Cargo.lock";
    if candidate
        .get("file_hashes")
        .and_then(|row| row.get(owner_path))
        != candidate
            .get("artifacts")
            .and_then(|row| row.get("owner_rs_sha256"))
    {
        errors.push("candidate_owner_hash_inconsistent".to_owned());
    }
    if candidate
        .get("file_hashes")
        .and_then(|row| row.get(lock_path))
        != candidate
            .get("artifacts")
            .and_then(|row| row.get("cargo_lock_sha256"))
    {
        errors.push("candidate_lock_hash_inconsistent".to_owned());
    }
    if let Some(repin) = candidate.get("repin_identity") {
        if !algebra_nonempty(repin.get("repin_id")) {
            errors.push("candidate_repin_id_invalid".to_owned());
        }
        if !repin
            .get("base_manifest_hash")
            .is_some_and(|v| v.is_null() || algebra_hex64(Some(v)))
        {
            errors.push("candidate_repin_base_invalid".to_owned());
        }
        let lineage_valid = repin
            .get("lineage")
            .and_then(Value::as_array)
            .is_some_and(|rows| rows.iter().all(|row| algebra_hex64(Some(row))));
        if !lineage_valid {
            errors.push("candidate_repin_lineage_invalid".to_owned());
        }
    } else {
        errors.push("candidate_repin_identity_invalid".to_owned());
    }
    if let Some(build) = candidate.get("build") {
        if !algebra_nonempty(build.get("rustc_version"))
            || !algebra_nonempty(build.get("cargo_version"))
        {
            errors.push("candidate_toolchain_invalid".to_owned());
        }
        if build.get("locked").and_then(Value::as_bool) != Some(true)
            || build.get("offline").and_then(Value::as_bool) != Some(true)
        {
            errors.push("candidate_build_not_locked_offline".to_owned());
        }
        if !algebra_nonempty(build.get("target_triple")) || !algebra_nonempty(build.get("profile"))
        {
            errors.push("candidate_build_identity_invalid".to_owned());
        }
        let features_valid = build
            .get("feature_set")
            .and_then(Value::as_array)
            .is_some_and(|rows| {
                rows.iter()
                    .all(|row| row.as_str().is_some_and(|text| !text.is_empty()))
            });
        if !features_valid {
            errors.push("candidate_feature_set_invalid".to_owned());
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
        if let Some(commit) = provenance.get("commit_sha") {
            if !commit.is_null()
                && !commit.as_str().is_some_and(|text| {
                    text.len() == 40 && text.chars().all(|c| c.is_ascii_hexdigit())
                })
            {
                errors.push("candidate_commit_sha_invalid".to_owned());
            }
        }
    } else {
        errors.push("candidate_provenance_invalid".to_owned());
    }
    for section in ["schemas", "vectors"] {
        if !candidate.get(section).is_some_and(Value::is_object) {
            errors.push(format!("candidate_{section}_invalid"));
        }
    }
    if errors.is_empty() {
        let mut without_hash = candidate.clone();
        if let Some(object) = without_hash.as_object_mut() {
            object.remove("manifest_hash");
        }
        if algebra_sha(&without_hash)
            != candidate
                .get("manifest_hash")
                .and_then(Value::as_str)
                .unwrap_or("")
        {
            errors.push("candidate_manifest_hash_mismatch".to_owned());
        }
    }
    algebra_unique_sorted(errors)
}

#[derive(Clone, Debug)]
struct AlgebraContractArtifact {
    status: String,
    entries: BTreeMap<String, Value>,
    errors: Vec<String>,
    normalized_document: Value,
}

impl AlgebraContractArtifact {
    fn missing() -> Self {
        Self {
            status: "missing".to_owned(),
            entries: BTreeMap::new(),
            errors: Vec::new(),
            normalized_document: Value::Null,
        }
    }
}

#[derive(Clone, Debug)]
struct AlgebraContractArtifacts {
    branch_arm_obligations: AlgebraContractArtifact,
    function_ref_dependency_map: AlgebraContractArtifact,
    independent_predicates: AlgebraContractArtifact,
}

const ALGEBRA_EXTRACTION_LEDGER_SHA256: &str =
    "f6e1ba6a644bc991bb5c6f6e0c3ae57b4eafb66589e0ea5cbd6fe9987e921483";
const ALGEBRA_EXTRACTION_WI_A_PORT_MATRIX_SHA256: &str =
    "688f3084c97956107ffa6dae803da1a9c80bb17ab04b01be3ff99bfea5a1a63a";
const ALGEBRA_EXTRACTION_CONTRACT_SOURCE_PATH: &str =
    "docs/plans/v25-m1-c2-shared-worker-spine-plan-2026-11-29.md";
const ALGEBRA_EXTRACTION_CONTRACT_SOURCE_LINE: u64 = 261;
const ALGEBRA_BRANCH_CONSERVATIVE_STATUS: &str =
    "conservative_stronger_obligation_unresolved_original_direction";
const ALGEBRA_BRANCH_STRUCTURAL_STATUS: &str = "structurally_exact_terminal_or_handler_path";
const ALGEBRA_FUNCTION_OCCURRENCE_UNRESOLVED: &str =
    "unresolved_whether_parent_dependency_requires_all_occurrences_or_another_exact_occurrence_rule";
const ALGEBRA_ADDITIONAL_PREDICATES_UNRESOLVED: &str =
    "unresolved_no_additional_machine_checkable_predicates_extractable_from_accessible_authoritative_text";

struct AlgebraExtractionSpec {
    consumer_format: &'static str,
    extraction_format: &'static str,
    id_field: &'static str,
    filename: &'static str,
    sha256: &'static str,
}

fn algebra_extraction_spec(name: &str) -> AlgebraExtractionSpec {
    match name {
        "branch_arm_obligations" => AlgebraExtractionSpec {
            consumer_format: "v25-c2-branch-arm-obligations",
            extraction_format: "v25-c2-contract-extraction-branch-arm-obligations",
            id_field: "obligation_id",
            filename: "branch_arm_obligations.json",
            sha256: "6bf589f54032ae187bb1661d206e14a3affb1cb2ec9a6b5aec9e6a52c089a970",
        },
        "function_ref_dependency_map" => AlgebraExtractionSpec {
            consumer_format: "v25-c2-function-ref-dependency-map",
            extraction_format: "v25-c2-contract-extraction-function-ref-dependency-map",
            id_field: "function_ref_id",
            filename: "function_ref_dependency_map.json",
            sha256: "70c5b5ef955fb4c2cfe346fd57b30ce447eb8175a91be483b4b8cbfe35081860",
        },
        _ => AlgebraExtractionSpec {
            consumer_format: "v25-c2-independent-predicate-inventory",
            extraction_format: "v25-c2-contract-extraction-independent-predicate-inventory",
            id_field: "parent_id",
            filename: "independent_predicate_inventory.json",
            sha256: "5188be0c4db8ee21f6ba31babaafd7e1924ddac1ef5af476e7b9e454bf76e4eb",
        },
    }
}

const ALGEBRA_EXTRACTION_NAMES: [&str; 3] = [
    "branch_arm_obligations",
    "function_ref_dependency_map",
    "independent_predicates",
];

fn python_splitlines(text: &str) -> Vec<String> {
    let mut lines = Vec::new();
    let mut current = String::new();
    let mut chars = text.chars().peekable();
    while let Some(ch) = chars.next() {
        match ch {
            '\r' => {
                if chars.peek() == Some(&'\n') {
                    chars.next();
                }
                lines.push(std::mem::take(&mut current));
            }
            '\n'
            | '\u{0b}'
            | '\u{0c}'
            | '\u{1c}'
            | '\u{1d}'
            | '\u{1e}'
            | '\u{85}'
            | '\u{2028}'
            | '\u{2029}' => {
                lines.push(std::mem::take(&mut current));
            }
            _ => current.push(ch),
        }
    }
    if !current.is_empty() {
        lines.push(current);
    }
    lines
}

struct AlgebraFrozenLedger {
    entries: Vec<Value>,
    index: BTreeMap<String, Value>,
}

fn algebra_frozen_ledger_info() -> (AlgebraFrozenLedger, Vec<String>) {
    let empty = || AlgebraFrozenLedger {
        entries: Vec::new(),
        index: BTreeMap::new(),
    };
    let mut errors = Vec::new();
    let path = support::repo_root().join("v25/tests/fixtures/c2_spine/obligation_ledger.json");
    let raw = match fs::read(&path) {
        Ok(raw) => raw,
        Err(_) => return (empty(), vec!["frozen_ledger_missing".to_owned()]),
    };
    if support::sha256_hex(&raw) != ALGEBRA_EXTRACTION_LEDGER_SHA256 {
        errors.push("frozen_ledger_hash_mismatch".to_owned());
    }
    let doc: Value = match serde_json::from_slice(&raw) {
        Ok(doc) => doc,
        Err(_) => {
            errors.push("frozen_ledger_invalid_json".to_owned());
            return (empty(), algebra_unique_sorted(errors));
        }
    };
    let entries = if doc.is_object() {
        doc.get("entries").and_then(Value::as_array).cloned()
    } else {
        None
    };
    let Some(entries) = entries else {
        errors.push("frozen_ledger_entries_invalid".to_owned());
        return (empty(), algebra_unique_sorted(errors));
    };
    let mut index = BTreeMap::new();
    for row in &entries {
        let row_id = row.get("id").and_then(Value::as_str).unwrap_or("");
        if !row.is_object() || row_id.is_empty() {
            errors.push("frozen_ledger_entry_invalid".to_owned());
            continue;
        }
        if index.contains_key(row_id) {
            errors.push("frozen_ledger_duplicate_id".to_owned());
        } else {
            index.insert(row_id.to_owned(), row.clone());
        }
    }
    (
        AlgebraFrozenLedger { entries, index },
        algebra_unique_sorted(errors),
    )
}

#[derive(Clone)]
struct AlgebraSourceSnapshot {
    sha256: String,
    lines: Vec<String>,
}

fn algebra_extraction_source_file(
    rel: &str,
    cache: &mut BTreeMap<String, Option<AlgebraSourceSnapshot>>,
) -> Option<AlgebraSourceSnapshot> {
    if let Some(cached) = cache.get(rel) {
        return cached.clone();
    }
    let path = support::repo_root().join(rel);
    let result = fs::read(&path).ok().and_then(|raw| {
        let sha256 = support::sha256_hex(&raw);
        String::from_utf8(raw)
            .ok()
            .map(|text| AlgebraSourceSnapshot {
                sha256,
                lines: python_splitlines(&text),
            })
    });
    cache.insert(rel.to_owned(), result.clone());
    result
}

fn algebra_validate_extraction_plan_source(
    source: Option<&Value>,
    text_field: &str,
    prefix: &str,
    errors: &mut Vec<String>,
) {
    let Some(source) = source.filter(|row| row.is_object()) else {
        errors.push(format!("{prefix}:source_reference_invalid"));
        return;
    };
    if source.get("file").and_then(Value::as_str) != Some(ALGEBRA_EXTRACTION_CONTRACT_SOURCE_PATH)
        || source.get("line").and_then(Value::as_u64) != Some(ALGEBRA_EXTRACTION_CONTRACT_SOURCE_LINE)
    {
        errors.push(format!("{prefix}:source_reference_mismatch"));
    }
    let text = source.get(text_field).and_then(Value::as_str);
    let hash = source.get("sha256");
    if !algebra_nonempty(source.get(text_field)) || !algebra_hex64(hash) {
        errors.push(format!("{prefix}:source_text_or_hash_invalid"));
    } else if support::sha256_hex(text.unwrap_or("").as_bytes())
        != hash.and_then(Value::as_str).unwrap_or("")
    {
        errors.push(format!("{prefix}:source_hash_mismatch"));
    }
    let path = support::repo_root().join(ALGEBRA_EXTRACTION_CONTRACT_SOURCE_PATH);
    let actual = fs::read(&path)
        .ok()
        .and_then(|raw| String::from_utf8(raw).ok())
        .and_then(|content| {
            python_splitlines(&content)
                .get((ALGEBRA_EXTRACTION_CONTRACT_SOURCE_LINE - 1) as usize)
                .cloned()
        });
    if actual.as_deref() != text {
        errors.push(format!("{prefix}:source_line_mismatch"));
    }
}

fn algebra_extraction_id_set(ledger: &AlgebraFrozenLedger, kinds: &[&str]) -> BTreeSet<String> {
    ledger
        .entries
        .iter()
        .filter(|row| {
            row.get("kind")
                .and_then(Value::as_str)
                .is_some_and(|kind| kinds.contains(&kind))
        })
        .filter_map(|row| row.get("id").and_then(Value::as_str).map(str::to_owned))
        .collect()
}

fn algebra_count_value(counts: &mut BTreeMap<String, u64>, value: Option<&Value>) {
    let key = match value {
        Some(Value::String(text)) => text.clone(),
        Some(other) => String::from_utf8_lossy(&support::canonical_json_bytes(other)).into_owned(),
        None => "null".to_owned(),
    };
    *counts.entry(key).or_insert(0) += 1;
}

fn algebra_counts_match(counts: &BTreeMap<String, u64>, expected: &[(&str, u64)]) -> bool {
    let expected_map: BTreeMap<String, u64> = expected
        .iter()
        .map(|(key, value)| ((*key).to_owned(), *value))
        .collect();
    counts == &expected_map
}

fn algebra_branch_extraction_entries(
    doc: &Value,
    ledger: &AlgebraFrozenLedger,
) -> (BTreeMap<String, Value>, Vec<String>) {
    let prefix = "branch_arm_obligations";
    let mut errors = Vec::new();
    let mut entries = BTreeMap::new();
    if doc.get("v").and_then(Value::as_u64) != Some(1) {
        errors.push(format!("{prefix}:version"));
    }
    match doc.get("inputs").filter(|row| row.is_object()) {
        None => errors.push(format!("{prefix}:inputs_invalid")),
        Some(inputs) => {
            match inputs.get("obligation_ledger").filter(|row| row.is_object()) {
                None => errors.push(format!("{prefix}:ledger_input_invalid")),
                Some(ledger_input) => {
                    if ledger_input.get("path").and_then(Value::as_str)
                        != Some("v25/tests/fixtures/c2_spine/obligation_ledger.json")
                    {
                        errors.push(format!("{prefix}:ledger_input_path"));
                    }
                    if ledger_input.get("sha256").and_then(Value::as_str)
                        != Some(ALGEBRA_EXTRACTION_LEDGER_SHA256)
                    {
                        errors.push(format!("{prefix}:ledger_input_hash"));
                    }
                }
            }
            match inputs.get("wi_a_port_matrix").filter(|row| row.is_object()) {
                None => errors.push(format!("{prefix}:wi_a_input_invalid")),
                Some(wi_a) => {
                    if wi_a.get("path").and_then(Value::as_str)
                        != Some("prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/c2_pass_wi_a_portmap/port_matrix.json")
                    {
                        errors.push(format!("{prefix}:wi_a_input_path"));
                    }
                    if wi_a.get("sha256").and_then(Value::as_str)
                        != Some(ALGEBRA_EXTRACTION_WI_A_PORT_MATRIX_SHA256)
                    {
                        errors.push(format!("{prefix}:wi_a_input_hash"));
                    }
                }
            }
        }
    }
    let rows: &[Value] = doc
        .get("rows")
        .and_then(Value::as_array)
        .map(Vec::as_slice)
        .unwrap_or(&[]);
    if doc.get("rows").and_then(Value::as_array).is_none() {
        errors.push(format!("{prefix}:rows_invalid"));
    }
    let expected_ids = algebra_extraction_id_set(ledger, &["branch"]);
    let mut seen = BTreeSet::new();
    let mut direction_counts = BTreeMap::new();
    let mut direction_status_counts = BTreeMap::new();
    let mut extraction_status_counts = BTreeMap::new();
    let mut wi_a_open_count = 0u64;
    let mut source_cache = BTreeMap::new();
    let fallback_empty_list = json!([]);
    for row in rows {
        if !row.is_object() {
            errors.push(format!("{prefix}:row_invalid"));
            continue;
        }
        let row_id = row.get("id").and_then(Value::as_str).unwrap_or("");
        if row_id.is_empty() {
            errors.push(format!("{prefix}:id_invalid"));
            continue;
        }
        if !seen.insert(row_id.to_owned()) {
            errors.push(format!("{prefix}:duplicate_id"));
        }
        let ledger_entry = ledger.index.get(row_id);
        if !expected_ids.contains(row_id) || ledger_entry.is_none() {
            errors.push(format!("{prefix}:unknown_id"));
            continue;
        }
        let ledger_entry = ledger_entry.expect("ledger entry present");
        if row.get("kind").and_then(Value::as_str) != Some("branch")
            || ledger_entry.get("kind").and_then(Value::as_str) != Some("branch")
        {
            errors.push(format!("{prefix}:kind_mismatch"));
        }
        if row.get("status_in_ledger") != ledger_entry.get("status") {
            errors.push(format!("{prefix}:ledger_status_mismatch"));
        }
        let empty_object = json!({});
        let ledger_ref = ledger_entry
            .get("source_ref")
            .filter(|value| value.is_object())
            .unwrap_or(&empty_object);
        let original = ledger_ref
            .get("original_source")
            .filter(|value| value.is_object())
            .unwrap_or(&empty_object);
        let extraction = row.get("extraction");
        let Some(source) = row.get("source").filter(|value| value.is_object()) else {
            errors.push(format!("{prefix}:source_invalid"));
            continue;
        };
        for field in ["file", "function", "line", "function_start"] {
            if source.get(field) != original.get(field) {
                errors.push(format!("{prefix}:source_reference_mismatch"));
                break;
            }
        }
        if source.get("branch_type") != ledger_ref.get("branch_type") {
            errors.push(format!("{prefix}:branch_type_mismatch"));
        }
        let inventory_hash = source.get("inventory_sha256");
        if !algebra_hex64(inventory_hash) {
            errors.push(format!("{prefix}:missing_source_hash"));
        } else if inventory_hash != original.get("sha256") {
            errors.push(format!("{prefix}:source_hash_mismatch"));
        }
        if source.get("current_file_sha256") != inventory_hash {
            errors.push(format!("{prefix}:current_source_hash_mismatch"));
        }
        let snapshot = match source.get("file").and_then(Value::as_str) {
            Some(rel) => algebra_extraction_source_file(rel, &mut source_cache),
            None => None,
        };
        match &snapshot {
            None => errors.push(format!("{prefix}:source_file_missing")),
            Some(snapshot) => {
                if Some(snapshot.sha256.as_str()) != inventory_hash.and_then(Value::as_str) {
                    errors.push(format!("{prefix}:source_file_hash_mismatch"));
                }
                let line = source.get("line").and_then(Value::as_u64);
                let line_text = source.get("exact_line_text").and_then(Value::as_str);
                let line_valid = match (line, line_text) {
                    (Some(line), Some(line_text)) => {
                        line >= 1
                            && (line as usize) <= snapshot.lines.len()
                            && snapshot.lines[(line - 1) as usize] == line_text
                    }
                    _ => false,
                };
                if !line_valid {
                    errors.push(format!("{prefix}:source_line_mismatch"));
                }
            }
        }
        let family_ids = ledger_ref.get("family_ids").unwrap_or(&fallback_empty_list);
        if row.get("inventory_family_ids") != Some(family_ids) {
            errors.push(format!("{prefix}:family_ids_mismatch"));
        }
        let done_when_ids = ledger_ref
            .get("done_when_ids")
            .unwrap_or(&fallback_empty_list);
        if row.get("inventory_done_when_ids") != Some(done_when_ids) {
            errors.push(format!("{prefix}:done_when_ids_mismatch"));
        }
        match row.get("wi_a_open_row").and_then(Value::as_bool) {
            Some(true) => wi_a_open_count += 1,
            Some(false) => {}
            None => errors.push(format!("{prefix}:wi_a_open_row_invalid")),
        }
        let Some(extraction) = extraction.filter(|value| value.is_object()) else {
            errors.push(format!("{prefix}:extraction_invalid"));
            continue;
        };
        let status = extraction.get("status");
        algebra_count_value(&mut extraction_status_counts, status);
        if status.and_then(Value::as_str) != Some("extracted_exact_source") {
            errors.push(format!("{prefix}:extraction_not_exact"));
        }
        if extraction.get("node_type") != source.get("branch_type")
            || extraction.get("node_line") != source.get("line")
        {
            errors.push(format!("{prefix}:node_reference_mismatch"));
        }
        let Some(obligation) = extraction
            .get("obligation_extraction")
            .filter(|value| value.is_object())
        else {
            errors.push(format!("{prefix}:obligation_extraction_invalid"));
            continue;
        };
        let arm_direction = obligation.get("arm_direction");
        let arm_status = obligation.get("arm_direction_status");
        algebra_count_value(&mut direction_counts, arm_direction);
        algebra_count_value(&mut direction_status_counts, arm_status);
        let control_flow = extraction.get("exact_control_flow");
        let node_type = extraction.get("node_type").and_then(Value::as_str).unwrap_or("");
        if node_type == "If" {
            if arm_direction.and_then(Value::as_str) != Some("both_directions")
                || arm_status.and_then(Value::as_str) != Some(ALGEBRA_BRANCH_CONSERVATIVE_STATUS)
            {
                errors.push(format!("{prefix}:unresolved_if_direction_collapsed"));
            }
            if obligation
                .get("successor_predicate")
                .is_some_and(|value| !value.is_null())
            {
                errors.push(format!("{prefix}:if_successor_predicate_invalid"));
            }
            let control_valid = control_flow
                .filter(|value| value.is_object())
                .is_some_and(|flow| {
                    flow.get("taken_edge").is_some_and(Value::is_object)
                        && flow.get("not_taken_edge").is_some_and(Value::is_object)
                });
            if !control_valid {
                errors.push(format!("{prefix}:if_control_flow_invalid"));
            }
        } else if node_type == "Return" || node_type == "Raise" || node_type == "ExceptHandler" {
            let expected_predicate = match node_type {
                "Return" => "control reaches and evaluates this exact Return statement",
                "Raise" => "control reaches and evaluates this exact Raise statement",
                _ => "an exception matching this handler type reaches and enters this exact ExceptHandler body",
            };
            if arm_direction.and_then(Value::as_str) != Some("successor_predicate")
                || arm_status.and_then(Value::as_str) != Some(ALGEBRA_BRANCH_STRUCTURAL_STATUS)
            {
                errors.push(format!("{prefix}:successor_direction_invalid"));
            }
            if obligation.get("successor_predicate").and_then(Value::as_str) != Some(expected_predicate)
            {
                errors.push(format!("{prefix}:successor_predicate_mismatch"));
            }
            let control_valid = control_flow
                .filter(|value| value.is_object())
                .is_some_and(|flow| flow.get("terminal_path_edge").is_some_and(Value::is_object));
            if !control_valid {
                errors.push(format!("{prefix}:terminal_control_flow_invalid"));
            }
        } else {
            errors.push(format!("{prefix}:node_type_invalid"));
        }
        let mut extraction_without_hash = extraction.clone();
        let stored_hash = extraction_without_hash
            .as_object_mut()
            .and_then(|object| object.remove("source_extraction_sha256"));
        let computed_hash =
            support::sha256_hex(&support::canonical_json_bytes(&extraction_without_hash));
        if !algebra_hex64(stored_hash.as_ref())
            || stored_hash.as_ref().and_then(Value::as_str) != Some(computed_hash.as_str())
        {
            errors.push(format!("{prefix}:source_extraction_hash_mismatch"));
        }
        let conservative = arm_status.and_then(Value::as_str) == Some(ALGEBRA_BRANCH_CONSERVATIVE_STATUS);
        let mut normalized = row.clone();
        if let Some(object) = normalized.as_object_mut() {
            object.insert("obligation_id".to_owned(), json!(row_id));
            object.insert(
                "arm_direction".to_owned(),
                arm_direction.cloned().unwrap_or(Value::Null),
            );
            object.insert(
                "arm_direction_status".to_owned(),
                arm_status.cloned().unwrap_or(Value::Null),
            );
            object.insert(
                "successor_predicate".to_owned(),
                obligation
                    .get("successor_predicate")
                    .cloned()
                    .unwrap_or(Value::Null),
            );
            object.insert(
                "behavioral_observables_status".to_owned(),
                obligation
                    .get("behavioral_observables_status")
                    .cloned()
                    .unwrap_or(Value::Null),
            );
            object.insert("direction_unresolved".to_owned(), json!(conservative));
            object.insert(
                "unresolved_reason".to_owned(),
                if conservative {
                    obligation.get("basis").cloned().unwrap_or(Value::Null)
                } else {
                    Value::Null
                },
            );
            object.insert(
                "source_sha256".to_owned(),
                inventory_hash.cloned().unwrap_or(Value::Null),
            );
        }
        entries.insert(row_id.to_owned(), normalized);
    }
    if seen != expected_ids {
        errors.push(format!("{prefix}:ledger_id_set_mismatch"));
    }
    let mut arm_direction_status_counts = serde_json::Map::new();
    arm_direction_status_counts.insert(
        ALGEBRA_BRANCH_CONSERVATIVE_STATUS.to_owned(),
        json!(247),
    );
    arm_direction_status_counts.insert(ALGEBRA_BRANCH_STRUCTURAL_STATUS.to_owned(), json!(269));
    let mut expected_counts_object = serde_json::Map::new();
    expected_counts_object.insert("expected_branch_count".to_owned(), json!(516));
    expected_counts_object.insert("row_count".to_owned(), json!(516));
    expected_counts_object.insert(
        "extraction_status_counts".to_owned(),
        json!({"extracted_exact_source": 516}),
    );
    expected_counts_object.insert(
        "arm_direction_counts".to_owned(),
        json!({"both_directions": 247, "successor_predicate": 269}),
    );
    expected_counts_object.insert(
        "arm_direction_status_counts".to_owned(),
        Value::Object(arm_direction_status_counts),
    );
    expected_counts_object.insert("wi_a_open_rows_present".to_owned(), json!(127));
    let expected_counts = Value::Object(expected_counts_object);
    if doc.get("counts") != Some(&expected_counts) {
        errors.push(format!("{prefix}:counts_mismatch"));
    }
    let direction_counts_ok = algebra_counts_match(
        &direction_counts,
        &[("both_directions", 247), ("successor_predicate", 269)],
    );
    let direction_status_counts_ok = algebra_counts_match(
        &direction_status_counts,
        &[
            (ALGEBRA_BRANCH_CONSERVATIVE_STATUS, 247),
            (ALGEBRA_BRANCH_STRUCTURAL_STATUS, 269),
        ],
    );
    let extraction_status_counts_ok = algebra_counts_match(
        &extraction_status_counts,
        &[("extracted_exact_source", 516)],
    );
    if rows.len() != 516
        || !direction_counts_ok
        || !direction_status_counts_ok
        || !extraction_status_counts_ok
        || wi_a_open_count != 127
    {
        errors.push(format!("{prefix}:row_counts_mismatch"));
    }
    let expected_validation =
        json!({"all_rows_extracted_exact_source": true, "counts_match": true, "unresolved_rows": []});
    if doc.get("validation") != Some(&expected_validation) {
        errors.push(format!("{prefix}:validation_invalid"));
    }
    (entries, errors)
}

fn algebra_function_parent_groups(ledger: &AlgebraFrozenLedger) -> Value {
    let mut grouped: BTreeMap<(String, String), Vec<&Value>> = BTreeMap::new();
    for row in &ledger.entries {
        if row.get("kind").and_then(Value::as_str) != Some("function_ref") {
            continue;
        }
        let empty_object = json!({});
        let source_ref = row
            .get("source_ref")
            .filter(|value| value.is_object())
            .unwrap_or(&empty_object);
        let occurrence = source_ref
            .get("occurrence")
            .filter(|value| value.is_object())
            .unwrap_or(&empty_object);
        let parent_kind = occurrence
            .get("parent_kind")
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_owned();
        let parent_id = occurrence
            .get("parent_id")
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_owned();
        grouped.entry((parent_kind, parent_id)).or_default().push(row);
    }
    let mut groups = Vec::new();
    for ((parent_kind, parent_id), rows) in &grouped {
        let mut sorted_rows = rows.clone();
        sorted_rows.sort_by_key(|row| {
            row.get("source_ref")
                .and_then(|source| source.get("occurrence"))
                .and_then(|occurrence| occurrence.get("source_index"))
                .and_then(Value::as_u64)
                .unwrap_or(u64::MAX)
        });
        let source_indexes: Vec<Value> = sorted_rows
            .iter()
            .map(|row| {
                row.get("source_ref")
                    .and_then(|source| source.get("occurrence"))
                    .and_then(|occurrence| occurrence.get("source_index"))
                    .cloned()
                    .unwrap_or(Value::Null)
            })
            .collect();
        let function_ref_ids: Vec<Value> = sorted_rows
            .iter()
            .map(|row| row.get("id").cloned().unwrap_or(Value::Null))
            .collect();
        groups.push(json!({
            "parent_kind": parent_kind,
            "parent_id": parent_id,
            "occurrence_count": sorted_rows.len(),
            "source_indexes": source_indexes,
            "function_ref_ids": function_ref_ids,
        }));
    }
    Value::Array(groups)
}

fn algebra_function_extraction_entries(
    doc: &Value,
    ledger: &AlgebraFrozenLedger,
) -> (BTreeMap<String, Value>, Vec<String>) {
    let prefix = "function_ref_dependency_map";
    let mut errors = Vec::new();
    let mut entries = BTreeMap::new();
    if doc.get("v").and_then(Value::as_u64) != Some(1) {
        errors.push(format!("{prefix}:version"));
    }
    algebra_validate_extraction_plan_source(doc.get("contract_source"), "text", prefix, &mut errors);
    let rows: &[Value] = doc
        .get("rows")
        .and_then(Value::as_array)
        .map(Vec::as_slice)
        .unwrap_or(&[]);
    if doc.get("rows").and_then(Value::as_array).is_none() {
        errors.push(format!("{prefix}:rows_invalid"));
    }
    let expected_ids = algebra_extraction_id_set(ledger, &["function_ref"]);
    let mut seen = BTreeSet::new();
    let mut expected_dependency_object = serde_json::Map::new();
    expected_dependency_object.insert(
        "exact_contract_requirement".to_owned(),
        json!("function_ref must have source_ref plus a mapping to a branch/case ID set; many-to-one mapping is allowed; it must not be disguised as a test case"),
    );
    expected_dependency_object.insert("minimum_nonempty_mapping_required".to_owned(), json!(true));
    expected_dependency_object.insert("parent_success_concealment_forbidden".to_owned(), json!(true));
    expected_dependency_object.insert(
        "current_any_one_closed_member_rollup_admissible".to_owned(),
        json!(false),
    );
    expected_dependency_object.insert(
        "occurrence_semantics_status".to_owned(),
        json!(ALGEBRA_FUNCTION_OCCURRENCE_UNRESOLVED),
    );
    expected_dependency_object.insert(
        "conservative_interim_dependency_rule".to_owned(),
        json!("every function_ref occurrence must independently have an exact source-to-successor mapping and at least one valid mapped branch/case ID; no empty set closure"),
    );
    expected_dependency_object.insert(
        "conservative_interim_status".to_owned(),
        json!("stronger_obligation_not_authoritative_original_semantics"),
    );
    let expected_dependency = Value::Object(expected_dependency_object);
    let mut source_cache = BTreeMap::new();
    for row in rows {
        if !row.is_object() {
            errors.push(format!("{prefix}:row_invalid"));
            continue;
        }
        let row_id = row.get("id").and_then(Value::as_str).unwrap_or("");
        if row_id.is_empty() {
            errors.push(format!("{prefix}:id_invalid"));
            continue;
        }
        if !seen.insert(row_id.to_owned()) {
            errors.push(format!("{prefix}:duplicate_id"));
        }
        let ledger_entry = ledger.index.get(row_id);
        if !expected_ids.contains(row_id) || ledger_entry.is_none() {
            errors.push(format!("{prefix}:unknown_id"));
            continue;
        }
        let ledger_entry = ledger_entry.expect("ledger entry present");
        if row.get("kind").and_then(Value::as_str) != Some("function_ref")
            || ledger_entry.get("kind").and_then(Value::as_str) != Some("function_ref")
        {
            errors.push(format!("{prefix}:kind_mismatch"));
        }
        if row.get("status_in_ledger") != ledger_entry.get("status") {
            errors.push(format!("{prefix}:ledger_status_mismatch"));
        }
        let empty_object = json!({});
        let ledger_ref = ledger_entry
            .get("source_ref")
            .filter(|value| value.is_object())
            .unwrap_or(&empty_object);
        let occurrence = ledger_ref
            .get("occurrence")
            .filter(|value| value.is_object())
            .unwrap_or(&empty_object);
        let Some(parent) = row.get("parent").filter(|value| value.is_object()) else {
            errors.push(format!("{prefix}:parent_invalid"));
            continue;
        };
        for (row_field, ledger_field) in [
            ("kind", "parent_kind"),
            ("id", "parent_id"),
            ("source_index", "source_index"),
            ("parent_archive_member", "parent_archive_member"),
            ("parent_json_pointer", "parent_json_pointer"),
        ] {
            if parent.get(row_field) != occurrence.get(ledger_field) {
                errors.push(format!("{prefix}:parent_reference_mismatch"));
                break;
            }
        }
        let original = row.get("original_source");
        if original != ledger_ref.get("original_source") {
            errors.push(format!("{prefix}:source_reference_mismatch"));
        } else if !algebra_hex64(original.and_then(|value| value.get("sha256"))) {
            errors.push(format!("{prefix}:missing_source_hash"));
        } else {
            let snapshot = match original
                .and_then(|value| value.get("file"))
                .and_then(Value::as_str)
            {
                Some(rel) => algebra_extraction_source_file(rel, &mut source_cache),
                None => None,
            };
            let original_hash = original
                .and_then(|value| value.get("sha256"))
                .and_then(Value::as_str);
            if snapshot.is_none() || snapshot.as_ref().map(|row| row.sha256.as_str()) != original_hash
            {
                errors.push(format!("{prefix}:source_file_hash_mismatch"));
            }
        }
        if row.get("dependency_extraction") != Some(&expected_dependency) {
            errors.push(format!("{prefix}:dependency_extraction_mismatch"));
        }
        for field in ["member_ids", "mapped_obligation_ids"] {
            if let Some(value) = row.get(field) {
                let valid = value.as_array().is_some_and(|items| {
                    !items.is_empty()
                        && items
                            .iter()
                            .all(|item| item.as_str().is_some_and(|text| !text.is_empty()))
                });
                if !valid {
                    errors.push(format!("{prefix}:empty_function_mapping"));
                }
            }
        }
        if row.get("mapping_status").and_then(Value::as_str) == Some("validated_exact") {
            let mapped = row
                .get("mapped_obligation_ids")
                .or_else(|| row.get("member_ids"));
            if !mapped
                .and_then(Value::as_array)
                .is_some_and(|items| !items.is_empty())
            {
                errors.push(format!("{prefix}:empty_function_mapping"));
            }
        }
        let mut normalized = row.clone();
        if let Some(object) = normalized.as_object_mut() {
            object.insert("function_ref_id".to_owned(), json!(row_id));
            object.insert(
                "parent_kind".to_owned(),
                parent.get("kind").cloned().unwrap_or(Value::Null),
            );
            object.insert(
                "parent_id".to_owned(),
                parent.get("id").cloned().unwrap_or(Value::Null),
            );
            object.insert(
                "mapping_status".to_owned(),
                json!("unresolved_successor_mapping_absent"),
            );
            object.insert("mapped_obligation_ids".to_owned(), Value::Null);
            object.insert(
                "dependency_rule".to_owned(),
                json!("unresolved_occurrence_semantics"),
            );
            object.insert("successor_mapping".to_owned(), Value::Null);
            object.insert(
                "current_any_one_closed_member_rollup_admissible".to_owned(),
                json!(false),
            );
            object.insert("minimum_nonempty_mapping_required".to_owned(), json!(true));
            object.insert(
                "unresolved_reasons".to_owned(),
                json!([
                    "successor_mapping_absent_from_contract_extraction",
                    ALGEBRA_FUNCTION_OCCURRENCE_UNRESOLVED,
                ]),
            );
        }
        entries.insert(row_id.to_owned(), normalized);
    }
    if seen != expected_ids {
        errors.push(format!("{prefix}:ledger_id_set_mismatch"));
    }
    let expected_counts = json!({
        "expected_function_ref_count": 4488,
        "row_count": 4488,
        "parent_group_count": 833,
        "parent_kind_counts": {"case": 798, "done_when": 12, "family": 23},
    });
    if doc.get("counts") != Some(&expected_counts) || rows.len() != 4488 {
        errors.push(format!("{prefix}:counts_mismatch"));
    }
    if doc.get("parent_groups") != Some(&algebra_function_parent_groups(ledger)) {
        errors.push(format!("{prefix}:parent_groups_mismatch"));
    }
    match doc
        .get("exact_machine_interpretation")
        .filter(|value| value.is_object())
    {
        None => errors.push(format!("{prefix}:interpretation_invalid")),
        Some(interpretation) => {
            let certain_ok = interpretation
                .get("certain")
                .and_then(Value::as_array)
                .is_some_and(|items| {
                    items.iter().any(|item| {
                        item.as_str() == Some("current any-one-closed-member rollup is not admissible")
                    }) && items.iter().any(|item| {
                        item.as_str() == Some("empty mapping cannot satisfy the exact contract requirement")
                    })
                });
            if !certain_ok {
                errors.push(format!("{prefix}:certain_interpretation_mismatch"));
            }
            if interpretation.get("conservative_interim").and_then(Value::as_str)
                != Some("all occurrences independently mapped; unresolved remains unresolved and must not be relabeled exact original semantics")
            {
                errors.push(format!("{prefix}:conservative_interpretation_mismatch"));
            }
            let unresolved_ok = interpretation
                .get("unresolved")
                .and_then(Value::as_array)
                .is_some_and(|items| {
                    items.iter().any(|item| {
                        item.as_str()
                            .is_some_and(|text| text.contains("occurrence semantics"))
                    })
                });
            if !unresolved_ok {
                errors.push(format!("{prefix}:unresolved_interpretation_missing"));
            }
        }
    }
    let expected_validation = json!({"counts_match": true, "unresolved_rows": []});
    if doc.get("validation") != Some(&expected_validation) {
        errors.push(format!("{prefix}:validation_invalid"));
    }
    (entries, errors)
}

fn algebra_parent_child_shape(
    ledger: &AlgebraFrozenLedger,
    parent_id: &str,
    parent_kind: &str,
) -> Value {
    let mut cases = Vec::new();
    let mut branches = Vec::new();
    let mut function_refs = Vec::new();
    for row in &ledger.entries {
        let kind = row.get("kind").and_then(Value::as_str).unwrap_or("");
        let empty_object = json!({});
        let source_ref = row
            .get("source_ref")
            .filter(|value| value.is_object())
            .unwrap_or(&empty_object);
        let row_id = row.get("id").cloned().unwrap_or(Value::Null);
        if kind == "case" {
            if parent_kind == "done_when"
                && source_ref.get("done_when").and_then(Value::as_str) == Some(parent_id)
            {
                cases.push(row_id.clone());
            } else if parent_kind == "family"
                && source_ref.get("family").and_then(Value::as_str) == Some(parent_id)
            {
                cases.push(row_id.clone());
            }
        } else if kind == "branch" {
            if parent_kind == "done_when" {
                let member = source_ref
                    .get("done_when_ids")
                    .and_then(Value::as_array)
                    .is_some_and(|items| items.iter().any(|item| item.as_str() == Some(parent_id)));
                if member {
                    branches.push(row_id.clone());
                }
            } else if parent_kind == "family" {
                let member = source_ref
                    .get("family_ids")
                    .and_then(Value::as_array)
                    .is_some_and(|items| items.iter().any(|item| item.as_str() == Some(parent_id)));
                if member {
                    branches.push(row_id.clone());
                }
            }
        } else if kind == "function_ref" {
            let occurrence = source_ref
                .get("occurrence")
                .filter(|value| value.is_object())
                .unwrap_or(&empty_object);
            if occurrence.get("parent_id").and_then(Value::as_str) == Some(parent_id) {
                function_refs.push(row_id.clone());
            }
        }
    }
    json!({"cases": cases, "branches": branches, "function_refs": function_refs})
}

fn algebra_independent_extraction_entries(
    doc: &Value,
    ledger: &AlgebraFrozenLedger,
) -> (BTreeMap<String, Value>, Vec<String>) {
    let prefix = "independent_predicates";
    let mut errors = Vec::new();
    let mut entries = BTreeMap::new();
    if doc.get("v").and_then(Value::as_u64) != Some(1) {
        errors.push(format!("{prefix}:version"));
    }
    let rows: &[Value] = doc
        .get("rows")
        .and_then(Value::as_array)
        .map(Vec::as_slice)
        .unwrap_or(&[]);
    if doc.get("rows").and_then(Value::as_array).is_none() {
        errors.push(format!("{prefix}:rows_invalid"));
    }
    let expected_ids = algebra_extraction_id_set(ledger, &["done_when", "family"]);
    let mut seen = BTreeSet::new();
    let mut kind_counts: BTreeMap<String, u64> = BTreeMap::new();
    let mut unresolved_rows = Vec::new();
    for row in rows {
        if !row.is_object() {
            errors.push(format!("{prefix}:row_invalid"));
            continue;
        }
        let row_id = row.get("id").and_then(Value::as_str).unwrap_or("");
        if row_id.is_empty() {
            errors.push(format!("{prefix}:id_invalid"));
            continue;
        }
        if !seen.insert(row_id.to_owned()) {
            errors.push(format!("{prefix}:duplicate_id"));
        }
        let ledger_entry = ledger.index.get(row_id);
        if !expected_ids.contains(row_id) || ledger_entry.is_none() {
            errors.push(format!("{prefix}:unknown_id"));
            continue;
        }
        let ledger_entry = ledger_entry.expect("ledger entry present");
        let kind = row.get("kind").and_then(Value::as_str).unwrap_or("");
        if (kind != "done_when" && kind != "family")
            || ledger_entry.get("kind").and_then(Value::as_str) != Some(kind)
        {
            errors.push(format!("{prefix}:kind_mismatch"));
        }
        *kind_counts.entry(kind.to_owned()).or_insert(0) += 1;
        if row.get("status_in_ledger") != ledger_entry.get("status") {
            errors.push(format!("{prefix}:ledger_status_mismatch"));
        }
        if row.get("source_ref") != ledger_entry.get("source_ref") {
            errors.push(format!("{prefix}:source_reference_mismatch"));
        }
        let shape = algebra_parent_child_shape(ledger, row_id, kind);
        let counts = json!({
            "cases": shape.get("cases").and_then(Value::as_array).map(Vec::len).unwrap_or(0),
            "branches": shape.get("branches").and_then(Value::as_array).map(Vec::len).unwrap_or(0),
            "function_refs": shape.get("function_refs").and_then(Value::as_array).map(Vec::len).unwrap_or(0),
        });
        if row.get("declared_child_counts") != Some(&counts) {
            errors.push(format!("{prefix}:declared_child_counts_mismatch"));
        }
        let shape_hash = support::sha256_hex(&support::canonical_json_bytes(&shape));
        if row.get("declared_child_ids_sha256").and_then(Value::as_str) != Some(shape_hash.as_str())
        {
            errors.push(format!("{prefix}:declared_child_hash_mismatch"));
        }
        let empty_object = json!({});
        let empty_list = json!([]);
        let ledger_source_ref = ledger_entry
            .get("source_ref")
            .filter(|value| value.is_object())
            .unwrap_or(&empty_object);
        let expected_family_ids = if kind == "done_when" {
            ledger_source_ref.get("family_ids").unwrap_or(&empty_list).clone()
        } else {
            json!([row_id])
        };
        if row.get("declared_family_ids") != Some(&expected_family_ids) {
            errors.push(format!("{prefix}:declared_family_ids_mismatch"));
        }
        if row.get("additional_independent_predicates_status").and_then(Value::as_str)
            != Some(ALGEBRA_ADDITIONAL_PREDICATES_UNRESOLVED)
        {
            errors.push(format!("{prefix}:additional_predicates_status_mismatch"));
        } else {
            unresolved_rows.push(row_id.to_owned());
        }
        if row.get("pure_child_rollup_sufficient").and_then(Value::as_bool) != Some(false) {
            errors.push(format!("{prefix}:pure_child_rollup_invalid"));
        }
        let predicates = row.get("extracted_independent_predicates").and_then(Value::as_array);
        let predicate = if predicates.is_some_and(|items| items.len() == 1) {
            predicates
                .and_then(|items| items.first())
                .filter(|value| value.is_object())
        } else {
            None
        };
        let Some(predicate) = predicate else {
            errors.push(format!("{prefix}:independent_predicates_invalid"));
            continue;
        };
        if predicate.get("id").and_then(Value::as_str) != Some(format!("{row_id}/closure-evidence-exact-child-reference").as_str())
        {
            errors.push(format!("{prefix}:predicate_id_mismatch"));
        }
        if predicate.get("machine_checkable").and_then(Value::as_bool) != Some(true)
            || predicate.get("result_required").and_then(Value::as_bool) != Some(true)
        {
            errors.push(format!("{prefix}:predicate_requirement_mismatch"));
        }
        if predicate.get("evidence_form_status").and_then(Value::as_str)
            != Some("machine_target_shape_inferred_from_wi_b_schema_not_additional_original_contract_text")
        {
            errors.push(format!("{prefix}:predicate_evidence_form_mismatch"));
        }
        algebra_validate_extraction_plan_source(predicate.get("source"), "quote", prefix, &mut errors);
        let predicate_source_sha = predicate
            .get("source")
            .filter(|value| value.is_object())
            .and_then(|source| source.get("sha256"))
            .cloned()
            .unwrap_or(Value::Null);
        let normalized_predicate = json!({
            "predicate_id": predicate.get("id").cloned().unwrap_or(Value::Null),
            "proof_state": "not_proven",
            "machine_checkable": predicate.get("machine_checkable").cloned().unwrap_or(Value::Null),
            "predicate": predicate.get("predicate").cloned().unwrap_or(Value::Null),
            "source_sha256": predicate_source_sha,
            "result_required": predicate.get("result_required").cloned().unwrap_or(Value::Null),
            "evidence_form_status": predicate.get("evidence_form_status").cloned().unwrap_or(Value::Null),
        });
        let mut normalized = row.clone();
        if let Some(object) = normalized.as_object_mut() {
            object.insert("parent_id".to_owned(), json!(row_id));
            object.insert("parent_kind".to_owned(), json!(kind));
            object.insert("additional_predicates_unresolved".to_owned(), json!(true));
            object.insert(
                "unresolved_reason".to_owned(),
                row.get("additional_independent_predicates_status")
                    .cloned()
                    .unwrap_or(Value::Null),
            );
            object.insert("predicates".to_owned(), json!([normalized_predicate]));
        }
        entries.insert(row_id.to_owned(), normalized);
    }
    if seen != expected_ids {
        errors.push(format!("{prefix}:ledger_id_set_mismatch"));
    }
    let expected_counts = json!({
        "expected_parent_count": 35,
        "done_when_count": 12,
        "family_count": 23,
        "row_count": 35,
    });
    let kind_counts_ok = algebra_counts_match(&kind_counts, &[("done_when", 12), ("family", 23)]);
    if doc.get("counts") != Some(&expected_counts) || rows.len() != 35 || !kind_counts_ok {
        errors.push(format!("{prefix}:counts_mismatch"));
    }
    let expected_validation = json!({"counts_match": true, "unresolved_rows": unresolved_rows});
    if doc.get("validation") != Some(&expected_validation) {
        errors.push(format!("{prefix}:validation_invalid"));
    }
    (entries, errors)
}

fn algebra_validate_supplied_contract_entries(
    doc: &Value,
    name: &str,
    spec: &AlgebraExtractionSpec,
) -> (BTreeMap<String, Value>, Vec<String>) {
    let prefix = name;
    let mut errors = Vec::new();
    let mut entries = BTreeMap::new();
    if doc.get("format").and_then(Value::as_str) != Some(spec.consumer_format)
        || doc.get("v").and_then(Value::as_u64) != Some(1)
    {
        errors.push(format!("{prefix}:format"));
    }
    if doc.get("extraction_status").and_then(Value::as_str) != Some("validated_exact") {
        errors.push(format!("{prefix}:not_validated_exact"));
    }
    let rows: &[Value] = doc
        .get("entries")
        .and_then(Value::as_array)
        .map(Vec::as_slice)
        .unwrap_or(&[]);
    if doc.get("entries").and_then(Value::as_array).is_none() {
        errors.push(format!("{prefix}:entries_invalid"));
    }
    for row in rows {
        let row_id = row.get(spec.id_field).and_then(Value::as_str).unwrap_or("");
        if !row.is_object() || row_id.is_empty() {
            errors.push(format!("{prefix}:entry_invalid"));
            continue;
        }
        if entries.contains_key(row_id) {
            errors.push(format!("{prefix}:duplicate_entry"));
        }
        if name == "function_ref_dependency_map" {
            for field in ["member_ids", "mapped_obligation_ids"] {
                if let Some(value) = row.get(field) {
                    let valid = value.as_array().is_some_and(|items| {
                        !items.is_empty()
                            && items
                                .iter()
                                .all(|item| item.as_str().is_some_and(|text| !text.is_empty()))
                    });
                    if !valid {
                        errors.push(format!("{prefix}:empty_function_mapping"));
                    }
                }
            }
            let successor_valid = row
                .get("successor_mapping")
                .filter(|value| value.is_object())
                .and_then(|mapping| mapping.get("status"))
                .and_then(Value::as_str)
                == Some("validated_exact");
            if row.get("mapping_status").and_then(Value::as_str) == Some("validated_exact")
                && successor_valid
            {
                let mapped = row
                    .get("mapped_obligation_ids")
                    .or_else(|| row.get("member_ids"));
                if !mapped
                    .and_then(Value::as_array)
                    .is_some_and(|items| !items.is_empty())
                {
                    errors.push(format!("{prefix}:empty_function_mapping"));
                }
            }
        }
        entries.insert(row_id.to_owned(), row.clone());
    }
    (entries, errors)
}

fn algebra_normalize_contract_document(
    doc: Option<&Value>,
    name: &str,
    artifact_sha256: Option<String>,
    parse_error: bool,
) -> AlgebraContractArtifact {
    let spec = algebra_extraction_spec(name);
    let mut errors = Vec::new();
    let mut entries = BTreeMap::new();
    let mut extraction_envelope = false;
    let mut envelope_hash: Option<String> = None;
    let valid_doc = doc.filter(|value| value.is_object());
    if parse_error || valid_doc.is_none() {
        errors.push(format!("{name}:parse"));
    } else if let Some(document) = valid_doc {
        if document.get("format").and_then(Value::as_str) == Some(spec.consumer_format) {
            let (supplied_entries, supplied_errors) =
                algebra_validate_supplied_contract_entries(document, name, &spec);
            entries = supplied_entries;
            errors.extend(supplied_errors);
        } else if document.get("format").and_then(Value::as_str) == Some(spec.extraction_format) {
            extraction_envelope = true;
            let hash = artifact_sha256.unwrap_or_else(|| {
                let mut bytes = support::canonical_json_bytes(document);
                bytes.push(b'\n');
                support::sha256_hex(&bytes)
            });
            if hash != spec.sha256 {
                errors.push(format!("{name}:artifact_hash"));
            }
            envelope_hash = Some(hash);
            let (ledger, ledger_errors) = algebra_frozen_ledger_info();
            for error in ledger_errors {
                errors.push(format!("{name}:{error}"));
            }
            let (extracted_entries, extraction_errors) = match name {
                "branch_arm_obligations" => algebra_branch_extraction_entries(document, &ledger),
                "function_ref_dependency_map" => {
                    algebra_function_extraction_entries(document, &ledger)
                }
                _ => algebra_independent_extraction_entries(document, &ledger),
            };
            entries = extracted_entries;
            errors.extend(extraction_errors);
        } else {
            errors.push(format!("{name}:format"));
        }
    }
    let status = if errors.is_empty() {
        "validated_exact".to_owned()
    } else {
        "invalid".to_owned()
    };
    let ordered_entries: Vec<Value> = entries.values().cloned().collect();
    let mut normalized_document = json!({
        "format": spec.consumer_format,
        "v": 1,
        "extraction_status": status,
        "entries": ordered_entries,
    });
    if extraction_envelope {
        if let Some(object) = normalized_document.as_object_mut() {
            object.insert(
                "source_artifact".to_owned(),
                json!({
                    "format": spec.extraction_format,
                    "path": format!("v25/tests/fixtures/c2_contract/{}", spec.filename),
                    "sha256": envelope_hash,
                }),
            );
        }
    }
    AlgebraContractArtifact {
        status,
        entries,
        errors: algebra_unique_sorted(errors),
        normalized_document,
    }
}

fn algebra_contract_artifact_for(supplied: &Value, name: &str) -> AlgebraContractArtifact {
    let spec = algebra_extraction_spec(name);
    if let Some(doc) = supplied.get(name).filter(|value| !value.is_null()) {
        return algebra_normalize_contract_document(Some(doc), name, None, false);
    }
    let path = support::repo_root()
        .join("v25/tests/fixtures/c2_contract")
        .join(spec.filename);
    if !path.is_file() {
        return AlgebraContractArtifact::missing();
    }
    let raw = match fs::read(&path) {
        Ok(raw) => raw,
        Err(_) => return algebra_normalize_contract_document(None, name, None, true),
    };
    let artifact_sha256 = support::sha256_hex(&raw);
    match serde_json::from_slice::<Value>(&raw) {
        Ok(doc) => algebra_normalize_contract_document(Some(&doc), name, Some(artifact_sha256), false),
        Err(_) => algebra_normalize_contract_document(None, name, Some(artifact_sha256), true),
    }
}

fn algebra_contract_artifacts(vector: &Value) -> AlgebraContractArtifacts {
    let empty_object = json!({});
    let supplied = vector
        .get("contract_artifacts")
        .filter(|value| value.is_object())
        .unwrap_or(&empty_object);
    let mut artifacts: BTreeMap<String, AlgebraContractArtifact> = BTreeMap::new();
    for name in ALGEBRA_EXTRACTION_NAMES {
        artifacts.insert(name.to_owned(), algebra_contract_artifact_for(supplied, name));
    }
    AlgebraContractArtifacts {
        branch_arm_obligations: artifacts
            .remove("branch_arm_obligations")
            .expect("branch artifact"),
        function_ref_dependency_map: artifacts
            .remove("function_ref_dependency_map")
            .expect("function artifact"),
        independent_predicates: artifacts
            .remove("independent_predicates")
            .expect("predicate artifact"),
    }
}

#[derive(Clone, Debug)]
struct AlgebraSeedOutcome {
    run_id: Option<String>,
    tests: BTreeMap<String, Value>,
}

fn algebra_validate_test_outcomes(
    outcomes: &Value,
) -> (BTreeMap<String, AlgebraSeedOutcome>, Vec<String>) {
    let mut errors = Vec::new();
    let mut result = BTreeMap::new();
    if !outcomes.is_object() {
        errors.push("test_outcomes_not_object".to_owned());
    }
    for seed in ["seed0", "seed25"] {
        let row = outcomes.get(seed).cloned().unwrap_or(Value::Null);
        if !row.is_object() {
            errors.push(format!("test_outcomes_missing_{seed}"));
        }
        let run_id = row.get("run_id").and_then(Value::as_str).map(str::to_owned);
        if run_id.as_deref().unwrap_or("").is_empty() {
            errors.push(format!("test_outcomes_run_id_invalid_{seed}"));
        }
        let mut tests = BTreeMap::new();
        if let Some(rows) = row.get("tests").and_then(Value::as_object) {
            for (test_id, outcome) in rows {
                if test_id.is_empty() || !outcome.is_object() {
                    errors.push("test_outcome_invalid_shape".to_owned());
                }
                if outcome.get("status").and_then(Value::as_str) != Some("pass")
                    && outcome.get("status").and_then(Value::as_str) != Some("fail")
                {
                    errors.push("test_outcome_invalid_status".to_owned());
                }
                if let Some(artifact) = outcome.get("artifact_sha256") {
                    if !artifact.is_null() && !algebra_hex64(Some(artifact)) {
                        errors.push("test_outcome_invalid_artifact".to_owned());
                    }
                }
                tests.insert(test_id.clone(), outcome.clone());
            }
        } else {
            errors.push(format!("test_outcomes_tests_invalid_{seed}"));
        }
        result.insert(seed.to_owned(), AlgebraSeedOutcome { run_id, tests });
    }
    (result, algebra_unique_sorted(errors))
}

fn algebra_validate_mutation_witness(
    binding: &Value,
    candidate: &Value,
) -> (Vec<String>, Vec<String>) {
    let mut reasons = Vec::new();
    let mut hard = Vec::new();
    let Some(witness) = binding.get("mutation_witness") else {
        reasons.push("missing_mutation_witness".to_owned());
        return (reasons, hard);
    };
    if !witness.is_object() {
        reasons.push("missing_mutation_witness".to_owned());
        return (reasons, hard);
    }
    for field in [
        "mutation_id",
        "scratch_copy_hash",
        "mutated_site",
        "inversion",
        "command",
        "expected_result",
        "observed_result",
        "artifact_sha256",
    ] {
        if witness.get(field).is_none() {
            reasons.push("mutation_witness_fields_missing".to_owned());
            return (algebra_unique_sorted(reasons), hard);
        }
    }
    if !algebra_nonempty(witness.get("mutation_id")) {
        reasons.push("mutation_id_invalid".to_owned());
    }
    if !algebra_hex64(witness.get("scratch_copy_hash")) {
        reasons.push("mutation_scratch_hash_invalid".to_owned());
    } else if witness.get("scratch_copy_hash") == candidate.get("tree_digest") {
        hard.push("mutation_in_candidate".to_owned());
    }
    if !algebra_nonempty(witness.get("mutated_site")) {
        reasons.push("mutation_site_invalid".to_owned());
    }
    if witness.get("inversion").and_then(Value::as_bool) != Some(true) {
        reasons.push("mutation_not_inversion".to_owned());
    }
    if !algebra_nonempty(witness.get("command")) {
        reasons.push("mutation_command_invalid".to_owned());
    }
    if witness.get("expected_result").and_then(Value::as_str) != Some("fail") {
        reasons.push("mutation_expected_not_fail".to_owned());
    }
    match witness.get("observed_result").and_then(Value::as_str) {
        Some("pass") => reasons.push("vacuous_mutation".to_owned()),
        Some("fail") => {}
        _ => reasons.push("mutation_observed_not_fail".to_owned()),
    }
    if !algebra_hex64(witness.get("artifact_sha256")) {
        reasons.push("mutation_artifact_hash_invalid".to_owned());
    }
    (algebra_unique_sorted(reasons), algebra_unique_sorted(hard))
}

fn algebra_validate_typestate(
    binding: &Value,
    seed_outcomes: &BTreeMap<String, AlgebraSeedOutcome>,
) -> Vec<String> {
    let mut reasons = Vec::new();
    let Some(row) = binding.get("typestate") else {
        return vec!["typestate_conditions_missing".to_owned()];
    };
    let admission = row.get("original_rule_admission");
    if !admission.is_some_and(|value| {
        value.get("machine_extracted").and_then(Value::as_bool) == Some(true)
            && value.get("exact").and_then(Value::as_bool) == Some(true)
    }) {
        reasons.push("typestate_original_rule_admission_missing".to_owned());
    }
    if !row
        .get("compile_fail_fixture")
        .is_some_and(|value| algebra_hex64(value.get("sha256")))
    {
        reasons.push("typestate_compile_fixture_unpinned".to_owned());
    }
    let positive = row
        .get("positive_control_test_id")
        .and_then(Value::as_str)
        .unwrap_or("");
    if positive.is_empty() {
        reasons.push("typestate_positive_control_missing".to_owned());
    } else {
        for seed in ["seed0", "seed25"] {
            let passed = seed_outcomes
                .get(seed)
                .and_then(|outcome| outcome.tests.get(positive))
                .and_then(|outcome| outcome.get("status"))
                .and_then(Value::as_str)
                == Some("pass");
            if !passed {
                reasons.push("typestate_positive_control_not_passing".to_owned());
                break;
            }
        }
    }
    let Some(boundary) = row.get("runtime_boundary") else {
        reasons.push("typestate_runtime_boundary_missing".to_owned());
        return algebra_unique_sorted(reasons);
    };
    if boundary.get("reachable").and_then(Value::as_bool) != Some(false) {
        let rejection = boundary
            .get("rejection_test_id")
            .and_then(Value::as_str)
            .unwrap_or("");
        if rejection.is_empty() {
            reasons.push("typestate_runtime_rejection_missing".to_owned());
        } else {
            for seed in ["seed0", "seed25"] {
                let passed = seed_outcomes
                    .get(seed)
                    .and_then(|outcome| outcome.tests.get(rejection))
                    .and_then(|outcome| outcome.get("status"))
                    .and_then(Value::as_str)
                    == Some("pass");
                if !passed {
                    reasons.push("typestate_runtime_rejection_not_passing".to_owned());
                    break;
                }
            }
        }
    }
    algebra_unique_sorted(reasons)
}

#[derive(Clone, Debug)]
struct AlgebraBindingRecord {
    binding: Value,
    binding_id: String,
    obligation_id: String,
    kind: String,
    closure_kind: String,
}

fn algebra_validate_binding(
    binding: &Value,
    inventory_index: &BTreeMap<String, Value>,
    candidate: &Value,
    branch_arms: &AlgebraContractArtifact,
    seed_outcomes: &BTreeMap<String, AlgebraSeedOutcome>,
) -> (
    Option<AlgebraBindingRecord>,
    BTreeMap<String, bool>,
    Vec<String>,
    Vec<String>,
) {
    let mut reasons = Vec::new();
    let mut hard = Vec::new();
    let mut seed_valid = BTreeMap::from([("seed0".to_owned(), true), ("seed25".to_owned(), true)]);
    if !binding.is_object() {
        return (
            None,
            BTreeMap::from([("seed0".to_owned(), false), ("seed25".to_owned(), false)]),
            vec!["binding_not_object".to_owned()],
            hard,
        );
    }
    let binding_id = binding
        .get("binding_id")
        .and_then(Value::as_str)
        .unwrap_or("")
        .to_owned();
    let obligation_id = binding
        .get("obligation_id")
        .and_then(Value::as_str)
        .unwrap_or("")
        .to_owned();
    let kind = binding
        .get("kind")
        .and_then(Value::as_str)
        .unwrap_or("")
        .to_owned();
    if binding_id.is_empty() {
        reasons.push("binding_id_invalid".to_owned());
    }
    if obligation_id.is_empty() {
        reasons.push("obligation_id_invalid".to_owned());
    } else if algebra_id_has_wildcard(&obligation_id) || algebra_id_has_wildcard(&binding_id) {
        hard.push("wildcard_or_prefix_binding".to_owned());
    } else if !inventory_index.contains_key(&obligation_id) {
        hard.push("unknown_obligation_id".to_owned());
    } else if inventory_index
        .get(&obligation_id)
        .and_then(|row| row.get("kind"))
        .and_then(Value::as_str)
        != Some(kind.as_str())
    {
        reasons.push("binding_kind_mismatch".to_owned());
    }
    if kind != "case" && kind != "branch" {
        reasons.push("binding_leaf_kind_invalid".to_owned());
    }
    let closure_kind = binding
        .get("closure_kind")
        .and_then(Value::as_str)
        .unwrap_or("")
        .to_owned();
    let closure_kinds = [
        "behavioral",
        "typestate_successor",
        "typestate_compile_fail_unadmitted",
        "owner_ruling",
        "relocated",
        "derived_equivalence",
        "unbound",
        "invalid",
    ];
    if !closure_kinds.contains(&closure_kind.as_str()) {
        reasons.push("closure_kind_unknown".to_owned());
    } else if closure_kind != "behavioral" && closure_kind != "typestate_successor" {
        reasons.push("non_pass_closure_kind".to_owned());
    }
    if binding.get("candidate_hash") != candidate.get("manifest_hash") {
        hard.push("stale_candidate".to_owned());
    }
    let test_id = binding.get("test_id").and_then(Value::as_str).unwrap_or("");
    if test_id.is_empty() {
        reasons.push("test_id_empty".to_owned());
    }
    let mut required_tests = Vec::new();
    if let Some(rows) = binding.get("required_test_ids").and_then(Value::as_array) {
        if rows.is_empty() {
            reasons.push("required_test_ids_invalid".to_owned());
        }
        for row in rows {
            if let Some(text) = row.as_str().filter(|text| !text.is_empty()) {
                required_tests.push(text.to_owned());
            } else {
                reasons.push("required_test_ids_invalid".to_owned());
            }
        }
    } else {
        reasons.push("required_test_ids_invalid".to_owned());
    }
    if required_tests.len() != required_tests.iter().collect::<BTreeSet<_>>().len() {
        reasons.push("required_test_ids_duplicate".to_owned());
    }
    if !test_id.is_empty() && !required_tests.iter().any(|row| row == test_id) {
        reasons.push("primary_test_not_required".to_owned());
    }
    let run_ids_valid = binding
        .get("run_ids")
        .and_then(Value::as_object)
        .is_some_and(|rows| {
            rows.len() == 2 && rows.contains_key("seed0") && rows.contains_key("seed25")
        });
    if !run_ids_valid {
        reasons.push("run_ids_shape_invalid".to_owned());
    } else {
        for seed in ["seed0", "seed25"] {
            let actual = binding
                .get("run_ids")
                .and_then(|row| row.get(seed))
                .and_then(Value::as_str);
            let expected = seed_outcomes
                .get(seed)
                .and_then(|row| row.run_id.as_deref());
            if actual != expected {
                reasons.push(format!("run_id_mismatch_{seed}"));
                seed_valid.insert(seed.to_owned(), false);
            }
        }
    }
    for seed in ["seed0", "seed25"] {
        let tests = seed_outcomes.get(seed).map(|row| &row.tests);
        for required_test in &required_tests {
            let outcome = tests.and_then(|rows| rows.get(required_test));
            if outcome.is_none() {
                reasons.push("missing_same_run_outcome".to_owned());
                seed_valid.insert(seed.to_owned(), false);
                break;
            }
            if outcome
                .and_then(|row| row.get("status"))
                .and_then(Value::as_str)
                != Some("pass")
            {
                reasons.push(format!("required_test_failed_{seed}"));
                seed_valid.insert(seed.to_owned(), false);
                break;
            }
        }
    }
    if kind == "case" {
        let public_valid = binding.get("public_entry").is_some_and(|row| {
            matches!(
                row.get("kind").and_then(Value::as_str),
                Some("public_entry") | Some("permitted_boundary")
            )
        });
        if !public_valid {
            reasons.push("nonpublic_trigger".to_owned());
        }
    }
    let trigger_valid = binding.get("trigger").is_some_and(|row| {
        matches!(
            row.get("kind").and_then(Value::as_str),
            Some("public_entry") | Some("permitted_boundary")
        )
    });
    if !trigger_valid {
        reasons.push("nonpublic_trigger".to_owned());
    }
    if !binding
        .get("observable")
        .is_some_and(|row| row.get("discriminating").and_then(Value::as_bool) == Some(true))
    {
        reasons.push("no_discriminating_observable".to_owned());
    }
    if let Some(provenance) = binding.get("provenance") {
        let mut missing = false;
        for field in [
            "producer",
            "produced_at_run_id",
            "artifact_sha256",
            "candidate_hash",
            "topology_class",
        ] {
            if provenance.get(field).is_none() {
                missing = true;
            }
        }
        if missing {
            reasons.push("provenance_fields_missing".to_owned());
        }
        if provenance.get("candidate_hash") != candidate.get("manifest_hash") {
            hard.push("stale_candidate".to_owned());
        }
        if !algebra_hex64(provenance.get("artifact_sha256")) {
            reasons.push("provenance_artifact_invalid".to_owned());
        }
        if matches!(
            provenance.get("topology_class").and_then(Value::as_str),
            Some("compile_time_embedded")
                | Some("postrun_compile_time_binding")
                | Some("synthetic_authoritative")
        ) {
            hard.push("invalid_provenance".to_owned());
        }
    } else {
        reasons.push("provenance_missing".to_owned());
    }
    if !binding.get("artifact_refs").is_some_and(Value::is_array) {
        reasons.push("artifact_refs_invalid".to_owned());
    }
    if !binding
        .get("original_contract_ref")
        .is_some_and(|row| row.is_string() || row.is_object())
    {
        reasons.push("original_contract_ref_invalid".to_owned());
    }
    if kind == "branch" {
        if let Some(rust_site) = binding.get("rust_site") {
            for field in ["path", "symbol", "start_line", "end_line", "sha256"] {
                if rust_site.get(field).is_none() {
                    reasons.push("rust_site_fields_missing".to_owned());
                    break;
                }
            }
            let path = rust_site.get("path").and_then(Value::as_str).unwrap_or("");
            if path.is_empty()
                || candidate.get("file_hashes").and_then(|row| row.get(path))
                    != rust_site.get("sha256")
            {
                reasons.push("rust_site_not_in_candidate".to_owned());
            }
        } else {
            reasons.push("rust_site_missing".to_owned());
        }
        if let Some(original_arm) = binding.get("original_arm") {
            for field in [
                "file",
                "function",
                "line",
                "branch_type",
                "predicate_text_or_exact_semantic_paraphrase",
                "arm_direction",
                "successor_mapping_status",
            ] {
                if original_arm.get(field).is_none() {
                    reasons.push("original_arm_fields_missing".to_owned());
                    break;
                }
            }
            let extracted = branch_arms.entries.get(&obligation_id);
            if branch_arms.status != "validated_exact" || extracted.is_none() {
                reasons.push("branch_arm_extraction_missing".to_owned());
            } else if extracted.and_then(|row| row.get("arm_direction"))
                != original_arm.get("arm_direction")
            {
                reasons.push("branch_arm_direction_mismatch".to_owned());
            }
        } else {
            reasons.push("original_arm_missing".to_owned());
        }
        let (mutation_reasons, mutation_hard) =
            algebra_validate_mutation_witness(binding, candidate);
        reasons.extend(mutation_reasons);
        hard.extend(mutation_hard);
        if closure_kind == "typestate_successor" {
            reasons.extend(algebra_validate_typestate(binding, seed_outcomes));
        }
    }
    reasons = algebra_unique_sorted(reasons);
    hard = algebra_unique_sorted(hard);
    if !reasons.is_empty() || !hard.is_empty() {
        seed_valid.insert("seed0".to_owned(), false);
        seed_valid.insert("seed25".to_owned(), false);
    }
    (
        Some(AlgebraBindingRecord {
            binding: binding.clone(),
            binding_id: if binding_id.is_empty() {
                "<invalid>".to_owned()
            } else {
                binding_id
            },
            obligation_id: if obligation_id.is_empty() {
                "<invalid>".to_owned()
            } else {
                obligation_id
            },
            kind,
            closure_kind,
        }),
        seed_valid,
        reasons,
        hard,
    )
}

fn algebra_validate_proof_section(
    value: Option<&Value>,
    name: &str,
    candidate_hash: Option<&str>,
) -> (Value, Vec<String>) {
    let mut errors = Vec::new();
    let mut hard = Vec::new();
    let Some(doc) = value else {
        return (
            json!({"state":"not_proven","candidate_hash":candidate_hash,"inventory_sha256":null,"entry_count":0,"errors":["proof_document_missing"]}),
            hard,
        );
    };
    if !doc.is_object() {
        return (
            json!({"state":"not_proven","candidate_hash":candidate_hash,"inventory_sha256":null,"entry_count":0,"errors":["proof_document_missing"]}),
            hard,
        );
    }
    if doc.get("candidate_hash").and_then(Value::as_str) != candidate_hash {
        hard.push("proof_candidate_mismatch".to_owned());
    }
    let declared = doc.get("state").and_then(Value::as_str).unwrap_or("");
    if !matches!(declared, "not_proven" | "proven" | "violated") {
        hard.push("proof_state_unknown".to_owned());
    }
    let entries = doc
        .get("entries")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    if doc.get("entries").and_then(Value::as_array).is_none() {
        errors.push("proof_entries_invalid".to_owned());
    }
    let generation_inputs = doc
        .get("generation_inputs")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    if doc
        .get("generation_inputs")
        .and_then(Value::as_array)
        .is_none()
    {
        errors.push("proof_generation_inputs_invalid".to_owned());
    }
    let expected_inventory_sha =
        algebra_sha(&json!({"entries": entries, "generation_inputs": generation_inputs}));
    if doc.get("inventory_sha256").and_then(Value::as_str) != Some(expected_inventory_sha.as_str())
    {
        hard.push("proof_inventory_hash_mismatch".to_owned());
    }
    let unmatched_len = doc
        .get("scan_reconciliation")
        .and_then(|row| row.get("unmatched_scan_hits"))
        .and_then(Value::as_array)
        .map(Vec::len)
        .unwrap_or(0);
    if unmatched_len != 0 {
        if name == "external_io" {
            hard.push("external_io_scan_hit_uninventoried".to_owned());
        } else {
            hard.push("owner_isolation_scan_hit_uninventoried".to_owned());
        }
    }
    let mut derived = "proven";
    let mut cell_errors = Vec::new();
    if entries.is_empty() {
        derived = "not_proven";
        cell_errors.push("proof_inventory_empty".to_owned());
    }
    for entry in &entries {
        if !entry.is_object() {
            if derived != "violated" {
                derived = "not_proven";
            }
            cell_errors.push("proof_cell_invalid".to_owned());
            continue;
        }
        let entry_state = entry.get("state").and_then(Value::as_str).unwrap_or("");
        if entry_state == "violated"
            || entry.get("violation_observed").and_then(Value::as_bool) == Some(true)
        {
            derived = "violated";
            continue;
        }
        if entry_state != "proven" {
            if derived != "violated" {
                derived = "not_proven";
            }
            cell_errors.push("proof_cell_unbound".to_owned());
            continue;
        }
        let witness_kind = entry.get("witness_kind").and_then(Value::as_str);
        let witnesses = entry.get("witnesses");
        if witness_kind == Some("bare_boolean") || witnesses.and_then(Value::as_bool) == Some(false)
        {
            if derived != "violated" {
                derived = "not_proven";
            }
            cell_errors.push("proof_cell_unbound".to_owned());
        } else if witness_kind.unwrap_or("").is_empty() && !witnesses.is_some_and(Value::is_array) {
            if derived != "violated" {
                derived = "not_proven";
            }
            cell_errors.push("proof_cell_witness_missing".to_owned());
        }
    }
    if declared == "violated" || derived == "violated" {
        derived = "violated";
        hard.push(format!("{name}_violated"));
    } else if declared == "not_proven" || derived == "not_proven" {
        derived = "not_proven";
    }
    if declared == "proven" && derived != "proven" {
        errors.extend(cell_errors);
    } else if declared != derived {
        errors.push("proof_state_inconsistent".to_owned());
    }
    errors = algebra_unique_sorted(errors);
    (
        json!({
            "state": derived,
            "candidate_hash": candidate_hash,
            "inventory_sha256": doc.get("inventory_sha256").cloned().unwrap_or(Value::Null),
            "entry_count": entries.len(),
            "errors": errors,
        }),
        algebra_unique_sorted(hard),
    )
}

fn algebra_validate_graph(graph: &Value) -> (Value, Vec<String>) {
    crate::replacement_l3_receipt::validate_graph_legacy(graph)
}

fn algebra_validate_l3(
    value: &Value,
    candidate_hash: Option<&str>,
    projection_mode: bool,
) -> (Value, Vec<String>, bool) {
    crate::replacement_l3_receipt::validate_l3_legacy_vector(value, candidate_hash, projection_mode)
}

fn algebra_children_by_parent(
    entries: &[Value],
) -> (BTreeMap<String, Vec<String>>, BTreeMap<String, Vec<String>>) {
    let mut family_children = BTreeMap::<String, Vec<String>>::new();
    let mut done_children = BTreeMap::<String, Vec<String>>::new();
    for entry in entries {
        let kind = entry.get("kind").and_then(Value::as_str).unwrap_or("");
        let source = entry.get("source_ref").cloned().unwrap_or(Value::Null);
        if kind == "case" {
            if let Some(family) = source.get("family").and_then(Value::as_str) {
                family_children.entry(family.to_owned()).or_default().push(
                    entry
                        .get("id")
                        .and_then(Value::as_str)
                        .unwrap_or("")
                        .to_owned(),
                );
            }
            if let Some(done) = source.get("done_when").and_then(Value::as_str) {
                done_children.entry(done.to_owned()).or_default().push(
                    entry
                        .get("id")
                        .and_then(Value::as_str)
                        .unwrap_or("")
                        .to_owned(),
                );
            }
        } else if kind == "branch" {
            if let Some(rows) = source.get("family_ids").and_then(Value::as_array) {
                for family in rows.iter().filter_map(Value::as_str) {
                    family_children.entry(family.to_owned()).or_default().push(
                        entry
                            .get("id")
                            .and_then(Value::as_str)
                            .unwrap_or("")
                            .to_owned(),
                    );
                }
            }
            if let Some(rows) = source.get("done_when_ids").and_then(Value::as_array) {
                for done in rows.iter().filter_map(Value::as_str) {
                    done_children.entry(done.to_owned()).or_default().push(
                        entry
                            .get("id")
                            .and_then(Value::as_str)
                            .unwrap_or("")
                            .to_owned(),
                    );
                }
            }
        }
    }
    for rows in family_children
        .values_mut()
        .chain(done_children.values_mut())
    {
        rows.sort();
        rows.dedup();
    }
    (family_children, done_children)
}

fn algebra_member_closed(
    member_id: &str,
    closed_cases: &BTreeSet<String>,
    closed_branches: &BTreeSet<String>,
    index: &BTreeMap<String, Value>,
) -> bool {
    match index
        .get(member_id)
        .and_then(|row| row.get("kind"))
        .and_then(Value::as_str)
    {
        Some("case") => closed_cases.contains(member_id),
        Some("branch") => closed_branches.contains(member_id),
        _ => false,
    }
}

fn algebra_independent_predicates_proven(
    parent_id: &str,
    artifact: &AlgebraContractArtifact,
) -> (bool, Vec<String>) {
    if artifact.status != "validated_exact" {
        return (false, Vec::new());
    }
    let Some(row) = artifact.entries.get(parent_id) else {
        return (false, Vec::new());
    };
    let Some(predicates) = row.get("predicates").and_then(Value::as_array) else {
        return (false, Vec::new());
    };
    let mut refs = Vec::new();
    for predicate in predicates {
        let Some(predicate_id) = predicate
            .get("predicate_id")
            .and_then(Value::as_str)
            .filter(|text| !text.is_empty())
        else {
            return (false, refs);
        };
        refs.push(predicate_id.to_owned());
        if predicate.get("proof_state").and_then(Value::as_str) != Some("proven") {
            return (false, refs);
        }
    }
    (true, refs)
}

#[derive(Clone, Debug)]
struct AlgebraEvaluation {
    closed_ids: BTreeSet<String>,
    function_mapped: BTreeMap<String, Vec<String>>,
    parent_details: BTreeMap<String, (Vec<String>, Vec<String>)>,
}

fn algebra_evaluate_seed(
    seed: &str,
    inventory: &AlgebraInventoryInfo,
    binding_records: &[AlgebraBindingRecord],
    binding_seed_valid: &BTreeMap<String, BTreeMap<String, bool>>,
    contract: &AlgebraContractArtifacts,
) -> AlgebraEvaluation {
    let mut by_obligation = BTreeMap::new();
    for record in binding_records {
        by_obligation.insert(record.obligation_id.clone(), record);
    }
    let mut closed_cases = BTreeSet::new();
    let mut closed_branches = BTreeSet::new();
    for entry in &inventory.entries {
        let kind = entry.get("kind").and_then(Value::as_str).unwrap_or("");
        if kind != "case" && kind != "branch" {
            continue;
        }
        let id = entry.get("id").and_then(Value::as_str).unwrap_or("");
        let closed = by_obligation.get(id).is_some_and(|record| {
            (record.closure_kind == "behavioral" || record.closure_kind == "typestate_successor")
                && binding_seed_valid
                    .get(&record.binding_id)
                    .and_then(|seeds| seeds.get(seed))
                    .copied()
                    == Some(true)
        });
        if closed && kind == "case" {
            closed_cases.insert(id.to_owned());
        } else if closed {
            closed_branches.insert(id.to_owned());
        }
    }
    let (family_children, done_children) = algebra_children_by_parent(&inventory.entries);
    let mut closed_function_refs = BTreeSet::new();
    let mut function_mapped = BTreeMap::new();
    for entry in &inventory.entries {
        if entry.get("kind").and_then(Value::as_str) != Some("function_ref") {
            continue;
        }
        let id = entry.get("id").and_then(Value::as_str).unwrap_or("");
        let mut closed = false;
        let mut mapped = Vec::new();
        if contract.function_ref_dependency_map.status == "validated_exact" {
            if let Some(mapping) = contract.function_ref_dependency_map.entries.get(id) {
                let successor_valid = mapping
                    .get("successor_mapping")
                    .and_then(|row| row.get("status"))
                    .and_then(Value::as_str)
                    == Some("validated_exact");
                if mapping.get("mapping_status").and_then(Value::as_str) == Some("validated_exact")
                    && successor_valid
                {
                    let parent_kind = mapping
                        .get("parent_kind")
                        .and_then(Value::as_str)
                        .unwrap_or("");
                    let parent_id = mapping
                        .get("parent_id")
                        .and_then(Value::as_str)
                        .unwrap_or("");
                    let occurrence = entry
                        .get("source_ref")
                        .and_then(|row| row.get("occurrence"))
                        .cloned()
                        .unwrap_or(Value::Null);
                    let occurrence_parent_kind = occurrence
                        .get("parent_kind")
                        .and_then(Value::as_str)
                        .unwrap_or("");
                    let occurrence_parent_id = occurrence
                        .get("parent_id")
                        .and_then(Value::as_str)
                        .unwrap_or("");
                    if parent_kind == occurrence_parent_kind && parent_id == occurrence_parent_id {
                        if (parent_kind == "case" || parent_kind == "branch")
                            && mapping.get("dependency_rule").and_then(Value::as_str)
                                == Some("direct_parent")
                        {
                            closed = algebra_member_closed(
                                parent_id,
                                &closed_cases,
                                &closed_branches,
                                &inventory.index,
                            );
                            if closed {
                                mapped = vec![parent_id.to_owned()];
                            }
                        } else if parent_kind == "family" || parent_kind == "done_when" {
                            if let Some(rows) = mapping.get("member_ids").and_then(Value::as_array)
                            {
                                let member_ids = rows
                                    .iter()
                                    .filter_map(Value::as_str)
                                    .map(str::to_owned)
                                    .collect::<BTreeSet<_>>()
                                    .into_iter()
                                    .collect::<Vec<_>>();
                                if !member_ids.is_empty() && member_ids.len() == rows.len() {
                                    let states = member_ids
                                        .iter()
                                        .map(|row| {
                                            algebra_member_closed(
                                                row,
                                                &closed_cases,
                                                &closed_branches,
                                                &inventory.index,
                                            )
                                        })
                                        .collect::<Vec<_>>();
                                    match mapping.get("dependency_rule").and_then(Value::as_str) {
                                        Some("any_member") => {
                                            closed = states.iter().any(|row| *row)
                                        }
                                        Some("all_members") | Some("exact_subset") => {
                                            closed = states.iter().all(|row| *row)
                                        }
                                        _ => {}
                                    }
                                    if closed {
                                        mapped = member_ids
                                            .iter()
                                            .filter(|row| {
                                                algebra_member_closed(
                                                    row,
                                                    &closed_cases,
                                                    &closed_branches,
                                                    &inventory.index,
                                                )
                                            })
                                            .cloned()
                                            .collect();
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
        if closed {
            closed_function_refs.insert(id.to_owned());
        }
        function_mapped.insert(id.to_owned(), mapped);
    }
    let mut closed_parents = BTreeSet::new();
    let mut parent_details = BTreeMap::new();
    for entry in &inventory.entries {
        let kind = entry.get("kind").and_then(Value::as_str).unwrap_or("");
        if kind != "family" && kind != "done_when" {
            continue;
        }
        let id = entry.get("id").and_then(Value::as_str).unwrap_or("");
        let children = (if kind == "family" {
            &family_children
        } else {
            &done_children
        })
        .get(id)
        .cloned()
        .unwrap_or_default();
        let children_closed = !children.is_empty()
            && children.iter().all(|child| {
                algebra_member_closed(child, &closed_cases, &closed_branches, &inventory.index)
            });
        let (predicates_proven, proof_refs) =
            algebra_independent_predicates_proven(id, &contract.independent_predicates);
        let closed = children_closed && predicates_proven;
        if closed {
            closed_parents.insert(id.to_owned());
        }
        parent_details.insert(id.to_owned(), (children, proof_refs));
    }
    let mut closed_ids = closed_cases;
    closed_ids.extend(closed_branches);
    closed_ids.extend(closed_function_refs);
    closed_ids.extend(closed_parents);
    AlgebraEvaluation {
        closed_ids,
        function_mapped,
        parent_details,
    }
}

fn algebra_make_entries(
    inventory: &AlgebraInventoryInfo,
    evaluation: &AlgebraEvaluation,
    binding_records: &[AlgebraBindingRecord],
    historical_by_row: &BTreeMap<String, Vec<Value>>,
) -> Vec<Value> {
    let mut by_obligation = BTreeMap::new();
    for record in binding_records {
        by_obligation.insert(record.obligation_id.clone(), record);
    }
    let mut output = Vec::new();
    for base in &inventory.entries {
        let entry_id = base
            .get("id")
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_owned();
        let kind = base
            .get("kind")
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_owned();
        let closed = evaluation.closed_ids.contains(&entry_id);
        let record = by_obligation.get(&entry_id).copied();
        let mut closure_evidence = Value::Null;
        let mut mapped = Value::Null;
        let mut proof_refs = Vec::<String>::new();
        let mut test_id = Value::Null;
        let mut binding_id = Value::Null;
        let mut closure_kind = "unbound".to_owned();
        if closed && (kind == "case" || kind == "branch") {
            if let Some(record) = record {
                test_id = record
                    .binding
                    .get("test_id")
                    .cloned()
                    .unwrap_or(Value::Null);
                binding_id = json!(record.binding_id);
                closure_kind = record.closure_kind.clone();
                closure_evidence = json!([record.binding_id]);
            }
        } else if closed && (kind == "family" || kind == "done_when") {
            if let Some((children, refs)) = evaluation.parent_details.get(&entry_id) {
                closure_evidence = json!(children);
                proof_refs = refs.clone();
            }
            closure_kind = "rollup".to_owned();
        } else if closed && kind == "function_ref" {
            mapped = json!(
                evaluation
                    .function_mapped
                    .get(&entry_id)
                    .cloned()
                    .unwrap_or_default()
            );
            closure_kind = "rollup".to_owned();
        }
        let history_ids = historical_by_row
            .get(&entry_id)
            .cloned()
            .unwrap_or_default()
            .iter()
            .filter_map(|row| {
                row.get("disposition_id")
                    .and_then(Value::as_str)
                    .map(str::to_owned)
            })
            .collect::<Vec<_>>();
        output.push(json!({
            "id": entry_id,
            "kind": kind,
            "source_ref": base.get("source_ref").cloned().unwrap_or(Value::Null),
            "source_sha256": base.get("source_sha256").cloned().unwrap_or(Value::Null),
            "status": if closed { "CLOSED" } else { "UNBOUND" },
            "covered": closed,
            "test_id": if closed && (kind == "case" || kind == "branch") { test_id } else { Value::Null },
            "closure_kind": closure_kind,
            "binding_id": if closed && (kind == "case" || kind == "branch") { binding_id } else { Value::Null },
            "closure_evidence": closure_evidence,
            "mapped_obligation_ids": mapped,
            "historical_disposition_ids": history_ids,
            "proof_refs": proof_refs,
        }));
    }
    output
}

fn algebra_evaluate_vector(vector: &Value) -> Value {
    let mut hard_errors = Vec::new();
    if vector.get("format").and_then(Value::as_str) != Some("v25-c2-pass-algebra-vector")
        || vector.get("v").and_then(Value::as_u64) != Some(1)
    {
        hard_errors.push("vector_format".to_owned());
    }
    if vector.get("owner_signoff").is_some() || vector.get("signoff_input").is_some() {
        hard_errors.push("signoff_input_forbidden".to_owned());
    }
    let candidate = vector.get("candidate").cloned().unwrap_or(Value::Null);
    hard_errors.extend(algebra_validate_candidate(&candidate));
    let candidate_hash = candidate.get("manifest_hash").and_then(Value::as_str);
    let (inventory, inventory_errors) = algebra_validate_inventory(
        vector.get("inventory").unwrap_or(&Value::Null),
        vector.get("inventory_sha256").and_then(Value::as_str),
    );
    hard_errors.extend(inventory_errors);
    let (seed_outcomes, outcome_errors) =
        algebra_validate_test_outcomes(vector.get("test_outcomes").unwrap_or(&Value::Null));
    hard_errors.extend(outcome_errors);
    let contract = algebra_contract_artifacts(vector);
    let empty_bindings = Vec::new();
    let bindings = vector
        .get("bindings")
        .and_then(Value::as_array)
        .unwrap_or(&empty_bindings);
    if vector.get("bindings").and_then(Value::as_array).is_none() {
        hard_errors.push("bindings_invalid".to_owned());
    }
    let mut seen = BTreeSet::new();
    let mut duplicates = BTreeSet::new();
    for binding in bindings {
        if let Some(obligation) = binding.get("obligation_id").and_then(Value::as_str) {
            if !seen.insert(obligation.to_owned()) {
                duplicates.insert(obligation.to_owned());
            }
        }
    }
    if !duplicates.is_empty() {
        hard_errors.push("duplicate_active_binding".to_owned());
    }
    let mut binding_records = Vec::new();
    let mut binding_seed_valid = BTreeMap::<String, BTreeMap<String, bool>>::new();
    let mut invalid_binding_ids = BTreeSet::new();
    let mut invalid_reasons = Vec::new();
    let mut non_ordinary_counts = serde_json::Map::new();
    for kind in [
        "behavioral",
        "typestate_successor",
        "typestate_compile_fail_unadmitted",
        "owner_ruling",
        "relocated",
        "derived_equivalence",
        "unbound",
        "invalid",
    ] {
        non_ordinary_counts.insert(kind.to_owned(), json!(0));
    }
    for binding in bindings {
        let (record, mut seed_valid, reasons, binding_hard) = algebra_validate_binding(
            binding,
            &inventory.index,
            &candidate,
            &contract.branch_arm_obligations,
            &seed_outcomes,
        );
        let Some(record) = record else {
            invalid_reasons.extend(reasons);
            hard_errors.extend(binding_hard);
            continue;
        };
        if duplicates.contains(&record.obligation_id) {
            seed_valid.insert("seed0".to_owned(), false);
            seed_valid.insert("seed25".to_owned(), false);
        }
        if let Some(counter) = non_ordinary_counts.get_mut(&record.closure_kind) {
            if record.closure_kind != "behavioral" && record.closure_kind != "typestate_successor" {
                *counter = json!(counter.as_u64().unwrap_or(0) + 1);
            }
        }
        if !reasons.is_empty()
            || !binding_hard.is_empty()
            || duplicates.contains(&record.obligation_id)
        {
            invalid_binding_ids.insert(record.binding_id.clone());
        }
        invalid_reasons.extend(reasons);
        hard_errors.extend(binding_hard);
        binding_seed_valid.insert(record.binding_id.clone(), seed_valid);
        binding_records.push(record);
    }
    let empty_history = Vec::new();
    let historical_input = vector
        .get("historical_dispositions")
        .and_then(Value::as_array)
        .unwrap_or(&empty_history);
    let mut historical = Vec::new();
    let mut historical_by_row = BTreeMap::<String, Vec<Value>>::new();
    for (index, row) in historical_input.iter().enumerate() {
        if !row.is_object() {
            continue;
        }
        let mut clean = row.clone();
        let disposition_id = row
            .get("disposition_id")
            .and_then(Value::as_str)
            .filter(|text| !text.is_empty())
            .map(str::to_owned)
            .unwrap_or_else(|| format!("historical-{index}"));
        if let Some(object) = clean.as_object_mut() {
            object.insert("disposition_id".to_owned(), json!(disposition_id));
            object.insert("superseded_by_active_binding".to_owned(), json!(false));
        }
        if let Some(obligation) = row.get("obligation_id").and_then(Value::as_str) {
            historical_by_row
                .entry(obligation.to_owned())
                .or_default()
                .push(clean.clone());
        }
        historical.push(clean);
    }
    let mut seed_evaluations = BTreeMap::new();
    let mut seed_entries = BTreeMap::new();
    let mut seed_digests = BTreeMap::new();
    for seed in ["seed0", "seed25"] {
        let evaluation = algebra_evaluate_seed(
            seed,
            &inventory,
            &binding_records,
            &binding_seed_valid,
            &contract,
        );
        let entries = algebra_make_entries(
            &inventory,
            &evaluation,
            &binding_records,
            &historical_by_row,
        );
        let digest = support::sha256_hex(&support::canonical_json_bytes(&json!(entries)));
        seed_evaluations.insert(seed.to_owned(), evaluation);
        seed_entries.insert(seed.to_owned(), entries);
        seed_digests.insert(seed.to_owned(), digest);
    }
    let final_closed_ids = seed_evaluations["seed0"]
        .closed_ids
        .intersection(&seed_evaluations["seed25"].closed_ids)
        .cloned()
        .collect::<BTreeSet<_>>();
    let mut entries = Vec::new();
    let seed0_entries = seed_entries["seed0"].clone();
    for mut row in seed0_entries {
        let row_id = row
            .get("id")
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_owned();
        if !final_closed_ids.contains(&row_id) {
            if let Some(object) = row.as_object_mut() {
                object.insert("status".to_owned(), json!("UNBOUND"));
                object.insert("covered".to_owned(), json!(false));
                object.insert("test_id".to_owned(), Value::Null);
                object.insert("closure_kind".to_owned(), json!("unbound"));
                object.insert("binding_id".to_owned(), Value::Null);
                object.insert("closure_evidence".to_owned(), Value::Null);
                object.insert("mapped_obligation_ids".to_owned(), Value::Null);
                object.insert("proof_refs".to_owned(), json!([]));
            }
        }
        entries.push(row);
    }
    for disposition in &mut historical {
        let superseded = disposition
            .get("obligation_id")
            .and_then(Value::as_str)
            .is_some_and(|row| final_closed_ids.contains(row));
        if let Some(object) = disposition.as_object_mut() {
            object.insert("superseded_by_active_binding".to_owned(), json!(superseded));
        }
    }
    let mut counts = serde_json::Map::new();
    for kind in ["done_when", "family", "case", "branch", "function_ref"] {
        let total = inventory.counts.get(kind).copied().unwrap_or(0);
        let closed = entries
            .iter()
            .filter(|row| {
                row.get("kind").and_then(Value::as_str) == Some(kind)
                    && row.get("status").and_then(Value::as_str) == Some("CLOSED")
            })
            .count();
        counts.insert(kind.to_owned(), json!({"closed": closed, "total": total}));
    }
    let closed_count = entries
        .iter()
        .filter(|row| row.get("status").and_then(Value::as_str) == Some("CLOSED"))
        .count();
    let status_counts = json!({"CLOSED": closed_count, "UNBOUND": entries.len() - closed_count});
    let seed0_bytes = support::canonical_json_bytes(&json!(seed_entries["seed0"]));
    let seed25_bytes = support::canonical_json_bytes(&json!(seed_entries["seed25"]));
    let seeds_equal = seed0_bytes == seed25_bytes;
    let proof_sections = vector
        .get("proof_sections")
        .cloned()
        .unwrap_or_else(|| json!({}));
    let (owner_proof, owner_hard) = algebra_validate_proof_section(
        proof_sections.get("owner_isolation"),
        "owner_isolation",
        candidate_hash,
    );
    let (extio_proof, extio_hard) = algebra_validate_proof_section(
        proof_sections.get("external_io"),
        "external_io",
        candidate_hash,
    );
    hard_errors.extend(owner_hard);
    hard_errors.extend(extio_hard);
    let l3_input = vector.get("l3").cloned().unwrap_or(Value::Null);
    let projection_mode = l3_input.get("projection").and_then(Value::as_bool) == Some(true);
    let (mut l3, l3_hard, projection_receipt_valid) =
        algebra_validate_l3(&l3_input, candidate_hash, projection_mode);
    hard_errors.extend(l3_hard);
    let (graph, graph_hard) =
        algebra_validate_graph(vector.get("evidence_graph").unwrap_or(&Value::Null));
    hard_errors.extend(graph_hard);
    hard_errors = algebra_unique_sorted(hard_errors);
    invalid_reasons = algebra_unique_sorted(invalid_reasons);
    let invalid_binding_ids_sorted = invalid_binding_ids.iter().cloned().collect::<Vec<_>>();
    let open_ids = entries
        .iter()
        .filter(|row| row.get("status").and_then(Value::as_str) != Some("CLOSED"))
        .filter_map(|row| row.get("id").and_then(Value::as_str).map(str::to_owned))
        .collect::<Vec<_>>();
    let all_closed = open_ids.is_empty() && !entries.is_empty();
    let mut structural_ids = historical_by_row.keys().cloned().collect::<BTreeSet<_>>();
    structural_ids.extend(binding_records.iter().map(|row| row.obligation_id.clone()));
    let structural_leaf_coverage = entries
        .iter()
        .filter(|row| {
            matches!(
                row.get("kind").and_then(Value::as_str),
                Some("case") | Some("branch")
            )
        })
        .all(|row| {
            row.get("id")
                .and_then(Value::as_str)
                .is_some_and(|id| structural_ids.contains(id))
        });
    let owner_historical_rows = historical.iter().any(|row| {
        matches!(
            row.get("disposition_kind").and_then(Value::as_str),
            Some("owner_ruling") | Some("owner_residual")
        ) || matches!(
            row.get("original_outcome").and_then(Value::as_str),
            Some("covered")
                | Some("reclassified")
                | Some("waived")
                | Some("relocated_closed")
                | Some("covered_merged_spine_closed")
                | Some("reclassified_typelevel_closed")
        )
    });
    let owner_state = owner_proof
        .get("state")
        .and_then(Value::as_str)
        .unwrap_or("not_proven");
    let extio_state = extio_proof
        .get("state")
        .and_then(Value::as_str)
        .unwrap_or("not_proven");
    let proofs_proven = owner_state == "proven" && extio_state == "proven";
    let receipt_valid = l3.get("receipt_valid").and_then(Value::as_bool) == Some(true);
    let handoffs_discharged = receipt_valid
        && l3
            .get("handoffs")
            .and_then(Value::as_object)
            .is_some_and(|rows| rows.values().all(|row| row.as_str() == Some("discharged")));
    let projection_pass = projection_receipt_valid
        && all_closed
        && proofs_proven
        && seeds_equal
        && hard_errors.is_empty()
        && invalid_reasons.is_empty();
    if let Some(object) = l3.as_object_mut() {
        object.insert("projection_pass".to_owned(), json!(projection_pass));
    }
    let (result_state, error_code) = if !hard_errors.is_empty() {
        ("invalid_evidence", Some(hard_errors[0].clone()))
    } else if !invalid_reasons.is_empty() {
        ("invalid_evidence", Some(invalid_reasons[0].clone()))
    } else if owner_state == "violated" || extio_state == "violated" {
        ("invalid_evidence", Some("proof_violated".to_owned()))
    } else if !all_closed {
        if structural_leaf_coverage && owner_historical_rows && closed_count == 0 {
            ("complete_with_owner_rulings_diagnostic_only", None)
        } else {
            ("incomplete_open", None)
        }
    } else if !proofs_proven {
        ("incomplete_open", Some("proof_not_proven".to_owned()))
    } else if !handoffs_discharged {
        ("incomplete_open", Some("l3_handoffs_open".to_owned()))
    } else if !seeds_equal {
        ("incomplete_open", Some("seed_byte_drift".to_owned()))
    } else {
        ("pass", None)
    };
    let rebind_required = historical_by_row
        .keys()
        .filter(|row| !final_closed_ids.contains(*row))
        .cloned()
        .collect::<Vec<_>>();
    json!({
        "format": "v25-c2-pass-algebra-result",
        "v": 2,
        "vector_id": vector.get("vector_id").cloned().unwrap_or(Value::Null),
        "baseline_ledger_sha256": inventory.sha256,
        "candidate_hash": candidate_hash,
        "closure_algorithm_version": "schema-v2-foundation-1",
        "entries": entries,
        "counts": counts,
        "status_counts": status_counts,
        "non_ordinary_counts": non_ordinary_counts,
        "historical_dispositions": historical,
        "extraction": {
            "branch_arm_obligations": contract.branch_arm_obligations.status,
            "function_ref_dependency_map": contract.function_ref_dependency_map.status,
            "independent_predicates": contract.independent_predicates.status,
        },
        "owner_isolation": owner_proof,
        "external_io": extio_proof,
        "l3": l3,
        "evidence_graph": graph,
        "seeds": {
            "seed0_closure_sha256": seed_digests["seed0"],
            "seed25_closure_sha256": seed_digests["seed25"],
            "byte_equal": seeds_equal,
        },
        "result": {
            "state": result_state,
            "acceptance": result_state == "pass",
            "error_code": error_code,
            "open_ids": open_ids,
            "invalid_binding_ids": invalid_binding_ids_sorted,
            "rebind_required": rebind_required,
        },
    })
}

#[test]
fn c2_algebra_golden_vector_corpus() {
    let dir = support::repo_root().join("v25/tests/fixtures/c2_algebra");
    let mut paths = fs::read_dir(&dir)
        .expect("c2 algebra fixture dir")
        .map(|entry| entry.expect("c2 algebra fixture entry").path())
        .filter(|path| {
            path.file_name()
                .and_then(|name| name.to_str())
                .is_some_and(|name| name.starts_with("GV-") && name.ends_with(".json"))
        })
        .collect::<Vec<_>>();
    paths.sort();
    assert_eq!(paths.len(), 53, "c2 algebra golden vector count");
    let mut failures = Vec::new();
    for path in paths {
        let raw = fs::read(&path).expect("c2 algebra fixture read");
        let vector: Value = serde_json::from_slice(&raw).expect("c2 algebra fixture json");
        let result = algebra_evaluate_vector(&vector);
        let canonical = support::canonical_json_bytes(&result);
        let actual = support::sha256_hex(&canonical);
        let pinned = vector
            .get("canonical_result_sha256")
            .and_then(Value::as_str)
            .unwrap_or("<missing-pin>");
        if actual != pinned {
            failures.push(format!(
                "{}: pinned={} actual={}",
                path.file_name()
                    .and_then(|name| name.to_str())
                    .unwrap_or("<nonutf8>"),
                pinned,
                actual
            ));
        }
    }
    assert!(
        failures.is_empty(),
        "c2 algebra vector parity failures: {failures:?}"
    );
}

const C2_EXTRACTION_NORMALIZED_SHA256_BRANCH: &str =
    "2d53a62597a2279e0ddeed60345d1991f61b32c0574e3638838126ea76210fa4";
const C2_EXTRACTION_NORMALIZED_SHA256_FUNCTION: &str =
    "e24dea98bd0974d54f2ecdfbe0595711518e060fbd718780f439a7c6f00c863b";
const C2_EXTRACTION_NORMALIZED_SHA256_PREDICATES: &str =
    "c27248f41b955ee719ec350bc43f8451a32cfedffa9123d46bcdc00aab5793dc";

fn c2_extraction_normalized_pin(name: &str) -> &'static str {
    match name {
        "branch_arm_obligations" => C2_EXTRACTION_NORMALIZED_SHA256_BRANCH,
        "function_ref_dependency_map" => C2_EXTRACTION_NORMALIZED_SHA256_FUNCTION,
        _ => C2_EXTRACTION_NORMALIZED_SHA256_PREDICATES,
    }
}

fn c2_extraction_expected_entry_count(name: &str) -> usize {
    match name {
        "branch_arm_obligations" => 516,
        "function_ref_dependency_map" => 4488,
        _ => 35,
    }
}

fn c2_extraction_probe(
    name: &str,
    artifact_sha256: Option<String>,
    mutate: impl FnOnce(&mut Value),
) -> AlgebraContractArtifact {
    let spec = algebra_extraction_spec(name);
    let path = support::repo_root()
        .join("v25/tests/fixtures/c2_contract")
        .join(spec.filename);
    let raw = fs::read(&path).expect("c2 extraction fixture read");
    let mut doc: Value = serde_json::from_slice(&raw).expect("c2 extraction fixture json");
    mutate(&mut doc);
    algebra_normalize_contract_document(Some(&doc), name, artifact_sha256, false)
}

fn c2_extraction_probe_row(
    probe: &str,
    artifact: &str,
    outcome: &AlgebraContractArtifact,
) -> Value {
    json!({
        "probe": probe,
        "artifact": artifact,
        "status": outcome.status,
        "errors": outcome.errors,
        "entry_count": outcome.entries.len(),
    })
}

fn c2_extraction_closure_invariance_vector() -> Value {
    let path = support::repo_root().join("v25/tests/fixtures/c2_spine/obligation_ledger.json");
    let raw = fs::read(&path).expect("c2 frozen ledger read");
    let ledger: Value = serde_json::from_slice(&raw).expect("c2 frozen ledger json");
    let inventory_sha256 = algebra_sha(&ledger);
    json!({
        "format": "v25-c2-pass-algebra-vector",
        "v": 1,
        "vector_id": "extraction-closure-invariance",
        "candidate": {},
        "inventory": ledger,
        "inventory_sha256": inventory_sha256,
        "test_outcomes": {
            "seed0": {"run_id": "invariance-seed0", "tests": {}},
            "seed25": {"run_id": "invariance-seed25", "tests": {}},
        },
        "bindings": [],
    })
}

#[test]
fn c2_schema_v2_extraction() {
    // 1. The three pinned extraction artifacts hash exactly at the byte level.
    for name in ALGEBRA_EXTRACTION_NAMES {
        let spec = algebra_extraction_spec(name);
        let path = support::repo_root()
            .join("v25/tests/fixtures/c2_contract")
            .join(spec.filename);
        let raw = fs::read(&path).expect("c2 extraction fixture bytes");
        assert_eq!(
            support::sha256_hex(&raw),
            spec.sha256,
            "c2 extraction artifact byte hash mismatch for {name}"
        );
    }

    // 2. Positive validation through the repo-fixture fallback: no vector input,
    //    so all three raw extraction envelopes must validate exact.
    let artifacts = algebra_contract_artifacts(&json!({}));
    let by_name = [
        ("branch_arm_obligations", &artifacts.branch_arm_obligations),
        (
            "function_ref_dependency_map",
            &artifacts.function_ref_dependency_map,
        ),
        ("independent_predicates", &artifacts.independent_predicates),
    ];
    for (name, artifact) in &by_name {
        assert_eq!(
            artifact.status, "validated_exact",
            "c2 extraction status for {name}: errors {:?}",
            artifact.errors
        );
        assert!(
            artifact.errors.is_empty(),
            "c2 extraction errors for {name}: {:?}",
            artifact.errors
        );
        assert_eq!(
            artifact.entries.len(),
            c2_extraction_expected_entry_count(name),
            "c2 extraction entry count for {name}"
        );
        // 3. Byte-identical normalized consumer document pins (shared with Python).
        let normalized_sha =
            support::sha256_hex(&support::canonical_json_bytes(&artifact.normalized_document));
        assert_eq!(
            normalized_sha,
            c2_extraction_normalized_pin(name),
            "c2 extraction normalized document bytes diverge for {name}"
        );
        let source_artifact = artifact
            .normalized_document
            .get("source_artifact")
            .expect("extraction envelope source artifact");
        let spec = algebra_extraction_spec(name);
        assert_eq!(
            source_artifact.get("sha256").and_then(Value::as_str),
            Some(spec.sha256),
            "c2 extraction source artifact hash for {name}"
        );
        assert_eq!(
            source_artifact.get("format").and_then(Value::as_str),
            Some(spec.extraction_format),
            "c2 extraction source artifact format for {name}"
        );
    }

    // 4. Unresolved states are preserved, never collapsed into exactness.
    let branch_entries: Vec<&Value> = artifacts
        .branch_arm_obligations
        .normalized_document
        .get("entries")
        .and_then(Value::as_array)
        .expect("branch normalized entries")
        .iter()
        .collect();
    let both_directions = branch_entries
        .iter()
        .filter(|row| row.get("arm_direction").and_then(Value::as_str) == Some("both_directions"))
        .count();
    let successor = branch_entries
        .iter()
        .filter(|row| row.get("arm_direction").and_then(Value::as_str) == Some("successor_predicate"))
        .count();
    let unresolved_true = branch_entries
        .iter()
        .filter(|row| row.get("direction_unresolved").and_then(Value::as_bool) == Some(true))
        .count();
    assert_eq!(both_directions, 247, "c2 extraction both_directions rows");
    assert_eq!(successor, 269, "c2 extraction successor_predicate rows");
    assert_eq!(unresolved_true, 247, "c2 extraction direction_unresolved rows");
    for row in &branch_entries {
        let conservative = row.get("direction_unresolved").and_then(Value::as_bool) == Some(true);
        let reason_present = row
            .get("unresolved_reason")
            .and_then(Value::as_str)
            .is_some_and(|text| !text.is_empty());
        assert_eq!(
            conservative, reason_present,
            "c2 extraction unresolved reason preservation for {:?}",
            row.get("obligation_id")
        );
        assert!(
            algebra_hex64(row.get("source_sha256")),
            "c2 extraction source hash carried for {:?}",
            row.get("obligation_id")
        );
        assert_eq!(
            row.get("id"),
            row.get("obligation_id"),
            "c2 extraction exact obligation id join"
        );
    }
    let function_entries: Vec<&Value> = artifacts
        .function_ref_dependency_map
        .normalized_document
        .get("entries")
        .and_then(Value::as_array)
        .expect("function normalized entries")
        .iter()
        .collect();
    assert_eq!(function_entries.len(), 4488, "c2 extraction function rows");
    for row in &function_entries {
        assert_eq!(
            row.get("mapping_status").and_then(Value::as_str),
            Some("unresolved_successor_mapping_absent"),
            "c2 extraction function mapping stays unresolved"
        );
        assert_eq!(
            row.get("dependency_rule").and_then(Value::as_str),
            Some("unresolved_occurrence_semantics"),
            "c2 extraction function dependency rule stays unresolved"
        );
        assert!(
            row.get("successor_mapping").is_some_and(Value::is_null),
            "c2 extraction function successor mapping never invented"
        );
        assert!(
            row.get("mapped_obligation_ids").is_some_and(Value::is_null),
            "c2 extraction function mapping never empty-closed"
        );
        assert_eq!(
            row.get("current_any_one_closed_member_rollup_admissible").and_then(Value::as_bool),
            Some(false),
            "c2 extraction any-one-closed rollup inadmissible"
        );
        assert_eq!(
            row.get("minimum_nonempty_mapping_required").and_then(Value::as_bool),
            Some(true),
            "c2 extraction nonempty mapping required"
        );
        assert_eq!(
            row.get("unresolved_reasons").and_then(Value::as_array).map(Vec::len),
            Some(2),
            "c2 extraction function unresolved reasons preserved"
        );
    }
    let predicate_entries: Vec<&Value> = artifacts
        .independent_predicates
        .normalized_document
        .get("entries")
        .and_then(Value::as_array)
        .expect("predicate normalized entries")
        .iter()
        .collect();
    assert_eq!(predicate_entries.len(), 35, "c2 extraction parent rows");
    for row in &predicate_entries {
        assert_eq!(
            row.get("additional_predicates_unresolved").and_then(Value::as_bool),
            Some(true),
            "c2 extraction additional predicates stay unresolved"
        );
        let predicates = row
            .get("predicates")
            .and_then(Value::as_array)
            .expect("parent predicates");
        assert_eq!(predicates.len(), 1, "c2 extraction parent predicate count");
        assert_eq!(
            predicates[0].get("proof_state").and_then(Value::as_str),
            Some("not_proven"),
            "c2 extraction predicate never auto-proven"
        );
    }

    // 5. Closure invariance: extraction artifacts present and validated, but no
    //    row closes merely because the artifacts exist.
    let vector = c2_extraction_closure_invariance_vector();
    let result = algebra_evaluate_vector(&vector);
    let extraction = result.get("extraction").cloned().unwrap_or(Value::Null);
    for name in ALGEBRA_EXTRACTION_NAMES {
        assert_eq!(
            extraction.get(name).and_then(Value::as_str),
            Some("validated_exact"),
            "c2 extraction invariance artifact status for {name}"
        );
    }
    let counts = result.get("counts").cloned().unwrap_or(Value::Null);
    for kind in ["done_when", "family", "case", "branch", "function_ref"] {
        assert_eq!(
            counts
                .get(kind)
                .and_then(|row| row.get("closed"))
                .and_then(Value::as_u64),
            Some(0),
            "c2 extraction invariance closed count for {kind}"
        );
    }
    let status_counts = result.get("status_counts").cloned().unwrap_or(Value::Null);
    assert_eq!(
        status_counts.get("CLOSED").and_then(Value::as_u64),
        Some(0),
        "c2 extraction invariance CLOSED count"
    );
    assert_eq!(
        status_counts.get("UNBOUND").and_then(Value::as_u64),
        Some(5837),
        "c2 extraction invariance UNBOUND count"
    );

    // 6. Fail-closed negative probes over in-memory fixture mutations.
    let zero_hash = "0".repeat(64);
    let mut probe_rows = Vec::new();
    let wrong_hash = c2_extraction_probe("branch_arm_obligations", Some(zero_hash), |_| {});
    probe_rows.push(("wrong_hash", "branch_arm_obligations", wrong_hash));
    let duplicate = c2_extraction_probe("branch_arm_obligations", None, |doc| {
        if let Some(rows) = doc.get_mut("rows").and_then(Value::as_array_mut) {
            let first = rows[0].clone();
            rows.push(first);
        }
    });
    probe_rows.push(("duplicate_id", "branch_arm_obligations", duplicate));
    let unknown = c2_extraction_probe("branch_arm_obligations", None, |doc| {
        if let Some(rows) = doc.get_mut("rows").and_then(Value::as_array_mut) {
            if let Some(object) = rows[0].as_object_mut() {
                object.insert(
                    "id".to_owned(),
                    json!("ORIGINAL:v24/host/worker.py:no_such_function:1:If"),
                );
            }
        }
    });
    probe_rows.push(("unknown_id", "branch_arm_obligations", unknown));
    let missing_hash = c2_extraction_probe("branch_arm_obligations", None, |doc| {
        if let Some(rows) = doc.get_mut("rows").and_then(Value::as_array_mut) {
            if let Some(source) = rows[0]
                .get_mut("source")
                .and_then(Value::as_object_mut)
            {
                source.remove("inventory_sha256");
            }
        }
    });
    probe_rows.push(("missing_source_hash", "branch_arm_obligations", missing_hash));
    let empty_mapping = c2_extraction_probe("function_ref_dependency_map", None, |doc| {
        if let Some(rows) = doc.get_mut("rows").and_then(Value::as_array_mut) {
            if let Some(object) = rows[0].as_object_mut() {
                object.insert("member_ids".to_owned(), json!([]));
            }
        }
    });
    probe_rows.push(("empty_function_mapping", "function_ref_dependency_map", empty_mapping));
    let collapsed = c2_extraction_probe("branch_arm_obligations", None, |doc| {
        if let Some(rows) = doc.get_mut("rows").and_then(Value::as_array_mut) {
            for row in rows.iter_mut() {
                let is_if = row
                    .get("source")
                    .and_then(|source| source.get("branch_type"))
                    .and_then(Value::as_str)
                    == Some("If");
                if is_if {
                    if let Some(obligation) = row
                        .get_mut("extraction")
                        .and_then(|extraction| extraction.get_mut("obligation_extraction"))
                        .and_then(Value::as_object_mut)
                    {
                        obligation.insert("arm_direction".to_owned(), json!("taken_only"));
                    }
                    break;
                }
            }
        }
    });
    probe_rows.push(("if_direction_collapsed", "branch_arm_obligations", collapsed));
    let counts_probe = c2_extraction_probe("branch_arm_obligations", None, |doc| {
        if let Some(counts) = doc.get_mut("counts").and_then(Value::as_object_mut) {
            counts.insert("row_count".to_owned(), json!(515));
        }
    });
    probe_rows.push(("counts_mismatch", "branch_arm_obligations", counts_probe));
    let validation_probe = c2_extraction_probe("branch_arm_obligations", None, |doc| {
        if let Some(validation) = doc.get_mut("validation").and_then(Value::as_object_mut) {
            validation.insert("counts_match".to_owned(), json!(false));
        }
    });
    probe_rows.push(("validation_invalid", "branch_arm_obligations", validation_probe));
    let extraction_status_probe = c2_extraction_probe("branch_arm_obligations", None, |doc| {
        if let Some(extraction) = doc
            .get_mut("rows")
            .and_then(Value::as_array_mut)
            .and_then(|rows| rows.first_mut())
            .and_then(|row| row.get_mut("extraction"))
            .and_then(Value::as_object_mut)
        {
            extraction.insert("status".to_owned(), json!("guessed"));
        }
    });
    probe_rows.push(("extraction_not_exact", "branch_arm_obligations", extraction_status_probe));
    let if_successor_probe = c2_extraction_probe("branch_arm_obligations", None, |doc| {
        if let Some(rows) = doc.get_mut("rows").and_then(Value::as_array_mut) {
            for row in rows.iter_mut() {
                let is_if = row
                    .get("source")
                    .and_then(|source| source.get("branch_type"))
                    .and_then(Value::as_str)
                    == Some("If");
                if is_if {
                    if let Some(obligation) = row
                        .get_mut("extraction")
                        .and_then(|extraction| extraction.get_mut("obligation_extraction"))
                        .and_then(Value::as_object_mut)
                    {
                        obligation.insert(
                            "successor_predicate".to_owned(),
                            json!("invented successor predicate"),
                        );
                    }
                    break;
                }
            }
        }
    });
    probe_rows.push(("if_successor_predicate_present", "branch_arm_obligations", if_successor_probe));
    let successor_direction_probe = c2_extraction_probe("branch_arm_obligations", None, |doc| {
        if let Some(obligation) = doc
            .get_mut("rows")
            .and_then(Value::as_array_mut)
            .and_then(|rows| rows.first_mut())
            .and_then(|row| row.get_mut("extraction"))
            .and_then(|extraction| extraction.get_mut("obligation_extraction"))
            .and_then(Value::as_object_mut)
        {
            obligation.insert("arm_direction".to_owned(), json!("both_directions"));
        }
    });
    probe_rows.push(("successor_direction_invalid", "branch_arm_obligations", successor_direction_probe));
    let missing_row_probe = c2_extraction_probe("branch_arm_obligations", None, |doc| {
        if let Some(rows) = doc.get_mut("rows").and_then(Value::as_array_mut) {
            if !rows.is_empty() {
                rows.remove(0);
            }
        }
    });
    probe_rows.push(("missing_row", "branch_arm_obligations", missing_row_probe));
    let line_text_probe = c2_extraction_probe("branch_arm_obligations", None, |doc| {
        if let Some(source) = doc
            .get_mut("rows")
            .and_then(Value::as_array_mut)
            .and_then(|rows| rows.first_mut())
            .and_then(|row| row.get_mut("source"))
            .and_then(Value::as_object_mut)
        {
            source.insert("exact_line_text".to_owned(), json!("corrupted line text"));
        }
    });
    probe_rows.push(("source_line_mismatch", "branch_arm_obligations", line_text_probe));
    let wi_a_probe = c2_extraction_probe("branch_arm_obligations", None, |doc| {
        if let Some(object) = doc
            .get_mut("rows")
            .and_then(Value::as_array_mut)
            .and_then(|rows| rows.first_mut())
            .and_then(Value::as_object_mut)
        {
            object.insert("wi_a_open_row".to_owned(), json!("yes"));
        }
    });
    probe_rows.push(("wi_a_open_row_invalid", "branch_arm_obligations", wi_a_probe));
    let parent_probe = c2_extraction_probe("function_ref_dependency_map", None, |doc| {
        if let Some(parent) = doc
            .get_mut("rows")
            .and_then(Value::as_array_mut)
            .and_then(|rows| rows.first_mut())
            .and_then(|row| row.get_mut("parent"))
            .and_then(Value::as_object_mut)
        {
            parent.insert("id".to_owned(), json!("CORRUPTED-PARENT"));
        }
    });
    probe_rows.push(("parent_reference_mismatch", "function_ref_dependency_map", parent_probe));
    let dependency_probe = c2_extraction_probe("function_ref_dependency_map", None, |doc| {
        if let Some(dependency) = doc
            .get_mut("rows")
            .and_then(Value::as_array_mut)
            .and_then(|rows| rows.first_mut())
            .and_then(|row| row.get_mut("dependency_extraction"))
            .and_then(Value::as_object_mut)
        {
            dependency.insert("minimum_nonempty_mapping_required".to_owned(), json!(false));
        }
    });
    probe_rows.push(("dependency_extraction_mismatch", "function_ref_dependency_map", dependency_probe));
    let unknown_function_probe = c2_extraction_probe("function_ref_dependency_map", None, |doc| {
        if let Some(object) = doc
            .get_mut("rows")
            .and_then(Value::as_array_mut)
            .and_then(|rows| rows.first_mut())
            .and_then(Value::as_object_mut)
        {
            object.insert("id".to_owned(), json!("FR/no_such_parent/0"));
        }
    });
    probe_rows.push(("unknown_function_id", "function_ref_dependency_map", unknown_function_probe));
    let interpretation_probe = c2_extraction_probe("function_ref_dependency_map", None, |doc| {
        if let Some(interpretation) = doc
            .get_mut("exact_machine_interpretation")
            .and_then(Value::as_object_mut)
        {
            interpretation.insert("certain".to_owned(), json!([]));
        }
    });
    probe_rows.push(("interpretation_mismatch", "function_ref_dependency_map", interpretation_probe));
    let child_counts_probe = c2_extraction_probe("independent_predicates", None, |doc| {
        if let Some(counts) = doc
            .get_mut("rows")
            .and_then(Value::as_array_mut)
            .and_then(|rows| rows.first_mut())
            .and_then(|row| row.get_mut("declared_child_counts"))
            .and_then(Value::as_object_mut)
        {
            counts.insert("cases".to_owned(), json!(999999));
        }
    });
    probe_rows.push(("declared_child_counts_mismatch", "independent_predicates", child_counts_probe));
    let additional_status_probe = c2_extraction_probe("independent_predicates", None, |doc| {
        if let Some(object) = doc
            .get_mut("rows")
            .and_then(Value::as_array_mut)
            .and_then(|rows| rows.first_mut())
            .and_then(Value::as_object_mut)
        {
            object.insert(
                "additional_independent_predicates_status".to_owned(),
                json!("resolved"),
            );
        }
    });
    probe_rows.push(("additional_predicates_status_mismatch", "independent_predicates", additional_status_probe));
    let pure_rollup_probe = c2_extraction_probe("independent_predicates", None, |doc| {
        if let Some(object) = doc
            .get_mut("rows")
            .and_then(Value::as_array_mut)
            .and_then(|rows| rows.first_mut())
            .and_then(Value::as_object_mut)
        {
            object.insert("pure_child_rollup_sufficient".to_owned(), json!(true));
        }
    });
    probe_rows.push(("pure_child_rollup_invalid", "independent_predicates", pure_rollup_probe));
    // Consumer-format supplied-document probes exercise the supplied validation
    // path rather than the extraction-envelope path.
    let branch_consumer_format = algebra_extraction_spec("branch_arm_obligations").consumer_format;
    let function_consumer_format = algebra_extraction_spec("function_ref_dependency_map").consumer_format;
    let duplicate_consumer = algebra_normalize_contract_document(
        Some(&json!({
            "format": branch_consumer_format,
            "v": 1,
            "extraction_status": "validated_exact",
            "entries": [
                {"obligation_id": "X/probe", "arm_direction": "both_directions"},
                {"obligation_id": "X/probe", "arm_direction": "successor_predicate"},
            ],
        })),
        "branch_arm_obligations",
        None,
        false,
    );
    probe_rows.push(("consumer_duplicate_entry", "branch_arm_obligations", duplicate_consumer));
    let empty_mapping_consumer = algebra_normalize_contract_document(
        Some(&json!({
            "format": function_consumer_format,
            "v": 1,
            "extraction_status": "validated_exact",
            "entries": [
                {"function_ref_id": "FR/probe/0", "member_ids": []},
            ],
        })),
        "function_ref_dependency_map",
        None,
        false,
    );
    probe_rows.push(("consumer_empty_function_mapping", "function_ref_dependency_map", empty_mapping_consumer));
    let not_exact_consumer = algebra_normalize_contract_document(
        Some(&json!({
            "format": branch_consumer_format,
            "v": 1,
            "extraction_status": "invalid",
            "entries": [
                {"obligation_id": "X/probe", "arm_direction": "both_directions"},
            ],
        })),
        "branch_arm_obligations",
        None,
        false,
    );
    probe_rows.push(("consumer_not_validated_exact", "branch_arm_obligations", not_exact_consumer));
    let expected_probe_errors = [
        ("wrong_hash", "branch_arm_obligations:artifact_hash"),
        ("duplicate_id", "branch_arm_obligations:duplicate_id"),
        ("unknown_id", "branch_arm_obligations:unknown_id"),
        ("missing_source_hash", "branch_arm_obligations:missing_source_hash"),
        ("empty_function_mapping", "function_ref_dependency_map:empty_function_mapping"),
        ("if_direction_collapsed", "branch_arm_obligations:unresolved_if_direction_collapsed"),
        ("counts_mismatch", "branch_arm_obligations:counts_mismatch"),
        ("validation_invalid", "branch_arm_obligations:validation_invalid"),
        ("extraction_not_exact", "branch_arm_obligations:extraction_not_exact"),
        ("if_successor_predicate_present", "branch_arm_obligations:if_successor_predicate_invalid"),
        ("successor_direction_invalid", "branch_arm_obligations:successor_direction_invalid"),
        ("missing_row", "branch_arm_obligations:ledger_id_set_mismatch"),
        ("source_line_mismatch", "branch_arm_obligations:source_line_mismatch"),
        ("wi_a_open_row_invalid", "branch_arm_obligations:wi_a_open_row_invalid"),
        ("parent_reference_mismatch", "function_ref_dependency_map:parent_reference_mismatch"),
        ("dependency_extraction_mismatch", "function_ref_dependency_map:dependency_extraction_mismatch"),
        ("unknown_function_id", "function_ref_dependency_map:unknown_id"),
        ("interpretation_mismatch", "function_ref_dependency_map:certain_interpretation_mismatch"),
        ("declared_child_counts_mismatch", "independent_predicates:declared_child_counts_mismatch"),
        ("additional_predicates_status_mismatch", "independent_predicates:additional_predicates_status_mismatch"),
        ("pure_child_rollup_invalid", "independent_predicates:pure_child_rollup_invalid"),
        ("consumer_duplicate_entry", "branch_arm_obligations:duplicate_entry"),
        ("consumer_empty_function_mapping", "function_ref_dependency_map:empty_function_mapping"),
        ("consumer_not_validated_exact", "branch_arm_obligations:not_validated_exact"),
    ];
    let mut rust_probe_json = Vec::new();
    for (probe, artifact_name, outcome) in &probe_rows {
        assert_eq!(
            outcome.status, "invalid",
            "c2 extraction probe {probe} must fail closed, errors {:?}",
            outcome.errors
        );
        let expected_error = expected_probe_errors
            .iter()
            .find(|(probe_id, _)| probe_id == probe)
            .map(|(_, error)| error)
            .expect("probe expectation");
        assert!(
            outcome.errors.iter().any(|error| error == expected_error),
            "c2 extraction probe {probe} missing expected error {expected_error}: {:?}",
            outcome.errors
        );
        rust_probe_json.push(c2_extraction_probe_row(probe, artifact_name, outcome));
    }

    // 7. Live Rust/Python byte parity: the Python oracle recomputes the same
    //    normalized documents, probe outcomes, and closure invariance; every
    //    value must be exactly equal.
    let python_script = r#"
import importlib.util
import json
spec = importlib.util.spec_from_file_location("test_c2_contract", "v25/tests/test_c2_contract.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
report = module.run_c2_extraction_consumer_parity()
out = {
    "result": report["result"],
    "artifacts": {
        name: {
            "status": row["status"],
            "errors": row["errors"],
            "entry_count": row["entry_count"],
            "normalized_sha256": row["normalized_sha256"],
        }
        for name, row in report["artifacts"].items()
    },
    "negative_probes": [
        {
            "probe": probe["probe"],
            "artifact": probe["artifact"],
            "status": probe["status"],
            "errors": probe["errors"],
            "entry_count": probe["entry_count"],
        }
        for probe in report["negative_probes"]
    ],
    "closure_invariance": report["closure_invariance"],
}
print(json.dumps(out, sort_keys=True))
"#;
    let oracle = support::run_python_oracle("c2_spine", "extraction_parity", python_script);
    assert_eq!(
        oracle.get("result").and_then(Value::as_str),
        Some("pass"),
        "c2 extraction python parity report must pass: {oracle}"
    );
    for (name, artifact) in &by_name {
        let python_row = oracle
            .get("artifacts")
            .and_then(|rows| rows.get(*name))
            .expect("python artifact row");
        let normalized_sha =
            support::sha256_hex(&support::canonical_json_bytes(&artifact.normalized_document));
        assert_eq!(
            python_row.get("normalized_sha256").and_then(Value::as_str),
            Some(normalized_sha.as_str()),
            "c2 extraction byte parity for {name}"
        );
        assert_eq!(
            python_row.get("status").and_then(Value::as_str),
            Some(artifact.status.as_str()),
            "c2 extraction status parity for {name}"
        );
        assert_eq!(
            python_row.get("errors").cloned().unwrap_or(Value::Null),
            json!(artifact.errors),
            "c2 extraction error parity for {name}"
        );
        assert_eq!(
            python_row.get("entry_count").and_then(Value::as_u64),
            Some(artifact.entries.len() as u64),
            "c2 extraction entry count parity for {name}"
        );
    }
    let python_probes = oracle
        .get("negative_probes")
        .and_then(Value::as_array)
        .expect("python probe rows");
    assert_eq!(
        python_probes.len(),
        rust_probe_json.len(),
        "c2 extraction probe count parity"
    );
    for (python_probe, rust_probe) in python_probes.iter().zip(rust_probe_json.iter()) {
        assert_eq!(
            python_probe, rust_probe,
            "c2 extraction probe parity mismatch: python={python_probe} rust={rust_probe}"
        );
    }
    let python_invariance = oracle
        .get("closure_invariance")
        .cloned()
        .unwrap_or(Value::Null);
    let rust_invariance = json!({
        "extraction": extraction,
        "status_counts": status_counts,
        "closed_counts": {
            "done_when": counts.get("done_when").and_then(|row| row.get("closed")).cloned().unwrap_or(Value::Null),
            "family": counts.get("family").and_then(|row| row.get("closed")).cloned().unwrap_or(Value::Null),
            "case": counts.get("case").and_then(|row| row.get("closed")).cloned().unwrap_or(Value::Null),
            "branch": counts.get("branch").and_then(|row| row.get("closed")).cloned().unwrap_or(Value::Null),
            "function_ref": counts.get("function_ref").and_then(|row| row.get("closed")).cloned().unwrap_or(Value::Null),
        },
        "unchanged": true,
    });
    assert_eq!(
        python_invariance.get("extraction"),
        rust_invariance.get("extraction"),
        "c2 extraction invariance extraction parity"
    );
    assert_eq!(
        python_invariance.get("status_counts"),
        rust_invariance.get("status_counts"),
        "c2 extraction invariance status counts parity"
    );
    assert_eq!(
        python_invariance.get("closed_counts"),
        rust_invariance.get("closed_counts"),
        "c2 extraction invariance closed counts parity"
    );
    assert_eq!(
        python_invariance.get("unchanged").and_then(Value::as_bool),
        Some(true),
        "c2 extraction invariance python unchanged flag"
    );
}

#[test]
fn c2_schema_v2_declaration_migration() {
    let ledger_path = support::repo_root().join("v25/tests/fixtures/c2_spine/obligation_ledger.json");
    let ledger_raw = fs::read(&ledger_path).expect("declaration test frozen ledger read");
    let ledger: Value = serde_json::from_slice(&ledger_raw).expect("declaration test frozen ledger json");
    let base_entries = ledger
        .get("entries")
        .and_then(Value::as_array)
        .expect("declaration test ledger entries")
        .clone();
    let migration = build_schema_v2_declaration_migration(&base_entries);
    let section = &migration.section;
    let rows = section
        .get("declarations")
        .and_then(Value::as_array)
        .expect("declaration rows");

    assert_eq!(
        rows.len(),
        bindings::LEGACY_CASE_PACKET_ROW_COUNT + bindings::LEGACY_BRANCH_PACKET_ROW_COUNT,
        "every legacy packet row has exactly one declaration-stage disposition"
    );
    assert_eq!(
        migration.declarations.len(),
        rows.len(),
        "typed registry and emitted declaration rows diverge"
    );
    assert_eq!(
        section
            .get("counts")
            .and_then(|counts| counts.get("cases"))
            .and_then(Value::as_u64),
        Some(bindings::LEGACY_CASE_PACKET_ROW_COUNT as u64),
        "legacy case declaration count"
    );
    assert_eq!(
        section
            .get("counts")
            .and_then(|counts| counts.get("branches"))
            .and_then(Value::as_u64),
        Some(bindings::LEGACY_BRANCH_PACKET_ROW_COUNT as u64),
        "legacy branch declaration count"
    );
    assert_eq!(
        section
            .get("counts")
            .and_then(|counts| counts.get("pending_missing_required_evidence"))
            .and_then(Value::as_u64),
        Some(rows.len() as u64),
        "all migrated rows are pending, never active declarations"
    );
    assert_eq!(
        section
            .get("counts")
            .and_then(|counts| counts.get("active_closure_declarations"))
            .and_then(Value::as_u64),
        Some(0),
        "declaration migration must not manufacture active closure"
    );
    assert!(
        bindings::validate_declaration_json_rows(rows).is_empty(),
        "emitted declaration rows must pass machine validation"
    );

    let typed_declarations = bindings::schema_v2_declarations();
    assert_eq!(
        typed_declarations.len(),
        migration.declarations.len(),
        "schema_v2_declarations is deterministic across registry construction"
    );
    let compile_time_rows = typed_declarations
        .iter()
        .map(bindings::SchemaV2Declaration::compile_time_json)
        .collect::<Vec<_>>();
    assert!(
        bindings::validate_declaration_json_rows(&compile_time_rows).is_empty(),
        "pre-enrichment compile-time declarations must pass machine validation"
    );
    let mut case_basis_counts = BTreeMap::<&str, usize>::new();
    let mut branch_basis_counts = BTreeMap::<&str, usize>::new();
    for declaration in &typed_declarations {
        let counts = match declaration.kind {
            bindings::DeclarationKind::Case => &mut case_basis_counts,
            bindings::DeclarationKind::Branch => &mut branch_basis_counts,
        };
        *counts.entry(declaration.legacy_basis.as_str()).or_insert(0) += 1;
    }
    assert_eq!(
        case_basis_counts,
        BTreeMap::from([
            ("behavior_equivalence", 9usize),
            ("behavioral_equivalent", 34usize),
            ("clock_equality_plus_owner_flow_bracket", 62usize),
            ("exact", 449usize),
            ("merged_spine", 7usize),
            ("representative_many_to_one", 120usize),
            ("split", 8usize),
        ]),
        "legacy case basis distribution must remain exactly inventoried"
    );
    assert_eq!(
        branch_basis_counts,
        BTreeMap::from([
            ("behavior_equivalence", 325usize),
            ("exact_behavior", 1usize),
            ("merged_spine", 40usize),
        ]),
        "legacy branch basis distribution must remain exactly inventoried"
    );

    let missing_counts = section
        .get("missing_evidence_slot_counts")
        .and_then(Value::as_object)
        .expect("missing evidence slot counts");
    for slot in [
        "public_entry",
        "trigger",
        "observable",
        "artifact_requirement_refs",
        "candidate_hash",
        "run_ids.seed0",
        "run_ids.seed25",
        "artifact_refs",
    ] {
        assert_eq!(
            missing_counts.get(slot).and_then(Value::as_u64),
            Some(rows.len() as u64),
            "missing slot {slot} must be explicit on every declaration"
        );
    }
    for slot in [
        "rust_site",
        "python_to_rust_successor_mapping",
        "mutation_requirement",
        "mutation_witness",
    ] {
        assert_eq!(
            missing_counts.get(slot).and_then(Value::as_u64),
            Some(bindings::LEGACY_BRANCH_PACKET_ROW_COUNT as u64),
            "branch missing slot {slot} count"
        );
    }
    assert_eq!(
        missing_counts
            .get("original_arm_direction_adjudication")
            .and_then(Value::as_u64),
        Some(166),
        "conservative packet If rows retain unresolved direction slots"
    );
    assert_eq!(
        section
            .get("basis_not_directly_translatable")
            .and_then(|row| row.get("total"))
            .and_then(Value::as_u64),
        Some(175),
        "non-translatable legacy basis marker count"
    );
    assert_eq!(
        section
            .get("branch_original_arm_counts")
            .and_then(|row| row.get("conservative_both_directions_unresolved"))
            .and_then(Value::as_u64),
        Some(166),
        "packet conservative both-direction rows"
    );
    assert_eq!(
        section
            .get("branch_original_arm_counts")
            .and_then(|row| row.get("successor_predicate"))
            .and_then(Value::as_u64),
        Some(200),
        "packet terminal/handler successor rows"
    );

    let ledger_by_id = base_entries
        .iter()
        .filter_map(|entry| {
            entry
                .get("id")
                .and_then(Value::as_str)
                .map(|id| (id, entry))
        })
        .collect::<BTreeMap<_, _>>();
    let mut case_declared = BTreeSet::new();
    let mut branch_declared = BTreeSet::new();
    let mut both_rows = 0usize;
    let mut successor_rows = 0usize;
    for row in rows {
        let obligation = row
            .get("obligation_id")
            .and_then(Value::as_str)
            .expect("declaration obligation");
        let kind = row.get("kind").and_then(Value::as_str).expect("declaration kind");
        let binding_id = row
            .get("binding_id")
            .and_then(Value::as_str)
            .expect("declaration binding id");
        let packet = row
            .get("provenance")
            .and_then(|provenance| provenance.get("legacy_packet"))
            .and_then(Value::as_str)
            .expect("declaration packet");
        let packet_marker = format!("|{packet}|");
        assert!(
            binding_id.contains(&packet_marker),
            "deterministic declaration id lacks packet identity: {binding_id}"
        );
        assert_eq!(
            row.get("closure_kind").and_then(Value::as_str),
            Some("behavioral"),
            "legacy behavioral-looking bases carry only candidate behavioral intent"
        );
        assert_eq!(
            row.get("disposition")
                .and_then(|disposition| disposition.get("status"))
                .and_then(Value::as_str),
            Some(bindings::SCHEMA_V2_DECLARATION_PENDING),
            "declaration remains pending"
        );
        assert_eq!(
            row.get("disposition")
                .and_then(|disposition| disposition.get("active_closure"))
                .and_then(Value::as_bool),
            Some(false),
            "declaration never claims active closure"
        );
        assert_eq!(
            row.get("original_contract_ref")
                .and_then(|reference| reference.get("reference_status"))
                .and_then(Value::as_str),
            Some("exact_frozen_ledger_entry"),
            "original contract reference is exact at emission"
        );
        assert_eq!(
            row.get("original_contract_ref")
                .and_then(|reference| reference.get("ledger_sha256"))
                .and_then(Value::as_str),
            Some(bindings::BASELINE_LEDGER_SHA256),
            "original contract reference pins frozen ledger"
        );
        let ledger_entry = ledger_by_id
            .get(obligation)
            .copied()
            .expect("declaration obligation must resolve to a frozen ledger entry");
        let reference = row
            .get("original_contract_ref")
            .expect("exact original contract reference");
        assert_eq!(
            reference.get("ledger_entry_id").and_then(Value::as_str),
            Some(obligation),
            "original contract reference entry id"
        );
        assert_eq!(
            reference.get("ledger_entry_kind").and_then(Value::as_str),
            ledger_entry.get("kind").and_then(Value::as_str),
            "original contract reference entry kind"
        );
        assert_eq!(
            reference.get("ledger_json_pointer"),
            ledger_entry
                .get("source_ref")
                .and_then(|source_ref| source_ref.get("json_pointer")),
            "original contract reference preserves the exact source JSON pointer"
        );
        assert_eq!(
            reference.get("archive_member"),
            ledger_entry
                .get("source_ref")
                .and_then(|source_ref| source_ref.get("archive_member")),
            "original contract reference archive member"
        );
        assert_eq!(
            reference.get("source_sha256"),
            ledger_entry.get("source_sha256"),
            "original contract reference source hash"
        );
        assert_eq!(
            reference.get("source_ref"),
            ledger_entry.get("source_ref"),
            "original contract reference source locator"
        );
        if kind == "case" {
            case_declared.insert(obligation.to_owned());
        } else {
            branch_declared.insert(obligation.to_owned());
            assert_eq!(
                row.get("rust_site")
                    .and_then(|slot| slot.get("status"))
                    .and_then(Value::as_str),
                Some("missing_required_machine_exact_evidence"),
                "rust_site must remain an explicit pending slot"
            );
            assert_eq!(
                row.get("mutation_requirement")
                    .and_then(|slot| slot.get("status"))
                    .and_then(Value::as_str),
                Some("missing_required_machine_exact_evidence"),
                "mutation requirement must remain an explicit pending slot"
            );
            let original_arm = row.get("original_arm").expect("branch original arm");
            assert_eq!(
                original_arm
                    .get("successor_mapping_status")
                    .and_then(Value::as_str),
                Some(bindings::SCHEMA_V2_MISSING_SUCCESSOR_MAPPING),
                "Python-to-Rust successor mapping must not be invented"
            );
            match original_arm.get("arm_direction").and_then(Value::as_str) {
                Some("both_directions") => {
                    both_rows += 1;
                    assert_eq!(
                        original_arm.get("direction_unresolved").and_then(Value::as_bool),
                        Some(true),
                        "both_directions rows are never collapsed"
                    );
                }
                Some("successor_predicate") => successor_rows += 1,
                other => panic!("unexpected original arm direction {other:?}"),
            }
        }
    }
    assert_eq!((both_rows, successor_rows), (166, 200));
    let ledger_cases = base_entries
        .iter()
        .filter(|entry| entry.get("kind").and_then(Value::as_str) == Some("case"))
        .filter_map(|entry| entry.get("id").and_then(Value::as_str).map(str::to_owned))
        .collect::<BTreeSet<_>>();
    let ledger_branches = base_entries
        .iter()
        .filter(|entry| entry.get("kind").and_then(Value::as_str) == Some("branch"))
        .filter_map(|entry| entry.get("id").and_then(Value::as_str).map(str::to_owned))
        .collect::<BTreeSet<_>>();
    assert_eq!(
        ledger_cases.difference(&case_declared).count(),
        109,
        "ledger cases without legacy bindings remain the diagnostic floor"
    );
    assert_eq!(
        ledger_branches.difference(&branch_declared).count(),
        150,
        "ledger branches without legacy bindings remain the diagnostic floor"
    );
    assert_eq!(
        migration.links.len(),
        rows.len(),
        "closure entries can link exactly one declaration/disposition per migrated row"
    );

    let has_error = |errors: &[String], needle: &str| {
        errors.iter().any(|error| error.contains(needle))
    };
    let mut duplicated = migration.declarations.clone();
    duplicated.push(migration.declarations[0].clone());
    let duplicate_errors = bindings::validate_schema_v2_declarations(&duplicated);
    assert!(
        has_error(&duplicate_errors, "duplicate_declaration_obligation"),
        "duplicate declaration negative must fail closed: {duplicate_errors:?}"
    );

    let mut unknown = migration.declarations[0].clone();
    unknown.obligation_id = "C2.NO-SUCH-ROW.machine_negative".to_owned();
    let unknown_errors = validate_declarations_against_ledger(&[unknown], &base_entries);
    assert!(
        has_error(&unknown_errors, "unknown_ledger_obligation_id"),
        "unknown ledger id negative must fail closed: {unknown_errors:?}"
    );

    let mut wildcard = migration.declarations[0].clone();
    wildcard.obligation_id = "C2.BAD.*".to_owned();
    let wildcard_errors = bindings::validate_schema_v2_declarations(&[wildcard]);
    assert!(
        has_error(&wildcard_errors, "wildcard_or_prefix_declaration_id"),
        "wildcard/prefix id negative must fail closed: {wildcard_errors:?}"
    );

    let mut empty_required = migration.declarations[0].clone();
    empty_required.required_test_ids.clear();
    let empty_errors = bindings::validate_schema_v2_declarations(&[empty_required]);
    assert!(
        has_error(&empty_errors, "empty_required_test_ids"),
        "empty required-test list negative must fail closed: {empty_errors:?}"
    );

    let mut runtime_bound = rows[0].clone();
    runtime_bound.as_object_mut().expect("runtime row object").insert(
        "candidate_hash".to_owned(),
        json!("0".repeat(64)),
    );
    let runtime_errors = bindings::validate_declaration_json(&runtime_bound);
    assert!(
        has_error(&runtime_errors, "runtime_bound_field_in_compile_time_declaration"),
        "runtime-bound compile declaration negative must fail closed: {runtime_errors:?}"
    );

    let mut nested_runtime = rows[0].clone();
    nested_runtime
        .get_mut("provenance")
        .and_then(Value::as_object_mut)
        .expect("provenance object")
        .insert("run_ids".to_owned(), json!({"seed0":"bad","seed25":"bad"}));
    let nested_errors = bindings::validate_declaration_json(&nested_runtime);
    assert!(
        has_error(&nested_errors, "runtime_bound_field_in_compile_time_declaration"),
        "nested runtime hydration negative must fail closed: {nested_errors:?}"
    );

    let mut nested_container_runtime = rows[0].clone();
    nested_container_runtime
        .get_mut("provenance")
        .and_then(Value::as_object_mut)
        .expect("provenance object")
        .insert(
            "runtime_hydration_requirements".to_owned(),
            json!({"candidate_hash":"0".repeat(64)}),
        );
    let nested_container_errors = bindings::validate_declaration_json(&nested_container_runtime);
    assert!(
        has_error(
            &nested_container_errors,
            "runtime_bound_field_in_compile_time_declaration"
        ),
        "only the top-level missing-requirement container may hold runtime-key slots: {nested_container_errors:?}"
    );

    let mut active = rows[0].clone();
    active
        .get_mut("disposition")
        .and_then(Value::as_object_mut)
        .expect("disposition object")
        .insert("active_closure".to_owned(), json!(true));
    let active_errors = bindings::validate_declaration_json(&active);
    assert!(
        has_error(&active_errors, "active_closure_claim"),
        "active-closure claim negative must fail closed: {active_errors:?}"
    );

    let mut invented_public = rows[0].clone();
    invented_public
        .get_mut("public_entry")
        .and_then(Value::as_object_mut)
        .expect("public entry slot")
        .insert("status".to_owned(), json!("present"));
    let public_errors = bindings::validate_declaration_json(&invented_public);
    assert!(
        has_error(&public_errors, "missing_evidence_slot_not_pending"),
        "invented public entry negative must fail closed: {public_errors:?}"
    );

    let conservative_row = rows
        .iter()
        .find(|row| {
            row.get("original_arm")
                .and_then(|arm| arm.get("arm_direction"))
                .and_then(Value::as_str)
                == Some("both_directions")
        })
        .expect("conservative declaration row")
        .clone();
    let mut collapsed = conservative_row.clone();
    collapsed
        .get_mut("original_arm")
        .and_then(Value::as_object_mut)
        .expect("original arm object")
        .insert("direction_unresolved".to_owned(), json!(false));
    let collapsed_errors = bindings::validate_declaration_json(&collapsed);
    assert!(
        has_error(&collapsed_errors, "unresolved_if_direction_collapsed"),
        "collapsed conservative direction negative must fail closed: {collapsed_errors:?}"
    );

    let original_arm = conservative_row
        .get("original_arm")
        .cloned()
        .expect("original arm for extraction comparison");
    let extracted = json!({
        "source": {
            "file": original_arm.get("file").cloned().unwrap_or(Value::Null),
            "function": original_arm.get("function").cloned().unwrap_or(Value::Null),
            "line": original_arm.get("line").cloned().unwrap_or(Value::Null),
            "branch_type": original_arm.get("branch_type").cloned().unwrap_or(Value::Null),
            "exact_line_text": original_arm.get("exact_line_text").cloned().unwrap_or(Value::Null),
        },
        "extraction": {
            "status": original_arm.get("extraction_status").cloned().unwrap_or(Value::Null),
            "node_text": original_arm
                .get("predicate_text_or_exact_semantic_paraphrase")
                .cloned()
                .unwrap_or(Value::Null),
            "source_extraction_sha256": original_arm
                .get("source_extraction_sha256")
                .cloned()
                .unwrap_or(Value::Null),
            "obligation_extraction": {
                "arm_direction": original_arm.get("arm_direction").cloned().unwrap_or(Value::Null),
                "arm_direction_status": original_arm.get("arm_direction_status").cloned().unwrap_or(Value::Null),
                "successor_predicate": original_arm.get("successor_predicate").cloned().unwrap_or(Value::Null),
                "basis": original_arm.get("unresolved_reason").cloned().unwrap_or(Value::Null),
                "behavioral_observables_status": original_arm
                    .get("behavioral_observables_status")
                    .cloned()
                    .unwrap_or(Value::Null),
            },
        },
    });
    assert!(
        validate_original_arm_against_extraction(&original_arm, &extracted).is_empty(),
        "exact original arm reconstruction must validate"
    );
    let mut mismatched_arm = original_arm.clone();
    mismatched_arm
        .as_object_mut()
        .expect("mismatched arm object")
        .insert(
            "predicate_text_or_exact_semantic_paraphrase".to_owned(),
            json!("invented predicate text"),
        );
    let mismatch_errors = validate_original_arm_against_extraction(&mismatched_arm, &extracted);
    assert!(
        has_error(&mismatch_errors, "original_arm_extraction_mismatch"),
        "mutated original arm negative must fail closed: {mismatch_errors:?}"
    );
}
