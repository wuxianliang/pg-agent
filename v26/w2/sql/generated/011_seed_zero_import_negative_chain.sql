-- v26 W2 Lane A generated catalog seed: complete trust chain with exact attestation.
-- Template schema: v26-w2-seed-chain-with-attestation-v1
-- Case: W2-ZI-01; artifact role: zero-import-host-import-negative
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
    '537e303e04c7b34771056a05fc0dfeb1c3a3dcb5432d6378d89e60ec691ac330',
    'a6cb543fd0ff6408d989177af4cb230d558f6e979a397b7b02209d5e04ac1da0',
    NULL,
    '@W2_REPO_ROOT@/v26/w2/fixtures/external/source-negative-host-import.component.wasm',
    '{"abi_version":"w2-pgagent-fiber-step-v1","artifact_role":"zero-import-host-import-negative","case_id":"W2-ZI-01","descriptor_schema":"v26-w2-spike-descriptor-v1","expected_runtime_result":"reject_at_abi_validate_zero_import_closed_world","fixture_note":"complete chain for host-import negative component; failure is ABI/zero-import, not chain integrity","probe_contract_sha256":"7f9a95264573ff067e9d96ba154d699b7f4d3511294bbf01a483c0407c507cf9","production_semantics":"missing; spike-local descriptor only, not a production closed schema","source_sha256":"a6cb543fd0ff6408d989177af4cb230d558f6e979a397b7b02209d5e04ac1da0","spike_local":true}'::jsonb,
    'adcce305ff6676bf5907ada12c220bc8283310b6df8ba8bef10517663da945de',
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
    '9f714654-f493-5e86-9641-8aab1a2001c4'::uuid,
    '537e303e04c7b34771056a05fc0dfeb1c3a3dcb5432d6378d89e60ec691ac330',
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
    '537e303e04c7b34771056a05fc0dfeb1c3a3dcb5432d6378d89e60ec691ac330',
    'f002258d1b3049e045f0bb4e991db5178e6135776ba723879011a26d87a10ffe',
    '1f1eb8de865d8989257ffb471e1935a5a673ab38c0f5e22468c5ba730808d752',
    'bbf6859f27a7112168c0a4b31f9017e088635957f33436bfa61e2a709d1a37d1',
    NULL,
    '@W2_REPO_ROOT@/v26/w2/fixtures/external/cwasm-negative-host-import.cwasm',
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
    'f201e48e-057b-57c3-99d4-a5935d2de06f'::uuid,
    '537e303e04c7b34771056a05fc0dfeb1c3a3dcb5432d6378d89e60ec691ac330',
    'f002258d1b3049e045f0bb4e991db5178e6135776ba723879011a26d87a10ffe',
    '1f1eb8de865d8989257ffb471e1935a5a673ab38c0f5e22468c5ba730808d752',
    'bbf6859f27a7112168c0a4b31f9017e088635957f33436bfa61e2a709d1a37d1',
    '9f714654-f493-5e86-9641-8aab1a2001c4'::uuid,
    'w2-spike-builder-lane-a-offline-v1',
    TIMESTAMP WITH TIME ZONE '2026-12-05 00:00:01+00'
);

COMMIT;
