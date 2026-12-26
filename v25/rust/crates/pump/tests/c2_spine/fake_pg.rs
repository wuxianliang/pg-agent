//! Test-only PostgreSQL wire peer for C2 HostDb integration tests.
//! It is not a SQL implementation and must never be used as M1-SQL evidence.
#![allow(dead_code)]

use std::collections::{BTreeMap, VecDeque};
use std::fs;
use std::io;
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};

use serde_json::json;
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::{UnixListener, UnixStream};
use tokio::task::JoinHandle;

const PROTOCOL_3_0: i32 = 0x0003_0000;
const SSL_REQUEST: i32 = 80_877_103;
const MAX_MESSAGE_LEN: usize = 16 * 1024 * 1024;

const TEXT_OID: u32 = 25;
const INT4_OID: u32 = 23;
const TIMESTAMPTZ_OID: u32 = 1184;
const JSONB_OID: u32 = 3802;

static NEXT_ROOT: AtomicUsize = AtomicUsize::new(0);

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Operation {
    Identity,
    Claim,
    Settle,
    ReadEffect,
    Recover,
    ReadOther,
    Unknown,
}

#[derive(Clone, Debug)]
pub enum ResponseKind {
    Json(String),
    JsonAfterOperation {
        operation: Operation,
        before: String,
        after: String,
    },
    JsonTerminalFromSettle {
        effect_id: String,
        scope_id: String,
        run_id: Option<String>,
        kind: String,
        request: String,
    },
    NoRows,
    MalformedJsonb,
    DbError {
        sqlstate: String,
        message: String,
    },
    DisconnectBeforeResponse,
    DisconnectAfterRow,
}

impl ResponseKind {
    fn name(&self) -> &'static str {
        match self {
            Self::Json(_) => "json",
            Self::JsonAfterOperation { .. } => "json_after_operation",
            Self::JsonTerminalFromSettle { .. } => "json_terminal_from_settle",
            Self::NoRows => "no_rows",
            Self::MalformedJsonb => "malformed_jsonb",
            Self::DbError { .. } => "db_error",
            Self::DisconnectBeforeResponse => "disconnect_before_response",
            Self::DisconnectAfterRow => "disconnect_after_row",
        }
    }
}

#[derive(Clone, Debug)]
pub struct ResponsePlan {
    kind: ResponseKind,
    notice: Option<String>,
}

impl ResponsePlan {
    pub fn json(source: impl Into<String>) -> Self {
        Self {
            kind: ResponseKind::Json(source.into()),
            notice: None,
        }
    }

    pub fn json_after_operation(
        operation: Operation,
        before: impl Into<String>,
        after: impl Into<String>,
    ) -> Self {
        Self {
            kind: ResponseKind::JsonAfterOperation {
                operation,
                before: before.into(),
                after: after.into(),
            },
            notice: None,
        }
    }

    pub fn terminal_from_settle(
        effect_id: impl Into<String>,
        scope_id: impl Into<String>,
        run_id: Option<String>,
        kind: impl Into<String>,
        request: &serde_json::Value,
    ) -> Self {
        Self {
            kind: ResponseKind::JsonTerminalFromSettle {
                effect_id: effect_id.into(),
                scope_id: scope_id.into(),
                run_id,
                kind: kind.into(),
                request: request.to_string(),
            },
            notice: None,
        }
    }

    pub fn no_rows() -> Self {
        Self {
            kind: ResponseKind::NoRows,
            notice: None,
        }
    }

    pub fn malformed_jsonb() -> Self {
        Self {
            kind: ResponseKind::MalformedJsonb,
            notice: None,
        }
    }

    pub fn db_error(sqlstate: &str, message: &str) -> Self {
        Self {
            kind: ResponseKind::DbError {
                sqlstate: sqlstate.to_owned(),
                message: message.to_owned(),
            },
            notice: None,
        }
    }

    pub fn disconnect_before_response() -> Self {
        Self {
            kind: ResponseKind::DisconnectBeforeResponse,
            notice: None,
        }
    }

    pub fn disconnect_after_row() -> Self {
        Self {
            kind: ResponseKind::DisconnectAfterRow,
            notice: None,
        }
    }

