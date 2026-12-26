//! Compile/config-checked live transport plumbing. The ureq seam is real
//! production-shaped code, but C1 verification never opens a live socket.

use std::fmt;
use std::io::{self, Read, Write};
use std::net::{Shutdown, SocketAddr, TcpStream, ToSocketAddrs};
use std::sync::mpsc::{self, RecvTimeoutError};
use std::sync::{Arc, Mutex, MutexGuard};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant as StdInstant};

use ureq::config::Config;
use ureq::http::Uri;
use ureq::tls::{RootCerts, TlsProvider};
use ureq::unversioned::resolver::{ResolvedSocketAddrs, Resolver};
use ureq::unversioned::transport::{
    Buffers, ConnectionDetails, Connector, LazyBuffers, NextTimeout, RustlsConnector, Transport,
};
use ureq::{Agent, Error, Timeout};

use crate::provider::deadline::{Check, HelperId, LifecycleErrorKind, Mono, Phase, WriteEvidence};
use crate::provider::guard::{HelperIdentity, MainIdentity};
use crate::provider::request::PreparedCall;
use crate::provider::transport::{
    BackendOutcome, ResponseFacts, ResponseMeta, Secret, SendContext, SendUncertainty,
    TransportBackend, TransportErrorKind, TransportResult,
};

#[derive(Debug)]
struct LiveError(&'static str);

impl fmt::Display for LiveError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(self.0)
    }
}

impl std::error::Error for LiveError {}

fn live_error(message: &'static str) -> Error {
    Error::Other(Box::new(LiveError(message)))
}

fn lock_recovering<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner())
}

/// Owner absolute deadline adapter. ureq only exposes relative phase timeouts;
/// every phase budget is capped by this owner value and zero remaining is an
/// error before ureq can promote it to a nonzero floor.
#[derive(Clone, Copy, Debug)]
pub struct LiveOwnerDeadline {
    at: StdInstant,
}

impl LiveOwnerDeadline {
    pub fn after(remaining: Duration) -> Self {
        Self {
            at: StdInstant::now() + remaining,
        }
    }

    pub fn remaining(self) -> Result<Duration, Error> {
        let Some(remaining) = self.at.checked_duration_since(StdInstant::now()) else {
            return Err(Error::Timeout(Timeout::Global));
        };
        if remaining.is_zero() {
            return Err(Error::Timeout(Timeout::Global));
        }
        Ok(remaining)
    }

    pub fn capped_phase_budget(self, timeout: NextTimeout) -> Result<Duration, Error> {
        let owner_remaining = self.remaining()?;
        if timeout.after.is_not_happening() {
            Ok(owner_remaining)
        } else if timeout.after.is_zero() {
            Err(Error::Timeout(timeout.reason))
        } else {
            Ok((*timeout.after).min(owner_remaining))
        }
    }
}

#[derive(Debug)]
struct RegisteredTcpStream {
    peer_addr: SocketAddr,
    clone_for_guard: TcpStream,
}

#[derive(Debug, Default)]
struct StreamCloneState {
    expired: bool,
    entries: Vec<RegisteredTcpStream>,
}

/// Owner-visible clones of live TCP streams. The deadline guard can shutdown
/// every clone without trusting ureq's relative timeout implementation.
#[derive(Clone)]
pub struct LiveStreamCloneRegistry {
    inner: Arc<Mutex<StreamCloneState>>,
}

impl Default for LiveStreamCloneRegistry {
    fn default() -> Self {
        Self::new()
    }
}

impl LiveStreamCloneRegistry {
    pub fn new() -> Self {
        Self {
            inner: Arc::new(Mutex::new(StreamCloneState::default())),
        }
    }

    fn register_before_handoff(
        &self,
        peer_addr: SocketAddr,
        clone_for_guard: TcpStream,
    ) -> Result<(), Error> {
        let mut state = lock_recovering(&self.inner);
        if state.expired {
            return match clone_for_guard.shutdown(Shutdown::Both) {
                Ok(()) => Err(Error::Timeout(Timeout::Connect)),
                Err(error) => Err(error.into()),
            };
        }
        state.entries.push(RegisteredTcpStream {
            peer_addr,
            clone_for_guard,
        });
        Ok(())
    }

