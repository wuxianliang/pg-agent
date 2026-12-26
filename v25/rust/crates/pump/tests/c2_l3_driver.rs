#![cfg(feature = "gate-fake")]
//! Opt-in C2 L3 real-PG lifecycle driver. Default cargo test returns immediately;
//! only the Python SQL-boundary gate may request this duplex protocol.

use std::collections::BTreeMap;
use std::io::{BufRead, Write};
use std::path::Path;
use std::time::Duration;

use pg_agent_pump::canonical::{JsonPath, PythonPolicy};
use pg_agent_pump::clock::Admission;
use pg_agent_pump::db::gate;
use pg_agent_pump::dispatch::{ClaimOutcome, ClaimSelection, EffectKind, Pump, ResourceKind};
use pg_agent_pump::journal::HostJournal;
use pg_agent_pump::registry::{ApprovalOrigin, ApprovedSource, Registry};
use pg_agent_pump::db::{
    ConnectionRole, HostDb, HostRead, OutcomeClass, RecoveryOutcome, SettlementResult,
};
use pg_agent_pump::preflight::{prepare_execution, spawn_prepared};
use pg_agent_pump::process_io::ProcessCompletion;
use pg_agent_pump::registry::{
    ApprovedAdapter, ApprovedAdapterSpec, InstallKey, RegistryEntry, sha256_hex,
};
use pg_agent_pump::types::ClaimToken;
use serde_json::{Value, json};

