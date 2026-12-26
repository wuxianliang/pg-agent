use std::collections::hash_map::RandomState;
use std::collections::{BTreeMap, BTreeSet};
use std::hash::{BuildHasher, Hash, Hasher};
use std::marker::PhantomData;
use std::rc::Rc;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, Instant};

use sha2::{Digest, Sha256};

use crate::canonical::{PythonPolicy, PythonValue};
use crate::clock::{Admission, claim_lease_ms, tool_requirement_ms, worker_requirement_ms};
use crate::db::{DbError, HostDb, HostRead, OutcomeClass, RecoveryOutcome, SettlementResult};
use crate::journal::HostJournal;
use crate::line_json::{self, Operation, Protocol};
use crate::plugins::tool::{ToolExecutionSpec, prepare_tool};
use crate::provider::{
    AdapterConfig, DeadlineGuard, DriverEpoch, PricingInstant, Secret, SendContext, TicketId,
    build, shared_monotonic_deadline_after,
};
use crate::registry::{InstallKey, PinView, Registry, RegistryEntry};
use crate::types::{ClaimToken, DispatchOutcome, RoundStats};
use crate::worker::add_exact;

use super::pending::{
    DispatchContext, EffectFacts, EffectKind, ExecutionInput, ExecutionReport, ExecutionSeed,
    LeaseSample, ModelPermit, ModelSeed, NoIoPlan, NoIoReason, OriginalToken, PendingDispatch,
    PreparedEffect, ResourceInput, ResourceKind, ToolParent,
};

#[derive(Clone, Debug)]
pub struct StopHandle {
    stop: Arc<AtomicBool>,
}

impl Default for StopHandle {
    fn default() -> Self {
        Self {
            stop: Arc::new(AtomicBool::new(false)),
        }
    }
}

impl StopHandle {
    pub fn request_stop(&self) {
        self.stop.store(true, Ordering::Release);
    }