    pub fn shutdown_all_for_deadline_guard(&self) -> Result<usize, Error> {
        let mut state = lock_recovering(&self.inner);
        state.expired = true;
        let mut count = 0;
        let mut first_error = None;
        for entry in state.entries.iter() {
            match entry.clone_for_guard.shutdown(Shutdown::Both) {
                Ok(()) => count += 1,
                Err(error) if error.kind() == io::ErrorKind::NotConnected => count += 1,
                Err(error) => {
                    if first_error.is_none() {
                        first_error = Some(error);
                    }
                }
            }
        }
        if let Some(error) = first_error {
            Err(error.into())
        } else {
            Ok(count)
        }
    }

    pub fn len(&self) -> usize {
        lock_recovering(&self.inner).entries.len()
    }

    pub fn peer_addrs(&self) -> Vec<SocketAddr> {
        lock_recovering(&self.inner)
            .entries
            .iter()
            .map(|entry| entry.peer_addr)
            .collect()
    }
}

impl fmt::Debug for LiveStreamCloneRegistry {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter
            .debug_struct("LiveStreamCloneRegistry")
            .field("len", &self.len())
            .finish()
    }
}

#[derive(Debug)]
struct RegisteredHelper {
    id: String,
    handle: JoinHandle<()>,
}

#[derive(Debug, Default)]
struct HelperJoinState {
    next: usize,
    helpers: Vec<RegisteredHelper>,
}

/// Owner-visible resolver helper join registry. Unlike ureq's default resolver
/// the JoinHandle is never dropped inside the resolver wait path.
#[derive(Clone)]
pub struct LiveHelperJoinRegistry {
    inner: Arc<Mutex<HelperJoinState>>,
}

impl Default for LiveHelperJoinRegistry {
    fn default() -> Self {
        Self::new()
    }
}

impl LiveHelperJoinRegistry {
    pub fn new() -> Self {
        Self {
            inner: Arc::new(Mutex::new(HelperJoinState::default())),
        }
    }

    fn register_before_wait(&self, handle: JoinHandle<()>) -> Result<String, Error> {
        let mut state = lock_recovering(&self.inner);
        state.next += 1;
        let id = format!("live-resolver-{}", state.next);
        state.helpers.push(RegisteredHelper {
            id: id.clone(),
            handle,
        });
        Ok(id)
    }

    fn drain_finished(&self) -> Vec<(String, std::thread::Result<()>)> {
        let mut drained = Vec::new();
        loop {
            let helper = {
                let mut state = lock_recovering(&self.inner);
                let Some(position) = state
                    .helpers
                    .iter()
                    .position(|helper| helper.handle.is_finished())
                else {
                    break;
                };
                state.helpers.remove(position)
            };
            drained.push((helper.id, helper.handle.join()));
        }
        drained
    }

    pub fn len(&self) -> usize {
        lock_recovering(&self.inner).helpers.len()
    }

    pub fn pending_ids(&self) -> Vec<String> {
        lock_recovering(&self.inner)
            .helpers
            .iter()
            .map(|helper| helper.id.clone())
            .collect()
    }
}

struct LiveTcpConnector {
    stream_clones: LiveStreamCloneRegistry,
    owner_deadline: LiveOwnerDeadline,
}

impl LiveTcpConnector {
    fn new(stream_clones: LiveStreamCloneRegistry, owner_deadline: LiveOwnerDeadline) -> Self {
        Self {
            stream_clones,
            owner_deadline,
        }
    }
}

impl fmt::Debug for LiveTcpConnector {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter
            .debug_struct("LiveTcpConnector")
            .field("stream_clones", &self.stream_clones)
            .field("owner_deadline", &self.owner_deadline)
            .finish()
    }
}

