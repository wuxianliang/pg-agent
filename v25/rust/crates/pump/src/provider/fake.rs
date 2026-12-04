use std::collections::BTreeMap;
use std::fs::{self, OpenOptions};
use std::io::{Read, Write};
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::mpsc;
use std::thread;
use std::time::Duration;

use crate::provider::deadline::{Check, HelperId, LifecycleErrorKind, Mono, Phase, WriteEvidence};
use crate::provider::guard::{HelperIdentity, MainIdentity};
use crate::provider::request::PreparedCall;
use crate::provider::transport::{
    BackendOutcome, ResponseFacts, ResponseMeta, Secret, SendContext, SendUncertainty,
    TransportBackend, TransportErrorKind, TransportResult,
};

static CHILD_INSTANCE: AtomicU64 = AtomicU64::new(0);

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum FakeWrite {
    Full,
    Partial(usize),
    Zero,
    /// The child may have received bytes, but the supervising transport cannot
    /// prove what happened at the wire boundary.
    Indeterminate,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum FakeChildBehavior {
    /// The child emits the scripted stdout/stderr and exits with exit_code.
    CompleteResponse,
    /// The child exits nonzero; any emitted bytes are retained as partial
    /// response evidence but do not count as provider completion.
    NonzeroExit,
    /// The child exits cleanly without producing a provider response.
    NoOutput,
    /// The child remains alive until the deadline supervisor kills it.
    Hang,
    /// The child terminates itself with SIGTERM.
    Crash,
    /// The child emits a complete response and exits, but leaves a residual
    /// sleeper inheriting the output pipe. This models helper/clone residue:
    /// response completion and output-helper join are independent facts.
    CompleteResponseWithResidualPipe,
}

/// Deterministic fault plan for gate-fake owner-behavior tests. Every field
/// defaults to disabled; production transports do not contain this type
/// because the whole fake module is compiled only under `gate-fake`.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct FakeFaultPlan {
    /// Panic inside `TransportBackend::execute` after the deterministic child
    /// execution has been fully supervised but before outcome facts are
    /// returned. The panic unwinds the blocking execution task and exercises
    /// owner join handling with the send factually unprovable to the owner.
    pub panic_in_execute: bool,
    /// Additional completion-fact deliveries authenticated with the original
    /// ticket/epoch pair after the first authenticated completion.
    pub duplicate_authenticated_completions: u8,
    /// Stamp duplicate deliveries at deadline+1ms. This is a late duplicate
    /// after completion and must not overwrite the first authenticated fact.
    pub duplicate_completion_late: bool,
}

#[derive(Clone, PartialEq, Eq)]
pub struct FakeScript {
    pub status: u16,
    pub stdout: Vec<u8>,
    pub stderr: Vec<u8>,
    pub exit_code: i32,
    pub delay_ms: u64,
    /// If present, emit only this prefix before exit/hang. This models a
    /// partial response body while retaining the observed bytes.
    pub stdout_prefix: Option<usize>,
    pub behavior: FakeChildBehavior,
    pub write: FakeWrite,
    /// Whether the child drains stdin. Zero-write scenarios close it instead.
    pub consumes_stdin: bool,
    /// Optional scripted completion provenance. When present it is passed
    /// through ticket/epoch authentication; foreign facts are ignored and
    /// counted rather than settling the original lifecycle.
    pub completion_ticket: Option<String>,
    pub completion_driver_epoch: Option<String>,
    /// Disabled by default. This is fault injection owned by the fake
    /// transport, not a production provider behavior hook.
    pub faults: FakeFaultPlan,
}

impl std::fmt::Debug for FakeScript {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter
            .debug_struct("FakeScript")
            .field("status", &self.status)
            .field(
                "stdout",
                &format_args!("<redacted len={}>", self.stdout.len()),
            )
            .field(
                "stderr",
                &format_args!("<redacted len={}>", self.stderr.len()),
            )
            .field("exit_code", &self.exit_code)
            .field("delay_ms", &self.delay_ms)
            .field("stdout_prefix", &self.stdout_prefix)
            .field("behavior", &self.behavior)
            .field("write", &self.write)
            .field("consumes_stdin", &self.consumes_stdin)
            .field("completion_ticket", &self.completion_ticket)
            .field("completion_driver_epoch", &self.completion_driver_epoch)
            .field("faults", &self.faults)
            .finish()
    }
}

impl FakeScript {
    pub fn complete(status: u16, stdout: impl Into<Vec<u8>>) -> Self {
        Self {
            status,
            stdout: stdout.into(),
            stderr: Vec::new(),
            exit_code: 0,
            delay_ms: 0,
            stdout_prefix: None,
            behavior: FakeChildBehavior::CompleteResponse,
            write: FakeWrite::Full,
            consumes_stdin: true,
            completion_ticket: None,
            completion_driver_epoch: None,
            faults: FakeFaultPlan::default(),
        }
    }
}

pub struct FakeTransport {
    root: PathBuf,
    script: FakeScript,
}

impl std::fmt::Debug for FakeTransport {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter
            .debug_struct("FakeTransport")
            .field("root", &self.root)
            .field("script", &self.script)
            .finish()
    }
}

impl FakeTransport {
    pub fn new(root: impl Into<PathBuf>, script: FakeScript) -> Self {
        Self {
            root: root.into(),
            script,
        }
    }

    pub fn script(&self) -> &FakeScript {
        &self.script
    }
}

fn shell_quote(text: &str) -> String {
    format!("'{}'", text.replace('\'', "'\\''"))
}

fn write_private(path: &Path, bytes: &[u8]) -> std::io::Result<()> {
    let mut file = OpenOptions::new().write(true).create_new(true).open(path)?;
    file.write_all(bytes)?;
    file.sync_all()?;
    let mut permissions = file.metadata()?.permissions();
    permissions.set_mode(0o600);
    fs::set_permissions(path, permissions)?;
    Ok(())
}

fn prepare_child(root: &Path, script: &FakeScript) -> std::io::Result<(PathBuf, PathBuf)> {
    fs::create_dir_all(root)?;
    let mut permissions = fs::metadata(root)?.permissions();
    permissions.set_mode(0o700);
    fs::set_permissions(root, permissions)?;
    let instance = CHILD_INSTANCE.fetch_add(1, Ordering::Relaxed);
    let dir = root.join(format!("child-{}-{instance}", std::process::id()));
    fs::create_dir(&dir)?;
    let mut permissions = fs::metadata(&dir)?.permissions();
    permissions.set_mode(0o700);
    fs::set_permissions(&dir, permissions)?;

    let stdout_path = dir.join("stdout.bin");
    let stderr_path = dir.join("stderr.bin");
    let script_path = dir.join("child.sh");
    write_private(&stdout_path, &script.stdout)?;
    write_private(&stderr_path, &script.stderr)?;

    let stdout_q = shell_quote(&stdout_path.display().to_string());
    let stderr_q = shell_quote(&stderr_path.display().to_string());
    let emit_stdout = match script.stdout_prefix {
        Some(count) => format!("/usr/bin/head -c {count} < {stdout_q}"),
        None => format!("/bin/cat {stdout_q}"),
    };
    let delay = if script.delay_ms == 0 {
        String::new()
    } else {
        format!(
            "/bin/sleep {}.{:03}\n",
            script.delay_ms / 1000,
            script.delay_ms % 1000
        )
    };
    let drain = if script.consumes_stdin {
        "/bin/cat >/dev/null 2>/dev/null &\n"
    } else {
        ""
    };
    let action = match script.behavior {
        FakeChildBehavior::CompleteResponse => format!(
            "{emit_stdout}\n/bin/cat {stderr_q} >&2\nexit {}\n",
            script.exit_code
        ),
        FakeChildBehavior::NonzeroExit => format!(
            "{emit_stdout}\n/bin/cat {stderr_q} >&2\nexit {}\n",
            if script.exit_code == 0 {
                1
            } else {
                script.exit_code
            }
        ),
        FakeChildBehavior::NoOutput => format!("exit {}\n", script.exit_code),
        FakeChildBehavior::Hang => {
            format!("{emit_stdout}\n/bin/cat {stderr_q} >&2\nexec /bin/sleep 30\n")
        }
        FakeChildBehavior::Crash => "kill -TERM $$\n".to_owned(),
        FakeChildBehavior::CompleteResponseWithResidualPipe => format!(
            "{emit_stdout}\n/bin/cat {stderr_q} >&2\n/bin/sleep 30 &\nexit {}\n",
            script.exit_code
        ),
    };
    write_private(
        &script_path,
        format!("#!/bin/sh\n{drain}{delay}{action}").as_bytes(),
    )?;
    Ok((dir, script_path))
}

