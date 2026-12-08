-- M2 session binding authority.  Session wrappers write only the two session
-- tables directly; every run/effect mutation is delegated to the run verbs.
CREATE FUNCTION v24._session_inner_key(p_principal uuid, p_session_id uuid,
  p_op text, p_request_key text) RETURNS text
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
SET search_path = pg_catalog, v24 AS $$
  SELECT 'v24sess:' || encode(sha256(convert_to(v24.canonical_json(
    jsonb_build_array(p_principal, p_session_id, p_op, p_request_key)), 'UTF8')), 'hex')
$$;

CREATE FUNCTION v24._session_write_receipt(p_principal uuid, p_session_id uuid,
  p_op text, p_request_key text, p_payload jsonb, p_inner_key text,
  p_response jsonb, p_terminal_rejection boolean) RETURNS boolean
LANGUAGE plpgsql VOLATILE SECURITY INVOKER
SET search_path = pg_catalog, v24 AS $$
DECLARE
  stored_response jsonb;
  canonical bytea;
BEGIN
  canonical := convert_to(v24.canonical_json(p_payload), 'UTF8');
  IF NOT p_terminal_rejection THEN
    SELECT r.response INTO stored_response
      FROM v24.requests r
     WHERE r.principal_id = p_principal AND r.request_key = p_inner_key;
    IF NOT FOUND OR stored_response IS DISTINCT FROM p_response THEN
      RETURN false;
    END IF;
  END IF;
  INSERT INTO v24.session_commands(
    principal_id, request_key, session_id, op, canonical_bytes,
    request_digest, inner_request_key, response)
  VALUES(p_principal, p_request_key, p_session_id, p_op, canonical,
    sha256(canonical), p_inner_key, p_response);
  RETURN true;
END;
$$;

CREATE FUNCTION v24.resolve_session(p_principal uuid, p_session_id uuid)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = pg_catalog, v24 AS $$
DECLARE
  binding v24.session_bindings%ROWTYPE;
  projection jsonb;
BEGIN
  IF p_principal IS NULL OR p_session_id IS NULL
     OR p_principal IS DISTINCT FROM v24.principal_id(session_user) THEN
    RETURN v24.error_v1('not_found_or_denied');
  END IF;
  SELECT * INTO binding FROM v24.session_bindings b
   WHERE b.principal_id = p_principal AND b.session_id = p_session_id;
  IF NOT FOUND THEN
    RETURN v24.error_v1('not_found_or_denied');
  END IF;
  projection := v24.run_projection(binding.current_run_id);
  RETURN jsonb_build_object(
    'v', 1,
    'session', jsonb_build_object(
      'principal_id', binding.principal_id,
      'session_id', binding.session_id,
      'current_run_id', binding.current_run_id,
      'binding_generation', binding.binding_generation,
      'last_command_id', binding.last_command_id,
      'created_at', binding.created_at,
      'updated_at', binding.updated_at,
      'import_provenance', binding.import_provenance),
    'run', projection,
    'revision_cursor', projection->'revision');
END;
$$;

CREATE FUNCTION v24.session_start(p_principal uuid, p_session_id uuid,
  p_scope_id uuid, p_owner_fiber_id uuid, p_input jsonb, p_budget jsonb,
  p_request_key text) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = pg_catalog, v24 AS $$
DECLARE
  payload jsonb;
  inner_key text;
  inner_effect uuid;
  existing v24.session_commands%ROWTYPE;
  response jsonb;
  run_id uuid;
  receipt_written boolean;
