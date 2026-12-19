//! Core V25 identity, permit, outcome, failover, and evidence types.
//!
//! `ExecutionRecord` is durable and reconstructable. `DispatchPermit` is the
//! opposite: it is not `Clone`, not serializable, and cannot be constructed
//! outside this crate. The fake ledger may issue and consume it, but durable
//! recovery paths only ever reread execution records and receipts.

use crate::digest::{Sha256Digest, outcome_digest, ticket_digest};
use crate::strict_json::{JsonObject, JsonValue, SafeInteger};
use std::error::Error;
use std::fmt;

pub const RETRY_POLICY_SCHEMA_V1: &str = "v25-retry-policy-v1";
pub const EVIDENCE_SCHEMA_V2: &str = "v25-evidence-record-v2";

fn integer(value: u64) -> JsonValue {
    let signed = i64::try_from(value).expect("test/core integer does not fit i64");
    JsonValue::Integer(
        SafeInteger::new(signed).expect("core timestamps/counters must be safe integers"),
    )
}

fn signed_integer(value: i64) -> JsonValue {
    JsonValue::Integer(SafeInteger::new(value).expect("core integer must be safe"))
}

fn string(value: &str) -> JsonValue {
    JsonValue::String(value.to_owned())
}

fn optional_string(value: Option<&str>) -> JsonValue {
    value.map_or(JsonValue::Null, string)
}

fn object(entries: Vec<(&str, JsonValue)>) -> JsonValue {
    JsonValue::Object(
        entries
            .into_iter()
            .map(|(key, value)| (key.to_owned(), value))
            .collect::<JsonObject>(),
    )
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum TypeValidationError {
    EmptyIdentityField,
    InvalidAttempt,
    InvalidHexDigest,
    InvalidRetryPolicy,
    BudgetMustBeObject,
    DeadlineMustBeObject,
    AuthorizationExpiryMissing,
}

impl fmt::Display for TypeValidationError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(match self {
            Self::EmptyIdentityField => "identity fields must be non-empty",
            Self::InvalidAttempt => "attempt must be at least 1",
            Self::InvalidHexDigest => "digest must be lowercase hex64",
            Self::InvalidRetryPolicy => "retry policy must be the approved v1 closed declaration",
            Self::BudgetMustBeObject => "budget must be a strict JSON object",
            Self::DeadlineMustBeObject => "deadline must be a strict JSON object",
            Self::AuthorizationExpiryMissing => "authorization expiry is required",
        })
    }
}

impl Error for TypeValidationError {}

fn require_non_empty(value: &str) -> Result<(), TypeValidationError> {
    if value.is_empty() {
        Err(TypeValidationError::EmptyIdentityField)
    } else {
        Ok(())
    }
}

fn require_digest(value: &str) -> Result<(), TypeValidationError> {
    Sha256Digest::from_hex(value).map_err(|_| TypeValidationError::InvalidHexDigest)?;
    Ok(())
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ArtifactMode {
    Script,
    Executable,
}

impl ArtifactMode {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Script => "script",
            Self::Executable => "executable",
        }
    }
}

/// Artifact identity approved for the execution. E1 treats the process-level
/// descriptor bytes as opaque; the digest binding is nevertheless part of the
/// immutable execution identity.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ArtifactRef {
    artifact_digest: String,
    artifact_mode: ArtifactMode,
    runtime_digest: String,
    approval_id: String,
    descriptor_digest: String,
}

impl ArtifactRef {
    pub fn new(
        artifact_digest: impl Into<String>,
        artifact_mode: ArtifactMode,
        runtime_digest: impl Into<String>,
        approval_id: impl Into<String>,
        descriptor_digest: impl Into<String>,
    ) -> Result<Self, TypeValidationError> {
        let this = Self {
            artifact_digest: artifact_digest.into(),
            artifact_mode,
            runtime_digest: runtime_digest.into(),
            approval_id: approval_id.into(),
            descriptor_digest: descriptor_digest.into(),
        };
        require_digest(&this.artifact_digest)?;
        require_digest(&this.runtime_digest)?;
        require_digest(&this.descriptor_digest)?;
        require_non_empty(&this.approval_id)?;
        Ok(this)
    }

    pub fn artifact_digest(&self) -> &str {
        &self.artifact_digest
    }

    pub fn runtime_digest(&self) -> &str {
        &self.runtime_digest
    }

    pub fn descriptor_digest(&self) -> &str {
        &self.descriptor_digest
    }

