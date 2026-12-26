//! Original-file journal v1. Historical validation and new host writes are
//! deliberately separate domains. All durable state belongs to this owner.
use crate::canonical::{PythonPolicy, PythonValue, PythonView};
use rustix::fs::{FlockOperation, Mode, fchmod, flock};
use std::collections::{BTreeMap, BTreeSet};
use std::fs::{self, File, OpenOptions};
use std::io::{Read, Seek, SeekFrom, Write};
use std::os::fd::AsRawFd;
use std::os::unix::fs::{FileExt, OpenOptionsExt, PermissionsExt};
use std::path::Path;

pub const EVENT_TYPES: [&str; 6] = [
    "command_prepared",
    "command_committed",
    "effect_prepared",
    "dispatch_started",
    "dispatch_finished",
    "settlement_committed",
];
type Result<T> = std::result::Result<T, JournalError>;

/// Stable classifications only: never contains a path, key or user value.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct JournalError {
    pub class: &'static str,
    pub reason: &'static str,
}
impl JournalError {
    fn new(class: &'static str, reason: &'static str) -> Self {
        Self { class, reason }
    }
    fn io() -> Self {
        Self::new("JournalError", "journal_io")
    }
    fn corrupt() -> Self {
        Self::new("JournalCorrupt", "journal_corrupt")
    }
}
impl std::fmt::Display for JournalError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(self.reason)
    }
}
impl std::error::Error for JournalError {}

/// Python string identity, including isolated surrogate codepoints.
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct JournalText(Vec<u32>);
impl JournalText {
    pub fn from_text(value: &str) -> Self {
        Self(value.chars().map(u32::from).collect())
    }
    pub fn codepoints(&self) -> &[u32] {
        &self.0
    }
}
#[derive(Clone)]
pub struct Record {
    raw: Vec<u8>,
    value: PythonValue,
    event: &'static str,
    effect: JournalText,
    run: Option<JournalText>,
}
impl Record {
    /// Exact complete JSON line content, without its original CR/LF separator.
    pub fn raw_bytes(&self) -> &[u8] {
        &self.raw
    }
    pub fn value(&self) -> &PythonValue {
        &self.value
    }
    pub fn event_type(&self) -> &'static str {
        self.event
    }
    pub fn effect_id(&self) -> &JournalText {
        &self.effect
    }
    pub fn run_id(&self) -> Option<&JournalText> {
        self.run.as_ref()
    }
}

