-- v26 W4 spike-only SQL loader.  Run with psql as a database superuser in a
-- fresh scratch PostgreSQL 18.4 database:
--   psql -XAtq -v ON_ERROR_STOP=1 -f v26/w4/sql/000_load.sql
-- The loader is intentionally not idempotent; W4 uses a disposable cluster for
-- every authoritative run rather than migrating or repairing a persistent one.

\set ON_ERROR_STOP on

\echo 'v26-w4 spike SQL: roles'
\ir 001_roles.sql
\echo 'v26-w4 spike SQL: schema'
\ir 010_schema.sql
\echo 'v26-w4 spike SQL: leaf writers'
\ir 020_leaf_writers.sql
\echo 'v26-w4 spike SQL: runtime lifecycle entrypoints'
\ir 030_runtime_lifecycle.sql
\echo 'v26-w4 spike SQL: runtime invoke/process entrypoints'
\ir 031_runtime_invoke_process.sql
\echo 'v26-w4 spike SQL: runtime compensation-intent entrypoint'
\ir 032_runtime_compensation_intent.sql
\echo 'v26-w4 spike SQL: runtime inverse-consumption entrypoint'
\ir 033_runtime_consume_inverse.sql
\echo 'v26-w4 spike SQL: fixture control closed set'
\ir 040_fixture_control.sql
\echo 'v26-w4 spike SQL: positive grants'
\ir 050_grants.sql
\echo 'v26-w4 spike SQL: load complete'
