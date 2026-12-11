-- V29 G0 contract reference SQL — candidate / not owner-approved.
-- NOT an executable G1 migration. Do not load this file as-is.
-- Migration: 0005_runtime_projection
-- Required coverage: v29_obs projection/outbox. Must not contain authoritative
-- SessionBinding or Request objects.
--
-- Marker rule: the real migration orchestrator must insert this migration's
-- v29_migrations.schema_migrations row in the same transaction as the DDL.

BEGIN;

CREATE SCHEMA v29_obs AUTHORIZATION v29_runtime;

REVOKE ALL ON SCHEMA v29_obs FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA v29_obs TO v29_migration_admin;
GRANT USAGE ON SCHEMA v29_obs TO v29_readonly;

CREATE TABLE v29_obs.event_projection (
  global_seq bigint NOT NULL,
  event_id uuid NOT NULL,
  entity_type text NOT NULL,
  entity_id uuid NOT NULL,
  entity_seq bigint NOT NULL,
  event_kind text NOT NULL,
  payload jsonb NOT NULL,
  payload_digest text NOT NULL,
  projected_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT event_projection_pkey PRIMARY KEY (global_seq),
  CONSTRAINT event_projection_event_unique UNIQUE (event_id),
  CONSTRAINT event_projection_entity_order_unique UNIQUE (entity_type, entity_id, entity_seq),
  CONSTRAINT event_projection_global_seq_positive CHECK (global_seq >= 1),
  CONSTRAINT event_projection_entity_seq_positive CHECK (entity_seq >= 1),
  CONSTRAINT event_projection_payload_object CHECK (jsonb_typeof(payload) = 'object'),
  CONSTRAINT event_projection_payload_digest_sha256_hex CHECK (payload_digest ~ '^[0-9a-f]{64}$')
);

ALTER TABLE v29_obs.event_projection OWNER TO v29_runtime;
COMMENT ON TABLE v29_obs.event_projection IS 'Rebuildable projection of v29_cordis.events for reads. It is never the event-sequence or cursor authority and cannot decide command legality.';
CREATE INDEX event_projection_entity_idx ON v29_obs.event_projection (entity_type, entity_id, entity_seq);

CREATE TABLE v29_obs.run_projection (
  run_id uuid NOT NULL,
  session_id uuid,
  binding_generation bigint,
  registration_generation bigint NOT NULL,
  epoch_no bigint NOT NULL,
  revision bigint NOT NULL,
  status text NOT NULL,
  waiting_interaction_id uuid,
  snapshot_digest text NOT NULL,
  projection_digest text NOT NULL,
  projected_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT run_projection_pkey PRIMARY KEY (run_id),
  CONSTRAINT run_projection_binding_generation_positive CHECK (binding_generation IS NULL OR binding_generation >= 1),
  CONSTRAINT run_projection_registration_generation_positive CHECK (registration_generation >= 1),
  CONSTRAINT run_projection_epoch_positive CHECK (epoch_no >= 1),
  CONSTRAINT run_projection_revision_positive CHECK (revision >= 1),
  CONSTRAINT run_projection_status_closed CHECK (status IN ('running', 'waiting_interaction', 'awaiting_reconciliation', 'blocked_unknown', 'compensating', 'terminal_success', 'terminal_failure', 'terminal_cancelled', 'terminal_blocked')),
  CONSTRAINT run_projection_snapshot_digest_sha256_hex CHECK (snapshot_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT run_projection_digest_sha256_hex CHECK (projection_digest ~ '^[0-9a-f]{64}$')
);

ALTER TABLE v29_obs.run_projection OWNER TO v29_runtime;
COMMENT ON TABLE v29_obs.run_projection IS 'Rebuildable runtime projection for poll/wait snapshots. Session identity and binding generation are copies for read shape only; v29_cordis.session_bindings remains the sole binding authority.';
CREATE INDEX run_projection_session_idx ON v29_obs.run_projection (session_id, binding_generation);
CREATE INDEX run_projection_status_idx ON v29_obs.run_projection (status);

CREATE TABLE v29_obs.outbox_messages (
  outbox_id uuid NOT NULL,
  source_global_seq bigint NOT NULL,
  topic text NOT NULL,
  payload jsonb NOT NULL,
  payload_digest text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  published_at timestamptz,
  publish_attempts integer NOT NULL DEFAULT 0,
  CONSTRAINT outbox_messages_pkey PRIMARY KEY (outbox_id),
  CONSTRAINT outbox_messages_source_unique UNIQUE (source_global_seq, topic),
  CONSTRAINT outbox_messages_source_positive CHECK (source_global_seq >= 1),
  CONSTRAINT outbox_messages_topic_nonempty CHECK (topic ~ '[^[:space:]]'),
  CONSTRAINT outbox_messages_payload_object CHECK (jsonb_typeof(payload) = 'object'),
  CONSTRAINT outbox_messages_payload_digest_sha256_hex CHECK (payload_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT outbox_messages_publish_attempts_nonnegative CHECK (publish_attempts >= 0)
);

ALTER TABLE v29_obs.outbox_messages OWNER TO v29_runtime;
COMMENT ON TABLE v29_obs.outbox_messages IS 'Rebuildable runtime outbox. Publication state is operational, not authoritative event evidence; loss can be rebuilt from v29_cordis.events.';
CREATE INDEX outbox_messages_unpublished_idx ON v29_obs.outbox_messages (created_at) WHERE published_at IS NULL;

CREATE TABLE v29_obs.projection_checkpoints (
  projection_name text NOT NULL,
  source_global_seq bigint NOT NULL DEFAULT 0,
  schema_version text NOT NULL,
  status text NOT NULL,
  rebuild_started_at timestamptz,
  rebuilt_at timestamptz,
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT projection_checkpoints_pkey PRIMARY KEY (projection_name),
  CONSTRAINT projection_checkpoints_name_nonempty CHECK (projection_name ~ '[^[:space:]]'),
  CONSTRAINT projection_checkpoints_source_nonnegative CHECK (source_global_seq >= 0),
  CONSTRAINT projection_checkpoints_schema_nonempty CHECK (schema_version ~ '[^[:space:]]'),
  CONSTRAINT projection_checkpoints_status_closed CHECK (status IN ('rebuilding', 'current', 'stale', 'failed')),
  CONSTRAINT projection_checkpoints_rebuilt_shape CHECK ((status = 'current') = (rebuilt_at IS NOT NULL))
);

ALTER TABLE v29_obs.projection_checkpoints OWNER TO v29_runtime;
COMMENT ON TABLE v29_obs.projection_checkpoints IS 'Rebuild progress checkpoints for disposable projections. Checkpoints do not extend cursor validity and never override authoritative event high-water marks.';

GRANT SELECT ON ALL TABLES IN SCHEMA v29_obs TO v29_readonly;

ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime IN SCHEMA v29_obs
  REVOKE ALL ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime IN SCHEMA v29_obs
  REVOKE ALL ON FUNCTIONS FROM PUBLIC;

COMMIT;
