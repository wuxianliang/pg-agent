use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::ops::{Deref, DerefMut};
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::time::{Instant, SystemTime, UNIX_EPOCH};

use v25_core::conformance::{
    VectorDefinition, integer, load_vector_file, object, parse_artifact, read_artifact, string,
    validate_coverage, validate_manifest, validate_receipt, write_canonical_artifact,
};
use v25_core::digest::{input_bytes_sha256_hex, sha256_hex};
use v25_core::fake::clock::FakeClock;
use v25_core::fake::evidence::{EvidenceAppendInjection, FakeEvidenceStore};
use v25_core::fake::executor::FakeExecutor;
use v25_core::fake::idle_guard::{ControlledConnectionState, FakeIdleGuard};
use v25_core::fake::ledger::{CommitFault, FakeLedger};
use v25_core::ports::{
    BoundaryCommitResult, ClaimResult, Clock, ClockError, EvidenceError, EvidenceStore,
    ExecutionObservation, Executor, ExecutorRejection, LedgerPort, PortError, ReconcileResult,
    RevalidateResult, SettleResult,
};
use v25_core::state::CoreState;
use v25_core::strict_json::{JsonObject, JsonValue, ParseLimits, parse_bytes_with_limits};
use v25_core::types::{
    ArtifactMode, ArtifactRef, BoundaryReceipt, CurrentAuth, EvidenceRecord, ExecutionRecord,
    ExternalOutcome, LeaseObservation, ObservationField, OriginalIdentity, OutcomeRecord,
    OwnerIncarnation, RetryPolicy,
};
use v25_owner::faults::{
    CLOSED_E3_FAULT_ACTIONS, FaultConsumption, FaultController, REQUIRED_E3_INJECTION_POINTS,
    arm_fake_evidence_append_crash, consume_fake_evidence_append_crash,
};
use v25_owner::harness::{OwnerHarness, OwnerPoint};
use v25_owner::{
    DispatchReport, DispatchRequest, OwnerError, OwnerLedgerPort, OwnerPath,
    RecoveryClassification, RecoveryReport, RecoveryRequest, ReferenceOwner, TerminalSettlement,
};
use v25_process::descriptor::ProcessDescriptorV1;
use v25_process::fixture::{FixtureLayout, input_case, materialize_fixture};
use v25_process::frame::InvokeResponse;
use v25_process::profile::ProcessInvokeExecutor;

const DESIGN_PATH: &str = "docs/designs/v25-external-execution-core-design-2026-12-06.md";

struct Args {
    manifest: String,
    vectors: String,
    receipt_out: String,
    coverage_out: String,
    fault_report_out: String,
}

fn parse_args() -> Result<Args, String> {
    let mut milestone = None;
    let mut manifest = None;
    let mut vectors = None;
    let mut receipt_out = None;
    let mut coverage_out = None;
    let mut fault_report_out = None;
    let mut args = std::env::args().skip(1);
    while let Some(arg) = args.next() {
        let value = args
            .next()
            .ok_or_else(|| format!("missing value for {arg}"))?;
        match arg.as_str() {
            "--milestone" => milestone = Some(value),
            "--manifest" => manifest = Some(value),
            "--vectors" => vectors = Some(value),
            "--receipt-out" => receipt_out = Some(value),
            "--coverage-out" => coverage_out = Some(value),
            "--fault-report-out" => fault_report_out = Some(value),
            _ => return Err(format!("unknown argument {arg}")),
        }
    }
    if milestone.as_deref() != Some("E3") {
        return Err("--milestone E3 is required".to_owned());
    }
    Ok(Args {
        manifest: manifest.ok_or("--manifest is required")?,
        vectors: vectors.ok_or("--vectors is required")?,
        receipt_out: receipt_out.ok_or("--receipt-out is required")?,
        coverage_out: coverage_out.ok_or("--coverage-out is required")?,
        fault_report_out: fault_report_out
            .unwrap_or_else(|| "v25/owner/conformance/e3_fault_injection_report.json".to_owned()),
    })
}

fn ensure(condition: bool, message: impl Into<String>) -> Result<(), String> {
    if condition {
        Ok(())
    } else {
        Err(message.into())
    }
}

#[derive(Clone, Debug)]
struct Observed {
    final_outcome: &'static str,
    terminal_state: &'static str,
    external_io_count: u32,
    retry_count: u32,
    evidence_refs: Vec<String>,
}

fn observed(
    final_outcome: &'static str,
    terminal_state: &'static str,
    external_io_count: u32,
    evidence: &[&str],
) -> Observed {
    Observed {
        final_outcome,
        terminal_state,
        external_io_count,
        retry_count: 0,
        evidence_refs: evidence.iter().map(|item| (*item).to_owned()).collect(),
    }
}

fn observed_value(observed: &Observed) -> JsonValue {
    object(vec![
        (
            "external_io_count",
            integer(u64::from(observed.external_io_count)),
        ),
        ("final_outcome", string(observed.final_outcome)),
        ("retry_count", integer(u64::from(observed.retry_count))),
        ("terminal_state", string(observed.terminal_state)),
    ])
}

struct TempDir(PathBuf);
impl TempDir {
    fn path(&self) -> &Path {
        &self.0
    }

    fn new(name: &str) -> Result<Self, String> {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map_err(|e| e.to_string())?
            .as_nanos();
        let path = std::env::temp_dir().join(format!(
            "v25-owner-e3-{name}-{}-{nanos}",
            std::process::id()
        ));
        fs::create_dir_all(&path).map_err(|e| format!("create tempdir: {e}"))?;
        Ok(Self(path))
    }
}
impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum RevalidateMode {
    Normal,
    Unknown,
    ExpiryMismatch,
}

struct HarnessLedger {
    inner: FakeLedger,
    revalidate_mode: RevalidateMode,
}
impl HarnessLedger {
    fn new(inner: FakeLedger) -> Self {
        Self {
            inner,
            revalidate_mode: RevalidateMode::Normal,
        }
    }
    fn set_revalidate_unknown(&mut self) {
        self.revalidate_mode = RevalidateMode::Unknown;
    }
    fn set_revalidate_expiry_mismatch(&mut self) {
        self.revalidate_mode = RevalidateMode::ExpiryMismatch;
    }
}
impl Deref for HarnessLedger {
    type Target = FakeLedger;
    fn deref(&self) -> &Self::Target {
        &self.inner
    }
}
impl DerefMut for HarnessLedger {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.inner
    }
}
impl LedgerPort for HarnessLedger {
    fn claim(&mut self, record: &ExecutionRecord, auth: &CurrentAuth) -> ClaimResult {
        self.inner.claim(record, auth)
    }
    fn commit_boundary(
        &mut self,
        permit: &mut v25_core::types::DispatchPermit,
    ) -> BoundaryCommitResult {
        self.inner.commit_boundary(permit)
    }
    fn revalidate(&mut self, auth: &CurrentAuth, record: &ExecutionRecord) -> RevalidateResult {
        if self.revalidate_mode == RevalidateMode::Unknown {
            return RevalidateResult::Unknown("injected_revalidate_unknown");
        }
        let result = self.inner.revalidate(auth, record);
        if self.revalidate_mode == RevalidateMode::ExpiryMismatch
            && let RevalidateResult::Valid {
                lease_observation,
                authorization_expiry_ms,
            } = result
        {
            return RevalidateResult::Valid {
                lease_observation,
                authorization_expiry_ms: authorization_expiry_ms.saturating_add(1),
            };
        }
        result
    }
    fn settle(
        &mut self,
        original: &OriginalIdentity,
        auth: &CurrentAuth,
        outcome: ExternalOutcome,
        digest: &str,
    ) -> SettleResult {
        self.inner.settle(original, auth, outcome, digest)
    }
    fn reconcile_original(
        &mut self,
        original: &OriginalIdentity,
        auth: &CurrentAuth,
        evidence: &[EvidenceRecord],
    ) -> ReconcileResult {
        self.inner.reconcile_original(original, auth, evidence)
    }
    fn reread_record(&self, id: &str, attempt: u32) -> Result<Option<ExecutionRecord>, PortError> {
        self.inner.reread_record(id, attempt)
    }
    fn reread_boundary(
        &self,
        id: &str,
        attempt: u32,
    ) -> Result<Option<BoundaryReceipt>, PortError> {
        self.inner.reread_boundary(id, attempt)
    }
}
impl OwnerLedgerPort for HarnessLedger {
    fn probe_visibility(&self) -> Result<(), PortError> {
        self.inner.probe_visibility()
    }
    fn active_owner_incarnation(&self) -> Result<Option<OwnerIncarnation>, PortError> {
        self.inner.active_owner_incarnation()
    }
    fn reread_core_state(&self, id: &str, attempt: u32) -> Result<Option<CoreState>, PortError> {
        self.inner.reread_core_state(id, attempt)
    }
    fn record_outcome_receipt(
        &mut self,
        record: &ExecutionRecord,
        auth: &CurrentAuth,
        outcome: ExternalOutcome,
    ) -> Result<(), &'static str> {
        self.inner.record_outcome_receipt(record, auth, outcome)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum ClockFault {
    None,
    StaleAfterCapture,
}

struct HarnessClock {
    inner: FakeClock,
    fault: ClockFault,
}
impl HarnessClock {
    fn new(inner: FakeClock) -> Self {
        Self {
            inner,
            fault: ClockFault::None,
        }
    }
    fn stale_after_capture(&mut self) {
        self.fault = ClockFault::StaleAfterCapture;
    }
}
impl Clock for HarnessClock {
    fn monotonic_now_ms(&self) -> u64 {
        self.inner.monotonic_now_ms()
    }
    fn capture_lease_observation(
        &mut self,
        lease_until_ms: u64,
    ) -> Result<LeaseObservation, ClockError> {
        let observation = self.inner.capture_lease_observation(lease_until_ms)?;
        if self.fault == ClockFault::StaleAfterCapture {
            let delta = observation
                .sample
                .valid_until_mono_ms
                .saturating_sub(observation.sample.captured_at_mono_ms)
                .saturating_add(1);
            self.inner.advance_ms(delta);
        }
        Ok(observation)
    }
    fn remaining_lease_ms(
        &self,
        observation: &LeaseObservation,
        required_ms: u64,
    ) -> Result<u64, ClockError> {
        self.inner.remaining_lease_ms(observation, required_ms)
    }
}

enum ExecutorBackend {
    Fake(FakeExecutor),
    Process(Box<ProcessInvokeExecutor>),
}
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum ExecutorMetadataFault {
    None,
    ContradictorySignal,
}
struct CountingExecutor {
    backend: ExecutorBackend,
    invocation_count: u32,
    external_io_total: u32,
    retry_total: u32,
    metadata_fault: ExecutorMetadataFault,
}
impl CountingExecutor {
    fn fake(outcome: ExternalOutcome, wire: Vec<u8>) -> Self {
        Self {
            backend: ExecutorBackend::Fake(FakeExecutor::new(outcome, wire)),
            invocation_count: 0,
            external_io_total: 0,
            retry_total: 0,
            metadata_fault: ExecutorMetadataFault::None,
        }
    }
    fn process(executor: ProcessInvokeExecutor) -> Self {
        Self {
            backend: ExecutorBackend::Process(Box::new(executor)),
            invocation_count: 0,
            external_io_total: 0,
            retry_total: 0,
            metadata_fault: ExecutorMetadataFault::None,
        }
    }
}
impl CountingExecutor {
    fn inject_contradictory_signal_metadata(&mut self) {
        self.metadata_fault = ExecutorMetadataFault::ContradictorySignal;
    }

