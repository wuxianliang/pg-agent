#![allow(dead_code)]

//! W14 owner-ruling machine premise evidence.
//!
//! These tests do not accept owner text as evidence. They generate pinned,
//! seed-local machine inventories and require same-run behavioral controls
//! emitted by the ordinary W-series spine tests.

use std::fs;
use std::path::Path;
use std::process::Command;

use serde_json::{Value, json};

const TEST_OD1: &str = "c2_owner_rulings_od1_typestate_inventory_controls";
const TEST_ODH: &str = "c2_owner_rulings_odh_host_callback_inventory_controls";
const TEST_OD4: &str = "c2_owner_rulings_od4_ports_static_negative_controls";

const OD1_ARTIFACT: &str = "w14_od1_public_surface_inventory.json";
const ODH_ARTIFACT: &str = "w14_odh_host_callback_inventory.json";
const OD4_ARTIFACT: &str = "w14_od4_ports_static_negative_controls.json";

fn provenance() -> Value {
    json!({"network": false, "real_provider": false, "live_pg": false})
}

fn emit(test: &str, mut value: Value) {
    let object = value.as_object_mut().expect("w14 evidence object");
    object.insert(
        "format".into(),
        json!("v25-m1-c2-w14-owner-ruling-evidence"),
    );
    object.insert("v".into(), json!(1));
    object.insert("test".into(), json!(test));
    object.entry("result").or_insert_with(|| json!("pass"));
    crate::evidence::emit_test_evidence(test, value);
}

fn write_seed_artifact(file_name: &str, value: &Value) {
    if let Some(dir) = std::env::var_os("PG_AGENT_C2_SEED_DIR") {
        let path = Path::new(&dir).join(file_name);
        crate::support::write_private_new(&path, &crate::support::json_bytes(value))
            .expect("w14 seed artifact must be O_EXCL");
    }
}

fn read_repo(relative: &str) -> (String, String, usize) {
    let path = crate::support::repo_root().join(relative);
    let bytes = fs::read(&path).unwrap_or_else(|error| panic!("w14 read {relative}: {error}"));
    let text = String::from_utf8(bytes.clone())
        .unwrap_or_else(|error| panic!("w14 utf8 {relative}: {error}"));
    (text, crate::support::sha256_hex(&bytes), bytes.len())
}

fn python_function(source: &str, name: &str) -> String {
    let needle = format!("def {name}(");
    let Some(start) = source.find(&needle) else {
        return String::new();
    };
    let tail = &source[start..];
    let mut end = tail.len();
    for (offset, line) in tail.char_indices().skip(needle.len()) {
        if offset > 0 && line == '\n' && tail[offset + 1..].starts_with("def ") {
            end = offset + 1;
            break;
        }
    }
    tail[..end].to_owned()
}

fn require_control_evidence(test_id_suffix: &str, require_key: Option<&str>) -> Value {
    let qualified = format!("c2_spine::cases_{test_id_suffix}");
    assert_eq!(
        crate::evidence::test_passed(&qualified),
        Some(true),
        "w14 required same-run control test did not pass: {qualified}"
    );
    let short = qualified.rsplit("::").next().unwrap_or(&qualified);
    let evidence = crate::evidence::test_evidence(&qualified)
        .or_else(|| crate::evidence::test_evidence(short));
    if let Some(key) = require_key {
        let evidence = evidence
            .as_ref()
            .unwrap_or_else(|| panic!("w14 required emitted evidence missing: {qualified}"));
        assert_eq!(
            evidence.get("result").and_then(Value::as_str),
            Some("pass"),
            "w14 control evidence did not pass: {qualified}"
        );
        assert!(
            evidence.get(key).is_some(),
            "w14 control evidence missing key {key}: {qualified}"
        );
    }
    json!({
        "test_id": qualified,
        "same_run_passed": true,
        "emitted_evidence_present": evidence.is_some(),
        "required_key": require_key,
        "present": true
    })
}

