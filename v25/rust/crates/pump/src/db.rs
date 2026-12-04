//! Two original LOGIN sessions and a closed set of short-transaction RPCs.
//! No Client, SQL string, reconnect, SET ROLE or third connection escapes this module.
//! A delivered RFQ is combined with a consumed successful future and a supervised
//! post-completion poll. The independent PG audit belongs to the fixture, not a
//! third product connection. This module is not a durable execution permit.
mod params;
mod protocol;

use std::cell::Cell;
use std::collections::BTreeSet;
use std::path::{Path, PathBuf};
use std::rc::Rc;
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use tokio::net::UnixStream;
use tokio::task::JoinHandle;
use tokio_postgres::config::{Host, LoadBalanceHosts, SslMode, SslNegotiation, TargetSessionAttrs};
use tokio_postgres::types::ToSql;
use tokio_postgres::{Client, Config, NoTls, Row};

use crate::canonical::{PythonPolicy, PythonValue, RawJsonbSnapshot};
use crate::clock::{ClockError, LeaseObservation, OwnerEpoch, PgMicros};
use crate::types::{ClaimToken, ExactInteger};
use params::{Param, Raw};
use protocol::{Checkpoint, Observed, Shared, Supervised, Terminal};

const RPC_DEADLINE: Duration = Duration::from_secs(35);
const CLOSE_DEADLINE: Duration = Duration::from_secs(3);
/// Exactly the original isolation statement and four settings. Transaction
/// framing and identity SELECT are separately counted by the gate.
const SETUP: [&str; 5] = [
    "SET SESSION CHARACTERISTICS AS TRANSACTION ISOLATION LEVEL READ COMMITTED",
    "SET default_transaction_isolation = 'read committed'",
    "SET statement_timeout = '30s'",
    "SET lock_timeout = '5s'",
    "SET idle_in_transaction_session_timeout = '5s'",
];

#[derive(Clone)]
pub struct DbError {
    reason: &'static str,
    sqlstate: Option<String>,
}
impl DbError {
    // Do not retain the driver's free text, source chain, DETAIL or DSN. Even
    // Debug and panic diagnostics can expose only a stable reason/SQLSTATE.
    fn postgres(error: tokio_postgres::Error) -> Self {
        let sqlstate = error.code().map(|c| c.code().to_owned());
        Self {
            reason: if sqlstate.is_some() {
                "db_postgres"
            } else {
                "db_driver_unknown"
            },
            sqlstate,
        }
    }
    pub fn reason(&self) -> &'static str {
        self.reason
    }
    pub fn sqlstate(&self) -> Option<&str> {
        self.sqlstate.as_deref()
    }
}
impl std::fmt::Debug for DbError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("DbError")
            .field("reason", &self.reason)
            .field("sqlstate", &self.sqlstate())
            .finish()
    }
}
impl std::fmt::Display for DbError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(self.reason())
    }
}
impl std::error::Error for DbError {}
fn contract(reason: &'static str) -> DbError {
    DbError {
        reason,
        sqlstate: None,
    }
}