    fn process_response(&self) -> Option<&InvokeResponse> {
        match &self.backend {
            ExecutorBackend::Process(executor) => executor.last_report()?.response.as_ref(),
            ExecutorBackend::Fake(_) => None,
        }
    }
}

impl Executor for CountingExecutor {
    fn execute(
        &mut self,
        boundary: Option<&BoundaryReceipt>,
        record: &ExecutionRecord,
    ) -> Result<ExecutionObservation, ExecutorRejection> {
        self.invocation_count = self.invocation_count.saturating_add(1);
        let mut result = match &mut self.backend {
            ExecutorBackend::Fake(executor) => executor.execute(boundary, record),
            ExecutorBackend::Process(executor) => executor.execute(boundary, record),
        };
        if self.metadata_fault == ExecutorMetadataFault::ContradictorySignal
            && let Ok(observation) = &mut result
        {
            observation.metadata.signal = ObservationField::Value("TERM".to_owned());
        }
        if let Ok(observation) = &result {
            self.external_io_total = self
                .external_io_total
                .saturating_add(observation.external_io_count);
            self.retry_total = self.retry_total.saturating_add(observation.retry_count);
        }
        result
    }
}

struct FixtureParts {
    _dir: TempDir,
    process_layout: Option<FixtureLayout>,
    ledger: HarnessLedger,
    clock: HarnessClock,
    idle_guard: FakeIdleGuard,
    evidence: FakeEvidenceStore,
    executor: CountingExecutor,
    incarnation: OwnerIncarnation,
    current_auth: CurrentAuth,
    record: ExecutionRecord,
    request: DispatchRequest,
    incarnation_history: Vec<OwnerIncarnation>,
}

type FixtureOwner<'a> = ReferenceOwner<
    'a,
    HarnessLedger,
    HarnessClock,
    FakeIdleGuard,
    FakeEvidenceStore,
    CountingExecutor,
>;

fn incarnation(
    owner: &str,
    fence: &str,
    activated: u64,
    admit_after: u64,
    max_deadline: u64,
    cleanup: u64,
) -> OwnerIncarnation {
    OwnerIncarnation {
        owner: owner.to_owned(),
        fence: fence.to_owned(),
        activated_at_ms: activated,
        admit_after_ms: admit_after,
        max_action_deadline_ms: max_deadline,
        cleanup_margin_ms: cleanup,
        termination_evidence: None,
    }
}
fn auth(owner: &str, fence: &str, lease_until_ms: u64) -> CurrentAuth {
    CurrentAuth {
        owner: owner.to_owned(),
        current_fence: fence.to_owned(),
        lease: LeaseObservation {
            lease_until_ms,
            sample: v25_core::types::LedgerTimeSample {
                ledger_time_upper_bound_ms: 0,
                captured_at_mono_ms: 0,
                rtt_upper_bound_ms: Some(0),
                valid_until_mono_ms: 10_000,
            },
        },
    }
}
fn dummy_artifact(seed: &str) -> ArtifactRef {
    ArtifactRef::new(
        sha256_hex(format!("artifact-{seed}").as_bytes()),
        ArtifactMode::Script,
        sha256_hex(format!("runtime-{seed}").as_bytes()),
        format!("approval-{seed}"),
        sha256_hex(format!("descriptor-{seed}").as_bytes()),
    )
    .expect("artifact")
}
fn record_for(
    id: &str,
    owner: &str,
    fence: &str,
    artifact: ArtifactRef,
    input_digest: String,
) -> ExecutionRecord {
    ExecutionRecord::new(
        id,
        1,
        format!("idem-{id}"),
        fence,
        owner,
        artifact,
        input_digest,
        JsonValue::Object(JsonObject::new()),
        JsonValue::Object(JsonObject::new()),
        RetryPolicy::v1(),
    )
    .expect("record")
}
fn base_parts(
    dir: &TempDir,
    max_deadline: u64,
    cleanup: u64,
    lease: u64,
) -> Result<
    (
        HarnessLedger,
        HarnessClock,
        FakeIdleGuard,
        FakeEvidenceStore,
        OwnerIncarnation,
        CurrentAuth,
    ),
    String,
> {
    let evidence = FakeEvidenceStore::create(dir.path()).map_err(|e| e.to_string())?;
    let mut ledger = HarnessLedger::new(FakeLedger::new(0));
    let inc = incarnation("owner-a", "fence-a", 0, 0, max_deadline, cleanup);
    ledger.activate_initial_owner(inc.clone());
    let current_auth = auth("owner-a", "fence-a", lease);
    Ok((
        ledger,
        HarnessClock::new(FakeClock::new(0, 0, Some(0), 10_000)),
        FakeIdleGuard::idle_two_connections(),
        evidence,
        inc,
        current_auth,
    ))
}
fn fake_fixture(name: &str, outcome: ExternalOutcome) -> Result<FixtureParts, String> {
    let dir = TempDir::new(name)?;
    let (ledger, clock, idle, evidence, inc, current_auth) = base_parts(&dir, 100, 20, 1_000)?;
    let wire = format!("{{\"input\":\"{name}\"}}\n").into_bytes();
    let record = record_for(
        name,
        "owner-a",
        "fence-a",
        dummy_artifact(name),
        input_bytes_sha256_hex(&wire),
    );
    let request = DispatchRequest {
        record: record.clone(),
        action_deadline_ms: 100,
        expected_wire_sha256: sha256_hex(&wire),
    };
    Ok(FixtureParts {
        _dir: dir,
        process_layout: None,
        ledger,
        clock,
        idle_guard: idle,
        evidence,
        executor: CountingExecutor::fake(outcome, wire),
        incarnation: inc.clone(),
        current_auth,
        record,
        request,
        incarnation_history: vec![inc.clone()],
    })
}
fn process_fixture(name: &str, case: &str) -> Result<FixtureParts, String> {
    let layout = materialize_fixture()?;
    let canonical = layout.descriptor.canonical_bytes();
    let descriptor = ProcessDescriptorV1::from_json_bytes(&canonical)
        .map_err(|e| format!("descriptor reparse: {e}"))?;
    ensure(
        descriptor.descriptor_digest() == layout.descriptor.descriptor_digest(),
        "canonical descriptor digest unstable",
    )?;
    let executor =
        ProcessInvokeExecutor::new(descriptor, format!("v25:{name}:1"), input_case(case))
            .map_err(|e| format!("process executor construction: {e}"))?;
    let dir = TempDir::new(name)?;
    let (ledger, clock, idle, evidence, inc, current_auth) = base_parts(&dir, 300, 300, 5_000)?;
    let record = record_for(
        name,
        "owner-a",
        "fence-a",
        layout.artifact_ref.clone(),
        executor.input_bytes_sha256().to_owned(),
    );
    let request = DispatchRequest {
        record: record.clone(),
        action_deadline_ms: 300,
        expected_wire_sha256: executor.wire_sha256().to_owned(),
    };
    Ok(FixtureParts {
        _dir: dir,
        process_layout: Some(layout),
        ledger,
        clock,
        idle_guard: idle,
        evidence,
        executor: CountingExecutor::process(executor),
        incarnation: inc.clone(),
        current_auth,
        record,
        request,
        incarnation_history: vec![inc.clone()],
    })
}
fn build_owner(
    parts: &mut FixtureParts,
    harness: OwnerHarness,
) -> Result<FixtureOwner<'_>, OwnerError> {
    ReferenceOwner::new(
        parts.incarnation.clone(),
        parts.current_auth.clone(),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        harness,
    )
}
#[derive(Debug)]
struct DispatchRun {
    report: DispatchReport,
    events: Vec<OwnerPoint>,
}
fn attempt_dispatch(
    parts: &mut FixtureParts,
    harness: OwnerHarness,
) -> Result<DispatchRun, OwnerError> {
    let request = parts.request.clone();
    let mut owner = build_owner(parts, harness)?;
    owner.admit()?;
    let result = owner.dispatch_once(&request);
    let events = owner.harness_events().to_vec();
    drop(owner);
    result.map(|report| DispatchRun { report, events })
}
fn recover_execution(parts: &mut FixtureParts) -> Result<RecoveryReport, OwnerError> {
    let id = parts.record.execution_id().to_owned();
    let wire = parts.request.expected_wire_sha256.clone();
    let mut owner = build_owner(parts, OwnerHarness::default())?;
    owner.admit()?;
    owner.recover_execution(RecoveryRequest {
        execution_id: &id,
        attempt: 1,
        expected_wire_sha256: &wire,
    })
}
fn assert_event_order(events: &[OwnerPoint], ordered: &[OwnerPoint]) -> Result<(), String> {
    for pair in ordered.windows(2) {
        let left = events
            .iter()
            .position(|p| *p == pair[0])
            .ok_or_else(|| format!("missing event {:?}", pair[0]))?;
        let right = events
            .iter()
            .position(|p| *p == pair[1])
            .ok_or_else(|| format!("missing event {:?}", pair[1]))?;
        ensure(
            left < right,
            format!("{:?} did not precede {:?}", pair[0], pair[1]),
        )?;
    }
    Ok(())
}
fn assert_settled(parts: &FixtureParts, outcome: ExternalOutcome) -> Result<(), String> {
    ensure(
        parts.ledger.state_of(parts.record.execution_id(), 1) == Some(CoreState::Settled(outcome)),
        format!("not settled {}", outcome.as_str()),
    )
}

fn sole_evidence(parts: &FixtureParts) -> Result<EvidenceRecord, String> {
    let records = parts
        .evidence
        .read_all()
        .map_err(|error| format!("evidence reread: {error}"))?;
    let matching = records
        .into_iter()
        .filter(|evidence| {
            evidence.execution_id == parts.record.execution_id() && evidence.attempt == 1
        })
        .collect::<Vec<_>>();
    ensure(
        matching.len() == 1,
        format!("evidence count {} != 1", matching.len()),
    )?;
    matching
        .into_iter()
        .next()
        .ok_or_else(|| "matching evidence missing".to_owned())
}

#[allow(clippy::too_many_arguments)]
fn assert_evidence_projection(
    evidence: &EvidenceRecord,
    outcome: ExternalOutcome,
    response_digest_present: bool,
    exit_code: Option<i64>,
    signal: Option<&str>,
    timed_out: Option<bool>,
    stderr_truncated: Option<bool>,
    cleanup_status: &str,
    manual_debt: bool,
    residual_debt: Option<&str>,
) -> Result<(), String> {
    ensure(
        evidence.observation == outcome.as_str(),
        "evidence observation mismatch",
    )?;
    ensure(
        evidence.response_digest.is_some() == response_digest_present,
        "evidence response digest presence mismatch",
    )?;
    ensure(
        evidence.exit_code == exit_code,
        "evidence exit_code mismatch",
    )?;
    ensure(
        evidence.signal.as_deref() == signal,
        "evidence signal mismatch",
    )?;
    ensure(
        evidence.timed_out == timed_out,
        "evidence timed_out mismatch",
    )?;
    ensure(
        evidence.stderr_truncated == stderr_truncated,
        "evidence stderr_truncated mismatch",
    )?;
    ensure(
        evidence.cleanup_status == cleanup_status,
        format!(
            "evidence cleanup_status {} != {cleanup_status}",
            evidence.cleanup_status
        ),
    )?;
    ensure(
        evidence.manual_debt == manual_debt,
        "evidence manual_debt mismatch",
    )?;
    ensure(
        evidence.residual_debt.as_deref() == residual_debt,
        format!(
            "evidence residual_debt {:?} != {residual_debt:?}",
            evidence.residual_debt
        ),
    )
}

fn assert_fact_bound_settle(
    parts: &FixtureParts,
    outcome: ExternalOutcome,
    settle_outcome_digest: &str,
) -> Result<(), String> {
    let evidence = sole_evidence(parts)?;
    ensure(
        evidence.observation == outcome.as_str(),
        "settle/evidence outcome mismatch",
    )?;
    let expected = OutcomeRecord::with_facts(
        outcome,
        evidence.response_digest.clone(),
        evidence.manual_debt,
        evidence.residual_debt.is_some(),
    )
    .digest_hex();
    ensure(
        settle_outcome_digest == expected,
        "settle digest is not bound to evidence facts",
    )
}
fn successor(owner: &str, fence: &str, activated: u64, admit_after: u64) -> OwnerIncarnation {
    incarnation(owner, fence, activated, admit_after, 100, 20)
}

fn incarnation_value(incarnation: &OwnerIncarnation) -> JsonValue {
    object(vec![
        ("activated_at_ms", integer(incarnation.activated_at_ms)),
        ("admit_after_ms", integer(incarnation.admit_after_ms)),
        ("cleanup_margin_ms", integer(incarnation.cleanup_margin_ms)),
        ("fence", string(&incarnation.fence)),
        (
            "max_action_deadline_ms",
            integer(incarnation.max_action_deadline_ms),
        ),
        ("owner", string(&incarnation.owner)),
        (
            "termination_evidence",
            incarnation
                .termination_evidence
                .as_ref()
                .map_or(JsonValue::Null, |value| string(value)),
        ),
    ])
}

fn boundary_fixture_value(boundary: Option<&BoundaryReceipt>) -> JsonValue {
    let receipt = boundary.map_or(JsonValue::Null, |boundary| {
        object(vec![
            ("attempt", integer(u64::from(boundary.attempt))),
            (
                "authorization_expiry_ms",
                integer(boundary.authorization_expiry_ms),
            ),
            ("boundary_id", string(&boundary.boundary_id)),
            ("committed_at_ms", integer(boundary.committed_at_ms)),
            ("execution_id", string(&boundary.execution_id)),
            ("fence", string(&boundary.fence)),
            ("ticket_digest", string(&boundary.ticket_digest)),
        ])
    });
    object(vec![
        ("present", JsonValue::Bool(boundary.is_some())),
        ("receipt", receipt),
    ])
}

