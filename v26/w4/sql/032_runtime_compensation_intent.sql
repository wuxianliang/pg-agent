-- v26 W4 spike-only CompensationIntentTx PLANNED subset.
-- This entrypoint never performs external IO and never marks an inverse
-- consumed.  It validates seal, inverse identity/fence, and PG-decidable
-- target ownership under the frozen lock order before writing PLANNED.

SET ROLE w4_catalog_owner;

CREATE FUNCTION w4spike.w4ep_compensation_intent_planned(
  p_execution_id text,
  p_attempt integer,
  p_fiber_id text,
  p_episode_id text,
  p_inverse_seq bigint,
  p_idempotency_key text,
  p_input_hash text,
  p_fencing_token bigint,
  p_descriptor_digest text
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = w4spike, pg_catalog
AS $$
DECLARE
  v_authority_scope text;
  v_marker_held boolean;
  v_episode RECORD;
  v_inverse_failed_count integer;
  v_already_sealed boolean := false;
  v_acquire_scan_count integer := 0;
  v_compensation_scan_count integer := 0;
  v_active_acquire_count integer := 0;
  v_active_compensation_count integer := 0;
  v_blocking_acquire_ids text[] := '{}'::text[];
  v_blocking_compensation_ids text[] := '{}'::text[];
  v_needs_seal boolean := false;
  v_sealed_in_this_tx boolean := false;
  v_inverse RECORD;
  v_inverse_found boolean := false;
  v_target RECORD;
  v_target_found boolean := false;
  v_existing RECORD;
  v_max_other_fence bigint;
  v_inserted boolean;
  v_reject_reason text;
  v_reject_diagnostic jsonb;
  v_progress_index bigint;
  v_receipt_id text;
  v_step_key text;
  v_seal_json jsonb;
BEGIN
  IF p_execution_id IS NULL OR btrim(p_execution_id) = ''
     OR p_attempt IS NULL OR p_attempt <= 0
     OR p_fiber_id IS NULL OR btrim(p_fiber_id) = ''
     OR p_episode_id IS NULL OR btrim(p_episode_id) = ''
     OR p_inverse_seq IS NULL OR p_inverse_seq <= 0
     OR p_idempotency_key IS NULL OR btrim(p_idempotency_key) = ''
     OR p_input_hash IS NULL OR btrim(p_input_hash) = ''
     OR p_fencing_token IS NULL OR p_fencing_token <= 0
     OR p_descriptor_digest IS NULL OR btrim(p_descriptor_digest) = '' THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_INPUT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','invalid compensation intent input; positive fencing token required')
    );
  END IF;

  IF session_user <> 'w4_owner' OR current_setting('transaction_isolation') <> 'read committed' THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_ROOT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','trusted w4_owner read-committed root context required')
    );
  END IF;

  SELECT authority_scope INTO v_authority_scope
  FROM w4spike.cordis_authority
  WHERE authority_scope = 'w4-spike-cordis'
  FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object(
      'outcome','ERROR',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','authority singleton missing')
    );
  END IF;

  SELECT EXISTS (
    SELECT 1 FROM pg_catalog.pg_locks
    WHERE locktype = 'advisory'
      AND database = (SELECT oid FROM pg_catalog.pg_database WHERE datname = current_database())
      AND classid = 1463025665
      AND objid = pg_backend_pid()
      AND objsubid = 2
      AND pid = pg_backend_pid()
      AND granted
  ) INTO v_marker_held;
  IF v_marker_held THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_ROOT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','transaction root marker already held')
    );
  END IF;
  IF NOT pg_try_advisory_xact_lock(1463025665, pg_backend_pid()) THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_ROOT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','cannot acquire transaction root marker')
    );
  END IF;

  SELECT fiber_id, episode_id, lifecycle_state, inverse_intake_sealed, outcome, episode_version
  INTO v_episode
  FROM w4spike.episode
  WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id
  FOR UPDATE;

  IF NOT FOUND OR v_episode.lifecycle_state <> 'Unloading' THEN
    RETURN jsonb_build_object(
      'outcome','COMP_INTENT_REJECT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','episode missing or not locked in Unloading','episode_found',FOUND,'locked_lifecycle_state',v_episode.lifecycle_state),
      'observed_episode_version',v_episode.episode_version::text
    );
  END IF;

  v_already_sealed := v_episode.inverse_intake_sealed;

  SELECT count(*) INTO v_inverse_failed_count
  FROM w4spike.inverse_ledger
  WHERE fiber_id = p_fiber_id
    AND episode_id = p_episode_id
    AND status = 'inverse_failed';

  v_seal_json := jsonb_build_object(
    'already_sealed',v_already_sealed,
    'sealed_in_this_tx',false,
    'sealable',false,
    'defer',false,
    'acquire_scan_count',0,
    'compensation_scan_count',0,
    'active_acquire_count',0,
    'active_compensation_count',0,
    'blocking_acquire_ids','[]'::jsonb,
    'blocking_compensation_ids','[]'::jsonb,
    'scan_short_circuited',false,
    'scan_performed',false
  );

  IF v_inverse_failed_count > 0 THEN
    RETURN jsonb_build_object(
      'outcome','BLOCKED_INVERSE_FAILED',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('primary_precedence','inverse_failed_before_structure','inverse_failed_count',v_inverse_failed_count),
      'observed_episode_version',v_episode.episode_version::text,
      'inverse_seq',p_inverse_seq::text,
      'seal',v_seal_json
    );
  END IF;

  IF NOT v_already_sealed THEN
    SELECT
      count(*)::integer,
      count(*) FILTER (WHERE settlement_status IN ('planned','claimed','dispatched','unknown'))::integer,
      COALESCE(
        array_agg(execution_id || ':' || attempt::text ORDER BY execution_id || ':' || attempt::text)
          FILTER (WHERE settlement_status IN ('planned','claimed','dispatched','unknown')),
        '{}'::text[]
      )
    INTO v_acquire_scan_count, v_active_acquire_count, v_blocking_acquire_ids
    FROM w4spike.acquire_intent
    WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;

    SELECT
      count(*)::integer,
      count(*) FILTER (WHERE compensation_status IN ('planned','claimed','dispatched','unknown'))::integer,
      COALESCE(
        array_agg(execution_id || ':' || attempt::text ORDER BY execution_id || ':' || attempt::text)
          FILTER (WHERE compensation_status IN ('planned','claimed','dispatched','unknown')),
        '{}'::text[]
      )
    INTO v_compensation_scan_count, v_active_compensation_count, v_blocking_compensation_ids
    FROM w4spike.compensation_intent
    WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;

    v_seal_json := jsonb_build_object(
      'already_sealed',false,
      'sealed_in_this_tx',false,
      'sealable',(v_active_acquire_count = 0 AND v_active_compensation_count = 0),
      'defer',(v_active_acquire_count <> 0 OR v_active_compensation_count <> 0),
      'acquire_scan_count',v_acquire_scan_count,
      'compensation_scan_count',v_compensation_scan_count,
      'active_acquire_count',v_active_acquire_count,
      'active_compensation_count',v_active_compensation_count,
      'blocking_acquire_ids',to_jsonb(v_blocking_acquire_ids),
      'blocking_compensation_ids',to_jsonb(v_blocking_compensation_ids),
      'unknown_or_unclassified_ids',jsonb_build_object('acquire','{}'::text[],'compensation','{}'::text[]),
      'scan_short_circuited',false,
      'scan_performed',true
    );

    IF v_active_acquire_count <> 0 OR v_active_compensation_count <> 0 THEN
      SELECT COALESCE(max(progress_index), 0) + 1 INTO v_progress_index
      FROM w4spike.lifecycle_progress
      WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;
      v_step_key := 'compensation-intent:' || p_execution_id || ':' || p_attempt::text || ':defer-seal';
      v_receipt_id := 'w4spike:defer-seal:compensation:' || p_fiber_id || ':' || p_episode_id || ':' || v_progress_index::text;
      PERFORM w4spike.w4write_receipt_row(
        v_receipt_id, p_fiber_id, p_episode_id, v_step_key, p_input_hash, 'defer',
        jsonb_build_object('seal',v_seal_json,'execution_id',p_execution_id,'attempt',p_attempt::text)
      );
      PERFORM w4spike.w4write_progress_row(
        p_fiber_id, p_episode_id, v_progress_index, 'W4-Inverse-Seal', 'CompensationIntentTx',
        v_step_key, 'no-advance', v_receipt_id,
        jsonb_build_object('seal',v_seal_json)
      );
      RETURN jsonb_build_object(
        'outcome','DEFER_UNTIL_SEALED',
        'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
        'write_summary',jsonb_build_object('receipt_journal_inserted',1,'lifecycle_progress_inserted',1,'inverse_target_mutation_count',0),
        'receipt_id',v_receipt_id,
        'diagnostic',jsonb_build_object('reason','active acquisition or compensation intent blocks inverse intake seal'),
        'observed_episode_version',v_episode.episode_version::text,
        'inverse_seq',p_inverse_seq::text,
        'seal',v_seal_json
      );
    END IF;
    v_needs_seal := true;
  ELSE
    v_seal_json := jsonb_build_object(
      'already_sealed',true,
      'sealed_in_this_tx',false,
      'sealable',true,
      'defer',false,
      'acquire_scan_count',0,
      'compensation_scan_count',0,
      'active_acquire_count',0,
      'active_compensation_count',0,
      'blocking_acquire_ids','[]'::jsonb,
      'blocking_compensation_ids','[]'::jsonb,
      'unknown_or_unclassified_ids',jsonb_build_object('acquire','{}'::text[],'compensation','{}'::text[]),
      'scan_short_circuited',false,
      'scan_performed',false
    );
  END IF;

  SELECT fiber_id, episode_id, seq, effect_id, effect_version, target_key,
         observed_domain, input_hash, descriptor_digest, descriptor_version,
         before_owner_effect_id, before_owner_effect_version, before_state,
         inverse_kind, status
  INTO v_inverse
  FROM w4spike.inverse_ledger
  WHERE fiber_id = p_fiber_id
    AND episode_id = p_episode_id
    AND seq = p_inverse_seq
  FOR UPDATE;

  v_inverse_found := FOUND;

  -- Descriptor target keys are locked immediately after the inverse row and
  -- before validation.  W4's physical inverse descriptor has one target key,
  -- so this singleton lock is already in canonical ascending order.  The lock
  -- is taken even when validation later rejects input_hash, fence, or
  -- ownership; validation must not move ahead of the frozen lock tier.
  IF v_inverse_found THEN
    SELECT target_key, observed_domain, owner_effect_id, owner_effect_version, payload_state, target_version
    INTO v_target
    FROM w4spike.effect_target
    WHERE target_key = v_inverse.target_key
    FOR UPDATE;
    v_target_found := FOUND;
  END IF;

  -- A committed exact same (execution_id,attempt,input_hash) PLANNED row is
  -- adopted before inverse-state/fence/ownership validation.  This is the
  -- spike-local commit-unknown idempotence subset and is deliberately zero
  -- delta; in particular it must not write a new seal flag.
  SELECT execution_id, attempt, fiber_id, episode_id, inverse_seq, idempotency_key, input_hash, fencing_token, compensation_status
  INTO v_existing
  FROM w4spike.compensation_intent
  WHERE execution_id = p_execution_id AND attempt = p_attempt;

  IF FOUND THEN
    IF v_existing.fiber_id = p_fiber_id
       AND v_existing.episode_id = p_episode_id
       AND v_existing.inverse_seq = p_inverse_seq
       AND v_existing.idempotency_key = p_idempotency_key
       AND v_existing.input_hash = p_input_hash THEN
      RETURN jsonb_build_object(
        'outcome','EXACT_RETRY_ADOPTED',
        'operation','compensation_intent_planned',
        'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
        'write_summary',jsonb_build_object('zero_delta',true,'adopted_existing','compensation_intent'),
        'receipt_id',NULL,
        'diagnostic',jsonb_build_object('adoption_kind','exact_duplicate_compensation_planned'),
        'observed_episode_version',v_episode.episode_version::text,
        'inverse_seq',p_inverse_seq::text,
        'seal',v_seal_json
      );
    END IF;
    RETURN jsonb_build_object(
      'outcome','IDENTITY_CONFLICT',
      'operation','compensation_intent_planned',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','same execution/attempt exists with different compensation identity','execution_id',p_execution_id,'attempt',p_attempt::text,'existing_input_hash',v_existing.input_hash,'presented_input_hash',p_input_hash),
      'observed_episode_version',v_episode.episode_version::text,
      'inverse_seq',p_inverse_seq::text,
      'seal',v_seal_json
    );
  END IF;

  v_reject_reason := NULL;
  v_reject_diagnostic := '{}'::jsonb;
  IF NOT v_inverse_found THEN
    v_reject_reason := 'inverse row missing';
    v_reject_diagnostic := jsonb_build_object('reason',v_reject_reason,'inverse_seq',p_inverse_seq::text);
  ELSIF v_inverse.status <> 'pending' THEN
    v_reject_reason := 'inverse row is not pending';
    v_reject_diagnostic := jsonb_build_object('reason',v_reject_reason,'status',v_inverse.status);
  ELSIF v_inverse.input_hash <> p_input_hash OR v_inverse.descriptor_digest <> p_descriptor_digest THEN
    v_reject_reason := 'inverse input_hash/descriptor identity mismatch';
    v_reject_diagnostic := jsonb_build_object(
      'reason',v_reject_reason,
      'expected_input_hash',v_inverse.input_hash,
      'presented_input_hash',p_input_hash,
      'expected_descriptor_digest',v_inverse.descriptor_digest,
      'presented_descriptor_digest',p_descriptor_digest
    );
  END IF;

  IF v_reject_reason IS NULL THEN
    SELECT max(fencing_token) INTO v_max_other_fence
    FROM w4spike.compensation_intent
    WHERE fiber_id = p_fiber_id
      AND episode_id = p_episode_id
      AND inverse_seq = p_inverse_seq
      AND NOT (execution_id = p_execution_id AND attempt = p_attempt);
    IF v_max_other_fence IS NOT NULL AND p_fencing_token <= v_max_other_fence THEN
      v_reject_reason := 'stale compensation fencing token';
      v_reject_diagnostic := jsonb_build_object('reason',v_reject_reason,'presented_fencing_token',p_fencing_token::text,'max_existing_fencing_token',v_max_other_fence::text);
    END IF;
  END IF;

  IF v_reject_reason IS NULL THEN
    IF NOT v_target_found THEN
      v_reject_reason := 'target missing';
      v_reject_diagnostic := jsonb_build_object('reason',v_reject_reason,'target_key',v_inverse.target_key);
    ELSIF v_target.owner_effect_id <> v_inverse.effect_id
       OR v_target.owner_effect_version <> v_inverse.effect_version
       OR v_target.observed_domain <> v_inverse.observed_domain THEN
      v_reject_reason := 'target ownership mismatch';
      v_reject_diagnostic := jsonb_build_object(
        'reason',v_reject_reason,
        'target_key',v_inverse.target_key,
        'expected_owner_effect_id',v_inverse.effect_id,
        'observed_owner_effect_id',v_target.owner_effect_id,
        'expected_owner_effect_version',v_inverse.effect_version::text,
        'observed_owner_effect_version',v_target.owner_effect_version::text,
        'expected_observed_domain',v_inverse.observed_domain,
        'observed_domain',v_target.observed_domain
      );
    END IF;
  END IF;

  IF v_reject_reason IS NOT NULL THEN
    RETURN jsonb_build_object(
      'outcome','COMP_INTENT_REJECT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',v_reject_diagnostic,
      'observed_episode_version',v_episode.episode_version::text,
      'inverse_seq',p_inverse_seq::text,
      'seal',v_seal_json
    );
  END IF;

  -- Validation has passed.  Insert PLANNED first; only after the insert is
  -- known successful write the seal flag.  Both rows remain in the same
  -- uncommitted top-level atomic write set, while every validation/conflict
  -- return above stays exactly zero-delta.
  v_inserted := w4spike.w4write_compensation_intent(
    p_execution_id, p_attempt, p_fiber_id, p_episode_id, p_inverse_seq,
    p_idempotency_key, p_input_hash, p_fencing_token, 'planned', '{}'::jsonb
  );

  IF NOT v_inserted THEN
    RETURN jsonb_build_object(
      'outcome','IDENTITY_CONFLICT',
      'operation','compensation_intent_planned',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','concurrent compensation identity conflict','execution_id',p_execution_id,'attempt',p_attempt::text),
      'observed_episode_version',v_episode.episode_version::text,
      'inverse_seq',p_inverse_seq::text,
      'seal',v_seal_json
    );
  END IF;

  IF v_needs_seal THEN
    v_sealed_in_this_tx := w4spike.w4seal_inverse_intake(p_fiber_id, p_episode_id);
    IF NOT v_sealed_in_this_tx THEN
      RAISE EXCEPTION 'w4 compensation seal leaf did not update exactly the locked unsealed episode' USING ERRCODE = 'W4C01';
    END IF;
  END IF;

  v_seal_json := jsonb_build_object(
    'already_sealed',v_already_sealed,
    'sealed_in_this_tx',v_sealed_in_this_tx,
    'sealable',true,
    'defer',false,
    'acquire_scan_count',v_acquire_scan_count,
    'compensation_scan_count',v_compensation_scan_count,
    'active_acquire_count',v_active_acquire_count,
    'active_compensation_count',v_active_compensation_count,
    'blocking_acquire_ids',to_jsonb(v_blocking_acquire_ids),
    'blocking_compensation_ids',to_jsonb(v_blocking_compensation_ids),
    'unknown_or_unclassified_ids',jsonb_build_object('acquire','{}'::text[],'compensation','{}'::text[]),
    'scan_short_circuited',false,
    'scan_performed',NOT v_already_sealed
  );

  RETURN jsonb_build_object(
    'outcome','compensation_planned_success',
    'operation','compensation_intent_planned',
    'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
    'write_summary',jsonb_build_object('compensation_intent_inserted',1,'episode_seal_updated',CASE WHEN v_sealed_in_this_tx THEN 1 ELSE 0 END,'receipt_journal_inserted',0,'lifecycle_progress_inserted',0,'consumed_mutation_count',0),
    'receipt_id',NULL,
    'diagnostic',jsonb_build_object('external_io',false),
    'observed_episode_version',v_episode.episode_version::text,
    'inverse_seq',p_inverse_seq::text,
    'seal',v_seal_json,
    'decision_facts',jsonb_build_object('execution_id',p_execution_id,'attempt',p_attempt::text,'fencing_token',p_fencing_token::text,'ownership_validated',true)
  );
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4ep_compensation_intent_planned(text,integer,text,text,bigint,text,text,bigint,text) FROM PUBLIC;

RESET ROLE;
