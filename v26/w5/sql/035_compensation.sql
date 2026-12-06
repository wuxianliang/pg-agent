-- v26 W5 Lane A2 scratch-only CompensationSpan control chain.  This file is
-- spike-only SQL for provider/process/external inverse control.  It performs
-- no network/provider IO; dispatch is only a committed local control boundary
-- that Lane B's deterministic fake executor may later consume.

SET ROLE w5_catalog_owner;

-- Validate PG-decidable ownership for an external inverse and lock the stable
-- target keys in canonical ascending order.  The digest is a scratch-local
-- SQL jsonb digest; Lane B must reuse the value returned by intent creation
-- rather than reimplementing the encoding.
CREATE FUNCTION w5spike.w5cs_validate_ownership(
  p_effect_id text,
  p_effect_version bigint,
  p_target_keys jsonb,
  p_observed_domain_digest text,
  p_external_condition_id text
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
  v_normalized jsonb;
  v_keys text[] := '{}'::text[];
  v_key text;
  v_target RECORD;
  v_lock_order jsonb := '[]'::jsonb;
  v_per_key jsonb := '[]'::jsonb;
  v_snapshot jsonb := '[]'::jsonb;
  v_ownership_ok boolean := true;
  v_failure_kind text;
  v_target_digest text;
  v_condition_digest text;
BEGIN
  v_normalized := w5spike.w5_normalize_target_keys(p_target_keys);
  IF NOT (v_normalized ->> 'valid')::boolean THEN
    RETURN jsonb_build_object('ownership_ok',false,'failure_kind','observed_domain_malformed','normalize',v_normalized,'zero_write_delta',true);
  END IF;
  IF v_normalized ->> 'digest' <> p_observed_domain_digest THEN
    RETURN jsonb_build_object('ownership_ok',false,'failure_kind','observed_domain_digest_mismatch','normalize',v_normalized,'zero_write_delta',true);
  END IF;
  SELECT ARRAY(SELECT jsonb_array_elements_text(v_normalized -> 'keys')) INTO v_keys;

  FOREACH v_key IN ARRAY v_keys LOOP
    v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('effect_target:' || v_key));
    SELECT target_key, owner_effect_id, owner_effect_version, payload_state, target_version
    INTO v_target
    FROM w5spike.effect_target
    WHERE target_key = v_key
    FOR UPDATE;
    IF NOT FOUND THEN
      v_ownership_ok := false;
      v_failure_kind := COALESCE(v_failure_kind, 'missing_target');
      v_per_key := v_per_key || jsonb_build_array(jsonb_build_object('target_key',v_key,'found',false,'owner_match',false));
      v_snapshot := v_snapshot || jsonb_build_array(jsonb_build_object('target_key',v_key,'found',false));
    ELSE
      IF v_target.owner_effect_id <> p_effect_id OR v_target.owner_effect_version <> p_effect_version THEN
        v_ownership_ok := false;
        v_failure_kind := COALESCE(v_failure_kind, 'owner_version_mismatch');
      END IF;
      v_per_key := v_per_key || jsonb_build_array(jsonb_build_object(
        'target_key',v_key,'found',true,
        'expected_owner_effect_id',p_effect_id,
        'expected_owner_effect_version',p_effect_version,
        'actual_owner_effect_id',v_target.owner_effect_id,
        'actual_owner_effect_version',v_target.owner_effect_version,
        'owner_match',(v_target.owner_effect_id = p_effect_id AND v_target.owner_effect_version = p_effect_version)
      ));
      v_snapshot := v_snapshot || jsonb_build_array(jsonb_build_object(
        'target_key',v_key,'found',true,'owner_effect_id',v_target.owner_effect_id,
        'owner_effect_version',v_target.owner_effect_version,'target_version',v_target.target_version
      ));
    END IF;
  END LOOP;

  v_target_digest := encode(sha256(convert_to(v_snapshot::text, 'UTF8')), 'hex');
  v_condition_digest := encode(sha256(convert_to(p_external_condition_id || '|' || v_snapshot::text, 'UTF8')), 'hex');
  RETURN jsonb_build_object(
    'ownership_ok',v_ownership_ok,
    'failure_kind',v_failure_kind,
    'target_key_order',to_jsonb(v_keys),
    'lock_order',v_lock_order,
    'per_key_compare',v_per_key,
    'ownership_snapshot',v_snapshot,
    'target_digest',v_target_digest,
    'condition_digest',v_condition_digest,
    'external_condition_id',p_external_condition_id
  );
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5cs_validate_ownership(text,bigint,jsonb,text,text) FROM PUBLIC;

-- Validate only the shape of a synthetic fake-executor receipt.  Identity and
-- condition equality are checked by settlement against locked rows.
CREATE FUNCTION w5spike.w5cs_validate_receipt_shape(p_receipt jsonb)
RETURNS jsonb
LANGUAGE plpgsql
IMMUTABLE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
  v_problems text[] := '{}'::text[];
  v_required text[] := ARRAY['schema','receipt_id','inverse_identity','execution_identity','condition_digest','external_condition_id','scripted_outcome','fake_invocation_index','no_new_effect_log_position','evidence_origin'];
  v_key text;
