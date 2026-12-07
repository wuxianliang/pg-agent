use std::fs;
use std::process::ExitCode;

use v25_core::conformance::{
    integer, object, string, validate_vector_entry, write_canonical_artifact,
};
use v25_core::strict_json::JsonValue;

fn expected(final_outcome: &str, terminal_state: &str, external_io_count: u64) -> JsonValue {
    object(vec![
        ("external_io_count", integer(external_io_count)),
        ("final_outcome", string(final_outcome)),
        ("retry_count", integer(0)),
        ("terminal_state", string(terminal_state)),
    ])
}

fn fault(at: &str, action: &str) -> JsonValue {
    object(vec![
        ("action", string(action)),
        ("args", JsonValue::Object(Default::default())),
        ("at", string(at)),
    ])
}

fn vector(
    id: &str,
    title: &str,
    kind: &str,
    requirements: &[&str],
    faults: Vec<JsonValue>,
    expected: JsonValue,
) -> JsonValue {
    let entry = object(vec![
        ("expected", expected),
        ("faults", JsonValue::Array(faults)),
        ("harness", string("process_fixture")),
        ("kind", string(kind)),
        (
            "requirement_ids",
            JsonValue::Array(requirements.iter().map(|item| string(item)).collect()),
        ),
        ("title", string(title)),
        ("vector_id", string(id)),
    ]);
    validate_vector_entry(&entry)
        .unwrap_or_else(|err| panic!("invalid vector {id}: {err}"))
        .manifest_entry
}

