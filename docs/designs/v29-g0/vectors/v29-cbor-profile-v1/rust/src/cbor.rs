//! Independent Rust host-style implementation of the v29-cbor-profile-v1
//! candidate and the synthetic-envelope-v1 test schema.
//!
//! This module is written from the candidate profile text and does not share
//! code or a canonical encoder with the Python reference implementation.

use std::collections::HashSet;

pub const MAX_INPUT_BYTES: usize = 1_048_576;
pub const MAX_DEPTH: u32 = 32;
pub const MAX_NODES: u64 = 65_536;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Error {
    ResourceInputSize,
    ResourceDepth,
    ResourceNodeLimit,
    Truncated,
    TrailingBytes,
    IndefiniteLength,
    InvalidAdditionalInfo,
    NonShortestEncoding,
    IntegerOutOfRange,
    InvalidUtf8,
    MapKeyType,
    DuplicateKey,
    MapKeyOrder,
    FloatForbidden,
    TagForbidden,
    BignumForbidden,
    SimpleForbidden,
    SchemaRootType,
    SchemaUnknownField,
    SchemaMissingRequired,
    SchemaWrongType,
    SchemaValueMismatch,
}

impl Error {
    pub fn category(self) -> &'static str {
        match self {
            Error::ResourceInputSize => "resource_input_size",
            Error::ResourceDepth => "resource_depth",
            Error::ResourceNodeLimit => "resource_node_limit",
            Error::Truncated => "truncated",
            Error::TrailingBytes => "trailing_bytes",
            Error::IndefiniteLength => "indefinite_length",
            Error::InvalidAdditionalInfo => "invalid_additional_info",
            Error::NonShortestEncoding => "non_shortest_encoding",
            Error::IntegerOutOfRange => "integer_out_of_range",
            Error::InvalidUtf8 => "invalid_utf8",
            Error::MapKeyType => "map_key_type",
            Error::DuplicateKey => "duplicate_key",
            Error::MapKeyOrder => "map_key_order",
            Error::FloatForbidden => "float_forbidden",
            Error::TagForbidden => "tag_forbidden",
            Error::BignumForbidden => "bignum_forbidden",
            Error::SimpleForbidden => "simple_forbidden",
            Error::SchemaRootType => "schema_root_type",
            Error::SchemaUnknownField => "schema_unknown_field",
            Error::SchemaMissingRequired => "schema_missing_required",
            Error::SchemaWrongType => "schema_wrong_type",
            Error::SchemaValueMismatch => "schema_value_mismatch",
        }
    }
}

#[derive(Debug, Clone)]
pub enum Value {
    Uint(u64),
    Nint(i64),
    Bytes(Vec<u8>),
    Text(String),
    Array(Vec<Value>),
    Map(Vec<(String, Value)>),
    Bool(bool),
    Null,
}

fn need(data: &[u8], pos: usize, count: usize) -> Result<(), Error> {
    if pos > data.len() || count > data.len() - pos {
        Err(Error::Truncated)
    } else {
        Ok(())
    }
}

fn read_arg_shortest(data: &[u8], pos: usize, ai: u8) -> Result<(u64, usize), Error> {
    match ai {
        0..=23 => Ok((ai as u64, pos)),
        24 => {
            need(data, pos, 1)?;
            let value = data[pos] as u64;
            if value < 24 {
                return Err(Error::NonShortestEncoding);
            }
            Ok((value, pos + 1))
        }
        25 => {
            need(data, pos, 2)?;
            let value = u16::from_be_bytes([data[pos], data[pos + 1]]) as u64;
            if value <= 0xFF {
                return Err(Error::NonShortestEncoding);
            }
            Ok((value, pos + 2))
        }
        26 => {
            need(data, pos, 4)?;
            let value = u32::from_be_bytes([
                data[pos],
                data[pos + 1],
                data[pos + 2],
                data[pos + 3],
            ]) as u64;
            if value <= 0xFFFF {
                return Err(Error::NonShortestEncoding);
            }
            Ok((value, pos + 4))
        }
        27 => {
            need(data, pos, 8)?;
            let value = u64::from_be_bytes([
                data[pos],
                data[pos + 1],
                data[pos + 2],
                data[pos + 3],
                data[pos + 4],
                data[pos + 5],
                data[pos + 6],
                data[pos + 7],
            ]);
            if value <= 0xFFFF_FFFF {
                return Err(Error::NonShortestEncoding);
            }
            Ok((value, pos + 8))
        }
        28..=31 => Err(Error::InvalidAdditionalInfo),
        _ => Err(Error::InvalidAdditionalInfo),
    }
}