    pub fn requested(&self) -> bool {
        self.stop.load(Ordering::Acquire)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum OwnerStopCause {
    DbFailure,
    ProtocolUnknown,
    JournalFailure,
    JournalCorrupt,
    JournalPoisoned,
    InvariantViolation,
    RecoveryMalformed,
    RecoveryDuplicate,
    StopRequested,
}

#[derive(Clone, Debug)]
pub struct OwnerStop {
    pub cause: OwnerStopCause,
    pub debt_ids: Box<BTreeSet<String>>,
    pub partial_stats: Box<RoundStats>,
}

pub struct ModelOwnerParts {
    pub config: AdapterConfig,
    pub backend: Option<super::pending::ModelBackend>,
    pub secret: Option<Secret>,
    pub priced_at: PricingInstant,
}

pub struct OwnerCore {
    pub(crate) db: HostDb,
    pub(crate) journal: HostJournal,
    pub(crate) stats: RoundStats,
    pub(crate) debt_ids: BTreeSet<String>,
    pub(crate) stop: StopHandle,
    pub(crate) model: Option<ModelOwnerParts>,
    pub(crate) model_capability: Option<super::pending::ModelCapabilitySlot>,
    pub(crate) registry: Option<Registry>,
    pub(crate) policy: PythonPolicy,
    pub(crate) recover_seq: u64,
    pub(crate) recovery_nonce: u32,
    pub(crate) not_send: PhantomData<Rc<()>>,
}

impl OwnerCore {
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        db: HostDb,
        journal: HostJournal,
        model: Option<ModelOwnerParts>,
        registry: Option<Registry>,
        policy: PythonPolicy,
    ) -> Result<Self, OwnerStop> {
        Self::new_inner(db, journal, model, registry, policy, None)
    }

    #[cfg(any(test, feature = "gate-fake"))]
    pub fn new_with_recovery_nonce(
        db: HostDb,
        journal: HostJournal,
        model: Option<ModelOwnerParts>,
        registry: Option<Registry>,
        policy: PythonPolicy,
        recovery_nonce: Option<u32>,
    ) -> Result<Self, OwnerStop> {
        Self::new_inner(db, journal, model, registry, policy, recovery_nonce)
    }

    fn new_inner(
        db: HostDb,
        journal: HostJournal,
        model: Option<ModelOwnerParts>,
        registry: Option<Registry>,
        policy: PythonPolicy,
        recovery_nonce: Option<u32>,
    ) -> Result<Self, OwnerStop> {
        let core = Self {
            db,
            journal,
            stats: RoundStats::default(),
            debt_ids: BTreeSet::new(),
            stop: StopHandle::default(),
            model,
            model_capability: None,
            registry,
            policy,
            recover_seq: 0,
            recovery_nonce: recovery_nonce.unwrap_or_else(mint_recovery_nonce),
            not_send: PhantomData,
        };
        if core.journal.poisoned() {
            return Err(core.journal_stop());
        }
        let idle = core
            .db
            .assert_all_idle()
            .map_err(|error| core.db_stop(&error))?;
        idle.recheck().map_err(|error| core.db_stop(&error))?;
        Ok(core)
    }

    pub fn stop_handle(&self) -> StopHandle {
        self.stop.clone()
    }

    pub fn stats(&self) -> &RoundStats {
        &self.stats
    }

    pub fn debt_ids(&self) -> &BTreeSet<String> {
        &self.debt_ids
    }

    fn stop_now(&self, cause: OwnerStopCause) -> OwnerStop {
        let _recovery_sequence = self.recover_seq;
        OwnerStop {
            cause,
            debt_ids: Box::new(self.debt_ids.clone()),
            partial_stats: Box::new(self.stats.clone()),
        }
    }

    fn db_stop(&self, error: &DbError) -> OwnerStop {
        let cause = if error.reason().contains("protocol")
            || matches!(
                error.reason(),
                "db_driver_unknown"
                    | "db_driver_state"
                    | "db_rpc_timeout"
                    | "db_cleanup_unknown"
                    | "db_idle_stale"
                    | "db_not_idle"
            ) {
            OwnerStopCause::ProtocolUnknown
        } else {
            OwnerStopCause::DbFailure
        };
        self.stop_now(cause)
    }

    fn journal_stop(&self) -> OwnerStop {
        let cause = if self.journal.poisoned() {
            OwnerStopCause::JournalPoisoned
        } else {
            OwnerStopCause::JournalFailure
        };
        self.stop_now(cause)
    }

    fn invariant(&self) -> OwnerStop {
        self.stop_now(OwnerStopCause::InvariantViolation)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum PreDispatchJournalGuard {
    Clean,
    Finished,
    StartedWithoutFinished,
}

fn pre_dispatch_journal_guard(journal: &HostJournal, effect_id: &str) -> PreDispatchJournalGuard {
    let effect = crate::journal::JournalText::from_text(effect_id);
    if journal.has("dispatch_finished", &effect) {
        PreDispatchJournalGuard::Finished
    } else if journal.has("dispatch_started", &effect) {
        PreDispatchJournalGuard::StartedWithoutFinished
    } else {
        PreDispatchJournalGuard::Clean
    }
}

pub struct Idle;
pub struct InFlight {
    pub(crate) context: DispatchContext,
    pub(crate) input: Option<ExecutionInput>,
}
pub struct Stopped {
    pub stop: OwnerStop,
}

pub struct Pump<S> {
    pub(crate) core: OwnerCore,
    pub(crate) state: S,
}

#[allow(clippy::large_enum_variant)]
enum Begun {
    NoIo {
        owner: Pump<Idle>,
        plan: NoIoPlan,
    },
    Finished {
        owner: Pump<Idle>,
        effect_id: String,
    },
    InFlight(Pump<InFlight>),
}

#[cfg(feature = "gate-fake")]
#[allow(clippy::large_enum_variant)]
pub enum Stepped {
    InFlight(Pump<InFlight>),
    NoIo(Pump<Idle>, PreparedEffect),
    AlreadyFinished(Pump<Idle>),
}

impl Pump<Idle> {
    pub fn new(core: OwnerCore) -> Self {
        Self { core, state: Idle }
    }

    pub fn try_new(
        db: HostDb,
        journal: HostJournal,
        model: Option<ModelOwnerParts>,
        registry: Option<Registry>,
        policy: PythonPolicy,
    ) -> Result<Self, OwnerStop> {
        OwnerCore::new(db, journal, model, registry, policy).map(Self::new)
    }

    #[cfg(any(test, feature = "gate-fake"))]
    pub fn try_new_with_recovery_nonce(
        db: HostDb,
        journal: HostJournal,
        model: Option<ModelOwnerParts>,
        registry: Option<Registry>,
        policy: PythonPolicy,
        recovery_nonce: Option<u32>,
    ) -> Result<Self, OwnerStop> {
        OwnerCore::new_with_recovery_nonce(db, journal, model, registry, policy, recovery_nonce)
            .map(Self::new)
    }

    pub fn core(&self) -> &OwnerCore {
        &self.core
    }

    pub fn core_mut(&mut self) -> &mut OwnerCore {
        &mut self.core
    }

    pub fn stop_handle(&self) -> StopHandle {
        self.core.stop_handle()
    }

    pub fn request_stop(self) -> Pump<Stopped> {
        let stop = self.core.stop_now(OwnerStopCause::StopRequested);
        Pump {
            core: self.core,
            state: Stopped { stop },
        }
    }

    pub async fn claim_and_reread(
        mut self,
        selection: ClaimSelection,
    ) -> Result<(Self, ClaimOutcome), OwnerStop> {
        let effect_id = selection.effect_id.clone();
        let _selection_identity = effect_id;
        match self.claim_and_reread_inner(selection).await {
            Ok(outcome) => Ok((self, outcome)),
            Err(stop) => Err(stop),
        }
    }

    async fn read_run_pins(&mut self, run_id: &str) -> Result<Option<Vec<PythonValue>>, OwnerStop> {
        const MAX_RUN_PIN_PAGES: u32 = 1024;
        let mut pins = Vec::new();
        let mut after = None;
        let mut pages = 0u32;
        let mut previous_pin = None;
        loop {
            pages = pages.saturating_add(1);
            if pages > MAX_RUN_PIN_PAGES {
                return Ok(None);
            }
            let response = self
                .core
                .db
                .read(
                    HostRead::RunPins {
                        run: run_id.to_owned(),
                        after: after.take(),
                        limit: Some(64),
                    },
                    self.core.policy,
                )
                .await
                .map_err(|error| self.core.db_stop(&error))?;
            let value = response.value();
            if value.member("error").is_some() {
                return Ok(None);
            }
            let Some(items) = value.member("items") else {
                return Ok(None);
            };
            if items.view().array_items().is_none() {
                return Ok(None);
            }
            let page_items = python_array(&items);
            let mut page_last_canonical = None;
            for item in &page_items {
                let Some(pin_text) = item.member("pin_id").and_then(|pin| pin.text()) else {
                    return Ok(None);
                };
                let Some((pin_key, canonical)) = python_uuid_order_key(&pin_text) else {
                    return Ok(None);
                };
                if previous_pin.is_some_and(|previous| pin_key <= previous) {
                    return Ok(None);
                }
                previous_pin = Some(pin_key);
                page_last_canonical = Some(canonical);
            }
            let Some(has_more) = value.member("has_more").and_then(|v| v.boolean()) else {
                return Ok(None);
            };
            if has_more {
                let Some(last_canonical) = page_last_canonical else {
                    return Ok(None);
                };
                let Some(next_cursor) = value.member("next_cursor") else {
                    return Ok(None);
                };
                if next_cursor.object_len() != Some(1) {
                    return Ok(None);
                }
                let Some(next_pin) = next_cursor.member("pin_id").and_then(|pin| pin.text()) else {
                    return Ok(None);
                };
                if next_pin != last_canonical {
                    return Ok(None);
                }
                after = Some(next_pin);
            }
            for item in page_items {
                let released = item.member("released_at");
                if released.as_ref().is_none_or(|v| v.view().is_null()) {
                    pins.push(item);
                }
            }
            if !has_more {
                return Ok(Some(pins));
            }
        }
    }

    async fn read_install(
        &mut self,
        scope_id: &str,
        install_id: &str,
    ) -> Result<Option<PythonValue>, OwnerStop> {
        let mut after = None;
        loop {
            let response = self
                .core
                .db
                .read(
                    HostRead::ScopeInstalls {
                        scope: scope_id.to_owned(),
                        after,
                        limit: Some(64),
                    },
                    self.core.policy,
                )
                .await
                .map_err(|error| self.core.db_stop(&error))?;
            let value = response.value();
            if value.member("error").is_some() {
                return Ok(None);
            }
            if let Some(items) = value.member("items") {
                for item in python_array(&items) {
                    if item.member("install_id").and_then(|v| v.text()).as_deref()
                        == Some(install_id)
                    {
                        return Ok(Some(item));
                    }
                }
            }
            if value.member("has_more").and_then(|v| v.boolean()) != Some(true) {
                return Ok(None);
            }
            after = value
                .member("next_cursor")
                .and_then(|cursor| cursor.member("install_id"))
                .and_then(|install| install.text());
            if after.is_none() {
                return Ok(None);
            }
        }
    }

    async fn claim_and_reread_inner(
        &mut self,
        selection: ClaimSelection,
    ) -> Result<ClaimOutcome, OwnerStop> {
        if self.core.journal.poisoned() {
            return Err(self.core.journal_stop());
        }
        if self.core.stop.requested() {
            return Err(self.core.stop_now(OwnerStopCause::StopRequested));
        }
        let owner_timeout = (selection.kind == EffectKind::Model)
            .then(|| self.core.model.as_ref().map(|model| model.config.timeout_s))
            .flatten();
        let lease_ms = claim_lease_ms(selection.kind == EffectKind::Model, owner_timeout)
            .map_err(|_| self.core.invariant())?;
        let response = self
            .core
            .db
            .claim(&selection.effect_id, lease_ms, self.core.policy)
            .await
            .map_err(|error| self.core.db_stop(&error))?;
        if response.value().member("error").is_some() {
            add_exact(&mut self.core.stats.claim_conflicts, 1);
            add_exact(&mut self.core.stats.skipped, 1);
            self.core.stats.idle = false;
            return Ok(ClaimOutcome::Conflict);
        }
        if let Some(response_effect_id) = response.value().member("effect_id")
            && response_effect_id.text().as_deref() != Some(selection.effect_id.as_str())
        {
            return Err(self.core.invariant());
        }
        if response
            .value()
            .member("disposition")
            .and_then(|v| v.text())
            .as_deref()
            != Some("committed")
        {
            add_exact(&mut self.core.stats.claim_conflicts, 1);
            add_exact(&mut self.core.stats.skipped, 1);
            self.core.stats.idle = false;
            return Ok(ClaimOutcome::Conflict);
        }
        let claim = response
            .value()
            .member("claim")
            .ok_or_else(|| self.core.invariant())?;
        let token = ClaimToken::from_python(&claim).map_err(|_| self.core.invariant())?;
        let initial = self
            .core
            .db
            .read(
                HostRead::Effect {
                    effect: selection.effect_id.clone(),
                },
                self.core.policy,
            )
            .await
            .map_err(|error| self.core.db_stop(&error))?;
        let initial_effect = initial
            .value()
            .member("effect")
            .ok_or_else(|| self.core.invariant())?;
        if initial_effect
            .member("status")
            .and_then(|v| v.text())
            .as_deref()
            != Some("claimed")
        {
            return Ok(ClaimOutcome::Conflict);
        }
        let initial_token = effect_token(&initial_effect).map_err(|_| self.core.invariant())?;
        if initial_token != token {
            return Ok(ClaimOutcome::Conflict);
        }
        let initial_kind = initial_effect
            .member("kind")
            .and_then(|v| v.text())
            .ok_or_else(|| self.core.invariant())?;
        if initial_kind != selection.kind.as_str()
            && !(selection.kind == EffectKind::Resource
                && matches!(
                    initial_kind.as_str(),
                    "host_prepare" | "host_release" | "inspect_resource"
                ))
        {
            return Err(self.core.invariant());
        }
        let db_resource_kind = if selection.kind == EffectKind::Resource {
            Some(ResourceKind::parse(&initial_kind).ok_or_else(|| self.core.invariant())?)
        } else {
            None
        };
        let initial_request = initial_effect
            .member("request")
            .ok_or_else(|| self.core.invariant())?;
        let run_id = initial_effect.member("run_id").and_then(|v| v.text());
        let scope_id = initial_effect
            .member("scope_id")
            .and_then(|v| v.text())
            .ok_or_else(|| self.core.invariant())?;
        let mut pins = Vec::new();
        let mut pins_unavailable = false;
        let mut install = None;
        if matches!(selection.kind, EffectKind::Model | EffectKind::Tool)
            && let Some(run) = run_id.as_deref()
        {
            match self.read_run_pins(run).await? {
                Some(read) => pins = read,
                None => pins_unavailable = true,
            }
        }
        if selection.kind == EffectKind::Tool {
            let wanted_pin = initial_effect.member("pin_id").and_then(|v| v.text());
            let pin = wanted_pin.and_then(|wanted| {
                pins.iter().find(|pin| {
                    pin.member("pin_id").and_then(|v| v.text()).as_deref() == Some(wanted.as_str())
                })
            });
            if let Some(install_id) = pin
                .and_then(|pin| pin.member("provider_install_id"))
                .and_then(|v| v.text())
            {
                install = self.read_install(&scope_id, &install_id).await?;
            }
        } else if selection.kind == EffectKind::Resource
            && let Some(install_id) = initial_request.member("install_id").and_then(|v| v.text())
        {
            install = self.read_install(&scope_id, &install_id).await?;
        }
        let reread = self
            .core
            .db
            .read(
                HostRead::Effect {
                    effect: selection.effect_id.clone(),
                },
                self.core.policy,
            )
            .await
            .map_err(|error| self.core.db_stop(&error))?;
        let effect = reread
            .value()
            .member("effect")
            .ok_or_else(|| self.core.invariant())?;
        if effect.member("status").and_then(|v| v.text()).as_deref() != Some("claimed") {
            return Ok(ClaimOutcome::Conflict);
        }
        let actual = effect_token(&effect).map_err(|_| self.core.invariant())?;
        if actual != token {
            return Ok(ClaimOutcome::Conflict);
        }
        let actual_kind = effect
            .member("kind")
            .and_then(|v| v.text())
            .ok_or_else(|| self.core.invariant())?;
        if actual_kind != initial_kind {
            return Ok(ClaimOutcome::Conflict);
        }
        let lease = reread.lease(&token).map_err(|_| self.core.invariant())?;
        let request = effect
            .member("request")
            .ok_or_else(|| self.core.invariant())?;
        let digest = request_digest(&request).map_err(|_| self.core.invariant())?;
        let effect_text = crate::journal::JournalText::from_text(&selection.effect_id);
        if !self.core.journal.has("dispatch_started", &effect_text)
            && !self.core.journal.has("dispatch_finished", &effect_text)
            && let Some(prepared) = self.core.journal.last("effect_prepared", &effect_text)
        {
            let durable_digest = prepared
                .value()
                .member("request_digest")
                .and_then(|value| value.text())
                .ok_or_else(|| self.core.stop_now(OwnerStopCause::JournalCorrupt))?;
            if durable_digest != digest {
                return Err(self.core.stop_now(OwnerStopCause::JournalCorrupt));
            }
        }
        add_exact(&mut self.core.stats.claimed, 1);
        self.core.stats.idle = false;
        Ok(ClaimOutcome::Claimed(ClaimedEffect {
            effect_id: selection.effect_id,
            run_id: effect.member("run_id").and_then(|v| v.text()),
            scope_id: effect
                .member("scope_id")
                .and_then(|v| v.text())
                .ok_or_else(|| self.core.invariant())?,
            kind: selection.kind,
            resource_kind: db_resource_kind,
            adapter_timeout_s: selection.adapter_timeout_s,
            token,
            effect,
            request,
            digest,
            lease,
            pins,
            pins_unavailable,
            install,
        }))
    }

    pub fn prepare_effect(
        mut self,
        claimed: ClaimedEffect,
    ) -> Result<(Self, PreparedEffect), OwnerStop> {
        let effect_id = claimed.effect_id.clone();
        let _claim_identity = effect_id;
        match self.prepare_effect_inner(claimed) {
            Ok(prepared) => Ok((self, prepared)),
            Err(stop) => Err(stop),
        }
    }

    fn prepare_effect_inner(
        &mut self,
        claimed: ClaimedEffect,
    ) -> Result<PreparedEffect, OwnerStop> {
        let _captured_effect_status = claimed.effect.member("status");
        let _adapter_timeout_capture = claimed.adapter_timeout_s;
        if self.core.stop.requested() {
            return Err(self.core.stop_now(OwnerStopCause::StopRequested));
        }
        match claimed.kind {
            EffectKind::Model => self.prepare_model(claimed),
            EffectKind::Tool => self.prepare_tool(claimed),
            EffectKind::Resource => self.prepare_resource(claimed),
        }
        .map(PreparedEffect)
    }

    fn no_io_prepare(
        &mut self,
        claimed: ClaimedEffect,
        reason: NoIoReason,
        detail: Option<String>,
    ) -> Result<super::pending::Prepared, OwnerStop> {
        let effect_id = claimed.effect_id.clone();
        let digest = claimed.digest.clone();
        let run_id = claimed.run_id.clone();
        let claim = token_value(&claimed.token)?;
        let failure = object(vec![
            ("code", text(reason.as_str())),
            (
                "detail",
                detail
                    .as_deref()
                    .map(text)
                    .unwrap_or_else(PythonValue::null),
            ),
        ]);
        let prepared_payload = object(vec![
            ("kind", text(kind_name(claimed.kind, claimed.resource_kind))),
            ("request", claimed.request.clone()),
            ("claim", claim.clone()),
            ("local_failure", failure),
        ]);
        if !self.core.journal.has(
            "effect_prepared",
            &crate::journal::JournalText::from_text(&effect_id),
        ) {
            self.append_journal(
                "effect_prepared",
                &effect_id,
                &digest,
                &prepared_payload,
                run_id.as_deref(),
                Some(&claim),
            )?;
        }
        Ok(no_io(claimed, reason, detail))
    }

    fn begin_prepared_inner(self, prepared: PreparedEffect) -> Result<Begun, OwnerStop> {
        match prepared.into_inner() {
            super::pending::Prepared::NoIo(plan) => Ok(Begun::NoIo { owner: self, plan }),
            super::pending::Prepared::Dispatch(pending) => {
                let effect_id = pending.effect_id().to_owned();
                match pre_dispatch_journal_guard(&self.core.journal, &effect_id) {
                    PreDispatchJournalGuard::Finished => Ok(Begun::Finished {
                        owner: self,
                        effect_id,
                    }),
                    PreDispatchJournalGuard::StartedWithoutFinished => {
                        let mut stop = self.core.invariant();
                        stop.debt_ids.insert(effect_id);
                        Err(stop)
                    }
                    PreDispatchJournalGuard::Clean => {
                        self.begin_dispatch_clean(pending).map(Begun::InFlight)
                    }
                }
            }
        }
    }

    #[cfg(feature = "gate-fake")]
    pub fn begin_prepared(self, prepared: PreparedEffect) -> Result<Stepped, OwnerStop> {
        match self.begin_prepared_inner(prepared)? {
            Begun::NoIo { owner, plan } => Ok(Stepped::NoIo(
                owner,
                PreparedEffect(super::pending::Prepared::NoIo(plan)),
            )),
            Begun::Finished { owner, .. } => Ok(Stepped::AlreadyFinished(owner)),
            Begun::InFlight(inflight) => Ok(Stepped::InFlight(inflight)),
        }
    }

    /// Execute the sealed owner spine without exposing ExecutionInput,
    /// OriginalToken, or plugin constructors to callers.
    pub async fn run_prepared(self, prepared: PreparedEffect) -> Result<Pump<Idle>, OwnerStop> {
        match self.begin_prepared_inner(prepared)? {
            Begun::NoIo { owner, plan } => owner.finish_no_io(plan).await,
            Begun::Finished {
                mut owner,
                effect_id,
            } => {
                owner.reconcile_durable_finish(&effect_id).await?;
                Ok(owner)
            }
            Begun::InFlight(inflight) => {
                let (inflight, report) = inflight.execute_captured().await?;
                inflight.finish_original(report).await
            }
        }
    }

    async fn reconcile_journal_recovery(&mut self, scope: &str) -> Result<(), OwnerStop> {
        let sets = crate::worker::journal_recovery_sets(&self.core.journal);
        for effect_id in sets.unfinished_dispatches {
            let response = self
                .core
                .db
                .read(
                    HostRead::Effect {
                        effect: effect_id.clone(),
                    },
                    self.core.policy,
                )
                .await
                .map_err(|error| self.core.db_stop(&error))?;
            if let Some(effect) = response.value().member("effect")
                && effect.member("scope_id").and_then(|v| v.text()).as_deref() == Some(scope)
                && effect.member("status").and_then(|v| v.text()).as_deref() == Some("claimed")
            {
                self.core.debt_ids.insert(effect_id);
            }
        }
        for effect_id in sets.prepared_without_dispatch {
            let effect_text = crate::journal::JournalText::from_text(&effect_id);
            if self.core.journal.has("settlement_committed", &effect_text) {
                continue;
            }
            let response = self
                .core
                .db
                .read(
                    HostRead::Effect {
                        effect: effect_id.clone(),
                    },
                    self.core.policy,
                )
                .await
                .map_err(|error| self.core.db_stop(&error))?;
            let Some(effect) = response.value().member("effect") else {
                continue;
            };
            if effect.member("scope_id").and_then(|v| v.text()).as_deref() != Some(scope) {
                continue;
            }
            let status = effect
                .member("status")
                .and_then(|v| v.text())
                .unwrap_or_default();
            if matches!(
                status.as_str(),
                "succeeded" | "failed" | "unknown" | "cancelled"
            ) {
                let payload = object(vec![
                    ("conflict", PythonValue::bool(true)),
                    ("reason", text("database_terminal_no_dispatch")),
                ]);
                let prepared = self
                    .core
                    .journal
                    .last("effect_prepared", &effect_text)
                    .ok_or_else(|| self.core.invariant())?;
                let digest = prepared
                    .value()
                    .member("request_digest")
                    .and_then(|v| v.text())
                    .ok_or_else(|| self.core.invariant())?;
                let claim = prepared.value().member("claim");
                self.append_journal(
                    "settlement_committed",
                    &effect_id,
                    &digest,
                    &payload,
                    effect.member("run_id").and_then(|v| v.text()).as_deref(),
                    claim.as_ref(),
                )?;
            }
        }
        for effect_id in sets.pending_settlements {
            let effect_text = crate::journal::JournalText::from_text(&effect_id);
            let response = self
                .core
                .db
                .read(
                    HostRead::Effect {
                        effect: effect_id.clone(),
                    },
                    self.core.policy,
                )
                .await
                .map_err(|error| self.core.db_stop(&error))?;
            let Some(effect) = response.value().member("effect") else {
                continue;
            };
            if effect.member("scope_id").and_then(|v| v.text()).as_deref() != Some(scope) {
                continue;
            }
            let finish = self
                .core
                .journal
                .last("dispatch_finished", &effect_text)
                .ok_or_else(|| self.core.invariant())?;
            let stored_outcome = finish
                .value()
                .member("payload")
                .and_then(|payload| payload.member("outcome"))
                .ok_or_else(|| self.core.invariant())?;
            let stored_claim_value = finish
                .value()
                .member("claim")
                .ok_or_else(|| self.core.invariant())?;
            let journal_claim =
                ClaimToken::from_python(&stored_claim_value).map_err(|_| self.core.invariant())?;
            let status = effect
                .member("status")
                .and_then(|v| v.text())
                .ok_or_else(|| self.core.invariant())?;
            let db_state = if status == "claimed" {
                crate::worker::DbClaimState::Claimed {
                    token: effect_token(&effect).map_err(|_| self.core.invariant())?,
                }
            } else {
                crate::worker::DbClaimState::Terminal {
                    status,
                    outcome: effect.member("outcome"),
                }
            };
            let evidence = crate::worker::PendingSettlementEvidence {
                effect_id: effect_id.clone(),
                journal_outcome: stored_outcome.clone(),
                journal_claim: journal_claim.clone(),
                db_state,
            };
            let digest = finish
                .value()
                .member("request_digest")
                .and_then(|v| v.text())
                .unwrap_or_else(|| {
                    request_digest(&effect.member("request").unwrap_or_else(PythonValue::null))
                        .unwrap_or_else(|_| "0".repeat(64))
                });
            let run_id = finish
                .value()
                .member("run_id")
                .and_then(|v| v.text())
                .or_else(|| effect.member("run_id").and_then(|v| v.text()));
            match crate::worker::reconcile_original(&evidence) {
                crate::worker::ReconcileDecision::SettleOriginal => {
                    let (class, kind, result) =
                        outcome_parts(&stored_outcome).ok_or_else(|| self.core.invariant())?;
                    let committed = self
                        .settle_and_record(
                            &effect_id,
                            run_id.as_deref(),
                            &journal_claim,
                            &digest,
                            &kind,
                            class,
                            &result,
                            &stored_outcome,
                            true,
                        )
                        .await?;
                    if committed {
                        add_exact(&mut self.core.stats.reconciled, 1);
                        add_exact(&mut self.core.stats.settled, 1);
                    }
                }
                crate::worker::ReconcileDecision::RecordConflict {
                    reason,
                    conflict,
                    replacement,
                } => {
                    if self.core.journal.has("settlement_committed", &effect_text) {
                        continue;
                    }
                    let reason = match reason {
                        crate::worker::reconcile::ReconcileConflictReason::ClaimTokenChanged => {
                            "claim_token_changed"
                        }
                        crate::worker::reconcile::ReconcileConflictReason::DatabaseTerminal => {
                            "database_terminal"
                        }
                    };
                    let mut fields = vec![
                        ("conflict", PythonValue::bool(conflict)),
                        ("reason", text(reason)),
                        ("outcome", stored_outcome.clone()),
                    ];
                    if replacement.is_some() {
                        fields.push(("stored_claim", stored_claim_value.clone()));
                    }
                    let payload = object(fields);
                    let record_claim = token_value(&journal_claim)?;
                    self.append_journal(
                        "settlement_committed",
                        &effect_id,
                        &digest,
                        &payload,
                        run_id.as_deref(),
                        Some(&record_claim),
                    )?;
                }
                crate::worker::ReconcileDecision::FailClosed(_) => {
                    return Err(self.core.invariant());
                }
            }
        }
        Ok(())
    }

    /// Execute one bounded HostDb recovery command at the owner boundary and
    /// consume the already validated recovery outcome. SQL/parsing stay in db.rs.
    pub async fn recover_once(
        mut self,
        scope: &str,
    ) -> Result<(Self, crate::worker::RecoveryValidation), OwnerStop> {
        if self.core.stop.requested() {
            return Err(self.core.stop_now(OwnerStopCause::StopRequested));
        }
        self.reconcile_journal_recovery(scope).await?;
        self.core.recover_seq = self
            .core
            .recover_seq
            .checked_add(1)
            .ok_or_else(|| self.core.invariant())?;
        let canonical_scope = canonical_uuid_text(scope).ok_or_else(|| self.core.invariant())?;
        let key = format!(
            "c2-recovery:{canonical_scope}:{}:{:08x}",
            self.core.recover_seq, self.core.recovery_nonce
        );
        let outcome = self
            .core
            .db
            .recover(scope, &key, Some(16), self.core.policy)
            .await
            .map_err(|error| {
                let cause = if error.reason().contains("duplicate") {
                    OwnerStopCause::RecoveryDuplicate
                } else if error.reason().contains("recovery") {
                    OwnerStopCause::RecoveryMalformed
                } else {
                    return self.core.db_stop(&error);
                };
                self.core.stop_now(cause)
            })?;
        let report = match outcome {
            RecoveryOutcome::Applied { report, .. } => Some(report),
            RecoveryOutcome::Domain { .. } => None,
        };
        let validation = if let Some(report) = report {
            crate::worker::validate_recovery(&report, &mut self.core.stats)
                .map_err(|cause| self.core.stop_now(cause))?
        } else {
            crate::worker::RecoveryValidation {
                commands: 0.into(),
                applied: 0.into(),
                has_more: false,
                manual_debt: 0.into(),
            }
        };
        Ok((self, validation))
    }

    fn finish_noio_values(
        kind: EffectKind,
        resource_kind: Option<ResourceKind>,
        reason: NoIoReason,
        detail: Option<&str>,
    ) -> (OutcomeClass, PythonValue) {
        let failure = matches!(
            reason,
            NoIoReason::AdapterAbsent
                | NoIoReason::Preflight
                | NoIoReason::Build
                | NoIoReason::LeaseInsufficient
                | NoIoReason::PinsUnavailable
                | NoIoReason::NotInM1C2
        );
        let result = match kind {
            EffectKind::Model => object(vec![
                ("text", PythonValue::null()),
                (
                    "usage",
                    object(vec![("tokens", integer(0)), ("wall_ms", integer(0))]),
                ),
            ]),
            EffectKind::Tool => object(vec![
                ("status", text("error")),
                (
                    "output",
                    object(vec![("code", text(detail.unwrap_or(reason.as_str())))]),
                ),
                ("usage", object(vec![("wall_ms", integer(0))])),
            ]),
            EffectKind::Resource if failure => resource_failure_result(
                resource_kind.unwrap_or(ResourceKind::InspectResource),
                reason.as_str(),
            ),
            EffectKind::Resource => object(vec![
                ("v", integer(1)),
                ("observed", text("unknown")),
                ("reason", text(reason.as_str())),
            ]),
        };
        (
            if failure {
                OutcomeClass::Failure
            } else {
                OutcomeClass::Unknown
            },
            result,
        )
    }

    pub async fn finish_no_io(self, plan: NoIoPlan) -> Result<Pump<Idle>, OwnerStop> {
        let effect_id = plan.effect_id.clone();
        let _effect_identity = effect_id;
        self.finish_no_io_inner(plan).await
    }

    async fn finish_no_io_inner(mut self, plan: NoIoPlan) -> Result<Pump<Idle>, OwnerStop> {
        let effect_text = crate::journal::JournalText::from_text(&plan.effect_id);
        if self.core.journal.has("dispatch_finished", &effect_text) {
            let mut stop = self.core.invariant();
            stop.debt_ids.insert(plan.effect_id.clone());
            return Err(stop);
        }
        if self.core.stop.requested() {
            return Err(self.core.stop_now(OwnerStopCause::StopRequested));
        }
        let _bound_request = plan.bound_request();
        let (class, result) = Self::finish_noio_values(
            plan.kind,
            plan.resource_kind,
            plan.reason,
            plan.detail.as_deref(),
        );
        let outcome = outcome_value(
            class_name(class),
            plan.claim(),
            kind_name(plan.kind, plan.resource_kind),
            result.clone(),
        );
        let payload = object(vec![
            ("kind", text(kind_name(plan.kind, plan.resource_kind))),
            ("outcome", outcome.clone()),
            ("no_io", PythonValue::bool(true)),
        ]);
        let idle = self
            .core
            .db
            .assert_all_idle()
            .map_err(|error| self.core.db_stop(&error))?;
        idle.recheck().map_err(|error| self.core.db_stop(&error))?;
        self.append_journal(
            "dispatch_finished",
            &plan.effect_id,
            &plan.digest,
            &payload,
            plan.run_id.as_deref(),
            Some(&token_value(plan.claim())?),
        )?;
        add_exact(&mut self.core.stats.executed, 1);
        if plan.reason == NoIoReason::SettleReceiptLost {
            self.core.debt_ids.insert(plan.effect_id.clone());
            return Ok(self);
        }
        let committed = self
            .settle_and_record(
                &plan.effect_id,
                plan.run_id.as_deref(),
                plan.claim(),
                &plan.digest,
                kind_name(plan.kind, plan.resource_kind),
                class,
                &result,
                &outcome,
                false,
            )
            .await?;
        if committed {
            add_exact(&mut self.core.stats.settled, 1);
        }
        Ok(self)
    }

    fn prepare_model(
        &mut self,
        claimed: ClaimedEffect,
    ) -> Result<super::pending::Prepared, OwnerStop> {
        let effect_id = claimed.effect_id.clone();
        let token = claimed.token.clone();
        let digest = claimed.digest.clone();
        let run_id = claimed.run_id.clone();
        let request = claimed.request.clone();
        let (adapter_config, adapter_timeout_s, priced_at) = {
            let Some(model) = self.core.model.as_ref() else {
                return self.no_io_prepare(claimed, NoIoReason::AdapterAbsent, None);
            };
            if self.core.model_capability.is_none()
                && (model.backend.is_none() || model.secret.is_none())
            {
                return self.no_io_prepare(claimed, NoIoReason::AdapterAbsent, None);
            }
            (
                model.config.clone(),
                model.config.timeout_s,
                model.priced_at.clone(),
            )
        };
        let effect_input = object(vec![("request", request.clone())]);
        let history = claimed
            .run_id
            .as_deref()
            .map(|run| {
                crate::provider::build_history(
                    &self
                        .core
                        .journal
                        .records_for_run(&crate::journal::JournalText::from_text(run)),
                )
            })
            .unwrap_or_default();
        if claimed.pins_unavailable {
            return self.no_io_prepare(claimed, NoIoReason::PinsUnavailable, None);
        }
        let call = match build(&effect_input, &history, &claimed.pins, &adapter_config) {
            Ok(call) => call,
            Err(failure) => {
                return self.no_io_prepare(
                    claimed,
                    NoIoReason::Build,
                    Some(failure.reason().into()),
                );
            }
        };
        let cause = request
            .member("cause")
            .and_then(|v| v.text())
            .unwrap_or_default();
        let seed_messages = if matches!(cause.as_str(), "start" | "spawn") {
            PythonValue::array(call.messages.clone())
        } else {
            PythonValue::null()
        };
        let mut appended = Vec::new();
        if cause == "steer"
            && let Some(instruction) = request.member("instruction")
        {
            appended.push(object(vec![
                ("role", text("user")),
                ("content", instruction),
            ]));
        } else if cause == "respond"
            && let Some(response) = request.member("response")
            && let Ok(raw) = response.canonical_bytes()
            && let Ok(content) = String::from_utf8(raw)
        {
            appended.push(object(vec![
                ("role", text("user")),
                ("content", text(&content)),
            ]));
        }
        let prepared_payload = object(vec![
            ("kind", text("model_call")),
            ("request", request.clone()),
            ("claim", token_value(&token)?),
            ("seed_messages", seed_messages),
            ("appended_messages", PythonValue::array(appended)),
        ]);
        if !self.core.journal.has(
            "effect_prepared",
            &crate::journal::JournalText::from_text(&effect_id),
        ) {
            self.append_journal(
                "effect_prepared",
                &effect_id,
                &digest,
                &prepared_payload,
                run_id.as_deref(),
                Some(&token_value(&token)?),
            )?;
        }
        let required =
            worker_requirement_ms(adapter_timeout_s).map_err(|_| self.core.invariant())?;
        let sample = LeaseSample::capture(
            &claimed.lease,
            self.core.db.epoch(),
            &effect_id,
            &token,
            Instant::now(),
            Admission::PrepareModel,
            required,
        )
        .map_err(|_| self.core.invariant())?;
        let Some(sample) = sample else {
            return self.no_io_prepare(claimed, NoIoReason::LeaseInsufficient, None);
        };
        if self.core.model_capability.is_none() {
            let missing = {
                let Some(model) = self.core.model.as_ref() else {
                    return self.no_io_prepare(claimed, NoIoReason::AdapterAbsent, None);
                };
                model.backend.is_none() || model.secret.is_none()
            };
            if missing {
                return self.no_io_prepare(claimed, NoIoReason::AdapterAbsent, None);
            }
            let invariant = self.core.invariant();
            let model = self.core.model.as_mut().ok_or_else(|| invariant.clone())?;
            let backend = model.backend.take().ok_or_else(|| invariant.clone())?;
            let secret = model.secret.take().ok_or(invariant)?;
            self.core.model_capability =
                Some(super::pending::ModelCapabilitySlot::new(backend, secret));
        }
        let capability = self
            .core
            .model_capability
            .clone()
            .ok_or_else(|| self.core.invariant())?;
        let deadline = shared_monotonic_deadline_after(Duration::from_millis(call.timeout_ms));
        let cx = SendContext::new(DeadlineGuard::new(
            deadline,
            TicketId::from(effect_id.clone()),
            DriverEpoch::from("c2-owner"),
        ));
        let original = OriginalToken::mint(token.clone());
        let context = DispatchContext::new(
            effect_id.clone(),
            run_id,
            claimed.scope_id.clone(),
            EffectKind::Model,
            original,
            self.core.db.epoch().clone(),
            claimed.lease,
            sample,
            self.core
                .registry
                .as_ref()
                .map(|registry| registry.capture().revision().to_owned()),
            digest,
            request,
        );
        let seed = ExecutionSeed::Model(ModelSeed {
            call,
            cx,
            capability,
            priced_at,
        });
        Ok(super::pending::Prepared::Dispatch(PendingDispatch::new(
            context, seed,
        )))
    }

    fn parent_tool_call(&self, effect: &PythonValue) -> Option<ToolParent> {
        let parent_effect_id = effect.member("parent_effect_id").and_then(|v| v.text())?;
        let ordinal = effect
            .member("ordinal")
            .and_then(|v| v.number().and_then(|n| n.parse::<i64>().ok()))?;
        if ordinal < 0 {
            return None;
        }
        let finish = self.core.journal.last(
            "dispatch_finished",
            &crate::journal::JournalText::from_text(&parent_effect_id),
        )?;
        let payload = finish.value().member("payload")?;
        if let Some(assistant) = payload.member("assistant_message")
            && let Some(calls) = assistant.member("tool_calls")
            && let Some(call) = array_index(&calls, ordinal as usize)
            && let Some(id) = call.member("id").and_then(|v| v.text())
        {
            return Some(ToolParent {
                provider_id: id,
                parent_effect_id,
                ordinal,
            });
        }
        if let Some(calls) = payload.member("tool_calls")
            && let Some(call) = array_index(&calls, ordinal as usize)
            && let Some(id) = call.member("provider_id").and_then(|v| v.text())
        {
            return Some(ToolParent {
                provider_id: id,
                parent_effect_id,
                ordinal,
            });
        }
        None
    }

    fn prepare_tool(
        &mut self,
        claimed: ClaimedEffect,
    ) -> Result<super::pending::Prepared, OwnerStop> {
        if claimed.pins_unavailable {
            return self.no_io_prepare(claimed, NoIoReason::PinsUnavailable, None);
        }
        let Some(parent) = self.parent_tool_call(&claimed.effect) else {
            return self.no_io_prepare(
                claimed,
                NoIoReason::MissingParent,
                Some("tool_call_id_missing".into()),
            );
        };
        let Some(registry) = self.core.registry.as_ref() else {
            return self.no_io_prepare(claimed, NoIoReason::AdapterAbsent, None);
        };
        let revision = registry.capture();
        let spec =
            match derive_tool_execution_spec(&claimed, &revision, &known_secret_values(&self.core))
            {
                Ok(spec) => spec,
                Err(reason) => {
                    return self.no_io_prepare(claimed, NoIoReason::Preflight, Some(reason.into()));
                }
            };
        let prepared = match prepare_tool(spec, claimed.effect_id.clone(), claimed.token.clone()) {
            Ok(prepared) => prepared,
            Err(rejection) => {
                return self.no_io_prepare(
                    claimed,
                    NoIoReason::Preflight,
                    Some(rejection.reason().into()),
                );
            }
        };
        let required =
            tool_requirement_ms(prepared.timeout_ms).map_err(|_| self.core.invariant())?;
        let sample = LeaseSample::capture_identity(
            &claimed.lease,
            self.core.db.epoch(),
            &claimed.effect_id,
            &claimed.token,
            Instant::now(),
            Admission::ToolSpawn,
            required,
        )
        .map_err(|_| self.core.invariant())?;
        let prepared_payload = object(vec![
            ("kind", text("tool_call")),
            ("request", claimed.request.clone()),
            ("claim", token_value(&claimed.token)?),
        ]);
        if !self.core.journal.has(
            "effect_prepared",
            &crate::journal::JournalText::from_text(&claimed.effect_id),
        ) {
            self.append_journal(
                "effect_prepared",
                &claimed.effect_id,
                &claimed.digest,
                &prepared_payload,
                claimed.run_id.as_deref(),
                Some(&token_value(&claimed.token)?),
            )?;
        }
        let original = OriginalToken::mint(claimed.token.clone());
        let mut context = DispatchContext::new(
            claimed.effect_id.clone(),
            claimed.run_id.clone(),
            claimed.scope_id.clone(),
            EffectKind::Tool,
            original,
            self.core.db.epoch().clone(),
            claimed.lease,
            sample,
            self.core
                .registry
                .as_ref()
                .map(|registry| registry.capture().revision().to_owned()),
            claimed.digest.clone(),
            claimed.request.clone(),
        );
        context.tool_parent = Some(parent);
        Ok(super::pending::Prepared::Dispatch(PendingDispatch::new(
            context,
            ExecutionSeed::Tool(prepared),
        )))
    }

    fn prepare_resource(
        &mut self,
        claimed: ClaimedEffect,
    ) -> Result<super::pending::Prepared, OwnerStop> {
        let kind = claimed.resource_kind.ok_or_else(|| self.core.invariant())?;
        if self.core.registry.is_none() {
            return self.no_io_prepare(claimed, NoIoReason::NotInM1C2, None);
        }
        let prepared_payload = object(vec![
            ("kind", text(kind.as_str())),
            ("request", claimed.request.clone()),
            ("claim", token_value(&claimed.token)?),
        ]);
        if !self.core.journal.has(
            "effect_prepared",
            &crate::journal::JournalText::from_text(&claimed.effect_id),
        ) {
            self.append_journal(
                "effect_prepared",
                &claimed.effect_id,
                &claimed.digest,
                &prepared_payload,
                claimed.run_id.as_deref(),
                Some(&token_value(&claimed.token)?),
            )?;
        }
        let Some(registry) = self.core.registry.as_ref() else {
            return Err(self.core.invariant());
        };
        let revision = registry.capture();
        let (prepared, protocol, operation, policy, timeout_ms) =
            match derive_resource_execution_spec(
                &claimed,
                &revision,
                kind,
                &known_secret_values(&self.core),
            ) {
                Ok(spec) => {
                    match prepare_tool(spec, claimed.effect_id.clone(), claimed.token.clone()) {
                        Ok(input) => {
                            let crate::dispatch::pending::ToolInput {
                                prepared,
                                protocol,
                                operation,
                                policy,
                                timeout_ms,
                                ..
                            } = input;
                            (prepared, protocol, operation, policy, timeout_ms)
                        }
                        Err(rejection) => {
                            return self.no_io_prepare(
                                claimed,
                                NoIoReason::Preflight,
                                Some(rejection.reason().into()),
                            );
                        }
                    }
                }
                Err(reason @ ("install_not_found" | "adapter_not_approved")) => {
                    return self.no_io_prepare(
                        claimed,
                        NoIoReason::AdapterAbsent,
                        Some(reason.into()),
                    );
                }
                Err(reason) => {
                    return self.no_io_prepare(claimed, NoIoReason::Preflight, Some(reason.into()));
                }
            };
        let required = tool_requirement_ms(timeout_ms).map_err(|_| self.core.invariant())?;
        let sample = LeaseSample::capture_identity(
            &claimed.lease,
            self.core.db.epoch(),
            &claimed.effect_id,
            &claimed.token,
            Instant::now(),
            Admission::ToolSpawn,
            required,
        )
        .map_err(|_| self.core.invariant())?;
        let original = OriginalToken::mint(claimed.token.clone());
        let input = ResourceInput::new(
            claimed.effect_id.clone(),
            claimed.token.clone(),
            kind,
            claimed.request.clone(),
            prepared,
            protocol,
            operation,
            policy,
            timeout_ms,
        );
        let mut context = DispatchContext::new(
            claimed.effect_id.clone(),
            claimed.run_id.clone(),
            claimed.scope_id.clone(),
            EffectKind::Resource,
            original,
            self.core.db.epoch().clone(),
            claimed.lease,
            sample,
            self.core
                .registry
                .as_ref()
                .map(|registry| registry.capture().revision().to_owned()),
            claimed.digest.clone(),
            claimed.request.clone(),
        );
        context.resource_kind = Some(kind);
        Ok(super::pending::Prepared::Dispatch(PendingDispatch::new(
            context,
            ExecutionSeed::Resource(input),
        )))
    }

    pub fn begin_dispatch(self, pending: PendingDispatch) -> Result<Pump<InFlight>, OwnerStop> {
        let effect_id = pending.effect_id().to_owned();
        let guard = pre_dispatch_journal_guard(&self.core.journal, &effect_id);
        if guard != PreDispatchJournalGuard::Clean {
            let mut stop = self.core.invariant();
            if guard == PreDispatchJournalGuard::StartedWithoutFinished {
                stop.debt_ids.insert(effect_id);
            }
            return Err(stop);
        }
        self.begin_dispatch_clean(pending)
    }

    fn begin_dispatch_clean(self, pending: PendingDispatch) -> Result<Pump<InFlight>, OwnerStop> {
        let effect_id = pending.effect_id().to_owned();
        let mut started_without_finished = false;
        match self.begin_dispatch_inner(pending, &mut started_without_finished) {
            Ok(inflight) => Ok(inflight),
            Err(mut stop) => {
                if started_without_finished {
                    stop.debt_ids.insert(effect_id);
                }
                Err(stop)
            }
        }
    }

    fn begin_dispatch_inner(
        mut self,
        pending: PendingDispatch,
        started_without_finished: &mut bool,
    ) -> Result<Pump<InFlight>, OwnerStop> {
        if self.core.stop.requested() {
            return Err(self.core.stop_now(OwnerStopCause::StopRequested));
        }
        let (context, seed) = pending.split_with_seed();
        context
            .lease_sample
            .verify_current(
                &context.epoch,
                &context.effect_id,
                context.original_token.claim(),
            )
            .map_err(|_| self.core.invariant())?;
        let idle = self
            .core
            .db
            .assert_all_idle()
            .map_err(|error| self.core.db_stop(&error))?;
        idle.recheck().map_err(|error| self.core.db_stop(&error))?;
        let token = context.original_token.claim().clone();
        let claim_value = token_value(&token)?;
        let payload = match context.kind {
            EffectKind::Model => {
                let prepared = match &seed {
                    ExecutionSeed::Model(seed) => seed.call.body.clone(),
                    _ => return Err(self.core.invariant()),
                };
                object(vec![
                    ("kind", text("model_call")),
                    ("request", context.request.clone()),
                    ("claim", claim_value.clone()),
                    ("prepared", prepared),
                ])
            }
            EffectKind::Tool => {
                let Some(parent) = context.tool_parent.as_ref() else {
                    return Err(self.core.invariant());
                };
                object(vec![
                    ("kind", text("tool_call")),
                    ("request", context.request.clone()),
                    ("claim", claim_value.clone()),
                    ("provider_tool_call_id", text(&parent.provider_id)),
                ])
            }
            EffectKind::Resource => {
                let kind = match &seed {
                    ExecutionSeed::Resource(input) => input.kind.as_str(),
                    _ => return Err(self.core.invariant()),
                };
                object(vec![
                    ("kind", text(kind)),
                    ("request", context.request.clone()),
                    ("claim", claim_value.clone()),
                ])
            }
        };
        self.append_journal(
            "dispatch_started",
            &context.effect_id,
            &context.digest,
            &payload,
            context.run_id.as_deref(),
            Some(&claim_value),
        )?;
        *started_without_finished = !self.core.journal.has(
            "dispatch_finished",
            &crate::journal::JournalText::from_text(&context.effect_id),
        );
        let permit = ModelPermit::mint(
            context.effect_id.clone(),
            token,
            self.core.db.epoch().clone(),
        );
        let pending = PendingDispatch::new(context, seed);
        let (context, input) = pending.split_model(permit);
        Ok(Pump {
            core: self.core,
            state: InFlight {
                context,
                input: Some(input),
            },
        })
    }
}

impl<S> Pump<S> {
    async fn reconcile_durable_finish(&mut self, effect_id: &str) -> Result<(), OwnerStop> {
        let effect_text = crate::journal::JournalText::from_text(effect_id);
        let stored_finished = self
            .core
            .journal
            .last("dispatch_finished", &effect_text)
            .ok_or_else(|| self.core.invariant())?;
        let stored_outcome = stored_finished
            .value()
            .member("payload")
            .and_then(|payload| payload.member("outcome"))
            .ok_or_else(|| self.core.invariant())?;
        let stored_claim_value = stored_finished
            .value()
            .member("claim")
            .ok_or_else(|| self.core.invariant())?;
        let journal_claim =
            ClaimToken::from_python(&stored_claim_value).map_err(|_| self.core.invariant())?;
        let digest = stored_finished
            .value()
            .member("request_digest")
            .and_then(|value| value.text())
            .ok_or_else(|| self.core.invariant())?;
        let run_id = stored_finished
            .value()
            .member("run_id")
            .and_then(|value| value.text());
        let response = self
            .core
            .db
            .read(
                HostRead::Effect {
                    effect: effect_id.to_owned(),
                },
                self.core.policy,
            )
            .await
            .map_err(|error| self.core.db_stop(&error))?;
        let effect = response
            .value()
            .member("effect")
            .ok_or_else(|| self.core.invariant())?;
        let status = effect
            .member("status")
            .and_then(|value| value.text())
            .ok_or_else(|| self.core.invariant())?;
        let db_state = if status == "claimed" {
            crate::worker::DbClaimState::Claimed {
                token: effect_token(&effect).map_err(|_| self.core.invariant())?,
            }
        } else if matches!(
            status.as_str(),
            "succeeded" | "failed" | "unknown" | "cancelled"
        ) {
            crate::worker::DbClaimState::Terminal {
                status,
                outcome: effect.member("outcome"),
            }
        } else {
            return Err(self.core.invariant());
        };
        let evidence = crate::worker::PendingSettlementEvidence {
            effect_id: effect_id.to_owned(),
            journal_outcome: stored_outcome.clone(),
            journal_claim: journal_claim.clone(),
            db_state,
        };
        match crate::worker::reconcile_original(&evidence) {
            crate::worker::ReconcileDecision::SettleOriginal => {
                let (class, kind, result) =
                    outcome_parts(&stored_outcome).ok_or_else(|| self.core.invariant())?;
                let committed = self
                    .settle_and_record(
                        effect_id,
                        run_id.as_deref(),
                        &journal_claim,
                        &digest,
                        &kind,
                        class,
                        &result,
                        &stored_outcome,
                        true,
                    )
                    .await?;
                if committed {
                    add_exact(&mut self.core.stats.reconciled, 1);
                    add_exact(&mut self.core.stats.settled, 1);
                }
            }
            crate::worker::ReconcileDecision::RecordConflict {
                reason,
                conflict,
                replacement,
            } => {
                if self.core.journal.has("settlement_committed", &effect_text) {
                    return Ok(());
                }
                let reason = match reason {
                    crate::worker::reconcile::ReconcileConflictReason::ClaimTokenChanged => {
                        "claim_token_changed"
                    }
                    crate::worker::reconcile::ReconcileConflictReason::DatabaseTerminal => {
                        "database_terminal"
                    }
                };
                let mut fields = vec![
                    ("conflict", PythonValue::bool(conflict)),
                    ("reason", text(reason)),
                    ("outcome", stored_outcome.clone()),
                ];
                if replacement.is_some() {
                    fields.push(("stored_claim", stored_claim_value.clone()));
                }
                let payload = object(fields);
                let record_claim = token_value(&journal_claim)?;
                self.append_journal(
                    "settlement_committed",
                    effect_id,
                    &digest,
                    &payload,
                    run_id.as_deref(),
                    Some(&record_claim),
                )?;
            }
            crate::worker::ReconcileDecision::FailClosed(_) => {
                return Err(self.core.invariant());
            }
        }
        Ok(())
    }

    fn append_journal(
        &mut self,
        event: &str,
        effect_id: &str,
        digest: &str,
        payload: &PythonValue,
        run_id: Option<&str>,
        claim: Option<&PythonValue>,
    ) -> Result<(), OwnerStop> {
        self.core
            .journal
            .append(event, effect_id, digest, payload, run_id, claim)
            .map(|_| ())
            .map_err(|_| {
                let mut stop = self.core.journal_stop();
                if matches!(event, "dispatch_started" | "dispatch_finished") {
                    stop.debt_ids.insert(effect_id.to_owned());
                }
                stop
            })
    }

    fn settle_response_stop(&self, effect_id: &str, cause: OwnerStopCause) -> OwnerStop {
        let mut stop = self.core.stop_now(cause);
        let effect_text = crate::journal::JournalText::from_text(effect_id);
        if self.core.journal.has("dispatch_finished", &effect_text)
            && !self.core.journal.has("settlement_committed", &effect_text)
        {
            stop.debt_ids.insert(effect_id.to_owned());
        }
        stop
    }

    fn malformed_settle_response(&self, effect_id: &str) -> OwnerStop {
        self.settle_response_stop(effect_id, OwnerStopCause::InvariantViolation)
    }

    fn fair_settle_response_accepted(
        &self,
        response: &PythonValue,
        effect_id: &str,
    ) -> Result<bool, OwnerStop> {
        let valid_version = response
            .member("v")
            .is_some_and(|value| value.category() == "int" && value.number() == Some("1"));
        if response.object_len().is_none() || !valid_version {
            return Err(self.malformed_settle_response(effect_id));
        }
        if let Some(error) = response.member("error") {
            let code = if error.object_len().is_some() {
                error.member("code").and_then(|value| value.text())
            } else {
                None
            };
            let Some(code) = code else {
                return Err(self.malformed_settle_response(effect_id));
            };
            if code == "receipt_conflict" || code == "stale_claim" {
                return Ok(false);
            }
            return Err(self.settle_response_stop(effect_id, OwnerStopCause::DbFailure));
        }
        let valid_disposition = response
            .member("disposition")
            .and_then(|value| value.text())
            .is_some_and(|disposition| disposition == "committed" || disposition == "replay");
        let valid_effect = response
            .member("effect_id")
            .and_then(|value| value.text())
            .as_deref()
            == Some(effect_id);
        let valid_emitted = response
            .member("emitted")
            .is_some_and(|value| value.category() == "list");
        let valid_revision = response
            .member("revision")
            .is_some_and(|value| value.category() == "int");
        if !valid_disposition || !valid_effect || !valid_emitted || !valid_revision {
            return Err(self.malformed_settle_response(effect_id));
        }
        Ok(true)
    }

    #[allow(clippy::too_many_arguments)]
    async fn settle_and_record(
        &mut self,
        effect_id: &str,
        run_id: Option<&str>,
        token: &ClaimToken,
        digest: &str,
        kind: &str,
        class: OutcomeClass,
        result: &PythonValue,
        outcome: &PythonValue,
        reconciled: bool,
    ) -> Result<bool, OwnerStop> {
        if self.core.journal.has(
            "settlement_committed",
            &crate::journal::JournalText::from_text(effect_id),
        ) {
            return Ok(true);
        }
        let raw = result
            .canonical_bytes()
            .map_err(|_| self.core.invariant())?;
        let settlement = SettlementResult::from_python_source(&raw, self.core.policy)
            .map_err(|error| self.core.db_stop(&error))?;
        let idle = self
            .core
            .db
            .assert_all_idle()
            .map_err(|error| self.core.db_stop(&error))?;
        idle.recheck().map_err(|error| self.core.db_stop(&error))?;
        let response = self
            .core
            .db
            .settle(effect_id, token, class, kind, &settlement, self.core.policy)
            .await
            .map_err(|error| {
                let mut stop = self.core.db_stop(&error);
                let effect_text = crate::journal::JournalText::from_text(effect_id);
                if self.core.journal.has("dispatch_finished", &effect_text)
                    && !self.core.journal.has("settlement_committed", &effect_text)
                {
                    stop.debt_ids.insert(effect_id.to_owned());
                }
                stop
            })?;
        if !self.fair_settle_response_accepted(response.value(), effect_id)? {
            return Ok(false);
        }
        let idle = self
            .core
            .db
            .assert_all_idle()
            .map_err(|error| self.core.db_stop(&error))?;
        idle.recheck().map_err(|error| self.core.db_stop(&error))?;
        let mut fields = vec![
            ("outcome", outcome.clone()),
            ("response", response.value().clone()),
        ];
        if reconciled {
            fields.push(("reconciled", PythonValue::bool(true)));
        }
        let payload = object(fields);
        self.append_journal(
            "settlement_committed",
            effect_id,
            digest,
            &payload,
            run_id,
            Some(&token_value(token)?),
        )?;
        Ok(true)
    }
}

impl Pump<InFlight> {
    pub fn context(&self) -> &DispatchContext {
        &self.state.context
    }

    pub async fn execute_captured(mut self) -> Result<(Self, ExecutionReport), OwnerStop> {
        let effect_id = self.state.context.effect_id.clone();
        if self.core.stop.requested() {
            let mut stop = self.core.stop_now(OwnerStopCause::StopRequested);
            if self.core.journal.has(
                "dispatch_started",
                &crate::journal::JournalText::from_text(&effect_id),
            ) {
                stop.debt_ids.insert(effect_id.clone());
            }
            return Err(stop);
        }
        if self.state.input.is_none() {
            let mut stop = self.core.invariant();
            if self.core.journal.has(
                "dispatch_started",
                &crate::journal::JournalText::from_text(&effect_id),
            ) {
                stop.debt_ids.insert(effect_id.clone());
            }
            return Err(stop);
        }
        let input = self
            .state
            .input
            .take()
            .ok_or_else(|| self.core.invariant())?;
        let report = {
            let context = &self.state.context;
            context
                .lease_sample
                .verify_current(
                    &context.epoch,
                    &context.effect_id,
                    context.original_token.claim(),
                )
                .map_err(|_| {
                    let mut stop = self.core.invariant();
                    if self.core.journal.has(
                        "dispatch_started",
                        &crate::journal::JournalText::from_text(&effect_id),
                    ) {
                        stop.debt_ids.insert(effect_id.clone());
                    }
                    stop
                })?;
            crate::worker::execute_captured(
                input,
                Some(&context.lease),
                &context.epoch,
                self.core.stop_handle(),
            )
            .await
            .map_err(|error| {
                let mut stop = match error {
                    crate::worker::ExecuteAdmissionError::StopRequested => {
                        self.core.stop_now(OwnerStopCause::StopRequested)
                    }
                    crate::worker::ExecuteAdmissionError::MissingLeaseObservation
                    | crate::worker::ExecuteAdmissionError::MissingToolAdmission
                    | crate::worker::ExecuteAdmissionError::LeaseIdentity(_) => {
                        self.core.invariant()
                    }
                };
                if self.core.journal.has(
                    "dispatch_started",
                    &crate::journal::JournalText::from_text(&effect_id),
                ) {
                    stop.debt_ids.insert(effect_id.clone());
                }
                stop
            })?
        };
        Ok((self, report))
    }

    pub async fn finish_original(self, report: ExecutionReport) -> Result<Pump<Idle>, OwnerStop> {
        let effect_id = self.state.context.effect_id.clone();
        let _effect_identity = effect_id;
        self.finish_original_inner(report).await
    }

    async fn finish_original_inner(
        mut self,
        report: ExecutionReport,
    ) -> Result<Pump<Idle>, OwnerStop> {
        let (
            effect_id,
            run_id,
            context_kind,
            context_resource_kind,
            request,
            digest,
            original_claim,
            tool_parent,
        ) = {
            let context = &self.state.context;
            (
                context.effect_id.clone(),
                context.run_id.clone(),
                context.kind,
                context.resource_kind,
                context.request.clone(),
                context.digest.clone(),
                context.original_token.claim().clone(),
                context.tool_parent.clone(),
            )
        };
        {
            let context = &self.state.context;
            let _captured_proof_fields = (
                &context.scope_id,
                &context.lease,
                &context.registry_revision,
            );
        }
        let (class, result, reason) =
            outcome_projection(&report.outcome, context_kind, context_resource_kind);
        let kind = concrete_kind(context_kind, context_resource_kind, &report.outcome);
        let outcome = outcome_value(class_name(class), &original_claim, kind, result.clone());
        let wall = report.wall_ms().decimal();
        let payload = finish_payload(
            context_kind,
            kind,
            &request,
            &original_claim,
            &outcome,
            &result,
            reason.as_deref(),
            &wall,
            &report,
            tool_parent.as_ref(),
        );
        let effect_text = crate::journal::JournalText::from_text(&effect_id);
        if self.core.journal.has("dispatch_finished", &effect_text) {
            let reread = self
                .core
                .db
                .read(
                    HostRead::Effect {
                        effect: effect_id.clone(),
                    },
                    self.core.policy,
                )
                .await
                .map_err(|error| self.core.db_stop(&error))?;
            let effect = reread
                .value()
                .member("effect")
                .ok_or_else(|| self.core.invariant())?;
            let status = effect
                .member("status")
                .and_then(|value| value.text())
                .ok_or_else(|| self.core.invariant())?;
            let stored_finished = self
                .core
                .journal
                .last("dispatch_finished", &effect_text)
                .ok_or_else(|| self.core.invariant())?;
            let stored_outcome = stored_finished
                .value()
                .member("payload")
                .and_then(|payload| payload.member("outcome"))
                .ok_or_else(|| self.core.invariant())?;
            let stored_claim_value = stored_finished
                .value()
                .member("claim")
                .ok_or_else(|| self.core.invariant())?;
            let journal_claim =
                ClaimToken::from_python(&stored_claim_value).map_err(|_| self.core.invariant())?;
            let db_state = if status == "claimed" {
                let current = effect_token(&effect).map_err(|_| self.core.invariant())?;
                crate::worker::DbClaimState::Claimed { token: current }
            } else if matches!(
                status.as_str(),
                "succeeded" | "failed" | "unknown" | "cancelled"
            ) {
                crate::worker::DbClaimState::Terminal {
                    status,
                    outcome: effect.member("outcome"),
                }
            } else {
                return Err(self.core.invariant());
            };
            let evidence = crate::worker::PendingSettlementEvidence {
                effect_id: effect_id.clone(),
                journal_outcome: stored_outcome.clone(),
                journal_claim: journal_claim.clone(),
                db_state,
            };
            match crate::worker::reconcile_original(&evidence) {
                crate::worker::ReconcileDecision::SettleOriginal => {
                    let (stored_class, stored_kind, stored_result) =
                        outcome_parts(&stored_outcome).ok_or_else(|| self.core.invariant())?;
                    let committed = self
                        .settle_and_record(
                            &effect_id,
                            run_id.as_deref(),
                            &journal_claim,
                            &digest,
                            &stored_kind,
                            stored_class,
                            &stored_result,
                            &stored_outcome,
                            true,
                        )
                        .await?;
                    if committed {
                        add_exact(&mut self.core.stats.reconciled, 1);
                        add_exact(&mut self.core.stats.settled, 1);
                    }
                }
                crate::worker::ReconcileDecision::RecordConflict {
                    reason,
                    conflict,
                    replacement,
                } => {
                    if !self.core.journal.has("settlement_committed", &effect_text) {
                        let reason = match reason {
                            crate::worker::reconcile::ReconcileConflictReason::ClaimTokenChanged => {
                                "claim_token_changed"
                            }
                            crate::worker::reconcile::ReconcileConflictReason::DatabaseTerminal => {
                                "database_terminal"
                            }
                        };
                        let mut fields = vec![
                            ("conflict", PythonValue::bool(conflict)),
                            ("reason", text(reason)),
                            ("outcome", stored_outcome.clone()),
                        ];
                        if replacement.is_some() {
                            fields.push(("stored_claim", stored_claim_value.clone()));
                        }
                        let reconcile_payload = object(fields);
                        let record_claim = token_value(&journal_claim)?;
                        self.append_journal(
                            "settlement_committed",
                            &effect_id,
                            &digest,
                            &reconcile_payload,
                            run_id.as_deref(),
                            Some(&record_claim),
                        )?;
                    }
                }
                crate::worker::ReconcileDecision::FailClosed(_) => {
                    return Err(self.core.invariant());
                }
            }
            return Ok(Pump {
                core: self.core,
                state: Idle,
            });
        }
        self.append_journal(
            "dispatch_finished",
            &effect_id,
            &digest,
            &payload,
            run_id.as_deref(),
            Some(&token_value(&original_claim)?),
        )?;
        let committed = self
            .settle_and_record(
                &effect_id,
                run_id.as_deref(),
                &original_claim,
                &digest,
                kind,
                class,
                &result,
                &outcome,
                false,
            )
            .await?;
        add_exact(&mut self.core.stats.executed, 1);
        if committed {
            add_exact(&mut self.core.stats.settled, 1);
        }
        Ok(Pump {
            core: self.core,
            state: Idle,
        })
    }
}

pub struct ClaimSelection {
    pub effect_id: String,
    pub kind: EffectKind,
    /// Selection input is not lease authority. Claim lease and worker admission
    /// remain derived from owner model configuration or approved registry entries.
    pub adapter_timeout_s: Option<f64>,
    pub resource_kind: Option<ResourceKind>,
}

#[allow(clippy::large_enum_variant)]
pub enum ClaimOutcome {
    Conflict,
    Claimed(ClaimedEffect),
}

pub struct ClaimedEffect {
    pub(crate) effect_id: String,
    pub(crate) run_id: Option<String>,
    pub(crate) scope_id: String,
    pub(crate) kind: EffectKind,
    pub(crate) resource_kind: Option<ResourceKind>,
    pub(crate) adapter_timeout_s: Option<f64>,
    pub(crate) token: ClaimToken,
    pub(crate) effect: PythonValue,
    pub(crate) request: PythonValue,
    pub(crate) digest: String,
    pub(crate) lease: crate::clock::LeaseObservation,
    pub(crate) pins: Vec<PythonValue>,
    pub(crate) pins_unavailable: bool,
    pub(crate) install: Option<PythonValue>,
}

impl ClaimedEffect {
    pub fn effect_id(&self) -> &str {
        &self.effect_id
    }

    pub fn token(&self) -> &ClaimToken {
        &self.token
    }
}

fn outcome_parts(outcome: &PythonValue) -> Option<(OutcomeClass, String, PythonValue)> {
    let class = match outcome.member("class")?.text()?.as_str() {
        "success" => OutcomeClass::Success,
        "failure" => OutcomeClass::Failure,
        "unknown" => OutcomeClass::Unknown,
        _ => return None,
    };
    let body = outcome.member("body")?;
    let kind = body.member("kind")?.text()?;
    let result = body.member("result")?;
    Some((class, kind, result))
}

fn python_uuid_order_key(value: &str) -> Option<(u128, String)> {
    let deurned = value.replace("urn:", "").replace("uuid:", "");
    let stripped = deurned.trim_matches(|ch| ch == '{' || ch == '}');
    let compact = stripped
        .chars()
        .filter(|ch| *ch != '-')
        .collect::<String>()
        .to_ascii_lowercase();
    if compact.len() != 32 || !compact.chars().all(|ch| ch.is_ascii_hexdigit()) {
        return None;
    }
    let key = u128::from_str_radix(&compact, 16).ok()?;
    let canonical = format!(
        "{}-{}-{}-{}-{}",
        &compact[0..8],
        &compact[8..12],
        &compact[12..16],
        &compact[16..20],
        &compact[20..32]
    );
    Some((key, canonical))
}

fn python_array(value: &PythonValue) -> Vec<PythonValue> {
    value
        .view()
        .array_items()
        .map(|items| {
            items
                .filter_map(|view| value.subtree(view))
                .collect::<Vec<_>>()
        })
        .unwrap_or_default()
}

fn array_index(value: &PythonValue, index: usize) -> Option<PythonValue> {
    let view = value.view().array_items()?.nth(index)?;
    value.subtree(view)
}

fn install_key(row: &PythonValue) -> Result<InstallKey, &'static str> {
    let get = |key: &str| {
        row.member(key)
            .and_then(|v| v.text())
            .ok_or("install_shape")
    };
    InstallKey::new(
        &get("identity")?,
        &get("version")?,
        &get("manifest_digest")?,
        &get("artifact_digest")?,
        &get("adapter_digest")?,
    )
    .map_err(|_| "install_shape")
}

fn runtime_digest_for(
    revision: &crate::registry::RegistryRevision,
    adapter_id: &str,
) -> Option<String> {
    let document =
        PythonValue::parse_utf8(revision.source().bytes(), PythonPolicy::default()).ok()?;
    let entries = document.member("entries")?;
    for item in python_array(&entries) {
        let entry = item.member("entry")?;
        if entry.member("adapter_id").and_then(|v| v.text()).as_deref() == Some(adapter_id) {
            return item.member("execution")?.member("runtime_digest")?.text();
        }
    }
    None
}

fn process_source_env() -> BTreeMap<String, String> {
    std::env::vars_os()
        .filter_map(
            |(key, value)| match (key.into_string(), value.into_string()) {
                (Ok(key), Ok(value)) => Some((key, value)),
                _ => None,
            },
        )
        .collect()
}

fn known_secret_values(core: &OwnerCore) -> Vec<Vec<u8>> {
    if let Some(secret) = core.model.as_ref().and_then(|model| model.secret.as_ref()) {
        if secret.present() {
            return vec![secret.as_str().as_bytes().to_vec()];
        }
        return Vec::new();
    }
    if let Some(slot) = core.model_capability.as_ref() {
        let guard = slot.lock();
        if let Some(capability) = guard.as_ref() {
            if capability.secret.present() {
                return vec![capability.secret.as_str().as_bytes().to_vec()];
            }
        }
    }
    Vec::new()
}

fn build_process_frame(
    protocol: Protocol,
    operation: Operation,
    reservation: &str,
    args: &PythonValue,
    tool_key: Option<&str>,
) -> Result<Vec<u8>, &'static str> {
    let reservation = text(reservation);
    match protocol {
        Protocol::LegacyV1 => line_json::build_v1(operation, reservation.view(), args)
            .map(|frame| frame.bytes)
            .map_err(|_| "bad_request"),
        Protocol::LineJsonV2 => {
            let tool = tool_key.map(text);
            line_json::build_v2(
                operation,
                reservation.view(),
                args,
                tool.as_ref().map(|value| value.view()),
            )
            .map(|frame| frame.bytes)
            .map_err(|_| "bad_request")
        }
    }
}

fn entry_runtime_digest(
    revision: &crate::registry::RegistryRevision,
    entry: &RegistryEntry,
) -> Result<String, &'static str> {
    runtime_digest_for(revision, entry.adapter_id()).ok_or("runtime_digest_unbound")
}

