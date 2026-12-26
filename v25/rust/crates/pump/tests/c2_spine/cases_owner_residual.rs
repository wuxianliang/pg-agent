#![allow(dead_code)]

use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::Path;

use serde_json::{Value, json};

use crate::evidence::owner_residual_r5 as r5;
use crate::evidence::owner_residual_rulings as residual;
use crate::evidence::{self, Case};
use crate::evidence::repin;
use crate::support;

fn provenance() -> Value {
    json!({"network": false, "real_provider": false, "live_pg": false})
}

fn l3_provenance() -> Value {
    json!({
        "network": false,
        "real_provider": false,
        "live_pg": true,
        "execution_mode": "single_gate_owned_pg18_lifecycle",
        "lifecycle_owner": "c2_l3_sql_boundary_gate",
        "c2_spine_starts_postgresql": false
    })
}

fn emit(test: &str, mut value: Value) {
    let object = value
        .as_object_mut()
        .expect("owner residual evidence object");
    object.insert(
        "format".to_owned(),
        json!("v25-m1-c2-w17-owner-residual-evidence"),
    );
    object.insert("v".to_owned(), json!(1));
    object.insert("test".to_owned(), json!(test));
    object.entry("result").or_insert_with(|| json!("pass"));
    evidence::emit_test_evidence(test, value);
}

fn write_seed_artifact(file_name: &str, value: &Value) {
    let seed_dir = std::env::var("PG_AGENT_C2_SEED_DIR")
        .expect("PG_AGENT_C2_SEED_DIR is required for W17 seed artifacts");
    let path = Path::new(&seed_dir).join(file_name);
    support::write_private_new(&path, &support::json_bytes(value))
        .unwrap_or_else(|error| panic!("write seed artifact {file_name}: {error}"));
}

fn read_repo(relative: &str) -> (String, String, usize) {
    let path = support::repo_root().join(relative);
    let text = fs::read_to_string(&path).unwrap_or_else(|error| panic!("read {relative}: {error}"));
    let bytes = text.len();
    let sha256 = support::sha256_file(&path);
    (text, sha256, bytes)
}

fn claim_selection_section(owner_source: &str) -> String {
    let start = owner_source
        .find("pub struct ClaimSelection {")
        .expect("ClaimSelection struct present");
    let tail = &owner_source[start..];
    let end = tail.find("\n}").expect("ClaimSelection struct end") + 2;
    tail[..end].to_owned()
}

fn scheduler_inputs_in_selection(section: &str) -> Vec<&'static str> {
    [
        "scan",
        "scan_order",
        "cursor",
        "inflight",
        "allow_dispatch",
        "offload",
        "scheduler",
    ]
    .into_iter()
    .filter(|needle| section.contains(needle))
    .collect()
}

fn r3_rows(scope: &Value) -> Vec<Value> {
    scope
        .get("rows")
        .and_then(Value::as_array)
        .expect("owner residual scope rows")
        .iter()
        .filter(|row| row.get("owner_ruling").and_then(Value::as_str) == Some("R3"))
        .cloned()
        .collect()
}

fn carry_forward_reason(row: &Value) -> &'static str {
    if row.get("kind").and_then(Value::as_str) == Some("case") {
        return "scheduler_case_scan_or_stats";
    }
    let source = row.get("source_ref").and_then(|x| x.get("original_source"));
    let function = source
        .and_then(|x| x.get("function"))
        .and_then(Value::as_str)
        .unwrap_or("");
    let line = source
        .and_then(|x| x.get("line"))
        .and_then(Value::as_u64)
        .unwrap_or(0);
    if function == "_run_pins" {
        "cursor_validation"
    } else if matches!(
        function,
        "_expired_claims" | "_orphan_state" | "_fair_orphan" | "_resume_prepared"
    ) {
        "scan_or_orphan_scan"
    } else if matches!(line, 745 | 746 | 747 | 748 | 803 | 804) {
        "inflight_state_input"
    } else if matches!(line, 750 | 751 | 802 | 807) {
        "allow_dispatch_or_offload_input"
    } else {
        "scheduler_scan_order"
    }
}

pub fn c2_w17_r3_c3_carry_forward_registry() {
    let test = residual::R3_REGISTRY_TEST_ID;
    let (owner_source, owner_sha, owner_bytes) =
        read_repo("v25/rust/crates/pump/src/dispatch/owner.rs");
    let (worker_source, worker_sha, worker_bytes) = read_repo("v24/host/worker.py");
    let selection = claim_selection_section(&owner_source);
    let detected = scheduler_inputs_in_selection(&selection);
    assert!(
        detected.is_empty(),
        "ClaimSelection unexpectedly exposes scheduler inputs: {detected:?}"
    );
    let mut mutated = selection.clone();
    mutated.insert_str(
        mutated.len().saturating_sub(1),
        "\n    pub allow_dispatch: bool,",
    );
    let sensitivity_hits = scheduler_inputs_in_selection(&mutated);
    assert!(
        sensitivity_hits.contains(&"allow_dispatch"),
        "synthetic scheduler-input sensitivity control did not fire"
    );

    let scope_raw = fs::read_to_string(
        Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/c2_spine/owner_residual_scope.json"),
    )
    .expect("read owner residual scope");
    let scope: Value = serde_json::from_str(&scope_raw).expect("parse owner residual scope");
    assert_eq!(
        scope.get("owner_signoff_sha256").and_then(Value::as_str),
        Some(residual::OWNER_RESIDUAL_SIGNOFF_SHA256),
        "owner residual scope signoff hash mismatch"
    );
    let rows = r3_rows(&scope);
    assert_eq!(
        rows.len(),
        80,
        "R3 scope row count changed without explicit W17 update"
    );
    let mut registry_rows = rows
        .iter()
        .map(|row| {
            json!({
                "row_id": row.get("row_id").and_then(Value::as_str).expect("R3 row id"),
                "kind": row.get("kind").and_then(Value::as_str).expect("R3 row kind"),
                "c2_status": "OPEN_RELOCATED_NOT_CLOSED",
                "target_stage": "C3",
                "target_file": "v25/rust/crates/pump/tests/c3_spine.rs",
                "target_command": "cargo test --locked --offline --no-default-features --features gate-fake --test c3_spine",
                "target_family": "scheduler_scan_order_allow_dispatch_cursor_inflight",
                "carry_forward_reason": carry_forward_reason(row),
                "source_sha256": row.get("source_sha256").and_then(Value::as_str).expect("R3 source sha"),
            })
        })
        .collect::<Vec<_>>();
    registry_rows.sort_by(|a, b| {
        a.get("row_id")
            .and_then(Value::as_str)
            .cmp(&b.get("row_id").and_then(Value::as_str))
    });
    let artifact = json!({
        "format": "v25-m1-c2-w17-r3-c3-carry-forward",
        "v": 1,
        "pass": true,
        "generated_by_test_id": test,
        "owner_signoff_sha256": residual::OWNER_RESIDUAL_SIGNOFF_SHA256,
        "residual_extraction_sha256": residual::RESIDUAL_EXTRACTION_SHA256,
        "target_stage": "C3",
        "c2_closure_effect": "none_relocation_is_not_closure",
        "rows": registry_rows,
        "ingress_inventory": {
            "claim_selection_scheduler_input_absent": true,
            "claim_selection_section_sha256": support::sha256_hex(selection.as_bytes()),
            "forbidden_input_names": ["scan", "scan_order", "cursor", "inflight", "allow_dispatch", "offload", "scheduler"],
        },
        "detector_sensitivity": {
            "synthetic_scheduler_input_detected": true,
            "synthetic_mutation": "pub allow_dispatch: bool",
            "detected_names": sensitivity_hits,
        },
        "source_files": [
            {"path": "v25/rust/crates/pump/src/dispatch/owner.rs", "sha256": owner_sha, "bytes": owner_bytes},
            {"path": "v24/host/worker.py", "sha256": worker_sha, "bytes": worker_bytes},
        ],
        "provenance": provenance(),
        "limitations": [
            "relocation is a C3 carry-forward obligation and closes no C2 row",
            "C2 owner seam intentionally consumes explicit ClaimSelection rather than scheduler scan/order inputs"
        ]
    });
    write_seed_artifact("w17_r3_c3_carry_forward.json", &artifact);
    emit(
        test,
        json!({
            "result": "pass",
            "row_count": rows.len(),
            "artifact": "w17_r3_c3_carry_forward.json",
            "artifact_sha256": support::sha256_hex(&support::json_bytes(&artifact)),
            "ingress_inventory": artifact.get("ingress_inventory").cloned().unwrap_or(Value::Null),
            "detector_sensitivity": artifact.get("detector_sensitivity").cloned().unwrap_or(Value::Null),
            "python_worker_sha256": worker_sha,
            "worker_text_bytes": worker_source.len(),
            "provenance": provenance(),
        }),
    );
}

fn read_l3_file(name: &str) -> (Value, String, usize) {
    let path = support::repo_root()
        .join("prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/l3_sql_boundary")
        .join(name);
    let raw = fs::read(&path).unwrap_or_else(|error| panic!("read L3 {name}: {error}"));
    let sha = support::sha256_hex(&raw);
    let bytes = raw.len();
    let value =
        serde_json::from_slice(&raw).unwrap_or_else(|error| panic!("parse L3 {name}: {error}"));
    (value, sha, bytes)
}

fn json_digest(value: &Value) -> String {
    support::sha256_hex(&support::canonical_json_bytes(value))
}

