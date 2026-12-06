//! Restart, acknowledgement-loss, and successor reconciliation logic.
//!
//! Recovery rereads durable ledger/evidence state only. It never reconstructs
//! a `DispatchPermit` and never invokes the executor for the original attempt.

use v25_core::digest::Sha256Digest;
use v25_core::ports::{
    Clock, EvidenceAppendReceipt, EvidenceStore, Executor, IdleGuardPort, ReconcileResult,
};
use v25_core::state::CoreState;
use v25_core::types::{
    BoundaryReceipt, EvidenceRecord, ExecutionRecord, ExternalOutcome, SettleReceipt,
};

use crate::harness::OwnerPoint;
use crate::owner::{
    DispatchRequest, OwnerError, OwnerLedgerPort, ReferenceOwner, TerminalSettlement,
};

#[derive(Clone, Copy, Debug)]
pub struct RecoveryRequest<'a> {
    pub execution_id: &'a str,
    pub attempt: u32,
    pub expected_wire_sha256: &'a str,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum RecoveryClassification {
    NoDurableIntent,
    SettledKnownNotSent,
    SettledOutcome(ExternalOutcome),
    ReconcileAdopted,
    ReconcileDebt(String),
}

#[derive(Clone, Debug)]
pub struct RecoveryReport {
    pub classification: RecoveryClassification,
    pub outcome: Option<ExternalOutcome>,
    pub terminal_settlement: Option<TerminalSettlement>,
    pub boundary: Option<BoundaryReceipt>,
    pub evidence: Option<EvidenceAppendReceipt>,
    pub settle: Option<SettleReceipt>,
    pub reconcile: Option<ReconcileResult>,
    pub external_io_count: u32,
    pub retry_count: u32,
    pub permit_recovered: bool,
}

impl RecoveryReport {
    fn empty(classification: RecoveryClassification) -> Self {
        Self {
            classification,
            outcome: None,
            terminal_settlement: None,
            boundary: None,
            evidence: None,
            settle: None,
            reconcile: None,
            external_io_count: 0,
            retry_count: 0,
            permit_recovered: false,
        }
    }
}

