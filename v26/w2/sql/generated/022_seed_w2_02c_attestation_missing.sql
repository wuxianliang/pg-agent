-- v26 W2 Lane A generated catalog seed: build/approval present, attestation intentionally absent.
-- Template schema: v26-w2-seed-chain-without-attestation-v1
-- Case: W2-02C; artifact role: runtime-negative-w2-02c-attestation-missing
-- This file is generated deterministically. Manual edits are not authoritative.
-- @W2_REPO_ROOT@ is intentionally left unresolved for the harness to substitute.

BEGIN;

INSERT INTO pgagent_wasm.artifact (
    artifact_digest,
    source_digest,
    source_blob,
    source_ref,
    descriptor,
    descriptor_digest,
    status
) VALUES (
    'b8a833c80280e6b55db7f750e5c239a139717b2cf81e0bf0fc9a381b28fa4b38',
    'aa460cb246576821a21dc3634f01600484494399d89ca71af20bd476d1badf34',
    NULL,
    '@W2_REPO_ROOT@/v26/w2/fixtures/external/source-positive-a.component.wasm',
    '{"abi_version":"w2-pgagent-fiber-step-v1","artifact_role":"runtime-negative-w2-02c-attestation-missing","case_id":"W2-02C","descriptor_schema":"v26-w2-spike-descriptor-v1","expected_runtime_result":"reject_at_attestation_verify_before_deserialize","fixture_note":"artifact approval and exact build exist; attestation row intentionally absent","probe_contract_sha256":"7f9a95264573ff067e9d96ba154d699b7f4d3511294bbf01a483c0407c507cf9","production_semantics":"missing; spike-local descriptor only, not a production closed schema","source_sha256":"aa460cb246576821a21dc3634f01600484494399d89ca71af20bd476d1badf34","spike_local":true}'::jsonb,
    'f9434a0b06142adc2cbe61b94c2601bdaa20c521bf53d2ce3e668f7210a47b11',
    'spike-active'
);

INSERT INTO pgagent_wasm.artifact_approval (
    approval_id,
    artifact_digest,
    approved_by,
    approved_at,
    policy_version,
    build_policy_digest,
    approved_builder_identity
) VALUES (
    '8d83c67b-41e1-52fe-b414-a0e1dcd03bcb'::uuid,
    'b8a833c80280e6b55db7f750e5c239a139717b2cf81e0bf0fc9a381b28fa4b38',
    'w2-spike-approver',
    TIMESTAMP WITH TIME ZONE '2026-12-05 00:00:00+00',
    'w2-spike-policy-v1',
    '218f3bce179678efb9dc92c5b26e39844e2c748cb6a988346402a75af58069cc',
    'w2-spike-builder-lane-a-offline-v1'
);

INSERT INTO pgagent_wasm.artifact_build (
    artifact_digest,
    engine_fingerprint,
    compiler_options_digest,
    cwasm_digest,
    cwasm_blob,
    cwasm_ref,
    build_status
) VALUES (
    'b8a833c80280e6b55db7f750e5c239a139717b2cf81e0bf0fc9a381b28fa4b38',
    'f002258d1b3049e045f0bb4e991db5178e6135776ba723879011a26d87a10ffe',
    '1f1eb8de865d8989257ffb471e1935a5a673ab38c0f5e22468c5ba730808d752',
    '5f5b583dc66f9f84d4e9c56ade2396e62de26d025f7954c2aa5b42c4e5e722d9',
    NULL,
    '@W2_REPO_ROOT@/v26/w2/fixtures/external/cwasm-positive-a.cwasm',
    'spike-built'
);

-- Intentionally no INSERT into pgagent_wasm.artifact_build_attestation.
-- W2-02C runtime variant must fail in attestation_verify, not at DDL write time.

COMMIT;
