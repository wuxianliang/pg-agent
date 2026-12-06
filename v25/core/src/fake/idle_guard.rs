//! Fail-closed fake IdleGuard implementation.

use crate::ports::{IdleGuardError, IdleGuardLease, IdleGuardPort};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ControlledConnectionState {
    Idle,
    InTransaction,
    Unknown,
}

#[derive(Clone, Debug)]
pub struct FakeIdleGuard {
    states: Vec<ControlledConnectionState>,
    enumeration_ok: bool,
    probe_ok: bool,
    active_guard: Option<IdleGuardLease>,
    next_sequence: u64,
    borrowers: usize,
    debt: Vec<&'static str>,
}

impl FakeIdleGuard {
    pub fn new(states: Vec<ControlledConnectionState>) -> Self {
        Self {
            states,
            enumeration_ok: true,
            probe_ok: true,
            active_guard: None,
            next_sequence: 1,
            borrowers: 0,
            debt: Vec::new(),
        }
    }

    pub fn idle_two_connections() -> Self {
        Self::new(vec![
            ControlledConnectionState::Idle,
            ControlledConnectionState::Idle,
        ])
    }

    pub fn set_states(&mut self, states: Vec<ControlledConnectionState>) {
        self.states = states;
    }

    pub fn set_enumeration_ok(&mut self, value: bool) {
        self.enumeration_ok = value;
    }

    pub fn set_probe_ok(&mut self, value: bool) {
        self.probe_ok = value;
    }

    pub fn borrow_controlled_connection(&mut self) -> Result<(), IdleGuardError> {
        if self.active_guard.is_some() {
            self.debt.push("concurrent_borrower_inside_guard");
            return Err(IdleGuardError::ConcurrentBorrower);
        }
        self.borrowers += 1;
        Ok(())
    }

    pub fn release_controlled_connection(&mut self) {
        self.borrowers = self.borrowers.saturating_sub(1);
    }

    pub fn debt(&self) -> &[&'static str] {
        &self.debt
    }

    pub fn guard_is_active(&self) -> bool {
        self.active_guard.is_some()
    }
}

impl IdleGuardPort for FakeIdleGuard {
    fn enter_guard(&mut self) -> Result<IdleGuardLease, IdleGuardError> {
        if !self.enumeration_ok {
            return Err(IdleGuardError::EnumerationFailure);
        }
        if !self.probe_ok {
            return Err(IdleGuardError::ProbeFailure);
        }
        if self.active_guard.is_some() || self.borrowers != 0 {
            self.debt.push("borrower_during_guard_entry");
            return Err(IdleGuardError::ConcurrentBorrower);
        }
        for state in &self.states {
            match state {
                ControlledConnectionState::Idle => {}
                ControlledConnectionState::InTransaction => {
                    return Err(IdleGuardError::NonIdleConnection);
                }
                ControlledConnectionState::Unknown => {
                    return Err(IdleGuardError::UnknownConnectionState);
                }
            }
        }
        let lease = IdleGuardLease {
            sequence: self.next_sequence,
        };
        self.next_sequence += 1;
        self.active_guard = Some(lease);
        Ok(lease)
    }

    fn exit_guard(&mut self, lease: IdleGuardLease) -> Result<(), IdleGuardError> {
        if self.active_guard != Some(lease) {
            return Err(IdleGuardError::InvalidGuard);
        }
        self.active_guard = None;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn idle_guard_accepts_all_idle_and_rejects_invalid_exit() {
        let mut guard = FakeIdleGuard::idle_two_connections();
        let lease = guard.enter_guard().unwrap();
        assert!(guard.guard_is_active());
        assert_eq!(
            guard.exit_guard(crate::ports::IdleGuardLease { sequence: 999 }),
            Err(IdleGuardError::InvalidGuard)
        );
        guard.exit_guard(lease).unwrap();
        assert!(!guard.guard_is_active());
    }

    #[test]
    fn idle_guard_fail_closed_states() {
        assert_eq!(
            FakeIdleGuard::new(vec![ControlledConnectionState::InTransaction]).enter_guard(),
            Err(IdleGuardError::NonIdleConnection)
        );
        assert_eq!(
            FakeIdleGuard::new(vec![ControlledConnectionState::Unknown]).enter_guard(),
            Err(IdleGuardError::UnknownConnectionState)
        );
        let mut enumerate = FakeIdleGuard::idle_two_connections();
        enumerate.set_enumeration_ok(false);
        assert_eq!(
            enumerate.enter_guard(),
            Err(IdleGuardError::EnumerationFailure)
        );
        let mut probe = FakeIdleGuard::idle_two_connections();
        probe.set_probe_ok(false);
        assert_eq!(probe.enter_guard(), Err(IdleGuardError::ProbeFailure));
    }

    #[test]
    fn idle_guard_detects_concurrent_borrower() {
        let mut guard = FakeIdleGuard::idle_two_connections();
        let lease = guard.enter_guard().unwrap();
        assert_eq!(
            guard.borrow_controlled_connection(),
            Err(IdleGuardError::ConcurrentBorrower)
        );
        assert_eq!(guard.debt(), &["concurrent_borrower_inside_guard"]);
        guard.exit_guard(lease).unwrap();
    }
}