impl<'a, L, C, I, E, X> ReferenceOwner<'a, L, C, I, E, X>
where
    L: OwnerLedgerPort,
    C: Clock,
    I: IdleGuardPort,
    E: EvidenceStore,
    X: Executor,
{
    /// Recover one attempt after restart or acknowledgement loss. The method
    /// is intentionally executor-free: even when a committed boundary exists,
    /// recovery classifies/reconciles the original attempt and never performs
    /// a second external IO.
    pub fn recover_execution(
        &mut self,
        request: RecoveryRequest<'_>,
    ) -> Result<RecoveryReport, OwnerError> {
        self.ensure_admitted()?;
        Sha256Digest::from_hex(request.expected_wire_sha256)
            .map_err(|_| OwnerError::InvariantViolation("wire sha256 must be lowercase hex64"))?;
        self.point(OwnerPoint::RecoveryReread)?;
        self.ledger.probe_visibility()?;
        self.evidence.verify_integrity()?;

        let Some(record) = self
            .ledger
            .reread_record(request.execution_id, request.attempt)?
        else {
            return Ok(RecoveryReport::empty(
                RecoveryClassification::NoDurableIntent,
            ));
        };
        let boundary = self
            .ledger
            .reread_boundary(request.execution_id, request.attempt)?;
        let evidence = self.evidence.read_all()?;
        let is_original_identity = record.original_owner() == self.current_auth.owner
            && record.original_fence() == self.current_auth.current_fence;

        let Some(boundary) = boundary else {
            if is_original_identity {
                let settle = self.settle_idempotent(&record, ExternalOutcome::KnownNotSent)?;
                let mut report = RecoveryReport::empty(RecoveryClassification::SettledKnownNotSent);
                report.outcome = Some(ExternalOutcome::KnownNotSent);
                report.terminal_settlement = Some(TerminalSettlement::NotSent);
                report.settle = Some(settle);
                return Ok(report);
            }
            self.point(OwnerPoint::SuccessorReconcile)?;
            let no_boundary_evidence = Vec::new();
            let reconcile = self.ledger.reconcile_original(
                &record.original_identity(),
                &self.current_auth,
                &no_boundary_evidence,
            );
            return self.reconcile_report(
                record,
                None,
                Some(ExternalOutcome::KnownNotSent),
                None,
                reconcile,
            );
        };

        let related = evidence
            .iter()
            .filter(|candidate| matches_original_identity(candidate, &record))
            .collect::<Vec<_>>();
        let matching = related
            .iter()
            .copied()
            .filter(|candidate| {
                correlates_to_committed_boundary(
                    candidate,
                    &record,
                    &boundary,
                    request.expected_wire_sha256,
                )
            })
            .collect::<Vec<_>>();
        let classified = if matching.len() == related.len() {
            classify_matching_evidence(&matching)?
        } else {
            Some(ExternalOutcome::SendUncertain)
        };
        let ledger_state = self
            .ledger
            .reread_core_state(request.execution_id, request.attempt)?;
        let exact_uncertain_present = matching
            .iter()
            .any(|candidate| candidate.observation == "send_uncertain");
        let needs_uncertain_evidence = match classified {
            None => true,
            Some(ExternalOutcome::SendUncertain) => !exact_uncertain_present,
            Some(_) => false,
        };
        let mut appended_evidence = None;
        if needs_uncertain_evidence
            && (!is_original_identity || matches!(ledger_state, Some(CoreState::Dispatched)))
        {
            let evidence_request = DispatchRequest {
                record: record.clone(),
                action_deadline_ms: 0,
                expected_wire_sha256: request.expected_wire_sha256.to_owned(),
            };
            let observation = v25_core::ports::ExecutionObservation {
                outcome: ExternalOutcome::SendUncertain,
                response_digest: None,
                wire_sha256: request.expected_wire_sha256.to_owned(),
                external_io_count: 0,
                retry_count: 0,
            };
            appended_evidence = Some(self.append_evidence(
                &evidence_request,
                &boundary,
                &observation,
                "recovery_response_evidence_missing",
                None,
            )?);
        }
        let classified_outcome = classified.unwrap_or(ExternalOutcome::SendUncertain);
        let mut receipt_written = false;
        let outcome = if is_original_identity {
            match ledger_state {
                Some(CoreState::Receipted(existing)) | Some(CoreState::Settled(existing)) => {
                    existing
                }
                Some(CoreState::Dispatched) => {
                    self.point(OwnerPoint::LedgerReceipt)?;
                    self.ledger
                        .record_outcome_receipt(&record, &self.current_auth, classified_outcome)
                        .map_err(OwnerError::LedgerInvalid)?;
                    receipt_written = true;
                    classified_outcome
                }
                Some(CoreState::Claimed) | Some(CoreState::Planned) | None => {
                    return Err(OwnerError::LedgerCorruptState);
                }
            }
        } else {
            classified_outcome
        };

        if is_original_identity {
            if receipt_written {
                self.point(OwnerPoint::AfterLedgerReceiptBeforeSettle)?;
            }
            let settle = self.settle_idempotent(&record, outcome)?;
            let mut report = RecoveryReport::empty(RecoveryClassification::SettledOutcome(outcome));
            report.outcome = Some(outcome);
            report.terminal_settlement = Some(TerminalSettlement::from_outcome(outcome));
            report.boundary = Some(boundary);
            report.evidence = appended_evidence;
            report.settle = Some(settle);
            return Ok(report);
        }

        // Re-read after a possible append so the successor reconciles against
        // the complete visible evidence prefix, not a stale in-memory slice.
        let reconcile_evidence = self
            .evidence
            .read_all()?
            .into_iter()
            .filter(|candidate| {
                matches_original_identity(candidate, &record)
                    && correlates_to_committed_boundary(
                        candidate,
                        &record,
                        &boundary,
                        request.expected_wire_sha256,
                    )
            })
            .collect::<Vec<_>>();
        self.point(OwnerPoint::SuccessorReconcile)?;
        let reconcile = self.ledger.reconcile_original(
            &record.original_identity(),
            &self.current_auth,
            &reconcile_evidence,
        );
        self.reconcile_report(
            record,
            Some(boundary),
            Some(outcome),
            appended_evidence,
            reconcile,
        )
    }

    fn reconcile_report(
        &mut self,
        record: ExecutionRecord,
        boundary: Option<BoundaryReceipt>,
        outcome: Option<ExternalOutcome>,
        evidence: Option<EvidenceAppendReceipt>,
        reconcile: ReconcileResult,
    ) -> Result<RecoveryReport, OwnerError> {
        let reconcile_result = reconcile.clone();
        let classification = match reconcile {
            ReconcileResult::Adopted => RecoveryClassification::ReconcileAdopted,
            ReconcileResult::Debt(reason) => {
                RecoveryClassification::ReconcileDebt(reason.to_owned())
            }
            ReconcileResult::Conflict(reason) => return Err(OwnerError::LedgerConflict(reason)),
            ReconcileResult::StaleOwner(reason) => return Err(OwnerError::StaleOwner(reason)),
            ReconcileResult::Unknown(reason) => return Err(OwnerError::LedgerUnknown(reason)),
        };

        let post_reconcile_state = self
            .ledger
            .reread_core_state(record.execution_id(), record.attempt())?;
        let settle_outcome = match post_reconcile_state {
            Some(CoreState::Settled(existing)) | Some(CoreState::Receipted(existing)) => existing,
            Some(CoreState::Claimed)
                if boundary.is_none() && outcome == Some(ExternalOutcome::KnownNotSent) =>
            {
                ExternalOutcome::KnownNotSent
            }
            _ => return Err(OwnerError::LedgerCorruptState),
        };
        let settle = self.settle_idempotent(&record, settle_outcome)?;
        if settle.outcome != settle_outcome {
            return Err(OwnerError::InvariantViolation(
                "settle receipt outcome does not match reconcile outcome",
            ));
        }
        let settled_state = self
            .ledger
            .reread_core_state(record.execution_id(), record.attempt())?;
        if settled_state != Some(CoreState::Settled(settle_outcome)) {
            return Err(OwnerError::LedgerCorruptState);
        }

        let mut report = RecoveryReport::empty(classification);
        report.boundary = boundary;
        report.outcome = Some(settle_outcome);
        report.terminal_settlement = Some(TerminalSettlement::from_outcome(settle_outcome));
        report.evidence = evidence;
        report.settle = Some(settle);
        report.reconcile = Some(reconcile_result);
        Ok(report)
    }
}

