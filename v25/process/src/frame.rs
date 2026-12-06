//! Strict line-json invoke request/response frames for v25-process-invoke-v1.

use std::error::Error;
use std::fmt;

use v25_core::strict_json::{
    JsonObject, JsonValue, ParseLimits, SafeInteger, parse_bytes_with_limits,
};

use crate::descriptor::{ProcessDescriptorV1, validate_tool};

pub const REQUEST_MAX_BYTES: usize = 1024 * 1024;
pub const RESPONSE_MAX_BYTES: usize = 64 * 1024;
pub const STDERR_RETAINED_BYTES: usize = 16 * 1024;

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct FrameError {
    message: String,
}

impl FrameError {
    pub fn new(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
        }
    }

    pub fn as_str(&self) -> &str {
        &self.message
    }
}

impl fmt::Display for FrameError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(&self.message)
    }
}

impl Error for FrameError {}

fn error<T>(message: impl Into<String>) -> Result<T, FrameError> {
    Err(FrameError::new(message))
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct InvokeRequest {
    reservation: String,
    tool: String,
    args: JsonObject,
}

impl InvokeRequest {
    pub fn new(
        descriptor: &ProcessDescriptorV1,
        reservation: impl Into<String>,
        args: JsonObject,
    ) -> Result<Self, FrameError> {
        let this = Self {
            reservation: reservation.into(),
            tool: descriptor.tool().to_owned(),
            args,
        };
        validate_reservation(&this.reservation)?;
        validate_tool(&this.tool).map_err(|err| FrameError::new(err.as_str()))?;
        descriptor
            .validate_args(&this.args)
            .map_err(|err| FrameError::new(err.as_str()))?;
        Ok(this)
    }

    pub fn reservation(&self) -> &str {
        &self.reservation
    }

    pub fn tool(&self) -> &str {
        &self.tool
    }

    pub fn args(&self) -> &JsonObject {
        &self.args
    }

    pub fn canonical_value(&self) -> JsonValue {
        JsonValue::Object(JsonObject::from([
            ("args".to_owned(), JsonValue::Object(self.args.clone())),
            (
                "operation".to_owned(),
                JsonValue::String("invoke".to_owned()),
            ),
            (
                "reservation".to_owned(),
                JsonValue::String(self.reservation.clone()),
            ),
            ("tool".to_owned(), JsonValue::String(self.tool.clone())),
            ("v".to_owned(), safe_integer(2)),
        ]))
    }

    pub fn encode(&self) -> Result<Vec<u8>, FrameError> {
        let mut bytes = self.canonical_value().canonical_bytes();
        bytes.push(b'\n');
        if bytes.len() > REQUEST_MAX_BYTES {
            return error("invoke request exceeds 1 MiB wire cap");
        }
        Ok(bytes)
    }
}

pub fn encode_invoke_request(
    descriptor: &ProcessDescriptorV1,
    reservation: impl Into<String>,
    args: JsonObject,
) -> Result<Vec<u8>, FrameError> {
    InvokeRequest::new(descriptor, reservation, args)?.encode()
}

pub fn decode_invoke_request(
    wire_bytes: &[u8],
    descriptor: &ProcessDescriptorV1,
) -> Result<InvokeRequest, FrameError> {
    let frame = extract_single_lf_frame(wire_bytes, REQUEST_MAX_BYTES)?;
    let value = parse_frame(frame, request_parse_limits())?;
    if value.canonical_bytes() != frame {
        return error("invoke request must be canonical JSON plus one LF");
    }
    let object = as_object(&value, "invoke request")?;
    exact_keys(object, &["args", "operation", "reservation", "tool", "v"])?;
    expect_integer(object, "v", 2)?;
    expect_string_constant(object, "operation", "invoke")?;
    let reservation = expect_string(object, "reservation")?.to_owned();
    validate_reservation(&reservation)?;
    let tool = expect_string(object, "tool")?.to_owned();
    if tool != descriptor.tool() {
        return error("invoke request tool does not match descriptor");
    }
    validate_tool(&tool).map_err(|err| FrameError::new(err.as_str()))?;
    let args = as_object_field(object, "args")?.clone();
    descriptor
        .validate_args(&args)
        .map_err(|err| FrameError::new(err.as_str()))?;
    InvokeRequest::new(descriptor, reservation, args)
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum InvokeResponse {
    Success {
        value: JsonValue,
        wall_ms: Option<u64>,
    },
    TypedError {
        code: String,
        message: String,
    },
}

pub fn decode_response_frame(wire_bytes: &[u8]) -> Result<InvokeResponse, FrameError> {
    let frame = extract_single_lf_frame(wire_bytes, RESPONSE_MAX_BYTES)?;
    let value = parse_frame(frame, response_parse_limits())?;
    let object = as_object(&value, "invoke response")?;
    let ok = match object.get("ok") {
        Some(JsonValue::Bool(ok)) => *ok,
        _ => return error("response ok must be boolean"),
    };
    expect_integer(object, "v", 2)?;
    if ok {
        exact_keys(object, &["ok", "result", "v"])?;
        let result = as_object_field(object, "result")?;
        if result.len() == 1 {
            if !result.contains_key("value") {
                return error("success result key closure mismatch");
            }
        } else if result.len() == 2 {
            exact_keys(result, &["meta", "value"])?;
        } else {
            return error("success result key closure mismatch");
        }
        let value = result
            .get("value")
            .expect("success result closure checked value")
            .clone();
        let wall_ms = parse_meta(result.get("meta"))?;
        Ok(InvokeResponse::Success { value, wall_ms })
    } else {
        exact_keys(object, &["error", "ok", "v"])?;
        let error_object = as_object_field(object, "error")?;
        exact_keys(error_object, &["code", "message"])?;
        let code = expect_string(error_object, "code")?.to_owned();
        validate_error_code(&code)?;
        let message = expect_string(error_object, "message")?.to_owned();
        if message.len() > 1024 {
            return error("error message exceeds 1024 UTF-8 bytes");
        }
        Ok(InvokeResponse::TypedError { code, message })
    }
}

pub fn validate_reservation(value: &str) -> Result<(), FrameError> {
    let bytes = value.as_bytes();
    if bytes.is_empty() || bytes.len() > 256 {
        return error("reservation must be 1..256 bytes");
    }
    if !bytes[0].is_ascii_alphanumeric() {
        return error("reservation must start with ascii alphanumeric");
    }
    if !bytes[1..].iter().all(|byte| {
        byte.is_ascii_alphanumeric() || matches!(byte, b'.' | b'_' | b':' | b'@' | b'-')
    }) {
        return error("reservation contains a character outside the profile regex");
    }
    Ok(())
}

fn validate_error_code(value: &str) -> Result<(), FrameError> {
    let bytes = value.as_bytes();
    if bytes.is_empty() || bytes.len() > 64 {
        return error("error code must be 1..64 bytes");
    }
    if !bytes[0].is_ascii_lowercase() {
        return error("error code must start with lowercase ascii letter");
    }
    if !bytes[1..]
        .iter()
        .all(|byte| byte.is_ascii_lowercase() || byte.is_ascii_digit() || *byte == b'_')
    {
        return error("error code contains a character outside the profile regex");
    }
    Ok(())
}

fn parse_meta(value: Option<&JsonValue>) -> Result<Option<u64>, FrameError> {
    let Some(value) = value else {
        return Ok(None);
    };
    let JsonValue::Object(meta) = value else {
        return error("meta must be an object");
    };
    if meta.is_empty() {
        return Ok(None);
    }
    exact_keys(meta, &["wall_ms"])?;
    match meta.get("wall_ms") {
        Some(JsonValue::Integer(wall_ms)) if wall_ms.as_i64() >= 0 => {
            Ok(Some(wall_ms.as_i64() as u64))
        }
        _ => error("meta.wall_ms must be a non-negative safe integer"),
    }
}

fn extract_single_lf_frame(bytes: &[u8], max_bytes: usize) -> Result<&[u8], FrameError> {
    if bytes.len() > max_bytes {
        return error("wire frame exceeds byte cap");
    }
    if !bytes.ends_with(b"\n") {
        return error("wire frame is missing terminal LF");
    }
    let frame = &bytes[..bytes.len() - 1];
    if frame.is_empty() {
        return error("wire frame is empty");
    }
    if frame.contains(&b'\n') {
        return error("wire frame contains extra lines");
    }
    Ok(frame)
}

fn parse_frame(bytes: &[u8], limits: ParseLimits) -> Result<JsonValue, FrameError> {
    parse_bytes_with_limits(bytes, limits)
        .map_err(|err| FrameError::new(format!("strict frame JSON invalid: {err}")))
}

const fn request_parse_limits() -> ParseLimits {
    ParseLimits::process_invoke_v1()
}

const fn response_parse_limits() -> ParseLimits {
    ParseLimits::new(RESPONSE_MAX_BYTES, 64, 1024, 4096)
}

fn as_object<'a>(value: &'a JsonValue, context: &str) -> Result<&'a JsonObject, FrameError> {
    match value {
        JsonValue::Object(object) => Ok(object),
        _ => error(format!("{context} must be a JSON object")),
    }
}

