-- 0004_verification_alignment_audit.sql
--
-- Verification evidence, alignment/publication records, workspace cache
-- metadata, append-only guards and the traceability views (blueprint §9.2,
-- §10.2-10.4, §11.3, §13).  Trigger functions are defined once here because
-- every table they protect was created by an earlier migration.

set local search_path to cogcode, public;

-- ---------------------------------------------------------------------------
-- Verification
-- ---------------------------------------------------------------------------

-- Status/lease columns stay mutable until a terminal status is reached; the
-- guard trigger below enforces that policy.
create table verification_runs (
    verification_run_id uuid primary key,
    snapshot_id uuid not null references code_snapshots (snapshot_id),
    snapshot_hash text not null,
    run_key text not null unique,
    config_hash text not null,
    test_manifest_sha256 text,
    status text not null default 'queued'
        check (status in ('queued', 'running', 'succeeded', 'passed', 'failed',
                          'interrupted', 'runner_error', 'no_tests', 'timeout',
                          'expired')),
    exit_code integer,
    junit_xml_sha256 text,
    stdout_sha256 text,
    stderr_sha256 text,
    truncated boolean not null default false,
    bundle_sha256 text,
    lease_owner text,
    lease_token text,
    attempt integer not null default 0 check (attempt >= 0),
    expires_at timestamptz,
    created_at timestamptz not null default now()
);

create index verification_runs_snapshot_idx
    on verification_runs (snapshot_id, status);

create table verification_cases (
    verification_run_id uuid not null references verification_runs (verification_run_id),
    testcase_id text not null,
    status text not null,
    duration_ms double precision,
    contract_ids text[] not null default '{}',
    evidence jsonb not null default '[]'::jsonb,
    primary key (verification_run_id, testcase_id)
);

create table verification_case_contracts (
    verification_run_id uuid not null references verification_runs (verification_run_id),
    testcase_id text not null,
    contract_key text not null,
    status text not null,
    duration_ms double precision,
    evidence jsonb not null default '[]'::jsonb,
    primary key (verification_run_id, testcase_id, contract_key)
);

create index verification_case_contracts_contract_idx
    on verification_case_contracts (contract_key);

-- Derived cross-layer result.  The surrogate key keeps nullable analysis /
-- verification coordinates usable while still giving the row an identity.
create table contract_results (
    contract_result_id uuid primary key default gen_random_uuid(),
    snapshot_id uuid not null references code_snapshots (snapshot_id),
    analysis_run_id uuid references analysis_runs (analysis_run_id),
    verification_run_id uuid references verification_runs (verification_run_id),
    result_kind text not null,
    subject_key text not null,
    status text not null
        check (status in ('pass', 'fail', 'unknown', 'not_applicable')),
    reason text,
    evidence jsonb not null default '[]'::jsonb
);

create index contract_results_snapshot_subject_idx
    on contract_results (snapshot_id, subject_key);

-- ---------------------------------------------------------------------------
-- Alignment, publication and workspace cache metadata
-- ---------------------------------------------------------------------------

create table alignment_plans (
    plan_id uuid primary key,
    old_snapshot_id uuid references code_snapshots (snapshot_id),
    new_snapshot_id uuid not null references code_snapshots (snapshot_id),
    base_revision_id uuid references cognition_revisions (revision_id),
    candidate_revision_id uuid not null references cognition_revisions (revision_id),
    impact jsonb not null default '{}'::jsonb,
    status text not null default 'draft',
    plan_hash text not null,
    approval_hash text,
    created_at timestamptz not null default now()
);

create index alignment_plans_new_snapshot_idx
    on alignment_plans (new_snapshot_id);

create table published_alignments (
    alignment_id uuid primary key,
    map_id uuid not null references maps (map_id),
    revision_id uuid not null references cognition_revisions (revision_id),
    snapshot_id uuid not null references code_snapshots (snapshot_id),
    plan_hash text not null,
    event_id uuid not null references events (event_id),
    created_at timestamptz not null default now()
);

