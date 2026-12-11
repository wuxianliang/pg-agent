-- V29 G0 contract reference SQL — candidate / not owner-approved.
-- NOT an executable G1 migration. Do not load this file as-is.
-- Migration: 0002_cordis_lifecycle
-- Required coverage: install/fiber/episode/contribution/pin/effect/event/run/
-- debt/Request/SessionBinding/SuccessorReadiness. Must not create an
-- independent v29_session schema.
--
-- Marker rule: the real migration orchestrator must insert this migration's
-- v29_migrations.schema_migrations row in the same transaction as the DDL.

BEGIN;

CREATE TABLE v29_cordis.scopes (
  scope_id uuid NOT NULL,
  parent_scope_id uuid,
  realm_overrides jsonb NOT NULL DEFAULT '{}'::jsonb,
  intercept jsonb NOT NULL DEFAULT '{}'::jsonb,
  closed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT scopes_pkey PRIMARY KEY (scope_id),
  CONSTRAINT scopes_parent_fk FOREIGN KEY (parent_scope_id)
    REFERENCES v29_cordis.scopes (scope_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT scopes_no_self_parent CHECK (parent_scope_id IS DISTINCT FROM scope_id),
  CONSTRAINT scopes_realm_overrides_object CHECK (jsonb_typeof(realm_overrides) = 'object'),
  CONSTRAINT scopes_intercept_object CHECK (jsonb_typeof(intercept) = 'object')
);

ALTER TABLE v29_cordis.scopes OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.scopes IS 'Capability/configuration resolution namespaces. Closing is one-way; closed scopes are read-only.';
CREATE INDEX scopes_parent_idx ON v29_cordis.scopes (parent_scope_id);

CREATE TABLE v29_cordis.installs (
  install_id uuid NOT NULL,
  scope_id uuid NOT NULL,
  owner_fiber_id uuid,
  owner_episode_id uuid,
  identity text NOT NULL,
  version text NOT NULL,
  manifest jsonb NOT NULL,
  manifest_digest text NOT NULL,
  contracts jsonb NOT NULL,
  contracts_digest text NOT NULL,
  logical_artifact_id text NOT NULL,
  artifact_kind text NOT NULL,
  artifact_bytes_digest text,
  build_id uuid,
  approval_id uuid,
  attestation_id uuid,
  state text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  disposed_at timestamptz,
  CONSTRAINT installs_pkey PRIMARY KEY (install_id),
  CONSTRAINT installs_scope_fk FOREIGN KEY (scope_id)
    REFERENCES v29_cordis.scopes (scope_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT installs_scope_identity_version_unique UNIQUE (scope_id, identity, version),
  CONSTRAINT installs_identity_nonempty CHECK (identity ~ '[^[:space:]]'),
  CONSTRAINT installs_version_nonempty CHECK (version ~ '[^[:space:]]'),
  CONSTRAINT installs_manifest_object CHECK (jsonb_typeof(manifest) = 'object'),
  CONSTRAINT installs_manifest_digest_sha256_hex CHECK (manifest_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT installs_contracts_object CHECK (jsonb_typeof(contracts) = 'object'),
  CONSTRAINT installs_contracts_digest_sha256_hex CHECK (contracts_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT installs_logical_artifact_id_sha256_hex CHECK (logical_artifact_id ~ '^[0-9a-f]{64}$'),
  CONSTRAINT installs_artifact_kind_closed CHECK (artifact_kind IN ('wasm_component', 'process_invoke')),
  CONSTRAINT installs_artifact_bytes_digest_sha256_hex CHECK (artifact_bytes_digest IS NULL OR artifact_bytes_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT installs_process_requires_bytes_digest CHECK (artifact_kind <> 'process_invoke' OR artifact_bytes_digest IS NOT NULL),
  CONSTRAINT installs_state_closed CHECK (state IN ('preparing', 'installed', 'dispose_pending', 'disposed', 'prepare_failed', 'prepare_unknown')),
  CONSTRAINT installs_owner_pair CHECK ((owner_fiber_id IS NULL) = (owner_episode_id IS NULL)),
  CONSTRAINT installs_disposed_time CHECK (disposed_at IS NULL OR state = 'disposed')
);

ALTER TABLE v29_cordis.installs OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.installs IS 'Immutable plugin install identities and lifecycle state. Upgrade creates a new install; artifact references are logical catalog references, not authority copied from pgagent_wasm.';
COMMENT ON COLUMN v29_cordis.installs.manifest_digest IS 'SHA-256 lowercase hex digest of canonical manifest bytes; manifest bytes must be independently recomputable.';
COMMENT ON COLUMN v29_cordis.installs.contracts_digest IS 'SHA-256 lowercase hex digest of canonical contracts bytes; contracts bytes must be independently recomputable.';
CREATE INDEX installs_scope_state_idx ON v29_cordis.installs (scope_id, state);

CREATE TABLE v29_cordis.fibers (
  fiber_id uuid NOT NULL,
  install_id uuid NOT NULL,
  owner_fiber_id uuid,
  owner_episode_id uuid,
  scope_id uuid NOT NULL,
  want_on boolean NOT NULL DEFAULT false,
  control_seq bigint NOT NULL DEFAULT 0,
  current_episode_id uuid,
  retire_started_at timestamptz,
  dispose_requested_at timestamptz,
  disposed_at timestamptz,
  failure jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT fibers_pkey PRIMARY KEY (fiber_id),
  CONSTRAINT fibers_install_fk FOREIGN KEY (install_id)
    REFERENCES v29_cordis.installs (install_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT fibers_scope_fk FOREIGN KEY (scope_id)
    REFERENCES v29_cordis.scopes (scope_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT fibers_owner_pair CHECK ((owner_fiber_id IS NULL) = (owner_episode_id IS NULL)),
  CONSTRAINT fibers_no_self_owner CHECK (owner_fiber_id IS DISTINCT FROM fiber_id),
  CONSTRAINT fibers_control_seq_nonnegative CHECK (control_seq >= 0),
  CONSTRAINT fibers_failure_object CHECK (failure IS NULL OR jsonb_typeof(failure) = 'object')
);

ALTER TABLE v29_cordis.fibers OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.fibers IS 'Plugin instance logical identities. Fiber identity is lifetime-stable; dispose is irreversible.';
CREATE INDEX fibers_install_idx ON v29_cordis.fibers (install_id);
CREATE INDEX fibers_scope_idx ON v29_cordis.fibers (scope_id);

CREATE TABLE v29_cordis.episodes (
  episode_id uuid NOT NULL,
  fiber_id uuid NOT NULL,
  epoch integer NOT NULL,
  state text NOT NULL,
  committed_view jsonb NOT NULL DEFAULT '{}'::jsonb,
  iterator jsonb NOT NULL DEFAULT '{}'::jsonb,
  outcome text,
  opened_at timestamptz NOT NULL DEFAULT now(),
  closed_at timestamptz,
  CONSTRAINT episodes_pkey PRIMARY KEY (episode_id),
  CONSTRAINT episodes_fiber_fk FOREIGN KEY (fiber_id)
    REFERENCES v29_cordis.fibers (fiber_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT episodes_fiber_epoch_unique UNIQUE (fiber_id, epoch),
  CONSTRAINT episodes_fiber_episode_unique UNIQUE (fiber_id, episode_id),
  CONSTRAINT episodes_epoch_nonnegative CHECK (epoch >= 0),
  CONSTRAINT episodes_state_closed CHECK (state IN ('reloading', 'active', 'closing', 'closed')),
  CONSTRAINT episodes_outcome_closed CHECK (outcome IS NULL OR outcome IN ('ok', 'error', 'divert')),
  CONSTRAINT episodes_committed_view_object CHECK (jsonb_typeof(committed_view) = 'object'),
  CONSTRAINT episodes_iterator_object CHECK (jsonb_typeof(iterator) = 'object'),
  CONSTRAINT episodes_closed_state CHECK ((state = 'closed') = (closed_at IS NOT NULL))
);

ALTER TABLE v29_cordis.episodes OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.episodes IS 'Persistent activation state. At most one open episode per fiber; epoch is monotonic. inverse_failed is debt metadata, not an episode state.';
CREATE UNIQUE INDEX episodes_one_open_per_fiber
  ON v29_cordis.episodes (fiber_id)
  WHERE closed_at IS NULL;

CREATE TABLE v29_cordis.runs (
  run_id uuid NOT NULL,
  owner_fiber_id uuid NOT NULL,
  owner_episode_id uuid NOT NULL,
  scope_id uuid NOT NULL,
  parent_run_id uuid,
  spawn_key text,
  status text NOT NULL,
  driving_generation bigint NOT NULL DEFAULT 1,
  state jsonb NOT NULL DEFAULT '{}'::jsonb,
  remaining_steps integer NOT NULL,
  terminal_digest text,
  result jsonb,
  cancel_intent jsonb,
  cancel_requested_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  ended_at timestamptz,
  CONSTRAINT runs_pkey PRIMARY KEY (run_id),
  CONSTRAINT runs_owner_episode_fk FOREIGN KEY (owner_fiber_id, owner_episode_id)
    REFERENCES v29_cordis.episodes (fiber_id, episode_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT runs_scope_fk FOREIGN KEY (scope_id)
    REFERENCES v29_cordis.scopes (scope_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT runs_parent_fk FOREIGN KEY (parent_run_id)
    REFERENCES v29_cordis.runs (run_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT runs_status_closed CHECK (status IN ('running', 'waiting_interaction', 'awaiting_reconciliation', 'blocked_unknown', 'compensating', 'terminal_success', 'terminal_failure', 'terminal_cancelled', 'terminal_blocked')),
  CONSTRAINT runs_driving_generation_positive CHECK (driving_generation >= 1),
  CONSTRAINT runs_state_object CHECK (jsonb_typeof(state) = 'object' AND octet_length(state::text) <= 65536),
  CONSTRAINT runs_remaining_steps_nonnegative CHECK (remaining_steps >= 0),
  CONSTRAINT runs_terminal_digest_sha256_hex CHECK (terminal_digest IS NULL OR terminal_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT runs_cancel_intent_object CHECK (cancel_intent IS NULL OR jsonb_typeof(cancel_intent) = 'object'),
  CONSTRAINT runs_cancel_pair CHECK ((cancel_intent IS NULL) = (cancel_requested_at IS NULL)),
  CONSTRAINT runs_terminal_ended CHECK ((status IN ('terminal_success', 'terminal_failure', 'terminal_cancelled', 'terminal_blocked')) = (ended_at IS NOT NULL))
);

ALTER TABLE v29_cordis.runs OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.runs IS 'Logical run authority. Terminal publication, cancel_intent, seal, pin release, readiness flip, and successor creation share the same run lock/authority transaction.';
COMMENT ON COLUMN v29_cordis.runs.cancel_intent IS 'Durable cancel intent requested/accepted/operator source. Once committed, a later found result must not return the run to running.';
CREATE UNIQUE INDEX runs_spawn_slot
  ON v29_cordis.runs (parent_run_id, spawn_key)
  WHERE spawn_key IS NOT NULL;
CREATE INDEX runs_owner_idx ON v29_cordis.runs (owner_fiber_id, owner_episode_id);
CREATE INDEX runs_status_idx ON v29_cordis.runs (status);

CREATE TABLE v29_cordis.contributions (
  contribution_id uuid NOT NULL,
  fiber_id uuid NOT NULL,
  episode_id uuid NOT NULL,
  seq integer NOT NULL,
  kind text NOT NULL,
  realm text,
  key text,
  descriptor jsonb NOT NULL,
  descriptor_digest text NOT NULL,
  inverse jsonb NOT NULL,
  inverse_digest text NOT NULL,
  contract_version text NOT NULL,
  contract_digest text NOT NULL,
  state text NOT NULL DEFAULT 'active',
  withdrawn_at timestamptz,
  released_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT contributions_pkey PRIMARY KEY (contribution_id),
  CONSTRAINT contributions_episode_fk FOREIGN KEY (fiber_id, episode_id)
    REFERENCES v29_cordis.episodes (fiber_id, episode_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT contributions_seq_unique UNIQUE (fiber_id, episode_id, seq),
  CONSTRAINT contributions_seq_nonnegative CHECK (seq >= 0),
  CONSTRAINT contributions_kind_closed CHECK (kind IN ('service', 'listener', 'cell', 'reservation', 'child')),
  CONSTRAINT contributions_descriptor_object CHECK (jsonb_typeof(descriptor) = 'object'),
  CONSTRAINT contributions_descriptor_digest_sha256_hex CHECK (descriptor_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT contributions_inverse_object CHECK (jsonb_typeof(inverse) = 'object'),
  CONSTRAINT contributions_inverse_digest_sha256_hex CHECK (inverse_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT contributions_contract_version_nonempty CHECK (contract_version ~ '[^[:space:]]'),
  CONSTRAINT contributions_contract_digest_sha256_hex CHECK (contract_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT contributions_state_closed CHECK (state IN ('active', 'withdrawn', 'released')),
  CONSTRAINT contributions_state_times CHECK (
    (state = 'active' AND withdrawn_at IS NULL AND released_at IS NULL) OR
    (state = 'withdrawn' AND withdrawn_at IS NOT NULL AND released_at IS NULL) OR
    (state = 'released' AND withdrawn_at IS NOT NULL AND released_at IS NOT NULL AND released_at >= withdrawn_at)
  )
);

ALTER TABLE v29_cordis.contributions OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.contributions IS 'service/listener/cell/reservation/child registrations. Inverse descriptors are versioned canonical objects and are applied in (fiber_id, episode_id, seq) order.';
CREATE UNIQUE INDEX contributions_service_addr
  ON v29_cordis.contributions (realm, key)
  WHERE kind = 'service' AND released_at IS NULL;
CREATE UNIQUE INDEX contributions_listener_addr
  ON v29_cordis.contributions (fiber_id, episode_id, (descriptor->>'event'), (descriptor->>'listener_id'))
  WHERE kind = 'listener' AND released_at IS NULL;

CREATE TABLE v29_cordis.pins (
  pin_id uuid NOT NULL,
  consumer_fiber_id uuid,
  consumer_episode_id uuid,
  consumer_run_id uuid,
  key text NOT NULL,
  contribution_id uuid NOT NULL,
  provider_fiber_id uuid NOT NULL,
  provider_episode_id uuid NOT NULL,
  provider_epoch integer NOT NULL,
  contract_digest text NOT NULL,
  frozen_descriptor jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  released_at timestamptz,
  CONSTRAINT pins_pkey PRIMARY KEY (pin_id),
  CONSTRAINT pins_contribution_fk FOREIGN KEY (contribution_id)
    REFERENCES v29_cordis.contributions (contribution_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT pins_consumer_episode_fk FOREIGN KEY (consumer_fiber_id, consumer_episode_id)
    REFERENCES v29_cordis.episodes (fiber_id, episode_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT pins_provider_episode_fk FOREIGN KEY (provider_fiber_id, provider_episode_id)
    REFERENCES v29_cordis.episodes (fiber_id, episode_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT pins_run_fk FOREIGN KEY (consumer_run_id)
    REFERENCES v29_cordis.runs (run_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT pins_key_nonempty CHECK (key ~ '[^[:space:]]'),
  CONSTRAINT pins_provider_epoch_nonnegative CHECK (provider_epoch >= 0),
  CONSTRAINT pins_contract_digest_sha256_hex CHECK (contract_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT pins_frozen_descriptor_object CHECK (jsonb_typeof(frozen_descriptor) = 'object'),
  CONSTRAINT pins_exactly_one_consumer_kind CHECK ((consumer_fiber_id IS NOT NULL) <> (consumer_run_id IS NOT NULL)),
  CONSTRAINT pins_activation_pair CHECK ((consumer_fiber_id IS NULL) = (consumer_episode_id IS NULL))
);

ALTER TABLE v29_cordis.pins OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.pins IS 'Frozen consumer references to provider contribution/episode/epoch/contract digest. Teardown resolves along the pin and never re-resolves latest.';
CREATE UNIQUE INDEX pins_fiber_active
  ON v29_cordis.pins (consumer_fiber_id, consumer_episode_id, key)
  WHERE released_at IS NULL AND consumer_fiber_id IS NOT NULL;
CREATE UNIQUE INDEX pins_run_active
  ON v29_cordis.pins (consumer_run_id, key)
  WHERE released_at IS NULL AND consumer_run_id IS NOT NULL;
CREATE INDEX pins_contribution_live
  ON v29_cordis.pins (contribution_id)
  WHERE released_at IS NULL;

CREATE TABLE v29_cordis.effects (
  effect_id uuid NOT NULL,
  parent_effect_id uuid,
  ordinal integer,
  fiber_id uuid,
  episode_id uuid,
  run_id uuid,
  kind text NOT NULL,
  status text NOT NULL,
  input jsonb NOT NULL,
  input_digest text NOT NULL,
  request_actor text NOT NULL,
  claim_owner text,
  attempt bigint NOT NULL DEFAULT 0,
  fence bigint NOT NULL DEFAULT 0,
  lease_until timestamptz,
  outcome jsonb,
  outcome_digest text,
  created_at timestamptz NOT NULL DEFAULT now(),
  settled_at timestamptz,
  CONSTRAINT effects_pkey PRIMARY KEY (effect_id),
  CONSTRAINT effects_parent_fk FOREIGN KEY (parent_effect_id)
    REFERENCES v29_cordis.effects (effect_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT effects_run_fk FOREIGN KEY (run_id)
    REFERENCES v29_cordis.runs (run_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT effects_episode_fk FOREIGN KEY (fiber_id, episode_id)
    REFERENCES v29_cordis.episodes (fiber_id, episode_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT effects_parent_ordinal_pair CHECK ((parent_effect_id IS NULL) = (ordinal IS NULL)),
  CONSTRAINT effects_ordinal_range CHECK (ordinal IS NULL OR ordinal BETWEEN 0 AND 15),
  CONSTRAINT effects_episode_requires_fiber CHECK (episode_id IS NULL OR fiber_id IS NOT NULL),
  CONSTRAINT effects_kind_closed CHECK (kind IN ('command_install', 'command_reconcile', 'command_dispose', 'dispatch', 'listener_call', 'model_call', 'tool_call', 'run_start', 'host_io', 'inverse', 'compensation', 'barrier')),
  CONSTRAINT effects_status_closed CHECK (status IN ('ready', 'claimed', 'succeeded', 'failed', 'not_sent', 'unknown', 'cancelled')),
  CONSTRAINT effects_input_object CHECK (jsonb_typeof(input) = 'object'),
  CONSTRAINT effects_input_digest_sha256_hex CHECK (input_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT effects_request_actor_nonempty CHECK (request_actor ~ '[^[:space:]]'),
  CONSTRAINT effects_attempt_nonnegative CHECK (attempt >= 0),
  CONSTRAINT effects_fence_valid CHECK (fence >= 0 AND fence <= attempt),
  CONSTRAINT effects_claim_shape CHECK ((status = 'claimed' AND claim_owner IS NOT NULL AND lease_until IS NOT NULL) OR (status <> 'claimed' AND claim_owner IS NULL AND lease_until IS NULL)),
  CONSTRAINT effects_terminal_outcome_shape CHECK ((status IN ('succeeded', 'failed', 'unknown') AND outcome IS NOT NULL AND outcome_digest IS NOT NULL) OR (status IN ('ready', 'claimed', 'not_sent', 'cancelled') AND outcome IS NULL AND outcome_digest IS NULL)),
  CONSTRAINT effects_outcome_digest_sha256_hex CHECK (outcome_digest IS NULL OR outcome_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT effects_terminal_settled CHECK ((status IN ('succeeded', 'failed', 'not_sent', 'unknown', 'cancelled')) = (settled_at IS NOT NULL)),
  CONSTRAINT effects_parent_ordinal_unique UNIQUE (parent_effect_id, ordinal)
);

ALTER TABLE v29_cordis.effects OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.effects IS 'Composition-side execution obligations. Cordis settlement must reference V25 receipts for external actions and must not independently rewrite external outcomes.';
CREATE UNIQUE INDEX effects_one_model_inflight
  ON v29_cordis.effects (run_id)
  WHERE kind = 'model_call' AND status IN ('ready', 'claimed');
CREATE INDEX effects_run_status_idx ON v29_cordis.effects (run_id, status);
CREATE INDEX effects_fiber_status_idx ON v29_cordis.effects (fiber_id, status);

CREATE TABLE v29_cordis.events (
  event_id uuid NOT NULL,
  global_seq bigint NOT NULL,
  effect_id uuid,
  entity_type text NOT NULL,
  entity_id uuid NOT NULL,
  entity_seq bigint NOT NULL,
  event_kind text NOT NULL,
  payload jsonb NOT NULL,
  payload_digest text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT events_pkey PRIMARY KEY (event_id),
  CONSTRAINT events_global_seq_unique UNIQUE (global_seq),
  CONSTRAINT events_effect_fk FOREIGN KEY (effect_id)
    REFERENCES v29_cordis.effects (effect_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT events_entity_order_unique UNIQUE (entity_type, entity_id, entity_seq),
  CONSTRAINT events_global_seq_positive CHECK (global_seq >= 1),
  CONSTRAINT events_entity_seq_positive CHECK (entity_seq >= 1),
  CONSTRAINT events_entity_type_nonempty CHECK (entity_type ~ '[^[:space:]]'),
  CONSTRAINT events_event_kind_nonempty CHECK (event_kind ~ '[^[:space:]]'),
  CONSTRAINT events_payload_object CHECK (jsonb_typeof(payload) = 'object'),
  CONSTRAINT events_payload_digest_sha256_hex CHECK (payload_digest ~ '^[0-9a-f]{64}$')
);

ALTER TABLE v29_cordis.events OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.events IS 'Append-only authoritative event log. global_seq is allocated through v29_cordis.event_allocator in the writing transaction; projections never own event ordering.';
CREATE INDEX events_entity_idx ON v29_cordis.events (entity_type, entity_id, entity_seq);
CREATE INDEX events_effect_idx ON v29_cordis.events (effect_id);

CREATE TABLE v29_cordis.requests (
  principal text NOT NULL,
  request_key text NOT NULL,
  verb text NOT NULL,
  request_canonical_bytes bytea NOT NULL,
  request_digest text NOT NULL,
  effect_id uuid,
  response_envelope jsonb,
  request_state text NOT NULL DEFAULT 'committed',
  reconcile_attempts integer NOT NULL DEFAULT 0,
  last_reconcile_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  resolved_at timestamptz,
  CONSTRAINT requests_pkey PRIMARY KEY (principal, request_key),
  CONSTRAINT requests_effect_unique UNIQUE (effect_id),
  CONSTRAINT requests_effect_fk FOREIGN KEY (effect_id)
    REFERENCES v29_cordis.effects (effect_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT requests_principal_nonempty CHECK (principal ~ '[^[:space:]]'),
  CONSTRAINT requests_key_nonempty CHECK (request_key ~ '[^[:space:]]'),
  CONSTRAINT requests_verb_nonempty CHECK (verb ~ '[^[:space:]]'),
  CONSTRAINT requests_bytes_nonempty CHECK (octet_length(request_canonical_bytes) > 0),
  CONSTRAINT requests_digest_sha256_hex CHECK (request_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT requests_response_object CHECK (response_envelope IS NULL OR jsonb_typeof(response_envelope) = 'object'),
  CONSTRAINT requests_state_closed CHECK (request_state IN ('pending', 'committed', 'unknown', 'resolved')),
  CONSTRAINT requests_reconcile_attempts_range CHECK (reconcile_attempts >= 0 AND reconcile_attempts <= 8),
  CONSTRAINT requests_resolved_time CHECK (resolved_at IS NULL OR request_state = 'resolved')
);

ALTER TABLE v29_cordis.requests OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.requests IS 'Principal-scoped idempotent command receipt authority. Replay is same principal + key + canonical payload; same key with different payload is conflict. There is no second command receipt store.';
COMMENT ON COLUMN v29_cordis.requests.request_canonical_bytes IS 'Exact v29 canonical_json request bytes used for replay/conflict comparison; jsonb is not the canonical byte representation.';
CREATE INDEX requests_state_idx ON v29_cordis.requests (request_state, created_at);

CREATE TABLE v29_cordis.session_bindings (
  session_id uuid NOT NULL,
  principal text NOT NULL,
  client_session_key text NOT NULL,
  current_run_id uuid NOT NULL,
  current_run_request_key text NOT NULL,
  binding_generation bigint NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  closed_at timestamptz,
  CONSTRAINT session_bindings_pkey PRIMARY KEY (session_id),
  CONSTRAINT session_bindings_principal_session_unique UNIQUE (principal, client_session_key),
  CONSTRAINT session_bindings_run_fk FOREIGN KEY (current_run_id)
    REFERENCES v29_cordis.runs (run_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT session_bindings_request_fk FOREIGN KEY (principal, current_run_request_key)
    REFERENCES v29_cordis.requests (principal, request_key)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT session_bindings_principal_nonempty CHECK (principal ~ '[^[:space:]]'),
  CONSTRAINT session_bindings_client_key_nonempty CHECK (client_session_key ~ '[^[:space:]]'),
  CONSTRAINT session_bindings_generation_positive CHECK (binding_generation >= 1)
);

ALTER TABLE v29_cordis.session_bindings OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.session_bindings IS 'Unique persistent principal+session to current-run binding. It references Request rows and never copies a second command receipt.';
COMMENT ON COLUMN v29_cordis.session_bindings.current_run_request_key IS 'Request key whose committed transaction created the current run or terminal successor binding generation.';
CREATE INDEX session_bindings_run_idx ON v29_cordis.session_bindings (current_run_id);

CREATE TABLE v29_cordis.successor_readiness (
  run_id uuid NOT NULL,
  stage text NOT NULL,
  stage_seq integer NOT NULL,
  stage_input_digest text NOT NULL,
  effect_id uuid NOT NULL,
  stage_receipt_digest text NOT NULL,
  ready boolean NOT NULL DEFAULT false,
  barrier_digest text,
  terminal_digest text,
  ordered_stage_receipts jsonb NOT NULL DEFAULT '[]'::jsonb,
  debt_ids jsonb NOT NULL DEFAULT '[]'::jsonb,
  teardown_evidence_ref text,
  debt_evidence_ref text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT successor_readiness_pkey PRIMARY KEY (run_id, stage),
  CONSTRAINT successor_readiness_run_fk FOREIGN KEY (run_id)
    REFERENCES v29_cordis.runs (run_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT successor_readiness_effect_fk FOREIGN KEY (effect_id)
    REFERENCES v29_cordis.effects (effect_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT successor_readiness_stage_closed CHECK (stage IN ('drain', 'recheck', 'assemble', 'publish', 'teardown', 'ready_for_successor')),
  CONSTRAINT successor_readiness_stage_seq_positive CHECK (stage_seq >= 1),
  CONSTRAINT successor_readiness_stage_input_digest_sha256_hex CHECK (stage_input_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT successor_readiness_stage_receipt_digest_sha256_hex CHECK (stage_receipt_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT successor_readiness_barrier_digest_sha256_hex CHECK (barrier_digest IS NULL OR barrier_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT successor_readiness_terminal_digest_sha256_hex CHECK (terminal_digest IS NULL OR terminal_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT successor_readiness_ordered_receipts_array CHECK (jsonb_typeof(ordered_stage_receipts) = 'array'),
  CONSTRAINT successor_readiness_debt_ids_array CHECK (jsonb_typeof(debt_ids) = 'array'),
  CONSTRAINT successor_readiness_ready_final CHECK ((NOT ready) OR (ready AND stage = 'ready_for_successor' AND barrier_digest IS NOT NULL AND terminal_digest IS NOT NULL)),
  CONSTRAINT successor_readiness_run_stage_seq_unique UNIQUE (run_id, stage_seq)
);

ALTER TABLE v29_cordis.successor_readiness OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.successor_readiness IS 'Durable terminal barrier witness. Stages commit in order drain, recheck, assemble, publish, teardown, ready_for_successor; successor creation must re-verify ready inside the same run lock.';
COMMENT ON COLUMN v29_cordis.successor_readiness.debt_ids IS 'Frozen JSON array of debt ids sorted by UUID text at readiness time. Later debt changes do not rewrite the published terminal/barrier digest.';

CREATE TABLE v29_cordis.debts (
  debt_id uuid NOT NULL,
  kind text NOT NULL,
  state text NOT NULL,
  principal text NOT NULL,
  fiber_id uuid,
  episode_id uuid,
  run_id uuid,
  effect_id uuid,
  external_obligation_id uuid,
  evidence_ref text,
  reason_code text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  resolved_at timestamptz,
  resolution_ref text,
  CONSTRAINT debts_pkey PRIMARY KEY (debt_id),
  CONSTRAINT debts_run_fk FOREIGN KEY (run_id)
    REFERENCES v29_cordis.runs (run_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT debts_effect_fk FOREIGN KEY (effect_id)
    REFERENCES v29_cordis.effects (effect_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT debts_kind_closed CHECK (kind IN ('delivery', 'dispatch', 'inverse', 'compensation', 'execution', 'cleanup', 'settlement')),
  CONSTRAINT debts_state_closed CHECK (state IN ('open', 'reconciling', 'resolved', 'accepted_unknown')),
  CONSTRAINT debts_principal_nonempty CHECK (principal ~ '[^[:space:]]'),
  CONSTRAINT debts_reason_nonempty CHECK (reason_code ~ '[^[:space:]]'),
  CONSTRAINT debts_episode_requires_fiber CHECK (episode_id IS NULL OR fiber_id IS NOT NULL),
  CONSTRAINT debts_evidence_ref_nonempty CHECK (evidence_ref IS NULL OR evidence_ref ~ '[^[:space:]]'),
  CONSTRAINT debts_resolution_shape CHECK ((state IN ('resolved', 'accepted_unknown')) = (resolved_at IS NOT NULL AND resolution_ref IS NOT NULL))
);

ALTER TABLE v29_cordis.debts OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.debts IS 'Single Cordis debt ledger. V25 residual debt is referenced through external_obligation_id as external evidence; Cordis does not copy a second external outcome.';
COMMENT ON COLUMN v29_cordis.debts.external_obligation_id IS 'Logical reference to v29_exec.external_obligations.obligation_id; no cross-schema foreign key is created.';
CREATE INDEX debts_run_state_idx ON v29_cordis.debts (run_id, state);
CREATE INDEX debts_obligation_idx ON v29_cordis.debts (external_obligation_id);
CREATE INDEX debts_effect_idx ON v29_cordis.debts (effect_id);

CREATE TABLE v29_cordis.debt_resolutions (
  resolution_id uuid NOT NULL,
  debt_id uuid NOT NULL,
  principal text NOT NULL,
  resolution_kind text NOT NULL,
  resolution_ref text NOT NULL,
  evidence_ref text,
  payload jsonb NOT NULL,
  payload_digest text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT debt_resolutions_pkey PRIMARY KEY (resolution_id),
  CONSTRAINT debt_resolutions_debt_fk FOREIGN KEY (debt_id)
    REFERENCES v29_cordis.debts (debt_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT debt_resolutions_principal_nonempty CHECK (principal ~ '[^[:space:]]'),
  CONSTRAINT debt_resolutions_kind_closed CHECK (resolution_kind IN ('resolved', 'accepted_unknown')),
  CONSTRAINT debt_resolutions_ref_nonempty CHECK (resolution_ref ~ '[^[:space:]]'),
  CONSTRAINT debt_resolutions_evidence_ref_nonempty CHECK (evidence_ref IS NULL OR evidence_ref ~ '[^[:space:]]'),
  CONSTRAINT debt_resolutions_payload_object CHECK (jsonb_typeof(payload) = 'object'),
  CONSTRAINT debt_resolutions_digest_sha256_hex CHECK (payload_digest ~ '^[0-9a-f]{64}$')
);

ALTER TABLE v29_cordis.debt_resolutions OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.debt_resolutions IS 'Append-only debt resolution history. accepted_unknown records explicit operator risk acceptance and does not rewrite outcome.';
CREATE INDEX debt_resolutions_debt_idx ON v29_cordis.debt_resolutions (debt_id, created_at);

CREATE TABLE v29_cordis.operator_reconcile_windows (
  window_id uuid NOT NULL,
  principal text NOT NULL,
  run_id uuid NOT NULL,
  obligation_id uuid NOT NULL,
  request_key text NOT NULL,
  max_attempts integer NOT NULL DEFAULT 4,
  max_elapsed_ms integer NOT NULL DEFAULT 30000,
  attempts_used integer NOT NULL DEFAULT 0,
  opened_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL,
  closed_at timestamptz,
  CONSTRAINT operator_reconcile_windows_pkey PRIMARY KEY (window_id),
  CONSTRAINT operator_reconcile_windows_run_fk FOREIGN KEY (run_id)
    REFERENCES v29_cordis.runs (run_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT operator_reconcile_windows_request_fk FOREIGN KEY (principal, request_key)
    REFERENCES v29_cordis.requests (principal, request_key)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT operator_reconcile_windows_principal_nonempty CHECK (principal ~ '[^[:space:]]'),
  CONSTRAINT operator_reconcile_windows_max_attempts_v1 CHECK (max_attempts = 4),
  CONSTRAINT operator_reconcile_windows_max_elapsed_v1 CHECK (max_elapsed_ms = 30000),
  CONSTRAINT operator_reconcile_windows_attempts_used CHECK (attempts_used >= 0 AND attempts_used <= max_attempts),
  CONSTRAINT operator_reconcile_windows_expiry_after_open CHECK (expires_at > opened_at),
  CONSTRAINT operator_reconcile_windows_closed_after_open CHECK (closed_at IS NULL OR closed_at >= opened_at)
);

ALTER TABLE v29_cordis.operator_reconcile_windows OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.operator_reconcile_windows IS 'Independent operator reconciliation windows: at most 2 windows per obligation, each at most 4 attempts over 30 seconds. These windows do not reset automatic reconcile or external-attempt budgets.';
COMMENT ON COLUMN v29_cordis.operator_reconcile_windows.obligation_id IS 'Logical reference to v29_exec.external_obligations.obligation_id; no cross-schema foreign key is created.';
CREATE INDEX operator_reconcile_windows_obligation_idx
  ON v29_cordis.operator_reconcile_windows (obligation_id, opened_at);

-- Cross-role read surface. v29_cordis_executor owns and writes these tables;
-- operator remains API-only. Runtime receives read-only public snapshots.
GRANT SELECT ON ALL TABLES IN SCHEMA v29_cordis TO v29_runtime;
GRANT SELECT ON ALL TABLES IN SCHEMA v29_cordis TO v29_readonly;
GRANT SELECT ON
  v29_cordis.installs,
  v29_cordis.fibers,
  v29_cordis.episodes,
  v29_cordis.contributions,
  v29_cordis.pins,
  v29_cordis.runs,
  v29_cordis.effects,
  v29_cordis.debts
TO v29_obligation_service;
GRANT SELECT, INSERT ON v29_cordis.installs TO v29_loader_admin;

-- No DELETE is granted to non-owner roles. Append-only/immutable semantics are
-- enforced by the authoritative SECURITY DEFINER write path and reviewed code.
COMMIT;
