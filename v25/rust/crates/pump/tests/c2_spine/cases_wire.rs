#![allow(dead_code)]

//! C2 test-only PostgreSQL wire harness probes. These tests prove HostDb's
//! real Unix-socket wire exchange against a scripted peer, never SQL semantics.

use crate::fake_pg;
use crate::support::run;

use std::time::Instant;

use crate::fake_pg::{CommitAction, FakePg, Operation, ResponsePlan, Script, WireEvent};
use pg_agent_pump::canonical::PythonPolicy;
use pg_agent_pump::clock::OwnerEpoch;
use pg_agent_pump::db::{HostDb, HostRead, OutcomeClass, RecoveryOutcome, SettlementResult};
use pg_agent_pump::types::ClaimToken;

const EFFECT: &str = "11111111-1111-1111-1111-111111111111";
const SCOPE: &str = "00000000-0000-0000-0000-000000000001";
const OWNER: &str = "c2-owner";

async fn connect(fake: &FakePg) -> HostDb {
    let dsn = fake.dsn("c2wire");
    HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("c2_wire_connect")
}

fn extended_events(
    observation: &fake_pg::Observation,
) -> Vec<(usize, Operation, Vec<Option<String>>, String)> {
    observation
        .events
        .iter()
        .filter_map(|event| match event {
            WireEvent::Extended {
                index,
                operation,
                params,
                outcome,
                ..
            } => Some((*index, *operation, params.clone(), outcome.clone())),
            _ => None,
        })
        .collect()
}
fn hostdb_connects_two_simultaneous_sessions_with_distinct_backend_pids() {
    run(async {
        let fake = FakePg::start(Script::new()).expect("c2_wire_start");
        let dir_mode = std::os::unix::fs::PermissionsExt::mode(
            &std::fs::metadata(fake.dir())
                .expect("c2_wire_dir")
                .permissions(),
        ) & 0o777;
        assert_eq!(dir_mode, 0o700);

        let mut db = connect(&fake).await;
        let pids = db.pids();
        assert!(pids.iter().all(|pid| *pid > 0));
        assert_ne!(pids[0], pids[1]);
        assert_eq!(db.login_users(), ["c2wire", "c2wire"]);
        let traces = db
            .assert_all_idle()
            .and_then(|idle| idle.recheck())
            .expect("c2_wire_initial_idle");
        assert!(traces.iter().all(|trace| trace.operation == 1));
        assert!(traces.iter().all(|trace| trace.rfq >= 9));

        let observation = fake.observation();
        assert_eq!(observation.connections.len(), 2);
        assert_eq!(observation.max_active, 2);
        assert_eq!(
            observation
                .connections
                .iter()
                .map(|connection| connection.pid)
                .collect::<Vec<_>>(),
            pids
        );
        assert!(observation.connections.iter().all(|c| c.active));
        assert_eq!(
            observation
                .events
                .iter()
                .filter(|event| matches!(event, WireEvent::Ready { status: b'I', .. }))
                .count(),
            4
        );

        db.close().await.expect("c2_wire_close");
    });
}
fn claim_read_settle_and_recovery_use_binary_extended_envelopes() {
    run(async {
        let script = Script::new()
            .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
            .on(
                Operation::ReadEffect,
                Script::read_claimed(EFFECT, OWNER, 1, 1, "model_call"),
            )
            .on(
                Operation::Settle,
                Script::settle_committed(EFFECT, "succeeded"),
            )
            .on(Operation::Recover, Script::recovery_empty(SCOPE));
        let fake = FakePg::start(script).expect("c2_wire_start");
        let mut db = connect(&fake).await;
        let policy = PythonPolicy::default();

        let claim = db
            .claim(EFFECT, 30_000, policy)
            .await
            .expect("c2_wire_claim");
        assert_eq!(claim.raw().wire_bytes()[0], 1);
        assert_eq!(
            claim
                .value()
                .member("disposition")
                .and_then(|value| value.text())
                .as_deref(),
            Some("committed")
        );
        let token =
            ClaimToken::from_python(&claim.value().member("claim").expect("c2_wire_claim_token"))
                .expect("c2_wire_token_parse");
        assert_eq!(token.owner(), OWNER);

        let read = db
            .read(
                HostRead::Effect {
                    effect: EFFECT.to_owned(),
                },
                policy,
            )
            .await
            .expect("c2_wire_read");
        assert_eq!(read.server_time().expect("c2_wire_server_time").value(), 0);
        assert_eq!(read.raw().wire_bytes()[0], 1);
        let lease = read.lease(&token).expect("c2_wire_lease");
        assert!(
            lease
                .remaining_ms(db.epoch(), EFFECT, &token, Instant::now())
                .expect("c2_wire_lease_remaining")
                > 0
        );

        let settlement =
            SettlementResult::from_python_source(br#"{"ok":true}"#, policy).expect("c2_result");
        let settled = db
            .settle(
                EFFECT,
                &token,
                OutcomeClass::Success,
                "model_call",
                &settlement,
                policy,
            )
            .await
            .expect("c2_wire_settle");
        assert_eq!(
            settled
                .value()
                .member("effect")
                .and_then(|effect| effect.member("status"))
                .and_then(|status| status.text())
                .as_deref(),
            Some("succeeded")
        );

        let recovered = db
            .recover(SCOPE, "c2-wire-recovery", Some(16), policy)
            .await
            .expect("c2_wire_recover");
        match recovered {
            RecoveryOutcome::Applied { report, .. } => {
                assert_eq!(report.applied, 0);
                assert_eq!(report.skipped, 0);
                assert!(!report.has_more);
            }
            RecoveryOutcome::Domain { .. } => panic!("c2_wire_recovery_domain"),
        }

        let extended = extended_events(&fake.observation());
        let operations = extended
            .iter()
            .map(|(_, operation, _, _)| *operation)
            .collect::<Vec<_>>();
        assert_eq!(
            operations,
            vec![
                Operation::Identity,
                Operation::Identity,
                Operation::Claim,
                Operation::ReadEffect,
                Operation::Settle,
                Operation::Recover,
            ]
        );
        assert_eq!(extended[2].0, 2, "claim must use the service session");
        assert_eq!(extended[3].0, 1, "read must use the control session");
        assert_eq!(extended[4].0, 2, "settle must use the service session");
        assert_eq!(extended[5].0, 1, "recover must use the control session");
        assert_eq!(extended[2].2[0].as_deref(), Some(EFFECT));
        let claim_body: serde_json::Value =
            serde_json::from_str(extended[2].2[1].as_deref().expect("c2_claim_body"))
                .expect("c2_claim_body_json");
        assert_eq!(claim_body["class"], serde_json::json!("claim"));
        assert_eq!(claim_body["body"]["lease_ms"], serde_json::json!(30000));
        let settle_body: serde_json::Value =
            serde_json::from_str(extended[4].2[1].as_deref().expect("c2_settle_body"))
                .expect("c2_settle_body_json");
        assert_eq!(settle_body["class"], serde_json::json!("success"));
        assert_eq!(
            settle_body["body"]["result"],
            serde_json::json!({"ok": true})
        );
        assert_eq!(extended[5].2[0].as_deref(), Some(SCOPE));

        db.close().await.expect("c2_wire_close");
    });
}
fn sql_error_response_transitions_through_failed_transaction_then_rollback_idle() {
    run(async {
        let script = Script::new().on(
            Operation::Claim,
            ResponsePlan::db_error("55P02", "c2 scripted lock error"),
        );
        let fake = FakePg::start(script).expect("c2_wire_start");
        let mut db = connect(&fake).await;
        let error = match db.claim(EFFECT, 30_000, PythonPolicy::default()).await {
            Err(error) => error,
            Ok(_) => panic!("c2_sql_error_must_fail"),
        };
        assert_eq!(error.reason(), "db_postgres");
        assert_eq!(error.sqlstate(), Some("55P02"));
        db.assert_all_idle()
            .and_then(|idle| idle.recheck())
            .expect("c2_sql_error_rollback_idle");

        let service_statuses = fake
            .observation()
            .events
            .iter()
            .filter_map(|event| match event {
                WireEvent::Ready {
                    index: 2, status, ..
                } => Some(*status),
                _ => None,
            })
            .collect::<Vec<_>>();
        assert_eq!(
            &service_statuses[service_statuses.len() - 3..],
            &[b'T', b'E', b'I']
        );
        db.close().await.expect("c2_wire_close");
    });
}

async fn claim_error_reason(plan: ResponsePlan) -> String {
    let script = Script::new().on(Operation::Claim, plan);
    let fake = FakePg::start(script).expect("c2_wire_start");
    let mut db = connect(&fake).await;
    match db.claim(EFFECT, 30_000, PythonPolicy::default()).await {
        Err(error) => error.reason().to_owned(),
        Ok(_) => panic!("c2_claim_fault_must_fail"),
    }
}
fn scripted_conflict_no_rows_malformed_and_disconnect_cases_are_distinct() {
    run(async {
        let script = Script::new().on(Operation::Claim, Script::claim_conflict());
        let fake = FakePg::start(script).expect("c2_wire_start");
        let mut db = connect(&fake).await;
        let conflict = db
            .claim(EFFECT, 30_000, PythonPolicy::default())
            .await
            .expect("c2_claim_conflict_envelope");
        assert!(conflict.value().member("error").is_some());
        db.assert_all_idle()
            .and_then(|idle| idle.recheck())
            .expect("c2_claim_conflict_idle");
        db.close().await.expect("c2_wire_close");

        assert_eq!(
            claim_error_reason(ResponsePlan::no_rows()).await,
            "db_rpc_rows"
        );
        assert_eq!(
            claim_error_reason(ResponsePlan::malformed_jsonb()).await,
            "db_driver_unknown"
        );
        assert_eq!(
            claim_error_reason(ResponsePlan::disconnect_before_response()).await,
            "db_driver_unknown"
        );
    });
}
fn commit_response_disconnect_is_uncertain_to_hostdb() {
    run(async {
        let script = Script::new().on(Operation::Claim, Script::claim_success(OWNER, 1, 1));
        let fake = FakePg::start(script).expect("c2_wire_start");
        let mut db = connect(&fake).await;
        fake.arm_commit(CommitAction::CloseAfterCommandComplete);
        let error = match db.claim(EFFECT, 30_000, PythonPolicy::default()).await {
            Err(error) => error,
            Ok(_) => panic!("c2_commit_uncertain_must_fail"),
        };
        assert_eq!(error.reason(), "db_driver_unknown");
        assert!(db.assert_all_idle().is_err());
        assert!(fake.observation().events.iter().any(|event| matches!(
            event,
            WireEvent::CommitInjected {
                action: CommitAction::CloseAfterCommandComplete,
                ..
            }
        )));
    });
}

pub const CASES: &[crate::evidence::Case] = &[
    crate::evidence::Case::new(
        "wire",
        "hostdb_connects_two_simultaneous_sessions_with_distinct_backend_pids",
        "c2_spine::cases_wire::hostdb_connects_two_simultaneous_sessions_with_distinct_backend_pids",
        hostdb_connects_two_simultaneous_sessions_with_distinct_backend_pids,
    ),
    crate::evidence::Case::new(
        "wire",
        "claim_read_settle_and_recovery_use_binary_extended_envelopes",
        "c2_spine::cases_wire::claim_read_settle_and_recovery_use_binary_extended_envelopes",
        claim_read_settle_and_recovery_use_binary_extended_envelopes,
    ),
    crate::evidence::Case::new(
        "wire",
        "sql_error_response_transitions_through_failed_transaction_then_rollback_idle",
        "c2_spine::cases_wire::sql_error_response_transitions_through_failed_transaction_then_rollback_idle",
        sql_error_response_transitions_through_failed_transaction_then_rollback_idle,
    ),
    crate::evidence::Case::new(
        "wire",
        "scripted_conflict_no_rows_malformed_and_disconnect_cases_are_distinct",
        "c2_spine::cases_wire::scripted_conflict_no_rows_malformed_and_disconnect_cases_are_distinct",
        scripted_conflict_no_rows_malformed_and_disconnect_cases_are_distinct,
    ),
    crate::evidence::Case::new(
        "wire",
        "commit_response_disconnect_is_uncertain_to_hostdb",
        "c2_spine::cases_wire::commit_response_disconnect_is_uncertain_to_hostdb",
        commit_response_disconnect_is_uncertain_to_hostdb,
    ),
];
