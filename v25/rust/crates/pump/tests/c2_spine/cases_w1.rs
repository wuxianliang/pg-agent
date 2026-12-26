#![allow(dead_code)]

use std::fs;
use std::path::Path;

use pg_agent_pump::canonical::PythonPolicy;
use pg_agent_pump::clock::OwnerEpoch;
use pg_agent_pump::db::HostDb;
use pg_agent_pump::descriptor::validate_descriptor;
use pg_agent_pump::dispatch::owner::ModelOwnerParts;
use pg_agent_pump::dispatch::{ClaimOutcome, ClaimSelection, EffectKind, Idle, Pump, ResourceKind};
use pg_agent_pump::journal::HostJournal;
use pg_agent_pump::registry::{ApprovalOrigin, ApprovedSource, PinView, Registry, sha256_hex};
use pg_agent_pump::renderers::RendererRegistry;
use pg_agent_pump::schema::{self, CompiledSchema, Node, SchemaKind, Value as SchemaValue};
use pg_agent_pump::tool_pages;
use pg_agent_pump::tool_results;
use pg_agent_pump::types::RoundStats;
use serde_json::{Value, json};

use crate::fake_pg::{FakePg, Operation, ResponsePlan, Script, WireEvent};
use crate::support::run;
use crate::tool_fixture::{
    ApprovedFixture, EntryProtocol, OWNER, PARENT_EFFECT, RUN, SCOPE, TempDir,
    canonical_json_bytes, capture_fixture, empty_installs_page, hex_encode, legacy_pg_bytes,
    seed_parent_finish,
};

const LEASE_PLUS: &str = "2000-01-01T00:00:30+00:00";
const TEST_REQUEST_READ: &str = "c2_w1_plugin_approval_request_read_table";
const TEST_REGISTRY_MUTATION: &str = "c2_w1_plugin_approval_registry_and_mutation_table";
const TEST_VALIDATOR: &str = "c2_w1_plugin_v2_result_validator_table";
const TEST_WIRE: &str = "c2_w1_plugin_v2_wire_execution_table";
const TEST_RESOURCE: &str = "c2_w1_resource_handler_shape_table";

fn emit_evidence(test: &str, mut value: Value) {
    let object = value.as_object_mut().expect("w1 evidence object");
    object.insert("format".into(), json!("v25-m1-c2-w1-evidence"));
    object.insert("v".into(), json!(1));
    object.insert("test".into(), json!(test));
    object.entry("result").or_insert_with(|| json!("pass"));
    crate::evidence::emit_test_evidence(test, value);
}

fn effect_row(
    effect: &str,
    kind: &str,
    request: Value,
    run_id: Option<&str>,
    pin_id: Option<&str>,
) -> Value {
    json!({
        "v":1,
        "effect":{
            "effect_id":effect,
            "run_id":run_id,
            "scope_id":SCOPE,
            "kind":kind,
            "status":"claimed",
            "attempt_no":1,
            "fence":1,
            "claim_owner":OWNER,
            "lease_until":LEASE_PLUS,
            "request":request,
            "pin_id":pin_id,
            "parent_effect_id":PARENT_EFFECT,
            "ordinal":0
        }
    })
}

fn operation_sequence(observation: &crate::fake_pg::Observation) -> Vec<Operation> {
    observation
        .events
        .iter()
        .filter_map(|event| match event {
            WireEvent::Extended { operation, .. } => Some(*operation),
            _ => None,
        })
        .filter(|operation| *operation != Operation::Identity)
        .collect()
}

fn journal_rows(path: &Path) -> Vec<Value> {
    fs::read_to_string(path)
        .expect("w1 journal read")
        .lines()
        .filter(|line| !line.is_empty())
        .map(|line| serde_json::from_str(line).expect("w1 journal json"))
        .collect()
}

fn rows_for_effect<'a>(rows: &'a [Value], effect: &str) -> Vec<&'a Value> {
    rows.iter()
        .filter(|row| row.get("effect_id").and_then(Value::as_str) == Some(effect))
        .collect()
}

fn payload_for(rows: &[Value], effect: &str, event: &str) -> Value {
    rows_for_effect(rows, effect)
        .into_iter()
        .find(|row| row.get("event_type").and_then(Value::as_str) == Some(event))
        .and_then(|row| row.get("payload").cloned())
        .unwrap_or_else(|| panic!("missing journal payload {event} for {effect}"))
}

struct FlowCapture {
    rows: Vec<Value>,
    operations: Vec<Operation>,
    stats: RoundStats,
    no_io: bool,
}

async fn connect_owner(fake: &FakePg, journal: &Path, registry: Option<Registry>) -> Pump<Idle> {
    let dsn = fake.dsn("c2w1");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("w1 fake pg connect");
    let journal = HostJournal::open(journal).expect("w1 journal open");
    let model: Option<ModelOwnerParts> = None;
    Pump::try_new(db, journal, model, registry, PythonPolicy::default()).expect("w1 pump connect")
}

fn tool_script(
    _fixture: &ApprovedFixture,
    effect: &str,
    request: Value,
    pin_response: ResponsePlan,
    install_response: ResponsePlan,
    pin_id: Option<&str>,
    settle: &str,
) -> Script {
    let row = effect_row(effect, "tool_call", request, Some(RUN), pin_id).to_string();
    Script::new()
        .with_server_micros(0)
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(Operation::ReadEffect, ResponsePlan::json(row.clone()))
        .on(Operation::ReadOther, pin_response)
        .on(Operation::ReadOther, install_response)
        .on(Operation::ReadEffect, ResponsePlan::json(row))
        .on(Operation::Settle, Script::settle_committed(effect, settle))
}

fn run_tool_flow_with_script_and_registry(
    _fixture: &ApprovedFixture,
    effect: &str,
    script: Script,
    registry: Registry,
) -> FlowCapture {
    let scratch = TempDir::new("w1-tool-flow");
    let journal_path = scratch.path().join("host.journal");
    seed_parent_finish(&journal_path, OWNER);
    let (observation, stats, no_io) = run(async {
        let fake = FakePg::start(script).expect("w1 fake pg start");
        let owner = connect_owner(&fake, &journal_path, Some(registry)).await;
        let selection = ClaimSelection {
            effect_id: effect.to_owned(),
            kind: EffectKind::Tool,
            adapter_timeout_s: None,
            resource_kind: None,
        };
        let (owner, outcome) = owner
            .claim_and_reread(selection)
            .await
            .expect("w1 tool claim");
        let claimed = match outcome {
            ClaimOutcome::Claimed(claimed) => claimed,
            ClaimOutcome::Conflict => panic!("w1 tool claim conflict"),
        };
        let (owner, prepared) = owner.prepare_effect(claimed).expect("w1 tool prepare");
        let no_io = prepared.is_no_io();
        let idle = owner.run_prepared(prepared).await.expect("w1 tool run");
        let stats = idle.core().stats().clone();
        drop(idle);
        (fake.observation(), stats, no_io)
    });
    FlowCapture {
        rows: journal_rows(&journal_path),
        operations: operation_sequence(&observation),
        stats,
        no_io,
    }
}