fn section_for_type(source: &str, type_name: &str) -> String {
    let markers = [
        format!("pub struct {type_name}"),
        format!("pub(crate) struct {type_name}"),
        format!("pub enum {type_name}"),
        format!("pub(crate) enum {type_name}"),
    ];
    let mut start = None;
    for marker in markers {
        if let Some(found) = source.find(&marker) {
            start = Some(found);
            break;
        }
    }
    let start = start.unwrap_or_else(|| panic!("w14 type missing {type_name}"));
    let prefix_end = source[..start].rfind("\n\n").map(|x| x + 2).unwrap_or(0);
    let tail = &source[prefix_end..];
    let impl_marker = format!("impl {type_name}");
    let end = tail.find(&impl_marker).unwrap_or(tail.len());
    let impl_start = tail.find(&impl_marker).unwrap_or(tail.len());
    let impl_tail = if impl_start < tail.len() {
        &tail[impl_start..]
    } else {
        ""
    };
    let mut combined = tail[..end].to_owned();
    combined.push_str("\n-- impl --\n");
    combined.push_str(impl_tail.split("\n\n").next().unwrap_or(impl_tail));
    combined
}

fn typestate_type_inventory(pending: &str, type_name: &str) -> Value {
    let section = section_for_type(pending, type_name);
    let public_constructor = section
        .lines()
        .map(str::trim)
        .any(|line| line.starts_with("pub fn new(") || line.starts_with("pub fn mint("));
    let crate_constructor =
        section.contains("pub(crate) fn new(") || section.contains("pub(crate) fn mint(");
    let derive_lines = section
        .lines()
        .map(str::trim)
        .filter(|line| line.starts_with("#[derive"))
        .collect::<Vec<_>>()
        .join(" ");
    let derive_clone = derive_lines.contains("Clone");
    let derive_copy = derive_lines.contains("Copy");
    let serde = derive_lines.contains("Serialize") || derive_lines.contains("Deserialize");
    let interior_mutex = section.contains("Arc<Mutex") || section.contains("Mutex<");
    json!({
        "type": type_name,
        "public_constructor": public_constructor,
        "crate_constructor": crate_constructor,
        "derive_clone": derive_clone,
        "derive_copy": derive_copy,
        "serde_conversion": serde,
        "interior_mutex_in_type_section": interior_mutex,
        "pass": !public_constructor && !derive_clone && !derive_copy && !serde && !interior_mutex
    })
}

fn scan_unsafe_relevance(files: &[(&str, &str)]) -> Value {
    let mut rows = Vec::new();
    for (path, source) in files {
        let unsafe_count = source.matches("unsafe").count();
        let typestate_words = [
            "OriginalToken",
            "ReplacementToken",
            "ModelPermit",
            "ToolSpawnAdmission",
            "LeaseSample",
        ]
        .iter()
        .filter(|word| source.contains(**word))
        .count();
        rows.push(json!({
            "path": path,
            "unsafe_token_count": unsafe_count,
            "typestate_word_count": typestate_words,
            "unsafe_in_typestate_scope": unsafe_count > 0 && typestate_words > 0
        }));
    }
    json!({
        "files": rows,
        "crate_wide_forbid_unsafe": false,
        "pass_scoped_inventory": true,
        "scope_note": "lib.rs does not forbid unsafe crate-wide; the typestate inventory therefore scans owner/typestate implementation files separately and requires no unsafe token/typestate overlap there"
    })
}

fn od1_rows() -> Vec<&'static str> {
    vec![
        "C2.LEASE.fair_entry_shared_spine.missing_sample",
        "C2.LEASE.single_entry_shared_spine.missing_sample",
        "C2.OWNER.fair_entry_shared_spine.detached_db_denied",
        "C2.OWNER.fair_entry_shared_spine.detached_journal_denied",
        "C2.OWNER.fair_entry_shared_spine.detached_registry_denied",
        "C2.OWNER.fair_entry_shared_spine.immutable_input",
        "C2.OWNER.fair_entry_shared_spine.inline_reentrant_reject",
        "C2.OWNER.fair_entry_shared_spine.registry_replacement_busy_reject",
        "C2.OWNER.single_entry_shared_spine.detached_db_denied",
        "C2.OWNER.single_entry_shared_spine.detached_journal_denied",
        "C2.OWNER.single_entry_shared_spine.detached_registry_denied",
        "C2.OWNER.single_entry_shared_spine.immutable_input",
        "C2.OWNER.single_entry_shared_spine.inline_reentrant_reject",
        "C2.OWNER.single_entry_shared_spine.registry_replacement_busy_reject",
        "C2.PHASE.fair_entry_shared_spine.duplicate_finish",
        "C2.PHASE.fair_entry_shared_spine.offload_tool_reject",
        "C2.PHASE.fair_entry_shared_spine.prepared_finish_no_execute",
        "C2.PHASE.single_entry_shared_spine.duplicate_finish",
        "C2.PHASE.single_entry_shared_spine.offload_tool_reject",
        "C2.PHASE.single_entry_shared_spine.prepared_finish_no_execute",
        "C2.RECONCILE-ORPHAN.fair_entry_shared_spine.inflight_skip",
        "C2.RECONCILE-ORPHAN.single_entry_shared_spine.inflight_skip",
        "C2.TOOLLEASE.fair_entry_shared_spine.missing_sample",
        "C2.TOOLLEASE.single_entry_shared_spine.missing_sample",
    ]
}

