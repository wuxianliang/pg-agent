-- V29 G0 contract reference SQL — candidate / not owner-approved.
-- NOT an executable G1 migration. Do not load this file as-is.
-- Migration: 0004_exec_runtime
-- Required coverage: ToolResultRecord, owner/runtime support tables. Must not
-- contain Cordis composition writes.
--
-- Marker rule: the real migration orchestrator must insert this migration's
-- v29_migrations.schema_migrations row in the same transaction as the DDL.

BEGIN;

CREATE TABLE v29_exec.tool_result_records (
  tool_result_id uuid NOT NULL,
  external_execution_id text NOT NULL,
  attempt integer NOT NULL,
  effect_id uuid NOT NULL,
  normalized_value jsonb,
  exact_response_bytes bytea,
  response_digest text NOT NULL,
  local_buffer_digest text,
  promoted_from_buffer boolean NOT NULL DEFAULT false,
  settlement_state text NOT NULL DEFAULT 'pending',
  created_at timestamptz NOT NULL DEFAULT now(),
  settled_at timestamptz,
  CONSTRAINT tool_result_records_pkey PRIMARY KEY (tool_result_id),
  CONSTRAINT tool_result_records_execution_fk FOREIGN KEY (external_execution_id, attempt)
    REFERENCES v29_exec.execution_records (execution_id, attempt)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT tool_result_records_execution_unique UNIQUE (external_execution_id, attempt),
  CONSTRAINT tool_result_records_exactly_one_result CHECK ((normalized_value IS NULL) <> (exact_response_bytes IS NULL)),
  CONSTRAINT tool_result_records_exact_nonempty CHECK (exact_response_bytes IS NULL OR octet_length(exact_response_bytes) > 0),
  CONSTRAINT tool_result_records_response_digest_sha256_hex CHECK (response_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT tool_result_records_buffer_digest_sha256_hex CHECK (local_buffer_digest IS NULL OR local_buffer_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT tool_result_records_settlement_closed CHECK (settlement_state IN ('pending', 'settled', 'quarantined')),
  CONSTRAINT tool_result_records_settled_time CHECK ((settlement_state = 'settled') = (settled_at IS NOT NULL))
);

ALTER TABLE v29_exec.tool_result_records OWNER TO v29_exec_owner;
COMMENT ON TABLE v29_exec.tool_result_records IS 'ToolResultRecord written by V25OwnerRuntime after guard-local append/fsync and promoted to PostgreSQL in the settle transaction. Cordis settlement restores model input from this record and must not redispatch to reconstruct it.';
COMMENT ON COLUMN v29_exec.tool_result_records.effect_id IS 'Logical reference to v29_cordis.effects.effect_id; intentionally no cross-schema foreign key.';
COMMENT ON COLUMN v29_exec.tool_result_records.exact_response_bytes IS 'Exact response bytes when preserved. External response bytes cannot be reconstructed if absent or corrupt; missing bytes leave unknown/debt/quarantine rather than synthesized results.';
COMMENT ON COLUMN v29_exec.tool_result_records.local_buffer_digest IS 'Digest of the fsynced guard-local append-only buffer record used for crash recovery promotion.';

CREATE TABLE v29_exec.owner_runtime_tasks (
  task_id uuid NOT NULL,
  owner_id text NOT NULL,
  owner_fence text NOT NULL,
  task_kind text NOT NULL,
  execution_id text,
  attempt integer,
  obligation_id uuid,
  state text NOT NULL,
  payload jsonb NOT NULL DEFAULT '{}'::jsonb,
  not_before timestamptz NOT NULL DEFAULT now(),
  lease_until timestamptz,
  attempt_count integer NOT NULL DEFAULT 0,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  completed_at timestamptz,
  CONSTRAINT owner_runtime_tasks_pkey PRIMARY KEY (task_id),
  CONSTRAINT owner_runtime_tasks_owner_fk FOREIGN KEY (owner_id, owner_fence)
    REFERENCES v29_exec.owner_incarnations (owner_id, fence)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT owner_runtime_tasks_execution_fk FOREIGN KEY (execution_id, attempt)
    REFERENCES v29_exec.execution_records (execution_id, attempt)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT owner_runtime_tasks_obligation_fk FOREIGN KEY (obligation_id)
    REFERENCES v29_exec.external_obligations (obligation_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT owner_runtime_tasks_kind_closed CHECK (task_kind IN ('dispatch', 'settle', 'reconcile_original', 'recovery_scan', 'cleanup')),
  CONSTRAINT owner_runtime_tasks_state_closed CHECK (state IN ('queued', 'leased', 'completed', 'failed', 'cancelled')),
  CONSTRAINT owner_runtime_tasks_payload_object CHECK (jsonb_typeof(payload) = 'object'),
  CONSTRAINT owner_runtime_tasks_execution_pair CHECK ((execution_id IS NULL) = (attempt IS NULL)),
  CONSTRAINT owner_runtime_tasks_attempt_positive CHECK (attempt IS NULL OR attempt >= 1),
  CONSTRAINT owner_runtime_tasks_attempt_count_nonnegative CHECK (attempt_count >= 0),
  CONSTRAINT owner_runtime_tasks_completed_time CHECK (completed_at IS NULL OR state IN ('completed', 'failed', 'cancelled'))
);

ALTER TABLE v29_exec.owner_runtime_tasks OWNER TO v29_exec_owner;
COMMENT ON TABLE v29_exec.owner_runtime_tasks IS 'Durable owner-runtime task queue metadata. Queue rows coordinate recovery/settlement work; they do not serialize DispatchPermit material and do not authorize external IO inside a database transaction.';
CREATE INDEX owner_runtime_tasks_state_idx ON v29_exec.owner_runtime_tasks (state, not_before);
CREATE INDEX owner_runtime_tasks_execution_idx ON v29_exec.owner_runtime_tasks (execution_id, attempt);
CREATE INDEX owner_runtime_tasks_obligation_idx ON v29_exec.owner_runtime_tasks (obligation_id);

CREATE TABLE v29_exec.obligation_reconciler_leases (
  obligation_id uuid NOT NULL,
  reconciler_owner text NOT NULL,
  generation bigint NOT NULL,
  lease_duration_ms integer NOT NULL DEFAULT 30000,
  acquired_at timestamptz NOT NULL DEFAULT now(),
  lease_until timestamptz NOT NULL,
  last_scan_at timestamptz,
  CONSTRAINT obligation_reconciler_leases_pkey PRIMARY KEY (obligation_id),
  CONSTRAINT obligation_reconciler_leases_obligation_fk FOREIGN KEY (obligation_id)
    REFERENCES v29_exec.external_obligations (obligation_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT obligation_reconciler_leases_owner_nonempty CHECK (reconciler_owner ~ '[^[:space:]]'),
  CONSTRAINT obligation_reconciler_leases_generation_positive CHECK (generation >= 1),
  CONSTRAINT obligation_reconciler_leases_duration_v1 CHECK (lease_duration_ms = 30000),
  CONSTRAINT obligation_reconciler_leases_until_after_acquire CHECK (lease_until > acquired_at)
);

ALTER TABLE v29_exec.obligation_reconciler_leases OWNER TO v29_exec_owner;
COMMENT ON TABLE v29_exec.obligation_reconciler_leases IS 'One active reconciler owner per obligation. Scanner cadence is 5 seconds and lease is 30 seconds in v1; lease expiry does not itself change obligation state.';

CREATE TABLE v29_exec.restore_epochs (
  restore_epoch_id uuid NOT NULL,
  pg_restore_point text NOT NULL,
  evidence_jsonl_high_watermark bigint NOT NULL,
  cas_manifest_high_watermark bigint NOT NULL,
  owner_generation bigint NOT NULL,
  status text NOT NULL,
  started_at timestamptz NOT NULL DEFAULT now(),
  reconciled_at timestamptz,
  CONSTRAINT restore_epochs_pkey PRIMARY KEY (restore_epoch_id),
  CONSTRAINT restore_epochs_restore_point_nonempty CHECK (pg_restore_point ~ '[^[:space:]]'),
  CONSTRAINT restore_epochs_jsonl_high_watermark_nonnegative CHECK (evidence_jsonl_high_watermark >= 0),
  CONSTRAINT restore_epochs_cas_high_watermark_nonnegative CHECK (cas_manifest_high_watermark >= 0),
  CONSTRAINT restore_epochs_owner_generation_positive CHECK (owner_generation >= 1),
  CONSTRAINT restore_epochs_status_closed CHECK (status IN ('open', 'reconciling', 'reconciled', 'fail_closed')),
  CONSTRAINT restore_epochs_reconciled_time CHECK ((status = 'reconciled') = (reconciled_at IS NOT NULL))
);

ALTER TABLE v29_exec.restore_epochs OWNER TO v29_exec_owner;
COMMENT ON TABLE v29_exec.restore_epochs IS 'Restore epoch authority for PG restore point, evidence JSONL high watermark, CAS manifest high watermark, and owner generation. Dispatch remains closed until reconciliation completes.';
COMMENT ON COLUMN v29_exec.restore_epochs.pg_restore_point IS 'Operator-recorded PostgreSQL restore point identifier (for example LSN or backup label). The exact operational encoding remains part of the restore drill checklist.';

CREATE TABLE v29_exec.restore_epoch_checks (
  restore_epoch_id uuid NOT NULL,
  check_name text NOT NULL,
  status text NOT NULL,
  evidence_ref text,
  checked_by text,
  checked_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT restore_epoch_checks_pkey PRIMARY KEY (restore_epoch_id, check_name),
  CONSTRAINT restore_epoch_checks_epoch_fk FOREIGN KEY (restore_epoch_id)
    REFERENCES v29_exec.restore_epochs (restore_epoch_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT restore_epoch_checks_name_closed CHECK (check_name IN ('pg_evidence_index_match', 'jsonl_high_watermark_readable', 'cas_manifest_reconciled', 'owner_generation_continuous', 'open_dispatch_classified', 'operator_checklist_complete')),
  CONSTRAINT restore_epoch_checks_status_closed CHECK (status IN ('pending', 'passed', 'failed', 'not_applicable')),
  CONSTRAINT restore_epoch_checks_evidence_nonempty CHECK (evidence_ref IS NULL OR evidence_ref ~ '[^[:space:]]'),
  CONSTRAINT restore_epoch_checks_checked_by_nonempty CHECK (checked_by IS NULL OR checked_by ~ '[^[:space:]]'),
  CONSTRAINT restore_epoch_checks_completion_shape CHECK ((status IN ('passed', 'failed', 'not_applicable')) = (checked_at IS NOT NULL))
);

ALTER TABLE v29_exec.restore_epoch_checks OWNER TO v29_exec_owner;
COMMENT ON TABLE v29_exec.restore_epoch_checks IS 'Operator-visible restore checklist rows. Dispatch may reopen only after required checks pass in the same restore epoch; absence of rows is not evidence of completion.';

-- Read/write surface. Owner runtime uses v29_exec_owner for these tables.
-- Obligation service may read reconciliation/restore state but does not write
-- owner runtime internals. Runtime and audit remain read-only here.
GRANT SELECT ON ALL TABLES IN SCHEMA v29_exec TO v29_runtime;
GRANT SELECT ON ALL TABLES IN SCHEMA v29_exec TO v29_readonly;
GRANT SELECT ON
  v29_exec.tool_result_records,
  v29_exec.owner_runtime_tasks,
  v29_exec.obligation_reconciler_leases,
  v29_exec.restore_epochs,
  v29_exec.restore_epoch_checks
TO v29_obligation_service;
GRANT SELECT, INSERT, UPDATE ON v29_exec.obligation_reconciler_leases TO v29_obligation_service;

COMMIT;
