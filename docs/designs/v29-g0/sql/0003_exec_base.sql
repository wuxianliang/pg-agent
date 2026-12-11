-- V29 G0 contract reference SQL — candidate / not owner-approved.
-- NOT an executable G1 migration. Do not load this file as-is.
-- Migration: 0003_exec_base
-- Required coverage: V25 execution/boundary/settle/evidence index,
-- ExternalObligation, compensation_attempts. Must not contain a FakeLedger
-- production path.
--
-- Marker rule: the real migration orchestrator must insert this migration's
-- v29_migrations.schema_migrations row in the same transaction as the DDL.

BEGIN;

CREATE SCHEMA v29_exec AUTHORIZATION v29_exec_owner;

REVOKE ALL ON SCHEMA v29_exec FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA v29_exec TO v29_migration_admin;
GRANT USAGE ON SCHEMA v29_exec TO
  v29_obligation_service,
  v29_runtime,
  v29_operator,
  v29_readonly;

CREATE TABLE v29_exec.owner_incarnations (
  owner_id text NOT NULL,
  fence text NOT NULL,
  owner_generation bigint NOT NULL,
  activated_at_ms bigint NOT NULL,
  admit_after_ms bigint NOT NULL,
  max_action_deadline_ms bigint NOT NULL,
  cleanup_margin_ms bigint NOT NULL,
  termination_evidence text,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT owner_incarnations_pkey PRIMARY KEY (owner_id, fence),
  CONSTRAINT owner_incarnations_owner_nonempty CHECK (owner_id ~ '[^[:space:]]'),
  CONSTRAINT owner_incarnations_fence_nonempty CHECK (fence ~ '[^[:space:]]'),
  CONSTRAINT owner_incarnations_generation_positive CHECK (owner_generation >= 1),
  CONSTRAINT owner_incarnations_times_nonnegative CHECK (activated_at_ms >= 0 AND admit_after_ms >= 0 AND max_action_deadline_ms >= 0 AND cleanup_margin_ms >= 0),
  CONSTRAINT owner_incarnations_termination_nonempty CHECK (termination_evidence IS NULL OR termination_evidence ~ '[^[:space:]]')
);

ALTER TABLE v29_exec.owner_incarnations OWNER TO v29_exec_owner;
COMMENT ON TABLE v29_exec.owner_incarnations IS 'Durable V25 owner incarnation/fence facts. Permit material is never stored here or anywhere else in SQL.';
CREATE UNIQUE INDEX owner_incarnations_one_active
  ON v29_exec.owner_incarnations (owner_id)
  WHERE termination_evidence IS NULL;

