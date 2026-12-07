-- v26 W7 scratch-only spike schema. spike_only_not_production.
-- One-script scratch load. Not a production catalog or logical-schemas-v2 upgrade.
-- Creates no roles, GRANTs, RLS policies, production executor rights, inverse ledger,
-- inverse replay, or reverse write authority. No external IO occurs in a transaction.
BEGIN;

CREATE SCHEMA w7spike;
COMMENT ON SCHEMA w7spike IS 'spike_only_not_production: disposable W7 scratch schema; no production catalog semantics';

CREATE TABLE w7spike.w7_fiber_pin (
  pin_id text PRIMARY KEY,
  provider_fiber text NOT NULL,
  provider_episode text NOT NULL,
  contract_digest text NOT NULL CHECK (contract_digest ~ '^[0-9a-f]{64}$'),
  artifact_digest text NOT NULL CHECK (artifact_digest ~ '^[0-9a-f]{64}$'),
  epoch bigint NOT NULL CHECK (epoch > 0),
  status text NOT NULL CHECK (status IN ('active','retired')),
  UNIQUE (provider_fiber, provider_episode, contract_digest, artifact_digest, epoch)
);
COMMENT ON TABLE w7spike.w7_fiber_pin IS 'spike_only_not_production: execution-time pin authority; replay MUST NOT read this table';
COMMENT ON COLUMN w7spike.w7_fiber_pin.artifact_digest IS 'Ordered A+B chain artifact-set digest: sha256(canonical_json({artifact_digests:[A,B],schema_version:v26-w7-chain-artifact-set-v1}))';

CREATE TABLE w7spike.w7_effect (
  effect_id text PRIMARY KEY,
  execution_id text NOT NULL UNIQUE,
  attempt integer NOT NULL CHECK (attempt > 0),
  input_hash text NOT NULL CHECK (input_hash ~ '^[0-9a-f]{64}$'),
  outcome_hash text NOT NULL CHECK (outcome_hash ~ '^[0-9a-f]{64}$'),
  pin_id text NOT NULL REFERENCES w7spike.w7_fiber_pin(pin_id),
  state text NOT NULL CHECK (state = 'committed')
);
COMMENT ON TABLE w7spike.w7_effect IS 'spike_only_not_production: exactly one committed effect per execution_id; no inverse effects; duplicate execution_id fails closed';
COMMENT ON COLUMN w7spike.w7_effect.execution_id IS 'Unique chain execution identity; never overwritten or automatically retried';

CREATE TABLE w7spike.w7_receipt (
  receipt_id text PRIMARY KEY,
  effect_id text NOT NULL UNIQUE REFERENCES w7spike.w7_effect(effect_id),
  envelope_sha256 text NOT NULL CHECK (envelope_sha256 ~ '^[0-9a-f]{64}$'),
  output_commitment_contract text NOT NULL,
  envelope jsonb NOT NULL,
  status text NOT NULL CHECK (status = 'committed'),
  CHECK (jsonb_typeof(envelope) = 'object'),
  CHECK (envelope ?& ARRAY['schema_version','authorization_boundary','execution_id','attempt','pin','chain_contract_digest','generation','artifacts','steps','output_commitment_contract','output_sha256','outcome_hash','flags']),
  CHECK (jsonb_typeof(envelope->'pin') = 'object' AND (envelope->'pin') ?& ARRAY['pin_id','provider_fiber','provider_episode','contract_digest','artifact_digest','epoch','status']),
  CHECK (jsonb_typeof(envelope->'generation') = 'object' AND (envelope->'generation') ?& ARRAY['pin_epoch','attempt']),
  CHECK (jsonb_typeof(envelope->'artifacts') = 'array' AND jsonb_array_length(envelope->'artifacts') = 2),
  CHECK ((envelope->'artifacts'->0) ?& ARRAY['role','artifact_digest','fixture_id','identity_record_sha256','component_sha256']),
  CHECK ((envelope->'artifacts'->1) ?& ARRAY['role','artifact_digest','fixture_id','identity_record_sha256','component_sha256']),
  CHECK (jsonb_typeof(envelope->'steps') = 'array' AND jsonb_array_length(envelope->'steps') = 2),
  CHECK ((envelope->'steps'->0) ?& ARRAY['role','store_id','instance_id','input_hex','input_sha256','input_length','output_hex','output_sha256','output_length','raw_guest_outcome']),
  CHECK ((envelope->'steps'->1) ?& ARRAY['role','store_id','instance_id','input_hex','input_sha256','input_length','output_hex','output_sha256','output_length','raw_guest_outcome']),
  CHECK (jsonb_typeof(envelope->'flags') = 'array' AND jsonb_array_length(envelope->'flags') = 4)
);
COMMENT ON TABLE w7spike.w7_receipt IS 'spike_only_not_production: receipt and effect commit atomically; envelope is the sole replay source';
COMMENT ON COLUMN w7spike.w7_receipt.envelope IS 'Flat committed envelope embeds pin, chain contract, ordered artifacts, both raw step inputs/outputs, generation, attempt, engine/store/instance evidence and spike flags; no external mutable state required';
COMMENT ON COLUMN w7spike.w7_receipt.envelope_sha256 IS 'SHA-256 of canonical committed envelope bytes; replay verifies this without reading current pin or registry';

-- Read-only projection, deliberately not a table and not a second authority.
-- It consumes only committed receipt + envelope fields. It does not join the current
-- pin table, artifact registry, wall clock, filesystem, or any external mutable state.
-- DISTINCT keeps the view non-auto-updatable. Replay never executes a guest or writes.
CREATE VIEW w7spike.w7_replay AS
SELECT DISTINCT
  receipt_id,
  effect_id,
  envelope_sha256,
  output_commitment_contract,
  envelope->>'execution_id' AS execution_id,
  (envelope->>'attempt')::integer AS attempt,
  envelope->'generation' AS generation,
  envelope->'pin' AS pin_identity,
  envelope->'chain_contract_digest' AS chain_contract_digest,
  envelope->'artifacts' AS artifact_identities,
  envelope->'steps' AS step_evidence,
  envelope->>'output_sha256' AS output_sha256,
  envelope->>'outcome_hash' AS outcome_hash,
  envelope->'flags' AS flags,
  envelope AS envelope
FROM w7spike.w7_receipt
WHERE status = 'committed';
COMMENT ON VIEW w7spike.w7_replay IS 'spike_only_not_production: read-only committed receipt+envelope projection only; no current pin/registry reads, guest execution, duplicate effects, inverse ledger, or inverse replay';

-- W4/W5 inverse-ledger and inverse-replay semantics are intentionally absent.
COMMIT;
