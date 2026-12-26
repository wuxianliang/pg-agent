use std::collections::{BTreeMap, BTreeSet};

pub const JOIN_GRACE_MS: u64 = 5_000;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct Mono(u64);

impl Mono {
    pub const fn from_millis(value: u64) -> Self {
        Self(value)
    }

    pub const fn as_millis(self) -> u64 {
        self.0
    }

    pub fn saturating_add_ms(self, delta: u64) -> Self {
        Self(self.0.saturating_add(delta))
    }
}

macro_rules! opaque_id {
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

opaque_id!(TicketId);
opaque_id!(DriverEpoch);
opaque_id!(HelperId);

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum Phase {
    Queue,
    Resolve,
    Connect,
    Tls,
    Write,
    Read,
    BodyBuffer,
    InterpretPre,
    InterpretPost,
}

impl Phase {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Queue => "queue",
            Self::Resolve => "resolve",
            Self::Connect => "connect",
            Self::Tls => "tls",
            Self::Write => "write",
            Self::Read => "read",
            Self::BodyBuffer => "body_buffer",
            Self::InterpretPre => "interpret_pre",
            Self::InterpretPost => "interpret_post",
        }
    }

    pub fn parse(value: &str) -> Option<Self> {
        match value {
            "queue" => Some(Self::Queue),
            "resolve" => Some(Self::Resolve),
            "connect" => Some(Self::Connect),
            "tls" => Some(Self::Tls),
            "write" => Some(Self::Write),
            "read" => Some(Self::Read),
            "body_buffer" => Some(Self::BodyBuffer),
            "interpret_pre" => Some(Self::InterpretPre),
            "interpret_post" => Some(Self::InterpretPost),
            _ => None,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Check {
    Proceed { remaining_ms: u64 },
    Expired,
}

impl Check {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Proceed { .. } => "proceed",
            Self::Expired => "expired",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct CheckFact {
    pub phase: Phase,
    pub at: Mono,
    pub result: Check,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum CompletionFact {
    #[default]
    Absent,
    Timely {
        at: Mono,
    },
    Late {
        at: Mono,
    },
}

impl CompletionFact {
    pub fn at(self) -> Option<Mono> {
        match self {
            Self::Absent => None,
            Self::Timely { at } | Self::Late { at } => Some(at),
        }
    }

    pub fn is_timely(self) -> bool {
        matches!(self, Self::Timely { .. })
    }
}

/// Evidence about bytes entering the HTTP write path. Zero evidence is a
/// definite terminal observation, but it can be corrected upward if a later
/// actual write proves the earlier zero conclusion wrong. Once HTTP bytes are
/// observed the evidence can never move back to zero.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum WriteEvidence {
    ZeroHttpWriteObserved,
    HttpWriteObserved,
    #[default]
    Indeterminate,
}

impl WriteEvidence {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::ZeroHttpWriteObserved => "zero_http_write_observed",
            Self::HttpWriteObserved => "http_write_observed",
            Self::Indeterminate => "indeterminate",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum LifecycleErrorKind {
    Resolve,
    Connect,
    Tls,
    Write,
    Read,
    BodyBuffer,
    Backend,
    ShutdownFailed,
    TlsInternal,
}

impl LifecycleErrorKind {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Resolve => "resolve",
            Self::Connect => "connect",
            Self::Tls => "tls",
            Self::Write => "write",
            Self::Read => "read",
            Self::BodyBuffer => "body_buffer",
            Self::Backend => "backend",
            Self::ShutdownFailed => "shutdown_failed",
            Self::TlsInternal => "tls_internal",
        }
    }
}

#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct LatchFacts {
    pub expiry_phase: Option<Phase>,
    pub expiry_at: Option<Mono>,
    pub error_phase: Option<Phase>,
    pub error_at: Option<Mono>,
    pub clear_attempts: u64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct ShutdownFact {
    pub at: Mono,
    pub ok: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum ConfirmationKind {
    Termination,
    Join,
}

impl ConfirmationKind {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Termination => "termination",
            Self::Join => "join",
        }
    }
}

#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct MissingConfirmations {
    pub main: Vec<ConfirmationKind>,
    pub helpers: BTreeMap<HelperId, Vec<ConfirmationKind>>,
}

