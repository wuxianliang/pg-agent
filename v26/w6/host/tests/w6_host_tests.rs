use serde_json::json;
use std::fs;
use std::path::PathBuf;
use std::sync::OnceLock;
use w6_host::abi::ExpectedAbi;
use w6_host::byte_inspect::{
    inspect_target_core_abi, parse_component_bytes, ByteInspection, CoreExport, CoreFuncSig,
    CoreModuleInfo, StepLift,
};
use w6_host::identity::{derive_artifact_digest, IdentityRecord};
use w6_host::manifest::runtime_coordinates;
use w6_host::runtime::{
    invoke_prepared, preflight_component, DecodeMode, HostRuntime, PreflightInput, PreparedLoad,
};
use w6_host::util::{canonical_sha256, sha256_hex};
use wasmtime::component::Component;

fn repo_path(rel: impl AsRef<std::path::Path>) -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join(rel)
}

fn runtime() -> &'static HostRuntime {
    static RT: OnceLock<HostRuntime> = OnceLock::new();
    RT.get_or_init(|| HostRuntime::new().expect("runtime manifest/engine must self-verify"))
}

fn positive_component() -> Vec<u8> {
    fs::read(repo_path("../artifacts/positive/c17/c17.component.wasm"))
        .expect("Lane A C17 component must be readable")
}

fn positive_component_cpp() -> Vec<u8> {
    fs::read(repo_path(
        "../artifacts/positive/cpp20/cpp20.component.wasm",
    ))
    .expect("Lane A C++20 component must be readable")
}

fn expected_value() -> serde_json::Value {
    serde_json::from_str(&fs::read_to_string(repo_path("../abi/expected_abi.json")).unwrap())
        .unwrap()
}

fn expected_abi() -> ExpectedAbi {
    ExpectedAbi::parse(&expected_value()).unwrap()
}

fn synthetic_identity_for(
    fixture_id: &str,
    lang: &str,
    driver: &str,
    source_label: &[u8],
    component: &[u8],
    cwasm: &[u8],
    descriptor: &serde_json::Value,
) -> IdentityRecord {
    let source_digest = sha256_hex(source_label);
    let descriptor_digest = canonical_sha256(descriptor);
    let artifact_digest =
        derive_artifact_digest(&source_digest, &descriptor_digest, "positive").unwrap();
    serde_json::from_value(json!({
        "fixture_id":fixture_id,
        "artifact_role":"positive",
        "frontend":{"lang":lang,"driver":driver,"driver_version":"host-synthetic","flags_sha256":sha256_hex(b"flags")},
        "source_digest":source_digest,
        "descriptor_digest":descriptor_digest,
        "artifact_digest":artifact_digest,
        "component_sha256":sha256_hex(component),
        "cwasm_digest":sha256_hex(cwasm),
        "abi_version":"w6-pgagent-fiber-step-result-v1",
        "profile":"standard32/cm32p2",
        "presentation_lane":lang,
        "source_lane":lang,
        "approval_id":"00000000-0000-5000-8000-000000000001",
        "attestation_id":"00000000-0000-5000-8000-000000000002",
        "expected_runtime_result":"accept"
    })).unwrap()
}

fn synthetic_identity(
    component: &[u8],
    cwasm: &[u8],
    descriptor: &serde_json::Value,
) -> IdentityRecord {
    synthetic_identity_for(
        "host-synthetic-c17-positive",
        "c17",
        "clang",
        b"host-local synthetic positive source",
        component,
        cwasm,
        descriptor,
    )
}

fn prepare_positive(input: &[u8]) -> (serde_json::Value, String) {
    let component = positive_component();
    let rt = runtime();
    let cwasm = rt
        .engine
        .precompile_component(&component)
        .expect("positive component precompiles");
    let descriptor = expected_value();
    let identity = synthetic_identity(&component, &cwasm, &descriptor);
    let outcome = preflight_component(
        rt,
        PreflightInput {
            case_id: "test-positive".into(),
            fixture_id: identity.fixture_id.clone(),
            identity,
            descriptor,
            expected_abi: expected_abi(),
            component_bytes: &component,
            cwasm_bytes: Some(&cwasm),
            decode_mode: DecodeMode::CwasmBound,
        },
    );
    assert!(
        outcome.failure.is_none(),
        "positive preflight unexpectedly rejected: {:?}",
        outcome.failure
    );
    let prepared = outcome.prepared.expect("positive preflight accepted");
    let report = invoke_prepared(rt, &prepared, input);
    let hex = report["call"]["output_hex"]
        .as_str()
        .unwrap_or("")
        .to_string();
    (report, hex)
}

fn decode_hex(text: &str) -> Vec<u8> {
    (0..text.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&text[i..i + 2], 16).unwrap())
        .collect()
}

#[test]
fn runtime_manifest_self_verifies() {
    let coordinates = runtime_coordinates().expect("embedded manifest self-verify");
    assert_eq!(coordinates.production_status, "missing");
    assert_eq!(coordinates.config_source_sha256.len(), 64);
}

#[test]
fn positive_lift_graph_uses_full_type_index_and_two_module_topology() {
    let bytes = positive_component();
    let inspection = parse_component_bytes(&bytes, false).expect("positive graph parses");
    let step = inspection.step_lift.expect("positive has step lift");
    assert_eq!(inspection.modules.len(), 2);
    assert_eq!(step.module_index, 0);
    assert_eq!(step.instance_index, 0);
    assert_eq!(step.type_index, 2);
    assert_eq!(step.step_name, "cm32p2||step");
    assert_eq!(step.memory_name, "cm32p2_memory");
    assert_eq!(step.realloc_name, "cm32p2_realloc");
    assert_eq!(step.post_return_name, "cm32p2||step_post");
    assert!(!step.actual_async);
    assert!(step.canonical_options.iter().any(|o| o == "memory"));
    assert!(step.canonical_options.iter().any(|o| o == "realloc"));
    assert!(step.canonical_options.iter().any(|o| o == "post_return"));
}

#[test]
fn core_wasm_header_is_not_a_component() {
    let err = parse_component_bytes(b"\0asm\x01\0\0\0", false).unwrap_err();
    assert_eq!(err.class, "not_a_component");
}

#[test]
fn positive_component_surface_validates_before_typed_binding() {
    let bytes = positive_component();
    let component = Component::new(&runtime().engine, &bytes).expect("positive component decodes");
    let exports =
        w6_host::abi::validate_component_surface(&component, &runtime().engine, &expected_abi())
            .expect("surface validates");
    assert_eq!(exports, vec!["step".to_string()]);
}

#[test]
fn positive_sanity_vector_returns_exact_body_encoding() {
    let input = b"hello\nworld wide\nx";
    let (report, hex) = prepare_positive(input);
    assert_eq!(report["call"]["kind"], "ok");
    let output = decode_hex(&hex);
    assert_eq!(&output[..4], b"C17\0");
    assert_eq!(output.len(), 16 + input.len());
    let lines = u32::from_le_bytes(output[4..8].try_into().unwrap());
    let total = u32::from_le_bytes(output[8..12].try_into().unwrap());
    let max = u32::from_le_bytes(output[12..16].try_into().unwrap());
    // W6 total counts payload bytes excluding newline separators; output storage still has 16 + input.len() bytes.
    assert_eq!(total, 16);
    assert_eq!(lines, 3);
    assert_eq!(max, 10);
    let transformed: Vec<u8> = input.iter().map(|b| b.wrapping_add(1)).collect();
    assert_eq!(&output[16..], transformed.as_slice());
    assert_eq!(report["call"]["output_sha256"], sha256_hex(&output));
}

