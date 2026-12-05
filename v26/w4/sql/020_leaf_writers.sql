-- v26 W4 spike-only centralized leaf writers.
-- Every physical runtime DML write is concentrated in this file.  These
-- functions are SECURITY DEFINER so the approved entrypoints can write as the
-- catalog owner, but no LOGIN role receives EXECUTE on them.

SET ROLE w4_catalog_owner;

CREATE FUNCTION w4spike.w4write_fiber_row(
  p_fiber_id text,
  p_parent_fiber_id text,
  p_target_digest text,
  p_target_version bigint
) RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = w4spike, pg_catalog
AS $$
BEGIN
  INSERT INTO w4spike.fiber_registry (fiber_id, parent_fiber_id, retired, target_digest, target_version)
  VALUES (p_fiber_id, p_parent_fiber_id, false, p_target_digest, p_target_version);
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4write_fiber_row(text,text,text,bigint) FROM PUBLIC;

CREATE FUNCTION w4spike.w4write_fiber_target(
  p_fiber_id text,
  p_new_target_digest text,
  p_new_target_version bigint
) RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = w4spike, pg_catalog
AS $$
DECLARE
  v_rows bigint;
BEGIN
  UPDATE w4spike.fiber_registry
  SET target_digest = p_new_target_digest,
      target_version = p_new_target_version
  WHERE fiber_id = p_fiber_id;
  GET DIAGNOSTICS v_rows = ROW_COUNT;
  IF v_rows <> 1 THEN
    RAISE EXCEPTION 'w4 fiber target leaf writer row_count=%', v_rows USING ERRCODE = 'W4L01';
  END IF;
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4write_fiber_target(text,text,bigint) FROM PUBLIC;

CREATE FUNCTION w4spike.w4write_episode_row(
  p_fiber_id text,
  p_episode_id text,
  p_committed_view_digest text
) RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = w4spike, pg_catalog
AS $$
BEGIN
  INSERT INTO w4spike.episode (
    fiber_id, episode_id, lifecycle_state, committed_view_digest,
    outcome, inverse_intake_sealed, episode_version
  ) VALUES (
    p_fiber_id, p_episode_id, 'Active', p_committed_view_digest,
    NULL, false, 1
  );
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4write_episode_row(text,text,text) FROM PUBLIC;

CREATE FUNCTION w4spike.w4write_episode_state(
  p_fiber_id text,
  p_episode_id text,
  p_new_lifecycle_state text,
  p_new_episode_version bigint
) RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = w4spike, pg_catalog
AS $$
DECLARE
  v_rows bigint;
BEGIN
  -- In W4 this leaf is used only for the frozen Active/unsealed/open ->
  -- Unloading transition.  The source predicate is repeated in the UPDATE
  -- itself so a stale post-lock fact cannot silently overwrite a changed row.
  UPDATE w4spike.episode
  SET lifecycle_state = p_new_lifecycle_state,
      episode_version = p_new_episode_version
  WHERE fiber_id = p_fiber_id
    AND episode_id = p_episode_id
    AND lifecycle_state = 'Active'
    AND inverse_intake_sealed = false
    AND outcome IS NULL;
  GET DIAGNOSTICS v_rows = ROW_COUNT;
  IF v_rows <> 1 THEN
    RAISE EXCEPTION 'w4 episode state leaf writer row_count=%', v_rows USING ERRCODE = 'W4L02';
  END IF;
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4write_episode_state(text,text,text,bigint) FROM PUBLIC;

CREATE FUNCTION w4spike.w4seal_inverse_intake(
  p_fiber_id text,
  p_episode_id text
) RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = w4spike, pg_catalog
AS $$
DECLARE
  v_rows bigint;
BEGIN
  UPDATE w4spike.episode
  SET inverse_intake_sealed = true
  WHERE fiber_id = p_fiber_id
    AND episode_id = p_episode_id
    AND inverse_intake_sealed = false;
  GET DIAGNOSTICS v_rows = ROW_COUNT;
  RETURN v_rows = 1;
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4seal_inverse_intake(text,text) FROM PUBLIC;

