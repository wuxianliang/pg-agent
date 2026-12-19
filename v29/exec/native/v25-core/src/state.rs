//! Explicit closed ledger-state transition table.
//!
//! This module is deliberately small and total: any migration not listed in
//! the design table is invalid. `SETTLED` is not evidence of external success;
//! the carried `ExternalOutcome` is the only terminal classification.

use crate::types::ExternalOutcome;
use std::error::Error;
use std::fmt;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CoreState {
    Planned,
    Claimed,
    Dispatched,
    Receipted(ExternalOutcome),
    Settled(ExternalOutcome),
}

impl CoreState {
    pub const fn name(self) -> &'static str {
        match self {
            Self::Planned => "PLANNED",
            Self::Claimed => "CLAIMED",
            Self::Dispatched => "DISPATCHED",
            Self::Receipted(_) => "RECEIPTED",
            Self::Settled(_) => "SETTLED",
        }
    }

    pub const fn outcome(self) -> Option<ExternalOutcome> {
        match self {
            Self::Receipted(outcome) | Self::Settled(outcome) => Some(outcome),
            _ => None,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum StateEvent {
    ClaimCasSucceeded,
    BoundaryCommitSucceeded,
    PreDispatchFailureNoAction,
    ResponseEvidenceDurable(ExternalOutcome),
    SettleOriginalIdentity(ExternalOutcome),
    SettleReplay(ExternalOutcome),
    LateEvidence,
}

impl StateEvent {
    pub const fn name(self) -> &'static str {
        match self {
            Self::ClaimCasSucceeded => "claim_cas_succeeded",
            Self::BoundaryCommitSucceeded => "boundary_commit_succeeded",
            Self::PreDispatchFailureNoAction => "pre_dispatch_failure_no_action",
            Self::ResponseEvidenceDurable(_) => "response_evidence_durable",
            Self::SettleOriginalIdentity(_) => "settle_original_identity",
            Self::SettleReplay(_) => "settle_replay",
            Self::LateEvidence => "late_evidence",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum StateTransitionError {
    InvalidTransition,
    OutcomeMismatch,
}

impl fmt::Display for StateTransitionError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(match self {
            Self::InvalidTransition => "migration is not in the explicit v25 transition table",
            Self::OutcomeMismatch => "settle/replay outcome does not match the receipted outcome",
        })
    }
}

impl Error for StateTransitionError {}

pub fn transition(
    current: CoreState,
    event: StateEvent,
) -> Result<CoreState, StateTransitionError> {
    match (current, event) {
        (CoreState::Planned, StateEvent::ClaimCasSucceeded) => Ok(CoreState::Claimed),
        (CoreState::Claimed, StateEvent::BoundaryCommitSucceeded) => Ok(CoreState::Dispatched),
        (CoreState::Claimed, StateEvent::PreDispatchFailureNoAction) => {
            Ok(CoreState::Settled(ExternalOutcome::KnownNotSent))
        }
        (CoreState::Dispatched, StateEvent::ResponseEvidenceDurable(outcome)) => {
            Ok(CoreState::Receipted(outcome))
        }
        (CoreState::Receipted(receipted), StateEvent::SettleOriginalIdentity(settled)) => {
            if receipted == settled {
                Ok(CoreState::Settled(settled))
            } else {
                Err(StateTransitionError::OutcomeMismatch)
            }
        }
        (CoreState::Settled(original), StateEvent::SettleReplay(replay)) => {
            if original == replay {
                Ok(CoreState::Settled(original))
            } else {
                Err(StateTransitionError::OutcomeMismatch)
            }
        }
        (CoreState::Settled(outcome), StateEvent::LateEvidence) => Ok(CoreState::Settled(outcome)),
        _ => Err(StateTransitionError::InvalidTransition),
    }
}

/// Return whether `(current,event)` is explicitly allowed. This helper is used
/// by the generated invalid-migration vector so the matrix cannot silently
/// drift from the implementation.
pub fn is_allowed_transition(current: CoreState, event: StateEvent) -> bool {
    transition(current, event).is_ok()
}

#[cfg(test)]
mod tests {
    use super::*;

    const OUTCOMES: [ExternalOutcome; 4] = [
        ExternalOutcome::KnownNotSent,
        ExternalOutcome::RespondedOk,
        ExternalOutcome::RespondedError,
        ExternalOutcome::SendUncertain,
    ];

    #[test]
    fn state_happy_path_receipted_then_settled() {
        let mut state = CoreState::Planned;
        state = transition(state, StateEvent::ClaimCasSucceeded).unwrap();
        assert_eq!(state, CoreState::Claimed);
        state = transition(state, StateEvent::BoundaryCommitSucceeded).unwrap();
        assert_eq!(state, CoreState::Dispatched);
        state = transition(
            state,
            StateEvent::ResponseEvidenceDurable(ExternalOutcome::RespondedOk),
        )
        .unwrap();
        assert_eq!(state, CoreState::Receipted(ExternalOutcome::RespondedOk));
        state = transition(
            state,
            StateEvent::SettleOriginalIdentity(ExternalOutcome::RespondedOk),
        )
        .unwrap();
        assert_eq!(state, CoreState::Settled(ExternalOutcome::RespondedOk));
    }

    #[test]
    fn state_pre_boundary_failure_settles_known_not_sent() {
        let state = transition(CoreState::Claimed, StateEvent::PreDispatchFailureNoAction).unwrap();
        assert_eq!(state, CoreState::Settled(ExternalOutcome::KnownNotSent));
    }

    #[test]
    fn state_planned_direct_settle_dispatch_or_evidence_is_invalid() {
        for event in [
            StateEvent::BoundaryCommitSucceeded,
            StateEvent::ResponseEvidenceDurable(ExternalOutcome::RespondedOk),
            StateEvent::SettleOriginalIdentity(ExternalOutcome::KnownNotSent),
            StateEvent::LateEvidence,
        ] {
            assert_eq!(
                transition(CoreState::Planned, event),
                Err(StateTransitionError::InvalidTransition)
            );
        }
    }

    #[test]
    fn state_settled_replay_is_idempotent_but_late_evidence_does_not_overwrite() {
        for outcome in OUTCOMES {
            let settled = CoreState::Settled(outcome);
            assert_eq!(
                transition(settled, StateEvent::SettleReplay(outcome)).unwrap(),
                settled
            );
            assert_eq!(
                transition(settled, StateEvent::LateEvidence).unwrap(),
                settled
            );
        }
    }

    #[test]
    fn state_rejects_outcome_mismatch_on_settle_or_replay() {
        let receipted = CoreState::Receipted(ExternalOutcome::RespondedOk);
        assert_eq!(
            transition(
                receipted,
                StateEvent::SettleOriginalIdentity(ExternalOutcome::SendUncertain)
            ),
            Err(StateTransitionError::OutcomeMismatch)
        );
        let settled = CoreState::Settled(ExternalOutcome::RespondedOk);
        assert_eq!(
            transition(
                settled,
                StateEvent::SettleReplay(ExternalOutcome::RespondedError)
            ),
            Err(StateTransitionError::OutcomeMismatch)
        );
    }

    #[test]
    fn state_invalid_migration_matrix_is_closed() {
        let states = [
            CoreState::Planned,
            CoreState::Claimed,
            CoreState::Dispatched,
            CoreState::Receipted(ExternalOutcome::RespondedOk),
            CoreState::Settled(ExternalOutcome::RespondedOk),
        ];
        let events = [
            StateEvent::ClaimCasSucceeded,
            StateEvent::BoundaryCommitSucceeded,
            StateEvent::PreDispatchFailureNoAction,
            StateEvent::ResponseEvidenceDurable(ExternalOutcome::RespondedOk),
            StateEvent::SettleOriginalIdentity(ExternalOutcome::RespondedOk),
            StateEvent::SettleReplay(ExternalOutcome::RespondedOk),
            StateEvent::LateEvidence,
        ];
        let allowed = [
            (CoreState::Planned, StateEvent::ClaimCasSucceeded),
            (CoreState::Claimed, StateEvent::BoundaryCommitSucceeded),
            (CoreState::Claimed, StateEvent::PreDispatchFailureNoAction),
            (
                CoreState::Dispatched,
                StateEvent::ResponseEvidenceDurable(ExternalOutcome::RespondedOk),
            ),
            (
                CoreState::Receipted(ExternalOutcome::RespondedOk),
                StateEvent::SettleOriginalIdentity(ExternalOutcome::RespondedOk),
            ),
            (
                CoreState::Settled(ExternalOutcome::RespondedOk),
                StateEvent::SettleReplay(ExternalOutcome::RespondedOk),
            ),
            (
                CoreState::Settled(ExternalOutcome::RespondedOk),
                StateEvent::LateEvidence,
            ),
        ];

        for state in states {
            for event in events {
                let expect_allowed = allowed.iter().any(|(allowed_state, allowed_event)| {
                    *allowed_state == state && *allowed_event == event
                });
                assert_eq!(
                    is_allowed_transition(state, event),
                    expect_allowed,
                    "unexpected matrix cell {} x {}",
                    state.name(),
                    event.name()
                );
            }
        }
    }
}
