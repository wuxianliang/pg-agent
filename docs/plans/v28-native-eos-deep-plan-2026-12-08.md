# V28 Native EOS — Implementation-Ready Deep Plan

**Status** · Plan only. This revision requires independent semantic review and separate implementation authorization.
**Architecture** · `docs/designs/v28-native-eos-2026-12-08.md`
**Task specification** · `docs/specs/v28-deep-plan-spec.md`
**Review basis** · `docs/reviews/v28-deep-plan-review-2026-12-08.md`, including the third review of `2b5cc1883e4247895e2a2090cb6b270a37a088fadd2e579c755607247e0e7f7b`.

## 1. Scope and authority

The first slice covers one Card, one PostgreSQL database, and one trusted host. V28 owns EOS control state in PostgreSQL. V27 supplies session control and bounded drive through the existing N1 API. V24 owns session bindings, runs, effects, execution claims, and effect receipts. Git supplies workspace and artifact provenance and receives the one-way `_eos/` projection.

A Development Claim fences Card and path ownership. A V28 ExecutionReceipt records observed execution facts and their identity. Usage settlement, cleanup proof, Gate evaluation, and Card acceptance have separate guards and receipts.

This revision uses canonical UUIDs for application principals and reserves a separate UUID for internal command receipts. A successful M3 test that proves clearance after V27 execution uses the fixture-only proof capability in §3.3. The production composition keeps release and acceptance blocked when execution-domain proof is unavailable. A definitive start no-send closes the local invocation path and permits a single quota release. An authoritative stale cancel closes that cancel attempt and leaves execution and quota to reconciliation under the original identity.

The approved exclusions apply, including V24/V27 production edits, a second execution runtime, automatic verification, projection rebuild, local V28 authority, V28 adaptation of `steer/respond`, and LoopX, gnomon, or V26 runtime dependencies.

## 2. PostgreSQL schema and migration

### 2.1 Bootstrap and installation order

The trusted bootstrap identity serializes bootstrap per cluster. It creates all six group roles and the two group edges in one transaction. On repeat it verifies role attributes and edges. A partial or mismatched layout fails with `migration_mismatch`.

```sql
CREATE ROLE v28_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
  NOINHERIT NOREPLICATION NOBYPASSRLS;
CREATE ROLE v28_read NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
  INHERIT NOREPLICATION NOBYPASSRLS;
CREATE ROLE v28_agent NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
  INHERIT NOREPLICATION NOBYPASSRLS;
CREATE ROLE v28_coordinator NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
  INHERIT NOREPLICATION NOBYPASSRLS;
CREATE ROLE v28_admin NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
  INHERIT NOREPLICATION NOBYPASSRLS;
CREATE ROLE v28_service NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
  INHERIT NOREPLICATION NOBYPASSRLS;

GRANT v28_agent TO v28_coordinator;
GRANT v28_coordinator TO v28_admin;
```

Bootstrap grants `CREATE` on the attested database to `v28_owner`. Deployment supplies a migration identity allowed to `SET ROLE v28_owner` and a distinct repository login with `v28_service` membership. Verify additional login memberships against a deployment allowlist. The service login has no membership path to `v28_owner` or the V24 groups. Application roles and principal UUIDs come from authenticated context. `v28_read` is a trusted database audit role, separate from resource-filtered application reads.

The runner uses one `READ COMMITTED` transaction. Acquire `pg_advisory_xact_lock(1446139954, 1)` in a separate statement before reading migration state, then use `SET LOCAL ROLE v28_owner` and `SET LOCAL search_path = pg_catalog, pg_temp`. For a fresh install, execute §§2.2–2.3 in order, verify the catalog and grants, and insert the marker before commit. For an existing namespace, require the exact v1 marker, raw SQL digest, and live fingerprint. An exact repeat performs no DDL and changes no rows. Any other state fails closed. Service startup verifies the same baseline before enabling writes.

### 2.2 Version-1 DDL

Concatenate the SQL blocks in §§2.2–2.3 in order for `v28/storage/schema.sql`. Bootstrap SQL is separate. The repository uses database time for authority timestamps. UUIDs come from validated requests, authenticated context, or repository allocation.

```sql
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
```

### 2.3 Triggers and grants

The owner installs functions and triggers before granting runtime access. The append-only statement trigger raises `23514` even when an update or delete matches zero rows.

```sql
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
```

The owner needs function `EXECUTE` when creating the triggers. The service exercises the triggers through table operations. Test guards as owner and effective permissions as service. Agent, coordinator, and admin groups have no direct table DML. `v28_read` has no blob-table access. V28 grants apply to V28 objects and the bootstrap privilege on the attested database.

### 2.4 Catalog fingerprint, drift vectors, and rollback

The marker is `(1, 'v28-native-eos-schema-v1', ddl_sha256, catalog_sha256)`. Hash the raw UTF-8 `schema.sql` bytes without whitespace or line-ending normalization. Use the following live catalog query with the migration search path and the PostgreSQL major supplied by the validated scratch baseline. Catalog object references are rendered symbolically.

```sql
WITH
ns AS (
  SELECT oid, nspname, nspowner, nspacl
  FROM pg_namespace WHERE nspname = 'v28'
),
r AS (
  SELECT c.* FROM pg_class c JOIN ns ON c.relnamespace = ns.oid
),
f AS (
  SELECT p.*, p.proname || '(' || pg_get_function_identity_arguments(p.oid) || ')' AS ident
  FROM pg_proc p JOIN ns ON p.pronamespace = ns.oid
),
vr AS (
  SELECT * FROM pg_roles WHERE rolname IN (
    'v28_owner','v28_read','v28_agent','v28_coordinator','v28_admin','v28_service'
  )
),
da AS (
  SELECT d.*, ns.nspname
  FROM pg_default_acl d
  LEFT JOIN ns ON ns.oid = d.defaclnamespace
  WHERE (d.defaclrole = (SELECT oid FROM vr WHERE rolname = 'v28_owner')
         AND d.defaclnamespace = 0)
     OR d.defaclnamespace = (SELECT oid FROM ns)
),
acl_source AS (
  SELECT 'schema' AS k, nspname::text AS ident,
    coalesce(nspacl, acldefault('n', nspowner)) AS acl FROM ns
  UNION ALL
  SELECT CASE WHEN relkind = 'S' THEN 'sequence' ELSE 'relation' END,
    relname::text, coalesce(relacl, acldefault(
      CASE WHEN relkind = 'S' THEN 's'::"char" ELSE 'r'::"char" END, relowner
    ))
  FROM r WHERE relkind IN ('r','p','v','m','S','f')
  UNION ALL
  SELECT 'function', ident, coalesce(proacl, acldefault('f', proowner)) FROM f
  UNION ALL
  SELECT 'column', r.relname::text || '.' || a.attname::text, a.attacl
  FROM r JOIN pg_attribute a ON a.attrelid = r.oid
  WHERE a.attnum > 0 AND NOT a.attisdropped AND a.attacl IS NOT NULL
  UNION ALL
  SELECT 'default', pg_get_userbyid(defaclrole)::text || '/' ||
    coalesce(nspname::text, '') || '/' || defaclobjtype::text, defaclacl FROM da
)
SELECT 'schema' AS section, jsonb_build_array(nspname, pg_get_userbyid(nspowner)) AS item FROM ns
UNION ALL
SELECT 'relations', jsonb_build_array(
  relname, relkind, relpersistence, pg_get_userbyid(relowner),
  relrowsecurity, relforcerowsecurity, relispartition, reloptions
) FROM r
UNION ALL
SELECT 'columns', jsonb_build_array(
  r.relname, a.attnum, a.attname, format_type(a.atttypid, a.atttypmod),
  a.attnotnull, a.attidentity, a.attgenerated, a.attisdropped,
  pg_get_expr(d.adbin, d.adrelid, false), cn.nspname, co.collname
)
FROM r JOIN pg_attribute a ON a.attrelid = r.oid
LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
LEFT JOIN pg_collation co ON co.oid = a.attcollation
LEFT JOIN pg_namespace cn ON cn.oid = co.collnamespace
WHERE r.relkind IN ('r','p','v','m','f') AND a.attnum > 0
UNION ALL
SELECT 'constraints', jsonb_build_array(
  r.relname, c.conname, c.contype, c.condeferrable, c.condeferred,
  c.convalidated, c.connoinherit, pg_get_constraintdef(c.oid, false)
) FROM pg_constraint c LEFT JOIN r ON c.conrelid = r.oid
WHERE c.connamespace = (SELECT oid FROM ns)
UNION ALL
SELECT 'indexes', jsonb_build_array(
  r.relname, i.relname, x.indisunique, x.indisprimary, x.indisvalid,
  x.indisready, x.indislive, pg_get_indexdef(x.indexrelid, 0, false),
  pg_get_expr(x.indpred, x.indrelid, false)
) FROM pg_index x JOIN r ON x.indrelid = r.oid JOIN pg_class i ON i.oid = x.indexrelid
UNION ALL
SELECT 'sequences', jsonb_build_array(
  relname, format_type(seqtypid, NULL), seqstart, seqincrement, seqmax,
  seqmin, seqcache, seqcycle
) FROM pg_sequence JOIN r ON seqrelid = r.oid
UNION ALL
SELECT 'triggers', jsonb_build_array(
  r.relname, t.tgname, t.tgenabled, pg_get_triggerdef(t.oid, false)
) FROM pg_trigger t JOIN r ON t.tgrelid = r.oid WHERE NOT t.tgisinternal
UNION ALL
SELECT 'functions', jsonb_build_array(
  ident, pg_get_function_result(f.oid), l.lanname, pg_get_userbyid(proowner),
  provolatile, prosecdef, proconfig, prokind,
  CASE WHEN prokind <> 'a' THEN pg_get_functiondef(f.oid) END
) FROM f JOIN pg_language l ON l.oid = f.prolang
UNION ALL
SELECT 'acl_objects', jsonb_build_array(k, ident) FROM acl_source
UNION ALL
SELECT 'acls', jsonb_build_array(
  s.k, s.ident, pg_get_userbyid(a.grantor),
  CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee)::text END,
  a.privilege_type, a.is_grantable
) FROM acl_source s CROSS JOIN LATERAL aclexplode(s.acl) a
UNION ALL
SELECT 'roles', jsonb_build_array(
  rolname, rolsuper, rolcreatedb, rolcreaterole, rolinherit, rolcanlogin,
  rolreplication, rolbypassrls, rolconnlimit, rolconfig
) FROM vr
UNION ALL
SELECT 'group_edges', jsonb_build_array(
  parent.rolname, child.rolname, m.admin_option,
  to_jsonb(m)->'inherit_option', to_jsonb(m)->'set_option'
) FROM pg_auth_members m JOIN vr parent ON parent.oid = m.roleid
JOIN vr child ON child.oid = m.member
UNION ALL
SELECT 'extensions', jsonb_build_array(extname, extversion)
FROM pg_extension WHERE extnamespace = (SELECT oid FROM ns)
UNION ALL
SELECT 'namespace_objects', jsonb_build_array(
  a.type, a.object_names, a.object_args, d.deptype
) FROM pg_depend d
CROSS JOIN LATERAL pg_identify_object_as_address(d.classid, d.objid, d.objsubid) a
WHERE d.refclassid = 'pg_namespace'::regclass
  AND d.refobjid = (SELECT oid FROM ns)
UNION ALL
SELECT 'types', jsonb_build_array(
  t.typname, t.typtype, pg_get_userbyid(t.typowner), t.typacl IS NOT NULL
) FROM pg_type t JOIN ns ON t.typnamespace = ns.oid
UNION ALL
SELECT 'policies', jsonb_build_array(
  r.relname, p.polname, p.polcmd, p.polpermissive,
  pg_get_expr(p.polqual, p.polrelid, false), pg_get_expr(p.polwithcheck, p.polrelid, false)
) FROM pg_policy p JOIN r ON p.polrelid = r.oid
UNION ALL
SELECT 'rules', jsonb_build_array(r.relname, w.rulename, pg_get_ruledef(w.oid, false))
FROM pg_rewrite w JOIN r ON w.ev_class = r.oid;
```

