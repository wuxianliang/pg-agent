use std::cmp::Ordering;
use std::env;
use std::fs;
use std::process;

const MAX_DEPTH: usize = 32;
const SAFE_MAX: i64 = 9_007_199_254_740_991;
const SAFE_MIN: i64 = -SAFE_MAX;

#[derive(Clone, Debug, PartialEq)]
enum Value {
    Null,
    Bool(bool),
    UInt(u64),
    Int(i64), // invariant: negative values only; non-negative integers use UInt
    Text(Vec<u8>),
    Bytes(Vec<u8>),
    Array(Vec<Value>),
    Object(Vec<(Vec<u8>, Value)>),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Codec {
    Cbor,
    Json,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Schema {
    Format,
    Envelope,
}

type R<T> = Result<T, String>;

fn err<T>(message: impl Into<String>) -> R<T> {
    Err(message.into())
}

fn validate_utf8(bytes: &[u8], what: &str) -> R<()> {
    std::str::from_utf8(bytes)
        .map(|_| ())
        .map_err(|_| format!("invalid-utf8: {what}"))
}

// ---------- harness-internal Z2M1 typed model ----------

fn write_u32(out: &mut Vec<u8>, n: usize) -> R<()> {
    let n = u32::try_from(n).map_err(|_| "model-too-large".to_string())?;
    out.extend_from_slice(&n.to_be_bytes());
    Ok(())
}

fn write_model_value(value: &Value, out: &mut Vec<u8>) -> R<()> {
    match value {
        Value::Null => out.push(0x00),
        Value::Bool(false) => out.push(0x01),
        Value::Bool(true) => out.push(0x02),
        Value::UInt(n) => {
            out.push(0x03);
            out.extend_from_slice(&n.to_be_bytes());
        }
        Value::Int(n) => {
            if *n >= 0 {
                return err("model-int-tag-nonnegative");
            }
            out.push(0x04);
            out.extend_from_slice(&n.to_be_bytes());
        }
        Value::Text(bytes) => {
            validate_utf8(bytes, "model text")?;
            out.push(0x05);
            write_u32(out, bytes.len())?;
            out.extend_from_slice(bytes);
        }
        Value::Bytes(bytes) => {
            out.push(0x06);
            write_u32(out, bytes.len())?;
            out.extend_from_slice(bytes);
        }
        Value::Array(items) => {
            out.push(0x07);
            write_u32(out, items.len())?;
            for item in items {
                write_model_value(item, out)?;
            }
        }
        Value::Object(pairs) => {
            out.push(0x08);
            write_u32(out, pairs.len())?;
            for (key, item) in pairs {
                validate_utf8(key, "model object key")?;
                write_u32(out, key.len())?;
                out.extend_from_slice(key);
                write_model_value(item, out)?;
            }
        }
    }
    Ok(())
}

struct ByteCursor<'a> {
    data: &'a [u8],
    pos: usize,
}

impl<'a> ByteCursor<'a> {
    fn new(data: &'a [u8]) -> Self {
        Self { data, pos: 0 }
    }

    fn remaining(&self) -> usize {
        self.data.len().saturating_sub(self.pos)
    }

    fn read_exact(&mut self, len: usize) -> R<&'a [u8]> {
        if self.remaining() < len {
            return err("truncated");
        }
        let start = self.pos;
        self.pos += len;
        Ok(&self.data[start..self.pos])
    }

    fn read_u8(&mut self) -> R<u8> {
        Ok(self.read_exact(1)?[0])
    }

    fn read_u32be(&mut self) -> R<u32> {
        let b = self.read_exact(4)?;
        Ok(u32::from_be_bytes([b[0], b[1], b[2], b[3]]))
    }

    fn read_u64be(&mut self) -> R<u64> {
        let b = self.read_exact(8)?;
        Ok(u64::from_be_bytes([b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[7]]))
    }
}

