#![allow(dead_code)]

//! Offline WI-C-07 replacement-L3 receipt validation machinery.
//!
//! This module never starts PostgreSQL, never executes lifecycle code, and never
//! treats a synthetic fixture as a real lifecycle receipt.  The legacy-vector
//! entry point intentionally preserves the pinned GV-X algebra semantics; the
//! strict entry point layers catalog, content-binding, and evidence-chain rules
//! needed by future post-freeze evidence.

use std::collections::{BTreeMap, BTreeSet};
use std::fs;

use serde_json::{json, Value};

use crate::support;

pub const REQUIRED_HANDOFFS: [&str; 2] = ["PGNUM/i_live_reader_readback", "LANG-LIFECYCLE/rust_pg"];
pub const OLD_RECEIPT_SHA256: &str = "14641d3fcd01cf4110086cfda4b855584959e87a1a774bfbe4a55213072c5f07";
pub const OLD_LIFECYCLE_SHA256: &str = "a7024a812ca9d01bfaebabeae108a185d479f1154222826cce555d7a7ae42d32";
pub const LEGACY_ALGEBRA_VECTOR_CATALOG_PIN: &str =
    "63b8bd59a482879ad0634d60f0a6e4998c84523f0a3b8927d7786f23cafa4cec";
pub const RECEIPT_FORMAT: &str = "v25-c2-replacement-l3-receipt";

fn nonempty(value: &Value) -> bool {
    value.as_str().is_some_and(|text| !text.is_empty())
}

fn hex64(value: &Value) -> bool {
    value.as_str().is_some_and(|text| {
        text.len() == 64
            && text
                .bytes()
                .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
    })
}

fn object_keys(value: &Value) -> BTreeSet<String> {
    value
        .as_object()
        .map(|object| object.keys().cloned().collect())
        .unwrap_or_default()
}

fn unique_sorted(mut rows: Vec<String>) -> Vec<String> {
    rows.sort();
    rows.dedup();
    rows
}

fn canonical_sha(value: &Value) -> String {
    support::sha256_hex(&support::canonical_json_bytes(value))
}

fn bool_field<'a>(value: &'a Value, key: &str) -> Option<bool> {
    value.get(key).and_then(Value::as_bool)
}

