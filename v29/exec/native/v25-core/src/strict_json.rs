//! Strict JSON parsing and canonical encoding for V25 core artifacts.
//!
//! The parser accepts UTF-8 JSON documents whose numbers are safe integers,
//! then normalizes them to the canonical form frozen by the E1 plan: UTF-8
//! without BOM, byte-sorted object keys, compact separators, minimal string
//! escapes, direct non-ASCII output, and no trailing line feed.
//!
//! Depth is counted as the number of nested arrays/objects, with the outermost
//! container at depth 1. `ParseLimits::default()` is a bounded artifact-oriented
//! limit set suitable for conformance artifacts; process wire code should use
//! `ParseLimits::process_invoke_v1()` explicitly.

use std::collections::BTreeMap;
use std::error::Error;
use std::fmt;
use std::str;

pub const SAFE_INTEGER_MAX: i64 = 9_007_199_254_740_991;
pub const SAFE_INTEGER_MIN: i64 = -SAFE_INTEGER_MAX;

/// A JSON integer in the closed safe range `[-(2^53-1), 2^53-1]`.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct SafeInteger(i64);

impl SafeInteger {
    pub const MIN: i64 = SAFE_INTEGER_MIN;
    pub const MAX: i64 = SAFE_INTEGER_MAX;

    pub const fn new(value: i64) -> Option<Self> {
        if value >= SAFE_INTEGER_MIN && value <= SAFE_INTEGER_MAX {
            Some(Self(value))
        } else {
            None
        }
    }

    pub const fn as_i64(self) -> i64 {
        self.0
    }
}

impl fmt::Display for SafeInteger {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(&self.0.to_string())
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct UnsafeIntegerError;

impl fmt::Display for UnsafeIntegerError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str("integer outside JSON safe integer range")
    }
}

impl Error for UnsafeIntegerError {}

impl TryFrom<i64> for SafeInteger {
    type Error = UnsafeIntegerError;

    fn try_from(value: i64) -> Result<Self, Self::Error> {
        Self::new(value).ok_or(UnsafeIntegerError)
    }
}

impl From<SafeInteger> for i64 {
    fn from(value: SafeInteger) -> Self {
        value.as_i64()
    }
}

/// Strict JSON value. There is intentionally no floating-point variant.
pub type JsonObject = BTreeMap<String, JsonValue>;

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum JsonValue {
    Null,
    Bool(bool),
    Integer(SafeInteger),
    String(String),
    Array(Vec<JsonValue>),
    Object(JsonObject),
}

impl JsonValue {
    pub fn canonical_bytes(&self) -> Vec<u8> {
        let mut output = Vec::new();
        write_canonical_value(self, &mut output);
        output
    }

    pub fn canonical_string(&self) -> String {
        String::from_utf8(self.canonical_bytes())
            .expect("canonical JSON output is always valid UTF-8")
    }
}

/// Input and shape limits enforced while parsing untrusted strict JSON.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct ParseLimits {
    pub max_bytes: usize,
    pub max_depth: usize,
    pub max_object_keys: usize,
    pub max_total_keys: usize,
}

impl ParseLimits {
    pub const fn new(
        max_bytes: usize,
        max_depth: usize,
        max_object_keys: usize,
        max_total_keys: usize,
    ) -> Self {
        Self {
            max_bytes,
            max_depth,
            max_object_keys,
            max_total_keys,
        }
    }

    /// Limits frozen for `v25-process-invoke-v1` request frames. The byte cap
    /// is applied to the input bytes passed to the parser, including any wire LF.
    pub const fn process_invoke_v1() -> Self {
        Self::new(1024 * 1024, 64, 1024, 4096)
    }

    /// Bounded limits for local conformance manifests/receipts/coverage files.
    /// These are not a wire contract and do not relax any strict JSON rule.
    pub const fn conformance_artifact() -> Self {
        Self::new(16 * 1024 * 1024, 128, 4096, 65_536)
    }
}

