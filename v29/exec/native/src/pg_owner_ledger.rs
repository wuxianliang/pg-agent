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
    ExecutionRecord, ExternalOutcome, OriginalIdentity, RetryPolicy, SettleReceipt,
};

use v25_core::core_custody::{consume_permit, issue_permit};
use crate::pg_ledger::LedgerCall;
use std::cell::RefCell;
use std::sync::atomic::{AtomicU64, Ordering};

pub const OP_CLAIM_CORE: u32 = 20;
pub const OP_BOUNDARY_CORE: u32 = 21;
pub const OP_REVALIDATE: u32 = 22;
pub const OP_SETTLE: u32 = 23;
pub const OP_RECONCILE: u32 = 24;
pub const OP_REREAD_RECORD: u32 = 25;
pub const OP_REREAD_BOUNDARY: u32 = 26;
pub const OP_CLOCK_SAMPLE: u32 = 32;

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
    raw: String,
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
    let raw = String::from_utf8(raw_bytes.to_vec()).map_err(|_| ())?;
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
    Ok(WireReply { status, reason, facts: facts.clone(), raw })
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

/// A `LedgerPort` that owns permit issuance and keeps exactly one outstanding claim.
pub struct PgOwnerLedger {
    callback: LedgerCall,
    outstanding: Option<OutstandingState>,
    last_boundary_lookup: Option<(String, u32, String)>,
    obligation_expected_generation: Option<u64>,
    obligation_generation_context: Option<u64>,
    revalidate_action_limits: Option<(u64, u64)>,
    last_reply: RefCell<String>,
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
            obligation_expected_generation: expected_generation,
            obligation_generation_context: expected_generation,
            revalidate_action_limits: None,
            last_reply: RefCell::new(String::new()),
        }
    }

    pub fn take_last_reply(&self) -> String {
        self.last_reply.borrow().clone()
    }

    pub fn outstanding_obligation_generation(&self) -> Option<u64> {
        self.obligation_generation_context
    }

    pub fn revalidate_action_limits(&self) -> Option<(u64, u64)> {
        self.revalidate_action_limits
    }

    pub(crate) fn note_obligation_generation(&mut self, facts: &JsonObject) {
        if let Some(Some(generation)) = get_optional_u64_string(facts, "obligation_generation") {
            self.obligation_generation_context = Some(generation);
        }
    }

    fn typed_call(&self, op: u32, request: String) -> Result<WireReply, ()> {
        let reply = call(self.callback, op, &request);
        if let Ok(parsed) = &reply {
            *self.last_reply.borrow_mut() = parsed.raw.clone();
        } else {
            self.last_reply.borrow_mut().clear();
        }
        reply
    }
}