fn run_tool_flow_with_script(
    fixture: &ApprovedFixture,
    effect: &str,
    script: Script,
) -> FlowCapture {
    run_tool_flow_with_script_and_registry(fixture, effect, script, fixture.registry())
}

fn run_tool_case(
    fixture: &ApprovedFixture,
    effect: &str,
    request: Value,
    pin_response: ResponsePlan,
    install_response: ResponsePlan,
    pin_id: Option<&str>,
    settle: &str,
) -> FlowCapture {
    let script = tool_script(
        fixture,
        effect,
        request,
        pin_response,
        install_response,
        pin_id,
        settle,
    );
    run_tool_flow_with_script(fixture, effect, script)
}

fn resource_request(fixture: &ApprovedFixture, kind: ResourceKind, target: Option<&str>) -> Value {
    match kind {
        ResourceKind::HostPrepare | ResourceKind::HostRelease => json!({
            "install_id":fixture.install_id,
            "reservation":"reservation-c2-w1"
        }),
        ResourceKind::InspectResource => json!({
            "install_id":fixture.install_id,
            "target":target.expect("w1 inspect target"),
            "target_reservation":"reservation-c2-w1"
        }),
    }
}

fn run_resource_case(
    fixture: Option<&ApprovedFixture>,
    effect: &str,
    kind: ResourceKind,
    request: Value,
    settle: &str,
) -> FlowCapture {
    let scratch = TempDir::new("w1-resource-flow");
    let journal_path = scratch.path().join("host.journal");
    let row = effect_row(effect, kind.as_str(), request, None, None).to_string();
    let installs = fixture.map_or_else(empty_installs_page, ApprovedFixture::installs_page);
    let script = Script::new()
        .with_server_micros(0)
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(Operation::ReadEffect, ResponsePlan::json(row.clone()))
        .on(Operation::ReadOther, ResponsePlan::json(installs))
        .on(Operation::ReadEffect, ResponsePlan::json(row))
        .on(Operation::Settle, Script::settle_committed(effect, settle));
    let (observation, stats, no_io) = run(async {
        let fake = FakePg::start(script).expect("w1 fake pg start");
        let owner = connect_owner(
            &fake,
            &journal_path,
            fixture.map(|fixture| fixture.registry()),
        )
        .await;
        let selection = ClaimSelection {
            effect_id: effect.to_owned(),
            kind: EffectKind::Resource,
            adapter_timeout_s: None,
            resource_kind: Some(kind),
        };
        let (owner, outcome) = owner
            .claim_and_reread(selection)
            .await
            .expect("w1 resource claim");
        let claimed = match outcome {
            ClaimOutcome::Claimed(claimed) => claimed,
            ClaimOutcome::Conflict => panic!("w1 resource claim conflict"),
        };
        let (owner, prepared) = owner.prepare_effect(claimed).expect("w1 resource prepare");
        let no_io = prepared.is_no_io();
        let idle = owner.run_prepared(prepared).await.expect("w1 resource run");
        let stats = idle.core().stats().clone();
        drop(idle);
        (fake.observation(), stats, no_io)
    });
    FlowCapture {
        rows: journal_rows(&journal_path),
        operations: operation_sequence(&observation),
        stats,
        no_io,
    }
}

fn assert_noio_tool(capture: &FlowCapture, effect: &str, expected_code: &str) {
    assert!(capture.no_io, "case must stop before external IO");
    assert_eq!(capture.stats.executed.decimal(), "1");
    assert_eq!(capture.stats.settled.decimal(), "1");
    let finished = payload_for(&capture.rows, effect, "dispatch_finished");
    assert_eq!(
        finished.pointer("/outcome/class").and_then(Value::as_str),
        Some("failure")
    );
    assert_eq!(
        finished
            .pointer("/outcome/body/result/output/code")
            .and_then(Value::as_str),
        Some(expected_code)
    );
    assert_eq!(
        capture.operations.last(),
        Some(&Operation::Settle),
        "no-IO failure must settle once without spawning"
    );
}

fn pin_page_with_items(items: Value, has_more: bool, cursor: Value) -> String {
    json!({"v":1,"items":items,"limit":64,"has_more":has_more,"next_cursor":cursor}).to_string()
}

fn error_page(code: &str) -> ResponsePlan {
    ResponsePlan::json(json!({"v":1,"error":{"code":code}}).to_string())
}

fn empty_pins_page() -> String {
    pin_page_with_items(json!([]), false, Value::Null)
}

fn pin_with_provider_install(fixture: &ApprovedFixture, install: Value) -> String {
    let mut page: Value = serde_json::from_str(&fixture.pins_page()).expect("pin page json");
    page.pointer_mut("/items/0/provider_install_id")
        .map(|slot| *slot = install)
        .expect("pin provider install slot");
    page.to_string()
}

fn valid_fixture(fixture: &ApprovedFixture) -> (ResponsePlan, ResponsePlan) {
    (
        ResponsePlan::json(fixture.pins_page()),
        ResponsePlan::json(fixture.installs_page()),
    )
}

