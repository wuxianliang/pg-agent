//! Incremental wire observation; no DataRow or whole-frame copies.
//! A delivered Z is not a consumption proof. Side::finish adds the successful
//! batch future and an actual supervised driver poll checkpoint.
use std::future::Future;
use std::io;
use std::pin::Pin;
use std::sync::{Arc, Mutex};
use std::task::{Context, Poll, Waker};
use tokio::io::{AsyncRead, AsyncWrite, ReadBuf};
use tokio::sync::oneshot;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Terminal {
    Running,
    Ok,
    Error,
    Aborted,
    Panicked,
    Dropped,
}
#[derive(Clone, Copy, Debug)]
pub struct Checkpoint {
    pub rfq: u64,
    pub status: Option<u8>,
    pub polls: u64,
    pub terminal: Terminal,
    pub invalid: bool,
}
pub struct Shared {
    pub rfq: u64,
    pub notices: u64,
    pub status: Option<u8>,
    pub polls: u64,
    pub terminal: Terminal,
    pub invalid: bool,
    pub closing: bool,
    pub backend_pid: Option<i32>,
    waker: Option<Waker>,
    requests: Vec<oneshot::Sender<Checkpoint>>,
    #[cfg(feature = "gate-fake")]
    pub fault: Fault,
    #[cfg(feature = "gate-fake")]
    pub stage: &'static str,
}
impl Shared {
    pub fn new() -> Arc<Mutex<Self>> {
        Arc::new(Mutex::new(Self {
            rfq: 0,
            notices: 0,
            status: None,
            polls: 0,
            terminal: Terminal::Running,
            invalid: false,
            closing: false,
            backend_pid: None,
            waker: None,
            requests: Vec::new(),
            #[cfg(feature = "gate-fake")]
            fault: Fault::default(),
            #[cfg(feature = "gate-fake")]
            stage: "startup",
        }))
    }
    pub fn checkpoint(&self) -> Checkpoint {
        Checkpoint {
            rfq: self.rfq,
            status: self.status,
            polls: self.polls,
            terminal: self.terminal,
            invalid: self.invalid,
        }
    }
}
#[cfg(feature = "gate-fake")]
#[derive(Default)]
pub struct Fault {
    pub hold_close: bool,
    pub hold_completion: bool,
    pub completion_observed: bool,
    pub hold_checkpoint: bool,
    pub checkpoint_observed: bool,
    pub notice: bool,
    pub hold_z: bool,
    pub hold_stage: Option<&'static str>,
    pub held_observed: bool,
    pub hold_after_error: bool,
    pub fragment: Option<usize>,
    pub eof: bool,
    pub eof_after: Option<usize>,
    pub extra_rfq: bool,
    pub panic: bool,
    pub unexpected_ok: bool,
    pub z_status: Option<u8>,
    pub z_length: Option<u32>,
}

/// Only five header bytes and one RFQ byte are retained. Length arithmetic
/// follows PostgreSQL's signed 32-bit message-length domain, not a local 1MiB cap.
#[derive(Default)]
pub struct FrameParser {
    header: [u8; 5],
    have: usize,
    remaining: usize,
    z_status: Option<u8>,
    backend_pid: [u8; 4],
}
impl FrameParser {
    fn at_header(&self) -> bool {
        self.have < 5
    }
    fn boundary(&self) -> bool {
        self.have == 0
    }
    pub fn feed(&mut self, bytes: &[u8], shared: &mut Shared) -> io::Result<()> {
        for &byte in bytes {
            if self.have < 5 {
                self.header[self.have] = byte;
                self.have += 1;
                if self.have != 5 {
                    continue;
                }
                let length = u32::from_be_bytes(self.header[1..5].try_into().map_err(|_| bad())?);
                if !(4..=i32::MAX as u32).contains(&length) {
                    shared.invalid = true;
                    return Err(bad());
                }
                self.remaining = (length - 4) as usize;
                if self.header[0] == b'Z' && length != 5 {
                    shared.invalid = true;
                    return Err(bad());
                }
                if self.remaining == 0 {
                    self.have = 0;
                }
            } else {
                if self.header[0] == b'Z' {
                    self.z_status = Some(byte);
                }
                // BackendKeyData PID only. The following secret key bytes are
                // discarded, never retained or exposed in telemetry.
                if self.header[0] == b'K'
                    && self.header[1..5] == [0, 0, 0, 12]
                    && self.remaining > 4
                {
                    self.backend_pid[8 - self.remaining] = byte;
                }
                self.remaining -= 1;
                if self.remaining == 0 {
                    if self.header[0] == b'N' {
                        shared.notices = shared.notices.checked_add(1).ok_or_else(bad)?;
                    }
                    if self.header[0] == b'K' && self.header[1..5] == [0, 0, 0, 12] {
                        shared.backend_pid = Some(i32::from_be_bytes(self.backend_pid));
                    }
                    #[cfg(feature = "gate-fake")]
                    if self.header[0] == b'E' && shared.fault.hold_after_error {
                        shared.fault.hold_z = true;
                    }
                    if self.header[0] == b'Z' {
                        let status = self.z_status.take().ok_or_else(bad)?;
                        if !matches!(status, b'I' | b'T' | b'E') {
                            shared.invalid = true;
                            return Err(bad());
                        }
                        shared.rfq = shared.rfq.checked_add(1).ok_or_else(bad)?;
                        shared.status = Some(status);
                    }
                    self.have = 0;
                }
            }
        }
        Ok(())
    }
    pub fn eof(&self) -> io::Result<()> {
        if self.boundary() { Ok(()) } else { Err(bad()) }
    }
}
fn bad() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, "db_protocol_invalid")
}