/// M1's capability is a single private Unix socket directory, not TCP/network
/// or the entire libpq option surface. Parsing never logs the DSN/password.
struct Login {
    config: Config,
    user: String,
    socket: PathBuf,
    deadline: Duration,
}
impl Login {
    fn parse(dsn: &str, allowed_socket: &Path) -> Result<Self, DbError> {
        let config: Config = dsn.parse().map_err(|_| contract("db_dsn_parse"))?;
        let user = config
            .get_user()
            .filter(|u| !u.is_empty())
            .ok_or_else(|| contract("db_login_required"))?
            .to_owned();
        let [Host::Unix(socket)] = config.get_hosts() else {
            return Err(contract("db_private_unix_required"));
        };
        if !socket.is_absolute()
            || socket != allowed_socket
            || !config.get_hostaddrs().is_empty()
            || config.get_ports().len() > 1
        {
            return Err(contract("db_unix_endpoint"));
        }
        // SSL is not negotiated on this M1 Unix path. NoTls's documented
        // Prefer behavior is explicit here; Require/Direct are rejected before
        // opening a socket, never silently rewritten to Disable.
        if !matches!(config.get_ssl_mode(), SslMode::Disable | SslMode::Prefer)
            || config.get_ssl_negotiation() != SslNegotiation::Postgres
        {
            return Err(contract("db_unix_tls_unsupported"));
        }
        if config.get_target_session_attrs() != TargetSessionAttrs::Any
            || config.get_load_balance_hosts() != LoadBalanceHosts::Disable
            || config.get_options().is_some()
        {
            return Err(contract("db_dsn_option_unsupported"));
        }
        let port = config.get_ports().first().copied().unwrap_or(5432);
        let socket = socket.join(format!(".s.PGSQL.{port}"));
        let requested = config
            .get_connect_timeout()
            .copied()
            .filter(|d| !d.is_zero())
            .unwrap_or(RPC_DEADLINE);
        let deadline = requested.min(RPC_DEADLINE);
        Ok(Self {
            config,
            user,
            socket,
            deadline,
        })
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ConnectionRole {
    Control,
    Service,
}

/// All nine readers are explicit variants. i64 limits retain the original
/// integer/bigint parameter choice. None is the original SQL NULL.
#[derive(Debug)]
pub enum HostRead {
    Scopes {
        scope: Option<String>,
        after: Option<String>,
        limit: Option<i64>,
    },
    Runs {
        scope: String,
        after_created_at: Option<String>,
        after_run_id: Option<String>,
        limit: Option<i64>,
    },
    Effects {
        scope: String,
        after_created_at: Option<String>,
        after_effect_id: Option<String>,
        limit: Option<i64>,
    },
    RunEffects {
        run: String,
        after_created_at: Option<String>,
        after_effect_id: Option<String>,
        limit: Option<i64>,
    },
    Effect {
        effect: String,
    },
    ScopeInstalls {
        scope: String,
        after: Option<String>,
        limit: Option<i64>,
    },
    InstallFibers {
        install: String,
        after: Option<String>,
        limit: Option<i64>,
    },
    RunPins {
        run: String,
        after: Option<String>,
        limit: Option<i64>,
    },
    Request {
        request_key: String,
    },
}
impl Default for HostRead {
    fn default() -> Self {
        Self::Scopes {
            scope: None,
            after: None,
            limit: Some(64),
        }
    }
}
impl HostRead {
    pub fn name(&self) -> &'static str {
        match self {
            Self::Scopes { .. } => "host_scopes",
            Self::Runs { .. } => "host_runs",
            Self::Effects { .. } => "host_effects",
            Self::RunEffects { .. } => "host_run_effects",
            Self::Effect { .. } => "host_effect",
            Self::ScopeInstalls { .. } => "host_scope_installs",
            Self::InstallFibers { .. } => "host_install_fibers",
            Self::RunPins { .. } => "host_run_pins",
            Self::Request { .. } => "host_request",
        }
    }
    fn query(&self) -> (&'static str, Vec<Param>) {
        let uuid = |s: &String| Param::uuid(Some(s));
        let opt = |s: &Option<String>| Param::uuid(s.as_deref());
        match self {
            Self::Scopes {
                scope,
                after,
                limit,
            } => (
                "SELECT v24.host_scopes($1,$2,$3),pg_catalog.clock_timestamp()",
                vec![opt(scope), opt(after), Param::limit(*limit)],
            ),
            Self::Runs {
                scope,
                after_created_at,
                after_run_id,
                limit,
            } => (
                "SELECT v24.host_runs($1,$2,$3,$4),pg_catalog.clock_timestamp()",
                vec![
                    uuid(scope),
                    Param::timestamp(after_created_at.as_deref()),
                    opt(after_run_id),
                    Param::limit(*limit),
                ],
            ),
            Self::Effects {
                scope,
                after_created_at,
                after_effect_id,
                limit,
            } => (
                "SELECT v24.host_effects($1,$2,$3,$4),pg_catalog.clock_timestamp()",
                vec![
                    uuid(scope),
                    Param::timestamp(after_created_at.as_deref()),
                    opt(after_effect_id),
                    Param::limit(*limit),
                ],
            ),
            Self::RunEffects {
                run,
                after_created_at,
                after_effect_id,
                limit,
            } => (
                "SELECT v24.host_run_effects($1,$2,$3,$4),pg_catalog.clock_timestamp()",
                vec![
                    uuid(run),
                    Param::timestamp(after_created_at.as_deref()),
                    opt(after_effect_id),
                    Param::limit(*limit),
                ],
            ),
            Self::Effect { effect } => (
                "SELECT v24.host_effect($1),pg_catalog.clock_timestamp()",
                vec![uuid(effect)],
            ),
            Self::ScopeInstalls {
                scope,
                after,
                limit,
            } => (
                "SELECT v24.host_scope_installs($1,$2,$3),pg_catalog.clock_timestamp()",
                vec![uuid(scope), opt(after), Param::limit(*limit)],
            ),
            Self::InstallFibers {
                install,
                after,
                limit,
            } => (
                "SELECT v24.host_install_fibers($1,$2,$3),pg_catalog.clock_timestamp()",
                vec![uuid(install), opt(after), Param::limit(*limit)],
            ),
            Self::RunPins { run, after, limit } => (
                "SELECT v24.host_run_pins($1,$2,$3),pg_catalog.clock_timestamp()",
                vec![uuid(run), opt(after), Param::limit(*limit)],
            ),
            Self::Request { request_key } => (
                "SELECT v24.host_request($1),pg_catalog.clock_timestamp()",
                vec![Param::text(request_key)],
            ),
        }
    }
}

/// Serializable telemetry, never accepted as an IDLE/admission constructor.
#[derive(Clone, Copy, Debug)]
pub struct IdleTrace {
    pub pid: i32,
    pub operation: u64,
    pub rfq: u64,
    pub driver_polls: u64,
    pub rollback: bool,
}
struct Idle {
    point: Checkpoint,
    operation: u64,
    rollback: bool,
}
struct Cancellation {
    poison: Rc<Cell<bool>>,
    armed: bool,
}
impl Drop for Cancellation {
    fn drop(&mut self) {
        if self.armed {
            self.poison.set(true);
        }
    }
}
struct Side {
    client: Option<Client>,
    driver: Option<JoinHandle<Result<(), tokio_postgres::Error>>>,
    close_result: Option<Result<(), DbError>>,
    shared: Arc<Mutex<Shared>>,
    poison: Rc<Cell<bool>>,
    idle: Option<Idle>,
    operation: u64,
    pid: i32,
    user: String,
}
impl Side {
    async fn open(login: Login) -> Result<Self, DbError> {
        let shared = Shared::new();
        let open = async {
            let stream = UnixStream::connect(&login.socket)
                .await
                .map_err(|_| contract("db_unix_connect"))?;
            login
                .config
                .connect_raw(Observed::new(stream, shared.clone()), NoTls)
                .await
                .map_err(DbError::postgres)
        };
        let (client, connection) = tokio::time::timeout(login.deadline, open)
            .await
            .map_err(|_| contract("db_connect_timeout"))??;
        // The Drop guard is owned before tokio::spawn: an abort before the first
        // poll still records an unknown terminal and cannot keep an old I.
        let driver = tokio::spawn(Supervised::new(connection, shared.clone()));
        let mut side = Self {
            client: Some(client),
            driver: Some(driver),
            close_result: None,
            shared,
            poison: Rc::new(Cell::new(false)),
            idle: None,
            operation: 0,
            pid: 0,
            user: login.user,
        };
        if let Err(error) = side.setup().await {
            let _ = side.close().await;
            return Err(error);
        }
        Ok(side)
    }
    fn snapshot(&self) -> Result<Checkpoint, DbError> {
        self.shared
            .lock()
            .map(|s| s.checkpoint())
            .map_err(|_| contract("db_driver_state"))
    }
    fn healthy(&self) -> Result<Checkpoint, DbError> {
        let point = self.snapshot()?;
        if self.poison.get()
            || point.invalid
            || point.terminal != Terminal::Running
            || self.driver.as_ref().is_none_or(JoinHandle::is_finished)
        {
            self.poison.set(true);
            return Err(contract("db_poisoned"));
        }
        Ok(point)
    }
    fn client(&self) -> Result<&Client, DbError> {
        self.client.as_ref().ok_or_else(|| contract("db_closed"))
    }
    fn start(&mut self) -> Result<Cancellation, DbError> {
        self.healthy()?;
        self.idle = None;
        self.operation = self
            .operation
            .checked_add(1)
            .ok_or_else(|| contract("db_operation_overflow"))?;
        Ok(Cancellation {
            poison: self.poison.clone(),
            armed: true,
        })
    }
    async fn batch(&self, sql: &'static str) -> Result<(), DbError> {
        #[cfg(feature = "gate-fake")]
        if let Ok(mut state) = self.shared.lock() {
            state.stage = match sql {
                "BEGIN" => "begin",
                "COMMIT" => "commit",
                "ROLLBACK" => "rollback",
                _ => "setup",
            };
        }
        tokio::time::timeout(RPC_DEADLINE, self.client()?.batch_execute(sql))
            .await
            .map_err(|_| contract("db_rpc_timeout"))?
            .map_err(DbError::postgres)?;
        #[cfg(feature = "gate-fake")]
        if sql == "COMMIT" {
            let deadline = tokio::time::Instant::now() + RPC_DEADLINE;
            loop {
                let held = {
                    let mut state = self
                        .shared
                        .lock()
                        .map_err(|_| contract("db_driver_state"))?;
                    if state.fault.hold_completion {
                        state.fault.completion_observed = true;
                        true
                    } else {
                        false
                    }
                };
                if !held {
                    break;
                }
                if tokio::time::Instant::now() >= deadline {
                    return Err(contract("db_rpc_timeout"));
                }
                tokio::time::sleep(Duration::from_millis(1)).await;
            }
        }
        Ok(())
    }
    async fn point_after(&self, before: Checkpoint, status: u8) -> Result<Checkpoint, DbError> {
        let expected = before
            .rfq
            .checked_add(1)
            .ok_or_else(|| contract("db_protocol_checkpoint"))?;
        let deadline = tokio::time::Instant::now() + RPC_DEADLINE;
        loop {
            let point = protocol::checkpoint(&self.shared).await.map_err(contract)?;
            self.healthy()?;
            if point.rfq == expected && point.status == Some(status) && point.polls > before.polls {
                return Ok(point);
            }
            if point.rfq > expected
                || (point.rfq == expected && point.status != Some(status))
                || point.invalid
                || point.terminal != Terminal::Running
                || tokio::time::Instant::now() >= deadline
            {
                self.poison.set(true);
                return Err(contract("db_protocol_checkpoint"));
            }
            tokio::time::sleep(Duration::from_millis(1)).await;
        }
    }
    async fn finish(&mut self, sql: &'static str, rollback: bool) -> Result<(), DbError> {
        let before = self.healthy()?;
        self.batch(sql).await?; // Consume the actual successful batch future.
        let point = self.point_after(before, b'I').await?;
        self.idle = Some(Idle {
            point,
            operation: self.operation,
            rollback,
        });
        Ok(())
    }
    async fn setup(&mut self) -> Result<(), DbError> {
        let mut cancel = self.start()?;
        let before = self.healthy()?;
        self.batch("BEGIN").await?;
        self.point_after(before, b'T').await?;
        for sql in SETUP {
            self.batch(sql).await?;
        }
        let before = self.healthy()?;
        let mut rows = tokio::time::timeout(
            RPC_DEADLINE,
            self.client()?
                .query_typed("SELECT session_user::text,pg_catalog.pg_backend_pid()", &[]),
        )
        .await
        .map_err(|_| contract("db_identity_timeout"))?
        .map_err(DbError::postgres)?;
        self.point_after(before, b'T').await?;
        if rows.len() != 1 {
            return Err(contract("db_identity_rows"));
        }
        let row = rows.pop().ok_or_else(|| contract("db_identity_rows"))?;
        let user: String = row.try_get(0).map_err(DbError::postgres)?;
        self.pid = row.try_get(1).map_err(DbError::postgres)?;
        if user != self.user || self.pid <= 0 {
            return Err(contract("db_session_user"));
        }
        self.finish("COMMIT", false).await?;
        cancel.armed = false;
        Ok(())
    }
    async fn call<T>(
        &mut self,
        sql: &'static str,
        params: &[Param],
        decode: impl FnOnce(Row) -> Result<T, DbError>,
    ) -> Result<(T, Instant, Instant), DbError> {
        let mut cancel = self.start()?;
        let started = Instant::now();
        let before = self.healthy()?;
        self.batch("BEGIN").await?;
        self.point_after(before, b'T').await?;
        // query_typed sends unnamed Parse/Bind/Describe/Execute and exactly one
        // Sync. Its Vec collection consumes RowStream through ReadyForQuery.
        // Param keeps the original text input format, including JSONB/int4.
        let binds: Vec<_> = params
            .iter()
            .map(|p| (p as &(dyn ToSql + Sync), p.type_()))
            .collect();
        #[cfg(feature = "gate-fake")]
        if let Ok(mut state) = self.shared.lock() {
            state.stage = "query";
        }
        let query_before = self.healthy()?;
        let result = tokio::time::timeout(RPC_DEADLINE, self.client()?.query_typed(sql, &binds))
            .await
            .map_err(|_| contract("db_rpc_timeout"))?;
        let row = match result {
            Ok(mut rows) => {
                if rows.len() != 1 {
                    return Err(contract("db_rpc_rows"));
                }
                rows.pop().ok_or_else(|| contract("db_rpc_rows"))?
            }
            Err(error) => {
                // ErrorResponse may precede ReadyForQuery. Only a known SQL
                // error permits an explicit awaited rollback to return IDLE.
                // Transport/decode/unknown failures remain permanently poisoned.
                if error.as_db_error().is_none() {
                    return Err(DbError::postgres(error));
                }
                self.point_after(query_before, b'E').await?;
                self.finish("ROLLBACK", true).await?;
                cancel.armed = false;
                return Err(DbError::postgres(error));
            }
        };
        self.point_after(query_before, b'T').await?;
        let decoded = match decode(row) {
            Ok(value) => value,
            Err(error) => {
                self.finish("ROLLBACK", true).await?;
                self.poison.set(true);
                return Err(error);
            }
        };
        // A COMMIT error/timeout is an unknown result. Do not cure it by
        // enqueueing rollback or returning a response from this operation.
        self.finish("COMMIT", false).await?;
        let received = Instant::now();
        cancel.armed = false;
        Ok((decoded, started, received))
    }
    fn trace(&self) -> Result<IdleTrace, DbError> {
        let point = self.healthy()?;
        let idle = self.idle.as_ref().ok_or_else(|| contract("db_not_idle"))?;
        if point.status != Some(b'I')
            || point.rfq != idle.point.rfq
            || point.polls < idle.point.polls
            || idle.operation != self.operation
        {
            self.poison.set(true);
            return Err(contract("db_idle_stale"));
        }
        Ok(IdleTrace {
            pid: self.pid,
            operation: idle.operation,
            rfq: point.rfq,
            driver_polls: point.polls,
            rollback: idle.rollback,
        })
    }
    async fn cleanup_poisoned(&mut self) -> Result<(), DbError> {
        self.poison.set(true);
        self.idle = None;
        // A dropped operation may still be executing. This is owned, bounded
        // cleanup only, never a restoration of admission after cancellation.
        let before = self.snapshot()?;
        self.batch("ROLLBACK").await?;
        let point = protocol::checkpoint(&self.shared).await.map_err(contract)?;
        if point.invalid
            || point.terminal != Terminal::Running
            || point.rfq <= before.rfq
            || point.status != Some(b'I')
        {
            return Err(contract("db_cleanup_unknown"));
        }
        Ok(())
    }
    async fn close(&mut self) -> Result<(), DbError> {
        self.poison.set(true);
        self.idle = None;
        if let Ok(mut shared) = self.shared.lock() {
            shared.closing = true;
        }
        drop(self.client.take());
        #[cfg(feature = "gate-fake")]
        {
            let deadline = tokio::time::Instant::now() + CLOSE_DEADLINE;
            while self
                .shared
                .lock()
                .map_err(|_| contract("db_driver_state"))?
                .fault
                .hold_close
            {
                if tokio::time::Instant::now() >= deadline {
                    return Err(contract("db_close_gate_timeout"));
                }
                tokio::time::sleep(Duration::from_millis(1)).await;
            }
        }
        if let Some(result) = &self.close_result {
            return result.clone();
        }
        // Keep ownership across cancellation. A cancelled close leaves the
        // unconsumed handle available to a subsequent bounded close.
        let driver = self.driver.as_mut().ok_or_else(|| contract("db_closed"))?;
        let first = tokio::time::timeout(CLOSE_DEADLINE, &mut *driver).await;
        let result = match first {
            Ok(Ok(Ok(()))) => Ok(()),
            Ok(_) => Err(contract("db_driver_close")),
            Err(_) => {
                driver.abort();
                match tokio::time::timeout(CLOSE_DEADLINE, &mut *driver).await {
                    Ok(_) => Err(contract("db_driver_aborted")),
                    Err(_) => return Err(contract("db_driver_reap_timeout")),
                }
            }
        };
        let _ = self.driver.take(); // The Ready result has now been consumed exactly once.
        self.close_result = Some(result.clone());
        result
    }
    fn abort(&mut self) {
        self.poison.set(true);
        self.idle = None;
        if let Ok(mut shared) = self.shared.lock() {
            shared.terminal = Terminal::Aborted;
        }
        if let Some(driver) = &self.driver {
            driver.abort();
        }
    }
}
impl Drop for Side {
    fn drop(&mut self) {
        if self
            .driver
            .as_ref()
            .is_some_and(|driver| !driver.is_finished())
        {
            self.abort();
        }
    }
}

/// An immutable response retains the same actual raw source as its Python view.
/// It does not carry a reusable external-IO permit.
struct Decoded {
    raw: RawJsonbSnapshot,
    value: PythonValue,
    server: Option<PgMicros>,
}
fn decode_response(row: Row, policy: PythonPolicy, reader_clock: bool) -> Result<Decoded, DbError> {
    let raw: Raw = row.try_get(0).map_err(DbError::postgres)?;
    let server = if reader_clock {
        Some(row.try_get(1).map_err(DbError::postgres)?)
    } else {
        None
    };
    let value = PythonValue::parse_utf8(&raw.0.wire_bytes()[1..], policy)
        .map_err(|_| contract("db_python_view"))?;
    if value.object_len().is_none() {
        return Err(contract("db_envelope"));
    }
    Ok(Decoded {
        raw: raw.0,
        value,
        server,
    })
}

pub struct DbResponse {
    raw: RawJsonbSnapshot,
    value: PythonValue,
    server: Option<PgMicros>,
    started: Instant,
    received: Instant,
    epoch: OwnerEpoch,
    generation: Rc<Cell<u64>>,
    reader_generation: u64,
    reader_effect: Option<String>,
}
impl DbResponse {
    pub fn raw(&self) -> &RawJsonbSnapshot {
        &self.raw
    }
    pub fn value(&self) -> &PythonValue {
        &self.value
    }
    pub fn server_time(&self) -> Option<PgMicros> {
        self.server
    }
    pub fn lease(&self, original_token: &ClaimToken) -> Result<LeaseObservation, ClockError> {
        let effect = self.value.member("effect").ok_or(ClockError::InvalidTime)?;
        if effect.member("status").and_then(|v| v.text()).as_deref() != Some("claimed") {
            return Err(ClockError::StaleReader);
        }
        let id = effect
            .member("effect_id")
            .and_then(|v| v.text())
            .ok_or(ClockError::DifferentEffect)?;
        if self.reader_effect.as_deref() != Some(id.as_str()) {
            return Err(ClockError::DifferentEffect);
        }
        let attempt = effect
            .member("attempt_no")
            .and_then(|v| v.number().map(str::to_owned))
            .ok_or(ClockError::DifferentToken)?;
        let fence = effect
            .member("fence")
            .and_then(|v| v.number().map(str::to_owned))
            .ok_or(ClockError::DifferentToken)?;
        let owner = effect
            .member("claim_owner")
            .and_then(|v| v.text())
            .ok_or(ClockError::DifferentToken)?;
        if attempt != original_token.attempt().decimal()
            || fence != original_token.fence().decimal()
            || owner != original_token.owner()
        {
            return Err(ClockError::DifferentToken);
        }
        let lease = effect
            .member("lease_until")
            .and_then(|v| v.text())
            .ok_or(ClockError::InvalidTime)?;
        LeaseObservation::observed(
            self.epoch.clone(),
            id,
            original_token.clone(),
            self.generation.clone(),
            self.reader_generation,
            PgMicros::from_json_timestamp(&lease)?,
            self.server.ok_or(ClockError::InvalidTime)?,
            self.started,
            self.received,
        )
    }
}

/// Short borrowed proof. It cannot be reconstructed from IdleTrace telemetry,
/// serialized, cloned or retained across a mutable database operation.
pub struct AllIdle<'a> {
    db: &'a HostDb,
}
impl AllIdle<'_> {
    /// Synchronous final guard; the owner must dispatch immediately with no
    /// intervening await/admission. This proves local knowledge, not a future
    /// remote disconnection that the driver has not yet observed.
    pub fn recheck(&self) -> Result<[IdleTrace; 2], DbError> {
        self.db.idle_traces()
    }
}