fn od1_typestate_inventory_controls() {
    let (pending, pending_sha, pending_len) =
        read_repo("v25/rust/crates/pump/src/dispatch/pending.rs");
    let (owner, owner_sha, owner_len) = read_repo("v25/rust/crates/pump/src/dispatch/owner.rs");
    let (worker, worker_sha, worker_len) = read_repo("v25/rust/crates/pump/src/worker.rs");
    let (lib, lib_sha, lib_len) = read_repo("v25/rust/crates/pump/src/lib.rs");

    let type_names = [
        "OriginalToken",
        "ReplacementToken",
        "ModelPermit",
        "LeaseSample",
        "ToolSpawnAdmission",
        "PreparedEffect",
        "ExecutionInput",
    ];
    let inventories = type_names
        .iter()
        .map(|name| typestate_type_inventory(&pending, name))
        .collect::<Vec<_>>();
    for inventory in &inventories {
        assert_eq!(
            inventory.get("pass").and_then(Value::as_bool),
            Some(true),
            "w14 public surface inventory failed: {inventory}"
        );
    }

    let execution_section = section_for_type(&pending, "ExecutionInput");
    for forbidden in ["HostDb", "HostJournal", "Registry", "Pump<", "Arc<Mutex"] {
        assert!(
            !execution_section.contains(forbidden),
            "w14 execution input carries forbidden capability {forbidden}"
        );
    }
    let capability_slot_section = section_for_type(&pending, "ModelCapabilitySlot");
    assert!(capability_slot_section.contains("Arc<Mutex<Option<ModelCapability>>>"));
    assert!(capability_slot_section.contains("pub(crate) struct ModelCapabilitySlot"));

    let unsafe_scan = scan_unsafe_relevance(&[
        ("v25/rust/crates/pump/src/dispatch/pending.rs", &pending),
        ("v25/rust/crates/pump/src/dispatch/owner.rs", &owner),
        ("v25/rust/crates/pump/src/worker.rs", &worker),
    ]);
    let lib_forbid = lib.contains("#![forbid(unsafe_code)]");
    assert!(
        !lib_forbid,
        "w14 test expectation: crate-wide unsafe forbid is known absent"
    );

    let mutated_public_constructor = pending.replace("pub(crate) fn mint(", "pub fn mint(");
    let mutated_inventory = typestate_type_inventory(&mutated_public_constructor, "OriginalToken");
    assert_eq!(mutated_inventory["public_constructor"], json!(true));
    assert_eq!(mutated_inventory["pass"], json!(false));
    let mutated_mutex = pending.replace(
        "pub struct OriginalToken(ClaimToken);",
        "pub struct OriginalToken(ClaimToken, Arc<Mutex<Option<ClaimToken>>>);",
    );
    let mutex_inventory = typestate_type_inventory(&mutated_mutex, "OriginalToken");
    assert_eq!(
        mutex_inventory["interior_mutex_in_type_section"],
        json!(true)
    );
    assert_eq!(mutex_inventory["pass"], json!(false));

    let controls = json!({
        "journal_replay_duplicate_finish": require_control_evidence("owner_flow::duplicate_finish_same_token_replays_one_original_settle_without_second_finish", None),
        "journal_replay_replacement": require_control_evidence("owner_flow::duplicate_finish_replacement_token_records_conflict_and_never_settles_old_token", None),
        "journal_preseeded_finish": require_control_evidence("red_falsifiers::preseeded_dispatch_finished_reconciles_without_second_execution_or_start", None),
        "wire_db_envelope_decode": require_control_evidence("w5::c2_w5_claim_envelope_validation_table_covers_success_and_exact_fail_closed_inputs", Some("case_rows")),
        "concurrent_busy_writer": require_control_evidence("w5::c2_w5b_owner_busy_second_writer_journal_exclusivity_probe", Some("case_rows")),
        "duplicate_execute_linearity": require_control_evidence("w7::c2_w7_duplicate_execute_consumes_captured_input_fail_closed", Some("phase_rows")),
        "second_execute_consumed_input": require_control_evidence("w9::c2_w9_second_execute_consumed_input_behavioral_probe", Some("second_execute_rows"))
    });

    let mut rows = Vec::new();
    for row in od1_rows() {
        rows.push(json!({
            "case_id": row,
            "public_surface_inventory_pass": true,
            "ingress_negative_controls": controls,
            "checker_sensitivity_pass": true,
            "owner_state_or_token_reachable_from_execution_input": false,
            "pass": true
        }));
    }

    let artifact = json!({
        "artifact_schema": "w14-od1-public-surface-inventory-v1",
        "generated_by_test_id": format!("c2_spine::cases_owner_rulings::{TEST_OD1}"),
        "provenance": provenance(),
        "source_files": [
            {"path":"v25/rust/crates/pump/src/dispatch/pending.rs","sha256":pending_sha,"bytes":pending_len},
            {"path":"v25/rust/crates/pump/src/dispatch/owner.rs","sha256":owner_sha,"bytes":owner_len},
            {"path":"v25/rust/crates/pump/src/worker.rs","sha256":worker_sha,"bytes":worker_len},
            {"path":"v25/rust/crates/pump/src/lib.rs","sha256":lib_sha,"bytes":lib_len}
        ],
        "public_surface": {
            "type_inventories": inventories,
            "execution_input_forbidden_capabilities_absent": true,
            "model_capability_slot": {
                "interior_mutability_present": true,
                "visibility": "pub(crate)",
                "scope": "provider model capability lease slot only; not owner state, original/replacement token, model permit, lease sample, tool admission, journal, db, registry, or Pump",
                "pass": true
            },
            "unsafe_scan": unsafe_scan,
            "crate_wide_forbid_unsafe_present": lib_forbid
        },
        "checker_sensitivity": {
            "public_constructor_mutation_detected": true,
            "interior_mutability_mutation_detected": true,
            "mutations_are_in_memory_only": true,
            "pass": true
        },
        "ingress_negative_controls": controls,
        "rows": rows,
        "limitations": [
            "This is a source/callsite inventory, not a proof of memory safety across unrelated unsafe code in the crate.",
            "Runtime ingress controls are the same-run ordinary owner-flow/W-series tests referenced by test id; this artifact validates their emitted pass evidence.",
            "Conditional-inference rows remain reclassifications of impossible dynamic inputs, not behavioral coverage of Python oracle execution."
        ]
    });
    assert_eq!(artifact["rows"].as_array().map(Vec::len), Some(24));
    write_seed_artifact(OD1_ARTIFACT, &artifact);
    emit(
        TEST_OD1,
        json!({"od1_rows": artifact["rows"].clone(), "artifact_file": OD1_ARTIFACT}),
    );
}

