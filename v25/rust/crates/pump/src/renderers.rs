//! PRIVATE SOURCE DRAFT — UNCOMPILED / UNINTEGRATED / UNVERIFIED.
//! Oracle v24/host/renderers.py. No vector-file reads or result-budget dependency.
use crate::canonical::python_float_repr;
use crate::schema::{Failure, Node, Result, Value, View, cps, int_cmp, utf8};
use sha2::{Digest, Sha256};
use std::sync::Arc;
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct RendererRef {
    pub id: String,
    pub version: i64,
    pub digest: String,
}
type RenderFn = for<'a, 'b> fn(View<'a>, View<'b>) -> Result<(Value, Value)>;
#[derive(Clone)]
pub struct Renderer {
    reference: RendererRef,
    projection: i64,
    function: RenderFn,
}
impl Renderer {
    pub fn new(reference: RendererRef, projection: i64, function: RenderFn) -> Self {
        Self {
            reference,
            projection,
            function,
        }
    }
    pub fn reference(&self) -> &RendererRef {
        &self.reference
    }
    pub fn projection(&self) -> i64 {
        self.projection
    }
}
#[derive(Clone)]
pub struct RendererRegistry {
    entries: Arc<[Renderer]>,
}
fn error(s: &'static str) -> Failure {
    Failure::stable("RendererError", s, "renderer")
}
fn fn_error() -> Failure {
    error("render_failed")
}
fn get<'a>(v: View<'a>, key: &str) -> Result<View<'a>> {
    v.member(key).ok_or_else(fn_error)
}
fn text(v: View<'_>) -> Result<Vec<u32>> {
    v.text().map(<[u32]>::to_vec).ok_or_else(fn_error)
}
fn literal(v: &mut Vec<u32>, s: &str) {
    v.extend(cps(s));
}
fn raw_block(value: Value) -> Result<(Value, Value)> {
    Ok((
        Value::list(vec![Value::object(vec![
            ("type", Value::text(cps("text"))?),
            ("text", value),
        ])?])?,
        Value::object(Vec::new())?,
    ))
}
fn block(s: Vec<u32>) -> Result<(Value, Value)> {
    raw_block(Value::text(s)?)
}
// Original render functions iterate without a page/schema guard. Tuples work;
// empty dict/string also produce no rows. Nonempty dict/string iteration reaches
// a scalar row and raises when indexed by a field name.
fn iterable_rows(v: View<'_>) -> Result<&[usize]> {
    match v.node() {
        Node::List(a) | Node::Tuple(a) => Ok(a),
        Node::Object { members, .. } if members.is_empty() => Ok(&[]),
        Node::Text(s) if s.is_empty() => Ok(&[]),
        _ => Err(fn_error()),
    }
}
impl RendererRegistry {
    pub fn new(entries: Vec<Renderer>) -> Result<Self> {
        for (i, e) in entries.iter().enumerate() {
            if entries[..i].iter().any(|a| {
                a.reference.id == e.reference.id && a.reference.version == e.reference.version
            }) {
                return Err(Failure::exception(
                    "ValueError",
                    "renderer.registry.duplicate_renderer",
                ));
            }
        }
        Ok(Self {
            entries: entries.into(),
        })
    }
    pub fn entries(&self) -> &[Renderer] {
        &self.entries
    }
    pub fn builtins() -> Self {
        let specs: [(&str, &str, RenderFn); 4] = [
            (
                "v24.fs.read.text",
                "ca52198cf6c2edae798f2340ba4f370f658d422fa05f5d529c28510dea0a680c",
                read,
            ),
            (
                "v24.fs.list.text",
                "5b0bbe8d0fc70ea68c73baeb01b4df1d6be1a4e31e303dc22e3079605376f9c7",
                list,
            ),
            (
                "v24.fs.search.text",
                "fd2f51e8c3d7328b0af7ceafcbefc21418f799921e9e470f12b3f7b1b6344011",
                search,
            ),
            (
                "v24.text.plain",
                "30ff1803fc2a2ec0f375da475a08f23c99e83e0ddf8c32502c26bc82a026a011",
                plain,
            ),
        ];
        Self {
            entries: specs
                .into_iter()
                .map(|(id, digest, function)| {
                    Renderer::new(
                        RendererRef {
                            id: id.to_owned(),
                            version: 1,
                            digest: digest.to_owned(),
                        },
                        1,
                        function,
                    )
                })
                .collect::<Vec<_>>()
                .into(),
        }
    }
    pub fn by_id(&self, id: &str, version: i64) -> Option<&Renderer> {
        self.entries
            .iter()
            .find(|r| r.reference.id == id && r.reference.version == version)
    }
    pub fn lookup(&self, reference: &RendererRef) -> Result<&Renderer> {
        self.entries
            .iter()
            .find(|r| &r.reference == reference)
            .ok_or_else(|| error("renderer_not_approved"))
    }
    pub fn render(
        &self,
        reference: &RendererRef,
        args: View<'_>,
        value: View<'_>,
    ) -> Result<Rendered> {
        let renderer = self.lookup(reference)?; // outside function exception normalization
        let raw = (renderer.function)(args, value).map_err(|e| {
            // Missing bridge/resource evidence must block rather than masquerade as an original exception.
            if e.class == "UnverifiedDomain" || e.class == "ResourceFailure" {
                e
            } else {
                fn_error()
            }
        })?;
        validate_parts(raw.0.view(), raw.1.view())
    }
}
#[derive(Clone, Debug)]
pub struct Rendered {
    content: Value,
    meta: Value,
}
impl Rendered {
    pub fn content(&self) -> &Value {
        &self.content
    }
    pub fn meta(&self) -> &Value {
        &self.meta
    }
}
pub fn validate_result(raw: View<'_>) -> Result<Rendered> {
    let invalid = || error("invalid_tool_content");
    let Node::Tuple(items) = raw.node() else {
        return Err(invalid());
    };
    if items.len() != 2 {
        return Err(invalid());
    }
    validate_parts(raw.child(items[0]), raw.child(items[1]))
}
fn validate_parts(content: View<'_>, meta: View<'_>) -> Result<Rendered> {
    let invalid = || error("invalid_tool_content");
    let blocks = content
        .list()
        .filter(|a| (1..=16).contains(&a.len()))
        .ok_or_else(invalid)?;
    for i in blocks {
        let b = content.child(*i);
        if !b.exact_dict()
            || !b.key_set(&["type", "text"])
            || !b.member("type").is_some_and(|v| v.is_text("text"))
            || b.member("text").and_then(View::text).is_none()
        {
            return Err(invalid());
        }
    }
    if !meta.exact_dict() {
        return Err(invalid());
    }
    for v in [content, meta] {
        v.j_bytes().map_err(normalize_json_error)?;
    }
    Ok(Rendered {
        content: content.own(),
        meta: meta.own(),
    })
}
fn read(_: View<'_>, v: View<'_>) -> Result<(Value, Value)> {
    let empty = get(v, "total_lines")?.numeric_eq_int(0);
    if !empty && !get(v, "truncated")?.truthy() {
        return raw_block(get(v, "text")?.own());
    }
    let malformed_list = if !empty && matches!(get(v, "text")?.node(), Node::List(_)) {
        Some(get(v, "text")?.own())
    } else {
        None
    };
    let mut out = if empty {
        cps("[empty file]")
    } else if malformed_list.is_some() {
        Vec::new()
    } else {
        text(get(v, "text")?)?
    };
    if get(v, "truncated")?.truthy() {
        literal(&mut out, "\n\n[Showing lines ");
        out.extend(decimal(get(v, "start_line")?)?);
        literal(&mut out, "-");
        out.extend(decimal(get(v, "end_line")?)?);
        literal(&mut out, " of ");
        out.extend(decimal(get(v, "total_lines")?)?);
        literal(&mut out, ". Use offset=");
        out.extend(decimal(get(v, "next_offset")?)?);
        literal(&mut out, " to continue.]");
    }
    if let Some(raw) = malformed_list {
        raw_block(raw)
    } else {
        block(out)
    }
}
fn list(_: View<'_>, v: View<'_>) -> Result<(Value, Value)> {
    let entries = get(v, "entries")?;
    let items = iterable_rows(entries)?;
    let mut lines = Vec::new();
    for i in items {
        let entry = entries.child(*i);
        let mut line = text(get(entry, "path")?)?;
        let kind = get(entry, "kind")?;
        if kind.is_text("directory") {
            literal(&mut line, "/");
        } else if kind.is_text("symlink") {
            literal(&mut line, "@");
        } else {
            literal(&mut line, " (");
            line.extend(decimal(get(entry, "size")?)?);
            literal(&mut line, " B)");
        }
        lines.push(line);
    }
    let mut out = joined(lines, "[empty directory]");
    if get(v, "truncated")?.truthy() {
        let end = Numeric::from(get(v, "offset")?)?
            .add(&Numeric::Int((items.len() as i128).to_string()))?
            .add(&Numeric::Int("-1".to_owned()))?;
        literal(&mut out, "\n\n[Showing ");
        out.extend(decimal(get(v, "offset")?)?);
        literal(&mut out, "-");
        out.extend(cps(&end.display()?));
        literal(&mut out, " of ");
        out.extend(decimal(get(v, "total")?)?);
        literal(&mut out, ". Use offset=");
        out.extend(decimal(get(v, "next_offset")?)?);
        literal(&mut out, " to continue.]");
    }
    block(out)
}
fn context_lines(hit: View<'_>, name: &str, lines: &mut Vec<Vec<u32>>) -> Result<()> {
    if let Some(contexts) = hit.member(name) {
        for i in iterable_rows(contexts)? {
            let c = contexts.child(*i);
            let mut line = text(get(hit, "path")?)?;
            literal(&mut line, "-");
            line.extend(decimal(get(c, "line")?)?);
            literal(&mut line, "- ");
            line.extend(text(get(c, "text")?)?);
            lines.push(line);
        }
    }
    Ok(())
}
fn search(_: View<'_>, v: View<'_>) -> Result<(Value, Value)> {
    let hits = get(v, "hits")?;
    let items = iterable_rows(hits)?;
    let mut lines = Vec::new();
    for i in items {
        let hit = hits.child(*i);
        context_lines(hit, "before", &mut lines)?;
        let mut line = text(get(hit, "path")?)?;
        literal(&mut line, ":");
        line.extend(decimal(get(hit, "line")?)?);
        literal(&mut line, ":");
        line.extend(decimal(get(hit, "column")?)?);
        literal(&mut line, ": ");
        line.extend(text(get(hit, "text")?)?);
        lines.push(line);
        context_lines(hit, "after", &mut lines)?;
    }
    let mut out = joined(lines, "[no matches]");
    literal(&mut out, "\n\n[hits ");
    if items.is_empty() {
        literal(&mut out, "0-0");
    } else {
        out.extend(decimal(get(v, "offset")?)?);
        literal(&mut out, "-");
        out.extend(cps(&Numeric::from(get(v, "offset")?)?
            .add(&Numeric::Int(items.len().to_string()))?
            .add(&Numeric::Int("-1".to_owned()))?
            .display()?));
    }
    literal(&mut out, " of ");
    out.extend(decimal(get(v, "total")?)?);
    if !get(v, "complete")?.truthy() {
        literal(&mut out, "+");
    }
    literal(&mut out, "; scanned ");
    out.extend(decimal(get(v, "scanned_files")?)?);
    literal(&mut out, "; skipped ");
    let skipped = get(v, "skipped")?;
    // Preserve the Python dict first insertion order; canonical sorted bytes
    // are a separate projection and must never select the sum iteration order.
    let mut accumulator = Python312Sum::new();
    for (_, i) in skipped.object().ok_or_else(fn_error)? {
        accumulator.push(Numeric::from(skipped.child(*i))?)?;
    }
    let sum = accumulator.finish();
    out.extend(cps(&sum.display()?));
    literal(&mut out, "]");
    if get(v, "truncated")?.truthy() {
        literal(&mut out, "\n[Use offset=");
        out.extend(decimal(get(v, "next_offset")?)?);
        literal(&mut out, " to continue.]");
    }
    block(out)
}
fn plain(_: View<'_>, v: View<'_>) -> Result<(Value, Value)> {
    let allowed = ["text", "truncated", "spill_path", "exit_code", "status"];
    if !v.exact_dict()
        || v.object().is_none_or(|m| {
            m.iter().any(|(k, _)| {
                k.as_ref()
                    .is_none_or(|k| !allowed.iter().any(|s| k == &cps(s)))
            })
        })
    {
        return Err(fn_error());
    }
    let out = text(get(v, "text")?)?;
    let truncated = get(v, "truncated")?.boolean().ok_or_else(fn_error)?;
    let spill = text(get(v, "spill_path")?)?;
    if (!truncated && !spill.is_empty()) || (truncated && spill.is_empty()) {
        return Err(fn_error());
    }
    if let Some(code) = v.member("exit_code")
        && code
            .integer()
            .is_none_or(|n| int_cmp(n, "0").is_lt() || int_cmp(n, "255").is_gt())
    {
        return Err(fn_error());
    }
    if let Some(status) = v.member("status")
        && !["success", "partial", "failed", "no_change"]
            .iter()
            .any(|s| status.is_text(s))
    {
        return Err(fn_error());
    }
    if (v.member("exit_code").is_some() && v.member("status").is_some()) || out.contains(&0) {
        return Err(fn_error());
    }
    block(out)
}
fn joined(lines: Vec<Vec<u32>>, empty: &str) -> Vec<u32> {
    if lines.is_empty() {
        return cps(empty);
    }
    let mut s = Vec::new();
    for (i, line) in lines.into_iter().enumerate() {
        if i > 0 {
            s.push(10);
        }
        s.extend(line);
    }
    s
}
fn sha(bytes: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut text = String::with_capacity(64);
    for &byte in Sha256::digest(bytes).iter() {
        text.push(char::from(HEX[usize::from(byte >> 4)]));
        text.push(char::from(HEX[usize::from(byte & 15)]));
    }
    text
}
pub fn golden_digest(cases: &[Value]) -> Result<String> {
    let mut rows = Vec::new();
    for c in cases {
        let v = c.view();
        let id = utf8(get(v, "id")?.text().ok_or_else(fn_error)?)?;
        let mut projected = Vec::new();
        for key in ["id", "args", "value", "content", "meta"] {
            projected.push((key, get(v, key)?.own()));
        }
        rows.push((id, Value::object(projected)?));
    }
    rows.sort_by(|a, b| a.0.as_bytes().cmp(b.0.as_bytes()));
    Ok(sha(&Value::list(
        rows.into_iter().map(|(_, v)| v).collect(),
    )?
    .view()
    .j_bytes()?))
}
pub fn render_digest(id: &str, version: i64, projection: i64, cases: &[Value]) -> Result<String> {
    let manifest = Value::object(vec![
        ("id", Value::text(cps(id))?),
        ("version", Value::integer(version)),
        ("projection", Value::integer(projection)),
        ("golden_digest", Value::text(cps(&golden_digest(cases)?))?),
    ])?;
    Ok(sha(&manifest.view().j_bytes()?))
}
/// CPython 3.12.11 LP64 sum(values), default start=0, for the materialized
/// numeric domain reachable by the existing JSON/direct bridge. Not math.fsum.
/// Authority: pinned libpython builtin_sum static branches plus private guarded
/// original-Python observations. C source unavailable locally. UNCOMPILED.
/// No custom Python object/subclass arithmetic model is claimed here.
///
/// Int fast-loop exits permanently after C-long overflow/non-integer. Its first
/// ordinary add can enter the float fast-loop only if the result is a float.
/// Float fast-loop compensates exact floats, but adds C-long-fit integers
/// WITHOUT compensation. A wider integer flushes finite nonzero compensation,
/// performs ordinary addition and permanently enters the generic loop.
/// Ref machine addresses: 1e3610..1e3704, 1e3fb8..1e40c8 in captured arm64 text.
enum Python312Sum {
    Long(i64),
    Float { sum: f64, compensation: f64 },
    Generic(Numeric),
}
impl Python312Sum {
    fn new() -> Self {
        Self::Long(0)
    }
    fn flush(sum: f64, compensation: f64) -> f64 {
        // Do not add a zero compensation (signed zero), or nonfinite error
        // introduced by infinity/overflow arithmetic, matching CPython.
        if compensation != 0.0 && compensation.is_finite() {
            sum + compensation
        } else {
            sum
        }
    }
    fn push(&mut self, item: Numeric) -> Result<()> {
        let current = std::mem::replace(self, Self::Long(0));
        *self = match current {
            Self::Long(sum) => {
                if let Numeric::Int(n) = &item
                    && let Ok(n) = n.parse::<i64>()
                    && let Some(total) = sum.checked_add(n)
                {
                    *self = Self::Long(total);
                    return Ok(());
                }
                match Numeric::Int(sum.to_string()).add(&item)? {
                    Numeric::Float(sum) => Self::Float {
                        sum,
                        compensation: 0.0,
                    },
                    exact => Self::Generic(exact),
                }
            }
            Self::Float {
                mut sum,
                mut compensation,
            } => match item {
                Numeric::Float(x) => {
                    let total = sum + x;
                    compensation += if sum.abs() >= x.abs() {
                        (sum - total) + x
                    } else {
                        (x - total) + sum
                    };
                    sum = total;
                    Self::Float { sum, compensation }
                }
                Numeric::Int(n) => {
                    if let Ok(value) = n.parse::<i64>() {
                        // Deliberately no Neumaier step on integer/bool items.
                        sum += value as f64;
                        Self::Float { sum, compensation }
                    } else {
                        Self::Generic(
                            Numeric::Float(Self::flush(sum, compensation)).add(&Numeric::Int(n))?,
                        )
                    }
                }
            },
            Self::Generic(sum) => Self::Generic(sum.add(&item)?),
        };
        Ok(())
    }
    fn finish(self) -> Numeric {
        match self {
            Self::Long(n) => Numeric::Int(n.to_string()),
            Self::Float { sum, compensation } => Numeric::Float(Self::flush(sum, compensation)),
            Self::Generic(value) => value,
        }
    }
}
#[derive(Clone)]
enum Numeric {
    Int(String),
    Float(f64),
}
impl Numeric {
    fn from(v: View<'_>) -> Result<Self> {
        match v.node() {
            Node::Bool(b) => Ok(Self::Int(i32::from(*b).to_string())),
            Node::Number(n) if v.integer().is_some() => Ok(Self::Int(normalize_integer(n))),
            Node::Number(n) => Ok(Self::Float(parse_float(n)?)),
            _ => Err(fn_error()),
        }
    }
    fn float(&self) -> Result<f64> {
        match self {
            Self::Float(f) => Ok(*f),
            Self::Int(n) => {
                let f = n.parse::<f64>().map_err(|_| fn_error())?;
                if f.is_finite() {
                    Ok(f)
                } else {
                    Err(fn_error())
                }
            }
        }
    }
    fn add(&self, other: &Self) -> Result<Self> {
        match (self, other) {
            (Self::Int(a), Self::Int(b)) => Ok(Self::Int(add_integer(a, b))),
            _ => Ok(Self::Float(self.float()? + other.float()?)),
        }
    }
    fn display(&self) -> Result<String> {
        match self {
            Self::Int(n) => Ok(n.clone()),
            Self::Float(f) => float_display(*f),
        }
    }
}
fn parse_float(n: &str) -> Result<f64> {
    match n {
        "NaN" => Ok(f64::NAN),
        "Infinity" => Ok(f64::INFINITY),
        "-Infinity" => Ok(f64::NEG_INFINITY),
        _ => n.parse().map_err(|_| fn_error()),
    }
}
fn normalize_integer(n: &str) -> String {
    let d = n.trim_start_matches('-').trim_start_matches('0');
    if d.is_empty() {
        "0".to_owned()
    } else {
        format!("{}{}", if n.starts_with('-') { "-" } else { "" }, d)
    }
}
fn add_integer(a: &str, b: &str) -> String {
    let an = a.starts_with('-');
    let bn = b.starts_with('-');
    let aa = a.trim_start_matches('-');
    let bb = b.trim_start_matches('-');
    if an == bn {
        let (mut carry, mut digits) = (0u8, Vec::new());
        let mut x = aa.bytes().rev();
        let mut y = bb.bytes().rev();
        loop {
            let l = x.next();
            let r = y.next();
            if l.is_none() && r.is_none() {
                break;
            }
            let n = l.map_or(0, |b| b - b'0') + r.map_or(0, |b| b - b'0') + carry;
            digits.push(b'0' + n % 10);
            carry = n / 10;
        }
        if carry > 0 {
            digits.push(b'0' + carry);
        }
        if an {
            digits.push(b'-');
        }
        digits.reverse();
        String::from_utf8(digits).unwrap()
    } else {
        let cmp = aa.len().cmp(&bb.len()).then_with(|| aa.cmp(bb));
        if cmp.is_eq() {
            return "0".to_owned();
        }
        let (big, small, neg) = if cmp.is_gt() {
            (aa, bb, an)
        } else {
            (bb, aa, bn)
        };
        let mut y = small.bytes().rev();
        let mut borrow = 0i16;
        let mut digits = Vec::new();
        for x in big.bytes().rev() {
            let mut n = (x - b'0') as i16 - y.next().map_or(0, |b| (b - b'0') as i16) - borrow;
            borrow = 0;
            if n < 0 {
                n += 10;
                borrow = 1;
            }
            digits.push(b'0' + n as u8);
        }
        while digits.len() > 1 && digits.last() == Some(&b'0') {
            digits.pop();
        }
        if neg {
            digits.push(b'-');
        }
        digits.reverse();
        String::from_utf8(digits).unwrap()
    }
}
fn float_display(f: f64) -> Result<String> {
    if f.is_nan() {
        return Ok("nan".to_owned());
    }
    if f == f64::INFINITY {
        return Ok("inf".to_owned());
    }
    if f == f64::NEG_INFINITY {
        return Ok("-inf".to_owned());
    }
    Ok(python_float_repr(f))
}
fn decimal(v: View<'_>) -> Result<Vec<u32>> {
    if v.is_null() {
        return Ok(cps("null"));
    }
    if let Some(s) = v.text() {
        return Ok(s.to_vec());
    }
    py_repr(v)
}
/// Explicit immutable JSON/direct-value repr bridge; does not invoke Python.
fn py_repr(v: View<'_>) -> Result<Vec<u32>> {
    enum Work<'a> {
        Value(View<'a>),
        Text(Vec<u32>),
        Leave(usize),
    }
    let mut out = Vec::new();
    let mut active = std::collections::BTreeSet::new();
    let mut stack = vec![Work::Value(v)];
    while let Some(w) = stack.pop() {
        match w {
            Work::Text(s) => out.extend(s),
            Work::Leave(i) => {
                active.remove(&i);
            }
            Work::Value(v) => match v.node() {
                Node::Null => literal(&mut out, "None"),
                Node::Bool(b) => literal(&mut out, if *b { "True" } else { "False" }),
                Node::Number(_) => literal(&mut out, &Numeric::from(v)?.display()?),
                Node::Text(s) => out.extend(repr_string(s)),
                Node::List(items) | Node::Tuple(items) => {
                    let tuple = matches!(v.node(), Node::Tuple(_));
                    if !active.insert(v.identity()) {
                        literal(&mut out, if tuple { "(...)" } else { "[...]" });
                        continue;
                    }
                    stack.push(Work::Leave(v.identity()));
                    stack.push(Work::Text(cps(if tuple { ")" } else { "]" })));
                    if tuple && items.len() == 1 {
                        stack.push(Work::Text(cps(",")));
                    }
                    for (i, c) in items.iter().enumerate().rev() {
                        stack.push(Work::Value(v.child(*c)));
                        if i > 0 {
                            stack.push(Work::Text(cps(", ")));
                        }
                    }
                    stack.push(Work::Text(cps(if tuple { "(" } else { "[" })));
                }
                Node::Object { members, .. } => {
                    if !active.insert(v.identity()) {
                        literal(&mut out, "{...}");
                        continue;
                    }
                    stack.push(Work::Leave(v.identity()));
                    stack.push(Work::Text(cps("}")));
                    for (i, (k, c)) in members.iter().enumerate().rev() {
                        let k = k.as_ref().ok_or_else(|| {
                            Failure::exception(
                                "UnverifiedDomain",
                                "renderer.repr.nonstring_key_identity",
                            )
                        })?;
                        stack.push(Work::Value(v.child(*c)));
                        stack.push(Work::Text(cps(": ")));
                        stack.push(Work::Text(repr_string(k)));
                        if i > 0 {
                            stack.push(Work::Text(cps(", ")));
                        }
                    }
                    stack.push(Work::Text(cps("{")));
                }
                Node::Opaque => {
                    return Err(Failure::exception(
                        "UnverifiedDomain",
                        "renderer.repr.custom_object",
                    ));
                }
            },
        }
    }
    Ok(out)
}
fn repr_string(s: &[u32]) -> Vec<u32> {
    let quote = if s.contains(&39) && !s.contains(&34) {
        34
    } else {
        39
    };
    let mut out = vec![quote];
    for c in s {
        match *c {
            92 => literal(&mut out, "\\\\"),
            9 => literal(&mut out, "\\t"),
            10 => literal(&mut out, "\\n"),
            13 => literal(&mut out, "\\r"),
            p if p == quote => {
                out.push(92);
                out.push(p);
            }
            p if python_printable(p) => out.push(p),
            p => literal(
                &mut out,
                &if p <= 255 {
                    format!("\\x{p:02x}")
                } else if p <= 65535 {
                    format!("\\u{p:04x}")
                } else {
                    format!("\\U{p:08x}")
                },
            ),
        }
    }
    out.push(quote);
    out
}
// Generated private table is supplied by revision 02. No acceptance claim until pinned to reference Unicode version.
const PYTHON_NONPRINTABLE: &[(u32, u32)] = &[
    (0x0, 0x1f),
    (0x7f, 0xa0),
    (0xad, 0xad),
    (0x378, 0x379),
    (0x380, 0x383),
    (0x38b, 0x38b),
    (0x38d, 0x38d),
    (0x3a2, 0x3a2),
    (0x530, 0x530),
    (0x557, 0x558),
    (0x58b, 0x58c),
    (0x590, 0x590),
    (0x5c8, 0x5cf),
    (0x5eb, 0x5ee),
    (0x5f5, 0x605),
    (0x61c, 0x61c),
    (0x6dd, 0x6dd),
    (0x70e, 0x70f),
    (0x74b, 0x74c),
    (0x7b2, 0x7bf),
    (0x7fb, 0x7fc),
    (0x82e, 0x82f),
    (0x83f, 0x83f),
    (0x85c, 0x85d),
    (0x85f, 0x85f),
    (0x86b, 0x86f),
    (0x88f, 0x897),
    (0x8e2, 0x8e2),
    (0x984, 0x984),
    (0x98d, 0x98e),
    (0x991, 0x992),
    (0x9a9, 0x9a9),
    (0x9b1, 0x9b1),
    (0x9b3, 0x9b5),
    (0x9ba, 0x9bb),
    (0x9c5, 0x9c6),
    (0x9c9, 0x9ca),
    (0x9cf, 0x9d6),
    (0x9d8, 0x9db),
    (0x9de, 0x9de),
    (0x9e4, 0x9e5),
    (0x9ff, 0xa00),
    (0xa04, 0xa04),
    (0xa0b, 0xa0e),
    (0xa11, 0xa12),
    (0xa29, 0xa29),
    (0xa31, 0xa31),
    (0xa34, 0xa34),
    (0xa37, 0xa37),
    (0xa3a, 0xa3b),
    (0xa3d, 0xa3d),
    (0xa43, 0xa46),
    (0xa49, 0xa4a),
    (0xa4e, 0xa50),
    (0xa52, 0xa58),
    (0xa5d, 0xa5d),
    (0xa5f, 0xa65),
    (0xa77, 0xa80),
    (0xa84, 0xa84),
    (0xa8e, 0xa8e),
    (0xa92, 0xa92),
    (0xaa9, 0xaa9),
    (0xab1, 0xab1),
    (0xab4, 0xab4),
    (0xaba, 0xabb),
    (0xac6, 0xac6),
    (0xaca, 0xaca),
    (0xace, 0xacf),
    (0xad1, 0xadf),
    (0xae4, 0xae5),
    (0xaf2, 0xaf8),
    (0xb00, 0xb00),
    (0xb04, 0xb04),
    (0xb0d, 0xb0e),
    (0xb11, 0xb12),
    (0xb29, 0xb29),
    (0xb31, 0xb31),
    (0xb34, 0xb34),
    (0xb3a, 0xb3b),
    (0xb45, 0xb46),
    (0xb49, 0xb4a),
    (0xb4e, 0xb54),
    (0xb58, 0xb5b),
    (0xb5e, 0xb5e),
    (0xb64, 0xb65),
    (0xb78, 0xb81),
    (0xb84, 0xb84),
    (0xb8b, 0xb8d),
    (0xb91, 0xb91),
    (0xb96, 0xb98),
    (0xb9b, 0xb9b),
    (0xb9d, 0xb9d),
    (0xba0, 0xba2),
    (0xba5, 0xba7),
    (0xbab, 0xbad),
    (0xbba, 0xbbd),
    (0xbc3, 0xbc5),
    (0xbc9, 0xbc9),
    (0xbce, 0xbcf),
    (0xbd1, 0xbd6),
    (0xbd8, 0xbe5),
    (0xbfb, 0xbff),
    (0xc0d, 0xc0d),
    (0xc11, 0xc11),
    (0xc29, 0xc29),
    (0xc3a, 0xc3b),
    (0xc45, 0xc45),
    (0xc49, 0xc49),
    (0xc4e, 0xc54),
    (0xc57, 0xc57),
    (0xc5b, 0xc5c),
    (0xc5e, 0xc5f),
    (0xc64, 0xc65),
    (0xc70, 0xc76),
    (0xc8d, 0xc8d),
    (0xc91, 0xc91),
    (0xca9, 0xca9),
    (0xcb4, 0xcb4),
    (0xcba, 0xcbb),
    (0xcc5, 0xcc5),
    (0xcc9, 0xcc9),
    (0xcce, 0xcd4),
    (0xcd7, 0xcdc),
    (0xcdf, 0xcdf),
    (0xce4, 0xce5),
    (0xcf0, 0xcf0),
    (0xcf4, 0xcff),
    (0xd0d, 0xd0d),
    (0xd11, 0xd11),
    (0xd45, 0xd45),
    (0xd49, 0xd49),
    (0xd50, 0xd53),
    (0xd64, 0xd65),
    (0xd80, 0xd80),
    (0xd84, 0xd84),
    (0xd97, 0xd99),
    (0xdb2, 0xdb2),
    (0xdbc, 0xdbc),
    (0xdbe, 0xdbf),
    (0xdc7, 0xdc9),
    (0xdcb, 0xdce),
    (0xdd5, 0xdd5),
    (0xdd7, 0xdd7),
    (0xde0, 0xde5),
    (0xdf0, 0xdf1),
    (0xdf5, 0xe00),
    (0xe3b, 0xe3e),
    (0xe5c, 0xe80),
    (0xe83, 0xe83),
    (0xe85, 0xe85),
    (0xe8b, 0xe8b),
    (0xea4, 0xea4),
    (0xea6, 0xea6),
    (0xebe, 0xebf),
    (0xec5, 0xec5),
    (0xec7, 0xec7),
    (0xecf, 0xecf),
    (0xeda, 0xedb),
    (0xee0, 0xeff),
    (0xf48, 0xf48),
    (0xf6d, 0xf70),
    (0xf98, 0xf98),
    (0xfbd, 0xfbd),
    (0xfcd, 0xfcd),
    (0xfdb, 0xfff),
    (0x10c6, 0x10c6),
    (0x10c8, 0x10cc),
    (0x10ce, 0x10cf),
    (0x1249, 0x1249),
    (0x124e, 0x124f),
    (0x1257, 0x1257),
    (0x1259, 0x1259),
    (0x125e, 0x125f),
    (0x1289, 0x1289),
    (0x128e, 0x128f),
    (0x12b1, 0x12b1),
    (0x12b6, 0x12b7),
    (0x12bf, 0x12bf),
    (0x12c1, 0x12c1),
    (0x12c6, 0x12c7),
    (0x12d7, 0x12d7),
    (0x1311, 0x1311),
    (0x1316, 0x1317),
    (0x135b, 0x135c),
    (0x137d, 0x137f),
    (0x139a, 0x139f),
    (0x13f6, 0x13f7),
    (0x13fe, 0x13ff),
    (0x1680, 0x1680),
    (0x169d, 0x169f),
    (0x16f9, 0x16ff),
    (0x1716, 0x171e),
    (0x1737, 0x173f),
    (0x1754, 0x175f),
    (0x176d, 0x176d),
    (0x1771, 0x1771),
    (0x1774, 0x177f),
    (0x17de, 0x17df),
    (0x17ea, 0x17ef),
    (0x17fa, 0x17ff),
    (0x180e, 0x180e),
    (0x181a, 0x181f),
    (0x1879, 0x187f),
    (0x18ab, 0x18af),
    (0x18f6, 0x18ff),
    (0x191f, 0x191f),
    (0x192c, 0x192f),
    (0x193c, 0x193f),
    (0x1941, 0x1943),
    (0x196e, 0x196f),
    (0x1975, 0x197f),
    (0x19ac, 0x19af),
    (0x19ca, 0x19cf),
    (0x19db, 0x19dd),
    (0x1a1c, 0x1a1d),
    (0x1a5f, 0x1a5f),
    (0x1a7d, 0x1a7e),
    (0x1a8a, 0x1a8f),
    (0x1a9a, 0x1a9f),
    (0x1aae, 0x1aaf),
    (0x1acf, 0x1aff),
    (0x1b4d, 0x1b4f),
    (0x1b7f, 0x1b7f),
    (0x1bf4, 0x1bfb),
    (0x1c38, 0x1c3a),
    (0x1c4a, 0x1c4c),
    (0x1c89, 0x1c8f),
    (0x1cbb, 0x1cbc),
    (0x1cc8, 0x1ccf),
    (0x1cfb, 0x1cff),
    (0x1f16, 0x1f17),
    (0x1f1e, 0x1f1f),
    (0x1f46, 0x1f47),
    (0x1f4e, 0x1f4f),
    (0x1f58, 0x1f58),
    (0x1f5a, 0x1f5a),
    (0x1f5c, 0x1f5c),
    (0x1f5e, 0x1f5e),
    (0x1f7e, 0x1f7f),
    (0x1fb5, 0x1fb5),
    (0x1fc5, 0x1fc5),
    (0x1fd4, 0x1fd5),
    (0x1fdc, 0x1fdc),
    (0x1ff0, 0x1ff1),
    (0x1ff5, 0x1ff5),
    (0x1fff, 0x200f),
    (0x2028, 0x202f),
    (0x205f, 0x206f),
    (0x2072, 0x2073),
    (0x208f, 0x208f),
    (0x209d, 0x209f),
    (0x20c1, 0x20cf),
    (0x20f1, 0x20ff),
    (0x218c, 0x218f),
    (0x2427, 0x243f),
    (0x244b, 0x245f),
    (0x2b74, 0x2b75),
    (0x2b96, 0x2b96),
    (0x2cf4, 0x2cf8),
    (0x2d26, 0x2d26),
    (0x2d28, 0x2d2c),
    (0x2d2e, 0x2d2f),
    (0x2d68, 0x2d6e),
    (0x2d71, 0x2d7e),
    (0x2d97, 0x2d9f),
    (0x2da7, 0x2da7),
    (0x2daf, 0x2daf),
    (0x2db7, 0x2db7),
    (0x2dbf, 0x2dbf),
    (0x2dc7, 0x2dc7),
    (0x2dcf, 0x2dcf),
    (0x2dd7, 0x2dd7),
    (0x2ddf, 0x2ddf),
    (0x2e5e, 0x2e7f),
    (0x2e9a, 0x2e9a),
    (0x2ef4, 0x2eff),
    (0x2fd6, 0x2fef),
    (0x2ffc, 0x3000),
    (0x3040, 0x3040),
    (0x3097, 0x3098),
    (0x3100, 0x3104),
    (0x3130, 0x3130),
    (0x318f, 0x318f),
    (0x31e4, 0x31ef),
    (0x321f, 0x321f),
    (0xa48d, 0xa48f),
    (0xa4c7, 0xa4cf),
    (0xa62c, 0xa63f),
    (0xa6f8, 0xa6ff),
    (0xa7cb, 0xa7cf),
    (0xa7d2, 0xa7d2),
    (0xa7d4, 0xa7d4),
    (0xa7da, 0xa7f1),
    (0xa82d, 0xa82f),
    (0xa83a, 0xa83f),
    (0xa878, 0xa87f),
    (0xa8c6, 0xa8cd),
    (0xa8da, 0xa8df),
    (0xa954, 0xa95e),
    (0xa97d, 0xa97f),
    (0xa9ce, 0xa9ce),
    (0xa9da, 0xa9dd),
    (0xa9ff, 0xa9ff),
    (0xaa37, 0xaa3f),
    (0xaa4e, 0xaa4f),
    (0xaa5a, 0xaa5b),
    (0xaac3, 0xaada),
    (0xaaf7, 0xab00),
    (0xab07, 0xab08),
    (0xab0f, 0xab10),
    (0xab17, 0xab1f),
    (0xab27, 0xab27),
    (0xab2f, 0xab2f),
    (0xab6c, 0xab6f),
    (0xabee, 0xabef),
    (0xabfa, 0xabff),
    (0xd7a4, 0xd7af),
    (0xd7c7, 0xd7ca),
    (0xd7fc, 0xf8ff),
    (0xfa6e, 0xfa6f),
    (0xfada, 0xfaff),
    (0xfb07, 0xfb12),
    (0xfb18, 0xfb1c),
    (0xfb37, 0xfb37),
    (0xfb3d, 0xfb3d),
    (0xfb3f, 0xfb3f),
    (0xfb42, 0xfb42),
    (0xfb45, 0xfb45),
    (0xfbc3, 0xfbd2),
    (0xfd90, 0xfd91),
    (0xfdc8, 0xfdce),
    (0xfdd0, 0xfdef),
    (0xfe1a, 0xfe1f),
    (0xfe53, 0xfe53),
    (0xfe67, 0xfe67),
    (0xfe6c, 0xfe6f),
    (0xfe75, 0xfe75),
    (0xfefd, 0xff00),
    (0xffbf, 0xffc1),
    (0xffc8, 0xffc9),
    (0xffd0, 0xffd1),
    (0xffd8, 0xffd9),
    (0xffdd, 0xffdf),
    (0xffe7, 0xffe7),
    (0xffef, 0xfffb),
    (0xfffe, 0xffff),
    (0x1000c, 0x1000c),
    (0x10027, 0x10027),
    (0x1003b, 0x1003b),
    (0x1003e, 0x1003e),
    (0x1004e, 0x1004f),
    (0x1005e, 0x1007f),
    (0x100fb, 0x100ff),
    (0x10103, 0x10106),
    (0x10134, 0x10136),
    (0x1018f, 0x1018f),
    (0x1019d, 0x1019f),
    (0x101a1, 0x101cf),
    (0x101fe, 0x1027f),
    (0x1029d, 0x1029f),
    (0x102d1, 0x102df),
    (0x102fc, 0x102ff),
    (0x10324, 0x1032c),
    (0x1034b, 0x1034f),
    (0x1037b, 0x1037f),
    (0x1039e, 0x1039e),
    (0x103c4, 0x103c7),
    (0x103d6, 0x103ff),
    (0x1049e, 0x1049f),
    (0x104aa, 0x104af),
    (0x104d4, 0x104d7),
    (0x104fc, 0x104ff),
    (0x10528, 0x1052f),
    (0x10564, 0x1056e),
    (0x1057b, 0x1057b),
    (0x1058b, 0x1058b),
    (0x10593, 0x10593),
    (0x10596, 0x10596),
    (0x105a2, 0x105a2),
    (0x105b2, 0x105b2),
    (0x105ba, 0x105ba),
    (0x105bd, 0x105ff),
    (0x10737, 0x1073f),
    (0x10756, 0x1075f),
    (0x10768, 0x1077f),
    (0x10786, 0x10786),
    (0x107b1, 0x107b1),
    (0x107bb, 0x107ff),
    (0x10806, 0x10807),
    (0x10809, 0x10809),
    (0x10836, 0x10836),
    (0x10839, 0x1083b),
    (0x1083d, 0x1083e),
    (0x10856, 0x10856),
    (0x1089f, 0x108a6),
    (0x108b0, 0x108df),
    (0x108f3, 0x108f3),
    (0x108f6, 0x108fa),
    (0x1091c, 0x1091e),
    (0x1093a, 0x1093e),
    (0x10940, 0x1097f),
    (0x109b8, 0x109bb),
    (0x109d0, 0x109d1),
    (0x10a04, 0x10a04),
    (0x10a07, 0x10a0b),
    (0x10a14, 0x10a14),
    (0x10a18, 0x10a18),
    (0x10a36, 0x10a37),
    (0x10a3b, 0x10a3e),
    (0x10a49, 0x10a4f),
    (0x10a59, 0x10a5f),
    (0x10aa0, 0x10abf),
    (0x10ae7, 0x10aea),
    (0x10af7, 0x10aff),
    (0x10b36, 0x10b38),
    (0x10b56, 0x10b57),
    (0x10b73, 0x10b77),
    (0x10b92, 0x10b98),
    (0x10b9d, 0x10ba8),
    (0x10bb0, 0x10bff),
    (0x10c49, 0x10c7f),
    (0x10cb3, 0x10cbf),
    (0x10cf3, 0x10cf9),
    (0x10d28, 0x10d2f),
    (0x10d3a, 0x10e5f),
    (0x10e7f, 0x10e7f),
    (0x10eaa, 0x10eaa),
    (0x10eae, 0x10eaf),
    (0x10eb2, 0x10efc),
    (0x10f28, 0x10f2f),
    (0x10f5a, 0x10f6f),
    (0x10f8a, 0x10faf),
    (0x10fcc, 0x10fdf),
    (0x10ff7, 0x10fff),
    (0x1104e, 0x11051),
    (0x11076, 0x1107e),
    (0x110bd, 0x110bd),
    (0x110c3, 0x110cf),
    (0x110e9, 0x110ef),
    (0x110fa, 0x110ff),
    (0x11135, 0x11135),
    (0x11148, 0x1114f),
    (0x11177, 0x1117f),
    (0x111e0, 0x111e0),
    (0x111f5, 0x111ff),
    (0x11212, 0x11212),
    (0x11242, 0x1127f),
    (0x11287, 0x11287),
    (0x11289, 0x11289),
    (0x1128e, 0x1128e),
    (0x1129e, 0x1129e),
    (0x112aa, 0x112af),
    (0x112eb, 0x112ef),
    (0x112fa, 0x112ff),
    (0x11304, 0x11304),
    (0x1130d, 0x1130e),
    (0x11311, 0x11312),
    (0x11329, 0x11329),
    (0x11331, 0x11331),
    (0x11334, 0x11334),
    (0x1133a, 0x1133a),
    (0x11345, 0x11346),
    (0x11349, 0x1134a),
    (0x1134e, 0x1134f),
    (0x11351, 0x11356),
    (0x11358, 0x1135c),
    (0x11364, 0x11365),
    (0x1136d, 0x1136f),
    (0x11375, 0x113ff),
    (0x1145c, 0x1145c),
    (0x11462, 0x1147f),
    (0x114c8, 0x114cf),
    (0x114da, 0x1157f),
    (0x115b6, 0x115b7),
    (0x115de, 0x115ff),
    (0x11645, 0x1164f),
    (0x1165a, 0x1165f),
    (0x1166d, 0x1167f),
    (0x116ba, 0x116bf),
    (0x116ca, 0x116ff),
    (0x1171b, 0x1171c),
    (0x1172c, 0x1172f),
    (0x11747, 0x117ff),
    (0x1183c, 0x1189f),
    (0x118f3, 0x118fe),
    (0x11907, 0x11908),
    (0x1190a, 0x1190b),
    (0x11914, 0x11914),
    (0x11917, 0x11917),
    (0x11936, 0x11936),
    (0x11939, 0x1193a),
    (0x11947, 0x1194f),
    (0x1195a, 0x1199f),
    (0x119a8, 0x119a9),
    (0x119d8, 0x119d9),
    (0x119e5, 0x119ff),
    (0x11a48, 0x11a4f),
    (0x11aa3, 0x11aaf),
    (0x11af9, 0x11aff),
    (0x11b0a, 0x11bff),
    (0x11c09, 0x11c09),
    (0x11c37, 0x11c37),
    (0x11c46, 0x11c4f),
    (0x11c6d, 0x11c6f),
    (0x11c90, 0x11c91),
    (0x11ca8, 0x11ca8),
    (0x11cb7, 0x11cff),
    (0x11d07, 0x11d07),
    (0x11d0a, 0x11d0a),
    (0x11d37, 0x11d39),
    (0x11d3b, 0x11d3b),
    (0x11d3e, 0x11d3e),
    (0x11d48, 0x11d4f),
    (0x11d5a, 0x11d5f),
    (0x11d66, 0x11d66),
    (0x11d69, 0x11d69),
    (0x11d8f, 0x11d8f),
    (0x11d92, 0x11d92),
    (0x11d99, 0x11d9f),
    (0x11daa, 0x11edf),
    (0x11ef9, 0x11eff),
    (0x11f11, 0x11f11),
    (0x11f3b, 0x11f3d),
    (0x11f5a, 0x11faf),
    (0x11fb1, 0x11fbf),
    (0x11ff2, 0x11ffe),
    (0x1239a, 0x123ff),
    (0x1246f, 0x1246f),
    (0x12475, 0x1247f),
    (0x12544, 0x12f8f),
    (0x12ff3, 0x12fff),
    (0x13430, 0x1343f),
    (0x13456, 0x143ff),
    (0x14647, 0x167ff),
    (0x16a39, 0x16a3f),
    (0x16a5f, 0x16a5f),
    (0x16a6a, 0x16a6d),
    (0x16abf, 0x16abf),
    (0x16aca, 0x16acf),
    (0x16aee, 0x16aef),
    (0x16af6, 0x16aff),
    (0x16b46, 0x16b4f),
    (0x16b5a, 0x16b5a),
    (0x16b62, 0x16b62),
    (0x16b78, 0x16b7c),
    (0x16b90, 0x16e3f),
    (0x16e9b, 0x16eff),
    (0x16f4b, 0x16f4e),
    (0x16f88, 0x16f8e),
    (0x16fa0, 0x16fdf),
    (0x16fe5, 0x16fef),
    (0x16ff2, 0x16fff),
    (0x187f8, 0x187ff),
    (0x18cd6, 0x18cff),
    (0x18d09, 0x1afef),
    (0x1aff4, 0x1aff4),
    (0x1affc, 0x1affc),
    (0x1afff, 0x1afff),
    (0x1b123, 0x1b131),
    (0x1b133, 0x1b14f),
    (0x1b153, 0x1b154),
    (0x1b156, 0x1b163),
    (0x1b168, 0x1b16f),
    (0x1b2fc, 0x1bbff),
    (0x1bc6b, 0x1bc6f),
    (0x1bc7d, 0x1bc7f),
    (0x1bc89, 0x1bc8f),
    (0x1bc9a, 0x1bc9b),
    (0x1bca0, 0x1ceff),
    (0x1cf2e, 0x1cf2f),
    (0x1cf47, 0x1cf4f),
    (0x1cfc4, 0x1cfff),
    (0x1d0f6, 0x1d0ff),
    (0x1d127, 0x1d128),
    (0x1d173, 0x1d17a),
    (0x1d1eb, 0x1d1ff),
    (0x1d246, 0x1d2bf),
    (0x1d2d4, 0x1d2df),
    (0x1d2f4, 0x1d2ff),
    (0x1d357, 0x1d35f),
    (0x1d379, 0x1d3ff),
    (0x1d455, 0x1d455),
    (0x1d49d, 0x1d49d),
    (0x1d4a0, 0x1d4a1),
    (0x1d4a3, 0x1d4a4),
    (0x1d4a7, 0x1d4a8),
    (0x1d4ad, 0x1d4ad),
    (0x1d4ba, 0x1d4ba),
    (0x1d4bc, 0x1d4bc),
    (0x1d4c4, 0x1d4c4),
    (0x1d506, 0x1d506),
    (0x1d50b, 0x1d50c),
    (0x1d515, 0x1d515),
    (0x1d51d, 0x1d51d),
    (0x1d53a, 0x1d53a),
    (0x1d53f, 0x1d53f),
    (0x1d545, 0x1d545),
    (0x1d547, 0x1d549),
    (0x1d551, 0x1d551),
    (0x1d6a6, 0x1d6a7),
    (0x1d7cc, 0x1d7cd),
    (0x1da8c, 0x1da9a),
    (0x1daa0, 0x1daa0),
    (0x1dab0, 0x1deff),
    (0x1df1f, 0x1df24),
    (0x1df2b, 0x1dfff),
    (0x1e007, 0x1e007),
    (0x1e019, 0x1e01a),
    (0x1e022, 0x1e022),
    (0x1e025, 0x1e025),
    (0x1e02b, 0x1e02f),
    (0x1e06e, 0x1e08e),
    (0x1e090, 0x1e0ff),
    (0x1e12d, 0x1e12f),
    (0x1e13e, 0x1e13f),
    (0x1e14a, 0x1e14d),
    (0x1e150, 0x1e28f),
    (0x1e2af, 0x1e2bf),
    (0x1e2fa, 0x1e2fe),
    (0x1e300, 0x1e4cf),
    (0x1e4fa, 0x1e7df),
    (0x1e7e7, 0x1e7e7),
    (0x1e7ec, 0x1e7ec),
    (0x1e7ef, 0x1e7ef),
    (0x1e7ff, 0x1e7ff),
    (0x1e8c5, 0x1e8c6),
    (0x1e8d7, 0x1e8ff),
    (0x1e94c, 0x1e94f),
    (0x1e95a, 0x1e95d),
    (0x1e960, 0x1ec70),
    (0x1ecb5, 0x1ed00),
    (0x1ed3e, 0x1edff),
    (0x1ee04, 0x1ee04),
    (0x1ee20, 0x1ee20),
    (0x1ee23, 0x1ee23),
    (0x1ee25, 0x1ee26),
    (0x1ee28, 0x1ee28),
    (0x1ee33, 0x1ee33),
    (0x1ee38, 0x1ee38),
    (0x1ee3a, 0x1ee3a),
    (0x1ee3c, 0x1ee41),
    (0x1ee43, 0x1ee46),
    (0x1ee48, 0x1ee48),
    (0x1ee4a, 0x1ee4a),
    (0x1ee4c, 0x1ee4c),
    (0x1ee50, 0x1ee50),
    (0x1ee53, 0x1ee53),
    (0x1ee55, 0x1ee56),
    (0x1ee58, 0x1ee58),
    (0x1ee5a, 0x1ee5a),
    (0x1ee5c, 0x1ee5c),
    (0x1ee5e, 0x1ee5e),
    (0x1ee60, 0x1ee60),
    (0x1ee63, 0x1ee63),
    (0x1ee65, 0x1ee66),
    (0x1ee6b, 0x1ee6b),
    (0x1ee73, 0x1ee73),
    (0x1ee78, 0x1ee78),
    (0x1ee7d, 0x1ee7d),
    (0x1ee7f, 0x1ee7f),
    (0x1ee8a, 0x1ee8a),
    (0x1ee9c, 0x1eea0),
    (0x1eea4, 0x1eea4),
    (0x1eeaa, 0x1eeaa),
    (0x1eebc, 0x1eeef),
    (0x1eef2, 0x1efff),
    (0x1f02c, 0x1f02f),
    (0x1f094, 0x1f09f),
    (0x1f0af, 0x1f0b0),
    (0x1f0c0, 0x1f0c0),
    (0x1f0d0, 0x1f0d0),
    (0x1f0f6, 0x1f0ff),
    (0x1f1ae, 0x1f1e5),
    (0x1f203, 0x1f20f),
    (0x1f23c, 0x1f23f),
    (0x1f249, 0x1f24f),
    (0x1f252, 0x1f25f),
    (0x1f266, 0x1f2ff),
    (0x1f6d8, 0x1f6db),
    (0x1f6ed, 0x1f6ef),
    (0x1f6fd, 0x1f6ff),
    (0x1f777, 0x1f77a),
    (0x1f7da, 0x1f7df),
    (0x1f7ec, 0x1f7ef),
    (0x1f7f1, 0x1f7ff),
    (0x1f80c, 0x1f80f),
    (0x1f848, 0x1f84f),
    (0x1f85a, 0x1f85f),
    (0x1f888, 0x1f88f),
    (0x1f8ae, 0x1f8af),
    (0x1f8b2, 0x1f8ff),
    (0x1fa54, 0x1fa5f),
    (0x1fa6e, 0x1fa6f),
    (0x1fa7d, 0x1fa7f),
    (0x1fa89, 0x1fa8f),
    (0x1fabe, 0x1fabe),
    (0x1fac6, 0x1facd),
    (0x1fadc, 0x1fadf),
    (0x1fae9, 0x1faef),
    (0x1faf9, 0x1faff),
    (0x1fb93, 0x1fb93),
    (0x1fbcb, 0x1fbef),
    (0x1fbfa, 0x1ffff),
    (0x2a6e0, 0x2a6ff),
    (0x2b73a, 0x2b73f),
    (0x2b81e, 0x2b81f),
    (0x2cea2, 0x2ceaf),
    (0x2ebe1, 0x2f7ff),
    (0x2fa1e, 0x2ffff),
    (0x3134b, 0x3134f),
    (0x323b0, 0xe00ff),
    (0xe01f0, 0x10ffff),
];
fn python_printable(p: u32) -> bool {
    if p > 0x10ffff {
        return false;
    }
    let i = PYTHON_NONPRINTABLE.partition_point(|(_, end)| *end < p);
    !PYTHON_NONPRINTABLE
        .get(i)
        .is_some_and(|(start, end)| *start <= p && p <= *end)
}

fn normalize_json_error(e: Failure) -> Failure {
    if e.class == "CanonicalError" || e.class == "RecursionError" {
        error("invalid_tool_content")
    } else {
        e
    }
}
#[cfg(test)]
mod b1_json_error_boundary_cases {
    use super::*;
    #[test]
    #[ignore = "PRIVATE 03 UNCOMPILED; error injection maps existing boundary, not real allocator exhaustion"]
    fn b1_json_error_boundary_keeps_memory_error_unhandled() {
        for class in ["CanonicalError", "RecursionError"] {
            let got = normalize_json_error(Failure::exception(class, "gate-only.injected.J"));
            assert_eq!(got.reason, Some("invalid_tool_content"));
        }
        let memory = Failure::exception("MemoryError", "gate-only.injected.J");
        assert_eq!(normalize_json_error(memory.clone()), memory);
        let other = Failure::exception("UnicodeEncodeError", "gate-only.injected.J");
        assert_eq!(normalize_json_error(other.clone()), other);
    }
}
