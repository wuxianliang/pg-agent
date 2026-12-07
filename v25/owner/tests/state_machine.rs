use std::path::PathBuf;
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

use v25_core::digest::{input_bytes_sha256_hex, sha256_hex};
use v25_core::fake::clock::FakeClock;
use v25_core::fake::evidence::FakeEvidenceStore;
use v25_core::fake::executor::FakeExecutor;
use v25_core::fake::idle_guard::FakeIdleGuard;
use v25_core::fake::ledger::{CommitFault, FakeLedger};
use v25_core::ports::{EvidenceError, EvidenceStore, LedgerPort};
use v25_core::state::CoreState;
use v25_core::strict_json::{JsonObject, JsonValue};
use v25_core::types::{
    ArtifactMode, ArtifactRef, BoundaryReceipt, CurrentAuth, EvidenceRecord, ExecutionRecord,
    ExternalOutcome, LeaseObservation, LedgerTimeSample, OutcomeRecord, OwnerIncarnation,
    RetryPolicy,
};
use v25_owner::harness::{OwnerHarness, OwnerPoint};
use v25_owner::{
    DispatchRequest, OwnerError, OwnerPath, RecoveryClassification, RecoveryReport,
    RecoveryRequest, ReferenceOwner, TerminalSettlement,
};

static NEXT_DIR: AtomicU64 = AtomicU64::new(1);
const WIRE: &[u8] = b"{\"input\":\"owner-test\"}\n";

struct TestDir(PathBuf);

impl TestDir {
    fn new(test_name: &str) -> Self {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .expect("system time after epoch")
            .as_nanos();
        let sequence = NEXT_DIR.fetch_add(1, Ordering::Relaxed);
        Self(std::env::temp_dir().join(format!("v25-owner-{test_name}-{nanos}-{sequence}")))
    }

    fn path(&self) -> &PathBuf {
        &self.0
    }
}

impl Drop for TestDir {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

fn owner_incarnation(
    owner: &str,
    fence: &str,
    activated_at: u64,
    admit_after: u64,
) -> OwnerIncarnation {
    OwnerIncarnation {
        owner: owner.to_owned(),
        fence: fence.to_owned(),
        activated_at_ms: activated_at,
        admit_after_ms: admit_after,
        max_action_deadline_ms: 100,
        cleanup_margin_ms: 20,
        termination_evidence: None,
    }
}

fn auth(owner: &str, fence: &str, lease_until_ms: u64) -> CurrentAuth {
    CurrentAuth {
        owner: owner.to_owned(),
        current_fence: fence.to_owned(),
        lease: LeaseObservation {
            lease_until_ms,
            sample: LedgerTimeSample {
                ledger_time_upper_bound_ms: 0,
                captured_at_mono_ms: 0,
                rtt_upper_bound_ms: Some(0),
                valid_until_mono_ms: 10_000,
            },
        },
    }
}

fn record_for(execution_id: &str, owner: &str, fence: &str) -> ExecutionRecord {
    let artifact = ArtifactRef::new(
        sha256_hex(b"artifact"),
        ArtifactMode::Script,
        sha256_hex(b"runtime"),
        "approval-owner-test",
        sha256_hex(b"descriptor"),
    )
    .expect("artifact ref");
    ExecutionRecord::new(
        execution_id,
        1,
        format!("idem-{execution_id}"),
        fence,
        owner,
        artifact,
        input_bytes_sha256_hex(WIRE),
        JsonValue::Object(JsonObject::new()),
        JsonValue::Object(JsonObject::new()),
        RetryPolicy::v1(),
    )
    .expect("execution record")
}

fn request_for(record: &ExecutionRecord) -> DispatchRequest {
    DispatchRequest {
        record: record.clone(),
        action_deadline_ms: 100,
        expected_wire_sha256: sha256_hex(WIRE),
    }
}

struct Setup {
    _dir: TestDir,
    ledger: FakeLedger,
    clock: FakeClock,
    idle_guard: FakeIdleGuard,
    evidence: FakeEvidenceStore,
    executor: FakeExecutor,
    incarnation: OwnerIncarnation,
    current_auth: CurrentAuth,
    record: ExecutionRecord,
    request: DispatchRequest,
}

fn setup_with_lease(test_name: &str, outcome: ExternalOutcome, lease_until_ms: u64) -> Setup {
    let dir = TestDir::new(test_name);
    let evidence = FakeEvidenceStore::create(dir.path()).expect("create evidence");
    let mut ledger = FakeLedger::new(0);
    let incarnation = owner_incarnation("owner-a", "fence-a", 0, 0);
    ledger.activate_initial_owner(incarnation.clone());
    let current_auth = auth("owner-a", "fence-a", lease_until_ms);
    let record = record_for(test_name, "owner-a", "fence-a");
    let request = request_for(&record);
    Setup {
        _dir: dir,
        ledger,
        clock: FakeClock::new(0, 0, Some(0), 10_000),
        idle_guard: FakeIdleGuard::idle_two_connections(),
        evidence,
        executor: FakeExecutor::new(outcome, WIRE.to_vec()),
        incarnation,
        current_auth,
        record,
        request,
    }
}

fn setup(test_name: &str, outcome: ExternalOutcome) -> Setup {
    setup_with_lease(test_name, outcome, 1_000)
}

fn evidence_for(evidence: &mut FakeEvidenceStore, execution_id: &str) -> Vec<EvidenceRecord> {
    evidence
        .read_all()
        .expect("read evidence")
        .into_iter()
        .filter(|record| record.execution_id == execution_id)
        .collect()
}

fn crash_during_dispatch(parts: &mut Setup, point: OwnerPoint) {
    let mut owner = ReferenceOwner::new(
        parts.incarnation.clone(),
        parts.current_auth.clone(),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::with_crash_at(point),
    )
    .expect("owner");
    owner.admit().expect("admission");
    let error = owner
        .dispatch_once(&parts.request)
        .expect_err("injected crash");
    assert_eq!(error, OwnerError::CrashInjected(point));
}

fn activate_successor_for_test(parts: &mut Setup) -> OwnerIncarnation {
    parts
        .ledger
        .record_termination_evidence("fence-a", "terminated-a");
    parts.ledger.advance_time_ms(120);
    let successor = owner_incarnation("owner-b", "fence-b", 120, 120);
    parts
        .ledger
        .activate_successor(successor.clone(), 120, false, true)
        .expect("successor activation");
    successor
}

fn recover_as_successor(parts: &mut Setup) -> RecoveryReport {
    let successor_incarnation = activate_successor_for_test(parts);
    let execution_id = parts.record.execution_id().to_owned();
    let wire = sha256_hex(WIRE);
    let mut successor = ReferenceOwner::new(
        successor_incarnation,
        auth("owner-b", "fence-b", 1_000),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::default(),
    )
    .expect("successor owner");
    successor.admit().expect("successor admission");
    let report = successor
        .recover_execution(RecoveryRequest {
            execution_id: &execution_id,
            attempt: 1,
            expected_wire_sha256: &wire,
        })
        .expect("successor recovery");
    drop(successor);
    report
}

fn correlated_evidence(
    parts: &Setup,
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
        wire_sha256: sha256_hex(WIRE),
        monotonic_ms: 2,
        ledger_time_lower_bound_ms: None,
        ledger_time_upper_bound_ms: 0,
        exit_code: None,
        signal: None,
        timed_out: Some(false),
        stderr_truncated: Some(false),
        cleanup_status: "late_test_evidence".to_owned(),
        manual_debt: false,
        residual_debt: None,
        artifact_digest: parts.record.artifact_ref().artifact_digest().to_owned(),
        runtime_digest: parts.record.artifact_ref().runtime_digest().to_owned(),
    }
}

