//! B2 development stream bridge. Ignored; not acceptance authority by itself.
//! serde_json is confined to the synthetic control envelope, never wire bytes.
use canonical::{CompactValue, PythonPolicy, PythonValue, PythonView};
use line_json::{Operation, Protocol, WireError};
use pg_agent_pump::schema;
use pg_agent_pump::{canonical, line_json, process_io};
use process_io::{InterruptionReason, ProcessCompletion, ProcessFacts};
use schema::{Failure, Result};
use serde_json::{Value as Control, json};
use sha2::{Digest, Sha256};
use std::io::{self, BufRead, Write};

fn protocol() -> Failure {
    Failure::exception("DriverProtocolError", "b2.driver")
}

fn field<'a>(value: &'a Control, key: &str) -> Result<&'a Control> {
    value.get(key).ok_or_else(protocol)
}

fn string<'a>(value: &'a Control, key: &str) -> Result<&'a str> {
    field(value, key)?.as_str().ok_or_else(protocol)
}

fn unhex(text: &str) -> Result<Vec<u8>> {
    if !text.len().is_multiple_of(2) {
        return Err(protocol());
    }
    (0..text.len())
        .step_by(2)
        .map(|index| {
            u8::from_str_radix(text.get(index..index + 2).ok_or_else(protocol)?, 16)
                .map_err(|_| protocol())
        })
        .collect()
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|byte| format!("{byte:02x}")).collect()
}

fn policy(spec: &Control) -> Result<PythonPolicy> {
    let digits = field(spec, "int_max_str_digits")?
        .as_u64()
        .and_then(|value| usize::try_from(value).ok())
        .ok_or_else(protocol)?;
    let depth = field(spec, "max_container_depth")?;
    let depth = if depth.is_null() {
        None
    } else {
        Some(
            depth
                .as_u64()
                .and_then(|value| usize::try_from(value).ok())
                .ok_or_else(protocol)?,
        )
    };
    if digits != 4300 || depth != Some(9997) {
        return Err(Failure::stable(
            "UnverifiedDomain",
            "b2_legacy_profile",
            "reference.profile",
        ));
    }
    PythonPolicy::checked(digits, depth)
        .map_err(|_| Failure::stable("UnverifiedDomain", "b2_legacy_profile", "reference.profile"))
}

fn decode(spec: &Control) -> Result<PythonValue> {
    let raw = unhex(string(spec, "raw_hex")?)?;
    match string(spec, "kind")? {
        "python_bytes" => PythonValue::parse(&raw, policy(spec)?)
            .map_err(|error| Failure::stable("CodecError", error.reason, "python_decode")),
        "j_bytes" => Ok(CompactValue::parse(&raw)
            .map_err(|error| Failure::canonical(error.reason))?
            .into_python()),
        _ => Err(protocol()),
    }
}

fn input<'a>(value: &'a Control, key: &str) -> Result<PythonValue> {
    decode(field(value, key)?)
}

fn operation(value: &Control, v2: bool) -> Result<Operation> {
    Operation::parse_name(string(value, "operation")?).ok_or_else(|| {
        Failure::stable(
            "LineJsonPreflight",
            if v2 {
                "bad_request"
            } else {
                "operation_invalid"
            },
            "wire.preflight",
        )
    })
}

fn wire_failure(error: WireError) -> Failure {
    match error {
        WireError::Preflight(reason) => {
            Failure::stable("LineJsonPreflight", reason, "wire.preflight")
        }
        WireError::Codec { stage, error } => Failure::stable("CodecError", error.reason, stage),
        WireError::Resource { stage, error } => {
            Failure::stable("ResourceFailure", error.reason, stage)
        }
        WireError::BindingUnavailable(reason) => {
            Failure::stable("UnverifiedDomain", reason, "wire.binding")
        }
        WireError::ResultContract { failure, .. } => failure,
        WireError::CleanupNotProven => {
            Failure::stable("CleanupUnverified", "cleanup_unverified", "process.cleanup")
        }
    }
}