    pub fn with_notice(mut self, message: &str) -> Self {
        self.notice = Some(message.to_owned());
        self
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CommitAction {
    CloseBeforeResponse,
    CloseAfterCommandComplete,
}

#[derive(Default)]
pub struct Script {
    responses: BTreeMap<Operation, VecDeque<ResponsePlan>>,
    server_micros: i64,
}

impl Script {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn with_server_micros(mut self, micros: i64) -> Self {
        self.server_micros = micros;
        self
    }

    pub fn push(&mut self, operation: Operation, response: ResponsePlan) {
        self.responses
            .entry(operation)
            .or_default()
            .push_back(response);
    }

    pub fn on(mut self, operation: Operation, response: ResponsePlan) -> Self {
        self.push(operation, response);
        self
    }

    pub fn claim_success(owner: &str, attempt: u64, fence: u64) -> ResponsePlan {
        ResponsePlan::json(
            json!({
                "v": 1,
                "disposition": "committed",
                "claim": {"attempt": attempt, "fence": fence, "owner": owner}
            })
            .to_string(),
        )
    }

    pub fn claim_conflict() -> ResponsePlan {
        ResponsePlan::json(
            json!({
                "v": 1,
                "disposition": "committed",
                "error": {"code": "claim_conflict"}
            })
            .to_string(),
        )
    }

    pub fn settle_committed(effect: &str, status: &str) -> ResponsePlan {
        ResponsePlan::json(
            json!({
                "v": 1,
                "disposition": "committed",
                "effect_id": effect,
                "emitted": [],
                "revision": 0,
                "effect": {"effect_id": effect, "status": status}
            })
            .to_string(),
        )
    }

    pub fn read_claimed(
        effect: &str,
        owner: &str,
        attempt: u64,
        fence: u64,
        kind: &str,
    ) -> ResponsePlan {
        ResponsePlan::json(
            json!({
                "v": 1,
                "effect": {
                    "effect_id": effect,
                    "run_id": null,
                    "scope_id": "00000000-0000-0000-0000-000000000001",
                    "kind": kind,
                    "status": "claimed",
                    "attempt_no": attempt,
                    "fence": fence,
                    "claim_owner": owner,
                    "lease_until": "2000-01-02T00:00:00+00:00",
                    "request": {}
                }
            })
            .to_string(),
        )
    }

    pub fn read_terminal(effect: &str, status: &str) -> ResponsePlan {
        ResponsePlan::json(
            json!({
                "v": 1,
                "effect": {
                    "effect_id": effect,
                    "status": status,
                    "outcome": null
                }
            })
            .to_string(),
        )
    }

    pub fn recovery_report(
        scope: &str,
        applied: serde_json::Value,
        skipped: serde_json::Value,
        manual_debt: i64,
        has_more: bool,
    ) -> ResponsePlan {
        ResponsePlan::json(
            json!({
                "v": 1,
                "disposition": "committed",
                "recovery": {
                    "scope_id": scope,
                    "applied": applied,
                    "skipped": skipped,
                    "manual_debt": manual_debt,
                    "has_more": has_more
                }
            })
            .to_string(),
        )
    }

    pub fn recovery_empty(scope: &str) -> ResponsePlan {
        Self::recovery_report(scope, json!([]), json!([]), 0, false)
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ConnectionObservation {
    pub index: usize,
    pub pid: i32,
    pub user: String,
    pub active: bool,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum WireEvent {
    ConnectionOpened {
        index: usize,
        pid: i32,
        user: String,
    },
    ConnectionClosed {
        index: usize,
        pid: i32,
    },
    Ready {
        index: usize,
        pid: i32,
        status: u8,
    },
    Simple {
        index: usize,
        pid: i32,
        sql: String,
    },
    Extended {
        index: usize,
        pid: i32,
        operation: Operation,
        sql: String,
        params: Vec<Option<String>>,
        outcome: String,
    },
    CommitInjected {
        index: usize,
        pid: i32,
        action: CommitAction,
    },
}

#[derive(Clone, Debug)]
pub struct Observation {
    pub connections: Vec<ConnectionObservation>,
    pub events: Vec<WireEvent>,
    pub max_active: usize,
}

struct Shared {
    next_pid: i32,
    active: usize,
    max_active: usize,
    connections: Vec<ConnectionObservation>,
    events: Vec<WireEvent>,
    responses: BTreeMap<Operation, VecDeque<ResponsePlan>>,
    commit_actions: VecDeque<CommitAction>,
    server_micros: i64,
}

impl Shared {
    fn new(script: Script) -> Self {
        Self {
            next_pid: 20_000,
            active: 0,
            max_active: 0,
            connections: Vec::new(),
            events: Vec::new(),
            responses: script.responses,
            commit_actions: VecDeque::new(),
            server_micros: script.server_micros,
        }
    }

    fn event(&mut self, event: WireEvent) {
        self.events.push(event);
    }
}

pub struct FakePg {
    dir: PathBuf,
    socket: PathBuf,
    shared: Arc<Mutex<Shared>>,
    accept: JoinHandle<()>,
}

impl FakePg {
    pub fn start(script: Script) -> io::Result<Self> {
        let serial = NEXT_ROOT.fetch_add(1, Ordering::Relaxed);
        let dir = std::env::temp_dir().join(format!("c2w{}-{serial}", std::process::id()));
        if dir.exists() {
            return Err(io::Error::new(
                io::ErrorKind::AlreadyExists,
                "c2_wire_temp_collision",
            ));
        }
        fs::create_dir(&dir)?;
        fs::set_permissions(&dir, fs::Permissions::from_mode(0o700))?;
        let socket = dir.join(".s.PGSQL.5432");
        let listener = match UnixListener::bind(&socket) {
            Ok(listener) => listener,
            Err(error) => {
                let _ = fs::remove_dir(&dir);
                return Err(error);
            }
        };
        let _ = fs::set_permissions(&socket, fs::Permissions::from_mode(0o600));
        let shared = Arc::new(Mutex::new(Shared::new(script)));
        let accept = tokio::spawn(accept_loop(listener, Arc::clone(&shared)));
        Ok(Self {
            dir,
            socket,
            shared,
            accept,
        })
    }

    pub fn dir(&self) -> &Path {
        &self.dir
    }

    pub fn socket(&self) -> &Path {
        &self.socket
    }

    pub fn dsn(&self, user: &str) -> String {
        format!(
            "host={} user={user} dbname=c2wire sslmode=disable connect_timeout=2",
            self.dir.display()
        )
    }

    pub fn arm_commit(&self, action: CommitAction) {
        self.shared
            .lock()
            .expect("c2_wire_shared")
            .commit_actions
            .push_back(action);
    }

    pub fn observation(&self) -> Observation {
        let shared = self.shared.lock().expect("c2_wire_shared");
        Observation {
            connections: shared.connections.clone(),
            events: shared.events.clone(),
            max_active: shared.max_active,
        }
    }
}

impl Drop for FakePg {
    fn drop(&mut self) {
        self.accept.abort();
        let _ = fs::remove_file(&self.socket);
        let _ = fs::remove_dir(&self.dir);
    }
}

async fn accept_loop(listener: UnixListener, shared: Arc<Mutex<Shared>>) {
    loop {
        let Ok((stream, _)) = listener.accept().await else {
            tokio::time::sleep(std::time::Duration::from_millis(1)).await;
            continue;
        };
        let (index, pid) = {
            let mut locked = shared.lock().expect("c2_wire_shared");
            locked.next_pid += 1;
            let index = locked.connections.len() + 1;
            let pid = locked.next_pid;
            locked.active += 1;
            locked.max_active = locked.max_active.max(locked.active);
            locked.connections.push(ConnectionObservation {
                index,
                pid,
                user: String::new(),
                active: true,
            });
            (index, pid)
        };
        tokio::spawn(handle_connection(stream, Arc::clone(&shared), index, pid));
    }
}

struct Io {
    stream: UnixStream,
    input: Vec<u8>,
}

impl Io {
    fn new(stream: UnixStream) -> Self {
        Self {
            stream,
            input: Vec::new(),
        }
    }

    async fn fill(&mut self) -> io::Result<bool> {
        let mut bytes = [0u8; 8192];
        let n = self.stream.read(&mut bytes).await?;
        if n == 0 {
            return Ok(false);
        }
        self.input.extend_from_slice(&bytes[..n]);
        Ok(true)
    }

    async fn take(&mut self, need: usize) -> io::Result<Option<Vec<u8>>> {
        while self.input.len() < need {
            if !self.fill().await? {
                return Ok(None);
            }
        }
        Ok(Some(self.input.drain(..need).collect()))
    }

    async fn read_startup(&mut self) -> io::Result<Option<Vec<u8>>> {
        let Some(header) = self.take(4).await? else {
            return Ok(None);
        };
        let len = i32::from_be_bytes(header.try_into().expect("c2_startup_len"));
        if len < 8 || len as usize > MAX_MESSAGE_LEN {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "c2_startup_len_invalid",
            ));
        }
        self.take(len as usize - 4).await
    }

    async fn read_frame(&mut self) -> io::Result<Option<(u8, Vec<u8>)>> {
        let Some(header) = self.take(5).await? else {
            return Ok(None);
        };
        let len = u32::from_be_bytes(header[1..5].try_into().expect("c2_frame_len"));
        if len < 4 || len as usize > MAX_MESSAGE_LEN {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "c2_frame_len_invalid",
            ));
        }
        let Some(body) = self.take(len as usize - 4).await? else {
            return Ok(None);
        };
        Ok(Some((header[0], body)))
    }

    async fn write(&mut self, bytes: &[u8]) -> io::Result<()> {
        self.stream.write_all(bytes).await?;
        self.stream.flush().await
    }
}

struct CloseMark {
    shared: Arc<Mutex<Shared>>,
    index: usize,
    pid: i32,
}

impl Drop for CloseMark {
    fn drop(&mut self) {
        if let Ok(mut locked) = self.shared.lock() {
            if let Some(connection) = locked.connections.get_mut(self.index - 1) {
                connection.active = false;
            }
            locked.active = locked.active.saturating_sub(1);
            locked.event(WireEvent::ConnectionClosed {
                index: self.index,
                pid: self.pid,
            });
        }
    }
}

async fn handle_connection(
    stream: UnixStream,
    shared: Arc<Mutex<Shared>>,
    index: usize,
    pid: i32,
) -> io::Result<()> {
    let _close_mark = CloseMark {
        shared: Arc::clone(&shared),
        index,
        pid,
    };
    let mut io = Io::new(stream);
    let user = startup(&mut io).await?;
    {
        let mut locked = shared.lock().expect("c2_wire_shared");
        if let Some(connection) = locked.connections.get_mut(index - 1) {
            connection.user = user.clone();
        }
        locked.event(WireEvent::ConnectionOpened {
            index,
            pid,
            user: user.clone(),
        });
    }

    let mut out = Vec::new();
    out.extend(authentication_ok());
    for (name, value) in [
        ("server_version", "18.0"),
        ("client_encoding", "UTF8"),
        ("standard_conforming_strings", "on"),
        ("DateStyle", "ISO"),
        ("TimeZone", "UTC"),
    ] {
        out.extend(parameter_status(name, value));
    }
    out.extend(backend_key_data(pid, 0x5eed_0000 + pid));
    out.extend(ready_for_query(b'I'));
    io.write(&out).await?;
    record_ready(&shared, index, pid, b'I');

    let mut session = Session::new(index, pid, user);
    loop {
        let Some((tag, body)) = io.read_frame().await? else {
            return Ok(());
        };
        let keep_open = match tag {
            b'Q' => process_simple(&mut io, &shared, &mut session, &body).await?,
            b'P' => {
                session.extended.parse = parse_parse(&body);
                true
            }
            b'B' => {
                session.extended.bind = parse_bind(&body);
                true
            }
            b'D' => {
                session.extended.describe = parse_describe(&body);
                true
            }
            b'E' => {
                session.extended.execute = parse_execute(&body);
                true
            }
            b'S' => {
                if session.extended.has_pending() {
                    process_extended(&mut io, &shared, &mut session).await?
                } else {
                    let status = session.tx.status();
                    io.write(&ready_for_query(status)).await?;
                    record_ready(&shared, index, pid, status);
                    true
                }
            }
            b'H' => true,
            b'C' => {
                io.write(&frame(b'3', &[])).await?;
                true
            }
            b'X' => false,
            _ => {
                session.tx = session.tx.fail();
                let status = session.tx.status();
                let mut out = error_response("08P01", "unsupported frontend message");
                out.extend(ready_for_query(status));
                io.write(&out).await?;
                record_ready(&shared, index, pid, status);
                true
            }
        };
        if !keep_open {
            return Ok(());
        }
    }
}

async fn startup(io: &mut Io) -> io::Result<String> {
    loop {
        let Some(body) = io.read_startup().await? else {
            return Err(io::Error::new(
                io::ErrorKind::UnexpectedEof,
                "c2_startup_eof",
            ));
        };
        if body.len() < 4 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "c2_startup_short",
            ));
        }
        let protocol = i32::from_be_bytes(body[..4].try_into().expect("c2_protocol"));
        if protocol == SSL_REQUEST {
            io.write(b"N").await?;
            continue;
        }
        if protocol != PROTOCOL_3_0 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "c2_protocol_unsupported",
            ));
        }
        let parameters = parse_startup_parameters(&body[4..])?;
        return parameters
            .into_iter()
            .find(|(key, _)| key == "user")
            .map(|(_, user)| user)
            .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidData, "c2_startup_user"));
    }
}