create table workspace_builds (
    workspace_key text primary key,
    snapshot_id uuid not null references code_snapshots (snapshot_id),
    phase text not null check (phase in ('source_ready', 'analyzed_ready')),
    config_hash text not null,
    analysis_run_ids uuid[] not null default '{}',
    verification_run_ids uuid[] not null default '{}',
    artifact_uri text,
    artifact_sha256 text,
    status text not null default 'building',
    created_at timestamptz not null default now(),
    check (array_position(analysis_run_ids, null::uuid) is null),
    check (array_position(verification_run_ids, null::uuid) is null)
);

-- ---------------------------------------------------------------------------
-- Append-only guards (SQLSTATE 45000 keeps the error class stable)
-- ---------------------------------------------------------------------------

create or replace function cogcode_reject_mutation() returns trigger
language plpgsql
as $fn$
begin
    raise exception 'cogcode append-only: % rejects %', tg_table_name, tg_op
        using errcode = '45000';
end
$fn$;

-- Analysis / verification runs need to change status and lease columns while a
-- worker owns them.  Once the run reaches a terminal status every mutation is
-- rejected, as is a change to any column outside the worker protocol.
create or replace function cogcode_guard_run_mutation() returns trigger
language plpgsql
as $fn$
declare
    allowed text[] := array['status', 'lease_owner', 'lease_token', 'attempt',
                            'expires_at', 'bundle_sha256'];
    terminal text[];
    changed text[];
begin
    if tg_op = 'DELETE' or tg_op = 'TRUNCATE' then
        raise exception 'cogcode append-only: % rejects %', tg_table_name, tg_op
            using errcode = '45000';
    end if;

    if tg_table_name = 'verification_runs' then
        terminal := array['succeeded', 'passed', 'failed', 'interrupted',
                          'runner_error', 'no_tests', 'timeout'];
        -- Verification bundles keep the pytest exit code and log hashes on
        -- the run row (blueprint §13.1); they are result columns written once
        -- by the worker before it marks the run terminal.
        allowed := allowed || array['exit_code', 'junit_xml_sha256',
                                    'stdout_sha256', 'stderr_sha256', 'truncated'];
    else
        terminal := array['succeeded', 'failed'];
    end if;

    if old.status = any (terminal) then
        raise exception 'cogcode append-only: % is terminal and rejects updates',
            tg_table_name
            using errcode = '45000';
    end if;

    select coalesce(array_agg(n.key order by n.key), '{}'::text[])
      into changed
      from jsonb_each(to_jsonb(new)) as n
      join jsonb_each(to_jsonb(old)) as o on o.key = n.key
     where n.value is distinct from o.value;

    if not (changed <@ allowed) then
        raise exception 'cogcode append-only: % rejects changing %',
            tg_table_name, changed
            using errcode = '45000';
    end if;

    return new;
end
$fn$;

-- A candidate snapshot becomes published exactly once.  Only the
-- candidate -> published transition of publish_status is allowed.
create or replace function cogcode_guard_snapshot_publish() returns trigger
language plpgsql
as $fn$
declare
    changed text[];
begin
    if tg_op <> 'UPDATE' then
        raise exception 'cogcode append-only: % rejects %', tg_table_name, tg_op
            using errcode = '45000';
    end if;

    if old.publish_status <> 'candidate' or new.publish_status <> 'published' then
        raise exception 'cogcode append-only: % allows only candidate -> published',
            tg_table_name
            using errcode = '45000';
    end if;

    select coalesce(array_agg(n.key order by n.key), '{}'::text[])
      into changed
      from jsonb_each(to_jsonb(new)) as n
      join jsonb_each(to_jsonb(old)) as o on o.key = n.key
     where n.value is distinct from o.value;

    if changed <> array['publish_status']::text[] then
        raise exception 'cogcode append-only: % allows only publish_status to change',
            tg_table_name
            using errcode = '45000';
    end if;

    return new;
end
$fn$;

-- Plain immutable tables: any UPDATE or DELETE is rejected.
create or replace trigger cognition_candidates_append_only
    before update or delete on cognition_candidates
    for each row execute function cogcode_reject_mutation();
create or replace trigger cognition_candidates_no_truncate
    before truncate on cognition_candidates
    for each statement execute function cogcode_reject_mutation();

create or replace trigger cognition_revisions_append_only
    before update or delete on cognition_revisions
    for each row execute function cogcode_reject_mutation();
create or replace trigger cognition_revisions_no_truncate
    before truncate on cognition_revisions
    for each statement execute function cogcode_reject_mutation();

