//! POSIX one-shot process execution for macOS and Linux.
//!
//! This module intentionally implements only the narrow v25 invoke shape:
//! explicit absolute argv0 plus one artifact argument, exact environment, new
//! process group, piped stdin/stdout/stderr, bounded output, deadline, reap,
//! and best-effort process-group cleanup. It is not a general-purpose sandbox.

use std::collections::BTreeMap;
use std::fs;
use std::io;
use std::os::unix::io::{IntoRawFd, RawFd};
use std::os::unix::process::CommandExt;
use std::process::{Child, Command, Stdio};
use std::thread;
use std::time::{Duration, Instant};

use crate::classify::{CleanupObservation, ExitObservation};
use crate::execution_fd::PrivateExecutionFile;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum SpawnFaultInjection {
    #[default]
    None,
    CleanupVerifyUnproven,
    StdoutOverCap,
    StderrOverCap,
    SpawnNotStarted,
    CorruptStdinWrite,
    CorruptStderrRead,
    FailBeforeReap,
    ForceTimeout,
    KillChildSignal,
    ProcessGroupKillFailOnceAndCleanupVerifyUnproven,
}

#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct SpawnStageEvents {
    pub stdin_write: bool,
    pub stdin_write_corrupted: bool,
    pub stdout_read: bool,
    pub stdout_overcap_injected: bool,
    pub stderr_read: bool,
    pub stderr_read_corrupted: bool,
    pub stderr_overcap_injected: bool,
    pub deadline_wait: bool,
    pub child_exit: bool,
    pub child_reap: bool,
    pub process_group_kill: bool,
    pub process_group_kill_fault_injected: bool,
    pub cleanup_verify: bool,
}