impl LedgerPort for PgOwnerLedger {
    fn claim(&mut self, record: &ExecutionRecord, current_auth: &CurrentAuth) -> ClaimResult {
        self.last_reply.borrow_mut().clear();
        if self.outstanding.is_some() {
            return ClaimResult::Invalid("outstanding_claim");
        }
        let request = envelope(OP_CLAIM_CORE, vec![
            ("auth", auth_json(current_auth)),
            ("expected_obligation_generation", optional_integer_string(self.obligation_expected_generation)),
            ("obligation_required", JsonValue::Bool(self.obligation_expected_generation.is_some())),
            ("record", record.canonical_value()),
            ("ticket_digest", string(&record.ticket_digest_hex())),
        ]);
        let Ok(reply) = self.typed_call(OP_CLAIM_CORE, request) else {
            return ClaimResult::Unknown("claim_wire_unknown");
        };
        match reply.status.as_str() {
            "Committed" => {
                if !exact_fact_keys(&reply.facts, &[
                    "execution_id", "attempt", "ticket_digest", "fence",
                    "authorization_expiry_ms", "obligation_generation",
                ]) {
                    return ClaimResult::Unknown("claim_response_unvalidated");
                }
                let Some(execution_id) = get_string(&reply.facts, "execution_id") else {
                    return ClaimResult::Unknown("claim_response_unvalidated");
                };
                let Some(digest) = get_string(&reply.facts, "ticket_digest") else {
                    return ClaimResult::Unknown("claim_response_unvalidated");
                };
                let Some(fence) = get_string(&reply.facts, "fence") else {
                    return ClaimResult::Unknown("claim_response_unvalidated");
                };
                let Some(expiry) = get_u64_string(&reply.facts, "authorization_expiry_ms") else {
                    return ClaimResult::Unknown("claim_response_unvalidated");
                };
                let attempt = match reply.facts.get("attempt") {
                    Some(JsonValue::Integer(value)) => u32::try_from(i64::from(*value)).ok(),
                    _ => None,
                };
                let obligation_generation = match get_optional_u64_string(&reply.facts, "obligation_generation") {
                    Some(value) => value,
                    None => return ClaimResult::Unknown("claim_response_unvalidated"),
                };
                if execution_id != record.execution_id()
                    || digest != record.ticket_digest_hex()
                    || fence != current_auth.current_fence
                    || attempt != Some(record.attempt())
                    || expiry == 0
                {
                    return ClaimResult::Unknown("claim_response_unvalidated");
                }
                self.note_obligation_generation(&reply.facts);
                let permit_number = PERMIT_COUNTER.fetch_add(1, Ordering::Relaxed);
                let permit_id = format!("v29-local-permit-{permit_number}");
                let permit = issue_permit(record.ticket_digest(), &fence, expiry, &permit_id);
                self.outstanding = Some(OutstandingState::FirstWrite(OutstandingClaim {
                    execution_id: record.execution_id().to_owned(),
                    attempt: record.attempt(),
                    ticket_digest: record.ticket_digest_hex(),
                    owner: current_auth.owner.clone(),
                    fence,
                    authorization_expiry_ms: expiry,
                    permit_id,
                    obligation_generation,
                }));
                ClaimResult::Claimed(permit)
            }
            "Invalid" => ClaimResult::Invalid(invalid_reason(reply.reason.as_deref())),
            "Conflict" => ClaimResult::Invalid(conflict_reason(reply.reason.as_deref())),
            _ => ClaimResult::Unknown("claim_unknown"),
        }
    }

    fn commit_boundary(&mut self, permit: &mut DispatchPermit) -> BoundaryCommitResult {
        self.last_reply.borrow_mut().clear();
        let digest = permit.execution_record_digest().to_hex();
        let matching = self.outstanding.as_ref().is_some_and(|state| {
            let claim = state.claim();
            claim.ticket_digest == digest
                && claim.fence == permit.captured_fence()
                && claim.authorization_expiry_ms == permit.authorization_expiry_ms()
                && claim.permit_id == permit.permit_id()
        });
        if self.outstanding.is_some() && !matching {
            return BoundaryCommitResult::Conflict("permit_binding_mismatch");
        }
        let first_write = matching && self.outstanding.as_ref().is_some_and(OutstandingState::first_write);
        let (execution_id, attempt, owner, generation) = if matching {
            let claim = self.outstanding.as_ref().expect("matching checked").claim();
            (claim.execution_id.clone(), claim.attempt, claim.owner.clone(), claim.obligation_generation)
        } else if let Some((execution_id, attempt, known_digest)) = &self.last_boundary_lookup {
            if known_digest != &digest {
                return BoundaryCommitResult::Conflict("missing_outstanding_authority");
            }
            // A genuine Rust-held permit may perform a read-only replay lookup after
            // recovery; it cannot write a first boundary without outstanding authority.
            (execution_id.clone(), *attempt, String::new(), None)
        } else {
            return BoundaryCommitResult::Conflict("missing_outstanding_authority");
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
            return BoundaryCommitResult::Unknown("boundary_wire_unknown");
        };
        match reply.status.as_str() {
            "Committed" | "Replay" => {
                if reply.status == "Committed" && !first_write {
                    return BoundaryCommitResult::Unknown("recovery_lane_write_reported");
                }
                let Some(receipt) = parse_boundary_facts(&reply.facts) else {
                    return BoundaryCommitResult::Unknown("boundary_response_unvalidated");
                };
                if receipt.execution_id != execution_id
                    || receipt.attempt != attempt
                    || receipt.ticket_digest != digest
                    || receipt.fence != permit.captured_fence()
                    || receipt.authorization_expiry_ms != permit.authorization_expiry_ms()
                    || receipt.committed_at_ms > receipt.authorization_expiry_ms
                    || receipt.boundary_id.is_empty()
                {
                    return BoundaryCommitResult::Unknown("boundary_response_unvalidated");
                }
                self.note_obligation_generation(&reply.facts);
                let previous = consume_permit(permit, &receipt.boundary_id);
                if reply.status == "Committed" && previous.is_some() {
                    return BoundaryCommitResult::Unknown("permit_consumption_inconsistent");
                }
                if let Some(original) = previous {
                    if original != receipt.boundary_id {
                        return BoundaryCommitResult::Unknown("permit_consumption_inconsistent");
                    }
                }
                self.last_boundary_lookup = Some((execution_id.clone(), attempt, digest.clone()));
                self.outstanding = None;
                if reply.status == "Replay" {
                    BoundaryCommitResult::Replay(receipt)
                } else {
                    BoundaryCommitResult::Committed(receipt)
                }
            }
            "Conflict" => {
                let reason = conflict_reason(reply.reason.as_deref());
                if first_write && reason == "boundary_in_progress" {
                    self.outstanding = original_state;
                }
                BoundaryCommitResult::Conflict(reason)
            }
            _ => BoundaryCommitResult::Unknown("boundary_unknown"),
        }
    }

