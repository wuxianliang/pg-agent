//! Local append-only JSONL fake evidence store.
//!
//! The store enforces the E1 evidence invariants that can be enforced locally:
//! initial `O_EXCL` creation, directory `0700`, file `0600`, append-only JSONL,
//! strict/canonical records, and fail-closed integrity checks. It stores only
//! the metadata fields exposed by `EvidenceRecord`; there is no API for
//! secrets, prompts, provider content, or authorization headers.

use crate::digest::sha256_hex;
use crate::ports::{EvidenceAppendReceipt, EvidenceError, EvidenceStore};
use crate::strict_json::{JsonValue, parse_bytes};
use crate::types::{EVIDENCE_SCHEMA_V2, EvidenceRecord};
use std::error::Error;
use std::fmt;
use std::fs::{self, File, OpenOptions};
use std::io::{Read, Write};
use std::path::{Path, PathBuf};

#[cfg(unix)]
use std::os::unix::fs::{OpenOptionsExt, PermissionsExt};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum EvidenceAppendInjection {
    CrashAfterWriteBeforeFsync,
    CrashAfterFsyncBeforeAck,
}

impl EvidenceAppendInjection {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::CrashAfterWriteBeforeFsync => "after_write_before_fsync",
            Self::CrashAfterFsyncBeforeAck => "after_fsync_before_ack",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum EvidenceAppendInjectionError {
    AlreadyArmed,
}

impl fmt::Display for EvidenceAppendInjectionError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(match self {
            Self::AlreadyArmed => "an evidence append crash injection is already armed",
        })
    }
}

impl Error for EvidenceAppendInjectionError {}

#[derive(Debug)]
pub struct FakeEvidenceStore {
    directory: PathBuf,
    file: PathBuf,
    deny_write: bool,
    partial_next_append: bool,
    unreadable: bool,
    armed_append_crash: Option<EvidenceAppendInjection>,
    consumed_append_crash: Option<EvidenceAppendInjection>,
    highest_observed_len: u64,
}

impl FakeEvidenceStore {
    /// Create a new evidence JSONL file with `O_EXCL`. The parent directory is
    /// created when absent and forced to `0700`; the evidence file is `0600`.
    pub fn create(directory: impl AsRef<Path>) -> Result<Self, EvidenceError> {
        let directory = directory.as_ref().to_path_buf();
        fs::create_dir_all(&directory).map_err(|_| EvidenceError::CreateFailed)?;
        #[cfg(unix)]
        fs::set_permissions(&directory, fs::Permissions::from_mode(0o700))
            .map_err(|_| EvidenceError::PermissionFailure)?;
        let file = directory.join("evidence.jsonl");
        let mut options = OpenOptions::new();
        options.write(true).create_new(true);
        #[cfg(unix)]
        options.mode(0o600);
        let created = options
            .open(&file)
            .map_err(|_| EvidenceError::CreateFailed)?;
        created
            .sync_all()
            .map_err(|_| EvidenceError::CreateFailed)?;
        let this = Self {
            directory,
            file,
            deny_write: false,
            partial_next_append: false,
            unreadable: false,
            armed_append_crash: None,
            consumed_append_crash: None,
            highest_observed_len: 0,
        };
        this.verify_permissions()?;
        Ok(this)
    }

    pub fn open_existing(directory: impl AsRef<Path>) -> Result<Self, EvidenceError> {
        let directory = directory.as_ref().to_path_buf();
        let file = directory.join("evidence.jsonl");
        if !file.is_file() {
            return Err(EvidenceError::ReadFailed);
        }
        let mut this = Self {
            directory,
            file,
            deny_write: false,
            partial_next_append: false,
            unreadable: false,
            armed_append_crash: None,
            consumed_append_crash: None,
            highest_observed_len: 0,
        };
        this.verify_permissions()?;
        let len = this
            .raw_bytes()
            .map(|bytes| bytes.len() as u64)
            .unwrap_or(0);
        this.highest_observed_len = len;
        Ok(this)
    }

    pub fn path(&self) -> &Path {
        &self.file
    }

    pub fn directory(&self) -> &Path {
        &self.directory
    }

