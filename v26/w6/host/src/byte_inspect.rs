use crate::abi::{ExpectedAbi, ExpectedCoreFunction};
use crate::util::{canonical_sha256, sha256_hex};
use serde_json::{json, Value};
use wasmparser::{
    CanonicalFunction, CanonicalOption, ComponentAlias, ComponentExternalKind, ComponentType,
    CompositeInnerType, ExternalKind, Imports as CoreImportsGroup, Instance, Parser, Payload,
    TypeRef,
};

#[derive(Clone, Debug)]
pub struct InspectError {
    pub class: &'static str,
    pub detail: String,
}

#[derive(Clone, Debug)]
pub struct CoreFuncSig {
    pub params: Vec<String>,
    pub results: Vec<String>,
}

#[derive(Clone, Debug)]
pub struct CoreExport {
    pub name: String,
    pub kind: String,
    pub index: u32,
}

#[derive(Clone, Debug, Default)]
pub struct CoreInstructionEvidence {
    pub operator_count: usize,
    pub fixed_simd_operator_count: usize,
    pub relaxed_simd_operator_count: usize,
    pub float_operator_count: usize,
    pub fixed_simd_operators: Vec<String>,
    pub relaxed_simd_operators: Vec<String>,
    pub float_operators: Vec<String>,
}

#[derive(Clone, Debug)]
pub struct CoreModuleInfo {
    pub inline_index: usize,
    pub sha256: String,
    pub size_bytes: usize,
    pub types: Vec<Option<CoreFuncSig>>,
    pub func_type_indices: Vec<u32>,
    pub memory_count: u32,
    pub memory_types: Vec<String>,
    pub table_count: u32,
    pub table_types: Vec<String>,
    pub global_count: u32,
    pub global_types: Vec<String>,
    pub imports: Vec<String>,
    pub exports: Vec<CoreExport>,
    pub instruction_evidence: CoreInstructionEvidence,
}

#[derive(Clone, Debug)]
pub enum CoreModuleRef {
    Inline(usize),
    Other(String),
}

#[derive(Clone, Debug)]
pub enum CoreFuncRef {
    Alias { instance_index: u32, name: String },
    CanonicalOther,
    Unknown(String),
}

#[derive(Clone, Debug)]
pub enum CoreMemoryRef {
    Alias { instance_index: u32, name: String },
    Unknown(String),
}

#[derive(Clone, Debug)]
pub enum ComponentFuncRef {
    Lift(usize),
    Import,
    Alias,
}

#[derive(Clone, Debug)]
pub struct TypeSpaceEntry {
    pub desc: String,
    pub func_async: Option<bool>,
}

#[derive(Clone, Debug)]
pub struct LiftRec {
    pub core_func_index: u32,
    pub type_index: u32,
    pub options: Vec<CanonicalOption>,
}

#[derive(Clone, Debug)]
pub struct CoreInstanceRec {
    pub module_index: Option<u32>,
    pub from_exports: bool,
    pub args_len: usize,
}

#[derive(Clone, Debug)]
pub struct ComponentExportRec {
    pub name: String,
    pub kind: ComponentExternalKind,
    pub index: u32,
}

#[derive(Clone, Debug)]
pub struct StepLift {
    pub component_func_index: u32,
    pub core_func_index: u32,
    pub type_index: u32,
    pub module_index: u32,
    pub instance_index: u32,
    pub target_inline_module: usize,
    pub actual_async: bool,
    pub resolved_string_encoding: String,
    pub canonical_options: Vec<String>,
    pub memory_name: String,
    pub realloc_name: String,
    pub post_return_name: String,
    pub step_name: String,
}

#[derive(Clone, Debug)]
pub struct ByteInspection {
    pub component_sha256: String,
    pub modules: Vec<CoreModuleInfo>,
    pub core_module_space: Vec<CoreModuleRef>,
    pub core_instances: Vec<CoreInstanceRec>,
    pub core_func_space: Vec<CoreFuncRef>,
    pub core_memory_space: Vec<CoreMemoryRef>,
    pub component_func_space: Vec<ComponentFuncRef>,
    pub component_type_space: Vec<TypeSpaceEntry>,
    pub lifts: Vec<LiftRec>,
    pub component_exports: Vec<ComponentExportRec>,
    pub component_imports: Vec<String>,
    pub nested_component_count: usize,
    pub nested_module_sha256s: Vec<String>,
    pub step_lift: Option<StepLift>,
    pub legacy_names_found: Vec<String>,
    pub unknown_exports_found: Vec<String>,
}

fn valtype_name(ty: &wasmparser::ValType) -> String {
    format!("{ty}")
}

fn kind_name(kind: ExternalKind) -> String {
    format!("{kind:?}").to_ascii_lowercase()
}

