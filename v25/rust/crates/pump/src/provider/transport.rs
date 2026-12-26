use std::sync::OnceLock;
use std::time::{Duration, Instant};

use crate::provider::deadline::{
    Check, CompletionFact, LifecycleErrorKind, LifecycleFacts, Mono, Phase, WriteEvidence,
};
use crate::provider::guard::DeadlineGuard;
use crate::provider::request::PreparedCall;

pub type TransportErrorKind = LifecycleErrorKind;

pub struct Secret(String);

impl Secret {
    pub fn new(value: impl Into<String>) -> Self {
        Self(value.into())
    }

    pub fn present(&self) -> bool {
        !self.0.is_empty()
    }

    #[allow(dead_code)]
    pub(crate) fn as_str(&self) -> &str {
        &self.0
    }
}

impl std::fmt::Debug for Secret {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter.write_str("Secret(<redacted>)")
    }
}

#[derive(Debug)]
pub struct SendContext {
    pub guard: DeadlineGuard,
}

impl SendContext {
    pub fn new(guard: DeadlineGuard) -> Self {
        Self { guard }
    }
}

#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct ResponseMeta {
    pub finish_reason: Option<String>,
    pub model: Option<String>,
    pub response_id: Option<String>,
    pub pricing_revision: Option<String>,
    pub peak: Option<bool>,
    pub cost_usd: Option<String>,
}

#[derive(Clone, Default, PartialEq, Eq)]
pub struct ResponseFacts {
    pub status: Option<u16>,
    pub bytes: Vec<u8>,
    pub complete_body: bool,
    pub metadata: ResponseMeta,
}

impl std::fmt::Debug for ResponseFacts {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter
            .debug_struct("ResponseFacts")
            .field("status", &self.status)
            .field(
                "bytes",
                &format_args!("<redacted len={}>", self.bytes.len()),
            )
            .field("complete_body", &self.complete_body)
            .field("metadata", &self.metadata)
            .finish()
    }
}

/// Closed transport uncertainty causes. These are transport facts only; the
/// oracle's domain success/failure/unknown classification remains inside
/// `Responded` when a complete usable response exists.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum SendUncertainty {
    #[default]
    Certain,
    DeadlineExpired,
    TransportError,
    LifecycleIncomplete,
    JoinTimeout,
    WriteIndeterminate,
    BackendContradiction,
    ResponseIncomplete,
    InterpretPreExpired,
    InterpretPostExpired,
}

