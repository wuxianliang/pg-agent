//! Direct public Rust calls, independent of the stream driver's graph checks.
use pg_agent_pump::canonical::{PythonPolicy, PythonValue};
use pg_agent_pump::schema::Value;

#[test]
fn b1_public_text_and_key_codepoint_domain() {
    for invalid in [0x110000, u32::MAX] {
        assert_eq!(
            PythonValue::from_text(vec![invalid]).unwrap_err().reason,
            "invalid_codepoint"
        );
        assert_eq!(
            PythonValue::object(vec![(vec![invalid], PythonValue::null())])
                .unwrap_err()
                .reason,
            "invalid_codepoint"
        );
        let failure = Value::text(vec![invalid]).unwrap_err();
        assert_eq!(failure.class, "ValueError");
        assert_eq!(failure.reason, Some("invalid_codepoint"));
        assert_eq!(failure.stage, "builder.codepoint");
    }
    for valid in [0, 0xd7ff, 0xd800, 0xdfff, 0xe000, 0x10ffff] {
        let value = PythonValue::from_text(vec![valid]).unwrap();
        assert_eq!(value.view().codepoints(), Some([valid].as_slice()));
        assert!(Value::text(vec![valid]).is_ok());
        let keyed = PythonValue::object(vec![(vec![valid], PythonValue::null())]).unwrap();
        if (0xd800..=0xdfff).contains(&valid) {
            assert_eq!(
                value.view().compact_value().unwrap_err().reason,
                "lone_surrogate"
            );
            assert_eq!(
                keyed.view().compact_value().unwrap_err().reason,
                "lone_surrogate"
            );
        }
    }
}

#[test]
fn b1_subtree_rejects_foreign_arena_even_at_same_index() {
    let left = PythonValue::parse(br#"{"a":1}"#, PythonPolicy::default()).unwrap();
    let right = left.clone();
    assert!(left.subtree(right.view()).is_none());
    let child = left.subtree(left.view().member("a").unwrap()).unwrap();
    drop(left);
    assert_eq!(child.canonical_bytes().unwrap(), b"1");
}

#[test]
fn b1_builder_failure_leaves_existing_values_unchanged() {
    let original = PythonValue::from_text(vec![0xd800]).unwrap();
    let before = original.clone();
    assert!(PythonValue::object(vec![(vec![0x110000], original.clone())]).is_err());
    assert_eq!(original, before);
}
#[test]
fn b1_review_direct_python_domain_and_exact_type() {
    use pg_agent_pump::{
        schema::{Node, Value},
        tool_results,
    };
    for token in [
        "9007199254740992",
        "-9007199254740992",
        "1.0",
        "-0.0",
        "1e3",
    ] {
        let direct = Value::from_nodes(vec![Node::Number(token.to_owned())], 0).unwrap();
        let parsed = Value::parse_python(
            token.as_bytes(),
            pg_agent_pump::canonical::PythonPolicy::checked(4300, None).unwrap(),
        )
        .unwrap();
        assert_eq!(
            direct.legacy_pg_bytes().unwrap(),
            parsed.legacy_pg_bytes().unwrap()
        );
        assert!(direct.view().j_bytes().is_err());
    }
    let tuple = Value::tuple(vec![Value::integer(1)]).unwrap();
    assert_eq!(tuple.legacy_pg_bytes().unwrap(), b"[1]");
    assert_eq!(
        tuple.view().j_bytes().unwrap_err().reason,
        Some("unsupported_json_value")
    );
    let surrogate = Value::text(vec![0xd800]).unwrap();
    assert_eq!(
        surrogate.legacy_pg_bytes().unwrap_err().class,
        "UnicodeEncodeError"
    );
    assert_eq!(
        surrogate.view().j_bytes().unwrap_err().reason,
        Some("lone_surrogate")
    );
    for exact in [false, true] {
        let block = Value::from_nodes(
            vec![
                Node::Object {
                    exact,
                    members: vec![
                        (Some(vec![116, 121, 112, 101]), 1),
                        (Some(vec![116, 101, 120, 116]), 2),
                    ],
                },
                Node::Text(vec![116, 101, 120, 116]),
                Node::Text(vec![111, 107]),
            ],
            0,
        )
        .unwrap();
        let content = Value::list(vec![block]).unwrap();
        assert_eq!(tool_results::assert_content(content.view()).is_ok(), exact);
        assert_eq!(
            tool_results::success_output(Value::null().view(), content.view(), None).is_ok(),
            exact
        );
    }
    let usage = Value::object(vec![("wall_ms", Value::integer(-1))]).unwrap();
    let failure = tool_results::assert_usage(usage.view()).unwrap_err();
    assert_eq!(
        (failure.class, failure.reason, failure.stage),
        ("ToolResultError", Some("invalid_outcome"), "results")
    );
}