BEGIN
  IF p_receipt IS NULL OR jsonb_typeof(p_receipt) <> 'object' THEN
    RETURN jsonb_build_object('valid',false,'problems',jsonb_build_array('receipt_not_object'));
  END IF;
  FOREACH v_key IN ARRAY v_required LOOP
    IF NOT (p_receipt ? v_key) THEN
      v_problems := array_append(v_problems, 'missing_' || v_key);
    END IF;
  END LOOP;
  IF (p_receipt ->> 'schema') IS DISTINCT FROM 'w5-fake-executor-receipt-v1' THEN
    v_problems := array_append(v_problems, 'schema_mismatch');
  END IF;
  IF (p_receipt ->> 'evidence_origin') IS DISTINCT FROM 'fake_executor_spike' THEN
    v_problems := array_append(v_problems, 'evidence_origin_mismatch');
  END IF;
  IF (p_receipt ->> 'scripted_outcome') NOT IN ('conditional_success','conditional_rejected','explicit_failure','unknown','stale_fence_rejected') THEN
    v_problems := array_append(v_problems, 'scripted_outcome_invalid');
  END IF;
  IF jsonb_typeof(p_receipt -> 'inverse_identity') IS DISTINCT FROM 'object'
     OR jsonb_typeof(p_receipt -> 'execution_identity') IS DISTINCT FROM 'object' THEN
    v_problems := array_append(v_problems, 'identity_not_object');
  END IF;
  IF jsonb_typeof(p_receipt -> 'fake_invocation_index') IS DISTINCT FROM 'number'
     OR jsonb_typeof(p_receipt -> 'no_new_effect_log_position') IS DISTINCT FROM 'number' THEN
    v_problems := array_append(v_problems, 'counter_not_numeric');
  END IF;
  RETURN jsonb_build_object('valid',(COALESCE(array_length(v_problems, 1), 0) = 0),'problems',to_jsonb(v_problems));
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5cs_validate_receipt_shape(jsonb) FROM PUBLIC;