BEGIN
  IF p_principal IS NULL OR p_session_id IS NULL OR p_scope_id IS NULL
     OR p_input IS NULL OR jsonb_typeof(p_input) IS DISTINCT FROM 'object'
     OR p_budget IS NULL OR jsonb_typeof(p_budget) IS DISTINCT FROM 'object'
     OR p_request_key IS NULL OR length(p_request_key) NOT BETWEEN 1 AND 512
     OR p_principal IS DISTINCT FROM v24.principal_id(session_user) THEN
    RETURN v24.error_v1('invalid_args');
  END IF;
  payload := jsonb_build_object(
    'op','session_start','session_id',p_session_id,'scope_id',p_scope_id,
    'owner_fiber_id',p_owner_fiber_id,'input',p_input,'budget',p_budget);
  inner_key := v24._session_inner_key(p_principal,p_session_id,'start',p_request_key);
  PERFORM pg_catalog.pg_advisory_xact_lock(hashtextextended(
    'v24-session:' || p_principal::text || ':' || p_session_id::text, 24));
  PERFORM pg_catalog.pg_advisory_xact_lock(24, 1);
  SELECT * INTO existing FROM v24.session_commands c
   WHERE c.principal_id=p_principal AND c.request_key=p_request_key;
  IF FOUND THEN
    IF existing.canonical_bytes IS DISTINCT FROM convert_to(v24.canonical_json(payload),'UTF8')
       OR existing.request_digest IS DISTINCT FROM sha256(convert_to(v24.canonical_json(payload),'UTF8')) THEN
      RETURN v24.error_v1('request_conflict');
    END IF;
    RETURN existing.response;
  END IF;
  IF EXISTS (SELECT 1 FROM v24.session_bindings b
              WHERE b.principal_id=p_principal AND b.session_id=p_session_id) THEN
    RETURN v24.error_v1('request_conflict', jsonb_build_object('reason','session_binding_exists'));
  END IF;
  response := v24.start(p_scope_id,p_owner_fiber_id,p_input,p_budget,inner_key);
  inner_effect := v24.effect_id_for(p_principal,inner_key,'command_start');
  receipt_written := v24._session_write_receipt(p_principal,p_session_id,'start',
    p_request_key,payload,inner_key,response,false);
  IF response->>'disposition' = 'committed' THEN
    IF NOT receipt_written THEN
      RAISE EXCEPTION 'session inner receipt missing' USING ERRCODE = 'XX000';
    END IF;
    run_id := (response->'emitted'->>0)::uuid;
    INSERT INTO v24.session_bindings(
      principal_id,session_id,current_run_id,binding_generation,last_command_id)
    VALUES(p_principal,p_session_id,run_id,1,inner_effect);
  END IF;
  RETURN response;
END;
$$;

CREATE FUNCTION v24.session_cancel(p_principal uuid, p_session_id uuid,
  p_expected_run_id uuid, p_expected_generation bigint, p_request_key text)
RETURNS jsonb LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = pg_catalog, v24 AS $$
DECLARE
  payload jsonb;
  inner_key text;
  inner_effect uuid;
  existing v24.session_commands%ROWTYPE;
  binding v24.session_bindings%ROWTYPE;
  response jsonb;
