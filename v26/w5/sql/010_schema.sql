-- v26 W5 Lane A scratch-only physical binding for PG-native retirement.
-- This is a spike fixture/control surface, not production schema.  Tables are
-- deliberately small and static-SQL friendly; no triggers, rules, foreign-key
-- cascades, or updatable views are used.

CREATE SCHEMA w5spike AUTHORIZATION w5_catalog_owner;
CREATE SCHEMA w5public AUTHORIZATION w5_catalog_owner;

SET ROLE w5_catalog_owner;

CREATE TABLE w5spike.cordis_authority (
  authority_scope text PRIMARY KEY CHECK (authority_scope = 'w5-spike-cordis'),
  creation_note text NOT NULL
);

CREATE TABLE w5spike.episode (
  fiber_id text NOT NULL,
  episode_id text NOT NULL,
  lifecycle_state text NOT NULL CHECK (lifecycle_state IN ('Active','Unloading','Closed')),
  retire_requested boolean NOT NULL DEFAULT false,
  inverse_intake_sealed boolean NOT NULL DEFAULT false,
  committed_view_digest text NOT NULL,
  outcome jsonb,
  episode_version bigint NOT NULL CHECK (episode_version >= 0),
  current_fencing_token bigint NOT NULL DEFAULT 1 CHECK (current_fencing_token > 0),
  close_receipt_id text,
  PRIMARY KEY (fiber_id, episode_id)
);

CREATE TABLE w5spike.effect_target (
  target_key text PRIMARY KEY CHECK (target_key ~ '^[A-Za-z0-9_.:/-]+$'),
  owner_effect_id text NOT NULL,
  owner_effect_version bigint NOT NULL CHECK (owner_effect_version >= 0),
  payload_state jsonb NOT NULL,
  target_version bigint NOT NULL CHECK (target_version >= 0)
);

CREATE TABLE w5spike.inverse_ledger (
  fiber_id text NOT NULL,
  episode_id text NOT NULL,
  seq bigint NOT NULL CHECK (seq > 0),
  effect_id text NOT NULL,
  effect_version bigint NOT NULL CHECK (effect_version >= 0),
  input_hash text NOT NULL,
  descriptor_digest text NOT NULL,
  inverse_kind text NOT NULL CHECK (inverse_kind IN ('pg_native_restore','external_fake')),
  status text NOT NULL CHECK (status IN ('pending','consumed','inverse_failed')),
  target_keys jsonb NOT NULL,
  observed_domain_digest text NOT NULL CHECK (observed_domain_digest ~ '^[0-9a-f]{64}$'),
  restore_state jsonb NOT NULL,
  failure_code text,
  diagnostic jsonb NOT NULL DEFAULT '{}'::jsonb,
  consumed_receipt_id text,
  settlement jsonb,
  interpreter_invocations bigint NOT NULL DEFAULT 0 CHECK (interpreter_invocations >= 0),
  PRIMARY KEY (fiber_id, episode_id, seq)
);

CREATE TABLE w5spike.receipt_journal (
  receipt_id text PRIMARY KEY,
  fiber_id text NOT NULL,
  episode_id text NOT NULL,
  step_key text NOT NULL,
  input_hash text NOT NULL,
  receipt_kind text NOT NULL CHECK (receipt_kind IN ('retirement','defer','diagnostic','final_close','compensation_control','compensation_settle','compensation_reconcile')),
  diagnostic jsonb NOT NULL DEFAULT '{}'::jsonb,
  txid bigint NOT NULL DEFAULT txid_current()
);

CREATE TABLE w5spike.lifecycle_progress (
  fiber_id text NOT NULL,
  episode_id text NOT NULL,
  progress_index bigint NOT NULL,
  tx_kind text NOT NULL CHECK (tx_kind IN ('RetirementTx','LifecycleTx','CompensationIntentTx','CompensationControlTx','CompensationSettleTx','ReconcileTx')),
  step_key text NOT NULL,
  result text NOT NULL CHECK (result IN ('advance','no-advance')),
  receipt_id text,
  observed_fact jsonb NOT NULL DEFAULT '{}'::jsonb,
  txid bigint NOT NULL DEFAULT txid_current(),
  PRIMARY KEY (fiber_id, episode_id, progress_index)
);

