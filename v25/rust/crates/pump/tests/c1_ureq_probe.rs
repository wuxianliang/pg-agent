#![forbid(unsafe_code)]

use std::fmt;
use std::io::{self, Read, Write};
use std::net::{Shutdown, SocketAddr, TcpStream, ToSocketAddrs};
use std::sync::mpsc::{self, RecvTimeoutError};
use std::sync::{Arc, Mutex, MutexGuard};
use std::thread::{self, JoinHandle};
use std::time::{Duration as StdDuration, Instant as StdInstant};

use ureq::config::Config;
use ureq::http::Uri;
use ureq::tls::{RootCerts, TlsProvider};
use ureq::unversioned::resolver::{ResolvedSocketAddrs, Resolver};
use ureq::unversioned::transport::{
    Buffers, ConnectionDetails, Connector, LazyBuffers, NextTimeout, RustlsConnector, Transport,
};
use ureq::{Agent, Error, Timeout};

const PROBE_REMAINING_D_INPUT: StdDuration = StdDuration::from_secs(1);

#[derive(Debug)]
struct ProbeError(&'static str);

impl fmt::Display for ProbeError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.0)
    }
}

impl std::error::Error for ProbeError {}

fn probe_error(message: &'static str) -> Error {
    Error::Other(Box::new(ProbeError(message)))
}

fn lock_recovering<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner())
}

#[derive(Clone, Copy)]
struct OwnerDeadline(StdInstant);

impl OwnerDeadline {
    fn after_probe_input() -> Self {
        Self(StdInstant::now() + PROBE_REMAINING_D_INPUT)
    }

    fn remaining(self) -> Result<StdDuration, Error> {
        let Some(remaining) = self.0.checked_duration_since(StdInstant::now()) else {
            return Err(Error::Timeout(Timeout::Global));
        };
        if remaining.is_zero() {
            return Err(Error::Timeout(Timeout::Global));
        }
        Ok(remaining)
    }

    fn capped_phase_budget(self, timeout: NextTimeout) -> Result<StdDuration, Error> {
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

struct RegisteredTcpStream {
    peer_addr: SocketAddr,
    clone_for_guard: TcpStream,
}

struct StreamCloneState {
    expired: bool,
    entries: Vec<RegisteredTcpStream>,
}

impl fmt::Debug for RegisteredTcpStream {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("RegisteredTcpStream")
            .field("peer_addr", &self.peer_addr)
            .field("clone_for_guard", &self.clone_for_guard)
            .finish()
    }
}

#[derive(Clone)]
struct StreamCloneRegistry {
    inner: Arc<Mutex<StreamCloneState>>,
}

impl StreamCloneRegistry {
    fn new() -> Self {
        Self {
            inner: Arc::new(Mutex::new(StreamCloneState {
                expired: false,
                entries: Vec::new(),
            })),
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
                Err(e) => Err(e.into()),
            };
        }
        state.entries.push(RegisteredTcpStream {
            peer_addr,
            clone_for_guard,
        });
        Ok(())
    }

    fn shutdown_all_for_deadline_guard(&self) -> Result<usize, Error> {
        let mut state = lock_recovering(&self.inner);
        state.expired = true;
        let mut count = 0;
        let mut first_error = None;
        for entry in state.entries.iter() {
            match entry.clone_for_guard.shutdown(Shutdown::Both) {
                Ok(()) => count += 1,
                Err(e) if e.kind() == io::ErrorKind::NotConnected => count += 1,
                Err(e) => {
                    if first_error.is_none() {
                        first_error = Some(e);
                    }
                }
            }
        }
        if let Some(e) = first_error {
            Err(e.into())
        } else {
            Ok(count)
        }
    }

    fn len(&self) -> usize {
        lock_recovering(&self.inner).entries.len()
    }

    fn ptr_eq(&self, other: &Self) -> bool {
        Arc::ptr_eq(&self.inner, &other.inner)
    }
}

impl fmt::Debug for StreamCloneRegistry {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("StreamCloneRegistry")
            .field("len", &self.len())
            .finish()
    }
}

#[derive(Clone)]
struct HelperJoinRegistry {
    inner: Arc<Mutex<Vec<JoinHandle<()>>>>,
}

impl HelperJoinRegistry {
    fn new() -> Self {
        Self {
            inner: Arc::new(Mutex::new(Vec::new())),
        }
    }

