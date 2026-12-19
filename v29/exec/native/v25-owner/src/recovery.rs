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
    DispatchRequest, FinalObservation, OwnerError, OwnerLedgerPort, ReferenceOwner,
    SettlementFacts, TerminalSettlement,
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

#[derive(Clone, Debug, PartialEq, Eq)]
struct EvidenceFactRow {
    outcome: Option<ExternalOutcome>,
    response_digest: Option<String>,
    manual_debt: bool,
    residual_debt: bool,
    residual_reason: Option<String>,
}

impl EvidenceFactRow {
    fn from_evidence(evidence: &EvidenceRecord) -> Self {
        let outcome = match evidence.observation.as_str() {
            "known_not_sent" => Some(ExternalOutcome::KnownNotSent),
            "responded_ok" => Some(ExternalOutcome::RespondedOk),
            "responded_error" => Some(ExternalOutcome::RespondedError),
            "send_uncertain" => Some(ExternalOutcome::SendUncertain),
            _ => None,
        };
        Self {
            outcome,
            response_digest: evidence.response_digest.clone(),
            manual_debt: evidence.manual_debt,
            residual_debt: evidence.residual_debt.is_some(),
            residual_reason: evidence.residual_debt.clone(),
        }
    }

    fn fact_key(&self) -> (Option<String>, bool, bool) {
        (
            self.response_digest.clone(),
            self.manual_debt,
            self.residual_debt,
        )
    }

    fn has_debt(&self) -> bool {
        self.manual_debt
            || self.residual_debt
            || self.outcome == Some(ExternalOutcome::SendUncertain)
    }

    fn settlement_facts(&self, outcome: ExternalOutcome) -> SettlementFacts {
        SettlementFacts {
            outcome,
            response_digest: self.response_digest.clone(),
            manual_debt: self.manual_debt,
            residual_debt: self.residual_debt,
        }
    }
}

#[derive(Clone, Debug)]
struct EvidenceClassification {
    facts: SettlementFacts,
    residual_reason: Option<String>,
    evidence_debt: bool,
    facts_conflict: bool,
    missing: bool,
    exact_uncertain_present: bool,
}

#[derive(Clone, Debug)]
struct EvidenceFactsContext {
    rows: Vec<EvidenceFactRow>,
    classification: EvidenceClassification,
}

impl EvidenceFactsContext {
    fn from_related(
        related: &[&EvidenceRecord],
        record: &ExecutionRecord,
        boundary: &BoundaryReceipt,
        expected_wire_sha256: &str,
    ) -> Self {
        let mut rows = Vec::new();
        let mut excluded_related_evidence = false;
        for evidence in related {
            let row = EvidenceFactRow::from_evidence(evidence);
            let same_committed_boundary = evidence.ticket_digest == record.ticket_digest_hex()
                && evidence.boundary_id == boundary.boundary_id;
            if correlates_to_committed_boundary(evidence, record, boundary, expected_wire_sha256)
                || (same_committed_boundary && row.outcome == Some(ExternalOutcome::SendUncertain))
            {
                rows.push(row);
            } else {
                excluded_related_evidence = true;
            }
        }
        let mut classification = classify_rows(&rows);
        if excluded_related_evidence {
            classification = conflict_classification(classification.exact_uncertain_present);
        }
        Self {
            rows,
            classification,
        }
    }

    fn facts_for_outcome(&self, outcome: ExternalOutcome) -> SettlementFacts {
        if self.classification.facts.outcome == outcome {
            return self.classification.facts.clone();
        }
        let matching = self
            .rows
            .iter()
            .filter(|row| row.outcome == Some(outcome))
            .collect::<Vec<_>>();
        if let Some(first) = matching.first()
            && matching
                .iter()
                .all(|row| row.fact_key() == first.fact_key())
        {
            return first.settlement_facts(outcome);
        }
        SettlementFacts::debt(outcome, None)
    }
}

fn missing_evidence_classification() -> EvidenceClassification {
    EvidenceClassification {
        facts: SettlementFacts::debt(ExternalOutcome::SendUncertain, None),
        residual_reason: Some("evidence_missing".to_owned()),
        evidence_debt: true,
        facts_conflict: false,
        missing: true,
        exact_uncertain_present: false,
    }
}

fn conflict_classification(exact_uncertain_present: bool) -> EvidenceClassification {
    EvidenceClassification {
        facts: SettlementFacts::debt(ExternalOutcome::SendUncertain, None),
        residual_reason: Some("evidence_facts_conflict".to_owned()),
        evidence_debt: true,
        facts_conflict: true,
        missing: false,
        exact_uncertain_present,
    }
}