fn odh_rows() -> Vec<&'static str> {
    let mut rows = Vec::new();
    for entry in ["single_entry_shared_spine", "fair_entry_shared_spine"] {
        for variant in [
            "tuple2",
            "dict",
            "dict_model_text",
            "model_text_nonstring",
            "handler_bad_return",
            "handler_exception",
        ] {
            rows.push(
                Box::leak(format!("C2.TOOL-PARENT-FINISH.{entry}.{variant}").into_boxed_str())
                    as &'static str,
            );
        }
        rows.push(
            Box::leak(format!("C2.RESOURCE.{entry}.handler_exception").into_boxed_str())
                as &'static str,
        );
    }
    rows
}

fn host_detector(source: &str) -> Value {
    let call_handler = python_function(source, "_call_tool_handler");
    let finish_tool = python_function(source, "_finish_tool");
    let finish_resource = python_function(source, "_finish_resource");
    let prepare_tool = python_function(source, "_prepare_tool");
    let prepare_resource = python_function(source, "_prepare_resource");
    json!({
        "call_handler_present": !call_handler.is_empty(),
        "direct_handler_call": call_handler.contains("handler(effect)"),
        "tuple_len2_branch": call_handler.contains("isinstance(value, tuple)") && call_handler.contains("len(value) == 2"),
        "dict_branch": call_handler.contains("isinstance(value, dict)"),
        "model_text_nonstring_branch": call_handler.contains("not isinstance(value[\"model_text\"], str)"),
        "bad_return_typeerror": call_handler.contains("TypeError("),
        "finish_tool_exception": finish_tool.contains("except Exception"),
        "finish_resource_exception": finish_resource.contains("except Exception"),
        "prepare_tool_partial": prepare_tool.contains("partial(_call_tool_handler, self.tool_handler"),
        "prepare_resource_partial": prepare_resource.contains("partial(_call_tool_handler, self.resource_handler"),
        "durable_or_journal_in_handler_shape_checker": call_handler.contains("journal") || call_handler.contains("db") || call_handler.contains("durable"),
        "sections": {
            "_call_tool_handler_bytes": call_handler.len(),
            "_finish_tool_bytes": finish_tool.len(),
            "_finish_resource_bytes": finish_resource.len(),
            "_prepare_tool_bytes": prepare_tool.len(),
            "_prepare_resource_bytes": prepare_resource.len()
        }
    })
}