fn provider_or_pg_environment_key(key: &str) -> bool {
    let upper = key.to_ascii_uppercase();
    upper.starts_with("DEEPSEEK") || upper.starts_with("OPENAI") || upper.starts_with("PG")
}

/// Environment given to fake children. It is deterministic, contains no
/// provider/PG scoped variables, and carries only the controlled boolean
/// authorization-presence fact — never the authorization value.
pub fn sanitized_child_environment(authorization_present: bool) -> BTreeMap<String, String> {
    let mut out = BTreeMap::new();
    out.insert("PATH".to_owned(), "/usr/bin:/bin".to_owned());
    out.insert(
        "C1_AUTHORIZATION_PRESENT".to_owned(),
        if authorization_present { "1" } else { "0" }.to_owned(),
    );
    out
}

fn write_evidence_from_script(
    scripted: &FakeWrite,
    stdin_result: &Option<std::io::Result<usize>>,
) -> WriteEvidence {
    match (scripted, stdin_result) {
        (FakeWrite::Zero, _) => WriteEvidence::ZeroHttpWriteObserved,
        (FakeWrite::Indeterminate, _) => WriteEvidence::Indeterminate,
        (_, Some(Ok(0))) => WriteEvidence::ZeroHttpWriteObserved,
        (_, Some(Ok(_))) => WriteEvidence::HttpWriteObserved,
        (_, Some(Err(_))) | (_, None) => WriteEvidence::Indeterminate,
    }
}

enum PipeEvent {
    Chunk(Vec<u8>),
    Eof,
    Error,
}

fn record_helper_terminal(
    handle: &mut Option<thread::JoinHandle<()>>,
    helper: &HelperId,
    cx: &mut SendContext,
    now: &mut dyn FnMut() -> Mono,
) {
    let termination_at = now();
    cx.guard.record_helper_termination(helper, termination_at);
    if let Some(handle) = handle.take() {
        let _thread_result = handle.join();
    }
    let join_at = now();
    cx.guard.record_helper_join(helper, join_at);
}

fn drain_reader<T>(
    rx: &mpsc::Receiver<T>,
    handle: &mut Option<thread::JoinHandle<()>>,
    helper: &HelperId,
    cx: &mut SendContext,
    now: &mut dyn FnMut() -> Mono,
    done: &mut bool,
    value: &mut Option<T>,
) {
    if *done {
        return;
    }
    match rx.try_recv() {
        Ok(received) => {
            record_helper_terminal(handle, helper, cx, now);
            *value = Some(received);
            *done = true;
        }
        Err(mpsc::TryRecvError::Disconnected) => {
            record_helper_terminal(handle, helper, cx, now);
            *done = true;
        }
        Err(mpsc::TryRecvError::Empty) => {}
    }
}

#[allow(clippy::too_many_arguments)]
fn drain_stream_reader(
    rx: &mpsc::Receiver<PipeEvent>,
    handle: &mut Option<thread::JoinHandle<()>>,
    helper: &HelperId,
    cx: &mut SendContext,
    now: &mut dyn FnMut() -> Mono,
    done: &mut bool,
    bytes: &mut Vec<u8>,
    clean_eof: &mut bool,
) {
    loop {
        match rx.try_recv() {
            Ok(PipeEvent::Chunk(chunk)) => bytes.extend_from_slice(&chunk),
            Ok(PipeEvent::Eof) => {
                *clean_eof = true;
                if !*done {
                    record_helper_terminal(handle, helper, cx, now);
                    *done = true;
                }
                break;
            }
            Ok(PipeEvent::Error) => {
                if !*done {
                    record_helper_terminal(handle, helper, cx, now);
                    *done = true;
                }
                break;
            }
            Err(mpsc::TryRecvError::Disconnected) => {
                if !*done {
                    record_helper_terminal(handle, helper, cx, now);
                    *done = true;
                }
                break;
            }
            Err(mpsc::TryRecvError::Empty) => break,
        }
    }
}

struct ReaderJoinResults {
    stdin: Option<std::io::Result<usize>>,
    stdout: Vec<u8>,
    stdout_clean_eof: bool,
    stderr: Vec<u8>,
    #[allow(dead_code)]
    stderr_clean_eof: bool,
}

/// Join all child I/O helpers fairly at the owner join boundary. Polling every
/// helper during the same wait avoids a residual-pipe truthfulness gap in which
/// one helper's completed channel is never inspected because another helper
/// consumed the whole join grace. Missing helpers are finalized automatically
/// at D+J; their thread handles are detached rather than falsely joined.
#[allow(clippy::too_many_arguments)]
fn join_readers(
    stdin_rx: mpsc::Receiver<std::io::Result<usize>>,
    stdin_handle: thread::JoinHandle<()>,
    stdin_helper: &HelperId,
    stdout_rx: mpsc::Receiver<PipeEvent>,
    stdout_handle: thread::JoinHandle<()>,
    stdout_helper: &HelperId,
    stderr_rx: mpsc::Receiver<PipeEvent>,
    stderr_handle: thread::JoinHandle<()>,
    stderr_helper: &HelperId,
    cx: &mut SendContext,
    now: &mut dyn FnMut() -> Mono,
) -> ReaderJoinResults {
    let join_deadline = cx.guard.join_deadline();
    let mut stdin_handle = Some(stdin_handle);
    let mut stdout_handle = Some(stdout_handle);
    let mut stderr_handle = Some(stderr_handle);
    let mut stdin_done = false;
    let mut stdout_done = false;
    let mut stderr_done = false;
    let mut stdin_value = None;
    let mut stdout_value = Vec::new();
    let mut stderr_value = Vec::new();
    let mut stdout_clean_eof = false;
    let mut stderr_clean_eof = false;

    loop {
        let at = now();
        if at > join_deadline {
            cx.guard.finalize(at);
            break;
        }
        drain_reader(
            &stdin_rx,
            &mut stdin_handle,
            stdin_helper,
            cx,
            now,
            &mut stdin_done,
            &mut stdin_value,
        );
        drain_stream_reader(
            &stdout_rx,
            &mut stdout_handle,
            stdout_helper,
            cx,
            now,
            &mut stdout_done,
            &mut stdout_value,
            &mut stdout_clean_eof,
        );
        drain_stream_reader(
            &stderr_rx,
            &mut stderr_handle,
            stderr_helper,
            cx,
            now,
            &mut stderr_done,
            &mut stderr_value,
            &mut stderr_clean_eof,
        );
        if stdin_done && stdout_done && stderr_done {
            break;
        }
        if at >= join_deadline {
            cx.guard.finalize(at);
            break;
        }
        let remaining_ms = join_deadline.as_millis().saturating_sub(at.as_millis());
        thread::sleep(Duration::from_millis(remaining_ms.min(1)));
    }
    ReaderJoinResults {
        stdin: stdin_value,
        stdout: stdout_value,
        stdout_clean_eof,
        stderr: stderr_value,
        stderr_clean_eof,
    }
}

