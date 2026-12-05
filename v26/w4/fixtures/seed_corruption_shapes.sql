-- Optional positional-corruption seed shapes. They intentionally violate the
-- inverse-consumption success invariant so the runtime must return zero-delta
-- CORRUPT_STOP. Load after seed_baseline.sql in a scratch database if manual
-- corruption evidence is needed. These rows use separate episodes to keep the
-- healthy gap roster intact.

SET ROLE w4_catalog_owner;
SET search_path = w4spike, pg_catalog;

INSERT INTO episode (fiber_id,episode_id,lifecycle_state,committed_view_digest,outcome,inverse_intake_sealed,episode_version)
VALUES
  ('fx-fiber-gap','fx-episode-consumed-below','Unloading','sha256:fx-view-corrupt',NULL,false,1),
  ('fx-fiber-gap','fx-episode-duplicate-identity','Unloading','sha256:fx-view-corrupt',NULL,false,1)
ON CONFLICT (fiber_id,episode_id) DO NOTHING;

-- Position 1 remains pending while the lower positional row is consumed. The
-- exact positional prefix is empty, so the lower consumed row is corruption.
INSERT INTO inverse_ledger (
  fiber_id,episode_id,seq,effect_id,effect_version,target_key,observed_domain,
  input_hash,descriptor_digest,descriptor_version,before_owner_effect_id,
  before_owner_effect_version,before_state,inverse_kind,status,diagnostic,consumed_receipt_id
) VALUES
  ('fx-fiber-gap','fx-episode-consumed-below',30,'fx-corrupt-effect-head',1,'fx-target-head','fx-domain','sha256:fx-corrupt-input-head','sha256:fx-corrupt-descriptor-head',1,'none',0,'{}'::jsonb,'restore_before_state','pending','{}'::jsonb,NULL),
  ('fx-fiber-gap','fx-episode-consumed-below',20,'fx-corrupt-effect-lower',1,'fx-target-lower','fx-domain','sha256:fx-corrupt-input-lower','sha256:fx-corrupt-descriptor-lower',1,'none',0,'{}'::jsonb,'restore_before_state','consumed','{}'::jsonb,'fx-corrupt-receipt')
ON CONFLICT (fiber_id,episode_id,seq) DO NOTHING;

-- Duplicate (effect_id,effect_version) across distinct sequence values. The
-- duplicate itself is structural corruption even if both rows are pending.
INSERT INTO inverse_ledger (
  fiber_id,episode_id,seq,effect_id,effect_version,target_key,observed_domain,
  input_hash,descriptor_digest,descriptor_version,before_owner_effect_id,
  before_owner_effect_version,before_state,inverse_kind,status,diagnostic
) VALUES
  ('fx-fiber-gap','fx-episode-duplicate-identity',30,'fx-duplicate-effect',1,'fx-target-head','fx-domain','sha256:fx-dup-input-a','sha256:fx-dup-descriptor-a',1,'none',0,'{}'::jsonb,'restore_before_state','pending','{}'::jsonb),
  ('fx-fiber-gap','fx-episode-duplicate-identity',20,'fx-duplicate-effect',1,'fx-target-lower','fx-domain','sha256:fx-dup-input-b','sha256:fx-dup-descriptor-b',1,'none',0,'{}'::jsonb,'restore_before_state','pending','{}'::jsonb)
ON CONFLICT (fiber_id,episode_id,seq) DO NOTHING;

RESET ROLE;