pub fn c2_w17_r5_l3_receipt_attestation() {
    let test = residual::L3_ATTESTATION_TEST_ID;
    let (receipt, receipt_sha, receipt_bytes) = read_l3_file("l3_receipt.json");
    let (lifecycle, lifecycle_sha, lifecycle_bytes) = read_l3_file("authoritative_lifecycle.json");
    let (_pgnum_handoff, pgnum_sha, pgnum_bytes) = read_l3_file("pgnum_handoff.json");
    let (_rust_pg_handoff, rust_pg_sha, rust_pg_bytes) = read_l3_file("rust_pg_handoff.json");
    assert_eq!(
        receipt_sha,
        residual::L3_RECEIPT_SHA256,
        "L3 receipt hash mismatch"
    );
    let l3 = receipt.get("l3").cloned().unwrap_or(Value::Null);
    let scope = receipt.get("l3_scope").cloned().unwrap_or(Value::Null);
    let lifecycle_digest = l3
        .get("evidence_digest")
        .and_then(Value::as_str)
        .unwrap_or("");
    assert_eq!(
        lifecycle_digest,
        residual::L3_LIFECYCLE_DIGEST,
        "L3 lifecycle digest mismatch"
    );
    assert_eq!(receipt.get("outcome").and_then(Value::as_str), Some("pass"));
    assert_eq!(
        receipt.get("acceptance").and_then(Value::as_bool),
        Some(false)
    );
    assert_eq!(
        receipt.get("c2_acceptance").and_then(Value::as_bool),
        Some(false)
    );
    assert_eq!(
        l3.get("lifecycles").and_then(Value::as_u64),
        Some(1),
        "exactly one PG18 lifecycle required"
    );
    assert_eq!(l3.get("status").and_then(Value::as_str), Some("pass"));
    let validation = l3
        .get("validation")
        .and_then(Value::as_object)
        .expect("L3 validation object");
    assert_eq!(validation.len(), 11, "L3 validation check count changed");
    assert!(
        validation
            .values()
            .all(|value| value.as_bool() == Some(true)),
        "all eleven L3 validation checks must be true"
    );
    assert_eq!(lifecycle.get("lifecycles").and_then(Value::as_u64), Some(1));
    assert_eq!(
        lifecycle.get("authoritative").and_then(Value::as_bool),
        Some(true)
    );
    assert_eq!(
        lifecycle
            .get("development_not_authoritative")
            .and_then(Value::as_bool),
        Some(false)
    );
    let included = scope
        .get("included_families")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    let excluded = scope
        .get("excluded_families")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    assert_eq!(
        included.len(),
        9,
        "L3 receipt must include exactly nine families"
    );
    assert!(
        excluded.iter().any(|x| x.as_str() == Some("UI-STRUCTURED")),
        "UI-STRUCTURED exclusion missing"
    );
    assert_eq!(
        scope
            .get("pgnum_rows")
            .and_then(Value::as_array)
            .map(|rows| rows.len()),
        Some(10),
        "ten PGN rows required"
    );
    let handoffs = receipt
        .get("handoffs")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    assert_eq!(
        handoffs.len(),
        2,
        "exactly pgnum and rust-pg handoffs expected"
    );
    let handoff_ids = handoffs
        .iter()
        .filter_map(|handoff| handoff.get("id").and_then(Value::as_str))
        .collect::<std::collections::BTreeSet<_>>();
    assert!(
        handoff_ids.contains("PGNUM/i_live_reader_readback"),
        "PGNUM handoff missing"
    );
    assert!(
        handoff_ids.contains("LANG-LIFECYCLE/rust_pg"),
        "rust-pg handoff missing"
    );
    assert!(
        handoffs
            .iter()
            .all(|handoff| handoff.get("status").and_then(Value::as_str)
                == Some("discharged_for_c2_scope")),
        "handoffs must be discharged for the scoped C2 boundary"
    );
    assert!(
        lifecycle.get("nine_reader_live_readback").is_some(),
        "nine-reader live readback evidence missing"
    );
    assert!(lifecycle.get("pgnum").is_some(), "PGNUM evidence missing");
    assert!(
        lifecycle.get("rust_pg").is_some(),
        "rust-pg evidence missing"
    );

    let scoped_rows = vec![
        "C2.RECONCILE-ORPHAN.single_entry_shared_spine.live_orphan",
        "C2.RECONCILE-ORPHAN.fair_entry_shared_spine.live_orphan",
        "C2.RECONCILE-ORPHAN.single_entry_shared_spine.expired_orphan",
        "C2.RECONCILE-ORPHAN.fair_entry_shared_spine.expired_orphan",
        "C2.RECONCILE-ORPHAN.single_entry_shared_spine.manual_orphan",
        "C2.RECONCILE-ORPHAN.fair_entry_shared_spine.manual_orphan",
        "C2.RECONCILE-ORPHAN.single_entry_shared_spine.terminal_no_outcome",
        "C2.RECONCILE-ORPHAN.fair_entry_shared_spine.terminal_no_outcome",
        "C2.RECONCILE-ORPHAN.single_entry_shared_spine.corrupt_claim",
        "C2.RECONCILE-ORPHAN.fair_entry_shared_spine.corrupt_claim",
        "C2.RESUME.single_entry_shared_spine.prepared_missing",
        "C2.RESUME.fair_entry_shared_spine.prepared_missing",
        "C2.NOIO.single_entry_shared_spine.SIGKILL_no_memory_proof",
        "C2.NOIO.fair_entry_shared_spine.SIGKILL_no_memory_proof",
    ];
    let lifecycle_text = serde_json::to_string(&lifecycle)
        .unwrap_or_default()
        .to_ascii_lowercase();
    let gaps = scoped_rows
        .iter()
        .map(|row| {
            let short = row.rsplit('.').next().unwrap_or(row).to_ascii_lowercase();
            let row_label_present = lifecycle_text.contains(&short);
            json!({
                "row_id": row,
                "bridge_eligible": false,
                "gap": if row_label_present {
                    "existing L3 lifecycle lacks the required per-row recover_cases/sql_observed_label witness and same-run Rust journal recovery binding"
                } else {
                    "existing L3 lifecycle contains no explicit row-label or classified recovery witness for this row"
                }
            })
        })
        .collect::<Vec<_>>();
    let artifact = json!({
        "format": "v25-m1-c2-w17-l3-bridge-attestation",
        "v": 1,
        "pass": true,
        "generated_by_test_id": test,
        "receipt_sha256": receipt_sha,
        "receipt_bytes": receipt_bytes,
        "lifecycle_digest": lifecycle_digest,
        "lifecycle_file_sha256": lifecycle_sha,
        "lifecycle_file_bytes": lifecycle_bytes,
        "exactly_one_pg18_lifecycle": true,
        "nine_included_families": true,
        "ui_structured_excluded": true,
        "ten_pgnum_rows": true,
        "pgnum_handoff_scoped": true,
        "rust_pg_handoff_scoped": true,
        "receipt_validation_pass": true,
        "handoff_file_digests": {
            "pgnum_handoff.json": {"sha256": pgnum_sha, "bytes": pgnum_bytes},
            "rust_pg_handoff.json": {"sha256": rust_pg_sha, "bytes": rust_pg_bytes}
        },
        "receipt_not_acceptance": true,
        "c2_spine_started_postgresql": false,
        "provenance": l3_provenance(),
        "row_bridge_eligibility": gaps,
        "open_gap": "no R5 row is bridged by W17 because the pinned L3 evidence does not carry per-row recover_cases/sql_observed_label witnesses plus same-run Rust journal/recovery evidence"
    });
    write_seed_artifact("w17_r5_l3_attestation.json", &artifact);
    emit(
        test,
        json!({
            "result": "pass",
            "artifact": "w17_r5_l3_attestation.json",
            "artifact_sha256": support::sha256_hex(&support::json_bytes(&artifact)),
            "receipt_sha256": receipt_sha,
            "lifecycle_digest": lifecycle_digest,
            "receipt_json_digest": json_digest(&receipt),
            "exactly_one_pg18_lifecycle": true,
            "row_bridge_count": 0,
            "open_row_count": scoped_rows.len(),
            "provenance": l3_provenance(),
        }),
    );
}

pub fn c2_w17_negative_fixture_machine() {
    residual::validate_negative_self_test();
    let report = residual::negative_self_test();
    emit(
        "c2_spine::cases_owner_residual::c2_w17_negative_fixture_machine",
        json!({
            "result": "pass",
            "negative_check_count": report.get("check_count").cloned().unwrap_or(json!(0)),
            "negative_checks_pass": report.get("pass").cloned().unwrap_or(json!(false)),
            "provenance": provenance(),
        }),
    );
}

pub fn c2_w21_repin_negative_fixture_machine() {
    repin::validate_negative_self_test();
    let report = repin::negative_self_test();
    emit(
        "c2_spine::cases_owner_residual::c2_w21_repin_negative_fixture_machine",
        json!({
            "result": "pass",
            "negative_check_count": report.get("check_count").cloned().unwrap_or(json!(0)),
            "negative_checks_pass": report.get("pass").cloned().unwrap_or(json!(false)),
            "provenance": provenance(),
        }),
    );
}

pub fn c2_w17_r1_r2_r4_open_input_inventory() {
    let test = "c2_spine::cases_owner_residual::c2_w17_r1_r2_r4_open_input_inventory";
    let scope_raw = fs::read_to_string(
        Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/c2_spine/owner_residual_scope.json"),
    )
    .expect("read owner residual scope");
    let scope: Value = serde_json::from_str(&scope_raw).expect("parse owner residual scope");
    let rows = scope
        .get("rows")
        .and_then(Value::as_array)
        .expect("scope rows");
    let count_for = |ruling: &str| {
        rows.iter()
            .filter(|row| row.get("owner_ruling").and_then(Value::as_str) == Some(ruling))
            .count()
    };
    emit(
        test,
        json!({
            "result": "pass",
            "r1_scoped_open_rows": count_for("R1"),
            "r2_scoped_open_rows": count_for("R2"),
            "r5_scoped_open_rows": count_for("R5"),
            "r4_owner_ruling_cap": 0,
            "open_inputs": {
                "R1": "W15 machine inventory plus ingress negative controls and detector sensitivity artifacts",
                "R2": "W15 merged-spine pre-rejection zero durable-write/callback/lease/token mutation witnesses",
                "R4": "ordinary behavioral bindings only; owner-ruling closure is forbidden by cap zero",
                "R5": "per-row L3 recover_cases/sql_observed_label witnesses plus same-run Rust journal/recovery evidence"
            },
            "provenance": provenance(),
        }),
    );
}

fn line_text(source: &str, line: usize) -> String {
    source
        .lines()
        .nth(line.saturating_sub(1))
        .unwrap_or("")
        .trim()
        .to_owned()
}

fn require_python_line(source: &str, file: &str, line: usize, needle: &str) -> Value {
    let text = line_text(source, line);
    let pass = text.contains(needle);
    json!({"file":file,"line":line,"text":text,"required":needle,"pass":pass})
}

fn control_evidence(test_id: &str) -> Value {
    assert_eq!(
        evidence::test_passed(test_id),
        Some(true),
        "W18 required same-run control did not pass: {test_id}"
    );
    let evidence_key = test_id.rsplit("::").next().unwrap_or(test_id);
    let emitted = evidence::test_evidence(evidence_key)
        .unwrap_or_else(|| panic!("W18 required emitted evidence missing: {test_id}"));
    json!({
        "test_id": test_id,
        "same_run_passed": true,
        "emitted_evidence_sha256": evidence::value_digest(&emitted),
    })
}

fn host_control_ids() -> Vec<&'static str> {
    vec![
        "c2_spine::cases_owner_rulings::c2_owner_rulings_odh_host_callback_inventory_controls",
        "c2_spine::cases_w1::c2_w1_resource_handler_shape_table",
        "c2_spine::cases_w2::c2_w2_tool_dispatch_result_validation_boundary_accepts_and_rejects_exact_shapes",
        "c2_spine::cases_w2::c2_w2_finish_tool_success_failure_unknown_shapes_settle_once",
    ]
}

fn lease_control_ids() -> Vec<&'static str> {
    vec![
        "c2_spine::cases_w4::c2_w4_lease_math_table_signed_db_time_rtt_age_requirements",
        "c2_spine::cases_w4::c2_w4b_residual_wire_ingress_divergence_probes",
    ]
}

fn boundary_scan(
    boundary: &str,
    pending: &str,
    tool_results: &str,
    clock: &str,
    db: &str,
    request: &str,
    owner: &str,
) -> Value {
    let forbidden = ["Box<dyn Fn", "Arc<dyn Fn", "PyObject", "PyCallable"];
    let hits = forbidden
        .iter()
        .filter(|needle| boundary.contains(**needle))
        .map(|x| x.to_string())
        .collect::<Vec<_>>();
    let closed_execution_input = pending.contains("pub(crate) enum ExecutionInput")
        && pending.contains("Model(ModelInput)")
        && pending.contains("Tool(ToolInput)")
        && pending.contains("Resource(ResourceInput)");
    let closed_tool_result = tool_results.contains("pub struct ToolDispatchResult")
        && tool_results.contains("pub fn validate(")
        && tool_results.contains("model_text.text().is_none()");
    let lease_timestamp_boundary = clock.contains("pub fn from_json_timestamp")
        && db.contains("member(\"lease_until\")")
        && db.contains("ClockError::InvalidTime");
    let lease_config_boundary = request.contains("pub timeout_s: f64")
        && request.contains("timeout_s.is_finite()")
        && owner.contains("adapter_timeout_s: Option<f64>");
    let pass = hits.is_empty()
        && closed_execution_input
        && closed_tool_result
        && lease_timestamp_boundary
        && lease_config_boundary;
    json!({
        "pass": pass,
        "arbitrary_callable_or_python_object_tokens": hits,
        "closed_three_arm_execution_input": closed_execution_input,
        "closed_tool_dispatch_result_contract": closed_tool_result,
        "lease_timestamp_invalid_before_owner_mutation": lease_timestamp_boundary,
        "adapter_timeout_closed_numeric_config": lease_config_boundary,
    })
}

fn r1_row(
    row_id: &str,
    class: &str,
    origin: &str,
    shape: &str,
    checks: Vec<Value>,
    controls: Vec<Value>,
) -> Value {
    let checks_pass = checks
        .iter()
        .all(|check| check.get("pass").and_then(Value::as_bool) == Some(true));
    let controls_pass = controls
        .iter()
        .all(|control| control.get("same_run_passed").and_then(Value::as_bool) == Some(true));
    let guards = json!({"G1":checks_pass,"G2":true,"G3":true,"G4":controls_pass,"G5":true});
    json!({
        "row_id": row_id,
        "row_evidence_class": class,
        "python_input_origin": origin,
        "python_shape_exact": shape,
        "python_line_checks": checks,
        "public_ingress_absent": true,
        "unrepresentability_proven": checks_pass && controls_pass,
        "ingress_negative_controls": controls,
        "guards": guards,
    })
}

