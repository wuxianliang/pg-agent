//! PRIVATE SOURCE DRAFT — UNCOMPILED / UNINTEGRATED / UNVERIFIED.
//! Oracle: v24/host/tool_pages.py, not W1 page_reference's known gaps.
use crate::renderers::{RendererRef, RendererRegistry};
use crate::schema::{Failure, Node, Result, SAFE, View, utf8};
use std::collections::BTreeSet;
fn fail() -> Failure {
    Failure::stable("ToolPageError", "invalid_tool_output", "page")
}
fn get<'a>(v: View<'a>, name: &str) -> Result<View<'a>> {
    v.member(name).ok_or_else(fail)
}
fn null(v: View<'_>, name: &str) -> bool {
    v.member(name).is_none_or(View::is_null)
}
fn eq(v: View<'_>, name: &str, n: i64) -> bool {
    v.member(name).is_some_and(|v| v.numeric_eq_int(n))
}
fn boolean(v: View<'_>, name: &str, b: bool) -> bool {
    v.member(name).and_then(View::boolean) == Some(b)
}
fn nonnegative(v: View<'_>, name: &str) -> Result<i64> {
    get(v, name)?
        .safe_int()
        .filter(|n| *n >= 0)
        .ok_or_else(fail)
}
/// Deliberately not J: float, surrogate and non-JSON leaves aren't globally rejected.
fn safe_domain(value: View<'_>) -> Result<()> {
    enum Work<'a> {
        Enter(View<'a>),
        Leave(usize),
    }
    let mut stack = vec![Work::Enter(value)];
    let mut active = BTreeSet::new();
    while let Some(work) = stack.pop() {
        match work {
            Work::Leave(i) => {
                active.remove(&i);
            }
            Work::Enter(v) => {
                if v.integer().is_some() {
                    if v.safe_int().is_none() {
                        return Err(fail());
                    }
                    continue;
                }
                let children = match v.node() {
                    Node::Object { members, .. } => {
                        if members.iter().any(|(key, _)| key.is_none()) {
                            return Err(fail());
                        }
                        members.iter().map(|(_, i)| *i).collect::<Vec<_>>()
                    }
                    Node::List(a) => a.clone(),
                    _ => continue,
                };
                // Original iterative scan has no cycle termination. Don't invent a stable rejection or hang a draft driver.
                if !active.insert(v.identity()) {
                    return Err(Failure::exception(
                        "ResourceFailure",
                        "page.safe_domain.required_profile",
                    ));
                }
                stack.push(Work::Leave(v.identity()));
                for i in children {
                    stack.push(Work::Enter(v.child(i)));
                }
            }
        }
    }
    Ok(())
}
fn args(args: View<'_>, maximum: i64) -> Result<(i64, i64)> {
    if args.object().is_none() {
        return Err(fail());
    }
    let offset = match args.member("offset") {
        Some(v) => v.safe_int().ok_or_else(fail)?,
        None => 1,
    };
    let limit = match args.member("limit") {
        Some(v) => v.safe_int().ok_or_else(fail)?,
        None => maximum,
    };
    if offset < 1 || limit < 1 || limit > maximum {
        return Err(fail());
    }
    Ok((offset, limit))
}
fn cursor(value: View<'_>, offset: i64, count: i64, truncated: bool) -> Result<()> {
    if !truncated {
        if !null(value, "next_offset") {
            return Err(fail());
        }
    } else {
        let expected = offset + count;
        if !eq(value, "next_offset", expected) || expected > SAFE || expected <= offset {
            return Err(fail());
        }
    }
    Ok(())
}
fn read(value: View<'_>, offset: i64, limit: i64) -> Result<()> {
    let total = nonnegative(value, "total_lines")?;
    if total == 0 {
        if offset != 1
            || !get(value, "text")?.is_text("")
            || !eq(value, "start_line", 0)
            || !eq(value, "end_line", 0)
            || !boolean(value, "final_newline", false)
            || !boolean(value, "truncated", false)
            || !null(value, "truncated_by")
            || !null(value, "next_offset")
        {
            return Err(fail());
        }
        return Ok(());
    }
    let start = get(value, "start_line")?.safe_int().ok_or_else(fail)?;
    let end = get(value, "end_line")?.safe_int().ok_or_else(fail)?;
    if start != offset || start < 1 || start > end || end > total {
        return Err(fail());
    }
    let count = end - start + 1;
    if count < 1 || count > limit {
        return Err(fail());
    }
    let text = get(value, "text")?.text().ok_or_else(fail)?;
    let lines: Vec<_> = text.split(|c| *c == 10).collect();
    if lines.len() != count as usize {
        return Err(fail());
    }
    for line in lines {
        // Unlike text-page, original read-page doesn't catch UnicodeEncodeError.
        let encoded = utf8(line)
            .map_err(|_| Failure::exception("UnicodeEncodeError", "page.read.line_utf8"))?;
        if encoded.len() > 16384 {
            return Err(fail());
        }
    }
    let truncated = end < total;
    if !boolean(value, "truncated", truncated) {
        return Err(fail());
    }
    if truncated {
        if !get(value, "truncated_by")?.is_text(if count == limit { "lines" } else { "bytes" }) {
            return Err(fail());
        }
    } else if !null(value, "truncated_by") {
        return Err(fail());
    }
    cursor(value, offset, count, truncated)
}
fn list(value: View<'_>, offset: i64, limit: i64) -> Result<()> {
    let entries = get(value, "entries")?;
    let entries_list = entries.list().ok_or_else(fail)?;
    let total = nonnegative(value, "total")?;
    if !eq(value, "offset", offset) {
        return Err(fail());
    }
    let count = i64::try_from(entries_list.len()).map_err(|_| fail())?;
    if count > limit {
        return Err(fail());
    }
    if count == 0 {
        if offset != 1
            || total != 0
            || !boolean(value, "truncated", false)
            || !null(value, "next_offset")
        {
            return Err(fail());
        }
        return Ok(());
    }
    let end = offset + count - 1;
    if end > total {
        return Err(fail());
    }
    let truncated = end < total;
    if !boolean(value, "truncated", truncated) {
        return Err(fail());
    }
    cursor(value, offset, count, truncated)?;
    for index in entries_list {
        let e = entries.child(*index);
        if e.object().is_none() {
            return Err(fail());
        }
        let kind = get(e, "kind")?;
        if kind.is_text("file") {
            if get(e, "size")?.integer().is_none() {
                return Err(fail());
            }
        } else if kind.is_text("directory") || kind.is_text("symlink") {
            if !null(e, "size") {
                return Err(fail());
            }
        } else {
            return Err(fail());
        }
    }
    Ok(())
}
fn search(value: View<'_>, offset: i64, limit: i64) -> Result<()> {
    let hits = get(value, "hits")?;
    let hits_list = hits.list().ok_or_else(fail)?;
    let total = nonnegative(value, "total")?;
    let complete = get(value, "complete")?.boolean().ok_or_else(fail)?;
    nonnegative(value, "scanned_files")?;
    let skipped = get(value, "skipped")?;
    if !skipped.key_set(&[
        "hidden",
        "symlink",
        "binary",
        "too_large",
        "non_utf8",
        "long_lines",
    ]) {
        return Err(fail());
    }
    for (_, index) in skipped.object().unwrap() {
        if skipped.child(*index).safe_int().is_none_or(|n| n < 0) {
            return Err(fail());
        }
    }
    if !eq(value, "offset", offset) {
        return Err(fail());
    }
    let count = i64::try_from(hits_list.len()).map_err(|_| fail())?;
    if count > limit {
        return Err(fail());
    }
    if count == 0 {
        if offset != 1
            || total != 0
            || !complete
            || !boolean(value, "truncated", false)
            || !null(value, "next_offset")
        {
            return Err(fail());
        }
        return Ok(());
    }
    let end = offset + count - 1;
    if end > total {
        return Err(fail());
    }
    let truncated = end < total || !complete;
    if !boolean(value, "truncated", truncated) {
        return Err(fail());
    }
    cursor(value, offset, count, truncated)
}
/// Python str.splitlines boundaries, including CRLF as one break; no terminal empty line.
pub fn splitlines_count(text: &[u32]) -> usize {
    if text.is_empty() {
        return 0;
    }
    let mut count = 0;
    let mut i = 0;
    let mut last = 0;
    while i < text.len() {
        let c = text[i];
        i += 1;
        if matches!(c, 10 | 11 | 12 | 13 | 28 | 29 | 30 | 0x85 | 0x2028 | 0x2029) {
            if c == 13 && text.get(i) == Some(&10) {
                i += 1;
            }
            count += 1;
            last = i;
        }
    }
    count + usize::from(last < text.len())
}
fn text(value: View<'_>) -> Result<()> {
    if !value.exact_dict() {
        return Err(fail());
    }
    let text = get(value, "text")?.text().ok_or_else(fail)?;
    let truncated = get(value, "truncated")?.boolean().ok_or_else(fail)?;
    let spill = get(value, "spill_path")?.text().ok_or_else(fail)?;
    if text.contains(&0) {
        return Err(fail());
    }
    let encoded = utf8(text).map_err(|_| fail())?;
    if splitlines_count(text) > 2000 || encoded.len() > 32768 {
        return Err(fail());
    }
    if !truncated {
        if !spill.is_empty() {
            return Err(fail());
        }
    } else {
        let s = utf8(spill).map_err(|_| fail())?;
        let Some(hex) = s
            .strip_prefix(".v24/spill/")
            .and_then(|s| s.strip_suffix(".txt"))
        else {
            return Err(fail());
        };
        if hex.len() != 32
            || !hex
                .bytes()
                .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        {
            return Err(fail());
        }
    }
    if value.member("exit_code").is_some() && value.member("status").is_some() {
        return Err(fail());
    }
    Ok(())
}
pub fn validate_page(render: &RendererRef, args_value: View<'_>, value: View<'_>) -> Result<()> {
    let maximum = match render.id.as_str() {
        "v24.fs.read.text" => 2000,
        "v24.fs.list.text" => 500,
        "v24.fs.search.text" => 200,
        "v24.text.plain" => 2000,
        _ => return Err(fail()),
    };
    RendererRegistry::builtins()
        .lookup(render)
        .map_err(|_| fail())?;
    if value.object().is_none() {
        return Err(fail());
    }
    safe_domain(value)?;
    if render.id == "v24.text.plain" {
        return text(value);
    } // args deliberately untouched
    let (offset, limit) = args(args_value, maximum)?;
    match render.id.as_str() {
        "v24.fs.read.text" => read(value, offset, limit),
        "v24.fs.list.text" => list(value, offset, limit),
        _ => search(value, offset, limit),
    }
}

/// Closed bridge for the original `isinstance(render, RendererRef)` guard.
/// `NonRenderer` carries no object or capabilities and is rejected before args/value.
/// Typed normal callers retain validate_page; this does not model arbitrary Python objects.
#[derive(Clone, Copy, Debug)]
pub enum PageReference<'a> {
    Renderer(&'a RendererRef),
    NonRenderer,
}
pub fn validate_page_reference(
    render: PageReference<'_>,
    args: View<'_>,
    value: View<'_>,
) -> Result<()> {
    match render {
        PageReference::Renderer(reference) => validate_page(reference, args, value),
        PageReference::NonRenderer => Err(fail()),
    }
}
