//! An independent PostgreSQL-backed `LedgerPort`.
//!
//! SQL decides durable duplicate identity, fencing, expiry, replay, timestamps, and
//! visibility. Rust decides trait semantics and owns permit custody. The callback wire
//! is strict versioned JSON and carries no permit material of any kind.

use v25_core::ports::{
    BoundaryCommitResult, ClaimResult, LedgerPort, PortError, ReconcileResult, RevalidateResult,
    SettleResult,
};
use v25_core::strict_json::{self, JsonObject, JsonValue, ParseLimits, SafeInteger};
use v25_core::types::{
    ArtifactMode, ArtifactRef, BoundaryReceipt, CurrentAuth, DispatchPermit, EvidenceRecord,
    ExecutionRecord, ExternalOutcome, OriginalIdentity, OutcomeRecord, RetryPolicy, SettleReceipt,
};

use v25_core::core_custody::{consume_permit, issue_permit};
use crate::pg_ledger::LedgerCall;
use std::sync::atomic::{AtomicU64, Ordering};

pub const OP_CLAIM_CORE: u32 = 20;
pub const OP_BOUNDARY_CORE: u32 = 21;
pub const OP_REVALIDATE: u32 = 22;
pub const OP_SETTLE: u32 = 23;
pub const OP_RECONCILE: u32 = 24;
pub const OP_REREAD_RECORD: u32 = 25;
pub const OP_REREAD_BOUNDARY: u32 = 26;
pub const OP_CLOCK_SAMPLE: u32 = 32;
pub const OP_APPROVAL_CHECKPOINT: u32 = 33;

pub const WIRE_SCHEMA: &str = "v29-exec-owner-port/v1";
static PERMIT_COUNTER: AtomicU64 = AtomicU64::new(1);

#[derive(Clone, Debug)]
pub struct OutstandingClaim {
    execution_id: String,
    attempt: u32,
    ticket_digest: String,
    owner: String,
    fence: String,
    authorization_expiry_ms: u64,
    permit_id: String,
    obligation_generation: Option<u64>,
}

impl WireReply {
    pub(crate) fn status(&self) -> &str { &self.status }
    pub(crate) fn reason(&self) -> Option<&str> { self.reason.as_deref() }
    pub(crate) fn facts(&self) -> &JsonObject { &self.facts }
}

impl OutstandingClaim {
    pub fn obligation_generation(&self) -> Option<u64> {
        self.obligation_generation
    }
}

#[derive(Clone, Debug)]
enum OutstandingState {
    /// A genuine unconsumed permit still eligible to request the boundary's first write.
    FirstWrite(OutstandingClaim),
    /// The same custody binding after any uncertain/non-write first-write outcome.  It
    /// may exact-replay a committed boundary, but it can never request another write.
    RecoveryOnly(OutstandingClaim),
}

impl OutstandingState {
    fn claim(&self) -> &OutstandingClaim {
        match self {
            Self::FirstWrite(claim) | Self::RecoveryOnly(claim) => claim,
        }
    }

    fn first_write(&self) -> bool {
        matches!(self, Self::FirstWrite(_))
    }
}

fn string(value: &str) -> JsonValue {
    JsonValue::String(value.to_owned())
}

fn json_integer(value: u64) -> JsonValue {
    JsonValue::Integer(SafeInteger::new(i64::try_from(value).expect("wire integer must fit i64")).expect("wire integer must be safe"))
}

fn integer_string(value: u64) -> JsonValue {
    string(&value.to_string())
}

fn optional_integer_string(value: Option<u64>) -> JsonValue {
    value.map_or(JsonValue::Null, integer_string)
}

fn object(entries: Vec<(&str, JsonValue)>) -> JsonValue {
    JsonValue::Object(
        entries
            .into_iter()
            .map(|(key, value)| (key.to_owned(), value))
            .collect::<JsonObject>(),
    )
}

fn auth_json(auth: &CurrentAuth) -> JsonValue {
    object(vec![
        ("current_fence", string(&auth.current_fence)),
        (
            "lease",
            object(vec![
                ("lease_until_ms", integer_string(auth.lease.lease_until_ms)),
                (
                    "sample",
                    object(vec![
                        (
                            "captured_at_mono_ms",
                            integer_string(auth.lease.sample.captured_at_mono_ms),
                        ),
                        (
                            "ledger_time_upper_bound_ms",
                            integer_string(auth.lease.sample.ledger_time_upper_bound_ms),
                        ),
                        (
                            "rtt_upper_bound_ms",
                            optional_integer_string(auth.lease.sample.rtt_upper_bound_ms),
                        ),
                        (
                            "valid_until_mono_ms",
                            integer_string(auth.lease.sample.valid_until_mono_ms),
                        ),
                    ]),
                ),
            ]),
        ),
        ("owner", string(&auth.owner)),
    ])
}

fn identity_json(identity: &OriginalIdentity) -> JsonValue {
    object(vec![
        ("attempt", json_integer(u64::from(identity.attempt))),
        ("execution_id", string(&identity.execution_id)),
        ("idempotency_key", string(&identity.idempotency_key)),
        ("original_fence", string(&identity.original_fence)),
    ])
}

fn envelope(op: u32, entries: Vec<(&str, JsonValue)>) -> String {
    let mut fields = vec![
        ("op", json_integer(u64::from(op))),
        ("schema", string(WIRE_SCHEMA)),
    ];
    fields.extend(entries);
    object(fields).canonical_string()
}

pub(crate) struct WireReply {
    status: String,
    reason: Option<String>,
    facts: JsonObject,
}

pub(crate) fn call(callback: LedgerCall, op: u32, request: &str) -> Result<WireReply, ()> {
    let mut buffer = vec![0u8; 65536];
    let code = callback(op, request.as_ptr(), request.len(), buffer.as_mut_ptr(), buffer.len());
    if code < 0 || code as usize > buffer.len() {
        return Err(());
    }
    let raw_bytes = &buffer[..code as usize];
    let value = strict_json::parse_bytes_with_limits(raw_bytes, ParseLimits::process_invoke_v1())
        .map_err(|_| ())?;
    let JsonValue::Object(root) = value else { return Err(()) };
    if root.len() != 5 {
        return Err(());
    }
    let schema = get_string(&root, "schema").ok_or(())?;
    if schema != WIRE_SCHEMA {
        return Err(());
    }
    let response_op = match root.get("op") {
        Some(JsonValue::Integer(value)) => u32::try_from(i64::from(*value)).map_err(|_| ())?,
        _ => return Err(()),
    };
    if response_op != op {
        return Err(());
    }
    let status = get_string(&root, "status").ok_or(())?;
    let reason = match root.get("reason") {
        Some(JsonValue::Null) => None,
        Some(JsonValue::String(value)) => Some(value.clone()),
        _ => return Err(()),
    };
    let Some(JsonValue::Object(facts)) = root.get("facts") else { return Err(()) };
    Ok(WireReply { status, reason, facts: facts.clone() })
}

fn get_string(object: &JsonObject, key: &str) -> Option<String> {
    match object.get(key) {
        Some(JsonValue::String(value)) => Some(value.clone()),
        _ => None,
    }
}

fn get_u64_string(object: &JsonObject, key: &str) -> Option<u64> {
    let value = get_string(object, key)?;
    if value.is_empty() || !value.bytes().all(|byte| byte.is_ascii_digit()) {
        return None;
    }
    value.parse().ok()
}

fn get_optional_u64_string(object: &JsonObject, key: &str) -> Option<Option<u64>> {
    match object.get(key) {
        Some(JsonValue::Null) => Some(None),
        Some(JsonValue::String(value)) => value.parse().ok().map(Some),
        _ => None,
    }
}

fn invalid_reason(reason: Option<&str>) -> &'static str {
    match reason.unwrap_or("invalid_response") {
        "stale_owner" => "stale_owner",
        "intent_already_exists" => "intent_already_exists",
        "identity_conflict" => "identity_conflict",
        "ticket_digest_mismatch" => "ticket_digest_mismatch",
        "original_owner_mismatch" => "original_owner_mismatch",
        "missing_obligation" => "missing_obligation",
        "stale_obligation_generation" => "stale_obligation_generation",
        "missing_boundary" => "missing_boundary",
        "missing_record" => "missing_record",
        "record_identity_conflict" => "record_identity_conflict",
        "malformed_request" => "malformed_request",
        "closed_connection" => "closed_connection",
        "autocommit_connection" => "autocommit_connection",
        "non_idle_connection" => "non_idle_connection",
        "concurrent_connection_use" => "concurrent_connection_use",
        "obligation_create_refused" => "obligation_create_refused",
        "invalid_create_envelope" => "invalid_create_envelope",
        _ => "invalid_response",
    }
}

