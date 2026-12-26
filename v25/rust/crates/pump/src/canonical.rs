//! Separate Python, strict J and source-bound PostgreSQL codecs.
//!
//! Containers hold arena indices, never recursive Rust values. Parsing,
//! traversal, cloning and destruction therefore use no depth-dependent call
//! stack. Numeric lexemes are retained until the selected domain interprets
//! them; PG identity never passes through a binary64 value.
use std::collections::BTreeMap;
use std::ops::Range;
use std::sync::Arc;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct PythonFailure {
    pub phase: &'static str,
    pub error: &'static str,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct CodecError {
    pub reason: &'static str,
    pub offset: usize,
    pub python_failure: Option<PythonFailure>,
}
impl CodecError {
    fn new(reason: &'static str, offset: usize) -> Self {
        Self {
            reason,
            offset,
            python_failure: None,
        }
    }
    fn python_decode(mut self) -> Self {
        let error = match self.reason {
            "invalid_utf8" => Some("UnicodeDecodeError"),
            "python_integer_limit" | "invalid_number" => Some("ValueError"),
            "python_recursion_limit" => Some("RecursionError"),
            "invalid_json" | "trailing_source" => Some("JSONDecodeError"),
            _ => None,
        };
        self.python_failure = error.map(|error| PythonFailure {
            phase: "python_decode",
            error,
        });
        self
    }
    fn python_encode(mut self) -> Self {
        let error = match self.reason {
            "non_finite_number" => Some("ValueError"),
            "lone_surrogate" => Some("UnicodeEncodeError"),
            _ => None,
        };
        self.python_failure = error.map(|error| PythonFailure {
            phase: "python_canonical_encode",
            error,
        });
        self
    }
    /// PostgreSQL UTF8 jsonb input error class (not an SQL execution result).
    pub fn pg_sqlstate(&self) -> Option<&'static str> {
        match self.reason {
            "allocation_failed" => None,
            "invalid_utf8" => Some("22021"),
            "numeric_out_of_range" => Some("22003"),
            "pg_nul" => Some("22P05"),
            _ => Some("22P02"),
        }
    }
    pub fn error_class(&self) -> &'static str {
        if self.reason == "allocation_failed" {
            "resource"
        } else {
            "data"
        }
    }
}

type Result<T> = std::result::Result<T, CodecError>;
type Text = Vec<u32>;

/// CPython json.loads(bytes) encoding detection, with surrogatepass. J, PG
/// and the predecoded journal/v1 entry never call this decoder.
fn python_bytes(raw: &[u8]) -> Result<(Vec<u8>, BTreeMap<usize, u32>)> {
    let invalid = || CodecError::new("invalid_utf8", 0);
    let (width, little, skip) = if raw.starts_with(&[0xff, 0xfe, 0, 0]) {
        (4, true, 4)
    } else if raw.starts_with(&[0, 0, 0xfe, 0xff]) {
        (4, false, 4)
    } else if raw.starts_with(&[0xff, 0xfe]) {
        (2, true, 2)
    } else if raw.starts_with(&[0xfe, 0xff]) {
        (2, false, 2)
    } else if raw.starts_with(&[0xef, 0xbb, 0xbf]) {
        (1, false, 3)
    } else if raw.len() >= 4 && raw[0] == 0 {
        (if raw[1] == 0 { 4 } else { 2 }, false, 0)
    } else if raw.len() >= 4 && raw[1] == 0 {
        (if raw[2] == 0 && raw[3] == 0 { 4 } else { 2 }, true, 0)
    } else if raw.len() == 2 && raw[0] == 0 {
        (2, false, 0)
    } else if raw.len() == 2 && raw[1] == 0 {
        (2, true, 0)
    } else {
        (1, false, 0)
    };
    let bytes = &raw[skip..];
    let mut points = Vec::new();
    if width == 1 {
        let mut i = 0;
        while i < bytes.len() {
            let first = bytes[i];
            let (count, mut point, minimum) = match first {
                0..=0x7f => (1, u32::from(first), 0),
                0xc2..=0xdf => (2, u32::from(first & 31), 0x80),
                0xe0..=0xef => (3, u32::from(first & 15), 0x800),
                0xf0..=0xf4 => (4, u32::from(first & 7), 0x10000),
                _ => return Err(invalid()),
            };
            if i + count > bytes.len() {
                return Err(invalid());
            }
            for &byte in &bytes[i + 1..i + count] {
                if byte & 0xc0 != 0x80 {
                    return Err(invalid());
                }
                point = point * 64 + u32::from(byte & 63);
            }
            if point < minimum || point > 0x10ffff {
                return Err(invalid());
            }
            points.push(point);
            i += count;
        }
    } else {
        if !bytes.len().is_multiple_of(width) {
            return Err(invalid());
        }
        let mut units = Vec::new();
        for chunk in bytes.chunks_exact(width) {
            let value = if width == 2 {
                u32::from(if little {
                    u16::from_le_bytes([chunk[0], chunk[1]])
                } else {
                    u16::from_be_bytes([chunk[0], chunk[1]])
                })
            } else if little {
                u32::from_le_bytes(chunk.try_into().expect("four bytes"))
            } else {
                u32::from_be_bytes(chunk.try_into().expect("four bytes"))
            };
            if value > 0x10ffff {
                return Err(invalid());
            }
            units.push(value);
        }
        let mut i = 0;
        while i < units.len() {
            let high = units[i];
            i += 1;
            if width == 2
                && (0xd800..=0xdbff).contains(&high)
                && i < units.len()
                && (0xdc00..=0xdfff).contains(&units[i])
            {
                points.push(0x10000 + (high - 0xd800) * 1024 + units[i] - 0xdc00);
                i += 1;
            } else {
                points.push(high);
            }
        }
    }
    let mut out = Vec::new();
    let mut surrogates = BTreeMap::new();
    for point in points {
        let ch = if (0xd800..=0xdfff).contains(&point) {
            surrogates.insert(out.len(), point);
            '\u{fffd}'
        } else {
            char::from_u32(point).ok_or_else(invalid)?
        };
        out.extend_from_slice(ch.encode_utf8(&mut [0; 4]).as_bytes());
    }
    Ok((out, surrogates))
}

#[derive(Clone, Debug, PartialEq, Eq)]
enum Node {
    Null,
    Bool(bool),
    String(Text),
    Number(String),
    Array(Vec<usize>),
    Object(BTreeMap<Text, usize>),
}
#[derive(Clone, Debug)]
struct Document {
    nodes: Vec<Node>,
    spans: Vec<Range<usize>>,
    // Read-only DB transmission metadata. Encoders retain their existing map.
    object_order: BTreeMap<usize, Vec<Text>>,
    root: usize,
    depth: usize,
}
// Preserve the old structural equality; input-order metadata is not semantic.
impl PartialEq for Document {
    fn eq(&self, other: &Self) -> bool {
        self.nodes == other.nodes
            && self.spans == other.spans
            && self.root == other.root
            && self.depth == other.depth
    }
}
impl Eq for Document {}
#[derive(Clone, Copy, PartialEq, Eq)]
enum Domain {
    Python,
    J,
    Pg,
}

