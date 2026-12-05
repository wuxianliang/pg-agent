-- v26 W4 spike-only runtime transaction entrypoints: inverse-bearing forward
-- write and ProcessIntentTx PLANNED subset.  Neither entrypoint takes the
-- Cordis authority row; both use the consumer episode FOR SHARE admission
-- shape frozen for this spike.

SET ROLE w4_catalog_owner;

CREATE FUNCTION w4spike.w4ep_invoke_inverse_write(
  p_effects jsonb,
  p_prewrite_delay_ms integer
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = w4spike, pg_catalog
AS $$
DECLARE
  v_iter RECORD;
  v_first jsonb;
  v_fiber_id text;
  v_episode_id text;
  v_episode_lock RECORD;
  v_admission RECORD;
  v_marker_held boolean;
  v_duplicate_count integer;
  v_keys text[] := '{}'::text[];
  v_target RECORD;
  v_target_found boolean;
  v_new_target_version bigint;
  v_effect_count integer := 0;
  v_inserted_target_count integer := 0;
  v_updated_target_count integer := 0;
  v_seq bigint;
  v_first_seq bigint;
  v_last_seq bigint;
  v_seq_texts text[] := '{}'::text[];
  v_receipt_id text;
  v_root_input_hash text;
BEGIN
  IF p_effects IS NULL
     OR jsonb_typeof(p_effects) IS DISTINCT FROM 'array'
     OR jsonb_array_length(p_effects) = 0
     OR p_prewrite_delay_ms IS NULL OR p_prewrite_delay_ms < 0 THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_INPUT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','p_effects must be a non-empty JSON array and prewrite delay non-negative')
    );
  END IF;

  -- Complete normalization before any row lock, sequence allocation, or write.
  -- Every required field, JSON type, batch-wide episode identity, inverse kind,
  -- and positive integer shape is checked in this pre-lock section.
  FOR v_iter IN
    SELECT value, ordinality
    FROM jsonb_array_elements(p_effects) WITH ORDINALITY
  LOOP
    IF jsonb_typeof(v_iter.value) IS DISTINCT FROM 'object' THEN
      RETURN jsonb_build_object(
        'outcome','INVALID_INPUT',
        'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
        'write_summary',jsonb_build_object('zero_delta',true),
        'receipt_id',NULL,
        'diagnostic',jsonb_build_object('reason','effect element is not a JSON object','effect_index',v_iter.ordinality)
      );
    END IF;

    IF NOT (v_iter.value ? 'fiber_id') OR jsonb_typeof(v_iter.value -> 'fiber_id') <> 'string'
       OR NOT (v_iter.value ? 'episode_id') OR jsonb_typeof(v_iter.value -> 'episode_id') <> 'string'
       OR NOT (v_iter.value ? 'effect_id') OR jsonb_typeof(v_iter.value -> 'effect_id') <> 'string'
       OR NOT (v_iter.value ? 'target_key') OR jsonb_typeof(v_iter.value -> 'target_key') <> 'string'
       OR NOT (v_iter.value ? 'observed_domain') OR jsonb_typeof(v_iter.value -> 'observed_domain') <> 'string'
       OR NOT (v_iter.value ? 'input_hash') OR jsonb_typeof(v_iter.value -> 'input_hash') <> 'string'
       OR NOT (v_iter.value ? 'descriptor_digest') OR jsonb_typeof(v_iter.value -> 'descriptor_digest') <> 'string'
       OR NOT (v_iter.value ? 'before_owner_effect_id') OR jsonb_typeof(v_iter.value -> 'before_owner_effect_id') <> 'string'
       OR NOT (v_iter.value ? 'inverse_kind') OR jsonb_typeof(v_iter.value -> 'inverse_kind') <> 'string'
       OR btrim(COALESCE(v_iter.value ->> 'fiber_id','')) = ''
       OR btrim(COALESCE(v_iter.value ->> 'episode_id','')) = ''
       OR btrim(COALESCE(v_iter.value ->> 'effect_id','')) = ''
       OR btrim(COALESCE(v_iter.value ->> 'target_key','')) = ''
       OR btrim(COALESCE(v_iter.value ->> 'observed_domain','')) = ''
       OR btrim(COALESCE(v_iter.value ->> 'input_hash','')) = ''
       OR btrim(COALESCE(v_iter.value ->> 'descriptor_digest','')) = ''
       OR btrim(COALESCE(v_iter.value ->> 'before_owner_effect_id','')) = ''
       OR (v_iter.value ->> 'inverse_kind') <> 'restore_before_state'
       OR NOT (v_iter.value ? 'before_state') OR jsonb_typeof(v_iter.value -> 'before_state') IS NULL OR jsonb_typeof(v_iter.value -> 'before_state') = 'null'
       OR NOT (v_iter.value ? 'after_state') OR jsonb_typeof(v_iter.value -> 'after_state') IS NULL OR jsonb_typeof(v_iter.value -> 'after_state') = 'null'
       OR COALESCE(v_iter.value ->> 'effect_version','') !~ '^[0-9]+$'
       OR COALESCE(v_iter.value ->> 'descriptor_version','') !~ '^[0-9]+$'
       OR COALESCE(v_iter.value ->> 'before_owner_effect_version','') !~ '^[0-9]+$'
       OR COALESCE(v_iter.value ->> 'program_order','') !~ '^[0-9]+$'
       OR (v_iter.value ->> 'program_order')::integer <= 0 THEN
      RETURN jsonb_build_object(
        'outcome','INVALID_INPUT',
        'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
        'write_summary',jsonb_build_object('zero_delta',true),
        'receipt_id',NULL,
        'diagnostic',jsonb_build_object('reason','effect element failed frozen field/type validation','effect_index',v_iter.ordinality)
      );
    END IF;
  END LOOP;

  v_first := p_effects -> 0;
  v_fiber_id := v_first ->> 'fiber_id';
  v_episode_id := v_first ->> 'episode_id';

  SELECT count(*) INTO v_duplicate_count
  FROM (
    SELECT value ->> 'fiber_id' AS fiber_id, value ->> 'episode_id' AS episode_id
    FROM jsonb_array_elements(p_effects)
    GROUP BY 1, 2
  ) AS identities;
  IF v_duplicate_count <> 1 THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_INPUT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','all effects must share one fiber/episode identity')
    );
  END IF;

  SELECT count(*) INTO v_duplicate_count
  FROM (
    SELECT value ->> 'target_key' AS target_key
    FROM jsonb_array_elements(p_effects)
    GROUP BY 1
    HAVING count(*) > 1
  ) AS duplicates;
  IF v_duplicate_count > 0 THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_INPUT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','duplicate target key in inverse write batch')
    );
  END IF;

  SELECT count(*) INTO v_duplicate_count
  FROM (
    SELECT value ->> 'program_order' AS program_order
    FROM jsonb_array_elements(p_effects)
    GROUP BY 1
    HAVING count(*) > 1
  ) AS duplicates;
  IF v_duplicate_count > 0 THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_INPUT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','duplicate program_order in inverse write batch')
    );
  END IF;

  SELECT count(*) INTO v_duplicate_count
  FROM (
    SELECT (value ->> 'effect_id') AS effect_id, (value ->> 'effect_version') AS effect_version
    FROM jsonb_array_elements(p_effects)
    GROUP BY 1, 2
    HAVING count(*) > 1
  ) AS duplicates;
  IF v_duplicate_count > 0 THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_INPUT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','duplicate effect identity in inverse write batch')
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

  -- Contract first lock: consumer episode row FOR SHARE.  The row values from
  -- this lock statement are not reused for admission; admission is reread in
  -- the single-statement snapshot after the root-entry marker.
  SELECT fiber_id, episode_id INTO v_episode_lock
  FROM w4spike.episode
  WHERE fiber_id = v_fiber_id AND episode_id = v_episode_id
  FOR SHARE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_INPUT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','consumer episode missing','fiber_id',v_fiber_id,'episode_id',v_episode_id)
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

  -- One statement-level admission snapshot after the share lock and root
  -- marker.  The spike has no PinC/AdmissionState carrier, so the available
  -- lifecycle/sealed/retired facts are deliberately read together here.
  SELECT
    e.lifecycle_state,
    e.inverse_intake_sealed,
    e.outcome,
    e.episode_version,
    f.retired AS fiber_retired,
    f.target_version AS fiber_target_version
  INTO v_admission
  FROM w4spike.episode AS e
  LEFT JOIN w4spike.fiber_registry AS f ON f.fiber_id = e.fiber_id
  WHERE e.fiber_id = v_fiber_id AND e.episode_id = v_episode_id;

  IF v_admission.lifecycle_state <> 'Active'
     OR v_admission.inverse_intake_sealed
     OR v_admission.outcome IS NOT NULL
     OR v_admission.fiber_retired IS DISTINCT FROM false THEN
    RETURN jsonb_build_object(
      'outcome','POST_SEAL_REJECT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object(
        'reason','consumer episode/fiber admission is sealed, retiring, closed, or unavailable',
        'lifecycle_state',v_admission.lifecycle_state,
        'inverse_intake_sealed',v_admission.inverse_intake_sealed,
        'fiber_retired',v_admission.fiber_retired
      ),
      'observed_episode_version',v_admission.episode_version::text
    );
  END IF;

  -- Canonical stable-key lock acquisition.  This loop performs no writes and
  -- calls no sequence function; it only takes each distinct target row lock in
  -- lexicographically ascending key order.  Missing rows cannot produce a row
  -- lock in PostgreSQL; they are validated after the scan and insertion races
  -- fail closed through the primary key rather than being silently merged.
  FOR v_iter IN
    SELECT DISTINCT value ->> 'target_key' AS target_key
    FROM jsonb_array_elements(p_effects)
    ORDER BY value ->> 'target_key' ASC
  LOOP
    SELECT target_key INTO v_target
    FROM w4spike.effect_target
    WHERE target_key = v_iter.target_key
    FOR UPDATE;
    v_keys := array_append(v_keys, v_iter.target_key);
  END LOOP;

  -- Post-lock validation of every target/effect identity before the first
  -- business write.  Existing target owner/version/domain must exactly match
  -- the caller-declared before-owner identity.  Missing targets are the one
  -- frozen insertion case; they use the before-owner version only to derive
  -- the initial target_version below.
  FOR v_iter IN
    SELECT value
    FROM jsonb_array_elements(p_effects)
    ORDER BY (value ->> 'program_order')::integer ASC
  LOOP
    SELECT target_key, observed_domain, owner_effect_id, owner_effect_version, payload_state, target_version
    INTO v_target
    FROM w4spike.effect_target
    WHERE target_key = v_iter.value ->> 'target_key';

    IF FOUND THEN
      IF v_target.owner_effect_id <> (v_iter.value ->> 'before_owner_effect_id')
         OR v_target.owner_effect_version <> (v_iter.value ->> 'before_owner_effect_version')::bigint
         OR v_target.observed_domain <> (v_iter.value ->> 'observed_domain') THEN
        RETURN jsonb_build_object(
          'outcome','IDENTITY_CONFLICT',
          'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
          'write_summary',jsonb_build_object('zero_delta',true),
          'receipt_id',NULL,
          'diagnostic',jsonb_build_object(
            'reason','forward target before-owner identity mismatch',
            'target_key',v_iter.value ->> 'target_key',
            'expected_owner_effect_id',v_iter.value ->> 'before_owner_effect_id',
            'observed_owner_effect_id',v_target.owner_effect_id,
            'expected_owner_effect_version',v_iter.value ->> 'before_owner_effect_version',
            'observed_owner_effect_version',v_target.owner_effect_version::text,
            'expected_observed_domain',v_iter.value ->> 'observed_domain',
            'observed_domain',v_target.observed_domain
          ),
          'decision_facts',jsonb_build_object('target_keys_ascending',to_jsonb(v_keys))
        );
      END IF;
    END IF;

    IF EXISTS (
      SELECT 1 FROM w4spike.effect_journal
      WHERE effect_id = v_iter.value ->> 'effect_id'
        AND effect_version = (v_iter.value ->> 'effect_version')::bigint
    ) THEN
      RETURN jsonb_build_object(
        'outcome','IDENTITY_CONFLICT',
        'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
        'write_summary',jsonb_build_object('zero_delta',true),
        'receipt_id',NULL,
        'diagnostic',jsonb_build_object('reason','effect identity already journaled','effect_id',v_iter.value ->> 'effect_id','effect_version',v_iter.value ->> 'effect_version')
      );
    END IF;
  END LOOP;

  -- Mandatory episode share lock and all acquirable target key locks are now
  -- held.  This is the only permitted prewrite delay point.
  IF p_prewrite_delay_ms > 0 THEN
    PERFORM pg_sleep(p_prewrite_delay_ms / 1000.0);
  END IF;

  -- Program-order write loop.  nextval occurs only inside w4append_inverse_row,
  -- once per iteration and only at this point, never in the ordered locking or
  -- validation queries above.
  FOR v_iter IN
    SELECT value
    FROM jsonb_array_elements(p_effects)
    ORDER BY (value ->> 'program_order')::integer ASC
  LOOP
    SELECT target_key, target_version INTO v_target
    FROM w4spike.effect_target
    WHERE target_key = v_iter.value ->> 'target_key';
    v_target_found := FOUND;
    IF v_target_found THEN
      v_new_target_version := v_target.target_version + 1;
      v_updated_target_count := v_updated_target_count + 1;
    ELSE
      v_new_target_version := (v_iter.value ->> 'before_owner_effect_version')::bigint + 1;
      v_inserted_target_count := v_inserted_target_count + 1;
    END IF;

    PERFORM w4spike.w4write_effect_journal(
      v_iter.value ->> 'effect_id',
      (v_iter.value ->> 'effect_version')::bigint,
      v_fiber_id,
      v_episode_id,
      v_iter.value ->> 'target_key',
      v_iter.value ->> 'observed_domain',
      v_iter.value ->> 'input_hash',
      v_iter.value ->> 'descriptor_digest',
      v_iter.value ->> 'before_owner_effect_id',
      (v_iter.value ->> 'before_owner_effect_version')::bigint,
      v_iter.value -> 'before_state',
      v_iter.value -> 'after_state',
      (v_iter.value ->> 'program_order')::integer
    );

    PERFORM w4spike.w4write_effect_target_forward(
      v_iter.value ->> 'target_key',
      v_iter.value ->> 'observed_domain',
      v_iter.value ->> 'effect_id',
      (v_iter.value ->> 'effect_version')::bigint,
      v_iter.value -> 'after_state',
      v_new_target_version
    );

    v_seq := w4spike.w4append_inverse_row(
      v_fiber_id,
      v_episode_id,
      v_iter.value ->> 'effect_id',
      (v_iter.value ->> 'effect_version')::bigint,
      v_iter.value ->> 'target_key',
      v_iter.value ->> 'observed_domain',
      v_iter.value ->> 'input_hash',
      v_iter.value ->> 'descriptor_digest',
      (v_iter.value ->> 'descriptor_version')::bigint,
      v_iter.value ->> 'before_owner_effect_id',
      (v_iter.value ->> 'before_owner_effect_version')::bigint,
      v_iter.value -> 'before_state',
      v_iter.value ->> 'inverse_kind'
    );
    IF v_first_seq IS NULL THEN
      v_first_seq := v_seq;
    END IF;
    v_last_seq := v_seq;
    v_seq_texts := array_append(v_seq_texts, v_seq::text);
    v_effect_count := v_effect_count + 1;
  END LOOP;

  v_receipt_id := 'w4spike:forward:' || v_fiber_id || ':' || v_episode_id || ':' || v_first_seq::text || '-' || v_last_seq::text;
  v_root_input_hash := 'sha256:' || encode(sha256(convert_to(p_effects::text, 'UTF8')), 'hex');
  PERFORM w4spike.w4write_receipt_row(
    v_receipt_id, v_fiber_id, v_episode_id,
    'invoke-root:' || v_fiber_id || ':' || v_episode_id || ':' || v_first_seq::text || '-' || v_last_seq::text,
    v_root_input_hash, 'root',
    jsonb_build_object('operation','invoke_inverse_write','effect_count',v_effect_count,'seqs',to_jsonb(v_seq_texts))
  );

  RETURN jsonb_build_object(
    'outcome','forward_success',
    'operation','invoke_inverse_write',
    'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
    'write_summary',jsonb_build_object(
      'effect_journal_inserted',v_effect_count,
      'inverse_ledger_inserted',v_effect_count,
      'effect_target_inserted',v_inserted_target_count,
      'effect_target_updated',v_updated_target_count,
      'receipt_journal_inserted',1,
      'lifecycle_progress_inserted',0
    ),
    'receipt_id',v_receipt_id,
    'diagnostic',jsonb_build_object('nontransactional_sequence_effects','sequence allocation is not proof of committed inverse rows'),
    'observed_episode_version',v_admission.episode_version::text,
    'decision_facts',jsonb_build_object(
      'fiber_id',v_fiber_id,
      'episode_id',v_episode_id,
      'target_keys_ascending',to_jsonb(v_keys),
      'program_order_seqs',to_jsonb(v_seq_texts),
      'seq_allocation_after_canonical_key_locks',true
    )
  );
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4ep_invoke_inverse_write(jsonb,integer) FROM PUBLIC;