/// A DB-only Python json.dumps transmission projection. Construct from the
/// original Python-compatible JSON source BEFORE any sorted canonical view.
/// This preserves object insertion order, duplicate-lastwins and PG first-error
/// SQLSTATE. It is neither a canonical value nor an approval/lease witness.
pub struct SettlementResult {
    ascii: String,
}
impl SettlementResult {
    pub fn from_python_source(source: &[u8], policy: PythonPolicy) -> Result<Self, DbError> {
        params::ordered_ascii(source, policy)
            .map(|ascii| Self { ascii })
            .map_err(contract)
    }
}
pub struct HostDb {
    control: Side,
    service: Side,
    epoch: OwnerEpoch,
    generation: Rc<Cell<u64>>,
    #[cfg(feature = "gate-fake")]
    recovery_fixture: Option<PythonValue>,
}
impl HostDb {
    /// Both DSNs must name the one capability-approved private Unix directory.
    /// Exactly two product sessions; fixture setup/audit is outside this API.
    pub async fn connect(
        control_dsn: &str,
        service_dsn: &str,
        socket_dir: &Path,
        epoch: OwnerEpoch,
    ) -> Result<Self, DbError> {
        let control_login = Login::parse(control_dsn, socket_dir)?;
        let service_login = Login::parse(service_dsn, socket_dir)?;
        let mut control = Side::open(control_login).await?;
        let service = match Side::open(service_login).await {
            Ok(side) => side,
            Err(error) => {
                let _ = control.close().await;
                return Err(error);
            }
        };
        if control.pid == service.pid {
            return Err(contract("db_pid_alias"));
        }
        Ok(Self {
            control,
            service,
            epoch,
            generation: Rc::new(Cell::new(0)),
            #[cfg(feature = "gate-fake")]
            recovery_fixture: None,
        })
    }
    pub fn epoch(&self) -> &OwnerEpoch {
        &self.epoch
    }
    pub fn pids(&self) -> [i32; 2] {
        [self.control.pid, self.service.pid]
    }
    pub fn login_users(&self) -> [&str; 2] {
        [&self.control.user, &self.service.user]
    }
    fn invalidate(&self) -> Result<u64, DbError> {
        let next = self
            .generation
            .get()
            .checked_add(1)
            .ok_or_else(|| contract("db_reader_overflow"))?;
        self.generation.set(next);
        Ok(next)
    }
    fn idle_traces(&self) -> Result<[IdleTrace; 2], DbError> {
        Ok([self.control.trace()?, self.service.trace()?])
    }
    pub fn assert_all_idle(&self) -> Result<AllIdle<'_>, DbError> {
        self.idle_traces()?;
        Ok(AllIdle { db: self })
    }
    fn response(
        &self,
        decoded: Decoded,
        started: Instant,
        received: Instant,
        generation: u64,
        effect: Option<String>,
    ) -> Result<DbResponse, DbError> {
        if generation != self.generation.get() {
            return Err(contract("db_reader_stale"));
        }
        Ok(DbResponse {
            raw: decoded.raw,
            value: decoded.value,
            server: decoded.server,
            started,
            received,
            epoch: self.epoch.clone(),
            generation: self.generation.clone(),
            reader_generation: generation,
            reader_effect: effect,
        })
    }
    pub async fn read(
        &mut self,
        request: HostRead,
        policy: PythonPolicy,
    ) -> Result<DbResponse, DbError> {
        self.idle_traces()?;
        let generation = self.invalidate()?;
        let effect = match &request {
            HostRead::Effect { effect } => uuid_identity(effect),
            _ => None,
        };
        let (sql, params) = request.query();
        let (row, start, end) = self
            .control
            .call(sql, &params, |row| decode_response(row, policy, true))
            .await?;
        let response = self.response(row, start, end, generation, effect);
        if response.is_err() {
            self.control.poison.set(true);
        }
        response
    }
    pub async fn claim(
        &mut self,
        effect: &str,
        lease_ms: i64,
        policy: PythonPolicy,
    ) -> Result<DbResponse, DbError> {
        let body = format!(
            "{{\"v\":1,\"class\":\"claim\",\"claim\":null,\"body\":{{\"lease_ms\":{lease_ms}}}}}"
        );
        self.advance(effect, body, policy).await
    }
    pub async fn settle(
        &mut self,
        effect: &str,
        original_token: &ClaimToken,
        class: OutcomeClass,
        kind: &str,
        result: &SettlementResult,
        policy: PythonPolicy,
    ) -> Result<DbResponse, DbError> {
        let kind = serde_json::to_string(kind).map_err(|_| contract("db_kind"))?;
        let owner =
            serde_json::to_string(original_token.owner()).map_err(|_| contract("db_owner"))?;
        let result = &result.ascii;
        let body = format!(
            "{{\"v\":1,\"class\":\"{}\",\"claim\":{{\"attempt\":{},\"fence\":{},\"owner\":{owner}}},\"body\":{{\"kind\":{kind},\"result\":{result}}}}}",
            class.name(),
            original_token.attempt().decimal(),
            original_token.fence().decimal()
        );
        self.advance(effect, body, policy).await
    }
    async fn advance(
        &mut self,
        effect: &str,
        body: String,
        policy: PythonPolicy,
    ) -> Result<DbResponse, DbError> {
        self.idle_traces()?;
        let generation = self.invalidate()?;
        let (row, start, end) = self
            .service
            .call(
                "SELECT v24.advance($1,$2)",
                &[Param::uuid(Some(effect)), Param::json(body)],
                |row| decode_response(row, policy, false),
            )
            .await?;
        let response = self.response(row, start, end, generation, None);
        if response.is_err() {
            self.service.poison.set(true);
        }
        response
    }
    pub async fn recover(
        &mut self,
        scope: &str,
        original_key: &str,
        limit: Option<i64>,
        policy: PythonPolicy,
    ) -> Result<RecoveryOutcome, DbError> {
        self.idle_traces()?;
        let generation = self.invalidate()?;
        let (row, start, end) = self
            .control
            .call(
                "SELECT v24.command_recover($1,$2,$3)",
                &[
                    Param::uuid(Some(scope)),
                    Param::text(original_key),
                    Param::limit(limit),
                ],
                |row| decode_response(row, policy, false),
            )
            .await?;
        let response = match self.response(row, start, end, generation, None) {
            Ok(response) => response,
            Err(error) => {
                self.control.poison.set(true);
                return Err(error);
            }
        };
        // Gate-only corruption of a completed real RPC's decoded envelope.
        // The exact product validator and poison branch below remain mandatory;
        // no alternate SQL, success receipt or synthetic raw source is created.
        #[cfg(feature = "gate-fake")]
        let response = if let Some(value) = self.recovery_fixture.take() {
            DbResponse { value, ..response }
        } else {
            response
        };
        match RecoveryReport::parse(&response, scope) {
            Ok(report) => Ok(RecoveryOutcome::Applied { response, report }),
            Err(error) if error.reason() == "db_recovery_domain" => {
                Ok(RecoveryOutcome::Domain { response })
            }
            Err(error) => {
                self.control.poison.set(true);
                Err(error)
            }
        }
    }
    pub async fn cleanup_poisoned(&mut self) -> Result<(), DbError> {
        self.invalidate()?;
        // Both sides lose qualification, even if later cleanup observes I.
        self.control.poison.set(true);
        self.service.poison.set(true);
        let control = self.control.cleanup_poisoned().await;
        let service = self.service.cleanup_poisoned().await;
        control.and(service)
    }
    pub async fn close(&mut self) -> Result<(), DbError> {
        self.invalidate()?;
        let control = self.control.close().await;
        let service = self.service.close().await;
        control.and(service)
    }
}
#[derive(Clone, Copy, Debug)]
pub enum OutcomeClass {
    Success,
    Failure,
    Unknown,
}
impl OutcomeClass {
    fn name(self) -> &'static str {
        match self {
            Self::Success => "success",
            Self::Failure => "failure",
            Self::Unknown => "unknown",
        }
    }
}