fn assert_successor_settled(parts: &Setup, report: &RecoveryReport, outcome: ExternalOutcome) {
    assert_eq!(report.outcome, Some(outcome));
    assert_eq!(
        report.terminal_settlement,
        Some(TerminalSettlement::from_outcome(outcome))
    );
    let receipt = report.settle.as_ref().expect("settle receipt");
    assert_eq!(receipt.outcome, outcome);
    let mut facts = if report.boundary.is_none() {
        Some((None, false, false))
    } else {
        None::<(Option<String>, bool, bool)>
    };
    for evidence in parts
        .evidence
        .read_all()
        .expect("read evidence")
        .iter()
        .filter(|evidence| {
            evidence.execution_id == parts.record.execution_id()
                && evidence.attempt == 1
                && evidence.observation == outcome.as_str()
        })
    {
        let candidate = (
            evidence.response_digest.clone(),
            evidence.manual_debt,
            evidence.residual_debt.is_some(),
        );
        if let Some(existing) = &facts {
            assert_eq!(*existing, candidate, "matching evidence facts conflict");
        }
        facts = Some(candidate);
    }
    let (response_digest, manual_debt, residual_debt) =
        facts.expect("matching evidence facts for successor settle");
    assert_eq!(
        receipt.outcome_digest,
        OutcomeRecord::with_facts(outcome, response_digest, manual_debt, residual_debt)
            .digest_hex()
    );
    assert_eq!(report.external_io_count, 0);
    assert_eq!(report.retry_count, 0);
    assert!(!report.permit_recovered);
    assert_eq!(
        parts.ledger.state_of(parts.record.execution_id(), 1),
        Some(CoreState::Settled(outcome))
    );
}

#[test]
fn happy_path_prescribed_order_and_single_settlement() {
    let mut parts = setup("happy-path", ExternalOutcome::RespondedOk);
    let mut owner = ReferenceOwner::new(
        parts.incarnation.clone(),
        parts.current_auth.clone(),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::default(),
    )
    .expect("owner");
    owner.admit().expect("admission");
    let report = owner.dispatch_once(&parts.request).expect("dispatch");

    assert_eq!(report.path, OwnerPath::NewDispatch);
    assert_eq!(report.outcome, ExternalOutcome::RespondedOk);
    assert_eq!(report.terminal_settlement, TerminalSettlement::RespondedOk);
    assert_eq!(report.external_io_count, 1);
    assert_eq!(report.retry_count, 0);
    assert!(report.boundary.is_some());
    assert!(report.evidence.is_some());
    assert!(report.settle.is_some());

    let events = owner.harness_events();
    let ordered = [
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
    ];
    for pair in ordered.windows(2) {
        let left = events.iter().position(|point| *point == pair[0]).unwrap();
        let right = events.iter().position(|point| *point == pair[1]).unwrap();
        assert!(left < right, "{:?} must precede {:?}", pair[0], pair[1]);
    }
    drop(owner);

    assert_eq!(parts.executor.invocation_count(), 1);
    assert_eq!(
        parts.ledger.state_of(parts.record.execution_id(), 1),
        Some(CoreState::Settled(ExternalOutcome::RespondedOk))
    );
    let evidence = evidence_for(&mut parts.evidence, parts.record.execution_id());
    assert_eq!(evidence.len(), 1);
    assert_eq!(evidence[0].observation, "responded_ok");
    assert!(!evidence[0].wire_sha256.is_empty());
}

#[test]
fn boundary_ack_loss_absent_commit_settles_not_sent_without_executor() {
    let mut parts = setup("boundary-absent", ExternalOutcome::RespondedOk);
    parts
        .ledger
        .inject_boundary_fault(CommitFault::BeforeCommit);
    let mut owner = ReferenceOwner::new(
        parts.incarnation.clone(),
        parts.current_auth.clone(),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::default(),
    )
    .expect("owner");
    owner.admit().expect("admission");
    let report = owner
        .dispatch_once(&parts.request)
        .expect("ack-loss recovery");
    drop(owner);

    assert_eq!(report.path, OwnerPath::AckLossRecovery);
    assert_eq!(report.outcome, ExternalOutcome::KnownNotSent);
    assert_eq!(report.terminal_settlement, TerminalSettlement::NotSent);
    assert_eq!(report.external_io_count, 0);
    assert_eq!(report.retry_count, 0);
    assert_eq!(parts.executor.invocation_count(), 0);
    assert_eq!(
        parts.ledger.state_of(parts.record.execution_id(), 1),
        Some(CoreState::Settled(ExternalOutcome::KnownNotSent))
    );
}

