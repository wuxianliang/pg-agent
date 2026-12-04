-- Z3 shared z3_probe smoke cases.
-- Precondition: the candidate under test has already installed
-- z3_probe(input bytea) returns bytea in this scratch database.
-- Output lines are pipe-delimited so candidate runners can compare exact hex.
\set ON_ERROR_STOP on
\pset format unaligned
\pset tuples_only on

select 'contract|' || p.proname || '|' ||
       pg_get_function_identity_arguments(p.oid) || '|' ||
       pg_get_function_result(p.oid)
from pg_catalog.pg_proc p
join pg_catalog.pg_namespace n on n.oid = p.pronamespace
where p.proname = 'z3_probe'
  and n.nspname = 'public'
order by p.oid;

select 'case-empty|' || encode(z3_probe(decode('', 'hex')), 'hex');
select 'case-binary-mixed|' || encode(z3_probe(decode('41424300ff', 'hex')), 'hex');
