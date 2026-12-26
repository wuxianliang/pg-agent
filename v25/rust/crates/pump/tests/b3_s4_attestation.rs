//! S4 attestation/schema/recipe/approval-snapshot contract tests.  Inputs are
//! the private S4 offline fixture evidence; tests perform no network or DB IO.

use pg_agent_pump::attestation::{validate_attestation, verify_registry_binding};
use pg_agent_pump::descriptor;
use pg_agent_pump::registry::{ApprovalSnapshot, RegistryRevision, load_approval_snapshot};
use pg_agent_pump::renderers::RendererRegistry;
use pg_agent_pump::schema::Value;
use pg_agent_pump::tool_pages;
use serde_json::Value as J;
use std::fs;
use std::path::{Path, PathBuf};

fn root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .ancestors()
        .nth(4)
        .unwrap()
        .to_path_buf()
}
fn evidence(path: &str) -> Vec<u8> {
    fs::read(
        root()
            .join("prompt-exports/v25-m1-b3-s4-20261127-01/evidence")
            .join(path),
    )
    .expect("S4 run-03 evidence must exist")
}
fn schema_bytes() -> Vec<u8> {
    fs::read(root().join("v25/gate/artifact_attestation_m1.schema.json")).unwrap()
}
fn attestation_json() -> J {
    serde_json::from_slice(&evidence("b3_attestation_run-03.json")).unwrap()
}
fn validate_mutant(value: J) -> &'static str {
    let raw = serde_json::to_vec(&value).unwrap();
    validate_attestation(&schema_bytes(), &raw)
        .unwrap_err()
        .reason
}

#[test]
fn b3_s4_attestation_positive_matches_python_reference() {
    let schema = schema_bytes();
    let raw = evidence("b3_attestation_run-03.json");
    let validated = validate_attestation(&schema, &raw).unwrap();
    let fixture: J = serde_json::from_slice(&evidence("fixture_build_run-03.json")).unwrap();
    let python = &fixture["attestation"];
    assert_eq!(
        validated.attestation_sha256,
        python["attestation_sha256"].as_str().unwrap()
    );
    assert_eq!(
        validated.schema_sha256,
        python["schema_sha256"].as_str().unwrap()
    );
    assert_eq!(validated.registry_revision, "b3-six-language-s4-01");
    assert_eq!(validated.languages.len(), 6);
    verify_registry_binding(
        &validated,
        "b3-six-language-s4-01",
        python["approved_snapshot_sha256"].as_str().unwrap(),
        python["launcher_sha256"].as_str().unwrap(),
    )
    .unwrap();
    assert!(
        verify_registry_binding(
            &validated,
            "wrong",
            "0".repeat(64).as_str(),
            "0".repeat(64).as_str()
        )
        .is_err()
    );
}

#[test]
fn b3_s4_attestation_negative_classes_are_exact() {
    let positive = attestation_json();

    let mut missing = positive.clone();
    missing.as_object_mut().unwrap().remove("format");
    assert_eq!(validate_mutant(missing), "attestation_schema");

    let mut planned = serde_json::to_vec(&positive).unwrap();
    planned.extend_from_slice(b"planned_M1");
    assert_eq!(
        validate_attestation(&schema_bytes(), &planned)
            .unwrap_err()
            .reason,
        "attestation_planned_m1"
    );

    let mut multi = positive.clone();
    multi
        .as_object_mut()
        .unwrap()
        .insert("second_artifact".into(), J::Null);
    assert_eq!(validate_mutant(multi), "attestation_schema");

    let mut sidecar = positive.clone();
    sidecar["languages"][0]["isolated_directory"]["exact_entry_names"]
        .as_array_mut()
        .unwrap()
        .push(J::String("sidecar".into()));
    assert_eq!(validate_mutant(sidecar), "attestation_schema");

    let mut dynlib = positive.clone();
    dynlib["languages"][3]["dependencies"]["dynamic_libraries"] = serde_json::json!([
        {"dependency":"/tmp/libevil.dylib","resolved":"/tmp/libevil.dylib","allowed_prefix":false}
    ]);
    assert_eq!(
        validate_mutant(dynlib),
        "attestation_undeclared_dynamic_library"
    );

    let mut ts = positive.clone();
    ts["languages"][2]["type_check"] = J::String("not_applicable".into());
    assert_eq!(validate_mutant(ts), "attestation_ts_typecheck");

    let mut launcher = positive.clone();
    launcher["languages"][3]["runtime"]["sha256"] = J::String("0".repeat(64));
    assert_eq!(validate_mutant(launcher), "attestation_launcher_binding");
}

#[test]
fn b3_s4_generated_approval_snapshot_loads_through_s2_contract() {
    let raw = evidence("b3_bootstrap_approval_source_run-03.json");
    let loaded = load_approval_snapshot(&raw).unwrap();
    let ApprovalSnapshot::BootstrapMatrix(rows) = loaded else {
        panic!("expected bootstrap matrix");
    };
    assert_eq!(rows.cases.len(), 1);
    let case = &rows.cases[0];
    assert_eq!(
        case.digest.as_deref(),
        Some("075d2abf921aa7aad33b54b23d370ce63cc5678bbdb4a2bd4cbbf7fad33263af")
    );
    let source = case.snapshot.as_ref().unwrap().clone();
    assert_eq!(source.revision(), "b3-six-language-s4-01");
    let revision = RegistryRevision::validate(source).unwrap();
    assert_eq!(revision.entries().len(), 6);
}

#[test]
fn b3_s4_recipe_descriptors_output_render_and_page_are_real() {
    let registry = RendererRegistry::builtins();
    for language in ["python", "javascript", "typescript", "go", "rust", "swift"] {
        let path = root().join(format!(
            "v25/tests/fixtures/backends/b3_{language}_recipe.json"
        ));
        let recipe: J = serde_json::from_slice(&fs::read(path).unwrap()).unwrap();
        let descriptor_raw = serde_json::to_vec(&recipe["descriptor"]).unwrap();
        let parsed = descriptor::parse_descriptor(&descriptor_raw).unwrap();
        let owned = descriptor::validate_descriptor(parsed.view(), None, &registry).unwrap();
        assert_eq!(owned.key(), "b3.lifecycle");
        assert_eq!(owned.render().id, "v24.text.plain");
        let output_schema = owned.compile_output().unwrap();
        let output =
            Value::parse_j(br#"{"text":"invoke:fixture","truncated":false,"spill_path":""}"#)
                .unwrap();
        output_schema.validate(output.view()).unwrap();
        let rendered = registry
            .render(owned.render(), output.view(), output.view())
            .unwrap();
        assert!(!rendered.content().view().j_bytes().unwrap().is_empty());
        tool_pages::validate_page(owned.render(), output.view(), output.view()).unwrap();
    }
}