#[test]
fn boundary_ack_loss_committed_is_unknown_debt_without_executor() {
    let mut parts = setup("boundary-present", ExternalOutcome::RespondedOk);
    parts
        .ledger
        .inject_boundary_fault(CommitFault::AfterCommitBeforeAck);
    let mut owner = ReferenceOwner::new(
        parts.incarnation.clone(),
        parts.current_auth.clone(),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::default(),
    )
    .expect("owner");
    owner.admit().expect("admission");
    let report = owner
        .dispatch_once(&parts.request)
        .expect("ack-loss recovery");
    drop(owner);

    assert_eq!(report.path, OwnerPath::AckLossRecovery);
    assert_eq!(report.outcome, ExternalOutcome::SendUncertain);
    assert_eq!(report.terminal_settlement, TerminalSettlement::UnknownDebt);
    assert_eq!(report.external_io_count, 0);
    assert_eq!(report.retry_count, 0);
    assert_eq!(parts.executor.invocation_count(), 0);
    assert_eq!(
        parts.ledger.state_of(parts.record.execution_id(), 1),
        Some(CoreState::Settled(ExternalOutcome::SendUncertain))
    );
    let evidence = evidence_for(&mut parts.evidence, parts.record.execution_id());
    assert_eq!(evidence.len(), 1);
    assert_eq!(evidence[0].observation, "send_uncertain");
}

#[test]
fn claim_ack_loss_after_commit_rereads_and_never_recreates_permit() {
    let mut parts = setup("claim-ack-present", ExternalOutcome::RespondedOk);
    parts
        .ledger
        .inject_claim_fault(CommitFault::AfterCommitBeforeAck);
    let mut owner = ReferenceOwner::new(
        parts.incarnation.clone(),
        parts.current_auth.clone(),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::default(),
    )
    .expect("owner");
    owner.admit().expect("admission");
    let report = owner
        .dispatch_once(&parts.request)
        .expect("claim ack recovery");
    drop(owner);

    assert_eq!(report.path, OwnerPath::AckLossRecovery);
    assert_eq!(report.outcome, ExternalOutcome::KnownNotSent);
    assert_eq!(report.external_io_count, 0);
    assert_eq!(parts.executor.invocation_count(), 0);
    assert!(!parts.ledger.durable_snapshot_contains_permit_material());
    assert_eq!(
        parts.ledger.state_of(parts.record.execution_id(), 1),
        Some(CoreState::Settled(ExternalOutcome::KnownNotSent))
    );
}

#[test]
fn claim_ack_loss_before_commit_reclaims_only_confirmed_absent_intent() {
    let mut parts = setup("claim-ack-absent", ExternalOutcome::RespondedOk);
    parts.ledger.inject_claim_fault(CommitFault::BeforeCommit);
    let mut owner = ReferenceOwner::new(
        parts.incarnation.clone(),
        parts.current_auth.clone(),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::default(),
    )
    .expect("owner");
    owner.admit().expect("admission");
    let report = owner
        .dispatch_once(&parts.request)
        .expect("dispatch after reread");
    drop(owner);

    assert_eq!(report.path, OwnerPath::NewDispatch);
    assert_eq!(report.outcome, ExternalOutcome::RespondedOk);
    assert_eq!(report.external_io_count, 1);
    assert_eq!(report.retry_count, 0);
    assert_eq!(parts.executor.invocation_count(), 1);
}

#[test]
fn insufficient_lease_revalidate_blocks_executor_and_settles_unknown_debt() {
    let mut parts = setup_with_lease("lease-insufficient", ExternalOutcome::RespondedOk, 119);
    let mut owner = ReferenceOwner::new(
        parts.incarnation.clone(),
        parts.current_auth.clone(),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::default(),
    )
    .expect("owner");
    owner.admit().expect("admission");
    let report = owner
        .dispatch_once(&parts.request)
        .expect("fail-closed dispatch");
    drop(owner);

    assert_eq!(report.outcome, ExternalOutcome::SendUncertain);
    assert_eq!(report.terminal_settlement, TerminalSettlement::UnknownDebt);
    assert_eq!(report.external_io_count, 0);
    assert_eq!(report.retry_count, 0);
    assert_eq!(parts.executor.invocation_count(), 0);
    assert_eq!(
        parts.ledger.state_of(parts.record.execution_id(), 1),
        Some(CoreState::Settled(ExternalOutcome::SendUncertain))
    );
}

#[test]
fn authorization_expiry_rejects_before_executor_without_consuming_lease_margin_twice() {
    let mut parts = setup_with_lease("authorization-expiry", ExternalOutcome::RespondedOk, 121);
    parts.clock.advance_ms(1);
    let mut owner = ReferenceOwner::new(
        parts.incarnation.clone(),
        parts.current_auth.clone(),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::default(),
    )
    .expect("owner");
    owner.admit().expect("admission");
    let report = owner
        .dispatch_once(&parts.request)
        .expect("expiry fail-closed dispatch");
    drop(owner);

    assert_eq!(report.outcome, ExternalOutcome::SendUncertain);
    assert_eq!(report.terminal_settlement, TerminalSettlement::UnknownDebt);
    assert_eq!(report.external_io_count, 0);
    assert_eq!(report.retry_count, 0);
    assert_eq!(parts.executor.invocation_count(), 0);
    let evidence = evidence_for(&mut parts.evidence, parts.record.execution_id());
    assert_eq!(evidence.len(), 1);
    assert_eq!(
        evidence[0].cleanup_status,
        "authorization_expiry_rejected_before_external_io"
    );
    assert!(evidence[0].manual_debt);
    assert_eq!(
        evidence[0].residual_debt.as_deref(),
        Some("authorization_expiry_rejected_before_external_io")
    );
}

