use crate::util::{canonical_sha256, hex_decode_32, is_sha256_hex, sha256_hex, uuid_v5_shape};
use serde::Deserialize;
use serde_json::Value;
use sha2::{Digest, Sha256};

#[derive(Clone, Debug, Deserialize)]
pub struct FrontendIdentity {
    pub lang: String,
    pub driver: String,
    pub driver_version: String,
    pub flags_sha256: String,
}

#[derive(Clone, Debug, Deserialize)]
pub struct IdentityRecord {
    pub fixture_id: String,
    pub artifact_role: String,
    pub frontend: FrontendIdentity,
    pub source_digest: Option<String>,
    pub descriptor_digest: String,
    pub artifact_digest: String,
    pub component_sha256: String,
    pub cwasm_digest: Option<String>,
    pub abi_version: String,
    pub profile: String,
    pub presentation_lane: String,
    pub source_lane: String,
    pub approval_id: String,
    pub attestation_id: String,
    pub expected_runtime_result: String,
}

#[derive(Clone, Debug)]
pub struct IdentityFailure {
    pub class: &'static str,
    pub detail: String,
}

fn fail(class: &'static str, detail: impl Into<String>) -> IdentityFailure {
    IdentityFailure {
        class,
        detail: detail.into(),
    }
}

pub fn select_identity(
    identities: &Value,
    fixture_id: &str,
) -> Result<IdentityRecord, IdentityFailure> {
    if identities.get("schema_version").and_then(Value::as_str) != Some("w6-identities-v1") {
        return Err(fail(
            "identity_schema_mismatch",
            "identities schema_version is not w6-identities-v1",
        ));
    }
    let records = identities
        .get("records")
        .and_then(Value::as_array)
        .ok_or_else(|| fail("identity_schema_mismatch", "identities records missing"))?;
    let mut matches = records
        .iter()
        .filter(|r| r.get("fixture_id").and_then(Value::as_str) == Some(fixture_id));
    let Some(record) = matches.next() else {
        return Err(fail(
            "identity_not_found",
            format!("fixture_id {fixture_id} is not approved"),
        ));
    };
    if matches.next().is_some() {
        return Err(fail(
            "identity_not_unique",
            format!("fixture_id {fixture_id} has duplicate records"),
        ));
    }
    serde_json::from_value(record.clone())
        .map_err(|e| fail("identity_record_malformed", e.to_string()))
}

fn sha256_field(name: &str, value: &str) -> Result<(), IdentityFailure> {
    if is_sha256_hex(value) {
        Ok(())
    } else {
        Err(fail(
            "identity_malformed_digest",
            format!("{name} is not lowercase sha256 hex"),
        ))
    }
}

pub fn derive_artifact_digest(
    source_digest: &str,
    descriptor_digest: &str,
    role_slug: &str,
) -> Result<String, String> {
    let source = hex_decode_32(source_digest)?;
    let descriptor = hex_decode_32(descriptor_digest)?;
    let mut hasher = Sha256::new();
    hasher.update(b"v26-w6-spike-artifact-digest-v1\0");
    hasher.update(source);
    hasher.update(b"\0");
    hasher.update(descriptor);
    hasher.update(b"\0");
    hasher.update(role_slug.as_bytes());
    Ok(crate::util::hex_encode(&hasher.finalize()))
}

/// Verifies the approved fixture coordinate. Per the wrong-language matrix
/// rule, source_lane/presentation_lane are recorded but never used as a
/// rejection input. `role_slug` in the registry preimage is interpreted as the
/// machine-enumerated `artifact_role` string.
pub fn verify_identity(
    record: &IdentityRecord,
    descriptor: &Value,
    component_bytes: &[u8],
    cwasm_bytes: Option<&[u8]>,
) -> Result<(), IdentityFailure> {
    for (name, value) in [
        ("descriptor_digest", &record.descriptor_digest),
        ("artifact_digest", &record.artifact_digest),
        ("component_sha256", &record.component_sha256),
        ("frontend.flags_sha256", &record.frontend.flags_sha256),
    ] {
        sha256_field(name, value)?;
    }
    if !uuid_v5_shape(&record.approval_id) || !uuid_v5_shape(&record.attestation_id) {
        return Err(fail(
            "identity_coordinate_mismatch",
            "approval_id/attestation_id are not version-5 UUID coordinates",
        ));
    }
    let descriptor_digest = canonical_sha256(descriptor);
    if descriptor_digest != record.descriptor_digest {
        return Err(fail(
            "identity_digest_mismatch",
            format!(
                "descriptor digest actual={descriptor_digest} approved={}",
                record.descriptor_digest
            ),
        ));
    }
    let component_sha256 = sha256_hex(component_bytes);
    if component_sha256 != record.component_sha256 {
        return Err(fail(
            "identity_digest_mismatch",
            format!(
                "component sha256 actual={component_sha256} approved={}",
                record.component_sha256
            ),
        ));
    }
    let Some(source_digest) = record.source_digest.as_deref() else {
        return Err(fail(
            "identity_source_digest_unusable",
            "null source_digest has no approved artifact-digest derivation",
        ));
    };
    sha256_field("source_digest", source_digest)?;
    let artifact_digest = derive_artifact_digest(
        source_digest,
        &record.descriptor_digest,
        &record.artifact_role,
    )
    .map_err(|e| fail("identity_malformed_digest", e))?;
    if artifact_digest != record.artifact_digest {
        return Err(fail(
            "identity_digest_mismatch",
            format!(
                "artifact digest actual={artifact_digest} approved={}",
                record.artifact_digest
            ),
        ));
    }
    match (&record.cwasm_digest, cwasm_bytes) {
        (Some(expected), Some(actual)) => {
            let actual_digest = sha256_hex(actual);
            if &actual_digest != expected {
                return Err(fail(
                    "identity_digest_mismatch",
                    format!("cwasm digest actual={actual_digest} approved={expected}"),
                ));
            }
        }
        (Some(_), None) => {
            return Err(fail(
                "identity_digest_mismatch",
                "approved cwasm digest exists but no cwasm bytes were supplied",
            ))
        }
        (None, Some(_)) => {
            return Err(fail(
                "identity_digest_mismatch",
                "cwasm bytes supplied for an identity whose cwasm_digest is null",
            ))
        }
        (None, None) => {}
    }
    Ok(())
}

pub fn identity_json(record: &IdentityRecord) -> Value {
    serde_json::json!({
        "fixture_id": record.fixture_id,
        "artifact_role": record.artifact_role,
        "artifact_digest": record.artifact_digest,
        "component_sha256": record.component_sha256,
        "cwasm_digest": record.cwasm_digest,
        "descriptor_digest": record.descriptor_digest,
        "approval_id": record.approval_id,
        "attestation_id": record.attestation_id,
        "presentation_lane": record.presentation_lane,
        "source_lane": record.source_lane,
        "frontend": {
            "lang": record.frontend.lang,
            "driver": record.frontend.driver,
            "driver_version": record.frontend.driver_version,
            "flags_sha256": record.frontend.flags_sha256,
        }
    })
}
