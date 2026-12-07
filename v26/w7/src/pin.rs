//! Execution-time pin authority checks. Replay deliberately does not call this module.
use crate::model::{ChainRequest, Error, PinSnapshot};

/// Compare a request pin with a host-supplied authority snapshot, never with the
/// request's own claim alone. Epoch zero, retired pins, and A/B digest mismatch fail closed.
pub fn validate_pin(request: &ChainRequest, authority: &PinSnapshot) -> Result<(), Error> {
    if request.pin != *authority {
        return Err(Error::new(
            "pin_identity_mismatch",
            "request pin differs from host authority snapshot",
        )
        .stage("pin_validation"));
    }
    if authority.epoch == 0 {
        return Err(
            Error::new("invalid_epoch", "pin epoch must be greater than zero")
                .stage("pin_validation"),
        );
    }
    if authority.status != "active" {
        return Err(
            Error::new("pin_not_active", "pin status must be active").stage("pin_validation")
        );
    }
    if authority.artifact_digest
        != chain_artifact_set_digest(&request.artifact_digest_a, &request.artifact_digest_b)?
    {
        return Err(Error::new(
            "pin_artifact_digest_mismatch",
            "pin artifact_digest does not bind the ordered A/B artifact set",
        )
        .stage("pin_validation"));
    }
    Ok(())
}

/// Adjudicated W7 ordered chain-set digest. Replay rederives this solely from
/// the two embedded artifact identities, never from a registry or current pin row.
pub fn chain_artifact_set_digest(a: &str, b: &str) -> Result<String, Error> {
    let preimage = serde_json::json!({"artifact_digests":[a,b],"schema_version":"v26-w7-chain-artifact-set-v1"});
    crate::model::canonical_json(&preimage)
        .map(|bytes| crate::model::sha256_hex(&bytes))
        .map_err(|e| Error::new("commitment_error", e).stage("pin_validation"))
}

/// Frozen chain contract identity includes both artifacts and the host-mediated
/// operation, not the guest input or generated runtime IDs.
pub fn chain_contract_digest(request: &ChainRequest) -> Result<String, Error> {
    let preimage = serde_json::json!({
        "schema_version": "v26-w7-chain-contract-v1",
        "pin_id": request.pin.pin_id,
        "provider_fiber": request.pin.provider_fiber,
        "provider_episode": request.pin.provider_episode,
        "contract_digest": request.pin.contract_digest,
        "artifact_digest_a": request.artifact_digest_a,
        "artifact_digest_b": request.artifact_digest_b,
        "operation": "host_mediated_invoke",
        "host_imports": false,
    });
    crate::model::canonical_json(&preimage)
        .map(|b| crate::model::sha256_hex(&b))
        .map_err(|e| Error::new("commitment_error", e).stage("output_commitment"))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn zero_epoch_fails_closed() {
        let mut r = request();
        r.pin.epoch = 0;
        assert_eq!(
            validate_pin(&r, &r.pin.clone()).unwrap_err().code,
            "invalid_epoch"
        );
    }
    #[test]
    fn cross_episode_fails_closed() {
        let r = request();
        let mut authority = r.pin.clone();
        authority.provider_episode = "other".into();
        assert_eq!(
            validate_pin(&r, &authority).unwrap_err().code,
            "pin_identity_mismatch"
        );
    }
    fn request() -> ChainRequest {
        ChainRequest {
            case_id: "c".into(),
            execution_id: "00000000-0000-0000-0000-000000000001".into(),
            attempt: 1,
            input_hex: "".into(),
            input: vec![],
            body_b_input_override: None,
            artifact_digest_a: "a".repeat(64),
            artifact_digest_b: "b".repeat(64),
            budget: budget(),
            pin: PinSnapshot {
                pin_id: "p".into(),
                provider_fiber: "f".into(),
                provider_episode: "e".into(),
                contract_digest: "c".repeat(64),
                artifact_digest: chain_artifact_set_digest(&"a".repeat(64), &"b".repeat(64))
                    .unwrap(),
                epoch: 1,
                status: "active".into(),
            },
            request_sha256: "d".repeat(64),
        }
    }
    fn budget() -> v26_integration_host::model::BudgetContext {
        v26_integration_host::model::BudgetContext {
            wall_clock_deadline: i64::MAX,
            fuel_limit: 1000,
            guest_memory_limit: 1000,
            table_limit: 100,
            host_sql_time_limit: 0,
            host_sql_row_limit: 0,
            host_sql_bytes_limit: 0,
            input_bytes_limit: 1000,
            output_bytes_limit: 1000,
            compile_time_limit: u64::MAX,
            instantiation_time_limit: 1000,
            serialization_bytes_limit: 100000,
            max_nesting_depth: 0,
        }
    }
}
