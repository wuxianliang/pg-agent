-- 0002_design_skeleton.sql
--
-- Design and Skeleton layers (blueprint §4.2, §6, §10.3).  Revision rows are
-- append-only; sections, symbols, trace rows and contract bindings are
-- projections of the revision JSON and are also immutable.

set local search_path to cogcode, public;

create table design_candidates (
    candidate_id uuid primary key,
    project_id uuid not null references projects (project_id),
    candidate_hash text not null,
    content jsonb not null,
    base_cognition_revision_id uuid references cognition_revisions (revision_id),
    author_actor_id uuid references actors (actor_id),
    author_context_id text,
    status text not null default 'draft'
        check (status in ('draft', 'reviewed', 'approved', 'rejected', 'superseded')),
    created_at timestamptz not null default now()
);

-- The task's minimum contract is (revision_id, content_hash, content, status);
-- the layer's canonical JSON remains the authoritative value.
create table design_revisions (
    revision_id uuid primary key,
    content_hash text not null unique,
    content jsonb not null,
    status text not null default 'draft'
        check (status in ('draft', 'approved', 'superseded')),
    created_at timestamptz not null default now()
);

create table skeleton_revisions (
    revision_id uuid primary key,
    content_hash text not null unique,
    content jsonb not null,
    status text not null default 'draft'
        check (status in ('draft', 'approved', 'superseded')),
    created_at timestamptz not null default now()
);

create table design_sections (
    design_revision_id uuid not null references design_revisions (revision_id),
    section_key text not null,
    module text,
    content jsonb not null,
    primary key (design_revision_id, section_key)
);

create table skeleton_symbols (
    skeleton_revision_id uuid not null references skeleton_revisions (revision_id),
    symbol_key text not null,
    semantic_key text not null,
    module text not null,
    path text not null,
    kind text not null,
    signature jsonb not null,
    allowed_calls jsonb,
    write_scope jsonb not null,
    primary key (skeleton_revision_id, symbol_key)
);

create table skeleton_trace (
    skeleton_revision_id uuid not null,
    design_revision_id uuid not null references design_revisions (revision_id),
    concept_key text not null,
    design_section_key text not null,
    symbol_key text not null,
    primary key (skeleton_revision_id, concept_key, design_section_key, symbol_key),
    foreign key (skeleton_revision_id, symbol_key)
        references skeleton_symbols (skeleton_revision_id, symbol_key),
    foreign key (design_revision_id, design_section_key)
        references design_sections (design_revision_id, section_key)
);

create table contract_bindings (
    skeleton_revision_id uuid not null,
    contract_key text not null,
    symbol_key text not null,
    check_mode text not null,
    required_evidence jsonb not null default '[]'::jsonb,
    primary key (skeleton_revision_id, contract_key, symbol_key),
    foreign key (skeleton_revision_id, symbol_key)
        references skeleton_symbols (skeleton_revision_id, symbol_key)
);

create index skeleton_symbols_semantic_idx
    on skeleton_symbols (semantic_key);
create index skeleton_trace_concept_idx
    on skeleton_trace (concept_key);