fn approval_invalid_reason(reason: Option<&str>) -> &'static str {
    match reason.unwrap_or("invalid_response") {
        "approval_missing" => "approval_missing",
        "approval_wrong_binding" => "approval_wrong_binding",
        "approval_already_consumed" => "approval_already_consumed",
        "approval_revoked" => "approval_revoked",
        "approval_expired" => "approval_expired",
        _ => "invalid_response",
    }
}

fn conflict_reason(reason: Option<&str>) -> &'static str {
    match reason.unwrap_or("conflict_response") {
        "stale_fence" => "stale_fence",
        "authorization_expired" => "authorization_expired",
        "missing_intent" => "missing_intent",
        "intent_not_claimed" => "intent_not_claimed",
        "ticket_digest_mismatch" => "ticket_digest_mismatch",
        "missing_outstanding_authority" => "missing_outstanding_authority",
        "boundary_in_progress" => "boundary_in_progress",
        "durable_identity_conflict" => "durable_identity_conflict",
        "settle_outcome_conflict" => "settle_outcome_conflict",
        "settle_outcome_mismatch" => "settle_outcome_mismatch",
        "outcome_receipt_missing" => "outcome_receipt_missing",
        "pre_dispatch_evidence_missing" => "pre_dispatch_evidence_missing",
        "boundary_already_committed" => "boundary_already_committed",
        "not_settleable" => "not_settleable",
        "missing_original" => "missing_original",
        "original_identity_conflict" => "original_identity_conflict",
        "evidence_not_durable" => "evidence_not_durable",
        "outcome_conflict" => "outcome_conflict",
        "invalid_core_state" => "invalid_core_state",
        "stale_obligation_generation" => "stale_obligation_generation",
        "missing_obligation" => "missing_obligation",
        "not_receiptable" => "not_receiptable",
        "evidence_binding_conflict" => "evidence_binding_conflict",
        "pre_commit_fault" => "pre_commit_fault",
        _ => "conflict_response",
    }
}

fn exact_fact_keys(facts: &JsonObject, keys: &[&str]) -> bool {
    facts.len() == keys.len() && keys.iter().all(|key| facts.contains_key(*key))
}

fn boundary_receipt_from_facts(facts: &JsonObject) -> Option<BoundaryReceipt> {
    Some(BoundaryReceipt {
        boundary_id: get_string(facts, "boundary_id")?,
        execution_id: get_string(facts, "execution_id")?,
        attempt: u32::try_from(match facts.get("attempt") {
            Some(JsonValue::Integer(value)) => i64::from(*value),
            _ => return None,
        }).ok()?,
        ticket_digest: get_string(facts, "ticket_digest")?,
        fence: get_string(facts, "fence")?,
        committed_at_ms: get_u64_string(facts, "committed_at_ms")?,
        authorization_expiry_ms: get_u64_string(facts, "authorization_expiry_ms")?,
    })
}

fn parse_boundary_facts(facts: &JsonObject) -> Option<BoundaryReceipt> {
    if !exact_fact_keys(facts, &[
        "boundary_id", "execution_id", "attempt", "ticket_digest", "fence",
        "committed_at_ms", "authorization_expiry_ms", "obligation_generation",
    ]) { return None; }
    boundary_receipt_from_facts(facts)
}

fn parse_settle_facts(facts: &JsonObject) -> Option<SettleReceipt> {
    if !exact_fact_keys(facts, &[
        "receipt_id", "execution_id", "attempt", "ticket_digest", "outcome",
        "outcome_digest", "fence", "committed_at_ms", "obligation_generation",
    ]) { return None; }
    let outcome = match get_string(facts, "outcome")?.as_str() {
        "known_not_sent" => ExternalOutcome::KnownNotSent,
        "responded_ok" => ExternalOutcome::RespondedOk,
        "responded_error" => ExternalOutcome::RespondedError,
        "send_uncertain" => ExternalOutcome::SendUncertain,
        _ => return None,
    };
    Some(SettleReceipt {
        receipt_id: get_string(facts, "receipt_id")?,
        execution_id: get_string(facts, "execution_id")?,
        attempt: u32::try_from(match facts.get("attempt") {
            Some(JsonValue::Integer(value)) => i64::from(*value),
            _ => return None,
        }).ok()?,
        ticket_digest: get_string(facts, "ticket_digest")?,
        outcome,
        outcome_digest: get_string(facts, "outcome_digest")?,
        fence: get_string(facts, "fence")?,
        committed_at_ms: get_u64_string(facts, "committed_at_ms")?,
    })
}

fn json_string_field(value: &JsonValue) -> Option<String> {
    match value { JsonValue::String(text) => Some(text.clone()), _ => None }
}

fn json_u64(value: &JsonValue) -> Option<u64> {
    match value {
        JsonValue::Integer(number) => u64::try_from(i64::from(*number)).ok(),
        JsonValue::String(text) if text.bytes().all(|byte| byte.is_ascii_digit()) => text.parse().ok(),
        _ => None,
    }
}

pub(crate) fn execution_record_from_json(value: &JsonValue) -> Option<ExecutionRecord> {
    let JsonValue::Object(root) = value else { return None };
    if root.len() != 10 { return None; }
    let artifact_value = root.get("artifact_ref")?;
    let JsonValue::Object(artifact) = artifact_value else { return None };
    if artifact.len() != 5 { return None; }
    let mode = match json_string_field(artifact.get("artifact_mode")?)?.as_str() {
        "script" => ArtifactMode::Script,
        "executable" => ArtifactMode::Executable,
        _ => return None,
    };
    let artifact_ref = ArtifactRef::new(
        json_string_field(artifact.get("artifact_digest")?)?,
        mode,
        json_string_field(artifact.get("runtime_digest")?)?,
        json_string_field(artifact.get("approval_id")?)?,
        json_string_field(artifact.get("descriptor_digest")?)?,
    ).ok()?;
    let retry_value = root.get("retry_policy")?;
    let JsonValue::Object(retry) = retry_value else { return None };
    if retry.len() != 3 { return None; }
    let retry_policy = RetryPolicy::new(
        json_string_field(retry.get("schema_version")?)?,
        json_string_field(retry.get("automatic_retry")?)?,
        json_string_field(retry.get("new_attempt")?)?,
    ).ok()?;
    ExecutionRecord::new(
        json_string_field(root.get("execution_id")?)?,
        u32::try_from(json_u64(root.get("attempt")?)?).ok()?,
        json_string_field(root.get("idempotency_key")?)?,
        json_string_field(root.get("original_fence")?)?,
        json_string_field(root.get("original_owner")?)?,
        artifact_ref,
        json_string_field(root.get("input_bytes_sha256")?)?,
        root.get("budget")?.clone(),
        root.get("deadline")?.clone(),
        retry_policy,
    ).ok()
}

pub(crate) fn parse_execution_record_bytes(bytes: &[u8]) -> Option<ExecutionRecord> {
    let value = strict_json::parse_bytes_with_limits(bytes, ParseLimits::process_invoke_v1()).ok()?;
    execution_record_from_json(&value)
}

pub(crate) fn parse_auth_bytes(bytes: &[u8]) -> Option<CurrentAuth> {
    let value = strict_json::parse_bytes_with_limits(bytes, ParseLimits::process_invoke_v1()).ok()?;
    let JsonValue::Object(root) = value else { return None };
    if root.len() != 3 { return None; }
    let JsonValue::Object(lease) = root.get("lease")? else { return None };
    if lease.len() != 2 { return None; }
    let JsonValue::Object(sample) = lease.get("sample")? else { return None };
    if sample.len() != 4 { return None; }
    let rtt = match sample.get("rtt_upper_bound_ms")? {
        JsonValue::Null => None,
        value => Some(json_u64(value)?),
    };
    Some(CurrentAuth {
        owner: json_string_field(root.get("owner")?)?,
        current_fence: json_string_field(root.get("current_fence")?)?,
        lease: v25_core::types::LeaseObservation {
            lease_until_ms: json_u64(lease.get("lease_until_ms")?)?,
            sample: v25_core::types::LedgerTimeSample {
                ledger_time_upper_bound_ms: json_u64(sample.get("ledger_time_upper_bound_ms")?)?,
                captured_at_mono_ms: json_u64(sample.get("captured_at_mono_ms")?)?,
                rtt_upper_bound_ms: rtt,
                valid_until_mono_ms: json_u64(sample.get("valid_until_mono_ms")?)?,
            },
        },
    })
}

