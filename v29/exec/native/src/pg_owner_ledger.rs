//! An independent PostgreSQL-backed `LedgerPort`.
//!
//! "Independent" is the point: this implementation issues its own permits through the
//! declared custody authority (`core_custody::issue_permit`) and consumes them through
//! `core_custody::consume_permit`. It does **not** delegate to an inner ledger, and it
//! does not reach for `DispatchPermit::new`, which stays crate-private.
//!
//! Every durable operation is a callback into Python, so this crate still links no
//! database driver and the single-loader rule holds.

use v25_core::ports::{
    BoundaryCommitResult, ClaimResult, LedgerPort, PortError, ReconcileResult, RevalidateResult,
    SettleResult,
};
use v25_core::types::{
    BoundaryReceipt, CurrentAuth, DispatchPermit, EvidenceRecord, LeaseObservation,
    OriginalIdentity, SettleReceipt,
};

use v25_core::core_custody::{consume_permit, issue_permit};
use crate::pg_ledger::{LedgerCall, Step};

pub const OP_CLAIM_CORE: u32 = 20;
pub const OP_BOUNDARY_CORE: u32 = 21;
pub const OP_REVALIDATE: u32 = 22;
pub const OP_SETTLE: u32 = 23;
pub const OP_RECONCILE: u32 = 24;
pub const OP_REREAD_RECORD: u32 = 25;
pub const OP_REREAD_BOUNDARY: u32 = 26;

/// The wire answer for one durable operation.
struct Reply {
    step: Step,
    body: String,
}

fn call(callback: LedgerCall, op: u32, request: &str) -> Reply {
    let mut buffer = [0u8; 8192];
    let code = callback(op, request.as_ptr(), request.len(), buffer.as_mut_ptr(), buffer.len());
    let length = if code >= 0 { code as usize } else { 0 };
    let body = if length == 0 {
        String::new()
    } else {
        String::from_utf8_lossy(&buffer[..length.min(buffer.len())]).into_owned()
    };
    let step = if code >= 0 {
        Step::Committed
    } else {
        match code {
            -2 => Step::Conflict,
            -3 => Step::Unknown,
            _ => Step::Refused,
        }
    };
    Reply { step, body }
}

/// Field accessor for the fixed `\x1f`-separated wire form.
fn field<'a>(body: &'a str, index: usize) -> &'a str {
    body.split('\u{1f}').nth(index).unwrap_or("")
}

/// A `LedgerPort` that owns permit issuance.
pub struct PgOwnerLedger {
    callback: LedgerCall,
    /// The execution this port claimed. The permit carries no execution id — it is
    /// deliberately opaque — so the port remembers what it claimed and names it at
    /// boundary time.
    claimed: Option<(String, String)>,
}

impl PgOwnerLedger {
    pub fn new(callback: LedgerCall) -> Self {
        PgOwnerLedger { callback, claimed: None }
    }
}

impl LedgerPort for PgOwnerLedger {
    fn claim(
        &mut self,
        record: &v25_core::types::ExecutionRecord,
        current_auth: &CurrentAuth,
    ) -> ClaimResult {
        let request = format!(
            "{}\u{1f}{}\u{1f}{}",
            record.idempotency_key(),
            record.execution_id(),
            current_auth.current_fence
        );
        let reply = call(self.callback, OP_CLAIM_CORE, &request);
        match reply.step {
            Step::Committed => {
                // The permit is issued HERE, by this implementation, from the fields the
                // core reports for the execution it just claimed.
                let permit_id = field(&reply.body, 0);
                let fence = field(&reply.body, 1);
                let expiry: u64 = field(&reply.body, 2).parse().unwrap_or(0);
                self.claimed = Some((record.execution_id().to_string(), record.ticket_digest().to_hex()));
                match issue_permit(record.ticket_digest(), fence, expiry, permit_id) {
                    Ok(permit) => ClaimResult::Claimed(permit),
                    Err(_) => ClaimResult::Invalid("permit_already_issued"),
                }
            }
            Step::Conflict => ClaimResult::Invalid("claim_conflict"),
            Step::Unknown => ClaimResult::Unknown("claim_unknown"),
            Step::Refused => ClaimResult::Invalid("claim_refused"),
        }
    }

    fn commit_boundary(&mut self, permit: &mut DispatchPermit) -> BoundaryCommitResult {
        let (execution_id, ticket_digest) = match &self.claimed {
            Some((execution_id, ticket)) => (execution_id.clone(), ticket.clone()),
            None => (String::new(), permit.execution_record_digest().to_hex()),
        };
        let request = format!(
            "{}\u{1f}{}\u{1f}{}\u{1f}{}",
            permit.permit_id(),
            execution_id,
            ticket_digest,
            permit.captured_fence()
        );
        let reply = call(self.callback, OP_BOUNDARY_CORE, &request);
        match reply.step {
            Step::Committed => {
                let boundary_id = field(&reply.body, 0).to_string();
                // Consuming through the authority returns the original boundary when the
                // permit was already consumed, which is the replay case.
                match consume_permit(permit, &boundary_id) {
                    Some(original) => BoundaryCommitResult::Replay(BoundaryReceipt {
                        boundary_id: original,
                        execution_id: field(&reply.body, 1).to_string(),
                        attempt: field(&reply.body, 2).parse().unwrap_or(0),
                        ticket_digest: field(&reply.body, 3).to_string(),
                        fence: permit.captured_fence().to_string(),
                        committed_at_ms: field(&reply.body, 4).parse().unwrap_or(0),
                        authorization_expiry_ms: permit.authorization_expiry_ms(),
                    }),
                    None => BoundaryCommitResult::Committed(BoundaryReceipt {
                        boundary_id: boundary_id.clone(),
                        execution_id: field(&reply.body, 1).to_string(),
                        attempt: field(&reply.body, 2).parse().unwrap_or(0),
                        ticket_digest: field(&reply.body, 3).to_string(),
                        fence: permit.captured_fence().to_string(),
                        committed_at_ms: field(&reply.body, 4).parse().unwrap_or(0),
                        authorization_expiry_ms: permit.authorization_expiry_ms(),
                    }),
                }
            }
            Step::Conflict => BoundaryCommitResult::Conflict("boundary_conflict"),
            Step::Unknown => BoundaryCommitResult::Unknown("boundary_unknown"),
            Step::Refused => BoundaryCommitResult::Conflict("boundary_refused"),
        }
    }