/// Exact legacy GV-X algebra implementation.  Do not tighten this function:
/// its output bytes are pinned by the 53-vector corpus.  Strict validation is
/// additive and explicit so old vectors cannot be silently reinterpreted.
pub fn validate_l3_legacy_vector(
    value: &Value,
    candidate_hash: Option<&str>,
    projection_mode: bool,
) -> (Value, Vec<String>, bool) {
    let mut handoff_states = BTreeMap::new();
    for handoff in REQUIRED_HANDOFFS {
        handoff_states.insert(handoff.to_owned(), "open".to_owned());
    }
    let mut errors = Vec::new();
    let mut hard = Vec::new();
    let empty_output = |errors: Vec<String>, synthetic: bool, hard: Vec<String>| {
        (
            json!({"receipt_valid":false,"handoffs":handoff_states,"projection_pass":false,"synthetic":synthetic,"errors":errors}),
            hard,
            false,
        )
    };
    if !value.is_object() {
        return empty_output(vec!["l3_input_missing".to_owned()], false, hard);
    }
    let Some(receipt) = value.get("receipt") else {
        return empty_output(vec!["replacement_receipt_missing".to_owned()], false, hard);
    };
    if receipt.is_null() {
        return empty_output(vec!["replacement_receipt_missing".to_owned()], false, hard);
    }
    if !receipt.is_object() {
        hard.push("replacement_receipt_not_object".to_owned());
        return empty_output(
            vec!["replacement_receipt_not_object".to_owned()],
            false,
            unique_sorted(hard),
        );
    }
    let synthetic = bool_field(receipt, "synthetic") == Some(true);
    if receipt.get("format").and_then(Value::as_str) == Some("v25-c2-sql-boundary-receipt") {
        return empty_output(vec!["historical_receipt_only".to_owned()], synthetic, hard);
    }
    if synthetic && !projection_mode {
        hard.push("synthetic_receipt_not_authoritative".to_owned());
        return empty_output(
            vec!["synthetic_receipt_not_authoritative".to_owned()],
            synthetic,
            unique_sorted(hard),
        );
    }
    let mut required = [
        "format", "v", "synthetic", "lifecycle_count", "candidate", "permit", "replaces",
        "postmaster", "recipes", "host_topology", "handoffs", "observations", "archive_refs",
        "network", "environment", "result",
    ]
    .into_iter()
    .map(str::to_owned)
    .collect::<BTreeSet<_>>();
    if synthetic {
        required.insert("synthetic_id".to_owned());
        required.insert("assumed_candidate_hash".to_owned());
        required.insert("generated_marker".to_owned());
    }
    if object_keys(receipt) != required {
        hard.push("replacement_receipt_fields".to_owned());
        errors.push("replacement_receipt_fields".to_owned());
    }
    if receipt.get("format").and_then(Value::as_str) != Some(RECEIPT_FORMAT)
        || receipt.get("v").and_then(Value::as_u64) != Some(2)
    {
        hard.push("replacement_receipt_format".to_owned());
    }
    if receipt.get("lifecycle_count").and_then(Value::as_u64) != Some(1) {
        hard.push("replacement_receipt_lifecycle_count".to_owned());
    }
    let receipt_candidate_hash = receipt
        .get("candidate")
        .and_then(|row| row.get("manifest_hash"))
        .and_then(Value::as_str)
        .or_else(|| receipt.get("assumed_candidate_hash").and_then(Value::as_str));
    if receipt.get("candidate").and_then(Value::as_object).is_none() {
        hard.push("replacement_receipt_candidate_invalid".to_owned());
    }
    let candidate_matches = receipt_candidate_hash == candidate_hash;
    if !candidate_matches {
        errors.push("candidate_hash_mismatch".to_owned());
    }
    let permit = receipt.get("permit");
    if !permit.is_some_and(Value::is_object) {
        hard.push("replacement_receipt_permit_invalid".to_owned());
    }
    if permit
        .and_then(|row| row.get("bound_candidate_manifest_hash"))
        .and_then(Value::as_str)
        != receipt_candidate_hash
    {
        hard.push("replacement_receipt_permit_candidate_mismatch".to_owned());
    }
    if permit.and_then(|row| row.get("detached")).and_then(Value::as_bool) != Some(true)
        || permit
            .and_then(|row| row.get("created_after_manifest"))
            .and_then(Value::as_bool)
            != Some(true)
    {
        hard.push("replacement_receipt_permit_not_detached_after_manifest".to_owned());
    }
    let replaces = receipt.get("replaces").and_then(Value::as_array);
    let replaces_valid = replaces.is_some_and(|rows| {
        rows.len() >= 2
            && rows[0].as_str() == Some(OLD_RECEIPT_SHA256)
            && rows[1].as_str() == Some(OLD_LIFECYCLE_SHA256)
    });
    if !replaces_valid {
        hard.push("wrong_replaces_chain".to_owned());
    }
    let postmaster_valid = receipt.get("postmaster").is_some_and(|row| {
        row.get("postgresql_major").and_then(Value::as_u64) == Some(18)
            && bool_field(row, "single_postmaster") == Some(true)
            && bool_field(row, "started_after_permit") == Some(true)
            && bool_field(row, "stopped_after_run") == Some(true)
            && bool_field(row, "one_lifecycle_evidence") == Some(true)
    });
    if !postmaster_valid {
        hard.push("replacement_receipt_postmaster_invalid".to_owned());
    }
    let topology_valid = receipt.get("host_topology").is_some_and(|row| {
        bool_field(row, "production_host_executable") == Some(true)
            && bool_field(row, "ordinary_registry_discovery") == Some(true)
            && row.get("test_child_disclosure").and_then(Value::as_str) == Some("not_test_child")
    });
    if !topology_valid {
        errors.push("replacement_receipt_topology_not_production".to_owned());
    }
    if let Some(observations) = receipt.get("observations").and_then(Value::as_object) {
        for (observation_id, observation) in observations {
            if observation_id.is_empty()
                || !hex64(observation.get("sha256").unwrap_or(&Value::Null))
                || bool_field(observation, "archived_before_receipt") != Some(true)
                || bool_field(observation, "runtime_bound") != Some(true)
            {
                hard.push("replacement_receipt_observation_invalid".to_owned());
                break;
            }
        }
    } else {
        hard.push("replacement_receipt_observations_invalid".to_owned());
    }
    if !receipt
        .get("recipes")
        .and_then(Value::as_array)
        .is_some_and(|rows| !rows.is_empty())
    {
        errors.push("replacement_receipt_recipes_missing".to_owned());
    }
    let mut seen = BTreeSet::new();
    if let Some(rows) = receipt.get("handoffs").and_then(Value::as_array) {
        for handoff in rows {
            let Some(handoff_id) = handoff.get("handoff_id").and_then(Value::as_str) else {
                errors.push("replacement_receipt_handoff_invalid".to_owned());
                continue;
            };
            if !REQUIRED_HANDOFFS.contains(&handoff_id) {
                errors.push("replacement_receipt_unknown_handoff".to_owned());
                continue;
            }
            seen.insert(handoff_id.to_owned());
            let discharged = !synthetic
                && candidate_matches
                && bool_field(handoff, "discharged") == Some(true)
                && handoff.get("candidate_hash").and_then(Value::as_str) == receipt_candidate_hash
                && handoff
                    .get("evidence_refs")
                    .and_then(Value::as_array)
                    .is_some_and(|refs| !refs.is_empty());
            handoff_states.insert(
                handoff_id.to_owned(),
                if discharged { "discharged".to_owned() } else { "open".to_owned() },
            );
        }
    } else {
        errors.push("replacement_receipt_handoffs_invalid".to_owned());
    }
    if seen.len() != 2 {
        errors.push("missing_handoff".to_owned());
    }
    if receipt
        .get("provenance")
        .and_then(|row| row.get("compile_time_input"))
        .and_then(Value::as_bool)
        == Some(true)
    {
        hard.push("postrun_compile_time_binding".to_owned());
    }
    hard = unique_sorted(hard);
    errors = unique_sorted(errors);
    let all_discharged = handoff_states.values().all(|state| state == "discharged");
    let valid = hard.is_empty()
        && candidate_matches
        && !errors.iter().any(|row| row == "replacement_receipt_topology_not_production")
        && !errors.iter().any(|row| row == "missing_handoff")
        && all_discharged;
    let projection_valid = synthetic && projection_mode && candidate_matches && hard.is_empty();
    (
        json!({
            "receipt_valid": if synthetic { false } else { valid },
            "handoffs": handoff_states,
            "projection_pass": false,
            "synthetic": synthetic,
            "errors": errors,
        }),
        hard,
        projection_valid,
    )
}

#[derive(Clone, Debug)]
pub struct CatalogInfo {
    pub document: Value,
    pub sha256: String,
    pub fixture_sha256: String,
    pub coverage_complete: bool,
    pub production_rows: BTreeMap<String, BTreeMap<String, Vec<String>>>,
    pub fixture_rows: BTreeMap<String, BTreeMap<String, Vec<String>>>,
    pub legacy_fixture_pins: BTreeSet<String>,
}

fn recipe_rows(entry: &Value) -> BTreeMap<String, Vec<String>> {
    let mut rows = BTreeMap::new();
    for row in entry.get("rows").and_then(Value::as_array).cloned().unwrap_or_default() {
        let Some(row_id) = row.get("row_id").and_then(Value::as_str) else {
            continue;
        };
        let requirements = row
            .get("requirement_ids")
            .and_then(Value::as_array)
            .cloned()
            .unwrap_or_default()
            .iter()
            .filter_map(Value::as_str)
            .map(str::to_owned)
            .collect::<Vec<_>>();
        rows.insert(row_id.to_owned(), requirements);
    }
    rows
}