pub(crate) fn parse_identity_bytes(bytes: &[u8]) -> Option<OriginalIdentity> {
    let value = strict_json::parse_bytes_with_limits(bytes, ParseLimits::process_invoke_v1()).ok()?;
    let JsonValue::Object(root) = value else { return None };
    if root.len() != 4 { return None; }
    Some(OriginalIdentity {
        execution_id: json_string_field(root.get("execution_id")?)?,
        attempt: u32::try_from(json_u64(root.get("attempt")?)?).ok()?,
        original_fence: json_string_field(root.get("original_fence")?)?,
        idempotency_key: json_string_field(root.get("idempotency_key")?)?,
    })
}

pub(crate) fn parse_evidence_array_bytes(bytes: &[u8]) -> Option<Vec<EvidenceRecord>> {
    let value = strict_json::parse_bytes_with_limits(bytes, ParseLimits::process_invoke_v1()).ok()?;
    let JsonValue::Array(items) = value else { return None };
    items.iter().map(evidence_from_json).collect()
}

fn evidence_from_json(value: &JsonValue) -> Option<EvidenceRecord> {
    let JsonValue::Object(root) = value else { return None };
    if root.len() != 22 { return None; }
    let JsonValue::Object(interval) = root.get("ledger_time_interval")? else { return None };
    let lower = match interval.get("lower_bound_ms")? {
        JsonValue::Null => None,
        item => Some(json_u64(item)?),
    };
    Some(EvidenceRecord {
        execution_id: json_string_field(root.get("execution_id")?)?,
        attempt: u32::try_from(json_u64(root.get("attempt")?)?).ok()?,
        idempotency_key: json_string_field(root.get("idempotency_key")?)?,
        original_fence: json_string_field(root.get("original_fence")?)?,
        current_fence: json_string_field(root.get("current_fence")?)?,
        ticket_digest: json_string_field(root.get("ticket_digest")?)?,
        boundary_id: json_string_field(root.get("boundary_id")?)?,
        observation: json_string_field(root.get("observation")?)?,
        response_digest: match root.get("response_digest")? { JsonValue::Null => None, item => Some(json_string_field(item)?) },
        wire_sha256: json_string_field(root.get("wire_sha256")?)?,
        monotonic_ms: json_u64(root.get("monotonic_ms")?)?,
        ledger_time_lower_bound_ms: lower,
        ledger_time_upper_bound_ms: json_u64(interval.get("upper_bound_ms")?)?,
        exit_code: match root.get("exit_code")? { JsonValue::Null => None, item => Some(i64::try_from(json_u64(item)?).ok()?) },
        signal: match root.get("signal")? { JsonValue::Null => None, item => Some(json_string_field(item)?) },
        timed_out: match root.get("timed_out")? { JsonValue::Null => None, JsonValue::Bool(item) => Some(*item), _ => return None },
        stderr_truncated: match root.get("stderr_truncated")? { JsonValue::Null => None, JsonValue::Bool(item) => Some(*item), _ => return None },
        cleanup_status: json_string_field(root.get("cleanup_status")?)?,
        manual_debt: match root.get("manual_debt")? { JsonValue::Bool(item) => *item, _ => return None },
        residual_debt: match root.get("residual_debt")? { JsonValue::Null => None, item => Some(json_string_field(item)?) },
        artifact_digest: json_string_field(root.get("artifact_digest")?)?,
        runtime_digest: json_string_field(root.get("runtime_digest")?)?,
    })
}

/// Typed outcome of the OA-EXPIRY-002 action-edge approval checkpoint.
///
/// This is deliberately outside the frozen `LedgerPort` trait: it is an additional
/// production checkpoint, not a permit/custody operation.  `Valid` is constructed only
/// after the exact response projection and binding have been validated.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum ApprovalCheckpointResult {
    Valid { db_time_upper_bound_ms: u64 },
    Invalid(&'static str),
    Unknown(&'static str),
}

pub(crate) fn approval_checkpoint(
    callback: LedgerCall,
    approval_ref: &str,
    boundary_ref: &str,
    obligation_id: &str,
    run_id: &str,
    compensation_policy_id: &str,
) -> ApprovalCheckpointResult {
    let request = envelope(OP_APPROVAL_CHECKPOINT, vec![
        ("approval_ref", string(approval_ref)),
        ("boundary_ref", string(boundary_ref)),
        ("compensation_policy_id", string(compensation_policy_id)),
        ("obligation_id", string(obligation_id)),
        ("run_id", string(run_id)),
    ]);
    let Ok(reply) = call(callback, OP_APPROVAL_CHECKPOINT, &request) else {
        return ApprovalCheckpointResult::Unknown("approval_checkpoint_wire_unknown");
    };
    match reply.status.as_str() {
        "Valid" => {
            if reply.reason.is_some()
                || !exact_fact_keys(&reply.facts, &["approval_ref", "db_time_upper_bound_ms"])
                || get_string(&reply.facts, "approval_ref").as_deref() != Some(approval_ref)
            {
                return ApprovalCheckpointResult::Unknown("approval_checkpoint_response_unvalidated");
            }
            let Some(db_time_upper_bound_ms) = get_bounded_u64_string(&reply.facts, "db_time_upper_bound_ms") else {
                return ApprovalCheckpointResult::Unknown("approval_checkpoint_response_unvalidated");
            };
            ApprovalCheckpointResult::Valid { db_time_upper_bound_ms }
        }
        "Invalid" => {
            if !reply.facts.is_empty() {
                return ApprovalCheckpointResult::Unknown("approval_checkpoint_response_unvalidated");
            }
            ApprovalCheckpointResult::Invalid(approval_invalid_reason(reply.reason.as_deref()))
        }
        _ => ApprovalCheckpointResult::Unknown("approval_checkpoint_response_unvalidated"),
    }
}

/// A `LedgerPort` that owns permit issuance and keeps exactly one outstanding claim.
pub struct PgOwnerLedger {
    callback: LedgerCall,
    outstanding: Option<OutstandingState>,
    last_boundary_lookup: Option<(String, u32, String)>,
    last_boundary_receipt: Option<BoundaryReceipt>,
    obligation_expected_generation: Option<u64>,
    obligation_generation_context: Option<u64>,
}

/// Closed export statuses for the session ABI. The export code is derived from this
/// typed value, never from a serialized transport body.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum ExportStatus {
    Committed,
    Replay,
    Valid,
    Adopted,
    Debt,
    Missing,
    Invalid,
    StaleOwner,
    Conflict,
    Unknown,
    Corrupt,
}

impl ExportStatus {
    pub(crate) fn as_str(self) -> &'static str {
        match self {
            Self::Committed => "Committed",
            Self::Replay => "Replay",
            Self::Valid => "Valid",
            Self::Adopted => "Adopted",
            Self::Debt => "Debt",
            Self::Missing => "Missing",
            Self::Invalid => "Invalid",
            Self::StaleOwner => "StaleOwner",
            Self::Conflict => "Conflict",
            Self::Unknown => "Unknown",
            Self::Corrupt => "Corrupt",
        }
    }

    pub(crate) fn abi_code(self) -> i64 {
        match self {
            Self::Committed | Self::Valid | Self::Adopted | Self::Debt | Self::Missing => 0,
            Self::Replay => 4,
            Self::Invalid | Self::StaleOwner => 1,
            Self::Conflict => 2,
            Self::Unknown | Self::Corrupt => 3,
        }
    }
}

/// Validated operation-specific projection. Variants are constructed only after the
/// operation-specific checks have succeeded; failure paths always use `Empty`.
#[derive(Clone, Debug)]
pub(crate) enum TypedFacts {
    Empty,
    Claim {
        execution_id: String,
        attempt: u32,
        ticket_digest: String,
        fence: String,
        authorization_expiry_ms: u64,
        obligation_generation: Option<u64>,
    },
    Boundary {
        receipt: BoundaryReceipt,
        obligation_generation: Option<u64>,
    },
    Revalidate {
        authorization_expiry_ms: u64,
        max_action_deadline_ms: u64,
        cleanup_margin_ms: u64,
        obligation_generation: Option<u64>,
    },
    Settle {
        receipt: SettleReceipt,
        obligation_generation: Option<u64>,
    },
    Reconcile {
        reason: &'static str,
        outcome: Option<ExternalOutcome>,
        outcome_digest: Option<String>,
    },
    RereadRecord {
        execution_id: String,
        attempt: u32,
        record: ExecutionRecord,
        core_state: String,
        outcome: Option<ExternalOutcome>,
        outcome_digest: Option<String>,
        ticket_digest: String,
    },
    RereadBoundary {
        receipt: BoundaryReceipt,
        record: ExecutionRecord,
        core_state: String,
    },
}