fn parse_startup_parameters(mut raw: &[u8]) -> io::Result<Vec<(String, String)>> {
    let mut out = Vec::new();
    loop {
        let Some(key_end) = raw.iter().position(|b| *b == 0) else {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "c2_startup_parameters",
            ));
        };
        if key_end == 0 {
            return Ok(out);
        }
        let key = String::from_utf8(raw[..key_end].to_vec())
            .map_err(|_| io::Error::new(io::ErrorKind::InvalidData, "c2_startup_utf8"))?;
        raw = &raw[key_end + 1..];
        let Some(value_end) = raw.iter().position(|b| *b == 0) else {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "c2_startup_parameters",
            ));
        };
        let value = String::from_utf8(raw[..value_end].to_vec())
            .map_err(|_| io::Error::new(io::ErrorKind::InvalidData, "c2_startup_utf8"))?;
        raw = &raw[value_end + 1..];
        out.push((key, value));
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Tx {
    Idle,
    InTx,
    Failed,
}

impl Tx {
    fn status(self) -> u8 {
        match self {
            Self::Idle => b'I',
            Self::InTx => b'T',
            Self::Failed => b'E',
        }
    }

    fn fail(self) -> Self {
        match self {
            Self::InTx | Self::Failed => Self::Failed,
            Self::Idle => Self::Idle,
        }
    }
}