/// Fixed reader profile from a2_python_profile.json: CPython 3.12.11,
/// C_RECURSION_LIMIT=10000; semantic_view accepts 9997 containers and rejects
/// 9998 at python_decode. This is independent of sys.recursionlimit=1000.
pub const PYTHON_READER_MAX_DEPTH: usize = 9997;
// Fixed CPython C-scanner budget, not additional container depth caps.
// A failed value/decimal conversion constructs StopIteration/ValueError with
// one remaining C-call unit. _raise_errmsg constructs JSONDecodeError while
// the containers are still active; its Python __init__ needs four units.
// See a2_python_profile.json scanner_budget and its bound native/API evidence.
const PYTHON_VALUE_ERROR_BUDGET: usize = 1;
const PYTHON_JSON_ERROR_BUDGET: usize = 4;

/// Explicit interpreter policy, rather than a process-wide mutable limit.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct PythonPolicy {
    /// CPython's decimal integer conversion limit; zero explicitly disables it.
    int_max_str_digits: usize,
    /// Reader compatibility bound. Default is the frozen actual interpreter
    /// profile; explicit callers can choose a different named policy. J/PG
    /// never inherit this bound.
    max_container_depth: Option<usize>,
}
impl Default for PythonPolicy {
    fn default() -> Self {
        Self {
            int_max_str_digits: 4300,
            max_container_depth: Some(PYTHON_READER_MAX_DEPTH),
        }
    }
}
impl PythonPolicy {
    pub fn int_max_str_digits(&self) -> usize {
        self.int_max_str_digits
    }
    pub fn max_container_depth(&self) -> Option<usize> {
        self.max_container_depth
    }
    pub fn checked(int_max_str_digits: usize, max_container_depth: Option<usize>) -> Result<Self> {
        if int_max_str_digits != 0 && int_max_str_digits < 640 {
            return Err(CodecError::new("invalid_python_integer_policy", 0));
        }
        Ok(Self {
            int_max_str_digits,
            max_container_depth,
        })
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct PythonValue(Document);
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct CompactValue(Document);

/// B1 materialization only: synthetic spans convey no raw or PostgreSQL proof.
/// Handles are private and checked against the issuing arena, never global IDs.
pub(crate) struct PythonArenaBuilder {
    document: Document,
    depths: Vec<usize>,
    origin: Arc<()>,
}
#[derive(Clone)]
pub(crate) struct PythonNodeHandle {
    origin: Arc<()>,
    index: usize,
}
impl PythonArenaBuilder {
    pub(crate) fn new() -> Self {
        Self {
            document: Document {
                nodes: Vec::new(),
                spans: Vec::new(),
                object_order: BTreeMap::new(),
                root: 0,
                depth: 0,
            },
            depths: Vec::new(),
            origin: Arc::new(()),
        }
    }
    fn index(&self, handle: &PythonNodeHandle) -> Result<usize> {
        if !Arc::ptr_eq(&self.origin, &handle.origin) || handle.index >= self.document.nodes.len() {
            return Err(CodecError::new("foreign_arena_handle", 0));
        }
        Ok(handle.index)
    }
    fn push(&mut self, node: Node, depth: usize) -> PythonNodeHandle {
        let index = self.document.nodes.len();
        self.document.nodes.push(node);
        self.document.spans.push(0..0);
        self.depths.push(depth);
        PythonNodeHandle {
            origin: self.origin.clone(),
            index,
        }
    }
    pub(crate) fn null(&mut self) -> PythonNodeHandle {
        self.push(Node::Null, 0)
    }
    pub(crate) fn boolean(&mut self, value: bool) -> PythonNodeHandle {
        self.push(Node::Bool(value), 0)
    }
    pub(crate) fn text(&mut self, value: Vec<u32>) -> Result<PythonNodeHandle> {
        if value.iter().any(|point| *point > 0x10ffff) {
            return Err(CodecError::new("invalid_codepoint", 0));
        }
        Ok(self.push(Node::String(value), 0))
    }
    pub(crate) fn number(&mut self, token: &str) -> Result<PythonNodeHandle> {
        // A materialized number is not J and has no decoder digit/depth cap.
        // Reuse the unchanged scalar parser/repr policy, never a graph roundtrip.
        let value = PythonValue::parse(token.as_bytes(), PythonPolicy::checked(0, None)?)?;
        let Node::Number(number) = &value.0.nodes[value.0.root] else {
            return Err(CodecError::new("invalid_number", 0));
        };
        Ok(self.push(Node::Number(number.clone()), 0))
    }
    pub(crate) fn array(&mut self, values: Vec<PythonNodeHandle>) -> Result<PythonNodeHandle> {
        let indices = values
            .iter()
            .map(|h| self.index(h))
            .collect::<Result<Vec<_>>>()?;
        let depth = 1 + indices.iter().map(|i| self.depths[*i]).max().unwrap_or(0);
        Ok(self.push(Node::Array(indices), depth))
    }
    pub(crate) fn object(
        &mut self,
        values: Vec<(Vec<u32>, PythonNodeHandle)>,
    ) -> Result<PythonNodeHandle> {
        let mut items = BTreeMap::new();
        let mut order = Vec::new();
        for (key, handle) in values {
            if key.iter().any(|point| *point > 0x10ffff) {
                return Err(CodecError::new("invalid_codepoint", 0));
            }
            let index = self.index(&handle)?;
            if !items.contains_key(&key) {
                order.push(key.clone());
            }
            items.insert(key, index);
        }
        let depth = 1 + items.values().map(|i| self.depths[*i]).max().unwrap_or(0);
        let handle = self.push(Node::Object(items), depth);
        self.document.object_order.insert(handle.index, order);
        Ok(handle)
    }
    pub(crate) fn finish(mut self, root: PythonNodeHandle) -> Result<PythonValue> {
        let index = self.index(&root)?;
        self.document.root = index;
        self.document.depth = self.depths[index];
        Ok(PythonValue(self.document))
    }
}

#[cfg(test)]
mod b1_materialized_arena_origin_cases {
    use super::*;
    #[test]
    #[ignore = "B1 explicit native execution only"]
    fn b1_materialized_handles_keep_origin_and_python_domain() {
        let mut first = PythonArenaBuilder::new();
        let mut second = PythonArenaBuilder::new();
        let foreign = first.null();
        assert!(second.array(vec![foreign.clone()]).is_err());
        assert!(second.object(vec![(vec![107], foreign.clone())]).is_err());
        assert!(second.finish(foreign).is_err());
        assert!(first.text(vec![0x110000]).is_err());
        let wide = first.number("9007199254740992").unwrap();
        let value = first.finish(wide).unwrap();
        assert_eq!(value.legacy_pg_bytes().unwrap(), b"9007199254740992");
        assert!(value.view().compact_value().is_err());
    }
}

impl PythonValue {
    /// Select a subtree only from a view borrowed from this exact document.
    /// A node number from another arena is never accepted as provenance.
    pub fn subtree(&self, view: PythonView<'_>) -> Option<Self> {
        if !std::ptr::eq(&self.0, view.document) {
            return None;
        }
        self.0.owned_subtree(view.node).map(Self)
    }
    /// Internal arena-local projection. B1 stores indices together with the
    /// owned source; this is not a public handle or a PG source credential.
    pub(crate) fn subtree_index(&self, index: usize) -> Option<Self> {
        self.0.owned_subtree(index).map(Self)
    }
    // Synthetic semantic nodes have no raw source. Spans 0..0 confer no token proof.
    fn scalar_node(node: Node) -> Self {
        Self(Document {
            nodes: vec![node],
            spans: std::iter::once(0..0).collect(),
            object_order: BTreeMap::new(),
            root: 0,
            depth: 0,
        })
    }
    pub fn null() -> Self {
        Self::scalar_node(Node::Null)
    }
    pub fn bool(value: bool) -> Self {
        Self::scalar_node(Node::Bool(value))
    }
    /// Python codepoints include lone surrogates; values above Unicode's
    /// maximum are invalid even before an encoding boundary is requested.
    pub fn from_text(value: Vec<u32>) -> Result<Self> {
        if value.iter().any(|point| *point > 0x10ffff) {
            return Err(CodecError::new("invalid_codepoint", 0));
        }
        Ok(Self::scalar_node(Node::String(value)))
    }
    /// Materialized arbitrary integer, without a JSON parser or digit policy.
    pub fn from_integer(value: String) -> Result<Self> {
        let digits = value.strip_prefix('-').unwrap_or(&value);
        if digits.is_empty() || !digits.bytes().all(|byte| byte.is_ascii_digit()) {
            return Err(CodecError::new("invalid_input", 0));
        }
        let significant = digits.trim_start_matches('0');
        let normalized = if significant.is_empty() {
            "0".to_owned()
        } else {
            format!(
                "{}{}",
                if value.starts_with('-') { "-" } else { "" },
                significant
            )
        };
        Ok(Self::scalar_node(Node::Number(normalized)))
    }
    // Move a full flat arena, rebasing its private indices. Unreachable nodes
    // are retained: native resource tests must measure this real space cost.
    fn append_tree(document: &mut Document, value: Self) -> usize {
        let offset = document.nodes.len();
        for node in value.0.nodes {
            document.nodes.push(match node {
                Node::Array(items) => Node::Array(items.into_iter().map(|i| i + offset).collect()),
                Node::Object(items) => Node::Object(
                    items
                        .into_iter()
                        .map(|(key, i)| (key, i + offset))
                        .collect(),
                ),
                scalar => scalar,
            });
            document.spans.push(0..0);
        }
        for (index, order) in value.0.object_order {
            document.object_order.insert(index + offset, order);
        }
        offset + value.0.root
    }
    pub fn array(values: Vec<Self>) -> Self {
        let mut document = Self::null().0;
        let items = values
            .into_iter()
            .map(|value| Self::append_tree(&mut document, value))
            .collect();
        document.nodes[0] = Node::Array(items);
        document.depth = document.relative_container_depth(0);
        Self(document)
    }
    /// Materialized dict: last value wins at the first insertion position.
    /// Check every input key, including overwritten keys. Surrogates survive
    /// construction and are rejected only by the appropriate encoding boundary.
    pub fn object(values: Vec<(Vec<u32>, Self)>) -> Result<Self> {
        if values
            .iter()
            .any(|(key, _)| key.iter().any(|point| *point > 0x10ffff))
        {
            return Err(CodecError::new("invalid_codepoint", 0));
        }
        let mut document = Self::null().0;
        let mut items = BTreeMap::new();
        let mut order = Vec::new();
        for (key, value) in values {
            let root = Self::append_tree(&mut document, value);
            if !items.contains_key(&key) {
                order.push(key.clone());
            }
            items.insert(key, root);
        }
        document.nodes[0] = Node::Object(items);
        document.object_order.insert(0, order);
        document.depth = document.relative_container_depth(0);
        Ok(Self(document))
    }
    /// Legacy JSON loads semantics: duplicate keys are last-wins, constants
    /// parse, and lone escaped surrogates survive until UTF8 encoding.
    pub fn parse(raw: &[u8], policy: PythonPolicy) -> Result<Self> {
        let (decoded, surrogates) = python_bytes(raw).map_err(CodecError::python_decode)?;
        Ok(Self(
            Parser::parse_surrogates(&decoded, Domain::Python, Some(policy), surrogates)
                .map_err(CodecError::python_decode)?,
        ))
    }
    /// For old journal/v1 callers which decode UTF-8 strictly before json.loads.
    /// This entry deliberately does not recognize a BOM or UTF-16/32 bytes.
    pub fn parse_utf8(raw: &[u8], policy: PythonPolicy) -> Result<Self> {
        Ok(Self(
            Parser::parse_policy(raw, Domain::Python, Some(policy))
                .map_err(CodecError::python_decode)?,
        ))
    }
    pub fn canonical_bytes(&self) -> Result<Vec<u8>> {
        self.0
            .encode(Domain::Python)
            .map_err(CodecError::python_encode)
    }
    /// Frozen legacy helper for compatibility comparison only. This is not
    /// PG identity: numbers retain Python repr and keys use PG ordering.
    pub fn legacy_pg_bytes(&self) -> Result<Vec<u8>> {
        self.0
            .encode_as(Domain::Pg, true)
            .map_err(CodecError::python_encode)
    }
    pub fn member(&self, key: &str) -> Option<Self> {
        let Node::Object(items) = &self.0.nodes[self.0.root] else {
            return None;
        };
        let key: Text = key.chars().map(u32::from).collect();
        let mut doc = self.0.clone();
        doc.root = *items.get(&key)?;
        Some(Self(doc))
    }
    pub fn object_len(&self) -> Option<usize> {
        if let Node::Object(items) = &self.0.nodes[self.0.root] {
            Some(items.len())
        } else {
            None
        }
    }
    pub fn text(&self) -> Option<String> {
        let Node::String(text) = &self.0.nodes[self.0.root] else {
            return None;
        };
        text.iter().map(|c| char::from_u32(*c)).collect()
    }
    pub fn number(&self) -> Option<&str> {
        if let Node::Number(n) = &self.0.nodes[self.0.root] {
            Some(n)
        } else {
            None
        }
    }
    pub fn boolean(&self) -> Option<bool> {
        if let Node::Bool(b) = &self.0.nodes[self.0.root] {
            Some(*b)
        } else {
            None
        }
    }
    pub fn string_array(&self) -> Option<Vec<String>> {
        let Node::Array(items) = &self.0.nodes[self.0.root] else {
            return None;
        };
        items
            .iter()
            .map(|i| {
                let Node::String(text) = &self.0.nodes[*i] else {
                    return None;
                };
                text.iter().map(|c| char::from_u32(*c)).collect()
            })
            .collect()
    }
    pub fn category(&self) -> &'static str {
        match &self.0.nodes[self.0.root] {
            Node::Null => "NoneType",
            Node::Bool(_) => "bool",
            Node::String(_) => "str",
            Node::Number(n) if n.contains(['.', 'e']) || n.ends_with("Infinity") || n == "NaN" => {
                "float"
            }
            Node::Number(_) => "int",
            Node::Array(_) => "list",
            Node::Object(_) => "dict",
        }
    }
    /// Parse an actual Python canonical transmission before PG interpretation.
    pub fn pg_from_transmission(&self) -> Result<PgExactSource> {
        PgExactSource::parse(&self.canonical_bytes()?)
    }
}
/// Borrowed, read-only arena projection. Strings retain Python codepoints,
/// including isolated surrogates; this view never encodes or normalizes them.
#[derive(Clone, Copy)]
pub struct PythonView<'a> {
    document: &'a Document,
    node: usize,
}
impl PythonValue {
    pub fn view(&self) -> PythonView<'_> {
        PythonView {
            document: &self.0,
            node: self.0.root,
        }
    }
}
impl<'a> PythonView<'a> {
    pub fn member(self, key: &str) -> Option<Self> {
        let Node::Object(items) = &self.document.nodes[self.node] else {
            return None;
        };
        let key: Text = key.chars().map(u32::from).collect();
        Some(Self {
            document: self.document,
            node: *items.get(&key)?,
        })
    }
    pub fn object_items(self) -> Option<impl Iterator<Item = (&'a [u32], Self)> + 'a> {
        let Node::Object(items) = &self.document.nodes[self.node] else {
            return None;
        };
        Some(items.iter().map(move |(key, node)| {
            (
                key.as_slice(),
                Self {
                    document: self.document,
                    node: *node,
                },
            )
        }))
    }
    /// First insertion order, retaining each duplicate key's last value.
    /// This does not change canonical encoding or the existing object iterator.
    pub fn object_items_in_input_order(
        self,
    ) -> Option<impl Iterator<Item = (&'a [u32], Self)> + 'a> {
        let Node::Object(items) = &self.document.nodes[self.node] else {
            return None;
        };
        let order = self.document.object_order.get(&self.node)?;
        Some(order.iter().map(move |key| {
            (
                key.as_slice(),
                Self {
                    document: self.document,
                    node: *items.get(key).expect("parser input-order key exists"),
                },
            )
        }))
    }
    pub(crate) fn node_index(self) -> usize {
        self.node
    }
    /// Validate a materialized Python value before reusing the strict J encoder.
    pub fn compact_value(self) -> Result<CompactValue> {
        let mut pending = vec![self.node];
        while let Some(index) = pending.pop() {
            match &self.document.nodes[index] {
                Node::Number(number) => {
                    if number.contains(['.', 'e', 'E'])
                        || matches!(number.as_str(), "NaN" | "Infinity" | "-Infinity")
                    {
                        return Err(CodecError::new(
                            "non_integer_number",
                            self.document.spans[index].start,
                        ));
                    }
                    j_number(number)?;
                }
                Node::String(text) => scalar(text)?,
                Node::Array(items) => pending.extend(items.iter().rev().copied()),
                Node::Object(items) => {
                    for key in items.keys() {
                        scalar(key)?;
                    }
                    pending.extend(items.values().rev().copied());
                }
                Node::Null | Node::Bool(_) => {}
            }
        }
        let document = self
            .document
            .owned_subtree(self.node)
            .ok_or_else(|| CodecError::new("invalid_input", 0))?;
        Ok(CompactValue(document))
    }
    pub fn array_items(self) -> Option<impl Iterator<Item = Self> + 'a> {
        let Node::Array(items) = &self.document.nodes[self.node] else {
            return None;
        };
        Some(items.iter().map(move |node| Self {
            document: self.document,
            node: *node,
        }))
    }
    pub fn codepoints(self) -> Option<&'a [u32]> {
        if let Node::String(text) = &self.document.nodes[self.node] {
            Some(text)
        } else {
            None
        }
    }
    pub fn number(self) -> Option<&'a str> {
        if let Node::Number(number) = &self.document.nodes[self.node] {
            Some(number)
        } else {
            None
        }
    }
    pub fn boolean(self) -> Option<bool> {
        if let Node::Bool(value) = &self.document.nodes[self.node] {
            Some(*value)
        } else {
            None
        }
    }
    pub fn is_null(self) -> bool {
        matches!(self.document.nodes[self.node], Node::Null)
    }
}
impl CompactValue {
    /// Transfer the strict document without reparsing or encoding.
    pub fn into_python(self) -> PythonValue {
        PythonValue(self.0)
    }
    pub fn parse(raw: &[u8]) -> Result<Self> {
        Ok(Self(Parser::parse(raw, Domain::J)?))
    }
    pub fn canonical_bytes(&self) -> Result<Vec<u8>> {
        self.0.encode(Domain::J)
    }
}