fn request_read_scenario(
    fixture: &ApprovedFixture,
    variant: &str,
) -> (
    Value,
    ResponsePlan,
    ResponsePlan,
    Option<String>,
    &'static str,
) {
    let (valid_pin, valid_install) = valid_fixture(fixture);
    match variant {
        "bad_request" => (
            json!([]),
            valid_pin,
            valid_install,
            Some(fixture.pin_id.clone()),
            "tool_request_invalid",
        ),
        "bad_key" => (
            json!({"key":7,"args":{}}),
            valid_pin,
            valid_install,
            Some(fixture.pin_id.clone()),
            "tool_request_invalid",
        ),
        "bad_args" => (
            json!({"key":fixture.tool_key,"args":[]}),
            valid_pin,
            valid_install,
            Some(fixture.pin_id.clone()),
            "tool_request_invalid",
        ),
        "pin_missing" => (
            fixture.tool_request(),
            valid_pin,
            valid_install,
            None,
            "pin_missing",
        ),
        "pin_read_error" => (
            fixture.tool_request(),
            error_page("pin_read_failed"),
            valid_install,
            Some(fixture.pin_id.clone()),
            "pins_unavailable",
        ),
        "pin_not_found" => (
            fixture.tool_request(),
            ResponsePlan::json(empty_pins_page()),
            valid_install,
            Some(fixture.pin_id.clone()),
            "pin_not_found",
        ),
        "pin_bad_cursor" => (
            fixture.tool_request(),
            ResponsePlan::json(pin_page_with_items(json!([]), true, Value::Null)),
            valid_install,
            Some(fixture.pin_id.clone()),
            "pins_unavailable",
        ),
        "install_id_bad" => (
            fixture.tool_request(),
            ResponsePlan::json(pin_with_provider_install(fixture, json!(7))),
            valid_install,
            Some(fixture.pin_id.clone()),
            "install_not_found",
        ),
        "install_read_error" => (
            fixture.tool_request(),
            valid_pin,
            error_page("install_read_failed"),
            Some(fixture.pin_id.clone()),
            "install_not_found",
        ),
        "install_not_found" => (
            fixture.tool_request(),
            valid_pin,
            ResponsePlan::json(empty_installs_page()),
            Some(fixture.pin_id.clone()),
            "install_not_found",
        ),
        "install_bad_cursor" => (
            fixture.tool_request(),
            valid_pin,
            ResponsePlan::json(pin_page_with_items(json!([]), true, Value::Null)),
            Some(fixture.pin_id.clone()),
            "install_not_found",
        ),
        other => panic!("unknown approval request/read scenario {other}"),
    }
}

fn c2_w1_plugin_approval_request_read_table() {
    let variants = [
        "bad_request",
        "bad_key",
        "bad_args",
        "pin_missing",
        "pin_read_error",
        "pin_not_found",
        "pin_bad_cursor",
        "install_id_bad",
        "install_read_error",
        "install_not_found",
        "install_bad_cursor",
    ];
    let selections = ["single_entry_shared_spine", "fair_entry_shared_spine"];
    let mut rows = Vec::new();
    for selection in selections {
        for variant in variants {
            let fixture = capture_fixture(
                &format!("w1-approval-{selection}-{variant}"),
                "python",
                EntryProtocol::V2Plugin,
            );
            let (request, pin_response, install_response, pin_id, expected) =
                request_read_scenario(&fixture, variant);
            let effect = format!(
                "00000000-0000-0000-0000-00000000{:04x}",
                rows.len() + 0x1000
            );
            let capture = run_tool_case(
                &fixture,
                &effect,
                request,
                pin_response,
                install_response,
                pin_id.as_deref(),
                "failed",
            );
            assert_noio_tool(&capture, &effect, expected);
            assert!(
                !fixture.artifacts.marker.exists(),
                "{variant}/{selection} must not spawn the artifact"
            );
            rows.push(json!({
                "selection":selection,
                "variant":variant,
                "effect_id":effect,
                "no_io":capture.no_io,
                "observed_code":expected,
                "operations":capture.operations.iter().map(|op| format!("{op:?}")).collect::<Vec<_>>(),
                "spawn_marker":false
            }));
        }
    }
    assert_eq!(rows.len(), 22);
    emit_evidence(
        TEST_REQUEST_READ,
        json!({"approval_request_read":{"status":"executed","rows":rows}}),
    );
}

fn schema_value(value: &Value) -> SchemaValue {
    SchemaValue::parse_j(&serde_json::to_vec(value).expect("schema json encode"))
        .expect("schema value parse")
}

fn opaque_value() -> SchemaValue {
    SchemaValue::from_nodes(vec![Node::Opaque], 0).expect("opaque direct value")
}

fn descriptor_parts(
    fixture: &ApprovedFixture,
) -> (
    pg_agent_pump::descriptor::ValidatedDescriptor,
    CompiledSchema,
    CompiledSchema,
) {
    let document = schema_value(&fixture.descriptor);
    let validated = validate_descriptor(document.view(), None, &RendererRegistry::builtins())
        .expect("fixture descriptor validates");
    let parameters = validated.compile_parameters().expect("parameters compile");
    let output = validated.compile_output().expect("output compiles");
    (validated, parameters, output)
}

fn mutate_fixture_source(
    fixture: &ApprovedFixture,
    mutate: impl FnOnce(&mut Value),
) -> ApprovedSource {
    let mut document: Value = serde_json::from_slice(fixture.source.bytes()).expect("source json");
    mutate(&mut document);
    let raw = canonical_json_bytes(&document);
    let digest = sha256_hex(&raw);
    ApprovedSource::capture(raw, &digest, &fixture.revision, ApprovalOrigin::Bootstrap)
        .expect("mutated source capture")
}

fn replacement_source_with_descriptor(
    fixture: &ApprovedFixture,
    description: &str,
    revision: &str,
) -> ApprovedSource {
    let mut document: Value = serde_json::from_slice(fixture.source.bytes()).expect("source json");
    document["revision"] = json!(revision);
    let mut descriptor = fixture.descriptor.clone();
    descriptor
        .pointer_mut("/tool/description")
        .map(|value| *value = json!(description))
        .expect("replacement descriptor description");
    let descriptor_raw = serde_json::to_vec(&descriptor).expect("replacement descriptor encode");
    let descriptor_digest = sha256_hex(&legacy_pg_bytes(&descriptor));
    let tool = document
        .pointer_mut("/entries/0/entry/tools/0")
        .expect("replacement v2 tool entry");
    tool["descriptor_digest"] = json!(descriptor_digest);
    tool["descriptor_hex"] = json!(hex_encode(&descriptor_raw));
    let raw = canonical_json_bytes(&document);
    let digest = sha256_hex(&raw);
    ApprovedSource::capture(raw, &digest, revision, ApprovalOrigin::ReplaceRegistry)
        .expect("replacement source capture")
}

fn rewrite_artifact_fixture(
    mut fixture: ApprovedFixture,
    artifact_source: &str,
) -> ApprovedFixture {
    fs::write(&fixture.artifacts.artifact, artifact_source).expect("rewrite private artifact");
    let digest = crate::tool_fixture::sha256_file(&fixture.artifacts.artifact);
    let source = mutate_fixture_source(&fixture, |document| {
        let entry = document
            .pointer_mut("/entries/0/entry")
            .expect("registry entry");
        entry["artifact_digest"] = json!(digest);
    });
    fixture.artifacts.artifact_digest = digest;
    fixture.source = source;
    Registry::initial(fixture.source.clone()).expect("rewritten artifact registry");
    fixture
}

