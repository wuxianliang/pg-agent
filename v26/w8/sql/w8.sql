-- v26 W8 scratch-only spike schema. spike_only_not_production.
-- One-script scratch load. Not a production catalog or logical-schemas-v2 upgrade.
-- No roles, GRANTs, RLS policies, production executor rights, network/provider IO,
-- DuckDB access, or external IO-in-transaction behavior are created here.
BEGIN;

CREATE SCHEMA w8spike;
COMMENT ON SCHEMA w8spike IS 'spike_only_not_production: disposable W8 crash-matrix scratch schema; no production catalog semantics';

-- B4: scratch authority row — one serialization point per fiber; the first lock
-- in the contract transaction tree for execution/retirement/dispatch/settle/reconcile/close.
CREATE TABLE w8spike.w8_authority (
  fiber_id text PRIMARY KEY,
  authority_digest text NOT NULL,
  current_fencing_token integer NOT NULL CHECK (current_fencing_token > 0),
  detail_json jsonb NOT NULL
);
COMMENT ON TABLE w8spike.w8_authority IS 'spike_only_not_production: per-fiber serialization row; authority FOR UPDATE is always the first lock';

-- pin authority (aligned with W7: epoch>0, status active|retired)
CREATE TABLE w8spike.w8_fiber_pin (
  pin_id text PRIMARY KEY,
  fiber_id text NOT NULL, episode_id text NOT NULL,
  contract_digest text NOT NULL, artifact_set_digest text NOT NULL,
  epoch integer NOT NULL CHECK (epoch > 0),
  status text NOT NULL CHECK (status IN ('active','retired')),
  UNIQUE (fiber_id, episode_id, contract_digest, artifact_set_digest, epoch)
);
COMMENT ON TABLE w8spike.w8_fiber_pin IS 'spike_only_not_production: execution-time pin authority fixture surface; not a replay authority';

-- episode/retirement state (aligned with W5: no Retired state; seal explicit)
CREATE TABLE w8spike.w8_episode (
  fiber_id text NOT NULL, episode_id text NOT NULL,
  state text NOT NULL CHECK (state IN ('Active','Unloading','Closed')),
  inverse_intake_sealed boolean NOT NULL DEFAULT false,
  inverse_count integer NOT NULL CHECK (inverse_count >= 0),
  consumed_prefix integer NOT NULL DEFAULT 0 CHECK (consumed_prefix >= 0),
  retire_requested boolean NOT NULL DEFAULT false,
  close_receipt_id text,
  PRIMARY KEY (fiber_id, episode_id)
);
COMMENT ON TABLE w8spike.w8_episode IS 'spike_only_not_production: episode lifecycle and descending retirement prefix counter; no Retired state';

-- Atomic execution unit: effect + receipt + inverse rows commit in one transaction.
CREATE TABLE w8spike.w8_effect (
  effect_id text PRIMARY KEY,
  execution_id text NOT NULL,
  attempt integer NOT NULL CHECK (attempt > 0),
  step_key text NOT NULL,
  fiber_id text NOT NULL, episode_id text NOT NULL,
  input_hash text NOT NULL,
  state text NOT NULL CHECK (state IN ('committed')),
  payload_json jsonb NOT NULL,
  UNIQUE (execution_id, attempt),
  UNIQUE (step_key)
);
COMMENT ON TABLE w8spike.w8_effect IS 'spike_only_not_production: committed outcome identity; step_key and execution attempt uniqueness are duplicate-effect negative evidence';

CREATE TABLE w8spike.w8_receipt (
  receipt_id text PRIMARY KEY,
  effect_id text NOT NULL REFERENCES w8spike.w8_effect(effect_id),
  execution_id text NOT NULL, attempt integer NOT NULL,
  envelope_sha256 text NOT NULL, envelope jsonb NOT NULL,
  status text NOT NULL CHECK (status IN ('committed'))
);
COMMENT ON TABLE w8spike.w8_receipt IS 'spike_only_not_production: committed receipt envelope; commits atomically with its effect and inverse rows';