CREATE TABLE w5spike.inverse_probe_event (
  probe_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  fiber_id text NOT NULL,
  episode_id text NOT NULL,
  inverse_seq bigint,
  event_kind text NOT NULL,
  payload jsonb NOT NULL DEFAULT '{}'::jsonb,
  txid bigint NOT NULL DEFAULT txid_current()
);

-- Minimal scan carriers only.  Lane A1 does not implement the
-- CompensationSpan control chain; these rows exist so the seal-or-defer scan
-- and final-close debt reread have a physical fixture-controlled surface.
CREATE TABLE w5spike.acquire_intent (
  execution_id text NOT NULL,
  attempt integer NOT NULL CHECK (attempt > 0),
  fiber_id text NOT NULL,
  episode_id text NOT NULL,
  idempotency_key text NOT NULL,
  input_hash text NOT NULL,
  fencing_token bigint NOT NULL,
  settlement_status text NOT NULL CHECK (settlement_status IN ('planned','claimed','dispatched','unknown','settled','not_sent')),
  evidence jsonb NOT NULL DEFAULT '{}'::jsonb,
  PRIMARY KEY (execution_id, attempt)
);

CREATE TABLE w5spike.compensation_intent (
  execution_id text NOT NULL,
  attempt integer NOT NULL CHECK (attempt > 0),
  fiber_id text NOT NULL,
  episode_id text NOT NULL,
  inverse_seq bigint NOT NULL,
  idempotency_key text NOT NULL,
  input_hash text NOT NULL,
  fencing_token bigint NOT NULL,
  compensation_status text NOT NULL CHECK (compensation_status IN ('planned','claimed','dispatched','unknown','settled','failed','not_sent')),
  evidence jsonb NOT NULL DEFAULT '{}'::jsonb,
  evidence_ref text NOT NULL DEFAULT '',
  external_condition_id text NOT NULL DEFAULT '',
  condition_digest text NOT NULL DEFAULT '',
  outbound_digest text NOT NULL DEFAULT '',
  PRIMARY KEY (execution_id, attempt)
);

CREATE TABLE w5spike.compensation_debt (
  fiber_id text NOT NULL,
  episode_id text NOT NULL,
  inverse_seq bigint NOT NULL,
  debt_kind text NOT NULL CHECK (debt_kind IN ('compensation_failed','unknown')),
  status text NOT NULL CHECK (status IN ('unresolved','resolved')),
  detail jsonb NOT NULL DEFAULT '{}'::jsonb,
  PRIMARY KEY (fiber_id, episode_id, inverse_seq, debt_kind)
);

-- CompensationSpan scratch audit/projection carriers.  They record control
-- facts only; none of them is proof of real external execution.
CREATE TABLE w5spike.compensation_control_event (
  control_event_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  fiber_id text NOT NULL,
  episode_id text NOT NULL,
  inverse_seq bigint NOT NULL,
  execution_id text NOT NULL,
  attempt integer NOT NULL,
  event_kind text NOT NULL,
  payload jsonb NOT NULL DEFAULT '{}'::jsonb,
  txid bigint NOT NULL DEFAULT txid_current()
);

CREATE TABLE w5spike.compensation_peer_evidence (
  receipt_id text PRIMARY KEY,
  fiber_id text NOT NULL,
  episode_id text NOT NULL,
  inverse_seq bigint NOT NULL,
  execution_id text NOT NULL,
  attempt integer NOT NULL,
  idempotency_key text NOT NULL,
  input_hash text NOT NULL,
  fencing_token bigint NOT NULL,
  condition_digest text NOT NULL,
  external_condition_id text NOT NULL,
  scripted_outcome text NOT NULL CHECK (scripted_outcome IN ('conditional_success','conditional_rejected','explicit_failure','unknown','stale_fence_rejected')),
  fake_invocation_index bigint NOT NULL CHECK (fake_invocation_index >= 0),
  no_new_effect_log_position bigint NOT NULL CHECK (no_new_effect_log_position >= 0),
  evidence_origin text NOT NULL CHECK (evidence_origin = 'fake_executor_spike'),
  raw_receipt jsonb NOT NULL,
  txid bigint NOT NULL DEFAULT txid_current()
);

