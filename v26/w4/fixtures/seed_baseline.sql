-- Optional deterministic fixture seed for manual W4 inverse-matrix work.
-- Load only after all v26/w4/sql files in a scratch database. Runtime tables
-- have deliberately no foreign keys, so direct fixture rows are legal evidence
-- setup, not production writes. The sibling harness normally creates healthy
-- rows through runtime entrypoints and then uses w4fx_* corruption functions;
-- this file is a human-readable deterministic alternative.

SET ROLE w4_catalog_owner;
SET search_path = w4spike, pg_catalog;

INSERT INTO fiber_registry (fiber_id,parent_fiber_id,retired,target_digest,target_version)
VALUES ('fx-fiber-gap',NULL,false,'sha256:fx-target-v1',1)
ON CONFLICT (fiber_id) DO NOTHING;

INSERT INTO episode (fiber_id,episode_id,lifecycle_state,committed_view_digest,outcome,inverse_intake_sealed,episode_version)
VALUES ('fx-fiber-gap','fx-episode-gap','Unloading','sha256:fx-view-v1',NULL,false,2)
ON CONFLICT (fiber_id,episode_id) DO NOTHING;

INSERT INTO effect_target (target_key,observed_domain,owner_effect_id,owner_effect_version,payload_state,target_version)
VALUES
  ('fx-target-head','fx-domain','fx-effect-head',1,'{"value":"after-head"}'::jsonb,2),
  ('fx-target-lower','fx-domain','fx-effect-lower',1,'{"value":"after-lower"}'::jsonb,2)
ON CONFLICT (target_key) DO NOTHING;

-- Deliberately non-contiguous sequence values: 30 and 20. Positional order is
-- seq DESC; no arithmetic contiguity or maximum-sequence semantics is implied.
INSERT INTO inverse_ledger (
  fiber_id,episode_id,seq,effect_id,effect_version,target_key,observed_domain,
  input_hash,descriptor_digest,descriptor_version,before_owner_effect_id,
  before_owner_effect_version,before_state,inverse_kind,status,diagnostic
) VALUES
  ('fx-fiber-gap','fx-episode-gap',30,'fx-effect-head',1,'fx-target-head','fx-domain','sha256:fx-input-head','sha256:fx-descriptor-head',1,'none',0,'{"value":"before-head"}'::jsonb,'restore_before_state','pending','{}'::jsonb),
  ('fx-fiber-gap','fx-episode-gap',20,'fx-effect-lower',1,'fx-target-lower','fx-domain','sha256:fx-input-lower','sha256:fx-descriptor-lower',1,'none',0,'{"value":"before-lower"}'::jsonb,'restore_before_state','pending','{}'::jsonb)
ON CONFLICT (fiber_id,episode_id,seq) DO NOTHING;

RESET ROLE;