    fn revalidate(&mut self, current_auth: &CurrentAuth, record: &ExecutionRecord) -> RevalidateResult {
        self.last_reply.borrow_mut().clear();
        let generation = self.obligation_generation_context;
        let request = envelope(OP_REVALIDATE, vec![
            ("advance_executing", JsonValue::Bool(generation.is_some())),
            ("auth", auth_json(current_auth)),
            ("obligation_generation", optional_integer_string(generation)),
            ("record", record.canonical_value()),
        ]);
        let Ok(reply) = self.typed_call(OP_REVALIDATE, request) else {
            return RevalidateResult::Unknown("revalidate_wire_unknown");
        };
        match reply.status.as_str() {
            "Valid" => {
                if !exact_fact_keys(&reply.facts, &["authorization_expiry_ms", "max_action_deadline_ms", "cleanup_margin_ms", "obligation_generation"]) {
                    return RevalidateResult::Unknown("revalidate_response_unvalidated");
                }
                let Some(expiry) = get_u64_string(&reply.facts, "authorization_expiry_ms") else {
                    return RevalidateResult::Unknown("revalidate_response_unvalidated");
                };
                let Some(max_action) = get_u64_string(&reply.facts, "max_action_deadline_ms") else {
                    return RevalidateResult::Unknown("revalidate_response_unvalidated");
                };
                let Some(cleanup_margin) = get_u64_string(&reply.facts, "cleanup_margin_ms") else {
                    return RevalidateResult::Unknown("revalidate_response_unvalidated");
                };
                self.revalidate_action_limits = Some((max_action, cleanup_margin));
                self.note_obligation_generation(&reply.facts);
                RevalidateResult::Valid {
                    lease_observation: current_auth.lease.clone(),
                    authorization_expiry_ms: expiry,
                }
            }
            "Invalid" => RevalidateResult::Invalid(invalid_reason(reply.reason.as_deref())),
            _ => RevalidateResult::Unknown("revalidate_unknown"),
        }
    }

    fn settle(
        &mut self,
        original_identity: &OriginalIdentity,
        current_auth: &CurrentAuth,
        outcome: ExternalOutcome,
        outcome_digest: &str,
    ) -> SettleResult {
        self.last_reply.borrow_mut().clear();
        let request = envelope(OP_SETTLE, vec![
            ("auth", auth_json(current_auth)),
            ("identity", identity_json(original_identity)),
            ("obligation_generation", optional_integer_string(self.obligation_generation_context)),
            ("outcome", string(outcome.as_str())),
            ("outcome_digest", string(outcome_digest)),
        ]);
        let Ok(reply) = self.typed_call(OP_SETTLE, request) else {
            return SettleResult::Unknown("settle_wire_unknown");
        };
        match reply.status.as_str() {
            "Committed" | "Replay" => {
                let Some(receipt) = parse_settle_facts(&reply.facts) else {
                    return SettleResult::Unknown("settle_response_unvalidated");
                };
                self.note_obligation_generation(&reply.facts);
                if receipt.execution_id != original_identity.execution_id
                    || receipt.attempt != original_identity.attempt
                    || receipt.outcome != outcome
                    || receipt.outcome_digest != outcome_digest
                {
                    return SettleResult::Unknown("settle_response_unvalidated");
                }
                if reply.status == "Replay" { SettleResult::Replay(receipt) } else { SettleResult::Committed(receipt) }
            }
            "StaleOwner" => SettleResult::StaleOwner("stale_owner"),
            "Conflict" => SettleResult::Conflict(conflict_reason(reply.reason.as_deref())),
            _ => SettleResult::Unknown("settle_unknown"),
        }
    }

