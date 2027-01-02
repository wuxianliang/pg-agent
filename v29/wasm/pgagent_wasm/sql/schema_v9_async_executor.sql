-- v29-migration-step: 0035_wasm_async_executor
--
-- G9-2 execution set. The extension is already updated to 1.2.0 by the g9
-- provisioning path; this step installs the only public SQL gate and refuses to
-- run when the separate asynchronous library or its exact member is absent.
-- The 1.0.0/1.1.0 members, the control file and MODULE_PATHNAME stay untouched.

DO $async_executor_version$
DECLARE
  installed text;
  probin text;
  probin_symbol text;
BEGIN
  SELECT extversion INTO installed FROM pg_catalog.pg_extension WHERE extname = 'pgagent_wasm';
  IF installed IS DISTINCT FROM '1.2.0' THEN
    RAISE EXCEPTION 'async executor requires extension version 1.2.0, found %', installed
      USING ERRCODE = '55000';
  END IF;
  SELECT p.probin INTO probin
    FROM pg_catalog.pg_proc AS p
   WHERE p.oid = pg_catalog.to_regprocedure('pgagent_wasm._execute_async_step_native(bytea)');
  IF probin IS DISTINCT FROM '$libdir/pgagent_async' THEN
    RAISE EXCEPTION 'async executor member is missing or bound to another library'
      USING ERRCODE = '55000';
  END IF;
  SELECT p.prosrc INTO probin_symbol
    FROM pg_catalog.pg_proc AS p
   WHERE p.oid = pg_catalog.to_regprocedure('pgagent_wasm._execute_async_step_native(bytea)');
  IF probin_symbol IS DISTINCT FROM '_execute_async_step_native_wrapper' THEN
    RAISE EXCEPTION 'async executor member exports an unexpected symbol'
      USING ERRCODE = '55000';
  END IF;
END;
$async_executor_version$;

-- Read only registration metadata, never execute a registered statement here.
CREATE FUNCTION pgagent_wasm._async_query_qualification()
RETURNS jsonb
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $query_qualification$
DECLARE
  pin record;
  role_oid oid;
  -- Qualification policy is local and explicitly bound to this single template.
  -- Neither a caller parameter nor the old host callback policy selects it.
  template CONSTANT text := 'SELECT r.row_id, r.value FROM g7_query_fixture.scoped_rows AS r WHERE r.owner_key = $1 AND r.row_id > $2 ORDER BY r.row_id';
  query_key CONSTANT uuid := '20348cd8-435d-5b01-8dcd-188283fd77a9'::uuid;
BEGIN
  IF session_user IS DISTINCT FROM 'v29_g9_query_qual_executor'
     OR current_setting('transaction_isolation') <> 'read committed'
     OR NOT pg_has_role(session_user, 'v29_wasm_executor', 'USAGE')
     OR (pgagent_wasm.async_qualification_identity() ->> 'status') IS DISTINCT FROM 'qualified' THEN
    RETURN NULL;
  END IF;
  -- The same lock used by the existing register/revoke authority. This is
  -- acquired after the G9 admission locks and is held until transaction end.
  PERFORM pg_advisory_xact_lock_shared(829051026, hashtext('host_query_registration'));
  SELECT * INTO pin FROM pgagent_wasm.query_registrations AS q
   WHERE q.query_id = query_key ORDER BY q.query_version DESC LIMIT 1;
  IF NOT FOUND OR pin.query_version IS DISTINCT FROM 1
     OR pin.status IS DISTINCT FROM 'registered'
     OR convert_to(pin.sql_text, 'UTF8') IS DISTINCT FROM convert_to(template, 'UTF8')
     OR pin.sql_digest IS DISTINCT FROM '9ebfe373c4b9efa0b1be0b5d3df29e206ae7e34aae7a97fe38d749663693f8e2'
     OR pin.sql_digest IS DISTINCT FROM encode(pg_catalog.sha256(convert_to(pin.sql_text, 'UTF8')), 'hex')
     OR pin.param_schema_digest IS DISTINCT FROM '0434cc1b55ca4a45d9c477681a08cc7d5d1908aa2b11922bdfda36d9193f9445'
     OR pin.result_schema_digest IS DISTINCT FROM '6697858bb78e439cc360fadda01ce19c4a951b0f8c601e7d76b763dd8cab824d'
     OR pin.role_name IS DISTINCT FROM 'v29_readonly'
     OR pin.max_rows IS DISTINCT FROM 2 OR pin.max_bytes IS DISTINCT FROM 21
     OR pin.timeout_ms IS DISTINCT FROM 80 THEN
    RETURN NULL;
  END IF;
  SELECT r.oid INTO role_oid FROM pg_catalog.pg_roles AS r
   WHERE r.rolname = pin.role_name AND NOT r.rolsuper AND NOT r.rolbypassrls;
  IF role_oid IS NULL THEN
    RETURN NULL;
  END IF;
  RETURN jsonb_build_object('principal', session_user::text, 'query_id', pin.query_id::text,
                            'query_version', pin.query_version, 'sql_digest', pin.sql_digest,
                            'param_schema_digest', pin.param_schema_digest,
                            'result_schema_digest', pin.result_schema_digest,
                            'role_oid', role_oid::text, 'max_rows', pin.max_rows,
                            'max_bytes', pin.max_bytes, 'timeout_ms', pin.timeout_ms);
