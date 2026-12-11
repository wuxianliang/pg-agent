-- V29 G0 contract reference SQL — candidate / not owner-approved.
-- NOT an executable G1 migration. Do not load this file as-is.
-- Migration: 0001_cordis_base
-- Required coverage: schema, event_allocator, base identity material,
-- compensation policy, operator approval. Must not contain V25 ledger objects.
--
-- Marker rule: the real migration orchestrator must insert this migration's
-- v29_migrations.schema_migrations row in the same transaction as the DDL.
-- The digest is the digest of the approved migration input and is deliberately
-- not hard-coded here because these bytes are a non-executable reference.

BEGIN;

-- Roles are cluster-level subjects. They are NOLOGIN group roles in this
-- reference; deployment may grant them to separately authenticated login
-- principals without storing credentials in migration SQL. Initial role creation
-- and database-level CREATE privilege are bootstrap operations outside this
-- migration reference; the contract does not freeze a database name or bootstrap
-- superuser principal.
CREATE ROLE v29_migration_admin NOLOGIN;
CREATE ROLE v29_cordis_executor NOLOGIN;
CREATE ROLE v29_exec_owner NOLOGIN;
CREATE ROLE v29_obligation_service NOLOGIN;
CREATE ROLE v29_runtime NOLOGIN;
CREATE ROLE v29_operator NOLOGIN;
CREATE ROLE v29_loader_admin NOLOGIN;
CREATE ROLE v29_readonly NOLOGIN;

-- SQL-level refinement of writer subjects named descriptively in the authority
-- matrix but not given exact role names there. See README interpretation notes.
CREATE ROLE v29_wasm_extension_owner NOLOGIN;
CREATE ROLE v29_wasm_executor NOLOGIN;
CREATE ROLE v29_wasm_receipt_writer NOLOGIN;
GRANT v29_wasm_receipt_writer TO v29_wasm_executor;

COMMENT ON ROLE v29_migration_admin IS 'V29 migration owner/orchestrator group; no business read/write authority is granted by this reference.';
COMMENT ON ROLE v29_cordis_executor IS 'Cordis command executor; sole writer of Cordis authoritative composition facts.';
COMMENT ON ROLE v29_exec_owner IS 'V25OwnerRuntime/OwnerLedgerPort database owner; sole writer of V25 ledger facts.';
COMMENT ON ROLE v29_obligation_service IS 'ExternalObligationService; sole writer of obligation state and compensation admission state.';
COMMENT ON ROLE v29_runtime IS 'Agent Runtime projection/outbox writer and public snapshot reader; not an authority-table writer.';
COMMENT ON ROLE v29_operator IS 'L4 operator role; access is API-only through approved SECURITY DEFINER entrypoints.';
COMMENT ON ROLE v29_loader_admin IS 'Loader/admin for install, artifact approval, and compensation policy management; no runtime proxy authority.';
COMMENT ON ROLE v29_readonly IS 'Audit/diagnostic read-only role.';
COMMENT ON ROLE v29_wasm_extension_owner IS 'Owner of pgagent_wasm schema/catalog objects; SQL-level refinement pending owner approval.';
COMMENT ON ROLE v29_wasm_executor IS 'pgagent_wasm executor subject; SQL-level refinement pending owner approval.';
COMMENT ON ROLE v29_wasm_receipt_writer IS 'Narrow writer for pgagent_wasm step receipts and query logs; SQL-level refinement pending owner approval.';

CREATE SCHEMA v29_migrations AUTHORIZATION v29_migration_admin;
CREATE SCHEMA v29_cordis AUTHORIZATION v29_cordis_executor;

REVOKE ALL ON SCHEMA v29_migrations FROM PUBLIC;
REVOKE ALL ON SCHEMA v29_cordis FROM PUBLIC;

GRANT USAGE, CREATE ON SCHEMA v29_migrations TO v29_migration_admin;
GRANT USAGE, CREATE ON SCHEMA v29_cordis TO v29_migration_admin;
GRANT USAGE ON SCHEMA v29_migrations TO v29_readonly;
GRANT USAGE ON SCHEMA v29_cordis TO
  v29_obligation_service,
  v29_runtime,
  v29_operator,
  v29_loader_admin,
  v29_readonly;

