//! Supplemental private hook cases. NOT compiled/executed in rebase preparation.
//! Future exact B1 closure must select this file explicitly; does not replace any original case.
use pg_agent_pump::canonical::{CompactValue, PythonPolicy, PythonValue};
fn points(s: &str) -> Vec<u32> {
    s.chars().map(u32::from).collect()
}
fn j(value: &PythonValue) -> Vec<u8> {
    value
        .view()
        .compact_value()
        .unwrap()
        .canonical_bytes()
        .unwrap()
}
#[test]
fn b1_hook_move_strict_document_without_reparse() {
    let source = CompactValue::parse(br#"{"z":2,"a":1}"#).unwrap();
    let original = source.canonical_bytes().unwrap();
    let value = source.into_python();
    assert_eq!(j(&value), original);
}
#[test]
fn b1_hook_selected_subtree_owns_after_parent_release() {
    let parent = PythonValue::parse(
        br#"{"z":{"b":[1,2],"a":true},"keep":0}"#,
        PythonPolicy::default(),
    )
    .unwrap();
    let view = parent.view().member("z").unwrap();
    let child = parent.subtree(view).unwrap();
    drop(parent);
    assert_eq!(j(&child), br#"{"a":true,"b":[1,2]}"#);
    assert!(child.subtree(PythonValue::null().view()).is_none());
}
#[test]
fn b1_hook_python_duplicate_last_value_first_position() {
    let parent = PythonValue::parse(br#"{"z":1,"a":2,"z":3}"#, PythonPolicy::default()).unwrap();
    let keys: Vec<Vec<u32>> = parent
        .view()
        .object_items_in_input_order()
        .unwrap()
        .map(|(key, _)| key.to_vec())
        .collect();
    assert_eq!(keys, vec![points("z"), points("a")]);
    assert_eq!(j(&parent), br#"{"a":2,"z":3}"#);
    assert!(CompactValue::parse(br#"{"z":1,"z":3}"#).is_err());
}
#[test]
fn b1_hook_builder_order_is_separate_from_canonical_projection() {
    let value = PythonValue::object(vec![
        (points("z"), PythonValue::from_integer("1".into()).unwrap()),
        (
            points("a"),
            PythonValue::array(vec![PythonValue::bool(true)]),
        ),
        (
            points("z"),
            PythonValue::from_integer("003".into()).unwrap(),
        ),
    ])
    .unwrap();
    let keys: Vec<Vec<u32>> = value
        .view()
        .object_items_in_input_order()
        .unwrap()
        .map(|(key, _)| key.to_vec())
        .collect();
    assert_eq!(keys, vec![points("z"), points("a")]);
    assert_eq!(j(&value), br#"{"a":[true],"z":3}"#);
}
#[test]
fn b1_hook_wide_python_integer_is_not_automatically_j() {
    let wide = PythonValue::from_integer("9223372036854775808".into()).unwrap();
    assert_eq!(wide.legacy_pg_bytes().unwrap(), b"9223372036854775808");
    assert_eq!(
        wide.view().compact_value().err().unwrap().reason,
        "unsafe_integer"
    );
    assert_eq!(
        PythonValue::from_integer("+1".into()).err().unwrap().reason,
        "invalid_input"
    );
    assert_eq!(j(&PythonValue::from_integer("-000".into()).unwrap()), b"0");
}
#[test]
fn b1_hook_surrogate_and_materialized_float_reject_only_at_j_boundary() {
    let surrogate = PythonValue::from_text(vec![0xd800]).unwrap();
    assert_eq!(
        surrogate.view().compact_value().err().unwrap().reason,
        "lone_surrogate"
    );
    let float = PythonValue::parse(b"1.0", PythonPolicy::default()).unwrap();
    assert_eq!(float.legacy_pg_bytes().unwrap(), b"1.0");
    assert_eq!(
        float.view().compact_value().err().unwrap().reason,
        "non_integer_number"
    );
    let constant = PythonValue::parse(b"NaN", PythonPolicy::default()).unwrap();
    assert_eq!(
        constant.view().compact_value().err().unwrap().reason,
        "non_integer_number"
    );
    assert!(CompactValue::parse(b"NaN").is_err());
}
#[test]
fn b1_hook_safe_int_minimum_reaches_helper_as_ordinary_data() {
    use pg_agent_pump::schema::{Node, Value};
    let value = Value::from_nodes(vec![Node::Number(i64::MIN.to_string())], 0).unwrap();
    assert_eq!(value.view().safe_int(), None);
    assert!(Value::from_nodes(vec![Node::Text(vec![0x110000])], 0).is_err());
}
