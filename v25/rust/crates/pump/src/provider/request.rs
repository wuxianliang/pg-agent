use std::collections::BTreeSet;
use std::str::FromStr;

use bigdecimal::num_bigint::BigInt;

use crate::canonical::PythonValue;
use crate::provider::tools::{ToolMapFailure, ToolNameMap, build_tool_map};
use crate::types::ExactInteger;

pub type EffectInput = PythonValue;
pub type Message = PythonValue;
pub type ProviderPins = [PythonValue];

pub const MODEL: &str = "deepseek-flash";
pub const ENDPOINT: &str = "https://api.deepseek.com/chat/completions";
pub const TIMEOUT_MAX_S: f64 = 239.0;
pub const DEFAULT_COMPLETION_CAP: u64 = 256;
pub const MAX_COMPLETION_CAP: u64 = 512;
pub const FRAMING_MARGIN: u64 = 256;
pub const ADMISSION_GRACE_MS: u64 = 5000;

#[derive(Clone, Debug, PartialEq)]
pub struct AdapterConfig {
    pub credentials_present: bool,
    pub body_byte_ceiling: Option<u64>,
    pub timeout_s: f64,
}

#[derive(Debug)]
pub struct PreparedCall {
    pub body: PythonValue,
    pub request_bytes: Vec<u8>,
    pub messages: Vec<Message>,
    pub reserve_tokens: ExactInteger,
    pub max_tokens: ExactInteger,
    pub estimate: u64,
    pub timeout_ms: u64,
    pub lease_ms: u64,
    pub admission_required: u64,
    pub tools: ToolNameMap,
    pub model: String,
    pub endpoint: String,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum KnownPreSendFailure {
    CredentialsAbsent,
    RequestInvalid,
    ReserveZero,
    InputMessagesMissing,
    InputMessagesInvalid,
    HistoryMissing,
    InstructionInvalid,
    ResponseInvalid,
    HistoryInvalid,
    HistoryMissingReasoning,
    HistoryDuplicateToolCallId,
    BodyTooLarge,
    MaxOutputTokensInvalid,
    ReserveInsufficient,
    PinInvalid,
    DescriptorInvalid,
    DuplicatePinKey,
    ToolNameCollision,
    TimeoutInvalid,
}

impl KnownPreSendFailure {
    pub fn reason(self) -> &'static str {
        match self {
            Self::CredentialsAbsent => "credentials_absent",
            Self::RequestInvalid => "request_invalid",
            Self::ReserveZero => "reserve_zero",
            Self::InputMessagesMissing => "input_messages_missing",
            Self::InputMessagesInvalid => "input_messages_invalid",
            Self::HistoryMissing => "history_missing",
            Self::InstructionInvalid => "instruction_invalid",
            Self::ResponseInvalid => "response_invalid",
            Self::HistoryInvalid => "history_invalid",
            Self::HistoryMissingReasoning => "history_missing_reasoning",
            Self::HistoryDuplicateToolCallId => "history_duplicate_tool_call_id",
            Self::BodyTooLarge => "body_too_large",
            Self::MaxOutputTokensInvalid => "max_output_tokens_invalid",
            Self::ReserveInsufficient => "reserve_insufficient",
            Self::PinInvalid => "pin_invalid",
            Self::DescriptorInvalid => "descriptor_invalid",
            Self::DuplicatePinKey => "duplicate_pin_key",
            Self::ToolNameCollision => "tool_name_collision",
            Self::TimeoutInvalid => "timeout_invalid",
        }
    }
}

fn object_key(key: &str) -> Vec<u32> {
    key.chars().map(u32::from).collect()
}

fn py_string(text: &str) -> PythonValue {
    PythonValue::from_text(text.chars().map(u32::from).collect()).expect("valid unicode string")
}

fn py_object(entries: Vec<(&str, PythonValue)>) -> PythonValue {
    PythonValue::object(
        entries
            .into_iter()
            .map(|(key, value)| (object_key(key), value))
            .collect(),
    )
    .expect("ascii object keys")
}

fn member(value: &PythonValue, key: &str) -> Option<PythonValue> {
    let child = value.view().member(key)?;
    value.subtree(child)
}

fn has_member(value: &PythonValue, key: &str) -> bool {
    value.view().member(key).is_some()
}

fn array_values(value: &PythonValue) -> Option<Vec<PythonValue>> {
    let items = value.view().array_items()?;
    items.map(|child| value.subtree(child)).collect()
}

fn python_dict_copy(value: &PythonValue) -> Option<PythonValue> {
    if value.category() == "dict" {
        return Some(value.clone());
    }
    if value.category() != "list" {
        return None;
    }
    let mut entries = Vec::new();
    for pair in array_values(value)? {
        let pair_values = array_values(&pair)?;
        if pair_values.len() != 2 {
            return None;
        }
        if let Some(key) = string_codepoints(&pair_values[0]) {
            entries.push((key, pair_values[1].clone()));
        }
    }
    PythonValue::object(entries).ok()
}

fn exact_integer(value: &PythonValue) -> Option<BigInt> {
    if value.category() != "int" {
        return None;
    }
    BigInt::from_str(value.number()?).ok()
}

fn exact_integer_value(value: &BigInt) -> ExactInteger {
    ExactInteger::parse(&value.to_string()).expect("canonical bigint")
}