fn uuid_identity(value: &str) -> Option<String> {
    let value = value
        .strip_prefix('{')
        .and_then(|s| s.strip_suffix('}'))
        .unwrap_or(value);
    let hex: String = value.chars().filter(|c| *c != '-').collect();
    if hex.len() != 32 || !hex.bytes().all(|b| b.is_ascii_hexdigit()) {
        return None;
    }
    let hex = hex.to_ascii_lowercase();
    Some(format!(
        "{}-{}-{}-{}-{}",
        &hex[..8],
        &hex[8..12],
        &hex[12..16],
        &hex[16..20],
        &hex[20..]
    ))
}

fn view_text(view: crate::canonical::PythonView<'_>) -> Option<String> {
    view.codepoints()?
        .iter()
        .map(|c| char::from_u32(*c))
        .collect()
}

/// Strict recovery interpretation is distinct from the RPC envelope: a normal
/// domain error still COMMITs, and is not counted as an applied recovery sweep.
pub enum RecoveryOutcome {
    Applied {
        response: DbResponse,
        report: RecoveryReport,
    },
    Domain {
        response: DbResponse,
    },
}
impl RecoveryOutcome {
    pub fn response(&self) -> &DbResponse {
        match self {
            Self::Applied { response, .. } | Self::Domain { response } => response,
        }
    }
}