fn tool_entry_timeout(entry: &RegistryEntry, key: &str) -> Result<i64, &'static str> {
    let timeout = match entry {
        RegistryEntry::Adapter(adapter) => adapter.tool().timeout_ms(),
        RegistryEntry::Plugin(plugin) => plugin
            .tools
            .iter()
            .find(|tool| tool.key() == key)
            .ok_or("tool_not_approved")?
            .timeout_ms(),
    };
    i64::try_from(timeout).map_err(|_| "timeout_invalid")
}

fn resource_entry_timeout(entry: &RegistryEntry) -> Result<i64, &'static str> {
    let timeout = match entry {
        RegistryEntry::Adapter(adapter) => adapter.timeout_ms,
        RegistryEntry::Plugin(plugin) => plugin.timeout_ms,
    };
    i64::try_from(timeout).map_err(|_| "timeout_invalid")
}

fn derive_tool_execution_spec(
    claimed: &ClaimedEffect,
    revision: &crate::registry::RegistryRevision,
    known_secret_values: &[Vec<u8>],
) -> Result<ToolExecutionSpec, &'static str> {
    let key = claimed
        .request
        .member("key")
        .and_then(|v| v.text())
        .ok_or("tool_request_invalid")?;
    let args = claimed
        .request
        .member("args")
        .filter(|v| v.view().object_items().is_some())
        .ok_or("tool_request_invalid")?;
    let pin_id = claimed
        .effect
        .member("pin_id")
        .and_then(|v| v.text())
        .ok_or("pin_missing")?;
    let pin = claimed
        .pins
        .iter()
        .find(|pin| pin.member("pin_id").and_then(|v| v.text()).as_deref() == Some(pin_id.as_str()))
        .ok_or("pin_not_found")?;
    let install_row = claimed.install.as_ref().ok_or("install_not_found")?;
    let install = install_key(install_row)?;
    let descriptor = pin
        .member("descriptor")
        .ok_or("descriptor_missing")?
        .canonical_bytes()
        .map_err(|_| "descriptor_missing")?;
    let descriptor_digest = pin
        .member("descriptor_digest")
        .and_then(|v| v.text())
        .ok_or("descriptor_digest_missing")?;
    let view = PinView::from_parts(Some(key.clone()), &descriptor, &descriptor_digest)
        .map_err(|_| "descriptor_missing")?;
    let entry = revision
        .lookup_install(&install)
        .map_err(|_| "adapter_not_approved")?;
    let binding = match entry {
        RegistryEntry::Adapter(adapter) => {
            if adapter.tool_key != key {
                return Err("tool_not_approved");
            }
            revision
                .match_pin(&install, &view)
                .map_err(|_| "descriptor_mismatch")?
        }
        RegistryEntry::Plugin(_) => revision
            .match_tool(&install, &view, &key)
            .map_err(|_| "tool_not_approved")?,
    };
    let entry = binding.entry.clone();
    let protocol = match entry {
        RegistryEntry::Adapter(_) => Protocol::LegacyV1,
        RegistryEntry::Plugin(_) => Protocol::LineJsonV2,
    };
    let runtime_digest = entry_runtime_digest(revision, &entry)?;
    let reservation = format!("v24:tool_call:{}", claimed.effect_id);
    let stdin = build_process_frame(protocol, Operation::Invoke, &reservation, &args, Some(&key))?;
    let timeout = tool_entry_timeout(&entry, &key)?;
    let mut entry = entry;
    if let RegistryEntry::Plugin(plugin) = &mut entry {
        plugin.timeout_ms = u64::try_from(timeout).map_err(|_| "timeout_invalid")?;
    }
    Ok(ToolExecutionSpec {
        entry,
        runtime_digest,
        source_env: process_source_env(),
        known_secret_values: known_secret_values.to_vec(),
        stdin,
        protocol,
        operation: Operation::Invoke,
        policy: PythonPolicy::default(),
    })
}