impl Connector<()> for LiveTcpConnector {
    type Out = LiveTcpTransport;

    fn connect(
        &self,
        details: &ConnectionDetails,
        chained: Option<()>,
    ) -> Result<Option<Self::Out>, Error> {
        if chained.is_some() {
            return Err(Error::ConnectionFailed);
        }
        let mut last_error = None;
        for addr in details.addrs.iter().copied() {
            match connect_one(
                addr,
                details.timeout,
                self.owner_deadline,
                details.config.no_delay(),
            ) {
                Ok(stream) => {
                    let clone_for_guard = stream.try_clone()?;
                    self.stream_clones
                        .register_before_handoff(addr, clone_for_guard)?;
                    let buffers = LazyBuffers::new(
                        details.config.input_buffer_size(),
                        details.config.output_buffer_size(),
                    );
                    return Ok(Some(LiveTcpTransport::new(
                        stream,
                        buffers,
                        self.owner_deadline,
                    )));
                }
                Err(error) => {
                    let retry_next_addr = matches!(&error, Error::Timeout(_))
                        || matches!(&error, Error::Io(io_error) if io_error.kind() == io::ErrorKind::ConnectionRefused);
                    if !retry_next_addr {
                        return Err(error);
                    }
                    last_error = Some(error);
                }
            }
        }
        Err(last_error.unwrap_or(Error::HostNotFound))
    }
}

fn connect_one(
    addr: SocketAddr,
    timeout: NextTimeout,
    owner_deadline: LiveOwnerDeadline,
    no_delay: bool,
) -> Result<TcpStream, Error> {
    let budget = owner_deadline.capped_phase_budget(timeout)?;
    let stream = map_io(TcpStream::connect_timeout(&addr, budget), timeout.reason)?;
    if no_delay {
        stream.set_nodelay(true)?;
    }
    Ok(stream)
}

struct LiveTcpTransport {
    stream: TcpStream,
    buffers: LazyBuffers,
    timeout_write: Option<Duration>,
    timeout_read: Option<Duration>,
    owner_deadline: LiveOwnerDeadline,
}

impl LiveTcpTransport {
    fn new(stream: TcpStream, buffers: LazyBuffers, owner_deadline: LiveOwnerDeadline) -> Self {
        Self {
            stream,
            buffers,
            timeout_write: None,
            timeout_read: None,
            owner_deadline,
        }
    }

    fn probe_is_open(&mut self) -> Result<bool, Error> {
        self.stream.set_nonblocking(true)?;
        let mut byte = [0_u8];
        let probe = self.stream.peek(&mut byte);
        self.stream.set_nonblocking(false)?;
        match probe {
            Err(error) if error.kind() == io::ErrorKind::WouldBlock => Ok(true),
            Ok(_) | Err(_) => Ok(false),
        }
    }
}

impl fmt::Debug for LiveTcpTransport {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter
            .debug_struct("LiveTcpTransport")
            .field("peer_addr", &self.stream.peer_addr().ok())
            .finish()
    }
}

impl Transport for LiveTcpTransport {
    fn buffers(&mut self) -> &mut dyn Buffers {
        &mut self.buffers
    }

    fn transmit_output(&mut self, amount: usize, timeout: NextTimeout) -> Result<(), Error> {
        let next_timeout = Some(self.owner_deadline.capped_phase_budget(timeout)?);
        if self.timeout_write != next_timeout {
            self.stream.set_write_timeout(next_timeout)?;
            self.timeout_write = next_timeout;
        }
        let output = &self.buffers.output()[..amount];
        map_io(self.stream.write_all(output), timeout.reason)
    }

    fn await_input(&mut self, timeout: NextTimeout) -> Result<bool, Error> {
        let next_timeout = Some(self.owner_deadline.capped_phase_budget(timeout)?);
        if self.timeout_read != next_timeout {
            self.stream.set_read_timeout(next_timeout)?;
            self.timeout_read = next_timeout;
        }
        let input = self.buffers.input_append_buf();
        let amount = map_io(self.stream.read(input), timeout.reason)?;
        self.buffers.input_appended(amount);
        Ok(amount > 0)
    }

