//! Explicit B2 native controls. Every test is opt-in through --include-ignored.
use pg_agent_pump::canonical::PythonPolicy;
use pg_agent_pump::line_json::{self, Operation, Protocol, WireAnswer};
use pg_agent_pump::process_io::{self, ProcessCompletion, ProcessSpec};
use pg_agent_pump::types::DispatchOutcome;
use std::collections::BTreeMap;
use std::path::PathBuf;
use std::sync::atomic::{AtomicUsize, Ordering};

static NEXT: AtomicUsize = AtomicUsize::new(0);

fn fixture_spec(behavior: &str, stdin: Vec<u8>, timeout_ms: u64) -> ProcessSpec {
    let directory = std::env::var_os("V25_B2_NATIVE_FIXTURE_DIR").expect("fixture directory");
    let directory = PathBuf::from(directory);
    let scratch = std::env::var_os("V25_B2_NATIVE_SCRATCH").expect("native scratch");
    let scratch = PathBuf::from(scratch);
    let serial = NEXT.fetch_add(1, Ordering::Relaxed);
    let ready = scratch.join(format!("{behavior}.{serial}.ready.json"));
    let payload = match behavior {
        "stdout_valid_65536" | "stdout_valid_65537" | "stdin_not_read_exit0" => {
            directory.join(format!("{behavior}.bin"))
        }
        "stderr_valid_16384" | "stderr_valid_16385" | "dual_output_backpressure" => {
            directory.join(format!("{behavior}.json"))
        }
        "abnormal_exit_v2_success" => directory.join("abnormal_exit_v2_success.bin"),
        _ => directory.join("behavior-manifest.json"),
    };
    let argv = vec![
        std::env::var("V25_B2_PYTHON").expect("pinned python"),
        directory
            .join("b2_process_fixture.py")
            .to_string_lossy()
            .into_owned(),
        behavior.to_owned(),
        ready.to_string_lossy().into_owned(),
        payload.to_string_lossy().into_owned(),
    ];
    let mut spec = ProcessSpec::bounded(
        argv,
        scratch,
        BTreeMap::from([("PYTHONDONTWRITEBYTECODE".into(), "1".into())]),
        stdin,
    );
    spec.timeout_ms = timeout_ms;
    spec
}

fn run_with_cancel(spec: ProcessSpec, cancel: process_io::CancelSignal) -> ProcessCompletion {
    let runtime = tokio::runtime::Builder::new_current_thread()
        .enable_time()
        .enable_io()
        .build()
        .expect("native runtime");
    runtime.block_on(process_io::run_once(spec, cancel))
}

fn run(spec: ProcessSpec) -> ProcessCompletion {
    run_with_cancel(spec, process_io::CancelSignal::default())
}

fn facts(completion: ProcessCompletion) -> (&'static str, process_io::ProcessFacts) {
    match completion {
        ProcessCompletion::Exited(facts) => ("exited", facts),
        ProcessCompletion::Interrupted { reason, facts } => (
            match reason {
                process_io::InterruptionReason::Timeout => "timeout",
                process_io::InterruptionReason::Cancelled => "cancelled",
                process_io::InterruptionReason::StdoutLimit => "stdout_limit",
                process_io::InterruptionReason::StderrLimit => "stderr_limit",
                process_io::InterruptionReason::IoFailure => "io_failure",
            },
            facts,
        ),
        ProcessCompletion::CleanupUnverified { reason, .. } => {
            panic!("cleanup unverified: {reason}")
        }
        ProcessCompletion::NotStarted { reason, .. } => panic!("not started: {reason}"),
    }
}

fn assert_cleanup(facts: &process_io::ProcessFacts) {
    assert!(facts.cleanup.complete);
    assert!(facts.cleanup.direct_child_reaped);
    assert!(facts.cleanup.stdout_eof);
    assert!(facts.cleanup.stderr_eof);
    assert!(facts.cleanup.group_gone);
}