CREATE TABLE v29_migrations.schema_migrations (
  version integer NOT NULL,
  name text NOT NULL,
  digest text NOT NULL,
  applied_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT schema_migrations_pkey PRIMARY KEY (version),
  CONSTRAINT schema_migrations_version_positive CHECK (version >= 1),
  CONSTRAINT schema_migrations_name_nonempty CHECK (name ~ '[^[:space:]]'),
  CONSTRAINT schema_migrations_name_unique UNIQUE (name),
  CONSTRAINT schema_migrations_digest_sha256_hex CHECK (digest ~ '^[0-9a-f]{64}$')
);

ALTER TABLE v29_migrations.schema_migrations OWNER TO v29_migration_admin;
COMMENT ON TABLE v29_migrations.schema_migrations IS 'Unique V29 migration version ledger. DDL and marker must commit in one transaction; digest mismatch, unknown higher version, partial marker, or missing cross-schema dependency is fail-closed.';
COMMENT ON COLUMN v29_migrations.schema_migrations.digest IS 'SHA-256 lowercase hex digest of the approved migration input bytes.';

GRANT SELECT ON v29_migrations.schema_migrations TO v29_readonly;

CREATE TABLE v29_cordis.event_allocator (
  singleton boolean NOT NULL DEFAULT true,
  next_global_seq bigint NOT NULL DEFAULT 1,
  CONSTRAINT event_allocator_pkey PRIMARY KEY (singleton),
  CONSTRAINT event_allocator_singleton CHECK (singleton),
  CONSTRAINT event_allocator_next_global_seq_positive CHECK (next_global_seq >= 1)
);

ALTER TABLE v29_cordis.event_allocator OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.event_allocator IS 'Single-row allocator for v29_cordis.events.global_seq. Writers must UPDATE this row FOR UPDATE in the event-writing transaction and hold the lock until COMMIT so allocation order equals commit order.';

INSERT INTO v29_cordis.event_allocator (singleton, next_global_seq)
VALUES (true, 1);

CREATE TABLE v29_cordis.compensation_policies (
  compensation_policy_id text NOT NULL,
  policy_version text NOT NULL,
  template jsonb NOT NULL,
  template_canonical_bytes bytea NOT NULL,
  unknown_safe boolean NOT NULL,
  approval_required boolean NOT NULL,
  max_attempts smallint NOT NULL DEFAULT 3,
  max_elapsed_ms integer NOT NULL DEFAULT 300000,
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT compensation_policies_pkey PRIMARY KEY (compensation_policy_id),
  CONSTRAINT compensation_policies_id_sha256_hex CHECK (compensation_policy_id ~ '^[0-9a-f]{64}$'),
  CONSTRAINT compensation_policies_version_nonempty CHECK (policy_version ~ '[^[:space:]]'),
  CONSTRAINT compensation_policies_template_object CHECK (jsonb_typeof(template) = 'object'),
  CONSTRAINT compensation_policies_canonical_bytes_nonempty CHECK (octet_length(template_canonical_bytes) > 0),
  CONSTRAINT compensation_policies_max_attempts_v1 CHECK (max_attempts = 3),
  CONSTRAINT compensation_policies_max_elapsed_v1 CHECK (max_elapsed_ms = 300000),
  CONSTRAINT compensation_policies_created_by_nonempty CHECK (created_by ~ '[^[:space:]]')
);

ALTER TABLE v29_cordis.compensation_policies OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.compensation_policies IS 'Immutable, versioned CompensationPolicy templates. compensation_policy_id is the domain-separated template digest; obligations freeze policy id plus parameters and do not copy a second policy digest.';
COMMENT ON COLUMN v29_cordis.compensation_policies.template_canonical_bytes IS 'Canonical JSON bytes of the template using v29 canonical_json; digest input is the v29.compensation-policy.v1 domain-prefixed byte string.';
COMMENT ON COLUMN v29_cordis.compensation_policies.unknown_safe IS 'When false, unknown obligations must not enter compensating. When true, the policy still requires a no-op/idempotence proof before compensation.';
COMMENT ON COLUMN v29_cordis.compensation_policies.approval_required IS 'When true, automatic compensation is forbidden and operator run_compensate requires a bound approval.';

