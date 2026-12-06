//! Pure same-host failover admission logic.
//!
//! The durable owner-incarnation state remains in the ledger. These functions
//! implement the reference owner's deterministic admission arithmetic and
//! fail-closed policy so tests can validate it independently of any adapter.

use v25_core::types::OwnerIncarnation;

/// Upper-bound knowledge for authorizations issued by the previous fence.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum AuthorizationExpiryBound {
    /// The previous fence issued no dispatch authorization. Matching the E1
    /// fake ledger, the reference owner conservatively uses the previous
    /// activation time as the base for the cleanup margin in this case.
    NoAuthorizations,
    /// Maximum expiry over every authorization issued by the previous fence.
    MaxExpiry(u64),
    /// The upper bound cannot be established. This is fail-closed.
    Unknown,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum AdmissionReject {
    ConcurrentActiveIncarnation,
    SameIncarnation,
    EvidenceUnreadable,
    OldOwnerAlive,
    TerminationEvidenceMissing,
    AuthorizationExpiryMissing,
    LedgerTimeUnknown,
    AdmitAfterNotElapsed,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct AdmissionAssessment {
    pub required_admit_after_ms: Option<u64>,
    pub rejects: Vec<AdmissionReject>,
}

impl AdmissionAssessment {
    pub fn admitted(&self) -> bool {
        self.rejects.is_empty()
    }
}

pub struct SuccessorAdmissionInput<'a> {
    pub previous: &'a OwnerIncarnation,
    pub successor: &'a OwnerIncarnation,
    pub conservative_now_ms: Option<u64>,
    pub old_owner_alive: bool,
    pub evidence_readable: bool,
    pub authorization_expiry_bound: AuthorizationExpiryBound,
}

pub fn required_admit_after_ms(
    previous: &OwnerIncarnation,
    authorization_expiry_bound: AuthorizationExpiryBound,
) -> Option<u64> {
    let base = match authorization_expiry_bound {
        AuthorizationExpiryBound::NoAuthorizations => previous.activated_at_ms,
        AuthorizationExpiryBound::MaxExpiry(expiry) => expiry,
        AuthorizationExpiryBound::Unknown => return None,
    };
    Some(base.saturating_add(previous.cleanup_margin_ms))
}

/// Evaluate whether a successor may become the single active incarnation.
/// All visibility, termination, time, expiry, and quarantine inputs must be
/// conservative facts. Missing facts are represented explicitly and therefore
/// reject admission instead of being guessed.
pub fn assess_successor_admission(input: SuccessorAdmissionInput<'_>) -> AdmissionAssessment {
    let mut rejects = Vec::new();
    if input.previous.owner == input.successor.owner
        && input.previous.fence == input.successor.fence
    {
        rejects.push(AdmissionReject::SameIncarnation);
    }
    if !input.evidence_readable {
        rejects.push(AdmissionReject::EvidenceUnreadable);
    }
    if input.old_owner_alive {
        rejects.push(AdmissionReject::OldOwnerAlive);
    }
    if input.previous.termination_evidence.is_none() {
        rejects.push(AdmissionReject::TerminationEvidenceMissing);
    }

    let required = required_admit_after_ms(input.previous, input.authorization_expiry_bound);
    if required.is_none() {
        rejects.push(AdmissionReject::AuthorizationExpiryMissing);
    }
    let Some(now) = input.conservative_now_ms else {
        rejects.push(AdmissionReject::LedgerTimeUnknown);
        return AdmissionAssessment {
            required_admit_after_ms: required,
            rejects,
        };
    };
    if let Some(required) = required
        && (input.successor.admit_after_ms < required || now < input.successor.admit_after_ms)
    {
        rejects.push(AdmissionReject::AdmitAfterNotElapsed);
    }
    AdmissionAssessment {
        required_admit_after_ms: required,
        rejects,
    }
}

/// Initial activation is valid only when there is no active incarnation. A
/// terminated predecessor is not "concurrent" when using the separate
/// successor admission path above.
pub fn assess_initial_activation(active: Option<&OwnerIncarnation>) -> Result<(), AdmissionReject> {
    if active.is_some() {
        Err(AdmissionReject::ConcurrentActiveIncarnation)
    } else {
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn incarnation(owner: &str, fence: &str, activated: u64, admit_after: u64) -> OwnerIncarnation {
        OwnerIncarnation {
            owner: owner.to_owned(),
            fence: fence.to_owned(),
            activated_at_ms: activated,
            admit_after_ms: admit_after,
            max_action_deadline_ms: 100,
            cleanup_margin_ms: 20,
            termination_evidence: Some(format!("terminated-{fence}")),
        }
    }

    #[test]
    fn successor_admission_requires_full_expiry_plus_cleanup_margin() {
        let previous = incarnation("owner-a", "fence-a", 100, 0);
        let successor = incarnation("owner-b", "fence-b", 241, 240);
        let input = SuccessorAdmissionInput {
            previous: &previous,
            successor: &successor,
            conservative_now_ms: Some(240),
            old_owner_alive: false,
            evidence_readable: true,
            authorization_expiry_bound: AuthorizationExpiryBound::MaxExpiry(220),
        };
        let assessment = assess_successor_admission(input);
        assert_eq!(assessment.required_admit_after_ms, Some(240));
        assert!(assessment.admitted());

        let early = incarnation("owner-b", "fence-b", 239, 239);
        let assessment = assess_successor_admission(SuccessorAdmissionInput {
            previous: &previous,
            successor: &early,
            conservative_now_ms: Some(239),
            old_owner_alive: false,
            evidence_readable: true,
            authorization_expiry_bound: AuthorizationExpiryBound::MaxExpiry(220),
        });
        assert_eq!(
            assessment.rejects,
            vec![AdmissionReject::AdmitAfterNotElapsed]
        );
    }

    #[test]
    fn successor_admission_fail_closed_inputs_are_explicit() {
        let previous = OwnerIncarnation {
            termination_evidence: None,
            ..incarnation("owner-a", "fence-a", 100, 0)
        };
        let successor = incarnation("owner-b", "fence-b", 200, 200);
        let assessment = assess_successor_admission(SuccessorAdmissionInput {
            previous: &previous,
            successor: &successor,
            conservative_now_ms: None,
            old_owner_alive: true,
            evidence_readable: false,
            authorization_expiry_bound: AuthorizationExpiryBound::Unknown,
        });
        assert!(!assessment.admitted());
        for expected in [
            AdmissionReject::EvidenceUnreadable,
            AdmissionReject::OldOwnerAlive,
            AdmissionReject::TerminationEvidenceMissing,
            AdmissionReject::AuthorizationExpiryMissing,
            AdmissionReject::LedgerTimeUnknown,
        ] {
            assert!(assessment.rejects.contains(&expected));
        }
    }

    #[test]
    fn initial_activation_is_single_active() {
        let active = incarnation("owner-a", "fence-a", 0, 0);
        assert_eq!(assess_initial_activation(None), Ok(()));
        assert_eq!(
            assess_initial_activation(Some(&active)),
            Err(AdmissionReject::ConcurrentActiveIncarnation)
        );
    }
}