-- CompensationIntentTx.  One caller-controlled transaction per invocation.
CREATE FUNCTION w5spike.w5cs_create_intent(
  p_fiber_id text,
  p_episode_id text,
  p_inverse_seq bigint,
  p_execution_id text,
  p_attempt integer,
  p_idempotency_key text,
  p_input_hash text,
  p_descriptor_digest text,
  p_fencing_token bigint,
  p_external_condition_id text
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
  v_episode RECORD;
  v_inverse RECORD;
  v_existing RECORD;
  v_any_count integer := 0;
  v_active_acquire integer := 0;
  v_active_comp integer := 0;
  v_scan jsonb := '[]'::jsonb;
  v_lock_order jsonb := '[]'::jsonb;
  v_ownership jsonb;
  v_condition_digest text;
  v_evidence_ref text;
  v_progress_index bigint;
  v_receipt_id text;
  v_intent_count integer := 0;
BEGIN
  IF session_user <> 'w5_owner' OR current_setting('transaction_isolation') <> 'read committed' THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','zero_write_delta',true);
  END IF;
  IF p_fiber_id IS NULL OR p_episode_id IS NULL OR p_inverse_seq IS NULL OR p_inverse_seq <= 0
     OR p_execution_id IS NULL OR btrim(p_execution_id) = '' OR p_attempt IS NULL OR p_attempt <= 0
     OR p_idempotency_key IS NULL OR btrim(p_idempotency_key) = '' OR p_input_hash IS NULL OR btrim(p_input_hash) = ''
     OR p_descriptor_digest IS NULL OR btrim(p_descriptor_digest) = '' OR p_fencing_token IS NULL OR p_fencing_token <= 0
     OR p_external_condition_id IS NULL OR btrim(p_external_condition_id) = '' THEN
    RETURN jsonb_build_object('outcome','INVALID_INPUT','zero_write_delta',true);
  END IF;

  PERFORM authority_scope FROM w5spike.cordis_authority WHERE authority_scope = 'w5-spike-cordis' FOR UPDATE;
  v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('authority:w5-spike-cordis'::text));
  PERFORM pg_advisory_xact_lock(1718050001, pg_backend_pid());

  SELECT * INTO v_episode FROM w5spike.episode WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id FOR UPDATE;
  v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('episode:' || p_fiber_id || '/' || p_episode_id));
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome','LIFECYCLE_GUARD_BLOCKED','blocking_reason','episode_absent','lock_order',v_lock_order,'zero_write_delta',true);
  END IF;
  IF v_episode.lifecycle_state <> 'Unloading' OR v_episode.outcome IS NOT NULL THEN
    RETURN jsonb_build_object('outcome','LIFECYCLE_GUARD_BLOCKED','blocking_reason','episode_not_unloading','episode_state_guard',jsonb_build_object('lifecycle_state',v_episode.lifecycle_state,'retire_requested',v_episode.retire_requested),'lock_order',v_lock_order,'zero_write_delta',true);
  END IF;

  IF NOT v_episode.inverse_intake_sealed THEN
    SELECT count(*) INTO v_active_acquire FROM w5spike.acquire_intent
    WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id AND settlement_status IN ('planned','claimed','dispatched','unknown');
    SELECT count(*) INTO v_active_comp FROM w5spike.compensation_intent
    WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id AND compensation_status IN ('planned','claimed','dispatched','unknown');
    v_scan := jsonb_build_object('active_acquire_count',v_active_acquire,'active_compensation_count',v_active_comp);
    IF v_active_acquire > 0 OR v_active_comp > 0 THEN
      SELECT COALESCE(max(progress_index), 0) + 1 INTO v_progress_index FROM w5spike.lifecycle_progress WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;
      v_receipt_id := 'w5spike:cs-defer:' || p_fiber_id || ':' || p_episode_id || ':' || v_progress_index::text;
      INSERT INTO w5spike.receipt_journal (receipt_id,fiber_id,episode_id,step_key,input_hash,receipt_kind,diagnostic)
      VALUES (v_receipt_id,p_fiber_id,p_episode_id,'compensation-intent:' || p_inverse_seq::text,p_input_hash,'defer',jsonb_build_object('scan_rows',v_scan));
      INSERT INTO w5spike.lifecycle_progress (fiber_id,episode_id,progress_index,tx_kind,step_key,result,receipt_id,observed_fact)
      VALUES (p_fiber_id,p_episode_id,v_progress_index,'CompensationIntentTx','compensation-intent:' || p_inverse_seq::text,'no-advance',v_receipt_id,jsonb_build_object('decision','DEFER_UNTIL_SEALED','scan_rows',v_scan));
      RETURN jsonb_build_object('outcome','DEFER_UNTIL_SEALED','scan_rows',v_scan,'seal_write',false,'planned',false,'defer_receipt',v_receipt_id,'lock_order',v_lock_order);
    END IF;
    UPDATE w5spike.episode SET inverse_intake_sealed = true WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;
    v_episode.inverse_intake_sealed := true;
  END IF;

  SELECT * INTO v_inverse FROM w5spike.inverse_ledger WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id AND seq = p_inverse_seq FOR UPDATE;
  v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('inverse_ledger:' || p_inverse_seq::text));
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome','INVERSE_NOT_FOUND','lock_order',v_lock_order,'zero_write_delta',true);
  END IF;
  IF v_inverse.inverse_kind <> 'external_fake' THEN
    RETURN jsonb_build_object('outcome','INVERSE_KIND_MISMATCH_REJECTED','reason','CompensationSpan is only for provider/process/external inverse; pg_native_restore uses RetirementTx','lock_order',v_lock_order,'zero_write_delta',true);
  END IF;
  IF v_inverse.status <> 'pending' THEN
    RETURN jsonb_build_object('outcome','INVERSE_NOT_PENDING_BLOCKED','inverse_status',v_inverse.status,'lock_order',v_lock_order,'zero_write_delta',true);
  END IF;
  IF v_inverse.input_hash <> p_input_hash OR v_inverse.descriptor_digest <> p_descriptor_digest THEN
    RETURN jsonb_build_object('outcome','IDENTITY_MISMATCH_REJECTED','identity_compare',jsonb_build_object('input_hash_match',(v_inverse.input_hash = p_input_hash),'descriptor_digest_match',(v_inverse.descriptor_digest = p_descriptor_digest)),'lock_order',v_lock_order,'zero_write_delta',true);
  END IF;
  IF v_episode.current_fencing_token <> p_fencing_token THEN
    RETURN jsonb_build_object('outcome','STALE_FENCE_BLOCKED','current_fencing_token',v_episode.current_fencing_token,'presented_fencing_token',p_fencing_token,'lock_order',v_lock_order,'zero_write_delta',true);
  END IF;

  v_ownership := w5spike.w5cs_validate_ownership(v_inverse.effect_id,v_inverse.effect_version,v_inverse.target_keys,v_inverse.observed_domain_digest,p_external_condition_id);
  v_lock_order := v_lock_order || (v_ownership -> 'lock_order');
  IF NOT (v_ownership ->> 'ownership_ok')::boolean THEN
    RETURN jsonb_build_object('outcome','OWNERSHIP_REVALIDATION_BLOCKED','failure_kind',v_ownership ->> 'failure_kind','per_key_compare',v_ownership -> 'per_key_compare','lock_order',v_lock_order,'zero_write_delta',true);
  END IF;
  v_condition_digest := v_ownership ->> 'condition_digest';

  SELECT * INTO v_existing
  FROM w5spike.compensation_intent
  WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id AND inverse_seq = p_inverse_seq
    AND execution_id = p_execution_id AND attempt = p_attempt
  FOR UPDATE;
  IF FOUND THEN
    IF v_existing.idempotency_key = p_idempotency_key AND v_existing.input_hash = p_input_hash AND v_existing.fencing_token = p_fencing_token THEN
      RETURN jsonb_build_object('outcome','ADOPT_EXISTING_INTENT','execution_identity',jsonb_build_object('execution_id',p_execution_id,'attempt',p_attempt,'idempotency_key',p_idempotency_key,'input_hash',p_input_hash,'fencing_token',p_fencing_token),'intent_status',v_existing.compensation_status,'condition_digest',v_existing.condition_digest,'evidence_ref',v_existing.evidence_ref,'new_intent_count',0,'lock_order',v_lock_order);
    END IF;
    RETURN jsonb_build_object('outcome','INTENT_CONFLICT_BLOCKED','reason','same execution/attempt with mismatched identity','new_intent_count',0,'lock_order',v_lock_order,'zero_write_delta',true);
  END IF;

  SELECT count(*) INTO v_any_count
  FROM w5spike.compensation_intent
  WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id AND inverse_seq = p_inverse_seq;
  IF v_any_count > 0 THEN
    RETURN jsonb_build_object('outcome','INTENT_CONFLICT_BLOCKED','reason','existing compensation attempt already present; W5 does not auto-create another attempt','existing_attempt_count',v_any_count,'new_execution_attempt_count',0,'lock_order',v_lock_order,'zero_write_delta',true);
  END IF;

  v_evidence_ref := 'w5spike:compensation-intent:' || p_fiber_id || ':' || p_episode_id || ':' || p_inverse_seq::text || ':' || p_execution_id || ':' || p_attempt::text;

  INSERT INTO w5spike.compensation_intent (
    execution_id, attempt, fiber_id, episode_id, inverse_seq, idempotency_key, input_hash,
    fencing_token, compensation_status, evidence, evidence_ref, external_condition_id, condition_digest, outbound_digest
  ) VALUES (
    p_execution_id, p_attempt, p_fiber_id, p_episode_id, p_inverse_seq, p_idempotency_key, p_input_hash,
    p_fencing_token, 'planned', jsonb_build_object('evidence_origin','w5spike_control','ownership_snapshot',v_ownership -> 'ownership_snapshot'), v_evidence_ref,
    p_external_condition_id, v_condition_digest, ''
  );
  INSERT INTO w5spike.compensation_control_event (fiber_id,episode_id,inverse_seq,execution_id,attempt,event_kind,payload)
  VALUES (p_fiber_id,p_episode_id,p_inverse_seq,p_execution_id,p_attempt,'intent_planned',jsonb_build_object('execution_identity',jsonb_build_object('idempotency_key',p_idempotency_key,'input_hash',p_input_hash,'fencing_token',p_fencing_token),'condition_digest',v_condition_digest,'ownership_snapshot',v_ownership -> 'ownership_snapshot'));
  SELECT count(*) INTO v_intent_count FROM w5spike.compensation_intent WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id AND inverse_seq = p_inverse_seq;

  RETURN jsonb_build_object(
    'outcome','INTENT_PLANNED',
    'execution_identity',jsonb_build_object('inverse_identity',jsonb_build_object('fiber_id',p_fiber_id,'episode_id',p_episode_id,'seq',p_inverse_seq),'execution_id',p_execution_id,'attempt',p_attempt,'idempotency_key',p_idempotency_key,'input_hash',p_input_hash,'fencing_token',p_fencing_token),
    'intent_status','planned',
    'condition_digest',v_condition_digest,
    'external_condition_id',p_external_condition_id,
    'evidence_ref',v_evidence_ref,
    'ownership',v_ownership,
    'seal_write',true,
    'scan_rows',v_scan,
    'control_tx_boundaries',jsonb_build_object('CompensationIntentTx','planned_committed_by_caller'),
    'new_execution_attempt_count',v_intent_count,
    'lock_order',v_lock_order
  );
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5cs_create_intent(text,text,bigint,text,integer,text,text,text,bigint,text) FROM PUBLIC;

