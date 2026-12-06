//! Closed classification table for v25-process-invoke-v1.

use v25_core::types::ExternalOutcome;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ExitObservation {
    Code(i32),
    Signal(i32),
    Timeout,
    Unknown,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum FrameObservation {
    ValidSuccess,
    ValidError,
    InvalidOrMissing,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CleanupObservation {
    VerifiedClean,
    Failed,
    Unproven,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ProcessRuntimeObservation {
    PreSpawnInvalid,
    SpawnNotStarted,
    Completed {
        exit: ExitObservation,
        frame: FrameObservation,
        stdout_limit_exceeded: bool,
        stderr_truncated: bool,
        cleanup: CleanupObservation,
    },
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct ProcessClassification {
    pub outcome: ExternalOutcome,
    pub manual_debt: bool,
    pub residual_debt: bool,
    pub stderr_truncated: bool,
    pub reason: &'static str,
}

impl ProcessClassification {
    const fn new(
        outcome: ExternalOutcome,
        manual_debt: bool,
        residual_debt: bool,
        stderr_truncated: bool,
        reason: &'static str,
    ) -> Self {
        Self {
            outcome,
            manual_debt,
            residual_debt,
            stderr_truncated,
            reason,
        }
    }
}

pub fn classify(observation: ProcessRuntimeObservation) -> ProcessClassification {
    match observation {
        ProcessRuntimeObservation::PreSpawnInvalid => ProcessClassification::new(
            ExternalOutcome::KnownNotSent,
            false,
            false,
            false,
            "pre_spawn_invalid",
        ),
        ProcessRuntimeObservation::SpawnNotStarted => ProcessClassification::new(
            ExternalOutcome::KnownNotSent,
            false,
            false,
            false,
            "spawn_not_started",
        ),
        ProcessRuntimeObservation::Completed {
            exit,
            frame,
            stdout_limit_exceeded,
            stderr_truncated,
            cleanup,
        } => {
            let cleanup_debt = cleanup != CleanupObservation::VerifiedClean;
            let responded = if stdout_limit_exceeded {
                None
            } else {
                match (exit, frame) {
                    (ExitObservation::Code(0), FrameObservation::ValidSuccess) => {
                        Some(ExternalOutcome::RespondedOk)
                    }
                    (ExitObservation::Code(3), FrameObservation::ValidError) => {
                        Some(ExternalOutcome::RespondedError)
                    }
                    _ => None,
                }
            };
            if let Some(outcome) = responded {
                ProcessClassification::new(
                    outcome,
                    cleanup_debt,
                    cleanup_debt,
                    stderr_truncated,
                    if cleanup_debt {
                        "responded_with_cleanup_debt"
                    } else {
                        "responded"
                    },
                )
            } else {
                ProcessClassification::new(
                    ExternalOutcome::SendUncertain,
                    cleanup_debt,
                    cleanup_debt,
                    stderr_truncated,
                    match (exit, frame, stdout_limit_exceeded) {
                        (ExitObservation::Timeout, _, _) => "timeout",
                        (ExitObservation::Signal(_), _, _) => "signal",
                        (_, _, true) => "stdout_limit_exceeded",
                        (_, FrameObservation::InvalidOrMissing, _) => "bad_or_missing_frame",
                        _ => "exit_frame_mismatch",
                    },
                )
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn valid_exit_zero_success_is_responded_ok() {
        let result = classify(ProcessRuntimeObservation::Completed {
            exit: ExitObservation::Code(0),
            frame: FrameObservation::ValidSuccess,
            stdout_limit_exceeded: false,
            stderr_truncated: false,
            cleanup: CleanupObservation::VerifiedClean,
        });
        assert_eq!(result.outcome, ExternalOutcome::RespondedOk);
        assert!(!result.manual_debt);
        assert!(!result.residual_debt);
    }

    #[test]
    fn valid_exit_three_error_is_responded_error() {
        let result = classify(ProcessRuntimeObservation::Completed {
            exit: ExitObservation::Code(3),
            frame: FrameObservation::ValidError,
            stdout_limit_exceeded: false,
            stderr_truncated: false,
            cleanup: CleanupObservation::VerifiedClean,
        });
        assert_eq!(result.outcome, ExternalOutcome::RespondedError);
    }

    #[test]
    fn pre_spawn_and_exec_proof_are_known_not_sent() {
        assert_eq!(
            classify(ProcessRuntimeObservation::PreSpawnInvalid).outcome,
            ExternalOutcome::KnownNotSent
        );
        assert_eq!(
            classify(ProcessRuntimeObservation::SpawnNotStarted).outcome,
            ExternalOutcome::KnownNotSent
        );
    }

    #[test]
    fn timeout_signal_bad_exit_bad_frame_and_stdout_cap_are_uncertain() {
        for (exit, frame, stdout_limit) in [
            (
                ExitObservation::Timeout,
                FrameObservation::InvalidOrMissing,
                false,
            ),
            (
                ExitObservation::Signal(9),
                FrameObservation::InvalidOrMissing,
                false,
            ),
            (
                ExitObservation::Code(1),
                FrameObservation::InvalidOrMissing,
                false,
            ),
            (
                ExitObservation::Code(0),
                FrameObservation::InvalidOrMissing,
                false,
            ),
            (
                ExitObservation::Code(0),
                FrameObservation::ValidError,
                false,
            ),
            (
                ExitObservation::Code(0),
                FrameObservation::ValidSuccess,
                true,
            ),
        ] {
            let result = classify(ProcessRuntimeObservation::Completed {
                exit,
                frame,
                stdout_limit_exceeded: stdout_limit,
                stderr_truncated: false,
                cleanup: CleanupObservation::VerifiedClean,
            });
            assert_eq!(result.outcome, ExternalOutcome::SendUncertain);
        }
    }

    #[test]
    fn stderr_truncation_does_not_change_valid_response_classification() {
        let result = classify(ProcessRuntimeObservation::Completed {
            exit: ExitObservation::Code(0),
            frame: FrameObservation::ValidSuccess,
            stdout_limit_exceeded: false,
            stderr_truncated: true,
            cleanup: CleanupObservation::VerifiedClean,
        });
        assert_eq!(result.outcome, ExternalOutcome::RespondedOk);
        assert!(result.stderr_truncated);
    }

    #[test]
    fn cleanup_failure_preserves_responded_but_adds_debt() {
        let result = classify(ProcessRuntimeObservation::Completed {
            exit: ExitObservation::Code(3),
            frame: FrameObservation::ValidError,
            stdout_limit_exceeded: false,
            stderr_truncated: false,
            cleanup: CleanupObservation::Failed,
        });
        assert_eq!(result.outcome, ExternalOutcome::RespondedError);
        assert!(result.manual_debt);
        assert!(result.residual_debt);
    }

    #[test]
    fn cleanup_failure_without_complete_response_is_uncertain_with_debt() {
        let result = classify(ProcessRuntimeObservation::Completed {
            exit: ExitObservation::Code(0),
            frame: FrameObservation::InvalidOrMissing,
            stdout_limit_exceeded: false,
            stderr_truncated: false,
            cleanup: CleanupObservation::Unproven,
        });
        assert_eq!(result.outcome, ExternalOutcome::SendUncertain);
        assert!(result.manual_debt);
        assert!(result.residual_debt);
    }
}
