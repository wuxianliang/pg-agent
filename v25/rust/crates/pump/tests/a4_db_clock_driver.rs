#![cfg(feature = "gate-fake")]
//! A4 library tests. Product binaries remain refusal skeletons.
//! Real PG replay is a separate, mandatory acceptance responsibility; these
//! local tests cannot publish A4 or substitute for the original PGNUM corpus.
use std::path::Path;
use std::time::Duration;

use pg_agent_pump::canonical::{PythonPolicy, PythonValue};
use pg_agent_pump::clock::{self, Admission, ClockError, OwnerEpoch, PgMicros};
use pg_agent_pump::db::gate;
use pg_agent_pump::types::ClaimToken;

use pg_agent_pump::canonical::JsonPath;
use pg_agent_pump::db::{
    ConnectionRole, HostDb, HostRead, OutcomeClass, RecoveryOutcome, SettlementResult,
};
use pg_agent_pump::journal::HostJournal;
use serde_json::{Value, json};
use std::fs::File;
use std::io::{Read, Write};
use std::os::fd::AsFd;
use tokio::io::unix::AsyncFd;

fn token(owner: &str) -> ClaimToken {
    ClaimToken::new(1.into(), 1.into(), owner.to_owned()).unwrap()
}
fn python(raw: &[u8]) -> PythonValue {
    PythonValue::parse_utf8(raw, PythonPolicy::checked(0, None).unwrap()).unwrap()
}
// Match generate_m1.semantic_view's category projection only. Canonical bytes
// still belong to the complete root value, including a tool descriptor.
fn numeric_category(value: &PythonValue) -> &'static str {
    if let Some(tool) = value.member("tool") {
        tool.member("parameters")
            .and_then(|v| v.member("properties"))
            .and_then(|v| v.member("x"))
            .and_then(|v| v.member("default"))
            .expect("a4_numeric_descriptor_default")
            .category()
    } else {
        value.category()
    }
}
fn frame(tag: u8, body: &[u8]) -> Vec<u8> {
    let mut out = vec![tag];
    out.extend_from_slice(&(u32::try_from(body.len()).unwrap() + 4).to_be_bytes());
    out.extend_from_slice(body);
    out
}

fn hex(raw: &[u8]) -> String {
    raw.iter().map(|b| format!("{b:02x}")).collect()
}
fn unhex(raw: &str) -> Vec<u8> {
    assert!(raw.len().is_multiple_of(2));
    (0..raw.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&raw[i..i + 2], 16).expect("a4_hex"))
        .collect()
}

