-- v26 W5 Lane A scratch-only ordinary read/admission surface.  These
-- functions intentionally expose a narrow approved face to w5_ordinary.  They
-- are adversarial spike bindings only and do not infer production roles, RLS,
-- admission architecture, orPinC/CAD behavior.

SET ROLE w5_catalog_owner;

CREATE FUNCTION w5spike.w5read_episode_status(
  p_fiber_id text,
  p_episode_id text
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
STABLE
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
  v_episode RECORD;
BEGIN
  IF session_user NOT IN ('w5_ordinary','w5_auditor') THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','rejection_class','scratch_read_role_required');
  END IF;
  SELECT fiber_id, episode_id, lifecycle_state, outcome
  INTO v_episode
  FROM w5spike.episode
  WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome','not_found','visible_state','absent');
  END IF;
  RETURN jsonb_build_object(
    'outcome','ok',
    'fiber_id',v_episode.fiber_id,
    'episode_id',v_episode.episode_id,
    'visible_state',v_episode.lifecycle_state,
    'final_outcome',CASE WHEN v_episode.lifecycle_state = 'Closed' THEN v_episode.outcome ELSE NULL::jsonb END
  );
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5read_episode_status(text,text) FROM PUBLIC;

CREATE FUNCTION w5spike.w5read_ordinary_target(
  p_provider_fiber text,
  p_provider_episode text,
  p_target_key text
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
STABLE
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
  v_episode RECORD;
  v_target RECORD;
BEGIN
  IF session_user <> 'w5_ordinary' THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','rejection_class','w5_ordinary_required');
  END IF;

  SELECT fiber_id, episode_id, lifecycle_state, retire_requested, inverse_intake_sealed
  INTO v_episode
  FROM w5spike.episode
  WHERE fiber_id = p_provider_fiber AND episode_id = p_provider_episode;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome','rejected','rejection_class','provider_unavailable','zero_write_delta',true);
  END IF;
  IF v_episode.lifecycle_state <> 'Active' THEN
    RETURN jsonb_build_object(
      'outcome','rejected',
      'rejection_class',CASE WHEN v_episode.lifecycle_state = 'Unloading' THEN 'provider_retiring' ELSE 'provider_unavailable' END,
      'provider_state',v_episode.lifecycle_state,
      'zero_write_delta',true
    );
  END IF;
  IF v_episode.retire_requested OR v_episode.inverse_intake_sealed THEN
    RETURN jsonb_build_object('outcome','rejected','rejection_class','provider_retiring','provider_state',v_episode.lifecycle_state,'zero_write_delta',true);
  END IF;

  SELECT target_key, payload_state, owner_effect_id, owner_effect_version, target_version
  INTO v_target
  FROM w5spike.effect_target
  WHERE target_key = p_target_key;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome','rejected','rejection_class','target_unavailable','zero_write_delta',true);
  END IF;

  RETURN jsonb_build_object(
    'outcome','ok',
    'target_key',v_target.target_key,
    'payload_state',v_target.payload_state,
    'owner_effect_id',v_target.owner_effect_id,
    'owner_effect_version',v_target.owner_effect_version,
    'target_version',v_target.target_version,
    'read_scope','active_committed_view'
  );
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5read_ordinary_target(text,text,text) FROM PUBLIC;

CREATE FUNCTION w5spike.w5read_teardown_safe_pin(
  p_pin_id text
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
STABLE
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
  v_pin RECORD;
BEGIN
  IF session_user <> 'w5_ordinary' THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','rejection_class','w5_ordinary_required');
  END IF;
  SELECT *
  INTO v_pin
  FROM w5spike.w5_fixture_pinc_rely
  WHERE pin_id = p_pin_id;
  IF NOT FOUND OR v_pin.status NOT IN ('captured','valid') THEN
    RETURN jsonb_build_object('outcome','rejected','rejection_class','invalid_or_absent_pin','zero_write_delta',true);
  END IF;
  RETURN jsonb_build_object(
    'outcome','ok',
    'pin_id',v_pin.pin_id,
    'contract_digest',v_pin.contract_digest,
    'op_class','teardown_safe_read',
    'result_scope','pinned_pre_retirement_committed_view',
    'pinned_payload',v_pin.pinned_payload,
    'pinned_committed_view_digest',v_pin.pinned_committed_view_digest,
    'no_forward_append',true
  );
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5read_teardown_safe_pin(text) FROM PUBLIC;

CREATE FUNCTION w5spike.w5ordinary_admission(
  p_snapshot_id text,
  p_consumer_fiber text,
  p_consumer_episode text,
  p_key text,
  p_provider_fiber text,
  p_provider_episode text,
  p_contract_digest text,
  p_caller_target_equals_committed_view boolean,
  p_caller_omega_digest text,
  p_captured_pin_id text,
  p_captured_pin_digest text,
  p_op_class text
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
  v_episode RECORD;
  v_pin RECORD;
  v_pin_present boolean := false;
  v_pin_valid boolean := false;
  v_decision text;
  v_rejection text;
  v_provider_lifecycle text := 'absent';
  v_retire_requested boolean := true;
  v_inverse_intake_sealed boolean := true;
BEGIN
  IF session_user <> 'w5_ordinary' THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','rejection_class','w5_ordinary_required','zero_write_delta',true);
  END IF;
  IF p_snapshot_id IS NULL OR btrim(p_snapshot_id) = ''
     OR p_op_class IS NULL OR btrim(p_op_class) = ''
     OR p_consumer_fiber IS NULL OR btrim(p_consumer_fiber) = ''
     OR p_consumer_episode IS NULL OR btrim(p_consumer_episode) = ''
     OR p_key IS NULL OR btrim(p_key) = ''
     OR p_provider_fiber IS NULL OR btrim(p_provider_fiber) = ''
     OR p_provider_episode IS NULL OR btrim(p_provider_episode) = ''
     OR p_contract_digest IS NULL OR btrim(p_contract_digest) = ''
     OR p_caller_omega_digest IS NULL OR btrim(p_caller_omega_digest) = ''
     OR p_caller_target_equals_committed_view IS NULL THEN
    RETURN jsonb_build_object('outcome','INVALID_INPUT','zero_write_delta',true);
  END IF;

  -- One statement-level admission snapshot.  The provider episode is locked
  -- FOR SHARE for the duration of the caller's transaction; the optional pin
  -- fact is joined in the same statement rather than reread in a later snapshot.
  SELECT e.*, pin.pin_id AS joined_pin_id, pin.status AS joined_pin_status,
         pin.contract_digest AS joined_pin_contract_digest,
         pin.pinned_committed_view_digest AS joined_pin_digest
  INTO v_episode
  FROM w5spike.episode AS e
  LEFT JOIN w5spike.w5_fixture_pinc_rely AS pin
    ON pin.pin_id = p_captured_pin_id
   AND pin.consumer_fiber = p_consumer_fiber
   AND pin.consumer_episode = p_consumer_episode
   AND pin.key = p_key
   AND pin.provider_fiber = p_provider_fiber
   AND pin.provider_episode = p_provider_episode
  WHERE e.fiber_id = p_provider_fiber AND e.episode_id = p_provider_episode
  FOR SHARE OF e;

  IF FOUND THEN
    v_provider_lifecycle := v_episode.lifecycle_state;
    v_retire_requested := v_episode.retire_requested;
    v_inverse_intake_sealed := v_episode.inverse_intake_sealed;
    v_pin_present := v_episode.joined_pin_id IS NOT NULL;
    v_pin_valid := v_pin_present
      AND v_episode.joined_pin_status IN ('captured','valid')
      AND v_episode.joined_pin_contract_digest = p_contract_digest
      AND v_episode.joined_pin_digest = p_captured_pin_digest;
  END IF;

  IF NOT FOUND THEN
    v_decision := 'reject';
    v_rejection := 'provider_unavailable';
    v_provider_lifecycle := 'absent';
    v_retire_requested := true;
    v_inverse_intake_sealed := true;
  ELSIF v_episode.lifecycle_state <> 'Active' THEN
    v_decision := 'reject';
    v_rejection := CASE WHEN v_episode.lifecycle_state = 'Unloading' THEN 'provider_retiring' ELSE 'provider_unavailable' END;
  ELSIF v_episode.retire_requested OR v_episode.inverse_intake_sealed THEN
    v_decision := 'reject';
    v_rejection := 'provider_retiring';
  ELSIF NOT p_caller_target_equals_committed_view THEN
    v_decision := 'reject';
    v_rejection := 'resolution_drift_pending';
  ELSIF p_captured_pin_id IS NOT NULL AND NOT v_pin_valid THEN
    v_decision := 'reject';
    v_rejection := 'invalid_captured_pin';
  ELSE
    v_decision := 'admit';
    v_rejection := NULL;
  END IF;

  INSERT INTO w5spike.w5_fixture_admission_snapshot (
    consumer_fiber, consumer_episode, key, provider_fiber, provider_episode,
    contract_digest, caller_target_equals_committed_view, caller_omega_digest,
    captured_pin_valid, captured_pin_digest, provider_lifecycle, retire_requested,
    inverse_intake_sealed, op_class, snapshot_id, admission_decision, rejection_class
  ) VALUES (
    p_consumer_fiber, p_consumer_episode, p_key, p_provider_fiber, p_provider_episode,
    p_contract_digest, p_caller_target_equals_committed_view, p_caller_omega_digest,
    v_pin_valid, COALESCE(p_captured_pin_digest, ''), v_provider_lifecycle, v_retire_requested,
    v_inverse_intake_sealed, p_op_class, p_snapshot_id, v_decision, v_rejection
  );

  RETURN jsonb_build_object(
    'outcome',v_decision,
    'snapshot_id',p_snapshot_id,
    'snapshot_fields',jsonb_build_object(
      'provider_lifecycle',v_provider_lifecycle,
      'retire_requested',v_retire_requested,
      'caller_target_equals_committed_view',p_caller_target_equals_committed_view,
      'caller_omega_digest',p_caller_omega_digest,
      'captured_pin_valid',v_pin_valid,
      'op_class',p_op_class
    ),
    'rejection_class',v_rejection,
    'reject_receipt',p_snapshot_id,
    'zero_write_delta',jsonb_build_object('forward_inverse_rows',0,'effect_rows',0)
  );
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5ordinary_admission(text,text,text,text,text,text,text,boolean,text,text,text,text) FROM PUBLIC;


-- Minimal scratch-only ordinary forward-write binding for W5-03 holder
-- commit/rollback and post-seal no-append probes.  This is not a production
-- forward runtime, PinC, CAD, or multi-key write pipeline.  It supports one
-- canonical target key per admitted step.
CREATE FUNCTION w5spike.w5ordinary_forward_write(
  p_snapshot_id text,
  p_consumer_fiber text,
  p_consumer_episode text,
  p_target_key text,
  p_provider_fiber text,
  p_provider_episode text,
  p_contract_digest text,
  p_caller_target_equals_committed_view boolean,
  p_caller_omega_digest text,
  p_captured_pin_id text,
  p_captured_pin_digest text,
  p_op_class text,
  p_forward_effect_id text,
  p_forward_effect_version bigint,
  p_forward_payload jsonb,
  p_inverse_input_hash text,
  p_inverse_descriptor_digest text,
  p_observed_domain_digest text
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
  v_snap RECORD;
  v_locked RECORD;
  v_snapshot_found boolean;
  v_target_lock_found boolean;
  v_pin_present boolean := false;
  v_pin_valid boolean := false;
  v_provider_lifecycle text := 'absent';
  v_retire_requested boolean := true;
  v_inverse_intake_sealed boolean := true;
  v_decision text := 'reject';
  v_rejection text := 'provider_unavailable';
  v_seq bigint := 0;
  v_forward_inverse_rows integer := 0;
  v_effect_rows integer := 0;
  v_restore jsonb := '{}'::jsonb;
  v_expected_domain_digest text;
  v_target_payload_digest text := '';
  v_drift_after_snapshot boolean := false;
BEGIN
  IF session_user <> 'w5_ordinary' THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','rejection_class','w5_ordinary_required','forward_inverse_rows',0,'effect_rows',0);
  END IF;
  IF p_snapshot_id IS NULL OR btrim(p_snapshot_id) = ''
     OR p_consumer_fiber IS NULL OR btrim(p_consumer_fiber) = ''
     OR p_consumer_episode IS NULL OR btrim(p_consumer_episode) = ''
     OR p_target_key IS NULL OR p_target_key !~ '^[A-Za-z0-9_.:/-]+$'
     OR p_provider_fiber IS NULL OR btrim(p_provider_fiber) = ''
     OR p_provider_episode IS NULL OR btrim(p_provider_episode) = ''
     OR p_contract_digest IS NULL OR btrim(p_contract_digest) = ''
     OR p_caller_omega_digest IS NULL OR btrim(p_caller_omega_digest) = ''
     OR p_caller_target_equals_committed_view IS NULL
     OR p_op_class IS NULL OR btrim(p_op_class) = ''
     OR p_forward_effect_id IS NULL OR btrim(p_forward_effect_id) = ''
     OR p_forward_effect_version IS NULL OR p_forward_effect_version < 0
     OR p_forward_payload IS NULL
     OR p_inverse_input_hash IS NULL OR p_inverse_input_hash !~ '^[0-9a-f]{64}$'
     OR p_inverse_descriptor_digest IS NULL OR p_inverse_descriptor_digest !~ '^[0-9a-f]{64}$'
     OR p_observed_domain_digest IS NULL OR p_observed_domain_digest !~ '^[0-9a-f]{64}$' THEN
    RETURN jsonb_build_object('outcome','INVALID_INPUT','forward_inverse_rows',0,'effect_rows',0);
  END IF;

  v_expected_domain_digest := encode(sha256(convert_to('["' || p_target_key || '"]', 'UTF8')), 'hex');
  IF p_observed_domain_digest <> v_expected_domain_digest THEN
    RETURN jsonb_build_object('outcome','INVALID_INPUT','reason','observed_domain_digest does not match single canonical target key','forward_inverse_rows',0,'effect_rows',0);
  END IF;

  -- Single statement-level admission snapshot.  The episode row is locked
  -- FOR SHARE through the caller transaction.  Target/pin values are joined
  -- in this same statement for admission facts; the target row is then locked
  -- and revalidated before any forward write.
  SELECT e.lifecycle_state AS provider_lifecycle,
         e.retire_requested AS provider_retire_requested,
         e.inverse_intake_sealed AS provider_inverse_intake_sealed,
         pin.pin_id AS joined_pin_id,
         pin.status AS joined_pin_status,
         pin.contract_digest AS joined_pin_contract_digest,
         pin.pinned_committed_view_digest AS joined_pin_digest,
         t.target_key AS snapshot_target_key,
         t.owner_effect_id AS snapshot_owner_effect_id,
         t.owner_effect_version AS snapshot_owner_effect_version,
         t.payload_state AS snapshot_payload_state,
         t.target_version AS snapshot_target_version
  INTO v_snap
  FROM w5spike.episode AS e
  LEFT JOIN w5spike.w5_fixture_pinc_rely AS pin
    ON pin.pin_id = p_captured_pin_id
   AND pin.consumer_fiber = p_consumer_fiber
   AND pin.consumer_episode = p_consumer_episode
   AND pin.key = p_target_key
   AND pin.provider_fiber = p_provider_fiber
   AND pin.provider_episode = p_provider_episode
  LEFT JOIN w5spike.effect_target AS t
    ON t.target_key = p_target_key
  WHERE e.fiber_id = p_provider_fiber
    AND e.episode_id = p_provider_episode
  FOR SHARE OF e;

  v_snapshot_found := FOUND;
  IF v_snapshot_found THEN
    v_provider_lifecycle := v_snap.provider_lifecycle;
    v_retire_requested := v_snap.provider_retire_requested;
    v_inverse_intake_sealed := v_snap.provider_inverse_intake_sealed;
    v_pin_present := v_snap.joined_pin_id IS NOT NULL;
    v_pin_valid := v_pin_present
      AND v_snap.joined_pin_status IN ('captured','valid')
      AND v_snap.joined_pin_contract_digest = p_contract_digest
      AND v_snap.joined_pin_digest = p_captured_pin_digest;
    IF v_snap.snapshot_payload_state IS NOT NULL THEN
      v_target_payload_digest := encode(sha256(convert_to(v_snap.snapshot_payload_state::text, 'UTF8')), 'hex');
    END IF;
  END IF;

  IF NOT v_snapshot_found THEN
    v_decision := 'reject';
    v_rejection := 'provider_unavailable';
  ELSIF v_provider_lifecycle <> 'Active' THEN
    v_decision := 'reject';
    v_rejection := CASE WHEN v_provider_lifecycle = 'Unloading' THEN 'provider_retiring' ELSE 'provider_unavailable' END;
  ELSIF v_retire_requested OR v_inverse_intake_sealed THEN
    v_decision := 'reject';
    v_rejection := 'provider_retiring';
  ELSIF NOT p_caller_target_equals_committed_view THEN
    v_decision := 'reject';
    v_rejection := 'resolution_drift_pending';
  ELSIF p_captured_pin_id IS NOT NULL AND NOT v_pin_valid THEN
    v_decision := 'reject';
    v_rejection := 'invalid_captured_pin';
  ELSE
    v_decision := 'admit';
    v_rejection := NULL;
  END IF;

  IF v_decision = 'admit' THEN
    -- Single-key canonical serialization.  The advisory key lock also covers
    -- the absent-target insert case; an existing target row is then locked
    -- FOR UPDATE before sequence allocation and the paired writes.
    PERFORM pg_advisory_xact_lock(1718050002, hashtext(p_target_key));
    SELECT target_key, owner_effect_id, owner_effect_version, payload_state, target_version
    INTO v_locked
    FROM w5spike.effect_target
    WHERE target_key = p_target_key
    FOR UPDATE;
    v_target_lock_found := FOUND;

    v_drift_after_snapshot :=
      (v_snap.snapshot_target_key IS NOT NULL) IS DISTINCT FROM v_target_lock_found
      OR (v_target_lock_found AND (
           v_locked.owner_effect_id IS DISTINCT FROM v_snap.snapshot_owner_effect_id
        OR v_locked.owner_effect_version IS DISTINCT FROM v_snap.snapshot_owner_effect_version
        OR v_locked.payload_state IS DISTINCT FROM v_snap.snapshot_payload_state
        OR v_locked.target_version IS DISTINCT FROM v_snap.snapshot_target_version
      ));
    IF v_drift_after_snapshot THEN
      v_decision := 'reject';
      v_rejection := 'resolution_drift_pending';
    END IF;
  END IF;

  IF v_decision = 'admit' THEN
    SELECT COALESCE(max(seq), 0) + 1
    INTO v_seq
    FROM w5spike.inverse_ledger
    WHERE fiber_id = p_provider_fiber
      AND episode_id = p_provider_episode;

    v_restore := jsonb_build_object(
      p_target_key, jsonb_build_object(
        'prior_present',v_target_lock_found,
        'owner_effect_id',CASE WHEN v_target_lock_found THEN v_locked.owner_effect_id ELSE NULL END,
        'owner_effect_version',CASE WHEN v_target_lock_found THEN v_locked.owner_effect_version ELSE NULL END,
        'target_version',CASE WHEN v_target_lock_found THEN v_locked.target_version ELSE NULL END,
        'payload',CASE WHEN v_target_lock_found THEN v_locked.payload_state ELSE NULL END,
        'scratch_surrogate',true
      )
    );

    INSERT INTO w5spike.inverse_ledger (
      fiber_id, episode_id, seq, effect_id, effect_version, input_hash, descriptor_digest,
      inverse_kind, status, target_keys, observed_domain_digest, restore_state, diagnostic
    ) VALUES (
      p_provider_fiber, p_provider_episode, v_seq, p_forward_effect_id, p_forward_effect_version,
      p_inverse_input_hash, p_inverse_descriptor_digest, 'pg_native_restore', 'pending',
      jsonb_build_array(to_jsonb(p_target_key)), p_observed_domain_digest, v_restore,
      jsonb_build_object('origin','ordinary_forward_write_scratch_surrogate','snapshot_id',p_snapshot_id)
    );
    v_forward_inverse_rows := 1;

    IF v_target_lock_found THEN
      UPDATE w5spike.effect_target
      SET owner_effect_id = p_forward_effect_id,
          owner_effect_version = p_forward_effect_version,
          payload_state = p_forward_payload,
          target_version = v_locked.target_version + 1
      WHERE target_key = p_target_key;
    ELSE
      INSERT INTO w5spike.effect_target (target_key, owner_effect_id, owner_effect_version, payload_state, target_version)
      VALUES (p_target_key, p_forward_effect_id, p_forward_effect_version, p_forward_payload, 1);
    END IF;
    v_effect_rows := 1;
  END IF;

  INSERT INTO w5spike.w5_fixture_admission_snapshot (
    consumer_fiber, consumer_episode, key, provider_fiber, provider_episode,
    contract_digest, caller_target_equals_committed_view, caller_omega_digest,
    captured_pin_valid, captured_pin_digest, provider_lifecycle, retire_requested,
    inverse_intake_sealed, op_class, snapshot_id, admission_decision, rejection_class
  ) VALUES (
    p_consumer_fiber, p_consumer_episode, p_target_key, p_provider_fiber, p_provider_episode,
    p_contract_digest, p_caller_target_equals_committed_view, p_caller_omega_digest,
    v_pin_valid, COALESCE(p_captured_pin_digest, ''), v_provider_lifecycle, v_retire_requested,
    v_inverse_intake_sealed, p_op_class, p_snapshot_id, v_decision, v_rejection
  );

  RETURN jsonb_build_object(
    'outcome',v_decision,
    'snapshot_id',p_snapshot_id,
    'snapshot_fields',jsonb_build_object(
      'provider_lifecycle',v_provider_lifecycle,
      'retire_requested',v_retire_requested,
      'inverse_intake_sealed',v_inverse_intake_sealed,
      'caller_target_equals_committed_view',p_caller_target_equals_committed_view,
      'caller_omega_digest',p_caller_omega_digest,
      'captured_pin_present',v_pin_present,
      'captured_pin_valid',v_pin_valid,
      'captured_pin_digest',COALESCE(p_captured_pin_digest,''),
      'contract_digest',p_contract_digest,
      'op_class',p_op_class,
      'target_present_in_snapshot',(v_snap.snapshot_target_key IS NOT NULL),
      'target_payload_digest',v_target_payload_digest,
      'single_statement_snapshot',true
    ),
    'rejection_class',v_rejection,
    'reject_receipt',CASE WHEN v_decision = 'reject' THEN p_snapshot_id ELSE NULL END,
    'admit_receipt',CASE WHEN v_decision = 'admit' THEN p_snapshot_id ELSE NULL END,
    'forward_inverse_rows',v_forward_inverse_rows,
    'effect_rows',v_effect_rows,
    'write_delta',jsonb_build_object('forward_inverse_rows',v_forward_inverse_rows,'effect_rows',v_effect_rows),
    'zero_write_delta',CASE WHEN v_decision = 'reject' THEN jsonb_build_object('forward_inverse_rows',0,'effect_rows',0) ELSE to_jsonb(false) END,
    'seq',CASE WHEN v_decision = 'admit' THEN v_seq ELSE NULL END,
    'target_key',p_target_key,
    'lock_facts',jsonb_build_object(
      'episode_lock_mode','FOR SHARE',
      'episode_lock_scope','caller_transaction',
      'statement_level_snapshot',true,
      'canonical_target_locks',jsonb_build_array(to_jsonb(p_target_key)),
      'target_key_serialization','scratch_advisory_xact_lock',
      'target_row_lock_mode',CASE WHEN v_decision = 'admit' AND v_target_lock_found THEN 'FOR UPDATE' WHEN v_decision = 'admit' THEN 'absent_key_advisory_only' ELSE 'not_taken_after_reject' END,
      'seq_allocation_after_locks',true,
      'single_key_spike_only',true
    ),
    'post_seal_no_append',(v_inverse_intake_sealed AND v_forward_inverse_rows = 0),
    'scratch_surrogate',true,
    'not_production_forward_runtime',true
  );
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5ordinary_forward_write(text,text,text,text,text,text,text,boolean,text,text,text,text,text,bigint,jsonb,text,text,text) FROM PUBLIC;

RESET ROLE;