CREATE TABLE v29_cordis.operator_approvals (
  approval_ref text NOT NULL,
  run_id uuid NOT NULL,
  obligation_id uuid NOT NULL,
  compensation_policy_id text NOT NULL,
  issued_by text NOT NULL,
  expiry_ms bigint NOT NULL DEFAULT 900000,
  revoked_at timestamptz,
  consumed_boundary_ref text,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT operator_approvals_pkey PRIMARY KEY (approval_ref),
  CONSTRAINT operator_approvals_ref_format CHECK (approval_ref ~ '^v29-approval:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'),
  CONSTRAINT operator_approvals_policy_fk FOREIGN KEY (compensation_policy_id)
    REFERENCES v29_cordis.compensation_policies (compensation_policy_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT operator_approvals_issued_by_nonempty CHECK (issued_by ~ '[^[:space:]]'),
  CONSTRAINT operator_approvals_expiry_positive CHECK (expiry_ms > 0),
  CONSTRAINT operator_approvals_not_revoked_and_consumed CHECK (NOT (revoked_at IS NOT NULL AND consumed_boundary_ref IS NOT NULL)),
  CONSTRAINT operator_approvals_boundary_ref_nonempty CHECK (consumed_boundary_ref IS NULL OR consumed_boundary_ref ~ '[^[:space:]]')
);

ALTER TABLE v29_cordis.operator_approvals OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.operator_approvals IS 'OperatorApprovalService approvals bound to run, obligation, and compensation policy. Revocation and boundary consumption serialize on the same row lock held to transaction end.';
COMMENT ON COLUMN v29_cordis.operator_approvals.run_id IS 'Logical reference to v29_cordis.runs.run_id. The table is created in 0001 before runs; enforcement is API-level rather than a forward foreign key.';
COMMENT ON COLUMN v29_cordis.operator_approvals.obligation_id IS 'Logical reference to v29_exec.external_obligations.obligation_id; no cross-schema foreign key is created.';
COMMENT ON COLUMN v29_cordis.operator_approvals.expiry_ms IS 'Validity duration in milliseconds from created_at. Expiry is interpreted only at the locked checkpoint and the immediate pre-action checkpoint defined by the contract.';
COMMENT ON COLUMN v29_cordis.operator_approvals.consumed_boundary_ref IS 'Boundary receipt reference consumed in the boundary transaction; once committed, revocation returns already_crossed and cannot withdraw the boundary.';

CREATE INDEX operator_approvals_obligation_idx
  ON v29_cordis.operator_approvals (obligation_id);
CREATE INDEX operator_approvals_run_idx
  ON v29_cordis.operator_approvals (run_id);
CREATE INDEX operator_approvals_live_idx
  ON v29_cordis.operator_approvals (compensation_policy_id)
  WHERE revoked_at IS NULL AND consumed_boundary_ref IS NULL;

-- Ownership and direct table privilege surface. Owners already have full
-- object rights; grants below encode only cross-role logical reads and narrow
-- loader administration. Operator remains API-only and receives no direct
-- table write privilege.
GRANT SELECT ON v29_cordis.event_allocator TO v29_readonly;

GRANT SELECT ON v29_cordis.compensation_policies TO
  v29_obligation_service,
  v29_runtime,
  v29_readonly;
GRANT INSERT ON v29_cordis.compensation_policies TO v29_loader_admin;

GRANT SELECT ON v29_cordis.operator_approvals TO
  v29_obligation_service,
  v29_runtime,
  v29_readonly;

-- Default privileges: no implicit PUBLIC access to future tables or functions.
ALTER DEFAULT PRIVILEGES FOR ROLE v29_cordis_executor IN SCHEMA v29_cordis
  REVOKE ALL ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE v29_cordis_executor IN SCHEMA v29_cordis
  REVOKE ALL ON FUNCTIONS FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE v29_migration_admin IN SCHEMA v29_migrations
  REVOKE ALL ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE v29_migration_admin IN SCHEMA v29_migrations
  REVOKE ALL ON FUNCTIONS FROM PUBLIC;

COMMIT;
