-- v29-migration-step: 0009_runtime_agent_run
-- V29 G4 Agent Run.
--
-- Reuse decision (docs/designs/v29-g4-agent-run-deep-plan-2026-12-20.md):
--   * outer session wrappers: adapted from v24/sql/48_session.sql;
--   * poll / wait read shape: adapted from v24/sql/47_verbs.sql;
--   * run / model / tool loop: the already-ported V29 G2 writer is used;
--   * public cursor / session-id / typed shapes: adapted from V27 session API;
--   * terminal barrier: adapted from V27 terminal_barrier.py, made durable in
--     the existing v29_cordis.successor_readiness table.
--
-- This step adds no new v29_cordis table and no second receipt store.  It adds
-- V24-compatible additive columns to v29_cordis.runs and G4 functions.

ALTER TABLE v29_cordis.runs
  ADD COLUMN input jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE v29_cordis.runs
  ADD COLUMN epoch_no bigint NOT NULL DEFAULT 1;
ALTER TABLE v29_cordis.runs
  ADD COLUMN registration_generation bigint NOT NULL DEFAULT 1;
ALTER TABLE v29_cordis.runs
  ADD COLUMN revision bigint NOT NULL DEFAULT 1;
ALTER TABLE v29_cordis.runs
  ADD COLUMN interaction jsonb;
ALTER TABLE v29_cordis.runs
  ADD COLUMN pending_steer jsonb;

ALTER TABLE v29_cordis.runs
  ADD CONSTRAINT runs_g4_input_object CHECK (jsonb_typeof(input) = 'object');
ALTER TABLE v29_cordis.runs
  ADD CONSTRAINT runs_g4_epoch_positive CHECK (epoch_no >= 1);
ALTER TABLE v29_cordis.runs
  ADD CONSTRAINT runs_g4_registration_positive CHECK (registration_generation >= 1);
ALTER TABLE v29_cordis.runs
  ADD CONSTRAINT runs_g4_revision_positive CHECK (revision >= 1);
ALTER TABLE v29_cordis.runs
  ADD CONSTRAINT runs_g4_interaction_object CHECK (interaction IS NULL OR jsonb_typeof(interaction) = 'object');
ALTER TABLE v29_cordis.runs
  ADD CONSTRAINT runs_g4_pending_steer_object CHECK (pending_steer IS NULL OR jsonb_typeof(pending_steer) = 'object');
ALTER TABLE v29_cordis.runs
  ADD CONSTRAINT runs_g4_waiting CHECK ((status = 'waiting_interaction') = (interaction IS NOT NULL));

-- V24-compatible monotonic revision plus terminal-result immutability.  The
-- existing G2 runs_immutable trigger remains in force; this trigger only adds
-- G4 fields and the terminal-digest freeze.
CREATE FUNCTION v29_cordis.g4_guard_run_runtime() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
#variable_conflict use_variable
BEGIN
  IF NEW.revision = OLD.revision THEN
    NEW.revision := OLD.revision + 1;
  END IF;
  IF OLD.ended_at IS NOT NULL THEN
    IF NEW.status IS DISTINCT FROM OLD.status
       OR NEW.result IS DISTINCT FROM OLD.result
       OR (OLD.terminal_digest IS NOT NULL AND NEW.terminal_digest IS DISTINCT FROM OLD.terminal_digest) THEN
      RAISE EXCEPTION 'terminal run result is immutable' USING ERRCODE = '55000';
    END IF;
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER runs_g4_runtime BEFORE UPDATE ON v29_cordis.runs
  FOR EACH ROW EXECUTE FUNCTION v29_cordis.g4_guard_run_runtime();

-- ==== G4 shared helpers ====

CREATE FUNCTION v29_cordis.g4_session_error(p_code text, p_retryable boolean, p_detail jsonb DEFAULT NULL)
RETURNS jsonb LANGUAGE plpgsql IMMUTABLE SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
#variable_conflict use_variable
DECLARE r jsonb;
BEGIN
  IF p_code IS NULL OR p_code <> ALL (ARRAY['invalid_args','request_conflict','policy_mismatch',
      'approval_invalid','invalid_state','not_found_or_denied','permission_denied',
      'stale_generation','already_terminal','session_exists','interaction_pending',
      'redirected','cursor_stale','cursor_expired','teardown_pending','teardown_uncertain',
      'blocked_unknown','config_unknown','provider_unavailable','unknown']) THEN
    RAISE EXCEPTION 'unknown session error code' USING ERRCODE = '22023';
  END IF;
  r := jsonb_build_object('code', p_code, 'retryable', p_retryable);
  IF p_detail IS NOT NULL THEN
    r := r || jsonb_build_object('detail', p_detail);
  END IF;
  RETURN r;
END $$;

CREATE FUNCTION v29_cordis.g4_session_envelope(
  p_ok boolean, p_disposition text, p_session_id uuid, p_run_id uuid,
  p_binding_generation bigint, p_snapshot jsonb, p_cursor jsonb,
  p_events jsonb, p_wake jsonb, p_delivery text, p_error jsonb,
  p_control jsonb, p_debt jsonb)
RETURNS jsonb LANGUAGE plpgsql IMMUTABLE SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
#variable_conflict use_variable
DECLARE r jsonb;
BEGIN
  r := jsonb_build_object('v', 1, 'ok', p_ok, 'disposition', p_disposition,
                          'error', coalesce(p_error, 'null'::jsonb));
  IF p_session_id IS NOT NULL THEN
    r := r || jsonb_build_object('session_id', to_jsonb(p_session_id));
  END IF;
  IF p_run_id IS NOT NULL THEN
    r := r || jsonb_build_object('run_id', to_jsonb(p_run_id));
  END IF;
  IF p_binding_generation IS NOT NULL THEN
    r := r || jsonb_build_object('binding_generation', p_binding_generation);
  END IF;
  IF p_snapshot IS NOT NULL THEN
    r := r || jsonb_build_object('snapshot', p_snapshot);
  END IF;
  IF p_cursor IS NOT NULL THEN
    r := r || jsonb_build_object('cursor', p_cursor);
  END IF;
  IF p_events IS NOT NULL THEN
    r := r || jsonb_build_object('events', p_events);
  END IF;
  IF p_wake IS NOT NULL THEN
    r := r || jsonb_build_object('wake', p_wake);
  END IF;
  IF p_delivery IS NOT NULL THEN
    r := r || jsonb_build_object('delivery', p_delivery);
  END IF;
  IF p_control IS NOT NULL THEN
    r := r || jsonb_build_object('control', p_control);
  END IF;
  IF p_debt IS NOT NULL THEN
    r := r || jsonb_build_object('debt', p_debt);
  END IF;
  RETURN r;
END $$;

CREATE FUNCTION v29_cordis.g4_parse_session_request(p_request bytea, p_method text)
RETURNS jsonb LANGUAGE plpgsql IMMUTABLE SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
#variable_conflict use_variable
DECLARE req jsonb;
BEGIN
  IF p_request IS NULL OR octet_length(p_request) = 0 OR octet_length(p_request) > 1048576 THEN
    RETURN jsonb_build_object('error', v29_cordis.g4_session_error('invalid_args', false));
  END IF;
  BEGIN
    req := convert_from(p_request, 'UTF8')::jsonb;
  EXCEPTION WHEN others THEN
    RETURN jsonb_build_object('error', v29_cordis.g4_session_error('invalid_args', false));
  END;
  IF jsonb_typeof(req) <> 'object'
     OR convert_to(v29_cordis.canonical_json(req), 'UTF8') <> p_request
     OR NOT v29_cordis.exact_keys(req, ARRAY['v', 'method', 'payload'])
     OR req->'v' <> '1'::jsonb
     OR req->>'method' IS DISTINCT FROM p_method
     OR jsonb_typeof(req->'payload') <> 'object' THEN
    RETURN jsonb_build_object('error', v29_cordis.g4_session_error('invalid_args', false));
  END IF;
  RETURN jsonb_build_object('payload', req->'payload');
END $$;

CREATE FUNCTION v29_cordis.g4_session_replay(
  p_principal text, p_request_key text, p_method text, p_request_canonical bytea)
RETURNS jsonb LANGUAGE plpgsql VOLATILE SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
#variable_conflict use_variable
DECLARE r v29_cordis.requests%ROWTYPE;
BEGIN
  SELECT * INTO r FROM v29_cordis.requests rt
   WHERE rt.principal = p_principal AND rt.request_key = p_request_key FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('state', 'new');
  END IF;
  IF r.verb = p_method AND r.request_canonical_bytes = p_request_canonical
     AND r.response_envelope IS NOT NULL THEN
    RETURN jsonb_build_object('state', 'replay',
      'response', r.response_envelope || jsonb_build_object('disposition', 'replay'));
  END IF;
  RETURN jsonb_build_object('state', 'conflict');
END $$;

CREATE FUNCTION v29_cordis.g4_write_session_request(
  p_principal text, p_request_key text, p_method text, p_request_canonical bytea,
  p_response jsonb)
RETURNS void LANGUAGE plpgsql VOLATILE SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
#variable_conflict use_variable
BEGIN
  INSERT INTO v29_cordis.requests(
    principal, request_key, verb, request_canonical_bytes, request_digest,
    effect_id, response_envelope)
  VALUES (p_principal, p_request_key, p_method, p_request_canonical,
    encode(sha256(p_request_canonical), 'hex'), NULL, p_response);
END $$;

CREATE FUNCTION v29_cordis.g4_session_snapshot(
  p_status text, p_scope_id uuid, p_driving_generation bigint, p_interaction jsonb)
RETURNS jsonb LANGUAGE plpgsql IMMUTABLE SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
#variable_conflict use_variable
DECLARE s jsonb; wid text;
BEGIN
  wid := CASE WHEN p_interaction IS NULL THEN NULL ELSE p_interaction->>'interaction_id' END;
  s := jsonb_build_object('status', p_status, 'scope_id', to_jsonb(p_scope_id),
    'driving_generation', p_driving_generation,
    'waiting_interaction_id', CASE WHEN wid IS NULL THEN 'null'::jsonb ELSE to_jsonb(wid) END);
  s := s || jsonb_build_object('digest', encode(sha256(
    convert_to('v29.snapshot.v1', 'UTF8') || '\x00'::bytea
    || convert_to(v29_cordis.canonical_json(s), 'UTF8')), 'hex'));
  RETURN s;
