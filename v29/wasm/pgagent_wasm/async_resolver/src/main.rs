// V29 G9-1 async admission resolver.
//
// Standalone crate: the canonical-JSON and declaration modules are inlined so
// this source tree never references the frozen G5 resolver tree. The surface
// model extends the reviewed v1 model with the component-model async types
// (`future<T>`/`stream<T>`) and keeps the async bit on every function.

mod strict_json {
// Strict UTF-8 JSON parser for the synthetic pgagent:component declaration.
//
// This parser is deliberately narrow:
// - no leading BOM, no leading whitespace, no trailing bytes/whitespace
// - duplicate keys rejected
// - valid UTF-8 required
// - JSON nesting depth is bounded by the caller
// - byte spans are retained for every value so the raw `capabilities` span can
//   be committed without string searching.

use std::collections::HashSet;

#[derive(Debug, Clone)]
pub struct JsonError {
    pub code: &'static str,
    pub detail: String,
}

impl JsonError {
    pub fn new(code: &'static str, detail: impl Into<String>) -> Self {
        Self {
            code,
            detail: detail.into(),
        }
    }
}

#[derive(Debug, Clone)]
pub struct JsonValue {
    pub kind: JsonKind,
    pub span: (usize, usize),
}

#[allow(dead_code)]
#[derive(Debug, Clone)]
pub enum JsonKind {
    Object(Vec<(String, JsonValue)>),
    Array(Vec<JsonValue>),
    String(String),
    Number(String),
    Bool(bool),
    Null,
}

fn is_ws(b: u8) -> bool {
    matches!(b, b' ' | b'\t' | b'\n' | b'\r')
}

fn is_digit(b: u8) -> bool {
    b.is_ascii_digit()
}

pub fn parse_strict(bytes: &[u8], max_depth: usize) -> Result<JsonValue, JsonError> {
    if bytes.starts_with(&[0xEF, 0xBB, 0xBF]) {
        return Err(JsonError::new(
            "bom_not_allowed",
            "declaration starts with a UTF-8 BOM",
        ));
    }
    if bytes.is_empty() {
        return Err(JsonError::new(
            "empty_declaration",
            "declaration is empty",
        ));
    }
    if std::str::from_utf8(bytes).is_err() {
        return Err(JsonError::new(
            "invalid_utf8",
            "declaration is not valid UTF-8",
        ));
    }
    if is_ws(bytes[0]) {
        return Err(JsonError::new(
            "leading_whitespace",
            "declaration starts with whitespace",
        ));
    }
    let mut parser = StrictParser {
        bytes,
        pos: 0,
        max_depth,
    };
    let value = parser.parse_value(0)?;
    if parser.pos != bytes.len() {
        return Err(JsonError::new(
            "trailing_data",
            format!("{} trailing byte(s) after JSON value", bytes.len() - parser.pos),
        ));
    }
    Ok(value)
}

struct StrictParser<'a> {
    bytes: &'a [u8],
    pos: usize,
    max_depth: usize,
}

impl<'a> StrictParser<'a> {
    fn peek(&self) -> Result<u8, JsonError> {
        self.bytes
            .get(self.pos)
            .copied()
            .ok_or_else(|| JsonError::new("unexpected_end", "unexpected end of JSON"))
    }

    fn skip_ws(&mut self) {
        while self.pos < self.bytes.len() && is_ws(self.bytes[self.pos]) {
            self.pos += 1;
        }
    }

    fn parse_value(&mut self, depth: usize) -> Result<JsonValue, JsonError> {
        let start = self.pos;
        let b = self.peek()?;
        let kind = match b {
            b'{' => self.parse_object(depth)?,
            b'[' => self.parse_array(depth)?,
            b'"' => JsonKind::String(self.parse_string()?),
            b'-' | b'0'..=b'9' => JsonKind::Number(self.parse_number()?),
            b't' => {
                self.expect_literal(b"true")?;
                JsonKind::Bool(true)
            }
            b'f' => {
                self.expect_literal(b"false")?;
                JsonKind::Bool(false)
            }
            b'n' => {
                self.expect_literal(b"null")?;
                JsonKind::Null
            }
            other => {
                return Err(JsonError::new(
                    "unexpected_token",
                    format!("unexpected byte 0x{other:02x} at offset {}", self.pos),
                ))
            }
        };
        Ok(JsonValue {
            kind,
            span: (start, self.pos),
        })
    }

    fn parse_object(&mut self, depth: usize) -> Result<JsonKind, JsonError> {
        if depth + 1 > self.max_depth {
            return Err(JsonError::new(
                "json_depth_limit",
                format!("JSON nesting depth exceeds {}", self.max_depth),
            ));
        }
        if self.peek()? != b'{' {
            return Err(JsonError::new("expected_object", "expected '{'"));
        }
        self.pos += 1;
        self.skip_ws();
        let mut pairs: Vec<(String, JsonValue)> = Vec::new();
        let mut seen: HashSet<String> = HashSet::new();
        if self.peek()? == b'}' {
            self.pos += 1;
            return Ok(JsonKind::Object(pairs));
        }
        loop {
            self.skip_ws();
            if self.peek()? != b'"' {
                return Err(JsonError::new(
                    "expected_key",
                    "expected a string object key",
                ));
            }
            let key = self.parse_string()?;
            if !seen.insert(key.clone()) {
                return Err(JsonError::new(
                    "duplicate_key",
                    format!("duplicate object key '{key}'"),
                ));
            }
            self.skip_ws();
            if self.peek()? != b':' {
                return Err(JsonError::new("expected_colon", "expected ':' after key"));
            }
            self.pos += 1;
            self.skip_ws();
            let value = self.parse_value(depth + 1)?;
            pairs.push((key, value));
            self.skip_ws();
            match self.peek()? {
                b',' => {
                    self.pos += 1;
                }
                b'}' => {
                    self.pos += 1;
                    break;
                }
                other => {
                    return Err(JsonError::new(
                        "expected_comma_or_end",
                        format!("unexpected byte 0x{other:02x} in object"),
                    ))
                }
            }
        }
        Ok(JsonKind::Object(pairs))
    }

    fn parse_array(&mut self, depth: usize) -> Result<JsonKind, JsonError> {
        if depth + 1 > self.max_depth {
            return Err(JsonError::new(
                "json_depth_limit",
                format!("JSON nesting depth exceeds {}", self.max_depth),
            ));
        }
        if self.peek()? != b'[' {
            return Err(JsonError::new("expected_array", "expected '['"));
        }
        self.pos += 1;
        self.skip_ws();
        let mut values: Vec<JsonValue> = Vec::new();
        if self.peek()? == b']' {
            self.pos += 1;
            return Ok(JsonKind::Array(values));
        }
        loop {
            self.skip_ws();
            let value = self.parse_value(depth + 1)?;
            values.push(value);
            self.skip_ws();
            match self.peek()? {
                b',' => {
                    self.pos += 1;
                }
                b']' => {
                    self.pos += 1;
                    break;
                }
                other => {
                    return Err(JsonError::new(
                        "expected_comma_or_end",
                        format!("unexpected byte 0x{other:02x} in array"),
                    ))
                }
            }
        }
        Ok(JsonKind::Array(values))
    }

    fn parse_string(&mut self) -> Result<String, JsonError> {
        if self.peek()? != b'"' {
            return Err(JsonError::new("expected_string", "expected string"));
        }
        self.pos += 1;
        let mut out = String::new();
        let mut chunk_start = self.pos;
        loop {
            if self.pos >= self.bytes.len() {
                return Err(JsonError::new(
                    "unterminated_string",
                    "unterminated JSON string",
                ));
            }
            let b = self.bytes[self.pos];
            if b == b'"' {
                let chunk = std::str::from_utf8(&self.bytes[chunk_start..self.pos])
                    .map_err(|_| JsonError::new("invalid_utf8", "invalid UTF-8 in string"))?;
                out.push_str(chunk);
                self.pos += 1;
                return Ok(out);
            } else if b == b'\\' {
                let chunk = std::str::from_utf8(&self.bytes[chunk_start..self.pos])
                    .map_err(|_| JsonError::new("invalid_utf8", "invalid UTF-8 in string"))?;
                out.push_str(chunk);
                self.pos += 1;
                if self.pos >= self.bytes.len() {
                    return Err(JsonError::new(
                        "unterminated_escape",
                        "unterminated JSON escape",
                    ));
                }
                let esc = self.bytes[self.pos];
                self.pos += 1;
                match esc {
                    b'"' => out.push('"'),
                    b'\\' => out.push('\\'),
                    b'/' => out.push('/'),
                    b'b' => out.push('\u{0008}'),
                    b'f' => out.push('\u{000C}'),
                    b'n' => out.push('\n'),
                    b'r' => out.push('\r'),
                    b't' => out.push('\t'),
                    b'u' => {
                        let cp = self.parse_hex4()?;
                        if (0xD800..=0xDBFF).contains(&cp) {
                            if self.pos + 2 > self.bytes.len()
                                || self.bytes[self.pos] != b'\\'
                                || self.bytes[self.pos + 1] != b'u'
                            {
                                return Err(JsonError::new(
                                    "invalid_surrogate",
                                    "high surrogate without a following low surrogate",
                                ));
                            }
                            self.pos += 2;
                            let low = self.parse_hex4()?;
                            if !(0xDC00..=0xDFFF).contains(&low) {
                                return Err(JsonError::new(
                                    "invalid_surrogate",
                                    "invalid low surrogate",
                                ));
                            }
                            let code =
                                0x10000 + (((cp as u32) - 0xD800) << 10 | ((low as u32) - 0xDC00));
                            let ch = char::from_u32(code).ok_or_else(|| {
                                JsonError::new("invalid_unicode", "invalid Unicode scalar")
                            })?;
                            out.push(ch);
                        } else if (0xDC00..=0xDFFF).contains(&cp) {
                            return Err(JsonError::new(
                                "invalid_surrogate",
                                "unexpected low surrogate",
                            ));
                        } else {
                            let ch = char::from_u32(cp as u32).ok_or_else(|| {
                                JsonError::new("invalid_unicode", "invalid Unicode scalar")
                            })?;
                            out.push(ch);
                        }
                    }
                    other => {
                        return Err(JsonError::new(
                            "invalid_escape",
                            format!("invalid escape byte 0x{other:02x}"),
                        ))
                    }
                }
                chunk_start = self.pos;
            } else if b < 0x20 {
                return Err(JsonError::new(
                    "invalid_string_control",
                    format!("unescaped control byte 0x{b:02x} in string"),
                ));
            } else {
                self.pos += 1;
            }
        }
    }

    fn parse_hex4(&mut self) -> Result<u16, JsonError> {
        if self.pos + 4 > self.bytes.len() {
            return Err(JsonError::new(
                "invalid_unicode_escape",
                "truncated \\u escape",
            ));
        }
        let s = std::str::from_utf8(&self.bytes[self.pos..self.pos + 4])
            .map_err(|_| JsonError::new("invalid_unicode_escape", "non-UTF-8 \\u escape"))?;
        let value = u16::from_str_radix(s, 16)
            .map_err(|_| JsonError::new("invalid_unicode_escape", "non-hex \\u escape"))?;
        self.pos += 4;
        Ok(value)
    }

    fn parse_number(&mut self) -> Result<String, JsonError> {
        let start = self.pos;
        if self.peek()? == b'-' {
            self.pos += 1;
        }
        if self.pos >= self.bytes.len() {
            return Err(JsonError::new("invalid_number", "truncated number"));
        }
        match self.bytes[self.pos] {
            b'0' => {
                self.pos += 1;
                if self.pos < self.bytes.len() && is_digit(self.bytes[self.pos]) {
                    return Err(JsonError::new(
                        "invalid_number",
                        "leading zero in number",
                    ));
                }
            }
            b'1'..=b'9' => {
                self.pos += 1;
                while self.pos < self.bytes.len() && is_digit(self.bytes[self.pos]) {
                    self.pos += 1;
                }
            }
            _ => return Err(JsonError::new("invalid_number", "invalid number")),
        }
        if self.pos < self.bytes.len() && self.bytes[self.pos] == b'.' {
            self.pos += 1;
            if self.pos >= self.bytes.len() || !is_digit(self.bytes[self.pos]) {
                return Err(JsonError::new(
                    "invalid_number",
                    "fraction without digits",
                ));
            }
            while self.pos < self.bytes.len() && is_digit(self.bytes[self.pos]) {
                self.pos += 1;
            }
        }
        if self.pos < self.bytes.len() && matches!(self.bytes[self.pos], b'e' | b'E') {
            self.pos += 1;
            if self.pos < self.bytes.len() && matches!(self.bytes[self.pos], b'+' | b'-') {
                self.pos += 1;
            }
            if self.pos >= self.bytes.len() || !is_digit(self.bytes[self.pos]) {
                return Err(JsonError::new("invalid_number", "exponent without digits"));
            }
            while self.pos < self.bytes.len() && is_digit(self.bytes[self.pos]) {
                self.pos += 1;
            }
        }
        Ok(std::str::from_utf8(&self.bytes[start..self.pos])
            .expect("number bytes are ASCII")
            .to_string())
    }

    fn expect_literal(&mut self, literal: &[u8]) -> Result<(), JsonError> {
        if self.bytes.get(self.pos..self.pos + literal.len()) == Some(literal) {
            self.pos += literal.len();
            Ok(())
        } else {
            Err(JsonError::new(
                "unexpected_token",
                format!("expected literal at offset {}", self.pos),
            ))
        }
    }
}
}

mod pgagent_component {
// Versioned pgagent:component declaration candidate v1.
//
// Keep this file byte-identical in DIG-SECTION and DIG-SURFACE.  The carrier
// admits canonical JSON only; digest code elsewhere always commits raw bytes.

use std::collections::HashSet;

use crate::strict_json::{parse_strict, JsonError, JsonKind, JsonValue};

pub const DECLARATION_SECTION_NAME: &str = "pgagent:component";
pub const DECLARATION_SCHEMA: &str = "v29-wasm-admission-declaration-v1";
pub const DECLARATION_SCHEMA_VERSION: i64 = 1;
#[allow(dead_code)]
pub const PARSER_COORDINATE: &str =
    "wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0";
pub const MAX_COMPONENT_BYTES: usize = 65536;
pub const MAX_JSON_BYTES: usize = 4096;
pub const MAX_JSON_DEPTH: usize = 8;
pub const MAX_IMPORTS: usize = 64;
pub const MAX_EXPORTS: usize = 64;
pub const MAX_CAPABILITIES: usize = 64;
pub const MAX_STRING_BYTES: usize = 256;

const ROOT_FIELDS: [&str; 7] = [
    "schema",
    "schema_version",
    "profile",
    "component",
    "imports",
    "exports",
    "capabilities",
];
const COMPONENT_FIELDS: [&str; 3] = ["package", "version", "world"];

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ComponentIdentity {
    pub package: String,
    pub version: String,
    pub world: String,
}

impl ComponentIdentity {
    pub fn abi_coordinate(&self) -> String {
        format!("{}@{}#{}", self.package, self.version, self.world)
    }
}

#[derive(Debug, Clone)]
pub struct Declaration {
    pub schema: String,
    pub schema_version: i64,
    pub profile: String,
    pub component: ComponentIdentity,
    pub imports: Vec<String>,
    pub exports: Vec<String>,
    pub capabilities: Vec<String>,
    #[allow(dead_code)]
    pub capabilities_span: (usize, usize),
}

fn as_string<'a>(value: &'a JsonValue, field: &str) -> Result<&'a str, JsonError> {
    match &value.kind {
        JsonKind::String(s) => Ok(s),
        _ => Err(JsonError::new(
            "invalid_type",
            format!("field '{field}' must be a string"),
        )),
    }
}

fn as_integer(value: &JsonValue, field: &str) -> Result<i64, JsonError> {
    let JsonKind::Number(raw) = &value.kind else {
        return Err(JsonError::new(
            "invalid_type",
            format!("field '{field}' must be an integer"),
        ));
    };
    if raw.contains('.') || raw.contains('e') || raw.contains('E') {
        return Err(JsonError::new(
            "invalid_type",
            format!("field '{field}' must be an integer"),
        ));
    }
    raw.parse::<i64>().map_err(|_| {
        JsonError::new(
            "invalid_number",
            format!("field '{field}' is not a representable integer"),
        )
    })
}

fn as_object<'a>(
    value: &'a JsonValue,
    field: &str,
) -> Result<&'a Vec<(String, JsonValue)>, JsonError> {
    match &value.kind {
        JsonKind::Object(pairs) => Ok(pairs),
        _ => Err(JsonError::new(
            "invalid_type",
            format!("field '{field}' must be an object"),
        )),
    }
}

fn check_fields(
    pairs: &[(String, JsonValue)],
    allowed: &[&str],
    context: &str,
) -> Result<(), JsonError> {
    let keys: HashSet<&str> = pairs.iter().map(|(key, _)| key.as_str()).collect();
    for (key, _) in pairs {
        if !allowed.contains(&key.as_str()) {
            return Err(JsonError::new(
                "unknown_field",
                format!("unknown {context} field '{key}'"),
            ));
        }
    }
    for field in allowed {
        if !keys.contains(field) {
            return Err(JsonError::new(
                "missing_field",
                format!("missing {context} field '{field}'"),
            ));
        }
    }
    Ok(())
}

fn get<'a>(pairs: &'a [(String, JsonValue)], key: &str) -> &'a JsonValue {
    pairs
        .iter()
        .find(|(candidate, _)| candidate == key)
        .map(|(_, value)| value)
        .expect("presence checked above")
}