pub fn validate_recipe_catalog(catalog: &Value) -> (Option<CatalogInfo>, Vec<String>) {
    let mut errors = Vec::new();
    if !catalog.is_object() {
        return (None, vec!["recipe_catalog_not_object".to_owned()]);
    }
    if catalog.get("format").and_then(Value::as_str) != Some("v25-c2-recipe-row-handoff-map")
        || catalog.get("v").and_then(Value::as_u64) != Some(1)
    {
        errors.push("recipe_catalog_format".to_owned());
    }
    if bool_field(catalog, "coverage_complete") != Some(false) {
        errors.push("recipe_catalog_coverage_must_remain_incomplete_before_prerequisites".to_owned());
    }
    let rule = catalog.get("selection_rule").cloned().unwrap_or(Value::Null);
    if bool_field(&rule, "permit_may_select_only_machine_derived_residual_requirement_ids") != Some(true)
        || bool_field(&rule, "unselected_entries_are_lifecycle_obligations") != Some(false)
        || bool_field(&rule, "unselected_entries_are_not_lifecycle_obligations") != Some(true)
        || rule.get("unknown_selected_recipe").and_then(Value::as_str) != Some("reject")
    {
        errors.push("recipe_catalog_selection_rule".to_owned());
    }
    let mut production_rows = BTreeMap::new();
    for recipe in catalog.get("recipes").and_then(Value::as_array).cloned().unwrap_or_default() {
        let Some(name) = recipe.get("recipe").and_then(Value::as_str) else {
            errors.push("recipe_catalog_recipe_invalid".to_owned());
            continue;
        };
        if production_rows.insert(name.to_owned(), recipe_rows(&recipe)).is_some() {
            errors.push("recipe_catalog_duplicate_recipe".to_owned());
        }
    }
    let mut fixture_rows = BTreeMap::new();
    if let Some(entries) = catalog
        .get("algebra_fixture_catalog")
        .and_then(|row| row.get("entries"))
        .and_then(Value::as_array)
    {
        for entry in entries {
            let Some(recipe) = entry.get("recipe").and_then(Value::as_str) else {
                continue;
            };
            let Some(row_id) = entry.get("row_id").and_then(Value::as_str) else {
                continue;
            };
            let requirements = entry
                .get("requirement_ids")
                .and_then(Value::as_array)
                .cloned()
                .unwrap_or_default()
                .iter()
                .filter_map(Value::as_str)
                .map(str::to_owned)
                .collect::<Vec<_>>();
            fixture_rows.insert(
                recipe.to_owned(),
                BTreeMap::from([(row_id.to_owned(), requirements)]),
            );
        }
    }
    if fixture_rows.len() != 2 {
        errors.push("recipe_catalog_algebra_fixture_invalid".to_owned());
    }
    let legacy_fixture_pins = catalog
        .get("compatibility")
        .and_then(|row| row.get("legacy_algebra_vector_catalog_pins"))
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default()
        .iter()
        .filter_map(Value::as_str)
        .map(str::to_owned)
        .collect::<BTreeSet<_>>();
    let info = CatalogInfo {
        document: catalog.clone(),
        sha256: canonical_sha(catalog),
        fixture_sha256: canonical_sha(catalog.get("algebra_fixture_catalog").unwrap_or(&Value::Null)),
        coverage_complete: bool_field(catalog, "coverage_complete") == Some(true),
        production_rows,
        fixture_rows,
        legacy_fixture_pins,
    };
    (Some(info), unique_sorted(errors))
}

pub fn load_recipe_catalog() -> CatalogInfo {
    let path = support::repo_root().join("v25/tests/fixtures/c2_contract/recipe_row_handoff_map.json");
    let raw = fs::read(&path).expect("recipe catalog read");
    let catalog: Value = serde_json::from_slice(&raw).expect("recipe catalog json");
    let (info, errors) = validate_recipe_catalog(&catalog);
    assert!(errors.is_empty(), "recipe catalog invalid: {errors:?}");
    info.expect("recipe catalog info")
}

/// Validate the legacy graph invariants exactly as the algebra evaluator does.
pub fn validate_graph_legacy(graph: &Value) -> (Value, Vec<String>) {
    let invalid = |error: &str| (json!({"valid":false,"error":error}), vec![error.to_owned()]);
    if !graph.is_object() {
        return invalid("evidence_graph_missing");
    }
    let Some(nodes) = graph.get("nodes").and_then(Value::as_array) else {
        return invalid("evidence_graph_shape");
    };
    let Some(edges) = graph.get("edges").and_then(Value::as_array) else {
        return invalid("evidence_graph_shape");
    };
    if nodes.is_empty() {
        return invalid("evidence_graph_shape");
    }
    let mut node_map = BTreeMap::new();
    for node in nodes {
        let Some(id) = node.get("id").and_then(Value::as_str).filter(|id| !id.is_empty()) else {
            return invalid("evidence_graph_node_invalid");
        };
        if !nonempty(node.get("kind").unwrap_or(&Value::Null)) {
            return invalid("evidence_graph_node_invalid");
        }
        if node_map.insert(id.to_owned(), node.clone()).is_some() {
            return invalid("evidence_graph_duplicate_node");
        }
    }
    let mut adjacency = BTreeMap::<String, Vec<String>>::new();
    for edge in edges {
        let Some(from) = edge.get("from").and_then(Value::as_str) else {
            return invalid("evidence_graph_edge_unknown_node");
        };
        let Some(to) = edge.get("to").and_then(Value::as_str) else {
            return invalid("evidence_graph_edge_unknown_node");
        };
        if !node_map.contains_key(from) || !node_map.contains_key(to) {
            return invalid("evidence_graph_edge_unknown_node");
        }
        let source_kind = node_map[from].get("kind").and_then(Value::as_str).unwrap_or("");
        let target_kind = node_map[to].get("kind").and_then(Value::as_str).unwrap_or("");
        if matches!(source_kind, "replacement_receipt" | "postrun_runtime_bindings")
            && matches!(target_kind, "frozen_candidate_manifest" | "candidate_compile_time_input" | "detached_permit")
        {
            return invalid("postrun_compile_time_binding");
        }
        if source_kind == "frozen_candidate_manifest" && target_kind == "replacement_receipt" {
            return invalid("evidence_graph_forbidden_edge");
        }
        adjacency.entry(from.to_owned()).or_default().push(to.to_owned());
    }
    fn visit(
        node: &str,
        adjacency: &BTreeMap<String, Vec<String>>,
        temporary: &mut BTreeSet<String>,
        permanent: &mut BTreeSet<String>,
    ) -> bool {
        if permanent.contains(node) {
            return false;
        }
        if temporary.contains(node) {
            return true;
        }
        temporary.insert(node.to_owned());
        for child in adjacency.get(node).cloned().unwrap_or_default() {
            if visit(&child, adjacency, temporary, permanent) {
                return true;
            }
        }
        temporary.remove(node);
        permanent.insert(node.to_owned());
        false
    }
    let mut temporary = BTreeSet::new();
    let mut permanent = BTreeSet::new();
    for node in node_map.keys() {
        if visit(node, &adjacency, &mut temporary, &mut permanent) {
            return invalid("evidence_graph_cycle");
        }
    }
    (json!({"valid":true,"error":null}), Vec::new())
}

