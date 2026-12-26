//! PRIVATE SOURCE DRAFT — UNCOMPILED / UNINTEGRATED / UNVERIFIED.
//! Oracle: v24/host/descriptor.py. This module grants no registry approval.
use crate::renderers::{RendererRef, RendererRegistry};
use crate::schema::{
    CompiledSchema, Failure, Node, Result, SchemaKind, Value, View, assert_supported, utf8,
};
use std::collections::BTreeSet;

fn invalid() -> Failure {
    Failure::stable("DescriptorError", "invalid_descriptor", "descriptor")
}
fn reason(s: &'static str) -> Failure {
    Failure::stable("DescriptorError", s, "descriptor")
}
fn normalize(e: Failure) -> Failure {
    if e.class == "DescriptorError" || e.class == "MemoryError" || e.class == "ResourceFailure" {
        e
    } else {
        invalid()
    }
}
fn closed(v: View<'_>, names: &[&str]) -> Result<()> {
    if v.key_set(names) {
        Ok(())
    } else {
        Err(invalid())
    }
}
fn get<'a>(v: View<'a>, name: &str) -> Result<View<'a>> {
    v.member(name).ok_or_else(invalid)
}
fn string(v: View<'_>) -> Result<String> {
    utf8(v.text().ok_or_else(invalid)?).map_err(|_| invalid())
}
fn key_shape(s: &str) -> bool {
    let b = s.as_bytes();
    (1..=128).contains(&b.len())
        && b[0].is_ascii_lowercase()
        && b[1..]
            .iter()
            .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || b"_.-".contains(c))
}
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Limits {
    pub timeout_ms: i64,
    pub max_args_bytes: i64,
    pub max_value_bytes: i64,
    pub max_content_bytes: i64,
    pub max_meta_bytes: i64,
}
#[derive(Clone, Debug)]
pub struct ValidatedDescriptor {
    document: Value,
    key: String,
    render: RendererRef,
    limits: Limits,
}
impl ValidatedDescriptor {
    pub fn document(&self) -> &Value {
        &self.document
    }
    pub fn key(&self) -> &str {
        &self.key
    }
    pub fn render(&self) -> &RendererRef {
        &self.render
    }
    pub fn limits(&self) -> &Limits {
        &self.limits
    }
    // Compilation is a separate caller step: original validate_descriptor does not compile.
    pub fn compile_parameters(&self) -> Result<CompiledSchema> {
        CompiledSchema::compile(
            self.document
                .view()
                .member("tool")
                .unwrap()
                .member("parameters")
                .unwrap(),
            SchemaKind::Parameters,
        )
    }
    pub fn compile_output(&self) -> Result<CompiledSchema> {
        CompiledSchema::compile(
            self.document
                .view()
                .member("tool")
                .unwrap()
                .member("output_schema")
                .unwrap(),
            SchemaKind::OutputSchema,
        )
    }
}
/// Raw strict ingress is separate from already-materialized values.
pub fn parse_descriptor(raw: &[u8]) -> Result<Value> {
    let document = Value::parse_j(raw).map_err(normalize)?;
    if document.view().object().is_none() {
        return Err(invalid());
    }
    Ok(document)
}
/// Container depth only; never a schema-node metric. No global input depth cap.
pub fn descriptor_depth(value: View<'_>) -> Result<usize> {
    enum Work<'a> {
        Enter(View<'a>, usize),
        Leave(usize),
    }
    let mut pending = vec![Work::Enter(value, 1)];
    let mut active = BTreeSet::new();
    let mut deepest = 0;
    while let Some(work) = pending.pop() {
        match work {
            Work::Leave(i) => {
                active.remove(&i);
            }
            Work::Enter(v, depth) => {
                let children: Vec<usize> = match v.node() {
                    Node::Object { members, .. } => members.iter().map(|(_, i)| *i).collect(),
                    Node::List(a) => a.clone(),
                    _ => continue,
                };
                if !active.insert(v.identity()) {
                    return Err(Failure::exception("RecursionError", "descriptor.depth"));
                }
                deepest = deepest.max(depth);
                pending.push(Work::Leave(v.identity()));
                for i in children.into_iter().rev() {
                    pending.push(Work::Enter(v.child(i), depth + 1));
                }
            }
        }
    }
    Ok(deepest)
}
pub fn descriptor_pg_bytes(value: &Value) -> Result<usize> {
    Ok(value.legacy_pg_bytes()?.len())
}
pub fn validate_descriptor(
    value: View<'_>,
    provide_key: Option<View<'_>>,
    registry: &RendererRegistry,
) -> Result<ValidatedDescriptor> {
    validate_inner(value, provide_key, registry).map_err(normalize)
}
fn validate_inner(
    value: View<'_>,
    provide_key: Option<View<'_>>,
    registry: &RendererRegistry,
) -> Result<ValidatedDescriptor> {
    // The numbered order is the original public contract, including multi-fault cases.
    closed(value, &["v", "tool"])?; // 1
    if get(value, "v")?.integer() != Some("2") {
        return Err(invalid());
    } // 2
    let tool = get(value, "tool")?;
    closed(
        tool,
        &[
            "key",
            "description",
            "parameters",
            "output_schema",
            "render",
            "limits",
            "concurrency",
            "replay_class",
            "annotations",
        ],
    )?; // 3
    let key = string(get(tool, "key")?)?;
    if !key_shape(&key) || key == "agent.spawn" {
        return Err(invalid());
    } // 4
    let description = string(get(tool, "description")?)?;
    if description.contains('\0') || !(1..=4096).contains(&description.len()) {
        return Err(invalid());
    } // 5
    assert_supported(get(tool, "parameters")?, SchemaKind::Parameters)?; // 6
    assert_supported(get(tool, "output_schema")?, SchemaKind::OutputSchema)?; // 7
    let r = get(tool, "render")?;
    closed(r, &["id", "version", "digest"])?;
    let id = string(get(r, "id")?)?;
    let version = get(r, "version")?
        .safe_int()
        .filter(|n| *n >= 1)
        .ok_or_else(invalid)?;
    let digest = string(get(r, "digest")?)?;
    if !key_shape(&id)
        || digest.len() != 64
        || !digest
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    {
        return Err(invalid());
    } // 8
    let l = get(tool, "limits")?;
    closed(
        l,
        &[
            "timeout_ms",
            "max_args_bytes",
            "max_value_bytes",
            "max_content_bytes",
            "max_meta_bytes",
        ],
    )?;
    let mut nums = Vec::new();
    for (name, lo, hi) in [
        ("timeout_ms", 1, 25000),
        ("max_args_bytes", 1, 65536),
        ("max_value_bytes", 1, 49152),
        ("max_content_bytes", 1, 65536),
        ("max_meta_bytes", 2, 16384),
    ] {
        nums.push(
            get(l, name)?
                .safe_int()
                .filter(|n| *n >= lo && *n <= hi)
                .ok_or_else(invalid)?,
        );
    } // 9
    let concurrency = string(get(tool, "concurrency")?)?;
    let replay = string(get(tool, "replay_class")?)?;
    if !["parallel", "exclusive"].contains(&concurrency.as_str())
        || !["read_only", "idempotent", "mutating", "external"].contains(&replay.as_str())
    {
        return Err(invalid());
    } // 10
    let annotations = get(tool, "annotations")?;
    closed(
        annotations,
        &["read_only", "destructive", "idempotent", "open_world"],
    )?;
    for name in ["read_only", "destructive", "idempotent", "open_world"] {
        if get(annotations, name)?.boolean().is_none() {
            return Err(invalid());
        }
    } // 11
    let ro = get(annotations, "read_only")?.boolean().unwrap();
    let destructive = get(annotations, "destructive")?.boolean().unwrap();
    let idem = get(annotations, "idempotent")?.boolean().unwrap();
    if (replay == "read_only" && (!ro || destructive || !idem))
        || (ro && destructive)
        || (concurrency == "parallel" && !ro)
    {
        return Err(invalid());
    } // 12
    if descriptor_depth(value)? > 16 {
        return Err(invalid());
    } // 13
    value.j_bytes()?; // 14: only now impose J on materialized input
    let owned = value.own();
    if descriptor_pg_bytes(&owned)? > 16384 {
        return Err(invalid());
    } // 15: H, not PGNUM
    if provide_key.is_some_and(|p| !p.is_text(&key)) {
        return Err(reason("descriptor_key_mismatch"));
    } // 16
    let renderer = registry
        .by_id(&id, version)
        .ok_or_else(|| reason("renderer_not_approved"))?;
    if renderer.reference().digest != digest {
        return Err(reason("renderer_digest_mismatch"));
    } // 17
    Ok(ValidatedDescriptor {
        document: owned,
        key,
        render: RendererRef {
            id,
            version,
            digest,
        },
        limits: Limits {
            timeout_ms: nums[0],
            max_args_bytes: nums[1],
            max_value_bytes: nums[2],
            max_content_bytes: nums[3],
            max_meta_bytes: nums[4],
        },
    })
}
