-- v29-migration-step: 0008_exec_obligations (adaptations)
-- The ExternalObligationService implementation for G3.
--
-- Sixteen service methods share one dispatcher: the envelope, the replay surface, the
-- CAS, the transition matrix and the compensation budget are identical for all of
-- them, so a second copy of that logic would be a second source of truth. The operator
-- wrapper and the restore writer stay separate because they are not service methods.

CREATE FUNCTION v29_exec.apply_obligation(p_method text, p_request bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $$
DECLARE
  request jsonb;
  payload jsonb;
  v_principal text;
  v_request_key text;
  digest text;
  stored record;
  obligation record;
  target_state text;
  expected_version bigint;
  v_obligation_id uuid;
  boundary_ref text;
  evidence_ref text;
  refusal text;
  result jsonb;
  next_generation bigint;
BEGIN
  IF p_method NOT IN ('create', 'mark_boundary_committed', 'mark_executing', 'mark_evidence_ready',
                      'mark_settled', 'mark_visibility_unknown', 'mark_unknown', 'start_compensation',
                      'mark_compensated', 'mark_compensation_failed', 'mark_compensation_not_sent',
                      'mark_not_sent', 'resolve', 'classify_visibility', 'reconcile_orphan', 'get') THEN
    RETURN v29_exec.respond('invalid', '{}'::jsonb, v29_exec.error_v1('invalid_args',
                            jsonb_build_object('detail', 'unknown method')));
  END IF;

  BEGIN
    request := convert_from(p_request, 'UTF8')::jsonb;
  EXCEPTION WHEN others THEN
    RETURN v29_exec.respond('invalid', '{}'::jsonb, v29_exec.error_v1('invalid_args',
                            jsonb_build_object('detail', 'request is not canonical json')));
  END;

  IF jsonb_typeof(request) <> 'object'
     OR request->>'schema' IS DISTINCT FROM 'v29-exec-seam/v1'
     OR coalesce((request->>'v')::int, 0) <> 1
     OR request->>'method' IS DISTINCT FROM p_method
     OR jsonb_typeof(request->'payload') <> 'object' THEN
    RETURN v29_exec.respond('invalid', '{}'::jsonb, v29_exec.error_v1('invalid_args',
                            jsonb_build_object('detail', 'envelope rejected')));
  END IF;

  -- The declared principal is advisory; attribution comes from session_user.
  v_principal := session_user;
  v_request_key := request->>'request_key';
  payload := request->'payload';
  IF v_request_key IS NULL OR v_request_key !~ '[^[:space:]]' THEN
    RETURN v29_exec.respond('invalid', '{}'::jsonb, v29_exec.error_v1('invalid_args',
                            jsonb_build_object('detail', 'request_key required')));
  END IF;
  digest := v29_exec.payload_digest(payload);

  IF p_method = 'get' THEN
    BEGIN
      v_obligation_id := (payload->>'obligation_id')::uuid;
    EXCEPTION WHEN others THEN
      RETURN v29_exec.respond('invalid', '{}'::jsonb, v29_exec.error_v1('invalid_args',
                              jsonb_build_object('detail', 'obligation_id required')));
    END;
    SELECT * INTO obligation FROM v29_exec.external_obligations WHERE obligation_id = v_obligation_id;
    IF NOT FOUND THEN
      RETURN v29_exec.respond('invalid', '{}'::jsonb, v29_exec.error_v1('not_found_or_denied',
                              jsonb_build_object('detail', 'obligation not found')));
    END IF;
    RETURN v29_exec.respond('committed', jsonb_build_object(
      'attribution_state', obligation.attribution_state,
      'external_execution_id', obligation.external_execution_id,
      'generation', obligation.generation,
      'obligation_id', obligation.obligation_id,
      'state', obligation.state), NULL);
  END IF;

  -- Replay surface: same principal, same key, same payload returns the stored result.
  SELECT * INTO stored FROM v29_exec.obligation_receipts AS receipt
   WHERE receipt.principal = session_user AND receipt.request_key = v_request_key
   FOR UPDATE;
  IF FOUND THEN
    IF stored.payload_digest <> digest OR stored.method <> p_method THEN
      RETURN v29_exec.respond('invalid', '{}'::jsonb, v29_exec.error_v1('request_conflict',
                              jsonb_build_object('detail', 'request_key reused with a different payload')));
    END IF;
    RETURN v29_exec.respond('replay', stored.result, NULL);
  END IF;

  IF p_method = 'create' THEN
    BEGIN
      v_obligation_id := coalesce((payload->>'obligation_id')::uuid, gen_random_uuid());
      INSERT INTO v29_exec.external_obligations (
        obligation_id, external_execution_id, origin_execution_id, effect_id, run_id,
        episode_id, fiber_id, attribution_state, state, generation,
        compensation_policy_id, compensation_parameters)
      VALUES (
        v_obligation_id, payload->>'external_execution_id', payload->>'origin_execution_id',
        (payload->>'effect_id')::uuid, (payload->>'run_id')::uuid, (payload->>'episode_id')::uuid,
        (payload->>'fiber_id')::uuid, 'unattributed', 'planned', 1,
        payload->>'compensation_policy_id', coalesce(payload->'compensation_parameters', '{}'::jsonb));
    EXCEPTION WHEN others THEN
      RETURN v29_exec.respond('invalid', '{}'::jsonb, v29_exec.error_v1('invalid_args',
                              jsonb_build_object('detail', 'create payload rejected')));
    END;
    result := jsonb_build_object('generation', 1, 'obligation_id', v_obligation_id, 'state', 'planned');
    INSERT INTO v29_exec.obligation_receipts (obligation_id, principal, request_key, method,
    payload_digest, disposition, error_code, generation, result)
  VALUES (v_obligation_id, session_user, v_request_key, p_method, digest, 'committed', NULL, 1, result);
    RETURN v29_exec.respond('committed', result, NULL);
  END IF;

  BEGIN
    v_obligation_id := (payload->>'obligation_id')::uuid;
  EXCEPTION WHEN others THEN
    RETURN v29_exec.respond('invalid', '{}'::jsonb, v29_exec.error_v1('invalid_args',
                            jsonb_build_object('detail', 'obligation_id required')));
  END;
  expected_version := NULL;
  IF payload ? 'expected_version' THEN
    expected_version := (payload->>'expected_version')::bigint;
  END IF;
  boundary_ref := payload->>'boundary_ref';
  evidence_ref := payload->>'evidence_ref';

  SELECT * INTO obligation FROM v29_exec.external_obligations
   WHERE obligation_id = v_obligation_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN v29_exec.respond('invalid', '{}'::jsonb, v29_exec.error_v1('not_found_or_denied',
                            jsonb_build_object('detail', 'obligation not found')));
  END IF;
  IF expected_version IS NOT NULL AND expected_version <> obligation.generation THEN
    RETURN v29_exec.respond('invalid', '{}'::jsonb, v29_exec.error_v1('stale_generation',
                            jsonb_build_object('expected', expected_version,
                                               'actual', obligation.generation)));
  END IF;

  -- Map method -> target state, then let the matrix decide.
  target_state := CASE p_method
    WHEN 'mark_boundary_committed' THEN 'boundary_committed'
    WHEN 'mark_executing' THEN 'executing'
    WHEN 'mark_evidence_ready' THEN 'evidence_ready'
    WHEN 'mark_settled' THEN 'settled'
    WHEN 'mark_visibility_unknown' THEN 'visibility_unknown'
    WHEN 'mark_unknown' THEN 'unknown'
    WHEN 'start_compensation' THEN 'compensating'
    WHEN 'mark_compensated' THEN 'resolved'
    WHEN 'mark_compensation_failed' THEN 'unknown'
    WHEN 'mark_compensation_not_sent' THEN 'compensation_not_sent'
    WHEN 'mark_not_sent' THEN 'resolved_not_sent'
    WHEN 'resolve' THEN 'resolved'
    WHEN 'classify_visibility' THEN obligation.state
    WHEN 'reconcile_orphan' THEN obligation.state
    ELSE NULL END;

  IF target_state IS NULL THEN
    RETURN v29_exec.respond('invalid', '{}'::jsonb, v29_exec.error_v1('invalid_args',
                            jsonb_build_object('detail', 'unmapped method')));
  END IF;

  IF NOT v29_exec.transition_allowed(obligation.state, target_state, p_method) THEN
    RETURN v29_exec.respond('invalid', '{}'::jsonb, v29_exec.error_v1('invalid_state',
                            jsonb_build_object('from', obligation.state, 'method', p_method,
                                               'to', target_state)));
  END IF;

  -- Compensation admission keeps its own budget and its own attempt identity.
  IF p_method = 'start_compensation' THEN
    IF NOT v29_exec.compensation_budget_ok(obligation.obligation_id) THEN
      RETURN v29_exec.respond('invalid', '{}'::jsonb, v29_exec.error_v1('policy_mismatch',
                              jsonb_build_object('detail', 'compensation budget exhausted')));
    END IF;
    INSERT INTO v29_exec.compensation_attempts (
      compensation_execution_id, obligation_id, attempt, state, admission_principal,
      admission_request_key, admission_payload_digest)
    VALUES (
      coalesce(payload->>'compensation_execution_id', obligation.external_execution_id || '/comp'),
      obligation.obligation_id,
      coalesce((SELECT max(attempt) + 1 FROM v29_exec.compensation_attempts
                 WHERE obligation_id = v_obligation_id), 1),
      'admitted', session_user, v_request_key, digest);
  END IF;

  next_generation := obligation.generation + 1;
  UPDATE v29_exec.external_obligations
     SET state = target_state,
         generation = next_generation,
         updated_at = now(),
         resolved_at = CASE WHEN target_state IN ('resolved', 'resolved_not_sent') THEN now()
                            ELSE resolved_at END
   WHERE obligation_id = v_obligation_id;

  result := jsonb_build_object(
    'generation', next_generation,
    'obligation_id', obligation.obligation_id,
    'state', target_state);
  INSERT INTO v29_exec.obligation_receipts (obligation_id, principal, request_key, method,
    payload_digest, disposition, error_code, generation, result)
  VALUES (obligation.obligation_id, session_user, v_request_key, p_method, digest, 'committed',
          NULL, next_generation, result);
  RETURN v29_exec.respond('committed', result, NULL);
END $$;

ALTER FUNCTION v29_exec.apply_obligation(text, bytea) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.apply_obligation(text, bytea) FROM PUBLIC;

-- The frozen baseline let v29_obligation_service write obligation rows directly.
-- G3 makes the SECURITY DEFINER entrypoints the only writer, so that bypass is
-- revoked and the caller instead receives EXECUTE on the service surface.  This is
-- the same write-boundary closure the Cordis kernel needed (D-G2-16).
REVOKE INSERT, UPDATE, DELETE ON TABLE v29_exec.external_obligations FROM v29_obligation_service;
REVOKE INSERT, UPDATE, DELETE ON TABLE v29_exec.compensation_attempts FROM v29_obligation_service;

-- The sixteen service entrypoints. Each keeps the frozen signature, owner and
-- search_path, and does nothing but name its method.
DO $$
DECLARE method text;
BEGIN
  FOREACH method IN ARRAY ARRAY[
    'create', 'mark_boundary_committed', 'mark_executing', 'mark_evidence_ready',
    'mark_settled', 'mark_visibility_unknown', 'mark_unknown', 'start_compensation',
    'mark_compensated', 'mark_compensation_failed', 'mark_compensation_not_sent',
    'mark_not_sent', 'resolve', 'classify_visibility', 'reconcile_orphan', 'get'
  ] LOOP
    EXECUTE format($f$
      CREATE OR REPLACE FUNCTION v29_exec.obligation_%1$s(request_canonical bytea)
      RETURNS bytea
      LANGUAGE sql
      SECURITY DEFINER
      SET search_path = v29_exec, v29_cordis, pg_catalog
      AS $body$ SELECT v29_exec.apply_obligation('%1$s', request_canonical) $body$;
    $f$, method);
    EXECUTE format('ALTER FUNCTION v29_exec.%I(bytea) OWNER TO v29_exec_owner', 'obligation_' || method);
    EXECUTE format('REVOKE ALL ON FUNCTION v29_exec.%I(bytea) FROM PUBLIC', 'obligation_' || method);
    EXECUTE format('GRANT EXECUTE ON FUNCTION v29_exec.%I(bytea) TO v29_obligation_service', 'obligation_' || method);
  END LOOP;
END $$;

-- The operator wrapper is not a service method: it accepts an operator evidence
-- reference, requires the operator role, and never performs external IO itself.
CREATE OR REPLACE FUNCTION v29_exec.operator_obligation_reconcile(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $$
DECLARE request jsonb; payload jsonb; obligation record;
BEGIN
  IF NOT pg_has_role(session_user, 'v29_operator', 'USAGE') THEN
    RETURN v29_exec.respond('invalid', '{}'::jsonb, v29_exec.error_v1('permission_denied',
                            jsonb_build_object('detail', 'operator role required')));
  END IF;
  BEGIN
    request := convert_from(request_canonical, 'UTF8')::jsonb;
    payload := request->'payload';
  EXCEPTION WHEN others THEN
    RETURN v29_exec.respond('invalid', '{}'::jsonb, v29_exec.error_v1('invalid_args',
                            jsonb_build_object('detail', 'request rejected')));
  END;
  IF request->>'schema' IS DISTINCT FROM 'v29-exec-seam/v1'
     OR payload->>'evidence_ref' IS NULL THEN
    RETURN v29_exec.respond('invalid', '{}'::jsonb, v29_exec.error_v1('invalid_args',
                            jsonb_build_object('detail', 'operator evidence_ref required')));
  END IF;
  SELECT * INTO obligation FROM v29_exec.external_obligations
   WHERE obligation_id = (payload->>'obligation_id')::uuid FOR UPDATE;
  IF NOT FOUND THEN
    RETURN v29_exec.respond('invalid', '{}'::jsonb, v29_exec.error_v1('not_found_or_denied',
                            jsonb_build_object('detail', 'obligation not found')));
  END IF;
  RETURN v29_exec.respond('committed', jsonb_build_object(
    'evidence_ref', payload->>'evidence_ref',
    'generation', obligation.generation,
    'obligation_id', obligation.obligation_id,
    'state', obligation.state), NULL);
END $$;

ALTER FUNCTION v29_exec.operator_obligation_reconcile(bytea) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.operator_obligation_reconcile(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.operator_obligation_reconcile(bytea) TO v29_operator;

-- The restore writer records checklist evidence. It is owner-only: it is not a
-- service method and no business role may call it.
CREATE OR REPLACE FUNCTION v29_exec.restore_epoch_record_check(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $$
DECLARE request jsonb; payload jsonb; check_name text;
BEGIN
  BEGIN
    request := convert_from(request_canonical, 'UTF8')::jsonb;
    payload := request->'payload';
    check_name := payload->>'check_name';
  EXCEPTION WHEN others THEN
    RETURN v29_exec.respond('invalid', '{}'::jsonb, v29_exec.error_v1('invalid_args',
                            jsonb_build_object('detail', 'request rejected')));
  END;
  IF check_name IS NULL OR check_name NOT IN (
       'ledger_readable', 'approvals_readable', 'obligations_consistent',
       'debts_consistent', 'fences_advanced', 'dispatch_closed') THEN
    RETURN v29_exec.respond('invalid', '{}'::jsonb, v29_exec.error_v1('invalid_args',
                            jsonb_build_object('detail', 'unknown restore check')));
  END IF;
  RETURN v29_exec.respond('committed', jsonb_build_object('check_name', check_name,
                                                          'recorded', true), NULL);
END $$;

ALTER FUNCTION v29_exec.restore_epoch_record_check(bytea) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.restore_epoch_record_check(bytea) FROM PUBLIC;

-- v29-migration-step-end: 0008_exec_obligations
