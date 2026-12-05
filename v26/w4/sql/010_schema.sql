-- v26 W4 spike-only physical binding.  This is deliberately not the
-- production composition-plane schema.  Lock-critical tables have no foreign
-- keys, triggers, rules, or updatable views so PostgreSQL cannot introduce
-- implicit FOR KEY SHARE edges that would pollute the W4 lock attribution.

CREATE SCHEMA w4spike AUTHORIZATION w4_catalog_owner;
CREATE SCHEMA w4public AUTHORIZATION w4_catalog_owner;

SET ROLE w4_catalog_owner;

CREATE TABLE w4spike.cordis_authority (
  authority_scope text PRIMARY KEY CHECK (authority_scope = 'w4-spike-cordis'),
  creation_note text NOT NULL
);

CREATE TABLE w4spike.fiber_registry (
  fiber_id text PRIMARY KEY,
  parent_fiber_id text,
  retired boolean NOT NULL DEFAULT false,
  target_digest text NOT NULL,
  target_version bigint NOT NULL
);

CREATE TABLE w4spike.episode (
  fiber_id text NOT NULL,
  episode_id text NOT NULL,
  lifecycle_state text NOT NULL CHECK (lifecycle_state IN ('Active','Unloading','Closed','Retired')),
  committed_view_digest text NOT NULL,
  outcome jsonb,
  inverse_intake_sealed boolean NOT NULL DEFAULT false,
  episode_version bigint NOT NULL,
  PRIMARY KEY (fiber_id, episode_id)
);

CREATE TABLE w4spike.effect_target (
  target_key text PRIMARY KEY,
  observed_domain text NOT NULL,
  owner_effect_id text NOT NULL,
  owner_effect_version bigint NOT NULL,
  payload_state jsonb NOT NULL,
  target_version bigint NOT NULL
);

CREATE TABLE w4spike.effect_journal (
  effect_id text NOT NULL,
  effect_version bigint NOT NULL,
  fiber_id text NOT NULL,
  episode_id text NOT NULL,
  target_key text NOT NULL,
  observed_domain text NOT NULL,
  input_hash text NOT NULL,
  descriptor_digest text NOT NULL,
  before_owner_effect_id text NOT NULL,
  before_owner_effect_version bigint NOT NULL,
  before_state jsonb NOT NULL,
  after_state jsonb NOT NULL,
  program_order integer NOT NULL,
  PRIMARY KEY (effect_id, effect_version)
);

CREATE TABLE w4spike.inverse_ledger (
  fiber_id text NOT NULL,
  episode_id text NOT NULL,
  seq bigint NOT NULL,
  effect_id text NOT NULL,
  effect_version bigint NOT NULL,
  target_key text NOT NULL,
  observed_domain text NOT NULL,
  input_hash text NOT NULL,
  descriptor_digest text NOT NULL,
  descriptor_version bigint NOT NULL,
  before_owner_effect_id text NOT NULL,
  before_owner_effect_version bigint NOT NULL,
  before_state jsonb NOT NULL,
  inverse_kind text NOT NULL CHECK (inverse_kind IN ('restore_before_state')),
  status text NOT NULL CHECK (status IN ('pending','consumed','inverse_failed','compensated_unknown')),
  failure_code text,
  diagnostic jsonb NOT NULL DEFAULT '{}'::jsonb,
  consumed_receipt_id text,
  PRIMARY KEY (fiber_id, episode_id, seq)
);

CREATE TABLE w4spike.lifecycle_progress (
  fiber_id text NOT NULL,
  episode_id text NOT NULL,
  progress_index bigint NOT NULL,
  rule_id text NOT NULL,
  tx_kind text NOT NULL CHECK (tx_kind IN ('LifecycleTx','InvokeRootTx','ProcessIntentTx','CompensationIntentTx','RetirementTx','FixtureControl')),
  step_key text NOT NULL,
  result text NOT NULL CHECK (result IN ('advance','no-advance')),
  receipt_id text,
  observed_fact jsonb NOT NULL DEFAULT '{}'::jsonb,
  PRIMARY KEY (fiber_id, episode_id, progress_index)
);

CREATE TABLE w4spike.receipt_journal (
  receipt_id text PRIMARY KEY,
  fiber_id text NOT NULL,
  episode_id text NOT NULL,
  step_key text NOT NULL,
  input_hash text NOT NULL,
  receipt_kind text NOT NULL CHECK (receipt_kind IN ('lifecycle','root','compensation','defer','diagnostic')),
  diagnostic jsonb NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE w4spike.acquire_intent (
  execution_id text NOT NULL,
  attempt integer NOT NULL,
  fiber_id text NOT NULL,
  episode_id text NOT NULL,
  idempotency_key text NOT NULL,
  input_hash text NOT NULL,
  fencing_token bigint NOT NULL,
  settlement_status text NOT NULL CHECK (settlement_status IN ('planned','claimed','dispatched','unknown','settled','not_sent')),
  evidence jsonb NOT NULL DEFAULT '{}'::jsonb,
  PRIMARY KEY (execution_id, attempt)
);

CREATE TABLE w4spike.compensation_intent (
  execution_id text NOT NULL,
  attempt integer NOT NULL,
  fiber_id text NOT NULL,
  episode_id text NOT NULL,
  inverse_seq bigint NOT NULL,
  idempotency_key text NOT NULL,
  input_hash text NOT NULL,
  fencing_token bigint NOT NULL,
  compensation_status text NOT NULL CHECK (compensation_status IN ('planned','claimed','dispatched','unknown','settled','not_sent')),
  evidence jsonb NOT NULL DEFAULT '{}'::jsonb,
  PRIMARY KEY (execution_id, attempt)
);

CREATE SEQUENCE w4spike.inverse_seq;

INSERT INTO w4spike.cordis_authority (authority_scope, creation_note)
VALUES ('w4-spike-cordis', 'v26 W4 spike-only singleton authority row; not production');

-- DISTINCT is intentional: episode rows are already unique through their primary
-- key, and the set-distinct view is not an automatically updatable simple view.
CREATE VIEW w4public.episode_status AS
SELECT DISTINCT
  e.fiber_id,
  e.episode_id,
  e.lifecycle_state AS visible_state,
  CASE WHEN e.lifecycle_state IN ('Closed','Retired') THEN e.outcome ELSE NULL::jsonb END AS final_outcome
FROM w4spike.episode AS e;

RESET ROLE;
