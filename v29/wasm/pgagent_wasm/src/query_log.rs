//! G7-4 restricted read-only query: frozen template set, codecs, digests, log.
//!
//! A registered query is executed only when its `sql_text` is byte-identical to
//! one reviewed static template. There is deliberately no SQL parser here and no
//! keyword filter: an allowlist of exact statements is the only thing that can
//! establish "read only" for a guest. Every template is a single parameterized
//! statement over a fixed, fully qualified relation, with typed positional `int4`
//! parameters, a deterministic `ORDER BY`, no dynamic identifier, no writer, no
//! user-defined function and no locking clause.
//!
//! The guest never supplies SQL, a role, an isolation level or a snapshot. It
//! names an opaque `u64` handle plus a bounded parameter payload; the binding
//! behind that handle owns the statement, the role, the caps and the scope.
//!
//! The durable registration identity is `query_handle_digest`: a domain
//! separated SHA-256 over the registration row and its principal scope. It is
//! recomputed natively before every execution and independently recomputable
//! from the catalog alone, so the `step_query_logs.handle_digest` column can be
//! verified without trusting this module.

use std::collections::BTreeSet;
use std::rc::Rc;

use sha2::{Digest, Sha256};

/// Domain separation for the durable registration identity.
pub const HANDLE_DIGEST_DOMAIN: &str = "v29-g7-query-handle-v1";
/// Domain separation for one query registration inside the policy commitment.
pub const QUERY_COMMITMENT_DOMAIN: &str = "v29-g7-query-commitment-v1";
/// Domain separation for the whole registration set commitment when at least
/// one query registration is live.
pub const QUERY_SET_COMMITMENT_DOMAIN: &str = "v29-g7-query-set-commitment-v1";
/// Domain separation for the parameter commitment.
pub const PARAMS_DIGEST_DOMAIN: &str = "v29-g7-query-params-v1";
/// Domain separation for the result commitment.
pub const RESULT_DIGEST_DOMAIN: &str = "v29-g7-query-result-v1";

/// Parameter codec version.
pub const PARAM_CODEC_VERSION: u8 = 1;
/// Result codec version.
pub const RESULT_CODEC_VERSION: u8 = 1;
/// Serialized result header: `u8` version plus `u32be` row count.
pub const RESULT_HEADER_BYTES: usize = 5;
/// Serialized row: two `i32be` columns.
pub const RESULT_ROW_BYTES: usize = 8;

/// The fixture schema every approved template reads. It is a qualification
/// fixture, not a Cordis authority: it is created by the gate, never by a
/// migration, and it carries forced RLS.
pub const FIXTURE_SCHEMA: &str = "g7_query_fixture";
/// The only relation the approved templates may name.
pub const FIXTURE_RELATION: &str = "g7_query_fixture.scoped_rows";
/// The fixed `search_path` every approved query runs under.
pub const FIXED_SEARCH_PATH: &str = "pg_catalog";

/// One reviewed, static, parameterized read-only statement.
pub struct QueryTemplate {
    pub id: &'static str,
    pub sql: &'static str,
    /// Positional parameter count. Every parameter is a non-null `int4`.
    pub params: usize,
    /// `int4` result columns, in order. No approved column is nullable.
    pub columns: usize,
}

