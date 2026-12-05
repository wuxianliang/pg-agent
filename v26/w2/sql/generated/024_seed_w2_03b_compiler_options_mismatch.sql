-- v26 W2 Lane A generated catalog seed: complete trust chain with exact attestation.
-- Template schema: v26-w2-seed-chain-with-attestation-v1
-- Case: W2-03B; artifact role: runtime-negative-w2-03b-compiler-options-mismatch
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
    'cbe15bc78a633ce3992b10b10b30c46af3dbc4a24cea718c4672dd6471c362d5',
    'aa460cb246576821a21dc3634f01600484494399d89ca71af20bd476d1badf34',
    NULL,
    '@W2_REPO_ROOT@/v26/w2/fixtures/external/source-positive-a.component.wasm',
    '{"abi_version":"w2-pgagent-fiber-step-v1","artifact_role":"runtime-negative-w2-03b-compiler-options-mismatch","case_id":"W2-03B","descriptor_schema":"v26-w2-spike-descriptor-v1","expected_runtime_result":"reject_at_build_coordinate_verify_before_deserialize","fixture_note":"only build coordinate is a well-formed but runtime-mismatched compiler-options digest","probe_contract_sha256":"7f9a95264573ff067e9d96ba154d699b7f4d3511294bbf01a483c0407c507cf9","production_semantics":"missing; spike-local descriptor only, not a production closed schema","source_sha256":"aa460cb246576821a21dc3634f01600484494399d89ca71af20bd476d1badf34","spike_local":true}'::jsonb,
    '773bd7da7c6635a45e80139d6b579db1c6bf8e356aac313cb26f493c8c2c5e64',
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
    '7a00b696-e746-53bf-990e-8cc2e2cd1e26'::uuid,
    'cbe15bc78a633ce3992b10b10b30c46af3dbc4a24cea718c4672dd6471c362d5',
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
    'cbe15bc78a633ce3992b10b10b30c46af3dbc4a24cea718c4672dd6471c362d5',
    'f002258d1b3049e045f0bb4e991db5178e6135776ba723879011a26d87a10ffe',
    '81a789644ba9b813de1ee2eaf3d2a671ab8ba4c3a33f42cc87df3986e7b33f50',
    '5f5b583dc66f9f84d4e9c56ade2396e62de26d025f7954c2aa5b42c4e5e722d9',
    NULL,
    '@W2_REPO_ROOT@/v26/w2/fixtures/external/cwasm-positive-a.cwasm',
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
    '441a7f7d-1011-533b-bc90-a58928a9f88f'::uuid,
    'cbe15bc78a633ce3992b10b10b30c46af3dbc4a24cea718c4672dd6471c362d5',
    'f002258d1b3049e045f0bb4e991db5178e6135776ba723879011a26d87a10ffe',
    '81a789644ba9b813de1ee2eaf3d2a671ab8ba4c3a33f42cc87df3986e7b33f50',
    '5f5b583dc66f9f84d4e9c56ade2396e62de26d025f7954c2aa5b42c4e5e722d9',
    '7a00b696-e746-53bf-990e-8cc2e2cd1e26'::uuid,
    'w2-spike-builder-lane-a-offline-v1',
    TIMESTAMP WITH TIME ZONE '2026-12-05 00:00:01+00'
);

COMMIT;
