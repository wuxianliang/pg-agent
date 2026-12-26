//! Strict decoder for `v29-cbor-profile-v1`.
//!
//! The profile file is frozen. This module enforces shortest form, definite
//! lengths, encoded-key order, and the profile's resource limits. The exec
//! envelope schema sits on top of a successful decode.

const MAX_INPUT: usize = 1_048_576;
const MAX_DEPTH: usize = 32;
const MAX_NODES: usize = 65_536;

#[derive(Clone, Debug)]
pub enum Value {
    Uint(u64),
    Neg(i64),
    Bytes(Vec<u8>),
    Text(String),
    Array(Vec<Value>),
    Map(Vec<(String, Value)>),
    Bool(bool),
    Null,
}

struct Decoder<'a> {
    data: &'a [u8],
    index: usize,
    nodes: usize,
}

pub fn decode(data: &[u8]) -> Result<Value, &'static str> {
    if data.is_empty() {
        return Err("truncated");
    }
    if data.len() > MAX_INPUT {
        return Err("resource_input_size");
    }
    let mut decoder = Decoder {
        data,
        index: 0,
        nodes: 0,
    };
    let value = decoder.item(0)?;
    if decoder.index != data.len() {
        return Err("trailing_bytes");
    }
    Ok(value)
}

impl<'a> Decoder<'a> {
    fn bump(&mut self) -> Result<(), &'static str> {
        if self.nodes >= MAX_NODES {
            return Err("resource_node_limit");
        }
        self.nodes += 1;
        Ok(())
    }

    fn item(&mut self, depth: usize) -> Result<Value, &'static str> {
        self.bump()?;
        if self.index >= self.data.len() {
            return Err("truncated");
        }
        let byte = self.data[self.index];
        self.index += 1;
        let major = byte >> 5;
        let ai = byte & 0x1f;
        match major {
            0 => Ok(Value::Uint(self.argument(ai, major)?)),
            1 => {
                let arg = self.argument(ai, major)?;
                if arg > i64::MAX as u64 {
                    return Err("invalid_additional_info");
                }
                Ok(Value::Neg(-1 - arg as i64))
            }
            2 => Ok(Value::Bytes(self.bytes(ai, major)?)),
            3 => {
                let raw = self.bytes(ai, major)?;
                let text = String::from_utf8(raw).map_err(|_| "invalid_utf8")?;
                Ok(Value::Text(text))
            }
            4 => self.array(ai, major, depth),
            5 => self.map(ai, major, depth),
            6 => {
                let tag = self.argument(ai, major)?;
                if tag == 2 || tag == 3 {
                    Err("bignum_forbidden")
                } else {
                    Err("tag_forbidden")
                }
            }
            7 => match ai {
                20 => Ok(Value::Bool(false)),
                21 => Ok(Value::Bool(true)),
                22 => Ok(Value::Null),
                25 | 26 | 27 => Err("float_forbidden"),
                28..=30 => Err("invalid_additional_info"),
                31 => Err("simple_forbidden"),
                _ => Err("simple_forbidden"),
            },
            _ => Err("invalid_additional_info"),
        }
    }

    fn argument(&mut self, ai: u8, major: u8) -> Result<u64, &'static str> {
        match ai {
            0..=23 => Ok(u64::from(ai)),
            24 => {
                let value = self.raw(1)?;
                let value = value[0];
                if value < 24 {
                    return Err("non_shortest_encoding");
                }
                Ok(u64::from(value))
            }
            25 => {
                let raw = self.raw(2)?;
                let value = u16::from_be_bytes([raw[0], raw[1]]);
                if value < 256 {
                    return Err("non_shortest_encoding");
                }
                Ok(u64::from(value))
            }
            26 => {
                let raw = self.raw(4)?;
                let value = u32::from_be_bytes([raw[0], raw[1], raw[2], raw[3]]);
                if u64::from(value) < 65536 {
                    return Err("non_shortest_encoding");
                }
                Ok(u64::from(value))
            }
            27 => {
                let raw = self.raw(8)?;
                let value = u64::from_be_bytes([
                    raw[0], raw[1], raw[2], raw[3], raw[4], raw[5], raw[6], raw[7],
                ]);
                if value < (1 << 32) {
                    return Err("non_shortest_encoding");
                }
                Ok(value)
            }
            28..=30 => Err("invalid_additional_info"),
            31 => {
                if major <= 1 {
                    Err("invalid_additional_info")
                } else if major <= 5 {
                    Err("indefinite_length")
                } else {
                    Err("simple_forbidden")
                }
            }
            _ => Err("invalid_additional_info"),
        }
    }

    fn raw(&mut self, len: usize) -> Result<&'a [u8], &'static str> {
        let end = self.index.checked_add(len).ok_or("truncated")?;
        if end > self.data.len() {
            return Err("truncated");
        }
        let slice = &self.data[self.index..end];
        self.index = end;
        Ok(slice)
    }

    fn bytes(&mut self, ai: u8, major: u8) -> Result<Vec<u8>, &'static str> {
        let len = self.argument(ai, major)?;
        let len = usize::try_from(len).map_err(|_| "truncated")?;
        if len > self.data.len().saturating_sub(self.index) {
            return Err("truncated");
        }
        Ok(self.raw(len)?.to_vec())
    }

    fn array(&mut self, ai: u8, major: u8, depth: usize) -> Result<Value, &'static str> {
        let count = self.argument(ai, major)?;
        let count = usize::try_from(count).map_err(|_| "resource_node_limit")?;
        if self.nodes.saturating_add(count) > MAX_NODES {
            return Err("resource_node_limit");
        }
        if count > self.data.len().saturating_sub(self.index) {
            return Err("truncated");
        }
        let nested = depth + 1;
        if nested > MAX_DEPTH {
            return Err("resource_depth");
        }
        let mut items = Vec::with_capacity(count);
        for _ in 0..count {
            items.push(self.item(nested)?);
        }
        Ok(Value::Array(items))
    }

    fn map(&mut self, ai: u8, major: u8, depth: usize) -> Result<Value, &'static str> {
        let count = self.argument(ai, major)?;
        let count = usize::try_from(count).map_err(|_| "resource_node_limit")?;
        if self.nodes.saturating_add(count.saturating_mul(2)) > MAX_NODES {
            return Err("resource_node_limit");
        }
        if count.saturating_mul(2) > self.data.len().saturating_sub(self.index) {
            return Err("truncated");
        }
        let nested = depth + 1;
        if nested > MAX_DEPTH {
            return Err("resource_depth");
        }
        let mut items = Vec::with_capacity(count);
        let mut previous: Option<Vec<u8>> = None;
        for _ in 0..count {
            let key_start = self.index;
            let key = self.item(nested)?;
            let encoded = self.data[key_start..self.index].to_vec();
            let text = match key {
                Value::Text(text) => text,
                _ => return Err("map_key_type"),
            };
            if let Some(prior) = &previous {
                if encoded.as_slice() == prior.as_slice() {
                    return Err("duplicate_key");
                }
                if encoded.as_slice() < prior.as_slice() {
                    return Err("map_key_order");
                }
            }
            previous = Some(encoded);
            items.push((text, self.item(nested)?));
        }
        Ok(Value::Map(items))
    }
}