fn derive_resource_execution_spec(
    claimed: &ClaimedEffect,
    revision: &crate::registry::RegistryRevision,
    kind: ResourceKind,
    known_secret_values: &[Vec<u8>],
) -> Result<ToolExecutionSpec, &'static str> {
    let install_row = claimed.install.as_ref().ok_or("install_not_found")?;
    let install = install_key(install_row)?;
    let entry = revision
        .lookup_install(&install)
        .map_err(|_| "adapter_not_approved")?
        .clone();
    let protocol = match entry {
        RegistryEntry::Adapter(_) => Protocol::LegacyV1,
        RegistryEntry::Plugin(_) => Protocol::LineJsonV2,
    };
    let install_id = claimed
        .request
        .member("install_id")
        .and_then(|v| v.text())
        .ok_or("request_invalid")?;
    let (operation, reservation, args) = match kind {
        ResourceKind::HostPrepare | ResourceKind::HostRelease => {
            let operation = if kind == ResourceKind::HostPrepare {
                Operation::Prepare
            } else {
                Operation::Release
            };
            let reservation = claimed
                .request
                .member("reservation")
                .and_then(|v| v.text())
                .ok_or("reservation_invalid")?;
            (
                operation,
                reservation,
                object(vec![("install_id", text(&install_id))]),
            )
        }
        ResourceKind::InspectResource => {
            let target = claimed
                .request
                .member("target")
                .and_then(|v| v.text())
                .ok_or("inspect_request_invalid")?;
            let reservation = claimed
                .request
                .member("target_reservation")
                .and_then(|v| v.text())
                .ok_or("inspect_request_invalid")?;
            (
                Operation::Inspect,
                reservation,
                object(vec![
                    ("install_id", text(&install_id)),
                    ("target", text(&target)),
                ]),
            )
        }
    };
    let stdin = build_process_frame(protocol, operation, &reservation, &args, None)?;
    let runtime_digest = entry_runtime_digest(revision, &entry)?;
    let _timeout = resource_entry_timeout(&entry)?;
    Ok(ToolExecutionSpec {
        entry,
        runtime_digest,
        source_env: process_source_env(),
        known_secret_values: known_secret_values.to_vec(),
        stdin,
        protocol,
        operation,
        policy: PythonPolicy::default(),
    })
}