fn ledger_fixture_value(
    label: &str,
    ledger: &FakeLedger,
    record: &ExecutionRecord,
    history: &[OwnerIncarnation],
) -> Result<JsonValue, String> {
    let execution_id = record.execution_id().to_owned();
    let committed_record = ledger
        .reread_record(&execution_id, 1)
        .map_err(|err| format!("fixture record reread: {err}"))?;
    let boundary = ledger
        .reread_boundary(&execution_id, 1)
        .map_err(|err| format!("fixture boundary reread: {err}"))?;
    let state = ledger.state_of(&execution_id, 1);
    let active = ledger.active_incarnation();
    let original_fence = record.original_fence();
    let required_admit_after = ledger.required_admit_after_for_fence(original_fence);
    let cleanup_margin = history
        .iter()
        .find(|entry| entry.fence == original_fence)
        .map_or(0, |entry| entry.cleanup_margin_ms);
    let authorization_expiry_upper_bound =
        required_admit_after.and_then(|required| required.checked_sub(cleanup_margin));
    let authorization = object(vec![
        (
            "authorization_expiry_observed",
            JsonValue::Bool(required_admit_after.is_some()),
        ),
        (
            "authorization_expiry_upper_bound_ms",
            authorization_expiry_upper_bound.map_or(JsonValue::Null, integer),
        ),
        ("cleanup_margin_ms", integer(cleanup_margin)),
        ("fence", string(original_fence)),
        (
            "required_admit_after_ms",
            required_admit_after.map_or(JsonValue::Null, integer),
        ),
    ]);
    let state_value = state.map_or(JsonValue::Null, |state| {
        object(vec![
            ("name", string(state.name())),
            (
                "outcome",
                state
                    .outcome()
                    .map_or(JsonValue::Null, |outcome| string(outcome.as_str())),
            ),
        ])
    });
    let record_value = committed_record.as_ref().map_or(JsonValue::Null, |record| {
        object(vec![
            ("canonical", record.canonical_value()),
            (
                "canonical_sha256",
                string(&sha256_hex(&record.canonical_bytes())),
            ),
        ])
    });
    Ok(object(vec![
        (
            "active_incarnation",
            active.map_or(JsonValue::Null, incarnation_value),
        ),
        ("attempt", integer(1)),
        ("authz", authorization),
        ("boundary", boundary_fixture_value(boundary.as_ref())),
        ("core_state", state_value),
        ("debt", json_strings(ledger.debt())),
        ("execution_id", string(&execution_id)),
        ("fixture_kind", string("v25-owner-ledger-fixture-v1")),
        (
            "incarnation_history",
            JsonValue::Array(history.iter().map(incarnation_value).collect()),
        ),
        ("label", string(label)),
        ("ledger_time_ms", integer(ledger.ledger_time_ms())),
        ("permit_material", JsonValue::Bool(false)),
        (
            "record_committed",
            JsonValue::Bool(committed_record.is_some()),
        ),
        ("record_identity", record_value),
    ]))
}

fn write_and_verify_ledger_fixture(parts: &FixtureParts, label: &str) -> Result<(), String> {
    let value = ledger_fixture_value(
        label,
        &parts.ledger,
        &parts.record,
        &parts.incarnation_history,
    )?;
    let path = parts
        ._dir
        .path()
        .join(format!("ledger-fixture-{label}.json"));
    write_canonical_artifact(&path, &value).map_err(|err| err.to_string())?;
    let mode = fs::metadata(&path)
        .map_err(|err| format!("ledger fixture metadata: {err}"))?
        .permissions()
        .mode()
        & 0o777;
    ensure(
        mode == 0o600,
        format!("ledger fixture mode {mode:o} != 600"),
    )?;
    let bytes = fs::read(&path).map_err(|err| format!("ledger fixture read: {err}"))?;
    let parsed = parse_bytes_with_limits(&bytes, ParseLimits::conformance_artifact())
        .map_err(|err| format!("ledger fixture strict parse: {err}"))?;
    ensure(
        parsed == value,
        "ledger fixture bytes do not round-trip canonically",
    )?;

    // Simulate the restart reread boundary explicitly: only the ledger's
    // durable snapshot may be compared with the file fixture. This verifies
    // the file fixture contract without claiming file-backed ledger recovery.
    let restart_snapshot = parts.ledger.durable_snapshot();
    let reread_value = ledger_fixture_value(
        label,
        &restart_snapshot,
        &parts.record,
        &parts.incarnation_history,
    )?;
    ensure(
        reread_value == parsed,
        format!("restart durable ledger reread does not match fixture {label}"),
    )
}

fn terminate_tracked(parts: &mut FixtureParts, fence: &str, evidence: &str) {
    parts.ledger.record_termination_evidence(fence, evidence);
    for incarnation in &mut parts.incarnation_history {
        if incarnation.fence == fence {
            incarnation.termination_evidence = Some(evidence.to_owned());
        }
    }
}

fn activate_successor_tracked(
    parts: &mut FixtureParts,
    successor: OwnerIncarnation,
    now_ms: u64,
    old_owner_alive: bool,
    evidence_readable: bool,
) -> Result<(), &'static str> {
    let result = parts.ledger.activate_successor(
        successor.clone(),
        now_ms,
        old_owner_alive,
        evidence_readable,
    );
    if result.is_ok() {
        parts.incarnation_history.push(successor);
    }
    result
}

fn crash_original(parts: &mut FixtureParts, point: OwnerPoint) -> Result<(), String> {
    let err = attempt_dispatch(parts, OwnerHarness::with_crash_at(point))
        .expect_err("injected crash must fire");
    ensure(
        err == OwnerError::CrashInjected(point),
        "crash point mismatch",
    )
}

fn crash_original_at_evidence_stage(
    parts: &mut FixtureParts,
    point: EvidenceAppendInjection,
    controller: &mut FaultController,
) -> Result<(), String> {
    arm_fake_evidence_append_crash(&mut parts.evidence, point)?;
    let err = attempt_dispatch(parts, OwnerHarness::default())
        .expect_err("fake-store staged crash must fire");
    ensure(
        matches!(err, OwnerError::Evidence(EvidenceError::AppendFailed)),
        "fake-store staged crash error mismatch",
    )?;
    consume_fake_evidence_append_crash(controller, &parts.evidence, point)
}

fn recover_with_successor(parts: &mut FixtureParts, label: &str) -> Result<RecoveryReport, String> {
    terminate_tracked(parts, "fence-a", "terminated-a");
    parts.ledger.advance_time_ms(120);
    let inc = successor("owner-b", "fence-b", 120, 120);
    activate_successor_tracked(parts, inc.clone(), 120, false, true)
        .map_err(|e| format!("successor activation: {e}"))?;
    write_and_verify_ledger_fixture(parts, label)?;
    let mut owner = ReferenceOwner::new(
        inc,
        auth("owner-b", "fence-b", 1_000),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::default(),
    )
    .map_err(|e| e.to_string())?;
    owner.admit().map_err(|e| e.to_string())?;
    let id = parts.record.execution_id().to_owned();
    let wire = parts.request.expected_wire_sha256.clone();
    let report = owner
        .recover_execution(RecoveryRequest {
            execution_id: &id,
            attempt: 1,
            expected_wire_sha256: &wire,
        })
        .map_err(|e| e.to_string())?;
    drop(owner);
    Ok(report)
}

fn expected_settle_digest(
    parts: &FixtureParts,
    report: &RecoveryReport,
    outcome: ExternalOutcome,
) -> Result<String, String> {
    let Some(boundary) = &report.boundary else {
        return Ok(OutcomeRecord::with_facts(outcome, None, false, false).digest_hex());
    };
    let records = parts
        .evidence
        .read_all()
        .map_err(|error| format!("expected-digest evidence reread: {error}"))?;
    let mut facts = None::<(Option<String>, bool, bool)>;
    for evidence in records.iter().filter(|evidence| {
        evidence.execution_id == parts.record.execution_id()
            && evidence.attempt == 1
            && evidence.boundary_id == boundary.boundary_id
            && evidence.observation == outcome.as_str()
    }) {
        let candidate = (
            evidence.response_digest.clone(),
            evidence.manual_debt,
            evidence.residual_debt.is_some(),
        );
        if let Some(existing) = &facts
            && *existing != candidate
        {
            return Err("matching evidence facts conflict".to_owned());
        }
        facts = Some(candidate);
    }
    let Some((response_digest, manual_debt, residual_debt)) = facts else {
        return Err("no matching evidence facts for successor settle".to_owned());
    };
    Ok(
        OutcomeRecord::with_facts(outcome, response_digest, manual_debt, residual_debt)
            .digest_hex(),
    )
}

fn assert_successor_settled(
    parts: &FixtureParts,
    report: &RecoveryReport,
    outcome: ExternalOutcome,
) -> Result<(), String> {
    assert_successor_settled_with_io(parts, report, outcome, 1)
}

fn assert_successor_settled_with_io(
    parts: &FixtureParts,
    report: &RecoveryReport,
    outcome: ExternalOutcome,
    expected_io: u32,
) -> Result<(), String> {
    assert_settled(parts, outcome)?;
    ensure(report.outcome == Some(outcome), "report outcome mismatch")?;
    ensure(
        report.terminal_settlement == Some(TerminalSettlement::from_outcome(outcome)),
        "terminal settlement does not reflect settled outcome",
    )?;
    let receipt = report
        .settle
        .as_ref()
        .ok_or("missing successor settle receipt")?;
    ensure(
        receipt.outcome == outcome
            && receipt.outcome_digest == expected_settle_digest(parts, report, outcome)?,
        "settle receipt outcome/digest mismatch",
    )?;
    ensure(
        report.external_io_count == 0 && report.retry_count == 0,
        "successor recovery performed or retried IO",
    )?;
    ensure(!report.permit_recovered, "successor recovered permit")?;
    ensure(
        parts.executor.invocation_count == expected_io
            && parts.executor.external_io_total == expected_io
            && parts.executor.retry_total == 0,
        "successor redispatched or retried original IO",
    )
}

fn correlated_owner_evidence(
    parts: &FixtureParts,
    boundary: &BoundaryReceipt,
    observation: &str,
) -> EvidenceRecord {
    EvidenceRecord {
        execution_id: parts.record.execution_id().to_owned(),
        attempt: 1,
        idempotency_key: parts.record.idempotency_key().to_owned(),
        original_fence: parts.record.original_fence().to_owned(),
        current_fence: parts.record.original_fence().to_owned(),
        ticket_digest: parts.record.ticket_digest_hex(),
        boundary_id: boundary.boundary_id.clone(),
        observation: observation.to_owned(),
        response_digest: None,
        wire_sha256: parts.request.expected_wire_sha256.clone(),
        monotonic_ms: 2,
        ledger_time_lower_bound_ms: None,
        ledger_time_upper_bound_ms: 0,
        exit_code: None,
        signal: None,
        timed_out: None,
        stderr_truncated: None,
        cleanup_status: "late_response".to_owned(),
        manual_debt: false,
        residual_debt: None,
        artifact_digest: parts.record.artifact_ref().artifact_digest().to_owned(),
        runtime_digest: parts.record.artifact_ref().runtime_digest().to_owned(),
    }
}