fn option_parts(option: &CanonicalOption) -> (String, Option<u32>) {
    match option {
        CanonicalOption::UTF8 => ("utf8".into(), None),
        CanonicalOption::UTF16 => ("utf16".into(), None),
        CanonicalOption::CompactUTF16 => ("compact_utf16".into(), None),
        CanonicalOption::Memory(i) => ("memory".into(), Some(*i)),
        CanonicalOption::Realloc(i) => ("realloc".into(), Some(*i)),
        CanonicalOption::PostReturn(i) => ("post_return".into(), Some(*i)),
        CanonicalOption::Async => ("async".into(), None),
        CanonicalOption::Callback(i) => ("callback".into(), Some(*i)),
        CanonicalOption::CoreType(i) => ("core_type".into(), Some(*i)),
        CanonicalOption::Gc => ("gc".into(), None),
    }
}

pub fn option_name(option: &CanonicalOption) -> String {
    option_parts(option).0
}

fn operator_name(operator_debug: &str) -> String {
    operator_debug
        .split(|ch| ch == ' ' || ch == '{')
        .next()
        .unwrap_or(operator_debug)
        .to_string()
}

fn is_simd_operator_name(name: &str) -> bool {
    name.starts_with("V128")
        || name.starts_with("I8x16")
        || name.starts_with("I16x8")
        || name.starts_with("I32x4")
        || name.starts_with("I64x2")
        || name.starts_with("F32x4")
        || name.starts_with("F64x2")
}

fn record_operator(evidence: &mut CoreInstructionEvidence, operator_debug: String) {
    let name = operator_name(&operator_debug);
    evidence.operator_count += 1;
    if name.contains("Relaxed") {
        evidence.relaxed_simd_operator_count += 1;
        if !evidence.relaxed_simd_operators.contains(&name) {
            evidence.relaxed_simd_operators.push(name.clone());
        }
    } else if is_simd_operator_name(&name) {
        evidence.fixed_simd_operator_count += 1;
        if !evidence.fixed_simd_operators.contains(&name) {
            evidence.fixed_simd_operators.push(name.clone());
        }
    }
    if name.contains("F32") || name.contains("F64") {
        evidence.float_operator_count += 1;
        if !evidence.float_operators.contains(&name) {
            evidence.float_operators.push(name);
        }
    }
}

