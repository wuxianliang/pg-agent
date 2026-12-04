#![allow(dead_code)]

//! W13 exact TOOLLEASE `.required` matrix evidence.
//!
//! This packet deliberately provides clock-level equality/bracket evidence and
//! machine collapse witnesses only.  It does not claim owner-flow exact timing;
//! the owner-flow part of every binding is the W12 strict below/above bracket.

use crate::support;
use crate::tool_fixture::{OWNER, TIMEOUT_MS};

use pg_agent_pump::clock::{Admission, OwnerEpoch, gate, tool_requirement_ms};
use pg_agent_pump::types::ClaimToken;
use serde_json::{Value, json};

use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::Path;
use std::time::Duration;

const CLOCK_MATRIX_TEST: &str = "c2_w13_clock_matrix_required_per_key_bracket";
const WITNESS_TEST: &str = "c2_w13_required_collapse_witness_machine_determinants";

const SELECTIONS: [&str; 2] = ["single", "fair"];
const MODES: [&str; 5] = ["v1_invoke", "v2_invoke", "prepare", "release", "inspect"];
const LANGUAGES: [&str; 6] = ["python", "javascript", "typescript", "go", "rust", "swift"];
const CLASSES: [&str; 2] = ["script", "executable"];
const SERVER_TIME: &str = "2000-01-01T00:00:00+00:00";
const LEASE_MINUS1: &str = "2000-01-01T00:00:09.999+00:00";
const LEASE_PLUS_CATEGORY: &str = "2000-01-01T00:00:15+00:00";
const PLUS_MARGIN_MS: i64 = 5000;

fn emit(test: &str, mut value: Value) {
    let object = value.as_object_mut().expect("w13 evidence object");
    object.insert(
        "format".into(),
        json!("v25-m1-c2-w13-toollease-required-evidence"),
    );
    object.insert("v".into(), json!(1));
    object.insert("test".into(), json!(test));
    object.entry("result").or_insert_with(|| json!("pass"));
    if let Some(dir) = std::env::var_os("PG_AGENT_C2_SEED_DIR") {
        let path = Path::new(&dir).join(format!("{test}.json"));
        support::write_private_new(&path, &support::json_bytes(&value))
            .expect("w13 private evidence artifact must be O_EXCL");
    }
    crate::evidence::emit_test_evidence(test, value);
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct KeySpec {
    selection: &'static str,
    mode: &'static str,
    language: &'static str,
    artifact_class: &'static str,
}

impl KeySpec {
    fn case_id(&self, boundary: &str) -> String {
        format!(
            "C2.TOOLLEASE.MATRIX.{}.{}.{}.{}",
            self.selection, self.mode, self.language, boundary
        )
    }

    fn required_id(&self) -> String {
        self.case_id("required")
    }
}

fn class_for_language(language: &str) -> &'static str {
    match language {
        "python" | "javascript" | "typescript" => "script",
        "go" | "rust" | "swift" => "executable",
        _ => unreachable!("unknown TOOLLEASE matrix language"),
    }
}

fn representative_language(class: &str) -> &'static str {
    match class {
        "script" => "python",
        "executable" => "rust",
        _ => unreachable!("unknown TOOLLEASE artifact class"),
    }
}

fn class_languages(class: &str) -> &'static [&'static str] {
    match class {
        "script" => &["python", "javascript", "typescript"],
        "executable" => &["go", "rust", "swift"],
        _ => unreachable!("unknown TOOLLEASE artifact class"),
    }
}

fn all_keys() -> Vec<KeySpec> {
    let mut rows = Vec::new();
    for selection in SELECTIONS.iter().copied() {
        for mode in MODES.iter().copied() {
            for language in LANGUAGES.iter().copied() {
                rows.push(KeySpec {
                    selection,
                    mode,
                    language,
                    artifact_class: class_for_language(language),
                });
            }
        }
    }
    rows
}

fn mode_operation(mode: &str) -> &'static str {
    match mode {
        "v1_invoke" | "v2_invoke" => "invoke",
        "prepare" => "prepare",
        "release" => "release",
        "inspect" => "inspect",
        _ => unreachable!("unknown TOOLLEASE matrix mode"),
    }
}

fn mode_effect_kind(mode: &str) -> &'static str {
    match mode {
        "v1_invoke" | "v2_invoke" => "tool_call",
        "prepare" => "host_prepare",
        "release" => "host_release",
        "inspect" => "inspect_resource",
        _ => unreachable!("unknown TOOLLEASE matrix mode"),
    }
}