fn run_fail(vector_id: &str, controller: &mut FaultController) -> Result<Observed, String> {
    match vector_id {
        "E3-FAIL-001" => {
            let active = successor("owner-a", "fence-a", 0, 0);
            let result = v25_owner::failover::assess_initial_activation(Some(&active));
            ensure(
                result == Err(v25_owner::failover::AdmissionReject::ConcurrentActiveIncarnation),
                "concurrent active incarnation accepted",
            )?;
            controller.consume("successor.activate", "return_conflict");
            controller.verify_complete()?;
            Ok(observed(
                "rejected",
                "REJECTED",
                0,
                &["failover:single-active"],
            ))
        }
        "E3-FAIL-002" => {
            let mut parts = fake_fixture("e3-fail-002", ExternalOutcome::RespondedOk)?;
            terminate_tracked(&mut parts, "fence-a", "terminated-a");
            let inc = successor("owner-b", "fence-b", 10, 10);
            ensure(
                parts
                    .ledger
                    .activate_successor(inc.clone(), 10, false, true)
                    == Err("admit_after_not_elapsed"),
                "early activation accepted",
            )?;
            let mut owner = ReferenceOwner::new(
                inc,
                auth("owner-b", "fence-b", 1_000),
                &mut parts.ledger,
                &mut parts.clock,
                &mut parts.idle_guard,
                &mut parts.evidence,
                &mut parts.executor,
                OwnerHarness::default(),
            )
            .map_err(|e| e.to_string())?;
            ensure(
                matches!(
                    owner.admit(),
                    Err(OwnerError::AdmissionRejected("incarnation_not_active"))
                ),
                "inactive successor admitted",
            )?;
            drop(owner);
            ensure(
                parts
                    .ledger
                    .debt()
                    .iter()
                    .any(|x| x == "admit_after_not_elapsed"),
                "admit_after debt missing",
            )?;
            controller.consume("successor.before_admit_after", "admit_early");
            controller.verify_complete()?;
            Ok(observed(
                "rejected",
                "NO_TAKEOVER",
                0,
                &["failover:admit-early"],
            ))
        }
        "E3-FAIL-003" => {
            let mut parts = fake_fixture("e3-fail-003", ExternalOutcome::RespondedOk)?;
            crash_original(
                &mut parts,
                OwnerPoint::ExecutorAfterExternalIoBeforeEvidence,
            )?;
            controller.consume("executor.after_external_io_before_evidence", "crash_owner");
            let report = recover_with_successor(&mut parts, "fail-003-successor-pre-recovery")?;
            ensure(
                matches!(
                    report.classification,
                    RecoveryClassification::ReconcileDebt(_)
                ),
                "successor did not adopt debt",
            )?;
            assert_successor_settled(&parts, &report, ExternalOutcome::SendUncertain)?;
            controller.consume("successor.reconcile", "restart_owner");
            controller.verify_complete()?;
            Ok(observed(
                "send_uncertain",
                "SETTLED",
                1,
                &["failover:successor-reconcile"],
            ))
        }
        "E3-FAIL-004" => {
            let mut parts = fake_fixture("e3-fail-004", ExternalOutcome::RespondedOk)?;
            ensure(
                matches!(
                    parts.ledger.claim(&parts.record, &parts.current_auth),
                    ClaimResult::Claimed(_)
                ),
                "A claim failed",
            )?;
            terminate_tracked(&mut parts, "fence-a", "terminated-a");
            parts.ledger.advance_time_ms(120);
            activate_successor_tracked(
                &mut parts,
                successor("owner-b", "fence-b", 120, 120),
                120,
                false,
                true,
            )
            .map_err(|e| format!("B activation: {e}"))?;
            controller.consume("successor.activate", "advance_clock");
            let b_record = record_for(
                "e3-fail-004-b",
                "owner-b",
                "fence-b",
                dummy_artifact("e3-fail-004-b"),
                input_bytes_sha256_hex(b"b-wire"),
            );
            ensure(
                matches!(
                    parts
                        .ledger
                        .claim(&b_record, &auth("owner-b", "fence-b", 1_000)),
                    ClaimResult::Claimed(_)
                ),
                "B claim failed",
            )?;
            terminate_tracked(&mut parts, "fence-b", "terminated-b");
            parts.ledger.advance_time_ms(110);
            ensure(
                parts.ledger.activate_successor(
                    successor("owner-c", "fence-c", 230, 230),
                    230,
                    false,
                    true,
                ) == Err("admit_after_not_elapsed"),
                "early C accepted",
            )?;
            parts.ledger.advance_time_ms(10);
            activate_successor_tracked(
                &mut parts,
                successor("owner-c", "fence-c", 240, 240),
                240,
                false,
                true,
            )
            .map_err(|e| format!("C activation: {e}"))?;
            ensure(
                parts.ledger.active_incarnation().expect("active").fence == "fence-c",
                "C not active",
            )?;
            controller.verify_complete()?;
            Ok(observed(
                "not_applicable",
                "ORDERED_TAKEOVER",
                0,
                &["failover:a-b-c"],
            ))
        }
        "E3-FAIL-005" => {
            let mut parts = fake_fixture("e3-fail-005", ExternalOutcome::RespondedOk)?;
            terminate_tracked(&mut parts, "fence-a", "terminated-a");
            parts.ledger.advance_time_ms(120);
            ensure(
                parts.ledger.activate_successor(
                    successor("owner-b", "fence-b", 120, 120),
                    120,
                    true,
                    true,
                ) == Err("old_owner_alive"),
                "old-owner takeover accepted",
            )?;
            ensure(
                parts.ledger.debt().iter().any(|x| x == "old_owner_alive"),
                "old-owner debt missing",
            )?;
            controller.consume("successor.activate", "old_owner_alive");
            controller.verify_complete()?;
            Ok(observed(
                "rejected",
                "NO_TAKEOVER",
                0,
                &["failover:old-owner-alive"],
            ))
        }
        "E3-FAIL-006" => {
            let mut missing = fake_fixture("e3-fail-006-expiry", ExternalOutcome::RespondedOk)?;
            missing.ledger.omit_next_authorization_expiry();
            ensure(
                matches!(
                    missing.ledger.claim(&missing.record, &missing.current_auth),
                    ClaimResult::Claimed(_)
                ),
                "expiry fixture claim failed",
            )?;
            controller.consume("ledger.claim.before_commit", "omit_authorization_expiry");
            missing
                .ledger
                .record_termination_evidence("fence-a", "terminated-a");
            missing.ledger.advance_time_ms(1_000);
            ensure(
                missing.ledger.activate_successor(
                    successor("owner-b", "fence-b", 1_000, 1_000),
                    1_000,
                    false,
                    true,
                ) == Err("authorization_expiry_missing"),
                "missing expiry takeover accepted",
            )?;
            let mut unreadable =
                fake_fixture("e3-fail-006-evidence", ExternalOutcome::RespondedOk)?;
            unreadable.evidence.set_unreadable(true);
            unreadable
                .ledger
                .record_termination_evidence("fence-a", "terminated-a");
            unreadable.ledger.advance_time_ms(120);
            ensure(
                unreadable.ledger.activate_successor(
                    successor("owner-b", "fence-b", 120, 120),
                    120,
                    false,
                    false,
                ) == Err("evidence_unreadable"),
                "unreadable evidence takeover accepted",
            )?;
            controller.consume("successor.activate", "deny_evidence_read");
            controller.verify_complete()?;
            Ok(observed(
                "rejected",
                "NO_TAKEOVER",
                0,
                &["failover:expiry-missing", "failover:evidence-unreadable"],
            ))
        }
        other => Err(format!("unknown FAIL vector {other}")),
    }
}

fn collect_rs_files(dir: &Path, output: &mut Vec<PathBuf>) -> Result<(), String> {
    for entry in fs::read_dir(dir).map_err(|e| format!("read_dir {}: {e}", dir.display()))? {
        let path = entry.map_err(|e| e.to_string())?.path();
        if path.is_dir() {
            collect_rs_files(&path, output)?;
        } else if path.extension().is_some_and(|extension| extension == "rs") {
            output.push(path);
        }
    }
    Ok(())
}

fn scan_iso_001() -> Result<Observed, String> {
    let root = Path::new(env!("CARGO_MANIFEST_DIR"));
    let cargo = fs::read_to_string(root.join("Cargo.toml")).map_err(|e| e.to_string())?;
    ensure(
        cargo.contains("v25-core = { path = \"../core\" }")
            && cargo.contains("v25-process = { path = \"../process\" }"),
        "path dependencies mismatch",
    )?;
    for forbidden in [
        "wasmtime", "tokio", "reqwest", "hyper", "sqlx", "postgres", "rusqlite", "mysql",
        "deepseek", "openai", "serde", "v24", "v26",
    ] {
        ensure(
            !cargo.to_lowercase().contains(forbidden),
            format!("Cargo.toml forbidden token {forbidden}"),
        )?;
    }
    let lock = fs::read_to_string(root.join("Cargo.lock")).map_err(|e| e.to_string())?;
    for forbidden in [
        "wasmtime", "tokio", "reqwest", "hyper", "sqlx", "postgres", "rusqlite", "mysql",
        "deepseek", "openai", "serde",
    ] {
        ensure(
            !lock
                .to_lowercase()
                .contains(&format!("name = \"{forbidden}\"")),
            format!("Cargo.lock forbidden package {forbidden}"),
        )?;
    }
    let mut rust_files = Vec::new();
    collect_rs_files(&root.join("src"), &mut rust_files)?;
    collect_rs_files(&root.join("tests"), &mut rust_files)?;
    ensure(!rust_files.is_empty(), "recursive Rust scan found no files")?;
    for path in rust_files {
        let source = fs::read_to_string(&path).map_err(|e| e.to_string())?;
        for token in [
            concat!("wasm", "time::"),
            concat!("to", "kio::"),
            concat!("req", "west::"),
            concat!("hy", "per::"),
            concat!("sq", "lx::"),
            concat!("post", "gres::"),
            concat!("rus", "qlite::"),
            concat!("v2", "4::"),
            concat!("v2", "6::"),
        ] {
            ensure(
                !source.contains(token),
                format!("{} contains {token}", path.display()),
            )?;
        }
    }
    Ok(observed(
        "not_applicable",
        "PASS",
        0,
        &["isolation:dependency-scan"],
    ))
}

fn run_iso(vector_id: &str, controller: &mut FaultController) -> Result<Observed, String> {
    match vector_id {
        "E3-ISO-001" => {
            controller.verify_complete()?;
            scan_iso_001()
        }
        "E3-ISO-002" => {
            controller.verify_complete()?;
            let mut parts = process_fixture("e3-iso-002", "probe_env")?;
            let env = parts
                .process_layout
                .as_ref()
                .expect("layout")
                .descriptor
                .env()
                .clone();
            let keys = env.keys().cloned().collect::<BTreeSet<_>>();
            ensure(
                keys == BTreeSet::from(["LANG".to_owned(), "PYTHONIOENCODING".to_owned()]),
                format!("env closure mismatch {keys:?}"),
            )?;
            for key in keys {
                let lower = key.to_lowercase();
                ensure(
                    !lower.starts_with("pg")
                        && !lower.contains("token")
                        && !lower.contains("secret")
                        && !lower.contains("key")
                        && !lower.contains("provider"),
                    format!("forbidden env key {key}"),
                )?;
            }
            let run =
                attempt_dispatch(&mut parts, OwnerHarness::default()).map_err(|e| e.to_string())?;
            ensure(
                run.report.outcome == ExternalOutcome::RespondedOk,
                "process env dispatch failed",
            )?;
            let Some(InvokeResponse::Success { value, .. }) = parts.executor.process_response()
            else {
                return Err("probe_env child success response missing".to_owned());
            };
            let JsonValue::Object(probe) = value else {
                return Err("probe_env child response value is not an object".to_owned());
            };
            ensure(
                probe.get("forbidden_present") == Some(&JsonValue::Array(Vec::new())),
                "spawned child observed forbidden environment keys",
            )?;
            let expected_cwd = parts
                .process_layout
                .as_ref()
                .expect("layout")
                .descriptor
                .cwd()
                .to_owned();
            ensure(
                probe.get("cwd") == Some(&JsonValue::String(expected_cwd)),
                "spawned child cwd does not exactly match descriptor cwd",
            )?;
            assert_settled(&parts, ExternalOutcome::RespondedOk)?;
            Ok(observed(
                "responded_ok",
                "SETTLED",
                1,
                &["isolation:env-scrub"],
            ))
        }
        "E3-ISO-003" => {
            let mut parts = process_fixture("e3-iso-003", "success")?;
            let request = parts.request.clone();
            let mut owner =
                build_owner(&mut parts, OwnerHarness::default()).map_err(|e| e.to_string())?;
            owner.admit().map_err(|e| e.to_string())?;
            let first = owner.dispatch_once(&request).map_err(|e| e.to_string())?;
            ensure(
                first.outcome == ExternalOutcome::RespondedOk,
                "first process IO failed",
            )?;
            let second = owner
                .dispatch_once(&request)
                .expect_err("second dispatch must fail");
            drop(owner);
            ensure(
                parts.executor.invocation_count == 1,
                "first process spawn missing",
            )?;
            ensure(
                second == OwnerError::SecondExternalIoBlocked,
                "same-owner second error mismatch",
            )?;
            let restarted = attempt_dispatch(&mut parts, OwnerHarness::default())
                .expect_err("restart redispatch must fail");
            ensure(
                restarted == OwnerError::RecoveryRequired,
                "restart redispatch error mismatch",
            )?;
            ensure(
                parts.executor.invocation_count == 1 && parts.executor.external_io_total == 1,
                "second real spawn/external IO occurred",
            )?;
            controller.consume("executor.before_external_io", "second_external_io");
            controller.verify_complete()?;
            Ok(observed(
                "responded_ok",
                "SETTLED",
                1,
                &["isolation:second-io-blocked"],
            ))
        }
        other => Err(format!("unknown ISO vector {other}")),
    }
}