#[test]
fn empty_input_is_guest_error_not_trap() {
    let (report, _) = prepare_positive(b"");
    assert_eq!(report["call"]["kind"], "guest_err");
    assert_eq!(report["call"]["error_sha256"], sha256_hex(b"empty input"));
    assert_eq!(report["call"]["trap_variant"], serde_json::Value::Null);
}

#[test]
fn mutated_expected_async_rejects_predecode_as_step_async() {
    let bytes = positive_component();
    let err = parse_component_bytes(&bytes, true).unwrap_err();
    assert_eq!(err.class, "step_async");
}

#[test]
fn cwasm_binding_mismatch_is_structured_before_deserialize() {
    let component = positive_component();
    let rt = runtime();
    let descriptor = expected_value();
    let foreign_cwasm = b"host-local foreign cwasm bytes".to_vec();
    let identity = synthetic_identity(&component, &foreign_cwasm, &descriptor);
    let outcome = preflight_component(
        rt,
        PreflightInput {
            case_id: "test-cwasm-mismatch".into(),
            fixture_id: identity.fixture_id.clone(),
            identity,
            descriptor,
            expected_abi: expected_abi(),
            component_bytes: &component,
            cwasm_bytes: Some(&foreign_cwasm),
            decode_mode: DecodeMode::CwasmBound,
        },
    );
    let failure = outcome.failure.expect("binding mismatch must fail");
    assert_eq!(failure.stage, "component_decode_or_deserialize");
    assert_eq!(failure.class, "cwasm_component_binding_mismatch");
}

fn synthetic_component_with_options(options: Vec<wasm_encoder::CanonicalOption>) -> Vec<u8> {
    synthetic_component_custom(
        options,
        [
            "cm32p2||step",
            "cm32p2_memory",
            "cm32p2_realloc",
            "cm32p2||step_post",
        ],
        false,
        0,
        false,
    )
}

fn synthetic_component_custom(
    options: Vec<wasm_encoder::CanonicalOption>,
    alias_names: [&str; 4],
    import_module_prefix: bool,
    instantiate_module_index: u32,
    duplicate_memory_export: bool,
) -> Vec<u8> {
    use wasm_encoder::*;
    let mut core_types = TypeSection::new();
    core_types
        .ty()
        .function(vec![ValType::I32, ValType::I32], vec![ValType::I32]);
    core_types.ty().function(
        vec![ValType::I32, ValType::I32, ValType::I32, ValType::I32],
        vec![ValType::I32],
    );
    core_types.ty().function(vec![ValType::I32], vec![]);
    core_types.ty().function(vec![], vec![]);
    let mut funcs = FunctionSection::new();
    for index in 0..4 {
        funcs.function(index);
    }
    let mut memories = MemorySection::new();
    memories.memory(MemoryType {
        minimum: 1,
        maximum: None,
        memory64: false,
        shared: false,
        page_size_log2: None,
    });
    let mut core_exports = ExportSection::new();
    core_exports.export("cm32p2_memory", ExportKind::Memory, 0);
    core_exports.export("cm32p2||step", ExportKind::Func, 0);
    core_exports.export("cm32p2_realloc", ExportKind::Func, 1);
    core_exports.export("cm32p2||step_post", ExportKind::Func, 2);
    core_exports.export("cm32p2_initialize", ExportKind::Func, 3);
    if duplicate_memory_export {
        core_exports.export("cm32p2_memory", ExportKind::Memory, 0);
    }
    let mut code = CodeSection::new();
    for type_index in 0..4 {
        let mut body = Function::new(std::iter::empty::<(u32, ValType)>());
        if type_index < 2 {
            body.instructions().i32_const(0);
        }
        code.function(&body);
    }
    let mut module = Module::new();
    module
        .section(&core_types)
        .section(&funcs)
        .section(&memories)
        .section(&core_exports)
        .section(&code);

    let mut component = Component::new();
    if import_module_prefix {
        let mut imports = ComponentImportSection::new();
        imports.import("imported-module", ComponentTypeRef::Module(0));
        component.section(&imports);
    }
    component.section(&RawSection {
        id: ComponentSectionId::CoreModule.into(),
        data: &module.finish(),
    });
    let mut instances = InstanceSection::new();
    instances.instantiate(
        instantiate_module_index,
        std::iter::empty::<(&str, ModuleArg)>(),
    );
    component.section(&instances);
    let mut types = ComponentTypeSection::new();
    types.defined_type().list(PrimitiveValType::U8);
    types.defined_type().result(
        Some(ComponentValType::Type(0)),
        Some(PrimitiveValType::String.into()),
    );
    types
        .function()
        .params([("input", ComponentValType::Type(0))])
        .result(Some(ComponentValType::Type(1)));
    component.section(&types);
    let mut aliases = ComponentAliasSection::new();
    aliases.alias(Alias::CoreInstanceExport {
        instance: 0,
        kind: ExportKind::Func,
        name: alias_names[0],
    });
    aliases.alias(Alias::CoreInstanceExport {
        instance: 0,
        kind: ExportKind::Memory,
        name: alias_names[1],
    });
    aliases.alias(Alias::CoreInstanceExport {
        instance: 0,
        kind: ExportKind::Func,
        name: alias_names[2],
    });
    aliases.alias(Alias::CoreInstanceExport {
        instance: 0,
        kind: ExportKind::Func,
        name: alias_names[3],
    });
    component.section(&aliases);
    let mut canonical = CanonicalFunctionSection::new();
    canonical.lift(0, 2, options);
    component.section(&canonical);
    let mut exports = ComponentExportSection::new();
    exports.export("step", ComponentExportKind::Func, 0, None);
    component.section(&exports);
    component.finish()
}

fn canonical_options() -> Vec<wasm_encoder::CanonicalOption> {
    vec![
        wasm_encoder::CanonicalOption::Memory(0),
        wasm_encoder::CanonicalOption::Realloc(1),
        wasm_encoder::CanonicalOption::PostReturn(2),
    ]
}

#[test]
fn implicit_utf8_is_accepted_and_explicit_required_options_are_enforced() {
    let implicit = synthetic_component_with_options(vec![
        wasm_encoder::CanonicalOption::Memory(0),
        wasm_encoder::CanonicalOption::Realloc(1),
        wasm_encoder::CanonicalOption::PostReturn(2),
    ]);
    let inspection = parse_component_bytes(&implicit, false).expect("implicit UTF-8 graph parses");
    assert_eq!(
        inspection.step_lift.unwrap().resolved_string_encoding,
        "utf8-implicit"
    );

    let utf16 = synthetic_component_with_options(vec![
        wasm_encoder::CanonicalOption::UTF16,
        wasm_encoder::CanonicalOption::Memory(0),
        wasm_encoder::CanonicalOption::Realloc(1),
        wasm_encoder::CanonicalOption::PostReturn(2),
    ]);
    assert_eq!(
        parse_component_bytes(&utf16, false).unwrap_err().class,
        "canonical_option_mismatch"
    );

    let duplicate_memory = synthetic_component_with_options(vec![
        wasm_encoder::CanonicalOption::Memory(0),
        wasm_encoder::CanonicalOption::Memory(0),
        wasm_encoder::CanonicalOption::Realloc(1),
        wasm_encoder::CanonicalOption::PostReturn(2),
    ]);
    assert_eq!(
        parse_component_bytes(&duplicate_memory, false)
            .unwrap_err()
            .class,
        "canonical_option_mismatch"
    );

    let missing_post = synthetic_component_with_options(vec![
        wasm_encoder::CanonicalOption::Memory(0),
        wasm_encoder::CanonicalOption::Realloc(1),
    ]);
    assert_eq!(
        parse_component_bytes(&missing_post, false)
            .unwrap_err()
            .class,
        "canonical_option_mismatch"
    );
}

