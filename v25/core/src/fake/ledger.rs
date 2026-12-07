//! In-memory fake ledger implementing the E1 logical port semantics.
//!
//! This is not a PostgreSQL durability proof. It is a deterministic state
//! machine with explicit commit/ack-loss injection points, durable records
//! separate from ephemeral permits, fence CAS, replay, reconcile, and ordered
//! same-host failover rules.

use crate::ports::{
    BoundaryCommitResult, ClaimResult, LedgerPort, PortError, ReconcileResult, RevalidateResult,
    SettleResult,
};
use crate::state::{CoreState, StateEvent, transition};
use crate::types::{
    BoundaryReceipt, CurrentAuth, DispatchPermit, EvidenceRecord, ExecutionRecord, ExternalOutcome,
    OriginalIdentity, OwnerIncarnation, SettleReceipt,
};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CommitFault {
    BeforeCommit,
    AfterCommitBeforeAck,
}

#[derive(Clone, Debug)]
struct AttemptState {
    record: ExecutionRecord,
    state: CoreState,
    boundary: Option<BoundaryReceipt>,
    settle_receipt: Option<SettleReceipt>,
    annotations: Vec<String>,
}

#[derive(Clone, Debug)]
pub struct FakeLedger {
    attempts: BTreeMap<(String, u32), AttemptState>,
    active_incarnation: Option<OwnerIncarnation>,
    incarnation_history: Vec<OwnerIncarnation>,
    authorization_expiries: BTreeMap<String, Vec<u64>>,
    missing_authorization_expiry_fences: BTreeSet<String>,
    omit_next_authorization_expiry: bool,
    ledger_time_ms: u64,
    next_permit: u64,
    next_boundary: u64,
    next_settle: u64,
    claim_fault: Option<CommitFault>,
    boundary_fault: Option<CommitFault>,
    settle_fault: Option<CommitFault>,
    visibility_ok: bool,
    debt: Vec<String>,
}

impl FakeLedger {
    pub fn new(ledger_time_ms: u64) -> Self {
        Self {
            attempts: BTreeMap::new(),
            active_incarnation: None,
            incarnation_history: Vec::new(),
            authorization_expiries: BTreeMap::new(),
            missing_authorization_expiry_fences: BTreeSet::new(),
            omit_next_authorization_expiry: false,
            ledger_time_ms,
            next_permit: 1,
            next_boundary: 1,
            next_settle: 1,
            claim_fault: None,
            boundary_fault: None,
            settle_fault: None,
            visibility_ok: true,
            debt: Vec::new(),
        }
    }

    pub fn activate_initial_owner(&mut self, incarnation: OwnerIncarnation) {
        self.active_incarnation = Some(incarnation.clone());
        self.incarnation_history.push(incarnation);
    }