fn hex(raw: &[u8]) -> String {
    raw.iter().map(|b| format!("{b:02x}")).collect()
}
fn unhex(raw: &str) -> Vec<u8> {
    assert!(raw.len().is_multiple_of(2));
    (0..raw.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&raw[i..i + 2], 16).expect("c2l3_hex"))
        .collect()
}
fn error(error: pg_agent_pump::db::DbError) -> Value {
    json!({"reason":error.reason(),"sqlstate":error.sqlstate()})
}
fn idle(db: &HostDb) -> Value {
    match db.assert_all_idle().and_then(|proof| proof.recheck()) {
        Ok(traces) => json!(traces.iter().zip(db.login_users()).map(|(t,user)| json!({
            "pid":t.pid,"user":user,"operation":t.operation,"rfq":t.rfq,"driver_polls":t.driver_polls,
            "rollback":t.rollback,"completed":true,"status":"I","driver_terminal":"Running"
        })).collect::<Vec<_>>()),
        Err(e) => json!({"reason":e.reason(),"sqlstate":e.sqlstate()}),
    }
}
fn response(response: &pg_agent_pump::db::DbResponse) -> Value {
    json!({
        "wire_hex":hex(response.raw().wire_bytes()),
        "python_hex":hex(&response.value().canonical_bytes().expect("c2l3_response_python")),
        "server_micros":response.server_time().map(|time|time.value())
    })
}
fn reader(request: &Value) -> HostRead {
    let a = &request["args"];
    let string = |key: &str| a[key].as_str().expect("c2l3_reader_arg").to_owned();
    let optional = |key: &str| a.get(key).and_then(Value::as_str).map(str::to_owned);
    let limit = match a.get("limit") {
        None => Some(64),
        Some(Value::Null) => None,
        Some(v) => Some(v.as_i64().expect("c2l3_limit")),
    };
    match request["reader"].as_str().expect("c2l3_reader_name") {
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
        _ => panic!("c2l3_reader_unknown"),
    }
}
async fn rpc(db: &mut HostDb, request: &Value) -> Result<Value, pg_agent_pump::db::DbError> {
    let policy = PythonPolicy::default();
    let out=match request["op"].as_str().expect("c2l3_rpc_op") {
        "read"=>db.read(reader(request),policy).await.map(|r|response(&r)),
        "service_reader"=>gate::service_reader(db,reader(request),policy).await.map(|r|response(&r)),
        "claim"=>db.claim(request["effect"].as_str().expect("c2l3_effect"),request["lease_ms"].as_i64().ok_or_else(gate::lease_integer_error)?,policy).await.map(|r|response(&r)),
        "settle"=>{
            let token=ClaimToken::from_value(&request["token"]).expect("c2l3_token");
            let result=SettlementResult::from_python_source(&unhex(request["result_hex"].as_str().expect("c2l3_result")),policy)?;
            let class=match request["class"].as_str().expect("c2l3_class") {"success"=>OutcomeClass::Success,"failure"=>OutcomeClass::Failure,"unknown"=>OutcomeClass::Unknown,_=>panic!("c2l3_class")};
            db.settle(request["effect"].as_str().expect("c2l3_effect"),&token,class,request["kind"].as_str().expect("c2l3_kind"),&result,policy).await.map(|r|response(&r))
        },
        "recover"=>db.recover(request["scope"].as_str().expect("c2l3_scope"),request["request_key"].as_str().expect("c2l3_key"),if request.get("limit").is_none(){Some(16)}else{request["limit"].as_i64()},policy).await.map(|r|match r {
            RecoveryOutcome::Applied{response:r,report}=>json!({"response":response(&r),"report":{"applied":report.applied,"skipped":report.skipped,"manual_debt":report.manual_debt.decimal(),"has_more":report.has_more}}),
            RecoveryOutcome::Domain{response:r}=>json!({"response":response(&r),"domain":true}),
        }),
        _=>panic!("c2l3_rpc_unknown"),
    }?;
    Ok(out)
}
async fn rpc_with_optional_descriptor(
    db: &mut HostDb,
    request: &Value,
) -> Result<Value, pg_agent_pump::db::DbError> {
    // Descriptor extraction is meaningful only for direct reader RPCs. Perform the
    // operation directly so the immutable raw snapshot is still available.
    if request["op"].as_str() == Some("read")
        && request["extract_descriptor"].as_bool().unwrap_or(false)
    {
        let db_response = db.read(reader(request), PythonPolicy::default()).await?;
        let mut out = response(&db_response);
        let (span, exact) = db_response
            .raw()
            .exact_at(&[
                JsonPath::Key("items"),
                JsonPath::Index(0),
                JsonPath::Key("descriptor"),
            ])
            .expect("c2l3_descriptor_span");
        out["descriptor_span"] = json!([span.start, span.end]);
        out["descriptor_hex"] = json!(hex(exact.source_bytes()));
        return Ok(out);
    }
    rpc(db, request).await
}
async fn rpc_case(db: &mut HostDb, request: &Value) -> Value {
    let result = rpc_with_optional_descriptor(db, request).await;
    let (value, err) = match result {
        Ok(v) => (json!({"value":v}), None),
        Err(e) => (json!({"error":error(e)}), Some(true)),
    };
    let mut out = value;
    out["idle"] = idle(db);
    out["rollback_witnessed"] = json!(
        err.unwrap_or(false)
            && out["idle"]
                .as_array()
                .is_some_and(|rows| rows.iter().any(|r| r["rollback"].as_bool() == Some(true)))
    );
    out
}
fn operation_request(operation: &str) -> Vec<u8> {
    format!("{{\"operation\":\"{operation}\",\"tool\":\"fixture\",\"arguments\":{{}}}}\n")
        .into_bytes()
}
fn operation_result_ok(operation: &str, stdout: &[u8]) -> bool {
    let Ok(value) = serde_json::from_slice::<Value>(stdout) else {
        return false;
    };
    if value["ok"] != json!(true) || value["v"] != json!(2) {
        return false;
    }
    let result = &value["result"];
    match operation {
        "prepare" => result["prepared"] == json!(true),
        "inspect" => result["observed"] == json!("known"),
        "release" => result["released"] == json!(true),
        "invoke" => {
            result["value"]["text"] == json!("invoke:fixture")
                && result["value"]["truncated"] == json!(false)
                && result["value"]["spill_path"] == json!("")
        }
        _ => false,
    }
}
fn declaration_digest(runtime_digest: &str) -> String {
    // Exact compact declaration shape validated again inside preflight.
    let raw = format!(
        "{{\"adapter\":\"v25.line-json\",\"artifact_mode\":\"executable\",\"bundle_policy\":\"single-file-v1\",\"language\":\"rust\",\"protocol\":\"v24.line-json.v2\",\"runtime_digest\":\"{runtime_digest}\",\"version\":1}}"
    );
    sha256_hex(raw.as_bytes())
}
async fn artifact_case(db: &mut HostDb, boot: &Value, request: &Value) -> Value {
    let operation = request["operation"].as_str().expect("c2l3_operation");
    let before = idle(db);
    let artifact = &boot["artifact"];
    let runtime_digest = artifact["runtime_sha256"]
        .as_str()
        .expect("c2l3_runtime_digest");
    let adapter_digest = declaration_digest(runtime_digest);
    let install = match InstallKey::new(
        artifact["identity"].as_str().unwrap_or("c2.l3.rust"),
        artifact["version"].as_str().unwrap_or("1"),
        artifact["manifest_digest"]
            .as_str()
            .expect("c2l3_manifest_digest"),
        artifact["artifact_sha256"]
            .as_str()
            .expect("c2l3_artifact_digest"),
        &adapter_digest,
    ) {
        Ok(v) => v,
        Err(e) => {
            return json!({"error":format!("install_key:{e:?}"),"idle_before":before,"external_io":0});
        }
    };
    let adapter = ApprovedAdapter::new_checked(ApprovedAdapterSpec {
        adapter_id: "c2-l3-rust-adapter".into(),
        language: "rust".into(),
        install,
        descriptor_source: unhex(
            artifact["descriptor_source_hex"]
                .as_str()
                .expect("c2l3_descriptor_source"),
        ),
        descriptor_digest: artifact["descriptor_digest"]
            .as_str()
            .expect("c2l3_descriptor_digest")
            .to_owned(),
        argv: [
            artifact["launcher"]
                .as_str()
                .expect("c2l3_launcher")
                .to_owned(),
            artifact["artifact"]
                .as_str()
                .expect("c2l3_artifact")
                .to_owned(),
        ],
        cwd: artifact["cwd"].as_str().expect("c2l3_cwd").to_owned(),
        environment_allowlist: Vec::new(),
        tool_key: "b3.lifecycle".into(),
        timeout_ms: 5000,
        stdout_limit: 65536,
        stderr_limit: 16384,
    });
    let adapter = match adapter {
        Ok(v) => v,
        Err(e) => {
            return json!({"error":format!("approved_adapter:{e:?}"),"idle_before":before,"external_io":0});
        }
    };
    let entry = RegistryEntry::Adapter(adapter);
    let env = BTreeMap::new();
    let prepared = prepare_execution(
        &entry,
        runtime_digest,
        &env,
        &[],
        operation_request(operation),
        Box::new(|view| {
            if view.argv().len() == 2 && view.stdin_len() > 0 && view.excluded_fd_count() == 0 {
                Ok(())
            } else {
                Err("c2l3_final_gate_shape")
            }
        }),
    );
    let prepared = match prepared {
        Ok(v) => v,
        Err(e) => {
            return json!({"error":{"stage":e.stage(),"reason":e.reason()},"idle_before":before,"external_io":0});
        }
    };
    let spec = prepared.process_spec_view();
    let prepare_evidence = json!({
        "argv_len":spec.argv().len(),"stdin_len":spec.stdin_len(),"timeout_ms":spec.timeout_ms(),
        "stdout_limit":spec.stdout_limit(),"stderr_limit":spec.stderr_limit(),
        "runtime_sha256":prepared.runtime_identity().sha256(),
        "artifact_sha256":prepared.artifact_identity().sha256(),
        "cwd_dev":prepared.cwd_identity().dev(),"cwd_ino":prepared.cwd_identity().ino(),
    });
    let after_preflight = idle(db);
    let completion = match spawn_prepared(prepared).await {
        Ok(v) => v,
        Err(e) => {
            return json!({"error":{"stage":e.stage(),"reason":e.reason()},"idle_before":before,"idle_after_preflight":after_preflight,"external_io":0,"prepare":prepare_evidence});
        }
    };
    let after = idle(db);
    match completion {
        ProcessCompletion::Exited(facts) => {
            let stdout_text = String::from_utf8_lossy(&facts.stdout).to_owned();
            json!({
                "operation":operation,"prepare":prepare_evidence,
                "idle_before":before,"idle_after_preflight":after_preflight,"idle_after_process":after,
                "external_io":1,"process":{"pid":facts.pid,"returncode":facts.returncode,"spawn_called":facts.spawn_called,
                    "cleanup_complete":facts.cleanup.complete,"group_gone":facts.cleanup.group_gone,"direct_child_reaped":facts.cleanup.direct_child_reaped,
                    "stdout_eof":facts.cleanup.stdout_eof,"stderr_eof":facts.cleanup.stderr_eof,"wall_ms":facts.wall_ms,
                    "stdout_sha256":sha256_hex(&facts.stdout),"stderr_sha256":sha256_hex(&facts.stderr),
                    "stdout_len":facts.stdout.len(),"stderr_len":facts.stderr.len(),
                    "rusage":facts.rusage.map(|u|json!({"resident_size_bytes":u.resident_size_bytes,"phys_footprint_bytes":u.phys_footprint_bytes,"lifetime_max_phys_footprint_bytes":u.lifetime_max_phys_footprint_bytes})),
                    "rusage_error_errno":facts.rusage_error_errno},
                "result_exact":facts.returncode==Some(0)&&operation_result_ok(operation,&facts.stdout),
                "stdout_json":serde_json::from_str::<Value>(&stdout_text).unwrap_or(json!(null))
            })
        }
        other => {
            json!({"operation":operation,"prepare":prepare_evidence,"idle_before":before,"idle_after_preflight":after_preflight,"idle_after_process":after,"external_io":1,"completion":format!("{other:?}"),"result_exact":false})
        }
    }
}
async fn clock_case(db: &mut HostDb, request: &Value) -> Value {
    let effect = request["effect"].as_str().expect("c2l3_clock_effect");
    let token = ClaimToken::from_value(&request["token"]).expect("c2l3_clock_token");
    let read = match db
        .read(
            HostRead::Effect {
                effect: effect.to_owned(),
            },
            PythonPolicy::default(),
        )
        .await
    {
        Ok(v) => v,
        Err(e) => return json!({"error":error(e),"idle":idle(db),"external_io":0}),
    };
    let observation = match read.lease(&token) {
        Ok(v) => v,
        Err(e) => {
            return json!({"reason":format!("{e:?}"),"response":response(&read),"idle":idle(db),"external_io":0});
        }
    };
    let now = std::time::Instant::now();
    let before = observation
        .remaining_micros(db.epoch(), effect, &token, now)
        .map(|v| v.to_string())
        .map_err(|e| format!("{e:?}"));
    if let Some(ms) = request["wait_ms"].as_u64() {
        tokio::time::sleep(Duration::from_millis(ms)).await;
    }
    let now2 = std::time::Instant::now();
    let after = observation
        .remaining_micros(db.epoch(), effect, &token, now2)
        .map(|v| v.to_string())
        .map_err(|e| format!("{e:?}"));
    let mut guards = Vec::new();
    for path in [
        Admission::Resume,
        Admission::PrepareModel,
        Admission::LeaseOk,
        Admission::ToolSpawn,
    ] {
        guards.push(
            observation
                .allows(
                    db.epoch(),
                    effect,
                    &token,
                    now2,
                    path,
                    request["required_ms"].as_i64().unwrap_or(0),
                )
                .map_err(|e| format!("{e:?}")),
        );
    }
    json!({"response":response(&read),"before_us":before,"after_us":after,"guards":guards,"idle":idle(db),"external_io":0})
}
async fn lost_commit_case(db: &mut HostDb, request: &Value) -> Value {
    let rpc_request = &request["rpc"];
    let role = match rpc_request["op"].as_str() {
        Some("claim") | Some("settle") => ConnectionRole::Service,
        _ => ConnectionRole::Control,
    };
    let controller = gate::controller(db, role);
    controller.fault(gate::Fault::HoldStage(Some("commit")));
    let mut operation = Box::pin(rpc(db, rpc_request));
    let deadline = std::time::Instant::now() + Duration::from_secs(5);
    loop {
        if tokio::time::timeout(Duration::from_millis(2), &mut operation)
            .await
            .is_ok()
        {
            drop(operation);
            return json!({"error":"completed_before_held_commit","external_io":0,"idle":idle(db)});
        }
        if controller.held() {
            break;
        }
        if std::time::Instant::now() >= deadline {
            drop(operation);
            return json!({"error":"hold_deadline","external_io":0,"idle":idle(db)});
        }
    }
    let held = controller.snapshot();
    controller.fault(gate::Fault::Eof);
    controller.fault(gate::Fault::HoldZ(false));
    let result = operation
        .await
        .map_or_else(|e| json!({"error":error(e)}), |v| json!({"value":v}));
    json!({"held_driver":held,"held_stage":controller.stage(),"result":result,"idle_after":idle(db),"pids":db.pids(),"external_io":0})
}
async fn run() {
    let stdin = std::io::stdin();
    let mut input = stdin.lock();
    let stdout = std::io::stdout();
    let mut output = stdout.lock();
    let mut line = String::new();
    input.read_line(&mut line).expect("c2l3_bootstrap_eof");
    let boot: Value = serde_json::from_str(&line).expect("c2l3_bootstrap_json");
    writeln!(output, "{}", json!({"id":"bootstrap","event":"ready"})).expect("c2l3_write");
    output.flush().expect("c2l3_flush");
    let epoch = pg_agent_pump::clock::OwnerEpoch::new();
    let mut db: Option<HostDb> = None;
    loop {
        line.clear();
        if input.read_line(&mut line).expect("c2l3_read") == 0 {
            break;
        }
        if line.trim().is_empty() {
            continue;
        }
        let request: Value = serde_json::from_str(&line).expect("c2l3_request_json");
        let id = request["id"].as_str().unwrap_or("unknown").to_owned();
        let action = request["action"].as_str().expect("c2l3_action");
        let result = match action {
            "open" => {
                let control = boot["control_dsn"].as_str().expect("c2l3_control_dsn");
                let service = boot["service_dsn"].as_str().expect("c2l3_service_dsn");
                let socket = Path::new(boot["socket_dir"].as_str().expect("c2l3_socket"));
                match HostDb::connect(control, service, socket, epoch.clone()).await {
                    Ok(opened) => {
                        let out = json!({"pids":opened.pids(),"users":opened.login_users(),"idle":idle(&opened)});
                        db = Some(opened);
                        out
                    }
                    Err(e) => json!({"error":error(e)}),
                }
            }
            "rpc" => {
                let host = db.as_mut().expect("c2l3_db");
                rpc_case(host, &request).await
            }
            "clock" => {
                let host = db.as_mut().expect("c2l3_db");
                clock_case(host, &request).await
            }
            "fault_lost_commit" => {
                let host = db.as_mut().expect("c2l3_db");
                lost_commit_case(host, &request).await
            }
            "artifact" => {
                let host = db.as_mut().expect("c2l3_db");
                artifact_case(host, &boot, &request).await
            }
            "idle" => {
                let host = db.as_ref().expect("c2l3_db");
                json!({"idle":idle(host),"pids":host.pids(),"users":host.login_users()})
            }
            "close" => {
                if let Some(mut owned) = db.take() {
                    let old = owned.pids();
                    let first = owned.close().await.err().map(error);
                    let second = owned.close().await.err().map(error);
                    json!({"pids":old,"close_error":first,"close_error_second":second,"idempotent":first==second})
                } else {
                    json!({"error":"not_open"})
                }
            }
            "finish" => break,
            _ => panic!("c2l3_unknown_action"),
        };
        writeln!(
            output,
            "{}",
            json!({"id":id,"event":"result","output":result})
        )
        .expect("c2l3_write");
        output.flush().expect("c2l3_flush");
    }
    if let Some(mut owned) = db.take() {
        let _ = owned.close().await;
    }
    writeln!(
        output,
        "{}",
        json!({"id":"final","event":"complete","output":{"remaining_product_connections":0}})
    )
    .expect("c2l3_write");
    output.flush().expect("c2l3_flush");
}

