//! PRIVATE SOURCE DRAFT — UNCOMPILED / UNINTEGRATED / UNVERIFIED.
//! Pure result contracts. Oracle: v24/host/tool_results.py.
use crate::schema::{Failure, Node, Result, Value, View, int_cmp, utf8};
use std::cmp::Ordering;
fn invalid() -> Failure {
    Failure::stable("ToolResultError", "invalid_tool_output", "results")
}
fn outcome() -> Failure {
    Failure::stable("ToolResultError", "invalid_outcome", "results")
}
fn json(v: View<'_>) -> Result<Vec<u8>> {
    v.j_bytes().map_err(normalize_json_error)
}
fn get<'a>(v: View<'a>, s: &str) -> Result<View<'a>> {
    v.member(s).ok_or_else(invalid)
}
pub fn assert_content(content: View<'_>) -> Result<()> {
    let blocks = content
        .list()
        .filter(|a| (1..=16).contains(&a.len()))
        .ok_or_else(invalid)?;
    for i in blocks {
        let b = content.child(*i);
        if !b.exact_dict()
            || !b.key_set(&["type", "text"])
            || !get(b, "type")?.is_text("text")
            || get(b, "text")?.text().is_none()
        {
            return Err(invalid());
        }
    }
    json(content)?;
    Ok(())
}
pub fn assert_meta(meta: View<'_>) -> Result<()> {
    if meta.object().is_none() {
        return Err(invalid());
    }
    json(meta)?;
    Ok(())
}
pub fn assert_builtin_meta(meta: View<'_>) -> Result<()> {
    if meta.is_null() || meta.object().is_some_and(|m| m.is_empty()) {
        Ok(())
    } else {
        Err(invalid())
    }
}
pub fn python_whitespace(c: char) -> bool {
    c.is_whitespace() || matches!(c, '\u{1c}'..='\u{1f}')
}
pub fn message_is_leaked(message: &str) -> bool {
    if [
        "\0",
        "Traceback (",
        "stack trace",
        concat!("DEEPSEEK_API_KEY", "="),
        concat!("OPENAI_API_KEY", "="),
    ]
    .iter()
    .any(|s| message.contains(s))
    {
        return true;
    }
    message
        .split(python_whitespace)
        .filter(|s| !s.is_empty())
        .any(|t| {
            let b = t.as_bytes();
            t.starts_with('/')
                || t.starts_with("\\\\")
                || (b.len() >= 3
                    && b[0].is_ascii_alphabetic()
                    && b[1] == b':'
                    && matches!(b[2], b'/' | b'\\'))
        })
}
pub fn assert_error(error: View<'_>) -> Result<()> {
    if !error.exact_dict() || !error.key_set(&["code", "message"]) {
        return Err(invalid());
    }
    let code = utf8(get(error, "code")?.text().ok_or_else(invalid)?).map_err(|_| invalid())?;
    let b = code.as_bytes();
    if !(1..=64).contains(&b.len())
        || !b[0].is_ascii_lowercase()
        || !b[1..]
            .iter()
            .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || *c == b'_')
    {
        return Err(invalid());
    }
    let message =
        utf8(get(error, "message")?.text().ok_or_else(invalid)?).map_err(|_| invalid())?;
    if message.len() > 1024 || message_is_leaked(&message) {
        return Err(invalid());
    }
    Ok(())
}
pub fn assert_success_output(obj: View<'_>) -> Result<()> {
    if !obj.key_set(&["value", "content"]) && !obj.key_set(&["value", "content", "meta"]) {
        return Err(invalid());
    }
    json(get(obj, "value")?)?;
    assert_content(get(obj, "content")?)?;
    if let Some(m) = obj.member("meta") {
        assert_meta(m)?;
    }
    Ok(())
}
pub fn assert_failure_output(obj: View<'_>) -> Result<()> {
    if !obj.key_set(&["error", "content"]) && !obj.key_set(&["error", "content", "meta"]) {
        return Err(invalid());
    }
    assert_error(get(obj, "error")?)?;
    assert_content(get(obj, "content")?)?;
    if let Some(m) = obj.member("meta") {
        assert_meta(m)?;
    }
    Ok(())
}
pub fn assert_unknown_output(obj: View<'_>) -> Result<()> {
    if !obj.key_set(&["error"]) {
        return Err(invalid());
    }
    assert_error(get(obj, "error")?)
}
pub fn assert_usage(usage: View<'_>) -> Result<()> {
    if !usage.key_set(&["wall_ms"])
        || usage
            .member("wall_ms")
            .and_then(View::safe_int)
            .is_none_or(|n| n < 0)
    {
        return Err(outcome());
    }
    Ok(())
}
fn normalized_meta(meta: Option<View<'_>>) -> Result<Value> {
    match meta {
        Some(m) if !m.is_null() => Ok(m.own()),
        _ => Value::object(Vec::new()),
    }
}
pub fn success_output(value: View<'_>, content: View<'_>, meta: Option<View<'_>>) -> Result<Value> {
    let out = Value::object(vec![
        ("value", value.own()),
        ("content", content.own()),
        ("meta", normalized_meta(meta)?),
    ])?;
    assert_success_output(out.view())?;
    Ok(out)
}
pub fn failure_output(
    code: View<'_>,
    message: View<'_>,
    content: View<'_>,
    meta: Option<View<'_>>,
) -> Result<Value> {
    let error = Value::object(vec![("code", code.own()), ("message", message.own())])?;
    let out = Value::object(vec![
        ("error", error),
        ("content", content.own()),
        ("meta", normalized_meta(meta)?),
    ])?;
    assert_failure_output(out.view())?;
    Ok(out)
}
pub fn unknown_output(code: View<'_>, message: View<'_>) -> Result<Value> {
    let out = Value::object(vec![(
        "error",
        Value::object(vec![("code", code.own()), ("message", message.own())])?,
    )])?;
    assert_unknown_output(out.view())?;
    Ok(out)
}
#[derive(Clone, Debug)]
pub struct ToolDispatchResult {
    class: String,
    result: Value,
    model_text: Value,
}
impl ToolDispatchResult {
    pub fn validate(class: View<'_>, result: View<'_>, model_text: View<'_>) -> Result<Self> {
        let c = if class.is_text("success") {
            "success"
        } else if class.is_text("failure") {
            "failure"
        } else if class.is_text("unknown") {
            "unknown"
        } else {
            return Err(outcome());
        };
        if !result.key_set(&["status", "output", "usage"]) {
            return Err(outcome());
        }
        let status = result.member("status").unwrap();
        if (!status.is_text("ok") && !status.is_text("error"))
            || ((c == "success") != status.is_text("ok"))
        {
            return Err(outcome());
        }
        if model_text.text().is_none()
            || (c == "unknown" && model_text.text().is_some_and(|s| !s.is_empty()))
        {
            return Err(outcome());
        }
        assert_usage(result.member("usage").unwrap())?;
        let output = result.member("output").unwrap();
        match c {
            "success" => assert_success_output(output)?,
            "failure" => assert_failure_output(output)?,
            _ => assert_unknown_output(output)?,
        }
        Ok(Self {
            class: c.to_owned(),
            result: result.own(),
            model_text: model_text.own(),
        })
    }
    pub fn class(&self) -> &str {
        &self.class
    }
    pub fn result(&self) -> &Value {
        &self.result
    }
    pub fn model_text(&self) -> &Value {
        &self.model_text
    }
}
pub fn join_content(content: View<'_>) -> Result<Vec<u32>> {
    assert_content(content)?;
    let mut text = Vec::new();
    for (i, index) in content.list().unwrap().iter().enumerate() {
        if i != 0 {
            text.push(10);
        }
        text.extend(
            content
                .child(*index)
                .member("text")
                .unwrap()
                .text()
                .unwrap(),
        );
    }
    Ok(text)
}
pub fn frame_bytes(value: View<'_>) -> Result<usize> {
    let frame = Value::object(vec![
        ("ok", Value::bool(true)),
        ("v", Value::integer(2)),
        ("result", Value::object(vec![("value", value.own())])?),
    ])?;
    Ok(json(frame.view())?.len() + 1)
}
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Measures {
    pub args: usize,
    pub value: usize,
    pub content: usize,
    pub meta: usize,
    pub frame: usize,
}
pub fn measure(
    args: View<'_>,
    value: View<'_>,
    content: View<'_>,
    meta: Option<View<'_>>,
) -> Result<Measures> {
    // Preserve field evaluation order. No shape validation or descriptor cap.
    let args = json(args)?.len();
    let value_bytes = json(value)?.len();
    let content = json(content)?.len();
    let meta = json(normalized_meta(meta)?.view())?.len();
    let frame = frame_bytes(value)?;
    Ok(Measures {
        args,
        value: value_bytes,
        content,
        meta,
        frame,
    })
}
pub fn classify_frame(total: View<'_>) -> Result<&'static str> {
    fn le(v: View<'_>, limit: i64) -> Result<bool> {
        match v.node() {
            Node::Bool(b) => Ok(i64::from(*b) <= limit),
            Node::Number(_) if v.integer().is_some() => {
                Ok(int_cmp(v.integer().unwrap(), &limit.to_string()) != Ordering::Greater)
            }
            Node::Number(n) => Ok(n
                .parse::<f64>()
                .map_err(|_| Failure::exception("ValueError", "results.classify"))?
                <= limit as f64),
            _ => Err(Failure::exception("TypeError", "results.classify")),
        }
    }
    if le(total, 60000)? {
        Ok("within_builtin_target")
    } else if le(total, 65536)? {
        Ok("over_builtin_target_transport_valid")
    } else {
        Ok("stdout_limit_unknown")
    }
}

fn normalize_json_error(e: Failure) -> Failure {
    if e.class == "CanonicalError" || e.class == "RecursionError" {
        invalid()
    } else {
        e
    }
}
#[cfg(test)]
mod b1_json_error_boundary_cases {
    use super::*;
    #[test]
    #[ignore = "PRIVATE 03 UNCOMPILED; error injection maps existing boundary, not real allocator exhaustion"]
    fn b1_json_error_boundary_keeps_memory_error_unhandled() {
        for class in ["CanonicalError", "RecursionError"] {
            let got = normalize_json_error(Failure::exception(class, "gate-only.injected.J"));
            assert_eq!(got.reason, Some("invalid_tool_output"));
        }
        let memory = Failure::exception("MemoryError", "gate-only.injected.J");
        assert_eq!(normalize_json_error(memory.clone()), memory);
        let other = Failure::exception("UnicodeEncodeError", "gate-only.injected.J");
        assert_eq!(normalize_json_error(other.clone()), other);
    }
}
