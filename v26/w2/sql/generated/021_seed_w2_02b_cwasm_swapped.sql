-- v26 W2 Lane A generated catalog seed: complete trust chain with exact attestation.
-- Template schema: v26-w2-seed-chain-with-attestation-v1
-- Case: W2-02B; artifact role: runtime-negative-w2-02b-cwasm-swapped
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
    '43315c7382970713058c3e9789092a0991381fa46ba53906d50734e32c42e894',
    'aa460cb246576821a21dc3634f01600484494399d89ca71af20bd476d1badf34',
    NULL,
    '@W2_REPO_ROOT@/v26/w2/fixtures/external/source-positive-a.component.wasm',
    '{"abi_version":"w2-pgagent-fiber-step-v1","artifact_role":"runtime-negative-w2-02b-cwasm-swapped","case_id":"W2-02B","descriptor_schema":"v26-w2-spike-descriptor-v1","expected_runtime_result":"reject_at_cwasm_bytes_verify_before_deserialize","fixture_note":"catalog declares positive cwasm A digest but external test-ref resolves to valid negative cwasm B","probe_contract_sha256":"7f9a95264573ff067e9d96ba154d699b7f4d3511294bbf01a483c0407c507cf9","production_semantics":"missing; spike-local descriptor only, not a production closed schema","source_sha256":"aa460cb246576821a21dc3634f01600484494399d89ca71af20bd476d1badf34","spike_local":true}'::jsonb,
    '0feb4dadcc042c98d0c1f14af5706d520cbe5d3c18da353fcaaec4b5e308b4b9',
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
    '6aa3ad0b-8368-5e9f-a22e-aef831399aa8'::uuid,
    '43315c7382970713058c3e9789092a0991381fa46ba53906d50734e32c42e894',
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
    '43315c7382970713058c3e9789092a0991381fa46ba53906d50734e32c42e894',
    'f002258d1b3049e045f0bb4e991db5178e6135776ba723879011a26d87a10ffe',
    '1f1eb8de865d8989257ffb471e1935a5a673ab38c0f5e22468c5ba730808d752',
    '5f5b583dc66f9f84d4e9c56ade2396e62de26d025f7954c2aa5b42c4e5e722d9',
    NULL,
    '@W2_REPO_ROOT@/v26/w2/fixtures/external/cwasm-positive-b-swapped.cwasm',
    'spike-built'
);

INSERT INTO pgagent_wasm.artifact_build_attestation (
    attestation_id,
    artifact_digest,
    engine_fingerprint,
    compiler_options_digest,
    cwasm_digest,
    artifact_approval_id,
    builder_identity,
    created_at
) VALUES (
    'e60b0664-9043-570c-be6d-a0d031d37c7d'::uuid,
    '43315c7382970713058c3e9789092a0991381fa46ba53906d50734e32c42e894',
    'f002258d1b3049e045f0bb4e991db5178e6135776ba723879011a26d87a10ffe',
    '1f1eb8de865d8989257ffb471e1935a5a673ab38c0f5e22468c5ba730808d752',
    '5f5b583dc66f9f84d4e9c56ade2396e62de26d025f7954c2aa5b42c4e5e722d9',
    '6aa3ad0b-8368-5e9f-a22e-aef831399aa8'::uuid,
    'w2-spike-builder-lane-a-offline-v1',
    TIMESTAMP WITH TIME ZONE '2026-12-05 00:00:01+00'
);

COMMIT;