fn parse_model_value(cursor: &mut ByteCursor<'_>, depth: usize) -> R<Value> {
    if depth > 128 {
        return err("model-depth-cap");
    }
    let tag = cursor.read_u8()?;
    match tag {
        0x00 => Ok(Value::Null),
        0x01 => Ok(Value::Bool(false)),
        0x02 => Ok(Value::Bool(true)),
        0x03 => Ok(Value::UInt(cursor.read_u64be()?)),
        0x04 => {
            let raw = cursor.read_u64be()?;
            let n = i64::from_be_bytes(raw.to_be_bytes());
            if n >= 0 {
                return err("model-int-tag-nonnegative");
            }
            Ok(Value::Int(n))
        }
        0x05 => {
            let len = cursor.read_u32be()? as usize;
            let bytes = cursor.read_exact(len)?.to_vec();
            validate_utf8(&bytes, "model text")?;
            Ok(Value::Text(bytes))
        }
        0x06 => {
            let len = cursor.read_u32be()? as usize;
            Ok(Value::Bytes(cursor.read_exact(len)?.to_vec()))
        }
        0x07 => {
            let count = cursor.read_u32be()? as usize;
            if count > cursor.remaining() {
                return err("truncated: model array count exceeds minimum remaining bytes");
            }
            let mut items = Vec::with_capacity(count.min(1024));
            for _ in 0..count {
                items.push(parse_model_value(cursor, depth + 1)?);
            }
            Ok(Value::Array(items))
        }
        0x08 => {
            let count = cursor.read_u32be()? as usize;
            if count > cursor.remaining() / 2 {
                return err("truncated: model object count exceeds minimum remaining bytes");
            }
            let mut pairs = Vec::with_capacity(count.min(1024));
            for _ in 0..count {
                let len = cursor.read_u32be()? as usize;
                let key = cursor.read_exact(len)?.to_vec();
                validate_utf8(&key, "model object key")?;
                let value = parse_model_value(cursor, depth + 1)?;
                pairs.push((key, value));
            }
            Ok(Value::Object(pairs))
        }
        _ => err(format!("unknown-model-tag-{tag:02x}")),
    }
}

fn parse_model(data: &[u8]) -> R<Value> {
    if data.len() < 4 || &data[..4] != b"Z2M1" {
        return err("model-magic-mismatch");
    }
    let mut cursor = ByteCursor::new(&data[4..]);
    let value = parse_model_value(&mut cursor, 1)?;
    if cursor.remaining() != 0 {
        return err("model-trailing-bytes");
    }
    Ok(value)
}

fn write_model(value: &Value) -> R<Vec<u8>> {
    let mut out = b"Z2M1".to_vec();
    write_model_value(value, &mut out)?;
    Ok(out)
}

// ---------- shared validation/projection helpers ----------

fn object_get<'a>(pairs: &'a [(Vec<u8>, Value)], key: &[u8]) -> Option<&'a Value> {
    pairs.iter().find(|(k, _)| k.as_slice() == key).map(|(_, v)| v)
}

fn has_duplicate_keys(pairs: &[(Vec<u8>, Value)]) -> bool {
    for (index, (key, _)) in pairs.iter().enumerate() {
        if pairs[..index].iter().any(|(prior, _)| prior == key) {
            return true;
        }
    }
    false
}

fn is_lower_hex64(bytes: &[u8]) -> bool {
    bytes.len() == 64
        && bytes
            .iter()
            .all(|b| matches!(*b, b'0'..=b'9' | b'a'..=b'f'))
}

fn validate_envelope(value: &Value) -> R<()> {
    let Value::Object(root) = value else {
        return err("schema: envelope root must be object");
    };
    if has_duplicate_keys(root) {
        return err("duplicate-key: envelope root");
    }
    const REQUIRED: [&[u8]; 6] = [
        b"step_index",
        b"input_ref",
        b"generation",
        b"content_hash",
        b"manifest_digest",
        b"outcome",
    ];
    for (key, _) in root {
        if !REQUIRED.iter().any(|required| *required == key.as_slice()) {
            return err(format!(
                "schema: unknown root field {}",
                String::from_utf8_lossy(key)
            ));
        }
    }
    for required in REQUIRED {
        if object_get(root, required).is_none() {
            return err(format!(
                "schema: missing required field {}",
                String::from_utf8_lossy(required)
            ));
        }
    }
    if root.len() != REQUIRED.len() {
        return err("schema: envelope root field cardinality");
    }

    match object_get(root, b"step_index").unwrap() {
        Value::UInt(n) if *n <= u32::MAX as u64 => {}
        _ => return err("schema: step_index must be uint32"),
    }

    match object_get(root, b"input_ref").unwrap() {
        Value::Object(input_ref) => {
            if has_duplicate_keys(input_ref) {
                return err("duplicate-key: input_ref");
            }
            match object_get(input_ref, b"kind") {
                Some(Value::Text(kind))
                    if matches!(kind.as_slice(), b"feed" | b"pg_reified" | b"cad_generation") => {}
                _ => return err("schema: input_ref.kind must be feed/pg_reified/cad_generation"),
            }
        }
        _ => return err("schema: input_ref must be object"),
    }

    match object_get(root, b"generation").unwrap() {
        Value::Null | Value::UInt(_) => {}
        _ => return err("schema: generation must be uint64 or null"),
    }

    match object_get(root, b"content_hash").unwrap() {
        Value::Text(hex) if is_lower_hex64(hex) => {}
        _ => return err("schema: content_hash must be lowercase sha256 hex text/64"),
    }

    match object_get(root, b"manifest_digest").unwrap() {
        Value::Null => {}
        Value::Text(hex) if is_lower_hex64(hex) => {}
        _ => return err("schema: manifest_digest must be lowercase sha256 hex text/64 or null"),
    }

    match object_get(root, b"outcome").unwrap() {
        Value::Object(outcome) => {
            if has_duplicate_keys(outcome) {
                return err("duplicate-key: outcome");
            }
            if outcome.len() != 1 {
                return err("schema: outcome must have exactly one variant");
            }
            let variant = outcome[0].0.as_slice();
            if !matches!(variant, b"result" | b"next" | b"done") {
                return err("schema: unknown outcome variant");
            }
            if variant == b"result" && !matches!(outcome[0].1, Value::Bytes(_)) {
                return err("schema: fixture outcome.result must be bytes");
            }
        }
        _ => return err("schema: outcome must be object"),
    }

    Ok(())
}