fn mode_protocol(mode: &str) -> &'static str {
    match mode {
        "v1_invoke" => "v1",
        "v2_invoke" | "prepare" | "release" | "inspect" => "v2",
        _ => unreachable!("unknown TOOLLEASE matrix mode"),
    }
}

fn matrix_ownerflow_test(mode: &str, class: &str, boundary_id: &str) -> String {
    format!("c2_w12_matrix_{mode}_{class}_{boundary_id}")
}

fn ledger_matrix_index() -> BTreeMap<String, String> {
    let path = support::repo_root().join("v25/tests/fixtures/c2_spine/obligation_ledger.json");
    let raw = fs::read(&path).expect("w13 obligation ledger read");
    let ledger: Value = serde_json::from_slice(&raw).expect("w13 obligation ledger json");
    let mut rows = BTreeMap::new();
    for entry in ledger["entries"].as_array().expect("ledger entries") {
        if entry["kind"].as_str() != Some("case") {
            continue;
        }
        let Some(id) = entry["id"].as_str() else {
            continue;
        };
        if !id.starts_with("C2.TOOLLEASE.MATRIX.") {
            continue;
        }
        let pointer = entry["source_ref"]["json_pointer"]
            .as_str()
            .expect("TOOLLEASE matrix ledger json pointer");
        rows.insert(id.to_owned(), pointer.to_owned());
    }
    assert_eq!(rows.len(), 180, "TOOLLEASE matrix must have 180 case rows");
    rows
}

fn assert_exact_required_key_set(keys: &[KeySpec], ledger_index: &BTreeMap<String, String>) {
    let expected = keys
        .iter()
        .map(KeySpec::required_id)
        .collect::<BTreeSet<_>>();
    let actual = ledger_index
        .keys()
        .filter(|id| id.ends_with(".required"))
        .cloned()
        .collect::<BTreeSet<_>>();
    assert_eq!(expected.len(), 60);
    assert_eq!(actual.len(), 60);
    assert_eq!(expected, actual, "exact .required ledger key set mismatch");
}

fn clock_sample(spec: &KeySpec, boundary: &str, delta_ms: i64, required: i64) -> Value {
    let epoch = OwnerEpoch::new();
    let token = ClaimToken::new(1.into(), 1.into(), OWNER.to_owned()).expect("w13 token");
    let effect = format!(
        "w13-clock-{}-{}-{}-{}",
        spec.selection, spec.mode, spec.language, boundary
    );
    let lease_micros = (required + delta_ms) * 1000;
    let (sample, now) = gate::sample(
        epoch.clone(),
        effect.clone(),
        token.clone(),
        lease_micros,
        0,
        Duration::ZERO,
        Duration::ZERO,
    )
    .expect("w13 clock sample");
    let remaining = sample
        .remaining_ms(&epoch, &effect, &token, now)
        .expect("w13 clock remaining");
    assert_eq!(remaining, i128::from(required + delta_ms));
    let admitted = sample
        .allows(&epoch, &effect, &token, now, Admission::ToolSpawn, required)
        .expect("w13 clock admission");
    let expected = delta_ms >= 0;
    assert_eq!(admitted, expected);
    json!({
        "boundary": boundary,
        "boundary_label_delta_ms": delta_ms,
        "lease_micros": lease_micros,
        "server_micros": 0,
        "rtt": "zero gate construction",
        "age": "zero gate construction",
        "remaining_ms": remaining,
        "required_ms": required,
        "admitted": admitted,
        "expected_admitted": expected,
    })
}

