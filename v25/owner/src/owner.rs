//! Synchronous reference owner state machine.
//!
//! The owner is a thin orchestration layer over the E1 logical ports. It does
//! not own scheduler semantics and never retries an external action. Its only
//! repetition is ledger-local idempotent re-presentment after a commit
//! acknowledgement is lost; that path is explicitly authorized by the core
//! contract and cannot create a second boundary or external IO.

use std::collections::BTreeSet;
use std::error::Error;
use std::fmt;

use v25_core::digest::Sha256Digest;
use v25_core::fake::clock::conservative_now_ms;
use v25_core::fake::ledger::FakeLedger;
use v25_core::ports::{
    BoundaryCommitResult, ClaimResult, Clock, ClockError, EvidenceAppendReceipt, EvidenceError,
    EvidenceStore, ExecutionObservation, Executor, ExecutorRejection, IdleGuardError,
    IdleGuardPort, LedgerPort, PortError, RevalidateResult, SettleResult,
};
use v25_core::state::CoreState;
use v25_core::types::{
    BoundaryReceipt, CleanupMetadata, CurrentAuth, EvidenceRecord, ExecutionRecord,
    ExternalOutcome, LeaseObservation, ObservationField, OutcomeRecord, OwnerIncarnation,
    SettleReceipt,
};

use crate::harness::{OwnerHarness, OwnerPoint};

/// Owner-facing ledger extension needed by the reference orchestrator.
///
/// E1 exposes receipt recording and incarnation inspection on `FakeLedger` as
/// inherent fake methods rather than on the minimal `LedgerPort` trait. This
/// crate-local extension makes that gap explicit and gives a future adapter a
/// narrow owner-only surface; it is not SQL and exposes no bare connection.
pub trait OwnerLedgerPort: LedgerPort {
    fn probe_visibility(&self) -> Result<(), PortError>;

    fn active_owner_incarnation(&self) -> Result<Option<OwnerIncarnation>, PortError>;

    fn reread_core_state(
        &self,
        execution_id: &str,
        attempt: u32,
    ) -> Result<Option<CoreState>, PortError>;

    fn record_outcome_receipt(
        &mut self,
        record: &ExecutionRecord,
        current_auth: &CurrentAuth,
        outcome: ExternalOutcome,
    ) -> Result<(), &'static str>;
}

impl OwnerLedgerPort for FakeLedger {
    fn probe_visibility(&self) -> Result<(), PortError> {
        self.reread_record("\0v25-owner-visibility-probe", 1)
            .map(|_| ())
    }

    fn active_owner_incarnation(&self) -> Result<Option<OwnerIncarnation>, PortError> {
        self.probe_visibility()?;
        Ok(self.active_incarnation().cloned())
    }

    fn reread_core_state(
        &self,
        execution_id: &str,
        attempt: u32,
    ) -> Result<Option<CoreState>, PortError> {
        self.probe_visibility()?;
        Ok(self.state_of(execution_id, attempt))
    }