/// The closed statement set. Anything not byte-identical to one of these is
/// refused before a guest exists.
pub const TEMPLATES: &[QueryTemplate] = &[
    QueryTemplate {
        id: "scoped_rows_v1",
        sql: "SELECT r.row_id, r.value FROM g7_query_fixture.scoped_rows AS r \
             WHERE r.owner_key = $1 AND r.row_id > $2 \
             ORDER BY r.row_id",
        params: 2,
        columns: 2,
    },
    QueryTemplate {
        id: "scoped_divide_v1",
        sql: "SELECT r.row_id, (r.value / $2) FROM g7_query_fixture.scoped_rows AS r \
             WHERE r.owner_key = $1 \
             ORDER BY r.row_id",
        params: 2,
        columns: 2,
    },
    QueryTemplate {
        id: "scoped_series_v1",
        sql: "SELECT g.n, (g.n * 2) FROM pg_catalog.generate_series($1, $2) AS g(n) \
             ORDER BY g.n",
        params: 2,
        columns: 2,
    },
    QueryTemplate {
        id: "scoped_slow_v1",
        sql: "SELECT g.n, (SELECT count(*)::int4 FROM pg_catalog.generate_series(1, 200000)) \
             FROM pg_catalog.generate_series($1, $2) AS g(n) \
             ORDER BY g.n",
        params: 2,
        columns: 2,
    },
    QueryTemplate {
        id: "scoped_cross_v1",
        sql: "SELECT a.n, b.n FROM pg_catalog.generate_series($1, $2) AS a(n), \
             pg_catalog.generate_series($1, $2) AS b(n) \
             ORDER BY a.n, b.n",
        params: 2,
        columns: 2,
    },
];

/// The template whose SQL text matches byte for byte.
pub fn template_for(sql: &str) -> Option<&'static QueryTemplate> {
    TEMPLATES.iter().find(|template| template.sql == sql)
}

pub fn template_by_id(id: &str) -> Option<&'static QueryTemplate> {
    TEMPLATES.iter().find(|template| template.id == id)
}

/// The closed parameter/result schema digests of a template.
///
/// They are derived from the template identity, never accepted from the
/// registration envelope, so a registration cannot claim a schema the native
/// codec does not implement.
pub fn param_schema_digest(template: &QueryTemplate) -> String {
    domain_digest(
        "v29-g7-query-param-schema-v1",
        &format!("{}:int4:{}", template.id, template.params),
    )
}

pub fn result_schema_digest(template: &QueryTemplate) -> String {
    domain_digest(
        "v29-g7-query-result-schema-v1",
        &format!("{}:int4:{}:notnull", template.id, template.columns),
    )
}

/// SHA-256 over `domain`, a newline, and raw bytes.
///
/// The body is hashed as bytes, never as text: a result or parameter payload
/// is binary and a lossy UTF-8 round trip would change its digest.
pub fn domain_digest_bytes(domain: &str, body: &[u8]) -> String {
    let mut hasher = Sha256::new();
    hasher.update(domain.as_bytes());
    hasher.update(b"\n");
    hasher.update(body);
    hex_of(hasher.finalize().as_slice())
}

pub fn domain_digest(domain: &str, body: &str) -> String {
    domain_digest_bytes(domain, body.as_bytes())
}

pub fn sha256_hex(bytes: &[u8]) -> String {
    let mut hasher = Sha256::new();
    hasher.update(bytes);
    hex_of(hasher.finalize().as_slice())
}

fn hex_of(bytes: &[u8]) -> String {
    const HEX: &[u8] = b"0123456789abcdef";
    let mut out = String::with_capacity(bytes.len() * 2);
    for byte in bytes {
        out.push(HEX[(byte >> 4) as usize] as char);
        out.push(HEX[(byte & 0x0f) as usize] as char);
    }
    out
}

/// Why a registration is not executable.
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum BindingRefusal {
    /// `sql_text` is not one of the reviewed static statements.
    SqlNotAllowed,
    /// The stored digests do not describe this template.
    SchemaMismatch,
    /// The role is not an approved read-only role.
    RoleNotAllowed,
    /// The principal scope is missing or malformed.
    ScopeInvalid,
    /// The registration is not the live version, is revoked, or is expired.
    NotLive,
    /// The durable identity does not reproduce.
    HandleDigestMismatch,
}

