-- v26 W5 Lane A spike-only SQL loader.  Load as a database superuser in a
-- fresh disposable PostgreSQL 18.4 scratch database:
--   psql -XAtq -v ON_ERROR_STOP=1 -f v26/w5/sql/000_load.sql
-- The loader is intentionally not idempotent.  It is not production schema,
-- not a production role/RLS model, and not the W5 authoritative gate.

\set ON_ERROR_STOP on

\echo 'v26-w5 lane-a scratch SQL: roles'
\ir 001_roles.sql
\echo 'v26-w5 lane-a scratch SQL: schema'
\ir 010_schema.sql
\echo 'v26-w5 lane-a scratch SQL: fixture control'
\ir 020_fixture_control.sql
\echo 'v26-w5 lane-a scratch SQL: retirement and final close'
\ir 030_retirement.sql
\echo 'v26-w5 lane-a scratch SQL: compensation span control'
\ir 035_compensation.sql
\echo 'v26-w5 lane-a scratch SQL: ordinary read face and admission'
\ir 040_readface.sql
\echo 'v26-w5 lane-a scratch SQL: positive grants'
\ir 050_grants.sql
\echo 'v26-w5 lane-a scratch SQL: load complete'