fn parse_core_module(bytes: &[u8], inline_index: usize) -> Result<CoreModuleInfo, InspectError> {
    if !Parser::is_core_wasm(bytes) {
        return Err(InspectError {
            class: "malformed_component",
            detail: format!("embedded module {inline_index} is not a core module"),
        });
    }
    let mut info = CoreModuleInfo {
        inline_index,
        sha256: sha256_hex(bytes),
        size_bytes: bytes.len(),
        types: vec![],
        func_type_indices: vec![],
        memory_count: 0,
        memory_types: vec![],
        table_count: 0,
        table_types: vec![],
        global_count: 0,
        global_types: vec![],
        imports: vec![],
        exports: vec![],
        instruction_evidence: CoreInstructionEvidence::default(),
    };
    let mut imported_funcs = 0u32;
    let mut imported_memories = 0u32;
    for payload in Parser::new(0).parse_all(bytes) {
        let payload = payload.map_err(|e| InspectError {
            class: "malformed_component",
            detail: format!("embedded module {inline_index} parse error: {e}"),
        })?;
        match payload {
            Payload::TypeSection(reader) => {
                for group in reader {
                    let group = group.map_err(|e| InspectError {
                        class: "malformed_component",
                        detail: format!("core type parse error: {e}"),
                    })?;
                    for subtype in group.into_types() {
                        if let CompositeInnerType::Func(func) = subtype.composite_type.inner {
                            info.types.push(Some(CoreFuncSig {
                                params: func.params().iter().map(valtype_name).collect(),
                                results: func.results().iter().map(valtype_name).collect(),
                            }));
                        } else {
                            info.types.push(None);
                        }
                    }
                }
            }
            Payload::ImportSection(reader) => {
                for group in reader {
                    let group = group.map_err(|e| InspectError {
                        class: "malformed_component",
                        detail: format!("core import parse error: {e}"),
                    })?;
                    let mut push_import = |module: &str, name: &str, ty: &TypeRef| {
                        info.imports.push(format!("{module}.{name}:{ty:?}"));
                        match ty {
                            TypeRef::Func(idx) | TypeRef::FuncExact(idx) => {
                                info.func_type_indices.push(*idx);
                                imported_funcs += 1;
                            }
                            TypeRef::Memory(_) => imported_memories += 1,
                            _ => {}
                        }
                    };
                    match group {
                        CoreImportsGroup::Single(_, import) => {
                            push_import(import.module, import.name, &import.ty)
                        }
                        CoreImportsGroup::Compact1 { module, items } => {
                            for item in items {
                                let item = item.map_err(|e| InspectError {
                                    class: "malformed_component",
                                    detail: format!("compact core import parse error: {e}"),
                                })?;
                                push_import(module, item.name, &item.ty);
                            }
                        }
                        CoreImportsGroup::Compact2 { module, ty, names } => {
                            for name in names {
                                let name = name.map_err(|e| InspectError {
                                    class: "malformed_component",
                                    detail: format!("compact core import parse error: {e}"),
                                })?;
                                push_import(module, name, &ty);
                            }
                        }
                    }
                }
            }
            Payload::FunctionSection(reader) => {
                for ty in reader {
                    let ty = ty.map_err(|e| InspectError {
                        class: "malformed_component",
                        detail: format!("core function parse error: {e}"),
                    })?;
                    info.func_type_indices.push(ty);
                }
            }
            Payload::CodeSectionEntry(body) => {
                let operators = body.get_operators_reader().map_err(|e| InspectError {
                    class: "malformed_component",
                    detail: format!("core operator reader error: {e}"),
                })?;
                for operator in operators {
                    let operator = operator.map_err(|e| InspectError {
                        class: "malformed_component",
                        detail: format!("core operator parse error: {e}"),
                    })?;
                    record_operator(&mut info.instruction_evidence, format!("{operator:?}"));
                }
            }
            Payload::MemorySection(reader) => {
                let count = reader.count();
                info.memory_count = imported_memories + count;
                for memory in reader {
                    let memory = memory.map_err(|e| InspectError {
                        class: "malformed_component",
                        detail: format!("core memory type parse error: {e}"),
                    })?;
                    info.memory_types.push(format!("{memory:?}"));
                }
            }
            Payload::TableSection(reader) => {
                info.table_count = reader.count();
                for table in reader {
                    let table = table.map_err(|e| InspectError {
                        class: "malformed_component",
                        detail: format!("core table type parse error: {e}"),
                    })?;
                    info.table_types.push(format!("{table:?}"));
                }
            }
            Payload::GlobalSection(reader) => {
                info.global_count = reader.count();
                for global in reader {
                    let global = global.map_err(|e| InspectError {
                        class: "malformed_component",
                        detail: format!("core global type parse error: {e}"),
                    })?;
                    info.global_types.push(format!("{:?}", global.ty));
                }
            }
            Payload::ExportSection(reader) => {
                for export in reader {
                    let export = export.map_err(|e| InspectError {
                        class: "malformed_component",
                        detail: format!("core export parse error: {e}"),
                    })?;
                    info.exports.push(CoreExport {
                        name: export.name.to_string(),
                        kind: kind_name(export.kind),
                        index: export.index,
                    });
                }
            }
            Payload::End(_) => break,
            _ => {}
        }
    }
    if imported_funcs == 0 && imported_memories == 0 && info.memory_count == 0 {
        // Memoryless modules are legal; the explicit zero is retained for evidence.
        info.memory_count = 0;
    }
    Ok(info)
}

fn collect_nested_inventory(
    bytes: &[u8],
    depth: usize,
    modules_out: &mut Vec<String>,
    components_out: &mut usize,
) {
    if depth > 8 {
        return;
    }
    let mut skip = 0usize;
    for payload in Parser::new(0).parse_all(bytes) {
        let Ok(payload) = payload else { return };
        if skip > 0 {
            match payload {
                Payload::ModuleSection { .. } | Payload::ComponentSection { .. } => skip += 1,
                Payload::End(_) => skip -= 1,
                _ => {}
            }
            continue;
        }
        match payload {
            Payload::ModuleSection {
                unchecked_range, ..
            } => {
                if let Some(slice) = bytes.get(unchecked_range.clone()) {
                    modules_out.push(sha256_hex(slice));
                }
                skip = 1;
            }
            Payload::ComponentSection {
                unchecked_range, ..
            } => {
                *components_out += 1;
                if let Some(slice) = bytes.get(unchecked_range.clone()) {
                    collect_nested_inventory(slice, depth + 1, modules_out, components_out);
                }
                skip = 1;
            }
            Payload::End(_) => break,
            _ => {}
        }
    }
}