END;
$query_qualification$;
ALTER FUNCTION pgagent_wasm._async_query_qualification() OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm._async_query_qualification() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm._async_query_qualification() TO v29_cordis_executor;

-- Append to the existing audit authority before the query result is released.
CREATE FUNCTION pgagent_wasm._async_record_query(admission_digest bytea, snapshot_digest text, params bytea, reply bytea, rows integer)
RETURNS uuid
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $record_query$
DECLARE
  grant_pin jsonb;
  step uuid;
  context text;
BEGIN
  grant_pin := pgagent_wasm._async_query_qualification();
  IF grant_pin IS NULL OR octet_length(admission_digest) IS DISTINCT FROM 32
     OR snapshot_digest IS NULL OR snapshot_digest !~ '^[a-f0-9]{64}$'
     OR octet_length(params) IS DISTINCT FROM 9 OR rows IS NULL OR rows < 0
     OR rows > (grant_pin ->> 'max_rows')::integer
     OR octet_length(reply) IS DISTINCT FROM 5 + rows * 8 THEN
    RAISE EXCEPTION 'async query audit binding or counts invalid' USING ERRCODE = '55000';
  END IF;
  IF get_byte(params, 0) <> 1 OR substring(reply FROM 1 FOR 4) <> decode('01000000', 'hex')
     OR get_byte(reply, 4) <> rows THEN
    RAISE EXCEPTION 'async query audit codec invalid' USING ERRCODE = '55000';
  END IF;
  step := pg_catalog.gen_random_uuid();
  context := encode(pg_catalog.sha256(admission_digest ||
    convert_to(grant_pin::text || ':' || step::text || ':' || pg_current_xact_id()::text, 'UTF8')), 'hex');
  INSERT INTO pgagent_wasm.step_execution_links (
    step_execution_id, root_step_execution_id, parent_step_execution_id,
    depth, backend_pid, context_digest, snapshot_digest)
  VALUES (step, step, NULL, 1, pg_backend_pid(), context, snapshot_digest);
  INSERT INTO pgagent_wasm.step_query_logs (
    step_execution_id, query_seq, query_id, handle_digest, params_digest,
    result_digest, snapshot_digest, row_count, byte_count, outcome)
  VALUES (step, 0, (grant_pin ->> 'query_id')::uuid,
          encode(pg_catalog.sha256(convert_to('v29-g9-query-handle-v1:' || context || ':1', 'UTF8')), 'hex'),
          encode(pg_catalog.sha256(convert_to('v29-g9-query-params-v1:', 'UTF8') || params), 'hex'),
          encode(pg_catalog.sha256(convert_to('v29-g9-query-result-v1:', 'UTF8') || reply), 'hex'),
          snapshot_digest, rows, octet_length(reply), 'ok');
  RETURN step;