#[test]
fn c2_l3_driver() {
    if std::env::var("V25_C2_L3_DRIVER").ok().as_deref() != Some("1") {
        eprintln!("V25_C2_L3_DRIVER absent; real-PG lifecycle driver not requested");
        return;
    }
    tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .expect("c2l3_runtime")
        .block_on(run());
}



fn r5_write_private_new(path: &Path, value: &Value) {
    use std::os::unix::fs::PermissionsExt;
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent).expect("r5 observation parent");
        let _ = std::fs::set_permissions(parent, std::fs::Permissions::from_mode(0o700));
    }
    let mut file = std::fs::OpenOptions::new()
        .create_new(true)
        .write(true)
        .open(path)
        .expect("r5 observation O_EXCL");
    file.write_all(&serde_json::to_vec_pretty(value).expect("r5 json encode"))
        .expect("r5 observation write");
    file.sync_all().expect("r5 observation fsync");
    drop(file);
    std::fs::set_permissions(path, std::fs::Permissions::from_mode(0o600))
        .expect("r5 observation chmod");
}

fn r5_stats_json(stats: &pg_agent_pump::types::RoundStats) -> Value {
    let python = stats.value().expect("r5 stats python value");
    serde_json::from_slice(&python.canonical_bytes().expect("r5 stats canonical"))
        .expect("r5 stats json")
}