    pub fn approval_id(&self) -> &str {
        &self.approval_id
    }

    pub fn artifact_mode(&self) -> ArtifactMode {
        self.artifact_mode
    }

    pub fn canonical_value(&self) -> JsonValue {
        object(vec![
            ("approval_id", string(&self.approval_id)),
            ("artifact_digest", string(&self.artifact_digest)),
            ("artifact_mode", string(self.artifact_mode.as_str())),
            ("descriptor_digest", string(&self.descriptor_digest)),
            ("runtime_digest", string(&self.runtime_digest)),
        ])
    }
}

/// Versioned retry declaration approved outside the owner. E1 permits only
/// the closed v1 declaration: no automatic retry; a new physical attempt needs
/// a new policy commit.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct RetryPolicy {
    schema_version: String,
    automatic_retry: String,
    new_attempt: String,
}

impl RetryPolicy {
    pub fn v1() -> Self {
        Self {
            schema_version: RETRY_POLICY_SCHEMA_V1.to_owned(),
            automatic_retry: "forbidden".to_owned(),
            new_attempt: "requires_new_policy_commit".to_owned(),
        }
    }

    pub fn new(
        schema_version: impl Into<String>,
        automatic_retry: impl Into<String>,
        new_attempt: impl Into<String>,
    ) -> Result<Self, TypeValidationError> {
        let this = Self {
            schema_version: schema_version.into(),
            automatic_retry: automatic_retry.into(),
            new_attempt: new_attempt.into(),
        };
        if this.schema_version != RETRY_POLICY_SCHEMA_V1
            || this.automatic_retry != "forbidden"
            || this.new_attempt != "requires_new_policy_commit"
        {
            return Err(TypeValidationError::InvalidRetryPolicy);
        }
        Ok(this)
    }

    pub fn canonical_value(&self) -> JsonValue {
        object(vec![
            ("automatic_retry", string(&self.automatic_retry)),
            ("new_attempt", string(&self.new_attempt)),
            ("schema_version", string(&self.schema_version)),
        ])
    }
}

/// Durable execution identity. `budget` and `deadline` are strict JSON objects
/// supplied by the approved composition layer; E1 preserves them byte-for-byte
/// in canonical identity form but does not invent budget semantics not fixed by
/// the design.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ExecutionRecord {
    execution_id: String,
    attempt: u32,
    idempotency_key: String,
    original_fence: String,
    original_owner: String,
    artifact_ref: ArtifactRef,
    input_bytes_sha256: String,
    budget: JsonValue,
    deadline: JsonValue,
    retry_policy: RetryPolicy,
}