impl Default for ParseLimits {
    fn default() -> Self {
        Self::conformance_artifact()
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ParseErrorKind {
    ByteLimitExceeded,
    ByteOrderMark,
    InvalidUtf8,
    EmptyInput,
    ExpectedValue,
    InvalidLiteral,
    InvalidNumber,
    FloatOrExponent,
    UnsafeInteger,
    NegativeZero,
    UnterminatedString,
    ControlCharacterInString,
    InvalidStringEscape,
    InvalidUnicodeEscape,
    LoneSurrogate,
    ExpectedObjectKey,
    ExpectedColon,
    ExpectedCommaOrEnd,
    DuplicateKey,
    DepthLimitExceeded,
    ObjectKeyLimitExceeded,
    TotalKeyLimitExceeded,
    TrailingCharacters,
}

impl ParseErrorKind {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::ByteLimitExceeded => "byte_limit_exceeded",
            Self::ByteOrderMark => "byte_order_mark",
            Self::InvalidUtf8 => "invalid_utf8",
            Self::EmptyInput => "empty_input",
            Self::ExpectedValue => "expected_value",
            Self::InvalidLiteral => "invalid_literal",
            Self::InvalidNumber => "invalid_number",
            Self::FloatOrExponent => "float_or_exponent",
            Self::UnsafeInteger => "unsafe_integer",
            Self::NegativeZero => "negative_zero",
            Self::UnterminatedString => "unterminated_string",
            Self::ControlCharacterInString => "control_character_in_string",
            Self::InvalidStringEscape => "invalid_string_escape",
            Self::InvalidUnicodeEscape => "invalid_unicode_escape",
            Self::LoneSurrogate => "lone_surrogate",
            Self::ExpectedObjectKey => "expected_object_key",
            Self::ExpectedColon => "expected_colon",
            Self::ExpectedCommaOrEnd => "expected_comma_or_end",
            Self::DuplicateKey => "duplicate_key",
            Self::DepthLimitExceeded => "depth_limit_exceeded",
            Self::ObjectKeyLimitExceeded => "object_key_limit_exceeded",
            Self::TotalKeyLimitExceeded => "total_key_limit_exceeded",
            Self::TrailingCharacters => "trailing_characters",
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ParseError {
    kind: ParseErrorKind,
    offset: usize,
}

impl ParseError {
    const fn new(kind: ParseErrorKind, offset: usize) -> Self {
        Self { kind, offset }
    }

    pub const fn kind(&self) -> ParseErrorKind {
        self.kind
    }

    pub const fn offset(&self) -> usize {
        self.offset
    }
}

impl fmt::Display for ParseError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(
            formatter,
            "strict JSON parse error {} at byte offset {}",
            self.kind.as_str(),
            self.offset
        )
    }
}

impl Error for ParseError {}

pub fn parse_bytes(input: &[u8]) -> Result<JsonValue, ParseError> {
    parse_bytes_with_limits(input, ParseLimits::default())
}

pub fn parse_bytes_with_limits(input: &[u8], limits: ParseLimits) -> Result<JsonValue, ParseError> {
    Parser::new(input, limits).parse()
}

pub fn canonicalize_bytes(input: &[u8]) -> Result<Vec<u8>, ParseError> {
    canonicalize_bytes_with_limits(input, ParseLimits::default())
}

pub fn canonicalize_bytes_with_limits(
    input: &[u8],
    limits: ParseLimits,
) -> Result<Vec<u8>, ParseError> {
    parse_bytes_with_limits(input, limits).map(|value| value.canonical_bytes())
}

pub fn canonical_bytes(value: &JsonValue) -> Vec<u8> {
    value.canonical_bytes()
}

pub fn canonical_string(value: &JsonValue) -> String {
    value.canonical_string()
}

struct Parser<'input> {
    input: &'input [u8],
    position: usize,
    limits: ParseLimits,
    total_keys: usize,
}

impl<'input> Parser<'input> {
    fn new(input: &'input [u8], limits: ParseLimits) -> Self {
        Self {
            input,
            position: 0,
            limits,
            total_keys: 0,
        }
    }

    fn parse(mut self) -> Result<JsonValue, ParseError> {
        if self.input.len() > self.limits.max_bytes {
            return Err(self.error(ParseErrorKind::ByteLimitExceeded, 0));
        }
        if self.input.starts_with(b"\xef\xbb\xbf") {
            return Err(self.error(ParseErrorKind::ByteOrderMark, 0));
        }
        if let Err(error) = str::from_utf8(self.input) {
            return Err(self.error(ParseErrorKind::InvalidUtf8, error.valid_up_to()));
        }

        self.skip_whitespace();
        if self.is_end() {
            return Err(self.error(ParseErrorKind::EmptyInput, self.position));
        }
        let value = self.parse_value(0)?;
        self.skip_whitespace();
        if !self.is_end() {
            return Err(self.error(ParseErrorKind::TrailingCharacters, self.position));
        }
        Ok(value)
    }