CREATE TABLE v29_exec.execution_records (
  execution_id text NOT NULL,
  attempt integer NOT NULL,
  idempotency_key text NOT NULL,
  original_fence text NOT NULL,
  original_owner text NOT NULL,
  artifact_digest text NOT NULL,
  artifact_mode text NOT NULL,
  runtime_digest text NOT NULL,
  approval_id text NOT NULL,
  descriptor_digest text NOT NULL,
  input_bytes_sha256 text NOT NULL,
  budget jsonb NOT NULL,
  deadline jsonb NOT NULL,
  retry_policy jsonb NOT NULL,
  ticket_digest text NOT NULL,
  core_state text NOT NULL,
  outcome text,
  outcome_digest text,
  created_at_ms bigint NOT NULL,
  updated_at_ms bigint NOT NULL,
  CONSTRAINT execution_records_pkey PRIMARY KEY (execution_id, attempt),
  CONSTRAINT execution_records_execution_id_nonempty CHECK (execution_id ~ '[^[:space:]]'),
  CONSTRAINT execution_records_attempt_positive CHECK (attempt >= 1),
  CONSTRAINT execution_records_idempotency_key_nonempty CHECK (idempotency_key ~ '[^[:space:]]'),
  CONSTRAINT execution_records_original_fence_nonempty CHECK (original_fence ~ '[^[:space:]]'),
  CONSTRAINT execution_records_original_owner_nonempty CHECK (original_owner ~ '[^[:space:]]'),
  CONSTRAINT execution_records_artifact_digest_sha256_hex CHECK (artifact_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT execution_records_artifact_mode_closed CHECK (artifact_mode IN ('script', 'executable')),
  CONSTRAINT execution_records_runtime_digest_sha256_hex CHECK (runtime_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT execution_records_approval_id_nonempty CHECK (approval_id ~ '[^[:space:]]'),
  CONSTRAINT execution_records_descriptor_digest_sha256_hex CHECK (descriptor_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT execution_records_input_sha256_hex CHECK (input_bytes_sha256 ~ '^[0-9a-f]{64}$'),
  CONSTRAINT execution_records_budget_object CHECK (jsonb_typeof(budget) = 'object'),
  CONSTRAINT execution_records_deadline_object CHECK (jsonb_typeof(deadline) = 'object'),
  CONSTRAINT execution_records_retry_policy_object CHECK (jsonb_typeof(retry_policy) = 'object'),
  CONSTRAINT execution_records_retry_policy_v1 CHECK ((
    retry_policy->>'schema_version' = 'v25-retry-policy-v1'
    AND retry_policy->>'automatic_retry' = 'forbidden'
    AND retry_policy->>'new_attempt' = 'requires_new_policy_commit'
  ) IS TRUE),
  CONSTRAINT execution_records_ticket_digest_sha256_hex CHECK (ticket_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT execution_records_core_state_closed CHECK (core_state IN ('PLANNED', 'CLAIMED', 'DISPATCHED', 'RECEIPTED', 'SETTLED')),
  CONSTRAINT execution_records_outcome_closed CHECK (outcome IS NULL OR outcome IN ('known_not_sent', 'responded_ok', 'responded_error', 'send_uncertain')),
  CONSTRAINT execution_records_outcome_digest_sha256_hex CHECK (outcome_digest IS NULL OR outcome_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT execution_records_outcome_shape CHECK (
    (core_state IN ('RECEIPTED', 'SETTLED') AND outcome IS NOT NULL AND outcome_digest IS NOT NULL)
    OR (core_state IN ('PLANNED', 'CLAIMED', 'DISPATCHED') AND outcome IS NULL AND outcome_digest IS NULL)
  ),
  CONSTRAINT execution_records_times_nonnegative CHECK (created_at_ms >= 0 AND updated_at_ms >= 0),
  CONSTRAINT execution_records_ticket_unique UNIQUE (ticket_digest)
);

ALTER TABLE v29_exec.execution_records OWNER TO v29_exec_owner;
COMMENT ON TABLE v29_exec.execution_records IS 'V25 durable execution identity plus ledger core state. Identity fields are immutable; only LedgerPort/OwnerLedgerPort may transition state. SETTLED is not evidence of external success.';
COMMENT ON COLUMN v29_exec.execution_records.idempotency_key IS 'Ledger idempotency key stable across policy-approved physical attempts; it does not prove that a backend received or deduplicated the key.';
CREATE INDEX execution_records_idempotency_idx ON v29_exec.execution_records (idempotency_key, attempt);
CREATE INDEX execution_records_core_state_idx ON v29_exec.execution_records (core_state);

CREATE TABLE v29_exec.dispatch_boundaries (
  boundary_id text NOT NULL,
  execution_id text NOT NULL,
  attempt integer NOT NULL,
  ticket_digest text NOT NULL,
  fence text NOT NULL,
  committed_at_ms bigint NOT NULL,
  authorization_expiry_ms bigint NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT dispatch_boundaries_pkey PRIMARY KEY (boundary_id),
  CONSTRAINT dispatch_boundaries_execution_fk FOREIGN KEY (execution_id, attempt)
    REFERENCES v29_exec.execution_records (execution_id, attempt)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT dispatch_boundaries_execution_unique UNIQUE (execution_id, attempt),
  CONSTRAINT dispatch_boundaries_boundary_id_nonempty CHECK (boundary_id ~ '[^[:space:]]'),
  CONSTRAINT dispatch_boundaries_ticket_digest_sha256_hex CHECK (ticket_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT dispatch_boundaries_fence_nonempty CHECK (fence ~ '[^[:space:]]'),
  CONSTRAINT dispatch_boundaries_times_nonnegative CHECK (committed_at_ms >= 0 AND authorization_expiry_ms >= 0)
);

ALTER TABLE v29_exec.dispatch_boundaries OWNER TO v29_exec_owner;
COMMENT ON TABLE v29_exec.dispatch_boundaries IS 'Committed V25 dispatch boundary receipts. Intent/claim and boundary are separate short transactions; no external IO may occur before a committed visible boundary.';

CREATE TABLE v29_exec.outcome_receipts (
  outcome_receipt_id text NOT NULL,
  execution_id text NOT NULL,
  attempt integer NOT NULL,
  outcome text NOT NULL,
  outcome_digest text NOT NULL,
  response_digest text,
  manual_debt boolean NOT NULL DEFAULT false,
  residual_debt boolean NOT NULL DEFAULT false,
  evidence_refs jsonb NOT NULL DEFAULT '[]'::jsonb,
  visible boolean NOT NULL DEFAULT false,
  committed_at_ms bigint NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT outcome_receipts_pkey PRIMARY KEY (outcome_receipt_id),
  CONSTRAINT outcome_receipts_execution_fk FOREIGN KEY (execution_id, attempt)
    REFERENCES v29_exec.execution_records (execution_id, attempt)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT outcome_receipts_execution_unique UNIQUE (execution_id, attempt),
  CONSTRAINT outcome_receipts_id_nonempty CHECK (outcome_receipt_id ~ '[^[:space:]]'),
  CONSTRAINT outcome_receipts_outcome_closed CHECK (outcome IN ('known_not_sent', 'responded_ok', 'responded_error', 'send_uncertain')),
  CONSTRAINT outcome_receipts_digest_sha256_hex CHECK (outcome_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT outcome_receipts_response_digest_sha256_hex CHECK (response_digest IS NULL OR response_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT outcome_receipts_evidence_refs_array CHECK (jsonb_typeof(evidence_refs) = 'array'),
  CONSTRAINT outcome_receipts_committed_nonnegative CHECK (committed_at_ms >= 0)
);

ALTER TABLE v29_exec.outcome_receipts OWNER TO v29_exec_owner;
COMMENT ON TABLE v29_exec.outcome_receipts IS 'Original-attempt outcome receipts written by OwnerLedgerPort before settlement. settle consumes a visible receipt and never substitutes for receipt writing.';

CREATE TABLE v29_exec.settle_receipts (
  settle_receipt_id text NOT NULL,
  outcome_receipt_id text NOT NULL,
  execution_id text NOT NULL,
  attempt integer NOT NULL,
  ticket_digest text NOT NULL,
  outcome text NOT NULL,
  outcome_digest text NOT NULL,
  fence text NOT NULL,
  committed_at_ms bigint NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT settle_receipts_pkey PRIMARY KEY (settle_receipt_id),
  CONSTRAINT settle_receipts_outcome_receipt_fk FOREIGN KEY (outcome_receipt_id)
    REFERENCES v29_exec.outcome_receipts (outcome_receipt_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT settle_receipts_execution_fk FOREIGN KEY (execution_id, attempt)
    REFERENCES v29_exec.execution_records (execution_id, attempt)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT settle_receipts_execution_unique UNIQUE (execution_id, attempt),
  CONSTRAINT settle_receipts_id_nonempty CHECK (settle_receipt_id ~ '[^[:space:]]'),
  CONSTRAINT settle_receipts_ticket_digest_sha256_hex CHECK (ticket_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT settle_receipts_outcome_closed CHECK (outcome IN ('known_not_sent', 'responded_ok', 'responded_error', 'send_uncertain')),
  CONSTRAINT settle_receipts_outcome_digest_sha256_hex CHECK (outcome_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT settle_receipts_fence_nonempty CHECK (fence ~ '[^[:space:]]'),
  CONSTRAINT settle_receipts_committed_nonnegative CHECK (committed_at_ms >= 0)
);

ALTER TABLE v29_exec.settle_receipts OWNER TO v29_exec_owner;
COMMENT ON TABLE v29_exec.settle_receipts IS 'V25 settlement receipts. Settlement consumes a visible outcome receipt for the original identity and does not rewrite original execution identity.';

CREATE TABLE v29_exec.evidence_index (
  evidence_id uuid NOT NULL,
  execution_id text NOT NULL,
  attempt integer NOT NULL,
  schema_version text NOT NULL,
  idempotency_key text NOT NULL,
  original_fence text NOT NULL,
  current_fence text NOT NULL,
  ticket_digest text NOT NULL,
  boundary_id text,
  observation text NOT NULL,
  response_digest text,
  wire_sha256 text NOT NULL,
  monotonic_ms bigint NOT NULL,
  ledger_time_lower_bound_ms bigint,
  ledger_time_upper_bound_ms bigint NOT NULL,
  exit_code bigint,
  signal text,
  timed_out boolean,
  stderr_truncated boolean,
  cleanup_status text NOT NULL,
  manual_debt boolean NOT NULL,
  residual_debt text,
  artifact_digest text NOT NULL,
  runtime_digest text NOT NULL,
  cas_object_digest text,
  cas_offset bigint,
  cas_length bigint,
  visibility text NOT NULL,
  retention_class text NOT NULL,
  settlement_state text NOT NULL,
  recorded_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT evidence_index_pkey PRIMARY KEY (evidence_id),
  CONSTRAINT evidence_index_execution_fk FOREIGN KEY (execution_id, attempt)
    REFERENCES v29_exec.execution_records (execution_id, attempt)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT evidence_index_schema_v2 CHECK (schema_version = 'v25-evidence-record-v2'),
  CONSTRAINT evidence_index_idempotency_nonempty CHECK (idempotency_key ~ '[^[:space:]]'),
  CONSTRAINT evidence_index_fences_nonempty CHECK (original_fence ~ '[^[:space:]]' AND current_fence ~ '[^[:space:]]'),
  CONSTRAINT evidence_index_ticket_digest_sha256_hex CHECK (ticket_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT evidence_index_observation_nonempty CHECK (observation ~ '[^[:space:]]'),
  CONSTRAINT evidence_index_response_digest_sha256_hex CHECK (response_digest IS NULL OR response_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT evidence_index_wire_sha256_hex CHECK (wire_sha256 ~ '^[0-9a-f]{64}$'),
  CONSTRAINT evidence_index_times_nonnegative CHECK (monotonic_ms >= 0 AND ledger_time_upper_bound_ms >= 0 AND (ledger_time_lower_bound_ms IS NULL OR ledger_time_lower_bound_ms >= 0)),
  CONSTRAINT evidence_index_ledger_interval CHECK (ledger_time_lower_bound_ms IS NULL OR ledger_time_lower_bound_ms <= ledger_time_upper_bound_ms),
  CONSTRAINT evidence_index_cleanup_nonempty CHECK (cleanup_status ~ '[^[:space:]]'),
  CONSTRAINT evidence_index_artifact_digest_sha256_hex CHECK (artifact_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT evidence_index_runtime_digest_sha256_hex CHECK (runtime_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT evidence_index_cas_digest_sha256_hex CHECK (cas_object_digest IS NULL OR cas_object_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT evidence_index_cas_range_pair CHECK ((cas_offset IS NULL) = (cas_length IS NULL)),
  CONSTRAINT evidence_index_cas_range_nonnegative CHECK ((cas_offset IS NULL OR cas_offset >= 0) AND (cas_length IS NULL OR cas_length >= 0)),
  CONSTRAINT evidence_index_visibility_closed CHECK (visibility IN ('visible', 'unreadable', 'missing', 'digest_mismatch', 'quarantined')),
  CONSTRAINT evidence_index_retention_closed CHECK (retention_class IN ('R1 authority', 'R2 immutable bytes', 'R3 observation JSONL')),
  CONSTRAINT evidence_index_settlement_closed CHECK (settlement_state IN ('pending', 'settled', 'debt', 'quarantined'))
);

ALTER TABLE v29_exec.evidence_index OWNER TO v29_exec_owner;
COMMENT ON TABLE v29_exec.evidence_index IS 'PostgreSQL authority for evidence identity, digest, visibility, retention, and settlement state. Immutable bytes live in the content-addressed store or V25 append-only observation JSONL; this table is an index, not a byte store.';
COMMENT ON COLUMN v29_exec.evidence_index.visibility IS 'partial append, unreadable evidence, or digest mismatch must be fail-closed and cannot be treated as absence-of-send evidence.';
CREATE INDEX evidence_index_execution_idx ON v29_exec.evidence_index (execution_id, attempt);
CREATE INDEX evidence_index_visibility_idx ON v29_exec.evidence_index (visibility, settlement_state);

CREATE TABLE v29_exec.execution_input_snapshots (
  execution_id text NOT NULL,
  attempt integer NOT NULL,
  input_bytes_sha256 text NOT NULL,
  exact_request_bytes bytea,
  deterministic_rebuild_recipe jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT execution_input_snapshots_pkey PRIMARY KEY (execution_id, attempt),
  CONSTRAINT execution_input_snapshots_execution_fk FOREIGN KEY (execution_id, attempt)
    REFERENCES v29_exec.execution_records (execution_id, attempt)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT execution_input_snapshots_sha256_hex CHECK (input_bytes_sha256 ~ '^[0-9a-f]{64}$'),
  CONSTRAINT execution_input_snapshots_exactly_one CHECK ((exact_request_bytes IS NULL) <> (deterministic_rebuild_recipe IS NULL)),
  CONSTRAINT execution_input_snapshots_exact_nonempty CHECK (exact_request_bytes IS NULL OR octet_length(exact_request_bytes) > 0),
  CONSTRAINT execution_input_snapshots_recipe_object CHECK (deterministic_rebuild_recipe IS NULL OR jsonb_typeof(deterministic_rebuild_recipe) = 'object')
);

ALTER TABLE v29_exec.execution_input_snapshots OWNER TO v29_exec_owner;
COMMENT ON TABLE v29_exec.execution_input_snapshots IS 'Exact request bytes or deterministic rebuild recipe needed for request-byte reconstruction. External response/observation bytes are not reconstructable and must never be synthesized. Secrets must not be stored in snapshots.';

CREATE TABLE v29_exec.external_obligations (
  obligation_id uuid NOT NULL,
  external_execution_id text NOT NULL,
  origin_execution_id text NOT NULL,
  effect_id uuid NOT NULL,
  run_id uuid NOT NULL,
  episode_id uuid NOT NULL,
  fiber_id uuid NOT NULL,
  attribution_state text NOT NULL,
  state text NOT NULL,
  generation bigint NOT NULL DEFAULT 1,
  compensation_policy_id text NOT NULL,
  compensation_parameters jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  resolved_at timestamptz,
  CONSTRAINT external_obligations_pkey PRIMARY KEY (obligation_id),
  CONSTRAINT external_obligations_execution_unique UNIQUE (external_execution_id),
  CONSTRAINT external_obligations_execution_nonempty CHECK (external_execution_id ~ '[^[:space:]]'),
  CONSTRAINT external_obligations_origin_nonempty CHECK (origin_execution_id ~ '[^[:space:]]'),
  CONSTRAINT external_obligations_attribution_closed CHECK (attribution_state IN ('unattributed', 'adopted')),
  CONSTRAINT external_obligations_state_closed CHECK (state IN ('planned', 'boundary_committed', 'executing', 'evidence_ready', 'settled', 'visibility_unknown', 'unknown', 'compensating', 'compensation_not_sent', 'resolved_not_sent', 'resolved')),
  CONSTRAINT external_obligations_generation_positive CHECK (generation >= 1),
  CONSTRAINT external_obligations_policy_fk FOREIGN KEY (compensation_policy_id)
    REFERENCES v29_cordis.compensation_policies (compensation_policy_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT external_obligations_parameters_object CHECK (jsonb_typeof(compensation_parameters) = 'object'),
  CONSTRAINT external_obligations_resolved_time CHECK (resolved_at IS NULL OR state IN ('resolved', 'resolved_not_sent'))
);

ALTER TABLE v29_exec.external_obligations OWNER TO v29_exec_owner;
COMMENT ON TABLE v29_exec.external_obligations IS 'Persistent attribution between Cordis effect/run/episode/fiber and V25 external_execution_id. Identity, origin execution, and policy binding are immutable; generation is the CAS version. ExternalObligationService is the sole state writer.';
COMMENT ON COLUMN v29_exec.external_obligations.effect_id IS 'Logical reference to v29_cordis.effects.effect_id; intentionally no cross-schema foreign key.';
COMMENT ON COLUMN v29_exec.external_obligations.run_id IS 'Logical reference to v29_cordis.runs.run_id; intentionally no cross-schema foreign key.';
COMMENT ON COLUMN v29_exec.external_obligations.episode_id IS 'Logical reference to v29_cordis.episodes.episode_id; intentionally no cross-schema foreign key.';
COMMENT ON COLUMN v29_exec.external_obligations.fiber_id IS 'Logical reference to v29_cordis.fibers.fiber_id; intentionally no cross-schema foreign key.';
CREATE INDEX external_obligations_effect_idx ON v29_exec.external_obligations (effect_id);
CREATE INDEX external_obligations_run_state_idx ON v29_exec.external_obligations (run_id, state);
CREATE INDEX external_obligations_state_idx ON v29_exec.external_obligations (state);

CREATE TABLE v29_exec.compensation_attempts (
  compensation_execution_id text NOT NULL,
  obligation_id uuid NOT NULL,
  attempt integer NOT NULL,
  state text NOT NULL,
  boundary_ref text,
  evidence_ref text,
  admission_receipt_ref text,
  admission_principal text NOT NULL,
  admission_request_key text NOT NULL,
  admission_payload_digest text NOT NULL,
  admission_receipt jsonb,
  failure_error_code text,
  created_at timestamptz NOT NULL DEFAULT now(),
  settled_at timestamptz,
  CONSTRAINT compensation_attempts_pkey PRIMARY KEY (compensation_execution_id, attempt),
  CONSTRAINT compensation_attempts_obligation_fk FOREIGN KEY (obligation_id)
    REFERENCES v29_exec.external_obligations (obligation_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT compensation_attempts_obligation_attempt_unique UNIQUE (obligation_id, attempt),
  CONSTRAINT compensation_attempts_replay_unique UNIQUE (obligation_id, admission_principal, admission_request_key),
  CONSTRAINT compensation_attempts_execution_nonempty CHECK (compensation_execution_id ~ '[^[:space:]]'),
  CONSTRAINT compensation_attempts_attempt_budget CHECK (attempt BETWEEN 1 AND 3),
  CONSTRAINT compensation_attempts_state_closed CHECK (state IN ('admitted', 'boundary_committed', 'executing', 'evidence_ready', 'compensated', 'compensation_failed', 'compensation_not_sent')),
  CONSTRAINT compensation_attempts_refs_nonempty CHECK (
    (boundary_ref IS NULL OR boundary_ref ~ '[^[:space:]]')
    AND (evidence_ref IS NULL OR evidence_ref ~ '[^[:space:]]')
    AND (admission_receipt_ref IS NULL OR admission_receipt_ref ~ '[^[:space:]]')
  ),
  CONSTRAINT compensation_attempts_principal_nonempty CHECK (admission_principal ~ '[^[:space:]]'),
  CONSTRAINT compensation_attempts_request_key_nonempty CHECK (admission_request_key ~ '[^[:space:]]'),
  CONSTRAINT compensation_attempts_payload_digest_sha256_hex CHECK (admission_payload_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT compensation_attempts_receipt_object CHECK (admission_receipt IS NULL OR jsonb_typeof(admission_receipt) = 'object'),
  CONSTRAINT compensation_attempts_failure_code_closed CHECK (failure_error_code IS NULL OR failure_error_code IN ('invalid_args', 'request_conflict', 'policy_mismatch', 'approval_invalid', 'invalid_state', 'not_found_or_denied', 'permission_denied', 'stale_generation', 'unknown')),
  CONSTRAINT compensation_attempts_settled_shape CHECK ((settled_at IS NULL) = (state IN ('admitted', 'boundary_committed', 'executing', 'evidence_ready')))
);

ALTER TABLE v29_exec.compensation_attempts OWNER TO v29_exec_owner;
COMMENT ON TABLE v29_exec.compensation_attempts IS 'Compensation attempts have independent execution/attempt/boundary/evidence identity and never reuse the original execution identity. At most 3 attempts and 5 minutes wall-clock budget per obligation; a new request key does not reset budget.';
COMMENT ON COLUMN v29_exec.compensation_attempts.admission_receipt IS 'Admission outcome receipt committed with the attempt row when approval is missing, revoked, or expired and admission budget remains. Replay of the same principal/key/payload returns this receipt without another insert or budget charge.';
CREATE INDEX compensation_attempts_obligation_idx ON v29_exec.compensation_attempts (obligation_id, created_at);
CREATE INDEX compensation_attempts_state_idx ON v29_exec.compensation_attempts (state);

CREATE TABLE v29_exec.v25_residual_debts (
  residual_debt_id uuid NOT NULL,
  execution_id text NOT NULL,
  attempt integer NOT NULL,
  debt_class text NOT NULL,
  state text NOT NULL,
  evidence_ref text,
  reason_code text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  resolved_at timestamptz,
  CONSTRAINT v25_residual_debts_pkey PRIMARY KEY (residual_debt_id),
  CONSTRAINT v25_residual_debts_execution_fk FOREIGN KEY (execution_id, attempt)
    REFERENCES v29_exec.execution_records (execution_id, attempt)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT v25_residual_debts_class_closed CHECK (debt_class IN ('debt', 'quarantine')),
  CONSTRAINT v25_residual_debts_state_closed CHECK (state IN ('open', 'reconciling', 'resolved', 'quarantined')),
  CONSTRAINT v25_residual_debts_evidence_nonempty CHECK (evidence_ref IS NULL OR evidence_ref ~ '[^[:space:]]'),
  CONSTRAINT v25_residual_debts_reason_nonempty CHECK (reason_code ~ '[^[:space:]]'),
  CONSTRAINT v25_residual_debts_resolved_time CHECK (resolved_at IS NULL OR state = 'resolved')
);

ALTER TABLE v29_exec.v25_residual_debts OWNER TO v29_exec_owner;
COMMENT ON TABLE v29_exec.v25_residual_debts IS 'V25-side residual debt/quarantine evidence. Cordis debt authority remains v29_cordis.debts and references these facts only through ExternalObligation.';
CREATE INDEX v25_residual_debts_execution_idx ON v29_exec.v25_residual_debts (execution_id, attempt);
CREATE INDEX v25_residual_debts_state_idx ON v29_exec.v25_residual_debts (state);

-- Ownership/read-write surface. v29_exec_owner owns and writes V25 ledger
-- tables. ExternalObligationService receives narrow write capability only on
-- obligation and compensation-admission tables. Runtime/audit are read-only.
GRANT SELECT ON ALL TABLES IN SCHEMA v29_exec TO v29_runtime;
GRANT SELECT ON ALL TABLES IN SCHEMA v29_exec TO v29_readonly;
GRANT SELECT ON
  v29_exec.owner_incarnations,
  v29_exec.execution_records,
  v29_exec.dispatch_boundaries,
  v29_exec.outcome_receipts,
  v29_exec.settle_receipts,
  v29_exec.evidence_index,
  v29_exec.execution_input_snapshots,
  v29_exec.v25_residual_debts
TO v29_obligation_service;
GRANT SELECT, INSERT, UPDATE ON
  v29_exec.external_obligations,
  v29_exec.compensation_attempts
TO v29_obligation_service;

ALTER DEFAULT PRIVILEGES FOR ROLE v29_exec_owner IN SCHEMA v29_exec
  REVOKE ALL ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE v29_exec_owner IN SCHEMA v29_exec
  REVOKE ALL ON FUNCTIONS FROM PUBLIC;

COMMIT;