Initialize each named section to `[]`. Decode each `item` as a JSON array, preserving types, `null`, field positions, and nested array order. Sort the rows in each section lexicographically by `canonical_json_bytes(item)`. Compute lowercase hexadecimal SHA-256 of `canonical_json_bytes({"v":1,"sections":sections})`. ACL tuples use `[kind, identity, grantor, grantee, privilege, grantable]`. Independently check group-to-login membership by role name, including admin, inheritance, and role-setting options available on the active major. Reject unexpected parents of V28 groups, unlisted members, and unexpected effective privileges, including service access to V24 objects.

M1 records reviewed raw DDL and fresh catalog hashes in `migrations.py`. Key the catalog constant by supported PostgreSQL major. Generate the catalog constant using the reviewed SQL in a fresh fixture, independent of any migration marker. Version 1 admits exactly §§2.2–2.3 and their PostgreSQL-generated objects. Data rows, marker values, and current sequence values are outside the catalog projection.

Assert a matching fingerprint on fresh fixtures with different OIDs and on repeated migration. Individually reject a changed DDL byte, forged or missing marker, unknown version, extra table/type/view/index/function/trigger/extension, changed FK deferral or index predicate, changed column definition, changed function body/owner/security/search path, disabled trigger, unexpected column privilege, `PUBLIC` execute, direct agent DML, and drifted role flags or edges. Assert the UUID principal columns, proof-record guard and grants, and attempt constraints are part of the fingerprint. Changing data rows and advancing the identity sequence preserve the fingerprint. Inject failure before the marker insert and assert complete DDL rollback.

Production rollback stops writes and preserves data for a reviewed forward repair. Destructive teardown is confined to attested scratch fixtures.

## 3. Command contracts

### 3.1 Values, principals, and canonical bytes

`T?` requires a key whose value may be `null`. `T[]` is an ordered array. Declared DTO objects are closed. `J` is an explicitly opaque JSON object. Reject duplicate or empty object keys, invalid UTF-8, NUL, and nonfinite numbers. Deep-freeze validated DTOs.

| Type | Wire contract |
|---|---|
| `U` | Canonical lowercase hyphenated UUID. |
| `Principal` | `U` in the V28 application identity namespace. Supplied by trusted context or registry. Persist as PostgreSQL `uuid`. |
| `S` | Nonempty UTF-8 string without NUL. |
| `N`, `P`, `I` | Nonnegative signed-64-bit integer, positive signed-64-bit integer, and signed-32-bit integer. Reject `bool` and fractional values. Cap fields stored as SQL `integer` at the signed-32-bit limit. |
| `B`, `H`, `Bytes` | JSON boolean, 64 lowercase hex characters encoding SHA-256, and standard RFC 4648 padded Base64. For `Bytes`, decode strictly and require exact re-encoding. The empty byte sequence uses `""`. |
| `Key`, `Time`, `Commit` | `S` of 1–512 characters, UTC RFC 3339 with six fractional digits and `Z`, and lowercase 40- or 64-digit Git object ID. |
| `Lease` | Integer from 1 to 86,400,000 milliseconds. A null `Lease?` selects 2,700,000 milliseconds. |

The trusted resolver maps a verified authentication subject to exactly one registered `Principal`, application role, and authorized agent identity. Reject missing, ambiguous, and noncanonical mappings before receipt lookup. Principal UUIDs stay stable across credential and agent changes. The same `Principal` type applies to Claim and intent owners, transfer initiator and target, Decision actor, Spec reviewer, EvidenceRef and proof producer, event actor, and command receipt identity. SQL login and role names stay text deployment identifiers. The internal command receipt principal is the reserved UUID `00000000-0000-0000-0000-000000000028`. Public authentication and target assignment reject this UUID. The internal executor injects it with a capability and includes the originating application actor in phase audit where a public command initiated the phase.

The trusted composition separately maps the application owner to the UUID of the actual V24 session principal for the configured V27 API instance. Validate both identities. Store that execution UUID in `StoredStart.principal` and reuse it for every N1 call on the intent, including coordinator recovery. V28 authorization still uses the authenticated application actor and locked claim/intent identity. Reusing a credential, passing a UUID in JSON, or knowing the V24 UUID confers no application role.

