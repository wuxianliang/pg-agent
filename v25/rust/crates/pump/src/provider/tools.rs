use std::collections::BTreeMap;

use sha2::{Digest, Sha256};

use crate::canonical::PythonValue;

pub const RESERVED_KEY: &str = "agent.spawn";

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ToolDescriptor {
    pub key: String,
    pub provider_name: String,
    pub description: String,
    pub parameters: PythonValue,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ToolNameScheme {
    V1,
    V2,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ToolMapFailure {
    PinInvalid,
    DuplicatePinKey,
    DescriptorInvalid,
    ToolNameCollision,
}

#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct ToolNameMap {
    pub descriptors: Vec<ToolDescriptor>,
    pub by_provider: BTreeMap<String, usize>,
    pub by_key: BTreeMap<String, usize>,
}

impl ToolNameMap {
    pub fn empty() -> Self {
        Self::default()
    }

    pub fn key_for_provider(&self, provider_name: &str) -> Option<&str> {
        let index = self.by_provider.get(provider_name)?;
        self.descriptors
            .get(*index)
            .map(|descriptor| descriptor.key.as_str())
    }

    pub fn provider_for_key(&self, key: &str) -> Option<&str> {
        let index = self.by_key.get(key)?;
        self.descriptors
            .get(*index)
            .map(|descriptor| descriptor.provider_name.as_str())
    }

    pub fn is_empty(&self) -> bool {
        self.descriptors.is_empty()
    }
}

fn member(value: &PythonValue, key: &str) -> Option<PythonValue> {
    let child = value.view().member(key)?;
    value.subtree(child)
}

fn sha256_prefix8(text: &str) -> String {
    let digest = Sha256::digest(text.as_bytes());
    digest[..4]
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

fn sanitize(key: &str) -> String {
    key.chars()
        .map(|ch| {
            if ch.is_ascii_alphanumeric() || ch == '_' || ch == '-' {
                ch
            } else {
                '_'
            }
        })
        .collect()
}

fn take_chars(text: &str, count: usize) -> String {
    text.chars().take(count).collect()
}

pub fn safe_name(key: &str) -> Option<String> {
    if key.is_empty() {
        return None;
    }
    let sanitized = sanitize(key);
    let stripped = sanitized.trim_matches('_');
    let mut base = take_chars(stripped, 80);
    if base.is_empty() {
        base.push_str("tool");
    }
    let mut name = format!("{base}_{}", sha256_prefix8(key));
    if name.chars().count() > 128 {
        name = take_chars(&name, 128);
    }
    Some(name)
}

pub fn provider_name(key: &str, scheme: ToolNameScheme) -> Option<String> {
    if key.is_empty() {
        return None;
    }
    match scheme {
        ToolNameScheme::V1 => safe_name(key),
        ToolNameScheme::V2 => {
            let sanitized = sanitize(key);
            if sanitized.trim_matches('_') == key && key.chars().count() <= 80 {
                Some(key.to_owned())
            } else {
                safe_name(key)
            }
        }
    }
}

fn numeric_equals_one(value: &PythonValue) -> bool {
    if value.boolean() == Some(true) {
        return true;
    }
    match (value.category(), value.number()) {
        ("int", Some(number)) => number == "1",
        ("float", Some(number)) => number.parse::<f64>().is_ok_and(|number| number == 1.0),
        _ => false,
    }
}

fn is_exact_int_two(value: &PythonValue) -> bool {
    value.category() == "int" && value.number() == Some("2")
}

fn string_equals(value: &PythonValue, expected: &str) -> bool {
    value.view().codepoints().is_some_and(|actual| {
        actual.len() == expected.chars().count()
            && actual.iter().copied().eq(expected.chars().map(u32::from))
    })
}

pub fn build_tool_map(pins: &[PythonValue]) -> Result<ToolNameMap, ToolMapFailure> {
    let mut out = ToolNameMap::empty();
    for pin in pins {
        if pin.category() != "dict" {
            continue;
        }
        if member(pin, "released_at").is_some_and(|released| !released.view().is_null()) {
            continue;
        }
        let key_value = member(pin, "key").ok_or(ToolMapFailure::PinInvalid)?;
        if key_value.category() != "str" {
            return Err(ToolMapFailure::PinInvalid);
        }
        let key = key_value.text().ok_or(ToolMapFailure::PinInvalid)?;
        if key.is_empty() {
            return Err(ToolMapFailure::PinInvalid);
        }
        if out.by_key.contains_key(&key) {
            return Err(ToolMapFailure::DuplicatePinKey);
        }

        let descriptor = member(pin, "descriptor").ok_or(ToolMapFailure::DescriptorInvalid)?;
        if descriptor.category() != "dict" {
            return Err(ToolMapFailure::DescriptorInvalid);
        }
        let tool = member(&descriptor, "tool").ok_or(ToolMapFailure::DescriptorInvalid)?;
        if tool.category() != "dict" {
            return Err(ToolMapFailure::DescriptorInvalid);
        }

        let version = member(&descriptor, "v").unwrap_or_else(PythonValue::null);
        let is_v2 = is_exact_int_two(&version);
        if is_v2 {
            let tool_key = member(&tool, "key").ok_or(ToolMapFailure::DescriptorInvalid)?;
            if tool_key.category() != "str"
                || tool_key.text().as_deref() != Some(key.as_str())
                || key == RESERVED_KEY
            {
                return Err(ToolMapFailure::DescriptorInvalid);
            }
        } else if !numeric_equals_one(&version) {
            return Err(ToolMapFailure::DescriptorInvalid);
        }

        let parameters = member(&tool, "parameters").ok_or(ToolMapFailure::DescriptorInvalid)?;
        if parameters.category() != "dict" {
            return Err(ToolMapFailure::DescriptorInvalid);
        }
        let parameters_type =
            member(&parameters, "type").ok_or(ToolMapFailure::DescriptorInvalid)?;
        if !string_equals(&parameters_type, "object") {
            return Err(ToolMapFailure::DescriptorInvalid);
        }
        let description = match member(&tool, "description") {
            Some(value) => {
                if value.category() != "str" {
                    return Err(ToolMapFailure::DescriptorInvalid);
                }
                value.text().ok_or(ToolMapFailure::DescriptorInvalid)?
            }
            None => String::new(),
        };
        let scheme = if is_v2 {
            ToolNameScheme::V2
        } else {
            ToolNameScheme::V1
        };
        let provider_name = provider_name(&key, scheme).ok_or(ToolMapFailure::PinInvalid)?;
        if out.by_provider.contains_key(&provider_name) {
            return Err(ToolMapFailure::ToolNameCollision);
        }

        let index = out.descriptors.len();
        out.by_provider.insert(provider_name.clone(), index);
        out.by_key.insert(key.clone(), index);
        out.descriptors.push(ToolDescriptor {
            key,
            provider_name,
            description,
            parameters,
        });
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::canonical::PythonPolicy;

    fn parse(text: &str) -> PythonValue {
        PythonValue::parse_utf8(
            text.as_bytes(),
            PythonPolicy::checked(0, None).expect("policy"),
        )
        .expect("test json")
    }

    fn array_values(value: &PythonValue) -> Vec<PythonValue> {
        value
            .view()
            .array_items()
            .expect("array")
            .map(|child| value.subtree(child).expect("child"))
            .collect()
    }

    fn pins(text: &str) -> Vec<PythonValue> {
        array_values(&parse(text))
    }

    fn pin(key: &str, version: &str, tool_key: Option<&str>) -> String {
        let mut tool = serde_json::json!({
            "description": "synthetic",
            "parameters": {"type": "object", "properties": {}}
        });
        if let Some(tool_key) = tool_key {
            tool["key"] = serde_json::Value::String(tool_key.to_owned());
        }
        let version: serde_json::Value = serde_json::from_str(version).expect("version");
        serde_json::json!({
            "key": key,
            "released_at": null,
            "descriptor": {"v": version, "tool": tool}
        })
        .to_string()
    }

    #[test]
    fn frozen_v1_provider_names_match() {
        for (key, expected) in [
            ("read", "read_3316348d"),
            ("a b/雪", "a_b_f429dc14"),
            (
                "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
                "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx_09ecb6eb",
            ),
        ] {
            assert_eq!(safe_name(key).as_deref(), Some(expected));
        }
    }

    #[test]
    fn v2_uses_direct_safe_name_and_v1_fallback_for_unsafe_edges() {
        assert_eq!(
            provider_name("read", ToolNameScheme::V2).as_deref(),
            Some("read")
        );
        assert_eq!(
            provider_name("_read", ToolNameScheme::V2),
            safe_name("_read")
        );
        assert_ne!(
            provider_name("_read", ToolNameScheme::V2).as_deref(),
            Some("_read")
        );
        assert_eq!(provider_name("a b", ToolNameScheme::V2), safe_name("a b"));
    }

    #[test]
    fn non_dict_and_released_pins_are_skipped_like_oracle() {
        let active = pin("read", "1", None);
        let mut released = pin("read", "1", None);
        released = released.replace(
            r#""released_at":null"#,
            r#""released_at":"2026-01-01T00:00:00Z""#,
        );
        let input = format!(r#"["not-a-dict",{released},{active}]"#);
        let map = build_tool_map(&pins(&input)).unwrap();
        assert_eq!(map.descriptors.len(), 1);
        assert_eq!(map.descriptors[0].key, "read");
    }

    #[test]
    fn duplicate_active_key_and_provider_collision_fail_closed() {
        let read = pin("read", "1", None);
        assert_eq!(
            build_tool_map(&pins(&format!("[{read},{read}]"))),
            Err(ToolMapFailure::DuplicatePinKey)
        );

        let v1_a = pin("a", "1", None);
        let v2_collision = pin("a_ca978112", "2", Some("a_ca978112"));
        assert_eq!(
            build_tool_map(&pins(&format!("[{v1_a},{v2_collision}]"))),
            Err(ToolMapFailure::ToolNameCollision)
        );
        assert_eq!(
            build_tool_map(&pins(&format!("[{v2_collision},{v1_a}]"))),
            Err(ToolMapFailure::ToolNameCollision)
        );
    }

    #[test]
    fn v2_key_mismatch_and_reserved_key_are_invalid() {
        let mismatch = pin("read", "2", Some("list"));
        assert_eq!(
            build_tool_map(&pins(&format!("[{mismatch}]"))),
            Err(ToolMapFailure::DescriptorInvalid)
        );
        let reserved = pin(RESERVED_KEY, "2", Some(RESERVED_KEY));
        assert_eq!(
            build_tool_map(&pins(&format!("[{reserved}]"))),
            Err(ToolMapFailure::DescriptorInvalid)
        );
    }

    #[test]
    fn python_numeric_equality_accepts_true_and_float_one_as_v1() {
        for version in ["true", "1.0", "1e0"] {
            let item = pin("read", version, None);
            let map = build_tool_map(&pins(&format!("[{item}]")))
                .unwrap_or_else(|err| panic!("version {version}: {err:?}"));
            assert_eq!(map.descriptors[0].provider_name, "read_3316348d");
        }
        let false_version = pin("read", "false", None);
        assert_eq!(
            build_tool_map(&pins(&format!("[{false_version}]"))),
            Err(ToolMapFailure::DescriptorInvalid)
        );
    }

    #[test]
    fn lookup_maps_preserve_pin_order_and_provider_projection() {
        let read = pin("read", "2", Some("read"));
        let list = pin("list", "1", None);
        let map = build_tool_map(&pins(&format!("[{read},{list}]"))).unwrap();
        assert_eq!(
            map.descriptors
                .iter()
                .map(|descriptor| descriptor.key.as_str())
                .collect::<Vec<_>>(),
            vec!["read", "list"]
        );
        assert_eq!(map.provider_for_key("read"), Some("read"));
        assert_eq!(
            map.provider_for_key("list"),
            Some(safe_name("list").unwrap().as_str())
        );
        assert_eq!(map.key_for_provider("read"), Some("read"));
    }
}
