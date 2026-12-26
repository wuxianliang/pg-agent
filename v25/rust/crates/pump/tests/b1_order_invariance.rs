//! PRIVATE UNCOMPILED hooks draft. Exact method names must be rebased on stable A4.
use pg_agent_pump::canonical::{CompactValue, PythonPolicy, PythonValue};
fn keys(v: &PythonValue, input: bool) -> Vec<Vec<u32>> {
    if input {
        v.view()
            .object_items_in_input_order()
            .unwrap()
            .map(|(k, _)| k.to_vec())
            .collect()
    } else {
        v.view()
            .object_items()
            .unwrap()
            .map(|(k, _)| k.to_vec())
            .collect()
    }
}
#[test]
#[ignore = "stable A4+subtree hooks, full A2/PGNUM/A3/A4 regression still REQUIRED"]
fn b1_input_order_is_separate_from_codec_projection() {
    let policy = PythonPolicy::checked(4300, None).unwrap();
    let first = PythonValue::parse(br#"{"b":1,"a":{"z":0,"y":2},"b":3}"#, policy).unwrap();
    let reordered = PythonValue::parse(br#"{"a":{"y":2,"z":0},"b":3}"#, policy).unwrap();
    assert_eq!(keys(&first, true), vec![vec![98], vec![97]]);
    assert_eq!(keys(&first, false), vec![vec![97], vec![98]]);
    assert_eq!(first.view().member("b").unwrap().number(), Some("3"));
    assert_eq!(
        first.canonical_bytes().unwrap(),
        reordered.canonical_bytes().unwrap()
    );
    assert_eq!(
        first.legacy_pg_bytes().unwrap(),
        reordered.legacy_pg_bytes().unwrap()
    );
    let cloned = first.clone();
    assert_eq!(keys(&cloned, true), keys(&first, true));
    let a = first.member("a").unwrap();
    assert_eq!(keys(&a, true), vec![vec![122], vec![121]]);
    let sub = first.subtree(first.view().member("a").unwrap()).unwrap();
    assert_eq!(keys(&sub, true), keys(&a, true));
    assert_eq!(
        sub.view()
            .compact_value()
            .unwrap()
            .canonical_bytes()
            .unwrap(),
        br#"{"y":2,"z":0}"#
    );
    assert!(CompactValue::parse(br#"{"b":1,"b":3}"#).is_err());
}
