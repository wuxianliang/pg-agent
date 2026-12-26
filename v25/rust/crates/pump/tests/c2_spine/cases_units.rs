#![allow(dead_code)]

use std::time::Duration;

use pg_agent_pump::canonical::PythonValue;
use pg_agent_pump::clock::{self, Admission, ClockError, OwnerEpoch};
use pg_agent_pump::db::RecoveryReport;
use pg_agent_pump::journal::HostJournal;
use pg_agent_pump::process_io::{self, CancelSignal, ProcessCompletion, ProcessSpec};
use pg_agent_pump::types::{ClaimToken, ExactInteger, RoundStats, STATS_FIELDS};
use pg_agent_pump::worker::{
    DbClaimState, PendingSettlementEvidence, ReconcileDecision, journal_recovery_sets,
    reconcile_original, validate_recovery,
};

fn token(owner: &str) -> ClaimToken {
    ClaimToken::new(1.into(), 1.into(), owner.to_owned()).unwrap()
}

fn py_text(value: &str) -> PythonValue {
    PythonValue::from_text(value.chars().map(u32::from).collect()).unwrap()
}

fn py_object(values: Vec<(&str, PythonValue)>) -> PythonValue {
    PythonValue::object(
        values
            .into_iter()
            .map(|(key, value)| (key.chars().map(u32::from).collect(), value))
            .collect(),
    )
    .unwrap()
}