fn main() -> ExitCode {
    let clean = expected("responded_ok", "EXECUTED", 1);
    let typed = expected("responded_error", "EXECUTED", 1);
    let uncertain = expected("send_uncertain", "EXECUTED", 1);
    let not_sent = expected("known_not_sent", "PRE_SPAWN", 0);
    let wire = ["R-PROC-WIRE"];
    let strict = ["R-PROC-WIRE", "R-PROC-STRICTJ"];
    let class = ["R-PROC-CLASSIFY"];
    let cleanup = ["R-PROC-CLASSIFY", "R-PROC-CLEANUP"];
    let art = ["R-PROC-ARTIFACT"];
    let noretry = ["R-PROC-CLASSIFY", "R-PROC-NORETRY"];
    let entries = vec![
        vector(
            "E2-WIRE-001",
            "legal invoke and exit0 success",
            "positive",
            &wire,
            vec![],
            clean.clone(),
        ),
        vector(
            "E2-WIRE-002",
            "legal invoke and exit3 typed error",
            "positive",
            &wire,
            vec![],
            typed,
        ),
        vector(
            "E2-WIRE-003",
            "success meta may be omitted",
            "positive",
            &wire,
            vec![],
            clean.clone(),
        ),
        vector(
            "E2-WIRE-004",
            "meta wall_ms safe integer",
            "positive",
            &wire,
            vec![],
            clean.clone(),
        ),
        vector(
            "E2-WIRE-005",
            "invalid meta closure and wall_ms",
            "negative",
            &strict,
            vec![fault("response.decode", "return_invalid")],
            uncertain.clone(),
        ),
        vector(
            "E2-WIRE-006",
            "eof partial missing lf duplicate frame blank line",
            "negative",
            &strict,
            vec![
                fault("stdin.write", "corrupt_bytes"),
                fault("response.decode", "truncate"),
            ],
            uncertain.clone(),
        ),
        vector(
            "E2-WIRE-007",
            "malformed utf8 bom json and closure",
            "negative",
            &strict,
            vec![fault("response.decode", "invalid_utf8")],
            uncertain.clone(),
        ),
        vector(
            "E2-WIRE-008",
            "strict json numeric and unicode negatives",
            "negative",
            &strict,
            vec![fault("response.decode", "duplicate_key")],
            uncertain.clone(),
        ),
        vector(
            "E2-WIRE-009",
            "depth key count wire and response caps",
            "negative",
            &strict,
            vec![
                fault("response.decode", "exceed_depth"),
                fault("frame.encode", "exceed_request"),
                fault("stdout.read", "exceed_stdout"),
            ],
            uncertain.clone(),
        ),
        vector(
            "E2-WIRE-010",
            "reservation tool and args closure invalid",
            "negative",
            &strict,
            vec![
                fault("descriptor.validate", "return_invalid"),
                fault("descriptor.binding", "tamper_argv"),
                fault("descriptor.binding", "tamper_env"),
            ],
            not_sent.clone(),
        ),
        vector(
            "E2-CLASS-001",
            "small stderr does not affect valid classification",
            "positive",
            &class,
            vec![fault("stderr.read", "corrupt_bytes")],
            clean.clone(),
        ),
        vector(
            "E2-CLASS-002",
            "oversize stderr truncates but valid responses remain responded",
            "positive",
            &class,
            vec![fault("stderr.read", "exceed_stderr")],
            clean,
        ),
        vector(
            "E2-CLASS-003",
            "oversize stdout drains cleans and is uncertain",
            "negative",
            &cleanup,
            vec![fault("stdout.read", "exceed_stdout")],
            uncertain.clone(),
        ),
        vector(
            "E2-CLASS-004",
            "timeout signal and invalid exit codes uncertain",
            "fault",
            &cleanup,
            vec![
                fault("deadline.wait", "timeout"),
                fault("child.exit", "exit_signal"),
            ],
            uncertain.clone(),
        ),
        vector(
            "E2-CLASS-005",
            "spawn or exec error proves target not started",
            "fault",
            &class,
            vec![fault("spawn.exec_error_pipe", "spawn_not_started")],
            not_sent.clone(),
        ),
        vector(
            "E2-CLASS-006",
            "pre-spawn approval verification failure",
            "fault",
            &class,
            vec![fault("artifact.verify", "corrupt_bytes")],
            not_sent.clone(),
        ),
        vector(
            "E2-CLASS-007",
            "complete response plus cleanup failure remains responded with debt",
            "fault",
            &cleanup,
            vec![
                fault("process_group.kill", "survive_process_group"),
                fault("cleanup.verify", "cleanup_fail"),
            ],
            expected("responded_ok", "EXECUTED", 1),
        ),
        vector(
            "E2-CLASS-008",
            "clean process with missing response is uncertain",
            "negative",
            &cleanup,
            vec![
                fault("response.decode", "truncate"),
                fault("child.reap", "fail_before"),
            ],
            uncertain.clone(),
        ),
        vector(
            "E2-CLASS-009",
            "descendant pipe ownership cannot forge eof",
            "fault",
            &cleanup,
            vec![
                fault("stdout.read", "hold_pipe_open"),
                fault("deadline.wait", "timeout"),
                fault("process_group.kill", "hold_pipe_open"),
                fault("child.reap", "timeout"),
            ],
            uncertain.clone(),
        ),
        vector(
            "E2-CLASS-010",
            "unknown performs zero automatic retry or second io",
            "fault",
            &noretry,
            vec![
                fault("deadline.wait", "timeout"),
                fault("response.classify", "timeout"),
            ],
            uncertain.clone(),
        ),
        vector(
            "E2-ART-001",
            "artifact byte tamper rejected by digest",
            "fault",
            &art,
            vec![fault("artifact.verify", "corrupt_bytes")],
            not_sent.clone(),
        ),
        vector(
            "E2-ART-002",
            "runtime digest tamper rejected",
            "fault",
            &art,
            vec![fault("runtime.verify", "replace_runtime_after_verify")],
            not_sent.clone(),
        ),
        vector(
            "E2-ART-003",
            "argv artifact cwd env tamper rejected",
            "fault",
            &art,
            vec![
                fault("descriptor.binding", "tamper_argv"),
                fault("descriptor.binding", "tamper_env"),
                fault("descriptor.binding", "tamper_cwd"),
            ],
            not_sent.clone(),
        ),
        vector(
            "E2-ART-004",
            "post-verify artifact replacement executes verified bytes",
            "fault",
            &art,
            vec![fault("spawn.before", "replace_artifact_after_verify")],
            expected("responded_ok", "EXECUTED", 1),
        ),
        vector(
            "E2-ART-005",
            "shell path relative and nul inputs invalid",
            "negative",
            &art,
            vec![fault("descriptor.validate", "return_invalid")],
            not_sent.clone(),
        ),
        vector(
            "E2-ART-006",
            "forbidden environment keys invalid",
            "negative",
            &art,
            vec![fault("descriptor.validate", "leak_forbidden_env")],
            not_sent.clone(),
        ),
        vector(
            "E2-ART-007",
            "extra inherited fd is closed before exec",
            "fault",
            &art,
            vec![fault("spawn.before", "pass_extra_fd")],
            expected("responded_ok", "EXECUTED", 1),
        ),
        vector(
            "E2-ART-008",
            "executable mode unsupported without verified fd closure",
            "negative",
            &art,
            vec![fault("artifact.resolve", "return_invalid")],
            not_sent.clone(),
        ),
        vector(
            "E2-ART-009",
            "descriptor digest canonicalization negative suite",
            "negative",
            &art,
            vec![
                fault("descriptor.load", "corrupt_bytes"),
                fault("descriptor.validate", "return_invalid"),
            ],
            not_sent,
        ),
        vector(
            "E2-CLASS-104",
            "derived child exit code fault split from E2-CLASS-004",
            "fault",
            &cleanup,
            vec![fault("child.exit", "exit_code")],
            uncertain.clone(),
        ),
        vector(
            "E2-WIRE-106",
            "derived duplicate frame fault split from E2-WIRE-006",
            "fault",
            &strict,
            vec![fault("response.decode", "duplicate_frame")],
            uncertain.clone(),
        ),
        vector(
            "E2-WIRE-107",
            "derived BOM corrupt bytes fault split from E2-WIRE-007",
            "fault",
            &strict,
            vec![fault("response.decode", "corrupt_bytes")],
            uncertain.clone(),
        ),
        vector(
            "E2-WIRE-108",
            "derived float number fault split from E2-WIRE-008",
            "fault",
            &strict,
            vec![fault("response.decode", "float_number")],
            uncertain.clone(),
        ),
        vector(
            "E2-WIRE-109",
            "derived object key cap fault split from E2-WIRE-009",
            "fault",
            &strict,
            vec![fault("response.decode", "exceed_object_keys")],
            uncertain.clone(),
        ),
        vector(
            "E2-WIRE-206",
            "derived omitted LF fault split from E2-WIRE-006",
            "fault",
            &strict,
            vec![fault("response.decode", "omit_lf")],
            uncertain.clone(),
        ),
        vector(
            "E2-WIRE-207",
            "derived malformed json fault split from E2-WIRE-007",
            "fault",
            &strict,
            vec![fault("response.decode", "return_invalid")],
            uncertain.clone(),
        ),
        vector(
            "E2-WIRE-208",
            "derived unsafe integer fault split from E2-WIRE-008",
            "fault",
            &strict,
            vec![fault("response.decode", "unsafe_integer")],
            uncertain.clone(),
        ),
        vector(
            "E2-WIRE-209",
            "derived total key cap fault split from E2-WIRE-009",
            "fault",
            &strict,
            vec![fault("response.decode", "exceed_total_keys")],
            uncertain.clone(),
        ),
        vector(
            "E2-WIRE-308",
            "derived negative zero fault split from E2-WIRE-008",
            "fault",
            &strict,
            vec![fault("response.decode", "negative_zero")],
            uncertain.clone(),
        ),
    ];
    let mut entries = entries;
    entries.sort_by(|left, right| {
        fn id(value: &JsonValue) -> &str {
            match value {
                JsonValue::Object(object) => match object.get("vector_id") {
                    Some(JsonValue::String(id)) => id.as_str(),
                    _ => "",
                },
                _ => "",
            }
        }
        id(left).cmp(id(right))
    });
    let value = JsonValue::Array(entries);
    let path = "v25/process/vectors/e2_vectors.json";
    if let Err(err) = write_canonical_artifact(path, &value) {
        eprintln!("cannot write vectors: {err}");
        return ExitCode::from(1);
    }
    match fs::metadata(path) {
        Ok(_) => {
            println!("wrote {path}");
            ExitCode::SUCCESS
        }
        Err(err) => {
            eprintln!("cannot stat vectors: {err}");
            ExitCode::from(1)
        }
    }
}
