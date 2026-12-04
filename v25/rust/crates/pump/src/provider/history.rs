use std::collections::BTreeMap;
use std::str::FromStr;

use bigdecimal::num_bigint::BigInt;

use crate::canonical::{PythonPolicy, PythonValue, PythonView};
use crate::journal::Record;
use crate::provider::request::Message;

enum TimelineItem {
    Message(Message),
    Assistant { effect: Vec<u32>, message: Message },
}

fn copy_number(number: &str) -> Option<PythonValue> {
    PythonValue::parse_utf8(number.as_bytes(), PythonPolicy::default()).ok()
}

/// Copy only the addressed semantic subtree out of a journal record. In
/// particular this deliberately avoids `PythonValue::subtree`, whose current
/// arena implementation snapshots the complete record document for every
/// extracted message and would make journal reconstruction quadratic.
fn copy_view(view: PythonView<'_>) -> Option<PythonValue> {
    if view.is_null() {
        return Some(PythonValue::null());
    }
    if let Some(value) = view.boolean() {
        return Some(PythonValue::bool(value));
    }
    if let Some(points) = view.codepoints() {
        return PythonValue::from_text(points.to_vec()).ok();
    }
    if let Some(number) = view.number() {
        return copy_number(number);
    }
    if let Some(items) = view.array_items() {
        let mut values = Vec::new();
        for item in items {
            values.push(copy_view(item)?);
        }
        return Some(PythonValue::array(values));
    }
    if let Some(items) = view.object_items_in_input_order() {
        let mut values = Vec::new();
        for (key, item) in items {
            values.push((key.to_vec(), copy_view(item)?));
        }
        return PythonValue::object(values).ok();
    }
    if let Some(items) = view.object_items() {
        let mut values = Vec::new();
        for (key, item) in items {
            values.push((key.to_vec(), copy_view(item)?));
        }
        return PythonValue::object(values).ok();
    }
    None
}

fn list_values(root: &PythonValue, view: PythonView<'_>) -> Option<Vec<PythonValue>> {
    let mut values = Vec::new();
    for item in view.array_items()? {
        values.push(copy_view(item)?);
    }
    let _ = root;
    Some(values)
}

fn ordinal_key(view: PythonView<'_>) -> Option<BigInt> {
    if let Some(value) = view.boolean() {
        return Some(BigInt::from(if value { 1 } else { 0 }));
    }
    let number = view.number()?;
    if number.contains(['.', 'e', 'E']) || matches!(number, "NaN" | "Infinity" | "-Infinity") {
        return None;
    }
    BigInt::from_str(number).ok()
}

fn text_eq(view: PythonView<'_>, expected: &str) -> bool {
    view.codepoints().is_some_and(|actual| {
        actual.len() == expected.chars().count()
            && actual.iter().copied().eq(expected.chars().map(u32::from))
    })
}

