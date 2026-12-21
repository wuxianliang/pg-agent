//! A5 integration evidence for the non-owned round-trip export.
//!
//! `v29_owner_permit_round_trip` takes native `ExecutionRecord`/`CurrentAuth` structs,
//! so no C caller can drive it: this harness builds those structs against the exact
//! same source/toolchain and invokes the real exported entry point.  The ledger
//! callback is an in-memory scripted wire speaker: it answers the exact v1 typed
//! protocol so the lanes can control first/second presentation outcomes precisely.
//! This exercises the exported symbol's validation logic; it is structural evidence
//! and does not replace the SQL-backed owned-entry lanes in the Python harness.

#![cfg(feature = "v29_custody")]

use std::collections::BTreeMap;
use std::sync::Mutex;
use v25_core::strict_json::JsonValue;
use v25_core::types::{
    ArtifactMode, ArtifactRef, CurrentAuth, ExecutionRecord, LeaseObservation, LedgerTimeSample,
    RetryPolicy,
};

static SCRIPT: Mutex<Vec<String>> = Mutex::new(Vec::new());
static RUN_LOCK: Mutex<()> = Mutex::new(());

fn string(value: &str) -> JsonValue { JsonValue::String(value.to_owned()) }

fn object(entries: Vec<(&str, JsonValue)>) -> JsonValue {
    JsonValue::Object(entries.into_iter().map(|(k, v)| (k.to_owned(), v)).collect::<BTreeMap<_, _>>())
}

fn integer_string(value: u64) -> JsonValue { string(&value.to_string()) }

fn json_integer(value: u64) -> JsonValue {
    JsonValue::Integer(i64::try_from(value).expect("fits").try_into().expect("nonnegative"))
}

fn envelope(entries: Vec<(&str, JsonValue)>) -> String {
    let mut fields = vec![
        ("schema", string("v29-exec-owner-port/v1")),
    ];
    fields.extend(entries);
    object(fields).canonical_string()
}

/// Scripted callback: op 20 answers a valid committed claim; op 21 pops the next
/// scripted boundary response.  Everything else is a failure close.
extern "C" fn scripted_ledger(
    op: u32,
    request: *const u8,
    request_len: usize,
    out: *mut u8,
    out_cap: usize,
) -> i64 {
    if out.is_null() {
        return -1;
    }
    let request_bytes = unsafe { std::slice::from_raw_parts(request, request_len) };
    let parsed = v25_core::strict_json::parse_bytes_with_limits(
        request_bytes, v25_core::strict_json::ParseLimits::process_invoke_v1());
    let Ok(JsonValue::Object(request)) = parsed else { return -2 };
    let execution_id = match request.get("execution_id").or_else(|| {
        request.get("record").and_then(|r| {
            if let JsonValue::Object(record) = r { record.get("execution_id") } else { None }
        })
    }) {
        Some(JsonValue::String(value)) => value.clone(),
        _ => return -2,
    };
    let body = if op == 20 {
        // Claim: echo the caller's record digest from the scripted claim facts.  The
        // round trip only needs one valid committed claim; derive the ticket digest
        // from the request's ticket_digest field, which the port already recomputed.
        let ticket = match request.get("ticket_digest") {
            Some(JsonValue::String(value)) => value.clone(),
            _ => return -2,
        };
        let fence = match request.get("auth").and_then(|a| {
            if let JsonValue::Object(auth) = a { auth.get("current_fence") } else { None }
        }) {
            Some(JsonValue::String(value)) => value.clone(),
            _ => return -2,
        };
        envelope(vec![
            ("op", json_integer(20)),
            ("status", string("Committed")),
            ("reason", JsonValue::Null),
            ("facts", object(vec![
                ("execution_id", string(&execution_id)),
                ("attempt", json_integer(1)),
                ("ticket_digest", string(&ticket)),
                ("fence", string(&fence)),
                ("authorization_expiry_ms", integer_string(60000)),
                ("obligation_generation", JsonValue::Null),
            ])),
        ])
    } else if op == 21 {
        let mut script = SCRIPT.lock().expect("script lock");
        if script.is_empty() {
            return -2;
        }
        let template = script.remove(0);
        // Template tokens: EXEC, TICKET, FENCE are substituted from the request.
        let fence = match request.get("fence") {
            Some(JsonValue::String(value)) => value.clone(),
            _ => String::new(),
        };
        template
            .replace("EXEC", &execution_id)
            .replace("TICKET", &digest_or_request(&request))
            .replace("FENCE", &fence)
    } else {
        return -2;
    };
    let bytes = body.as_bytes();
    if bytes.len() + 1 > out_cap {
        return -1;
    }
    unsafe {
        std::ptr::copy_nonoverlapping(bytes.as_ptr(), out, bytes.len());
        *out.add(bytes.len()) = 0;
    }
    bytes.len() as i64
}

