//! Artifact and runtime identity verification for v25-process-invoke-v1.

use std::error::Error;
use std::fmt;
use std::fs;
use std::io::Read;
use std::path::Path;

use v25_core::digest::{domain_separated_sha256_hex, sha256_hex};
use v25_core::strict_json::{JsonObject, JsonValue};
use v25_core::types::{ArtifactMode, ArtifactRef};

use crate::descriptor::ProcessDescriptorV1;

pub const PROCESS_ARTIFACT_V1_DOMAIN: &[u8] = b"v25.process.artifact.v1\0";
pub const PROCESS_RUNTIME_V1_DOMAIN: &[u8] = b"v25.process.runtime.v1\0";
pub const RUNTIME_IDENTITY_SCHEMA_VERSION: &str = "v25-process-runtime-identity-v1";

#[derive(Debug)]
pub struct ArtifactError {
    message: String,
}

impl ArtifactError {
    pub fn new(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
        }
    }
}

impl fmt::Display for ArtifactError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(&self.message)
    }
}

impl Error for ArtifactError {}

fn error<T>(message: impl Into<String>) -> Result<T, ArtifactError> {
    Err(ArtifactError::new(message))
}

pub fn artifact_digest(bytes: &[u8]) -> String {
    domain_separated_sha256_hex(PROCESS_ARTIFACT_V1_DOMAIN, bytes)
}

#[derive(Debug)]
pub struct VerifiedArtifact {
    path: String,
    digest: String,
    len: u64,
    bytes: Vec<u8>,
}

impl VerifiedArtifact {
    pub fn path(&self) -> &str {
        &self.path
    }

    pub fn digest(&self) -> &str {
        &self.digest
    }

    pub fn len(&self) -> u64 {
        self.len
    }

    pub fn is_empty(&self) -> bool {
        self.len == 0
    }

    pub fn bytes(&self) -> &[u8] {
        &self.bytes
    }

    pub fn into_bytes(self) -> Vec<u8> {
        self.bytes
    }
}