/// Immutable exact identity view with its actual source and token spans.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct PgExactSource {
    raw: Arc<[u8]>,
    document: Document,
    numbers: Vec<PgNumeric>,
}
impl PgExactSource {
    pub fn parse(raw: &[u8]) -> Result<Self> {
        let mut document = Parser::parse(raw, Domain::Pg)?;
        let mut numbers = Vec::new();
        for (index, node) in document.nodes.iter_mut().enumerate() {
            if let Node::Number(token) = node {
                let numeric = PgNumeric::parse(token, document.spans[index].clone())?;
                *token = numeric.text.clone();
                numbers.push(numeric);
            }
        }
        Ok(Self {
            raw: Arc::from(raw),
            document,
            numbers,
        })
    }
    pub fn source_bytes(&self) -> &[u8] {
        &self.raw
    }
    pub fn numeric_sources(&self) -> &[PgNumeric] {
        &self.numbers
    }
    pub fn canonical_bytes(&self) -> Result<Vec<u8>> {
        self.document.encode(Domain::Pg)
    }
    /// The business view is decoded from actual PG output tokens, not from
    /// the manifest's original tokens or the exact decimal nodes.
    pub fn python_view(&self, policy: PythonPolicy) -> Result<PythonValue> {
        PythonValue::parse(&self.canonical_bytes()?, policy)
    }
}

