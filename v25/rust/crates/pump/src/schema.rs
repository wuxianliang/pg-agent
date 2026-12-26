//! B1 source integration candidate. Uncompiled, unreviewed and unaccepted.
//! Oracle: v24/host/tool_schema.py and canonical.py. No capabilities or I/O.
use crate::canonical::{
    CompactValue, PythonArenaBuilder, PythonNodeHandle, PythonPolicy, PythonValue,
};
use std::cmp::Ordering;
use std::collections::BTreeSet;
use std::sync::Arc;

pub const SAFE: i64 = 9_007_199_254_740_991;
pub type Result<T> = std::result::Result<T, Failure>;
pub type ObjectMember = (Option<Vec<u32>>, usize);
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Failure {
    pub class: &'static str,
    pub reason: Option<&'static str>,
    pub stage: &'static str,
    pub path: Option<Vec<u32>>,
    pub rule: Option<&'static str>,
}
impl Failure {
    pub fn stable(class: &'static str, reason: &'static str, stage: &'static str) -> Self {
        Self {
            class,
            reason: Some(reason),
            stage,
            path: None,
            rule: None,
        }
    }
    pub fn exception(class: &'static str, stage: &'static str) -> Self {
        Self {
            class,
            reason: None,
            stage,
            path: None,
            rule: None,
        }
    }
    pub fn instance(path: Vec<u32>, rule: &'static str) -> Self {
        Self {
            class: "InstanceError",
            reason: None,
            stage: "schema.instance",
            path: Some(path),
            rule: Some(rule),
        }
    }
    pub fn canonical(reason: &'static str) -> Self {
        Self::stable("CanonicalError", reason, "J")
    }
    pub fn is_resource(&self) -> bool {
        matches!(self.class, "MemoryError" | "RecursionError")
    }
}