fn validate_string(value: &str, field: &str) -> Result<(), JsonError> {
    if value.is_empty() {
        return Err(JsonError::new(
            "invalid_string",
            format!("field '{field}' must not be empty"),
        ));
    }
    if value.len() > MAX_STRING_BYTES {
        return Err(JsonError::new(
            "string_size_limit",
            format!("field '{field}' exceeds {MAX_STRING_BYTES} UTF-8 bytes"),
        ));
    }
    if value.chars().any(char::is_control) {
        return Err(JsonError::new(
            "invalid_string",
            format!("field '{field}' contains a control character"),
        ));
    }
    Ok(())
}

fn as_string_array(value: &JsonValue, field: &str, limit: usize) -> Result<Vec<String>, JsonError> {
    let JsonKind::Array(items) = &value.kind else {
        return Err(JsonError::new(
            "invalid_type",
            format!("field '{field}' must be an array of strings"),
        ));
    };
    if items.len() > limit {
        return Err(JsonError::new(
            match field {
                "imports" => "import_count_limit",
                "exports" => "export_count_limit",
                "capabilities" => "capability_count_limit",
                _ => "array_count_limit",
            },
            format!("field '{field}' exceeds {limit} entries"),
        ));
    }
    let mut out = Vec::new();
    let mut seen = HashSet::new();
    for item in items {
        let s = as_string(item, field)?;
        validate_string(s, field)?;
        if !seen.insert(s.to_string()) {
            return Err(JsonError::new(
                "duplicate_entry",
                format!("field '{field}' contains duplicate entry '{s}'"),
            ));
        }
        out.push(s.to_string());
    }
    if out.windows(2).any(|pair| pair[0].as_bytes() >= pair[1].as_bytes()) {
        return Err(JsonError::new(
            "noncanonical_array_order",
            format!("field '{field}' must be sorted by raw UTF-8 bytes"),
        ));
    }
    Ok(out)
}

fn valid_wit_identifier(value: &str) -> bool {
    let mut parts = value.split('-');
    let Some(first) = parts.next() else { return false };
    if first.is_empty() || !first.as_bytes()[0].is_ascii_lowercase() {
        return false;
    }
    std::iter::once(first)
        .chain(parts)
        .all(|part| !part.is_empty() && part.bytes().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit()))
}

fn valid_version(value: &str) -> bool {
    let parts: Vec<&str> = value.split('.').collect();
    parts.len() == 3
        && parts.iter().all(|part| {
            !part.is_empty()
                && part.bytes().all(|b| b.is_ascii_digit())
                && (part.len() == 1 || !part.starts_with('0'))
                && part.parse::<u32>().is_ok()
        })
}

fn parse_identity(value: &JsonValue) -> Result<ComponentIdentity, JsonError> {
    let pairs = as_object(value, "component")?;
    check_fields(pairs, &COMPONENT_FIELDS, "component")?;
    let package = as_string(get(pairs, "package"), "component.package")?;
    let version = as_string(get(pairs, "version"), "component.version")?;
    let world = as_string(get(pairs, "world"), "component.world")?;
    for (field, value) in [("package", package), ("version", version), ("world", world)] {
        validate_string(value, field)?;
    }
    let mut package_parts = package.split(':');
    let valid_package = match (package_parts.next(), package_parts.next(), package_parts.next()) {
        (Some(namespace), Some(name), None) => {
            valid_wit_identifier(namespace) && valid_wit_identifier(name)
        }
        _ => false,
    };
    if !valid_package || !valid_version(version) || !valid_wit_identifier(world) {
        return Err(JsonError::new(
            "invalid_component_identity",
            "component requires WIT package 'namespace:name', strict x.y.z version, and WIT world identifier",
        ));
    }
    Ok(ComponentIdentity {
        package: package.to_string(),
        version: version.to_string(),
        world: world.to_string(),
    })
}

fn push_json_string(out: &mut Vec<u8>, value: &str) {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    out.push(b'"');
    for ch in value.chars() {
        match ch {
            '"' => out.extend_from_slice(b"\\\""),
            '\\' => out.extend_from_slice(b"\\\\"),
            '\u{0008}' => out.extend_from_slice(b"\\b"),
            '\u{0009}' => out.extend_from_slice(b"\\t"),
            '\u{000a}' => out.extend_from_slice(b"\\n"),
            '\u{000c}' => out.extend_from_slice(b"\\f"),
            '\u{000d}' => out.extend_from_slice(b"\\r"),
            c if c <= '\u{001f}' => {
                let n = c as u8;
                out.extend_from_slice(b"\\u00");
                out.push(HEX[(n >> 4) as usize]);
                out.push(HEX[(n & 0x0f) as usize]);
            }
            c => {
                let mut buf = [0u8; 4];
                out.extend_from_slice(c.encode_utf8(&mut buf).as_bytes());
            }
        }
    }
    out.push(b'"');
}

fn push_field_name(out: &mut Vec<u8>, name: &str, first: &mut bool) {
    if !*first {
        out.push(b',');
    }
    *first = false;
    push_json_string(out, name);
    out.push(b':');
}

fn push_array(out: &mut Vec<u8>, values: &[String]) {
    out.push(b'[');
    for (index, value) in values.iter().enumerate() {
        if index != 0 {
            out.push(b',');
        }
        push_json_string(out, value);
    }
    out.push(b']');
}

pub fn canonical_declaration_bytes(declaration: &Declaration) -> Vec<u8> {
    // Root and component keys are in raw UTF-8 lexicographic order.  Arrays
    // were already required to be sorted; this function never normalizes an
    // invalid input into an admissible one.
    let mut out = Vec::new();
    out.push(b'{');
    let mut first = true;
    push_field_name(&mut out, "capabilities", &mut first);
    push_array(&mut out, &declaration.capabilities);
    push_field_name(&mut out, "component", &mut first);
    out.push(b'{');
    let mut component_first = true;
    push_field_name(&mut out, "package", &mut component_first);
    push_json_string(&mut out, &declaration.component.package);
    push_field_name(&mut out, "version", &mut component_first);
    push_json_string(&mut out, &declaration.component.version);
    push_field_name(&mut out, "world", &mut component_first);
    push_json_string(&mut out, &declaration.component.world);
    out.push(b'}');
    push_field_name(&mut out, "exports", &mut first);
    push_array(&mut out, &declaration.exports);
    push_field_name(&mut out, "imports", &mut first);
    push_array(&mut out, &declaration.imports);
    push_field_name(&mut out, "profile", &mut first);
    push_json_string(&mut out, &declaration.profile);
    push_field_name(&mut out, "schema", &mut first);
    push_json_string(&mut out, &declaration.schema);
    push_field_name(&mut out, "schema_version", &mut first);
    out.extend_from_slice(declaration.schema_version.to_string().as_bytes());
    out.push(b'}');
    out
}

pub fn parse_declaration(
    decl_bytes: &[u8],
    supported_profile: &str,
) -> Result<Declaration, JsonError> {
    if decl_bytes.len() > MAX_JSON_BYTES {
        return Err(JsonError::new(
            "declaration_size_limit",
            format!("declaration exceeds {MAX_JSON_BYTES} bytes"),
        ));
    }
    let root = parse_strict(decl_bytes, MAX_JSON_DEPTH)?;
    let pairs = as_object(&root, "declaration")?;
    check_fields(pairs, &ROOT_FIELDS, "declaration")?;
    let schema = as_string(get(pairs, "schema"), "schema")?;
    validate_string(schema, "schema")?;
    if schema != DECLARATION_SCHEMA {
        return Err(JsonError::new("schema_mismatch", "unsupported declaration schema"));
    }
    let schema_version = as_integer(get(pairs, "schema_version"), "schema_version")?;
    if schema_version != DECLARATION_SCHEMA_VERSION {
        return Err(JsonError::new(
            "schema_version_unsupported",
            format!("declaration schema_version {schema_version} is not 1"),
        ));
    }
    let profile = as_string(get(pairs, "profile"), "profile")?;
    validate_string(profile, "profile")?;
    if profile != supported_profile {
        return Err(JsonError::new(
            "unsupported_profile",
            format!("declaration profile '{profile}' is not '{supported_profile}'"),
        ));
    }
    let component = parse_identity(get(pairs, "component"))?;
    let imports = as_string_array(get(pairs, "imports"), "imports", MAX_IMPORTS)?;
    let exports = as_string_array(get(pairs, "exports"), "exports", MAX_EXPORTS)?;
    let capabilities_value = get(pairs, "capabilities");
    let capabilities = as_string_array(capabilities_value, "capabilities", MAX_CAPABILITIES)?;
    let declaration = Declaration {
        schema: schema.to_string(),
        schema_version,
        profile: profile.to_string(),
        component,
        imports,
        exports,
        capabilities,
        capabilities_span: capabilities_value.span,
    };
    if canonical_declaration_bytes(&declaration) != decl_bytes {
        return Err(JsonError::new(
            "noncanonical_encoding",
            "declaration bytes differ from canonical declaration encoding",
        ));
    }
    Ok(declaration)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn base() -> Declaration {
        Declaration {
            schema: DECLARATION_SCHEMA.to_string(),
            schema_version: 1,
            profile: "v29-wasm-admission-profile-v1".to_string(),
            component: ComponentIdentity {
                package: "pgagent:fiber-core".to_string(),
                version: "1.0.0".to_string(),
                world: "fiber".to_string(),
            },
            imports: vec![],
            exports: vec!["step".to_string()],
            capabilities: vec![],
            capabilities_span: (0, 0),
        }
    }

    #[test]
    fn canonical_roundtrip_and_whitespace_rejection() {
        let declaration = base();
        let bytes = canonical_declaration_bytes(&declaration);
        assert_eq!(parse_declaration(&bytes, &declaration.profile).unwrap().component, declaration.component);
        let spaced = String::from_utf8(bytes).unwrap().replace("\"capabilities\":[]", "\"capabilities\":[ ]");
        assert_eq!(parse_declaration(spaced.as_bytes(), &declaration.profile).unwrap_err().code, "noncanonical_encoding");
    }
}
}


use std::collections::{BTreeMap, HashMap, HashSet};
use std::fs;
use std::io::Read;
use std::path::{Path, PathBuf};

use pgagent_component::{
    parse_declaration, Declaration, DECLARATION_SECTION_NAME, MAX_COMPONENT_BYTES,
};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use wasmparser::{
    ComponentExternalKind, ComponentTypeRef, Encoding, Parser, Payload, Validator, WasmFeatures,
};
use wit_parser::decoding::{decode, DecodedWasm};
use wit_parser::{
    Function, FunctionKind, Handle, InterfaceId, PackageId, PackageName, Resolve, Type, TypeDefKind,
    TypeId, TypeOwner, WorldId, WorldItem, WorldKey,
};

const PROFILE_VERSION: &str = "v29-wasm-async-admission-profile-v1";
const MODEL_VERSION: u16 = 1;
const DIGEST_DOMAIN: &[u8] = b"v29-wasm-async-admission-profile-v1/surface";
const EXPECTED_WIT_DOMAIN: &[u8] = b"v29-wasm-async-admission-profile-v1/expected-wit";
const MODEL_MAGIC: &[u8] = b"V29ASYN";
const ASYNC_PACKAGE: &str = "pgagent:fiber-async";
const ASYNC_VERSION: &str = "1.0.0";
const ASYNC_WORLD: &str = "fiber";
const ASYNC_CONTRACT_ID: &str = "pgagent:fiber-async@1.0.0#fiber";
const ASYNC_IMPORTS: [&str; 2] = ["invoke", "query"];
const ASYNC_EXPORTS: [&str; 5] = [
    "bounce",
    "consume-future",
    "consume-stream",
    "relay",
    "step",
];
const ASYNC_CAPABILITIES: [&str; 2] = ["invoke", "query"];
const RESOLVER_NAME: &str = "v29-async-dig-surface-resolver";
// Without build.rs these coordinates are constants of this crate. build.py
// records the same values and fails closed when the lock or vendor drifts.
const PARSER_COORDINATE: &str =
    "wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0";
const WASMPARSER_VERSION: &str = "0.264.0";
const WIT_PARSER_VERSION: &str = "0.264.0";
const CARGO_LOCK_SHA256: &str = "658500fc8ddabbb649086452d165ec706f7c367bdc774313d7fbefd0af2db4f3";

fn supported_parser_coordinate() -> &'static str {
    PARSER_COORDINATE
}

// ---------------------------------------------------------------------------
// CLI and caps
// ---------------------------------------------------------------------------

#[derive(Clone, Debug)]
struct Caps {
    max_input_bytes: usize,
    max_nodes: usize,
    max_types: usize,
    max_depth: usize,
    max_fields: usize,
    max_params: usize,
    max_interfaces: usize,
    max_imports: usize,
    max_exports: usize,
    #[allow(dead_code)]
    max_string_bytes: usize,
    max_output_bytes: usize,
}

impl Default for Caps {
    fn default() -> Self {
        Caps {
            max_input_bytes: MAX_COMPONENT_BYTES,
            max_nodes: 20_000,
            max_types: 4_096,
            max_depth: 128,
            max_fields: 4_096,
            max_params: 1_024,
            max_interfaces: 1_024,
            max_imports: 1_024,
            max_exports: 1_024,
            max_string_bytes: 65_536,
            max_output_bytes: 16 * 1024 * 1024,
        }
    }
}

#[derive(Debug)]
struct Cli {
    command: String,
    input: Option<PathBuf>,
    expected_wit: Option<PathBuf>,
    world: Option<String>,
    mode: String,
    profile: String,
    model_version: u16,
    embedded: String,
    require_abi: Option<String>,
    require_world: Option<String>,
    parser_coordinate_id: Option<String>,
    parser_coordinate: String,
    out_json: Option<PathBuf>,
    out_canonical: Option<PathBuf>,
    caps: Caps,
}

impl Cli {
    fn parse() -> Result<Cli, Reject> {
        let mut args: Vec<String> = std::env::args().skip(1).collect();
        if args.is_empty() {
            return Err(Reject::new("usage", "expected subcommand: resolve | version"));
        }
        let command = args.remove(0);
        let mut cli = Cli {
            command: command.clone(),
            input: None,
            expected_wit: None,
            world: None,
            mode: "surface".to_string(),
            profile: PROFILE_VERSION.to_string(),
            model_version: MODEL_VERSION,
            embedded: "auto".to_string(),
            require_abi: None,
            require_world: None,
            parser_coordinate_id: None,
            parser_coordinate: supported_parser_coordinate().to_string(),
            out_json: None,
            out_canonical: None,
            caps: Caps::default(),
        };
        if command == "version" {
            return Ok(cli);
        }
        if command != "resolve" {
            return Err(Reject::new("usage", format!("unknown subcommand: {command}")));
        }
        let mut i = 0;
        while i < args.len() {
            let a = &args[i];
            let mut take = |name: &str| -> Result<String, Reject> {
                i += 1;
                args.get(i)
                    .cloned()
                    .ok_or_else(|| Reject::new("usage", format!("missing value for {name}")))
            };
            match a.as_str() {
                "--input" => cli.input = Some(PathBuf::from(take("--input")?)),
                "--expected-wit" => cli.expected_wit = Some(PathBuf::from(take("--expected-wit")?)),
                "--world" => cli.world = Some(take("--world")?),
                "--mode" => cli.mode = take("--mode")?,
                "--profile" => cli.profile = take("--profile")?,
                "--model-version" => {
                    cli.model_version = take("--model-version")?
                        .parse::<u16>()
                        .map_err(|_| Reject::new("usage", "invalid --model-version"))?;
                }
                "--embedded" => cli.embedded = take("--embedded")?,
                "--require-abi" => cli.require_abi = Some(take("--require-abi")?),
                "--require-world" => cli.require_world = Some(take("--require-world")?),
                "--parser-coordinate" => {
                    cli.parser_coordinate = take("--parser-coordinate")?
                }
                "--parser-coordinate-id" => {
                    cli.parser_coordinate_id = Some(take("--parser-coordinate-id")?)
                }
                "--out-json" => cli.out_json = Some(PathBuf::from(take("--out-json")?)),
                "--out-canonical" => {
                    cli.out_canonical = Some(PathBuf::from(take("--out-canonical")?))
                }
                "--max-input-bytes" => {
                    cli.caps.max_input_bytes = take("--max-input-bytes")?
                        .parse()
                        .map_err(|_| Reject::new("usage", "invalid --max-input-bytes"))?
                }
                "--max-nodes" => {
                    cli.caps.max_nodes = take("--max-nodes")?
                        .parse()
                        .map_err(|_| Reject::new("usage", "invalid --max-nodes"))?
                }
                "--max-types" => {
                    cli.caps.max_types = take("--max-types")?
                        .parse()
                        .map_err(|_| Reject::new("usage", "invalid --max-types"))?
                }
                "--max-depth" => {
                    cli.caps.max_depth = take("--max-depth")?
                        .parse()
                        .map_err(|_| Reject::new("usage", "invalid --max-depth"))?
                }
                "--max-fields" => {
                    cli.caps.max_fields = take("--max-fields")?
                        .parse()
                        .map_err(|_| Reject::new("usage", "invalid --max-fields"))?
                }
                "--max-params" => {
                    cli.caps.max_params = take("--max-params")?
                        .parse()
                        .map_err(|_| Reject::new("usage", "invalid --max-params"))?
                }
                "--max-interfaces" => {
                    cli.caps.max_interfaces = take("--max-interfaces")?
                        .parse()
                        .map_err(|_| Reject::new("usage", "invalid --max-interfaces"))?
                }
                "--max-imports" => {
                    cli.caps.max_imports = take("--max-imports")?
                        .parse()
                        .map_err(|_| Reject::new("usage", "invalid --max-imports"))?
                }
                "--max-exports" => {
                    cli.caps.max_exports = take("--max-exports")?
                        .parse()
                        .map_err(|_| Reject::new("usage", "invalid --max-exports"))?
                }
                "--max-string-bytes" => {
                    cli.caps.max_string_bytes = take("--max-string-bytes")?
                        .parse()
                        .map_err(|_| Reject::new("usage", "invalid --max-string-bytes"))?
                }
                "--max-output-bytes" => {
                    cli.caps.max_output_bytes = take("--max-output-bytes")?
                        .parse()
                        .map_err(|_| Reject::new("usage", "invalid --max-output-bytes"))?
                }
                "-h" | "--help" => {
                    return Err(Reject::new(
                        "help",
                        "usage: v29-async-dig-surface-resolver resolve --mode surface|expected|admit-async [--input <component.wasm>] [--expected-wit <path>] [--world <name>] [--out-json <path>] [--out-canonical <path>]",
                    ))
                }
                other => {
                    return Err(Reject::new("usage", format!("unknown argument: {other}")));
                }
            }
            i += 1;
        }
        Ok(cli)
    }
}