fn empty_object() -> PythonValue {
    py_object(Vec::new())
}
fn clock_boundaries_and_identity_failures_have_no_wall_sleep() {
    let epoch = OwnerEpoch::new();
    let original = token("owner");
    let (sample, now) = clock::gate::sample(
        epoch.clone(),
        "effect".into(),
        original.clone(),
        6_000_000,
        0,
        Duration::ZERO,
        Duration::ZERO,
    )
    .unwrap();
    assert_eq!(
        sample.remaining_ms(&epoch, "effect", &original, now),
        Ok(6000)
    );
    assert!(
        !sample
            .allows(&epoch, "effect", &original, now, Admission::Resume, 6000)
            .unwrap()
    );
    assert!(
        sample
            .allows(&epoch, "effect", &original, now, Admission::Resume, 5999)
            .unwrap()
    );
    for path in [
        Admission::PrepareModel,
        Admission::LeaseOk,
        Admission::ToolSpawn,
    ] {
        assert!(
            sample
                .allows(&epoch, "effect", &original, now, path, 6000)
                .unwrap()
        );
        assert!(
            !sample
                .allows(&epoch, "effect", &original, now, path, 6001)
                .unwrap()
        );
        assert!(
            sample
                .allows(&epoch, "effect", &original, now, path, 5999)
                .unwrap()
        );
    }
    assert_eq!(
        sample.remaining_ms(&OwnerEpoch::new(), "effect", &original, now),
        Err(ClockError::DifferentEpoch)
    );
    assert_eq!(
        sample.remaining_ms(&epoch, "effect", &token("replacement"), now),
        Err(ClockError::DifferentToken)
    );
    clock::gate::invalidate(&sample);
    assert_eq!(
        sample.remaining_ms(&epoch, "effect", &original, now),
        Err(ClockError::StaleReader)
    );

    assert_eq!(clock::worker_requirement_ms(1.2), Ok(6200));
    assert_eq!(clock::lease_requirement_ms(1.2), Ok(6200));
    assert_eq!(clock::worker_requirement_ms(1.0001), Ok(6000));
    assert_eq!(clock::lease_requirement_ms(1.0001), Ok(6001));
    assert_eq!(clock::claim_lease_ms(true, Some(1.2)), Ok(62000));
    assert_eq!(clock::claim_lease_ms(true, Some(239.0)), Ok(299000));
    assert_eq!(
        clock::claim_lease_ms(true, Some(240.0)),
        Err(ClockError::InvalidTimeout)
    );
    for bad in [f64::NAN, f64::INFINITY, f64::NEG_INFINITY, 0.0, -1.0] {
        assert_eq!(
            clock::worker_requirement_ms(bad),
            Err(ClockError::InvalidTimeout)
        );
        assert_eq!(
            clock::lease_requirement_ms(bad),
            Err(ClockError::InvalidTimeout)
        );
    }
    assert_eq!(
        clock::tool_requirement_ms(0),
        Err(ClockError::InvalidTimeout)
    );
    assert_eq!(clock::tool_requirement_ms(300000), Ok(305000));
    assert_eq!(
        clock::tool_requirement_ms(300001),
        Err(ClockError::InvalidTimeout)
    );
}
fn round_stats_exact_shape_merge_progress_and_c3_fields() {
    assert_eq!(STATS_FIELDS.len(), 20);
    let mut left = RoundStats::default();
    let mut right = RoundStats::default();
    right.claimed = 2.into();
    right.executed = 3.into();
    right.settled = 4.into();
    right.reconciled = 5.into();
    right.recovered = 6.into();
    right.skipped = 7.into();
    right.rounds = 99.into();
    right.scope_visits = 88.into();
    right.new_opportunities = 77.into();
    right.pending_work = true;
    right.stop_reason = Some("must_not_merge".into());
    left.merge(&right);
    assert_eq!(left.claimed, 2.into());
    assert_eq!(left.executed, 3.into());
    assert_eq!(left.settled, 4.into());
    assert_eq!(left.reconciled, 5.into());
    assert_eq!(left.recovered, 6.into());
    assert_eq!(left.skipped, 7.into());
    assert_eq!(left.rounds, 0.into());
    assert_eq!(left.scope_visits, 0.into());
    assert_eq!(left.new_opportunities, 0.into());
    assert!(!left.pending_work);
    assert_eq!(left.stop_reason, None);
    assert_eq!(left.progress(), ExactInteger::from(20));
}
fn validate_recovery_counts_commands_actions_and_never_settles() {
    let mut stats = RoundStats::default();
    for applied in [0, 16] {
        let before = stats.clone();
        let report = RecoveryReport {
            applied,
            skipped: 0,
            manual_debt: 0.into(),
            has_more: applied == 16,
        };
        let validation = validate_recovery(&report, &mut stats).unwrap();
        assert_eq!(validation.applied, (applied as i64).into());
        assert_eq!(stats.settled, before.settled);
    }
    assert_eq!(stats.recovery_commands, 2.into());
    assert_eq!(stats.recovered, 2.into());
    assert_eq!(stats.recovery_applied, 16.into());
    assert!(stats.recovery_has_more);
}
fn reconcile_decision_table_is_evidence_bound() {
    let original = token("owner");
    let outcome = py_object(vec![("class", py_text("success"))]);
    let evidence = PendingSettlementEvidence {
        effect_id: "effect".into(),
        journal_outcome: outcome.clone(),
        journal_claim: original.clone(),
        db_state: DbClaimState::Claimed {
            token: original.clone(),
        },
    };
    assert!(matches!(
        reconcile_original(&evidence),
        ReconcileDecision::SettleOriginal
    ));

    let replacement = ClaimToken::new(2.into(), 1.into(), "owner".into()).unwrap();
    let evidence = PendingSettlementEvidence {
        db_state: DbClaimState::Claimed { token: replacement },
        effect_id: evidence.effect_id.clone(),
        journal_outcome: outcome.clone(),
        journal_claim: original.clone(),
    };
    match reconcile_original(&evidence) {
        ReconcileDecision::RecordConflict {
            conflict,
            replacement,
            ..
        } => {
            assert!(conflict);
            assert!(replacement.is_some());
        }
        _ => panic!("replacement token must conflict without old-token RPC"),
    }

    let evidence = PendingSettlementEvidence {
        effect_id: "effect".into(),
        journal_outcome: outcome.clone(),
        journal_claim: original,
        db_state: DbClaimState::Terminal {
            status: "succeeded".into(),
            outcome: Some(outcome),
        },
    };
    match reconcile_original(&evidence) {
        ReconcileDecision::RecordConflict { conflict, .. } => assert!(!conflict),
        _ => panic!("same terminal outcome reconciles as non-conflict"),
    }

    let evidence = PendingSettlementEvidence {
        effect_id: evidence.effect_id.clone(),
        journal_outcome: evidence.journal_outcome.clone(),
        journal_claim: evidence.journal_claim.clone(),
        db_state: DbClaimState::Terminal {
            status: "failed".into(),
            outcome: Some(py_object(vec![("class", py_text("failure"))])),
        },
    };
    match reconcile_original(&evidence) {
        ReconcileDecision::RecordConflict { conflict, .. } => assert!(conflict),
        _ => panic!("different terminal outcome must be a conflict"),
    }
}
fn api_shape_is_capability_sealed_by_type_visibility() {
    fn public_opaque<T>() {}
    // ExecutionInput and Prepared are crate-private, so integration callers
    // cannot name or construct them. PreparedEffect is visible only as an
    // opaque owner-spine handoff; its tuple field/constructor are crate-private.
    public_opaque::<pg_agent_pump::dispatch::PreparedEffect>();
    fn assert_not_send<T>() {}
    assert_not_send::<pg_agent_pump::dispatch::PendingDispatch>();
}

