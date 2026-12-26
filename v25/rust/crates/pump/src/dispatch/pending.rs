use std::marker::PhantomData;
use std::rc::Rc;
use std::sync::{Arc, Mutex, MutexGuard};
use std::time::Instant;

use crate::canonical::PythonPolicy;
use crate::clock::{Admission, ClockError, LeaseObservation, OwnerEpoch, tool_requirement_ms};
use crate::line_json::{Operation, Protocol};
use crate::preflight::PreparedExecution;
#[cfg(feature = "gate-fake")]
use crate::provider::fake::FakeTransport;
use crate::provider::{Mono, PreparedCall, PricingInstant, Secret, SendContext, TransportBackend};
use crate::types::{ClaimToken, ExactInteger};

/// Authority to settle the original claim. The inner token is private and the
/// wrapper has no public constructor, Clone, Copy, or conversion implementation.
#[derive(Debug)]
pub struct OriginalToken(ClaimToken);

impl OriginalToken {
    pub(crate) fn mint(token: ClaimToken) -> Self {
        Self(token)
    }

    pub fn claim(&self) -> &ClaimToken {
        &self.0
    }
}

/// Authority for the replacement incarnation observed during reconciliation.
/// It is deliberately a different type from `OriginalToken`.
#[derive(Debug)]
pub struct ReplacementToken(ClaimToken);

impl ReplacementToken {
    pub(crate) fn mint(token: ClaimToken) -> Self {
        Self(token)
    }

    pub fn claim(&self) -> &ClaimToken {
        &self.0
    }
}

/// Linear model-send authority minted only after the durable dispatch_started record.
#[must_use = "a model permit must be consumed by exactly one execution input"]
pub struct ModelPermit {
    effect_id: String,
    token: ClaimToken,
    epoch: OwnerEpoch,
}

impl ModelPermit {
    pub(crate) fn mint(effect_id: String, token: ClaimToken, epoch: OwnerEpoch) -> Self {
        Self {
            effect_id,
            token,
            epoch,
        }
    }

    pub(crate) fn effect_id(&self) -> &str {
        &self.effect_id
    }

    pub(crate) fn matches(&self, effect_id: &str, token: &ClaimToken, epoch: &OwnerEpoch) -> bool {
        self.effect_id == effect_id && &self.token == token && self.epoch.same(epoch)
    }
}

/// Owner-thread capture facts proving that owner-side lease arithmetic was run at
/// preparation time. This type intentionally has no remaining-time method; it
/// is evidence of a past admission check, not a second lease calculator.
pub struct LeaseSample {
    generation: crate::clock::LeaseGenerationRef,
    effect_id: String,
    token: ClaimToken,
    epoch: OwnerEpoch,
    admission: Admission,
    required_ms: i64,
    remaining_ms_at_capture: i128,
    captured_at: Instant,
}

impl LeaseSample {
    pub(crate) fn capture(
        observation: &LeaseObservation,
        epoch: &OwnerEpoch,
        effect_id: &str,
        token: &ClaimToken,
        now: Instant,
        admission: Admission,
        required_ms: i64,
    ) -> Result<Option<Self>, ClockError> {
        if !observation.allows(epoch, effect_id, token, now, admission, required_ms)? {
            return Ok(None);
        }
        Ok(Some(Self::capture_identity(
            observation,
            epoch,
            effect_id,
            token,
            now,
            admission,
            required_ms,
        )?))
    }

    /// Capture owner/effect/token/reader-generation identity without turning
    /// lease sufficiency into a prepare-time admission. Tool spawn sufficiency
    /// is re-decided by the spawn-immediate D-TOOLLEASE gate.
    pub(crate) fn capture_identity(
        observation: &LeaseObservation,
        epoch: &OwnerEpoch,
        effect_id: &str,
        token: &ClaimToken,
        now: Instant,
        admission: Admission,
        required_ms: i64,
    ) -> Result<Self, ClockError> {
        let remaining_ms_at_capture = observation.remaining_ms(epoch, effect_id, token, now)?;
        Ok(Self {
            generation: observation.generation_ref(),
            effect_id: effect_id.to_owned(),
            token: token.clone(),
            epoch: epoch.clone(),
            admission,
            required_ms,
            remaining_ms_at_capture,
            captured_at: now,
        })
    }