/// One validated export outcome: status, allowlisted diagnostic and closed projection
/// are selected together inside the port.
#[derive(Clone, Debug)]
pub(crate) struct TypedExport {
    pub(crate) status: ExportStatus,
    pub(crate) reason: Option<&'static str>,
    pub(crate) facts: TypedFacts,
}

impl TypedExport {
    pub(crate) fn failure(status: ExportStatus, reason: &'static str) -> Self {
        Self { status, reason: Some(reason), facts: TypedFacts::Empty }
    }

    pub(crate) fn success(status: ExportStatus, facts: TypedFacts) -> Self {
        Self { status, reason: None, facts }
    }

    fn facts_json(&self) -> JsonValue {
        match &self.facts {
            TypedFacts::Empty => object(vec![]),
            TypedFacts::Claim {
                execution_id, attempt, ticket_digest, fence,
                authorization_expiry_ms, obligation_generation,
            } => object(vec![
                ("attempt", json_integer(u64::from(*attempt))),
                ("authorization_expiry_ms", integer_string(*authorization_expiry_ms)),
                ("execution_id", string(execution_id)),
                ("fence", string(fence)),
                ("obligation_generation", optional_integer_string(*obligation_generation)),
                ("ticket_digest", string(ticket_digest)),
            ]),
            TypedFacts::Boundary { receipt, obligation_generation } => object(vec![
                ("attempt", json_integer(u64::from(receipt.attempt))),
                ("authorization_expiry_ms", integer_string(receipt.authorization_expiry_ms)),
                ("boundary_id", string(&receipt.boundary_id)),
                ("committed_at_ms", integer_string(receipt.committed_at_ms)),
                ("execution_id", string(&receipt.execution_id)),
                ("fence", string(&receipt.fence)),
                ("obligation_generation", optional_integer_string(*obligation_generation)),
                ("ticket_digest", string(&receipt.ticket_digest)),
            ]),
            TypedFacts::Revalidate {
                authorization_expiry_ms, max_action_deadline_ms,
                cleanup_margin_ms, obligation_generation,
            } => object(vec![
                ("authorization_expiry_ms", integer_string(*authorization_expiry_ms)),
                ("cleanup_margin_ms", integer_string(*cleanup_margin_ms)),
                ("max_action_deadline_ms", integer_string(*max_action_deadline_ms)),
                ("obligation_generation", optional_integer_string(*obligation_generation)),
            ]),
            TypedFacts::Settle { receipt, obligation_generation } => object(vec![
                ("attempt", json_integer(u64::from(receipt.attempt))),
                ("committed_at_ms", integer_string(receipt.committed_at_ms)),
                ("execution_id", string(&receipt.execution_id)),
                ("fence", string(&receipt.fence)),
                ("obligation_generation", optional_integer_string(*obligation_generation)),
                ("outcome", string(receipt.outcome.as_str())),
                ("outcome_digest", string(&receipt.outcome_digest)),
                ("receipt_id", string(&receipt.receipt_id)),
                ("ticket_digest", string(&receipt.ticket_digest)),
            ]),
            TypedFacts::Reconcile { reason, outcome, outcome_digest } => {
                let mut entries = vec![("reason", string(reason))];
                if let Some(outcome) = outcome {
                    entries.push(("outcome", string(outcome.as_str())));
                }
                if let Some(digest) = outcome_digest {
                    entries.push(("outcome_digest", string(digest)));
                }
                object(entries)
            }
            TypedFacts::RereadRecord {
                execution_id, attempt, record, core_state, outcome, outcome_digest, ticket_digest,
            } => object(vec![
                ("attempt", json_integer(u64::from(*attempt))),
                ("core_state", string(core_state)),
                ("execution_id", string(execution_id)),
                ("outcome", outcome.map_or(JsonValue::Null, |value| string(value.as_str()))),
                ("outcome_digest", outcome_digest.as_deref().map_or(JsonValue::Null, string)),
                ("record", record.canonical_value()),
                ("ticket_digest", string(ticket_digest)),
            ]),
            TypedFacts::RereadBoundary { receipt, record, core_state } => object(vec![
                ("attempt", json_integer(u64::from(receipt.attempt))),
                ("authorization_expiry_ms", integer_string(receipt.authorization_expiry_ms)),
                ("boundary_id", string(&receipt.boundary_id)),
                ("committed_at_ms", integer_string(receipt.committed_at_ms)),
                ("core_state", string(core_state)),
                ("execution_id", string(&receipt.execution_id)),
                ("fence", string(&receipt.fence)),
                ("record", record.canonical_value()),
                ("ticket_digest", string(&receipt.ticket_digest)),
            ]),
        }
    }

    pub(crate) fn body(&self, op: u32) -> String {
        object(vec![
            ("facts", self.facts_json()),
            ("op", json_integer(u64::from(op))),
            ("reason", self.reason.map_or(JsonValue::Null, string)),
            ("schema", string(WIRE_SCHEMA)),
            ("status", string(self.status.as_str())),
        ]).canonical_string()
    }
}

fn valid_digest64(value: &str) -> bool {
    value.len() == 64 && value.bytes().all(|byte| matches!(byte, b'0'..=b'9' | b'a'..=b'f'))
}

fn bounded_sql_u64(value: u64) -> Option<u64> {
    if value <= i64::MAX as u64 { Some(value) } else { None }
}

fn get_bounded_u64_string(object: &JsonObject, key: &str) -> Option<u64> {
    bounded_sql_u64(get_u64_string(object, key)?)
}

fn get_optional_bounded_u64_string(object: &JsonObject, key: &str) -> Option<Option<u64>> {
    match get_optional_u64_string(object, key)? {
        Some(value) => bounded_sql_u64(value).map(Some),
        None => Some(None),
    }
}

fn positive_bounded_u64(value: u64) -> Option<u64> {
    if value > 0 { bounded_sql_u64(value) } else { None }
}

fn parse_outcome(value: &str) -> Option<ExternalOutcome> {
    match value {
        "known_not_sent" => Some(ExternalOutcome::KnownNotSent),
        "responded_ok" => Some(ExternalOutcome::RespondedOk),
        "responded_error" => Some(ExternalOutcome::RespondedError),
        "send_uncertain" => Some(ExternalOutcome::SendUncertain),
        _ => None,
    }
}

fn valid_core_state(value: &str) -> bool {
    matches!(value, "PLANNED" | "CLAIMED" | "DISPATCHED" | "RECEIPTED" | "SETTLED")
}

fn corrupt_reason(reason: Option<&str>) -> &'static str {
    match reason.unwrap_or("corrupt_state") {
        "record_identity_mismatch" => "record_identity_mismatch",
        "ticket_digest_mismatch" => "ticket_digest_mismatch",
        "boundary_record_mismatch" => "boundary_record_mismatch",
        "boundary_association_mismatch" => "boundary_association_mismatch",
        "boundary_timestamp_impossible" => "boundary_timestamp_impossible",
        "boundary_state_conflict" => "boundary_state_conflict",
        "boundary_missing_for_dispatched" => "boundary_missing_for_dispatched",
        "evidence_binding_mismatch" => "evidence_binding_mismatch",
        _ => "corrupt_state",
    }
}

fn reconcile_reason(reason: Option<&str>) -> Option<&'static str> {
    match reason? {
        "already_settled" => Some("already_settled"),
        "late_evidence_annotation_only" => Some("late_evidence_annotation_only"),
        "known_not_sent_recorded" => Some("known_not_sent_recorded"),
        "no_new_evidence" => Some("no_new_evidence"),
        "outcome_already_receipted" => Some("outcome_already_receipted"),
        "outcome_receipted" => Some("outcome_receipted"),
        "send_uncertain_adopted_as_debt" => Some("send_uncertain_adopted_as_debt"),
        _ => None,
    }
}

fn expected_next_generation(input: Option<u64>, output: Option<u64>) -> bool {
    match (input, output) {
        (Some(before), Some(after)) => before.checked_add(1) == Some(after),
        (None, None) => true,
        _ => false,
    }
}