fn workspace_invalid_fixture(mut fixture: ApprovedFixture) -> ApprovedFixture {
    let missing = fixture.root.path().join("missing-workspace");
    let missing = missing.to_string_lossy().into_owned();
    fixture.source = mutate_fixture_source(&fixture, |document| {
        let entry = document
            .pointer_mut("/entries/0/entry")
            .expect("registry entry");
        entry["cwd"] = json!(missing);
        entry["workspace_root"] = json!(missing);
    });
    Registry::initial(fixture.source.clone())
        .expect("workspace-invalid source still validates syntactically");
    fixture
}

fn assert_preflight_noio(
    fixture: &ApprovedFixture,
    capture: &FlowCapture,
    effect: &str,
    code: &str,
) {
    assert_noio_tool(capture, effect, code);
    assert!(
        !fixture.artifacts.marker.exists(),
        "preflight/mutation case must not spawn"
    );
}

fn c2_w1_plugin_approval_registry_and_mutation_table() {
    let selections = ["single_entry_shared_spine", "fair_entry_shared_spine"];
    let mut rows = Vec::new();
    for selection in selections {
        let fixture = capture_fixture(
            &format!("w1-registry-{selection}"),
            "python",
            EntryProtocol::V2Plugin,
        );
        let registry = fixture.registry();
        let revision = registry.capture();
        let correct_key = fixture.install_key();
        let mut field_results = Vec::new();
        for field in [
            "identity",
            "version",
            "manifest_digest",
            "artifact_digest",
            "adapter_digest",
        ] {
            let mut install = correct_key.clone();
            let replacement = if field == "identity" || field == "version" {
                "mutated".to_owned()
            } else {
                sha256_hex(format!("mutated-{field}").as_bytes())
            };
            match field {
                "identity" => install.identity = replacement,
                "version" => install.version = replacement,
                "manifest_digest" => install.manifest_digest = replacement,
                "artifact_digest" => install.artifact_digest = replacement,
                "adapter_digest" => install.adapter_digest = replacement,
                _ => unreachable!(),
            }
            let failure = revision
                .lookup_install(&install)
                .err()
                .expect("five-field install mutation must not lookup");
            assert_eq!(failure.reason(), "adapter_not_approved");
            field_results.push(json!({"field":field,"reason":failure.reason()}));
        }

        let descriptor_bytes = serde_json::to_vec(&fixture.descriptor).expect("descriptor bytes");
        let pin = PinView::from_parts(
            Some(fixture.tool_key.clone()),
            &descriptor_bytes,
            &fixture.descriptor_digest,
        )
        .expect("correct pin view");
        assert!(
            revision
                .match_tool(&correct_key, &pin, &fixture.tool_key)
                .is_ok()
        );

        let mut wrong_descriptor = fixture.descriptor.clone();
        wrong_descriptor
            .pointer_mut("/tool/description")
            .map(|value| *value = json!("mutated descriptor"))
            .expect("descriptor description");
        let wrong_bytes = serde_json::to_vec(&wrong_descriptor).expect("wrong descriptor bytes");
        let wrong_pin = PinView::from_parts(
            Some(fixture.tool_key.clone()),
            &wrong_bytes,
            &fixture.descriptor_digest,
        )
        .expect("wrong descriptor pin view");
        let failure = revision
            .match_tool(&correct_key, &wrong_pin, &fixture.tool_key)
            .err()
            .expect("descriptor mutation must fail");
        assert_eq!(failure.reason(), "descriptor_mismatch");

        let wrong_digest = sha256_hex(b"wrong descriptor digest");
        let digest_pin = PinView::from_parts(
            Some(fixture.tool_key.clone()),
            &descriptor_bytes,
            &wrong_digest,
        )
        .expect("digest pin view");
        let failure = revision
            .match_tool(&correct_key, &digest_pin, &fixture.tool_key)
            .err()
            .expect("digest mutation must fail");
        assert_eq!(failure.reason(), "descriptor_digest_mismatch");

        let key_pin = PinView::from_parts(
            Some("c2.wrong".to_owned()),
            &descriptor_bytes,
            &fixture.descriptor_digest,
        )
        .expect("key pin view");
        let failure = revision
            .match_tool(&correct_key, &key_pin, &fixture.tool_key)
            .err()
            .expect("pin key mismatch must fail");
        assert_eq!(failure.reason(), "pin_key_mismatch");

        let v1_fixture = capture_fixture(
            &format!("w1-v1-key-{selection}"),
            "python",
            EntryProtocol::V1Adapter,
        );
        let (pin_response, install_response) = valid_fixture(&v1_fixture);
        let effect = format!(
            "00000000-0000-0000-0000-00000000{:04x}",
            rows.len() + 0x3000
        );
        let capture = run_tool_case(
            &v1_fixture,
            &effect,
            json!({"key":"c2.wrong","args":{}}),
            pin_response,
            install_response,
            Some(&v1_fixture.pin_id),
            "failed",
        );
        assert_preflight_noio(&v1_fixture, &capture, &effect, "tool_not_approved");

        for mutation in ["artifact_mutation", "runtime_mutation"] {
            let mutated = capture_fixture(
                &format!("w1-{mutation}-{selection}"),
                "python",
                EntryProtocol::V2Plugin,
            );
            let path = if mutation == "artifact_mutation" {
                &mutated.artifacts.artifact
            } else {
                &mutated.artifacts.runtime
            };
            fs::write(path, b"mutated private test artifact")
                .expect("mutate private artifact/runtime");
            let expected = if mutation == "artifact_mutation" {
                "artifact_digest_mismatch"
            } else {
                "runtime_digest_mismatch"
            };
            let (pin_response, install_response) = valid_fixture(&mutated);
            let effect = format!(
                "00000000-0000-0000-0000-00000000{:04x}",
                rows.len() + 0x3100
            );
            let capture = run_tool_case(
                &mutated,
                &effect,
                mutated.tool_request(),
                pin_response,
                install_response,
                Some(&mutated.pin_id),
                "failed",
            );
            assert_preflight_noio(&mutated, &capture, &effect, expected);
        }

        let resource_fixture = capture_fixture(
            &format!("w1-resource-block-{selection}"),
            "python",
            EntryProtocol::V2Plugin,
        );
        fs::remove_file(&resource_fixture.artifacts.artifact)
            .expect("remove private resource artifact");
        let effect = format!(
            "00000000-0000-0000-0000-00000000{:04x}",
            rows.len() + 0x3200
        );
        let capture = run_resource_case(
            Some(&resource_fixture),
            &effect,
            ResourceKind::HostPrepare,
            resource_request(&resource_fixture, ResourceKind::HostPrepare, None),
            "failed",
        );
        assert!(capture.no_io);
        assert!(!resource_fixture.artifacts.marker.exists());
        let finished = payload_for(&capture.rows, &effect, "dispatch_finished");
        assert_eq!(
            finished.pointer("/outcome/class").and_then(Value::as_str),
            Some("failure")
        );
        assert_eq!(
            finished
                .pointer("/outcome/body/result/prepared")
                .and_then(Value::as_bool),
            Some(false)
        );
        assert_eq!(
            finished
                .pointer("/outcome/body/result/reason")
                .and_then(Value::as_str),
            Some("preflight")
        );

        let replacement_revision = format!("{}-w1b-replacement", fixture.revision);
        let replacement_source = replacement_source_with_descriptor(
            &fixture,
            "c2 w1b replacement descriptor",
            &replacement_revision,
        );
        let mut replacement_registry = fixture.registry();
        let captured_before = replacement_registry.capture();
        let captured_before_revision = captured_before.revision().to_owned();
        let wrong_expected = replacement_registry
            .replace_registry("not-the-current-revision", replacement_source.clone())
            .expect_err("wrong expected revision must fail before mutation");
        assert_eq!(wrong_expected.reason(), "snapshot_expected_revision");
        assert_eq!(
            replacement_registry.capture().revision(),
            captured_before_revision
        );
        replacement_registry
            .replace_registry(&captured_before_revision, replacement_source.clone())
            .expect("valid replacement publishes");
        let current_revision = replacement_registry.capture().revision().to_owned();
        assert_ne!(current_revision, captured_before_revision);
        let reuse = replacement_registry
            .replace_registry(&current_revision, replacement_source)
            .expect_err("replacement revision reuse must fail before mutation");
        assert_eq!(reuse.reason(), "snapshot_revision_reuse");
        assert_eq!(replacement_registry.capture().revision(), current_revision);
        assert!(
            captured_before
                .match_tool(&correct_key, &pin, &fixture.tool_key)
                .is_ok(),
            "captured pre-replacement revision must remain immutable and usable"
        );
        let current_failure = replacement_registry
            .capture()
            .match_tool(&correct_key, &pin, &fixture.tool_key)
            .err()
            .expect("current replacement must reject the stale original pin descriptor");
        assert_eq!(current_failure.reason(), "descriptor_mismatch");

        let (valid_pin, valid_install) = valid_fixture(&fixture);
        let replacement_effect = format!(
            "00000000-0000-0000-0000-00000000{:04x}",
            rows.len() + 0x3300
        );
        let replacement_script = tool_script(
            &fixture,
            &replacement_effect,
            fixture.tool_request(),
            valid_pin,
            valid_install,
            Some(&fixture.pin_id),
            "failed",
        );
        let replacement_capture = run_tool_flow_with_script_and_registry(
            &fixture,
            &replacement_effect,
            replacement_script,
            replacement_registry,
        );
        assert_noio_tool(
            &replacement_capture,
            &replacement_effect,
            "tool_not_approved",
        );
        assert!(
            !fixture.artifacts.marker.exists(),
            "replacement admission failure must not spawn"
        );

        rows.push(json!({
            "selection":selection,
            "five_field_mismatch":field_results,
            "descriptor_mismatch":"descriptor_mismatch",
            "digest_mismatch":"descriptor_digest_mismatch",
            "key_mismatch":"pin_key_mismatch",
            "v1_owner_key_mismatch":"tool_not_approved",
            "artifact_mutation":"artifact_digest_mismatch",
            "runtime_mutation":"runtime_digest_mismatch",
            "resource_failure_blocks":"artifact_missing_zero_spawn",
            "approval_revision_replacement":{
                "wrong_expected_revision":"snapshot_expected_revision",
                "captured_revision_behavior":"original_pin_match_after_replacement",
                "current_revision_behavior":"descriptor_mismatch",
                "revision_reuse":"snapshot_revision_reuse",
                "owner_stale_pin_code":"tool_not_approved",
                "owner_spawn_marker":false,
                "inflight_mutation_access":"not_available_after_registry_moves_into_pump"
            }
        }));
    }
    assert_eq!(rows.len(), 2);
    emit_evidence(
        TEST_REGISTRY_MUTATION,
        json!({"approval_registry_mutation":{"status":"executed","rows":rows}}),
    );
}