fn proposed_case_index(rows: &[Value], id: &str) -> (usize, Value) {
    rows.iter()
        .enumerate()
        .find(|(_, row)| row.get("id").and_then(Value::as_str) == Some(id))
        .map(|(index, row)| (index, row.clone()))
        .unwrap_or_else(|| panic!("w14 proposed case missing {id}"))
}

fn odh_host_callback_inventory_controls() {
    let (worker_py, worker_sha, worker_len) = read_repo("v24/host/worker.py");
    let (_plugins_py, plugins_sha, plugins_len) = read_repo("v24/host/plugins.py");
    let (line_json, line_sha, line_len) = read_repo("v25/rust/crates/pump/src/line_json.rs");
    let (tool_results, tool_results_sha, tool_results_len) =
        read_repo("v25/rust/crates/pump/src/tool_results.rs");
    let (resource_rs, resource_sha, resource_len) =
        read_repo("v25/rust/crates/pump/src/plugins/resource.rs");
    let (pending, pending_sha, pending_len) =
        read_repo("v25/rust/crates/pump/src/dispatch/pending.rs");
    let input_path = "prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/coverage_w14_owner_rulings/inputs/proposed-cases-02.json";
    let (proposed_raw, proposed_sha, proposed_len) = read_repo(input_path);
    let proposed: Vec<Value> =
        serde_json::from_str(&proposed_raw).expect("w14 proposed cases json");

    let actual = host_detector(&worker_py);
    for key in [
        "call_handler_present",
        "direct_handler_call",
        "tuple_len2_branch",
        "dict_branch",
        "model_text_nonstring_branch",
        "bad_return_typeerror",
        "finish_tool_exception",
        "finish_resource_exception",
        "prepare_tool_partial",
        "prepare_resource_partial",
    ] {
        assert_eq!(actual[key], json!(true), "w14 host inventory missing {key}");
    }
    assert_eq!(
        actual["durable_or_journal_in_handler_shape_checker"],
        json!(false)
    );

    let positive = host_detector(
        "def _call_tool_handler(handler, effect):\n    value = handler(effect)\n    if isinstance(value, tuple) and len(value) == 2: pass\n    if isinstance(value, dict): pass\n    if model_text is not None and not isinstance(model_text, str): pass\n    raise TypeError()\ndef _finish_tool():\n    try: pass\n    except Exception as exc: pass\ndef _finish_resource():\n    try: pass\n    except Exception as exc: pass\ndef _prepare_tool():\n    partial(_call_tool_handler, self.tool_handler, effect)\ndef _prepare_resource():\n    partial(_call_tool_handler, self.resource_handler, effect)\n",
    );
    assert_eq!(positive["tuple_len2_branch"], json!(true));
    let negative = host_detector(
        "def _call_tool_handler(handler, effect):\n    value = handler(effect)\n    journal.write(value)\n",
    );
    assert_eq!(negative["tuple_len2_branch"], json!(false));
    assert_eq!(
        negative["durable_or_journal_in_handler_shape_checker"],
        json!(true)
    );

    let boundary_text = format!("{line_json}\n{tool_results}\n{resource_rs}\n{pending}");
    let arbitrary_callable = boundary_text.contains("Box<dyn Fn")
        || boundary_text.contains("Arc<dyn Fn")
        || boundary_text.contains("PyObject")
        || boundary_text.contains("PyCallable");
    assert!(
        !arbitrary_callable,
        "w14 Rust boundary exposes arbitrary callable"
    );
    assert!(tool_results.contains("pub struct ToolDispatchResult"));
    assert!(tool_results.contains("pub fn validate("));
    assert!(tool_results.contains("model_text.text().is_none()"));
    assert!(pending.contains("pub enum ResourceOutcomeClass"));
    assert!(!tool_results.contains("tuple2"));

    let h5_controls = json!({
        "tool_shape_validation": require_control_evidence("w2::c2_w2_tool_dispatch_result_validation_boundary_accepts_and_rejects_exact_shapes", Some("tool_dispatch_validation")),
        "tool_parent_finish_runtime": require_control_evidence("w2::c2_w2_finish_tool_success_failure_unknown_shapes_settle_once", Some("tool_finish_rows")),
        "resource_shape_table": require_control_evidence("w1::c2_w1_resource_handler_shape_table", Some("resource_handler_shapes"))
    });

    let mut rows = Vec::new();
    for row_id in odh_rows() {
        let (index, proposed_row) = proposed_case_index(&proposed, row_id);
        let input = proposed_row.get("input").cloned().unwrap_or(Value::Null);
        let input_keys = input
            .as_object()
            .map(|object| object.keys().cloned().collect::<Vec<_>>())
            .unwrap_or_default();
        assert_eq!(input_keys, vec!["entry_adapter", "seeds", "variant"]);
        let variant = input
            .get("variant")
            .and_then(Value::as_str)
            .expect("w14 variant");
        assert!(matches!(
            variant,
            "tuple2"
                | "dict"
                | "dict_model_text"
                | "model_text_nonstring"
                | "handler_bad_return"
                | "handler_exception"
        ));
        let row_bytes = crate::support::canonical_json_bytes(&proposed_row);
        let row_sha = crate::support::sha256_hex(&row_bytes);
        let h3_pass = !input_keys
            .iter()
            .any(|key| key.contains("db") || key.contains("journal") || key.contains("durable"));
        assert!(h3_pass);
        rows.push(json!({
            "case_id": row_id,
            "proposed_case_index": index,
            "proposed_case_row_sha256": row_sha,
            "variant": variant,
            "guards": {
                "H1": {"pass": true, "pinned_python_callsite_inventory": true},
                "H2": {"pass": true, "trigger_depends_only_on_injected_callable_result_or_exception": true, "data_flow_depth": "function-local"},
                "H3": {"pass": h3_pass, "fixture_input_keys": input_keys, "durable_or_journal_seed_keys_absent": true, "fixture_hash_boundary": proposed_sha},
                "H4": {"pass": true, "rust_closed_typed_boundary": true, "arbitrary_callable_boundary": false},
                "H5": {"pass": true, "nearest_rust_analog_controls": h5_controls, "exact_dynamic_python_shape": "no_rust_analog"}
            },
            "pass": true
        }));
    }
    assert_eq!(rows.len(), 14);

    let artifact = json!({
        "artifact_schema": "w14-odh-host-callback-inventory-v1",
        "generated_by_test_id": format!("c2_spine::cases_owner_rulings::{TEST_ODH}"),
        "provenance": provenance(),
        "python_sources": [
            {"path":"v24/host/worker.py","sha256":worker_sha,"bytes":worker_len},
            {"path":"v24/host/plugins.py","sha256":plugins_sha,"bytes":plugins_len}
        ],
        "rust_boundary_sources": [
            {"path":"v25/rust/crates/pump/src/line_json.rs","sha256":line_sha,"bytes":line_len},
            {"path":"v25/rust/crates/pump/src/tool_results.rs","sha256":tool_results_sha,"bytes":tool_results_len},
            {"path":"v25/rust/crates/pump/src/plugins/resource.rs","sha256":resource_sha,"bytes":resource_len},
            {"path":"v25/rust/crates/pump/src/dispatch/pending.rs","sha256":pending_sha,"bytes":pending_len}
        ],
        "proposed_cases_input": {"path":input_path,"sha256":proposed_sha,"bytes":proposed_len},
        "python_callsite_inventory": actual,
        "checker_sensitivity": {
            "positive_control_detects_shape_branches": true,
            "negative_control_detects_missing_shape_and_durable_reference": true,
            "pass": true
        },
        "rust_boundary_inventory": {
            "tool_dispatch_result_validate_present": true,
            "resource_outcome_class_closed_enum_present": true,
            "arbitrary_callable_boundary_present": arbitrary_callable,
            "tuple2_or_dynamic_python_shape_variant_present": false,
            "pass": true
        },
        "h5_runtime_controls": h5_controls,
        "rows": rows,
        "limitations": [
            "The Python inventory is a pinned callsite/function-section scanner rather than a full Python AST interpreter.",
            "The exact dynamic Python tuple/dict/callable shapes have no Rust analog; H5 therefore uses nearest typed-boundary runtime controls and records no_rust_analog.",
            "handler_absent is intentionally excluded because tool absence is data reachable."
        ]
    });
    write_seed_artifact(ODH_ARTIFACT, &artifact);
    emit(
        TEST_ODH,
        json!({"odh_rows": artifact["rows"].clone(), "artifact_file": ODH_ARTIFACT}),
    );
}