BEGIN
  IF p_principal IS NULL OR p_session_id IS NULL OR p_expected_run_id IS NULL
     OR p_expected_generation IS NULL OR p_expected_generation < 0
     OR p_request_key IS NULL OR length(p_request_key) NOT BETWEEN 1 AND 512
     OR p_principal IS DISTINCT FROM v24.principal_id(session_user) THEN
    RETURN v24.error_v1('invalid_args');
  END IF;
  payload := jsonb_build_object(
    'op','session_cancel','session_id',p_session_id,
    'expected_run_id',p_expected_run_id,'expected_generation',p_expected_generation);
  inner_key := v24._session_inner_key(p_principal,p_session_id,'cancel',p_request_key);
  PERFORM pg_catalog.pg_advisory_xact_lock(hashtextextended(
    'v24-session:' || p_principal::text || ':' || p_session_id::text, 24));
  PERFORM pg_catalog.pg_advisory_xact_lock(24, 1);
  SELECT * INTO existing FROM v24.session_commands c
   WHERE c.principal_id=p_principal AND c.request_key=p_request_key;
  IF FOUND THEN
    IF existing.canonical_bytes IS DISTINCT FROM convert_to(v24.canonical_json(payload),'UTF8')
       OR existing.request_digest IS DISTINCT FROM sha256(convert_to(v24.canonical_json(payload),'UTF8')) THEN
      RETURN v24.error_v1('request_conflict');
    END IF;
    RETURN existing.response;
  END IF;
  SELECT * INTO binding FROM v24.session_bindings b
   WHERE b.principal_id=p_principal AND b.session_id=p_session_id
   FOR UPDATE;
  IF NOT FOUND THEN
    RETURN v24.error_v1('not_found_or_denied');
  END IF;
  PERFORM 1 FROM v24.runs r WHERE r.run_id=binding.current_run_id FOR UPDATE;
  IF binding.current_run_id IS DISTINCT FROM p_expected_run_id THEN
    RETURN v24.error_v1('stale_generation', jsonb_build_object('reason','run_incarnation'));
  END IF;
  response := v24.cancel(binding.current_run_id,p_expected_generation,inner_key);
  inner_effect := v24.effect_id_for(p_principal,inner_key,'command_cancel');
  PERFORM v24._session_write_receipt(p_principal,p_session_id,'cancel',
    p_request_key,payload,inner_key,response,false);
  RETURN response;
END;
$$;

CREATE FUNCTION v24.session_respond(p_principal uuid, p_session_id uuid,
  p_interaction_id uuid, p_response jsonb, p_expected_run_id uuid,
  p_expected_generation bigint, p_request_key text)
RETURNS jsonb LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = pg_catalog, v24 AS $$
DECLARE
  payload jsonb;
  inner_key text;
  inner_effect uuid;
  existing v24.session_commands%ROWTYPE;
  binding v24.session_bindings%ROWTYPE;
  response jsonb;
BEGIN
  IF p_principal IS NULL OR p_session_id IS NULL OR p_interaction_id IS NULL
     OR p_response IS NULL OR jsonb_typeof(p_response) IS DISTINCT FROM 'object'
     OR p_expected_run_id IS NULL OR p_expected_generation IS NULL
     OR p_expected_generation < 0
     OR p_request_key IS NULL OR length(p_request_key) NOT BETWEEN 1 AND 512
     OR p_principal IS DISTINCT FROM v24.principal_id(session_user) THEN
    RETURN v24.error_v1('invalid_args');
  END IF;
  payload := jsonb_build_object(
    'op','session_respond','session_id',p_session_id,
    'interaction_id',p_interaction_id,'response',p_response,
    'expected_run_id',p_expected_run_id,'expected_generation',p_expected_generation);
  inner_key := v24._session_inner_key(p_principal,p_session_id,'respond',p_request_key);
  PERFORM pg_catalog.pg_advisory_xact_lock(hashtextextended(
    'v24-session:' || p_principal::text || ':' || p_session_id::text, 24));
  PERFORM pg_catalog.pg_advisory_xact_lock(24, 1);
  SELECT * INTO existing FROM v24.session_commands c
   WHERE c.principal_id=p_principal AND c.request_key=p_request_key;
  IF FOUND THEN
    IF existing.canonical_bytes IS DISTINCT FROM convert_to(v24.canonical_json(payload),'UTF8')
       OR existing.request_digest IS DISTINCT FROM sha256(convert_to(v24.canonical_json(payload),'UTF8')) THEN
      RETURN v24.error_v1('request_conflict');
    END IF;
    RETURN existing.response;
  END IF;
  SELECT * INTO binding FROM v24.session_bindings b
   WHERE b.principal_id=p_principal AND b.session_id=p_session_id
   FOR UPDATE;
  IF NOT FOUND THEN
    RETURN v24.error_v1('not_found_or_denied');
  END IF;
  PERFORM 1 FROM v24.runs r WHERE r.run_id=binding.current_run_id FOR UPDATE;
  IF binding.current_run_id IS DISTINCT FROM p_expected_run_id THEN
    RETURN v24.error_v1('stale_generation', jsonb_build_object('reason','run_incarnation'));
  END IF;
  response := v24.respond(binding.current_run_id,p_interaction_id,p_response,
    p_expected_generation,inner_key);
  inner_effect := v24.effect_id_for(p_principal,inner_key,'command_respond');
  PERFORM v24._session_write_receipt(p_principal,p_session_id,'respond',
    p_request_key,payload,inner_key,response,false);
  RETURN response;