fn graph_role(node: &Value) -> String {
    let kind = node.get("kind").and_then(Value::as_str).unwrap_or("");
    match (kind, node.get("seed").and_then(Value::as_u64)) {
        ("frozen_candidate_manifest", _) => "manifest",
        ("raw_seed_archive", Some(0)) | ("raw_seed0_archive", _) | ("seed0_raw_archive", _) => "raw0",
        ("raw_seed_archive", Some(25)) | ("raw_seed25_archive", _) | ("seed25_raw_archive", _) => "raw25",
        ("aggregate_closure_residual_map", _) | ("post_dual_run_aggregate_closure", _) | ("post_dual_run_aggregate", _) => "aggregate",
        ("detached_permit", _) => "permit",
        ("l3_run_and_archive", _) | ("lifecycle_archive", _) => "lifecycle",
        ("replacement_receipt", _) => "receipt",
        ("postrun_runtime_bindings", _) => "postrun",
        ("canonical_closure_output", _) => "closure",
        _ => kind,
    }
    .to_owned()
}

pub fn validate_evidence_graph_strict(graph: &Value, receipt: &Value, candidate_hash: Option<&str>) -> Vec<String> {
    let (base, mut errors) = validate_graph_legacy(graph);
    if base.get("valid").and_then(Value::as_bool) != Some(true) {
        return unique_sorted(errors);
    }
    let nodes = graph.get("nodes").and_then(Value::as_array).cloned().unwrap_or_default();
    let edges = graph
        .get("edges")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default()
        .iter()
        .filter_map(|edge| {
            Some((
                edge.get("from").and_then(Value::as_str)?.to_owned(),
                edge.get("to").and_then(Value::as_str)?.to_owned(),
            ))
        })
        .collect::<BTreeSet<_>>();
    let mut roles = BTreeMap::<String, Vec<Value>>::new();
    let mut digests = BTreeSet::new();
    for node in &nodes {
        roles.entry(graph_role(node)).or_default().push(node.clone());
        let digest = node.get("digest").cloned().unwrap_or(Value::Null);
        if !hex64(&digest) {
            errors.push("evidence_graph_digest_invalid".to_owned());
        } else if let Some(text) = digest.as_str() {
            digests.insert(text.to_owned());
        }
    }
    for (role, expected) in [
        ("manifest", 1), ("raw0", 1), ("raw25", 1), ("aggregate", 1), ("permit", 1),
        ("lifecycle", 1), ("receipt", 1), ("postrun", 1), ("closure", 1),
    ] {
        if roles.get(role).map_or(0, Vec::len) != expected {
            errors.push("evidence_graph_required_node_missing".to_owned());
        }
    }
    if !errors.is_empty() {
        return unique_sorted(errors);
    }
    let one = |role: &str| roles.get(role).and_then(|rows| rows.first()).cloned().unwrap_or(Value::Null);
    let has_edge = |source: &str, target: &str| {
        edges.contains(&(
            one(source).get("id").and_then(Value::as_str).unwrap_or("").to_owned(),
            one(target).get("id").and_then(Value::as_str).unwrap_or("").to_owned(),
        ))
    };
    for (source, targets) in [
        ("manifest", vec!["raw0", "raw25"]),
        ("raw0", vec!["aggregate"]),
        ("raw25", vec!["aggregate"]),
        ("aggregate", vec!["permit"]),
        ("permit", vec!["lifecycle"]),
        ("lifecycle", vec!["receipt", "postrun"]),
        ("receipt", vec!["closure"]),
        ("postrun", vec!["closure"]),
    ] {
        for target in targets {
            if !has_edge(source, target) {
                errors.push("evidence_graph_required_chain_missing".to_owned());
            }
        }
    }
    if one("manifest").get("digest").and_then(Value::as_str) != candidate_hash {
        errors.push("evidence_graph_candidate_mismatch".to_owned());
    }
    let permit_digest = receipt
        .get("permit")
        .and_then(|row| row.get("permit_digest"))
        .and_then(Value::as_str);
    if one("permit").get("digest").and_then(Value::as_str) != permit_digest {
        errors.push("stale_permit".to_owned());
    }
    if one("receipt").get("digest").and_then(Value::as_str) != Some(canonical_sha(receipt).as_str()) {
        errors.push("evidence_graph_receipt_digest_mismatch".to_owned());
    }
    let seed_digests = one("aggregate").get("seed_archive_digests").cloned().unwrap_or(Value::Null);
    let aggregate_inputs = one("aggregate")
        .get("inputs")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default()
        .iter()
        .filter_map(Value::as_str)
        .map(str::to_owned)
        .collect::<BTreeSet<_>>();
    let seed_bound_by_object = seed_digests.get("0") == one("raw0").get("digest")
        && seed_digests.get("25") == one("raw25").get("digest");
    let raw0_digest = one("raw0").get("digest").and_then(Value::as_str).unwrap_or("").to_owned();
    let raw25_digest = one("raw25").get("digest").and_then(Value::as_str).unwrap_or("").to_owned();
    let seed_bound_by_inputs = aggregate_inputs.contains(&raw0_digest) && aggregate_inputs.contains(&raw25_digest);
    if !seed_bound_by_object && !seed_bound_by_inputs {
        errors.push("changed_archive_digest".to_owned());
    }
    let observation_digests = receipt
        .get("observations")
        .and_then(Value::as_object)
        .map(|rows| {
            rows.values()
                .filter_map(|row| row.get("sha256").and_then(Value::as_str))
                .map(str::to_owned)
                .collect::<BTreeSet<_>>()
        })
        .unwrap_or_default();
    let lifecycle_digests = one("lifecycle")
        .get("observation_digests")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default()
        .iter()
        .filter_map(Value::as_str)
        .map(str::to_owned)
        .collect::<BTreeSet<_>>();
    let lifecycle_inputs = one("lifecycle")
        .get("inputs")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default()
        .iter()
        .filter_map(Value::as_str)
        .map(str::to_owned)
        .collect::<BTreeSet<_>>();
    let observations_bound = lifecycle_digests == observation_digests
        || observation_digests.iter().all(|digest| lifecycle_inputs.contains(digest));
    if !observations_bound {
        errors.push("evidence_graph_observation_binding_mismatch".to_owned());
    }
    let closure_inputs = one("closure")
        .get("input_digests")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default()
        .iter()
        .filter_map(Value::as_str)
        .map(str::to_owned)
        .collect::<BTreeSet<_>>();
    let closure_alias_inputs = one("closure")
        .get("inputs")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default()
        .iter()
        .filter_map(Value::as_str)
        .map(str::to_owned)
        .collect::<BTreeSet<_>>();
    let receipt_node_digest = one("receipt").get("digest").and_then(Value::as_str).unwrap_or("").to_owned();
    let postrun_node_digest = one("postrun").get("digest").and_then(Value::as_str).unwrap_or("").to_owned();
    let closure_bound = (closure_inputs.contains(&receipt_node_digest) && closure_inputs.contains(&postrun_node_digest))
        || (closure_alias_inputs.contains(&receipt_node_digest) && closure_alias_inputs.contains(&postrun_node_digest));
    if !closure_bound {
        errors.push("evidence_graph_final_closure_binding_missing".to_owned());
    }
    let known_content_hashes = digests.union(&observation_digests).cloned().collect::<BTreeSet<_>>();
    for node in &nodes {
        for reference in node.get("inputs").and_then(Value::as_array).cloned().unwrap_or_default() {
            if !reference.as_str().is_some_and(|row| known_content_hashes.contains(row)) {
                errors.push("evidence_graph_unknown_hash".to_owned());
            }
        }
    }
    unique_sorted(errors)
}