END $$;

CREATE FUNCTION v29_cordis.g4_session_cursor(
  p_session_id uuid, p_run_id uuid, p_binding_generation bigint,
  p_registration_generation bigint, p_epoch_no bigint,
  p_after_event_seq bigint, p_after_revision bigint, p_incarnation_id text)
RETURNS jsonb LANGUAGE plpgsql IMMUTABLE SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
#variable_conflict use_variable
BEGIN
  RETURN jsonb_build_object('v', 1, 'session_id', to_jsonb(p_session_id),
    'run_id', to_jsonb(p_run_id), 'binding_generation', p_binding_generation,
    'registration_generation', p_registration_generation, 'epoch_no', p_epoch_no,
    'after_event_seq', p_after_event_seq, 'after_revision', p_after_revision,
    'incarnation_id', p_incarnation_id);
END $$;

CREATE FUNCTION v29_cordis.g4_session_control(p_status text, p_cancel_intent jsonb)
RETURNS jsonb LANGUAGE plpgsql IMMUTABLE SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
#variable_conflict use_variable
BEGIN
  RETURN jsonb_build_object(
    'cancel_requested', p_cancel_intent IS NOT NULL,
    'cancel_accepted', p_cancel_intent IS NOT NULL,
    'provider_interrupted', false,
    'run_terminal', p_status IN ('terminal_success','terminal_failure',
      'terminal_cancelled','terminal_blocked'));
END $$;

CREATE FUNCTION v29_cordis.g4_session_debt(p_run uuid)
RETURNS jsonb LANGUAGE sql STABLE SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
  SELECT jsonb_build_object(
    'open_debt_ids', coalesce(jsonb_agg(d.debt_id::text ORDER BY d.debt_id::text)
      FILTER (WHERE d.state IN ('open','reconciling','accepted_unknown')), '[]'::jsonb),
    'summary', jsonb_build_object(
      'delivery', count(*) FILTER (WHERE d.kind='delivery' AND d.state IN ('open','reconciling','accepted_unknown')),
      'dispatch', count(*) FILTER (WHERE d.kind='dispatch' AND d.state IN ('open','reconciling','accepted_unknown')),
      'inverse', count(*) FILTER (WHERE d.kind='inverse' AND d.state IN ('open','reconciling','accepted_unknown')),
      'compensation', count(*) FILTER (WHERE d.kind='compensation' AND d.state IN ('open','reconciling','accepted_unknown')),
      'execution', count(*) FILTER (WHERE d.kind='execution' AND d.state IN ('open','reconciling','accepted_unknown')),
      'cleanup', count(*) FILTER (WHERE d.kind='cleanup' AND d.state IN ('open','reconciling','accepted_unknown')),
      'settlement', count(*) FILTER (WHERE d.kind='settlement' AND d.state IN ('open','reconciling','accepted_unknown'))))
  FROM v29_cordis.debts d WHERE d.run_id = p_run
$$;

-- ==== G4 run creation helpers (V24 session wrapper adaptation) ====

CREATE FUNCTION v29_cordis.g4_model_effect_id(p_run uuid, p_ordinal bigint)
RETURNS uuid LANGUAGE sql IMMUTABLE STRICT SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
  SELECT md5('v29.session.model.v1/' || p_run::text || '/model_call/' || p_ordinal::text)::uuid
$$;

CREATE FUNCTION v29_cordis.g4_insert_model_effect(p_run uuid, p_effect_id uuid)
RETURNS jsonb LANGUAGE plpgsql VOLATILE SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
#variable_conflict use_variable
DECLARE b jsonb; input jsonb; r v29_cordis.runs%ROWTYPE;
BEGIN
  SELECT * INTO r FROM v29_cordis.runs WHERE run_id = p_run;
  IF NOT FOUND THEN RETURN jsonb_build_object('error_code', 'not_found_or_denied', 'retryable', false); END IF;
  b := v29_cordis.run_successor_binding(p_run, NULL, 'model_call');
  IF b ? 'error' THEN
    RETURN jsonb_build_object('error_code', 'config_unknown', 'retryable', true);
  END IF;
  input := jsonb_build_object('v', 1, 'run_id', to_jsonb(p_run),
    'pin_id', b->'pin_id', 'key', b->>'key', 'digests', v29_cordis.run_digests(p_run),
    'contract', b->'contract');
  INSERT INTO v29_cordis.effects(effect_id, run_id, fiber_id, episode_id, kind,
    status, input, input_digest, request_actor)
  VALUES (p_effect_id, p_run, r.owner_fiber_id, r.owner_episode_id, 'model_call',
    'ready', input,
    encode(sha256(convert_to(v29_cordis.canonical_json(input), 'UTF8')), 'hex'), session_user);
  RETURN jsonb_build_object('ok', true, 'effect_id', to_jsonb(p_effect_id));
END $$;

CREATE FUNCTION v29_cordis.g4_run_create(
  p_principal uuid, p_request_key text, p_owner_fiber uuid,
  p_input jsonb, p_budget jsonb, p_cause text)
RETURNS jsonb LANGUAGE plpgsql VOLATILE SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
#variable_conflict use_variable
DECLARE f v29_cordis.fibers%ROWTYPE; ep v29_cordis.episodes%ROWTYPE;
  live jsonb; bindings jsonb; eid uuid; run_id uuid; steps int; state jsonb;
  b jsonb; c v29_cordis.contributions%ROWTYPE; pe v29_cordis.episodes%ROWTYPE;
  model_effect uuid; result jsonb;
BEGIN
  IF p_input IS NULL OR jsonb_typeof(p_input) <> 'object'
     OR p_budget IS NULL OR NOT v29_cordis.exact_keys(p_budget, ARRAY['steps'])
     OR NOT v29_cordis.json_int(p_budget->'steps', 1, 64) THEN
    RETURN jsonb_build_object('error_code', 'invalid_args', 'retryable', false);
  END IF;
  steps := (p_budget->>'steps')::int;
  SELECT * INTO f FROM v29_cordis.fibers fb
   WHERE fb.fiber_id = p_owner_fiber AND fb.disposed_at IS NULL AND fb.want_on
     AND fb.current_episode_id IS NOT NULL AND fb.retire_started_at IS NULL
     AND fb.dispose_requested_at IS NULL;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('error_code', 'config_unknown', 'retryable', true);
  END IF;
  SELECT * INTO ep FROM v29_cordis.episodes e
   WHERE e.episode_id = f.current_episode_id AND e.fiber_id = f.fiber_id
     AND e.closed_at IS NULL AND e.state = 'active';
  IF NOT FOUND THEN
    RETURN jsonb_build_object('error_code', 'config_unknown', 'retryable', true);
  END IF;
  live := v29_cordis.fiber_live_state(f.fiber_id, ep.episode_id);
  IF NOT coalesce((live->>'live')::boolean, false) THEN
    RETURN jsonb_build_object('error_code', 'config_unknown', 'retryable', true);
  END IF;
  bindings := v29_cordis.run_bindings(ep.episode_id);
  IF NOT v29_cordis.run_bindings_valid(bindings) THEN
    RETURN jsonb_build_object('error_code', 'config_unknown', 'retryable', true);
  END IF;
  eid := v29_cordis.effect_id_for(p_principal, p_request_key, 'session_' || p_cause);
  run_id := v29_cordis.run_id_for(eid);
  model_effect := v29_cordis.g4_model_effect_id(run_id, 0);
  state := jsonb_build_object('v', 1, 'origin', to_jsonb(model_effect), 'step', 0,
    'phase', 'model', 'batch', '[]'::jsonb, 'final', false);
  INSERT INTO v29_cordis.runs(run_id, owner_fiber_id, owner_episode_id, scope_id,
    status, driving_generation, state, remaining_steps, input,
    epoch_no, registration_generation, revision)
  VALUES (run_id, f.fiber_id, ep.episode_id, f.scope_id, 'running', 1, state, steps,
    p_input, 1, 1, 1);
  FOR b IN SELECT value FROM jsonb_array_elements(bindings) LOOP
    SELECT ct.* INTO c FROM v29_cordis.contributions ct
     WHERE ct.contribution_id = (b->>'contribution_id')::uuid AND ct.released_at IS NULL;
    SELECT ce.* INTO pe FROM v29_cordis.episodes ce WHERE ce.episode_id = c.episode_id;
    IF c.contribution_id IS NULL OR pe.episode_id IS NULL
       OR pe.epoch <> (b->>'provider_epoch')::int THEN
      RAISE EXCEPTION 'run binding provider freeze source' USING ERRCODE = '23514';
    END IF;
    INSERT INTO v29_cordis.pins(pin_id, consumer_run_id, key, contribution_id,
      provider_fiber_id, provider_episode_id, provider_epoch, contract_digest, frozen_descriptor)
    VALUES (v29_cordis.run_pin_id_for(run_id, b->>'key'), run_id, b->>'key',
      c.contribution_id, c.fiber_id, c.episode_id, pe.epoch, c.contract_digest, c.descriptor);
  END LOOP;
  result := v29_cordis.g4_insert_model_effect(run_id, model_effect);
  IF result->>'error_code' IS NOT NULL THEN
    RAISE EXCEPTION 'run model effect insert failed: %', result->>'error_code' USING ERRCODE = '23514';
  END IF;
  RETURN jsonb_build_object('ok', true, 'run_id', to_jsonb(run_id),
    'model_effect_id', to_jsonb(model_effect), 'scope_id', to_jsonb(f.scope_id),
    'owner_fiber_id', to_jsonb(f.fiber_id), 'owner_episode_id', to_jsonb(ep.episode_id));
END $$;

-- ==== G4 session read path (V24 47_verbs poll/wait adaptation + V27 cursor) ====

