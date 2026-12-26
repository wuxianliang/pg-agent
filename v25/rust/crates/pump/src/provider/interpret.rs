use std::str::FromStr;

use bigdecimal::num_bigint::BigInt;

use crate::canonical::{PythonPolicy, PythonValue};
use crate::provider::deadline::Mono;
use crate::provider::pricing::{
    PRICING_REVISION, PricingInstant, Usage, UsageCount, adapter_price,
};
use crate::provider::request::{MODEL, PreparedCall};
use crate::provider::transport::{
    ResponseMeta, SendContext, SendUncertainty, TransportFacts, TransportResult,
    refresh_transport_facts_at_interpret_post,
};
use crate::provider::tz::{Zone, is_peak};
use crate::types::{DispatchOutcome, ExactInteger};

const MAX_TOOL_CALLS: usize = 16;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ProviderOutcomeClass {
    Success,
    Failure,
    Unknown,
}

impl ProviderOutcomeClass {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Success => "success",
            Self::Failure => "failure",
            Self::Unknown => "unknown",
        }
    }
}

#[derive(Clone, PartialEq, Eq)]
pub struct ProviderOutcome {
    pub class: ProviderOutcomeClass,
    pub result: PythonValue,
    pub reply: Option<PythonValue>,
    pub assistant_message: Option<PythonValue>,
    pub tool_calls: Option<PythonValue>,
    pub reason: Option<String>,
    /// Transport evidence is additive C1 lifecycle evidence. The oracle-shaped
    /// fields above remain the domain outcome; this field is what prevents a
    /// SendUncertain result from erasing partial or complete response facts.
    pub transport_facts: TransportFacts,
}

impl std::fmt::Debug for ProviderOutcome {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter
            .debug_struct("ProviderOutcome")
            .field("class", &self.class)
            .field("result", &"<redacted>")
            .field("reply", &self.reply.as_ref().map(|_| "<redacted>"))
            .field(
                "assistant_message",
                &self.assistant_message.as_ref().map(|_| "<redacted>"),
            )
            .field(
                "tool_calls",
                &self.tool_calls.as_ref().map(|_| "<redacted>"),
            )
            .field("reason", &self.reason)
            .field("transport_facts", &self.transport_facts)
            .finish()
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

fn py_int(value: &BigInt) -> PythonValue {
    PythonValue::from_integer(value.to_string()).expect("canonical bigint")
}

fn member(value: &PythonValue, key: &str) -> Option<PythonValue> {
    let child = value.view().member(key)?;
    value.subtree(child)
}

fn array_values(value: &PythonValue) -> Option<Vec<PythonValue>> {
    let items = value.view().array_items()?;
    items.map(|child| value.subtree(child)).collect()
}

fn string_equals(value: &PythonValue, expected: &str) -> bool {
    value.view().codepoints().is_some_and(|actual| {
        actual.len() == expected.chars().count()
            && actual.iter().copied().eq(expected.chars().map(u32::from))
    })
}

fn exact_nonnegative_int(value: &PythonValue) -> Option<BigInt> {
    if value.category() != "int" {
        return None;
    }
    let value = BigInt::from_str(value.number()?).ok()?;
    (value >= BigInt::from(0)).then_some(value)
}

fn exact_count(value: Option<PythonValue>) -> Option<UsageCount> {
    value.map(|value| {
        exact_nonnegative_int(&value)
            .map(|int| UsageCount::Exact(ExactInteger::parse(&int.to_string()).expect("bigint")))
            .unwrap_or(UsageCount::Invalid)
    })
}

fn usage_result(tokens: Option<&BigInt>, wall_ms: u64) -> PythonValue {
    let mut entries = vec![("text", PythonValue::null())];
    if let Some(tokens) = tokens {
        let usage = py_object(vec![
            ("tokens", py_int(tokens)),
            ("wall_ms", py_int(&BigInt::from(wall_ms))),
        ]);
        entries.push(("usage", usage));
    }
    py_object(entries)
}

fn valid_response_id(text: &str) -> bool {
    (1..=128).contains(&text.len())
        && text
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || byte == b'_' || byte == b'-')
}

fn json_text_for_parse(value: &PythonValue) -> Option<String> {
    let points = value.view().codepoints()?;
    let mut out = String::new();
    for point in points {
        if (0xd800..=0xdfff).contains(point) {
            out.push_str(&format!("\\u{point:04x}"));
        } else {
            out.push(char::from_u32(*point)?);
        }
    }
    Some(out)
}

#[allow(clippy::too_many_arguments)]
fn reply_value(
    finish: &PythonValue,
    content: &PythonValue,
    prompt: &BigInt,
    completion: &BigInt,
    wall_ms: u64,
    reasoning: &PythonValue,
    response_id: Option<&str>,
    metadata: PythonValue,
) -> PythonValue {
    let finish_kind = if finish.category() == "str" {
        finish.clone()
    } else {
        py_string("unknown")
    };
    let content = if content.category() == "str" {
        content.clone()
    } else {
        PythonValue::null()
    };
    let response_id = response_id.map_or_else(PythonValue::null, py_string);
    py_object(vec![
        ("finish_kind", finish_kind),
        ("content", content),
        ("tool_calls", PythonValue::null()),
        ("prompt_tokens", py_int(prompt)),
        ("completion_tokens", py_int(completion)),
        ("wall_ms", py_int(&BigInt::from(wall_ms))),
        ("reasoning_content", reasoning.clone()),
        ("response_id", response_id),
        ("provider_metadata", metadata),
    ])
}

