-- v29-migration-step: 0028_wasm_host_identity
-- Additive G7-3 execution identity reader. The native extension owner receives
-- EXECUTE only; all private Cordis reads remain inside the Cordis-owned definer.
CREATE FUNCTION pgagent_wasm.host_execution_identity_get(request bytea)
RETURNS text
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
#variable_conflict use_variable
DECLARE
  doc jsonb;
  sb_row record;
  eff_row record;
  pin_row record;
  pin jsonb;
  episode_epoch bigint;
  expected_attempt text;
BEGIN
  IF request IS NULL OR octet_length(request) = 0 OR octet_length(request) > 16384 THEN
    RETURN '{"v":1,"found":false,"reason":"invalid_request"}';
  END IF;
  BEGIN
    doc := convert_from(request, 'UTF8')::jsonb;
  EXCEPTION WHEN others THEN
    RETURN '{"v":1,"found":false,"reason":"invalid_request"}';
  END;
  IF jsonb_typeof(doc) <> 'object'
     OR NOT coalesce(v29_cordis.exact_keys(doc, ARRAY[
       'v','principal_id','backend_pid','run_id','effect_id','attempt_id','attempt','fence',
       'fiber_id','episode_id','epoch','pin_id','approval_id','attestation_id',
       'contract_digest','descriptor_digest','admission_id','logical_artifact_id','build_id'
     ]), false)
     OR doc->'v' <> '1'::jsonb THEN
    RETURN '{"v":1,"found":false,"reason":"invalid_request"}';
  END IF;
  IF NOT v29_cordis.json_uuid(doc->'principal_id')
     OR NOT v29_cordis.json_uuid(doc->'run_id')
     OR NOT v29_cordis.json_uuid(doc->'effect_id')
     OR NOT v29_cordis.json_uuid(doc->'attempt_id')
     OR NOT v29_cordis.json_uuid(doc->'fiber_id')
     OR NOT v29_cordis.json_uuid(doc->'episode_id')
     OR NOT v29_cordis.json_uuid(doc->'pin_id')
     OR NOT v29_cordis.json_uuid(doc->'approval_id')
     OR NOT v29_cordis.json_uuid(doc->'attestation_id')
     OR NOT v29_cordis.json_uuid(doc->'admission_id')
     OR NOT v29_cordis.json_uuid(doc->'logical_artifact_id')
     OR NOT v29_cordis.json_uuid(doc->'build_id')
     OR jsonb_typeof(doc->'backend_pid') <> 'number'
     OR jsonb_typeof(doc->'attempt') <> 'number'
     OR jsonb_typeof(doc->'fence') <> 'number'
     OR jsonb_typeof(doc->'epoch') <> 'number' THEN
    RETURN '{"v":1,"found":false,"reason":"invalid_request"}';
  END IF;

  SELECT bindings.principal, bindings.current_run_id, bindings.binding_generation INTO sb_row
    FROM v29_cordis.session_bindings bindings
   WHERE bindings.current_run_id = (doc->>'run_id')::uuid
     AND bindings.principal = doc->>'principal_id'
     AND bindings.closed_at IS NULL;
  IF NOT FOUND THEN
    RETURN '{"v":1,"found":false,"reason":"identity_mismatch"}';
  END IF;

  SELECT effects_row.effect_id, effects_row.run_id, effects_row.fiber_id, effects_row.episode_id,
         effects_row.attempt, effects_row.fence, effects_row.request_actor INTO eff_row
    FROM v29_cordis.effects effects_row
   WHERE effects_row.effect_id = (doc->>'effect_id')::uuid
     AND effects_row.run_id = (doc->>'run_id')::uuid;
  IF NOT FOUND
     OR eff_row.fiber_id IS DISTINCT FROM (doc->>'fiber_id')::uuid
     OR eff_row.episode_id IS DISTINCT FROM (doc->>'episode_id')::uuid
     OR eff_row.attempt <> (doc->>'attempt')::bigint
     OR eff_row.fence <> (doc->>'fence')::bigint
     OR eff_row.request_actor IS DISTINCT FROM session_user
     OR (doc->>'backend_pid')::bigint <> pg_backend_pid() THEN
    RETURN '{"v":1,"found":false,"reason":"identity_mismatch"}';
  END IF;

  SELECT episodes.epoch INTO episode_epoch
    FROM v29_cordis.episodes episodes
   WHERE episodes.fiber_id = eff_row.fiber_id
     AND episodes.episode_id = eff_row.episode_id;
  IF NOT FOUND OR episode_epoch <> (doc->>'epoch')::bigint THEN
    RETURN '{"v":1,"found":false,"reason":"identity_mismatch"}';
  END IF;

  SELECT pins.consumer_run_id INTO pin_row
    FROM v29_cordis.pins pins
   WHERE pins.pin_id = (doc->>'pin_id')::uuid
     AND pins.released_at IS NULL;
  IF NOT FOUND OR pin_row.consumer_run_id IS DISTINCT FROM (doc->>'run_id')::uuid THEN
    RETURN '{"v":1,"found":false,"reason":"pin_identity_mismatch"}';
  END IF;

  expected_attempt := v29_cordis.wasm_approval_uuid5(
    'v29-harness-attempt:' || (doc->>'effect_id') || ':' || (doc->>'attempt') || ':' || (doc->>'fence'))::text;
  IF expected_attempt IS DISTINCT FROM doc->>'attempt_id' THEN
    RETURN '{"v":1,"found":false,"reason":"attempt_mismatch"}';
  END IF;

  pin := convert_from(v29_cordis.harness_identity_get(
    convert_to(jsonb_build_object('v', 1, 'pin_id', doc->>'pin_id')::text, 'UTF8')), 'UTF8')::jsonb;
  IF (pin->>'found') IS DISTINCT FROM 'true'
     OR pin->>'pin_id' IS DISTINCT FROM doc->>'pin_id'
     OR pin->>'logical_artifact_id' IS DISTINCT FROM doc->>'logical_artifact_id'
     OR pin->>'build_id' IS DISTINCT FROM doc->>'build_id'
     OR pin->>'approval_id' IS DISTINCT FROM doc->>'approval_id'
     OR pin->>'attestation_id' IS DISTINCT FROM doc->>'attestation_id'
     OR pin->>'admission_id' IS DISTINCT FROM doc->>'admission_id'
     OR pin->>'contract_digest' IS DISTINCT FROM doc->>'contract_digest'
     OR pin->>'descriptor_digest' IS DISTINCT FROM doc->>'descriptor_digest' THEN
    RETURN '{"v":1,"found":false,"reason":"pin_identity_mismatch"}';
  END IF;
  RETURN '{"v":1,"found":true}';
END $$;
ALTER FUNCTION pgagent_wasm.host_execution_identity_get(bytea) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION pgagent_wasm.host_execution_identity_get(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm.host_execution_identity_get(bytea) TO v29_wasm_extension_owner;
-- v29-migration-step-end: 0028_wasm_host_identity