fn string_equals(value: &PythonValue, expected: &str) -> bool {
    value.view().codepoints().is_some_and(|actual| {
        actual.len() == expected.chars().count()
            && actual.iter().copied().eq(expected.chars().map(u32::from))
    })
}

fn string_codepoints(value: &PythonValue) -> Option<Vec<u32>> {
    if value.category() != "str" {
        return None;
    }
    value.view().codepoints().map(|points| points.to_vec())
}

fn canonical_bytes(value: &PythonValue) -> Result<Vec<u8>, KnownPreSendFailure> {
    value
        .canonical_bytes()
        .map_err(|_| KnownPreSendFailure::RequestInvalid)
}

fn timeout_valid(timeout_s: f64) -> bool {
    timeout_s.is_finite() && timeout_s > 0.0 && timeout_s <= TIMEOUT_MAX_S
}

fn timeout_ms(timeout_s: f64) -> u64 {
    (timeout_s * 1000.0) as u64
}

fn lease_ms(timeout_s: f64) -> u64 {
    ((timeout_s.ceil() as u64) + 60)
        .saturating_mul(1000)
        .min(300000)
}

fn map_tool_error(error: ToolMapFailure) -> KnownPreSendFailure {
    match error {
        ToolMapFailure::PinInvalid => KnownPreSendFailure::PinInvalid,
        ToolMapFailure::DuplicatePinKey => KnownPreSendFailure::DuplicatePinKey,
        ToolMapFailure::DescriptorInvalid => KnownPreSendFailure::DescriptorInvalid,
        ToolMapFailure::ToolNameCollision => KnownPreSendFailure::ToolNameCollision,
    }
}

fn user_message(content: PythonValue) -> PythonValue {
    py_object(vec![("role", py_string("user")), ("content", content)])
}

fn initial_messages(
    request: &PythonValue,
    cause: &str,
    history: &[Message],
) -> Result<Vec<Message>, KnownPreSendFailure> {
    if matches!(cause, "start" | "spawn") {
        let source = member(request, "input");
        let messages_value = source
            .as_ref()
            .filter(|source| source.category() == "dict")
            .and_then(|source| member(source, "messages"));
        let Some(messages_value) = messages_value else {
            return Err(KnownPreSendFailure::InputMessagesMissing);
        };
        if messages_value.category() != "list" {
            return Err(KnownPreSendFailure::InputMessagesMissing);
        }
        let Some(items) = array_values(&messages_value) else {
            return Err(KnownPreSendFailure::InputMessagesMissing);
        };
        if items.is_empty() {
            return Err(KnownPreSendFailure::InputMessagesMissing);
        }
        let mut out = Vec::with_capacity(items.len());
        for item in items {
            if item.category() != "dict" {
                return Err(KnownPreSendFailure::InputMessagesInvalid);
            }
            let role = member(&item, "role").ok_or(KnownPreSendFailure::InputMessagesInvalid)?;
            let role_text = if string_equals(&role, "system") {
                "system"
            } else if string_equals(&role, "user") {
                "user"
            } else {
                return Err(KnownPreSendFailure::InputMessagesInvalid);
            };
            let content =
                member(&item, "content").ok_or(KnownPreSendFailure::InputMessagesInvalid)?;
            if content.category() != "str" {
                return Err(KnownPreSendFailure::InputMessagesInvalid);
            }
            out.push(py_object(vec![
                ("role", py_string(role_text)),
                ("content", content),
            ]));
        }
        return Ok(out);
    }

    if history.is_empty() {
        return Err(KnownPreSendFailure::HistoryMissing);
    }
    let mut messages = Vec::with_capacity(history.len() + 1);
    for item in history {
        let Some(item) = python_dict_copy(item) else {
            return Err(KnownPreSendFailure::HistoryInvalid);
        };
        messages.push(item);
    }
    match cause {
        "steer" => {
            let instruction =
                member(request, "instruction").ok_or(KnownPreSendFailure::InstructionInvalid)?;
            if instruction.category() != "str"
                || instruction
                    .view()
                    .codepoints()
                    .is_none_or(|points| points.is_empty())
            {
                return Err(KnownPreSendFailure::InstructionInvalid);
            }
            messages.push(user_message(instruction));
        }
        "respond" => {
            let response =
                member(request, "response").ok_or(KnownPreSendFailure::ResponseInvalid)?;
            if response.category() != "dict" {
                return Err(KnownPreSendFailure::ResponseInvalid);
            }
            let bytes = response
                .canonical_bytes()
                .map_err(|_| KnownPreSendFailure::ResponseInvalid)?;
            let text =
                String::from_utf8(bytes).map_err(|_| KnownPreSendFailure::ResponseInvalid)?;
            messages.push(user_message(py_string(&text)));
        }
        "continuation" => {}
        _ => unreachable!("cause is validated before message construction"),
    }
    Ok(messages)
}