fn no_io(
    claimed: ClaimedEffect,
    reason: NoIoReason,
    detail: Option<String>,
) -> super::pending::Prepared {
    super::pending::Prepared::NoIo(NoIoPlan::new(
        claimed.effect_id,
        claimed.run_id,
        claimed.kind,
        claimed.resource_kind,
        reason,
        detail,
        claimed.request,
        OriginalToken::mint(claimed.token),
        claimed.digest,
    ))
}

fn mint_recovery_nonce() -> u32 {
    let state = RandomState::new();
    let mut hasher = state.build_hasher();
    0_u8.hash(&mut hasher);
    hasher.finish() as u32
}

fn canonical_uuid_text(value: &str) -> Option<String> {
    let value = value
        .strip_prefix('{')
        .and_then(|s| s.strip_suffix('}'))
        .unwrap_or(value);
    let hex: String = value.chars().filter(|c| *c != '-').collect();
    if hex.len() != 32 || !hex.bytes().all(|b| b.is_ascii_hexdigit()) {
        return None;
    }
    let hex = hex.to_ascii_lowercase();
    Some(format!(
        "{}-{}-{}-{}-{}",
        &hex[..8],
        &hex[8..12],
        &hex[12..16],
        &hex[16..20],
        &hex[20..]
    ))
}