#[derive(Clone, Debug)]
pub struct StrictReceiptValidation {
    pub output: Value,
    pub hard_errors: Vec<String>,
    pub projection_valid: bool,
    pub strict_errors: Vec<String>,
    pub selected_requirement_ids: Vec<String>,
}

pub fn validate_receipt_strict(
    receipt: &Value,
    candidate_hash: Option<&str>,
    projection_mode: bool,
    catalog: &CatalogInfo,
    evidence_graph: Option<&Value>,
    validation_context: &str,
    residual_requirement_ids: Option<&BTreeSet<String>>,
    assume_residual_selection: bool,
    require_evidence_graph: bool,
) -> StrictReceiptValidation {
    let (base_output, mut hard, mut projection_valid) = validate_l3_legacy_vector(
        &json!({"receipt": receipt.clone()}),
        candidate_hash,
        projection_mode,
    );
    let mut output = base_output.clone();
    let mut strict_errors = Vec::new();
    let context_fixture = validation_context == "algebra_fixture";
    let recipes = if context_fixture { &catalog.fixture_rows } else { &catalog.production_rows };
    if !context_fixture && !catalog.coverage_complete {
        strict_errors.push("recipe_catalog_coverage_incomplete".to_owned());
    }
    let permit_catalog = receipt
        .get("permit")
        .and_then(|row| row.get("authorized_recipe_catalog_sha256"))
        .and_then(Value::as_str);
    let catalog_allowed = if context_fixture {
        permit_catalog == Some(catalog.fixture_sha256.as_str())
            || permit_catalog.is_some_and(|pin| catalog.legacy_fixture_pins.contains(pin))
    } else {
        permit_catalog == Some(catalog.sha256.as_str())
    };
    if !catalog_allowed {
        strict_errors.push("replacement_receipt_permit_catalog_mismatch".to_owned());
    }

    let observations = receipt.get("observations").and_then(Value::as_object).cloned().unwrap_or_default();
    let observation_ids = observations.keys().cloned().collect::<BTreeSet<_>>();
    let mut used_observations = BTreeSet::new();
    let mut selected = Vec::new();
    for row in receipt.get("recipes").and_then(Value::as_array).cloned().unwrap_or_default() {
        let recipe_name = row.get("recipe").and_then(Value::as_str).unwrap_or("");
        let row_id = row.get("row_id").and_then(Value::as_str).unwrap_or("");
        let Some(rows) = recipes.get(recipe_name) else {
            strict_errors.push("replacement_receipt_recipe_unknown".to_owned());
            continue;
        };
        let Some(requirements) = rows.get(row_id) else {
            strict_errors.push("replacement_receipt_recipe_row_mismatch".to_owned());
            continue;
        };
        selected.extend(requirements.iter().cloned());
        if row.get("result").and_then(Value::as_str) != Some("pass") || bool_field(&row, "fresh_pid_proof") != Some(true) {
            strict_errors.push("replacement_receipt_recipe_execution_invalid".to_owned());
        }
        let refs = row.get("observation_refs").and_then(Value::as_array).cloned().unwrap_or_default();
        if refs.is_empty() {
            strict_errors.push("replacement_receipt_observation_ref_missing".to_owned());
        }
        for reference in refs.iter().filter_map(Value::as_str) {
            if !observation_ids.contains(reference) {
                strict_errors.push("replacement_receipt_observation_ref_unknown".to_owned());
            } else {
                used_observations.insert(reference.to_owned());
            }
        }
    }
    if selected.iter().collect::<BTreeSet<_>>().len() != selected.len() {
        strict_errors.push("replacement_receipt_duplicate_requirement_selection".to_owned());
    }
    if !context_fixture && !assume_residual_selection {
        match residual_requirement_ids {
            None => strict_errors.push("residual_requirement_map_missing".to_owned()),
            Some(residual) => {
                if selected.iter().any(|requirement| !residual.contains(requirement)) {
                    strict_errors.push("replacement_receipt_requirement_not_machine_derived_residual".to_owned());
                }
            }
        }
    }

    let handoffs = receipt.get("handoffs").and_then(Value::as_array).cloned().unwrap_or_default();
    let handoff_ids = handoffs
        .iter()
        .filter_map(|row| row.get("handoff_id").and_then(Value::as_str))
        .collect::<Vec<_>>();
    if handoff_ids.len() != 2
        || handoff_ids.iter().collect::<BTreeSet<_>>().len() != 2
        || !handoff_ids.iter().all(|row| REQUIRED_HANDOFFS.contains(row))
    {
        strict_errors.push("replacement_receipt_handoff_set_not_exact".to_owned());
    }
    for handoff in &handoffs {
        let refs = handoff.get("evidence_refs").and_then(Value::as_array).cloned().unwrap_or_default();
        if refs.is_empty() {
            strict_errors.push("replacement_receipt_handoff_evidence_ref_missing".to_owned());
        }
        for reference in refs.iter().filter_map(Value::as_str) {
            if !observation_ids.contains(reference) {
                strict_errors.push("replacement_receipt_handoff_observation_ref_unknown".to_owned());
            } else {
                used_observations.insert(reference.to_owned());
            }
        }
        if handoff.get("closure_rows").and_then(Value::as_array).and_then(|rows| rows.first())
            != handoff.get("handoff_id")
        {
            strict_errors.push("replacement_receipt_handoff_closure_row_mismatch".to_owned());
        }
        if !hex64(handoff.get("validator_digest").unwrap_or(&Value::Null)) {
            strict_errors.push("replacement_receipt_handoff_validator_digest_invalid".to_owned());
        }
    }
    if used_observations != observation_ids {
        strict_errors.push("replacement_receipt_observation_unreferenced".to_owned());
    }

    let observation_shas = observations
        .values()
        .filter_map(|row| row.get("sha256").and_then(Value::as_str))
        .map(str::to_owned)
        .collect::<BTreeSet<_>>();
    let archive_refs = receipt.get("archive_refs").and_then(Value::as_array).cloned().unwrap_or_default();
    let mut archive_shas = BTreeSet::new();
    for reference in &archive_refs {
        let sha = reference.get("sha256").and_then(Value::as_str).unwrap_or("");
        archive_shas.insert(sha.to_owned());
        let matches = observations
            .iter()
            .filter(|(_, observation)| observation.get("sha256").and_then(Value::as_str) == Some(sha))
            .map(|(observation_id, _)| observation_id.clone())
            .collect::<Vec<_>>();
        let path = reference.get("path").and_then(Value::as_str).unwrap_or("");
        if matches.len() != 1 || !path.ends_with(matches.first().map_or("\0", String::as_str)) {
            strict_errors.push("replacement_receipt_archive_digest_mismatch".to_owned());
        }
    }
    if archive_shas != observation_shas {
        strict_errors.push("replacement_receipt_archive_observation_set_mismatch".to_owned());
    }

    let postmaster = receipt.get("postmaster").cloned().unwrap_or(Value::Null);
    let server_version = postmaster.get("server_version_num").and_then(Value::as_u64).unwrap_or(0);
    if !nonempty(postmaster.get("lifecycle_identity").unwrap_or(&Value::Null))
        || !(180000..190000).contains(&server_version)
    {
        strict_errors.push("replacement_receipt_pg18_lifecycle_identity_invalid".to_owned());
    }
    let network = receipt.get("network").cloned().unwrap_or(Value::Null);
    let environment = receipt.get("environment").cloned().unwrap_or(Value::Null);
    let result = receipt.get("result").cloned().unwrap_or(Value::Null);
    if bool_field(&network, "witnessed") != Some(true)
        || bool_field(&environment, "witnessed") != Some(true)
        || environment.get("secret_values").and_then(Value::as_str) != Some("redacted")
    {
        strict_errors.push("replacement_receipt_witness_invalid".to_owned());
    }
    if result.get("outcome").and_then(Value::as_str) != Some("pass") {
        strict_errors.push("replacement_receipt_result_not_pass".to_owned());
    }

    match evidence_graph {
        Some(graph) => strict_errors.extend(validate_evidence_graph_strict(graph, receipt, candidate_hash)),
        None if require_evidence_graph => strict_errors.push("evidence_graph_missing".to_owned()),
        None => {}
    }
    strict_errors = unique_sorted(strict_errors);
    if !strict_errors.is_empty() {
        output["receipt_valid"] = Value::Bool(false);
        if let Some(states) = output.get_mut("handoffs").and_then(Value::as_object_mut) {
            for value in states.values_mut() {
                *value = Value::String("open".to_owned());
            }
        }
        let mut output_errors = output
            .get("errors")
            .and_then(Value::as_array)
            .cloned()
            .unwrap_or_default()
            .iter()
            .filter_map(Value::as_str)
            .map(str::to_owned)
            .collect::<Vec<_>>();
        output_errors.extend(strict_errors.iter().cloned());
        output["errors"] = json!(unique_sorted(output_errors));
        hard.extend(strict_errors.iter().cloned());
        projection_valid = false;
    }
    StrictReceiptValidation {
        output,
        hard_errors: unique_sorted(hard),
        projection_valid,
        selected_requirement_ids: {
            let mut rows = selected;
            rows.sort();
            rows.dedup();
            rows
        },
        strict_errors,
    }
}