    fn parse_value(&mut self, parent_depth: usize) -> Result<JsonValue, ParseError> {
        self.skip_whitespace();
        let start = self.position;
        match self.peek() {
            Some(b'n') => {
                self.consume_literal(b"null")?;
                Ok(JsonValue::Null)
            }
            Some(b't') => {
                self.consume_literal(b"true")?;
                Ok(JsonValue::Bool(true))
            }
            Some(b'f') => {
                self.consume_literal(b"false")?;
                Ok(JsonValue::Bool(false))
            }
            Some(b'\"') => self.parse_string().map(JsonValue::String),
            Some(b'-' | b'0'..=b'9') => self.parse_number(),
            Some(b'[') => {
                let depth = self.enter_container(parent_depth, start)?;
                self.parse_array(depth)
            }
            Some(b'{') => {
                let depth = self.enter_container(parent_depth, start)?;
                self.parse_object(depth)
            }
            Some(_) => Err(self.error(ParseErrorKind::ExpectedValue, start)),
            None => Err(self.error(ParseErrorKind::ExpectedValue, start)),
        }
    }

    fn enter_container(&self, parent_depth: usize, offset: usize) -> Result<usize, ParseError> {
        let depth = parent_depth + 1;
        if depth > self.limits.max_depth {
            Err(self.error(ParseErrorKind::DepthLimitExceeded, offset))
        } else {
            Ok(depth)
        }
    }

    fn parse_array(&mut self, depth: usize) -> Result<JsonValue, ParseError> {
        self.expect_byte(b'[');
        self.skip_whitespace();
        let mut items = Vec::new();
        if self.consume_byte(b']') {
            return Ok(JsonValue::Array(items));
        }
        loop {
            items.push(self.parse_value(depth)?);
            self.skip_whitespace();
            if self.consume_byte(b']') {
                return Ok(JsonValue::Array(items));
            }
            if !self.consume_byte(b',') {
                return Err(self.error(ParseErrorKind::ExpectedCommaOrEnd, self.position));
            }
        }
    }

    fn parse_object(&mut self, depth: usize) -> Result<JsonValue, ParseError> {
        self.expect_byte(b'{');
        self.skip_whitespace();
        let mut object = JsonObject::new();
        if self.consume_byte(b'}') {
            return Ok(JsonValue::Object(object));
        }

        let mut object_keys = 0usize;
        loop {
            self.skip_whitespace();
            if self.peek() != Some(b'\"') {
                return Err(self.error(ParseErrorKind::ExpectedObjectKey, self.position));
            }
            let key_offset = self.position;
            let key = self.parse_string()?;
            if object.contains_key(&key) {
                return Err(self.error(ParseErrorKind::DuplicateKey, key_offset));
            }

            object_keys += 1;
            if object_keys > self.limits.max_object_keys {
                return Err(self.error(ParseErrorKind::ObjectKeyLimitExceeded, key_offset));
            }
            self.total_keys = self.total_keys.saturating_add(1);
            if self.total_keys > self.limits.max_total_keys {
                return Err(self.error(ParseErrorKind::TotalKeyLimitExceeded, key_offset));
            }

            self.skip_whitespace();
            if !self.consume_byte(b':') {
                return Err(self.error(ParseErrorKind::ExpectedColon, self.position));
            }
            let value = self.parse_value(depth)?;
            object.insert(key, value);

            self.skip_whitespace();
            if self.consume_byte(b'}') {
                return Ok(JsonValue::Object(object));
            }
            if !self.consume_byte(b',') {
                return Err(self.error(ParseErrorKind::ExpectedCommaOrEnd, self.position));
            }
        }
    }

    fn parse_string(&mut self) -> Result<String, ParseError> {
        self.expect_byte(b'\"');
        let mut output = String::new();
        let mut segment_start = self.position;

        loop {
            if self.is_end() {
                return Err(self.error(ParseErrorKind::UnterminatedString, segment_start));
            }
            match self.input[self.position] {
                b'\"' => {
                    output.push_str(
                        str::from_utf8(&self.input[segment_start..self.position])
                            .expect("input was validated as UTF-8"),
                    );
                    self.position += 1;
                    return Ok(output);
                }
                b'\\' => {
                    output.push_str(
                        str::from_utf8(&self.input[segment_start..self.position])
                            .expect("input was validated as UTF-8"),
                    );
                    self.position += 1;
                    let escaped = self.parse_escape()?;
                    output.push(escaped);
                    segment_start = self.position;
                }
                0x00..=0x1f => {
                    return Err(self.error(ParseErrorKind::ControlCharacterInString, self.position));
                }
                _ => {
                    self.position += 1;
                }
            }
        }
    }