/// Rebuild the provider history timeline in journal order. This intentionally
/// has no NoSeed/OrphanToolResult/DuplicateToolResult failures: those are not
/// oracle behaviors. Tool buckets are created whenever a type-valid tool result
/// is seen, but are projected only at each matching assistant message; repeated
/// assistant records reproject the same bucket exactly as the Python oracle does.
pub fn build_history(records: &[Record]) -> Vec<Message> {
    let mut seed: Option<Vec<Message>> = None;
    let mut timeline = Vec::new();
    let mut tools: BTreeMap<Vec<u32>, Vec<(BigInt, Message)>> = BTreeMap::new();

    for record in records {
        let root = record.value().view();
        let Some(payload) = root.member("payload") else {
            continue;
        };
        match record.event_type() {
            "effect_prepared" => {
                if seed.is_none()
                    && let Some(seed_view) = payload.member("seed_messages")
                    && seed_view.array_items().is_some()
                    && let Some(values) = list_values(record.value(), seed_view)
                {
                    seed = Some(values);
                }
                if let Some(appended) = payload.member("appended_messages")
                    && appended.array_items().is_some()
                    && let Some(values) = list_values(record.value(), appended)
                {
                    for message in values {
                        timeline.push(TimelineItem::Message(message));
                    }
                }
            }
            "dispatch_finished" => {
                let Some(kind) = payload.member("kind") else {
                    continue;
                };
                if text_eq(kind, "model_call") {
                    let Some(assistant) = payload.member("assistant_message") else {
                        continue;
                    };
                    if assistant.object_items().is_none() {
                        continue;
                    }
                    let Some(message) = copy_view(assistant) else {
                        continue;
                    };
                    let effect = record.effect_id().codepoints().to_vec();
                    timeline.push(TimelineItem::Assistant {
                        effect: effect.clone(),
                        message,
                    });
                    tools.entry(effect).or_default();
                } else if text_eq(kind, "tool_call") {
                    let Some(tool_message) = payload.member("tool_message") else {
                        continue;
                    };
                    if tool_message.object_items().is_none() {
                        continue;
                    }
                    let valid_parent = payload
                        .member("parent_effect_id")
                        .and_then(|parent| parent.codepoints())
                        .map(|parent| parent.to_vec());
                    let valid_ordinal = payload.member("ordinal").and_then(ordinal_key);
                    let (Some(parent), Some(ordinal)) = (valid_parent, valid_ordinal) else {
                        continue;
                    };
                    let Some(message) = copy_view(tool_message) else {
                        continue;
                    };
                    tools.entry(parent).or_default().push((ordinal, message));
                }
            }
            _ => {}
        }
    }

    let mut projected = Vec::new();
    for item in timeline {
        match item {
            TimelineItem::Message(message) => projected.push(message),
            TimelineItem::Assistant { effect, message } => {
                projected.push(message);
                if let Some(bucket) = tools.get_mut(&effect) {
                    // Rust's stable sort preserves journal insertion order for
                    // equal ordinals, matching Python's stable sorted(...).
                    bucket.sort_by(|left, right| left.0.cmp(&right.0));
                    for (_, tool_message) in bucket.iter() {
                        projected.push(tool_message.clone());
                    }
                }
            }
        }
    }
    let mut out = seed.unwrap_or_default();
    out.extend(projected);
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::journal::{HostJournal, JournalText};
    use std::path::PathBuf;

    fn parse_python(value: &serde_json::Value) -> PythonValue {
        PythonValue::parse_utf8(
            serde_json::to_vec(value).unwrap().as_slice(),
            PythonPolicy::default(),
        )
        .unwrap()
    }

    fn journal_path(test: &str) -> PathBuf {
        let mut path = std::env::temp_dir();
        path.push(format!(
            "pg-agent-c1-history-{test}-{}-{}.jsonl",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        path
    }

    fn augment_payload(record: &serde_json::Value) -> serde_json::Value {
        let event = record["event_type"].as_str().unwrap();
        let mut payload = record["payload"].as_object().unwrap().clone();
        let kind = payload
            .get("kind")
            .and_then(|kind| kind.as_str())
            .unwrap_or("model_call")
            .to_owned();
        payload.insert("kind".to_owned(), serde_json::Value::String(kind.clone()));
        payload
            .entry("request".to_owned())
            .or_insert(serde_json::Value::Null);
        payload
            .entry("claim".to_owned())
            .or_insert(serde_json::Value::Null);
        if event == "effect_prepared" {
            payload
                .entry("seed_messages".to_owned())
                .or_insert(serde_json::Value::Null);
            payload
                .entry("appended_messages".to_owned())
                .or_insert(serde_json::Value::Null);
        } else if event == "dispatch_finished" && kind == "model_call" {
            for key in [
                "outcome",
                "http_status",
                "raw_response_base64",
                "wall_ms",
                "mapping",
                "assistant_message",
                "tool_calls",
                "reason",
            ] {
                payload
                    .entry(key.to_owned())
                    .or_insert(serde_json::Value::Null);
            }
        } else if event == "dispatch_finished" && kind == "tool_call" {
            for key in [
                "outcome",
                "tool_result",
                "tool_message",
                "parent_effect_id",
                "ordinal",
                "reason",
            ] {
                payload
                    .entry(key.to_owned())
                    .or_insert(serde_json::Value::Null);
            }
        }
        serde_json::Value::Object(payload)
    }

    fn records_from_controls(
        input_records: &[serde_json::Value],
        test: &str,
    ) -> (Vec<Record>, PathBuf) {
        let path = journal_path(test);
        let mut journal = HostJournal::open(&path).unwrap();
        for record in input_records {
            let payload = parse_python(&augment_payload(record));
            journal
                .append(
                    record["event_type"].as_str().unwrap(),
                    record["effect_id"].as_str().unwrap(),
                    "0000000000000000000000000000000000000000000000000000000000000000",
                    &payload,
                    Some("run"),
                    None,
                )
                .unwrap();
        }
        let records = journal.records_for_run(&JournalText::from_text("run"));
        journal.close().unwrap();
        (records, path)
    }

    fn canonical_json(values: &[Message]) -> serde_json::Value {
        let array = PythonValue::array(values.to_vec());
        serde_json::from_slice(&array.canonical_bytes().unwrap()).unwrap()
    }

    #[test]
    fn frozen_history_next_request_vector_matches_provider_build() {
        use crate::provider::request::{AdapterConfig, build};

        const VECTORS: &str = include_str!("../../../../../vectors/v5/provider/history.json");
        let vectors: serde_json::Value = serde_json::from_str(VECTORS).unwrap();
        let cases = vectors["cases"].as_array().unwrap();
        assert_eq!(cases.len(), 1);
        let case = &cases[0];
        let input = &case["input"];
        let history_value = parse_python(&input["history"]);
        let history = history_value
            .view()
            .array_items()
            .unwrap()
            .map(copy_view)
            .collect::<Option<Vec<_>>>()
            .unwrap();
        let effect = parse_python(&serde_json::json!({"request": input["request"]}));
        let prepared = build(
            &effect,
            &history,
            &[],
            &AdapterConfig {
                credentials_present: true,
                body_byte_ceiling: None,
                timeout_s: 30.0,
            },
        )
        .unwrap();
        let actual_body: serde_json::Value =
            serde_json::from_slice(&prepared.body.canonical_bytes().unwrap()).unwrap();
        assert_eq!(actual_body, case["expected"]["body"]);
        let actual_messages = canonical_json(&prepared.messages);
        assert_eq!(actual_messages, case["expected"]["messages"]);
    }

    #[test]
    fn all_history_controls_match_reference_oracle_semantics_with_real_journal() {
        const CONTROLS: &str = include_str!("../../../../../tests/fixtures/c1_controls.json");
        let controls: serde_json::Value = serde_json::from_str(CONTROLS).unwrap();
        let mut covered = 0;
        for (index, case) in controls["cases"].as_array().unwrap().iter().enumerate() {
            if case["family"].as_str() != Some("HISTORY-NEXT") {
                continue;
            }
            covered += 1;
            let input_records = case["input"]["records"].as_array().unwrap();
            let (records, path) = records_from_controls(input_records, &format!("control{index}"));
            let history = build_history(&records);
            let _ = std::fs::remove_file(path);
            assert_eq!(
                canonical_json(&history),
                case["expect"]["history"],
                "{}",
                case["id"]
            );
        }
        assert_eq!(covered, 7);
    }

    #[test]
    fn bucket_exists_before_parent_and_duplicate_assistant_reprojects_it() {
        let input = serde_json::json!([
            {
                "effect_id":"tool-early",
                "event_type":"dispatch_finished",
                "payload":{
                    "kind":"tool_call",
                    "ordinal":0,
                    "parent_effect_id":"model-later",
                    "tool_message":{"role":"tool","tool_call_id":"c","content":"early"}
                }
            },
            {
                "effect_id":"model-later",
                "event_type":"dispatch_finished",
                "payload":{
                    "kind":"model_call",
                    "assistant_message":{"role":"assistant","content":"","reasoning_content":"r","tool_calls":[{"id":"c","name":"read","arguments":"{}"}]}
                }
            },
            {
                "effect_id":"model-later",
                "event_type":"dispatch_finished",
                "payload":{
                    "kind":"model_call",
                    "assistant_message":{"role":"assistant","content":"","reasoning_content":"r","tool_calls":[{"id":"c","name":"read","arguments":"{}"}]}
                }
            }
        ]);
        let (records, path) =
            records_from_controls(input.as_array().unwrap(), "duplicate-assistant");
        let history = build_history(&records);
        let _ = std::fs::remove_file(path);
        let json = canonical_json(&history);
        let assistants = json
            .as_array()
            .unwrap()
            .iter()
            .filter(|message| message["role"] == "assistant")
            .count();
        let tools = json
            .as_array()
            .unwrap()
            .iter()
            .filter(|message| message["role"] == "tool")
            .count();
        assert_eq!(assistants, 2);
        assert_eq!(tools, 2);
    }

    #[test]
    fn arbitrary_size_negative_and_bool_ordinals_follow_python_sorting() {
        // Append raw JSON text directly: serde_json cannot represent this
        // integer width, while both the journal parser and oracle domain can.
        let huge = "12345678901234567890123456789012345678901234567890";
        let path = journal_path("ordinals");
        let mut journal = HostJournal::open(&path).unwrap();
        let digest = "0000000000000000000000000000000000000000000000000000000000000000";
        let mut append = |effect: &str, payload: &str| {
            let payload =
                PythonValue::parse_utf8(payload.as_bytes(), PythonPolicy::default()).unwrap();
            journal
                .append(
                    "dispatch_finished",
                    effect,
                    digest,
                    &payload,
                    Some("run"),
                    None,
                )
                .unwrap();
        };
        append(
            "model1",
            r#"{"kind":"model_call","request":null,"claim":null,"outcome":null,"http_status":null,"raw_response_base64":null,"wall_ms":null,"mapping":null,"assistant_message":{"role":"assistant","content":"","reasoning_content":"r","tool_calls":[{"id":"c","name":"read","arguments":"{}"}]},"tool_calls":null,"reason":null}"#,
        );
        append(
            "t-huge",
            &format!(
                r#"{{"kind":"tool_call","request":null,"claim":null,"outcome":null,"tool_result":null,"tool_message":{{"role":"tool","tool_call_id":"c","content":"huge"}},"parent_effect_id":"model1","ordinal":{huge},"reason":null}}"#
            ),
        );
        append(
            "t-negative",
            r#"{"kind":"tool_call","request":null,"claim":null,"outcome":null,"tool_result":null,"tool_message":{"role":"tool","tool_call_id":"c","content":"negative"},"parent_effect_id":"model1","ordinal":-1,"reason":null}"#,
        );
        append(
            "t-bool",
            r#"{"kind":"tool_call","request":null,"claim":null,"outcome":null,"tool_result":null,"tool_message":{"role":"tool","tool_call_id":"c","content":"bool-zero"},"parent_effect_id":"model1","ordinal":false,"reason":null}"#,
        );
        append(
            "t-float",
            r#"{"kind":"tool_call","request":null,"claim":null,"outcome":null,"tool_result":null,"tool_message":{"role":"tool","tool_call_id":"c","content":"float-rejected"},"parent_effect_id":"model1","ordinal":0.0,"reason":null}"#,
        );
        let records = journal.records_for_run(&JournalText::from_text("run"));
        journal.close().unwrap();
        let history = build_history(&records);
        let _ = std::fs::remove_file(path);
        let json = canonical_json(&history);
        let contents = json
            .as_array()
            .unwrap()
            .iter()
            .filter_map(|message| message["content"].as_str())
            .collect::<Vec<_>>();
        assert_eq!(contents, vec!["", "negative", "bool-zero", "huge"]);
    }
}