fn encode_base64url(data: &[u8]) -> Vec<u8> {
    const ALPHABET: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
    let mut out = Vec::with_capacity((data.len() * 4 + 2) / 3);
    let mut index = 0;
    while index + 3 <= data.len() {
        let n = ((data[index] as u32) << 16) | ((data[index + 1] as u32) << 8) | data[index + 2] as u32;
        out.push(ALPHABET[((n >> 18) & 63) as usize]);
        out.push(ALPHABET[((n >> 12) & 63) as usize]);
        out.push(ALPHABET[((n >> 6) & 63) as usize]);
        out.push(ALPHABET[(n & 63) as usize]);
        index += 3;
    }
    let remaining = data.len() - index;
    if remaining == 1 {
        let n = (data[index] as u32) << 16;
        out.push(ALPHABET[((n >> 18) & 63) as usize]);
        out.push(ALPHABET[((n >> 12) & 63) as usize]);
    } else if remaining == 2 {
        let n = ((data[index] as u32) << 16) | ((data[index + 1] as u32) << 8);
        out.push(ALPHABET[((n >> 18) & 63) as usize]);
        out.push(ALPHABET[((n >> 12) & 63) as usize]);
        out.push(ALPHABET[((n >> 6) & 63) as usize]);
    }
    out
}

fn base64url_value(byte: u8) -> Option<u32> {
    match byte {
        b'A'..=b'Z' => Some((byte - b'A') as u32),
        b'a'..=b'z' => Some((byte - b'a' + 26) as u32),
        b'0'..=b'9' => Some((byte - b'0' + 52) as u32),
        b'-' => Some(62),
        b'_' => Some(63),
        _ => None,
    }
}

fn decode_base64url(text: &[u8]) -> R<Vec<u8>> {
    if text.len() % 4 == 1 {
        return err("base64url-length-mod4-one");
    }
    let mut out = Vec::with_capacity(text.len() * 3 / 4 + 2);
    let mut acc: u32 = 0;
    let mut bits: u32 = 0;
    for byte in text {
        let Some(value) = base64url_value(*byte) else {
            return err("base64url-invalid-character-or-padding");
        };
        acc = (acc << 6) | value;
        bits += 6;
        if bits >= 8 {
            bits -= 8;
            out.push(((acc >> bits) & 0xff) as u8);
            if bits == 0 {
                acc = 0;
            } else {
                acc &= (1u32 << bits) - 1;
            }
        }
    }
    if bits > 0 && acc != 0 {
        return err("base64url-nonzero-tail-bits");
    }
    Ok(out)
}

fn parse_decimal_u64(text: &[u8]) -> R<u64> {
    if text.is_empty() || !text.iter().all(|b| b.is_ascii_digit()) {
        return err("uint64-projection-not-ascii-decimal");
    }
    if text.len() > 1 && text[0] == b'0' {
        return err("uint64-projection-leading-zero");
    }
    let mut value: u64 = 0;
    for byte in text {
        value = value
            .checked_mul(10)
            .and_then(|v| v.checked_add((byte - b'0') as u64))
            .ok_or_else(|| "uint64-projection-overflow".to_string())?;
    }
    Ok(value)
}

// ---------- CBOR ----------

fn cbor_head(major: u8, n: u64, out: &mut Vec<u8>) {
    let base = major << 5;
    if n < 24 {
        out.push(base | n as u8);
    } else if n <= 0xff {
        out.push(base | 24);
        out.push(n as u8);
    } else if n <= 0xffff {
        out.push(base | 25);
        out.extend_from_slice(&(n as u16).to_be_bytes());
    } else if n <= 0xffff_ffff {
        out.push(base | 26);
        out.extend_from_slice(&(n as u32).to_be_bytes());
    } else {
        out.push(base | 27);
        out.extend_from_slice(&n.to_be_bytes());
    }
}