fn replay_generation_compatible(input: Option<u64>, output: Option<u64>) -> bool {
    output.is_none() || output == input
}

fn validate_reconcile_witness(
    witness: &JsonValue,
    identity: &OriginalIdentity,
) -> Option<()> {
    let JsonValue::Object(witness) = witness else { return None };
    let record_value = witness.get("record")?;
    let record = execution_record_from_json(record_value)?;
    if record.execution_id() != identity.execution_id
        || record.attempt() != identity.attempt
        || record.original_fence() != identity.original_fence
        || record.idempotency_key() != identity.idempotency_key
    {
        return None;
    }
    if get_string(witness, "execution_id").as_deref() != Some(identity.execution_id.as_str())
        || get_string(witness, "idempotency_key").as_deref() != Some(identity.idempotency_key.as_str())
        || get_string(witness, "original_fence").as_deref() != Some(identity.original_fence.as_str())
        || get_string(witness, "ticket_digest").as_deref() != Some(record.ticket_digest_hex().as_str())
    {
        return None;
    }
    match witness.get("attempt") {
        Some(JsonValue::Integer(value)) if u32::try_from(i64::from(*value)).ok() == Some(identity.attempt) => {}
        _ => return None,
    }
    Some(())
}

fn reconcile_digest_matches(witness: &JsonValue, outcome: ExternalOutcome, digest: &str) -> bool {
    let JsonValue::Object(witness) = witness else { return false };
    let response_digest = match witness.get("response_digest") {
        Some(JsonValue::Null) => None,
        Some(JsonValue::String(value)) if valid_digest64(value) => Some(value.clone()),
        _ => return false,
    };
    let manual = matches!(witness.get("manual_debt"), Some(JsonValue::Bool(true)));
    let residual = matches!(witness.get("residual_debt"), Some(JsonValue::Bool(true)));
    if !matches!(witness.get("manual_debt"), Some(JsonValue::Bool(_)))
        || !matches!(witness.get("residual_debt"), Some(JsonValue::Bool(_)))
    {
        return false;
    }
    OutcomeRecord::with_facts(outcome, response_digest, manual, residual).digest_hex() == digest
}

impl PgOwnerLedger {
    pub fn new(callback: LedgerCall) -> Self {
        Self::with_obligation(callback, None)
    }

    pub fn with_obligation(callback: LedgerCall, expected_generation: Option<u64>) -> Self {
        PgOwnerLedger {
            callback,
            outstanding: None,
            last_boundary_lookup: None,
            last_boundary_receipt: None,
            obligation_expected_generation: expected_generation,
            obligation_generation_context: expected_generation,
        }
    }

    pub fn outstanding_obligation_generation(&self) -> Option<u64> {
        self.obligation_generation_context
    }

    /// Advance the generation context after the caller has validated a committed
    /// outcome handoff.  The only legal transition is monotone +1, enforced here;
    /// any other value is ignored so the next op fails its own validation instead
    /// of silently adopting a contradictory generation.
    pub(crate) fn set_obligation_generation_context(&mut self, next: Option<u64>) {
        let valid = match (self.obligation_generation_context, next) {
            (Some(before), Some(after)) => before.checked_add(1) == Some(after),
            (None, None) => true,
            _ => false,
        };
        if valid {
            self.obligation_generation_context = next;
        }
    }

    fn typed_call(&self, op: u32, request: String) -> Result<WireReply, ()> {
        call(self.callback, op, &request)
    }