fn run_orc(vector_id: &str, controller: &mut FaultController) -> Result<Observed, String> {
    match vector_id {
        "E3-ORC-001" => {
            controller.verify_complete()?;
            let mut parts = process_fixture("e3-orc-001", "success")?;
            let run =
                attempt_dispatch(&mut parts, OwnerHarness::default()).map_err(|e| e.to_string())?;
            assert_event_order(
                &run.events,
                &[
                    OwnerPoint::Claim,
                    OwnerPoint::BoundaryCommit,
                    OwnerPoint::IdleGuardEnter,
                    OwnerPoint::ClockSample,
                    OwnerPoint::Revalidate,
                    OwnerPoint::ExecutorBeforeExternalIo,
                    OwnerPoint::ExecutorAfterExternalIoBeforeEvidence,
                    OwnerPoint::EvidenceAppend,
                    OwnerPoint::LedgerReceipt,
                    OwnerPoint::Settle,
                ],
            )?;
            ensure(
                run.report.outcome == ExternalOutcome::RespondedOk && run.report.retry_count == 0,
                "happy path outcome/retry mismatch",
            )?;
            ensure(
                parts.executor.invocation_count == 1,
                "process spawn count mismatch",
            )?;
            let boundary = run.report.boundary.as_ref().ok_or("boundary missing")?;
            ensure(
                boundary.authorization_expiry_ms == parts.request.action_deadline_ms,
                "authorization expiry is not the action-completed equality boundary",
            )?;
            ensure(
                parts.incarnation.cleanup_margin_ms > 0
                    && boundary
                        .authorization_expiry_ms
                        .checked_add(parts.incarnation.cleanup_margin_ms)
                        .is_some_and(|with_cleanup| {
                            with_cleanup > boundary.authorization_expiry_ms
                        }),
                "cleanup margin is not independent of authorization expiry",
            )?;
            let evidence = sole_evidence(&parts)?;
            assert_evidence_projection(
                &evidence,
                ExternalOutcome::RespondedOk,
                true,
                Some(0),
                None,
                Some(false),
                Some(false),
                "verified_clean",
                false,
                None,
            )?;
            let settle = run.report.settle.as_ref().ok_or("settle missing")?;
            assert_fact_bound_settle(&parts, ExternalOutcome::RespondedOk, &settle.outcome_digest)?;
            assert_settled(&parts, ExternalOutcome::RespondedOk)?;
            Ok(observed(
                "responded_ok",
                "SETTLED",
                1,
                &["owner:happy-order", "process:offline-success"],
            ))
        }
        "E3-ORC-002" => {
            let mut parts = fake_fixture("e3-orc-002", ExternalOutcome::RespondedOk)?;
            parts
                .ledger
                .inject_boundary_fault(CommitFault::BeforeCommit);
            let run =
                attempt_dispatch(&mut parts, OwnerHarness::default()).map_err(|e| e.to_string())?;
            ensure(
                run.report.path == OwnerPath::AckLossRecovery
                    && run.report.outcome == ExternalOutcome::KnownNotSent,
                "absent boundary recovery mismatch",
            )?;
            ensure(
                parts.executor.invocation_count == 0,
                "executor ran without committed boundary",
            )?;
            assert_settled(&parts, ExternalOutcome::KnownNotSent)?;
            write_and_verify_ledger_fixture(&parts, "orc-002-boundary-ack-loss")?;
            controller.consume("ledger.boundary.before_commit", "drop_ack");
            controller.verify_complete()?;
            Ok(observed(
                "known_not_sent",
                "SETTLED",
                0,
                &["owner:no-boundary-no-io"],
            ))
        }
        "E3-ORC-003" => {
            let mut enumeration =
                fake_fixture("e3-orc-003-enumerate", ExternalOutcome::RespondedOk)?;
            enumeration.idle_guard.set_enumeration_ok(false);
            let run = attempt_dispatch(&mut enumeration, OwnerHarness::default())
                .map_err(|e| e.to_string())?;
            ensure(
                run.report.external_io_count == 0 && enumeration.executor.invocation_count == 0,
                "enumeration failure reached IO",
            )?;
            controller.consume("idle_guard.enumerate", "return_unknown");

            let mut non_idle = fake_fixture("e3-orc-003-nonidle", ExternalOutcome::RespondedOk)?;
            non_idle
                .idle_guard
                .set_states(vec![ControlledConnectionState::InTransaction]);
            let run = attempt_dispatch(&mut non_idle, OwnerHarness::default())
                .map_err(|e| e.to_string())?;
            ensure(
                run.report.external_io_count == 0 && non_idle.executor.invocation_count == 0,
                "non-idle failure reached IO",
            )?;
            controller.consume("idle_guard.probe", "borrower_non_idle");

            let mut borrower = fake_fixture("e3-orc-003-borrower", ExternalOutcome::RespondedOk)?;
            borrower
                .idle_guard
                .borrow_controlled_connection()
                .map_err(|e| format!("borrower setup: {e}"))?;
            let run = attempt_dispatch(&mut borrower, OwnerHarness::default())
                .map_err(|e| e.to_string())?;
            ensure(
                run.report.external_io_count == 0 && borrower.executor.invocation_count == 0,
                "borrower failure reached IO",
            )?;
            ensure(
                !borrower.idle_guard.debt().is_empty(),
                "borrower debt missing",
            )?;
            controller.consume("idle_guard.borrow_during_guard", "concurrent_borrower");

            let mut stale = fake_fixture("e3-orc-003-clock-stale", ExternalOutcome::RespondedOk)?;
            stale.clock.stale_after_capture();
            let run =
                attempt_dispatch(&mut stale, OwnerHarness::default()).map_err(|e| e.to_string())?;
            ensure(
                run.report.external_io_count == 0 && stale.executor.invocation_count == 0,
                "stale clock reached IO",
            )?;
            controller.consume("clock.sample", "clock_stale");

            let mut revalidate =
                fake_fixture("e3-orc-003-revalidate", ExternalOutcome::RespondedOk)?;
            revalidate.ledger.set_revalidate_unknown();
            let run = attempt_dispatch(&mut revalidate, OwnerHarness::default())
                .map_err(|e| e.to_string())?;
            ensure(
                run.report.external_io_count == 0 && revalidate.executor.invocation_count == 0,
                "revalidate unknown reached IO",
            )?;
            controller.consume("ledger.revalidate.before_return", "return_unknown");

            let mut expiry = fake_fixture("e3-orc-003-expiry", ExternalOutcome::RespondedOk)?;
            expiry.clock.inner.advance_ms(1);
            let run = attempt_dispatch(&mut expiry, OwnerHarness::default())
                .map_err(|e| e.to_string())?;
            ensure(
                run.report.outcome == ExternalOutcome::SendUncertain
                    && run.report.external_io_count == 0
                    && expiry.executor.invocation_count == 0,
                "insufficient authorization expiry reached IO",
            )?;
            let evidence = sole_evidence(&expiry)?;
            assert_evidence_projection(
                &evidence,
                ExternalOutcome::SendUncertain,
                false,
                None,
                None,
                None,
                None,
                "authorization_expiry_rejected_before_external_io",
                true,
                Some("authorization_expiry_rejected_before_external_io"),
            )?;
            let settle = run.report.settle.as_ref().ok_or("expiry settle missing")?;
            assert_fact_bound_settle(
                &expiry,
                ExternalOutcome::SendUncertain,
                &settle.outcome_digest,
            )?;

            let mut mismatch =
                fake_fixture("e3-orc-003-expiry-mismatch", ExternalOutcome::RespondedOk)?;
            mismatch.ledger.set_revalidate_expiry_mismatch();
            let run = attempt_dispatch(&mut mismatch, OwnerHarness::default())
                .map_err(|e| e.to_string())?;
            ensure(
                run.report.outcome == ExternalOutcome::SendUncertain
                    && run.report.external_io_count == 0
                    && mismatch.executor.invocation_count == 0,
                "authorization expiry mismatch reached IO",
            )?;
            let evidence = sole_evidence(&mismatch)?;
            assert_evidence_projection(
                &evidence,
                ExternalOutcome::SendUncertain,
                false,
                None,
                None,
                None,
                None,
                "authorization_expiry_mismatch_before_external_io",
                true,
                Some("authorization_expiry_mismatch_before_external_io"),
            )?;
            controller.verify_complete()?;
            Ok(observed(
                "send_uncertain",
                "SETTLED",
                0,
                &["owner:idle-clock-revalidate-fail-closed"],
            ))
        }
        "E3-ORC-004" => {
            controller.verify_complete()?;
            let mut parts = process_fixture("e3-orc-004", "cleanup_fail")?;
            if let ExecutorBackend::Process(executor) = &mut parts.executor.backend {
                executor.inject_process_group_survive_and_cleanup_failure_for_conformance();
            }
            let run =
                attempt_dispatch(&mut parts, OwnerHarness::default()).map_err(|e| e.to_string())?;
            assert_event_order(
                &run.events,
                &[
                    OwnerPoint::EvidenceAppendBeforeWrite,
                    OwnerPoint::LedgerReceipt,
                    OwnerPoint::Settle,
                ],
            )?;
            ensure(run.report.evidence.is_some(), "evidence receipt missing")?;
            let evidence = sole_evidence(&parts)?;
            assert_evidence_projection(
                &evidence,
                ExternalOutcome::RespondedOk,
                true,
                Some(0),
                None,
                Some(false),
                Some(false),
                "unproven",
                true,
                Some("process_cleanup_unproven"),
            )?;
            let settle = run.report.settle.as_ref().ok_or("settle missing")?;
            let zero_debt = OutcomeRecord::with_facts(
                ExternalOutcome::RespondedOk,
                evidence.response_digest.clone(),
                false,
                false,
            )
            .digest_hex();
            ensure(
                settle.outcome_digest != zero_debt,
                "cleanup debt did not change the settlement digest",
            )?;
            assert_fact_bound_settle(&parts, ExternalOutcome::RespondedOk, &settle.outcome_digest)?;
            assert_settled(&parts, ExternalOutcome::RespondedOk)?;
            Ok(observed(
                "responded_ok",
                "SETTLED",
                1,
                &["owner:evidence-before-settle"],
            ))
        }
        "E3-ORC-005" => {
            controller.verify_complete()?;
            let mut parts = process_fixture("e3-orc-005", "typed_error")?;
            let run =
                attempt_dispatch(&mut parts, OwnerHarness::default()).map_err(|e| e.to_string())?;
            ensure(
                run.report.outcome == ExternalOutcome::RespondedError
                    && run.report.retry_count == 0,
                "responded_error/retry mismatch",
            )?;
            ensure(
                parts.executor.invocation_count == 1,
                "responded_error executor count mismatch",
            )?;
            let evidence = sole_evidence(&parts)?;
            assert_evidence_projection(
                &evidence,
                ExternalOutcome::RespondedError,
                true,
                Some(3),
                None,
                Some(false),
                Some(false),
                "verified_clean",
                false,
                None,
            )?;
            let settle = run.report.settle.as_ref().ok_or("settle missing")?;
            assert_fact_bound_settle(
                &parts,
                ExternalOutcome::RespondedError,
                &settle.outcome_digest,
            )?;
            assert_settled(&parts, ExternalOutcome::RespondedError)?;
            Ok(observed(
                "responded_error",
                "SETTLED",
                1,
                &["owner:responded-error-single-settle"],
            ))
        }
        "E3-ORC-006" => {
            controller.verify_complete()?;
            let mut parts = process_fixture("e3-orc-006", "success")?;
            if let ExecutorBackend::Process(executor) = &mut parts.executor.backend {
                executor.inject_deadline_timeout_for_conformance();
            }
            let run =
                attempt_dispatch(&mut parts, OwnerHarness::default()).map_err(|e| e.to_string())?;
            ensure(
                run.report.outcome == ExternalOutcome::SendUncertain && run.report.retry_count == 0,
                "uncertain/retry mismatch",
            )?;
            ensure(
                parts.executor.invocation_count == 1,
                "uncertain second IO observed",
            )?;
            let evidence = sole_evidence(&parts)?;
            assert_evidence_projection(
                &evidence,
                ExternalOutcome::SendUncertain,
                false,
                None,
                None,
                Some(true),
                Some(false),
                "verified_clean",
                true,
                Some("executor_send_uncertain"),
            )?;
            let settle = run.report.settle.as_ref().ok_or("settle missing")?;
            assert_fact_bound_settle(
                &parts,
                ExternalOutcome::SendUncertain,
                &settle.outcome_digest,
            )?;
            assert_settled(&parts, ExternalOutcome::SendUncertain)?;

            let mut unknown = process_fixture("e3-orc-006-unknown", "success")?;
            if let ExecutorBackend::Process(executor) = &mut unknown.executor.backend {
                executor.inject_child_reap_fail_before_for_conformance();
            }
            let run = attempt_dispatch(&mut unknown, OwnerHarness::default())
                .map_err(|e| e.to_string())?;
            ensure(
                run.report.outcome == ExternalOutcome::SendUncertain
                    && unknown.executor.invocation_count == 1,
                "unknown metadata dispatch mismatch",
            )?;
            let evidence = sole_evidence(&unknown)?;
            assert_evidence_projection(
                &evidence,
                ExternalOutcome::SendUncertain,
                false,
                None,
                None,
                None,
                None,
                "unproven",
                true,
                Some("executor_metadata_unknown:exit_code+signal+stderr_truncated+timed_out"),
            )?;
            let settle = run.report.settle.as_ref().ok_or("unknown settle missing")?;
            assert_fact_bound_settle(
                &unknown,
                ExternalOutcome::SendUncertain,
                &settle.outcome_digest,
            )?;

            let mut contradiction = process_fixture("e3-orc-006-contradiction", "success")?;
            contradiction
                .executor
                .inject_contradictory_signal_metadata();
            let run = attempt_dispatch(&mut contradiction, OwnerHarness::default())
                .map_err(|e| e.to_string())?;
            ensure(
                run.report.outcome == ExternalOutcome::SendUncertain
                    && contradiction.executor.invocation_count == 1,
                "contradictory metadata did not downgrade outcome",
            )?;
            let evidence = sole_evidence(&contradiction)?;
            assert_evidence_projection(
                &evidence,
                ExternalOutcome::SendUncertain,
                true,
                Some(0),
                Some("TERM"),
                Some(false),
                Some(false),
                "verified_clean",
                true,
                Some("executor_metadata_contradiction"),
            )?;
            let settle = run
                .report
                .settle
                .as_ref()
                .ok_or("contradiction settle missing")?;
            assert_fact_bound_settle(
                &contradiction,
                ExternalOutcome::SendUncertain,
                &settle.outcome_digest,
            )?;
            Ok(observed(
                "send_uncertain",
                "SETTLED",
                1,
                &["owner:unknown-debt-no-retry"],
            ))
        }
        other => Err(format!("unknown ORC vector {other}")),
    }
}