-- CompensationControlTx: PLANNED→CLAIMED or CLAIMED→DISPATCHED.  The caller
-- controls the short independent transaction; no external IO occurs here.
CREATE FUNCTION w5spike.w5cs_control_transition(
  p_fiber_id text,
  p_episode_id text,
  p_inverse_seq bigint,
  p_execution_id text,
  p_attempt integer,
  p_idempotency_key text,
  p_input_hash text,
  p_fencing_token bigint,
  p_transition text
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
  v_episode RECORD;
  v_inverse RECORD;
  v_intent RECORD;
  v_expected text;
  v_next text;
  v_event text;
  v_lock_order jsonb := '[]'::jsonb;
  v_ownership jsonb;
  v_outbound text := '';
  v_receipt_id text;
  v_transition_count integer := 0;
BEGIN
  IF session_user <> 'w5_owner' OR current_setting('transaction_isolation') <> 'read committed' THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','zero_write_delta',true);
  END IF;
  IF p_transition = 'claim' THEN v_expected := 'planned'; v_next := 'claimed'; v_event := 'control_claimed';
  ELSIF p_transition = 'dispatch' THEN v_expected := 'claimed'; v_next := 'dispatched'; v_event := 'control_dispatched';
  ELSE RETURN jsonb_build_object('outcome','INVALID_INPUT','reason','transition must be claim or dispatch','zero_write_delta',true);
  END IF;

  PERFORM authority_scope FROM w5spike.cordis_authority WHERE authority_scope = 'w5-spike-cordis' FOR UPDATE;
  v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('authority:w5-spike-cordis'::text));
  PERFORM pg_advisory_xact_lock(1718050001, pg_backend_pid());
  SELECT * INTO v_episode FROM w5spike.episode WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id FOR UPDATE;
  v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('episode:' || p_fiber_id || '/' || p_episode_id));
  IF NOT FOUND OR v_episode.lifecycle_state <> 'Unloading' OR v_episode.outcome IS NOT NULL OR NOT v_episode.inverse_intake_sealed THEN
    RETURN jsonb_build_object('outcome','CONTROL_REVALIDATION_BLOCKED','reason','episode/seal guard failed','lock_order',v_lock_order,'zero_write_delta',true);
  END IF;
  SELECT * INTO v_inverse FROM w5spike.inverse_ledger WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id AND seq = p_inverse_seq FOR UPDATE;
  v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('inverse_ledger:' || p_inverse_seq::text));
  SELECT * INTO v_intent FROM w5spike.compensation_intent WHERE execution_id = p_execution_id AND attempt = p_attempt FOR UPDATE;
  v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('compensation_intent:' || p_execution_id || ':' || p_attempt::text));
  IF NOT FOUND OR v_inverse.status IS DISTINCT FROM 'pending' OR v_intent.fiber_id <> p_fiber_id OR v_intent.episode_id <> p_episode_id OR v_intent.inverse_seq <> p_inverse_seq THEN
    RETURN jsonb_build_object('outcome','CONTROL_REVALIDATION_BLOCKED','reason','inverse or original intent identity not pending/present','lock_order',v_lock_order,'zero_write_delta',true);
  END IF;
  IF v_intent.idempotency_key <> p_idempotency_key OR v_intent.input_hash <> p_input_hash OR v_inverse.input_hash <> p_input_hash THEN
    RETURN jsonb_build_object('outcome','CONTROL_REVALIDATION_BLOCKED','reason','input/idempotency identity mismatch','lock_order',v_lock_order,'zero_write_delta',true);
  END IF;
  IF v_intent.fencing_token <> p_fencing_token OR v_episode.current_fencing_token <> p_fencing_token THEN
    RETURN jsonb_build_object('outcome','CONTROL_REVALIDATION_BLOCKED','reason','stale fence','current_fencing_token',v_episode.current_fencing_token,'intent_fencing_token',v_intent.fencing_token,'presented_fencing_token',p_fencing_token,'transition_count_delta',0,'new_dispatch_count',0,'lock_order',v_lock_order,'zero_write_delta',true);
  END IF;
  IF v_intent.compensation_status <> v_expected THEN
    RETURN jsonb_build_object('outcome','CONTROL_REVALIDATION_BLOCKED','reason','unexpected intent status','expected_status',v_expected,'actual_status',v_intent.compensation_status,'transition_count_delta',0,'lock_order',v_lock_order,'zero_write_delta',true);
  END IF;

  v_ownership := w5spike.w5cs_validate_ownership(v_inverse.effect_id,v_inverse.effect_version,v_inverse.target_keys,v_inverse.observed_domain_digest,v_intent.external_condition_id);
  v_lock_order := v_lock_order || (v_ownership -> 'lock_order');
  IF NOT (v_ownership ->> 'ownership_ok')::boolean OR v_ownership ->> 'condition_digest' <> v_intent.condition_digest THEN
    RETURN jsonb_build_object('outcome','CONTROL_REVALIDATION_BLOCKED','reason','ownership/condition mismatch','ownership',v_ownership,'transition_count_delta',0,'lock_order',v_lock_order,'zero_write_delta',true);
  END IF;

  IF p_transition = 'dispatch' THEN
    v_outbound := encode(sha256(convert_to('outbound|' || p_fiber_id || '|' || p_episode_id || '|' || p_inverse_seq::text || '|' || p_execution_id || '|' || p_attempt::text || '|' || p_idempotency_key || '|' || p_input_hash || '|' || p_fencing_token::text || '|' || v_intent.condition_digest, 'UTF8')), 'hex');
  END IF;
  UPDATE w5spike.compensation_intent
  SET compensation_status = v_next,
      outbound_digest = CASE WHEN p_transition = 'dispatch' THEN v_outbound ELSE outbound_digest END,
      evidence_ref = CASE WHEN p_transition = 'dispatch' THEN evidence_ref || ':dispatched' ELSE evidence_ref END
  WHERE execution_id = p_execution_id AND attempt = p_attempt;
  INSERT INTO w5spike.compensation_control_event (fiber_id,episode_id,inverse_seq,execution_id,attempt,event_kind,payload)
  VALUES (p_fiber_id,p_episode_id,p_inverse_seq,p_execution_id,p_attempt,v_event,jsonb_build_object('outbound_digest',v_outbound,'condition_digest',v_intent.condition_digest,'no_external_io',true));
  v_receipt_id := 'w5spike:control:' || p_transition || ':' || p_execution_id || ':' || p_attempt::text || ':' || txid_current()::text;
  INSERT INTO w5spike.receipt_journal (receipt_id,fiber_id,episode_id,step_key,input_hash,receipt_kind,diagnostic)
  VALUES (v_receipt_id,p_fiber_id,p_episode_id,'compensation-control:' || p_inverse_seq::text,p_input_hash,'compensation_control',jsonb_build_object('transition',p_transition,'outbound_digest',v_outbound,'no_external_io',true));
  SELECT count(*) INTO v_transition_count FROM w5spike.compensation_control_event WHERE execution_id = p_execution_id AND attempt = p_attempt AND event_kind IN ('control_claimed','control_dispatched');

  RETURN jsonb_build_object(
    'outcome',CASE WHEN p_transition = 'claim' THEN 'INTENT_CLAIMED' ELSE 'INTENT_DISPATCHED' END,
    'execution_identity',jsonb_build_object('inverse_identity',jsonb_build_object('fiber_id',p_fiber_id,'episode_id',p_episode_id,'seq',p_inverse_seq),'execution_id',p_execution_id,'attempt',p_attempt,'idempotency_key',p_idempotency_key,'input_hash',p_input_hash,'fencing_token',p_fencing_token),
    'intent_status',v_next,
    'condition_digest',v_intent.condition_digest,
    'outbound_digest',v_outbound,
    'control_receipt',v_receipt_id,
    'control_tx_boundaries',jsonb_build_object('independent_short_control_tx',true,'external_io_inside_tx',false,'dispatch_committed_before_fake_invocation',(p_transition = 'dispatch')),
    'transition_count',v_transition_count,
    'transition_count_delta',1,
    'new_dispatch_count',CASE WHEN p_transition = 'dispatch' THEN 1 ELSE 0 END,
    'ownership',v_ownership,
    'lock_order',v_lock_order
  );
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5cs_control_transition(text,text,bigint,text,integer,text,text,bigint,text) FROM PUBLIC;