CREATE FUNCTION v29_cordis.g4_session_read(p_payload jsonb, p_wait boolean)
RETURNS jsonb LANGUAGE plpgsql VOLATILE SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
#variable_conflict use_variable
DECLARE principal text := session_user; sid uuid; inc text; cursor_in jsonb;
  c_session uuid; c_run uuid; c_binding bigint; c_reg bigint; c_epoch bigint;
  c_after bigint; c_after_rev bigint; c_inc text; timeout_ms int;
  rec record; snap jsonb; events jsonb; watermark bigint; last_seq bigint;
  after_used bigint; next_seq bigint; cursor_out jsonb; wake jsonb; control jsonb;
  debt jsonb; error_json jsonb; stale_code text; reason text; events_len int;
BEGIN
  IF p_payload IS NULL OR jsonb_typeof(p_payload) <> 'object'
     OR NOT v29_cordis.json_uuid(p_payload->'session_id')
     OR NOT v29_cordis.json_text(p_payload->'incarnation_id') THEN
    RETURN v29_cordis.g4_session_envelope(false, 'invalid', NULL, NULL, NULL,
      NULL, NULL, NULL, NULL, NULL, v29_cordis.g4_session_error('invalid_args', false), NULL, NULL);
  END IF;
  sid := (p_payload->>'session_id')::uuid;
  inc := p_payload->>'incarnation_id';
  IF p_wait THEN
    IF NOT v29_cordis.exact_keys(p_payload, ARRAY['session_id','incarnation_id','cursor','timeout_ms'])
       OR NOT v29_cordis.json_int(p_payload->'timeout_ms', 0, 300000)
       OR jsonb_typeof(p_payload->'cursor') <> 'object' THEN
      RETURN v29_cordis.g4_session_envelope(false, 'invalid', sid, NULL, NULL,
        NULL, NULL, NULL, NULL, NULL, v29_cordis.g4_session_error('invalid_args', false), NULL, NULL);
    END IF;
    timeout_ms := (p_payload->>'timeout_ms')::int;
    cursor_in := p_payload->'cursor';
  ELSE
    IF NOT (v29_cordis.exact_keys(p_payload, ARRAY['session_id','incarnation_id'])
         OR v29_cordis.exact_keys(p_payload, ARRAY['session_id','incarnation_id','cursor'])) THEN
      RETURN v29_cordis.g4_session_envelope(false, 'invalid', sid, NULL, NULL,
        NULL, NULL, NULL, NULL, NULL, v29_cordis.g4_session_error('invalid_args', false), NULL, NULL);
    END IF;
    cursor_in := p_payload->'cursor';
  END IF;
  IF cursor_in IS NOT NULL THEN
    IF NOT v29_cordis.exact_keys(cursor_in, ARRAY['v','session_id','run_id','binding_generation',
        'registration_generation','epoch_no','after_event_seq','after_revision','incarnation_id'])
       OR cursor_in->'v' <> '1'::jsonb
       OR NOT v29_cordis.json_uuid(cursor_in->'session_id')
       OR NOT v29_cordis.json_uuid(cursor_in->'run_id')
       OR NOT v29_cordis.json_int(cursor_in->'binding_generation', 1, 9223372036854775807)
       OR NOT v29_cordis.json_int(cursor_in->'registration_generation', 1, 9223372036854775807)
       OR NOT v29_cordis.json_int(cursor_in->'epoch_no', 0, 9223372036854775807)
       OR NOT v29_cordis.json_int(cursor_in->'after_event_seq', 0, 9223372036854775807)
       OR NOT v29_cordis.json_int(cursor_in->'after_revision', 0, 9223372036854775807)
       OR NOT v29_cordis.json_text(cursor_in->'incarnation_id') THEN
      RETURN v29_cordis.g4_session_envelope(false, 'invalid', sid, NULL, NULL,
        NULL, NULL, NULL, NULL, v29_cordis.g4_session_error('invalid_args', false), NULL, NULL);
    END IF;
    c_session := (cursor_in->>'session_id')::uuid;
    c_run := (cursor_in->>'run_id')::uuid;
    c_binding := (cursor_in->>'binding_generation')::bigint;
    c_reg := (cursor_in->>'registration_generation')::bigint;
    c_epoch := (cursor_in->>'epoch_no')::bigint;
    c_after := (cursor_in->>'after_event_seq')::bigint;
    c_after_rev := (cursor_in->>'after_revision')::bigint;
    c_inc := cursor_in->>'incarnation_id';
  END IF;
  -- One statement reads the binding/run, event page, and event watermark from
  -- the same authoritative snapshot.  The page starts at the presented offset
  -- only when every cursor identity component matches.
  SELECT b.principal, b.session_id, b.current_run_id, b.binding_generation,
         r.status, r.scope_id, r.driving_generation, r.registration_generation,
         r.epoch_no, r.revision, r.interaction, r.cancel_intent, r.ended_at,
         coalesce(ev.events, '[]'::jsonb) AS events, ev.last_seq, wm.watermark
    INTO rec
    FROM v29_cordis.session_bindings b
    JOIN v29_cordis.runs r ON r.run_id = b.current_run_id
    CROSS JOIN LATERAL (SELECT next_global_seq - 1 AS watermark
      FROM v29_cordis.event_allocator WHERE singleton) wm
    LEFT JOIN LATERAL (
      SELECT coalesce(jsonb_agg(jsonb_build_object(
               'global_seq', x.global_seq, 'entity_type', x.entity_type,
               'entity_id', x.entity_id, 'seq', x.entity_seq,
               'kind', x.event_kind, 'payload_digest', x.payload_digest)
             ORDER BY x.global_seq), '[]'::jsonb) AS events,
             max(x.global_seq) AS last_seq
        FROM (
          SELECT e.* FROM v29_cordis.events e
           WHERE e.entity_type = 'run' AND e.entity_id = b.current_run_id
             AND e.global_seq > CASE WHEN cursor_in IS NOT NULL
               AND c_session = b.session_id AND c_run = b.current_run_id
               AND c_binding = b.binding_generation
               AND c_reg = r.registration_generation
               AND c_epoch = r.epoch_no
               AND c_inc = inc
               THEN c_after ELSE 0 END
           ORDER BY e.global_seq LIMIT 64
        ) x
    ) ev ON true
    WHERE b.principal = principal AND b.session_id = sid;
  IF NOT FOUND THEN
    RETURN v29_cordis.g4_session_envelope(false, 'invalid', sid, NULL, NULL,
      NULL, NULL, NULL, NULL, NULL, v29_cordis.g4_session_error('not_found_or_denied', false), NULL, NULL);
  END IF;
  snap := v29_cordis.g4_session_snapshot(rec.status, rec.scope_id,
    rec.driving_generation, rec.interaction);
  events := coalesce(rec.events, '[]'::jsonb);
  events_len := jsonb_array_length(events);
  stale_code := NULL;
  IF cursor_in IS NOT NULL THEN
    IF c_session IS DISTINCT FROM rec.session_id OR c_run IS DISTINCT FROM rec.current_run_id
       OR c_binding IS DISTINCT FROM rec.binding_generation THEN
      stale_code := 'redirected';
    ELSIF c_reg IS DISTINCT FROM rec.registration_generation
       OR c_epoch IS DISTINCT FROM rec.epoch_no
       OR c_inc IS DISTINCT FROM inc THEN
      stale_code := 'cursor_stale';
    END IF;
  END IF;
  -- When a cursor is stale, the returned cursor starts the new authoritative
  -- window at zero; no cross-run event window is assembled.
  after_used := CASE WHEN stale_code IS NULL AND cursor_in IS NOT NULL THEN c_after ELSE 0 END;
  IF stale_code IS NULL THEN
    IF events_len > 0 THEN
      next_seq := rec.last_seq;
    ELSE
      next_seq := greatest(after_used, rec.watermark);
    END IF;
    cursor_out := v29_cordis.g4_session_cursor(rec.session_id, rec.current_run_id,
      rec.binding_generation, rec.registration_generation, rec.epoch_no,
      next_seq, rec.revision, inc);
  ELSE
    IF events_len > 0 THEN
      next_seq := rec.last_seq;
    ELSE
      next_seq := rec.watermark;
    END IF;
    cursor_out := v29_cordis.g4_session_cursor(rec.session_id, rec.current_run_id,
      rec.binding_generation, rec.registration_generation, rec.epoch_no,
      0, rec.revision, inc);
  END IF;
  IF stale_code IS NOT NULL THEN
    error_json := v29_cordis.g4_session_error(stale_code, true);
    RETURN v29_cordis.g4_session_envelope(false, 'stale', rec.session_id, rec.current_run_id,
      rec.binding_generation, snap, cursor_out, NULL, NULL, NULL, error_json, NULL, NULL);
  END IF;
  IF p_wait THEN
    reason := CASE
      WHEN rec.status IN ('terminal_success','terminal_failure','terminal_cancelled','terminal_blocked') THEN 'terminal'
      WHEN rec.status = 'waiting_interaction' OR rec.interaction IS NOT NULL THEN 'interaction'
      WHEN cursor_in IS NOT NULL AND c_epoch IS DISTINCT FROM rec.epoch_no THEN 'epoch'
      WHEN events_len > 0 THEN 'event'
      ELSE 'none' END;
    wake := jsonb_build_object('ready', reason <> 'none', 'reason', reason);
  ELSE
    wake := NULL;
  END IF;
  control := CASE WHEN rec.status IN ('terminal_success','terminal_failure','terminal_cancelled',
      'terminal_blocked','blocked_unknown','compensating') OR rec.cancel_intent IS NOT NULL
      THEN v29_cordis.g4_session_control(rec.status, rec.cancel_intent) ELSE NULL END;
  debt := CASE WHEN rec.status IN ('terminal_success','terminal_failure','terminal_cancelled',
      'terminal_blocked','blocked_unknown','compensating')
      THEN v29_cordis.g4_session_debt(rec.current_run_id) ELSE NULL END;
  RETURN v29_cordis.g4_session_envelope(true, 'committed', rec.session_id,
    rec.current_run_id, rec.binding_generation, snap, cursor_out, events, wake,
    NULL, NULL, control, debt);