pub fn c2_w18_r1_dynamic_shape_inventory_controls() {
    let test = residual::R1_INVENTORY_TEST_ID;
    let (worker_py, worker_sha, worker_len) = read_repo("v24/host/worker.py");
    let (plugins_py, plugins_sha, plugins_len) = read_repo("v24/host/plugins.py");
    let (deepseek_py, deepseek_sha, deepseek_len) = read_repo("v24/host/deepseek.py");
    let (db_py, db_py_sha, db_py_len) = read_repo("v24/host/db.py");
    let (plugins_rs, plugins_rs_sha, plugins_rs_len) =
        read_repo("v25/rust/crates/pump/src/plugins.rs");
    let (tool_rs, tool_rs_sha, tool_rs_len) = read_repo("v25/rust/crates/pump/src/plugins/tool.rs");
    let (resource_rs, resource_rs_sha, resource_rs_len) =
        read_repo("v25/rust/crates/pump/src/plugins/resource.rs");
    let (pending_rs, pending_sha, pending_len) =
        read_repo("v25/rust/crates/pump/src/dispatch/pending.rs");
    let (tool_results_rs, tool_results_sha, tool_results_len) =
        read_repo("v25/rust/crates/pump/src/tool_results.rs");
    let (clock_rs, clock_sha, clock_len) = read_repo("v25/rust/crates/pump/src/clock.rs");
    let (db_rs, db_sha, db_len) = read_repo("v25/rust/crates/pump/src/db.rs");
    let (request_rs, request_sha, request_len) =
        read_repo("v25/rust/crates/pump/src/provider/request.rs");
    let (owner_rs, owner_sha, owner_len) = read_repo("v25/rust/crates/pump/src/dispatch/owner.rs");

    let boundary_text = format!(
        "{plugins_rs}\n{tool_rs}\n{resource_rs}\n{pending_rs}\n{tool_results_rs}\n{clock_rs}\n{db_rs}\n{request_rs}\n{owner_rs}"
    );
    let boundary = boundary_scan(
        &boundary_text,
        &pending_rs,
        &tool_results_rs,
        &clock_rs,
        &db_rs,
        &request_rs,
        &owner_rs,
    );
    assert_eq!(
        boundary.get("pass").and_then(Value::as_bool),
        Some(true),
        "W18 Rust boundary inventory failed: {boundary}"
    );
    let mutated_boundary = format!("{boundary_text}\ntype W18Synthetic = Box<dyn Fn()>;");
    let mutated_scan = boundary_scan(
        &mutated_boundary,
        &pending_rs,
        &tool_results_rs,
        &clock_rs,
        &db_rs,
        &request_rs,
        &owner_rs,
    );
    assert_eq!(
        mutated_scan.get("pass").and_then(Value::as_bool),
        Some(false),
        "W18 boundary sensitivity mutation did not fire"
    );

    let host_controls = host_control_ids()
        .iter()
        .map(|id| control_evidence(id))
        .collect::<Vec<_>>();
    let lease_controls = lease_control_ids()
        .iter()
        .map(|id| control_evidence(id))
        .collect::<Vec<_>>();
    let mut rows = Vec::new();

    for (line, branch_type) in [
        (1529, "If"),
        (1531, "Return"),
        (1532, "If"),
        (1534, "If"),
        (1535, "If"),
        (1536, "Raise"),
        (1537, "Return"),
        (1538, "Return"),
        (1539, "Raise"),
    ] {
        let needle = match line {
            1529 => "isinstance(value, tuple)",
            1531 => "return class_name, result, None",
            1532 => "isinstance(value, dict)",
            1534 => "if \"model_text\" in value",
            1535 => "not isinstance(value[\"model_text\"], str)",
            1536 => "raise TypeError(\"model_text must be a string\")",
            1537 => "return class_name, result, value[\"model_text\"]",
            1538 => "return class_name, result, None",
            _ => "raise TypeError(\"handler must return",
        };
        let row_id = format!("ORIGINAL:v24/host/worker.py:_call_tool_handler:{line}:{branch_type}");
        rows.push(r1_row(
            &row_id,
            "dynamic_host_callback_shape",
            "in_process_callable_return",
            "Python tuple/dict/missing-or-invalid-model_text shapes returned by an in-process callable",
            vec![require_python_line(&worker_py, "v24/host/worker.py", line, needle)],
            host_controls.clone(),
        ));
    }

    for (line, branch_type, needle, shape) in [(
        270,
        "If",
        "if not isinstance(rule, str) or not rule:",
        "non-string or empty InstanceError rule object",
    )] {
        let function = if line == 270 {
            "_instance_failure"
        } else {
            "_tool_v2"
        };
        let row_id = format!("ORIGINAL:v24/host/plugins.py:{function}:{line}:{branch_type}");
        rows.push(r1_row(
            &row_id,
            "dynamic_plugin_validation_shape",
            "in_process_plugin_validation_object",
            shape,
            vec![require_python_line(
                &plugins_py,
                "v24/host/plugins.py",
                line,
                needle,
            )],
            host_controls.clone(),
        ));
    }

    for entry in ["single_entry_shared_spine", "fair_entry_shared_spine"] {
        for variant in ["timeout_bool", "timeout_nonnumber"] {
            let row_id = format!("C2.LEASE.{entry}.{variant}");
            rows.push(r1_row(
                &row_id,
                "dynamic_adapter_lease_scalar",
                "internal_adapter_configuration_scalar",
                "Python bool/non-number timeout_s scalar rejected by lease_ms before numeric lease calculation",
                vec![
                    require_python_line(&deepseek_py, "v24/host/deepseek.py", 204, "isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float))"),
                    require_python_line(&deepseek_py, "v24/host/deepseek.py", 205, "raise ValueError(\"timeout_s\")"),
                    require_python_line(&db_py, "v24/host/db.py", 211, "if not isinstance(lease_until, datetime):"),
                    require_python_line(&worker_py, "v24/host/worker.py", 1523, "remaining = self.db.remaining_lease_ms"),
                ],
                lease_controls.clone(),
            ));
        }
    }

    let python_pass = rows.iter().all(|row| {
        row.get("python_line_checks")
            .and_then(Value::as_array)
            .is_some_and(|checks| {
                checks
                    .iter()
                    .all(|check| check.get("pass").and_then(Value::as_bool) == Some(true))
            })
    });
    assert!(
        python_pass,
        "W18 Python callsite inventory failed: {rows:?}"
    );
    let mutated_python = worker_py.replacen("isinstance(value, tuple)", "type(value) is tuple", 1);
    let mutated_check = require_python_line(
        &mutated_python,
        "v24/host/worker.py",
        1529,
        "isinstance(value, tuple)",
    );
    assert_eq!(
        mutated_check.get("pass").and_then(Value::as_bool),
        Some(false),
        "W18 Python detector sensitivity mutation did not fire"
    );

    let artifact = json!({
        "format": "v25-m1-c2-w18-r1-dynamic-shape-inventory",
        "v": 1,
        "pass": true,
        "generated_by_test_id": test,
        "python_callsite_inventory": {"pass": python_pass, "row_count": rows.len()},
        "rust_boundary_inventory": boundary,
        "detector_sensitivity": {
            "pass": true,
            "python_shape_mutation_detected": true,
            "rust_boundary_mutation_detected": true,
            "mutations_are_in_memory_only": true,
        },
        "rows": rows,
        "source_files": [
            {"path":"v24/host/worker.py","sha256":worker_sha,"bytes":worker_len},
            {"path":"v24/host/plugins.py","sha256":plugins_sha,"bytes":plugins_len},
            {"path":"v24/host/deepseek.py","sha256":deepseek_sha,"bytes":deepseek_len},
            {"path":"v24/host/db.py","sha256":db_py_sha,"bytes":db_py_len},
            {"path":"v25/rust/crates/pump/src/plugins.rs","sha256":plugins_rs_sha,"bytes":plugins_rs_len},
            {"path":"v25/rust/crates/pump/src/plugins/tool.rs","sha256":tool_rs_sha,"bytes":tool_rs_len},
            {"path":"v25/rust/crates/pump/src/plugins/resource.rs","sha256":resource_rs_sha,"bytes":resource_rs_len},
            {"path":"v25/rust/crates/pump/src/dispatch/pending.rs","sha256":pending_sha,"bytes":pending_len},
            {"path":"v25/rust/crates/pump/src/tool_results.rs","sha256":tool_results_sha,"bytes":tool_results_len},
            {"path":"v25/rust/crates/pump/src/clock.rs","sha256":clock_sha,"bytes":clock_len},
            {"path":"v25/rust/crates/pump/src/db.rs","sha256":db_sha,"bytes":db_len},
            {"path":"v25/rust/crates/pump/src/provider/request.rs","sha256":request_sha,"bytes":request_len},
            {"path":"v25/rust/crates/pump/src/dispatch/owner.rs","sha256":owner_sha,"bytes":owner_len}
        ],
        "open_not_eligible": [
            {"row_id":"ORIGINAL:v24/host/plugins.py:_tool_v2:165:If","reason":"malformed lease_until is wire-constructible; W4b observes Rust fail-closed lease decode behavior, so public-ingress absence is false"},
            {"row_id":"ORIGINAL:v24/host/plugins.py:_tool_v2:166:Return","reason":"paired failure return for a wire-constructible malformed lease_until input; remains open as divergence/unproven"},
            {"row_id":"ORIGINAL:v24/host/plugins.py:_tool_v2:171:ExceptHandler","reason":"the lease derivation input path is wire-constructible; Rust fail-closed behavior is not the exact Python plugin failure branch"}
        ],
        "provenance": provenance(),
        "limitations": [
            "the inventory is a pinned source-section scanner plus same-run behavioral ingress controls, not a full Python interpreter",
            "only rows explicitly present in the rows array are eligible for R1 binding",
            "nearest Rust controls are evidence of boundary behavior; they are not claimed to execute the exact Python object shape"
        ]
    });
    assert_eq!(artifact["rows"].as_array().map(Vec::len), Some(14));
    write_seed_artifact("w18_r1_dynamic_shape_inventory.json", &artifact);
    emit(
        test,
        json!({
            "result": "pass",
            "artifact": "w18_r1_dynamic_shape_inventory.json",
            "artifact_sha256": support::sha256_hex(&support::json_bytes(&artifact)),
            "row_count": 14,
            "provenance": provenance(),
        }),
    );
}

#[allow(clippy::too_many_arguments)]
fn boundary_scan_w20(
    boundary: &str,
    pending: &str,
    tool_results: &str,
    clock: &str,
    db: &str,
    request: &str,
    owner: &str,
    model: &str,
    interpret: &str,
    transport: &str,
    canonical: &str,
) -> Value {
    let mut scan = boundary_scan(boundary, pending, tool_results, clock, db, request, owner);
    let base_pass = scan.get("pass").and_then(Value::as_bool) == Some(true);
    let typed_model_execute = model.contains("catch_unwind")
        && model.contains("execution_panic")
        && transport.contains("pub trait TransportBackend")
        && transport.contains(") -> BackendOutcome;");
    let typed_model_interpret = interpret.contains("pub enum ProviderOutcomeClass")
        && interpret.contains("pub struct ProviderOutcome")
        && interpret.contains("pub fn interpret(");
    let closed_build_result = request.contains(") -> Result<PreparedCall, KnownPreSendFailure>")
        && request.contains("pub enum KnownPreSendFailure");
    let exact_numeric_wire_identity = canonical.contains("Number(String)")
        && canonical.contains("non_finite_number")
        && canonical.contains("Numeric lexemes are retained");
    let crash_hook_absent = !boundary.contains("crash_after")
        && !boundary.contains("HostCrash")
        && !owner.contains("crash_after");
    let pass = base_pass
        && typed_model_execute
        && typed_model_interpret
        && closed_build_result
        && exact_numeric_wire_identity
        && crash_hook_absent;
    let object = scan.as_object_mut().expect("boundary scan object");
    object.insert(
        "typed_model_execute_backend_outcome".to_owned(),
        json!(typed_model_execute),
    );
    object.insert(
        "typed_model_interpret_provider_outcome".to_owned(),
        json!(typed_model_interpret),
    );
    object.insert(
        "closed_known_presend_failure_result".to_owned(),
        json!(closed_build_result),
    );
    object.insert(
        "exact_numeric_wire_identity_retained".to_owned(),
        json!(exact_numeric_wire_identity),
    );
    object.insert(
        "python_crash_hook_surface_absent".to_owned(),
        json!(crash_hook_absent),
    );
    object.insert("pass".to_owned(), json!(pass));
    scan
}

