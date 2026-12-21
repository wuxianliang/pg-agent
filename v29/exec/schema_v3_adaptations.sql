-- v29-migration-step: 0010_exec_obligation_contract_v2 (adaptations)
-- Contract-v2 replacements for the eighteen same-signature entrypoints.  The
-- step-0008 implementation function remains present for lineage, but no v3
-- entrypoint calls it.

CREATE FUNCTION v29_exec.apply_obligation_v2(p_method text, p_request bytea)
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
  strict_error text;
  stored record;
  obligation record;
  target_state text;
  expected_version bigint;
  v_obligation_id uuid;
  result_obligation jsonb;
  receipt jsonb;
  committed_response bytea;
  replay_response bytea;
  next_generation bigint;
  comp_execution text;
  comp_attempt integer;
BEGIN
  IF p_method NOT IN ('create', 'mark_boundary_committed', 'mark_executing', 'mark_evidence_ready',
                      'mark_settled', 'mark_visibility_unknown', 'mark_unknown', 'start_compensation',
                      'mark_compensated', 'mark_compensation_failed', 'mark_compensation_not_sent',
                      'mark_not_sent', 'resolve', 'classify_visibility', 'reconcile_orphan', 'get') THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'unknown method');
  END IF;

  strict_error := v29_exec.strict_canonical_error(p_request);
  IF strict_error IS NOT NULL THEN
    RETURN v29_exec.refusal_v2('invalid_args', strict_error);
  END IF;
  BEGIN
    request := convert_from(p_request, 'UTF8')::jsonb;
  EXCEPTION WHEN others THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'malformed_json');
  END;

  IF jsonb_typeof(request) <> 'object'
     OR request->>'schema' IS DISTINCT FROM 'v29-exec-seam/v1'
     OR coalesce((request->>'v')::int, 0) <> 1
     OR request->>'method' IS DISTINCT FROM p_method
     OR jsonb_typeof(request->'payload') <> 'object' THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'envelope rejected');
  END IF;

  -- The declared principal is advisory; replay attribution binds session_user.
  v_principal := session_user;
  v_request_key := request->>'request_key';
  payload := request->'payload';
  IF v_request_key IS NULL OR v_request_key !~ '[^[:space:]]' THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'request_key required');
  END IF;
  digest := v29_exec.payload_digest_v2(payload);

  -- obligation_get is a read-only authoritative reread.  It does not occupy the
  -- request-key receipt identity and never writes obligation_receipts_v2; the
  -- same request_key therefore remains available to a later writing method.
  IF p_method = 'get' THEN
    BEGIN
      v_obligation_id := (payload->>'obligation_id')::uuid;
    EXCEPTION WHEN others THEN
      RETURN v29_exec.refusal_v2('invalid_args', 'obligation_id required');
    END;
    SELECT * INTO obligation FROM v29_exec.external_obligations WHERE obligation_id = v_obligation_id;
    IF NOT FOUND THEN
      RETURN v29_exec.refusal_v2('not_found_or_denied', 'obligation not found');
    END IF;
    result_obligation := jsonb_build_object(
      'attribution_state', obligation.attribution_state,
      'external_execution_id', obligation.external_execution_id,
      'generation', obligation.generation,
      'obligation_id', obligation.obligation_id,
      'state', obligation.state);
    RETURN v29_exec.response_v2('committed', result_obligation, NULL, NULL);
  END IF;

  -- Replay identity is (session_user, request_key, method, strict payload digest).
  -- The lookup happens before every domain write.  A mismatch is a comparison
  -- outcome, not a stored receipt disposition.
  PERFORM pg_advisory_xact_lock(hashtextextended(v_principal || chr(31) || v_request_key, 829051002));
  SELECT * INTO stored FROM v29_exec.obligation_receipts_v2 AS receipt_row
   WHERE receipt_row.principal = v_principal AND receipt_row.request_key = v_request_key
   FOR UPDATE;
  IF FOUND THEN
    IF stored.payload_digest <> digest OR stored.method <> p_method THEN
      RETURN v29_exec.response_v2('conflict', NULL, NULL,
        v29_exec.error_v2('request_conflict', 'request_key reused with a different method or payload'));
    END IF;
    RETURN stored.replay_response;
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
      RETURN v29_exec.refusal_v2('invalid_args', 'create payload rejected');
    END;
    next_generation := 1;
    result_obligation := jsonb_build_object(
      'generation', next_generation,
      'obligation_id', v_obligation_id,
      'state', 'planned');
  ELSE
    BEGIN
      v_obligation_id := (payload->>'obligation_id')::uuid;
    EXCEPTION WHEN others THEN
      RETURN v29_exec.refusal_v2('invalid_args', 'obligation_id required');
    END;
    expected_version := NULL;
    IF payload ? 'expected_version' THEN
      BEGIN
        expected_version := (payload->>'expected_version')::bigint;
      EXCEPTION WHEN others THEN
        RETURN v29_exec.refusal_v2('invalid_args', 'expected_version must be an integer');
      END;
    END IF;

    SELECT * INTO obligation FROM v29_exec.external_obligations
     WHERE obligation_id = v_obligation_id FOR UPDATE;
    IF NOT FOUND THEN
      RETURN v29_exec.refusal_v2('not_found_or_denied', 'obligation not found');
    END IF;
    IF expected_version IS NOT NULL AND expected_version <> obligation.generation THEN
      RETURN v29_exec.response_v2('stale', jsonb_build_object(
          'generation', obligation.generation,
          'obligation_id', obligation.obligation_id,
          'state', obligation.state), NULL,
        v29_exec.error_v2('stale_generation',
          'expected_version does not match the durable generation', true));
    END IF;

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
      RETURN v29_exec.refusal_v2('invalid_args', 'unmapped method');
    END IF;

    IF NOT v29_exec.transition_allowed(obligation.state, target_state, p_method) THEN
      RETURN v29_exec.response_v2('stale', jsonb_build_object(
          'generation', obligation.generation,
          'obligation_id', obligation.obligation_id,
          'state', obligation.state), NULL,
        v29_exec.error_v2('invalid_state', 'transition is not in the closed matrix'));
    END IF;

    IF p_method = 'start_compensation' THEN
      IF NOT v29_exec.compensation_budget_ok(obligation.obligation_id) THEN
        RETURN v29_exec.refusal_v2('policy_mismatch', 'compensation budget exhausted');
      END IF;
      comp_execution := coalesce(payload->>'compensation_execution_id', obligation.external_execution_id || '/comp');
      comp_attempt := coalesce((SELECT max(attempt) + 1 FROM v29_exec.compensation_attempts
                                 WHERE obligation_id = v_obligation_id), 1);
      INSERT INTO v29_exec.compensation_attempts (
        compensation_execution_id, obligation_id, attempt, state, admission_principal,
        admission_request_key, admission_payload_digest)
      VALUES (comp_execution, obligation.obligation_id, comp_attempt,
              'admitted', v_principal, v_request_key, digest);
    END IF;

    next_generation := obligation.generation + 1;
    UPDATE v29_exec.external_obligations
       SET state = target_state,
           generation = next_generation,
           updated_at = now(),
           resolved_at = CASE WHEN target_state IN ('resolved', 'resolved_not_sent') THEN now()
                              ELSE resolved_at END
     WHERE obligation_id = v_obligation_id;

    result_obligation := jsonb_build_object(
      'generation', next_generation,
      'obligation_id', obligation.obligation_id,
      'state', target_state);
  END IF;

  receipt := jsonb_build_object(
    'disposition', 'committed',
    'generation', next_generation,
    'method', p_method,
    'obligation_id', v_obligation_id,
    'payload_digest', digest,
    'principal', v_principal,
    'request_key', v_request_key);
  committed_response := v29_exec.response_v2('committed', result_obligation, receipt, NULL);
  replay_response := v29_exec.response_v2('replay', result_obligation, receipt, NULL);
  INSERT INTO v29_exec.obligation_receipts_v2 (
    principal, request_key, method, payload_digest, obligation_id, generation,
    receipt, replay_response)
  VALUES (v_principal, v_request_key, p_method, digest, v_obligation_id, next_generation,
          receipt, replay_response);
  RETURN committed_response;