// ---------------------------------------------------------------------------
// Errors
// ---------------------------------------------------------------------------

#[derive(Clone, Debug)]
struct Reject {
    code: String,
    detail: String,
}

impl Reject {
    fn new(code: &str, detail: impl Into<String>) -> Self {
        Reject {
            code: code.to_string(),
            detail: detail.into(),
        }
    }
}

type R<T> = Result<T, Reject>;

// ---------------------------------------------------------------------------
// Raw component scan
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum RawKind {
    Func,
    Instance,
    Type,
    Module,
    Component,
    Value,
}

impl RawKind {
    fn as_str(self) -> &'static str {
        match self {
            RawKind::Func => "func",
            RawKind::Instance => "instance",
            RawKind::Type => "type",
            RawKind::Module => "module",
            RawKind::Component => "component",
            RawKind::Value => "value",
        }
    }
}

#[derive(Clone, Debug)]
struct RawExtern {
    name: String,
    kind: RawKind,
    implements: Option<String>,
    version_suffix: Option<String>,
    external_id: Option<String>,
}

#[derive(Clone, Debug, Default)]
struct RawSurface {
    imports: Vec<RawExtern>,
    exports: Vec<RawExtern>,
    embedded_sections: Vec<Vec<u8>>,
}

fn raw_kind_from_type_ref(ty: &ComponentTypeRef) -> RawKind {
    match ty {
        ComponentTypeRef::Func(_) => RawKind::Func,
        ComponentTypeRef::Instance(_) => RawKind::Instance,
        ComponentTypeRef::Type(_) => RawKind::Type,
        ComponentTypeRef::Module(_) => RawKind::Module,
        ComponentTypeRef::Component(_) => RawKind::Component,
        ComponentTypeRef::Value(_) => RawKind::Value,
    }
}

fn raw_kind_from_external(kind: ComponentExternalKind) -> RawKind {
    match kind {
        ComponentExternalKind::Module => RawKind::Module,
        ComponentExternalKind::Func => RawKind::Func,
        ComponentExternalKind::Value => RawKind::Value,
        ComponentExternalKind::Type => RawKind::Type,
        ComponentExternalKind::Instance => RawKind::Instance,
        ComponentExternalKind::Component => RawKind::Component,
    }
}

fn scan_component(bytes: &[u8]) -> R<RawSurface> {
    let mut raw = RawSurface::default();
    let mut depth: i32 = 0;
    let mut saw_component = false;
    for payload in Parser::new(0).parse_all(bytes) {
        let payload = payload.map_err(|e| Reject::new("malformed_component", e.to_string()))?;
        match payload {
            Payload::Version { encoding, .. } => {
                if depth == 0 {
                    if encoding != Encoding::Component {
                        return Err(Reject::new(
                            "not_a_component",
                            format!("input encoding is {encoding:?}, not a component"),
                        ));
                    }
                    saw_component = true;
                }
            }
            Payload::ModuleSection { .. } | Payload::ComponentSection { .. } => {
                depth += 1;
            }
            Payload::End(_) => {
                if depth > 0 {
                    depth -= 1;
                }
            }
            Payload::CustomSection(cs) => {
                if depth == 0 && cs.name() == DECLARATION_SECTION_NAME {
                    raw.embedded_sections.push(cs.data().to_vec());
                }
            }
            Payload::ComponentImportSection(s) => {
                if depth == 0 {
                    for item in s {
                        let item = item
                            .map_err(|e| Reject::new("malformed_component", e.to_string()))?;
                        let name = item.name.name.to_string();
                        let kind = raw_kind_from_type_ref(&item.ty);
                        if kind == RawKind::Module || kind == RawKind::Component {
                            return Err(Reject::new(
                                "unsupported_external_kind",
                                format!(
                                    "import `{name}` has unsupported component external kind `{}`",
                                    kind.as_str()
                                ),
                            ));
                        }
                        raw.imports.push(RawExtern {
                            name,
                            kind,
                            implements: item.name.implements.map(|s| s.to_string()),
                            version_suffix: item.name.version_suffix.map(|s| s.to_string()),
                            external_id: item.name.external_id.map(|s| s.to_string()),
                        });
                    }
                }
            }
            Payload::ComponentExportSection(s) => {
                if depth == 0 {
                    for item in s {
                        let item = item
                            .map_err(|e| Reject::new("malformed_component", e.to_string()))?;
                        let name = item.name.name.to_string();
                        let kind = raw_kind_from_external(item.kind);
                        if kind == RawKind::Module
                            || kind == RawKind::Component
                            || kind == RawKind::Value
                        {
                            return Err(Reject::new(
                                "unsupported_external_kind",
                                format!(
                                    "export `{name}` has unsupported component external kind `{}`",
                                    kind.as_str()
                                ),
                            ));
                        }
                        raw.exports.push(RawExtern {
                            name,
                            kind,
                            implements: item.name.implements.map(|s| s.to_string()),
                            version_suffix: item.name.version_suffix.map(|s| s.to_string()),
                            external_id: item.name.external_id.map(|s| s.to_string()),
                        });
                    }
                }
            }
            _ => {}
        }
    }
    if !saw_component {
        return Err(Reject::new("not_a_component", "no component version header found"));
    }
    Ok(raw)
}

// ---------------------------------------------------------------------------
// Semantic model
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Eq)]
struct PackageCoord {
    name: String,
    version: Option<String>,
}

impl PackageCoord {
    fn from_name(name: &PackageName) -> Self {
        PackageCoord {
            name: format!("{}:{}", name.namespace, name.name),
            version: name.version.as_ref().map(|v| v.to_string()),
        }
    }
    fn abi_version(&self) -> String {
        match &self.version {
            Some(v) => format!("{}@{}", self.name, v),
            None => self.name.clone(),
        }
    }
}

#[derive(Clone, Debug)]
struct Binding {
    package: PackageCoord,
    world: String,
    source: String,
}