// Nonblocking pipe framing has an owned deadline for bootstrap, each ACK and
// each write. A partial line/held writer cannot trap std::readline/read-to-EOF.
struct Wire {
    input: AsyncFd<File>,
    output: AsyncFd<File>,
    pending: Vec<u8>,
}
impl Wire {
    fn new() -> Self {
        let input = rustix::io::dup(std::io::stdin().as_fd()).expect("a4_stdin_dup");
        let output = rustix::io::dup(std::io::stdout().as_fd()).expect("a4_stdout_dup");
        for fd in [&input, &output] {
            let flags = rustix::fs::fcntl_getfl(fd).expect("a4_pipe_flags");
            rustix::fs::fcntl_setfl(fd, flags | rustix::fs::OFlags::NONBLOCK)
                .expect("a4_pipe_nonblock");
        }
        Self {
            // SAFETY: rustix::io::dup returned a valid, open fd. File owns it
            // exclusively; AsyncFd keeps that same fd and file description
            // alive until drop. This code never replaces or closes the File.
            input: unsafe { AsyncFd::register(File::from(input)) }.expect("a4_pipe_register"),
            // SAFETY: the output dup is also valid/open and exclusively owned
            // by its File, with the same fd/description kept until AsyncFd
            // drop. This code never replaces or closes the underlying File.
            output: unsafe { AsyncFd::register(File::from(output)) }.expect("a4_pipe_register"),
            pending: Vec::new(),
        }
    }
    async fn receive(&mut self) -> Value {
        tokio::time::timeout(Duration::from_secs(15), async {
            loop {
                if let Some(at) = self.pending.iter().position(|b| *b == b'\n') {
                    let line = self.pending.drain(..=at).collect::<Vec<_>>();
                    return serde_json::from_slice(&line).expect("a4_peer_json");
                }
                assert!(
                    self.pending.len() <= 16 * 1024 * 1024,
                    "a4_peer_frame_bound"
                );
                let mut ready = self.input.readable().await.expect("a4_pipe_ready");
                let mut bytes = [0; 8192];
                match ready.try_io(|inner| {
                    let mut file = inner.get_ref();
                    file.read(&mut bytes)
                }) {
                    Ok(Ok(0)) => panic!("a4_peer_eof"),
                    Ok(Ok(n)) => self.pending.extend_from_slice(&bytes[..n]),
                    Ok(Err(_)) => panic!("a4_peer_read"),
                    Err(_) => continue,
                }
            }
        })
        .await
        .expect("a4_peer_read_deadline")
    }
    async fn send(&self, value: Value) {
        let mut bytes = b"A4:".to_vec();
        bytes.extend(serde_json::to_vec(&value).expect("a4_event_json"));
        bytes.push(b'\n');
        assert!(bytes.len() <= 16 * 1024 * 1024, "a4_event_bound");
        tokio::time::timeout(Duration::from_secs(15), async {
            let mut at = 0;
            while at < bytes.len() {
                let mut ready = self.output.writable().await.expect("a4_pipe_ready");
                match ready.try_io(|inner| {
                    let mut file = inner.get_ref();
                    file.write(&bytes[at..])
                }) {
                    Ok(Ok(0)) => panic!("a4_peer_zero_write"),
                    Ok(Ok(n)) => at += n,
                    Ok(Err(_)) => panic!("a4_peer_write"),
                    Err(_) => continue,
                }
            }
        })
        .await
        .expect("a4_peer_write_deadline");
    }
    async fn event(&mut self, id: &str, kind: &str, output: Value) -> Value {
        self.send(json!({"id":id,"event":kind,"output":output}))
            .await;
        let ack = self.receive().await;
        assert_eq!(ack["ack"].as_str(), Some(id), "a4_event_ack_binding");
        ack
    }
}
fn reader(request: &Value) -> HostRead {
    let a = &request["args"];
    let string = |key: &str| a[key].as_str().expect("a4_reader_arg").to_owned();
    let optional = |key: &str| a.get(key).and_then(Value::as_str).map(str::to_owned);
    let limit = match a.get("limit") {
        None => Some(64),
        Some(Value::Null) => None,
        Some(v) => Some(v.as_i64().expect("a4_reader_limit")),
    };
    match request["reader"].as_str().expect("a4_reader_name") {
        "host_scopes" => HostRead::Scopes {
            scope: optional("scope"),
            after: optional("after"),
            limit,
        },
        "host_runs" => HostRead::Runs {
            scope: string("scope"),
            after_created_at: optional("after_created_at"),
            after_run_id: optional("after_run_id"),
            limit,
        },
        "host_effects" => HostRead::Effects {
            scope: string("scope"),
            after_created_at: optional("after_created_at"),
            after_effect_id: optional("after_effect_id"),
            limit,
        },
        "host_run_effects" => HostRead::RunEffects {
            run: string("run"),
            after_created_at: optional("after_created_at"),
            after_effect_id: optional("after_effect_id"),
            limit,
        },
        "host_effect" => HostRead::Effect {
            effect: string("effect"),
        },
        "host_scope_installs" => HostRead::ScopeInstalls {
            scope: string("scope"),
            after: optional("after"),
            limit,
        },
        "host_install_fibers" => HostRead::InstallFibers {
            install: string("install"),
            after: optional("after"),
            limit,
        },
        "host_run_pins" => HostRead::RunPins {
            run: string("run"),
            after: optional("after"),
            limit,
        },
        "host_request" => HostRead::Request {
            request_key: string("request_key"),
        },
        _ => panic!("a4_reader_unknown"),
    }
}
fn idle(db: &HostDb) -> Value {
    match db.assert_all_idle().and_then(|proof|proof.recheck()) {
        Ok(traces)=>json!(traces.iter().zip(db.login_users()).map(|(t,user)|json!({"pid":t.pid,"user":user,"operation":t.operation,"rfq":t.rfq,"driver_polls":t.driver_polls,"rollback":t.rollback,"completed":true,"status":"I","driver_terminal":"Running"})).collect::<Vec<_>>()),
        Err(error)=>json!({"reason":error.reason(),"sqlstate":error.sqlstate()}),
    }
}
fn error(error: pg_agent_pump::db::DbError) -> Value {
    json!({"reason":error.reason(),"sqlstate":error.sqlstate()})
}
fn response(response: &pg_agent_pump::db::DbResponse) -> Value {
    json!({"wire_hex":hex(response.raw().wire_bytes()),"python_hex":hex(&response.value().canonical_bytes().expect("a4_response_python")),"server_micros":response.server_time().map(|time|time.value())})
}
async fn rpc(db: &mut HostDb, request: &Value) -> Result<Value, pg_agent_pump::db::DbError> {
    let policy = PythonPolicy::default();
    match request["op"].as_str().expect("a4_rpc_op") {
        "read"=>db.read(reader(request),policy).await.map(|r|response(&r)),
        "service_reader"=>gate::service_reader(db,reader(request),policy).await.map(|r|response(&r)),
        "claim"=>db.claim(request["effect"].as_str().expect("a4_effect"),request["lease_ms"].as_i64().ok_or_else(gate::lease_integer_error)?,policy).await.map(|r|response(&r)),
        "settle"=>{
            let token=ClaimToken::from_value(&request["token"]).expect("a4_original_token");
            let result=SettlementResult::from_python_source(&unhex(request["result_hex"].as_str().expect("a4_result")),policy)?;
            let class=match request["class"].as_str().expect("a4_class"){"success"=>OutcomeClass::Success,"failure"=>OutcomeClass::Failure,"unknown"=>OutcomeClass::Unknown,_=>panic!("a4_class")};
            db.settle(request["effect"].as_str().expect("a4_effect"),&token,class,request["kind"].as_str().expect("a4_kind"),&result,policy).await.map(|r|response(&r))
        },
        "recover"=>db.recover(request["scope"].as_str().expect("a4_scope"),request["request_key"].as_str().expect("a4_key"),if request.get("limit").is_none(){Some(16)}else{request["limit"].as_i64()},policy).await.map(|r|match r {
            RecoveryOutcome::Applied{response:r,report}=>json!({"response":response(&r),"report":{"applied":report.applied,"skipped":report.skipped,"manual_debt":report.manual_debt.decimal(),"has_more":report.has_more}}),
            RecoveryOutcome::Domain{response:r}=>json!({"response":response(&r),"domain":true}),
        }),
        "numeric"=>{
            let text=unhex(request["source_hex"].as_str().expect("a4_numeric_source"));
            let capture=gate::numeric(db,&text).await?;
            let (span,exact)=capture.wrapped.exact_at(&[JsonPath::Key("items"),JsonPath::Index(0),JsonPath::Key("descriptor")]).expect("a4_actual_descriptor_span");
            let python=match PythonValue::parse_utf8(&capture.scalar.wire_bytes()[1..],policy) {
                Ok(v)=>match v.canonical_bytes(){Ok(raw)=>json!({"status":"accepted","canonical_hex":hex(&raw),"category":numeric_category(&v),"error":null,"failure_phase":null}),Err(e)=>json!({"status":"rejected","error":e.python_failure.map(|f|f.error),"class":e.error_class(),"reason":e.reason,"failure_phase":e.python_failure.map(|f|f.phase)})},
                Err(e)=>json!({"status":"rejected","error":e.python_failure.map(|f|f.error),"class":e.error_class(),"reason":e.reason,"failure_phase":e.python_failure.map(|f|f.phase)}),
            };
            Ok(json!({"wire_hex":hex(capture.scalar.wire_bytes()),"wrapped_wire_hex":hex(capture.wrapped.wire_bytes()),"descriptor_span":[span.start,span.end],"descriptor_hex":hex(exact.source_bytes()),"text_hex":hex(&capture.scalar.wire_bytes()[1..]),"python_view":python,"server_micros":capture.server.value()}))
        },
        _=>panic!("a4_rpc_op_unknown"),
    }
}

async fn checked_close(db: &mut HostDb) -> Option<Value> {
    let control = gate::controller(db, ConnectionRole::Control);
    control.fault(gate::Fault::HoldClose(true));
    assert!(
        tokio::time::timeout(Duration::from_millis(5), db.close())
            .await
            .is_err(),
        "a4_close_cancellation_window"
    );
    control.fault(gate::Fault::HoldClose(false));
    let first = db.close().await.err().map(error);
    let second = db.close().await.err().map(error);
    assert_eq!(first, second, "a4_close_idempotent");
    assert!(db.assert_all_idle().is_err(), "a4_close_no_qualification");
    first
}