END $$;

ALTER FUNCTION v29_exec.apply_obligation_v2(text, bytea) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.apply_obligation_v2(text, bytea) FROM PUBLIC;

-- The sixteen service entrypoints keep the frozen bytea signature, owner,
-- search_path and grants while delegating to the contract-v2 implementation.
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
      AS $body$ SELECT v29_exec.apply_obligation_v2('%1$s', request_canonical) $body$;
    $f$, method);
    EXECUTE format('ALTER FUNCTION v29_exec.%I(bytea) OWNER TO v29_exec_owner', 'obligation_' || method);
    EXECUTE format('REVOKE ALL ON FUNCTION v29_exec.%I(bytea) FROM PUBLIC', 'obligation_' || method);
    EXECUTE format('GRANT EXECUTE ON FUNCTION v29_exec.%I(bytea) TO v29_obligation_service', 'obligation_' || method);
  END LOOP;
END $$;

CREATE OR REPLACE FUNCTION v29_exec.operator_obligation_reconcile(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $$
DECLARE
  request jsonb;
  payload jsonb;
  obligation record;
  stored record;
  strict_error text;
  v_method text;
  v_key text;
  digest text;
  result_obligation jsonb;
  receipt jsonb;
  committed_response bytea;
  replay_response bytea;
BEGIN
  IF NOT pg_has_role(session_user, 'v29_operator', 'USAGE') THEN
    RETURN v29_exec.refusal_v2('permission_denied', 'operator role required');
  END IF;
  strict_error := v29_exec.strict_canonical_error(request_canonical);
  IF strict_error IS NOT NULL THEN
    RETURN v29_exec.refusal_v2('invalid_args', strict_error);
  END IF;
  BEGIN
    request := convert_from(request_canonical, 'UTF8')::jsonb;
    payload := request->'payload';
  EXCEPTION WHEN others THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'request rejected');
  END;
  v_method := request->>'method';
  IF request->>'schema' IS DISTINCT FROM 'v29-exec-seam/v1'
     OR coalesce((request->>'v')::int, 0) <> 1
     OR v_method NOT IN ('operator_reconcile', 'operator_obligation_reconcile')
     OR jsonb_typeof(payload) <> 'object'
     OR payload->>'evidence_ref' IS NULL THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'operator evidence_ref required');
  END IF;
  v_key := request->>'request_key';
  IF v_key IS NULL OR v_key !~ '[^[:space:]]' THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'request_key required');
  END IF;
  digest := v29_exec.payload_digest_v2(payload);
  PERFORM pg_advisory_xact_lock(hashtextextended(session_user || chr(31) || v_key, 829051002));
  SELECT * INTO stored FROM v29_exec.obligation_receipts_v2
   WHERE principal = session_user AND request_key = v_key FOR UPDATE;
  IF FOUND THEN
    IF stored.method <> v_method OR stored.payload_digest <> digest THEN
      RETURN v29_exec.response_v2('conflict', NULL, NULL,
        v29_exec.error_v2('request_conflict', 'request_key reused with a different method or payload'));
    END IF;
    RETURN stored.replay_response;
  END IF;
  BEGIN
    SELECT * INTO obligation FROM v29_exec.external_obligations
     WHERE obligation_id = (payload->>'obligation_id')::uuid FOR UPDATE;
  EXCEPTION WHEN others THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'obligation_id required');
  END;
  IF NOT FOUND THEN
    RETURN v29_exec.refusal_v2('not_found_or_denied', 'obligation not found');
  END IF;
  result_obligation := jsonb_build_object(
    'evidence_ref', payload->>'evidence_ref',
    'generation', obligation.generation,
    'obligation_id', obligation.obligation_id,
    'state', obligation.state);
  receipt := jsonb_build_object(
    'disposition', 'committed',
    'generation', obligation.generation,
    'method', v_method,
    'obligation_id', obligation.obligation_id,
    'payload_digest', digest,
    'principal', session_user,
    'request_key', v_key);
  committed_response := v29_exec.response_v2('committed', result_obligation, receipt, NULL);
  replay_response := v29_exec.response_v2('replay', result_obligation, receipt, NULL);
  INSERT INTO v29_exec.obligation_receipts_v2 (
    principal, request_key, method, payload_digest, obligation_id, generation,
    receipt, replay_response)
  VALUES (session_user, v_key, v_method, digest, obligation.obligation_id, obligation.generation,
          receipt, replay_response);
  RETURN committed_response;