struct Session {
    index: usize,
    pid: i32,
    user: String,
    tx: Tx,
    extended: ExtendedState,
}

impl Session {
    fn new(index: usize, pid: i32, user: String) -> Self {
        Self {
            index,
            pid,
            user,
            tx: Tx::Idle,
            extended: ExtendedState::default(),
        }
    }
}

#[derive(Default)]
struct ExtendedState {
    parse: Option<ParseMessage>,
    bind: Option<BindMessage>,
    describe: Option<bool>,
    execute: Option<bool>,
}

impl ExtendedState {
    fn has_pending(&self) -> bool {
        self.parse.is_some()
            || self.bind.is_some()
            || self.describe.is_some()
            || self.execute.is_some()
    }
}

struct ParseMessage {
    query: String,
    param_types: Vec<u32>,
}

#[derive(Clone)]
struct BindMessage {
    params: Vec<Option<Vec<u8>>>,
}

fn cstr(raw: &[u8], at: &mut usize) -> Option<String> {
    let end = raw[*at..].iter().position(|b| *b == 0)? + *at;
    let value = String::from_utf8(raw[*at..end].to_vec()).ok()?;
    *at = end + 1;
    Some(value)
}

fn be_u16(raw: &[u8], at: &mut usize) -> Option<u16> {
    let value = u16::from_be_bytes(raw.get(*at..*at + 2)?.try_into().ok()?);
    *at += 2;
    Some(value)
}