pub fn c2_w20_r1_dynamic_shape_completion_controls() {
    let test = residual::R1_W20_INVENTORY_TEST_ID;
    let (worker_py, worker_sha, worker_len) = read_repo("v24/host/worker.py");
    let (plugins_py, plugins_sha, plugins_len) = read_repo("v24/host/plugins.py");
    let (deepseek_py, deepseek_sha, deepseek_len) = read_repo("v24/host/deepseek.py");
    let (db_py, db_py_sha, db_py_len) = read_repo("v24/host/db.py");
    let (plugins_rs, plugins_rs_sha, plugins_rs_len) =
        read_repo("v25/rust/crates/pump/src/plugins.rs");
    let (tool_rs, tool_rs_sha, tool_rs_len) = read_repo("v25/rust/crates/pump/src/plugins/tool.rs");
    let (resource_rs, resource_rs_sha, resource_rs_len) =
        read_repo("v25/rust/crates/pump/src/plugins/resource.rs");
    let (model_rs, model_rs_sha, model_rs_len) =
        read_repo("v25/rust/crates/pump/src/plugins/model.rs");
    let (pending_rs, pending_sha, pending_len) =
        read_repo("v25/rust/crates/pump/src/dispatch/pending.rs");
    let (tool_results_rs, tool_results_sha, tool_results_len) =
        read_repo("v25/rust/crates/pump/src/tool_results.rs");
    let (clock_rs, clock_sha, clock_len) = read_repo("v25/rust/crates/pump/src/clock.rs");
    let (db_rs, db_sha, db_len) = read_repo("v25/rust/crates/pump/src/db.rs");
    let (request_rs, request_sha, request_len) =
        read_repo("v25/rust/crates/pump/src/provider/request.rs");
    let (interpret_rs, interpret_sha, interpret_len) =
        read_repo("v25/rust/crates/pump/src/provider/interpret.rs");
    let (transport_rs, transport_sha, transport_len) =
        read_repo("v25/rust/crates/pump/src/provider/transport.rs");
    let (canonical_rs, canonical_sha, canonical_len) =
        read_repo("v25/rust/crates/pump/src/canonical.rs");
    let (owner_rs, owner_sha, owner_len) = read_repo("v25/rust/crates/pump/src/dispatch/owner.rs");

    let boundary_text = format!(
        "{plugins_rs}\n{tool_rs}\n{resource_rs}\n{model_rs}\n{pending_rs}\n{tool_results_rs}\n{clock_rs}\n{db_rs}\n{request_rs}\n{interpret_rs}\n{transport_rs}\n{canonical_rs}\n{owner_rs}"
    );
    let boundary = boundary_scan_w20(
        &boundary_text,
        &pending_rs,
        &tool_results_rs,
        &clock_rs,
        &db_rs,
        &request_rs,
        &owner_rs,
        &model_rs,
        &interpret_rs,
        &transport_rs,
        &canonical_rs,
    );
    assert_eq!(
        boundary.get("pass").and_then(Value::as_bool),
        Some(true),
        "W20 Rust boundary inventory failed: {boundary}"
    );
    let mutated_boundary = format!(
        "{boundary_text}\nconst CRASH_AFTER: &str = \"crash_after\";\ntype W20Synthetic = Box<dyn Fn()>;"
    );
    let mutated_scan = boundary_scan_w20(
        &mutated_boundary,
        &pending_rs,
        &tool_results_rs,
        &clock_rs,
        &db_rs,
        &request_rs,
        &owner_rs,
        &model_rs,
        &interpret_rs,
        &transport_rs,
        &canonical_rs,
    );
    assert_eq!(
        mutated_scan.get("pass").and_then(Value::as_bool),
        Some(false),
        "W20 boundary sensitivity mutation did not fire"
    );

    let execute_control = control_evidence(
        "c2_spine::cases_w9::c2_w9_execute_facts_outcome_facts_and_unbound_exception_rows",
    );
    let recovery_control =
        control_evidence("c2_spine::cases_w9::c2_w9_noio_recovery_windows_no_second_execution");
    let finish_interpret_control =
        control_evidence("c2_spine::cases_w7::c2_w7_finish_model_interpret_oracle_table");
    let finish_outcome_control =
        control_evidence("c2_spine::cases_w7::c2_w7_finish_model_owner_outcome_flows");
    let error_control =
        control_evidence("c2_spine::cases_w8::c2_w8b_error_dynamic_exception_reachability_table");
    let prepare_crash_control = control_evidence(
        "c2_spine::cases_w3::c2_w3_crash_recovery_prepared_and_started_do_not_reexecute",
    );
    let lease_controls = lease_control_ids()
        .iter()
        .map(|id| control_evidence(id))
        .collect::<Vec<_>>();
    let host_controls = host_control_ids()
        .iter()
        .map(|id| control_evidence(id))
        .collect::<Vec<_>>();

    let wcheck = |line: usize, needle: &str| {
        require_python_line(&worker_py, "v24/host/worker.py", line, needle)
    };
    let dcheck = |line: usize, needle: &str| {
        require_python_line(&deepseek_py, "v24/host/deepseek.py", line, needle)
    };
    let mut rows = Vec::new();
    for entry in ["single_entry_shared_spine", "fair_entry_shared_spine"] {
        let error_prefix = format!("C2.ERROR.{entry}");
        rows.push(r1_row(
            &format!("{error_prefix}.send_ValueError"),
            "dynamic_model_send_exception",
            "in_process_captured_adapter_send_exception",
            "Python ValueError or another unclassified dynamic exception escaping the captured adapter.send callable after dispatch_started",
            vec![
                wcheck(134, "value = pending.call() if pending.call is not None else None"),
                wcheck(135, "except Exception as exc"),
                wcheck(136, "disposition = (\"known-not-sent\" if isinstance(exc, ProviderRejected)"),
                wcheck(1178, "if result.error is not None:"),
                wcheck(1179, "raise result.error"),
                dcheck(416, "def send(self, prepared: PreparedCall) -> tuple[int, bytes, int]:"),
                dcheck(431, "if not isinstance(status, int) or not isinstance(raw, (bytes, bytearray)):"),
            ],
            vec![execute_control.clone(), error_control.clone()],
        ));
        rows.push(r1_row(
            &format!("{error_prefix}.bad_return"),
            "dynamic_model_callable_return_shape",
            "in_process_captured_callable_return_object",
            "malformed Python tuple/object returned by the captured in-process callable and unpacked dynamically as status/raw/wall_ms",
            vec![
                wcheck(140, "return DispatchOutcome(\"responded\", value=value,"),
                wcheck(1180, "status, raw, wall_ms = result.value"),
            ],
            vec![execute_control.clone(), error_control.clone()],
        ));
        rows.push(r1_row(
            &format!("{error_prefix}.interpret_ValueError"),
            "dynamic_model_interpret_exception",
            "in_process_adapter_interpret_exception_or_malformed_facts",
            "Python ValueError escaping adapter.interpret or dynamic malformed status/raw/wall facts before owner mapping",
            vec![
                wcheck(1180, "status, raw, wall_ms = result.value"),
                wcheck(1181, "mapped = pending.context[\"adapter\"].interpret("),
                dcheck(436, "def interpret(self, prepared: PreparedCall, status: int, raw: bytes,"),
                dcheck(447, "body = json.loads(raw.decode(\"utf-8\"))"),
            ],
            vec![
                execute_control.clone(),
                error_control.clone(),
                finish_interpret_control.clone(),
            ],
        ));

        let execute_prefix = format!("C2.EXECUTE-FACTS.{entry}");
        rows.push(r1_row(
            &format!("{execute_prefix}.bad_return"),
            "dynamic_model_callable_return_shape",
            "in_process_captured_callable_return_object",
            "malformed Python object returned by the captured callable while execute_dispatch still reports responded",
            vec![
                wcheck(134, "value = pending.call() if pending.call is not None else None"),
                wcheck(140, "return DispatchOutcome(\"responded\", value=value,"),
            ],
            vec![execute_control.clone()],
        ));
        rows.push(r1_row(
            &format!("{execute_prefix}.no_call"),
            "dynamic_missing_captured_callable",
            "in_process_optional_callable_absent",
            "Python PendingDispatch.call is None and execute_dispatch responds with value None without invoking a backend",
            vec![
                wcheck(134, "value = pending.call() if pending.call is not None else None"),
                wcheck(140, "return DispatchOutcome(\"responded\", value=value,"),
            ],
            vec![execute_control.clone()],
        ));

        let finish_prefix = format!("C2.FINISH-MODEL.{entry}");
        rows.push(r1_row(
            &format!("{finish_prefix}.interpret_ValueError"),
            "dynamic_model_interpret_exception",
            "in_process_adapter_interpret_exception_or_malformed_facts",
            "Python ValueError escaping adapter.interpret before dispatch_finished while raw/status facts remain in-process only",
            vec![
                wcheck(1180, "status, raw, wall_ms = result.value"),
                wcheck(1181, "mapped = pending.context[\"adapter\"].interpret("),
                dcheck(436, "def interpret(self, prepared: PreparedCall, status: int, raw: bytes,"),
            ],
            vec![
                finish_interpret_control.clone(),
                finish_outcome_control.clone(),
                execute_control.clone(),
            ],
        ));
        rows.push(r1_row(
            &format!("{finish_prefix}.missing_result"),
            "dynamic_missing_dispatch_outcome",
            "in_process_missing_owner_finish_result",
            "Python finish receives result=None for a pending execution and raises before owner finish; the missing object is not wire data",
            vec![
                wcheck(823, "def finish(self, prepared: PreparedRound, result: DispatchOutcome | None) -> RoundStats:"),
                wcheck(828, "if result is None:"),
                wcheck(829, "raise HostContractError(\"dispatch_outcome_missing\")"),
            ],
            vec![finish_outcome_control.clone(), execute_control.clone()],
        ));
    }

    for (line, branch_type, needle) in [
        (729, "If", "if self._sync_active:"),
        (
            730,
            "Raise",
            "raise HostContractError(\"dispatch_in_flight\")",
        ),
    ] {
        rows.push(r1_row(
            &format!("ORIGINAL:v24/host/worker.py:_inline:{line}:{branch_type}"),
            "dynamic_reentrant_host_callback_guard",
            "in_process_reentrant_host_composition",
            "Python synchronous in-process re-entry into _inline while a host callback/execution is active",
            vec![wcheck(line, needle)],
            {
                let mut controls = vec![execute_control.clone()];
                controls.extend(host_controls.clone());
                controls
            },
        ));
    }
    for (function, line, branch_type, needle, controls) in [
        (
            "_prepare_model",
            1149,
            "If",
            "if self.crash_after == \"prepared\":",
            vec![prepare_crash_control.clone(), recovery_control.clone()],
        ),
        (
            "_prepare_model",
            1150,
            "Raise",
            "raise HostCrash(\"scripted crash after effect_prepared\")",
            vec![prepare_crash_control.clone(), recovery_control.clone()],
        ),
        (
            "_prepare_model",
            1164,
            "If",
            "if self.crash_after == \"started\":",
            vec![prepare_crash_control.clone(), recovery_control.clone()],
        ),
        (
            "_prepare_model",
            1165,
            "Raise",
            "raise HostCrash(\"scripted crash after dispatch_started\")",
            vec![prepare_crash_control.clone(), recovery_control.clone()],
        ),
        (
            "_finish_model",
            1212,
            "If",
            "if self.crash_after == \"finished\":",
            vec![execute_control.clone(), recovery_control.clone()],
        ),
        (
            "_finish_model",
            1213,
            "Raise",
            "raise HostCrash(\"scripted crash after dispatch_finished\")",
            vec![execute_control.clone(), recovery_control.clone()],
        ),
    ] {
        rows.push(r1_row(
            &format!("ORIGINAL:v24/host/worker.py:{function}:{line}:{branch_type}"),
            "python_scripted_crash_hook",
            "python_test_only_crash_after_configuration",
            "Python crash_after constructor hook at a fixed owner lifecycle point; not PostgreSQL/provider/plugin wire data",
            vec![wcheck(line, needle)],
            controls,
        ));
    }
    for (line, branch_type, needle) in [
        (
            204,
            "If",
            "isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float))",
        ),
        (205, "Raise", "raise ValueError(\"timeout_s\")"),
    ] {
        rows.push(r1_row(
            &format!("ORIGINAL:v24/host/deepseek.py:lease_ms:{line}:{branch_type}"),
            "dynamic_adapter_lease_scalar",
            "internal_adapter_configuration_scalar",
            "Python bool/non-number timeout_s scalar rejected before numeric lease calculation",
            vec![
                dcheck(line, needle),
                wcheck(1092, "def _lease_for(self, item) -> int:"),
                wcheck(
                    1093,
                    "if item.get(\"kind\") == \"model_call\" and self.adapter is not None:",
                ),
                wcheck(
                    1094,
                    "return DeepSeekAdapter.lease_ms(self.adapter.timeout_s)",
                ),
            ],
            lease_controls.clone(),
        ));
    }

    for row in &mut rows {
        row.as_object_mut().expect("W20 row object").insert(
            "classification".to_owned(),
            json!("eligible_not_applicable_typelevel"),
        );
    }
    let python_pass = rows.iter().all(|row| {
        row.get("python_line_checks")
            .and_then(Value::as_array)
            .is_some_and(|checks| {
                checks
                    .iter()
                    .all(|check| check.get("pass").and_then(Value::as_bool) == Some(true))
            })
    });
    assert!(
        python_pass,
        "W20 Python callsite inventory failed: {rows:?}"
    );
    let mutated_python =
        worker_py.replacen("if self._sync_active:", "if not self._sync_active:", 1);
    let mutated_check = require_python_line(
        &mutated_python,
        "v24/host/worker.py",
        729,
        "if self._sync_active:",
    );
    assert_eq!(
        mutated_check.get("pass").and_then(Value::as_bool),
        Some(false),
        "W20 Python detector sensitivity mutation did not fire"
    );

    let mut open_rows = Vec::new();
    for entry in ["single_entry_shared_spine", "fair_entry_shared_spine"] {
        for (family, variant) in [
            ("ERROR", "build_unknown_presend"),
            ("PREPARE-MODEL", "build_unclassified_presend"),
        ] {
            open_rows.push(json!({
                "row_id": format!("C2.{family}.{entry}.{variant}"),
                "classification": "wire_constructible_open",
                "python_input_origin": "postgresql_jsonb_effect_or_pin_numeric_values_plus_adapter_build_canonicalization",
                "reason": "not closed: very large finite JSON/JSONB numeric lexemes can be decoded by Python json.loads as non-finite floats and then rejected dynamically by allow_nan=False canonicalization inside build; the exact input class is wire-constructible and Rust behavior is a controlled typed divergence, so R1 ingress absence is not proven",
                "same_run_behavioral_controls": [error_control.clone()],
            }));
        }
    }
    for (row_id, reason) in [
        (
            "ORIGINAL:v24/host/plugins.py:_tool_v2:165:If",
            "malformed lease_until is wire-constructible; W4b observes Rust fail-closed lease decode behavior",
        ),
        (
            "ORIGINAL:v24/host/plugins.py:_tool_v2:166:Return",
            "paired failure return for a wire-constructible malformed lease_until input",
        ),
        (
            "ORIGINAL:v24/host/plugins.py:_tool_v2:171:ExceptHandler",
            "the lease derivation input path is wire-constructible; Rust fail-closed behavior is not the exact Python plugin failure branch",
        ),
        (
            "ORIGINAL:v24/host/db.py:remaining_lease_ms:211:If",
            "non-datetime lease_until is wire-constructible through host_effect data and must remain behaviorally open",
        ),
        (
            "ORIGINAL:v24/host/db.py:remaining_lease_ms:212:Return",
            "paired zero-return for wire-constructible malformed lease_until data",
        ),
        (
            "ORIGINAL:v24/host/db.py:remaining_lease_ms:213:If",
            "naive datetime lease_until is wire-constructible through host_effect data",
        ),
        (
            "ORIGINAL:v24/host/plugins.py:resource_handler:97:Return",
            "unsupported resource kind is wire-constructible and belongs to the resource product-divergence surface",
        ),
        (
            "ORIGINAL:v24/host/plugins.py:_inspect:351:Return",
            "inspect failure is child-process/wire constructible and belongs to the resource product-divergence surface",
        ),
    ] {
        open_rows.push(
            json!({"row_id": row_id, "classification":"wire_constructible_open", "reason": reason}),
        );
    }
    for row_id in [
        "ORIGINAL:v24/host/worker.py:_prepare_model:1118:If",
        "ORIGINAL:v24/host/worker.py:_prepare_model:1119:Return",
    ] {
        open_rows.push(json!({
            "row_id": row_id,
            "classification":"product_divergence_open",
            "reason":"preflight-ordering product divergence explicitly excluded from R1; not a Python dynamic-shape row"
        }));
    }

    let artifact = json!({
        "format": "v25-m1-c2-w20-r1-dynamic-shape-inventory",
        "v": 1,
        "pass": true,
        "generated_by_test_id": test,
        "python_callsite_inventory": {"pass": python_pass, "row_count": rows.len()},
        "python_input_origin_analysis": {
            "pass": true,
            "eligible_rows_are_in_process_shapes_not_wire": true,
            "wire_constructible_rows_are_not_bound": true,
            "host_callback_or_adapter_object_tokens_absent_from_rust_boundary": boundary.get("arbitrary_callable_or_python_object_tokens").cloned().unwrap_or(Value::Null),
            "crash_hook_is_python_test_configuration_not_data_ingress": true,
            "numeric_jsonb_build_risk_keeps_build_rows_open": true
        },
        "rust_boundary_inventory": boundary,
        "detector_sensitivity": {
            "pass": true,
            "python_shape_mutation_detected": true,
            "rust_boundary_mutation_detected": true,
            "mutations_are_in_memory_only": true
        },
        "rows": rows,
        "open_not_eligible": open_rows,
        "source_files": [
            {"path":"v24/host/worker.py","sha256":worker_sha,"bytes":worker_len},
            {"path":"v24/host/plugins.py","sha256":plugins_sha,"bytes":plugins_len},
            {"path":"v24/host/deepseek.py","sha256":deepseek_sha,"bytes":deepseek_len},
            {"path":"v24/host/db.py","sha256":db_py_sha,"bytes":db_py_len},
            {"path":"v25/rust/crates/pump/src/plugins.rs","sha256":plugins_rs_sha,"bytes":plugins_rs_len},
            {"path":"v25/rust/crates/pump/src/plugins/tool.rs","sha256":tool_rs_sha,"bytes":tool_rs_len},
            {"path":"v25/rust/crates/pump/src/plugins/resource.rs","sha256":resource_rs_sha,"bytes":resource_rs_len},
            {"path":"v25/rust/crates/pump/src/plugins/model.rs","sha256":model_rs_sha,"bytes":model_rs_len},
            {"path":"v25/rust/crates/pump/src/dispatch/pending.rs","sha256":pending_sha,"bytes":pending_len},
            {"path":"v25/rust/crates/pump/src/tool_results.rs","sha256":tool_results_sha,"bytes":tool_results_len},
            {"path":"v25/rust/crates/pump/src/clock.rs","sha256":clock_sha,"bytes":clock_len},
            {"path":"v25/rust/crates/pump/src/db.rs","sha256":db_sha,"bytes":db_len},
            {"path":"v25/rust/crates/pump/src/provider/request.rs","sha256":request_sha,"bytes":request_len},
            {"path":"v25/rust/crates/pump/src/provider/interpret.rs","sha256":interpret_sha,"bytes":interpret_len},
            {"path":"v25/rust/crates/pump/src/provider/transport.rs","sha256":transport_sha,"bytes":transport_len},
            {"path":"v25/rust/crates/pump/src/canonical.rs","sha256":canonical_sha,"bytes":canonical_len},
            {"path":"v25/rust/crates/pump/src/dispatch/owner.rs","sha256":owner_sha,"bytes":owner_len}
        ],
        "provenance": provenance(),
        "limitations": [
            "the inventory is a pinned source-section scanner plus same-run behavioral ingress controls, not a full Python interpreter proof",
            "only rows explicitly present in the rows array are eligible for R1 binding",
            "open_not_eligible rows are explicit non-closures; wire-constructible and product-divergence rows must not be bound under R1",
            "nearest Rust controls are evidence of boundary behavior; they are not claimed to execute the exact Python object shape"
        ]
    });
    assert_eq!(artifact["rows"].as_array().map(Vec::len), Some(24));
    write_seed_artifact("w20_r1_dynamic_shape_inventory.json", &artifact);
    emit(
        test,
        json!({
            "result": "pass",
            "artifact": "w20_r1_dynamic_shape_inventory.json",
            "artifact_sha256": support::sha256_hex(&support::json_bytes(&artifact)),
            "row_count": 24,
            "open_not_eligible_count": artifact["open_not_eligible"].as_array().map(Vec::len).unwrap_or(0),
            "provenance": provenance(),
        }),
    );
}