END;
$$;

CREATE FUNCTION v24.session_steer(p_principal uuid, p_session_id uuid,
  p_instruction text, p_successor_input jsonb, p_successor_budget jsonb,
  p_expected_run_id uuid, p_expected_generation bigint, p_request_key text)
RETURNS jsonb LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = pg_catalog, v24 AS $$
DECLARE
  payload jsonb;
  inner_key text;
  inner_effect uuid;
  existing v24.session_commands%ROWTYPE;
  binding v24.session_bindings%ROWTYPE;
  current_run v24.runs%ROWTYPE;
  response jsonb;
  rejection jsonb;
  successor uuid;
  receipt_written boolean;
BEGIN
  IF p_principal IS NULL OR p_session_id IS NULL
     OR p_instruction IS NULL OR length(p_instruction) NOT BETWEEN 1 AND 8192
     OR p_successor_input IS NULL OR jsonb_typeof(p_successor_input) IS DISTINCT FROM 'object'
     OR p_successor_budget IS NULL OR jsonb_typeof(p_successor_budget) IS DISTINCT FROM 'object'
     OR p_expected_run_id IS NULL OR p_expected_generation IS NULL
     OR p_expected_generation < 0
     OR p_request_key IS NULL OR length(p_request_key) NOT BETWEEN 1 AND 512
     OR p_principal IS DISTINCT FROM v24.principal_id(session_user) THEN
    RETURN v24.error_v1('invalid_args');
  END IF;
  payload := jsonb_build_object(
    'op','session_steer','session_id',p_session_id,'instruction',p_instruction,
    'successor_input',p_successor_input,'successor_budget',p_successor_budget,
    'expected_run_id',p_expected_run_id,'expected_generation',p_expected_generation);
  inner_key := v24._session_inner_key(p_principal,p_session_id,'steer',p_request_key);
  PERFORM pg_catalog.pg_advisory_xact_lock(hashtextextended(
    'v24-session:' || p_principal::text || ':' || p_session_id::text, 24));
  PERFORM pg_catalog.pg_advisory_xact_lock(24, 1);
  SELECT * INTO existing FROM v24.session_commands c
   WHERE c.principal_id=p_principal AND c.request_key=p_request_key;
  IF FOUND THEN
    IF existing.canonical_bytes IS DISTINCT FROM convert_to(v24.canonical_json(payload),'UTF8')
       OR existing.request_digest IS DISTINCT FROM sha256(convert_to(v24.canonical_json(payload),'UTF8')) THEN
      RETURN v24.error_v1('request_conflict');
    END IF;
    RETURN existing.response;
  END IF;
  SELECT * INTO binding FROM v24.session_bindings b
   WHERE b.principal_id=p_principal AND b.session_id=p_session_id
   FOR UPDATE;
  IF NOT FOUND THEN
    RETURN v24.error_v1('not_found_or_denied');
  END IF;
  SELECT * INTO current_run FROM v24.runs r WHERE r.run_id=binding.current_run_id FOR UPDATE;
  IF current_run.status IN ('completed','failed','cancelled','blocked_unknown') THEN
    IF binding.current_run_id IS DISTINCT FROM p_expected_run_id THEN
      rejection := v24.error_v1('stale_generation', jsonb_build_object('reason','run_incarnation'));
      PERFORM v24._session_write_receipt(p_principal,p_session_id,'steer',
        p_request_key,payload,inner_key,rejection,true);
      RETURN rejection;
    END IF;
    IF current_run.driving_generation IS DISTINCT FROM p_expected_generation THEN
      rejection := v24.error_v1('stale_generation');
      PERFORM v24._session_write_receipt(p_principal,p_session_id,'steer',
        p_request_key,payload,inner_key,rejection,true);
      RETURN rejection;
    END IF;
    response := v24.start(current_run.scope_id,current_run.owner_fiber_id,
      p_successor_input,p_successor_budget,inner_key);
    inner_effect := v24.effect_id_for(p_principal,inner_key,'command_start');
    receipt_written := v24._session_write_receipt(p_principal,p_session_id,'steer',
      p_request_key,payload,inner_key,response,false);
    IF response->>'disposition' = 'committed' THEN
      IF NOT receipt_written THEN
        RAISE EXCEPTION 'session inner receipt missing' USING ERRCODE = 'XX000';
      END IF;
      successor := (response->'emitted'->>0)::uuid;
      UPDATE v24.session_bindings b
         SET current_run_id=successor,
             binding_generation=b.binding_generation+1,
             last_command_id=inner_effect,
             updated_at=now()
       WHERE b.principal_id=p_principal AND b.session_id=p_session_id;
    END IF;
    RETURN response;
  END IF;
  IF binding.current_run_id IS DISTINCT FROM p_expected_run_id THEN
    RETURN v24.error_v1('stale_generation', jsonb_build_object('reason','run_incarnation'));
  END IF;
  response := v24.steer(binding.current_run_id,p_expected_generation,p_instruction,inner_key);
  inner_effect := v24.effect_id_for(p_principal,inner_key,'command_steer');
  PERFORM v24._session_write_receipt(p_principal,p_session_id,'steer',
    p_request_key,payload,inner_key,response,false);
  RETURN response;