fn cbor_encode_text_key(key: &[u8]) -> Vec<u8> {
    let mut out = Vec::new();
    cbor_head(3, key.len() as u64, &mut out);
    out.extend_from_slice(key);
    out
}

fn encode_cbor_value(value: &Value, out: &mut Vec<u8>, depth: usize) -> R<()> {
    match value {
        Value::Null => out.push(0xf6),
        Value::Bool(false) => out.push(0xf4),
        Value::Bool(true) => out.push(0xf5),
        Value::UInt(n) => cbor_head(0, *n, out),
        Value::Int(n) => {
            if *n >= 0 {
                cbor_head(0, *n as u64, out)
            } else {
                if *n < SAFE_MIN {
                    return err("integer-range: negative integer outside exact ordinary domain");
                }
                cbor_head(1, (-1 - *n) as u64, out)
            }
        }
        Value::Text(bytes) => {
            validate_utf8(bytes, "CBOR text")?;
            cbor_head(3, bytes.len() as u64, out);
            out.extend_from_slice(bytes);
        }
        Value::Bytes(bytes) => {
            cbor_head(2, bytes.len() as u64, out);
            out.extend_from_slice(bytes);
        }
        Value::Array(items) => {
            if depth > MAX_DEPTH {
                return err("depth-cap");
            }
            cbor_head(4, items.len() as u64, out);
            for item in items {
                encode_cbor_value(item, out, depth + 1)?;
            }
        }
        Value::Object(pairs) => {
            if depth > MAX_DEPTH {
                return err("depth-cap");
            }
            if has_duplicate_keys(pairs) {
                return err("duplicate-key");
            }
            for (key, _) in pairs {
                validate_utf8(key, "CBOR object key")?;
            }
            let mut sorted = pairs.clone();
            sorted.sort_by(|a, b| cbor_encode_text_key(&a.0).cmp(&cbor_encode_text_key(&b.0)));
            cbor_head(5, sorted.len() as u64, out);
            for (key, item) in sorted {
                out.extend_from_slice(&cbor_encode_text_key(&key));
                encode_cbor_value(&item, out, depth + 1)?;
            }
        }
    }
    Ok(())
}

fn encode_cbor(value: &Value) -> R<Vec<u8>> {
    let mut out = Vec::new();
    encode_cbor_value(value, &mut out, 1)?;
    Ok(out)
}

fn cbor_read_length(cursor: &mut ByteCursor<'_>, additional: u8) -> R<u64> {
    match additional {
        0..=23 => Ok(additional as u64),
        24 => {
            let n = cursor.read_u8()? as u64;
            if n < 24 {
                return err("non-shortest-width");
            }
            Ok(n)
        }
        25 => {
            let b = cursor.read_exact(2)?;
            let n = u16::from_be_bytes([b[0], b[1]]) as u64;
            if n <= 0xff {
                return err("non-shortest-width");
            }
            Ok(n)
        }
        26 => {
            let b = cursor.read_exact(4)?;
            let n = u32::from_be_bytes([b[0], b[1], b[2], b[3]]) as u64;
            if n <= 0xffff {
                return err("non-shortest-width");
            }
            Ok(n)
        }
        27 => {
            let n = cursor.read_u64be()?;
            if n <= 0xffff_ffff {
                return err("non-shortest-width");
            }
            Ok(n)
        }
        31 => err("indefinite-length-forbidden"),
        _ => err("reserved-additional-information"),
    }
}

fn decode_cbor_text(cursor: &mut ByteCursor<'_>, additional: u8) -> R<Vec<u8>> {
    let len = cbor_read_length(cursor, additional)?;
    if len > cursor.remaining() as u64 {
        return err("truncated");
    }
    let bytes = cursor.read_exact(len as usize)?.to_vec();
    validate_utf8(&bytes, "CBOR text")?;
    Ok(bytes)
}

