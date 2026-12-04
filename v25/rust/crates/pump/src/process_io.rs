//! Bounded one-shot Unix process ownership.
//!
//! A dedicated supervisor thread owns creation, duplex I/O and cleanup. The
//! caller only waits on a channel: dropping that waiter or its Tokio runtime
//! does not strand the process supervisor. No DB/journal/registry handles.
use rustix::{
    io::Errno,
    process::{
        Pid, Signal, WaitId, WaitIdOptions, WaitIdStatus, getpgrp, getpid, kill_process_group,
        setpgid, test_kill_process_group, waitid,
    },
};
use std::collections::{BTreeMap, BTreeSet};
use std::future::Future;
use std::io;
use std::os::fd::{AsRawFd, FromRawFd, OwnedFd, RawFd};
use std::os::unix::process::ExitStatusExt;
use std::path::PathBuf;
use std::pin::Pin;
use std::process::{ExitStatus, Stdio};
use std::sync::{
    Arc,
    atomic::{AtomicBool, Ordering},
};
use std::task::{Context, Poll};
use std::time::Duration;
use tokio::io::{AsyncRead, AsyncWrite, ReadBuf};
use tokio::process::{ChildStderr, ChildStdin, ChildStdout, Command};
use tokio::sync::oneshot;
use tokio::time::{Instant, Sleep, sleep_until};

pub const STDIN_LIMIT: usize = 1024 * 1024;
pub const STDOUT_LIMIT: usize = 65536;
pub const STDERR_LIMIT: usize = 16384;
pub const DEFAULT_TIMEOUT_MS: u64 = 5000;
pub const CLEANUP_GRACE: Duration = Duration::from_millis(5000);

#[derive(Debug)]
pub struct ProcessSpec {
    pub argv: Vec<String>,
    pub cwd: PathBuf,
    pub env: BTreeMap<String, String>,
    pub known_secret_values: Vec<Vec<u8>>,
    pub stdin: Vec<u8>,
    pub timeout_ms: u64,
    pub stdout_limit: usize,
    pub stderr_limit: usize,
    /// Host descriptors transferred into this owned spec. They remain owned by
    /// the parent through spawn, so their numbers cannot be reused before the
    /// child closes exactly these registered descriptors in pre_exec.
    pub excluded_fds: Vec<OwnedFd>,
    /// Close every host descriptor present when the process boundary is armed,
    /// except stdin/stdout/stderr and the two internal registration-pipe ends.
    /// Newly opened std implementation/error descriptors are not enumerated and
    /// retain their normal CLOEXEC behavior.
    pub close_all_inherited_fds: bool,
    #[cfg(test)]
    pub faults: FaultPlan,
}

pub type OwnedProcessSpec = ProcessSpec;

impl ProcessSpec {
    pub fn bounded(
        argv: Vec<String>,
        cwd: PathBuf,
        env: BTreeMap<String, String>,
        stdin: Vec<u8>,
    ) -> Self {
        Self {
            argv,
            cwd,
            env,
            known_secret_values: Vec::new(),
            stdin,
            timeout_ms: DEFAULT_TIMEOUT_MS,
            stdout_limit: STDOUT_LIMIT,
            stderr_limit: STDERR_LIMIT,
            excluded_fds: Vec::new(),
            close_all_inherited_fds: true,
            #[cfg(test)]
            faults: FaultPlan::default(),
        }
    }

    fn validate(&self) -> Result<(), &'static str> {
        if self.argv.is_empty()
            || !std::path::Path::new(&self.argv[0]).is_absolute()
            || self
                .argv
                .iter()
                .any(|value| value.is_empty() || value.contains('\0'))
        {
            return Err("argv_invalid");
        }
        if !self.cwd.is_absolute() || !self.cwd.is_dir() {
            return Err("cwd_invalid");
        }
        if self
            .env
            .iter()
            .any(|(key, value)| key.is_empty() || key.contains(['=', '\0']) || value.contains('\0'))
        {
            return Err("env_invalid");
        }
        if self.stdin.len() > STDIN_LIMIT {
            return Err("stdin_limit");
        }
        if !(1..=300000).contains(&self.timeout_ms) {
            return Err("timeout_invalid");
        }
        if !(1..=STDOUT_LIMIT).contains(&self.stdout_limit)
            || !(1..=STDERR_LIMIT).contains(&self.stderr_limit)
        {
            return Err("output_limits_invalid");
        }
        let mut unique = BTreeSet::new();
        if self
            .excluded_fds
            .iter()
            .any(|fd| fd.as_raw_fd() <= 2 || !unique.insert(fd.as_raw_fd()))
        {
            return Err("fd_boundary_invalid");
        }
        Ok(())
    }
}

#[cfg(test)]
#[derive(Clone, Debug, Default)]
pub struct FaultPlan {
    pub kill_errno: Option<i32>,
    pub wait_errno_once: Option<i32>,
    pub io_errno_once: Option<i32>,
    pub close_reader_without_eof: bool,
    pub panic_once: bool,
}

#[derive(Debug)]
pub struct ValidatedSpec {
    spec: ProcessSpec,
    deadline: Option<Instant>,
}

