-- M1 -> M2 additive schema migration. Generated from exact source blocks;
-- v24/kernel/test_m2_migration.py compares those blocks byte-for-byte.


-- source: v24/sql/10_schema.sql / session_tables
CREATE TABLE v24.session_bindings (
  principal_id       uuid NOT NULL,
  session_id         uuid NOT NULL,
  current_run_id     uuid NOT NULL,
  binding_generation bigint NOT NULL,
  last_command_id    uuid,
  import_provenance  jsonb,
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_session_bindings PRIMARY KEY (principal_id, session_id),
  CONSTRAINT c_session_bindings_generation CHECK (binding_generation >= 1),
  CONSTRAINT c_session_bindings_provenance CHECK (import_provenance IS NULL OR jsonb_typeof(import_provenance) = 'object'),
  CONSTRAINT c_session_bindings_time CHECK (updated_at >= created_at)
);
CREATE INDEX i_session_bindings_run ON v24.session_bindings (current_run_id);

CREATE TABLE v24.session_commands (
  principal_id      uuid NOT NULL,
  request_key       text NOT NULL,
  session_id        uuid NOT NULL,
  op                text NOT NULL,
  canonical_bytes   bytea NOT NULL,
  request_digest    bytea NOT NULL,
  inner_request_key text NOT NULL,
  response          jsonb NOT NULL,
  created_at        timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_session_commands PRIMARY KEY (principal_id, request_key),
  CONSTRAINT c_session_commands_key CHECK (length(request_key) BETWEEN 1 AND 512),
  CONSTRAINT c_session_commands_op CHECK (op IN ('start','cancel','steer','respond')),
  CONSTRAINT c_session_commands_digest CHECK (length(request_digest) = 32),
  CONSTRAINT c_session_commands_inner_key CHECK (length(inner_request_key) BETWEEN 1 AND 512),
  CONSTRAINT c_session_commands_response CHECK (jsonb_typeof(response) = 'object')
);
CREATE INDEX i_session_commands_session ON v24.session_commands (principal_id, session_id, created_at);

ALTER TABLE v24.session_bindings
  ADD CONSTRAINT f_session_bindings_run FOREIGN KEY (current_run_id) REFERENCES v24.runs(run_id);

-- source: v24/sql/10_schema.sql / session_effect_fk
ALTER TABLE v24.session_bindings ADD CONSTRAINT f_session_bindings_last_command FOREIGN KEY (last_command_id) REFERENCES v24.effects(effect_id) DEFERRABLE INITIALLY DEFERRED;

-- source: v24/sql/20_triggers.sql / session_triggers
CREATE FUNCTION v24.raise_session_commands_append_only() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, v24 AS $$
BEGIN
  RAISE EXCEPTION 'session_commands append-only violation'
    USING ERRCODE = '23514', CONSTRAINT = 'c_session_commands_append_only';
END;
$$;
CREATE TRIGGER t_session_commands_no_mut BEFORE UPDATE OR DELETE OR TRUNCATE ON v24.session_commands
FOR EACH STATEMENT EXECUTE FUNCTION v24.raise_session_commands_append_only();

CREATE FUNCTION v24.guard_session_bindings_update() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, v24 AS $$
BEGIN
  IF NEW.principal_id IS DISTINCT FROM OLD.principal_id
     OR NEW.session_id IS DISTINCT FROM OLD.session_id
     OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
    RAISE EXCEPTION 'session binding identity immutable'
      USING ERRCODE = '23514', CONSTRAINT = 'c_session_bindings_identity_immutable';
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER t_session_bindings_guard BEFORE UPDATE ON v24.session_bindings
FOR EACH ROW EXECUTE FUNCTION v24.guard_session_bindings_update();

-- source: v24/sql/48_session.sql / complete file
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

-- source: v24/sql/49_recovery.sql / recovery_cursor
-- M2 keyset-cursor discovery overload.  The original (scope,limit) function
-- above is intentionally unchanged; PostgreSQL cannot replace its row type.
CREATE FUNCTION v24.recoverable_effects(p_scope uuid,
  p_after_created_at timestamptz, p_after_effect_id uuid,
  p_limit integer DEFAULT 16)