END $$;

-- ==== G4 public six verbs (the first four replace the G1 fail-closed stubs) ====

CREATE OR REPLACE FUNCTION v29_cordis.session_start(request_canonical bytea)
RETURNS bytea LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = v29_cordis, pg_catalog AS $$
#variable_conflict use_variable
DECLARE parsed jsonb; payload jsonb; principal text := session_user;
  req_key text; sid uuid; client_key text; input jsonb; budget jsonb;
  owner uuid; replay jsonb; run_info jsonb; snap jsonb; response jsonb; steps int;
  err jsonb;
BEGIN
  parsed := v29_cordis.g4_parse_session_request(request_canonical, 'start');
  IF parsed ? 'error' THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'invalid', NULL, NULL,
      NULL, NULL, NULL, NULL, NULL, NULL, parsed->'error', NULL, NULL));
  END IF;
  payload := parsed->'payload';
  IF NOT v29_cordis.exact_keys(payload, ARRAY['request_key','session_id','client_session_key',
      'input','budget','catalog'])
     OR NOT v29_cordis.json_text(payload->'request_key')
     OR NOT v29_cordis.json_uuid(payload->'session_id')
     OR NOT v29_cordis.json_text(payload->'client_session_key')
     OR jsonb_typeof(payload->'input') <> 'object'
     OR jsonb_typeof(payload->'budget') <> 'object'
     OR NOT v29_cordis.exact_keys(payload->'budget', ARRAY['steps'])
     OR NOT v29_cordis.json_int(payload->'budget'->'steps', 1, 64)
     OR jsonb_typeof(payload->'catalog') <> 'object'
     OR NOT v29_cordis.exact_keys(payload->'catalog', ARRAY['owner_fiber_id'])
     OR NOT v29_cordis.json_uuid(payload->'catalog'->'owner_fiber_id') THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'invalid', NULL, NULL,
      NULL, NULL, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('invalid_args', false), NULL, NULL));
  END IF;
  req_key := payload->>'request_key';
  sid := (payload->>'session_id')::uuid;
  client_key := payload->>'client_session_key';
  input := payload->'input';
  budget := payload->'budget';
  owner := (payload->'catalog'->>'owner_fiber_id')::uuid;
  steps := (budget->>'steps')::int;
  IF length(req_key) NOT BETWEEN 1 AND 512 OR length(client_key) NOT BETWEEN 1 AND 512 THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'invalid', sid, NULL,
      NULL, NULL, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('invalid_args', false), NULL, NULL));
  END IF;
  -- V24 session lock order: session/principal lock, then the global writer lock.
  PERFORM pg_catalog.pg_advisory_xact_lock(hashtextextended(
    'v29-session:' || principal || ':' || sid::text, 24));
  PERFORM pg_catalog.pg_advisory_xact_lock(24, 1);
  replay := v29_cordis.g4_session_replay(principal, req_key, 'start', request_canonical);
  IF replay->>'state' = 'replay' THEN
    RETURN v29_cordis.respond(replay->'response');
  ELSIF replay->>'state' = 'conflict' THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'conflict', sid, NULL,
      NULL, NULL, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('request_conflict', false), NULL, NULL));
  END IF;
  IF EXISTS (SELECT 1 FROM v29_cordis.session_bindings b
      WHERE b.session_id = sid
         OR (b.principal = principal AND b.client_session_key = client_key)) THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'conflict', sid, NULL,
      NULL, NULL, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('session_exists', false), NULL, NULL));
  END IF;
  run_info := v29_cordis.g4_run_create(v29_cordis.principal_id(session_user),
    req_key, owner, input, budget, 'start');
  IF NOT coalesce((run_info->>'ok')::boolean, false) THEN
    err := v29_cordis.g4_session_error(coalesce(run_info->>'error_code', 'config_unknown'),
      coalesce((run_info->>'retryable')::boolean, true));
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false,
      CASE WHEN err->>'code' = 'invalid_args' THEN 'invalid' ELSE 'stale' END,
      sid, NULL, NULL, NULL, NULL, NULL, NULL, NULL, err, NULL, NULL));
  END IF;
  sid := (payload->>'session_id')::uuid;
  snap := v29_cordis.g4_session_snapshot('running', (run_info->>'scope_id')::uuid, 1, NULL);
  response := v29_cordis.g4_session_envelope(true, 'committed', sid,
    (run_info->>'run_id')::uuid, 1, snap, NULL, NULL, NULL, 'accepted', NULL, NULL, NULL);
  -- Receipt and binding are in the same authority transaction as the run.
  PERFORM v29_cordis.g4_write_session_request(principal, req_key, 'start',
    request_canonical, response);
  INSERT INTO v29_cordis.session_bindings(principal, session_id, client_session_key,
    current_run_id, current_run_request_key, binding_generation)
  VALUES (principal, sid, client_key, (run_info->>'run_id')::uuid, req_key, 1);
  RETURN v29_cordis.respond(response);
END $$;

CREATE OR REPLACE FUNCTION v29_cordis.session_poll(request_canonical bytea)
RETURNS bytea LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = v29_cordis, pg_catalog AS $$
#variable_conflict use_variable
DECLARE parsed jsonb; response jsonb;
BEGIN
  parsed := v29_cordis.g4_parse_session_request(request_canonical, 'poll');
  IF parsed ? 'error' THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'invalid', NULL, NULL,
      NULL, NULL, NULL, NULL, NULL, NULL, parsed->'error', NULL, NULL));
  END IF;
  response := v29_cordis.g4_session_read(parsed->'payload', false);
  RETURN v29_cordis.respond(response);
END $$;

CREATE OR REPLACE FUNCTION v29_cordis.session_wait(request_canonical bytea)
RETURNS bytea LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = v29_cordis, pg_catalog AS $$
#variable_conflict use_variable
DECLARE parsed jsonb; response jsonb;
BEGIN
  parsed := v29_cordis.g4_parse_session_request(request_canonical, 'wait');
  IF parsed ? 'error' THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'invalid', NULL, NULL,
      NULL, NULL, NULL, NULL, NULL, NULL, parsed->'error', NULL, NULL));
  END IF;
  response := v29_cordis.g4_session_read(parsed->'payload', true);
  RETURN v29_cordis.respond(response);
END $$;

CREATE OR REPLACE FUNCTION v29_cordis.session_cancel(request_canonical bytea)
RETURNS bytea LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = v29_cordis, pg_catalog AS $$
#variable_conflict use_variable
DECLARE parsed jsonb; payload jsonb; principal text := session_user;
  req_key text; sid uuid; expected_run uuid; expected_gen bigint; replay jsonb;
  b v29_cordis.session_bindings%ROWTYPE; r v29_cordis.runs%ROWTYPE;
  snap jsonb; response jsonb; cancel jsonb; err jsonb;
BEGIN
  parsed := v29_cordis.g4_parse_session_request(request_canonical, 'cancel');
  IF parsed ? 'error' THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'invalid', NULL, NULL,
      NULL, NULL, NULL, NULL, NULL, NULL, parsed->'error', NULL, NULL));
  END IF;
  payload := parsed->'payload';
  IF NOT v29_cordis.exact_keys(payload, ARRAY['request_key','session_id','expected_run_id','expected_generation'])
     OR NOT v29_cordis.json_text(payload->'request_key')
     OR NOT v29_cordis.json_uuid(payload->'session_id')
     OR NOT v29_cordis.json_uuid(payload->'expected_run_id')
     OR NOT v29_cordis.json_int(payload->'expected_generation', 0, 9223372036854775807) THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'invalid', NULL, NULL,
      NULL, NULL, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('invalid_args', false), NULL, NULL));
  END IF;
  req_key := payload->>'request_key'; sid := (payload->>'session_id')::uuid;
  expected_run := (payload->>'expected_run_id')::uuid;
  expected_gen := (payload->>'expected_generation')::bigint;
  IF length(req_key) NOT BETWEEN 1 AND 512 THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'invalid', sid, NULL,
      NULL, NULL, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('invalid_args', false), NULL, NULL));
  END IF;
  PERFORM pg_catalog.pg_advisory_xact_lock(hashtextextended(
    'v29-session:' || principal || ':' || sid::text, 24));
  PERFORM pg_catalog.pg_advisory_xact_lock(24, 1);
  replay := v29_cordis.g4_session_replay(principal, req_key, 'cancel', request_canonical);
  IF replay->>'state' = 'replay' THEN
    RETURN v29_cordis.respond(replay->'response');
  ELSIF replay->>'state' = 'conflict' THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'conflict', sid, NULL,
      NULL, NULL, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('request_conflict', false), NULL, NULL));
  END IF;
  SELECT * INTO b FROM v29_cordis.session_bindings sb
   WHERE sb.principal = principal AND sb.session_id = sid FOR UPDATE;
  IF NOT FOUND THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'invalid', sid, NULL,
      NULL, NULL, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('not_found_or_denied', false), NULL, NULL));
  END IF;
  SELECT * INTO r FROM v29_cordis.runs rr WHERE rr.run_id = b.current_run_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'invalid', sid,
      b.current_run_id, b.binding_generation, NULL, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('not_found_or_denied', false), NULL, NULL));
  END IF;
  IF r.run_id IS DISTINCT FROM expected_run OR r.driving_generation IS DISTINCT FROM expected_gen THEN
    snap := v29_cordis.g4_session_snapshot(r.status, r.scope_id, r.driving_generation, r.interaction);
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'stale', sid, r.run_id,
      b.binding_generation, snap, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('stale_generation', true), NULL, NULL));
  END IF;
  IF r.status IN ('terminal_success','terminal_failure','terminal_cancelled','terminal_blocked') THEN
    snap := v29_cordis.g4_session_snapshot(r.status, r.scope_id, r.driving_generation, r.interaction);
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'stale', sid, r.run_id,
      b.binding_generation, snap, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('already_terminal', false), NULL, NULL));
  END IF;
  IF r.status IN ('blocked_unknown','compensating','awaiting_reconciliation') THEN
    snap := v29_cordis.g4_session_snapshot(r.status, r.scope_id, r.driving_generation, r.interaction);
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'stale', sid, r.run_id,
      b.binding_generation, snap, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error(CASE WHEN r.status = 'blocked_unknown' THEN 'blocked_unknown' ELSE 'invalid_state' END, true),
      NULL, NULL));
  END IF;
  cancel := jsonb_build_object('session_id', to_jsonb(sid), 'run_id', to_jsonb(r.run_id),
    'binding_generation', b.binding_generation, 'driving_generation', r.driving_generation,
    'epoch_no', r.epoch_no,
    'fence_digest', encode(sha256(convert_to('v29.cancel-fence.v1', 'UTF8') || '\x00'::bytea
      || convert_to(v29_cordis.canonical_json(jsonb_build_object(
        'run_id', r.run_id, 'binding_generation', b.binding_generation,
        'driving_generation', r.driving_generation, 'epoch_no', r.epoch_no)), 'UTF8')), 'hex'),
    'request_digest', encode(sha256(request_canonical), 'hex'),
    'source', 'session_cancel', 'accepted_at', clock_timestamp());
  UPDATE v29_cordis.runs
     SET cancel_intent = cancel, cancel_requested_at = clock_timestamp(),
         driving_generation = driving_generation + 1,
         status = CASE WHEN status = 'waiting_interaction' THEN 'running' ELSE status END,
         interaction = CASE WHEN status = 'waiting_interaction' THEN NULL ELSE interaction END
   WHERE run_id = r.run_id
   RETURNING * INTO r;
  -- V24 cancel: ready (not claimed) model/tool children are cancelled in the
  -- accepting transaction; a claimed child is never withdrawn here.
  UPDATE v29_cordis.effects
     SET status = 'cancelled', settled_at = clock_timestamp(),
         claim_owner = NULL, lease_until = NULL
   WHERE run_id = r.run_id AND kind IN ('model_call','tool_call') AND status = 'ready';
  snap := v29_cordis.g4_session_snapshot(r.status, r.scope_id, r.driving_generation, r.interaction);
  response := v29_cordis.g4_session_envelope(true, 'committed', sid, r.run_id,
    b.binding_generation, snap, NULL, NULL, NULL, 'accepted', NULL,
    v29_cordis.g4_session_control(r.status, r.cancel_intent), NULL);
  PERFORM v29_cordis.g4_write_session_request(principal, req_key, 'cancel',
    request_canonical, response);
  RETURN v29_cordis.respond(response);