impl BindingRefusal {
    pub fn code(self) -> &'static str {
        match self {
            BindingRefusal::SqlNotAllowed => "query_sql_not_allowed",
            BindingRefusal::SchemaMismatch => "query_schema_mismatch",
            BindingRefusal::RoleNotAllowed => "query_role_not_allowed",
            BindingRefusal::ScopeInvalid => "query_scope_invalid",
            BindingRefusal::NotLive => "query_registration_not_live",
            BindingRefusal::HandleDigestMismatch => "query_handle_digest_mismatch",
        }
    }
}

/// One immutable, fully resolved query registration.
///
/// Every field comes from the catalog or is derived from it. Nothing here can
/// be influenced by a guest.
pub struct QueryBinding {
    pub query_id: String,
    pub query_version: i64,
    pub template: &'static QueryTemplate,
    pub sql_digest: String,
    pub param_schema_digest: String,
    pub result_schema_digest: String,
    pub role_name: String,
    pub role_oid: u32,
    pub principal_scope: String,
    pub expires_micros: i64,
    pub max_rows: i64,
    pub max_bytes: i64,
    pub timeout_ms: i64,
    pub handle_digest: String,
}

impl QueryBinding {
    /// Rebuild the durable identity from the catalog columns alone.
    ///
    /// The opaque runtime `u64` handle is deliberately absent: it is fresh per
    /// root and is not a registration identity.
    pub fn compute_handle_digest(
        query_id: &str,
        query_version: i64,
        template_id: &str,
        sql_digest: &str,
        param_schema_digest: &str,
        result_schema_digest: &str,
        role_name: &str,
        max_rows: i64,
        max_bytes: i64,
        timeout_ms: i64,
        principal_scope: &str,
        expires_micros: i64,
    ) -> String {
        let body = [
            query_id.to_string(),
            query_version.to_string(),
            template_id.to_string(),
            sql_digest.to_string(),
            param_schema_digest.to_string(),
            result_schema_digest.to_string(),
            role_name.to_string(),
            max_rows.to_string(),
            max_bytes.to_string(),
            timeout_ms.to_string(),
            principal_scope.to_string(),
            expires_micros.to_string(),
        ]
        .join("\n");
        domain_digest(HANDLE_DIGEST_DOMAIN, &body)
    }

    /// Validate one catalog row against the closed template set.
    ///
    /// `role_oid` and `role_ok` are resolved by the caller from `pg_roles`; this
    /// function owns only the shape and the identity checks.
    /// Validate one catalog row against the closed template set.
    ///
    /// The allowlist decision comes first, before any role or catalog fact is
    /// consulted, so a statement that is not one of the reviewed templates is
    /// refused as `query_sql_not_allowed` and never reaches the role path.
    pub fn resolve(
        query_id: String,
        query_version: i64,
        sql_text: &str,
        sql_digest: &str,
        param_schema_digest: &str,
        result_schema_digest: &str,
        role_name: &str,
        max_rows: i64,
        max_bytes: i64,
        timeout_ms: i64,
        principal_scope: &str,
        expires_micros: i64,
        role_oid: u32,
        role_ok: bool,
    ) -> Result<Rc<Self>, BindingRefusal> {
        let Some(template) = template_for(sql_text) else {
            return Err(BindingRefusal::SqlNotAllowed);
        };
        if sql_digest != sha256_hex(sql_text.as_bytes())
            || param_schema_digest != Self::expected_param_digest(template)
            || result_schema_digest != Self::expected_result_digest(template)
        {
            return Err(BindingRefusal::SchemaMismatch);
        }
        if !role_ok || role_oid == 0 {
            return Err(BindingRefusal::RoleNotAllowed);
        }
        if principal_scope.is_empty() || !principal_scope.starts_with("principal:") {
            return Err(BindingRefusal::ScopeInvalid);
        }
        let expected = Self::compute_handle_digest(
            &query_id,
            query_version,
            template.id,
            sql_digest,
            param_schema_digest,
            result_schema_digest,
            role_name,
            max_rows,
            max_bytes,
            timeout_ms,
            principal_scope,
            expires_micros,
        );
        let binding = Rc::new(Self {
            query_id,
            query_version,
            template,
            sql_digest: sql_digest.to_string(),
            param_schema_digest: param_schema_digest.to_string(),
            result_schema_digest: result_schema_digest.to_string(),
            role_name: role_name.to_string(),
            role_oid,
            principal_scope: principal_scope.to_string(),
            expires_micros,
            max_rows,
            max_bytes,
            timeout_ms,
            handle_digest: expected,
        });
        Ok(binding)
    }

