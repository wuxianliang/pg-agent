//! Fixed-template parameters use PostgreSQL text input, not SQL interpolation.
//! Limits retain psycopg's integer/bigint choice within the public i64 domain.
//! UUID/date spelling and function-resolution SQLSTATE remain PG-owned.
use std::error::Error;
use tokio_postgres::types::{Format, FromSql, IsNull, ToSql, Type, private::BytesMut};

use crate::canonical::RawJsonbSnapshot;
use crate::clock::PgMicros;

type BoxError = Box<dyn Error + Sync + Send>;

pub(super) struct Param {
    value: Option<Vec<u8>>,
    ty: Type,
}
impl std::fmt::Debug for Param {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Param").field("type", &self.ty).finish()
    }
}
impl Param {
    pub fn type_(&self) -> Type {
        self.ty.clone()
    }
    pub fn text(value: impl Into<String>) -> Self {
        Self {
            value: Some(value.into().into_bytes()),
            ty: Type::TEXT,
        }
    }
    pub fn uuid(value: Option<&str>) -> Self {
        Self {
            value: value.map(|s| s.as_bytes().to_vec()),
            ty: Type::UUID,
        }
    }
    pub fn timestamp(value: Option<&str>) -> Self {
        Self {
            value: value.map(|s| s.as_bytes().to_vec()),
            ty: Type::TIMESTAMPTZ,
        }
    }
    pub fn limit(value: Option<i64>) -> Self {
        Self {
            value: value.map(|v| v.to_string().into_bytes()),
            ty: if value.is_some_and(|v| i32::try_from(v).is_err()) {
                Type::INT8
            } else {
                Type::INT4
            },
        }
    }
    pub fn json(value: String) -> Self {
        Self::json_bytes(value.into_bytes())
    }
    pub fn json_bytes(value: Vec<u8>) -> Self {
        Self {
            value: Some(value),
            ty: Type::JSONB,
        }
    }
}
impl ToSql for Param {
    fn to_sql(&self, ty: &Type, out: &mut BytesMut) -> Result<IsNull, BoxError> {
        if ty != &self.ty {
            return Err("db_parameter_type".into());
        }
        match &self.value {
            Some(value) => {
                out.extend_from_slice(value);
                Ok(IsNull::No)
            }
            None => Ok(IsNull::Yes),
        }
    }
    fn accepts(ty: &Type) -> bool {
        matches!(
            *ty,
            Type::TEXT | Type::UUID | Type::TIMESTAMPTZ | Type::INT4 | Type::INT8 | Type::JSONB
        )
    }
    fn encode_format(&self, _: &Type) -> Format {
        Format::Text
    }
    tokio_postgres::types::to_sql_checked!();
}