fn completion_fact_json(fact: crate::provider::deadline::CompletionFact) -> String {
    match fact {
        crate::provider::deadline::CompletionFact::Absent => "{\"kind\":\"absent\"}".to_owned(),
        crate::provider::deadline::CompletionFact::Timely { at } => {
            format!("{{\"kind\":\"timely\",\"at_ms\":{}}}", at.as_millis())
        }
        crate::provider::deadline::CompletionFact::Late { at } => {
            format!("{{\"kind\":\"late\",\"at_ms\":{}}}", at.as_millis())
        }
    }
}

fn write_completion_replay_witness(root: &Path, events: &[(String, String, bool, bool)]) {
    if events.is_empty() {
        return;
    }
    let replay_count = events.len();
    let events = events
        .iter()
        .map(|(before, after, authenticated, unchanged)| {
            format!(
                "{{\"before\":{before},\"after\":{after},\"authenticated\":{authenticated},\"unchanged\":{unchanged}}}"
            )
        })
        .collect::<Vec<_>>()
        .join(",");
    let bytes = format!(
        "{{\"seam\":\"od5-gate-fake-authenticated-completion-replay\",\"replays_recorded\":{replay_count},\"events\":[{events}]}}"
    )
    .into_bytes();
    let _ = write_private(&root.join("od5-completion-replay.json"), &bytes);
}

impl TransportBackend for FakeTransport {
    fn execute(
        &mut self,
        call: &PreparedCall,
        cx: &mut SendContext,
        secret: &Secret,
        now: &mut dyn FnMut() -> Mono,
    ) -> BackendOutcome {
        for phase in [Phase::Resolve, Phase::Connect, Phase::Tls, Phase::Write] {
            if cx.guard.check(phase, now()) == Check::Expired {
                return BackendOutcome {
                    result: TransportResult::DeadlineExceeded,
                    response: ResponseFacts::default(),
                    write_evidence: WriteEvidence::ZeroHttpWriteObserved,
                    uncertainty: SendUncertainty::DeadlineExpired,
                    wall_ms: 0,
                    authorization_present: secret.present(),
                };
            }
        }

        let (child_dir, script_path) = match prepare_child(&self.root, &self.script) {
            Ok(paths) => paths,
            Err(_) => {
                let at = now();
                cx.guard
                    .record_error(Phase::Read, LifecycleErrorKind::Backend, at);
                return BackendOutcome {
                    result: TransportResult::TransportError {
                        kind: TransportErrorKind::Backend,
                    },
                    response: ResponseFacts::default(),
                    write_evidence: WriteEvidence::Indeterminate,
                    uncertainty: SendUncertainty::TransportError,
                    wall_ms: 0,
                    authorization_present: secret.present(),
                };
            }
        };
        let _keep_child_dir_evidence = child_dir;

        let mut command = Command::new("/bin/sh");
        command
            .arg(&script_path)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .env_clear();
        for (key, value) in sanitized_child_environment(secret.present()) {
            command.env(key, value);
        }

        let mut child = match command.spawn() {
            Ok(child) => child,
            Err(_) => {
                let at = now();
                cx.guard
                    .record_error(Phase::Read, LifecycleErrorKind::Backend, at);
                return BackendOutcome {
                    result: TransportResult::TransportError {
                        kind: TransportErrorKind::Backend,
                    },
                    response: ResponseFacts::default(),
                    write_evidence: WriteEvidence::Indeterminate,
                    uncertainty: SendUncertainty::TransportError,
                    wall_ms: 0,
                    authorization_present: secret.present(),
                };
            }
        };
        cx.guard
            .register_main(MainIdentity::from(format!("fake-child-{}", child.id())));

        let stdin_helper = HelperId::from("fake-stdin");
        let stdout_helper = HelperId::from("fake-stdout");
        let stderr_helper = HelperId::from("fake-stderr");
        cx.guard.register_helper(
            stdin_helper.clone(),
            HelperIdentity::from("fake-stdin-writer"),
        );
        cx.guard.register_helper(
            stdout_helper.clone(),
            HelperIdentity::from("fake-stdout-reader"),
        );
        cx.guard.register_helper(
            stderr_helper.clone(),
            HelperIdentity::from("fake-stderr-reader"),
        );

        let write_plan = self.script.write.clone();
        let request_bytes = call.request_bytes.clone();
        let mut stdin = child.stdin.take().expect("piped stdin");
        let (stdin_tx, stdin_rx) = mpsc::channel();
        let stdin_handle = thread::spawn(move || {
            let result = match write_plan {
                FakeWrite::Zero => Ok(0),
                FakeWrite::Partial(count) => {
                    let count = count.min(request_bytes.len());
                    stdin
                        .write_all(&request_bytes[..count])
                        .and_then(|_| stdin.flush())
                        .map(|_| count)
                }
                FakeWrite::Full | FakeWrite::Indeterminate => stdin
                    .write_all(&request_bytes)
                    .and_then(|_| stdin.flush())
                    .map(|_| request_bytes.len()),
            };
            let _ = stdin_tx.send(result);
        });

        let mut stdout_pipe = child.stdout.take().expect("piped stdout");
        let (stdout_tx, stdout_rx) = mpsc::channel();
        let stdout_handle = thread::spawn(move || {
            let mut chunk = [0_u8; 8192];
            loop {
                match stdout_pipe.read(&mut chunk) {
                    Ok(0) => {
                        let _ = stdout_tx.send(PipeEvent::Eof);
                        break;
                    }
                    Ok(amount) => {
                        if stdout_tx
                            .send(PipeEvent::Chunk(chunk[..amount].to_vec()))
                            .is_err()
                        {
                            break;
                        }
                    }
                    Err(_) => {
                        let _ = stdout_tx.send(PipeEvent::Error);
                        break;
                    }
                }
            }
        });
        let mut stderr_pipe = child.stderr.take().expect("piped stderr");
        let (stderr_tx, stderr_rx) = mpsc::channel();
        let stderr_handle = thread::spawn(move || {
            let mut chunk = [0_u8; 8192];
            loop {
                match stderr_pipe.read(&mut chunk) {
                    Ok(0) => {
                        let _ = stderr_tx.send(PipeEvent::Eof);
                        break;
                    }
                    Ok(amount) => {
                        if stderr_tx
                            .send(PipeEvent::Chunk(chunk[..amount].to_vec()))
                            .is_err()
                        {
                            break;
                        }
                    }
                    Err(_) => {
                        let _ = stderr_tx.send(PipeEvent::Error);
                        break;
                    }
                }
            }
        });

        if cx.guard.check(Phase::Read, now()) == Check::Expired {
            let kill_at = now();
            let kill_ok = child.kill().is_ok();
            cx.guard.record_shutdown(Phase::Read, kill_at, kill_ok);
        }
        let scripted_complete = matches!(
            self.script.behavior,
            FakeChildBehavior::CompleteResponse
                | FakeChildBehavior::CompleteResponseWithResidualPipe
        );
        let mut completion_recorded = false;
        let mut exited = None;
        loop {
            let at = now();
            match child.try_wait() {
                Ok(Some(status)) => {
                    cx.guard.record_main_termination(at);
                    cx.guard.record_main_join(now());
                    if scripted_complete && status.code() == Some(self.script.exit_code) {
                        let first_completion_authenticated = if let (Some(ticket), Some(epoch)) = (
                            self.script.completion_ticket.as_deref(),
                            self.script.completion_driver_epoch.as_deref(),
                        ) {
                            cx.guard
                                .record_completion_for(
                                    &crate::provider::deadline::TicketId::from(ticket),
                                    &crate::provider::deadline::DriverEpoch::from(epoch),
                                    at,
                                )
                                .is_some()
                        } else {
                            let _ = cx.guard.record_completion(at);
                            true
                        };
                        completion_recorded = true;

                        if first_completion_authenticated
                            && self.script.faults.duplicate_authenticated_completions > 0
                        {
                            let mut replay_events = Vec::new();
                            for _ in 0..self.script.faults.duplicate_authenticated_completions {
                                let before = cx.guard.lifecycle().completion;
                                let replay_at = if self.script.faults.duplicate_completion_late {
                                    cx.guard.deadline().saturating_add_ms(1)
                                } else {
                                    at
                                };
                                let ticket = cx.guard.original_ticket().clone();
                                let epoch = cx.guard.driver_epoch().clone();
                                let authenticated = cx
                                    .guard
                                    .record_completion_for(&ticket, &epoch, replay_at)
                                    .is_some();
                                let after = cx.guard.lifecycle().completion;
                                replay_events.push((
                                    completion_fact_json(before),
                                    completion_fact_json(after),
                                    authenticated,
                                    before == after,
                                ));
                            }
                            write_completion_replay_witness(&self.root, &replay_events);
                        }
                    }
                    exited = Some(status);
                    break;
                }
                Ok(None) => {
                    if cx.guard.check(Phase::BodyBuffer, at) == Check::Expired {
                        let kill_at = now();
                        let kill_ok = child.kill().is_ok();
                        cx.guard
                            .record_shutdown(Phase::BodyBuffer, kill_at, kill_ok);
                        let _ = child.wait();
                        let termination_at = now();
                        cx.guard.record_main_termination(termination_at);
                        cx.guard.record_main_join(now());
                        break;
                    }
                    thread::sleep(Duration::from_millis(1));
                }
                Err(_) => {
                    cx.guard
                        .record_error(Phase::Read, LifecycleErrorKind::Backend, at);
                    break;
                }
            }
        }

        let reader_results = join_readers(
            stdin_rx,
            stdin_handle,
            &stdin_helper,
            stdout_rx,
            stdout_handle,
            &stdout_helper,
            stderr_rx,
            stderr_handle,
            &stderr_helper,
            cx,
            now,
        );
        let stdin_result = reader_results.stdin;
        let stdout = reader_results.stdout;
        let stdout_clean_eof = reader_results.stdout_clean_eof;
        let _stderr = reader_results.stderr;
        let observed_at = now();

        let write_evidence = write_evidence_from_script(&self.script.write, &stdin_result);
        cx.guard.record_write_evidence(write_evidence);

        let mut result = TransportResult::TransportError {
            kind: TransportErrorKind::Backend,
        };
        let response: ResponseFacts;
        if scripted_complete
            && completion_recorded
            && exited.is_some_and(|status| status.code() == Some(self.script.exit_code))
        {
            result = TransportResult::Completed;
            response = ResponseFacts {
                status: Some(self.script.status),
                bytes: stdout,
                complete_body: self.script.stdout_prefix.is_none() && stdout_clean_eof,
                metadata: ResponseMeta::default(),
            };
        } else if self.script.behavior == FakeChildBehavior::Hang
            && cx.guard.lifecycle().expired_at_phase.is_some()
        {
            result = TransportResult::DeadlineExceeded;
            response = ResponseFacts {
                status: Some(self.script.status),
                bytes: stdout,
                complete_body: false,
                metadata: ResponseMeta::default(),
            };
        } else {
            cx.guard
                .record_error(Phase::Read, LifecycleErrorKind::Backend, observed_at);
            response = ResponseFacts {
                status: if stdout.is_empty() {
                    None
                } else {
                    Some(self.script.status)
                },
                bytes: stdout,
                complete_body: false,
                metadata: ResponseMeta::default(),
            };
        }
        if self.script.faults.panic_in_execute {
            panic!("od5 gate-fake controlled execute panic");
        }
        BackendOutcome {
            result,
            response,
            write_evidence,
            uncertainty: SendUncertainty::Certain,
            wall_ms: 0,
            authorization_present: secret.present(),
        }
    }
}