#[test]
fn evidence_append_failure_is_fail_closed_and_recovery_does_not_reexecute() {
    let mut parts = setup("evidence-denied", ExternalOutcome::RespondedOk);
    parts.evidence.deny_next_writes(true);
    {
        let mut owner = ReferenceOwner::new(
            parts.incarnation.clone(),
            parts.current_auth.clone(),
            &mut parts.ledger,
            &mut parts.clock,
            &mut parts.idle_guard,
            &mut parts.evidence,
            &mut parts.executor,
            OwnerHarness::default(),
        )
        .expect("owner");
        owner.admit().expect("admission");
        let error = owner
            .dispatch_once(&parts.request)
            .expect_err("append must fail");
        assert!(matches!(
            error,
            OwnerError::Evidence(EvidenceError::AppendFailed)
        ));
    }
    assert_eq!(parts.executor.invocation_count(), 1);
    assert_eq!(
        parts.ledger.state_of(parts.record.execution_id(), 1),
        Some(CoreState::Dispatched)
    );

    parts.evidence.deny_next_writes(false);
    let mut recovered = ReferenceOwner::new(
        parts.incarnation.clone(),
        parts.current_auth.clone(),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::default(),
    )
    .expect("recovered owner");
    recovered.admit().expect("admission");
    let report = recovered
        .recover_execution(RecoveryRequest {
            execution_id: parts.record.execution_id(),
            attempt: 1,
            expected_wire_sha256: &sha256_hex(WIRE),
        })
        .expect("recovery");
    drop(recovered);

    assert_eq!(
        report.terminal_settlement,
        Some(TerminalSettlement::UnknownDebt)
    );
    assert_eq!(report.external_io_count, 0);
    assert_eq!(report.retry_count, 0);
    assert!(!report.permit_recovered);
    assert_eq!(parts.executor.invocation_count(), 1);
    assert_eq!(
        parts.ledger.state_of(parts.record.execution_id(), 1),
        Some(CoreState::Settled(ExternalOutcome::SendUncertain))
    );
}

#[test]
fn partial_append_makes_evidence_and_recovery_fail_closed() {
    let mut parts = setup("evidence-partial", ExternalOutcome::RespondedOk);
    parts.evidence.corrupt_next_append_partial();
    {
        let mut owner = ReferenceOwner::new(
            parts.incarnation.clone(),
            parts.current_auth.clone(),
            &mut parts.ledger,
            &mut parts.clock,
            &mut parts.idle_guard,
            &mut parts.evidence,
            &mut parts.executor,
            OwnerHarness::default(),
        )
        .expect("owner");
        owner.admit().expect("admission");
        let error = owner
            .dispatch_once(&parts.request)
            .expect_err("partial append must fail");
        assert!(matches!(
            error,
            OwnerError::Evidence(EvidenceError::PartialAppend)
        ));
    }
    assert_eq!(parts.executor.invocation_count(), 1);

    let mut recovered = ReferenceOwner::new(
        parts.incarnation.clone(),
        parts.current_auth.clone(),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::default(),
    )
    .expect("recovered owner");
    let error = recovered
        .admit()
        .expect_err("corrupt evidence must block admission");
    assert!(matches!(
        error,
        OwnerError::Evidence(EvidenceError::PartialAppend)
    ));
}

#[test]
fn crash_after_claim_restart_settles_not_sent_without_permit_or_io() {
    let mut parts = setup("crash-after-claim", ExternalOutcome::RespondedOk);
    {
        let mut owner = ReferenceOwner::new(
            parts.incarnation.clone(),
            parts.current_auth.clone(),
            &mut parts.ledger,
            &mut parts.clock,
            &mut parts.idle_guard,
            &mut parts.evidence,
            &mut parts.executor,
            OwnerHarness::with_crash_at(OwnerPoint::AfterClaimBeforeBoundary),
        )
        .expect("owner");
        owner.admit().expect("admission");
        let error = owner
            .dispatch_once(&parts.request)
            .expect_err("injected crash");
        assert_eq!(
            error,
            OwnerError::CrashInjected(OwnerPoint::AfterClaimBeforeBoundary)
        );
    }

    let mut recovered = ReferenceOwner::new(
        parts.incarnation.clone(),
        parts.current_auth.clone(),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::default(),
    )
    .expect("recovered owner");
    recovered.admit().expect("admission");
    let report = recovered
        .recover_execution(RecoveryRequest {
            execution_id: parts.record.execution_id(),
            attempt: 1,
            expected_wire_sha256: &sha256_hex(WIRE),
        })
        .expect("recovery");
    drop(recovered);

    assert_eq!(
        report.classification,
        RecoveryClassification::SettledKnownNotSent
    );
    assert_eq!(
        report.terminal_settlement,
        Some(TerminalSettlement::NotSent)
    );
    assert_eq!(report.external_io_count, 0);
    assert!(!report.permit_recovered);
    assert_eq!(parts.executor.invocation_count(), 0);
    assert_eq!(
        parts.ledger.state_of(parts.record.execution_id(), 1),
        Some(CoreState::Settled(ExternalOutcome::KnownNotSent))
    );
}

#[test]
fn crash_after_executor_before_evidence_recovers_unknown_debt_without_second_io() {
    let mut parts = setup("crash-after-io", ExternalOutcome::RespondedOk);
    {
        let mut owner = ReferenceOwner::new(
            parts.incarnation.clone(),
            parts.current_auth.clone(),
            &mut parts.ledger,
            &mut parts.clock,
            &mut parts.idle_guard,
            &mut parts.evidence,
            &mut parts.executor,
            OwnerHarness::with_crash_at(OwnerPoint::ExecutorAfterExternalIoBeforeEvidence),
        )
        .expect("owner");
        owner.admit().expect("admission");
        let error = owner
            .dispatch_once(&parts.request)
            .expect_err("injected crash");
        assert_eq!(
            error,
            OwnerError::CrashInjected(OwnerPoint::ExecutorAfterExternalIoBeforeEvidence)
        );
    }
    assert_eq!(parts.executor.invocation_count(), 1);

    let mut recovered = ReferenceOwner::new(
        parts.incarnation.clone(),
        parts.current_auth.clone(),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::default(),
    )
    .expect("recovered owner");
    recovered.admit().expect("admission");
    let report = recovered
        .recover_execution(RecoveryRequest {
            execution_id: parts.record.execution_id(),
            attempt: 1,
            expected_wire_sha256: &sha256_hex(WIRE),
        })
        .expect("recovery");
    drop(recovered);

    assert_eq!(
        report.terminal_settlement,
        Some(TerminalSettlement::UnknownDebt)
    );
    assert_eq!(report.external_io_count, 0);
    assert_eq!(report.retry_count, 0);
    assert!(!report.permit_recovered);
    assert_eq!(parts.executor.invocation_count(), 1);
    assert_eq!(
        parts.ledger.state_of(parts.record.execution_id(), 1),
        Some(CoreState::Settled(ExternalOutcome::SendUncertain))
    );
}

