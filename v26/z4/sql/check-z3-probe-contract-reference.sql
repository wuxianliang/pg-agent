-- Z3 shared SQL contract shape check.
-- Run after the candidate-specific CREATE EXTENSION / function installation.
-- Expected single output column value:
--   z3_probe|input bytea|bytea
\pset format unaligned
\pset tuples_only on
select p.proname || '|' ||
       pg_get_function_identity_arguments(p.oid) || '|' ||
       pg_get_function_result(p.oid)
from pg_catalog.pg_proc p
join pg_catalog.pg_namespace n on n.oid = p.pronamespace
where p.proname = 'z3_probe'
  and n.nspname = 'public'
order by p.oid;
