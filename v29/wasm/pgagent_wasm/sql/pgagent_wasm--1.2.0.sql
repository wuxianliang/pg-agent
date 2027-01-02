/* <begin connected objects> */
/*
This file is the declared 1.1.0 install surface for the G7 synchronous host
import entry. It is authored by hand in G7-1 because the native symbol it
declares is delivered by G7-2; when that symbol lands the file is regenerated
from the crate source and re-pinned together with the control file.

Installing 1.1.0 before the symbol exists fails loudly at CREATE FUNCTION, so
nothing silently gains a host entry. Migration 26 never installs or upgrades
this script, and the control file stays at 1.0.0 until the coordinated G7-2
re-pin.

The host member is installed owned by v29_wasm_extension_owner with PUBLIC
EXECUTE revoked and no role granted: the only legal caller is the SECURITY
DEFINER entry pgagent_wasm.execute_host_step(bytea).
*/
/* </end connected objects> */

/* <begin connected objects> */
-- src/lib.rs:15
-- pgagent_wasm::pgagent_wasm_smoke
CREATE  FUNCTION "pgagent_wasm_smoke"() RETURNS TEXT /* & '_ str */
STRICT
LANGUAGE c /* Rust */
AS 'MODULE_PATHNAME', 'pgagent_wasm_smoke_wrapper';
/* </end connected objects> */

/* <begin connected objects> */
-- src/lib.rs:21
-- pgagent_wasm::_execute_step_native
CREATE  FUNCTION "_execute_step_native"(
	"_payload" bytea /* Vec < u8 > */
) RETURNS bytea /* Vec < u8 > */
STRICT
LANGUAGE c /* Rust */
AS 'MODULE_PATHNAME', '_execute_step_native_wrapper';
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

/* <begin connected objects> */
/*
G9-2 asynchronous execution member. The separate library is declared by an
explicit $libdir path: the control file and MODULE_PATHNAME stay at 1.1.0, and
the 1.0.0/1.1.0 members are untouched. The owner is the extension owner with
PUBLIC revoked; the only intended caller is the SECURITY DEFINER gate
pgagent_wasm.execute_async_step created by migration step 35.
*/
CREATE  FUNCTION pgagent_wasm."_execute_async_step_native"(
	"_payload" bytea
) RETURNS bytea
STRICT
LANGUAGE c
AS '$libdir/pgagent_async', '_execute_async_step_native_wrapper';
ALTER FUNCTION pgagent_wasm._execute_async_step_native(bytea) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm._execute_async_step_native(bytea) FROM PUBLIC;
/* </end connected objects> */

/* <begin connected objects> */
-- Qualification counters only; no execution or mutating method.
CREATE FUNCTION pgagent_wasm._read_async_exec_diag(case_key integer)
RETURNS jsonb
STRICT
LANGUAGE c
AS '$libdir/pgagent_async', '_read_async_exec_diag_wrapper';
ALTER FUNCTION pgagent_wasm._read_async_exec_diag(integer) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm._read_async_exec_diag(integer) FROM PUBLIC;
/* </end connected objects> */

/* <begin connected objects> */
-- G9-2 successor child execution member on the separate 1.2.0 library.
CREATE  FUNCTION pgagent_wasm."_execute_async_child_step_native"(
	"_payload" bytea
) RETURNS bytea
STRICT
LANGUAGE c
AS '$libdir/pgagent_async', '_execute_async_child_step_native_wrapper';
ALTER FUNCTION pgagent_wasm._execute_async_child_step_native(bytea) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm._execute_async_child_step_native(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm._execute_async_child_step_native(bytea) TO v29_cordis_executor;
/* </end connected objects> */

/* <begin connected objects> */
-- Qualification-only future/stream vector probe on the separate 1.2.0 library.
CREATE FUNCTION pgagent_wasm._execute_async_vector_probe_native(_payload bytea)
RETURNS bytea
STRICT
LANGUAGE c
AS '$libdir/pgagent_async', '_execute_async_vector_probe_wrapper';
ALTER FUNCTION pgagent_wasm._execute_async_vector_probe_native(bytea) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm._execute_async_vector_probe_native(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm._execute_async_vector_probe_native(bytea) TO v29_cordis_executor;
/* </end connected objects> */