pub fn parse_component_bytes(
    bytes: &[u8],
    expected_async: bool,
) -> Result<ByteInspection, InspectError> {
    if !Parser::is_component(bytes) {
        return Err(InspectError {
            class: "not_a_component",
            detail: "input does not have a WebAssembly component header".into(),
        });
    }
    let mut out = ByteInspection {
        component_sha256: sha256_hex(bytes),
        modules: vec![],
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
        step_lift: None,
        legacy_names_found: vec![],
        unknown_exports_found: vec![],
    };
    let mut nested_modules = Vec::new();
    let mut nested_components = 0usize;
    let mut skip = 0usize;
    for payload in Parser::new(0).parse_all(bytes) {
        let payload = payload.map_err(|e| InspectError {
            class: "malformed_component",
            detail: format!("component parse error: {e}"),
        })?;
        if skip > 0 {
            match payload {
                Payload::ModuleSection { .. } | Payload::ComponentSection { .. } => skip += 1,
                Payload::End(_) => skip -= 1,
                _ => {}
            }
            continue;
        }
        match payload {
            Payload::Version { encoding, .. } => {
                if encoding != wasmparser::Encoding::Component {
                    return Err(InspectError {
                        class: "not_a_component",
                        detail: format!("unexpected encoding {encoding:?}"),
                    });
                }
            }
            Payload::ModuleSection {
                unchecked_range, ..
            } => {
                let slice = bytes
                    .get(unchecked_range.clone())
                    .ok_or_else(|| InspectError {
                        class: "malformed_component",
                        detail: "embedded module range is out of bounds".into(),
                    })?;
                let inline_index = out.modules.len();
                let module = parse_core_module(slice, inline_index)?;
                nested_modules.push(module.sha256.clone());
                out.modules.push(module);
                out.core_module_space
                    .push(CoreModuleRef::Inline(inline_index));
                skip = 1;
            }
            Payload::ComponentSection {
                unchecked_range, ..
            } => {
                nested_components += 1;
                if let Some(slice) = bytes.get(unchecked_range.clone()) {
                    collect_nested_inventory(slice, 1, &mut nested_modules, &mut nested_components);
                }
                skip = 1;
            }
            Payload::InstanceSection(reader) => {
                for instance in reader {
                    let instance = instance.map_err(|e| InspectError {
                        class: "malformed_component",
                        detail: format!("core instance parse error: {e}"),
                    })?;
                    match instance {
                        Instance::Instantiate { module_index, args } => {
                            out.core_instances.push(CoreInstanceRec {
                                module_index: Some(module_index),
                                from_exports: false,
                                args_len: args.len(),
                            })
                        }
                        Instance::FromExports(items) => out.core_instances.push(CoreInstanceRec {
                            module_index: None,
                            from_exports: true,
                            args_len: items.len(),
                        }),
                    }
                }
            }
            Payload::ComponentAliasSection(reader) => {
                for alias in reader {
                    let alias = alias.map_err(|e| InspectError {
                        class: "malformed_component",
                        detail: format!("component alias parse error: {e}"),
                    })?;
                    match alias {
                        ComponentAlias::CoreInstanceExport {
                            kind,
                            instance_index,
                            name,
                        } => match kind {
                            ExternalKind::Func => out.core_func_space.push(CoreFuncRef::Alias {
                                instance_index,
                                name: name.to_string(),
                            }),
                            ExternalKind::Memory => {
                                out.core_memory_space.push(CoreMemoryRef::Alias {
                                    instance_index,
                                    name: name.to_string(),
                                })
                            }
                            _ => {}
                        },
                        ComponentAlias::InstanceExport { kind, .. } => match kind {
                            ComponentExternalKind::Func => {
                                out.component_func_space.push(ComponentFuncRef::Alias)
                            }
                            ComponentExternalKind::Type => {
                                out.component_type_space.push(TypeSpaceEntry {
                                    desc: "alias".into(),
                                    func_async: None,
                                })
                            }
                            _ => {}
                        },
                        ComponentAlias::Outer { kind, .. } => match kind {
                            wasmparser::ComponentOuterAliasKind::CoreModule => out
                                .core_module_space
                                .push(CoreModuleRef::Other("outer".into())),
                            wasmparser::ComponentOuterAliasKind::Type => {
                                out.component_type_space.push(TypeSpaceEntry {
                                    desc: "outer".into(),
                                    func_async: None,
                                })
                            }
                            _ => {}
                        },
                    }
                }
            }
            Payload::ComponentTypeSection(reader) => {
                for ty in reader {
                    let ty = ty.map_err(|e| InspectError {
                        class: "malformed_component",
                        detail: format!("component type parse error: {e}"),
                    })?;
                    match ty {
                        ComponentType::Func(func) => {
                            out.component_type_space.push(TypeSpaceEntry {
                                desc: "func".into(),
                                func_async: Some(func.async_),
                            })
                        }
                        other => out.component_type_space.push(TypeSpaceEntry {
                            desc: format!("{other:?}"),
                            func_async: None,
                        }),
                    }
                }
            }
            Payload::ComponentCanonicalSection(reader) => {
                for func in reader {
                    let func = func.map_err(|e| InspectError {
                        class: "malformed_component",
                        detail: format!("canonical function parse error: {e}"),
                    })?;
                    match func {
                        CanonicalFunction::Lift {
                            core_func_index,
                            type_index,
                            options,
                        } => {
                            let lift_index = out.lifts.len();
                            out.lifts.push(LiftRec {
                                core_func_index,
                                type_index,
                                options: options.to_vec(),
                            });
                            out.component_func_space
                                .push(ComponentFuncRef::Lift(lift_index));
                        }
                        _ => out.core_func_space.push(CoreFuncRef::CanonicalOther),
                    }
                }
            }
            Payload::ComponentImportSection(reader) => {
                for import in reader {
                    let import = import.map_err(|e| InspectError {
                        class: "malformed_component",
                        detail: format!("component import parse error: {e}"),
                    })?;
                    let kind = import.ty.kind();
                    out.component_imports
                        .push(format!("{}:{:?}", import.name.0, kind));
                    match kind {
                        ComponentExternalKind::Func => {
                            out.component_func_space.push(ComponentFuncRef::Import)
                        }
                        ComponentExternalKind::Type => {
                            out.component_type_space.push(TypeSpaceEntry {
                                desc: "import".into(),
                                func_async: None,
                            })
                        }
                        ComponentExternalKind::Module => out
                            .core_module_space
                            .push(CoreModuleRef::Other("import".into())),
                        _ => {}
                    }
                }
            }
            Payload::ComponentExportSection(reader) => {
                for export in reader {
                    let export = export.map_err(|e| InspectError {
                        class: "malformed_component",
                        detail: format!("component export parse error: {e}"),
                    })?;
                    out.component_exports.push(ComponentExportRec {
                        name: export.name.0.to_string(),
                        kind: export.kind,
                        index: export.index,
                    });
                }
            }
            Payload::End(_) => break,
            _ => {}
        }
    }
    out.nested_component_count = nested_components;
    out.nested_module_sha256s = nested_modules;
    resolve_step_lift(&mut out, expected_async)?;
    Ok(out)
}

