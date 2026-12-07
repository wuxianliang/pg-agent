//! Exactly-one-effect/receipt helper and self-contained replay projection.
//! The commit callback is the sole write boundary (Lane C adapts it to SQL).
use crate::model::{
    canonical_json, closed_object, deserialize_closed, parse_duplicate_rejecting, sha256_hex,
    Error, PinSnapshot, AUTHORIZATION_BOUNDARY, W7_ENVELOPE_SCHEMA, W7_RECEIPT_SCHEMA,
    W7_REPLAY_SCHEMA,
};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

pub const OUTPUT_COMMITMENT_CONTRACT: &str = "v26-w7-output-commitment-v1";
pub const SPIKE_ONLY_FLAGS: [&str; 4] = [
    "spike_only_not_production",
    "host_mediated_invoke",
    "no_guest_host_imports",
    "no_inverse_ledger",
];

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct ArtifactIdentity {
    pub role: String,
    pub artifact_digest: String,
    pub fixture_id: String,
    pub identity_record_sha256: String,
    pub component_sha256: String,
    pub cwasm_sha256: Option<String>,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct StepEvidence {
    pub role: String,
    pub store_id: String,
    pub instance_id: String,
    pub input_hex: String,
    pub input_sha256: String,
    pub input_length: u64,
    pub output_hex: String,
    pub output_sha256: String,
    pub output_length: u64,
    pub raw_guest_outcome: String,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct BodyBInputOverride {
    pub request_field: String,
    pub input_hex: String,
    pub input_sha256: String,
    pub input_length: u64,
    pub a_output_sha256: String,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Envelope {
    pub schema_version: String,
    pub authorization_boundary: String,
    pub execution_id: String,
    pub attempt: u32,
    pub pin: PinSnapshot,
    pub chain_contract_digest: String,
    pub generation: Generation,
    pub artifacts: Vec<ArtifactIdentity>,
    #[serde(default)]
    pub body_b_input_override: Option<BodyBInputOverride>,
    pub steps: Vec<StepEvidence>,
    pub output_commitment_contract: String,
    pub output_sha256: String,
    pub outcome_hash: String,
    pub flags: Vec<String>,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Generation {
    pub pin_epoch: u64,
    pub attempt: u32,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Effect {
    pub effect_id: String,
    pub execution_id: String,
    pub attempt: u32,
    pub input_hash: String,
    pub outcome_hash: String,
    pub pin_id: String,
    pub state: String,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Receipt {
    pub schema_version: String,
    pub receipt_id: String,
    pub effect_id: String,
    pub execution_id: String,
    pub attempt: u32,
    pub status: String,
    pub envelope_sha256: String,
    pub output_commitment_contract: String,
    pub effect: Effect,
    pub flags: Vec<String>,
}

#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct ReplayProjection {
    pub receipt_id: String,
    pub effect_id: String,
    pub execution_id: String,
    pub attempt: u32,
    pub output_sha256: String,
    pub outcome_hash: String,
    pub pin_epoch: u64,
    pub replay_guest_calls: u32,
    pub effects_added: u32,
    pub receipts_added: u32,
    pub source: String,
}

#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct ReplayResult {
    pub schema_version: String,
    pub valid: bool,
    pub replay_projection: Option<ReplayProjection>,
    pub failures: Vec<ReplayFailure>,
}

#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct ReplayFailure {
    pub code: String,
    pub detail: String,
}

fn fail(code: &str, detail: impl Into<String>) -> ReplayFailure {
    ReplayFailure {
        code: code.into(),
        detail: detail.into(),
    }
}

/// The only supported commit operation. The callback must atomically persist
/// both rows or return an error; the in-memory authority changes only after it succeeds.
pub fn commit_effect_receipt<F>(
    ledger: &mut BTreeMap<String, (Effect, Receipt)>,
    envelope: &Envelope,
    mut atomic_write: F,
) -> Result<Receipt, Error>
where
    F: FnMut(&Effect, &Receipt) -> Result<(), Error>,
{
    validate_envelope_shape(envelope)
        .map_err(|e| Error::new("invalid_envelope", e).stage("effect_commit"))?;
    if ledger.contains_key(&envelope.execution_id) {
        return Err(Error::new(
            "duplicate_execution_id",
            "execution_id already has exactly one committed effect",
        )
        .stage("effect_commit"));
    }
    let envelope_bytes = canonical_json(envelope)
        .map_err(|e| Error::new("commitment_error", e).stage("output_commitment"))?;
    let envelope_sha256 = sha256_hex(&envelope_bytes);
    let effect_id = format!(
        "w7e-{}",
        sha256_hex(format!("{}\n{}", envelope.execution_id, envelope_sha256).as_bytes())
    );
    let receipt_id = format!(
        "w7r-{}",
        sha256_hex(format!("{}\n{}", effect_id, envelope_sha256).as_bytes())
    );
    let effect = Effect {
        effect_id: effect_id.clone(),
        execution_id: envelope.execution_id.clone(),
        attempt: envelope.attempt,
        input_hash: envelope.steps[0].input_sha256.clone(),
        outcome_hash: envelope.outcome_hash.clone(),
        pin_id: envelope.pin.pin_id.clone(),
        state: "committed".into(),
    };
    let receipt = Receipt {
        schema_version: W7_RECEIPT_SCHEMA.into(),
        receipt_id: receipt_id.clone(),
        effect_id,
        execution_id: envelope.execution_id.clone(),
        attempt: envelope.attempt,
        status: "committed".into(),
        envelope_sha256,
        output_commitment_contract: OUTPUT_COMMITMENT_CONTRACT.into(),
        effect: effect.clone(),
        flags: SPIKE_ONLY_FLAGS.iter().map(|s| s.to_string()).collect(),
    };
    atomic_write(&effect, &receipt)?;
    ledger.insert(envelope.execution_id.clone(), (effect, receipt.clone()));
    Ok(receipt)
}

pub fn validate_envelope_shape(e: &Envelope) -> Result<(), String> {
    if e.schema_version != W7_ENVELOPE_SCHEMA || e.authorization_boundary != AUTHORIZATION_BOUNDARY
    {
        return Err("envelope schema/boundary mismatch".into());
    }
    if e.flags != SPIKE_ONLY_FLAGS {
        return Err("envelope spike-only flags mismatch".into());
    }
    if e.attempt == 0
        || e.generation.attempt != e.attempt
        || e.generation.pin_epoch != e.pin.epoch
        || e.pin.epoch == 0
        || e.pin.status != "active"
    {
        return Err("generation/epoch/attempt mismatch".into());
    }
    if e.output_commitment_contract != OUTPUT_COMMITMENT_CONTRACT {
        return Err("unsupported output commitment contract".into());
    }
    if e.artifacts.len() != 2 || e.steps.len() != 2 {
        return Err("envelope must contain exactly A and B artifacts/steps".into());
    }
    if e.artifacts[0].role != "A"
        || e.artifacts[1].role != "B"
        || e.steps[0].role != "A"
        || e.steps[1].role != "B"
    {
        return Err("A/B ordering mismatch".into());
    }
    let artifact_set_digest = crate::pin::chain_artifact_set_digest(
        &e.artifacts[0].artifact_digest,
        &e.artifacts[1].artifact_digest,
    )
    .map_err(|e| e.to_string())?;
    if artifact_set_digest != e.pin.artifact_digest {
        return Err("pin does not bind the ordered A/B artifact set".into());
    }
    let contract_preimage = serde_json::json!({"schema_version":"v26-w7-chain-contract-v1","pin_id":e.pin.pin_id,
        "provider_fiber":e.pin.provider_fiber,"provider_episode":e.pin.provider_episode,"contract_digest":e.pin.contract_digest,
        "artifact_digest_a":e.artifacts[0].artifact_digest,"artifact_digest_b":e.artifacts[1].artifact_digest,
        "operation":"host_mediated_invoke","host_imports":false});
    let expected_contract = sha256_hex(&canonical_json(&contract_preimage).map_err(|e| e)?);
    if e.chain_contract_digest != expected_contract {
        return Err("chain contract commitment mismatch".into());
    }
    if e.artifacts[0].artifact_digest == e.artifacts[1].artifact_digest {
        return Err("A and B must be distinct language artifacts".into());
    }
    if e.steps[0].store_id == e.steps[1].store_id
        || e.steps[0].instance_id == e.steps[1].instance_id
    {
        return Err("store/instance reuse detected".into());
    }
    for step in &e.steps {
        if step.raw_guest_outcome != "ok" {
            return Err("only raw Ok steps can be committed".into());
        }
        let input = v26_integration_host::model::hex_decode_lower(&step.input_hex)
            .map_err(|_| "invalid step input hex")?;
        let output = v26_integration_host::model::hex_decode_lower(&step.output_hex)
            .map_err(|_| "invalid step output hex")?;
        if sha256_hex(&input) != step.input_sha256 || input.len() as u64 != step.input_length {
            return Err("step input commitment mismatch".into());
        }
        if sha256_hex(&output) != step.output_sha256 || output.len() as u64 != step.output_length {
            return Err("step output commitment mismatch".into());
        }
    }
    match &e.body_b_input_override {
        None => {
            if e.steps[0].output_hex != e.steps[1].input_hex {
                return Err("host-mediated invoke output A/input B mismatch".into());
            }
        }
        Some(override_evidence) => {
            if override_evidence.request_field != "body_b_input_override_hex" {
                return Err("unsupported B input override field".into());
            }
            let override_input =
                v26_integration_host::model::hex_decode_lower(&override_evidence.input_hex)
                    .map_err(|_| "invalid B input override hex")?;
            if override_evidence.input_hex != e.steps[1].input_hex
                || sha256_hex(&override_input) != override_evidence.input_sha256
                || override_input.len() as u64 != override_evidence.input_length
                || e.steps[1].input_sha256 != override_evidence.input_sha256
                || e.steps[1].input_length != override_evidence.input_length
            {
                return Err("B input override commitment mismatch".into());
            }
            if override_evidence.a_output_sha256 != e.steps[0].output_sha256 {
                return Err("B input override lost A raw output commitment".into());
            }
        }
    }
    if e.steps[1].output_sha256 != e.output_sha256 {
        return Err("chain output commitment mismatch".into());
    }
    let outcome_preimage = serde_json::json!({"schema_version":"v26-w7-outcome-v1","output_sha256":e.output_sha256,"steps":[&e.steps[0].output_sha256,&e.steps[1].output_sha256]});
    let outcome_hash = sha256_hex(&canonical_json(&outcome_preimage).map_err(|e| e)?);
    if outcome_hash != e.outcome_hash {
        return Err("outcome hash mismatch".into());
    }
    Ok(())
}

/// Self-contained replay: its only inputs are the two committed values below.
/// No clock, registry, current pin, filesystem, guest runtime or ledger lookup.
pub fn validate_replay(receipt: &Receipt, envelope: &Envelope) -> ReplayResult {
    let mut failures = Vec::new();
    let envelope_bytes = match canonical_json(envelope) {
        Ok(b) => b,
        Err(e) => {
            return ReplayResult {
                schema_version: W7_REPLAY_SCHEMA.into(),
                valid: false,
                replay_projection: None,
                failures: vec![fail("canonicalization_error", e)],
            }
        }
    };
    if receipt.schema_version != W7_RECEIPT_SCHEMA || receipt.authorization_boundary_absent() {
        failures.push(fail("receipt_schema", "receipt schema mismatch"));
    }
    if receipt.status != "committed" || receipt.effect.state != "committed" {
        failures.push(fail(
            "receipt_not_committed",
            "receipt/effect must be committed",
        ));
    }
    if receipt.envelope_sha256 != sha256_hex(&envelope_bytes) {
        failures.push(fail(
            "envelope_commitment",
            "receipt envelope_sha256 mismatch",
        ));
    }
    if receipt.effect_id != receipt.effect.effect_id || receipt.effect_id.is_empty() {
        failures.push(fail("effect_binding", "receipt effect_id mismatch"));
    }
    if receipt.execution_id != envelope.execution_id
        || receipt.attempt != envelope.attempt
        || receipt.effect.execution_id != envelope.execution_id
        || receipt.effect.attempt != envelope.attempt
    {
        failures.push(fail("execution_binding", "execution identity mismatch"));
    }
    if receipt.effect.pin_id != envelope.pin.pin_id
        || receipt.effect.input_hash
            != envelope
                .steps
                .first()
                .map(|s| s.input_sha256.as_str())
                .unwrap_or("")
        || receipt.effect.outcome_hash != envelope.outcome_hash
    {
        failures.push(fail("effect_commitment", "effect commitments mismatch"));
    }
    if receipt.output_commitment_contract != OUTPUT_COMMITMENT_CONTRACT
        || receipt.flags != SPIKE_ONLY_FLAGS
    {
        failures.push(fail("receipt_contract", "receipt contract/flags mismatch"));
    }
    let expected_effect_id = format!(
        "w7e-{}",
        sha256_hex(format!("{}\n{}", envelope.execution_id, receipt.envelope_sha256).as_bytes())
    );
    let expected_receipt_id = format!(
        "w7r-{}",
        sha256_hex(format!("{}\n{}", expected_effect_id, receipt.envelope_sha256).as_bytes())
    );
    if receipt.effect_id != expected_effect_id || receipt.receipt_id != expected_receipt_id {
        failures.push(fail(
            "derived_identity",
            "receipt/effect IDs are not derived from committed envelope",
        ));
    }
    if let Err(e) = validate_envelope_shape(envelope) {
        failures.push(fail("envelope_integrity", e));
    }
    if !failures.is_empty() {
        return ReplayResult {
            schema_version: W7_REPLAY_SCHEMA.into(),
            valid: false,
            replay_projection: None,
            failures,
        };
    }
    ReplayResult {
        schema_version: W7_REPLAY_SCHEMA.into(),
        valid: true,
        failures: Vec::new(),
        replay_projection: Some(ReplayProjection {
            receipt_id: receipt.receipt_id.clone(),
            effect_id: receipt.effect_id.clone(),
            execution_id: envelope.execution_id.clone(),
            attempt: envelope.attempt,
            output_sha256: envelope.output_sha256.clone(),
            outcome_hash: envelope.outcome_hash.clone(),
            pin_epoch: envelope.pin.epoch,
            replay_guest_calls: 0,
            effects_added: 0,
            receipts_added: 0,
            source: "committed_receipt_and_envelope_only".into(),
        }),
    }
}

impl Receipt {
    fn authorization_boundary_absent(&self) -> bool {
        self.schema_version != W7_RECEIPT_SCHEMA
    }
}

pub fn parse_replay_input(bytes: &[u8]) -> Result<(Receipt, Envelope), Error> {
    let value = parse_duplicate_rejecting(bytes)?;
    let root = closed_object(&value, &["schema_version", "receipt", "envelope"], "$")?;
    if root
        .get("schema_version")
        .and_then(serde_json::Value::as_str)
        != Some(W7_REPLAY_SCHEMA)
    {
        return Err(Error::new(
            "invalid_schema_version",
            "$.schema_version mismatch",
        ));
    }
    let receipt = deserialize_closed(
        root.get("receipt")
            .ok_or_else(|| Error::new("missing_required_field", "$.receipt"))?,
        "$.receipt",
    )?;
    let envelope = deserialize_closed(
        root.get("envelope")
            .ok_or_else(|| Error::new("missing_required_field", "$.envelope"))?,
        "$.envelope",
    )?;
    Ok((receipt, envelope))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn failed_atomic_write_leaves_no_effect_or_receipt() {
        let mut ledger = BTreeMap::new();
        let result = commit_effect_receipt(&mut ledger, &envelope(), |_, _| {
            Err(Error::new("sql_abort", "injected"))
        });
        assert!(result.is_err());
        assert!(ledger.is_empty());
    }
    #[test]
    fn replay_rejects_mutable_output() {
        let (r, mut e) = fixture();
        e.output_sha256 = "0".repeat(64);
        assert!(!validate_replay(&r, &e).valid);
    }
    #[test]
    fn replay_validates_fixed_empty_b_override_and_preserves_a_output() {
        let mut e = envelope();
        let a_output_sha256 = e.steps[0].output_sha256.clone();
        e.steps[1].input_hex = String::new();
        e.steps[1].input_sha256 = sha256_hex(b"");
        e.steps[1].input_length = 0;
        e.body_b_input_override = Some(BodyBInputOverride {
            request_field: "body_b_input_override_hex".into(),
            input_hex: String::new(),
            input_sha256: sha256_hex(b""),
            input_length: 0,
            a_output_sha256: a_output_sha256.clone(),
        });
        let mut ledger = BTreeMap::new();
        let receipt = commit_effect_receipt(&mut ledger, &e, |_, _| Ok(())).unwrap();
        let result = validate_replay(&receipt, &e);
        assert!(result.valid, "{:?}", result.failures);
        assert_eq!(e.steps[0].output_sha256, a_output_sha256);
        e.body_b_input_override.as_mut().unwrap().a_output_sha256 = "0".repeat(64);
        assert!(!validate_replay(&receipt, &e).valid);
    }
    #[test]
    fn replay_is_self_contained_and_adds_nothing() {
        let (r, e) = fixture();
        let result = validate_replay(&r, &e);
        assert!(result.valid, "{:?}", result.failures);
        assert_eq!(result.replay_projection.unwrap().effects_added, 0);
    }
    fn fixture() -> (Receipt, Envelope) {
        let mut ledger = BTreeMap::new();
        let envelope = envelope();
        let receipt = commit_effect_receipt(&mut ledger, &envelope, |_, _| Ok(())).unwrap();
        assert_eq!(ledger.len(), 1);
        assert!(commit_effect_receipt(&mut ledger, &envelope, |_, _| panic!(
            "duplicate must not write"
        ))
        .is_err());
        (receipt, envelope)
    }
    pub(super) fn envelope() -> Envelope {
        let input = b"in".to_vec();
        let a = b"mid".to_vec();
        let b = b"out".to_vec();
        let steps = vec![("A", &input, &a, "s1", "i1"), ("B", &a, &b, "s2", "i2")]
            .into_iter()
            .map(|(role, input, output, store, instance)| StepEvidence {
                role: role.into(),
                store_id: store.into(),
                instance_id: instance.into(),
                input_hex: v26_integration_host::model::hex_encode(input),
                input_sha256: sha256_hex(input),
                input_length: input.len() as u64,
                output_hex: v26_integration_host::model::hex_encode(output),
                output_sha256: sha256_hex(output),
                output_length: output.len() as u64,
                raw_guest_outcome: "ok".into(),
            })
            .collect();
        let output_sha256 = sha256_hex(&b);
        let outcome_hash = sha256_hex(&canonical_json(&serde_json::json!({"schema_version":"v26-w7-outcome-v1","output_sha256":output_sha256,"steps":[sha256_hex(&a),sha256_hex(&b)]})).unwrap());
        let pin = PinSnapshot {
            pin_id: "pin".into(),
            provider_fiber: "fiber".into(),
            provider_episode: "episode".into(),
            contract_digest: "c".repeat(64),
            artifact_digest: crate::pin::chain_artifact_set_digest(
                &"a".repeat(64),
                &"b".repeat(64),
            )
            .unwrap(),
            epoch: 1,
            status: "active".into(),
        };
        let chain_contract_digest = sha256_hex(&canonical_json(&serde_json::json!({"schema_version":"v26-w7-chain-contract-v1","pin_id":pin.pin_id,"provider_fiber":pin.provider_fiber,"provider_episode":pin.provider_episode,"contract_digest":pin.contract_digest,"artifact_digest_a":"a".repeat(64),"artifact_digest_b":"b".repeat(64),"operation":"host_mediated_invoke","host_imports":false})).unwrap());
        Envelope {
            schema_version: W7_ENVELOPE_SCHEMA.into(),
            authorization_boundary: AUTHORIZATION_BOUNDARY.into(),
            execution_id: "00000000-0000-0000-0000-000000000001".into(),
            attempt: 1,
            pin,
            chain_contract_digest,
            generation: Generation {
                pin_epoch: 1,
                attempt: 1,
            },
            artifacts: vec![artifact("A", "a"), artifact("B", "b")],
            body_b_input_override: None,
            steps,
            output_commitment_contract: OUTPUT_COMMITMENT_CONTRACT.into(),
            output_sha256,
            outcome_hash,
            flags: SPIKE_ONLY_FLAGS.iter().map(|s| s.to_string()).collect(),
        }
    }
    fn artifact(role: &str, ch: &str) -> ArtifactIdentity {
        ArtifactIdentity {
            role: role.into(),
            artifact_digest: ch.repeat(64),
            fixture_id: format!("{role}-fixture"),
            identity_record_sha256: "1".repeat(64),
            component_sha256: "2".repeat(64),
            cwasm_sha256: Some("3".repeat(64)),
        }
    }
}
