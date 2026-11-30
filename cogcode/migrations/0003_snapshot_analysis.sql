-- 0003_snapshot_analysis.sql
--
-- Immutable source manifest and the normalized analysis projection
-- (blueprint §4.4, §8.4, §10.2-10.3).  source_blobs deduplicates bytes by
-- sha256; snapshot_files is the (snapshot_id, path) -> blob coordinate.

set local search_path to cogcode, public;

create table source_blobs (
    blob_sha256 text primary key,
    content bytea not null,
    size bigint check (size is null or (size >= 0 and size = octet_length(content)))
);

create table code_snapshots (
    snapshot_id uuid primary key,
    project_id uuid not null references projects (project_id),
    snapshot_hash text not null,
    cognition_revision_id uuid references cognition_revisions (revision_id),
    design_revision_ids uuid[] not null default '{}',
    skeleton_revision_ids uuid[] not null default '{}',
    origin_snapshot_id uuid references code_snapshots (snapshot_id),
    external jsonb,
    publish_status text not null default 'candidate'
        check (publish_status in ('candidate', 'published')),
    created_at timestamptz not null default now(),
    check (array_position(design_revision_ids, null::uuid) is null),
    check (array_position(skeleton_revision_ids, null::uuid) is null)
);

create index code_snapshots_snapshot_hash_idx
    on code_snapshots (snapshot_hash);
create index code_snapshots_project_idx
    on code_snapshots (project_id, created_at);

create table snapshot_files (
    snapshot_id uuid not null references code_snapshots (snapshot_id),
    path text not null,
    blob_sha256 text not null references source_blobs (blob_sha256),
    primary key (snapshot_id, path)
);

create table snapshot_designs (
    snapshot_id uuid not null references code_snapshots (snapshot_id),
    design_revision_id uuid not null references design_revisions (revision_id),
    primary key (snapshot_id, design_revision_id)
);

create table snapshot_skeletons (
    snapshot_id uuid not null references code_snapshots (snapshot_id),
    skeleton_revision_id uuid not null references skeleton_revisions (revision_id),
    primary key (snapshot_id, skeleton_revision_id)
);

-- A run is claimed with a single conditional UPDATE; status/lease columns are
-- the only mutable columns until the run reaches a terminal status (0004).
create table analysis_runs (
    analysis_run_id uuid primary key,
    snapshot_id uuid not null references code_snapshots (snapshot_id),
    snapshot_hash text not null,
    run_key text not null unique,
    config_hash text not null,
    status text not null default 'queued'
        check (status in ('queued', 'running', 'succeeded', 'failed', 'expired')),
    lease_owner text,
    lease_token text,
    attempt integer not null default 0 check (attempt >= 0),
    expires_at timestamptz,
    bundle_sha256 text,
    created_at timestamptz not null default now()
);

create index analysis_runs_snapshot_idx
    on analysis_runs (snapshot_id, status);

create table analysis_files (
    analysis_run_id uuid not null references analysis_runs (analysis_run_id),
    path text not null,
    blob_sha256 text not null references source_blobs (blob_sha256),
    status text not null
        check (status in ('parsed', 'syntax_error', 'analyzer_error', 'too_large', 'empty', 'skipped')),
    raw_nodes integer not null default 0 check (raw_nodes >= 0),
    entities integer not null default 0 check (entities >= 0),
    primary key (analysis_run_id, path)
);

-- No cross-run primary key: several analysis lineages may describe the same
-- snapshot.  The Result Writer still enforces uniqueness of
-- (analysis_run_id, snapshot_id, semantic_key, occurrence_index).
create table code_entities (
    analysis_run_id uuid not null references analysis_runs (analysis_run_id),
    snapshot_id uuid not null references code_snapshots (snapshot_id),
    path text not null,
    blob_sha256 text not null,
    semantic_key text not null,
    occurrence_index integer not null check (occurrence_index >= 0),
    match_ambiguous boolean not null default false,
    kind text not null,
    signature_hash text,
    body_hash text,
    extractor_status text not null
        check (extractor_status in ('agreed', 'cpython_only', 'sitting_duck_only',
                                    'disagreed', 'unknown')),
    start_byte bigint,
    end_byte bigint,
    primary key (analysis_run_id, snapshot_id, semantic_key, occurrence_index)
);

create index code_entities_snapshot_semantic_idx
    on code_entities (snapshot_id, semantic_key);

create table code_edges (
    analysis_run_id uuid not null references analysis_runs (analysis_run_id),
    snapshot_id uuid not null references code_snapshots (snapshot_id),
    source_semantic_key text,
    callsite_node_key text not null,
    target_semantic_key text,
    candidate_keys jsonb not null default '[]'::jsonb,
    confidence text not null
        check (confidence in ('syntactic', 'resolved', 'inferred', 'unresolved', 'observed')),
    reason text,
    evidence jsonb not null default '[]'::jsonb,
    primary key (analysis_run_id, snapshot_id, callsite_node_key)
);

create table evidence_nodes (
    analysis_run_id uuid not null references analysis_runs (analysis_run_id),
    snapshot_id uuid not null references code_snapshots (snapshot_id),
    path text not null,
    semantic_key text,
    node_key text not null,
    raw_type text not null,
    start_byte bigint not null,
    end_byte bigint not null,
    evidence jsonb not null default '[]'::jsonb,
    primary key (analysis_run_id, snapshot_id, node_key),
    check (start_byte >= 0 and end_byte > start_byte)
);

create index evidence_nodes_snapshot_semantic_idx
    on evidence_nodes (snapshot_id, semantic_key);

create table structural_checks (
    analysis_run_id uuid not null references analysis_runs (analysis_run_id),
    snapshot_id uuid not null references code_snapshots (snapshot_id),
    result_kind text not null default 'structural',
    subject_key text not null,
    status text not null
        check (status in ('pass', 'fail', 'unknown', 'not_applicable')),
    reason text,
    evidence jsonb not null default '[]'::jsonb,
    created_at timestamptz not null default now(),
    primary key (analysis_run_id, result_kind, subject_key)
);

-- Optional pointer to the raw AST artifact kept outside PostgreSQL.  Only its
-- hash and row count enter the authoritative database.
create table raw_artifacts (
    analysis_run_id uuid not null references analysis_runs (analysis_run_id),
    workspace_path text not null,
    sha256 text not null,
    rows bigint check (rows is null or rows >= 0),
    created_at timestamptz not null default now(),
    primary key (analysis_run_id, workspace_path)
);