    pub(crate) fn claim_with_export(
        &mut self,
        record: &ExecutionRecord,
        current_auth: &CurrentAuth,
    ) -> (ClaimResult, TypedExport) {
        if self.outstanding.is_some() {
            return (
                ClaimResult::Invalid("outstanding_claim"),
                TypedExport::failure(ExportStatus::Invalid, "outstanding_claim"),
            );
        }
        let request = envelope(OP_CLAIM_CORE, vec![
            ("auth", auth_json(current_auth)),
            ("expected_obligation_generation", optional_integer_string(self.obligation_expected_generation)),
            ("obligation_required", JsonValue::Bool(self.obligation_expected_generation.is_some())),
            ("record", record.canonical_value()),
            ("ticket_digest", string(&record.ticket_digest_hex())),
        ]);
        let Ok(reply) = self.typed_call(OP_CLAIM_CORE, request) else {
            return (
                ClaimResult::Unknown("claim_wire_unknown"),
                TypedExport::failure(ExportStatus::Unknown, "claim_wire_unknown"),
            );
        };
        match reply.status.as_str() {
            "Committed" => {
                let invalid = |result_reason: &'static str| {
                    (
                        ClaimResult::Unknown(result_reason),
                        TypedExport::failure(ExportStatus::Unknown, result_reason),
                    )
                };
                if reply.reason.is_some() {
                    return invalid("claim_response_unvalidated");
                }
                if !exact_fact_keys(&reply.facts, &[
                    "execution_id", "attempt", "ticket_digest", "fence",
                    "authorization_expiry_ms", "obligation_generation",
                ]) {
                    return invalid("claim_response_unvalidated");
                }
                let Some(execution_id) = get_string(&reply.facts, "execution_id") else {
                    return invalid("claim_response_unvalidated");
                };
                let Some(digest) = get_string(&reply.facts, "ticket_digest") else {
                    return invalid("claim_response_unvalidated");
                };
                let Some(fence) = get_string(&reply.facts, "fence") else {
                    return invalid("claim_response_unvalidated");
                };
                let Some(expiry) = get_bounded_u64_string(&reply.facts, "authorization_expiry_ms")
                    .and_then(positive_bounded_u64) else {
                    return invalid("claim_response_unvalidated");
                };
                let attempt = match reply.facts.get("attempt") {
                    Some(JsonValue::Integer(value)) => u32::try_from(i64::from(*value)).ok(),
                    _ => None,
                };
                let Some(obligation_generation) = get_optional_bounded_u64_string(&reply.facts, "obligation_generation") else {
                    return invalid("claim_response_unvalidated");
                };
                if execution_id != record.execution_id()
                    || !valid_digest64(&digest)
                    || digest != record.ticket_digest_hex()
                    || fence.is_empty()
                    || fence != current_auth.current_fence
                    || attempt != Some(record.attempt())
                    || !expected_next_generation(self.obligation_expected_generation, obligation_generation)
                {
                    return invalid("claim_response_unvalidated");
                }
                self.obligation_generation_context = obligation_generation;
                self.last_boundary_lookup = None;
                self.last_boundary_receipt = None;
                let permit_number = PERMIT_COUNTER.fetch_add(1, Ordering::Relaxed);
                let permit_id = format!("v29-local-permit-{permit_number}");
                let permit = issue_permit(record.ticket_digest(), &fence, expiry, &permit_id);
                self.outstanding = Some(OutstandingState::FirstWrite(OutstandingClaim {
                    execution_id: record.execution_id().to_owned(),
                    attempt: record.attempt(),
                    ticket_digest: record.ticket_digest_hex(),
                    owner: current_auth.owner.clone(),
                    fence: fence.clone(),
                    authorization_expiry_ms: expiry,
                    permit_id,
                    obligation_generation,
                }));
                let facts = TypedFacts::Claim {
                    execution_id,
                    attempt: record.attempt(),
                    ticket_digest: digest,
                    fence,
                    authorization_expiry_ms: expiry,
                    obligation_generation,
                };
                (ClaimResult::Claimed(permit), TypedExport::success(ExportStatus::Committed, facts))
            }
            "Invalid" => {
                let reason = invalid_reason(reply.reason.as_deref());
                (
                    ClaimResult::Invalid(reason),
                    TypedExport::failure(ExportStatus::Invalid, reason),
                )
            }
            "Conflict" => {
                // The frozen trait cannot express a definite no-write conflict on
                // claim; the typed export preserves it rather than collapsing the
                // distinction.
                let reason = conflict_reason(reply.reason.as_deref());
                (
                    ClaimResult::Invalid(reason),
                    TypedExport::failure(ExportStatus::Conflict, reason),
                )
            }
            _ => (
                ClaimResult::Unknown("claim_unknown"),
                TypedExport::failure(ExportStatus::Unknown, "claim_unknown"),
            ),
        }
    }

    pub(crate) fn commit_boundary_with_export(
        &mut self,
        permit: &mut DispatchPermit,
    ) -> (BoundaryCommitResult, TypedExport) {
        let digest = permit.execution_record_digest().to_hex();
        let matching = self.outstanding.as_ref().is_some_and(|state| {
            let claim = state.claim();
            claim.ticket_digest == digest
                && claim.fence == permit.captured_fence()
                && claim.authorization_expiry_ms == permit.authorization_expiry_ms()
                && claim.permit_id == permit.permit_id()
        });
        if self.outstanding.is_some() && !matching {
            return (
                BoundaryCommitResult::Conflict("permit_binding_mismatch"),
                TypedExport::failure(ExportStatus::Conflict, "permit_binding_mismatch"),
            );
        }
        let first_write = matching && self.outstanding.as_ref().is_some_and(OutstandingState::first_write);
        let (execution_id, attempt, owner, generation) = if matching {
            let claim = self.outstanding.as_ref().expect("matching checked").claim();
            (claim.execution_id.clone(), claim.attempt, claim.owner.clone(), claim.obligation_generation)
        } else if let Some((execution_id, attempt, known_digest)) = &self.last_boundary_lookup {
            if known_digest != &digest {
                return (
                    BoundaryCommitResult::Conflict("missing_outstanding_authority"),
                    TypedExport::failure(ExportStatus::Conflict, "missing_outstanding_authority"),
                );
            }
            (execution_id.clone(), *attempt, String::new(), None)
        } else {
            return (
                BoundaryCommitResult::Conflict("missing_outstanding_authority"),
                TypedExport::failure(ExportStatus::Conflict, "missing_outstanding_authority"),
            );
        };

        // Demotion is one-way and happens before the callback. Unknown, malformed or
        // invalid acknowledgement, receipt inconsistency, and every non-rearmable
        // conflict therefore leave recovery-only custody even if the transport later
        // proves rollback. The single allowlisted rearm is a verified pre-commit
        // in-flight lock conflict on the original first-write lane.
        let original_state = self.outstanding.clone();
        if first_write {
            if let Some(state) = self.outstanding.take() {
                self.outstanding = Some(OutstandingState::RecoveryOnly(state.claim().clone()));
            }
        }

        let request = envelope(OP_BOUNDARY_CORE, vec![
            ("attempt", json_integer(u64::from(attempt))),
            ("boundary_write", JsonValue::Bool(first_write)),
            ("execution_id", string(&execution_id)),
            ("fence", string(permit.captured_fence())),
            ("obligation_generation", optional_integer_string(generation)),
            ("owner", string(&owner)),
            ("ticket_digest", string(&digest)),
        ]);
        let Ok(reply) = self.typed_call(OP_BOUNDARY_CORE, request) else {
            return (
                BoundaryCommitResult::Unknown("boundary_wire_unknown"),
                TypedExport::failure(ExportStatus::Unknown, "boundary_wire_unknown"),
            );
        };
        match reply.status.as_str() {
            "Committed" | "Replay" => {
                let invalid = |result_reason: &'static str| {
                    (
                        BoundaryCommitResult::Unknown(result_reason),
                        TypedExport::failure(ExportStatus::Unknown, result_reason),
                    )
                };
                let is_committed = reply.status == "Committed";
                if reply.reason.is_some() {
                    return invalid("boundary_response_unvalidated");
                }
                if is_committed && !first_write {
                    return invalid("recovery_lane_write_reported");
                }
                let Some(receipt) = parse_boundary_facts(&reply.facts) else {
                    return invalid("boundary_response_unvalidated");
                };
                let Some(reply_generation) = get_optional_bounded_u64_string(&reply.facts, "obligation_generation") else {
                    return invalid("boundary_response_unvalidated");
                };
                let generation_valid = if is_committed {
                    expected_next_generation(generation, reply_generation)
                } else {
                    replay_generation_compatible(generation, reply_generation)
                };
                if receipt.execution_id != execution_id
                    || receipt.attempt != attempt
                    || !valid_digest64(&receipt.ticket_digest)
                    || receipt.ticket_digest != digest
                    || receipt.fence != permit.captured_fence()
                    || positive_bounded_u64(receipt.authorization_expiry_ms).is_none()
                    || receipt.authorization_expiry_ms != permit.authorization_expiry_ms()
                    || receipt.committed_at_ms > receipt.authorization_expiry_ms
                    || receipt.committed_at_ms > i64::MAX as u64
                    || receipt.boundary_id.is_empty()
                    || !generation_valid
                {
                    return invalid("boundary_response_unvalidated");
                }
                let previous = consume_permit(permit, &receipt.boundary_id);
                if is_committed && previous.is_some() {
                    return invalid("permit_consumption_inconsistent");
                }
                if let Some(original) = previous {
                    if original != receipt.boundary_id {
                        return invalid("permit_consumption_inconsistent");
                    }
                }
                if is_committed {
                    self.obligation_generation_context = reply_generation;
                }
                self.last_boundary_lookup = Some((execution_id.clone(), attempt, digest.clone()));
                self.last_boundary_receipt = Some(receipt.clone());
                self.outstanding = None;
                let facts = TypedFacts::Boundary { receipt: receipt.clone(), obligation_generation: reply_generation };
                if is_committed {
                    (
                        BoundaryCommitResult::Committed(receipt),
                        TypedExport::success(ExportStatus::Committed, facts),
                    )
                } else {
                    (
                        BoundaryCommitResult::Replay(receipt),
                        TypedExport::success(ExportStatus::Replay, facts),
                    )
                }
            }
            "Conflict" => {
                let reason = conflict_reason(reply.reason.as_deref());
                if first_write && reason == "boundary_in_progress" {
                    self.outstanding = original_state;
                }
                (
                    BoundaryCommitResult::Conflict(reason),
                    TypedExport::failure(ExportStatus::Conflict, reason),
                )
            }
            "Corrupt" => {
                let reason = corrupt_reason(reply.reason.as_deref());
                (
                    BoundaryCommitResult::Unknown(reason),
                    TypedExport::failure(ExportStatus::Corrupt, reason),
                )
            }
            _ => (
                BoundaryCommitResult::Unknown("boundary_unknown"),
                TypedExport::failure(ExportStatus::Unknown, "boundary_unknown"),
            ),
        }
    }

    pub(crate) fn revalidate_with_export(
        &mut self,
        current_auth: &CurrentAuth,
        record: &ExecutionRecord,
    ) -> (RevalidateResult, TypedExport) {
        let generation = self.obligation_generation_context;
        let request = envelope(OP_REVALIDATE, vec![
            ("advance_executing", JsonValue::Bool(generation.is_some())),
            ("auth", auth_json(current_auth)),
            ("obligation_generation", optional_integer_string(generation)),
            ("record", record.canonical_value()),
        ]);
        let Ok(reply) = self.typed_call(OP_REVALIDATE, request) else {
            return (
                RevalidateResult::Unknown("revalidate_wire_unknown"),
                TypedExport::failure(ExportStatus::Unknown, "revalidate_wire_unknown"),
            );
        };
        match reply.status.as_str() {
            "Valid" => {
                let invalid = |result_reason: &'static str| {
                    (
                        RevalidateResult::Unknown(result_reason),
                        TypedExport::failure(ExportStatus::Unknown, result_reason),
                    )
                };
                if reply.reason.is_some() {
                    return invalid("revalidate_response_unvalidated");
                }
                if !exact_fact_keys(&reply.facts, &[
                    "authorization_expiry_ms", "max_action_deadline_ms",
                    "cleanup_margin_ms", "obligation_generation",
                ]) {
                    return invalid("revalidate_response_unvalidated");
                }
                let Some(expiry) = get_bounded_u64_string(&reply.facts, "authorization_expiry_ms")
                    .and_then(positive_bounded_u64) else {
                    return invalid("revalidate_response_unvalidated");
                };
                let Some(max_action) = get_bounded_u64_string(&reply.facts, "max_action_deadline_ms")
                    .and_then(positive_bounded_u64) else {
                    return invalid("revalidate_response_unvalidated");
                };
                let Some(cleanup_margin) = get_bounded_u64_string(&reply.facts, "cleanup_margin_ms") else {
                    return invalid("revalidate_response_unvalidated");
                };
                let Some(reply_generation) = get_optional_bounded_u64_string(&reply.facts, "obligation_generation") else {
                    return invalid("revalidate_response_unvalidated");
                };
                if !expected_next_generation(generation, reply_generation)
                    || self.last_boundary_receipt.as_ref().is_some_and(|receipt| receipt.authorization_expiry_ms != expiry)
                {
                    return invalid("revalidate_response_unvalidated");
                }
                self.obligation_generation_context = reply_generation;
                let facts = TypedFacts::Revalidate {
                    authorization_expiry_ms: expiry,
                    max_action_deadline_ms: max_action,
                    cleanup_margin_ms: cleanup_margin,
                    obligation_generation: reply_generation,
                };
                (
                    RevalidateResult::Valid {
                        lease_observation: current_auth.lease.clone(),
                        authorization_expiry_ms: expiry,
                    },
                    TypedExport::success(ExportStatus::Valid, facts),
                )
            }
            "Invalid" => {
                let reason = invalid_reason(reply.reason.as_deref());
                (
                    RevalidateResult::Invalid(reason),
                    TypedExport::failure(ExportStatus::Invalid, reason),
                )
            }
            "Conflict" => {
                let reason = conflict_reason(reply.reason.as_deref());
                (
                    RevalidateResult::Invalid(reason),
                    TypedExport::failure(ExportStatus::Conflict, reason),
                )
            }
            "Corrupt" => {
                let reason = corrupt_reason(reply.reason.as_deref());
                (
                    RevalidateResult::Unknown(reason),
                    TypedExport::failure(ExportStatus::Corrupt, reason),
                )
            }
            _ => (
                RevalidateResult::Unknown("revalidate_unknown"),
                TypedExport::failure(ExportStatus::Unknown, "revalidate_unknown"),
            ),
        }
    }

    pub(crate) fn settle_with_export(
        &mut self,
        original_identity: &OriginalIdentity,
        current_auth: &CurrentAuth,
        outcome: ExternalOutcome,
        outcome_digest: &str,
    ) -> (SettleResult, TypedExport) {
        let generation = self.obligation_generation_context;
        let request = envelope(OP_SETTLE, vec![
            ("auth", auth_json(current_auth)),
            ("identity", identity_json(original_identity)),
            ("obligation_generation", optional_integer_string(generation)),
            ("outcome", string(outcome.as_str())),
            ("outcome_digest", string(outcome_digest)),
        ]);
        let Ok(reply) = self.typed_call(OP_SETTLE, request) else {
            return (
                SettleResult::Unknown("settle_wire_unknown"),
                TypedExport::failure(ExportStatus::Unknown, "settle_wire_unknown"),
            );
        };
        match reply.status.as_str() {
            "Committed" | "Replay" => {
                let invalid = |result_reason: &'static str| {
                    (
                        SettleResult::Unknown(result_reason),
                        TypedExport::failure(ExportStatus::Unknown, result_reason),
                    )
                };
                let is_committed = reply.status == "Committed";
                if reply.reason.is_some() {
                    return invalid("settle_response_unvalidated");
                }
                let Some(receipt) = parse_settle_facts(&reply.facts) else {
                    return invalid("settle_response_unvalidated");
                };
                let Some(reply_generation) = get_optional_bounded_u64_string(&reply.facts, "obligation_generation") else {
                    return invalid("settle_response_unvalidated");
                };
                let generation_valid = if is_committed {
                    expected_next_generation(generation, reply_generation)
                } else {
                    replay_generation_compatible(generation, reply_generation)
                };
                if receipt.execution_id != original_identity.execution_id
                    || receipt.attempt != original_identity.attempt
                    || receipt.fence != original_identity.original_fence
                    || receipt.outcome != outcome
                    || receipt.outcome_digest != outcome_digest
                    || !valid_digest64(&receipt.ticket_digest)
                    || !valid_digest64(&receipt.outcome_digest)
                    || receipt.receipt_id.is_empty()
                    || receipt.committed_at_ms == 0
                    || receipt.committed_at_ms > i64::MAX as u64
                    || !generation_valid
                {
                    return invalid("settle_response_unvalidated");
                }
                if is_committed {
                    self.obligation_generation_context = reply_generation;
                }
                let facts = TypedFacts::Settle { receipt: receipt.clone(), obligation_generation: reply_generation };
                if is_committed {
                    (
                        SettleResult::Committed(receipt),
                        TypedExport::success(ExportStatus::Committed, facts),
                    )
                } else {
                    (
                        SettleResult::Replay(receipt),
                        TypedExport::success(ExportStatus::Replay, facts),
                    )
                }
            }
            "StaleOwner" => (
                SettleResult::StaleOwner("stale_owner"),
                TypedExport::failure(ExportStatus::StaleOwner, "stale_owner"),
            ),
            "Conflict" => {
                let reason = conflict_reason(reply.reason.as_deref());
                (
                    SettleResult::Conflict(reason),
                    TypedExport::failure(ExportStatus::Conflict, reason),
                )
            }
            "Corrupt" => {
                let reason = corrupt_reason(reply.reason.as_deref());
                (
                    SettleResult::Unknown(reason),
                    TypedExport::failure(ExportStatus::Corrupt, reason),
                )
            }
            _ => (
                SettleResult::Unknown("settle_unknown"),
                TypedExport::failure(ExportStatus::Unknown, "settle_unknown"),
            ),
        }
    }

    pub(crate) fn reconcile_with_export(
        &mut self,
        original_identity: &OriginalIdentity,
        current_auth: &CurrentAuth,
        evidence: &[EvidenceRecord],
    ) -> (ReconcileResult, TypedExport) {
        let request = envelope(OP_RECONCILE, vec![
            ("auth", auth_json(current_auth)),
            ("evidence", JsonValue::Array(evidence.iter().map(EvidenceRecord::canonical_value).collect())),
            ("identity", identity_json(original_identity)),
            ("obligation_generation", JsonValue::Null),
        ]);
        let Ok(reply) = self.typed_call(OP_RECONCILE, request) else {
            return (
                ReconcileResult::Unknown("reconcile_wire_unknown"),
                TypedExport::failure(ExportStatus::Unknown, "reconcile_wire_unknown"),
            );
        };
        match reply.status.as_str() {
            "Adopted" | "Debt" => {
                let invalid = || {
                    (
                        ReconcileResult::Unknown("reconcile_response_unvalidated"),
                        TypedExport::failure(ExportStatus::Unknown, "reconcile_response_unvalidated"),
                    )
                };
                if reply.reason.is_some() {
                    return invalid();
                }
                let Some(reason) = reconcile_reason(get_string(&reply.facts, "reason").as_deref()) else {
                    return invalid();
                };
                let receipt_branch = matches!(reason, "outcome_receipted" | "send_uncertain_adopted_as_debt");
                let expected_keys: &[&str] = if receipt_branch {
                    &["reason", "outcome", "outcome_digest", "_witness"]
                } else {
                    &["reason", "_witness"]
                };
                if !exact_fact_keys(&reply.facts, expected_keys) {
                    return invalid();
                }
                let status_compatible = match reason {
                    "outcome_receipted" => reply.status == "Adopted",
                    "send_uncertain_adopted_as_debt" => reply.status == "Debt",
                    "late_evidence_annotation_only" => reply.status == "Debt",
                    _ => reply.status == "Adopted",
                };
                if !status_compatible {
                    return invalid();
                }
                let Some(witness) = reply.facts.get("_witness") else { return invalid(); };
                if validate_reconcile_witness(witness, original_identity).is_none() {
                    return invalid();
                }
                let (outcome, digest) = if receipt_branch {
                    let Some(outcome_text) = get_string(&reply.facts, "outcome") else { return invalid(); };
                    let Some(outcome) = parse_outcome(&outcome_text) else { return invalid(); };
                    let Some(digest) = get_string(&reply.facts, "outcome_digest") else { return invalid(); };
                    if !valid_digest64(&digest) || !reconcile_digest_matches(witness, outcome, &digest) {
                        return invalid();
                    }
                    (Some(outcome), Some(digest))
                } else {
                    (None, None)
                };
                let facts = TypedFacts::Reconcile { reason, outcome, outcome_digest: digest };
                if reply.status == "Adopted" {
                    (ReconcileResult::Adopted, TypedExport::success(ExportStatus::Adopted, facts))
                } else {
                    (ReconcileResult::Debt(reason), TypedExport::success(ExportStatus::Debt, facts))
                }
            }
            "StaleOwner" => (
                ReconcileResult::StaleOwner("stale_owner"),
                TypedExport::failure(ExportStatus::StaleOwner, "stale_owner"),
            ),
            "Conflict" => {
                let reason = conflict_reason(reply.reason.as_deref());
                (
                    ReconcileResult::Conflict(reason),
                    TypedExport::failure(ExportStatus::Conflict, reason),
                )
            }
            "Corrupt" => {
                let reason = corrupt_reason(reply.reason.as_deref());
                (
                    ReconcileResult::Unknown(reason),
                    TypedExport::failure(ExportStatus::Corrupt, reason),
                )
            }
            _ => (
                ReconcileResult::Unknown("reconcile_unknown"),
                TypedExport::failure(ExportStatus::Unknown, "reconcile_unknown"),
            ),
        }
    }

    pub(crate) fn reread_record_with_export(
        &self,
        execution_id: &str,
        attempt: u32,
    ) -> (Result<Option<ExecutionRecord>, PortError>, TypedExport) {
        let request = envelope(OP_REREAD_RECORD, vec![
            ("attempt", json_integer(u64::from(attempt))),
            ("execution_id", string(execution_id)),
        ]);
        let Ok(reply) = self.typed_call(OP_REREAD_RECORD, request) else {
            return (
                Err(PortError::VisibilityFailure),
                TypedExport::failure(ExportStatus::Unknown, "visibility_failure"),
            );
        };
        match reply.status.as_str() {
            "Missing" if reply.reason.is_none() && reply.facts.is_empty() => (
                Ok(None),
                TypedExport::success(ExportStatus::Missing, TypedFacts::Empty),
            ),
            "Committed" => {
                let corrupt = || {
                    (
                        Err(PortError::CorruptState),
                        TypedExport::failure(ExportStatus::Corrupt, "record_response_unvalidated"),
                    )
                };
                if reply.reason.is_some() {
                    return corrupt();
                }
                if !exact_fact_keys(&reply.facts, &[
                    "execution_id", "attempt", "record", "core_state", "outcome", "outcome_digest", "ticket_digest",
                ]) {
                    return corrupt();
                }
                let Some(record_value) = reply.facts.get("record") else { return corrupt(); };
                let Some(record) = execution_record_from_json(record_value) else { return corrupt(); };
                let Some(core_state) = get_string(&reply.facts, "core_state") else { return corrupt(); };
                let Some(digest) = get_string(&reply.facts, "ticket_digest") else { return corrupt(); };
                let outcome = match reply.facts.get("outcome") {
                    Some(JsonValue::Null) => None,
                    Some(JsonValue::String(value)) => match parse_outcome(value) {
                        Some(outcome) => Some(outcome),
                        None => return corrupt(),
                    },
                    _ => return corrupt(),
                };
                let outcome_digest = match reply.facts.get("outcome_digest") {
                    Some(JsonValue::Null) => None,
                    Some(JsonValue::String(value)) if valid_digest64(value) => Some(value.clone()),
                    _ => return corrupt(),
                };
                if record.execution_id() != execution_id
                    || record.attempt() != attempt
                    || get_string(&reply.facts, "execution_id").as_deref() != Some(execution_id)
                    || !matches!(reply.facts.get("attempt"), Some(JsonValue::Integer(value)) if u32::try_from(i64::from(*value)).ok() == Some(attempt))
                    || digest != record.ticket_digest_hex()
                    || !valid_core_state(&core_state)
                    || outcome.is_some() != outcome_digest.is_some()
                {
                    return corrupt();
                }
                let facts = TypedFacts::RereadRecord {
                    execution_id: execution_id.to_owned(),
                    attempt,
                    record: record.clone(),
                    core_state,
                    outcome,
                    outcome_digest,
                    ticket_digest: digest,
                };
                (Ok(Some(record)), TypedExport::success(ExportStatus::Committed, facts))
            }
            "Corrupt" => {
                let reason = corrupt_reason(reply.reason.as_deref());
                (
                    Err(PortError::CorruptState),
                    TypedExport::failure(ExportStatus::Corrupt, reason),
                )
            }
            _ => (
                Err(PortError::VisibilityFailure),
                TypedExport::failure(ExportStatus::Unknown, "visibility_failure"),
            ),
        }
    }

    pub(crate) fn reread_boundary_with_export(
        &self,
        execution_id: &str,
        attempt: u32,
    ) -> (Result<Option<BoundaryReceipt>, PortError>, TypedExport) {
        let request = envelope(OP_REREAD_BOUNDARY, vec![
            ("attempt", json_integer(u64::from(attempt))),
            ("execution_id", string(execution_id)),
        ]);
        let Ok(reply) = self.typed_call(OP_REREAD_BOUNDARY, request) else {
            return (
                Err(PortError::VisibilityFailure),
                TypedExport::failure(ExportStatus::Unknown, "visibility_failure"),
            );
        };
        match reply.status.as_str() {
            "Missing" if reply.reason.is_none() && reply.facts.is_empty() => (
                Ok(None),
                TypedExport::success(ExportStatus::Missing, TypedFacts::Empty),
            ),
            "Committed" => {
                let corrupt = || {
                    (
                        Err(PortError::CorruptState),
                        TypedExport::failure(ExportStatus::Corrupt, "boundary_reread_response_unvalidated"),
                    )
                };
                if reply.reason.is_some() {
                    return corrupt();
                }
                if !exact_fact_keys(&reply.facts, &[
                    "boundary_id", "execution_id", "attempt", "ticket_digest", "fence",
                    "committed_at_ms", "authorization_expiry_ms", "record", "core_state",
                ]) {
                    return corrupt();
                }
                let Some(receipt) = boundary_receipt_from_facts(&reply.facts) else { return corrupt(); };
                let Some(record_value) = reply.facts.get("record") else { return corrupt(); };
                let Some(record) = execution_record_from_json(record_value) else { return corrupt(); };
                let Some(core_state) = get_string(&reply.facts, "core_state") else { return corrupt(); };
                if receipt.execution_id != execution_id
                    || receipt.attempt != attempt
                    || receipt.boundary_id.is_empty()
                    || !valid_digest64(&receipt.ticket_digest)
                    || receipt.ticket_digest != record.ticket_digest_hex()
                    || receipt.fence != record.original_fence()
                    || record.execution_id() != execution_id
                    || record.attempt() != attempt
                    || positive_bounded_u64(receipt.authorization_expiry_ms).is_none()
                    || receipt.committed_at_ms > receipt.authorization_expiry_ms
                    || !valid_core_state(&core_state)
                    || matches!(core_state.as_str(), "PLANNED" | "CLAIMED")
                    || self.last_boundary_receipt.as_ref().is_some_and(|earlier| {
                        earlier.execution_id == receipt.execution_id && earlier.attempt == receipt.attempt && *earlier != receipt
                    })
                {
                    return corrupt();
                }
                let facts = TypedFacts::RereadBoundary { receipt: receipt.clone(), record, core_state };
                (Ok(Some(receipt)), TypedExport::success(ExportStatus::Committed, facts))
            }
            "Corrupt" => {
                let reason = corrupt_reason(reply.reason.as_deref());
                (
                    Err(PortError::CorruptState),
                    TypedExport::failure(ExportStatus::Corrupt, reason),
                )
            }
            _ => (
                Err(PortError::VisibilityFailure),
                TypedExport::failure(ExportStatus::Unknown, "visibility_failure"),
            ),
        }
    }
}