fn manual_inspection(module: CoreModuleInfo) -> ByteInspection {
    ByteInspection {
        component_sha256: "0".repeat(64),
        modules: vec![module],
        core_module_space: vec![],
        core_instances: vec![],
        core_func_space: vec![],
        core_memory_space: vec![],
        component_func_space: vec![],
        component_type_space: vec![],
        lifts: vec![],
        component_exports: vec![],
        component_imports: vec![],
        nested_component_count: 0,
        nested_module_sha256s: vec![],
        step_lift: Some(StepLift {
            component_func_index: 0,
            core_func_index: 0,
            type_index: 2,
            module_index: 0,
            instance_index: 0,
            target_inline_module: 0,
            actual_async: false,
            resolved_string_encoding: "utf8-explicit".into(),
            canonical_options: vec![
                "memory".into(),
                "realloc".into(),
                "utf8".into(),
                "post_return".into(),
            ],
            memory_name: "cm32p2_memory".into(),
            realloc_name: "cm32p2_realloc".into(),
            post_return_name: "cm32p2||step_post".into(),
            step_name: "cm32p2||step".into(),
        }),
        legacy_names_found: vec![],
        unknown_exports_found: vec![],
    }
}

fn conforming_module() -> CoreModuleInfo {
    let sigs = [
        (vec!["i32", "i32"], vec!["i32"]),
        (vec!["i32", "i32", "i32", "i32"], vec!["i32"]),
        (vec!["i32"], vec![]),
        (vec![], vec![]),
    ];
    CoreModuleInfo {
        inline_index: 0,
        sha256: "1".repeat(64),
        size_bytes: 0,
        types: sigs
            .iter()
            .map(|(p, r)| {
                Some(CoreFuncSig {
                    params: p.iter().map(|s| s.to_string()).collect(),
                    results: r.iter().map(|s| s.to_string()).collect(),
                })
            })
            .collect(),
        func_type_indices: vec![0, 1, 2, 3],
        memory_count: 1,
        memory_types: vec![],
        table_count: 0,
        table_types: vec![],
        global_count: 0,
        global_types: vec![],
        imports: vec![],
        instruction_evidence: Default::default(),
        exports: vec![
            CoreExport {
                name: "cm32p2_memory".into(),
                kind: "memory".into(),
                index: 0,
            },
            CoreExport {
                name: "cm32p2||step".into(),
                kind: "func".into(),
                index: 0,
            },
            CoreExport {
                name: "cm32p2_realloc".into(),
                kind: "func".into(),
                index: 1,
            },
            CoreExport {
                name: "cm32p2||step_post".into(),
                kind: "func".into(),
                index: 2,
            },
            CoreExport {
                name: "cm32p2_initialize".into(),
                kind: "func".into(),
                index: 3,
            },
        ],
    }
}

#[test]
fn core_abi_first_failure_classes_are_exact() {
    let expected = expected_abi();
    let mut missing = conforming_module();
    missing.exports.retain(|e| e.name != "cm32p2_realloc");
    let err = inspect_target_core_abi(&mut manual_inspection(missing), &expected).unwrap_err();
    assert_eq!(err.class, "missing_canonical_export");

    let mut legacy = conforming_module();
    legacy.exports.push(CoreExport {
        name: "memory".into(),
        kind: "memory".into(),
        index: 0,
    });
    let err = inspect_target_core_abi(&mut manual_inspection(legacy), &expected).unwrap_err();
    assert_eq!(err.class, "legacy_export");

    let mut unknown = conforming_module();
    unknown.exports.push(CoreExport {
        name: "extra".into(),
        kind: "func".into(),
        index: 0,
    });
    let err = inspect_target_core_abi(&mut manual_inspection(unknown), &expected).unwrap_err();
    assert_eq!(err.class, "unknown_export");

    let mut wrong_sig = conforming_module();
    wrong_sig.types[0] = Some(CoreFuncSig {
        params: vec!["i32".into()],
        results: vec!["i32".into()],
    });
    let err = inspect_target_core_abi(&mut manual_inspection(wrong_sig), &expected).unwrap_err();
    assert_eq!(err.class, "core_export_kind_or_type_mismatch");

    let mut imported = conforming_module();
    imported.imports.push("env.x:Func".into());
    let err = inspect_target_core_abi(&mut manual_inspection(imported), &expected).unwrap_err();
    assert_eq!(err.class, "core_import_present");
}

#[test]
fn real_xp_legacy_probe_is_legacy_export_not_missing_canonical() {
    let bytes = fs::read(repo_path(
        "../abi_negatives/.probe/xp_legacy.component.wasm",
    ))
    .expect("read-only XP legacy probe must be readable");
    let mut inspection =
        parse_component_bytes(&bytes, false).expect("XP legacy probe has a resolvable lift graph");
    let err = inspect_target_core_abi(&mut inspection, &expected_abi()).unwrap_err();
    assert_eq!(err.class, "legacy_export");
    assert!(inspection
        .legacy_names_found
        .iter()
        .any(|name| name == "memory"));
    assert!(inspection
        .legacy_names_found
        .iter()
        .any(|name| name == "cabi_realloc"));
    assert!(inspection
        .legacy_names_found
        .iter()
        .any(|name| name == "step"));
}

#[test]
fn real_xp_extra_probe_is_unknown_export() {
    let bytes = fs::read(repo_path("../abi_negatives/.probe/xp_extra.component.wasm"))
        .expect("read-only XP extra probe must be readable");
    let mut inspection =
        parse_component_bytes(&bytes, false).expect("XP extra probe has a resolvable lift graph");
    let err = inspect_target_core_abi(&mut inspection, &expected_abi()).unwrap_err();
    assert_eq!(err.class, "unknown_export");
    assert!(inspection
        .unknown_exports_found
        .iter()
        .any(|name| name == "w6_unexpected_extra_core"));
}