fn c2_w13_clock_matrix_required_per_key_bracket() {
    let ledger_index = ledger_matrix_index();
    let keys = all_keys();
    assert_exact_required_key_set(&keys, &ledger_index);
    let required = tool_requirement_ms(TIMEOUT_MS).expect("w13 requirement");
    assert_eq!(required, 10_000);

    let mut rows = Vec::new();
    for spec in &keys {
        let case_id = spec.required_id();
        let bracket = vec![
            clock_sample(spec, "required_minus1", -1, required),
            clock_sample(spec, "required_equal", 0, required),
            clock_sample(spec, "required_plus1", 1, required),
        ];
        rows.push(json!({
            "case_id": case_id,
            "ledger_json_pointer": ledger_index.get(&case_id).expect("exact required ledger row"),
            "selection": spec.selection,
            "mode": spec.mode,
            "operation": mode_operation(spec.mode),
            "effect_kind": mode_effect_kind(spec.mode),
            "protocol": mode_protocol(spec.mode),
            "language": spec.language,
            "artifact_class": spec.artifact_class,
            "clock_bracket": bracket,
            "evidence_level": "clock-level per-key equality/bracket row; not owner-flow timing",
        }));
    }
    assert_eq!(rows.len(), 60);

    emit(
        CLOCK_MATRIX_TEST,
        json!({
            "required_clock_matrix": {
                "label_semantics": "comparison_category_at_gate",
                "row_count": rows.len(),
                "matrix_shape": {
                    "selections": SELECTIONS,
                    "modes": MODES,
                    "languages": LANGUAGES,
                },
                "requirement": {
                    "timeout_ms": TIMEOUT_MS,
                    "required_ms": required,
                    "function": "pg_agent_pump::clock::tool_requirement_ms",
                },
                "operator": "ToolSpawn admits remaining_ms >= required_ms; equality therefore admits in the current D-TOOLLEASE/Python semantics",
                "authority": {
                    "python_operator": "v24/host/plugins.py:164-179: remaining = self.db.remaining_lease_ms(lease_until) at line 170; refusal when type(remaining) is not int or remaining < tool.timeout_ms + 5000 at lines 173-176",
                    "python_fresh_now": "v24/host/db.py:204-215: remaining_lease_ms uses datetime.now(timezone.utc) at line 215",
                    "python_durable_work": "v24/host/worker.py:1235-1244: effect_prepared and dispatch_started journal appends occur before the tool handler reaches the lease/spawn gate",
                    "frozen_delta": "v25/vectors/v5/deltas/D-TOOLLEASE.json: remaining 9999/required 10000 has spawn_count 0; remaining 10000 and 10001 have spawn_count 1",
                    "owner_ruling_oq2a": "the 60 exact `.required` TOOLLEASE matrix rows may be closed by clock-level equality evidence combined with strict required-1/required+1 owner-flow evidence, provided the evidence is explicit and reviewable. This is not permission to fake owner-flow exact timing.",
                },
                "rows": rows,
                "not_claimed": "owner-flow remaining == R",
                "honesty": "These rows execute public clock gate arithmetic once per exact matrix key at R-1, R, and R+1. They are narrow clock-only evidence and do not construct or claim owner-flow equality timing.",
                "preflight_elapsed_crosses_boundary": "excluded; it is not evidence for `.required` or `.required+1`",
            }
        }),
    );
}

fn member_row(spec: &KeySpec, ledger_index: &BTreeMap<String, String>) -> Value {
    let required_id = spec.required_id();
    let minus_id = spec.case_id("required-1");
    let plus_id = spec.case_id("required+1");
    json!({
        "required_case_id": required_id,
        "same_key_required_minus1_case_id": minus_id,
        "same_key_required_plus1_case_id": plus_id,
        "ledger_json_pointers": {
            "required": ledger_index.get(&required_id).expect("required pointer"),
            "required_minus1": ledger_index.get(&minus_id).expect("required-1 pointer"),
            "required_plus1": ledger_index.get(&plus_id).expect("required+1 pointer"),
        },
        "clock_evidence": "row-level per-key clock bracket in c2_w13_clock_matrix_required_per_key_bracket",
        "owner_flow_evidence": "same-key strict below/above owner-flow bracket through the representative tests named in machine_evidence plus this witness",
    })
}

