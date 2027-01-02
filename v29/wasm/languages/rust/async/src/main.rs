//! Deterministic canonical JSON vector catalog emitter for G9-2 formal gate.
//!
//! Output is byte-deterministic across builds: all object keys are sorted and
//! every expected byte sequence/hash is computed by `g9_rust_async_reference`.

use g9_rust_async_reference as r;

enum J {
    Bool(bool),
    Int(i64),
    Str(String),
    Arr(Vec<J>),
    Obj(Vec<(String, J)>),
}

impl J {
    fn str(s: &str) -> J {
        J::Str(s.to_string())
    }

    fn render(&self, out: &mut String) {
        match self {
            J::Bool(b) => out.push_str(if *b { "true" } else { "false" }),
            J::Int(n) => out.push_str(&n.to_string()),
            J::Str(s) => {
                out.push('"');
                for c in s.chars() {
                    match c {
                        '"' => out.push_str("\\\""),
                        '\\' => out.push_str("\\\\"),
                        _ => out.push(c),
                    }
                }
                out.push('"');
            }
            J::Arr(items) => {
                out.push('[');
                for (i, it) in items.iter().enumerate() {
                    if i > 0 {
                        out.push(',');
                    }
                    it.render(out);
                }
                out.push(']');
            }
            J::Obj(fields) => {
                let mut sorted: Vec<&(String, J)> = fields.iter().collect();
                sorted.sort_by(|a, b| a.0.cmp(&b.0));
                out.push('{');
                for (i, (k, v)) in sorted.iter().enumerate() {
                    if i > 0 {
                        out.push(',');
                    }
                    J::Str(k.clone()).render(out);
                    out.push(':');
                    v.render(out);
                }
                out.push('}');
            }
        }
    }
}

fn obj(pairs: Vec<(&str, J)>) -> J {
    J::Obj(pairs.into_iter().map(|(k, v)| (k.to_string(), v)).collect())
}

fn vec_case(id: &str, title: &str, expect: Vec<(&str, J)>) -> J {
    obj(vec![
        ("id", J::str(id)),
        ("title", J::str(title)),
        ("expect", obj(expect)),
    ])
}