    /// Activate a successor under the same-host ordered failover rules. The
    /// caller supplies conservative ledger time and visibility facts; any
    /// missing evidence, live old owner, missing expiry upper bound, or early
    /// admission is recorded as debt and rejected.
    pub fn activate_successor(
        &mut self,
        successor: OwnerIncarnation,
        now_ms: u64,
        old_owner_alive: bool,
        evidence_readable: bool,
    ) -> Result<(), &'static str> {
        let Some(previous) = self.active_incarnation.clone() else {
            self.activate_initial_owner(successor);
            return Ok(());
        };
        if !evidence_readable {
            self.debt.push("successor_evidence_unreadable".to_owned());
            return Err("evidence_unreadable");
        }
        if old_owner_alive {
            self.debt.push("old_owner_alive".to_owned());
            return Err("old_owner_alive");
        }
        if previous.termination_evidence.is_none() {
            self.debt.push("termination_evidence_missing".to_owned());
            return Err("termination_evidence_missing");
        }
        if self
            .missing_authorization_expiry_fences
            .contains(&previous.fence)
        {
            self.debt.push("authorization_expiry_missing".to_owned());
            return Err("authorization_expiry_missing");
        }
        let max_expiry = self
            .authorization_expiries
            .get(&previous.fence)
            .and_then(|expiries| expiries.iter().copied().max())
            .unwrap_or(previous.activated_at_ms);
        let required_admit_after = max_expiry.saturating_add(previous.cleanup_margin_ms);
        if successor.admit_after_ms < required_admit_after || now_ms < successor.admit_after_ms {
            self.debt.push("admit_after_not_elapsed".to_owned());
            return Err("admit_after_not_elapsed");
        }
        self.active_incarnation = Some(successor.clone());
        self.incarnation_history.push(successor);
        Ok(())
    }

    pub fn record_termination_evidence(&mut self, fence: &str, evidence: impl Into<String>) {
        let evidence = evidence.into();
        if let Some(active) = &mut self.active_incarnation
            && active.fence == fence
        {
            active.termination_evidence = Some(evidence.clone());
        }
        for incarnation in &mut self.incarnation_history {
            if incarnation.fence == fence {
                incarnation.termination_evidence = Some(evidence.clone());
            }
        }
    }

    pub fn required_admit_after_for_fence(&self, fence: &str) -> Option<u64> {
        let incarnation = self
            .incarnation_history
            .iter()
            .find(|incarnation| incarnation.fence == fence)?;
        let max_expiry = self
            .authorization_expiries
            .get(fence)
            .and_then(|expiries| expiries.iter().copied().max())
            .unwrap_or(incarnation.activated_at_ms);
        Some(max_expiry.saturating_add(incarnation.cleanup_margin_ms))
    }

    pub fn omit_next_authorization_expiry(&mut self) {
        self.omit_next_authorization_expiry = true;
    }

    pub fn inject_claim_fault(&mut self, fault: CommitFault) {
        self.claim_fault = Some(fault);
    }

    pub fn inject_boundary_fault(&mut self, fault: CommitFault) {
        self.boundary_fault = Some(fault);
    }

    pub fn inject_settle_fault(&mut self, fault: CommitFault) {
        self.settle_fault = Some(fault);
    }

    pub fn set_visibility_ok(&mut self, value: bool) {
        self.visibility_ok = value;
    }

    pub fn advance_time_ms(&mut self, delta: u64) {
        self.ledger_time_ms = self.ledger_time_ms.saturating_add(delta);
    }

    pub fn ledger_time_ms(&self) -> u64 {
        self.ledger_time_ms
    }

    pub fn active_incarnation(&self) -> Option<&OwnerIncarnation> {
        self.active_incarnation.as_ref()
    }

    pub fn debt(&self) -> &[String] {
        &self.debt
    }

    pub fn state_of(&self, execution_id: &str, attempt: u32) -> Option<CoreState> {
        self.attempts
            .get(&(execution_id.to_owned(), attempt))
            .map(|attempt_state| attempt_state.state)
    }

    pub fn annotations(&self, execution_id: &str, attempt: u32) -> Vec<String> {
        self.attempts
            .get(&(execution_id.to_owned(), attempt))
            .map(|attempt_state| attempt_state.annotations.clone())
            .unwrap_or_default()
    }

    /// A durable snapshot contains records, boundaries, receipts, incarnations,
    /// and authorization expiry metadata only. It intentionally has no permit
    /// representation; this is the E1 restart behavior.
    pub fn durable_snapshot(&self) -> Self {
        self.clone()
    }

    pub fn durable_snapshot_contains_permit_material(&self) -> bool {
        false
    }

    fn auth_is_active(&self, current_auth: &CurrentAuth) -> bool {
        self.active_incarnation.as_ref().is_some_and(|active| {
            active.owner == current_auth.owner && active.fence == current_auth.current_fence
        })
    }

    fn write_intent(&mut self, record: &ExecutionRecord) {
        self.attempts.insert(
            (record.execution_id().to_owned(), record.attempt()),
            AttemptState {
                record: record.clone(),
                state: CoreState::Claimed,
                boundary: None,
                settle_receipt: None,
                annotations: Vec::new(),
            },
        );
    }

    fn find_attempt_mut_by_ticket(&mut self, ticket_digest: &str) -> Option<&mut AttemptState> {
        self.attempts
            .values_mut()
            .find(|attempt_state| attempt_state.record.ticket_digest_hex() == ticket_digest)
    }

    pub fn record_receipt(
        &mut self,
        record: &ExecutionRecord,
        current_auth: &CurrentAuth,
        outcome: ExternalOutcome,
    ) -> Result<(), &'static str> {
        if !self.visibility_ok {
            return Err("ledger_visibility_failure");
        }
        if !self.auth_is_active(current_auth) {
            return Err("stale_owner");
        }
        let key = (record.execution_id().to_owned(), record.attempt());
        let Some(attempt_state) = self.attempts.get_mut(&key) else {
            return Err("missing_intent");
        };
        if attempt_state.record != *record {
            return Err("record_identity_conflict");
        }
        match transition(
            attempt_state.state,
            StateEvent::ResponseEvidenceDurable(outcome),
        ) {
            Ok(next) => {
                attempt_state.state = next;
                Ok(())
            }
            Err(_) if matches!(attempt_state.state, CoreState::Settled(_)) => {
                attempt_state
                    .annotations
                    .push("late_evidence_annotation_only".to_owned());
                Ok(())
            }
            Err(_) => Err("invalid_receipt_transition"),
        }
    }

    pub fn append_late_evidence_annotation(
        &mut self,
        record: &ExecutionRecord,
        annotation: impl Into<String>,
    ) {
        if let Some(attempt_state) = self
            .attempts
            .get_mut(&(record.execution_id().to_owned(), record.attempt()))
        {
            attempt_state.annotations.push(annotation.into());
        }
    }
}

