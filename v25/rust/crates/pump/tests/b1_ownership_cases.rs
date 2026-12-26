//! PRIVATE source cases. Never executed/compiled during source drafting.
use pg_agent_pump::{
    canonical::PythonPolicy,
    descriptor, renderers,
    schema::{self, Node, Value},
};
#[test]
#[ignore = "UNVERIFIED B1 draft; requires formal exact closure and independent offline build"]
fn b1_safe_integer_minimum_is_data() {
    let value = Value::from_nodes(vec![Node::Number(i64::MIN.to_string())], 0).unwrap();
    assert_eq!(value.view().safe_int(), None); // must reach the helper itself, no upper-layer guard
    let s = Value::parse_python(
        br#"{"type":"integer"}"#,
        PythonPolicy::checked(0, None).unwrap(),
    )
    .unwrap();
    let compiled =
        schema::CompiledSchema::compile(s.view(), schema::SchemaKind::OutputSchema).unwrap();
    let failure = compiled.validate(value.view()).unwrap_err();
    assert_eq!(failure.class, "InstanceError");
    assert_eq!(failure.rule, Some("type"));
}
#[test]
#[ignore = "UNVERIFIED B1 draft"]
fn b1_no_default_or_failure_mutation() {
    let source = Value::parse_python(
        br#"{"properties":{"x":{"type":"integer"}},"additionalProperties":false}"#,
        PythonPolicy::checked(0, None).unwrap(),
    )
    .unwrap();
    let before = source.view().j_bytes().unwrap();
    let compiled =
        schema::CompiledSchema::compile(source.view(), schema::SchemaKind::OutputSchema).unwrap();
    let instance = Value::object(Vec::new()).unwrap();
    let instance_before = instance.view().j_bytes().unwrap();
    compiled.validate(instance.view()).unwrap();
    assert_eq!(source.view().j_bytes().unwrap(), before);
    assert_eq!(instance.view().j_bytes().unwrap(), instance_before);
    let bad =
        Value::parse_python(br#"{"x":"bad"}"#, PythonPolicy::checked(0, None).unwrap()).unwrap();
    assert!(compiled.validate(bad.view()).is_err());
    assert_eq!(source.view().j_bytes().unwrap(), before);
    assert_eq!(compiled.source().view().j_bytes().unwrap(), before);
}
#[test]
#[ignore = "UNVERIFIED B1 draft"]
fn b1_renderer_identity_and_function_error_are_separate() {
    let registry = renderers::RendererRegistry::builtins();
    assert_eq!(registry.entries().len(), 4);
    let old = registry.by_id("v24.fs.read.text", 1).unwrap().reference();
    let mut wrong = old.clone();
    wrong.digest = "0".repeat(64);
    assert!(registry.by_id(&wrong.id, wrong.version).is_some());
    assert_eq!(
        registry.lookup(&wrong).err().unwrap().reason,
        Some("renderer_not_approved")
    );
    let null = Value::null();
    assert_eq!(
        registry
            .render(&wrong, null.view(), null.view())
            .unwrap_err()
            .reason,
        Some("renderer_not_approved")
    );
    let invalid = Value::object(Vec::new()).unwrap();
    let before = invalid.view().j_bytes().unwrap();
    assert!(descriptor::validate_descriptor(invalid.view(), None, &registry).is_err());
    assert_eq!(before, invalid.view().j_bytes().unwrap());
}

#[test]
#[ignore = "PRIVATE 03; requires stable A4 hook, exact closure, independent offline build"]
fn b1_descriptor_success_owned_after_caller_drop_and_buffer_mutation() {
    let mut caller = br###"{"tool":{"annotations":{"destructive":false,"idempotent":true,"open_world":false,"read_only":true},"concurrency":"parallel","description":"Read a UTF-8 text file inside the approved workspace. offset is the 1-indexed first line (default 1); limit is the maximum number of lines (default 2000, max 2000). If truncated, continue with next_offset.","key":"read","limits":{"max_args_bytes":16384,"max_content_bytes":41984,"max_meta_bytes":4096,"max_value_bytes":40960,"timeout_ms":5000},"output_schema":{"additionalProperties":false,"properties":{"end_line":{"minimum":0,"type":"integer"},"final_newline":{"type":"boolean"},"next_offset":{"minimum":1,"type":["integer","null"]},"path":{"type":"string"},"start_line":{"minimum":0,"type":"integer"},"text":{"type":"string"},"total_lines":{"minimum":0,"type":"integer"},"truncated":{"type":"boolean"},"truncated_by":{"enum":["lines","bytes",null],"type":["string","null"]}},"required":["path","text","start_line","end_line","total_lines","final_newline","truncated","truncated_by","next_offset"],"type":"object"},"parameters":{"additionalProperties":false,"properties":{"limit":{"maximum":2000,"minimum":1,"type":"integer"},"offset":{"minimum":1,"type":"integer"},"path":{"maxLength":1024,"minLength":1,"type":"string"}},"required":["path"],"type":"object"},"render":{"digest":"ca52198cf6c2edae798f2340ba4f370f658d422fa05f5d529c28510dea0a680c","id":"v24.fs.read.text","version":1},"replay_class":"read_only"},"v":2}"###.to_vec();
    let source = descriptor::parse_descriptor(&caller).unwrap();
    let before = source.view().j_bytes().unwrap();
    let registry = renderers::RendererRegistry::builtins();
    let owned = descriptor::validate_descriptor(source.view(), None, &registry).unwrap();
    assert_eq!(source.view().j_bytes().unwrap(), before);
    assert_eq!(owned.key(), "read");
    assert_eq!(owned.render().id, "v24.fs.read.text");
    assert_eq!(
        descriptor::descriptor_pg_bytes(owned.document()).unwrap(),
        1579
    );
    let saved = owned.document().view().j_bytes().unwrap();
    let parameters = owned.compile_parameters().unwrap();
    let output = owned.compile_output().unwrap();
    caller.fill(b'!');
    drop(caller);
    drop(source);
    drop(owned);
    assert_eq!(parameters.kind(), schema::SchemaKind::Parameters);
    assert_eq!(output.kind(), schema::SchemaKind::OutputSchema);
    let args = Value::parse_python(
        br#"{"path":"a"}"#,
        PythonPolicy::checked(4300, None).unwrap(),
    )
    .unwrap();
    parameters.validate(args.view()).unwrap();
    assert!(!saved.is_empty());
}
#[test]
#[ignore = "PRIVATE 03; not a request-only ownership proof"]
fn b1_compiled_schema_independent_after_buffer_mutation_no_global_cache() {
    let mut caller=br#"{"type":"object","properties":{"x":{"type":"integer","enum":[1]}},"additionalProperties":false}"#.to_vec();
    let first = Value::parse_python(&caller, PythonPolicy::checked(4300, None).unwrap()).unwrap();
    let before = first.view().j_bytes().unwrap();
    let one =
        schema::CompiledSchema::compile(first.view(), schema::SchemaKind::OutputSchema).unwrap();
    let index = caller.iter().rposition(|c| *c == b'1').unwrap();
    caller[index] = b'2';
    let second = Value::parse_python(&caller, PythonPolicy::checked(4300, None).unwrap()).unwrap();
    let two =
        schema::CompiledSchema::compile(second.view(), schema::SchemaKind::OutputSchema).unwrap();
    let second_saved = second.view().j_bytes().unwrap();
    caller.fill(0);
    drop(caller);
    drop(first);
    drop(second);
    assert_eq!(one.source().view().j_bytes().unwrap(), before);
    assert_eq!(two.source().view().j_bytes().unwrap(), second_saved);
    for (n, accepted_one) in [(1, true), (2, false)] {
        let text = format!("{{\"x\":{n}}}");
        let value =
            Value::parse_python(text.as_bytes(), PythonPolicy::checked(4300, None).unwrap())
                .unwrap();
        let saved = value.view().j_bytes().unwrap();
        assert_eq!(one.validate(value.view()).is_ok(), accepted_one);
        assert_eq!(two.validate(value.view()).is_ok(), !accepted_one);
        assert_eq!(value.view().j_bytes().unwrap(), saved);
    }
    let empty = Value::object(Vec::new()).unwrap();
    one.validate(empty.view()).unwrap();
    two.validate(empty.view()).unwrap();
    assert_eq!(empty.view().j_bytes().unwrap(), b"{}");
    drop(two);
    assert_eq!(one.source().view().j_bytes().unwrap(), before);
}
#[test]
#[ignore = "PRIVATE 03; non-RendererRef boundary before args/value"]
fn b1_non_renderer_rejected_before_value_traversal() {
    let cycle = Value::from_nodes(vec![Node::List(vec![0])], 0).unwrap();
    let f = pg_agent_pump::tool_pages::validate_page_reference(
        pg_agent_pump::tool_pages::PageReference::NonRenderer,
        cycle.view(),
        cycle.view(),
    )
    .unwrap_err();
    assert_eq!(f.class, "ToolPageError");
    assert_eq!(f.reason, Some("invalid_tool_output"));
}