fn key(value: &str) -> Vec<u32> {
    value.chars().map(u32::from).collect()
}

fn text(value: &str) -> PythonValue {
    PythonValue::from_text(value.chars().map(u32::from).collect()).expect("text value")
}

fn integer(value: i64) -> PythonValue {
    PythonValue::from_integer(value.to_string()).expect("integer value")
}

fn object(values: Vec<(&str, PythonValue)>) -> PythonValue {
    PythonValue::object(
        values
            .into_iter()
            .map(|(key, value)| (self::key(key), value))
            .collect(),
    )
    .expect("object keys")
}

fn token_value(token: &ClaimToken) -> Result<PythonValue, OwnerStop> {
    let raw = serde_json::to_vec(&token.value()).map_err(|_| OwnerStop {
        cause: OwnerStopCause::InvariantViolation,
        debt_ids: Box::new(BTreeSet::new()),
        partial_stats: Box::new(RoundStats::default()),
    })?;
    PythonValue::parse_utf8(&raw, PythonPolicy::default()).map_err(|_| OwnerStop {
        cause: OwnerStopCause::InvariantViolation,
        debt_ids: Box::new(BTreeSet::new()),
        partial_stats: Box::new(RoundStats::default()),
    })
}

fn effect_token(effect: &PythonValue) -> Result<ClaimToken, &'static str> {
    let object = object(vec![
        (
            "attempt",
            effect.member("attempt_no").ok_or("missing_attempt_no")?,
        ),
        ("fence", effect.member("fence").ok_or("missing_fence")?),
        (
            "owner",
            effect.member("claim_owner").ok_or("missing_claim_owner")?,
        ),
    ]);
    ClaimToken::from_python(&object)
}