/// Flat, lossless Python projection. No recursive Rust/serde value is built.
/// Integers retain exact decimal, finite floats retain binary64 bits, NaN has
/// one fixed class, strings/keys retain codepoints including lone surrogates.
fn tagged(document: &PythonValue) -> Result<Control> {
    let mut nodes = Vec::new();
    let mut pending = vec![(0usize, document.view())];
    while let Some((slot, view)) = pending.pop() {
        if nodes.len() <= slot {
            nodes.resize_with(slot + 1, || json!(null));
        }
        let node = if view.is_null() {
            json!({"t":"null"})
        } else if let Some(value) = view.boolean() {
            json!({"t":"bool","value":value})
        } else if let Some(category) = view.number().map(|_| view_category(view)) {
            let repr = if category == "float"
                && matches!(view.number(), Some("NaN" | "Infinity" | "-Infinity"))
            {
                view.number().unwrap().to_owned()
            } else {
                let owned = document
                    .subtree(view)
                    .ok_or_else(|| Failure::exception("CodecError", "python_projection.subtree"))?;
                let repr = owned.canonical_bytes().map_err(|error| {
                    Failure::stable("CodecError", error.reason, "python_projection.number")
                })?;
                String::from_utf8(repr).map_err(|_| {
                    Failure::exception("CodecError", "python_projection.number_utf8")
                })?
            };
            if category == "int" {
                json!({"t":"int","decimal":repr})
            } else {
                match repr.as_str() {
                    "NaN" => json!({"t":"float","class":"nan"}),
                    "Infinity" => json!({"t":"float","class":"+infinity"}),
                    "-Infinity" => json!({"t":"float","class":"-infinity"}),
                    _ => {
                        let value = repr.parse::<f64>().map_err(|_| {
                            Failure::exception("CodecError", "python_projection.binary64")
                        })?;
                        json!({"t":"float","class":"finite","bits":format!("{:016x}", value.to_bits())})
                    }
                }
            }
        } else if let Some(points) = view.codepoints() {
            json!({"t":"str","points":points})
        } else if let Some(items) = view.array_items() {
            let mut indices = Vec::new();
            for child in items {
                let index = nodes.len();
                nodes.push(json!(null));
                indices.push(index);
                pending.push((index, child));
            }
            json!({"t":"array","items":indices})
        } else if let Some(items) = view.object_items_in_input_order() {
            let mut members = Vec::new();
            for (key, child) in items {
                let index = nodes.len();
                nodes.push(json!(null));
                members.push(json!({"key_points":key,"value":index}));
                pending.push((index, child));
            }
            json!({"t":"object","members":members})
        } else {
            return Err(Failure::exception("CodecError", "python_projection.kind"));
        };
        nodes[slot] = node;
    }
    Ok(json!({"root":0,"nodes":nodes}))
}