impl MissingConfirmations {
    pub fn is_empty(&self) -> bool {
        self.main.is_empty() && self.helpers.values().all(Vec::is_empty)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum OutcomeHint {
    Completed,
    DeadlineExceeded,
    LateCompletionUncertain,
    TransportError,
    Incomplete,
}

impl OutcomeHint {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Completed => "completed",
            Self::DeadlineExceeded => "deadline_exceeded",
            Self::LateCompletionUncertain => "late_completion_uncertain",
            Self::TransportError => "transport_error",
            Self::Incomplete => "incomplete",
        }
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct LifecycleAccounting {
    pub active_unlock_allowed: bool,
    pub debt_retention_required: bool,
    pub finished_settle_write_allowed: bool,
    pub handle_facts_complete: bool,
    pub permit_return_allowed: bool,
    pub qualification_release_allowed: bool,
}

#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct LifecycleFacts {
    pub expired_at_phase: Option<Phase>,
    pub completion: CompletionFact,
    pub main_registered: bool,
    pub main_termination: Option<Mono>,
    pub main_join: Option<Mono>,
    pub registered_helpers: BTreeSet<HelperId>,
    pub helper_terminations: BTreeMap<HelperId, Mono>,
    pub joins: BTreeMap<HelperId, Mono>,
    pub all_helpers_joined: bool,
    pub join_deadline: Mono,
    pub join_timeout: bool,
    pub write_evidence: WriteEvidence,
    pub latch: LatchFacts,
    pub foreign_facts_ignored: u64,
    pub missing_confirmations: MissingConfirmations,
    pub shutdowns: Vec<ShutdownFact>,
    pub checks: Vec<CheckFact>,
    pub transport_error_kind: Option<LifecycleErrorKind>,
}

impl LifecycleFacts {
    pub fn terminal(&self) -> bool {
        self.completion != CompletionFact::Absent
            || self.latch.expiry_at.is_some()
            || self.latch.error_at.is_some()
            || self.join_timeout
    }

    pub fn handle_facts_complete(&self) -> bool {
        self.missing_confirmations.is_empty()
    }

    pub fn release_allowed(&self) -> bool {
        self.terminal() && !self.join_timeout
    }

    pub fn accounting(&self) -> LifecycleAccounting {
        let release = self.release_allowed();
        LifecycleAccounting {
            active_unlock_allowed: release,
            debt_retention_required: self.join_timeout,
            finished_settle_write_allowed: release,
            handle_facts_complete: self.handle_facts_complete(),
            permit_return_allowed: release,
            qualification_release_allowed: release,
        }
    }

    pub fn process_exit_required(&self) -> bool {
        self.join_timeout
    }

    /// Zero write evidence can authorize KnownNotSent only at a terminal
    /// lifecycle boundary. A mere absent completion is not proof of no send.
    pub fn known_not_sent_allowed(&self) -> bool {
        self.write_evidence == WriteEvidence::ZeroHttpWriteObserved
            && self.completion == CompletionFact::Absent
            && self.terminal()
            && !self.join_timeout
            && self.handle_facts_complete()
    }

    pub fn outcome_hint(&self) -> OutcomeHint {
        match self.completion {
            CompletionFact::Late { .. } => {
                if self.expired_at_phase.is_some() {
                    OutcomeHint::DeadlineExceeded
                } else {
                    OutcomeHint::LateCompletionUncertain
                }
            }
            CompletionFact::Timely { .. } => OutcomeHint::Completed,
            CompletionFact::Absent => {
                if self.expired_at_phase.is_some() {
                    OutcomeHint::DeadlineExceeded
                } else if self.latch.error_at.is_some() {
                    OutcomeHint::TransportError
                } else {
                    OutcomeHint::Incomplete
                }
            }
        }
    }
}

#[derive(Debug)]
pub struct DeadlineLedger {
    deadline: Mono,
    expired_at_phase: Option<Phase>,
    completion: CompletionFact,
    main_registered: bool,
    main_termination: Option<Mono>,
    main_join: Option<Mono>,
    registered_helpers: BTreeSet<HelperId>,
    helper_terminations: BTreeMap<HelperId, Mono>,
    joins: BTreeMap<HelperId, Mono>,
    join_timeout: bool,
    write_evidence: WriteEvidence,
    latch: LatchFacts,
    foreign_facts_ignored: u64,
    shutdowns: Vec<ShutdownFact>,
    checks: Vec<CheckFact>,
    transport_error_kind: Option<LifecycleErrorKind>,
}

impl DeadlineLedger {
    pub fn new(deadline: Mono) -> Self {
        Self {
            deadline,
            expired_at_phase: None,
            completion: CompletionFact::Absent,
            main_registered: false,
            main_termination: None,
            main_join: None,
            registered_helpers: BTreeSet::new(),
            helper_terminations: BTreeMap::new(),
            joins: BTreeMap::new(),
            join_timeout: false,
            write_evidence: WriteEvidence::Indeterminate,
            latch: LatchFacts::default(),
            foreign_facts_ignored: 0,
            shutdowns: Vec::new(),
            checks: Vec::new(),
            transport_error_kind: None,
        }
    }