CREATE TABLE w5spike.compensation_local_projection (
  fiber_id text NOT NULL,
  episode_id text NOT NULL,
  inverse_seq bigint NOT NULL,
  execution_id text NOT NULL,
  attempt integer NOT NULL,
  receipt_id text NOT NULL,
  projection jsonb NOT NULL,
  adopted_original_settlement boolean NOT NULL,
  txid bigint NOT NULL DEFAULT txid_current(),
  PRIMARY KEY (fiber_id, episode_id, inverse_seq, execution_id, attempt, adopted_original_settlement)
);

CREATE TABLE w5spike.compensation_degraded_projection (
  fiber_id text NOT NULL,
  episode_id text NOT NULL,
  inverse_seq bigint NOT NULL,
  execution_id text NOT NULL,
  attempt integer NOT NULL,
  degraded_kind text NOT NULL CHECK (degraded_kind = 'compensated_unknown'),
  projection_only boolean NOT NULL CHECK (projection_only),
  evidence_origin text NOT NULL CHECK (evidence_origin = 'fixture_injected'),
  detail jsonb NOT NULL DEFAULT '{}'::jsonb,
  PRIMARY KEY (fiber_id, episode_id, inverse_seq, execution_id, attempt, degraded_kind)
);

-- Q3/MISS-12/13 scratch-only fixture carriers.  They are intentionally named
-- as fixtures and are not production StepCheckpoint/AdmissionState/PinC/CAD
-- control-plane schema.
CREATE TABLE w5spike.w5_fixture_pinc_rely (
  consumer_fiber text NOT NULL,
  consumer_episode text NOT NULL,
  key text NOT NULL,
  provider_fiber text NOT NULL,
  provider_episode text NOT NULL,
  pin_id text PRIMARY KEY,
  contract_digest text NOT NULL,
  relied boolean NOT NULL,
  status text NOT NULL CHECK (status IN ('captured','valid','invalid','released')),
  pinned_payload jsonb,
  pinned_committed_view_digest text
);

CREATE TABLE w5spike.w5_fixture_admission_snapshot (
  consumer_fiber text NOT NULL,
  consumer_episode text NOT NULL,
  key text NOT NULL,
  provider_fiber text NOT NULL,
  provider_episode text NOT NULL,
  contract_digest text NOT NULL,
  caller_target_equals_committed_view boolean NOT NULL,
  caller_omega_digest text NOT NULL,
  captured_pin_valid boolean NOT NULL,
  captured_pin_digest text NOT NULL,
  provider_lifecycle text NOT NULL,
  retire_requested boolean NOT NULL,
  inverse_intake_sealed boolean NOT NULL,
  op_class text NOT NULL,
  snapshot_id text PRIMARY KEY,
  admission_decision text NOT NULL,
  rejection_class text,
  txid bigint NOT NULL DEFAULT txid_current()
);

CREATE TABLE w5spike.w5_fixture_step_checkpoint (
  step_id text PRIMARY KEY,
  consumer_fiber text NOT NULL,
  consumer_episode text NOT NULL,
  pin_id text NOT NULL,
  state text NOT NULL CHECK (state IN ('admitted','in_flight','settled','aborted'))
);

CREATE TABLE w5spike.w5_fixture_lifecycle_progress (
  fiber_id text NOT NULL,
  episode_id text NOT NULL,
  last_consumed_seq bigint NOT NULL DEFAULT 0,
  close_state text NOT NULL CHECK (close_state IN ('open','blocked','closed')),
  PRIMARY KEY (fiber_id, episode_id)
);

INSERT INTO w5spike.cordis_authority (authority_scope, creation_note)
VALUES ('w5-spike-cordis', 'v26 W5 Lane A scratch-only singleton authority row; not production');

-- Approved ordinary projection.  It intentionally exposes only episode-level
-- public state/final outcome, never inverse positions, target payloads,
-- progress counters, debt diagnostics, or receipt chains.  DISTINCT makes the
-- view non-updatable even though episode rows are already unique.
CREATE VIEW w5public.episode_status AS
SELECT DISTINCT
  e.fiber_id,
  e.episode_id,
  e.lifecycle_state AS visible_state,
  CASE WHEN e.lifecycle_state = 'Closed' THEN e.outcome ELSE NULL::jsonb END AS final_outcome
FROM w5spike.episode AS e;

RESET ROLE;
