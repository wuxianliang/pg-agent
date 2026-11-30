-- 0001_identity_cognition.sql
--
-- Identity, command ledger and the cognition layer (blueprint §3, §4.1, §5,
-- §10.2-10.4, §11).  The migration runner applies this file exactly once in
-- one transaction; only the bootstrap objects are written with IF NOT EXISTS
-- because the runner may have created the ledger before reading this file.
--
-- Content tables in this file are append-only.  The BEFORE UPDATE/DELETE
-- triggers are installed by 0004 once every table exists.

create schema if not exists cogcode;
set local search_path to cogcode, public;

create table if not exists schema_migrations (
    version text primary key,
    applied_at timestamptz not null default now()
);

-- Projects and actors are the only mutable identity records: a display name
-- may change, while every hash-addressed record below stays immutable.
create table projects (
    project_id uuid primary key,
    name text not null,
    created_at timestamptz not null default now()
);

create table actors (
    actor_id uuid primary key,
    kind text not null check (kind in ('human', 'model', 'system')),
    display text not null,
    created_at timestamptz not null default now()
);

-- Authoritative append-only event stream.  command_requests references the
-- event it produced so a replayed command can return the original receipt.
create table events (
    event_id uuid primary key,
    project_id uuid not null references projects (project_id),
    event_type text not null,
    actor_id uuid references actors (actor_id),
    correlation_id uuid,
    payload jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now()
);

create table command_requests (
    actor_id uuid not null references actors (actor_id),
    idempotency_key text not null,
    request_hash text not null,
    status text not null check (status in ('pending', 'succeeded', 'failed')),
    response jsonb,
    event_id uuid references events (event_id),
    created_at timestamptz not null default now(),
    primary key (actor_id, idempotency_key)
);

create table intakes (
    intake_id uuid primary key,
    project_id uuid not null references projects (project_id),
    intake_hash text not null unique,
    content jsonb not null,
    created_at timestamptz not null default now()
);

-- A cognition candidate is a reviewable FRAS graph; the canonical JSON in
-- content is authoritative and the hash is its canonical digest.
create table cognition_candidates (
    candidate_id uuid primary key,
    project_id uuid not null references projects (project_id),
    candidate_hash text not null,
    content jsonb not null,
    author_actor_id uuid references actors (actor_id),
    author_context_id text,
    status text not null default 'draft'
        check (status in ('draft', 'reviewed', 'approved', 'rejected', 'superseded')),
    created_at timestamptz not null default now()
);

create table review_reports (
    report_id uuid primary key,
    candidate_id uuid not null references cognition_candidates (candidate_id),
    candidate_hash text not null,
    reviewer_context_id text not null,
    persona_hash text not null,
    prompt_hash text not null,
    input_hash text not null,
    output_hash text not null,
    report_hash text not null unique,
    decision text not null
        check (decision in ('CONTEST', 'ESCALATE', 'PROPOSE_FIX', 'DECLINE')),
    findings jsonb not null default '[]'::jsonb,
    created_at timestamptz not null default now()
);

-- Human approval records.  A decision is immutable; a later decision is a
-- new row, never an edit of the previous one.
create table decisions (
    decision_record_id uuid primary key,
    actor_id uuid not null references actors (actor_id),
    subject_hash text not null,
    decision text not null,
    rationale text not null,
    created_at timestamptz not null default now()
);

-- Approved revisions are immutable.  Approval is represented by a decision
-- plus the map pointer / published alignment, never by an UPDATE of a row.
create table cognition_revisions (
    revision_id uuid primary key,
    project_id uuid not null references projects (project_id),
    revision_no integer not null check (revision_no > 0),
    content_hash text not null unique,
    candidate_id uuid references cognition_candidates (candidate_id),
    review_report_id uuid references review_reports (report_id),
    decision_record_id uuid references decisions (decision_record_id),
    content jsonb not null,
    status text not null default 'draft'
        check (status in ('draft', 'approved', 'superseded')),
    created_at timestamptz not null default now(),
    unique (project_id, revision_no)
);

-- The map is a mutable pointer table (the few records allowed to change).
create table maps (
    map_id uuid primary key,
    project_id uuid not null references projects (project_id),
    map_key text not null,
    current_revision_id uuid references cognition_revisions (revision_id),
    unique (project_id, map_key)
);

-- Normalized cognition projections.  They are rebuilt from the revision JSON
-- and are never a second source of truth.
create table cognition_nodes (
    revision_id uuid not null references cognition_revisions (revision_id),
    concept_key text not null,
    kind text not null,
    title text not null,
    responsibility text not null,
    public_contract jsonb not null default '{}'::jsonb,
    constraints jsonb not null default '[]'::jsonb,
    side_effects jsonb not null default '[]'::jsonb,
    provenance text not null
        check (provenance in ('human_authored', 'source_observed', 'model_inferred',
                              'review_confirmed')),
    confidence double precision
        check (confidence is null or (confidence >= 0 and confidence <= 1)),
    node_hash text not null,
    status text not null default 'active',
    primary key (revision_id, concept_key)
);

create table cognition_edges (
    revision_id uuid not null,
    from_key text not null,
    to_key text not null,
    kind text not null,
    strength text not null check (strength in ('strong', 'weak')),
    evidence jsonb not null default '[]'::jsonb,
    primary key (revision_id, from_key, to_key, kind),
    foreign key (revision_id, from_key)
        references cognition_nodes (revision_id, concept_key),
    foreign key (revision_id, to_key)
        references cognition_nodes (revision_id, concept_key)
);

create table cognition_bindings (
    revision_id uuid not null,
    concept_key text not null,
    target text not null,
    binding_kind text not null,
    evidence jsonb not null default '[]'::jsonb,
    primary key (revision_id, concept_key, target, binding_kind),
    foreign key (revision_id, concept_key)
        references cognition_nodes (revision_id, concept_key)
);

create index cognition_revisions_project_idx
    on cognition_revisions (project_id, revision_no);
create index review_reports_candidate_idx
    on review_reports (candidate_id);