#[test]
fn canonical_reference_names_are_enforced_before_decode() {
    let wrong_step = synthetic_component_custom(
        canonical_options(),
        [
            "wrong_step",
            "cm32p2_memory",
            "cm32p2_realloc",
            "cm32p2||step_post",
        ],
        false,
        0,
        false,
    );
    assert_eq!(
        parse_component_bytes(&wrong_step, false).unwrap_err().class,
        "lift_graph_mismatch"
    );

    let wrong_memory = synthetic_component_custom(
        canonical_options(),
        [
            "cm32p2||step",
            "wrong_memory",
            "cm32p2_realloc",
            "cm32p2||step_post",
        ],
        false,
        0,
        false,
    );
    assert_eq!(
        parse_component_bytes(&wrong_memory, false)
            .unwrap_err()
            .class,
        "canonical_option_mismatch"
    );

    let wrong_realloc = synthetic_component_custom(
        canonical_options(),
        [
            "cm32p2||step",
            "cm32p2_memory",
            "wrong_realloc",
            "cm32p2||step_post",
        ],
        false,
        0,
        false,
    );
    assert_eq!(
        parse_component_bytes(&wrong_realloc, false)
            .unwrap_err()
            .class,
        "canonical_option_mismatch"
    );

    let wrong_post = synthetic_component_custom(
        canonical_options(),
        [
            "cm32p2||step",
            "cm32p2_memory",
            "cm32p2_realloc",
            "wrong_post",
        ],
        false,
        0,
        false,
    );
    assert_eq!(
        parse_component_bytes(&wrong_post, false).unwrap_err().class,
        "canonical_option_mismatch"
    );
}

#[test]
fn module_index_space_mapping_is_not_conflated_with_inline_index() {
    let prefixed = synthetic_component_custom(
        canonical_options(),
        [
            "cm32p2||step",
            "cm32p2_memory",
            "cm32p2_realloc",
            "cm32p2||step_post",
        ],
        true,
        1,
        false,
    );
    let inspection = parse_component_bytes(&prefixed, false)
        .expect("inline target after imported module prefix resolves through the full index space");
    let step = inspection.step_lift.expect("step lift resolved");
    assert_eq!(step.module_index, 1);
    assert_eq!(step.target_inline_module, 0);

    let imported_target = synthetic_component_custom(
        canonical_options(),
        [
            "cm32p2||step",
            "cm32p2_memory",
            "cm32p2_realloc",
            "cm32p2||step_post",
        ],
        true,
        0,
        false,
    );
    let err = parse_component_bytes(&imported_target, false).unwrap_err();
    assert_eq!(err.class, "unsupported_lift_graph");
}

#[test]
fn expected_abi_parse_is_fail_closed_for_schema_and_required_shape() {
    let mut wrong_schema = expected_value();
    wrong_schema["schema_version"] = json!("other");
    assert!(ExpectedAbi::parse(&wrong_schema)
        .unwrap_err()
        .contains("schema_version"));

    let mut missing_core = expected_value();
    missing_core.as_object_mut().unwrap().remove("core_exports");
    assert!(ExpectedAbi::parse(&missing_core).is_err());

    let mut missing_legacy = expected_value();
    missing_legacy["core_exports"]
        .as_object_mut()
        .unwrap()
        .remove("legacy_names");
    assert!(ExpectedAbi::parse(&missing_legacy).is_err());

    let mut explicit_async_mutation = expected_value();
    explicit_async_mutation["exports"][0]["async"] = json!(true);
    assert!(ExpectedAbi::parse(&explicit_async_mutation).is_ok());
}

#[test]
fn raw_test_only_never_instantiates_even_for_positive_input() {
    let component = positive_component();
    let rt = runtime();
    let cwasm = rt.engine.precompile_component(&component).unwrap();
    let descriptor = expected_value();
    let identity = synthetic_identity(&component, &cwasm, &descriptor);
    let outcome = preflight_component(
        rt,
        PreflightInput {
            case_id: "raw-positive".into(),
            fixture_id: identity.fixture_id.clone(),
            identity,
            descriptor,
            expected_abi: expected_abi(),
            component_bytes: &component,
            cwasm_bytes: Some(&cwasm),
            decode_mode: DecodeMode::RawTestOnly,
        },
    );
    assert!(
        outcome.failure.is_none(),
        "raw positive preflight should decode/validate: {:?}",
        outcome.failure
    );
    let prepared = outcome
        .prepared
        .expect("raw decode prepares but does not execute");
    let report = invoke_prepared(rt, &prepared, b"abc");
    assert_eq!(report["execution"]["performed"], false);
    assert_eq!(
        report["execution"]["blocked_reason"],
        "raw_test_only_never_instantiates"
    );
    assert_eq!(report["lifecycle"]["store_created"], false);
    assert_eq!(report["lifecycle"]["instance_created"], false);
    assert_eq!(report["lifecycle"]["guest_entered"], false);
    assert_eq!(report["call"]["kind"], "not_called");
}

#[test]
fn output_hex_is_bounded_for_larger_successful_outputs() {
    let input = vec![b'x'; 300];
    let (report, hex) = prepare_positive(&input);
    assert_eq!(report["call"]["kind"], "ok");
    assert_eq!(report["call"]["output_len"], 316);
    assert_eq!(report["call"]["output_hex_truncated"], true);
    assert_eq!(hex.len(), 512);
}

#[test]
fn oversized_trap_reports_canonical_realloc_entered_and_step_not_entered() {
    let input = vec![0u8; 16_777_217];
    let (report, _) = prepare_positive(&input);
    assert_eq!(report["call"]["kind"], "trap");
    assert_eq!(report["call"]["trap_variant"], "unreachable");
    assert_eq!(report["call"]["canonical_realloc_entered"], true);
    assert_eq!(report["call"]["step_entered"], false);
    assert_eq!(report["lifecycle"]["canonical_realloc_entered"], true);
    assert_eq!(report["lifecycle"]["step_entered"], false);
    assert_eq!(
        report["lifecycle"]["trap_frame_derivation"],
        "exact_target_frame_indices"
    );
    assert!(report["lifecycle"]["trap_frames"]
        .as_array()
        .unwrap()
        .iter()
        .any(|frame| frame["func_index"] == 0 && frame["target_module"] == true));
}

#[test]
fn runtime_manifest_expected_abi_binding_is_enforced_and_mutation_is_explicit() {
    let expected_bytes = fs::read(repo_path("../abi/expected_abi.json")).unwrap();
    let digest = sha256_hex(&expected_bytes);
    assert!(
        w6_host::cli_support::verify_expected_abi_binding(runtime(), &digest, false, false).is_ok()
    );
    assert!(w6_host::cli_support::verify_expected_abi_binding(
        runtime(),
        &"0".repeat(64),
        false,
        false
    )
    .is_err());
    assert!(w6_host::cli_support::verify_expected_abi_binding(
        runtime(),
        &"0".repeat(64),
        true,
        false
    )
    .is_ok());
    assert!(
        w6_host::cli_support::verify_expected_abi_binding(runtime(), &digest, false, true).is_err()
    );
}

fn identity_as_json(record: &IdentityRecord) -> serde_json::Value {
    json!({
        "fixture_id": record.fixture_id,
        "artifact_role": record.artifact_role,
        "frontend": {
            "lang": record.frontend.lang,
            "driver": record.frontend.driver,
            "driver_version": record.frontend.driver_version,
            "flags_sha256": record.frontend.flags_sha256,
        },
        "source_digest": record.source_digest,
        "descriptor_digest": record.descriptor_digest,
        "artifact_digest": record.artifact_digest,
        "component_sha256": record.component_sha256,
        "cwasm_digest": record.cwasm_digest,
        "abi_version": record.abi_version,
        "profile": record.profile,
        "presentation_lane": record.presentation_lane,
        "source_lane": record.source_lane,
        "approval_id": record.approval_id,
        "attestation_id": record.attestation_id,
        "expected_runtime_result": record.expected_runtime_result,
    })
}