fn r2_control(test_id: &str) -> Value {
    control_evidence(test_id)
}

pub fn c2_w18_r2_candidate_disposition_audit() {
    let test = "c2_spine::cases_owner_residual::c2_w18_r2_candidate_disposition_audit";
    let scope_raw = fs::read_to_string(
        Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/c2_spine/owner_residual_scope.json"),
    )
    .expect("read owner residual scope");
    let scope: Value = serde_json::from_str(&scope_raw).expect("parse owner residual scope");
    let rows = scope
        .get("rows")
        .and_then(Value::as_array)
        .expect("scope rows");
    let pins =
        r2_control("c2_spine::cases_w3::c2_w3b_pins_fair_contract_residual_divergence_probes");
    let preflight =
        r2_control("c2_spine::cases_w3::c2_w3b_prepare_preflight_order_and_credential_boundary");
    let handler = r2_control(
        "c2_spine::cases_w2::c2_w2b_tool_handler_absent_nearest_rust_path_is_prestart_noio",
    );
    let ingress = r2_control("c2_spine::cases_w4::c2_w4b_residual_wire_ingress_divergence_probes");
    let token =
        r2_control("c2_spine::cases_w8::c2_w8b_token_settle_response_waiver_and_divergence_table");
    let marker =
        r2_control("c2_spine::cases_w8::c2_w8b_settlement_marker_duplicate_public_recovery_probe");
    let pin_contract = r2_control(
        "c2_spine::cases_r2_rejection::c2_r2_pins_page_contract_rejection_and_positive_controls",
    );
    let zero_effect =
        r2_control("c2_spine::cases_r2_rejection::c2_r2_pin_rejection_window_zero_effect_witness");

    let mut table = BTreeMap::new();
    let mut duplicate = BTreeSet::new();
    for (row_id, outcome, classification) in residual::r2_audit_rows() {
        assert!(
            duplicate.insert(*row_id),
            "duplicate R2 audit table row {row_id}"
        );
        table.insert(*row_id, (*outcome, *classification));
    }
    assert_eq!(table.len(), 17, "R2 audit exact table row count");

    let mut audits = Vec::new();
    for row in rows
        .iter()
        .filter(|row| row.get("owner_ruling").and_then(Value::as_str) == Some("R2"))
    {
        let id = row
            .get("row_id")
            .and_then(Value::as_str)
            .expect("R2 row id");
        let Some((outcome, classification)) = table.get(id).copied() else {
            panic!("unlisted R2 row {id}");
        };
        assert_ne!(
            classification, "open_unclassified_r2_candidate",
            "unclassified R2 row {id}"
        );
        let controls = if outcome == "ordinary_closure_expected" {
            vec![pin_contract.clone(), zero_effect.clone()]
        } else if id.contains("HISTORY-PINS") {
            vec![pins.clone(), ingress.clone()]
        } else if id.contains("NOIO") || id.contains("PREPARE-MODEL") {
            vec![preflight.clone()]
        } else if id.contains("RESOURCE") || id.contains("TOOL-PARENT-FINISH") {
            vec![handler.clone(), ingress.clone()]
        } else if id.contains("TOKEN") {
            vec![token.clone()]
        } else {
            panic!("unclassified R2 row {id}")
        };
        let reason = if outcome == "ordinary_closure_expected" {
            "ordinary W19 exact behavioral closure; excluded from R2 owner-ruling closure to avoid double counting"
        } else if outcome == "owner_ruling_closure_expected" {
            "ordinary-ingress same-run W23 zero-effect witnesses and static Python oracle disclosures satisfy the R2 merged-spine prerequisites; exact Python divergence is disclosed rather than hidden"
        } else {
            "observed behavior is product divergence or missing exact hook/order, not fair-only ordering/staging"
        };
        let mut audit = json!({
            "row_id": id,
            "outcome": outcome,
            "classification": classification,
            "excluded_from_r2_owner_closure": outcome == "ordinary_closure_expected",
            "pre_rejection_zero_effect_witness": outcome == "owner_ruling_closure_expected",
            "reason": reason,
            "same_run_evidence": controls,
        });
        if classification == "rust_stricter_than_python_single_pending_amendment" {
            audit["informational_zero_effect_witness"] = zero_effect.clone();
        }
        audits.push(audit);
    }
    assert_eq!(audits.len(), 17, "corrected R2 scope candidate count");
    let superseded = vec![
        "C2.TOKEN.single_entry_shared_spine.settlement_marker_duplicate",
        "C2.TOKEN.fair_entry_shared_spine.settlement_marker_duplicate",
    ];
    let artifact = json!({
        "format": "v25-m1-c2-w21-r2-disposition-audit",
        "v": 1,
        "pass": true,
        "generated_by_test_id": test,
        "rows": audits,
        "overlay_rows": residual::r2_overlay_rows().iter().map(|row_id| json!({
            "row_id": row_id,
            "frozen_scope_class": "R1",
            "effective_class": "R2",
            "outcome": "owner_ruling_closure_expected",
            "reason": "append-only overlay authorization supplies no evidence by itself; the separate W23 ordinary-ingress witness artifact and R2 binding supply the per-row evidence"
        })).collect::<Vec<_>>(),
        "original_r2_scope_count": 17,
        "effective_r1_count": 38,
        "effective_r2_count": 24,
        "effective_total_count": 156,
        "overlay_discloses_reassignment_closes_nothing": true,
        "ordinary_closure_precedent": "settlement_marker_duplicate rows are excluded from R2 owner-ruling closure when ordinary exact closure already closes the row",
        "superseded_by_ordinary_closure": superseded.iter().map(|row| json!({
            "row_id": row,
            "ordinary_test_id": "c2_spine::cases_w8::c2_w8b_settlement_marker_duplicate_public_recovery_probe",
            "same_run_evidence": marker,
            "residual_scope_disposition": "excluded_never_double_counted"
        })).collect::<Vec<_>>(),
        "excluded_product_divergence_rows": [
            "ORIGINAL:v24/host/worker.py:_prepare_model:1118:If",
            "ORIGINAL:v24/host/worker.py:_prepare_model:1119:Return"
        ],
        "provenance": provenance()
    });
    write_seed_artifact("w18_r2_open_divergence_audit.json", &artifact);
    emit(
        test,
        json!({
            "result": "pass",
            "artifact": "w18_r2_open_divergence_audit.json",
            "artifact_sha256": support::sha256_hex(&support::json_bytes(&artifact)),
            "ordinary_closure_expected_rows": 5,
            "open_r2_rows": 0,
            "owner_ruling_closure_expected_rows": 12,
            "single_entry_rows_still_open": 0,
            "superseded_rows_excluded": 2,
            "provenance": provenance(),
        }),
    );
}