#[test]
#[ignore = "B2 native WIRE-V1"]
fn b2_wire_v1_splitlines_contract() {
    let policy = PythonPolicy::default();
    for (raw, expected) in [
        (b"{\"ok\":true,\"result\":\"{}\"}".as_slice(), "success"),
        (b"{\"ok\":true,\"result\":\"{}\"}\r\n".as_slice(), "success"),
        (
            b"{\"ok\":true,\"result\":\"{}\"}\xe2\x80\xa8{}".as_slice(),
            "extra_frame",
        ),
        (b"\x1f".as_slice(), "eof"),
        (b"\n\n".as_slice(), "eof"),
    ] {
        assert_eq!(
            line_json::classify_v1(raw, 0, policy)
                .unwrap()
                .classification,
            expected
        );
    }
    assert_eq!(
        line_json::classify_v1(b"{\"ok\":true,\"result\":\"{}\"}\x1f", 0, policy)
            .unwrap()
            .classification,
        "bad_frame"
    );
}

#[test]
#[ignore = "B2 native WIRE-V1 domain"]
fn b2_wire_v1_legacy_domain() {
    let raw = b"{\"ok\":true,\"result\":\"{\\\"f\\\":NaN,\\\"z\\\":-0.0,\\\"dup\\\":1,\\\"dup\\\":2}\"}\n";
    let parsed = line_json::classify_v1(raw, 0, PythonPolicy::default()).unwrap();
    let decoded = parsed.decoded.unwrap();
    assert_eq!(decoded.member("dup").unwrap().number(), Some("2"));
    assert_eq!(decoded.member("f").unwrap().number(), Some("NaN"));
    assert_eq!(decoded.member("z").unwrap().number(), Some("-0.0"));
}

#[test]
#[ignore = "B2 native WIRE-V2"]
fn b2_wire_v2_version_j_and_envelope() {
    for (raw, expected) in [
        (
            b"{\"ok\":true,\"v\":1,\"result\":{\"value\":{}}}\n".as_slice(),
            "version_mismatch",
        ),
        (
            b"{\"ok\":true,\"v\":1.0,\"result\":{\"value\":{}}}\n".as_slice(),
            "bad_frame",
        ),
        (
            b"{\"ok\":true,\"ok\":true,\"v\":2,\"result\":{\"value\":{}}}\n".as_slice(),
            "bad_frame",
        ),
        (
            b"{\"ok\":true,\"v\":2,\"result\":{\"value\":NaN}}\n".as_slice(),
            "bad_frame",
        ),
        (
            b"{\"ok\":true,\"v\":2,\"result\":{\"value\":1}}".as_slice(),
            "bad_frame",
        ),
    ] {
        assert_eq!(
            line_json::classify_v2(raw, Operation::Invoke, 0)
                .unwrap()
                .classification,
            expected
        );
    }
    let valid = b"{\"ok\":true,\"v\":2,\"result\":{\"value\":1}}\n";
    assert_eq!(
        line_json::classify_v2(valid, Operation::Invoke, 0)
            .unwrap()
            .classification,
        "success"
    );
    assert_eq!(
        line_json::classify_v2(valid, Operation::Invoke, 3)
            .unwrap()
            .classification,
        "bad_frame"
    );
}

#[test]
#[ignore = "B2 native WIRE-V2 operations"]
fn b2_wire_v2_operation_result_shapes() {
    for (operation, raw) in [
        (
            Operation::Prepare,
            b"{\"ok\":true,\"v\":2,\"result\":{\"prepared\":true}}\n".as_slice(),
        ),
        (
            Operation::Release,
            b"{\"ok\":true,\"v\":2,\"result\":{\"released\":true}}\n".as_slice(),
        ),
        (
            Operation::Inspect,
            b"{\"ok\":true,\"v\":2,\"result\":{\"observed\":\"known\"}}\n".as_slice(),
        ),
    ] {
        assert_eq!(
            line_json::classify_v2(raw, operation, 0)
                .unwrap()
                .classification,
            "success"
        );
    }
    assert_eq!(
        line_json::classify_v2(
            b"{\"ok\":true,\"v\":2,\"result\":{\"prepared\":1}}\n",
            Operation::Prepare,
            0
        )
        .unwrap()
        .classification,
        "bad_frame"
    );
    assert_eq!(
        line_json::classify_v2(
            b"{\"ok\":false,\"v\":2,\"error\":{\"code\":\"x\",\"message\":\"safe\"}}\n",
            Operation::Invoke,
            3
        )
        .unwrap()
        .classification,
        "known_error"
    );
    assert_eq!(
        line_json::classify_v2(
            b"{\"ok\":false,\"v\":2,\"error\":{\"code\":\"\",\"message\":\"safe\"}}\n",
            Operation::Invoke,
            3
        )
        .unwrap()
        .classification,
        "bad_frame"
    );
}