/// An immutable JSONB wire snapshot. Driver integration belongs to A4;
/// this value validates the version and shares one response's exact spans.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct RawJsonbSnapshot {
    wire: Arc<[u8]>,
    document: Document,
}
#[derive(Clone, Copy, Debug)]
pub enum JsonPath<'a> {
    Key(&'a str),
    Index(usize),
}
impl RawJsonbSnapshot {
    pub fn capture(wire: &[u8]) -> Result<Self> {
        if wire.first() != Some(&1) {
            return Err(CodecError::new("jsonb_wire_version", 0));
        }
        let document = Parser::parse(&wire[1..], Domain::Pg)?;
        // Reject invalid numeric sources before publishing a complete snapshot.
        PgExactSource::parse(&wire[1..])?;
        Ok(Self {
            wire: Arc::from(wire),
            document,
        })
    }
    pub fn wire_bytes(&self) -> &[u8] {
        &self.wire
    }
    pub fn exact_at(&self, path: &[JsonPath<'_>]) -> Result<(Range<usize>, PgExactSource)> {
        let mut node = self.document.root;
        for part in path {
            node = match (part, &self.document.nodes[node]) {
                (JsonPath::Key(key), Node::Object(items)) => {
                    let key: Text = key.chars().map(u32::from).collect();
                    *items
                        .get(&key)
                        .ok_or_else(|| CodecError::new("source_path_missing", 0))?
                }
                (JsonPath::Index(index), Node::Array(items)) => *items
                    .get(*index)
                    .ok_or_else(|| CodecError::new("source_path_missing", 0))?,
                _ => return Err(CodecError::new("source_path_type", 0)),
            };
        }
        let span = self.document.spans[node].clone();
        let span = span.start + 1..span.end + 1;
        let source = PgExactSource::parse(&self.wire[span.clone()])?;
        Ok((span, source))
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct PgNumeric {
    token: String,
    source_span: Range<usize>,
    negative: bool,
    digits: String,
    exponent: i64,
    scale: usize,
    text: String,
}
impl PgNumeric {
    fn parse(token: &str, source_span: Range<usize>) -> Result<Self> {
        let err = || CodecError::new("numeric_out_of_range", source_span.start);
        let negative = token.starts_with('-');
        let body = token.strip_prefix('-').unwrap_or(token);
        let (mantissa, exp) = body.split_once(['e', 'E']).unwrap_or((body, "0"));
        let exp_negative = exp.starts_with('-');
        let exp_digits = exp.trim_start_matches(['+', '-']).trim_start_matches('0');
        if exp_digits.len() > 10 {
            return Err(err());
        }
        let mut exponent = if exp_digits.is_empty() {
            0
        } else {
            exp_digits.parse::<i64>().map_err(|_| err())?
        };
        if exponent > 1_073_741_823 {
            return Err(err());
        }
        if exp_negative {
            exponent = -exponent;
        }
        let (left, right) = mantissa.split_once('.').unwrap_or((mantissa, ""));
        let scale = i64::try_from(right.len())
            .map_err(|_| err())?
            .checked_sub(exponent)
            .ok_or_else(err)?
            .max(0);
        if scale > 16383 {
            return Err(err());
        }
        let mut digits = String::with_capacity(left.len() + right.len());
        digits.push_str(left);
        digits.push_str(right);
        let significant = digits.trim_start_matches('0');
        let point = i64::try_from(left.len())
            .map_err(|_| err())?
            .checked_add(exponent)
            .ok_or_else(err)?;
        let integer_digits = point
            .checked_sub(i64::try_from(digits.len() - significant.len()).map_err(|_| err())?)
            .ok_or_else(err)?;
        if !significant.is_empty() && integer_digits > 131072 {
            return Err(err());
        }
        let scale = usize::try_from(scale).map_err(|_| err())?;
        // All arithmetic and domain checks precede expansion, including zero.
        let size = usize::try_from(if significant.is_empty() {
            1
        } else {
            integer_digits.max(1)
        })
        .map_err(|_| err())?
        .checked_add(scale)
        .and_then(|n| n.checked_add(2))
        .ok_or_else(err)?;
        let mut text = String::new();
        text.try_reserve(size)
            .map_err(|_| CodecError::new("allocation_failed", source_span.start))?;
        if significant.is_empty() {
            text.push('0');
            if scale != 0 {
                text.push('.');
                text.extend(std::iter::repeat_n('0', scale));
            }
        } else {
            if negative {
                text.push('-');
            }
            if point <= 0 {
                text.push_str("0.");
                text.extend(std::iter::repeat_n(
                    '0',
                    usize::try_from(-point).map_err(|_| err())?,
                ));
                text.push_str(&digits);
            } else if point >= digits.len() as i64 {
                text.push_str(significant);
                text.extend(std::iter::repeat_n(
                    '0',
                    usize::try_from(point - digits.len() as i64).map_err(|_| err())?,
                ));
            } else {
                let p = point as usize;
                let whole = digits[..p].trim_start_matches('0');
                text.push_str(if whole.is_empty() { "0" } else { whole });
                text.push('.');
                text.push_str(&digits[p..]);
            }
        }
        Ok(Self {
            token: token.into(),
            source_span,
            negative,
            digits,
            exponent,
            scale,
            text,
        })
    }
    pub fn source_token(&self) -> &str {
        &self.token
    }
    pub fn source_span(&self) -> Range<usize> {
        self.source_span.clone()
    }
    pub fn scale(&self) -> usize {
        self.scale
    }
    pub fn exponent(&self) -> i64 {
        self.exponent
    }
    pub fn negative_source(&self) -> bool {
        self.negative
    }
    pub fn digits(&self) -> &str {
        &self.digits
    }
    pub fn pg_text(&self) -> &str {
        &self.text
    }
}

fn scalar(text: &[u32]) -> Result<()> {
    if text.iter().any(|c| (0xd800..=0xdfff).contains(c)) {
        return Err(CodecError::new("lone_surrogate", 0));
    }
    Ok(())
}
fn j_number(n: &str) -> Result<()> {
    let reason = if matches!(n, "NaN" | "Infinity" | "-Infinity") {
        Some("non_json_constant")
    } else if n.contains(['.', 'e', 'E']) {
        Some("non_integer_number")
    } else if n == "-0" {
        Some("negative_zero")
    } else {
        let digits = n.strip_prefix('-').unwrap_or(n);
        if digits.len() > 16 || (digits.len() == 16 && digits > "9007199254740991") {
            Some("unsafe_integer")
        } else {
            None
        }
    };
    if let Some(reason) = reason {
        return Err(CodecError::new(reason, 0));
    }
    Ok(())
}

fn python_number(token: &str, policy: PythonPolicy) -> Result<String> {
    if matches!(token, "NaN" | "Infinity" | "-Infinity") {
        return Ok(token.into());
    }
    if token.contains(['.', 'e', 'E']) {
        let value = token
            .parse::<f64>()
            .map_err(|_| CodecError::new("invalid_number", 0))?;
        return Ok(python_float_repr(value));
    }
    let digits = token.strip_prefix('-').unwrap_or(token);
    if policy.int_max_str_digits != 0 && digits.len() > policy.int_max_str_digits {
        return Err(CodecError::new("python_integer_limit", 0));
    }
    Ok(if token == "-0" {
        "0".into()
    } else {
        token.into()
    })
}

/// Small unsigned limb arithmetic used only for exact binary64/decimal
/// distances (bounded by binary64 exponents, independent of input JSON ints).
#[derive(Clone, Debug, PartialEq, Eq)]
struct DecimalDistance(Vec<u32>);
impl DecimalDistance {
    fn new(n: u64) -> Self {
        let mut out = Self(vec![n as u32, (n >> 32) as u32]);
        out.trim();
        out
    }
    fn trim(&mut self) {
        while self.0.len() > 1 && self.0.last() == Some(&0) {
            self.0.pop();
        }
    }
    fn times(&self, n: u64) -> Self {
        let mut carry = 0_u128;
        let mut limbs = Vec::with_capacity(self.0.len() + 2);
        for &limb in &self.0 {
            let value = u128::from(limb) * u128::from(n) + carry;
            limbs.push(value as u32);
            carry = value >> 32;
        }
        while carry != 0 {
            limbs.push(carry as u32);
            carry >>= 32;
        }
        let mut out = Self(limbs);
        out.trim();
        out
    }
    fn power10(mut self, exponent: usize) -> Self {
        for _ in 0..exponent {
            self = self.times(10);
        }
        self
    }
    fn shift(mut self, count: usize) -> Self {
        let words = count / 32;
        if words != 0 {
            self.0.splice(0..0, std::iter::repeat_n(0, words));
        }
        if !count.is_multiple_of(32) {
            self = self.times(1_u64 << (count % 32));
        }
        self
    }
    fn compare(&self, other: &Self) -> std::cmp::Ordering {
        self.0
            .len()
            .cmp(&other.0.len())
            .then_with(|| self.0.iter().rev().cmp(other.0.iter().rev()))
    }
    fn distance(&self, other: &Self) -> Self {
        let (large, small) = if self.compare(other).is_lt() {
            (other, self)
        } else {
            (self, other)
        };
        let mut borrow = 0_i64;
        let mut limbs = Vec::with_capacity(large.0.len());
        for (i, &limb) in large.0.iter().enumerate() {
            let difference = i64::from(limb) - i64::from(*small.0.get(i).unwrap_or(&0)) - borrow;
            limbs.push(difference as u32);
            borrow = i64::from(difference < 0);
        }
        let mut out = Self(limbs);
        out.trim();
        out
    }
}

/// Shortest round-trip binary64 decimal, choosing the nearest decimal at the
/// first sufficient precision (ties to even). Rust's explicit precision
/// conversion rounds the exact binary value; default Display is not used.
pub fn python_float_repr(value: f64) -> String {
    if value.is_nan() {
        return "NaN".into();
    }
    if value.is_infinite() {
        return if value.is_sign_negative() {
            "-Infinity"
        } else {
            "Infinity"
        }
        .into();
    }
    if value == 0.0 {
        return if value.is_sign_negative() {
            "-0.0"
        } else {
            "0.0"
        }
        .into();
    }
    let absolute = value.abs();
    let bits = absolute.to_bits();
    let binary_exp = ((bits >> 52) & 0x7ff) as i32;
    let significand = (bits & ((1_u64 << 52) - 1)) | if binary_exp == 0 { 0 } else { 1_u64 << 52 };
    let power = if binary_exp == 0 {
        -1074
    } else {
        binary_exp - 1023 - 52
    };
    let mut selected = None;
    for precision in 0..17 {
        let rounded = format!("{absolute:.precision$e}");
        let (mantissa, exponent) = rounded.split_once('e').expect("scientific formatter");
        let exponent: i32 = exponent.parse().expect("formatter exponent");
        let coefficient: u64 = mantissa.replace('.', "").parse().expect("decimal digits");
        let decimal_power = exponent - precision as i32;
        // At binade boundaries the round-trip interval is asymmetric. The
        // rounded candidate alone is insufficient: test both adjacent decimal
        // grid points, then choose the exact nearest distance and ties to even.
        let exact = DecimalDistance::new(significand)
            .shift(power.max(0) as usize)
            .power10((-decimal_power).max(0) as usize);
        let unit = DecimalDistance::new(1)
            .power10(decimal_power.max(0) as usize)
            .shift((-power).max(0) as usize);
        let mut best: Option<(DecimalDistance, u64)> = None;
        for candidate in coefficient.saturating_sub(1)..=coefficient + 1 {
            if candidate == 0 {
                continue;
            }
            let text = format!("{candidate}e{decimal_power}");
            if !text.parse::<f64>().is_ok_and(|v| v.to_bits() == bits) {
                continue;
            }
            let distance = exact.distance(&unit.times(candidate));
            if best.as_ref().is_none_or(|(old, n)| {
                distance.compare(old).is_lt()
                    || (distance == *old && candidate % 2 == 0 && n % 2 != 0)
            }) {
                best = Some((distance, candidate));
            }
        }
        if let Some((_, coefficient)) = best {
            selected = Some((coefficient.to_string(), decimal_power));
            break;
        }
    }
    let (mut digits, decimal_power) = selected.expect("17 digits round-trip binary64");
    let exponent = digits.len() as i32 - 1 + decimal_power;
    let negative = value.is_sign_negative();
    while digits.len() > 1 && digits.ends_with('0') {
        digits.pop();
    }
    let sign = if negative { "-" } else { "" };
    if !(-4..16).contains(&exponent) {
        let fraction = if digits.len() > 1 {
            format!(".{}", &digits[1..])
        } else {
            String::new()
        };
        format!(
            "{sign}{}{fraction}e{}{:02}",
            &digits[..1],
            if exponent < 0 { '-' } else { '+' },
            exponent.unsigned_abs()
        )
    } else {
        let point = exponent + 1;
        if point <= 0 {
            format!("{sign}0.{}{}", "0".repeat((-point) as usize), digits)
        } else if point as usize >= digits.len() {
            format!(
                "{sign}{digits}{}.0",
                "0".repeat(point as usize - digits.len())
            )
        } else {
            format!(
                "{sign}{}.{}",
                &digits[..point as usize],
                &digits[point as usize..]
            )
        }
    }
}

#[derive(Clone, Copy)]
enum State {
    Value,
    ValueOrEnd,
    Key,
    KeyOrEnd,
    Colon,
    Comma,
    End,
}
struct Frame {
    node: Option<usize>,
    state: State,
    key: Option<Text>,
    members: Vec<(Text, usize)>,
}
struct Parser<'a> {
    text: &'a str,
    pos: usize,
    domain: Domain,
    policy: Option<PythonPolicy>,
    surrogates: BTreeMap<usize, u32>,
    doc: Document,
    frames: Vec<Frame>,
}
impl<'a> Parser<'a> {
    fn parse(raw: &'a [u8], domain: Domain) -> Result<Document> {
        Self::parse_policy(raw, domain, None)
    }
    fn parse_policy(
        raw: &'a [u8],
        domain: Domain,
        policy: Option<PythonPolicy>,
    ) -> Result<Document> {
        Self::parse_surrogates(raw, domain, policy, BTreeMap::new())
    }
    fn parse_surrogates(
        raw: &'a [u8],
        domain: Domain,
        policy: Option<PythonPolicy>,
        surrogates: BTreeMap<usize, u32>,
    ) -> Result<Document> {
        let text = std::str::from_utf8(raw)
            .map_err(|e| CodecError::new("invalid_utf8", e.valid_up_to()))?;
        let mut p = Self {
            text,
            pos: 0,
            domain,
            policy,
            surrogates,
            doc: Document {
                nodes: Vec::new(),
                spans: Vec::new(),
                object_order: BTreeMap::new(),
                root: 0,
                depth: 0,
            },
            frames: vec![Frame {
                node: None,
                state: State::Value,
                key: None,
                members: Vec::new(),
            }],
        };
        while !p.frames.is_empty() {
            while p
                .peek()
                .is_some_and(|c| matches!(c, b' ' | b'\t' | b'\r' | b'\n'))
            {
                p.pos += 1;
            }
            let last = p.frames.len() - 1;
            match p.frames[last].state {
                State::End => {
                    if p.pos != text.len() {
                        return Err(p.error("invalid_json"));
                    }
                    p.frames.pop();
                }
                State::Colon => {
                    p.take(b':')?;
                    p.frames[last].state = State::Value;
                }
                State::Comma => {
                    let node = p.frames[last].node.expect("container");
                    let end = if matches!(p.doc.nodes[node], Node::Array(_)) {
                        b']'
                    } else {
                        b'}'
                    };
                    if p.peek() == Some(end) {
                        p.close()?;
                    } else {
                        p.take(b',')?;
                        p.frames[last].state = if end == b']' {
                            State::Value
                        } else {
                            State::Key
                        };
                    }
                }
                State::Key | State::KeyOrEnd => {
                    if matches!(p.frames[last].state, State::KeyOrEnd) && p.peek() == Some(b'}') {
                        p.close()?;
                        continue;
                    }
                    let key = p.string()?;
                    p.frames[last].key = Some(key);
                    p.frames[last].state = State::Colon;
                }
                State::Value | State::ValueOrEnd => {
                    if matches!(p.frames[last].state, State::ValueOrEnd) && p.peek() == Some(b']') {
                        p.close()?;
                        continue;
                    }
                    let start = p.pos;
                    if matches!(p.peek(), Some(b'{' | b'['))
                        && p.policy.is_some_and(|policy| {
                            policy
                                .max_container_depth
                                .is_some_and(|limit| p.frames.len() > limit)
                        })
                    {
                        return Err(p.error("python_recursion_limit"));
                    }
                    let (mut node, container) = match p.peek() {
                        Some(b'{') => {
                            p.pos += 1;
                            (Node::Object(BTreeMap::new()), Some(State::KeyOrEnd))
                        }
                        Some(b'[') => {
                            p.pos += 1;
                            (Node::Array(Vec::new()), Some(State::ValueOrEnd))
                        }
                        Some(b'"') => (Node::String(p.string()?), None),
                        Some(b't') => {
                            p.literal("true")?;
                            (Node::Bool(true), None)
                        }
                        Some(b'f') => {
                            p.literal("false")?;
                            (Node::Bool(false), None)
                        }
                        Some(b'n') => {
                            p.literal("null")?;
                            (Node::Null, None)
                        }
                        Some(b'N' | b'I') if domain != Domain::Pg => {
                            let literal = if p.peek() == Some(b'N') {
                                "NaN"
                            } else {
                                "Infinity"
                            };
                            p.literal(literal)?;
                            (Node::Number(literal.into()), None)
                        }
                        Some(b'-')
                            if domain != Domain::Pg && text[p.pos..].starts_with("-Infinity") =>
                        {
                            p.literal("-Infinity")?;
                            (Node::Number("-Infinity".into()), None)
                        }
                        Some(b'-' | b'0'..=b'9') => (Node::Number(p.number()?), None),
                        _ => return Err(p.value_error()),
                    };
                    if domain == Domain::J
                        && let Node::Number(token) = &node
                    {
                        j_number(token)?;
                    }
                    if let (Some(policy), Node::Number(token)) = (p.policy, &mut node) {
                        *token = python_number(token, policy).map_err(|error| {
                            if error.reason == "python_integer_limit" {
                                p.budget_error(error.reason, PYTHON_VALUE_ERROR_BUDGET)
                            } else {
                                error
                            }
                        })?;
                    }
                    let index = p.doc.nodes.len();
                    p.doc.nodes.push(node);
                    p.doc.spans.push(start..p.pos);
                    if let Some(parent) = p.frames[last].node {
                        match &mut p.doc.nodes[parent] {
                            Node::Array(items) => items.push(index),
                            Node::Object(_) => {
                                let key = p.frames[last].key.take().expect("object key");
                                p.frames[last].members.push((key, index));
                            }
                            _ => unreachable!(),
                        }
                        p.frames[last].state = State::Comma;
                    } else {
                        p.doc.root = index;
                        p.frames[last].state = State::End;
                    }
                    if let Some(state) = container {
                        p.doc.depth = p.doc.depth.max(p.frames.len());
                        p.frames.push(Frame {
                            node: Some(index),
                            state,
                            key: None,
                            members: Vec::new(),
                        });
                    }
                }
            }
        }
        if domain == Domain::J {
            for node in &p.doc.nodes {
                if let Node::String(text) = node {
                    scalar(text)?;
                }
            }
        }
        Ok(p.doc)
    }
    fn budget_error(&self, reason: &'static str, cost: usize) -> CodecError {
        let depth = self.frames.len().saturating_sub(1);
        let exhausted = self.policy.is_some_and(|policy| {
            policy
                .max_container_depth
                .is_some_and(|limit| depth.checked_add(cost).is_none_or(|needed| needed > limit))
        });
        CodecError::new(
            if exhausted {
                "python_recursion_limit"
            } else {
                reason
            },
            self.pos,
        )
    }
    fn value_error(&self) -> CodecError {
        self.budget_error("invalid_json", PYTHON_VALUE_ERROR_BUDGET)
    }
    fn error(&self, reason: &'static str) -> CodecError {
        if reason == "invalid_json" {
            self.budget_error(reason, PYTHON_JSON_ERROR_BUDGET)
        } else {
            CodecError::new(reason, self.pos)
        }
    }
    fn peek(&self) -> Option<u8> {
        self.text.as_bytes().get(self.pos).copied()
    }
    fn take(&mut self, byte: u8) -> Result<()> {
        if self.peek() != Some(byte) {
            return Err(self.error("invalid_json"));
        }
        self.pos += 1;
        Ok(())
    }
    fn literal(&mut self, literal: &str) -> Result<()> {
        if !self.text[self.pos..].starts_with(literal) {
            return Err(self.value_error());
        }
        self.pos += literal.len();
        Ok(())
    }
    fn close(&mut self) -> Result<()> {
        let frame = self
            .frames
            .pop()
            .ok_or_else(|| self.error("invalid_json"))?;
        let index = frame.node.expect("container");
        if let Node::Object(map) = &mut self.doc.nodes[index] {
            let mut input_order = Vec::new();
            for (key, node) in frame.members {
                if self.domain == Domain::J {
                    if map.contains_key(&key) {
                        return Err(CodecError::new("duplicate_key", self.pos));
                    }
                    scalar(&key)?;
                }
                if !map.contains_key(&key) {
                    input_order.push(key.clone());
                }
                map.insert(key, node);
            }
            self.doc.object_order.insert(index, input_order);
        }
        self.pos += 1;
        self.doc.spans[index].end = self.pos;
        Ok(())
    }
    fn number(&mut self) -> Result<String> {
        let start = self.pos;
        if self.peek() == Some(b'-') {
            self.pos += 1;
        }
        match self.peek() {
            Some(b'0') => self.pos += 1,
            Some(b'1'..=b'9') => {
                while self.peek().is_some_and(|b| b.is_ascii_digit()) {
                    self.pos += 1;
                }
            }
            _ => return Err(self.value_error()),
        }
        if self.peek() == Some(b'.') {
            let saved = self.pos;
            self.pos += 1;
            let digits = self.pos;
            while self.peek().is_some_and(|b| b.is_ascii_digit()) {
                self.pos += 1;
            }
            if digits == self.pos {
                self.pos = saved;
            }
        }
        if self.peek().is_some_and(|b| matches!(b, b'e' | b'E')) {
            let saved = self.pos;
            self.pos += 1;
            if self.peek().is_some_and(|b| matches!(b, b'+' | b'-')) {
                self.pos += 1;
            }
            let digits = self.pos;
            while self.peek().is_some_and(|b| b.is_ascii_digit()) {
                self.pos += 1;
            }
            if digits == self.pos {
                self.pos = saved;
            }
        }
        Ok(self.text[start..self.pos].into())
    }
    fn hex4(&mut self) -> Result<u32> {
        let mut n = 0;
        for _ in 0..4 {
            let c = self.peek().ok_or_else(|| self.error("invalid_json"))?;
            n = n * 16
                + char::from(c)
                    .to_digit(16)
                    .ok_or_else(|| self.error("invalid_json"))?;
            self.pos += 1;
        }
        Ok(n)
    }
    fn string(&mut self) -> Result<Text> {
        self.take(b'"')?;
        let mut out = Vec::new();
        loop {
            let c = self.peek().ok_or_else(|| self.error("invalid_json"))?;
            if c == b'"' {
                self.pos += 1;
                break;
            }
            let value = if c == b'\\' {
                self.pos += 1;
                let escape = self.peek().ok_or_else(|| self.error("invalid_json"))?;
                self.pos += 1;
                match escape {
                    b'"' | b'\\' | b'/' => u32::from(escape),
                    b'b' => 8,
                    b'f' => 12,
                    b'n' => 10,
                    b'r' => 13,
                    b't' => 9,
                    b'u' => {
                        let high = self.hex4()?;
                        if (0xd800..=0xdbff).contains(&high)
                            && self.text[self.pos..].starts_with("\\u")
                        {
                            let saved = self.pos;
                            self.pos += 2;
                            let low = self.hex4()?;
                            if (0xdc00..=0xdfff).contains(&low) {
                                0x10000 + (high - 0xd800) * 1024 + low - 0xdc00
                            } else {
                                self.pos = saved;
                                high
                            }
                        } else {
                            high
                        }
                    }
                    _ => return Err(self.error("invalid_json")),
                }
            } else {
                if c < 32 {
                    return Err(self.error("invalid_json"));
                }
                let ch = self.text[self.pos..].chars().next().expect("utf8");
                let point = self
                    .surrogates
                    .get(&self.pos)
                    .copied()
                    .unwrap_or(u32::from(ch));
                self.pos += ch.len_utf8();
                point
            };
            if self.domain == Domain::Pg && (0xd800..=0xdfff).contains(&value) {
                return Err(self.error("lone_surrogate"));
            }
            if self.domain == Domain::Pg && value == 0 {
                return Err(self.error("pg_nul"));
            }
            out.push(value);
        }
        Ok(out)
    }
}

fn quote_deferred(
    text: &[u32],
    out: &mut Vec<u8>,
    defer: bool,
    surrogate: &mut bool,
) -> Result<()> {
    if !defer {
        return quote(text, out);
    }
    let mut safe = Vec::with_capacity(text.len());
    for &c in text {
        if (0xd800..=0xdfff).contains(&c) {
            *surrogate = true;
            safe.push(0xfffd);
        } else {
            safe.push(c);
        }
    }
    // A deferred UTF-8 failure never publishes these temporary bytes.
    quote(&safe, out)
}

fn quote(text: &[u32], out: &mut Vec<u8>) -> Result<()> {
    out.push(b'"');
    for &c in text {
        let escaped = match c {
            8 => Some(b"\\b".as_slice()),
            9 => Some(b"\\t".as_slice()),
            10 => Some(b"\\n".as_slice()),
            12 => Some(b"\\f".as_slice()),
            13 => Some(b"\\r".as_slice()),
            34 => Some(b"\\\"".as_slice()),
            92 => Some(b"\\\\".as_slice()),
            _ => None,
        };
        if let Some(s) = escaped {
            out.extend_from_slice(s);
        } else if c < 32 {
            out.extend_from_slice(format!("\\u{c:04x}").as_bytes());
        } else {
            let ch = char::from_u32(c).ok_or_else(|| CodecError::new("lone_surrogate", 0))?;
            out.extend_from_slice(ch.encode_utf8(&mut [0; 4]).as_bytes());
        }
    }
    out.push(b'"');
    Ok(())
}
impl Document {
    /// Relative depth uses an explicit stack, independent of the selected arena's size.
    fn relative_container_depth(&self, root: usize) -> usize {
        let mut pending = vec![(root, 1usize)];
        let mut deepest = 0;
        while let Some((index, depth)) = pending.pop() {
            match &self.nodes[index] {
                Node::Array(items) => {
                    deepest = deepest.max(depth);
                    pending.extend(items.iter().map(|child| (*child, depth + 1)));
                }
                Node::Object(items) => {
                    deepest = deepest.max(depth);
                    pending.extend(items.values().map(|child| (*child, depth + 1)));
                }
                _ => {}
            }
        }
        deepest
    }
    // Snapshot the full arena, preserving original spans and order. This is
    // semantic ownership, never independent raw/PG approval provenance.
    fn owned_subtree(&self, root: usize) -> Option<Self> {
        if root >= self.nodes.len() {
            return None;
        }
        let mut document = self.clone();
        document.root = root;
        document.depth = self.relative_container_depth(root);
        Some(document)
    }
    fn encode(&self, domain: Domain) -> Result<Vec<u8>> {
        self.encode_as(domain, false)
    }
    fn encode_as(&self, domain: Domain, helper: bool) -> Result<Vec<u8>> {
        enum Work<'a> {
            Node(usize),
            Bytes(&'static [u8]),
            Key(&'a [u32]),
        }
        let mut work = vec![Work::Node(self.root)];
        let mut out = Vec::new();
        let mut surrogate = false;
        let comma: &[u8] = if domain == Domain::Pg { b", " } else { b"," };
        let colon: &[u8] = if domain == Domain::Pg { b": " } else { b":" };
        while let Some(item) = work.pop() {
            match item {
                Work::Bytes(raw) => out.extend_from_slice(raw),
                Work::Key(text) => {
                    quote_deferred(text, &mut out, domain == Domain::Python, &mut surrogate)?
                }
                Work::Node(index) => match &self.nodes[index] {
                    Node::Null => out.extend_from_slice(b"null"),
                    Node::Bool(value) => {
                        out.extend_from_slice(if *value { b"true" } else { b"false" })
                    }
                    Node::String(text) => quote_deferred(
                        text,
                        &mut out,
                        domain == Domain::Python || helper,
                        &mut surrogate,
                    )?,
                    Node::Number(n) => {
                        if matches!(n.as_str(), "NaN" | "Infinity" | "-Infinity") {
                            return Err(CodecError::new(
                                "non_finite_number",
                                self.spans[index].start,
                            ));
                        }
                        out.extend_from_slice(n.as_bytes());
                    }
                    Node::Array(items) => {
                        work.push(Work::Bytes(b"]"));
                        for (i, node) in items.iter().enumerate().rev() {
                            work.push(Work::Node(*node));
                            if i != 0 {
                                work.push(Work::Bytes(comma));
                            }
                        }
                        work.push(Work::Bytes(b"["));
                    }
                    Node::Object(items) => {
                        let mut keys: Vec<_> = items.keys().collect();
                        if domain == Domain::Pg {
                            for key in &keys {
                                scalar(key)?;
                            }
                            keys.sort_by_cached_key(|key| {
                                let bytes: Vec<u8> = key
                                    .iter()
                                    .flat_map(|c| {
                                        char::from_u32(*c)
                                            .expect("PG scalar")
                                            .to_string()
                                            .into_bytes()
                                    })
                                    .collect();
                                (bytes.len(), bytes)
                            });
                        }
                        work.push(Work::Bytes(b"}"));
                        for (i, key) in keys.iter().enumerate().rev() {
                            work.push(Work::Node(items[*key]));
                            work.push(Work::Bytes(colon));
                            work.push(Work::Key(key));
                            if i != 0 {
                                work.push(Work::Bytes(comma));
                            }
                        }
                        work.push(Work::Bytes(b"{"));
                    }
                },
            }
        }
        if surrogate {
            return Err(CodecError::new("lone_surrogate", 0));
        }
        Ok(out)
    }
}