fn witness_records(keys: &[KeySpec], ledger_index: &BTreeMap<String, String>) -> Vec<Value> {
    let required = tool_requirement_ms(TIMEOUT_MS).expect("w13 requirement");
    let mut records = Vec::new();
    for mode in MODES.iter().copied() {
        for class in CLASSES.iter().copied() {
            let members = keys
                .iter()
                .copied()
                .filter(|spec| spec.mode == mode && spec.artifact_class == class)
                .collect::<Vec<_>>();
            assert_eq!(members.len(), 6);
            let member_keys = members.iter().map(KeySpec::required_id).collect::<Vec<_>>();
            let representative_key = format!(
                "C2.TOOLLEASE.MATRIX.single.{}.{}.required",
                mode,
                representative_language(class)
            );
            assert!(member_keys.contains(&representative_key));
            let member_rows = members
                .iter()
                .map(|spec| member_row(spec, ledger_index))
                .collect::<Vec<_>>();
            records.push(json!({
                "group_id": format!("w13.{mode}.{class}.required"),
                "representative_key": representative_key,
                "member_keys": member_keys,
                "member_rows": member_rows,
                "determinant": {
                    "selection_inputs": ["single", "fair"],
                    "selection_execution": "owner-level ClaimSelection has no single/fair marker; collapse evidence is owner-boundary equivalence, not C3 scheduling",
                    "mode": mode,
                    "operation": mode_operation(mode),
                    "effect_kind": mode_effect_kind(mode),
                    "protocol": mode_protocol(mode),
                    "artifact_class": class,
                    "member_languages": class_languages(class),
                    "representative_language": representative_language(class),
                    "timeout_ms": TIMEOUT_MS,
                    "required_ms": required,
                    "boundary": "required",
                    "label_semantics": "comparison_category_at_gate",
                    "boundary_label_delta_ms": 0,
                    "clock_bracket_offsets_ms": [-1, 0, 1],
                    "clock_level_database_server_time": SERVER_TIME,
                    "owner_flow_below": "same-key `.required-1` owner-flow evidence uses literal R-1ms at claim",
                    "owner_flow_below_lease_until": LEASE_MINUS1,
                    "owner_flow_above": "same-key `.required+1` owner-flow evidence uses the strict-above comparison category R+5000ms at claim, not a literal +1ms claim at any gate",
                    "owner_flow_above_lease_until": LEASE_PLUS_CATEGORY,
                    "owner_flow_above_margin_ms": PLUS_MARGIN_MS,
                    "clock_path": "lease-server full-RPC-conservative remainder minus monotonic elapsed; spawn-immediate Admission::ToolSpawn",
                },
                "equal": true,
                "machine_evidence": {
                    "clock_matrix_test": CLOCK_MATRIX_TEST,
                    "w12_clock_bracket_test": "c2_w12_clock_bracket_required_minus1_equal_plus1",
                    "same_key_required_minus1_owner_flow_test": matrix_ownerflow_test(mode, class, "required_minus1"),
                    "same_key_required_plus1_owner_flow_test": matrix_ownerflow_test(mode, class, "required_plus1"),
                    "w12_collapse_witness_test": "c2_w12_witness_collapse_records_machine_determinants",
                    "stability_test": "c2_w12_zz_stability_matrix_20_repetitions_controlled_load",
                    "authority_test": "c2_w12_authority_citations_f1_f2_f3",
                    "partition_test": "c2_w12_partition_witness_required_plus_category",
                    "selection_equivalence_test": "c2_toollease_matrix_selection_equivalence_single_fair_owner_stub",
                    "language_equivalence_test": "c2_toollease_matrix_per_language_declaration_digest_artifact_mode",
                },
                "not_claimed": "owner-flow remaining == R",
                "excluded_evidence": [
                    "c2_w12_spine_preflight_elapsed_crosses_boundary_zero_spawn",
                    "c2_w12_preflight_elapsed_margin_calibration",
                ],
            }));
        }
    }
    records
}

fn c2_w13_required_collapse_witness_machine_determinants() {
    let ledger_index = ledger_matrix_index();
    let keys = all_keys();
    assert_exact_required_key_set(&keys, &ledger_index);
    let records = witness_records(&keys, &ledger_index);
    assert_eq!(records.len(), 10);
    assert_eq!(
        records
            .iter()
            .map(|record| record["member_keys"].as_array().expect("member keys").len())
            .sum::<usize>(),
        60
    );
    let canonical = support::canonical_json_bytes(&Value::Array(records.clone()));
    emit(
        WITNESS_TEST,
        json!({
            "required_collapse_witnesses": records,
            "witness_count": 10,
            "covered_member_count": 60,
            "canonical_sha256": support::sha256_hex(&canonical),
            "label_semantics": "comparison_category_at_gate",
            "not_claimed": "owner-flow remaining == R",
            "oq6a_boundary": "representative collapse is used only within mode/artifact-class groups; every exact `.required` member has row-level clock evidence in this packet and witness-level owner-flow bracket evidence tied to its same-key `.required-1` and `.required+1` rows",
            "preflight_elapsed_crosses_boundary": "excluded; neither the boundary case nor its margin calibration is evidence for `.required` or `.required+1`",
        }),
    );
}

pub const CASES: &[crate::evidence::Case] = &[
    crate::evidence::Case::new(
        "w13",
        CLOCK_MATRIX_TEST,
        "c2_spine::cases_w13::c2_w13_clock_matrix_required_per_key_bracket",
        c2_w13_clock_matrix_required_per_key_bracket,
    ),
    crate::evidence::Case::new(
        "w13",
        WITNESS_TEST,
        "c2_spine::cases_w13::c2_w13_required_collapse_witness_machine_determinants",
        c2_w13_required_collapse_witness_machine_determinants,
    ),
];