#[test]
fn non_correlated_positive_evidence_recovers_as_unknown_debt() {
    let mut parts = setup("evidence-wire-mismatch", ExternalOutcome::RespondedOk);
    {
        let mut owner = ReferenceOwner::new(
            parts.incarnation.clone(),
            parts.current_auth.clone(),
            &mut parts.ledger,
            &mut parts.clock,
            &mut parts.idle_guard,
            &mut parts.evidence,
            &mut parts.executor,
            OwnerHarness::with_crash_at(OwnerPoint::ExecutorAfterExternalIoBeforeEvidence),
        )
        .expect("owner");
        owner.admit().expect("admission");
        let _ = owner
            .dispatch_once(&parts.request)
            .expect_err("injected crash");
    }
    let boundary = parts
        .ledger
        .reread_boundary(parts.record.execution_id(), 1)
        .expect("reread boundary")
        .expect("boundary");
    let mismatched = EvidenceRecord {
        execution_id: parts.record.execution_id().to_owned(),
        attempt: 1,
        idempotency_key: parts.record.idempotency_key().to_owned(),
        original_fence: parts.record.original_fence().to_owned(),
        current_fence: parts.record.original_fence().to_owned(),
        ticket_digest: parts.record.ticket_digest_hex(),
        boundary_id: boundary.boundary_id,
        observation: "responded_ok".to_owned(),
        response_digest: None,
        wire_sha256: sha256_hex(b"wrong-wire"),
        monotonic_ms: 0,
        ledger_time_lower_bound_ms: None,
        ledger_time_upper_bound_ms: 0,
        exit_code: None,
        signal: None,
        timed_out: Some(false),
        stderr_truncated: Some(false),
        cleanup_status: "fixture_mismatch".to_owned(),
        manual_debt: false,
        residual_debt: None,
        artifact_digest: parts.record.artifact_ref().artifact_digest().to_owned(),
        runtime_digest: parts.record.artifact_ref().runtime_digest().to_owned(),
    };
    parts.evidence.append(&mismatched).expect("append fixture");

    let mut recovered = ReferenceOwner::new(
        parts.incarnation.clone(),
        parts.current_auth.clone(),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::default(),
    )
    .expect("recovered owner");
    recovered.admit().expect("admission");
    let report = recovered
        .recover_execution(RecoveryRequest {
            execution_id: parts.record.execution_id(),
            attempt: 1,
            expected_wire_sha256: &sha256_hex(WIRE),
        })
        .expect("recovery");
    drop(recovered);

    assert_eq!(
        report.terminal_settlement,
        Some(TerminalSettlement::UnknownDebt)
    );
    assert_eq!(report.retry_count, 0);
    assert_eq!(parts.executor.invocation_count(), 1);
    assert_eq!(
        parts.ledger.state_of(parts.record.execution_id(), 1),
        Some(CoreState::Settled(ExternalOutcome::SendUncertain))
    );
}

#[test]
fn wire_mismatch_uncertain_settlement_replays_reconstructed_response_fact() {
    let mut parts = setup("wire-mismatch-recovery", ExternalOutcome::RespondedOk);
    parts.executor = FakeExecutor::new(ExternalOutcome::RespondedOk, b"wrong-wire".to_vec())
        .with_response_digest("wrong-wire-response-digest");
    {
        let mut owner = ReferenceOwner::new(
            parts.incarnation.clone(),
            parts.current_auth.clone(),
            &mut parts.ledger,
            &mut parts.clock,
            &mut parts.idle_guard,
            &mut parts.evidence,
            &mut parts.executor,
            OwnerHarness::default(),
        )
        .expect("owner");
        owner.admit().expect("admission");
        let report = owner
            .dispatch_once(&parts.request)
            .expect("mismatch dispatch");
        assert_eq!(report.outcome, ExternalOutcome::SendUncertain);
    }
    let evidence = evidence_for(&mut parts.evidence, parts.record.execution_id());
    assert_eq!(evidence.len(), 1);
    assert_eq!(
        evidence[0].response_digest.as_deref(),
        Some("wrong-wire-response-digest")
    );

    let mut recovered = ReferenceOwner::new(
        parts.incarnation.clone(),
        parts.current_auth.clone(),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::default(),
    )
    .expect("recovered owner");
    recovered.admit().expect("admission");
    let report = recovered
        .recover_execution(RecoveryRequest {
            execution_id: parts.record.execution_id(),
            attempt: 1,
            expected_wire_sha256: &sha256_hex(WIRE),
        })
        .expect("settled mismatch recovery");
    drop(recovered);

    let receipt = report.settle.as_ref().expect("settle replay");
    assert_eq!(
        receipt.outcome_digest,
        OutcomeRecord::with_facts(
            ExternalOutcome::SendUncertain,
            Some("wrong-wire-response-digest".to_owned()),
            true,
            true,
        )
        .digest_hex()
    );
    assert_eq!(parts.executor.invocation_count(), 1);
}