END;
$record_query$;
ALTER FUNCTION pgagent_wasm._async_record_query(bytea, text, bytea, bytea, integer) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm._async_record_query(bytea, text, bytea, bytea, integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm._async_record_query(bytea, text, bytea, bytea, integer) TO v29_cordis_executor;

CREATE FUNCTION pgagent_wasm.execute_async_step(admission uuid, request bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
SET row_security = on
AS $async_execute_step$
DECLARE
  facts jsonb;
  gate jsonb;
  policy uuid;
  approval uuid;
  reply bytea;
  query_grant jsonb;
  component_len integer;
  input_len integer;
  component bytea;
  admitted_digest text;
BEGIN
  IF admission IS NULL OR request IS NULL THEN
    RAISE EXCEPTION 'async execution request is null' USING ERRCODE = '22004';
  END IF;
  -- Waiting on a lock does not refresh a transaction-wide MVCC snapshot.
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    RAISE EXCEPTION 'async execution requires read committed' USING ERRCODE = '55000';
  END IF;
  IF octet_length(request) < 8 OR octet_length(request) > 131080 THEN
    RAISE EXCEPTION 'async execution request length is out of range' USING ERRCODE = '22023';
  END IF;
  component_len := (get_byte(request, 0) << 24) | (get_byte(request, 1) << 16)
                 | (get_byte(request, 2) << 8) | get_byte(request, 3);
  input_len := (get_byte(request, 4) << 24) | (get_byte(request, 5) << 16)
             | (get_byte(request, 6) << 8) | get_byte(request, 7);
  IF component_len <= 0 OR component_len > 65536 OR input_len < 0 OR input_len > 65536
     OR octet_length(request) <> 8 + component_len + input_len THEN
    RAISE EXCEPTION 'async execution request frame is invalid' USING ERRCODE = '22023';
  END IF;
  -- The admission is immutable. Use it to locate the policy; never derive
  -- lock keys or approval identity from caller-supplied metadata.
  facts := pgagent_wasm.async_admission_facts(admission);
  IF (facts ->> 'profile_id') IS DISTINCT FROM 'v29-wasm-async-admission-profile-v1' THEN
    RAISE EXCEPTION 'async execution requires an admitted qualification binding'
      USING ERRCODE = '55000';
  END IF;
  component := substring(request from 9 for component_len);
  admitted_digest := facts ->> 'artifact_digest';
  IF admitted_digest IS NULL OR encode(pg_catalog.sha256(component), 'hex') IS DISTINCT FROM admitted_digest THEN
    RAISE EXCEPTION 'async execution bytes do not match the admitted artifact'
      USING ERRCODE = '55000';
  END IF;
  policy := pgagent_wasm.async_policy_id(
    facts ->> 'profile_id', admitted_digest, facts ->> 'surface_digest',
    facts ->> 'parser_coordinate', facts ->> 'abi_coordinate', 'qualification');
  IF policy IS NULL THEN
    RAISE EXCEPTION 'async execution policy identity is absent' USING ERRCODE = '55000';
  END IF;

  -- Same lock order as the qualification writers. Readers use shared locks;
  -- publish/revoke/approve/attest already take exclusive locks on these keys.
  -- Both advisory and tuple locks survive the SQL call to transaction end.
  PERFORM pg_advisory_xact_lock_shared(829051034, hashtext('async_policy:' || policy::text));
  PERFORM pg_advisory_xact_lock_shared(829051014, hashtext('apr:' || admission::text));
  SELECT pin.approval_id INTO approval
    FROM v29_cordis.wasm_artifact_approvals AS pin
   WHERE pin.admission_id = admission AND pin.state = 'active';
  IF approval IS NULL THEN
    RAISE EXCEPTION 'async execution approval is absent' USING ERRCODE = '55000';
  END IF;
  PERFORM pg_advisory_xact_lock_shared(829051014, hashtext('apk:' || approval::text));
  PERFORM 1 FROM v29_cordis.wasm_artifact_approvals AS pin
   WHERE pin.approval_id = approval AND pin.admission_id = admission AND pin.state = 'active'
   FOR SHARE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'async execution approval changed before entry' USING ERRCODE = '55000';
  END IF;
  gate := pgagent_wasm.async_admission_gate(admission);
  IF (gate ->> 'status') IS DISTINCT FROM 'admitted'
     OR (gate ->> 'policy_id') IS DISTINCT FROM policy::text
     OR (gate ->> 'approval_id') IS DISTINCT FROM approval::text
     OR (gate ->> 'artifact_digest') IS DISTINCT FROM admitted_digest THEN
    RAISE EXCEPTION 'async execution qualification binding is not current'
      USING ERRCODE = '55000';
  END IF;
  IF session_user = 'v29_g9_query_qual_executor' THEN
    query_grant := pgagent_wasm._async_query_qualification();
    IF query_grant IS NULL THEN
      RAISE EXCEPTION 'async query qualification binding is not current' USING ERRCODE = '55000';
    END IF;
  END IF;
  -- The private member gets a server-produced prefix, never parsed from the
  -- public request. It rechecks the pin using its own fresh authorization
  -- snapshot and keeps the data snapshot separate.
  reply := pgagent_wasm._execute_async_step_native(
    pg_catalog.uuid_send(admission) || pg_catalog.sha256(pg_catalog.convert_to(gate::text, 'UTF8')) || request);
  -- The frozen gate also checks wall-clock expiry; transaction locks alone
  -- cannot protect time. A changed decision must not yield response bytes.
  IF pgagent_wasm.async_admission_gate(admission) IS DISTINCT FROM gate THEN
    RAISE EXCEPTION 'async execution qualification binding changed before return'
      USING ERRCODE = '55000';
  END IF;
  IF query_grant IS NOT NULL
     AND pgagent_wasm._async_query_qualification() IS DISTINCT FROM query_grant THEN
    RAISE EXCEPTION 'async query qualification binding changed before return' USING ERRCODE = '55000';
  END IF;
  RETURN reply;
END;
$async_execute_step$;

ALTER FUNCTION pgagent_wasm.execute_async_step(uuid, bytea) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION pgagent_wasm.execute_async_step(uuid, bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_async_step(uuid, bytea) TO v29_wasm_executor;
GRANT EXECUTE ON FUNCTION pgagent_wasm._execute_async_step_native(bytea) TO v29_cordis_executor;

-- Read-only observation of the current backend's last matching case.
CREATE FUNCTION pgagent_wasm.read_async_exec_diag(case_key integer)
RETURNS jsonb
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $read_async_diag$
BEGIN
  IF session_user IS DISTINCT FROM 'v29_g9_qual_diag'
     OR NOT pg_has_role(session_user, 'v29_wasm_executor', 'USAGE') THEN
    RAISE EXCEPTION 'async diagnostics require a qualification principal' USING ERRCODE = '42501';
  END IF;
  RETURN pgagent_wasm._read_async_exec_diag(case_key);
END;
$read_async_diag$;
ALTER FUNCTION pgagent_wasm.read_async_exec_diag(integer) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.read_async_exec_diag(integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm.read_async_exec_diag(integer) TO v29_wasm_executor;