fn outcome(
    class: ProviderOutcomeClass,
    reason: Option<&str>,
    tokens: Option<&BigInt>,
    wall_ms: u64,
    reply: Option<PythonValue>,
    facts: TransportFacts,
) -> ProviderOutcome {
    ProviderOutcome {
        class,
        result: usage_result(tokens, wall_ms),
        reply,
        assistant_message: None,
        tool_calls: None,
        reason: reason.map(str::to_owned),
        transport_facts: facts,
    }
}

fn unknown_outcome(
    reason: &str,
    wall_ms: u64,
    tokens: Option<&BigInt>,
    reply: Option<PythonValue>,
    facts: TransportFacts,
) -> ProviderOutcome {
    outcome(
        ProviderOutcomeClass::Unknown,
        Some(reason),
        tokens,
        wall_ms,
        reply,
        facts,
    )
}

fn failure_outcome(
    reason: &str,
    tokens: &BigInt,
    wall_ms: u64,
    reply: Option<PythonValue>,
    facts: TransportFacts,
) -> ProviderOutcome {
    outcome(
        ProviderOutcomeClass::Failure,
        Some(reason),
        Some(tokens),
        wall_ms,
        reply,
        facts,
    )
}

fn pricing_usage(usage: &PythonValue, prompt: &BigInt, completion: &BigInt) -> Usage {
    let _ = (prompt, completion);
    Usage {
        prompt_tokens: exact_count(member(usage, "prompt_tokens")).unwrap_or(UsageCount::Invalid),
        prompt_cache_hit_tokens: exact_count(member(usage, "prompt_cache_hit_tokens")),
        prompt_cache_miss_tokens: exact_count(member(usage, "prompt_cache_miss_tokens")),
        completion_tokens: exact_count(member(usage, "completion_tokens"))
            .unwrap_or(UsageCount::Invalid),
    }
}

fn metadata_value(
    body: &PythonValue,
    finish: &PythonValue,
    response_id: Option<&str>,
    usage: &PythonValue,
    prompt: &BigInt,
    completion: &BigInt,
    priced_at: &PricingInstant,
) -> (ResponseMeta, PythonValue) {
    let finish_reason = if finish.category() == "str" {
        finish.text()
    } else {
        None
    };
    let model = member(body, "model").and_then(|model| {
        if model.category() == "str" {
            model.text()
        } else {
            None
        }
    });
    let usage_for_price = pricing_usage(usage, prompt, completion);
    let mut peak = None;
    let mut cost_usd = None;
    if let Some(cost) = adapter_price(MODEL, &usage_for_price, priced_at) {
        peak = Zone::embedded()
            .ok()
            .and_then(|zone| is_peak(&zone, priced_at).ok().flatten());
        if peak.is_some() {
            cost_usd = Some(cost);
        }
    }

    let meta = ResponseMeta {
        finish_reason: finish_reason.clone(),
        model: model.clone(),
        response_id: response_id.map(str::to_owned),
        pricing_revision: Some(PRICING_REVISION.to_owned()),
        peak,
        cost_usd: cost_usd.clone(),
    };
    let mut entries = vec![
        (
            "finish_reason",
            finish_reason.map_or_else(PythonValue::null, |text| py_string(&text)),
        ),
        (
            "model",
            model.map_or_else(PythonValue::null, |text| py_string(&text)),
        ),
        (
            "response_id",
            response_id.map_or_else(PythonValue::null, py_string),
        ),
        ("pricing_revision", py_string(PRICING_REVISION)),
    ];
    if let (Some(peak), Some(cost_usd)) = (peak, cost_usd) {
        entries.push(("peak", PythonValue::bool(peak)));
        entries.push(("cost_usd", py_string(&cost_usd)));
    }
    let value = py_object(entries);
    (meta, value)
}

fn transport_evidence_outcome(reason: &str, facts: TransportFacts) -> ProviderOutcome {
    ProviderOutcome {
        class: ProviderOutcomeClass::Unknown,
        result: usage_result(None, facts.wall_ms),
        reply: None,
        assistant_message: None,
        tool_calls: None,
        reason: Some(reason.to_owned()),
        transport_facts: facts,
    }
}

fn exact_wall(wall_ms: u64) -> ExactInteger {
    ExactInteger::parse(&wall_ms.to_string()).expect("u64 wall clock")
}

fn transport_uncertainty_reason(facts: &TransportFacts) -> String {
    if facts.lifecycle.join_timeout {
        return "join_timeout".to_owned();
    }
    if let Some(reason) = facts.uncertainty.reason() {
        return reason.to_owned();
    }
    match facts.result {
        TransportResult::DeadlineExceeded => "deadline_exceeded".to_owned(),
        TransportResult::TransportError { .. } => "transport_error".to_owned(),
        TransportResult::Completed => "transport_incomplete".to_owned(),
    }
}

fn send_uncertain(reason: String, facts: TransportFacts) -> DispatchOutcome<ProviderOutcome> {
    let wall_ms = facts.wall_ms;
    DispatchOutcome::SendUncertain {
        available_facts: Some(transport_evidence_outcome(&reason, facts)),
        reason,
        wall_ms: exact_wall(wall_ms),
    }
}

