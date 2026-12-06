-- v26 W5 Lane A PG-native retirement core.  Scratch-only spike semantics;
-- not production schema/API.  Every authoritative decision in these functions
-- is reread after the authority/episode locks are held.  The functions do not
-- open network/provider IO and do not implement the CompensationSpan control
-- chain (reserved for a later lane slice).

SET ROLE w5_catalog_owner;

CREATE FUNCTION w5spike.w5_normalize_target_keys(p_target_keys jsonb)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
  v_count integer := 0;
  v_distinct_count integer := 0;
  v_invalid_count integer := 0;
  v_keys text[];
  v_joined text;
  v_canonical text;
  v_digest text;
BEGIN
  IF p_target_keys IS NULL OR jsonb_typeof(p_target_keys) <> 'array' THEN
    RETURN jsonb_build_object('valid',false,'reason','target_keys is not a jsonb array');
  END IF;

  SELECT
    count(*),
    count(DISTINCT elem),
    count(*) FILTER (WHERE elem !~ '^[A-Za-z0-9_.:/-]+$'),
    array_agg(elem ORDER BY elem COLLATE "C"),
    string_agg('"' || elem || '"', ',' ORDER BY elem COLLATE "C")
  INTO v_count, v_distinct_count, v_invalid_count, v_keys, v_joined
  FROM jsonb_array_elements_text(p_target_keys) AS elem;

  IF v_count = 0 THEN
    RETURN jsonb_build_object('valid',false,'reason','observed domain is empty');
  END IF;
  IF v_count <> v_distinct_count THEN
    RETURN jsonb_build_object('valid',false,'reason','observed domain contains duplicate keys');
  END IF;
  IF v_invalid_count <> 0 THEN
    RETURN jsonb_build_object('valid',false,'reason','observed domain contains non-canonical key text');
  END IF;

  v_canonical := '[' || COALESCE(v_joined, '') || ']';
  v_digest := encode(sha256(convert_to(v_canonical, 'UTF8')), 'hex');
  RETURN jsonb_build_object(
    'valid',true,
    'keys',to_jsonb(v_keys),
    'canonical_text',v_canonical,
    'digest',v_digest
  );
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5_normalize_target_keys(jsonb) FROM PUBLIC;