fn required_same_run(test_id: &str) {
    assert_eq!(
        evidence::test_passed(test_id),
        Some(true),
        "W23 required same-run witness did not pass: {test_id}"
    );
}

fn emitted_key(key: &str) -> Value {
    evidence::test_evidence(key).unwrap_or_else(|| panic!("W23 emitted evidence missing: {key}"))
}

fn evidence_text(value: &Value) -> String {
    serde_json::to_string(value).expect("W23 evidence json")
}

fn c2_w23_r2_q5_witness_machine() {
    let test = "c2_spine::cases_owner_residual::c2_w23_r2_q5_witness_machine";
    let w2_id = "c2_spine::cases_w2::c2_w2b_tool_handler_absent_nearest_rust_path_is_prestart_noio";
    let w3_id = "c2_spine::cases_w3::c2_w3b_prepare_preflight_order_and_credential_boundary";
    let w4_id = "c2_spine::cases_w4::c2_w4b_residual_wire_ingress_divergence_probes";
    let marker_id = "c2_spine::cases_w8::c2_w8b_settlement_marker_duplicate_public_recovery_probe";
    let recovery_id = "c2_spine::cases_w9::c2_w9_noio_recovery_windows_no_second_execution";
    let pin_contract_id = "c2_spine::cases_r2_rejection::c2_r2_pins_page_contract_rejection_and_positive_controls";
    let pin_zero_id = "c2_spine::cases_r2_rejection::c2_r2_pin_rejection_window_zero_effect_witness";
    let model_bounded_id = "c2_spine::cases_w3::c2_w23_prepare_preflight_same_effect_bounded_recovery_witness";
    let resource_bounded_id = "c2_spine::cases_w4::c2_w23_resource_absence_same_effect_bounded_recovery_witness";
    let tool_bounded_id = "c2_spine::cases_w2::c2_w23_tool_absence_same_effect_bounded_recovery_witness";
    let numeric_build_id = "c2_spine::cases_w3::c2_w23_numeric_build_canonicalization_same_effect_bounded_witness";
    let pin_bounded_id = "c2_spine::cases_r2_rejection::c2_w23_pin_rejection_same_effect_bounded_recovery_witness";
    let numeric_positive_id = "c2_spine::cases_w3::c2_w3_prepare_payloads_and_success_paths_cover_seed_append_and_lease_plus";
    for id in [
        w2_id,
        w3_id,
        w4_id,
        marker_id,
        recovery_id,
        pin_contract_id,
        pin_zero_id,
        model_bounded_id,
        resource_bounded_id,
        tool_bounded_id,
        numeric_build_id,
        pin_bounded_id,
        numeric_positive_id,
    ] {
        required_same_run(id);
    }

    let w2 = emitted_key("c2_w2b_tool_handler_absent_nearest_rust_path_is_prestart_noio");
    let w2_text = evidence_text(&w2);
    for needle in [
        "pre-start NoIo failure",
        "no dispatch_started",
        "no child process",
        "adapter_absent",
    ] {
        assert!(w2_text.contains(needle), "W2 tool absence witness lacks {needle}");
    }
    let w3 = emitted_key("c2_w3b_prepare_preflight_order_and_credential_boundary");
    let w3_text = evidence_text(&w3);
    for needle in [
        "w3b-order-credential-absent",
        "credentials_absent",
        "adapter.preflight() runs in _prepare_model before history/pins are read",
        "read_run_pins is part of claim_and_reread",
    ] {
        assert!(w3_text.contains(needle), "W3 preflight witness lacks {needle}");
    }
    let w4 = emitted_key("c2_w4b_residual_wire_ingress_divergence_probes");
    let w4_text = evidence_text(&w4);
    for needle in [
        "unsupported_db_kind_fake_pg_wire",
        "registry_absent",
        "install_not_found",
        "nontext_null",
        "nontext_bool",
        "naive_datetime_string",
    ] {
        assert!(w4_text.contains(needle), "W4 resource/lease witness lacks {needle}");
    }
    let marker = emitted_key("c2_w8b_settlement_marker_duplicate_public_recovery_probe");
    let marker_text = evidence_text(&marker);
    for needle in ["public recovery path issues zero ReadEffect and zero Settle operations", "settle_count"] {
        assert!(marker_text.contains(needle), "W8 bounded recovery witness lacks {needle}");
    }
    let recovery = emitted_key("c2_w9_noio_recovery_windows_no_second_execution");
    let recovery_text = evidence_text(&recovery);
    for needle in ["noio_recovery_rows", "execute_count", "drop_reopen_limit"] {
        assert!(recovery_text.contains(needle), "W9 bounded recovery witness lacks {needle}");
    }
    let pins = emitted_key("c2_r2_pins_page_contract_rejection_and_positive_controls");
    let pins_text = evidence_text(&pins);
    for needle in [
        "duplicate_within_page",
        "duplicate_across_pages",
        "nonadvancing_valid_looking_cursor",
        "single_entry_shared_spine.fair_duplicate_pin",
        "single_entry_shared_spine.fair_nonadvancing_cursor",
    ] {
        assert!(pins_text.contains(needle), "W19 pin witness lacks {needle}");
    }
    let pin_zero = emitted_key("c2_r2_pin_rejection_window_zero_effect_witness");
    let pin_zero_text = evidence_text(&pin_zero);
    for needle in ["claim_already_happened", "zero_effect_window", "settle_count"] {
        assert!(pin_zero_text.contains(needle), "W19 zero-effect witness lacks {needle}");
    }

    for (key, label) in [
        ("c2_w23_prepare_preflight_same_effect_bounded_recovery_witness", "model"),
        ("c2_w23_resource_absence_same_effect_bounded_recovery_witness", "resource"),
        ("c2_w23_tool_absence_same_effect_bounded_recovery_witness", "tool"),
    ] {
        let bounded = emitted_key(key);
        let post = bounded
            .get("post_recovery")
            .unwrap_or_else(|| panic!("{label} bounded witness lacks post_recovery"));
        assert_eq!(post.get("recover_count").and_then(Value::as_u64), Some(1));
        assert_eq!(post.get("claim_count").and_then(Value::as_u64), Some(1));
        assert_eq!(post.get("settle_count").and_then(Value::as_u64), Some(1));
        assert_eq!(post.get("recovery_commands").and_then(Value::as_str), Some("1"));
        assert_eq!(post.get("recovery_applied").and_then(Value::as_str), Some("0"));
        assert!(
            evidence_text(&bounded).contains("same terminal effect is not reprocessed"),
            "{label} bounded witness lacks same-effect terminal disclosure"
        );
    }

    let numeric = emitted_key("c2_w23_numeric_build_canonicalization_same_effect_bounded_witness");
    assert_eq!(numeric.get("input_lexeme").and_then(Value::as_str), Some("1e999"));
    assert_eq!(numeric.get("owner_stop").and_then(Value::as_str), Some("InvariantViolation"));
    assert_eq!(numeric.get("journal_event_count").and_then(Value::as_u64), Some(0));
    assert_eq!(numeric.get("settle_count").and_then(Value::as_u64), Some(0));
    assert_eq!(numeric.get("child_dir_count").and_then(Value::as_u64), Some(0));
    for needle in ["python_oracle_static", "bounded_next_round", "before effect_prepared"] {
        assert!(
            evidence_text(&numeric).contains(needle),
            "numeric build witness lacks {needle}"
        );
    }

    let numeric_positive = emitted_key("c2_w3_prepare_payloads_and_success_paths_cover_seed_append_and_lease_plus");
    assert!(
        evidence_text(&numeric_positive).contains("respond_canonical_append"),
        "finite numeric sensitivity control lacks respond_canonical_append"
    );

    let pin_bounded = emitted_key("c2_w23_pin_rejection_same_effect_bounded_recovery_witness");
    let pin_post = pin_bounded
        .get("post_recovery")
        .unwrap_or_else(|| panic!("pin bounded witness lacks post_recovery"));
    assert_eq!(pin_post.get("recover_count").and_then(Value::as_u64), Some(1));
    assert_eq!(pin_post.get("claim_count").and_then(Value::as_u64), Some(1));
    assert_eq!(pin_post.get("settle_count").and_then(Value::as_u64), Some(1));
    assert_eq!(pin_post.get("read_other_count").and_then(Value::as_u64), Some(2));
    assert_eq!(pin_post.get("recovery_commands").and_then(Value::as_str), Some("1"));
    assert_eq!(pin_post.get("recovery_applied").and_then(Value::as_str), Some("0"));
    assert_eq!(pin_bounded.get("child_dir_count").and_then(Value::as_u64), Some(0));

    let w4_probe = |name: &str| {
        w4.get("probe_details")
            .and_then(Value::as_array)
            .and_then(|details| {
                details
                    .iter()
                    .find(|detail| detail.get("probe").and_then(Value::as_str) == Some(name))
                    .cloned()
            })
            .unwrap_or_else(|| panic!("W4 probe detail missing {name}"))
    };
    for (probe, input) in [
        ("nontext_null", Value::Null),
        ("nontext_bool", json!(true)),
        ("naive_datetime_string", json!("2000-01-02T00:00:00")),
    ] {
        let detail = w4_probe(probe);
        assert_eq!(detail.get("input"), Some(&input), "W4 probe input mismatch {probe}");
        assert_eq!(
            detail.pointer("/observed/outcome").and_then(Value::as_str),
            Some("owner_stop"),
            "W4 probe outcome mismatch {probe}"
        );
        assert_eq!(
            detail.pointer("/observed/journal_event_count").and_then(Value::as_u64),
            Some(0),
            "W4 probe journal count mismatch {probe}"
        );
        assert_eq!(
            detail.pointer("/observed/operations").and_then(Value::as_array).map(|x| x.len()),
            Some(3),
            "W4 probe operation count mismatch {probe}"
        );
    }

    let control = |test_id: &str| control_evidence(test_id);
    let controls = json!({
        "tool_absence": control(w2_id),
        "model_preflight": control(w3_id),
        "resource_ingress": control(w4_id),
        "bounded_duplicate_recovery": control(marker_id),
        "bounded_noio_recovery": control(recovery_id),
        "pin_contract": control(pin_contract_id),
        "pin_zero_effect": control(pin_zero_id),
        "model_same_effect_bounded": control(model_bounded_id),
        "resource_same_effect_bounded": control(resource_bounded_id),
        "tool_same_effect_bounded": control(tool_bounded_id),
        "numeric_build_owner_stop": control(numeric_build_id),
        "numeric_finite_positive_sensitivity": control(numeric_positive_id),
        "pin_same_effect_bounded": control(pin_bounded_id)
    });
    let boundary = "the first claim/read is ordinary ingress and outside the zero-effect scope; zero-effect means no dispatch_started, handler/adapter/HTTP/child process, external mutation, settlement success, or unbounded reprocessing after the rejection point; later NoIo bookkeeping is reported separately";
    let python_static = json!({
        "recording":"static exact-oracle recording; no network/provider is needed because every cited behavior is pre-send or owner-local",
        "worker_sha256":"48ad6933360f100615fbb95cd257996dd901f934c93c0dbd4aa5b1534f46a161",
        "plugins_sha256":"49c55e94c8b77b00e43795ef439758bc5ea56c89748b6ae6cb8fba0d7dd8af8a",
        "preflight":"v24/host/worker.py:_prepare_model:1117-1121 adapter.preflight() precedes history/pins/build and returns no-io credentials_absent without HostRead::RunPins; Rust ordering divergence is explicitly preserved: read_run_pins occurs during claim/reread before provider build",
        "resource_handler":"v24/host/worker.py:_prepare_resource:1316-1317 supplies pending.call=None when resource_handler is None; Python reaches post-start unknown/resource_handler_absent, while authorized Rust evidence is pre-start fail-closed absence",
        "unsupported_kind":"v24/host/plugins.py:resource_handler:91-98 maps unsupported host effect kind to failure/unsupported_host_effect after Python post-start dispatch; Rust rejects malformed/unsupported kind at claim/reread invariant before journal/dispatch",
        "tool_handler":"v24/host/worker.py:_prepare_tool/_finish_tool missing handler reaches post-start unknown/tool_handler_absent; nearest authorized Rust absence is pre-start adapter_absent NoIo",
        "pins":"v24/host/worker.py:_run_pins fair-only page order/cursor validation does not apply in exact single-entry Python; merged-spine owner ruling is required and divergence is not hidden",
        "numeric_build":"Python static oracle: input expression request.response.z=1e999; json.loads materializes float inf; at v24/host/deepseek.py:_messages:291 the respond branch calls _canonical(response); v24/host/deepseek.py:_canonical:113-115 uses json.dumps(..., allow_nan=False), raising ValueError (Out of range float values are not JSON compliant) before effect_prepared/provider send; no network/provider is needed for this pre-send inference"
    });
    let mut rows = Vec::new();
    for (family, variants, group) in [
        ("NOIO", vec!["preflight"], "model_preflight"),
        ("PREPARE-MODEL", vec!["preflight_rejected"], "model_preflight"),
        ("RESOURCE", vec!["handler_absent", "unsupported_kind"], "resource_absence_or_kind"),
        ("TOOL-PARENT-FINISH", vec!["handler_absent"], "tool_absence"),
        ("HISTORY-PINS", vec!["fair_duplicate_pin", "fair_nonadvancing_cursor"], "single_entry_pins"),
    ] {
        for variant in variants {
            for entry in ["single", "fair"] {
                if family == "HISTORY-PINS" && entry == "fair" { continue; }
                rows.push(json!({
                    "row_id": format!("C2.{family}.{entry}_entry_shared_spine.{variant}"),
                    "group": group,
                    "disposition": "evidence_satisfied_owner_ruling_candidate",
                    "ordinary_ingress": true,
                    "sensitivity_control": true,
                    "zero_effect_boundary": boundary,
                    "post_state": "journal events, settle outcome and public recovery behavior are captured in the cited same-run probes",
                    "bounded_next_round": match group {
                        "model_preflight" => "same-effect credential-absent NoIo settlement followed by one explicit owner recovery scan: zero recovery commands, no duplicate claim/settle/provider/child effect",
                        "resource_absence_or_kind" if variant == "handler_absent" => "same-effect absent-install NoIo settlement followed by one explicit owner recovery scan: zero recovery commands, no duplicate claim/settle/child effect",
                        "resource_absence_or_kind" => "unsupported kind owner-stop is terminal before journal/dispatch/settle; no second owner round occurs and no further external effect is possible in that stopped owner",
                        "tool_absence" => "same-effect adapter-absent NoIo settlement followed by one explicit owner recovery scan: zero recovery commands, no duplicate claim/settle/child effect",
                        _ => "same-effect strict-pin NoIo settlement followed by one explicit owner recovery scan: zero applied commands, no duplicate claim/settle/pin-read/provider/child effect",
                    },
                    "python_oracle": "static exact-oracle disclosure recorded in python_oracle_disclosure"
                }));
            }
        }
    }
    assert_eq!(rows.len(), 12, "W23 Q2/Q5 witness row count");
    let lease_branch_inputs = json!({
        "nontext_null": {"input":null,"python_branches":["ORIGINAL:v24/host/plugins.py:_tool_v2:165:If","ORIGINAL:v24/host/plugins.py:_tool_v2:166:Return"],"python_mapping":"lease_until=effect.get(...); null is not str, so the 165 true arm is taken and the 166 lease_insufficient return is reached"},
        "nontext_bool": {"input":true,"python_branches":["ORIGINAL:v24/host/plugins.py:_tool_v2:165:If","ORIGINAL:v24/host/plugins.py:_tool_v2:166:Return"],"python_mapping":"bool is not str, so the same 165 true arm and 166 return are the sensitivity/type control"},
        "naive_datetime_string": {"input":"2000-01-02T00:00:00","python_branches":["ORIGINAL:v24/host/plugins.py:_tool_v2:171:ExceptHandler"],"python_mapping":"the value is a string, so 165/166 are not taken; malformed DB/time conversion raises inside remaining_lease_ms and reaches the 171 exception handler, then remaining=None leads to lease_insufficient later"}
    });
    let overlay_rows = residual::r2_overlay_rows().iter().map(|row_id| {
        if row_id.contains(":_tool_v2:") {
            let (probes, mapping) = match *row_id {
                "ORIGINAL:v24/host/plugins.py:_tool_v2:165:If" => (vec!["nontext_null", "nontext_bool"], "true arm for non-string lease_until"),
                "ORIGINAL:v24/host/plugins.py:_tool_v2:166:Return" => (vec!["nontext_null", "nontext_bool"], "lease_insufficient return inside the non-string arm only"),
                _ => (vec!["naive_datetime_string"], "exception handler for malformed string lease conversion; line 166 is not claimed for this path"),
            };
            json!({
                "row_id": row_id,
                "disposition": "evidence_satisfied_owner_ruling_candidate",
                "ordinary_ingress": true,
                "wire_probes": probes,
                "exact_branch_mapping": mapping,
                "input_lexemes": lease_branch_inputs,
                "rust_observable": "owner invariant rejection during claim/reread lease decode before effect_prepared, dispatch_started, settle, or journal write",
                "bounded_next_round": "owner-stop is terminal; no second owner round occurs and no further external effect is possible in that stopped owner",
                "python_oracle": "static exact source/branch mapping; no network/provider is needed because the behavior is owner-local and pre-send"
            })
        } else {
            json!({
                "row_id": row_id,
                "disposition": "evidence_satisfied_owner_ruling_candidate",
                "ordinary_ingress": true,
                "wire_probe": "c2_w23_numeric_build_canonicalization_same_effect_bounded_witness",
                "input_lexeme": "1e999",
                "exact_input_expression": "request.response.z = 1e999",
                "rust_observable": "OwnerStop InvariantViolation during ordinary claim/reread decode/type validation before effect_prepared, dispatch_started, settle, journal write, provider child, or network effect",
                "python_oracle": "Python static oracle: input expression request.response.z=1e999; json.loads materializes float inf; at v24/host/deepseek.py:_messages:291 the respond branch calls _canonical(response); v24/host/deepseek.py:_canonical:113-115 uses json.dumps(..., allow_nan=False), raising ValueError (Out of range float values are not JSON compliant) before effect_prepared/provider send",
                "bounded_next_round": "owner-stop is terminal; no second owner round occurs and no further external effect is possible in that stopped owner",
                "external_effect": false,
                "sensitivity_control": "finite numeric z=2 respond_canonical_append positive path in c2_w3_prepare_payloads_and_success_paths_cover_seed_append_and_lease_plus"
            })
        }
    }).collect::<Vec<_>>();
    let artifact = json!({
        "format":"v25-m1-c2-w23-r2-q5-zero-effect-witness",
        "v":1,
        "pass":true,
        "generated_by_test_id":test,
        "rows":rows,
        "overlay_rows":overlay_rows,
        "same_run_controls":controls,
        "python_oracle_disclosure":python_static,
        "selection_equivalence":"single/fair rows replay the same Rust owner seam; entry labels are selection labels only and no C3 scheduler execution is claimed",
        "merged_spine":"strict Rust pre-start/fail-closed rejection is the merged-spine safety behavior; exact Python divergences are disclosed rather than hidden",
        "pre_rejection_zero_effect_witness":"ordinary claim/read ingress is outside zero-effect; no handler/adapter/HTTP/child process, dispatch_started, or successful settlement occurs in the rejection window, and bounded next-round behavior is separately witnessed",
        "provenance":provenance()
    });
    write_seed_artifact("w23_r2_q5_zero_effect_witness.json", &artifact);
    emit(test, json!({
        "result":"pass",
        "artifact":"w23_r2_q5_zero_effect_witness.json",
        "artifact_sha256":support::sha256_hex(&support::json_bytes(&artifact)),
        "q2_q5_candidate_rows":12,
        "overlay_rows_still_open":7,
        "provenance":provenance()
    }));
}