fn decode_cbor_value(cursor: &mut ByteCursor<'_>, depth: usize) -> R<Value> {
    let initial = cursor.read_u8()?;
    let major = initial >> 5;
    let additional = initial & 0x1f;
    match major {
        0 => {
            let n = cbor_read_length(cursor, additional)?;
            Ok(Value::UInt(n))
        }
        1 => {
            let n = cbor_read_length(cursor, additional)?;
            if n >= SAFE_MAX as u64 {
                return err("integer-range: negative integer outside exact ordinary domain");
            }
            Ok(Value::Int(-1 - n as i64))
        }
        2 => {
            let len = cbor_read_length(cursor, additional)?;
            if len > cursor.remaining() as u64 {
                return err("truncated");
            }
            Ok(Value::Bytes(cursor.read_exact(len as usize)?.to_vec()))
        }
        3 => Ok(Value::Text(decode_cbor_text(cursor, additional)?)),
        4 => {
            if depth > MAX_DEPTH {
                return err("depth-cap");
            }
            let count = cbor_read_length(cursor, additional)?;
            if count > cursor.remaining() as u64 {
                return err("truncated: array count exceeds minimum remaining bytes");
            }
            let mut items = Vec::new();
            for _ in 0..count {
                items.push(decode_cbor_value(cursor, depth + 1)?);
            }
            Ok(Value::Array(items))
        }
        5 => {
            if depth > MAX_DEPTH {
                return err("depth-cap");
            }
            let count = cbor_read_length(cursor, additional)?;
            if count > (cursor.remaining() as u64) / 2 {
                return err("truncated: map count exceeds minimum remaining bytes");
            }
            let mut pairs: Vec<(Vec<u8>, Value)> = Vec::new();
            for _ in 0..count {
                let key_initial = cursor.read_u8()?;
                if key_initial >> 5 != 3 {
                    return err("non-text-map-key");
                }
                let key = decode_cbor_text(cursor, key_initial & 0x1f)?;
                if pairs.iter().any(|(prior, _)| prior == &key) {
                    return err("duplicate-key");
                }
                let value = decode_cbor_value(cursor, depth + 1)?;
                pairs.push((key, value));
            }
            Ok(Value::Object(pairs))
        }
        6 => err("tag-forbidden"),
        7 => match initial {
            0xf4 => Ok(Value::Bool(false)),
            0xf5 => Ok(Value::Bool(true)),
            0xf6 => Ok(Value::Null),
            0xf7 => err("undefined-forbidden"),
            0xf8..=0xfb => err("float-or-simple-forbidden"),
            _ => err("simple-value-forbidden"),
        },
        _ => unreachable!(),
    }
}

fn decode_cbor(data: &[u8]) -> R<Value> {
    let mut cursor = ByteCursor::new(data);
    let value = decode_cbor_value(&mut cursor, 1)?;
    if cursor.remaining() != 0 {
        return err("trailing-bytes");
    }
    let canonical = encode_cbor(&value)?;
    if canonical != data {
        return err("noncanonical-cbor-bytes");
    }
    Ok(value)
}

// ---------- canonical JSON ----------

fn utf16_units(key: &[u8]) -> R<Vec<u16>> {
    let text = std::str::from_utf8(key).map_err(|_| "invalid-utf8: JSON object key".to_string())?;
    Ok(text.encode_utf16().collect())
}

fn compare_u16_slices(a: &[u16], b: &[u16]) -> Ordering {
    for index in 0..a.len().min(b.len()) {
        match a[index].cmp(&b[index]) {
            Ordering::Equal => {}
            other => return other,
        }
    }
    a.len().cmp(&b.len())
}

fn encode_json_string_bytes(bytes: &[u8], out: &mut Vec<u8>) -> R<()> {
    validate_utf8(bytes, "JSON text")?;
    out.push(b'"');
    for byte in bytes {
        match *byte {
            b'"' => out.extend_from_slice(b"\\\""),
            b'\\' => out.extend_from_slice(b"\\\\"),
            0x08 => out.extend_from_slice(b"\\b"),
            0x09 => out.extend_from_slice(b"\\t"),
            0x0a => out.extend_from_slice(b"\\n"),
            0x0c => out.extend_from_slice(b"\\f"),
            0x0d => out.extend_from_slice(b"\\r"),
            0x00..=0x1f => {
                const HEX: &[u8; 16] = b"0123456789abcdef";
                out.extend_from_slice(b"\\u00");
                out.push(HEX[(byte >> 4) as usize]);
                out.push(HEX[(byte & 0x0f) as usize]);
            }
            _ => out.push(*byte),
        }
    }
    out.push(b'"');
    Ok(())
}

fn path_matches(path: &[Vec<u8>], expected: &[&[u8]]) -> bool {
    path.len() == expected.len()
        && path
            .iter()
            .zip(expected.iter())
            .all(|(actual, expected)| actual.as_slice() == *expected)
}