    pub fn effect_id(&self) -> &str {
        &self.effect_id
    }

    pub fn token(&self) -> &ClaimToken {
        &self.token
    }

    pub fn same_epoch(&self, epoch: &OwnerEpoch) -> bool {
        self.epoch.same(epoch)
    }

    pub fn admission(&self) -> Admission {
        self.admission
    }

    pub fn required_ms(&self) -> i64 {
        self.required_ms
    }

    pub fn remaining_ms_at_capture(&self) -> i128 {
        self.remaining_ms_at_capture
    }

    pub(crate) fn verify_current(
        &self,
        epoch: &OwnerEpoch,
        effect_id: &str,
        token: &ClaimToken,
    ) -> Result<(), &'static str> {
        if !self.generation.current() {
            return Err("lease_sample_stale_generation");
        }
        if !self.same_epoch(epoch) {
            return Err("lease_sample_epoch_mismatch");
        }
        if self.effect_id != effect_id {
            return Err("lease_sample_effect_mismatch");
        }
        if &self.token != token {
            return Err("lease_sample_token_mismatch");
        }
        Ok(())
    }

    pub fn captured_at(&self) -> Instant {
        self.captured_at
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ToolAdmissionFailure {
    Insufficient {
        remaining_ms: i128,
        required_ms: i64,
    },
    Clock(ClockError),
}

/// Linear non-Send owner-side witness consumed immediately before tool spawn.
/// It carries facts only and cannot be cloned, serialized, or sent to the
/// detached execution task.
#[must_use = "tool spawn admission must be consumed before spawn"]
pub struct ToolSpawnAdmission {
    generation: crate::clock::LeaseGenerationRef,
    effect_id: String,
    token: ClaimToken,
    epoch: OwnerEpoch,
    timeout_ms: i64,
    required_ms: i64,
    not_send: PhantomData<Rc<()>>,
}

impl ToolSpawnAdmission {
    pub(crate) fn admit(
        observation: &LeaseObservation,
        epoch: &OwnerEpoch,
        effect_id: &str,
        token: &ClaimToken,
        now: Instant,
        timeout_ms: i64,
    ) -> Result<Self, ToolAdmissionFailure> {
        let required_ms = tool_requirement_ms(timeout_ms).map_err(ToolAdmissionFailure::Clock)?;
        let remaining_ms = observation
            .remaining_ms(epoch, effect_id, token, now)
            .map_err(ToolAdmissionFailure::Clock)?;
        if !observation
            .allows(
                epoch,
                effect_id,
                token,
                now,
                Admission::ToolSpawn,
                required_ms,
            )
            .map_err(ToolAdmissionFailure::Clock)?
        {
            return Err(ToolAdmissionFailure::Insufficient {
                remaining_ms,
                required_ms,
            });
        }
        Ok(Self {
            generation: observation.generation_ref(),
            effect_id: effect_id.to_owned(),
            token: token.clone(),
            epoch: epoch.clone(),
            timeout_ms,
            required_ms,
            not_send: PhantomData,
        })
    }

    fn verify_identity(
        &self,
        effect_id: &str,
        token: &ClaimToken,
        epoch: &OwnerEpoch,
        timeout_ms: i64,
    ) -> Result<(), ToolAdmissionFailure> {
        if !self.generation.current() {
            return Err(ToolAdmissionFailure::Clock(ClockError::StaleReader));
        }
        if self.effect_id != effect_id
            || &self.token != token
            || !self.epoch.same(epoch)
            || self.timeout_ms != timeout_ms
        {
            return Err(ToolAdmissionFailure::Clock(ClockError::DifferentToken));
        }
        Ok(())
    }

    /// Consume the witness at the actual pre-spawn boundary and re-run the
    /// clock-owned generation/remaining-lease checks at that instant.
    pub(crate) fn verify_now(
        self,
        observation: &LeaseObservation,
        effect_id: &str,
        token: &ClaimToken,
        epoch: &OwnerEpoch,
        timeout_ms: i64,
        now: Instant,
    ) -> Result<ToolAdmissionFacts, ToolAdmissionFailure> {
        self.verify_identity(effect_id, token, epoch, timeout_ms)?;
        let remaining_ms = observation
            .remaining_ms(epoch, effect_id, token, now)
            .map_err(ToolAdmissionFailure::Clock)?;
        if !observation
            .allows(
                epoch,
                effect_id,
                token,
                now,
                Admission::ToolSpawn,
                self.required_ms,
            )
            .map_err(ToolAdmissionFailure::Clock)?
        {
            return Err(ToolAdmissionFailure::Insufficient {
                remaining_ms,
                required_ms: self.required_ms,
            });
        }
        Ok(ToolAdmissionFacts {
            required_ms: self.required_ms,
            remaining_ms,
        })
    }

    #[cfg(test)]
    pub(crate) fn verify_for_test(
        &self,
        effect_id: &str,
        token: &ClaimToken,
        epoch: &OwnerEpoch,
        timeout_ms: i64,
    ) -> Result<(), ToolAdmissionFailure> {
        self.verify_identity(effect_id, token, epoch, timeout_ms)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct ToolAdmissionFacts {
    pub required_ms: i64,
    pub remaining_ms: i128,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum EffectKind {
    Model,
    Tool,
    Resource,
}

impl EffectKind {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Model => "model_call",
            Self::Tool => "tool_call",
            Self::Resource => "resource",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum NoIoReason {
    AdapterAbsent,
    Preflight,
    Build,
    MissingParent,
    LeaseInsufficient,
    PinsUnavailable,
    SettleReceiptLost,
    NotInM1C2,
}

impl NoIoReason {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::AdapterAbsent => "adapter_absent",
            Self::Preflight => "preflight",
            Self::Build => "build",
            Self::MissingParent => "missing_parent",
            Self::LeaseInsufficient => "lease_insufficient",
            Self::PinsUnavailable => "pins_unavailable",
            Self::SettleReceiptLost => "settle_receipt_lost",
            Self::NotInM1C2 => "not_in_m1_c2",
        }
    }
}

#[derive(Debug)]
pub struct NoIoPlan {
    pub(crate) effect_id: String,
    pub(crate) run_id: Option<String>,
    pub(crate) kind: EffectKind,
    pub(crate) resource_kind: Option<ResourceKind>,
    pub(crate) reason: NoIoReason,
    pub(crate) detail: Option<String>,
    pub(crate) request: crate::canonical::PythonValue,
    pub(crate) original: OriginalToken,
    pub(crate) digest: String,
}

impl NoIoPlan {
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn new(
        effect_id: String,
        run_id: Option<String>,
        kind: EffectKind,
        resource_kind: Option<ResourceKind>,
        reason: NoIoReason,
        detail: Option<String>,
        request: crate::canonical::PythonValue,
        original: OriginalToken,
        digest: String,
    ) -> Self {
        Self {
            effect_id,
            run_id,
            kind,
            resource_kind,
            reason,
            detail,
            request,
            original,
            digest,
        }
    }

    pub(crate) fn claim(&self) -> &ClaimToken {
        self.original.claim()
    }

    pub(crate) fn bound_request(&self) -> &crate::canonical::PythonValue {
        &self.request
    }
}

pub enum ModelBackend {
    #[cfg(feature = "gate-fake")]
    Fake(FakeTransport),
    #[cfg(feature = "live-http")]
    Live(crate::provider::live::LiveTransport),
}

impl TransportBackend for ModelBackend {
    fn execute(
        &mut self,
        call: &PreparedCall,
        cx: &mut SendContext,
        secret: &Secret,
        now: &mut dyn FnMut() -> Mono,
    ) -> crate::provider::BackendOutcome {
        match self {
            #[cfg(feature = "gate-fake")]
            Self::Fake(backend) => backend.execute(call, cx, secret, now),
            #[cfg(feature = "live-http")]
            Self::Live(backend) => backend.execute(call, cx, secret, now),
        }
    }
}

pub(crate) struct ModelCapability {
    pub(crate) backend: ModelBackend,
    pub(crate) secret: Secret,
}

#[derive(Clone)]
pub(crate) struct ModelCapabilitySlot {
    inner: Arc<Mutex<Option<ModelCapability>>>,
}

impl ModelCapabilitySlot {
    pub(crate) fn new(backend: ModelBackend, secret: Secret) -> Self {
        Self {
            inner: Arc::new(Mutex::new(Some(ModelCapability { backend, secret }))),
        }
    }

    pub(crate) fn lock(&self) -> MutexGuard<'_, Option<ModelCapability>> {
        self.inner
            .lock()
            .unwrap_or_else(|poison| poison.into_inner())
    }
}

pub struct ModelInput {
    pub(crate) permit: ModelPermit,
    pub(crate) token: ClaimToken,
    pub(crate) call: PreparedCall,
    pub(crate) cx: SendContext,
    pub(crate) capability: ModelCapabilitySlot,
    pub(crate) priced_at: PricingInstant,
}

impl ModelInput {
    pub(crate) fn new(
        permit: ModelPermit,
        token: ClaimToken,
        call: PreparedCall,
        cx: SendContext,
        capability: ModelCapabilitySlot,
        priced_at: PricingInstant,
    ) -> Self {
        Self {
            permit,
            token,
            call,
            cx,
            capability,
            priced_at,
        }
    }
}

pub struct ToolInput {
    pub(crate) effect_id: String,
    pub(crate) token: ClaimToken,
    pub(crate) prepared: PreparedExecution,
    pub(crate) protocol: Protocol,
    pub(crate) operation: Operation,
    pub(crate) policy: PythonPolicy,
    pub(crate) timeout_ms: i64,
}

impl ToolInput {
    pub(crate) fn new(
        effect_id: String,
        token: ClaimToken,
        prepared: PreparedExecution,
        protocol: Protocol,
        operation: Operation,
        policy: PythonPolicy,
        timeout_ms: i64,
    ) -> Self {
        Self {
            effect_id,
            token,
            prepared,
            protocol,
            operation,
            policy,
            timeout_ms,
        }
    }

    pub fn timeout_ms(&self) -> i64 {
        self.timeout_ms
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ResourceKind {
    HostPrepare,
    HostRelease,
    InspectResource,
}

impl ResourceKind {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::HostPrepare => "host_prepare",
            Self::HostRelease => "host_release",
            Self::InspectResource => "inspect_resource",
        }
    }

    pub(crate) fn parse(value: &str) -> Option<Self> {
        match value {
            "host_prepare" => Some(Self::HostPrepare),
            "host_release" => Some(Self::HostRelease),
            "inspect_resource" => Some(Self::InspectResource),
            _ => None,
        }
    }
}

pub struct ResourceInput {
    pub(crate) effect_id: String,
    pub(crate) token: ClaimToken,
    pub(crate) kind: ResourceKind,
    pub(crate) request: crate::canonical::PythonValue,
    pub(crate) prepared: PreparedExecution,
    pub(crate) protocol: Protocol,
    pub(crate) operation: Operation,
    pub(crate) policy: PythonPolicy,
    pub(crate) timeout_ms: i64,
}

impl ResourceInput {
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn new(
        effect_id: String,
        token: ClaimToken,
        kind: ResourceKind,
        request: crate::canonical::PythonValue,
        prepared: PreparedExecution,
        protocol: Protocol,
        operation: Operation,
        policy: PythonPolicy,
        timeout_ms: i64,
    ) -> Self {
        Self {
            effect_id,
            token,
            kind,
            request,
            prepared,
            protocol,
            operation,
            policy,
            timeout_ms,
        }
    }
}

#[derive(Clone, Debug)]
pub struct ToolParent {
    pub provider_id: String,
    pub parent_effect_id: String,
    pub ordinal: i64,
}

/// Opaque owner-preparation result. Its variants and constructors remain
/// sealed; external callers can only return it to the Pump owner spine.
pub struct PreparedEffect(pub(crate) Prepared);

impl PreparedEffect {
    pub fn is_no_io(&self) -> bool {
        matches!(self.0, Prepared::NoIo(_))
    }

    #[cfg(any(test, feature = "gate-fake"))]
    pub fn gate_tool_process_timeout_ms(&self) -> Option<u64> {
        self.gate_tool_timeout_facts()
            .map(|(process_timeout_ms, _)| process_timeout_ms)
    }

    #[cfg(any(test, feature = "gate-fake"))]
    pub fn gate_tool_timeout_facts(&self) -> Option<(u64, i64)> {
        let Prepared::Dispatch(pending) = &self.0 else {
            return None;
        };
        match &pending.seed {
            ExecutionSeed::Tool(input) => Some((
                input.prepared.process_spec_view().timeout_ms(),
                input.timeout_ms,
            )),
            ExecutionSeed::Resource(input) => Some((
                input.prepared.process_spec_view().timeout_ms(),
                input.timeout_ms,
            )),
            ExecutionSeed::Model(_) => None,
        }
    }

    pub(crate) fn into_inner(self) -> Prepared {
        self.0
    }
}

#[allow(clippy::large_enum_variant)]
pub(crate) enum Prepared {
    Dispatch(PendingDispatch),
    NoIo(NoIoPlan),
}

#[allow(clippy::large_enum_variant)]
pub(crate) enum ExecutionInput {
    Model(ModelInput),
    Tool(ToolInput),
    Resource(ResourceInput),
}

impl ExecutionInput {
    pub fn kind(&self) -> EffectKind {
        match self {
            Self::Model(_) => EffectKind::Model,
            Self::Tool(_) => EffectKind::Tool,
            Self::Resource(_) => EffectKind::Resource,
        }
    }
}

pub struct ModelSeed {
    pub(crate) call: PreparedCall,
    pub(crate) cx: SendContext,
    pub(crate) capability: ModelCapabilitySlot,
    pub(crate) priced_at: PricingInstant,
}

#[allow(clippy::large_enum_variant)]
pub(crate) enum ExecutionSeed {
    Model(ModelSeed),
    Tool(ToolInput),
    Resource(ResourceInput),
}

pub struct DispatchContext {
    pub(crate) effect_id: String,
    pub(crate) run_id: Option<String>,
    pub(crate) scope_id: String,
    pub(crate) kind: EffectKind,
    pub(crate) resource_kind: Option<ResourceKind>,
    pub(crate) original_token: OriginalToken,
    pub(crate) epoch: OwnerEpoch,
    pub(crate) lease: LeaseObservation,
    pub(crate) lease_sample: LeaseSample,
    pub(crate) registry_revision: Option<String>,
    pub(crate) digest: String,
    pub(crate) request: crate::canonical::PythonValue,
    pub(crate) tool_parent: Option<ToolParent>,
}

impl DispatchContext {
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn new(
        effect_id: String,
        run_id: Option<String>,
        scope_id: String,
        kind: EffectKind,
        original_token: OriginalToken,
        epoch: OwnerEpoch,
        lease: LeaseObservation,
        lease_sample: LeaseSample,
        registry_revision: Option<String>,
        digest: String,
        request: crate::canonical::PythonValue,
    ) -> Self {
        Self {
            effect_id,
            run_id,
            scope_id,
            kind,
            resource_kind: None,
            original_token,
            epoch,
            lease,
            lease_sample,
            registry_revision,
            digest,
            request,
            tool_parent: None,
        }
    }

    pub fn effect_id(&self) -> &str {
        &self.effect_id
    }

    pub fn kind(&self) -> EffectKind {
        self.kind
    }

    pub fn original_token(&self) -> &OriginalToken {
        &self.original_token
    }
}

pub struct PendingDispatch {
    context: DispatchContext,
    seed: ExecutionSeed,
}

impl PendingDispatch {
    pub(crate) fn effect_id(&self) -> &str {
        &self.context.effect_id
    }

    pub(crate) fn new(context: DispatchContext, seed: ExecutionSeed) -> Self {
        Self { context, seed }
    }

    pub(crate) fn split_with_seed(self) -> (DispatchContext, ExecutionSeed) {
        (self.context, self.seed)
    }

    pub(crate) fn split_model(self, permit: ModelPermit) -> (DispatchContext, ExecutionInput) {
        let (context, seed) = self.split_with_seed();
        let token = context.original_token.claim().clone();
        let input = match seed {
            ExecutionSeed::Model(seed) => {
                if !permit.matches(&context.effect_id, &token, &context.epoch) {
                    panic!("model_permit_binding");
                }
                ExecutionInput::Model(ModelInput::new(
                    permit,
                    token,
                    seed.call,
                    seed.cx,
                    seed.capability,
                    seed.priced_at,
                ))
            }
            ExecutionSeed::Tool(input) => ExecutionInput::Tool(input),
            ExecutionSeed::Resource(input) => ExecutionInput::Resource(input),
        };
        (context, input)
    }
}

#[derive(Debug)]
#[allow(clippy::large_enum_variant)]
pub enum EffectFacts {
    Model(crate::provider::ProviderOutcome),
    Tool(crate::line_json::WireInvocation),
    Resource(ResourceFacts),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ResourceOutcomeClass {
    Success,
    Failure,
    Unknown,
}

impl ResourceOutcomeClass {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Success => "success",
            Self::Failure => "failure",
            Self::Unknown => "unknown",
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ResourceFacts {
    pub class: ResourceOutcomeClass,
    pub kind: ResourceKind,
    pub result: crate::canonical::PythonValue,
    pub reason: Option<String>,
}

pub struct ExecutionReport {
    pub outcome: crate::types::DispatchOutcome<EffectFacts>,
}

impl ExecutionReport {
    pub(crate) fn new(outcome: crate::types::DispatchOutcome<EffectFacts>) -> Self {
        Self { outcome }
    }

    pub fn wall_ms(&self) -> &ExactInteger {
        match &self.outcome {
            crate::types::DispatchOutcome::Responded { wall_ms, .. }
            | crate::types::DispatchOutcome::KnownNotSent { wall_ms, .. }
            | crate::types::DispatchOutcome::SendUncertain { wall_ms, .. } => wall_ms,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn assert_send_static<T: Send + 'static>() {}

    #[test]
    fn execution_input_is_send_static_inside_crate() {
        assert_send_static::<ExecutionInput>();
    }
    use crate::clock::{self, Admission, ClockError};
    use crate::types::ClaimToken;
    use std::time::Duration;

    fn token_fn(owner: &str) -> ClaimToken {
        ClaimToken::new(1.into(), 1.into(), owner.to_owned()).unwrap()
    }

    fn sample(
        epoch: &OwnerEpoch,
        token: &ClaimToken,
        lease_micros: i64,
    ) -> (LeaseObservation, Instant) {
        clock::gate::sample(
            epoch.clone(),
            "effect".into(),
            token.clone(),
            lease_micros,
            0,
            Duration::ZERO,
            Duration::ZERO,
        )
        .unwrap()
    }

    #[test]
    fn lease_sample_reuses_clock_admission_boundaries() {
        let epoch = OwnerEpoch::new();
        let token = token_fn("owner");
        let (observation, now) = sample(&epoch, &token, 6_000_000);
        let captured = LeaseSample::capture(
            &observation,
            &epoch,
            "effect",
            &token,
            now,
            Admission::PrepareModel,
            6000,
        )
        .unwrap()
        .expect("equal required admits for prepare");
        assert_eq!(captured.required_ms(), 6000);
        assert_eq!(captured.remaining_ms_at_capture(), 6000);
        assert!(
            LeaseSample::capture(
                &observation,
                &epoch,
                "effect",
                &token,
                now,
                Admission::PrepareModel,
                6001,
            )
            .unwrap()
            .is_none()
        );
        assert!(
            LeaseSample::capture(
                &observation,
                &epoch,
                "effect",
                &token,
                now,
                Admission::PrepareModel,
                5999,
            )
            .unwrap()
            .is_some()
        );
        assert!(
            LeaseSample::capture(
                &observation,
                &epoch,
                "effect",
                &token,
                now,
                Admission::Resume,
                6000,
            )
            .unwrap()
            .is_none(),
            "resume remains strict greater-than at equality"
        );
    }

    #[test]
    fn tool_admission_required_minus_one_equal_plus_one_and_identity_errors() {
        let epoch = OwnerEpoch::new();
        let token = token_fn("owner");
        for (lease_micros, admitted) in [(5_999_000, false), (6_000_000, true), (6_001_000, true)] {
            let (observation, now) = sample(&epoch, &token, lease_micros);
            assert_eq!(
                ToolSpawnAdmission::admit(&observation, &epoch, "effect", &token, now, 1000)
                    .is_ok(),
                admitted
            );
        }
        let (observation, now) = sample(&epoch, &token, 6_000_000);
        let admission =
            ToolSpawnAdmission::admit(&observation, &epoch, "effect", &token, now, 1000).unwrap();
        assert_eq!(
            admission
                .verify_now(&observation, "effect", &token, &epoch, 1000, now)
                .unwrap(),
            ToolAdmissionFacts {
                required_ms: 6000,
                remaining_ms: 6000,
            }
        );
        assert!(matches!(
            ToolSpawnAdmission::admit(
                &observation,
                &OwnerEpoch::new(),
                "effect",
                &token,
                now,
                1000
            ),
            Err(ToolAdmissionFailure::Clock(ClockError::DifferentEpoch))
        ));
        assert!(matches!(
            ToolSpawnAdmission::admit(
                &observation,
                &epoch,
                "effect",
                &token_fn("replacement"),
                now,
                1000,
            ),
            Err(ToolAdmissionFailure::Clock(ClockError::DifferentToken))
        ));
        let (observation, now) = sample(&epoch, &token, 6_000_000);
        let admission =
            ToolSpawnAdmission::admit(&observation, &epoch, "effect", &token, now, 1000).unwrap();
        assert!(matches!(
            admission.verify_now(
                &observation,
                "effect",
                &token,
                &epoch,
                1000,
                now + Duration::from_millis(1),
            ),
            Err(ToolAdmissionFailure::Insufficient {
                remaining_ms: 5999,
                required_ms: 6000,
            })
        ));
        let (observation, now) = sample(&epoch, &token, 6_000_000);
        let admission =
            ToolSpawnAdmission::admit(&observation, &epoch, "effect", &token, now, 1000).unwrap();
        clock::gate::invalidate(&observation);
        assert!(matches!(
            admission.verify_for_test("effect", &token, &epoch, 1000),
            Err(ToolAdmissionFailure::Clock(ClockError::StaleReader))
        ));
        assert!(matches!(
            ToolSpawnAdmission::admit(&observation, &epoch, "effect", &token, now, 1000),
            Err(ToolAdmissionFailure::Clock(ClockError::StaleReader))
        ));
    }
}