END;
$$;

CREATE FUNCTION v24.session_import_binding(p_session_id uuid, p_run_id uuid,
  p_binding_generation bigint, p_last_command_id uuid, p_provenance jsonb)
RETURNS jsonb LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = pg_catalog, v24 AS $$
DECLARE
  principal uuid;
BEGIN
  principal := v24.principal_id(session_user);
  IF NOT pg_catalog.pg_has_role(session_user,'v24_admin','USAGE') THEN
    RETURN v24.error_v1('unauthorized');
  END IF;
  IF p_session_id IS NULL OR p_run_id IS NULL
     OR p_binding_generation IS NULL OR p_binding_generation < 1
     OR p_provenance IS NULL OR jsonb_typeof(p_provenance) IS DISTINCT FROM 'object' THEN
    RETURN v24.error_v1('invalid_args');
  END IF;
  IF p_last_command_id IS NOT NULL AND NOT EXISTS (
       SELECT 1 FROM v24.effects e WHERE e.effect_id=p_last_command_id) THEN
    RETURN v24.error_v1('invalid_args', jsonb_build_object('reason','last_command_missing'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM v24.runs r WHERE r.run_id=p_run_id)
     OR v24.run_owner(p_run_id) IS DISTINCT FROM principal THEN
    RETURN v24.error_v1('not_found_or_denied');
  END IF;
  IF EXISTS (SELECT 1 FROM v24.session_bindings b
              WHERE (b.principal_id=principal AND b.session_id=p_session_id)
                 OR b.current_run_id=p_run_id) THEN
    RETURN v24.error_v1('request_conflict', jsonb_build_object('reason','binding_exists'));
  END IF;
  INSERT INTO v24.session_bindings(
    principal_id,session_id,current_run_id,binding_generation,
    last_command_id,import_provenance)
  VALUES(principal,p_session_id,p_run_id,p_binding_generation,
    p_last_command_id,p_provenance);
  RETURN jsonb_build_object(
    'v',1,'disposition','imported','principal_id',principal,
    'session_id',p_session_id,'run_id',p_run_id,
    'binding_generation',p_binding_generation);
END;
$$;