    fn parse_escape(&mut self) -> Result<char, ParseError> {
        let escape_offset = self.position;
        let Some(byte) = self.peek() else {
            return Err(self.error(ParseErrorKind::UnterminatedString, escape_offset));
        };
        self.position += 1;
        match byte {
            b'\"' => Ok('\"'),
            b'\\' => Ok('\\'),
            b'/' => Ok('/'),
            b'b' => Ok('\u{0008}'),
            b't' => Ok('\t'),
            b'n' => Ok('\n'),
            b'f' => Ok('\u{000c}'),
            b'r' => Ok('\r'),
            b'u' => {
                let first = self.parse_hex4()?;
                if (0xd800..=0xdbff).contains(&first) {
                    if self.peek() != Some(b'\\')
                        || self.input.get(self.position + 1) != Some(&b'u')
                    {
                        return Err(self.error(ParseErrorKind::LoneSurrogate, escape_offset));
                    }
                    self.position += 2;
                    let second = self.parse_hex4()?;
                    if !(0xdc00..=0xdfff).contains(&second) {
                        return Err(self.error(ParseErrorKind::LoneSurrogate, escape_offset));
                    }
                    let scalar = 0x1_0000u32
                        + (((first as u32) - 0xd800) << 10)
                        + ((second as u32) - 0xdc00);
                    char::from_u32(scalar)
                        .ok_or_else(|| self.error(ParseErrorKind::LoneSurrogate, escape_offset))
                } else if (0xdc00..=0xdfff).contains(&first) {
                    Err(self.error(ParseErrorKind::LoneSurrogate, escape_offset))
                } else {
                    char::from_u32(first as u32).ok_or_else(|| {
                        self.error(ParseErrorKind::InvalidUnicodeEscape, escape_offset)
                    })
                }
            }
            _ => Err(self.error(ParseErrorKind::InvalidStringEscape, escape_offset)),
        }
    }

    fn parse_hex4(&mut self) -> Result<u16, ParseError> {
        let start = self.position;
        let mut value = 0u16;
        for _ in 0..4 {
            let Some(byte) = self.peek() else {
                return Err(self.error(ParseErrorKind::InvalidUnicodeEscape, start));
            };
            let digit = match byte {
                b'0'..=b'9' => byte - b'0',
                b'a'..=b'f' => byte - b'a' + 10,
                b'A'..=b'F' => byte - b'A' + 10,
                _ => return Err(self.error(ParseErrorKind::InvalidUnicodeEscape, self.position)),
            };
            value = (value << 4) | u16::from(digit);
            self.position += 1;
        }
        Ok(value)
    }

    fn parse_number(&mut self) -> Result<JsonValue, ParseError> {
        let start = self.position;
        let negative = self.consume_byte(b'-');
        if negative && self.is_end() {
            return Err(self.error(ParseErrorKind::InvalidNumber, start));
        }

        let mut magnitude = 0u64;
        match self.peek() {
            Some(b'0') => {
                self.position += 1;
                if matches!(self.peek(), Some(b'0'..=b'9')) {
                    return Err(self.error(ParseErrorKind::InvalidNumber, self.position));
                }
            }
            Some(b'1'..=b'9') => {
                while let Some(byte @ b'0'..=b'9') = self.peek() {
                    let digit = u64::from(byte - b'0');
                    if magnitude > ((SAFE_INTEGER_MAX as u64) - digit) / 10 {
                        return Err(self.error(ParseErrorKind::UnsafeInteger, start));
                    }
                    magnitude = magnitude * 10 + digit;
                    self.position += 1;
                }
            }
            _ => return Err(self.error(ParseErrorKind::InvalidNumber, start)),
        }

        if matches!(self.peek(), Some(b'.' | b'e' | b'E')) {
            return Err(self.error(ParseErrorKind::FloatOrExponent, self.position));
        }
        if negative && magnitude == 0 {
            return Err(self.error(ParseErrorKind::NegativeZero, start));
        }

        let signed = if negative {
            -(magnitude as i64)
        } else {
            magnitude as i64
        };
        let integer = SafeInteger::new(signed)
            .ok_or_else(|| self.error(ParseErrorKind::UnsafeInteger, start))?;
        Ok(JsonValue::Integer(integer))
    }