#[test]
#[ignore = "B2 native PROCESS-LIMITS preflight"]
fn b2_process_validate_zero_spawn_bounds() {
    let spec = fixture_spec("stdin_not_read_exit0", vec![0; 1024 * 1024 + 1], 1000);
    let completion = run(spec);
    assert!(matches!(
        completion,
        ProcessCompletion::NotStarted {
            reason: "stdin_limit",
            ..
        }
    ));
    let mut invalid = fixture_spec("stdin_not_read_exit0", Vec::new(), 1000);
    invalid.stdout_limit = 0;
    assert!(matches!(
        run(invalid),
        ProcessCompletion::NotStarted {
            reason: "output_limits_invalid",
            ..
        }
    ));
    let scratch = std::env::var_os("V25_B2_NATIVE_SCRATCH").unwrap();
    assert_eq!(std::fs::read_dir(scratch).unwrap().count(), 0);
}

#[test]
#[ignore = "B2 native PROCESS-LIMITS stderr"]
fn b2_process_stdout_stderr_boundaries() {
    let (_, success) = facts(run(fixture_spec("stderr_valid_16384", Vec::new(), 1000)));
    assert_eq!(success.returncode, Some(0));
    assert_eq!(success.stderr.len(), 16384);
    assert_cleanup(&success);
    let (reason, limited) = facts(run(fixture_spec("stderr_valid_16385", Vec::new(), 1000)));
    assert_eq!(reason, "stderr_limit");
    assert_eq!(limited.signal, Some(9));
    assert_eq!(limited.stderr.len(), 16385);
    assert_cleanup(&limited);
}

#[test]
#[ignore = "B2 native PROCESS-DEADLINE stdin"]
fn b2_process_stdin_not_read_and_hold() {
    let input = vec![0; 1024 * 1024];
    let (_, fast) = facts(run(fixture_spec(
        "stdin_not_read_exit0",
        input.clone(),
        1000,
    )));
    assert_eq!(fast.returncode, Some(0));
    assert!(fast.stdin_broken_pipe && fast.stdin_written < input.len());
    assert_cleanup(&fast);
    let (reason, held) = facts(run(fixture_spec("stdin_not_read_hold", input, 150)));
    assert_eq!(reason, "timeout");
    assert!(held.timed_out);
    assert_cleanup(&held);
}

#[test]
#[ignore = "B2 native PROCESS-DEADLINE duplex"]
fn b2_process_deadline_closed_outputs_and_backpressure() {
    let (_, duplex) = facts(run(fixture_spec(
        "dual_output_backpressure",
        Vec::new(),
        1000,
    )));
    assert_eq!(duplex.stdout.len(), 60000);
    assert_eq!(duplex.stderr.len(), 16000);
    assert_cleanup(&duplex);
    let (_, closed) = facts(run(fixture_spec(
        "closed_outputs_leader_alive",
        Vec::new(),
        1000,
    )));
    assert_eq!(closed.returncode, Some(0));
    assert!(closed.wall_ms >= 150);
    assert_cleanup(&closed);
}

#[test]
#[ignore = "B2 native PROCESS-GROUP descendants"]
fn b2_process_group_descendant_and_leader_exit() {
    for behavior in ["descendant_hold_both_pipes", "leader_exit_descendant_hold"] {
        let (reason, completion) = facts(run(fixture_spec(behavior, Vec::new(), 150)));
        assert_eq!(reason, "timeout");
        assert!(completion.timed_out);
        assert_cleanup(&completion);
    }
}