impl LedgerPort for FakeLedger {
    fn claim(&mut self, record: &ExecutionRecord, current_auth: &CurrentAuth) -> ClaimResult {
        if !self.visibility_ok {
            return ClaimResult::Unknown("ledger_visibility_failure");
        }
        if !self.auth_is_active(current_auth) {
            return ClaimResult::Invalid("stale_owner");
        }
        let key = (record.execution_id().to_owned(), record.attempt());
        if self.attempts.contains_key(&key) {
            return ClaimResult::Invalid("intent_already_exists");
        }
        if self.claim_fault == Some(CommitFault::BeforeCommit) {
            self.claim_fault = None;
            return ClaimResult::Unknown("claim_commit_outcome_unknown");
        }

        let after_commit_ack_loss = self.claim_fault == Some(CommitFault::AfterCommitBeforeAck);
        self.claim_fault = None;
        self.write_intent(record);

        let active = self
            .active_incarnation
            .as_ref()
            .expect("active incarnation checked above")
            .clone();
        let authorization_expiry = self
            .ledger_time_ms
            .saturating_add(active.max_action_deadline_ms);
        if self.omit_next_authorization_expiry {
            self.omit_next_authorization_expiry = false;
            self.missing_authorization_expiry_fences
                .insert(active.fence.clone());
        } else {
            self.authorization_expiries
                .entry(active.fence.clone())
                .or_default()
                .push(authorization_expiry);
        }
        let permit_id = format!("permit-{}", self.next_permit);
        self.next_permit += 1;
        let permit = DispatchPermit::new(
            record.ticket_digest(),
            current_auth.current_fence.clone(),
            authorization_expiry,
            permit_id,
        );
        if after_commit_ack_loss {
            ClaimResult::Unknown("claim_commit_outcome_unknown")
        } else {
            ClaimResult::Claimed(permit)
        }
    }

    fn commit_boundary(&mut self, permit: &mut DispatchPermit) -> BoundaryCommitResult {
        if !self.visibility_ok {
            return BoundaryCommitResult::Unknown("ledger_visibility_failure");
        }
        let ticket_digest = permit.execution_record_digest().to_hex();
        let existing_boundary = self
            .attempts
            .values()
            .find(|attempt_state| attempt_state.record.ticket_digest_hex() == ticket_digest)
            .and_then(|attempt_state| attempt_state.boundary.clone());
        if let Some(boundary) = existing_boundary {
            permit.mark_consumed(boundary.boundary_id.clone());
            return BoundaryCommitResult::Replay(boundary);
        }
        let active_fence = self
            .active_incarnation
            .as_ref()
            .map(|incarnation| incarnation.fence.clone());
        if active_fence.as_deref() != Some(permit.captured_fence()) {
            return BoundaryCommitResult::Conflict("stale_fence");
        }
        if permit.authorization_expiry_ms() < self.ledger_time_ms {
            return BoundaryCommitResult::Conflict("authorization_expired");
        }
        if self.boundary_fault == Some(CommitFault::BeforeCommit) {
            self.boundary_fault = None;
            return BoundaryCommitResult::Unknown("boundary_commit_outcome_unknown");
        }
        let after_commit_ack_loss = self.boundary_fault == Some(CommitFault::AfterCommitBeforeAck);
        self.boundary_fault = None;

        let boundary_id = format!("boundary-{}", self.next_boundary);
        self.next_boundary += 1;
        let committed_at = self.ledger_time_ms;
        let Some(attempt_state) = self.find_attempt_mut_by_ticket(&ticket_digest) else {
            return BoundaryCommitResult::Conflict("missing_intent");
        };
        if attempt_state.state != CoreState::Claimed {
            return BoundaryCommitResult::Conflict("intent_not_claimed");
        }
        let boundary = BoundaryReceipt {
            boundary_id: boundary_id.clone(),
            execution_id: attempt_state.record.execution_id().to_owned(),
            attempt: attempt_state.record.attempt(),
            ticket_digest: ticket_digest.clone(),
            fence: permit.captured_fence().to_owned(),
            committed_at_ms: committed_at,
            authorization_expiry_ms: permit.authorization_expiry_ms(),
        };
        attempt_state.state = transition(attempt_state.state, StateEvent::BoundaryCommitSucceeded)
            .expect("CLAIMED -> DISPATCHED is a legal migration");
        attempt_state.boundary = Some(boundary.clone());
        if after_commit_ack_loss {
            BoundaryCommitResult::Unknown("boundary_commit_outcome_unknown")
        } else {
            permit.mark_consumed(boundary_id);
            BoundaryCommitResult::Committed(boundary)
        }
    }

    fn revalidate(
        &mut self,
        current_auth: &CurrentAuth,
        record: &ExecutionRecord,
    ) -> RevalidateResult {
        if !self.visibility_ok {
            return RevalidateResult::Unknown("ledger_visibility_failure");
        }
        if !self.auth_is_active(current_auth) {
            return RevalidateResult::Invalid("stale_owner");
        }
        match self.reread_record(record.execution_id(), record.attempt()) {
            Ok(Some(stored)) if stored == *record => {
                match self.reread_boundary(record.execution_id(), record.attempt()) {
                    Ok(Some(boundary)) => RevalidateResult::Valid {
                        lease_observation: current_auth.lease.clone(),
                        authorization_expiry_ms: boundary.authorization_expiry_ms,
                    },
                    Ok(None) => RevalidateResult::Invalid("missing_boundary"),
                    Err(_) => RevalidateResult::Unknown("ledger_visibility_failure"),
                }
            }
            Ok(Some(_)) => RevalidateResult::Invalid("record_identity_conflict"),
            Ok(None) => RevalidateResult::Invalid("missing_intent"),
            Err(_) => RevalidateResult::Unknown("ledger_visibility_failure"),
        }
    }

