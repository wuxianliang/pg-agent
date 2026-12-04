//! PRIVATE DRAFT. Ignored, B1-only stream bridge. No acceptance authority.
//! Future invocation: test binary --ignored --exact b1_contract_stream --nocapture.
//! Only the wrapper uses serde_json::Value; business values enter as original bytes or flat recipes.
use pg_agent_pump::{descriptor, renderers, schema, tool_pages, tool_results};
use schema::{Failure, Node, Result, Value};
use serde_json::{Value as Control, json};
use sha2::{Digest, Sha256};
use std::io::{self, BufRead, Write};
fn protocol() -> Failure {
    Failure::exception("DriverProtocolError", "b1.driver")
}
fn field<'a>(v: &'a Control, k: &str) -> Result<&'a Control> {
    v.get(k).ok_or_else(protocol)
}
fn string<'a>(v: &'a Control, k: &str) -> Result<&'a str> {
    field(v, k)?.as_str().ok_or_else(protocol)
}
fn indices(v: &Control) -> Result<Vec<usize>> {
    v.as_array()
        .ok_or_else(protocol)?
        .iter()
        .map(|v| {
            v.as_u64()
                .and_then(|n| usize::try_from(n).ok())
                .ok_or_else(protocol)
        })
        .collect()
}
fn points(v: &Control) -> Result<Vec<u32>> {
    v.as_array()
        .ok_or_else(protocol)?
        .iter()
        .map(|v| {
            v.as_u64()
                .and_then(|n| u32::try_from(n).ok())
                .filter(|n| *n <= 0x10ffff)
                .ok_or_else(protocol)
        })
        .collect()
}
fn unhex(s: &str) -> Result<Vec<u8>> {
    if !s.len().is_multiple_of(2) {
        return Err(protocol());
    }
    (0..s.len())
        .step_by(2)
        .map(|i| {
            u8::from_str_radix(s.get(i..i + 2).ok_or_else(protocol)?, 16).map_err(|_| protocol())
        })
        .collect()
}
fn hex(b: &[u8]) -> String {
    b.iter().map(|b| format!("{b:02x}")).collect()
}
fn decode(spec: &Control) -> Result<Value> {
    match string(spec, "kind")? {
        "python_bytes" => {
            let raw = unhex(string(spec, "raw_hex")?)?;
            // Materialization reader policy is explicit in each case. No hidden global depth cap.
            let digits = field(spec, "int_max_str_digits")?
                .as_u64()
                .and_then(|n| usize::try_from(n).ok())
                .ok_or_else(protocol)?;
            let max = field(spec, "max_container_depth")?;
            let max = if max.is_null() {
                None
            } else {
                Some(
                    max.as_u64()
                        .and_then(|n| usize::try_from(n).ok())
                        .ok_or_else(protocol)?,
                )
            };
            let p = pg_agent_pump::canonical::PythonPolicy::checked(digits, max)
                .map_err(|_| protocol())?;
            Value::parse_python(&raw, p)
        }
        "j_bytes" => Value::parse_j(&unhex(string(spec, "raw_hex")?)?),
        "direct" => {
            let mut nodes = Vec::new();
            for row in field(spec, "nodes")?.as_array().ok_or_else(protocol)? {
                nodes.push(match string(row, "type")? {
                    "null" => Node::Null,
                    "bool" => Node::Bool(field(row, "value")?.as_bool().ok_or_else(protocol)?),
                    "number" => Node::Number(string(row, "token")?.to_owned()),
                    "text" => Node::Text(points(field(row, "points")?)?),
                    "list" => Node::List(indices(field(row, "items")?)?),
                    "tuple" => Node::Tuple(indices(field(row, "items")?)?),
                    "dict" => {
                        let mut members = Vec::new();
                        for m in field(row, "members")?.as_array().ok_or_else(protocol)? {
                            let key = field(m, "key")?;
                            let key = if key.is_null() {
                                None
                            } else {
                                Some(points(key)?)
                            };
                            let index = field(m, "node")?
                                .as_u64()
                                .and_then(|n| usize::try_from(n).ok())
                                .ok_or_else(protocol)?;
                            members.push((key, index));
                        }
                        Node::Object {
                            members,
                            exact: field(row, "exact")?.as_bool().ok_or_else(protocol)?,
                        }
                    }
                    "opaque" => Node::Opaque,
                    _ => return Err(protocol()),
                });
            }
            let root = field(spec, "root")?
                .as_u64()
                .and_then(|n| usize::try_from(n).ok())
                .ok_or_else(protocol)?;
            Value::from_nodes(nodes, root)
        }
        _ => Err(protocol()),
    }
}
fn input(v: &Control, k: &str) -> Result<Value> {
    decode(field(v, k)?)
}
fn reference(v: &Control) -> Result<renderers::RendererRef> {
    Ok(renderers::RendererRef {
        id: string(v, "id")?.to_owned(),
        version: field(v, "version")?.as_i64().ok_or_else(protocol)?,
        digest: string(v, "digest")?.to_owned(),
    })
}
fn bytes(v: &Value) -> Result<Control> {
    Ok(json!({"j_hex":hex(&v.view().j_bytes()?)}))
}
fn run(request: &Control) -> Result<Control> {
    let op = string(request, "op")?;
    let v = field(request, "input")?;
    match op {
        "descriptor.parse" => bytes(&descriptor::parse_descriptor(&unhex(string(
            v, "raw_hex",
        )?)?)?),
        "descriptor.helper" => {
            let d = input(v, "document")?;
            let h = d.legacy_pg_bytes()?;
            Ok(
                json!({"helper_hex":hex(&h),"helper_size":h.len(),"helper_sha256":hex(Sha256::digest(&h).as_ref())}),
            )
        }
        "descriptor.validate" => {
            let d = input(v, "document")?;
            let provide = field(v, "provide_key")?;
            let provide_owned = if provide.is_null() {
                None
            } else if let Some(text) = provide.as_str() {
                Some(Value::text(schema::cps(text))?)
            } else {
                Some(decode(provide)?)
            };
            let provide = provide_owned.as_ref().map(Value::view);
            let mut registry = renderers::RendererRegistry::builtins();
            if let Some(digest) = v.get("registry_digest").and_then(Control::as_str) {
                fn no_render(_: schema::View<'_>, _: schema::View<'_>) -> Result<(Value, Value)> {
                    Err(protocol())
                }
                let current = registry.by_id("v24.fs.read.text", 1).unwrap().reference();
                registry = renderers::RendererRegistry::new(vec![renderers::Renderer::new(
                    renderers::RendererRef {
                        id: current.id.clone(),
                        version: current.version,
                        digest: digest.to_owned(),
                    },
                    1,
                    no_render,
                )])?;
            }
            let out = descriptor::validate_descriptor(d.view(), provide, &registry)?;
            Ok(
                json!({"j_hex":hex(&out.document().view().j_bytes()?),"helper_hex":hex(&out.document().legacy_pg_bytes()?),"helper_bytes":descriptor::descriptor_pg_bytes(out.document())?,"helper_sha256":hex(Sha256::digest(out.document().legacy_pg_bytes()?).as_ref()),"container_depth":descriptor::descriptor_depth(out.document().view())?}),
            )
        }
        "schema.approve" | "schema.compile" | "schema.instance" | "schema.metrics" => {
            let s = input(v, "schema")?;
            let k = schema::SchemaKind::parse(string(v, "kind")?)?;
            let metrics = if op == "schema.approve" {
                schema::assert_supported(s.view(), k)?
            } else if op == "schema.metrics" {
                schema::schema_metrics(s.view())?
            } else {
                let compiled = schema::CompiledSchema::compile(s.view(), k)?;
                if op == "schema.instance" {
                    let i = input(v, "instance")?;
                    compiled.validate(i.view())?;
                }
                compiled.metrics().clone()
            };
            Ok(
                json!({"metrics":{"depth":metrics.depth,"nodes":metrics.nodes,"max_properties":metrics.max_properties,"max_enum":metrics.max_enum}}),
            )
        }
        "view.safe_int" => {
            let value = input(v, "value")?;
            Ok(json!({"safe":value.view().safe_int()}))
        }
        "renderer.fault" => {
            fn raises_runtime(_: schema::View<'_>, _: schema::View<'_>) -> Result<(Value, Value)> {
                Err(Failure::exception("RuntimeError", "test.fn"))
            }
            fn raises_recursion(
                _: schema::View<'_>,
                _: schema::View<'_>,
            ) -> Result<(Value, Value)> {
                Err(Failure::exception("RecursionError", "test.fn"))
            }
            fn raises_memory(_: schema::View<'_>, _: schema::View<'_>) -> Result<(Value, Value)> {
                Err(Failure::exception("MemoryError", "test.fn"))
            }
            fn raises_contract(_: schema::View<'_>, _: schema::View<'_>) -> Result<(Value, Value)> {
                Err(Failure::stable(
                    "RendererError",
                    "invalid_tool_content",
                    "test.fn",
                ))
            }
            let function = match string(v, "class")? {
                "RecursionError" => {
                    raises_recursion
                        as for<'a, 'b> fn(
                            schema::View<'a>,
                            schema::View<'b>,
                        ) -> Result<(Value, Value)>
                }
                "MemoryError" => raises_memory,
                "RendererError" => raises_contract,
                _ => raises_runtime,
            };
            let reference = renderers::RendererRef {
                id: "v24.fs.test.text".to_owned(),
                version: 1,
                digest: "1".repeat(64),
            };
            let registry = renderers::RendererRegistry::new(vec![renderers::Renderer::new(
                reference.clone(),
                1,
                function,
            )])?;
            let null = Value::null();
            registry.render(&reference, null.view(), null.view())?;
            Ok(json!({}))
        }
        "renderer.render" => {
            let a = input(v, "args")?;
            let value = input(v, "value")?;
            let reference = reference(field(v, "ref")?)?;
            let out = renderers::RendererRegistry::builtins().render(
                &reference,
                a.view(),
                value.view(),
            )?;
            Ok(
                json!({"content_hex":hex(&out.content().view().j_bytes()?),"meta_hex":hex(&out.meta().view().j_bytes()?)}),
            )
        }
        "renderer.digest" => {
            let cases = field(v, "cases")?
                .as_array()
                .ok_or_else(protocol)?
                .iter()
                .map(decode)
                .collect::<Result<Vec<_>>>()?;
            Ok(
                json!({"golden_digest":renderers::golden_digest(&cases)?,"render_digest":renderers::render_digest(string(v,"id")?,field(v,"version")?.as_i64().ok_or_else(protocol)?,field(v,"projection")?.as_i64().ok_or_else(protocol)?,&cases)?}),
            )
        }
        "renderer.validate_result" => {
            let raw = input(v, "result")?;
            let out = renderers::validate_result(raw.view())?;
            Ok(
                json!({"content_hex":hex(&out.content().view().j_bytes()?),"meta_hex":hex(&out.meta().view().j_bytes()?)}),
            )
        }
        "page.validate_non_renderer" => {
            // Explicit gate bridge: every JSON/direct value in this field is not the
            // nominal Python RendererRef class. No attribute lookup or JSON schema
            // interpretation can turn a dict with matching keys into that class.
            let _non_renderer = input(v, "non_renderer")?;
            let a = input(v, "args")?;
            let value = input(v, "value")?;
            tool_pages::validate_page_reference(
                tool_pages::PageReference::NonRenderer,
                a.view(),
                value.view(),
            )?;
            Ok(json!({}))
        }
        "page.validate" => {
            let a = input(v, "args")?;
            let value = input(v, "value")?;
            tool_pages::validate_page(&reference(field(v, "ref")?)?, a.view(), value.view())?;
            Ok(json!({}))
        }
        "results.success"
        | "results.failure"
        | "results.unknown"
        | "results.usage"
        | "results.builtin_meta" => {
            let value = input(v, "value")?;
            match op {
                "results.success" => tool_results::assert_success_output(value.view())?,
                "results.failure" => tool_results::assert_failure_output(value.view())?,
                "results.unknown" => tool_results::assert_unknown_output(value.view())?,
                "results.usage" => tool_results::assert_usage(value.view())?,
                _ => tool_results::assert_builtin_meta(value.view())?,
            }
            Ok(json!({}))
        }
        "results.build_success" => {
            let value = input(v, "value")?;
            let content = input(v, "content")?;
            let meta = v.get("meta").map(decode).transpose()?;
            bytes(&tool_results::success_output(
                value.view(),
                content.view(),
                meta.as_ref().map(Value::view),
            )?)
        }
        "results.build_failure" | "results.build_unknown" => {
            let code = input(v, "code")?;
            let message = input(v, "message")?;
            if op == "results.build_unknown" {
                bytes(&tool_results::unknown_output(code.view(), message.view())?)
            } else {
                let content = input(v, "content")?;
                let meta = v.get("meta").map(decode).transpose()?;
                bytes(&tool_results::failure_output(
                    code.view(),
                    message.view(),
                    content.view(),
                    meta.as_ref().map(Value::view),
                )?)
            }
        }
        "results.dispatch" => {
            let class = input(v, "class")?;
            let result = input(v, "result")?;
            let text = input(v, "model_text")?;
            tool_results::ToolDispatchResult::validate(class.view(), result.view(), text.view())?;
            Ok(json!({}))
        }
        "results.join" => {
            let c = input(v, "content")?;
            Ok(json!({"text_points":tool_results::join_content(c.view())?}))
        }
        "results.frame" => {
            let value = input(v, "value")?;
            Ok(json!({"frame":tool_results::frame_bytes(value.view())?}))
        }
        "results.measure" => {
            let args = input(v, "args")?;
            let value = input(v, "value")?;
            let content = input(v, "content")?;
            let meta = v.get("meta").map(decode).transpose()?;
            let m = tool_results::measure(
                args.view(),
                value.view(),
                content.view(),
                meta.as_ref().map(Value::view),
            )?;
            Ok(
                json!({"args":m.args,"value":m.value,"content":m.content,"meta":m.meta,"frame":m.frame}),
            )
        }
        "results.classify" => {
            let n = input(v, "total")?;
            Ok(json!({"classification":tool_results::classify_frame(n.view())?}))
        }
        _ => Err(protocol()),
    }
}
fn response(request: &Control) -> Control {
    let id = request.get("case_id").and_then(Control::as_str);
    match run(request) {
        Ok(data) => json!({"case_id":id,"ok":true,"data":data}),
        Err(e) => {
            json!({"case_id":id,"ok":false,"failure":{"class":e.class,"reason":e.reason,"stage":e.stage,"path_points":e.path,"rule":e.rule}})
        }
    }
}
#[test]
#[ignore = "PRIVATE B1 DRAFT; requires final source closure, independent build and external guarded harness"]
fn b1_contract_stream() {
    if let (Ok(request), Ok(response_file)) = (
        std::env::var("V25_B1_REQUEST_FILE"),
        std::env::var("V25_B1_RESPONSE_FILE"),
    ) {
        use std::os::unix::fs::OpenOptionsExt;
        let source = std::fs::File::open(request).expect("B1 owned request file");
        let mut sink = std::fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(response_file)
            .expect("B1 exclusive response file");
        let mut total = 0usize;
        for line in io::BufReader::new(source).lines() {
            let line = line.expect("B1 owned input read");
            assert!(line.len() <= 16 * 1024 * 1024, "B1 harness request frame");
            let request: Control = serde_json::from_str(&line).expect("B1 owned protocol JSON");
            let raw = serde_json::to_vec(&response(&request)).expect("B1 response serialization");
            total += raw.len() + 1;
            assert!(
                raw.len() <= 16 * 1024 * 1024 && total <= 512 * 1024 * 1024,
                "B1 harness output budget"
            );
            sink.write_all(&raw).expect("B1 response write");
            sink.write_all(b"\n").expect("B1 response LF");
        }
        sink.sync_all().expect("B1 response sync");
        return;
    }
    let stdin = io::stdin();
    let mut out = io::stdout().lock();
    for line in stdin.lock().lines() {
        let line = line.expect("B1 input read failed");
        let request: Control = serde_json::from_str(&line).expect("B1 protocol JSON invalid");
        let answer = response(&request);
        // Framing prefix isolates libtest diagnostics; harness requires exactly one response per case ID.
        writeln!(
            out,
            "B1_RESPONSE {}",
            serde_json::to_string(&answer).unwrap()
        )
        .expect("B1 output failed");
        out.flush().expect("B1 flush failed");
    }
}