pub struct RecoveryReport {
    pub applied: usize,
    pub skipped: usize,
    pub manual_debt: ExactInteger,
    pub has_more: bool,
}
impl RecoveryReport {
    pub fn parse(response: &DbResponse, scope: &str) -> Result<Self, DbError> {
        Self::parse_value(&response.value, scope)
    }
    fn parse_value(value: &PythonValue, scope: &str) -> Result<Self, DbError> {
        let version = value
            .member("v")
            .ok_or_else(|| contract("db_recovery_envelope"))?;
        if version.category() != "int" || version.number() != Some("1") {
            return Err(contract("db_recovery_envelope"));
        }
        if let Some(error) = value.member("error") {
            if error.object_len().is_none() || error.member("code").and_then(|v| v.text()).is_none()
            {
                return Err(contract("db_recovery_error"));
            }
            return Err(contract("db_recovery_domain"));
        }
        if !matches!(
            value
                .member("disposition")
                .and_then(|v| v.text())
                .as_deref(),
            Some("committed" | "replay")
        ) {
            return Err(contract("db_recovery_disposition"));
        }
        let recovery = value
            .member("recovery")
            .ok_or_else(|| contract("db_recovery_shape"))?;
        if recovery
            .member("scope_id")
            .and_then(|v| v.text())
            .and_then(|s| uuid_identity(&s))
            != Some(uuid_identity(scope).ok_or_else(|| contract("db_recovery_scope"))?)
        {
            return Err(contract("db_recovery_scope"));
        }
        let applied_value = recovery
            .member("applied")
            .ok_or_else(|| contract("db_recovery_applied"))?;
        let applied: Vec<_> = applied_value
            .view()
            .array_items()
            .ok_or_else(|| contract("db_recovery_applied"))?
            .collect();
        if applied.len() > 16 {
            return Err(contract("db_recovery_bound"));
        }
        let mut seen = BTreeSet::new();
        for row in &applied {
            let kind = row.member("kind").and_then(view_text);
            let action = row.member("action").and_then(view_text);
            if !matches!(
                kind.as_deref(),
                Some(
                    "host_prepare"
                        | "host_release"
                        | "inspect_resource"
                        | "model_call"
                        | "tool_call"
                )
            ) || !matches!(action.as_deref(), Some("reset_ready" | "settle_unknown"))
            {
                return Err(contract("db_recovery_row"));
            }
            let id = row
                .member("effect_id")
                .and_then(view_text)
                .and_then(|s| uuid_identity(&s))
                .ok_or_else(|| contract("db_recovery_identity"))?;
            if !seen.insert(id) {
                return Err(contract("db_recovery_duplicate"));
            }
        }
        let skipped_value = recovery
            .member("skipped")
            .ok_or_else(|| contract("db_recovery_skipped"))?;
        // All four producers in 49_recovery.sql emit only an effect identity
        // and one of these reasons. Do not invent an applied-row schema here.
        let skipped_rows: Vec<_> = skipped_value
            .view()
            .array_items()
            .ok_or_else(|| contract("db_recovery_skipped"))?
            .collect();
        for row in &skipped_rows {
            let id = row
                .member("effect_id")
                .and_then(view_text)
                .and_then(|s| uuid_identity(&s))
                .ok_or_else(|| contract("db_recovery_skipped_identity"))?;
            if !matches!(
                row.member("reason").and_then(view_text).as_deref(),
                Some("not_claimed" | "manual" | "kind_unsupported")
            ) {
                return Err(contract("db_recovery_skipped_reason"));
            }
            if !seen.insert(id) {
                return Err(contract("db_recovery_duplicate"));
            }
        }
        let skipped = skipped_rows.len();
        let manual_value = recovery
            .member("manual_debt")
            .ok_or_else(|| contract("db_recovery_manual"))?;
        let manual_debt = ExactInteger::parse(
            manual_value
                .number()
                .ok_or_else(|| contract("db_recovery_manual"))?,
        )
        .map_err(contract)?;
        if manual_debt < 0.into() {
            return Err(contract("db_recovery_manual"));
        }
        let has_more = recovery
            .member("has_more")
            .and_then(|v| v.view().boolean())
            .ok_or_else(|| contract("db_recovery_more"))?;
        Ok(Self {
            applied: applied.len(),
            skipped,
            manual_debt,
            has_more,
        })
    }
}