#[test]
fn c17_and_cpp20_positives_share_one_engine_in_one_matrix() {
    let rt = runtime();
    let descriptor = expected_value();
    let c17 = positive_component();
    let cpp = positive_component_cpp();
    let c17_cwasm = rt.engine.precompile_component(&c17).unwrap();
    let cpp_cwasm = rt.engine.precompile_component(&cpp).unwrap();
    let c17_identity = synthetic_identity_for(
        "matrix-c17-positive",
        "c17",
        "clang",
        b"matrix c17 source",
        &c17,
        &c17_cwasm,
        &descriptor,
    );
    let cpp_identity = synthetic_identity_for(
        "matrix-cpp20-positive",
        "cpp20",
        "clang++",
        b"matrix cpp20 source",
        &cpp,
        &cpp_cwasm,
        &descriptor,
    );
    let dir = repo_path(format!("target/test-matrix-{}", std::process::id()));
    fs::create_dir_all(&dir).unwrap();
    let c17_cwasm_path = dir.join("c17.cwasm");
    let cpp_cwasm_path = dir.join("cpp20.cwasm");
    fs::write(&c17_cwasm_path, &c17_cwasm).unwrap();
    fs::write(&cpp_cwasm_path, &cpp_cwasm).unwrap();
    let identities_path = dir.join("identities.json");
    let identities = json!({
        "schema_version":"w6-identities-v1",
        "records":[identity_as_json(&c17_identity), identity_as_json(&cpp_identity)]
    });
    fs::write(
        &identities_path,
        serde_json::to_string_pretty(&identities).unwrap(),
    )
    .unwrap();
    let input_hex = w6_host::util::hex_encode(b"hello\nworld wide\nx");
    let job = json!({
        "schema_version":"w6-host-matrix-job-v1",
        "identities_path":identities_path,
        "expected_abi_path":repo_path("../abi/expected_abi.json"),
        "entries":[
            {
                "case_id":"matrix-c17",
                "fixture_id":"matrix-c17-positive",
                "descriptor_path":repo_path("../abi/expected_abi.json"),
                "component_path":repo_path("../artifacts/positive/c17/c17.component.wasm"),
                "cwasm_path":c17_cwasm_path,
                "input_hex":input_hex,
            },
            {
                "case_id":"matrix-cpp20",
                "fixture_id":"matrix-cpp20-positive",
                "descriptor_path":repo_path("../abi/expected_abi.json"),
                "component_path":repo_path("../artifacts/positive/cpp20/cpp20.component.wasm"),
                "cwasm_path":cpp_cwasm_path,
                "input_hex":input_hex,
            }
        ]
    });
    let job_path = dir.join("job.json");
    fs::write(&job_path, serde_json::to_string_pretty(&job).unwrap()).unwrap();
    let result = w6_host::cli_support::run_matrix_file(rt, job_path.to_str().unwrap()).unwrap();
    assert_eq!(result["same_engine_primary_matrix_assertion"], "pass");
    assert_eq!(result["engine_new_count"], 1);
    let entries = result["entries"].as_array().unwrap();
    assert_eq!(entries.len(), 2);
    let c17_out = decode_hex(entries[0]["call"]["output_hex"].as_str().unwrap());
    let cpp_out = decode_hex(entries[1]["call"]["output_hex"].as_str().unwrap());
    assert_eq!(&c17_out[..4], b"C17\0");
    assert_eq!(&cpp_out[..4], b"CPP\0");
    assert_eq!(
        entries[0]["engine"]["engine_id"],
        entries[1]["engine"]["engine_id"]
    );
    assert_ne!(
        entries[0]["lifecycle"]["store_id"],
        entries[1]["lifecycle"]["store_id"]
    );
    assert_ne!(
        entries[0]["lifecycle"]["instance_id"],
        entries[1]["lifecycle"]["instance_id"]
    );
    assert_eq!(
        entries[0]["expected_abi_binding"]["exact_frozen_digest_match"],
        true
    );
    assert_eq!(
        entries[1]["expected_abi_binding"]["exact_frozen_digest_match"],
        true
    );
}

#[test]
fn raw_test_only_negative_decode_error_never_instantiates() {
    let component = synthetic_component_custom(
        canonical_options(),
        [
            "cm32p2||step",
            "cm32p2_memory",
            "cm32p2_realloc",
            "cm32p2||step_post",
        ],
        false,
        0,
        true,
    );
    let descriptor = expected_value();
    let mut identity = synthetic_identity_for(
        "raw-negative-duplicate-export",
        "mutant",
        "wasm-tools",
        b"host-local synthetic raw negative source",
        &component,
        b"unused-cwasm",
        &descriptor,
    );
    identity.artifact_role = "negative".into();
    identity.artifact_digest = derive_artifact_digest(
        identity.source_digest.as_deref().unwrap(),
        &identity.descriptor_digest,
        "negative",
    )
    .unwrap();
    identity.cwasm_digest = None;
    let outcome = preflight_component(
        runtime(),
        PreflightInput {
            case_id: "raw-negative".into(),
            fixture_id: identity.fixture_id.clone(),
            identity,
            descriptor,
            expected_abi: expected_abi(),
            component_bytes: &component,
            cwasm_bytes: None,
            decode_mode: DecodeMode::RawTestOnly,
        },
    );
    let failure = outcome
        .failure
        .expect("duplicate export negative must fail raw decode");
    assert_eq!(failure.stage, "component_decode_or_deserialize");
    assert_eq!(failure.class, "component_decode_error");
    assert_eq!(outcome.report["lifecycle"]["store_created"], false);
    assert_eq!(outcome.report["lifecycle"]["instance_created"], false);
    assert_eq!(outcome.report["lifecycle"]["guest_entered"], false);
    assert_eq!(outcome.report["call"]["kind"], "not_called");
}

#[test]
fn runtime_feature_evidence_reports_simd_default_and_unmeasured_isa_boundary() {
    let evidence = w6_host::feature_evidence::runtime_feature_evidence();
    assert_eq!(evidence["resolved_features"]["wasm_simd"], true);
    assert_eq!(
        evidence["shared_config_overrides"]["explicit_wasm_simd_call_present"],
        false
    );
    assert_eq!(
        evidence["shared_config_overrides"]["explicit_relaxed_simd_call_present"],
        false
    );
    assert_eq!(evidence["host"]["arch"], std::env::consts::ARCH);
    assert_eq!(evidence["cranelift_selected_isa"]["status"], "not_measured");
    assert!(evidence["cranelift_selected_isa"]["reason"]
        .as_str()
        .unwrap()
        .contains("does not expose"));
}