fn err(class: &'static str, detail: impl Into<String>) -> InspectError {
    InspectError {
        class,
        detail: detail.into(),
    }
}

fn resolve_step_lift(out: &mut ByteInspection, expected_async: bool) -> Result<(), InspectError> {
    let Some(export) = out.component_exports.iter().find(|e| e.name == "step") else {
        return Ok(());
    };
    if export.kind != ComponentExternalKind::Func {
        return Ok(());
    }
    let Some(func_ref) = out.component_func_space.get(export.index as usize) else {
        return Err(err(
            "ambiguous_embedded_core",
            format!(
                "step export function index {} has no definition",
                export.index
            ),
        ));
    };
    let ComponentFuncRef::Lift(lift_index) = func_ref else {
        return Err(err(
            "unsupported_lift_graph",
            "exported step is not a canonical lift in the conservative recognizer",
        ));
    };
    let lift = out
        .lifts
        .get(*lift_index)
        .ok_or_else(|| err("unsupported_lift_graph", "lift index missing"))?
        .clone();
    let type_async = match out.component_type_space.get(lift.type_index as usize) {
        Some(TypeSpaceEntry { func_async: Some(async_), .. }) => *async_,
        Some(_) => return Err(err("unsupported_lift_graph", format!("lift type index {} does not resolve to a component function type in the full type index space", lift.type_index))),
        None => return Err(err("unsupported_lift_graph", format!("lift type index {} is outside the full component type index space", lift.type_index))),
    };
    let has_async_option = lift
        .options
        .iter()
        .any(|o| matches!(o, CanonicalOption::Async | CanonicalOption::Callback(_)));
    let actual_async = type_async || has_async_option;
    if actual_async || actual_async != expected_async {
        return Err(err("step_async", format!("actual_async={actual_async} expected_async={expected_async}; async is outside the W6 runtime feature set")));
    }

    let option_names: Vec<String> = lift.options.iter().map(option_name).collect();
    for forbidden in [
        "utf16",
        "compact_utf16",
        "async",
        "callback",
        "core_type",
        "gc",
    ] {
        if option_names.iter().any(|n| n == forbidden) {
            return Err(err(
                "canonical_option_mismatch",
                format!("forbidden canonical option {forbidden}"),
            ));
        }
    }
    for unique in ["utf8", "memory", "realloc", "post_return"] {
        if option_names.iter().filter(|n| *n == unique).count() > 1 {
            return Err(err(
                "canonical_option_mismatch",
                format!("duplicate canonical option {unique}"),
            ));
        }
    }
    for required in ["memory", "realloc", "post_return"] {
        if !option_names.iter().any(|n| n == required) {
            return Err(err(
                "canonical_option_mismatch",
                format!("required canonical option {required} is missing"),
            ));
        }
    }
    let encoding_count = option_names
        .iter()
        .filter(|n| matches!(n.as_str(), "utf8" | "utf16" | "compact_utf16"))
        .count();
    if encoding_count > 1 {
        return Err(err(
            "canonical_option_mismatch",
            "multiple string encoding options",
        ));
    }
    let encoding = if option_names.iter().any(|n| n == "utf8") {
        "utf8-explicit"
    } else {
        "utf8-implicit"
    };

    let step_target = resolve_core_func(out, lift.core_func_index)?;
    let memory_index = indexed_option(&lift.options, "memory")?;
    let realloc_index = indexed_option(&lift.options, "realloc")?;
    let post_index = indexed_option(&lift.options, "post_return")?;
    let memory_target = resolve_core_memory(out, memory_index)?;
    let realloc_target = resolve_core_func(out, realloc_index)?;
    let post_target = resolve_core_func(out, post_index)?;
    let (step_module, step_instance, step_inline_module, step_name) = step_target;
    for (label, target) in [
        (
            "memory",
            (memory_target.0, memory_target.1, memory_target.3.clone()),
        ),
        (
            "realloc",
            (realloc_target.0, realloc_target.1, realloc_target.3.clone()),
        ),
        (
            "post_return",
            (post_target.0, post_target.1, post_target.3.clone()),
        ),
    ] {
        if target.0 != step_module || target.1 != step_instance {
            return Err(err("lift_graph_mismatch", format!("canonical {label} resolves to module {} instance {}, while step resolves to module {} instance {}", target.0, target.1, step_module, step_instance)));
        }
    }
    if !matches!(step_name.as_str(), "cm32p2||step" | "step") {
        return Err(err("lift_graph_mismatch", format!("lifted step core function resolves to export {step_name}, outside the canonical/legacy closed name set")));
    }
    if !matches!(memory_target.3.as_str(), "cm32p2_memory" | "memory") {
        return Err(err("canonical_option_mismatch", format!("canonical memory resolves to export {}, outside the canonical/legacy closed name set", memory_target.3)));
    }
    if !matches!(realloc_target.3.as_str(), "cm32p2_realloc" | "cabi_realloc") {
        return Err(err("canonical_option_mismatch", format!("canonical realloc resolves to export {}, outside the canonical/legacy closed name set", realloc_target.3)));
    }
    if !matches!(
        post_target.3.as_str(),
        "cm32p2||step_post" | "cabi_post_step"
    ) {
        return Err(err("canonical_option_mismatch", format!("canonical post-return resolves to export {}, outside the canonical/legacy closed name set", post_target.3)));
    }
    out.step_lift = Some(StepLift {
        component_func_index: export.index,
        core_func_index: lift.core_func_index,
        type_index: lift.type_index,
        module_index: step_module,
        instance_index: step_instance,
        target_inline_module: step_inline_module,
        actual_async,
        resolved_string_encoding: encoding.to_string(),
        canonical_options: option_names,
        memory_name: memory_target.3,
        realloc_name: realloc_target.3,
        post_return_name: post_target.3,
        step_name,
    });
    Ok(())
}