    fn record_outcome_receipt(
        &mut self,
        record: &ExecutionRecord,
        current_auth: &CurrentAuth,
        outcome: ExternalOutcome,
    ) -> Result<(), &'static str> {
        self.record_receipt(record, current_auth, outcome)
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum OwnerError {
    NotAdmitted,
    AdmissionRejected(&'static str),
    StaleOwner(&'static str),
    LedgerVisibilityFailure,
    LedgerCorruptState,
    LedgerInvalid(&'static str),
    LedgerConflict(&'static str),
    LedgerUnknown(&'static str),
    Evidence(EvidenceError),
    Clock(ClockError),
    IdleGuard(IdleGuardError),
    ExecutorRejected(ExecutorRejection),
    CrashInjected(OwnerPoint),
    RecoveryRequired,
    SecondExternalIoBlocked,
    ExecutorInvariantViolation(&'static str),
    InvariantViolation(&'static str),
}

impl fmt::Display for OwnerError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::NotAdmitted => formatter.write_str("owner admission has not completed"),
            Self::AdmissionRejected(reason) => {
                write!(formatter, "owner admission rejected: {reason}")
            }
            Self::StaleOwner(reason) => write!(formatter, "stale owner: {reason}"),
            Self::LedgerVisibilityFailure => formatter.write_str("ledger visibility failure"),
            Self::LedgerCorruptState => {
                formatter.write_str("ledger state is corrupt or incomplete")
            }
            Self::LedgerInvalid(reason) => write!(formatter, "ledger invalid: {reason}"),
            Self::LedgerConflict(reason) => write!(formatter, "ledger conflict: {reason}"),
            Self::LedgerUnknown(reason) => write!(formatter, "ledger outcome unknown: {reason}"),
            Self::Evidence(error) => write!(formatter, "evidence failure: {error}"),
            Self::Clock(error) => write!(formatter, "clock failure: {error}"),
            Self::IdleGuard(error) => write!(formatter, "idle guard failure: {error}"),
            Self::ExecutorRejected(error) => {
                write!(formatter, "executor rejected dispatch: {error:?}")
            }
            Self::CrashInjected(point) => write!(formatter, "crash injected at {point:?}"),
            Self::RecoveryRequired => formatter
                .write_str("durable intent already exists; recovery is required before dispatch"),
            Self::SecondExternalIoBlocked => {
                formatter.write_str("second external IO for the same attempt is blocked")
            }
            Self::ExecutorInvariantViolation(reason) => {
                write!(formatter, "executor invariant violation: {reason}")
            }
            Self::InvariantViolation(reason) => {
                write!(formatter, "owner invariant violation: {reason}")
            }
        }
    }
}

impl Error for OwnerError {}

impl From<PortError> for OwnerError {
    fn from(error: PortError) -> Self {
        match error {
            PortError::VisibilityFailure => Self::LedgerVisibilityFailure,
            PortError::CorruptState => Self::LedgerCorruptState,
        }
    }
}

impl From<EvidenceError> for OwnerError {
    fn from(error: EvidenceError) -> Self {
        Self::Evidence(error)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum TerminalSettlement {
    NotSent,
    RespondedOk,
    RespondedError,
    UnknownDebt,
}

impl TerminalSettlement {
    pub fn from_outcome(outcome: ExternalOutcome) -> Self {
        match outcome {
            ExternalOutcome::KnownNotSent => Self::NotSent,
            ExternalOutcome::RespondedOk => Self::RespondedOk,
            ExternalOutcome::RespondedError => Self::RespondedError,
            ExternalOutcome::SendUncertain => Self::UnknownDebt,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum OwnerPath {
    NewDispatch,
    AckLossRecovery,
}

#[derive(Clone, Debug)]
pub struct DispatchRequest {
    pub record: ExecutionRecord,
    pub action_deadline_ms: u64,
    /// Plain SHA-256 of the exact wire bytes. This is distinct from the
    /// domain-separated `input_bytes_sha256` in the execution record and is
    /// required even for pre-IO negative/uncertain evidence.
    pub expected_wire_sha256: String,
}

#[derive(Clone, Debug)]
pub struct DispatchReport {
    pub path: OwnerPath,
    pub outcome: ExternalOutcome,
    pub terminal_settlement: TerminalSettlement,
    pub boundary: Option<BoundaryReceipt>,
    pub evidence: Option<EvidenceAppendReceipt>,
    pub settle: Option<SettleReceipt>,
    pub external_io_count: u32,
    pub retry_count: u32,
}

#[derive(Clone, Debug)]
pub struct AdmissionReport {
    pub active_incarnation: OwnerIncarnation,
    pub evidence_records_visible: usize,
}

enum ClaimOutcome {
    Permit(v25_core::types::DispatchPermit),
    Recovered(DispatchReport),
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) struct SettlementFacts {
    pub(crate) outcome: ExternalOutcome,
    pub(crate) response_digest: Option<String>,
    pub(crate) manual_debt: bool,
    pub(crate) residual_debt: bool,
}

impl SettlementFacts {
    pub(crate) fn zero(outcome: ExternalOutcome) -> Self {
        Self {
            outcome,
            response_digest: None,
            manual_debt: false,
            residual_debt: false,
        }
    }

    pub(crate) fn debt(outcome: ExternalOutcome, response_digest: Option<String>) -> Self {
        Self {
            outcome,
            response_digest,
            manual_debt: true,
            residual_debt: true,
        }
    }

    pub(crate) fn outcome_record(&self) -> OutcomeRecord {
        OutcomeRecord::with_facts(
            self.outcome,
            self.response_digest.clone(),
            self.manual_debt,
            self.residual_debt,
        )
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) struct FinalObservation {
    pub(crate) facts: SettlementFacts,
    pub(crate) wire_sha256: String,
    pub(crate) external_io_count: u32,
    pub(crate) retry_count: u32,
    pub(crate) exit_code: Option<i64>,
    pub(crate) signal: Option<String>,
    pub(crate) timed_out: Option<bool>,
    pub(crate) stderr_truncated: Option<bool>,
    pub(crate) cleanup_status: String,
    pub(crate) residual_debt_reason: Option<String>,
}

impl FinalObservation {
    pub(crate) fn synthetic_uncertain(
        wire_sha256: &str,
        cleanup_status: &str,
        residual_reason: &str,
    ) -> Self {
        Self {
            facts: SettlementFacts::debt(ExternalOutcome::SendUncertain, None),
            wire_sha256: wire_sha256.to_owned(),
            external_io_count: 0,
            retry_count: 0,
            exit_code: None,
            signal: None,
            timed_out: None,
            stderr_truncated: None,
            cleanup_status: cleanup_status.to_owned(),
            residual_debt_reason: Some(residual_reason.to_owned()),
        }
    }

    fn from_executor(observation: &ExecutionObservation, expected_wire_sha256: &str) -> Self {
        let metadata = &observation.metadata;
        let wire_mismatch = observation.wire_sha256 != expected_wire_sha256;
        let mut outcome = observation.outcome;
        if wire_mismatch {
            outcome = ExternalOutcome::SendUncertain;
        }
        let expected_io_count = match outcome {
            ExternalOutcome::KnownNotSent => 0,
            _ => 1,
        };
        let count_invariant =
            observation.external_io_count != expected_io_count || observation.retry_count != 0;
        if count_invariant {
            outcome = ExternalOutcome::SendUncertain;
        }
        let contradiction =
            executor_metadata_contradiction(metadata, observation.external_io_count);
        if contradiction {
            outcome = ExternalOutcome::SendUncertain;
        }

        let unknown_fields = unknown_metadata_fields(observation);
        let executor_hint_reason = executor_hint_reason(observation);
        let executor_hint_debt = matches!(
            metadata.cleanup_status,
            ObservationField::Value(CleanupMetadata::Failed | CleanupMetadata::Unproven)
        ) || matches!(metadata.manual_debt, ObservationField::Value(true))
            || matches!(metadata.residual_debt, ObservationField::Value(Some(_)));
        let debt = wire_mismatch
            || count_invariant
            || contradiction
            || !unknown_fields.is_empty()
            || executor_hint_debt
            || outcome == ExternalOutcome::SendUncertain;
        let reason = if wire_mismatch {
            Some("executor_wire_digest_mismatch".to_owned())
        } else if count_invariant {
            Some("executor_retry_or_io_count_invariant".to_owned())
        } else if contradiction {
            Some("executor_metadata_contradiction".to_owned())
        } else if !unknown_fields.is_empty() {
            Some(format!(
                "executor_metadata_unknown:{}",
                unknown_fields.join("+")
            ))
        } else {
            executor_hint_reason.or_else(|| {
                (outcome == ExternalOutcome::SendUncertain)
                    .then(|| "executor_send_uncertain".to_owned())
            })
        };
        let residual_debt_reason = if debt {
            reason.or_else(|| Some("executor_manual_debt".to_owned()))
        } else {
            None
        };

        Self {
            facts: SettlementFacts {
                outcome,
                response_digest: observation.response_digest.clone(),
                manual_debt: debt,
                residual_debt: debt,
            },
            wire_sha256: observation.wire_sha256.clone(),
            external_io_count: observation.external_io_count,
            retry_count: observation.retry_count,
            exit_code: observation_value(&metadata.exit_code),
            signal: observation_value(&metadata.signal),
            timed_out: observation_value(&metadata.timed_out),
            stderr_truncated: observation_value(&metadata.stderr_truncated),
            cleanup_status: cleanup_status_projection(&metadata.cleanup_status).to_owned(),
            residual_debt_reason,
        }
    }
}

struct InsideGuardOutcome {
    final_observation: FinalObservation,
    evidence: EvidenceAppendReceipt,
}

fn observation_value<T: Clone>(field: &ObservationField<T>) -> Option<T> {
    match field {
        ObservationField::Value(value) => Some(value.clone()),
        ObservationField::NotApplicable | ObservationField::Unknown => None,
    }
}

fn observation_not_applicable<T>(field: &ObservationField<T>) -> bool {
    matches!(field, ObservationField::NotApplicable)
}

fn cleanup_status_projection(field: &ObservationField<CleanupMetadata>) -> &'static str {
    match field {
        ObservationField::Value(CleanupMetadata::VerifiedClean) => "verified_clean",
        ObservationField::Value(CleanupMetadata::Failed) => "failed",
        ObservationField::Value(CleanupMetadata::Unproven) => "unproven",
        ObservationField::NotApplicable => "not_applicable",
        ObservationField::Unknown => "unknown",
    }
}

fn executor_metadata_contradiction(
    metadata: &v25_core::types::ExecutionObservationMetadata,
    external_io_count: u32,
) -> bool {
    let exit_and_signal = matches!(metadata.exit_code, ObservationField::Value(_))
        && matches!(metadata.signal, ObservationField::Value(_));
    let timeout_and_exit = matches!(metadata.timed_out, ObservationField::Value(true))
        && matches!(metadata.exit_code, ObservationField::Value(_));
    let all_process_facts_not_applicable = observation_not_applicable(&metadata.exit_code)
        && observation_not_applicable(&metadata.signal)
        && observation_not_applicable(&metadata.timed_out)
        && observation_not_applicable(&metadata.stderr_truncated)
        && observation_not_applicable(&metadata.cleanup_status);
    exit_and_signal
        || timeout_and_exit
        || (external_io_count > 0 && all_process_facts_not_applicable)
}

fn unknown_metadata_fields(observation: &ExecutionObservation) -> Vec<&'static str> {
    let metadata = &observation.metadata;
    let mut fields = Vec::new();
    if matches!(metadata.cleanup_status, ObservationField::Unknown) {
        fields.push("cleanup_status");
    }
    if matches!(metadata.exit_code, ObservationField::Unknown) {
        fields.push("exit_code");
    }
    if matches!(metadata.manual_debt, ObservationField::Unknown) {
        fields.push("manual_debt");
    }
    if matches!(metadata.residual_debt, ObservationField::Unknown) {
        fields.push("residual_debt");
    }
    if matches!(metadata.signal, ObservationField::Unknown) {
        fields.push("signal");
    }
    if matches!(metadata.stderr_truncated, ObservationField::Unknown) {
        fields.push("stderr_truncated");
    }
    if matches!(metadata.timed_out, ObservationField::Unknown) {
        fields.push("timed_out");
    }
    fields
}

fn executor_hint_reason(observation: &ExecutionObservation) -> Option<String> {
    let metadata = &observation.metadata;
    if let ObservationField::Value(Some(reason)) = &metadata.residual_debt {
        if reason.is_empty() {
            return Some("executor_residual_debt_reason_empty".to_owned());
        }
        return Some(reason.clone());
    }
    if matches!(
        metadata.cleanup_status,
        ObservationField::Value(CleanupMetadata::Failed)
    ) {
        return Some("executor_cleanup_failed".to_owned());
    }
    if matches!(
        metadata.cleanup_status,
        ObservationField::Value(CleanupMetadata::Unproven)
    ) {
        return Some("executor_cleanup_unproven".to_owned());
    }
    if matches!(metadata.manual_debt, ObservationField::Value(true)) {
        return Some("executor_manual_debt".to_owned());
    }
    None
}

fn authorization_expiry_allows_action(
    monotonic_now_ms: u64,
    lease_observation: &LeaseObservation,
    action_deadline_ms: u64,
    authorization_expiry_ms: u64,
) -> Result<bool, ClockError> {
    let conservative_now = conservative_now_ms(monotonic_now_ms, &lease_observation.sample)?;
    Ok(conservative_now
        .checked_add(action_deadline_ms)
        .is_some_and(|action_complete| action_complete <= authorization_expiry_ms))
}

/// Single-threaded reference owner. The lifetime parameters are deliberate:
/// tests and the future crash harness can drop an owner after a simulated
/// crash without dropping the durable fake ledger/evidence objects, then build
/// a fresh owner over the same ports. No permit crosses that boundary because
/// permits are never stored in this struct as durable state.
pub struct ReferenceOwner<'a, L, C, I, E, X> {
    pub(crate) ledger: &'a mut L,
    pub(crate) clock: &'a mut C,
    pub(crate) idle_guard: &'a mut I,
    pub(crate) evidence: &'a mut E,
    pub(crate) executor: &'a mut X,
    pub(crate) incarnation: OwnerIncarnation,
    pub(crate) current_auth: CurrentAuth,
    pub(crate) harness: OwnerHarness,
    pub(crate) admitted: bool,
    executor_invocations: BTreeSet<(String, u32)>,
}

impl<'a, L, C, I, E, X> ReferenceOwner<'a, L, C, I, E, X>
where
    L: OwnerLedgerPort,
    C: Clock,
    I: IdleGuardPort,
    E: EvidenceStore,
    X: Executor,
{
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        incarnation: OwnerIncarnation,
        current_auth: CurrentAuth,
        ledger: &'a mut L,
        clock: &'a mut C,
        idle_guard: &'a mut I,
        evidence: &'a mut E,
        executor: &'a mut X,
        harness: OwnerHarness,
    ) -> Result<Self, OwnerError> {
        if incarnation.owner != current_auth.owner
            || incarnation.fence != current_auth.current_fence
        {
            return Err(OwnerError::AdmissionRejected("auth_incarnation_mismatch"));
        }
        Ok(Self {
            ledger,
            clock,
            idle_guard,
            evidence,
            executor,
            incarnation,
            current_auth,
            harness,
            admitted: false,
            executor_invocations: BTreeSet::new(),
        })
    }

    /// Startup admission. Evidence and ledger visibility are checked before
    /// any claim. The active incarnation must exactly match the identity this
    /// owner was constructed with; there is one active owner at a time.
    pub fn admit(&mut self) -> Result<AdmissionReport, OwnerError> {
        self.point(OwnerPoint::Admission)?;
        self.ledger.probe_visibility()?;
        self.evidence.verify_integrity()?;
        let visible_records = self.evidence.read_all()?.len();
        let Some(active) = self.ledger.active_owner_incarnation()? else {
            return Err(OwnerError::AdmissionRejected("no_active_incarnation"));
        };
        if active != self.incarnation {
            return Err(OwnerError::AdmissionRejected("incarnation_not_active"));
        }
        self.admitted = true;
        Ok(AdmissionReport {
            active_incarnation: active,
            evidence_records_visible: visible_records,
        })
    }

    pub fn harness_events(&self) -> &[OwnerPoint] {
        self.harness.events()
    }

    pub(crate) fn point(&mut self, point: OwnerPoint) -> Result<(), OwnerError> {
        if self.harness.record(point) {
            Err(OwnerError::CrashInjected(point))
        } else {
            Ok(())
        }
    }

    pub(crate) fn ensure_admitted(&self) -> Result<(), OwnerError> {
        if self.admitted {
            Ok(())
        } else {
            Err(OwnerError::NotAdmitted)
        }
    }

    fn validate_dispatch_request(&self, request: &DispatchRequest) -> Result<(), OwnerError> {
        Sha256Digest::from_hex(&request.expected_wire_sha256)
            .map_err(|_| OwnerError::InvariantViolation("wire sha256 must be lowercase hex64"))?;
        if request.action_deadline_ms > self.incarnation.max_action_deadline_ms {
            return Err(OwnerError::InvariantViolation(
                "action deadline exceeds approved incarnation maximum",
            ));
        }
        Ok(())
    }

    /// Execute one approved physical attempt. A durable pre-existing intent
    /// never causes a second dispatch: the caller must use restart recovery.
    pub fn dispatch_once(
        &mut self,
        request: &DispatchRequest,
    ) -> Result<DispatchReport, OwnerError> {
        self.ensure_admitted()?;
        self.validate_dispatch_request(request)?;
        let key = (
            request.record.execution_id().to_owned(),
            request.record.attempt(),
        );
        if self.executor_invocations.contains(&key) {
            return Err(OwnerError::SecondExternalIoBlocked);
        }
        self.ledger.probe_visibility()?;
        if self
            .ledger
            .reread_record(request.record.execution_id(), request.record.attempt())?
            .is_some()
        {
            return Err(OwnerError::RecoveryRequired);
        }

        let mut permit = match self.claim_with_ack_reread(request)? {
            ClaimOutcome::Permit(permit) => permit,
            ClaimOutcome::Recovered(report) => return Ok(report),
        };
        self.point(OwnerPoint::AfterClaimBeforeBoundary)?;

        self.point(OwnerPoint::BoundaryCommit)?;
        let boundary = match self.ledger.commit_boundary(&mut permit) {
            BoundaryCommitResult::Committed(boundary) | BoundaryCommitResult::Replay(boundary) => {
                boundary
            }
            BoundaryCommitResult::Unknown(_) => {
                self.point(OwnerPoint::RecoveryReread)?;
                match self
                    .ledger
                    .reread_boundary(request.record.execution_id(), request.record.attempt())?
                {
                    Some(boundary) => {
                        return self.finish_uncertain_without_executor(
                            request,
                            &boundary,
                            "owner_boundary_ack_loss_before_response",
                            OwnerPath::AckLossRecovery,
                        );
                    }
                    None => {
                        return self
                            .finish_pre_boundary_not_sent(request, OwnerPath::AckLossRecovery);
                    }
                }
            }
            BoundaryCommitResult::Conflict(reason) => {
                return Err(OwnerError::LedgerConflict(reason));
            }
        };

        self.point(OwnerPoint::AfterBoundaryBeforeIdleGuard)?;
        let boundary_visible = match self
            .ledger
            .reread_boundary(request.record.execution_id(), request.record.attempt())
        {
            Ok(Some(visible)) => visible == boundary,
            Ok(None) => false,
            Err(_) => false,
        };
        if !boundary_visible {
            return self.finish_uncertain_without_executor(
                request,
                &boundary,
                "owner_boundary_visibility_unproven",
                OwnerPath::NewDispatch,
            );
        }

        self.point(OwnerPoint::IdleGuardEnter)?;
        let guard_lease = match self.idle_guard.enter_guard() {
            Ok(lease) => lease,
            Err(_) => {
                return self.finish_uncertain_without_executor(
                    request,
                    &boundary,
                    "idle_guard_rejected_before_external_io",
                    OwnerPath::NewDispatch,
                );
            }
        };

        let inside_result = self.observe_inside_guard(request, &boundary);
        if let Err(error @ OwnerError::CrashInjected(_)) = inside_result {
            return Err(error);
        }

        // This point is intentionally before the exit call. Injecting a crash
        // here leaves the fake guard active, which lets tests prove recovery
        // does not mistake a crashed guarded window for a clean execution.
        self.point(OwnerPoint::IdleGuardExit)?;
        let exit_result = self.idle_guard.exit_guard(guard_lease);
        let inside = match inside_result {
            Ok(inside) => Some(inside),
            Err(error) => {
                let _ = exit_result;
                return Err(error);
            }
        };
        exit_result.map_err(OwnerError::IdleGuard)?;
        let inside = inside.expect("inside result checked above");
        self.finish_after_evidence(
            request,
            &boundary,
            inside.final_observation,
            inside.evidence,
            OwnerPath::NewDispatch,
        )
    }

    fn claim_with_ack_reread(
        &mut self,
        request: &DispatchRequest,
    ) -> Result<ClaimOutcome, OwnerError> {
        self.point(OwnerPoint::Claim)?;
        match self.ledger.claim(&request.record, &self.current_auth) {
            ClaimResult::Claimed(permit) => Ok(ClaimOutcome::Permit(permit)),
            ClaimResult::Invalid(reason) => Err(OwnerError::LedgerInvalid(reason)),
            ClaimResult::Unknown(reason) => {
                self.point(OwnerPoint::RecoveryReread)?;
                match self
                    .ledger
                    .reread_record(request.record.execution_id(), request.record.attempt())?
                {
                    Some(stored) if stored == request.record => {
                        let report = self.resolve_ack_lost_intent(request)?;
                        Ok(ClaimOutcome::Recovered(report))
                    }
                    Some(_) => Err(OwnerError::LedgerConflict("record_identity_conflict")),
                    None => {
                        // The COMMIT definitely did not happen. Re-claiming the
                        // ledger intent is not an external retry and cannot
                        // create external IO by itself. A second unknown is
                        // fail-closed rather than a loop.
                        let _ = reason;
                        self.point(OwnerPoint::Claim)?;
                        match self.ledger.claim(&request.record, &self.current_auth) {
                            ClaimResult::Claimed(permit) => Ok(ClaimOutcome::Permit(permit)),
                            ClaimResult::Invalid(reason) => Err(OwnerError::LedgerInvalid(reason)),
                            ClaimResult::Unknown(reason) => Err(OwnerError::LedgerUnknown(reason)),
                        }
                    }
                }
            }
        }
    }

    fn resolve_ack_lost_intent(
        &mut self,
        request: &DispatchRequest,
    ) -> Result<DispatchReport, OwnerError> {
        match self
            .ledger
            .reread_boundary(request.record.execution_id(), request.record.attempt())?
        {
            Some(boundary) => self.finish_uncertain_without_executor(
                request,
                &boundary,
                "owner_claim_ack_loss_boundary_present",
                OwnerPath::AckLossRecovery,
            ),
            None => self.finish_pre_boundary_not_sent(request, OwnerPath::AckLossRecovery),
        }
    }

    fn finish_pre_boundary_not_sent(
        &mut self,
        request: &DispatchRequest,
        path: OwnerPath,
    ) -> Result<DispatchReport, OwnerError> {
        let facts = SettlementFacts::zero(ExternalOutcome::KnownNotSent);
        let settle = self.settle_idempotent(&request.record, &facts)?;
        Ok(DispatchReport {
            path,
            outcome: ExternalOutcome::KnownNotSent,
            terminal_settlement: TerminalSettlement::NotSent,
            boundary: None,
            evidence: None,
            settle: Some(settle),
            external_io_count: 0,
            retry_count: 0,
        })
    }

    fn finish_uncertain_without_executor(
        &mut self,
        request: &DispatchRequest,
        boundary: &BoundaryReceipt,
        cleanup_status: &'static str,
        path: OwnerPath,
    ) -> Result<DispatchReport, OwnerError> {
        let final_observation = FinalObservation::synthetic_uncertain(
            &request.expected_wire_sha256,
            cleanup_status,
            cleanup_status,
        );
        let evidence = self.append_evidence(request, boundary, &final_observation)?;
        self.finish_after_evidence(request, boundary, final_observation, evidence, path)
    }

    fn observe_inside_guard(
        &mut self,
        request: &DispatchRequest,
        boundary: &BoundaryReceipt,
    ) -> Result<InsideGuardOutcome, OwnerError> {
        let mut cleanup_status = "executor_observed";
        let mut authorized = true;

        self.point(OwnerPoint::ClockSample)?;
        match self
            .clock
            .capture_lease_observation(self.current_auth.lease.lease_until_ms)
        {
            Ok(observation) => {
                self.current_auth.lease = observation;
            }
            Err(_) => {
                authorized = false;
                cleanup_status = "clock_rejected_before_external_io";
            }
        }

        if authorized {
            self.point(OwnerPoint::Revalidate)?;
            match self.ledger.revalidate(&self.current_auth, &request.record) {
                RevalidateResult::Valid {
                    lease_observation,
                    authorization_expiry_ms,
                } => {
                    let lease_required = request
                        .action_deadline_ms
                        .checked_add(self.incarnation.cleanup_margin_ms);
                    let lease_ok = lease_required.is_some_and(|required| {
                        self.clock
                            .remaining_lease_ms(&lease_observation, required)
                            .is_ok()
                    });
                    if !lease_ok {
                        authorized = false;
                        cleanup_status = "clock_or_lease_rejected_before_external_io";
                    } else if authorization_expiry_ms != boundary.authorization_expiry_ms {
                        authorized = false;
                        cleanup_status = "authorization_expiry_mismatch_before_external_io";
                    } else {
                        match authorization_expiry_allows_action(
                            self.clock.monotonic_now_ms(),
                            &lease_observation,
                            request.action_deadline_ms,
                            authorization_expiry_ms,
                        ) {
                            Ok(true) => {}
                            Ok(false) | Err(_) => {
                                authorized = false;
                                cleanup_status = "authorization_expiry_rejected_before_external_io";
                            }
                        }
                    }
                }
                RevalidateResult::Invalid(_) | RevalidateResult::Unknown(_) => {
                    authorized = false;
                    cleanup_status = "revalidate_rejected_before_external_io";
                }
            }
        }

        let final_observation = if authorized {
            self.point(OwnerPoint::ExecutorBeforeExternalIo)?;
            self.executor_invocations.insert((
                request.record.execution_id().to_owned(),
                request.record.attempt(),
            ));
            let executor_result = self.executor.execute(Some(boundary), &request.record);
            let executor_had_external_io = matches!(
                &executor_result,
                Ok(observation) if observation.external_io_count > 0
            );
            if executor_had_external_io {
                self.point(OwnerPoint::ExecutorAfterExternalIoBeforeEvidence)?;
            }
            match executor_result {
                Ok(observation) => {
                    FinalObservation::from_executor(&observation, &request.expected_wire_sha256)
                }
                Err(_) => FinalObservation::synthetic_uncertain(
                    &request.expected_wire_sha256,
                    "executor_rejected_before_external_io",
                    "executor_rejected_before_external_io",
                ),
            }
        } else {
            FinalObservation::synthetic_uncertain(
                &request.expected_wire_sha256,
                cleanup_status,
                cleanup_status,
            )
        };

        let evidence = self.append_evidence(request, boundary, &final_observation)?;
        Ok(InsideGuardOutcome {
            final_observation,
            evidence,
        })
    }

    pub(crate) fn append_evidence(
        &mut self,
        request: &DispatchRequest,
        boundary: &BoundaryReceipt,
        final_observation: &FinalObservation,
    ) -> Result<EvidenceAppendReceipt, OwnerError> {
        self.point(OwnerPoint::EvidenceAppend)?;
        self.point(OwnerPoint::EvidenceAppendBeforeWrite)?;
        let evidence = EvidenceRecord {
            execution_id: request.record.execution_id().to_owned(),
            attempt: request.record.attempt(),
            idempotency_key: request.record.idempotency_key().to_owned(),
            original_fence: request.record.original_fence().to_owned(),
            current_fence: self.current_auth.current_fence.clone(),
            ticket_digest: request.record.ticket_digest_hex(),
            boundary_id: boundary.boundary_id.clone(),
            observation: final_observation.facts.outcome.as_str().to_owned(),
            response_digest: final_observation.facts.response_digest.clone(),
            wire_sha256: final_observation.wire_sha256.clone(),
            monotonic_ms: self.clock.monotonic_now_ms(),
            ledger_time_lower_bound_ms: None,
            ledger_time_upper_bound_ms: self.current_auth.lease.sample.ledger_time_upper_bound_ms,
            exit_code: final_observation.exit_code,
            signal: final_observation.signal.clone(),
            timed_out: final_observation.timed_out,
            stderr_truncated: final_observation.stderr_truncated,
            cleanup_status: final_observation.cleanup_status.clone(),
            manual_debt: final_observation.facts.manual_debt,
            residual_debt: final_observation.residual_debt_reason.clone(),
            artifact_digest: request.record.artifact_ref().artifact_digest().to_owned(),
            runtime_digest: request.record.artifact_ref().runtime_digest().to_owned(),
        };
        self.evidence
            .append(&evidence)
            .map_err(OwnerError::Evidence)
    }

    pub(crate) fn finish_after_evidence(
        &mut self,
        request: &DispatchRequest,
        boundary: &BoundaryReceipt,
        final_observation: FinalObservation,
        evidence: EvidenceAppendReceipt,
        path: OwnerPath,
    ) -> Result<DispatchReport, OwnerError> {
        self.point(OwnerPoint::LedgerReceipt)?;
        self.ledger
            .record_outcome_receipt(
                &request.record,
                &self.current_auth,
                final_observation.facts.outcome,
            )
            .map_err(OwnerError::LedgerInvalid)?;
        self.point(OwnerPoint::AfterLedgerReceiptBeforeSettle)?;
        let settle = self.settle_idempotent(&request.record, &final_observation.facts)?;
        Ok(DispatchReport {
            path,
            outcome: final_observation.facts.outcome,
            terminal_settlement: TerminalSettlement::from_outcome(final_observation.facts.outcome),
            boundary: Some(boundary.clone()),
            evidence: Some(evidence),
            settle: Some(settle),
            external_io_count: final_observation.external_io_count,
            retry_count: final_observation.retry_count,
        })
    }

    /// Idempotently settle an outcome. One ledger-level re-presentment after
    /// an unknown commit acknowledgement is explicit ack-loss recovery, not an
    /// external retry. There is no loop and no executor involvement.
    pub(crate) fn settle_idempotent(
        &mut self,
        record: &ExecutionRecord,
        facts: &SettlementFacts,
    ) -> Result<SettleReceipt, OwnerError> {
        let outcome = facts.outcome;
        let outcome_digest = facts.outcome_record().digest_hex();
        self.point(OwnerPoint::Settle)?;
        let first = self.ledger.settle(
            &record.original_identity(),
            &self.current_auth,
            outcome,
            &outcome_digest,
        );
        let result = match first {
            SettleResult::Unknown(_) => {
                self.point(OwnerPoint::Settle)?;
                self.ledger.settle(
                    &record.original_identity(),
                    &self.current_auth,
                    outcome,
                    &outcome_digest,
                )
            }
            other => other,
        };
        match result {
            SettleResult::Committed(receipt) | SettleResult::Replay(receipt) => Ok(receipt),
            SettleResult::Conflict(reason) => Err(OwnerError::LedgerConflict(reason)),
            SettleResult::StaleOwner(reason) => Err(OwnerError::StaleOwner(reason)),
            SettleResult::Unknown(reason) => Err(OwnerError::LedgerUnknown(reason)),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use v25_core::types::{ExecutionObservationMetadata, LedgerTimeSample};

    fn metadata() -> ExecutionObservationMetadata {
        ExecutionObservationMetadata {
            exit_code: ObservationField::Value(0),
            signal: ObservationField::NotApplicable,
            timed_out: ObservationField::Value(false),
            stderr_truncated: ObservationField::Value(false),
            cleanup_status: ObservationField::Value(CleanupMetadata::VerifiedClean),
            manual_debt: ObservationField::Value(false),
            residual_debt: ObservationField::Value(None),
        }
    }

    fn observation(metadata: ExecutionObservationMetadata) -> ExecutionObservation {
        ExecutionObservation {
            outcome: ExternalOutcome::RespondedOk,
            response_digest: Some("response-digest".to_owned()),
            wire_sha256: "wire-digest".to_owned(),
            external_io_count: 1,
            retry_count: 0,
            metadata,
        }
    }

    #[test]
    fn executor_facts_bind_response_and_debt_annotations() {
        let clean = FinalObservation::from_executor(&observation(metadata()), "wire-digest");
        assert_eq!(clean.facts.outcome, ExternalOutcome::RespondedOk);
        assert!(!clean.facts.manual_debt);
        assert!(!clean.facts.residual_debt);
        assert_eq!(
            clean.facts.outcome_record().digest_hex(),
            OutcomeRecord::with_facts(
                ExternalOutcome::RespondedOk,
                Some("response-digest".to_owned()),
                false,
                false,
            )
            .digest_hex()
        );

        let mut cleanup_failed = metadata();
        cleanup_failed.cleanup_status = ObservationField::Value(CleanupMetadata::Failed);
        let debt = FinalObservation::from_executor(&observation(cleanup_failed), "wire-digest");
        assert_eq!(debt.facts.outcome, ExternalOutcome::RespondedOk);
        assert!(debt.facts.manual_debt);
        assert!(debt.facts.residual_debt);
        assert_eq!(
            debt.residual_debt_reason.as_deref(),
            Some("executor_cleanup_failed")
        );
        assert_ne!(
            clean.facts.outcome_record().digest_hex(),
            debt.facts.outcome_record().digest_hex()
        );
    }

    #[test]
    fn unknown_metadata_projects_null_and_marks_deterministic_debt() {
        let mut unknown = metadata();
        unknown.exit_code = ObservationField::Unknown;
        unknown.timed_out = ObservationField::Unknown;
        let final_observation =
            FinalObservation::from_executor(&observation(unknown), "wire-digest");
        assert_eq!(
            final_observation.facts.outcome,
            ExternalOutcome::RespondedOk
        );
        assert!(final_observation.facts.manual_debt);
        assert!(final_observation.facts.residual_debt);
        assert_eq!(final_observation.exit_code, None);
        assert_eq!(final_observation.timed_out, None);
        assert_eq!(
            final_observation.residual_debt_reason.as_deref(),
            Some("executor_metadata_unknown:exit_code+timed_out")
        );
    }

    #[test]
    fn contradictory_metadata_downgrades_to_send_uncertain() {
        let mut contradiction = metadata();
        contradiction.signal = ObservationField::Value("TERM".to_owned());
        let final_observation =
            FinalObservation::from_executor(&observation(contradiction), "wire-digest");
        assert_eq!(
            final_observation.facts.outcome,
            ExternalOutcome::SendUncertain
        );
        assert_eq!(
            final_observation.residual_debt_reason.as_deref(),
            Some("executor_metadata_contradiction")
        );
    }

    #[test]
    fn authorization_expiry_uses_action_completion_without_cleanup_margin() {
        let lease = LeaseObservation {
            lease_until_ms: 2_000,
            sample: LedgerTimeSample {
                ledger_time_upper_bound_ms: 1_000,
                captured_at_mono_ms: 100,
                rtt_upper_bound_ms: Some(10),
                valid_until_mono_ms: 200,
            },
        };
        assert_eq!(
            authorization_expiry_allows_action(110, &lease, 80, 1_100),
            Ok(true)
        );
        assert_eq!(
            authorization_expiry_allows_action(110, &lease, 81, 1_100),
            Ok(false)
        );
        assert_eq!(
            authorization_expiry_allows_action(110, &lease, u64::MAX, u64::MAX),
            Ok(false)
        );
    }
}
