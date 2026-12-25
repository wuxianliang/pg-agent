-- v29-migration-step: 0013_runtime_successor_ready
-- Additive successor-readiness serialization and operator execution disputes.
-- Frozen step 9 remains unchanged; this step replaces only its two barrier
-- functions and adds the narrow operator-only dispute authority.

LOCK TABLE v29_cordis.runs, v29_cordis.debts, v29_cordis.successor_readiness IN EXCLUSIVE MODE;

-- Validate the current persisted facts under the table locks above.  Historical
-- bytes are never backfilled, rewritten, replayed, or repaired by this upgrade.
DO $$
DECLARE
  v_ready record;
  v_run v29_cordis.runs%ROWTYPE;
  v_count bigint;
  v_effect_count bigint;
  v_receipts jsonb;
  v_expected_barrier text;
  v_all_debt_ids jsonb;
  v_item jsonb;
  v_ord bigint;
  v_text text;
  v_previous text;
BEGIN
  FOR v_ready IN
    SELECT sr.* FROM v29_cordis.successor_readiness sr
     WHERE sr.stage = 'ready_for_successor' OR sr.ready
  LOOP
    SELECT count(*) INTO v_count
      FROM v29_cordis.debts d
     WHERE d.run_id = v_ready.run_id
       AND d.kind IN ('delivery','dispatch','inverse','compensation','execution','cleanup','settlement')
       AND d.state IN ('open','reconciling','accepted_unknown');
    IF v_count <> 0 THEN
      RAISE EXCEPTION 'g4r_upgrade_invalid reason=blocking_debts count=%', v_count
        USING ERRCODE = '23514';
    END IF;

    SELECT * INTO v_run FROM v29_cordis.runs r WHERE r.run_id = v_ready.run_id;
    IF NOT FOUND OR v_run.ended_at IS NULL
       OR v_run.status NOT IN ('terminal_success','terminal_failure','terminal_cancelled','terminal_blocked') THEN
      RAISE EXCEPTION 'g4r_upgrade_invalid reason=run_not_terminal count=1' USING ERRCODE = '23514';
    END IF;
    IF v_run.terminal_digest IS NULL OR v_run.terminal_digest !~ '^[0-9a-f]{64}$' THEN
      RAISE EXCEPTION 'g4r_upgrade_invalid reason=run_terminal_digest count=1' USING ERRCODE = '23514';
    END IF;
    IF NOT v_ready.ready OR v_ready.barrier_digest IS NULL
       OR v_ready.barrier_digest !~ '^[0-9a-f]{64}$'
       OR v_ready.terminal_digest IS NULL THEN
      RAISE EXCEPTION 'g4r_upgrade_invalid reason=ready_not_published count=1' USING ERRCODE = '23514';
    END IF;

    SELECT count(*), count(DISTINCT sr.effect_id) INTO v_count, v_effect_count
      FROM v29_cordis.successor_readiness sr WHERE sr.run_id = v_ready.run_id;
    IF v_count <> 6 OR v_effect_count <> 6 THEN
      RAISE EXCEPTION 'g4r_upgrade_invalid reason=witness_count count=%', v_count
        USING ERRCODE = '23514';
    END IF;
    SELECT count(*) INTO v_count
      FROM v29_cordis.successor_readiness sr
     WHERE sr.run_id = v_ready.run_id
       AND sr.stage_seq <> CASE sr.stage
         WHEN 'drain' THEN 1 WHEN 'recheck' THEN 2 WHEN 'assemble' THEN 3
         WHEN 'publish' THEN 4 WHEN 'teardown' THEN 5
         WHEN 'ready_for_successor' THEN 6 ELSE 0 END;
    IF v_count <> 0 THEN
      RAISE EXCEPTION 'g4r_upgrade_invalid reason=stage_sequence count=%', v_count
        USING ERRCODE = '23514';
    END IF;
    SELECT count(*) INTO v_count
      FROM v29_cordis.successor_readiness sr
     WHERE sr.run_id = v_ready.run_id
       AND ((sr.stage_seq < 6 AND (sr.ready OR sr.barrier_digest IS NOT NULL OR sr.debt_ids <> '[]'::jsonb))
         OR sr.terminal_digest IS NULL
         OR sr.terminal_digest IS DISTINCT FROM v_run.terminal_digest);
    IF v_count <> 0 THEN
      RAISE EXCEPTION 'g4r_upgrade_invalid reason=prefix_or_terminal_digest count=%', v_count
        USING ERRCODE = '23514';
    END IF;
    SELECT count(*) INTO v_count
      FROM v29_cordis.successor_readiness sr
      LEFT JOIN v29_cordis.effects e ON e.effect_id = sr.effect_id
     WHERE sr.run_id = v_ready.run_id
       AND (e.effect_id IS NULL OR e.run_id IS DISTINCT FROM sr.run_id
         OR e.fiber_id IS DISTINCT FROM v_run.owner_fiber_id
         OR e.episode_id IS DISTINCT FROM v_run.owner_episode_id
         OR e.kind <> 'barrier' OR e.status <> 'succeeded'
         OR e.input_digest <> sr.stage_input_digest
         OR e.input->>'run_id' IS DISTINCT FROM sr.run_id::text
         OR e.input->>'stage' IS DISTINCT FROM sr.stage);
    IF v_count <> 0 THEN
      RAISE EXCEPTION 'g4r_upgrade_invalid reason=effect_witness_binding count=%', v_count
        USING ERRCODE = '23514';
    END IF;

    IF jsonb_typeof(v_ready.debt_ids) <> 'array' THEN
      RAISE EXCEPTION 'g4r_upgrade_invalid reason=debt_ids_shape count=1' USING ERRCODE = '23514';
    END IF;
    v_previous := NULL;
    FOR v_item, v_ord IN
      SELECT item.value, item.ord
        FROM jsonb_array_elements(v_ready.debt_ids) WITH ORDINALITY AS item(value, ord)
    LOOP
      v_text := CASE WHEN jsonb_typeof(v_item) = 'string' THEN v_item#>>'{}' ELSE NULL END;
      IF v_text IS NULL OR v_text !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
         OR (v_text::uuid)::text <> v_text
         OR (v_previous IS NOT NULL AND v_text <= v_previous) THEN
        RAISE EXCEPTION 'g4r_upgrade_invalid reason=debt_ids_canonical_order count=%', v_ord
          USING ERRCODE = '23514';
      END IF;
      v_previous := v_text;
    END LOOP;
    SELECT coalesce(jsonb_agg(d.debt_id::text ORDER BY d.debt_id::text), '[]'::jsonb)
      INTO v_all_debt_ids FROM v29_cordis.debts d WHERE d.run_id = v_ready.run_id;
    IF v_ready.debt_ids IS DISTINCT FROM v_all_debt_ids THEN
      RAISE EXCEPTION 'g4r_upgrade_invalid reason=debt_ids_snapshot count=1' USING ERRCODE = '23514';
    END IF;

    SELECT coalesce(jsonb_agg(jsonb_build_object(
             'stage', sr.stage, 'seq', sr.stage_seq, 'effect_id', to_jsonb(sr.effect_id),
             'digest', sr.stage_receipt_digest) ORDER BY sr.stage_seq), '[]'::jsonb)
      INTO v_receipts
      FROM v29_cordis.successor_readiness sr WHERE sr.run_id = v_ready.run_id;
    IF v_ready.ordered_stage_receipts IS DISTINCT FROM v_receipts THEN
      RAISE EXCEPTION 'g4r_upgrade_invalid reason=ordered_receipts count=1' USING ERRCODE = '23514';
    END IF;
    v_expected_barrier := encode(sha256(convert_to('v29.barrier.v1', 'UTF8') || '\x00'::bytea
      || convert_to(v29_cordis.canonical_json(jsonb_build_object(
        'run_id', v_ready.run_id, 'terminal_digest', v_run.terminal_digest,
        'ordered_stage_receipts', v_receipts, 'debt_ids', v_ready.debt_ids,
        'ready', true)), 'UTF8')), 'hex');
    IF v_ready.barrier_digest IS DISTINCT FROM v_expected_barrier THEN
      RAISE EXCEPTION 'g4r_upgrade_invalid reason=barrier_digest count=1' USING ERRCODE = '23514';
    END IF;
  END LOOP;