fn interpret_tool_calls(
    call: &PreparedCall,
    message: &PythonValue,
    content: &PythonValue,
    reply: PythonValue,
    tokens: &BigInt,
    wall_ms: u64,
    facts: TransportFacts,
) -> ProviderOutcome {
    let missing = |facts: TransportFacts| {
        unknown_outcome(
            "tool_calls_missing",
            wall_ms,
            Some(tokens),
            Some(reply.clone()),
            facts,
        )
    };
    let Some(calls) = member(message, "tool_calls") else {
        return missing(facts);
    };
    if calls.view().is_null() {
        return missing(facts);
    }
    if calls.category() != "list" {
        return missing(facts);
    }
    let Some(call_items) = array_values(&calls) else {
        return missing(facts);
    };
    if call_items.is_empty() {
        return failure_outcome("zero_tool_calls", tokens, wall_ms, Some(reply), facts);
    }
    if call_items.len() > MAX_TOOL_CALLS {
        return failure_outcome("too_many_tool_calls", tokens, wall_ms, Some(reply), facts);
    }
    if !content.view().is_null() && content.category() != "str" {
        return unknown_outcome(
            "contradictory_content",
            wall_ms,
            Some(tokens),
            Some(reply),
            facts,
        );
    }

    let mut parsed = Vec::with_capacity(call_items.len());
    let mut ids = std::collections::BTreeSet::<Vec<u32>>::new();
    for item in &call_items {
        if item.category() != "dict" {
            return failure_outcome("tool_call_invalid", tokens, wall_ms, Some(reply), facts);
        }
        let invalid = |facts: TransportFacts| {
            failure_outcome(
                "tool_call_invalid",
                tokens,
                wall_ms,
                Some(reply.clone()),
                facts,
            )
        };
        let Some(ident) = member(item, "id") else {
            return invalid(facts);
        };
        let Some(function) = member(item, "function") else {
            return invalid(facts);
        };
        if ident.category() != "str"
            || ident
                .view()
                .codepoints()
                .is_none_or(|points| points.is_empty())
            || function.category() != "dict"
        {
            return invalid(facts);
        }
        let Some(name) = member(&function, "name") else {
            return invalid(facts);
        };
        let Some(arguments) = member(&function, "arguments") else {
            return invalid(facts);
        };
        if name.category() != "str" || arguments.category() != "str" {
            return invalid(facts);
        }
        let id_points = ident.view().codepoints().expect("string").to_vec();
        if !ids.insert(id_points) {
            return failure_outcome(
                "duplicate_tool_call_id",
                tokens,
                wall_ms,
                Some(reply),
                facts,
            );
        }
        let Some(provider_name) = name.text() else {
            return failure_outcome("unknown_tool_name", tokens, wall_ms, Some(reply), facts);
        };
        let Some(key) = call.tools.key_for_provider(&provider_name) else {
            return failure_outcome("unknown_tool_name", tokens, wall_ms, Some(reply), facts);
        };
        let Some(argument_text) = json_text_for_parse(&arguments) else {
            return failure_outcome(
                "invalid_tool_arguments",
                tokens,
                wall_ms,
                Some(reply),
                facts,
            );
        };
        let args = PythonValue::parse_utf8(argument_text.as_bytes(), PythonPolicy::default());
        let Ok(args) = args else {
            return failure_outcome(
                "invalid_tool_arguments",
                tokens,
                wall_ms,
                Some(reply),
                facts,
            );
        };
        if args.category() != "dict" {
            return failure_outcome(
                "invalid_tool_arguments",
                tokens,
                wall_ms,
                Some(reply),
                facts,
            );
        }
        parsed.push((ident, provider_name, key.to_owned(), args, arguments));
    }

    let projected = parsed
        .iter()
        .map(|(_, _, key, args, _)| {
            py_object(vec![("key", py_string(key)), ("args", args.clone())])
        })
        .collect::<Vec<_>>();
    let mut result_entries = vec![("tool_calls", PythonValue::array(projected))];
    if content.category() == "str" {
        result_entries.push(("text", content.clone()));
    }
    result_entries.push((
        "usage",
        py_object(vec![
            ("tokens", py_int(tokens)),
            ("wall_ms", py_int(&BigInt::from(wall_ms))),
        ]),
    ));

    let assistant_calls = parsed
        .iter()
        .map(|(ident, provider_name, _, _, arguments)| {
            py_object(vec![
                ("id", ident.clone()),
                ("type", py_string("function")),
                ("name", py_string(provider_name)),
                ("arguments", arguments.clone()),
            ])
        })
        .collect::<Vec<_>>();
    let mut assistant_entries = vec![
        ("role", py_string("assistant")),
        (
            "content",
            if content.category() == "str" {
                content.clone()
            } else {
                py_string("")
            },
        ),
        ("tool_calls", PythonValue::array(assistant_calls)),
    ];
    if let Some(reasoning) = reply
        .member("reasoning_content")
        .filter(|reasoning| !reasoning.view().is_null())
    {
        assistant_entries.push(("reasoning_content", reasoning));
    }
    let parsed_values = parsed
        .into_iter()
        .map(|(ident, provider_name, key, args, arguments)| {
            py_object(vec![
                ("provider_id", ident),
                ("provider_name", py_string(&provider_name)),
                ("key", py_string(&key)),
                ("args", args),
                ("arguments", arguments),
            ])
        })
        .collect::<Vec<_>>();

    ProviderOutcome {
        class: ProviderOutcomeClass::Success,
        result: py_object(result_entries),
        reply: Some(reply),
        assistant_message: Some(py_object(assistant_entries)),
        tool_calls: Some(PythonValue::array(parsed_values)),
        reason: None,
        transport_facts: facts,
    }
}

