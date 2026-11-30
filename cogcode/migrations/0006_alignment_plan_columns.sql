-- 0006: store the complete AlignmentPlan payload, not only the impact set.
-- The plan hash covers all of these fields; publication re-derives and checks
-- the same canonical content before the CAS.

alter table alignment_plans
    add column if not exists old_snapshot_hash text,
    add column if not exists new_snapshot_hash text,
    add column if not exists changes jsonb not null default '{}'::jsonb,
    add column if not exists analysis_run_ids uuid[] not null default '{}',
    add column if not exists verification_run_ids uuid[] not null default '{}',
    add column if not exists required_contracts text[] not null default '{}';

alter table alignment_plans
    add constraint alignment_plans_new_hash_present
    check (new_snapshot_hash is not null);