fn be_u32(raw: &[u8], at: &mut usize) -> Option<u32> {
    let value = u32::from_be_bytes(raw.get(*at..*at + 4)?.try_into().ok()?);
    *at += 4;
    Some(value)
}

fn be_i32(raw: &[u8], at: &mut usize) -> Option<i32> {
    let value = i32::from_be_bytes(raw.get(*at..*at + 4)?.try_into().ok()?);
    *at += 4;
    Some(value)
}

fn parse_parse(raw: &[u8]) -> Option<ParseMessage> {
    let mut at = 0;
    let _statement = cstr(raw, &mut at)?;
    let query = cstr(raw, &mut at)?;
    let count = be_u16(raw, &mut at)?;
    let mut param_types = Vec::new();
    for _ in 0..count {
        param_types.push(be_u32(raw, &mut at)?);
    }
    (at == raw.len()).then_some(ParseMessage { query, param_types })
}

fn parse_bind(raw: &[u8]) -> Option<BindMessage> {
    let mut at = 0;
    let _portal = cstr(raw, &mut at)?;
    let _statement = cstr(raw, &mut at)?;
    let format_count = be_u16(raw, &mut at)?;
    for _ in 0..format_count {
        be_u16(raw, &mut at)?;
    }
    let count = be_u16(raw, &mut at)?;
    let mut params = Vec::new();
    for _ in 0..count {
        let len = be_i32(raw, &mut at)?;
        if len < -1 {
            return None;
        }
        if len == -1 {
            params.push(None);
        } else {
            let len = len as usize;
            params.push(Some(raw.get(at..at + len)?.to_vec()));
            at += len;
        }
    }
    let result_count = be_u16(raw, &mut at)?;
    for _ in 0..result_count {
        be_u16(raw, &mut at)?;
    }
    (at == raw.len()).then_some(BindMessage { params })
}

fn parse_describe(raw: &[u8]) -> Option<bool> {
    let mut at = 1;
    cstr(raw, &mut at)?;
    (at == raw.len() && matches!(raw.first(), Some(b'S' | b'P'))).then_some(true)
}

fn parse_execute(raw: &[u8]) -> Option<bool> {
    let mut at = 0;
    let _portal = cstr(raw, &mut at)?;
    be_i32(raw, &mut at)?;
    (at == raw.len()).then_some(true)
}