END $$;

CREATE OR REPLACE FUNCTION v29_cordis.g4_barrier_blocking_debts(p_run uuid)
RETURNS jsonb LANGUAGE sql STABLE SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
  SELECT coalesce(jsonb_agg(d.debt_id::text ORDER BY d.debt_id::text), '[]'::jsonb)
    FROM v29_cordis.debts d
   WHERE d.run_id = p_run
     AND d.kind IN ('delivery','dispatch','inverse','compensation','execution','settlement','cleanup')
     AND d.state IN ('open','reconciling','accepted_unknown')
$$;

CREATE OR REPLACE FUNCTION v29_cordis.barrier_stage(p_run uuid, p_stage text)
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
     WHERE e.run_id = p_run AND e.kind <> 'barrier' AND e.status IN ('ready','claimed');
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
    IF current_setting('transaction_isolation') <> 'read committed' THEN
      RAISE EXCEPTION 'g4r ready publication requires read committed' USING ERRCODE = '25000';
    END IF;
    PERFORM d.debt_id FROM v29_cordis.debts d
     WHERE d.run_id = p_run ORDER BY d.debt_id::text FOR UPDATE;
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

CREATE FUNCTION v29_cordis.g4_report_execution_debt(
  p_run uuid, p_effect uuid, p_outcome_digest text, p_evidence_ref text)