fn correlates_to_committed_boundary(
    evidence: &EvidenceRecord,
    record: &ExecutionRecord,
    boundary: &BoundaryReceipt,
    expected_wire_sha256: &str,
) -> bool {
    evidence.ticket_digest == record.ticket_digest_hex()
        && evidence.boundary_id == boundary.boundary_id
        && evidence.wire_sha256 == expected_wire_sha256
}

fn matches_original_identity(evidence: &EvidenceRecord, record: &ExecutionRecord) -> bool {
    evidence.execution_id == record.execution_id()
        && evidence.attempt == record.attempt()
        && evidence.idempotency_key == record.idempotency_key()
        && evidence.original_fence == record.original_fence()
}

fn classify_matching_evidence(
    matching: &[&EvidenceRecord],
) -> Result<Option<ExternalOutcome>, OwnerError> {
    let mut outcome = None;
    for evidence in matching {
        let candidate = match evidence.observation.as_str() {
            "known_not_sent" => ExternalOutcome::KnownNotSent,
            "responded_ok" => ExternalOutcome::RespondedOk,
            "responded_error" => ExternalOutcome::RespondedError,
            "send_uncertain" => ExternalOutcome::SendUncertain,
            _ => {
                return Err(OwnerError::InvariantViolation(
                    "evidence observation is outside the closed outcome set",
                ));
            }
        };
        if candidate == ExternalOutcome::SendUncertain {
            return Ok(Some(ExternalOutcome::SendUncertain));
        }
        match outcome {
            None => outcome = Some(candidate),
            Some(existing) if existing == candidate => {}
            Some(_) => return Ok(Some(ExternalOutcome::SendUncertain)),
        }
    }
    Ok(outcome)
}