    fn expected_param_digest(template: &QueryTemplate) -> String {
        param_schema_digest(template)
    }

    fn expected_result_digest(template: &QueryTemplate) -> String {
        result_schema_digest(template)
    }

    pub fn expired(&self, now_micros: i64) -> bool {
        self.expires_micros <= now_micros
    }
}

/// Bounded parameter payload. Only `int4` values in schema order.
pub fn decode_params(bytes: &[u8], expected: usize) -> Option<Vec<i32>> {
    if bytes.len() < 2 || bytes[0] != PARAM_CODEC_VERSION {
        return None;
    }
    let count = bytes[1] as usize;
    if count != expected || bytes.len() != 2 + count * 4 {
        return None;
    }
    let mut values = Vec::with_capacity(count);
    for index in 0..count {
        let offset = 2 + index * 4;
        values.push(i32::from_be_bytes([
            bytes[offset],
            bytes[offset + 1],
            bytes[offset + 2],
            bytes[offset + 3],
        ]));
    }
    Some(values)
}

/// Canonical parameter bytes, used to commit to what the guest sent.
pub fn encode_params(values: &[i32]) -> Vec<u8> {
    let mut out = Vec::with_capacity(2 + values.len() * 4);
    out.push(PARAM_CODEC_VERSION);
    out.push(values.len() as u8);
    for value in values {
        out.extend_from_slice(&value.to_be_bytes());
    }
    out
}

pub fn params_digest(canonical: &[u8]) -> String {
    domain_digest_bytes(PARAMS_DIGEST_DOMAIN, canonical)
}

pub fn result_digest(bytes: &[u8]) -> String {
    domain_digest_bytes(RESULT_DIGEST_DOMAIN, bytes)
}

/// One observed row of an approved template: two non-null `int4` columns.
#[derive(Clone, Copy)]
pub struct Row {
    pub first: i32,
    pub second: i32,
}

/// Serialize a complete result. A zero-row success is still a five byte header,
/// so "no rows" and "no result" are distinguishable.
pub fn encode_result(rows: &[Row]) -> Vec<u8> {
    let mut out = Vec::with_capacity(RESULT_HEADER_BYTES + rows.len() * RESULT_ROW_BYTES);
    out.push(RESULT_CODEC_VERSION);
    out.extend_from_slice(&(rows.len() as u32).to_be_bytes());
    for row in rows {
        out.extend_from_slice(&row.first.to_be_bytes());
        out.extend_from_slice(&row.second.to_be_bytes());
    }
    out
}

/// The exact serialized size of `rows`, used to fail a cap before the buffer is
/// ever filled.
pub fn encoded_len(rows: usize) -> i64 {
    (RESULT_HEADER_BYTES + rows * RESULT_ROW_BYTES) as i64
}

/// Which ceiling a refused query hit.
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum CapKind {
    Rows,
    Bytes,
    Time,
}

impl CapKind {
    pub fn code(self) -> &'static str {
        match self {
            CapKind::Rows => "query_rows_exceeded",
            CapKind::Bytes => "query_bytes_exceeded",
            CapKind::Time => "query_time_exceeded",
        }
    }
}