    pub fn deny_next_writes(&mut self, deny: bool) {
        self.deny_write = deny;
    }

    pub fn corrupt_next_append_partial(&mut self) {
        self.partial_next_append = true;
    }

    pub fn set_unreadable(&mut self, unreadable: bool) {
        self.unreadable = unreadable;
    }

    pub fn inject_next_append_crash(
        &mut self,
        point: EvidenceAppendInjection,
    ) -> Result<(), EvidenceAppendInjectionError> {
        if self.armed_append_crash.is_some() {
            return Err(EvidenceAppendInjectionError::AlreadyArmed);
        }
        self.armed_append_crash = Some(point);
        self.consumed_append_crash = None;
        Ok(())
    }

    pub fn pending_append_crash(&self) -> Option<EvidenceAppendInjection> {
        self.armed_append_crash
    }

    pub fn last_append_stage_trace(&self) -> Option<EvidenceAppendInjection> {
        self.consumed_append_crash
    }

    fn consume_append_crash(&mut self, point: EvidenceAppendInjection) -> bool {
        if self.armed_append_crash == Some(point) {
            self.armed_append_crash = None;
            self.consumed_append_crash = Some(point);
            true
        } else {
            false
        }
    }

    fn verify_permissions(&self) -> Result<(), EvidenceError> {
        #[cfg(unix)]
        {
            let directory_mode = fs::metadata(&self.directory)
                .map_err(|_| EvidenceError::PermissionFailure)?
                .permissions()
                .mode()
                & 0o777;
            let file_mode = fs::metadata(&self.file)
                .map_err(|_| EvidenceError::PermissionFailure)?
                .permissions()
                .mode()
                & 0o777;
            if directory_mode != 0o700 || file_mode != 0o600 {
                return Err(EvidenceError::PermissionFailure);
            }
        }
        Ok(())
    }

    fn raw_bytes(&self) -> Result<Vec<u8>, EvidenceError> {
        if self.unreadable {
            return Err(EvidenceError::ReadFailed);
        }
        let mut file = File::open(&self.file).map_err(|_| EvidenceError::ReadFailed)?;
        let mut bytes = Vec::new();
        file.read_to_end(&mut bytes)
            .map_err(|_| EvidenceError::ReadFailed)?;
        Ok(bytes)
    }

    fn append_raw(&mut self, bytes: &[u8]) -> Result<u64, EvidenceError> {
        if self.deny_write {
            return Err(EvidenceError::AppendFailed);
        }
        let offset = fs::metadata(&self.file)
            .map_err(|_| EvidenceError::AppendFailed)?
            .len();
        let mut file = OpenOptions::new()
            .append(true)
            .open(&self.file)
            .map_err(|_| EvidenceError::AppendFailed)?;
        file.write_all(bytes)
            .map_err(|_| EvidenceError::AppendFailed)?;
        self.highest_observed_len = self
            .highest_observed_len
            .max(offset.saturating_add(bytes.len() as u64));
        if self.consume_append_crash(EvidenceAppendInjection::CrashAfterWriteBeforeFsync) {
            return Err(EvidenceError::AppendFailed);
        }
        file.sync_all().map_err(|_| EvidenceError::AppendFailed)?;
        if self.consume_append_crash(EvidenceAppendInjection::CrashAfterFsyncBeforeAck) {
            return Err(EvidenceError::AppendFailed);
        }
        Ok(offset)
    }

    fn append_record(
        &mut self,
        record: &EvidenceRecord,
    ) -> Result<EvidenceAppendReceipt, EvidenceError> {
        self.verify_permissions()?;
        let canonical = record.canonical_bytes();
        let mut line = canonical.clone();
        line.push(b'\n');
        if self.partial_next_append {
            self.partial_next_append = false;
            let partial_len = (line.len() / 2).max(1);
            self.append_raw(&line[..partial_len])?;
            self.highest_observed_len = self.highest_observed_len.max(
                fs::metadata(&self.file)
                    .map_err(|_| EvidenceError::AppendFailed)?
                    .len(),
            );
            return Err(EvidenceError::PartialAppend);
        }
        let offset = self.append_raw(&line)?;
        self.highest_observed_len = self.highest_observed_len.max(offset + line.len() as u64);
        Ok(EvidenceAppendReceipt {
            offset,
            len: line.len() as u64,
            sha256: sha256_hex(&line),
        })
    }
}

