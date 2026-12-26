//! Legacy line-json v1 and strict line-json.v2, deliberately separated.
//!
//! This module is pure: it owns no process, environment, registry, database or
//! journal handle. Python business values never pass through serde_json or J.
use crate::canonical::{CodecError, CompactValue, PythonPolicy, PythonValue, PythonView};
use crate::process_io::{InterruptionReason, ProcessCompletion, ProcessFacts};
use crate::types::{DispatchOutcome, ExactInteger};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Protocol {
    LegacyV1,
    LineJsonV2,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Operation {
    Prepare,
    Invoke,
    Release,
    Inspect,
}

impl Operation {
    pub fn name(self) -> &'static str {
        match self {
            Self::Prepare => "prepare",
            Self::Invoke => "invoke",
            Self::Release => "release",
            Self::Inspect => "inspect",
        }
    }

    pub fn parse_name(value: &str) -> Option<Self> {
        match value {
            "prepare" => Some(Self::Prepare),
            "invoke" => Some(Self::Invoke),
            "release" => Some(Self::Release),
            "inspect" => Some(Self::Inspect),
            _ => None,
        }
    }

    pub fn parse(value: PythonView<'_>) -> Option<Self> {
        let points = value.codepoints()?;
        Self::parse_name(
            &points
                .iter()
                .map(|p| char::from_u32(*p))
                .collect::<Option<String>>()?,
        )
    }
}