fn text_value(text: &str) -> SchemaValue {
    SchemaValue::text(schema::cps(text)).expect("schema text")
}

fn object_value(entries: Vec<(&str, SchemaValue)>) -> SchemaValue {
    SchemaValue::object(entries).expect("schema object")
}

fn instance_failure_message(path: &[u32], rule: &str) -> String {
    let path = schema::utf8(path).expect("instance path utf8");
    if path.len() > 256 || path.contains('/') || path.contains('\\') || path.contains('\0') {
        format!("$: {rule}")
    } else {
        format!("{path}: {rule}")
    }
}

fn assert_failure_envelope(code: &str, message: &str) -> SchemaValue {
    let content =
        schema_value(&json!([{"type":"text","text":format!("Error [{code}]: {message}")}]));
    let output = tool_results::failure_output(
        text_value(code).view(),
        text_value(message).view(),
        content.view(),
        None,
    )
    .expect("failure envelope");
    output
}

fn c2_w1_plugin_v2_result_validator_table() {
    let selections = ["single_entry_shared_spine", "fair_entry_shared_spine"];
    let mut rows = Vec::new();
    for selection in selections {
        let fixture = capture_fixture(
            &format!("w1-validator-{selection}"),
            "python",
            EntryProtocol::V2Plugin,
        );
        let (validated, parameters, output_schema) = descriptor_parts(&fixture);
        let limits = validated.limits().clone();
        let empty_args = schema_value(&json!({}));

        let opaque_args = opaque_value();
        assert!(opaque_args.view().j_bytes().is_err());
        let large = "x".repeat(20_000);
        let large_args = schema_value(&json!({"padding":large}));
        let large_measures = tool_results::measure(
            large_args.view(),
            empty_args.view(),
            schema_value(&json!([{"type":"text","text":"ok"}])).view(),
            None,
        )
        .expect("large args measure");
        assert!(large_measures.args > limits.max_args_bytes as usize);

        let bad_args = schema_value(&json!({"unexpected":1}));
        let failure = parameters
            .validate(bad_args.view())
            .expect_err("additional argument must fail parameter schema");
        assert_eq!(failure.class, "InstanceError");
        assert_eq!(failure.rule, Some("additional"));

        let opaque_output = opaque_value();
        assert!(opaque_output.view().j_bytes().is_err());
        let huge_value = schema_value(&json!({"padding":"v".repeat(42_000)}));
        let measured_value = tool_results::measure(
            empty_args.view(),
            huge_value.view(),
            schema_value(&json!([{"type":"text","text":"ok"}])).view(),
            None,
        )
        .expect("large value measure");
        assert!(measured_value.value > limits.max_value_bytes as usize);

        let bad_output = schema_value(&json!([]));
        let failure = output_schema
            .validate(bad_output.view())
            .expect_err("array output must fail object output schema");
        assert_eq!(failure.class, "InstanceError");
        assert_eq!(failure.rule, Some("type"));

        let bad_content = schema_value(&json!([]));
        let failure =
            tool_results::assert_content(bad_content.view()).expect_err("empty content is invalid");
        assert_eq!(failure.reason, Some("invalid_tool_output"));

        let measure_error = tool_results::measure(
            opaque_args.view(),
            empty_args.view(),
            schema_value(&json!([{"type":"text","text":"ok"}])).view(),
            None,
        )
        .expect_err("opaque args must make measurement fail");
        assert_eq!(measure_error.reason, Some("invalid_tool_output"));

        let big_content = schema_value(&json!([{"type":"text","text":"c".repeat(43_000)}]));
        let content_measure = tool_results::measure(
            empty_args.view(),
            empty_args.view(),
            big_content.view(),
            None,
        )
        .expect("content measure");
        assert!(content_measure.content > limits.max_content_bytes as usize);

        let big_meta = schema_value(&json!({"padding":"m".repeat(5_000)}));
        let meta_measure = tool_results::measure(
            empty_args.view(),
            empty_args.view(),
            schema_value(&json!([{"type":"text","text":"ok"}])).view(),
            Some(big_meta.view()),
        )
        .expect("meta measure");
        assert!(meta_measure.meta > limits.max_meta_bytes as usize);

        let empty_meta = schema_value(&json!({}));
        assert!(tool_results::assert_builtin_meta(empty_meta.view()).is_ok());
        let nonempty_meta = schema_value(&json!({"unexpected":true}));
        let failure = tool_results::assert_builtin_meta(nonempty_meta.view())
            .expect_err("nonempty builtin meta must be invalid");
        assert_eq!(failure.reason, Some("invalid_tool_output"));

        let plain_ref = RendererRegistry::builtins()
            .by_id("v24.text.plain", 1)
            .expect("plain renderer")
            .reference()
            .clone();
        let bad_page = schema_value(&json!({"text":null,"truncated":false,"spill_path":""}));
        let failure = tool_pages::validate_page(&plain_ref, empty_args.view(), bad_page.view())
            .expect_err("bad plain page must fail");
        assert_eq!(failure.reason, Some("invalid_tool_output"));

        let mut unapproved = plain_ref.clone();
        unapproved.digest = sha256_hex(b"unapproved renderer");
        let failure = RendererRegistry::builtins()
            .lookup(&unapproved)
            .err()
            .expect("unapproved renderer digest must not lookup");
        assert_eq!(failure.reason, Some("renderer_not_approved"));

        let invalid_render_value =
            schema_value(&json!({"text":"ok","truncated":false,"spill_path":"missing"}));
        let failure = RendererRegistry::builtins()
            .render(&plain_ref, empty_args.view(), invalid_render_value.view())
            .expect_err("inconsistent plain value must fail render");
        assert_eq!(failure.reason, Some("render_failed"));

        let slash_schema = schema_value(&json!({
            "type":"object",
            "additionalProperties":false,
            "properties":{}
        }));
        let compiled = CompiledSchema::compile(slash_schema.view(), SchemaKind::Parameters)
            .expect("slash schema compile");
        let slash_instance = schema_value(&json!({"a/b":1}));
        let failure = compiled
            .validate(slash_instance.view())
            .expect_err("slash key must fail additionalProperties");
        let path = failure.path.clone().expect("instance failure path");
        let rule = failure.rule.expect("instance failure rule");
        let raw_path = schema::utf8(&path).expect("slash path utf8");
        assert!(raw_path.contains('/'));
        let fallback_message = instance_failure_message(&path, rule);
        assert_eq!(fallback_message, format!("$: {rule}"));
        let fallback = assert_failure_envelope("invalid_tool_output", &fallback_message);
        assert!(tool_results::assert_failure_output(fallback.view()).is_ok());

        let leak_schema = schema_value(&json!({
            "type":"object",
            "additionalProperties":false,
            "properties":{}
        }));
        let leak_compiled = CompiledSchema::compile(leak_schema.view(), SchemaKind::Parameters)
            .expect("leak-path schema compile");
        let leak_instance = schema_value(&json!({"Traceback (":1}));
        let leak_failure = leak_compiled
            .validate(leak_instance.view())
            .expect_err("leak-marker key must fail additionalProperties");
        let leak_path = leak_failure.path.clone().expect("leak instance path");
        let leak_rule = leak_failure.rule.expect("leak instance rule");
        assert_eq!(leak_rule, "additional");
        let raw_leak_path = schema::utf8(&leak_path).expect("leak path utf8");
        assert!(raw_leak_path.contains("Traceback ("));
        assert!(!raw_leak_path.contains('/'));
        let rejected_message = instance_failure_message(&leak_path, leak_rule);
        assert_eq!(rejected_message, format!("{raw_leak_path}: {leak_rule}"));
        let rejected_content = schema_value(
            &json!([{"type":"text","text":format!("Error [invalid_tool_output]: {rejected_message}")}]),
        );
        let first_error = tool_results::failure_output(
            text_value("invalid_tool_output").view(),
            text_value(&rejected_message).view(),
            rejected_content.view(),
            None,
        )
        .err()
        .expect("leak-marker instance message must be rejected by the failure envelope");
        assert_eq!(first_error.reason, Some("invalid_tool_output"));
        let control_instance = schema_value(&json!({"abc (":1}));
        let control_failure = leak_compiled
            .validate(control_instance.view())
            .expect_err("control punctuation key must fail additionalProperties");
        let control_path = control_failure.path.expect("control instance path");
        let control_rule = control_failure.rule.expect("control instance rule");
        let control_message = instance_failure_message(&control_path, control_rule);
        let control_content = schema_value(
            &json!([{"type":"text","text":format!("Error [invalid_tool_output]: {control_message}")}]),
        );
        assert!(
            tool_results::failure_output(
                text_value("invalid_tool_output").view(),
                text_value(&control_message).view(),
                control_content.view(),
                None,
            )
            .is_ok(),
            "ordinary punctuation must not trigger the traceback-fragment control"
        );
        let nested_fallback_message = format!("$: {leak_rule}");
        let nested_fallback =
            assert_failure_envelope("invalid_tool_output", &nested_fallback_message);
        assert!(tool_results::assert_failure_output(nested_fallback.view()).is_ok());
        let nested_message = nested_fallback
            .view()
            .member("error")
            .and_then(|error| error.member("message"))
            .and_then(|message| message.text())
            .expect("nested fallback error message");
        assert_eq!(
            schema::utf8(nested_message).expect("nested fallback utf8"),
            nested_fallback_message
        );

        let value = schema_value(&json!({"text":"ok","truncated":false,"spill_path":""}));
        let content = schema_value(&json!([{"type":"text","text":"ok"}]));
        let meta = schema_value(&json!({}));
        let success_output =
            tool_results::success_output(value.view(), content.view(), Some(meta.view()))
                .expect("success output");
        let success_result = object_value(vec![
            ("status", text_value("ok")),
            ("output", success_output),
            (
                "usage",
                object_value(vec![("wall_ms", SchemaValue::integer(0))]),
            ),
        ]);
        let model_text = text_value("ok");
        let dispatch = tool_results::ToolDispatchResult::validate(
            text_value("success").view(),
            success_result.view(),
            model_text.view(),
        )
        .expect("success dispatch shape");
        assert_eq!(dispatch.class(), "success");

        let failure_output = assert_failure_envelope("tool_denied", "denied");
        let failure_result = object_value(vec![
            ("status", text_value("error")),
            ("output", failure_output),
            (
                "usage",
                object_value(vec![("wall_ms", SchemaValue::integer(0))]),
            ),
        ]);
        let dispatch = tool_results::ToolDispatchResult::validate(
            text_value("failure").view(),
            failure_result.view(),
            text_value("Error [tool_denied]: denied").view(),
        )
        .expect("failure dispatch shape");
        assert_eq!(dispatch.class(), "failure");

        let unknown_output = tool_results::unknown_output(
            text_value("timeout").view(),
            text_value("tool process exceeded its deadline").view(),
        )
        .expect("unknown output");
        let unknown_result = object_value(vec![
            ("status", text_value("error")),
            ("output", unknown_output),
            (
                "usage",
                object_value(vec![("wall_ms", SchemaValue::integer(0))]),
            ),
        ]);
        let dispatch = tool_results::ToolDispatchResult::validate(
            text_value("unknown").view(),
            unknown_result.view(),
            text_value("").view(),
        )
        .expect("unknown dispatch shape");
        assert_eq!(dispatch.class(), "unknown");

        rows.push(json!({
            "selection":selection,
            "args_codec_error":"opaque_j_bytes_error",
            "args_budget_over":large_measures.args,
            "argument_schema":failure.rule,
            "value_codec_error":"opaque_j_bytes_error",
            "value_over":measured_value.value,
            "output_schema":"type",
            "invalid_content":"invalid_tool_output",
            "measure_error":"invalid_tool_output",
            "content_over":content_measure.content,
            "meta_over":meta_measure.meta,
            "builtin_meta":"invalid_tool_output",
            "page_error":"invalid_tool_output",
            "renderer_unapproved":"renderer_not_approved",
            "render_failed":"render_failed",
            "path_invalid":raw_path,
            "fallback_message":fallback_message,
            "nested_fallback_trigger":raw_leak_path,
            "nested_fallback_first_error":"invalid_tool_output",
            "nested_fallback_message":nested_fallback_message,
            "result_shapes":["success","failure","unknown"]
        }));
    }
    assert_eq!(rows.len(), 2);
    emit_evidence(
        TEST_VALIDATOR,
        json!({"plugin_v2_result_validators":{"status":"executed","rows":rows}}),
    );
}