fn as_object_field<'a>(
    object: &'a JsonObject,
    field: &'static str,
) -> Result<&'a JsonObject, FrameError> {
    as_object(
        object
            .get(field)
            .ok_or_else(|| FrameError::new(format!("missing {field}")))?,
        field,
    )
}

fn exact_keys(object: &JsonObject, expected: &[&str]) -> Result<(), FrameError> {
    if object.len() != expected.len() {
        return error("object key closure mismatch");
    }
    for key in expected {
        if !object.contains_key(*key) {
            return error("object key closure mismatch");
        }
    }
    Ok(())
}

fn expect_string<'a>(object: &'a JsonObject, field: &str) -> Result<&'a str, FrameError> {
    match object.get(field) {
        Some(JsonValue::String(value)) => Ok(value),
        _ => error(format!("{field} must be a string")),
    }
}

fn expect_string_constant(
    object: &JsonObject,
    field: &str,
    expected: &str,
) -> Result<(), FrameError> {
    if expect_string(object, field)? != expected {
        return error(format!("{field} has wrong constant value"));
    }
    Ok(())
}

fn expect_integer(object: &JsonObject, field: &str, expected: i64) -> Result<(), FrameError> {
    match object.get(field) {
        Some(JsonValue::Integer(value)) if value.as_i64() == expected => Ok(()),
        _ => error(format!("{field} must be integer {expected}")),
    }
}

