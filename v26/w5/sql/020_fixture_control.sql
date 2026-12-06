-- v26 W5 Lane A fixture-control surface.  These SECURITY DEFINER functions
-- are the only way the fixture role can seed scratch rows.  They are not
-- runtime lifecycle writes and must be labelled fixture_injected by consumers.

SET ROLE w5_catalog_owner;

CREATE FUNCTION w5spike.w5fx_seed_episode(
  p_fiber_id text,
  p_episode_id text,
  p_lifecycle_state text,
  p_retire_requested boolean,
  p_inverse_intake_sealed boolean,
  p_committed_view_digest text,
  p_episode_version bigint
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
  IF session_user <> 'w5_fixture' THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','reason','w5_fixture session required');
  END IF;
  INSERT INTO w5spike.episode (
    fiber_id, episode_id, lifecycle_state, retire_requested, inverse_intake_sealed,
    committed_view_digest, episode_version
  ) VALUES (
    p_fiber_id, p_episode_id, p_lifecycle_state, p_retire_requested, p_inverse_intake_sealed,
    p_committed_view_digest, p_episode_version
  );
  INSERT INTO w5spike.w5_fixture_lifecycle_progress (fiber_id, episode_id, last_consumed_seq, close_state)
  VALUES (p_fiber_id, p_episode_id, 0, 'open');
  RETURN jsonb_build_object('outcome','fixture_written','fixture','episode');
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5fx_seed_episode(text,text,text,boolean,boolean,text,bigint) FROM PUBLIC;

CREATE FUNCTION w5spike.w5fx_update_episode(
  p_fiber_id text,
  p_episode_id text,
  p_lifecycle_state text,
  p_retire_requested boolean,
  p_inverse_intake_sealed boolean
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
  IF session_user <> 'w5_fixture' THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','reason','w5_fixture session required');
  END IF;
  UPDATE w5spike.episode
  SET lifecycle_state = p_lifecycle_state,
      retire_requested = p_retire_requested,
      inverse_intake_sealed = p_inverse_intake_sealed
  WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome','MISSING','fixture','episode');
  END IF;
  RETURN jsonb_build_object('outcome','fixture_written','fixture','episode_update');
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5fx_update_episode(text,text,text,boolean,boolean) FROM PUBLIC;

CREATE FUNCTION w5spike.w5fx_write_target(
  p_target_key text,
  p_owner_effect_id text,
  p_owner_effect_version bigint,
  p_payload_state jsonb,
  p_target_version bigint
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
  IF session_user <> 'w5_fixture' THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','reason','w5_fixture session required');
  END IF;
  INSERT INTO w5spike.effect_target (
    target_key, owner_effect_id, owner_effect_version, payload_state, target_version
  ) VALUES (
    p_target_key, p_owner_effect_id, p_owner_effect_version, p_payload_state, p_target_version
  );
  RETURN jsonb_build_object('outcome','fixture_written','fixture','effect_target');
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5fx_write_target(text,text,bigint,jsonb,bigint) FROM PUBLIC;

CREATE FUNCTION w5spike.w5fx_update_target(
  p_target_key text,
  p_owner_effect_id text,
  p_owner_effect_version bigint,
  p_payload_state jsonb,
  p_target_version bigint
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
  IF session_user <> 'w5_fixture' THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','reason','w5_fixture session required');
  END IF;
  UPDATE w5spike.effect_target
  SET owner_effect_id = p_owner_effect_id,
      owner_effect_version = p_owner_effect_version,
      payload_state = p_payload_state,
      target_version = p_target_version
  WHERE target_key = p_target_key;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome','MISSING','fixture','effect_target');
  END IF;
  RETURN jsonb_build_object('outcome','fixture_written','fixture','effect_target_update');
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5fx_update_target(text,text,bigint,jsonb,bigint) FROM PUBLIC;

CREATE FUNCTION w5spike.w5fx_delete_target(p_target_key text) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
  IF session_user <> 'w5_fixture' THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','reason','w5_fixture session required');
  END IF;
  DELETE FROM w5spike.effect_target WHERE target_key = p_target_key;
  RETURN jsonb_build_object('outcome','fixture_written','fixture','effect_target_delete','existed',FOUND);
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5fx_delete_target(text) FROM PUBLIC;

CREATE FUNCTION w5spike.w5fx_write_inverse(
  p_fiber_id text,
  p_episode_id text,
  p_seq bigint,
  p_effect_id text,
  p_effect_version bigint,
  p_input_hash text,
  p_descriptor_digest text,
  p_target_keys jsonb,
  p_observed_domain_digest text,
  p_restore_state jsonb,
  p_inverse_kind text DEFAULT 'pg_native_restore'
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
  IF session_user <> 'w5_fixture' THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','reason','w5_fixture session required');
  END IF;
  INSERT INTO w5spike.inverse_ledger (
    fiber_id, episode_id, seq, effect_id, effect_version, input_hash, descriptor_digest,
    inverse_kind, status, target_keys, observed_domain_digest, restore_state
  ) VALUES (
    p_fiber_id, p_episode_id, p_seq, p_effect_id, p_effect_version, p_input_hash, p_descriptor_digest,
    p_inverse_kind, 'pending', p_target_keys, p_observed_domain_digest, p_restore_state
  );
  RETURN jsonb_build_object('outcome','fixture_written','fixture','inverse_ledger');
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5fx_write_inverse(text,text,bigint,text,bigint,text,text,jsonb,text,jsonb,text) FROM PUBLIC;

CREATE FUNCTION w5spike.w5fx_update_inverse_status(
  p_fiber_id text,
  p_episode_id text,
  p_seq bigint,
  p_status text,
  p_failure_code text,
  p_diagnostic jsonb,
  p_consumed_receipt_id text
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
  IF session_user <> 'w5_fixture' THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','reason','w5_fixture session required');
  END IF;
  UPDATE w5spike.inverse_ledger
  SET status = p_status,
      failure_code = p_failure_code,
      diagnostic = COALESCE(p_diagnostic, '{}'::jsonb),
      consumed_receipt_id = p_consumed_receipt_id
  WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id AND seq = p_seq;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome','MISSING','fixture','inverse_status');
  END IF;
  RETURN jsonb_build_object('outcome','fixture_written','fixture','inverse_status');
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5fx_update_inverse_status(text,text,bigint,text,text,jsonb,text) FROM PUBLIC;

CREATE FUNCTION w5spike.w5fx_write_acquire_intent(
  p_execution_id text,
  p_attempt integer,
  p_fiber_id text,
  p_episode_id text,
  p_idempotency_key text,
  p_input_hash text,
  p_fencing_token bigint,
  p_settlement_status text,
  p_evidence jsonb
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
  IF session_user <> 'w5_fixture' THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','reason','w5_fixture session required');
  END IF;
  INSERT INTO w5spike.acquire_intent (
    execution_id, attempt, fiber_id, episode_id, idempotency_key, input_hash,
    fencing_token, settlement_status, evidence
  ) VALUES (
    p_execution_id, p_attempt, p_fiber_id, p_episode_id, p_idempotency_key, p_input_hash,
    p_fencing_token, p_settlement_status, COALESCE(p_evidence, '{}'::jsonb)
  );
  RETURN jsonb_build_object('outcome','fixture_written','fixture','acquire_intent','evidence_origin','fixture_injected');
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5fx_write_acquire_intent(text,integer,text,text,text,text,bigint,text,jsonb) FROM PUBLIC;

CREATE FUNCTION w5spike.w5fx_write_compensation_intent(
  p_execution_id text,
  p_attempt integer,
  p_fiber_id text,
  p_episode_id text,
  p_inverse_seq bigint,
  p_idempotency_key text,
  p_input_hash text,
  p_fencing_token bigint,
  p_compensation_status text,
  p_evidence jsonb
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
  IF session_user <> 'w5_fixture' THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','reason','w5_fixture session required');
  END IF;
  INSERT INTO w5spike.compensation_intent (
    execution_id, attempt, fiber_id, episode_id, inverse_seq, idempotency_key, input_hash,
    fencing_token, compensation_status, evidence
  ) VALUES (
    p_execution_id, p_attempt, p_fiber_id, p_episode_id, p_inverse_seq, p_idempotency_key, p_input_hash,
    p_fencing_token, p_compensation_status, COALESCE(p_evidence, '{}'::jsonb)
  );
  RETURN jsonb_build_object('outcome','fixture_written','fixture','compensation_intent','evidence_origin','fixture_injected');
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5fx_write_compensation_intent(text,integer,text,text,bigint,text,text,bigint,text,jsonb) FROM PUBLIC;

CREATE FUNCTION w5spike.w5fx_write_compensation_debt(
  p_fiber_id text,
  p_episode_id text,
  p_inverse_seq bigint,
  p_debt_kind text,
  p_status text,
  p_detail jsonb
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
  IF session_user <> 'w5_fixture' THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','reason','w5_fixture session required');
  END IF;
  INSERT INTO w5spike.compensation_debt (
    fiber_id, episode_id, inverse_seq, debt_kind, status, detail
  ) VALUES (
    p_fiber_id, p_episode_id, p_inverse_seq, p_debt_kind, p_status, COALESCE(p_detail, '{}'::jsonb)
  );
  RETURN jsonb_build_object('outcome','fixture_written','fixture','compensation_debt','evidence_origin','fixture_injected');
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5fx_write_compensation_debt(text,text,bigint,text,text,jsonb) FROM PUBLIC;

CREATE FUNCTION w5spike.w5fx_write_pinc_rely(
  p_consumer_fiber text,
  p_consumer_episode text,
  p_key text,
  p_provider_fiber text,
  p_provider_episode text,
  p_pin_id text,
  p_contract_digest text,
  p_relied boolean,
  p_status text,
  p_pinned_payload jsonb,
  p_pinned_committed_view_digest text
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
  IF session_user <> 'w5_fixture' THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','reason','w5_fixture session required');
  END IF;
  INSERT INTO w5spike.w5_fixture_pinc_rely (
    consumer_fiber, consumer_episode, key, provider_fiber, provider_episode,
    pin_id, contract_digest, relied, status, pinned_payload, pinned_committed_view_digest
  ) VALUES (
    p_consumer_fiber, p_consumer_episode, p_key, p_provider_fiber, p_provider_episode,
    p_pin_id, p_contract_digest, p_relied, p_status, p_pinned_payload, p_pinned_committed_view_digest
  );
  RETURN jsonb_build_object('outcome','fixture_written','fixture','pinc_rely','evidence_origin','fixture_injected');
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5fx_write_pinc_rely(text,text,text,text,text,text,text,boolean,text,jsonb,text) FROM PUBLIC;

CREATE FUNCTION w5spike.w5fx_set_pinc_relied(
  p_pin_id text,
  p_relied boolean,
  p_status text
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
  IF session_user <> 'w5_fixture' THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','reason','w5_fixture session required');
  END IF;
  UPDATE w5spike.w5_fixture_pinc_rely
  SET relied = p_relied,
      status = p_status
  WHERE pin_id = p_pin_id;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome','MISSING','fixture','pinc_rely');
  END IF;
  RETURN jsonb_build_object('outcome','fixture_written','fixture','pinc_rely_update');
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5fx_set_pinc_relied(text,boolean,text) FROM PUBLIC;

CREATE FUNCTION w5spike.w5fx_write_step_checkpoint(
  p_step_id text,
  p_consumer_fiber text,
  p_consumer_episode text,
  p_pin_id text,
  p_state text
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
  IF session_user <> 'w5_fixture' THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','reason','w5_fixture session required');
  END IF;
  INSERT INTO w5spike.w5_fixture_step_checkpoint (step_id, consumer_fiber, consumer_episode, pin_id, state)
  VALUES (p_step_id, p_consumer_fiber, p_consumer_episode, p_pin_id, p_state);
  RETURN jsonb_build_object('outcome','fixture_written','fixture','step_checkpoint','evidence_origin','fixture_injected');
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5fx_write_step_checkpoint(text,text,text,text,text) FROM PUBLIC;


CREATE FUNCTION w5spike.w5fx_set_episode_fence(
  p_fiber_id text,
  p_episode_id text,
  p_current_fencing_token bigint
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
  IF session_user <> 'w5_fixture' THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','reason','w5_fixture session required');
  END IF;
  UPDATE w5spike.episode
  SET current_fencing_token = p_current_fencing_token
  WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome','MISSING','fixture','episode_fence');
  END IF;
  RETURN jsonb_build_object('outcome','fixture_written','fixture','episode_fence','evidence_origin','fixture_injected');
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5fx_set_episode_fence(text,text,bigint) FROM PUBLIC;

CREATE FUNCTION w5spike.w5fx_write_degraded_projection(
  p_fiber_id text,
  p_episode_id text,
  p_inverse_seq bigint,
  p_execution_id text,
  p_attempt integer,
  p_detail jsonb
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
  IF session_user <> 'w5_fixture' THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','reason','w5_fixture session required');
  END IF;
  INSERT INTO w5spike.compensation_degraded_projection (
    fiber_id, episode_id, inverse_seq, execution_id, attempt,
    degraded_kind, projection_only, evidence_origin, detail
  ) VALUES (
    p_fiber_id, p_episode_id, p_inverse_seq, p_execution_id, p_attempt,
    'compensated_unknown', true, 'fixture_injected', COALESCE(p_detail, '{}'::jsonb)
  );
  RETURN jsonb_build_object('outcome','fixture_written','fixture','compensation_degraded_projection','projection_only',true,'evidence_origin','fixture_injected');
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5fx_write_degraded_projection(text,text,bigint,text,integer,jsonb) FROM PUBLIC;

RESET ROLE;