#[test]
fn crash_before_settle_reuses_existing_evidence_and_never_reexecutes() {
    let mut parts = setup("crash-before-settle", ExternalOutcome::RespondedOk);
    parts.executor = FakeExecutor::new(ExternalOutcome::RespondedOk, WIRE.to_vec())
        .with_response_digest("test-response-digest");
    {
        let mut owner = ReferenceOwner::new(
            parts.incarnation.clone(),
            parts.current_auth.clone(),
            &mut parts.ledger,
            &mut parts.clock,
            &mut parts.idle_guard,
            &mut parts.evidence,
            &mut parts.executor,
            OwnerHarness::with_crash_at(OwnerPoint::LedgerReceipt),
        )
        .expect("owner");
        owner.admit().expect("admission");
        let error = owner
            .dispatch_once(&parts.request)
            .expect_err("injected crash");
        assert_eq!(error, OwnerError::CrashInjected(OwnerPoint::LedgerReceipt));
    }
    assert_eq!(parts.executor.invocation_count(), 1);
    assert_eq!(
        evidence_for(&mut parts.evidence, parts.record.execution_id()).len(),
        1
    );

    let mut recovered = ReferenceOwner::new(
        parts.incarnation.clone(),
        parts.current_auth.clone(),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::default(),
    )
    .expect("recovered owner");
    recovered.admit().expect("admission");
    let report = recovered
        .recover_execution(RecoveryRequest {
            execution_id: parts.record.execution_id(),
            attempt: 1,
            expected_wire_sha256: &sha256_hex(WIRE),
        })
        .expect("recovery");
    drop(recovered);

    assert_eq!(
        report.classification,
        RecoveryClassification::SettledOutcome(ExternalOutcome::RespondedOk)
    );
    assert_eq!(
        report.terminal_settlement,
        Some(TerminalSettlement::RespondedOk)
    );
    let receipt = report.settle.as_ref().expect("settle receipt");
    assert_eq!(
        receipt.outcome_digest,
        OutcomeRecord::with_facts(
            ExternalOutcome::RespondedOk,
            Some("test-response-digest".to_owned()),
            false,
            false,
        )
        .digest_hex()
    );
    let evidence = evidence_for(&mut parts.evidence, parts.record.execution_id());
    assert_eq!(evidence.len(), 1);
    assert_eq!(
        evidence[0].response_digest.as_deref(),
        Some("test-response-digest")
    );
    assert!(!evidence[0].manual_debt);
    assert_eq!(evidence[0].residual_debt, None);
    assert_eq!(report.external_io_count, 0);
    assert_eq!(report.retry_count, 0);
    assert!(!report.permit_recovered);
    assert_eq!(parts.executor.invocation_count(), 1);
    assert_eq!(
        evidence_for(&mut parts.evidence, parts.record.execution_id()).len(),
        1
    );
    assert_eq!(
        parts.ledger.state_of(parts.record.execution_id(), 1),
        Some(CoreState::Settled(ExternalOutcome::RespondedOk))
    );
}

#[test]
fn settle_ack_loss_replays_original_receipt_without_external_retry() {
    let mut parts = setup("settle-ack", ExternalOutcome::RespondedError);
    parts
        .ledger
        .inject_settle_fault(CommitFault::AfterCommitBeforeAck);
    let mut owner = ReferenceOwner::new(
        parts.incarnation.clone(),
        parts.current_auth.clone(),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::default(),
    )
    .expect("owner");
    owner.admit().expect("admission");
    let report = owner
        .dispatch_once(&parts.request)
        .expect("settle replay recovery");
    drop(owner);

    assert_eq!(report.outcome, ExternalOutcome::RespondedError);
    assert_eq!(
        report.terminal_settlement,
        TerminalSettlement::RespondedError
    );
    assert_eq!(report.external_io_count, 1);
    assert_eq!(report.retry_count, 0);
    assert_eq!(parts.executor.invocation_count(), 1);
    assert!(report.settle.is_some());
    assert_eq!(
        parts.ledger.state_of(parts.record.execution_id(), 1),
        Some(CoreState::Settled(ExternalOutcome::RespondedError))
    );
}

#[test]
fn second_dispatch_same_attempt_is_blocked_before_second_executor_io() {
    let mut parts = setup("second-dispatch", ExternalOutcome::RespondedOk);
    let mut owner = ReferenceOwner::new(
        parts.incarnation.clone(),
        parts.current_auth.clone(),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::default(),
    )
    .expect("owner");
    owner.admit().expect("admission");
    owner.dispatch_once(&parts.request).expect("first dispatch");
    let error = owner
        .dispatch_once(&parts.request)
        .expect_err("same-owner repeat must be blocked");
    assert_eq!(error, OwnerError::SecondExternalIoBlocked);
    drop(owner);
    assert_eq!(parts.executor.invocation_count(), 1);

    let mut restarted = ReferenceOwner::new(
        parts.incarnation.clone(),
        parts.current_auth.clone(),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::default(),
    )
    .expect("restarted owner");
    restarted.admit().expect("admission");
    let error = restarted
        .dispatch_once(&parts.request)
        .expect_err("restart redispatch must require recovery");
    assert_eq!(error, OwnerError::RecoveryRequired);
    drop(restarted);
    assert_eq!(parts.executor.invocation_count(), 1);
}

#[test]
fn successor_reconcile_original_never_redispatches_original_attempt() {
    let mut parts = setup("successor-reconcile", ExternalOutcome::RespondedOk);
    {
        let mut owner = ReferenceOwner::new(
            parts.incarnation.clone(),
            parts.current_auth.clone(),
            &mut parts.ledger,
            &mut parts.clock,
            &mut parts.idle_guard,
            &mut parts.evidence,
            &mut parts.executor,
            OwnerHarness::with_crash_at(OwnerPoint::ExecutorAfterExternalIoBeforeEvidence),
        )
        .expect("owner");
        owner.admit().expect("admission");
        let _ = owner
            .dispatch_once(&parts.request)
            .expect_err("injected crash");
    }
    assert_eq!(parts.executor.invocation_count(), 1);

    parts
        .ledger
        .record_termination_evidence("fence-a", "terminated-a");
    parts.ledger.advance_time_ms(120);
    let successor_incarnation = owner_incarnation("owner-b", "fence-b", 120, 120);
    parts
        .ledger
        .activate_successor(successor_incarnation.clone(), 120, false, true)
        .expect("successor activation");
    let successor_auth = auth("owner-b", "fence-b", 1_000);

    let mut successor = ReferenceOwner::new(
        successor_incarnation,
        successor_auth,
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::default(),
    )
    .expect("successor owner");
    successor.admit().expect("successor admission");
    let report = successor
        .recover_execution(RecoveryRequest {
            execution_id: parts.record.execution_id(),
            attempt: 1,
            expected_wire_sha256: &sha256_hex(WIRE),
        })
        .expect("successor reconcile");
    drop(successor);

    assert!(matches!(
        report.classification,
        RecoveryClassification::ReconcileDebt(_)
    ));
    assert_eq!(
        report.terminal_settlement,
        Some(TerminalSettlement::UnknownDebt)
    );
    assert_successor_settled(&parts, &report, ExternalOutcome::SendUncertain);
    assert_eq!(parts.executor.invocation_count(), 1);
    let boundary = parts
        .ledger
        .reread_boundary(parts.record.execution_id(), 1)
        .expect("reread boundary")
        .expect("boundary");
    assert_eq!(boundary.boundary_id, "boundary-1");
    let evidence = evidence_for(&mut parts.evidence, parts.record.execution_id());
    assert_eq!(evidence.len(), 1);
    assert_eq!(evidence[0].original_fence, "fence-a");
    assert_eq!(evidence[0].current_fence, "fence-b");
}