impl ExecutionRecord {
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        execution_id: impl Into<String>,
        attempt: u32,
        idempotency_key: impl Into<String>,
        original_fence: impl Into<String>,
        original_owner: impl Into<String>,
        artifact_ref: ArtifactRef,
        input_bytes_sha256: impl Into<String>,
        budget: JsonValue,
        deadline: JsonValue,
        retry_policy: RetryPolicy,
    ) -> Result<Self, TypeValidationError> {
        let this = Self {
            execution_id: execution_id.into(),
            attempt,
            idempotency_key: idempotency_key.into(),
            original_fence: original_fence.into(),
            original_owner: original_owner.into(),
            artifact_ref,
            input_bytes_sha256: input_bytes_sha256.into(),
            budget,
            deadline,
            retry_policy,
        };
        require_non_empty(&this.execution_id)?;
        require_non_empty(&this.idempotency_key)?;
        require_non_empty(&this.original_fence)?;
        require_non_empty(&this.original_owner)?;
        require_digest(&this.input_bytes_sha256)?;
        if this.attempt == 0 {
            return Err(TypeValidationError::InvalidAttempt);
        }
        if !matches!(this.budget, JsonValue::Object(_)) {
            return Err(TypeValidationError::BudgetMustBeObject);
        }
        if !matches!(this.deadline, JsonValue::Object(_)) {
            return Err(TypeValidationError::DeadlineMustBeObject);
        }
        Ok(this)
    }

    pub fn execution_id(&self) -> &str {
        &self.execution_id
    }

    pub fn attempt(&self) -> u32 {
        self.attempt
    }

    pub fn idempotency_key(&self) -> &str {
        &self.idempotency_key
    }

    pub fn original_fence(&self) -> &str {
        &self.original_fence
    }

    pub fn original_owner(&self) -> &str {
        &self.original_owner
    }

    pub fn artifact_ref(&self) -> &ArtifactRef {
        &self.artifact_ref
    }

    pub fn input_bytes_sha256(&self) -> &str {
        &self.input_bytes_sha256
    }

    pub fn retry_policy(&self) -> &RetryPolicy {
        &self.retry_policy
    }

    pub fn budget(&self) -> &JsonValue {
        &self.budget
    }

    pub fn deadline(&self) -> &JsonValue {
        &self.deadline
    }

    pub fn original_identity(&self) -> OriginalIdentity {
        OriginalIdentity {
            execution_id: self.execution_id.clone(),
            attempt: self.attempt,
            original_fence: self.original_fence.clone(),
            idempotency_key: self.idempotency_key.clone(),
        }
    }

    /// Canonical execution identity bytes. There is intentionally no
    /// `ticket_digest` key; the digest is always a ledger-derived value.
    pub fn canonical_value(&self) -> JsonValue {
        object(vec![
            ("artifact_ref", self.artifact_ref.canonical_value()),
            ("attempt", integer(u64::from(self.attempt))),
            ("budget", self.budget.clone()),
            ("deadline", self.deadline.clone()),
            ("execution_id", string(&self.execution_id)),
            ("idempotency_key", string(&self.idempotency_key)),
            ("input_bytes_sha256", string(&self.input_bytes_sha256)),
            ("original_fence", string(&self.original_fence)),
            ("original_owner", string(&self.original_owner)),
            ("retry_policy", self.retry_policy.canonical_value()),
        ])
    }

    pub fn canonical_bytes(&self) -> Vec<u8> {
        self.canonical_value().canonical_bytes()
    }

    pub fn ticket_digest(&self) -> Sha256Digest {
        ticket_digest(&self.canonical_bytes())
    }

    pub fn ticket_digest_hex(&self) -> String {
        self.ticket_digest().to_hex()
    }
}

/// Original identity input to reconciliation. It is never rewritten by a
/// successor's current fence.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct OriginalIdentity {
    pub execution_id: String,
    pub attempt: u32,
    pub original_fence: String,
    pub idempotency_key: String,
}