    fn consume_literal(&mut self, literal: &[u8]) -> Result<(), ParseError> {
        let start = self.position;
        if self.input.len() - self.position < literal.len()
            || &self.input[self.position..self.position + literal.len()] != literal
        {
            return Err(self.error(ParseErrorKind::InvalidLiteral, start));
        }
        self.position += literal.len();
        Ok(())
    }

    fn skip_whitespace(&mut self) {
        while matches!(self.peek(), Some(b' ' | b'\t' | b'\r' | b'\n')) {
            self.position += 1;
        }
    }

    fn consume_byte(&mut self, expected: u8) -> bool {
        if self.peek() == Some(expected) {
            self.position += 1;
            true
        } else {
            false
        }
    }

    fn expect_byte(&mut self, expected: u8) {
        debug_assert_eq!(self.peek(), Some(expected));
        self.position += 1;
    }

    fn peek(&self) -> Option<u8> {
        self.input.get(self.position).copied()
    }

    fn is_end(&self) -> bool {
        self.position >= self.input.len()
    }

    fn error(&self, kind: ParseErrorKind, offset: usize) -> ParseError {
        ParseError::new(kind, offset)
    }
}

fn write_canonical_value(value: &JsonValue, output: &mut Vec<u8>) {
    match value {
        JsonValue::Null => output.extend_from_slice(b"null"),
        JsonValue::Bool(true) => output.extend_from_slice(b"true"),
        JsonValue::Bool(false) => output.extend_from_slice(b"false"),
        JsonValue::Integer(integer) => {
            output.extend_from_slice(integer.as_i64().to_string().as_bytes())
        }
        JsonValue::String(string) => write_canonical_string(string, output),
        JsonValue::Array(items) => {
            output.push(b'[');
            for (index, item) in items.iter().enumerate() {
                if index != 0 {
                    output.push(b',');
                }
                write_canonical_value(item, output);
            }
            output.push(b']');
        }
        JsonValue::Object(object) => {
            output.push(b'{');
            for (index, (key, item)) in object.iter().enumerate() {
                if index != 0 {
                    output.push(b',');
                }
                write_canonical_string(key, output);
                output.push(b':');
                write_canonical_value(item, output);
            }
            output.push(b'}');
        }
    }
}

fn write_canonical_string(value: &str, output: &mut Vec<u8>) {
    const HEX: &[u8; 16] = b"0123456789abcdef";

    output.push(b'\"');
    for character in value.chars() {
        match character {
            '\"' => output.extend_from_slice(b"\\\""),
            '\\' => output.extend_from_slice(b"\\\\"),
            '\u{0008}' => output.extend_from_slice(b"\\b"),
            '\t' => output.extend_from_slice(b"\\t"),
            '\n' => output.extend_from_slice(b"\\n"),
            '\u{000c}' => output.extend_from_slice(b"\\f"),
            '\r' => output.extend_from_slice(b"\\r"),
            '\u{0000}'..='\u{001f}' => {
                let byte = character as u8;
                output.extend_from_slice(b"\\u00");
                output.push(HEX[(byte >> 4) as usize]);
                output.push(HEX[(byte & 0x0f) as usize]);
            }
            _ => {
                let mut encoded = [0u8; 4];
                output.extend_from_slice(character.encode_utf8(&mut encoded).as_bytes());
            }
        }
    }
    output.push(b'\"');
}

#[cfg(test)]
mod tests {
    use super::*;

    fn parse(input: &str) -> JsonValue {
        parse_bytes(input.as_bytes()).expect(input)
    }

    fn integer(value: i64) -> JsonValue {
        JsonValue::Integer(SafeInteger::new(value).expect("test integer is safe"))
    }

    fn object(entries: &[(&str, JsonValue)]) -> JsonValue {
        JsonValue::Object(
            entries
                .iter()
                .map(|(key, value)| ((*key).to_owned(), value.clone()))
                .collect(),
        )
    }