    fn is_open(&mut self) -> bool {
        self.probe_is_open().unwrap_or(false)
    }
}

fn normalize_would_block<T>(result: io::Result<T>) -> io::Result<T> {
    match result {
        Err(error) if error.kind() == io::ErrorKind::WouldBlock => {
            Err(io::Error::new(io::ErrorKind::TimedOut, error))
        }
        other => other,
    }
}

fn map_io<T>(result: io::Result<T>, reason: Timeout) -> Result<T, Error> {
    match normalize_would_block(result) {
        Ok(value) => Ok(value),
        Err(error) if error.kind() == io::ErrorKind::TimedOut => Err(Error::Timeout(reason)),
        Err(error) => Err(error.into()),
    }
}

impl fmt::Debug for LiveHelperJoinRegistry {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter
            .debug_struct("LiveHelperJoinRegistry")
            .field("len", &self.len())
            .finish()
    }
}

struct LiveResolver {
    helper_joins: LiveHelperJoinRegistry,
    owner_deadline: LiveOwnerDeadline,
}

impl fmt::Debug for LiveResolver {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter
            .debug_struct("LiveResolver")
            .field("helper_joins", &self.helper_joins.len())
            .field("owner_deadline", &self.owner_deadline)
            .finish()
    }
}

impl Resolver for LiveResolver {
    fn resolve(
        &self,
        uri: &Uri,
        config: &Config,
        timeout: NextTimeout,
    ) -> Result<ResolvedSocketAddrs, Error> {
        self.owner_deadline.remaining()?;
        let scheme = uri
            .scheme()
            .ok_or_else(|| Error::BadUri("missing scheme".to_owned()))?;
        let authority = uri
            .authority()
            .ok_or_else(|| Error::BadUri("missing authority".to_owned()))?;
        let port = authority.port_u16().or_else(|| match scheme.as_str() {
            "http" => Some(80),
            "https" => Some(443),
            _ => None,
        });
        let Some(port) = port else {
            return Err(Error::BadUri(format!(
                "unknown scheme: {}",
                scheme.as_str()
            )));
        };
        let host_and_port = format!("{}:{}", authority.host(), port);

        let (tx, rx) = mpsc::sync_channel(1);
        let (start_tx, start_rx) = mpsc::channel();
        let helper = thread::Builder::new()
            .spawn(move || {
                if start_rx.recv().is_err() {
                    return;
                }
                let _ = tx.send(host_and_port.to_socket_addrs());
            })
            .map_err(Error::Io)?;
        self.helper_joins.register_before_wait(helper)?;
        start_tx
            .send(())
            .map_err(|_| live_error("resolver helper start signal failed"))?;

        let wait_budget = self.owner_deadline.capped_phase_budget(timeout)?;
        let lookup = match rx.recv_timeout(wait_budget) {
            Ok(value) => value,
            Err(RecvTimeoutError::Timeout) => return Err(Error::Timeout(timeout.reason)),
            Err(RecvTimeoutError::Disconnected) => {
                return Err(live_error("resolver helper disconnected"));
            }
        };
        let iter = lookup?;
        let mut resolved = self.empty();
        for addr in config.ip_family().keep_wanted(iter) {
            if resolved.try_push(addr).is_err() {
                break;
            }
        }
        if resolved.is_empty() {
            Err(Error::HostNotFound)
        } else {
            Ok(resolved)
        }
    }
}

/// Statically inspectable per-call live agent. Every call constructs a fresh
/// Agent; there is no default connector, default resolver, proxy, redirect, or
/// shared cross-call socket/helper state.
pub struct LiveSingleCallAgent {
    pub agent: Agent,
    pub stream_clones: LiveStreamCloneRegistry,
    pub helper_joins: LiveHelperJoinRegistry,
}