fn digest_or_request(request: &v25_core::strict_json::JsonObject) -> String {
    match request.get("ticket_digest") {
        Some(JsonValue::String(value)) => value.clone(),
        _ => String::new(),
    }
}

fn boundary_reply(status: &str, committed_at: u64) -> String {
    envelope(vec![
        ("op", json_integer(21)),
        ("status", string(status)),
        ("reason", JsonValue::Null),
        ("facts", object(vec![
            ("boundary_id", string("bnd-integration-1")),
            ("execution_id", string("EXEC")),
            ("attempt", json_integer(1)),
            ("ticket_digest", string("TICKET")),
            ("fence", string("FENCE")),
            ("committed_at_ms", integer_string(committed_at)),
            ("authorization_expiry_ms", integer_string(60000)),
            ("obligation_generation", JsonValue::Null),
        ])),
    ])
}

fn conflict_reply() -> String {
    envelope(vec![
        ("op", json_integer(21)),
        ("status", string("Conflict")),
        ("reason", string("missing_intent")),
        ("facts", object(vec![])),
    ])
}

fn fixture() -> (ExecutionRecord, CurrentAuth) {
    let artifact = ArtifactRef::new("a".repeat(64), ArtifactMode::Script, "b".repeat(64),
                                    "no-approval", "c".repeat(64)).expect("artifact");
    let empty = JsonValue::Object(BTreeMap::new());
    let record = ExecutionRecord::new("exec-integration", 1, "idem-integration", "fence-integration",
                                      "owner-1", artifact, "d".repeat(64), empty.clone(), empty,
                                      RetryPolicy::v1()).expect("record");
    let auth = CurrentAuth {
        owner: "owner-1".to_string(),
        current_fence: "fence-integration".to_string(),
        lease: LeaseObservation {
            lease_until_ms: 1 << 62,
            sample: LedgerTimeSample {
                ledger_time_upper_bound_ms: 0,
                captured_at_mono_ms: 0,
                rtt_upper_bound_ms: None,
                valid_until_mono_ms: 1 << 62,
            },
        },
    };
    (record, auth)
}

fn run_round_trip(script: Vec<String>) -> (i64, Vec<u8>) {
    // The script is process-global state; serialize whole lanes so concurrent test
    // threads cannot interleave pops.
    let _run = RUN_LOCK.lock().expect("run lock");
    *SCRIPT.lock().expect("script lock") = script;
    let (mut record, mut auth) = fixture();
    let mut out = vec![0u8; 4096];
    let code = unsafe {
        v29_exec_native::v29_owner_permit_round_trip(
            scripted_ledger,
            &mut record as *mut ExecutionRecord,
            &mut auth as *mut CurrentAuth,
            out.as_mut_ptr(),
            out.len(),
        )
    };
    (code, out)
}

fn lane_line(case: &str, code: i64, out: &[u8]) {
    let id_written = out.starts_with(b"bnd-integration-1\0") || out == b"bnd-integration-1";
    println!("nonowned_lane|case={case}|code={code}|id_written={id_written}");
}

#[test]
fn good_commit_exact_replay_exports_four_with_id() {
    let (code, out) = run_round_trip(vec![boundary_reply("Committed", 100), boundary_reply("Replay", 100)]);
    lane_line("positive", code, &out);
    assert_eq!(code, 4, "good commit plus exact replay must export 4");
    let written = String::from_utf8_lossy(&out);
    assert!(written.starts_with("bnd-integration-1"), "original id written: {written}");
}

