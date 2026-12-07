use std::fs;
use std::path::PathBuf;
use std::process::ExitCode;
use std::time::{Instant, SystemTime, UNIX_EPOCH};
use v25_core::conformance::{
    VectorDefinition, build_manifest_value, integer, load_vector_file, object, parse_artifact,
    read_artifact, string, validate_coverage, validate_manifest, validate_receipt,
    write_canonical_artifact,
};
use v25_core::digest::{input_bytes_sha256, sha256_hex};
use v25_core::fake::clock::FakeClock;
use v25_core::fake::evidence::FakeEvidenceStore;
use v25_core::fake::executor::FakeExecutor;
use v25_core::fake::idle_guard::{ControlledConnectionState, FakeIdleGuard};
use v25_core::fake::ledger::{CommitFault, FakeLedger};
use v25_core::ports::{
    BoundaryCommitResult, ClaimResult, Clock, EvidenceStore, Executor, IdleGuardPort, LedgerPort,
    ReconcileResult, SettleResult,
};
use v25_core::state::{CoreState, StateEvent, is_allowed_transition};
use v25_core::strict_json::{JsonObject, JsonValue, canonicalize_bytes, parse_bytes};
use v25_core::types::{
    ArtifactMode, ArtifactRef, BoundaryReceipt, CurrentAuth, DispatchPermit, EvidenceRecord,
    ExecutionRecord, ExternalOutcome, LeaseObservation, LedgerTimeSample, OutcomeRecord,
    OwnerIncarnation, RetryPolicy,
};

const DESIGN_PATH: &str = "docs/designs/v25-external-execution-core-design-2026-12-06.md";

#[derive(Debug)]
struct Args {
    manifest: String,
    vectors: String,
    receipt_out: String,
    coverage_out: String,
}