fn request_digest(request: &PythonValue) -> Result<String, &'static str> {
    let raw = request.canonical_bytes().map_err(|_| "canonical_request")?;
    Ok(hex(&Sha256::digest(&raw)))
}

fn hex(raw: &[u8]) -> String {
    raw.iter().map(|byte| format!("{byte:02x}")).collect()
}

fn resource_failure_result(kind: ResourceKind, reason: &str) -> PythonValue {
    match kind {
        ResourceKind::HostPrepare => object(vec![
            ("v", integer(1)),
            ("prepared", PythonValue::bool(false)),
            ("reason", text(reason)),
        ]),
        ResourceKind::HostRelease => object(vec![
            ("v", integer(1)),
            ("released", PythonValue::bool(false)),
            ("reason", text(reason)),
        ]),
        ResourceKind::InspectResource => object(vec![
            ("v", integer(1)),
            ("observed", text("unknown")),
            ("reason", text(reason)),
        ]),
    }
}

fn outcome_value(class: &str, token: &ClaimToken, kind: &str, result: PythonValue) -> PythonValue {
    object(vec![
        ("v", integer(1)),
        ("class", text(class)),
        ("claim", token_value(token).expect("claim token encodes")),
        (
            "body",
            object(vec![("kind", text(kind)), ("result", result)]),
        ),
    ])
}