fn interpret_complete_response(
    call: &PreparedCall,
    mut facts: TransportFacts,
    priced_at: &PricingInstant,
) -> ProviderOutcome {
    let wall_ms = facts.wall_ms;
    let status = facts.response.status.unwrap_or(0);
    if (300..=399).contains(&status) {
        return unknown_outcome("http_3xx", wall_ms, None, None, facts);
    }
    if status == 408 || status == 429 || (500..=599).contains(&status) {
        return unknown_outcome(&format!("http_{status}"), wall_ms, None, None, facts);
    }
    if (400..=499).contains(&status) {
        return failure_outcome("http_status", &BigInt::from(0), wall_ms, None, facts);
    }
    if status != 200 {
        return unknown_outcome(&format!("http_{status}"), wall_ms, None, None, facts);
    }

    let body = PythonValue::parse_utf8(&facts.response.bytes, PythonPolicy::default());
    let Ok(body) = body else {
        return unknown_outcome("response_not_json", wall_ms, None, None, facts);
    };
    if body.category() != "dict" {
        return unknown_outcome("response_not_object", wall_ms, None, None, facts);
    }
    if let Some(model) = member(&body, "model")
        && !string_equals(&model, MODEL)
    {
        return unknown_outcome("model_mismatch", wall_ms, None, None, facts);
    }
    let Some(choices) = member(&body, "choices") else {
        return unknown_outcome("choices_invalid", wall_ms, None, None, facts);
    };
    let Some(choice_items) = array_values(&choices) else {
        return unknown_outcome("choices_invalid", wall_ms, None, None, facts);
    };
    if choice_items.len() != 1 || choice_items[0].category() != "dict" {
        return unknown_outcome("choices_invalid", wall_ms, None, None, facts);
    }
    let choice = &choice_items[0];
    let finish = member(choice, "finish_reason").unwrap_or_else(PythonValue::null);
    let Some(message) = member(choice, "message") else {
        return unknown_outcome("message_invalid", wall_ms, None, None, facts);
    };
    if message.category() != "dict" {
        return unknown_outcome("message_invalid", wall_ms, None, None, facts);
    }
    let Some(usage) = member(&body, "usage") else {
        return unknown_outcome("usage_invalid", wall_ms, None, None, facts);
    };
    if usage.category() != "dict" {
        return unknown_outcome("usage_invalid", wall_ms, None, None, facts);
    }
    let prompt = member(&usage, "prompt_tokens").and_then(|value| exact_nonnegative_int(&value));
    let completion =
        member(&usage, "completion_tokens").and_then(|value| exact_nonnegative_int(&value));
    let (Some(prompt), Some(completion)) = (prompt, completion) else {
        return unknown_outcome("usage_invalid", wall_ms, None, None, facts);
    };
    let tokens = &prompt + &completion;
    let content = member(&message, "content").unwrap_or_else(PythonValue::null);
    let reasoning = member(&message, "reasoning_content").unwrap_or_else(PythonValue::null);
    if !reasoning.view().is_null() && reasoning.category() != "str" {
        return unknown_outcome("reasoning_invalid", wall_ms, Some(&tokens), None, facts);
    }
    let reasoning = if reasoning.view().is_null() {
        PythonValue::null()
    } else {
        reasoning
    };
    let response_id = member(&body, "id").and_then(|id| {
        if id.category() == "str" {
            id.text().filter(|text| valid_response_id(text))
        } else {
            None
        }
    });
    let (response_meta, metadata) = metadata_value(
        &body,
        &finish,
        response_id.as_deref(),
        &usage,
        &prompt,
        &completion,
        priced_at,
    );
    facts.response.metadata = response_meta;
    let reply = reply_value(
        &finish,
        &content,
        &prompt,
        &completion,
        wall_ms,
        &reasoning,
        response_id.as_deref(),
        metadata,
    );

    if string_equals(&finish, "content_filter") {
        return failure_outcome("content_filter", &tokens, wall_ms, Some(reply), facts);
    }
    if string_equals(&finish, "tool_calls") {
        return interpret_tool_calls(call, &message, &content, reply, &tokens, wall_ms, facts);
    }
    if string_equals(&finish, "stop") {
        let calls = member(&message, "tool_calls").unwrap_or_else(PythonValue::null);
        if !calls.view().is_null() && calls.category() != "list" {
            return unknown_outcome(
                "contradictory_finish",
                wall_ms,
                Some(&tokens),
                Some(reply),
                facts,
            );
        }
        if calls.category() == "list" && array_values(&calls).is_some_and(|items| !items.is_empty())
        {
            return unknown_outcome(
                "contradictory_finish",
                wall_ms,
                Some(&tokens),
                Some(reply),
                facts,
            );
        }
        if content.category() != "str" {
            return unknown_outcome(
                "content_missing",
                wall_ms,
                Some(&tokens),
                Some(reply),
                facts,
            );
        }
        let result = py_object(vec![
            ("final", py_object(vec![("text", content.clone())])),
            (
                "usage",
                py_object(vec![
                    ("tokens", py_int(&tokens)),
                    ("wall_ms", py_int(&BigInt::from(wall_ms))),
                ]),
            ),
        ]);
        let mut assistant_entries = vec![
            ("role", py_string("assistant")),
            ("content", content.clone()),
        ];
        if reasoning.category() == "str" {
            assistant_entries.push(("reasoning_content", reasoning));
        }
        return ProviderOutcome {
            class: ProviderOutcomeClass::Success,
            result,
            reply: Some(reply),
            assistant_message: Some(py_object(assistant_entries)),
            tool_calls: None,
            reason: None,
            transport_facts: facts,
        };
    }

    for known in ["length", "aborted", "insufficient_system_resource", "other"] {
        if string_equals(&finish, known) {
            return unknown_outcome(
                &format!("finish_{known}"),
                wall_ms,
                Some(&tokens),
                Some(reply),
                facts,
            );
        }
    }
    if finish.view().is_null() {
        return unknown_outcome("finish_None", wall_ms, Some(&tokens), Some(reply), facts);
    }
    unknown_outcome("finish_unknown", wall_ms, Some(&tokens), Some(reply), facts)
}