impl Binding {
    fn abi_version(&self) -> String {
        self.package.abi_version()
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
struct NameParts {
    namespace: String,
    package: String,
    interface: String,
    version: Option<String>,
}

fn parse_external_name(name: &str) -> Option<NameParts> {
    let (pkg_part, iface_part) = name.split_once('/')?;
    let (namespace, package) = pkg_part.split_once(':')?;
    let (interface, version) = match iface_part.split_once('@') {
        Some((i, v)) => (i, Some(v.to_string())),
        None => (iface_part, None),
    };
    if namespace.is_empty() || package.is_empty() || interface.is_empty() {
        return None;
    }
    Some(NameParts {
        namespace: namespace.to_string(),
        package: package.to_string(),
        interface: interface.to_string(),
        version,
    })
}

#[derive(Clone, Debug)]
struct Surface {
    profile_version: String,
    binding: Binding,
    imports: Vec<ExternalItem>,
    exports: Vec<ExternalItem>,
    interfaces: Vec<InterfaceDef>,
    types: Vec<NamedType>,
    resource_methods: HashMap<u32, Vec<ResourceMethodLink>>,
    parser_type_ids: Vec<ParserTypeId>,
    parser_interface_ids: Vec<ParserInterfaceId>,
    node_count: usize,
}

#[derive(Clone, Debug)]
struct ParserTypeId {
    name: String,
    owner: String,
    parser_id: u32,
}

#[derive(Clone, Debug)]
struct ParserInterfaceId {
    name: String,
    parser_id: u32,
}

#[derive(Clone, Debug)]
struct ExternalItem {
    name: String,
    kind: ExternalKind,
    implements: Option<String>,
    version_suffix: Option<String>,
    external_id: Option<String>,
    name_parts: Option<NameParts>,
    interface_ref: Option<u32>,
    interface_identity: Option<InterfaceIdentity>,
    function: Option<FunctionModel>,
    ty: Option<TypeExpr>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum ExternalKind {
    Func,
    Instance,
    Type,
}

impl ExternalKind {
    fn tag(self) -> u8 {
        match self {
            ExternalKind::Func => 1,
            ExternalKind::Instance => 2,
            ExternalKind::Type => 3,
        }
    }
    fn as_str(self) -> &'static str {
        match self {
            ExternalKind::Func => "func",
            ExternalKind::Instance => "instance",
            ExternalKind::Type => "type",
        }
    }
}

#[derive(Clone, Debug)]
struct InterfaceIdentity {
    name: Option<String>,
    package: Option<PackageCoord>,
}

#[derive(Clone, Debug)]
struct InterfaceDef {
    name: Option<String>,
    package: Option<PackageCoord>,
    root: bool,
    items: Vec<InterfaceItem>,
}

#[derive(Clone, Debug)]
enum InterfaceItem {
    Function { name: String, func: FunctionModel },
    Type { name: String, ty: TypeExpr },
}

#[derive(Clone, Debug)]
struct FunctionModel {
    name: String,
    kind_tag: u8,
    kind_label: &'static str,
    async_: bool,
    resource: Option<u32>,
    params: Vec<ParamModel>,
    result: Option<TypeExpr>,
}

#[derive(Clone, Debug)]
struct ParamModel {
    name: String,
    ty: TypeExpr,
}

#[derive(Clone, Debug)]
struct NamedType {
    name: String,
    owner: Owner,
    kind: TypeKind,
}

#[derive(Clone, Debug, PartialEq, Eq)]
enum Owner {
    None,
    World,
    Interface(u32),
}

impl Owner {
    fn label(&self) -> String {
        match self {
            Owner::None => "none".to_string(),
            Owner::World => "world".to_string(),
            Owner::Interface(id) => format!("interface-{id}"),
        }
    }
}

#[derive(Clone, Debug)]
enum TypeKind {
    Record(Vec<FieldModel>),
    Resource,
    Handle { kind: HandleKind, resource: u32 },
    Flags(Vec<String>),
    Tuple(Vec<TypeExpr>),
    Variant(Vec<VariantCaseModel>),
    Enum(Vec<String>),
    Option(TypeExpr),
    Result {
        ok: Option<Box<TypeExpr>>,
        err: Option<Box<TypeExpr>>,
    },
    List(TypeExpr),
    Map(TypeExpr, TypeExpr),
    FixedLengthList(TypeExpr, u32),
    Alias(TypeExpr),
    Future(Option<TypeExpr>),
    Stream(Option<TypeExpr>),
}

#[derive(Clone, Debug)]
struct FieldModel {
    name: String,
    ty: TypeExpr,
}

#[derive(Clone, Debug)]
struct VariantCaseModel {
    name: String,
    ty: Option<TypeExpr>,
}

#[derive(Clone, Debug)]
struct ResourceMethodLink {
    name: String,
    kind_tag: u8,
    kind_label: &'static str,
    async_: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum HandleKind {
    Own,
    Borrow,
}

impl HandleKind {
    fn tag(self) -> u8 {
        match self {
            HandleKind::Own => 1,
            HandleKind::Borrow => 2,
        }
    }
}

#[derive(Clone, Debug)]
enum TypeExpr {
    Primitive(Prim),
    Id(u32),
    List(Box<TypeExpr>),
    Option(Box<TypeExpr>),
    Result {
        ok: Option<Box<TypeExpr>>,
        err: Option<Box<TypeExpr>>,
    },
    Tuple(Vec<TypeExpr>),
    Map(Box<TypeExpr>, Box<TypeExpr>),
    FixedLengthList(Box<TypeExpr>, u32),
    Future(Option<Box<TypeExpr>>),
    Stream(Option<Box<TypeExpr>>),
    Handle {
        kind: HandleKind,
        resource: u32,
    },
}

#[allow(dead_code)]
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Prim {
    Bool,
    U8,
    U16,
    U32,
    U64,
    S8,
    S16,
    S32,
    S64,
    F32,
    F64,
    Char,
    String,
}

impl Prim {
    fn tag(self) -> u8 {
        match self {
            Prim::Bool => 0x40,
            Prim::U8 => 0x41,
            Prim::U16 => 0x42,
            Prim::U32 => 0x43,
            Prim::U64 => 0x44,
            Prim::S8 => 0x45,
            Prim::S16 => 0x46,
            Prim::S32 => 0x47,
            Prim::S64 => 0x48,
            Prim::F32 => 0x49,
            Prim::F64 => 0x4a,
            Prim::Char => 0x4b,
            Prim::String => 0x4c,
        }
    }
}

// ---------------------------------------------------------------------------
// Builder
// ---------------------------------------------------------------------------

struct Builder<'a> {
    resolve: &'a Resolve,
    caps: &'a Caps,
    interfaces: Vec<InterfaceDef>,
    interface_map: HashMap<InterfaceId, u32>,
    types: Vec<NamedType>,
    type_map: HashMap<TypeId, u32>,
    resource_methods: HashMap<u32, Vec<ResourceMethodLink>>,
    parser_type_ids: Vec<ParserTypeId>,
    parser_interface_ids: Vec<ParserInterfaceId>,
    anon_stack: HashSet<TypeId>,
    nodes: usize,
}

impl<'a> Builder<'a> {
    fn new(resolve: &'a Resolve, caps: &'a Caps) -> Self {
        Builder {
            resolve,
            caps,
            interfaces: Vec::new(),
            interface_map: HashMap::new(),
            types: Vec::new(),
            type_map: HashMap::new(),
            resource_methods: HashMap::new(),
            parser_type_ids: Vec::new(),
            parser_interface_ids: Vec::new(),
            anon_stack: HashSet::new(),
            nodes: 0,
        }
    }

    fn bump(&mut self, n: usize) -> R<()> {
        self.nodes = self.nodes.saturating_add(n);
        if self.nodes > self.caps.max_nodes {
            return Err(Reject::new(
                "node_cap_exceeded",
                format!("node cap {} exceeded", self.caps.max_nodes),
            ));
        }
        Ok(())
    }

    fn check_depth(&self, depth: usize) -> R<()> {
        if depth > self.caps.max_depth {
            return Err(Reject::new(
                "depth_cap_exceeded",
                format!("type depth {} exceeds cap {}", depth, self.caps.max_depth),
            ));
        }
        Ok(())
    }

    fn check_count(&self, label: &str, count: usize, cap: usize, code: &str) -> R<()> {
        if count > cap {
            return Err(Reject::new(
                code,
                format!("{label} count {count} exceeds cap {cap}"),
            ));
        }
        Ok(())
    }

    fn interface_package(&self, id: InterfaceId) -> Option<PackageCoord> {
        let iface = self.resolve.interfaces.get(id)?;
        let pkg = iface.package?;
        Some(PackageCoord::from_name(&self.resolve.packages.get(pkg)?.name))
    }

    fn intern_interface_identity(&mut self, id: InterfaceId) -> R<u32> {
        if let Some(local) = self.interface_map.get(&id) {
            return Ok(*local);
        }
        self.check_count(
            "interface",
            self.interfaces.len() + 1,
            self.caps.max_interfaces,
            "interface_cap_exceeded",
        )?;
        let iface = self
            .resolve
            .interfaces
            .get(id)
            .ok_or_else(|| Reject::new("unresolved_type_reference", "missing interface"))?;
        if iface.clone_of.is_some() {
            return Err(Reject::new(
                "unsupported_interface_clone",
                "interface clone_of relation is not supported by profile v1",
            ));
        }
        let local = (self.interfaces.len() + 1) as u32;
        self.interfaces.push(InterfaceDef {
            name: iface.name.clone(),
            package: self.interface_package(id),
            root: false,
            items: Vec::new(),
        });
        self.interface_map.insert(id, local);
        self.parser_interface_ids.push(ParserInterfaceId {
            name: iface
                .name
                .clone()
                .unwrap_or_else(|| format!("interface-{}", id.index())),
            parser_id: id.index() as u32,
        });
        self.bump(1)?;
        Ok(local)
    }

    fn set_interface_package(&mut self, local: u32, package: Option<&PackageCoord>) -> R<()> {
        let Some(pkg) = package else {
            return Ok(());
        };
        let idx = (local - 1) as usize;
        match &self.interfaces[idx].package {
            None => {
                self.interfaces[idx].package = Some(pkg.clone());
                Ok(())
            }
            Some(existing) if existing == pkg => Ok(()),
            Some(existing) => Err(Reject::new(
                "interface_identity_conflict",
                format!(
                    "interface {} has conflicting package coordinates {} and {}",
                    self.interfaces[idx]
                        .name
                        .clone()
                        .unwrap_or_else(|| "<anonymous>".to_string()),
                    existing.abi_version(),
                    pkg.abi_version()
                ),
            )),
        }
    }

    fn intern_root_interface(
        &mut self,
        id: InterfaceId,
        external_name: &str,
        parts: &Option<NameParts>,
    ) -> R<u32> {
        let local = self.intern_interface_identity(id)?;
        if let Some(p) = parts {
            self.set_interface_package(
                local,
                Some(&PackageCoord {
                    name: format!("{}:{}", p.namespace, p.package),
                    version: p.version.clone(),
                }),
            )?;
        }
        let idx = (local - 1) as usize;
        if self.interfaces[idx].root {
            return Ok(local);
        }
        let iface = self
            .resolve
            .interfaces
            .get(id)
            .ok_or_else(|| Reject::new("unresolved_type_reference", "missing interface"))?
            .clone();
        let mut names: Vec<(String, bool)> = Vec::new();
        for name in iface.types.keys() {
            names.push((name.clone(), true));
        }
        for name in iface.functions.keys() {
            names.push((name.clone(), false));
        }
        names.sort_by(|a, b| a.0.as_bytes().cmp(b.0.as_bytes()));
        let mut items = Vec::new();
        let mut seen = HashSet::new();
        for (name, is_type) in names {
            if !seen.insert(name.clone()) {
                return Err(Reject::new(
                    "duplicate_interface_item",
                    format!("interface `{external_name}` has duplicate item `{name}`"),
                ));
            }
            if is_type {
                let type_id = iface.types[&name];
                let ty = self.build_type(Type::Id(type_id), 0)?;
                items.push(InterfaceItem::Type { name, ty });
            } else {
                let func = iface.functions[&name].clone();
                let func = self.build_function(&func, &name)?;
                items.push(InterfaceItem::Function { name, func });
            }
        }
        self.interfaces[idx].items = items;
        self.interfaces[idx].root = true;
        self.interfaces[idx].name = iface.name.clone();
        self.interfaces[idx].package = self.interface_package(id).or_else(|| {
            if let Some(p) = parts {
                Some(PackageCoord {
                    name: format!("{}:{}", p.namespace, p.package),
                    version: p.version.clone(),
                })
            } else {
                None
            }
        });
        Ok(local)
    }

    fn build_type(&mut self, ty: Type, depth: usize) -> R<TypeExpr> {
        self.check_depth(depth)?;
        self.bump(1)?;
        match ty {
            Type::Bool => Ok(TypeExpr::Primitive(Prim::Bool)),
            Type::U8 => Ok(TypeExpr::Primitive(Prim::U8)),
            Type::U16 => Ok(TypeExpr::Primitive(Prim::U16)),
            Type::U32 => Ok(TypeExpr::Primitive(Prim::U32)),
            Type::U64 => Ok(TypeExpr::Primitive(Prim::U64)),
            Type::S8 => Ok(TypeExpr::Primitive(Prim::S8)),
            Type::S16 => Ok(TypeExpr::Primitive(Prim::S16)),
            Type::S32 => Ok(TypeExpr::Primitive(Prim::S32)),
            Type::S64 => Ok(TypeExpr::Primitive(Prim::S64)),
            Type::F32 => Ok(TypeExpr::Primitive(Prim::F32)),
            Type::F64 => Ok(TypeExpr::Primitive(Prim::F64)),
            Type::Char => Ok(TypeExpr::Primitive(Prim::Char)),
            Type::String => Err(Reject::new(
                "string_forbidden",
                "the async admission profile forbids string types",
            )),
            Type::ErrorContext => Err(Reject::new(
                "error_context_forbidden",
                "error-context is not admitted by the async profile",
            )),
            Type::Id(id) => {
                let td = self
                    .resolve
                    .types
                    .get(id)
                    .ok_or_else(|| {
                        Reject::new(
                            "unresolved_type_reference",
                            format!("type index {} is not defined", id.index()),
                        )
                    })?
                    .clone();
                if td.name.is_some() {
                    let local = self.intern_named_type(id, &td, depth)?;
                    Ok(TypeExpr::Id(local))
                } else {
                    if !self.anon_stack.insert(id) {
                        return Err(Reject::new(
                            "recursive_anonymous_type",
                            "anonymous type graph contains a cycle",
                        ));
                    }
                    let result = self.build_anonymous_kind(&td.kind, depth + 1);
                    self.anon_stack.remove(&id);
                    result
                }
            }
        }
    }

    fn build_anonymous_kind(&mut self, kind: &TypeDefKind, depth: usize) -> R<TypeExpr> {
        match kind {
            TypeDefKind::List(t) => Ok(TypeExpr::List(Box::new(self.build_type(*t, depth)?))),
            TypeDefKind::Option(t) => {
                Ok(TypeExpr::Option(Box::new(self.build_type(*t, depth)?)))
            }
            TypeDefKind::Result(r) => {
                let ok = match r.ok {
                    Some(t) => Some(Box::new(self.build_type(t, depth)?)),
                    None => None,
                };
                let err = match r.err {
                    Some(t) => Some(Box::new(self.build_type(t, depth)?)),
                    None => None,
                };
                Ok(TypeExpr::Result { ok, err })
            }
            TypeDefKind::Tuple(t) => {
                let mut items = Vec::new();
                for ty in &t.types {
                    items.push(self.build_type(*ty, depth)?);
                }
                Ok(TypeExpr::Tuple(items))
            }
            TypeDefKind::Map(k, v) => Ok(TypeExpr::Map(
                Box::new(self.build_type(*k, depth)?),
                Box::new(self.build_type(*v, depth)?),
            )),
            TypeDefKind::FixedLengthList(t, n) => Ok(TypeExpr::FixedLengthList(
                Box::new(self.build_type(*t, depth)?),
                *n,
            )),
            TypeDefKind::Handle(h) => {
                let (kind, resource) = self.build_handle(h, depth)?;
                Ok(TypeExpr::Handle { kind, resource })
            }
            TypeDefKind::Type(t) => self.build_type(*t, depth),
            TypeDefKind::Record(_)
            | TypeDefKind::Variant(_)
            | TypeDefKind::Enum(_)
            | TypeDefKind::Flags(_)
            | TypeDefKind::Resource => Err(Reject::new(
                "unresolved_named_type",
                "nominal type definition appears without a name",
            )),
            TypeDefKind::Future(t) => Ok(TypeExpr::Future(
                t.as_ref()
                    .map(|t| self.build_type(*t, depth).map(Box::new))
                    .transpose()?,
            )),
            TypeDefKind::Stream(t) => Ok(TypeExpr::Stream(
                t.as_ref()
                    .map(|t| self.build_type(*t, depth).map(Box::new))
                    .transpose()?,
            )),
            TypeDefKind::Unknown => Err(Reject::new(
                "unresolved_type_reference",
                "unresolved type kind",
            )),
        }
    }

    fn intern_named_type(&mut self, id: TypeId, td: &wit_parser::TypeDef, depth: usize) -> R<u32> {
        if let Some(local) = self.type_map.get(&id) {
            return Ok(*local);
        }
        self.check_count(
            "named type",
            self.types.len() + 1,
            self.caps.max_types,
            "type_cap_exceeded",
        )?;
        let name = td
            .name
            .clone()
            .ok_or_else(|| Reject::new("unresolved_named_type", "named type has no name"))?;
        let local = (self.types.len() + 1) as u32;
        self.types.push(NamedType {
            name: name.clone(),
            owner: Owner::None,
            kind: TypeKind::Alias(TypeExpr::Primitive(Prim::Bool)),
        });
        self.type_map.insert(id, local);
        let owner = match td.owner {
            TypeOwner::None => Owner::None,
            TypeOwner::World(_) => Owner::World,
            TypeOwner::Interface(i) => Owner::Interface(self.intern_interface_identity(i)?),
        };
        let kind = self.build_named_kind(&td.kind, depth + 1)?;
        self.types[(local - 1) as usize] = NamedType {
            name: name.clone(),
            owner: owner.clone(),
            kind,
        };
        self.parser_type_ids.push(ParserTypeId {
            name,
            owner: owner.label(),
            parser_id: id.index() as u32,
        });
        Ok(local)
    }

    fn build_named_kind(&mut self, kind: &TypeDefKind, depth: usize) -> R<TypeKind> {
        match kind {
            TypeDefKind::Record(record) => {
                self.check_count(
                    "record field",
                    record.fields.len(),
                    self.caps.max_fields,
                    "field_cap_exceeded",
                )?;
                let mut fields = Vec::new();
                for field in &record.fields {
                    let ty = self.build_type(field.ty, depth)?;
                    fields.push(FieldModel {
                        name: field.name.clone(),
                        ty,
                    });
                }
                Ok(TypeKind::Record(fields))
            }
            TypeDefKind::Resource => Ok(TypeKind::Resource),
            TypeDefKind::Handle(h) => {
                let (kind, resource) = self.build_handle(h, depth)?;
                Ok(TypeKind::Handle { kind, resource })
            }
            TypeDefKind::Flags(flags) => {
                self.check_count(
                    "flag",
                    flags.flags.len(),
                    self.caps.max_fields,
                    "field_cap_exceeded",
                )?;
                Ok(TypeKind::Flags(
                    flags.flags.iter().map(|f| f.name.clone()).collect(),
                ))
            }
            TypeDefKind::Tuple(t) => {
                self.check_count(
                    "tuple element",
                    t.types.len(),
                    self.caps.max_fields,
                    "field_cap_exceeded",
                )?;
                let mut items = Vec::new();
                for ty in &t.types {
                    items.push(self.build_type(*ty, depth)?);
                }
                Ok(TypeKind::Tuple(items))
            }
            TypeDefKind::Variant(v) => {
                self.check_count(
                    "variant case",
                    v.cases.len(),
                    self.caps.max_fields,
                    "field_cap_exceeded",
                )?;
                let mut cases = Vec::new();
                for case in &v.cases {
                    let ty = match case.ty {
                        Some(t) => Some(self.build_type(t, depth)?),
                        None => None,
                    };
                    cases.push(VariantCaseModel {
                        name: case.name.clone(),
                        ty,
                    });
                }
                Ok(TypeKind::Variant(cases))
            }
            TypeDefKind::Enum(e) => {
                self.check_count(
                    "enum case",
                    e.cases.len(),
                    self.caps.max_fields,
                    "field_cap_exceeded",
                )?;
                Ok(TypeKind::Enum(e.cases.iter().map(|c| c.name.clone()).collect()))
            }
            TypeDefKind::Option(t) => Ok(TypeKind::Option(self.build_type(*t, depth)?)),
            TypeDefKind::Result(r) => {
                let ok = match r.ok {
                    Some(t) => Some(Box::new(self.build_type(t, depth)?)),
                    None => None,
                };
                let err = match r.err {
                    Some(t) => Some(Box::new(self.build_type(t, depth)?)),
                    None => None,
                };
                Ok(TypeKind::Result { ok, err })
            }
            TypeDefKind::List(t) => Ok(TypeKind::List(self.build_type(*t, depth)?)),
            TypeDefKind::Map(k, v) => Ok(TypeKind::Map(
                self.build_type(*k, depth)?,
                self.build_type(*v, depth)?,
            )),
            TypeDefKind::FixedLengthList(t, n) => {
                Ok(TypeKind::FixedLengthList(self.build_type(*t, depth)?, *n))
            }
            TypeDefKind::Type(t) => Ok(TypeKind::Alias(self.build_type(*t, depth)?)),
            TypeDefKind::Future(t) => Ok(TypeKind::Future(match t {
                Some(t) => Some(self.build_type(*t, depth)?),
                None => None,
            })),
            TypeDefKind::Stream(t) => Ok(TypeKind::Stream(match t {
                Some(t) => Some(self.build_type(*t, depth)?),
                None => None,
            })),
            TypeDefKind::Unknown => Err(Reject::new(
                "unresolved_type_reference",
                "unresolved type kind",
            )),
        }
    }

    fn resolve_resource_target(&self, id: TypeId) -> R<TypeId> {
        let mut current = id;
        let mut seen = HashSet::new();
        loop {
            if !seen.insert(current) {
                return Err(Reject::new(
                    "recursive_alias_cycle",
                    "resource handle target alias cycle",
                ));
            }
            let td = self.resolve.types.get(current).ok_or_else(|| {
                Reject::new(
                    "unresolved_type_reference",
                    format!("resource type index {} is not defined", current.index()),
                )
            })?;
            match &td.kind {
                TypeDefKind::Resource => return Ok(current),
                TypeDefKind::Type(Type::Id(next)) => current = *next,
                _ => {
                    return Err(Reject::new(
                        "invalid_resource_handle_target",
                        format!(
                            "own/borrow target type index {} is not a resource",
                            id.index()
                        ),
                    ))
                }
            }
        }
    }

    fn build_handle(&mut self, handle: &Handle, depth: usize) -> R<(HandleKind, u32)> {
        let (kind, target) = match handle {
            Handle::Own(id) => (HandleKind::Own, *id),
            Handle::Borrow(id) => (HandleKind::Borrow, *id),
        };
        let resource_id = self.resolve_resource_target(target)?;
        let td = self
            .resolve
            .types
            .get(resource_id)
            .ok_or_else(|| Reject::new("unresolved_type_reference", "missing resource type"))?
            .clone();
        let local = self.intern_named_type(resource_id, &td, depth)?;
        Ok((kind, local))
    }

    fn build_function(&mut self, f: &Function, canonical_name: &str) -> R<FunctionModel> {
        self.bump(1)?;
        self.check_count(
            "parameter",
            f.params.len(),
            self.caps.max_params,
            "param_cap_exceeded",
        )?;
        let (kind_tag, kind_label, async_, resource_ty) = function_kind_info(&f.kind);
        let resource = match resource_ty {
            Some(rt) => {
                let td = self
                    .resolve
                    .types
                    .get(rt)
                    .ok_or_else(|| {
                        Reject::new("unresolved_type_reference", "missing resource method type")
                    })?
                    .clone();
                let local = self.intern_named_type(rt, &td, 0)?;
                if let Some(link) = Some(ResourceMethodLink {
                    name: canonical_name.to_string(),
                    kind_tag,
                    kind_label,
                    async_,
                }) {
                    self.resource_methods.entry(local).or_default().push(link);
                }
                Some(local)
            }
            None => None,
        };
        let mut params = Vec::new();
        for p in &f.params {
            let ty = self.build_type(p.ty, 0)?;
            params.push(ParamModel {
                name: p.name.clone(),
                ty,
            });
        }
        let result = match f.result {
            Some(t) => Some(self.build_type(t, 0)?),
            None => None,
        };
        Ok(FunctionModel {
            name: canonical_name.to_string(),
            kind_tag,
            kind_label,
            async_,
            resource,
            params,
            result,
        })
    }

    fn build_world_item(
        &mut self,
        name: String,
        item: &WorldItem,
        raw: Option<&RawExtern>,
    ) -> R<ExternalItem> {
        self.bump(1)?;
        let name_parts = parse_external_name(&name);
        let (implements, version_suffix, external_id) = match raw {
            Some(r) => (
                r.implements.clone(),
                r.version_suffix.clone(),
                r.external_id.clone(),
            ),
            None => (None, None, None),
        };
        match item {
            WorldItem::Function(f) => {
                if let Some(r) = raw {
                    if r.kind != RawKind::Func {
                        return Err(Reject::new(
                            "external_surface_mismatch",
                            format!("import/export `{name}` kind mismatch"),
                        ));
                    }
                }
                let func = self.build_function(f, &name)?;
                Ok(ExternalItem {
                    name,
                    kind: ExternalKind::Func,
                    implements,
                    version_suffix,
                    external_id,
                    name_parts,
                    interface_ref: None,
                    interface_identity: None,
                    function: Some(func),
                    ty: None,
                })
            }
            WorldItem::Interface { id, .. } => {
                if let Some(r) = raw {
                    if r.kind != RawKind::Instance {
                        return Err(Reject::new(
                            "external_surface_mismatch",
                            format!("import/export `{name}` kind mismatch"),
                        ));
                    }
                }
                let local = self.intern_root_interface(*id, &name, &name_parts)?;
                let identity = InterfaceIdentity {
                    name: self.interfaces[(local - 1) as usize].name.clone(),
                    package: self.interfaces[(local - 1) as usize].package.clone(),
                };
                Ok(ExternalItem {
                    name,
                    kind: ExternalKind::Instance,
                    implements,
                    version_suffix,
                    external_id,
                    name_parts,
                    interface_ref: Some(local),
                    interface_identity: Some(identity),
                    function: None,
                    ty: None,
                })
            }
            WorldItem::Type { id, .. } => {
                if let Some(r) = raw {
                    if r.kind != RawKind::Type {
                        return Err(Reject::new(
                            "external_surface_mismatch",
                            format!("import/export `{name}` kind mismatch"),
                        ));
                    }
                }
                let ty = self.build_type(Type::Id(*id), 0)?;
                Ok(ExternalItem {
                    name,
                    kind: ExternalKind::Type,
                    implements,
                    version_suffix,
                    external_id,
                    name_parts,
                    interface_ref: None,
                    interface_identity: None,
                    function: None,
                    ty: Some(ty),
                })
            }
        }
    }

    fn build_world_side(
        &mut self,
        keys: Vec<(String, WorldKey, WorldItem)>,
        raw: Option<&[RawExtern]>,
        side: &str,
        cap: usize,
    ) -> R<Vec<ExternalItem>> {
        self.check_count(side, keys.len(), cap, "surface_item_cap_exceeded")?;
        let mut raw_map: HashMap<String, &RawExtern> = HashMap::new();
        if let Some(raw) = raw {
            for r in raw {
                if raw_map.insert(r.name.clone(), r).is_some() {
                    return Err(Reject::new(
                        "duplicate_external_name",
                        format!("duplicate {side} name `{}`", r.name),
                    ));
                }
            }
        }
        let mut items = Vec::new();
        let mut seen_world = HashSet::new();
        for (name, _key, item) in keys {
            if !seen_world.insert(name.clone()) {
                return Err(Reject::new(
                    "duplicate_external_name",
                    format!("duplicate {side} name `{name}`"),
                ));
            }
            let raw_item = match raw {
                Some(_) => {
                    let Some(r) = raw_map.get(&name) else {
                        return Err(Reject::new(
                            "external_surface_mismatch",
                            format!("{side} `{name}` is missing from raw component bytes"),
                        ));
                    };
                    Some(*r)
                }
                None => None,
            };
            let item = self.build_world_item(name, &item, raw_item)?;
            items.push(item);
        }
        if raw.is_some() {
            if raw_map.len() != items.len() {
                let known: HashSet<&str> = items.iter().map(|i| i.name.as_str()).collect();
                let missing: Vec<&str> = raw_map
                    .keys()
                    .map(|s| s.as_str())
                    .filter(|n| !known.contains(n))
                    .collect();
                return Err(Reject::new(
                    "external_surface_mismatch",
                    format!(
                        "{side} raw bytes contain names not represented in resolved surface: {:?}",
                        missing
                    ),
                ));
            }
        }
        Ok(items)
    }

    fn finish(self) -> R<Surface> {
        // Validate local references and alias cycles.
        for t in &self.types {
            validate_type_kind_refs(&t.kind, &self.types)?;
        }
        for item in self.interfaces.iter().flat_map(|i| i.items.iter()) {
            match item {
                InterfaceItem::Type { ty, .. } => validate_type_expr_refs(ty, &self.types)?,
                InterfaceItem::Function { func, .. } => validate_function_refs(func, &self.types)?,
            }
        }
        check_alias_cycles(&self.types)?;
        // Validate resource method links target resource definitions.
        for (resource_id, methods) in &self.resource_methods {
            let Some(t) = self.types.get((*resource_id - 1) as usize) else {
                return Err(Reject::new(
                    "unresolved_type_reference",
                    "resource method target is out of range",
                ));
            };
            if !matches!(t.kind, TypeKind::Resource) {
                return Err(Reject::new(
                    "invalid_resource_method_target",
                    format!("resource method target `{}` is not a resource", t.name),
                ));
            }
            let mut names = HashSet::new();
            for m in methods {
                if !names.insert(m.name.clone()) {
                    return Err(Reject::new(
                        "duplicate_resource_method",
                        format!("duplicate resource method `{}`", m.name),
                    ));
                }
            }
        }
        Ok(Surface {
            profile_version: PROFILE_VERSION.to_string(),
            binding: Binding {
                package: PackageCoord {
                    name: String::new(),
                    version: None,
                },
                world: String::new(),
                source: String::new(),
            },
            imports: Vec::new(),
            exports: Vec::new(),
            interfaces: self.interfaces,
            types: self.types,
            resource_methods: self.resource_methods,
            parser_type_ids: self.parser_type_ids,
            parser_interface_ids: self.parser_interface_ids,
            node_count: self.nodes,
        })
    }
}

fn check_alias_cycles(types: &[NamedType]) -> R<()> {
    for t in types {
        let mut seen = HashSet::new();
        let mut current = t;
        loop {
            match &current.kind {
                TypeKind::Alias(TypeExpr::Id(next)) => {
                    if !seen.insert(*next) || *next as usize > types.len() {
                        return Err(Reject::new(
                            "recursive_alias_cycle",
                            "named type alias cycle is unresolved/ambiguous",
                        ));
                    }
                    current = &types[(*next - 1) as usize];
                }
                _ => break,
            }
        }
    }
    Ok(())
}

fn function_kind_info(kind: &FunctionKind) -> (u8, &'static str, bool, Option<TypeId>) {
    match kind {
        FunctionKind::Freestanding => (1, "freestanding", false, None),
        FunctionKind::AsyncFreestanding => (2, "freestanding", true, None),
        FunctionKind::Getter => (3, "getter", false, None),
        FunctionKind::Setter => (4, "setter", false, None),
        FunctionKind::Method(r) => (5, "method", false, Some(*r)),
        FunctionKind::AsyncMethod(r) => (6, "method", true, Some(*r)),
        FunctionKind::MethodGetter(r) => (7, "method-getter", false, Some(*r)),
        FunctionKind::MethodSetter(r) => (8, "method-setter", false, Some(*r)),
        FunctionKind::Static(r) => (9, "static-method", false, Some(*r)),
        FunctionKind::AsyncStatic(r) => (10, "static-method", true, Some(*r)),
        FunctionKind::StaticGetter(r) => (11, "static-getter", false, Some(*r)),
        FunctionKind::StaticSetter(r) => (12, "static-setter", false, Some(*r)),
        FunctionKind::Constructor(r) => (13, "constructor", false, Some(*r)),
    }
}

fn validate_type_expr_refs(ty: &TypeExpr, types: &[NamedType]) -> R<()> {
    match ty {
        TypeExpr::Primitive(_) => Ok(()),
        TypeExpr::Id(id) => {
            if *id == 0 || (*id as usize) > types.len() {
                Err(Reject::new(
                    "unresolved_type_reference",
                    format!("type reference {id} is out of range"),
                ))
            } else {
                Ok(())
            }
        }
        TypeExpr::Future(t) | TypeExpr::Stream(t) => match t {
            Some(t) => validate_type_expr_refs(t, types),
            None => Ok(()),
        },
        TypeExpr::List(t)
        | TypeExpr::Option(t)
        | TypeExpr::FixedLengthList(t, _) => validate_type_expr_refs(t, types),
        TypeExpr::Result { ok, err } => {
            if let Some(t) = ok {
                validate_type_expr_refs(t, types)?;
            }
            if let Some(t) = err {
                validate_type_expr_refs(t, types)?;
            }
            Ok(())
        }
        TypeExpr::Tuple(items) => {
            for t in items {
                validate_type_expr_refs(t, types)?;
            }
            Ok(())
        }
        TypeExpr::Map(k, v) => {
            validate_type_expr_refs(k, types)?;
            validate_type_expr_refs(v, types)
        }
        TypeExpr::Handle { resource, .. } => {
            let Some(t) = types.get((*resource - 1) as usize) else {
                return Err(Reject::new(
                    "unresolved_type_reference",
                    format!("handle resource reference {resource} is out of range"),
                ));
            };
            if !matches!(t.kind, TypeKind::Resource) {
                return Err(Reject::new(
                    "invalid_resource_handle_target",
                    format!("handle resource reference `{}` is not a resource", t.name),
                ));
            }
            Ok(())
        }
    }
}

fn validate_type_kind_refs(kind: &TypeKind, types: &[NamedType]) -> R<()> {
    match kind {
        TypeKind::Record(fields) => {
            for f in fields {
                validate_type_expr_refs(&f.ty, types)?;
            }
            Ok(())
        }
        TypeKind::Resource => Ok(()),
        TypeKind::Handle { resource, .. } => validate_type_expr_refs(
            &TypeExpr::Handle {
                kind: HandleKind::Own,
                resource: *resource,
            },
            types,
        ),
        TypeKind::Flags(_) | TypeKind::Enum(_) => Ok(()),
        TypeKind::Tuple(items) => {
            for t in items {
                validate_type_expr_refs(t, types)?;
            }
            Ok(())
        }
        TypeKind::Variant(cases) => {
            for c in cases {
                if let Some(t) = &c.ty {
                    validate_type_expr_refs(t, types)?;
                }
            }
            Ok(())
        }
        TypeKind::Option(t) | TypeKind::List(t) | TypeKind::Alias(t) => {
            validate_type_expr_refs(t, types)
        }
        TypeKind::Future(t) | TypeKind::Stream(t) => match t {
            Some(t) => validate_type_expr_refs(t, types),
            None => Ok(()),
        },
        TypeKind::Result { ok, err } => {
            if let Some(t) = ok {
                validate_type_expr_refs(t, types)?;
            }
            if let Some(t) = err {
                validate_type_expr_refs(t, types)?;
            }
            Ok(())
        }
        TypeKind::Map(k, v) => {
            validate_type_expr_refs(k, types)?;
            validate_type_expr_refs(v, types)
        }
        TypeKind::FixedLengthList(t, _) => validate_type_expr_refs(t, types),
    }
}

fn validate_function_refs(func: &FunctionModel, types: &[NamedType]) -> R<()> {
    for p in &func.params {
        validate_type_expr_refs(&p.ty, types)?;
    }
    if let Some(r) = &func.result {
        validate_type_expr_refs(r, types)?;
    }
    if let Some(r) = func.resource {
        if r == 0 || (r as usize) > types.len() {
            return Err(Reject::new(
                "unresolved_type_reference",
                "function resource reference is out of range",
            ));
        }
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Canonical encoder
// ---------------------------------------------------------------------------

struct Encoder<'a> {
    out: Vec<u8>,
    caps: &'a Caps,
}

impl<'a> Encoder<'a> {
    fn new(caps: &'a Caps) -> Self {
        Encoder {
            out: Vec::new(),
            caps,
        }
    }
    fn u8(&mut self, v: u8) {
        self.out.push(v);
    }
    fn u16(&mut self, v: u16) {
        self.out.extend_from_slice(&v.to_be_bytes());
    }
    fn u32(&mut self, v: u32) {
        self.out.extend_from_slice(&v.to_be_bytes());
    }
    fn bool(&mut self, v: bool) {
        self.u8(if v { 1 } else { 0 });
    }
    fn count(&mut self, n: usize) -> R<()> {
        if n > u32::MAX as usize {
            return Err(Reject::new("count_overflow", "count does not fit in u32"));
        }
        self.u32(n as u32);
        Ok(())
    }
    fn string(&mut self, s: &str) -> R<()> {
        if s.len() > self.caps.max_string_bytes {
            return Err(Reject::new(
                "string_cap_exceeded",
                format!(
                    "string of {} bytes exceeds cap {}",
                    s.len(),
                    self.caps.max_string_bytes
                ),
            ));
        }
        if s.len() > u32::MAX as usize {
            return Err(Reject::new("count_overflow", "string does not fit in u32"));
        }
        self.u32(s.len() as u32);
        self.out.extend_from_slice(s.as_bytes());
        Ok(())
    }
    fn opt_string(&mut self, s: &Option<String>) -> R<()> {
        match s {
            Some(v) => {
                self.u8(1);
                self.string(v)
            }
            None => {
                self.u8(0);
                Ok(())
            }
        }
    }
    fn opt_u32(&mut self, v: Option<u32>) {
        match v {
            Some(v) => {
                self.u8(1);
                self.u32(v);
            }
            None => self.u8(0),
        }
    }
    fn opt_type(&mut self, ty: &Option<TypeExpr>) -> R<()> {
        match ty {
            Some(t) => {
                self.u8(1);
                self.type_expr(t)
            }
            None => {
                self.u8(0);
                Ok(())
            }
        }
    }
    fn opt_box_type(&mut self, ty: &Option<Box<TypeExpr>>) -> R<()> {
        match ty {
            Some(t) => {
                self.u8(1);
                self.type_expr(t)
            }
            None => {
                self.u8(0);
                Ok(())
            }
        }
    }
    fn type_expr(&mut self, ty: &TypeExpr) -> R<()> {
        match ty {
            TypeExpr::Primitive(p) => {
                self.u8(p.tag());
                Ok(())
            }
            TypeExpr::Id(id) => {
                self.u8(0x4d);
                self.u32(*id);
                Ok(())
            }
            TypeExpr::List(t) => {
                self.u8(0x4e);
                self.type_expr(t)
            }
            TypeExpr::Option(t) => {
                self.u8(0x4f);
                self.type_expr(t)
            }
            TypeExpr::Result { ok, err } => {
                self.u8(0x50);
                self.opt_box_type(ok)?;
                self.opt_box_type(err)
            }
            TypeExpr::Tuple(items) => {
                self.u8(0x51);
                self.count(items.len())?;
                for t in items {
                    self.type_expr(t)?;
                }
                Ok(())
            }
            TypeExpr::Map(k, v) => {
                self.u8(0x52);
                self.type_expr(k)?;
                self.type_expr(v)
            }
            TypeExpr::FixedLengthList(t, n) => {
                self.u8(0x53);
                self.type_expr(t)?;
                self.u32(*n);
                Ok(())
            }
            TypeExpr::Future(t) => {
                self.u8(0x55);
                self.opt_box_type(t)
            }
            TypeExpr::Stream(t) => {
                self.u8(0x56);
                self.opt_box_type(t)
            }
            TypeExpr::Handle { kind, resource } => {
                self.u8(0x54);
                self.u8(kind.tag());
                self.u32(*resource);
                Ok(())
            }
        }
    }
    fn function(&mut self, f: &FunctionModel) -> R<()> {
        self.u8(0x30);
        self.string(&f.name)?;
        self.u8(f.kind_tag);
        self.bool(f.async_);
        self.opt_u32(f.resource);
        self.count(f.params.len())?;
        for p in &f.params {
            self.string(&p.name)?;
            self.type_expr(&p.ty)?;
        }
        self.opt_type(&f.result)
    }
    fn external_item(&mut self, item: &ExternalItem) -> R<()> {
        self.u8(0x10);
        self.string(&item.name)?;
        self.u8(item.kind.tag());
        self.opt_string(&item.implements)?;
        self.opt_string(&item.version_suffix)?;
        self.opt_string(&item.external_id)?;
        match &item.name_parts {
            Some(p) => {
                self.u8(1);
                self.string(&p.namespace)?;
                self.string(&p.package)?;
                self.string(&p.interface)?;
                self.opt_string(&p.version)?;
            }
            None => self.u8(0),
        }
        self.opt_u32(item.interface_ref);
        match &item.interface_identity {
            Some(id) => {
                self.u8(1);
                self.opt_string(&id.name)?;
                match &id.package {
                    Some(pkg) => {
                        self.u8(1);
                        self.string(&pkg.name)?;
                        self.opt_string(&pkg.version)?;
                    }
                    None => self.u8(0),
                }
            }
            None => self.u8(0),
        }
        match item.kind {
            ExternalKind::Func => {
                let f = item.function.as_ref().ok_or_else(|| {
                    Reject::new("internal_error", "function external item has no function")
                })?;
                self.function(f)
            }
            ExternalKind::Instance => Ok(()),
            ExternalKind::Type => {
                let t = item.ty.as_ref().ok_or_else(|| {
                    Reject::new("internal_error", "type external item has no type")
                })?;
                self.type_expr(t)
            }
        }
    }
    fn interface(&mut self, iface: &InterfaceDef) -> R<()> {
        self.u8(0x20);
        self.bool(iface.root);
        self.opt_string(&iface.name)?;
        match &iface.package {
            Some(pkg) => {
                self.u8(1);
                self.string(&pkg.name)?;
                self.opt_string(&pkg.version)?;
            }
            None => self.u8(0),
        }
        self.count(iface.items.len())?;
        for item in &iface.items {
            self.u8(0x21);
            match item {
                InterfaceItem::Function { name, func } => {
                    self.u8(1);
                    self.string(name)?;
                    self.function(func)?;
                }
                InterfaceItem::Type { name, ty } => {
                    self.u8(2);
                    self.string(name)?;
                    self.type_expr(ty)?;
                }
            }
        }
        Ok(())
    }
    fn named_type(&mut self, t: &NamedType, methods: Option<&Vec<ResourceMethodLink>>) -> R<()> {
        self.u8(0x60);
        self.string(&t.name)?;
        match &t.owner {
            Owner::None => self.u8(1),
            Owner::World => self.u8(2),
            Owner::Interface(id) => {
                self.u8(3);
                self.u32(*id);
            }
        }
        match &t.kind {
            TypeKind::Record(fields) => {
                self.u8(1);
                self.count(fields.len())?;
                for f in fields {
                    self.string(&f.name)?;
                    self.type_expr(&f.ty)?;
                }
            }
            TypeKind::Resource => {
                self.u8(2);
                let empty = Vec::new();
                let ms = methods.unwrap_or(&empty);
                let mut sorted: Vec<&ResourceMethodLink> = ms.iter().collect();
                sorted.sort_by(|a, b| a.name.as_bytes().cmp(b.name.as_bytes()));
                self.count(sorted.len())?;
                for m in sorted {
                    self.string(&m.name)?;
                    self.u8(m.kind_tag);
                    self.bool(m.async_);
                }
            }
            TypeKind::Handle { kind, resource } => {
                self.u8(3);
                self.u8(kind.tag());
                self.u32(*resource);
            }
            TypeKind::Flags(flags) => {
                self.u8(4);
                self.count(flags.len())?;
                for f in flags {
                    self.string(f)?;
                }
            }
            TypeKind::Tuple(items) => {
                self.u8(5);
                self.count(items.len())?;
                for t in items {
                    self.type_expr(t)?;
                }
            }
            TypeKind::Variant(cases) => {
                self.u8(6);
                self.count(cases.len())?;
                for c in cases {
                    self.string(&c.name)?;
                    self.opt_type(&c.ty)?;
                }
            }
            TypeKind::Enum(cases) => {
                self.u8(7);
                self.count(cases.len())?;
                for c in cases {
                    self.string(c)?;
                }
            }
            TypeKind::Option(t) => {
                self.u8(8);
                self.type_expr(t)?;
            }
            TypeKind::Result { ok, err } => {
                self.u8(9);
                self.opt_box_type(ok)?;
                self.opt_box_type(err)?;
            }
            TypeKind::List(t) => {
                self.u8(10);
                self.type_expr(t)?;
            }
            TypeKind::Map(k, v) => {
                self.u8(11);
                self.type_expr(k)?;
                self.type_expr(v)?;
            }
            TypeKind::FixedLengthList(t, n) => {
                self.u8(12);
                self.type_expr(t)?;
                self.u32(*n);
            }
            TypeKind::Alias(t) => {
                self.u8(13);
                self.type_expr(t)?;
            }
            TypeKind::Future(t) => {
                self.u8(14);
                self.opt_type(t)?;
            }
            TypeKind::Stream(t) => {
                self.u8(15);
                self.opt_type(t)?;
            }
        }
        Ok(())
    }
    fn finish(self) -> R<Vec<u8>> {
        if self.out.len() > self.caps.max_output_bytes {
            return Err(Reject::new(
                "output_cap_exceeded",
                format!(
                    "canonical payload {} bytes exceeds cap {}",
                    self.out.len(),
                    self.caps.max_output_bytes
                ),
            ));
        }
        Ok(self.out)
    }
}

fn encode_surface(surface: &Surface, caps: &Caps) -> R<Vec<u8>> {
    let mut e = Encoder::new(caps);
    e.out.extend_from_slice(MODEL_MAGIC);
    e.u16(MODEL_VERSION);
    e.u8(0x01); // root variant tag: SURFACE_DOCUMENT
    e.string(&surface.profile_version)?;
    e.string(&surface.binding.abi_version())?;
    e.string(&surface.binding.package.name)?;
    e.opt_string(&surface.binding.package.version)?;
    e.string(&surface.binding.world)?;
    e.u8(0x11);
    e.count(surface.imports.len())?;
    for item in &surface.imports {
        e.external_item(item)?;
    }
    e.u8(0x12);
    e.count(surface.exports.len())?;
    for item in &surface.exports {
        e.external_item(item)?;
    }
    e.u8(0x13);
    e.count(surface.interfaces.len())?;
    for iface in &surface.interfaces {
        e.interface(iface)?;
    }
    e.u8(0x14);
    e.count(surface.types.len())?;
    for (idx, t) in surface.types.iter().enumerate() {
        let id = (idx + 1) as u32;
        let methods = surface.resource_methods.get(&id);
        e.named_type(t, methods)?;
    }
    e.finish()
}

fn sha256_hex(bytes: &[u8]) -> String {
    let mut h = Sha256::new();
    h.update(bytes);
    let out = h.finalize();
    let mut s = String::with_capacity(64);
    for b in out {
        use std::fmt::Write;
        let _ = write!(&mut s, "{:02x}", b);
    }
    s
}

fn surface_digest(payload: &[u8]) -> String {
    let mut h = Sha256::new();
    h.update(DIGEST_DOMAIN);
    h.update([0u8]);
    h.update(payload);
    let out = h.finalize();
    let mut s = String::with_capacity(64);
    for b in out {
        use std::fmt::Write;
        let _ = write!(&mut s, "{:02x}", b);
    }
    s
}

// ---------------------------------------------------------------------------
// Surface building entry points
// ---------------------------------------------------------------------------

fn build_surface(
    resolve: &Resolve,
    world: WorldId,
    binding: &Binding,
    caps: &Caps,
    raw: Option<&RawSurface>,
) -> R<Surface> {
    let world_ref = resolve.worlds.get(world).ok_or_else(|| {
        Reject::new("unresolved_type_reference", "world index is out of range")
    })?;
    let mut builder = Builder::new(resolve, caps);

    let mut imports: Vec<(String, WorldKey, WorldItem)> = world_ref
        .imports
        .iter()
        .map(|(k, v)| (resolve.name_world_key(k), k.clone(), v.clone()))
        .collect();
    imports.sort_by(|a, b| a.0.as_bytes().cmp(b.0.as_bytes()));
    let imports = builder.build_world_side(
        imports,
        raw.map(|r| r.imports.as_slice()),
        "import",
        caps.max_imports,
    )?;

    let mut exports: Vec<(String, WorldKey, WorldItem)> = world_ref
        .exports
        .iter()
        .map(|(k, v)| (resolve.name_world_key(k), k.clone(), v.clone()))
        .collect();
    exports.sort_by(|a, b| a.0.as_bytes().cmp(b.0.as_bytes()));
    let exports = builder.build_world_side(
        exports,
        raw.map(|r| r.exports.as_slice()),
        "export",
        caps.max_exports,
    )?;

    let mut surface = builder.finish()?;
    surface.binding = binding.clone();
    surface.imports = imports;
    surface.exports = exports;
    for item in surface.imports.iter().chain(surface.exports.iter()) {
        if let Some(func) = &item.function {
            validate_function_refs(func, &surface.types)?;
        }
        if let Some(ty) = &item.ty {
            validate_type_expr_refs(ty, &surface.types)?;
        }
    }
    Ok(surface)
}

fn package_world_of(resolve: &Resolve, world: WorldId) -> R<(PackageId, PackageCoord, String)> {
    let w = resolve
        .worlds
        .get(world)
        .ok_or_else(|| Reject::new("unresolved_type_reference", "world is out of range"))?;
    let pkg = w
        .package
        .ok_or_else(|| Reject::new("binding_unresolved", "world has no owning package"))?;
    let pname = &resolve
        .packages
        .get(pkg)
        .ok_or_else(|| Reject::new("unresolved_type_reference", "package is out of range"))?
        .name;
    Ok((pkg, PackageCoord::from_name(pname), w.name.clone()))
}

fn parse_expected_contract(
    path: &Path,
    world_arg: Option<&str>,
    cap: usize,
) -> R<(Resolve, WorldId, PackageCoord, String, Vec<u8>)> {
    let raw = read_input_bounded(path, cap).map_err(|error| {
        if error.code == "input_too_large" {
            Reject::new(
                "expected_contract_too_large",
                format!("expected WIT exceeds the bounded read cap {cap}"),
            )
        } else {
            error
        }
    })?;
    let text = std::str::from_utf8(&raw).map_err(|_| {
        Reject::new(
            "expected_contract_invalid",
            "expected WIT is not valid UTF-8",
        )
    })?;
    let mut resolve = Resolve::default();
    let pkg = resolve
        .push_str("expected.wit", text)
        .map_err(|e| Reject::new("expected_contract_invalid", e.to_string()))?;
    let worlds = &resolve.packages[pkg].worlds;
    let world = match world_arg {
        Some(name) => resolve
            .select_world(&[pkg], Some(name))
            .map_err(|e| Reject::new("world_binding_failed", e.to_string()))?,
        None => {
            if worlds.len() != 1 {
                return Err(Reject::new(
                    "world_ambiguous",
                    format!(
                        "expected contract package has {} worlds; --world is required",
                        worlds.len()
                    ),
                ));
            }
            *worlds.values().next().unwrap()
        }
    };
    let (_pkg, coord, world_name) = package_world_of(&resolve, world)?;
    Ok((resolve, world, coord, world_name, raw))
}

fn declaration_package_coord(declaration: &Declaration) -> PackageCoord {
    PackageCoord {
        name: declaration.component.package.clone(),
        version: Some(declaration.component.version.clone()),
    }
}

// ---------------------------------------------------------------------------
// Summaries
// ---------------------------------------------------------------------------

fn type_expr_kind_label(ty: &TypeExpr) -> &'static str {
    match ty {
        TypeExpr::Primitive(_) => "primitive",
        TypeExpr::Id(_) => "type-ref",
        TypeExpr::List(_) => "list",
        TypeExpr::Option(_) => "option",
        TypeExpr::Result { .. } => "result",
        TypeExpr::Tuple(_) => "tuple",
        TypeExpr::Map(_, _) => "map",
        TypeExpr::FixedLengthList(_, _) => "fixed-length-list",
        TypeExpr::Future(_) => "future",
        TypeExpr::Stream(_) => "stream",
        TypeExpr::Handle { .. } => "handle",
    }
}

fn collect_type_expr_stats(ty: &TypeExpr, stats: &mut BTreeMap<String, usize>) {
    *stats.entry(type_expr_kind_label(ty).to_string()).or_insert(0) += 1;
    match ty {
        TypeExpr::Primitive(_) | TypeExpr::Id(_) => {}
        TypeExpr::List(t) | TypeExpr::Option(t) | TypeExpr::FixedLengthList(t, _) => {
            collect_type_expr_stats(t, stats)
        }
        TypeExpr::Future(t) | TypeExpr::Stream(t) => {
            if let Some(t) = t {
                collect_type_expr_stats(t, stats);
            }
        }
        TypeExpr::Result { ok, err } => {
            if let Some(t) = ok {
                collect_type_expr_stats(t, stats);
            }
            if let Some(t) = err {
                collect_type_expr_stats(t, stats);
            }
        }
        TypeExpr::Tuple(items) => {
            for t in items {
                collect_type_expr_stats(t, stats);
            }
        }
        TypeExpr::Map(k, v) => {
            collect_type_expr_stats(k, stats);
            collect_type_expr_stats(v, stats);
        }
        TypeExpr::Handle { .. } => {}
    }
}

fn named_kind_label(kind: &TypeKind) -> &'static str {
    match kind {
        TypeKind::Record(_) => "record",
        TypeKind::Resource => "resource",
        TypeKind::Handle { .. } => "handle",
        TypeKind::Flags(_) => "flags",
        TypeKind::Tuple(_) => "tuple",
        TypeKind::Variant(_) => "variant",
        TypeKind::Enum(_) => "enum",
        TypeKind::Option(_) => "option",
        TypeKind::Result { .. } => "result",
        TypeKind::List(_) => "list",
        TypeKind::Map(_, _) => "map",
        TypeKind::FixedLengthList(_, _) => "fixed-length-list",
        TypeKind::Alias(_) => "alias",
        TypeKind::Future(_) => "future",
        TypeKind::Stream(_) => "stream",
    }
}

fn function_summary(f: &FunctionModel) -> Value {
    json!({
        "name": f.name,
        "kind": f.kind_label,
        "kind_tag": f.kind_tag,
        "async": f.async_,
        "resource_ref": f.resource,
        "params": f.params.iter().map(|p| json!({"name": p.name, "type": type_expr_kind_label(&p.ty)})).collect::<Vec<_>>(),
        "result_present": f.result.is_some(),
    })
}

fn surface_summary(surface: &Surface) -> Value {
    let mut named_kind_counts: BTreeMap<String, usize> = BTreeMap::new();
    let mut expr_stats: BTreeMap<String, usize> = BTreeMap::new();
    let mut resource_count = 0usize;
    let mut handle_counts = BTreeMap::new();
    let mut resources = Vec::new();
    let mut type_summaries = Vec::new();
    for (idx, t) in surface.types.iter().enumerate() {
        let id = (idx + 1) as u32;
        *named_kind_counts
            .entry(named_kind_label(&t.kind).to_string())
            .or_insert(0) += 1;
        match &t.kind {
            TypeKind::Resource => {
                resource_count += 1;
                let mut methods: Vec<Value> = surface
                    .resource_methods
                    .get(&id)
                    .map(|ms| {
                        ms.iter()
                            .map(|m| {
                                json!({
                                    "name": m.name,
                                    "kind": m.kind_label,
                                    "kind_tag": m.kind_tag,
                                    "async": m.async_,
                                })
                            })
                            .collect()
                    })
                    .unwrap_or_default();
                methods.sort_by(|a, b| {
                    a["name"]
                        .as_str()
                        .unwrap_or("")
                        .as_bytes()
                        .cmp(b["name"].as_str().unwrap_or("").as_bytes())
                });
                resources.push(json!({
                    "id": id,
                    "name": t.name,
                    "owner": t.owner.label(),
                    "methods": methods,
                }));
            }
            TypeKind::Handle { kind, .. } => {
                *handle_counts
                    .entry(if kind == &HandleKind::Own { "own" } else { "borrow" }.to_string())
                    .or_insert(0) += 1;
            }
            TypeKind::Record(fields) => {
                for f in fields {
                    collect_type_expr_stats(&f.ty, &mut expr_stats);
                }
            }
            TypeKind::Tuple(items) => {
                for ty in items {
                    collect_type_expr_stats(ty, &mut expr_stats);
                }
            }
            TypeKind::Variant(cases) => {
                for c in cases {
                    if let Some(ty) = &c.ty {
                        collect_type_expr_stats(ty, &mut expr_stats);
                    }
                }
            }
            TypeKind::Option(ty)
            | TypeKind::List(ty)
            | TypeKind::Alias(ty)
            | TypeKind::FixedLengthList(ty, _) => collect_type_expr_stats(ty, &mut expr_stats),
            TypeKind::Result { ok, err } => {
                if let Some(ty) = ok {
                    collect_type_expr_stats(ty, &mut expr_stats);
                }
                if let Some(ty) = err {
                    collect_type_expr_stats(ty, &mut expr_stats);
                }
            }
            TypeKind::Map(k, v) => {
                collect_type_expr_stats(k, &mut expr_stats);
                collect_type_expr_stats(v, &mut expr_stats);
            }
            TypeKind::Future(ty) | TypeKind::Stream(ty) => {
                if let Some(ty) = ty {
                    collect_type_expr_stats(ty, &mut expr_stats);
                }
            }
            TypeKind::Flags(_) | TypeKind::Enum(_) => {}
        }
        type_summaries.push(json!({
            "id": id,
            "name": t.name,
            "owner": t.owner.label(),
            "kind": named_kind_label(&t.kind),
        }));
    }

    let mut function_kind_counts: BTreeMap<String, usize> = BTreeMap::new();
    let mut async_functions = 0usize;
    let mut function_total = 0usize;
    let mut functions = Vec::new();
    for item in surface
        .interfaces
        .iter()
        .flat_map(|i| i.items.iter())
    {
        if let InterfaceItem::Function { func, .. } = item {
            function_total += 1;
            *function_kind_counts
                .entry(func.kind_label.to_string())
                .or_insert(0) += 1;
            if func.async_ {
                async_functions += 1;
            }
            for p in &func.params {
                collect_type_expr_stats(&p.ty, &mut expr_stats);
            }
            if let Some(r) = &func.result {
                collect_type_expr_stats(r, &mut expr_stats);
            }
            functions.push(function_summary(func));
        }
    }
    for item in surface.imports.iter().chain(surface.exports.iter()) {
        if let Some(func) = &item.function {
            function_total += 1;
            *function_kind_counts
                .entry(func.kind_label.to_string())
                .or_insert(0) += 1;
            if func.async_ {
                async_functions += 1;
            }
            for p in &func.params {
                collect_type_expr_stats(&p.ty, &mut expr_stats);
            }
            if let Some(r) = &func.result {
                collect_type_expr_stats(r, &mut expr_stats);
            }
            functions.push(function_summary(func));
        }
    }

    let external_summary = |items: &[ExternalItem]| -> Vec<Value> {
        items
            .iter()
            .map(|item| {
                json!({
                    "name": item.name,
                    "kind": item.kind.as_str(),
                    "implements": item.implements,
                    "version_suffix": item.version_suffix,
                    "external_id": item.external_id,
                    "name_parts": item.name_parts.as_ref().map(|p| json!({
                        "namespace": p.namespace,
                        "package": p.package,
                        "interface": p.interface,
                        "version": p.version,
                    })),
                    "interface_ref": item.interface_ref,
                    "interface_identity": item.interface_identity.as_ref().map(|i| json!({
                        "name": i.name,
                        "package": i.package.as_ref().map(|p| json!({
                            "name": p.name,
                            "version": p.version,
                        })),
                    })),
                    "function": item.function.as_ref().map(function_summary),
                    "type": item.ty.as_ref().map(|t| json!({"kind": type_expr_kind_label(t)})),
                })
            })
            .collect()
    };

    json!({
        "imports": external_summary(&surface.imports),
        "exports": external_summary(&surface.exports),
        "import_count": surface.imports.len(),
        "export_count": surface.exports.len(),
        "interface_count": surface.interfaces.len(),
        "root_interface_count": surface.interfaces.iter().filter(|i| i.root).count(),
        "interfaces": surface.interfaces.iter().enumerate().map(|(idx, i)| json!({
            "id": idx + 1,
            "name": i.name,
            "package": i.package.as_ref().map(|p| json!({"name": p.name, "version": p.version})),
            "root": i.root,
            "function_count": i.items.iter().filter(|x| matches!(x, InterfaceItem::Function { .. })).count(),
            "type_count": i.items.iter().filter(|x| matches!(x, InterfaceItem::Type { .. })).count(),
        })).collect::<Vec<_>>(),
        "type_count": surface.types.len(),
        "named_type_kind_counts": named_kind_counts,
        "type_expression_counts": expr_stats,
        "resource_count": resource_count,
        "resources": resources,
        "handle_counts": handle_counts,
        "function_count": function_total,
        "function_kind_counts": function_kind_counts,
        "async_function_count": async_functions,
        "functions": functions,
        "types": type_summaries,
    })
}

fn all_parser_type_ids(resolve: &Resolve) -> Value {
    let mut items = Vec::new();
    for (id, td) in resolve.types.iter() {
        let owner = match td.owner {
            TypeOwner::None => "none".to_string(),
            TypeOwner::World(_) => "world".to_string(),
            TypeOwner::Interface(i) => format!("interface-{}", i.index()),
        };
        items.push(json!({
            "parser_id": id.index(),
            "name": td.name,
            "kind": td.kind.as_str(),
            "owner": owner,
        }));
    }
    json!({
        "note": "all wit-parser Arena TypeIds are debug-only and are not digest input",
        "types": items,
    })
}

fn parser_debug(surface: &Surface) -> Value {
    json!({
        "note": "parser internal ids are debug-only and are not digest input",
        "type_ids": surface.parser_type_ids.iter().map(|p| json!({"name": p.name, "owner": p.owner, "parser_id": p.parser_id})).collect::<Vec<_>>(),
        "interface_ids": surface.parser_interface_ids.iter().map(|p| json!({"name": p.name, "parser_id": p.parser_id})).collect::<Vec<_>>(),
    })
}

fn binding_json(binding: &Binding) -> Value {
    json!({
        "source": binding.source,
        "package": binding.package.name,
        "package_version": binding.package.version,
        "world": binding.world,
        "abi_version": binding.abi_version(),
    })
}

fn base_result(input_sha: Option<String>, cli: &Cli) -> Value {
    json!({
        "schema_id": "v29-dig-surface-result-v1",
        "status": "ok",
        "profile_version": cli.profile,
        "surface_model_version": cli.model_version,
        "digest_domain": String::from_utf8_lossy(DIGEST_DOMAIN),
        "input_sha256": input_sha,
        "mode": cli.mode,
        "parser_coordinate_id": cli.parser_coordinate_id,
        "parser_coordinate": cli.parser_coordinate,
        "parser": {
            "resolver": RESOLVER_NAME,
            "resolver_version": env!("CARGO_PKG_VERSION"),
            "wit_parser": WIT_PARSER_VERSION,
            "wasmparser": WASMPARSER_VERSION,
            "rustc_requirement": "1.99.1",
        },
        "canonical_encoding": {
            "magic": "V29ASYN",
            "model_version": MODEL_VERSION,
            "root_tag": 1,
            "framing": "SHA-256(domain || 0x00 || canonical_payload)",
            "strings": "u32 big-endian length + raw UTF-8 bytes",
            "counts_and_indices": "u32 big-endian",
            "option": "u8 presence flag",
            "named_sets": "sorted by raw UTF-8 bytes",
            "semantic_order": "preserved (record fields, variant/enum/flags/tuple/params)",
            "unicode_normalization": "none",
            "type_references": "deterministic traversal renumbering; parser ids excluded",
        },
    })
}

fn write_outputs(cli: &Cli, value: &Value, canonical: Option<&[u8]>) -> R<()> {
    let text = serde_json::to_string_pretty(value)
        .map_err(|e| Reject::new("internal_error", e.to_string()))?;
    if let Some(path) = &cli.out_json {
        fs::write(path, format!("{text}\n"))
            .map_err(|e| Reject::new("output_write_failed", e.to_string()))?;
    }
    if let (Some(path), Some(bytes)) = (&cli.out_canonical, canonical) {
        fs::write(path, bytes).map_err(|e| Reject::new("output_write_failed", e.to_string()))?;
    }
    println!("{text}");
    Ok(())
}

// ---------------------------------------------------------------------------
// Main
// ---------------------------------------------------------------------------

fn run_version() -> R<()> {
    let v = json!({
        "schema_id": "v29-dig-surface-resolver-version-v1",
        "resolver": RESOLVER_NAME,
        "resolver_version": env!("CARGO_PKG_VERSION"),
        "profile_version": PROFILE_VERSION,
        "surface_model_version": MODEL_VERSION,
        "digest_domain": String::from_utf8_lossy(DIGEST_DOMAIN),
        "contract_id": ASYNC_CONTRACT_ID,
        "package": ASYNC_PACKAGE,
        "version": ASYNC_VERSION,
        "world": ASYNC_WORLD,
        "imports": ASYNC_IMPORTS,
        "exports": ASYNC_EXPORTS,
        "capabilities": ASYNC_CAPABILITIES,
        "canonical_magic": String::from_utf8_lossy(MODEL_MAGIC),
        "parser_coordinate": PARSER_COORDINATE,
        "cargo_lock_sha256": CARGO_LOCK_SHA256,
        "wit_parser": WIT_PARSER_VERSION,
        "wasmparser": WASMPARSER_VERSION,
        "digest_domains": {
            "surface": String::from_utf8_lossy(DIGEST_DOMAIN),
            "expected_wit": String::from_utf8_lossy(EXPECTED_WIT_DOMAIN),
            "section": "v29-wasm-async-admission-profile-v1/section",
            "admission_context": "v29-wasm-async-admission-profile-v1/admission-context",
        },
        "validator_features": ALLOWED_VALIDATOR_FEATURES.iter().map(|(name, _)| *name).collect::<Vec<_>>(),
        "admitted_export_count": ASYNC_EXPORTS.len(),
        "admitted_import_count": ASYNC_IMPORTS.len(),
    });
    println!(
        "{}",
        serde_json::to_string_pretty(&v)
            .map_err(|e| Reject::new("internal_error", e.to_string()))?
    );
    Ok(())
}

fn read_input_bounded(path: &Path, cap: usize) -> R<Vec<u8>> {
    let file = fs::File::open(path).map_err(|e| Reject::new("input_unreadable", e.to_string()))?;
    let mut bytes = Vec::new();
    file.take((cap as u64) + 1)
        .read_to_end(&mut bytes)
        .map_err(|e| Reject::new("input_unreadable", e.to_string()))?;
    if bytes.len() > cap {
        return Err(Reject::new(
            "input_too_large",
            format!("input exceeds cap {cap}; artifact digest omitted"),
        ));
    }
    Ok(bytes)
}


// ---------------------------------------------------------------------------
// Async profile guards
// ---------------------------------------------------------------------------

fn ensure_async_raw(raw: &RawSurface) -> R<()> {
    for item in &raw.imports {
        if item.name.starts_with("wasi:") {
            return Err(Reject::new(
                "wasi_import_forbidden",
                format!("import `{}` requests a WASI interface", item.name),
            ));
        }
        if item.kind != RawKind::Func {
            return Err(Reject::new(
                "external_kind_not_allowed",
                format!("import `{}` is not a function import", item.name),
            ));
        }
        if !ASYNC_IMPORTS.contains(&item.name.as_str()) {
            return Err(Reject::new(
                "import_not_allowed",
                format!("import `{}` is outside the async import allowlist", item.name),
            ));
        }
        if item.implements.is_some() || item.version_suffix.is_some() || item.external_id.is_some()
        {
            return Err(Reject::new(
                "qualified_external_name_forbidden",
                format!(
                    "import `{}` carries an implements/version/external-id qualifier",
                    item.name
                ),
            ));
        }
    }
    for item in &raw.exports {
        if item.name.starts_with("wasi:") {
            return Err(Reject::new(
                "export_not_allowed",
                format!("export `{}` names a WASI interface", item.name),
            ));
        }
        if item.kind != RawKind::Func {
            return Err(Reject::new(
                "external_kind_not_allowed",
                format!("export `{}` is not a function export", item.name),
            ));
        }
        if !ASYNC_EXPORTS.contains(&item.name.as_str()) {
            return Err(Reject::new(
                "export_not_allowed",
                format!("export `{}` is outside the async export allowlist", item.name),
            ));
        }
        if item.implements.is_some() || item.version_suffix.is_some() || item.external_id.is_some()
        {
            return Err(Reject::new(
                "qualified_external_name_forbidden",
                format!(
                    "export `{}` carries an implements/version/external-id qualifier",
                    item.name
                ),
            ));
        }
    }
    Ok(())
}

fn async_type_expr_ok(
    ty: &TypeExpr,
    allow_async_outer: bool,
    types: &[NamedType],
    depth: usize,
) -> R<()> {
    if depth > 64 {
        return Err(Reject::new(
            "nested_async_type_forbidden",
            "async type nesting exceeds the admission depth bound",
        ));
    }
    match ty {
        TypeExpr::Primitive(Prim::String) => Err(Reject::new(
            "string_forbidden",
            "the async admission profile forbids string types anywhere in the surface",
        )),
        TypeExpr::Primitive(_) => Ok(()),
        TypeExpr::Id(id) => {
            let named = types.get((*id as usize).saturating_sub(1)).ok_or_else(|| {
                Reject::new(
                    "unresolved_type_reference",
                    format!("named type reference {id} is out of range"),
                )
            })?;
            async_type_kind_ok(&named.kind, allow_async_outer, types, depth + 1)
        }
        TypeExpr::List(t) | TypeExpr::Option(t) | TypeExpr::FixedLengthList(t, _) => {
            async_type_expr_ok(t, false, types, depth + 1)
        }
        TypeExpr::Future(t) | TypeExpr::Stream(t) => {
            if !allow_async_outer {
                return Err(Reject::new(
                    "nested_async_type_forbidden",
                    "future/stream may only appear at the outermost parameter or result position",
                ));
            }
            match t {
                Some(inner) => async_type_expr_ok(inner, false, types, depth + 1),
                None => Ok(()),
            }
        }
        TypeExpr::Result { ok, err } => {
            if let Some(t) = ok {
                async_type_expr_ok(t, false, types, depth + 1)?;
            }
            if let Some(t) = err {
                async_type_expr_ok(t, false, types, depth + 1)?;
            }
            Ok(())
        }
        TypeExpr::Tuple(items) => {
            for item in items {
                async_type_expr_ok(item, false, types, depth + 1)?;
            }
            Ok(())
        }
        TypeExpr::Map(k, v) => {
            async_type_expr_ok(k, false, types, depth + 1)?;
            async_type_expr_ok(v, false, types, depth + 1)
        }
        TypeExpr::Handle { .. } => Err(Reject::new(
            "resource_forbidden",
            "the async admission profile forbids resources and handles",
        )),
    }
}

fn async_type_kind_ok(
    kind: &TypeKind,
    allow_async_outer: bool,
    types: &[NamedType],
    depth: usize,
) -> R<()> {
    if depth > 64 {
        return Err(Reject::new(
            "nested_async_type_forbidden",
            "async type nesting exceeds the admission depth bound",
        ));
    }
    match kind {
        TypeKind::Resource | TypeKind::Handle { .. } => Err(Reject::new(
            "resource_forbidden",
            "the async admission profile forbids resources and handles",
        )),
        TypeKind::Record(fields) => {
            for field in fields {
                async_type_expr_ok(&field.ty, false, types, depth + 1)?;
            }
            Ok(())
        }
        TypeKind::Flags(_) | TypeKind::Enum(_) => Ok(()),
        TypeKind::Tuple(items) => {
            for item in items {
                async_type_expr_ok(item, false, types, depth + 1)?;
            }
            Ok(())
        }
        TypeKind::Variant(cases) => {
            for case in cases {
                if let Some(ty) = &case.ty {
                    async_type_expr_ok(ty, false, types, depth + 1)?;
                }
            }
            Ok(())
        }
        TypeKind::Option(t) | TypeKind::List(t) | TypeKind::Alias(t) | TypeKind::FixedLengthList(t, _) => {
            async_type_expr_ok(t, false, types, depth + 1)
        }
        TypeKind::Result { ok, err } => {
            if let Some(t) = ok {
                async_type_expr_ok(t, false, types, depth + 1)?;
            }
            if let Some(t) = err {
                async_type_expr_ok(t, false, types, depth + 1)?;
            }
            Ok(())
        }
        TypeKind::Map(k, v) => {
            async_type_expr_ok(k, false, types, depth + 1)?;
            async_type_expr_ok(v, false, types, depth + 1)
        }
        TypeKind::Future(t) | TypeKind::Stream(t) => {
            if !allow_async_outer {
                return Err(Reject::new(
                    "nested_async_type_forbidden",
                    "future/stream may only appear at the outermost parameter or result position",
                ));
            }
            match t {
                Some(inner) => async_type_expr_ok(inner, false, types, depth + 1),
                None => Ok(()),
            }
        }
    }
}

fn ensure_async_surface(surface: &Surface) -> R<()> {
    if surface.binding.package.name != ASYNC_PACKAGE
        || surface.binding.package.version.as_deref() != Some(ASYNC_VERSION)
        || surface.binding.world != ASYNC_WORLD
    {
        return Err(Reject::new(
            "component_identity_mismatch",
            format!(
                "async admission requires {}@{}#{}; found {}",
                ASYNC_PACKAGE,
                ASYNC_VERSION,
                ASYNC_WORLD,
                surface.binding.abi_version()
            ),
        ));
    }
    if !surface.interfaces.is_empty() {
        return Err(Reject::new(
            "external_kind_not_allowed",
            "async admission forbids interface imports/exports",
        ));
    }
    let imports: Vec<&str> = surface.imports.iter().map(|item| item.name.as_str()).collect();
    if imports != ASYNC_IMPORTS {
        return Err(Reject::new(
            "imports_mismatch",
            format!("async import surface is {imports:?}, expected {ASYNC_IMPORTS:?}"),
        ));
    }
    let exports: Vec<&str> = surface.exports.iter().map(|item| item.name.as_str()).collect();
    if exports != ASYNC_EXPORTS {
        return Err(Reject::new(
            "exports_mismatch",
            format!("async export surface is {exports:?}, expected {ASYNC_EXPORTS:?}"),
        ));
    }
    for (side, item) in surface
        .imports
        .iter()
        .map(|item| ("import", item))
        .chain(surface.exports.iter().map(|item| ("export", item)))
    {
        if item.kind != ExternalKind::Func {
            return Err(Reject::new(
                "external_kind_not_allowed",
                format!("{side} `{}` is not a function", item.name),
            ));
        }
        let func = item.function.as_ref().ok_or_else(|| {
            Reject::new(
                "external_surface_mismatch",
                format!("{side} `{}` has no function model", item.name),
            )
        })?;
        if !func.async_ {
            return Err(Reject::new(
                "async_required",
                format!("{side} `{}` is not an async function", item.name),
            ));
        }
        if func.kind_tag != 2 {
            return Err(Reject::new(
                "function_kind_not_allowed",
                format!(
                    "{side} `{}` has function kind tag {}; only freestanding async functions are admitted",
                    item.name, func.kind_tag
                ),
            ));
        }
        if func.resource.is_some() {
            return Err(Reject::new(
                "resource_forbidden",
                format!("{side} `{}` is a resource method", item.name),
            ));
        }
        for param in &func.params {
            async_type_expr_ok(&param.ty, true, &surface.types, 0)?;
        }
        if let Some(result) = &func.result {
            async_type_expr_ok(result, true, &surface.types, 0)?;
        }
    }
    for ty in &surface.types {
        async_type_kind_ok(&ty.kind, true, &surface.types, 0)?;
    }
    Ok(())
}

const ALLOWED_VALIDATOR_FEATURES: [(&str, WasmFeatures); 10] = [
    ("mutable-global", WasmFeatures::MUTABLE_GLOBAL),
    ("saturating-float-to-int", WasmFeatures::SATURATING_FLOAT_TO_INT),
    ("sign-extension", WasmFeatures::SIGN_EXTENSION),
    ("reference-types", WasmFeatures::REFERENCE_TYPES),
    ("multi-value", WasmFeatures::MULTI_VALUE),
    ("bulk-memory", WasmFeatures::BULK_MEMORY),
    ("simd", WasmFeatures::SIMD),
    ("floats", WasmFeatures::FLOATS),
    ("component-model", WasmFeatures::COMPONENT_MODEL),
    ("cm-async", WasmFeatures::CM_ASYNC),
];

fn validator_features(forward: bool) -> WasmFeatures {
    // Explicit bit whitelist: nothing outside the E3-proven set is enabled.
    let mut features = WasmFeatures::empty();
    for (_, bit) in ALLOWED_VALIDATOR_FEATURES {
        features.insert(bit);
    }
    if forward {
        // Only used to classify a forward-builtin failure. Admission runs the
        // same whitelist without this bit and rejects as unqualified.
        features.insert(WasmFeatures::CM_FORWARD);
    }
    features
}

fn classify_validation_error(text: &str) -> &'static str {
    if text.contains("stackful") {
        "stackful_abi_forbidden"
    } else if text.contains("stack switching") || text.contains("stack-switching") {
        "stack_switching_forbidden"
    } else {
        "component_validation_failed"
    }
}