#[test]
fn altered_second_replay_fails_closed_without_id() {
    // Same id and valid in-range committed_at, but not the original value.
    let (code, out) = run_round_trip(vec![boundary_reply("Committed", 100), boundary_reply("Replay", 101)]);
    lane_line("altered_second", code, &out);
    assert_eq!(code, 3, "contradictory second replay must export 3, saw {code}");
    assert_eq!(c_string_prefix(&out), "boundary_response_unvalidated", "contradiction exports its diagnostic, not an id");
}

#[test]
fn negative_second_callback_exports_three() {
    let (code, out) = run_round_trip(vec![boundary_reply("Committed", 100), "{broken".to_string()]);
    lane_line("negative_second", code, &out);
    assert_eq!(code, 3, "negative second callback must export 3, saw {code}");
    assert_eq!(c_string_prefix(&out), "boundary_wire_unknown", "wire failure exports its diagnostic, not an id");
}

#[test]
fn typed_conflict_on_second_exports_two() {
    let (code, out) = run_round_trip(vec![boundary_reply("Committed", 100), conflict_reply()]);
    lane_line("conflict_second", code, &out);
    assert_eq!(code, 2, "legitimate typed conflict must export 2, saw {code}");
    assert_eq!(c_string_prefix(&out), "missing_intent", "typed conflict exports its diagnostic, not an id");
}

#[test]
fn fresh_mint_on_second_is_never_success() {
    // A second Committed would be a new first write on a read-only lane: the port's own
    // validation must reject it, and the export must not report success either way.
    let (code, out) = run_round_trip(vec![boundary_reply("Committed", 100), boundary_reply("Committed", 200)]);
    lane_line("fresh_second", code, &out);
    assert_eq!(code, 3, "second mint must never be success, saw {code}");
    assert_eq!(c_string_prefix(&out), "recovery_lane_write_reported", "fresh mint exports its diagnostic, not an id");
}


fn run_round_trip_into(script: Vec<String>, out: &mut [u8]) -> i64 {
    let _run = RUN_LOCK.lock().expect("run lock");
    *SCRIPT.lock().expect("script lock") = script;
    let (mut record, mut auth) = fixture();
    unsafe {
        v29_exec_native::v29_owner_permit_round_trip(
            scripted_ledger,
            &mut record as *mut ExecutionRecord,
            &mut auth as *mut CurrentAuth,
            out.as_mut_ptr(),
            out.len(),
        )
    }
}

fn c_string_prefix(bytes: &[u8]) -> String {
    let end = bytes.iter().position(|byte| *byte == 0).unwrap_or(bytes.len());
    String::from_utf8_lossy(&bytes[..end]).into_owned()
}

#[test]
fn rejected_initialized_reuse_exports_diagnostics_not_stale_boundary_id() {
    let mut out = vec![0u8; 4096];
    let positive_code = run_round_trip_into(vec![boundary_reply("Committed", 100), boundary_reply("Replay", 100)], &mut out);
    assert_eq!(positive_code, 4, "pristine exact-replay control");
    let good = out.clone();
    assert_eq!(c_string_prefix(&good), "bnd-integration-1");
    for (case, script, expected_code, expected_out) in vec![
        ("first_conflict", vec![conflict_reply()], 2, "missing_intent"),
        ("first_malformed", vec!["{broken".to_string()], 3, "boundary_wire_unknown"),
        ("second_contradiction", vec![boundary_reply("Committed", 100), boundary_reply("Replay", 101)], 3, "boundary_response_unvalidated"),
        ("second_conflict", vec![boundary_reply("Committed", 100), conflict_reply()], 2, "missing_intent"),
        ("second_fresh_mint", vec![boundary_reply("Committed", 100), boundary_reply("Committed", 200)], 3, "recovery_lane_write_reported"),
    ] {
        out.copy_from_slice(&good);
        let before = c_string_prefix(&out);
        let code = run_round_trip_into(script, &mut out);
        let after = c_string_prefix(&out);
        println!("nonowned_stale_lane|case={case}|code={code}|before={before}|after={after}");
        assert_eq!(before, "bnd-integration-1", "{case} must start with initialized stale success bytes");
        assert_eq!(code, expected_code, "{case} exported wrong code");
        assert_eq!(after, expected_out, "{case} must replace stale boundary facts with the typed diagnostic");
        assert_ne!(after, "bnd-integration-1", "{case} exposed the earlier boundary ID as current output");
    }
}