fn encode_json_value(
    value: &Value,
    schema: Schema,
    path: &mut Vec<Vec<u8>>,
    out: &mut Vec<u8>,
    depth: usize,
) -> R<()> {
    match value {
        Value::Null => out.extend_from_slice(b"null"),
        Value::Bool(false) => out.extend_from_slice(b"false"),
        Value::Bool(true) => out.extend_from_slice(b"true"),
        Value::UInt(n) => {
            if schema == Schema::Envelope && path_matches(path, &[b"generation"]) {
                encode_json_string_bytes(n.to_string().as_bytes(), out)?;
            } else {
                if *n > SAFE_MAX as u64 {
                    return err("unprojected-uint64");
                }
                out.extend_from_slice(n.to_string().as_bytes());
            }
        }
        Value::Int(n) => {
            if *n < SAFE_MIN || *n > SAFE_MAX {
                return err("integer-range");
            }
            out.extend_from_slice(n.to_string().as_bytes());
        }
        Value::Text(bytes) => encode_json_string_bytes(bytes, out)?,
        Value::Bytes(bytes) => {
            if schema == Schema::Envelope && path_matches(path, &[b"outcome", b"result"]) {
                let encoded = encode_base64url(bytes);
                encode_json_string_bytes(&encoded, out)?;
            } else {
                return err("unprojected-bytes");
            }
        }
        Value::Array(items) => {
            if depth > MAX_DEPTH {
                return err("depth-cap");
            }
            out.push(b'[');
            for (index, item) in items.iter().enumerate() {
                if index != 0 {
                    out.push(b',');
                }
                encode_json_value(item, schema, path, out, depth + 1)?;
            }
            out.push(b']');
        }
        Value::Object(pairs) => {
            if depth > MAX_DEPTH {
                return err("depth-cap");
            }
            if has_duplicate_keys(pairs) {
                return err("duplicate-key");
            }
            let mut decorated = Vec::with_capacity(pairs.len());
            for (key, item) in pairs {
                decorated.push((utf16_units(key)?, key.clone(), item.clone()));
            }
            decorated.sort_by(|a, b| compare_u16_slices(&a.0, &b.0));
            out.push(b'{');
            for (index, (_, key, item)) in decorated.into_iter().enumerate() {
                if index != 0 {
                    out.push(b',');
                }
                encode_json_string_bytes(&key, out)?;
                out.push(b':');
                path.push(key);
                let result = encode_json_value(&item, schema, path, out, depth + 1);
                path.pop();
                result?;
            }
            out.push(b'}');
        }
    }
    Ok(())
}

fn encode_json(value: &Value, schema: Schema) -> R<Vec<u8>> {
    let mut out = Vec::new();
    let mut path = Vec::new();
    encode_json_value(value, schema, &mut path, &mut out, 1)?;
    Ok(out)
}

struct JsonParser<'a> {
    data: &'a [u8],
    pos: usize,
}

impl<'a> JsonParser<'a> {
    fn new(data: &'a [u8]) -> Self {
        Self { data, pos: 0 }
    }

    fn peek(&self) -> Option<u8> {
        self.data.get(self.pos).copied()
    }

    fn consume(&mut self) -> R<u8> {
        let Some(byte) = self.peek() else {
            return err("truncated-json");
        };
        self.pos += 1;
        Ok(byte)
    }

    fn expect(&mut self, byte: u8) -> R<()> {
        if self.consume()? != byte {
            return err("json-syntax");
        }
        Ok(())
    }

    fn skip_ws(&mut self) {
        while matches!(self.peek(), Some(b' ' | b'\t' | b'\n' | b'\r')) {
            self.pos += 1;
        }
    }

    fn parse_hex4(&mut self) -> R<u32> {
        let mut value = 0u32;
        for _ in 0..4 {
            let byte = self.consume()?;
            let digit = match byte {
                b'0'..=b'9' => (byte - b'0') as u32,
                b'a'..=b'f' => (byte - b'a' + 10) as u32,
                b'A'..=b'F' => (byte - b'A' + 10) as u32,
                _ => return err("json-invalid-unicode-escape"),
            };
            value = (value << 4) | digit;
        }
        Ok(value)
    }

    fn append_scalar_utf8(scalar: u32, out: &mut Vec<u8>) -> R<()> {
        let Some(ch) = char::from_u32(scalar) else {
            return err("json-lone-surrogate-or-invalid-scalar");
        };
        let mut buf = [0u8; 4];
        out.extend_from_slice(ch.encode_utf8(&mut buf).as_bytes());
        Ok(())
    }