fn indexed_option(options: &[CanonicalOption], name: &str) -> Result<u32, InspectError> {
    options
        .iter()
        .find_map(|o| {
            let (n, idx) = option_parts(o);
            if n == name {
                idx
            } else {
                None
            }
        })
        .ok_or_else(|| {
            err(
                "canonical_option_mismatch",
                format!("canonical option {name} has no index"),
            )
        })
}

fn instance_module(
    out: &ByteInspection,
    instance_index: u32,
) -> Result<(u32, u32, usize), InspectError> {
    let Some(instance) = out.core_instances.get(instance_index as usize) else {
        return Err(err(
            "ambiguous_embedded_core",
            format!("core instance index {instance_index} is outside the index space"),
        ));
    };
    if instance.from_exports {
        return Err(err(
            "unsupported_lift_graph",
            "core instanceFromExports is outside the conservative lift recognizer",
        ));
    }
    let module_index = instance
        .module_index
        .ok_or_else(|| err("unsupported_lift_graph", "instance has no module index"))?;
    match out.core_module_space.get(module_index as usize) {
        Some(CoreModuleRef::Inline(inline_index)) => {
            Ok((module_index, instance_index, *inline_index))
        }
        Some(CoreModuleRef::Other(kind)) => Err(err(
            "unsupported_lift_graph",
            format!("target module comes from unsupported {kind} module index-space entry"),
        )),
        None => Err(err(
            "ambiguous_embedded_core",
            format!("core module index {module_index} is outside the index space"),
        )),
    }
}