fn read_arg_raw(data: &[u8], pos: usize, ai: u8) -> Result<(u64, usize), Error> {
    match ai {
        0..=23 => Ok((ai as u64, pos)),
        24 => {
            need(data, pos, 1)?;
            Ok((data[pos] as u64, pos + 1))
        }
        25 => {
            need(data, pos, 2)?;
            Ok((u16::from_be_bytes([data[pos], data[pos + 1]]) as u64, pos + 2))
        }
        26 => {
            need(data, pos, 4)?;
            Ok((
                u32::from_be_bytes([
                    data[pos],
                    data[pos + 1],
                    data[pos + 2],
                    data[pos + 3],
                ]) as u64,
                pos + 4,
            ))
        }
        27 => {
            need(data, pos, 8)?;
            Ok((
                u64::from_be_bytes([
                    data[pos],
                    data[pos + 1],
                    data[pos + 2],
                    data[pos + 3],
                    data[pos + 4],
                    data[pos + 5],
                    data[pos + 6],
                    data[pos + 7],
                ]),
                pos + 8,
            ))
        }
        _ => Err(Error::InvalidAdditionalInfo),
    }
}

pub struct Decoder<'a> {
    data: &'a [u8],
    pos: usize,
    nodes: u64,
}

impl<'a> Decoder<'a> {
    pub fn new(data: &'a [u8]) -> Result<Self, Error> {
        if data.len() > MAX_INPUT_BYTES {
            return Err(Error::ResourceInputSize);
        }
        Ok(Self {
            data,
            pos: 0,
            nodes: 0,
        })
    }

    pub fn decode_top(&mut self) -> Result<Value, Error> {
        let value = self.decode_item(0)?;
        if self.pos != self.data.len() {
            return Err(Error::TrailingBytes);
        }
        Ok(value)
    }