impl LedgerPort for PgOwnerLedger {
    fn claim(&mut self, record: &ExecutionRecord, current_auth: &CurrentAuth) -> ClaimResult {
        self.claim_with_export(record, current_auth).0
    }

    fn commit_boundary(&mut self, permit: &mut DispatchPermit) -> BoundaryCommitResult {
        self.commit_boundary_with_export(permit).0
    }

    fn revalidate(&mut self, current_auth: &CurrentAuth, record: &ExecutionRecord) -> RevalidateResult {
        self.revalidate_with_export(current_auth, record).0
    }

    fn settle(
        &mut self,
        original_identity: &OriginalIdentity,
        current_auth: &CurrentAuth,
        outcome: ExternalOutcome,
        outcome_digest: &str,
    ) -> SettleResult {
        self.settle_with_export(original_identity, current_auth, outcome, outcome_digest).0
    }

    fn reconcile_original(
        &mut self,
        original_identity: &OriginalIdentity,
        current_auth: &CurrentAuth,
        evidence: &[EvidenceRecord],
    ) -> ReconcileResult {
        self.reconcile_with_export(original_identity, current_auth, evidence).0
    }

    fn reread_record(&self, execution_id: &str, attempt: u32) -> Result<Option<ExecutionRecord>, PortError> {
        self.reread_record_with_export(execution_id, attempt).0
    }

    fn reread_boundary(&self, execution_id: &str, attempt: u32) -> Result<Option<BoundaryReceipt>, PortError> {
        self.reread_boundary_with_export(execution_id, attempt).0
    }
}