async fn fault_case(db: &mut HostDb, request: &Value, wire: &mut Wire, id: &str) -> Value {
    let role = if request["role"] == "service" {
        ConnectionRole::Service
    } else {
        ConnectionRole::Control
    };
    let control = gate::controller(db, role);
    let name = request["fault"].as_str().expect("a4_fault");
    if name == "unclosed" {
        let result = gate::unclosed(db, role).await.err().map(error);
        wire.event(
            id,
            "fault-held",
            json!({"driver":control.snapshot(),"idle":idle(db),"pids":db.pids()}),
        )
        .await;
        return json!({"result":result,"idle":idle(db),"fake_io":0,"driver":control.snapshot()});
    }
    let hold = match name {
        "driver_error" | "driver_ok" | "driver_panic" | "driver_abort" | "driver_drop" => {
            Some("query")
        }
        "cancel_begin" => Some("begin"),
        "cancel_query" => Some("query"),
        "bad_z_status" | "bad_z_length" | "notice" | "cancel_commit" | "held_commit"
        | "lost_commit" => Some("commit"),
        "cancel_rollback" | "held_rollback" | "rollback_failure" => Some("rollback"),
        _ => None,
    };
    if let Some(stage) = hold {
        control.fault(gate::Fault::HoldStage(Some(stage)));
    }
    if name == "early_error" {
        control.fault(gate::Fault::HoldAfterError);
    }
    if name == "notice" {
        control.fault(gate::Fault::Notice);
    }
    if name == "delivered_completion" {
        control.fault(gate::Fault::HoldCompletion(true));
    }
    if name == "postconsume_checkpoint" {
        control.fault(gate::Fault::HoldCheckpoint(true));
    }
    let rpc_request = &request["rpc"];
    let mut operation = Box::pin(rpc(db, rpc_request));
    if matches!(name, "delivered_completion" | "postconsume_checkpoint") {
        let end = std::time::Instant::now() + Duration::from_secs(5);
        while control.barrier().is_none() {
            assert!(
                tokio::time::timeout(Duration::from_millis(2), &mut operation)
                    .await
                    .is_err(),
                "a4_barrier_completed"
            );
            assert!(std::time::Instant::now() < end, "a4_barrier_deadline");
        }
        let point = control.snapshot();
        assert_eq!(point.1, Some(b'I'), "a4_barrier_rfq_delivered");
        wire.event(id, "fault-held", json!({"driver":point,"stage":control.stage(),"barrier":control.barrier(),"pending":true,"fake_io":0})).await;
        control.fault(gate::Fault::HoldCompletion(false));
        control.fault(gate::Fault::HoldCheckpoint(false));
    } else if hold.is_some() || name == "early_error" {
        let end = std::time::Instant::now() + Duration::from_secs(5);
        loop {
            if tokio::time::timeout(Duration::from_millis(2), &mut operation)
                .await
                .is_ok()
            {
                panic!("a4_fault_completed_before_held_z");
            }
            if control.held() {
                break;
            }
            assert!(std::time::Instant::now() < end, "a4_fault_not_reached");
        }
        let before = control.snapshot();
        wire.event(
            id,
            "fault-held",
            json!({"driver":before,"stage":control.stage(),"pending":true}),
        )
        .await;
        if name.starts_with("cancel_") {
            drop(operation);
            control.fault(gate::Fault::HoldZ(false));
            let cleaned = db.cleanup_poisoned().await.err().map(error);
            return json!({"cancelled":true,"cleanup_error":cleaned,"idle":idle(db),"driver":control.snapshot(),"fake_io":0});
        }
        match name {
            "lost_commit" | "rollback_failure" | "driver_error" => control.fault(gate::Fault::Eof),
            "driver_ok" => control.fault(gate::Fault::UnexpectedOk),
            "driver_panic" => control.fault(gate::Fault::Panic),
            "driver_abort" => control.fault(gate::Fault::Abort),
            "driver_drop" => control.fault(gate::Fault::UnknownDrop),
            "bad_z_status" => control.fault(gate::Fault::ZStatus(
                request["status"].as_u64().expect("a4_z_status") as u8,
            )),
            "bad_z_length" => control.fault(gate::Fault::ZLength(
                request["length"].as_u64().expect("a4_z_length") as u32,
            )),
            _ => {}
        }
        if name == "held_commit" {
            tokio::time::sleep(Duration::from_millis(50)).await;
        }
        control.fault(gate::Fault::HoldZ(false));
    } else {
        match name {
            "driver_error" => control.fault(gate::Fault::Eof),
            "driver_ok" => control.fault(gate::Fault::UnexpectedOk),
            "driver_panic" => control.fault(gate::Fault::Panic),
            "driver_abort" => control.fault(gate::Fault::Abort),
            "driver_drop" => control.fault(gate::Fault::UnknownDrop),
            "channel_closed" => control.fault(gate::Fault::ChannelClosed),
            "extra_rfq" => control.fault(gate::Fault::ExtraRfq),
            "eof_after" => control.fault(gate::Fault::EofAfter(
                request["bytes"].as_u64().expect("a4_eof_bytes") as usize,
            )),
            "fragment" => control.fault(gate::Fault::Fragment(
                request["fragment"].as_u64().unwrap_or(1) as usize,
            )),
            "bad_z_status" => control.fault(gate::Fault::ZStatus(
                request["status"].as_u64().expect("a4_z_status") as u8,
            )),
            "bad_z_length" => control.fault(gate::Fault::ZLength(
                request["length"].as_u64().expect("a4_z_length") as u32,
            )),
            _ => panic!("a4_fault_unknown"),
        }
    }
    let result = operation
        .await
        .map_or_else(|e| json!({"error":error(e)}), |v| json!({"value":v}));
    let after = idle(db);
    let fake_io = usize::from(after.is_array());
    json!({"result":result,"idle":after,"driver":control.snapshot(),"fake_io":fake_io})
}

