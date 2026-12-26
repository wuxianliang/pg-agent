-- v29-migration-step: 0015_wasm_executor
CREATE EXTENSION pgagent_wasm WITH SCHEMA pgagent_wasm VERSION '1.0.0';
ALTER FUNCTION pgagent_wasm.pgagent_wasm_smoke() OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.pgagent_wasm_smoke() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm.pgagent_wasm_smoke() TO v29_migration_admin;
ALTER FUNCTION pgagent_wasm._execute_step_native(bytea) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm._execute_step_native(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm._execute_step_native(bytea) TO v29_wasm_extension_owner;
-- v29-migration-step-end: 0015_wasm_executor