-- CompensationSettleTx.  Only a schema-valid conditional_success receipt may
-- consume.  Failure/unknown outcomes persist only whitelisted audit/debt facts.
CREATE FUNCTION w5spike.w5cs_settle(
  p_fiber_id text,
  p_episode_id text,
  p_inverse_seq bigint,
  p_execution_id text,
  p_attempt integer,
  p_idempotency_key text,
  p_input_hash text,
  p_fencing_token bigint,
  p_receipt jsonb
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
  v_episode RECORD;
  v_inverse RECORD;
  v_intent RECORD;
  v_lock_order jsonb := '[]'::jsonb;
  v_ownership jsonb;
  v_shape jsonb;
  v_inv_identity jsonb;
  v_exec_identity jsonb;
  v_outcome text;
  v_receipt_id text;
  v_progress_index bigint;
  v_settle_receipt text;
  v_settlement jsonb;
  v_debt_kind text;
  v_event text;
  v_result text;
  v_episode_found boolean;
  v_inverse_found boolean;
  v_intent_found boolean;
  v_prior_raw jsonb;
BEGIN
  IF session_user <> 'w5_owner' OR current_setting('transaction_isolation') <> 'read committed' THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','zero_write_delta',true);
  END IF;
  PERFORM authority_scope FROM w5spike.cordis_authority WHERE authority_scope = 'w5-spike-cordis' FOR UPDATE;
  v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('authority:w5-spike-cordis'::text));
  PERFORM pg_advisory_xact_lock(1718050001, pg_backend_pid());
  SELECT * INTO v_episode FROM w5spike.episode WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id FOR UPDATE;
  v_episode_found := FOUND;
  v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('episode:' || p_fiber_id || '/' || p_episode_id));
  SELECT * INTO v_inverse FROM w5spike.inverse_ledger WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id AND seq = p_inverse_seq FOR UPDATE;
  v_inverse_found := FOUND;
  v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('inverse_ledger:' || p_inverse_seq::text));
  SELECT * INTO v_intent FROM w5spike.compensation_intent WHERE execution_id = p_execution_id AND attempt = p_attempt FOR UPDATE;
  v_intent_found := FOUND;
  v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('compensation_intent:' || p_execution_id || ':' || p_attempt::text));

  IF NOT v_episode_found OR NOT v_inverse_found OR NOT v_intent_found
     OR v_intent.fiber_id <> p_fiber_id OR v_intent.episode_id <> p_episode_id OR v_intent.inverse_seq <> p_inverse_seq THEN
    RETURN jsonb_build_object('outcome','SETTLE_REVALIDATION_BLOCKED','reason','episode/inverse/original intent absent or cross-boundary','zero_write_delta',true,'lock_order',v_lock_order);
  END IF;
  IF v_intent.idempotency_key <> p_idempotency_key OR v_intent.input_hash <> p_input_hash OR v_inverse.input_hash <> p_input_hash
     OR v_intent.fencing_token <> p_fencing_token OR v_episode.current_fencing_token <> p_fencing_token THEN
    RETURN jsonb_build_object('outcome','SETTLE_REVALIDATION_BLOCKED','reason','identity/input_hash/fence mismatch','zero_write_delta',true,'lock_order',v_lock_order);
  END IF;

  v_ownership := w5spike.w5cs_validate_ownership(v_inverse.effect_id,v_inverse.effect_version,v_inverse.target_keys,v_inverse.observed_domain_digest,v_intent.external_condition_id);
  v_lock_order := v_lock_order || (v_ownership -> 'lock_order');
  v_shape := w5spike.w5cs_validate_receipt_shape(p_receipt);
  IF NOT (v_shape ->> 'valid')::boolean THEN
    RETURN jsonb_build_object('outcome','RECEIPT_SCHEMA_REJECTED','receipt_schema',v_shape,'zero_write_delta',true,'send_counter_delta',0,'new_effect_count',0,'lock_order',v_lock_order);
  END IF;
  v_inv_identity := p_receipt -> 'inverse_identity';
  v_exec_identity := p_receipt -> 'execution_identity';
  v_receipt_id := p_receipt ->> 'receipt_id';
  IF v_inv_identity ->> 'fiber_id' <> p_fiber_id OR v_inv_identity ->> 'episode_id' <> p_episode_id OR (v_inv_identity ->> 'seq')::bigint <> p_inverse_seq
     OR v_exec_identity ->> 'execution_id' <> p_execution_id OR (v_exec_identity ->> 'attempt')::integer <> p_attempt
     OR v_exec_identity ->> 'idempotency_key' <> p_idempotency_key OR v_exec_identity ->> 'input_hash' <> p_input_hash
     OR (v_exec_identity ->> 'fencing_token')::bigint <> p_fencing_token
     OR p_receipt ->> 'condition_digest' <> v_intent.condition_digest
     OR p_receipt ->> 'external_condition_id' <> v_intent.external_condition_id THEN
    RETURN jsonb_build_object('outcome','RECEIPT_IDENTITY_REJECTED','zero_write_delta',true,'send_counter_delta',0,'new_effect_count',0,'lock_order',v_lock_order);
  END IF;

  -- Settle-response-lost adoption is allowed only for the byte-equivalent
  -- original fake receipt and only after all identity/input/fence checks pass.
  IF v_inverse.status = 'consumed' AND v_intent.compensation_status = 'settled' THEN
    IF v_inverse.settlement ->> 'receipt_id' IS DISTINCT FROM v_receipt_id THEN
      RETURN jsonb_build_object('outcome','RECEIPT_IDENTITY_REJECTED','reason','settlement retry receipt id differs from original settlement','zero_write_delta',true,'send_counter_delta',0,'new_effect_count',0,'lock_order',v_lock_order);
    END IF;
    SELECT raw_receipt INTO v_prior_raw FROM w5spike.compensation_peer_evidence WHERE receipt_id = v_receipt_id;
    IF NOT FOUND OR v_prior_raw <> p_receipt THEN
      RETURN jsonb_build_object('outcome','RECEIPT_IDENTITY_REJECTED','reason','settlement retry receipt differs from original peer evidence','zero_write_delta',true,'send_counter_delta',0,'new_effect_count',0,'lock_order',v_lock_order);
    END IF;
    RETURN jsonb_build_object('outcome','ADOPT_PRIOR_SETTLEMENT','adopted_original_settlement',true,'interpreter_invocation_delta',0,'send_counter_delta',0,'new_execution_attempt_count',0,'new_dispatch_count',0,'new_effect_count',0,'prior_settlement',v_inverse.settlement,'lock_order',v_lock_order);
  END IF;

  IF v_episode.lifecycle_state <> 'Unloading' OR v_inverse.status <> 'pending' OR v_intent.compensation_status <> 'dispatched' THEN
    RETURN jsonb_build_object('outcome','SETTLE_REVALIDATION_BLOCKED','reason','episode/inverse/intent state not settleable','zero_write_delta',true,'lock_order',v_lock_order);
  END IF;
  IF NOT (v_ownership ->> 'ownership_ok')::boolean OR v_ownership ->> 'condition_digest' <> v_intent.condition_digest THEN
    INSERT INTO w5spike.compensation_debt (fiber_id,episode_id,inverse_seq,debt_kind,status,detail)
    VALUES (p_fiber_id,p_episode_id,p_inverse_seq,'unknown','unresolved',jsonb_build_object('reason','settle ownership/condition revalidation failed','evidence_origin','w5spike_control'))
    ON CONFLICT DO NOTHING;
    RETURN jsonb_build_object('outcome','UNKNOWN_DEBT_RECORDED','debt_kind','unknown','ownership',v_ownership,'send_counter_delta',0,'new_dispatch_count',0,'new_effect_count',0,'lock_order',v_lock_order);
  END IF;

  v_outcome := p_receipt ->> 'scripted_outcome';
  v_receipt_id := p_receipt ->> 'receipt_id';
  INSERT INTO w5spike.compensation_peer_evidence (
    receipt_id,fiber_id,episode_id,inverse_seq,execution_id,attempt,idempotency_key,input_hash,fencing_token,
    condition_digest,external_condition_id,scripted_outcome,fake_invocation_index,no_new_effect_log_position,evidence_origin,raw_receipt
  ) VALUES (
    v_receipt_id,p_fiber_id,p_episode_id,p_inverse_seq,p_execution_id,p_attempt,p_idempotency_key,p_input_hash,p_fencing_token,
    v_intent.condition_digest,v_intent.external_condition_id,v_outcome,(p_receipt ->> 'fake_invocation_index')::bigint,(p_receipt ->> 'no_new_effect_log_position')::bigint,'fake_executor_spike',p_receipt
  );

  v_settle_receipt := 'w5spike:compensation-settle:' || p_execution_id || ':' || p_attempt::text || ':' || txid_current()::text;
  SELECT COALESCE(max(progress_index), 0) + 1 INTO v_progress_index FROM w5spike.lifecycle_progress WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;

  IF v_outcome = 'conditional_success' THEN
    v_settlement := jsonb_build_object(
      'inverse_identity',jsonb_build_object('fiber_id',p_fiber_id,'episode_id',p_episode_id,'seq',p_inverse_seq),
      'execution_identity',jsonb_build_object('execution_id',p_execution_id,'attempt',p_attempt,'idempotency_key',p_idempotency_key,'input_hash',p_input_hash,'fencing_token',p_fencing_token),
      'receipt_id',v_receipt_id,'condition_digest',v_intent.condition_digest,'peer_evidence_origin','fake_executor_spike','adopted_original_settlement',false
    );
    UPDATE w5spike.compensation_intent SET compensation_status = 'settled', evidence_ref = v_receipt_id WHERE execution_id = p_execution_id AND attempt = p_attempt;
    INSERT INTO w5spike.compensation_local_projection (fiber_id,episode_id,inverse_seq,execution_id,attempt,receipt_id,projection,adopted_original_settlement)
    VALUES (p_fiber_id,p_episode_id,p_inverse_seq,p_execution_id,p_attempt,v_receipt_id,jsonb_build_object('condition_digest',v_intent.condition_digest,'external_effect','fake_executor_conditional_success','scratch_projection',true),false);
    UPDATE w5spike.inverse_ledger
    SET status = 'consumed', consumed_receipt_id = v_settle_receipt, settlement = v_settlement, failure_code = NULL, diagnostic = '{}'::jsonb
    WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id AND seq = p_inverse_seq;
    INSERT INTO w5spike.lifecycle_progress (fiber_id,episode_id,progress_index,tx_kind,step_key,result,receipt_id,observed_fact)
    VALUES (p_fiber_id,p_episode_id,v_progress_index,'CompensationSettleTx','compensation-settle:' || p_inverse_seq::text,'advance',v_settle_receipt,jsonb_build_object('inverse_seq',p_inverse_seq,'adopted_original_settlement',false,'condition_digest',v_intent.condition_digest));
    UPDATE w5spike.w5_fixture_lifecycle_progress SET last_consumed_seq = p_inverse_seq, close_state = 'open' WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;
    v_event := 'settle_success';
    v_result := 'SUCCESS_SETTLED';
  ELSE
    v_debt_kind := CASE WHEN v_outcome = 'unknown' THEN 'unknown' ELSE 'compensation_failed' END;
    UPDATE w5spike.compensation_intent SET compensation_status = CASE WHEN v_outcome = 'unknown' THEN 'unknown' ELSE 'failed' END, evidence_ref = v_receipt_id WHERE execution_id = p_execution_id AND attempt = p_attempt;
    INSERT INTO w5spike.compensation_debt (fiber_id,episode_id,inverse_seq,debt_kind,status,detail)
    VALUES (p_fiber_id,p_episode_id,p_inverse_seq,v_debt_kind,'unresolved',jsonb_build_object('scripted_outcome',v_outcome,'receipt_id',v_receipt_id,'evidence_origin','fake_executor_spike'))
    ON CONFLICT DO NOTHING;
    INSERT INTO w5spike.lifecycle_progress (fiber_id,episode_id,progress_index,tx_kind,step_key,result,receipt_id,observed_fact)
    VALUES (p_fiber_id,p_episode_id,v_progress_index,'CompensationSettleTx','compensation-settle:' || p_inverse_seq::text,'no-advance',v_settle_receipt,jsonb_build_object('inverse_seq',p_inverse_seq,'scripted_outcome',v_outcome,'debt_kind',v_debt_kind));
    UPDATE w5spike.w5_fixture_lifecycle_progress SET close_state = 'blocked' WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;
    v_event := CASE WHEN v_outcome = 'unknown' THEN 'settle_unknown' ELSE 'settle_failure' END;
    v_result := CASE WHEN v_outcome = 'unknown' THEN 'UNKNOWN_DEBT_RECORDED' ELSE 'FAILURE_RECORDED_ZERO_NEW_EFFECT' END;
  END IF;

  INSERT INTO w5spike.receipt_journal (receipt_id,fiber_id,episode_id,step_key,input_hash,receipt_kind,diagnostic)
  VALUES (v_settle_receipt,p_fiber_id,p_episode_id,'compensation-settle:' || p_inverse_seq::text,p_input_hash,'compensation_settle',jsonb_build_object('scripted_outcome',v_outcome,'peer_receipt_id',v_receipt_id,'adopted_original_settlement',false));
  INSERT INTO w5spike.compensation_control_event (fiber_id,episode_id,inverse_seq,execution_id,attempt,event_kind,payload)
  VALUES (p_fiber_id,p_episode_id,p_inverse_seq,p_execution_id,p_attempt,v_event,jsonb_build_object('receipt_id',v_receipt_id,'scripted_outcome',v_outcome,'condition_digest',v_intent.condition_digest));

  RETURN jsonb_build_object(
    'outcome',v_result,
    'scripted_outcome',v_outcome,
    'receipt_schema',v_shape,
    'condition_digest',v_intent.condition_digest,
    'settle_receipt',v_settle_receipt,
    'peer_receipt_id',v_receipt_id,
    'settle_revalidation',jsonb_build_object('ownership_ok',(v_ownership ->> 'ownership_ok')::boolean,'identity_match',true,'fence_current',true),
    'atomic_triple',jsonb_build_object('peer_evidence',true,'local_projection',(v_outcome = 'conditional_success'),'consumed_marker',(v_outcome = 'conditional_success'),'lifecycle_progress',true,'same_top_level_transaction',true),
    'send_counter_delta',0,
    'new_execution_attempt_count',0,
    'new_dispatch_count',0,
    'external_invocation_delta',0,
    'new_effect_count',0,
    'debt_kind',v_debt_kind,
    'ownership',v_ownership,
    'lock_order',v_lock_order
  );
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5cs_settle(text,text,bigint,text,integer,text,text,bigint,jsonb) FROM PUBLIC;