fn digest_hex(label: &str) -> String {
    support::sha256_hex(label.as_bytes())
}

fn mini_receipt(candidate_hash: &str, catalog_pin: &str) -> Value {
    let vector: Value = serde_json::from_slice(
        &fs::read(support::repo_root().join("v25/tests/fixtures/c2_algebra/GV-X001-valid-replacement-receipt.json"))
            .expect("GV-X001 read"),
    )
    .expect("GV-X001 json");
    let mut receipt = vector["l3"]["receipt"].clone();
    receipt["candidate"]["manifest_hash"] = json!(candidate_hash);
    receipt["permit"]["bound_candidate_manifest_hash"] = json!(candidate_hash);
    receipt["permit"]["authorized_recipe_catalog_sha256"] = json!(catalog_pin);
    for handoff in receipt["handoffs"].as_array_mut().expect("handoffs") {
        handoff["candidate_hash"] = json!(candidate_hash);
    }
    receipt
}

fn strict_graph(receipt: &Value, candidate_hash: &str) -> Value {
    let receipt_digest = canonical_sha(receipt);
    let permit_digest = receipt["permit"]["permit_digest"].as_str().expect("permit digest").to_owned();
    let raw0 = digest_hex("raw-seed-0");
    let raw25 = digest_hex("raw-seed-25");
    let postrun = digest_hex("postrun");
    let observations = receipt["observations"]
        .as_object()
        .expect("observations")
        .values()
        .filter_map(|row| row.get("sha256").and_then(Value::as_str))
        .collect::<Vec<_>>();
    let nodes = json!([
        {"id":"manifest","kind":"frozen_candidate_manifest","digest":candidate_hash},
        {"id":"raw0","kind":"raw_seed_archive","seed":0,"digest":raw0},
        {"id":"raw25","kind":"raw_seed_archive","seed":25,"digest":raw25},
        {"id":"aggregate","kind":"post_dual_run_aggregate_closure","digest":digest_hex("aggregate"),"seed_archive_digests":{"0":raw0,"25":raw25}},
        {"id":"permit","kind":"detached_permit","digest":permit_digest},
        {"id":"lifecycle","kind":"l3_run_and_archive","digest":digest_hex("lifecycle"),"observation_digests":observations},
        {"id":"receipt","kind":"replacement_receipt","digest":receipt_digest},
        {"id":"postrun","kind":"postrun_runtime_bindings","digest":postrun},
        {"id":"closure","kind":"canonical_closure_output","digest":digest_hex("closure"),"input_digests":[receipt_digest,postrun]},
    ]);
    let id = |index: usize| nodes[index]["id"].as_str().unwrap().to_owned();
    json!({
        "schema":"v25-c2-replacement-evidence-graph-v1",
        "nodes":nodes,
        "edges":[
            {"from":id(0),"to":id(1)}, {"from":id(0),"to":id(2)},
            {"from":id(1),"to":id(3)}, {"from":id(2),"to":id(3)},
            {"from":id(3),"to":id(4)}, {"from":id(4),"to":id(5)},
            {"from":id(5),"to":id(6)}, {"from":id(5),"to":id(7)},
            {"from":id(6),"to":id(8)}, {"from":id(7),"to":id(8)},
        ]
    })
}