fn safe_integer(value: i64) -> JsonValue {
    JsonValue::Integer(SafeInteger::new(value).expect("small integer is safe"))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::descriptor::{ArgType, ArgsSchema, ProcessLimits};
    use std::collections::BTreeMap;
    use v25_core::types::ArtifactMode;

    fn descriptor() -> ProcessDescriptorV1 {
        ProcessDescriptorV1::new(
            ArtifactMode::Script,
            "approval-1",
            "fixture.tool",
            "/usr/bin/python3",
            "/private/tmp/artifact.py",
            "/private/tmp",
            BTreeMap::new(),
            ProcessLimits {
                timeout_ms: 1_000,
                stdout_bytes: RESPONSE_MAX_BYTES as u64,
                stderr_bytes: STDERR_RETAINED_BYTES as u64,
                max_action_deadline_ms: 900,
                cleanup_margin_ms: 100,
            },
            ArgsSchema::new(
                vec!["input".to_owned()],
                BTreeMap::from([
                    ("input".to_owned(), ArgType::Any),
                    ("mode".to_owned(), ArgType::String),
                ]),
            )
            .expect("schema"),
        )
        .expect("descriptor")
    }

    fn args() -> JsonObject {
        JsonObject::from([(
            "input".to_owned(),
            JsonValue::Object(JsonObject::from([(
                "case".to_owned(),
                JsonValue::String("ok".to_owned()),
            )])),
        )])
    }

    #[test]
    fn request_round_trip_is_canonical_and_digest_sensitive() {
        let descriptor = descriptor();
        let wire = encode_invoke_request(&descriptor, "v25:exec:1", args()).expect("encode");
        assert!(wire.ends_with(b"\n"));
        assert!(!wire[..wire.len() - 1].contains(&b'\n'));
        let decoded = decode_invoke_request(&wire, &descriptor).expect("decode");
        assert_eq!(decoded.reservation(), "v25:exec:1");
        assert_eq!(decoded.tool(), "fixture.tool");
        let noncanonical = br#"{"v":2,"operation":"invoke","reservation":"v25:exec:1","tool":"fixture.tool","args":{"input":{}}}
"#;
        assert!(decode_invoke_request(noncanonical, &descriptor).is_err());
    }

    #[test]
    fn request_rejects_closure_and_reservation_violations() {
        let descriptor = descriptor();
        let mut unknown = args();
        unknown.insert("unknown".to_owned(), JsonValue::Null);
        assert!(encode_invoke_request(&descriptor, "v25:exec:1", unknown).is_err());
        assert!(encode_invoke_request(&descriptor, "", args()).is_err());
        assert!(encode_invoke_request(&descriptor, "/bad", args()).is_err());
    }

    #[test]
    fn response_success_meta_optional_and_wall_ms_bounded() {
        let without_meta = decode_response_frame(
            br#"{"v":2,"ok":true,"result":{"value":{"x":1}}}
"#,
        )
        .expect("without meta");
        assert!(matches!(
            without_meta,
            InvokeResponse::Success { wall_ms: None, .. }
        ));
        let with_meta = decode_response_frame(
            br#"{"v":2,"ok":true,"result":{"value":null,"meta":{"wall_ms":1}}}
"#,
        )
        .expect("with meta");
        assert!(matches!(
            with_meta,
            InvokeResponse::Success {
                wall_ms: Some(1),
                ..
            }
        ));
        assert!(
            decode_response_frame(
                br#"{"v":2,"ok":true,"result":{"value":null,"meta":{"wall_ms":-1}}}
"#,
            )
            .is_err()
        );
        assert!(
            decode_response_frame(
                br#"{"v":2,"ok":true,"result":{"value":null,"meta":{"extra":1}}}
"#,
            )
            .is_err()
        );
    }

    #[test]
    fn response_typed_error_shape() {
        let response = decode_response_frame(
            br#"{"v":2,"ok":false,"error":{"code":"typed_error","message":"bounded"}}
"#,
        )
        .expect("typed error");
        assert!(matches!(
            response,
            InvokeResponse::TypedError { ref code, ref message }
                if code == "typed_error" && message == "bounded"
        ));
        assert!(
            decode_response_frame(
                br#"{"v":2,"ok":false,"error":{"code":"Bad","message":"bounded"}}
"#,
            )
            .is_err()
        );
    }

    #[test]
    fn response_rejects_eof_extra_frame_blank_line_and_bad_shapes() {
        assert!(decode_response_frame(b"").is_err());
        assert!(decode_response_frame(br#"{"v":2,"ok":true,"result":{"value":null}}"#).is_err());
        assert!(
            decode_response_frame(
                br#"{"v":2,"ok":true,"result":{"value":null}}
{"v":2,"ok":true,"result":{"value":null}}
"#,
            )
            .is_err()
        );
        assert!(
            decode_response_frame(
                br#"{"v":2,"ok":true,"result":{"value":null}}

"#,
            )
            .is_err()
        );
        assert!(decode_response_frame(b"not json\n").is_err());
        assert!(decode_response_frame(b"\xef\xbb\xbf{}\n").is_err());
        assert!(decode_response_frame(b"\xff\n").is_err());
        assert!(decode_response_frame(b"[]\n").is_err());
        assert!(
            decode_response_frame(
                br#"{"v":3,"ok":true,"result":{"value":null}}
"#
            )
            .is_err()
        );
        assert!(
            decode_response_frame(
                br#"{"v":2,"ok":"true","result":{"value":null}}
"#
            )
            .is_err()
        );
        assert!(
            decode_response_frame(
                br#"{"v":2,"ok":true,"result":{"value":null},"extra":1}
"#
            )
            .is_err()
        );
    }

    #[test]
    fn response_rejects_strict_json_numeric_and_duplicate_negatives() {
        for frame in [
            br#"{"v":2,"v":2,"ok":true,"result":{"value":null}}
"#
            .as_slice(),
            br#"{"v":2,"ok":true,"result":{"value":1.0}}
"#
            .as_slice(),
            br#"{"v":2,"ok":true,"result":{"value":9007199254740992}}
"#
            .as_slice(),
            br#"{"v":2,"ok":true,"result":{"value":-0}}
"#
            .as_slice(),
            br#"{"v":2,"ok":true,"result":{"value":NaN}}
"#
            .as_slice(),
            br#"{"v":2,"ok":true,"result":{"value":"\ud800"}}
"#
            .as_slice(),
        ] {
            assert!(decode_response_frame(frame).is_err());
        }
    }
}