-- ReconcileTx: reconcile only the original inverse/execution/attempt identity.
CREATE FUNCTION w5spike.w5cs_reconcile(
  p_fiber_id text,
  p_episode_id text,
  p_inverse_seq bigint,
  p_execution_id text,
  p_attempt integer,
  p_idempotency_key text,
  p_input_hash text,
  p_fencing_token bigint
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
  v_episode RECORD;
  v_inverse RECORD;
  v_intent RECORD;
  v_lock_order jsonb := '[]'::jsonb;
  v_debt_count integer := 0;
  v_receipt_id text;
  v_event text;
  v_outcome text;
  v_episode_found boolean;
  v_inverse_found boolean;
  v_intent_found boolean;
BEGIN
  IF session_user <> 'w5_owner' OR current_setting('transaction_isolation') <> 'read committed' THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','zero_write_delta',true);
  END IF;
  PERFORM authority_scope FROM w5spike.cordis_authority WHERE authority_scope = 'w5-spike-cordis' FOR UPDATE;
  v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('authority:w5-spike-cordis'::text));
  PERFORM pg_advisory_xact_lock(1718050001, pg_backend_pid());
  SELECT * INTO v_episode FROM w5spike.episode WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id FOR UPDATE;
  v_episode_found := FOUND;
  v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('episode:' || p_fiber_id || '/' || p_episode_id));
  SELECT * INTO v_inverse FROM w5spike.inverse_ledger WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id AND seq = p_inverse_seq FOR UPDATE;
  v_inverse_found := FOUND;
  v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('inverse_ledger:' || p_inverse_seq::text));
  SELECT * INTO v_intent FROM w5spike.compensation_intent WHERE execution_id = p_execution_id AND attempt = p_attempt FOR UPDATE;
  v_intent_found := FOUND;
  v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('compensation_intent:' || p_execution_id || ':' || p_attempt::text));
  IF NOT v_episode_found OR NOT v_inverse_found OR NOT v_intent_found OR v_intent.fiber_id <> p_fiber_id OR v_intent.episode_id <> p_episode_id OR v_intent.inverse_seq <> p_inverse_seq
     OR v_intent.idempotency_key <> p_idempotency_key OR v_intent.input_hash <> p_input_hash OR v_inverse.input_hash <> p_input_hash
     OR v_intent.fencing_token <> p_fencing_token OR v_episode.current_fencing_token <> p_fencing_token THEN
    RETURN jsonb_build_object('outcome','RECONCILE_BLOCKED','reason','original identity/input_hash/current fence revalidation failed','zero_new_dispatch',true,'zero_new_effect',true,'lock_order',v_lock_order);
  END IF;

  v_receipt_id := 'w5spike:reconcile:' || p_execution_id || ':' || p_attempt::text || ':' || txid_current()::text;
  IF v_inverse.status = 'consumed' AND v_intent.compensation_status = 'settled' THEN
    v_event := 'reconcile_adopt';
    v_outcome := 'ADOPT_PRIOR_SETTLEMENT';
    INSERT INTO w5spike.compensation_control_event (fiber_id,episode_id,inverse_seq,execution_id,attempt,event_kind,payload)
    VALUES (p_fiber_id,p_episode_id,p_inverse_seq,p_execution_id,p_attempt,v_event,jsonb_build_object('adopted_original_settlement',true,'prior_receipt',v_inverse.consumed_receipt_id));
    INSERT INTO w5spike.receipt_journal (receipt_id,fiber_id,episode_id,step_key,input_hash,receipt_kind,diagnostic)
    VALUES (v_receipt_id,p_fiber_id,p_episode_id,'compensation-reconcile:' || p_inverse_seq::text,p_input_hash,'compensation_reconcile',jsonb_build_object('adopted_original_settlement',true,'prior_receipt',v_inverse.consumed_receipt_id));
    RETURN jsonb_build_object('outcome',v_outcome,'adopted_original_settlement',true,'prior_settlement',v_inverse.settlement,'reconcile_receipt',v_receipt_id,'send_counter_delta',0,'new_execution_attempt_count',0,'new_dispatch_count',0,'control_transition_delta',0,'external_invocation_delta',0,'new_effect_count',0,'next_seq_consumed',false,'lock_order',v_lock_order);
  END IF;

  SELECT count(*) INTO v_debt_count FROM w5spike.compensation_debt WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id AND inverse_seq = p_inverse_seq AND status = 'unresolved';
  IF v_debt_count = 0 AND v_intent.compensation_status = 'dispatched' THEN
    INSERT INTO w5spike.compensation_debt (fiber_id,episode_id,inverse_seq,debt_kind,status,detail)
    VALUES (p_fiber_id,p_episode_id,p_inverse_seq,'unknown','unresolved',jsonb_build_object('reason','post-dispatch reconcile found no reliable settlement evidence','evidence_origin','w5spike_control'))
    ON CONFLICT DO NOTHING;
    v_debt_count := 1;
  END IF;

  INSERT INTO w5spike.compensation_control_event (fiber_id,episode_id,inverse_seq,execution_id,attempt,event_kind,payload)
  VALUES (p_fiber_id,p_episode_id,p_inverse_seq,p_execution_id,p_attempt,'reconcile_blocked',jsonb_build_object('unresolved_debt_count',v_debt_count,'intent_status',v_intent.compensation_status,'never_new_dispatch',true));
  INSERT INTO w5spike.receipt_journal (receipt_id,fiber_id,episode_id,step_key,input_hash,receipt_kind,diagnostic)
  VALUES (v_receipt_id,p_fiber_id,p_episode_id,'compensation-reconcile:' || p_inverse_seq::text,p_input_hash,'compensation_reconcile',jsonb_build_object('unresolved_debt_count',v_debt_count,'never_new_dispatch',true));

  RETURN jsonb_build_object(
    'outcome',CASE WHEN v_debt_count > 0 THEN 'UNKNOWN_DEBT_MAINTAINED' ELSE 'RECONCILE_BLOCKED' END,
    'unknown_debt',(v_debt_count > 0),
    'unresolved_debt_count',v_debt_count,
    'reconcile_identity',jsonb_build_object('inverse_identity',jsonb_build_object('fiber_id',p_fiber_id,'episode_id',p_episode_id,'seq',p_inverse_seq),'execution_id',p_execution_id,'attempt',p_attempt,'idempotency_key',p_idempotency_key,'input_hash',p_input_hash,'fencing_token',p_fencing_token),
    'reconcile_receipt',v_receipt_id,
    'send_counter_delta',0,
    'new_execution_attempt_count',0,
    'new_dispatch_count',0,
    'control_transition_delta',0,
    'external_invocation_delta',0,
    'new_effect_count',0,
    'next_seq_consumed',false,
    'never_new_dispatch',true,
    'lock_order',v_lock_order
  );
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5cs_reconcile(text,text,bigint,text,integer,text,text,bigint) FROM PUBLIC;

RESET ROLE;