/// Flat immutable ownership avoids recursive destruction of deep values.
/// Non-JSON nodes represent direct Python API inputs, not Python execution.
#[derive(Clone, Debug)]
pub enum Node {
    Null,
    Bool(bool),
    Number(String),
    Text(Vec<u32>),
    List(Vec<usize>),
    Object {
        members: Vec<(Option<Vec<u32>>, usize)>,
        exact: bool,
    },
    Tuple(Vec<usize>),
    Opaque,
}
#[derive(Clone, Debug)]
struct Arena {
    nodes: Vec<Node>,
    source: Option<PythonValue>,
    source_nodes: Vec<usize>,
}
#[derive(Clone, Debug)]
pub struct Value {
    arena: Arc<Arena>,
    root: usize,
}
#[derive(Clone, Copy)]
pub struct View<'a> {
    arena: &'a Arena,
    index: usize,
}
impl Value {
    pub fn from_nodes(mut nodes: Vec<Node>, root: usize) -> Result<Self> {
        // Materialized Python dict: last value, first insertion position.
        // None keys carry only a non-string-key negative recipe, not key identity.
        for node in &mut nodes {
            if let Node::Object { members, .. } = node {
                let mut unique: Vec<(Option<Vec<u32>>, usize)> = Vec::new();
                for (key, value) in std::mem::take(members) {
                    if let Some(position) = key.as_ref().and_then(|key| {
                        unique.iter().position(|(old, _)| old.as_ref() == Some(key))
                    }) {
                        unique[position].1 = value;
                    } else {
                        unique.push((key, value));
                    }
                }
                *members = unique;
            }
        }
        if root >= nodes.len() {
            return Err(Failure::exception("ValueError", "direct.graph"));
        }
        for node in &nodes {
            let invalid_points = match node {
                Node::Text(s) => s.iter().any(|p| *p > 0x10ffff),
                Node::Object { members, .. } => members
                    .iter()
                    .filter_map(|(k, _)| k.as_ref())
                    .any(|k| k.iter().any(|p| *p > 0x10ffff)),
                _ => false,
            };
            if invalid_points {
                return Err(Failure::exception("ValueError", "direct.graph.codepoint"));
            }
            let children: Vec<usize> = match node {
                Node::List(v) | Node::Tuple(v) => v.clone(),
                Node::Object { members, .. } => members.iter().map(|(_, i)| *i).collect(),
                _ => Vec::new(),
            };
            if children.iter().any(|i| *i >= nodes.len()) {
                return Err(Failure::exception("ValueError", "direct.graph"));
            }
        }
        Ok(Self {
            arena: Arc::new(Arena {
                nodes,
                source: None,
                source_nodes: Vec::new(),
            }),
            root,
        })
    }
    pub fn from_python(source: PythonValue) -> Result<Self> {
        let mut nodes = vec![Node::Null];
        let mut source_nodes = Vec::new();
        let mut pending = vec![(0, source.view())];
        while let Some((slot, view)) = pending.pop() {
            source_nodes.resize(nodes.len(), 0);
            source_nodes[slot] = view.node_index();
            let node = if let Some(items) = view.object_items_in_input_order() {
                let mut members = Vec::new();
                for (key, child) in items {
                    let index = nodes.len();
                    nodes.push(Node::Null);
                    members.push((Some(key.to_vec()), index));
                    pending.push((index, child));
                }
                Node::Object {
                    members,
                    exact: true,
                }
            } else if let Some(items) = view.array_items() {
                let mut children = Vec::new();
                for child in items {
                    let index = nodes.len();
                    nodes.push(Node::Null);
                    children.push(index);
                    pending.push((index, child));
                }
                Node::List(children)
            } else if let Some(text) = view.codepoints() {
                Node::Text(text.to_vec())
            } else if let Some(number) = view.number() {
                Node::Number(number.to_owned())
            } else if let Some(b) = view.boolean() {
                Node::Bool(b)
            } else {
                Node::Null
            };
            nodes[slot] = node;
        }
        drop(pending);
        Ok(Self {
            arena: Arc::new(Arena {
                nodes,
                source: Some(source),
                source_nodes,
            }),
            root: 0,
        })
    }
    pub fn parse_python(raw: &[u8], policy: PythonPolicy) -> Result<Self> {
        Self::from_python(
            PythonValue::parse(raw, policy)
                .map_err(|e| Failure::stable("CodecError", e.reason, "python_decode"))?,
        )
    }
    pub fn parse_j(raw: &[u8]) -> Result<Self> {
        // One strict parse. The proposed immutable conversion shares the parsed document.
        let strict = CompactValue::parse(raw).map_err(|e| Failure::canonical(e.reason))?;
        Self::from_python(strict.into_python())
    }
    pub fn view(&self) -> View<'_> {
        View {
            arena: &self.arena,
            index: self.root,
        }
    }
    pub fn legacy_pg_bytes(&self) -> Result<Vec<u8>> {
        self.view()
            .materialized_owned(true)?
            .legacy_pg_bytes()
            .map_err(helper_failure)
    }
}
impl<'a> View<'a> {
    pub(crate) fn identity(self) -> usize {
        self.index
    }
    pub fn node(self) -> &'a Node {
        &self.arena.nodes[self.index]
    }
    pub fn own(self) -> Value {
        Value {
            arena: Arc::new(self.arena.clone()),
            root: self.index,
        }
    }
    pub fn object(self) -> Option<&'a [ObjectMember]> {
        match self.node() {
            Node::Object { members, .. } => Some(members),
            _ => None,
        }
    }
    pub fn exact_dict(self) -> bool {
        matches!(self.node(), Node::Object { exact: true, .. })
    }
    pub fn list(self) -> Option<&'a [usize]> {
        match self.node() {
            Node::List(items) => Some(items),
            _ => None,
        }
    }
    pub(crate) fn child(self, index: usize) -> Self {
        Self {
            arena: self.arena,
            index,
        }
    }
    pub fn member(self, name: &str) -> Option<Self> {
        let points = cps(name);
        self.member_points(&points)
    }
    pub fn member_points(self, name: &[u32]) -> Option<Self> {
        // Direct graph construction must provide materialized dict state: unique keys.
        self.object()?
            .iter()
            .rev()
            .find(|(k, _)| k.as_deref() == Some(name))
            .map(|(_, i)| self.child(*i))
    }
    pub fn text(self) -> Option<&'a [u32]> {
        if let Node::Text(s) = self.node() {
            Some(s)
        } else {
            None
        }
    }
    pub fn number(self) -> Option<&'a str> {
        if let Node::Number(s) = self.node() {
            Some(s)
        } else {
            None
        }
    }
    pub fn boolean(self) -> Option<bool> {
        if let Node::Bool(b) = self.node() {
            Some(*b)
        } else {
            None
        }
    }
    pub fn is_null(self) -> bool {
        matches!(self.node(), Node::Null)
    }
    pub fn integer(self) -> Option<&'a str> {
        self.number().filter(|s| is_integer_token(s))
    }
    pub fn safe_int(self) -> Option<i64> {
        let n = self.integer()?.parse::<i64>().ok()?;
        (-SAFE..=SAFE).contains(&n).then_some(n)
    }
    pub fn is_text(self, expected: &str) -> bool {
        self.text().is_some_and(|s| s == cps(expected))
    }
    pub fn key_set(self, names: &[&str]) -> bool {
        self.object().is_some_and(|m| {
            m.len() == names.len()
                && m.iter().all(|(k, _)| {
                    k.as_ref()
                        .is_some_and(|k| names.iter().any(|s| k == &cps(s)))
                })
        })
    }
    pub fn truthy(self) -> bool {
        match self.node() {
            Node::Null => false,
            Node::Bool(b) => *b,
            Node::Text(s) => !s.is_empty(),
            Node::List(v) | Node::Tuple(v) => !v.is_empty(),
            Node::Object { members, .. } => !members.is_empty(),
            Node::Number(n) => n.parse::<f64>() != Ok(0.0),
            Node::Opaque => true,
        }
    }
    pub fn numeric_eq_int(self, expected: i64) -> bool {
        match self.node() {
            Node::Bool(b) => i64::from(*b) == expected,
            Node::Number(_) if self.integer().is_some() => {
                int_cmp(self.integer().unwrap(), &expected.to_string()) == Ordering::Equal
            }
            Node::Number(n) => n.parse::<f64>().is_ok_and(|n| n == expected as f64),
            _ => false,
        }
    }
    /// Product bytes are emitted only by the canonical Document encoder.
    /// All proposed APIs below are UNVERIFIED until implemented and fully regressed.
    pub fn j_bytes(self) -> Result<Vec<u8>> {
        let materialized = if self.arena.source.is_some() {
            self.canonical_owned()?
        } else {
            self.gate_graph_to_canonical(false, true)?
        };
        materialized
            .view()
            .compact_value()
            .and_then(|v| v.canonical_bytes())
            .map_err(|e| Failure::canonical(e.reason))
    }
    pub fn canonical_owned(self) -> Result<PythonValue> {
        self.materialized_owned(false)
    }
    fn materialized_owned(self, helper: bool) -> Result<PythonValue> {
        if let Some(source) = &self.arena.source {
            return source
                .subtree_index(self.arena.source_nodes[self.index])
                .ok_or_else(|| Failure::exception("ValueError", "canonical.subtree"));
        }
        self.gate_graph_to_canonical(helper, false)
    }
    /// One destination arena; cached entries are origin-bound handles, never
    /// whole subtree documents. H admits Python numbers/surrogates/tuples;
    /// J's numeric/scalar checks remain at compact_value(), its original boundary.
    fn gate_graph_to_canonical(self, helper: bool, strict: bool) -> Result<PythonValue> {
        enum Work {
            Enter(usize),
            Leave(usize),
        }
        let mut arena = PythonArenaBuilder::new();
        let mut state = vec![0u8; self.arena.nodes.len()];
        let mut values: Vec<Option<PythonNodeHandle>> = vec![None; self.arena.nodes.len()];
        let mut stack = vec![Work::Enter(self.index)];
        let missing = || Failure::exception("ValueError", "materialize.handle");
        while let Some(work) = stack.pop() {
            match work {
                Work::Enter(i) => {
                    if state[i] == 2 {
                        continue;
                    }
                    if state[i] == 1 {
                        return Err(if helper {
                            Failure::exception("UnverifiedDomain", "H.cycle")
                        } else {
                            Failure::canonical("circular_reference")
                        });
                    }
                    // Boundary checks follow that boundary's traversal order;
                    // materialization alone does not impose J on Python values.
                    if let Node::Number(number) = self.child(i).node() {
                        if strict && !is_integer_token(number) {
                            return Err(Failure::canonical("non_integer_number"));
                        }
                        if strict && self.child(i).safe_int().is_none() {
                            return Err(Failure::canonical("unsafe_integer"));
                        }
                        if helper
                            && !is_integer_token(number)
                            && number.parse::<f64>().is_ok_and(|n| !n.is_finite())
                        {
                            return Err(Failure::exception("ValueError", "H.encode"));
                        }
                    }
                    if let Node::Text(text) = self.child(i).node() {
                        if helper {
                            utf8(text).map_err(|_| {
                                Failure::exception("UnicodeEncodeError", "H.encode")
                            })?;
                        }
                        if strict {
                            PythonValue::from_text(text.clone())
                                .map_err(builder_failure)?
                                .view()
                                .compact_value()
                                .map_err(|e| Failure::canonical(e.reason))?;
                        }
                    }
                    let scalar = match self.child(i).node() {
                        Node::Null => Some(arena.null()),
                        Node::Bool(b) => Some(arena.boolean(*b)),
                        Node::Text(s) => Some(arena.text(s.clone()).map_err(builder_failure)?),
                        Node::Number(n) => Some(arena.number(n).map_err(builder_failure)?),
                        _ => None,
                    };
                    if let Some(value) = scalar {
                        values[i] = Some(value);
                        state[i] = 2;
                        continue;
                    }
                    let children: Vec<usize> = match self.child(i).node() {
                        Node::List(a) => a.clone(),
                        Node::Tuple(a) if helper => a.clone(),
                        Node::Object { members, .. } => {
                            if members.iter().any(|(k, _)| k.is_none()) {
                                return Err(if helper {
                                    Failure::exception("AttributeError", "schema.instance.sort")
                                } else {
                                    Failure::canonical("non_string_key")
                                });
                            }
                            let mut ordered = Vec::new();
                            for (key, child) in members {
                                let key = key.as_ref().ok_or_else(missing)?;
                                if helper || strict {
                                    let bytes = utf8(key)
                                        .map_err(|_| {
                                            if helper {
                                                Failure::exception("UnicodeEncodeError", "H.encode")
                                            } else {
                                                Failure::canonical("lone_surrogate")
                                            }
                                        })?
                                        .into_bytes();
                                    ordered.push((bytes, *child));
                                }
                            }
                            if helper {
                                ordered.sort_by(|a, b| (a.0.len(), &a.0).cmp(&(b.0.len(), &b.0)));
                            }
                            if strict {
                                ordered.sort_by(|a, b| a.0.cmp(&b.0));
                            }
                            if helper || strict {
                                ordered.into_iter().map(|(_, child)| child).collect()
                            } else {
                                members.iter().map(|(_, child)| *child).collect()
                            }
                        }
                        _ => {
                            return Err(if helper {
                                Failure::exception("TypeError", "H.encode")
                            } else {
                                Failure::canonical("unsupported_json_value")
                            });
                        }
                    };
                    state[i] = 1;
                    stack.push(Work::Leave(i));
                    for child in children.into_iter().rev() {
                        stack.push(Work::Enter(child));
                    }
                }
                Work::Leave(i) => {
                    let value = match self.child(i).node() {
                        Node::List(items) | Node::Tuple(items) => {
                            let handles = items
                                .iter()
                                .map(|i| values[*i].clone().ok_or_else(missing))
                                .collect::<Result<Vec<_>>>()?;
                            arena.array(handles).map_err(builder_failure)?
                        }
                        Node::Object { members, .. } => {
                            let handles = members
                                .iter()
                                .map(|(key, i)| {
                                    Ok((
                                        key.clone().ok_or_else(missing)?,
                                        values[*i].clone().ok_or_else(missing)?,
                                    ))
                                })
                                .collect::<Result<Vec<_>>>()?;
                            arena.object(handles).map_err(builder_failure)?
                        }
                        _ => return Err(missing()),
                    };
                    values[i] = Some(value);
                    state[i] = 2;
                }
            }
        }
        arena
            .finish(values[self.index].take().ok_or_else(missing)?)
            .map_err(builder_failure)
    }
}
pub fn cps(s: &str) -> Vec<u32> {
    s.chars().map(u32::from).collect()
}
pub fn utf8(points: &[u32]) -> Result<String> {
    points
        .iter()
        .map(|p| char::from_u32(*p).ok_or_else(|| Failure::canonical("lone_surrogate")))
        .collect()
}
pub fn quote(points: &[u32]) -> Result<Vec<u8>> {
    // Existing canonical scalar quoting, not serde_json or a B1 formatter.
    PythonValue::from_text(points.to_vec())
        .map_err(builder_failure)?
        .view()
        .compact_value()
        .and_then(|v| v.canonical_bytes())
        .map_err(|e| Failure::canonical(e.reason))
}
pub fn is_integer_token(s: &str) -> bool {
    let digits = s.strip_prefix('-').unwrap_or(s);
    !digits.is_empty() && digits.bytes().all(|b| b.is_ascii_digit())
}
pub fn int_cmp(left: &str, right: &str) -> Ordering {
    fn parts(s: &str) -> (bool, &str) {
        let d = s.trim_start_matches('-').trim_start_matches('0');
        (
            !d.is_empty() && s.starts_with('-'),
            if d.is_empty() { "0" } else { d },
        )
    }
    let (ln, l) = parts(left);
    let (rn, r) = parts(right);
    if ln != rn {
        return if ln {
            Ordering::Less
        } else {
            Ordering::Greater
        };
    }
    let order = l.len().cmp(&r.len()).then_with(|| l.cmp(r));
    if ln { order.reverse() } else { order }
}
pub fn path_child(parent: &[u32], name: &[u32]) -> Result<Vec<u32>> {
    let identifier = name
        .first()
        .is_some_and(|p| *p == 95 || (*p <= 127 && (*p as u8).is_ascii_alphabetic()))
        && name
            .iter()
            .all(|p| *p == 95 || (*p <= 127 && (*p as u8).is_ascii_alphanumeric()));
    let mut result = parent.to_vec();
    if identifier {
        result.push(46);
        result.extend(name);
    } else {
        result.push(91);
        result
            .extend(cps(std::str::from_utf8(&quote(name)?)
                .map_err(|_| Failure::canonical("lone_surrogate"))?));
        result.push(93);
    }
    Ok(result)
}
fn unsupported() -> Failure {
    Failure::stable("SchemaError", "unsupported_schema", "schema.approval")
}
const ALLOWED: &[&str] = &[
    "type",
    "properties",
    "required",
    "additionalProperties",
    "items",
    "minItems",
    "maxItems",
    "minLength",
    "maxLength",
    "minimum",
    "maximum",
    "enum",
    "description",
];
const TYPES: &[&str] = &["object", "array", "string", "integer", "boolean", "null"];
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum SchemaKind {
    Parameters,
    OutputSchema,
}
impl SchemaKind {
    pub fn parse(s: &str) -> Result<Self> {
        match s {
            "parameters" => Ok(Self::Parameters),
            "output_schema" => Ok(Self::OutputSchema),
            _ => Err(Failure::exception("ValueError", "schema.kind")),
        }
    }
}
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Metrics {
    pub depth: usize,
    pub nodes: usize,
    pub max_properties: usize,
    pub max_enum: usize,
}
fn declared(schema: View<'_>) -> Result<Option<Vec<String>>> {
    let Some(value) = schema.member("type") else {
        return Ok(None);
    };
    let values = if let Some(s) = value.text() {
        vec![utf8(s).map_err(|_| unsupported())?]
    } else if let Some(a) = value.list() {
        if !(2..=4).contains(&a.len()) {
            return Err(unsupported());
        }
        a.iter()
            .map(|i| {
                value
                    .child(*i)
                    .text()
                    .ok_or_else(unsupported)
                    .and_then(|s| utf8(s).map_err(|_| unsupported()))
            })
            .collect::<Result<Vec<_>>>()?
    } else {
        return Err(unsupported());
    };
    if values.iter().any(|s| !TYPES.contains(&s.as_str()))
        || values.iter().collect::<BTreeSet<_>>().len() != values.len()
    {
        return Err(unsupported());
    }
    Ok(Some(values))
}
fn declares(declared: &Option<Vec<String>>, kind: &str) -> bool {
    declared
        .as_ref()
        .is_none_or(|v| v.iter().any(|s| s == kind))
}
fn check_schema(schema: View<'_>, depth: usize, metrics: &mut Metrics) -> Result<()> {
    let members = schema.object().ok_or_else(unsupported)?;
    if members.iter().any(|(k, _)| {
        k.as_ref()
            .is_none_or(|k| !ALLOWED.iter().any(|s| k == &cps(s)))
    }) {
        return Err(unsupported());
    }
    metrics.nodes += 1;
    metrics.depth = metrics.depth.max(depth);
    if depth > 16 || metrics.nodes > 256 {
        return Err(unsupported());
    }
    let types = declared(schema)?;
    if schema
        .member("description")
        .is_some_and(|v| v.text().is_none())
    {
        return Err(unsupported());
    }
    if let Some(properties) = schema.member("properties") {
        let entries = properties.object().ok_or_else(unsupported)?;
        if entries.len() > 128
            || entries.iter().any(|(k, _)| k.is_none())
            || !declares(&types, "object")
        {
            return Err(unsupported());
        }
        metrics.max_properties = metrics.max_properties.max(entries.len());
        for (_, index) in entries {
            check_schema(properties.child(*index), depth + 1, metrics)?;
        }
    }
    if let Some(required) = schema.member("required") {
        let names = required.list().ok_or_else(unsupported)?;
        let properties = schema.member("properties").ok_or_else(unsupported)?;
        let mut seen = BTreeSet::new();
        for i in names {
            let name = required.child(*i).text().ok_or_else(unsupported)?;
            if !seen.insert(name.to_vec()) || properties.member_points(name).is_none() {
                return Err(unsupported());
            }
        }
    }
    if let Some(additional) = schema.member("additionalProperties")
        && (additional.boolean().is_none() || !declares(&types, "object"))
    {
        return Err(unsupported());
    }
    let object_shape = schema.member("properties").is_some()
        || schema.member("required").is_some()
        || types
            .as_ref()
            .is_some_and(|v| v.iter().any(|s| s == "object"));
    if object_shape && schema.member("additionalProperties").is_none() {
        return Err(unsupported());
    }
    if let Some(items) = schema.member("items") {
        if items.object().is_none() || !declares(&types, "array") {
            return Err(unsupported());
        }
        check_schema(items, depth + 1, metrics)?;
    }
    if types
        .as_ref()
        .is_some_and(|v| v.iter().any(|s| s == "array"))
        && schema.member("items").is_none()
    {
        return Err(unsupported());
    }
    for (keyword, kind) in [
        ("minItems", "array"),
        ("maxItems", "array"),
        ("minLength", "string"),
        ("maxLength", "string"),
        ("minimum", "integer"),
        ("maximum", "integer"),
    ] {
        if let Some(value) = schema.member(keyword) {
            let n = value.safe_int().ok_or_else(unsupported)?;
            if (!matches!(keyword, "minimum" | "maximum") && n < 0) || !declares(&types, kind) {
                return Err(unsupported());
            }
        }
    }
    if let Some(values) = schema.member("enum") {
        let values_list = values.list().ok_or_else(unsupported)?;
        if !(1..=64).contains(&values_list.len()) {
            return Err(unsupported());
        }
        metrics.max_enum = metrics.max_enum.max(values_list.len());
        let mut encoded = BTreeSet::new();
        let mut duplicate = false;
        for index in values_list {
            let bytes = values.child(*index).j_bytes().map_err(|e| {
                if e.class == "CanonicalError" {
                    unsupported()
                } else {
                    e
                }
            })?;
            if !encoded.insert(bytes) {
                duplicate = true;
            }
        }
        if duplicate {
            return Err(Failure::stable(
                "SchemaError",
                "duplicate_enum",
                "schema.enum",
            ));
        }
    }
    Ok(())
}
pub fn schema_metrics(schema: View<'_>) -> Result<Metrics> {
    let mut metrics = Metrics::default();
    check_schema(schema, 1, &mut metrics)?;
    Ok(metrics)
}
pub fn assert_supported(schema: View<'_>, kind: SchemaKind) -> Result<Metrics> {
    let metrics = schema_metrics(schema)?;
    if kind == SchemaKind::Parameters
        && (!schema.member("type").is_some_and(|v| v.is_text("object"))
            || schema
                .member("additionalProperties")
                .and_then(View::boolean)
                != Some(false))
    {
        return Err(unsupported());
    }
    Ok(metrics)
}
#[derive(Clone, Debug)]
pub struct CompiledSchema {
    schema: Value,
    metrics: Metrics,
    kind: SchemaKind,
}
impl CompiledSchema {
    pub fn compile(schema: View<'_>, kind: SchemaKind) -> Result<Self> {
        let metrics = assert_supported(schema, kind)?;
        // Flat immutable ownership replaces a mutable Python closure capture. No depth policy is invented.
        Ok(Self {
            schema: schema.own(),
            metrics,
            kind,
        })
    }
    pub fn validate(&self, instance: View<'_>) -> Result<()> {
        validate_instance(self.schema.view(), instance)
    }
    pub fn source(&self) -> &Value {
        &self.schema
    }
    pub fn metrics(&self) -> &Metrics {
        &self.metrics
    }
    pub fn kind(&self) -> SchemaKind {
        self.kind
    }
}
fn matches_type(value: View<'_>, name: &str) -> bool {
    match name {
        "object" => value.object().is_some(),
        "array" => value.list().is_some(),
        "string" => value.text().is_some(),
        "integer" => value.safe_int().is_some(),
        "boolean" => value.boolean().is_some(),
        _ => value.is_null(),
    }
}
fn sorted_members(value: View<'_>) -> Result<Vec<(Vec<u32>, usize)>> {
    let mut rows = Vec::new();
    for (key, index) in value.object().unwrap_or(&[]) {
        let key = key
            .as_ref()
            .ok_or_else(|| Failure::exception("AttributeError", "schema.instance.sort"))?;
        let bytes = utf8(key)
            .map_err(|_| Failure::exception("UnicodeEncodeError", "schema.instance.sort"))?
            .into_bytes();
        rows.push((bytes, key.clone(), *index));
    }
    rows.sort_by(|a, b| a.0.cmp(&b.0));
    Ok(rows.into_iter().map(|(_, k, i)| (k, i)).collect())
}
fn validate_instance(schema: View<'_>, instance: View<'_>) -> Result<()> {
    enum Work<'a, 'b> {
        Visit(View<'a>, View<'b>, Vec<u32>),
        Child(View<'a>, View<'b>, Vec<u32>, Vec<u32>),
    }
    let mut pending = vec![Work::Visit(schema, instance, cps("$"))];
    while let Some(work) = pending.pop() {
        let (schema, value, path) = match work {
            Work::Visit(s, v, p) => (s, v, p),
            Work::Child(s, v, parent, name) => (s, v, path_child(&parent, &name)?),
        };
        let types = declared(schema)?;
        if types
            .as_ref()
            .is_some_and(|v| !v.iter().any(|s| matches_type(value, s)))
        {
            return Err(Failure::instance(path, "type"));
        }
        let is_object = value.object().is_some() && declares(&types, "object");
        let is_array = value.list().is_some() && declares(&types, "array");
        if is_object {
            if let Some(required) = schema.member("required") {
                for i in required.list().unwrap_or(&[]) {
                    let name = required.child(*i).text().ok_or_else(unsupported)?;
                    if value.member_points(name).is_none() {
                        return Err(Failure::instance(path_child(&path, name)?, "required"));
                    }
                }
            }
            if schema
                .member("additionalProperties")
                .and_then(View::boolean)
                == Some(false)
            {
                let properties = schema.member("properties");
                for (name, _) in sorted_members(value)? {
                    if properties.is_none_or(|p| p.member_points(&name).is_none()) {
                        return Err(Failure::instance(path_child(&path, &name)?, "additional"));
                    }
                }
            }
        }
        if let Some(choices) = schema.member("enum") {
            let encoded = value.j_bytes();
            let found = match encoded {
                Ok(bytes) => {
                    let mut found = false;
                    for i in choices.list().unwrap_or(&[]) {
                        if choices.child(*i).j_bytes()? == bytes {
                            found = true;
                            break;
                        }
                    }
                    found
                }
                Err(e) if e.class == "CanonicalError" => false,
                Err(e) => return Err(e),
            };
            if !found {
                return Err(Failure::instance(path, "enum"));
            }
        }
        if let Some(text) = value.text().filter(|_| declares(&types, "string")) {
            for (key, rule, minimum) in [
                ("minLength", "min_length", true),
                ("maxLength", "max_length", false),
            ] {
                if let Some(n) = schema.member(key).and_then(View::safe_int)
                    && ((minimum && text.len() < n as usize)
                        || (!minimum && text.len() > n as usize))
                {
                    return Err(Failure::instance(path, rule));
                }
            }
        }
        if let Some(integer) = value.integer().filter(|_| declares(&types, "integer")) {
            for (key, rule, order) in [
                ("minimum", "minimum", Ordering::Less),
                ("maximum", "maximum", Ordering::Greater),
            ] {
                if let Some(bound) = schema.member(key).and_then(View::integer)
                    && int_cmp(integer, bound) == order
                {
                    return Err(Failure::instance(path, rule));
                }
            }
        }
        if is_array {
            let items = value.list().unwrap();
            for (key, rule, minimum) in [
                ("minItems", "min_items", true),
                ("maxItems", "max_items", false),
            ] {
                if let Some(n) = schema.member(key).and_then(View::safe_int)
                    && ((minimum && items.len() < n as usize)
                        || (!minimum && items.len() > n as usize))
                {
                    return Err(Failure::instance(path, rule));
                }
            }
            if let Some(child_schema) = schema.member("items") {
                for (i, index) in items.iter().enumerate().rev() {
                    let mut child_path = path.clone();
                    child_path.extend(cps(&format!("[{i}]")));
                    pending.push(Work::Visit(child_schema, value.child(*index), child_path));
                }
            }
        }
        if is_object {
            let properties = schema.member("properties");
            for (name, index) in sorted_members(value)?.into_iter().rev() {
                if let Some(child_schema) = properties.and_then(|p| p.member_points(&name)) {
                    pending.push(Work::Child(
                        child_schema,
                        value.child(index),
                        path.clone(),
                        name,
                    ));
                }
            }
        }
    }
    Ok(())
}