RETURNS bytea LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
#variable_conflict use_variable
DECLARE
  r v29_cordis.runs%ROWTYPE;
  e v29_cordis.effects%ROWTYPE;
  d v29_cordis.debts%ROWTYPE;
  v_principal text;
  v_outcome_digest text;
  v_debt_id uuid;
BEGIN
  IF NOT pg_has_role(session_user, 'v29_operator'::name, 'USAGE') THEN
    RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', false, 'disposition', 'invalid',
      'error', v29_cordis.g4_session_error('permission_denied', false)));
  END IF;
  v_principal := v29_cordis.principal_id(session_user)::text;
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    RAISE EXCEPTION 'g4r execution dispute requires read committed' USING ERRCODE = '25000';
  END IF;
  IF p_run IS NULL OR p_effect IS NULL OR p_outcome_digest IS NULL OR p_evidence_ref IS NULL
     OR p_outcome_digest !~ '^[0-9a-f]{64}$'
     OR length(p_evidence_ref) NOT BETWEEN 1 AND 128
     OR p_evidence_ref !~ '[^[:space:]]' THEN
    RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', false, 'disposition', 'invalid',
      'error', v29_cordis.g4_session_error('invalid_args', false)));
  END IF;

  SELECT * INTO r FROM v29_cordis.runs rr WHERE rr.run_id = p_run FOR UPDATE;
  IF NOT FOUND THEN
    RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', false, 'disposition', 'invalid',
      'error', v29_cordis.g4_session_error('not_found_or_denied', false)));
  END IF;
  IF r.ended_at IS NULL OR r.status <> 'terminal_success' THEN
    RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', false, 'disposition', 'stale',
      'error', v29_cordis.g4_session_error('invalid_state', true,
        jsonb_build_object('reason', 'run_not_terminal_success'))));
  END IF;
  IF r.terminal_digest IS NULL THEN
    RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', false, 'disposition', 'stale',
      'error', v29_cordis.g4_session_error('invalid_state', true,
        jsonb_build_object('reason', 'terminal_digest_missing'))));
  END IF;

  SELECT * INTO e FROM v29_cordis.effects ee
   WHERE ee.effect_id = p_effect AND ee.run_id = p_run
     AND ee.fiber_id = r.owner_fiber_id AND ee.episode_id = r.owner_episode_id;
  IF NOT FOUND THEN
    RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', false, 'disposition', 'invalid',
      'error', v29_cordis.g4_session_error('not_found_or_denied', false)));
  END IF;
  IF e.kind <> 'tool_call' OR e.status <> 'succeeded' THEN
    RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', false, 'disposition', 'stale',
      'error', v29_cordis.g4_session_error('invalid_state', true,
        jsonb_build_object('reason', 'effect_not_succeeded_tool_call'))));
  END IF;
  IF EXISTS(SELECT 1 FROM v29_cordis.effects ae
             WHERE ae.run_id = p_run AND ae.kind <> 'barrier' AND ae.status IN ('ready','claimed')) THEN
    RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', false, 'disposition', 'stale',
      'error', v29_cordis.g4_session_error('invalid_state', true,
        jsonb_build_object('reason', 'active_non_barrier_effects'))));
  END IF;
  IF EXISTS(SELECT 1 FROM v29_cordis.pins p
             WHERE p.consumer_run_id = p_run AND p.released_at IS NULL) THEN
    RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', false, 'disposition', 'stale',
      'error', v29_cordis.g4_session_error('invalid_state', true,
        jsonb_build_object('reason', 'live_run_pins'))));
  END IF;

  v_outcome_digest := encode(sha256(convert_to(v29_cordis.canonical_json(e.outcome), 'UTF8')), 'hex');
  IF e.outcome_digest IS DISTINCT FROM v_outcome_digest
     OR p_outcome_digest IS DISTINCT FROM v_outcome_digest THEN
    RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', false, 'disposition', 'conflict',
      'error', v29_cordis.g4_session_error('request_conflict', false)));
  END IF;

  v_debt_id := md5('v29.debt.execution_dispute.v1/' || p_effect::text)::uuid;
  SELECT * INTO d FROM v29_cordis.debts dd WHERE dd.debt_id = v_debt_id;
  IF FOUND THEN
    IF d.kind = 'execution' AND d.reason_code = 'execution_dispute_v1'
       AND d.principal = v_principal AND d.run_id = p_run AND d.effect_id = p_effect
       AND d.fiber_id = r.owner_fiber_id AND d.episode_id = r.owner_episode_id
       AND d.evidence_ref = p_evidence_ref AND d.external_obligation_id IS NULL THEN
      RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', true, 'disposition', 'replay',
        'run_id', to_jsonb(p_run), 'effect_id', to_jsonb(p_effect), 'debt_id', to_jsonb(v_debt_id)));
    END IF;
    RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', false, 'disposition', 'conflict',
      'error', v29_cordis.g4_session_error('request_conflict', false)));
  END IF;

  IF EXISTS(SELECT 1 FROM v29_cordis.successor_readiness sr
             WHERE sr.run_id = p_run AND sr.stage = 'ready_for_successor') THEN
    RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', false, 'disposition', 'stale',
      'error', v29_cordis.g4_session_error('invalid_state', false,
        jsonb_build_object('reason', 'ready_published'))));
  END IF;

  INSERT INTO v29_cordis.debts(debt_id, kind, state, principal, fiber_id, episode_id,
    run_id, effect_id, external_obligation_id, evidence_ref, reason_code,
    resolved_at, resolution_ref)
  VALUES (v_debt_id, 'execution', 'open', v_principal, r.owner_fiber_id, r.owner_episode_id,
    p_run, p_effect, NULL, p_evidence_ref, 'execution_dispute_v1', NULL, NULL);
  RETURN v29_cordis.respond(jsonb_build_object('v', 1, 'ok', true, 'disposition', 'committed',
    'run_id', to_jsonb(p_run), 'effect_id', to_jsonb(p_effect), 'debt_id', to_jsonb(v_debt_id)));
END $$;

ALTER FUNCTION v29_cordis.g4_barrier_blocking_debts(uuid) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.barrier_stage(uuid, text) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.g4_report_execution_debt(uuid, uuid, text, text) OWNER TO v29_cordis_executor;

REVOKE ALL ON FUNCTION v29_cordis.g4_barrier_blocking_debts(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.barrier_stage(uuid, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.g4_report_execution_debt(uuid, uuid, text, text) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION v29_cordis.barrier_stage(uuid, text) TO v29_runtime;
GRANT EXECUTE ON FUNCTION v29_cordis.g4_report_execution_debt(uuid, uuid, text, text) TO v29_operator;
-- v29-migration-step-end: 0013_runtime_successor_ready