fn text(value: PythonView<'_>, expected: &str) -> bool {
    value
        .codepoints()
        .is_some_and(|v| v.iter().copied().eq(expected.chars().map(u32::from)))
}
fn numeric_equal(value: PythonView<'_>, integer: usize) -> bool {
    if let Some(b) = value.boolean() {
        return usize::from(b) == integer;
    }
    let Some(n) = value.number() else {
        return false;
    };
    if n.contains(['.', 'e', 'E']) {
        // Float/int equality in Python is exact, not an int-to-float coercion.
        n.parse::<f64>().is_ok_and(|v| {
            v.is_finite()
                && v >= 0.0
                && v.fract() == 0.0
                && v < (u128::MAX as f64)
                && v as u128 == integer as u128
        })
    } else {
        n.parse::<usize>().is_ok_and(|v| v == integer)
    }
}
fn decode(raw: &[u8]) -> Result<PythonValue> {
    PythonValue::parse_utf8(raw, PythonPolicy::default()).map_err(|error| {
        match error.python_failure.map(|f| f.error) {
            Some("ValueError") => JournalError::new("ValueError", "journal_python_integer_limit"),
            Some("RecursionError") => {
                JournalError::new("RecursionError", "journal_python_recursion_limit")
            }
            _ => JournalError::corrupt(),
        }
    })
}
fn validate(raw: &[u8], number: usize) -> Result<Record> {
    let value = decode(raw)?;
    let root = value.view();
    if root.object_items().is_none() {
        return Err(JournalError::corrupt());
    }
    if !root.member("v").is_some_and(|v| numeric_equal(v, 1)) {
        return Err(JournalError::new("JournalVersionError", "journal_version"));
    }
    let event_value = root.member("event_type");
    if event_value.is_some_and(|v| v.object_items().is_some() || v.array_items().is_some()) {
        // Python's frozenset membership raises TypeError for an unhashable value.
        return Err(JournalError::new("TypeError", "journal_unhashable_event"));
    }
    let event = EVENT_TYPES
        .iter()
        .copied()
        .find(|e| event_value.is_some_and(|v| text(v, e)))
        .ok_or_else(JournalError::corrupt)?;
    const CORE: [&str; 7] = [
        "v",
        "seq",
        "event_type",
        "effect_id",
        "request_digest",
        "claim",
        "payload",
    ];
    if CORE
        .iter()
        .filter(|k| **k != "claim")
        .any(|k| root.member(k).is_none())
        || root.object_items().unwrap().any(|(key, _)| {
            !CORE
                .iter()
                .chain(["run_id"].iter())
                .any(|k| key.iter().copied().eq(k.chars().map(u32::from)))
        })
    {
        return Err(JournalError::corrupt());
    }
    let effect = root
        .member("effect_id")
        .and_then(|v| v.codepoints())
        .filter(|v| !v.is_empty())
        .ok_or_else(JournalError::corrupt)?;
    let digest = root
        .member("request_digest")
        .and_then(|v| v.codepoints())
        .ok_or_else(JournalError::corrupt)?;
    if digest.len() != 64 || !digest.iter().all(|c| matches!(*c, 48..=57 | 97..=102)) {
        return Err(JournalError::corrupt());
    }
    if root
        .member("payload")
        .is_none_or(|v| v.object_items().is_none())
    {
        return Err(JournalError::corrupt());
    }
    let run = match root.member("run_id") {
        Some(v) => Some(JournalText(
            v.codepoints().ok_or_else(JournalError::corrupt)?.to_vec(),
        )),
        None => None,
    };
    if root
        .member("claim")
        .is_some_and(|v| !v.is_null() && v.object_items().is_none())
    {
        return Err(JournalError::corrupt());
    }
    if !root.member("seq").is_some_and(|v| numeric_equal(v, number)) {
        return Err(JournalError::corrupt());
    }
    let effect = JournalText(effect.to_vec());
    Ok(Record {
        raw: raw.to_vec(),
        value,
        event,
        effect,
        run,
    })
}