impl LiveSingleCallAgent {
    pub fn new(owner_deadline: LiveOwnerDeadline, phase_timeout: Duration) -> Self {
        let config = Config::builder()
            .proxy(None)
            .https_only(true)
            .max_redirects(0)
            .max_redirects_will_error(false)
            .http_status_as_error(false)
            .timeout_global(Some(phase_timeout))
            .timeout_per_call(Some(phase_timeout))
            .timeout_resolve(Some(phase_timeout))
            .timeout_connect(Some(phase_timeout))
            .timeout_send_request(Some(phase_timeout))
            .timeout_await_100(Some(phase_timeout))
            .timeout_send_body(Some(phase_timeout))
            .timeout_recv_response(Some(phase_timeout))
            .timeout_recv_body(Some(phase_timeout))
            .build();
        let stream_clones = LiveStreamCloneRegistry::new();
        let helper_joins = LiveHelperJoinRegistry::new();
        let connector = LiveTcpConnector::new(stream_clones.clone(), owner_deadline);
        let chained = connector.chain(RustlsConnector::default());
        let resolver = LiveResolver {
            helper_joins: helper_joins.clone(),
            owner_deadline,
        };
        let agent = Agent::with_parts(config, chained, resolver);
        Self {
            agent,
            stream_clones,
            helper_joins,
        }
    }

    pub fn static_config_ok(&self) -> bool {
        let config = self.agent.config();
        let tls = config.tls_config();
        config.proxy().is_none()
            && config.https_only()
            && config.max_redirects() == 0
            && !config.max_redirects_will_error()
            && !config.http_status_as_error()
            && tls.provider() == TlsProvider::Rustls
            && matches!(tls.root_certs(), RootCerts::WebPki)
            && tls.use_sni()
            && !tls.disable_verification()
            && tls.client_cert().is_none()
    }
}

fn remaining_from_guard(cx: &SendContext, now: Mono) -> Option<Duration> {
    let deadline = cx.guard.deadline().as_millis();
    let at = now.as_millis();
    (at < deadline).then(|| Duration::from_millis(deadline - at))
}

fn transport_error(phase: Phase, kind: LifecycleErrorKind, at: Mono, cx: &mut SendContext) {
    cx.guard.record_error(phase, kind, at);
}

fn timeout_phase_and_kind(timeout: Timeout) -> (Phase, LifecycleErrorKind) {
    match timeout {
        Timeout::Resolve => (Phase::Resolve, LifecycleErrorKind::Resolve),
        Timeout::Connect => (Phase::Connect, LifecycleErrorKind::Connect),
        Timeout::SendRequest | Timeout::SendBody => (Phase::Write, LifecycleErrorKind::Write),
        Timeout::RecvResponse => (Phase::Read, LifecycleErrorKind::Read),
        Timeout::RecvBody => (Phase::BodyBuffer, LifecycleErrorKind::BodyBuffer),
        Timeout::Global | Timeout::PerCall | Timeout::Await100 => {
            (Phase::Read, LifecycleErrorKind::Read)
        }
        _ => (Phase::Read, LifecycleErrorKind::Read),
    }
}

/// A ureq timeout is not itself proof of owner-deadline expiry. Check the live
/// guard in the owner epoch; if the owner deadline is not latched, preserve the
/// timeout as a phase-scoped transport error instead of emitting a backend
/// outcome that the shared normalizer must reject as contradictory.
fn timeout_result(
    timeout: Timeout,
    cx: &mut SendContext,
    now: &mut dyn FnMut() -> Mono,
) -> TransportResult {
    let (phase, kind) = timeout_phase_and_kind(timeout);
    let at = now();
    if cx.guard.check(phase, at) == Check::Expired {
        TransportResult::DeadlineExceeded
    } else {
        transport_error(phase, kind, at, cx);
        TransportResult::TransportError { kind }
    }
}