CREATE FUNCTION w5spike.w5ep_consume_inverse(
  p_fiber_id text,
  p_episode_id text,
  p_inverse_seq bigint,
  p_input_hash text,
  p_descriptor_digest text,
  p_force_inverse_error boolean,
  p_cancel_delay_ms integer
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
  v_authority_scope text;
  v_marker_held boolean;
  v_episode RECORD;
  v_active_acquire_count integer := 0;
  v_active_compensation_count integer := 0;
  v_acquire_ids text[] := '{}'::text[];
  v_compensation_ids text[] := '{}'::text[];
  v_scan_rows jsonb := '[]'::jsonb;
  v_sealed_in_this_tx boolean := false;
  v_roster jsonb := '[]'::jsonb;
  v_roster_len integer := 0;
  v_position integer;
  v_row jsonb;
  v_status text;
  v_consumed_positions integer[] := '{}'::integer[];
  v_inverse_failed_positions integer[] := '{}'::integer[];
  v_consumed_prefix_valid boolean;
  v_duplicate_effect_identity boolean := false;
  v_duplicate_consumed_receipt boolean := false;
  v_k integer := 0;
  v_next_position integer := 0;
  v_next_seq bigint;
  v_inverse RECORD;
  v_identity_match boolean := false;
  v_normalized jsonb;
  v_keys text[];
  v_key text;
  v_target RECORD;
  v_target_found boolean;
  v_lock_order jsonb := '[]'::jsonb;
  v_per_key_compare jsonb := '[]'::jsonb;
  v_ownership_ok boolean := true;
  v_failure_kind text;
  v_restore_ok boolean := true;
  v_owner_match_count integer := 0;
  v_owner_failure_count integer := 0;
  v_restore_problems text[] := '{}'::text[];
  v_progress_index bigint;
  v_receipt_id text;
  v_step_key text;
  v_boundary_error text;
  v_boundary_sqlstate text;
  v_boundary_opened boolean := false;
  v_boundary_rolled_back boolean := false;
  v_compensation_writes integer := 0;
  v_target_before jsonb := '{}'::jsonb;
  v_target_after jsonb := '{}'::jsonb;
  v_restore_piece jsonb;
  v_restore_prior_present boolean;
  v_settlement jsonb;
  v_unresolved_debt_count integer := 0;
  v_relied_rows jsonb := '[]'::jsonb;
BEGIN
  IF p_fiber_id IS NULL OR btrim(p_fiber_id) = ''
     OR p_episode_id IS NULL OR btrim(p_episode_id) = ''
     OR p_inverse_seq IS NULL OR p_inverse_seq <= 0
     OR p_input_hash IS NULL OR btrim(p_input_hash) = ''
     OR p_descriptor_digest IS NULL OR btrim(p_descriptor_digest) = ''
     OR p_force_inverse_error IS NULL
     OR p_cancel_delay_ms IS NULL OR p_cancel_delay_ms < 0 THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_INPUT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'diagnostic',jsonb_build_object('reason','invalid consume-inverse input')
    );
  END IF;

  IF session_user <> 'w5_owner' OR current_setting('transaction_isolation') <> 'read committed' THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_ROOT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'diagnostic',jsonb_build_object('reason','trusted scratch w5_owner read-committed root context required')
    );
  END IF;

  -- Contract lock order element 1: authority row.
  SELECT authority_scope INTO v_authority_scope
  FROM w5spike.cordis_authority
  WHERE authority_scope = 'w5-spike-cordis'
  FOR UPDATE;
  v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('authority:w5-spike-cordis'::text));
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome','ERROR','diagnostic',jsonb_build_object('reason','authority singleton missing'),'write_summary',jsonb_build_object('zero_delta',true));
  END IF;

  -- One logical root entrypoint per top-level transaction.  The advisory lock
  -- is only a scratch root marker; it is not part of the authority ordering.
  SELECT EXISTS (
    SELECT 1 FROM pg_catalog.pg_locks
    WHERE locktype = 'advisory'
      AND database = (SELECT oid FROM pg_catalog.pg_database WHERE datname = current_database())
      AND classid = 1718050001
      AND objid = pg_backend_pid()
      AND objsubid = 2
      AND pid = pg_backend_pid()
      AND granted
  ) INTO v_marker_held;
  IF v_marker_held THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','diagnostic',jsonb_build_object('reason','transaction root marker already held'),'write_summary',jsonb_build_object('zero_delta',true));
  END IF;
  IF NOT pg_try_advisory_xact_lock(1718050001, pg_backend_pid()) THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','diagnostic',jsonb_build_object('reason','cannot acquire transaction root marker'),'write_summary',jsonb_build_object('zero_delta',true));
  END IF;

  -- Contract lock order element 2: episode row.  Lifecycle facts below are
  -- locked-row rereads, never caller-supplied pre-lock snapshots.
  SELECT fiber_id, episode_id, lifecycle_state, retire_requested, inverse_intake_sealed,
         committed_view_digest, outcome, episode_version
  INTO v_episode
  FROM w5spike.episode
  WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id
  FOR UPDATE;
  v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('episode:' || p_fiber_id || '/' || p_episode_id));

  IF NOT FOUND THEN
    RETURN jsonb_build_object(
      'outcome','LIFECYCLE_GUARD_BLOCKED',
      'lock_order',v_lock_order,
      'diagnostic',jsonb_build_object('reason','episode absent','fiber_id',p_fiber_id,'episode_id',p_episode_id),
      'write_summary',jsonb_build_object('zero_delta',true)
    );
  END IF;

  IF v_episode.lifecycle_state <> 'Unloading'
     AND NOT (v_episode.lifecycle_state = 'Closed' AND v_episode.outcome IS NOT NULL) THEN
    RETURN jsonb_build_object(
      'outcome','LIFECYCLE_GUARD_BLOCKED',
      'lock_order',v_lock_order,
      'episode_state_guard',jsonb_build_object('lifecycle_state',v_episode.lifecycle_state,'outcome_present',(v_episode.outcome IS NOT NULL)),
      'diagnostic',jsonb_build_object('reason','episode is not locked in open Unloading state'),
      'write_summary',jsonb_build_object('zero_delta',true)
    );
  END IF;

  -- First RetirementTx seal-or-defer scan, inside the authority+episode locks.
  IF NOT v_episode.inverse_intake_sealed THEN
    SELECT count(*), COALESCE(array_agg(execution_id || ':' || attempt::text ORDER BY execution_id, attempt), '{}'::text[])
    INTO v_active_acquire_count, v_acquire_ids
    FROM w5spike.acquire_intent
    WHERE fiber_id = p_fiber_id
      AND episode_id = p_episode_id
      AND settlement_status IN ('planned','claimed','dispatched','unknown');

    SELECT count(*), COALESCE(array_agg(execution_id || ':' || attempt::text ORDER BY execution_id, attempt), '{}'::text[])
    INTO v_active_compensation_count, v_compensation_ids
    FROM w5spike.compensation_intent
    WHERE fiber_id = p_fiber_id
      AND episode_id = p_episode_id
      AND compensation_status IN ('planned','claimed','dispatched','unknown');

    v_scan_rows := jsonb_build_object(
      'active_acquire_count',v_active_acquire_count,
      'active_compensation_count',v_active_compensation_count,
      'blocking_acquire_ids',to_jsonb(v_acquire_ids),
      'blocking_compensation_ids',to_jsonb(v_compensation_ids)
    );

    IF v_active_acquire_count > 0 OR v_active_compensation_count > 0 THEN
      v_step_key := 'inverse:' || p_fiber_id || ':' || p_episode_id || ':' || p_inverse_seq::text;
      v_receipt_id := 'w5spike:defer-seal:' || p_fiber_id || ':' || p_episode_id;
      SELECT COALESCE(max(progress_index), 0) + 1 INTO v_progress_index
      FROM w5spike.lifecycle_progress
      WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;

      INSERT INTO w5spike.receipt_journal (
        receipt_id, fiber_id, episode_id, step_key, input_hash, receipt_kind, diagnostic
      ) VALUES (
        v_receipt_id || ':' || v_progress_index::text, p_fiber_id, p_episode_id, v_step_key, p_input_hash, 'defer',
        jsonb_build_object('reason','active acquisition/compensation intent blocks inverse intake seal','scan_rows',v_scan_rows)
      );
      INSERT INTO w5spike.lifecycle_progress (
        fiber_id, episode_id, progress_index, tx_kind, step_key, result, receipt_id, observed_fact
      ) VALUES (
        p_fiber_id, p_episode_id, v_progress_index, 'RetirementTx', v_step_key, 'no-advance',
        v_receipt_id || ':' || v_progress_index::text,
        jsonb_build_object('decision','DEFER_UNTIL_SEALED','scan_rows',v_scan_rows)
      );
      UPDATE w5spike.w5_fixture_lifecycle_progress
      SET close_state = 'blocked'
      WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;

      RETURN jsonb_build_object(
        'outcome','DEFER_UNTIL_SEALED',
        'episode_state_guard',jsonb_build_object('lifecycle_state',v_episode.lifecycle_state,'inverse_intake_sealed',false),
        'scan_rows',v_scan_rows,
        'defer_receipt',v_receipt_id || ':' || v_progress_index::text,
        'seal_write',false,
        'consumed',false,
        'lock_order',v_lock_order
      );
    END IF;

    UPDATE w5spike.episode
    SET inverse_intake_sealed = true
    WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;
    v_sealed_in_this_tx := true;
    v_episode.inverse_intake_sealed := true;
  END IF;

  -- OD-Z5-3.3 scratch reread: relied/guard facts are read under the same
  -- authority+episode locks on every inverse consumption.  Active reliance
  -- does not itself permit or forbid this inverse step, but it is carried in
  -- the decision facts and blocks final close independently.
  SELECT COALESCE(jsonb_agg(to_jsonb(pin) ORDER BY pin.pin_id), '[]'::jsonb)
  INTO v_relied_rows
  FROM w5spike.w5_fixture_pinc_rely AS pin
  WHERE pin.provider_fiber = p_fiber_id
    AND pin.provider_episode = p_episode_id
    AND pin.relied = true;

  -- Materialize the ledger roster in seq-DESC positional order inside the
  -- authority+episode locks.  Positions, not sequence maxima or commit time,
  -- define the exact consumed-prefix test.
  SELECT COALESCE(jsonb_agg(to_jsonb(il) ORDER BY il.seq DESC), '[]'::jsonb)
  INTO v_roster
  FROM w5spike.inverse_ledger AS il
  WHERE il.fiber_id = p_fiber_id AND il.episode_id = p_episode_id;

  v_roster_len := jsonb_array_length(v_roster);
  IF v_roster_len > 0 THEN
    FOR v_position IN 1..v_roster_len LOOP
      v_row := v_roster -> (v_position - 1);
      v_status := v_row ->> 'status';
      IF v_status = 'consumed' THEN
        v_consumed_positions := array_append(v_consumed_positions, v_position);
      ELSIF v_status = 'inverse_failed' THEN
        v_inverse_failed_positions := array_append(v_inverse_failed_positions, v_position);
      END IF;
    END LOOP;
  END IF;

  SELECT NOT EXISTS (
    SELECT 1
    FROM unnest(v_consumed_positions) WITH ORDINALITY AS consumed_pos(pos, ord)
    WHERE consumed_pos.pos <> consumed_pos.ord
  ) INTO v_consumed_prefix_valid;
  v_k := COALESCE(array_length(v_consumed_positions, 1), 0);

  SELECT EXISTS (
    SELECT 1
    FROM jsonb_array_elements(v_roster) AS roster_item(elem)
    GROUP BY roster_item.elem ->> 'effect_id', (roster_item.elem ->> 'effect_version')::bigint
    HAVING count(*) > 1
  ) INTO v_duplicate_effect_identity;

  SELECT EXISTS (
    SELECT 1
    FROM jsonb_array_elements(v_roster) AS roster_item(elem)
    WHERE roster_item.elem ->> 'status' = 'consumed'
      AND roster_item.elem ->> 'consumed_receipt_id' IS NOT NULL
    GROUP BY roster_item.elem ->> 'consumed_receipt_id'
    HAVING count(*) > 1
  ) INTO v_duplicate_consumed_receipt;

  -- Contract lock order element 3: requested inverse ledger row.
  SELECT *
  INTO v_inverse
  FROM w5spike.inverse_ledger
  WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id AND seq = p_inverse_seq
  FOR UPDATE;
  v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('inverse_ledger:' || p_inverse_seq::text));

  IF NOT FOUND THEN
    RETURN jsonb_build_object(
      'outcome','INVERSE_NOT_FOUND',
      'lock_order',v_lock_order,
      'seal_write',v_sealed_in_this_tx,
      'scan_rows',v_scan_rows,
      'ledger_snapshot',jsonb_build_object('roster_length',v_roster_len,'consumed_prefix_length',v_k),
      'write_summary',jsonb_build_object('zero_delta_except_seal',v_sealed_in_this_tx)
    );
  END IF;

  v_identity_match := (v_inverse.input_hash = p_input_hash AND v_inverse.descriptor_digest = p_descriptor_digest);

  IF NOT v_identity_match THEN
    RETURN jsonb_build_object(
      'outcome','IDENTITY_MISMATCH_REJECTED',
      'identity_compare',jsonb_build_object('input_hash_match',(v_inverse.input_hash = p_input_hash),'descriptor_digest_match',(v_inverse.descriptor_digest = p_descriptor_digest)),
      'rejection','same inverse key with different input hash/descriptor digest',
      'zero_write_delta',(NOT v_sealed_in_this_tx),
      'zero_write_delta_note','inverse/target/progress writes are zero; seal_write is reported separately',
      'lock_order',v_lock_order,
      'seal_write',v_sealed_in_this_tx
    );
  END IF;

  IF v_inverse.status = 'consumed' THEN
    RETURN jsonb_build_object(
      'outcome','ADOPT_PRIOR_SETTLEMENT',
      'retry_count',1,
      'interpreter_invocation_delta',0,
      'write_delta',jsonb_build_object('target_writes',0,'new_consumed_rows',0,'new_progress_rows',0),
      'prior_settlement',v_inverse.settlement,
      'lock_order',v_lock_order,
      'seal_write',v_sealed_in_this_tx
    );
  END IF;

  IF v_inverse.inverse_kind <> 'pg_native_restore' THEN
    RETURN jsonb_build_object(
      'outcome','INVERSE_KIND_MISMATCH_REJECTED',
      'diagnostic',jsonb_build_object('reason','provider/process/external inverse requires CompensationSpan control chain, not PG-native interpreter'),
      'inverse_kind',v_inverse.inverse_kind,
      'zero_write_delta',(NOT v_sealed_in_this_tx),
      'lock_order',v_lock_order,
      'seal_write',v_sealed_in_this_tx
    );
  END IF;

  IF v_episode.lifecycle_state = 'Closed' THEN
    RETURN jsonb_build_object(
      'outcome','LIFECYCLE_GUARD_BLOCKED',
      'diagnostic',jsonb_build_object('reason','episode already closed; only consumed-identity adoption is allowed'),
      'lock_order',v_lock_order,
      'seal_write',v_sealed_in_this_tx,
      'write_summary',jsonb_build_object('zero_delta',true)
    );
  END IF;

  IF v_inverse.status = 'inverse_failed' THEN
    RETURN jsonb_build_object(
      'outcome','BLOCKED_INVERSE_FAILED',
      'failed_identity',jsonb_build_object('fiber_id',p_fiber_id,'episode_id',p_episode_id,'seq',p_inverse_seq),
      'retry_attempt_count',1,
      'interpreter_invocation_delta',0,
      'suffix_blocked',true,
      'close_blocked',true,
      'lock_order',v_lock_order,
      'seal_write',v_sealed_in_this_tx
    );
  END IF;

  IF COALESCE(array_length(v_inverse_failed_positions, 1), 0) > 0 THEN
    RETURN jsonb_build_object(
      'outcome','BLOCKED_INVERSE_FAILED',
      'blocking_positions',to_jsonb(v_inverse_failed_positions),
      'suffix_blocked',true,
      'close_blocked',true,
      'interpreter_invocation_delta',0,
      'lock_order',v_lock_order,
      'seal_write',v_sealed_in_this_tx
    );
  END IF;

  IF NOT v_consumed_prefix_valid OR v_duplicate_effect_identity OR v_duplicate_consumed_receipt THEN
    RETURN jsonb_build_object(
      'outcome','CORRUPT_STOP',
      'construct_id',CASE
        WHEN NOT v_consumed_prefix_valid THEN 'positional_gap_or_out_of_order_consumption'
        WHEN v_duplicate_effect_identity THEN 'duplicate_effect_identity'
        ELSE 'duplicate_consumed_receipt'
      END,
      'provenance','ledger positional scan under authority+episode locks',
      'selector_output','CORRUPT_STOP',
      'ledger_snapshot',jsonb_build_object(
        'roster_length',v_roster_len,
        'consumed_positions',to_jsonb(v_consumed_positions),
        'consumed_prefix_length',v_k,
        'duplicate_effect_identity',v_duplicate_effect_identity,
        'duplicate_consumed_receipt',v_duplicate_consumed_receipt
      ),
      'lock_order',v_lock_order,
      'seal_write',v_sealed_in_this_tx
    );
  END IF;

  IF v_k >= v_roster_len THEN
    RETURN jsonb_build_object(
      'outcome','READY_FOR_FINAL_CLOSE',
      'selector_output','CLOSE_OR_CONFIRM_L_UNLOAD',
      'ledger_snapshot',jsonb_build_object('roster_length',v_roster_len,'consumed_prefix_length',v_k),
      'lock_order',v_lock_order,
      'seal_write',v_sealed_in_this_tx
    );
  END IF;

  v_next_position := v_k + 1;
  v_next_seq := ((v_roster -> (v_next_position - 1)) ->> 'seq')::bigint;
  IF p_inverse_seq <> v_next_seq THEN
    RETURN jsonb_build_object(
      'outcome','CORRUPT_STOP',
      'construct_id','out_of_order_request',
      'provenance','requested inverse is pending but not the positional seq-DESC prefix successor',
      'selector_output','CORRUPT_STOP',
      'ledger_snapshot',jsonb_build_object('requested_seq',p_inverse_seq,'required_next_seq',v_next_seq,'consumed_prefix_length',v_k),
      'lock_order',v_lock_order,
      'seal_write',v_sealed_in_this_tx
    );
  END IF;

  SELECT count(*) INTO v_unresolved_debt_count
  FROM w5spike.compensation_debt
  WHERE fiber_id = p_fiber_id
    AND episode_id = p_episode_id
    AND inverse_seq = p_inverse_seq
    AND status = 'unresolved';
  IF v_unresolved_debt_count > 0 THEN
    RETURN jsonb_build_object(
      'outcome','BLOCKED_COMPENSATION_DEBT',
      'blocking_position',v_next_position,
      'debt_count',v_unresolved_debt_count,
      'suffix_blocked',true,
      'close_blocked',true,
      'lock_order',v_lock_order,
      'seal_write',v_sealed_in_this_tx
    );
  END IF;

  v_normalized := w5spike.w5_normalize_target_keys(v_inverse.target_keys);
  IF NOT (v_normalized ->> 'valid')::boolean THEN
    v_ownership_ok := false;
    v_failure_kind := 'observed_domain_malformed';
    v_keys := '{}'::text[];
  ELSE
    SELECT ARRAY(SELECT jsonb_array_elements_text(v_normalized -> 'keys')) INTO v_keys;
    IF v_normalized ->> 'digest' <> v_inverse.observed_domain_digest THEN
      v_ownership_ok := false;
      v_failure_kind := 'observed_domain_digest_mismatch';
    END IF;
  END IF;

  -- Contract lock order element 4: stable target keys ascending.  All keys in
  -- the inverse observed domain are locked before interpretation begins.
  FOREACH v_key IN ARRAY v_keys LOOP
    v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('effect_target:' || v_key));
    SELECT target_key, owner_effect_id, owner_effect_version, payload_state, target_version
    INTO v_target
    FROM w5spike.effect_target
    WHERE target_key = v_key
    FOR UPDATE;
    v_target_found := FOUND;

    IF v_target_found THEN
      v_target_before := v_target_before || jsonb_build_object(v_key, v_target.payload_state);
      IF v_target.owner_effect_id <> v_inverse.effect_id OR v_target.owner_effect_version <> v_inverse.effect_version THEN
        v_ownership_ok := false;
        v_failure_kind := COALESCE(v_failure_kind, 'owner_version_mismatch');
        v_owner_failure_count := v_owner_failure_count + 1;
      ELSE
        v_owner_match_count := v_owner_match_count + 1;
      END IF;
      v_per_key_compare := v_per_key_compare || jsonb_build_array(jsonb_build_object(
        'target_key',v_key,
        'found',true,
        'expected_owner_effect_id',v_inverse.effect_id,
        'expected_owner_effect_version',v_inverse.effect_version,
        'actual_owner_effect_id',v_target.owner_effect_id,
        'actual_owner_effect_version',v_target.owner_effect_version,
        'owner_match',(v_target.owner_effect_id = v_inverse.effect_id AND v_target.owner_effect_version = v_inverse.effect_version)
      ));
    ELSE
      v_ownership_ok := false;
      v_failure_kind := COALESCE(v_failure_kind, 'missing_target');
      v_owner_failure_count := v_owner_failure_count + 1;
      v_per_key_compare := v_per_key_compare || jsonb_build_array(jsonb_build_object(
        'target_key',v_key,
        'found',false,
        'expected_owner_effect_id',v_inverse.effect_id,
        'expected_owner_effect_version',v_inverse.effect_version,
        'missing_target',true
      ));
    END IF;

    v_restore_piece := v_inverse.restore_state -> v_key;
    IF v_restore_piece IS NULL
       OR jsonb_typeof(v_restore_piece) <> 'object'
       OR NOT (v_restore_piece ? 'payload')
       OR NOT (v_restore_piece ? 'owner_effect_id')
       OR NOT (v_restore_piece ? 'owner_effect_version')
       OR NOT (v_restore_piece ? 'target_version')
       OR ((v_restore_piece ? 'prior_present') AND jsonb_typeof(v_restore_piece -> 'prior_present') <> 'boolean') THEN
      v_restore_ok := false;
      v_restore_problems := array_append(v_restore_problems, v_key);
    ELSE
      v_restore_prior_present := CASE
        WHEN v_restore_piece ? 'prior_present' THEN (v_restore_piece ->> 'prior_present')::boolean
        ELSE true
      END;
      IF v_restore_prior_present THEN
        IF jsonb_typeof(v_restore_piece -> 'owner_effect_version') <> 'number'
           OR jsonb_typeof(v_restore_piece -> 'target_version') <> 'number' THEN
          v_restore_ok := false;
          v_restore_problems := array_append(v_restore_problems, v_key);
        END IF;
      ELSE
        IF jsonb_typeof(v_restore_piece -> 'payload') <> 'null'
           OR jsonb_typeof(v_restore_piece -> 'owner_effect_id') <> 'null'
           OR jsonb_typeof(v_restore_piece -> 'owner_effect_version') <> 'null'
           OR jsonb_typeof(v_restore_piece -> 'target_version') <> 'null' THEN
          v_restore_ok := false;
          v_restore_problems := array_append(v_restore_problems, v_key);
        END IF;
      END IF;
    END IF;
  END LOOP;

  IF NOT v_ownership_ok
     AND v_failure_kind IN ('owner_version_mismatch','missing_target')
     AND COALESCE(array_length(v_keys, 1), 0) > 1
     AND v_owner_match_count > 0
     AND v_owner_failure_count > 0 THEN
    v_failure_kind := 'partial_domain_mismatch';
  END IF;

  IF NOT v_restore_ok THEN
    v_ownership_ok := false;
    v_failure_kind := COALESCE(v_failure_kind, 'restore_descriptor_malformed');
  END IF;

  INSERT INTO w5spike.inverse_probe_event (fiber_id, episode_id, inverse_seq, event_kind, payload)
  VALUES (p_fiber_id, p_episode_id, p_inverse_seq, 'owner_compare_after_lock',
          jsonb_build_object('ownership_ok',v_ownership_ok,'failure_kind',v_failure_kind,
                             'target_key_order',to_jsonb(v_keys),'per_key_compare',v_per_key_compare,
                             'observed_domain_digest',v_inverse.observed_domain_digest,
                             'canonical_domain',v_normalized));

  v_step_key := 'inverse:' || p_fiber_id || ':' || p_episode_id || ':' || p_inverse_seq::text;
  v_receipt_id := 'w5spike:retire:' || p_fiber_id || ':' || p_episode_id || ':' || p_inverse_seq::text;
  SELECT COALESCE(max(progress_index), 0) + 1 INTO v_progress_index
  FROM w5spike.lifecycle_progress
  WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;

  IF NOT v_ownership_ok THEN
    -- Ownership failure is outside the compensation boundary: no boundary is
    -- opened, no target write occurs, and the deterministic failure commits in
    -- the outer RetirementTx when the caller commits this function result.
    UPDATE w5spike.inverse_ledger
    SET status = 'inverse_failed',
        failure_code = v_failure_kind,
        diagnostic = jsonb_build_object(
          'failure_kind',v_failure_kind,
          'per_key_compare',v_per_key_compare,
          'observed_domain_digest',v_inverse.observed_domain_digest,
          'canonical_domain',v_normalized,
          'boundary_opened',false
        )
    WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id AND seq = p_inverse_seq;

    INSERT INTO w5spike.inverse_probe_event (fiber_id, episode_id, inverse_seq, event_kind, payload)
    VALUES (p_fiber_id, p_episode_id, p_inverse_seq, 'inverse_failed_committed',
            jsonb_build_object('failure_kind',v_failure_kind,'boundary_opened',false));

    INSERT INTO w5spike.receipt_journal (
      receipt_id, fiber_id, episode_id, step_key, input_hash, receipt_kind, diagnostic
    ) VALUES (
      v_receipt_id, p_fiber_id, p_episode_id, v_step_key, p_input_hash, 'retirement',
      jsonb_build_object('failure_kind',v_failure_kind,'boundary_opened',false)
    );
    INSERT INTO w5spike.lifecycle_progress (
      fiber_id, episode_id, progress_index, tx_kind, step_key, result, receipt_id, observed_fact
    ) VALUES (
      p_fiber_id, p_episode_id, v_progress_index, 'RetirementTx', v_step_key, 'no-advance', v_receipt_id,
      jsonb_build_object('inverse_seq',p_inverse_seq,'failure_kind',v_failure_kind,'progress','no-advance')
    );
    UPDATE w5spike.w5_fixture_lifecycle_progress
    SET close_state = 'blocked'
    WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;

    RETURN jsonb_build_object(
      'outcome','INVERSE_FAILED_COMMITTED',
      'failure_kind',v_failure_kind,
      'owner_compare',jsonb_build_object('after_lock',true,'ownership_ok',false,'per_key_compare',v_per_key_compare),
      'target_key_order',to_jsonb(v_keys),
      'boundary_opened',false,
      'failure_row',jsonb_build_object('status','inverse_failed','failure_code',v_failure_kind),
      'target_before',v_target_before,
      'target_after',v_target_before,
      'suffix_blocked',true,
      'close_blocked',true,
      'missing_target_key',(SELECT COALESCE(jsonb_agg(elem ->> 'target_key'), '[]'::jsonb) FROM jsonb_array_elements(v_per_key_compare) AS compare_rows(elem) WHERE (elem ->> 'missing_target')::boolean),
      'guard_reread',jsonb_build_object('lifecycle_state',v_episode.lifecycle_state,'sealed',v_episode.inverse_intake_sealed,'relied_count',jsonb_array_length(v_relied_rows),'relied_rows',v_relied_rows),
      'lock_order',v_lock_order,
      'seal_write',v_sealed_in_this_tx,
      'scan_rows',v_scan_rows,
      'progress_receipt',v_receipt_id
    );
  END IF;

  -- Ownership passed.  Count the real interpreter entry before opening the
  -- compensation boundary.  If the outer transaction aborts, this audit write
  -- aborts with it; if an ordinary inverse error occurs, it remains as outer
  -- evidence while the compensation writes roll back.
  UPDATE w5spike.inverse_ledger
  SET interpreter_invocations = interpreter_invocations + 1
  WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id AND seq = p_inverse_seq;

  INSERT INTO w5spike.inverse_probe_event (fiber_id, episode_id, inverse_seq, event_kind, payload)
  VALUES (p_fiber_id, p_episode_id, p_inverse_seq, 'compensation_boundary_opened',
          jsonb_build_object('target_key_order',to_jsonb(v_keys)));
  v_boundary_opened := true;

  BEGIN
    FOREACH v_key IN ARRAY v_keys LOOP
      v_restore_piece := v_inverse.restore_state -> v_key;
      v_restore_prior_present := CASE
        WHEN v_restore_piece ? 'prior_present' THEN (v_restore_piece ->> 'prior_present')::boolean
        ELSE true
      END;
      IF v_restore_prior_present THEN
        UPDATE w5spike.effect_target
        SET payload_state = v_restore_piece -> 'payload',
            owner_effect_id = v_restore_piece ->> 'owner_effect_id',
            owner_effect_version = (v_restore_piece ->> 'owner_effect_version')::bigint,
            target_version = (v_restore_piece ->> 'target_version')::bigint
        WHERE target_key = v_key;
      ELSE
        DELETE FROM w5spike.effect_target
        WHERE target_key = v_key;
      END IF;
      v_compensation_writes := v_compensation_writes + 1;
      INSERT INTO w5spike.inverse_probe_event (fiber_id, episode_id, inverse_seq, event_kind, payload)
      VALUES (p_fiber_id, p_episode_id, p_inverse_seq, 'compensation_target_write',
              jsonb_build_object('target_key',v_key,'restore_piece',v_restore_piece));
      -- Scratch fault injection models an interpreter that has completed one
      -- real target write and then encounters an ordinary inverse error.  The
      -- enclosing PL/pgSQL subtransaction removes that partial write.
      IF p_force_inverse_error AND v_compensation_writes = 1 THEN
        RAISE EXCEPTION 'w5 scratch forced ordinary inverse error' USING ERRCODE = 'P0001';
      END IF;
    END LOOP;

    v_boundary_error := NULL;
    v_boundary_sqlstate := NULL;
  EXCEPTION WHEN raise_exception THEN
    v_boundary_error := SQLERRM;
    v_boundary_sqlstate := SQLSTATE;
  END;

  IF v_boundary_error IS NOT NULL THEN
    v_boundary_rolled_back := true;
    INSERT INTO w5spike.inverse_probe_event (fiber_id, episode_id, inverse_seq, event_kind, payload)
    VALUES (p_fiber_id, p_episode_id, p_inverse_seq, 'compensation_boundary_rolled_back',
            jsonb_build_object('sqlstate',v_boundary_sqlstate,'error',v_boundary_error));

    UPDATE w5spike.inverse_ledger
    SET status = 'inverse_failed',
        failure_code = 'ordinary_inverse_error',
        diagnostic = jsonb_build_object(
          'failure_kind','ordinary_inverse_error',
          'boundary_opened',true,
          'boundary_rolled_back',true,
          'sqlstate',v_boundary_sqlstate,
          'error',v_boundary_error
        )
    WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id AND seq = p_inverse_seq;

    INSERT INTO w5spike.inverse_probe_event (fiber_id, episode_id, inverse_seq, event_kind, payload)
    VALUES (p_fiber_id, p_episode_id, p_inverse_seq, 'inverse_failed_committed',
            jsonb_build_object('failure_kind','ordinary_inverse_error','boundary_opened',true,'boundary_rolled_back',true));

    INSERT INTO w5spike.receipt_journal (
      receipt_id, fiber_id, episode_id, step_key, input_hash, receipt_kind, diagnostic
    ) VALUES (
      v_receipt_id, p_fiber_id, p_episode_id, v_step_key, p_input_hash, 'retirement',
      jsonb_build_object('failure_kind','ordinary_inverse_error','boundary_opened',true,'boundary_rolled_back',true)
    );
    INSERT INTO w5spike.lifecycle_progress (
      fiber_id, episode_id, progress_index, tx_kind, step_key, result, receipt_id, observed_fact
    ) VALUES (
      p_fiber_id, p_episode_id, v_progress_index, 'RetirementTx', v_step_key, 'no-advance', v_receipt_id,
      jsonb_build_object('inverse_seq',p_inverse_seq,'failure_kind','ordinary_inverse_error','progress','no-advance')
    );
    UPDATE w5spike.w5_fixture_lifecycle_progress
    SET close_state = 'blocked'
    WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;

    RETURN jsonb_build_object(
      'outcome','INVERSE_FAILED_COMMITTED',
      'failure_kind','ordinary_inverse_error',
      'owner_compare',jsonb_build_object('after_lock',true,'ownership_ok',true,'per_key_compare',v_per_key_compare),
      'boundary_opened',true,
      'boundary_rolled_back',true,
      'outer_failure_commit','caller commits inverse_failed/no-advance outside compensation boundary',
      'target_digest_before_after',jsonb_build_object('before',v_target_before,'after',v_target_before),
      'guard_reread',jsonb_build_object('lifecycle_state',v_episode.lifecycle_state,'sealed',v_episode.inverse_intake_sealed,'relied_count',jsonb_array_length(v_relied_rows),'relied_rows',v_relied_rows),
      'failure_row',jsonb_build_object('status','inverse_failed','failure_code','ordinary_inverse_error'),
      'suffix_blocked',true,
      'close_blocked',true,
      'lock_order',v_lock_order,
      'seal_write',v_sealed_in_this_tx,
      'scan_rows',v_scan_rows,
      'progress_receipt',v_receipt_id
    );
  END IF;

  -- Controlled cancel/FATAL probe point.  The compensation boundary has
  -- closed, but the outer RetirementTx has not committed.  A real PQcancel or
  -- backend error here aborts the whole transaction; no inverse_failed or
  -- progress is invented.  This sleep is outside every PL/pgSQL EXCEPTION block.
  IF p_cancel_delay_ms > 0 THEN
    PERFORM pg_sleep(p_cancel_delay_ms / 1000.0);
  END IF;

  INSERT INTO w5spike.inverse_probe_event (fiber_id, episode_id, inverse_seq, event_kind, payload)
  VALUES (p_fiber_id, p_episode_id, p_inverse_seq, 'compensation_boundary_released',
          jsonb_build_object('compensation_writes',v_compensation_writes));

  FOREACH v_key IN ARRAY v_keys LOOP
    v_restore_piece := v_inverse.restore_state -> v_key;
    v_target_after := v_target_after || jsonb_build_object(v_key, v_restore_piece -> 'payload');
  END LOOP;

  v_settlement := jsonb_build_object(
    'inverse_identity',jsonb_build_object('fiber_id',p_fiber_id,'episode_id',p_episode_id,'seq',p_inverse_seq),
    'input_hash',p_input_hash,
    'descriptor_digest',p_descriptor_digest,
    'target_diff_whitelist',to_jsonb(v_keys),
    'target_before',v_target_before,
    'target_after',v_target_after,
    'compensation_writes',v_compensation_writes,
    'receipt_id',v_receipt_id
  );

  UPDATE w5spike.inverse_ledger
  SET status = 'consumed',
      failure_code = NULL,
      diagnostic = '{}'::jsonb,
      consumed_receipt_id = v_receipt_id,
      settlement = v_settlement
  WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id AND seq = p_inverse_seq;

  INSERT INTO w5spike.inverse_probe_event (fiber_id, episode_id, inverse_seq, event_kind, payload)
  VALUES (p_fiber_id, p_episode_id, p_inverse_seq, 'inverse_consumed', v_settlement);

  INSERT INTO w5spike.receipt_journal (
    receipt_id, fiber_id, episode_id, step_key, input_hash, receipt_kind, diagnostic
  ) VALUES (
    v_receipt_id, p_fiber_id, p_episode_id, v_step_key, p_input_hash, 'retirement',
    jsonb_build_object('result','consumed','target_diff_whitelist',to_jsonb(v_keys))
  );
  INSERT INTO w5spike.lifecycle_progress (
    fiber_id, episode_id, progress_index, tx_kind, step_key, result, receipt_id, observed_fact
  ) VALUES (
    p_fiber_id, p_episode_id, v_progress_index, 'RetirementTx', v_step_key, 'advance', v_receipt_id,
    jsonb_build_object('inverse_seq',p_inverse_seq,'progress','advance','last_consumed_seq',p_inverse_seq)
  );
  UPDATE w5spike.w5_fixture_lifecycle_progress
  SET last_consumed_seq = p_inverse_seq,
      close_state = 'open'
  WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;

  RETURN jsonb_build_object(
    'outcome','INVERSE_CONSUMED',
    'owner_compare',jsonb_build_object('after_lock',true,'ownership_ok',true,'per_key_compare',v_per_key_compare),
    'boundary_opened',v_boundary_opened,
    'boundary_rolled_back',v_boundary_rolled_back,
    'target_diff_whitelist',to_jsonb(v_keys),
    'atomic_triple',jsonb_build_object('compensation_write',true,'consumed_marker',true,'lifecycle_progress',true,'same_top_level_transaction',true),
    'progress_receipt',v_receipt_id,
    'target_before',v_target_before,
    'target_after',v_target_after,
    'exact_write_set',to_jsonb(v_keys),
    'guard_reread',jsonb_build_object('lifecycle_state',v_episode.lifecycle_state,'sealed',v_episode.inverse_intake_sealed,'relied_count',jsonb_array_length(v_relied_rows),'relied_rows',v_relied_rows),
    'interpreter_invocation_delta',1,
    'lock_order',v_lock_order,
    'seal_write',v_sealed_in_this_tx,
    'scan_rows',v_scan_rows,
    'settlement',v_settlement
  );
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5ep_consume_inverse(text,text,bigint,text,text,boolean,integer) FROM PUBLIC;