fn view_category(view: PythonView<'_>) -> &'static str {
    if view.number().is_some_and(|token| {
        token.contains(['.', 'e', 'E']) || matches!(token, "NaN" | "Infinity" | "-Infinity")
    }) {
        "float"
    } else {
        "int"
    }
}

fn decoded_j(document: &PythonValue) -> Result<String> {
    document
        .view()
        .compact_value()
        .and_then(|value| value.canonical_bytes())
        .map(|raw| hex(&raw))
        .map_err(|error| Failure::stable("CodecError", error.reason, "v2.decoded.encode"))
}

fn build(value: &Control, protocol_kind: Protocol) -> Result<Control> {
    let v2 = protocol_kind == Protocol::LineJsonV2;
    let operation = operation(value, v2)?;
    let reservation = input(value, "reservation")?;
    let args = input(value, "args")?;
    let tool = if value.get("tool").is_some() {
        Some(input(value, "tool")?)
    } else {
        None
    };
    let built = if v2 {
        line_json::build_v2(
            operation,
            reservation.view(),
            &args,
            tool.as_ref().map(PythonValue::view),
        )
    } else {
        line_json::build_v1(operation, reservation.view(), &args)
    }
    .map_err(wire_failure)?;
    Ok(json!({
        "frame_hex":hex(&built.bytes),
        "length":built.bytes.len(),
        "sha256":hex(Sha256::digest(&built.bytes).as_ref()),
    }))
}

fn classify(value: &Control, protocol_kind: Protocol) -> Result<Control> {
    let raw = unhex(string(value, "raw_hex")?)?;
    let exit_code = field(value, "exit_code")?
        .as_i64()
        .and_then(|code| i32::try_from(code).ok())
        .ok_or_else(protocol)?;
    match protocol_kind {
        Protocol::LegacyV1 => {
            let parsed =
                line_json::classify_v1(&raw, exit_code, policy(value)?).map_err(wire_failure)?;
            Ok(json!({
                "classification":parsed.classification,
                "decoded":match parsed.decoded.as_ref() { Some(value) => Some(tagged(value)?), None => None },
            }))
        }
        Protocol::LineJsonV2 => {
            let operation = operation(value, true)?;
            let parsed =
                line_json::classify_v2(&raw, operation, exit_code).map_err(wire_failure)?;
            Ok(json!({
                "classification":parsed.classification,
                "decoded_j_hex":match parsed.decoded.as_ref() { Some(value) => Some(decoded_j(value)?), None => None },
            }))
        }
    }
}

fn facts_control(value: &ProcessFacts) -> Control {
    json!({
        "pid":value.pid,
        "pgid":value.pgid,
        "returncode":value.returncode,
        "signal":value.signal,
        "stdout_hex":hex(&value.stdout),
        "stderr_hex":hex(&value.stderr),
        "spawn_called":value.spawn_called,
        "spawn_uncertain":value.spawn_uncertain,
        "spawn_errno":value.spawn_errno,
        "spawn_join_failed":value.spawn_join_failed,
        "timed_out":value.timed_out,
        "stdout_limited":value.stdout_limited,
        "stderr_limited":value.stderr_limited,
        "cancelled":value.cancelled,
        "io_error":value.io_error,
        "panicked":value.panicked,
        "stdin_written":value.stdin_written,
        "stdin_broken_pipe":value.stdin_broken_pipe,
        "io_error_errno":value.io_error_errno,
        "wait_error_errno":value.wait_error_errno,
        "discarded_after_limit":value.discarded_after_limit,
        "wall_ms":value.wall_ms,
        "spawn_elapsed_ms":value.spawn_elapsed_ms,
        "cleanup":{
            "group_kill_attempted":value.cleanup.group_kill_attempted,
            "group_kill_errno":value.cleanup.group_kill_errno,
            "group_check_errno":value.cleanup.group_check_errno,
            "direct_child_reaped":value.cleanup.direct_child_reaped,
            "stdout_eof":value.cleanup.stdout_eof,
            "stderr_eof":value.cleanup.stderr_eof,
            "group_gone":value.cleanup.group_gone,
            "complete":value.cleanup.complete,
            "deadline_expired":value.cleanup.deadline_expired,
        },
    })
}

fn completion_control(value: ProcessCompletion) -> Control {
    match value {
        ProcessCompletion::NotStarted { reason, wall_ms } => {
            json!({"class":"not_started","reason":reason,"wall_ms":wall_ms,"facts":null})
        }
        ProcessCompletion::Exited(facts) => {
            json!({"class":"exited","reason":null,"wall_ms":facts.wall_ms,"facts":facts_control(&facts)})
        }
        ProcessCompletion::Interrupted { reason, facts } => {
            let reason = match reason {
                InterruptionReason::Timeout => "timeout",
                InterruptionReason::Cancelled => "cancelled",
                InterruptionReason::StdoutLimit => "stdout_limit",
                InterruptionReason::StderrLimit => "stderr_limit",
                InterruptionReason::IoFailure => "io_failure",
            };
            json!({"class":"interrupted","reason":reason,"wall_ms":facts.wall_ms,"facts":facts_control(&facts)})
        }
        ProcessCompletion::CleanupUnverified {
            reason,
            facts,
            wall_ms,
        } => {
            json!({"class":"cleanup_unverified","reason":reason,"wall_ms":wall_ms,"facts":facts.as_ref().map(facts_control)})
        }
    }
}

fn process_completion(value: &Control) -> Result<ProcessCompletion> {
    use std::os::fd::FromRawFd;
    let argv = field(value, "argv")?
        .as_array()
        .ok_or_else(protocol)?
        .iter()
        .map(|item| item.as_str().map(str::to_owned).ok_or_else(protocol))
        .collect::<Result<Vec<_>>>()?;
    let cwd = string(value, "cwd")?.to_owned();
    let env = field(value, "env")?
        .as_object()
        .ok_or_else(protocol)?
        .iter()
        .map(|(key, value)| {
            value
                .as_str()
                .map(|value| (key.clone(), value.to_owned()))
                .ok_or_else(protocol)
        })
        .collect::<Result<std::collections::BTreeMap<_, _>>>()?;
    let mut spec = process_io::ProcessSpec::bounded(
        argv,
        cwd.into(),
        env,
        unhex(string(value, "stdin_hex")?)?,
    );
    spec.timeout_ms = field(value, "timeout_ms")?.as_u64().ok_or_else(protocol)?;
    spec.stdout_limit = field(value, "stdout_limit")?
        .as_u64()
        .and_then(|limit| usize::try_from(limit).ok())
        .ok_or_else(protocol)?;
    spec.stderr_limit = field(value, "stderr_limit")?
        .as_u64()
        .and_then(|limit| usize::try_from(limit).ok())
        .ok_or_else(protocol)?;
    spec.known_secret_values = field(value, "known_secret_values")?
        .as_array()
        .ok_or_else(protocol)?
        .iter()
        .map(|value| value.as_str().ok_or_else(protocol).and_then(unhex))
        .collect::<Result<Vec<_>>>()?;
    let mut seen_fds = std::collections::BTreeSet::new();
    spec.excluded_fds = field(value, "excluded_fds")?
        .as_array()
        .ok_or_else(protocol)?
        .iter()
        .map(|value| {
            let fd = value
                .as_i64()
                .and_then(|fd| i32::try_from(fd).ok())
                .filter(|fd| *fd > 2)
                .ok_or_else(protocol)?;
            if !seen_fds.insert(fd) {
                return Err(protocol());
            }
            // SAFETY: the gate transfers ownership of each inherited sentinel
            // to this one spec. The request schema rejects duplicate fd numbers.
            Ok(unsafe { std::os::fd::OwnedFd::from_raw_fd(fd) })
        })
        .collect::<Result<Vec<_>>>()?;
    let runtime = tokio::runtime::Builder::new_current_thread()
        .enable_time()
        .enable_io()
        .build()
        .map_err(|_| Failure::exception("UnverifiedDomain", "process.runtime"))?;
    let cancel = process_io::CancelSignal::default();
    if value.get("cancel_before").and_then(Control::as_bool) == Some(true) {
        cancel.cancel();
    }
    let cancel_after = value.get("cancel_after_ms").and_then(Control::as_u64);
    let result = if let Some(milliseconds) = cancel_after {
        runtime.block_on(async move {
            let waiter = cancel.clone();
            let task = tokio::spawn(async move {
                tokio::time::sleep(std::time::Duration::from_millis(milliseconds)).await;
                waiter.cancel();
            });
            let result = process_io::run_once(spec, cancel).await;
            task.abort();
            let _ = task.await;
            result
        })
    } else {
        runtime.block_on(process_io::run_once(spec, cancel))
    };
    Ok(result)
}

fn process(value: &Control) -> Result<Control> {
    Ok(completion_control(process_completion(value)?))
}

fn interpret(value: &Control, protocol_kind: Protocol) -> Result<Control> {
    let operation = if value.get("operation").is_some() {
        operation(value, protocol_kind == Protocol::LineJsonV2)?
    } else {
        Operation::Invoke
    };
    let completion = process_completion(value)?;
    let legacy_policy = if protocol_kind == Protocol::LegacyV1 {
        policy(value)?
    } else {
        PythonPolicy::default()
    };
    let outcome = line_json::interpret_attempt(protocol_kind, operation, completion, legacy_policy)
        .map_err(wire_failure)?;
    use line_json::WireAnswer;
    use pg_agent_pump::types::DispatchOutcome;
    fn answer(value: &WireAnswer) -> (&'static str, Option<&'static str>) {
        match value {
            WireAnswer::Success(_) => ("success", None),
            WireAnswer::KnownError { .. } => ("known_error", None),
            WireAnswer::Unknown(reason) => ("unknown", Some(*reason)),
        }
    }
    match outcome {
        DispatchOutcome::Responded { facts, .. } => {
            let (classification, reason) = answer(&facts.answer);
            Ok(json!({"outcome":"responded","classification":classification,"reason":reason}))
        }
        DispatchOutcome::KnownNotSent { reason, .. } => {
            Ok(json!({"outcome":"known_not_sent","classification":"not_started","reason":reason}))
        }
        DispatchOutcome::SendUncertain {
            reason,
            available_facts,
            ..
        } => {
            let (classification, answer_reason) = available_facts
                .as_ref()
                .map(|facts| answer(&facts.answer))
                .unwrap_or(("unknown", None));
            Ok(
                json!({"outcome":"send_uncertain","classification":classification,"reason":answer_reason.or(Some(reason.as_str()))}),
            )
        }
    }
}

fn run(request: &Control) -> Result<Control> {
    let op = string(request, "op")?;
    let value = field(request, "input")?;
    match op {
        "wire.v1.build" => build(value, Protocol::LegacyV1),
        "wire.v2.build" => build(value, Protocol::LineJsonV2),
        "wire.v1.classify" => classify(value, Protocol::LegacyV1),
        "wire.v2.classify" => classify(value, Protocol::LineJsonV2),
        "process.run" | "process.common" => process(value),
        "wire.v1.interpret" => interpret(value, Protocol::LegacyV1),
        "wire.v2.interpret" => interpret(value, Protocol::LineJsonV2),
        _ => Err(protocol()),
    }
}

fn response(request: &Control) -> Control {
    let id = request.get("case_id").and_then(Control::as_str);
    match run(request) {
        Ok(data) => json!({"case_id":id,"ok":true,"data":data}),
        Err(error) => json!({
            "case_id":id,
            "ok":false,
            "failure":{
                "class":error.class,
                "reason":error.reason,
                "stage":error.stage,
                "path_points":error.path,
                "rule":error.rule,
            },
        }),
    }
}

#[test]
#[ignore = "B2 development stream; requires owned files and external bounded guard"]
fn b2_contract_stream() {
    let (Ok(request), Ok(response_file)) = (
        std::env::var("V25_B2_REQUEST_FILE"),
        std::env::var("V25_B2_RESPONSE_FILE"),
    ) else {
        panic!("B2 owned request/response files are required");
    };
    use std::os::unix::fs::OpenOptionsExt;
    let source = std::fs::File::open(request).expect("B2 owned request file");
    let mut sink = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(response_file)
        .expect("B2 exclusive response file");
    let mut total = 0usize;
    let mut reader = io::BufReader::new(source);
    loop {
        let mut line = Vec::new();
        let read = reader
            .read_until(b'\n', &mut line)
            .expect("B2 owned input read");
        if read == 0 {
            break;
        }
        assert!(
            line.len() <= 16 * 1024 * 1024 && line.ends_with(b"\n"),
            "B2 request frame budget/LF"
        );
        line.pop();
        let request: Control = serde_json::from_slice(&line).expect("B2 owned protocol JSON");
        let raw = serde_json::to_vec(&response(&request)).expect("B2 response serialization");
        total += raw.len() + 1;
        assert!(
            raw.len() <= 16 * 1024 * 1024 && total <= 512 * 1024 * 1024,
            "B2 response budget"
        );
        sink.write_all(&raw).expect("B2 response write");
        sink.write_all(b"\n").expect("B2 response LF");
    }
    sink.sync_all().expect("B2 response sync");
}