fn validate_structure(bytes: &[u8]) -> R<()> {
    let mut validator = Validator::new_with_features(validator_features(true));
    validator.validate_all(bytes).map(|_| ()).map_err(|error| {
        let text = error.to_string();
        Reject::new(classify_validation_error(&text), text)
    })
}

fn ensure_capability_qualified(bytes: &[u8]) -> R<()> {
    let mut validator = Validator::new_with_features(validator_features(false));
    validator.validate_all(bytes).map(|_| ()).map_err(|error| {
        let text = error.to_string();
        if text.contains("forward") {
            Reject::new(
                "async_builtin_not_qualified",
                "the component uses future.forward/stream.forward; 0E/0P did not qualify that \
                 builtin, so async admission fails closed instead of assuming the engine supports it",
            )
        } else {
            Reject::new(classify_validation_error(&text), text)
        }
    })
}

fn validate_cli(cli: &Cli) -> R<()> {
    if cli.mode != "surface" && cli.mode != "expected" && cli.mode != "admit-async" {
        return Err(Reject::new(
            "usage",
            format!("unsupported --mode `{}`", cli.mode),
        ));
    }
    if cli.embedded != "auto" && cli.embedded != "require" && cli.embedded != "ignore" {
        return Err(Reject::new(
            "usage",
            format!("unsupported --embedded `{}`", cli.embedded),
        ));
    }
    if cli.caps.max_input_bytes > MAX_COMPONENT_BYTES {
        return Err(Reject::new(
            "input_cap_exceeds_contract",
            format!(
                "--max-input-bytes {} exceeds the contract ceiling {}",
                cli.caps.max_input_bytes, MAX_COMPONENT_BYTES
            ),
        ));
    }
    if cli.profile != PROFILE_VERSION {
        return Err(Reject::new(
            "unsupported_profile",
            format!("profile `{}` is not supported", cli.profile),
        ));
    }
    if cli.model_version != MODEL_VERSION {
        return Err(Reject::new(
            "unsupported_surface_model_version",
            format!("surface model version {} is not supported", cli.model_version),
        ));
    }
    if cli.parser_coordinate != supported_parser_coordinate() {
        return Err(Reject::new(
            "unsupported_parser_coordinate",
            format!(
                "parser coordinate `{}` is not supported by this resolver; expected `{}`",
                cli.parser_coordinate,
                supported_parser_coordinate()
            ),
        ));
    }
    Ok(())
}