async fn process_simple(
    io: &mut Io,
    shared: &Arc<Mutex<Shared>>,
    session: &mut Session,
    raw: &[u8],
) -> io::Result<bool> {
    let sql = String::from_utf8_lossy(raw.strip_suffix(&[0]).unwrap_or(raw)).into_owned();
    let normalized = sql.trim().trim_end_matches(';').trim();
    let upper = normalized.to_ascii_uppercase();
    {
        let mut locked = shared.lock().expect("c2_wire_shared");
        locked.event(WireEvent::Simple {
            index: session.index,
            pid: session.pid,
            sql: normalized.to_owned(),
        });
    }

    let mut tag = None;
    let mut error = None;
    if upper == "BEGIN" {
        session.tx = Tx::InTx;
        tag = Some("BEGIN");
    } else if upper == "COMMIT" {
        session.tx = Tx::Idle;
        tag = Some("COMMIT");
    } else if upper == "ROLLBACK" {
        session.tx = Tx::Idle;
        tag = Some("ROLLBACK");
    } else if upper.starts_with("SET ") || upper == "SET" {
        tag = Some("SET");
    } else {
        session.tx = session.tx.fail();
        error = Some(error_response("42601", "unsupported simple query"));
    }

    let commit_action = if upper == "COMMIT" {
        shared
            .lock()
            .expect("c2_wire_shared")
            .commit_actions
            .pop_front()
    } else {
        None
    };
    if let Some(action) = commit_action {
        {
            let mut locked = shared.lock().expect("c2_wire_shared");
            locked.event(WireEvent::CommitInjected {
                index: session.index,
                pid: session.pid,
                action,
            });
        }
        match action {
            CommitAction::CloseBeforeResponse => return Ok(false),
            CommitAction::CloseAfterCommandComplete => {
                if let Some(tag) = tag {
                    io.write(&command_complete(tag)).await?;
                }
                return Ok(false);
            }
        }
    }

    let mut out = if let Some(error) = error {
        error
    } else {
        command_complete(tag.expect("c2_simple_tag"))
    };
    let status = session.tx.status();
    out.extend(ready_for_query(status));
    io.write(&out).await?;
    record_ready(shared, session.index, session.pid, status);
    Ok(true)
}

#[derive(Clone, Copy)]
enum QueryShape {
    Identity,
    JsonOnly,
    JsonClock,
}

fn query_shape(sql: &str) -> Option<QueryShape> {
    if sql == "SELECT session_user::text,pg_catalog.pg_backend_pid()" {
        Some(QueryShape::Identity)
    } else if sql == "SELECT v24.advance($1,$2)" || sql == "SELECT v24.command_recover($1,$2,$3)" {
        Some(QueryShape::JsonOnly)
    } else if sql.starts_with("SELECT v24.host_") && sql.ends_with(",pg_catalog.clock_timestamp()")
    {
        Some(QueryShape::JsonClock)
    } else {
        None
    }
}

fn param_texts(bind: &BindMessage) -> Vec<Option<String>> {
    bind.params
        .iter()
        .map(|param| {
            param
                .as_ref()
                .map(|raw| String::from_utf8_lossy(raw).into_owned())
        })
        .collect()
}

fn classify(sql: &str, params: &[Option<String>]) -> Operation {
    if sql == "SELECT session_user::text,pg_catalog.pg_backend_pid()" {
        Operation::Identity
    } else if sql == "SELECT v24.advance($1,$2)" {
        if params
            .get(1)
            .and_then(Option::as_deref)
            .is_some_and(|body| body.contains("\"class\":\"claim\""))
        {
            Operation::Claim
        } else {
            Operation::Settle
        }
    } else if sql == "SELECT v24.command_recover($1,$2,$3)" {
        Operation::Recover
    } else if sql == "SELECT v24.host_effect($1),pg_catalog.clock_timestamp()" {
        Operation::ReadEffect
    } else if sql.starts_with("SELECT v24.host_") {
        Operation::ReadOther
    } else {
        Operation::Unknown
    }
}