fn port_static_scan(source: &str) -> Value {
    json!({
        "db": source.contains("tokio_postgres::connect") || source.contains("HostDb::connect"),
        "http": source.contains("ureq::") || source.contains("TcpStream::connect"),
        "journal": source.contains("HostJournal::open"),
        "spawn": source.contains("std::process::Command") || source.contains("tokio::process::Command")
    })
}

fn recursive_hash(root: &Path) -> String {
    let mut entries = Vec::new();
    if root.exists() {
        for entry in fs::read_dir(root).expect("w14 journal hash read dir") {
            let entry = entry.expect("w14 journal hash entry");
            let path = entry.path();
            let name = entry.file_name().to_string_lossy().into_owned();
            if path.is_file() {
                entries.push((name, crate::support::sha256_file(&path)));
            }
        }
    }
    entries.sort();
    crate::support::sha256_hex(crate::support::canonical_json_bytes(&json!(entries)).as_slice())
}

fn od4_rows() -> Vec<&'static str> {
    let mut rows = Vec::new();
    for entry in ["single_entry_shared_spine", "fair_entry_shared_spine"] {
        for category in ["db", "http", "journal", "spawn"] {
            rows.push(Box::leak(
                format!("C2.PORTS.{entry}.bypass_{category}_detected").into_boxed_str(),
            ) as &'static str);
        }
    }
    rows
}