fn secret_scan(root: PythonView<'_>) -> Result<()> {
    let mut pending = vec![root];
    while let Some(value) = pending.pop() {
        if let Some(items) = value.object_items() {
            for (key, item) in items {
                let lower: Option<String> = key.iter().map(|c| char::from_u32(*c)).collect();
                if lower.is_some_and(|k| {
                    matches!(
                        k.to_lowercase().as_str(),
                        "api_key"
                            | "apikey"
                            | "authorization"
                            | "dsn"
                            | "database_url"
                            | "deepseek_api_key"
                            | "openai_api_key"
                            | "access_token"
                            | "bearer"
                    )
                }) {
                    return Err(JournalError::new("JournalError", "journal_secret"));
                }
                pending.push(item);
            }
        } else if let Some(items) = value.array_items() {
            pending.extend(items);
        } else if let Some(points) = value.codepoints() {
            // Prefixes are ASCII, but Python re.IGNORECASE also accepts its
            // Unicode case variants. Preserve surrogate strings without encoding.
            secret_text(points.iter().copied())?;
        }
    }
    Ok(())
}
fn secret_text(points: impl Iterator<Item = u32>) -> Result<()> {
    let prefix: String = points
        .take(16)
        .map(|c| char::from_u32(c).unwrap_or('\u{fffd}'))
        .collect();
    let lower = prefix.to_lowercase().replace('\u{17f}', "s");
    let credential_prefix = lower
        .strip_prefix("bearer")
        .is_some_and(|tail| tail.chars().next().is_some_and(python_space));
    let database_prefix = lower
        .split_once("://")
        .is_some_and(|(scheme, _)| matches!(scheme, "postgres" | "postgresql"));
    if database_prefix || credential_prefix {
        Err(JournalError::new("JournalError", "journal_secret"))
    } else {
        Ok(())
    }
}
fn python_space(c: char) -> bool {
    c.is_whitespace() || matches!(c, '\u{1c}'..='\u{1f}')
}
fn closed(value: PythonView<'_>, required: &[&str], optional: &[&str]) -> bool {
    value.object_items().is_some_and(|mut items| {
        !items.any(|(key, _)| {
            !required
                .iter()
                .chain(optional)
                .any(|k| key.iter().copied().eq(k.chars().map(u32::from)))
        })
    }) && required.iter().all(|k| value.member(k).is_some())
}
/// The four observed Python host event families only. command_* remain a
/// journal compatibility vocabulary, with no invented production host API.
fn host_payload(event: &str, payload: PythonView<'_>) -> Result<()> {
    let kind = payload.member("kind").and_then(|v| {
        [
            "model_call",
            "tool_call",
            "host_prepare",
            "host_release",
            "inspect_resource",
        ]
        .into_iter()
        .find(|k| text(v, k))
    });
    let base = ["kind", "request", "claim"];
    let valid = match event {
        "effect_prepared" => {
            kind.is_some()
                && if payload.member("local_failure").is_some() {
                    closed(payload, &["kind", "request", "claim", "local_failure"], &[])
                } else if kind == Some("model_call") {
                    closed(
                        payload,
                        &[
                            "kind",
                            "request",
                            "claim",
                            "seed_messages",
                            "appended_messages",
                        ],
                        &[],
                    )
                } else {
                    closed(payload, &base, &[])
                }
        }
        "dispatch_started" => match kind {
            Some("model_call") => closed(payload, &["kind", "request", "claim", "prepared"], &[]),
            Some("tool_call") => closed(
                payload,
                &["kind", "request", "claim", "provider_tool_call_id"],
                &[],
            ),
            Some(_) => closed(payload, &base, &[]),
            None => false,
        },
        "dispatch_finished" if payload.member("no_io").is_some() => {
            kind.is_some()
                && closed(payload, &["kind", "outcome", "no_io"], &[])
                && payload.member("no_io").and_then(|v| v.boolean()) == Some(true)
        }
        "dispatch_finished" => match kind {
            Some("model_call") => closed(
                payload,
                &[
                    "kind",
                    "request",
                    "claim",
                    "outcome",
                    "http_status",
                    "raw_response_base64",
                    "wall_ms",
                    "mapping",
                    "assistant_message",
                    "tool_calls",
                    "reason",
                ],
                &[],
            ),
            Some("tool_call") => closed(
                payload,
                &[
                    "kind",
                    "request",
                    "claim",
                    "outcome",
                    "tool_result",
                    "tool_message",
                    "parent_effect_id",
                    "ordinal",
                    "reason",
                ],
                &[],
            ),
            Some(_) => closed(
                payload,
                &[
                    "kind",
                    "request",
                    "claim",
                    "outcome",
                    "resource_result",
                    "reason",
                ],
                &[],
            ),
            None => false,
        },
        "settlement_committed" if payload.member("conflict").is_some() => {
            payload
                .member("conflict")
                .and_then(|v| v.boolean())
                .is_some()
                && if payload
                    .member("reason")
                    .is_some_and(|v| text(v, "database_terminal_no_dispatch"))
                {
                    payload.member("conflict").and_then(|v| v.boolean()) == Some(true)
                        && closed(payload, &["conflict", "reason"], &[])
                } else if payload
                    .member("reason")
                    .is_some_and(|v| text(v, "database_terminal_no_outcome"))
                {
                    payload.member("conflict").and_then(|v| v.boolean()) == Some(true)
                        && closed(payload, &["conflict", "reason", "database_status"], &[])
                } else {
                    closed(
                        payload,
                        &["conflict", "reason", "outcome"],
                        &["stored_claim"],
                    )
                }
        }
        "settlement_committed" => closed(payload, &["outcome", "response"], &["reconciled"]),
        _ => false,
    };
    if valid {
        Ok(())
    } else {
        Err(JournalError::new("JournalError", "journal_host_payload"))
    }
}

