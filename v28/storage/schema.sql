CREATE SCHEMA v28 AUTHORIZATION v28_owner;
REVOKE ALL ON SCHEMA v28 FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE v28_owner
  REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE v28_owner IN SCHEMA v28
  REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

CREATE TABLE v28.schema_migrations (
  version integer PRIMARY KEY CHECK (version >= 1),
  name text NOT NULL UNIQUE,
  ddl_sha256 char(64) NOT NULL CHECK (ddl_sha256 ~ '^[0-9a-f]{64}$'),
  catalog_sha256 char(64) NOT NULL CHECK (catalog_sha256 ~ '^[0-9a-f]{64}$'),
  applied_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE v28.artifact_blobs (
  artifact_hash bytea PRIMARY KEY CHECK (octet_length(artifact_hash) = 32),
  media_type text NOT NULL CHECK (length(media_type) BETWEEN 1 AND 255),
  content bytea NOT NULL,
  size_bytes integer NOT NULL CHECK (
    size_bytes BETWEEN 0 AND 1048576 AND size_bytes = octet_length(content)
  ),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE v28.epics (
  epic_id uuid PRIMARY KEY,
  title text NOT NULL,
  status text NOT NULL CHECK (status IN ('draft','active','paused','completed','cancelled')),
  revision bigint NOT NULL DEFAULT 1 CHECK (revision >= 1),
  scope jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(scope) = 'object'),
  non_goals jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(non_goals) = 'array'),
  acceptance_policy jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(acceptance_policy) = 'object'),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CHECK (updated_at >= created_at)
);

CREATE TABLE v28.spec_revisions (
  spec_revision_id uuid PRIMARY KEY,
  epic_id uuid NOT NULL REFERENCES v28.epics(epic_id),
  parent_revision_id uuid,
  artifact_hash bytea NOT NULL REFERENCES v28.artifact_blobs(artifact_hash),
  git_uri text,
  git_commit text,
  content_hash bytea NOT NULL CHECK (octet_length(content_hash) = 32),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (epic_id, spec_revision_id),
  FOREIGN KEY (epic_id, parent_revision_id)
    REFERENCES v28.spec_revisions(epic_id, spec_revision_id),
  CHECK ((git_uri IS NULL) = (git_commit IS NULL)),
  CHECK (content_hash = artifact_hash)
);
CREATE INDEX i_v28_specs_epic_created
  ON v28.spec_revisions(epic_id, created_at DESC, spec_revision_id);

CREATE TABLE v28.spec_approvals (
  spec_revision_id uuid PRIMARY KEY,
  epic_id uuid NOT NULL,
  expected_epic_revision bigint NOT NULL CHECK (expected_epic_revision >= 1),
  approval_ref jsonb NOT NULL CHECK (jsonb_typeof(approval_ref) = 'object'),
  reviewer_principal uuid NOT NULL,
  review_evidence_ids uuid[] NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (epic_id, spec_revision_id)
    REFERENCES v28.spec_revisions(epic_id, spec_revision_id)
);

CREATE TABLE v28.decisions (
  decision_id uuid PRIMARY KEY,
  epic_id uuid NOT NULL REFERENCES v28.epics(epic_id),
  supersedes_id uuid,
  actor_principal uuid NOT NULL,
  reason text NOT NULL,
  scope jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(scope) = 'object'),
  content_hash bytea NOT NULL CHECK (octet_length(content_hash) = 32),
  artifact_hash bytea REFERENCES v28.artifact_blobs(artifact_hash),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (epic_id, decision_id),
  FOREIGN KEY (epic_id, supersedes_id) REFERENCES v28.decisions(epic_id, decision_id)
);

CREATE TABLE v28.gate_definitions (
  gate_definition_id uuid NOT NULL,
  version integer NOT NULL CHECK (version >= 1),
  predicate_spec jsonb NOT NULL CHECK (jsonb_typeof(predicate_spec) = 'object'),
  predicate_digest bytea NOT NULL CHECK (octet_length(predicate_digest) = 32),
  evaluator_digest bytea NOT NULL CHECK (octet_length(evaluator_digest) = 32),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (gate_definition_id, version)
);

CREATE TABLE v28.cards (
  card_id uuid PRIMARY KEY,
  epic_id uuid NOT NULL REFERENCES v28.epics(epic_id),
  spec_revision_id uuid NOT NULL,
  title text NOT NULL,
  stage text NOT NULL DEFAULT 'implementation',
  lane text NOT NULL DEFAULT 'default',
  kind text NOT NULL DEFAULT 'implementation',
  severity text NOT NULL DEFAULT 'normal',
  status text NOT NULL DEFAULT 'proposed' CHECK (
    status IN ('proposed','ready','claimed','in_progress','review','done',
               'blocked','deferred','dropped','moved')
  ),
  revision bigint NOT NULL DEFAULT 1 CHECK (revision >= 1),
  priority integer NOT NULL DEFAULT 0,
  acceptance_commands jsonb NOT NULL DEFAULT '[]' CHECK (
    jsonb_typeof(acceptance_commands) = 'array'
  ),
  resume_condition jsonb CHECK (
    resume_condition IS NULL OR jsonb_typeof(resume_condition) = 'object'
  ),
  current_claim_id uuid,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (epic_id, card_id),
  FOREIGN KEY (epic_id, spec_revision_id)
    REFERENCES v28.spec_revisions(epic_id, spec_revision_id),
  CHECK (updated_at >= created_at)
);
CREATE INDEX i_v28_cards_epic_status
  ON v28.cards(epic_id, status, priority DESC, card_id);