fn resolve_core_func(
    out: &ByteInspection,
    index: u32,
) -> Result<(u32, u32, usize, String), InspectError> {
    match out.core_func_space.get(index as usize) {
        Some(CoreFuncRef::Alias {
            instance_index,
            name,
        }) => {
            let (module, instance, inline_index) = instance_module(out, *instance_index)?;
            Ok((module, instance, inline_index, name.clone()))
        }
        Some(CoreFuncRef::CanonicalOther) => Err(err(
            "unsupported_lift_graph",
            "step/canonical option references a non-alias canonical core function",
        )),
        Some(CoreFuncRef::Unknown(kind)) => Err(err(
            "unsupported_lift_graph",
            format!("core function comes from unsupported {kind} index-space entry"),
        )),
        None => Err(err(
            "ambiguous_embedded_core",
            format!("core function index {index} is outside the index space"),
        )),
    }
}

fn resolve_core_memory(
    out: &ByteInspection,
    index: u32,
) -> Result<(u32, u32, usize, String), InspectError> {
    match out.core_memory_space.get(index as usize) {
        Some(CoreMemoryRef::Alias {
            instance_index,
            name,
        }) => {
            let (module, instance, inline_index) = instance_module(out, *instance_index)?;
            Ok((module, instance, inline_index, name.clone()))
        }
        Some(CoreMemoryRef::Unknown(kind)) => Err(err(
            "unsupported_lift_graph",
            format!("core memory comes from unsupported {kind} index-space entry"),
        )),
        None => Err(err(
            "lift_graph_mismatch",
            format!("core memory index {index} is outside the index space"),
        )),
    }
}

fn func_sig_for(module: &CoreModuleInfo, export: &CoreExport) -> Option<CoreFuncSig> {
    let type_index = *module.func_type_indices.get(export.index as usize)?;
    module.types.get(type_index as usize)?.clone()
}

pub fn inspect_target_core_abi(
    inspection: &mut ByteInspection,
    expected: &ExpectedAbi,
) -> Result<(), InspectError> {
    let Some(step) = inspection.step_lift.clone() else {
        return Ok(());
    };
    if inspection.nested_component_count != 0 {
        return Err(err(
            "unsupported_lift_graph",
            "nested components are outside the conservative lift recognizer",
        ));
    }
    let module = inspection
        .modules
        .get(step.target_inline_module)
        .ok_or_else(|| {
            err(
                "ambiguous_embedded_core",
                "step lift target has zero valid inline modules",
            )
        })?;
    let mut required_names: Vec<String> = inspection_required_names(expected);
    required_names.sort();
    required_names.dedup();
    let legacy: Vec<String> = module
        .exports
        .iter()
        .filter(|e| expected.legacy_names.iter().any(|n| n == &e.name))
        .map(|e| e.name.clone())
        .collect();
    if !legacy.is_empty() {
        inspection.legacy_names_found = legacy.clone();
        return Err(err(
            "legacy_export",
            format!("legacy core exports present: {}", legacy.join(",")),
        ));
    }
    let mut missing = Vec::new();
    for name in &required_names {
        if !module.exports.iter().any(|e| &e.name == name) {
            missing.push(name.clone());
        }
    }
    if !missing.is_empty() {
        return Err(err(
            "missing_canonical_export",
            format!("missing canonical exports: {}", missing.join(",")),
        ));
    }
    let unknown: Vec<String> = module
        .exports
        .iter()
        .filter(|e| !required_names.iter().any(|n| n == &e.name))
        .map(|e| e.name.clone())
        .collect();
    if !unknown.is_empty() {
        inspection.unknown_exports_found = unknown.clone();
        return Err(err(
            "unknown_export",
            format!("unknown target core exports present: {}", unknown.join(",")),
        ));
    }
    for memory_name in &expected.core_memory_names {
        let export = module
            .exports
            .iter()
            .find(|e| &e.name == memory_name)
            .expect("required checked");
        if export.kind != "memory" || export.index >= module.memory_count {
            return Err(err(
                "core_export_kind_or_type_mismatch",
                format!(
                    "memory export {memory_name} has kind {} index {}",
                    export.kind, export.index
                ),
            ));
        }
    }
    for function in &expected.core_functions {
        let export = module
            .exports
            .iter()
            .find(|e| e.name == function.name)
            .expect("required checked");
        if export.kind != "func" {
            return Err(err(
                "core_export_kind_or_type_mismatch",
                format!("function export {} has kind {}", function.name, export.kind),
            ));
        }
        let Some(sig) = func_sig_for(module, export) else {
            return Err(err(
                "core_export_kind_or_type_mismatch",
                format!("function export {} has unresolvable type", function.name),
            ));
        };
        if sig.params != function.params || sig.results != function.results {
            return Err(err(
                "core_export_kind_or_type_mismatch",
                format!(
                    "function export {} signature actual=({})->({}) expected=({})->({})",
                    function.name,
                    sig.params.join(","),
                    sig.results.join(","),
                    function.params.join(","),
                    function.results.join(",")
                ),
            ));
        }
    }
    if !module.imports.is_empty() {
        return Err(err(
            "core_import_present",
            format!("target core module has {} imports", module.imports.len()),
        ));
    }
    inspection.legacy_names_found = legacy;
    inspection.unknown_exports_found = unknown;
    Ok(())
}