fn validate_history(messages: &[Message], has_tools: bool) -> Result<(), KnownPreSendFailure> {
    let mut seen_ids = BTreeSet::<Vec<u32>>::new();
    for item in messages {
        if item.category() != "dict" {
            return Err(KnownPreSendFailure::HistoryInvalid);
        }
        let role = member(item, "role").ok_or(KnownPreSendFailure::HistoryInvalid)?;
        if role.category() != "str" {
            return Err(KnownPreSendFailure::HistoryInvalid);
        }
        if string_equals(&role, "system") || string_equals(&role, "user") {
            let content = member(item, "content").ok_or(KnownPreSendFailure::HistoryInvalid)?;
            if content.category() != "str" {
                return Err(KnownPreSendFailure::HistoryInvalid);
            }
        } else if string_equals(&role, "assistant") {
            if has_member(item, "content") {
                let content = member(item, "content").expect("member checked");
                if content.category() != "str" && !content.view().is_null() {
                    return Err(KnownPreSendFailure::HistoryInvalid);
                }
            }
            let Some(calls) = member(item, "tool_calls") else {
                continue;
            };
            if calls.view().is_null() {
                continue;
            }
            if calls.category() != "list" {
                return Err(KnownPreSendFailure::HistoryInvalid);
            }
            if has_tools {
                let reasoning = member(item, "reasoning_content")
                    .ok_or(KnownPreSendFailure::HistoryMissingReasoning)?;
                if reasoning.category() != "str" {
                    return Err(KnownPreSendFailure::HistoryMissingReasoning);
                }
            }
            let Some(call_items) = array_values(&calls) else {
                return Err(KnownPreSendFailure::HistoryInvalid);
            };
            for call in call_items {
                if call.category() != "dict" {
                    return Err(KnownPreSendFailure::HistoryInvalid);
                }
                let id = member(&call, "id").ok_or(KnownPreSendFailure::HistoryInvalid)?;
                let name = member(&call, "name").ok_or(KnownPreSendFailure::HistoryInvalid)?;
                let arguments =
                    member(&call, "arguments").ok_or(KnownPreSendFailure::HistoryInvalid)?;
                let Some(id_points) = string_codepoints(&id) else {
                    return Err(KnownPreSendFailure::HistoryInvalid);
                };
                if string_codepoints(&name).is_none() || string_codepoints(&arguments).is_none() {
                    return Err(KnownPreSendFailure::HistoryInvalid);
                }
                if !seen_ids.insert(id_points) {
                    return Err(KnownPreSendFailure::HistoryDuplicateToolCallId);
                }
            }
        } else if string_equals(&role, "tool") {
            let tool_call_id =
                member(item, "tool_call_id").ok_or(KnownPreSendFailure::HistoryInvalid)?;
            let content = member(item, "content").ok_or(KnownPreSendFailure::HistoryInvalid)?;
            let Some(id_points) = string_codepoints(&tool_call_id) else {
                return Err(KnownPreSendFailure::HistoryInvalid);
            };
            if !seen_ids.contains(&id_points) || content.category() != "str" {
                return Err(KnownPreSendFailure::HistoryInvalid);
            }
        } else {
            return Err(KnownPreSendFailure::HistoryInvalid);
        }
    }
    Ok(())
}

fn provider_messages(messages: &[Message]) -> Result<Vec<Message>, KnownPreSendFailure> {
    let mut out = Vec::with_capacity(messages.len());
    for item in messages {
        let role = member(item, "role").ok_or(KnownPreSendFailure::HistoryInvalid)?;
        if string_equals(&role, "system") || string_equals(&role, "user") {
            let role_text = if string_equals(&role, "system") {
                "system"
            } else {
                "user"
            };
            let content = member(item, "content").ok_or(KnownPreSendFailure::HistoryInvalid)?;
            out.push(py_object(vec![
                ("role", py_string(role_text)),
                ("content", content),
            ]));
        } else if string_equals(&role, "assistant") {
            let content = if has_member(item, "content") {
                member(item, "content").expect("member checked")
            } else {
                py_string("")
            };
            let mut message = vec![("role", py_string("assistant")), ("content", content)];
            if let Some(reasoning) = member(item, "reasoning_content")
                && reasoning.category() == "str"
            {
                message.push(("reasoning_content", reasoning));
            }
            if let Some(calls) = member(item, "tool_calls")
                && calls.category() == "list"
                && let Some(call_items) = array_values(&calls)
                && !call_items.is_empty()
            {
                let mut wire_calls = Vec::with_capacity(call_items.len());
                for call in call_items {
                    let id = member(&call, "id").ok_or(KnownPreSendFailure::HistoryInvalid)?;
                    let name = member(&call, "name").ok_or(KnownPreSendFailure::HistoryInvalid)?;
                    let arguments =
                        member(&call, "arguments").ok_or(KnownPreSendFailure::HistoryInvalid)?;
                    let function = py_object(vec![("name", name), ("arguments", arguments)]);
                    wire_calls.push(py_object(vec![
                        ("id", id),
                        ("type", py_string("function")),
                        ("function", function),
                    ]));
                }
                message.push(("tool_calls", PythonValue::array(wire_calls)));
            }
            out.push(py_object(message));
        } else if string_equals(&role, "tool") {
            let tool_call_id =
                member(item, "tool_call_id").ok_or(KnownPreSendFailure::HistoryInvalid)?;
            let content = member(item, "content").ok_or(KnownPreSendFailure::HistoryInvalid)?;
            out.push(py_object(vec![
                ("role", py_string("tool")),
                ("tool_call_id", tool_call_id),
                ("content", content),
            ]));
        } else {
            return Err(KnownPreSendFailure::HistoryInvalid);
        }
    }
    Ok(out)
}