    fn parse_string(&mut self) -> R<Vec<u8>> {
        self.expect(b'"')?;
        let mut out = Vec::new();
        loop {
            let byte = self.consume()?;
            match byte {
                b'"' => return Ok(out),
                b'\\' => {
                    let escape = self.consume()?;
                    match escape {
                        b'"' => out.push(b'"'),
                        b'\\' => out.push(b'\\'),
                        b'/' => out.push(b'/'),
                        b'b' => out.push(0x08),
                        b'f' => out.push(0x0c),
                        b'n' => out.push(0x0a),
                        b'r' => out.push(0x0d),
                        b't' => out.push(0x09),
                        b'u' => {
                            let first = self.parse_hex4()?;
                            let scalar = if (0xd800..=0xdbff).contains(&first) {
                                if self.consume()? != b'\\' || self.consume()? != b'u' {
                                    return err("json-lone-surrogate");
                                }
                                let second = self.parse_hex4()?;
                                if !(0xdc00..=0xdfff).contains(&second) {
                                    return err("json-lone-surrogate");
                                }
                                0x10000 + (((first - 0xd800) << 10) | (second - 0xdc00))
                            } else if (0xdc00..=0xdfff).contains(&first) {
                                return err("json-lone-surrogate");
                            } else {
                                first
                            };
                            Self::append_scalar_utf8(scalar, &mut out)?;
                        }
                        _ => return err("json-invalid-escape"),
                    }
                }
                0x00..=0x1f => return err("json-unescaped-control"),
                _ => out.push(byte),
            }
        }
    }

    fn parse_literal(&mut self, literal: &[u8], value: Value) -> R<Value> {
        if self.data.len() < self.pos + literal.len() || &self.data[self.pos..self.pos + literal.len()] != literal {
            return err("json-literal");
        }
        self.pos += literal.len();
        Ok(value)
    }

    fn parse_number(&mut self) -> R<Value> {
        let start = self.pos;
        let negative = if self.peek() == Some(b'-') {
            self.pos += 1;
            true
        } else {
            false
        };
        let digits_start = self.pos;
        match self.peek() {
            Some(b'0') => {
                self.pos += 1;
                if matches!(self.peek(), Some(b'0'..=b'9')) {
                    return err("json-leading-zero");
                }
            }
            Some(b'1'..=b'9') => {
                while matches!(self.peek(), Some(b'0'..=b'9')) {
                    self.pos += 1;
                }
            }
            _ => return err("json-number"),
        }
        let digits_end = self.pos;
        if matches!(self.peek(), Some(b'.' | b'e' | b'E')) {
            return err("float-forbidden");
        }
        let digits = std::str::from_utf8(&self.data[digits_start..digits_end]).map_err(|_| "json-number".to_string())?;
        let magnitude: i128 = digits.parse().map_err(|_| "json-number-range".to_string())?;
        let signed = if negative { -magnitude } else { magnitude };
        if negative && magnitude == 0 {
            return err("negative-zero-forbidden");
        }
        if signed < SAFE_MIN as i128 || signed > SAFE_MAX as i128 {
            return err("integer-range");
        }
        let _ = start;
        if signed >= 0 {
            Ok(Value::UInt(signed as u64))
        } else {
            Ok(Value::Int(signed as i64))
        }
    }

    fn parse_array(&mut self, depth: usize) -> R<Value> {
        if depth > MAX_DEPTH {
            return err("depth-cap");
        }
        self.expect(b'[')?;
        let mut items = Vec::new();
        self.skip_ws();
        if self.peek() == Some(b']') {
            self.pos += 1;
            return Ok(Value::Array(items));
        }
        loop {
            self.skip_ws();
            items.push(self.parse_value(depth + 1)?);
            self.skip_ws();
            match self.consume()? {
                b',' => continue,
                b']' => return Ok(Value::Array(items)),
                _ => return err("json-array-syntax"),
            }
        }
    }

    fn parse_object(&mut self, depth: usize) -> R<Value> {
        if depth > MAX_DEPTH {
            return err("depth-cap");
        }
        self.expect(b'{')?;
        let mut pairs: Vec<(Vec<u8>, Value)> = Vec::new();
        self.skip_ws();
        if self.peek() == Some(b'}') {
            self.pos += 1;
            return Ok(Value::Object(pairs));
        }
        loop {
            self.skip_ws();
            if self.peek() != Some(b'"') {
                return err("json-object-key-not-string");
            }
            let key = self.parse_string()?;
            validate_utf8(&key, "JSON object key")?;
            if pairs.iter().any(|(prior, _)| prior == &key) {
                return err("duplicate-key");
            }
            self.skip_ws();
            self.expect(b':')?;
            self.skip_ws();
            let value = self.parse_value(depth + 1)?;
            pairs.push((key, value));
            self.skip_ws();
            match self.consume()? {
                b',' => continue,
                b'}' => return Ok(Value::Object(pairs)),
                _ => return err("json-object-syntax"),
            }
        }
    }

    fn parse_value(&mut self, depth: usize) -> R<Value> {
        self.skip_ws();
        match self.peek() {
            Some(b'{') => self.parse_object(depth),
            Some(b'[') => self.parse_array(depth),
            Some(b'"') => Ok(Value::Text(self.parse_string()?)),
            Some(b't') => self.parse_literal(b"true", Value::Bool(true)),
            Some(b'f') => self.parse_literal(b"false", Value::Bool(false)),
            Some(b'n') => self.parse_literal(b"null", Value::Null),
            Some(b'-' | b'0'..=b'9') => self.parse_number(),
            _ => err("json-value"),
        }
    }
}