/// Closed result of one guarded query. There is no partial-success variant.
pub enum QueryOutcome {
    Ok { rows: Vec<Row>, bytes: Vec<u8> },
    /// A recoverable PostgreSQL error, reduced to its SQLSTATE. The message,
    /// detail, hint and query text never cross this boundary.
    SqlError { sqlstate: String },
    /// A ceiling was exceeded. The result is discarded; nothing truncated is
    /// ever published as a success.
    Limit { kind: CapKind },
    /// Cancel or shutdown. This keeps its own kind and is never reduced to a
    /// value the guest may handle: the outer layer re-raises it only after
    /// every Store and Instance is gone.
    Interrupt { sqlstate: String },
    /// The guard itself failed, including a descriptor or column-type fault.
    /// Terminal, and kept apart from an ordinary SQL error.
    Driver,
}

/// What one guarded call produced plus what it actually cost.
///
/// Consumption is reported even on a refusal, so a failed or rolled back query
/// is charged what it observed and never refunds the tree.
pub struct QueryRun {
    pub outcome: QueryOutcome,
    pub observed_rows: u64,
    pub observed_bytes: u64,
    pub elapsed_micros: u64,
    /// Absolute PostgreSQL timestamp, opaque to Rust and never guest-visible.
    pub local_deadline: i64,
    /// Security-context restore evidence, captured after the boundary closed.
    pub identity_restored: bool,
    /// Enforced settings sampled under the query role, before cursor open.
    pub row_security_on: bool,
    pub search_path_fixed: bool,
    /// 0 none, 1 local only, 2 outer only, 3 the earlier of the two.
    pub deadline_source: i32,
}

/// One `step_query_logs` row, appended outside the query-local subtransaction.
pub struct QueryLogRecord {
    pub step_execution_id: String,
    pub query_seq: i64,
    pub query_id: String,
    pub handle_digest: String,
    pub params_digest: String,
    pub result_digest: Option<String>,
    pub snapshot_digest: String,
    pub row_count: Option<i64>,
    pub byte_count: Option<i64>,
    pub outcome: &'static str,
}

/// One line of the policy commitment for a live query registration.
///
/// The policy binds the **versioned** identity: the query version, the
/// `target_kind` of the callback row that authorizes it, and the durable
/// `query_handle_digest` of exactly that version. A successor version changes
/// this line, so a policy published for the previous version no longer matches
/// and the root is refused before any guest runs. Binding only the callback row
/// would let a replaced query body execute under an old policy.
pub fn query_commitment_line(
    query_id: &str,
    query_version: i64,
    target_kind: &str,
    handle_digest: &str,
) -> String {
    domain_digest(
        QUERY_COMMITMENT_DOMAIN,
        &format!("{query_id}\n{query_version}\n{target_kind}\n{handle_digest}"),
    )
}

/// The whole registration-set commitment.
///
/// With no live query registration this is the legacy G7-3 value: SHA-256 over
/// the sorted callback registration digests, so the existing invoke-only gates
/// are unchanged. As soon as one query registration is live, the set is
/// domain-separated and every callback digest and query line contributes.
pub fn registration_set_commitment(
    callback_digests: &[String],
    query_lines: &[String],
) -> String {
    if query_lines.is_empty() {
        // The legacy G7-3 value is SHA-256 over the SORTED callback digests.
        // Sorting here keeps every existing invoke-only policy byte-identical;
        // dropping it would silently invalidate every published G7-3 policy.
        let mut ordered: Vec<&str> = callback_digests.iter().map(String::as_str).collect();
        ordered.sort_unstable();
        if ordered.len() == 1 {
            return sha256_hex(ordered[0].as_bytes());
        }
        return sha256_hex(ordered.join("\n").as_bytes());
    }
    let mut lines: Vec<&str> = callback_digests.iter().map(String::as_str).collect();
    lines.extend(query_lines.iter().map(String::as_str));
    lines.sort_unstable();
    domain_digest_bytes(QUERY_SET_COMMITMENT_DOMAIN, lines.join("\n").as_bytes())
}

/// Every distinct template id, for the vector and the gate's static assertions.
pub fn template_ids() -> BTreeSet<&'static str> {
    TEMPLATES.iter().map(|template| template.id).collect()
}