async fn clock_case(db: &mut HostDb, request: &Value, wire: &mut Wire, id: &str) -> Value {
    let effect = request["effect"].as_str().expect("a4_effect");
    let original = ClaimToken::from_value(&request["token"]).expect("a4_token");
    let controller = gate::controller(db, ConnectionRole::Control);
    let delay = request
        .get("commit_delay_ms")
        .and_then(Value::as_u64)
        .unwrap_or(0);
    let checkpoint_delay = request
        .get("checkpoint_delay_ms")
        .and_then(Value::as_u64)
        .unwrap_or(0);
    if delay > 0 {
        controller.fault(gate::Fault::HoldStage(Some("commit")));
    }
    if checkpoint_delay > 0 {
        controller.fault(gate::Fault::HoldCheckpoint(true));
    }
    let mut operation = Box::pin(db.read(
        HostRead::Effect {
            effect: effect.to_owned(),
        },
        PythonPolicy::default(),
    ));
    if delay > 0 {
        let deadline = std::time::Instant::now() + Duration::from_secs(5);
        while !controller.held() {
            assert!(
                tokio::time::timeout(Duration::from_millis(2), &mut operation)
                    .await
                    .is_err(),
                "a4_clock_not_held"
            );
            assert!(
                std::time::Instant::now() < deadline,
                "a4_clock_hold_deadline"
            );
        }
        tokio::time::sleep(Duration::from_millis(delay)).await;
        controller.fault(gate::Fault::HoldZ(false));
    }
    if checkpoint_delay > 0 {
        let deadline = std::time::Instant::now() + Duration::from_secs(5);
        while controller.barrier() != Some("checkpoint") {
            assert!(
                tokio::time::timeout(Duration::from_millis(2), &mut operation)
                    .await
                    .is_err(),
                "a4_checkpoint_completed"
            );
            assert!(
                std::time::Instant::now() < deadline,
                "a4_checkpoint_deadline"
            );
        }
        assert_eq!(controller.snapshot().1, Some(b'I'));
        wire.event(id,"fault-held",json!({"driver":controller.snapshot(),"barrier":"checkpoint","pending":true,"fake_io":0})).await;
        tokio::time::sleep(Duration::from_millis(checkpoint_delay)).await;
        controller.fault(gate::Fault::HoldCheckpoint(false));
    }
    let read = operation.await.expect("a4_real_clock_reader");
    let observation = match read.lease(&original) {
        Ok(v) => v,
        Err(e) => return json!({"reason":format!("{e:?}"),"fake_io":0,"response":response(&read)}),
    };
    if request["boundary_nonidle"] == true {
        let stale_traces = idle(db);
        gate::unclosed(db, ConnectionRole::Control)
            .await
            .expect("a4_boundary_real_begin");
        let ack = wire
            .event(
                id,
                "io-boundary",
                json!({"kind":"spawn","pids":db.pids(),"idle":stale_traces}),
            )
            .await;
        assert_eq!(ack["rejected"], true, "a4_boundary_audit_must_reject");
        let cleanup = db.cleanup_poisoned().await.err().map(error);
        return json!({"boundary_rejected":true,"fake_io":0,"cleanup_error":cleanup,"restored_driver":controller.snapshot()});
    }
    let before = observation
        .remaining_micros(db.epoch(), effect, &original, std::time::Instant::now())
        .expect("a4_remaining");
    let start = std::time::Instant::now();
    let mut journal = None;
    if let Some(path) = request.get("journal_path").and_then(Value::as_str) {
        wire.event(
            id,
            "io-boundary",
            json!({"kind":"journal","pids":db.pids(),"idle":idle(db)}),
        )
        .await;
        assert!(
            observation
                .allows(
                    db.epoch(),
                    effect,
                    &original,
                    std::time::Instant::now(),
                    Admission::PrepareModel,
                    0
                )
                .expect("a4_journal_lease_recheck"),
            "a4_journal_lease_expired"
        );
        db.assert_all_idle()
            .expect("a4_journal_idle")
            .recheck()
            .expect("a4_journal_final_guard");
        let mut opened = HostJournal::open(path).expect("a4_actual_a3_open");
        let claim = python(&serde_json::to_vec(&original.value()).expect("a4_token_json"));
        let payload = python(
            &serde_json::to_vec(
                &json!({"kind":"host_prepare","request":{},"claim":original.value()}),
            )
            .expect("a4_journal_payload"),
        );
        opened
            .append(
                "effect_prepared",
                effect,
                &"0".repeat(64),
                &payload,
                None,
                Some(&claim),
            )
            .expect("a4_actual_a3_append_fsync");
        opened.close().expect("a4_actual_a3_close");
        journal = Some(true);
    }
    if let Some(ms) = request.get("wait_ms").and_then(Value::as_u64) {
        tokio::time::sleep(Duration::from_millis(ms)).await;
    }
    wire.event(
        id,
        "io-boundary",
        json!({"kind":"spawn","pids":db.pids(),"idle":idle(db)}),
    )
    .await;
    let now = std::time::Instant::now();
    let after = observation
        .remaining_micros(db.epoch(), effect, &original, now)
        .expect("a4_remaining");
    let elapsed = now
        .checked_duration_since(start)
        .expect("a4_clock_order")
        .as_micros();
    let mut guard = Vec::new();
    for path in [
        Admission::Resume,
        Admission::PrepareModel,
        Admission::LeaseOk,
        Admission::ToolSpawn,
    ] {
        guard.push(
            observation
                .allows(
                    db.epoch(),
                    effect,
                    &original,
                    now,
                    path,
                    request["required_ms"].as_i64().unwrap_or(0),
                )
                .expect("a4_clock_guard"),
        );
    }
    let proof = db.assert_all_idle().expect("a4_spawn_precondition");
    proof.recheck().expect("a4_spawn_final_guard");
    let fake_spawn = usize::from(guard[3]); // Immediate synchronous action, no intervening admission/await.
    json!({"before_us":before.to_string(),"after_us":after.to_string(),"elapsed_us":elapsed.to_string(),"full_rpc_us":observation.full_rpc_micros().to_string(),"receive_us":observation.remaining_at_receive_micros().to_string(),"guards":guard,"journal_fsync":journal,"fake_spawn":fake_spawn,"response":response(&read)})
}

async fn changed_token_case(db: &mut HostDb, request: &Value) -> Value {
    let effect = request["effect"].as_str().expect("a4_changed_effect");
    let original = ClaimToken::from_value(&request["token"]).expect("a4_changed_original");
    let read = db
        .read(
            HostRead::Effect {
                effect: effect.to_owned(),
            },
            PythonPolicy::default(),
        )
        .await
        .expect("a4_changed_real_reader");
    let observation = read.lease(&original).expect("a4_changed_reader_qualified");
    let mut changed = original.value();
    changed["owner"] = json!(format!("{}-changed", original.owner()));
    let changed = ClaimToken::from_value(&changed).expect("a4_changed_valid_token");
    let failure = observation
        .allows(
            db.epoch(),
            effect,
            &changed,
            std::time::Instant::now(),
            Admission::ToolSpawn,
            0,
        )
        .expect_err("a4_changed_rejected");
    // This is a clock binding case, not a C2 worker implementation. There is
    // deliberately no settle invocation; the parent reconciles its sole SELECT.
    json!({"reason":format!("{failure:?}"),"old_settle_calls":0,"fake_io":0})
}