#[derive(Default)]
struct Io {
    #[cfg(feature = "gate-fake")]
    gate: Option<gate::Probe>,
}
impl Io {
    fn call<T>(
        &self,
        operation: &'static str,
        fd: Option<i32>,
        call: impl FnOnce() -> std::io::Result<T>,
    ) -> Result<T> {
        #[cfg(feature = "gate-fake")]
        let ticket = self.gate.as_ref().map(|g| g.begin(operation, fd));
        #[cfg(not(feature = "gate-fake"))]
        let _ = (operation, fd);
        #[cfg(feature = "gate-fake")]
        if ticket.as_ref().is_some_and(|t| t.1 == gate::Action::Fail) {
            self.gate
                .as_ref()
                .unwrap()
                .end(ticket.unwrap().0, false, false);
            return Err(JournalError::io());
        }
        #[cfg(feature = "gate-fake")]
        if operation == "mkdir"
            && let Some(probe) = &self.gate
        {
            probe.before_mkdir()?;
        }
        let result = call().map_err(|_| JournalError::io());
        #[cfg(feature = "gate-fake")]
        if let Some((index, _)) = ticket {
            self.gate.as_ref().unwrap().end(index, true, result.is_ok());
        }
        result
    }
    fn close(&self, file: File, operation: &'static str) -> Result<()> {
        let fd = file.as_raw_fd();
        // std File owns this descriptor exactly once. Drop has no observable
        // close return; a gate failure here is a simulated reporting failure
        // AFTER real RAII close, never a claimed observation of OS EIO.
        #[cfg(feature = "gate-fake")]
        let ticket = self.gate.as_ref().map(|g| g.begin(operation, Some(fd)));
        #[cfg(not(feature = "gate-fake"))]
        let _ = (operation, fd);
        drop(file);
        #[cfg(feature = "gate-fake")]
        if let Some((index, action)) = ticket {
            self.gate
                .as_ref()
                .unwrap()
                .end(index, true, action != gate::Action::Fail);
            if action == gate::Action::Fail {
                return Err(JournalError::io());
            }
        }
        Ok(())
    }
    fn write(&self, file: &mut File, bytes: &[u8]) -> Result<usize> {
        #[cfg(feature = "gate-fake")]
        let action = self.gate.as_ref().map(|g| g.action("write"));
        #[cfg(feature = "gate-fake")]
        if action == Some(gate::Action::Zero) {
            let probe = self.gate.as_ref().unwrap();
            let (index, _) = probe.begin("write", Some(file.as_raw_fd()));
            probe.end(index, false, true);
            return Ok(0);
        }
        #[cfg(feature = "gate-fake")]
        let bytes = if action == Some(gate::Action::Short) {
            &bytes[..bytes.len().min(7)]
        } else {
            bytes
        };
        self.call("write", Some(file.as_raw_fd()), || file.write(bytes))
    }
    fn read_back(&self, file: &File, size: usize, offset: u64) -> Result<Vec<u8>> {
        #[cfg(feature = "gate-fake")]
        let size = if self
            .gate
            .as_ref()
            .is_some_and(|g| g.action("read_back") == gate::Action::Short)
        {
            size.min(7)
        } else {
            size
        };
        let mut bytes = vec![0; size];
        let count = self.call("read_back", Some(file.as_raw_fd()), || {
            file.read_at(&mut bytes, offset)
        })?;
        bytes.truncate(count);
        #[cfg(feature = "gate-fake")]
        if self
            .gate
            .as_ref()
            .is_some_and(|g| g.last_action() == gate::Action::Corrupt)
        {
            if bytes.is_empty() {
                bytes.push(0);
            } else {
                bytes[0] ^= 1;
            }
        }
        Ok(bytes)
    }
}

