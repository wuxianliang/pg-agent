-- v29-migration-step: 0022_cordis_runtime_prerequisites
--
-- G5H R2: two narrow, additive Cordis functions required before the Harness
-- runtime can be wired:
--   1. run_stream_ensure(request)  idempotently creates one run_stream_state row
--      from the authoritative session binding; it never resets a sealed stream.
--   2. harness_identity_get(request) returns the S1 artifact identity fields
--      (logical_artifact_id/build_id/approval_id/attestation_id/admission_id/
--      artifact_digest) from the pin -> contribution -> install chain plus the
--      executor build binding.  It reads no pgagent_wasm table directly.
-- Both are SECURITY DEFINER, owned by v29_cordis_executor, EXECUTE only to
-- v29_runtime; no direct table DML grant is added.

CREATE FUNCTION v29_cordis.run_stream_ensure(request bytea)
RETURNS bytea LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
#variable_conflict use_variable
DECLARE
  doc jsonb;
  v_run uuid;
  sb v29_cordis.session_bindings%ROWTYPE;
  st v29_cordis.run_stream_state%ROWTYPE;
  n integer;
BEGIN
  PERFORM pg_advisory_xact_lock(24, 1);
  IF request IS NULL OR octet_length(request) = 0 OR octet_length(request) > 4096 THEN
    RETURN convert_to('{"reason":"invalid_request","v":1,"disposition":"refused"}', 'UTF8');
  END IF;
  BEGIN
    doc := convert_from(request, 'UTF8')::jsonb;
  EXCEPTION WHEN others THEN
    RETURN convert_to('{"reason":"invalid_request","v":1,"disposition":"refused"}', 'UTF8');
  END;
  IF jsonb_typeof(doc) <> 'object'
     OR NOT coalesce(v29_cordis.exact_keys(doc, ARRAY['v','run_id']), false)
     OR doc->'v' <> '1'::jsonb
     OR NOT v29_cordis.json_uuid(doc->'run_id') THEN
    RETURN convert_to('{"reason":"invalid_request","v":1,"disposition":"refused"}', 'UTF8');
  END IF;
  v_run := (doc->>'run_id')::uuid;

  SELECT count(*) INTO n FROM v29_cordis.session_bindings b
   WHERE b.current_run_id = v_run AND b.closed_at IS NULL;
  IF n <> 1 THEN
    RETURN convert_to('{"reason":"binding_not_found","v":1,"disposition":"refused"}', 'UTF8');
  END IF;
  SELECT * INTO sb FROM v29_cordis.session_bindings b
   WHERE b.current_run_id = v_run AND b.closed_at IS NULL;

  SELECT * INTO st FROM v29_cordis.run_stream_state s WHERE s.run_id = v_run FOR UPDATE;
  IF FOUND THEN
    IF st.principal_id = sb.principal AND st.session_id = sb.session_id
       AND st.binding_generation = sb.binding_generation THEN
      RETURN convert_to(jsonb_build_object('v',1,'disposition','replay',
        'run_id',v_run::text,'closed',st.closed)::text, 'UTF8');
    END IF;
    RETURN convert_to('{"reason":"identity_conflict","v":1,"disposition":"refused"}', 'UTF8');
  END IF;

  INSERT INTO v29_cordis.run_stream_state
    (run_id, principal_id, session_id, binding_generation)
  VALUES (v_run, sb.principal, sb.session_id, sb.binding_generation);

  RETURN convert_to(jsonb_build_object('v',1,'disposition','created',
    'run_id',v_run::text,'closed',false)::text, 'UTF8');
END $$;

ALTER FUNCTION v29_cordis.run_stream_ensure(bytea) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.run_stream_ensure(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.run_stream_ensure(bytea) TO v29_runtime;

CREATE FUNCTION v29_cordis.harness_identity_get(request bytea)
RETURNS bytea LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
#variable_conflict use_variable
DECLARE
  doc jsonb;
  v_pin uuid;
  p v29_cordis.pins%ROWTYPE;
  c v29_cordis.contributions%ROWTYPE;
  i v29_cordis.installs%ROWTYPE;
  w v29_cordis.wasm_build_bindings%ROWTYPE;
BEGIN
  IF request IS NULL OR octet_length(request) = 0 OR octet_length(request) > 4096 THEN
    RETURN convert_to('{"reason":"invalid_request","v":1,"found":false}', 'UTF8');
  END IF;
  BEGIN
    doc := convert_from(request, 'UTF8')::jsonb;
  EXCEPTION WHEN others THEN
    RETURN convert_to('{"reason":"invalid_request","v":1,"found":false}', 'UTF8');
  END;
  IF jsonb_typeof(doc) <> 'object'
     OR NOT coalesce(v29_cordis.exact_keys(doc, ARRAY['v','pin_id']), false)
     OR doc->'v' <> '1'::jsonb
     OR NOT v29_cordis.json_uuid(doc->'pin_id') THEN
    RETURN convert_to('{"reason":"invalid_request","v":1,"found":false}', 'UTF8');
  END IF;
  v_pin := (doc->>'pin_id')::uuid;

  SELECT * INTO p FROM v29_cordis.pins x WHERE x.pin_id = v_pin;
  IF NOT FOUND OR p.released_at IS NOT NULL THEN
    RETURN convert_to('{"reason":"pin_not_found","v":1,"found":false}', 'UTF8');
  END IF;
  SELECT * INTO c FROM v29_cordis.contributions x WHERE x.contribution_id = p.contribution_id;
  IF NOT FOUND OR c.state <> 'active' OR c.released_at IS NOT NULL THEN
    RETURN convert_to('{"reason":"contribution_not_active","v":1,"found":false}', 'UTF8');
  END IF;
  SELECT inst.* INTO i FROM v29_cordis.fibers f
    JOIN v29_cordis.installs inst ON inst.install_id = f.install_id
   WHERE f.fiber_id = p.provider_fiber_id;
  IF NOT FOUND THEN
    RETURN convert_to('{"reason":"install_not_found","v":1,"found":false}', 'UTF8');
  END IF;
  IF i.build_id IS NULL OR i.approval_id IS NULL OR i.attestation_id IS NULL
     OR i.artifact_bytes_digest IS NULL THEN
    RETURN convert_to('{"reason":"artifact_identity_missing","v":1,"found":false}', 'UTF8');
  END IF;
  SELECT * INTO w FROM v29_cordis.wasm_build_bindings b WHERE b.approval_id = i.approval_id;
  IF NOT FOUND OR w.logical_artifact_id::text <> i.logical_artifact_id THEN
    RETURN convert_to('{"reason":"build_binding_missing","v":1,"found":false}', 'UTF8');
  END IF;

  RETURN convert_to(jsonb_build_object(
    'v',1,'found',true,
    'pin_id',v_pin::text,
    'logical_artifact_id',i.logical_artifact_id,
    'build_id',i.build_id::text,
    'approval_id',i.approval_id::text,
    'attestation_id',i.attestation_id::text,
    'admission_id',w.admission_id::text,
    'artifact_digest',i.artifact_bytes_digest,
    'contract_digest',p.contract_digest,
    'descriptor_digest',c.descriptor_digest)::text, 'UTF8');
END $$;

ALTER FUNCTION v29_cordis.harness_identity_get(bytea) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.harness_identity_get(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.harness_identity_get(bytea) TO v29_runtime;
-- v29-migration-step-end: 0022_cordis_runtime_prerequisites