CREATE FUNCTION w4spike.w4write_effect_target_forward(
  p_target_key text,
  p_observed_domain text,
  p_owner_effect_id text,
  p_owner_effect_version bigint,
  p_payload_state jsonb,
  p_new_target_version bigint
) RETURNS void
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
    p_payload_state, p_new_target_version
  )
  ON CONFLICT (target_key) DO UPDATE
  SET observed_domain = EXCLUDED.observed_domain,
      owner_effect_id = EXCLUDED.owner_effect_id,
      owner_effect_version = EXCLUDED.owner_effect_version,
      payload_state = EXCLUDED.payload_state,
      target_version = EXCLUDED.target_version;
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4write_effect_target_forward(text,text,text,bigint,jsonb,bigint) FROM PUBLIC;

CREATE FUNCTION w4spike.w4write_effect_target_inverse(
  p_target_key text,
  p_observed_domain text,
  p_owner_effect_id text,
  p_owner_effect_version bigint,
  p_payload_state jsonb,
  p_new_target_version bigint
) RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = w4spike, pg_catalog
AS $$
DECLARE
  v_rows bigint;
BEGIN
  UPDATE w4spike.effect_target
  SET observed_domain = p_observed_domain,
      owner_effect_id = p_owner_effect_id,
      owner_effect_version = p_owner_effect_version,
      payload_state = p_payload_state,
      target_version = p_new_target_version
  WHERE target_key = p_target_key;
  GET DIAGNOSTICS v_rows = ROW_COUNT;
  IF v_rows <> 1 THEN
    RAISE EXCEPTION 'w4 inverse target leaf writer row_count=%', v_rows USING ERRCODE = 'W4L03';
  END IF;
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4write_effect_target_inverse(text,text,text,bigint,jsonb,bigint) FROM PUBLIC;

CREATE FUNCTION w4spike.w4write_effect_journal(
  p_effect_id text,
  p_effect_version bigint,
  p_fiber_id text,
  p_episode_id text,
  p_target_key text,
  p_observed_domain text,
  p_input_hash text,
  p_descriptor_digest text,
  p_before_owner_effect_id text,
  p_before_owner_effect_version bigint,
  p_before_state jsonb,
  p_after_state jsonb,
  p_program_order integer
) RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = w4spike, pg_catalog
AS $$
BEGIN
  INSERT INTO w4spike.effect_journal (
    effect_id, effect_version, fiber_id, episode_id, target_key,
    observed_domain, input_hash, descriptor_digest,
    before_owner_effect_id, before_owner_effect_version,
    before_state, after_state, program_order
  ) VALUES (
    p_effect_id, p_effect_version, p_fiber_id, p_episode_id, p_target_key,
    p_observed_domain, p_input_hash, p_descriptor_digest,
    p_before_owner_effect_id, p_before_owner_effect_version,
    p_before_state, p_after_state, p_program_order
  );
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4write_effect_journal(text,bigint,text,text,text,text,text,text,text,bigint,jsonb,jsonb,integer) FROM PUBLIC;

CREATE FUNCTION w4spike.w4append_inverse_row(
  p_fiber_id text,
  p_episode_id text,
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
  p_inverse_kind text
) RETURNS bigint
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = w4spike, pg_catalog
AS $$
DECLARE
  v_seq bigint;
BEGIN
  -- The sequence is allocation-only evidence.  It is deliberately advanced in
  -- this leaf and only after the external entrypoint has acquired every
  -- canonical target key lock for the batch.
  v_seq := nextval('w4spike.inverse_seq');
  INSERT INTO w4spike.inverse_ledger (
    fiber_id, episode_id, seq, effect_id, effect_version, target_key,
    observed_domain, input_hash, descriptor_digest, descriptor_version,
    before_owner_effect_id, before_owner_effect_version, before_state,
    inverse_kind, status, failure_code, diagnostic, consumed_receipt_id
  ) VALUES (
    p_fiber_id, p_episode_id, v_seq, p_effect_id, p_effect_version, p_target_key,
    p_observed_domain, p_input_hash, p_descriptor_digest, p_descriptor_version,
    p_before_owner_effect_id, p_before_owner_effect_version, p_before_state,
    p_inverse_kind, 'pending', NULL, '{}'::jsonb, NULL
  );
  RETURN v_seq;
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4append_inverse_row(text,text,text,bigint,text,text,text,text,bigint,text,bigint,jsonb,text) FROM PUBLIC;