pub fn interpret(
    call: &PreparedCall,
    facts: TransportFacts,
    priced_at: PricingInstant,
) -> DispatchOutcome<ProviderOutcome> {
    let wall_ms = facts.wall_ms;
    let response_absent = facts.response.status.is_none() && facts.response.bytes.is_empty();
    if facts.lifecycle.known_not_sent_allowed() && response_absent {
        return DispatchOutcome::KnownNotSent {
            reason: transport_uncertainty_reason(&facts),
            wall_ms: exact_wall(wall_ms),
        };
    }

    let transport_complete = facts.result == TransportResult::Completed
        && facts.uncertainty == SendUncertainty::Certain
        && facts.response.complete_body
        && facts.response.status.is_some();
    if !transport_complete {
        let reason = if facts.lifecycle.known_not_sent_allowed() && !response_absent {
            "backend_outcome_contradictory".to_owned()
        } else if facts.result == TransportResult::Completed
            && facts.uncertainty == SendUncertainty::Certain
            && !facts.response.complete_body
        {
            "response_incomplete".to_owned()
        } else {
            transport_uncertainty_reason(&facts)
        };
        return send_uncertain(reason, facts);
    }

    DispatchOutcome::Responded {
        facts: interpret_complete_response(call, facts, &priced_at),
        wall_ms: exact_wall(wall_ms),
    }
}

fn replace_outcome_transport_facts(
    outcome: &mut DispatchOutcome<ProviderOutcome>,
    facts: &TransportFacts,
) {
    match outcome {
        DispatchOutcome::Responded { facts: outcome, .. } => {
            outcome.transport_facts = facts.clone();
        }
        DispatchOutcome::SendUncertain {
            available_facts: Some(outcome),
            ..
        } => {
            outcome.transport_facts = facts.clone();
        }
        DispatchOutcome::KnownNotSent { .. } | DispatchOutcome::SendUncertain { .. } => {}
    }
}

fn completed_response_boundary(facts: &TransportFacts) -> bool {
    facts.result == TransportResult::Completed
        && facts.uncertainty == SendUncertainty::Certain
        && facts.response.complete_body
        && facts.response.status.is_some()
}