#[test]
fn successor_uncertain_evidence_settles_unknown_debt_without_redispatch() {
    let mut parts = setup(
        "successor-uncertain-evidence",
        ExternalOutcome::SendUncertain,
    );
    crash_during_dispatch(&mut parts, OwnerPoint::LedgerReceipt);
    assert_eq!(parts.executor.invocation_count(), 1);
    assert_eq!(
        evidence_for(&mut parts.evidence, parts.record.execution_id()).len(),
        1
    );

    let report = recover_as_successor(&mut parts);
    assert!(matches!(
        report.classification,
        RecoveryClassification::ReconcileDebt(_)
    ));
    assert_successor_settled(&parts, &report, ExternalOutcome::SendUncertain);
    assert_eq!(parts.executor.invocation_count(), 1);
}

#[test]
fn successor_late_response_before_settle_adopts_and_settles_without_redispatch() {
    let mut parts = setup("successor-late-before-settle", ExternalOutcome::RespondedOk);
    crash_during_dispatch(&mut parts, OwnerPoint::LedgerReceipt);
    assert_eq!(parts.executor.invocation_count(), 1);

    let report = recover_as_successor(&mut parts);
    assert_eq!(
        report.classification,
        RecoveryClassification::ReconcileAdopted
    );
    assert_successor_settled(&parts, &report, ExternalOutcome::RespondedOk);
    assert_eq!(parts.executor.invocation_count(), 1);
}

#[test]
fn successor_positive_evidence_with_debt_reconciles_debt_and_binds_facts() {
    let mut parts = setup("successor-positive-debt", ExternalOutcome::RespondedOk);
    crash_during_dispatch(
        &mut parts,
        OwnerPoint::ExecutorAfterExternalIoBeforeEvidence,
    );
    assert_eq!(parts.executor.invocation_count(), 1);
    let boundary = parts
        .ledger
        .reread_boundary(parts.record.execution_id(), 1)
        .expect("reread boundary")
        .expect("boundary");
    let mut debt_evidence = correlated_evidence(&parts, &boundary, "responded_ok");
    debt_evidence.manual_debt = true;
    debt_evidence.residual_debt = Some("test_residual_debt".to_owned());
    parts
        .evidence
        .append(&debt_evidence)
        .expect("append debt evidence");

    let report = recover_as_successor(&mut parts);
    assert!(matches!(
        report.classification,
        RecoveryClassification::ReconcileDebt(_)
    ));
    assert_successor_settled(&parts, &report, ExternalOutcome::RespondedOk);
    let receipt = report.settle.as_ref().expect("settle receipt");
    assert_eq!(
        receipt.outcome_digest,
        OutcomeRecord::with_facts(ExternalOutcome::RespondedOk, None, true, true).digest_hex()
    );
    assert_eq!(parts.executor.invocation_count(), 1);
}

#[test]
fn successor_conflicting_response_facts_downgrade_to_uncertain_debt() {
    let mut parts = setup("successor-conflicting-facts", ExternalOutcome::RespondedOk);
    parts.executor = FakeExecutor::new(ExternalOutcome::RespondedOk, WIRE.to_vec())
        .with_response_digest("first-response-digest");
    crash_during_dispatch(&mut parts, OwnerPoint::LedgerReceipt);
    assert_eq!(parts.executor.invocation_count(), 1);
    let boundary = parts
        .ledger
        .reread_boundary(parts.record.execution_id(), 1)
        .expect("reread boundary")
        .expect("boundary");
    let conflicting = correlated_evidence(&parts, &boundary, "responded_ok");
    parts
        .evidence
        .append(&conflicting)
        .expect("append conflicting evidence");

    let report = recover_as_successor(&mut parts);
    assert!(matches!(
        report.classification,
        RecoveryClassification::ReconcileDebt(_)
    ));
    assert_successor_settled(&parts, &report, ExternalOutcome::SendUncertain);
    let receipt = report.settle.as_ref().expect("settle receipt");
    assert_eq!(
        receipt.outcome_digest,
        OutcomeRecord::with_facts(ExternalOutcome::SendUncertain, None, true, true).digest_hex()
    );
    assert_eq!(parts.executor.invocation_count(), 1);
}

#[test]
fn successor_late_response_after_settle_is_annotation_only_without_redispatch() {
    let mut parts = setup(
        "successor-late-after-settle",
        ExternalOutcome::SendUncertain,
    );
    {
        let mut owner = ReferenceOwner::new(
            parts.incarnation.clone(),
            parts.current_auth.clone(),
            &mut parts.ledger,
            &mut parts.clock,
            &mut parts.idle_guard,
            &mut parts.evidence,
            &mut parts.executor,
            OwnerHarness::default(),
        )
        .expect("owner");
        owner.admit().expect("admission");
        owner
            .dispatch_once(&parts.request)
            .expect("original uncertain dispatch");
    }
    assert_eq!(parts.executor.invocation_count(), 1);
    assert_eq!(
        parts.ledger.state_of(parts.record.execution_id(), 1),
        Some(CoreState::Settled(ExternalOutcome::SendUncertain))
    );
    let boundary = parts
        .ledger
        .reread_boundary(parts.record.execution_id(), 1)
        .expect("reread boundary")
        .expect("boundary");
    let late = correlated_evidence(&parts, &boundary, "responded_ok");
    parts.evidence.append(&late).expect("append late evidence");

    let report = recover_as_successor(&mut parts);
    assert_successor_settled(&parts, &report, ExternalOutcome::SendUncertain);
    assert!(
        parts
            .ledger
            .annotations(parts.record.execution_id(), 1)
            .iter()
            .any(|annotation| annotation == "late_evidence_annotation_only")
    );
    assert_eq!(parts.executor.invocation_count(), 1);
}

#[test]
fn successor_no_committed_boundary_settles_known_not_sent_without_io() {
    let mut parts = setup(
        "successor-no-committed-boundary",
        ExternalOutcome::RespondedOk,
    );
    crash_during_dispatch(&mut parts, OwnerPoint::AfterClaimBeforeBoundary);
    assert_eq!(parts.executor.invocation_count(), 0);
    assert_eq!(
        parts.ledger.state_of(parts.record.execution_id(), 1),
        Some(CoreState::Claimed)
    );

    let report = recover_as_successor(&mut parts);
    assert_eq!(
        report.classification,
        RecoveryClassification::ReconcileAdopted
    );
    assert_successor_settled(&parts, &report, ExternalOutcome::KnownNotSent);
    assert_eq!(parts.executor.invocation_count(), 0);
    assert!(!parts.ledger.durable_snapshot_contains_permit_material());
}