#[test]
fn optimized_and_scalar_instruction_evidence_separates_fixed_simd_from_relaxed_and_float() {
    let fixture_manifest: serde_json::Value = serde_json::from_str(
        &fs::read_to_string(repo_path("fixtures/scalar/manifest.json")).unwrap(),
    )
    .unwrap();
    for lang in ["c17", "cpp20"] {
        let scalar_bytes = scalar_component(lang);
        assert_eq!(
            sha256_hex(&scalar_bytes),
            fixture_manifest["artifacts"][lang]["component_sha256"]
                .as_str()
                .unwrap(),
            "scalar fixture digest drifted for {lang}"
        );
        let optimized =
            w6_host::feature_evidence::artifact_instruction_evidence(&optimized_component(lang))
                .unwrap();
        let scalar =
            w6_host::feature_evidence::artifact_instruction_evidence(&scalar_bytes).unwrap();
        assert_eq!(
            optimized["requires_fixed_simd128"], true,
            "{lang} optimized"
        );
        assert!(
            optimized["fixed_simd_operator_count"].as_u64().unwrap() > 0,
            "{lang} optimized"
        );
        assert_eq!(
            optimized["requires_relaxed_simd"], false,
            "{lang} optimized"
        );
        assert_eq!(
            optimized["relaxed_simd_operator_count"], 0,
            "{lang} optimized"
        );
        assert_eq!(
            optimized["contains_float_operations"], false,
            "{lang} optimized"
        );
        assert_eq!(optimized["float_operator_count"], 0, "{lang} optimized");
        assert_eq!(scalar["requires_fixed_simd128"], false, "{lang} scalar");
        assert_eq!(scalar["fixed_simd_operator_count"], 0, "{lang} scalar");
        assert_eq!(scalar["requires_relaxed_simd"], false, "{lang} scalar");
        assert_eq!(scalar["relaxed_simd_operator_count"], 0, "{lang} scalar");
        assert_eq!(scalar["contains_float_operations"], false, "{lang} scalar");
        assert_eq!(scalar["float_operator_count"], 0, "{lang} scalar");
    }
}

fn scalar_component(lang: &str) -> Vec<u8> {
    let path = match lang {
        "c17" => "fixtures/scalar/artifacts/c17/c17-scalar.component.wasm",
        "cpp20" => "fixtures/scalar/artifacts/cpp20/cpp20-scalar.component.wasm",
        _ => panic!("unknown scalar language"),
    };
    fs::read(repo_path(path)).expect("host-owned scalar component must be readable")
}

fn optimized_component(lang: &str) -> Vec<u8> {
    match lang {
        "c17" => positive_component(),
        "cpp20" => positive_component_cpp(),
        _ => panic!("unknown optimized language"),
    }
}

fn core_inventory(inspection: &ByteInspection) -> serde_json::Value {
    let step = inspection.step_lift.as_ref().expect("step lift");
    let module = inspection
        .modules
        .get(step.target_inline_module)
        .expect("target module");
    json!({
        "embedded_core_module_count": inspection.modules.len(),
        "nested_component_count": inspection.nested_component_count,
        "component_imports": inspection.component_imports,
        "component_exports": inspection.component_exports.iter().map(|e| json!({"name":e.name,"kind":format!("{:?}",e.kind),"index":e.index})).collect::<Vec<_>>(),
        "step_lift": {
            "component_func_index": step.component_func_index,
            "core_func_index": step.core_func_index,
            "type_index": step.type_index,
            "module_index": step.module_index,
            "instance_index": step.instance_index,
            "target_inline_module": step.target_inline_module,
            "actual_async": step.actual_async,
            "resolved_string_encoding": step.resolved_string_encoding,
            "canonical_options": step.canonical_options,
            "memory_name": step.memory_name,
            "realloc_name": step.realloc_name,
            "post_return_name": step.post_return_name,
            "step_name": step.step_name,
        },
        "target_core": {
            "types": module.types.iter().map(|t| t.as_ref().map(|s| json!({"params":s.params,"results":s.results}))).collect::<Vec<_>>(),
            "func_type_indices": module.func_type_indices,
            "memory_count": module.memory_count,
            "memory_types": module.memory_types,
            "table_count": module.table_count,
            "table_types": module.table_types,
            "global_count": module.global_count,
            "global_types": module.global_types,
            "imports": module.imports,
            "exports": module.exports.iter().map(|e| json!({"name":e.name,"kind":e.kind,"index":e.index})).collect::<Vec<_>>(),
        }
    })
}

#[test]
fn simd_and_scalar_artifacts_have_identical_component_and_core_abi_inventory() {
    for lang in ["c17", "cpp20"] {
        let optimized =
            parse_component_bytes(&optimized_component(lang), false).expect("optimized parses");
        let scalar = parse_component_bytes(&scalar_component(lang), false).expect("scalar parses");
        assert_eq!(
            core_inventory(&optimized),
            core_inventory(&scalar),
            "ABI inventory mismatch for {lang}"
        );
        assert!(
            optimized.modules[optimized.step_lift.as_ref().unwrap().target_inline_module]
                .instruction_evidence
                .fixed_simd_operator_count
                > 0
        );
        assert_eq!(
            scalar.modules[scalar.step_lift.as_ref().unwrap().target_inline_module]
                .instruction_evidence
                .fixed_simd_operator_count,
            0
        );
        for (variant, bytes) in [
            ("optimized", optimized_component(lang)),
            ("scalar", scalar_component(lang)),
        ] {
            let component = Component::new(&runtime().engine, &bytes)
                .expect("{variant} accepted by shared engine");
            let exports = w6_host::abi::validate_component_surface(
                &component,
                &runtime().engine,
                &expected_abi(),
            )
            .expect("{variant} surface validates");
            assert_eq!(exports, vec!["step".to_string()], "{variant} exports");
        }
    }
}

fn no_simd_engine() -> wasmtime::Engine {
    let mut config = wasmtime::Config::new();
    w6_host::runtime_config::configure_wasmtime(&mut config);
    config.wasm_relaxed_simd(false);
    config.wasm_simd(false);
    wasmtime::Engine::new(&config).expect("valid no-SIMD probe engine")
}

#[test]
fn disabling_wasm_simd_rejects_optimized_before_execution_but_accepts_scalar() {
    let mut simd_only_off = wasmtime::Config::new();
    w6_host::runtime_config::configure_wasmtime(&mut simd_only_off);
    simd_only_off.wasm_simd(false);
    let dependency_error = wasmtime::Engine::new(&simd_only_off)
        .unwrap_err()
        .to_string();
    assert!(dependency_error
        .contains("cannot disable the simd proposal but enable the relaxed simd proposal"));

    let engine = no_simd_engine();
    for lang in ["c17", "cpp20"] {
        let optimized_error = match Component::new(&engine, &optimized_component(lang)) {
            Ok(_) => panic!("optimized SIMD artifact unexpectedly validated for {lang}"),
            Err(error) => error,
        };
        let optimized_debug = format!("{optimized_error:?}");
        assert!(
            optimized_debug.to_ascii_lowercase().contains("simd"),
            "unexpected validation error for {lang}: {optimized_debug}"
        );
        Component::new(&engine, &scalar_component(lang))
            .expect("scalar baseline must still decode");
    }
}

fn prepare_component_artifact(
    case_id: &str,
    fixture_id: &str,
    lang: &str,
    component: &[u8],
) -> PreparedLoad {
    let rt = runtime();
    let cwasm = rt
        .engine
        .precompile_component(component)
        .expect("test artifact precompiles");
    let descriptor = expected_value();
    let identity = synthetic_identity_for(
        fixture_id,
        lang,
        if lang == "cpp20" { "clang++" } else { "clang" },
        format!("host-local {fixture_id} source").as_bytes(),
        component,
        &cwasm,
        &descriptor,
    );
    let outcome = preflight_component(
        rt,
        PreflightInput {
            case_id: case_id.into(),
            fixture_id: identity.fixture_id.clone(),
            identity,
            descriptor,
            expected_abi: expected_abi(),
            component_bytes: component,
            cwasm_bytes: Some(&cwasm),
            decode_mode: DecodeMode::CwasmBound,
        },
    );
    assert!(
        outcome.failure.is_none(),
        "preflight failed for {fixture_id}: {:?}",
        outcome.failure
    );
    outcome.prepared.expect("artifact prepared")
}