fn helper_failure(error: crate::canonical::CodecError) -> Failure {
    match error.python_failure.as_ref().map(|p| p.error) {
        Some("UnicodeEncodeError") => Failure::exception("UnicodeEncodeError", "H.encode"),
        Some("ValueError") => Failure::exception("ValueError", "H.encode"),
        _ => Failure::stable("CodecError", error.reason, "H.encode"),
    }
}
fn builder_failure(error: crate::canonical::CodecError) -> Failure {
    if error.reason == "invalid_codepoint" {
        Failure::stable("ValueError", "invalid_codepoint", "builder.codepoint")
    } else {
        Failure::stable("CodecError", error.reason, "builder")
    }
}
impl Value {
    fn scalar(node: Node) -> Self {
        Self {
            arena: Arc::new(Arena {
                nodes: vec![node],
                source: None,
                source_nodes: Vec::new(),
            }),
            root: 0,
        }
    }
    pub fn null() -> Self {
        Self::scalar(Node::Null)
    }
    pub fn bool(b: bool) -> Self {
        Self::scalar(Node::Bool(b))
    }
    pub fn integer(n: i64) -> Self {
        Self::scalar(Node::Number(n.to_string()))
    }
    /// Validate the public Rust call itself; the direct.graph ingress is separate.
    pub fn text(s: Vec<u32>) -> Result<Self> {
        Self::from_python(PythonValue::from_text(s).map_err(builder_failure)?)
    }
    fn append(nodes: &mut Vec<Node>, value: &Value) -> usize {
        let offset = nodes.len();
        for original in &value.arena.nodes {
            let mut node = original.clone();
            match &mut node {
                Node::List(a) | Node::Tuple(a) => {
                    for i in a {
                        *i += offset;
                    }
                }
                Node::Object { members, .. } => {
                    for (_, i) in members {
                        *i += offset;
                    }
                }
                _ => {}
            }
            nodes.push(node);
        }
        value.root + offset
    }
    pub fn object(entries: Vec<(&str, Value)>) -> Result<Self> {
        // Preserve nested Python type facts; canonical materialization is an
        // encoding boundary, never a container-construction shortcut.
        let mut nodes = vec![Node::Null];
        let mut members = Vec::new();
        for (key, value) in entries {
            let index = Self::append(&mut nodes, &value);
            members.push((Some(cps(key)), index));
        }
        nodes[0] = Node::Object {
            members,
            exact: true,
        };
        Self::from_nodes(nodes, 0)
    }
    pub fn list(values: Vec<Value>) -> Result<Self> {
        Self::sequence(values, false)
    }
    pub fn tuple(values: Vec<Value>) -> Result<Self> {
        Self::sequence(values, true)
    }
    fn sequence(values: Vec<Value>, tuple: bool) -> Result<Self> {
        let mut nodes = vec![Node::Null];
        let items = values.iter().map(|v| Self::append(&mut nodes, v)).collect();
        nodes[0] = if tuple {
            Node::Tuple(items)
        } else {
            Node::List(items)
        };
        Self::from_nodes(nodes, 0)
    }
}