    fn decode_item(&mut self, depth: u32) -> Result<Value, Error> {
        self.nodes += 1;
        if self.nodes > MAX_NODES {
            return Err(Error::ResourceNodeLimit);
        }
        if self.pos >= self.data.len() {
            return Err(Error::Truncated);
        }

        let initial = self.data[self.pos];
        self.pos += 1;
        let major = initial >> 5;
        let ai = initial & 0x1F;

        match major {
            0 => {
                let (value, pos) = read_arg_shortest(self.data, self.pos, ai)?;
                self.pos = pos;
                Ok(Value::Uint(value))
            }
            1 => {
                let (argument, pos) = read_arg_shortest(self.data, self.pos, ai)?;
                self.pos = pos;
                if argument > i64::MAX as u64 {
                    return Err(Error::IntegerOutOfRange);
                }
                let value = (-1i128 - argument as i128) as i64;
                Ok(Value::Nint(value))
            }
            2 => {
                if ai == 31 {
                    return Err(Error::IndefiniteLength);
                }
                let (length, pos) = read_arg_shortest(self.data, self.pos, ai)?;
                self.pos = pos;
                if length > (self.data.len() - self.pos) as u64 {
                    return Err(Error::Truncated);
                }
                let length = length as usize;
                let payload = self.data[self.pos..self.pos + length].to_vec();
                self.pos += length;
                Ok(Value::Bytes(payload))
            }
            3 => {
                if ai == 31 {
                    return Err(Error::IndefiniteLength);
                }
                let (length, pos) = read_arg_shortest(self.data, self.pos, ai)?;
                self.pos = pos;
                if length > (self.data.len() - self.pos) as u64 {
                    return Err(Error::Truncated);
                }
                let length = length as usize;
                let payload = &self.data[self.pos..self.pos + length];
                let text = std::str::from_utf8(payload)
                    .map_err(|_| Error::InvalidUtf8)?
                    .to_owned();
                self.pos += length;
                Ok(Value::Text(text))
            }
            4 => {
                if ai == 31 {
                    return Err(Error::IndefiniteLength);
                }
                let (length, pos) = read_arg_shortest(self.data, self.pos, ai)?;
                self.pos = pos;
                let new_depth = depth + 1;
                if new_depth > MAX_DEPTH {
                    return Err(Error::ResourceDepth);
                }
                if length > MAX_NODES - self.nodes {
                    return Err(Error::ResourceNodeLimit);
                }
                if length > (self.data.len() - self.pos) as u64 {
                    return Err(Error::Truncated);
                }
                let length = length as usize;
                let mut items = Vec::with_capacity(length);
                for _ in 0..length {
                    items.push(self.decode_item(new_depth)?);
                }
                Ok(Value::Array(items))
            }
            5 => {
                if ai == 31 {
                    return Err(Error::IndefiniteLength);
                }
                let (length, pos) = read_arg_shortest(self.data, self.pos, ai)?;
                self.pos = pos;
                let new_depth = depth + 1;
                if new_depth > MAX_DEPTH {
                    return Err(Error::ResourceDepth);
                }
                if length > (MAX_NODES - self.nodes) / 2 {
                    return Err(Error::ResourceNodeLimit);
                }
                if length > ((self.data.len() - self.pos) / 2) as u64 {
                    return Err(Error::Truncated);
                }
                let length = length as usize;
                let mut pairs = Vec::with_capacity(length);
                let mut seen: HashSet<Vec<u8>> = HashSet::new();
                let mut previous_key: Option<Vec<u8>> = None;
                for _ in 0..length {
                    let key_start = self.pos;
                    let key = self.decode_item(new_depth)?;
                    let key_end = self.pos;
                    let key_text = match key {
                        Value::Text(text) => text,
                        _ => return Err(Error::MapKeyType),
                    };
                    let key_bytes = self.data[key_start..key_end].to_vec();
                    if seen.contains(&key_bytes) {
                        return Err(Error::DuplicateKey);
                    }
                    if let Some(previous) = &previous_key {
                        if key_bytes.as_slice() < previous.as_slice() {
                            return Err(Error::MapKeyOrder);
                        }
                    }
                    seen.insert(key_bytes.clone());
                    previous_key = Some(key_bytes);
                    let value = self.decode_item(new_depth)?;
                    pairs.push((key_text, value));
                }
                Ok(Value::Map(pairs))
            }
            6 => {
                if ai >= 28 {
                    return Err(Error::InvalidAdditionalInfo);
                }
                let (tag, pos) = read_arg_raw(self.data, self.pos, ai)?;
                self.pos = pos;
                if tag == 2 || tag == 3 {
                    Err(Error::BignumForbidden)
                } else {
                    Err(Error::TagForbidden)
                }
            }
            7 => match ai {
                20 => Ok(Value::Bool(false)),
                21 => Ok(Value::Bool(true)),
                22 => Ok(Value::Null),
                23 => Err(Error::SimpleForbidden),
                0..=19 => Err(Error::SimpleForbidden),
                24 => {
                    need(self.data, self.pos, 1)?;
                    Err(Error::SimpleForbidden)
                }
                25..=27 => Err(Error::FloatForbidden),
                28..=30 => Err(Error::InvalidAdditionalInfo),
                31 => Err(Error::SimpleForbidden),
                _ => Err(Error::InvalidAdditionalInfo),
            },
            _ => Err(Error::InvalidAdditionalInfo),
        }
    }
}

fn encode_uint_header(major: u8, value: u64) -> Vec<u8> {
    let prefix = major << 5;
    if value < 24 {
        vec![prefix | value as u8]
    } else if value <= 0xFF {
        vec![prefix | 24, value as u8]
    } else if value <= 0xFFFF {
        let mut out = vec![prefix | 25];
        out.extend_from_slice(&(value as u16).to_be_bytes());
        out
    } else if value <= 0xFFFF_FFFF {
        let mut out = vec![prefix | 26];
        out.extend_from_slice(&(value as u32).to_be_bytes());
        out
    } else {
        let mut out = vec![prefix | 27];
        out.extend_from_slice(&value.to_be_bytes());
        out
    }
}

