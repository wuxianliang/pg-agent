-- 0005: gnomon-tracked source documents for the Snapshot Resolver.
--
-- The source rows are the only gnomon-tracked application table in P1.  The
-- resolver opens a REPEATABLE READ transaction, calls gnomon.begin(branch,
-- as_of), asserts routing, records coordinate_text() and then reads the
-- unqualified source_files table.  Content is base64 because PostgreSQL text
-- cannot hold arbitrary bytes and bytea columns are less portable through
-- gnomon's SQL-only routing views.

create schema if not exists spec;

create table spec.source_files (
    project_id uuid not null,
    path text not null,
    content_base64 text not null,
    media_type text not null default 'text/x-python',
    updated_at timestamptz not null default now(),
    primary key (project_id, path)
);

select gnomon.track('spec.source_files');

-- Branch writers run as gnomon_writer; the tracked table's row type and the
-- routing schema must be usable by that role through PUBLIC.
grant usage on schema spec to public;
grant select, insert, update, delete on spec.source_files to public;