async fn process_extended(
    io: &mut Io,
    shared: &Arc<Mutex<Shared>>,
    session: &mut Session,
) -> io::Result<bool> {
    let state = std::mem::take(&mut session.extended);
    let (Some(parse), Some(bind), Some(_describe), Some(_execute)) = (
        state.parse,
        state.bind.clone(),
        state.describe,
        state.execute,
    ) else {
        session.tx = session.tx.fail();
        let status = session.tx.status();
        let mut out = error_response("08P01", "incomplete extended query");
        out.extend(ready_for_query(status));
        io.write(&out).await?;
        record_ready(shared, session.index, session.pid, status);
        return Ok(true);
    };

    let params = param_texts(&bind);
    let operation = classify(&parse.query, &params);
    let shape = query_shape(&parse.query);
    let (plan, server_micros) = if operation == Operation::Identity {
        let mut locked = shared.lock().expect("c2_wire_shared");
        locked.event(WireEvent::Extended {
            index: session.index,
            pid: session.pid,
            operation,
            sql: parse.query.clone(),
            params: params.clone(),
            outcome: "identity".to_owned(),
        });
        (None, locked.server_micros)
    } else {
        let mut locked = shared.lock().expect("c2_wire_shared");
        let mut plan = locked
            .responses
            .get_mut(&operation)
            .and_then(VecDeque::pop_front)
            .unwrap_or_else(|| ResponsePlan::db_error("XX000", "c2 wire script exhausted"));
        if let ResponseKind::JsonAfterOperation {
            operation: trigger,
            before,
            after,
        } = plan.kind.clone()
        {
            let happened = locked.events.iter().any(|event| {
                matches!(
                    event,
                    WireEvent::Extended { operation: seen, .. } if *seen == trigger
                )
            });
            plan.kind = ResponseKind::Json(if happened { after } else { before });
        }
        if let ResponseKind::JsonTerminalFromSettle {
            effect_id,
            scope_id,
            run_id,
            kind,
            request,
        } = plan.kind.clone()
        {
            let outcome = locked.events.iter().rev().find_map(|event| {
                if let WireEvent::Extended {
                    operation: Operation::Settle,
                    params,
                    ..
                } = event
                {
                    params
                        .get(1)
                        .and_then(|value| value.as_deref())
                        .and_then(|body| serde_json::from_str::<serde_json::Value>(body).ok())
                } else {
                    None
                }
            });
            let response = if let Some(outcome) = outcome {
                let status = match outcome.get("class").and_then(|value| value.as_str()) {
                    Some("success") => "succeeded",
                    Some("failure") => "failed",
                    _ => "unknown",
                };
                serde_json::json!({
                    "v": 1,
                    "effect": {
                        "effect_id": effect_id,
                        "run_id": run_id,
                        "scope_id": scope_id,
                        "kind": kind,
                        "status": status,
                        "outcome": outcome,
                        "request": serde_json::from_str::<serde_json::Value>(&request)
                            .unwrap_or(serde_json::Value::Null)
                    }
                })
            } else {
                serde_json::json!({"v":1,"error":{"code":"terminal_settle_source_missing"}})
            };
            plan.kind = ResponseKind::Json(response.to_string());
        }
        locked.event(WireEvent::Extended {
            index: session.index,
            pid: session.pid,
            operation,
            sql: parse.query.clone(),
            params: params.clone(),
            outcome: plan.kind.name().to_owned(),
        });
        (Some(plan), locked.server_micros)
    };

    if matches!(
        plan.as_ref().map(|plan| &plan.kind),
        Some(ResponseKind::DisconnectBeforeResponse)
    ) {
        return Ok(false);
    }

    let mut out = Vec::new();
    if let Some(notice) = plan.as_ref().and_then(|plan| plan.notice.as_ref()) {
        out.extend(notice_response(notice));
    }
    out.extend(frame(b'1', &[]));
    out.extend(frame(b'2', &[]));
    out.extend(parameter_description(&parse.param_types));

    if let Some(shape) = shape {
        match shape {
            QueryShape::Identity => {
                out.extend(row_description(&[
                    Column::new("session_user", TEXT_OID, -1),
                    Column::new("pg_backend_pid", INT4_OID, 4),
                ]));
                out.extend(data_row(&[
                    Some(session.user.as_bytes().to_vec()),
                    Some(session.pid.to_be_bytes().to_vec()),
                ]));
                out.extend(command_complete("SELECT 1"));
                let status = session.tx.status();
                out.extend(ready_for_query(status));
                io.write(&out).await?;
                record_ready(shared, session.index, session.pid, status);
                return Ok(true);
            }
            QueryShape::JsonOnly | QueryShape::JsonClock => {
                let plan = plan.expect("c2_scripted_shape");
                out.extend(match shape {
                    QueryShape::JsonOnly => {
                        row_description(&[Column::new("result", JSONB_OID, -1)])
                    }
                    QueryShape::JsonClock => row_description(&[
                        Column::new("result", JSONB_OID, -1),
                        Column::new("clock_timestamp", TIMESTAMPTZ_OID, 8),
                    ]),
                    QueryShape::Identity => unreachable!(),
                });
                match plan.kind {
                    ResponseKind::Json(source) => {
                        let mut row = vec![Some(jsonb_wire(source.as_bytes()))];
                        if matches!(shape, QueryShape::JsonClock) {
                            row.push(Some(server_micros.to_be_bytes().to_vec()));
                        }
                        out.extend(data_row(&row));
                        out.extend(command_complete("SELECT 1"));
                    }
                    ResponseKind::NoRows => {
                        out.extend(command_complete("SELECT 0"));
                    }
                    ResponseKind::MalformedJsonb => {
                        let mut row = vec![Some(b"\x01{c2-malformed".to_vec())];
                        if matches!(shape, QueryShape::JsonClock) {
                            row.push(Some(server_micros.to_be_bytes().to_vec()));
                        }
                        out.extend(data_row(&row));
                        out.extend(command_complete("SELECT 1"));
                    }
                    ResponseKind::DbError { sqlstate, message } => {
                        session.tx = session.tx.fail();
                        out.extend(error_response(&sqlstate, &message));
                    }
                    ResponseKind::DisconnectBeforeResponse => unreachable!(),
                    ResponseKind::JsonAfterOperation { .. } => unreachable!(),
                    ResponseKind::JsonTerminalFromSettle { .. } => unreachable!(),
                    ResponseKind::DisconnectAfterRow => {
                        let mut row = vec![Some(jsonb_wire(b"{}"))];
                        if matches!(shape, QueryShape::JsonClock) {
                            row.push(Some(server_micros.to_be_bytes().to_vec()));
                        }
                        out.extend(data_row(&row));
                        io.write(&out).await?;
                        return Ok(false);
                    }
                }
            }
        }
    } else {
        session.tx = session.tx.fail();
        out.extend(error_response("42883", "unsupported c2 wire query"));
    }

    let status = session.tx.status();
    out.extend(ready_for_query(status));
    io.write(&out).await?;
    record_ready(shared, session.index, session.pid, status);
    Ok(true)
}

