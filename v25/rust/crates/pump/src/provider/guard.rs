use std::collections::BTreeMap;

use crate::provider::deadline::{
    Check, CompletionFact, DeadlineLedger, DriverEpoch, HelperId, LifecycleErrorKind,
    LifecycleFacts, Mono, Phase, TicketId, WriteEvidence,
};

macro_rules! identity {
    ($name:ident) => {
        #[derive(Clone, Debug, Default, PartialEq, Eq, PartialOrd, Ord, Hash)]
        pub struct $name(String);

        impl $name {
            pub fn new(value: impl Into<String>) -> Self {
                Self(value.into())
            }

            pub fn as_str(&self) -> &str {
                &self.0
            }
        }

        impl From<&str> for $name {
            fn from(value: &str) -> Self {
                Self(value.to_owned())
            }
        }

        impl From<String> for $name {
            fn from(value: String) -> Self {
                Self(value)
            }
        }
    };
}

identity!(MainIdentity);
identity!(HelperIdentity);
identity!(SocketId);
identity!(SocketIdentity);

#[derive(Debug, Default, PartialEq, Eq)]
pub struct OwnershipRegistry {
    main: Option<MainIdentity>,
    helpers: BTreeMap<HelperId, HelperIdentity>,
    sockets: BTreeMap<SocketId, SocketIdentity>,
}

impl OwnershipRegistry {
    pub fn main(&self) -> Option<&MainIdentity> {
        self.main.as_ref()
    }

    pub fn helper(&self, helper: &HelperId) -> Option<&HelperIdentity> {
        self.helpers.get(helper)
    }

    pub fn socket(&self, socket: &SocketId) -> Option<&SocketIdentity> {
        self.sockets.get(socket)
    }

    pub fn helper_len(&self) -> usize {
        self.helpers.len()
    }

    pub fn socket_len(&self) -> usize {
        self.sockets.len()
    }

    fn register_main(&mut self, identity: MainIdentity) -> bool {
        if self.main.is_some() {
            return false;
        }
        self.main = Some(identity);
        true
    }

    fn register_helper(&mut self, helper: HelperId, identity: HelperIdentity) -> bool {
        if self.helpers.contains_key(&helper) {
            return false;
        }
        self.helpers.insert(helper, identity);
        true
    }

    pub fn register_socket(&mut self, socket: SocketId, identity: SocketIdentity) -> bool {
        if self.sockets.contains_key(&socket) {
            return false;
        }
        self.sockets.insert(socket, identity);
        true
    }
}

/// Shared Fake/Live lifecycle supervisor state. The guard itself performs no
/// I/O and never samples a clock; every fact is stamped by the owner/backend
/// with an injected monotonic clock value.
#[derive(Debug)]
pub struct DeadlineGuard {
    original_ticket: TicketId,
    driver_epoch: DriverEpoch,
    ownership: OwnershipRegistry,
    ledger: DeadlineLedger,
}

impl DeadlineGuard {
    pub fn new(deadline: Mono, original_ticket: TicketId, driver_epoch: DriverEpoch) -> Self {
        Self {
            original_ticket,
            driver_epoch,
            ownership: OwnershipRegistry::default(),
            ledger: DeadlineLedger::new(deadline),
        }
    }

    pub fn deadline(&self) -> Mono {
        self.ledger.deadline()
    }

    pub fn join_deadline(&self) -> Mono {
        self.ledger.join_deadline()
    }

    pub fn original_ticket(&self) -> &TicketId {
        &self.original_ticket
    }

    pub fn driver_epoch(&self) -> &DriverEpoch {
        &self.driver_epoch
    }

    pub fn ownership(&self) -> &OwnershipRegistry {
        &self.ownership
    }

    pub fn ledger(&self) -> &DeadlineLedger {
        &self.ledger
    }

    /// Record a completion only for the original ticket/epoch pair. Foreign
    /// completion facts are ignored and counted; they never settle, replace,
    /// or extend the original lifecycle.
    pub fn record_completion_for(
        &mut self,
        ticket: &TicketId,
        driver_epoch: &DriverEpoch,
        now: Mono,
    ) -> Option<CompletionFact> {
        if ticket != &self.original_ticket || driver_epoch != &self.driver_epoch {
            self.ledger.note_foreign_fact();
            return None;
        }
        Some(self.ledger.record_completion(now))
    }

    /// Owner-authenticated completion path for backends that have already
    /// established the ticket/epoch provenance out of band.
    pub fn record_completion(&mut self, now: Mono) -> CompletionFact {
        self.ledger.record_completion(now)
    }

    pub fn record_main_termination(&mut self, now: Mono) -> bool {
        self.ledger.record_main_termination(now)
    }

    pub fn record_main_join(&mut self, now: Mono) -> bool {
        self.ledger.record_main_join(now)
    }

    pub fn record_helper_termination(&mut self, helper: &HelperId, now: Mono) -> bool {
        self.ledger.record_helper_termination(helper, now)
    }

    pub fn record_helper_join(&mut self, helper: &HelperId, now: Mono) -> bool {
        self.ledger.record_helper_join(helper, now)
    }

