CREATE FUNCTION pgagent_native.check_offer(bytea, bytea, bigint, integer)
RETURNS integer AS 'MODULE_PATHNAME', 'pgagent_check_offer'
LANGUAGE C SECURITY INVOKER CALLED ON NULL INPUT PARALLEL UNSAFE
SET search_path = pg_catalog;
REVOKE ALL ON SCHEMA pgagent_native FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_native.check_offer(bytea, bytea, bigint, integer) FROM PUBLIC;