    fn reconcile_original(
        &mut self,
        original_identity: &OriginalIdentity,
        current_auth: &CurrentAuth,
        evidence: &[EvidenceRecord],
    ) -> ReconcileResult {
        self.last_reply.borrow_mut().clear();
        let request = envelope(OP_RECONCILE, vec![
            ("auth", auth_json(current_auth)),
            ("evidence", JsonValue::Array(evidence.iter().map(EvidenceRecord::canonical_value).collect())),
            ("identity", identity_json(original_identity)),
            ("obligation_generation", JsonValue::Null),
        ]);
        let Ok(reply) = self.typed_call(OP_RECONCILE, request) else {
            return ReconcileResult::Unknown("reconcile_wire_unknown");
        };
        match reply.status.as_str() {
            "Adopted" => ReconcileResult::Adopted,
            "Debt" => ReconcileResult::Debt(match get_string(&reply.facts, "reason").as_deref() {
                Some("late_evidence_annotation_only") => "late_evidence_annotation_only",
                Some("send_uncertain_adopted_as_debt") => "send_uncertain_adopted_as_debt",
                _ => "residual_debt",
            }),
            "StaleOwner" => ReconcileResult::StaleOwner("stale_owner"),
            "Conflict" => ReconcileResult::Conflict(conflict_reason(reply.reason.as_deref())),
            _ => ReconcileResult::Unknown("reconcile_unknown"),
        }
    }

    fn reread_record(&self, execution_id: &str, attempt: u32) -> Result<Option<ExecutionRecord>, PortError> {
        self.last_reply.borrow_mut().clear();
        let request = envelope(OP_REREAD_RECORD, vec![
            ("attempt", json_integer(u64::from(attempt))),
            ("execution_id", string(execution_id)),
        ]);
        let Ok(reply) = self.typed_call(OP_REREAD_RECORD, request) else {
            return Err(PortError::VisibilityFailure);
        };
        match reply.status.as_str() {
            "Missing" => Ok(None),
            "Committed" => {
                let Some(record_value) = reply.facts.get("record") else { return Err(PortError::CorruptState) };
                let Some(record) = execution_record_from_json(record_value) else { return Err(PortError::CorruptState) };
                if record.execution_id() != execution_id || record.attempt() != attempt {
                    return Err(PortError::CorruptState);
                }
                if get_string(&reply.facts, "ticket_digest").as_deref() != Some(record.ticket_digest_hex().as_str()) {
                    return Err(PortError::CorruptState);
                }
                Ok(Some(record))
            }
            "Corrupt" => Err(PortError::CorruptState),
            _ => Err(PortError::VisibilityFailure),
        }
    }

    fn reread_boundary(&self, execution_id: &str, attempt: u32) -> Result<Option<BoundaryReceipt>, PortError> {
        self.last_reply.borrow_mut().clear();
        let request = envelope(OP_REREAD_BOUNDARY, vec![
            ("attempt", json_integer(u64::from(attempt))),
            ("execution_id", string(execution_id)),
        ]);
        let Ok(reply) = self.typed_call(OP_REREAD_BOUNDARY, request) else {
            return Err(PortError::VisibilityFailure);
        };
        match reply.status.as_str() {
            "Missing" => Ok(None),
            "Committed" => {
                let Some(receipt) = boundary_receipt_from_facts(&reply.facts) else { return Err(PortError::CorruptState) };
                if receipt.execution_id != execution_id || receipt.attempt != attempt || receipt.boundary_id.is_empty() {
                    return Err(PortError::CorruptState);
                }
                Ok(Some(receipt))
            }
            _ => Err(PortError::VisibilityFailure),
        }
    }
}