fn inspection_required_names(expected: &ExpectedAbi) -> Vec<String> {
    let mut names = expected.core_memory_names.clone();
    names.extend(
        expected
            .core_functions
            .iter()
            .map(|f: &ExpectedCoreFunction| f.name.clone()),
    );
    names
}

pub fn evidence_json(inspection: &ByteInspection) -> Value {
    let step = inspection.step_lift.as_ref();
    let export_names: Vec<String> = inspection
        .component_exports
        .iter()
        .map(|e| e.name.clone())
        .collect();
    let nonmain: Vec<Value> = inspection.modules.iter().filter(|m| Some(m.inline_index) != step.map(|s| s.target_inline_module)).map(|m| json!({"inline_index":m.inline_index,"sha256":m.sha256,"imports":m.imports,"exports":m.exports.iter().map(|e| e.name.clone()).collect::<Vec<_>>()})).collect();
    let main_imports: Vec<String> = step
        .and_then(|s| inspection.modules.get(s.target_inline_module))
        .map(|m| m.imports.clone())
        .unwrap_or_default();
    let lift_obj = step
        .map(|s| {
            json!({
                "module_index": s.module_index,
                "instance_index": s.instance_index,
                "core_func_index": s.core_func_index,
                "component_func_index": s.component_func_index,
                "type_index": s.type_index,
                "canonical_options": s.canonical_options,
                "memory_name": s.memory_name,
                "realloc_name": s.realloc_name,
                "post_return_name": s.post_return_name,
                "step_name": s.step_name,
                "resolved_string_encoding": s.resolved_string_encoding,
            })
        })
        .unwrap_or(Value::Null);
    json!({
        "target_core_count": if step.is_some() { 1 } else { 0 },
        "embedded_core_module_count": inspection.modules.len(),
        "nested_component_count": inspection.nested_component_count,
        "lift_graph_sha256": canonical_sha256(&lift_obj),
        "module_index": step.map(|s| s.module_index),
        "instance_index": step.map(|s| s.instance_index),
        "core_func_index": step.map(|s| s.core_func_index),
        "canonical_options": step.map(|s| s.canonical_options.clone()).unwrap_or_default(),
        "resolved_string_encoding": step.map(|s| s.resolved_string_encoding.clone()),
        "actual_async": step.map(|s| s.actual_async),
        "main_imports_sha256": canonical_sha256(&json!(main_imports)),
        "nonmain_modules_sha256": canonical_sha256(&json!(nonmain)),
        "exports_sha256": canonical_sha256(&json!(export_names)),
        "legacy_names_found": inspection.legacy_names_found,
        "unknown_exports_found": inspection.unknown_exports_found,
        "component_import_count": inspection.component_imports.len(),
        "target_fixed_simd_operator_count": step.and_then(|s| inspection.modules.get(s.target_inline_module)).map(|m| m.instruction_evidence.fixed_simd_operator_count),
        "target_fixed_simd_operators": step.and_then(|s| inspection.modules.get(s.target_inline_module)).map(|m| m.instruction_evidence.fixed_simd_operators.clone()).unwrap_or_default(),
        "target_relaxed_simd_operator_count": step.and_then(|s| inspection.modules.get(s.target_inline_module)).map(|m| m.instruction_evidence.relaxed_simd_operator_count),
        "target_relaxed_simd_operators": step.and_then(|s| inspection.modules.get(s.target_inline_module)).map(|m| m.instruction_evidence.relaxed_simd_operators.clone()).unwrap_or_default(),
        "target_float_operator_count": step.and_then(|s| inspection.modules.get(s.target_inline_module)).map(|m| m.instruction_evidence.float_operator_count),
        "target_float_operators": step.and_then(|s| inspection.modules.get(s.target_inline_module)).map(|m| m.instruction_evidence.float_operators.clone()).unwrap_or_default(),
        "target_memory_count": step.and_then(|s| inspection.modules.get(s.target_inline_module)).map(|m| m.memory_count),
        "target_memory_types": step.and_then(|s| inspection.modules.get(s.target_inline_module)).map(|m| m.memory_types.clone()).unwrap_or_default(),
        "target_table_count": step.and_then(|s| inspection.modules.get(s.target_inline_module)).map(|m| m.table_count),
        "target_table_types": step.and_then(|s| inspection.modules.get(s.target_inline_module)).map(|m| m.table_types.clone()).unwrap_or_default(),
        "target_global_count": step.and_then(|s| inspection.modules.get(s.target_inline_module)).map(|m| m.global_count),
        "target_global_types": step.and_then(|s| inspection.modules.get(s.target_inline_module)).map(|m| m.global_types.clone()).unwrap_or_default(),
    })
}
