//! Closed classification table for v25-process-invoke-v1.

use v25_core::types::{
    CleanupMetadata, ExecutionObservationMetadata, ExternalOutcome, ObservationField,
};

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
    IoAfterSpawn,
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
        ProcessRuntimeObservation::IoAfterSpawn => ProcessClassification::new(
            ExternalOutcome::SendUncertain,
            true,
            true,
            false,
            "io_after_spawn",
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

fn exit_metadata(
    exit: ExitObservation,
) -> (
    ObservationField<i64>,
    ObservationField<String>,
    ObservationField<bool>,
) {
    match exit {
        ExitObservation::Code(code) => (
            ObservationField::Value(i64::from(code)),
            ObservationField::NotApplicable,
            ObservationField::Value(false),
        ),
        ExitObservation::Signal(signum) if signum > 0 => (
            ObservationField::NotApplicable,
            ObservationField::Value(signum.to_string()),
            ObservationField::Value(false),
        ),
        ExitObservation::Signal(_) => (
            ObservationField::Unknown,
            ObservationField::Unknown,
            ObservationField::Value(false),
        ),
        ExitObservation::Timeout => (
            ObservationField::NotApplicable,
            ObservationField::NotApplicable,
            ObservationField::Value(true),
        ),
        ExitObservation::Unknown => (
            ObservationField::Unknown,
            ObservationField::Unknown,
            ObservationField::Unknown,
        ),
    }
}

fn cleanup_metadata(cleanup: CleanupObservation) -> CleanupMetadata {
    match cleanup {
        CleanupObservation::VerifiedClean => CleanupMetadata::VerifiedClean,
        CleanupObservation::Failed => CleanupMetadata::Failed,
        CleanupObservation::Unproven => CleanupMetadata::Unproven,
    }
}

fn residual_debt_reason(
    cleanup: CleanupObservation,
    classification: ProcessClassification,
) -> Option<String> {
    if !classification.residual_debt {
        return None;
    }
    let reason = match cleanup {
        CleanupObservation::Failed => "process_cleanup_failed",
        CleanupObservation::Unproven => "process_cleanup_unproven",
        CleanupObservation::VerifiedClean => classification.reason,
    };
    Some(reason.to_owned())
}

pub(crate) fn io_after_spawn_metadata() -> ExecutionObservationMetadata {
    ExecutionObservationMetadata {
        exit_code: ObservationField::Unknown,
        signal: ObservationField::Unknown,
        timed_out: ObservationField::Unknown,
        stderr_truncated: ObservationField::Unknown,
        cleanup_status: ObservationField::Value(CleanupMetadata::Unproven),
        manual_debt: ObservationField::Value(true),
        residual_debt: ObservationField::Value(Some("io_after_spawn".to_owned())),
    }
}

pub(crate) fn completed_metadata(
    exit: ExitObservation,
    stderr_truncated: bool,
    cleanup: CleanupObservation,
    classification: ProcessClassification,
) -> ExecutionObservationMetadata {
    let (exit_code, signal, timed_out) = exit_metadata(exit);
    ExecutionObservationMetadata {
        exit_code,
        signal,
        timed_out,
        stderr_truncated: ObservationField::Value(stderr_truncated),
        cleanup_status: ObservationField::Value(cleanup_metadata(cleanup)),
        manual_debt: ObservationField::Value(classification.manual_debt),
        residual_debt: ObservationField::Value(residual_debt_reason(cleanup, classification)),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use v25_core::types::{CleanupMetadata, ObservationField};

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

    fn completed_metadata_for(
        exit: ExitObservation,
        stderr_truncated: bool,
        cleanup: CleanupObservation,
    ) -> ExecutionObservationMetadata {
        let observation = ProcessRuntimeObservation::Completed {
            exit,
            frame: FrameObservation::ValidSuccess,
            stdout_limit_exceeded: false,
            stderr_truncated,
            cleanup,
        };
        completed_metadata(exit, stderr_truncated, cleanup, classify(observation))
    }

    #[test]
    fn io_after_spawn_is_uncertain_with_debt() {
        let result = classify(ProcessRuntimeObservation::IoAfterSpawn);
        assert_eq!(result.outcome, ExternalOutcome::SendUncertain);
        assert!(result.manual_debt);
        assert!(result.residual_debt);
        assert_eq!(result.reason, "io_after_spawn");
    }

    #[test]
    fn io_after_spawn_metadata_is_unknown_fail_closed() {
        let metadata = io_after_spawn_metadata();
        assert_eq!(metadata.exit_code, ObservationField::Unknown);
        assert_eq!(metadata.signal, ObservationField::Unknown);
        assert_eq!(metadata.timed_out, ObservationField::Unknown);
        assert_eq!(metadata.stderr_truncated, ObservationField::Unknown);
        assert_eq!(
            metadata.cleanup_status,
            ObservationField::Value(CleanupMetadata::Unproven)
        );
        assert_eq!(metadata.manual_debt, ObservationField::Value(true));
        assert_eq!(
            metadata.residual_debt,
            ObservationField::Value(Some("io_after_spawn".to_owned()))
        );
    }

    #[test]
    fn exit_code_metadata_is_exact() {
        let metadata = completed_metadata_for(
            ExitObservation::Code(1),
            false,
            CleanupObservation::VerifiedClean,
        );
        assert_eq!(metadata.exit_code, ObservationField::Value(1));
        assert_eq!(metadata.signal, ObservationField::NotApplicable);
        assert_eq!(metadata.timed_out, ObservationField::Value(false));
        assert_eq!(metadata.stderr_truncated, ObservationField::Value(false));
        assert_eq!(metadata.manual_debt, ObservationField::Value(false));
        assert_eq!(metadata.residual_debt, ObservationField::Value(None));
    }

    #[test]
    fn signal_metadata_is_exact_and_not_an_exit_code() {
        let metadata = completed_metadata_for(
            ExitObservation::Signal(9),
            false,
            CleanupObservation::VerifiedClean,
        );
        assert_eq!(metadata.exit_code, ObservationField::NotApplicable);
        assert_eq!(metadata.signal, ObservationField::Value("9".to_owned()));
        assert_eq!(metadata.timed_out, ObservationField::Value(false));
    }

    #[test]
    fn invalid_signal_placeholder_is_unknown_not_fabricated() {
        let metadata = completed_metadata_for(
            ExitObservation::Signal(-1),
            false,
            CleanupObservation::VerifiedClean,
        );
        assert_eq!(metadata.exit_code, ObservationField::Unknown);
        assert_eq!(metadata.signal, ObservationField::Unknown);
        assert_eq!(metadata.timed_out, ObservationField::Value(false));
    }

    #[test]
    fn timeout_metadata_marks_timeout_without_fabricating_exit_status() {
        let metadata = completed_metadata_for(
            ExitObservation::Timeout,
            false,
            CleanupObservation::VerifiedClean,
        );
        assert_eq!(metadata.exit_code, ObservationField::NotApplicable);
        assert_eq!(metadata.signal, ObservationField::NotApplicable);
        assert_eq!(metadata.timed_out, ObservationField::Value(true));
    }

    #[test]
    fn stderr_truncation_metadata_is_exact_not_unknown() {
        let metadata = completed_metadata_for(
            ExitObservation::Code(0),
            true,
            CleanupObservation::VerifiedClean,
        );
        assert_eq!(metadata.stderr_truncated, ObservationField::Value(true));
    }

    #[test]
    fn cleanup_failure_metadata_preserves_debt_reason() {
        let metadata =
            completed_metadata_for(ExitObservation::Code(0), false, CleanupObservation::Failed);
        assert_eq!(
            metadata.cleanup_status,
            ObservationField::Value(CleanupMetadata::Failed)
        );
        assert_eq!(metadata.manual_debt, ObservationField::Value(true));
        assert_eq!(
            metadata.residual_debt,
            ObservationField::Value(Some("process_cleanup_failed".to_owned()))
        );
    }

    #[test]
    fn cleanup_unproven_metadata_preserves_debt_reason() {
        let metadata = completed_metadata_for(
            ExitObservation::Code(0),
            false,
            CleanupObservation::Unproven,
        );
        assert_eq!(
            metadata.cleanup_status,
            ObservationField::Value(CleanupMetadata::Unproven)
        );
        assert_eq!(metadata.manual_debt, ObservationField::Value(true));
        assert_eq!(
            metadata.residual_debt,
            ObservationField::Value(Some("process_cleanup_unproven".to_owned()))
        );
    }
}