fn artifact_script(marker: &Path, protocol: EntryProtocol, behavior: &str) -> String {
    let marker_literal = serde_json::to_string(&marker.to_string_lossy()).expect("marker json");
    match (protocol, behavior) {
        (EntryProtocol::V2Plugin, "failure") => format!(
            r#"import sys
raw = sys.stdin.read()
with open({marker_literal}, "w", encoding="utf-8") as marker:
    marker.write("spawned\n" + raw)
sys.stdout.write('{{"ok":false,"v":2,"error":{{"code":"tool_denied","message":"denied"}}}}\n')
sys.exit(3)
"#
        ),
        (EntryProtocol::V2Plugin, "unknown") => format!(
            r#"import sys
raw = sys.stdin.read()
with open({marker_literal}, "w", encoding="utf-8") as marker:
    marker.write("spawned\n" + raw)
sys.stdout.write('{{bad json}}\n')
"#
        ),
        (EntryProtocol::V1Adapter, "failure") => format!(
            r#"import sys
raw = sys.stdin.read()
with open({marker_literal}, "w", encoding="utf-8") as marker:
    marker.write("spawned\n" + raw)
sys.stdout.write('{{"ok":false,"error":"echo_tool_error","message":"requested known tool error"}}\n')
sys.exit(3)
"#
        ),
        (EntryProtocol::V1Adapter, "unknown") => format!(
            r#"import sys
raw = sys.stdin.read()
with open({marker_literal}, "w", encoding="utf-8") as marker:
    marker.write("spawned\n" + raw)
sys.stdout.write('{{bad json}}\n')
"#
        ),
        other => panic!("unsupported artifact behavior {other:?}"),
    }
}