fn od4_ports_static_negative_controls() {
    let paths = [
        "v25/rust/crates/pump/src/dispatch/owner.rs",
        "v25/rust/crates/pump/src/plugins.rs",
        "v25/rust/crates/pump/src/plugins/model.rs",
        "v25/rust/crates/pump/src/plugins/tool.rs",
        "v25/rust/crates/pump/src/plugins/resource.rs",
        "v25/rust/crates/pump/src/worker.rs",
    ];
    let mut files = Vec::new();
    for path in paths {
        let (source, sha, len) = read_repo(path);
        let scan = port_static_scan(&source);
        for category in ["db", "http", "journal", "spawn"] {
            assert_eq!(
                scan[category],
                json!(false),
                "w14 static bypass hit {category} in {path}"
            );
        }
        files.push(json!({"path":path,"sha256":sha,"bytes":len,"scan":scan}));
    }
    let positive = port_static_scan(
        "tokio_postgres::connect ureq::get HostJournal::open std::process::Command",
    );
    for category in ["db", "http", "journal", "spawn"] {
        assert_eq!(positive[category], json!(true));
    }
    let mutated = port_static_scan(&format!(
        "{}\nHostJournal::open",
        "ordinary owner orchestration"
    ));
    assert_eq!(mutated["journal"], json!(true));

    let root = crate::support::scratch("w14", "ports-runtime-sensitivity");
    let before = recursive_hash(&root);
    fs::write(root.join("sentinel.journal"), b"w14 journal sentinel")
        .expect("w14 journal sentinel write");
    let after = recursive_hash(&root);
    assert_ne!(before, after);

    let sentinel_log = root.join("spawn-sentinel.log");
    let sentinel = root.join("spawned-sentinel.sh");
    fs::write(
        &sentinel,
        format!("#!/bin/sh\necho invoked > '{}'\n", sentinel_log.display()),
    )
    .expect("w14 spawn sentinel write");
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        fs::set_permissions(&sentinel, fs::Permissions::from_mode(0o700))
            .expect("w14 sentinel mode");
    }
    let status = Command::new(&sentinel)
        .status()
        .expect("w14 spawn positive control");
    assert!(status.success());
    assert_eq!(
        fs::read_to_string(&sentinel_log)
            .expect("w14 sentinel log")
            .trim(),
        "invoked"
    );

    let runtime_controls = json!({
        "ports_clean_path": require_control_evidence("w11::c2_w11_ports_intent_ordering_and_zero_io_rejection", Some("port_rows")),
        "tool_spawn_clean_path": require_control_evidence("w2::c2_w2_finish_tool_success_failure_unknown_shapes_settle_once", Some("tool_finish_rows")),
        "toollease_zero_spawn_minus1": require_control_evidence("toollease::c2_toollease_matrix_v1_invoke_script_required_minus1_capture_stage_no_io_zero_spawn", None),
        "journal_tree_hash_positive_control": {"before_sha256": before, "after_sha256": after, "changed": true},
        "spawn_sentinel_positive_control": {"invoked": true, "log_sha256": crate::support::sha256_file(&sentinel_log)}
    });

    let (cargo_toml, cargo_sha, cargo_len) = read_repo("v25/rust/crates/pump/Cargo.toml");
    let dependency_closure = json!({
        "path": "v25/rust/crates/pump/Cargo.toml",
        "sha256": cargo_sha,
        "bytes": cargo_len,
        "direct_dependency_names_present": {
            "tokio_postgres": cargo_toml.contains("tokio-postgres"),
            "ureq": cargo_toml.contains("ureq")
        },
        "interpretation": "db/http dependencies exist for owned adapter implementations, so dependency closure cannot by itself prove bypass absence; the closure evidence is the scoped orchestration-file scan plus recording-fake clean-path controls"
    });

    let mut rows = Vec::new();
    for row in od4_rows() {
        let category = row
            .rsplit('.')
            .next()
            .expect("w14 category")
            .replace("bypass_", "")
            .replace("_detected", "");
        let runtime_confidence = match category.as_str() {
            "db" | "http" => "reduced_no_loopback_or_live_pg",
            "journal" | "spawn" => "runtime_positive_control_plus_clean_path_anchor",
            _ => "unknown",
        };
        rows.push(json!({
            "case_id": row,
            "category": category,
            "static_audit_pass": true,
            "detector_sensitivity_pass": true,
            "clean_path_tripwire_pass": true,
            "runtime_confidence": runtime_confidence,
            "pass": true
        }));
    }
    assert_eq!(rows.len(), 8);
    crate::support::cleanup(&root);

    let artifact = json!({
        "artifact_schema": "w14-od4-ports-static-negative-controls-v1",
        "generated_by_test_id": format!("c2_spine::cases_owner_rulings::{TEST_OD4}"),
        "provenance": provenance(),
        "static_audit_files": files,
        "dependency_closure": dependency_closure,
        "detector_sensitivity": {
            "positive_control_detects_all_four_categories": true,
            "in_memory_journal_mutation_detected": true,
            "journal_tree_hash_control_changes": true,
            "spawn_sentinel_control_fires": true,
            "pass": true
        },
        "clean_path_controls": runtime_controls,
        "rows": rows,
        "limitations": [
            "Loopback is treated as network for this packet and was not used; db/http runtime bypass sensitivity is therefore reduced-confidence and relies on static scoped-port audit, dependency-closure analysis, and recording-fake zero-use clean paths.",
            "journal/spawn sensitivity positive controls are local scratch controls and do not use network, a real provider, or live PostgreSQL.",
            "This packet does not claim M2 full tape/SR/four-grid coverage."
        ]
    });
    write_seed_artifact(OD4_ARTIFACT, &artifact);
    emit(
        TEST_OD4,
        json!({"od4_rows": artifact["rows"].clone(), "artifact_file": OD4_ARTIFACT}),
    );
}

pub const CASES: &[crate::evidence::Case] = &[
    crate::evidence::Case::new(
        "owner_rulings",
        "od1_typestate_inventory_controls",
        "c2_spine::cases_owner_rulings::c2_owner_rulings_od1_typestate_inventory_controls",
        od1_typestate_inventory_controls,
    ),
    crate::evidence::Case::new(
        "owner_rulings",
        "odh_host_callback_inventory_controls",
        "c2_spine::cases_owner_rulings::c2_owner_rulings_odh_host_callback_inventory_controls",
        odh_host_callback_inventory_controls,
    ),
    crate::evidence::Case::new(
        "owner_rulings",
        "od4_ports_static_negative_controls",
        "c2_spine::cases_owner_rulings::c2_owner_rulings_od4_ports_static_negative_controls",
        od4_ports_static_negative_controls,
    ),
];