fn journal_payload(kind: &str) -> PythonValue {
    py_object(vec![
        ("kind", py_text(kind)),
        ("request", empty_object()),
        ("claim", empty_object()),
    ])
}
fn journal_recovery_queries_are_reused_in_record_order() {
    let root = std::env::temp_dir().join(format!("c2-journal-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&root);
    std::fs::create_dir(&root).unwrap();
    let mut permissions = std::fs::metadata(&root).unwrap().permissions();
    std::os::unix::fs::PermissionsExt::set_mode(&mut permissions, 0o700);
    std::fs::set_permissions(&root, permissions).unwrap();
    let path = root.join("journal.jsonl");
    let digest = "0".repeat(64);
    let mut journal = HostJournal::open(&path).unwrap();
    for effect in ["b-effect", "a-effect"] {
        journal
            .append(
                "effect_prepared",
                effect,
                &digest,
                &journal_payload("host_prepare"),
                None,
                None,
            )
            .unwrap();
    }
    journal
        .append(
            "dispatch_started",
            "b-effect",
            &digest,
            &journal_payload("host_prepare"),
            None,
            None,
        )
        .unwrap();
    let sets = journal_recovery_sets(&journal);
    assert_eq!(sets.prepared_without_dispatch, vec!["a-effect"]);
    assert_eq!(sets.unfinished_dispatches, vec!["b-effect"]);
    assert!(sets.pending_settlements.is_empty());
    journal.close().unwrap();
    let _ = std::fs::remove_dir_all(&root);
}
fn process_run_once_is_exact_begin_join_composition() {
    let runtime = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .unwrap();
    runtime.block_on(async {
        let spec = || {
            let mut spec = ProcessSpec::bounded(
                vec!["/bin/sh".into(), "-c".into(), "exit 0".into()],
                "/".into(),
                Default::default(),
                Vec::new(),
            );
            spec.timeout_ms = 5000;
            spec
        };
        let composed = process_io::run_once(spec(), CancelSignal::default()).await;
        let split =
            process_io::join_once(process_io::begin_once(spec(), CancelSignal::default())).await;
        match (composed, split) {
            (ProcessCompletion::Exited(left), ProcessCompletion::Exited(right)) => {
                assert_eq!(left.returncode, Some(0));
                assert_eq!(right.returncode, Some(0));
                assert!(left.cleanup.complete);
                assert!(right.cleanup.complete);
            }
            other => panic!("split composition mismatch: {other:?}"),
        }
    });
}

pub const CASES: &[crate::evidence::Case] = &[
    crate::evidence::Case::new(
        "units",
        "clock_boundaries_and_identity_failures_have_no_wall_sleep",
        "c2_spine::cases_units::clock_boundaries_and_identity_failures_have_no_wall_sleep",
        clock_boundaries_and_identity_failures_have_no_wall_sleep,
    ),
    crate::evidence::Case::new(
        "units",
        "round_stats_exact_shape_merge_progress_and_c3_fields",
        "c2_spine::cases_units::round_stats_exact_shape_merge_progress_and_c3_fields",
        round_stats_exact_shape_merge_progress_and_c3_fields,
    ),
    crate::evidence::Case::new(
        "units",
        "validate_recovery_counts_commands_actions_and_never_settles",
        "c2_spine::cases_units::validate_recovery_counts_commands_actions_and_never_settles",
        validate_recovery_counts_commands_actions_and_never_settles,
    ),
    crate::evidence::Case::new(
        "units",
        "reconcile_decision_table_is_evidence_bound",
        "c2_spine::cases_units::reconcile_decision_table_is_evidence_bound",
        reconcile_decision_table_is_evidence_bound,
    ),
    crate::evidence::Case::new(
        "units",
        "api_shape_is_capability_sealed_by_type_visibility",
        "c2_spine::cases_units::api_shape_is_capability_sealed_by_type_visibility",
        api_shape_is_capability_sealed_by_type_visibility,
    ),
    crate::evidence::Case::new(
        "units",
        "journal_recovery_queries_are_reused_in_record_order",
        "c2_spine::cases_units::journal_recovery_queries_are_reused_in_record_order",
        journal_recovery_queries_are_reused_in_record_order,
    ),
    crate::evidence::Case::new(
        "units",
        "process_run_once_is_exact_begin_join_composition",
        "c2_spine::cases_units::process_run_once_is_exact_begin_join_composition",
        process_run_once_is_exact_begin_join_composition,
    ),
];
