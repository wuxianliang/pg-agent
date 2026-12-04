-- v26 Z1b pgagent_wasm catalog contract, v2-draft.
-- Bare relational DDL only: no extension packaging, functions, triggers, or policy implementation.
-- Logical role registration only (no CREATE ROLE/GRANT here): pgagent_wasm_loader is the execute_step/loading administration role; pgagent_wasm_receipt_writer is the distinct host receipt INSERT role.
-- Shape authority: v26/contracts/schema/logical-schemas-v2.md.
-- v2 Z2 slice: step_receipt carries the closed receipt-only output commitment contract bundle column.

CREATE SCHEMA IF NOT EXISTS pgagent_wasm;

CREATE TABLE IF NOT EXISTS pgagent_wasm.artifact (
    artifact_digest text NOT NULL,
    source_digest text NOT NULL,
    source_blob bytea,
    source_ref text,
    descriptor jsonb NOT NULL,
    descriptor_digest text NOT NULL,
    status text NOT NULL,

    CONSTRAINT artifact_pkey PRIMARY KEY (artifact_digest),
    CONSTRAINT artifact_digest_is_sha256_hex
        CHECK (artifact_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT artifact_source_digest_is_sha256_hex
        CHECK (source_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT artifact_descriptor_digest_is_sha256_hex
        CHECK (descriptor_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT artifact_source_exactly_one
        CHECK ((source_blob IS NULL) <> (source_ref IS NULL)),
    CONSTRAINT artifact_source_blob_digest_match
        CHECK (source_blob IS NULL OR encode(sha256(source_blob), 'hex') = source_digest),
    CONSTRAINT artifact_source_ref_nonempty
        CHECK (source_ref IS NULL OR source_ref ~ '[^[:space:]]'),
    CONSTRAINT artifact_descriptor_is_object
        CHECK (jsonb_typeof(descriptor) = 'object'),
    CONSTRAINT artifact_status_nonempty
        CHECK (status ~ '[^[:space:]]'),
    CONSTRAINT artifact_digest_source_digest_unique
        UNIQUE (artifact_digest, source_digest)
);

CREATE TABLE IF NOT EXISTS pgagent_wasm.artifact_build (
    artifact_digest text NOT NULL,
    engine_fingerprint text NOT NULL,
    compiler_options_digest text NOT NULL,
    cwasm_digest text NOT NULL,
    cwasm_blob bytea,
    cwasm_ref text,
    build_status text NOT NULL,

    CONSTRAINT artifact_build_pkey
        PRIMARY KEY (artifact_digest, engine_fingerprint, compiler_options_digest),
    CONSTRAINT artifact_build_artifact_fk
        FOREIGN KEY (artifact_digest)
        REFERENCES pgagent_wasm.artifact (artifact_digest)
        ON UPDATE RESTRICT ON DELETE RESTRICT,
    CONSTRAINT artifact_build_digest_is_sha256_hex
        CHECK (artifact_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT artifact_build_engine_fingerprint_is_sha256_hex
        CHECK (engine_fingerprint ~ '^[0-9a-f]{64}$'),
    CONSTRAINT artifact_build_compiler_options_digest_is_sha256_hex
        CHECK (compiler_options_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT artifact_build_cwasm_digest_is_sha256_hex
        CHECK (cwasm_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT artifact_build_cwasm_exactly_one
        CHECK ((cwasm_blob IS NULL) <> (cwasm_ref IS NULL)),
    CONSTRAINT artifact_build_cwasm_blob_digest_match
        CHECK (cwasm_blob IS NULL OR encode(sha256(cwasm_blob), 'hex') = cwasm_digest),
    CONSTRAINT artifact_build_cwasm_ref_nonempty
        CHECK (cwasm_ref IS NULL OR cwasm_ref ~ '[^[:space:]]'),
    CONSTRAINT artifact_build_status_nonempty
        CHECK (build_status ~ '[^[:space:]]'),
    CONSTRAINT artifact_build_exact_cwasm_unique
        UNIQUE (artifact_digest, engine_fingerprint, compiler_options_digest, cwasm_digest)
);

CREATE TABLE IF NOT EXISTS pgagent_wasm.artifact_approval (
    approval_id uuid NOT NULL,
    artifact_digest text NOT NULL,
    approved_by text NOT NULL,
    approved_at timestamp with time zone NOT NULL,
    policy_version text NOT NULL,
    build_policy_digest text NOT NULL,
    approved_builder_identity text NOT NULL,

    CONSTRAINT artifact_approval_pkey PRIMARY KEY (approval_id),
    CONSTRAINT artifact_approval_artifact_fk
        FOREIGN KEY (artifact_digest)
        REFERENCES pgagent_wasm.artifact (artifact_digest)
        ON UPDATE RESTRICT ON DELETE RESTRICT,
    CONSTRAINT artifact_approval_digest_is_sha256_hex
        CHECK (artifact_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT artifact_approval_build_policy_digest_is_sha256_hex
        CHECK (build_policy_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT artifact_approval_approved_by_nonempty
        CHECK (approved_by ~ '[^[:space:]]'),
    CONSTRAINT artifact_approval_policy_version_nonempty
        CHECK (policy_version ~ '[^[:space:]]'),
    CONSTRAINT artifact_approval_builder_identity_nonempty
        CHECK (approved_builder_identity ~ '[^[:space:]]'),
    CONSTRAINT artifact_approval_artifact_unique
        UNIQUE (approval_id, artifact_digest),
    CONSTRAINT artifact_approval_builder_unique
        UNIQUE (approval_id, artifact_digest, approved_builder_identity)
);

CREATE TABLE IF NOT EXISTS pgagent_wasm.artifact_build_attestation (
    attestation_id uuid NOT NULL,
    artifact_digest text NOT NULL,
    engine_fingerprint text NOT NULL,
    compiler_options_digest text NOT NULL,
    cwasm_digest text NOT NULL,
    artifact_approval_id uuid NOT NULL,
    builder_identity text NOT NULL,
    created_at timestamp with time zone NOT NULL,

    CONSTRAINT artifact_build_attestation_pkey PRIMARY KEY (attestation_id),
    CONSTRAINT artifact_build_attestation_exact_build_fk
        FOREIGN KEY (artifact_digest, engine_fingerprint, compiler_options_digest, cwasm_digest)
        REFERENCES pgagent_wasm.artifact_build
            (artifact_digest, engine_fingerprint, compiler_options_digest, cwasm_digest)
        ON UPDATE RESTRICT ON DELETE RESTRICT,
    CONSTRAINT artifact_build_attestation_exact_approval_builder_fk
        FOREIGN KEY (artifact_approval_id, artifact_digest, builder_identity)
        REFERENCES pgagent_wasm.artifact_approval
            (approval_id, artifact_digest, approved_builder_identity)
        ON UPDATE RESTRICT ON DELETE RESTRICT,
    CONSTRAINT artifact_build_attestation_digest_is_sha256_hex
        CHECK (artifact_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT artifact_build_attestation_engine_fingerprint_is_sha256_hex
        CHECK (engine_fingerprint ~ '^[0-9a-f]{64}$'),
    CONSTRAINT artifact_build_attestation_compiler_options_digest_is_sha256_hex
        CHECK (compiler_options_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT artifact_build_attestation_cwasm_digest_is_sha256_hex
        CHECK (cwasm_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT artifact_build_attestation_builder_identity_nonempty
        CHECK (builder_identity ~ '[^[:space:]]'),
    CONSTRAINT artifact_build_attestation_receipt_chain_unique
        UNIQUE (
            attestation_id,
            artifact_digest,
            engine_fingerprint,
            compiler_options_digest,
            cwasm_digest,
            artifact_approval_id
        )
);

CREATE TABLE IF NOT EXISTS pgagent_wasm.step_receipt (
    artifact_digest text NOT NULL,
    source_digest text NOT NULL,
    cwasm_digest text NOT NULL,
    engine_fingerprint text NOT NULL,
    compiler_options_digest text NOT NULL,
    approval_id uuid NOT NULL,
    build_attestation_id uuid NOT NULL,
    abi_version text NOT NULL,
    execution_id uuid NOT NULL,
    attempt integer NOT NULL,
    input_hash text NOT NULL,
    output_hash text NOT NULL,
    output_commitment_contract text NOT NULL,
    fuel_consumed numeric(20,0) NOT NULL,
    budget_usage jsonb NOT NULL,

    CONSTRAINT step_receipt_pkey PRIMARY KEY (execution_id, attempt),
    CONSTRAINT step_receipt_exact_artifact_source_fk
        FOREIGN KEY (artifact_digest, source_digest)
        REFERENCES pgagent_wasm.artifact (artifact_digest, source_digest)
        ON UPDATE RESTRICT ON DELETE RESTRICT,
    CONSTRAINT step_receipt_exact_build_fk
        FOREIGN KEY (artifact_digest, engine_fingerprint, compiler_options_digest, cwasm_digest)
        REFERENCES pgagent_wasm.artifact_build
            (artifact_digest, engine_fingerprint, compiler_options_digest, cwasm_digest)
        ON UPDATE RESTRICT ON DELETE RESTRICT,
    CONSTRAINT step_receipt_exact_approval_fk
        FOREIGN KEY (approval_id, artifact_digest)
        REFERENCES pgagent_wasm.artifact_approval (approval_id, artifact_digest)
        ON UPDATE RESTRICT ON DELETE RESTRICT,
    CONSTRAINT step_receipt_exact_attestation_fk
        FOREIGN KEY (
            build_attestation_id,
            artifact_digest,
            engine_fingerprint,
            compiler_options_digest,
            cwasm_digest,
            approval_id
        )
        REFERENCES pgagent_wasm.artifact_build_attestation (
            attestation_id,
            artifact_digest,
            engine_fingerprint,
            compiler_options_digest,
            cwasm_digest,
            artifact_approval_id
        )
        ON UPDATE RESTRICT ON DELETE RESTRICT,
    CONSTRAINT step_receipt_artifact_digest_is_sha256_hex
        CHECK (artifact_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT step_receipt_source_digest_is_sha256_hex
        CHECK (source_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT step_receipt_cwasm_digest_is_sha256_hex
        CHECK (cwasm_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT step_receipt_engine_fingerprint_is_sha256_hex
        CHECK (engine_fingerprint ~ '^[0-9a-f]{64}$'),
    CONSTRAINT step_receipt_compiler_options_digest_is_sha256_hex
        CHECK (compiler_options_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT step_receipt_abi_version_nonempty
        CHECK (abi_version ~ '[^[:space:]]'),
    CONSTRAINT step_receipt_attempt_positive
        CHECK (attempt >= 1),
    CONSTRAINT step_receipt_input_hash_is_sha256_hex
        CHECK (input_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT step_receipt_output_hash_is_sha256_hex
        CHECK (output_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT step_receipt_output_commitment_contract_closed_enum
        CHECK (output_commitment_contract = 'pgagent-output-commitment-cbor-v1'),
    CONSTRAINT step_receipt_fuel_consumed_uint64
        CHECK (
            fuel_consumed >= 0
            AND fuel_consumed <= 18446744073709551615
            AND fuel_consumed = floor(fuel_consumed)
        ),
    CONSTRAINT step_receipt_budget_usage_size_cap
        CHECK (octet_length(budget_usage::text) <= 1024),
    CONSTRAINT step_receipt_budget_usage_is_object
        CHECK (jsonb_typeof(budget_usage) = 'object')
);

CREATE TABLE IF NOT EXISTS pgagent_wasm.step_receipt_query_log (
    execution_id uuid NOT NULL,
    attempt integer NOT NULL,
    query_seq integer NOT NULL,
    query_handle_digest text NOT NULL,
    params_hash text NOT NULL,
    result_hash text NOT NULL,
    row_count bigint NOT NULL,
    bytes bigint NOT NULL,
    snapshot_evidence_digest text NOT NULL,

    CONSTRAINT step_receipt_query_log_pkey
        PRIMARY KEY (execution_id, attempt, query_seq),
    CONSTRAINT step_receipt_query_log_receipt_fk
        FOREIGN KEY (execution_id, attempt)
        REFERENCES pgagent_wasm.step_receipt (execution_id, attempt)
        ON UPDATE RESTRICT ON DELETE RESTRICT,
    CONSTRAINT step_receipt_query_log_seq_cap
        CHECK (query_seq >= 0 AND query_seq < 256),
    CONSTRAINT step_receipt_query_log_handle_digest_is_sha256_hex
        CHECK (query_handle_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT step_receipt_query_log_params_hash_is_sha256_hex
        CHECK (params_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT step_receipt_query_log_result_hash_is_sha256_hex
        CHECK (result_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT step_receipt_query_log_snapshot_digest_is_sha256_hex
        CHECK (snapshot_evidence_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT step_receipt_query_log_row_count_nonnegative
        CHECK (row_count >= 0),
    CONSTRAINT step_receipt_query_log_bytes_nonnegative
        CHECK (bytes >= 0)
);

COMMENT ON TABLE pgagent_wasm.artifact IS
    'Z1b v2-draft logical artifact identity; artifact_digest commits only to source/descriptor facts, not engine-specific build bindings.';
COMMENT ON TABLE pgagent_wasm.artifact_build IS
    'Z1b v2-draft build binding for an artifact under one engine fingerprint and compiler-options digest.';
COMMENT ON TABLE pgagent_wasm.artifact_approval IS
    'Z1b v2-draft approval chain root; approved_builder_identity is the conservative single-builder binding used by this draft.';
COMMENT ON TABLE pgagent_wasm.artifact_build_attestation IS
    'Z1b v2-draft attestation binding exact cwasm/build coordinates to an approval and builder identity.';
COMMENT ON TABLE pgagent_wasm.step_receipt IS
    'Z1b v2-draft receipt fact written by the host-controlled composition layer in the caller transaction.';
COMMENT ON COLUMN pgagent_wasm.step_receipt.output_commitment_contract IS
    'Z1b v2-draft receipt-only audit metadata: closed bundle id selecting the immutable output commitment profile/schema/hash rules; not cryptographic proof by itself.';
COMMENT ON TABLE pgagent_wasm.step_receipt_query_log IS
    'Z1b v2-draft bounded child rows for per-query replay evidence; at most 256 rows per receipt by query_seq constraint.';