fn class_name(class: OutcomeClass) -> &'static str {
    match class {
        OutcomeClass::Success => "success",
        OutcomeClass::Failure => "failure",
        OutcomeClass::Unknown => "unknown",
    }
}

fn kind_name(kind: EffectKind, resource: Option<ResourceKind>) -> &'static str {
    match (kind, resource) {
        (EffectKind::Model, _) => "model_call",
        (EffectKind::Tool, _) => "tool_call",
        (EffectKind::Resource, Some(kind)) => kind.as_str(),
        (EffectKind::Resource, None) => "inspect_resource",
    }
}

fn concrete_kind(
    kind: EffectKind,
    resource_kind: Option<ResourceKind>,
    outcome: &DispatchOutcome<EffectFacts>,
) -> &'static str {
    if kind != EffectKind::Resource {
        return kind_name(kind, None);
    }
    if let Some(kind) = resource_kind {
        return kind.as_str();
    }
    let facts = match outcome {
        DispatchOutcome::Responded { facts, .. } => Some(facts),
        DispatchOutcome::SendUncertain {
            available_facts: Some(facts),
            ..
        } => Some(facts),
        _ => None,
    };
    match facts {
        Some(EffectFacts::Resource(resource)) => match resource.kind {
            ResourceKind::HostPrepare => "host_prepare",
            ResourceKind::HostRelease => "host_release",
            ResourceKind::InspectResource => "inspect_resource",
        },
        _ => "inspect_resource",
    }
}

fn outcome_projection(
    outcome: &DispatchOutcome<EffectFacts>,
    effect_kind: EffectKind,
    resource_kind: Option<ResourceKind>,
) -> (OutcomeClass, PythonValue, Option<String>) {
    let model_failure = || {
        object(vec![
            ("text", PythonValue::null()),
            (
                "usage",
                object(vec![("tokens", integer(0)), ("wall_ms", integer(0))]),
            ),
        ])
    };
    let tool_failure = |reason: &str| {
        object(vec![
            ("status", text("error")),
            ("output", object(vec![("code", text(reason))])),
            ("usage", object(vec![("wall_ms", integer(0))])),
        ])
    };
    let resource_unknown = |reason: Option<&str>| {
        let mut fields = vec![("v", integer(1)), ("observed", text("unknown"))];
        if let Some(reason) = reason {
            fields.push(("reason", text(reason)));
        }
        object(fields)
    };
    match outcome {
        DispatchOutcome::KnownNotSent { reason, .. } => match effect_kind {
            EffectKind::Model => (OutcomeClass::Failure, model_failure(), Some(reason.clone())),
            EffectKind::Tool => (
                OutcomeClass::Failure,
                tool_failure(reason),
                Some(reason.clone()),
            ),
            EffectKind::Resource => (
                OutcomeClass::Failure,
                resource_failure_result(
                    resource_kind.unwrap_or(ResourceKind::InspectResource),
                    reason,
                ),
                Some(reason.clone()),
            ),
        },
        DispatchOutcome::SendUncertain { reason, .. } => match effect_kind {
            EffectKind::Model => (
                OutcomeClass::Unknown,
                object(vec![("text", PythonValue::null())]),
                Some(reason.clone()),
            ),
            EffectKind::Tool => (
                OutcomeClass::Unknown,
                tool_failure(reason),
                Some(reason.clone()),
            ),
            EffectKind::Resource => (
                OutcomeClass::Unknown,
                resource_unknown(Some(reason)),
                Some(reason.clone()),
            ),
        },
        DispatchOutcome::Responded { facts, .. } => match facts {
            EffectFacts::Model(facts) => (
                match facts.class {
                    crate::provider::ProviderOutcomeClass::Success => OutcomeClass::Success,
                    crate::provider::ProviderOutcomeClass::Failure => OutcomeClass::Failure,
                    crate::provider::ProviderOutcomeClass::Unknown => OutcomeClass::Unknown,
                },
                facts.result.clone(),
                facts.reason.clone(),
            ),
            EffectFacts::Tool(facts) => match &facts.answer {
                crate::line_json::WireAnswer::Success(value) => {
                    (OutcomeClass::Success, value.clone(), None)
                }
                crate::line_json::WireAnswer::KnownError { code, message } => (
                    OutcomeClass::Failure,
                    object(vec![
                        ("status", text("error")),
                        (
                            "output",
                            object(vec![("code", code.clone()), ("message", message.clone())]),
                        ),
                        ("usage", object(vec![("wall_ms", integer(0))])),
                    ]),
                    None,
                ),
                crate::line_json::WireAnswer::Unknown(reason) => (
                    OutcomeClass::Unknown,
                    object(vec![
                        ("status", text("error")),
                        ("output", object(vec![("code", text(reason))])),
                        ("usage", object(vec![("wall_ms", integer(0))])),
                    ]),
                    Some((*reason).to_owned()),
                ),
            },
            EffectFacts::Resource(facts) => (
                match facts.class {
                    crate::dispatch::ResourceOutcomeClass::Success => OutcomeClass::Success,
                    crate::dispatch::ResourceOutcomeClass::Failure => OutcomeClass::Failure,
                    crate::dispatch::ResourceOutcomeClass::Unknown => OutcomeClass::Unknown,
                },
                facts.result.clone(),
                facts.reason.clone(),
            ),
        },
    }
}

fn base64(raw: &[u8]) -> String {
    const TABLE: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::new();
    for chunk in raw.chunks(3) {
        let b0 = u32::from(chunk[0]);
        let b1 = u32::from(*chunk.get(1).unwrap_or(&0));
        let b2 = u32::from(*chunk.get(2).unwrap_or(&0));
        let n = (b0 << 16) | (b1 << 8) | b2;
        out.push(TABLE[((n >> 18) & 63) as usize] as char);
        out.push(TABLE[((n >> 12) & 63) as usize] as char);
        out.push(if chunk.len() > 1 {
            TABLE[((n >> 6) & 63) as usize] as char
        } else {
            '='
        });
        out.push(if chunk.len() > 2 {
            TABLE[(n & 63) as usize] as char
        } else {
            '='
        });
    }
    out
}

#[allow(clippy::too_many_arguments)]
fn finish_payload(
    effect_kind: EffectKind,
    kind: &str,
    request: &PythonValue,
    token: &ClaimToken,
    outcome: &PythonValue,
    result: &PythonValue,
    reason: Option<&str>,
    wall_ms: &str,
    report: &ExecutionReport,
    tool_parent: Option<&ToolParent>,
) -> PythonValue {
    let claim = token_value(token).expect("claim token encodes");
    let reason_value = reason.map(text).unwrap_or_else(PythonValue::null);
    match effect_kind {
        EffectKind::Model => {
            let (status, raw) = match &report.outcome {
                DispatchOutcome::Responded {
                    facts: EffectFacts::Model(facts),
                    ..
                }
                | DispatchOutcome::SendUncertain {
                    available_facts: Some(EffectFacts::Model(facts)),
                    ..
                } => (
                    facts
                        .transport_facts
                        .response
                        .status
                        .map(|status| integer(i64::from(status)))
                        .unwrap_or_else(PythonValue::null),
                    text(&base64(&facts.transport_facts.response.bytes)),
                ),
                _ => (PythonValue::null(), text("")),
            };
            let (assistant, tools) = match &report.outcome {
                DispatchOutcome::Responded {
                    facts: EffectFacts::Model(facts),
                    ..
                } => (
                    facts
                        .assistant_message
                        .clone()
                        .unwrap_or_else(PythonValue::null),
                    facts.tool_calls.clone().unwrap_or_else(PythonValue::null),
                ),
                _ => (PythonValue::null(), PythonValue::null()),
            };
            object(vec![
                ("kind", text(kind)),
                ("request", request.clone()),
                ("claim", claim),
                ("outcome", outcome.clone()),
                ("http_status", status),
                ("raw_response_base64", raw),
                (
                    "wall_ms",
                    PythonValue::from_integer(wall_ms.to_owned()).expect("wall integer"),
                ),
                ("mapping", result.clone()),
                ("assistant_message", assistant),
                ("tool_calls", tools),
                ("reason", reason_value),
            ])
        }
        EffectKind::Tool => {
            let content = result
                .member("output")
                .unwrap_or_else(|| result.clone())
                .canonical_bytes()
                .ok()
                .and_then(|raw| String::from_utf8(raw).ok())
                .unwrap_or_default();
            object(vec![
                ("kind", text(kind)),
                ("request", request.clone()),
                ("claim", claim),
                ("outcome", outcome.clone()),
                ("tool_result", result.clone()),
                (
                    "tool_message",
                    object(vec![
                        ("role", text("tool")),
                        (
                            "tool_call_id",
                            tool_parent
                                .map(|parent| text(&parent.provider_id))
                                .unwrap_or_else(PythonValue::null),
                        ),
                        ("content", text(&content)),
                    ]),
                ),
                (
                    "parent_effect_id",
                    tool_parent
                        .map(|parent| text(&parent.parent_effect_id))
                        .unwrap_or_else(PythonValue::null),
                ),
                (
                    "ordinal",
                    tool_parent
                        .map(|parent| integer(parent.ordinal))
                        .unwrap_or_else(PythonValue::null),
                ),
                ("reason", reason_value),
            ])
        }
        EffectKind::Resource => object(vec![
            ("kind", text(kind)),
            ("request", request.clone()),
            ("claim", claim),
            ("outcome", outcome.clone()),
            ("resource_result", result.clone()),
            ("reason", reason_value),
        ]),
    }
}