/// Captured at Row::try_get's FromSql boundary, before any Python semantic view.
/// Source bytes remain the server's versioned JSONB output, never re-serialized.
pub(super) struct Raw(pub RawJsonbSnapshot);
impl<'a> FromSql<'a> for Raw {
    fn from_sql(_: &Type, raw: &'a [u8]) -> Result<Self, BoxError> {
        RawJsonbSnapshot::capture(raw)
            .map(Self)
            .map_err(|_| "db_jsonb_wire".into())
    }
    fn accepts(ty: &Type) -> bool {
        *ty == Type::JSONB
    }
}
/// DB-only equivalent of psycopg2.extras.Json's default json.dumps projection.
/// It intentionally differs from the canonical UTF8 codec: ensure_ascii=True,
/// allow_nan=True, and escaped NUL/lone surrogates are sent to PG's input
/// function. That preserves the server-owned SQLSTATE instead of db_result.
/// The existing arena view is read-only; no canonical/parser policy is changed.
pub(super) fn ascii_transmission(
    value: &crate::canonical::PythonValue,
) -> Result<String, &'static str> {
    use crate::canonical::PythonView;
    enum Work<'a> {
        Value(PythonView<'a>),
        Text(&'a [u32]),
        Literal(&'static str),
    }
    let mut output = String::new();
    let mut work = vec![Work::Value(value.view())];
    while let Some(item) = work.pop() {
        match item {
            Work::Literal(text) => output.push_str(text),
            Work::Text(points) => {
                output.push('"');
                for &point in points {
                    match point {
                        0x22 => output.push_str("\\\""),
                        0x5c => output.push_str("\\\\"),
                        8 => output.push_str("\\b"),
                        9 => output.push_str("\\t"),
                        10 => output.push_str("\\n"),
                        12 => output.push_str("\\f"),
                        13 => output.push_str("\\r"),
                        0x20..=0x7e => {
                            output.push(char::from_u32(point).ok_or("db_ascii_codepoint")?)
                        }
                        0..=0xffff => output.push_str(&format!("\\u{point:04x}")),
                        0x10000..=0x10ffff => {
                            let scalar = point - 0x10000;
                            output.push_str(&format!(
                                "\\u{:04x}\\u{:04x}",
                                0xd800 + (scalar >> 10),
                                0xdc00 + (scalar & 0x3ff)
                            ));
                        }
                        _ => return Err("db_ascii_codepoint"),
                    }
                }
                output.push('"');
            }
            Work::Value(view) => {
                if let Some(fields) = view.object_items_in_input_order() {
                    let fields: Vec<_> = fields.collect();
                    output.push('{');
                    work.push(Work::Literal("}"));
                    for (index, (key, value)) in fields.into_iter().enumerate().rev() {
                        work.push(Work::Value(value));
                        work.push(Work::Literal(": "));
                        work.push(Work::Text(key));
                        if index != 0 {
                            work.push(Work::Literal(", "));
                        }
                    }
                } else if let Some(items) = view.array_items() {
                    let items: Vec<_> = items.collect();
                    output.push('[');
                    work.push(Work::Literal("]"));
                    for (index, value) in items.into_iter().enumerate().rev() {
                        work.push(Work::Value(value));
                        if index != 0 {
                            work.push(Work::Literal(", "));
                        }
                    }
                } else if let Some(points) = view.codepoints() {
                    work.push(Work::Text(points));
                } else if let Some(number) = view.number() {
                    output.push_str(number);
                } else if let Some(boolean) = view.boolean() {
                    output.push_str(if boolean { "true" } else { "false" });
                } else if view.is_null() {
                    output.push_str("null");
                } else {
                    return Err("db_ascii_shape");
                }
            }
        }
    }
    Ok(output)
}

/// Uses only the existing Python parser/number normalization and its read-only
/// first-insertion-order metadata. No second JSON parser or numeric formatter.
pub(super) fn ordered_ascii(
    source: &[u8],
    policy: crate::canonical::PythonPolicy,
) -> Result<String, &'static str> {
    let value = crate::canonical::PythonValue::parse_utf8(source, policy)
        .map_err(|_| "db_result_python")?;
    ascii_transmission(&value)
}

impl<'a> FromSql<'a> for PgMicros {
    fn from_sql(_: &Type, raw: &'a [u8]) -> Result<Self, BoxError> {
        Self::from_binary(raw).map_err(|_| "db_server_time".into())
    }
    fn accepts(ty: &Type) -> bool {
        *ty == Type::TIMESTAMPTZ
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn limit_text_types_and_boundaries() {
        for (value, ty) in [
            (i64::MIN, Type::INT8),
            (i64::from(i32::MIN) - 1, Type::INT8),
            (i64::from(i32::MIN), Type::INT4),
            (-1, Type::INT4),
            (0, Type::INT4),
            (16, Type::INT4),
            (64, Type::INT4),
            (i64::from(i32::MAX), Type::INT4),
            (i64::from(i32::MAX) + 1, Type::INT8),
            (i64::MAX, Type::INT8),
        ] {
            let param = Param::limit(Some(value));
            assert_eq!(param.type_(), ty);
            assert!(<Param as ToSql>::accepts(&ty));
            assert!(matches!(param.encode_format(&ty), Format::Text));
            let mut out = BytesMut::new();
            assert!(matches!(
                param.to_sql_checked(&ty, &mut out).unwrap(),
                IsNull::No
            ));
            assert_eq!(out.as_ref(), value.to_string().as_bytes());
            for wrong in [Type::INT4, Type::INT8, Type::TEXT] {
                if wrong == ty {
                    continue;
                }
                let mut untouched = BytesMut::from(&b"prefix"[..]);
                assert!(param.to_sql_checked(&wrong, &mut untouched).is_err());
                assert_eq!(untouched.as_ref(), b"prefix");
            }
        }
        let null = Param::limit(None);
        assert_eq!(null.type_(), Type::INT4);
        let mut out = BytesMut::new();
        assert!(matches!(
            null.to_sql_checked(&Type::INT4, &mut out).unwrap(),
            IsNull::Yes
        ));
        assert!(out.is_empty());
        assert!(null.to_sql_checked(&Type::INT8, &mut out).is_err());
        assert!(!<Param as ToSql>::accepts(&Type::NUMERIC));
    }
}