END $$;

CREATE OR REPLACE FUNCTION v29_cordis.session_steer(request_canonical bytea)
RETURNS bytea LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = v29_cordis, pg_catalog AS $$
#variable_conflict use_variable
DECLARE parsed jsonb; payload jsonb; principal text := session_user;
  req_key text; sid uuid; instruction text; expected_run uuid; expected_gen bigint;
  successor_input jsonb; successor_budget jsonb; replay jsonb;
  b v29_cordis.session_bindings%ROWTYPE; r v29_cordis.runs%ROWTYPE;
  ready boolean; td text; replay_ready boolean; success jsonb; snap jsonb; response jsonb;
  new_run uuid; new_binding bigint; err jsonb;
BEGIN
  parsed := v29_cordis.g4_parse_session_request(request_canonical, 'steer');
  IF parsed ? 'error' THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'invalid', NULL, NULL,
      NULL, NULL, NULL, NULL, NULL, NULL, parsed->'error', NULL, NULL));
  END IF;
  payload := parsed->'payload';
  IF NOT v29_cordis.exact_keys(payload, ARRAY['request_key','session_id','instruction',
      'expected_run_id','expected_generation','successor_input','successor_budget'])
     OR NOT v29_cordis.json_text(payload->'request_key')
     OR NOT v29_cordis.json_uuid(payload->'session_id')
     OR jsonb_typeof(payload->'instruction') <> 'string'
     OR length(payload->>'instruction') NOT BETWEEN 1 AND 8192
     OR NOT v29_cordis.json_uuid(payload->'expected_run_id')
     OR NOT v29_cordis.json_int(payload->'expected_generation', 0, 9223372036854775807)
     OR jsonb_typeof(payload->'successor_input') <> 'object'
     OR jsonb_typeof(payload->'successor_budget') <> 'object'
     OR NOT v29_cordis.exact_keys(payload->'successor_budget', ARRAY['steps'])
     OR NOT v29_cordis.json_int(payload->'successor_budget'->'steps', 1, 64) THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'invalid', NULL, NULL,
      NULL, NULL, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('invalid_args', false), NULL, NULL));
  END IF;
  req_key := payload->>'request_key'; sid := (payload->>'session_id')::uuid;
  instruction := payload->>'instruction';
  expected_run := (payload->>'expected_run_id')::uuid;
  expected_gen := (payload->>'expected_generation')::bigint;
  successor_input := payload->'successor_input';
  successor_budget := payload->'successor_budget';
  IF length(req_key) NOT BETWEEN 1 AND 512 THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'invalid', sid, NULL,
      NULL, NULL, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('invalid_args', false), NULL, NULL));
  END IF;
  PERFORM pg_catalog.pg_advisory_xact_lock(hashtextextended(
    'v29-session:' || principal || ':' || sid::text, 24));
  PERFORM pg_catalog.pg_advisory_xact_lock(24, 1);
  replay := v29_cordis.g4_session_replay(principal, req_key, 'steer', request_canonical);
  IF replay->>'state' = 'replay' THEN
    RETURN v29_cordis.respond(replay->'response');
  ELSIF replay->>'state' = 'conflict' THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'conflict', sid, NULL,
      NULL, NULL, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('request_conflict', false), NULL, NULL));
  END IF;
  SELECT * INTO b FROM v29_cordis.session_bindings sb
   WHERE sb.principal = principal AND sb.session_id = sid FOR UPDATE;
  IF NOT FOUND THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'invalid', sid, NULL,
      NULL, NULL, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('not_found_or_denied', false), NULL, NULL));
  END IF;
  SELECT * INTO r FROM v29_cordis.runs rr WHERE rr.run_id = b.current_run_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'invalid', sid,
      b.current_run_id, b.binding_generation, NULL, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('not_found_or_denied', false), NULL, NULL));
  END IF;
  IF r.run_id IS DISTINCT FROM expected_run OR r.driving_generation IS DISTINCT FROM expected_gen THEN
    snap := v29_cordis.g4_session_snapshot(r.status, r.scope_id, r.driving_generation, r.interaction);
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'stale', sid, r.run_id,
      b.binding_generation, snap, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('stale_generation', true), NULL, NULL));
  END IF;
  IF r.status IN ('terminal_success','terminal_failure','terminal_cancelled','terminal_blocked') THEN
    SELECT sr.ready, sr.terminal_digest INTO ready, td
      FROM v29_cordis.successor_readiness sr
     WHERE sr.run_id = r.run_id AND sr.stage = 'ready_for_successor';
    IF coalesce(ready, false) IS NOT TRUE THEN
      snap := v29_cordis.g4_session_snapshot(r.status, r.scope_id, r.driving_generation, r.interaction);
      RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'stale', sid, r.run_id,
        b.binding_generation, snap, NULL, NULL, NULL, NULL,
        v29_cordis.g4_session_error(CASE WHEN r.terminal_digest IS NULL THEN 'teardown_pending'
          ELSE 'teardown_uncertain' END, true), NULL, NULL));
    END IF;
    IF td IS DISTINCT FROM r.terminal_digest THEN
      snap := v29_cordis.g4_session_snapshot(r.status, r.scope_id, r.driving_generation, r.interaction);
      RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'stale', sid, r.run_id,
        b.binding_generation, snap, NULL, NULL, NULL, NULL,
        v29_cordis.g4_session_error('teardown_uncertain', true), NULL, NULL));
    END IF;
    success := v29_cordis.g4_run_create(v29_cordis.principal_id(session_user), req_key,
      r.owner_fiber_id, successor_input, successor_budget, 'steer');
    IF NOT coalesce((success->>'ok')::boolean, false) THEN
      err := v29_cordis.g4_session_error(coalesce(success->>'error_code', 'config_unknown'),
        coalesce((success->>'retryable')::boolean, true));
      RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false,
        CASE WHEN err->>'code' = 'invalid_args' THEN 'invalid' ELSE 'stale' END,
        sid, r.run_id, b.binding_generation, NULL, NULL, NULL, NULL, NULL, err, NULL, NULL));
    END IF;
    new_run := (success->>'run_id')::uuid;
    new_binding := b.binding_generation + 1;
    snap := v29_cordis.g4_session_snapshot('running', (success->>'scope_id')::uuid, 1, NULL);
    response := v29_cordis.g4_session_envelope(true, 'committed', sid, new_run,
      new_binding, snap, NULL, NULL, NULL, 'accepted', NULL, NULL, NULL);
    -- The binding's current_run_request_key FK requires the receipt row before
    -- the binding switch.  Both remain in this one authority transaction.
    PERFORM v29_cordis.g4_write_session_request(principal, req_key, 'steer',
      request_canonical, response);
    UPDATE v29_cordis.session_bindings sb
       SET current_run_id = new_run, current_run_request_key = req_key,
           binding_generation = new_binding, updated_at = now()
     WHERE sb.principal = principal AND sb.session_id = sid;
    RETURN v29_cordis.respond(response);
  END IF;
  IF r.status = 'waiting_interaction' THEN
    snap := v29_cordis.g4_session_snapshot(r.status, r.scope_id, r.driving_generation, r.interaction);
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'stale', sid, r.run_id,
      b.binding_generation, snap, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('interaction_pending', true), NULL, NULL));
  ELSIF r.status = 'blocked_unknown' THEN
    snap := v29_cordis.g4_session_snapshot(r.status, r.scope_id, r.driving_generation, r.interaction);
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'stale', sid, r.run_id,
      b.binding_generation, snap, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('blocked_unknown', true), NULL, NULL));
  ELSIF r.status IN ('awaiting_reconciliation','compensating') THEN
    snap := v29_cordis.g4_session_snapshot(r.status, r.scope_id, r.driving_generation, r.interaction);
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'stale', sid, r.run_id,
      b.binding_generation, snap, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('invalid_state', true), NULL, NULL));
  END IF;
  -- Active steer: V24 pending_steer shape, accepted into the existing run.
  UPDATE v29_cordis.runs
     SET pending_steer = jsonb_build_object('instruction', instruction,
           'generation', driving_generation + 1, 'epoch', epoch_no + 1),
         epoch_no = epoch_no + 1,
         driving_generation = driving_generation + 1
   WHERE run_id = r.run_id
   RETURNING * INTO r;
  snap := v29_cordis.g4_session_snapshot(r.status, r.scope_id, r.driving_generation, r.interaction);
  response := v29_cordis.g4_session_envelope(true, 'committed', sid, r.run_id,
    b.binding_generation, snap, NULL, NULL, NULL, 'accepted', NULL, NULL, NULL);
  PERFORM v29_cordis.g4_write_session_request(principal, req_key, 'steer',
    request_canonical, response);
  RETURN v29_cordis.respond(response);