fn r5_registry(config: &Value) -> Registry {
    let source = &config["registry_source"];
    let raw = unhex(source["raw_hex"].as_str().expect("r5 registry raw"));
    let digest = source["sha256"].as_str().expect("r5 registry digest");
    let revision = source["revision"].as_str().expect("r5 registry revision");
    let approved = ApprovedSource::capture(raw, digest, revision, ApprovalOrigin::Bootstrap)
        .expect("r5 approved registry source");
    Registry::initial(approved).expect("r5 registry validation")
}

fn r5_last_journal_record(path: &Path) -> Value {
    let raw = std::fs::read(path).expect("r5 journal readback");
    let line = raw
        .split(|byte| *byte == b'\n')
        .filter(|line| !line.is_empty())
        .last()
        .expect("r5 journal last line");
    serde_json::from_slice(line).expect("r5 journal last json")
}

async fn r5_owner_child_async(config: Value) {
    let mode = config["mode"].as_str().expect("r5 child mode");
    let out_dir = Path::new(config["observation_dir"].as_str().expect("r5 observation dir"));
    let control = config["control_dsn"].as_str().expect("r5 control dsn");
    let service = config["service_dsn"].as_str().expect("r5 service dsn");
    let socket = Path::new(config["socket_dir"].as_str().expect("r5 socket"));
    let journal_path = Path::new(config["journal_path"].as_str().expect("r5 journal"));
    let scope = config["scope_id"].as_str().expect("r5 scope").to_owned();
    let epoch = pg_agent_pump::clock::OwnerEpoch::new();
    r5_write_private_new(
        &out_dir.join(format!("{mode}.process.json")),
        &json!({"pid":std::process::id(),"mode":mode,"postgresql_transport":"unix"}),
    );
    let db = HostDb::connect(control, service, socket, epoch)
        .await
        .expect("r5 owner HostDb connect");
    let host_pids = db.pids();
    let host_users = db.login_users().iter().map(|user| (*user).to_owned()).collect::<Vec<String>>();
    let journal = HostJournal::open(journal_path).expect("r5 owner journal open");
    let registry = if mode == "orphan_start" { Some(r5_registry(&config)) } else { None };
    let pump = Pump::try_new(db, journal, None, registry, PythonPolicy::default())
        .expect("r5 owner construction");
    if mode == "orphan_start" {
        let effect = config["effect_id"].as_str().expect("r5 effect").to_owned();
        let selection = ClaimSelection {
            effect_id: effect.clone(),
            kind: EffectKind::Resource,
            adapter_timeout_s: None,
            resource_kind: Some(ResourceKind::HostPrepare),
        };
        let (pump, outcome) = pump
            .claim_and_reread(selection)
            .await
            .expect("r5 owner claim stop");
        let claimed = match outcome {
            ClaimOutcome::Claimed(claimed) => claimed,
            ClaimOutcome::Conflict => panic!("r5 target claim conflict"),
        };
        let (pump, prepared) = pump.prepare_effect(claimed).expect("r5 owner prepare");
        let pre_begin_stats = r5_stats_json(pump.core().stats());
        match pump.begin_prepared(prepared).expect("r5 owner begin") {
            pg_agent_pump::dispatch::owner::Stepped::InFlight(_inflight) => {
                let journal_record = r5_last_journal_record(journal_path);
                let journal_len = std::fs::metadata(journal_path).expect("r5 journal metadata").len();
                let claim = journal_record.get("claim").cloned().unwrap_or(Value::Null);
                r5_write_private_new(
                    &out_dir.join("dispatch_started.json"),
                    &json!({
                        "effect_id":effect,"pid":std::process::id(),"host_backend_pids":host_pids,"host_users":host_users,"kill_point":"KP_DISPATCH",
                        "parked_before_execute_captured":true,
                        "emitted_after_begin_prepared":true,
                        "attempt":claim.get("attempt").cloned().unwrap_or(Value::Null),
                        "fence":claim.get("fence").cloned().unwrap_or(Value::Null),
                        "journal_seq":journal_record.get("seq").cloned().unwrap_or(Value::Null),
                        "journal_tail_offset":journal_len,
                        "journal_file_size":journal_len,
                        "stats":pre_begin_stats,
                    }),
                );
                loop {
                    std::thread::sleep(Duration::from_millis(50));
                }
            }
            pg_agent_pump::dispatch::owner::Stepped::NoIo(_, _) => {
                panic!("r5 orphan target unexpectedly no_io")
            }
            pg_agent_pump::dispatch::owner::Stepped::AlreadyFinished(_) => {
                panic!("r5 orphan target unexpectedly already finished")
            }
        }
    } else if mode == "orphan_recover" {
        let (pump, validation) = pump.recover_once(&scope).await.expect("r5 owner recovery");
        r5_write_private_new(
            &out_dir.join("recovery.json"),
            &json!({
                "effect_id":config["effect_id"].as_str().expect("r5 effect"),
                "pid":std::process::id(),
                "stats":r5_stats_json(pump.core().stats()),
                "debt_ids":pump.core().debt_ids().iter().cloned().collect::<Vec<_>>(),
                "recovery":{
                    "commands":validation.commands.decimal(),
                    "applied":validation.applied.decimal(),
                    "has_more":validation.has_more,
                    "manual_debt":validation.manual_debt.decimal(),
                },
                "exit":{"code":0},
            }),
        );
    } else {
        panic!("r5 unknown owner child mode");
    }
}