#[test]
fn early_successor_activation_is_rejected_and_records_debt() {
    let mut parts = setup("early-successor", ExternalOutcome::RespondedOk);
    parts
        .ledger
        .record_termination_evidence("fence-a", "terminated-a");
    let successor = owner_incarnation("owner-b", "fence-b", 10, 10);
    assert_eq!(
        parts
            .ledger
            .activate_successor(successor.clone(), 10, false, true),
        Err("admit_after_not_elapsed")
    );
    assert!(
        parts
            .ledger
            .debt()
            .iter()
            .any(|entry| entry == "admit_after_not_elapsed")
    );
    assert_eq!(
        parts.ledger.active_incarnation().expect("active").fence,
        "fence-a"
    );

    let mut successor_owner = ReferenceOwner::new(
        successor,
        auth("owner-b", "fence-b", 1_000),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::default(),
    )
    .expect("successor owner construction");
    assert_eq!(
        successor_owner
            .admit()
            .expect_err("inactive successor must not be admitted"),
        OwnerError::AdmissionRejected("incarnation_not_active")
    );
}

#[test]
fn a_to_b_to_c_ordered_takeover_waits_each_generation() {
    let mut parts = setup("abc-takeover", ExternalOutcome::RespondedOk);
    // Create a fence-A authorization expiry at t+100 by claiming an intent.
    let permit = parts.ledger.claim(&parts.record, &parts.current_auth);
    assert!(matches!(permit, v25_core::ports::ClaimResult::Claimed(_)));
    parts
        .ledger
        .record_termination_evidence("fence-a", "terminated-a");
    parts.ledger.advance_time_ms(120);
    let b_incarnation = owner_incarnation("owner-b", "fence-b", 120, 120);
    parts
        .ledger
        .activate_successor(b_incarnation, 120, false, true)
        .expect("B activation after A quarantine");

    let b_auth = auth("owner-b", "fence-b", 1_000);
    let b_record = record_for("abc-b-claim", "owner-b", "fence-b");
    let b_permit = parts.ledger.claim(&b_record, &b_auth);
    assert!(matches!(b_permit, v25_core::ports::ClaimResult::Claimed(_)));

    parts
        .ledger
        .record_termination_evidence("fence-b", "terminated-b");
    parts.ledger.advance_time_ms(110);
    let early_c = owner_incarnation("owner-c", "fence-c", 230, 230);
    assert_eq!(
        parts.ledger.activate_successor(early_c, 230, false, true),
        Err("admit_after_not_elapsed")
    );
    parts.ledger.advance_time_ms(10);
    let c_incarnation = owner_incarnation("owner-c", "fence-c", 240, 240);
    parts
        .ledger
        .activate_successor(c_incarnation, 240, false, true)
        .expect("C activation after B quarantine");
    assert_eq!(
        parts.ledger.active_incarnation().expect("active").fence,
        "fence-c"
    );
}

#[test]
fn missing_authorization_expiry_blocks_successor_even_after_cleanup_time() {
    let mut parts = setup("missing-auth-expiry", ExternalOutcome::RespondedOk);
    parts.ledger.omit_next_authorization_expiry();
    let permit = parts.ledger.claim(&parts.record, &parts.current_auth);
    assert!(matches!(permit, v25_core::ports::ClaimResult::Claimed(_)));
    parts
        .ledger
        .record_termination_evidence("fence-a", "terminated-a");
    parts.ledger.advance_time_ms(1_000);

    let successor = owner_incarnation("owner-b", "fence-b", 1_000, 1_000);
    assert_eq!(
        parts
            .ledger
            .activate_successor(successor, 1_000, false, true),
        Err("authorization_expiry_missing")
    );
    assert!(
        parts
            .ledger
            .debt()
            .iter()
            .any(|entry| entry == "authorization_expiry_missing")
    );
    assert_eq!(
        parts.ledger.active_incarnation().expect("active").fence,
        "fence-a"
    );
}

#[test]
fn ledger_visibility_failure_blocks_admission() {
    let mut parts = setup("ledger-invisible", ExternalOutcome::RespondedOk);
    parts.ledger.set_visibility_ok(false);
    let mut owner = ReferenceOwner::new(
        parts.incarnation.clone(),
        parts.current_auth.clone(),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::default(),
    )
    .expect("owner");
    assert_eq!(
        owner
            .admit()
            .expect_err("visibility failure must fail closed"),
        OwnerError::LedgerVisibilityFailure
    );
}

#[test]
fn unreadable_evidence_blocks_admission() {
    let mut parts = setup("evidence-unreadable", ExternalOutcome::RespondedOk);
    parts.evidence.set_unreadable(true);
    let mut owner = ReferenceOwner::new(
        parts.incarnation.clone(),
        parts.current_auth.clone(),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::default(),
    )
    .expect("owner");
    assert!(matches!(
        owner
            .admit()
            .expect_err("unreadable evidence must fail closed"),
        OwnerError::Evidence(EvidenceError::ReadFailed)
    ));
}

#[test]
fn executor_uncertain_outcome_is_unknown_debt_with_zero_retry() {
    let mut parts = setup("executor-uncertain", ExternalOutcome::SendUncertain);
    let mut owner = ReferenceOwner::new(
        parts.incarnation.clone(),
        parts.current_auth.clone(),
        &mut parts.ledger,
        &mut parts.clock,
        &mut parts.idle_guard,
        &mut parts.evidence,
        &mut parts.executor,
        OwnerHarness::default(),
    )
    .expect("owner");
    owner.admit().expect("admission");
    let report = owner
        .dispatch_once(&parts.request)
        .expect("uncertain dispatch");
    drop(owner);

    assert_eq!(report.outcome, ExternalOutcome::SendUncertain);
    assert_eq!(report.terminal_settlement, TerminalSettlement::UnknownDebt);
    assert_eq!(report.external_io_count, 1);
    assert_eq!(report.retry_count, 0);
    assert_eq!(parts.executor.invocation_count(), 1);
}