fn clock_math(request: &Value) -> Value {
    let epoch = OwnerEpoch::new();
    let original = token("original text owner");
    if request["mode"] == "timeout" {
        let bits = u64::from_str_radix(request["bits"].as_str().expect("a4_timeout_bits"), 16)
            .expect("a4_timeout_bits");
        let seconds = f64::from_bits(bits);
        let encode = |value: Result<i64, ClockError>| match value {
            Ok(n) => json!({"value":n}),
            Err(e) => json!({"reason":format!("{e:?}")}),
        };
        return json!({"worker":encode(clock::worker_requirement_ms(seconds)),"helper":encode(clock::lease_requirement_ms(seconds)),"claim":encode(clock::claim_lease_ms(true,Some(seconds)))});
    }
    if request["mode"] == "timestamp" {
        return match PgMicros::from_json_timestamp(request["text"].as_str().expect("a4_timestamp"))
        {
            Ok(v) => json!({"value":v.value()}),
            Err(e) => json!({"reason":format!("{e:?}"),"fake_io":0}),
        };
    }
    if request["mode"] == "formula" {
        return json!({"default_claim":clock::claim_lease_ms(false,None).expect("a4_default_claim"),"tool":clock::tool_requirement_ms(request["tool_ms"].as_i64().unwrap_or(1000)).map_or_else(|e|json!({"reason":format!("{e:?}")}),|v|json!({"value":v}))});
    }
    if request["mode"] == "reversed" {
        return json!({"reason":format!("{:?}",clock::gate::reversed(epoch,original).expect_err("a4_reversed_refusal")),"fake_io":0});
    }
    let lease = request["lease_us"].as_i64().unwrap_or(20_000_000);
    let server = request["server_us"].as_i64().unwrap_or(0);
    let rtt = Duration::from_nanos(request["rtt_ns"].as_u64().unwrap_or(0));
    let age = Duration::from_nanos(request["age_ns"].as_u64().unwrap_or(0));
    let (sample, mut now) = match clock::gate::sample(
        epoch.clone(),
        "effect".into(),
        original.clone(),
        lease,
        server,
        rtt,
        age,
    ) {
        Ok(v) => v,
        Err(e) => return json!({"reason":format!("{e:?}"),"fake_io":0}),
    };
    let bound_epoch = if request["mode"] == "restart" {
        OwnerEpoch::new()
    } else {
        epoch
    };
    let bound_effect = if request["mode"] == "effect" {
        "other"
    } else {
        "effect"
    };
    let bound_token = match request["mode"].as_str() {
        Some("owner") => token("replacement"),
        Some("attempt") => ClaimToken::new(2.into(), 1.into(), original.owner().into()).unwrap(),
        Some("fence") => ClaimToken::new(2.into(), 2.into(), original.owner().into()).unwrap(),
        _ => original,
    };
    if request["mode"] == "stale" {
        clock::gate::invalidate(&sample);
    }
    if request["mode"] == "dispatch_before" {
        now = clock::gate::received(&sample) - Duration::from_nanos(1);
    }
    match sample.remaining_micros(&bound_epoch, bound_effect, &bound_token, now) {
        Ok(remaining) => {
            let required = request["required_ms"].as_i64().unwrap_or(5000);
            let guards = [
                Admission::Resume,
                Admission::PrepareModel,
                Admission::LeaseOk,
                Admission::ToolSpawn,
            ]
            .map(|path| {
                sample
                    .allows(
                        &bound_epoch,
                        bound_effect,
                        &bound_token,
                        now,
                        path,
                        required,
                    )
                    .expect("a4_guard")
            });
            json!({"remaining_us":remaining.to_string(),"remaining_ms":(remaining/1000).to_string(),"receive_us":sample.remaining_at_receive_micros().to_string(),"full_rpc_us":sample.full_rpc_micros().to_string(),"guards":guards,"fake_io":usize::from(guards[3])})
        }
        Err(e) => json!({"reason":format!("{e:?}"),"fake_io":0}),
    }
}

#[test]
fn replay() {
    let runtime = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .expect("a4_runtime");
    runtime.block_on(async {
        let mut wire=Wire::new();
        let boot=wire.receive().await;
        assert_eq!(boot["version"],1,"a4_bootstrap_version");
        let control=boot["control_dsn"].as_str().expect("a4_control_dsn");
        let service=boot["service_dsn"].as_str().expect("a4_service_dsn");
        let socket=Path::new(boot["socket_dir"].as_str().expect("a4_socket_dir"));
        let epoch=OwnerEpoch::new();let mut db:Option<HostDb>=None;let mut seen=std::collections::BTreeSet::new();
        let mut ack=wire.event("bootstrap","ready",json!({"protocol":"a4-duplex-v1"})).await;
        while let Some(request)=ack.get("request").filter(|v| !v.is_null()) {
            let request=request.clone();let id=request["id"].as_str().expect("a4_case_id").to_owned();
            assert!(seen.insert(id.clone()),"a4_duplicate_request");
            if request["action"]=="abort_startup" {
                if let Some(mut old)=db.take(){let pids=old.pids();let result=checked_close(&mut old).await;wire.event(&id,"closed",json!({"pids":pids,"close_error":result})).await;}
                let dsn=if request["role"]=="service"{service}else{control};
                let result=gate::abort_before_first_poll(dsn,socket).await.map_or_else(|e|json!({"error":error(e)}),|(polls,terminal,pid)|json!({"polls":polls,"terminal":terminal,"pid":pid,"fake_io":0}));
                ack=wire.event(&id,"startup-result",result).await;
                continue;
            }
            if db.is_none(){
                let opened=HostDb::connect(control,service,socket,epoch.clone()).await.expect("a4_real_connect");
                wire.event(&id,"opened",json!({"idle":idle(&opened),"pids":opened.pids()})).await;
                db=Some(opened);
            }
            let host=db.as_mut().expect("a4_db_owner");
            let output=match request["action"].as_str().expect("a4_action") {
                "rpc"=>rpc(host,&request).await.map_err(error).map_or_else(|e|json!({"error":e}),|v|json!({"value":v})),
                "fault"=>fault_case(host,&request,&mut wire,&id).await,
                "clock"=>clock_case(host,&request,&mut wire,&id).await,
                "clock_math"=>clock_math(&request),
                "token_changed"=>changed_token_case(host,&request).await,
                "raw"=>match gate::decode_wire(&unhex(request["wire_hex"].as_str().expect("a4_actual_mutated_wire"))) {
                    Ok(raw)=>match raw.exact_at(&[JsonPath::Key("items"),JsonPath::Index(0),JsonPath::Key("descriptor")]) {
                        Ok((span,source))=>json!({"wire_hex":hex(raw.wire_bytes()),"span":[span.start,span.end],"source_hex":hex(source.source_bytes())}),
                        Err(e)=>json!({"reason":e.reason}),
                    },Err(e)=>json!({"error":error(e)}),
                },
                "recovery_shape"=>match gate::recovery_fixture(host,python(&unhex(request["source_hex"].as_str().expect("a4_recovery_raw"))),request["scope"].as_str().expect("a4_scope"),&id).await {
                    Ok(_)=>panic!("a4_malformed_recovery_accepted"),
                    Err(e)=>json!({"error":error(e),"fake_io":0}),
                },
                _=>panic!("a4_unknown_case_action"),
            };
            let traces=idle(host);
            let must_close=request["fresh_after"].as_bool().unwrap_or(false) || !traces.is_array();
            ack=wire.event(&id,"result",json!({"output":output,"idle":traces,"pids":host.pids(),"close_after":must_close})).await;
            if must_close {
                let mut owned=db.take().expect("a4_db_owner");let old=owned.pids();
                let closed=checked_close(&mut owned).await;
                wire.event(&id,"closed",json!({"pids":old,"close_error":closed})).await;
            }
        }
        if let Some(mut owned)=db.take(){
            let old=owned.pids();let closed=checked_close(&mut owned).await;
            wire.event("final","closed",json!({"pids":old,"close_error":closed})).await;
        }
        wire.send(json!({"id":"final","event":"complete","output":{"cases":seen.len(),"remaining_product_connections":0}})).await;
    });
}

#[test]
fn local_protocol_frames() {
    let z = frame(b'Z', b"I");
    for width in 1..=8 {
        let chunks = z.chunks(width).map(<[u8]>::to_vec).collect::<Vec<_>>();
        assert_eq!(gate::parser_case(&chunks, true).unwrap(), (1, Some(b'I')));
    }
    let mut combined = frame(b'N', b"notice is not proof\0");
    combined.extend(frame(b'Z', b"T"));
    combined.extend(frame(b'Z', b"E"));
    combined.extend(&z);
    assert_eq!(
        gate::parser_case(&[combined], true).unwrap(),
        (3, Some(b'I'))
    );
    assert_eq!(
        gate::parser_case(&[frame(b'N', b"notice\0")], true).unwrap(),
        (0, None)
    );
    for bytes in [
        frame(b'Z', b""),
        frame(b'Z', b"II"),
        frame(b'Z', b"X"),
        vec![b'Z', 0, 0, 0, 3],
        vec![b'D', 0x80, 0, 0, 0],
    ] {
        assert_eq!(
            gate::parser_case(&[bytes], true),
            Err("db_protocol_invalid")
        );
    }
    for at in 1..z.len() {
        assert_eq!(
            gate::parser_case(&[z[..at].to_vec()], true),
            Err("db_protocol_invalid")
        );
    }
    let mut large = frame(b'D', &vec![0; 2 * 1024 * 1024]);
    large.extend(&z);
    let chunks = large.chunks(8191).map(<[u8]>::to_vec).collect::<Vec<_>>();
    assert_eq!(gate::parser_case(&chunks, true).unwrap(), (1, Some(b'I')));
}

