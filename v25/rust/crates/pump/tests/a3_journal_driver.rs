#![cfg(feature = "gate-fake")]
//! File-based gate driver only. The product binaries remain refusal skeletons.
use pg_agent_pump::canonical::{PythonPolicy, PythonValue};
use pg_agent_pump::journal::{HostJournal, JournalText, gate};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::fs::{self, OpenOptions};
use std::io::{BufRead, BufReader, Write};
use std::os::unix::fs::{OpenOptionsExt, PermissionsExt};
use std::path::Path;
use std::time::{Duration, Instant};

fn unhex(s: &str) -> Vec<u8> {
    s.as_bytes()
        .chunks_exact(2)
        .map(|p| u8::from_str_radix(std::str::from_utf8(p).unwrap(), 16).unwrap())
        .collect()
}
fn hex(s: &[u8]) -> String {
    s.iter().map(|b| format!("{b:02x}")).collect()
}
fn byte_identity(raw: &[u8]) -> Value {
    json!({"size":raw.len(),"sha256":hex(&Sha256::digest(raw))})
}
fn points(items: Vec<JournalText>) -> Value {
    json!(items.iter().map(|s| s.codepoints()).collect::<Vec<_>>())
}
fn operation(s: &str) -> Option<&'static str> {
    [
        "parent_exists",
        "parent_stat",
        "mkdir",
        "open",
        "fchmod",
        "flock",
        "fstat",
        "seek_load",
        "read",
        "ftruncate",
        "tail_fsync",
        "initial_fsync",
        "parent_open",
        "parent_fsync",
        "parent_close",
        "seek_append",
        "write",
        "append_fsync",
        "read_back",
        "unlock",
        "close",
    ]
    .into_iter()
    .find(|v| *v == s)
}
fn error(e: pg_agent_pump::journal::JournalError) -> Value {
    json!({"error":e.class,"reason":e.reason})
}
fn event_queries(journal: &HostJournal, effect: &JournalText) -> Value {
    json!(pg_agent_pump::journal::EVENT_TYPES.iter().map(|event| json!({"event":event,"has":journal.has(event,effect),"last":journal.last(event,effect).map(|r|hex(r.raw_bytes()))})).collect::<Vec<_>>())
}
fn file_observation(path: &Path) -> Value {
    let metadata = fs::metadata(path).unwrap();
    json!({"size":metadata.len(),"modified_ns":metadata.modified().unwrap().duration_since(std::time::UNIX_EPOCH).unwrap().as_nanos().to_string(),"bytes_hex":hex(&fs::read(path).unwrap())})
}
fn snapshot(journal: &HostJournal, request: &Value) -> Value {
    let before = journal.sequence();
    let mut detached = journal.records();
    detached.clear();
    assert_eq!(journal.sequence(), before);
    let mut queries = Vec::new();
    for effect in request["query_effects"].as_array().into_iter().flatten() {
        let effect = JournalText::from_text(effect.as_str().unwrap());
        queries.push(json!({"effect":effect.codepoints(),"records":journal.records_for(&effect).iter().map(|r|hex(r.raw_bytes())).collect::<Vec<_>>(),
            "last":journal.last("dispatch_finished",&effect).map(|r|hex(r.raw_bytes())),"has":journal.has("dispatch_finished",&effect),"events":event_queries(journal,&effect)}));
    }
    let mut runs = Vec::new();
    for run in request["query_runs"].as_array().into_iter().flatten() {
        let run = JournalText::from_text(run.as_str().unwrap());
        runs.push(json!({"run":run.codepoints(),"records":journal.records_for_run(&run).iter().map(|r|hex(r.raw_bytes())).collect::<Vec<_>>()}));
    }
    // Reuse identities borrowed from loaded records, including non-scalar
    // Python strings which cannot be constructed through from_text(&str).
    let identities: Vec<_> = journal.records().iter().map(|record| {
        json!({"effect":record.effect_id().codepoints(),
            "records":journal.records_for(record.effect_id()).iter().map(|r|hex(r.raw_bytes())).collect::<Vec<_>>(),
            "events":event_queries(journal,record.effect_id()),
            "run":record.run_id().map(|r|r.codepoints()),
            "run_records":record.run_id().map(|run|journal.records_for_run(run).iter().map(|r|hex(r.raw_bytes())).collect::<Vec<_>>())})
    }).collect();
    json!({"sequence":before,"records":journal.records().iter().map(|r|hex(r.raw_bytes())).collect::<Vec<_>>(),
        "prepared":points(journal.prepared_without_dispatch()),"pending":points(journal.pending_settlements()),"unfinished":points(journal.unfinished_dispatches()),"queries":queries,"runs":runs,"identities":identities})
}
fn descriptors() -> usize {
    fs::read_dir("/dev/fd").unwrap().count()
}
fn run(request: &Value) -> Value {
    let fd_count_before = descriptors();
    let path = Path::new(request["path"].as_str().unwrap());
    let probe = gate::Probe::new();
    let mut invalid_fault = false;
    for fault in request["faults"].as_array().into_iter().flatten() {
        let action = match fault["action"].as_str().unwrap_or("") {
            "fail" => gate::Action::Fail,
            "short" => gate::Action::Short,
            "zero" => gate::Action::Zero,
            "corrupt" => gate::Action::Corrupt,
            _ => {
                invalid_fault = true;
                continue;
            }
        };
        let op = operation(fault["operation"].as_str().unwrap_or(""));
        let occurrence = fault["occurrence"]
            .as_u64()
            .and_then(|n| usize::try_from(n).ok());
        match (op, occurrence) {
            (Some(op), Some(n)) => {
                if probe.inject(op, n, action).is_err() {
                    invalid_fault = true;
                }
            }
            _ => invalid_fault = true,
        }
    }
    let mut peer_exit = None;
    if let Some(mode) = request["mkdir_peer_mode"].as_u64() {
        let parent = path.parent().unwrap().to_path_buf();
        let observed = std::sync::Arc::new(std::sync::Mutex::new(None));
        peer_exit = Some(observed.clone());
        probe.on_mkdir(move || {
            let executable = std::env::current_exe()?;
            let binary_before = byte_identity(&fs::read(&executable)?);
            let mode_before = fs::metadata(&executable)?.permissions().mode() & 0o7777;
            let argv = vec![executable.to_string_lossy().into_owned(), "--exact".to_owned(), "mkdir_peer".to_owned(), "--nocapture".to_owned()];
            let process = std::process::Command::new(&executable)
                .args(&argv[1..])
                .env("V25_A3_MKDIR_PARENT", parent)
                .env("V25_A3_MKDIR_MODE", mode.to_string())
                .stdin(std::process::Stdio::null()).stdout(std::process::Stdio::piped()).stderr(std::process::Stdio::piped()).spawn()?;
            let pid=process.id();
            let child=process.wait_with_output()?;
            let binary_after = byte_identity(&fs::read(&executable)?);
            let mode_after = fs::metadata(&executable)?.permissions().mode() & 0o7777;
            assert_eq!(binary_before,binary_after);
            *observed.lock().unwrap() = Some(json!({"argv":argv,"exit":child.status.code(),"stdout_hex":hex(&child.stdout),"stderr_hex":hex(&child.stderr),"stdout":byte_identity(&child.stdout),"stderr":byte_identity(&child.stderr),"binary_before":binary_before,"binary_after":binary_after,"mode_before":mode_before,"mode_after":mode_after,"leader_pid":pid,"leader_reaped":true,"owned_group":"inherited replay group; whole group deadline240s and cleanup recorded by harness","network_policy":"inherited; no nested initialization"}));
            if child.status.success() {
                Ok(())
            } else {
                Err(std::io::Error::other("mkdir peer failed"))
            }
        });
    }
    let opened = if invalid_fault {
        Err(pg_agent_pump::journal::JournalError {
            class: "JournalError",
            reason: "journal_fault_configuration",
        })
    } else {
        gate::open(path, probe.clone())
    };
    let mut result = match opened {
        Err(e) => json!({"open":error(e)}),
        Ok(mut journal) => {
            let initial = snapshot(&journal, request);
            let mut appends = Vec::new();
            for append in request["appends"].as_array().into_iter().flatten() {
                let payload = PythonValue::parse_utf8(
                    &unhex(append["payload_hex"].as_str().unwrap()),
                    PythonPolicy::default(),
                )
                .unwrap();
                let claim = append["claim_hex"]
                    .as_str()
                    .map(|s| PythonValue::parse_utf8(&unhex(s), PythonPolicy::default()).unwrap());
                let event = append["event"].as_str().unwrap();
                let decoded_effect = append["effect_hex"]
                    .as_str()
                    .map(|s| String::from_utf8(unhex(s)).unwrap());
                let effect = decoded_effect
                    .as_deref()
                    .unwrap_or_else(|| append["effect"].as_str().unwrap());
                let digest = append["digest"].as_str().unwrap();
                let decoded_run = append["run_hex"]
                    .as_str()
                    .map(|s| String::from_utf8(unhex(s)).unwrap());
                let run = decoded_run.as_deref().or_else(|| append["run"].as_str());
                let wrote = if append["host"].as_bool().unwrap_or(false) {
                    journal.append(event, effect, digest, &payload, run, claim.as_ref())
                } else {
                    gate::append_compatible(
                        &mut journal,
                        event,
                        effect,
                        digest,
                        &payload,
                        run,
                        claim.as_ref(),
                    )
                };
                appends.push(match wrote {
                    Ok(record) => json!({"hex":hex(record.raw_bytes())}),
                    Err(e) => error(e),
                });
            }
            let after = snapshot(&journal, request);
            let before_poison_probe = probe.trace().len();
            let poisoned = journal.poisoned();
            let poison_file_before = if poisoned {
                Some(file_observation(path))
            } else {
                None
            };
            let mut poison_errors = Vec::new();
            if poisoned {
                let payload = PythonValue::parse_utf8(b"{}", PythonPolicy::default()).unwrap();
                for _ in 0..3 {
                    poison_errors.push(error(
                        gate::append_compatible(
                            &mut journal,
                            "effect_prepared",
                            "after-poison",
                            &"0".repeat(64),
                            &payload,
                            None,
                            None,
                        )
                        .err()
                        .expect("poison accepted append"),
                    ));
                }
                assert_eq!(probe.trace().len(), before_poison_probe, "IO after poison");
            }
            let after_poison_probe = probe.trace().len();
            let poison_file_after = if poisoned {
                Some(file_observation(path))
            } else {
                None
            };
            let closed = journal.close().err().map(error);
            let after_close = probe.trace().len();
            assert!(journal.close().is_ok());
            assert_eq!(probe.trace().len(), after_close);
            let payload = PythonValue::parse_utf8(b"{}", PythonPolicy::default()).unwrap();
            let closed_append = error(
                gate::append_compatible(
                    &mut journal,
                    "effect_prepared",
                    "closed",
                    &"0".repeat(64),
                    &payload,
                    None,
                    None,
                )
                .err()
                .unwrap(),
            );
            assert_eq!(probe.trace().len(), after_close);
            json!({"open":null,"initial":initial,"after":after,"appends":appends,"poisoned":poisoned,"poison_probe_before":before_poison_probe,"poison_probe_after":after_poison_probe,"poison_errors":poison_errors,"close_error":closed,"closed_append":closed_append,"close_idempotent":true,"poison_file_before":poison_file_before,"poison_file_after":poison_file_after})
        }
    };
    result["trace"] = json!(probe.trace().iter().map(|r|json!({"operation":r.operation,"occurrence":r.occurrence,"action":format!("{:?}",r.action).to_lowercase(),"fd":r.fd,"performed":r.performed,"injected":r.injected,"return_observed":r.return_observed,"success":r.success})).collect::<Vec<_>>());
    // Probe release before this driver exits, using a different open file
    // description. This is gate observation IO, outside journal wrapper counts.
    result["live_lock_reacquired"] = json!(if path.exists() {
        let file = OpenOptions::new()
            .read(true)
            .write(true)
            .open(path)
            .unwrap();
        match rustix::fs::flock(&file, rustix::fs::FlockOperation::NonBlockingLockExclusive) {
            Ok(()) => Some(true),
            Err(rustix::io::Errno::WOULDBLOCK) => Some(false),
            Err(_) => panic!("lock release probe failed"),
        }
    } else {
        None
    });
    let peer = peer_exit.and_then(|p| p.lock().unwrap().clone());
    result["mkdir_peer_exit"] = peer.as_ref().map_or(Value::Null, |p| p["exit"].clone());
    result["mkdir_peer"] = json!(peer);
    let fd_count_after = descriptors();
    assert_eq!(
        fd_count_before, fd_count_after,
        "descriptor leaked by journal"
    );
    result["fd_count_before"] = json!(fd_count_before);
    result["fd_count_after"] = json!(fd_count_after);
    result["retained_hex"] = json!(fs::read(path).ok().map(|b| hex(&b)));
    result["mode"] = json!(
        fs::metadata(path)
            .ok()
            .map(|m| m.permissions().mode() & 0o777)
    );
    result
}
#[test]
fn mkdir_peer() {
    use std::os::unix::fs::DirBuilderExt;
    let Ok(parent) = std::env::var("V25_A3_MKDIR_PARENT") else {
        return;
    };
    let mode = std::env::var("V25_A3_MKDIR_MODE")
        .unwrap()
        .parse::<u32>()
        .unwrap();
    fs::DirBuilder::new().mode(mode).create(&parent).unwrap();
    fs::set_permissions(parent, fs::Permissions::from_mode(mode)).unwrap();
}
#[test]
fn replay() {
    let Ok(request) = std::env::var("V25_A3_REQUEST_FILE") else {
        return;
    };
    let response = std::env::var("V25_A3_RESPONSE_FILE").unwrap();
    let mut output = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(response)
        .unwrap();
    for line in BufReader::new(fs::File::open(request).unwrap()).lines() {
        let request: Value = serde_json::from_str(&line.unwrap()).unwrap();
        let result = run(&request);
        serde_json::to_writer(&mut output, &json!({"id":request["id"],"output":result})).unwrap();
        output.write_all(b"\n").unwrap();
    }
    output.sync_all().unwrap();
}
#[test]
fn lock_holder() {
    let Ok(path) = std::env::var("V25_A3_LOCK_PATH") else {
        return;
    };
    let ready = std::env::var("V25_A3_READY").unwrap();
    let release = std::env::var("V25_A3_RELEASE").unwrap();
    let mut journal = HostJournal::open(path).unwrap();
    let payload =
        PythonValue::parse_utf8(b"{\"rust_holder\":true}", PythonPolicy::default()).unwrap();
    gate::append_compatible(
        &mut journal,
        "command_prepared",
        "lock-owner",
        &"0".repeat(64),
        &payload,
        None,
        None,
    )
    .unwrap();
    let mut signal = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(ready)
        .unwrap();
    signal.write_all(b"ready").unwrap();
    signal.sync_all().unwrap();
    let deadline = Instant::now() + Duration::from_secs(15);
    while !Path::new(&release).exists() {
        assert!(Instant::now() < deadline, "lock holder deadline");
        std::thread::sleep(Duration::from_millis(10));
    }
    journal.close().unwrap();
}