RETURNS TABLE(
  effect_id uuid,
  kind text,
  replay_policy text,
  attempt_no bigint,
  fence bigint,
  claim_owner text,
  lease_until timestamptz,
  created_at timestamptz,
  has_more boolean,
  next_cursor_created_at timestamptz,
  next_cursor_effect_id uuid
)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, v24
AS $$
  WITH bounded AS (
    SELECT greatest(least(coalesce(p_limit, 0), 16), 0) AS lim
  ), eligible AS (
    SELECT e.effect_id, e.kind, e.replay_policy, e.attempt_no, e.fence,
           e.claim_owner, e.lease_until, e.created_at
      FROM v24.effects e
      JOIN v24.scopes s ON s.scope_id = e.scope_id
     WHERE e.scope_id = p_scope
       AND e.status = 'claimed'
       AND e.lease_until <= now()
       AND e.kind IN ('host_prepare','host_release','inspect_resource',
                      'model_call','tool_call')
       AND e.replay_policy <> 'manual'
       AND (s.owner_principal = v24.principal_id(session_user)
            OR pg_catalog.pg_has_role(session_user, 'v24_admin', 'USAGE'))
       AND (CASE
              WHEN p_after_created_at IS NULL AND p_after_effect_id IS NULL THEN true
              WHEN p_after_created_at IS NOT NULL AND p_after_effect_id IS NOT NULL
                THEN (e.created_at, e.effect_id) > (p_after_created_at, p_after_effect_id)
              ELSE false
            END)
     ORDER BY e.created_at, e.effect_id
     LIMIT (SELECT lim FROM bounded) + 1
  ), numbered AS (
    SELECT eligible.*, bounded.lim,
           row_number() OVER (ORDER BY eligible.created_at, eligible.effect_id) AS rn,
           count(*) OVER () AS total
      FROM eligible CROSS JOIN bounded
  ), cursorized AS (
    SELECT numbered.*,
           max(CASE WHEN rn = lim THEN created_at END) OVER () AS cursor_created_at,
           max(CASE WHEN rn = lim THEN effect_id::text END) OVER ()::uuid AS cursor_effect_id
      FROM numbered
  )
  SELECT c.effect_id, c.kind, c.replay_policy, c.attempt_no, c.fence,
         c.claim_owner, c.lease_until, c.created_at,
         (c.total > c.lim) AS has_more,
         CASE WHEN c.total > c.lim THEN c.cursor_created_at END AS next_cursor_created_at,
         CASE WHEN c.total > c.lim THEN c.cursor_effect_id END AS next_cursor_effect_id
    FROM cursorized c
   WHERE c.lim > 0 AND c.rn <= c.lim
   ORDER BY c.created_at, c.effect_id
$$;

-- source: v24/sql/50_permissions.sql / session_grants
GRANT EXECUTE ON FUNCTION v24.recoverable_effects(uuid, timestamptz, uuid, integer)
  TO v24_admin, v24_service, v24_operator;
GRANT EXECUTE ON FUNCTION v24.resolve_session(uuid, uuid)
  TO v24_admin, v24_operator;
GRANT EXECUTE ON FUNCTION v24.session_start(uuid, uuid, uuid, uuid, jsonb, jsonb, text)
  TO v24_admin, v24_operator;
GRANT EXECUTE ON FUNCTION v24.session_cancel(uuid, uuid, uuid, bigint, text)
  TO v24_admin, v24_operator;
GRANT EXECUTE ON FUNCTION v24.session_respond(uuid, uuid, uuid, jsonb, uuid, bigint, text)
  TO v24_admin, v24_operator;
GRANT EXECUTE ON FUNCTION v24.session_steer(uuid, uuid, text, jsonb, jsonb, uuid, bigint, text)
  TO v24_admin, v24_operator;
GRANT EXECUTE ON FUNCTION v24.session_import_binding(uuid, uuid, bigint, uuid, jsonb)
  TO v24_admin;