    pub fn deadline(&self) -> Mono {
        self.deadline
    }

    pub fn join_deadline(&self) -> Mono {
        self.deadline.saturating_add_ms(JOIN_GRACE_MS)
    }

    pub fn check(&mut self, phase: Phase, now: Mono) -> Check {
        let result = if self.latch.expiry_phase.is_some() || now >= self.deadline {
            if self.latch.expiry_phase.is_none() {
                self.expired_at_phase = Some(phase);
                self.latch.expiry_phase = Some(phase);
                self.latch.expiry_at = Some(now);
            }
            Check::Expired
        } else {
            Check::Proceed {
                remaining_ms: self.deadline.as_millis() - now.as_millis(),
            }
        };
        self.checks.push(CheckFact {
            phase,
            at: now,
            result,
        });
        result
    }

    pub fn record_error(&mut self, phase: Phase, kind: LifecycleErrorKind, now: Mono) {
        if self.latch.error_phase.is_none() {
            self.latch.error_phase = Some(phase);
            self.latch.error_at = Some(now);
            self.transport_error_kind = Some(kind);
        }
    }

    pub fn record_clear_latch_attempt(&mut self) {
        self.latch.clear_attempts = self.latch.clear_attempts.saturating_add(1);
    }

    pub fn record_shutdown(&mut self, phase: Phase, now: Mono, ok: bool) {
        self.shutdowns.push(ShutdownFact { at: now, ok });
        if !ok && self.latch.error_phase.is_none() {
            self.latch.error_phase = Some(phase);
            self.latch.error_at = Some(now);
            self.transport_error_kind = Some(LifecycleErrorKind::ShutdownFailed);
        }
    }

    pub fn register_main(&mut self) -> bool {
        if self.main_registered {
            return false;
        }
        self.main_registered = true;
        true
    }

    pub fn register_helper(&mut self, helper: HelperId) -> bool {
        self.registered_helpers.insert(helper)
    }

    pub(super) fn note_foreign_fact(&mut self) {
        self.foreign_facts_ignored = self.foreign_facts_ignored.saturating_add(1);
    }

    fn confirmed_by_join_deadline(value: Option<Mono>, join_deadline: Mono) -> bool {
        value.is_some_and(|at| at <= join_deadline)
    }

    pub fn missing_confirmations(&self) -> MissingConfirmations {
        let join_deadline = self.join_deadline();
        let mut missing = MissingConfirmations::default();
        if self.main_registered {
            if !Self::confirmed_by_join_deadline(self.main_termination, join_deadline) {
                missing.main.push(ConfirmationKind::Termination);
            }
            if !Self::confirmed_by_join_deadline(self.main_join, join_deadline) {
                missing.main.push(ConfirmationKind::Join);
            }
        }
        for helper in &self.registered_helpers {
            let mut helper_missing = Vec::new();
            if !Self::confirmed_by_join_deadline(
                self.helper_terminations.get(helper).copied(),
                join_deadline,
            ) {
                helper_missing.push(ConfirmationKind::Termination);
            }
            if !Self::confirmed_by_join_deadline(self.joins.get(helper).copied(), join_deadline) {
                helper_missing.push(ConfirmationKind::Join);
            }
            if !helper_missing.is_empty() {
                missing.helpers.insert(helper.clone(), helper_missing);
            }
        }
        missing
    }