END $$;

ALTER FUNCTION v29_exec.operator_obligation_reconcile(bytea) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.operator_obligation_reconcile(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.operator_obligation_reconcile(bytea) TO v29_operator;

CREATE OR REPLACE FUNCTION v29_exec.restore_epoch_record_check(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $$
DECLARE
  request jsonb;
  payload jsonb;
  stored record;
  strict_error text;
  v_method text;
  v_key text;
  digest text;
  check_name text;
  result_obligation jsonb;
  receipt jsonb;
  committed_response bytea;
  replay_response bytea;
BEGIN
  strict_error := v29_exec.strict_canonical_error(request_canonical);
  IF strict_error IS NOT NULL THEN
    RETURN v29_exec.refusal_v2('invalid_args', strict_error);
  END IF;
  BEGIN
    request := convert_from(request_canonical, 'UTF8')::jsonb;
    payload := request->'payload';
    check_name := payload->>'check_name';
  EXCEPTION WHEN others THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'request rejected');
  END;
  v_method := request->>'method';
  IF request->>'schema' IS DISTINCT FROM 'v29-exec-seam/v1'
     OR coalesce((request->>'v')::int, 0) <> 1
     OR v_method NOT IN ('restore', 'restore_epoch_record_check')
     OR jsonb_typeof(payload) <> 'object' THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'envelope rejected');
  END IF;
  IF check_name IS NULL OR check_name NOT IN (
       'ledger_readable', 'approvals_readable', 'obligations_consistent',
       'debts_consistent', 'fences_advanced', 'dispatch_closed') THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'unknown restore check');
  END IF;
  v_key := request->>'request_key';
  IF v_key IS NULL OR v_key !~ '[^[:space:]]' THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'request_key required');
  END IF;
  digest := v29_exec.payload_digest_v2(payload);
  PERFORM pg_advisory_xact_lock(hashtextextended(session_user || chr(31) || v_key, 829051002));
  SELECT * INTO stored FROM v29_exec.obligation_receipts_v2
   WHERE principal = session_user AND request_key = v_key FOR UPDATE;
  IF FOUND THEN
    IF stored.method <> v_method OR stored.payload_digest <> digest THEN
      RETURN v29_exec.response_v2('conflict', NULL, NULL,
        v29_exec.error_v2('request_conflict', 'request_key reused with a different method or payload'));
    END IF;
    RETURN stored.replay_response;
  END IF;
  result_obligation := jsonb_build_object('check_name', check_name, 'recorded', true);
  receipt := jsonb_build_object(
    'disposition', 'committed',
    'method', v_method,
    'payload_digest', digest,
    'principal', session_user,
    'request_key', v_key);
  committed_response := v29_exec.response_v2('committed', result_obligation, receipt, NULL);
  replay_response := v29_exec.response_v2('replay', result_obligation, receipt, NULL);
  INSERT INTO v29_exec.obligation_receipts_v2 (
    principal, request_key, method, payload_digest, obligation_id, generation,
    receipt, replay_response)
  VALUES (session_user, v_key, v_method, digest, NULL, NULL, receipt, replay_response);
  RETURN committed_response;
END $$;

ALTER FUNCTION v29_exec.restore_epoch_record_check(bytea) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.restore_epoch_record_check(bytea) FROM PUBLIC;

-- v29-migration-step-end: 0010_exec_obligation_contract_v2