fn classify_rows(rows: &[EvidenceFactRow]) -> EvidenceClassification {
    let exact_uncertain_present = rows
        .iter()
        .any(|row| row.outcome == Some(ExternalOutcome::SendUncertain));
    if rows.is_empty() {
        return missing_evidence_classification();
    }
    if rows
        .iter()
        .any(|row| row.outcome.is_none() || row.residual_reason.as_deref() == Some(""))
    {
        return conflict_classification(exact_uncertain_present);
    }
    let first = &rows[0];
    let first_outcome = first.outcome.expect("non-empty rows validated above");
    if rows.iter().any(|row| row.outcome != Some(first_outcome))
        || rows.iter().any(|row| row.fact_key() != first.fact_key())
        || (first_outcome == ExternalOutcome::SendUncertain
            && (!first.manual_debt || !first.residual_debt))
    {
        return conflict_classification(exact_uncertain_present);
    }
    let facts = first.settlement_facts(first_outcome);
    let evidence_debt = rows.iter().any(EvidenceFactRow::has_debt);
    EvidenceClassification {
        residual_reason: first.residual_reason.clone(),
        evidence_debt,
        facts_conflict: false,
        missing: false,
        exact_uncertain_present,
        facts,
    }
}

#[derive(Clone, Debug)]
enum FactsSource {
    Explicit(SettlementFacts),
    Evidence(EvidenceFactsContext),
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
                let facts = SettlementFacts::zero(ExternalOutcome::KnownNotSent);
                let settle = self.settle_idempotent(&record, &facts)?;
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
                FactsSource::Explicit(SettlementFacts::zero(ExternalOutcome::KnownNotSent)),
                reconcile,
            );
        };

        let related = evidence
            .iter()
            .filter(|candidate| matches_original_identity(candidate, &record))
            .collect::<Vec<_>>();
        let context = EvidenceFactsContext::from_related(
            &related,
            &record,
            &boundary,
            request.expected_wire_sha256,
        );
        let ledger_state = self
            .ledger
            .reread_core_state(request.execution_id, request.attempt)?;
        let already_settled = matches!(ledger_state, Some(CoreState::Settled(_)));
        let needs_uncertain_evidence = context.classification.missing
            || context.classification.facts_conflict
            || (context.classification.facts.outcome == ExternalOutcome::SendUncertain
                && !context.classification.exact_uncertain_present);
        let mut appended_evidence = None;
        if needs_uncertain_evidence
            && !already_settled
            && (!is_original_identity || matches!(ledger_state, Some(CoreState::Dispatched)))
        {
            let evidence_request = DispatchRequest {
                record: record.clone(),
                action_deadline_ms: 0,
                expected_wire_sha256: request.expected_wire_sha256.to_owned(),
            };
            let reason = context
                .classification
                .residual_reason
                .as_deref()
                .unwrap_or("recovery_response_evidence_missing");
            let final_observation =
                FinalObservation::synthetic_uncertain(request.expected_wire_sha256, reason, reason);
            appended_evidence =
                Some(self.append_evidence(&evidence_request, &boundary, &final_observation)?);
        }
        let classified_outcome = context.classification.facts.outcome;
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
            let facts = context.facts_for_outcome(outcome);
            let settle = self.settle_idempotent(&record, &facts)?;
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
                    && (correlates_to_committed_boundary(
                        candidate,
                        &record,
                        &boundary,
                        request.expected_wire_sha256,
                    ) || (candidate.observation == ExternalOutcome::SendUncertain.as_str()
                        && candidate.ticket_digest == record.ticket_digest_hex()
                        && candidate.boundary_id == boundary.boundary_id))
            })
            .collect::<Vec<_>>();
        self.point(OwnerPoint::SuccessorReconcile)?;
        let raw_reconcile = self.ledger.reconcile_original(
            &record.original_identity(),
            &self.current_auth,
            &reconcile_evidence,
        );
        let reconcile =
            if raw_reconcile == ReconcileResult::Adopted && context.classification.evidence_debt {
                ReconcileResult::Debt("evidence_debt")
            } else {
                raw_reconcile
            };
        self.reconcile_report(
            record,
            Some(boundary),
            Some(outcome),
            appended_evidence,
            FactsSource::Evidence(context),
            reconcile,
        )
    }

    fn reconcile_report(
        &mut self,
        record: ExecutionRecord,
        boundary: Option<BoundaryReceipt>,
        outcome: Option<ExternalOutcome>,
        evidence: Option<EvidenceAppendReceipt>,
        facts_source: FactsSource,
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
        let facts = match facts_source {
            FactsSource::Explicit(facts) => {
                if facts.outcome != settle_outcome {
                    return Err(OwnerError::InvariantViolation(
                        "explicit recovery facts do not match reconcile outcome",
                    ));
                }
                facts
            }
            FactsSource::Evidence(context) => context.facts_for_outcome(settle_outcome),
        };
        let settle = self.settle_idempotent(&record, &facts)?;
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
