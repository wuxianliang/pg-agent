/* <begin connected objects> */
/*
1.1.0 -> 1.2.0 upgrade surface for the G9-2 execution set. It adds exactly one
member on the separate $libdir/pgagent_async library. The control file keeps
default_version 1.1.0; the update is explicit inside the disposable g9 chain.
No 1.0.0 or 1.1.0 member is redefined.
*/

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