/// Owner-facing interpretation path with the required InterpretPost boundary.
///
/// The pure oracle projection is performed first. The injected monotonic clock
/// is then sampled, so the post boundary is genuinely after interpretation even
/// in deterministic tests. Facts are refreshed from the still-live guard at
/// that boundary: late helper confirmations can settle the lifecycle, while
/// InterpretPost expiry or a latched join timeout makes the outcome uncertain.
/// Response bytes/status are preserved as evidence in every case.
pub fn interpret_with_post_clock(
    call: &PreparedCall,
    facts: TransportFacts,
    priced_at: PricingInstant,
    cx: &mut SendContext,
    now: &mut dyn FnMut() -> Mono,
) -> DispatchOutcome<ProviderOutcome> {
    let mut preliminary = interpret(call, facts.clone(), priced_at.clone());
    let post_at = now();
    let refreshed = refresh_transport_facts_at_interpret_post(cx, facts, post_at);
    if matches!(preliminary, DispatchOutcome::Responded { .. })
        && completed_response_boundary(&refreshed)
    {
        replace_outcome_transport_facts(&mut preliminary, &refreshed);
        preliminary
    } else {
        interpret(call, refreshed, priced_at)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::provider::deadline::{
        CompletionFact, DeadlineLedger, DriverEpoch, HelperId, LifecycleFacts, Mono, TicketId,
        WriteEvidence,
    };
    use crate::provider::guard::{DeadlineGuard, HelperIdentity, MainIdentity};
    use crate::provider::request::PreparedCall;
    use crate::provider::tools::{ToolDescriptor, ToolNameMap};
    use crate::provider::transport::{ResponseFacts, ResponseMeta, SendContext};
    use crate::provider::tz::{At, Civil};

    fn py_json(value: &PythonValue) -> serde_json::Value {
        serde_json::from_slice(&value.canonical_bytes().unwrap()).unwrap()
    }

    fn outcome_json(outcome: &ProviderOutcome) -> serde_json::Value {
        serde_json::json!({
            "class": outcome.class.as_str(),
            "result": py_json(&outcome.result),
            "reply": outcome.reply.as_ref().map(py_json).unwrap_or(serde_json::Value::Null),
            "assistant_message": outcome.assistant_message.as_ref().map(py_json).unwrap_or(serde_json::Value::Null),
            "tool_calls": outcome.tool_calls.as_ref().map(py_json).unwrap_or(serde_json::Value::Null),
            "reason": outcome.reason,
        })
    }

    fn expect_subset(expected: &serde_json::Value, actual: &serde_json::Value, path: &str) {
        match (expected, actual) {
            (serde_json::Value::Object(expected), serde_json::Value::Object(actual)) => {
                for (key, expected_value) in expected {
                    let actual_value = actual
                        .get(key)
                        .unwrap_or_else(|| panic!("missing key at {path}.{key}"));
                    expect_subset(expected_value, actual_value, &format!("{path}.{key}"));
                }
            }
            (serde_json::Value::Array(expected), serde_json::Value::Array(actual)) => {
                assert_eq!(actual.len(), expected.len(), "array length at {path}");
                for (index, expected_value) in expected.iter().enumerate() {
                    expect_subset(expected_value, &actual[index], &format!("{path}[{index}]"));
                }
            }
            _ => assert_eq!(actual, expected, "value mismatch at {path}"),
        }
    }

    fn prepared(tool_map: Option<&serde_json::Value>) -> PreparedCall {
        let mut tools = ToolNameMap::empty();
        if let Some(map) = tool_map
            .and_then(|map| map.get("by_provider"))
            .and_then(|v| v.as_object())
        {
            for (provider_name, key_value) in map {
                let key = key_value.as_str().unwrap().to_owned();
                let index = tools.descriptors.len();
                tools.descriptors.push(ToolDescriptor {
                    key: key.clone(),
                    provider_name: provider_name.clone(),
                    description: String::new(),
                    parameters: PythonValue::null(),
                });
                tools.by_provider.insert(provider_name.clone(), index);
                tools.by_key.insert(key, index);
            }
        }
        PreparedCall {
            body: PythonValue::null(),
            request_bytes: b"{}".to_vec(),
            messages: Vec::new(),
            reserve_tokens: ExactInteger::parse("1000").unwrap(),
            max_tokens: ExactInteger::parse("256").unwrap(),
            estimate: 2,
            timeout_ms: 1000,
            lease_ms: 61000,
            admission_required: 5000,
            tools,
            model: MODEL.to_owned(),
            endpoint: crate::provider::request::ENDPOINT.to_owned(),
        }
    }

    fn lifecycle_completed() -> LifecycleFacts {
        let mut ledger = DeadlineLedger::new(Mono::from_millis(100));
        assert_eq!(
            ledger.record_completion(Mono::from_millis(1)),
            CompletionFact::Timely {
                at: Mono::from_millis(1)
            }
        );
        ledger.record_write_evidence(WriteEvidence::HttpWriteObserved);
        ledger.lifecycle()
    }

    fn transport_facts(status: u16, raw: Vec<u8>, wall_ms: u64) -> TransportFacts {
        TransportFacts {
            result: TransportResult::Completed,
            response: ResponseFacts {
                status: Some(status),
                bytes: raw,
                complete_body: true,
                metadata: ResponseMeta::default(),
            },
            lifecycle: lifecycle_completed(),
            uncertainty: SendUncertainty::Certain,
            wall_ms,
            authorization_present: true,
        }
    }

    fn response_bytes(input: &serde_json::Value) -> Vec<u8> {
        if let Some(hex) = input.get("raw_hex").or_else(|| input.get("raw")) {
            return (0..hex.as_str().unwrap().len())
                .step_by(2)
                .map(|at| u8::from_str_radix(&hex.as_str().unwrap()[at..at + 2], 16).unwrap())
                .collect();
        }
        if let Some(text) = input.get("raw_text") {
            return text.as_str().unwrap().as_bytes().to_vec();
        }
        if let Some(object) = input.get("raw_object") {
            return serde_json::to_vec(object).unwrap();
        }
        Vec::new()
    }

    fn parse_aware_iso(text: &str) -> PricingInstant {
        let offset = &text[text.len() - 6..];
        let main = &text[..text.len() - 6];
        let sign = if offset.starts_with('-') {
            -1_i64
        } else {
            1_i64
        };
        let offset_hour: i64 = offset[1..3].parse().unwrap();
        let offset_minute: i64 = offset[4..6].parse().unwrap();
        let offset_microseconds = sign * (offset_hour * 3_600 + offset_minute * 60) * 1_000_000;
        let date = &main[..10];
        let time = &main[11..];
        let time_clock = time.split('.').next().unwrap();
        let mut date_parts = date.split('-');
        let mut time_parts = time_clock.split(':');
        let microsecond = if let Some((_, fraction)) = time.split_once('.') {
            let mut digits = fraction.to_owned();
            while digits.len() < 6 {
                digits.push('0');
            }
            digits[..6].parse().unwrap()
        } else {
            0
        };
        At::Fixed {
            local: Civil {
                year: date_parts.next().unwrap().parse().unwrap(),
                month: date_parts.next().unwrap().parse().unwrap(),
                day: date_parts.next().unwrap().parse().unwrap(),
                hour: time_parts.next().unwrap().parse().unwrap(),
                minute: time_parts.next().unwrap().parse().unwrap(),
                second: time_parts.next().unwrap().parse().unwrap(),
                microsecond,
                fold: false,
            },
            offset_microseconds,
        }
    }

    fn priced_at(input: Option<&serde_json::Value>) -> PricingInstant {
        let Some(input) = input else {
            return At::Naive;
        };
        match input.get("kind").and_then(|kind| kind.as_str()) {
            Some("aware_iso") => parse_aware_iso(input["value"].as_str().unwrap()),
            _ => At::Naive,
        }
    }

    fn run_case(input: &serde_json::Value) -> ProviderOutcome {
        let call = prepared(
            input
                .get("prepared")
                .and_then(|prepared| prepared.get("tool_map")),
        );
        let facts = transport_facts(
            input["status"].as_u64().unwrap() as u16,
            response_bytes(input),
            input
                .get("wall_ms")
                .and_then(|wall| wall.as_u64())
                .unwrap_or(0),
        );
        let at = priced_at(input.get("priced_at"));
        match interpret(&call, facts, at) {
            DispatchOutcome::Responded { facts, .. } => facts,
            other => panic!("expected Responded, got {other:?}"),
        }
    }

    #[test]
    fn all_frozen_interpret_vectors_match_oracle_shape() {
        const VECTORS: &str = include_str!("../../../../../vectors/v5/provider/interpret.json");
        let vectors: serde_json::Value = serde_json::from_str(VECTORS).unwrap();
        let mut covered = 0;
        for case in vectors["cases"].as_array().unwrap() {
            covered += 1;
            let outcome = run_case(&case["input"]);
            expect_subset(
                &case["expected"],
                &outcome_json(&outcome),
                case["id"].as_str().unwrap(),
            );
        }
        assert_eq!(covered, 5);
    }

    #[test]
    fn all_52_interpret_controls_match_reference() {
        const CONTROLS: &str = include_str!("../../../../../tests/fixtures/c1_controls.json");
        let controls: serde_json::Value = serde_json::from_str(CONTROLS).unwrap();
        let mut covered = 0;
        for case in controls["cases"].as_array().unwrap() {
            if case["family"].as_str() != Some("PROVIDER-INTERPRET") {
                continue;
            }
            covered += 1;
            let outcome = run_case(&case["input"]);
            expect_subset(
                &case["expect"],
                &outcome_json(&outcome),
                case["id"].as_str().unwrap(),
            );
        }
        assert_eq!(covered, 52);
    }

    #[test]
    fn transport_uncertainty_preserves_response_facts_in_available_outcome() {
        let call = prepared(None);
        let mut facts = transport_facts(200, b"{}".to_vec(), 7);
        facts.uncertainty = SendUncertainty::WriteIndeterminate;
        facts.result = TransportResult::DeadlineExceeded;
        let outcome = interpret(&call, facts, At::Naive);
        let DispatchOutcome::SendUncertain {
            available_facts: Some(outcome),
            reason,
            ..
        } = outcome
        else {
            panic!("expected SendUncertain");
        };
        assert_eq!(reason, "write_indeterminate");
        assert_eq!(outcome.transport_facts.response.bytes, b"{}");
        assert_eq!(outcome.transport_facts.response.status, Some(200));
    }

    #[test]
    fn zero_write_terminal_deadline_is_known_not_sent() {
        let call = prepared(None);
        let mut ledger = DeadlineLedger::new(Mono::from_millis(0));
        assert_eq!(
            ledger.check(
                crate::provider::deadline::Phase::Queue,
                Mono::from_millis(0)
            ),
            crate::provider::deadline::Check::Expired
        );
        ledger.record_write_evidence(WriteEvidence::ZeroHttpWriteObserved);
        let facts = TransportFacts {
            result: TransportResult::DeadlineExceeded,
            response: ResponseFacts::default(),
            lifecycle: ledger.lifecycle(),
            uncertainty: SendUncertainty::Certain,
            wall_ms: 0,
            authorization_present: true,
        };
        assert!(matches!(
            interpret(&call, facts, At::Naive),
            DispatchOutcome::KnownNotSent { .. }
        ));
    }

    #[test]
    fn tool_map_indexes_are_not_confused_by_btreemap_order() {
        let mut tools = ToolNameMap::empty();
        let first = tools.descriptors.len();
        tools.descriptors.push(ToolDescriptor {
            key: "first.key".to_owned(),
            provider_name: "zeta".to_owned(),
            description: String::new(),
            parameters: PythonValue::null(),
        });
        tools.by_provider.insert("zeta".to_owned(), first);
        tools.by_key.insert("first.key".to_owned(), first);
        let second = tools.descriptors.len();
        tools.descriptors.push(ToolDescriptor {
            key: "second.key".to_owned(),
            provider_name: "alpha".to_owned(),
            description: String::new(),
            parameters: PythonValue::null(),
        });
        tools.by_provider.insert("alpha".to_owned(), second);
        tools.by_key.insert("second.key".to_owned(), second);
        assert_eq!(tools.key_for_provider("zeta"), Some("first.key"));
        assert_eq!(tools.key_for_provider("alpha"), Some("second.key"));
    }

    fn successful_response_bytes() -> Vec<u8> {
        serde_json::to_vec(&serde_json::json!({
            "id": "resp_ok",
            "model": MODEL,
            "choices": [{
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": "done"}
            }],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1}
        }))
        .unwrap()
    }

    fn owner_context(deadline_ms: u64) -> SendContext {
        SendContext::new(DeadlineGuard::new(
            Mono::from_millis(deadline_ms),
            TicketId::from("ticket"),
            DriverEpoch::from("epoch"),
        ))
    }

    fn incomplete_helper_context() -> (SendContext, TransportFacts) {
        let mut cx = owner_context(100);
        let helper = HelperId::from("helper");
        cx.guard.register_main(MainIdentity::from("main"));
        cx.guard
            .register_helper(helper.clone(), HelperIdentity::from("helper"));
        cx.guard
            .record_write_evidence(WriteEvidence::HttpWriteObserved);
        cx.guard.record_completion(Mono::from_millis(10));
        cx.guard.record_main_termination(Mono::from_millis(11));
        cx.guard.record_main_join(Mono::from_millis(12));
        let mut facts = transport_facts(200, successful_response_bytes(), 3);
        facts.lifecycle = cx.guard.lifecycle();
        facts.uncertainty = SendUncertainty::LifecycleIncomplete;
        cx.guard
            .record_helper_termination(&helper, Mono::from_millis(20));
        cx.guard.record_helper_join(&helper, Mono::from_millis(21));
        (cx, facts)
    }

    fn clean_owner_context() -> SendContext {
        let mut cx = owner_context(100);
        cx.guard.register_main(MainIdentity::from("main"));
        cx.guard
            .record_write_evidence(WriteEvidence::HttpWriteObserved);
        cx.guard.record_completion(Mono::from_millis(10));
        cx.guard.record_main_termination(Mono::from_millis(11));
        cx.guard.record_main_join(Mono::from_millis(12));
        cx
    }

    #[test]
    fn interpret_post_uses_refreshed_helper_join_facts() {
        let call = prepared(None);
        let (mut cx, facts) = incomplete_helper_context();
        let outcome = interpret_with_post_clock(&call, facts, At::Naive, &mut cx, &mut || {
            Mono::from_millis(30)
        });
        let DispatchOutcome::Responded { facts, .. } = outcome else {
            panic!("expected refreshed Responded outcome");
        };
        assert_eq!(facts.class, ProviderOutcomeClass::Success);
        assert!(
            facts
                .transport_facts
                .lifecycle
                .missing_confirmations
                .is_empty()
        );
        assert_eq!(facts.transport_facts.uncertainty, SendUncertainty::Certain);
    }

    #[test]
    fn interpret_post_expiry_makes_response_uncertain_without_erasing_evidence() {
        let call = prepared(None);
        let mut cx = clean_owner_context();
        let facts = transport_facts(200, successful_response_bytes(), 3);
        let outcome = interpret_with_post_clock(&call, facts, At::Naive, &mut cx, &mut || {
            Mono::from_millis(100)
        });
        let DispatchOutcome::SendUncertain {
            reason,
            available_facts: Some(available),
            ..
        } = outcome
        else {
            panic!("expected InterpretPost SendUncertain outcome");
        };
        assert_eq!(reason, "interpret_post_deadline_exceeded");
        assert_eq!(
            available.transport_facts.uncertainty,
            SendUncertainty::InterpretPostExpired
        );
        assert_eq!(available.transport_facts.response.status, Some(200));
        assert_eq!(
            available.transport_facts.response.bytes,
            successful_response_bytes()
        );
    }

    #[test]
    fn interpret_post_join_timeout_is_refreshed_without_erasing_response_evidence() {
        let call = prepared(None);
        let mut cx = owner_context(100);
        let helper = HelperId::from("helper");
        cx.guard.register_main(MainIdentity::from("main"));
        cx.guard
            .register_helper(helper, HelperIdentity::from("helper"));
        cx.guard
            .record_write_evidence(WriteEvidence::HttpWriteObserved);
        cx.guard.record_completion(Mono::from_millis(10));
        cx.guard.record_main_termination(Mono::from_millis(11));
        cx.guard.record_main_join(Mono::from_millis(12));
        let mut facts = transport_facts(200, successful_response_bytes(), 3);
        facts.lifecycle = cx.guard.lifecycle();
        facts.uncertainty = SendUncertainty::LifecycleIncomplete;
        let outcome = interpret_with_post_clock(&call, facts, At::Naive, &mut cx, &mut || {
            Mono::from_millis(5101)
        });
        let DispatchOutcome::SendUncertain {
            reason,
            available_facts: Some(available),
            ..
        } = outcome
        else {
            panic!("expected join-timeout SendUncertain outcome");
        };
        assert_eq!(reason, "join_timeout");
        assert!(available.transport_facts.lifecycle.join_timeout);
        assert!(available.transport_facts.lifecycle.process_exit_required());
        assert!(
            !available
                .transport_facts
                .lifecycle
                .accounting()
                .qualification_release_allowed
        );
        assert_eq!(available.transport_facts.response.status, Some(200));
        assert_eq!(
            available.transport_facts.response.bytes,
            successful_response_bytes()
        );
    }

    #[test]
    fn metadata_omits_peak_and_cost_when_unpriced_but_includes_both_when_priced() {
        let call = prepared(None);
        let facts = transport_facts(200, successful_response_bytes(), 3);
        let DispatchOutcome::Responded {
            facts: unpriced, ..
        } = interpret(&call, facts.clone(), At::Naive)
        else {
            panic!("expected successful response");
        };
        let metadata = &py_json(unpriced.reply.as_ref().unwrap())["provider_metadata"];
        assert!(metadata.get("peak").is_none());
        assert!(metadata.get("cost_usd").is_none());
        assert_eq!(metadata["pricing_revision"], PRICING_REVISION);

        let DispatchOutcome::Responded { facts: priced, .. } = interpret(
            &call,
            facts,
            priced_at(Some(&serde_json::json!({
                "kind": "aware_iso",
                "value": "2026-01-05T01:00:00+00:00"
            }))),
        ) else {
            panic!("expected successful priced response");
        };
        let metadata = &py_json(priced.reply.as_ref().unwrap())["provider_metadata"];
        assert_eq!(metadata["peak"], true);
        assert!(metadata["cost_usd"].as_str().is_some());
    }
}