pub struct Observed<S> {
    stream: S,
    shared: Arc<Mutex<Shared>>,
    parser: FrameParser,
    pending: [u8; 8192],
    start: usize,
    end: usize,
    #[cfg(feature = "gate-fake")]
    extra: usize,
    #[cfg(feature = "gate-fake")]
    notice: usize,
}
impl<S> Observed<S> {
    pub fn new(stream: S, shared: Arc<Mutex<Shared>>) -> Self {
        Self {
            stream,
            shared,
            parser: FrameParser::default(),
            pending: [0; 8192],
            start: 0,
            end: 0,
            #[cfg(feature = "gate-fake")]
            extra: 0,
            #[cfg(feature = "gate-fake")]
            notice: 0,
        }
    }
}
impl<S: AsyncRead + Unpin> AsyncRead for Observed<S> {
    fn poll_read(
        self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        out: &mut ReadBuf<'_>,
    ) -> Poll<io::Result<()>> {
        let this = self.get_mut();
        if out.remaining() == 0 {
            return Poll::Ready(Ok(()));
        }
        #[cfg(feature = "gate-fake")]
        {
            let mut state = this.shared.lock().map_err(|_| bad())?;
            let notice = b"N\0\0\0\x29SNOTICE\0C00000\0Mnotice is not proof\0\0";
            if state.fault.notice && this.parser.boundary() {
                this.notice = notice.len();
                state.fault.notice = false;
            }
            if this.notice > 0 {
                let offset = notice.len() - this.notice;
                let n = this.notice.min(out.remaining());
                this.parser.feed(&notice[offset..offset + n], &mut state)?;
                out.put_slice(&notice[offset..offset + n]);
                this.notice -= n;
                return Poll::Ready(Ok(()));
            }
            if this.extra > 0 {
                let bytes = [b'Z', 0, 0, 0, 5, b'I'];
                let offset = 6 - this.extra;
                let n = this.extra.min(out.remaining());
                this.parser.feed(&bytes[offset..offset + n], &mut state)?;
                out.put_slice(&bytes[offset..offset + n]);
                this.extra -= n;
                return Poll::Ready(Ok(()));
            }
            if state.fault.eof || state.fault.eof_after == Some(0) {
                let result = this.parser.eof();
                if result.is_err() {
                    state.invalid = true;
                }
                return Poll::Ready(result);
            }
        }
        if this.start == this.end {
            let mut buf = ReadBuf::new(&mut this.pending);
            match Pin::new(&mut this.stream).poll_read(cx, &mut buf) {
                Poll::Pending => return Poll::Pending,
                Poll::Ready(Err(error)) => return Poll::Ready(Err(error)),
                Poll::Ready(Ok(())) => {
                    this.start = 0;
                    this.end = buf.filled().len();
                    if this.end == 0 {
                        return Poll::Ready(this.parser.eof());
                    }
                }
            }
        }
        let mut shared = this.shared.lock().map_err(|_| bad())?;
        #[cfg(feature = "gate-fake")]
        if this.parser.boundary()
            && this.pending[this.start] == b'Z'
            && (shared.fault.hold_z || shared.fault.hold_stage == Some(shared.stage))
        {
            shared.fault.held_observed = true;
            shared.waker = Some(cx.waker().clone());
            return Poll::Pending;
        }
        // Deliver one header or body segment at a time. A gate can therefore
        // hold Z before any byte of that frame is delivered to the real driver.
        let cap = if this.parser.at_header() {
            5 - this.parser.have
        } else {
            this.parser.remaining
        };
        let n = (this.end - this.start).min(out.remaining()).min(cap);
        #[cfg(feature = "gate-fake")]
        let n = shared
            .fault
            .fragment
            .map_or(n, |fragment| n.min(fragment.max(1)));
        #[cfg(feature = "gate-fake")]
        let n = shared
            .fault
            .eof_after
            .map_or(n, |remaining| n.min(remaining));
        #[cfg(feature = "gate-fake")]
        {
            if this.parser.have == 5
                && this.parser.header[0] == b'Z'
                && let Some(status) = shared.fault.z_status.take()
            {
                this.pending[this.start] = status;
            }
            let header_z = (this.parser.boundary() && this.pending[this.start] == b'Z')
                || (this.parser.have > 0 && this.parser.have < 5 && this.parser.header[0] == b'Z');
            if header_z && let Some(length) = shared.fault.z_length {
                let encoded = length.to_be_bytes();
                for offset in 0..n {
                    let at = this.parser.have + offset;
                    if (1..5).contains(&at) {
                        this.pending[this.start + offset] = encoded[at - 1];
                    }
                }
                if this.parser.have + n == 5 {
                    shared.fault.z_length = None;
                }
            }
        }
        let bytes = &this.pending[this.start..this.start + n];
        let was_z = this.parser.have == 5 && this.parser.header[0] == b'Z';
        this.parser.feed(bytes, &mut shared)?;
        #[cfg(feature = "gate-fake")]
        {
            if let Some(remaining) = shared.fault.eof_after.as_mut() {
                *remaining -= n;
            }
            if was_z && this.parser.boundary() && shared.fault.extra_rfq {
                this.extra = 6;
                shared.fault.extra_rfq = false;
            }
        }
        #[cfg(not(feature = "gate-fake"))]
        let _ = was_z;
        out.put_slice(bytes);
        this.start += n;
        Poll::Ready(Ok(()))
    }
}
impl<S: AsyncWrite + Unpin> AsyncWrite for Observed<S> {
    fn poll_write(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        b: &[u8],
    ) -> Poll<io::Result<usize>> {
        Pin::new(&mut self.stream).poll_write(cx, b)
    }
    fn poll_flush(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        Pin::new(&mut self.stream).poll_flush(cx)
    }
    fn poll_shutdown(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        Pin::new(&mut self.stream).poll_shutdown(cx)
    }
}