/// Conservative ledger time sample captured inside the idle guard.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct LedgerTimeSample {
    pub ledger_time_upper_bound_ms: u64,
    pub captured_at_mono_ms: u64,
    pub rtt_upper_bound_ms: Option<u64>,
    pub valid_until_mono_ms: u64,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct LeaseObservation {
    pub lease_until_ms: u64,
    pub sample: LedgerTimeSample,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum ObservationField<T> {
    Value(T),
    NotApplicable,
    Unknown,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum CleanupMetadata {
    VerifiedClean,
    Failed,
    Unproven,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ExecutionObservationMetadata {
    pub exit_code: ObservationField<i64>,
    pub signal: ObservationField<String>,
    pub timed_out: ObservationField<bool>,
    pub stderr_truncated: ObservationField<bool>,
    pub cleanup_status: ObservationField<CleanupMetadata>,
    pub manual_debt: ObservationField<bool>,
    pub residual_debt: ObservationField<Option<String>>,
}

impl ExecutionObservationMetadata {
    pub const fn not_applicable() -> Self {
        Self {
            exit_code: ObservationField::NotApplicable,
            signal: ObservationField::NotApplicable,
            timed_out: ObservationField::NotApplicable,
            stderr_truncated: ObservationField::NotApplicable,
            cleanup_status: ObservationField::NotApplicable,
            manual_debt: ObservationField::NotApplicable,
            residual_debt: ObservationField::NotApplicable,
        }
    }
}

/// Current owner authorization. This is deliberately separate from
/// `OriginalIdentity`; a successor can reconcile but cannot redispatch the
/// original physical attempt.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct CurrentAuth {
    pub owner: String,
    pub current_fence: String,
    pub lease: LeaseObservation,
}

/// Temporary single-use dispatch permit. No `Clone`, no serde, no public
/// constructor. Mutation of `consumed_boundary_id` is crate-internal and is
/// what lets a repeated in-process presentation return the original replay
/// rather than creating a second boundary.
pub struct DispatchPermit {
    execution_record_digest: Sha256Digest,
    captured_fence: String,
    authorization_expiry_ms: u64,
    consumed_boundary_id: Option<String>,
    permit_id: String,
}

impl fmt::Debug for DispatchPermit {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter
            .debug_struct("DispatchPermit")
            .field("execution_record_digest", &self.execution_record_digest)
            .field("captured_fence", &self.captured_fence)
            .field("authorization_expiry_ms", &self.authorization_expiry_ms)
            .field("consumed_boundary_id", &self.consumed_boundary_id)
            .field("permit_id", &self.permit_id)
            .finish()
    }
}

impl DispatchPermit {
    pub(crate) fn new(
        execution_record_digest: Sha256Digest,
        captured_fence: impl Into<String>,
        authorization_expiry_ms: u64,
        permit_id: impl Into<String>,
    ) -> Self {
        Self {
            execution_record_digest,
            captured_fence: captured_fence.into(),
            authorization_expiry_ms,
            consumed_boundary_id: None,
            permit_id: permit_id.into(),
        }
    }

    pub fn execution_record_digest(&self) -> Sha256Digest {
        self.execution_record_digest
    }

    pub fn captured_fence(&self) -> &str {
        &self.captured_fence
    }

    pub fn authorization_expiry_ms(&self) -> u64 {
        self.authorization_expiry_ms
    }

    pub fn consumed_boundary_id(&self) -> Option<&str> {
        self.consumed_boundary_id.as_deref()
    }

    pub fn permit_id(&self) -> &str {
        &self.permit_id
    }

    pub(crate) fn mark_consumed(&mut self, boundary_id: impl Into<String>) {
        self.consumed_boundary_id = Some(boundary_id.into());
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct BoundaryReceipt {
    pub boundary_id: String,
    pub execution_id: String,
    pub attempt: u32,
    pub ticket_digest: String,
    pub fence: String,
    pub committed_at_ms: u64,
    pub authorization_expiry_ms: u64,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct SettleReceipt {
    pub receipt_id: String,
    pub execution_id: String,
    pub attempt: u32,
    pub ticket_digest: String,
    pub outcome: ExternalOutcome,
    pub outcome_digest: String,
    pub fence: String,
    pub committed_at_ms: u64,
}

/// Closed external outcome set. `manual_debt` and `residual_debt` are
/// orthogonal annotations in `OutcomeRecord`, never extra outcomes.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum ExternalOutcome {
    KnownNotSent,
    RespondedOk,
    RespondedError,
    SendUncertain,
}

impl ExternalOutcome {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::KnownNotSent => "known_not_sent",
            Self::RespondedOk => "responded_ok",
            Self::RespondedError => "responded_error",
            Self::SendUncertain => "send_uncertain",
        }
    }

    pub const fn settlement_class(self) -> &'static str {
        match self {
            Self::KnownNotSent => "not_sent",
            Self::RespondedOk => "responded_ok",
            Self::RespondedError => "responded_error",
            Self::SendUncertain => "unknown_debt",
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct OutcomeRecord {
    pub outcome: ExternalOutcome,
    pub manual_debt: bool,
    pub residual_debt: bool,
    pub response_digest: Option<String>,
}

impl OutcomeRecord {
    pub fn new(outcome: ExternalOutcome) -> Self {
        Self::with_facts(outcome, None, false, false)
    }

    pub fn with_facts(
        outcome: ExternalOutcome,
        response_digest: Option<String>,
        manual_debt: bool,
        residual_debt: bool,
    ) -> Self {
        Self {
            outcome,
            manual_debt,
            residual_debt,
            response_digest,
        }
    }

    pub fn canonical_value(&self) -> JsonValue {
        object(vec![
            ("manual_debt", JsonValue::Bool(self.manual_debt)),
            ("outcome", string(self.outcome.as_str())),
            ("residual_debt", JsonValue::Bool(self.residual_debt)),
            (
                "response_digest",
                optional_string(self.response_digest.as_deref()),
            ),
            ("schema_version", string("v25-outcome-record-v1")),
        ])
    }

    pub fn canonical_bytes(&self) -> Vec<u8> {
        self.canonical_value().canonical_bytes()
    }

    pub fn digest(&self) -> Sha256Digest {
        outcome_digest(&self.canonical_bytes())
    }

    pub fn digest_hex(&self) -> String {
        self.digest().to_hex()
    }
}

/// Durable owner incarnation input to ordered failover. `admit_after` is
/// conservative ledger time and must account for the previous fence's maximum
/// authorization expiry plus cleanup margin.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct OwnerIncarnation {
    pub owner: String,
    pub fence: String,
    pub activated_at_ms: u64,
    pub admit_after_ms: u64,
    pub max_action_deadline_ms: u64,
    pub cleanup_margin_ms: u64,
    pub termination_evidence: Option<String>,
}

/// Logical evidence record. Evidence is audit/observational input, never a
/// replacement for the ledger outcome.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct EvidenceRecord {
    pub execution_id: String,
    pub attempt: u32,
    pub idempotency_key: String,
    pub original_fence: String,
    pub current_fence: String,
    pub ticket_digest: String,
    pub boundary_id: String,
    pub observation: String,
    pub response_digest: Option<String>,
    pub wire_sha256: String,
    pub monotonic_ms: u64,
    pub ledger_time_lower_bound_ms: Option<u64>,
    pub ledger_time_upper_bound_ms: u64,
    pub exit_code: Option<i64>,
    pub signal: Option<String>,
    pub timed_out: Option<bool>,
    pub stderr_truncated: Option<bool>,
    pub cleanup_status: String,
    pub manual_debt: bool,
    pub residual_debt: Option<String>,
    pub artifact_digest: String,
    pub runtime_digest: String,
}

impl EvidenceRecord {
    pub fn canonical_value(&self) -> JsonValue {
        let mut interval = JsonObject::new();
        interval.insert(
            "lower_bound_ms".to_owned(),
            self.ledger_time_lower_bound_ms
                .map_or(JsonValue::Null, integer),
        );
        interval.insert(
            "upper_bound_ms".to_owned(),
            integer(self.ledger_time_upper_bound_ms),
        );
        object(vec![
            ("artifact_digest", string(&self.artifact_digest)),
            ("attempt", integer(u64::from(self.attempt))),
            ("boundary_id", string(&self.boundary_id)),
            ("cleanup_status", string(&self.cleanup_status)),
            ("current_fence", string(&self.current_fence)),
            ("execution_id", string(&self.execution_id)),
            (
                "exit_code",
                self.exit_code.map_or(JsonValue::Null, signed_integer),
            ),
            ("idempotency_key", string(&self.idempotency_key)),
            ("ledger_time_interval", JsonValue::Object(interval)),
            ("manual_debt", JsonValue::Bool(self.manual_debt)),
            ("monotonic_ms", integer(self.monotonic_ms)),
            ("observation", string(&self.observation)),
            ("original_fence", string(&self.original_fence)),
            (
                "residual_debt",
                optional_string(self.residual_debt.as_deref()),
            ),
            (
                "response_digest",
                optional_string(self.response_digest.as_deref()),
            ),
            ("runtime_digest", string(&self.runtime_digest)),
            ("schema_version", string(EVIDENCE_SCHEMA_V2)),
            (
                "stderr_truncated",
                self.stderr_truncated
                    .map_or(JsonValue::Null, JsonValue::Bool),
            ),
            ("signal", optional_string(self.signal.as_deref())),
            ("ticket_digest", string(&self.ticket_digest)),
            (
                "timed_out",
                self.timed_out.map_or(JsonValue::Null, JsonValue::Bool),
            ),
            ("wire_sha256", string(&self.wire_sha256)),
        ])
    }

    pub fn canonical_bytes(&self) -> Vec<u8> {
        self.canonical_value().canonical_bytes()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::digest::{input_bytes_sha256_hex, sha256_hex};

    fn digest_text(byte: u8) -> String {
        sha256_hex(&[byte])
    }

    pub(crate) fn sample_record() -> ExecutionRecord {
        let artifact = ArtifactRef::new(
            digest_text(b'a'),
            ArtifactMode::Script,
            digest_text(b'r'),
            "approval-test",
            digest_text(b'd'),
        )
        .unwrap();
        ExecutionRecord::new(
            "execution-test",
            1,
            "idempotency-test",
            "fence-a",
            "owner-a",
            artifact,
            input_bytes_sha256_hex(b"{\"input\":null}\n"),
            object(vec![("max_units", integer(1))]),
            object(vec![("lease_until_ms", integer(10_000))]),
            RetryPolicy::v1(),
        )
        .unwrap()
    }

    #[test]
    fn types_execution_record_canonical_identity_excludes_ticket_digest() {
        let record = sample_record();
        let canonical = record.canonical_bytes();
        let text = String::from_utf8(canonical.clone()).unwrap();
        assert!(!text.contains("ticket_digest"));
        assert!(text.contains("\"execution_id\":\"execution-test\""));
        assert_eq!(record.ticket_digest(), ticket_digest(&canonical));
    }

    #[test]
    fn types_execution_record_identity_is_sensitive_to_immutable_fields() {
        let first = sample_record();
        let mut second = sample_record();
        second.execution_id = "execution-other".to_owned();
        assert_ne!(first.canonical_bytes(), second.canonical_bytes());
        assert_ne!(first.ticket_digest(), second.ticket_digest());
    }

    #[test]
    fn types_retry_policy_is_closed_v1_declaration() {
        assert!(
            RetryPolicy::new(
                RETRY_POLICY_SCHEMA_V1,
                "forbidden",
                "requires_new_policy_commit"
            )
            .is_ok()
        );
        assert_eq!(
            RetryPolicy::new(
                RETRY_POLICY_SCHEMA_V1,
                "automatic",
                "requires_new_policy_commit"
            ),
            Err(TypeValidationError::InvalidRetryPolicy)
        );
    }

    #[test]
    fn types_permit_is_single_use_logical_handle() {
        let record = sample_record();
        let mut permit = DispatchPermit::new(
            record.ticket_digest(),
            record.original_fence(),
            1_000,
            "permit-test",
        );
        assert_eq!(permit.consumed_boundary_id(), None);
        permit.mark_consumed("boundary-test");
        assert_eq!(permit.consumed_boundary_id(), Some("boundary-test"));
    }

    #[test]
    fn types_outcome_digest_uses_closed_outcome_strings() {
        let mut outcome = OutcomeRecord::new(ExternalOutcome::RespondedOk);
        outcome.response_digest = Some(digest_text(b'x'));
        let text = String::from_utf8(outcome.canonical_bytes()).unwrap();
        assert!(text.contains("\"outcome\":\"responded_ok\""));
        assert!(!text.contains("send_uncertain\""));
        assert_eq!(outcome.digest(), outcome_digest(&outcome.canonical_bytes()));
    }

    #[test]
    fn types_outcome_digest_is_sensitive_to_response_and_debt_facts() {
        let response = digest_text(b'x');
        let base = OutcomeRecord::with_facts(
            ExternalOutcome::RespondedOk,
            Some(response.clone()),
            false,
            false,
        );
        let different_response = OutcomeRecord::with_facts(
            ExternalOutcome::RespondedOk,
            Some(digest_text(b'y')),
            false,
            false,
        );
        let manual_debt = OutcomeRecord::with_facts(
            ExternalOutcome::RespondedOk,
            Some(response.clone()),
            true,
            false,
        );
        let residual_debt =
            OutcomeRecord::with_facts(ExternalOutcome::RespondedOk, Some(response), false, true);
        let different_outcome = OutcomeRecord::with_facts(
            ExternalOutcome::RespondedError,
            base.response_digest.clone(),
            false,
            false,
        );
        assert_ne!(base.digest(), different_response.digest());
        assert_ne!(base.digest(), manual_debt.digest());
        assert_ne!(base.digest(), residual_debt.digest());
        assert_ne!(base.digest(), different_outcome.digest());
    }

    #[test]
    fn types_evidence_record_uses_minimal_metadata_and_schema_version() {
        let record = sample_record();
        let evidence = EvidenceRecord {
            execution_id: record.execution_id().to_owned(),
            attempt: record.attempt(),
            idempotency_key: record.idempotency_key().to_owned(),
            original_fence: record.original_fence().to_owned(),
            current_fence: record.original_fence().to_owned(),
            ticket_digest: record.ticket_digest_hex(),
            boundary_id: "boundary-test".to_owned(),
            observation: "responded_ok".to_owned(),
            response_digest: Some(digest_text(b'x')),
            wire_sha256: digest_text(b'w'),
            monotonic_ms: 10,
            ledger_time_lower_bound_ms: Some(9),
            ledger_time_upper_bound_ms: 11,
            exit_code: Some(0),
            signal: None,
            timed_out: Some(false),
            stderr_truncated: Some(false),
            cleanup_status: "clean".to_owned(),
            manual_debt: false,
            residual_debt: None,
            artifact_digest: record.artifact_ref().artifact_digest().to_owned(),
            runtime_digest: record.artifact_ref().runtime_digest().to_owned(),
        };
        let text = String::from_utf8(evidence.canonical_bytes()).unwrap();
        assert!(text.contains("\"schema_version\":\"v25-evidence-record-v2\""));
        assert!(!text.contains("prompt"));
        assert!(!text.contains("provider"));
    }
}