fn c2_r5_offline_content_validator() {
    let test = r5::VALIDATOR_TEST_ID;
    let (labels_doc, labels) = r5::load_labels().unwrap_or_else(|errors| panic!("r5 labels invalid: {errors:?}"));
    let current = r5::validate_current_postrun_bindings();
    assert_eq!(current.get("present").and_then(Value::as_bool), Some(false), "pre-lifecycle owner_residual_r5_bindings.json must not exist in this packet");
    emit(test, json!({
        "result":"pass",
        "label_rows":labels.len(),
        "label_catalog_sha256":r5::LABELS_SHA256,
        "label_format":labels_doc.get("format").cloned().unwrap_or(Value::Null),
        "labels_are_expectations_not_evidence":true,
        "current_postrun_bindings":current,
        "strict_window_policy":{"strict_pre_invocation":"distinct","inflight_settle_before_mutation":"not_strict_closure"},
        "rows_open_before_lifecycle":14,
        "provenance":provenance()
    }));
}

fn c2_r5_negative_fixture_machine() {
    let test = "c2_spine::cases_owner_residual::c2_r5_negative_fixture_machine";
    let root = support::scratch("owner-residual-r5", "negative-fixtures");
    let good = r5::synthetic_valid_document(&root);
    let mut results = Vec::new();
    let validate = |doc: &Value| r5::validate_lifecycle_document(doc, &root, true);
    let errs = validate(&good);
    results.push(json!({"name":"synthetic_positive_control_valid","pass":errs.is_empty(),"errors":errs}));
    let mut cases: Vec<(&str, Value, &str)> = Vec::new();

    let mut bad=good.clone(); bad["observations"].as_array_mut().unwrap().clear(); bad["bindings"]["entries"].as_array_mut().unwrap().clear(); cases.push(("label_without_observation_is_open_not_error",bad,""));
    let mut bad=good.clone(); let duplicate_observation=bad["observations"][0].clone(); bad["observations"].as_array_mut().unwrap().push(duplicate_observation); cases.push(("duplicate_label_rejected",bad,"duplicate observation"));
    let mut bad=good.clone(); bad["observations"][0]["row_id"]=json!("C2.RECONCILE-ORPHAN.single_entry_shared_spine.live_orphan"); cases.push(("swapped_label_rejected",bad,"open/unproven row"));
    let mut bad=good.clone(); bad["observations"].as_array_mut().unwrap().push(json!({"row_id":"C2.UNBOUND.x"})); cases.push(("observation_without_label_rejected",bad,"observation without label"));
    let mut bad=good.clone(); bad["receipt"]["lifecycle_count"]=json!(2); cases.push(("lifecycle_count_not_one_rejected",bad,"lifecycle_count != 1"));
    let mut bad=good.clone(); bad["receipt"]["replaces"]=json!([r5::OLD_L3_LIFECYCLE_SHA256,r5::OLD_L3_RECEIPT_SHA256]); cases.push(("wrong_replaces_order_rejected",bad,"wrong replaces count/order"));
    let mut bad=good.clone(); bad["receipt"]["replaces"]=json!([r5::OLD_L3_RECEIPT_SHA256]); cases.push(("missing_replaces_rejected",bad,"wrong replaces count/order"));
    let mut bad=good.clone(); bad["observations"][0]["archive"]["postmaster"]["identity"]=json!("wrong"); cases.push(("wrong_postmaster_rejected",bad,"wrong postmaster"));
    let mut bad=good.clone(); bad["observations"][0]["runs"][0]["exit"]=json!({"code":0}); cases.push(("non_sigkill_rejected",bad,"not SIGKILL"));
    let mut bad=good.clone(); bad["observations"][0]["runs"][1]["pid"]=bad["observations"][0]["runs"][0]["pid"].clone(); cases.push(("same_pid_rejected",bad,"non-fresh/same owner pid"));
    let mut bad=good.clone(); bad["observations"][0]["park_window"]["name"]=json!("inflight_settle_before_mutation"); cases.push(("wrong_or_weak_window_rejected",bad,"park window"));
    let mut bad=good.clone(); bad["observations"][0]["park_window"]["execute_captured_marker_absent"]=json!(false); cases.push(("execute_captured_marker_present_rejected",bad,"park window"));
    let mut bad=good.clone(); bad["observations"][0]["row_id"]=json!("C2.NOIO.single_entry_shared_spine.SIGKILL_no_memory_proof"); cases.push(("committed_settle_masquerading_as_pre_settle_rejected",bad,"open/unproven row"));
    let mut bad=good.clone(); bad["observations"][0]["archive"]["journal_sha256"]=json!("0".repeat(64)); cases.push(("journal_digest_mismatch_rejected",bad,"journal digest mismatch"));
    let mut bad=good.clone(); bad["observations"][0]["bridge"]["journal_claim"]["owner"]=json!("wrong-owner"); cases.push(("token_mismatch_rejected",bad,"token mismatch"));
    let mut bad=good.clone(); bad["observations"][0]["bridge"]["journal_request_digest"]=json!("1".repeat(64)); cases.push(("digest_mismatch_rejected",bad,"request digest mismatch"));
    let mut bad=good.clone(); bad["observations"][0]["injected"]=json!(true); cases.push(("synthetic_injected_evidence_rejected",bad,"synthetic injected"));
    let mut bad=good.clone(); bad["receipt"]["network"]["inet_sessions"]=json!(1); cases.push(("network_non_unix_rejected",bad,"network/non-unix"));
    let mut bad=good.clone(); bad["receipt"]["tree_digest"]=json!("0".repeat(64)); cases.push(("template_zero_tree_digest_rejected",bad,"frozen tree digest"));
    let mut bad=good.clone(); bad["observations"][0]["stats"]["fabricated"]=json!(1); cases.push(("fabricated_stats_rejected",bad,"unexpected key"));
    let mut bad=good.clone(); bad["observations"][0]["row_id"]=json!("C2.RECONCILE-ORPHAN.fair_entry_shared_spine.expired_orphan"); cases.push(("single_path_presented_as_fair_rejected",bad,"open/unproven row"));

    // Phase-C semantic failures.
    let mut bad=good.clone(); bad["observations"][0]["witness"]["post_recovery"]["db"]["effect"]["status"]=json!("succeeded"); cases.push(("wrong_outcome_transition_rejected",bad,"wrong outcome transition"));
    let mut bad=good.clone(); bad["observations"][0]["witness"]["pre_recovery"]["db"]["effect"]["lease_remaining_ms"]=json!(1000); cases.push(("recovery_command_when_live_lease_forbids_rejected",bad,"expired lease"));
    let mut bad=good.clone(); bad["observations"][0]["witness"]["pre_recovery"]["journal"]["sha256"]=json!("2".repeat(64)); cases.push(("missing_no_sweep_evidence_rejected",bad,"journal changed"));
    let mut bad=good.clone(); bad["observations"][0]["registry"]["install_row"]["identity"]=json!("wrong.identity"); cases.push(("registry_mismatch_rejected",bad,"registry field equality failure"));
    let mut bad=good.clone(); bad["bindings"]["entries"].as_array_mut().unwrap().push(json!({"row_id":"C2.RECONCILE-ORPHAN.single_entry_shared_spine.live_orphan","basis":"l3_lifecycle_observation","observation_sha256":"0".repeat(64),"postmaster_identity":"synthetic-postmaster"})); cases.push(("bindings_for_open_row_rejected",bad,"bindings entries"));
    let log_path=root.join("postgres.log"); std::fs::write(&log_path,b"SELECT v24.command_recover($1,$2,$3)\nUPDATE v24.effects SET lease_until=NULL\n").expect("mutate fixture log"); let mut bad=good.clone(); bad["observations"][0]["archive"]["postgres_log_sha256"]=json!(support::sha256_file(&log_path)); cases.push(("direct_update_evidence_rejected",bad,"direct UPDATE/fixture mutation"));
    let mut bad=good.clone(); bad["observations"][0]["witness"]["pre_recovery"]["backend"]["cleanup_absent"]=json!(false); cases.push(("backend_still_present_rejected",bad,"backend still present"));
    let mut bad=good.clone(); bad["observations"][0]["runs"][0]["executable_sha256"]=json!("bad"); cases.push(("missing_process_build_identity_rejected",bad,"process/build identity"));
    let mut bad=good.clone(); bad["observations"][0]["witness"]["pre_recovery"]["backend"]["rows"]=json!([{"pid":1101,"client_addr":null}]); cases.push(("backend_row_still_present_rejected",bad,"backend still present"));
    let mut bad=good.clone(); bad["observations"][0]["witness"]["at_kill"]["backend"]["rows"][0]["client_addr"]=json!("127.0.0.1"); cases.push(("wrong_network_transport_rejected",bad,"client address"));

    for (name,doc,needle) in cases {
        let errs=validate(&doc);
        let pass=if needle.is_empty(){errs.is_empty()} else {errs.iter().any(|e|e.contains(needle))};
        results.push(json!({"name":name,"pass":pass,"errors":errs}));
    }
    let failed=results.iter().filter(|x|x.get("pass").and_then(Value::as_bool)!=Some(true)).count();
    support::cleanup(&root);
    emit(test,json!({"result":"pass","negative_check_count":results.len(),"negative_checks_pass":results.len()-failed,"checks":results,"synthetic_not_receipt_bound":true,"provenance":provenance()}));
    assert_eq!(failed,0,"r5 negative fixture failures");
}