    fn rejection(input: &[u8]) -> ParseErrorKind {
        parse_bytes(input)
            .expect_err("input must be rejected")
            .kind()
    }

    #[test]
    fn strict_json_positive_scalars_and_safe_integer_bounds() {
        assert_eq!(parse("null"), JsonValue::Null);
        assert_eq!(parse("true"), JsonValue::Bool(true));
        assert_eq!(parse("false"), JsonValue::Bool(false));
        assert_eq!(parse("0"), integer(0));
        assert_eq!(
            parse(&SAFE_INTEGER_MAX.to_string()),
            integer(SAFE_INTEGER_MAX)
        );
        assert_eq!(
            parse(&SAFE_INTEGER_MIN.to_string()),
            integer(SAFE_INTEGER_MIN)
        );
        assert_eq!(parse("\"\""), JsonValue::String(String::new()));
        assert_eq!(parse("[]"), JsonValue::Array(Vec::new()));
        assert_eq!(parse("{}"), JsonValue::Object(JsonObject::new()));
    }

    #[test]
    fn strict_json_positive_nested_document_canonicalizes_to_compact_sorted_bytes() {
        let input = "{
            \"z\": [ true, null, { \"b\": 2, \"a\": 1 } ],
            \"é\": \"😀\"
        }";
        let canonical = canonicalize_bytes(input.as_bytes()).expect("positive document parses");
        assert_eq!(
            canonical,
            "{\"z\":[true,null,{\"a\":1,\"b\":2}],\"é\":\"😀\"}".as_bytes()
        );
        assert!(!canonical.ends_with(b"\n"));
    }

    #[test]
    fn strict_json_object_keys_sort_by_utf8_bytes_not_input_order() {
        let first = canonicalize_bytes("{\"😀\":4,\"é\":3,\"z\":2,\"aa\":1,\"a\":0}".as_bytes())
            .expect("keys parse");
        let second = canonicalize_bytes("{\"a\":0,\"aa\":1,\"z\":2,\"é\":3,\"😀\":4}".as_bytes())
            .expect("keys parse");
        assert_eq!(first, second);
        assert_eq!(
            first,
            "{\"a\":0,\"aa\":1,\"z\":2,\"é\":3,\"😀\":4}".as_bytes()
        );
    }

    #[test]
    fn strict_json_canonical_string_escapes_are_minimal_and_lowercase() {
        let value = JsonValue::String("A/\u{8}\t\n\u{c}\r\"\\\u{1}\u{1f}é😀".to_owned());
        assert_eq!(
            value.canonical_bytes(),
            "\"A/\\b\\t\\n\\f\\r\\\"\\\\\\u0001\\u001fé😀\"".as_bytes()
        );
    }

    #[test]
    fn strict_json_valid_unicode_escapes_normalize_to_direct_utf8() {
        assert_eq!(
            parse_bytes(br#""\u0041\/""#).expect("ASCII escape parses"),
            JsonValue::String("A/".to_owned())
        );
        assert_eq!(
            parse_bytes(br#""\ud83d\ude00""#).expect("surrogate pair parses"),
            JsonValue::String("😀".to_owned())
        );
        assert_eq!(canonicalize_bytes(br#""\u0041""#).unwrap(), b"\"A\"");
    }

    #[test]
    fn strict_json_negative_duplicate_key_anywhere_is_rejected() {
        assert_eq!(rejection(br#"{"a":1,"a":2}"#), ParseErrorKind::DuplicateKey);
        assert_eq!(
            rejection(br#"{"outer":{"a":1,"a":2}}"#),
            ParseErrorKind::DuplicateKey
        );
    }

    #[test]
    fn strict_json_negative_float_exponent_negative_zero_and_unsafe_integer_are_rejected() {
        for input in [b"1.0".as_slice(), b"1e0", b"1E+2", b"-2.5"] {
            assert_eq!(rejection(input), ParseErrorKind::FloatOrExponent);
        }
        assert_eq!(rejection(b"-0"), ParseErrorKind::NegativeZero);
        assert_eq!(
            rejection(b"9007199254740992"),
            ParseErrorKind::UnsafeInteger
        );
        assert_eq!(
            rejection(b"-9007199254740992"),
            ParseErrorKind::UnsafeInteger
        );
        assert_eq!(
            rejection(b"999999999999999999999999999999"),
            ParseErrorKind::UnsafeInteger
        );
    }

    #[test]
    fn strict_json_negative_bom_and_invalid_utf8_are_rejected_from_bytes() {
        assert_eq!(rejection(b"\xef\xbb\xbf{}"), ParseErrorKind::ByteOrderMark);
        assert_eq!(rejection(b"\"\xff\""), ParseErrorKind::InvalidUtf8);
        assert_eq!(rejection(b"\xc3"), ParseErrorKind::InvalidUtf8);
    }

    #[test]
    fn strict_json_negative_lone_surrogates_are_rejected() {
        for input in [
            br#""\ud800""#.as_slice(),
            br#""\udfff""#,
            br#""\ud800x""#,
            br#""\ud800\u0041""#,
            br#""\ud800\ud800""#,
        ] {
            assert_eq!(rejection(input), ParseErrorKind::LoneSurrogate);
        }
    }

    #[test]
    fn strict_json_negative_control_string_escape_and_malformed_input_are_rejected() {
        assert_eq!(
            rejection(b"\"line\x01control\""),
            ParseErrorKind::ControlCharacterInString
        );
        assert_eq!(rejection(br#""\q""#), ParseErrorKind::InvalidStringEscape);
        assert_eq!(
            rejection(br#""\u12xz""#),
            ParseErrorKind::InvalidUnicodeEscape
        );
        assert_eq!(
            rejection(br#""unterminated"#),
            ParseErrorKind::UnterminatedString
        );
        assert_eq!(rejection(b"01"), ParseErrorKind::InvalidNumber);
        assert_eq!(rejection(b"tru"), ParseErrorKind::InvalidLiteral);
        assert_eq!(rejection(b"{} x"), ParseErrorKind::TrailingCharacters);
    }

    #[test]
    fn strict_json_limits_enforce_depth_object_key_and_total_key_bounds() {
        let depth_one = ParseLimits::new(1024, 1, 1024, 1024);
        assert!(parse_bytes_with_limits(b"[]", depth_one).is_ok());
        assert_eq!(
            parse_bytes_with_limits(b"[[]]", depth_one)
                .expect_err("depth must be rejected")
                .kind(),
            ParseErrorKind::DepthLimitExceeded
        );

        let one_key = ParseLimits::new(1024, 8, 1, 1024);
        assert_eq!(
            parse_bytes_with_limits(br#"{"a":1,"b":2}"#, one_key)
                .expect_err("object key count must be rejected")
                .kind(),
            ParseErrorKind::ObjectKeyLimitExceeded
        );

        let two_total_keys = ParseLimits::new(1024, 8, 1024, 2);
        assert_eq!(
            parse_bytes_with_limits(br#"{"a":{"b":1},"c":2}"#, two_total_keys)
                .expect_err("total key count must be rejected")
                .kind(),
            ParseErrorKind::TotalKeyLimitExceeded
        );

        let byte_cap = ParseLimits::new(2, 8, 1024, 1024);
        assert_eq!(
            parse_bytes_with_limits(b"null", byte_cap)
                .expect_err("byte cap must be rejected")
                .kind(),
            ParseErrorKind::ByteLimitExceeded
        );
    }

    #[test]
    fn strict_json_process_invoke_limits_are_explicitly_available() {
        let limits = ParseLimits::process_invoke_v1();
        assert_eq!(limits.max_bytes, 1024 * 1024);
        assert_eq!(limits.max_depth, 64);
        assert_eq!(limits.max_object_keys, 1024);
        assert_eq!(limits.max_total_keys, 4096);
    }

    #[test]
    fn strict_json_safe_integer_type_is_closed_at_bounds() {
        assert!(SafeInteger::new(SAFE_INTEGER_MAX).is_some());
        assert!(SafeInteger::new(SAFE_INTEGER_MIN).is_some());
        assert_eq!(SafeInteger::new(SAFE_INTEGER_MAX + 1), None);
        assert_eq!(SafeInteger::new(SAFE_INTEGER_MIN - 1), None);
    }

    #[test]
    fn strict_json_canonicalization_is_stable_for_semantically_equal_key_order() {
        let value = object(&[
            ("b", integer(2)),
            ("a", JsonValue::Array(vec![JsonValue::Null, integer(1)])),
        ]);
        assert_eq!(value.canonical_bytes(), br#"{"a":[null,1],"b":2}"#);
        assert!(!value.canonical_bytes().ends_with(b"\n"));
    }
}