fn encode_text(text: &str) -> Vec<u8> {
    let payload = text.as_bytes();
    let mut out = encode_uint_header(3, payload.len() as u64);
    out.extend_from_slice(payload);
    out
}

pub fn encode_value(value: &Value) -> Vec<u8> {
    match value {
        Value::Uint(number) => encode_uint_header(0, *number),
        Value::Nint(number) => {
            let argument = (-1i128 - *number as i128) as u64;
            encode_uint_header(1, argument)
        }
        Value::Bytes(payload) => {
            let mut out = encode_uint_header(2, payload.len() as u64);
            out.extend_from_slice(payload);
            out
        }
        Value::Text(text) => encode_text(text),
        Value::Array(items) => {
            let mut out = encode_uint_header(4, items.len() as u64);
            for item in items {
                out.extend_from_slice(&encode_value(item));
            }
            out
        }
        Value::Map(pairs) => {
            let mut encoded: Vec<(Vec<u8>, Vec<u8>)> = pairs
                .iter()
                .map(|(key, item)| (encode_text(key), encode_value(item)))
                .collect();
            encoded.sort_by(|left, right| left.0.cmp(&right.0));
            let mut out = encode_uint_header(5, encoded.len() as u64);
            for (key, item) in encoded {
                out.extend_from_slice(&key);
                out.extend_from_slice(&item);
            }
            out
        }
        Value::Bool(value) => vec![if *value { 0xF5 } else { 0xF4 }],
        Value::Null => vec![0xF6],
    }
}

pub fn validate_envelope(value: Value) -> Result<Value, Error> {
    let pairs = match value {
        Value::Map(pairs) => pairs,
        _ => return Err(Error::SchemaRootType),
    };

    let mut v_value: Option<&Value> = None;
    let mut x_value: Option<&Value> = None;
    for (key, item) in &pairs {
        match key.as_str() {
            "v" => v_value = Some(item),
            "x" => x_value = Some(item),
            _ => return Err(Error::SchemaUnknownField),
        }
    }

    let v = match v_value {
        Some(v) => v,
        None => return Err(Error::SchemaMissingRequired),
    };
    match v {
        Value::Uint(1) => {}
        Value::Uint(_) => return Err(Error::SchemaValueMismatch),
        _ => return Err(Error::SchemaWrongType),
    }

    if let Some(x) = x_value {
        match x {
            Value::Bool(_) => {}
            _ => return Err(Error::SchemaWrongType),
        }
    }

    let mut normalized = vec![("v".to_string(), Value::Uint(1))];
    if matches!(x_value, Some(Value::Bool(true))) {
        normalized.push(("x".to_string(), Value::Bool(true)));
    }
    Ok(Value::Map(normalized))
}