END $$;

CREATE OR REPLACE FUNCTION v29_cordis.session_respond(request_canonical bytea)
RETURNS bytea LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = v29_cordis, pg_catalog AS $$
#variable_conflict use_variable
DECLARE parsed jsonb; payload jsonb; principal text := session_user;
  req_key text; sid uuid; interaction uuid; response_input jsonb; expected_run uuid;
  expected_gen bigint; replay jsonb; b v29_cordis.session_bindings%ROWTYPE;
  r v29_cordis.runs%ROWTYPE; interaction_json jsonb; model_effect uuid;
  model_count bigint; result jsonb; snap jsonb; response jsonb; err jsonb;
BEGIN
  parsed := v29_cordis.g4_parse_session_request(request_canonical, 'respond');
  IF parsed ? 'error' THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'invalid', NULL, NULL,
      NULL, NULL, NULL, NULL, NULL, NULL, parsed->'error', NULL, NULL));
  END IF;
  payload := parsed->'payload';
  IF NOT v29_cordis.exact_keys(payload, ARRAY['request_key','session_id','interaction_id',
      'response','expected_run_id','expected_generation'])
     OR NOT v29_cordis.json_text(payload->'request_key')
     OR NOT v29_cordis.json_uuid(payload->'session_id')
     OR NOT v29_cordis.json_uuid(payload->'interaction_id')
     OR jsonb_typeof(payload->'response') <> 'object'
     OR NOT v29_cordis.json_uuid(payload->'expected_run_id')
     OR NOT v29_cordis.json_int(payload->'expected_generation', 0, 9223372036854775807) THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'invalid', NULL, NULL,
      NULL, NULL, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('invalid_args', false), NULL, NULL));
  END IF;
  req_key := payload->>'request_key'; sid := (payload->>'session_id')::uuid;
  interaction := (payload->>'interaction_id')::uuid;
  response_input := payload->'response';
  expected_run := (payload->>'expected_run_id')::uuid;
  expected_gen := (payload->>'expected_generation')::bigint;
  IF length(req_key) NOT BETWEEN 1 AND 512 THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'invalid', sid, NULL,
      NULL, NULL, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('invalid_args', false), NULL, NULL));
  END IF;
  PERFORM pg_catalog.pg_advisory_xact_lock(hashtextextended(
    'v29-session:' || principal || ':' || sid::text, 24));
  PERFORM pg_catalog.pg_advisory_xact_lock(24, 1);
  replay := v29_cordis.g4_session_replay(principal, req_key, 'respond', request_canonical);
  IF replay->>'state' = 'replay' THEN
    RETURN v29_cordis.respond(replay->'response');
  ELSIF replay->>'state' = 'conflict' THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'conflict', sid, NULL,
      NULL, NULL, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('request_conflict', false), NULL, NULL));
  END IF;
  SELECT * INTO b FROM v29_cordis.session_bindings sb
   WHERE sb.principal = principal AND sb.session_id = sid FOR UPDATE;
  IF NOT FOUND THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'invalid', sid, NULL,
      NULL, NULL, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('not_found_or_denied', false), NULL, NULL));
  END IF;
  SELECT * INTO r FROM v29_cordis.runs rr WHERE rr.run_id = b.current_run_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'invalid', sid,
      b.current_run_id, b.binding_generation, NULL, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('not_found_or_denied', false), NULL, NULL));
  END IF;
  IF r.run_id IS DISTINCT FROM expected_run OR r.driving_generation IS DISTINCT FROM expected_gen THEN
    snap := v29_cordis.g4_session_snapshot(r.status, r.scope_id, r.driving_generation, r.interaction);
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'stale', sid, r.run_id,
      b.binding_generation, snap, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('stale_generation', true), NULL, NULL));
  END IF;
  IF r.status IN ('terminal_success','terminal_failure','terminal_cancelled','terminal_blocked') THEN
    snap := v29_cordis.g4_session_snapshot(r.status, r.scope_id, r.driving_generation, r.interaction);
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'stale', sid, r.run_id,
      b.binding_generation, snap, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('already_terminal', false), NULL, NULL));
  END IF;
  IF r.status <> 'waiting_interaction' OR r.interaction IS NULL
     OR r.interaction->>'interaction_id' IS DISTINCT FROM interaction::text THEN
    snap := v29_cordis.g4_session_snapshot(r.status, r.scope_id, r.driving_generation, r.interaction);
    RETURN v29_cordis.respond(v29_cordis.g4_session_envelope(false, 'stale', sid, r.run_id,
      b.binding_generation, snap, NULL, NULL, NULL, NULL,
      v29_cordis.g4_session_error('interaction_mismatch', true), NULL, NULL));
  END IF;
  interaction_json := r.interaction;
  UPDATE v29_cordis.runs
     SET status = 'running', interaction = NULL,
         driving_generation = driving_generation + 1
   WHERE run_id = r.run_id RETURNING * INTO r;
  SELECT count(*) INTO model_count FROM v29_cordis.effects
   WHERE run_id = r.run_id AND kind = 'model_call';
  model_effect := v29_cordis.g4_model_effect_id(r.run_id, model_count);
  result := v29_cordis.g4_insert_model_effect(r.run_id, model_effect);
  IF result->>'error_code' IS NOT NULL THEN
    err := v29_cordis.g4_session_error(coalesce(result->>'error_code', 'config_unknown'), true);
    RAISE EXCEPTION 'respond model effect insert failed: %', result->>'error_code' USING ERRCODE = '23514';
  END IF;
  snap := v29_cordis.g4_session_snapshot(r.status, r.scope_id, r.driving_generation, r.interaction);
  response := v29_cordis.g4_session_envelope(true, 'committed', sid, r.run_id,
    b.binding_generation, snap, NULL, NULL, NULL, 'accepted', NULL, NULL, NULL);
  PERFORM v29_cordis.g4_write_session_request(principal, req_key, 'respond',
    request_canonical, response);
  RETURN v29_cordis.respond(response);
END $$;

-- ==== G4 run reconciliation / cancel / blocked_unknown status ====

CREATE FUNCTION v29_cordis.session_refresh_run(p_run uuid)
RETURNS jsonb LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = v29_cordis, pg_catalog AS $$
#variable_conflict use_variable
DECLARE r v29_cordis.runs%ROWTYPE; has_unknown boolean; has_active boolean;
  open_blocking boolean; open_reconciling boolean; resolved_any boolean;
  debt_ids jsonb; snap jsonb; target text; result jsonb;
BEGIN
  SELECT * INTO r FROM v29_cordis.runs rr WHERE rr.run_id = p_run FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('ok', false, 'error_code', 'not_found_or_denied');
  END IF;
  IF r.ended_at IS NOT NULL THEN
    RETURN jsonb_build_object('ok', true, 'status', r.status,
      'snapshot', v29_cordis.g4_session_snapshot(r.status, r.scope_id, r.driving_generation, r.interaction));
  END IF;
  SELECT EXISTS(SELECT 1 FROM v29_cordis.effects e WHERE e.run_id = p_run
    AND e.kind <> 'barrier' AND e.status = 'unknown') INTO has_unknown;
  SELECT EXISTS(SELECT 1 FROM v29_cordis.effects e WHERE e.run_id = p_run
    AND e.kind <> 'barrier' AND e.status IN ('ready','claimed')) INTO has_active;
  SELECT EXISTS(SELECT 1 FROM v29_cordis.debts d WHERE d.run_id = p_run
    AND d.kind IN ('dispatch','inverse','compensation','execution','settlement','cleanup')
    AND d.state IN ('open','reconciling','accepted_unknown')) INTO open_blocking;
  SELECT EXISTS(SELECT 1 FROM v29_cordis.debts d WHERE d.run_id = p_run
    AND d.kind IN ('dispatch','inverse','compensation','execution','settlement','cleanup')
    AND d.state IN ('open','reconciling')) INTO open_reconciling;
  SELECT EXISTS(SELECT 1 FROM v29_cordis.debts d WHERE d.run_id = p_run
    AND d.kind IN ('dispatch','inverse','compensation','execution','settlement','cleanup')
    AND d.state IN ('resolved','accepted_unknown')) INTO resolved_any;
  IF has_unknown THEN
    IF NOT open_reconciling AND resolved_any THEN
      target := 'terminal_blocked';
      SELECT coalesce(jsonb_agg(d.debt_id::text ORDER BY d.debt_id::text), '[]'::jsonb)
        INTO debt_ids FROM v29_cordis.debts d WHERE d.run_id = p_run;
      result := jsonb_build_object('v', 1, 'reason', 'blocked_unknown',
        'output', jsonb_build_object('debt_ids', debt_ids), 'dropped_tool_calls', 0);
    ELSE
      IF r.status <> 'blocked_unknown' THEN
        UPDATE v29_cordis.runs SET status = 'blocked_unknown', interaction = NULL,
          pending_steer = NULL WHERE run_id = p_run RETURNING * INTO r;
      END IF;
      RETURN jsonb_build_object('ok', true, 'status', r.status,
        'snapshot', v29_cordis.g4_session_snapshot(r.status, r.scope_id, r.driving_generation, r.interaction));
    END IF;
  ELSIF has_active THEN
    RETURN jsonb_build_object('ok', true, 'status', r.status,
      'snapshot', v29_cordis.g4_session_snapshot(r.status, r.scope_id, r.driving_generation, r.interaction));
  ELSIF r.cancel_intent IS NOT NULL AND NOT open_reconciling THEN
    target := 'terminal_cancelled';
    result := jsonb_build_object('v', 1, 'reason', 'cancelled', 'output', '{}'::jsonb,
      'dropped_tool_calls', 0);
  ELSIF r.status = 'blocked_unknown' AND NOT open_reconciling AND resolved_any THEN
    target := 'terminal_blocked';
    SELECT coalesce(jsonb_agg(d.debt_id::text ORDER BY d.debt_id::text), '[]'::jsonb)
      INTO debt_ids FROM v29_cordis.debts d WHERE d.run_id = p_run;
    result := jsonb_build_object('v', 1, 'reason', 'blocked_unknown',
      'output', jsonb_build_object('debt_ids', debt_ids), 'dropped_tool_calls', 0);
  ELSE
    RETURN jsonb_build_object('ok', true, 'status', r.status,
      'snapshot', v29_cordis.g4_session_snapshot(r.status, r.scope_id, r.driving_generation, r.interaction));
  END IF;
  UPDATE v29_cordis.runs
     SET status = target, ended_at = clock_timestamp(), result = result,
         interaction = NULL, pending_steer = NULL
   WHERE run_id = p_run RETURNING * INTO r;
  UPDATE v29_cordis.pins SET released_at = clock_timestamp()
   WHERE consumer_run_id = p_run AND released_at IS NULL;
  RETURN jsonb_build_object('ok', true, 'status', r.status,
    'snapshot', v29_cordis.g4_session_snapshot(r.status, r.scope_id, r.driving_generation, r.interaction));