    fn register_before_wait(&self, handle: JoinHandle<()>) -> Result<(), Error> {
        lock_recovering(&self.inner).push(handle);
        Ok(())
    }

    fn join_one_finished(&self) -> Result<bool, Error> {
        let handle = {
            let mut handles = lock_recovering(&self.inner);
            let Some(position) = handles.iter().position(JoinHandle::is_finished) else {
                return Ok(false);
            };
            handles.remove(position)
        };
        handle
            .join()
            .map_err(|_| probe_error("resolver helper thread panicked"))?;
        Ok(true)
    }

    fn len(&self) -> usize {
        lock_recovering(&self.inner).len()
    }

    fn ptr_eq(&self, other: &Self) -> bool {
        Arc::ptr_eq(&self.inner, &other.inner)
    }
}

impl fmt::Debug for HelperJoinRegistry {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("HelperJoinRegistry")
            .field("len", &self.len())
            .finish()
    }
}

struct OwnedTcpConnector {
    stream_clones: StreamCloneRegistry,
    owner_deadline: OwnerDeadline,
}

impl OwnedTcpConnector {
    fn new(stream_clones: StreamCloneRegistry, owner_deadline: OwnerDeadline) -> Self {
        Self {
            stream_clones,
            owner_deadline,
        }
    }
}

impl fmt::Debug for OwnedTcpConnector {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("OwnedTcpConnector")
            .field("stream_clones", &self.stream_clones)
            .field("owner_deadline", &self.owner_deadline.0)
            .finish()
    }
}

impl Connector<()> for OwnedTcpConnector {
    type Out = OwnedTcpTransport;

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
                    return Ok(Some(OwnedTcpTransport::new(
                        stream,
                        buffers,
                        self.owner_deadline,
                    )));
                }
                Err(e) => {
                    let retry_next_addr = matches!(&e, Error::Timeout(_))
                        || matches!(&e, Error::Io(io_error) if io_error.kind() == io::ErrorKind::ConnectionRefused);
                    if !retry_next_addr {
                        return Err(e);
                    }
                    last_error = Some(e);
                }
            }
        }

        Err(last_error.unwrap_or(Error::HostNotFound))
    }
}

fn connect_one(
    addr: SocketAddr,
    timeout: NextTimeout,
    owner_deadline: OwnerDeadline,
    no_delay: bool,
) -> Result<TcpStream, Error> {
    let budget = remaining_connect_budget(timeout, owner_deadline)?;
    let stream = map_io(TcpStream::connect_timeout(&addr, budget), timeout.reason)?;

    if no_delay {
        stream.set_nodelay(true)?;
    }

    Ok(stream)
}

fn remaining_connect_budget(
    timeout: NextTimeout,
    owner_deadline: OwnerDeadline,
) -> Result<StdDuration, Error> {
    owner_deadline.capped_phase_budget(timeout)
}

struct OwnedTcpTransport {
    stream: TcpStream,
    buffers: LazyBuffers,
    timeout_write: Option<StdDuration>,
    timeout_read: Option<StdDuration>,
    owner_deadline: OwnerDeadline,
}

impl OwnedTcpTransport {
    fn new(stream: TcpStream, buffers: LazyBuffers, owner_deadline: OwnerDeadline) -> Self {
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
        let probe = self.stream.read(&mut byte);
        self.stream.set_nonblocking(false)?;

        match probe {
            Err(e) if e.kind() == io::ErrorKind::WouldBlock => Ok(true),
            Ok(_) => Ok(false),
            Err(_) => Ok(false),
        }
    }
}

impl fmt::Debug for OwnedTcpTransport {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("OwnedTcpTransport")
            .field("peer_addr", &self.stream.peer_addr().ok())
            .finish()
    }
}

impl Transport for OwnedTcpTransport {
    fn buffers(&mut self) -> &mut dyn Buffers {
        &mut self.buffers
    }

    fn transmit_output(&mut self, amount: usize, timeout: NextTimeout) -> Result<(), Error> {
        let next_timeout = Some(phase_budget_without_zero_promotion(
            timeout,
            self.owner_deadline,
        )?);
        if self.timeout_write != next_timeout {
            self.stream.set_write_timeout(next_timeout)?;
            self.timeout_write = next_timeout;
        }

        let output = &self.buffers.output()[..amount];
        map_io(self.stream.write_all(output), timeout.reason)
    }