pub fn verify_artifact(
    path: impl AsRef<Path>,
    expected_digest: &str,
) -> Result<VerifiedArtifact, ArtifactError> {
    let canonical = fs::canonicalize(path.as_ref()).map_err(|err| {
        ArtifactError::new(format!(
            "cannot canonicalize artifact {}: {err}",
            path.as_ref().display()
        ))
    })?;
    let mut file = fs::File::open(&canonical).map_err(|err| {
        ArtifactError::new(format!(
            "cannot open artifact {}: {err}",
            canonical.display()
        ))
    })?;
    let mut bytes = Vec::new();
    file.read_to_end(&mut bytes).map_err(|err| {
        ArtifactError::new(format!(
            "cannot read artifact {}: {err}",
            canonical.display()
        ))
    })?;
    let digest = artifact_digest(&bytes);
    if digest != expected_digest {
        return error("artifact digest mismatch");
    }
    Ok(VerifiedArtifact {
        path: canonical
            .to_str()
            .ok_or_else(|| ArtifactError::new("artifact canonical path is not UTF-8"))?
            .to_owned(),
        digest,
        len: bytes.len() as u64,
        bytes,
    })
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct RuntimeIdentity {
    artifact_mode: ArtifactMode,
    argv0: String,
    argv0_sha256: String,
    identity_bytes: Vec<u8>,
    runtime_digest: String,
}

impl RuntimeIdentity {
    pub fn artifact_mode(&self) -> ArtifactMode {
        self.artifact_mode
    }

    pub fn argv0(&self) -> &str {
        &self.argv0
    }

    pub fn argv0_sha256(&self) -> &str {
        &self.argv0_sha256
    }

    pub fn identity_bytes(&self) -> &[u8] {
        &self.identity_bytes
    }

    pub fn runtime_digest(&self) -> &str {
        &self.runtime_digest
    }

    pub fn canonical_value(&self) -> JsonValue {
        runtime_identity_value(self.artifact_mode, &self.argv0, &self.argv0_sha256)
    }
}

pub fn runtime_identity_value(
    artifact_mode: ArtifactMode,
    canonical_argv0: &str,
    argv0_sha256: &str,
) -> JsonValue {
    JsonValue::Object(JsonObject::from([
        (
            "artifact_mode".to_owned(),
            JsonValue::String(artifact_mode.as_str().to_owned()),
        ),
        (
            "argv0".to_owned(),
            JsonValue::String(canonical_argv0.to_owned()),
        ),
        (
            "argv0_sha256".to_owned(),
            JsonValue::String(argv0_sha256.to_owned()),
        ),
        (
            "schema_version".to_owned(),
            JsonValue::String(RUNTIME_IDENTITY_SCHEMA_VERSION.to_owned()),
        ),
    ]))
}

pub fn runtime_digest(identity_bytes: &[u8]) -> String {
    domain_separated_sha256_hex(PROCESS_RUNTIME_V1_DOMAIN, identity_bytes)
}

pub fn build_runtime_identity(
    argv0: impl AsRef<Path>,
    artifact_mode: ArtifactMode,
) -> Result<RuntimeIdentity, ArtifactError> {
    let canonical = fs::canonicalize(argv0.as_ref()).map_err(|err| {
        ArtifactError::new(format!(
            "cannot canonicalize runtime {}: {err}",
            argv0.as_ref().display()
        ))
    })?;
    let bytes = fs::read(&canonical).map_err(|err| {
        ArtifactError::new(format!(
            "cannot read runtime {}: {err}",
            canonical.display()
        ))
    })?;
    let argv0_text = canonical
        .to_str()
        .ok_or_else(|| ArtifactError::new("runtime canonical path is not UTF-8"))?
        .to_owned();
    let argv0_sha256 = sha256_hex(&bytes);
    let identity_bytes =
        runtime_identity_value(artifact_mode, &argv0_text, &argv0_sha256).canonical_bytes();
    let digest = runtime_digest(&identity_bytes);
    Ok(RuntimeIdentity {
        artifact_mode,
        argv0: argv0_text,
        argv0_sha256,
        identity_bytes,
        runtime_digest: digest,
    })
}

pub fn verify_runtime(
    argv0: impl AsRef<Path>,
    artifact_mode: ArtifactMode,
    expected_runtime_digest: &str,
) -> Result<RuntimeIdentity, ArtifactError> {
    let identity = build_runtime_identity(argv0, artifact_mode)?;
    if identity.runtime_digest() != expected_runtime_digest {
        return error("runtime digest mismatch");
    }
    Ok(identity)
}

pub fn verify_artifact_ref_binding(
    descriptor: &ProcessDescriptorV1,
    artifact_ref: &ArtifactRef,
) -> Result<(), ArtifactError> {
    if artifact_ref.artifact_mode() != descriptor.artifact_mode() {
        return error("artifact mode does not match descriptor");
    }
    if artifact_ref.approval_id() != descriptor.approval_id() {
        return error("approval id does not match descriptor");
    }
    if artifact_ref.descriptor_digest() != descriptor.descriptor_digest() {
        return error("descriptor digest does not match artifact ref");
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;
    use std::sync::atomic::{AtomicU64, Ordering};
    use std::time::{SystemTime, UNIX_EPOCH};

    static NEXT_TEMP: AtomicU64 = AtomicU64::new(0);

    fn tempdir() -> std::path::PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .expect("clock")
            .as_nanos();
        let path = std::env::temp_dir().join(format!(
            "v25-process-artifact-test-{}-{nanos}-{}",
            std::process::id(),
            NEXT_TEMP.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).expect("create tempdir");
        path
    }

    #[test]
    fn artifact_digest_is_domain_separated_and_tamper_sensitive() {
        let dir = tempdir();
        let artifact = dir.join("fixture.py");
        fs::write(&artifact, b"print('ok')\n").expect("write artifact");
        let bytes = fs::read(&artifact).expect("read artifact");
        let digest = artifact_digest(&bytes);
        assert_ne!(digest, sha256_hex(&bytes));
        verify_artifact(&artifact, &digest).expect("verify artifact");
        let mut tampered = bytes.clone();
        tampered[0] ^= 1;
        assert_ne!(digest, artifact_digest(&tampered));
        assert!(verify_artifact(&artifact, &artifact_digest(&tampered)).is_err());
        fs::remove_dir_all(dir).expect("cleanup tempdir");
    }

    #[test]
    fn verified_artifact_retains_exact_bytes_after_post_verify_modification() {
        let dir = tempdir();
        let artifact = dir.join("fixture.py");
        let original = b"print('verified')\n";
        fs::write(&artifact, original).expect("write artifact");
        let digest = artifact_digest(original);
        let verified = verify_artifact(&artifact, &digest).expect("verify artifact");
        fs::write(&artifact, b"print('replacement')\n").expect("modify artifact");
        assert_eq!(verified.bytes(), original);
        assert_eq!(verified.into_bytes(), original);
        fs::remove_dir_all(dir).expect("cleanup tempdir");
    }

    #[test]
    fn runtime_identity_contains_exact_closed_object_and_tamper_sensitive_digest() {
        let dir = tempdir();
        let runtime = dir.join("runtime");
        fs::write(&runtime, b"#!/bin/false\n").expect("write runtime");
        let identity = build_runtime_identity(&runtime, ArtifactMode::Script).expect("identity");
        let JsonValue::Object(object) = identity.canonical_value() else {
            panic!();
        };
        assert_eq!(object.len(), 4);
        assert!(object.contains_key("artifact_mode"));
        assert!(object.contains_key("argv0"));
        assert!(object.contains_key("argv0_sha256"));
        assert!(object.contains_key("schema_version"));
        verify_runtime(&runtime, ArtifactMode::Script, identity.runtime_digest())
            .expect("verify runtime");
        let mut file = fs::OpenOptions::new()
            .append(true)
            .open(&runtime)
            .expect("open runtime");
        file.write_all(b"x").expect("tamper runtime");
        assert!(verify_runtime(&runtime, ArtifactMode::Script, identity.runtime_digest()).is_err());
        fs::remove_dir_all(dir).expect("cleanup tempdir");
    }
}