fn strict_fixture() -> (CatalogInfo, Value, Value, String) {
    let catalog = load_recipe_catalog();
    let candidate = digest_hex("mini-candidate");
    let receipt = mini_receipt(&candidate, LEGACY_ALGEBRA_VECTOR_CATALOG_PIN);
    let graph = strict_graph(&receipt, &candidate);
    (catalog, receipt, graph, candidate)
}

fn validate_fixture(receipt: &Value, graph: Option<&Value>, candidate: &str) -> StrictReceiptValidation {
    let catalog = load_recipe_catalog();
    validate_receipt_strict(
        receipt,
        Some(candidate),
        false,
        &catalog,
        graph,
        "algebra_fixture",
        None,
        true,
        true,
    )
}

#[test]
fn c2_replacement_l3_receipt_standalone_validation() {
    let (catalog, receipt, graph, candidate) = strict_fixture();
    let positive = validate_fixture(&receipt, Some(&graph), &candidate);
    assert_eq!(positive.strict_errors, Vec::<String>::new(), "positive strict errors");
    assert_eq!(positive.output["receipt_valid"], Value::Bool(true));
    assert_eq!(
        positive.output["handoffs"],
        json!({"LANG-LIFECYCLE/rust_pg":"discharged","PGNUM/i_live_reader_readback":"discharged"})
    );
    assert_eq!(
        positive.selected_requirement_ids,
        vec!["handoff:LANG-LIFECYCLE/rust_pg".to_owned(), "handoff:PGNUM/i_live_reader_readback".to_owned()]
    );

    let mut wrong_candidate = receipt.clone();
    wrong_candidate["candidate"]["manifest_hash"] = json!(digest_hex("other-candidate"));
    let rejected = validate_fixture(&wrong_candidate, Some(&graph), &candidate);
    assert!(!rejected.output["receipt_valid"].as_bool().unwrap_or(true));
    assert!(rejected.output["errors"].as_array().expect("errors").iter().any(|row| row == "candidate_hash_mismatch"));

    let mut synthetic = receipt.clone();
    synthetic["synthetic"] = json!(true);
    synthetic["synthetic_id"] = json!("synthetic-mini");
    synthetic["assumed_candidate_hash"] = json!(candidate);
    synthetic["generated_marker"] = json!("projection-only");
    let synthetic_graph = strict_graph(&synthetic, &candidate);
    let rejected = validate_fixture(&synthetic, Some(&synthetic_graph), &candidate);
    assert!(rejected.strict_errors.is_empty(), "base hard error must reject before strict additions: {rejected:?}");
    assert!(rejected.hard_errors.iter().any(|row| row == "synthetic_receipt_not_authoritative"));

    let production = validate_receipt_strict(
        &receipt,
        Some(&candidate),
        false,
        &catalog,
        Some(&graph),
        "production",
        None,
        false,
        true,
    );
    assert!(production.strict_errors.iter().any(|row| row == "recipe_catalog_coverage_incomplete"));
    assert!(production.strict_errors.iter().any(|row| row == "replacement_receipt_permit_catalog_mismatch"));
    assert!(!production.output["receipt_valid"].as_bool().unwrap_or(true));

    let catalog_errors = validate_recipe_catalog(&catalog.document).1;
    assert!(catalog_errors.is_empty(), "catalog errors: {catalog_errors:?}");
    assert_eq!(
        catalog.sha256,
        "f468b94dc4dd2bfedb5b60abba89ea954abb54428c26568e518f998f39cd12fb",
        "canonical production catalog digest must match the Python implementation"
    );
    assert_eq!(
        catalog.fixture_sha256,
        "827af13bd5bbd769295c55714cad5467d42bead02d52f0e7ee0676522f2635bb",
        "canonical algebra-fixture catalog digest must match the Python implementation"
    );
    assert_eq!(catalog.coverage_complete, false, "pre-freeze catalog must honestly remain incomplete");
}