pub struct HostJournal {
    file: Option<File>,
    io: Io,
    records: Vec<Record>,
    effects: BTreeMap<JournalText, Vec<usize>>,
    runs: BTreeMap<JournalText, Vec<usize>>,
    poisoned: bool,
}
impl HostJournal {
    pub fn open(path: impl AsRef<Path>) -> Result<Self> {
        Self::open_io(path.as_ref(), Io::default())
    }
    fn open_io(path: &Path, io: Io) -> Result<Self> {
        let parent = path
            .parent()
            .filter(|p| !p.as_os_str().is_empty())
            .unwrap_or(Path::new("."));
        if !io.call("parent_exists", None, || parent.try_exists())? {
            io.call("mkdir", None, || {
                use std::os::unix::fs::DirBuilderExt;
                match fs::DirBuilder::new().mode(0o700).create(parent) {
                    Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => Ok(()),
                    result => result,
                }
            })?;
        }
        let metadata = io.call("parent_stat", None, || parent.metadata())?;
        if !metadata.is_dir() || metadata.permissions().mode() & 0o077 != 0 {
            return Err(JournalError::new(
                "JournalError",
                "journal_parent_permissions",
            ));
        }
        let file = io.call("open", None, || {
            OpenOptions::new()
                .read(true)
                .append(true)
                .create(true)
                .mode(0o600)
                .open(path)
        })?;
        let mut journal = Self {
            file: Some(file),
            io,
            records: Vec::new(),
            effects: BTreeMap::new(),
            runs: BTreeMap::new(),
            poisoned: false,
        };
        journal.initialize(parent)?;
        Ok(journal)
    }
    fn initialize(&mut self, parent: &Path) -> Result<()> {
        let file = self.file.as_mut().unwrap();
        let fd = Some(file.as_raw_fd());
        self.io.call("fchmod", fd, || {
            fchmod(&*file, Mode::from_bits_truncate(0o600)).map_err(Into::into)
        })?;
        // Preserve Locked specifically only for actual would-block. An injected
        // failure is an IO failure and does not claim a real competing owner.
        self.io
            .call("flock", fd, || {
                match flock(&*file, FlockOperation::NonBlockingLockExclusive) {
                    Ok(()) => Ok(false),
                    Err(rustix::io::Errno::WOULDBLOCK) => Ok(true),
                    Err(e) => Err(e.into()),
                }
            })
            .and_then(|blocked| {
                if blocked {
                    Err(JournalError::new("JournalLocked", "journal_locked"))
                } else {
                    Ok(())
                }
            })?;
        let created = self.io.call("fstat", fd, || file.metadata())?.len() == 0;
        self.io
            .call("seek_load", fd, || file.seek(SeekFrom::Start(0)))?;
        let mut raw = Vec::new();
        loop {
            let mut block = [0; 65536];
            let size = self.io.call("read", fd, || file.read(&mut block))?;
            if size == 0 {
                break;
            }
            raw.extend_from_slice(&block[..size]);
        }
        if !raw.is_empty() && !raw.ends_with(b"\n") {
            let cut = raw.iter().rposition(|b| *b == b'\n').map_or(0, |i| i + 1);
            self.io.call("ftruncate", fd, || file.set_len(cut as u64))?;
            self.io.call("tail_fsync", fd, || file.sync_all())?;
            raw.truncate(cut);
        }
        // bytes.splitlines(), NOT str.splitlines(): only CR/LF/CRLF delimiters.
        let mut start = 0;
        let mut cursor = 0;
        let mut loaded = Vec::new();
        while cursor < raw.len() {
            if matches!(raw[cursor], b'\r' | b'\n') {
                let line = &raw[start..cursor];
                if line
                    .iter()
                    .all(|b| matches!(*b, b' ' | b'\t' | b'\r' | b'\n' | 11 | 12))
                {
                    return Err(JournalError::corrupt());
                }
                loaded.push(validate(line, loaded.len() + 1)?);
                if raw[cursor] == b'\r' && raw.get(cursor + 1) == Some(&b'\n') {
                    cursor += 1;
                }
                start = cursor + 1;
            }
            cursor += 1;
        }
        if created {
            self.io.call("initial_fsync", fd, || file.sync_all())?;
            let directory = self.io.call("parent_open", None, || File::open(parent))?;
            let sync = self
                .io
                .call("parent_fsync", Some(directory.as_raw_fd()), || {
                    directory.sync_all()
                });
            let close = self.io.close(directory, "parent_close");
            sync.and(close)?;
        }
        for record in loaded {
            self.insert(record);
        }
        Ok(())
    }
    fn insert(&mut self, record: Record) {
        let index = self.records.len();
        self.effects
            .entry(record.effect.clone())
            .or_default()
            .push(index);
        if let Some(run) = &record.run {
            self.runs.entry(run.clone()).or_default().push(index);
        }
        self.records.push(record);
    }
    /// Production host writes have a closed outer payload. Values nested in
    /// request/result remain in the Python canonical domain, not compact J.
    pub fn append(
        &mut self,
        event: &str,
        effect: &str,
        digest: &str,
        payload: &PythonValue,
        run: Option<&str>,
        claim: Option<&PythonValue>,
    ) -> Result<Record> {
        self.append_inner(event, effect, digest, payload, run, claim, true)
    }
    #[allow(clippy::too_many_arguments)]
    fn append_inner(
        &mut self,
        event: &str,
        effect: &str,
        digest: &str,
        payload: &PythonValue,
        run: Option<&str>,
        claim: Option<&PythonValue>,
        host: bool,
    ) -> Result<Record> {
        if self.poisoned {
            return Err(JournalError::new("JournalError", "journal_poisoned"));
        }
        if self.file.is_none() {
            return Err(JournalError::new("JournalError", "journal_closed"));
        }
        let result = (|| {
            if !EVENT_TYPES.contains(&event) {
                return Err(JournalError::corrupt());
            }
            if effect.is_empty()
                || digest.len() != 64
                || !digest
                    .bytes()
                    .all(|c| c.is_ascii_digit() || (b'a'..=b'f').contains(&c))
                || payload.view().object_items().is_none()
            {
                return Err(JournalError::new("JournalError", "journal_arguments"));
            }
            // The legacy compatibility seam scans payload only, exactly as
            // Python append does. Production scans every value reaching disk.
            // Both scan before encoding; historical loading never scans.
            secret_scan(payload.view())?;
            if host {
                if let Some(claim) = claim {
                    secret_scan(claim.view())?;
                }
                for value in [Some(effect), run].into_iter().flatten() {
                    secret_text(value.chars().map(u32::from))?;
                }
                host_payload(event, payload.view())?;
            }
            let encode = |v: &PythonValue| {
                v.canonical_bytes()
                    .map_err(|_| JournalError::new("JournalError", "journal_encoding"))
            };
            let payload = encode(payload)?;
            let claim = match claim {
                Some(v) => encode(v)?,
                None => b"null".to_vec(),
            };
            let mut raw = format!("{{\"v\":1,\"seq\":{},\"event_type\":{},\"effect_id\":{},\"request_digest\":{},\"claim\":", self.records.len() + 1,
                serde_json::to_string(event).unwrap(), serde_json::to_string(effect).unwrap(), serde_json::to_string(digest).unwrap()).into_bytes();
            raw.extend_from_slice(&claim);
            raw.extend_from_slice(b",\"payload\":");
            raw.extend_from_slice(&payload);
            if let Some(run) = run {
                raw.extend_from_slice(
                    format!(",\"run_id\":{}", serde_json::to_string(run).unwrap()).as_bytes(),
                );
            }
            raw.push(b'}');
            let value = decode(&raw)?;
            let mut line = encode(&value)?;
            line.push(b'\n');
            let record = validate(&line[..line.len() - 1], self.records.len() + 1)?;
            let file = self.file.as_mut().unwrap();
            let fd = Some(file.as_raw_fd());
            let offset = self
                .io
                .call("seek_append", fd, || file.seek(SeekFrom::End(0)))?;
            let mut written = 0;
            while written < line.len() {
                let count = self.io.write(file, &line[written..])?;
                if count == 0 || count > line.len() - written {
                    return Err(JournalError::io());
                }
                written += count;
            }
            self.io.call("append_fsync", fd, || file.sync_all())?;
            if self.io.read_back(file, line.len(), offset)? != line {
                return Err(JournalError::corrupt());
            }
            self.insert(record.clone());
            Ok(record)
        })();
        if result.is_err() {
            self.poisoned = true;
        }
        result
    }
    pub fn poisoned(&self) -> bool {
        self.poisoned
    }
    pub fn sequence(&self) -> usize {
        self.records.len()
    }
    pub fn records(&self) -> Vec<Record> {
        self.records.clone()
    }
    pub fn records_for(&self, effect: &JournalText) -> Vec<Record> {
        self.effects
            .get(effect)
            .into_iter()
            .flatten()
            .map(|i| self.records[*i].clone())
            .collect()
    }
    pub fn records_for_run(&self, run: &JournalText) -> Vec<Record> {
        self.runs
            .get(run)
            .into_iter()
            .flatten()
            .map(|i| self.records[*i].clone())
            .collect()
    }
    pub fn has(&self, event: &str, effect: &JournalText) -> bool {
        self.effects
            .get(effect)
            .into_iter()
            .flatten()
            .any(|index| self.records[*index].event == event)
    }
    pub fn last(&self, event: &str, effect: &JournalText) -> Option<Record> {
        self.effects
            .get(effect)?
            .iter()
            .rev()
            .map(|i| &self.records[*i])
            .find(|r| r.event == event)
            .cloned()
    }
    fn recovery(&self, event: &str, exclude: &[&str]) -> Vec<JournalText> {
        let done: BTreeSet<_> = self
            .records
            .iter()
            .filter(|r| exclude.contains(&r.event))
            .map(|r| &r.effect)
            .collect();
        let mut seen = BTreeSet::new();
        self.records
            .iter()
            .filter(|r| r.event == event && !done.contains(&r.effect) && seen.insert(&r.effect))
            .map(|r| r.effect.clone())
            .collect()
    }
    pub fn prepared_without_dispatch(&self) -> Vec<JournalText> {
        self.recovery(
            "effect_prepared",
            &["dispatch_started", "settlement_committed"],
        )
    }
    pub fn pending_settlements(&self) -> Vec<JournalText> {
        self.recovery("dispatch_finished", &["settlement_committed"])
    }
    pub fn unfinished_dispatches(&self) -> Vec<JournalText> {
        self.recovery("dispatch_started", &["dispatch_finished"])
    }
    /// Bounded cleanup is permitted after poison. No business IO is attempted.
    /// Taking the File first ensures close/Drop can never close a reused fd.
    pub fn close(&mut self) -> Result<()> {
        if let Some(file) = self.file.take() {
            let unlock = self.io.call("unlock", Some(file.as_raw_fd()), || {
                flock(&file, FlockOperation::Unlock).map_err(Into::into)
            });
            let close = self.io.close(file, "close");
            if unlock.is_err() || close.is_err() {
                self.poisoned = true;
            }
            unlock.and(close)
        } else {
            Ok(())
        }
    }
}
impl Drop for HostJournal {
    fn drop(&mut self) {
        let _ = self.close();
    }
}