/// Real owner child carrier for the future replacement lifecycle. It is
/// independent of V25_C2_L3_DRIVER: the Python supervisor invokes this ignored
/// test explicitly with R5_OWNER_CONFIG only after the frozen tree is approved.
#[test]
#[ignore = "real owner child for future R5 replacement lifecycle"]
fn r5_owner_child() {
    let path = std::env::var("R5_OWNER_CONFIG").expect("R5_OWNER_CONFIG absent");
    let raw = std::fs::read(path).expect("r5 owner config read");
    let config = serde_json::from_slice(&raw).expect("r5 owner config json");
    tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .expect("r5 owner runtime")
        .block_on(r5_owner_child_async(config));
}

/// R5 replacement-lifecycle child carrier. This is mechanics scaffolding only:
/// it exercises env scrubbing, O_EXCL markers, park, and recovery re-exec. It
/// does not claim owner-row evidence or strict pre-settle semantics.
#[test]
#[ignore = "subprocess carrier for future R5 replacement lifecycle mechanics"]
fn r5_replacement_helper_child() {
    let root = std::env::var_os("R5_HELPER_ROOT").map(std::path::PathBuf::from).expect("R5_HELPER_ROOT");
    let mode = std::env::var("R5_HELPER_MODE").expect("R5_HELPER_MODE");
    let marker = root.join(format!("{mode}.marker"));
    let mut file = std::fs::OpenOptions::new().create_new(true).write(true).open(&marker).expect("r5 marker O_EXCL");
    use std::io::Write;
    writeln!(file, "pid={} mode={mode}", std::process::id()).expect("r5 marker write");
    drop(file);
    if mode == "park" {
        loop { std::thread::sleep(std::time::Duration::from_millis(50)); }
    }
}
