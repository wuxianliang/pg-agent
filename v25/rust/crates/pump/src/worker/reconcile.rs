use crate::canonical::PythonValue;
use crate::dispatch::ReplacementToken;
use crate::types::ClaimToken;

#[derive(Clone, Debug)]
pub enum DbClaimState {
    Claimed {
        token: ClaimToken,
    },
    Terminal {
        status: String,
        outcome: Option<PythonValue>,
    },
}

#[derive(Clone, Debug)]
pub struct PendingSettlementEvidence {
    pub effect_id: String,
    pub journal_outcome: PythonValue,
    pub journal_claim: ClaimToken,
    pub db_state: DbClaimState,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum ReconcileConflictReason {
    ClaimTokenChanged,
    DatabaseTerminal,
}

#[derive(Debug)]
pub enum ReconcileDecision {
    SettleOriginal,
    RecordConflict {
        reason: ReconcileConflictReason,
        conflict: bool,
        replacement: Option<ReplacementToken>,
    },
    FailClosed(&'static str),
}

/// Evidence-bound pending-settlement decision table from U8. It does not
/// perform DB or journal IO; malformed/missing evidence is a guard failure.
pub fn reconcile_original(evidence: &PendingSettlementEvidence) -> ReconcileDecision {
    if evidence.effect_id.is_empty() {
        return ReconcileDecision::FailClosed("missing_effect_identity");
    }
    match &evidence.db_state {
        DbClaimState::Claimed { token } if token == &evidence.journal_claim => {
            ReconcileDecision::SettleOriginal
        }
        DbClaimState::Claimed { token } => ReconcileDecision::RecordConflict {
            reason: ReconcileConflictReason::ClaimTokenChanged,
            conflict: true,
            replacement: Some(ReplacementToken::mint(token.clone())),
        },
        DbClaimState::Terminal { status, outcome } => {
            if !matches!(
                status.as_str(),
                "succeeded" | "failed" | "unknown" | "cancelled"
            ) {
                return ReconcileDecision::FailClosed("database_status_not_terminal");
            }
            let same = match outcome.as_ref() {
                Some(database) => {
                    match (
                        database.canonical_bytes(),
                        evidence.journal_outcome.canonical_bytes(),
                    ) {
                        (Ok(database), Ok(journal)) => database == journal,
                        _ => return ReconcileDecision::FailClosed("outcome_not_canonical"),
                    }
                }
                None => false,
            };
            ReconcileDecision::RecordConflict {
                reason: ReconcileConflictReason::DatabaseTerminal,
                conflict: !same,
                replacement: None,
            }
        }
    }
}
