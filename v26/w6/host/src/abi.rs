use serde_json::Value;
use wasmtime::component::types::{ComponentItem, Type};
use wasmtime::component::Component;
use wasmtime::Engine;

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Ty {
    U8,
    S8,
    U32,
    String,
    List(Box<Ty>),
    Result {
        ok: Option<Box<Ty>>,
        err: Option<Box<Ty>>,
    },
    Other,
}

impl Ty {
    pub fn from_wasmtime(ty: &Type) -> Ty {
        match ty {
            Type::U8 => Ty::U8,
            Type::S8 => Ty::S8,
            Type::U32 => Ty::U32,
            Type::String => Ty::String,
            Type::List(list) => Ty::List(Box::new(Ty::from_wasmtime(&list.ty()))),
            Type::Result(result) => Ty::Result {
                ok: result.ok().map(|t| Box::new(Ty::from_wasmtime(&t))),
                err: result.err().map(|t| Box::new(Ty::from_wasmtime(&t))),
            },
            _ => Ty::Other,
        }
    }

    pub fn parse(text: &str) -> Ty {
        let text = text.trim();
        match text {
            "u8" => Ty::U8,
            "s8" => Ty::S8,
            "u32" => Ty::U32,
            "string" => Ty::String,
            _ => {
                if let Some(inner) = text.strip_prefix("list<").and_then(|s| s.strip_suffix('>')) {
                    Ty::List(Box::new(Ty::parse(inner)))
                } else if let Some(inner) = text
                    .strip_prefix("result<")
                    .and_then(|s| s.strip_suffix('>'))
                {
                    let mut parts = split_top_level_comma(inner);
                    let ok = parts.next().map(Ty::parse).filter(|t| *t != Ty::Other);
                    let err = parts.next().map(Ty::parse).filter(|t| *t != Ty::Other);
                    if parts.next().is_some() {
                        Ty::Other
                    } else {
                        Ty::Result {
                            ok: ok.map(Box::new),
                            err: err.map(Box::new),
                        }
                    }
                } else {
                    Ty::Other
                }
            }
        }
    }
}

fn split_top_level_comma(text: &str) -> impl Iterator<Item = &str> {
    let mut parts = Vec::new();
    let mut depth = 0usize;
    let mut start = 0usize;
    for (index, ch) in text.char_indices() {
        match ch {
            '<' => depth += 1,
            '>' => depth = depth.saturating_sub(1),
            ',' if depth == 0 => {
                parts.push(&text[start..index]);
                start = index + 1;
            }
            _ => {}
        }
    }
    parts.push(&text[start..]);
    parts.into_iter()
}

#[derive(Clone, Debug)]
pub struct ExpectedParam {
    pub name: String,
    pub ty: String,
}

#[derive(Clone, Debug)]
pub struct ExpectedExport {
    pub name: String,
    pub kind: String,
    pub async_: bool,
    pub params: Vec<ExpectedParam>,
    pub results: Vec<String>,
}

#[derive(Clone, Debug)]
pub struct ExpectedCoreFunction {
    pub name: String,
    pub params: Vec<String>,
    pub results: Vec<String>,
}

#[derive(Clone, Debug)]
pub struct ExpectedAbi {
    pub abi_version: String,
    pub profile: String,
    pub exports: Vec<ExpectedExport>,
    pub core_memory_names: Vec<String>,
    pub core_functions: Vec<ExpectedCoreFunction>,
    pub legacy_names: Vec<String>,
}