END $$;

-- ==== G4 persistent terminal barrier (V27 ordered barrier, V29 witness) ====

CREATE FUNCTION v29_cordis.g4_barrier_blocking_debts(p_run uuid)
RETURNS jsonb LANGUAGE sql STABLE SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
  SELECT coalesce(jsonb_agg(d.debt_id::text ORDER BY d.debt_id::text), '[]'::jsonb)
    FROM v29_cordis.debts d
   WHERE d.run_id = p_run
     AND d.kind IN ('dispatch','inverse','compensation','execution','settlement','cleanup')
     AND d.state IN ('open','reconciling','accepted_unknown')
$$;

CREATE FUNCTION v29_cordis.g4_barrier_stage_input(p_run uuid, p_stage text)
RETURNS jsonb LANGUAGE plpgsql STABLE SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
#variable_conflict use_variable
DECLARE r v29_cordis.runs%ROWTYPE; snap jsonb; result_digest text; debts jsonb;
BEGIN
  SELECT * INTO r FROM v29_cordis.runs WHERE run_id = p_run;
  IF NOT FOUND THEN RETURN NULL; END IF;
  snap := v29_cordis.g4_session_snapshot(r.status, r.scope_id, r.driving_generation, r.interaction);
  result_digest := CASE WHEN r.result IS NULL THEN NULL ELSE encode(sha256(
    convert_to(v29_cordis.canonical_json(r.result), 'UTF8')), 'hex') END;
  debts := CASE WHEN p_stage = 'ready_for_successor'
    THEN v29_cordis.g4_barrier_blocking_debts(p_run) ELSE '[]'::jsonb END;
  RETURN jsonb_build_object('run_id', to_jsonb(r.run_id), 'stage', p_stage,
    'terminal_status', r.status, 'terminal_result_digest', result_digest,
    'terminal_digest', snap->>'digest', 'blocking_debt_ids', debts);
END $$;

CREATE FUNCTION v29_cordis.g4_barrier_effect_id(p_run uuid, p_stage text, p_input_digest text)
RETURNS uuid LANGUAGE sql IMMUTABLE STRICT SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
  SELECT md5('v29.barrier.effect.v1/' || p_run::text || '/' || p_stage || '/' || p_input_digest)::uuid
$$;

CREATE FUNCTION v29_cordis.g4_barrier_stage_response(
  p_run uuid, p_stage text, p_seq int, p_effect_id uuid, p_input jsonb,
  p_input_digest text, p_receipt_digest text, p_terminal_digest text,
  p_barrier_digest text, p_receipts jsonb, p_debt_ids jsonb, p_ready boolean,
  p_disposition text)
RETURNS bytea LANGUAGE plpgsql IMMUTABLE SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
#variable_conflict use_variable
BEGIN
  RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', true,
    'disposition', p_disposition, 'run_id', to_jsonb(p_run), 'stage', p_stage,
    'stage_seq', p_seq, 'effect_id', to_jsonb(p_effect_id), 'stage_input', p_input,
    'stage_input_digest', p_input_digest, 'stage_receipt_digest', p_receipt_digest,
    'terminal_digest', p_terminal_digest, 'barrier_digest', p_barrier_digest,
    'ordered_stage_receipts', p_receipts, 'debt_ids', p_debt_ids, 'ready', p_ready));
END $$;

CREATE FUNCTION v29_cordis.barrier_stage(p_run uuid, p_stage text)
RETURNS bytea LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = v29_cordis, pg_catalog AS $$
#variable_conflict use_variable
DECLARE r v29_cordis.runs%ROWTYPE; sr v29_cordis.successor_readiness%ROWTYPE;
  seq int; input jsonb; input_digest text; effect uuid; receipt_digest text;
  receipts jsonb; debt_ids jsonb; ready boolean; barrier_digest text; td text;
  prev_rec jsonb; prev_effect uuid; active int; live_pins int; blocking jsonb;
  v_op text; v_effect v29_cordis.effects%ROWTYPE; v_event_seq bigint;
  v_global_seq bigint;