fn wire_tools(tool_map: &ToolNameMap) -> Vec<PythonValue> {
    tool_map
        .descriptors
        .iter()
        .map(|descriptor| {
            let function = py_object(vec![
                ("name", py_string(&descriptor.provider_name)),
                ("description", py_string(&descriptor.description)),
                ("parameters", descriptor.parameters.clone()),
            ]);
            py_object(vec![
                ("type", py_string("function")),
                ("function", function),
            ])
        })
        .collect()
}

fn body_value(
    wire_messages: &[Message],
    wire_tools: &[PythonValue],
    max_tokens: Option<&BigInt>,
) -> PythonValue {
    let mut entries = vec![
        ("model", py_string(MODEL)),
        ("messages", PythonValue::array(wire_messages.to_vec())),
        ("stream", PythonValue::bool(false)),
    ];
    if !wire_tools.is_empty() {
        entries.push(("tools", PythonValue::array(wire_tools.to_vec())));
    }
    if let Some(max_tokens) = max_tokens {
        entries.push((
            "max_tokens",
            PythonValue::from_integer(max_tokens.to_string()).expect("bigint integer"),
        ));
    }
    py_object(entries)
}

pub fn build(
    effect: &EffectInput,
    history: &[Message],
    pins: &ProviderPins,
    config: &AdapterConfig,
) -> Result<PreparedCall, KnownPreSendFailure> {
    if !timeout_valid(config.timeout_s) {
        return Err(KnownPreSendFailure::TimeoutInvalid);
    }
    if !config.credentials_present {
        return Err(KnownPreSendFailure::CredentialsAbsent);
    }
    let request = member(effect, "request").ok_or(KnownPreSendFailure::RequestInvalid)?;
    if request.category() != "dict" {
        return Err(KnownPreSendFailure::RequestInvalid);
    }
    let cause = member(&request, "cause").ok_or(KnownPreSendFailure::RequestInvalid)?;
    if cause.category() != "str" {
        return Err(KnownPreSendFailure::RequestInvalid);
    }
    let cause_text = cause.text().ok_or(KnownPreSendFailure::RequestInvalid)?;
    if !matches!(
        cause_text.as_str(),
        "start" | "steer" | "respond" | "continuation" | "spawn"
    ) {
        return Err(KnownPreSendFailure::RequestInvalid);
    }
    let reserve = member(&request, "reserve").ok_or(KnownPreSendFailure::ReserveZero)?;
    if reserve.category() != "dict" {
        return Err(KnownPreSendFailure::ReserveZero);
    }
    let tokens_value = member(&reserve, "tokens").ok_or(KnownPreSendFailure::ReserveZero)?;
    let tokens = exact_integer(&tokens_value).ok_or(KnownPreSendFailure::ReserveZero)?;
    if tokens <= BigInt::from(0) {
        return Err(KnownPreSendFailure::ReserveZero);
    }

    let messages = initial_messages(&request, &cause_text, history)?;
    let tool_map = build_tool_map(pins).map_err(map_tool_error)?;
    validate_history(&messages, !tool_map.is_empty())?;
    let wire_messages = provider_messages(&messages)?;
    let provider_tools = wire_tools(&tool_map);

    let body_without_cap = body_value(&wire_messages, &provider_tools, None);
    let body_without_cap_bytes = canonical_bytes(&body_without_cap)?;
    let body_bytes = body_without_cap_bytes.len() as u64;
    let estimate = body_bytes + FRAMING_MARGIN;
    if config
        .body_byte_ceiling
        .is_some_and(|ceiling| body_bytes > ceiling)
    {
        return Err(KnownPreSendFailure::BodyTooLarge);
    }

    let output = member(&request, "input");
    let cap_value = output
        .as_ref()
        .filter(|output| output.category() == "dict")
        .and_then(|output| member(output, "max_output_tokens"));
    let mut cap = BigInt::from(DEFAULT_COMPLETION_CAP);
    if let Some(cap_value) = cap_value
        && !cap_value.view().is_null()
    {
        cap = exact_integer(&cap_value).ok_or(KnownPreSendFailure::MaxOutputTokensInvalid)?;
    }
    if cap < BigInt::from(1) {
        cap = BigInt::from(1);
    }
    if cap > BigInt::from(MAX_COMPLETION_CAP) {
        cap = BigInt::from(MAX_COMPLETION_CAP);
    }

    let available = &tokens - BigInt::from(estimate);
    let mut max_tokens = cap.clone().min(available);
    if max_tokens < BigInt::from(1) {
        if config.body_byte_ceiling.is_none() {
            return Err(KnownPreSendFailure::ReserveInsufficient);
        }
        max_tokens = cap.clone().min(tokens.clone());
    }

    let body = body_value(&wire_messages, &provider_tools, Some(&max_tokens));
    let request_bytes = canonical_bytes(&body)?;
    let call_timeout_ms = timeout_ms(config.timeout_s);
    Ok(PreparedCall {
        body,
        request_bytes,
        messages: wire_messages,
        reserve_tokens: exact_integer_value(&tokens),
        max_tokens: exact_integer_value(&max_tokens),
        estimate,
        timeout_ms: call_timeout_ms,
        lease_ms: lease_ms(config.timeout_s),
        admission_required: call_timeout_ms + ADMISSION_GRACE_MS,
        tools: tool_map,
        model: MODEL.to_owned(),
        endpoint: ENDPOINT.to_owned(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::canonical::PythonPolicy;
    use sha2::{Digest, Sha256};

    const BUILD_VECTORS: &str = include_str!("../../../../../vectors/v5/provider/build.json");
    const PROJECTION_VECTORS: &str =
        include_str!("../../../../../vectors/v5/provider/projection.json");
    const CONTROLS: &str = include_str!("../../../../../tests/fixtures/c1_controls.json");

    fn parse(text: &str) -> PythonValue {
        PythonValue::parse_utf8(
            text.as_bytes(),
            PythonPolicy::checked(0, None).expect("policy"),
        )
        .expect("test json")
    }

    fn parse_serde(value: &serde_json::Value) -> PythonValue {
        parse(&serde_json::to_string(value).expect("json"))
    }

    fn array_from_json(text: &str) -> Vec<PythonValue> {
        let value = parse(text);
        array_values(&value).expect("array")
    }

    fn object_from_json(text: &str) -> PythonValue {
        parse(text)
    }

    fn config(timeout_s: f64) -> AdapterConfig {
        AdapterConfig {
            credentials_present: true,
            body_byte_ceiling: None,
            timeout_s,
        }
    }

    fn start_effect(tokens: i64, max_output: Option<serde_json::Value>) -> PythonValue {
        let mut input = serde_json::json!({
            "messages": [{"role": "user", "content": "synthetic"}]
        });
        if let Some(max_output) = max_output {
            input["max_output_tokens"] = max_output;
        }
        parse_serde(&serde_json::json!({
            "request": {
                "cause": "start",
                "input": input,
                "reserve": {"tokens": tokens}
            }
        }))
    }

    fn simple_effect() -> PythonValue {
        start_effect(10000, None)
    }

    fn continuation_effect() -> PythonValue {
        parse_serde(&serde_json::json!({
            "request": {
                "cause": "continuation",
                "input": {},
                "reserve": {"tokens": 10000}
            }
        }))
    }

    fn valid_pin() -> PythonValue {
        parse(
            r#"{"key":"read","released_at":null,"descriptor":{"v":1,"tool":{"description":"synthetic read","parameters":{"type":"object","properties":{},"additionalProperties":false}}}}"#,
        )
    }

    fn b0_pin() -> PythonValue {
        parse(
            r#"{"key":"echo.python","released_at":null,"descriptor":{"tool":{"description":"v24 reference echo plugin (echo.python)","parameters":{"additionalProperties":true,"properties":{"text":{"type":"string"}},"type":"object"}},"v":1}}"#,
        )
    }

    fn hex(bytes: &[u8]) -> String {
        bytes.iter().map(|byte| format!("{byte:02x}")).collect()
    }

    fn sha256_hex(bytes: &[u8]) -> String {
        hex(&Sha256::digest(bytes))
    }

    fn build_simple_with_config(
        config: &AdapterConfig,
    ) -> Result<PreparedCall, KnownPreSendFailure> {
        build(&simple_effect(), &[], &[], config)
    }

    #[test]
    fn frozen_build_start_matches_body_estimate_and_sha() {
        let vectors: serde_json::Value = serde_json::from_str(BUILD_VECTORS).unwrap();
        let case = &vectors["cases"][0];
        let input = parse_serde(&case["input"]);
        let request = member(&input, "request").unwrap();
        let effect = py_object(vec![("request", request)]);
        let prepared = build(&effect, &[], &[], &config(120.0)).unwrap();
        assert_eq!(prepared.estimate, 348);
        assert_eq!(prepared.max_tokens.decimal(), "64");
        assert_eq!(
            sha256_hex(&prepared.request_bytes),
            "28752076108cfb9f995a854049a8a0b332b8875ce12e383f1da01f7d18f17a81"
        );
        assert_eq!(
            prepared.body.canonical_bytes().unwrap(),
            prepared.request_bytes
        );
        let text = String::from_utf8(prepared.request_bytes.clone()).unwrap();
        assert!(!text.contains("Authorization"));
        assert!(!text.contains("Bearer"));
    }

    #[test]
    fn frozen_lease_cases_match() {
        for (timeout_s, expected) in [(1.0, 61000), (120.0, 180000), (239.0, 299000)] {
            let prepared = build_simple_with_config(&config(timeout_s)).unwrap();
            assert_eq!(prepared.lease_ms, expected);
        }
    }

    #[test]
    fn all_seven_frozen_build_vector_cases_are_covered() {
        use crate::provider::tools::safe_name;

        let vectors: serde_json::Value = serde_json::from_str(BUILD_VECTORS).unwrap();
        let mut build_count = 0;
        let mut lease_count = 0;
        let mut name_count = 0;
        for case in vectors["cases"].as_array().unwrap() {
            match case["source"].as_str().unwrap() {
                "deepseek.build" => {
                    build_count += 1;
                    let input = parse_serde(&case["input"]);
                    let request = member(&input, "request").unwrap();
                    let effect = py_object(vec![("request", request)]);
                    let prepared = build(&effect, &[], &[], &config(120.0)).unwrap();
                    let expected = &case["expected"];
                    assert_eq!(prepared.estimate, expected["estimate"].as_u64().unwrap());
                    assert_eq!(
                        prepared.max_tokens.decimal(),
                        expected["max_tokens"].as_u64().unwrap().to_string()
                    );
                    assert_eq!(
                        sha256_hex(&prepared.request_bytes),
                        expected["body_sha256"].as_str().unwrap()
                    );
                }
                "deepseek.lease_ms" => {
                    lease_count += 1;
                    let timeout_s = case["input"]["timeout_s"].as_f64().unwrap();
                    let prepared = build_simple_with_config(&config(timeout_s)).unwrap();
                    assert_eq!(
                        prepared.lease_ms,
                        case["expected"]["lease_ms"].as_u64().unwrap()
                    );
                }
                "deepseek.provider_tool_name" => {
                    name_count += 1;
                    let key = case["input"].as_str().unwrap();
                    assert_eq!(
                        safe_name(key).as_deref(),
                        Some(case["expected"]["name"].as_str().unwrap())
                    );
                }
                source => panic!("unknown frozen build source {source}"),
            }
        }
        assert_eq!((build_count, lease_count, name_count), (1, 3, 3));
    }

    #[test]
    fn timeout_boundaries_and_worker_truncation_match_controls() {
        let tiny = build_simple_with_config(&config(0.000001)).unwrap();
        assert_eq!(tiny.timeout_ms, 0);
        assert_eq!(tiny.admission_required, 5000);
        assert_eq!(tiny.lease_ms, 61000);

        let fractional = build_simple_with_config(&config(1.5)).unwrap();
        assert_eq!(fractional.timeout_ms, 1500);
        assert_eq!(fractional.admission_required, 6500);
        assert_eq!(fractional.lease_ms, 62000);

        let cap = build_simple_with_config(&config(239.0)).unwrap();
        assert_eq!(cap.timeout_ms, 239000);
        assert_eq!(cap.admission_required, 244000);
        assert_eq!(cap.lease_ms, 299000);

        for timeout_s in [0.0, -1.0, 239.0001, f64::NAN, f64::INFINITY] {
            assert_eq!(
                build_simple_with_config(&config(timeout_s)).err(),
                Some(KnownPreSendFailure::TimeoutInvalid),
                "{timeout_s}"
            );
        }
    }

    #[test]
    fn timeout_is_checked_before_credential_presence() {
        let mut cfg = config(0.0);
        cfg.credentials_present = false;
        assert_eq!(
            build_simple_with_config(&cfg).err(),
            Some(KnownPreSendFailure::TimeoutInvalid)
        );
    }

    #[test]
    fn max_output_zero_negative_and_above_cap_clamp_like_oracle() {
        for (value, expected) in [
            (serde_json::json!(0), "1"),
            (serde_json::json!(-7), "1"),
            (serde_json::json!(1), "1"),
            (serde_json::json!(512), "512"),
            (serde_json::json!(513), "512"),
        ] {
            let effect = start_effect(10000, Some(value));
            let prepared = build(&effect, &[], &[], &config(30.0)).unwrap();
            assert_eq!(prepared.max_tokens.decimal(), expected);
        }
        assert_eq!(
            build(&simple_effect(), &[], &[], &config(30.0))
                .unwrap()
                .max_tokens
                .decimal(),
            "256"
        );
    }

    #[test]
    fn max_output_bool_and_integral_float_are_invalid() {
        for value in [serde_json::json!(true), serde_json::json!(256.0)] {
            let effect = start_effect(10000, Some(value));
            assert_eq!(
                build(&effect, &[], &[], &config(30.0)).err(),
                Some(KnownPreSendFailure::MaxOutputTokensInvalid)
            );
        }
    }

    #[test]
    fn body_ceiling_compare_uses_bytes_without_framing_margin() {
        let mut exact = config(30.0);
        exact.body_byte_ceiling = Some(92);
        let prepared = build_simple_with_config(&exact).unwrap();
        assert_eq!(prepared.estimate, 348);
        assert_eq!(prepared.max_tokens.decimal(), "256");

        let mut exceeded = config(30.0);
        exceeded.body_byte_ceiling = Some(91);
        assert_eq!(
            build_simple_with_config(&exceeded).err(),
            Some(KnownPreSendFailure::BodyTooLarge)
        );
    }

    #[test]
    fn reserve_insufficient_and_ceiling_fallback_match_oracle() {
        let effect = start_effect(200, None);
        assert_eq!(
            build(&effect, &[], &[], &config(30.0)).err(),
            Some(KnownPreSendFailure::ReserveInsufficient)
        );
        let mut cfg = config(30.0);
        cfg.body_byte_ceiling = Some(92);
        let prepared = build(&effect, &[], &[], &cfg).unwrap();
        assert_eq!(prepared.max_tokens.decimal(), "200");
    }

    #[test]
    fn credentials_absent_is_closed_pre_send_failure() {
        let mut cfg = config(30.0);
        cfg.credentials_present = false;
        assert_eq!(
            build_simple_with_config(&cfg).err(),
            Some(KnownPreSendFailure::CredentialsAbsent)
        );
    }

    #[test]
    fn history_list_pair_dict_copy_matches_python_dict_semantics() {
        let history =
            array_from_json(r#"[[["role","assistant"],["role","user"],["content","pair"]]]"#);
        let prepared = build(&continuation_effect(), &history, &[], &config(30.0)).unwrap();
        let text = String::from_utf8(prepared.request_bytes).unwrap();
        assert!(text.contains(r#"{"content":"pair","role":"user"}"#));

        let malformed = array_from_json(r#"[[["role"]]]"#);
        assert_eq!(
            build(&continuation_effect(), &malformed, &[], &config(30.0)).err(),
            Some(KnownPreSendFailure::HistoryInvalid)
        );
    }

    #[test]
    fn history_missing_reasoning_duplicate_id_and_orphan_fail_closed() {
        let pins = [valid_pin()];
        let missing_reasoning = array_from_json(
            r#"[{"role":"user","content":"u"},{"role":"assistant","content":"","tool_calls":[]}]"#,
        );
        assert_eq!(
            build(
                &continuation_effect(),
                &missing_reasoning,
                &pins,
                &config(30.0)
            )
            .err(),
            Some(KnownPreSendFailure::HistoryMissingReasoning)
        );

        let duplicate = array_from_json(
            r#"[{"role":"assistant","content":"","tool_calls":[{"id":"x","name":"read","arguments":"{}"},{"id":"x","name":"read","arguments":"{}"}]}]"#,
        );
        assert_eq!(
            build(&continuation_effect(), &duplicate, &[], &config(30.0)).err(),
            Some(KnownPreSendFailure::HistoryDuplicateToolCallId)
        );

        let orphan =
            array_from_json(r#"[{"role":"tool","tool_call_id":"missing","content":"{}"}]"#);
        assert_eq!(
            build(&continuation_effect(), &orphan, &[], &config(30.0)).err(),
            Some(KnownPreSendFailure::HistoryInvalid)
        );
    }

    #[test]
    fn provider_wire_messages_keep_raw_strings_reasoning_and_null_content() {
        let history = array_from_json(
            r#"[{"role":"assistant","content":null,"reasoning_content":"why","tool_calls":[{"id":"x","name":"read","arguments":"{}"}]},{"role":"tool","tool_call_id":"x","content":"out"}]"#,
        );
        let prepared = build(&continuation_effect(), &history, &[], &config(30.0)).unwrap();
        let text = String::from_utf8(prepared.request_bytes).unwrap();
        assert!(text.contains(r#"{"content":null,"reasoning_content":"why","role":"assistant","tool_calls":[{"function":{"arguments":"{}","name":"read"},"id":"x","type":"function"}]}"#));
        assert!(text.contains(r#"{"content":"out","role":"tool","tool_call_id":"x"}"#));
    }

    #[test]
    fn respond_appends_canonical_response_as_user_content() {
        let effect = parse_serde(&serde_json::json!({
            "request": {
                "cause": "respond",
                "response": {"z": 1, "a": "雪"},
                "input": {},
                "reserve": {"tokens": 10000}
            }
        }));
        let history = array_from_json(r#"[{"role":"user","content":"u"}]"#);
        let prepared = build(&effect, &history, &[], &config(30.0)).unwrap();
        let text = String::from_utf8(prepared.request_bytes).unwrap();
        assert!(text.contains(r#"{"content":"{\"a\":\"雪\",\"z\":1}","role":"user"}"#));
    }

    #[test]
    fn b0_initial_request_anchor_matches_v1_bytes() {
        let effect = object_from_json(
            r#"{"request":{"cause":"start","input":{"messages":[{"content":"B0 fixed echo","role":"user"}]},"reserve":{"tokens":10000}}}"#,
        );
        let pins = vec![b0_pin()];
        let prepared = build(&effect, &[], &pins, &config(30.0)).unwrap();
        assert_eq!(prepared.request_bytes.len(), 341);
        assert_eq!(
            sha256_hex(&prepared.request_bytes),
            "37ab4a8b8d5f2aae86689dd8f7703c33cc70acdb7c977a504a14d24d44ee3fec"
        );
        assert_eq!(prepared.estimate, 580);
    }

    #[test]
    fn b0_continuation_request_anchors_match_v1_bytes() {
        let effect = object_from_json(
            r#"{"request":{"cause":"continuation","input":{},"reserve":{"tokens":10000}}}"#,
        );
        let pins = vec![b0_pin()];
        for (history_json, expected_len, expected_sha) in [
            (
                r#"[{"content":"B0 fixed echo","role":"user"},{"content":"","reasoning_content":"B0 fixed","role":"assistant","tool_calls":[{"arguments":"{\"text\":\"snow 雪\",\"zero\":0}","id":"call_b0_success","name":"echo_python_9d5343d7"}]},{"content":"{\"echo\":{\"text\":\"snow 雪\",\"zero\":0},\"language\":\"python\"}","role":"tool","tool_call_id":"call_b0_success"}]"#,
                687,
                "55b0520db96aaa118cfb253d5ef7ccc42c0c8260fd18894d1f53436389ead8c4",
            ),
            (
                r#"[{"content":"B0 fixed echo","role":"user"},{"content":"","reasoning_content":"B0 fixed","role":"assistant","tool_calls":[{"arguments":"{\"__tool_error__\":true}","id":"call_b0_known_error","name":"echo_python_9d5343d7"}]},{"content":"{\"code\":\"echo_tool_error\",\"message\":\"requested known tool error\"}","role":"tool","tool_call_id":"call_b0_known_error"}]"#,
                690,
                "bd48617e3628fb2fc847519acf7f3d9e297a95566a8b06a1f071d2013562af40",
            ),
        ] {
            let history = array_from_json(history_json);
            let prepared = build(&effect, &history, &pins, &config(30.0)).unwrap();
            assert_eq!(prepared.request_bytes.len(), expected_len);
            assert_eq!(sha256_hex(&prepared.request_bytes), expected_sha);
        }
    }

    #[test]
    fn all_36_synthetic_build_controls_match() {
        let controls: serde_json::Value = serde_json::from_str(CONTROLS).unwrap();
        let mut count = 0;
        for case in controls["cases"].as_array().unwrap() {
            if case["kind"] != "build" {
                continue;
            }
            count += 1;
            let id = case["id"].as_str().unwrap();
            let input = &case["input"];
            let adapter = &input["adapter_config"];
            let result = if let Some(timeout_s) = adapter["timeout_s"].as_f64() {
                let config = AdapterConfig {
                    credentials_present: adapter["credentials_present"].as_bool() == Some(true),
                    body_byte_ceiling: adapter["body_byte_ceiling"].as_u64(),
                    timeout_s,
                };
                let input_py = parse_serde(input);
                let request = member(&input_py, "request").unwrap();
                let effect = py_object(vec![("request", request)]);
                let history = member(&input_py, "history")
                    .and_then(|value| array_values(&value))
                    .unwrap_or_default();
                let pins = member(&input_py, "pins")
                    .and_then(|value| array_values(&value))
                    .unwrap_or_default();
                build(&effect, &history, &pins, &config)
            } else {
                Err(KnownPreSendFailure::TimeoutInvalid)
            };

            let expect = &case["expect"];
            if expect["ok"].as_bool().unwrap() {
                let prepared = result.unwrap_or_else(|error| {
                    panic!("{id}: unexpected pre-send failure {}", error.reason())
                });
                for (key, value) in expect["prepared"].as_object().unwrap() {
                    match key.as_str() {
                        "admission_required" => {
                            assert_eq!(prepared.admission_required, value.as_u64().unwrap(), "{id}")
                        }
                        "lease_ms" => {
                            assert_eq!(prepared.lease_ms, value.as_u64().unwrap(), "{id}")
                        }
                        "timeout_ms" => {
                            assert_eq!(prepared.timeout_ms, value.as_u64().unwrap(), "{id}")
                        }
                        "estimate" => {
                            assert_eq!(prepared.estimate, value.as_u64().unwrap(), "{id}")
                        }
                        "max_tokens" => assert_eq!(
                            prepared.max_tokens.decimal(),
                            value.as_u64().unwrap().to_string(),
                            "{id}"
                        ),
                        "tool_order" => {
                            let expected: Vec<String> = value
                                .as_array()
                                .unwrap()
                                .iter()
                                .map(|item| item.as_str().unwrap().to_owned())
                                .collect();
                            let actual: Vec<String> = prepared
                                .tools
                                .descriptors
                                .iter()
                                .map(|descriptor| descriptor.key.clone())
                                .collect();
                            assert_eq!(actual, expected, "{id}");
                        }
                        key => panic!("{id}: unsupported prepared expectation key {key}"),
                    }
                }
            } else {
                assert_eq!(
                    result.err().map(KnownPreSendFailure::reason),
                    Some(expect["reason"].as_str().unwrap()),
                    "{id}"
                );
            }
        }
        assert_eq!(count, 36);
    }

    #[test]
    fn provider_wire_projection_contains_only_frozen_function_keys() {
        let map = build_tool_map(&[valid_pin()]).unwrap();
        let wire = wire_tools(&map);
        assert_eq!(wire.len(), 1);
        let function = member(&wire[0], "function").unwrap();
        assert_eq!(function.object_len(), Some(3));
        assert!(member(&function, "name").is_some());
        assert!(member(&function, "description").is_some());
        assert!(member(&function, "parameters").is_some());
        assert!(member(&function, "key").is_none());
    }

    #[test]
    fn frozen_projection_byte_vectors_match_canonical_bytes() {
        let vectors: serde_json::Value = serde_json::from_str(PROJECTION_VECTORS).unwrap();
        let mut count = 0;
        for case in vectors["cases"].as_array().unwrap() {
            if case["kind"] != "byte" {
                continue;
            }
            count += 1;
            let value = parse_serde(&case["input"]);
            let bytes = value.canonical_bytes().unwrap();
            assert_eq!(
                hex(&bytes),
                case["expected_hex"].as_str().unwrap(),
                "{}",
                case["id"]
            );
            assert_eq!(
                bytes.len() as u64,
                case["expected_length"].as_u64().unwrap()
            );
            assert_eq!(
                sha256_hex(&bytes),
                case["expected_sha256"].as_str().unwrap(),
                "{}",
                case["id"]
            );
        }
        assert_eq!(count, 3);
    }
}