    fn await_input(&mut self, timeout: NextTimeout) -> Result<bool, Error> {
        let next_timeout = Some(phase_budget_without_zero_promotion(
            timeout,
            self.owner_deadline,
        )?);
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

fn phase_budget_without_zero_promotion(
    timeout: NextTimeout,
    owner_deadline: OwnerDeadline,
) -> Result<StdDuration, Error> {
    owner_deadline.capped_phase_budget(timeout)
}

fn normalize_would_block<T>(result: io::Result<T>) -> io::Result<T> {
    match result {
        Err(e) if e.kind() == io::ErrorKind::WouldBlock => {
            Err(io::Error::new(io::ErrorKind::TimedOut, e))
        }
        other => other,
    }
}

fn map_io<T>(result: io::Result<T>, reason: Timeout) -> Result<T, Error> {
    match normalize_would_block(result) {
        Ok(value) => Ok(value),
        Err(e) if e.kind() == io::ErrorKind::TimedOut => Err(Error::Timeout(reason)),
        Err(e) => Err(e.into()),
    }
}

struct JoinVisibleResolver {
    helper_joins: HelperJoinRegistry,
    owner_deadline: OwnerDeadline,
}

impl JoinVisibleResolver {
    fn new(helper_joins: HelperJoinRegistry, owner_deadline: OwnerDeadline) -> Self {
        Self {
            helper_joins,
            owner_deadline,
        }
    }
}

impl fmt::Debug for JoinVisibleResolver {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("JoinVisibleResolver")
            .field("helper_joins", &self.helper_joins)
            .field("owner_deadline", &self.owner_deadline.0)
            .finish()
    }
}

impl Resolver for JoinVisibleResolver {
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
            .map_err(|_| probe_error("resolver helper start signal failed"))?;