CREATE TABLE v28.card_required_gates (
  card_id uuid NOT NULL REFERENCES v28.cards(card_id),
  gate_definition_id uuid NOT NULL,
  gate_version integer NOT NULL CHECK (gate_version >= 1),
  PRIMARY KEY (card_id, gate_definition_id),
  FOREIGN KEY (gate_definition_id, gate_version)
    REFERENCES v28.gate_definitions(gate_definition_id, version)
);

CREATE TABLE v28.repo_path_authorities (
  repo_id uuid PRIMARY KEY,
  lock_version bigint NOT NULL DEFAULT 0 CHECK (lock_version >= 0),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE v28.card_owned_paths (
  card_id uuid NOT NULL REFERENCES v28.cards(card_id),
  repo_id uuid NOT NULL REFERENCES v28.repo_path_authorities(repo_id),
  normalized_path text NOT NULL CHECK (
    length(normalized_path) > 0 AND position(chr(92) in normalized_path) = 0
  ),
  path_kind text NOT NULL CHECK (path_kind IN ('exact','prefix')),
  PRIMARY KEY (card_id, repo_id, normalized_path)
);

CREATE TABLE v28.development_claims (
  claim_id uuid PRIMARY KEY,
  card_id uuid NOT NULL REFERENCES v28.cards(card_id),
  card_revision bigint NOT NULL CHECK (card_revision >= 1),
  owner_principal uuid NOT NULL,
  owner_agent text NOT NULL,
  claim_epoch bigint NOT NULL CHECK (claim_epoch >= 1),
  lease_expires_at timestamptz NOT NULL,
  state text NOT NULL CHECK (state IN ('active','quiescing','released','expired','revoked')),
  execution_generation bigint NOT NULL DEFAULT 0 CHECK (execution_generation >= 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (claim_id, card_id),
  UNIQUE (claim_id, card_id, claim_epoch),
  UNIQUE (card_id, claim_epoch),
  CHECK (updated_at >= created_at)
);
CREATE UNIQUE INDEX u_v28_claim_one_live_per_card
  ON v28.development_claims(card_id) WHERE state IN ('active','quiescing');

ALTER TABLE v28.cards ADD CONSTRAINT f_v28_card_current_claim
  FOREIGN KEY (current_claim_id, card_id)
  REFERENCES v28.development_claims(claim_id, card_id)
  DEFERRABLE INITIALLY DEFERRED;

CREATE TABLE v28.path_claims (
  repo_id uuid NOT NULL,
  normalized_path text NOT NULL CHECK (
    length(normalized_path) > 0 AND position(chr(92) in normalized_path) = 0
  ),
  claim_id uuid NOT NULL,
  card_id uuid NOT NULL,
  claim_epoch bigint NOT NULL CHECK (claim_epoch >= 1),
  expires_at timestamptz NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (repo_id, normalized_path),
  FOREIGN KEY (claim_id, card_id, claim_epoch)
    REFERENCES v28.development_claims(claim_id, card_id, claim_epoch),
  FOREIGN KEY (card_id, repo_id, normalized_path)
    REFERENCES v28.card_owned_paths(card_id, repo_id, normalized_path)
);
CREATE INDEX i_v28_path_claims_card ON v28.path_claims(card_id, claim_id, claim_epoch);

CREATE TABLE v28.claim_transfers (
  transfer_id uuid PRIMARY KEY,
  card_id uuid NOT NULL REFERENCES v28.cards(card_id),
  old_claim_id uuid NOT NULL,
  old_claim_epoch bigint NOT NULL CHECK (old_claim_epoch >= 1),
  new_claim_id uuid NOT NULL UNIQUE,
  new_owner_principal uuid NOT NULL,
  new_owner_agent text NOT NULL,
  initiated_by uuid NOT NULL,
  lease_ms integer NOT NULL CHECK (lease_ms BETWEEN 1 AND 86400000),
  state text NOT NULL CHECK (state IN ('quiescing','completed')),
  captured_dispatch_ids uuid[] NOT NULL,
  quiescence_evidence_id uuid,
  created_at timestamptz NOT NULL DEFAULT now(),
  completed_at timestamptz,
  FOREIGN KEY (old_claim_id, card_id, old_claim_epoch)
    REFERENCES v28.development_claims(claim_id, card_id, claim_epoch),
  CHECK ((state = 'completed') = (completed_at IS NOT NULL)),
  CHECK ((state = 'completed') = (quiescence_evidence_id IS NOT NULL))
);
CREATE UNIQUE INDEX u_v28_transfer_one_open_per_card
  ON v28.claim_transfers(card_id) WHERE state = 'quiescing';

CREATE TABLE v28.card_moves (
  move_id uuid PRIMARY KEY,
  source_card_id uuid NOT NULL UNIQUE,
  target_card_id uuid NOT NULL UNIQUE,
  source_epic_id uuid NOT NULL,
  target_epic_id uuid NOT NULL,
  target_spec_revision_id uuid NOT NULL,
  decision_id uuid NOT NULL,
  reason text NOT NULL,
  actor_principal uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (source_epic_id, source_card_id) REFERENCES v28.cards(epic_id, card_id),
  FOREIGN KEY (target_epic_id, target_card_id) REFERENCES v28.cards(epic_id, card_id),
  FOREIGN KEY (target_epic_id, target_spec_revision_id)
    REFERENCES v28.spec_revisions(epic_id, spec_revision_id),
  FOREIGN KEY (source_epic_id, decision_id) REFERENCES v28.decisions(epic_id, decision_id),
  CHECK (source_card_id <> target_card_id AND source_epic_id <> target_epic_id)
);

CREATE TABLE v28.quota_policies (
  epic_id uuid PRIMARY KEY REFERENCES v28.epics(epic_id),
  unit text NOT NULL DEFAULT 'fixed_reservation' CHECK (unit = 'fixed_reservation'),
  limit_units bigint NOT NULL CHECK (limit_units >= 0),
  version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE v28.quota_reservations (
  reservation_id uuid PRIMARY KEY,
  epic_id uuid NOT NULL,
  card_id uuid NOT NULL,
  dispatch_id uuid NOT NULL UNIQUE,
  amount bigint NOT NULL DEFAULT 1 CHECK (amount = 1),
  state text NOT NULL CHECK (state IN ('held','spent','released','expired')),
  created_at timestamptz NOT NULL DEFAULT now(),
  settled_at timestamptz,
  FOREIGN KEY (epic_id, card_id) REFERENCES v28.cards(epic_id, card_id),
  UNIQUE (reservation_id, dispatch_id, card_id),
  UNIQUE (reservation_id, epic_id),
  CHECK ((state = 'held') = (settled_at IS NULL))
);
CREATE INDEX i_v28_reservation_epic_state ON v28.quota_reservations(epic_id, state);

CREATE TABLE v28.quota_events (
  quota_event_id uuid PRIMARY KEY,
  epic_id uuid NOT NULL,
  reservation_id uuid NOT NULL,
  kind text NOT NULL CHECK (kind IN ('hold','spend','release')),
  amount bigint NOT NULL CHECK (amount = 1),
  effect_id uuid NOT NULL UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (reservation_id, epic_id)
    REFERENCES v28.quota_reservations(reservation_id, epic_id),
  UNIQUE (reservation_id, kind)
);
CREATE UNIQUE INDEX u_v28_quota_one_settlement
  ON v28.quota_events(reservation_id) WHERE kind IN ('spend','release');

CREATE TABLE v28.dispatch_intents (
  dispatch_id uuid PRIMARY KEY,
  card_id uuid NOT NULL REFERENCES v28.cards(card_id),
  card_revision bigint NOT NULL CHECK (card_revision >= 1),
  claim_id uuid NOT NULL,
  claim_epoch bigint NOT NULL CHECK (claim_epoch >= 1),
  kind text NOT NULL CHECK (kind = 'implementation'),
  request_key text NOT NULL CHECK (length(request_key) BETWEEN 1 AND 512),
  cancel_request_key text NOT NULL UNIQUE,
  client_session_key text NOT NULL UNIQUE,
  session_id uuid NOT NULL UNIQUE,
  request_blob_hash bytea NOT NULL REFERENCES v28.artifact_blobs(artifact_hash),
  input_hash bytea NOT NULL CHECK (octet_length(input_hash) = 32),
  reservation_id uuid NOT NULL UNIQUE,
  owner_principal uuid NOT NULL,
  owner_fence bigint NOT NULL DEFAULT 1 CHECK (owner_fence >= 1),
  state text NOT NULL CHECK (
    state IN ('created','submitting','submitted','observed','closed','unknown','cancelled')
  ),
  unknown_kind text CHECK (unknown_kind IN ('delivery','execution','settlement')),
  run_id uuid,
  binding_generation bigint CHECK (binding_generation >= 1),
  driving_generation bigint CHECK (driving_generation >= 0),
  snapshot_status text CHECK (
    snapshot_status IN ('running','waiting','completed','failed','cancelled','blocked_unknown')
  ),
  journal_ref text,
  last_cursor jsonb CHECK (last_cursor IS NULL OR jsonb_typeof(last_cursor) = 'object'),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (claim_id, card_id, claim_epoch)
    REFERENCES v28.development_claims(claim_id, card_id, claim_epoch),
  FOREIGN KEY (reservation_id, dispatch_id, card_id)
    REFERENCES v28.quota_reservations(reservation_id, dispatch_id, card_id),
  CHECK (cancel_request_key = 'v28:cancel:' || dispatch_id::text),
  CHECK (client_session_key = 'v28:' || dispatch_id::text),
  CHECK ((state = 'unknown') = (unknown_kind IS NOT NULL)),
  CHECK ((run_id IS NULL) = (binding_generation IS NULL)),
  CHECK (run_id IS NOT NULL OR driving_generation IS NULL),
  CHECK (updated_at >= created_at)
);
CREATE UNIQUE INDEX u_v28_dispatch_one_active_per_card
  ON v28.dispatch_intents(card_id) WHERE state NOT IN ('closed','cancelled');
CREATE INDEX i_v28_dispatch_recovery
  ON v28.dispatch_intents(updated_at, dispatch_id) WHERE state NOT IN ('closed','cancelled');

ALTER TABLE v28.quota_reservations ADD CONSTRAINT f_v28_reservation_dispatch
  FOREIGN KEY (dispatch_id) REFERENCES v28.dispatch_intents(dispatch_id)
  DEFERRABLE INITIALLY DEFERRED;

CREATE TABLE v28.dispatch_attempts (
  attempt_id uuid PRIMARY KEY,
  dispatch_id uuid NOT NULL REFERENCES v28.dispatch_intents(dispatch_id),
  kind text NOT NULL CHECK (kind IN ('start','drive','cancel')),
  owner_fence bigint NOT NULL CHECK (owner_fence >= 1),
  incarnation_id text NOT NULL,
  state text NOT NULL CHECK (state IN ('permitted','unknown','recorded','reconciled')),
  session_id uuid NOT NULL,
  run_id uuid,
  binding_generation bigint CHECK (binding_generation >= 1),
  driving_generation bigint CHECK (driving_generation >= 0),
  v27_request_key text CHECK (length(v27_request_key) BETWEEN 1 AND 512),
  result_code text CHECK (
    result_code IN ('observed','not_sent','stale_run_fence','uncertain','reconciled')
  ),
  result_digest bytea CHECK (result_digest IS NULL OR octet_length(result_digest) = 32),
  created_at timestamptz NOT NULL DEFAULT now(),
  resolved_at timestamptz,
  CHECK ((kind = 'drive') = (v27_request_key IS NULL)),
  CHECK (
    (kind = 'start' AND run_id IS NULL AND binding_generation IS NULL AND driving_generation IS NULL)
    OR (kind <> 'start' AND run_id IS NOT NULL AND binding_generation IS NOT NULL
        AND driving_generation IS NOT NULL)
  ),
  CHECK (kind <> 'cancel' OR v27_request_key = 'v28:cancel:' || dispatch_id::text),
  CHECK (result_code IS DISTINCT FROM 'stale_run_fence' OR kind = 'cancel'),
  CHECK ((state = 'permitted') = (result_code IS NULL)),
  CHECK ((result_code IS NULL) = (result_digest IS NULL)),
  CHECK ((state = 'unknown') = (coalesce(result_code, '') = 'uncertain')),
  CHECK ((state = 'reconciled') = (coalesce(result_code, '') = 'reconciled')),
  CHECK ((state IN ('recorded','reconciled')) = (resolved_at IS NOT NULL))
);
CREATE UNIQUE INDEX u_v28_attempt_one_unresolved
  ON v28.dispatch_attempts(dispatch_id) WHERE state IN ('permitted','unknown');
CREATE UNIQUE INDEX u_v28_attempt_one_start
  ON v28.dispatch_attempts(dispatch_id) WHERE kind = 'start';
CREATE UNIQUE INDEX u_v28_attempt_one_cancel
  ON v28.dispatch_attempts(dispatch_id) WHERE kind = 'cancel';

CREATE TABLE v28.evidence_refs (
  evidence_id uuid PRIMARY KEY,
  epic_id uuid NOT NULL,
  card_id uuid NOT NULL,
  card_revision bigint NOT NULL CHECK (card_revision >= 1),
  spec_revision_id uuid NOT NULL,
  kind text NOT NULL CHECK (
    kind IN ('command','test','review','git_merge','snapshot','dispatch','quiescence')
  ),
  artifact_hash bytea NOT NULL CHECK (octet_length(artifact_hash) = 32),
  artifact_blob_hash bytea REFERENCES v28.artifact_blobs(artifact_hash),
  external_uri text,
  producer_principal uuid NOT NULL,
  producer_agent text NOT NULL,
  producer_dispatch_id uuid REFERENCES v28.dispatch_intents(dispatch_id),
  producer_run_id uuid,
  producer_effect_id uuid,
  command_digest bytea CHECK (command_digest IS NULL OR octet_length(command_digest) = 32),
  worktree_ref text,
  base_commit text,
  head_commit text,
  exit_code integer,
  output_hash bytea CHECK (output_hash IS NULL OR octet_length(output_hash) = 32),
  quiescence_payload jsonb,
  git_head text,
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (epic_id, card_id) REFERENCES v28.cards(epic_id, card_id),
  FOREIGN KEY (epic_id, spec_revision_id)
    REFERENCES v28.spec_revisions(epic_id, spec_revision_id),
  CHECK ((artifact_blob_hash IS NULL) <> (external_uri IS NULL)),
  CHECK (artifact_blob_hash IS NULL OR artifact_hash = artifact_blob_hash),
  CHECK ((kind = 'quiescence') = (quiescence_payload IS NOT NULL)),
  CHECK (quiescence_payload IS NULL OR (
    artifact_blob_hash IS NOT NULL AND jsonb_typeof(quiescence_payload) = 'object'
  ))
);
CREATE INDEX i_v28_evidence_card_created ON v28.evidence_refs(card_id, created_at, evidence_id);
ALTER TABLE v28.claim_transfers ADD CONSTRAINT f_v28_transfer_evidence
  FOREIGN KEY (quiescence_evidence_id) REFERENCES v28.evidence_refs(evidence_id);

CREATE TABLE v28.execution_receipts (
  receipt_id uuid PRIMARY KEY,
  dispatch_id uuid NOT NULL UNIQUE REFERENCES v28.dispatch_intents(dispatch_id),
  request_key text NOT NULL,
  session_id uuid NOT NULL,
  run_id uuid,
  binding_generation bigint CHECK (binding_generation >= 1),
  original_identity_digest bytea CHECK (
    original_identity_digest IS NULL OR octet_length(original_identity_digest) = 32
  ),
  outcome_digest bytea NOT NULL CHECK (octet_length(outcome_digest) = 32),
  disposition text NOT NULL CHECK (
    disposition IN ('completed','failed','cancelled','known_not_sent')
  ),
  evidence_ids uuid[] NOT NULL DEFAULT '{}',
  residual_debt jsonb CHECK (residual_debt IS NULL OR jsonb_typeof(residual_debt) = 'object'),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (receipt_id, dispatch_id),
  CHECK ((run_id IS NULL) = (binding_generation IS NULL)),
  CHECK ((disposition = 'known_not_sent') = (run_id IS NULL))
);

CREATE TABLE v28.debt_proof_records (
  proof_digest bytea PRIMARY KEY CHECK (octet_length(proof_digest) = 32),
  dispatch_id uuid NOT NULL,
  execution_receipt_id uuid NOT NULL,
  producer_principal uuid NOT NULL,
  producer_agent text NOT NULL,
  source text NOT NULL CHECK (source IN ('v28_pg_no_send','m3_fixture')),
  canonical_bytes bytea NOT NULL CHECK (octet_length(canonical_bytes) BETWEEN 1 AND 1048576),
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (execution_receipt_id, dispatch_id)
    REFERENCES v28.execution_receipts(receipt_id, dispatch_id)
);

CREATE TABLE v28.gate_results (
  gate_result_id uuid PRIMARY KEY,
  card_id uuid NOT NULL REFERENCES v28.cards(card_id),
  card_revision bigint NOT NULL CHECK (card_revision >= 1),
  gate_definition_id uuid NOT NULL,
  gate_version integer NOT NULL CHECK (gate_version >= 1),
  gate_input jsonb NOT NULL CHECK (jsonb_typeof(gate_input) = 'object'),
  input_digest bytea NOT NULL CHECK (octet_length(input_digest) = 32),
  status text NOT NULL CHECK (status IN ('pending','passed','failed','waived')),
  waiver_decision_id uuid REFERENCES v28.decisions(decision_id),
  evaluator_digest bytea NOT NULL CHECK (octet_length(evaluator_digest) = 32),
  evaluated_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (gate_definition_id, gate_version)
    REFERENCES v28.gate_definitions(gate_definition_id, version),
  CHECK ((status = 'waived') = (waiver_decision_id IS NOT NULL))
);
CREATE INDEX i_v28_gate_result_card_latest ON v28.gate_results(
  card_id, gate_definition_id, gate_version, evaluated_at DESC, gate_result_id DESC
);

CREATE TABLE v28.gate_result_evidence (
  gate_result_id uuid NOT NULL REFERENCES v28.gate_results(gate_result_id),
  evidence_id uuid NOT NULL REFERENCES v28.evidence_refs(evidence_id),
  evidence_ordinal integer NOT NULL CHECK (evidence_ordinal >= 0),
  PRIMARY KEY (gate_result_id, evidence_id),
  UNIQUE (gate_result_id, evidence_ordinal)
);

CREATE TABLE v28.export_receipts (
  export_id uuid PRIMARY KEY,
  epic_id uuid NOT NULL REFERENCES v28.epics(epic_id),
  epic_revision bigint NOT NULL CHECK (epic_revision >= 1),
  export_revision bigint NOT NULL CHECK (export_revision >= 1),
  event_watermark bigint NOT NULL CHECK (event_watermark >= 0),
  content_hash bytea NOT NULL CHECK (octet_length(content_hash) = 32),
  target_repo text NOT NULL,
  target_worktree text NOT NULL,
  projection jsonb NOT NULL CHECK (jsonb_typeof(projection) = 'object'),
  result jsonb NOT NULL CHECK (jsonb_typeof(result) = 'object'),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (epic_id, export_revision)
);

CREATE TABLE v28.events (
  event_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  aggregate_type text NOT NULL,
  aggregate_id uuid NOT NULL,
  seq bigint NOT NULL CHECK (seq >= 1),
  event_kind text NOT NULL,
  payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
  payload_digest bytea NOT NULL CHECK (octet_length(payload_digest) = 32),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (aggregate_type, aggregate_id, seq)
);
CREATE INDEX i_v28_events_created ON v28.events(created_at, event_id);

CREATE TABLE v28.command_receipts (
  principal uuid NOT NULL,
  request_key text NOT NULL CHECK (length(request_key) BETWEEN 1 AND 512),
  verb text NOT NULL,
  canonical_bytes bytea NOT NULL,
  request_digest bytea NOT NULL CHECK (octet_length(request_digest) = 32),
  disposition text NOT NULL CHECK (
    disposition IN ('committed','conflict','stale','invalid','rejected','unknown')
  ),
  response jsonb NOT NULL CHECK (jsonb_typeof(response) = 'object'),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (principal, request_key)
);
CREATE INDEX i_v28_command_receipts_created
  ON v28.command_receipts(created_at, principal, request_key);
CREATE FUNCTION v28.raise_append_only() RETURNS trigger
LANGUAGE plpgsql VOLATILE SECURITY INVOKER
SET search_path = pg_catalog, v28 AS $$
BEGIN
  RAISE EXCEPTION '% is append-only', TG_TABLE_SCHEMA || '.' || TG_TABLE_NAME
    USING ERRCODE = '23514', CONSTRAINT = TG_ARGV[0];
END;
$$;

CREATE FUNCTION v28.guard_card_identity() RETURNS trigger
LANGUAGE plpgsql VOLATILE SECURITY INVOKER
SET search_path = pg_catalog, v28 AS $$
BEGIN
  IF ROW(NEW.card_id, NEW.epic_id, NEW.spec_revision_id, NEW.created_at)
     IS DISTINCT FROM
     ROW(OLD.card_id, OLD.epic_id, OLD.spec_revision_id, OLD.created_at) THEN
    RAISE EXCEPTION 'card identity is immutable'
      USING ERRCODE = '23514', CONSTRAINT = 'c_v28_card_identity';
  END IF;
  RETURN NEW;
END;
$$;

CREATE FUNCTION v28.guard_claim_identity() RETURNS trigger
LANGUAGE plpgsql VOLATILE SECURITY INVOKER
SET search_path = pg_catalog, v28 AS $$
BEGIN
  IF ROW(NEW.claim_id, NEW.card_id, NEW.card_revision, NEW.claim_epoch,
         NEW.owner_principal, NEW.owner_agent, NEW.created_at)
     IS DISTINCT FROM
     ROW(OLD.claim_id, OLD.card_id, OLD.card_revision, OLD.claim_epoch,
         OLD.owner_principal, OLD.owner_agent, OLD.created_at) THEN
    RAISE EXCEPTION 'claim identity is immutable'
      USING ERRCODE = '23514', CONSTRAINT = 'c_v28_claim_identity';
  END IF;
  RETURN NEW;
END;
$$;

CREATE FUNCTION v28.guard_transfer_identity() RETURNS trigger
LANGUAGE plpgsql VOLATILE SECURITY INVOKER
SET search_path = pg_catalog, v28 AS $$
BEGIN
  IF ROW(NEW.transfer_id, NEW.card_id, NEW.old_claim_id, NEW.old_claim_epoch,
         NEW.new_claim_id, NEW.new_owner_principal, NEW.new_owner_agent,
         NEW.initiated_by, NEW.lease_ms, NEW.captured_dispatch_ids, NEW.created_at)
     IS DISTINCT FROM
     ROW(OLD.transfer_id, OLD.card_id, OLD.old_claim_id, OLD.old_claim_epoch,
         OLD.new_claim_id, OLD.new_owner_principal, OLD.new_owner_agent,
         OLD.initiated_by, OLD.lease_ms, OLD.captured_dispatch_ids, OLD.created_at)
     OR OLD.state = 'completed' THEN
    RAISE EXCEPTION 'claim transfer is immutable'
      USING ERRCODE = '23514', CONSTRAINT = 'c_v28_transfer_identity';
  END IF;
  RETURN NEW;
END;
$$;

CREATE FUNCTION v28.guard_dispatch_identity() RETURNS trigger
LANGUAGE plpgsql VOLATILE SECURITY INVOKER
SET search_path = pg_catalog, v28 AS $$
BEGIN
  IF ROW(NEW.dispatch_id, NEW.card_id, NEW.card_revision, NEW.claim_id,
         NEW.claim_epoch, NEW.kind, NEW.request_key, NEW.cancel_request_key,
         NEW.client_session_key, NEW.session_id, NEW.request_blob_hash,
         NEW.input_hash, NEW.reservation_id, NEW.owner_principal, NEW.created_at)
     IS DISTINCT FROM
     ROW(OLD.dispatch_id, OLD.card_id, OLD.card_revision, OLD.claim_id,
         OLD.claim_epoch, OLD.kind, OLD.request_key, OLD.cancel_request_key,
         OLD.client_session_key, OLD.session_id, OLD.request_blob_hash,
         OLD.input_hash, OLD.reservation_id, OLD.owner_principal, OLD.created_at)
     OR NEW.owner_fence < OLD.owner_fence THEN
    RAISE EXCEPTION 'dispatch identity or fence violation'
      USING ERRCODE = '23514', CONSTRAINT = 'c_v28_dispatch_identity';
  END IF;
  RETURN NEW;
END;
$$;

CREATE FUNCTION v28.guard_attempt_identity() RETURNS trigger
LANGUAGE plpgsql VOLATILE SECURITY INVOKER
SET search_path = pg_catalog, v28 AS $$
BEGIN
  IF ROW(NEW.attempt_id, NEW.dispatch_id, NEW.kind, NEW.owner_fence,
         NEW.incarnation_id, NEW.session_id, NEW.run_id, NEW.binding_generation,
         NEW.driving_generation, NEW.v27_request_key, NEW.created_at)
     IS DISTINCT FROM
     ROW(OLD.attempt_id, OLD.dispatch_id, OLD.kind, OLD.owner_fence,
         OLD.incarnation_id, OLD.session_id, OLD.run_id, OLD.binding_generation,
         OLD.driving_generation, OLD.v27_request_key, OLD.created_at)
     OR NOT (
       (OLD.state = 'permitted' AND NEW.state IN ('unknown','recorded','reconciled'))
       OR (OLD.state = 'unknown' AND NEW.state = 'reconciled')
     ) THEN
    RAISE EXCEPTION 'dispatch attempt identity or transition violation'
      USING ERRCODE = '23514', CONSTRAINT = 'c_v28_attempt_identity';
  END IF;
  RETURN NEW;
END;
$$;

CREATE TRIGGER t_v28_schema_migrations_immutable
  BEFORE UPDATE OR DELETE OR TRUNCATE ON v28.schema_migrations
  FOR EACH STATEMENT EXECUTE FUNCTION v28.raise_append_only('c_v28_schema_migrations_immutable');
CREATE TRIGGER t_v28_artifact_blobs_immutable
  BEFORE UPDATE OR DELETE OR TRUNCATE ON v28.artifact_blobs
  FOR EACH STATEMENT EXECUTE FUNCTION v28.raise_append_only('c_v28_artifact_blobs_immutable');
CREATE TRIGGER t_v28_spec_revisions_immutable
  BEFORE UPDATE OR DELETE OR TRUNCATE ON v28.spec_revisions
  FOR EACH STATEMENT EXECUTE FUNCTION v28.raise_append_only('c_v28_spec_revisions_immutable');
CREATE TRIGGER t_v28_spec_approvals_immutable
  BEFORE UPDATE OR DELETE OR TRUNCATE ON v28.spec_approvals
  FOR EACH STATEMENT EXECUTE FUNCTION v28.raise_append_only('c_v28_spec_approvals_immutable');
CREATE TRIGGER t_v28_decisions_immutable
  BEFORE UPDATE OR DELETE OR TRUNCATE ON v28.decisions
  FOR EACH STATEMENT EXECUTE FUNCTION v28.raise_append_only('c_v28_decisions_immutable');
CREATE TRIGGER t_v28_gate_definitions_immutable
  BEFORE UPDATE OR DELETE OR TRUNCATE ON v28.gate_definitions
  FOR EACH STATEMENT EXECUTE FUNCTION v28.raise_append_only('c_v28_gate_definitions_immutable');
CREATE TRIGGER t_v28_card_required_gates_immutable
  BEFORE UPDATE OR DELETE OR TRUNCATE ON v28.card_required_gates
  FOR EACH STATEMENT EXECUTE FUNCTION v28.raise_append_only('c_v28_card_required_gates_immutable');
CREATE TRIGGER t_v28_card_owned_paths_immutable
  BEFORE UPDATE OR DELETE OR TRUNCATE ON v28.card_owned_paths
  FOR EACH STATEMENT EXECUTE FUNCTION v28.raise_append_only('c_v28_card_owned_paths_immutable');
CREATE TRIGGER t_v28_card_moves_immutable
  BEFORE UPDATE OR DELETE OR TRUNCATE ON v28.card_moves
  FOR EACH STATEMENT EXECUTE FUNCTION v28.raise_append_only('c_v28_card_moves_immutable');
CREATE TRIGGER t_v28_quota_events_immutable
  BEFORE UPDATE OR DELETE OR TRUNCATE ON v28.quota_events
  FOR EACH STATEMENT EXECUTE FUNCTION v28.raise_append_only('c_v28_quota_events_immutable');
CREATE TRIGGER t_v28_evidence_refs_immutable
  BEFORE UPDATE OR DELETE OR TRUNCATE ON v28.evidence_refs
  FOR EACH STATEMENT EXECUTE FUNCTION v28.raise_append_only('c_v28_evidence_refs_immutable');
CREATE TRIGGER t_v28_execution_receipts_immutable
  BEFORE UPDATE OR DELETE OR TRUNCATE ON v28.execution_receipts
  FOR EACH STATEMENT EXECUTE FUNCTION v28.raise_append_only('c_v28_execution_receipts_immutable');
CREATE TRIGGER t_v28_debt_proof_records_immutable
  BEFORE UPDATE OR DELETE OR TRUNCATE ON v28.debt_proof_records
  FOR EACH STATEMENT EXECUTE FUNCTION v28.raise_append_only('c_v28_debt_proof_records_immutable');
CREATE TRIGGER t_v28_gate_results_immutable
  BEFORE UPDATE OR DELETE OR TRUNCATE ON v28.gate_results
  FOR EACH STATEMENT EXECUTE FUNCTION v28.raise_append_only('c_v28_gate_results_immutable');
CREATE TRIGGER t_v28_gate_result_evidence_immutable
  BEFORE UPDATE OR DELETE OR TRUNCATE ON v28.gate_result_evidence
  FOR EACH STATEMENT EXECUTE FUNCTION v28.raise_append_only('c_v28_gate_result_evidence_immutable');
CREATE TRIGGER t_v28_export_receipts_immutable
  BEFORE UPDATE OR DELETE OR TRUNCATE ON v28.export_receipts
  FOR EACH STATEMENT EXECUTE FUNCTION v28.raise_append_only('c_v28_export_receipts_immutable');
CREATE TRIGGER t_v28_events_immutable
  BEFORE UPDATE OR DELETE OR TRUNCATE ON v28.events
  FOR EACH STATEMENT EXECUTE FUNCTION v28.raise_append_only('c_v28_events_immutable');
CREATE TRIGGER t_v28_command_receipts_immutable
  BEFORE UPDATE OR DELETE OR TRUNCATE ON v28.command_receipts
  FOR EACH STATEMENT EXECUTE FUNCTION v28.raise_append_only('c_v28_command_receipts_immutable');

CREATE TRIGGER t_v28_cards_identity BEFORE UPDATE ON v28.cards
  FOR EACH ROW EXECUTE FUNCTION v28.guard_card_identity();
CREATE TRIGGER t_v28_claims_identity BEFORE UPDATE ON v28.development_claims
  FOR EACH ROW EXECUTE FUNCTION v28.guard_claim_identity();
CREATE TRIGGER t_v28_transfers_identity BEFORE UPDATE ON v28.claim_transfers
  FOR EACH ROW EXECUTE FUNCTION v28.guard_transfer_identity();
CREATE TRIGGER t_v28_dispatch_identity BEFORE UPDATE ON v28.dispatch_intents
  FOR EACH ROW EXECUTE FUNCTION v28.guard_dispatch_identity();
CREATE TRIGGER t_v28_attempt_identity BEFORE UPDATE ON v28.dispatch_attempts
  FOR EACH ROW EXECUTE FUNCTION v28.guard_attempt_identity();

REVOKE ALL ON ALL TABLES IN SCHEMA v28 FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA v28 FROM PUBLIC;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA v28 FROM PUBLIC;
GRANT USAGE ON SCHEMA v28 TO v28_read, v28_agent, v28_coordinator, v28_admin, v28_service;

GRANT SELECT ON v28.schema_migrations, v28.epics, v28.spec_revisions,
  v28.spec_approvals, v28.decisions, v28.gate_definitions, v28.cards,
  v28.card_required_gates, v28.card_owned_paths, v28.repo_path_authorities,
  v28.development_claims, v28.path_claims, v28.claim_transfers, v28.card_moves,
  v28.quota_policies, v28.quota_reservations, v28.quota_events, v28.dispatch_intents,
  v28.dispatch_attempts, v28.evidence_refs, v28.execution_receipts, v28.debt_proof_records,
  v28.gate_results, v28.gate_result_evidence, v28.export_receipts, v28.events,
  v28.command_receipts
TO v28_read;

GRANT SELECT ON v28.schema_migrations TO v28_service;
GRANT SELECT, INSERT ON v28.artifact_blobs, v28.spec_revisions, v28.spec_approvals,
  v28.decisions, v28.gate_definitions, v28.card_required_gates, v28.card_owned_paths,
  v28.card_moves, v28.quota_events, v28.evidence_refs, v28.execution_receipts,
  v28.debt_proof_records, v28.gate_results, v28.gate_result_evidence,
  v28.export_receipts, v28.events, v28.command_receipts
TO v28_service;
GRANT SELECT, INSERT, UPDATE ON v28.epics, v28.cards, v28.repo_path_authorities,
  v28.development_claims, v28.claim_transfers, v28.quota_policies,
  v28.quota_reservations, v28.dispatch_intents, v28.dispatch_attempts
TO v28_service;
GRANT SELECT, INSERT, UPDATE, DELETE ON v28.path_claims TO v28_service;
GRANT USAGE, SELECT ON SEQUENCE v28.events_event_id_seq TO v28_service;