fn independent_oracle_output(marker: &[u8; 4], input: &[u8]) -> Result<Vec<u8>, &'static str> {
    if input.is_empty() {
        return Err("empty input");
    }
    let mut out = Vec::with_capacity(16 + input.len());
    out.extend_from_slice(marker);
    out.extend_from_slice(&[0; 12]);
    let mut newline_count = 0u32;
    let mut maximum = 0u32;
    let mut current = 0u32;
    for byte in input {
        if *byte == b'\n' {
            newline_count += 1;
            maximum = maximum.max(current);
            current = 0;
        } else {
            current += 1;
        }
    }
    let trailing = input.last() != Some(&b'\n');
    if trailing {
        maximum = maximum.max(current);
    }
    let lines = newline_count + u32::from(trailing);
    let total = input.len() as u32 - newline_count;
    out[4..8].copy_from_slice(&lines.to_le_bytes());
    out[8..12].copy_from_slice(&total.to_le_bytes());
    out[12..16].copy_from_slice(&maximum.to_le_bytes());
    out.extend(input.iter().map(|byte| byte.wrapping_add(1)));
    Ok(out)
}

#[derive(Clone, Debug, PartialEq, Eq)]
enum ObservedCall {
    Ok {
        len: u64,
        sha256: String,
    },
    GuestErr {
        sha256: String,
    },
    Trap {
        variant: String,
        realloc_entered: Option<bool>,
        step_entered: Option<bool>,
    },
}

fn observe_call(report: &serde_json::Value) -> ObservedCall {
    let call = &report["call"];
    match call["kind"].as_str().unwrap() {
        "ok" => ObservedCall::Ok {
            len: call["output_len"].as_u64().unwrap(),
            sha256: call["output_sha256"].as_str().unwrap().to_string(),
        },
        "guest_err" => ObservedCall::GuestErr {
            sha256: call["error_sha256"].as_str().unwrap().to_string(),
        },
        "trap" => ObservedCall::Trap {
            variant: call["trap_variant"].as_str().unwrap().to_string(),
            realloc_entered: call["canonical_realloc_entered"].as_bool(),
            step_entered: call["step_entered"].as_bool(),
        },
        other => panic!("unexpected call kind {other}: {report}"),
    }
}

struct DifferentialArtifacts {
    optimized: PreparedLoad,
    scalar: PreparedLoad,
}

fn differential_artifacts(lang: &str) -> DifferentialArtifacts {
    let optimized_bytes = optimized_component(lang);
    let scalar_bytes = scalar_component(lang);
    DifferentialArtifacts {
        optimized: prepare_component_artifact(
            &format!("diff-{lang}-optimized"),
            &format!("diff-{lang}-optimized"),
            lang,
            &optimized_bytes,
        ),
        scalar: prepare_component_artifact(
            &format!("diff-{lang}-scalar"),
            &format!("diff-{lang}-scalar"),
            lang,
            &scalar_bytes,
        ),
    }
}

fn assert_differential_input(
    artifacts: &DifferentialArtifacts,
    marker: &[u8; 4],
    input: &[u8],
    label: &str,
    oracle_ok_bytes: Option<&[u8]>,
    oracle_err: Option<&str>,
    oracle_trap: Option<&str>,
) {
    let mut prior = None;
    let mut store_ids = Vec::new();
    for repetition in 0..3 {
        let optimized_report = invoke_prepared(runtime(), &artifacts.optimized, input);
        let scalar_report = invoke_prepared(runtime(), &artifacts.scalar, input);
        assert_eq!(
            optimized_report["lifecycle"]["store_created"], true,
            "{label} rep{repetition} optimized store"
        );
        assert_eq!(
            scalar_report["lifecycle"]["store_created"], true,
            "{label} rep{repetition} scalar store"
        );
        assert_ne!(
            optimized_report["lifecycle"]["store_id"], scalar_report["lifecycle"]["store_id"],
            "{label} rep{repetition} fresh stores"
        );
        store_ids.push(
            optimized_report["lifecycle"]["store_id"]
                .as_str()
                .unwrap()
                .to_string(),
        );
        store_ids.push(
            scalar_report["lifecycle"]["store_id"]
                .as_str()
                .unwrap()
                .to_string(),
        );
        let optimized = observe_call(&optimized_report);
        let scalar = observe_call(&scalar_report);
        assert_eq!(
            optimized, scalar,
            "scalar/SIMD divergence at {label} rep{repetition}"
        );
        match (&optimized, oracle_ok_bytes, oracle_err, oracle_trap) {
            (ObservedCall::Ok { len, sha256 }, Some(expected), None, None) => {
                let oracle = independent_oracle_output(marker, input).expect("oracle ok");
                assert_eq!(
                    oracle, expected,
                    "independent oracle disagrees with frozen oracle at {label}"
                );
                assert_eq!(
                    *len,
                    expected.len() as u64,
                    "oracle length mismatch at {label}"
                );
                assert_eq!(
                    sha256,
                    &sha256_hex(expected),
                    "oracle digest mismatch at {label}"
                );
                for (variant, report) in
                    [("optimized", &optimized_report), ("scalar", &scalar_report)]
                {
                    if report["call"]["output_hex_truncated"] == false {
                        assert_eq!(
                            decode_hex(report["call"]["output_hex"].as_str().unwrap()),
                            expected,
                            "{variant} exact inline bytes diverge at {label}"
                        );
                    }
                }
            }
            (ObservedCall::GuestErr { sha256 }, None, Some(expected), None) => {
                assert_eq!(
                    sha256,
                    &sha256_hex(expected.as_bytes()),
                    "oracle error digest mismatch at {label}"
                );
            }
            (
                ObservedCall::Trap {
                    variant,
                    realloc_entered,
                    step_entered,
                },
                None,
                None,
                Some(expected),
            ) => {
                assert_eq!(variant, expected, "oracle trap mismatch at {label}");
                assert_eq!(
                    *realloc_entered,
                    Some(true),
                    "realloc evidence mismatch at {label}"
                );
                assert_eq!(
                    *step_entered,
                    Some(false),
                    "step evidence mismatch at {label}"
                );
            }
            _ => panic!("observed/oracle shape mismatch at {label}: {optimized:?}"),
        }
        if let Some(previous) = &prior {
            assert_eq!(
                previous, &optimized,
                "same-process repetition diverged at {label} rep{repetition}"
            );
        }
        prior = Some(optimized);
    }
    assert_eq!(
        store_ids
            .iter()
            .collect::<std::collections::BTreeSet<_>>()
            .len(),
        store_ids.len(),
        "store IDs repeated at {label}"
    );
}