/// Construct this guard BEFORE spawning, including before the task's first poll.
pub struct Supervised<F> {
    inner: Pin<Box<F>>,
    shared: Arc<Mutex<Shared>>,
    terminal: bool,
}
impl<F> Supervised<F> {
    pub fn new(inner: F, shared: Arc<Mutex<Shared>>) -> Self {
        Self {
            inner: Box::pin(inner),
            shared,
            terminal: false,
        }
    }
}
impl<F: Future<Output = Result<(), tokio_postgres::Error>>> Future for Supervised<F> {
    type Output = Result<(), tokio_postgres::Error>;
    fn poll(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<Self::Output> {
        #[cfg(feature = "gate-fake")]
        {
            let mut state = self.shared.lock().expect("driver_state");
            if state.fault.panic {
                state.fault.panic = false;
                drop(state);
                panic!("gate_driver_panic");
            }
            if state.fault.unexpected_ok {
                state.fault.unexpected_ok = false;
                state.terminal = Terminal::Ok;
                drop(state);
                self.terminal = true;
                return Poll::Ready(Ok(()));
            }
        }
        let result = self.inner.as_mut().poll(cx);
        self.terminal = result.is_ready();
        let mut state = self.shared.lock().expect("driver_state");
        state.polls = state.polls.checked_add(1).expect("driver_poll_overflow");
        state.waker = Some(cx.waker().clone());
        if let Poll::Ready(result) = &result {
            state.terminal = if result.is_ok() {
                Terminal::Ok
            } else {
                Terminal::Error
            };
        }
        #[cfg(feature = "gate-fake")]
        if state.fault.hold_checkpoint && state.stage == "commit" && !state.requests.is_empty() {
            state.fault.checkpoint_observed = true;
            return result;
        }
        let point = state.checkpoint();
        for request in state.requests.drain(..) {
            let _ = request.send(point);
        }
        result
    }
}
impl<F> Drop for Supervised<F> {
    fn drop(&mut self) {
        if !self.terminal
            && let Ok(mut state) = self.shared.lock()
            && state.terminal == Terminal::Running
        {
            state.terminal = if std::thread::panicking() {
                Terminal::Panicked
            } else {
                Terminal::Dropped
            };
        }
    }
}
pub async fn checkpoint(shared: &Arc<Mutex<Shared>>) -> Result<Checkpoint, &'static str> {
    let (sender, receiver) = oneshot::channel();
    {
        let mut state = shared.lock().map_err(|_| "db_driver_state")?;
        if state.terminal != Terminal::Running {
            return Err("db_driver_terminal");
        }
        if !state.requests.is_empty() {
            return Err("db_checkpoint_overlap");
        }
        state.requests.push(sender);
        if let Some(waker) = state.waker.as_ref() {
            waker.wake_by_ref();
        }
    }
    tokio::time::timeout(std::time::Duration::from_secs(1), receiver)
        .await
        .map_err(|_| "db_checkpoint_timeout")?
        .map_err(|_| "db_checkpoint_closed")
}
#[cfg(feature = "gate-fake")]
pub fn wake(shared: &Arc<Mutex<Shared>>) {
    if let Ok(state) = shared.lock()
        && let Some(waker) = state.waker.as_ref()
    {
        waker.wake_by_ref();
    }
}

#[cfg(feature = "gate-fake")]
pub fn parser_case(chunks: &[Vec<u8>], eof: bool) -> Result<(u64, Option<u8>), &'static str> {
    let state = Shared::new();
    let mut parser = FrameParser::default();
    let mut state = state.lock().map_err(|_| "db_driver_state")?;
    for chunk in chunks {
        parser
            .feed(chunk, &mut state)
            .map_err(|_| "db_protocol_invalid")?;
    }
    if eof {
        parser.eof().map_err(|_| "db_protocol_invalid")?;
    }
    Ok((state.rfq, state.status))
}