fn run_rec(vector_id: &str, controller: &mut FaultController) -> Result<Observed, String> {
    match vector_id {
        "E3-REC-001" => {
            let mut before = fake_fixture("e3-rec-001-claim-before", ExternalOutcome::RespondedOk)?;
            before.ledger.inject_claim_fault(CommitFault::BeforeCommit);
            let run = attempt_dispatch(&mut before, OwnerHarness::default())
                .map_err(|e| e.to_string())?;
            ensure(
                run.report.path == OwnerPath::NewDispatch,
                "before-commit claim not reclaimed",
            )?;
            write_and_verify_ledger_fixture(&before, "rec-001-claim-before-commit")?;
            controller.consume("ledger.claim.before_commit", "drop_ack");
            let mut after = fake_fixture("e3-rec-001-claim-after", ExternalOutcome::RespondedOk)?;
            after
                .ledger
                .inject_claim_fault(CommitFault::AfterCommitBeforeAck);
            let run =
                attempt_dispatch(&mut after, OwnerHarness::default()).map_err(|e| e.to_string())?;
            ensure(
                run.report.path == OwnerPath::AckLossRecovery
                    && run.report.outcome == ExternalOutcome::KnownNotSent,
                "claim ack-loss mismatch",
            )?;
            ensure(
                after.executor.invocation_count == 0,
                "claim ack-loss reached executor",
            )?;
            write_and_verify_ledger_fixture(&after, "rec-001-claim-after-commit")?;
            controller.consume("ledger.claim.after_commit_before_ack", "drop_ack");
            let mut crash = fake_fixture("e3-rec-001-crash", ExternalOutcome::RespondedOk)?;
            let err = attempt_dispatch(
                &mut crash,
                OwnerHarness::with_crash_at(OwnerPoint::AfterClaimBeforeBoundary),
            )
            .expect_err("after-claim crash must fire");
            ensure(
                err == OwnerError::CrashInjected(OwnerPoint::AfterClaimBeforeBoundary),
                "after-claim crash mismatch",
            )?;
            controller.consume("owner.after_claim_before_boundary", "crash_owner");
            controller.consume("owner.crash", "crash_owner");
            ensure(
                !crash.ledger.durable_snapshot_contains_permit_material(),
                "permit material in durable snapshot",
            )?;
            write_and_verify_ledger_fixture(&crash, "rec-001-after-claim-pre-restart")?;
            let report = recover_execution(&mut crash).map_err(|e| e.to_string())?;
            controller.consume("owner.restart", "restart_owner");
            ensure(
                report.classification == RecoveryClassification::SettledKnownNotSent,
                "after-claim recovery mismatch",
            )?;
            ensure(
                crash.executor.invocation_count == 0,
                "after-claim crash reached executor",
            )?;
            controller.verify_complete()?;
            Ok(observed(
                "known_not_sent",
                "SETTLED",
                0,
                &["recovery:after-claim-crash", "recovery:claim-ack-reread"],
            ))
        }
        "E3-REC-002" => {
            let mut absent = fake_fixture("e3-rec-002-absent", ExternalOutcome::RespondedOk)?;
            absent
                .ledger
                .inject_boundary_fault(CommitFault::BeforeCommit);
            let run = attempt_dispatch(&mut absent, OwnerHarness::default())
                .map_err(|e| e.to_string())?;
            ensure(
                run.report.outcome == ExternalOutcome::KnownNotSent
                    && absent.executor.invocation_count == 0,
                "absent boundary mismatch",
            )?;
            write_and_verify_ledger_fixture(&absent, "rec-002-boundary-absent")?;
            controller.consume("ledger.boundary.before_commit", "drop_ack");
            let mut present = fake_fixture("e3-rec-002-present", ExternalOutcome::RespondedOk)?;
            present
                .ledger
                .inject_boundary_fault(CommitFault::AfterCommitBeforeAck);
            let run = attempt_dispatch(&mut present, OwnerHarness::default())
                .map_err(|e| e.to_string())?;
            ensure(
                run.report.outcome == ExternalOutcome::SendUncertain
                    && present.executor.invocation_count == 0,
                "present boundary mismatch",
            )?;
            write_and_verify_ledger_fixture(&present, "rec-002-boundary-present")?;
            controller.consume("ledger.boundary.after_commit_before_ack", "drop_ack");
            controller.verify_complete()?;
            Ok(observed(
                "send_uncertain",
                "SETTLED",
                0,
                &["recovery:boundary-ack-reread"],
            ))
        }
        "E3-REC-003" => {
            let mut parts = fake_fixture("e3-rec-003", ExternalOutcome::RespondedOk)?;
            let err = attempt_dispatch(
                &mut parts,
                OwnerHarness::with_crash_at(OwnerPoint::ExecutorAfterExternalIoBeforeEvidence),
            )
            .expect_err("after-IO crash must fire");
            ensure(
                err == OwnerError::CrashInjected(OwnerPoint::ExecutorAfterExternalIoBeforeEvidence),
                "after-IO crash mismatch",
            )?;
            controller.consume("executor.after_external_io_before_evidence", "crash_owner");
            ensure(parts.executor.invocation_count == 1, "first IO missing")?;
            write_and_verify_ledger_fixture(&parts, "rec-003-after-io-pre-restart")?;
            let report = recover_execution(&mut parts).map_err(|e| e.to_string())?;
            controller.consume("owner.restart", "restart_owner");
            ensure(
                report.terminal_settlement == Some(TerminalSettlement::UnknownDebt),
                "after-IO recovery not unknown debt",
            )?;
            ensure(
                parts.executor.invocation_count == 1,
                "recovery reexecuted IO",
            )?;
            assert_settled(&parts, ExternalOutcome::SendUncertain)?;
            controller.verify_complete()?;
            Ok(observed(
                "send_uncertain",
                "SETTLED",
                1,
                &["recovery:after-io-before-evidence"],
            ))
        }
        "E3-REC-004" => {
            let mut before = fake_fixture("e3-rec-004-before", ExternalOutcome::RespondedError)?;
            before.ledger.inject_settle_fault(CommitFault::BeforeCommit);
            let run = attempt_dispatch(&mut before, OwnerHarness::default())
                .map_err(|e| e.to_string())?;
            ensure(
                run.report.outcome == ExternalOutcome::RespondedError
                    && run.report.retry_count == 0,
                "before-commit settle mismatch",
            )?;
            write_and_verify_ledger_fixture(&before, "rec-004-settle-before-commit")?;
            controller.consume("ledger.settle.before_commit", "drop_ack");
            let mut after = fake_fixture("e3-rec-004-after", ExternalOutcome::RespondedError)?;
            after
                .ledger
                .inject_settle_fault(CommitFault::AfterCommitBeforeAck);
            let run =
                attempt_dispatch(&mut after, OwnerHarness::default()).map_err(|e| e.to_string())?;
            ensure(
                run.report.outcome == ExternalOutcome::RespondedError
                    && run.report.settle.is_some(),
                "after-commit settle replay mismatch",
            )?;
            ensure(
                after.executor.invocation_count == 1,
                "settle replay caused second IO",
            )?;
            write_and_verify_ledger_fixture(&after, "rec-004-settle-after-commit")?;
            controller.consume("ledger.settle.after_commit_before_ack", "drop_ack");
            controller.verify_complete()?;
            Ok(observed(
                "responded_error",
                "SETTLED",
                1,
                &["recovery:settle-ack-replay"],
            ))
        }
        "E3-REC-005" => {
            let mut parts = fake_fixture("e3-rec-005", ExternalOutcome::RespondedOk)?;
            let err = attempt_dispatch(
                &mut parts,
                OwnerHarness::with_crash_at(OwnerPoint::AfterBoundaryBeforeIdleGuard),
            )
            .expect_err("after-boundary crash must fire");
            ensure(
                err == OwnerError::CrashInjected(OwnerPoint::AfterBoundaryBeforeIdleGuard),
                "after-boundary crash mismatch",
            )?;
            controller.consume("owner.after_boundary_before_idle_guard", "crash_owner");
            controller.consume("owner.crash", "crash_owner");
            let snapshot = parts.ledger.durable_snapshot();
            ensure(
                !snapshot.durable_snapshot_contains_permit_material(),
                "permit material in durable snapshot",
            )?;
            ensure(
                snapshot
                    .reread_record(parts.record.execution_id(), 1)
                    .map_err(|e| e.to_string())?
                    .is_some(),
                "execution record missing after restart",
            )?;
            write_and_verify_ledger_fixture(&parts, "rec-005-after-boundary-pre-restart")?;
            let report = recover_execution(&mut parts).map_err(|e| e.to_string())?;
            controller.consume("owner.restart", "restart_owner");
            ensure(!report.permit_recovered, "permit recovered after restart")?;
            ensure(
                parts.executor.invocation_count == 0,
                "permit path reached executor",
            )?;
            controller.verify_complete()?;
            Ok(observed(
                "send_uncertain",
                "SETTLED",
                0,
                &["recovery:no-permit-restart"],
            ))
        }
        "E3-REC-006" => {
            let mut denied = fake_fixture("e3-rec-006-deny", ExternalOutcome::RespondedOk)?;
            denied.evidence.deny_next_writes(true);
            let err = attempt_dispatch(&mut denied, OwnerHarness::default())
                .expect_err("denied write must fail");
            ensure(
                matches!(err, OwnerError::Evidence(EvidenceError::AppendFailed)),
                "denied write error mismatch",
            )?;
            controller.consume("evidence.append.before_write", "deny_evidence_write");
            let mut partial = fake_fixture("e3-rec-006-partial", ExternalOutcome::RespondedOk)?;
            partial.evidence.corrupt_next_append_partial();
            let err = attempt_dispatch(&mut partial, OwnerHarness::default())
                .expect_err("partial append must fail");
            ensure(
                matches!(err, OwnerError::Evidence(EvidenceError::PartialAppend)),
                "partial append error mismatch",
            )?;
            let admission = build_owner(&mut partial, OwnerHarness::default())
                .and_then(|mut owner| owner.admit().map(|_| ()));
            ensure(admission.is_err(), "partial append did not block admission")?;
            controller.consume("evidence.append.partial_write", "corrupt_partial_append");
            let mut after_write =
                fake_fixture("e3-rec-006-after-write", ExternalOutcome::RespondedOk)?;
            crash_original_at_evidence_stage(
                &mut after_write,
                EvidenceAppendInjection::CrashAfterWriteBeforeFsync,
                controller,
            )?;
            ensure(
                after_write
                    .evidence
                    .read_all()
                    .map_err(|error| format!("after-write evidence reread: {error}"))?
                    .len()
                    == 1,
                "after-write crash did not leave the written canonical evidence bytes",
            )?;
            let recovery = recover_execution(&mut after_write).map_err(|e| e.to_string())?;
            ensure(
                recovery.outcome == Some(ExternalOutcome::RespondedOk)
                    && recovery.external_io_count == 0
                    && after_write.executor.invocation_count == 1,
                "after-write recovery did not adopt durable evidence without reexecution",
            )?;
            let settle = recovery
                .settle
                .as_ref()
                .ok_or("after-write settle missing")?;
            assert_fact_bound_settle(
                &after_write,
                ExternalOutcome::RespondedOk,
                &settle.outcome_digest,
            )?;
            assert_settled(&after_write, ExternalOutcome::RespondedOk)?;
            let mut after_fsync =
                fake_fixture("e3-rec-006-after-fsync", ExternalOutcome::RespondedOk)?;
            crash_original_at_evidence_stage(
                &mut after_fsync,
                EvidenceAppendInjection::CrashAfterFsyncBeforeAck,
                controller,
            )?;

            let mut unreadable =
                fake_fixture("e3-rec-006-unreadable", ExternalOutcome::RespondedOk)?;
            unreadable.evidence.set_unreadable(true);
            let admission = build_owner(&mut unreadable, OwnerHarness::default())
                .and_then(|mut owner| owner.admit().map(|_| ()));
            ensure(
                matches!(
                    admission,
                    Err(OwnerError::Evidence(EvidenceError::ReadFailed))
                ),
                "unreadable evidence did not block admission",
            )?;
            ensure(
                unreadable.executor.invocation_count == 0,
                "unreadable evidence reached executor",
            )?;
            controller.verify_complete()?;
            Ok(observed(
                "send_uncertain",
                "FAIL_CLOSED",
                1,
                &["recovery:evidence-fail-closed"],
            ))
        }
        "E3-REC-007" => {
            controller.verify_complete()?;
            let mut parts = fake_fixture("e3-rec-007", ExternalOutcome::RespondedOk)?;
            parts.ledger.set_visibility_ok(false);
            let mut owner =
                build_owner(&mut parts, OwnerHarness::default()).map_err(|e| e.to_string())?;
            ensure(
                matches!(owner.admit(), Err(OwnerError::LedgerVisibilityFailure)),
                "visibility failure did not block admission",
            )?;
            drop(owner);
            ensure(
                parts.executor.invocation_count == 0,
                "visibility failure reached executor",
            )?;
            Ok(observed(
                "rejected",
                "FAIL_CLOSED",
                0,
                &["recovery:ledger-visibility-fail-closed"],
            ))
        }
        "E3-REC-008" => {
            let mut parts = fake_fixture("e3-rec-008", ExternalOutcome::RespondedOk)?;
            crash_original(
                &mut parts,
                OwnerPoint::ExecutorAfterExternalIoBeforeEvidence,
            )?;
            controller.consume("executor.after_external_io_before_evidence", "crash_owner");
            let report = recover_with_successor(&mut parts, "rec-008-successor-pre-recovery")?;
            ensure(
                matches!(
                    report.classification,
                    RecoveryClassification::ReconcileDebt(_)
                ),
                "missing successor evidence did not adopt debt",
            )?;
            assert_successor_settled(&parts, &report, ExternalOutcome::SendUncertain)?;
            controller.consume("successor.reconcile", "restart_owner");
            controller.verify_complete()?;
            Ok(observed(
                "send_uncertain",
                "SETTLED",
                1,
                &["recovery:successor-evidence-missing"],
            ))
        }
        "E3-REC-009" => {
            let mut parts = fake_fixture("e3-rec-009", ExternalOutcome::SendUncertain)?;
            crash_original_at_evidence_stage(
                &mut parts,
                EvidenceAppendInjection::CrashAfterFsyncBeforeAck,
                controller,
            )?;
            let report = recover_with_successor(&mut parts, "rec-009-successor-pre-recovery")?;
            ensure(
                matches!(
                    report.classification,
                    RecoveryClassification::ReconcileDebt(_)
                ),
                "uncertain successor evidence did not adopt debt",
            )?;
            assert_successor_settled(&parts, &report, ExternalOutcome::SendUncertain)?;
            controller.consume("successor.reconcile", "restart_owner");
            controller.verify_complete()?;
            Ok(observed(
                "send_uncertain",
                "SETTLED",
                1,
                &["recovery:successor-evidence-uncertain"],
            ))
        }
        "E3-REC-010" => {
            let mut parts = fake_fixture("e3-rec-010", ExternalOutcome::RespondedOk)?;
            crash_original_at_evidence_stage(
                &mut parts,
                EvidenceAppendInjection::CrashAfterFsyncBeforeAck,
                controller,
            )?;
            let report = recover_with_successor(&mut parts, "rec-010-successor-pre-recovery")?;
            ensure(
                report.classification == RecoveryClassification::ReconcileAdopted,
                "late response before settle was not adopted",
            )?;
            assert_successor_settled(&parts, &report, ExternalOutcome::RespondedOk)?;
            controller.consume("successor.reconcile", "restart_owner");
            controller.verify_complete()?;
            Ok(observed(
                "responded_ok",
                "SETTLED",
                1,
                &["recovery:successor-late-response-before-settle"],
            ))
        }
        "E3-REC-011" => {
            let mut parts = fake_fixture("e3-rec-011", ExternalOutcome::SendUncertain)?;
            let run =
                attempt_dispatch(&mut parts, OwnerHarness::default()).map_err(|e| e.to_string())?;
            ensure(
                run.report.outcome == ExternalOutcome::SendUncertain,
                "original uncertain dispatch mismatch",
            )?;
            assert_settled(&parts, ExternalOutcome::SendUncertain)?;
            let original_settle = run
                .report
                .settle
                .clone()
                .ok_or("missing original settle receipt")?;
            let boundary = parts
                .ledger
                .reread_boundary(parts.record.execution_id(), 1)
                .map_err(|e| e.to_string())?
                .ok_or("missing original boundary")?;
            let late = correlated_owner_evidence(&parts, &boundary, "responded_ok");
            parts
                .evidence
                .append(&late)
                .map_err(|e| format!("late evidence append: {e}"))?;
            let report = recover_with_successor(&mut parts, "rec-011-successor-pre-recovery")?;
            assert_successor_settled(&parts, &report, ExternalOutcome::SendUncertain)?;
            ensure(
                report.settle.as_ref() == Some(&original_settle),
                "late-after-settle recovery did not replay the original settle receipt",
            )?;
            ensure(
                parts
                    .ledger
                    .annotations(parts.record.execution_id(), 1)
                    .iter()
                    .any(|annotation| annotation == "late_evidence_annotation_only"),
                "late response after settle missing annotation-only marker",
            )?;
            controller.consume("successor.reconcile", "restart_owner");
            controller.verify_complete()?;
            Ok(observed(
                "send_uncertain",
                "SETTLED",
                1,
                &["recovery:successor-late-response-after-settle"],
            ))
        }
        "E3-REC-012" => {
            let mut parts = fake_fixture("e3-rec-012", ExternalOutcome::RespondedOk)?;
            crash_original(&mut parts, OwnerPoint::AfterClaimBeforeBoundary)?;
            controller.consume("owner.after_claim_before_boundary", "crash_owner");
            ensure(
                parts.executor.invocation_count == 0
                    && parts.ledger.state_of(parts.record.execution_id(), 1)
                        == Some(CoreState::Claimed),
                "after-claim successor fixture reached IO or boundary",
            )?;
            let report = recover_with_successor(&mut parts, "rec-012-successor-pre-recovery")?;
            ensure(
                report.classification == RecoveryClassification::ReconcileAdopted,
                "successor no-boundary recovery was not adopted",
            )?;
            assert_successor_settled_with_io(&parts, &report, ExternalOutcome::KnownNotSent, 0)?;
            controller.consume("successor.reconcile", "restart_owner");
            controller.verify_complete()?;
            Ok(observed(
                "known_not_sent",
                "SETTLED",
                0,
                &["recovery:successor-no-committed-boundary"],
            ))
        }
        other => Err(format!("unknown REC vector {other}")),
    }
}