impl SendUncertainty {
    pub fn reason(self) -> Option<&'static str> {
        match self {
            Self::Certain => None,
            Self::DeadlineExpired => Some("deadline_exceeded"),
            Self::TransportError => Some("transport_error"),
            Self::LifecycleIncomplete => Some("lifecycle_incomplete"),
            Self::JoinTimeout => Some("join_timeout"),
            Self::WriteIndeterminate => Some("write_indeterminate"),
            Self::BackendContradiction => Some("backend_outcome_contradictory"),
            Self::ResponseIncomplete => Some("response_incomplete"),
            Self::InterpretPreExpired => Some("interpret_pre_deadline_exceeded"),
            Self::InterpretPostExpired => Some("interpret_post_deadline_exceeded"),
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum TransportResult {
    Completed,
    DeadlineExceeded,
    TransportError { kind: TransportErrorKind },
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct TransportFacts {
    pub result: TransportResult,
    pub response: ResponseFacts,
    pub lifecycle: LifecycleFacts,
    pub uncertainty: SendUncertainty,
    pub wall_ms: u64,
    pub authorization_present: bool,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct BackendOutcome {
    pub result: TransportResult,
    pub response: ResponseFacts,
    pub write_evidence: WriteEvidence,
    pub uncertainty: SendUncertainty,
    pub wall_ms: u64,
    pub authorization_present: bool,
}

pub trait TransportBackend {
    fn execute(
        &mut self,
        call: &PreparedCall,
        cx: &mut SendContext,
        secret: &Secret,
        now: &mut dyn FnMut() -> Mono,
    ) -> BackendOutcome;
}

fn shared_process_epoch() -> &'static Instant {
    static EPOCH: OnceLock<Instant> = OnceLock::new();
    EPOCH.get_or_init(Instant::now)
}

/// Current time in the provider-wide shared monotonic epoch. Owner code that
/// creates an admission deadline and the production `send` wrapper both use
/// this epoch; `Mono` values must not be mixed with ad-hoc closure-local zeroes.
pub fn shared_monotonic_now() -> Mono {
    Mono::from_millis(
        shared_process_epoch()
            .elapsed()
            .as_millis()
            .min(u128::from(u64::MAX)) as u64,
    )
}

/// Construct an absolute owner deadline in the shared monotonic epoch.
pub fn shared_monotonic_deadline_after(duration: Duration) -> Mono {
    shared_monotonic_now().saturating_add_ms(
        u64::try_from(duration.as_millis().min(u128::from(u64::MAX))).unwrap_or(u64::MAX),
    )
}

pub fn system_monotonic_clock() -> impl FnMut() -> Mono {
    shared_monotonic_now
}

fn transport_result_from_error(lifecycle: &LifecycleFacts) -> TransportResult {
    TransportResult::TransportError {
        kind: lifecycle
            .transport_error_kind
            .unwrap_or(TransportErrorKind::Backend),
    }
}

fn normalize_outcome(
    backend: BackendOutcome,
    lifecycle: &LifecycleFacts,
    authorization_present: bool,
    backend_invoked: bool,
) -> (TransportResult, SendUncertainty) {
    if lifecycle.join_timeout {
        let result = if lifecycle.expired_at_phase.is_some() {
            TransportResult::DeadlineExceeded
        } else if lifecycle.latch.error_at.is_some() {
            transport_result_from_error(lifecycle)
        } else {
            TransportResult::TransportError {
                kind: TransportErrorKind::Backend,
            }
        };
        return (result, SendUncertainty::JoinTimeout);
    }

    if lifecycle
        .expired_at_phase
        .is_some_and(|phase| phase == Phase::InterpretPre)
    {
        return (
            TransportResult::DeadlineExceeded,
            SendUncertainty::InterpretPreExpired,
        );
    }

    let error_latched = lifecycle.latch.error_at.is_some();
    let deadline_latched = lifecycle.expired_at_phase.is_some();
    let mut contradiction =
        backend_invoked && backend.authorization_present != authorization_present;

    let result = if deadline_latched {
        TransportResult::DeadlineExceeded
    } else if error_latched {
        transport_result_from_error(lifecycle)
    } else {
        match lifecycle.completion {
            CompletionFact::Timely { .. } => {
                if backend.result != TransportResult::Completed {
                    contradiction = true;
                }
                TransportResult::Completed
            }
            CompletionFact::Late { .. } => TransportResult::DeadlineExceeded,
            CompletionFact::Absent => match backend.result {
                TransportResult::Completed => {
                    contradiction = true;
                    TransportResult::TransportError {
                        kind: TransportErrorKind::Backend,
                    }
                }
                TransportResult::DeadlineExceeded => {
                    contradiction = true;
                    TransportResult::TransportError {
                        kind: TransportErrorKind::Backend,
                    }
                }
                TransportResult::TransportError { kind } => {
                    TransportResult::TransportError { kind }
                }
            },
        }
    };

    let uncertainty = if contradiction {
        SendUncertainty::BackendContradiction
    } else if lifecycle.lifecycle_incomplete_or_join_pending() {
        SendUncertainty::LifecycleIncomplete
    } else if result == TransportResult::DeadlineExceeded {
        match lifecycle.write_evidence {
            WriteEvidence::Indeterminate => SendUncertainty::WriteIndeterminate,
            WriteEvidence::ZeroHttpWriteObserved | WriteEvidence::HttpWriteObserved => {
                if lifecycle.write_evidence == WriteEvidence::ZeroHttpWriteObserved
                    && lifecycle.known_not_sent_allowed()
                {
                    SendUncertainty::Certain
                } else {
                    SendUncertainty::DeadlineExpired
                }
            }
        }
    } else if matches!(result, TransportResult::TransportError { .. }) {
        SendUncertainty::TransportError
    } else {
        backend.uncertainty
    };
    (result, uncertainty)
}

trait LifecycleCompletionFacts {
    fn lifecycle_incomplete_or_join_pending(&self) -> bool;
}

impl LifecycleCompletionFacts for LifecycleFacts {
    fn lifecycle_incomplete_or_join_pending(&self) -> bool {
        !self.missing_confirmations.is_empty()
    }
}

/// Execute one backend under the shared guard using an injected monotonic
/// clock. The context is borrowed rather than consumed so the owner retains
/// the guard for the InterpretPost check and final owner lifecycle accounting.
pub fn send_with_clock(
    call: PreparedCall,
    cx: &mut SendContext,
    backend: &mut impl TransportBackend,
    secret: &Secret,
    now: &mut dyn FnMut() -> Mono,
) -> (PreparedCall, TransportFacts) {
    let start = now();
    let queue = cx.guard.check(Phase::Queue, start);
    let mut backend_invoked = false;
    let backend_outcome = if queue == Check::Expired {
        cx.guard
            .record_write_evidence(WriteEvidence::ZeroHttpWriteObserved);
        BackendOutcome {
            result: TransportResult::DeadlineExceeded,
            response: ResponseFacts::default(),
            write_evidence: WriteEvidence::ZeroHttpWriteObserved,
            uncertainty: SendUncertainty::DeadlineExpired,
            wall_ms: 0,
            authorization_present: false,
        }
    } else {
        backend_invoked = true;
        backend.execute(&call, cx, secret, now)
    };

    cx.guard
        .record_write_evidence(backend_outcome.write_evidence);
    let interpret_pre_at = now();
    cx.guard.check(Phase::InterpretPre, interpret_pre_at);
    cx.guard.finalize(interpret_pre_at);

    let lifecycle = cx.guard.lifecycle();
    let (result, uncertainty) = normalize_outcome(
        backend_outcome.clone(),
        &lifecycle,
        secret.present(),
        backend_invoked,
    );
    let end = now();
    let measured_wall = end.as_millis().saturating_sub(start.as_millis());
    let facts = TransportFacts {
        result,
        response: backend_outcome.response,
        lifecycle,
        uncertainty,
        wall_ms: if measured_wall == 0 {
            backend_outcome.wall_ms
        } else {
            measured_wall
        },
        authorization_present: backend_outcome.authorization_present,
    };
    (call, facts)
}

/// Production-shaped convenience wrapper. Tests and deterministic owners use
/// `send_with_clock`; this wrapper only supplies the monotonic clock and does
/// not alter deadline ownership.
pub fn send(
    call: PreparedCall,
    cx: &mut SendContext,
    backend: &mut impl TransportBackend,
    secret: &Secret,
) -> (PreparedCall, TransportFacts) {
    let mut clock = system_monotonic_clock();
    send_with_clock(call, cx, backend, secret, &mut clock)
}

/// Pure post-interpret deadline boundary. Interpret itself remains pure; the
/// owner calls this after classification and before consuming the outcome.
pub fn interpret_post_check(cx: &mut SendContext, now: Mono) -> Check {
    let result = cx.guard.check(Phase::InterpretPost, now);
    cx.guard.finalize(now);
    result
}

fn uncertainty_after_lifecycle_settles(facts: &TransportFacts) -> SendUncertainty {
    match facts.result {
        TransportResult::Completed => {
            if facts.response.complete_body && facts.response.status.is_some() {
                SendUncertainty::Certain
            } else {
                SendUncertainty::ResponseIncomplete
            }
        }
        TransportResult::DeadlineExceeded => match facts.lifecycle.write_evidence {
            WriteEvidence::Indeterminate => SendUncertainty::WriteIndeterminate,
            WriteEvidence::ZeroHttpWriteObserved if facts.lifecycle.known_not_sent_allowed() => {
                SendUncertainty::Certain
            }
            WriteEvidence::ZeroHttpWriteObserved | WriteEvidence::HttpWriteObserved => {
                SendUncertainty::DeadlineExpired
            }
        },
        TransportResult::TransportError { .. } => SendUncertainty::TransportError,
    }
}

/// Refresh transport facts at the owner-visible InterpretPost boundary.
///
/// The response bytes/status are evidence and are never erased here. Lifecycle
/// facts are re-read from the still-live guard so helper joins observed after
/// `send_with_clock` can settle an initially incomplete lifecycle, while a
/// newly latched InterpretPost expiry or join timeout can make an otherwise
/// classifiable response uncertain.
pub fn refresh_transport_facts_at_interpret_post(
    cx: &mut SendContext,
    mut facts: TransportFacts,
    now: Mono,
) -> TransportFacts {
    let check = interpret_post_check(cx, now);
    let lifecycle = cx.guard.lifecycle();
    facts.lifecycle = lifecycle;
    let lifecycle = &facts.lifecycle;

    if lifecycle.join_timeout {
        facts.result = if lifecycle.expired_at_phase.is_some() {
            TransportResult::DeadlineExceeded
        } else if lifecycle.latch.error_at.is_some() {
            transport_result_from_error(lifecycle)
        } else {
            TransportResult::TransportError {
                kind: TransportErrorKind::Backend,
            }
        };
        facts.uncertainty = SendUncertainty::JoinTimeout;
    } else if check == Check::Expired
        || lifecycle
            .expired_at_phase
            .is_some_and(|phase| phase == Phase::InterpretPost)
    {
        facts.result = TransportResult::DeadlineExceeded;
        facts.uncertainty = SendUncertainty::InterpretPostExpired;
    } else {
        if lifecycle.expired_at_phase.is_some() {
            facts.result = TransportResult::DeadlineExceeded;
        } else if lifecycle.latch.error_at.is_some() {
            facts.result = transport_result_from_error(lifecycle);
        }

        if !lifecycle.missing_confirmations.is_empty() {
            if facts.uncertainty != SendUncertainty::BackendContradiction {
                facts.uncertainty = SendUncertainty::LifecycleIncomplete;
            }
        } else if facts.uncertainty == SendUncertainty::LifecycleIncomplete {
            facts.uncertainty = uncertainty_after_lifecycle_settles(&facts);
        }
    }
    facts
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::canonical::PythonValue;
    use crate::provider::deadline::{DriverEpoch, TicketId};
    use crate::provider::request::PreparedCall;
    use crate::provider::tools::ToolNameMap;
    use crate::types::ExactInteger;

    fn prepared() -> PreparedCall {
        PreparedCall {
            body: PythonValue::null(),
            request_bytes: b"{}".to_vec(),
            messages: Vec::new(),
            reserve_tokens: ExactInteger::parse("1000").unwrap(),
            max_tokens: ExactInteger::parse("256").unwrap(),
            estimate: 2,
            timeout_ms: 1000,
            lease_ms: 61000,
            admission_required: 5000,
            tools: ToolNameMap::empty(),
            model: "deepseek-flash".to_owned(),
            endpoint: "https://api.deepseek.com/chat/completions".to_owned(),
        }
    }

    fn context(deadline: u64) -> SendContext {
        SendContext::new(DeadlineGuard::new(
            Mono::from_millis(deadline),
            TicketId::from("ticket"),
            DriverEpoch::from("epoch"),
        ))
    }

    struct CompletingBackend {
        calls: usize,
    }

    impl TransportBackend for CompletingBackend {
        fn execute(
            &mut self,
            _call: &PreparedCall,
            cx: &mut SendContext,
            secret: &Secret,
            now: &mut dyn FnMut() -> Mono,
        ) -> BackendOutcome {
            self.calls += 1;
            let at = now();
            cx.guard
                .record_write_evidence(WriteEvidence::HttpWriteObserved);
            cx.guard.record_completion(at);
            cx.guard.record_main_termination(at);
            cx.guard.record_main_join(at);
            BackendOutcome {
                result: TransportResult::Completed,
                response: ResponseFacts {
                    status: Some(200),
                    bytes: b"{}".to_vec(),
                    complete_body: true,
                    metadata: ResponseMeta::default(),
                },
                write_evidence: WriteEvidence::HttpWriteObserved,
                uncertainty: SendUncertainty::Certain,
                wall_ms: 1,
                authorization_present: secret.present(),
            }
        }
    }

    #[test]
    fn zero_queue_budget_never_invokes_backend_and_can_be_known_not_sent() {
        let mut cx = context(0);
        let mut backend = CompletingBackend { calls: 0 };
        let secret = Secret::new("sentinel");
        let mut now = || Mono::from_millis(0);
        let (_call, facts) = send_with_clock(prepared(), &mut cx, &mut backend, &secret, &mut now);
        assert_eq!(backend.calls, 0);
        assert_eq!(facts.result, TransportResult::DeadlineExceeded);
        assert!(facts.lifecycle.known_not_sent_allowed());
        assert_eq!(facts.uncertainty, SendUncertainty::Certain);
        assert!(!facts.authorization_present);
    }

    #[test]
    fn guard_survives_send_for_interpret_post_and_completion_is_normalized() {
        let mut cx = context(100);
        let mut backend = CompletingBackend { calls: 0 };
        let secret = Secret::new("sentinel");
        let mut tick = 10_u64;
        let mut now = || {
            tick += 1;
            Mono::from_millis(tick)
        };
        let (_call, facts) = send_with_clock(prepared(), &mut cx, &mut backend, &secret, &mut now);
        assert_eq!(backend.calls, 1);
        assert_eq!(facts.result, TransportResult::Completed);
        assert_eq!(facts.uncertainty, SendUncertainty::Certain);
        assert_eq!(facts.response.bytes, b"{}");
        assert_eq!(
            interpret_post_check(&mut cx, Mono::from_millis(99)),
            Check::Proceed { remaining_ms: 1 }
        );
        assert_eq!(cx.guard.lifecycle().expired_at_phase, None);
    }

    #[test]
    fn backend_completed_without_completion_fact_is_normalized_as_contradiction() {
        struct Contradictory;
        impl TransportBackend for Contradictory {
            fn execute(
                &mut self,
                _call: &PreparedCall,
                cx: &mut SendContext,
                secret: &Secret,
                now: &mut dyn FnMut() -> Mono,
            ) -> BackendOutcome {
                let at = now();
                cx.guard.record_main_termination(at);
                cx.guard.record_main_join(at);
                BackendOutcome {
                    result: TransportResult::Completed,
                    response: ResponseFacts::default(),
                    write_evidence: WriteEvidence::Indeterminate,
                    uncertainty: SendUncertainty::Certain,
                    wall_ms: 1,
                    authorization_present: secret.present(),
                }
            }
        }
        let mut cx = context(100);
        let mut backend = Contradictory;
        let secret = Secret::new("sentinel");
        let mut now = || Mono::from_millis(10);
        let (_call, facts) = send_with_clock(prepared(), &mut cx, &mut backend, &secret, &mut now);
        assert_eq!(facts.uncertainty, SendUncertainty::BackendContradiction);
        assert!(matches!(
            facts.result,
            TransportResult::TransportError {
                kind: TransportErrorKind::Backend
            }
        ));
    }

    #[test]
    fn backend_authorization_mismatch_is_normalized_as_contradiction() {
        struct WrongAuthorization;
        impl TransportBackend for WrongAuthorization {
            fn execute(
                &mut self,
                _call: &PreparedCall,
                cx: &mut SendContext,
                _secret: &Secret,
                now: &mut dyn FnMut() -> Mono,
            ) -> BackendOutcome {
                let at = now();
                cx.guard
                    .record_write_evidence(WriteEvidence::HttpWriteObserved);
                cx.guard.record_completion(at);
                cx.guard.record_main_termination(at);
                cx.guard.record_main_join(at);
                BackendOutcome {
                    result: TransportResult::Completed,
                    response: ResponseFacts::default(),
                    write_evidence: WriteEvidence::HttpWriteObserved,
                    uncertainty: SendUncertainty::Certain,
                    wall_ms: 1,
                    authorization_present: false,
                }
            }
        }
        let mut cx = context(100);
        let mut backend = WrongAuthorization;
        let secret = Secret::new("sentinel");
        let mut now = || Mono::from_millis(10);
        let (_call, facts) = send_with_clock(prepared(), &mut cx, &mut backend, &secret, &mut now);
        assert_eq!(facts.result, TransportResult::Completed);
        assert_eq!(facts.uncertainty, SendUncertainty::BackendContradiction);
        assert!(!facts.authorization_present);
    }

    #[test]
    fn production_monotonic_clock_uses_shared_process_epoch() {
        let before = shared_monotonic_now();
        let deadline = shared_monotonic_deadline_after(Duration::from_millis(50));
        let mut clock = system_monotonic_clock();
        let observed = clock();
        assert!(observed >= before);
        assert!(observed < deadline);
        assert!(deadline.as_millis() >= before.as_millis().saturating_add(50));
    }

    #[test]
    fn response_debug_redacts_raw_bytes() {
        let response = ResponseFacts {
            status: Some(200),
            bytes: b"secret-looking response".to_vec(),
            complete_body: true,
            metadata: ResponseMeta::default(),
        };
        let debug = format!("{response:?}");
        assert!(!debug.contains("secret-looking response"));
        assert!(debug.contains("<redacted len=23>"));
    }
}