CREATE FUNCTION w5spike.w5ep_final_close(
  p_fiber_id text,
  p_episode_id text
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
  v_authority_scope text;
  v_marker_held boolean;
  v_episode RECORD;
  v_active_acquire_count integer := 0;
  v_active_compensation_count integer := 0;
  v_scan_rows jsonb := '[]'::jsonb;
  v_sealed_in_this_tx boolean := false;
  v_roster jsonb := '[]'::jsonb;
  v_roster_len integer := 0;
  v_position integer;
  v_row jsonb;
  v_status text;
  v_consumed_positions integer[] := '{}'::integer[];
  v_inverse_failed_positions integer[] := '{}'::integer[];
  v_consumed_prefix_valid boolean;
  v_duplicate_effect_identity boolean := false;
  v_duplicate_consumed_receipt boolean := false;
  v_pending_positions integer[] := '{}'::integer[];
  v_unresolved_debt_count integer := 0;
  v_relied_rows jsonb := '[]'::jsonb;
  v_blocking_reasons text[] := '{}'::text[];
  v_progress_index bigint;
  v_receipt_id text;
  v_step_key text;
  v_outcome jsonb;
  v_lock_order jsonb := '[]'::jsonb;
  v_target_keys text[] := '{}'::text[];
  v_target_key text;
  v_target RECORD;
  v_inverse_lock RECORD;
  v_debt_lock RECORD;
  v_pin_lock RECORD;
  v_target_projection jsonb := '{}'::jsonb;
BEGIN
  IF p_fiber_id IS NULL OR btrim(p_fiber_id) = '' OR p_episode_id IS NULL OR btrim(p_episode_id) = '' THEN
    RETURN jsonb_build_object('outcome','INVALID_INPUT','write_summary',jsonb_build_object('zero_delta',true));
  END IF;
  IF session_user <> 'w5_owner' OR current_setting('transaction_isolation') <> 'read committed' THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','write_summary',jsonb_build_object('zero_delta',true),'diagnostic',jsonb_build_object('reason','trusted scratch w5_owner read-committed root context required'));
  END IF;

  SELECT authority_scope INTO v_authority_scope
  FROM w5spike.cordis_authority
  WHERE authority_scope = 'w5-spike-cordis'
  FOR UPDATE;
  v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('authority:w5-spike-cordis'::text));
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome','ERROR','diagnostic',jsonb_build_object('reason','authority singleton missing'),'write_summary',jsonb_build_object('zero_delta',true));
  END IF;

  SELECT EXISTS (
    SELECT 1 FROM pg_catalog.pg_locks
    WHERE locktype = 'advisory'
      AND database = (SELECT oid FROM pg_catalog.pg_database WHERE datname = current_database())
      AND classid = 1718050001
      AND objid = pg_backend_pid()
      AND objsubid = 2
      AND pid = pg_backend_pid()
      AND granted
  ) INTO v_marker_held;
  IF v_marker_held THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','diagnostic',jsonb_build_object('reason','transaction root marker already held'),'write_summary',jsonb_build_object('zero_delta',true));
  END IF;
  IF NOT pg_try_advisory_xact_lock(1718050001, pg_backend_pid()) THEN
    RETURN jsonb_build_object('outcome','INVALID_ROOT','diagnostic',jsonb_build_object('reason','cannot acquire transaction root marker'),'write_summary',jsonb_build_object('zero_delta',true));
  END IF;

  SELECT fiber_id, episode_id, lifecycle_state, retire_requested, inverse_intake_sealed,
         committed_view_digest, outcome, episode_version, close_receipt_id
  INTO v_episode
  FROM w5spike.episode
  WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id
  FOR UPDATE;
  v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('episode:' || p_fiber_id || '/' || p_episode_id));

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome','CLOSE_BLOCKED','blocking_reasons',jsonb_build_array('episode_absent'),'lock_order',v_lock_order);
  END IF;

  IF v_episode.lifecycle_state = 'Closed' THEN
    RETURN jsonb_build_object('outcome','ADOPT_FINAL_CLOSE','final_outcome',v_episode.outcome,'close_receipt_id',v_episode.close_receipt_id,'lock_order',v_lock_order);
  END IF;

  IF v_episode.lifecycle_state <> 'Unloading' OR v_episode.outcome IS NOT NULL THEN
    RETURN jsonb_build_object(
      'outcome','CLOSE_BLOCKED',
      'blocking_reasons',jsonb_build_array('episode_not_unloading'),
      'episode_state_guard',jsonb_build_object('lifecycle_state',v_episode.lifecycle_state,'outcome_present',(v_episode.outcome IS NOT NULL)),
      'lock_order',v_lock_order
    );
  END IF;

  -- Empty-ledger and ordinary final close alike: if the episode is not yet
  -- sealed, perform the same active-intent scan inside the locks before close.
  IF NOT v_episode.inverse_intake_sealed THEN
    SELECT count(*) INTO v_active_acquire_count
    FROM w5spike.acquire_intent
    WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id
      AND settlement_status IN ('planned','claimed','dispatched','unknown');
    SELECT count(*) INTO v_active_compensation_count
    FROM w5spike.compensation_intent
    WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id
      AND compensation_status IN ('planned','claimed','dispatched','unknown');
    v_scan_rows := jsonb_build_object('active_acquire_count',v_active_acquire_count,'active_compensation_count',v_active_compensation_count);

    IF v_active_acquire_count > 0 OR v_active_compensation_count > 0 THEN
      v_step_key := 'final-close:' || p_fiber_id || ':' || p_episode_id;
      v_receipt_id := 'w5spike:close-defer:' || p_fiber_id || ':' || p_episode_id;
      SELECT COALESCE(max(progress_index), 0) + 1 INTO v_progress_index
      FROM w5spike.lifecycle_progress
      WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;
      INSERT INTO w5spike.receipt_journal (receipt_id, fiber_id, episode_id, step_key, input_hash, receipt_kind, diagnostic)
      VALUES (v_receipt_id || ':' || v_progress_index::text, p_fiber_id, p_episode_id, v_step_key, 'final-close', 'defer',
              jsonb_build_object('scan_rows',v_scan_rows,'reason','active intent blocks final-close seal'));
      INSERT INTO w5spike.lifecycle_progress (fiber_id, episode_id, progress_index, tx_kind, step_key, result, receipt_id, observed_fact)
      VALUES (p_fiber_id, p_episode_id, v_progress_index, 'LifecycleTx', v_step_key, 'no-advance', v_receipt_id || ':' || v_progress_index::text,
              jsonb_build_object('close_decision','defer_until_sealed','scan_rows',v_scan_rows));
      UPDATE w5spike.w5_fixture_lifecycle_progress
      SET close_state = 'blocked'
      WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;
      RETURN jsonb_build_object('outcome','DEFER_UNTIL_SEALED','scan_rows',v_scan_rows,'seal_write',false,'close_decision','defer','lock_order',v_lock_order);
    END IF;

    UPDATE w5spike.episode
    SET inverse_intake_sealed = true
    WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;
    v_sealed_in_this_tx := true;
    v_episode.inverse_intake_sealed := true;
  END IF;

  -- Lock every inverse ledger row in the same seq-DESC positional order used
  -- by the close selector before rereading the roster.  Authority+episode
  -- locks are already held; these row locks make the close-time reread direct
  -- rather than dependent on writer discipline outside this function.
  FOR v_inverse_lock IN
    SELECT il.seq
    FROM w5spike.inverse_ledger AS il
    WHERE il.fiber_id = p_fiber_id AND il.episode_id = p_episode_id
    ORDER BY il.seq DESC
    FOR UPDATE
  LOOP
    v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('inverse_ledger:' || v_inverse_lock.seq::text));
  END LOOP;

  SELECT COALESCE(jsonb_agg(to_jsonb(il) ORDER BY il.seq DESC), '[]'::jsonb)
  INTO v_roster
  FROM w5spike.inverse_ledger AS il
  WHERE il.fiber_id = p_fiber_id AND il.episode_id = p_episode_id;
  v_roster_len := jsonb_array_length(v_roster);

  IF v_roster_len > 0 THEN
    FOR v_position IN 1..v_roster_len LOOP
      v_row := v_roster -> (v_position - 1);
      v_status := v_row ->> 'status';
      IF v_status = 'consumed' THEN
        v_consumed_positions := array_append(v_consumed_positions, v_position);
      ELSIF v_status = 'inverse_failed' THEN
        v_inverse_failed_positions := array_append(v_inverse_failed_positions, v_position);
      ELSIF v_status = 'pending' THEN
        v_pending_positions := array_append(v_pending_positions, v_position);
      END IF;
    END LOOP;
  END IF;

  SELECT NOT EXISTS (
    SELECT 1
    FROM unnest(v_consumed_positions) WITH ORDINALITY AS consumed_pos(pos, ord)
    WHERE consumed_pos.pos <> consumed_pos.ord
  ) INTO v_consumed_prefix_valid;

  SELECT EXISTS (
    SELECT 1
    FROM jsonb_array_elements(v_roster) AS roster_item(elem)
    GROUP BY roster_item.elem ->> 'effect_id', (roster_item.elem ->> 'effect_version')::bigint
    HAVING count(*) > 1
  ) INTO v_duplicate_effect_identity;

  SELECT EXISTS (
    SELECT 1
    FROM jsonb_array_elements(v_roster) AS roster_item(elem)
    WHERE roster_item.elem ->> 'status' = 'consumed'
      AND roster_item.elem ->> 'consumed_receipt_id' IS NOT NULL
    GROUP BY roster_item.elem ->> 'consumed_receipt_id'
    HAVING count(*) > 1
  ) INTO v_duplicate_consumed_receipt;

  -- Lock and reread every distinct observed-domain target in ascending key
  -- order during final close.  Even though exact-consumed ledger facts are
  -- authoritative for close eligibility, the close decision must not reuse a
  -- pre-lock or prior-RetirementTx target snapshot.
  SELECT COALESCE(array_agg(target_key ORDER BY target_key COLLATE "C"), '{}'::text[])
  INTO v_target_keys
  FROM (
    SELECT DISTINCT domain_key.target_key
    FROM jsonb_array_elements(v_roster) AS roster_item(elem)
    CROSS JOIN LATERAL jsonb_array_elements_text(roster_item.elem -> 'target_keys') AS domain_key(target_key)
  ) AS distinct_keys;

  FOREACH v_target_key IN ARRAY v_target_keys LOOP
    v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('effect_target:' || v_target_key));
    SELECT target_key, owner_effect_id, owner_effect_version, payload_state, target_version
    INTO v_target
    FROM w5spike.effect_target
    WHERE target_key = v_target_key
    FOR UPDATE;
    IF FOUND THEN
      v_target_projection := v_target_projection || jsonb_build_object(
        v_target_key,
        jsonb_build_object('found',true,'owner_effect_id',v_target.owner_effect_id,'owner_effect_version',v_target.owner_effect_version,'payload_state',v_target.payload_state,'target_version',v_target.target_version)
      );
    ELSE
      v_target_projection := v_target_projection || jsonb_build_object(v_target_key, jsonb_build_object('found',false));
    END IF;
  END LOOP;

  FOR v_debt_lock IN
    SELECT debt.inverse_seq, debt.debt_kind
    FROM w5spike.compensation_debt AS debt
    WHERE debt.fiber_id = p_fiber_id AND debt.episode_id = p_episode_id
    ORDER BY debt.inverse_seq DESC, debt.debt_kind
    FOR UPDATE
  LOOP
    v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('compensation_debt:' || v_debt_lock.inverse_seq::text || ':' || v_debt_lock.debt_kind));
  END LOOP;

  SELECT count(*) INTO v_unresolved_debt_count
  FROM w5spike.compensation_debt
  WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id AND status = 'unresolved';

  FOR v_pin_lock IN
    SELECT pin.pin_id
    FROM w5spike.w5_fixture_pinc_rely AS pin
    WHERE pin.provider_fiber = p_fiber_id
      AND pin.provider_episode = p_episode_id
      AND pin.relied = true
    ORDER BY pin.pin_id
    FOR UPDATE
  LOOP
    v_lock_order := v_lock_order || jsonb_build_array(to_jsonb('relied_pin:' || v_pin_lock.pin_id));
  END LOOP;

  SELECT COALESCE(jsonb_agg(to_jsonb(pin) ORDER BY pin.pin_id), '[]'::jsonb)
  INTO v_relied_rows
  FROM w5spike.w5_fixture_pinc_rely AS pin
  WHERE pin.provider_fiber = p_fiber_id
    AND pin.provider_episode = p_episode_id
    AND pin.relied = true;

  IF NOT v_episode.inverse_intake_sealed THEN
    v_blocking_reasons := array_append(v_blocking_reasons, 'inverse_intake_not_sealed');
  END IF;
  IF NOT v_consumed_prefix_valid OR v_duplicate_effect_identity OR v_duplicate_consumed_receipt THEN
    v_blocking_reasons := array_append(v_blocking_reasons, 'corrupt_inverse_prefix');
  END IF;
  IF v_roster_len = 0 THEN
    -- Empty ledger is closeable only after the seal scan above; no reason.
    NULL;
  ELSIF COALESCE(array_length(v_consumed_positions, 1), 0) <> v_roster_len THEN
    v_blocking_reasons := array_append(v_blocking_reasons, 'exact_inverse_prefix_incomplete');
  END IF;
  IF COALESCE(array_length(v_inverse_failed_positions, 1), 0) > 0 THEN
    v_blocking_reasons := array_append(v_blocking_reasons, 'inverse_failed_present');
  END IF;
  IF v_unresolved_debt_count > 0 THEN
    v_blocking_reasons := array_append(v_blocking_reasons, 'unresolved_compensation_debt');
  END IF;
  IF jsonb_array_length(v_relied_rows) > 0 THEN
    v_blocking_reasons := array_append(v_blocking_reasons, 'active_relied_consumer');
  END IF;

  v_step_key := 'final-close:' || p_fiber_id || ':' || p_episode_id;
  v_receipt_id := 'w5spike:final-close:' || p_fiber_id || ':' || p_episode_id;
  SELECT COALESCE(max(progress_index), 0) + 1 INTO v_progress_index
  FROM w5spike.lifecycle_progress
  WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;

  IF COALESCE(array_length(v_blocking_reasons, 1), 0) > 0 THEN
    INSERT INTO w5spike.receipt_journal (receipt_id, fiber_id, episode_id, step_key, input_hash, receipt_kind, diagnostic)
    VALUES (v_receipt_id || ':blocked:' || v_progress_index::text, p_fiber_id, p_episode_id, v_step_key, 'final-close', 'final_close',
            jsonb_build_object('blocking_reasons',to_jsonb(v_blocking_reasons),'relied_rows',v_relied_rows));
    INSERT INTO w5spike.lifecycle_progress (fiber_id, episode_id, progress_index, tx_kind, step_key, result, receipt_id, observed_fact)
    VALUES (p_fiber_id, p_episode_id, v_progress_index, 'LifecycleTx', v_step_key, 'no-advance', v_receipt_id || ':blocked:' || v_progress_index::text,
            jsonb_build_object('close_decision','blocked','blocking_reasons',to_jsonb(v_blocking_reasons),'relied_rows',v_relied_rows,'target_projection',v_target_projection));
    UPDATE w5spike.w5_fixture_lifecycle_progress
    SET close_state = 'blocked'
    WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;

    RETURN jsonb_build_object(
      'outcome','CLOSE_BLOCKED',
      'blocking_reasons',to_jsonb(v_blocking_reasons),
      'relied_projection',v_relied_rows,
      'close_blocked_receipt',v_receipt_id || ':blocked:' || v_progress_index::text,
      'reread_digest',jsonb_build_object('roster_length',v_roster_len,'consumed_positions',to_jsonb(v_consumed_positions),'pending_positions',to_jsonb(v_pending_positions),'inverse_failed_positions',to_jsonb(v_inverse_failed_positions),'unresolved_debt_count',v_unresolved_debt_count,'target_projection',v_target_projection),
      'seal_write',v_sealed_in_this_tx,
      'scan_rows',v_scan_rows,
      'lock_order',v_lock_order
    );
  END IF;

  v_outcome := jsonb_build_object(
    'result','closed',
    'exact_inverse_prefix_complete',true,
    'scratch_boundary','spike_only_not_production'
  );

  UPDATE w5spike.episode
  SET lifecycle_state = 'Closed',
      outcome = v_outcome,
      close_receipt_id = v_receipt_id || ':closed:' || v_progress_index::text
  WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;

  INSERT INTO w5spike.receipt_journal (receipt_id, fiber_id, episode_id, step_key, input_hash, receipt_kind, diagnostic)
  VALUES (v_receipt_id || ':closed:' || v_progress_index::text, p_fiber_id, p_episode_id, v_step_key, 'final-close', 'final_close',
          jsonb_build_object('close_decision','closed','reread',jsonb_build_object('roster_length',v_roster_len,'relied_count',0,'debt_count',0,'target_projection',v_target_projection)));
  INSERT INTO w5spike.lifecycle_progress (fiber_id, episode_id, progress_index, tx_kind, step_key, result, receipt_id, observed_fact)
  VALUES (p_fiber_id, p_episode_id, v_progress_index, 'LifecycleTx', v_step_key, 'advance', v_receipt_id || ':closed:' || v_progress_index::text,
          jsonb_build_object('close_decision','closed','reread',jsonb_build_object('roster_length',v_roster_len,'relied_count',0,'debt_count',0)));
  UPDATE w5spike.w5_fixture_lifecycle_progress
  SET close_state = 'closed'
  WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;

  RETURN jsonb_build_object(
    'outcome','CLOSE_COMMITTED',
    'final_close_tx','independent LifecycleTx(L-Unload); caller controls this commit',
    'reread_digest',jsonb_build_object('roster_length',v_roster_len,'consumed_positions',to_jsonb(v_consumed_positions),'sealed',true,'relied_count',0,'debt_count',0,'target_projection',v_target_projection),
    'final_outcome',v_outcome,
    'close_receipt_id',v_receipt_id || ':closed:' || v_progress_index::text,
    'seal_write',v_sealed_in_this_tx,
    'scan_rows',v_scan_rows,
    'lock_order',v_lock_order
  );
END;
$$;
REVOKE ALL ON FUNCTION w5spike.w5ep_final_close(text,text) FROM PUBLIC;

RESET ROLE;