create or replace trigger decisions_append_only
    before update or delete on decisions
    for each row execute function cogcode_reject_mutation();
create or replace trigger decisions_no_truncate
    before truncate on decisions
    for each statement execute function cogcode_reject_mutation();

create or replace trigger review_reports_append_only
    before update or delete on review_reports
    for each row execute function cogcode_reject_mutation();
create or replace trigger review_reports_no_truncate
    before truncate on review_reports
    for each statement execute function cogcode_reject_mutation();

create or replace trigger source_blobs_append_only
    before update or delete on source_blobs
    for each row execute function cogcode_reject_mutation();
create or replace trigger source_blobs_no_truncate
    before truncate on source_blobs
    for each statement execute function cogcode_reject_mutation();

create or replace trigger snapshot_files_append_only
    before update or delete on snapshot_files
    for each row execute function cogcode_reject_mutation();
create or replace trigger snapshot_files_no_truncate
    before truncate on snapshot_files
    for each statement execute function cogcode_reject_mutation();

create or replace trigger cognition_nodes_append_only
    before update or delete on cognition_nodes
    for each row execute function cogcode_reject_mutation();
create or replace trigger cognition_nodes_no_truncate
    before truncate on cognition_nodes
    for each statement execute function cogcode_reject_mutation();

create or replace trigger cognition_edges_append_only
    before update or delete on cognition_edges
    for each row execute function cogcode_reject_mutation();
create or replace trigger cognition_edges_no_truncate
    before truncate on cognition_edges
    for each statement execute function cogcode_reject_mutation();

create or replace trigger design_revisions_append_only
    before update or delete on design_revisions
    for each row execute function cogcode_reject_mutation();
create or replace trigger design_revisions_no_truncate
    before truncate on design_revisions
    for each statement execute function cogcode_reject_mutation();

create or replace trigger skeleton_revisions_append_only
    before update or delete on skeleton_revisions
    for each row execute function cogcode_reject_mutation();
create or replace trigger skeleton_revisions_no_truncate
    before truncate on skeleton_revisions
    for each statement execute function cogcode_reject_mutation();

create or replace trigger skeleton_symbols_append_only
    before update or delete on skeleton_symbols
    for each row execute function cogcode_reject_mutation();
create or replace trigger skeleton_symbols_no_truncate
    before truncate on skeleton_symbols
    for each statement execute function cogcode_reject_mutation();

create or replace trigger evidence_nodes_append_only
    before update or delete on evidence_nodes
    for each row execute function cogcode_reject_mutation();
create or replace trigger evidence_nodes_no_truncate
    before truncate on evidence_nodes
    for each statement execute function cogcode_reject_mutation();

create or replace trigger code_entities_append_only
    before update or delete on code_entities
    for each row execute function cogcode_reject_mutation();
create or replace trigger code_entities_no_truncate
    before truncate on code_entities
    for each statement execute function cogcode_reject_mutation();

create or replace trigger events_append_only
    before update or delete on events
    for each row execute function cogcode_reject_mutation();
create or replace trigger events_no_truncate
    before truncate on events
    for each statement execute function cogcode_reject_mutation();

-- Run and snapshot guards.
create or replace trigger analysis_runs_guard
    before update or delete on analysis_runs
    for each row execute function cogcode_guard_run_mutation();
create or replace trigger analysis_runs_no_truncate
    before truncate on analysis_runs
    for each statement execute function cogcode_guard_run_mutation();

create or replace trigger verification_runs_guard
    before update or delete on verification_runs
    for each row execute function cogcode_guard_run_mutation();
create or replace trigger verification_runs_no_truncate
    before truncate on verification_runs
    for each statement execute function cogcode_guard_run_mutation();

create or replace trigger code_snapshots_guard
    before update or delete on code_snapshots
    for each row execute function cogcode_guard_snapshot_publish();
create or replace trigger code_snapshots_no_truncate
    before truncate on code_snapshots
    for each statement execute function cogcode_guard_snapshot_publish();

-- ---------------------------------------------------------------------------
-- Traceability views and table functions (blueprint §10.4)
-- ---------------------------------------------------------------------------