#[derive(Debug)]
pub enum WireError {
    Preflight(&'static str),
    Codec {
        stage: &'static str,
        error: CodecError,
    },
    Resource {
        stage: &'static str,
        error: CodecError,
    },
    BindingUnavailable(&'static str),
    ResultContract {
        stage: &'static str,
        failure: crate::schema::Failure,
    },
    CleanupNotProven,
}

#[derive(Clone, Debug)]
pub struct BuiltFrame {
    pub operation: Operation,
    pub bytes: Vec<u8>,
}

#[derive(Clone, Debug)]
pub struct ParsedFrame {
    pub classification: &'static str,
    pub decoded: Option<PythonValue>,
}

#[derive(Debug)]
pub enum WireAnswer {
    Success(PythonValue),
    KnownError {
        code: PythonValue,
        message: PythonValue,
    },
    Unknown(&'static str),
}

#[derive(Debug)]
pub struct WireInvocation {
    pub answer: WireAnswer,
    pub started: bool,
    pub facts: Option<ProcessFacts>,
    pub interpret_failure: Option<WireError>,
}

fn text_is(value: PythonView<'_>, expected: &str) -> bool {
    value
        .codepoints()
        .is_some_and(|points| points.iter().copied().eq(expected.chars().map(u32::from)))
}

fn key_set(value: PythonView<'_>, names: &[&str]) -> bool {
    value.object_items().is_some_and(|items| {
        let keys: Vec<_> = items.map(|(key, _)| key).collect();
        keys.len() == names.len()
            && keys.iter().all(|key| {
                names
                    .iter()
                    .any(|name| key.iter().copied().eq(name.chars().map(u32::from)))
            })
    })
}

fn owned(document: &PythonValue, view: PythonView<'_>) -> Result<PythonValue, WireError> {
    document.subtree(view).ok_or(WireError::BindingUnavailable(
        "canonical subtree provenance",
    ))
}

fn object(items: Vec<(&str, PythonValue)>) -> Result<PythonValue, WireError> {
    PythonValue::object(
        items
            .into_iter()
            .map(|(key, value)| (key.chars().map(u32::from).collect(), value))
            .collect(),
    )
    .map_err(|error| WireError::Codec {
        stage: "request.construct",
        error,
    })
}

fn string(points: &[u32]) -> Result<PythonValue, WireError> {
    PythonValue::from_text(points.to_vec()).map_err(|error| WireError::Codec {
        stage: "request.string",
        error,
    })
}

pub fn protocol(value: Option<PythonView<'_>>) -> Result<Protocol, WireError> {
    match value {
        None => Ok(Protocol::LegacyV1),
        Some(value) if value.number() == Some("1") => Ok(Protocol::LegacyV1),
        Some(value) if value.number() == Some("2") => Ok(Protocol::LineJsonV2),
        _ => Err(WireError::Preflight("protocol_mismatch")),
    }
}

fn valid_tool(value: PythonView<'_>) -> bool {
    let Some(points) = value.codepoints() else {
        return false;
    };
    (1..=128).contains(&points.len())
        && (b'a' as u32..=b'z' as u32).contains(&points[0])
        && points[1..].iter().all(|point| {
            (b'a' as u32..=b'z' as u32).contains(point)
                || (b'0' as u32..=b'9' as u32).contains(point)
                || [46, 95, 45].contains(point)
        })
        && !text_is(value, "agent.spawn")
}

fn build_request(
    version: Protocol,
    operation: Operation,
    reservation: PythonView<'_>,
    args: &PythonValue,
    tool: Option<PythonView<'_>>,
) -> Result<BuiltFrame, WireError> {
    let v2 = version == Protocol::LineJsonV2;
    let invalid = |legacy| WireError::Preflight(if v2 { "bad_request" } else { legacy });
    let reservation = reservation
        .codepoints()
        .filter(|points| !points.is_empty() && !points.contains(&0))
        .ok_or_else(|| invalid("reservation_invalid"))?;
    if args.view().object_items().is_none() {
        return Err(invalid("args_invalid"));
    }
    if v2
        && (if operation == Operation::Invoke {
            !tool.is_some_and(valid_tool)
        } else {
            // None means key absent. An explicit JSON null is still a present,
            // forbidden tool member for every non-invoke operation.
            tool.is_some()
        })
    {
        return Err(invalid("bad_request"));
    }
    let mut fields = vec![
        (
            "v",
            PythonValue::from_integer(if v2 { "2" } else { "1" }.into()).map_err(|error| {
                WireError::Codec {
                    stage: "request.version",
                    error,
                }
            })?,
        ),
        (
            "operation",
            string(&operation.name().chars().map(u32::from).collect::<Vec<_>>())?,
        ),
        ("reservation", string(reservation)?),
        ("args", args.clone()),
    ];
    if v2 && operation == Operation::Invoke {
        fields.push((
            "tool",
            string(
                tool.and_then(PythonView::codepoints)
                    .ok_or_else(|| invalid("bad_request"))?,
            )?,
        ));
    }
    let frame = object(fields)?;
    let encoded = if v2 {
        frame
            .view()
            .compact_value()
            .and_then(|value| value.canonical_bytes())
    } else {
        frame.canonical_bytes()
    };
    let mut raw = encoded.map_err(|error| {
        if error.error_class() == "resource"
            || error
                .python_failure
                .is_some_and(|failure| matches!(failure.error, "RecursionError" | "MemoryError"))
        {
            WireError::Resource {
                stage: "request.encode",
                error,
            }
        } else if v2 {
            invalid("bad_request")
        } else {
            WireError::Codec {
                stage: "request.encode",
                error,
            }
        }
    })?;
    raw.push(b'\n');
    // The complete frame, including its terminal LF, is bounded before any
    // process can be created. v1 uses a distinct reason; v2 uses bad_request.
    if raw.len() > crate::process_io::STDIN_LIMIT {
        return Err(invalid("request_too_large"));
    }
    Ok(BuiltFrame {
        operation,
        bytes: raw,
    })
}

pub fn build_v1(
    operation: Operation,
    reservation: PythonView<'_>,
    args: &PythonValue,
) -> Result<BuiltFrame, WireError> {
    build_request(Protocol::LegacyV1, operation, reservation, args, None)
}

pub fn build_v2(
    operation: Operation,
    reservation: PythonView<'_>,
    args: &PythonValue,
    tool: Option<PythonView<'_>>,
) -> Result<BuiltFrame, WireError> {
    build_request(Protocol::LineJsonV2, operation, reservation, args, tool)
}

/// CPython str.splitlines(), including VT/FF/FS/GS/RS/NEL and U+2028/U+2029.
/// U+001F is deliberately not a line boundary. A single trailing separator
/// does not manufacture an additional empty frame.
pub fn legacy_lines(text: &str) -> Vec<&str> {
    let mut lines = Vec::new();
    let mut start = 0;
    let mut chars = text.char_indices().peekable();
    while let Some((at, ch)) = chars.next() {
        if matches!(
            ch,
            '\n' | '\r'
                | '\u{000b}'
                | '\u{000c}'
                | '\u{001c}'
                | '\u{001d}'
                | '\u{001e}'
                | '\u{0085}'
                | '\u{2028}'
                | '\u{2029}'
        ) {
            lines.push(&text[start..at]);
            start = at + ch.len_utf8();
            if ch == '\r' && chars.peek().is_some_and(|(_, next)| *next == '\n') {
                if let Some((at, ch)) = chars.next() {
                    start = at + ch.len_utf8();
                }
            }
        }
    }
    if start < text.len() {
        lines.push(&text[start..]);
    }
    lines
}

fn python_whitespace(ch: char) -> bool {
    matches!(ch, '\t'..='\r' | '\u{001c}'..='\u{0020}' | '\u{0085}' | '\u{00a0}' | '\u{1680}' | '\u{2000}'..='\u{200a}' | '\u{2028}' | '\u{2029}' | '\u{202f}' | '\u{205f}' | '\u{3000}')
}

fn reject(reason: &'static str) -> ParsedFrame {
    ParsedFrame {
        classification: reason,
        decoded: None,
    }
}

fn decoded(classification: &'static str, value: PythonValue) -> ParsedFrame {
    ParsedFrame {
        classification,
        decoded: Some(value),
    }
}

fn resource(error: &CodecError) -> bool {
    error.error_class() == "resource"
        || error
            .python_failure
            .is_some_and(|failure| matches!(failure.error, "RecursionError" | "MemoryError"))
}

fn legacy_parse_error(stage: &'static str, error: CodecError) -> Result<ParsedFrame, WireError> {
    if error
        .python_failure
        .is_some_and(|failure| failure.error == "JSONDecodeError")
    {
        Ok(reject("bad_frame"))
    } else if resource(&error) {
        Err(WireError::Resource { stage, error })
    } else {
        Err(WireError::Codec { stage, error })
    }
}

/// Decode an already decoded Python str through an explicit UTF32BE transport.
/// The transport BOM is removed by the original decoder; an original leading
/// U+FEFF remains data and is rejected by json.loads. Lone surrogates survive.
fn inner_python_string(points: &[u32], policy: PythonPolicy) -> Result<PythonValue, CodecError> {
    let mut raw = Vec::with_capacity(points.len().saturating_mul(4).saturating_add(4));
    raw.extend_from_slice(&[0, 0, 0xfe, 0xff]);
    for point in points {
        raw.extend_from_slice(&point.to_be_bytes());
    }
    PythonValue::parse(&raw, policy)
}

pub fn classify_v1(
    raw: &[u8],
    exit_code: i32,
    policy: PythonPolicy,
) -> Result<ParsedFrame, WireError> {
    if !matches!(exit_code, 0 | 3) {
        return Ok(reject("abnormal_exit"));
    }
    let Ok(text) = std::str::from_utf8(raw) else {
        return Ok(reject("stdout_not_utf8"));
    };
    let lines = legacy_lines(text);
    if lines.is_empty() || lines[0].trim_matches(python_whitespace).is_empty() {
        return Ok(reject("eof"));
    }
    if lines.len() > 1 {
        return Ok(reject("extra_frame"));
    }
    let outer = match PythonValue::parse_utf8(lines[0].as_bytes(), policy) {
        Ok(value) => value,
        Err(error) => return legacy_parse_error("v1.outer_loads", error),
    };
    let view = outer.view();
    if view.object_items().is_none() {
        return Ok(reject("bad_frame"));
    }
    if exit_code == 0 {
        if !key_set(view, &["ok", "result"])
            || view.member("ok").and_then(PythonView::boolean) != Some(true)
        {
            return Ok(reject("bad_frame"));
        }
        let Some(points) = view.member("result").and_then(PythonView::codepoints) else {
            return Ok(reject("bad_frame"));
        };
        let result = match inner_python_string(points, policy) {
            Ok(value) => value,
            Err(error) => return legacy_parse_error("v1.inner_loads", error),
        };
        if result.view().object_items().is_none() {
            return Ok(reject("bad_frame"));
        }
        Ok(decoded("success", result))
    } else {
        if !key_set(view, &["ok", "error", "message"])
            || view.member("ok").and_then(PythonView::boolean) != Some(false)
        {
            return Ok(reject("bad_frame"));
        }
        let Some(code) = view
            .member("error")
            .filter(|value| value.codepoints().is_some_and(|text| !text.is_empty()))
        else {
            return Ok(reject("bad_frame"));
        };
        let Some(message) = view
            .member("message")
            .filter(|value| value.codepoints().is_some())
        else {
            return Ok(reject("bad_frame"));
        };
        Ok(decoded(
            "known_error",
            object(vec![
                ("code", owned(&outer, code)?),
                ("message", owned(&outer, message)?),
            ])?,
        ))
    }
}

fn validate_v2_error(error: &PythonValue) -> Result<bool, WireError> {
    let value = crate::schema::Value::from_python(error.clone()).map_err(|failure| {
        if failure.is_resource() {
            WireError::ResultContract {
                stage: "v2.error.results",
                failure,
            }
        } else {
            WireError::BindingUnavailable("schema::Value::from_python")
        }
    })?;
    match crate::tool_results::assert_error(value.view()) {
        Ok(()) => Ok(true),
        Err(failure) if failure.is_resource() => Err(WireError::ResultContract {
            stage: "v2.error.assert_error",
            failure,
        }),
        Err(_) => Ok(false),
    }
}

pub fn classify_v2(
    raw: &[u8],
    operation: Operation,
    exit_code: i32,
) -> Result<ParsedFrame, WireError> {
    if !matches!(exit_code, 0 | 3) {
        return Ok(reject("abnormal_exit"));
    }
    if raw.is_empty() {
        return Ok(reject("eof"));
    }
    let Ok(text) = std::str::from_utf8(raw) else {
        return Ok(reject("stdout_not_utf8"));
    };
    let lf_count = raw.iter().filter(|byte| **byte == b'\n').count();
    if lf_count > 1 {
        return Ok(reject("extra_frame"));
    }
    if lf_count != 1 || !raw.ends_with(b"\n") || text.starts_with('\u{feff}') {
        return Ok(reject("bad_frame"));
    }
    let body = text[..text.len() - 1].trim_matches([' ', '\t', '\r']);
    let strict = match CompactValue::parse(body.as_bytes()) {
        Ok(value) => value,
        Err(error) if resource(&error) => {
            return Err(WireError::Resource {
                stage: "v2.J",
                error,
            });
        }
        Err(_) => return Ok(reject("bad_frame")),
    };
    let document = strict.into_python();
    let view = document.view();
    if view.object_items().is_none() {
        return Ok(reject("bad_frame"));
    }
    if view.member("v").and_then(PythonView::number) != Some("2") {
        return Ok(reject("version_mismatch"));
    }
    let Some(ok) = view.member("ok").and_then(PythonView::boolean) else {
        return Ok(reject("bad_frame"));
    };
    if ok {
        if exit_code != 0 || !key_set(view, &["ok", "v", "result"]) {
            return Ok(reject("bad_frame"));
        }
        let Some(result) = view
            .member("result")
            .filter(|value| value.object_items().is_some())
        else {
            return Ok(reject("bad_frame"));
        };
        let valid = match operation {
            Operation::Invoke => {
                (key_set(result, &["value"]) || key_set(result, &["value", "meta"]))
                    && result
                        .member("meta")
                        .is_none_or(|meta| meta.object_items().is_some())
            }
            Operation::Prepare => {
                key_set(result, &["prepared"])
                    && result.member("prepared").and_then(PythonView::boolean) == Some(true)
            }
            Operation::Release => {
                key_set(result, &["released"])
                    && result.member("released").and_then(PythonView::boolean) == Some(true)
            }
            Operation::Inspect => {
                key_set(result, &["observed"])
                    && result
                        .member("observed")
                        .is_some_and(|value| text_is(value, "known") || text_is(value, "absent"))
            }
        };
        return if valid {
            Ok(decoded("success", owned(&document, result)?))
        } else {
            Ok(reject("bad_frame"))
        };
    }
    if exit_code != 3 || !key_set(view, &["ok", "v", "error"]) {
        return Ok(reject("bad_frame"));
    }
    let Some(error) = view.member("error") else {
        return Ok(reject("bad_frame"));
    };
    let error = owned(&document, error)?;
    if validate_v2_error(&error)? {
        Ok(decoded("known_error", error))
    } else {
        Ok(reject("bad_frame"))
    }
}

/// Compatibility name for the private draft's parser entry point.
pub fn parse_v1(
    raw: &[u8],
    exit_code: i32,
    policy: PythonPolicy,
) -> Result<ParsedFrame, WireError> {
    classify_v1(raw, exit_code, policy)
}

/// Compatibility name for the private draft's parser entry point. The released
/// B1 validator is now bound internally rather than supplied by an UNBOUND trait.
pub fn parse_v2(
    raw: &[u8],
    operation: Operation,
    exit_code: i32,
) -> Result<ParsedFrame, WireError> {
    classify_v2(raw, operation, exit_code)
}

fn invocation(
    answer: WireAnswer,
    facts: ProcessFacts,
    interpret_failure: Option<WireError>,
) -> WireInvocation {
    WireInvocation {
        answer,
        started: facts.spawn_called,
        facts: Some(facts),
        interpret_failure,
    }
}

/// Map terminal process facts to wire facts. Execution interrupts always win
/// over frame bytes; a valid-looking success frame cannot launder a signal,
/// timeout, output-limit breach or unverified cleanup into business success.
pub fn interpret_attempt(
    version: Protocol,
    operation: Operation,
    completion: ProcessCompletion,
    policy: PythonPolicy,
) -> Result<DispatchOutcome<WireInvocation>, WireError> {
    match completion {
        ProcessCompletion::NotStarted { reason, wall_ms } => Ok(DispatchOutcome::KnownNotSent {
            reason: reason.to_owned(),
            wall_ms: ExactInteger::from(wall_ms as i64),
        }),
        ProcessCompletion::CleanupUnverified {
            reason,
            facts,
            wall_ms,
        } => Ok(DispatchOutcome::SendUncertain {
            reason: reason.to_owned(),
            available_facts: facts
                .map(|facts| invocation(WireAnswer::Unknown("cleanup_unverified"), facts, None)),
            wall_ms: ExactInteger::from(wall_ms as i64),
        }),
        ProcessCompletion::Interrupted { reason, facts } => {
            let wall_ms = ExactInteger::from(facts.wall_ms as i64);
            let reason_name = match reason {
                InterruptionReason::Timeout => "timeout",
                InterruptionReason::Cancelled => "cancelled",
                InterruptionReason::StdoutLimit => "stdout_limit",
                InterruptionReason::StderrLimit => "stderr_limit",
                InterruptionReason::IoFailure => "io_failure",
            };
            Ok(DispatchOutcome::SendUncertain {
                reason: reason_name.to_owned(),
                available_facts: Some(invocation(WireAnswer::Unknown(reason_name), facts, None)),
                wall_ms,
            })
        }
        ProcessCompletion::Exited(facts) => {
            let wall_ms = ExactInteger::from(facts.wall_ms as i64);
            if !facts.cleanup.complete {
                return Err(WireError::CleanupNotProven);
            }
            let code = match (facts.returncode, facts.signal) {
                (Some(code), None) => code,
                _ => {
                    return Ok(DispatchOutcome::Responded {
                        facts: invocation(WireAnswer::Unknown("abnormal_exit"), facts, None),
                        wall_ms,
                    });
                }
            };
            if !matches!(code, 0 | 3) {
                return Ok(DispatchOutcome::Responded {
                    facts: invocation(WireAnswer::Unknown("abnormal_exit"), facts, None),
                    wall_ms,
                });
            }
            let parsed = match version {
                Protocol::LegacyV1 => classify_v1(&facts.stdout, code, policy),
                Protocol::LineJsonV2 => classify_v2(&facts.stdout, operation, code),
            };
            let parsed = match parsed {
                Ok(parsed) => parsed,
                Err(
                    error @ (WireError::Codec { .. }
                    | WireError::Resource { .. }
                    | WireError::ResultContract { .. }),
                ) => {
                    return Ok(DispatchOutcome::Responded {
                        facts: invocation(
                            WireAnswer::Unknown("wire_interpretation_failed"),
                            facts,
                            Some(error),
                        ),
                        wall_ms,
                    });
                }
                Err(error) => return Err(error),
            };
            let answer = match parsed.classification {
                "success" => WireAnswer::Success(
                    parsed
                        .decoded
                        .ok_or(WireError::BindingUnavailable("success payload"))?,
                ),
                "known_error" => {
                    let decoded = parsed
                        .decoded
                        .ok_or(WireError::BindingUnavailable("error payload"))?;
                    WireAnswer::KnownError {
                        code: decoded
                            .member("code")
                            .ok_or(WireError::BindingUnavailable("error.code"))?,
                        message: decoded
                            .member("message")
                            .ok_or(WireError::BindingUnavailable("error.message"))?,
                    }
                }
                reason => WireAnswer::Unknown(reason),
            };
            Ok(DispatchOutcome::Responded {
                facts: invocation(answer, facts, None),
                wall_ms,
            })
        }
    }
}