pub fn process(layer: &str, data: &[u8]) -> Result<Vec<u8>, Error> {
    let mut decoder = Decoder::new(data)?;
    let mut value = decoder.decode_top()?;
    match layer {
        "profile" => {}
        "envelope" => {
            value = validate_envelope(value)?;
        }
        _ => panic!("unknown layer"),
    }
    Ok(encode_value(&value))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn hex(data: &[u8]) -> String {
        data.iter().map(|byte| format!("{:02x}", byte)).collect()
    }

    fn decode_profile(bytes: &[u8]) -> Result<String, Error> {
        let mut decoder = Decoder::new(bytes)?;
        let value = decoder.decode_top()?;
        Ok(hex(&encode_value(&value)))
    }

    fn decode_envelope(bytes: &[u8]) -> Result<String, Error> {
        let mut decoder = Decoder::new(bytes)?;
        let value = decoder.decode_top()?;
        let normalized = validate_envelope(value)?;
        Ok(hex(&encode_value(&normalized)))
    }

    fn from_hex(text: &str) -> Vec<u8> {
        let bytes = text.as_bytes();
        let mut out = Vec::with_capacity(bytes.len() / 2);
        for pair in bytes.chunks_exact(2) {
            let high = (pair[0] as char).to_digit(16).unwrap() as u8;
            let low = (pair[1] as char).to_digit(16).unwrap() as u8;
            out.push((high << 4) | low);
        }
        out
    }

    #[test]
    fn integers_roundtrip() {
        for value in [
            "00",
            "17",
            "1818",
            "18ff",
            "190100",
            "19ffff",
            "1a00010000",
            "1affffffff",
            "1b0000000100000000",
            "1bffffffffffffffff",
            "20",
            "37",
            "3818",
            "38ff",
            "390100",
            "3b7fffffffffffffff",
        ] {
            assert_eq!(decode_profile(&from_hex(value)).unwrap(), value);
        }
    }

    #[test]
    fn rejects_non_shortest_and_out_of_range() {
        assert_eq!(decode_profile(&from_hex("1800")), Err(Error::NonShortestEncoding));
        assert_eq!(decode_profile(&from_hex("190018")), Err(Error::NonShortestEncoding));
        assert_eq!(
            decode_profile(&from_hex("3b8000000000000000")),
            Err(Error::IntegerOutOfRange)
        );
    }

    #[test]
    fn map_order_and_duplicate() {
        assert_eq!(
            decode_profile(&from_hex("a261620062616100")).unwrap(),
            "a261620062616100"
        );
        assert_eq!(
            decode_profile(&from_hex("a262616100616200")),
            Err(Error::MapKeyOrder)
        );
        assert_eq!(
            decode_profile(&from_hex("a2616101616102")),
            Err(Error::DuplicateKey)
        );
        assert_eq!(
            decode_profile(&from_hex("a3616101616202616103")),
            Err(Error::DuplicateKey)
        );
    }

    #[test]
    fn forbidden_types() {
        assert_eq!(decode_profile(&from_hex("f93c00")), Err(Error::FloatForbidden));
        assert_eq!(decode_profile(&from_hex("f97e00")), Err(Error::FloatForbidden));
        assert_eq!(decode_profile(&from_hex("f98000")), Err(Error::FloatForbidden));
        assert_eq!(decode_profile(&from_hex("c000")), Err(Error::TagForbidden));
        assert_eq!(decode_profile(&from_hex("c24101")), Err(Error::BignumForbidden));
        assert_eq!(decode_profile(&from_hex("f7")), Err(Error::SimpleForbidden));
        assert_eq!(decode_profile(&from_hex("ff")), Err(Error::SimpleForbidden));
    }

    #[test]
    fn indefinite_utf8_and_trailing() {
        assert_eq!(decode_profile(&from_hex("9f00ff")), Err(Error::IndefiniteLength));
        assert_eq!(decode_profile(&from_hex("61ff")), Err(Error::InvalidUtf8));
        assert_eq!(decode_profile(&from_hex("0000")), Err(Error::TrailingBytes));
        assert_eq!(decode_profile(&[]), Err(Error::Truncated));
    }

    #[test]
    fn resource_boundaries() {
        let depth32 = [vec![0x81u8; 32], vec![0x00]].concat();
        assert!(decode_profile(&depth32).is_ok());
        let depth33 = [vec![0x81u8; 33], vec![0x00]].concat();
        assert_eq!(decode_profile(&depth33), Err(Error::ResourceDepth));

        let array_header = from_hex("9a00010000");
        assert_eq!(decode_profile(&array_header), Err(Error::ResourceNodeLimit));
        let map_header = from_hex("b98000");
        assert_eq!(decode_profile(&map_header), Err(Error::ResourceNodeLimit));
    }

    #[test]
    fn envelope_normalization() {
        assert_eq!(
            decode_envelope(&from_hex("a1617601")).unwrap(),
            "a1617601"
        );
        assert_eq!(
            decode_envelope(&from_hex("a26176016178f4")).unwrap(),
            "a1617601"
        );
        assert_eq!(
            decode_envelope(&from_hex("a26176016178f5")).unwrap(),
            "a26176016178f5"
        );
        assert_eq!(
            decode_envelope(&from_hex("a0")),
            Err(Error::SchemaMissingRequired)
        );
        assert_eq!(
            decode_envelope(&from_hex("a26176016179f4")),
            Err(Error::SchemaUnknownField)
        );
        assert_eq!(
            decode_envelope(&from_hex("a1617602")),
            Err(Error::SchemaValueMismatch)
        );
    }
}