    fn revalidate(&mut self, current_auth: &CurrentAuth, record: &v25_core::types::ExecutionRecord) -> RevalidateResult {
        let request = format!("{}\u{1f}{}", record.execution_id(), current_auth.current_fence);
        let reply = call(self.callback, OP_REVALIDATE, &request);
        match reply.step {
            Step::Committed => RevalidateResult::Valid {
                lease_observation: LeaseObservation {
                    lease_until_ms: field(&reply.body, 0).parse().unwrap_or(0),
                    sample: v25_core::types::LedgerTimeSample {
                        ledger_time_upper_bound_ms: field(&reply.body, 1).parse().unwrap_or(0),
                        captured_at_mono_ms: field(&reply.body, 2).parse().unwrap_or(0),
                        rtt_upper_bound_ms: None,
                        valid_until_mono_ms: field(&reply.body, 3).parse().unwrap_or(0),
                    },
                },
                authorization_expiry_ms: field(&reply.body, 2).parse().unwrap_or(0),
            },
            Step::Conflict => RevalidateResult::Invalid("revalidate_invalid"),
            Step::Unknown => RevalidateResult::Unknown("revalidate_unknown"),
            Step::Refused => RevalidateResult::Invalid("revalidate_refused"),
        }
    }

    fn settle(
        &mut self,
        original_identity: &OriginalIdentity,
        current_auth: &CurrentAuth,
        outcome: v25_core::types::ExternalOutcome,
        outcome_digest: &str,
    ) -> SettleResult {
        let request = format!(
            "{}\u{1f}{}\u{1f}{}",
            original_identity.execution_id.as_str(),
            current_auth.current_fence,
            outcome_digest
        );
        let reply = call(self.callback, OP_SETTLE, &request);
        let receipt = |body: &str| SettleReceipt {
            receipt_id: field(body, 0).to_string(),
            execution_id: original_identity.execution_id.as_str().to_string(),
            attempt: field(body, 1).parse().unwrap_or(0),
            ticket_digest: field(body, 2).to_string(),
            outcome,
            outcome_digest: outcome_digest.to_string(),
            fence: current_auth.current_fence.clone(),
            committed_at_ms: field(body, 3).parse().unwrap_or(0),
        };
        match reply.step {
            Step::Committed => SettleResult::Committed(receipt(&reply.body)),
            Step::Conflict => SettleResult::Conflict("settle_conflict"),
            Step::Unknown => SettleResult::Unknown("settle_unknown"),
            Step::Refused => SettleResult::StaleOwner("settle_stale_owner"),
        }
    }

    fn reconcile_original(
        &mut self,
        original_identity: &OriginalIdentity,
        current_auth: &CurrentAuth,
        evidence: &[EvidenceRecord],
    ) -> ReconcileResult {
        let request = format!(
            "{}\u{1f}{}\u{1f}{}",
            original_identity.execution_id.as_str(),
            current_auth.current_fence,
            evidence.len()
        );
        let reply = call(self.callback, OP_RECONCILE, &request);
        match reply.step {
            Step::Committed => ReconcileResult::Adopted,
            Step::Conflict => ReconcileResult::Conflict("reconcile_conflict"),
            Step::Unknown => ReconcileResult::Unknown("reconcile_unknown"),
            Step::Refused => ReconcileResult::Debt("reconcile_debt"),
        }
    }

    fn reread_record(
        &self,
        execution_id: &str,
        attempt: u32,
    ) -> Result<Option<v25_core::types::ExecutionRecord>, PortError> {
        let request = format!("{execution_id}\u{1f}{attempt}");
        let reply = call(self.callback, OP_REREAD_RECORD, &request);
        match reply.step {
            Step::Committed if reply.body.is_empty() => Ok(None),
            Step::Committed => Err(PortError::CorruptState),
            Step::Unknown => Err(PortError::VisibilityFailure),
            _ => Ok(None),
        }
    }

    fn reread_boundary(
        &self,
        execution_id: &str,
        attempt: u32,
    ) -> Result<Option<BoundaryReceipt>, PortError> {
        let request = format!("{execution_id}\u{1f}{attempt}");
        let reply = call(self.callback, OP_REREAD_BOUNDARY, &request);
        match reply.step {
            Step::Committed if reply.body.is_empty() => Ok(None),
            Step::Committed => Ok(Some(BoundaryReceipt {
                boundary_id: field(&reply.body, 0).to_string(),
                execution_id: execution_id.to_string(),
                attempt,
                ticket_digest: field(&reply.body, 1).to_string(),
                fence: field(&reply.body, 2).to_string(),
                committed_at_ms: field(&reply.body, 3).parse().unwrap_or(0),
                authorization_expiry_ms: field(&reply.body, 4).parse().unwrap_or(0),
            })),
            Step::Unknown => Err(PortError::VisibilityFailure),
            _ => Ok(None),
        }
    }
}