For writes the canonical value is `{"v":1,"verb":verb,"request":dto_without_request_key}`. Normalize paths first. Hash the output of V27 `canonical_json_bytes` using SHA-256. The encoding uses UTF-8, sorted object keys, explicit nulls, ordered arrays, and no Unicode normalization or insignificant whitespace. Use decoded 32-byte values in PostgreSQL digest columns. Hash artifact content over decoded bytes and canonical JSON blobs over their exact UTF-8 bytes. Bound raw blob bytes to 1 MiB. `AP8=` encodes `00 ff`. Reject `AP9=`, `AP8`, and whitespace-padded forms. Receipt identity is `(Principal, request_key)`. [V27 canonical JSON](../../v27/session/models.py#L131)

### 3.2 Shared nested DTOs

```text
PathSpec = {repo_id:U, path:S, path_kind:exact|prefix}
GateRef = {gate_definition_id:U, version:P}
AcceptanceCommand = {argv:S[]}
ApprovalRef = {uri:S, artifact_hash:H, git_commit:Commit?}
AcceptancePolicy = {require_review_evidence:B}
ResumeCondition = {decision_id:U?}
PredicateSpec = {required_evidence_kinds:EvidenceKind[], require_command_success:B}
Workspace = {repo_id:U, worktree_ref:S, base_commit:Commit, head_commit:Commit}
DispatchInput = {messages:StartMessage[]}
StartMessage = {role:user, content:S}
Budget = {steps:P, tokens:N, tool_calls:N, wall_ms:P}
StartConfig = {endpoint:S, input:DispatchInput, budget:Budget, catalog:J}
StoredStart = {v:1, principal:U, client_session_key:S, session_id:U,
               request_key:Key, endpoint:S, input:DispatchInput, budget:Budget,
               catalog:J, scope_id:U, owner_fiber_id:U?, catalog_digest:H,
               start_request_digest:H}
EvidenceKind = command|test|review|git_merge|snapshot|dispatch|quiescence
EvidencePair = {evidence_id:U, artifact_hash:H}
EvidenceInput = {evidence_id:U, card_id:U, kind:EvidenceKind, artifact_hash:H,
                 artifact_blob_hash:H?, external_uri:S?, producer_dispatch_id:U?,
                 producer_run_id:U?, producer_effect_id:U?, command_digest:H?,
                 worktree_ref:S?, base_commit:Commit?, head_commit:Commit?,
                 exit_code:I?, output_hash:H?, git_head:Commit?,
                 quiescence_payload:QuiescencePayload?}
GateInput = {card_id:U, card_revision:P, spec_revision_id:U, spec_content_hash:H,
             repo_id:U, base_commit:Commit, head_commit:Commit,
             acceptance_commands_digest:H, evidence:EvidencePair[],
             gate_definition_id:U, gate_version:P, predicate_digest:H}
Cursor = {v:1, session_id:U, run_id:U, binding_generation:N,
          registration_generation:N, epoch_no:N, after_event_seq:N,
          after_revision:N, incarnation_id:S}
Wake = {ready:B, reason:terminal|interaction|epoch|event|none}
Snapshot = {status:running|waiting|completed|failed|cancelled|blocked_unknown,
            scope_id:U?, driving_generation:N?, waiting_interaction_id:S?,
            snapshot_digest:H}
Observation = {dispatch_id:U, state:IntentState, session_id:U, run_id:U,
               binding_generation:P, snapshot:Snapshot, cursor:Cursor,
               wake:Wake?, cursor_reset:B}
V27Error = {code:S, retryable:B}
NormalizedV27Envelope = {v:1, ok:B, disposition:committed|replay|conflict|stale|invalid|unknown,
                         session_id:U, run_id:U?, binding_generation:N?,
                         snapshot:J?, cursor:Cursor?, wake:Wake?,
                         delivery:Delivery?, error:V27Error?}
Delivery = accepted|not_dispatched|delivery_uncertain
```

- Normalize repo-relative POSIX paths by collapsing repeated `/` and `.` segments and removing trailing `/`. Reject absolute or empty paths, `..` segments, NUL, backslash, and `*`, `?`, `[` or `]`. Reject normalized empty values, duplicate `(repo_id, path)` pairs, and duplicate required Gate definition IDs. Compare case and code points exactly. An acceptance command has at least one argument. Its argv is data for hashing and verification.
- Require nonempty `DispatchInput.messages`. Constrain the budget to the configured slice and the V24 field ranges, with `steps` and `tool_calls` bounded by `2^31-1`. `catalog` uses V27's opaque JSON object and must match the registered tool-free catalog by digest. Build `StoredStart` from the validated `StartConfig` and trusted resolution. `start_request_digest` covers the exact object with `principal`, `client_session_key`, `input`, `budget`, `request_key`, `endpoint`, and `catalog`. `input_hash` covers `input`. The full `StoredStart` encoding determines `request_blob_hash`. The seven start-request fields construct the actual `StartRequest`. Reserve the `v28:cancel:` prefix from caller-specified V27 start keys.
- `EvidenceInput` requires exactly one storage locator. The service derives Epic, Card revision, Spec revision, `producer_principal:Principal`, and authorized producer agent. For `command` and `test`, require `command_digest`, `worktree_ref`, `base_commit`, `head_commit`, `git_head`, `exit_code`, and `output_hash`. Dispatch-bound Evidence requires matching dispatch/run and trusted producer receipt. A supplied effect ID must occur in that receipt. Quiescence Evidence uses the rules in §3.3. Store candidate brief bytes for review in the bounded immutable content store and restrict approved use to a recorded approval. Other eligible blobs are dispatch requests and small trusted receipts. General evidence content uses URI and hash.
- Validate typed V27 `ResponseEnvelope` values first. Normalize absent optional mapping fields to `null`. Use V27's closed error set and matching `ok`, `disposition`, and `error` rules. Require envelope, cursor, and snapshot identity to agree where present. Preserve explicit zero and null in the driving-generation extraction. Read waiting interaction ID from `waiting_interaction.interaction_id` when present. Hash the complete V27 snapshot before projecting the closed `Snapshot` fields. Validate the closed cursor and construct it with `Cursor.from_mapping`. `Wake.ready` equals `reason != "none"`. [V27 wire models](../../v27/session/models.py#L270) · [V27 snapshot projection](../../v27/runtime/worker.py#L317)

### 3.3 Quiescence payload and trusted debt proof

```text
DebtFacts = {pending_work:false, recovery_has_more:false,
             open_effect_ids:U[], residual_debt_ids:S[]}
DebtProof = {pending_work:false, recovery_has_more:false,
             open_effect_ids:U[], residual_debt_ids:S[], proof_digest:H}
DispatchProof = {dispatch_id:U, session_id:U, outcome:executed|known_not_sent,
                 run_id:U?, binding_generation:P?, execution_receipt_id:U,
                 terminal_digest:H, cleanup:complete, debt:DebtProof}
QuiescencePayload = {v:1, card_id:U, card_revision:P, claim_id:U, claim_epoch:P,
                     transfer_id:U?, dispatches:DispatchProof[],
                     producer_principal:Principal, producer_agent:S, issued_at:Time,
                     content_hash:H}

TrustedDebtRecord = {v:1, source:v28_pg_no_send|m3_fixture,
                     card_id:U, card_revision:P, claim_id:U, claim_epoch:P,
                     transfer_id:U?, dispatch_id:U, owner_fence:P, session_id:U,
                     outcome:executed|known_not_sent, run_id:U?, binding_generation:P?,
                     execution_receipt_id:U, terminal_digest:H, cleanup:complete,
                     debt:DebtFacts, producer_principal:Principal, producer_agent:S,
                     observed_at:Time}
```

`dispatches` is the exact set associated with the fenced Claim and epoch, in ascending UUID order without duplicates. Both debt arrays must be empty for clearance. Both false flags are explicit and required. `executed` requires a run and binding generation. `known_not_sent` requires both to be null and a matching immutable no-send ExecutionReceipt from §5.3 or §5.5.

The complete `TrustedDebtRecord` is the digest input. The record has no `proof_digest` field. Encode and store the following bytes in `debt_proof_records.canonical_bytes` and store the decoded digest in its primary key.

```text
preimage = canonical_json_bytes({"v":1,"kind":"v28.debt_proof","record":record})
proof_digest = lowercase_hex(SHA256(preimage))
```

Bind the record to the current Card revision, Claim and epoch, transfer or explicit null, dispatch owner fence, original session/run/binding, receipt ID and outcome digest, cleanup result, four debt facts, and proof producer. Validate the closed DTO, exact decoded UUIDs, the digest, canonical re-encoding, and equality between indexed row fields and the decoded record whenever consuming it. Corroborate each `DispatchProof` field and its embedded `DebtProof` with that record and the locked execution receipt. A digest match alone establishes content identity. Producer authority comes from the ingestion path below.

- **Local PG no-send.** During authenticated quiescence Evidence attachment, the repository may build `source=v28_pg_no_send` internally under domain locks. It must find a local pre-submit cancellation or a recorded definitive start no-send, the matching immutable receipt, a final released reservation, and no unresolved attempt or execution binding. It derives clear facts from this fenced local history. The record producer is the reserved internal principal with agent label `v28-service`. The database supplies `observed_at`. The repository derives the record and its digest before finalizing the enclosing Evidence payload. For this source the command accepts the caller's reference only if it matches an existing record issued for the same fence, or uses the trusted attach path described below to derive it.
- **M3 fixture execution proof.** Only `v28/tests/harness.py` constructs the fixture proof producer and authorizes `source=m3_fixture`, bound to the attested scratch database, fake executor, and fixture case. The provider of this capability is separate from any public role or request decoder. Construct the record from the fixture's original session/run/binding, actual terminal receipt, confirmed fake cleanup, and test-owned V24/journal observations. A positive fixture requires explicit complete facts. A missing observation produces no record. Fixture scratch composition alone recognizes fixture-source records. Production composition has no fixture producer, flag, or environment switch and rejects the source on consumption, including if a row is present. The fixture records validate the V28 contract using known test facts. Current N1 does not supply the complete production debt proof.
- **Trusted record ingestion.** Use an internal, capability-checked `debt_proof_record` handler. A local no-send issuance request has only the claim/transfer/dispatch fences in §3.5. Its facts come from locked PostgreSQL rows. Fixture issuance supplies a typed record through the designated scratch-only capability. Validate or derive all fields under the domain locks after external fixture observations finish, verify `observed_at` is at or after the relevant fence and receipt and at or before database check time, then insert the append-only row, audit event, and internal receipt atomically. Use `ON CONFLICT (proof_digest) DO NOTHING`, accepting a digest hit only for identical canonical bytes and indexed fields. A conflicting hit stops writes. The handler returns the digest and observation time. A trusted coordinator/adaptor can call this handler in process to obtain local PG no-send digests before building `evidence_attach`. Public clients have no verb that uploads a proof record, sets its source, or asserts that a fixture capability is active.

For the quiescence EvidenceRef, let `body` be the entire validated `QuiescencePayload` with `content_hash` removed. Its `content_hash`, `artifact_hash`, and `artifact_blob_hash` all equal lowercase hexadecimal SHA-256 of `canonical_json_bytes(body)`. The blob contains exactly those bytes and uses media type `application/json`. Persist the complete payload in `evidence_refs.quiescence_payload`. A coordinator or admin explicitly submits it as `EvidenceInput`. Its producer principal and agent must match authenticated context and the registry. This submitter identity is separate from the proof-record producer. `issued_at` must be at or after the relevant Claim/transfer fence and every referenced observation and at or before database check time. Verify the exact hash, record provenance, producer authority, and freshness at attachment and use. Reject a stale Card revision, transfer, binding, owner fence, or receipt. An empty dispatch list passes the proof-set check only when PostgreSQL independently finds no dispatch for the Claim and epoch.

For an executed dispatch without an admissible proof record, the evaluator returns `quiescence_required` and keeps the paths held. In particular, terminal poll, cancel acknowledgment, elapsed lease, `recover_session` output, and externally asserted empty debt lists cannot authorize release. The test-only positive path and the same-data production rejection are separate M3 assertions. [V24 debt value contract](../../v24/kernel/contracts.py#L49) · [V24 bounded recovery](../../v24/kernel/driver.py#L143) · [V27 recovery](../../v27/runtime/worker.py#L623)

### 3.4 Public requests and results

Every write includes `request_key:Key`. Reads omit it. Results are closed objects with all specified keys. A higher application role inherits command admission while resource visibility, ownership, and command guards still apply.

```text
Epic = {epic_id:U, revision:P, status:draft|active|paused|completed|cancelled}
Card = {card_id:U, epic_id:U, revision:P, status:CardState}
Claim = {card_id:U, claim_id:U, claim_epoch:P, lease_expires_at:Time, card_revision:P}
GateResult = {gate_result_id:U, input_digest:H,
              status:pending|passed|failed|waived, evidence_ids:U[]}
QuotaPolicy = {epic_id:U, version:P, limit_units:N}
IntentState = created|submitting|submitted|observed|closed|unknown|cancelled
CardState = proposed|ready|claimed|in_progress|review|done|blocked|deferred|dropped|moved
DebtState = clear|pending|unknown
DispatchRecord = {dispatch_id:U, state:IntentState, owner_fence:P,
                  run_id:U?, binding_generation:P?, driving_generation:N?,
                  execution_receipt_id:U?, debt_state:DebtState}
AttemptAuthorization = {dispatch_id:U, attempt_id:U, session_id:U, owner_fence:P}
ScanCursor = {updated_at:Time, dispatch_id:U}
ScanItem = {updated_at:Time, dispatch:DispatchRecord}
```

| Verb · minimum role | Request fields | Result |
|---|---|---|
| `epic_open` · coordinator | `epic_id:U, title:S, scope:J, non_goals:S[], acceptance_policy:AcceptancePolicy` | `Epic` |
| `epic_pause` · coordinator | `epic_id:U, expected_epic_revision:P, reason:S` | `Epic` |
| `epic_resume` · coordinator | `epic_id:U, expected_epic_revision:P, reason:S` | `Epic` |
| `epic_close` · coordinator | `epic_id:U, expected_epic_revision:P, disposition:completed\|cancelled, reason:S` | `Epic` |
| `spec_revision_create` · coordinator | `epic_id:U, expected_epic_revision:P, spec_revision_id:U, parent_revision_id:U?, brief_bytes_base64:Bytes, media_type:S, git_uri:S?, git_commit:Commit?` | `{spec_revision_id:U, content_hash:H, artifact_hash:H, approved:false, epic_revision:P}` |
| `spec_approve` · admin | `epic_id:U, expected_epic_revision:P, spec_revision_id:U, approval_ref:ApprovalRef, review_evidence_ids:U[]` | `{spec_revision_id:U, approved:true, epic_revision:P}` |
| `artifact_import` · coordinator | `artifact_hash:H, media_type:S, bytes_base64:Bytes, purpose:brief\|trusted_receipt, provenance:ApprovalRef` | `{artifact_hash:H, size_bytes:N, inserted:B}` |
| `artifact_verify` · agent, read | `artifact_hash:H, expected_size_bytes:N?` | `{artifact_hash:H, valid:B, size_bytes:N}` |
| `decision_append` · coordinator | `decision_id:U, epic_id:U, expected_epic_revision:P, supersedes_id:U?, reason:S, scope:J, content_bytes_base64:Bytes, media_type:S` | `{decision_id:U, epic_id:U, content_hash:H, epic_revision:P}` |
| `card_create` · coordinator | `card_id:U, epic_id:U, expected_epic_revision:P, spec_revision_id:U, title:S, stage:S, lane:S, kind:S, severity:S, priority:I, acceptance_commands:AcceptanceCommand[], owns_paths:PathSpec[], required_gates:GateRef[]` | `Card` |
| `card_ready` · coordinator | `card_id:U, expected_card_revision:P` | `Card` |
| `card_claim` · agent | `card_id:U, expected_card_revision:P, claim_id:U, owner_agent:S, lease_ms:Lease?` | `Claim` |
| `card_renew` · agent | `card_id:U, expected_card_revision:P, claim_id:U, expected_claim_epoch:P, lease_ms:Lease?` | `Claim` |
| `card_submit` · agent | `card_id:U, expected_card_revision:P, claim_id:U, expected_claim_epoch:P, evidence_ids:U[]` | `Card` |
| `card_accept` · coordinator | `card_id:U, expected_card_revision:P, claim_id:U, expected_claim_epoch:P, workspace:Workspace, gate_result_ids:U[], quiescence_evidence_id:U` | `{card_id:U, epic_id:U, revision:P, status:done, released_claim_id:U, released_claim_epoch:P, gate_result_ids:U[], quiescence_evidence_id:U}` |
| `card_reject` · coordinator | `card_id:U, expected_card_revision:P, claim_id:U, expected_claim_epoch:P, reason:S` | `{card_id:U, epic_id:U, revision:P, status:in_progress, claim_id:U, claim_epoch:P}` |
| `card_block` · agent | `card_id:U, expected_card_revision:P, claim_id:U, expected_claim_epoch:P, reason:S, release_claim:B, quiescence_evidence_id:U?` | `{card_id:U, epic_id:U, revision:P, status:blocked, claim_retained:B}` |
| `card_defer` · coordinator | `card_id:U, expected_card_revision:P, reason:S, resume_condition:ResumeCondition` | `Card` |
| `card_resume` · coordinator | `card_id:U, expected_card_revision:P` | `Card` |
| `card_release` · agent | `card_id:U, expected_card_revision:P, claim_id:U, expected_claim_epoch:P, quiescence_evidence_id:U` | `{card_id:U, released_claim_id:U, claim_epoch:P, card_revision:P}` |
| `card_reclaim_begin` · coordinator | `card_id:U, expected_card_revision:P, transfer_id:U, old_claim_id:U, expected_claim_epoch:P, new_claim_id:U, new_owner_agent:S, lease_ms:Lease?` | `{transfer_id:U, state:quiescing, captured_dispatch_ids:U[], card_revision:P}` |
| `card_reclaim_finish` · coordinator | `card_id:U, expected_card_revision:P, transfer_id:U, expected_claim_epoch:P, quiescence_evidence_id:U` | `{transfer_id:U, state:completed, claim_id:U, claim_epoch:P, lease_expires_at:Time, card_revision:P}` |
| `card_drop` · coordinator | `card_id:U, expected_card_revision:P, reason:S, decision_id:U, claim_id:U?, expected_claim_epoch:P?, quiescence_evidence_id:U?` | `Card` |
| `card_move` · coordinator | `move_id:U, card_id:U, expected_card_revision:P, expected_source_epic_revision:P, target_epic_id:U, expected_target_epic_revision:P, target_card_id:U, target_spec_revision_id:U, reason:S, decision_id:U, claim_id:U?, expected_claim_epoch:P?, quiescence_evidence_id:U?` | `{move_id:U, source_card_id:U, target_card_id:U, source_revision:P, target_revision:1}` |
| `gate_definition_create` · coordinator | `gate_definition_id:U, version:P, expected_previous_version:P?, predicate_spec:PredicateSpec, evaluator_digest:H` | `{gate_definition_id:U, version:P, predicate_digest:H}` |
| `gate_evaluate` · coordinator | `card_id:U, expected_card_revision:P, gate:GateRef, workspace:Workspace, gate_result_id:U, ordered_evidence_ids:U[]` | `GateResult` |
| `gate_waive` · admin | `card_id:U, expected_card_revision:P, gate:GateRef, workspace:Workspace, gate_result_id:U, waiver_decision_id:U, ordered_evidence_ids:U[]` | `GateResult` with `status=waived` |
| `evidence_attach` · agent | `evidence:EvidenceInput, expected_card_revision:P, claim_id:U?, expected_claim_epoch:P?` | `{evidence_id:U, artifact_hash:H, fresh:true}` |
| `quota_set_policy` · admin | `epic_id:U, expected_epic_revision:P, expected_quota_version:P?, limit_units:N` | `QuotaPolicy` |
| `quota_override` · admin | `epic_id:U, expected_epic_revision:P, expected_quota_version:P, limit_units:N, reason:S, decision_id:U` | `QuotaPolicy` |
| `evaluate_dispatch` · agent, read | `card_id:U, required_capabilities:S[], workspace:Workspace` | `{eligible:B, reason_code:S?, selected_card:U?, required_capabilities:S[], reservation_amount:N, expected_evidence:EvidenceKind[], next_action:create\|none}` |
| `dispatch_create` · agent | `dispatch_id:U, card_id:U, claim_id:U, expected_card_revision:P, expected_claim_epoch:P, expected_epic_revision:P, workspace:Workspace, required_capabilities:S[], start:StartConfig, request_key_v27:Key` | `{dispatch_id:U, state:created, reservation_id:U, session_id:U, client_session_key:S, owner_fence:P}` |
| `dispatch_submit` · agent | `dispatch_id:U, expected_dispatch_owner_fence:P` | `{dispatch_id:U, state:submitting, owner_fence:P}` |
| `dispatch_start` · agent | `dispatch_id:U, expected_dispatch_owner_fence:P` | `AttemptAuthorization` |
| `dispatch_drive` · agent | `dispatch_id:U, expected_dispatch_owner_fence:P` | `AttemptAuthorization` |
| `dispatch_observe` · agent, read | `dispatch_id:U, cursor:Cursor?, wait_timeout_ms:N` | `Observation` |
| `dispatch_reconcile` · coordinator | `dispatch_id:U, expected_dispatch_owner_fence:P, operator_evidence_id:U?` | `DispatchRecord` |
| `dispatch_cancel` · owning agent or authorized coordinator | `dispatch_id:U, expected_dispatch_owner_fence:P` | `{dispatch_id:U, attempt_id:U?, state:IntentState, owner_fence:P, cancel_request_key:Key, v27_authorized:B}` |
| `dispatch_resume` · coordinator | `dispatch_id:U, expected_dispatch_owner_fence:P` | `DispatchRecord` |
| `dispatch_scan` · coordinator, read | `after:ScanCursor?, limit:P` | `{items:ScanItem[], next:ScanCursor?}` |
| `dispatch_settle` · coordinator | `dispatch_id:U, expected_dispatch_owner_fence:P, expected_claim_epoch:P, terminal_evidence_id:U?, usage:spent\|released` | `{dispatch_id:U, state:closed, reservation_state:spent\|released, execution_receipt_id:U}` |
| `export_eos` · coordinator | `epic_id:U, expected_epic_revision:P, target_repo:S, target_worktree:S` | `{export_id:U, epic_id:U, epic_revision:P, export_revision:P, event_watermark:N, content_hash:H, target_ref:S}` |

`card_reclaim` is the CLI family for the two reclaim verbs. `dispatch_resume` performs explicit reattachment and observation. A later drive requires an explicit command and permit. `dispatch_scan` reads visible nonterminal intents in ascending `(updated_at, dispatch_id)` strictly after the cursor, with a maximum of 128 items. Scan performs no recovery. Other list views use keyset pages up to 128. Event reads require an aggregate or bounded time filter and cap at 256 rows.

### 3.5 Internal phases and error mapping

Only the composed internal executor accepts the following requests. CLI, public command dispatch, and agent DTO registries exclude them. A JSON field, an application role, and a receipt UUID cannot supply the in-process capability.

| Internal verb | Fields beyond internal `request_key` | Result |
|---|---|---|
| `dispatch_start_result` | `dispatch_id:U, attempt_id:U, expected_dispatch_owner_fence:P, outcome:AdapterOutcome` | `DispatchRecord` |
| `dispatch_drive_result` | Same fields with a fresh read for an observed outcome | `DispatchRecord` |
| `dispatch_cancel_result` | Same fields with a fresh read for an observed outcome and a fresh-read attempt after authoritative stale | `DispatchRecord` |
| `dispatch_record_observation` | `dispatch_id:U, expected_dispatch_owner_fence:P, observed:Observation, source:reconcile\|resume` | `DispatchRecord` |
| `debt_proof_record` | `input:DebtRecordInput` | `{proof_digest:H, observed_at:Time}` |
| `export_eos_result` | `export_id:U, epic_id:U, target_repo:S, target_worktree:S, content_hash:H` | Public `export_eos` result |

```text
AdapterOutcome =
    {kind:observed, response:NormalizedV27Envelope?, observed:Observation}
  | {kind:uncertain, reason:delivery|execution|settlement}
  | {kind:not_sent, code:config_unknown|invalid_args,
     basis:pre_invocation|scope_resolution_rejected}
  | {kind:stale_run_fence, response:NormalizedV27Envelope, observed:Observation?}

DebtRecordInput =
    {kind:pg_no_send, card_id:U, expected_card_revision:P, claim_id:U,
     expected_claim_epoch:P, transfer_id:U?, dispatch_id:U,
     expected_dispatch_owner_fence:P}
  | {kind:fixture, record:TrustedDebtRecord}
```

Attempt result keys are `v28:dispatch:<dispatch_id>:<kind>:result:<attempt_id>`, under the internal principal. Match the locked dispatch, attempt ID/kind, session, available run identity, permit fence, and initiating incarnation. Reject caller-invented, mismatched, or superseded results. Start may derive `observed` from validated start output. Drive and remote cancel apply §§5.4–5.5. Hash the canonical `AdapterOutcome` for `dispatch_attempts.result_digest`. For reconciliation use the canonical object `{v:1, attempt_id, observed, operator_evidence_id}` with explicit null where applicable, and bind the reconciliation to the original attempt and authoritative proof before resolving it.

Record observations through the public reconcile/resume write transaction using an internal capability with a trusted observation supplied by its handler. `dispatch_record_observation` is the internal transaction operation for that write. The public command owns the receipt and audit actor. There is one record transaction and one public receipt for that path. This operation has no standalone public route. For standalone internal proof ingestion use `v28:proof:<sha256>` with the SHA-256 of the canonical `DebtRecordInput`. Exact local request replay reuses the first database timestamp and resulting digest. A new fence changes the input and key. For a fixture record the preimage includes its fixed observation time.

The wire envelope is `{v:1, verb:S, request_key:Key?, ok:B, disposition:S, result:Result?, error:Error?}`. `Error = {code:S, retryable:B}`. Successful writes and reads use `committed`. Exact replay preserves `ok`, `result`, and `error` and exposes `replay`. Errors have `result=null`. An internal result write can commit a durable `state=unknown`. Ambiguous PG commit or an unrecorded ambiguous external outcome uses the error disposition `unknown`.

| Disposition | Codes |
|---|---|
| `invalid` | `invalid_args`, `artifact_too_large` |
| `conflict` | `request_key_conflict`, `card_claimed`, `path_conflict`, `dispatch_active`, `dispatch_in_flight`, `already_exists`, `settlement_conflict` |
| `stale` | `stale_revision` for Epic/Card/Quota/Gate CAS, `stale_epoch` for Claim ID or epoch, `stale_owner_fence` for dispatch CAS, `stale_run_fence` for authoritative V27 cancel fence rejection, `evidence_stale`, `cursor_stale` |
| `rejected` | `permission_denied`, `not_found_or_denied`, `invalid_state`, `epic_paused`, `epic_not_active`, `card_not_ready`, `quiescence_required`, `dispatch_unknown`, `quota_exceeded`, `artifact_hash_mismatch`, `gate_unsatisfied`, `waiver_invalid`, `migration_mismatch`, `config_unknown`, `cancel_fence_unavailable`, `milestone_unavailable` |
| `unknown` | `session_missing` for an absent binding after a durable start permit, `unknown` for unverified commit or execution outcome |

Stale results, `dispatch_in_flight`, `cancel_fence_unavailable`, `config_unknown`, `session_missing`, and `unknown` have `retryable=true`. For `stale_run_fence`, the retryable operation is a fresh observation or reconciliation. Replay an unconfirmed PG commit using the same key. A new key expresses a new command after its preconditions change. External invocation still requires a first committed permit.

### 3.6 Receipt protocol

1. Authenticate, validate admission and the full DTO, and compute canonical bytes. Invalid DTOs and unauthorized requests produce no receipt.
2. Begin a short `READ COMMITTED` transaction. In a separate statement acquire `pg_advisory_xact_lock(hashtextextended(:identity, 0))`, with `identity` the canonical UTF-8 JSON text for `[principal, request_key]`. A hash collision can only serialize unrelated commands.
3. Re-read `command_receipts` **after** obtaining the lock. Check current visibility before exposing saved data. Equal canonical bytes replay the original result before domain CAS. Different bytes return `request_key_conflict`.
4. Take a savepoint before domain locks or mutations. Check resource access, CAS, and guards. Apply successful writes and events. A deterministic domain rejection may commit just its receipt. After a domain uniqueness violation, roll back to the savepoint and read the corresponding authority before classifying the result.
5. Insert with `ON CONFLICT (principal, request_key) DO NOTHING RETURNING principal`. If no row is returned, roll back to the savepoint to discard the losing mutations and events. Re-read the winning receipt in a **new statement**, then replay or report conflict. An absent winner after conflict is an invariant failure.
6. Commit. Give an external invocation capability only to the in-process handler after its acknowledged first commit. Replay, ambiguous commit, and the unique-conflict recovery path issue no capability. External V27, provider, Git, and process I/O occur outside V28 transactions.

An advisory receipt lookup before external verification may skip work for an exact replay. The write transaction always repeats the locked lookup before domain validation. Failed preverification cannot override a visible saved receipt.

Events carry the authenticated actor UUID, verb, request digest, resulting revision or fence, and relevant IDs or digests. Internal phases also record the original actor when available. Allocate `seq = max(seq) + 1` under the locked aggregate or parent authority. Event kinds use the command name unless a phase specifies another kind. Hash the event payload with canonical JSON. Pure reads emit only trace and duration.

## 4. Domain transactions

### 4.1 Lock order, Epic, Spec, and Decision

Take domain locks after the receipt lock in the order below. Sort rows within a category by UUID. Internal phases use the same ordering.

```text
repo_path_authorities → epics → cards → development_claims → claim_transfers
→ dispatch_intents → dispatch_attempts → quota_policies → quota_reservations
```

Discover immutable `card_owned_paths`, take the relevant repo locks before Epic/Card, then recheck the set and CAS. Insert absent repo authorities in UUID order before row locking. A command that has taken the Epic or Card lock never takes a repo lock later. Per-definition Gate version allocation uses its own advisory transaction lock after the receipt lock and performs no other domain writes.

`epic_open` creates an active Epic at revision 1. Pause is `active → paused` and resume is `paused → active`. Close is `active|paused → completed|cancelled` and requires no retained claims, active intents, unresolved attempts, or held reservations. Epic changes advance its revision. `spec_revision_create` inserts the immutable candidate and brief, checks same-Epic parent, and advances the Epic revision. `spec_approve` verifies admin authority, exact Epic revision, prior approval absence, same-Epic candidate, approval provenance, and policy-required review evidence. Insert one append-only `spec_approvals` row, advance Epic revision, and append the approval event. Approval is derived from that row. Successor creation preserves previous immutable history. M1 approval fixtures use a policy permitting the trusted approval reference without M3 EvidenceRefs. An unmet evidence policy fails closed.

`decision_append` checks same-Epic provenance, stores the digest of decoded content, and advances Epic revision. Store content bytes only when they independently qualify for the bounded artifact store. `artifact_import` verifies purpose, authorization, provenance, length, and hash before insert. On deduplication compare media type and exact bytes. `artifact_verify` authorizes the artifact through its registered reference and verifies byte length and hash.

### 4.2 Card admission and ownership

`card_create` requires an active Epic and same-Epic Spec. `card_ready` requires `proposed`, an approved Spec, nonempty acceptance commands and owned paths, and valid immutable Gate bindings. `card_claim` requires `ready`, an active Epic, an approved Spec, an authorized registered agent, and no current Claim. Detect a retained current Claim before reporting stale Card revision in a concurrent claim race. Under repo locks compare held paths across Epics. Exact equality always conflicts. An ancestor marked `prefix` also conflicts with descendant paths at a segment boundary. `src/a` and `src/ab` are disjoint.

Create the Claim at `max(card claim_epoch)+1`, create its PathClaims, set `current_claim_id`, and advance the Card to `claimed`. `card_renew` checks authenticated owner and agent, current Card revision, current Claim ID/epoch, active state, and unexpired lease. Update the Claim and PathClaim deadlines under the repo locks without changing Card revision. Expiry and revocation fence new owner operations while retaining the Card pointer and PathClaims. Quiescing also fences owner operations. An authorized coordinator may drain, record, attach restricted Evidence, and settle against the exact captured old epoch.

`dispatch_create` advances `claimed → in_progress` when needed and stores the resulting Card revision on the intent. `card_submit` moves `claimed|in_progress → review` with a valid current claim and submitted EvidenceRefs. Old Evidence stays immutable. For current review-revision evaluation and acceptance, a trusted producer may attach verified content under a new EvidenceRef bound to that revision.

`card_block` moves `claimed|in_progress|review → blocked`. It retains the claim unless explicit quiescence-backed release succeeds. `card_defer` moves `ready|blocked → deferred` and stores `ResumeCondition`. `card_resume` requires `deferred`, an active Epic, no retained Claim, and satisfaction of the condition. If `decision_id` is present, the Decision must authorize resume for that Card and Epic. A blocked Card with a retained Claim follows the releasing block or reclaim path before it becomes claimable. Card changes advance revision and record the cause and resulting state in events.

### 4.3 Two-phase reclaim and shared quiescence

**Begin.** The coordinator supplies `new_owner_agent`. The registry resolves exactly one application `Principal`, verifies target Epic/workspace access, verifies that the coordinator may assign the target, and attests an independent target worktree. Reject absent, ambiguous, or unauthorized mappings. Store `initiated_by` from authenticated context and the resolved target pair. Public requests have no actor or target-principal field. Lock repo authorities, Epic, Card, Claim, and intents in order. Verify CAS and absence of another open transfer. Capture every DispatchIntent for the old Claim and epoch in UUID order. Set the old Claim `quiescing`, move the Card to `blocked`, increment revision, and insert the transfer, events, and receipt. Retain every PathClaim. Previously authorized operations remain accounted-for work or debt until resolved.

**Drain.** Outside that transaction the coordinator uses explicit cancel, observation, reconciliation, and known-usage settlement on the captured set. No new start or drive permit can be admitted against the quiescing Claim. Attach a trusted quiescence EvidenceRef for the current transfer and revision. An unavailable debt proof leaves the Card blocked and paths held.

**Finish.** Lock repo authorities, Epic, Card, old Claim, transfer, captured intents and attempts, and quota rows. Verify Card CAS, exact captured old Claim and epoch, transfer still `quiescing`, active Epic, current assignment permission and target mapping, and the shared quiescence predicate. In the same transaction release the old claim, record the move to ready, create the target claim at `old_epoch+1`, and rebind all existing PathClaims. Use the stored lease duration and database clock. Set the current Claim pointer and record the next revision and `claimed` state. Mark the transfer complete with its evidence ID. Commit the events and receipt. No committed snapshot exposes unowned paths during transfer. Failed finish keeps the prior fence and paths. A new proof uses a new finish request.

Use the shared evaluator for `card_release`, releasing `card_block`, reclaim finish, acceptance, and drop/move with a retained Claim. It checks all of the following under the relevant locks.

1. Exact Card revision, Claim ID and epoch, transfer ID or null, and full ordered dispatch set. For reclaim, the recomputed set also equals the captured set.
2. Each dispatch has an authoritative immutable ExecutionReceipt matching its proof, including original session, run, binding generation, and terminal digest. Local no-send has exact null run and binding. Each dispatch's proof record and source pass §3.3.
3. No nonterminal intent, unresolved attempt, or held reservation remains. A locally `cancelled` intent with verified released quota qualifies for release and move. Acceptance requires explicit `closed` for every implementation intent.
4. Cleanup and debt clearance are current for the original execution identity. Historical debt remains in immutable receipts. Only the bound proof can establish subsequent clearance. If proof is missing or the source is unavailable, the evaluator returns `quiescence_required`.

`card_release` accepts `claimed|in_progress` and moves to `ready`. A releasing `card_block` moves to `blocked`. Both clear `current_claim_id`, mark the Claim released, and remove PathClaims atomically after the evaluator succeeds. Expiry alone never removes PathClaims.

### 4.4 Drop and move

Both accept `proposed|ready|blocked|deferred`. Verify source Card CAS and a same-Epic Decision authorizing this operation and Card. With no retained Claim, require null Claim fields and no nonterminal intent, unresolved attempt, or held quota. With a retained Claim, verify its ID and epoch and require a valid quiescence EvidenceRef. Reject an open transfer.

Move additionally verifies both Epic revisions, distinct Epics, active destination, same-Epic approved destination Spec, destination write authority, and unused target Card ID. Lock repo authorities first and both Epics by UUID. Create a distinct target Card at revision 1 in `proposed` with the supplied target Spec and copied descriptive fields, acceptance commands, paths, and Gate bindings. The target starts without Claims, dispatches, Evidence, or GateResults. Atomically mark the source `moved`, release any retained Claim and paths, insert `card_moves`, and append source and target events with both IDs and the Decision. Drop sets `dropped` and uses the same fenced release rules. The source Card keeps its Epic and Spec identity.

### 4.5 Evidence, Gates, acceptance, and rejection

GateDefinitions are versioned and immutable. Create version 1 with `expected_previous_version=null`. New versions use exact prior version and `version=previous+1` under the definition lock. Hash `predicate_spec` with canonical JSON and verify the registered built-in evaluator digest. A new version leaves prior Card bindings and results intact.

Verify artifact references, producer facts, and workspace identity outside the write transaction. Recheck immutable evidence identities against the locked Card, current revision, Spec, and required workspace/base/head before inserting or using them. Accept only a current trusted workspace verification that stays valid through the command in the authorized host. An unavailable source or unverifiable HEAD yields stale or rejected evidence. Gate evaluation consumes the explicitly ordered EvidenceRefs. It performs no execution.

Use the exact `GateInput` object in §3.2. Hash the canonical acceptance-command array and preserve evidence order through zero-based `evidence_ordinal`. Missing required kinds result in `pending`. When `require_command_success=true`, require verified evidence matching each command digest. A verified nonzero exit yields `failed`. Complete successful required evidence yields `passed`. Invalid or stale provenance rejects the write. `gate_waive` requires an authorized same-Epic Decision for the exact Card, Gate version, and current input digest. Gate results remain append-only and evaluation does not advance Card revision. Derive stale status by digest comparison.

**`card_accept`**

1. Authenticate the coordinator and preverify the named Gate EvidenceRefs, workspace and HEAD, and quiescence EvidenceRef outside the transaction. Follow the receipt protocol so an exact replay remains valid.
2. Lock repos, Epic, Card, current Claim, any transfer, relevant intents and attempts, and quota rows in order. Compare Card revision first, then Claim ID and epoch. Require `review`, active Epic, and no open transfer. Stale CAS returns `stale_revision` or `stale_epoch` without domain effects.
3. Require one named GateResult for each required Gate in ascending definition UUID order. It must be latest for the current Card revision and bound version by descending `(evaluated_at, gate_result_id)`. Recompute the digest using locked definitions, the current verified workspace, and the ordered EvidenceRefs. Require fresh evidence and the registered evaluator. Every result must pass or carry a valid current waiver.
4. Require all implementation intents `closed`, all usage final, and the shared quiescence predicate. Any unproved execution clearance yields `quiescence_required`.
5. Atomically set `done`, advance revision once, release the Claim, clear the pointer, delete PathClaims, and append acceptance and release events and the receipt. Return the exact IDs and new revision in §3.4. Existing quota settlement remains final.

**`card_reject`**

1. Follow the receipt protocol. Lock Epic, Card, and Claim. Check coordinator access, Card revision, `review`, exact Claim ID/epoch, active unexpired Claim, and absence of an open transfer.
2. Set `in_progress`, advance revision once, and record the rejection reason in the event. Retain Claim, epoch, PathClaims, usage, EvidenceRefs, and GateResults. Existing GateInput digests become stale against the new Card revision. Commit event and receipt with the mutation.
3. A competing accept or reject at the same revision returns `stale_revision` after the winner commits. Exact replay returns the winner's original result. Rejection does not initiate another dispatch.

### 4.6 Eligibility and usage settlement

`evaluate_dispatch` checks access, Epic pause/status, Card and current unexpired Claim, Spec and configured Gate eligibility, paths/workspace, capabilities/health, active intent, and quota, in that order. Workspace and capabilities are requests against trusted host attestations. Post-execution Gates can remain unsatisfied at admission. Return one reservation unit only for an eligible result. This path writes no receipt, event, or quota.

A new quota policy starts at version 1 with null expected policy version. Updates verify the Epic and policy versions under the Epic lock, then increment policy version. Override requires an authorized same-Epic Decision and reason. Check and reserve under Epic and policy locks, counting held and spent units. Reject excess with `quota_exceeded`.

`dispatch_settle` verifies owner fence, original execution receipt and identity, current Claim epoch, and any terminal evidence reference. The coordinator drain exception applies only to the exact captured epoch while that Claim is still retained. `spent` requires positively known execution. `released` requires an authoritative local or definitive start no-send; after local release, settlement just closes the intent. A stale cancel response is never a no-send fact about start or execution. Unknown usage stays held. Known usage and a terminal receipt can close the intent while cleanup proof is still pending. The latter blocks Claim release. Require resolved V28 attempts before settlement closes the intent.

Assign `uuid5(NAMESPACE_URL, "v28/quota/<reservation_id>/<kind>")` as the quota event's `effect_id`. Exact replay adds no effects. A new key requesting an identical recorded settlement returns the stored result with no new domain event or quota effect after authority and CAS checks. Opposite settlement returns `settlement_conflict`. V1 has no automatic expiry or release for unknown quota.

## 5. Dispatch and V27 N1 adapter

### 5.1 Composition and persisted identity

Production `v28/composition.py` takes the authenticated principal/agent registry, trusted endpoint and workspace configuration, injected V28 repository port, and constructed `SessionControlAPI`. Check `type(api.worker.max_steps) is int` and `api.worker.max_steps == 16` at composition and before drive admission. Use the public V27 types and methods below. The trusted endpoint registry uses the same resolver inputs as the injected V27 composition. Enforce the stored endpoint, scope, owner fiber, configured catalog, and execution principal. Use a dedicated execution scope for the slice. N1 pumps by scope, so the owner must exclude unrelated runnable work from that scope. [V27 worker construction](../../v27/runtime/worker.py#L66) · [V27 scope resolution](../../v27/adapters/v24_commands.py#L44)

```python
api.start(start_request)
api.poll(principal, PollRequest(session_id=session_id, cursor=cursor))
api.wait(principal, WaitRequest(session_id=session_id, cursor=cursor, timeout_ms=timeout))
api.recover_session(principal, session_id, catalog=catalog, drive=False)
api.recover_session(principal, session_id, catalog=catalog, drive=True)
api.cancel(principal, cancel_request)
```

Before any V27 call, persist `client_session_key = "v28:" + dispatch_id`, `session_id = derive_session_id(client_session_key)`, `cancel_request_key = "v28:cancel:" + dispatch_id`, and the immutable start blob with its original V27 request key and execution principal. Verify the blob, digest, deterministic session ID, and trusted configuration on recovery. A bad stored identity or hash blocks writes to that intent. Missing or mismatched endpoint/catalog configuration yields `config_unknown`. Validate those inputs before a new permit. Production uses the explicit stored catalog on cold reattach and has no dependency on `_catalogs`. An optional `journal_ref` is opaque. Trusted V27/V24 composition owns the actual HostJournal lifecycle. [V27 request models and deterministic identity](../../v27/session/models.py#L148)

### 5.2 Public phases, internal results, and single flight

| Phase | Atomic PG work | V27 work outside PG |
|---|---|---|
| `dispatch_create` | Recheck eligibility and CAS under path/Epic/Card/Claim/quota authorities. Create immutable request blob, intent `created`, held reservation, hold effect, `dispatch_created` event, and receipt. | None |
| `dispatch_submit` | Recheck claim, Epic, and fence. Move `created → submitting`, advance owner fence, and commit `dispatch_submitting` and receipt. | None |
| `dispatch_start` | Require `submitting`, a current admissible Claim, and no prior start or unresolved attempt. Insert one `permitted` start, advance and capture owner fence, and commit `dispatch_start_permitted` and receipt. | First committed handler invokes `start` once and records via `dispatch_start_result`. |
| `dispatch_drive` | Require eligible known `submitted` running binding, current Claim, active Epic, fresh matching original run/binding and driving fence, and no unresolved attempt. Commit the `permitted` drive, advanced owner fence, `dispatch_drive_permitted`, and receipt. | First committed handler calls bounded recovery once, obtains the fresh read in §5.4, and records via `dispatch_drive_result`. |
| `dispatch_cancel` | Perform local no-send cancellation or commit one `permitted` remote cancel with the tuple in §5.5, advanced owner fence, `dispatch_cancel_permitted`, and receipt. | First committed remote handler invokes `cancel` once and records via `dispatch_cancel_result`. |
| `dispatch_observe` | Authorized read of the intent. | Poll or wait. |
| `dispatch_reconcile` / `dispatch_resume` | Under the locked fence, record an admissible fresh observation and resolution with event and receipt. | Explicit read-only reattachment and fresh poll precede the transaction. |
| `dispatch_settle` | Settle known usage under §4.6. | None |

The public start, drive, and remote cancel results are authorization receipts. Their saved response identifies the attempt and permit fence. The same-process handler consumes its capability after commit and attempts the separate internal result write before returning normally. A replay returns the authorization receipt with no external invocation. Use observation and reconciliation for the durable result.

The partial unique unresolved index covers `permitted` and `unknown` across all three attempt kinds. A different key cannot acquire a permit while either state exists. Use V27's owner thread and a transient admission section spanning preflight, permit, invocation, fresh result read, and recording. No V28 transaction or PostgreSQL lock spans V27 I/O. Hold the section when verifying that a previous invocation cannot still act. Cold reattachment requires the prior runtime owner to be closed or confirmed stopped. An incarnation change or elapsed time alone is insufficient.

A matching known result moves the attempt to `recorded`. An ambiguous result moves it to `unknown` or leaves its committed permit unresolved after a crash. Reconcile may mark `reconciled` only when the prior invocation cannot still act and authoritative evidence accounts for that attempt. A terminal observation may establish the execution outcome while attempt or cleanup debt remains. Preserve such debt in control state. Historical start/cancel rows remain in place for their one-per-kind constraints. `recorded` and `reconciled` leave the unresolved index.

### 5.3 Start mapping, definitive no-send, and crash windows

V27 `start` can perform maintenance and pump before returning. A start replay in V28 only reads its authorization receipt. [V27 start and maintenance](../../v27/runtime/worker.py#L481)

| Fact or crash window | Intent, attempt, quota, and recovery |
|---|---|
| Create committed, submit absent | `created`, no attempt, `held`. Explicit submit or local cancellation is available. |
| Submit committed, permit absent | `submitting`, no attempt, `held`. Explicit first start remains available after admission checks. Reconcile issues no permit. |
| Permit committed, crash before call or ambiguous call/result commit | `submitting` with an unresolved attempt, or durable `unknown/delivery`, `held`. Resolve the deterministic session. No second start. Binding absence is `session_missing` or persisted delivery debt. |
| Preflight validation/config rejection before the permit | Return `invalid_args` or `config_unknown`. No attempt, no start call, no quota change. An explicit request with a new key can seek the first permit once preconditions are fixed. |
| Definitive `not_sent` **after** the permit | Record start attempt `recorded/not_sent`, intent `cancelled`, a `known_not_sent` ExecutionReceipt with null run/binding, and one `held → released` transition in the same transaction. Append result, cancel/no-send, and quota audit events and internal receipt. `dispatch_settle(usage=released)` may subsequently set `closed` without another release effect. This intent has used its only start authorization. Future execution requires a new DispatchIntent and a fresh hold after normal eligibility and admission. |
| Verified running start | `submitted`, persist original run, binding generation, driving generation when present, status, and cursor. The start attempt resolves. Quota stays `held`. |
| Verified waiting start | Same `submitted` mapping with `snapshot_status=waiting`. No terminal receipt or V28 response. Drive admission rejects waiting. The existing V27 control owner can resolve its interaction. |
| Verified terminal `completed`, `failed`, `cancelled` | Record original identity and one immutable terminal ExecutionReceipt, then `observed`. If starting from `submitting`, append `dispatch_submitted` followed by `dispatch_observed` in the same transaction. Keep quota `held` until explicit usage settlement. |
| `blocked_unknown`, delivery uncertainty, unverified response, exception | Preserve debt ahead of optimistic status mapping. Keep the hold while usage is unknown and leave the applicable attempt unresolved. |

`not_sent` after a start permit requires trusted proof that the same handler skipped invocation before entering V27, or the pinned V27 `invalid/config_unknown` response from `ScopeResolutionError` raised before `HostCommandAdapter.session_start`. In the latter case also require a known absent pre-call binding and a fresh absent binding under the dedicated owner admission section. A post-call absence, generic V27 `invalid_args`, timeout, or `not_dispatched` delivery field alone cannot establish this result. If the verification fails, record uncertainty. A definitive pre-invocation skip of a **drive or remote cancel** resolves only that attempt as `recorded/not_sent`. Resolve the original execution separately and preserve its quota. A later drive needs fresh admission. A remote cancel whose permit was committed has used its single cancel authorization even if that handler definitively skipped invocation. [V27 scope rejection before the V24 command](../../v27/adapters/v24_commands.py#L63) · [V27 start error mapping](../../v27/runtime/worker.py#L481)

ExecutionReceipt binds one dispatch, original V27 start key, and deterministic session. Terminal execution uses SHA-256 of the canonical V27 terminal snapshot as `outcome_digest` and records `original_identity_digest` when trusted evidence provides it. Local or definitive start no-send uses canonical `{"v":1,"dispatch_id":id,"session_id":sid,"disposition":"known_not_sent"}`. Exact repeated evidence reuses the receipt. Contradictory identity or terminal evidence preserves debt and creates no competing receipt. A successor exposed by read-only cursor redirect cannot supply evidence for the original dispatch. V28 starts further executions through new intents.

### 5.4 Drive, cursor observation, and result recording

`recover_session` returns `binding`, `recovery`, `send_before`, `send_after`, and `registration`. The binding is resolved **before** pumping. Before issuing a drive permit, poll the original session with a null cursor and compare session, run, binding generation, and driving generation with the admissible persisted binding. If needed, reattach using `drive=False` and poll again. Without a complete authoritative tuple, issue no drive permit. Call `recover_session(..., drive=True)` with catalog and without a `max_steps` argument. After return, fresh-poll with `cursor=None` and use the new authoritative run and generations in the result write. A different run/binding, missing generation, failed read, or unverified answer keeps execution debt. A normally completed call with a matching, admissible fresh observation may resolve the drive permit. An ambiguous prior call requires reconciliation evidence beyond a fresh `running` snapshot. Send counters are fixture diagnostics. [V27 `recover_session`](../../v27/runtime/worker.py#L623)

**Pure observation.** Read the authorized intent, release the read transaction, and call V27. A null cursor requires `wait_timeout_ms=0` and uses initial poll. With a cursor and timeout zero use cursor poll. With a cursor and timeout `1..5000` use wait. Reject larger values. On `redirected`, `cursor_stale`, `cursor_expired`, or `registration_stale`, perform one fresh null-cursor poll and set `cursor_reset=true`. If resetting fails, return `cursor_stale` for a cursor/registration failure and the applicable visibility or session error for an absent binding. A timeout with `Wake(false, "none")` is a successful read. Observation writes no projection, persisted cursor, command receipt, execution receipt, or event and performs no execution drive. [V27 poll and wait](../../v27/runtime/worker.py#L582) · [V27 cursor fields](../../v27/session/models.py#L270)

**Recording.** Trusted adapter results and coordinator reconcile/resume can persist observations under the locked fence. Compare the immutable session, established original run/binding, cursor revision, generation, and intent progression. Reject regressions and preserve `closed`. Record a real change and its event and receipt atomically. A repeated unchanged observation adds no execution event. For cold reattach discard the stored cursor as a polling input, verify the original configuration, pass catalog explicitly to `recover_session(..., drive=False)`, and fresh-poll. Cursor incarnation and V27 revision are read evidence. V28 authority uses its own revision, epoch, and owner fence. [V27 cursor handling](../../v27/runtime/worker.py#L548) · [V27 reattachment](../../v27/runtime/worker.py#L623)

### 5.5 Cancel, missing fences, and definitive stale closure

Local cancel under the intent lock requires `created` and no start attempt. Advance the fence, set `cancelled`, append one immutable `known_not_sent` ExecutionReceipt, release the hold, and commit events and receipt. Both execution fence fields may be null. The local path makes no V27 call.

For remote cancel, require the original session and current authoritative run ID, binding generation, and driving generation. Refresh through public `recover_session(..., drive=False)` when needed and fresh null-cursor poll. A supplied zero generation is valid when present in the authoritative snapshot. A null or unverified fence returns `cancel_fence_unavailable` without an attempt, `CancelRequest`, or quota change. A terminal projection goes through observation and settlement. A successor fence is never substituted for the original dispatch. The `submitting` boundary precludes local no-send inference from null fields.

Compare the V28 owner fence and original identity during permit admission. Persist the first admitted tuple and the intent's immutable key on the attempt. The tuple constructs exactly the following request.

```python
CancelRequest(
    session_id=attempt.session_id,
    expected_run_id=attempt.run_id,
    expected_generation=attempt.driving_generation,
    request_key=attempt.v27_request_key,  # v28:cancel:<dispatch_id>
)
```

After any invocation, attempt a fresh null-cursor poll. For a successful cancel response, use the fresh verified original run/binding and generations to record the outcome. An acknowledgment alone cannot establish terminal execution, usage, or cleanup. Ambiguous cancel keeps its attempt unresolved and preserves the hold. A same-key public replay issues no call. A different key after an admitted remote cancel cannot acquire a second cancel attempt or send the fixed V27 key with altered bytes. Return `dispatch_in_flight` while the original attempt is unresolved and `invalid_state` once it is recorded or reconciled. [V27 cancel request fields](../../v27/session/models.py#L215) · [V27 cancel entry point](../../v27/runtime/worker.py#L497)

A **definitive stale cancel** requires a typed V27 response with `ok=false`, `disposition=stale`, `error.code=stale_generation`, and the attempted session identity, returned to the original in-process handler. Record `recorded/stale_run_fence` with that response and the fresh read if available. This closes the cancel attempt and removes its single-flight exclusion even when the fresh read fails. It never classifies the original execution as unsent. Apply the following mapping atomically with the internal result receipt and event. [V27 stale receipt mapping](../../v27/runtime/worker.py#L394)

| Fresh original-session fact | Intent disposition | Quota and next operation |
|---|---|---|
| Verified original running or waiting binding | `submitted`, record fresh authoritative generations and status. | Keep `held`. Explicit observe/reconcile remains available. An admissible later drive uses a fresh permit and the original binding. A waiting run remains with the existing V27 control owner. |
| Verified original terminal `completed`, `failed`, or `cancelled` | `observed` with the original terminal ExecutionReceipt, or retain an already closed state. | Explicit settlement records one spend for known execution and moves `observed → closed`. Keep a final reservation unchanged. |
| No verified fact for the original run, successor only, or `blocked_unknown` | `unknown/execution` unless a prior closed fact already governs. Retain the original identity. | Keep `held` while usage is unknown. Reconcile through original identity or admissible operator evidence. Keep debt and paths held if original terminal fact or proof is unavailable. |

The fixed cancel key and immutable attempt tuple survive every branch. There is no second cancel permit after definitive stale. Reconciliation and known-usage settlement remain available without replacing the old attempt or retrying the cancel. If authoritative evidence never arrives, the intent can remain blocked by debt. Permanent uniqueness records the consumed authorization and does not force a recorded rejection to remain in flight.

## 6. Scratch fixture and static inventory

### 6.1 Setup and construction

Use `server_helper_scope()`, `setup_db()`, and a mode-`0700` `TemporaryDirectory`. Enter helper scope first. Call `setup_db()` once per scratch database and check `fixture.loaded_files == SQL_LOAD_ORDER`. The existing fixture already installs the V24 prefix. Validate every derived DSN against the active absolute Unix socket, exact port, and intended fixture database or attested maintenance database. Reject TCP, `hostaddr`, multi-host, fallback, and libpq service indirection. [V24 local DSN validation](../../v24/s1/setup_db.py#L52) · [V24 scratch setup](../../v24/s1/setup_db.py#L554)

1. Save environment state and remove `PG*`, `DEEPSEEK_API_KEY`, `OPENAI_API_KEY`, and inherited provider credentials. Enable TCP/provider tripwires before constructing runtime objects. Use positive controls that hit the tripwires without making a network connection. Permit the attested Unix socket and existing local helper dependencies.
2. Bootstrap the V28 groups through `fixture.admin_dsn`, grant database `CREATE` to `v28_owner`, and install V28 under `SET LOCAL ROLE v28_owner`. Create fixture-specific service and permission-test logins with only their intended memberships. Record names, OIDs, expected attributes, and the group creation set. Preserve the fixture's V24 aliases and memberships. Use the V28 service login for repositories and the trusted fixture admin for catalog and owner-level trigger probes.
3. M2/M3 use the V24 `admin` and `service` DSNs for the N1 HostDB pair. Create the root with `host.scope_control("create_root", None, {}, None, "v28-" + label)`, require `disposition == "committed"`, and use the first `emitted` UUID. Derive the fixture execution principal using `str(uuid.UUID(hashlib.md5(fixture.roles["admin"].encode("utf-8")).hexdigest()))`. Use independent canonical UUIDs for fixture application principals and map the test dispatch owner to that V24 principal through the trusted registry. The V28 service role and login are never the source of the V27 session principal. [V27 fixture principal derivation](../../v27/tests/test_vertical_slice.py#L59) · [V27 N1 harness](../../v27/tests/test_vertical_slice.py#L80)

The test-support constructor chain belongs in `v28/tests/harness.py`.

```python
from v24.host.db import HostDB
from v24.host.journal import HostJournal
from v24.host.worker import HostWorker
from v24.kernel.bindings import HostSessionBindingPort
from v24.kernel.commands import HostCommandAdapter
from v24.kernel.driver import KernelDriverAdapter
from v24.kernel.queries import HostQueryAdapter
from v27.adapters.v24_commands import StaticScopeResolver, V24SessionCommandAdapter, fixed_resolution
from v27.adapters.v24_driver import V24DriverPortAdapter
from v27.adapters.v24_queries import V24SessionQueryAdapter
from v27.providers.fake import FakeExecutorGateway, FakeModelAdapter
from v27.runtime.worker import RuntimeWorker, SessionControlAPI

host = HostDB(fixture.role_dsn("admin"), fixture.role_dsn("service"))
# Create and validate the root scope before opening the runtime.
journal = HostJournal.open(journal_path)
worker24 = HostWorker(
    host, journal, adapter=FakeModelAdapter(script),
    default_lease_ms=1000, crash_after=crash_after,
)
kernel_runtime = KernelRuntime(host, journal, worker24)
driver = V24DriverPortAdapter(KernelDriverAdapter(kernel_runtime))
catalog = {"tools": []}
resolver = StaticScopeResolver({endpoint: fixed_resolution(scope_id, None, catalog)})
commands = V24SessionCommandAdapter(HostCommandAdapter(host), resolver)
host_queries = HostQueryAdapter(host)
queries = V24SessionQueryAdapter(HostSessionBindingPort(host_queries), host_queries)
runtime = RuntimeWorker(driver, FakeExecutorGateway(), max_steps=16, reconcile_limit=2)
session_api = SessionControlAPI(commands, queries, runtime, endpoint=endpoint)
```

Use the N1 `KernelRuntime` fixture carrier pattern with `db`, `journal`, `worker`, and `close()`. Each independent case has a dedicated root and journal directory. Cold recovery preserves the scope, mapped execution principal, journal path, and catalog and closes the prior owner before reopening the journal. The fixture-only proof producer in §3.3 uses this attested test context. M1 constructs only the PG fixture. [V27 N1 carrier](../../v27/tests/test_vertical_slice.py#L63)

### 6.2 Teardown

Register ownership after each successful resource acquisition. Close V28 services and connections, then close the V27 runtime once. Runtime close delegates through the V27 driver adapter and `KernelDriverAdapter.close()` to the carrier, which closes HostJournal and HostDB. For partial construction close every resource already acquired. The N1 chain has no separate HostWorker close.

Exit the V24 fixture context for database-first OID-verified removal and its own role cleanup. Verify the fixture database OID is absent. On the attested maintenance DSN remove only fixture-created V28 logins and groups in reverse bootstrap order, verifying their recorded names, OIDs, attributes, and memberships. Leave preexisting groups in place. Exit helper scope, reap the helper, remove temporary paths, and restore the environment and tripwires. Assert no fixture-created database or role remains. Preserve test failures and report cleanup failures as failures. [V24 driver close](../../v24/kernel/driver.py#L174) · [V24 fixture cleanup](../../v24/s1/setup_db.py#L459) · [V24 helper scope](../../v24/s1/setup_db.py#L147)

### 6.3 Static inventory

Scan all production `v28/**/*.py`, excluding `v28/tests/**`. Permit fixed, parameterized PostgreSQL statements in `v28/storage/repository.py` and `v28/storage/migrations.py`, and static DDL in `v28/storage/schema.sql`. Production takes a narrow injected database protocol. Its inventory rejects `psycopg`/`psycopg2` imports, raw connection exposure, caller-assembled SQL, V24 private table access, direct V24 adapters and host objects, private V27 state access, and direct provider calls. It also rejects new workers, schedulers, execution claims, V28-owned journals, LoopX/gnomon/V26 runtime dependencies, and production imports of test support.

The scratch harness may use `psycopg2`, HostDB, HostJournal, HostWorker and the existing typed V24/V27 constructor chain on the attested fixture. The proof producer recognizing `m3_fixture` is implemented only in scratch test support. Test the production composition with a fixture-source record already present and confirm it still refuses the record.

## 7. Verification and milestones

The sole plan validation command runs from the repository root.

```text
python3 -m unittest discover -s tests
```

Preserve the task specification's contract tests, including the no-`v28/` check and exact three-path Handoff Contract. Any extension checks all required plan chapters and the independent review requirement. This revision records no test execution or new independent verdict.

The five implementation entry points, after separate authorization, are:

```text
uv run python v28/tests/test_inventory.py
uv run python v28/tests/test_contracts.py
uv run python v28/tests/test_state_machine.py
uv run python v28/tests/test_storage.py
uv run python v28/tests/test_vertical_slice.py
```

Auxiliary suites run through the entry points assigned below. Each milestone stays independently green.

### 7.1 M1 — Schema, contracts, and claims

```text
v28/__init__.py
v28/contracts.py
v28/domain/state_machine.py
v28/storage/schema.sql
v28/storage/migrations.py
v28/storage/repository.py
v28/control/commands.py
v28/control/ownership.py
v28/control/eligibility.py
v28/composition.py
v28/tests/harness.py
v28/tests/test_inventory.py
v28/tests/test_contracts.py
v28/tests/test_state_machine.py
v28/tests/test_storage.py
v28/tests/test_migrations.py
v28/README.md
docs/reviews/v28-conformance-matrix-2026-12-08.md
docs/reviews/v28-deviation-ledger-2026-12-08.md
```

Deliver the full v1 schema, bootstrap, reviewed hashes, command contracts and receipts, Epic/Spec/Card setup, Decision append, bounded artifact handling for setup, GateDefinition registration, Claim acquisition and renewal, path fencing, and pure eligibility. Install the release guard with an unavailable-proof result until M3. M1 may test later DTO shapes and pure predicates. Its runtime has no dependency on M2/M3 modules or positive execution/proof fixtures.

| Entry point | M1 assertions |
|---|---|
| `test_inventory.py` | Production boundaries in §6.3 hold. Scratch imports cannot leak into production. |
| `test_contracts.py` | Closed per-verb and nested DTOs. Reject bool-as-int, uppercase/invalid UUIDs, unknown fields, missing nullable keys, duplicate keys, noncanonical Base64, and one backslash. Golden bytes cover UTF-8, binary input, explicit nulls, and ordered evidence. Reject an invalid resolver principal and public authentication with the reserved internal UUID. A UUID provided in public JSON cannot supply actor or transfer identity. All internal verbs are absent from public dispatch. |
| `test_state_machine.py` | Check legal M1 transitions and stale CAS. Expiry and revocation fence owner writes with paths held. Paused eligibility touches no tables. Absent quiescence authority fails closed. |
| `test_storage.py` | Execute all `test_migrations.py` cases in §2.4. Owner `UPDATE`, `DELETE`, and `TRUNCATE` against immutable relations fail with `23514`. Exercise service ACL and direct SQL single-backslash checks on both path tables. `spec_approve` inserts one approval and leaves the revision bytes intact. Gate definition version insertion preserves the old version. |
| `test_storage.py` | Competing claim transactions leave one live Claim, one PathClaim set, and one successful event/receipt set. Loser returns `card_claimed`. Across Epics, `prefix src/a` excludes `src/a/b` and permits `src/ab`. Stale epoch cannot renew. |
| `test_storage.py` | Same-key waiter reads after the receipt lock and replays. Changed bytes conflict even if losing CAS is stale. Force the unique receipt conflict by bypassing only the advisory lock in the test injector. Assert savepoint rollback, winning-row reread, and no losing effect. Two application principals may use the same key on separately authorized requests. |
| `test_storage.py` | Seed a nonterminal intent as a storage fixture. Release and releasing block return `quiescence_required` without changing Card, Claim, paths, revision, or domain events. No M2 operation or M3 proof is needed. |

M1 completes when the first four entry points pass, migration tests run through storage, the M1 path inventory is exact, and README and review artifacts record the evidence.

### 7.2 M2 — Dispatch, quota reservation, and V27 N1

M2 may update M1 files and add:

```text
v28/control/dispatch.py
v28/control/recovery.py
v28/control/quota.py
v28/adapters/v27.py
v28/tests/test_vertical_slice.py
```

Deliver policy and reservation, durable dispatch phases and trusted internal results, pure observation, explicit reattach and reconcile, and cancel fencing. Full usage settlement and execution-domain quiescence proof remain M3 features. M2 exercises the atomic no-send release paths.

`test_vertical_slice.py` owns the M2 vectors, including dispatch-specific PG concurrency.

| Vector | Exact assertion |
|---|---|
| Concurrent create | Different keys on one Card yield one active intent, one reservation and hold effect. Loser returns `dispatch_active`. Subsequent explicit submit/start issues exactly one V27 start. |
| Create/submit crash | Crash after create leaves `created/held` and zero calls. Crash after submit preserves ID and `submitting/held` without a permit. Explicit first start remains possible. Recovery itself sends nothing. |
| Start crash and internal provenance | Pre-call, in-call, and pre-result-commit faults leave one durable attempt and original identity. Replays add zero V27 starts. Missing binding keeps the hold. Wrong session/attempt/fence/incarnation and public result submission cause no terminal write. A normal terminal start records one ExecutionReceipt and both submitted and observed events. |
| Definitive start no-send | With a preflight error, no attempt exists and a corrected request can get the first permit. After a committed permit and trusted definitive no-send, assert `recorded/not_sent`, `cancelled`, null run/binding receipt, and exactly one release. Same-key replay or a different start key cannot invoke start again for that intent. After fresh admission a new intent has a distinct deterministic session and hold. Generic invalid, absent-binding, and timeout vectors keep quota held. |
| Drive single flight | Race two different keys at the same fence. At most one durable permit invokes drive. Replay adds zero calls. Fault before invocation or after pump excludes another drive until evidence-based reconciliation. Pre-drive and post-drive generation differ in the test. Only the fresh post-drive generation persists. |
| Pure observation | Poll/wait leave projection, stored cursor, receipts, events, and fake sends unchanged. Authorized recording commits separately. Verify timeout wake, same-incarnation cursor reuse, one redirect/stale reset, and fresh poll after cold reattach. |
| Waiting/configuration | V27 waiting maps to `submitted` and current references. Drive while waiting does not acquire a permit. Wrong endpoint or catalog returns `config_unknown` with no send or release. |
| Null fence and fixed cancel key | Local created cancellation with null fences makes no V27 call and releases once. Remote null fence after resolve/poll returns `cancel_fence_unavailable`, creates no attempt, and keeps the hold. A valid remote invocation receives exact `v28:cancel:<dispatch_id>` and the persisted tuple. Same-key replay and a competing different key add zero calls. Successful result persistence uses fresh generation. |
| Definitive stale remote cancel | Inject a typed V27 stale-generation rejection followed by a verified same-run running poll. Assert `recorded/stale_run_fence`, removal from the unresolved set, unchanged attempt tuple/key, `submitted`, and held quota. A different cancel key adds no call. If the fresh poll fails or changes binding, assert `unknown/execution`, no replacement terminal receipt, and held quota. If a subsequent original terminal observation arrives, record `observed` and one terminal receipt under the original identity. |
| Paused/unknown | Paused eligibility writes nothing. Paused create writes no intent, hold, or domain event. Ambiguous start/drive keeps its hold and adds no automatic attempt. |
| PG-only recovery and N1 wiring | Recreate V28 service state from PG, including the request blob and persisted keys. Only the execution fixture reopens the original journal. Unavailable proof retains debt. Reject `max_steps != 16`. Assert poll/wait never drive, and explicit drive passes no `max_steps` argument. Existing V27 N1 baseline remains valid. |

M2 completes when M1 remains green, M2 vectors pass through the vertical entry point, and README and the review artifacts record exact phase, receipt, and recovery evidence.

### 7.3 M3 — Evidence, Gates, settlement, and export

M3 may update M1/M2 files and add:

```text
v28/control/quiescence.py
v28/control/gates.py
v28/control/evidence.py
v28/control/settlement.py
v28/adapters/git_export.py
v28/api/cli.py
v28/tests/test_git_export.py
v28/tests/test_cli.py
docs/reviews/v28-egm-review-2026-12-08.md
```

Deliver shared proof validation and release paths, Gate evaluation and waiver, usage settlement, acceptance and rejection, and one-way export. `test_vertical_slice.py` runs the M3 domain cases and invokes the CLI and export suites. The M1 storage entry points retain their independent fixtures.

| Vector | Exact assertion |
|---|---|
| Reclaim authorization | Caller-supplied actor or target principal is invalid. Missing or unauthorized agent mapping fails before mutation. Begin records the authenticated UUID and separately resolved target UUID, fences old owner writes, and keeps paths held. Finish with changed mapping, stale epoch, or mismatched proof fails. Valid M3 fixture finish rebinds the paths atomically to `old_epoch+1`. Old submit, dispatch, evidence, and settlement writes fail their fences. |
| Proof canonicalization and authority | Assert exact canonical preimage bytes from §3.3 and independently hash them. Reordering object keys preserves the digest. Changing source, producer, observation time, identity, revision, fence, or debt fields changes it. Reject omitted/null flags, unknown nested fields, nonempty debt arrays, duplicate or reordered dispatches, wrong issuer or transfer, and receipt/run mismatch. Direct owner mutation of a proof row fails with `23514`. A caller-chosen digest or an unprivileged proof request creates no trusted fact. |
| Fixture and production proof boundary | With an executed fake N1 dispatch, issue a positive record only through the attested M3 fixture capability and consume it through normal Evidence attachment and the evaluator. Run the production composition against an absent proof and then the same fixture-source row. Both runs return `quiescence_required` at release and acceptance and preserve Claim, paths, and revision. Verify the local PG-only no-send source can clear a proven no-send after its single release. Neither terminal snapshot nor stale cancel qualifies as local no-send. |
| Move and drop | Move preserves source Epic ID and creates a distinct proposed target at revision 1 with no history. `card_moves` records both Epics and target Spec. Bad CAS, Decision, open transfer, or proof leaves the prior state intact. Drop uses the same release predicate. |
| Usage settlement | Duplicate spend yields one effect. Contradictory settlement rejects. Unknown usage remains held. Definitive start no-send closes with no second release. A terminal original run observed after stale cancel may settle `spent` and close without a new cancel attempt. Gate failure prevents `done` after known usage has been spent. |
| Gate freshness and waiver | Independently change Spec hash, Card revision, base/head, acceptance command digest, ordered evidence, or definition/version/digest and verify the old result stays stored but cannot satisfy acceptance. Reject stale or unauthorized waiver. A current authorized waiver satisfies exactly its GateInput. |
| Accept/reject CAS and atomicity | With trusted test proof, acceptance changes review to done, advances revision once, releases the exact Claim and paths, and returns the specified IDs. Rejection returns to in-progress, advances once, keeps the Claim/epoch/paths and stales old GateInput. Race the two writes and assert exactly one success and one `stale_revision`. Replay adds no effects. Inject rollback before receipt commit and assert no partial state or event writes. |
| CLI and export | Verify exact role and ownership admission, resource visibility, typed errors, and absent internal routes. Verify isolated export, watermark/hash, replacement, crash recovery, and deletion/rebuild in a temporary target. Verify the repository diff has no generated `_eos/` content. |

M3 completes when the five entry points pass and the **scratch** claim → dispatch → explicit Evidence → Gate → usage settlement → acceptance → export slice succeeds. Record separately the executed-dispatch proof that current N1 cannot supply to production. A reviewed production proof source would require its own authorization and contract.

### 7.4 Conformance evidence

| Design requirement | Plan and future evidence |
|---|---|
| A1–A2 · Authority and execution boundary | §§1, 5.1, 6.3. Inventory and PG-only V28 recovery vectors. |
| A3 · Claim/path fencing | §§4.1–4.3. Storage concurrency and M3 reclaim vectors. |
| A4–A5 · Durable dispatch and N1 seam | §§5.1–5.5. Dispatch identity, crash, cursor, and single-flight vectors. |
| A6 · Usage, acceptance, and unknown | §§4.5–4.6 and §§5.3–5.5. No-send, stale cancel, unknown, and settlement vectors. |
| A7–A8 · Gate freshness and quiescence | §§3.2–3.3 and §§4.3–4.5. Stale Gate, waiver, proof provenance, and shared evaluator tests. |
| A9–A10 · Required gates and scope | §7 and §8. Fixed validation argv and milestone path audit. |

## 8. Export and closeout

`export_eos` validates an explicitly authorized repository/worktree pair. Under the Epic lock, materialize the projection and Epic-related event watermark in one SQL statement. Allocate the next per-Epic export revision. Derive the export ID with UUIDv5 under `NAMESPACE_URL`, using `"v28/export/"` followed by the SHA-256 of the canonical array `[principal, request_key, epic_id, request_digest]` in lowercase hex. Commit an append-only `export_receipts` row and the command receipt and event with the actual Epic revision, watermark, target, and content hash. The destination is `_eos/epic-<epic_id>.md` beneath the validated worktree. `target_ref` is that relative path.

Render UTF-8 with LF, stable UUID order, and escaped user text. Hash the rendered bytes before inserting the `content_hash` metadata line. Use a temporary file in the destination directory and atomic replacement outside PostgreSQL. Serialize publication per target on the trusted host. Before replacing, verify target identity and reject publication older than an already published revision for that target. Verify the resulting hash, then record completion via `export_eos_result` with an internal receipt and event. The authorization receipt records the planned publication. Completion requires verified file bytes. On interruption inspect the target and digest before reconciling. If the file is absent, a new explicit export may rebuild it from current PG state.

Tests initialize repositories and worktrees under `TemporaryDirectory`, reject escaping/unregistered targets, verify no partial file on failure, compare byte-stable renders for a fixed snapshot, and verify deletion and rebuild. `_eos/` remains a one-way projection.

For future authorized milestones inspect staged, unstaged, and untracked paths against the exact milestone lists. Keep the approved architecture document, V24/V27 production files, temporary PG resources, journals, credentials, and generated output out of the implementation diff. Update `v28/README.md`, the conformance matrix, and the deviation ledger with concrete evidence. Stage only named paths under separate authorization. Commit and push require their corresponding authorization.

Stop for review if implementation would require changing V24/V27 production code or the approved authority boundaries, repeating an ambiguous invocation, treating unknown debt as clear, weakening a validation command, or introducing a second runtime. Stop if deterministic identity or PG claim/path/quota/receipt fencing cannot be preserved. Loss of execution-domain proof blocks the affected Claim and retains outstanding debt.

## Handoff Contract

- Objective: Produce an implementation-ready RepoPrompt Deep Plan for V28 Native EOS without writing implementation code.
- Write Scope: `docs/plans/v28-native-eos-deep-plan-2026-12-08.md`, `docs/reviews/v28-deep-plan-review-2026-12-08.md`, `tests/test_v28_deep_plan_contract.py`
- Validation Commands: `python3 -m unittest discover -s tests`
- Risk Tier: low
- Suggested First Action: Read the approved V28 design and actual V27/V24 seams, then write the Deep Plan and contract test.

The independent reviewer records the SHA-256 of the final raw plan bytes, verdict, checks, unresolved findings, and implementation authorization in the named review artifact. Until that review is complete, the recorded verdict for the reviewed plan remains `needs-revision`. Implementation requires an accepted semantic review and separate authorization.