#[test]
fn full_frozen_corpus_scalar_simd_oracle_differential_three_fresh_store_repetitions() {
    let manifest_text = fs::read_to_string(repo_path("../corpus/manifest.json")).unwrap();
    let manifest: serde_json::Value = serde_json::from_str(&manifest_text).unwrap();
    for lang in ["c17", "cpp20"] {
        let artifacts = differential_artifacts(lang);
        let marker: &[u8; 4] = if lang == "c17" { b"C17\0" } else { b"CPP\0" };
        for case in manifest["cases"].as_array().unwrap() {
            let case_id = case["case_id"].as_str().unwrap();
            let input_path = case["input"]["path"].as_str().unwrap();
            let input = fs::read(repo_path("../corpus").join(input_path)).unwrap();
            let expected = &case["expected"];
            let (ok_bytes, err, trap) = match expected["kind"].as_str().unwrap() {
                "ok" => {
                    let rel = expected["markers"][lang]["path"].as_str().unwrap();
                    let bytes = fs::read(repo_path("../corpus").join(rel)).unwrap();
                    assert_eq!(
                        sha256_hex(&bytes),
                        expected["markers"][lang]["sha256"].as_str().unwrap()
                    );
                    (Some(bytes), None, None)
                }
                "err" => (None, expected["error_string"].as_str(), None),
                "trap" => (None, None, expected["trap_variant"].as_str()),
                other => panic!("unknown corpus kind {other}"),
            };
            assert_differential_input(
                &artifacts,
                marker,
                &input,
                &format!("{lang}/{case_id}"),
                ok_bytes.as_deref(),
                err,
                trap,
            );
        }
    }
}

fn boundary_inputs() -> Vec<(String, Vec<u8>)> {
    let mut out = Vec::new();
    for len in [1usize, 15, 16, 17, 31, 32, 33, 65535, 65536, 65537] {
        out.push((format!("len{len}-plain"), vec![b'x'; len]));
        let mut first = vec![b'x'; len];
        first[0] = b'\n';
        out.push((format!("len{len}-newline-first"), first));
        let mut last = vec![b'x'; len];
        last[len - 1] = b'\n';
        out.push((format!("len{len}-newline-last"), last));
        let mut both = vec![b'x'; len];
        both[0] = b'\n';
        both[len - 1] = b'\n';
        out.push((format!("len{len}-newline-both-edges"), both));
        for position in [0usize, 15, 16, 31, 32, len - 1] {
            if position < len {
                let mut single = vec![b'x'; len];
                single[position] = b'\n';
                out.push((format!("len{len}-newline-pos{position}"), single));
            }
        }
        let mut lane = vec![b'x'; len];
        for position in [0usize, 15, 16, 31, 32, len - 1] {
            if position < len {
                lane[position] = b'\n';
            }
        }
        out.push((format!("len{len}-newline-lane-edges"), lane));
    }
    out
}

#[test]
fn lane_boundary_scalar_simd_oracle_differential_three_fresh_store_repetitions() {
    for lang in ["c17", "cpp20"] {
        let artifacts = differential_artifacts(lang);
        let marker: &[u8; 4] = if lang == "c17" { b"C17\0" } else { b"CPP\0" };
        for (label, input) in boundary_inputs() {
            let oracle =
                independent_oracle_output(marker, &input).expect("boundary inputs are nonempty");
            assert_differential_input(
                &artifacts,
                marker,
                &input,
                &format!("{lang}/{label}"),
                Some(&oracle),
                None,
                None,
            );
        }
    }
}

fn direct_core_arena_probe(core_bytes: &[u8], label: &str) -> (u32, u32, u32, u32) {
    let engine = &runtime().engine;
    let module = wasmtime::Module::new(engine, core_bytes).expect("core module decodes");
    let linker = wasmtime::Linker::new(engine);
    let mut probes = Vec::new();
    for round in 0..2 {
        let mut store = wasmtime::Store::new(engine, ());
        store.set_fuel(w6_host::runtime::FUEL_LIMIT).unwrap();
        let instance = linker
            .instantiate(&mut store, &module)
            .expect("core instantiates");
        let initialize = instance
            .get_typed_func::<(), ()>(&mut store, "cm32p2_initialize")
            .unwrap();
        initialize.call(&mut store, ()).unwrap();
        let realloc = instance
            .get_typed_func::<(u32, u32, u32, u32), u32>(&mut store, "cm32p2_realloc")
            .unwrap();
        let p1 = realloc.call(&mut store, (0, 0, 1, 1)).unwrap();
        let grown = realloc.call(&mut store, (p1, 1, 1, 5)).unwrap();
        assert_eq!(grown, p1, "{label} frontier realloc must extend in place");
        let p16 = realloc.call(&mut store, (0, 0, 16, 16)).unwrap();
        let p4 = realloc.call(&mut store, (0, 0, 4, 12)).unwrap();
        assert_eq!(p16 % 16, 0, "{label} align-16 allocation not aligned");
        assert_eq!(p4 % 4, 0, "{label} align-4 allocation not aligned");
        assert!(
            p16 >= p1 + 5,
            "{label} align-16 allocation overlaps first allocation"
        );
        assert!(
            p16 - (p1 + 5) < 16,
            "{label} align-16 padding exceeds one lane"
        );
        assert!(
            p4 >= p16 + 16,
            "{label} align-4 allocation overlaps align-16 allocation"
        );
        let memory = instance
            .get_memory(&mut store, "cm32p2_memory")
            .expect("canonical memory export");
        if round == 0 {
            memory.data_mut(&mut store)[p16 as usize] = 0xa5;
        } else {
            assert_eq!(
                memory.data(&store)[p16 as usize],
                0,
                "{label} fresh store exposed stale memory"
            );
        }
        probes.push((p1, grown, p16, p4));
    }
    assert_eq!(
        probes[0], probes[1],
        "{label} fresh stores must restart the arena frontier exactly"
    );
    probes[0]
}

#[test]
fn arena_alignment_and_fresh_state_are_exact_for_simd_and_scalar_cores() {
    let cases = [
        ("c17-simd", "../artifacts/positive/c17/c17.core.wasm"),
        (
            "c17-scalar",
            "fixtures/scalar/artifacts/c17/c17-scalar.core.wasm",
        ),
        ("cpp20-simd", "../artifacts/positive/cpp20/cpp20.core.wasm"),
        (
            "cpp20-scalar",
            "fixtures/scalar/artifacts/cpp20/cpp20-scalar.core.wasm",
        ),
    ];
    for (label, path) in cases {
        let bytes = fs::read(repo_path(path)).unwrap();
        direct_core_arena_probe(&bytes, label);
    }
}

#[test]
fn fixed_simd_artifacts_do_not_depend_on_relaxed_simd_validation() {
    let mut config = wasmtime::Config::new();
    w6_host::runtime_config::configure_wasmtime(&mut config);
    config.wasm_relaxed_simd(false);
    assert!(format!("{config:?}").contains("wasm_simd: true"));
    let engine = wasmtime::Engine::new(&config).expect("fixed-SIMD/no-relaxed probe engine");
    for lang in ["c17", "cpp20"] {
        Component::new(&engine, &optimized_component(lang)).unwrap_or_else(|error| {
            panic!("optimized {lang} unexpectedly requires relaxed SIMD: {error:?}")
        });
        Component::new(&engine, &scalar_component(lang))
            .expect("scalar remains accepted without relaxed SIMD");
    }
}