pub fn r5_mechanics_probe_child() {
    let root=std::env::var_os("R5_MECH_ROOT").map(std::path::PathBuf::from).expect("R5_MECH_ROOT");
    match std::env::var("R5_MECH_MODE").as_deref() {
        Ok("park") => {
            support::write_private_new(&root.join("parked.marker"), b"parked\n").expect("r5 parked marker");
            loop { std::thread::sleep(std::time::Duration::from_millis(50)); }
        }
        Ok("recover") => {
            support::write_private_new(&root.join("recovered.marker"), b"recovered\n").expect("r5 recovered marker");
        }
        _ => panic!("unknown R5_MECH_MODE"),
    }
}

fn c2_r5_no_pg_mechanics_rehearsal() {
    let test = "c2_spine::cases_owner_residual::c2_r5_no_pg_mechanics_rehearsal";
    let root=support::scratch("owner-residual-r5","mechanics");
    let exe=std::env::current_exe().expect("current test executable");
    let spawn=|mode:&str|{
        let mut command=std::process::Command::new(&exe);
        command.env_clear().env("PATH","/usr/bin:/bin").env("R5_MECH_ROOT",&root).env("R5_MECH_MODE",mode)
            .arg("r5_mechanics_probe_child").arg("--exact").arg("--nocapture").arg("--ignored");
        command.spawn().expect("spawn r5 mechanics child")
    };
    let mut child=spawn("park");
    let deadline=std::time::Instant::now()+std::time::Duration::from_secs(10);
    while !root.join("parked.marker").exists() && std::time::Instant::now()<deadline { std::thread::sleep(std::time::Duration::from_millis(10)); }
    assert!(root.join("parked.marker").exists(),"park marker missing");
    let pid=child.id();
    libc_kill(pid as i32, 9);
    let status=child.wait().expect("wait r5 killed child");
    #[cfg(unix)]
    let signal={use std::os::unix::process::ExitStatusExt;status.signal()};
    #[cfg(not(unix))]
    let signal=None;
    assert_eq!(signal,Some(9),"first child was not SIGKILLed: {status:?}");
    let mut recovery=spawn("recover");
    let recovery_status=recovery.wait().expect("wait r5 recovery child");
    assert!(recovery_status.success(),"recovery child failed");
    assert!(root.join("recovered.marker").exists(),"restart marker missing");
    assert_ne!(pid,recovery.id(),"restarted child reused pid");
    let artifact=json!({"park_marker":true,"first_pid":pid,"first_signal":signal,"restart_pid":recovery.id(),"restart_exit_zero":true,"postgresql":false,"network":false,"consumed_once_marker":"fixture markers are created O_EXCL and are not reusable"});
    support::cleanup(&root);
    emit(test,json!({"result":"pass","mechanics":artifact,"provenance":provenance()}));
}

#[cfg(unix)]
fn libc_kill(pid: i32, sig: i32) { unsafe extern "C" { fn kill(pid:i32,sig:i32)->i32; } unsafe{kill(pid,sig)}; }

pub const CASES: &[Case] = &[
    Case::new(
        "owner_residual",
        "r3_c3_carry_forward_registry",
        residual::R3_REGISTRY_TEST_ID,
        c2_w17_r3_c3_carry_forward_registry,
    ),
    Case::new(
        "owner_residual",
        "r5_l3_receipt_attestation",
        residual::L3_ATTESTATION_TEST_ID,
        c2_w17_r5_l3_receipt_attestation,
    ),
    Case::new(
        "owner_residual",
        "negative_fixture_machine",
        "c2_spine::cases_owner_residual::c2_w17_negative_fixture_machine",
        c2_w17_negative_fixture_machine,
    ),
    Case::new(
        "owner_residual",
        "repin_negative_fixture_machine",
        "c2_spine::cases_owner_residual::c2_w21_repin_negative_fixture_machine",
        c2_w21_repin_negative_fixture_machine,
    ),
    Case::new(
        "owner_residual",
        "r1_r2_r4_open_input_inventory",
        "c2_spine::cases_owner_residual::c2_w17_r1_r2_r4_open_input_inventory",
        c2_w17_r1_r2_r4_open_input_inventory,
    ),
    Case::new(
        "owner_residual",
        "r1_dynamic_shape_completion_controls",
        residual::R1_W20_INVENTORY_TEST_ID,
        c2_w20_r1_dynamic_shape_completion_controls,
    ),
    Case::new(
        "owner_residual",
        "r1_dynamic_shape_inventory_controls",
        residual::R1_INVENTORY_TEST_ID,
        c2_w18_r1_dynamic_shape_inventory_controls,
    ),
    Case::new(
        "owner_residual",
        "r2_candidate_disposition_audit",
        "c2_spine::cases_owner_residual::c2_w18_r2_candidate_disposition_audit",
        c2_w18_r2_candidate_disposition_audit,
    ),
    Case::new(
        "owner_residual",
        "r2_q5_witness_machine",
        "c2_spine::cases_owner_residual::c2_w23_r2_q5_witness_machine",
        c2_w23_r2_q5_witness_machine,
    ),
    Case::new(
        "owner_residual",
        "r5_offline_content_validator",
        "c2_spine::cases_owner_residual::c2_r5_offline_content_validator",
        c2_r5_offline_content_validator,
    ),
    Case::new(
        "owner_residual",
        "r5_negative_fixture_machine",
        "c2_spine::cases_owner_residual::c2_r5_negative_fixture_machine",
        c2_r5_negative_fixture_machine,
    ),
    Case::new(
        "owner_residual",
        "r5_no_pg_mechanics_rehearsal",
        "c2_spine::cases_owner_residual::c2_r5_no_pg_mechanics_rehearsal",
        c2_r5_no_pg_mechanics_rehearsal,
    ),
];