impl ExpectedAbi {
    pub fn parse(value: &Value) -> Result<ExpectedAbi, String> {
        let obj = value
            .as_object()
            .ok_or_else(|| "expected ABI must be a JSON object".to_string())?;
        let string = |name: &str| -> Result<String, String> {
            obj.get(name)
                .and_then(Value::as_str)
                .map(str::to_string)
                .ok_or_else(|| format!("expected ABI field {name} is missing or not a string"))
        };
        if string("schema_version")? != "w6-expected-abi-v1" {
            return Err(
                "expected ABI schema_version must be exactly w6-expected-abi-v1".to_string(),
            );
        }
        for required in ["package", "world", "contract_wit_path", "string_encoding"] {
            string(required)?;
        }
        if obj
            .get("imports")
            .and_then(Value::as_array)
            .is_none_or(|imports| !imports.is_empty())
        {
            return Err("expected ABI imports must be present and empty".to_string());
        }
        let export_values = obj
            .get("exports")
            .and_then(Value::as_array)
            .ok_or_else(|| "expected ABI exports array is missing".to_string())?;
        if export_values.len() != 1 {
            return Err(
                "expected ABI exports must contain exactly the sole step export".to_string(),
            );
        }
        let mut exports = Vec::new();
        for export in export_values {
            let export_obj = export
                .as_object()
                .ok_or_else(|| "expected ABI export must be an object".to_string())?;
            let required_string = |name: &str| -> Result<String, String> {
                export_obj
                    .get(name)
                    .and_then(Value::as_str)
                    .map(str::to_string)
                    .ok_or_else(|| {
                        format!("expected ABI export field {name} is missing or not a string")
                    })
            };
            let name = required_string("name")?;
            let kind = required_string("kind")?;
            if kind != "component-func" {
                return Err("expected ABI export kind must be component-func".to_string());
            }
            let async_ = export_obj
                .get("async")
                .and_then(Value::as_bool)
                .ok_or_else(|| {
                    "expected ABI export field async is missing or not a bool".to_string()
                })?;
            let param_values = export_obj
                .get("params")
                .and_then(Value::as_array)
                .ok_or_else(|| "expected ABI export params array is missing".to_string())?;
            let mut params = Vec::new();
            for item in param_values {
                params.push(ExpectedParam {
                    name: item
                        .get("name")
                        .and_then(Value::as_str)
                        .ok_or_else(|| "expected ABI param missing name".to_string())?
                        .to_string(),
                    ty: item
                        .get("type")
                        .and_then(Value::as_str)
                        .ok_or_else(|| "expected ABI param missing type".to_string())?
                        .to_string(),
                });
            }
            let result_values = export_obj
                .get("results")
                .and_then(Value::as_array)
                .ok_or_else(|| "expected ABI export results array is missing".to_string())?;
            let mut results = Vec::new();
            for item in result_values {
                results.push(
                    item.get("type")
                        .and_then(Value::as_str)
                        .ok_or_else(|| "expected ABI result missing type".to_string())?
                        .to_string(),
                );
            }
            exports.push(ExpectedExport {
                name,
                kind,
                async_,
                params,
                results,
            });
        }
        let core = obj
            .get("core_exports")
            .and_then(Value::as_object)
            .ok_or_else(|| "expected ABI core_exports object is missing".to_string())?;
        let memory_values = core
            .get("memory")
            .and_then(Value::as_array)
            .ok_or_else(|| "expected ABI core_exports.memory array is missing".to_string())?;
        if memory_values.is_empty() {
            return Err("expected ABI core_exports.memory must not be empty".to_string());
        }
        let mut core_memory_names = Vec::new();
        for item in memory_values {
            core_memory_names.push(
                item.get("name")
                    .and_then(Value::as_str)
                    .ok_or_else(|| "expected ABI core memory missing name".to_string())?
                    .to_string(),
            );
        }
        let function_values = core
            .get("functions")
            .and_then(Value::as_array)
            .ok_or_else(|| "expected ABI core_exports.functions array is missing".to_string())?;
        if function_values.len() != 4 {
            return Err(
                "expected ABI core_exports.functions must contain exactly four canonical functions"
                    .to_string(),
            );
        }
        let mut core_functions = Vec::new();
        for item in function_values {
            let strings_array = |name: &str| -> Result<Vec<String>, String> {
                let values = item
                    .get(name)
                    .and_then(Value::as_array)
                    .ok_or_else(|| format!("expected ABI core function missing {name} array"))?;
                values
                    .iter()
                    .map(|v| {
                        v.as_str().map(str::to_string).ok_or_else(|| {
                            format!("expected ABI core function {name} contains non-string")
                        })
                    })
                    .collect()
            };
            core_functions.push(ExpectedCoreFunction {
                name: item
                    .get("name")
                    .and_then(Value::as_str)
                    .ok_or_else(|| "expected ABI core function missing name".to_string())?
                    .to_string(),
                params: strings_array("params")?,
                results: strings_array("results")?,
            });
        }
        let legacy_values = core
            .get("legacy_names")
            .and_then(Value::as_array)
            .ok_or_else(|| "expected ABI core_exports.legacy_names array is missing".to_string())?;
        if legacy_values.is_empty() {
            return Err("expected ABI core_exports.legacy_names must not be empty".to_string());
        }
        let mut legacy_names = Vec::new();
        for item in legacy_values {
            legacy_names.push(
                item.as_str()
                    .ok_or_else(|| "expected ABI legacy_names contains non-string".to_string())?
                    .to_string(),
            );
        }
        Ok(ExpectedAbi {
            abi_version: string("abi_version")?,
            profile: string("profile")?,
            exports,
            core_memory_names,
            core_functions,
            legacy_names,
        })
    }

    pub fn primary_export(&self) -> Option<&ExpectedExport> {
        self.exports.first()
    }
}

#[derive(Clone, Debug)]
pub struct SurfaceFailure {
    pub class: &'static str,
    pub legacy_w2_shape: bool,
    pub detail: String,
}