-- inverse ledger: seq is assigned forward in program order (1..n).
-- Sealed retirement consumes ORDER BY seq DESC (TB4.9): x[1]=seq n, x[2]=seq n-1, ..., x[n]=seq 1.
-- PostgreSQL permits only one PRIMARY KEY. The plan requires both global inverse_id
-- identity and the composite ordinal identity, so the composite ordinal key is PRIMARY
-- and inverse_id is constrained UNIQUE; this preserves both uniqueness semantics and
-- the compensation-intent foreign-key target.
CREATE TABLE w8spike.w8_inverse (
  fiber_id text NOT NULL, episode_id text NOT NULL, seq integer NOT NULL CHECK (seq > 0),
  inverse_id text NOT NULL,
  execution_id text NOT NULL, attempt integer NOT NULL,
  effect_id text NOT NULL REFERENCES w8spike.w8_effect(effect_id),
  spec_digest text NOT NULL, spec_json jsonb NOT NULL,
  status text NOT NULL CHECK (status IN ('pending','consumed','inverse_failed')),
  settlement_json jsonb,
  consumed_in_tx text,
  PRIMARY KEY (fiber_id, episode_id, seq),
  UNIQUE (inverse_id)
);
COMMENT ON TABLE w8spike.w8_inverse IS 'spike_only_not_production: inverse ledger; program-order seq forward, sealed retirement strictly descending by seq';

-- retirement/compensation audit: one row per retirement transaction; xid is observer evidence.
CREATE TABLE w8spike.w8_retire_journal (
  retire_tx_id text PRIMARY KEY,
  fiber_id text NOT NULL, episode_id text NOT NULL, seq integer NOT NULL,
  outcome text NOT NULL CHECK (outcome IN ('consumed','inverse_failed','blocked_debt','blocked_unsealed','blocked_out_of_order')),
  pg_xid bigint,
  lock_order_json jsonb,
  detail_json jsonb NOT NULL
);
COMMENT ON TABLE w8spike.w8_retire_journal IS 'spike_only_not_production: audit of retirement transaction outcomes and runtime lock order';

-- B1: compensation intent lifecycle (aligned with W5 planned→claimed→dispatched→settled)
CREATE TABLE w8spike.w8_compensation_intent (
  intent_id text PRIMARY KEY,
  fiber_id text NOT NULL, episode_id text NOT NULL, seq integer NOT NULL,
  inverse_id text NOT NULL REFERENCES w8spike.w8_inverse(inverse_id),
  execution_id text NOT NULL, attempt integer NOT NULL,
  status text NOT NULL CHECK (status IN ('planned','claimed','dispatched','settled','failed','unknown')),
  outbound_digest text,
  spec_digest text NOT NULL, spec_json jsonb NOT NULL,
  UNIQUE (fiber_id, episode_id, seq, execution_id, attempt)
);
COMMENT ON TABLE w8spike.w8_compensation_intent IS 'spike_only_not_production: durable compensation intent lifecycle; committed DISPATCHED is the send authorization boundary';

-- B1: control event journal; digest chain supports continuation revalidation.
CREATE TABLE w8spike.w8_control_journal (
  event_id text PRIMARY KEY,
  intent_id text NOT NULL REFERENCES w8spike.w8_compensation_intent(intent_id),
  event_kind text NOT NULL CHECK (event_kind IN ('intent_planned','control_claimed','control_dispatched','control_settled','control_blocked')),
  pg_xid bigint,
  event_digest text NOT NULL,
  detail_json jsonb NOT NULL
);
COMMENT ON TABLE w8spike.w8_control_journal IS 'spike_only_not_production: compensation control event audit with deterministic digest-chain evidence';

-- compensation debt: materialized evidence that unknown/failed compensation is not automatically retried.
CREATE TABLE w8spike.w8_compensation_debt (
  debt_id text PRIMARY KEY,
  fiber_id text NOT NULL, episode_id text NOT NULL, seq integer NOT NULL,
  debt_kind text NOT NULL CHECK (debt_kind IN ('unknown','failed')),
  status text NOT NULL CHECK (status IN ('unresolved','resolved')),
  detail_json jsonb NOT NULL
);
COMMENT ON TABLE w8spike.w8_compensation_debt IS 'spike_only_not_production: unresolved unknown/failed compensation blocks suffix/close; never silently skipped';

-- reconciliation decision audit: one row per reconcile; decision never denotes auto-retry.
CREATE TABLE w8spike.w8_reconcile_journal (
  reconcile_id text PRIMARY KEY,
  execution_id text NOT NULL, attempt integer NOT NULL,
  decision text NOT NULL CHECK (decision IN ('adopt_committed','not_committed_clean_retry','unknown_blocked','idempotency_conflict')),
  basis_json jsonb NOT NULL,
  lock_order_json jsonb,
  decided_in_tx text
);
COMMENT ON TABLE w8spike.w8_reconcile_journal IS 'spike_only_not_production: authority-first reconciliation decisions including typed idempotency_conflict';

COMMIT;
