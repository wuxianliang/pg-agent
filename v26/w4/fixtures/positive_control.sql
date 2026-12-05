-- Positive W4 fixture baseline.  Run after v26/w4/sql/000_load.sql as the
-- database user w4_owner, for example:
--   psql -U w4_owner -XAtq -v ON_ERROR_STOP=1 -f v26/w4/fixtures/positive_control.sql
-- Do not wrap the whole file in one transaction: each runtime SELECT is a
-- separate top-level entrypoint transaction in psql autocommit mode.  This
-- seed is intentionally non-idempotent and uses fixed spike-local identities.

\set ON_ERROR_STOP on

SELECT w4spike.w4ep_register_fiber(
  'fixture-fiber-a',
  NULL,
  'fixture-digest-v1',
  1,
  0
);

SELECT w4spike.w4ep_begin_episode(
  'fixture-fiber-a',
  'fixture-episode-a',
  0
);

-- The batch deliberately uses program order target-b before target-a.  The
-- runtime must lock target-a before target-b while preserving program-order
-- inverse sequence assignment (target-b -> seq 1, target-a -> seq 2).
SELECT w4spike.w4ep_invoke_inverse_write(
  $$[
    {
      "fiber_id":"fixture-fiber-a",
      "episode_id":"fixture-episode-a",
      "effect_id":"fixture-effect-b",
      "effect_version":1,
      "target_key":"fixture-target-b",
      "observed_domain":"fixture-domain",
      "input_hash":"sha256:fixture-input-effect-b",
      "descriptor_digest":"sha256:fixture-desc-effect-b",
      "descriptor_version":1,
      "before_owner_effect_id":"none",
      "before_owner_effect_version":0,
      "before_state":{"value":"before-target-b"},
      "after_state":{"value":"after-target-b"},
      "program_order":1,
      "inverse_kind":"restore_before_state"
    },
    {
      "fiber_id":"fixture-fiber-a",
      "episode_id":"fixture-episode-a",
      "effect_id":"fixture-effect-a",
      "effect_version":1,
      "target_key":"fixture-target-a",
      "observed_domain":"fixture-domain",
      "input_hash":"sha256:fixture-input-effect-a",
      "descriptor_digest":"sha256:fixture-desc-effect-a",
      "descriptor_version":1,
      "before_owner_effect_id":"none",
      "before_owner_effect_version":0,
      "before_state":{"value":"before-target-a"},
      "after_state":{"value":"after-target-a"},
      "program_order":2,
      "inverse_kind":"restore_before_state"
    }
  ]$$::jsonb,
  0
);

SELECT w4spike.w4ep_transition_unloading(
  'fixture-fiber-a',
  'fixture-episode-a',
  0
);
