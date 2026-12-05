-- v26 W4 spike-only fixture/corruption control functions.  These are not
-- runtime entrypoints.  The closed set is exactly the fixture_signatures map in
-- the coordinator manifest; EXECUTE is granted only to w4_fixture in
-- 050_grants.sql.  Runtime code must not call w4probe_lock_row.

SET ROLE w4_catalog_owner;

CREATE FUNCTION w4spike.w4fx_write_inverse_row(
  p_fiber_id text,
  p_episode_id text,
  p_seq bigint,
  p_effect_id text,
  p_effect_version bigint,
  p_target_key text,
  p_observed_domain text,
  p_input_hash text,
  p_descriptor_digest text,
  p_descriptor_version bigint,
  p_before_owner_effect_id text,
  p_before_owner_effect_version bigint,
  p_before_state jsonb,
  p_inverse_kind text,
  p_status text,
  p_failure_code text,
  p_diagnostic jsonb,
  p_consumed_receipt_id text
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = w4spike, pg_catalog
AS $$
BEGIN
  INSERT INTO w4spike.inverse_ledger (
    fiber_id, episode_id, seq, effect_id, effect_version, target_key,
    observed_domain, input_hash, descriptor_digest, descriptor_version,
    before_owner_effect_id, before_owner_effect_version, before_state,
    inverse_kind, status, failure_code, diagnostic, consumed_receipt_id
  ) VALUES (
    p_fiber_id, p_episode_id, p_seq, p_effect_id, p_effect_version, p_target_key,
    p_observed_domain, p_input_hash, p_descriptor_digest, p_descriptor_version,
    p_before_owner_effect_id, p_before_owner_effect_version, p_before_state,
    p_inverse_kind, p_status, p_failure_code, COALESCE(p_diagnostic, '{}'::jsonb), p_consumed_receipt_id
  )
  ON CONFLICT (fiber_id, episode_id, seq) DO UPDATE
  SET effect_id = EXCLUDED.effect_id,
      effect_version = EXCLUDED.effect_version,
      target_key = EXCLUDED.target_key,
      observed_domain = EXCLUDED.observed_domain,
      input_hash = EXCLUDED.input_hash,
      descriptor_digest = EXCLUDED.descriptor_digest,
      descriptor_version = EXCLUDED.descriptor_version,
      before_owner_effect_id = EXCLUDED.before_owner_effect_id,
      before_owner_effect_version = EXCLUDED.before_owner_effect_version,
      before_state = EXCLUDED.before_state,
      inverse_kind = EXCLUDED.inverse_kind,
      status = EXCLUDED.status,
      failure_code = EXCLUDED.failure_code,
      diagnostic = EXCLUDED.diagnostic,
      consumed_receipt_id = EXCLUDED.consumed_receipt_id;

  RETURN jsonb_build_object(
    'outcome','fixture_control_success',
    'operation','write_inverse_row',
    'write_summary',jsonb_build_object('inverse_ledger_upserted',1),
    'diagnostic',jsonb_build_object('fiber_id',p_fiber_id,'episode_id',p_episode_id,'seq',p_seq::text,'status',p_status)
  );
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4fx_write_inverse_row(text,text,bigint,text,bigint,text,text,text,text,bigint,text,bigint,jsonb,text,text,text,jsonb,text) FROM PUBLIC;

CREATE FUNCTION w4spike.w4fx_update_inverse_status(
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
SET search_path = w4spike, pg_catalog
AS $$
DECLARE
  v_rows bigint;
BEGIN
  UPDATE w4spike.inverse_ledger
  SET status = p_status,
      failure_code = p_failure_code,
      diagnostic = COALESCE(p_diagnostic, '{}'::jsonb),
      consumed_receipt_id = p_consumed_receipt_id
  WHERE fiber_id = p_fiber_id
    AND episode_id = p_episode_id
    AND seq = p_seq;
  GET DIAGNOSTICS v_rows = ROW_COUNT;
  RETURN jsonb_build_object(
    'outcome','fixture_control_success',
    'operation','update_inverse_status',
    'write_summary',jsonb_build_object('inverse_ledger_updated',v_rows),
    'diagnostic',jsonb_build_object('fiber_id',p_fiber_id,'episode_id',p_episode_id,'seq',p_seq::text,'status',p_status,'row_count',v_rows::text)
  );
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4fx_update_inverse_status(text,text,bigint,text,text,jsonb,text) FROM PUBLIC;

CREATE FUNCTION w4spike.w4fx_write_effect_target(
  p_target_key text,
  p_observed_domain text,
  p_owner_effect_id text,
  p_owner_effect_version bigint,
  p_payload_state jsonb,
  p_target_version bigint
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = w4spike, pg_catalog
AS $$
BEGIN
  INSERT INTO w4spike.effect_target (
    target_key, observed_domain, owner_effect_id, owner_effect_version,
    payload_state, target_version
  ) VALUES (
    p_target_key, p_observed_domain, p_owner_effect_id, p_owner_effect_version,
    COALESCE(p_payload_state, '{}'::jsonb), p_target_version
  )
  ON CONFLICT (target_key) DO UPDATE
  SET observed_domain = EXCLUDED.observed_domain,
      owner_effect_id = EXCLUDED.owner_effect_id,
      owner_effect_version = EXCLUDED.owner_effect_version,
      payload_state = EXCLUDED.payload_state,
      target_version = EXCLUDED.target_version;

  RETURN jsonb_build_object(
    'outcome','fixture_control_success',
    'operation','write_effect_target',
    'write_summary',jsonb_build_object('effect_target_upserted',1),
    'diagnostic',jsonb_build_object('target_key',p_target_key,'owner_effect_id',p_owner_effect_id,'owner_effect_version',p_owner_effect_version::text,'target_version',p_target_version::text)
  );
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4fx_write_effect_target(text,text,text,bigint,jsonb,bigint) FROM PUBLIC;

CREATE FUNCTION w4spike.w4fx_delete_effect_target(
  p_target_key text
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = w4spike, pg_catalog
AS $$
DECLARE
  v_rows bigint;
BEGIN
  DELETE FROM w4spike.effect_target
  WHERE target_key = p_target_key;
  GET DIAGNOSTICS v_rows = ROW_COUNT;
  RETURN jsonb_build_object(
    'outcome','fixture_control_success',
    'operation','delete_effect_target',
    'write_summary',jsonb_build_object('effect_target_deleted',v_rows),
    'diagnostic',jsonb_build_object('target_key',p_target_key,'row_count',v_rows::text)
  );
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4fx_delete_effect_target(text) FROM PUBLIC;

CREATE FUNCTION w4spike.w4fx_write_acquire_intent(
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
SET search_path = w4spike, pg_catalog
AS $$
BEGIN
  INSERT INTO w4spike.acquire_intent (
    execution_id, attempt, fiber_id, episode_id, idempotency_key,
    input_hash, fencing_token, settlement_status, evidence
  ) VALUES (
    p_execution_id, p_attempt, p_fiber_id, p_episode_id, p_idempotency_key,
    p_input_hash, p_fencing_token, p_settlement_status, COALESCE(p_evidence, '{}'::jsonb)
  )
  ON CONFLICT (execution_id, attempt) DO UPDATE
  SET fiber_id = EXCLUDED.fiber_id,
      episode_id = EXCLUDED.episode_id,
      idempotency_key = EXCLUDED.idempotency_key,
      input_hash = EXCLUDED.input_hash,
      fencing_token = EXCLUDED.fencing_token,
      settlement_status = EXCLUDED.settlement_status,
      evidence = EXCLUDED.evidence;

  RETURN jsonb_build_object(
    'outcome','fixture_control_success',
    'operation','write_acquire_intent',
    'write_summary',jsonb_build_object('acquire_intent_upserted',1),
    'diagnostic',jsonb_build_object('execution_id',p_execution_id,'attempt',p_attempt::text,'settlement_status',p_settlement_status)
  );
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4fx_write_acquire_intent(text,integer,text,text,text,text,bigint,text,jsonb) FROM PUBLIC;

CREATE FUNCTION w4spike.w4fx_write_compensation_intent(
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
SET search_path = w4spike, pg_catalog
AS $$
BEGIN
  INSERT INTO w4spike.compensation_intent (
    execution_id, attempt, fiber_id, episode_id, inverse_seq,
    idempotency_key, input_hash, fencing_token, compensation_status, evidence
  ) VALUES (
    p_execution_id, p_attempt, p_fiber_id, p_episode_id, p_inverse_seq,
    p_idempotency_key, p_input_hash, p_fencing_token, p_compensation_status,
    COALESCE(p_evidence, '{}'::jsonb)
  )
  ON CONFLICT (execution_id, attempt) DO UPDATE
  SET fiber_id = EXCLUDED.fiber_id,
      episode_id = EXCLUDED.episode_id,
      inverse_seq = EXCLUDED.inverse_seq,
      idempotency_key = EXCLUDED.idempotency_key,
      input_hash = EXCLUDED.input_hash,
      fencing_token = EXCLUDED.fencing_token,
      compensation_status = EXCLUDED.compensation_status,
      evidence = EXCLUDED.evidence;

  RETURN jsonb_build_object(
    'outcome','fixture_control_success',
    'operation','write_compensation_intent',
    'write_summary',jsonb_build_object('compensation_intent_upserted',1),
    'diagnostic',jsonb_build_object('execution_id',p_execution_id,'attempt',p_attempt::text,'compensation_status',p_compensation_status,'inverse_seq',p_inverse_seq::text)
  );
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4fx_write_compensation_intent(text,integer,text,text,bigint,text,text,bigint,text,jsonb) FROM PUBLIC;

CREATE FUNCTION w4spike.w4fx_write_progress_row(
  p_fiber_id text,
  p_episode_id text,
  p_progress_index bigint,
  p_rule_id text,
  p_tx_kind text,
  p_step_key text,
  p_result text,
  p_receipt_id text,
  p_observed_fact jsonb
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = w4spike, pg_catalog
AS $$
BEGIN
  INSERT INTO w4spike.lifecycle_progress (
    fiber_id, episode_id, progress_index, rule_id, tx_kind,
    step_key, result, receipt_id, observed_fact
  ) VALUES (
    p_fiber_id, p_episode_id, p_progress_index, p_rule_id, p_tx_kind,
    p_step_key, p_result, p_receipt_id, COALESCE(p_observed_fact, '{}'::jsonb)
  )
  ON CONFLICT (fiber_id, episode_id, progress_index) DO UPDATE
  SET rule_id = EXCLUDED.rule_id,
      tx_kind = EXCLUDED.tx_kind,
      step_key = EXCLUDED.step_key,
      result = EXCLUDED.result,
      receipt_id = EXCLUDED.receipt_id,
      observed_fact = EXCLUDED.observed_fact;

  RETURN jsonb_build_object(
    'outcome','fixture_control_success',
    'operation','write_progress_row',
    'write_summary',jsonb_build_object('lifecycle_progress_upserted',1),
    'diagnostic',jsonb_build_object('fiber_id',p_fiber_id,'episode_id',p_episode_id,'progress_index',p_progress_index::text,'step_key',p_step_key,'result',p_result)
  );
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4fx_write_progress_row(text,text,bigint,text,text,text,text,text,jsonb) FROM PUBLIC;

CREATE FUNCTION w4spike.w4fx_write_receipt_row(
  p_receipt_id text,
  p_fiber_id text,
  p_episode_id text,
  p_step_key text,
  p_input_hash text,
  p_receipt_kind text,
  p_diagnostic jsonb
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = w4spike, pg_catalog
AS $$
BEGIN
  INSERT INTO w4spike.receipt_journal (
    receipt_id, fiber_id, episode_id, step_key,
    input_hash, receipt_kind, diagnostic
  ) VALUES (
    p_receipt_id, p_fiber_id, p_episode_id, p_step_key,
    p_input_hash, p_receipt_kind, COALESCE(p_diagnostic, '{}'::jsonb)
  )
  ON CONFLICT (receipt_id) DO UPDATE
  SET fiber_id = EXCLUDED.fiber_id,
      episode_id = EXCLUDED.episode_id,
      step_key = EXCLUDED.step_key,
      input_hash = EXCLUDED.input_hash,
      receipt_kind = EXCLUDED.receipt_kind,
      diagnostic = EXCLUDED.diagnostic;

  RETURN jsonb_build_object(
    'outcome','fixture_control_success',
    'operation','write_receipt_row',
    'write_summary',jsonb_build_object('receipt_journal_upserted',1),
    'diagnostic',jsonb_build_object('receipt_id',p_receipt_id,'receipt_kind',p_receipt_kind,'step_key',p_step_key)
  );
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4fx_write_receipt_row(text,text,text,text,text,text,jsonb) FROM PUBLIC;

CREATE FUNCTION w4spike.w4probe_lock_row(
  p_row_kind text,
  p_fiber_id text,
  p_episode_id text,
  p_seq bigint,
  p_target_key text,
  p_lock_mode text
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = w4spike, pg_catalog
AS $$
DECLARE
  v_ctid text;
  v_found boolean := false;
BEGIN
  IF p_row_kind NOT IN ('authority','fiber','episode','inverse','target') THEN
    RAISE EXCEPTION 'invalid w4probe_lock_row row_kind: %', p_row_kind USING ERRCODE = 'W4P01';
  END IF;
  IF p_lock_mode NOT IN ('share','update') THEN
    RAISE EXCEPTION 'invalid w4probe_lock_row lock_mode: %', p_lock_mode USING ERRCODE = 'W4P02';
  END IF;

  IF p_row_kind = 'authority' THEN
    IF p_lock_mode = 'update' THEN
      SELECT ctid::text INTO v_ctid FROM w4spike.cordis_authority
      WHERE authority_scope = 'w4-spike-cordis'
      FOR UPDATE;
    ELSE
      SELECT ctid::text INTO v_ctid FROM w4spike.cordis_authority
      WHERE authority_scope = 'w4-spike-cordis'
      FOR SHARE;
    END IF;
    v_found := FOUND;
  ELSIF p_row_kind = 'fiber' THEN
    IF p_lock_mode = 'update' THEN
      SELECT ctid::text INTO v_ctid FROM w4spike.fiber_registry
      WHERE fiber_id = p_fiber_id
      FOR UPDATE;
    ELSE
      SELECT ctid::text INTO v_ctid FROM w4spike.fiber_registry
      WHERE fiber_id = p_fiber_id
      FOR SHARE;
    END IF;
    v_found := FOUND;
  ELSIF p_row_kind = 'episode' THEN
    IF p_lock_mode = 'update' THEN
      SELECT ctid::text INTO v_ctid FROM w4spike.episode
      WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id
      FOR UPDATE;
    ELSE
      SELECT ctid::text INTO v_ctid FROM w4spike.episode
      WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id
      FOR SHARE;
    END IF;
    v_found := FOUND;
  ELSIF p_row_kind = 'inverse' THEN
    IF p_lock_mode = 'update' THEN
      SELECT ctid::text INTO v_ctid FROM w4spike.inverse_ledger
      WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id AND seq = p_seq
      FOR UPDATE;
    ELSE
      SELECT ctid::text INTO v_ctid FROM w4spike.inverse_ledger
      WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id AND seq = p_seq
      FOR SHARE;
    END IF;
    v_found := FOUND;
  ELSE
    IF p_lock_mode = 'update' THEN
      SELECT ctid::text INTO v_ctid FROM w4spike.effect_target
      WHERE target_key = p_target_key
      FOR UPDATE;
    ELSE
      SELECT ctid::text INTO v_ctid FROM w4spike.effect_target
      WHERE target_key = p_target_key
      FOR SHARE;
    END IF;
    v_found := FOUND;
  END IF;

  RETURN jsonb_build_object(
    'outcome','fixture_probe_lock_acquired',
    'operation','probe_lock_row',
    'write_summary',jsonb_build_object('business_rows_written',0),
    'diagnostic',jsonb_build_object(
      'row_kind',p_row_kind,
      'lock_mode',p_lock_mode,
      'found',v_found,
      'ctid',v_ctid,
      'fiber_id',p_fiber_id,
      'episode_id',p_episode_id,
      'seq',p_seq::text,
      'target_key',p_target_key
    )
  );
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4probe_lock_row(text,text,text,bigint,text,text) FROM PUBLIC;

RESET ROLE;