/// Live transport backend. It is compile/config-checked in C1 and is never
/// invoked by the offline verification suite. Deadline ownership remains in
/// `SendContext`; ureq timeouts are only relative caps beneath that owner D.
#[derive(Debug, Default)]
pub struct LiveTransport {
    helper_joins: Vec<LiveHelperJoinRegistry>,
}

impl LiveTransport {
    pub fn new() -> Self {
        Self::default()
    }

    /// Drain resolver helpers that have finished since the last owner check.
    /// Pending helpers stay registered in both this transport and the deadline
    /// guard; their JoinHandles are never dropped merely because ureq returned.
    pub fn drain_finished_resolver_helpers(
        &mut self,
        cx: &mut SendContext,
        now: &mut dyn FnMut() -> Mono,
    ) -> usize {
        let mut drained = 0;
        for registry in &self.helper_joins {
            for (helper_id, joined) in registry.drain_finished() {
                drained += 1;
                let helper = HelperId::from(helper_id);
                cx.guard
                    .register_helper(helper.clone(), HelperIdentity::from("live-resolver-helper"));
                let at = now();
                cx.guard.record_helper_termination(&helper, at);
                let _join_result = joined;
                cx.guard.record_helper_join(&helper, now());
            }
        }
        self.helper_joins.retain(|registry| registry.len() != 0);
        drained
    }

    pub fn pending_resolver_helper_ids(&self) -> Vec<String> {
        self.helper_joins
            .iter()
            .flat_map(LiveHelperJoinRegistry::pending_ids)
            .collect()
    }
}

impl TransportBackend for LiveTransport {
    fn execute(
        &mut self,
        call: &PreparedCall,
        cx: &mut SendContext,
        secret: &Secret,
        now: &mut dyn FnMut() -> Mono,
    ) -> BackendOutcome {
        let start = now();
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
        let Some(remaining) = remaining_from_guard(cx, now()) else {
            cx.guard.check(Phase::Resolve, cx.guard.deadline());
            return BackendOutcome {
                result: TransportResult::DeadlineExceeded,
                response: ResponseFacts::default(),
                write_evidence: WriteEvidence::ZeroHttpWriteObserved,
                uncertainty: SendUncertainty::DeadlineExpired,
                wall_ms: 0,
                authorization_present: secret.present(),
            };
        };
        let owner_deadline = LiveOwnerDeadline::after(remaining);
        let live = LiveSingleCallAgent::new(owner_deadline, remaining);
        self.helper_joins.push(live.helper_joins.clone());
        cx.guard.register_main(MainIdentity::from("live-ureq-call"));

        let authorization = format!("Bearer {}", secret.as_str());
        let response = live
            .agent
            .post(call.endpoint.as_str())
            .header("authorization", &authorization)
            .header("content-type", "application/json")
            .send(&call.request_bytes[..]);
        let after_send = now();
        let write_evidence = if response.is_ok() {
            WriteEvidence::HttpWriteObserved
        } else {
            WriteEvidence::Indeterminate
        };
        cx.guard.record_write_evidence(write_evidence);

        let (result, response_facts) = match response {
            Ok(mut response) => {
                let status = response.status().as_u16();
                if cx.guard.check(Phase::Read, now()) == Check::Expired {
                    let _ = live.stream_clones.shutdown_all_for_deadline_guard();
                    (
                        TransportResult::DeadlineExceeded,
                        ResponseFacts {
                            status: Some(status),
                            bytes: Vec::new(),
                            complete_body: false,
                            metadata: ResponseMeta::default(),
                        },
                    )
                } else {
                    let mut bytes = Vec::new();
                    let mut chunk = [0_u8; 8192];
                    let mut read_error = false;
                    {
                        let mut reader = response.body_mut().as_reader();
                        loop {
                            match reader.read(&mut chunk) {
                                Ok(0) => break,
                                Ok(amount) => {
                                    if cx.guard.check(Phase::BodyBuffer, now()) == Check::Expired {
                                        read_error = true;
                                        break;
                                    }
                                    bytes.extend_from_slice(&chunk[..amount]);
                                }
                                Err(_) => {
                                    read_error = true;
                                    break;
                                }
                            }
                        }
                    }
                    if read_error {
                        transport_error(Phase::Read, LifecycleErrorKind::Read, now(), cx);
                        (
                            TransportResult::TransportError {
                                kind: TransportErrorKind::Read,
                            },
                            ResponseFacts {
                                status: Some(status),
                                bytes,
                                complete_body: false,
                                metadata: ResponseMeta::default(),
                            },
                        )
                    } else {
                        let complete_at = now();
                        cx.guard.record_completion(complete_at);
                        (
                            TransportResult::Completed,
                            ResponseFacts {
                                status: Some(status),
                                bytes,
                                complete_body: true,
                                metadata: ResponseMeta::default(),
                            },
                        )
                    }
                }
            }
            Err(Error::Timeout(timeout)) => {
                let _ = live.stream_clones.shutdown_all_for_deadline_guard();
                (timeout_result(timeout, cx, now), ResponseFacts::default())
            }
            Err(_) => {
                transport_error(Phase::Connect, LifecycleErrorKind::Connect, now(), cx);
                (
                    TransportResult::TransportError {
                        kind: TransportErrorKind::Connect,
                    },
                    ResponseFacts::default(),
                )
            }
        };

        let _drained = self.drain_finished_resolver_helpers(cx, now);
        for helper_id in self.pending_resolver_helper_ids() {
            let helper = HelperId::from(helper_id);
            cx.guard
                .register_helper(helper.clone(), HelperIdentity::from("live-resolver-helper"));
        }
        let end = now();
        cx.guard.record_main_termination(end);
        cx.guard.record_main_join(now());
        BackendOutcome {
            result,
            response: response_facts,
            write_evidence,
            uncertainty: SendUncertainty::Certain,
            wall_ms: end
                .as_millis()
                .saturating_sub(start.as_millis())
                .max(after_send.as_millis().saturating_sub(start.as_millis())),
            authorization_present: secret.present(),
        }
    }
}

