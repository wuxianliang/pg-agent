-- v26 W2 Lane A DDL-negative input for the W2-02C coordinate-mismatch variant.
-- Expected write-time rejection: composite FK constraint artifact_build_attestation_exact_build_fk.
-- Run as a standalone psql input script (normally with ON_ERROR_STOP=1), not inside an outer transaction.
-- The valid artifact/approval/build rows are transaction-local scaffolding and are rolled back.
-- Template schema: v26-w2-ddl-negative-w2-02c-v1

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
    'e4158cc9d2c711ff1897cecaca821caca503c81db4d88aae3a94017a8cd3e460',
    'aa460cb246576821a21dc3634f01600484494399d89ca71af20bd476d1badf34',
    NULL,
    '@W2_REPO_ROOT@/v26/w2/fixtures/external/source-positive-a.component.wasm',
    '{"abi_version":"w2-pgagent-fiber-step-v1","artifact_role":"ddl-negative-w2-02c-scaffold-artifact","case_id":"W2-02C-DDL","descriptor_schema":"v26-w2-spike-descriptor-v1","expected_runtime_result":"ddl_write_time_rejection_no_execute","fixture_note":"transaction-local exact-chain scaffold for coordinate-mismatched attestation FK rejection","probe_contract_sha256":"7f9a95264573ff067e9d96ba154d699b7f4d3511294bbf01a483c0407c507cf9","production_semantics":"missing; spike-local descriptor only, not a production closed schema","source_sha256":"aa460cb246576821a21dc3634f01600484494399d89ca71af20bd476d1badf34","spike_local":true}'::jsonb,
    '54205fa1c91085262c66d6b0fac74f1f2962ed6c58136a2a0fad12f163e789b9',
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
    'c83b2566-8e5f-5ba4-a7b3-7397424888da'::uuid,
    'e4158cc9d2c711ff1897cecaca821caca503c81db4d88aae3a94017a8cd3e460',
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
    'e4158cc9d2c711ff1897cecaca821caca503c81db4d88aae3a94017a8cd3e460',
    'f002258d1b3049e045f0bb4e991db5178e6135776ba723879011a26d87a10ffe',
    '1f1eb8de865d8989257ffb471e1935a5a673ab38c0f5e22468c5ba730808d752',
    '5f5b583dc66f9f84d4e9c56ade2396e62de26d025f7954c2aa5b42c4e5e722d9',
    NULL,
    '@W2_REPO_ROOT@/v26/w2/fixtures/external/cwasm-positive-a.cwasm',
    'spike-built'
);

-- The approval+builder coordinate is valid, but cwasm_digest is deliberately not the
-- scaffold build's cwasm digest.  The exact composite build FK must reject this row.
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
    '7d58bc52-7f6f-5906-962f-804048f52d31'::uuid,
    'e4158cc9d2c711ff1897cecaca821caca503c81db4d88aae3a94017a8cd3e460',
    'f002258d1b3049e045f0bb4e991db5178e6135776ba723879011a26d87a10ffe',
    '1f1eb8de865d8989257ffb471e1935a5a673ab38c0f5e22468c5ba730808d752',
    'bbf6859f27a7112168c0a4b31f9017e088635957f33436bfa61e2a709d1a37d1',
    'c83b2566-8e5f-5ba4-a7b3-7397424888da'::uuid,
    'w2-spike-builder-lane-a-offline-v1',
    TIMESTAMP WITH TIME ZONE '2026-12-05 00:00:01+00'
);

-- Reached only if the composite FK unexpectedly fails to fire.  In that case the
-- harness must still report the case as failed; this rollback merely prevents scaffold residue.
ROLLBACK;