fn wire_script_fixture(label: &str, protocol: EntryProtocol, behavior: &str) -> ApprovedFixture {
    let fixture = capture_fixture(label, "python", protocol);
    let script = artifact_script(&fixture.artifacts.marker, protocol, behavior);
    rewrite_artifact_fixture(fixture, &script)
}

fn assert_wire_tool(
    capture: &FlowCapture,
    fixture: &ApprovedFixture,
    effect: &str,
    class: &str,
    code: &str,
) {
    assert!(!capture.no_io, "wire execution must dispatch");
    assert!(
        fixture.artifacts.marker.exists(),
        "wire execution must spawn once"
    );
    let finished = payload_for(&capture.rows, effect, "dispatch_finished");
    assert_eq!(
        finished.pointer("/outcome/class").and_then(Value::as_str),
        Some(class)
    );
    if class == "success" {
        assert_eq!(
            finished
                .pointer("/outcome/body/result/value/status")
                .and_then(Value::as_str),
            Some("ok")
        );
    } else {
        assert_eq!(
            finished
                .pointer("/outcome/body/result/output/code")
                .and_then(Value::as_str),
            Some(code)
        );
    }
    assert_eq!(capture.stats.executed.decimal(), "1");
    assert_eq!(capture.stats.settled.decimal(), "1");
}