CREATE FUNCTION w4spike.w4ep_process_intent_planned(
  p_execution_id text,
  p_attempt integer,
  p_fiber_id text,
  p_episode_id text,
  p_idempotency_key text,
  p_input_hash text,
  p_fencing_token bigint
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = w4spike, pg_catalog
AS $$
DECLARE
  v_episode_lock RECORD;
  v_admission RECORD;
  v_marker_held boolean;
  v_inserted boolean;
  v_existing RECORD;
BEGIN
  IF p_execution_id IS NULL OR btrim(p_execution_id) = ''
     OR p_attempt IS NULL OR p_attempt <= 0
     OR p_fiber_id IS NULL OR btrim(p_fiber_id) = ''
     OR p_episode_id IS NULL OR btrim(p_episode_id) = ''
     OR p_idempotency_key IS NULL OR btrim(p_idempotency_key) = ''
     OR p_input_hash IS NULL OR btrim(p_input_hash) = ''
     OR p_fencing_token IS NULL OR p_fencing_token <= 0 THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_INPUT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','invalid process intent input')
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

  SELECT fiber_id, episode_id INTO v_episode_lock
  FROM w4spike.episode
  WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id
  FOR SHARE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_INPUT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','consumer episode missing')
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

  SELECT
    e.lifecycle_state,
    e.inverse_intake_sealed,
    e.outcome,
    e.episode_version,
    f.retired AS fiber_retired
  INTO v_admission
  FROM w4spike.episode AS e
  LEFT JOIN w4spike.fiber_registry AS f ON f.fiber_id = e.fiber_id
  WHERE e.fiber_id = p_fiber_id AND e.episode_id = p_episode_id;

  IF v_admission.lifecycle_state <> 'Active'
     OR v_admission.inverse_intake_sealed
     OR v_admission.outcome IS NOT NULL
     OR v_admission.fiber_retired IS DISTINCT FROM false THEN
    RETURN jsonb_build_object(
      'outcome','POST_SEAL_REJECT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','process intent admission rejected after single-snapshot seal/retirement check','lifecycle_state',v_admission.lifecycle_state,'inverse_intake_sealed',v_admission.inverse_intake_sealed,'fiber_retired',v_admission.fiber_retired),
      'observed_episode_version',v_admission.episode_version::text
    );
  END IF;

  v_inserted := w4spike.w4write_acquire_intent(
    p_execution_id, p_attempt, p_fiber_id, p_episode_id,
    p_idempotency_key, p_input_hash, p_fencing_token, 'planned', '{}'::jsonb
  );

  IF v_inserted THEN
    RETURN jsonb_build_object(
      'outcome','acquisition_planned_success',
      'operation','process_intent_planned',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('acquire_intent_inserted',1,'receipt_journal_inserted',0,'lifecycle_progress_inserted',0),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object(),
      'observed_episode_version',v_admission.episode_version::text,
      'decision_facts',jsonb_build_object('execution_id',p_execution_id,'attempt',p_attempt::text,'input_hash',p_input_hash,'fencing_token',p_fencing_token::text)
    );
  END IF;

  SELECT execution_id, attempt, fiber_id, episode_id, idempotency_key, input_hash, fencing_token, settlement_status
  INTO v_existing
  FROM w4spike.acquire_intent
  WHERE execution_id = p_execution_id AND attempt = p_attempt;

  IF FOUND
     AND v_existing.fiber_id = p_fiber_id
     AND v_existing.episode_id = p_episode_id
     AND v_existing.idempotency_key = p_idempotency_key
     AND v_existing.input_hash = p_input_hash THEN
    RETURN jsonb_build_object(
      'outcome','EXACT_RETRY_ADOPTED',
      'operation','process_intent_planned',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true,'adopted_existing','acquire_intent'),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('adoption_kind','exact_duplicate_acquisition_planned'),
      'observed_episode_version',v_admission.episode_version::text
    );
  END IF;

  RETURN jsonb_build_object(
    'outcome','IDENTITY_CONFLICT',
    'operation','process_intent_planned',
    'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
    'write_summary',jsonb_build_object('zero_delta',true),
    'receipt_id',NULL,
    'diagnostic',jsonb_build_object('reason','same execution/attempt exists with different identity','execution_id',p_execution_id,'attempt',p_attempt::text),
    'observed_episode_version',v_admission.episode_version::text
  );
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4ep_process_intent_planned(text,integer,text,text,text,text,bigint) FROM PUBLIC;

RESET ROLE;