-- PostgreSQL has no list_contains(); this mirrors the DuckDB helper so the
-- traceability view keeps the blueprint's array-membership semantics.
create or replace function list_contains(haystack uuid[], needle uuid)
returns boolean
language sql
immutable
strict
parallel safe
as $fn$
    select needle = any (haystack)
$fn$;

create or replace view v_whole_index as
select revision_id, concept_key, kind, title, responsibility, provenance, node_hash
from cognition_nodes;

create or replace view v_traceability as
select
    cs.snapshot_id,
    cs.snapshot_hash,
    (select min(wb.workspace_key)
       from workspace_builds wb
      where wb.snapshot_id = cs.snapshot_id
        and wb.phase = 'source_ready') as workspace_key,
    cn.revision_id as cognition_revision_id,
    cn.concept_key,
    cn.node_hash,
    st.design_section_key,
    ds.design_revision_id,
    ss.skeleton_revision_id,
    ss.symbol_key,
    ss.semantic_key,
    ce.analysis_run_id,
    ce.path,
    ce.blob_sha256,
    ce.signature_hash,
    ce.body_hash,
    ce.extractor_status,
    en.node_key as ast_node_key,
    en.start_byte,
    en.end_byte,
    cb.contract_key,
    vr.verification_run_id,
    vcc.testcase_id,
    vcc.status as behavior_case_status,
    case
        when ss.symbol_key is null then 'missing_skeleton'
        when ce.semantic_key is null then 'missing_entity'
        when ce.extractor_status <> 'agreed' then 'extractor_disagreement'
        when vcc.testcase_id is null and cb.check_mode like '%test%' then 'missing_test'
        else 'trace_present'
    end as trace_status
from code_snapshots cs
join cognition_nodes cn on cn.revision_id = cs.cognition_revision_id
left join snapshot_skeletons sk on sk.snapshot_id = cs.snapshot_id
left join skeleton_trace st
       on st.skeleton_revision_id = sk.skeleton_revision_id
      and st.concept_key = cn.concept_key
left join design_sections ds
       on ds.design_revision_id = st.design_revision_id
      and ds.section_key = st.design_section_key
      and exists (select 1
                    from snapshot_designs sd
                   where sd.snapshot_id = cs.snapshot_id
                     and sd.design_revision_id = st.design_revision_id)
left join skeleton_symbols ss
       on ss.skeleton_revision_id = st.skeleton_revision_id
      and ss.symbol_key = st.symbol_key
left join code_entities ce
       on ce.snapshot_id = cs.snapshot_id
      and ce.semantic_key = ss.semantic_key
      and list_contains(
              coalesce((select array_agg(ar.analysis_run_id)
                          from analysis_runs ar
                         where ar.snapshot_id = cs.snapshot_id
                           and ar.status = 'succeeded'), '{}'::uuid[]),
              ce.analysis_run_id)
left join evidence_nodes en
       on en.snapshot_id = cs.snapshot_id
      and en.analysis_run_id = ce.analysis_run_id
      and en.semantic_key = ce.semantic_key
left join contract_bindings cb
       on cb.skeleton_revision_id = ss.skeleton_revision_id
      and cb.symbol_key = ss.symbol_key
left join verification_case_contracts vcc
       on vcc.contract_key = cb.contract_key
      and list_contains(
              coalesce((select array_agg(vr2.verification_run_id)
                          from verification_runs vr2
                         where vr2.snapshot_id = cs.snapshot_id
                           and vr2.status in ('passed', 'failed')), '{}'::uuid[]),
              vcc.verification_run_id)
left join verification_runs vr
       on vr.verification_run_id = vcc.verification_run_id;

-- PostgreSQL table functions stand in for the blueprint's table macros.
create or replace function cognition_overview(revision uuid)
returns table (
    concept_key text,
    kind text,
    title text,
    responsibility text,
    provenance text
)
language sql
stable
as $fn$
    select n.concept_key, n.kind, n.title, n.responsibility, n.provenance
      from cognition_nodes n
     where n.revision_id = revision
     order by n.concept_key
$fn$;

create or replace function trace_concept(revision uuid, key_text text)
returns setof v_traceability
language sql
stable
as $fn$
    select t.*
      from v_traceability t
     where t.cognition_revision_id = revision
       and t.concept_key = key_text
$fn$;