/// Gate-only injection: not compiled into live-http and never selected by an
/// environment variable. Actions wrap the actual production syscall paths.
#[cfg(feature = "gate-fake")]
pub mod gate {
    use super::*;
    use std::sync::{Arc, Mutex};
    #[derive(Clone, Copy, Debug, PartialEq, Eq)]
    pub enum Action {
        Normal,
        Fail,
        Short,
        Zero,
        Corrupt,
    }
    #[derive(Clone, Debug)]
    pub struct Observation {
        pub operation: &'static str,
        pub occurrence: usize,
        pub action: Action,
        pub fd: Option<i32>,
        /// Actual std/rustix operation invoked, never just the wrapper.
        /// For close this means File::drop, whose OS return is unobservable.
        pub performed: bool,
        pub injected: bool,
        pub return_observed: bool,
        pub success: bool,
    }
    #[derive(Clone)]
    pub struct Probe(Arc<Mutex<State>>);
    struct State {
        faults: Vec<(&'static str, usize, Action)>,
        trace: Vec<Observation>,
        last: Action,
        mkdir_hook: Option<Box<dyn FnOnce() -> std::io::Result<()> + Send>>,
    }
    impl Default for Probe {
        fn default() -> Self {
            Self::new()
        }
    }
    impl Probe {
        pub fn new() -> Self {
            Self(Arc::new(Mutex::new(State {
                faults: Vec::new(),
                trace: Vec::new(),
                last: Action::Normal,
                mkdir_hook: None,
            })))
        }
        pub fn inject(
            &self,
            operation: &'static str,
            occurrence: usize,
            action: Action,
        ) -> Result<()> {
            const OPERATIONS: &[&str] = &[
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
            ];
            let supported = match action {
                Action::Fail => OPERATIONS.contains(&operation),
                Action::Short => matches!(operation, "write" | "read_back"),
                Action::Zero => operation == "write",
                Action::Corrupt => operation == "read_back",
                Action::Normal => false,
            };
            if !supported || occurrence == 0 {
                return Err(JournalError::new(
                    "JournalError",
                    "journal_fault_configuration",
                ));
            }
            let mut state = self.0.lock().unwrap();
            if state
                .faults
                .iter()
                .any(|(op, n, _)| *op == operation && *n == occurrence)
            {
                return Err(JournalError::new(
                    "JournalError",
                    "journal_fault_configuration",
                ));
            }
            state.faults.push((operation, occurrence, action));
            Ok(())
        }
        /// Gate-only controlled interleaving, run after try_exists and before
        /// the actual mkdir syscall. Product open has no process callback.
        pub fn on_mkdir(&self, hook: impl FnOnce() -> std::io::Result<()> + Send + 'static) {
            self.0.lock().unwrap().mkdir_hook = Some(Box::new(hook));
        }
        pub(super) fn before_mkdir(&self) -> Result<()> {
            let hook = self.0.lock().unwrap().mkdir_hook.take();
            if let Some(hook) = hook {
                hook().map_err(|_| JournalError::io())?;
            }
            Ok(())
        }
        pub fn trace(&self) -> Vec<Observation> {
            self.0.lock().unwrap().trace.clone()
        }
        pub(super) fn action(&self, operation: &str) -> Action {
            let s = self.0.lock().unwrap();
            s.faults
                .iter()
                .find(|(op, occurrence, _)| {
                    *op == operation
                        && s.trace.iter().filter(|r| r.operation == operation).count() + 1
                            == *occurrence
                })
                .map_or(Action::Normal, |f| f.2)
        }
        pub(super) fn begin(&self, operation: &'static str, fd: Option<i32>) -> (usize, Action) {
            let action = self.action(operation);
            let mut s = self.0.lock().unwrap();
            let index = s.trace.len();
            s.last = action;
            let occurrence = s.trace.iter().filter(|r| r.operation == operation).count() + 1;
            s.trace.push(Observation {
                operation,
                occurrence,
                action,
                fd,
                performed: false,
                injected: action != Action::Normal,
                return_observed: false,
                success: false,
            });
            (index, action)
        }
        pub(super) fn end(&self, index: usize, performed: bool, success: bool) {
            let mut s = self.0.lock().unwrap();
            s.trace[index].performed = performed;
            s.trace[index].return_observed =
                performed && !matches!(s.trace[index].operation, "close" | "parent_close");
            s.trace[index].success = success;
        }
        pub(super) fn last_action(&self) -> Action {
            self.0.lock().unwrap().last
        }
    }
    pub fn open(path: &Path, probe: Probe) -> Result<HostJournal> {
        HostJournal::open_io(path, Io { gate: Some(probe) })
    }
    /// The bottom-level legacy six-event dictionary contract. It deliberately
    /// grants no product host command semantics or alternate writer route.
    #[allow(clippy::too_many_arguments)]
    pub fn append_compatible(
        journal: &mut HostJournal,
        event: &str,
        effect: &str,
        digest: &str,
        payload: &PythonValue,
        run: Option<&str>,
        claim: Option<&PythonValue>,
    ) -> Result<Record> {
        journal.append_inner(event, effect, digest, payload, run, claim, false)
    }
}