#[test]
fn local_timeout_source_boundaries() {
    // Independent Python-source oracle, not an A4 acceptance receipt:
    // continuation-recovery/clock-oracle-01. Values are binary64 bit patterns.
    for (bits, worker, helper, claim) in [
        (0x0000000000000001, 5000, 5001, 61000),
        (0x3f1a36e2eb1c432d, 5000, 5001, 61000),
        (0x3f50624dd2f1a9fb, 5000, 5001, 61000),
        (0x3f50624dd2f1a9fc, 5001, 5001, 61000),
        (0x3f50624dd2f1a9fd, 5001, 5002, 61000),
        (0x3f5205bc01a36e2f, 5001, 5002, 61000),
        (0x3fb999999999999a, 5100, 5100, 61000),
        (0x3fb999999999999b, 5100, 5101, 61000),
        (0x3fb9a027525460aa, 5100, 5101, 61000),
        (0x3ff00068db8bac71, 6000, 6001, 62000),
        (0x3ff8000000000000, 6500, 6500, 62000),
        (0x405e0001a36e2eb2, 125000, 125001, 181000),
        (0x406ddfffffffffff, 243999, 244000, 299000),
        (0x406de00000000000, 244000, 244000, 299000),
    ] {
        let seconds = f64::from_bits(bits);
        assert_eq!(clock::worker_requirement_ms(seconds), Ok(worker));
        assert_eq!(clock::lease_requirement_ms(seconds), Ok(helper));
        assert_eq!(clock::claim_lease_ms(true, Some(seconds)), Ok(claim));
    }
    for value in [
        0.0,
        -1.0,
        f64::NAN,
        f64::INFINITY,
        f64::from_bits(239.0f64.to_bits() + 1),
    ] {
        assert_eq!(
            clock::claim_lease_ms(true, Some(value)),
            Err(ClockError::InvalidTimeout)
        );
    }
    assert_eq!(clock::claim_lease_ms(false, None), Ok(30000));
    assert_eq!(clock::claim_lease_ms(true, None), Ok(30000));
    assert_eq!(clock::tool_requirement_ms(300000), Ok(305000));
    assert_eq!(
        clock::tool_requirement_ms(i64::MAX),
        Err(ClockError::InvalidTimeout)
    );
}

#[test]
fn local_monotonic_and_binding() {
    let epoch = OwnerEpoch::new();
    let original = token("text owner is not a UUID");
    let (sample, now) = clock::gate::sample(
        epoch.clone(),
        "effect".into(),
        original.clone(),
        20_000_000,
        0,
        Duration::from_millis(500),
        Duration::from_millis(500),
    )
    .unwrap();
    assert_eq!(sample.full_rpc_micros(), 500000);
    assert_eq!(
        sample.remaining_micros(&epoch, "effect", &original, now),
        Ok(19_000_000)
    );
    assert!(
        !sample
            .allows(&epoch, "effect", &original, now, Admission::Resume, 19000)
            .unwrap()
    );
    for path in [
        Admission::PrepareModel,
        Admission::LeaseOk,
        Admission::ToolSpawn,
    ] {
        assert!(
            sample
                .allows(&epoch, "effect", &original, now, path, 19000)
                .unwrap()
        );
        assert!(
            !sample
                .allows(&epoch, "effect", &original, now, path, 19001)
                .unwrap()
        );
    }
    assert_eq!(
        sample.remaining_ms(&OwnerEpoch::new(), "effect", &original, now),
        Err(ClockError::DifferentEpoch)
    );
    assert_eq!(
        sample.remaining_ms(&epoch, "different", &original, now),
        Err(ClockError::DifferentEffect)
    );
    assert_eq!(
        sample.remaining_ms(&epoch, "effect", &token("replacement"), now),
        Err(ClockError::DifferentToken)
    );
    assert_eq!(
        sample.remaining_ms(&epoch, "effect", &original, now - Duration::from_secs(2)),
        Err(ClockError::MonotonicOrder)
    );
    clock::gate::invalidate(&sample);
    assert_eq!(
        sample.remaining_ms(&epoch, "effect", &original, now),
        Err(ClockError::StaleReader)
    );
    for micros in [0, 999, 1000, 1001] {
        let (sample, now) = clock::gate::sample(
            epoch.clone(),
            "effect".into(),
            original.clone(),
            micros,
            0,
            Duration::ZERO,
            Duration::ZERO,
        )
        .unwrap();
        assert_eq!(
            sample.remaining_ms(&epoch, "effect", &original, now),
            Ok(i128::from(micros / 1000))
        );
    }
    let (sample, now) = clock::gate::sample(
        epoch.clone(),
        "effect".into(),
        original.clone(),
        1001,
        0,
        Duration::from_nanos(1),
        Duration::ZERO,
    )
    .unwrap();
    assert_eq!(
        sample.remaining_micros(&epoch, "effect", &original, now),
        Ok(1000)
    );
}

#[test]
fn local_time_and_private_unix_policy() {
    assert_eq!(
        PgMicros::from_json_timestamp("2000-01-01T00:00:00+00:00")
            .unwrap()
            .value(),
        0
    );
    assert_eq!(
        PgMicros::from_json_timestamp("1999-12-31T23:59:59.999999Z")
            .unwrap()
            .value(),
        -1
    );
    assert_eq!(
        PgMicros::from_json_timestamp("2000-01-01T15:30:00+15:30")
            .unwrap()
            .value(),
        0
    );
    for text in [
        "infinity",
        "2000-02-30T00:00:00Z",
        "2000-01-01T00:00:00",
        "2000-01-01T24:00:00Z",
        "2000-01-01T00:00:00+16",
    ] {
        assert!(PgMicros::from_json_timestamp(text).is_err());
    }
    for value in [i64::MIN, i64::MAX] {
        assert!(PgMicros::from_binary(&value.to_be_bytes()).is_err());
    }
    let socket = Path::new("/private/a4-socket");
    for mode in ["disable", "prefer"] {
        let dsn = format!(
            "host={} user=original {}=fixture sslmode={mode} connect_timeout=2",
            socket.display(),
            "dbname"
        );
        assert!(gate::validate_dsn(&dsn, socket).is_ok());
    }
    for (dsn, reason) in [
        ("host=localhost user=x", "db_private_unix_required"),
        ("host=/private/other user=x", "db_unix_endpoint"),
        (
            "host=/private/a4-socket user=x sslmode=require",
            "db_unix_tls_unsupported",
        ),
        (
            "host=/private/a4-socket user=x options='-c role=other'",
            "db_dsn_option_unsupported",
        ),
        (
            "host=/private/a4-socket user=x target_session_attrs=read-write",
            "db_dsn_option_unsupported",
        ),
    ] {
        assert_eq!(
            gate::validate_dsn(dsn, socket).unwrap_err().reason(),
            reason
        );
    }
}

