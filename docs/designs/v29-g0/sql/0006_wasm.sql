-- V29 G0 contract reference SQL — candidate / not owner-approved.
-- NOT an executable G1 migration. Do not load this file as-is.
-- Migration: 0006_wasm
-- Required coverage: pgagent_wasm catalog/artifact/step/query log. Must not
-- contain external execution authority.
--
-- Marker rule: the real migration orchestrator must insert this migration's
-- v29_migrations.schema_migrations row in the same transaction as the DDL.

BEGIN;

CREATE SCHEMA pgagent_wasm AUTHORIZATION v29_wasm_extension_owner;

REVOKE ALL ON SCHEMA pgagent_wasm FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA pgagent_wasm TO v29_migration_admin;
GRANT USAGE ON SCHEMA pgagent_wasm TO
  v29_runtime,
  v29_loader_admin,
  v29_wasm_executor,
  v29_wasm_receipt_writer,
  v29_readonly;

CREATE TABLE pgagent_wasm.artifact (
  logical_artifact_id text NOT NULL,
  source_digest text NOT NULL,
  descriptor jsonb NOT NULL,
  descriptor_canonical_bytes bytea NOT NULL,
  descriptor_digest text NOT NULL,
  abi_version text NOT NULL,
  world_version text NOT NULL,
  language text NOT NULL,
  build_policy_digest text NOT NULL,
  source_cas_ref text,
  source_visibility text NOT NULL DEFAULT 'visible',
  retention_class text NOT NULL DEFAULT 'R2 immutable bytes',
  status text NOT NULL DEFAULT 'registered',
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT artifact_pkey PRIMARY KEY (logical_artifact_id),
  CONSTRAINT artifact_logical_id_sha256_hex CHECK (logical_artifact_id ~ '^[0-9a-f]{64}$'),
  CONSTRAINT artifact_source_digest_sha256_hex CHECK (source_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT artifact_descriptor_object CHECK (jsonb_typeof(descriptor) = 'object'),
  CONSTRAINT artifact_descriptor_bytes_nonempty CHECK (octet_length(descriptor_canonical_bytes) > 0),
  CONSTRAINT artifact_descriptor_digest_sha256_hex CHECK (descriptor_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT artifact_abi_version_nonempty CHECK (abi_version ~ '[^[:space:]]'),
  CONSTRAINT artifact_world_version_nonempty CHECK (world_version ~ '[^[:space:]]'),
  CONSTRAINT artifact_language_nonempty CHECK (language ~ '[^[:space:]]'),
  CONSTRAINT artifact_build_policy_digest_sha256_hex CHECK (build_policy_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT artifact_source_cas_ref_nonempty CHECK (source_cas_ref IS NULL OR source_cas_ref ~ '[^[:space:]]'),
  CONSTRAINT artifact_source_visibility_closed CHECK (source_visibility IN ('visible', 'missing', 'digest_mismatch', 'quarantined')),
  CONSTRAINT artifact_retention_class_r2 CHECK (retention_class = 'R2 immutable bytes'),
  CONSTRAINT artifact_status_closed CHECK (status IN ('registered', 'quarantined'))
);

ALTER TABLE pgagent_wasm.artifact OWNER TO v29_wasm_extension_owner;
COMMENT ON TABLE pgagent_wasm.artifact IS 'Logical wasm artifact identity. logical_artifact_id is the v29 domain-separated digest of canonical source/descriptor/ABI/world/language/build-policy facts; raw bytes remain in the content-addressed store, not in PostgreSQL.';
COMMENT ON COLUMN pgagent_wasm.artifact.descriptor_canonical_bytes IS 'Canonical descriptor bytes. jsonb is a convenience projection and is not the canonical byte representation.';

CREATE TABLE pgagent_wasm.artifact_build (
  build_id uuid NOT NULL,
  logical_artifact_id text NOT NULL,
  engine_fingerprint text NOT NULL,
  compiler_options_digest text NOT NULL,
  cwasm_digest text NOT NULL,
  cwasm_cas_ref text,
  cwasm_visibility text NOT NULL DEFAULT 'visible',
  build_status text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT artifact_build_pkey PRIMARY KEY (build_id),
  CONSTRAINT artifact_build_artifact_fk FOREIGN KEY (logical_artifact_id)
    REFERENCES pgagent_wasm.artifact (logical_artifact_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT artifact_build_exact_coordinate_unique UNIQUE (logical_artifact_id, engine_fingerprint, compiler_options_digest, cwasm_digest),
  CONSTRAINT artifact_build_receipt_coordinate_unique UNIQUE (build_id, logical_artifact_id, engine_fingerprint, compiler_options_digest, cwasm_digest),
  CONSTRAINT artifact_build_logical_id_sha256_hex CHECK (logical_artifact_id ~ '^[0-9a-f]{64}$'),
  CONSTRAINT artifact_build_engine_fingerprint_sha256_hex CHECK (engine_fingerprint ~ '^[0-9a-f]{64}$'),
  CONSTRAINT artifact_build_compiler_options_digest_sha256_hex CHECK (compiler_options_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT artifact_build_cwasm_digest_sha256_hex CHECK (cwasm_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT artifact_build_cwasm_ref_nonempty CHECK (cwasm_cas_ref IS NULL OR cwasm_cas_ref ~ '[^[:space:]]'),
  CONSTRAINT artifact_build_cwasm_visibility_closed CHECK (cwasm_visibility IN ('visible', 'missing', 'digest_mismatch', 'quarantined')),
  CONSTRAINT artifact_build_status_closed CHECK (build_status IN ('built', 'verified', 'quarantined'))
);

ALTER TABLE pgagent_wasm.artifact_build OWNER TO v29_wasm_extension_owner;
COMMENT ON TABLE pgagent_wasm.artifact_build IS 'Exact build coordinate binding logical artifact, engine fingerprint, compiler-options digest, and cwasm digest. cwasm bytes remain in the content-addressed store.';

CREATE TABLE pgagent_wasm.artifact_approval (
  approval_id uuid NOT NULL,
  logical_artifact_id text NOT NULL,
  approved_builder_identity text NOT NULL,
  approved_by text NOT NULL,
  approved_at timestamptz NOT NULL DEFAULT now(),
  policy_version text NOT NULL,
  build_policy_digest text NOT NULL,
  audit_ref text,
  CONSTRAINT artifact_approval_pkey PRIMARY KEY (approval_id),
  CONSTRAINT artifact_approval_artifact_fk FOREIGN KEY (logical_artifact_id)
    REFERENCES pgagent_wasm.artifact (logical_artifact_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT artifact_approval_artifact_unique UNIQUE (approval_id, logical_artifact_id),
  CONSTRAINT artifact_approval_builder_unique UNIQUE (approval_id, logical_artifact_id, approved_builder_identity),
  CONSTRAINT artifact_approval_logical_id_sha256_hex CHECK (logical_artifact_id ~ '^[0-9a-f]{64}$'),
  CONSTRAINT artifact_approval_builder_nonempty CHECK (approved_builder_identity ~ '[^[:space:]]'),
  CONSTRAINT artifact_approval_approved_by_nonempty CHECK (approved_by ~ '[^[:space:]]'),
  CONSTRAINT artifact_approval_policy_version_nonempty CHECK (policy_version ~ '[^[:space:]]'),
  CONSTRAINT artifact_approval_build_policy_digest_sha256_hex CHECK (build_policy_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT artifact_approval_audit_ref_nonempty CHECK (audit_ref IS NULL OR audit_ref ~ '[^[:space:]]')
);

ALTER TABLE pgagent_wasm.artifact_approval OWNER TO v29_wasm_extension_owner;
COMMENT ON TABLE pgagent_wasm.artifact_approval IS 'Approval binding logical artifact, approved builder identity, policy version, and build policy digest. Approval/callback registration audit is loader/admin privilege level.';

CREATE TABLE pgagent_wasm.artifact_build_attestation (
  attestation_id uuid NOT NULL,
  build_id uuid NOT NULL,
  logical_artifact_id text NOT NULL,
  engine_fingerprint text NOT NULL,
  compiler_options_digest text NOT NULL,
  cwasm_digest text NOT NULL,
  approval_id uuid NOT NULL,
  builder_identity text NOT NULL,
  build_evidence_digest text NOT NULL,
  build_evidence_ref text,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT artifact_build_attestation_pkey PRIMARY KEY (attestation_id),
  CONSTRAINT artifact_build_attestation_exact_build_fk FOREIGN KEY (build_id, logical_artifact_id, engine_fingerprint, compiler_options_digest, cwasm_digest)
    REFERENCES pgagent_wasm.artifact_build (build_id, logical_artifact_id, engine_fingerprint, compiler_options_digest, cwasm_digest)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT artifact_build_attestation_exact_approval_fk FOREIGN KEY (approval_id, logical_artifact_id, builder_identity)
    REFERENCES pgagent_wasm.artifact_approval (approval_id, logical_artifact_id, approved_builder_identity)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT artifact_build_attestation_receipt_chain_unique UNIQUE (attestation_id, build_id, approval_id),
  CONSTRAINT artifact_build_attestation_logical_id_sha256_hex CHECK (logical_artifact_id ~ '^[0-9a-f]{64}$'),
  CONSTRAINT artifact_build_attestation_engine_fingerprint_sha256_hex CHECK (engine_fingerprint ~ '^[0-9a-f]{64}$'),
  CONSTRAINT artifact_build_attestation_compiler_options_digest_sha256_hex CHECK (compiler_options_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT artifact_build_attestation_cwasm_digest_sha256_hex CHECK (cwasm_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT artifact_build_attestation_builder_nonempty CHECK (builder_identity ~ '[^[:space:]]'),
  CONSTRAINT artifact_build_attestation_evidence_digest_sha256_hex CHECK (build_evidence_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT artifact_build_attestation_evidence_ref_nonempty CHECK (build_evidence_ref IS NULL OR build_evidence_ref ~ '[^[:space:]]')
);

ALTER TABLE pgagent_wasm.artifact_build_attestation OWNER TO v29_wasm_extension_owner;
COMMENT ON TABLE pgagent_wasm.artifact_build_attestation IS 'Attestation binding exact build coordinates, approval, builder identity, cwasm digest, and build evidence.';

CREATE TABLE pgagent_wasm.query_registrations (
  query_handle_digest text NOT NULL,
  query_name text NOT NULL,
  sql_digest text NOT NULL,
  sql_text text NOT NULL,
  parameter_schema jsonb NOT NULL,
  result_schema jsonb NOT NULL,
  fixed_search_path text[] NOT NULL,
  rls_identity text NOT NULL,
  time_cap_ms integer NOT NULL,
  row_cap integer NOT NULL,
  byte_cap bigint NOT NULL,
  status text NOT NULL DEFAULT 'active',
  registered_by text NOT NULL,
  audit_ref text,
  created_at timestamptz NOT NULL DEFAULT now(),
  revoked_at timestamptz,
  CONSTRAINT query_registrations_pkey PRIMARY KEY (query_handle_digest),
  CONSTRAINT query_registrations_name_unique UNIQUE (query_name),
  CONSTRAINT query_registrations_handle_digest_sha256_hex CHECK (query_handle_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT query_registrations_sql_digest_sha256_hex CHECK (sql_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT query_registrations_sql_nonempty CHECK (sql_text ~ '[^[:space:]]'),
  CONSTRAINT query_registrations_parameter_schema_object CHECK (jsonb_typeof(parameter_schema) = 'object'),
  CONSTRAINT query_registrations_result_schema_object CHECK (jsonb_typeof(result_schema) = 'object'),
  CONSTRAINT query_registrations_search_path_nonempty CHECK (cardinality(fixed_search_path) >= 1),
  CONSTRAINT query_registrations_rls_identity_nonempty CHECK (rls_identity ~ '[^[:space:]]'),
  CONSTRAINT query_registrations_caps_positive CHECK (time_cap_ms > 0 AND row_cap > 0 AND byte_cap > 0),
  CONSTRAINT query_registrations_status_closed CHECK (status IN ('active', 'revoked')),
  CONSTRAINT query_registrations_registered_by_nonempty CHECK (registered_by ~ '[^[:space:]]'),
  CONSTRAINT query_registrations_audit_ref_nonempty CHECK (audit_ref IS NULL OR audit_ref ~ '[^[:space:]]'),
  CONSTRAINT query_registrations_revoked_shape CHECK ((status = 'revoked') = (revoked_at IS NOT NULL))
);

ALTER TABLE pgagent_wasm.query_registrations OWNER TO v29_wasm_extension_owner;
COMMENT ON TABLE pgagent_wasm.query_registrations IS 'Pre-registered read-only query catalog for host imports. Registration binds SQL digest, parameter/result schema, fixed search_path, RLS identity, and time/row/byte caps; arbitrary SQL, multi-statements, write CTEs, volatile functions, and undeclared identity switching are forbidden.';
COMMENT ON COLUMN pgagent_wasm.query_registrations.sql_text IS 'Reference SQL text for the pre-registered query. Execution must revalidate the digest and enforce the read-only/single-statement restrictions; this catalog row is not a capability handle.';

CREATE TABLE pgagent_wasm.step_receipts (
  step_execution_id uuid NOT NULL,
  build_id uuid NOT NULL,
  logical_artifact_id text NOT NULL,
  engine_fingerprint text NOT NULL,
  compiler_options_digest text NOT NULL,
  cwasm_digest text NOT NULL,
  approval_id uuid NOT NULL,
  attestation_id uuid NOT NULL,
  abi_version text NOT NULL,
  input_hash text NOT NULL,
  output_hash text NOT NULL,
  output_commitment_contract text NOT NULL,
  fuel_consumed numeric(20,0) NOT NULL,
  budget_usage jsonb NOT NULL,
  started_at timestamptz,
  completed_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT step_receipts_pkey PRIMARY KEY (step_execution_id),
  CONSTRAINT step_receipts_exact_build_fk FOREIGN KEY (build_id, logical_artifact_id, engine_fingerprint, compiler_options_digest, cwasm_digest)
    REFERENCES pgagent_wasm.artifact_build (build_id, logical_artifact_id, engine_fingerprint, compiler_options_digest, cwasm_digest)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT step_receipts_exact_approval_fk FOREIGN KEY (approval_id, logical_artifact_id)
    REFERENCES pgagent_wasm.artifact_approval (approval_id, logical_artifact_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT step_receipts_exact_attestation_fk FOREIGN KEY (attestation_id, build_id, approval_id)
    REFERENCES pgagent_wasm.artifact_build_attestation (attestation_id, build_id, approval_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT step_receipts_logical_id_sha256_hex CHECK (logical_artifact_id ~ '^[0-9a-f]{64}$'),
  CONSTRAINT step_receipts_engine_fingerprint_sha256_hex CHECK (engine_fingerprint ~ '^[0-9a-f]{64}$'),
  CONSTRAINT step_receipts_compiler_options_digest_sha256_hex CHECK (compiler_options_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT step_receipts_cwasm_digest_sha256_hex CHECK (cwasm_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT step_receipts_abi_version_nonempty CHECK (abi_version ~ '[^[:space:]]'),
  CONSTRAINT step_receipts_input_hash_sha256_hex CHECK (input_hash ~ '^[0-9a-f]{64}$'),
  CONSTRAINT step_receipts_output_hash_sha256_hex CHECK (output_hash ~ '^[0-9a-f]{64}$'),
  CONSTRAINT step_receipts_output_contract_nonempty CHECK (output_commitment_contract ~ '[^[:space:]]'),
  CONSTRAINT step_receipts_fuel_uint64 CHECK (fuel_consumed >= 0 AND fuel_consumed <= 18446744073709551615 AND fuel_consumed = floor(fuel_consumed)),
  CONSTRAINT step_receipts_budget_usage_object CHECK (jsonb_typeof(budget_usage) = 'object'),
  CONSTRAINT step_receipts_budget_usage_size_cap CHECK (octet_length(budget_usage::text) <= 1024),
  CONSTRAINT step_receipts_time_order CHECK (started_at IS NULL OR started_at <= completed_at)
);

ALTER TABLE pgagent_wasm.step_receipts OWNER TO v29_wasm_extension_owner;
COMMENT ON TABLE pgagent_wasm.step_receipts IS 'pgagent_wasm step receipts. step_execution_id is the host-generated wasm step identity and is not a V25 external_execution_id; the adapter must explicitly map these identities.';
COMMENT ON COLUMN pgagent_wasm.step_receipts.output_commitment_contract IS 'Closed deterministic-CBOR output commitment profile identifier. This reference freezes the column/requirement, not the profile bytes themselves.';

CREATE TABLE pgagent_wasm.step_query_logs (
  step_execution_id uuid NOT NULL,
  query_seq integer NOT NULL,
  query_handle_digest text NOT NULL,
  params_hash text NOT NULL,
  result_hash text NOT NULL,
  row_count bigint NOT NULL,
  byte_count bigint NOT NULL,
  snapshot_evidence_digest text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT step_query_logs_pkey PRIMARY KEY (step_execution_id, query_seq),
  CONSTRAINT step_query_logs_receipt_fk FOREIGN KEY (step_execution_id)
    REFERENCES pgagent_wasm.step_receipts (step_execution_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT step_query_logs_registration_fk FOREIGN KEY (query_handle_digest)
    REFERENCES pgagent_wasm.query_registrations (query_handle_digest)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT step_query_logs_seq_cap CHECK (query_seq >= 0 AND query_seq < 256),
  CONSTRAINT step_query_logs_handle_digest_sha256_hex CHECK (query_handle_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT step_query_logs_params_hash_sha256_hex CHECK (params_hash ~ '^[0-9a-f]{64}$'),
  CONSTRAINT step_query_logs_result_hash_sha256_hex CHECK (result_hash ~ '^[0-9a-f]{64}$'),
  CONSTRAINT step_query_logs_row_count_nonnegative CHECK (row_count >= 0),
  CONSTRAINT step_query_logs_byte_count_nonnegative CHECK (byte_count >= 0),
  CONSTRAINT step_query_logs_snapshot_digest_sha256_hex CHECK (snapshot_evidence_digest ~ '^[0-9a-f]{64}$')
);

ALTER TABLE pgagent_wasm.step_query_logs OWNER TO v29_wasm_extension_owner;
COMMENT ON TABLE pgagent_wasm.step_query_logs IS 'Per-query replay evidence for host-mediated reads: handle digest, params/result hashes, row/byte counts, and same-snapshot evidence. At most 256 rows per step by query_seq constraint.';

-- Privilege surface. The extension owner owns objects for DDL. Loader/admin
-- receives limited catalog administration. Receipt writer can append receipts
-- but cannot update or delete them. Runtime/audit are read-only.
GRANT SELECT ON ALL TABLES IN SCHEMA pgagent_wasm TO v29_runtime;
GRANT SELECT ON ALL TABLES IN SCHEMA pgagent_wasm TO v29_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA pgagent_wasm TO v29_wasm_executor;

GRANT SELECT, INSERT ON
  pgagent_wasm.artifact,
  pgagent_wasm.artifact_build,
  pgagent_wasm.artifact_approval,
  pgagent_wasm.artifact_build_attestation,
  pgagent_wasm.query_registrations
TO v29_loader_admin;
GRANT UPDATE (status, source_visibility) ON pgagent_wasm.artifact TO v29_loader_admin;
GRANT UPDATE (build_status, cwasm_visibility) ON pgagent_wasm.artifact_build TO v29_loader_admin;
GRANT UPDATE (status, revoked_at) ON pgagent_wasm.query_registrations TO v29_loader_admin;

GRANT SELECT ON
  pgagent_wasm.step_receipts,
  pgagent_wasm.step_query_logs
TO v29_wasm_receipt_writer;
GRANT INSERT ON
  pgagent_wasm.step_receipts,
  pgagent_wasm.step_query_logs
TO v29_wasm_receipt_writer;

ALTER DEFAULT PRIVILEGES FOR ROLE v29_wasm_extension_owner IN SCHEMA pgagent_wasm
  REVOKE ALL ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE v29_wasm_extension_owner IN SCHEMA pgagent_wasm
  REVOKE ALL ON FUNCTIONS FROM PUBLIC;

COMMIT;