fn c2_w1_plugin_v2_wire_execution_table() {
    let selections = ["single_entry_shared_spine", "fair_entry_shared_spine"];
    let mut rows = Vec::new();
    let mut serial = 0usize;
    for selection in selections {
        for behavior in ["success", "failure", "unknown"] {
            serial += 1;
            let fixture = if behavior == "success" {
                capture_fixture(
                    &format!("w1-wire-{selection}-{behavior}"),
                    "python",
                    EntryProtocol::V2Plugin,
                )
            } else {
                wire_script_fixture(
                    &format!("w1-wire-{selection}-{behavior}"),
                    EntryProtocol::V2Plugin,
                    behavior,
                )
            };
            let (pin_response, install_response) = valid_fixture(&fixture);
            let effect = format!("00000000-0000-0000-0000-00000000{:04x}", 0x4000 + serial);
            let settle = match behavior {
                "success" => "succeeded",
                "failure" => "failed",
                _ => "unknown",
            };
            let capture = run_tool_case(
                &fixture,
                &effect,
                fixture.tool_request(),
                pin_response,
                install_response,
                Some(&fixture.pin_id),
                settle,
            );
            let expected_code = if behavior == "failure" {
                "tool_denied"
            } else {
                "bad_frame"
            };
            assert_wire_tool(&capture, &fixture, &effect, behavior, expected_code);
            rows.push(json!({"selection":selection,"variant":format!("wire_{behavior}"),"class":behavior,"code":expected_code}));
        }

        for (variant, expected) in [
            ("workspace_invalid", "cwd_missing"),
            ("preflight_rejected", "artifact_missing"),
        ] {
            serial += 1;
            let fixture = capture_fixture(
                &format!("w1-wire-{selection}-{variant}"),
                "python",
                EntryProtocol::V2Plugin,
            );
            let fixture = if variant == "workspace_invalid" {
                workspace_invalid_fixture(fixture)
            } else {
                fs::remove_file(&fixture.artifacts.artifact).expect("remove private artifact");
                fixture
            };
            let (pin_response, install_response) = valid_fixture(&fixture);
            let effect = format!("00000000-0000-0000-0000-00000000{:04x}", 0x4000 + serial);
            let capture = run_tool_case(
                &fixture,
                &effect,
                fixture.tool_request(),
                pin_response,
                install_response,
                Some(&fixture.pin_id),
                "failed",
            );
            assert_preflight_noio(&fixture, &capture, &effect, expected);
            rows.push(json!({"selection":selection,"variant":variant,"class":"failure","code":expected,"zero_spawn":true}));
        }
    }

    for behavior in ["failure", "unknown"] {
        serial += 1;
        let fixture = wire_script_fixture(
            &format!("w1-v1-wire-{behavior}"),
            EntryProtocol::V1Adapter,
            behavior,
        );
        let (pin_response, install_response) = valid_fixture(&fixture);
        let effect = format!("00000000-0000-0000-0000-00000000{:04x}", 0x4000 + serial);
        let settle = if behavior == "failure" {
            "failed"
        } else {
            "unknown"
        };
        let capture = run_tool_case(
            &fixture,
            &effect,
            fixture.tool_request(),
            pin_response,
            install_response,
            Some(&fixture.pin_id),
            settle,
        );
        let expected_code = if behavior == "failure" {
            "echo_tool_error"
        } else {
            "bad_frame"
        };
        assert_wire_tool(&capture, &fixture, &effect, behavior, expected_code);
        rows.push(json!({"selection":"branch_control_v1","variant":format!("v1_wire_{behavior}"),"class":behavior,"code":expected_code}));
    }

    emit_evidence(
        TEST_WIRE,
        json!({"plugin_v2_wire_execution":{"status":"executed","rows":rows}}),
    );
}

fn assert_resource_wire(capture: &FlowCapture, effect: &str, class: &str, key: &str) {
    assert!(!capture.no_io);
    let finished = payload_for(&capture.rows, effect, "dispatch_finished");
    assert_eq!(
        finished.pointer("/outcome/class").and_then(Value::as_str),
        Some(class)
    );
    assert!(
        finished
            .pointer(&format!("/outcome/body/result/{key}"))
            .is_some(),
        "resource result key {key} missing"
    );
}

fn c2_w1_resource_handler_shape_table() {
    let mut rows = Vec::new();
    for (kind, target, settle, key) in [
        (ResourceKind::HostPrepare, None, "succeeded", "prepared"),
        (ResourceKind::HostRelease, None, "succeeded", "released"),
        (
            ResourceKind::InspectResource,
            Some("known"),
            "succeeded",
            "observed",
        ),
    ] {
        let fixture = capture_fixture(
            &format!("w1-resource-shape-{key}"),
            "python",
            EntryProtocol::V2Plugin,
        );
        let effect = format!(
            "00000000-0000-0000-0000-00000000{:04x}",
            rows.len() + 0x5000
        );
        let capture = run_resource_case(
            Some(&fixture),
            &effect,
            kind,
            resource_request(&fixture, kind, target),
            settle,
        );
        assert_resource_wire(&capture, &effect, "success", key);
        rows.push(json!({"kind":kind.as_str(),"class":"success","result_key":key}));
    }

    emit_evidence(
        TEST_RESOURCE,
        json!({"resource_handler_shapes":{"status":"executed","rows":rows}}),
    );
}

pub const CASES: &[crate::evidence::Case] = &[
    crate::evidence::Case::new(
        "w1",
        TEST_REQUEST_READ,
        "c2_spine::cases_w1::c2_w1_plugin_approval_request_read_table",
        c2_w1_plugin_approval_request_read_table,
    ),
    crate::evidence::Case::new(
        "w1",
        TEST_REGISTRY_MUTATION,
        "c2_spine::cases_w1::c2_w1_plugin_approval_registry_and_mutation_table",
        c2_w1_plugin_approval_registry_and_mutation_table,
    ),
    crate::evidence::Case::new(
        "w1",
        TEST_VALIDATOR,
        "c2_spine::cases_w1::c2_w1_plugin_v2_result_validator_table",
        c2_w1_plugin_v2_result_validator_table,
    ),
    crate::evidence::Case::new(
        "w1",
        TEST_WIRE,
        "c2_spine::cases_w1::c2_w1_plugin_v2_wire_execution_table",
        c2_w1_plugin_v2_wire_execution_table,
    ),
    crate::evidence::Case::new(
        "w1",
        TEST_RESOURCE,
        "c2_spine::cases_w1::c2_w1_resource_handler_shape_table",
        c2_w1_resource_handler_shape_table,
    ),
];