fn main() {
    let hex = |b: &[u8]| J::str(&r::hex_lower(b));
    let s = |b: &str| J::str(b);
    let n = |v: u64| J::Int(v as i64);

    let vectors = vec![
        vec_case("A01", "real async init/root/child entry and outermost cooperative yield", vec![
            ("yield_input_hex", hex(&[4u8])),
            ("yield_expected_status", n(0)),
            ("yield_expected_payload_hex", hex(&[4u8])),
            ("yield_min_polls", n(2)),
            ("child_input_hex", hex(&r::child_invoke_input())),
            ("child_expected_status", n(r::expected_child_step_reply().0 as u64)),
            ("child_expected_payload_hex", hex(&r::expected_child_step_reply().1)),
            ("child_max_depth", n(MAX_DEPTH)),
        ]),
        vec_case("A02", "real invoke and query, RLS, suspend safety and wrong target negatives", vec![
            ("invoke_expected_payload_hex", hex(&r::expected_child_step_reply().1)),
            ("query_input_hex", hex(&r::child_query_input())),
            ("query_expected_payload_hex", hex(&r::expected_child_query_reply().1)),
            ("wrong_handle_sqlstate", s("55000")),
            ("unadmitted_sqlstate", s("55000")),
            ("plain_role_sqlstate", s("42501")),
        ]),
        vec_case("A03", "real future single resolve/consume, zero-wake, empty/self-wake bounds and duplicate completion", vec![
            ("future_input_u32", n(r::expected_future_value() as u64)),
            ("future_expected_u32", n(r::expected_future_consumed() as u64)),
            ("future_expected_wire_hex", hex(&r::expected_future_wire())),
            ("quiescent_status_nonzero", J::Bool(true)),
            ("quiescent_reason_hex", hex(&r::quiescent_reason())),
            ("quiescent_max_polls", n(10)),
            ("cancel_sqlstate", s("57014")),
            ("empty_wake_status_nonzero", J::Bool(true)),
            ("empty_wake_reason_hex", hex(&r::quiescent_reason())),
            ("empty_wake_max_polls", n(4)),
            ("self_wake_count", n(r::SELF_WAKE_COUNT as u64)),
            ("self_wake_min_retries", n(r::SELF_WAKE_COUNT as u64)),
            ("self_wake_max_polls", n(16)),
            ("self_wake_reason_hex", hex(&r::quiescent_reason())),
        ]),
        vec_case("A04", "real stream multi-chunk with paced backpressure, varying read grain and EOF", vec![
            ("chunk_count", n(r::stream_chunks().len() as u64)),
            ("expected_stream_hex", hex(&r::expected_stream_bytes())),
            ("expected_stream_sha256", s(&r::sha256_hex(&r::expected_stream_bytes()))),
            ("grains", J::Arr(r::stream_grains().into_iter().map(|g| n(g as u64)).collect())),
            ("min_outer_polls", n(10)),
            ("invalid_grain_sqlstate", s("22023")),
            ("early_close_chunk_count", n(r::EARLY_CLOSE_CHUNK_COUNT as u64)),
            ("early_close_expected_payload_hex", hex(&r::expected_early_close_bytes())),
            ("early_close_expected_sha256", s(&r::sha256_hex(&r::expected_early_close_bytes()))),
        ]),
        vec_case("A05", "root/child pause and peer cancel, SPI lock local timeout and marker observation", vec![
            ("peer_cancel_sqlstate", s("57014")),
            ("peer_cancel_flag", J::Bool(true)),
            ("local_timeout_sqlstate", s("57014")),
            ("collision_sqlstate", s("55P03")),
            ("single_backend_isolation", J::Bool(true)),
        ]),
        vec_case("A06", "producer Pending to consumer progress across outer turns, capacity and call limits", vec![
            ("stream_chunks_delivered", n(r::stream_chunks().len() as u64)),
            ("min_outer_retries", n(10)),
            ("max_child_calls", n(r::MAX_CHILD_CALLS as u64)),
            ("max_child_depth", n(r::MAX_CHILD_DEPTH as u64)),
            ("trace_magic_hex", hex(r::STREAM_TRACE_MAGIC)),
            ("trace_expected_chunks", n(r::stream_chunks().len() as u64)),
            ("trace_expected_eof", n(1)),
            ("trace_expected_bytes", n(r::expected_stream_bytes().len() as u64)),
            ("trace_min_produce_calls", n(5)),
            ("trace_min_capacity_samples", n(5)),
            ("trace_requires_pending_polls", J::Bool(true)),
            ("trace_requires_over_capacity_for_grain_one", J::Bool(true)),
        ]),
        vec_case("A07", "typed error, PG ERROR 22012, local timeout and cleanup secondary error isolation", vec![
            ("child_typed_error_status", n(r::expected_child_typed_error().0 as u64)),
            ("child_typed_error_hex", hex(&r::expected_child_typed_error().1)),
            ("pg_error_sqlstate", s("22012")),
            ("child_pg_error_sqlstate", s("22012")),
            ("timeout_sqlstate", s("57014")),
            ("secondary_error_post_sameserver_alive", J::Bool(true)),
        ]),
        vec_case("A08", "parent/child fuel counted once with failure non-refund and root deadline bound", vec![
            ("child_fuel_slice", n(r::CHILD_FUEL_SLICE)),
            ("failure_min_nonrefund_delta", n(15_000_000)),
            ("success_max_deduction_delta", n(5_000_000)),
            ("root_budget_ms", n(r::ROOT_BUDGET_MS)),
        ]),
        vec_case("A09", "fresh Store per frame and no stale pin/edge/query handle reuse", vec![
            ("closed_pin_reopen_sqlstate", s("55000")),
            ("closed_edge_reuse_sqlstate", s("55000")),
            ("rollback_generation_sqlstate", s("55000")),
            ("cross_connection_read_blocked_sqlstate", s("42501")),
        ]),
        vec_case("A10", "resource net-zero locks/snapshots/tasks and persistence whitelist", vec![
            ("residual_advisory_locks", n(0)),
            ("residual_relation_locks", n(0)),
            ("cross_backend_diag_isolated", J::Bool(true)),
            ("audit_only_on_committed_sql", J::Bool(true)),
        ]),
        vec_case("B06", "parent/child PID, xid and root attempt identity with cross-connection revocations", vec![
            ("v2_payload_hex", hex(&r::expected_child_step_reply().1)),
            ("v1_payload_hex", hex(&r::expected_v1_invoke_echo().1)),
            ("revoke_child_sqlstate", s("55000")),
            ("revoke_parent_sqlstate", s("55000")),
            ("zero_durable_delta", J::Bool(true)),
        ]),
    ];

    let catalog = obj(vec![
        ("schema", s("v29-g9-async-vectors-v1")),
        ("contract_id", s(r::CONTRACT_ID)),
        ("admission_profile_id", s(r::ADMISSION_PROFILE_ID)),
        ("child_profile_id", s(r::CHILD_PROFILE_ID)),
        ("child_profile_digest", s(r::PROFILE_DIGEST)),
        ("op_registry_digest", s(r::OP_REGISTRY_DIGEST)),
        ("wit_sha256", s(r::WIT_SHA256)),
        ("component_a_sha256", s(r::COMPONENT_A_SHA256)),
        ("component_b_sha256", s(r::COMPONENT_B_SHA256)),
        ("scope", s("G9-2 formal A01-A10 and B06 qualification vectors on default-closed executor; not G9-S1 full product PASS")),
        ("limits", obj(vec![
            ("child_fuel_slice", n(r::CHILD_FUEL_SLICE)),
            ("handle_max", n(r::HANDLE_MAX)),
            ("max_child_calls", n(r::MAX_CHILD_CALLS as u64)),
            ("max_child_depth", n(r::MAX_CHILD_DEPTH as u64)),
            ("payload_bytes", n(r::PAYLOAD_LIMIT as u64)),
            ("root_budget_ms", n(r::ROOT_BUDGET_MS)),
        ])),
        ("vectors", J::Arr(vectors)),
    ]);

    let mut out = String::new();
    catalog.render(&mut out);
    out.push('\n');
    print!("{}", out);
}

const MAX_DEPTH: u64 = 2;