    pub fn record_write_evidence(&mut self, evidence: WriteEvidence) -> bool {
        self.ledger.record_write_evidence(evidence)
    }

    pub fn record_error(&mut self, phase: Phase, kind: LifecycleErrorKind, now: Mono) {
        self.ledger.record_error(phase, kind, now);
    }

    pub fn record_clear_latch_attempt(&mut self) {
        self.ledger.record_clear_latch_attempt();
    }

    pub fn record_shutdown(&mut self, phase: Phase, now: Mono, ok: bool) {
        self.ledger.record_shutdown(phase, now, ok);
    }

    pub fn finalize(&mut self, now: Mono) -> bool {
        self.ledger.finalize(now)
    }

    pub fn note_join_timeout(&mut self, now: Mono) -> bool {
        self.ledger.note_join_timeout(now)
    }

    pub fn check(&mut self, phase: Phase, now: Mono) -> Check {
        self.ledger.check(phase, now)
    }

    pub fn register_main(&mut self, identity: MainIdentity) -> bool {
        self.ownership.register_main(identity) && self.ledger.register_main()
    }

    pub fn register_helper(&mut self, helper: HelperId, identity: HelperIdentity) -> bool {
        self.ownership.register_helper(helper.clone(), identity)
            && self.ledger.register_helper(helper)
    }

    pub fn register_socket(&mut self, socket: SocketId, identity: SocketIdentity) -> bool {
        self.ownership.register_socket(socket, identity)
    }

    pub fn lifecycle_incomplete(&self) -> bool {
        self.ledger.lifecycle_incomplete()
    }

    pub fn lifecycle(&self) -> LifecycleFacts {
        self.ledger.lifecycle()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn guard_registers_main_helper_and_socket_before_use() {
        let mut guard = DeadlineGuard::new(
            Mono::from_millis(100),
            TicketId::from("ticket-1"),
            DriverEpoch::from("epoch-1"),
        );
        assert!(guard.register_main(MainIdentity::from("main-thread")));
        assert!(!guard.register_main(MainIdentity::from("other")));
        let helper = HelperId::from("helper-1");
        assert!(guard.register_helper(helper.clone(), HelperIdentity::from("resolver-thread")));
        assert!(!guard.register_helper(helper.clone(), HelperIdentity::from("duplicate")));
        let socket = SocketId::from("socket-1");
        assert!(guard.register_socket(socket.clone(), SocketIdentity::from("tcp-clone")));
        assert_eq!(guard.ownership().helper_len(), 1);
        assert_eq!(guard.ownership().socket_len(), 1);
        assert!(guard.lifecycle_incomplete());
        assert!(guard.record_main_termination(Mono::from_millis(90)));
        assert!(guard.record_main_join(Mono::from_millis(91)));
        assert!(guard.record_helper_termination(&helper, Mono::from_millis(92)));
        assert!(guard.record_helper_join(&helper, Mono::from_millis(93)));
        assert!(guard.record_write_evidence(WriteEvidence::HttpWriteObserved));
        assert!(!guard.lifecycle_incomplete());
        assert_eq!(
            guard.lifecycle().write_evidence,
            WriteEvidence::HttpWriteObserved
        );
    }

    #[test]
    fn foreign_ticket_and_epoch_completions_are_ignored_and_counted() {
        let ticket = TicketId::from("ticket-1");
        let epoch = DriverEpoch::from("epoch-1");
        let mut guard = DeadlineGuard::new(Mono::from_millis(100), ticket.clone(), epoch.clone());
        assert_eq!(
            guard.record_completion_for(&TicketId::from("old"), &epoch, Mono::from_millis(50)),
            None
        );
        assert_eq!(
            guard.record_completion_for(&ticket, &DriverEpoch::from("old"), Mono::from_millis(51)),
            None
        );
        assert_eq!(guard.lifecycle().foreign_facts_ignored, 2);
        assert_eq!(guard.lifecycle().completion, CompletionFact::Absent);
        assert_eq!(
            guard.record_completion_for(&ticket, &epoch, Mono::from_millis(52)),
            Some(CompletionFact::Timely {
                at: Mono::from_millis(52)
            })
        );
    }

    #[test]
    fn error_and_shutdown_facts_are_exposed_for_finalization() {
        let mut guard = DeadlineGuard::new(
            Mono::from_millis(100),
            TicketId::from("ticket-1"),
            DriverEpoch::from("epoch-1"),
        );
        guard.record_error(
            Phase::Tls,
            LifecycleErrorKind::TlsInternal,
            Mono::from_millis(20),
        );
        guard.record_clear_latch_attempt();
        guard.record_shutdown(Phase::Connect, Mono::from_millis(21), false);
        let facts = guard.lifecycle();
        assert_eq!(facts.latch.error_at, Some(Mono::from_millis(20)));
        assert_eq!(facts.latch.clear_attempts, 1);
        assert_eq!(facts.shutdowns.len(), 1);
        assert_eq!(
            facts.transport_error_kind,
            Some(LifecycleErrorKind::TlsInternal)
        );
    }
}