fn run_scenario(vector_id: &str, controller: &mut FaultController) -> Result<Observed, String> {
    if vector_id.starts_with("E3-FAIL-") {
        run_fail(vector_id, controller)
    } else if vector_id.starts_with("E3-ISO-") {
        run_iso(vector_id, controller)
    } else if vector_id.starts_with("E3-ORC-") {
        run_orc(vector_id, controller)
    } else if vector_id.starts_with("E3-REC-") {
        run_rec(vector_id, controller)
    } else {
        Err(format!("no runner implementation for vector {vector_id}"))
    }
}

fn execute_vector(vector: &VectorDefinition) -> (Result<Observed, String>, Vec<FaultConsumption>) {
    let mut controller = match FaultController::new(&vector.faults) {
        Ok(controller) => controller,
        Err(error) => {
            return (
                Err(format!("fault declaration invalid: {error}")),
                Vec::new(),
            );
        }
    };
    if vector.harness != "owner_crash" {
        return (
            Err(format!(
                "vector {} harness is not owner_crash",
                vector.vector_id
            )),
            Vec::new(),
        );
    }
    let result = run_scenario(&vector.vector_id, &mut controller);
    (result, controller.consumptions().to_vec())
}

fn utc_now() -> (String, String) {
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs() as i64;
    let days = secs.div_euclid(86_400);
    let sod = secs.rem_euclid(86_400);
    let hour = sod / 3600;
    let minute = (sod % 3600) / 60;
    let second = sod % 60;
    let z = days + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1_460 + doe / 36_524 - doe / 146_096) / 365;
    let mut year = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let day = doy - (153 * mp + 2) / 5 + 1;
    let month = mp + if mp < 10 { 3 } else { -9 };
    if month <= 2 {
        year += 1;
    }
    (
        format!("{year:04}-{month:02}-{day:02}T{hour:02}:{minute:02}:{second:02}Z"),
        format!("{year:04}{month:02}{day:02}T{hour:02}{minute:02}{second:02}Z"),
    )
}

fn json_strings(values: &[String]) -> JsonValue {
    JsonValue::Array(values.iter().map(|value| string(value)).collect())
}

fn build_e3_manifest(
    design_bytes: &[u8],
    vector_path: &str,
    vector_bytes: &[u8],
    vectors: &[VectorDefinition],
) -> JsonValue {
    let mut requirements = BTreeSet::new();
    for vector in vectors {
        for requirement in &vector.requirement_ids {
            requirements.insert(requirement.clone());
        }
    }
    object(vec![
        (
            "coverage_requirements",
            JsonValue::Array(requirements.iter().map(|x| string(x)).collect()),
        ),
        (
            "design",
            object(vec![
                ("path", string(DESIGN_PATH)),
                ("sha256", string(&sha256_hex(design_bytes))),
            ]),
        ),
        ("milestone", string("E3")),
        (
            "schema_version",
            string(v25_core::conformance::MANIFEST_SCHEMA_VERSION),
        ),
        (
            "vector_file",
            object(vec![
                ("path", string(vector_path)),
                ("sha256", string(&sha256_hex(vector_bytes))),
            ]),
        ),
        (
            "vectors",
            JsonValue::Array(
                vectors
                    .iter()
                    .map(|vector| vector.manifest_entry.clone())
                    .collect(),
            ),
        ),
    ])
}

