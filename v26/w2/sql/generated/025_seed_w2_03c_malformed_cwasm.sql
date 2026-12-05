-- v26 W2 Lane A generated catalog seed: complete trust chain with exact attestation.
-- Template schema: v26-w2-seed-chain-with-attestation-v1
-- Case: W2-03C; artifact role: runtime-negative-w2-03c-malformed-cwasm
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
    '717f707127fbdb3b2103d8b84823750b3e0abbcaf531e22f47b496a64c90f6d9',
    'aa460cb246576821a21dc3634f01600484494399d89ca71af20bd476d1badf34',
    NULL,
    '@W2_REPO_ROOT@/v26/w2/fixtures/external/source-positive-a.component.wasm',
    '{"abi_version":"w2-pgagent-fiber-step-v1","artifact_role":"runtime-negative-w2-03c-malformed-cwasm","case_id":"W2-03C","descriptor_schema":"v26-w2-spike-descriptor-v1","expected_runtime_result":"reject_at_cwasm_deserialize_before_instantiate","fixture_note":"catalog digest matches external bytes, but bytes are deterministic malformed non-cwasm data","probe_contract_sha256":"7f9a95264573ff067e9d96ba154d699b7f4d3511294bbf01a483c0407c507cf9","production_semantics":"missing; spike-local descriptor only, not a production closed schema","source_sha256":"aa460cb246576821a21dc3634f01600484494399d89ca71af20bd476d1badf34","spike_local":true}'::jsonb,
    '8d5e40c3b987ff0b9e909ec96fbb8a79e40ef39efd979c89ef15cfae0afff20a',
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
    'e07b2a22-8770-5bae-918a-fd51945ba47d'::uuid,
    '717f707127fbdb3b2103d8b84823750b3e0abbcaf531e22f47b496a64c90f6d9',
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
    '717f707127fbdb3b2103d8b84823750b3e0abbcaf531e22f47b496a64c90f6d9',
    'f002258d1b3049e045f0bb4e991db5178e6135776ba723879011a26d87a10ffe',
    '1f1eb8de865d8989257ffb471e1935a5a673ab38c0f5e22468c5ba730808d752',
    'f56b8c6386c9d8c6eed91007d76a233c62cb6187c5a8ff288a4e00bdc5fe19d3',
    NULL,
    '@W2_REPO_ROOT@/v26/w2/fixtures/external/cwasm-malformed.cwasm',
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
    'e285a1b7-f4b5-50e9-b4cc-72ae344eb68a'::uuid,
    '717f707127fbdb3b2103d8b84823750b3e0abbcaf531e22f47b496a64c90f6d9',
    'f002258d1b3049e045f0bb4e991db5178e6135776ba723879011a26d87a10ffe',
    '1f1eb8de865d8989257ffb471e1935a5a673ab38c0f5e22468c5ba730808d752',
    'f56b8c6386c9d8c6eed91007d76a233c62cb6187c5a8ff288a4e00bdc5fe19d3',
    'e07b2a22-8770-5bae-918a-fd51945ba47d'::uuid,
    'w2-spike-builder-lane-a-offline-v1',
    TIMESTAMP WITH TIME ZONE '2026-12-05 00:00:01+00'
);

COMMIT;