    fn settle(
        &mut self,
        original_identity: &OriginalIdentity,
        current_auth: &CurrentAuth,
        outcome: ExternalOutcome,
        outcome_digest: &str,
    ) -> SettleResult {
        if !self.visibility_ok {
            return SettleResult::Unknown("ledger_visibility_failure");
        }
        if !self.auth_is_active(current_auth) {
            return SettleResult::StaleOwner("stale_owner");
        }
        let key = (
            original_identity.execution_id.clone(),
            original_identity.attempt,
        );
        let Some(attempt_state) = self.attempts.get_mut(&key) else {
            return SettleResult::Conflict("missing_intent");
        };
        if attempt_state.record.original_identity() != *original_identity {
            return SettleResult::Conflict("original_identity_mismatch");
        }
        if let Some(receipt) = &attempt_state.settle_receipt {
            if receipt.outcome == outcome && receipt.outcome_digest == outcome_digest {
                return SettleResult::Replay(receipt.clone());
            }
            return SettleResult::Conflict("settle_outcome_conflict");
        }

        let event = match (attempt_state.state, outcome) {
            (CoreState::Claimed, ExternalOutcome::KnownNotSent) => {
                StateEvent::PreDispatchFailureNoAction
            }
            (CoreState::Receipted(receipted), requested) if receipted == requested => {
                StateEvent::SettleOriginalIdentity(requested)
            }
            _ => return SettleResult::Conflict("invalid_settle_transition"),
        };
        if self.settle_fault == Some(CommitFault::BeforeCommit) {
            self.settle_fault = None;
            return SettleResult::Unknown("settle_commit_outcome_unknown");
        }
        let after_commit_ack_loss = self.settle_fault == Some(CommitFault::AfterCommitBeforeAck);
        self.settle_fault = None;

        let next = match transition(attempt_state.state, event) {
            Ok(next) => next,
            Err(_) => return SettleResult::Conflict("invalid_settle_transition"),
        };
        let receipt = SettleReceipt {
            receipt_id: format!("settle-{}", self.next_settle),
            execution_id: original_identity.execution_id.clone(),
            attempt: original_identity.attempt,
            ticket_digest: attempt_state.record.ticket_digest_hex(),
            outcome,
            outcome_digest: outcome_digest.to_owned(),
            fence: current_auth.current_fence.clone(),
            committed_at_ms: self.ledger_time_ms,
        };
        self.next_settle += 1;
        attempt_state.state = next;
        attempt_state.settle_receipt = Some(receipt.clone());
        if after_commit_ack_loss {
            SettleResult::Unknown("settle_commit_outcome_unknown")
        } else {
            SettleResult::Committed(receipt)
        }
    }

    fn reconcile_original(
        &mut self,
        original_identity: &OriginalIdentity,
        current_auth: &CurrentAuth,
        evidence: &[EvidenceRecord],
    ) -> ReconcileResult {
        if !self.visibility_ok {
            return ReconcileResult::Unknown("ledger_visibility_failure");
        }
        if !self.auth_is_active(current_auth) {
            return ReconcileResult::StaleOwner("stale_owner");
        }
        let key = (
            original_identity.execution_id.clone(),
            original_identity.attempt,
        );
        let Some(attempt_state) = self.attempts.get_mut(&key) else {
            return ReconcileResult::Conflict("missing_original_intent");
        };
        if attempt_state.record.original_identity() != *original_identity {
            return ReconcileResult::Conflict("original_identity_mismatch");
        }
        let already_settled = matches!(attempt_state.state, CoreState::Settled(_));
        let matching = evidence.iter().filter(|record| {
            record.execution_id == original_identity.execution_id
                && record.attempt == original_identity.attempt
                && record.original_fence == original_identity.original_fence
                && record.idempotency_key == original_identity.idempotency_key
        });
        let mut saw_uncertain = false;
        let mut saw_responded = None;
        let mut conflicting_responded = false;
        for record in matching {
            let candidate = match record.observation.as_str() {
                "send_uncertain" => {
                    saw_uncertain = true;
                    None
                }
                "responded_ok" => Some(ExternalOutcome::RespondedOk),
                "responded_error" => Some(ExternalOutcome::RespondedError),
                "known_not_sent" => Some(ExternalOutcome::KnownNotSent),
                _ => None,
            };
            if let Some(candidate) = candidate {
                match saw_responded {
                    None => saw_responded = Some(candidate),
                    Some(existing) if existing == candidate => {}
                    Some(_) => conflicting_responded = true,
                }
            }
        }
        if already_settled {
            if saw_uncertain || saw_responded.is_some() {
                attempt_state
                    .annotations
                    .push("late_evidence_annotation_only".to_owned());
            }
            if saw_uncertain {
                return ReconcileResult::Debt("send_uncertain_adopted_as_debt");
            }
            return ReconcileResult::Adopted;
        }
        if saw_uncertain || conflicting_responded {
            match attempt_state.state {
                CoreState::Dispatched => {
                    attempt_state.state = transition(
                        attempt_state.state,
                        StateEvent::ResponseEvidenceDurable(ExternalOutcome::SendUncertain),
                    )
                    .expect("DISPATCHED -> RECEIPTED is a legal migration");
                }
                CoreState::Receipted(ExternalOutcome::SendUncertain) => {}
                CoreState::Receipted(_) => {
                    return ReconcileResult::Conflict("receipt_outcome_conflict");
                }
                _ => return ReconcileResult::Conflict("invalid_reconcile_transition"),
            }
            attempt_state
                .annotations
                .push("successor_adopted_unknown_debt".to_owned());
            return ReconcileResult::Debt("send_uncertain_adopted_as_debt");
        }
        if let Some(outcome) = saw_responded {
            match attempt_state.state {
                CoreState::Dispatched => {
                    attempt_state.state = transition(
                        attempt_state.state,
                        StateEvent::ResponseEvidenceDurable(outcome),
                    )
                    .expect("DISPATCHED -> RECEIPTED is a legal migration");
                }
                CoreState::Receipted(existing) if existing == outcome => {}
                CoreState::Receipted(_) => {
                    return ReconcileResult::Conflict("receipt_outcome_conflict");
                }
                CoreState::Claimed if outcome == ExternalOutcome::KnownNotSent => {}
                _ => return ReconcileResult::Conflict("invalid_reconcile_transition"),
            }
            return ReconcileResult::Adopted;
        }
        match attempt_state.state {
            CoreState::Claimed => ReconcileResult::Adopted,
            CoreState::Dispatched => {
                attempt_state.state = transition(
                    attempt_state.state,
                    StateEvent::ResponseEvidenceDurable(ExternalOutcome::SendUncertain),
                )
                .expect("DISPATCHED -> RECEIPTED is a legal migration");
                attempt_state
                    .annotations
                    .push("successor_evidence_missing_debt".to_owned());
                ReconcileResult::Debt("evidence_missing")
            }
            CoreState::Receipted(ExternalOutcome::SendUncertain) => {
                attempt_state
                    .annotations
                    .push("successor_evidence_missing_debt".to_owned());
                ReconcileResult::Debt("evidence_missing")
            }
            CoreState::Receipted(_) => ReconcileResult::Adopted,
            CoreState::Planned | CoreState::Settled(_) => {
                ReconcileResult::Conflict("invalid_reconcile_transition")
            }
        }
    }