fn record_ready(shared: &Arc<Mutex<Shared>>, index: usize, pid: i32, status: u8) {
    shared
        .lock()
        .expect("c2_wire_shared")
        .event(WireEvent::Ready { index, pid, status });
}

struct Column {
    name: &'static str,
    type_oid: u32,
    type_len: i16,
}

impl Column {
    fn new(name: &'static str, type_oid: u32, type_len: i16) -> Self {
        Self {
            name,
            type_oid,
            type_len,
        }
    }
}

fn frame(tag: u8, body: &[u8]) -> Vec<u8> {
    let mut out = vec![tag];
    out.extend_from_slice(&(body.len() as u32 + 4).to_be_bytes());
    out.extend_from_slice(body);
    out
}

fn authentication_ok() -> Vec<u8> {
    frame(b'R', &0i32.to_be_bytes())
}

fn parameter_status(name: &str, value: &str) -> Vec<u8> {
    let mut body = Vec::new();
    body.extend_from_slice(name.as_bytes());
    body.push(0);
    body.extend_from_slice(value.as_bytes());
    body.push(0);
    frame(b'S', &body)
}

fn backend_key_data(pid: i32, secret: i32) -> Vec<u8> {
    let mut body = Vec::new();
    body.extend_from_slice(&pid.to_be_bytes());
    body.extend_from_slice(&secret.to_be_bytes());
    frame(b'K', &body)
}

fn ready_for_query(status: u8) -> Vec<u8> {
    frame(b'Z', &[status])
}

fn command_complete(tag: &str) -> Vec<u8> {
    let mut body = tag.as_bytes().to_vec();
    body.push(0);
    frame(b'C', &body)
}

fn parameter_description(types: &[u32]) -> Vec<u8> {
    let mut body = Vec::new();
    body.extend_from_slice(&(types.len() as u16).to_be_bytes());
    for ty in types {
        body.extend_from_slice(&ty.to_be_bytes());
    }
    frame(b't', &body)
}

fn row_description(columns: &[Column]) -> Vec<u8> {
    let mut body = Vec::new();
    body.extend_from_slice(&(columns.len() as u16).to_be_bytes());
    for column in columns {
        body.extend_from_slice(column.name.as_bytes());
        body.push(0);
        body.extend_from_slice(&0i32.to_be_bytes());
        body.extend_from_slice(&0i16.to_be_bytes());
        body.extend_from_slice(&column.type_oid.to_be_bytes());
        body.extend_from_slice(&column.type_len.to_be_bytes());
        body.extend_from_slice(&(-1i32).to_be_bytes());
        body.extend_from_slice(&1i16.to_be_bytes());
    }
    frame(b'T', &body)
}

fn data_row(values: &[Option<Vec<u8>>]) -> Vec<u8> {
    let mut body = Vec::new();
    body.extend_from_slice(&(values.len() as u16).to_be_bytes());
    for value in values {
        match value {
            Some(value) => {
                body.extend_from_slice(&(value.len() as i32).to_be_bytes());
                body.extend_from_slice(value);
            }
            None => body.extend_from_slice(&(-1i32).to_be_bytes()),
        }
    }
    frame(b'D', &body)
}

fn error_fields(tag: u8, severity: &str, sqlstate: &str, message: &str) -> Vec<u8> {
    let mut body = Vec::new();
    for (field, value) in [(b'S', severity), (b'C', sqlstate), (b'M', message)] {
        body.push(field);
        body.extend_from_slice(value.as_bytes());
        body.push(0);
    }
    body.push(0);
    frame(tag, &body)
}

fn error_response(sqlstate: &str, message: &str) -> Vec<u8> {
    error_fields(b'E', "ERROR", sqlstate, message)
}

fn notice_response(message: &str) -> Vec<u8> {
    error_fields(b'N', "NOTICE", "00000", message)
}

fn jsonb_wire(json: &[u8]) -> Vec<u8> {
    let mut out = vec![1];
    out.extend_from_slice(json);
    out
}