#[cfg(feature = "gate-fake")]
pub mod gate {
    use super::*;
    use crate::canonical::JsonPath;
    pub use protocol::parser_case;
    pub fn lease_integer_error() -> DbError {
        contract("db_lease_integer")
    }
    pub fn decode_wire(raw: &[u8]) -> Result<RawJsonbSnapshot, DbError> {
        use tokio_postgres::types::{FromSql, Type};
        Raw::from_sql(&Type::JSONB, raw)
            .map(|r| r.0)
            .map_err(|_| contract("db_jsonb_wire"))
    }
    pub fn redact(error: tokio_postgres::Error) -> DbError {
        DbError::postgres(error)
    }
    pub fn ordered_ascii(source: &[u8], policy: PythonPolicy) -> Result<String, DbError> {
        params::ordered_ascii(source, policy).map_err(contract)
    }
    pub fn parameter_diagnostics(sensitive: &str) -> String {
        format!(
            "{:?}",
            [Param::text(sensitive), Param::json(sensitive.to_owned())]
        )
    }
    pub fn ascii_transmission(value: &PythonValue) -> Result<String, DbError> {
        params::ascii_transmission(value).map_err(contract)
    }
    pub fn recovery(value: &PythonValue, scope: &str) -> Result<RecoveryReport, DbError> {
        RecoveryReport::parse_value(value, scope)
    }
    pub async fn recovery_fixture(
        db: &mut HostDb,
        value: PythonValue,
        scope: &str,
        key: &str,
    ) -> Result<RecoveryOutcome, DbError> {
        db.recovery_fixture = Some(value);
        db.recover(scope, key, Some(16), PythonPolicy::default())
            .await
    }
    /// No public HostDb SQL seam: only this gate-fake fixed scalar oracle may
    /// replay the numeric corpus through the SAME FromSql implementation.
    pub struct NumericCapture {
        pub scalar: RawJsonbSnapshot,
        pub wrapped: RawJsonbSnapshot,
        pub server: PgMicros,
    }
    pub async fn numeric(db: &mut HostDb, text: &[u8]) -> Result<NumericCapture, DbError> {
        db.idle_traces()?;
        db.invalidate()?;
        let (row, _, _) = db.control.call("SELECT $1::jsonb,jsonb_build_object('items',jsonb_build_array(jsonb_build_object('descriptor',$1::jsonb))),pg_catalog.clock_timestamp()", &[Param::json_bytes(text.to_vec())], Ok).await?;
        let scalar: Raw = row.try_get(0).map_err(DbError::postgres)?;
        let wrapped: Raw = row.try_get(1).map_err(DbError::postgres)?;
        let server = row.try_get(2).map_err(DbError::postgres)?;
        Ok(NumericCapture {
            scalar: scalar.0,
            wrapped: wrapped.0,
            server,
        })
    }
    pub async fn service_reader(
        db: &mut HostDb,
        request: HostRead,
        policy: PythonPolicy,
    ) -> Result<DbResponse, DbError> {
        db.idle_traces()?;
        let generation = db.invalidate()?;
        let (sql, params) = request.query();
        let (row, start, end) = db
            .service
            .call(sql, &params, |row| decode_response(row, policy, true))
            .await?;
        db.response(row, start, end, generation, None)
    }
    pub async fn unclosed(db: &mut HostDb, role: ConnectionRole) -> Result<(), DbError> {
        db.invalidate()?;
        let side = match role {
            ConnectionRole::Control => &mut db.control,
            ConnectionRole::Service => &mut db.service,
        };
        let _cancel = side.start()?;
        let before = side.healthy()?;
        side.batch("BEGIN").await?;
        side.point_after(before, b'T').await?;
        Ok(())
    }
    pub fn source_span(
        response: &DbResponse,
        path: &[JsonPath<'_>],
    ) -> Result<std::ops::Range<usize>, DbError> {
        response
            .raw
            .exact_at(path)
            .map(|(span, _)| span)
            .map_err(|_| contract("db_source_span"))
    }
    pub enum Fault {
        Notice,
        HoldZ(bool),
        HoldStage(Option<&'static str>),
        HoldClose(bool),
        HoldCompletion(bool),
        HoldCheckpoint(bool),
        UnknownDrop,
        HoldAfterError,
        Fragment(usize),
        EofAfter(usize),
        ChannelClosed,
        ExtraRfq,
        Eof,
        Panic,
        UnexpectedOk,
        ZStatus(u8),
        ZLength(u32),
        Abort,
    }
    pub struct Controller {
        shared: Arc<Mutex<Shared>>,
        poison: Rc<Cell<bool>>,
        abort: tokio::task::AbortHandle,
    }
    impl Controller {
        pub fn stage(&self) -> &'static str {
            self.shared.lock().map(|s| s.stage).unwrap_or("invalid")
        }
        pub fn barrier(&self) -> Option<&'static str> {
            self.shared.lock().ok().and_then(|s| {
                if s.fault.completion_observed {
                    Some("completion")
                } else if s.fault.checkpoint_observed {
                    Some("checkpoint")
                } else {
                    None
                }
            })
        }
        pub fn held(&self) -> bool {
            self.shared.lock().is_ok_and(|s| s.fault.held_observed)
        }
        pub fn snapshot(&self) -> (u64, Option<u8>, u64, &'static str, bool, u64) {
            self.shared
                .lock()
                .map(|s| {
                    (
                        s.rfq,
                        s.status,
                        s.polls,
                        match s.terminal {
                            Terminal::Running => "Running",
                            Terminal::Ok => "Ok",
                            Terminal::Error => "Error",
                            Terminal::Aborted => "Aborted",
                            Terminal::Panicked => "Panicked",
                            Terminal::Dropped => "Dropped",
                        },
                        s.invalid,
                        s.notices,
                    )
                })
                .unwrap_or((0, None, 0, "Invalid", true, 0))
        }
        pub fn fault(&self, fault: Fault) {
            if matches!(fault, Fault::UnknownDrop) {
                self.abort.abort();
                return;
            }
            if matches!(fault, Fault::Abort) {
                self.poison.set(true);
                if let Ok(mut state) = self.shared.lock() {
                    state.terminal = Terminal::Aborted;
                }
                self.abort.abort();
                return;
            }
            if let Ok(mut state) = self.shared.lock() {
                match fault {
                    Fault::HoldClose(v) => state.fault.hold_close = v,
                    Fault::HoldCompletion(v) => {
                        state.fault.hold_completion = v;
                        state.fault.completion_observed = false;
                    }
                    Fault::HoldCheckpoint(v) => {
                        state.fault.hold_checkpoint = v;
                        state.fault.checkpoint_observed = false;
                    }
                    Fault::Notice => state.fault.notice = true,
                    Fault::HoldZ(v) => {
                        state.fault.hold_z = v;
                        if !v {
                            state.fault.hold_stage = None;
                            state.fault.hold_after_error = false;
                            state.fault.held_observed = false;
                        }
                    }
                    Fault::HoldAfterError => state.fault.hold_after_error = true,
                    Fault::UnknownDrop => unreachable!(),
                    Fault::HoldStage(v) => state.fault.hold_stage = v,
                    Fault::Fragment(v) => state.fault.fragment = Some(v),
                    Fault::EofAfter(bytes) => state.fault.eof_after = Some(bytes),
                    Fault::ChannelClosed => {
                        state.fault.eof = true;
                    }
                    Fault::ExtraRfq => state.fault.extra_rfq = true,
                    Fault::Eof => state.fault.eof = true,
                    Fault::Panic => state.fault.panic = true,
                    Fault::UnexpectedOk => state.fault.unexpected_ok = true,
                    Fault::ZStatus(v) => state.fault.z_status = Some(v),
                    Fault::ZLength(v) => state.fault.z_length = Some(v),
                    Fault::Abort => unreachable!(),
                }
            }
            protocol::wake(&self.shared);
        }
    }
    pub fn controller(db: &HostDb, role: ConnectionRole) -> Controller {
        let side = match role {
            ConnectionRole::Control => &db.control,
            ConnectionRole::Service => &db.service,
        };
        Controller {
            shared: side.shared.clone(),
            poison: side.poison.clone(),
            abort: side.driver.as_ref().expect("gate_db_closed").abort_handle(),
        }
    }
    pub fn fault(db: &mut HostDb, role: ConnectionRole, fault: Fault) {
        controller(db, role).fault(fault);
    }
    /// Actual connect_raw connection, aborted synchronously before its FIRST
    /// task poll. No third connection or CancelRequest is used.
    pub async fn abort_before_first_poll(
        dsn: &str,
        socket: &Path,
    ) -> Result<(u64, &'static str, i32), DbError> {
        let login = Login::parse(dsn, socket)?;
        let shared = Shared::new();
        let stream = tokio::time::timeout(login.deadline, UnixStream::connect(&login.socket))
            .await
            .map_err(|_| contract("db_connect_timeout"))?
            .map_err(|_| contract("db_unix_connect"))?;
        let (client, connection) = tokio::time::timeout(
            login.deadline,
            login
                .config
                .connect_raw(Observed::new(stream, shared.clone()), NoTls),
        )
        .await
        .map_err(|_| contract("db_connect_timeout"))?
        .map_err(DbError::postgres)?;
        let mut task = tokio::spawn(Supervised::new(connection, shared.clone()));
        task.abort();
        drop(client);
        let joined = tokio::time::timeout(CLOSE_DEADLINE, &mut task)
            .await
            .map_err(|_| contract("db_driver_reap_timeout"))?;
        if !joined.is_err_and(|e| e.is_cancelled()) {
            return Err(contract("db_abort_not_cancelled"));
        }
        let state = shared.lock().map_err(|_| contract("db_driver_state"))?;
        if state.polls != 0 || state.terminal != Terminal::Dropped {
            return Err(contract("db_abort_polled"));
        }
        Ok((
            state.polls,
            "Dropped",
            state
                .backend_pid
                .filter(|p| *p > 0)
                .ok_or_else(|| contract("db_startup_pid"))?,
        ))
    }
    pub fn validate_dsn(dsn: &str, socket: &Path) -> Result<(), DbError> {
        Login::parse(dsn, socket).map(|_| ())
    }
}