fn fault_report(consumptions: &[(String, Vec<FaultConsumption>)]) -> (JsonValue, bool) {
    let mut rows = Vec::new();
    let mut complete = true;
    for point in REQUIRED_E3_INJECTION_POINTS {
        let mut vector_ids = Vec::new();
        let mut consumed = Vec::new();
        for (vector_id, entries) in consumptions {
            for entry in entries {
                if entry.at == *point {
                    if !vector_ids.contains(vector_id) {
                        vector_ids.push(vector_id.clone());
                    }
                    let mut consumption = vec![
                        ("action", string(&entry.action)),
                        ("sequence", integer(entry.sequence)),
                        ("vector_id", string(vector_id)),
                    ];
                    if let Some(stage) = match *point {
                        "evidence.append.after_write_before_fsync" => {
                            Some("after_write_before_fsync")
                        }
                        "evidence.append.after_fsync_before_ack" => Some("after_fsync_before_ack"),
                        _ => None,
                    } {
                        consumption.push((
                            "consumption_evidence",
                            object(vec![
                                ("kind", string("fake_store_append_stage_trace")),
                                ("stage", string(stage)),
                                (
                                    "verification",
                                    string("consume_fake_evidence_append_crash required last_append_stage_trace at this exact stage"),
                                ),
                            ]),
                        ));
                    }
                    consumed.push(object(consumption));
                }
            }
        }
        if consumed.is_empty() {
            complete = false;
        }
        rows.push(object(vec![
            ("consumptions", JsonValue::Array(consumed)),
            ("injection_point", string(point)),
            (
                "status",
                string(if vector_ids.is_empty() {
                    "unused"
                } else {
                    "covered"
                }),
            ),
            ("vector_ids", json_strings(&vector_ids)),
        ]));
    }
    let mut used_actions = BTreeSet::new();
    for (_, entries) in consumptions {
        for entry in entries {
            used_actions.insert(entry.action.clone());
        }
    }
    let missing_actions = CLOSED_E3_FAULT_ACTIONS
        .iter()
        .filter(|action| !used_actions.contains((*action).to_owned()))
        .map(|action| string(action))
        .collect::<Vec<_>>();
    (
        object(vec![
            (
                "consumption_mode",
                string("observed_runtime_effect_with_fake_store_stage_trace"),
            ),
            ("milestone", string("E3")),
            ("missing_closed_actions", JsonValue::Array(missing_actions)),
            ("rows", JsonValue::Array(rows)),
            ("schema_version", string("v25-owner-fault-report-v2")),
            (
                "scope",
                object(vec![
                    ("crash_model", string("owner_crash_window_exact")),
                    (
                        "limitation",
                        string(
                            "fake-store staging does not prove host power-loss or kernel-crash durability",
                        ),
                    ),
                ]),
            ),
            (
                "verdict",
                string(if complete { "complete" } else { "incomplete" }),
            ),
        ]),
        complete,
    )
}

fn design_ref(requirement: &str) -> &'static str {
    if requirement.starts_with("R-OWNER-") {
        "docs/designs/v25-external-execution-core-design-2026-12-06.md#6-9"
    } else if requirement.starts_with("R-PROC-") {
        "docs/designs/v25-external-execution-core-design-2026-12-06.md#11"
    } else {
        "docs/designs/v25-external-execution-core-design-2026-12-06.md#4-9"
    }
}

fn coverage_notes(requirement: &str) -> &'static str {
    match requirement {
        "R-OWNER-ORDER" => {
            "Owner-order vectors include E2 offline process replay; fake cases remain local fixture only."
        }
        "R-OWNER-RECOVERY" => {
            "Crash/ack-loss vectors use file-backed JSONL evidence plus E1 durable-snapshot ledger fixture; no production durability claim."
        }
        "R-OWNER-FAILOVER" => {
            "Single-active, admit_after, ordered takeover, and successor reconcile are covered without redispatch."
        }
        "R-OWNER-ISOLATION" => {
            "Dependency scan, exact env scrub, and second-external-IO blocking are covered; no network/provider/db."
        }
        "R-PROC-NORETRY" => {
            "Owner-level replay of E2 no-retry discipline; second spawn is blocked before executor re-entry."
        }
        "R-PROC-WIRE" => "Owner-level replay uses the exact offline process invoke wire digest.",
        "R-PROC-ARTIFACT" => {
            "Owner-level replay uses canonical descriptor/ArtifactRef binding from the offline fixture."
        }
        "R-PROC-CLASSIFY" => {
            "Owner-level replay checks responded_error and send_uncertain classifications."
        }
        _ => {
            "Owner-level replay of the corresponding E1 fake-core semantic; not a replacement for E1/E2 milestones."
        }
    }
}

fn declared_fault(at: &str, action: &str) -> JsonValue {
    object(vec![
        ("action", string(action)),
        ("args", JsonValue::Object(JsonObject::new())),
        ("at", string(at)),
    ])
}

fn verify_fault_controller_negative_discipline() -> Result<(), String> {
    ensure(
        FaultController::new(&[declared_fault("unknown.point", "drop_ack")]).is_err(),
        "unknown injection point accepted",
    )?;
    ensure(
        FaultController::new(&[declared_fault(
            "evidence.append.before_write",
            "unknown_action",
        )])
        .is_err(),
        "unknown fault action accepted",
    )?;
    ensure(
        FaultController::new(&[
            declared_fault("evidence.append.before_write", "deny_evidence_write"),
            declared_fault("evidence.append.before_write", "deny_evidence_write"),
        ])
        .is_err(),
        "repeated injection point accepted",
    )?;
    let mut controller = FaultController::new(&[
        declared_fault("evidence.append.before_write", "deny_evidence_write"),
        declared_fault("evidence.append.partial_write", "corrupt_partial_append"),
    ])
    .map_err(|error| format!("valid fault self-check declarations rejected: {error}"))?;
    controller.consume("evidence.append.partial_write", "corrupt_partial_append");
    ensure(
        controller.verify_complete().is_err(),
        "wrong-order fault consumption accepted",
    )
}

fn run() -> Result<bool, String> {
    let args = parse_args()?;
    let vector_bytes = read_artifact(&args.vectors).map_err(|e| e.to_string())?;
    let vectors = load_vector_file(&vector_bytes).map_err(|e| e.to_string())?;
    verify_fault_controller_negative_discipline()?;
    ensure(
        vectors.len() == 27,
        format!("E3 vector count {} != 27", vectors.len()),
    )?;
    let design_bytes = read_artifact(DESIGN_PATH).map_err(|e| e.to_string())?;
    let manifest = build_e3_manifest(&design_bytes, &args.vectors, &vector_bytes, &vectors);
    write_canonical_artifact(&args.manifest, &manifest).map_err(|e| e.to_string())?;
    let manifest_bytes = read_artifact(&args.manifest).map_err(|e| e.to_string())?;
    let parsed_manifest = parse_artifact(&manifest_bytes, "manifest").map_err(|e| e.to_string())?;
    validate_manifest(&parsed_manifest, &design_bytes, &vector_bytes, &vectors)
        .map_err(|e| e.to_string())?;

    let (started_at, compact) = utc_now();
    let run_id = format!("E3-{compact}-local");
    let mut results = Vec::new();
    let mut pass = 0u64;
    let mut fail = 0u64;
    let mut all_consumptions = Vec::new();
    for vector in &vectors {
        let start = Instant::now();
        let (outcome, consumptions) = execute_vector(vector);
        let elapsed = start.elapsed().as_millis() as u64;
        all_consumptions.push((vector.vector_id.clone(), consumptions));
        let (status, error_text, io, retry, refs) = match outcome {
            Ok(observed) => {
                if observed_value(&observed) == JsonValue::Object(vector.expected.clone()) {
                    pass += 1;
                    (
                        "pass",
                        JsonValue::Null,
                        observed.external_io_count,
                        observed.retry_count,
                        observed.evidence_refs,
                    )
                } else {
                    fail += 1;
                    (
                        "fail",
                        string("expected_mismatch"),
                        observed.external_io_count,
                        observed.retry_count,
                        observed.evidence_refs,
                    )
                }
            }
            Err(error) => {
                fail += 1;
                let bounded = format!("infrastructure_or_assertion:{}", error.replace('\n', " "))
                    .chars()
                    .take(240)
                    .collect::<String>();
                ("fail", string(&bounded), 0, 0, Vec::new())
            }
        };
        results.push(object(vec![
            ("elapsed_ms", integer(elapsed)),
            ("error", error_text),
            ("evidence_refs", json_strings(&refs)),
            ("external_io_count", integer(u64::from(io))),
            ("retry_count", integer(u64::from(retry))),
            ("status", string(status)),
            ("vector_id", string(&vector.vector_id)),
        ]));
    }

    let total = vectors.len() as u64;
    let verdict = if fail == 0 { "pass_green" } else { "fail" };
    let (finished_at, _) = utc_now();
    let command = JsonValue::Array(std::env::args().map(|arg| string(&arg)).collect());
    let receipt = object(vec![
        ("command", command),
        (
            "counts",
            object(vec![
                ("fail", integer(fail)),
                ("missing", integer(0)),
                ("not_applicable", integer(0)),
                ("pass", integer(pass)),
                ("total", integer(total)),
            ]),
        ),
        (
            "environment",
            object(vec![
                ("arch", string(std::env::consts::ARCH)),
                ("cargo", string("cargo 1.96.0")),
                ("os", string(std::env::consts::OS)),
                ("python", string("python3 absolute-fixture")),
                ("rustc", string("rustc 1.96.0")),
            ]),
        ),
        ("finished_at", string(&finished_at)),
        (
            "manifest",
            object(vec![
                ("path", string(&args.manifest)),
                ("sha256", string(&sha256_hex(&manifest_bytes))),
            ]),
        ),
        ("milestone", string("E3")),
        (
            "redaction",
            object(vec![
                ("provider_content", string("excluded")),
                ("raw_prompt", string("excluded")),
                ("secrets", string("excluded")),
            ]),
        ),
        ("results", JsonValue::Array(results.clone())),
        ("run_id", string(&run_id)),
        (
            "schema_version",
            string(v25_core::conformance::RECEIPT_SCHEMA_VERSION),
        ),
        ("started_at", string(&started_at)),
        (
            "vector_file",
            object(vec![
                ("path", string(&args.vectors)),
                ("sha256", string(&sha256_hex(&vector_bytes))),
            ]),
        ),
        ("verdict", string(verdict)),
    ]);
    write_canonical_artifact(&args.receipt_out, &receipt).map_err(|e| e.to_string())?;
    let receipt_bytes = read_artifact(&args.receipt_out).map_err(|e| e.to_string())?;
    validate_receipt(&receipt, &manifest_bytes, &vector_bytes).map_err(|e| e.to_string())?;

    let (fault_report_value, fault_complete) = fault_report(&all_consumptions);
    write_canonical_artifact(&args.fault_report_out, &fault_report_value)
        .map_err(|e| e.to_string())?;

    let status_by_id = results
        .iter()
        .filter_map(|result| {
            let JsonValue::Object(object) = result else {
                return None;
            };
            match (object.get("vector_id"), object.get("status")) {
                (Some(JsonValue::String(id)), Some(JsonValue::String(status))) => {
                    Some((id.clone(), status.clone()))
                }
                _ => None,
            }
        })
        .collect::<BTreeMap<_, _>>();
    let mut requirements = BTreeSet::new();
    for vector in &vectors {
        for requirement in &vector.requirement_ids {
            requirements.insert(requirement.clone());
        }
    }
    let mut rows = Vec::new();
    let mut covered = 0u64;
    for requirement in requirements {
        let vector_ids = vectors
            .iter()
            .filter(|vector| {
                vector.requirement_ids.contains(&requirement)
                    && status_by_id
                        .get(&vector.vector_id)
                        .is_some_and(|status| status == "pass")
            })
            .map(|vector| vector.vector_id.clone())
            .collect::<Vec<_>>();
        let status = if vector_ids.is_empty() {
            "missing"
        } else {
            "covered"
        };
        if status == "covered" {
            covered += 1;
        }
        rows.push(object(vec![
            ("design_ref", string(design_ref(&requirement))),
            ("evidence_refs", json_strings(&vector_ids)),
            ("notes", string(coverage_notes(&requirement))),
            ("requirement_id", string(&requirement)),
            ("status", string(status)),
            ("vector_ids", json_strings(&vector_ids)),
        ]));
    }
    let missing = rows.len() as u64 - covered;
    let coverage_verdict = if missing == 0 && fail == 0 && fault_complete {
        "complete"
    } else {
        "incomplete"
    };
    let coverage = object(vec![
        (
            "manifest",
            object(vec![
                ("path", string(&args.manifest)),
                ("sha256", string(&sha256_hex(&manifest_bytes))),
            ]),
        ),
        ("milestone", string("E3")),
        (
            "receipt",
            object(vec![
                ("path", string(&args.receipt_out)),
                ("sha256", string(&sha256_hex(&receipt_bytes))),
            ]),
        ),
        ("rows", JsonValue::Array(rows)),
        (
            "schema_version",
            string(v25_core::conformance::COVERAGE_SCHEMA_VERSION),
        ),
        (
            "totals",
            object(vec![
                ("covered", integer(covered)),
                ("missing", integer(missing)),
                ("not_applicable", integer(0)),
            ]),
        ),
        ("verdict", string(coverage_verdict)),
    ]);
    write_canonical_artifact(&args.coverage_out, &coverage).map_err(|e| e.to_string())?;
    validate_coverage(&coverage).map_err(|e| e.to_string())?;
    Ok(fail == 0 && coverage_verdict == "complete")
}

fn main() -> ExitCode {
    match run() {
        Ok(true) => {
            println!("E3 conformance verdict=pass_green coverage=complete");
            ExitCode::SUCCESS
        }
        Ok(false) => {
            eprintln!("E3 conformance verdict=fail");
            ExitCode::from(1)
        }
        Err(error) => {
            eprintln!("E3 conformance infrastructure_error={error}");
            ExitCode::from(2)
        }
    }
}