fn run_expected(cli: &Cli) -> R<()> {
    let path = cli.expected_wit.as_ref().ok_or_else(|| {
        Reject::new(
            "expected_contract_required",
            "expected mode requires --expected-wit",
        )
    })?;
    let (resolve, world, pkg, world_name, raw_wit) =
        parse_expected_contract(path, cli.world.as_deref(), cli.caps.max_input_bytes)?;
    let binding = Binding {
        package: pkg.clone(),
        world: world_name.clone(),
        source: "expected".to_string(),
    };
    if let Some(req) = &cli.require_abi {
        if binding.abi_version() != *req {
            return Err(Reject::new(
                "abi_not_admitted",
                format!(
                    "binding ABI {} does not equal required ABI {}",
                    binding.abi_version(),
                    req
                ),
            ));
        }
    }
    if let Some(req) = &cli.require_world {
        if binding.world != *req {
            return Err(Reject::new(
                "abi_not_admitted",
                format!(
                    "binding world {} does not equal required world {}",
                    binding.world, req
                ),
            ));
        }
    }
    let surface = build_surface(&resolve, world, &binding, &cli.caps, None)?;
    ensure_async_surface(&surface)?;
    let payload = encode_surface(&surface, &cli.caps)?;
    let digest = surface_digest(&payload);
    let mut framed = EXPECTED_WIT_DOMAIN.to_vec();
    framed.push(0);
    framed.extend_from_slice(&raw_wit);
    let mut result = base_result(None, cli);
    result["status"] = json!("ok");
    result["surface_digest"] = json!(digest);
    result["canonical_payload_sha256"] = json!(sha256_hex(&payload));
    result["canonical_payload_len"] = json!(payload.len());
    result["binding"] = binding_json(&binding);
    result["binding_note"] = json!("expected contract provides coordinates");
    result["binding_sufficient_for_admission"] = json!(false);
    result["coordinates_agree"] = json!(false);
    result["expected_wit_source_sha256"] = json!(sha256_hex(&raw_wit));
    result["expected_wit_source_digest"] = json!(sha256_hex(&framed));
    result["expected_wit_size"] = json!(raw_wit.len());
    result["expected_contract"] = json!({
        "provided": true,
        "package": pkg.name,
        "package_version": pkg.version,
        "world": world_name,
        "surface_match": true,
        "surface_digest": digest,
    });
    result["surface"] = surface_summary(&surface);
    result["node_count"] = json!(surface.node_count);
    result["require_abi"] = json!(cli.require_abi);
    result["require_world"] = json!(cli.require_world);
    write_outputs(cli, &result, Some(&payload))
}