CREATE FUNCTION w4spike.w4write_inverse_outcome(
  p_fiber_id text,
  p_episode_id text,
  p_seq bigint,
  p_status text,
  p_failure_code text,
  p_diagnostic jsonb,
  p_consumed_receipt_id text
) RETURNS void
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
  IF v_rows <> 1 THEN
    RAISE EXCEPTION 'w4 inverse outcome leaf writer row_count=%', v_rows USING ERRCODE = 'W4L04';
  END IF;
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4write_inverse_outcome(text,text,bigint,text,text,jsonb,text) FROM PUBLIC;

CREATE FUNCTION w4spike.w4write_progress_row(
  p_fiber_id text,
  p_episode_id text,
  p_progress_index bigint,
  p_rule_id text,
  p_tx_kind text,
  p_step_key text,
  p_result text,
  p_receipt_id text,
  p_observed_fact jsonb
) RETURNS void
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
  );
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4write_progress_row(text,text,bigint,text,text,text,text,text,jsonb) FROM PUBLIC;

CREATE FUNCTION w4spike.w4write_receipt_row(
  p_receipt_id text,
  p_fiber_id text,
  p_episode_id text,
  p_step_key text,
  p_input_hash text,
  p_receipt_kind text,
  p_diagnostic jsonb
) RETURNS void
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
  );
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4write_receipt_row(text,text,text,text,text,text,jsonb) FROM PUBLIC;

CREATE FUNCTION w4spike.w4write_acquire_intent(
  p_execution_id text,
  p_attempt integer,
  p_fiber_id text,
  p_episode_id text,
  p_idempotency_key text,
  p_input_hash text,
  p_fencing_token bigint,
  p_settlement_status text,
  p_evidence jsonb
) RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = w4spike, pg_catalog
AS $$
DECLARE
  v_rows bigint;
BEGIN
  INSERT INTO w4spike.acquire_intent (
    execution_id, attempt, fiber_id, episode_id, idempotency_key,
    input_hash, fencing_token, settlement_status, evidence
  ) VALUES (
    p_execution_id, p_attempt, p_fiber_id, p_episode_id, p_idempotency_key,
    p_input_hash, p_fencing_token, p_settlement_status, COALESCE(p_evidence, '{}'::jsonb)
  )
  ON CONFLICT (execution_id, attempt) DO NOTHING;
  GET DIAGNOSTICS v_rows = ROW_COUNT;
  RETURN v_rows = 1;
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4write_acquire_intent(text,integer,text,text,text,text,bigint,text,jsonb) FROM PUBLIC;

CREATE FUNCTION w4spike.w4write_compensation_intent(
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
) RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = w4spike, pg_catalog
AS $$
DECLARE
  v_rows bigint;
BEGIN
  INSERT INTO w4spike.compensation_intent (
    execution_id, attempt, fiber_id, episode_id, inverse_seq,
    idempotency_key, input_hash, fencing_token, compensation_status, evidence
  ) VALUES (
    p_execution_id, p_attempt, p_fiber_id, p_episode_id, p_inverse_seq,
    p_idempotency_key, p_input_hash, p_fencing_token, p_compensation_status,
    COALESCE(p_evidence, '{}'::jsonb)
  )
  ON CONFLICT (execution_id, attempt) DO NOTHING;
  GET DIAGNOSTICS v_rows = ROW_COUNT;
  RETURN v_rows = 1;
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4write_compensation_intent(text,integer,text,text,bigint,text,text,bigint,text,jsonb) FROM PUBLIC;

RESET ROLE;