fn hex_encode(bytes: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut out = String::with_capacity(bytes.len() * 2);
    for byte in bytes {
        out.push(HEX[(byte >> 4) as usize] as char);
        out.push(HEX[(byte & 15) as usize] as char);
    }
    out
}

fn base64_encode(bytes: &[u8]) -> String {
    const ALPHABET: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::new();
    for chunk in bytes.chunks(3) {
        let a = chunk[0] as u32;
        let b = chunk.get(1).copied().unwrap_or(0) as u32;
        let c = chunk.get(2).copied().unwrap_or(0) as u32;
        let bits = (a << 16) | (b << 8) | c;
        out.push(ALPHABET[((bits >> 18) & 63) as usize] as char);
        out.push(ALPHABET[((bits >> 12) & 63) as usize] as char);
        out.push(if chunk.len() > 1 {
            ALPHABET[((bits >> 6) & 63) as usize] as char
        } else {
            '='
        });
        out.push(if chunk.len() > 2 {
            ALPHABET[(bits & 63) as usize] as char
        } else {
            '='
        });
    }
    out
}

#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct SecretScan {
    pub artifact_count: usize,
    pub controlled_injection_present: bool,
    pub environment_leaks: Vec<String>,
    pub matches: Vec<(String, &'static str)>,
    pub sentinel_present: bool,
    pub stripped_environment_keys: Vec<String>,
}