fn project_json_envelope(value: &mut Value) -> R<()> {
    let Value::Object(root) = value else {
        return err("schema: envelope root must be object");
    };

    if let Some(index) = root.iter().position(|(key, _)| key.as_slice() == b"generation") {
        let replacement = match &root[index].1 {
            Value::Null => Value::Null,
            Value::Text(text) => Value::UInt(parse_decimal_u64(text)?),
            _ => return err("schema-projection: generation must be decimal string or null"),
        };
        root[index].1 = replacement;
    }

    let Some(outcome_index) = root.iter().position(|(key, _)| key.as_slice() == b"outcome") else {
        return Ok(());
    };
    let Value::Object(outcome) = &mut root[outcome_index].1 else {
        return Ok(());
    };
    if let Some(result_index) = outcome.iter().position(|(key, _)| key.as_slice() == b"result") {
        let replacement = match &outcome[result_index].1 {
            Value::Text(text) => Value::Bytes(decode_base64url(text)?),
            _ => return err("schema-projection: outcome.result must be base64url string"),
        };
        outcome[result_index].1 = replacement;
    }
    Ok(())
}

fn decode_json(data: &[u8], schema: Schema) -> R<Value> {
    if data.starts_with(&[0xef, 0xbb, 0xbf]) {
        return err("utf8-bom");
    }
    validate_utf8(data, "JSON input")?;
    let mut parser = JsonParser::new(data);
    let mut value = parser.parse_value(1)?;
    parser.skip_ws();
    if parser.pos != data.len() {
        return err("trailing-content");
    }
    let canonical = encode_json(&value, Schema::Format)?;
    if canonical != data {
        return err("noncanonical-json-bytes");
    }
    if schema == Schema::Envelope {
        project_json_envelope(&mut value)?;
    }
    Ok(value)
}

// ---------- operation dispatch ----------

fn encode_value(codec: Codec, schema: Schema, model_bytes: &[u8]) -> R<Vec<u8>> {
    let value = parse_model(model_bytes)?;
    if schema == Schema::Envelope {
        validate_envelope(&value)?;
    }
    match codec {
        Codec::Cbor => encode_cbor(&value),
        Codec::Json => encode_json(&value, schema),
    }
}

fn decode_value(codec: Codec, schema: Schema, wire: &[u8]) -> R<Vec<u8>> {
    let value = match codec {
        Codec::Cbor => decode_cbor(wire)?,
        Codec::Json => decode_json(wire, schema)?,
    };
    if schema == Schema::Envelope {
        validate_envelope(&value)?;
    }
    write_model(&value)
}

fn parse_codec(text: &str) -> R<Codec> {
    match text {
        "cbor" => Ok(Codec::Cbor),
        "json" => Ok(Codec::Json),
        _ => err("usage: codec must be cbor or json"),
    }
}

fn parse_schema(text: &str) -> R<Schema> {
    match text {
        "format" => Ok(Schema::Format),
        "envelope" => Ok(Schema::Envelope),
        _ => err("usage: schema must be format or envelope"),
    }
}

fn run() -> Result<(), i32> {
    let args: Vec<String> = env::args().collect();
    if args.len() != 6 {
        eprintln!("usage: {} <encode|decode> <cbor|json> <format|envelope> <input> <output>", args[0]);
        return Err(1);
    }
    let operation = args[1].as_str();
    let codec = match parse_codec(&args[2]) {
        Ok(value) => value,
        Err(message) => {
            eprintln!("{message}");
            return Err(1);
        }
    };
    let schema = match parse_schema(&args[3]) {
        Ok(value) => value,
        Err(message) => {
            eprintln!("{message}");
            return Err(1);
        }
    };
    let input = match fs::read(&args[4]) {
        Ok(value) => value,
        Err(error) => {
            eprintln!("IO {error}");
            return Err(1);
        }
    };

    let result = match operation {
        "encode" => encode_value(codec, schema, &input),
        "decode" => decode_value(codec, schema, &input),
        _ => {
            eprintln!("usage: operation must be encode or decode");
            return Err(1);
        }
    };

    match result {
        Ok(bytes) => {
            if let Err(error) = fs::write(&args[5], bytes) {
                eprintln!("IO {error}");
                return Err(1);
            }
            Ok(())
        }
        Err(message) => {
            eprintln!("REJECT {message}");
            Err(2)
        }
    }
}

fn main() {
    match run() {
        Ok(()) => process::exit(0),
        Err(code) => process::exit(code),
    }
}