fn run_resolve(cli: &Cli) -> R<()> {
    validate_cli(cli)?;
    if cli.mode == "expected" {
        return run_expected(cli);
    }
    let input = cli
        .input
        .as_ref()
        .ok_or_else(|| Reject::new("usage", "--input is required"))?;
    let bytes = read_input_bounded(input, cli.caps.max_input_bytes)?;
    let input_sha = sha256_hex(&bytes);
    if cli.mode != "surface" && cli.mode != "admit-async" {
        return Err(Reject::new(
            "usage",
            format!("unsupported --mode `{}`", cli.mode),
        ));
    }
    if cli.embedded != "auto" && cli.embedded != "require" && cli.embedded != "ignore" {
        return Err(Reject::new(
            "usage",
            format!("unsupported --embedded `{}`", cli.embedded),
        ));
    }
    if cli.caps.max_input_bytes > MAX_COMPONENT_BYTES {
        return Err(Reject::new(
            "usage",
            format!(
                "--max-input-bytes {} exceeds contractual ceiling {}",
                cli.caps.max_input_bytes, MAX_COMPONENT_BYTES
            ),
        ));
    }
    if cli.profile != PROFILE_VERSION {
        return Err(Reject::new(
            "unsupported_profile",
            format!("profile `{}` is not supported", cli.profile),
        ));
    }
    if cli.model_version != MODEL_VERSION {
        return Err(Reject::new(
            "unsupported_surface_model_version",
            format!("surface model version {} is not supported", cli.model_version),
        ));
    }
    if cli.parser_coordinate != supported_parser_coordinate() {
        return Err(Reject::new(
            "unsupported_parser_coordinate",
            format!(
                "parser coordinate `{}` is not supported by this resolver; expected `{}`",
                cli.parser_coordinate,
                supported_parser_coordinate()
            ),
        ));
    }
    let raw = scan_component(&bytes)?;
    ensure_async_raw(&raw)?;
    validate_structure(&bytes)?;

    let decoded = decode(&bytes).map_err(|e| {
        Reject::new(
            "component_decode_error",
            format!("resolved component graph could not be decoded: {e:#}"),
        )
    })?;
    let (resolve, world) = match decoded {
        DecodedWasm::Component(resolve, world) => (resolve, world),
        DecodedWasm::WitPackage(_, _) => {
            return Err(Reject::new(
                "not_a_component",
                "input decoded as a WIT package, not a component",
            ))
        }
    };
    let (synthesized_pkg, _synth_coord, synthesized_world) = package_world_of(&resolve, world)?;

    let mut embedded: Option<Declaration> = None;
    if cli.embedded != "ignore" {
        match raw.embedded_sections.len() {
            0 => {
                if cli.embedded == "require" {
                    return Err(Reject::new(
                        "missing_component_declaration",
                        "component has no pgagent:component custom section",
                    ));
                }
            }
            1 => {
                embedded = Some(
                    parse_declaration(&raw.embedded_sections[0], &cli.profile)
                        .map_err(|e| Reject::new(e.code, e.detail))?,
                );
            }
            n => {
                return Err(Reject::new(
                    "duplicate_component_declaration",
                    format!("component has {n} pgagent:component custom sections"),
                ));
            }
        }
    }

    let expected = match &cli.expected_wit {
        Some(path) => Some(parse_expected_contract(
            path,
            cli.world.as_deref(),
            cli.caps.max_input_bytes,
        )?),
        None => None,
    };

    let (binding, binding_note) = match (&embedded, &expected) {
        (Some(declaration), Some((_, _, x_pkg, x_world, _x_raw))) => {
            let e_pkg = declaration_package_coord(declaration);
            let e_world = &declaration.component.world;
            if e_pkg != *x_pkg || e_world != x_world {
                return Err(Reject::new(
                    "binding_conflict",
                    format!(
                        "embedded declaration {}#{} conflicts with expected contract {}#{}",
                        e_pkg.abi_version(),
                        e_world,
                        x_pkg.abi_version(),
                        x_world
                    ),
                ));
            }
            (
                Binding {
                    package: x_pkg.clone(),
                    world: x_world.clone(),
                    source: "embedded+expected".to_string(),
                },
                "embedded declaration and expected contract agree".to_string(),
            )
        }
        (Some(declaration), None) => (
            Binding {
                package: declaration_package_coord(declaration),
                world: declaration.component.world.clone(),
                source: "embedded".to_string(),
            },
            "embedded declaration provides coordinates".to_string(),
        ),
        (None, Some((_, _, x_pkg, x_world, _x_raw))) => (
            Binding {
                package: x_pkg.clone(),
                world: x_world.clone(),
                source: "expected".to_string(),
            },
            "expected contract provides coordinates".to_string(),
        ),
        (None, None) => {
            return Err(Reject::new(
                "binding_unresolved",
                "no embedded declaration and no expected contract; package/world binding is unresolved",
            ))
        }
    };
    if cli.mode == "admit-async" && binding.package.version.is_none() {
        return Err(Reject::new(
            "package_version_missing",
            "admit-async requires a bound package version",
        ));
    }
    if cli.mode == "admit-async"
        && (binding.package.name != ASYNC_PACKAGE
            || binding.package.version.as_deref() != Some(ASYNC_VERSION)
            || binding.world != ASYNC_WORLD)
    {
        return Err(Reject::new(
            "component_identity_mismatch",
            format!(
                "admit-async requires {}@{}#{}",
                ASYNC_PACKAGE, ASYNC_VERSION, ASYNC_WORLD
            ),
        ));
    }
    if let Some(req) = &cli.require_abi {
        if binding.abi_version() != *req {
            return Err(Reject::new(
                "abi_not_admitted",
                format!(
                    "binding ABI {} does not equal required ABI {}",
                    binding.abi_version(),
                    req
                ),
            ));
        }
    }
    if let Some(req) = &cli.require_world {
        if binding.world != *req {
            return Err(Reject::new(
                "abi_not_admitted",
                format!(
                    "binding world {} does not equal required world {}",
                    binding.world, req
                ),
            ));
        }
    }

    let surface = build_surface(&resolve, world, &binding, &cli.caps, Some(&raw))?;
    ensure_async_surface(&surface)?;
    let payload = encode_surface(&surface, &cli.caps)?;
    let payload_sha = sha256_hex(&payload);
    let digest = surface_digest(&payload);

    let mut embedded_json = json!({
        "present": !raw.embedded_sections.is_empty(),
        "section_name": DECLARATION_SECTION_NAME,
        "section_count": raw.embedded_sections.len(),
        "decoded": embedded.is_some(),
    });
    let mut embedded_match = None;
    if let Some(declaration) = &embedded {
        let actual_imports: Vec<String> = surface.imports.iter().map(|item| item.name.clone()).collect();
        let actual_exports: Vec<String> = surface.exports.iter().map(|item| item.name.clone()).collect();
        if declaration.imports != actual_imports {
            return Err(Reject::new(
                "imports_mismatch",
                "declaration imports do not equal the sorted actual resolved import names",
            ));
        }
        if declaration.exports != actual_exports {
            return Err(Reject::new(
                "exports_mismatch",
                "declaration exports do not equal the sorted actual resolved export names",
            ));
        }
        embedded_match = Some(true);
        embedded_json = json!({
            "present": true,
            "section_name": DECLARATION_SECTION_NAME,
            "section_count": raw.embedded_sections.len(),
            "decoded": true,
            "schema": declaration.schema,
            "schema_version": declaration.schema_version,
            "profile": declaration.profile,
            "package": declaration.component.package,
            "package_version": declaration.component.version,
            "world": declaration.component.world,
            "abi_coordinate": declaration.component.abi_coordinate(),
            "imports": declaration.imports,
            "exports": declaration.exports,
            "capabilities": declaration.capabilities,
            "canonical": true,
            "declaration_sha256": sha256_hex(&raw.embedded_sections[0]),
            "surface_match": true,
            "surface_match_scope": "binding plus exact sorted top-level import/export names; full semantics checked against expected WIT",
        });
    }

    let mut expected_json = json!({
        "provided": expected.is_some(),
    });
    let mut expected_match = None;
    if let Some((x_resolve, x_world, x_pkg, x_world_name, x_raw)) = &expected {
        let x_binding = Binding {
            package: x_pkg.clone(),
            world: x_world_name.clone(),
            source: "expected".to_string(),
        };
        let x_surface = build_surface(x_resolve, *x_world, &x_binding, &cli.caps, None)?;
        let x_payload = encode_surface(&x_surface, &cli.caps)?;
        let matched = x_payload == payload;
        expected_match = Some(matched);
        let mut framed = EXPECTED_WIT_DOMAIN.to_vec();
        framed.push(0);
        framed.extend_from_slice(x_raw);
        expected_json = json!({
            "provided": true,
            "package": x_pkg.name,
            "package_version": x_pkg.version,
            "world": x_world_name,
            "surface_match": matched,
            "surface_digest": surface_digest(&x_payload),
            "expected_wit_source_sha256": sha256_hex(x_raw),
            "expected_wit_source_digest": sha256_hex(&framed),
            "expected_wit_size": x_raw.len(),
        });
    } else if cli.mode == "admit-async" {
        return Err(Reject::new(
            "expected_contract_required",
            "admit-async mode requires an independently frozen expected WIT contract",
        ));
    }

    let coordinates_agree = match (&embedded, &expected) {
        (Some(declaration), Some((_, _, x_pkg, x_world, _x_raw))) => {
            declaration_package_coord(declaration) == *x_pkg && declaration.component.world == *x_world
        }
        _ => false,
    };
    let binding_sufficient_for_admission =
        embedded.is_some() && expected.is_some() && coordinates_agree;
    if cli.mode == "admit-async" && embedded.is_none() {
        return Err(Reject::new(
            "missing_component_declaration",
            "admit-async requires a canonical pgagent:component declaration",
        ));
    }
    if cli.mode == "admit-async"
        && embedded
            .as_ref()
            .map(|declaration| declaration.capabilities.as_slice() != ASYNC_CAPABILITIES.as_slice())
            .unwrap_or(false)
    {
        return Err(Reject::new(
            "capabilities_mismatch",
            "async admission requires declaration capabilities [\"invoke\",\"query\"]",
        ));
    }
    if expected_match == Some(false) {
        return Err(Reject::new(
            "expected_contract_mismatch",
            format!(
                "actual surface {} does not match expected contract surface {}",
                digest,
                expected_json
                    .get("surface_digest")
                    .and_then(|v| v.as_str())
                    .unwrap_or("<missing>")
            ),
        ));
    }

    ensure_capability_qualified(&bytes)?;

    let mut result = base_result(Some(input_sha), cli);
    result["status"] = json!("ok");
    result["surface_digest"] = json!(digest);
    result["canonical_payload_sha256"] = json!(payload_sha);
    result["canonical_payload_len"] = json!(payload.len());
    result["binding"] = binding_json(&binding);
    result["binding_note"] = json!(binding_note);
    result["binding_sufficient_for_admission"] = json!(binding_sufficient_for_admission);
    result["coordinates_agree"] = json!(coordinates_agree);
    result["parser_synthesized_coordinates"] = json!({
        "package": resolve.packages[synthesized_pkg].name.to_string(),
        "world": synthesized_world,
        "note": "wit-parser synthesizes root:component/root for components; never used as binding identity",
    });
    result["embedded_declaration"] = embedded_json;
    result["expected_contract"] = expected_json;
    result["surface"] = surface_summary(&surface);
    result["parser_internal_ids"] = parser_debug(&surface);
    result["parser_all_type_ids"] = all_parser_type_ids(&resolve);
    result["node_count"] = json!(surface.node_count);
    result["embedded_surface_match"] = json!(embedded_match);
    result["expected_surface_match"] = json!(expected_match);
    write_outputs(cli, &result, Some(&payload))
}