pub fn validate_component_surface(
    component: &Component,
    engine: &Engine,
    expected: &ExpectedAbi,
) -> Result<Vec<String>, SurfaceFailure> {
    let ty = component.component_type();
    if ty.imports(engine).len() != 0 {
        return Err(SurfaceFailure {
            class: "nonzero_imports",
            legacy_w2_shape: false,
            detail: format!("component has {} imports", ty.imports(engine).len()),
        });
    }
    let exports: Vec<(String, ComponentItem)> = ty
        .exports(engine)
        .map(|(name, item)| (name.to_string(), item))
        .collect();
    let Some(expected_export) = expected.primary_export() else {
        return Err(SurfaceFailure {
            class: "missing_step_export",
            legacy_w2_shape: false,
            detail: "expected ABI has no exports".into(),
        });
    };
    let position = exports
        .iter()
        .position(|(name, _)| name == &expected_export.name);
    if position.is_none() {
        return Err(SurfaceFailure {
            class: "missing_step_export",
            legacy_w2_shape: false,
            detail: format!("export {} is missing", expected_export.name),
        });
    }
    for (name, _) in &exports {
        if !expected
            .exports
            .iter()
            .any(|candidate| &candidate.name == name)
        {
            if name == "invoke" || name == "query" {
                return Err(SurfaceFailure {
                    class: "unexpected_export_set",
                    legacy_w2_shape: false,
                    detail: format!("recognized future export {name} is outside W6 closed set"),
                });
            }
            return Err(SurfaceFailure {
                class: "unknown_export",
                legacy_w2_shape: false,
                detail: format!("unknown component export {name}"),
            });
        }
    }
    let (_, item) = &exports[position.expect("checked above")];
    let ComponentItem::ComponentFunc(func) = item else {
        return Err(SurfaceFailure {
            class: "step_not_func",
            legacy_w2_shape: false,
            detail: "step export is not a component function".into(),
        });
    };
    if func.async_() || func.async_() != expected_export.async_ {
        return Err(SurfaceFailure {
            class: "step_async",
            legacy_w2_shape: false,
            detail: format!(
                "actual_async={} expected_async={}",
                func.async_(),
                expected_export.async_
            ),
        });
    }
    let params: Vec<(String, Type)> = func
        .params()
        .map(|(name, ty)| (name.to_string(), ty))
        .collect();
    if params.len() != expected_export.params.len() {
        return Err(SurfaceFailure {
            class: "param_count",
            legacy_w2_shape: false,
            detail: format!(
                "actual={} expected={}",
                params.len(),
                expected_export.params.len()
            ),
        });
    }
    for (index, ((actual_name, actual_ty), expected_param)) in
        params.iter().zip(&expected_export.params).enumerate()
    {
        if actual_name != &expected_param.name {
            return Err(SurfaceFailure {
                class: "param_name",
                legacy_w2_shape: false,
                detail: format!(
                    "param {index}: actual={actual_name} expected={}",
                    expected_param.name
                ),
            });
        }
        if Ty::from_wasmtime(actual_ty) != Ty::parse(&expected_param.ty) {
            return Err(SurfaceFailure {
                class: "param_type",
                legacy_w2_shape: false,
                detail: format!("param {index} type mismatch"),
            });
        }
    }
    let results: Vec<Type> = func.results().collect();
    if results.len() != expected_export.results.len() {
        return Err(SurfaceFailure {
            class: "result_count",
            legacy_w2_shape: false,
            detail: format!(
                "actual={} expected={}",
                results.len(),
                expected_export.results.len()
            ),
        });
    }
    if let (Some(actual), Some(expected_text)) = (results.first(), expected_export.results.first())
    {
        let actual_ty = Ty::from_wasmtime(actual);
        let expected_ty = Ty::parse(expected_text);
        let legacy_w2_shape = matches!(actual_ty, Ty::List(ref inner) if **inner == Ty::U8)
            || matches!(expected_ty, Ty::List(ref inner) if **inner == Ty::U8);
        let (
            Ty::Result {
                ok: actual_ok,
                err: actual_err,
            },
            Ty::Result {
                ok: expected_ok,
                err: expected_err,
            },
        ) = (&actual_ty, &expected_ty)
        else {
            return Err(SurfaceFailure {
                class: "result_shape",
                legacy_w2_shape,
                detail: "result is not a result<T,E> shape".into(),
            });
        };
        if actual_ok != expected_ok {
            return Err(SurfaceFailure {
                class: "result_ok_type",
                legacy_w2_shape: false,
                detail: "result ok type mismatch".into(),
            });
        }
        if actual_err != expected_err {
            return Err(SurfaceFailure {
                class: "result_err_type",
                legacy_w2_shape: false,
                detail: "result err type mismatch".into(),
            });
        }
    }
    Ok(exports.into_iter().map(|(name, _)| name).collect())
}

#[cfg(test)]
mod tests {
    use super::Ty;

    #[test]
    fn closed_ty_parser_handles_result_and_lists() {
        assert_eq!(Ty::parse("list<u8>"), Ty::List(Box::new(Ty::U8)));
        assert_eq!(
            Ty::parse("result<list<u8>,string>"),
            Ty::Result {
                ok: Some(Box::new(Ty::List(Box::new(Ty::U8)))),
                err: Some(Box::new(Ty::String))
            }
        );
        assert_eq!(Ty::parse("list<s8>"), Ty::List(Box::new(Ty::S8)));
    }
}