/// Compile-time configuration evidence used by static checks and future driver
/// code. This performs no network I/O.
pub fn live_compile_config_ok() -> bool {
    let agent = LiveSingleCallAgent::new(
        LiveOwnerDeadline::after(Duration::from_millis(1)),
        Duration::from_millis(1),
    );
    agent.static_config_ok() && agent.stream_clones.len() == 0
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pending_resolver_helpers_stay_registered_until_joined() {
        let registry = LiveHelperJoinRegistry::new();
        let (tx, rx) = mpsc::channel();
        let helper = thread::spawn(move || {
            let _ = rx.recv();
        });
        let id = registry.register_before_wait(helper).unwrap();
        assert_eq!(registry.pending_ids(), vec![id.clone()]);
        assert!(registry.drain_finished().is_empty());
        assert_eq!(registry.len(), 1);
        tx.send(()).unwrap();
        for _ in 0..100 {
            if !registry.drain_finished().is_empty() {
                break;
            }
            thread::sleep(Duration::from_millis(1));
        }
        assert_eq!(registry.len(), 0);
        assert!(registry.pending_ids().is_empty());
    }

    #[test]
    fn live_static_config_is_compile_only_secure_shape() {
        assert!(live_compile_config_ok());
        let first = LiveSingleCallAgent::new(
            LiveOwnerDeadline::after(Duration::from_millis(1)),
            Duration::from_millis(1),
        );
        let second = LiveSingleCallAgent::new(
            LiveOwnerDeadline::after(Duration::from_millis(1)),
            Duration::from_millis(1),
        );
        assert!(first.static_config_ok());
        assert!(second.static_config_ok());
        assert_eq!(first.stream_clones.len(), 0);
        assert_eq!(first.helper_joins.len(), 0);
        assert_eq!(second.stream_clones.len(), 0);
        assert_eq!(second.helper_joins.len(), 0);
    }
}