        let wait_budget = self.owner_deadline.capped_phase_budget(timeout)?;
        let lookup = match rx.recv_timeout(wait_budget) {
            Ok(value) => value,
            Err(RecvTimeoutError::Timeout) => return Err(Error::Timeout(timeout.reason)),
            Err(RecvTimeoutError::Disconnected) => {
                return Err(probe_error("resolver helper disconnected"));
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

struct SingleCallAgent {
    agent: Agent,
    stream_clones: StreamCloneRegistry,
    helper_joins: HelperJoinRegistry,
}

impl SingleCallAgent {
    fn new() -> Self {
        let config = Config::builder()
            .proxy(None)
            .https_only(true)
            .max_redirects(0)
            .max_redirects_will_error(false)
            .http_status_as_error(false)
            .timeout_global(Some(PROBE_REMAINING_D_INPUT))
            .timeout_per_call(Some(PROBE_REMAINING_D_INPUT))
            .timeout_resolve(Some(PROBE_REMAINING_D_INPUT))
            .timeout_connect(Some(PROBE_REMAINING_D_INPUT))
            .timeout_send_request(Some(PROBE_REMAINING_D_INPUT))
            .timeout_await_100(Some(PROBE_REMAINING_D_INPUT))
            .timeout_send_body(Some(PROBE_REMAINING_D_INPUT))
            .timeout_recv_response(Some(PROBE_REMAINING_D_INPUT))
            .timeout_recv_body(Some(PROBE_REMAINING_D_INPUT))
            .build();

        let stream_clones = StreamCloneRegistry::new();
        let helper_joins = HelperJoinRegistry::new();
        let owner_deadline = OwnerDeadline::after_probe_input();
        let connector = OwnedTcpConnector::new(stream_clones.clone(), owner_deadline);
        let chained = connector.chain(RustlsConnector::default());
        let resolver = JoinVisibleResolver::new(helper_joins.clone(), owner_deadline);
        let agent = Agent::with_parts(config, chained, resolver);

        Self {
            agent,
            stream_clones,
            helper_joins,
        }
    }

    fn assert_static_configuration(&self) {
        let config = self.agent.config();
        assert!(config.proxy().is_none());
        assert!(config.https_only());
        assert_eq!(config.max_redirects(), 0);
        assert!(!config.max_redirects_will_error());
        assert!(!config.http_status_as_error());

        let tls = config.tls_config();
        assert_eq!(tls.provider(), TlsProvider::Rustls);
        assert!(matches!(tls.root_certs(), RootCerts::WebPki));
        assert!(tls.use_sni());
        assert!(!tls.disable_verification());
        assert!(tls.client_cert().is_none());
        assert!(tls.unversioned_rustls_crypto_provider().is_none());

        let timeouts = config.timeouts();
        assert_eq!(timeouts.global, Some(PROBE_REMAINING_D_INPUT));
        assert_eq!(timeouts.per_call, Some(PROBE_REMAINING_D_INPUT));
        assert_eq!(timeouts.resolve, Some(PROBE_REMAINING_D_INPUT));
        assert_eq!(timeouts.connect, Some(PROBE_REMAINING_D_INPUT));
        assert_eq!(timeouts.send_request, Some(PROBE_REMAINING_D_INPUT));
        assert_eq!(timeouts.await_100, Some(PROBE_REMAINING_D_INPUT));
        assert_eq!(timeouts.send_body, Some(PROBE_REMAINING_D_INPUT));
        assert_eq!(timeouts.recv_response, Some(PROBE_REMAINING_D_INPUT));
        assert_eq!(timeouts.recv_body, Some(PROBE_REMAINING_D_INPUT));
    }
}

fn assert_public_api_bounds() {
    fn transport_bound<T: Transport>() {}
    fn connector_bound<T: Connector<(), Out = OwnedTcpTransport>>() {}
    fn resolver_bound<T: Resolver>() {}

    transport_bound::<OwnedTcpTransport>();
    connector_bound::<OwnedTcpConnector>();
    resolver_bound::<JoinVisibleResolver>();

    let d_flow_phase_markers = [
        Timeout::Global,
        Timeout::PerCall,
        Timeout::Resolve,
        Timeout::Connect,
        Timeout::SendRequest,
        Timeout::Await100,
        Timeout::SendBody,
        Timeout::RecvResponse,
        Timeout::RecvBody,
    ];
    assert_eq!(d_flow_phase_markers.len(), 9);
}

fn raw_response_shape_never_called(agent: &Agent) -> Result<(u16, Vec<u8>), Error> {
    let mut response = agent
        .post("https://provider.invalid/compile-only-shape")
        .header("content-type", "application/json")
        .send(&b"{}"[..])?;
    let status = response.status().as_u16();
    let mut reader = response.body_mut().as_reader();
    let mut bytes = Vec::new();
    let mut chunk = [0_u8; 8192];
    loop {
        let amount = reader.read(&mut chunk)?;
        if amount == 0 {
            break;
        }
        if bytes.len() + amount > 10 * 1024 * 1024 {
            return Err(probe_error("response body exceeds oracle cap"));
        }
        bytes.extend_from_slice(&chunk[..amount]);
    }
    Ok((status, bytes))
}

fn owner_checked_interpret_shape_never_called(
    agent: &Agent,
    owner_deadline: OwnerDeadline,
) -> Result<(u16, usize), Error> {
    owner_deadline.remaining()?;
    let (status, body) = raw_response_shape_never_called(agent)?;
    owner_deadline.remaining()?;
    let status_class = status / 100;
    let body_len = body.len();
    owner_deadline.remaining()?;
    let _ = status_class;
    Ok((status, body_len))
}

fn main() {
    assert_public_api_bounds();
    let raw_response_shape: fn(&Agent) -> Result<(u16, Vec<u8>), Error> =
        raw_response_shape_never_called;
    let _ = raw_response_shape;
    let interpret_boundary_shape: fn(&Agent, OwnerDeadline) -> Result<(u16, usize), Error> =
        owner_checked_interpret_shape_never_called;
    let _ = interpret_boundary_shape;

    let first = SingleCallAgent::new();
    let second = SingleCallAgent::new();
    assert!(!first.stream_clones.ptr_eq(&second.stream_clones));
    assert!(!first.helper_joins.ptr_eq(&second.helper_joins));

    first.assert_static_configuration();
    second.assert_static_configuration();

    assert_eq!(first.stream_clones.len(), 0);
    assert_eq!(first.helper_joins.len(), 0);
    assert_eq!(
        first
            .stream_clones
            .shutdown_all_for_deadline_guard()
            .unwrap(),
        0
    );
    assert!(!first.helper_joins.join_one_finished().unwrap());

    println!(
        "c1_ureq_probe_static_config_pass network_io=not_performed http_requests=0 independent_agents=2"
    );
}