#[test]
fn local_ascii_transmission_and_secret_sentinel() {
    local_numeric_category_projection();
    let value = python(br#"{"nul":"\u0000","surrogate":"\ud800","nonfinite":[NaN,Infinity,-Infinity],"unicode":"\u96ea\ud83d\ude00"}"#);
    assert_eq!(
        gate::ascii_transmission(&value).unwrap(),
        r#"{"nul": "\u0000", "surrogate": "\ud800", "nonfinite": [NaN, Infinity, -Infinity], "unicode": "\u96ea\ud83d\ude00"}"#
    );
    for (source, expected) in [
        (
            br#"{"z":NaN,"a":"\ud800"}"#.as_slice(),
            r#"{"z": NaN, "a": "\ud800"}"#,
        ),
        (
            br#"{"a":"\ud800","z":NaN}"#.as_slice(),
            r#"{"a": "\ud800", "z": NaN}"#,
        ),
        (
            br#"{"z":NaN,"a":"\ud800","z":1.5e1}"#.as_slice(),
            r#"{"z": 15.0, "a": "\ud800"}"#,
        ),
    ] {
        assert_eq!(
            gate::ordered_ascii(source, PythonPolicy::default()).unwrap(),
            expected
        );
    }
    let sentinel = "A4_SECRET_SENTINEL_7319";
    let diagnostics = gate::parameter_diagnostics(sentinel);
    assert_eq!(
        diagnostics,
        format!(
            "[Param {{ type: {:?} }}, Param {{ type: {:?} }}]",
            tokio_postgres::types::Type::TEXT,
            tokio_postgres::types::Type::JSONB
        )
    );
    assert!(!diagnostics.contains(sentinel));
    let error = format!("{sentinel}=value")
        .parse::<tokio_postgres::Config>()
        .unwrap_err();
    // Establish that the original error's diagnostic actually contains the
    // sentinel before testing the sanitized product error's Debug/Display.
    assert!(format!("{error:?}").contains(sentinel));
    let error = gate::redact(error);
    assert!(!format!("{error:?}").contains(sentinel));
    assert!(!format!("{error}").contains(sentinel));
    assert_eq!(error.reason(), "db_driver_unknown");
    assert_eq!(error.sqlstate(), None);
}

#[test]
fn local_recovery_envelope_and_duplicates() {
    let scope = "00000000-0000-0000-0000-000000000001";
    let valid = format!(
        r#"{{"v":1,"disposition":"committed","recovery":{{"scope_id":"{scope}","applied":[],"skipped":[],"manual_debt":0,"has_more":false}}}}"#
    );
    let report = gate::recovery(&python(valid.as_bytes()), scope).unwrap();
    assert_eq!(report.applied, 0);
    assert!(!report.has_more);
    for reason in ["not_claimed", "manual", "kind_unsupported"] {
        let mut envelope: Value = serde_json::from_str(&valid).unwrap();
        envelope["recovery"]["skipped"] = json!([{"effect_id":scope,"reason":reason}]);
        assert_eq!(
            gate::recovery(&python(&serde_json::to_vec(&envelope).unwrap()), scope)
                .unwrap()
                .skipped,
            1
        );
    }
    for (skipped, reason) in [
        (json!([null]), "db_recovery_skipped_identity"),
        (json!([7]), "db_recovery_skipped_identity"),
        (json!([{}]), "db_recovery_skipped_identity"),
        (
            json!([{"effect_id":"bad","reason":"manual"}]),
            "db_recovery_skipped_identity",
        ),
        (json!([{"effect_id":scope}]), "db_recovery_skipped_reason"),
        (
            json!([{"effect_id":scope,"reason":"invented"}]),
            "db_recovery_skipped_reason",
        ),
        (
            json!([{"effect_id":scope,"reason":"manual"},{"effect_id":scope,"reason":"manual"}]),
            "db_recovery_duplicate",
        ),
    ] {
        let mut envelope: Value = serde_json::from_str(&valid).unwrap();
        envelope["recovery"]["skipped"] = skipped;
        assert!(
            matches!(gate::recovery(&python(&serde_json::to_vec(&envelope).unwrap()), scope), Err(e) if e.reason() == reason)
        );
    }
    let rows=(0..17).map(|i|json!({"kind":"host_prepare","action":"reset_ready","effect_id":format!("00000000-0000-0000-0000-{i:012}")})).collect::<Vec<_>>();
    let mut envelope: Value = serde_json::from_str(&valid).unwrap();
    envelope["recovery"]["applied"] = json!(&rows[..16]);
    assert_eq!(
        gate::recovery(&python(&serde_json::to_vec(&envelope).unwrap()), scope)
            .unwrap()
            .applied,
        16
    );
    envelope["recovery"]["applied"] = json!(rows);
    assert!(
        matches!(gate::recovery(&python(&serde_json::to_vec(&envelope).unwrap()),scope),Err(e) if e.reason()=="db_recovery_bound")
    );
    envelope["recovery"]["applied"] = json!([rows[0], rows[0]]);
    assert!(
        matches!(gate::recovery(&python(&serde_json::to_vec(&envelope).unwrap()),scope),Err(e) if e.reason()=="db_recovery_duplicate")
    );
    for (from, to, reason) in [
        ("\"v\":1", "\"v\":true", "db_recovery_envelope"),
        ("\"v\":1", "\"v\":1.0", "db_recovery_envelope"),
        ("\"v\":1", "\"v\":1,\"error\":null", "db_recovery_error"),
        (
            "\"v\":1",
            "\"v\":1,\"error\":{\"code\":\"not_found_or_denied\"}",
            "db_recovery_domain",
        ),
        (
            "\"manual_debt\":0",
            "\"manual_debt\":true",
            "db_recovery_manual",
        ),
    ] {
        let output = gate::recovery(&python(valid.replace(from, to).as_bytes()), scope);
        let error = match output {
            Err(e) => e,
            Ok(_) => panic!("accepted malformed recovery"),
        };
        assert_eq!(error.reason(), reason);
    }
}

// Fixed expectations come from original generate_m1.semantic_view, not this projection.
fn local_numeric_category_projection() {
    for (source_hex, expected_category, canonical_hex) in [
        ("31", "int", "31"),
        (
            "7b2276223a66616c73652c22746f6f6c223a7b22706172616d6574657273223a7b2270726f70657274696573223a7b2278223a7b22656e756d223a5b66616c73655d2c2264656661756c74223a317d7d7d7d7d",
            "int",
            "7b22746f6f6c223a7b22706172616d6574657273223a7b2270726f70657274696573223a7b2278223a7b2264656661756c74223a312c22656e756d223a5b66616c73655d7d7d7d7d2c2276223a66616c73657d",
        ),
        ("312e35", "float", "312e35"),
        (
            "7b2276223a66616c73652c22746f6f6c223a7b22706172616d6574657273223a7b2270726f70657274696573223a7b2278223a7b22656e756d223a5b66616c73655d2c2264656661756c74223a312e357d7d7d7d7d",
            "float",
            "7b22746f6f6c223a7b22706172616d6574657273223a7b2270726f70657274696573223a7b2278223a7b2264656661756c74223a312e352c22656e756d223a5b66616c73655d7d7d7d7d2c2276223a66616c73657d",
        ),
        ("74727565", "bool", "74727565"),
        (
            "7b2276223a66616c73652c22746f6f6c223a7b22706172616d6574657273223a7b2270726f70657274696573223a7b2278223a7b22656e756d223a5b66616c73655d2c2264656661756c74223a747275657d7d7d7d7d",
            "bool",
            "7b22746f6f6c223a7b22706172616d6574657273223a7b2270726f70657274696573223a7b2278223a7b2264656661756c74223a747275652c22656e756d223a5b66616c73655d7d7d7d7d2c2276223a66616c73657d",
        ),
        ("6e756c6c", "NoneType", "6e756c6c"),
        (
            "7b2276223a66616c73652c22746f6f6c223a7b22706172616d6574657273223a7b2270726f70657274696573223a7b2278223a7b22656e756d223a5b66616c73655d2c2264656661756c74223a6e756c6c7d7d7d7d7d",
            "NoneType",
            "7b22746f6f6c223a7b22706172616d6574657273223a7b2270726f70657274696573223a7b2278223a7b2264656661756c74223a6e756c6c2c22656e756d223a5b66616c73655d7d7d7d7d2c2276223a66616c73657d",
        ),
        ("22706c61696e22", "str", "22706c61696e22"),
        (
            "7b2276223a66616c73652c22746f6f6c223a7b22706172616d6574657273223a7b2270726f70657274696573223a7b2278223a7b22656e756d223a5b66616c73655d2c2264656661756c74223a22706c61696e227d7d7d7d7d",
            "str",
            "7b22746f6f6c223a7b22706172616d6574657273223a7b2270726f70657274696573223a7b2278223a7b2264656661756c74223a22706c61696e222c22656e756d223a5b66616c73655d7d7d7d7d2c2276223a66616c73657d",
        ),
        ("5b312c747275655d", "list", "5b312c747275655d"),
        (
            "7b2276223a66616c73652c22746f6f6c223a7b22706172616d6574657273223a7b2270726f70657274696573223a7b2278223a7b22656e756d223a5b66616c73655d2c2264656661756c74223a5b312c747275655d7d7d7d7d7d",
            "list",
            "7b22746f6f6c223a7b22706172616d6574657273223a7b2270726f70657274696573223a7b2278223a7b2264656661756c74223a5b312c747275655d2c22656e756d223a5b66616c73655d7d7d7d7d2c2276223a66616c73657d",
        ),
        (
            "7b227a223a302c2261223a317d",
            "dict",
            "7b2261223a312c227a223a307d",
        ),
        (
            "7b2276223a66616c73652c22746f6f6c223a7b22706172616d6574657273223a7b2270726f70657274696573223a7b2278223a7b22656e756d223a5b66616c73655d2c2264656661756c74223a7b227a223a302c2261223a317d7d7d7d7d7d",
            "dict",
            "7b22746f6f6c223a7b22706172616d6574657273223a7b2270726f70657274696573223a7b2278223a7b2264656661756c74223a7b2261223a312c227a223a307d2c22656e756d223a5b66616c73655d7d7d7d7d2c2276223a66616c73657d",
        ),
        (
            "39393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939",
            "int",
            "39393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939",
        ),
        (
            "7b2276223a66616c73652c22746f6f6c223a7b22706172616d6574657273223a7b2270726f70657274696573223a7b2278223a7b22656e756d223a5b66616c73655d2c2264656661756c74223a393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939397d7d7d7d7d",
            "int",
            "7b22746f6f6c223a7b22706172616d6574657273223a7b2270726f70657274696573223a7b2278223a7b2264656661756c74223a393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939393939392c22656e756d223a5b66616c73655d7d7d7d7d2c2276223a66616c73657d",
        ),
        ("22e99baaf09f9880c3a922", "str", "22e99baaf09f9880c3a922"),
        (
            "7b2276223a66616c73652c22746f6f6c223a7b22706172616d6574657273223a7b2270726f70657274696573223a7b2278223a7b22656e756d223a5b66616c73655d2c2264656661756c74223a22e99baaf09f9880c3a9227d7d7d7d7d",
            "str",
            "7b22746f6f6c223a7b22706172616d6574657273223a7b2270726f70657274696573223a7b2278223a7b2264656661756c74223a22e99baaf09f9880c3a9222c22656e756d223a5b66616c73655d7d7d7d7d2c2276223a66616c73657d",
        ),
        (
            "7b2276223a20312c2022746f6f6c223a207b22706172616d6574657273223a207b2274797065223a20226f626a656374222c202270726f70657274696573223a207b2278223a207b22656e756d223a205b3131353835393536323138323533313133303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030305d2c202274797065223a20226e756d626572222c202264656661756c74223a203131353835393536323138323533313133303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030307d7d7d2c20226465736372697074696f6e223a202250302050474e554d207265666572656e6365227d7d",
            "int",
            "7b22746f6f6c223a7b226465736372697074696f6e223a2250302050474e554d207265666572656e6365222c22706172616d6574657273223a7b2270726f70657274696573223a7b2278223a7b2264656661756c74223a3131353835393536323138323533313133303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030302c22656e756d223a5b3131353835393536323138323533313133303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030305d2c2274797065223a226e756d626572227d7d2c2274797065223a226f626a656374227d7d2c2276223a317d",
        ),
    ] {
        let value = python(&unhex(source_hex));
        assert_eq!(numeric_category(&value), expected_category);
        assert_eq!(value.canonical_bytes().unwrap(), unhex(canonical_hex));
    }
    let original_failure = python(&unhex(
        "7b2276223a20312c2022746f6f6c223a207b22706172616d6574657273223a207b2274797065223a20226f626a656374222c202270726f70657274696573223a207b2278223a207b22656e756d223a205b3131353835393536323138323533313133303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030305d2c202274797065223a20226e756d626572222c202264656661756c74223a203131353835393536323138323533313133303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030307d7d7d2c20226465736372697074696f6e223a202250302050474e554d207265666572656e6365227d7d",
    ));
    assert_eq!(numeric_category(&original_failure), "int");
    // Root/tool/enum/string projections are category mutants of the same value.
    for wrong_category in [
        original_failure.category(),
        original_failure.member("tool").unwrap().category(),
        "list",
        "float",
        "bool",
        "str",
        "NoneType",
    ] {
        assert_ne!(numeric_category(&original_failure), wrong_category);
    }
}