    pub fn lifecycle_incomplete(&self) -> bool {
        !self.missing_confirmations().is_empty()
    }

    /// Finalize lifecycle accounting at an explicit clock value. The join
    /// boundary is inclusive: confirmations stamped exactly at D+J are first
    /// processed as confirmations, and only facts absent or later than D+J are
    /// missing. This method is what makes timeout evaluation well-defined even
    /// when no lifecycle event happens exactly at D+J.
    pub fn finalize(&mut self, now: Mono) -> bool {
        if !self.join_timeout && now >= self.join_deadline() && self.lifecycle_incomplete() {
            self.join_timeout = true;
        }
        self.join_timeout
    }

    pub fn join_timeout_required(&self, now: Mono) -> bool {
        now >= self.join_deadline() && self.lifecycle_incomplete()
    }

    pub fn note_join_timeout(&mut self, now: Mono) -> bool {
        self.finalize(now)
    }

    pub fn record_completion(&mut self, now: Mono) -> CompletionFact {
        if self.completion == CompletionFact::Absent {
            self.completion = if now < self.deadline {
                CompletionFact::Timely { at: now }
            } else {
                CompletionFact::Late { at: now }
            };
        }
        self.completion
    }

    pub fn record_main_termination(&mut self, now: Mono) -> bool {
        if self.main_termination.is_none() {
            self.main_termination = Some(now);
            true
        } else {
            false
        }
    }

    pub fn record_main_join(&mut self, now: Mono) -> bool {
        if self.main_join.is_none() {
            self.main_join = Some(now);
            true
        } else {
            false
        }
    }

    pub fn record_helper_termination(&mut self, helper: &HelperId, now: Mono) -> bool {
        if self.registered_helpers.contains(helper)
            && !self.helper_terminations.contains_key(helper)
        {
            self.helper_terminations.insert(helper.clone(), now);
            true
        } else {
            false
        }
    }

    pub fn record_helper_join(&mut self, helper: &HelperId, now: Mono) -> bool {
        if self.registered_helpers.contains(helper) && !self.joins.contains_key(helper) {
            self.joins.insert(helper.clone(), now);
            true
        } else {
            false
        }
    }

    pub fn record_write_evidence(&mut self, evidence: WriteEvidence) -> bool {
        let transition = match (self.write_evidence, evidence) {
            (WriteEvidence::Indeterminate, WriteEvidence::ZeroHttpWriteObserved)
            | (WriteEvidence::Indeterminate, WriteEvidence::HttpWriteObserved)
            | (WriteEvidence::ZeroHttpWriteObserved, WriteEvidence::HttpWriteObserved) => {
                Some(evidence)
            }
            _ => None,
        };
        if let Some(evidence) = transition {
            self.write_evidence = evidence;
            true
        } else {
            false
        }
    }