#[derive(Clone, Debug)]
pub struct CancelSignal(Arc<AtomicBool>);
impl Default for CancelSignal {
    fn default() -> Self {
        Self(Arc::new(AtomicBool::new(false)))
    }
}
impl CancelSignal {
    pub fn cancel(&self) {
        self.0.store(true, Ordering::Release);
    }
    fn requested(&self) -> bool {
        self.0.load(Ordering::Acquire)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct ProcessRusage {
    pub resident_size_bytes: u64,
    pub phys_footprint_bytes: u64,
    pub lifetime_max_phys_footprint_bytes: u64,
}

#[cfg(target_os = "macos")]
mod pid_rusage_imp {
    use super::ProcessRusage;

    const RUSAGE_INFO_V4: i32 = 4;

    #[repr(C)]
    #[derive(Clone, Copy)]
    struct RusageInfoV4 {
        ri_uuid: [u8; 16],
        ri_user_time: u64,
        ri_system_time: u64,
        ri_pkg_idle_wkups: u64,
        ri_interrupt_wkups: u64,
        ri_pageins: u64,
        ri_wired_size: u64,
        ri_resident_size: u64,
        ri_phys_footprint: u64,
        ri_proc_start_abstime: u64,
        ri_proc_exit_abstime: u64,
        ri_child_user_time: u64,
        ri_child_system_time: u64,
        ri_child_pkg_idle_wkups: u64,
        ri_child_interrupt_wkups: u64,
        ri_child_pageins: u64,
        ri_child_elapsed_abstime: u64,
        ri_diskio_bytesread: u64,
        ri_diskio_byteswritten: u64,
        ri_cpu_time_qos_default: u64,
        ri_cpu_time_qos_maintenance: u64,
        ri_cpu_time_qos_background: u64,
        ri_cpu_time_qos_utility: u64,
        ri_cpu_time_qos_legacy: u64,
        ri_cpu_time_qos_user_initiated: u64,
        ri_cpu_time_qos_user_interactive: u64,
        ri_billed_system_time: u64,
        ri_serviced_system_time: u64,
        ri_logical_writes: u64,
        ri_lifetime_max_phys_footprint: u64,
        ri_instructions: u64,
        ri_cycles: u64,
        ri_billed_energy: u64,
        ri_serviced_energy: u64,
        ri_interval_max_phys_footprint: u64,
        ri_runnable_time: u64,
    }

    unsafe extern "C" {
        fn proc_pid_rusage(pid: i32, flavor: i32, buffer: *mut RusageInfoV4) -> i32;
    }

    pub fn query(pid: i32) -> Result<ProcessRusage, i32> {
        assert_eq!(std::mem::size_of::<RusageInfoV4>(), 296);
        let mut info: RusageInfoV4 = unsafe { std::mem::zeroed() };
        if unsafe { proc_pid_rusage(pid, RUSAGE_INFO_V4, &mut info) } == 0 {
            Ok(ProcessRusage {
                resident_size_bytes: info.ri_resident_size,
                phys_footprint_bytes: info.ri_phys_footprint,
                lifetime_max_phys_footprint_bytes: info.ri_lifetime_max_phys_footprint,
            })
        } else {
            Err(std::io::Error::last_os_error().raw_os_error().unwrap_or(-1))
        }
    }
}

#[cfg(not(target_os = "macos"))]
mod pid_rusage_imp {
    use super::ProcessRusage;

    pub fn query(_pid: i32) -> Result<ProcessRusage, i32> {
        Err(95)
    }
}

#[derive(Clone, Debug, Default)]
pub struct CleanupFacts {
    pub group_kill_attempted: bool,
    pub group_kill_errno: Option<i32>,
    pub group_check_errno: Option<i32>,
    pub direct_child_reaped: bool,
    pub stdout_eof: bool,
    pub stderr_eof: bool,
    pub group_gone: bool,
    pub complete: bool,
    pub deadline_expired: bool,
}

#[derive(Debug)]
pub struct ProcessFacts {
    pub pid: Option<u32>,
    pub pgid: Option<i32>,
    pub returncode: Option<i32>,
    pub signal: Option<i32>,
    pub stdout: Vec<u8>,
    pub stderr: Vec<u8>,
    pub spawn_called: bool,
    pub spawn_uncertain: bool,
    pub spawn_errno: Option<i32>,
    pub spawn_join_failed: bool,
    pub timed_out: bool,
    pub stdout_limited: bool,
    pub stderr_limited: bool,
    pub cancelled: bool,
    pub io_error: bool,
    pub panicked: bool,
    pub stdin_written: usize,
    pub stdin_broken_pipe: bool,
    pub io_error_errno: Option<i32>,
    pub wait_error_errno: Option<i32>,
    pub discarded_after_limit: u64,
    pub wall_ms: u64,
    pub spawn_elapsed_ms: u64,
    pub rusage: Option<ProcessRusage>,
    pub rusage_error_errno: Option<i32>,
    pub cleanup: CleanupFacts,
    #[cfg(test)]
    pub fault_observations: Vec<&'static str>,
}

impl ProcessFacts {
    fn empty(started: Instant) -> Self {
        Self {
            pid: None,
            pgid: None,
            returncode: None,
            signal: None,
            stdout: Vec::new(),
            stderr: Vec::new(),
            spawn_called: false,
            spawn_uncertain: false,
            spawn_errno: None,
            spawn_join_failed: false,
            timed_out: false,
            stdout_limited: false,
            stderr_limited: false,
            cancelled: false,
            io_error: false,
            panicked: false,
            stdin_written: 0,
            stdin_broken_pipe: false,
            io_error_errno: None,
            wait_error_errno: None,
            discarded_after_limit: 0,
            wall_ms: elapsed_ms(started),
            spawn_elapsed_ms: 0,
            rusage: None,
            rusage_error_errno: None,
            cleanup: CleanupFacts::default(),
            #[cfg(test)]
            fault_observations: Vec::new(),
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum InterruptionReason {
    Timeout,
    Cancelled,
    StdoutLimit,
    StderrLimit,
    IoFailure,
}

#[derive(Debug)]
pub enum ProcessCompletion {
    NotStarted {
        reason: &'static str,
        wall_ms: u64,
    },
    Exited(ProcessFacts),
    Interrupted {
        reason: InterruptionReason,
        facts: ProcessFacts,
    },
    CleanupUnverified {
        reason: &'static str,
        facts: Option<ProcessFacts>,
        wall_ms: u64,
    },
}

impl ProcessCompletion {
    pub fn wall_ms(&self) -> u64 {
        match self {
            Self::NotStarted { wall_ms, .. } | Self::CleanupUnverified { wall_ms, .. } => *wall_ms,
            Self::Exited(facts) | Self::Interrupted { facts, .. } => facts.wall_ms,
        }
    }
}

pub fn validate(spec: OwnedProcessSpec) -> Result<ValidatedSpec, ProcessCompletion> {
    match spec.validate() {
        Ok(()) => Ok(ValidatedSpec {
            spec,
            deadline: None,
        }),
        Err(reason) => Err(ProcessCompletion::NotStarted { reason, wall_ms: 0 }),
    }
}

fn elapsed_ms(started: Instant) -> u64 {
    started.elapsed().as_millis().min(u64::MAX as u128) as u64
}

unsafe extern "C" {
    fn pipe(fds: *mut i32) -> i32;
}

/// Create the small pre-exec identity handshake without adding a dependency or
/// enabling rustix's separate `pipe` feature. Parent-only call; each returned
/// descriptor is owned exactly once.
fn registration_pipe() -> io::Result<(OwnedFd, OwnedFd)> {
    let mut fds = [-1_i32; 2];
    if unsafe { pipe(fds.as_mut_ptr()) } == -1 {
        return Err(io::Error::last_os_error());
    }
    Ok(unsafe { (OwnedFd::from_raw_fd(fds[0]), OwnedFd::from_raw_fd(fds[1])) })
}

/// The thread is intentionally not a Tokio task. Dropping ExecutionOwner or
/// shutting down the caller's runtime cannot cancel the operating-system owner.
#[must_use = "retain and join; drop only requests cancellation and never proves cleanup"]
pub struct ExecutionOwner {
    cancel: CancelSignal,
    receiver: oneshot::Receiver<ProcessCompletion>,
    thread: Option<std::thread::JoinHandle<()>>,
}

impl ExecutionOwner {
    pub fn start(spec: ValidatedSpec, cancel: CancelSignal) -> Result<Self, ProcessCompletion> {
        let deadline = spec.deadline.expect("run_once installs deadline");
        let (sender, receiver) = oneshot::channel();
        let supervisor_cancel = cancel.clone();
        let thread = std::thread::Builder::new()
            .name("v25-b2-process-supervisor".into())
            .spawn(move || {
                let completion = match tokio::runtime::Builder::new_current_thread()
                    .enable_time()
                    .enable_io()
                    .build()
                {
                    Ok(runtime) => {
                        let completion = runtime.block_on(execute(spec, supervisor_cancel));
                        // A failed cleanup may leave an unresponsive spawn_blocking
                        // task. Do not let Tokio join it indefinitely on runtime drop;
                        // pre_exec deadline checks and the D kill remain fail-closed.
                        runtime.shutdown_background();
                        completion
                    }
                    Err(_) => ProcessCompletion::CleanupUnverified {
                        reason: "supervisor_runtime_unverified",
                        facts: None,
                        wall_ms: 0,
                    },
                };
                let _ = sender.send(completion);
            })
            .map_err(|_| ProcessCompletion::NotStarted {
                reason: "supervisor_start_failed",
                wall_ms: 0,
            })?;
        // The OS thread starts after deadline was installed by run_once; no
        // stage can extend that absolute business deadline.
        let _ = deadline;
        Ok(Self {
            cancel,
            receiver,
            thread: Some(thread),
        })
    }

    pub fn request_cancel(&self) {
        self.cancel.cancel();
    }

    pub async fn join(&mut self) -> ProcessCompletion {
        let mut completion = match (&mut self.receiver).await {
            Ok(completion) => completion,
            Err(_) => ProcessCompletion::CleanupUnverified {
                reason: "supervisor_lost",
                facts: None,
                wall_ms: 0,
            },
        };
        if let Some(thread) = self.thread.take()
            && thread.join().is_err()
            && !matches!(completion, ProcessCompletion::CleanupUnverified { .. })
        {
            completion = ProcessCompletion::CleanupUnverified {
                reason: "supervisor_lost",
                facts: None,
                wall_ms: completion.wall_ms(),
            };
        }
        completion
    }

    pub async fn cancel_and_join(&mut self) -> ProcessCompletion {
        self.request_cancel();
        self.join().await
    }
}

impl Drop for ExecutionOwner {
    fn drop(&mut self) {
        self.request_cancel();
        // JoinHandle drop detaches only the Rust handle. The supervisor thread
        // continues its bounded cleanup; no Tokio runtime task is abandoned.
    }
}

/// OG-8 additive synchronous pre-first-await execution split. Validation,
/// deadline installation and `ExecutionOwner::start` complete before any await.
pub enum BeginOnce {
    Started(StartedOnce),
    Completed(ProcessCompletion),
}

pub struct StartedOnce {
    owner: ExecutionOwner,
    outer_deadline: Instant,
    started: Instant,
}

pub fn begin_once(spec: OwnedProcessSpec, cancel: CancelSignal) -> BeginOnce {
    let mut validated = match validate(spec) {
        Ok(spec) => spec,
        Err(completion) => return BeginOnce::Completed(completion),
    };
    let started = Instant::now();
    let deadline = started + Duration::from_millis(validated.spec.timeout_ms);
    validated.deadline = Some(deadline);
    let outer_deadline = deadline + CLEANUP_GRACE + Duration::from_secs(1);
    match ExecutionOwner::start(validated, cancel) {
        Ok(owner) => BeginOnce::Started(StartedOnce {
            owner,
            outer_deadline,
            started,
        }),
        Err(completion) => BeginOnce::Completed(completion),
    }
}

impl StartedOnce {
    pub async fn join(mut self) -> ProcessCompletion {
        match tokio::time::timeout_at(self.outer_deadline, self.owner.join()).await {
            Ok(completion) => completion,
            Err(_) => ProcessCompletion::CleanupUnverified {
                reason: "supervisor_cleanup_deadline",
                facts: None,
                wall_ms: elapsed_ms(self.started),
            },
        }
    }
}

pub async fn join_once(begin: BeginOnce) -> ProcessCompletion {
    match begin {
        BeginOnce::Started(started) => started.join().await,
        BeginOnce::Completed(completion) => completion,
    }
}

pub async fn run_once(spec: OwnedProcessSpec, cancel: CancelSignal) -> ProcessCompletion {
    join_once(begin_once(spec, cancel)).await
}

pub(crate) fn sanitized(spec: &ProcessSpec) -> BTreeMap<String, String> {
    spec.env
        .iter()
        .filter(|(key, value)| {
            let upper = key.to_ascii_uppercase();
            let prohibited = upper.starts_with("PG")
                || upper.contains("DSN")
                || upper.contains("BOOTSTRAP")
                || upper.contains("IPC_FD")
                || [
                    "DEEPSEEK_API_KEY",
                    "OPENAI_API_KEY",
                    "ANTHROPIC_API_KEY",
                    "GOOGLE_API_KEY",
                    "GEMINI_API_KEY",
                    "AZURE_OPENAI_API_KEY",
                ]
                .contains(&upper.as_str());
            let carries_secret = spec
                .known_secret_values
                .iter()
                .filter(|secret| !secret.is_empty())
                .any(|secret| {
                    value
                        .as_bytes()
                        .windows(secret.len())
                        .any(|window| window == secret)
                });
            !prohibited && !carries_secret
        })
        .map(|(key, value)| (key.clone(), value.clone()))
        .collect()
}

struct LastResortGroup {
    pgid: Pid,
    armed: bool,
}
impl Drop for LastResortGroup {
    fn drop(&mut self) {
        if self.armed {
            let _ = kill_process_group(self.pgid, Signal::KILL);
        }
        // Safety fallback only. It never manufactures EOF/reap/group-gone facts.
    }
}

struct Output<R> {
    stream: Option<R>,
    bytes: Vec<u8>,
    cap: usize,
    eof: bool,
    limited: bool,
    errno: Option<i32>,
    discarded: u64,
}
impl<R: AsyncRead + Unpin> Output<R> {
    fn new(stream: R, cap: usize) -> Self {
        Self {
            stream: Some(stream),
            bytes: Vec::with_capacity(cap + 1),
            cap,
            eof: false,
            limited: false,
            errno: None,
            discarded: 0,
        }
    }

    fn poll_one(&mut self, cx: &mut Context<'_>, draining: bool) -> bool {
        let Some(stream) = self.stream.as_mut() else {
            return false;
        };
        let mut scratch = [0_u8; 4096];
        let retain = self.cap.saturating_add(1).saturating_sub(self.bytes.len());
        let read_cap = if draining {
            scratch.len()
        } else {
            retain.min(scratch.len()).max(1)
        };
        let mut buffer = ReadBuf::new(&mut scratch[..read_cap]);
        match Pin::new(stream).poll_read(cx, &mut buffer) {
            Poll::Pending => false,
            Poll::Ready(Err(error)) => {
                self.errno = Some(error.raw_os_error().unwrap_or(-1));
                self.stream.take();
                true
            }
            Poll::Ready(Ok(())) => {
                let bytes = buffer.filled();
                if bytes.is_empty() {
                    self.eof = true;
                    self.stream.take();
                } else {
                    let keep = retain.min(bytes.len());
                    self.bytes.extend_from_slice(&bytes[..keep]);
                    self.discarded = self.discarded.saturating_add((bytes.len() - keep) as u64);
                    self.limited |= self.bytes.len() > self.cap;
                }
                true
            }
        }
    }
}

fn open_inherited_fds(protected: &BTreeSet<RawFd>) -> Vec<RawFd> {
    let mut fds = Vec::new();
    if let Ok(entries) = std::fs::read_dir("/dev/fd") {
        for entry in entries.flatten() {
            if let Some(fd) = entry
                .file_name()
                .to_str()
                .and_then(|name| name.parse::<RawFd>().ok())
            {
                if fd > 2 && !protected.contains(&fd) {
                    fds.push(fd);
                }
            }
        }
    }
    fds.sort_unstable();
    fds.dedup();
    fds
}

struct State {
    stdin: Option<ChildStdin>,
    stdout: Output<ChildStdout>,
    stderr: Output<ChildStderr>,
    input: Vec<u8>,
    written: usize,
    stdin_broken_pipe: bool,
    stdin_errno: Option<i32>,
    observed: Option<WaitIdStatus>,
    status: Option<ExitStatus>,
    wait_errno: Option<i32>,
    wait_done: bool,
    rusage: Option<ProcessRusage>,
    rusage_error_errno: Option<i32>,
    timed_out: bool,
    cancelled: bool,
    panicked: bool,
    interrupt: Option<InterruptionReason>,
    cleanup_started: bool,
    cleanup: CleanupFacts,
    cleanup_timer: Option<Pin<Box<Sleep>>>,
    #[cfg(test)]
    faults: FaultPlan,
    #[cfg(test)]
    fault_observations: Vec<&'static str>,
}

impl State {
    fn poll_input(&mut self, cx: &mut Context<'_>) -> bool {
        let Some(stdin) = self.stdin.as_mut() else {
            return false;
        };
        if self.written < self.input.len() {
            let end = self.input.len().min(self.written.saturating_add(4096));
            match Pin::new(stdin).poll_write(cx, &self.input[self.written..end]) {
                Poll::Pending => false,
                Poll::Ready(Ok(n)) if n > 0 => {
                    self.written += n;
                    true
                }
                Poll::Ready(Ok(_)) => {
                    self.stdin_errno = Some(-1);
                    self.stdin.take();
                    true
                }
                Poll::Ready(Err(error)) => {
                    self.stdin_broken_pipe = error.kind() == io::ErrorKind::BrokenPipe;
                    if !self.stdin_broken_pipe {
                        self.stdin_errno = Some(error.raw_os_error().unwrap_or(-1));
                    }
                    self.stdin.take();
                    true
                }
            }
        } else {
            match Pin::new(stdin).poll_shutdown(cx) {
                Poll::Pending => false,
                Poll::Ready(result) => {
                    if let Err(error) = result {
                        self.stdin_broken_pipe = error.kind() == io::ErrorKind::BrokenPipe;
                        if !self.stdin_broken_pipe {
                            self.stdin_errno = Some(error.raw_os_error().unwrap_or(-1));
                        }
                    }
                    self.stdin.take();
                    true
                }
            }
        }
    }

    fn observe_direct(&mut self, pgid: Pid) -> bool {
        if self.observed.is_some() || self.wait_done {
            return false;
        }
        match waitid(
            WaitId::Pid(pgid),
            WaitIdOptions::EXITED | WaitIdOptions::NOWAIT | WaitIdOptions::NOHANG,
        ) {
            Ok(Some(status)) if status.exited() || status.killed() || status.dumped() => {
                // proc_pid_rusage is defined for a zombie as well as a live
                // process. waitid uses WNOWAIT here, so this is the last
                // reliable per-process measurement point before the final reap.
                match pid_rusage_imp::query(pgid.as_raw_nonzero().get()) {
                    Ok(rusage) => self.rusage = Some(rusage),
                    Err(errno) => self.rusage_error_errno = Some(errno),
                }
                self.observed = Some(status);
                true
            }
            Ok(_) => false,
            Err(error) => {
                self.wait_errno = Some(error.raw_os_error());
                true
            }
        }
    }

    fn poll_reap(
        &mut self,
        cx: &mut Context<'_>,
        wait: &mut Pin<Box<impl Future<Output = io::Result<ExitStatus>>>>,
    ) -> bool {
        if !self.cleanup_started || self.wait_done {
            return false;
        }
        match wait.as_mut().poll(cx) {
            Poll::Pending => false,
            Poll::Ready(result) => {
                self.wait_done = true;
                match result {
                    Ok(status) => self.status = Some(status),
                    Err(error) => self.wait_errno = Some(error.raw_os_error().unwrap_or(-1)),
                }
                true
            }
        }
    }

    fn io_error(&self) -> bool {
        self.stdin_errno.is_some()
            || self.stdout.errno.is_some()
            || self.stderr.errno.is_some()
            || self.wait_errno.is_some()
    }

    fn ready_for_final_signal(&self) -> bool {
        self.stdin.is_none() && self.stdout.eof && self.stderr.eof && self.observed.is_some()
    }

    fn all_finished(&self) -> bool {
        self.stdin.is_none() && self.stdout.eof && self.stderr.eof && self.status.is_some()
    }

    fn check_group(&mut self, pgid: Pid) {
        match test_kill_process_group(pgid) {
            Err(Errno::SRCH) => {
                self.cleanup.group_gone = true;
                self.cleanup.group_check_errno = None;
            }
            Ok(()) => {
                self.cleanup.group_gone = false;
                self.cleanup.group_check_errno = None;
            }
            Err(error) => {
                self.cleanup.group_gone = false;
                self.cleanup.group_check_errno = Some(error.raw_os_error());
            }
        }
    }

    fn begin_cleanup(&mut self, pgid: Pid, reason: Option<InterruptionReason>) {
        if self.cleanup_started {
            return;
        }
        self.cleanup_started = true;
        self.interrupt = reason;
        self.stdin.take();
        // The direct leader has not been reaped: observed is WNOWAIT only.
        // This post-spawn kill is coordinated with the pre-spawn D kill; neither
        // may send a signal to an old PGID after the leader has been reaped.
        self.check_group(pgid);
        if reason.is_some() && !self.cleanup.group_gone {
            self.cleanup.group_kill_attempted = true;
            #[cfg(test)]
            let injected = self.faults.kill_errno.map(|errno| {
                self.fault_observations.push("kill_errno");
                Err(Errno::from_raw_os_error(errno))
            });
            #[cfg(not(test))]
            let injected: Option<Result<(), Errno>> = None;
            match injected.unwrap_or_else(|| kill_process_group(pgid, Signal::KILL)) {
                Ok(()) => {}
                Err(Errno::SRCH) => self.check_group(pgid),
                Err(error) => self.cleanup.group_kill_errno = Some(error.raw_os_error()),
            }
        }
        self.cleanup_timer = Some(Box::pin(sleep_until(Instant::now() + CLEANUP_GRACE)));
    }
}

async fn execute(spec: ValidatedSpec, cancel: CancelSignal) -> ProcessCompletion {
    let started = Instant::now();
    let deadline = spec.deadline.expect("validated deadline");
    let spec = spec.spec;
    if cancel.requested() {
        return ProcessCompletion::NotStarted {
            reason: "cancelled_before_spawn",
            wall_ms: elapsed_ms(started),
        };
    }
    if Instant::now() >= deadline {
        return ProcessCompletion::NotStarted {
            reason: "deadline_before_spawn",
            wall_ms: elapsed_ms(started),
        };
    }
    let mut command = Command::new(&spec.argv[0]);
    command
        .args(&spec.argv[1..])
        .current_dir(&spec.cwd)
        .env_clear()
        .envs(sanitized(&spec))
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .process_group(0)
        .kill_on_drop(true);
    let (reader, writer) = match registration_pipe() {
        Ok(pair) => pair,
        Err(_) => {
            return ProcessCompletion::NotStarted {
                reason: "registration_pipe_failed",
                wall_ms: elapsed_ms(started),
            };
        }
    };
    if let Err(_) = rustix::fs::fcntl_getfl(&reader)
        .and_then(|flags| rustix::fs::fcntl_setfl(&reader, flags | rustix::fs::OFlags::NONBLOCK))
    {
        return ProcessCompletion::NotStarted {
            reason: "registration_pipe_failed",
            wall_ms: elapsed_ms(started),
        };
    }
    let reader_fd = reader.as_raw_fd();
    let writer_fd = writer.as_raw_fd();
    let excluded: Vec<RawFd> = spec.excluded_fds.iter().map(AsRawFd::as_raw_fd).collect();
    let mut protected = BTreeSet::from([reader_fd, writer_fd]);
    protected.extend(excluded.iter().copied());
    let mut close_fds = if spec.close_all_inherited_fds {
        open_inherited_fds(&protected)
    } else {
        Vec::new()
    };
    close_fds.extend(excluded);
    close_fds.sort_unstable();
    close_fds.dedup();
    let child_cancel = cancel.clone();
    // SAFETY: this closure uses only async-signal-safe clock/getpid/setpgid/
    // read-side-free atomic loads, one 4-byte pipe write and close. It performs
    // no allocation, locking, logging, filesystem access or panic. Std applies
    // process_group after pre_exec, so the child first establishes and verifies
    // its own PGID before registering it through the raw pipe.
    unsafe {
        command.pre_exec(move || {
            let pid = getpid();
            setpgid(Some(pid), Some(pid))
                .map_err(|_| io::Error::from(io::ErrorKind::PermissionDenied))?;
            if getpgrp() != pid {
                return Err(io::Error::from(io::ErrorKind::PermissionDenied));
            }
            if child_cancel.requested() {
                return Err(io::Error::from(io::ErrorKind::Interrupted));
            }
            if Instant::now() >= deadline {
                return Err(io::Error::from(io::ErrorKind::TimedOut));
            }
            let raw = pid.as_raw_nonzero().get();
            if rustix::io::write(
                rustix::fd::BorrowedFd::borrow_raw(writer_fd),
                &raw.to_be_bytes(),
            )
            .ok()
                != Some(4)
            {
                return Err(io::Error::from(io::ErrorKind::WriteZero));
            }
            rustix::io::close(writer_fd);
            rustix::io::close(reader_fd);
            for &fd in &close_fds {
                rustix::io::close(fd);
            }
            if child_cancel.requested() {
                return Err(io::Error::from(io::ErrorKind::Interrupted));
            }
            if Instant::now() >= deadline {
                return Err(io::Error::from(io::ErrorKind::TimedOut));
            }
            Ok(())
        });
    }
    if cancel.requested() {
        return ProcessCompletion::NotStarted {
            reason: "cancelled_before_spawn",
            wall_ms: elapsed_ms(started),
        };
    }
    if Instant::now() >= deadline {
        return ProcessCompletion::NotStarted {
            reason: "deadline_before_spawn",
            wall_ms: elapsed_ms(started),
        };
    }
    let mut spawn = Box::pin(tokio::task::spawn_blocking(move || command.spawn()));
    let mut registered = None;
    let mut pid_bytes = [0_u8; 4];
    let mut registration_done = false;
    let mut early = None;
    let mut interrupted = None;
    let mut tick = Box::pin(sleep_until(Instant::now() + Duration::from_millis(5)));
    let mut deadline_timer = Box::pin(sleep_until(deadline));
    std::future::poll_fn(|cx| {
        if let Poll::Ready(result) = spawn.as_mut().poll(cx) {
            early = Some(result);
            return Poll::Ready(());
        }
        let ticked = tick.as_mut().poll(cx).is_ready();
        if ticked {
            tick.as_mut()
                .reset(Instant::now() + Duration::from_millis(5));
        }
        if ticked && !registration_done {
            match rustix::io::read(&reader, &mut pid_bytes) {
                Ok(4) => {
                    registered = Some(i32::from_be_bytes(pid_bytes));
                    registration_done = true;
                }
                Ok(_) => {}
                Err(error) if error == Errno::WOULDBLOCK => {}
                Err(_) => registration_done = true,
            }
        }
        if cancel.requested() {
            interrupted = Some(InterruptionReason::Cancelled);
            return Poll::Ready(());
        }
        if deadline_timer.as_mut().poll(cx).is_ready() {
            interrupted = Some(InterruptionReason::Timeout);
            return Poll::Ready(());
        }
        Poll::Pending
    })
    .await;
    let mut external_kill_errno = None;
    if let Some(reason) = interrupted {
        if let Some(raw) = registered.and_then(Pid::from_raw) {
            if let Err(error) = kill_process_group(raw, Signal::KILL) {
                if error != Errno::SRCH {
                    external_kill_errno = Some(error.raw_os_error());
                }
            }
        }
        // A missing registration is not success. The pre_exec deadline/cancel
        // checks prevent a late exec; joining remains independently bounded.
        let join_deadline = Instant::now() + CLEANUP_GRACE;
        early = match tokio::time::timeout_at(join_deadline, &mut spawn).await {
            Ok(Ok(result)) => Some(Ok(result)),
            _ => {
                return ProcessCompletion::CleanupUnverified {
                    reason: "spawn_join_unverified",
                    facts: None,
                    wall_ms: elapsed_ms(started),
                };
            }
        };
        let _ = reason;
    }
    if registered.is_none() && matches!(&early, Some(Ok(Ok(_)))) {
        let registration_deadline = Instant::now() + CLEANUP_GRACE;
        loop {
            match rustix::io::read(&reader, &mut pid_bytes) {
                Ok(4) => {
                    registered = Some(i32::from_be_bytes(pid_bytes));
                    break;
                }
                Ok(_) => {}
                Err(error) if error == Errno::WOULDBLOCK => {}
                Err(_) => break,
            }
            if registered.is_some() {
                break;
            }
            if Instant::now() >= registration_deadline {
                if let Some(Ok(Ok(child))) = &early {
                    if let Some(pgid) = child
                        .id()
                        .and_then(|pid| i32::try_from(pid).ok())
                        .and_then(Pid::from_raw)
                    {
                        let _ = kill_process_group(pgid, Signal::KILL);
                    }
                }
                return ProcessCompletion::CleanupUnverified {
                    reason: "registration_unverified",
                    facts: None,
                    wall_ms: elapsed_ms(started),
                };
            }
            tokio::time::sleep(Duration::from_millis(1)).await;
        }
    }
    drop(reader);
    drop(writer);
    let spawned = match early.expect("spawn result or bounded interruption") {
        Ok(result) => result,
        Err(_) => {
            let mut facts = ProcessFacts::empty(started);
            facts.spawn_called = true;
            facts.spawn_uncertain = true;
            facts.spawn_join_failed = true;
            let wall_ms = facts.wall_ms;
            return ProcessCompletion::CleanupUnverified {
                reason: "spawn_uncertain",
                facts: Some(facts),
                wall_ms,
            };
        }
    };
    let mut child = match spawned {
        Ok(child) => child,
        Err(error) => {
            let mut facts = ProcessFacts::empty(started);
            facts.spawn_called = true;
            facts.spawn_uncertain = true;
            facts.spawn_errno = error.raw_os_error();
            let wall_ms = facts.wall_ms;
            return ProcessCompletion::CleanupUnverified {
                reason: "spawn_uncertain",
                facts: Some(facts),
                wall_ms,
            };
        }
    };
    let spawn_elapsed_ms = elapsed_ms(started);
    let Some(raw_pid) = child.id() else {
        if let Some(raw) = registered.and_then(Pid::from_raw) {
            let _ = kill_process_group(raw, Signal::KILL);
        }
        return ProcessCompletion::CleanupUnverified {
            reason: "child_identity_unverified",
            facts: None,
            wall_ms: elapsed_ms(started),
        };
    };
    if i32::try_from(raw_pid).ok() != registered {
        if let Some(raw) = registered.and_then(Pid::from_raw) {
            let _ = kill_process_group(raw, Signal::KILL);
        }
        return ProcessCompletion::CleanupUnverified {
            reason: "child_identity_unverified",
            facts: None,
            wall_ms: elapsed_ms(started),
        };
    }
    let Some(pgid) = i32::try_from(raw_pid)
        .ok()
        .and_then(Pid::from_raw)
        .filter(|pid| pid.as_raw_nonzero().get() > 1 && *pid != getpgrp())
    else {
        return ProcessCompletion::CleanupUnverified {
            reason: "process_group_unverified",
            facts: None,
            wall_ms: elapsed_ms(started),
        };
    };
    let mut fallback = LastResortGroup { pgid, armed: true };
    let (Some(stdin), Some(stdout), Some(stderr)) =
        (child.stdin.take(), child.stdout.take(), child.stderr.take())
    else {
        return ProcessCompletion::CleanupUnverified {
            reason: "pipe_ownership_unverified",
            facts: None,
            wall_ms: elapsed_ms(started),
        };
    };
    let mut state = State {
        stdin: Some(stdin),
        stdout: Output::new(stdout, spec.stdout_limit),
        stderr: Output::new(stderr, spec.stderr_limit),
        input: spec.stdin,
        written: 0,
        stdin_broken_pipe: false,
        stdin_errno: None,
        observed: None,
        status: None,
        wait_errno: None,
        wait_done: false,
        rusage: None,
        rusage_error_errno: None,
        timed_out: interrupted == Some(InterruptionReason::Timeout),
        cancelled: interrupted == Some(InterruptionReason::Cancelled),
        panicked: false,
        interrupt: None,
        cleanup_started: false,
        cleanup: CleanupFacts {
            group_kill_errno: external_kill_errno,
            ..CleanupFacts::default()
        },
        cleanup_timer: None,
        #[cfg(test)]
        faults: spec.faults,
        #[cfg(test)]
        fault_observations: Vec::new(),
    };
    // Constructing wait does not reap. It is never polled until the one final
    // group signal has been sent by begin_cleanup.
    let mut wait = Box::pin(child.wait());
    let mut deadline_timer = Box::pin(sleep_until(deadline));
    let mut tick = Box::pin(sleep_until(Instant::now() + Duration::from_millis(10)));
    std::future::poll_fn(|cx| {
        if tick.as_mut().poll(cx).is_ready() {
            tick.as_mut()
                .reset(Instant::now() + Duration::from_millis(10));
        }
        if !state.cleanup_started {
            state.cancelled |= cancel.requested();
            state.timed_out |= deadline_timer.as_mut().poll(cx).is_ready();
            if state.cancelled {
                state.begin_cleanup(pgid, Some(InterruptionReason::Cancelled));
            } else if state.timed_out {
                state.begin_cleanup(pgid, Some(InterruptionReason::Timeout));
            }
        }
        let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            let mut progressed = false;
            #[cfg(test)]
            {
                if state.faults.panic_once {
                    state.faults.panic_once = false;
                    state.fault_observations.push("panic_once");
                    panic!("fixed B2 synthetic panic");
                }
                if let Some(errno) = state.faults.io_errno_once.take() {
                    state.fault_observations.push("io_errno_once");
                    state.stdin_errno = Some(errno);
                }
                if let Some(errno) = state.faults.wait_errno_once.take() {
                    state.fault_observations.push("wait_errno_once");
                    state.wait_errno = Some(errno);
                }
                if state.faults.close_reader_without_eof {
                    state.faults.close_reader_without_eof = false;
                    state.fault_observations.push("close_reader_without_eof");
                    state.stdout.stream.take();
                }
            }
            if !state.cleanup_started {
                progressed |= state.poll_input(cx);
            }
            progressed |= state.stdout.poll_one(cx, state.cleanup_started);
            progressed |= state.stderr.poll_one(cx, state.cleanup_started);
            if !state.cleanup_started {
                progressed |= state.observe_direct(pgid);
            }
            progressed
        }));
        let mut progressed = match result {
            Ok(progressed) => progressed,
            Err(_) => {
                state.panicked = true;
                true
            }
        };
        if !state.cleanup_started {
            let reason = if state.stdout.limited {
                Some(InterruptionReason::StdoutLimit)
            } else if state.stderr.limited {
                Some(InterruptionReason::StderrLimit)
            } else if state.io_error() || state.panicked {
                Some(InterruptionReason::IoFailure)
            } else {
                None
            };
            if reason.is_some() {
                state.begin_cleanup(pgid, reason);
            } else if state.ready_for_final_signal() {
                state.begin_cleanup(pgid, None);
            }
        }
        if state.cleanup_started {
            progressed |= state.poll_reap(cx, &mut wait);
            state.check_group(pgid);
            state.cleanup.direct_child_reaped = state.status.is_some();
            state.cleanup.stdout_eof = state.stdout.eof;
            state.cleanup.stderr_eof = state.stderr.eof;
            if state.all_finished()
                && state.cleanup.group_gone
                && state.cleanup.group_kill_errno.is_none()
                && state.cleanup.group_check_errno.is_none()
            {
                state.cleanup.complete = true;
                return Poll::Ready(());
            }
            if state
                .cleanup_timer
                .as_mut()
                .is_some_and(|timer| timer.as_mut().poll(cx).is_ready())
            {
                state.cleanup.deadline_expired = true;
                return Poll::Ready(());
            }
        }
        if progressed {
            cx.waker().wake_by_ref();
        }
        Poll::Pending
    })
    .await;
    drop(wait);
    let signal = state.status.and_then(|status| status.signal());
    let returncode = state.status.and_then(|status| status.code());
    let io_error = state.io_error();
    let facts = ProcessFacts {
        pid: Some(raw_pid),
        pgid: Some(pgid.as_raw_nonzero().get()),
        returncode,
        signal,
        stdout: state.stdout.bytes,
        stderr: state.stderr.bytes,
        spawn_called: true,
        spawn_uncertain: false,
        spawn_errno: None,
        spawn_join_failed: false,
        timed_out: state.timed_out,
        stdout_limited: state.stdout.limited,
        stderr_limited: state.stderr.limited,
        cancelled: state.cancelled,
        io_error,
        panicked: state.panicked,
        stdin_written: state.written,
        stdin_broken_pipe: state.stdin_broken_pipe,
        io_error_errno: state
            .stdin_errno
            .or(state.stdout.errno)
            .or(state.stderr.errno),
        wait_error_errno: state.wait_errno,
        discarded_after_limit: state
            .stdout
            .discarded
            .saturating_add(state.stderr.discarded),
        wall_ms: elapsed_ms(started),
        spawn_elapsed_ms,
        rusage: state.rusage,
        rusage_error_errno: state.rusage_error_errno,
        cleanup: state.cleanup,
        #[cfg(test)]
        fault_observations: state.fault_observations,
    };
    if facts.cleanup.complete {
        fallback.armed = false;
        if let Some(reason) = state.interrupt {
            ProcessCompletion::Interrupted { reason, facts }
        } else {
            ProcessCompletion::Exited(facts)
        }
    } else {
        // Once wait_done is true the leader may have been reaped. Never use
        // the stale PGID as a last-resort signal target after that point.
        fallback.armed = !state.wait_done;
        let wall_ms = facts.wall_ms;
        ProcessCompletion::CleanupUnverified {
            reason: "cleanup_unverified",
            facts: Some(facts),
            wall_ms,
        }
    }
}