/// Oracle-equivalent sentinel scan used by fake-chain evidence checks. The
/// scanner is intentionally separate from transport execution so positive
/// controls can prove detection while the real chain remains negative.
pub fn scan_secret_boundaries(
    sentinel: &str,
    artifacts: &[(String, Vec<u8>)],
    environment: &BTreeMap<String, String>,
) -> SecretScan {
    let secret = sentinel.as_bytes();
    let needles = [
        ("raw", sentinel.to_owned()),
        ("hex", hex_encode(secret)),
        ("base64", base64_encode(secret)),
    ];
    let mut scan = SecretScan {
        artifact_count: artifacts.len(),
        ..SecretScan::default()
    };
    for (name, bytes) in artifacts {
        let text = String::from_utf8_lossy(bytes);
        for (encoding, needle) in &needles {
            if !needle.is_empty() && text.contains(needle) {
                scan.matches.push((name.clone(), encoding));
            }
        }
    }
    for (key, value) in environment {
        if key == "PG_AGENT_C1_SENTINEL_SECRET" && value == sentinel {
            scan.controlled_injection_present = true;
            continue;
        }
        if provider_or_pg_environment_key(key) {
            scan.stripped_environment_keys.push(key.clone());
        }
        if needles
            .iter()
            .any(|(_, needle)| !needle.is_empty() && value.contains(needle))
        {
            scan.environment_leaks.push(key.clone());
        }
    }
    scan.environment_leaks.sort();
    scan.stripped_environment_keys.sort();
    scan.sentinel_present = !scan.matches.is_empty() || !scan.environment_leaks.is_empty();
    scan
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::canonical::{PythonPolicy, PythonValue};
    use crate::journal::{HostJournal, JournalText};
    use crate::provider::deadline::{
        CompletionFact, DeadlineLedger, DriverEpoch, LifecycleErrorKind, TicketId,
    };
    use crate::provider::guard::DeadlineGuard;
    use crate::provider::interpret::{ProviderOutcomeClass, interpret};
    use crate::provider::request::{AdapterConfig, build};
    use crate::provider::transport::{send, shared_monotonic_deadline_after};
    use crate::provider::tz::At;
    use crate::types::DispatchOutcome;
    use sha2::{Digest, Sha256};

    fn parse_python(value: &serde_json::Value) -> PythonValue {
        PythonValue::parse_utf8(
            serde_json::to_vec(value).unwrap().as_slice(),
            PythonPolicy::default(),
        )
        .unwrap()
    }

    fn prepared_empty() -> PreparedCall {
        let effect = parse_python(&serde_json::json!({
            "request":{
                "cause":"start",
                "input":{"messages":[{"role":"user","content":"x"}]},
                "reserve":{"tokens":10000}
            }
        }));
        build(
            &effect,
            &[],
            &[],
            &AdapterConfig {
                credentials_present: true,
                body_byte_ceiling: None,
                timeout_s: 30.0,
            },
        )
        .unwrap()
    }

    fn scratch(name: &str) -> PathBuf {
        let mut path = std::env::temp_dir();
        path.push(format!(
            "pg-agent-c1-fake-{name}-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        path
    }

    fn context(deadline_ms: u64) -> SendContext {
        SendContext::new(DeadlineGuard::new(
            shared_monotonic_deadline_after(Duration::from_millis(deadline_ms)),
            TicketId::from("ticket-fake"),
            DriverEpoch::from("epoch-fake"),
        ))
    }

    fn run_fake(
        script: FakeScript,
        deadline_ms: u64,
        name: &str,
    ) -> (crate::provider::transport::TransportFacts, PathBuf) {
        let root = scratch(name);
        let mut backend = FakeTransport::new(&root, script);
        let mut cx = context(deadline_ms);
        let secret = Secret::new("sentinel-never-visible");
        let (call, facts) = send(prepared_empty(), &mut cx, &mut backend, &secret);
        assert!(!call.request_bytes.is_empty());
        (facts, root)
    }

    #[test]
    fn fake_clean_completion_is_real_subprocess_and_preserves_response() {
        let (facts, root) = run_fake(
            FakeScript::complete(200, br#"{"ok":true}"#.to_vec()),
            5_000,
            "clean",
        );
        assert_eq!(facts.result, TransportResult::Completed);
        assert_eq!(facts.uncertainty, SendUncertainty::Certain);
        assert_eq!(facts.response.bytes, br#"{"ok":true}"#);
        assert!(facts.response.complete_body);
        assert!(facts.lifecycle.main_registered);
        assert!(facts.lifecycle.handle_facts_complete());
        assert!(facts.lifecycle.release_allowed());
        assert!(
            root.join(format!("child-{}", std::process::id())).exists()
                || fs::read_dir(&root).unwrap().next().is_some()
        );

        let mut artifacts = Vec::new();
        for child in fs::read_dir(&root).unwrap() {
            let child = child.unwrap().path();
            if child.is_dir() {
                for artifact in fs::read_dir(child).unwrap() {
                    let artifact = artifact.unwrap().path();
                    artifacts.push((
                        artifact.file_name().unwrap().to_string_lossy().into_owned(),
                        fs::read(artifact).unwrap(),
                    ));
                }
            }
        }
        let scan = scan_secret_boundaries("sentinel-never-visible", &artifacts, &BTreeMap::new());
        assert!(!scan.sentinel_present);
        assert!(scan.matches.is_empty());
    }

    #[test]
    fn fake_nonzero_exit_and_malformed_output_are_distinct() {
        let mut script = FakeScript::complete(200, b"not-json".to_vec());
        script.behavior = FakeChildBehavior::NonzeroExit;
        script.exit_code = 7;
        let (facts, _) = run_fake(script, 5_000, "nonzero");
        assert!(matches!(
            facts.result,
            TransportResult::TransportError {
                kind: TransportErrorKind::Backend
            }
        ));
        assert_eq!(facts.response.bytes, b"not-json");
        assert!(!facts.response.complete_body);

        let malformed = FakeScript::complete(200, b"not-json".to_vec());
        let (facts, _) = run_fake(malformed, 5_000, "malformed");
        assert_eq!(facts.result, TransportResult::Completed);
        assert_eq!(facts.response.bytes, b"not-json");
        assert!(facts.response.complete_body);
    }

    #[test]
    fn fake_no_output_crash_partial_output_and_zero_write_are_modeled() {
        let mut no_output = FakeScript::complete(200, Vec::new());
        no_output.behavior = FakeChildBehavior::NoOutput;
        let (facts, _) = run_fake(no_output, 5_000, "no-output");
        assert!(matches!(
            facts.result,
            TransportResult::TransportError { .. }
        ));
        assert!(facts.response.bytes.is_empty());

        let mut crash = FakeScript::complete(200, b"x".to_vec());
        crash.behavior = FakeChildBehavior::Crash;
        let (facts, _) = run_fake(crash, 5_000, "crash");
        assert!(matches!(
            facts.result,
            TransportResult::TransportError { .. }
        ));

        let mut partial = FakeScript::complete(200, b"abcdef".to_vec());
        partial.stdout_prefix = Some(3);
        partial.behavior = FakeChildBehavior::NonzeroExit;
        let (facts, _) = run_fake(partial, 5_000, "partial-output");
        assert_eq!(facts.response.bytes, b"abc");
        assert!(!facts.response.complete_body);

        let mut zero = FakeScript::complete(200, b"{}".to_vec());
        zero.write = FakeWrite::Zero;
        zero.consumes_stdin = false;
        let (facts, _) = run_fake(zero, 5_000, "zero-write");
        assert_eq!(
            facts.lifecycle.write_evidence,
            WriteEvidence::ZeroHttpWriteObserved
        );
    }

    #[test]
    fn fake_partial_and_indeterminate_write_evidence_are_distinct() {
        let mut partial_write = FakeScript::complete(200, b"{}".to_vec());
        partial_write.write = FakeWrite::Partial(1);
        let (facts, _) = run_fake(partial_write, 5_000, "partial-write");
        assert_eq!(
            facts.lifecycle.write_evidence,
            WriteEvidence::HttpWriteObserved
        );

        let mut indeterminate = FakeScript::complete(200, b"{}".to_vec());
        indeterminate.write = FakeWrite::Indeterminate;
        let (facts, _) = run_fake(indeterminate, 5_000, "indeterminate-write");
        assert_eq!(facts.lifecycle.write_evidence, WriteEvidence::Indeterminate);
    }

    #[test]
    fn fake_write_errors_and_unknown_helper_outcomes_are_never_false_zero() {
        let error = Some(Err(std::io::Error::new(
            std::io::ErrorKind::BrokenPipe,
            "closed",
        )));
        assert_eq!(
            write_evidence_from_script(&FakeWrite::Full, &error),
            WriteEvidence::Indeterminate
        );
        assert_eq!(
            write_evidence_from_script(&FakeWrite::Partial(1), &error),
            WriteEvidence::Indeterminate
        );
        assert_eq!(
            write_evidence_from_script(&FakeWrite::Full, &None),
            WriteEvidence::Indeterminate
        );
        assert_eq!(
            write_evidence_from_script(&FakeWrite::Zero, &None),
            WriteEvidence::ZeroHttpWriteObserved
        );
        assert_eq!(
            write_evidence_from_script(&FakeWrite::Full, &Some(Ok(0))),
            WriteEvidence::ZeroHttpWriteObserved
        );
        assert_eq!(
            write_evidence_from_script(&FakeWrite::Partial(1), &Some(Ok(1))),
            WriteEvidence::HttpWriteObserved
        );
    }

    #[test]
    fn fake_foreign_completion_fact_is_ignored_and_counted() {
        let root = scratch("foreign-completion");
        let mut script = FakeScript::complete(200, br#"{"ok":true}"#.to_vec());
        script.completion_ticket = Some("ticket-old".to_owned());
        script.completion_driver_epoch = Some("epoch-fake".to_owned());
        let mut backend = FakeTransport::new(&root, script);
        let mut cx = context(5_000);
        let secret = Secret::new("sentinel-never-visible");
        let (_, facts) = send(prepared_empty(), &mut cx, &mut backend, &secret);
        assert!(matches!(
            facts.result,
            TransportResult::TransportError {
                kind: TransportErrorKind::Backend
            }
        ));
        assert_eq!(facts.uncertainty, SendUncertainty::BackendContradiction);
        assert_eq!(facts.response.bytes, br#"{"ok":true}"#);
        assert_eq!(facts.lifecycle.completion, CompletionFact::Absent);
        assert_eq!(facts.lifecycle.foreign_facts_ignored, 1);
        assert!(!facts.lifecycle.terminal());
    }

    #[test]
    fn fake_residual_pipe_leaves_helper_join_unconfirmed_and_join_timeout_is_terminal() {
        let root = scratch("residual-pipe");
        let mut script = FakeScript::complete(200, br#"{"ok":true}"#.to_vec());
        script.behavior = FakeChildBehavior::CompleteResponseWithResidualPipe;
        let mut backend = FakeTransport::new(&root, script);
        let mut cx = context(250);
        let secret = Secret::new("sentinel-never-visible");
        let (_, facts) = send(prepared_empty(), &mut cx, &mut backend, &secret);
        assert_eq!(facts.result, TransportResult::DeadlineExceeded);
        assert_eq!(facts.uncertainty, SendUncertainty::JoinTimeout);
        assert_eq!(facts.response.bytes, br#"{"ok":true}"#);
        assert!(!facts.response.complete_body);
        assert!(!facts.lifecycle.missing_confirmations.is_empty());
        assert!(matches!(
            facts.lifecycle.completion,
            CompletionFact::Timely { .. }
        ));
        assert!(
            facts
                .lifecycle
                .joins
                .contains_key(&HelperId::from("fake-stdin"))
        );
        assert!(
            !facts
                .lifecycle
                .joins
                .contains_key(&HelperId::from("fake-stdout"))
        );
        assert!(
            !facts
                .lifecycle
                .joins
                .contains_key(&HelperId::from("fake-stderr"))
        );
        assert!(facts.lifecycle.join_timeout);
        assert!(facts.lifecycle.process_exit_required());
        assert!(!facts.lifecycle.release_allowed());
        assert!(cx.guard.lifecycle().join_timeout);
    }

    #[test]
    fn fake_delayed_completion_and_clean_eof_are_real_subprocess_facts() {
        let mut script = FakeScript::complete(200, br#"{"delayed":true}"#.to_vec());
        script.delay_ms = 20;
        let (facts, _) = run_fake(script, 500, "delayed-completion");
        assert_eq!(facts.result, TransportResult::Completed);
        assert!(matches!(
            facts.lifecycle.completion,
            CompletionFact::Timely { .. }
        ));
        assert_eq!(facts.response.bytes, br#"{"delayed":true}"#);
        assert!(facts.response.complete_body);
        assert!(facts.lifecycle.handle_facts_complete());
    }

    #[test]
    fn fake_hang_deadline_kills_child_and_joins_readers() {
        let mut script = FakeScript::complete(200, b"partial".to_vec());
        script.behavior = FakeChildBehavior::Hang;
        script.stdout_prefix = Some(3);
        let (facts, _) = run_fake(script, 500, "hang");
        assert_eq!(facts.result, TransportResult::DeadlineExceeded);
        assert_eq!(facts.response.bytes, b"par");
        assert!(!facts.response.complete_body);
        assert!(facts.lifecycle.terminal());
        assert!(!facts.lifecycle.shutdowns.is_empty());
        assert!(facts.lifecycle.handle_facts_complete());
    }

    #[test]
    fn fake_script_debug_redacts_stdout_and_stderr_bytes() {
        let mut script = FakeScript::complete(200, b"stdout-secret".to_vec());
        script.stderr = b"stderr-secret".to_vec();
        let debug = format!("{script:?}");
        assert!(!debug.contains("stdout-secret"));
        assert!(!debug.contains("stderr-secret"));
        assert!(debug.contains("<redacted len=13>"));
        assert!(debug.contains("<redacted len=13>"));
    }

    #[test]
    fn environment_is_sanitized_and_secret_never_becomes_child_visible() {
        unsafe {
            std::env::set_var("DEEPSEEK_API_KEY", "provider-value");
            std::env::set_var("PGPASSWORD", "pg-value");
            std::env::set_var("PG_AGENT_C1_SENTINEL_SECRET", "sentinel");
        }
        let env = sanitized_child_environment(true);
        assert!(!env.contains_key("DEEPSEEK_API_KEY"));
        assert!(!env.contains_key("PGPASSWORD"));
        assert!(!env.contains_key("PG_AGENT_C1_SENTINEL_SECRET"));
        assert_eq!(env.get("C1_AUTHORIZATION_PRESENT"), Some(&"1".to_owned()));
        assert_eq!(env.get("PATH"), Some(&"/usr/bin:/bin".to_owned()));
        assert_eq!(env.len(), 2);
        assert!(!env.values().any(|value| value == "sentinel"));
        unsafe {
            std::env::remove_var("DEEPSEEK_API_KEY");
            std::env::remove_var("PGPASSWORD");
            std::env::remove_var("PG_AGENT_C1_SENTINEL_SECRET");
        }
    }

    fn needles(sentinel: &str) -> [String; 3] {
        [
            sentinel.to_owned(),
            hex_encode(sentinel.as_bytes()),
            base64_encode(sentinel.as_bytes()),
        ]
    }

    #[test]
    fn all_10_secret_boundary_controls_match_reference_scan() {
        const CONTROLS: &str = include_str!("../../../../../tests/fixtures/c1_controls.json");
        let controls: serde_json::Value = serde_json::from_str(CONTROLS).unwrap();
        let mut covered = 0;
        for case in controls["cases"].as_array().unwrap() {
            if case["family"].as_str() != Some("SECRET-BOUNDARIES") {
                continue;
            }
            covered += 1;
            let input = &case["input"];
            let sentinel = input["sentinel"].as_str().unwrap();
            let artifacts = input["artifacts"]
                .as_array()
                .unwrap()
                .iter()
                .map(|artifact| {
                    let bytes = if let Some(hex) = artifact.get("text_hex") {
                        (0..hex.as_str().unwrap().len())
                            .step_by(2)
                            .map(|at| {
                                u8::from_str_radix(&hex.as_str().unwrap()[at..at + 2], 16).unwrap()
                            })
                            .collect()
                    } else {
                        artifact
                            .get("text")
                            .and_then(|text| text.as_str())
                            .unwrap_or("")
                            .as_bytes()
                            .to_vec()
                    };
                    (artifact["name"].as_str().unwrap().to_owned(), bytes)
                })
                .collect::<Vec<_>>();
            let environment = input["environment"]
                .as_object()
                .unwrap()
                .iter()
                .map(|(key, value)| (key.clone(), value.as_str().unwrap().to_owned()))
                .collect();
            let actual = scan_secret_boundaries(sentinel, &artifacts, &environment);
            let expect = &case["expect"];
            let expected_matches = expect
                .get("matches")
                .and_then(|matches| matches.as_array())
                .cloned()
                .unwrap_or_default()
                .iter()
                .map(|item| {
                    (
                        item["artifact"].as_str().unwrap().to_owned(),
                        match item["encoding"].as_str().unwrap() {
                            "raw" => "raw",
                            "hex" => "hex",
                            "base64" => "base64",
                            other => panic!("unknown encoding {other}"),
                        },
                    )
                })
                .collect::<Vec<_>>();
            assert_eq!(actual.matches, expected_matches, "{}", case["id"]);
            assert_eq!(
                actual.sentinel_present,
                expect["sentinel_present"].as_bool().unwrap(),
                "{}",
                case["id"]
            );
            if let Some(keys) = expect.get("stripped_environment_keys") {
                assert_eq!(
                    actual.stripped_environment_keys,
                    keys.as_array()
                        .unwrap()
                        .iter()
                        .map(|key| key.as_str().unwrap().to_owned())
                        .collect::<Vec<_>>()
                );
            }
            if let Some(keys) = expect.get("environment_leaks") {
                assert_eq!(
                    actual.environment_leaks,
                    keys.as_array()
                        .unwrap()
                        .iter()
                        .map(|key| key.as_str().unwrap().to_owned())
                        .collect::<Vec<_>>()
                );
            }
        }
        assert_eq!(covered, 10);
        let [raw, hex, base64] = needles("sentinel");
        assert_eq!(raw, "sentinel");
        assert_eq!(hex, hex_encode(raw.as_bytes()));
        assert_eq!(base64, base64_encode(raw.as_bytes()));
    }

    fn deadline_control_facts(input: &serde_json::Value) -> serde_json::Value {
        let deadline = input["deadline_ms"].as_u64().unwrap();
        let mut ledger = DeadlineLedger::new(Mono::from_millis(deadline));
        if input.get("main_registered").and_then(|v| v.as_bool()) != Some(false) {
            ledger.register_main();
        }
        let helpers = input["helpers"]
            .as_array()
            .unwrap()
            .iter()
            .map(|helper| HelperId::from(helper.as_str().unwrap()))
            .collect::<Vec<_>>();
        for helper in &helpers {
            ledger.register_helper(helper.clone());
        }
        let original_ticket = input["original_ticket"].as_str().unwrap();
        let original_epoch = input["driver_epoch"].as_u64().unwrap();
        let mut counts = BTreeMap::<String, u64>::new();
        let mut foreign = 0_u64;
        for event in input["events"].as_array().unwrap() {
            let kind = event["type"].as_str().unwrap();
            *counts.entry(kind.to_owned()).or_insert(0) += 1;
            let at = Mono::from_millis(event.get("at").and_then(|at| at.as_u64()).unwrap_or(0));
            match kind {
                "check" => {
                    ledger.check(Phase::parse(event["phase"].as_str().unwrap()).unwrap(), at);
                }
                "completion" => {
                    if event["ticket"].as_str().unwrap() != original_ticket
                        || event["driver_epoch"].as_u64().unwrap() != original_epoch
                    {
                        foreign += 1;
                    } else {
                        ledger.record_completion(at);
                    }
                }
                "main_termination" => {
                    ledger.record_main_termination(at);
                }
                "main_join" => {
                    ledger.record_main_join(at);
                }
                "helper_termination" => {
                    ledger.record_helper_termination(
                        &HelperId::from(event["helper"].as_str().unwrap()),
                        at,
                    );
                }
                "helper_join" => {
                    ledger
                        .record_helper_join(&HelperId::from(event["helper"].as_str().unwrap()), at);
                }
                "write_evidence" => {
                    let evidence = match event["value"].as_str().unwrap() {
                        "zero_http_write_observed" => WriteEvidence::ZeroHttpWriteObserved,
                        "http_write_observed" => WriteEvidence::HttpWriteObserved,
                        _ => WriteEvidence::Indeterminate,
                    };
                    ledger.record_write_evidence(evidence);
                }
                "transport_error" | "tls_error_swallowed" => {
                    let error_kind = match event
                        .get("kind")
                        .and_then(|kind| kind.as_str())
                        .unwrap_or(kind)
                    {
                        "tls_internal" => LifecycleErrorKind::TlsInternal,
                        "connect" => LifecycleErrorKind::Connect,
                        "tls" => LifecycleErrorKind::Tls,
                        "write" => LifecycleErrorKind::Write,
                        "read" => LifecycleErrorKind::Read,
                        "body_buffer" => LifecycleErrorKind::BodyBuffer,
                        "shutdown_failed" => LifecycleErrorKind::ShutdownFailed,
                        _ => LifecycleErrorKind::Backend,
                    };
                    ledger.record_error(Phase::Read, error_kind, at);
                }
                "clear_latch_attempt" => ledger.record_clear_latch_attempt(),
                "shutdown" => ledger.record_shutdown(
                    event["phase"]
                        .as_str()
                        .and_then(Phase::parse)
                        .unwrap_or(Phase::Write),
                    at,
                    event.get("ok").and_then(|ok| ok.as_bool()) == Some(true),
                ),
                _ => {}
            }
        }
        ledger.finalize(ledger.join_deadline());
        let facts = ledger.lifecycle();
        let completion = match facts.completion {
            CompletionFact::Absent => serde_json::json!({"timeliness":"absent"}),
            CompletionFact::Timely { at } => {
                serde_json::json!({"at":at.as_millis(),"timeliness":"timely"})
            }
            CompletionFact::Late { at } => {
                serde_json::json!({"at":at.as_millis(),"timeliness":"late"})
            }
        };
        let accounting = facts.accounting();
        serde_json::json!({
            "all_helpers_joined": facts.all_helpers_joined,
            "checks": facts.checks.iter().map(|check| {
                let mut item = serde_json::json!({"phase":check.phase.as_str(),"at":check.at.as_millis()});
                match check.result {
                    Check::Expired => item["result"] = serde_json::json!("expired"),
                    Check::Proceed { remaining_ms } => {
                        item["result"] = serde_json::json!("proceed");
                        item["remaining_ms"] = serde_json::json!(remaining_ms);
                    }
                }
                item
            }).collect::<Vec<_>>(),
            "completion": completion,
            "event_counts": counts,
            "expired_at_phase": facts.expired_at_phase.map(|phase| phase.as_str()),
            "foreign_facts_ignored": foreign,
            "join_deadline_ms": facts.join_deadline.as_millis(),
            "join_timeout": facts.join_timeout,
            "known_not_sent_allowed": facts.known_not_sent_allowed(),
            "latch": {
                "clear_attempts": facts.latch.clear_attempts,
                "error_at": facts.latch.error_at.map(|at| at.as_millis()),
                "error_latched": facts.latch.error_at.is_some(),
                "expiry_at": facts.latch.expiry_at.map(|at| at.as_millis()),
                "expiry_latched": facts.latch.expiry_at.is_some(),
            },
            "lifecycle_accounting": {
                "active_unlock_allowed": accounting.active_unlock_allowed,
                "debt_retention_required": accounting.debt_retention_required,
                "finished_settle_write_allowed": accounting.finished_settle_write_allowed,
                "handle_facts_complete": accounting.handle_facts_complete,
                "permit_return_allowed": accounting.permit_return_allowed,
                "qualification_release_allowed": accounting.qualification_release_allowed,
            },
            "main_join": facts.main_join.map(|at| at.as_millis()),
            "main_termination": facts.main_termination.map(|at| at.as_millis()),
            "missing_confirmations": {
                "main": facts.missing_confirmations.main.iter().map(|kind| kind.as_str()).collect::<Vec<_>>(),
                "helpers": facts.missing_confirmations.helpers.iter().map(|(helper,missing)| serde_json::json!({
                    "helper": helper.as_str(), "missing": missing.iter().map(|kind| kind.as_str()).collect::<Vec<_>>()
                })).collect::<Vec<_>>(),
            },
            "outcome_hint": facts.outcome_hint().as_str(),
            "process_exit_required": facts.process_exit_required(),
            "qualification_release_allowed": facts.release_allowed(),
            "shutdowns": facts.shutdowns.iter().map(|shutdown| serde_json::json!({"at":shutdown.at.as_millis(),"ok":shutdown.ok})).collect::<Vec<_>>(),
            "transport_error_kind": facts.transport_error_kind.map(|kind| kind.as_str()),
            "write_evidence": match facts.write_evidence {
                WriteEvidence::ZeroHttpWriteObserved => "zero_http_write_observed",
                WriteEvidence::HttpWriteObserved => "http_write_observed",
                WriteEvidence::Indeterminate => "indeterminate",
            },
        })
    }

    fn subset(expected: &serde_json::Value, actual: &serde_json::Value, path: &str) {
        match (expected, actual) {
            (serde_json::Value::Object(expected), serde_json::Value::Object(actual)) => {
                for (key, value) in expected {
                    subset(value, &actual[key], &format!("{path}.{key}"));
                }
            }
            (serde_json::Value::Array(expected), serde_json::Value::Array(actual)) => {
                assert_eq!(expected.len(), actual.len(), "array length {path}");
                for (index, value) in expected.iter().enumerate() {
                    subset(value, &actual[index], &format!("{path}[{index}]"));
                }
            }
            _ => assert_eq!(actual, expected, "{path}"),
        }
    }

    #[test]
    fn all_22_deadline_controls_match_reference_lifecycle_matrix() {
        const CONTROLS: &str = include_str!("../../../../../tests/fixtures/c1_controls.json");
        let controls: serde_json::Value = serde_json::from_str(CONTROLS).unwrap();
        let mut covered = 0;
        for case in controls["cases"].as_array().unwrap() {
            if case["family"].as_str() != Some("FAKE-FULL-CHAIN-DEADLINE") {
                continue;
            }
            covered += 1;
            let actual = deadline_control_facts(&case["input"]);
            subset(&case["expect"], &actual, case["id"].as_str().unwrap());
        }
        assert_eq!(covered, 22);
    }

    fn append_payload(
        journal: &mut HostJournal,
        event: &str,
        effect: &str,
        payload: serde_json::Value,
    ) {
        let payload = parse_python(&payload);
        journal
            .append(
                event,
                effect,
                "0000000000000000000000000000000000000000000000000000000000000000",
                &payload,
                Some("run"),
                None,
            )
            .unwrap();
    }

    fn run_b0_chain(chain: &serde_json::Value) {
        let config = AdapterConfig {
            credentials_present: chain["adapter_config"]["credentials_present"]
                .as_bool()
                .unwrap(),
            body_byte_ceiling: chain["adapter_config"]["body_byte_ceiling"].as_u64(),
            timeout_s: chain["adapter_config"]["timeout_s"].as_f64().unwrap(),
        };
        let pins = chain["pins"]
            .as_array()
            .unwrap()
            .iter()
            .map(parse_python)
            .collect::<Vec<_>>();
        let start_effect = parse_python(&chain["start_effect"]);
        let first = build(&start_effect, &[], &pins, &config).unwrap();

        let first_response_bytes =
            serde_json::to_vec(&chain["first_response"]["raw_object"]).unwrap();
        let script = FakeScript::complete(
            chain["first_response"]["status"].as_u64().unwrap() as u16,
            first_response_bytes,
        );
        let root = scratch(&format!("b0-{}", chain["id"].as_str().unwrap()));
        let mut backend = FakeTransport::new(&root, script);
        let mut cx = context(5_000);
        let secret = Secret::new("sentinel-never-visible");
        let (first_call, first_facts) = send(first, &mut cx, &mut backend, &secret);
        assert_eq!(first_facts.result, TransportResult::Completed);
        let first_outcome = match interpret(&first_call, first_facts, At::Naive) {
            DispatchOutcome::Responded { facts, .. } => facts,
            other => panic!("first interpret not responded: {other:?}"),
        };
        assert_eq!(first_outcome.class, ProviderOutcomeClass::Success);
        assert!(first_outcome.tool_calls.is_some());

        let journal_path = root.join("history.jsonl");
        let mut journal = HostJournal::open(&journal_path).unwrap();
        append_payload(
            &mut journal,
            "effect_prepared",
            &format!("{}.start", chain["id"].as_str().unwrap()),
            serde_json::json!({
                "kind":"model_call","request":null,"claim":null,
                "seed_messages": chain["start_effect"]["request"]["input"]["messages"],
                "appended_messages": []
            }),
        );
        let assistant_json = serde_json::from_slice::<serde_json::Value>(
            &first_outcome
                .assistant_message
                .as_ref()
                .unwrap()
                .canonical_bytes()
                .unwrap(),
        )
        .unwrap();
        let parent = chain["parent_effect_id"].as_str().unwrap();
        append_payload(
            &mut journal,
            "dispatch_finished",
            parent,
            serde_json::json!({
                "kind":"model_call","request":null,"claim":null,"outcome":null,
                "http_status":null,"raw_response_base64":null,"wall_ms":null,"mapping":null,
                "assistant_message": assistant_json,
                "tool_calls":null,"reason":null
            }),
        );
        append_payload(
            &mut journal,
            "dispatch_finished",
            &format!("{}.tool1", chain["id"].as_str().unwrap()),
            serde_json::json!({
                "kind":"tool_call","request":null,"claim":null,"outcome":null,
                "tool_result":null,"tool_message":chain["tool_message"],
                "parent_effect_id":parent,"ordinal":0,"reason":null
            }),
        );
        let records = journal.records_for_run(&JournalText::from_text("run"));
        journal.close().unwrap();
        let history = crate::provider::history::build_history(&records);
        let continuation_effect = parse_python(&chain["continuation_effect"]);
        let second = build(&continuation_effect, &history, &pins, &config).unwrap();

        let final_response_bytes =
            serde_json::to_vec(&chain["final_response"]["raw_object"]).unwrap();
        let final_script = FakeScript::complete(
            chain["final_response"]["status"].as_u64().unwrap() as u16,
            final_response_bytes,
        );
        let mut final_backend = FakeTransport::new(&root, final_script);
        let mut final_cx = context(5_000);
        let (second_call, final_facts) = send(second, &mut final_cx, &mut final_backend, &secret);
        assert_eq!(final_facts.result, TransportResult::Completed);
        let final_outcome = match interpret(&second_call, final_facts, At::Naive) {
            DispatchOutcome::Responded { facts, .. } => facts,
            other => panic!("final interpret not responded: {other:?}"),
        };
        assert_eq!(final_outcome.class, ProviderOutcomeClass::Success);

        let golden: serde_json::Value = serde_json::from_str(include_str!(
            "../../../../../../v24/b0/golden/provider_requests_v1.json"
        ))
        .unwrap();
        let ids = chain["golden_case_ids"].as_array().unwrap();
        let first_id = ids[0].as_str().unwrap();
        let second_id = ids[1].as_str().unwrap();
        for (case_id, bytes) in [
            (first_id, &first_call.request_bytes),
            (second_id, &second_call.request_bytes),
        ] {
            let golden_case = golden["cases"]
                .as_array()
                .unwrap()
                .iter()
                .find(|case| case["id"].as_str() == Some(case_id))
                .unwrap();
            assert_eq!(
                bytes.len(),
                golden_case["expected_length"].as_u64().unwrap() as usize,
                "{case_id}"
            );
            let digest = Sha256::digest(bytes);
            let digest_hex = digest
                .iter()
                .map(|byte| format!("{byte:02x}"))
                .collect::<String>();
            assert_eq!(
                digest_hex,
                golden_case["expected_sha256"].as_str().unwrap(),
                "{case_id}"
            );
        }
    }

    #[test]
    fn both_b0_fake_full_chains_reproduce_all_four_golden_case_ids() {
        const CONTROLS: &str = include_str!("../../../../../tests/fixtures/c1_controls.json");
        let controls: serde_json::Value = serde_json::from_str(CONTROLS).unwrap();
        let mut covered = 0;
        for chain in controls["b0_chains"].as_array().unwrap() {
            covered += 1;
            run_b0_chain(chain);
        }
        assert_eq!(covered, 2);
    }
}