#[derive(Clone, Debug)]
pub struct OneShotSpec {
    pub argv0: String,
    pub verified_artifact_bytes: Vec<u8>,
    pub cwd: String,
    pub env: BTreeMap<String, String>,
    pub request_wire: Vec<u8>,
    pub timeout_ms: u64,
    pub stdout_cap: usize,
    pub stderr_cap: usize,
    pub cleanup_margin_ms: u64,
    pub fault_injection: SpawnFaultInjection,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct OneShotOutcome {
    pub exit: ExitObservation,
    pub stdout: Vec<u8>,
    pub stderr: Vec<u8>,
    pub stdout_limit_exceeded: bool,
    pub stderr_truncated: bool,
    pub cleanup: CleanupObservation,
    pub elapsed_ms: u64,
    pub events: SpawnStageEvents,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum OneShotError {
    SpawnNotStarted(String),
    IoAfterSpawn(String),
}

fn invalid_input(message: &str) -> OneShotError {
    OneShotError::SpawnNotStarted(format!("invalid spawn input: {message}"))
}

pub fn run_one_shot(spec: &OneShotSpec) -> Result<OneShotOutcome, OneShotError> {
    validate_spec(spec)?;
    let execution_file =
        PrivateExecutionFile::create(&spec.verified_artifact_bytes).map_err(|err| {
            OneShotError::SpawnNotStarted(format!(
                "cannot create private verified execution file: {err}"
            ))
        })?;
    execution_file.rewind().map_err(|err| {
        OneShotError::SpawnNotStarted(format!(
            "cannot rewind private verified execution fd: {err}"
        ))
    })?;
    let execution_fd = execution_file.fd();
    let cloexec_guard = execution_file.clear_cloexec_for_spawn().map_err(|err| {
        OneShotError::SpawnNotStarted(format!(
            "cannot prepare private verified execution fd inheritance: {err}"
        ))
    })?;
    let inheritable_fds = inheritable_fds_except(execution_fd).map_err(|err| {
        OneShotError::SpawnNotStarted(format!("cannot enumerate inheritable fds: {err}"))
    })?;

    let mut command = Command::new(&spec.argv0);
    command
        .arg(execution_file.fd_path())
        .current_dir(&spec.cwd)
        .env_clear()
        .envs(&spec.env)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .process_group(0);

    // Rust std does not promise to close arbitrary inherited non-CLOEXEC fds.
    // Close exactly those fds in the forked child, with the verified execution
    // fd filtered out before the closure is created. CLOEXEC fds need not be
    // closed here because exec closes them, and closing them could destroy the
    // std error pipe that proves exec failure. The Vec was fully allocated
    // before fork; the closure performs no allocation.
    unsafe {
        command.pre_exec(move || {
            for &fd in &inheritable_fds {
                if fd > 2 {
                    let flags = libc::fcntl(fd, libc::F_GETFD);
                    if flags >= 0 && flags & libc::FD_CLOEXEC == 0 {
                        libc::close(fd);
                    }
                }
            }
            Ok(())
        });
    }

    if spec.fault_injection == SpawnFaultInjection::SpawnNotStarted {
        command.current_dir(format!("{}/__v25_spawn_not_started_missing__", spec.cwd));
    }
    let spawn_result = command.spawn();
    drop(cloexec_guard);
    let mut child = match spawn_result {
        Ok(child) => child,
        Err(err) => {
            return Err(OneShotError::SpawnNotStarted(format!(
                "spawn/exec failed before target start: {err}"
            )));
        }
    };
    let pid = child.id() as libc::pid_t;
    let start = Instant::now();
    if spec.fault_injection == SpawnFaultInjection::KillChildSignal {
        let _ = kill_process_group(pid, libc::SIGKILL);
    }

    let stdin_fd = child.stdin.take().expect("piped stdin").into_raw_fd();
    let stdout_fd = child.stdout.take().expect("piped stdout").into_raw_fd();
    let stderr_fd = child.stderr.take().expect("piped stderr").into_raw_fd();

    let mut stdin_fd = Some(stdin_fd);
    let mut stdout_fd = Some(stdout_fd);
    let mut stderr_fd = Some(stderr_fd);
    for fd in [stdin_fd, stdout_fd, stderr_fd].into_iter().flatten() {
        if let Err(err) = set_nonblocking(fd) {
            close_owned(&mut stdin_fd);
            close_owned(&mut stdout_fd);
            close_owned(&mut stderr_fd);
            let _ = kill_process_group(pid, libc::SIGKILL);
            let _ = child.wait();
            return Err(OneShotError::IoAfterSpawn(format!(
                "cannot set pipe nonblocking: {err}"
            )));
        }
    }

    let pump = pump_io(
        &mut child,
        pid,
        &mut stdin_fd,
        &mut stdout_fd,
        &mut stderr_fd,
        spec,
        start,
    );

    close_owned(&mut stdin_fd);
    close_owned(&mut stdout_fd);
    close_owned(&mut stderr_fd);

    let mut pump = match pump {
        Ok(pump) => pump,
        Err(err) => {
            let _ = kill_process_group(pid, libc::SIGKILL);
            let _ = child.wait();
            return Err(OneShotError::IoAfterSpawn(format!(
                "pipe/deadline pump failed: {err}"
            )));
        }
    };

    // Preserve the leader unreaped until the final group signal. A successful
    // one-shot leader is already dead at this point; this signal is for same-
    // group descendants only. ESRCH is acceptable but not proof by itself.
    if spec.fault_injection == SpawnFaultInjection::ProcessGroupKillFailOnceAndCleanupVerifyUnproven
    {
        // Inject a mis-targeted first kill at the process_group.kill boundary:
        // the leader pid is signalled rather than the process group. If a fixture
        // descendant keeps the group present, that survival is observed as a real
        // runtime effect. The subsequent correct group kill is mandatory cleanup
        // and prevents the injection itself from leaking processes.
        let _ = unsafe { libc::kill(pid, libc::SIGKILL) };
        pump.events.process_group_kill = true;
        if matches!(process_group_absent(pid), Ok(false)) {
            pump.events.process_group_kill_fault_injected = true;
        }
        let _ = kill_process_group(pid, libc::SIGKILL);
    } else {
        let _ = kill_process_group(pid, libc::SIGKILL);
        pump.events.process_group_kill = true;
    }

    let status = match child.wait() {
        Ok(status) => status,
        Err(err) => {
            return Err(OneShotError::IoAfterSpawn(format!(
                "cannot reap direct child: {err}"
            )));
        }
    };
    if spec.fault_injection == SpawnFaultInjection::FailBeforeReap {
        return Err(OneShotError::IoAfterSpawn(
            "injected child.reap fail_before fault after direct-child cleanup".to_owned(),
        ));
    }
    pump.events.child_reap = true;

    let cleanup = match spec.fault_injection {
        SpawnFaultInjection::CleanupVerifyUnproven
        | SpawnFaultInjection::ProcessGroupKillFailOnceAndCleanupVerifyUnproven => {
            let _ = verify_process_group_absent(pid, spec.cleanup_margin_ms);
            CleanupObservation::Unproven
        }
        SpawnFaultInjection::None
        | SpawnFaultInjection::StdoutOverCap
        | SpawnFaultInjection::StderrOverCap
        | SpawnFaultInjection::SpawnNotStarted
        | SpawnFaultInjection::CorruptStdinWrite
        | SpawnFaultInjection::CorruptStderrRead
        | SpawnFaultInjection::FailBeforeReap
        | SpawnFaultInjection::ForceTimeout
        | SpawnFaultInjection::KillChildSignal => {
            verify_process_group_absent(pid, spec.cleanup_margin_ms)
        }
    };
    pump.events.cleanup_verify = true;
    let exit = if pump.timed_out {
        ExitObservation::Timeout
    } else if let Some(code) = status.code() {
        ExitObservation::Code(code)
    } else {
        use std::os::unix::process::ExitStatusExt;
        ExitObservation::Signal(status.signal().unwrap_or(-1))
    };

    if pump.timed_out && cleanup == CleanupObservation::VerifiedClean {
        pump.cleanup_group_unproven = false;
    }

    let cleanup = if pump.cleanup_group_unproven {
        CleanupObservation::Unproven
    } else {
        cleanup
    };

    Ok(OneShotOutcome {
        exit,
        stdout: pump.stdout,
        stderr: pump.stderr,
        stdout_limit_exceeded: pump.stdout_limit_exceeded,
        stderr_truncated: pump.stderr_truncated,
        cleanup,
        elapsed_ms: start.elapsed().as_millis().min(u128::from(u64::MAX)) as u64,
        events: pump.events,
    })
}

fn validate_spec(spec: &OneShotSpec) -> Result<(), OneShotError> {
    if spec.argv0.is_empty() || !spec.argv0.starts_with('/') || spec.argv0.contains('\0') {
        return Err(invalid_input("argv0 must be an absolute NUL-free path"));
    }
    if spec.cwd.is_empty() || !spec.cwd.starts_with('/') || spec.cwd.contains('\0') {
        return Err(invalid_input("cwd must be an absolute NUL-free path"));
    }
    if spec.timeout_ms == 0 {
        return Err(invalid_input("timeout must be positive"));
    }
    for (key, value) in &spec.env {
        if key.is_empty() || key.contains('=') || key.contains('\0') || value.contains('\0') {
            return Err(invalid_input(
                "environment entries must be flat and NUL-free",
            ));
        }
    }
    Ok(())
}

struct PumpOutcome {
    stdout: Vec<u8>,
    stderr: Vec<u8>,
    stdout_limit_exceeded: bool,
    stderr_truncated: bool,
    timed_out: bool,
    cleanup_group_unproven: bool,
    events: SpawnStageEvents,
}

#[allow(clippy::too_many_arguments)]
fn pump_io(
    child: &mut Child,
    pid: libc::pid_t,
    stdin_fd: &mut Option<RawFd>,
    stdout_fd: &mut Option<RawFd>,
    stderr_fd: &mut Option<RawFd>,
    spec: &OneShotSpec,
    start: Instant,
) -> io::Result<PumpOutcome> {
    let mut stdin_offset = 0usize;
    let mut stdout = Vec::new();
    let mut stderr = Vec::new();
    let mut stdout_total = 0u64;
    let mut stderr_total = 0u64;
    let mut stdout_limit_exceeded = false;
    let mut stderr_truncated = false;
    let mut stdout_eof = false;
    let mut stderr_eof = false;
    let mut exit_observed = false;
    let mut timed_out = false;
    let mut kill_sent_at: Option<Instant> = None;
    let action_deadline = if spec.fault_injection == SpawnFaultInjection::ForceTimeout {
        start
    } else {
        start + Duration::from_millis(spec.timeout_ms)
    };
    let cleanup_margin = Duration::from_millis(spec.cleanup_margin_ms);
    let mut stdout_overcap_injection_pending =
        spec.fault_injection == SpawnFaultInjection::StdoutOverCap;
    let mut stderr_overcap_injection_pending =
        spec.fault_injection == SpawnFaultInjection::StderrOverCap;
    let mut events = SpawnStageEvents::default();
    let mut request_wire = spec.request_wire.clone();
    if spec.fault_injection == SpawnFaultInjection::CorruptStdinWrite && !request_wire.is_empty() {
        request_wire[0] = 0xff;
    }

    loop {
        if exit_observed && stdin_fd.is_some() {
            close_owned(stdin_fd);
        }
        if stdin_fd.is_some() && stdin_offset == request_wire.len() {
            close_owned(stdin_fd);
        }

        match observe_child_exit(pid) {
            Ok(true) => {
                exit_observed = true;
                events.child_exit = true;
            }
            Ok(false) => {}
            Err(_) => {
                if child.try_wait()?.is_some() {
                    exit_observed = true;
                    events.child_exit = true;
                }
            }
        }

        let now = Instant::now();
        if !timed_out && now >= action_deadline {
            timed_out = true;
            events.deadline_wait = true;
            let _ = kill_process_group(pid, libc::SIGKILL);
            kill_sent_at = Some(now);
            close_owned(stdin_fd);
        }

        if exit_observed && stdout_eof && stderr_eof {
            break;
        }
        if let Some(kill_at) = kill_sent_at
            && kill_at.elapsed() >= cleanup_margin
            && !(exit_observed && stdout_eof && stderr_eof)
        {
            return Ok(PumpOutcome {
                stdout,
                stderr,
                stdout_limit_exceeded,
                stderr_truncated,
                timed_out,
                cleanup_group_unproven: true,
                events,
            });
        }

        let mut pollfds = Vec::with_capacity(3);
        let mut fd_roles = Vec::with_capacity(3);
        if let Some(fd) = *stdin_fd {
            pollfds.push(libc::pollfd {
                fd,
                events: libc::POLLOUT,
                revents: 0,
            });
            fd_roles.push(0u8);
        }
        if let Some(fd) = *stdout_fd
            && !stdout_eof
        {
            pollfds.push(libc::pollfd {
                fd,
                events: libc::POLLIN,
                revents: 0,
            });
            fd_roles.push(1u8);
        }
        if let Some(fd) = *stderr_fd
            && !stderr_eof
        {
            pollfds.push(libc::pollfd {
                fd,
                events: libc::POLLIN,
                revents: 0,
            });
            fd_roles.push(2u8);
        }

        if pollfds.is_empty() {
            thread::sleep(Duration::from_millis(1));
            continue;
        }

        let remaining = action_deadline.saturating_duration_since(Instant::now());
        let poll_timeout = if timed_out {
            10
        } else {
            remaining.as_millis().clamp(1, 10) as libc::c_int
        };
        let count = unsafe {
            libc::poll(
                pollfds.as_mut_ptr(),
                pollfds.len() as libc::nfds_t,
                poll_timeout,
            )
        };
        if count < 0 {
            let err = io::Error::last_os_error();
            if err.kind() == io::ErrorKind::Interrupted {
                continue;
            }
            return Err(err);
        }
        if count == 0 {
            continue;
        }

        for (index, role) in fd_roles.iter().copied().enumerate() {
            let revents = pollfds[index].revents;
            if revents == 0 {
                continue;
            }
            match role {
                0 => {
                    if revents & (libc::POLLOUT | libc::POLLERR | libc::POLLHUP) != 0 {
                        match write_stdin(
                            pollfds[index].fd,
                            &request_wire,
                            &mut stdin_offset,
                            &mut events,
                            spec.fault_injection == SpawnFaultInjection::CorruptStdinWrite,
                        )? {
                            WriteResult::Done | WriteResult::Closed => close_owned(stdin_fd),
                            WriteResult::Open => {}
                        }
                    }
                }
                1 => {
                    if revents & (libc::POLLIN | libc::POLLHUP | libc::POLLERR) != 0 {
                        let read_bytes = read_stream(
                            pollfds[index].fd,
                            spec.stdout_cap,
                            &mut stdout,
                            &mut stdout_total,
                            &mut stdout_limit_exceeded,
                            &mut stdout_eof,
                        )?;
                        if read_bytes > 0 {
                            events.stdout_read = true;
                        }
                        if read_bytes > 0 && stdout_overcap_injection_pending {
                            inject_stream_over_cap(
                                spec.stdout_cap,
                                &mut stdout,
                                &mut stdout_total,
                                &mut stdout_limit_exceeded,
                            );
                            stdout_overcap_injection_pending = false;
                            events.stdout_overcap_injected = true;
                        }
                    }
                }
                _ => {
                    if revents & (libc::POLLIN | libc::POLLHUP | libc::POLLERR) != 0 {
                        let read_bytes = read_stream(
                            pollfds[index].fd,
                            spec.stderr_cap,
                            &mut stderr,
                            &mut stderr_total,
                            &mut stderr_truncated,
                            &mut stderr_eof,
                        )?;
                        if read_bytes > 0 {
                            events.stderr_read = true;
                            if spec.fault_injection == SpawnFaultInjection::CorruptStderrRead
                                && !events.stderr_read_corrupted
                                && !stderr.is_empty()
                            {
                                stderr[0] ^= 0xff;
                                events.stderr_read_corrupted = true;
                            }
                        }
                        if read_bytes > 0 && stderr_overcap_injection_pending {
                            inject_stream_over_cap(
                                spec.stderr_cap,
                                &mut stderr,
                                &mut stderr_total,
                                &mut stderr_truncated,
                            );
                            stderr_overcap_injection_pending = false;
                            events.stderr_overcap_injected = true;
                        }
                    }
                }
            }
        }
    }

    Ok(PumpOutcome {
        stdout,
        stderr,
        stdout_limit_exceeded,
        stderr_truncated,
        timed_out,
        cleanup_group_unproven: false,
        events,
    })
}

enum WriteResult {
    Open,
    Done,
    Closed,
}

fn write_stdin(
    fd: RawFd,
    bytes: &[u8],
    offset: &mut usize,
    events: &mut SpawnStageEvents,
    corruption_armed: bool,
) -> io::Result<WriteResult> {
    if *offset >= bytes.len() {
        return Ok(WriteResult::Done);
    }
    let remaining = &bytes[*offset..];
    let written = unsafe { libc::write(fd, remaining.as_ptr().cast(), remaining.len()) };
    if written > 0 {
        events.stdin_write = true;
        if corruption_armed {
            events.stdin_write_corrupted = true;
        }
        *offset += written as usize;
        if *offset == bytes.len() {
            return Ok(WriteResult::Done);
        }
        return Ok(WriteResult::Open);
    }
    if written == 0 {
        return Ok(WriteResult::Open);
    }
    let err = io::Error::last_os_error();
    match err.kind() {
        io::ErrorKind::WouldBlock => Ok(WriteResult::Open),
        io::ErrorKind::BrokenPipe => Ok(WriteResult::Closed),
        io::ErrorKind::Interrupted => Ok(WriteResult::Open),
        _ => Err(err),
    }
}

#[allow(clippy::too_many_arguments)]
fn read_stream(
    fd: RawFd,
    cap: usize,
    retained: &mut Vec<u8>,
    total: &mut u64,
    over_cap: &mut bool,
    eof: &mut bool,
) -> io::Result<usize> {
    let mut buffer = [0u8; 8192];
    let mut bytes_read = 0usize;
    loop {
        let read = unsafe { libc::read(fd, buffer.as_mut_ptr().cast(), buffer.len()) };
        if read > 0 {
            let read = read as usize;
            bytes_read = bytes_read.saturating_add(read);
            *total = total.saturating_add(read as u64);
            if *total > cap as u64 {
                *over_cap = true;
            }
            let remaining_capacity = cap.saturating_sub(retained.len());
            let keep = remaining_capacity.min(read);
            retained.extend_from_slice(&buffer[..keep]);
            continue;
        }
        if read == 0 {
            *eof = true;
            return Ok(bytes_read);
        }
        let err = io::Error::last_os_error();
        match err.kind() {
            io::ErrorKind::WouldBlock => return Ok(bytes_read),
            io::ErrorKind::Interrupted => continue,
            _ => return Err(err),
        }
    }
}

fn inject_stream_over_cap(
    cap: usize,
    retained: &mut Vec<u8>,
    total: &mut u64,
    over_cap: &mut bool,
) {
    let target_total = cap as u64 + 1;
    if *total >= target_total {
        *over_cap = true;
        return;
    }
    let injected = target_total - *total;
    *total = target_total;
    *over_cap = true;
    let remaining_capacity = cap.saturating_sub(retained.len());
    let keep = remaining_capacity.min(injected as usize);
    let new_len = retained.len() + keep;
    retained.resize(new_len, b'x');
}

fn set_nonblocking(fd: RawFd) -> io::Result<()> {
    let flags = unsafe { libc::fcntl(fd, libc::F_GETFL) };
    if flags < 0 {
        return Err(io::Error::last_os_error());
    }
    if unsafe { libc::fcntl(fd, libc::F_SETFL, flags | libc::O_NONBLOCK) } < 0 {
        return Err(io::Error::last_os_error());
    }
    Ok(())
}

fn close_owned(fd: &mut Option<RawFd>) {
    if let Some(value) = fd.take() {
        unsafe {
            libc::close(value);
        }
    }
}

fn observe_child_exit(pid: libc::pid_t) -> io::Result<bool> {
    let mut info = unsafe { std::mem::zeroed::<libc::siginfo_t>() };
    let result = unsafe {
        libc::waitid(
            libc::P_PID,
            pid as libc::id_t,
            &mut info,
            libc::WEXITED | libc::WNOHANG | libc::WNOWAIT,
        )
    };
    if result < 0 {
        return Err(io::Error::last_os_error());
    }
    // POSIX requires si_pid to remain zero when WNOHANG finds no state change.
    // The field exists on both the macOS and Linux siginfo layouts used by libc.
    let observed = unsafe { info.si_pid() } == pid;
    Ok(observed)
}

fn kill_process_group(pgid: libc::pid_t, signal: libc::c_int) -> io::Result<()> {
    if unsafe { libc::killpg(pgid, signal) } == 0 {
        Ok(())
    } else {
        Err(io::Error::last_os_error())
    }
}

fn process_group_absent(pgid: libc::pid_t) -> io::Result<bool> {
    match kill_process_group(pgid, 0) {
        Ok(()) => Ok(false),
        Err(err) if err.raw_os_error() == Some(libc::ESRCH) => Ok(true),
        Err(err) => Err(err),
    }
}

fn verify_process_group_absent(pgid: libc::pid_t, cleanup_margin_ms: u64) -> CleanupObservation {
    let deadline = Instant::now() + Duration::from_millis(cleanup_margin_ms);
    loop {
        match process_group_absent(pgid) {
            Ok(true) => return CleanupObservation::VerifiedClean,
            Ok(false) => {
                if Instant::now() >= deadline {
                    return CleanupObservation::Unproven;
                }
                thread::sleep(Duration::from_millis(2));
            }
            Err(err) if err.raw_os_error() == Some(libc::EPERM) => {
                // A zombie descendant can transiently make a macOS process-group
                // probe return EPERM even though the group is in the middle of
                // being reaped by its reaper. Treat it as still-present within
                // the bounded cleanup margin; persistent EPERM becomes unproven.
                if Instant::now() >= deadline {
                    return CleanupObservation::Unproven;
                }
                thread::sleep(Duration::from_millis(2));
            }
            Err(_) => return CleanupObservation::Failed,
        }
    }
}

fn fd_is_inheritable(fd: RawFd) -> bool {
    if fd <= 2 {
        return false;
    }
    let flags = unsafe { libc::fcntl(fd, libc::F_GETFD) };
    flags >= 0 && flags & libc::FD_CLOEXEC == 0
}

fn inheritable_fds_except(exempted_fd: RawFd) -> io::Result<Vec<RawFd>> {
    let mut fds = inheritable_fds()?;
    fds.retain(|fd| *fd != exempted_fd);
    Ok(fds)
}

fn inheritable_fds() -> io::Result<Vec<RawFd>> {
    for directory in ["/proc/self/fd", "/dev/fd"] {
        if let Ok(entries) = fs::read_dir(directory) {
            let mut result = Vec::new();
            for entry in entries {
                let entry = entry?;
                if let Some(name) = entry.file_name().to_str()
                    && let Ok(fd) = name.parse::<RawFd>()
                    && fd_is_inheritable(fd)
                {
                    result.push(fd);
                }
            }
            result.sort_unstable();
            result.dedup();
            return Ok(result);
        }
    }

    let max = unsafe { libc::sysconf(libc::_SC_OPEN_MAX) };
    if max <= 3 {
        return Ok(Vec::new());
    }
    let max = max.min(1_048_576) as RawFd;
    Ok((3..max).filter(|fd| fd_is_inheritable(*fd)).collect())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicU64, Ordering};
    use std::time::{SystemTime, UNIX_EPOCH};

    static NEXT_TEMP: AtomicU64 = AtomicU64::new(0);

    fn tempdir() -> std::path::PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .expect("clock")
            .as_nanos();
        let path = std::env::temp_dir().join(format!(
            "v25-process-spawn-test-{}-{nanos}-{}",
            std::process::id(),
            NEXT_TEMP.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).expect("create tempdir");
        fs::canonicalize(path).expect("canonical tempdir")
    }

    fn script_bytes(body: &str) -> Vec<u8> {
        body.as_bytes().to_vec()
    }

    fn python_spec(dir: &std::path::Path, script: Vec<u8>, request: Vec<u8>) -> OneShotSpec {
        OneShotSpec {
            argv0: crate::fixture::python_interpreter().expect("absolute python3"),
            verified_artifact_bytes: script,
            cwd: dir.to_string_lossy().into_owned(),
            env: BTreeMap::from([("LANG".to_owned(), "C".to_owned())]),
            request_wire: request,
            timeout_ms: 2_000,
            stdout_cap: 64 * 1024,
            stderr_cap: 16 * 1024,
            cleanup_margin_ms: 100,
            fault_injection: SpawnFaultInjection::None,
        }
    }

    #[test]
    fn dev_fd_is_inherited_and_readable_by_cat() {
        let dir = tempdir();
        let mut spec = python_spec(&dir, b"verified-fd-bytes".to_vec(), Vec::new());
        spec.argv0 = "/bin/cat".to_owned();
        let outcome = run_one_shot(&spec).expect("run");
        assert_eq!(outcome.exit, ExitObservation::Code(0));
        assert_eq!(outcome.stdout, b"verified-fd-bytes");
        std::fs::remove_dir_all(dir).expect("cleanup");
    }

    #[test]
    fn dev_fd_python_executes_print_script() {
        let dir = tempdir();
        let spec = python_spec(&dir, b"print('FDOK', flush=True)\n".to_vec(), Vec::new());
        let outcome = run_one_shot(&spec).expect("run");
        assert_eq!(
            outcome.stdout,
            b"FDOK\n",
            "exit={:?} stderr={}",
            outcome.exit,
            String::from_utf8_lossy(&outcome.stderr)
        );
        std::fs::remove_dir_all(dir).expect("cleanup");
    }

    #[test]
    fn one_shot_success_reads_exact_response() {
        let dir = tempdir();
        let script = script_bytes(
            r#"
import sys
sys.stdin.read()
sys.stdout.write('{"v":2,"ok":true,"result":{"value":null}}\n')
sys.stdout.flush()
"#,
        );
        let spec = python_spec(&dir, script, b"{}\n".to_vec());
        let outcome = run_one_shot(&spec).expect("run");
        assert_eq!(outcome.exit, ExitObservation::Code(0));
        assert_eq!(
            outcome.stdout,
            b"{\"v\":2,\"ok\":true,\"result\":{\"value\":null}}\n",
            "exit={:?} stderr={}",
            outcome.exit,
            String::from_utf8_lossy(&outcome.stderr)
        );
        assert_eq!(outcome.cleanup, CleanupObservation::VerifiedClean);
        std::fs::remove_dir_all(dir).expect("cleanup");
    }

    #[test]
    fn spawn_failure_is_proven_not_started() {
        let dir = tempdir();
        let spec = OneShotSpec {
            argv0: "/definitely/not/a/runtime".to_owned(),
            ..python_spec(&dir, b"print('not used')\n".to_vec(), b"{}\n".to_vec())
        };
        let result = run_one_shot(&spec);
        assert!(matches!(result, Err(OneShotError::SpawnNotStarted(_))));
        std::fs::remove_dir_all(dir).expect("cleanup");
    }

    #[test]
    fn stderr_over_cap_truncates_but_does_not_kill_valid_frame() {
        let dir = tempdir();
        let script = script_bytes(
            r#"
import sys
sys.stdin.read()
sys.stderr.write('x' * 20000)
sys.stderr.flush()
sys.stdout.write('{"v":2,"ok":true,"result":{"value":null}}\n')
sys.stdout.flush()
"#,
        );
        let spec = python_spec(&dir, script, b"{}\n".to_vec());
        let outcome = run_one_shot(&spec).expect("run");
        assert_eq!(outcome.exit, ExitObservation::Code(0));
        assert!(outcome.stderr_truncated);
        assert_eq!(outcome.stderr.len(), 16 * 1024);
        assert!(outcome.stdout.ends_with(b"}\n"));
        std::fs::remove_dir_all(dir).expect("cleanup");
    }

    #[test]
    fn stdout_over_cap_continues_drain() {
        let dir = tempdir();
        let script = script_bytes(
            r#"
import sys
sys.stdin.read()
sys.stdout.write('x' * 70000)
sys.stdout.flush()
"#,
        );
        let spec = python_spec(&dir, script, b"{}\n".to_vec());
        let outcome = run_one_shot(&spec).expect("run");
        assert_eq!(outcome.exit, ExitObservation::Code(0));
        assert!(outcome.stdout_limit_exceeded);
        assert_eq!(outcome.stdout.len(), 64 * 1024);
        std::fs::remove_dir_all(dir).expect("cleanup");
    }

    #[test]
    fn timeout_kills_and_reaps_process_group() {
        let dir = tempdir();
        let script = script_bytes(
            r#"
import time
time.sleep(30)
"#,
        );
        let mut spec = python_spec(&dir, script, b"{}\n".to_vec());
        spec.timeout_ms = 100;
        spec.cleanup_margin_ms = 200;
        let outcome = run_one_shot(&spec).expect("run");
        assert_eq!(outcome.exit, ExitObservation::Timeout);
        assert_eq!(outcome.cleanup, CleanupObservation::VerifiedClean);
        std::fs::remove_dir_all(dir).expect("cleanup");
    }

    #[test]
    fn noncloexec_extra_fd_is_closed_but_execution_fd_survives() {
        let dir = tempdir();
        let probe = dir.join("probe");
        fs::write(&probe, b"probe").expect("write probe");
        let probe_cstring =
            std::ffi::CString::new(probe.to_string_lossy().as_bytes()).expect("probe path cstring");
        let fd = unsafe { libc::open(probe_cstring.as_ptr(), libc::O_RDONLY) };
        assert!(fd >= 0);
        let flags = unsafe { libc::fcntl(fd, libc::F_GETFD) };
        assert!(flags >= 0);
        assert_eq!(
            unsafe { libc::fcntl(fd, libc::F_SETFD, flags & !libc::FD_CLOEXEC) },
            0
        );
        let script = script_bytes(
            r#"
import os, sys
sys.stdin.read()
probe = int(os.environ.get('PROBE_FD', '-1'))
exists = False
if probe >= 0:
    try:
        os.fstat(probe)
        exists = True
    except OSError:
        exists = False
exec_fd = -1
try:
    exec_fd = int(sys.argv[0].rsplit('/', 1)[1])
except (IndexError, ValueError):
    exec_fd = -1
exec_exists = False
if exec_fd >= 0:
    try:
        os.fstat(exec_fd)
        exec_exists = True
    except OSError:
        exec_exists = False
value = ('extra' if exists else 'clean') + ':' + ('fdopen' if exec_exists else 'fdclosed') + ':' + ('argvfd' if sys.argv[0].startswith('/dev/fd/') else 'argvpath')
sys.stdout.write('{"v":2,"ok":true,"result":{"value":"' + value + '"}}\n')
sys.stdout.flush()
"#,
        );
        let mut spec = python_spec(&dir, script, b"{}\n".to_vec());
        spec.env.insert("PROBE_FD".to_owned(), fd.to_string());
        let outcome = run_one_shot(&spec).expect("run");
        unsafe { libc::close(fd) };
        assert!(
            String::from_utf8_lossy(&outcome.stdout).contains("clean:fdopen:argvfd"),
            "stdout was {}; exit={:?}; stderr={}",
            String::from_utf8_lossy(&outcome.stdout),
            outcome.exit,
            String::from_utf8_lossy(&outcome.stderr)
        );
        std::fs::remove_dir_all(dir).expect("cleanup");
    }

    #[test]
    fn process_group_kill_injection_observes_survivor_then_cleans_up() {
        let dir = tempdir();
        let script = script_bytes(
            r#"
import subprocess, sys
sys.stdin.read()
subprocess.Popen(
    [sys.executable, '-c', 'import time; time.sleep(5)'],
    stdin=subprocess.DEVNULL,
    stdout=subprocess.DEVNULL,
    stderr=subprocess.DEVNULL,
)
sys.stdout.write('{"v":2,"ok":true,"result":{"value":null}}\n')
sys.stdout.flush()
"#,
        );
        let mut spec = python_spec(
            &dir,
            script,
            b"{}
"
            .to_vec(),
        );
        spec.fault_injection =
            SpawnFaultInjection::ProcessGroupKillFailOnceAndCleanupVerifyUnproven;
        let outcome = run_one_shot(&spec).expect("run");
        assert_eq!(outcome.exit, ExitObservation::Code(0));
        assert!(outcome.events.process_group_kill);
        assert!(outcome.events.process_group_kill_fault_injected);
        assert_eq!(outcome.cleanup, CleanupObservation::Unproven);
        std::fs::remove_dir_all(dir).expect("cleanup");
    }

    #[test]
    fn child_process_group_id_is_child_pid() {
        let dir = tempdir();
        let script = script_bytes(
            r#"
import os, sys
sys.stdin.read()
value = 'yes' if os.getpid() == os.getpgrp() else 'no'
sys.stdout.write('{"v":2,"ok":true,"result":{"value":"' + value + '"}}\n')
sys.stdout.flush()
"#,
        );
        let spec = python_spec(&dir, script, b"{}\n".to_vec());
        let outcome = run_one_shot(&spec).expect("run");
        assert!(
            String::from_utf8_lossy(&outcome.stdout).contains("yes"),
            "stdout was {}",
            String::from_utf8_lossy(&outcome.stdout)
        );
        std::fs::remove_dir_all(dir).expect("cleanup");
    }
}