impl EvidenceStore for FakeEvidenceStore {
    fn append(&mut self, record: &EvidenceRecord) -> Result<EvidenceAppendReceipt, EvidenceError> {
        self.consumed_append_crash = None;
        let result = self.append_record(record);
        if result.is_err() {
            self.armed_append_crash = None;
        }
        result
    }

    fn read_all(&self) -> Result<Vec<EvidenceRecord>, EvidenceError> {
        self.verify_integrity()?;
        let bytes = self.raw_bytes()?;
        if bytes.is_empty() {
            return Ok(Vec::new());
        }
        let mut output = Vec::new();
        for line in bytes.split(|byte| *byte == b'\n') {
            if line.is_empty() {
                continue;
            }
            let value = parse_bytes(line).map_err(|_| EvidenceError::MalformedRecord)?;
            output.push(evidence_from_json(&value)?);
        }
        Ok(output)
    }

    fn verify_integrity(&self) -> Result<(), EvidenceError> {
        self.verify_permissions()?;
        let bytes = self.raw_bytes()?;
        if (bytes.len() as u64) < self.highest_observed_len {
            return Err(EvidenceError::AppendOnlyViolation);
        }
        if bytes.is_empty() {
            return Ok(());
        }
        if !bytes.ends_with(b"\n") {
            return Err(EvidenceError::PartialAppend);
        }
        for line in bytes.split(|byte| *byte == b'\n') {
            if line.is_empty() {
                continue;
            }
            let value = parse_bytes(line).map_err(|_| EvidenceError::MalformedRecord)?;
            let object = match &value {
                JsonValue::Object(object) => object,
                _ => return Err(EvidenceError::MalformedRecord),
            };
            if object.get("schema_version")
                != Some(&JsonValue::String(EVIDENCE_SCHEMA_V2.to_owned()))
            {
                return Err(EvidenceError::MalformedRecord);
            }
            let record = evidence_from_json(&value)?;
            if record.canonical_bytes() != line {
                return Err(EvidenceError::MalformedRecord);
            }
        }
        Ok(())
    }
}

fn object_get<'a>(value: &'a JsonValue, key: &str) -> Result<&'a JsonValue, EvidenceError> {
    match value {
        JsonValue::Object(object) => object.get(key).ok_or(EvidenceError::MalformedRecord),
        _ => Err(EvidenceError::MalformedRecord),
    }
}

fn json_string(value: &JsonValue, key: &str) -> Result<String, EvidenceError> {
    match object_get(value, key)? {
        JsonValue::String(inner) => Ok(inner.clone()),
        _ => Err(EvidenceError::MalformedRecord),
    }
}

fn json_optional_string(value: &JsonValue, key: &str) -> Result<Option<String>, EvidenceError> {
    match object_get(value, key)? {
        JsonValue::Null => Ok(None),
        JsonValue::String(inner) => Ok(Some(inner.clone())),
        _ => Err(EvidenceError::MalformedRecord),
    }
}

fn json_u64(value: &JsonValue, key: &str) -> Result<u64, EvidenceError> {
    match object_get(value, key)? {
        JsonValue::Integer(inner) if inner.as_i64() >= 0 => Ok(inner.as_i64() as u64),
        _ => Err(EvidenceError::MalformedRecord),
    }
}

fn json_bool(value: &JsonValue, key: &str) -> Result<bool, EvidenceError> {
    match object_get(value, key)? {
        JsonValue::Bool(inner) => Ok(*inner),
        _ => Err(EvidenceError::MalformedRecord),
    }
}

fn json_optional_bool(value: &JsonValue, key: &str) -> Result<Option<bool>, EvidenceError> {
    match object_get(value, key)? {
        JsonValue::Null => Ok(None),
        JsonValue::Bool(inner) => Ok(Some(*inner)),
        _ => Err(EvidenceError::MalformedRecord),
    }
}

