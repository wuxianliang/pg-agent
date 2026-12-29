/* <begin connected objects> */
/*
This file is the declared 1.0.0 -> 1.1.0 upgrade surface for the G7 synchronous
host import entry. It adds exactly one native member and edits no 1.0.0 member.
Migration 26 does not run ALTER EXTENSION UPDATE; the upgrade stays inert until
G7-2 delivers the symbol and the control file is re-pinned.

The added member is owned by v29_wasm_extension_owner with PUBLIC EXECUTE
revoked and no role granted, so the extension update cannot widen the host
surface on its own.
*/
/* </end connected objects> */

/* <begin connected objects> */
-- src/host_import.rs
-- pgagent_wasm::_execute_host_step_native
CREATE  FUNCTION pgagent_wasm."_execute_host_step_native"(
	"_payload" bytea /* Vec < u8 > */
) RETURNS bytea /* Vec < u8 > */
STRICT
LANGUAGE c /* Rust */
AS 'MODULE_PATHNAME', '_execute_host_step_native_wrapper';
ALTER FUNCTION pgagent_wasm._execute_host_step_native(bytea) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm._execute_host_step_native(bytea) FROM PUBLIC;
/* </end connected objects> */