fn main() {
    let cli = match Cli::parse() {
        Ok(cli) => cli,
        Err(e) => {
            let v = json!({
                "schema_id": "v29-dig-surface-result-v1",
                "status": "rejected",
                "reason_code": e.code,
                "detail": e.detail,
                "surface_digest": Value::Null,
            });
            println!("{}", serde_json::to_string_pretty(&v).unwrap());
            std::process::exit(2);
        }
    };
    let result = if cli.command == "version" {
        run_version()
    } else {
        run_resolve(&cli)
    };
    match result {
        Ok(()) => {}
        Err(e) => {
            let mut v = base_result(None, &cli);
            v["status"] = json!("rejected");
            v["reason_code"] = json!(e.code);
            v["detail"] = json!(e.detail);
            // Keep CLI-provided coordinate metadata if available.
            if let Some(path) = &cli.out_json {
                let _ = fs::write(
                    path,
                    format!("{}\n", serde_json::to_string_pretty(&v).unwrap()),
                );
            }
            println!("{}", serde_json::to_string_pretty(&v).unwrap());
            std::process::exit(2);
        }
    }
}

#[cfg(test)]
mod async_profile_tests {
    use super::*;

    fn nested_list(depth: usize) -> TypeExpr {
        let mut ty = TypeExpr::Primitive(Prim::U32);
        for _ in 0..depth {
            ty = TypeExpr::List(Box::new(ty));
        }
        ty
    }

    fn named(name: &str, kind: TypeKind) -> NamedType {
        NamedType {
            name: name.to_string(),
            owner: Owner::None,
            kind,
        }
    }

    #[test]
    fn alias_cycle_is_rejected() {
        let types = vec![
            named("a", TypeKind::Alias(TypeExpr::Id(2))),
            named("b", TypeKind::Alias(TypeExpr::Id(1))),
        ];
        assert_eq!(
            check_alias_cycles(&types).unwrap_err().code,
            "recursive_alias_cycle"
        );
    }

    #[test]
    fn alias_chain_is_accepted() {
        let types = vec![
            named("a", TypeKind::Alias(TypeExpr::Primitive(Prim::U32))),
            named("b", TypeKind::Alias(TypeExpr::Id(1))),
        ];
        assert!(check_alias_cycles(&types).is_ok());
    }

    #[test]
    fn async_type_depth_bound_is_exact() {
        assert!(async_type_expr_ok(&nested_list(64), false, &[], 0).is_ok());
        assert_eq!(
            async_type_expr_ok(&nested_list(65), false, &[], 0)
                .unwrap_err()
                .code,
            "nested_async_type_forbidden"
        );
    }

    #[test]
    fn nested_future_inside_container_is_rejected() {
        let ty = TypeExpr::List(Box::new(TypeExpr::Future(Some(Box::new(
            TypeExpr::Primitive(Prim::U32),
        )))));
        assert_eq!(
            async_type_expr_ok(&ty, true, &[], 0).unwrap_err().code,
            "nested_async_type_forbidden"
        );
    }

    #[test]
    fn record_field_future_is_rejected() {
        let types = vec![named(
            "container",
            TypeKind::Record(vec![FieldModel {
                name: "f".to_string(),
                ty: TypeExpr::Future(Some(Box::new(TypeExpr::Primitive(Prim::U32)))),
            }]),
        )];
        assert_eq!(
            async_type_kind_ok(&types[0].kind, true, &types, 0)
                .unwrap_err()
                .code,
            "nested_async_type_forbidden"
        );
    }

    #[test]
    fn recursive_record_graph_is_bounded() {
        let types = vec![named(
            "loop",
            TypeKind::Record(vec![FieldModel {
                name: "self".to_string(),
                ty: TypeExpr::Id(1),
            }]),
        )];
        assert_eq!(
            async_type_kind_ok(&types[0].kind, true, &types, 0)
                .unwrap_err()
                .code,
            "nested_async_type_forbidden"
        );
    }

    #[test]
    fn outer_future_is_accepted() {
        let ty = TypeExpr::Future(Some(Box::new(TypeExpr::Primitive(Prim::U32))));
        assert!(async_type_expr_ok(&ty, true, &[], 0).is_ok());
    }
}
