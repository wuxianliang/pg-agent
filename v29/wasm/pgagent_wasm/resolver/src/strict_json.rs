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