BEGIN
  seq := CASE p_stage WHEN 'drain' THEN 1 WHEN 'recheck' THEN 2 WHEN 'assemble' THEN 3
    WHEN 'publish' THEN 4 WHEN 'teardown' THEN 5 WHEN 'ready_for_successor' THEN 6 END;
  IF seq IS NULL THEN
    RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', false, 'disposition', 'invalid',
      'error', v29_cordis.g4_session_error('invalid_args', false)));
  END IF;
  SELECT * INTO r FROM v29_cordis.runs rr WHERE rr.run_id = p_run FOR UPDATE;
  IF NOT FOUND THEN
    RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', false, 'disposition', 'invalid',
      'error', v29_cordis.g4_session_error('not_found_or_denied', false)));
  END IF;
  SELECT * INTO sr FROM v29_cordis.successor_readiness s
    WHERE s.run_id = p_run AND s.stage = p_stage;
  IF FOUND THEN
    -- Published stages are immutable.  Replay returns the stored witness and
    -- never recomputes debt_ids after a terminal publication.
    RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', true,
      'disposition', 'replay', 'run_id', to_jsonb(p_run), 'stage', p_stage,
      'stage_seq', sr.stage_seq, 'effect_id', to_jsonb(sr.effect_id),
      'stage_input_digest', sr.stage_input_digest,
      'stage_receipt_digest', sr.stage_receipt_digest,
      'terminal_digest', sr.terminal_digest, 'barrier_digest', sr.barrier_digest,
      'ordered_stage_receipts', sr.ordered_stage_receipts,
      'debt_ids', sr.debt_ids, 'ready', sr.ready));
  END IF;
  IF r.ended_at IS NULL OR r.status NOT IN ('terminal_success','terminal_failure',
      'terminal_cancelled','terminal_blocked') THEN
    RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', false, 'disposition', 'stale',
      'stage', p_stage, 'error', v29_cordis.g4_session_error('invalid_state', true)));
  END IF;
  IF seq > 1 THEN
    SELECT * INTO sr FROM v29_cordis.successor_readiness s
      WHERE s.run_id = p_run AND s.stage_seq = seq - 1;
    IF NOT FOUND THEN
      RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', false, 'disposition', 'stale',
        'stage', p_stage, 'error', v29_cordis.g4_session_error('invalid_state', true,
        jsonb_build_object('reason', 'previous_stage_missing'))));
    END IF;
  END IF;
  IF p_stage = 'drain' THEN
    SELECT count(*) INTO active FROM v29_cordis.effects e
     WHERE e.run_id = p_run AND e.kind <> 'barrier' AND e.status IN ('ready','claimed','unknown');
    IF active > 0 THEN
      RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', false, 'disposition', 'deferred',
        'stage', 'drain', 'error', v29_cordis.g4_session_error('teardown_pending', true,
          jsonb_build_object('active_effects', active))));
    END IF;
  ELSIF p_stage = 'recheck' THEN
    -- The terminal snapshot must still match the committed drain input.
    SELECT * INTO sr FROM v29_cordis.successor_readiness s
      WHERE s.run_id = p_run AND s.stage = 'drain';
    input := v29_cordis.g4_barrier_stage_input(p_run, p_stage);
    input_digest := encode(sha256(convert_to('v29.barrier-input.v1', 'UTF8') || '\x00'::bytea
      || convert_to(v29_cordis.canonical_json(input), 'UTF8')), 'hex');
    IF sr.stage_input_digest IS DISTINCT FROM (
      SELECT encode(sha256(convert_to('v29.barrier-input.v1', 'UTF8') || '\x00'::bytea
        || convert_to(v29_cordis.canonical_json(
          v29_cordis.g4_barrier_stage_input(p_run, 'drain')), 'UTF8')), 'hex')) THEN
      RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', false, 'disposition', 'stale',
        'stage', p_stage, 'error', v29_cordis.g4_session_error('invalid_state', true,
        jsonb_build_object('reason', 'terminal_changed'))));
    END IF;
  ELSIF p_stage = 'teardown' THEN
    SELECT count(*) INTO live_pins FROM v29_cordis.pins p
     WHERE p.consumer_run_id = p_run AND p.released_at IS NULL;
    IF live_pins > 0 THEN
      RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', false, 'disposition', 'stale',
        'stage', p_stage, 'error', v29_cordis.g4_session_error('teardown_uncertain', true,
        jsonb_build_object('live_run_pins', live_pins))));
    END IF;
  ELSIF p_stage = 'ready_for_successor' THEN
    blocking := v29_cordis.g4_barrier_blocking_debts(p_run);
    IF jsonb_array_length(blocking) > 0 THEN
      RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', false, 'disposition', 'stale',
        'stage', p_stage, 'error', v29_cordis.g4_session_error('blocked_unknown', true,
        jsonb_build_object('debt_ids', blocking))));
    END IF;
  END IF;
  input := v29_cordis.g4_barrier_stage_input(p_run, p_stage);
  input_digest := encode(sha256(convert_to('v29.barrier-input.v1', 'UTF8') || '\x00'::bytea
    || convert_to(v29_cordis.canonical_json(input), 'UTF8')), 'hex');
  effect := v29_cordis.g4_barrier_effect_id(p_run, p_stage, input_digest);
  SELECT * INTO v_effect FROM v29_cordis.effects e WHERE e.effect_id = effect;
  IF FOUND THEN
    IF v_effect.run_id IS DISTINCT FROM p_run OR v_effect.kind <> 'barrier'
       OR v_effect.input_digest <> input_digest THEN
      RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', false, 'disposition', 'conflict',
        'stage', p_stage, 'error', v29_cordis.g4_session_error('request_conflict', false)));
    END IF;
  ELSE
    INSERT INTO v29_cordis.effects(effect_id, run_id, fiber_id, episode_id, kind,
      status, input, input_digest, request_actor, outcome, outcome_digest, settled_at)
    VALUES (effect, p_run, r.owner_fiber_id, r.owner_episode_id, 'barrier', 'succeeded',
      input, input_digest, session_user,
      jsonb_build_object('v', 1, 'stage', p_stage, 'stage_input_digest', input_digest),
      encode(sha256(convert_to(v29_cordis.canonical_json(jsonb_build_object(
        'v', 1, 'stage', p_stage, 'stage_input_digest', input_digest)), 'UTF8')), 'hex'),
      clock_timestamp());
  END IF;
  td := input->>'terminal_digest';
  receipt_digest := encode(sha256(convert_to('v29.barrier-stage.v1', 'UTF8') || '\x00'::bytea
    || convert_to(v29_cordis.canonical_json(jsonb_build_object(
      'run_id', p_run, 'stage', p_stage, 'stage_input_digest', input_digest,
      'effect_id', effect)), 'UTF8')), 'hex');
  SELECT coalesce(jsonb_agg(jsonb_build_object('stage', s.stage, 'seq', s.stage_seq,
      'effect_id', to_jsonb(s.effect_id), 'digest', s.stage_receipt_digest)
      ORDER BY s.stage_seq), '[]'::jsonb) || jsonb_build_array(jsonb_build_object(
      'stage', p_stage, 'seq', seq, 'effect_id', to_jsonb(effect), 'digest', receipt_digest))
    INTO receipts
    FROM v29_cordis.successor_readiness s WHERE s.run_id = p_run;
  debt_ids := '[]'::jsonb;
  ready := false;
  barrier_digest := NULL;
  IF p_stage = 'ready_for_successor' THEN
    SELECT coalesce(jsonb_agg(d.debt_id::text ORDER BY d.debt_id::text), '[]'::jsonb)
      INTO debt_ids FROM v29_cordis.debts d WHERE d.run_id = p_run;
    ready := true;
    barrier_digest := encode(sha256(convert_to('v29.barrier.v1', 'UTF8') || '\x00'::bytea
      || convert_to(v29_cordis.canonical_json(jsonb_build_object(
        'run_id', p_run, 'terminal_digest', td, 'ordered_stage_receipts', receipts,
        'debt_ids', debt_ids, 'ready', true)), 'UTF8')), 'hex');
  END IF;
  IF p_stage = 'publish' THEN
    IF r.terminal_digest IS NOT NULL AND r.terminal_digest IS DISTINCT FROM td THEN
      RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', false, 'disposition', 'conflict',
        'stage', p_stage, 'error', v29_cordis.g4_session_error('invalid_state', false)));
    END IF;
    IF r.terminal_digest IS NULL THEN
      UPDATE v29_cordis.runs SET terminal_digest = td WHERE run_id = p_run RETURNING * INTO r;
    END IF;
  END IF;
  INSERT INTO v29_cordis.successor_readiness(run_id, stage, stage_seq, stage_input_digest,
    effect_id, stage_receipt_digest, ready, barrier_digest, terminal_digest,
    ordered_stage_receipts, debt_ids)
  VALUES (p_run, p_stage, seq, input_digest, effect, receipt_digest, ready,
    barrier_digest, td, receipts, debt_ids);
  IF p_stage = 'publish' THEN
    UPDATE v29_cordis.event_allocator SET next_global_seq = next_global_seq + 1
      WHERE singleton RETURNING next_global_seq - 1 INTO v_global_seq;
    SELECT coalesce(max(entity_seq), 0) + 1 INTO v_event_seq
      FROM v29_cordis.events WHERE entity_type = 'run' AND entity_id = p_run;
    INSERT INTO v29_cordis.events(event_id, global_seq, effect_id, entity_type,
      entity_id, entity_seq, event_kind, payload, payload_digest)
    VALUES (gen_random_uuid(), v_global_seq, effect, 'run', p_run, v_event_seq,
      'receipt', jsonb_build_object('stage', 'publish', 'run_id', to_jsonb(p_run),
        'terminal_digest', td),
      encode(sha256(convert_to(v29_cordis.canonical_json(jsonb_build_object(
        'stage', 'publish', 'run_id', to_jsonb(p_run), 'terminal_digest', td)), 'UTF8')), 'hex'));
  END IF;
  RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', true, 'disposition', 'committed',
    'run_id', to_jsonb(p_run), 'stage', p_stage, 'stage_seq', seq,
    'effect_id', to_jsonb(effect), 'stage_input', input,
    'stage_input_digest', input_digest, 'stage_receipt_digest', receipt_digest,
    'terminal_digest', td, 'barrier_digest', barrier_digest,
    'ordered_stage_receipts', receipts, 'debt_ids', debt_ids, 'ready', ready));
END $$;

-- ==== ownership, grants, and PUBLIC revocation ====

ALTER FUNCTION v29_cordis.g4_guard_run_runtime() OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.g4_session_error(text, boolean, jsonb) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.g4_session_envelope(boolean, text, uuid, uuid, bigint, jsonb, jsonb, jsonb, jsonb, text, jsonb, jsonb, jsonb) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.g4_parse_session_request(bytea, text) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.g4_session_replay(text, text, text, bytea) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.g4_write_session_request(text, text, text, bytea, jsonb) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.g4_session_snapshot(text, uuid, bigint, jsonb) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.g4_session_cursor(uuid, uuid, bigint, bigint, bigint, bigint, bigint, text) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.g4_session_control(text, jsonb) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.g4_session_debt(uuid) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.g4_model_effect_id(uuid, bigint) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.g4_insert_model_effect(uuid, uuid) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.g4_run_create(uuid, text, uuid, jsonb, jsonb, text) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.g4_session_read(jsonb, boolean) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.g4_barrier_blocking_debts(uuid) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.g4_barrier_stage_input(uuid, text) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.g4_barrier_effect_id(uuid, text, text) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.g4_barrier_stage_response(uuid, text, integer, uuid, jsonb, text, text, text, text, jsonb, jsonb, boolean, text) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.session_start(bytea) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.session_poll(bytea) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.session_wait(bytea) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.session_cancel(bytea) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.session_steer(bytea) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.session_respond(bytea) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.session_refresh_run(uuid) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.barrier_stage(uuid, text) OWNER TO v29_cordis_executor;

REVOKE ALL ON FUNCTION v29_cordis.g4_guard_run_runtime() FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.g4_session_error(text, boolean, jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.g4_session_envelope(boolean, text, uuid, uuid, bigint, jsonb, jsonb, jsonb, jsonb, text, jsonb, jsonb, jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.g4_parse_session_request(bytea, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.g4_session_replay(text, text, text, bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.g4_write_session_request(text, text, text, bytea, jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.g4_session_snapshot(text, uuid, bigint, jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.g4_session_cursor(uuid, uuid, bigint, bigint, bigint, bigint, bigint, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.g4_session_control(text, jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.g4_session_debt(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.g4_model_effect_id(uuid, bigint) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.g4_insert_model_effect(uuid, uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.g4_run_create(uuid, text, uuid, jsonb, jsonb, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.g4_session_read(jsonb, boolean) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.g4_barrier_blocking_debts(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.g4_barrier_stage_input(uuid, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.g4_barrier_effect_id(uuid, text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.g4_barrier_stage_response(uuid, text, integer, uuid, jsonb, text, text, text, text, jsonb, jsonb, boolean, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.session_start(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.session_poll(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.session_wait(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.session_cancel(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.session_steer(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.session_respond(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.session_refresh_run(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.barrier_stage(uuid, text) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION v29_cordis.session_start(bytea) TO v29_runtime;
GRANT EXECUTE ON FUNCTION v29_cordis.session_poll(bytea) TO v29_runtime;
GRANT EXECUTE ON FUNCTION v29_cordis.session_wait(bytea) TO v29_runtime;
GRANT EXECUTE ON FUNCTION v29_cordis.session_cancel(bytea) TO v29_runtime;
GRANT EXECUTE ON FUNCTION v29_cordis.session_steer(bytea) TO v29_runtime;
GRANT EXECUTE ON FUNCTION v29_cordis.session_respond(bytea) TO v29_runtime;
GRANT EXECUTE ON FUNCTION v29_cordis.session_refresh_run(uuid) TO v29_runtime;
GRANT EXECUTE ON FUNCTION v29_cordis.barrier_stage(uuid, text) TO v29_runtime;
-- v29-migration-step-end: 0009_runtime_agent_run