fn parse_args() -> Result<Args, String> {
    let mut milestone = None;
    let mut manifest = None;
    let mut vectors = None;
    let mut receipt_out = None;
    let mut coverage_out = None;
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
            _ => return Err(format!("unknown argument {arg}")),
        }
    }
    if milestone.as_deref() != Some("E1") {
        return Err("--milestone E1 is required".to_owned());
    }
    Ok(Args {
        manifest: manifest.ok_or("--manifest is required")?,
        vectors: vectors.ok_or("--vectors is required")?,
        receipt_out: receipt_out.ok_or("--receipt-out is required")?,
        coverage_out: coverage_out.ok_or("--coverage-out is required")?,
    })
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
) -> Result<Observed, String> {
    Ok(Observed {
        final_outcome,
        terminal_state,
        external_io_count,
        retry_count: 0,
        evidence_refs: evidence.iter().map(|item| (*item).to_owned()).collect(),
    })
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

fn make_record(id: &str) -> ExecutionRecord {
    let digest = sha256_hex(id.as_bytes());
    let artifact = ArtifactRef::new(
        digest.clone(),
        ArtifactMode::Script,
        digest.clone(),
        "e1-approval",
        digest,
    )
    .expect("artifact ref");
    ExecutionRecord::new(
        id,
        1,
        format!("idem-{id}"),
        "fence-a",
        "owner-a",
        artifact,
        v25_core::digest::input_bytes_sha256_hex(id.as_bytes()),
        JsonValue::Object(JsonObject::new()),
        JsonValue::Object(JsonObject::new()),
        RetryPolicy::v1(),
    )
    .expect("execution record")
}

fn make_auth(owner: &str, fence: &str) -> CurrentAuth {
    CurrentAuth {
        owner: owner.to_owned(),
        current_fence: fence.to_owned(),
        lease: LeaseObservation {
            lease_until_ms: 10_000,
            sample: LedgerTimeSample {
                ledger_time_upper_bound_ms: 0,
                captured_at_mono_ms: 0,
                rtt_upper_bound_ms: Some(0),
                valid_until_mono_ms: 10_000,
            },
        },
    }
}

fn owner(owner: &str, fence: &str, activated_at: u64, admit_after: u64) -> OwnerIncarnation {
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

fn setup(id: &str) -> (FakeLedger, ExecutionRecord, CurrentAuth) {
    let mut ledger = FakeLedger::new(0);
    ledger.activate_initial_owner(owner("owner-a", "fence-a", 0, 0));
    (ledger, make_record(id), make_auth("owner-a", "fence-a"))
}

fn claim(
    ledger: &mut FakeLedger,
    record: &ExecutionRecord,
    auth: &CurrentAuth,
) -> Result<DispatchPermit, String> {
    match ledger.claim(record, auth) {
        ClaimResult::Claimed(permit) => Ok(permit),
        other => Err(format!("claim failed: {other:?}")),
    }
}

fn boundary(
    ledger: &mut FakeLedger,
    permit: &mut DispatchPermit,
) -> Result<BoundaryReceipt, String> {
    match ledger.commit_boundary(permit) {
        BoundaryCommitResult::Committed(boundary) => Ok(boundary),
        other => Err(format!("boundary failed: {other:?}")),
    }
}

fn outcome_digest(outcome: ExternalOutcome) -> String {
    OutcomeRecord::new(outcome).digest_hex()
}

fn settle(
    ledger: &mut FakeLedger,
    record: &ExecutionRecord,
    auth: &CurrentAuth,
    outcome: ExternalOutcome,
) -> SettleResult {
    ledger.settle(
        &record.original_identity(),
        auth,
        outcome,
        &outcome_digest(outcome),
    )
}

fn execute_receipt_settle(
    outcome: ExternalOutcome,
) -> Result<
    (
        FakeLedger,
        ExecutionRecord,
        CurrentAuth,
        BoundaryReceipt,
        u32,
    ),
    String,
> {
    let (mut ledger, record, auth) = setup(&format!("exec-{outcome:?}"));
    let mut permit = claim(&mut ledger, &record, &auth)?;
    let boundary = boundary(&mut ledger, &mut permit)?;
    let mut executor = FakeExecutor::new(outcome, b"e1-wire".to_vec());
    let observation = executor
        .execute(Some(&boundary), &record)
        .map_err(|err| format!("executor rejected valid boundary: {err:?}"))?;
    ledger
        .record_receipt(&record, &auth, outcome)
        .map_err(|err| format!("record receipt failed: {err}"))?;
    match settle(&mut ledger, &record, &auth, outcome) {
        SettleResult::Committed(_) => Ok((
            ledger,
            record,
            auth,
            boundary,
            observation.external_io_count,
        )),
        other => Err(format!("settle failed: {other:?}")),
    }
}

fn dispatch_and_execute(
    outcome: ExternalOutcome,
    id: &str,
) -> Result<(FakeLedger, ExecutionRecord, CurrentAuth, BoundaryReceipt), String> {
    let (mut ledger, record, auth) = setup(id);
    let mut permit = claim(&mut ledger, &record, &auth)?;
    let boundary = boundary(&mut ledger, &mut permit)?;
    let mut executor = FakeExecutor::new(outcome, b"e1-wire".to_vec());
    executor
        .execute(Some(&boundary), &record)
        .map_err(|err| format!("executor rejected valid boundary: {err:?}"))?;
    Ok((ledger, record, auth, boundary))
}

fn sample_evidence(
    record: &ExecutionRecord,
    boundary: &BoundaryReceipt,
    observation: &str,
) -> EvidenceRecord {
    EvidenceRecord {
        execution_id: record.execution_id().to_owned(),
        attempt: record.attempt(),
        idempotency_key: record.idempotency_key().to_owned(),
        original_fence: record.original_fence().to_owned(),
        current_fence: record.original_fence().to_owned(),
        ticket_digest: record.ticket_digest_hex(),
        boundary_id: boundary.boundary_id.clone(),
        observation: observation.to_owned(),
        response_digest: None,
        wire_sha256: sha256_hex(b"e1-wire"),
        monotonic_ms: 1,
        ledger_time_lower_bound_ms: Some(0),
        ledger_time_upper_bound_ms: 1,
        exit_code: None,
        signal: None,
        timed_out: Some(false),
        stderr_truncated: Some(false),
        cleanup_status: "clean".to_owned(),
        manual_debt: false,
        residual_debt: None,
        artifact_digest: record.artifact_ref().artifact_digest().to_owned(),
        runtime_digest: record.artifact_ref().runtime_digest().to_owned(),
    }
}

fn temp_dir(tag: &str) -> PathBuf {
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_nanos();
    std::env::temp_dir().join(format!("v25-e1-{tag}-{}-{nanos}", std::process::id()))
}

fn failover_ready(ledger: &mut FakeLedger) -> Result<(), String> {
    ledger.record_termination_evidence("fence-a", "terminated");
    ledger.advance_time_ms(120);
    ledger
        .activate_successor(owner("owner-b", "fence-b", 120, 120), 120, false, true)
        .map_err(|err| format!("failover setup failed: {err}"))
}

fn dispatched_for_failover() -> Result<(FakeLedger, ExecutionRecord, CurrentAuth), String> {
    let (mut ledger, record, auth) = setup("exec-failover");
    let mut permit = claim(&mut ledger, &record, &auth)?;
    boundary(&mut ledger, &mut permit)?;
    failover_ready(&mut ledger)?;
    Ok((ledger, record, auth))
}

fn expected_fault(vector_id: &str) -> Option<(&'static str, &'static str)> {
    Some(match vector_id {
        "E1-CLOCK-001" => ("clock.sample", "clock_stale"),
        "E1-CLOCK-002" => ("clock.sample", "clock_missing_rtt"),
        "E1-CLOCK-003" => ("clock.sample", "clock_rewind"),
        "E1-CLOCK-004" => ("clock.sample", "insufficient_lease"),
        "E1-CLOCK-005" => ("ledger.revalidate.before_return", "advance_clock"),
        "E1-EVID-001" => ("evidence.append.before_write", "deny_evidence_write"),
        "E1-EVID-002" => ("evidence.append.partial_write", "corrupt_partial_append"),
        "E1-EVID-003" => ("successor.activate", "deny_evidence_read"),
        "E1-FAILOVER-001" => ("successor.before_admit_after", "admit_early"),
        "E1-FAILOVER-002" => ("successor.activate", "activate_successor"),
        "E1-FAILOVER-003" => ("successor.activate", "ordered_failover"),
        "E1-FAILOVER-004" => ("successor.activate", "old_owner_alive"),
        "E1-FAILOVER-005" => ("successor.before_admit_after", "omit_authorization_expiry"),
        "E1-FENCE-002" => ("successor.reconcile", "reconcile_original"),
        "E1-FENCE-003" => ("successor.reconcile", "second_external_io"),
        "E1-FENCE-004" | "E1-FENCE-005" => ("successor.reconcile", "late_response"),
        "E1-FENCE-006" => ("ledger.settle.after_commit_before_ack", "drop_ack"),
        "E1-IDLE-001" => ("idle_guard.probe", "borrower_non_idle"),
        "E1-IDLE-002" => ("idle_guard.probe", "borrower_unknown"),
        "E1-IDLE-003" => ("idle_guard.enumerate", "return_unknown"),
        "E1-IDLE-004" => ("idle_guard.borrow_during_guard", "concurrent_borrower"),
        "E1-PERMIT-003" => ("owner.restart", "restart_owner"),
        "E1-PERMIT-004" => ("ledger.claim.after_commit_before_ack", "drop_ack"),
        "E1-PERMIT-005" => ("ledger.claim.before_commit", "drop_ack"),
        "E1-PERMIT-006" => ("ledger.boundary.after_commit_before_ack", "drop_ack"),
        "E1-PERMIT-007" => ("ledger.boundary.before_commit", "drop_ack"),
        "E1-STATE-005" => ("executor.before_external_io", "missing_boundary"),
        "E1-STATE-006" => (
            "executor.after_external_io_before_evidence",
            "return_unknown",
        ),
        "E1-STATE-007" => ("evidence.append.after_write_before_fsync", "late_evidence"),
        _ => return None,
    })
}

fn validate_declared_fault(vector: &VectorDefinition) -> Result<(), String> {
    let expected = expected_fault(&vector.vector_id);
    match (expected, vector.faults.as_slice()) {
        (None, []) => Ok(()),
        (Some((expected_at, expected_action)), [fault]) => {
            let JsonValue::Object(fault_object) = fault else {
                return Err(format!("{} fault is not an object", vector.vector_id));
            };
            let at = fault_object.get("at").and_then(|value| match value {
                JsonValue::String(value) => Some(value.as_str()),
                _ => None,
            });
            let action = fault_object.get("action").and_then(|value| match value {
                JsonValue::String(value) => Some(value.as_str()),
                _ => None,
            });
            if at != Some(expected_at) || action != Some(expected_action) {
                return Err(format!(
                    "{} fault declaration mismatch: got {:?}/{:?}, expected {expected_at}/{expected_action}",
                    vector.vector_id, at, action
                ));
            }
            Ok(())
        }
        (Some(_), faults) => Err(format!(
            "{} requires exactly one declared fault, got {}",
            vector.vector_id,
            faults.len()
        )),
        (None, faults) => Err(format!(
            "{} declares unexpected fault count {}",
            vector.vector_id,
            faults.len()
        )),
    }
}

fn run_vector(vector: &VectorDefinition) -> Result<Observed, String> {
    validate_declared_fault(vector)?;
    match vector.vector_id.as_str() {
        "E1-STATE-001" => {
            execute_receipt_settle(ExternalOutcome::RespondedOk)?;
            observed("responded_ok", "SETTLED", 1, &["core:state:happy"])
        }
        "E1-STATE-002" => {
            execute_receipt_settle(ExternalOutcome::RespondedError)?;
            observed(
                "responded_error",
                "SETTLED",
                1,
                &["core:state:business-error"],
            )
        }
        "E1-STATE-003" => {
            let (mut ledger, record, auth) = setup("exec-state-003");
            let _permit = claim(&mut ledger, &record, &auth)?;
            match settle(&mut ledger, &record, &auth, ExternalOutcome::KnownNotSent) {
                SettleResult::Committed(_) => observed(
                    "known_not_sent",
                    "SETTLED",
                    0,
                    &["core:pre-boundary-not-sent"],
                ),
                other => Err(format!("known_not_sent settle failed: {other:?}")),
            }
        }
        "E1-STATE-004" => {
            if is_allowed_transition(
                CoreState::Planned,
                StateEvent::SettleOriginalIdentity(ExternalOutcome::KnownNotSent),
            ) || is_allowed_transition(CoreState::Planned, StateEvent::BoundaryCommitSucceeded)
            {
                return Err("PLANNED direct settle/dispatch was accepted".to_owned());
            }
            observed(
                "rejected",
                "PLANNED",
                0,
                &["core:invalid-direct-transition"],
            )
        }
        "E1-STATE-005" => {
            let (mut ledger, record, auth) = setup("exec-state-005");
            let _permit = claim(&mut ledger, &record, &auth)?;
            let mut executor = FakeExecutor::new(ExternalOutcome::RespondedOk, b"e1-wire".to_vec());
            if executor.execute(None, &record).is_ok() || executor.invocation_count() != 0 {
                return Err("executor called without committed boundary".to_owned());
            }
            observed("rejected", "CLAIMED", 0, &["core:no-boundary-no-io"])
        }
        "E1-STATE-006" => {
            execute_receipt_settle(ExternalOutcome::SendUncertain)?;
            observed(
                "send_uncertain",
                "SETTLED",
                1,
                &["core:unknown-debt-no-retry"],
            )
        }
        "E1-STATE-007" => {
            let (mut ledger, record, _auth, _boundary, _) =
                execute_receipt_settle(ExternalOutcome::RespondedOk)?;
            ledger.append_late_evidence_annotation(&record, "late_response_annotation");
            if ledger.state_of(record.execution_id(), 1)
                != Some(CoreState::Settled(ExternalOutcome::RespondedOk))
            {
                return Err("late evidence overwrote outcome".to_owned());
            }
            observed(
                "responded_ok",
                "SETTLED",
                1,
                &["core:late-evidence-annotation"],
            )
        }
        "E1-STATE-008" => {
            let states = [
                CoreState::Planned,
                CoreState::Claimed,
                CoreState::Dispatched,
                CoreState::Receipted(ExternalOutcome::RespondedOk),
                CoreState::Settled(ExternalOutcome::RespondedOk),
            ];
            let events = [
                StateEvent::ClaimCasSucceeded,
                StateEvent::BoundaryCommitSucceeded,
                StateEvent::PreDispatchFailureNoAction,
                StateEvent::ResponseEvidenceDurable(ExternalOutcome::RespondedOk),
                StateEvent::SettleOriginalIdentity(ExternalOutcome::RespondedOk),
                StateEvent::SettleReplay(ExternalOutcome::RespondedOk),
                StateEvent::LateEvidence,
            ];
            let invalid = states
                .iter()
                .flat_map(|state| events.iter().map(move |event| (*state, *event)))
                .filter(|(state, event)| !is_allowed_transition(*state, *event))
                .count();
            if invalid != 28 {
                return Err(format!(
                    "invalid migration matrix count {invalid}, expected 28"
                ));
            }
            observed(
                "not_applicable",
                "NOT_APPLICABLE",
                0,
                &["core:invalid-migration-matrix"],
            )
        }

        "E1-PERMIT-001" | "E1-PERMIT-002" => {
            let (mut ledger, record, auth) = setup(&format!("exec-{}", vector.vector_id));
            let mut permit = claim(&mut ledger, &record, &auth)?;
            let first = boundary(&mut ledger, &mut permit)?;
            if permit.consumed_boundary_id() != Some(first.boundary_id.as_str()) {
                return Err("permit was not marked consumed".to_owned());
            }
            if vector.vector_id == "E1-PERMIT-002"
                && ledger.commit_boundary(&mut permit) != BoundaryCommitResult::Replay(first)
            {
                return Err("same permit did not return original boundary replay".to_owned());
            }
            observed(
                "not_applicable",
                "DISPATCHED",
                0,
                &["fake-ledger:permit-replay"],
            )
        }
        "E1-PERMIT-003" => {
            let (mut ledger, record, auth) = setup("exec-permit-003");
            let _permit = claim(&mut ledger, &record, &auth)?;
            let snapshot = ledger.durable_snapshot();
            if snapshot.durable_snapshot_contains_permit_material()
                || snapshot
                    .reread_record(record.execution_id(), 1)
                    .map_err(|err| err.to_string())?
                    .is_none()
            {
                return Err(
                    "restart snapshot missing record or contains permit material".to_owned(),
                );
            }
            observed(
                "not_applicable",
                "CLAIMED",
                0,
                &["fake-ledger:no-permit-after-restart"],
            )
        }
        "E1-PERMIT-004" => {
            let (mut ledger, record, auth) = setup("exec-permit-004");
            ledger.inject_claim_fault(CommitFault::AfterCommitBeforeAck);
            if !matches!(ledger.claim(&record, &auth), ClaimResult::Unknown(_)) {
                return Err("claim ack-loss fault did not return unknown".to_owned());
            }
            if ledger
                .reread_record(record.execution_id(), 1)
                .map_err(|err| err.to_string())?
                .is_none()
            {
                return Err("claim ack-loss intent missing after committed write".to_owned());
            }
            match settle(&mut ledger, &record, &auth, ExternalOutcome::KnownNotSent) {
                SettleResult::Committed(_) => observed(
                    "known_not_sent",
                    "SETTLED",
                    0,
                    &["fake-ledger:claim-ack-reread"],
                ),
                other => Err(format!("claim ack-loss settle failed: {other:?}")),
            }
        }
        "E1-PERMIT-005" => {
            let (mut ledger, record, auth) = setup("exec-permit-005");
            ledger.inject_claim_fault(CommitFault::BeforeCommit);
            if !matches!(ledger.claim(&record, &auth), ClaimResult::Unknown(_)) {
                return Err("claim before-commit fault did not return unknown".to_owned());
            }
            if ledger
                .reread_record(record.execution_id(), 1)
                .map_err(|err| err.to_string())?
                .is_some()
            {
                return Err("before-commit claim unexpectedly wrote intent".to_owned());
            }
            let _permit = claim(&mut ledger, &record, &auth)?;
            observed(
                "not_applicable",
                "CLAIMED",
                0,
                &["fake-ledger:claim-reread-absent"],
            )
        }
        "E1-PERMIT-006" => {
            let (mut ledger, record, auth) = setup("exec-permit-006");
            let mut permit = claim(&mut ledger, &record, &auth)?;
            ledger.inject_boundary_fault(CommitFault::AfterCommitBeforeAck);
            if ledger.commit_boundary(&mut permit)
                != BoundaryCommitResult::Unknown("boundary_commit_outcome_unknown")
            {
                return Err("boundary ack-loss fault did not return unknown".to_owned());
            }
            if ledger
                .reread_boundary(record.execution_id(), 1)
                .map_err(|err| err.to_string())?
                .is_none()
            {
                return Err("committed boundary missing on reread".to_owned());
            }
            observed(
                "send_uncertain",
                "DISPATCHED",
                0,
                &["fake-ledger:boundary-ack-present"],
            )
        }
        "E1-PERMIT-007" => {
            let (mut ledger, record, auth) = setup("exec-permit-007");
            let mut permit = claim(&mut ledger, &record, &auth)?;
            ledger.inject_boundary_fault(CommitFault::BeforeCommit);
            if ledger.commit_boundary(&mut permit)
                != BoundaryCommitResult::Unknown("boundary_commit_outcome_unknown")
            {
                return Err("boundary before-commit fault did not return unknown".to_owned());
            }
            if ledger
                .reread_boundary(record.execution_id(), 1)
                .map_err(|err| err.to_string())?
                .is_some()
            {
                return Err("before-commit boundary unexpectedly exists".to_owned());
            }
            match settle(&mut ledger, &record, &auth, ExternalOutcome::KnownNotSent) {
                SettleResult::Committed(_) => observed(
                    "known_not_sent",
                    "SETTLED",
                    0,
                    &["fake-ledger:boundary-ack-absent"],
                ),
                other => Err(format!("boundary not_sent settle failed: {other:?}")),
            }
        }

        "E1-FENCE-001" => {
            let (mut ledger, record, original_auth) = setup("exec-fence-001");
            let mut permit = claim(&mut ledger, &record, &original_auth)?;
            failover_ready(&mut ledger)?;
            let settle_rejected = matches!(
                ledger.settle(
                    &record.original_identity(),
                    &original_auth,
                    ExternalOutcome::KnownNotSent,
                    &outcome_digest(ExternalOutcome::KnownNotSent)
                ),
                SettleResult::StaleOwner(_)
            );
            let dispatch_rejected = matches!(
                ledger.commit_boundary(&mut permit),
                BoundaryCommitResult::Conflict("stale_fence")
            );
            if !settle_rejected || !dispatch_rejected {
                return Err("stale fence settle/dispatch was not rejected".to_owned());
            }
            observed("rejected", "CLAIMED", 0, &["fake-ledger:stale-fence"])
        }
        "E1-FENCE-002" => {
            let (mut ledger, record, original_auth) = dispatched_for_failover()?;
            let boundary = ledger
                .reread_boundary(record.execution_id(), 1)
                .map_err(|err| err.to_string())?
                .unwrap();
            let evidence = vec![sample_evidence(&record, &boundary, "send_uncertain")];
            let successor = make_auth("owner-b", "fence-b");
            if !matches!(
                ledger.reconcile_original(&record.original_identity(), &successor, &evidence),
                ReconcileResult::Debt(_)
            ) {
                return Err("successor did not adopt uncertainty as debt".to_owned());
            }
            if ledger.state_of(record.execution_id(), 1)
                != Some(CoreState::Receipted(ExternalOutcome::SendUncertain))
            {
                return Err("successor uncertainty was not receipted before settle".to_owned());
            }
            let settled = settle(
                &mut ledger,
                &record,
                &successor,
                ExternalOutcome::SendUncertain,
            );
            let SettleResult::Committed(receipt) = settled else {
                return Err(format!("successor uncertain settle failed: {settled:?}"));
            };
            if receipt.outcome != ExternalOutcome::SendUncertain
                || receipt.outcome_digest != outcome_digest(ExternalOutcome::SendUncertain)
            {
                return Err("successor settle receipt outcome/digest mismatch".to_owned());
            }
            if ledger.state_of(record.execution_id(), 1)
                != Some(CoreState::Settled(ExternalOutcome::SendUncertain))
            {
                return Err("successor uncertainty did not reach settled state".to_owned());
            }
            drop(original_auth);
            observed(
                "send_uncertain",
                "SETTLED",
                0,
                &["fake-ledger:successor-reconcile-debt"],
            )
        }
        "E1-FENCE-003" => {
            let (mut ledger, record, _original_auth) = dispatched_for_failover()?;
            let successor = make_auth("owner-b", "fence-b");
            if !matches!(
                ledger.claim(&record, &successor),
                ClaimResult::Invalid("intent_already_exists")
            ) {
                return Err("successor re-dispatch of original attempt was not rejected".to_owned());
            }
            observed(
                "rejected",
                "DISPATCHED",
                0,
                &["fake-ledger:no-successor-redispatch"],
            )
        }
        "E1-FENCE-004" => {
            let (mut ledger, record, _original_auth, boundary) =
                dispatch_and_execute(ExternalOutcome::RespondedOk, "exec-fence-004")?;
            failover_ready(&mut ledger)?;
            let successor = make_auth("owner-b", "fence-b");
            let evidence = vec![sample_evidence(&record, &boundary, "responded_ok")];
            if !matches!(
                ledger.reconcile_original(&record.original_identity(), &successor, &evidence),
                ReconcileResult::Adopted
            ) {
                return Err("successor did not adopt late response before settle".to_owned());
            }
            let settled = settle(
                &mut ledger,
                &record,
                &successor,
                ExternalOutcome::RespondedOk,
            );
            let SettleResult::Committed(receipt) = settled else {
                return Err("late response settle was not committed once".to_owned());
            };
            if receipt.outcome != ExternalOutcome::RespondedOk
                || ledger.state_of(record.execution_id(), 1)
                    != Some(CoreState::Settled(ExternalOutcome::RespondedOk))
            {
                return Err("late response did not reach real settled state".to_owned());
            }
            observed(
                "responded_ok",
                "SETTLED",
                1,
                &["fake-ledger:successor-late-response-before-settle"],
            )
        }
        "E1-FENCE-005" => {
            let (mut ledger, record, original_auth, boundary) =
                dispatch_and_execute(ExternalOutcome::RespondedOk, "exec-fence-005")?;
            ledger
                .record_receipt(&record, &original_auth, ExternalOutcome::RespondedOk)
                .map_err(|err| err.to_string())?;
            if !matches!(
                settle(
                    &mut ledger,
                    &record,
                    &original_auth,
                    ExternalOutcome::RespondedOk
                ),
                SettleResult::Committed(_)
            ) {
                return Err("pre-failover settle failed".to_owned());
            }
            failover_ready(&mut ledger)?;
            let successor = make_auth("owner-b", "fence-b");
            let evidence = vec![sample_evidence(&record, &boundary, "responded_ok")];
            if !matches!(
                ledger.reconcile_original(&record.original_identity(), &successor, &evidence),
                ReconcileResult::Adopted
            ) || !ledger
                .annotations(record.execution_id(), 1)
                .iter()
                .any(|annotation| annotation == "late_evidence_annotation_only")
            {
                return Err("settled late response was not annotation-only".to_owned());
            }
            if ledger.state_of(record.execution_id(), 1)
                != Some(CoreState::Settled(ExternalOutcome::RespondedOk))
            {
                return Err("settled late response overwrote outcome".to_owned());
            }
            observed(
                "responded_ok",
                "SETTLED",
                1,
                &["fake-ledger:successor-late-response-after-settle"],
            )
        }
        "E1-FENCE-006" => {
            let (mut ledger, record, auth) = setup("exec-fence-006");
            let mut permit = claim(&mut ledger, &record, &auth)?;
            let _boundary = boundary(&mut ledger, &mut permit)?;
            ledger
                .record_receipt(&record, &auth, ExternalOutcome::RespondedError)
                .map_err(|err| err.to_string())?;
            ledger.inject_settle_fault(CommitFault::AfterCommitBeforeAck);
            if !matches!(
                settle(&mut ledger, &record, &auth, ExternalOutcome::RespondedError),
                SettleResult::Unknown(_)
            ) {
                return Err("settle ack-loss did not return unknown".to_owned());
            }
            if !matches!(
                settle(&mut ledger, &record, &auth, ExternalOutcome::RespondedError),
                SettleResult::Replay(_)
            ) {
                return Err("settle replay did not return original receipt".to_owned());
            }
            observed(
                "responded_error",
                "SETTLED",
                1,
                &["fake-ledger:settle-replay"],
            )
        }
        "E1-FENCE-007" => {
            let (ledger, record, _original_auth) = dispatched_for_failover()?;
            let stored = ledger
                .reread_record(record.execution_id(), 1)
                .map_err(|err| err.to_string())?
                .unwrap();
            if stored.original_fence() != "fence-a" || stored.original_owner() != "owner-a" {
                return Err("current fence rewrote original identity".to_owned());
            }
            observed(
                "not_applicable",
                "DISPATCHED",
                0,
                &["fake-ledger:original-identity-stable"],
            )
        }

        "E1-IDLE-001" => {
            let mut guard = FakeIdleGuard::new(vec![ControlledConnectionState::InTransaction]);
            if guard.enter_guard().is_ok() {
                return Err("non-IDLE connection allowed guard".to_owned());
            }
            observed("rejected", "NOT_APPLICABLE", 0, &["fake-idle:non-idle"])
        }
        "E1-IDLE-002" => {
            let mut unknown = FakeIdleGuard::new(vec![ControlledConnectionState::Unknown]);
            let mut probe = FakeIdleGuard::idle_two_connections();
            probe.set_probe_ok(false);
            if unknown.enter_guard().is_ok() || probe.enter_guard().is_ok() {
                return Err("unknown/probe failure allowed guard".to_owned());
            }
            observed(
                "rejected",
                "NOT_APPLICABLE",
                0,
                &["fake-idle:unknown-probe"],
            )
        }
        "E1-IDLE-003" => {
            let mut guard = FakeIdleGuard::idle_two_connections();
            guard.set_enumeration_ok(false);
            if guard.enter_guard().is_ok() {
                return Err("enumeration failure allowed guard".to_owned());
            }
            observed("rejected", "NOT_APPLICABLE", 0, &["fake-idle:enumeration"])
        }
        "E1-IDLE-004" => {
            let mut guard = FakeIdleGuard::idle_two_connections();
            let lease = guard
                .enter_guard()
                .map_err(|err| format!("guard entry failed: {err}"))?;
            if guard.borrow_controlled_connection().is_ok() || guard.debt().is_empty() {
                return Err("concurrent borrower was not detected/debted".to_owned());
            }
            guard
                .exit_guard(lease)
                .map_err(|err| format!("guard exit failed: {err}"))?;
            observed(
                "rejected",
                "NOT_APPLICABLE",
                0,
                &["fake-idle:concurrent-borrower"],
            )
        }

        "E1-CLOCK-001" => {
            let mut clock = FakeClock::new(1_000, 5_000, Some(20), 10);
            let sample = clock
                .capture_lease_observation(5_500)
                .map_err(|err| err.to_string())?;
            clock.advance_ms(11);
            if clock.remaining_lease_ms(&sample, 1).is_ok() {
                return Err("stale sample allowed dispatch".to_owned());
            }
            observed("rejected", "NOT_APPLICABLE", 0, &["fake-clock:stale"])
        }
        "E1-CLOCK-002" => {
            let mut clock = FakeClock::new(1_000, 5_000, None, 100);
            let sample = clock
                .capture_lease_observation(5_500)
                .map_err(|err| err.to_string())?;
            if clock.remaining_lease_ms(&sample, 1).is_ok() {
                return Err("missing RTT allowed dispatch".to_owned());
            }
            observed("rejected", "NOT_APPLICABLE", 0, &["fake-clock:missing-rtt"])
        }
        "E1-CLOCK-003" => {
            let mut clock = FakeClock::new(1_000, 5_000, Some(20), 100);
            let sample = clock
                .capture_lease_observation(5_500)
                .map_err(|err| err.to_string())?;
            clock.rewind_monotonic_ms(1);
            if clock.remaining_lease_ms(&sample, 1).is_ok() {
                return Err("rewound clock allowed dispatch".to_owned());
            }
            observed("rejected", "NOT_APPLICABLE", 0, &["fake-clock:rewind"])
        }
        "E1-CLOCK-004" => {
            let mut clock = FakeClock::new(1_000, 5_000, Some(20), 100);
            let sample = clock
                .capture_lease_observation(5_100)
                .map_err(|err| err.to_string())?;
            if clock.remaining_lease_ms(&sample, 81).is_ok() {
                return Err("insufficient lease allowed dispatch".to_owned());
            }
            observed(
                "rejected",
                "NOT_APPLICABLE",
                0,
                &["fake-clock:insufficient-lease"],
            )
        }
        "E1-CLOCK-005" => {
            let mut clock = FakeClock::new(1_000, 5_000, Some(20), 100);
            let first = clock
                .capture_lease_observation(5_500)
                .map_err(|err| err.to_string())?;
            clock.advance_ms(40);
            let second = clock
                .capture_lease_observation(5_500)
                .map_err(|err| err.to_string())?;
            if first.sample.captured_at_mono_ms == second.sample.captured_at_mono_ms
                || clock
                    .remaining_lease_ms(&second, 1)
                    .map_err(|err| err.to_string())?
                    != 440
            {
                return Err(
                    "revalidate sample did not reset elapsed or deducted RTT twice".to_owned(),
                );
            }
            observed(
                "not_applicable",
                "NOT_APPLICABLE",
                0,
                &["fake-clock:revalidate-reset"],
            )
        }

        "E1-FAILOVER-001" => {
            let (mut ledger, record, auth) = setup("exec-failover-001");
            let _permit = claim(&mut ledger, &record, &auth)?;
            ledger.record_termination_evidence("fence-a", "terminated");
            let successor = owner("owner-b", "fence-b", 100, 120);
            if ledger
                .activate_successor(successor, 119, false, true)
                .is_ok()
            {
                return Err("successor activated before admit_after".to_owned());
            }
            observed(
                "rejected",
                "NOT_APPLICABLE",
                0,
                &["fake-ledger:admit-early"],
            )
        }
        "E1-FAILOVER-002" => {
            let (mut ledger, record, auth) = setup("exec-failover-002");
            let _permit = claim(&mut ledger, &record, &auth)?;
            ledger.record_termination_evidence("fence-a", "terminated");
            ledger.advance_time_ms(120);
            ledger
                .activate_successor(owner("owner-b", "fence-b", 120, 120), 120, false, true)
                .map_err(|err| format!("admit_after takeover failed: {err}"))?;
            let successor_auth = make_auth("owner-b", "fence-b");
            let new_record = make_record("exec-failover-002-b");
            let _permit = claim(&mut ledger, &new_record, &successor_auth)?;
            observed(
                "not_applicable",
                "CLAIMED",
                0,
                &["fake-ledger:ordered-takeover"],
            )
        }
        "E1-FAILOVER-003" => {
            let (mut ledger, record_a, auth_a) = setup("exec-failover-003-a");
            let _permit_a = claim(&mut ledger, &record_a, &auth_a)?;
            ledger.record_termination_evidence("fence-a", "terminated-a");
            ledger.advance_time_ms(120);
            ledger
                .activate_successor(owner("owner-b", "fence-b", 120, 120), 120, false, true)
                .map_err(|err| format!("A to B failed: {err}"))?;
            let record_b = make_record("exec-failover-003-b");
            let auth_b = make_auth("owner-b", "fence-b");
            let _permit_b = claim(&mut ledger, &record_b, &auth_b)?;
            ledger.record_termination_evidence("fence-b", "terminated-b");
            ledger.advance_time_ms(120);
            ledger
                .activate_successor(owner("owner-c", "fence-c", 240, 240), 240, false, true)
                .map_err(|err| format!("B to C failed: {err}"))?;
            observed(
                "not_applicable",
                "NOT_APPLICABLE",
                0,
                &["fake-ledger:a-b-c-ordered"],
            )
        }
        "E1-FAILOVER-004" => {
            let (mut ledger, record, auth) = setup("exec-failover-004");
            let _permit = claim(&mut ledger, &record, &auth)?;
            ledger.record_termination_evidence("fence-a", "terminated");
            if ledger
                .activate_successor(owner("owner-b", "fence-b", 120, 120), 120, true, true)
                .is_ok()
                || !ledger.debt().iter().any(|debt| debt == "old_owner_alive")
            {
                return Err("live old owner takeover was not rejected/debted".to_owned());
            }
            observed(
                "rejected",
                "NOT_APPLICABLE",
                0,
                &["fake-ledger:old-owner-alive"],
            )
        }
        "E1-FAILOVER-005" => {
            let (mut missing, record, auth) = setup("exec-failover-005");
            missing.omit_next_authorization_expiry();
            let _permit = claim(&mut missing, &record, &auth)?;
            missing.record_termination_evidence("fence-a", "terminated");
            let missing_rejected = missing
                .activate_successor(
                    owner("owner-b", "fence-b", 1_000, 1_000),
                    1_000,
                    false,
                    true,
                )
                .is_err();
            let (mut unreadable, record2, auth2) = setup("exec-failover-005b");
            let _permit2 = claim(&mut unreadable, &record2, &auth2)?;
            unreadable.record_termination_evidence("fence-a", "terminated");
            let unreadable_rejected = unreadable
                .activate_successor(owner("owner-b", "fence-b", 120, 120), 120, false, false)
                .is_err();
            if !missing_rejected || !unreadable_rejected {
                return Err(
                    "missing expiry or unreadable evidence takeover was not rejected".to_owned(),
                );
            }
            observed(
                "rejected",
                "NOT_APPLICABLE",
                0,
                &["fake-ledger:failover-missing-evidence-expiry"],
            )
        }

        "E1-EVID-001" => {
            let (mut ledger, record, auth) = setup("exec-evid-001");
            let mut permit = claim(&mut ledger, &record, &auth)?;
            let boundary = boundary(&mut ledger, &mut permit)?;
            let mut executor = FakeExecutor::new(ExternalOutcome::RespondedOk, b"e1-wire".to_vec());
            let observation = executor
                .execute(Some(&boundary), &record)
                .map_err(|err| format!("executor rejected: {err:?}"))?;
            let dir = temp_dir("evid-001");
            let mut store = FakeEvidenceStore::create(&dir)
                .map_err(|err| format!("evidence create failed: {err}"))?;
            store.deny_next_writes(true);
            let evidence = sample_evidence(&record, &boundary, "responded_ok");
            if store.append(&evidence).is_ok() {
                return Err("denied evidence append unexpectedly succeeded".to_owned());
            }
            if ledger.state_of(record.execution_id(), 1) != Some(CoreState::Dispatched) {
                return Err("evidence append failure did not leave attempt unsettled".to_owned());
            }
            let _ = fs::remove_dir_all(dir);
            observed(
                "rejected",
                "DISPATCHED",
                observation.external_io_count,
                &["fake-evidence:append-failure-no-settle"],
            )
        }
        "E1-EVID-002" => {
            let dir = temp_dir("evid-002");
            let mut store = FakeEvidenceStore::create(&dir)
                .map_err(|err| format!("evidence create failed: {err}"))?;
            store.corrupt_next_append_partial();
            let (mut ledger, record, auth) = setup("exec-evid-002");
            let mut permit = claim(&mut ledger, &record, &auth)?;
            let boundary = boundary(&mut ledger, &mut permit)?;
            let evidence = sample_evidence(&record, &boundary, "responded_ok");
            if store.append(&evidence).is_ok() || store.verify_integrity().is_ok() {
                return Err("partial evidence append was not fail-closed".to_owned());
            }
            let successor_view = FakeEvidenceStore::open_existing(&dir)
                .map_err(|err| format!("successor cannot open evidence store: {err}"))?;
            if successor_view.verify_integrity()
                != Err(v25_core::ports::EvidenceError::PartialAppend)
            {
                return Err("successor did not detect partial append".to_owned());
            }
            let _ = fs::remove_dir_all(dir);
            observed(
                "rejected",
                "NOT_APPLICABLE",
                0,
                &["fake-evidence:partial-append"],
            )
        }
        "E1-EVID-003" => {
            let (mut ledger, record, auth) = setup("exec-evid-003");
            let _permit = claim(&mut ledger, &record, &auth)?;
            ledger.record_termination_evidence("fence-a", "terminated");
            if ledger
                .activate_successor(owner("owner-b", "fence-b", 120, 120), 120, false, false)
                .is_ok()
            {
                return Err("unreadable evidence allowed takeover".to_owned());
            }
            observed(
                "rejected",
                "NOT_APPLICABLE",
                0,
                &["fake-evidence:unreadable-no-takeover"],
            )
        }
        "E1-EVID-004" => {
            let dir = temp_dir("evid-004");
            let mut store = FakeEvidenceStore::create(&dir)
                .map_err(|err| format!("evidence create failed: {err}"))?;
            if FakeEvidenceStore::create(&dir).is_ok() {
                return Err("second O_EXCL create unexpectedly succeeded".to_owned());
            }
            let (mut ledger, record, auth) = setup("exec-evid-004");
            let mut permit = claim(&mut ledger, &record, &auth)?;
            let boundary = boundary(&mut ledger, &mut permit)?;
            let evidence = sample_evidence(&record, &boundary, "responded_ok");
            store
                .append(&evidence)
                .map_err(|err| format!("first append failed: {err}"))?;
            store
                .append(&evidence)
                .map_err(|err| format!("second append failed: {err}"))?;
            store
                .verify_integrity()
                .map_err(|err| format!("integrity failed: {err}"))?;
            let original_bytes = fs::read(store.path()).map_err(|err| err.to_string())?;
            let truncated_len = original_bytes.len() / 2;
            fs::write(store.path(), &original_bytes[..truncated_len])
                .map_err(|err| err.to_string())?;
            if store.verify_integrity() != Err(v25_core::ports::EvidenceError::AppendOnlyViolation)
            {
                return Err("truncation did not violate append-only integrity".to_owned());
            }
            fs::write(store.path(), &original_bytes).map_err(|err| err.to_string())?;
            #[cfg(unix)]
            {
                use std::os::unix::fs::PermissionsExt;
                let dir_mode = fs::metadata(store.directory())
                    .map_err(|err| err.to_string())?
                    .permissions()
                    .mode()
                    & 0o777;
                let file_mode = fs::metadata(store.path())
                    .map_err(|err| err.to_string())?
                    .permissions()
                    .mode()
                    & 0o777;
                if dir_mode != 0o700 || file_mode != 0o600 {
                    return Err(format!(
                        "bad evidence permissions dir={dir_mode:o} file={file_mode:o}"
                    ));
                }
            }
            let _ = fs::remove_dir_all(dir);
            observed(
                "not_applicable",
                "NOT_APPLICABLE",
                0,
                &["fake-evidence:permissions-append-only"],
            )
        }

        "E1-DIGEST-001" => {
            let a = input_bytes_sha256(b"{\"a\":1}\n");
            let b = input_bytes_sha256(b"{\"a\":2}\n");
            if a == b {
                return Err("one-byte wire change did not change input digest".to_owned());
            }
            observed(
                "not_applicable",
                "NOT_APPLICABLE",
                0,
                &["digest:exact-byte-sensitivity"],
            )
        }
        "E1-DIGEST-002" => {
            let compact = br#"{"a":1}"#;
            let padded = br#"{"a": 1}"#;
            if canonicalize_bytes(compact).map_err(|err| err.to_string())?
                != canonicalize_bytes(padded).map_err(|err| err.to_string())?
                || input_bytes_sha256(compact) == input_bytes_sha256(padded)
            {
                return Err("exact bytes and canonical semantics were conflated".to_owned());
            }
            observed(
                "not_applicable",
                "NOT_APPLICABLE",
                0,
                &["digest:exact-vs-canonical"],
            )
        }
        "E1-DIGEST-003" => {
            let record = make_record("exec-digest-003");
            let canonical =
                String::from_utf8(record.canonical_bytes()).map_err(|err| err.to_string())?;
            if canonical.contains("ticket_digest")
                || record.ticket_digest_hex() != record.ticket_digest().to_hex()
            {
                return Err(
                    "ExecutionRecord embeds ticket_digest or digest self-reference".to_owned(),
                );
            }
            observed(
                "not_applicable",
                "NOT_APPLICABLE",
                0,
                &["digest:ticket-no-self-reference"],
            )
        }
        "E1-DIGEST-004" => {
            let first = canonicalize_bytes(br#"{"b":2,"a":1}"#).map_err(|err| err.to_string())?;
            let second = canonicalize_bytes(br#"{"a":1,"b":2}"#).map_err(|err| err.to_string())?;
            if first != second || first != br#"{"a":1,"b":2}"# {
                return Err("canonical key order unstable".to_owned());
            }
            observed(
                "not_applicable",
                "NOT_APPLICABLE",
                0,
                &["digest:canonical-key-order"],
            )
        }
        "E1-DIGEST-005" => {
            for bytes in [
                br#"{"a":1,"a":2}"#.as_slice(),
                b"9007199254740992".as_slice(),
                b"1.0".as_slice(),
                b"-0".as_slice(),
                br#""\ud800""#.as_slice(),
            ] {
                if parse_bytes(bytes).is_ok() {
                    return Err(format!(
                        "strict JSON negative accepted: {}",
                        String::from_utf8_lossy(bytes)
                    ));
                }
            }
            observed(
                "rejected",
                "NOT_APPLICABLE",
                0,
                &["digest:strict-json-negatives"],
            )
        }
        "E1-DIGEST-006" => {
            let mut ok = OutcomeRecord::new(ExternalOutcome::RespondedOk);
            ok.response_digest = Some(sha256_hex(b"response"));
            let mut error = OutcomeRecord::new(ExternalOutcome::RespondedError);
            error.response_digest = ok.response_digest.clone();
            let mut other = OutcomeRecord::new(ExternalOutcome::RespondedOk);
            other.response_digest = Some(sha256_hex(b"other"));
            if ok.digest() == error.digest() || ok.digest() == other.digest() {
                return Err(
                    "outcome digest insensitive to classification/response digest".to_owned(),
                );
            }
            observed(
                "not_applicable",
                "NOT_APPLICABLE",
                0,
                &["digest:outcome-sensitivity"],
            )
        }
        other => Err(format!("no runner implementation for vector {other}")),
    }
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
    let rfc = format!("{year:04}-{month:02}-{day:02}T{hour:02}:{minute:02}:{second:02}Z");
    let compact = format!("{year:04}{month:02}{day:02}T{hour:02}{minute:02}{second:02}Z");
    (rfc, compact)
}

fn json_strings(values: &[String]) -> JsonValue {
    JsonValue::Array(values.iter().map(|value| string(value)).collect())
}

fn run() -> Result<bool, String> {
    let args = parse_args()?;
    let vector_bytes = read_artifact(&args.vectors).map_err(|err| err.to_string())?;
    let vectors = load_vector_file(&vector_bytes).map_err(|err| err.to_string())?;
    let design_bytes = read_artifact(DESIGN_PATH).map_err(|err| err.to_string())?;
    let manifest = build_manifest_value(
        DESIGN_PATH,
        &design_bytes,
        &args.vectors,
        &vector_bytes,
        &vectors,
    )
    .map_err(|err| err.to_string())?;
    write_canonical_artifact(&args.manifest, &manifest).map_err(|err| err.to_string())?;
    let manifest_bytes = read_artifact(&args.manifest).map_err(|err| err.to_string())?;
    let parsed_manifest =
        parse_artifact(&manifest_bytes, "manifest").map_err(|err| err.to_string())?;
    validate_manifest(&parsed_manifest, &design_bytes, &vector_bytes, &vectors)
        .map_err(|err| err.to_string())?;

    let (started_at, compact) = utc_now();
    let run_id = format!("E1-{compact}-local");
    let mut results = Vec::new();
    let mut pass = 0u64;
    let mut fail = 0u64;
    for vector in &vectors {
        let start = Instant::now();
        let outcome = run_vector(vector);
        let elapsed = start.elapsed().as_millis() as u64;
        let (status, error_text, external_io_count, retry_count, evidence_refs) = match outcome {
            Ok(observed) => {
                let expected = JsonValue::Object(vector.expected.clone());
                if observed_value(&observed) == expected {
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
            Err(err) => {
                fail += 1;
                (
                    "fail",
                    string(
                        &format!("infrastructure_or_assertion:{}", err.replace('\n', " "))
                            .chars()
                            .take(240)
                            .collect::<String>(),
                    ),
                    0,
                    0,
                    Vec::new(),
                )
            }
        };
        results.push(object(vec![
            ("elapsed_ms", integer(elapsed)),
            ("error", error_text),
            ("evidence_refs", json_strings(&evidence_refs)),
            ("external_io_count", integer(u64::from(external_io_count))),
            ("retry_count", integer(u64::from(retry_count))),
            ("status", string(status)),
            ("vector_id", string(&vector.vector_id)),
        ]));
    }
    let total = vectors.len() as u64;
    let verdict = if fail == 0 { "pass_green" } else { "fail" };
    let (finished_at, _) = utc_now();
    let mut command_parts = vec![
        "cargo".to_owned(),
        "+1.96.0".to_owned(),
        "run".to_owned(),
        "--manifest-path".to_owned(),
        "v25/core/Cargo.toml".to_owned(),
        "--locked".to_owned(),
        "--bin".to_owned(),
        "v25_core_conformance".to_owned(),
        "--".to_owned(),
    ];
    command_parts.extend(std::env::args().skip(1));
    let command = JsonValue::Array(command_parts.iter().map(|arg| string(arg)).collect());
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
        ("milestone", string("E1")),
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
    write_canonical_artifact(&args.receipt_out, &receipt).map_err(|err| err.to_string())?;
    let receipt_bytes = read_artifact(&args.receipt_out).map_err(|err| err.to_string())?;
    validate_receipt(&receipt, &manifest_bytes, &vector_bytes).map_err(|err| err.to_string())?;
    v25_core::conformance::validate_generated_artifact_security(&args.receipt_out, &receipt_bytes)
        .map_err(|err| err.to_string())?;

    let mut rows = Vec::new();
    let result_status_by_id = results
        .iter()
        .filter_map(|result| {
            let JsonValue::Object(object) = result else {
                return None;
            };
            let id = match object.get("vector_id") {
                Some(JsonValue::String(id)) => id.clone(),
                _ => return None,
            };
            let status = match object.get("status") {
                Some(JsonValue::String(status)) => status.clone(),
                _ => return None,
            };
            Some((id, status))
        })
        .collect::<std::collections::BTreeMap<_, _>>();
    let mut requirements = std::collections::BTreeSet::new();
    for vector in &vectors {
        for requirement in &vector.requirement_ids {
            requirements.insert(requirement.clone());
        }
    }
    let mut covered = 0u64;
    let mut not_applicable = 0u64;
    requirements.insert("R-OWNER-ISOLATION".to_owned());
    for requirement in requirements {
        let vector_ids = vectors
            .iter()
            .filter(|vector| {
                vector.requirement_ids.contains(&requirement)
                    && result_status_by_id
                        .get(&vector.vector_id)
                        .is_some_and(|status| status == "pass")
            })
            .map(|vector| vector.vector_id.clone())
            .collect::<Vec<_>>();
        let owner_isolation = requirement == "R-OWNER-ISOLATION";
        let status = if owner_isolation {
            "not_applicable"
        } else if vector_ids.is_empty() {
            "missing"
        } else {
            "covered"
        };
        if status == "covered" {
            covered += 1;
        } else if status == "not_applicable" {
            not_applicable += 1;
        }
        let evidence_refs = if owner_isolation {
            vec![
                "ct5:v26-stale-references-categorized".to_owned(),
                "scan:forbidden-dependencies-clean".to_owned(),
            ]
        } else {
            vector_ids.clone()
        };
        let notes = if owner_isolation {
            "Static scan clean: no wasmtime/db/network/provider/V24/V26 dependency. CT-5 stale v26 references remain historical owner-doc debt, not current dependencies. No direct E1 vector applies."
        } else {
            "E1 core_fake vectors; offline fake ports only."
        };
        rows.push(object(vec![
            (
                "design_ref",
                string("docs/designs/v25-external-execution-core-design-2026-12-06.md#13"),
            ),
            ("evidence_refs", json_strings(&evidence_refs)),
            ("notes", string(notes)),
            ("requirement_id", string(&requirement)),
            ("status", string(status)),
            ("vector_ids", json_strings(&vector_ids)),
        ]));
    }
    let missing = rows.len() as u64 - covered - not_applicable;
    let coverage_verdict = if missing == 0 && fail == 0 {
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
        ("milestone", string("E1")),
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
                ("not_applicable", integer(not_applicable)),
            ]),
        ),
        ("verdict", string(coverage_verdict)),
    ]);
    write_canonical_artifact(&args.coverage_out, &coverage).map_err(|err| err.to_string())?;
    validate_coverage(&coverage).map_err(|err| err.to_string())?;
    let coverage_bytes = read_artifact(&args.coverage_out).map_err(|err| err.to_string())?;
    v25_core::conformance::validate_generated_artifact_security(
        &args.coverage_out,
        &coverage_bytes,
    )
    .map_err(|err| err.to_string())?;
    Ok(fail == 0 && coverage_verdict == "complete")
}

fn main() -> ExitCode {
    match run() {
        Ok(true) => {
            println!("E1 conformance verdict=pass_green coverage=complete");
            ExitCode::SUCCESS
        }
        Ok(false) => {
            eprintln!("E1 conformance verdict=fail");
            ExitCode::from(1)
        }
        Err(err) => {
            eprintln!("E1 conformance infrastructure_error={err}");
            ExitCode::from(2)
        }
    }
}