fn evidence_from_json(value: &JsonValue) -> Result<EvidenceRecord, EvidenceError> {
    let JsonValue::Object(object) = value else {
        return Err(EvidenceError::MalformedRecord);
    };
    const EXPECTED_KEYS: &[&str] = &[
        "artifact_digest",
        "attempt",
        "boundary_id",
        "cleanup_status",
        "current_fence",
        "execution_id",
        "exit_code",
        "idempotency_key",
        "ledger_time_interval",
        "manual_debt",
        "monotonic_ms",
        "observation",
        "original_fence",
        "residual_debt",
        "response_digest",
        "runtime_digest",
        "schema_version",
        "stderr_truncated",
        "signal",
        "ticket_digest",
        "timed_out",
        "wire_sha256",
    ];
    if object.len() != EXPECTED_KEYS.len()
        || !EXPECTED_KEYS.iter().all(|key| object.contains_key(*key))
    {
        return Err(EvidenceError::MalformedRecord);
    }
    let interval = object_get(value, "ledger_time_interval")?;
    if let JsonValue::Object(interval_object) = interval {
        if interval_object.len() != 2
            || !interval_object.contains_key("lower_bound_ms")
            || !interval_object.contains_key("upper_bound_ms")
        {
            return Err(EvidenceError::MalformedRecord);
        }
    } else {
        return Err(EvidenceError::MalformedRecord);
    }
    let lower = match object_get(interval, "lower_bound_ms")? {
        JsonValue::Null => None,
        JsonValue::Integer(inner) if inner.as_i64() >= 0 => Some(inner.as_i64() as u64),
        _ => return Err(EvidenceError::MalformedRecord),
    };
    let upper = json_u64(interval, "upper_bound_ms")?;
    let exit_code = match object_get(value, "exit_code")? {
        JsonValue::Null => None,
        JsonValue::Integer(inner) => Some(inner.as_i64()),
        _ => return Err(EvidenceError::MalformedRecord),
    };
    Ok(EvidenceRecord {
        execution_id: json_string(value, "execution_id")?,
        attempt: u32::try_from(json_u64(value, "attempt")?)
            .map_err(|_| EvidenceError::MalformedRecord)?,
        idempotency_key: json_string(value, "idempotency_key")?,
        original_fence: json_string(value, "original_fence")?,
        current_fence: json_string(value, "current_fence")?,
        ticket_digest: json_string(value, "ticket_digest")?,
        boundary_id: json_string(value, "boundary_id")?,
        observation: json_string(value, "observation")?,
        response_digest: json_optional_string(value, "response_digest")?,
        wire_sha256: json_string(value, "wire_sha256")?,
        monotonic_ms: json_u64(value, "monotonic_ms")?,
        ledger_time_lower_bound_ms: lower,
        ledger_time_upper_bound_ms: upper,
        exit_code,
        signal: json_optional_string(value, "signal")?,
        timed_out: json_optional_bool(value, "timed_out")?,
        stderr_truncated: json_optional_bool(value, "stderr_truncated")?,
        cleanup_status: json_string(value, "cleanup_status")?,
        manual_debt: json_bool(value, "manual_debt")?,
        residual_debt: json_optional_string(value, "residual_debt")?,
        artifact_digest: json_string(value, "artifact_digest")?,
        runtime_digest: json_string(value, "runtime_digest")?,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::digest::{input_bytes_sha256_hex, sha256_hex};
    use crate::strict_json::{JsonObject, JsonValue};
    use crate::types::{ArtifactMode, ArtifactRef, ExecutionRecord, RetryPolicy};
    use std::time::{SystemTime, UNIX_EPOCH};

    fn temp_dir(name: &str) -> PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        std::env::temp_dir().join(format!(
            "v25-core-evidence-{name}-{}-{nanos}",
            std::process::id()
        ))
    }

    fn record_and_evidence() -> (ExecutionRecord, EvidenceRecord) {
        let digest = sha256_hex(b"x");
        let artifact = ArtifactRef::new(
            digest.clone(),
            ArtifactMode::Script,
            digest.clone(),
            "approval",
            digest,
        )
        .unwrap();
        let record = ExecutionRecord::new(
            "exec",
            1,
            "idem",
            "fence",
            "owner",
            artifact,
            input_bytes_sha256_hex(b"wire"),
            JsonValue::Object(JsonObject::new()),
            JsonValue::Object(JsonObject::new()),
            RetryPolicy::v1(),
        )
        .unwrap();
        let evidence = EvidenceRecord {
            execution_id: record.execution_id().to_owned(),
            attempt: 1,
            idempotency_key: record.idempotency_key().to_owned(),
            original_fence: record.original_fence().to_owned(),
            current_fence: record.original_fence().to_owned(),
            ticket_digest: record.ticket_digest_hex(),
            boundary_id: "boundary".to_owned(),
            observation: "responded_ok".to_owned(),
            response_digest: Some(sha256_hex(b"response")),
            wire_sha256: sha256_hex(b"wire"),
            monotonic_ms: 10,
            ledger_time_lower_bound_ms: Some(9),
            ledger_time_upper_bound_ms: 11,
            exit_code: Some(0),
            signal: None,
            timed_out: Some(false),
            stderr_truncated: Some(false),
            cleanup_status: "clean".to_owned(),
            manual_debt: false,
            residual_debt: None,
            artifact_digest: record.artifact_ref().artifact_digest().to_owned(),
            runtime_digest: record.artifact_ref().runtime_digest().to_owned(),
        };
        (record, evidence)
    }

    #[test]
    fn evidence_create_append_read_and_permissions_are_green() {
        let directory = temp_dir("green");
        let mut store = FakeEvidenceStore::create(&directory).unwrap();
        let (_record, evidence) = record_and_evidence();
        let receipt = store.append(&evidence).unwrap();
        assert_eq!(receipt.offset, 0);
        store.verify_integrity().unwrap();
        let read = store.read_all().unwrap();
        assert_eq!(read, vec![evidence]);
        #[cfg(unix)]
        {
            assert_eq!(
                fs::metadata(store.directory())
                    .unwrap()
                    .permissions()
                    .mode()
                    & 0o777,
                0o700
            );
            assert_eq!(
                fs::metadata(store.path()).unwrap().permissions().mode() & 0o777,
                0o600
            );
        }
        let _ = fs::remove_dir_all(directory);
    }

    #[test]
    fn evidence_initial_create_is_exclusive() {
        let directory = temp_dir("exclusive");
        let _store = FakeEvidenceStore::create(&directory).unwrap();
        assert_eq!(
            FakeEvidenceStore::create(&directory).unwrap_err(),
            EvidenceError::CreateFailed
        );
        let _ = fs::remove_dir_all(directory);
    }

    #[test]
    fn evidence_denied_write_does_not_append() {
        let directory = temp_dir("deny");
        let mut store = FakeEvidenceStore::create(&directory).unwrap();
        store.deny_next_writes(true);
        let (_record, evidence) = record_and_evidence();
        assert_eq!(store.append(&evidence), Err(EvidenceError::AppendFailed));
        assert_eq!(store.raw_bytes().unwrap().len(), 0);
        let _ = fs::remove_dir_all(directory);
    }

    #[test]
    fn evidence_partial_append_is_fail_closed() {
        let directory = temp_dir("partial");
        let mut store = FakeEvidenceStore::create(&directory).unwrap();
        store.corrupt_next_append_partial();
        let (_record, evidence) = record_and_evidence();
        assert_eq!(store.append(&evidence), Err(EvidenceError::PartialAppend));
        assert_eq!(store.pending_append_crash(), None);
        assert_eq!(store.last_append_stage_trace(), None);
        assert_eq!(store.verify_integrity(), Err(EvidenceError::PartialAppend));
        assert_eq!(store.read_all(), Err(EvidenceError::PartialAppend));
        let _ = fs::remove_dir_all(directory);
    }

    #[test]
    fn evidence_unreadable_is_fail_closed() {
        let directory = temp_dir("unreadable");
        let mut store = FakeEvidenceStore::create(&directory).unwrap();
        store.set_unreadable(true);
        assert_eq!(store.verify_integrity(), Err(EvidenceError::ReadFailed));
        assert_eq!(store.read_all(), Err(EvidenceError::ReadFailed));
        let _ = fs::remove_dir_all(directory);
    }

    #[test]
    fn evidence_unknown_key_or_noncanonical_line_is_fail_closed() {
        let dir = temp_dir("strict-roundtrip");
        let mut store = FakeEvidenceStore::create(&dir).unwrap();
        let (_record, evidence) = record_and_evidence();
        store.append(&evidence).unwrap();
        let line = String::from_utf8(evidence.canonical_bytes()).unwrap();
        let with_extra = line.replace(
            "\"schema_version\":\"v25-evidence-record-v2\"",
            "\"schema_version\":\"v25-evidence-record-v2\",\"unexpected\":null",
        );
        std::fs::write(store.path(), format!("{with_extra}\n")).unwrap();
        assert_eq!(
            store.verify_integrity(),
            Err(EvidenceError::MalformedRecord)
        );

        let dir2 = temp_dir("noncanonical-roundtrip");
        let store2 = FakeEvidenceStore::create(&dir2).unwrap();
        let pretty = format!("{}\n", line.replace("\"attempt\":1", "\"attempt\": 1"));
        std::fs::write(store2.path(), pretty).unwrap();
        assert_eq!(
            store2.verify_integrity(),
            Err(EvidenceError::MalformedRecord)
        );

        let dir3 = temp_dir("v1-rejected");
        let store3 = FakeEvidenceStore::create(&dir3).unwrap();
        let v1_line = line.replace(
            "\"schema_version\":\"v25-evidence-record-v2\"",
            "\"schema_version\":\"v25-evidence-record-v1\"",
        );
        std::fs::write(store3.path(), format!("{v1_line}\n")).unwrap();
        assert_eq!(
            store3.verify_integrity(),
            Err(EvidenceError::MalformedRecord)
        );

        let dir4 = temp_dir("missing-manual-debt");
        let store4 = FakeEvidenceStore::create(&dir4).unwrap();
        let missing_manual_debt = line.replace("\"manual_debt\":false,", "");
        std::fs::write(store4.path(), format!("{missing_manual_debt}\n")).unwrap();
        assert_eq!(
            store4.verify_integrity(),
            Err(EvidenceError::MalformedRecord)
        );
        let _ = std::fs::remove_dir_all(dir);
        let _ = std::fs::remove_dir_all(dir2);
        let _ = std::fs::remove_dir_all(dir3);
        let _ = std::fs::remove_dir_all(dir4);
    }

    #[test]
    fn evidence_v2_nullable_metadata_and_manual_debt_roundtrip() {
        let directory = temp_dir("v2-null-metadata");
        let mut store = FakeEvidenceStore::create(&directory).unwrap();
        let (_record, mut evidence) = record_and_evidence();
        evidence.exit_code = None;
        evidence.timed_out = None;
        evidence.stderr_truncated = None;
        evidence.manual_debt = true;
        evidence.residual_debt = Some("executor_metadata_unknown:exit_code".to_owned());
        store.append(&evidence).unwrap();
        assert_eq!(store.read_all().unwrap(), vec![evidence.clone()]);
        let text = String::from_utf8(evidence.canonical_bytes()).unwrap();
        assert!(text.contains("\"manual_debt\":true"));
        assert!(text.contains("\"timed_out\":null"));
        assert!(text.contains("\"stderr_truncated\":null"));
        assert!(text.contains("\"schema_version\":\"v25-evidence-record-v2\""));
        let _ = fs::remove_dir_all(directory);
    }

    #[test]
    fn evidence_after_write_injection_consumes_at_real_stage() {
        let directory = temp_dir("inject-after-write");
        let mut store = FakeEvidenceStore::create(&directory).unwrap();
        let (_record, evidence) = record_and_evidence();
        store
            .inject_next_append_crash(EvidenceAppendInjection::CrashAfterWriteBeforeFsync)
            .unwrap();
        assert_eq!(
            store.pending_append_crash(),
            Some(EvidenceAppendInjection::CrashAfterWriteBeforeFsync)
        );
        assert_eq!(store.append(&evidence), Err(EvidenceError::AppendFailed));
        assert_eq!(store.pending_append_crash(), None);
        assert_eq!(
            store.last_append_stage_trace(),
            Some(EvidenceAppendInjection::CrashAfterWriteBeforeFsync)
        );
        let expected_len = evidence.canonical_bytes().len() + 1;
        assert_eq!(store.raw_bytes().unwrap().len(), expected_len);
        let _ = fs::remove_dir_all(directory);
    }

    #[test]
    fn evidence_after_fsync_injection_consumes_before_ack() {
        let directory = temp_dir("inject-after-fsync");
        let mut store = FakeEvidenceStore::create(&directory).unwrap();
        let (_record, evidence) = record_and_evidence();
        store
            .inject_next_append_crash(EvidenceAppendInjection::CrashAfterFsyncBeforeAck)
            .unwrap();
        assert_eq!(store.append(&evidence), Err(EvidenceError::AppendFailed));
        assert_eq!(store.pending_append_crash(), None);
        assert_eq!(
            store.last_append_stage_trace(),
            Some(EvidenceAppendInjection::CrashAfterFsyncBeforeAck)
        );
        assert_eq!(store.read_all().unwrap(), vec![evidence]);
        let _ = fs::remove_dir_all(directory);
    }

    #[test]
    fn evidence_injection_not_consumed_or_migrated_when_append_never_reaches_stage() {
        let directory = temp_dir("inject-not-reached");
        let mut store = FakeEvidenceStore::create(&directory).unwrap();
        let (_record, evidence) = record_and_evidence();
        store
            .inject_next_append_crash(EvidenceAppendInjection::CrashAfterFsyncBeforeAck)
            .unwrap();
        store.deny_next_writes(true);
        assert_eq!(store.append(&evidence), Err(EvidenceError::AppendFailed));
        assert_eq!(store.pending_append_crash(), None);
        assert_eq!(store.last_append_stage_trace(), None);
        assert_eq!(store.raw_bytes().unwrap().len(), 0);

        store.deny_next_writes(false);
        store.append(&evidence).unwrap();
        assert_eq!(store.pending_append_crash(), None);
        assert_eq!(store.last_append_stage_trace(), None);
        let _ = fs::remove_dir_all(directory);
    }

    #[test]
    fn evidence_stage_trace_is_preserved_after_fault_but_scoped_to_next_append() {
        let directory = temp_dir("trace-per-append");
        let mut store = FakeEvidenceStore::create(&directory).unwrap();
        let (_record, evidence) = record_and_evidence();
        store
            .inject_next_append_crash(EvidenceAppendInjection::CrashAfterFsyncBeforeAck)
            .unwrap();
        assert_eq!(store.append(&evidence), Err(EvidenceError::AppendFailed));
        assert_eq!(
            store.last_append_stage_trace(),
            Some(EvidenceAppendInjection::CrashAfterFsyncBeforeAck)
        );
        assert_eq!(store.read_all().unwrap(), vec![evidence.clone()]);
        assert_eq!(
            store.last_append_stage_trace(),
            Some(EvidenceAppendInjection::CrashAfterFsyncBeforeAck)
        );

        store.append(&evidence).unwrap();
        assert_eq!(store.last_append_stage_trace(), None);
        assert_eq!(store.pending_append_crash(), None);
        let _ = fs::remove_dir_all(directory);
    }

    #[test]
    fn evidence_injection_double_arm_is_fail_closed_and_success_does_not_fabricate_trace() {
        let directory = temp_dir("inject-double-arm");
        let mut store = FakeEvidenceStore::create(&directory).unwrap();
        let (_record, evidence) = record_and_evidence();
        store
            .inject_next_append_crash(EvidenceAppendInjection::CrashAfterWriteBeforeFsync)
            .unwrap();
        assert_eq!(
            store.inject_next_append_crash(EvidenceAppendInjection::CrashAfterFsyncBeforeAck),
            Err(EvidenceAppendInjectionError::AlreadyArmed)
        );
        assert_eq!(
            store.pending_append_crash(),
            Some(EvidenceAppendInjection::CrashAfterWriteBeforeFsync)
        );

        let clean_dir = temp_dir("normal-append-no-trace");
        let mut clean = FakeEvidenceStore::create(&clean_dir).unwrap();
        clean.append(&evidence).unwrap();
        assert_eq!(clean.last_append_stage_trace(), None);
        let _ = fs::remove_dir_all(directory);
        let _ = fs::remove_dir_all(clean_dir);
    }
}