#[test]
fn c2_replacement_l3_receipt_recipe_and_handoff_negatives() {
    let (_catalog, receipt, _graph, candidate) = strict_fixture();
    for (label, mutate, wanted) in [
        ("unknown recipe", 0usize, "replacement_receipt_recipe_unknown"),
        ("row mismatch", 1usize, "replacement_receipt_recipe_row_mismatch"),
    ] {
        let mut bad = receipt.clone();
        if label == "unknown recipe" {
            bad["recipes"][0]["recipe"] = json!("not-in-catalog");
        } else {
            bad["recipes"][0]["row_id"] = json!("LANG-LIFECYCLE/rust_pg");
        }
        let bad_graph = strict_graph(&bad, &candidate);
        let outcome = validate_fixture(&bad, Some(&bad_graph), &candidate);
        assert!(outcome.strict_errors.iter().any(|row| row == wanted), "{label}: {outcome:?}");
        assert!(!outcome.output["receipt_valid"].as_bool().unwrap_or(true));
        let _ = mutate;
    }

    let mut missing = receipt.clone();
    missing["handoffs"].as_array_mut().expect("handoffs").remove(1);
    let missing_graph = strict_graph(&missing, &candidate);
    let outcome = validate_fixture(&missing, Some(&missing_graph), &candidate);
    assert!(outcome.strict_errors.iter().any(|row| row == "replacement_receipt_handoff_set_not_exact"));

    let mut extra = receipt.clone();
    let mut extra_handoff = extra["handoffs"][0].clone();
    extra_handoff["handoff_id"] = json!("EXTRA/handoff");
    extra["handoffs"].as_array_mut().expect("handoffs").push(extra_handoff);
    let extra_graph = strict_graph(&extra, &candidate);
    let outcome = validate_fixture(&extra, Some(&extra_graph), &candidate);
    assert!(outcome.strict_errors.iter().any(|row| row == "replacement_receipt_handoff_set_not_exact"));

    let mut stale = receipt.clone();
    stale["permit"]["permit_digest"] = json!(digest_hex("stale-permit"));
    let stale_graph = strict_graph(&stale, &candidate);
    let outcome = validate_fixture(&stale, Some(&stale_graph), &candidate);
    assert!(!outcome.strict_errors.iter().any(|row| row == "stale_permit"), "self-consistent digest is not stale");
    let mut mismatched_graph = strict_graph(&receipt, &candidate);
    let outcome = validate_fixture(&stale, Some(&mismatched_graph), &candidate);
    assert!(outcome.strict_errors.iter().any(|row| row == "stale_permit"));
    mismatched_graph["nodes"][4]["digest"] = json!(digest_hex("stale-permit"));
    let outcome = validate_fixture(&stale, Some(&mismatched_graph), &candidate);
    assert!(!outcome.strict_errors.iter().any(|row| row == "stale_permit"), "matching permit node cures stale marker");
}

#[test]
fn c2_replacement_l3_receipt_graph_negatives() {
    let (_catalog, receipt, graph, candidate) = strict_fixture();
    let positive = validate_fixture(&receipt, Some(&graph), &candidate);
    assert!(positive.strict_errors.is_empty(), "positive graph fixture invalid: {:?}", positive.strict_errors);

    let mut cycle = graph.clone();
    cycle["edges"].as_array_mut().expect("edges").push(json!({"from":"closure","to":"manifest"}));
    let outcome = validate_fixture(&receipt, Some(&cycle), &candidate);
    assert!(outcome.strict_errors.iter().any(|row| row == "evidence_graph_cycle"));

    let mut compile_time = graph.clone();
    compile_time["edges"].as_array_mut().expect("edges").push(json!({"from":"postrun","to":"permit"}));
    let outcome = validate_fixture(&receipt, Some(&compile_time), &candidate);
    assert!(outcome.strict_errors.iter().any(|row| row == "postrun_compile_time_binding"));

    let mut unknown = graph.clone();
    unknown["nodes"][1]["inputs"] = json!(["f".repeat(64)]);
    let outcome = validate_fixture(&receipt, Some(&unknown), &candidate);
    assert!(outcome.strict_errors.iter().any(|row| row == "evidence_graph_unknown_hash"));

    let mut changed_archive = graph.clone();
    changed_archive["nodes"][1]["digest"] = json!(digest_hex("changed-archive"));
    let outcome = validate_fixture(&receipt, Some(&changed_archive), &candidate);
    assert!(outcome.strict_errors.iter().any(|row| row == "changed_archive_digest"));

    let mut missing_edge = graph.clone();
    missing_edge["edges"] = json!(missing_edge["edges"].as_array().expect("edges").iter().filter(|edge| {
        !(edge["from"] == "aggregate" && edge["to"] == "permit")
    }).cloned().collect::<Vec<_>>());
    let outcome = validate_fixture(&receipt, Some(&missing_edge), &candidate);
    assert!(outcome.strict_errors.iter().any(|row| row == "evidence_graph_required_chain_missing"));

    let no_graph = validate_fixture(&receipt, None, &candidate);
    assert!(no_graph.strict_errors.iter().any(|row| row == "evidence_graph_missing"));
}