#[test]
#[ignore = "B2 native PROCESS-GROUP env and fd"]
fn b2_process_env_and_fd_boundary() {
    let sentinel = std::fs::File::open("/dev/null").unwrap();
    rustix::io::fcntl_setfd(&sentinel, rustix::io::FdFlags::empty()).unwrap();
    use std::os::fd::AsRawFd;
    let raw = sentinel.as_raw_fd();
    let code = format!(
        "import os,json,fcntl\ntry:\n    fcntl.fcntl({raw},fcntl.F_GETFD)\n    inherited=True\nexcept OSError:\n    inherited=False\nprint(json.dumps({{'harmless':os.getenv('HARMLESS'),'secret':os.getenv('INNOCUOUS_NAME'),'pg':os.getenv('PGHOST'),'fd':inherited}}))"
    );
    let mut spec = ProcessSpec::bounded(
        vec![std::env::var("V25_B2_PYTHON").unwrap(), "-c".into(), code],
        PathBuf::from("/private/tmp"),
        BTreeMap::from([
            ("HARMLESS".into(), "ok".into()),
            ("INNOCUOUS_NAME".into(), "top-secret".into()),
            ("PGHOST".into(), "must-not-pass".into()),
        ]),
        Vec::new(),
    );
    spec.known_secret_values = vec![b"top-secret".to_vec()];
    spec.excluded_fds = vec![sentinel.into()];
    let (_, completion) = facts(run(spec));
    let text = String::from_utf8(completion.stdout).unwrap();
    assert!(text.contains("\"harmless\": \"ok\""));
    assert!(text.contains("\"secret\": null"));
    assert!(text.contains("\"pg\": null"));
    assert!(text.contains("\"fd\": false"));
    assert!(!text.contains("top-secret"));
    assert!(!text.contains("must-not-pass"));
}

#[test]
#[ignore = "B2 native PROCESS-DEADLINE cancel"]
fn b2_process_cancel_before_and_after() {
    let before = process_io::CancelSignal::default();
    before.cancel();
    let runtime = tokio::runtime::Builder::new_current_thread()
        .enable_time()
        .enable_io()
        .build()
        .unwrap();
    let spec = fixture_spec("stdin_not_read_hold", Vec::new(), 1000);
    assert!(matches!(
        runtime.block_on(process_io::run_once(spec, before)),
        ProcessCompletion::NotStarted {
            reason: "cancelled_before_spawn",
            ..
        }
    ));
    let cancel = process_io::CancelSignal::default();
    let waiter = cancel.clone();
    let thread = std::thread::spawn(move || {
        std::thread::sleep(std::time::Duration::from_millis(50));
        waiter.cancel();
    });
    let (reason, completion) = facts(run_with_cancel(
        fixture_spec("stdin_not_read_hold", Vec::new(), 1000),
        cancel,
    ));
    thread.join().unwrap();
    assert_eq!(reason, "cancelled");
    assert!(completion.cancelled);
    assert_cleanup(&completion);
}

#[test]
#[ignore = "B2 native PROCESS-GROUP abnormal interpretation"]
fn b2_interpret_abnormal_exit_and_signal() {
    let completion = run(fixture_spec("abnormal_exit_v2_success", Vec::new(), 1000));
    let outcome = line_json::interpret_attempt(
        Protocol::LineJsonV2,
        Operation::Invoke,
        completion,
        PythonPolicy::default(),
    )
    .unwrap();
    match outcome {
        DispatchOutcome::Responded { facts, .. } => {
            assert!(matches!(facts.answer, WireAnswer::Unknown("abnormal_exit")));
        }
        _ => panic!("expected responded abnormal_exit"),
    }
    let code = "import os,signal;print('{\"ok\":true,\"v\":2,\"result\":{\"value\":1}}',flush=True);os.kill(os.getpid(),signal.SIGTERM)";
    let spec = ProcessSpec::bounded(
        vec![
            std::env::var("V25_B2_PYTHON").unwrap(),
            "-c".into(),
            code.into(),
        ],
        PathBuf::from("/private/tmp"),
        BTreeMap::new(),
        Vec::new(),
    );
    let completion = run(spec);
    let outcome = line_json::interpret_attempt(
        Protocol::LineJsonV2,
        Operation::Invoke,
        completion,
        PythonPolicy::default(),
    )
    .unwrap();
    match outcome {
        DispatchOutcome::Responded { facts, .. } => {
            assert!(matches!(facts.answer, WireAnswer::Unknown("abnormal_exit")));
            assert_eq!(facts.facts.as_ref().unwrap().signal, Some(15));
            assert!(!facts.facts.as_ref().unwrap().stdout.is_empty());
        }
        _ => panic!("expected signal abnormal_exit"),
    }
}