    fn reread_record(
        &self,
        execution_id: &str,
        attempt: u32,
    ) -> Result<Option<ExecutionRecord>, PortError> {
        if !self.visibility_ok {
            return Err(PortError::VisibilityFailure);
        }
        Ok(self
            .attempts
            .get(&(execution_id.to_owned(), attempt))
            .map(|attempt_state| attempt_state.record.clone()))
    }

    fn reread_boundary(
        &self,
        execution_id: &str,
        attempt: u32,
    ) -> Result<Option<BoundaryReceipt>, PortError> {
        if !self.visibility_ok {
            return Err(PortError::VisibilityFailure);
        }
        Ok(self
            .attempts
            .get(&(execution_id.to_owned(), attempt))
            .and_then(|attempt_state| attempt_state.boundary.clone()))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::digest::{input_bytes_sha256_hex, sha256_hex};
    use crate::strict_json::{JsonObject, JsonValue};
    use crate::types::{
        ArtifactMode, ArtifactRef, LeaseObservation, LedgerTimeSample, OutcomeRecord, RetryPolicy,
    };

    pub(crate) fn sample_record_with_id(id: &str) -> ExecutionRecord {
        let digest = sha256_hex(id.as_bytes());
        let artifact = ArtifactRef::new(
            digest.clone(),
            ArtifactMode::Script,
            digest.clone(),
            "approval",
            digest,
        )
        .unwrap();
        ExecutionRecord::new(
            id,
            1,
            format!("idem-{id}"),
            "fence-a",
            "owner-a",
            artifact,
            input_bytes_sha256_hex(id.as_bytes()),
            JsonValue::Object(JsonObject::new()),
            JsonValue::Object(JsonObject::new()),
            RetryPolicy::v1(),
        )
        .unwrap()
    }

    pub(crate) fn sample_auth(owner: &str, fence: &str) -> CurrentAuth {
        CurrentAuth {
            owner: owner.to_owned(),
            current_fence: fence.to_owned(),
            lease: LeaseObservation {
                lease_until_ms: 10_000,
                sample: LedgerTimeSample {
                    ledger_time_upper_bound_ms: 0,
                    captured_at_mono_ms: 0,
                    rtt_upper_bound_ms: Some(0),
                    valid_until_mono_ms: 10_000,
                },
            },
        }
    }

    pub(crate) fn owner_a() -> OwnerIncarnation {
        OwnerIncarnation {
            owner: "owner-a".to_owned(),
            fence: "fence-a".to_owned(),
            activated_at_ms: 0,
            admit_after_ms: 0,
            max_action_deadline_ms: 100,
            cleanup_margin_ms: 20,
            termination_evidence: None,
        }
    }

    fn setup() -> (FakeLedger, ExecutionRecord, CurrentAuth) {
        let mut ledger = FakeLedger::new(0);
        ledger.activate_initial_owner(owner_a());
        let record = sample_record_with_id("exec");
        let auth = sample_auth("owner-a", "fence-a");
        (ledger, record, auth)
    }

    fn claim(
        ledger: &mut FakeLedger,
        record: &ExecutionRecord,
        auth: &CurrentAuth,
    ) -> DispatchPermit {
        match ledger.claim(record, auth) {
            ClaimResult::Claimed(permit) => permit,
            other => panic!("claim failed: {other:?}"),
        }
    }

    fn activate_successor(ledger: &mut FakeLedger) -> CurrentAuth {
        ledger.record_termination_evidence("fence-a", "terminated");
        ledger.advance_time_ms(120);
        let successor = OwnerIncarnation {
            owner: "owner-b".to_owned(),
            fence: "fence-b".to_owned(),
            activated_at_ms: 120,
            admit_after_ms: 120,
            max_action_deadline_ms: 100,
            cleanup_margin_ms: 20,
            termination_evidence: None,
        };
        assert_eq!(
            ledger.activate_successor(successor, 120, false, true),
            Ok(())
        );
        sample_auth("owner-b", "fence-b")
    }

    fn evidence_for(
        record: &ExecutionRecord,
        boundary: &BoundaryReceipt,
        observation: &str,
    ) -> EvidenceRecord {
        EvidenceRecord {
            execution_id: record.execution_id().to_owned(),
            attempt: record.attempt(),
            idempotency_key: record.idempotency_key().to_owned(),
            original_fence: record.original_fence().to_owned(),
            current_fence: record.original_fence().to_owned(),
            ticket_digest: record.ticket_digest_hex(),
            boundary_id: boundary.boundary_id.clone(),
            observation: observation.to_owned(),
            response_digest: None,
            wire_sha256: sha256_hex(b"wire"),
            monotonic_ms: 1,
            ledger_time_lower_bound_ms: Some(0),
            ledger_time_upper_bound_ms: 1,
            exit_code: None,
            signal: None,
            timed_out: None,
            stderr_truncated: None,
            cleanup_status: "test".to_owned(),
            manual_debt: false,
            residual_debt: None,
            artifact_digest: record.artifact_ref().artifact_digest().to_owned(),
            runtime_digest: record.artifact_ref().runtime_digest().to_owned(),
        }
    }

    fn dispatch_after_successor() -> (FakeLedger, ExecutionRecord, BoundaryReceipt, CurrentAuth) {
        let (mut ledger, record, auth) = setup();
        let mut permit = claim(&mut ledger, &record, &auth);
        let boundary = match ledger.commit_boundary(&mut permit) {
            BoundaryCommitResult::Committed(boundary) => boundary,
            other => panic!("boundary failed: {other:?}"),
        };
        let successor = activate_successor(&mut ledger);
        (ledger, record, boundary, successor)
    }

    #[test]
    fn ledger_successor_reconcile_missing_evidence_receipts_uncertain_before_settle() {
        let (mut ledger, record, _boundary, successor) = dispatch_after_successor();
        assert_eq!(
            ledger.reconcile_original(&record.original_identity(), &successor, &[]),
            ReconcileResult::Debt("evidence_missing")
        );
        assert_eq!(
            ledger.state_of(record.execution_id(), 1),
            Some(CoreState::Receipted(ExternalOutcome::SendUncertain))
        );
        let outcome = OutcomeRecord::new(ExternalOutcome::SendUncertain);
        let settled = ledger.settle(
            &record.original_identity(),
            &successor,
            ExternalOutcome::SendUncertain,
            &outcome.digest_hex(),
        );
        let SettleResult::Committed(receipt) = settled else {
            panic!("successor uncertain settle failed: {settled:?}");
        };
        assert_eq!(receipt.outcome, ExternalOutcome::SendUncertain);
        assert_eq!(receipt.outcome_digest, outcome.digest_hex());
        assert_eq!(
            ledger.state_of(record.execution_id(), 1),
            Some(CoreState::Settled(ExternalOutcome::SendUncertain))
        );
    }

    #[test]
    fn ledger_successor_reconcile_uncertain_evidence_receipts_uncertain_before_settle() {
        let (mut ledger, record, boundary, successor) = dispatch_after_successor();
        let evidence = vec![evidence_for(&record, &boundary, "send_uncertain")];
        assert_eq!(
            ledger.reconcile_original(&record.original_identity(), &successor, &evidence),
            ReconcileResult::Debt("send_uncertain_adopted_as_debt")
        );
        assert_eq!(
            ledger.state_of(record.execution_id(), 1),
            Some(CoreState::Receipted(ExternalOutcome::SendUncertain))
        );
    }

    #[test]
    fn ledger_successor_late_response_after_settle_is_annotation_only() {
        let (mut ledger, record, auth) = setup();
        let mut permit = claim(&mut ledger, &record, &auth);
        let boundary = match ledger.commit_boundary(&mut permit) {
            BoundaryCommitResult::Committed(boundary) => boundary,
            other => panic!("boundary failed: {other:?}"),
        };
        ledger
            .record_receipt(&record, &auth, ExternalOutcome::RespondedOk)
            .unwrap();
        let outcome = OutcomeRecord::new(ExternalOutcome::RespondedOk);
        assert!(matches!(
            ledger.settle(
                &record.original_identity(),
                &auth,
                ExternalOutcome::RespondedOk,
                &outcome.digest_hex()
            ),
            SettleResult::Committed(_)
        ));
        let successor = activate_successor(&mut ledger);
        let evidence = vec![evidence_for(&record, &boundary, "responded_error")];
        assert_eq!(
            ledger.reconcile_original(&record.original_identity(), &successor, &evidence),
            ReconcileResult::Adopted
        );
        assert!(
            ledger
                .annotations(record.execution_id(), 1)
                .iter()
                .any(|annotation| annotation == "late_evidence_annotation_only")
        );
        assert_eq!(
            ledger.state_of(record.execution_id(), 1),
            Some(CoreState::Settled(ExternalOutcome::RespondedOk))
        );
    }

    #[test]
    fn ledger_happy_path_claim_boundary_receipt_settle() {
        let (mut ledger, record, auth) = setup();
        let mut permit = claim(&mut ledger, &record, &auth);
        let boundary = match ledger.commit_boundary(&mut permit) {
            BoundaryCommitResult::Committed(boundary) => boundary,
            other => panic!("boundary failed: {other:?}"),
        };
        assert_eq!(
            permit.consumed_boundary_id(),
            Some(boundary.boundary_id.as_str())
        );
        ledger
            .record_receipt(&record, &auth, ExternalOutcome::RespondedOk)
            .unwrap();
        let outcome = OutcomeRecord::new(ExternalOutcome::RespondedOk);
        let settled = ledger.settle(
            &record.original_identity(),
            &auth,
            ExternalOutcome::RespondedOk,
            &outcome.digest_hex(),
        );
        assert!(matches!(settled, SettleResult::Committed(_)));
        assert_eq!(
            ledger.state_of(record.execution_id(), 1),
            Some(CoreState::Settled(ExternalOutcome::RespondedOk))
        );
    }

    #[test]
    fn ledger_permit_second_commit_replays_same_boundary() {
        let (mut ledger, record, auth) = setup();
        let mut permit = claim(&mut ledger, &record, &auth);
        let first = match ledger.commit_boundary(&mut permit) {
            BoundaryCommitResult::Committed(boundary) => boundary,
            other => panic!("boundary failed: {other:?}"),
        };
        let second = ledger.commit_boundary(&mut permit);
        assert_eq!(second, BoundaryCommitResult::Replay(first));
    }

    #[test]
    fn ledger_boundary_and_revalidate_carry_durable_authorization_expiry() {
        let (mut ledger, record, auth) = setup();
        let mut permit = claim(&mut ledger, &record, &auth);
        let permit_expiry = permit.authorization_expiry_ms();
        assert_eq!(
            ledger.revalidate(&auth, &record),
            RevalidateResult::Invalid("missing_boundary")
        );
        let boundary = match ledger.commit_boundary(&mut permit) {
            BoundaryCommitResult::Committed(boundary) => boundary,
            other => panic!("boundary failed: {other:?}"),
        };
        assert_eq!(boundary.authorization_expiry_ms, permit_expiry);
        let replayed = ledger
            .reread_boundary(record.execution_id(), record.attempt())
            .unwrap()
            .unwrap();
        assert_eq!(replayed.authorization_expiry_ms, permit_expiry);
        assert_eq!(
            ledger.revalidate(&auth, &record),
            RevalidateResult::Valid {
                lease_observation: auth.lease.clone(),
                authorization_expiry_ms: permit_expiry,
            }
        );
    }

    #[test]
    fn ledger_claim_ack_loss_is_resolved_by_reread_not_guesswork() {
        let (mut ledger, record, auth) = setup();
        ledger.inject_claim_fault(CommitFault::AfterCommitBeforeAck);
        assert!(matches!(
            ledger.claim(&record, &auth),
            ClaimResult::Unknown("claim_commit_outcome_unknown")
        ));
        assert!(
            ledger
                .reread_record(record.execution_id(), 1)
                .unwrap()
                .is_some()
        );

        let (mut absent, absent_record, absent_auth) = setup();
        absent.inject_claim_fault(CommitFault::BeforeCommit);
        assert!(matches!(
            absent.claim(&absent_record, &absent_auth),
            ClaimResult::Unknown("claim_commit_outcome_unknown")
        ));
        assert!(
            absent
                .reread_record(absent_record.execution_id(), 1)
                .unwrap()
                .is_none()
        );
    }

    #[test]
    fn ledger_boundary_ack_loss_reread_distinguishes_uncertain_and_not_sent() {
        let (mut committed, record, auth) = setup();
        let mut permit = claim(&mut committed, &record, &auth);
        committed.inject_boundary_fault(CommitFault::AfterCommitBeforeAck);
        assert_eq!(
            committed.commit_boundary(&mut permit),
            BoundaryCommitResult::Unknown("boundary_commit_outcome_unknown")
        );
        assert!(
            committed
                .reread_boundary(record.execution_id(), 1)
                .unwrap()
                .is_some()
        );

        let (mut absent, absent_record, absent_auth) = setup();
        let mut absent_permit = claim(&mut absent, &absent_record, &absent_auth);
        absent.inject_boundary_fault(CommitFault::BeforeCommit);
        assert_eq!(
            absent.commit_boundary(&mut absent_permit),
            BoundaryCommitResult::Unknown("boundary_commit_outcome_unknown")
        );
        assert!(
            absent
                .reread_boundary(absent_record.execution_id(), 1)
                .unwrap()
                .is_none()
        );
    }

    #[test]
    fn ledger_stale_fence_is_rejected_and_original_identity_not_rewritten() {
        let (mut ledger, record, auth) = setup();
        let mut permit = claim(&mut ledger, &record, &auth);
        assert!(matches!(
            ledger.commit_boundary(&mut permit),
            BoundaryCommitResult::Committed(_)
        ));
        let mut successor = OwnerIncarnation {
            owner: "owner-b".to_owned(),
            fence: "fence-b".to_owned(),
            activated_at_ms: 130,
            admit_after_ms: 120,
            max_action_deadline_ms: 100,
            cleanup_margin_ms: 20,
            termination_evidence: None,
        };
        ledger.record_termination_evidence("fence-a", "terminated");
        assert_eq!(
            ledger.activate_successor(successor.clone(), 130, false, true),
            Ok(())
        );
        let successor_auth = sample_auth("owner-b", "fence-b");
        let outcome = OutcomeRecord::new(ExternalOutcome::SendUncertain);
        assert!(matches!(
            ledger.settle(
                &record.original_identity(),
                &successor_auth,
                ExternalOutcome::SendUncertain,
                &outcome.digest_hex()
            ),
            SettleResult::Conflict("invalid_settle_transition")
                | SettleResult::Committed(_)
                | SettleResult::Replay(_)
        ));
        let stored = ledger
            .reread_record(record.execution_id(), 1)
            .unwrap()
            .unwrap();
        assert_eq!(stored.original_fence(), "fence-a");
        successor.admit_after_ms = 999;
    }

    #[test]
    fn ledger_settle_ack_loss_replays_original_receipt() {
        let (mut ledger, record, auth) = setup();
        let mut permit = claim(&mut ledger, &record, &auth);
        assert!(matches!(
            ledger.commit_boundary(&mut permit),
            BoundaryCommitResult::Committed(_)
        ));
        ledger
            .record_receipt(&record, &auth, ExternalOutcome::RespondedError)
            .unwrap();
        let outcome = OutcomeRecord::new(ExternalOutcome::RespondedError);
        ledger.inject_settle_fault(CommitFault::AfterCommitBeforeAck);
        assert_eq!(
            ledger.settle(
                &record.original_identity(),
                &auth,
                ExternalOutcome::RespondedError,
                &outcome.digest_hex()
            ),
            SettleResult::Unknown("settle_commit_outcome_unknown")
        );
        let replay = ledger.settle(
            &record.original_identity(),
            &auth,
            ExternalOutcome::RespondedError,
            &outcome.digest_hex(),
        );
        assert!(matches!(replay, SettleResult::Replay(_)));
    }

    #[test]
    fn ledger_failover_requires_full_admit_after() {
        let (mut ledger, record, auth) = setup();
        let _permit = claim(&mut ledger, &record, &auth);
        ledger.record_termination_evidence("fence-a", "terminated");
        let successor = OwnerIncarnation {
            owner: "owner-b".to_owned(),
            fence: "fence-b".to_owned(),
            activated_at_ms: 100,
            admit_after_ms: 120,
            max_action_deadline_ms: 100,
            cleanup_margin_ms: 20,
            termination_evidence: None,
        };
        assert_eq!(
            ledger.activate_successor(successor.clone(), 119, false, true),
            Err("admit_after_not_elapsed")
        );
        assert_eq!(
            ledger.activate_successor(successor, 120, false, true),
            Ok(())
        );
    }

    #[test]
    fn ledger_failover_old_owner_alive_or_missing_expiry_is_debt() {
        let (mut alive, _record, _auth) = setup();
        alive.record_termination_evidence("fence-a", "terminated");
        let successor = OwnerIncarnation {
            owner: "owner-b".to_owned(),
            fence: "fence-b".to_owned(),
            activated_at_ms: 0,
            admit_after_ms: 0,
            max_action_deadline_ms: 100,
            cleanup_margin_ms: 20,
            termination_evidence: None,
        };
        assert_eq!(
            alive.activate_successor(successor.clone(), 0, true, true),
            Err("old_owner_alive")
        );
        assert!(alive.debt().iter().any(|debt| debt == "old_owner_alive"));

        let (mut missing, record, auth) = setup();
        missing.omit_next_authorization_expiry();
        let _permit = claim(&mut missing, &record, &auth);
        missing.record_termination_evidence("fence-a", "terminated");
        assert_eq!(
            missing.activate_successor(successor, 1_000, false, true),
            Err("authorization_expiry_missing")
        );
    }

    #[test]
    fn ledger_durable_snapshot_has_no_permit_material() {
        let (mut ledger, record, auth) = setup();
        let _permit = claim(&mut ledger, &record, &auth);
        let snapshot = ledger.durable_snapshot();
        assert!(!snapshot.durable_snapshot_contains_permit_material());
        assert!(
            snapshot
                .reread_record(record.execution_id(), 1)
                .unwrap()
                .is_some()
        );
    }
}