    pub fn lifecycle(&self) -> LifecycleFacts {
        LifecycleFacts {
            expired_at_phase: self.expired_at_phase,
            completion: self.completion,
            main_registered: self.main_registered,
            main_termination: self.main_termination,
            main_join: self.main_join,
            registered_helpers: self.registered_helpers.clone(),
            helper_terminations: self.helper_terminations.clone(),
            joins: self.joins.clone(),
            all_helpers_joined: self
                .registered_helpers
                .iter()
                .all(|helper| self.joins.contains_key(helper)),
            join_deadline: self.join_deadline(),
            join_timeout: self.join_timeout,
            write_evidence: self.write_evidence,
            latch: self.latch.clone(),
            foreign_facts_ignored: self.foreign_facts_ignored,
            missing_confirmations: self.missing_confirmations(),
            shutdowns: self.shutdowns.clone(),
            checks: self.checks.clone(),
            transport_error_kind: self.transport_error_kind,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::provider::guard::{DeadlineGuard, HelperIdentity, MainIdentity};

    fn ms(value: u64) -> Mono {
        Mono::from_millis(value)
    }

    #[test]
    fn deadline_check_is_absolute_and_latched() {
        let mut ledger = DeadlineLedger::new(ms(100));
        assert_eq!(
            ledger.check(Phase::Queue, ms(99)),
            Check::Proceed { remaining_ms: 1 }
        );
        assert_eq!(ledger.check(Phase::Write, ms(100)), Check::Expired);
        assert_eq!(ledger.check(Phase::Read, ms(99)), Check::Expired);
        let facts = ledger.lifecycle();
        assert_eq!(facts.expired_at_phase, Some(Phase::Write));
        assert_eq!(facts.latch.expiry_phase, Some(Phase::Write));
        assert_eq!(facts.latch.expiry_at, Some(ms(100)));
        assert_eq!(facts.checks.len(), 3);
    }

    #[test]
    fn completion_termination_and_join_are_independent_facts() {
        let helper = HelperId::from("resolver-1");
        let mut ledger = DeadlineLedger::new(ms(100));
        assert!(ledger.register_main());
        assert!(ledger.register_helper(helper.clone()));
        assert_eq!(
            ledger.record_completion(ms(99)),
            CompletionFact::Timely { at: ms(99) }
        );
        assert!(ledger.record_main_termination(ms(101)));
        assert!(ledger.record_main_join(ms(102)));
        assert!(ledger.record_helper_termination(&helper, ms(103)));
        assert!(ledger.record_helper_join(&helper, ms(104)));
        let facts = ledger.lifecycle();
        assert_eq!(facts.completion, CompletionFact::Timely { at: ms(99) });
        assert_eq!(facts.main_termination, Some(ms(101)));
        assert_eq!(facts.main_join, Some(ms(102)));
        assert_eq!(facts.helper_terminations.get(&helper), Some(&ms(103)));
        assert_eq!(facts.joins.get(&helper), Some(&ms(104)));
        assert!(facts.all_helpers_joined);
        assert!(!facts.join_timeout);
        assert!(!ledger.lifecycle_incomplete());
    }

    #[test]
    fn completion_at_deadline_is_late_not_timely() {
        let mut ledger = DeadlineLedger::new(ms(100));
        assert_eq!(
            ledger.record_completion(ms(100)),
            CompletionFact::Late { at: ms(100) }
        );
        assert_eq!(
            ledger.lifecycle().outcome_hint(),
            OutcomeHint::LateCompletionUncertain
        );
    }

    #[test]
    fn fact_exactly_at_join_boundary_is_processed_before_timeout() {
        let helper = HelperId::from("resolver-boundary");
        let mut ledger = DeadlineLedger::new(ms(100));
        assert!(ledger.register_main());
        assert!(ledger.register_helper(helper.clone()));
        assert!(ledger.record_main_termination(ms(5_100)));
        assert!(ledger.record_main_join(ms(5_100)));
        assert!(ledger.record_helper_termination(&helper, ms(5_100)));
        assert!(ledger.record_helper_join(&helper, ms(5_100)));
        assert!(!ledger.finalize(ms(5_100)));
        assert!(!ledger.lifecycle().join_timeout);
    }

    #[test]
    fn finalize_latches_timeout_without_an_event_at_boundary() {
        let helper = HelperId::from("resolver-stuck");
        let mut ledger = DeadlineLedger::new(ms(100));
        assert!(ledger.register_main());
        assert!(ledger.register_helper(helper));
        assert!(matches!(
            ledger.record_completion(ms(50)),
            CompletionFact::Timely { .. }
        ));
        assert!(!ledger.finalize(ms(5_099)));
        assert!(ledger.finalize(ms(5_100)));
        assert!(ledger.lifecycle().join_timeout);
        assert!(ledger.lifecycle().process_exit_required());
    }

    #[test]
    fn late_join_does_not_confirm_missing_fact() {
        let helper = HelperId::from("resolver-late");
        let mut ledger = DeadlineLedger::new(ms(100));
        assert!(ledger.register_main());
        assert!(ledger.register_helper(helper.clone()));
        assert!(ledger.record_main_termination(ms(100)));
        assert!(ledger.record_main_join(ms(100)));
        assert!(ledger.record_helper_termination(&helper, ms(100)));
        assert!(ledger.record_helper_join(&helper, ms(5_101)));
        assert!(ledger.finalize(ms(5_101)));
        let facts = ledger.lifecycle();
        assert!(facts.join_timeout);
        assert!(facts.all_helpers_joined);
        assert_eq!(
            facts.missing_confirmations.helpers.get(&helper),
            Some(&vec![ConfirmationKind::Join])
        );
    }

    #[test]
    fn write_evidence_is_monotonic_with_zero_correctable_only_upward() {
        let mut ledger = DeadlineLedger::new(ms(100));
        assert!(!ledger.record_write_evidence(WriteEvidence::Indeterminate));
        assert!(ledger.record_write_evidence(WriteEvidence::ZeroHttpWriteObserved));
        assert!(!ledger.record_write_evidence(WriteEvidence::Indeterminate));
        assert!(ledger.record_write_evidence(WriteEvidence::HttpWriteObserved));
        assert!(!ledger.record_write_evidence(WriteEvidence::ZeroHttpWriteObserved));
        assert_eq!(
            ledger.lifecycle().write_evidence,
            WriteEvidence::HttpWriteObserved
        );
    }

    #[test]
    fn http_write_can_never_be_rewritten_to_zero() {
        let mut ledger = DeadlineLedger::new(ms(100));
        assert!(ledger.record_write_evidence(WriteEvidence::HttpWriteObserved));
        assert!(!ledger.record_write_evidence(WriteEvidence::ZeroHttpWriteObserved));
        assert_eq!(
            ledger.lifecycle().write_evidence,
            WriteEvidence::HttpWriteObserved
        );
    }

    #[test]
    fn error_latch_is_first_error_wins_and_clear_is_counted() {
        let mut ledger = DeadlineLedger::new(ms(100));
        ledger.record_error(Phase::Connect, LifecycleErrorKind::Connect, ms(20));
        ledger.record_error(Phase::Tls, LifecycleErrorKind::Tls, ms(21));
        ledger.record_clear_latch_attempt();
        let facts = ledger.lifecycle();
        assert_eq!(facts.latch.error_phase, Some(Phase::Connect));
        assert_eq!(facts.latch.error_at, Some(ms(20)));
        assert_eq!(facts.latch.clear_attempts, 1);
        assert_eq!(
            facts.transport_error_kind,
            Some(LifecycleErrorKind::Connect)
        );
    }

    #[test]
    fn zero_write_known_not_sent_requires_terminal_evidence() {
        let mut ledger = DeadlineLedger::new(ms(100));
        assert!(ledger.record_write_evidence(WriteEvidence::ZeroHttpWriteObserved));
        assert!(!ledger.lifecycle().known_not_sent_allowed());
        assert_eq!(ledger.check(Phase::Write, ms(100)), Check::Expired);
        assert!(ledger.lifecycle().known_not_sent_allowed());
    }

    #[test]
    fn zero_write_known_not_sent_requires_complete_final_handle_facts() {
        let mut ledger = DeadlineLedger::new(ms(100));
        ledger.register_main();
        assert!(ledger.record_write_evidence(WriteEvidence::ZeroHttpWriteObserved));
        assert_eq!(ledger.check(Phase::Write, ms(100)), Check::Expired);
        assert!(!ledger.lifecycle().known_not_sent_allowed());
        ledger.record_main_termination(ms(101));
        ledger.record_main_join(ms(102));
        assert!(ledger.lifecycle().known_not_sent_allowed());
        ledger.finalize(ledger.join_deadline());
        assert!(ledger.lifecycle().known_not_sent_allowed());
    }

    fn expect_subset(expected: &serde_json::Value, actual: &serde_json::Value, path: &str) {
        match (expected, actual) {
            (serde_json::Value::Object(expected), serde_json::Value::Object(actual)) => {
                for (key, expected_value) in expected {
                    let actual_value = actual.get(key).unwrap_or_else(|| {
                        panic!("missing key at {path}.{key}: actual={actual:?}")
                    });
                    expect_subset(expected_value, actual_value, &format!("{path}.{key}"));
                }
            }
            (serde_json::Value::Array(expected), serde_json::Value::Array(actual)) => {
                assert_eq!(actual.len(), expected.len(), "array length at {path}");
                for (index, expected_value) in expected.iter().enumerate() {
                    expect_subset(expected_value, &actual[index], &format!("{path}[{index}]"));
                }
            }
            _ => assert_eq!(actual, expected, "value mismatch at {path}"),
        }
    }

    fn phase_name(phase: Option<Phase>) -> serde_json::Value {
        phase.map_or(serde_json::Value::Null, |phase| {
            serde_json::Value::String(phase.as_str().to_owned())
        })
    }

    fn mono_json(value: Option<Mono>) -> serde_json::Value {
        value.map_or(serde_json::Value::Null, |at| {
            serde_json::Value::Number(at.as_millis().into())
        })
    }

    fn control_facts_json(
        facts: &crate::provider::deadline::LifecycleFacts,
        counts: &BTreeMap<String, u64>,
    ) -> serde_json::Value {
        let completion = match facts.completion {
            CompletionFact::Absent => serde_json::json!({"timeliness":"absent"}),
            CompletionFact::Timely { at } => {
                serde_json::json!({"at":at.as_millis(),"timeliness":"timely"})
            }
            CompletionFact::Late { at } => {
                serde_json::json!({"at":at.as_millis(),"timeliness":"late"})
            }
        };
        let accounting = facts.accounting();
        let missing_helpers = facts
            .missing_confirmations
            .helpers
            .iter()
            .map(|(helper, missing)| {
                serde_json::json!({
                    "helper": helper.as_str(),
                    "missing": missing.iter().map(|kind| kind.as_str()).collect::<Vec<_>>(),
                })
            })
            .collect::<Vec<_>>();
        serde_json::json!({
            "all_helpers_joined": facts.all_helpers_joined,
            "checks": facts.checks.iter().map(|check| {
                let mut row = serde_json::json!({
                    "phase": check.phase.as_str(),
                    "at": check.at.as_millis(),
                    "result": check.result.as_str(),
                });
                if let Check::Proceed { remaining_ms } = check.result {
                    row["remaining_ms"] = serde_json::Value::Number(remaining_ms.into());
                }
                row
            }).collect::<Vec<_>>(),
            "completion": completion,
            "event_counts": counts,
            "expired_at_phase": phase_name(facts.expired_at_phase),
            "foreign_facts_ignored": facts.foreign_facts_ignored,
            "helper_joins": facts.joins.iter().map(|(helper,at)| (helper.as_str().to_owned(), at.as_millis())).collect::<BTreeMap<_,_>>(),
            "helper_terminations": facts.helper_terminations.iter().map(|(helper,at)| (helper.as_str().to_owned(), at.as_millis())).collect::<BTreeMap<_,_>>(),
            "join_deadline_ms": facts.join_deadline.as_millis(),
            "join_timeout": facts.join_timeout,
            "known_not_sent_allowed": facts.known_not_sent_allowed(),
            "latch": {
                "clear_attempts": facts.latch.clear_attempts,
                "error_at": mono_json(facts.latch.error_at),
                "error_latched": facts.latch.error_at.is_some(),
                "expiry_at": mono_json(facts.latch.expiry_at),
                "expiry_latched": facts.latch.expiry_at.is_some(),
            },
            "lifecycle_accounting": {
                "active_unlock_allowed": accounting.active_unlock_allowed,
                "debt_retention_required": accounting.debt_retention_required,
                "finished_settle_write_allowed": accounting.finished_settle_write_allowed,
                "handle_facts_complete": accounting.handle_facts_complete,
                "permit_return_allowed": accounting.permit_return_allowed,
                "qualification_release_allowed": accounting.qualification_release_allowed,
            },
            "main_join": mono_json(facts.main_join),
            "main_termination": mono_json(facts.main_termination),
            "missing_confirmations": {
                "helpers": missing_helpers,
                "main": facts.missing_confirmations.main.iter().map(|kind| kind.as_str()).collect::<Vec<_>>(),
            },
            "outcome_hint": facts.outcome_hint().as_str(),
            "process_exit_required": facts.process_exit_required(),
            "qualification_release_allowed": accounting.qualification_release_allowed,
            "shutdowns": facts.shutdowns.iter().map(|shutdown| serde_json::json!({"at":shutdown.at.as_millis(),"ok":shutdown.ok})).collect::<Vec<_>>(),
            "transport_error_kind": facts.transport_error_kind.map_or(serde_json::Value::Null, |kind| serde_json::Value::String(kind.as_str().to_owned())),
            "write_evidence": facts.write_evidence.as_str(),
        })
    }

    #[test]
    fn failed_shutdown_preserves_the_phase_where_shutdown_was_attempted() {
        let mut ledger = DeadlineLedger::new(Mono::from_millis(100));
        ledger.record_shutdown(Phase::Write, Mono::from_millis(20), false);
        let facts = ledger.lifecycle();
        assert_eq!(facts.latch.error_phase, Some(Phase::Write));
        assert_eq!(
            facts.transport_error_kind,
            Some(LifecycleErrorKind::ShutdownFailed)
        );
    }

    #[test]
    fn all_deadline_lifecycle_controls_match_reference_semantics() {
        const CONTROLS: &str = include_str!("../../../../../tests/fixtures/c1_controls.json");
        let controls: serde_json::Value = serde_json::from_str(CONTROLS).unwrap();
        let mut covered = 0;
        for case in controls["cases"].as_array().unwrap() {
            if case["family"].as_str() != Some("FAKE-FULL-CHAIN-DEADLINE") {
                continue;
            }
            covered += 1;
            let input = &case["input"];
            let deadline = input["deadline_ms"].as_u64().unwrap();
            let ticket = TicketId::from(input["original_ticket"].as_str().unwrap());
            let epoch = DriverEpoch::from(input["driver_epoch"].to_string());
            let mut guard = DeadlineGuard::new(ms(deadline), ticket.clone(), epoch.clone());
            if input["main_registered"].as_bool().unwrap_or(true) {
                assert!(guard.register_main(MainIdentity::from("main")));
            }
            for helper in input["helpers"].as_array().unwrap() {
                let helper = HelperId::from(helper.as_str().unwrap());
                assert!(guard.register_helper(helper, HelperIdentity::from("helper")));
            }
            let mut counts = BTreeMap::<String, u64>::new();
            for event in input["events"].as_array().unwrap() {
                let kind = event["type"].as_str().unwrap();
                *counts.entry(kind.to_owned()).or_insert(0) += 1;
                let at = ms(event["at"].as_u64().unwrap_or(0));
                match kind {
                    "check" => {
                        let phase = Phase::parse(event["phase"].as_str().unwrap()).unwrap();
                        guard.check(phase, at);
                    }
                    "completion" => {
                        let fact_ticket = TicketId::from(event["ticket"].as_str().unwrap());
                        let fact_epoch = DriverEpoch::from(event["driver_epoch"].to_string());
                        guard.record_completion_for(&fact_ticket, &fact_epoch, at);
                    }
                    "main_termination" => {
                        guard.record_main_termination(at);
                    }
                    "main_join" => {
                        guard.record_main_join(at);
                    }
                    "helper_termination" => {
                        let helper = HelperId::from(event["helper"].as_str().unwrap());
                        guard.record_helper_termination(&helper, at);
                    }
                    "helper_join" => {
                        let helper = HelperId::from(event["helper"].as_str().unwrap());
                        guard.record_helper_join(&helper, at);
                    }
                    "write_evidence" => {
                        let evidence = match event["value"].as_str().unwrap() {
                            "zero_http_write_observed" => WriteEvidence::ZeroHttpWriteObserved,
                            "http_write_observed" => WriteEvidence::HttpWriteObserved,
                            "indeterminate" => WriteEvidence::Indeterminate,
                            other => panic!("unknown write evidence {other}"),
                        };
                        guard.record_write_evidence(evidence);
                    }
                    "transport_error" | "tls_error_swallowed" => {
                        guard.record_error(Phase::Tls, LifecycleErrorKind::TlsInternal, at);
                    }
                    "clear_latch_attempt" => guard.record_clear_latch_attempt(),
                    "shutdown" => guard.record_shutdown(
                        event["phase"]
                            .as_str()
                            .and_then(Phase::parse)
                            .unwrap_or(Phase::Write),
                        at,
                        event["ok"].as_bool() == Some(true),
                    ),
                    "connect_attempt" | "partial_io" | "interrupted" | "would_block"
                    | "cache_wait" | "body_bytes" | "decode" | "eof" => {}
                    other => panic!("unknown deadline event {other}"),
                }
            }
            // The reference evaluates missing confirmations once at the inclusive
            // D+J boundary, even if the event stream contains no event there.
            guard.finalize(ms(deadline).saturating_add_ms(JOIN_GRACE_MS));
            let facts = guard.lifecycle();
            let actual = control_facts_json(&facts, &counts);
            expect_subset(&case["expect"], &actual, case["id"].as_str().unwrap());
        }
        assert_eq!(covered, 22);
    }
}
