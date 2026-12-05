-- v26 W4 spike-only inverse-consumption primitive.  This is not a complete
-- RetirementTx: it implements the frozen seal/selector/ownership/local-inverse
-- boundary shape needed by the W4 evidence matrix and deliberately does not
-- close an episode.

SET ROLE w4_catalog_owner;

CREATE FUNCTION w4spike.w4ep_consume_inverse(
  p_fiber_id text,
  p_episode_id text,
  p_inverse_seq bigint,
  p_input_hash text,
  p_descriptor_digest text,
  p_force_local_error boolean,
  p_prewrite_delay_ms integer,
  p_postfailure_precommit_delay_ms integer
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
  v_seal_json jsonb;
  v_roster jsonb := '[]'::jsonb;
  v_roster_len integer := 0;
  v_row jsonb;
  v_position integer;
  v_status text;
  v_k integer := 0;
  v_prefix_open boolean := true;
  v_consumed_positions integer[] := '{}'::integer[];
  v_pending_positions integer[] := '{}'::integer[];
  v_inverse_failed_positions integer[] := '{}'::integer[];
  v_compensated_unknown_positions integer[] := '{}'::integer[];
  v_frontier_position integer := 0;
  v_frontier_seq bigint;
  v_consumed_after_frontier boolean := false;
  v_duplicate_effect_identity boolean := false;
  v_duplicate_consumed_receipt boolean := false;
  v_duplicate_external_settlement boolean := false;
  v_consumed_below_inverse_failed boolean := false;
  v_consumed_below_compensated_unknown boolean := false;
  v_max_inverse_failed_position integer := 0;
  v_max_compensated_unknown_position integer := 0;
  v_corruption_reasons text[] := '{}'::text[];
  v_structural_corruption boolean := false;
  v_observed_prefix jsonb;
  v_requested jsonb;
  v_requested_position bigint;
  v_requested_found boolean := false;
  v_inverse RECORD;
  v_target RECORD;
  v_target_found boolean := false;
  v_ownership_mismatches text[] := '{}'::text[];
  v_ownership_comparison jsonb := '{}'::jsonb;
  v_failure_kind text;
  v_failure_code text;
  v_failure_diagnostic jsonb;
  v_compensation_error text;
  v_progress_index bigint;
  v_receipt_id text;
  v_step_key text;
  v_defer_count integer;
BEGIN
  IF p_fiber_id IS NULL OR btrim(p_fiber_id) = ''
     OR p_episode_id IS NULL OR btrim(p_episode_id) = ''
     OR p_inverse_seq IS NULL
     OR p_input_hash IS NULL OR btrim(p_input_hash) = ''
     OR p_descriptor_digest IS NULL OR btrim(p_descriptor_digest) = ''
     OR p_force_local_error IS NULL
     OR p_prewrite_delay_ms IS NULL OR p_prewrite_delay_ms < 0
     OR p_postfailure_precommit_delay_ms IS NULL OR p_postfailure_precommit_delay_ms < 0 THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_INPUT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','invalid consume-inverse input')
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

  -- Contract first lock for this authority-class root entrypoint.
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

  -- Transaction-scoped root marker, deliberately checked in pg_locks before
  -- acquisition because advisory locks are re-entrant within one session.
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

  -- Authority -> episode FOR UPDATE.  All lifecycle facts below are reread
  -- from this locked row, never from a pre-lock snapshot.
  SELECT fiber_id, episode_id, lifecycle_state, inverse_intake_sealed, outcome, episode_version
  INTO v_episode
  FROM w4spike.episode
  WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id
  FOR UPDATE;

  IF NOT FOUND OR v_episode.lifecycle_state <> 'Unloading' OR v_episode.outcome IS NOT NULL THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_STATE_TRANSITION',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','episode missing or not locked in open Unloading state','episode_found',FOUND,'locked_lifecycle_state',v_episode.lifecycle_state,'locked_outcome_present',(v_episode.outcome IS NOT NULL)),
      'observed_episode_version',v_episode.episode_version::text,
      'inverse_seq',p_inverse_seq::text
    );
  END IF;

  v_already_sealed := v_episode.inverse_intake_sealed;
  v_seal_json := jsonb_build_object(
    'already_sealed',v_already_sealed,
    'sealed_in_this_tx',false,
    'sealable',v_already_sealed,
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

  -- Materialize the complete ledger roster in seq DESC order inside the
  -- authority+episode locks.  Positions, not numeric contiguity or sequence
  -- maxima, are the committed ordering evidence.
  SELECT COALESCE(jsonb_agg(to_jsonb(il) ORDER BY il.seq DESC), '[]'::jsonb)
  INTO v_roster
  FROM w4spike.inverse_ledger AS il
  WHERE il.fiber_id = p_fiber_id AND il.episode_id = p_episode_id;

  v_roster_len := jsonb_array_length(v_roster);
  IF v_roster_len > 0 THEN
    FOR v_position IN 1..v_roster_len LOOP
      v_row := v_roster -> (v_position - 1);
      v_status := v_row ->> 'status';
      IF v_status = 'consumed' THEN
        v_consumed_positions := array_append(v_consumed_positions, v_position);
      ELSIF v_status = 'pending' THEN
        v_pending_positions := array_append(v_pending_positions, v_position);
      ELSIF v_status = 'inverse_failed' THEN
        v_inverse_failed_positions := array_append(v_inverse_failed_positions, v_position);
      ELSIF v_status = 'compensated_unknown' THEN
        v_compensated_unknown_positions := array_append(v_compensated_unknown_positions, v_position);
      END IF;

      IF v_prefix_open AND v_status = 'consumed' AND v_position = v_k + 1 THEN
        v_k := v_k + 1;
      ELSE
        v_prefix_open := false;
      END IF;
    END LOOP;
  END IF;

  IF v_roster_len > 0 AND v_k < v_roster_len THEN
    v_frontier_position := v_k + 1;
    v_frontier_seq := ((v_roster -> v_k) ->> 'seq')::bigint;
  ELSE
    v_frontier_position := 0;
    v_frontier_seq := NULL;
  END IF;

  SELECT EXISTS (
    SELECT 1
    FROM jsonb_array_elements(v_roster) WITH ORDINALITY AS roster_item(elem, item_position)
    WHERE elem ->> 'status' = 'consumed'
      AND item_position > v_k
  ) INTO v_consumed_after_frontier;

  SELECT EXISTS (
    SELECT 1
    FROM jsonb_array_elements(v_roster) AS roster_item(elem)
    GROUP BY elem ->> 'effect_id', (elem ->> 'effect_version')::bigint
    HAVING count(*) > 1
  ) INTO v_duplicate_effect_identity;

  SELECT EXISTS (
    SELECT 1
    FROM jsonb_array_elements(v_roster) AS roster_item(elem)
    WHERE elem ->> 'status' = 'consumed'
      AND elem ->> 'consumed_receipt_id' IS NOT NULL
    GROUP BY elem ->> 'consumed_receipt_id'
    HAVING count(*) > 1
  ) INTO v_duplicate_consumed_receipt;

  SELECT
    EXISTS (
      SELECT 1
      FROM w4spike.receipt_journal
      WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id
        AND receipt_kind = 'compensation'
      GROUP BY fiber_id, episode_id, step_key, receipt_kind
      HAVING count(*) > 1
    )
    OR EXISTS (
      SELECT 1
      FROM w4spike.lifecycle_progress
      WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id
        AND result = 'advance'
        AND step_key LIKE 'inverse:%'
      GROUP BY fiber_id, episode_id, step_key, result
      HAVING count(*) > 1
    )
  INTO v_duplicate_external_settlement;

  SELECT COALESCE(max(item_position), 0)::integer
  INTO v_max_inverse_failed_position
  FROM jsonb_array_elements(v_roster) WITH ORDINALITY AS roster_item(elem, item_position)
  WHERE elem ->> 'status' = 'inverse_failed';

  SELECT COALESCE(max(item_position), 0)::integer
  INTO v_max_compensated_unknown_position
  FROM jsonb_array_elements(v_roster) WITH ORDINALITY AS roster_item(elem, item_position)
  WHERE elem ->> 'status' = 'compensated_unknown';

  IF v_max_inverse_failed_position > v_k THEN
    SELECT EXISTS (
      SELECT 1
      FROM jsonb_array_elements(v_roster) WITH ORDINALITY AS roster_item(elem, item_position)
      WHERE elem ->> 'status' = 'consumed'
        AND item_position > v_max_inverse_failed_position
    ) INTO v_consumed_below_inverse_failed;
  END IF;

  IF v_max_compensated_unknown_position > v_k THEN
    SELECT EXISTS (
      SELECT 1
      FROM jsonb_array_elements(v_roster) WITH ORDINALITY AS roster_item(elem, item_position)
      WHERE elem ->> 'status' = 'consumed'
        AND item_position > v_max_compensated_unknown_position
    ) INTO v_consumed_below_compensated_unknown;
  END IF;

  IF v_consumed_after_frontier THEN
    v_corruption_reasons := array_append(v_corruption_reasons, 'consumed_after_frontier');
  END IF;
  IF v_duplicate_effect_identity THEN
    v_corruption_reasons := array_append(v_corruption_reasons, 'duplicate_effect_identity_across_seqs');
  END IF;
  IF v_duplicate_consumed_receipt OR v_duplicate_external_settlement THEN
    v_corruption_reasons := array_append(v_corruption_reasons, 'duplicate_consumed_settlement_evidence');
  END IF;
  IF v_consumed_below_inverse_failed THEN
    v_corruption_reasons := array_append(v_corruption_reasons, 'consumed_below_inverse_failed');
  END IF;
  IF v_consumed_below_compensated_unknown THEN
    v_corruption_reasons := array_append(v_corruption_reasons, 'consumed_below_compensated_unknown');
  END IF;
  v_structural_corruption := cardinality(v_corruption_reasons) > 0;

  v_observed_prefix := jsonb_build_object(
    'ordering','seq_desc positional prefix',
    'k',v_k,
    'frontier_position',v_frontier_position,
    'frontier_seq',v_frontier_seq::text,
    'next_position',v_frontier_position,
    'next_seq',v_frontier_seq::text,
    'consumed_positions',to_jsonb(v_consumed_positions),
    'pending_positions',to_jsonb(v_pending_positions),
    'inverse_failed_positions',to_jsonb(v_inverse_failed_positions),
    'compensated_unknown_positions',to_jsonb(v_compensated_unknown_positions),
    'structural_corruption',v_structural_corruption,
    'corruption_reasons',to_jsonb(v_corruption_reasons),
    'empty',(v_roster_len = 0),
    'exhausted',(v_roster_len > 0 AND cardinality(v_consumed_positions) = v_roster_len),
    'numeric_contiguity_used',false,
    'sequence_maximum_used',false
  );

  -- inverse_failed has contract precedence over seal/structure handling and
  -- never writes an additional defer receipt.
  SELECT count(*)::integer INTO v_inverse_failed_count
  FROM w4spike.inverse_ledger
  WHERE fiber_id = p_fiber_id
    AND episode_id = p_episode_id
    AND status = 'inverse_failed';

  IF v_inverse_failed_count > 0 THEN
    RETURN jsonb_build_object(
      'outcome','BLOCKED_INVERSE_FAILED',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('primary_precedence','inverse_failed_before_structure','inverse_failed_count',v_inverse_failed_count,'structural_corruption_also_present',v_structural_corruption,'corruption_reasons',to_jsonb(v_corruption_reasons)),
      'observed_episode_version',v_episode.episode_version::text,
      'observed_prefix',v_observed_prefix,
      'inverse_seq',p_inverse_seq::text,
      'seal',v_seal_json
    );
  END IF;

  -- Seal scan.  Both acquisition and compensation scans always run to
  -- completion; active planned/claimed/dispatched/unknown rows in either class
  -- block sealing.  Terminal settled/not_sent rows do not block.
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
      -- This is the only write-bearing seal failure branch.  It is reached
      -- after the mandatory authority/episode locks, so the spike-only delay
      -- window is legal here even though no inverse/target lock is needed.
      IF p_prewrite_delay_ms > 0 THEN
        PERFORM pg_sleep(p_prewrite_delay_ms / 1000.0);
      END IF;

      SELECT count(*)::integer INTO v_defer_count
      FROM w4spike.receipt_journal
      WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id AND receipt_kind = 'defer';
      SELECT COALESCE(max(progress_index), 0) + 1 INTO v_progress_index
      FROM w4spike.lifecycle_progress
      WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;

      v_step_key := 'inverse-consume:' || p_inverse_seq::text || ':defer-seal:' || (v_defer_count + 1)::text;
      v_receipt_id := 'w4spike:defer-seal:consume:' || p_fiber_id || ':' || p_episode_id || ':' || (v_defer_count + 1)::text;
      PERFORM w4spike.w4write_receipt_row(
        v_receipt_id, p_fiber_id, p_episode_id, v_step_key, p_input_hash, 'defer',
        jsonb_build_object('seal',v_seal_json,'inverse_seq',p_inverse_seq::text)
      );
      PERFORM w4spike.w4write_progress_row(
        p_fiber_id, p_episode_id, v_progress_index, 'W4-Inverse-Seal', 'RetirementTx',
        v_step_key, 'no-advance', v_receipt_id,
        jsonb_build_object('seal',v_seal_json,'inverse_seq',p_inverse_seq::text)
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

    -- The actual seal UPDATE is deliberately deferred until a consumption
    -- success/ordinary-failure write set is known.  That keeps structural or
    -- caller rejection outcomes exactly zero-delta while still making the
    -- first real consumption seal atomically in the same top transaction.
    v_needs_seal := true;
  END IF;

  IF v_structural_corruption THEN
    RETURN jsonb_build_object(
      'outcome','CORRUPT_STOP',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('corruption_reasons',to_jsonb(v_corruption_reasons),'zero_delta',true),
      'observed_episode_version',v_episode.episode_version::text,
      'observed_prefix',v_observed_prefix,
      'inverse_seq',p_inverse_seq::text,
      'seal',v_seal_json
    );
  END IF;

  IF v_roster_len = 0 THEN
    RETURN jsonb_build_object(
      'outcome','EMPTY_LEDGER_CLOSE_ELIGIBLE',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('close_performed',false),
      'observed_episode_version',v_episode.episode_version::text,
      'observed_prefix',v_observed_prefix,
      'inverse_seq',p_inverse_seq::text,
      'seal',v_seal_json
    );
  END IF;

  SELECT elem, item_position
  INTO v_requested, v_requested_position
  FROM jsonb_array_elements(v_roster) WITH ORDINALITY AS roster_item(elem, item_position)
  WHERE (elem ->> 'seq')::bigint = p_inverse_seq;

  v_requested_found := FOUND;

  -- Roster absence is classified only after the locked-row retry/identity
  -- precedence path below, so a fully consumed ledger cannot mask exact retry.
  IF v_requested_found THEN
    -- Lock the inverse row and reread all retry/identity facts.  The roster is
    -- ordering evidence; it is not a substitute for this locked row reread.
    SELECT fiber_id, episode_id, seq, effect_id, effect_version, target_key,
           observed_domain, input_hash, descriptor_digest, descriptor_version,
           before_owner_effect_id, before_owner_effect_version, before_state,
           inverse_kind, status, failure_code, diagnostic, consumed_receipt_id
    INTO v_inverse
    FROM w4spike.inverse_ledger
    WHERE fiber_id = p_fiber_id
      AND episode_id = p_episode_id
      AND seq = p_inverse_seq
    FOR UPDATE;

    IF NOT FOUND THEN
      RETURN jsonb_build_object(
        'outcome','CORRUPT_STOP',
        'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
        'write_summary',jsonb_build_object('zero_delta',true),
        'receipt_id',NULL,
        'diagnostic',jsonb_build_object('corruption_reasons',jsonb_build_array('roster_row_disappeared_before_inverse_lock')),
        'observed_episode_version',v_episode.episode_version::text,
        'observed_prefix',v_observed_prefix,
        'inverse_seq',p_inverse_seq::text,
        'seal',v_seal_json
      );
    END IF;

    IF v_inverse.status = 'consumed' THEN
      IF v_inverse.input_hash = p_input_hash AND v_inverse.descriptor_digest = p_descriptor_digest THEN
        RETURN jsonb_build_object(
          'outcome','EXACT_RETRY_ADOPTED',
          'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
          'write_summary',jsonb_build_object('zero_delta',true,'target_mutation_count',0,'lifecycle_progress_inserted',0,'receipt_journal_inserted',0),
          'receipt_id',NULL,
          'diagnostic',jsonb_build_object('adoption_kind','exact_consumed_retry','zero_delta',true),
          'observed_episode_version',v_episode.episode_version::text,
          'observed_prefix',v_observed_prefix,
          'position',v_requested_position::text,
          'inverse_seq',p_inverse_seq::text,
          'settlement_receipt_id',v_inverse.consumed_receipt_id,
          'seal',v_seal_json
        );
      END IF;
      RETURN jsonb_build_object(
        'outcome','IDENTITY_CONFLICT',
        'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
        'write_summary',jsonb_build_object('zero_delta',true),
        'receipt_id',NULL,
        'diagnostic',jsonb_build_object('reason','consumed inverse retry input_hash/descriptor mismatch','zero_delta',true),
        'observed_episode_version',v_episode.episode_version::text,
        'observed_prefix',v_observed_prefix,
        'position',v_requested_position::text,
        'inverse_seq',p_inverse_seq::text,
        'seal',v_seal_json
      );
    END IF;

    IF v_inverse.status = 'inverse_failed' THEN
      RETURN jsonb_build_object(
        'outcome','BLOCKED_INVERSE_FAILED',
        'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
        'write_summary',jsonb_build_object('zero_delta',true),
        'receipt_id',NULL,
        'diagnostic',jsonb_build_object('primary_precedence','inverse_failed_before_structure','zero_delta',true),
        'observed_episode_version',v_episode.episode_version::text,
        'observed_prefix',v_observed_prefix,
        'position',v_requested_position::text,
        'inverse_seq',p_inverse_seq::text,
        'seal',v_seal_json
      );
    END IF;
  END IF;

  -- Exact consumed retry/identity handling above is more specific than the
  -- close-eligible exhausted-ledger outcome.  Exhaustion is therefore a
  -- fallback after inverse_failed, seal, and structural roster checks and
  -- after an existing consumed stable key has had the opportunity to adopt
  -- or reject the retry without writes.
  IF cardinality(v_consumed_positions) = v_roster_len THEN
    RETURN jsonb_build_object(
      'outcome','LEDGER_EXHAUSTED_CLOSE_ELIGIBLE',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('close_performed',false),
      'observed_episode_version',v_episode.episode_version::text,
      'observed_prefix',v_observed_prefix,
      'inverse_seq',p_inverse_seq::text,
      'seal',v_seal_json
    );
  END IF;

  IF NOT v_requested_found THEN
    RETURN jsonb_build_object(
      'outcome','OUT_OF_ORDER_REJECT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','requested inverse row absent from materialized seq DESC roster','zero_delta',true),
      'observed_episode_version',v_episode.episode_version::text,
      'observed_prefix',v_observed_prefix,
      'inverse_seq',p_inverse_seq::text,
      'seal',v_seal_json
    );
  END IF;

  IF v_requested_position <> v_k + 1 THEN
    RETURN jsonb_build_object(
      'outcome','OUT_OF_ORDER_REJECT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('requested_position',v_requested_position::text,'required_position',(v_k + 1)::text,'zero_delta',true),
      'observed_episode_version',v_episode.episode_version::text,
      'observed_prefix',v_observed_prefix,
      'position',v_requested_position::text,
      'inverse_seq',p_inverse_seq::text,
      'seal',v_seal_json
    );
  END IF;

  IF v_inverse.status = 'compensated_unknown' THEN
    RETURN jsonb_build_object(
      'outcome','BLOCKED_COMPENSATION_DEBT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('zero_delta',true,'counted_in_exact_prefix',false),
      'observed_episode_version',v_episode.episode_version::text,
      'observed_prefix',v_observed_prefix,
      'position',v_requested_position::text,
      'inverse_seq',p_inverse_seq::text,
      'seal',v_seal_json
    );
  END IF;

  IF v_inverse.status <> 'pending' THEN
    RETURN jsonb_build_object(
      'outcome','CORRUPT_STOP',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('corruption_reasons',jsonb_build_array('frontier_status_not_pending'),'locked_status',v_inverse.status),
      'observed_episode_version',v_episode.episode_version::text,
      'observed_prefix',v_observed_prefix,
      'position',v_requested_position::text,
      'inverse_seq',p_inverse_seq::text,
      'seal',v_seal_json
    );
  END IF;

  IF v_inverse.input_hash <> p_input_hash OR v_inverse.descriptor_digest <> p_descriptor_digest THEN
    RETURN jsonb_build_object(
      'outcome','IDENTITY_CONFLICT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object(
        'reason','request input_hash/descriptor identity mismatch',
        'mismatches',CASE WHEN v_inverse.input_hash <> p_input_hash AND v_inverse.descriptor_digest <> p_descriptor_digest THEN jsonb_build_array('input_hash','descriptor_digest') WHEN v_inverse.input_hash <> p_input_hash THEN jsonb_build_array('input_hash') ELSE jsonb_build_array('descriptor_digest') END,
        'zero_delta',true
      ),
      'observed_episode_version',v_episode.episode_version::text,
      'observed_prefix',v_observed_prefix,
      'position',v_requested_position::text,
      'inverse_seq',p_inverse_seq::text,
      'seal',v_seal_json
    );
  END IF;

  -- Descriptor target keys are locked in lexicographic ascending order.  The
  -- W4 inverse descriptor carries one target key, so this singleton lock is
  -- canonically ordered while preserving the same stable-key tier shape.
  SELECT target_key, observed_domain, owner_effect_id, owner_effect_version, payload_state, target_version
  INTO v_target
  FROM w4spike.effect_target
  WHERE target_key = v_inverse.target_key
  FOR UPDATE;
  v_target_found := FOUND;

  -- All mandatory authority/episode/inverse/target locks that exist are now
  -- held.  This is the sole legal prewrite delay point for consumption.
  IF p_prewrite_delay_ms > 0 THEN
    PERFORM pg_sleep(p_prewrite_delay_ms / 1000.0);
  END IF;

  v_failure_kind := NULL;
  v_failure_diagnostic := NULL;
  v_compensation_error := NULL;

  IF NOT v_target_found THEN
    v_failure_kind := 'missing_target';
    v_failure_code := 'TARGET_MISSING';
    v_ownership_mismatches := array_append(v_ownership_mismatches, 'target_missing');
    v_ownership_comparison := jsonb_build_object(
      'exact',false,
      'failure_kind','missing_target',
      'mismatches',to_jsonb(v_ownership_mismatches),
      'target_key',v_inverse.target_key
    );
  ELSE
    IF v_target.owner_effect_id <> v_inverse.effect_id THEN
      v_ownership_mismatches := array_append(v_ownership_mismatches, 'owner_effect_id');
    END IF;
    IF v_target.owner_effect_version <> v_inverse.effect_version THEN
      v_ownership_mismatches := array_append(v_ownership_mismatches, 'owner_effect_version');
    END IF;
    IF v_target.observed_domain <> v_inverse.observed_domain THEN
      v_ownership_mismatches := array_append(v_ownership_mismatches, 'observed_domain');
    END IF;

    v_ownership_comparison := jsonb_build_object(
      'exact',(cardinality(v_ownership_mismatches) = 0),
      'failure_kind',CASE WHEN cardinality(v_ownership_mismatches) = 0 THEN NULL ELSE 'target_ownership_mismatch' END,
      'mismatches',to_jsonb(v_ownership_mismatches),
      'comparisons',jsonb_build_object(
        'owner_effect_id',jsonb_build_object('expected',v_inverse.effect_id,'observed',v_target.owner_effect_id,'exact',(v_target.owner_effect_id = v_inverse.effect_id)),
        'owner_effect_version',jsonb_build_object('expected',v_inverse.effect_version::text,'observed',v_target.owner_effect_version::text,'exact',(v_target.owner_effect_version = v_inverse.effect_version)),
        'observed_domain',jsonb_build_object('expected',v_inverse.observed_domain,'observed',v_target.observed_domain,'exact',(v_target.observed_domain = v_inverse.observed_domain))
      )
    );

    IF cardinality(v_ownership_mismatches) <> 0 THEN
      v_failure_kind := 'target_ownership_mismatch';
      v_failure_code := 'TARGET_OWNERSHIP_MISMATCH';
    ELSE
      -- The compensation error boundary starts only after every mandatory
      -- authority/episode/inverse/target lock has been acquired.  Therefore
      -- rollback of this PL/pgSQL subtransaction removes target DML but cannot
      -- release those pre-existing authoritative row locks.
      BEGIN
        PERFORM w4spike.w4write_effect_target_inverse(
          v_inverse.target_key,
          v_inverse.observed_domain,
          v_inverse.before_owner_effect_id,
          v_inverse.before_owner_effect_version,
          v_inverse.before_state,
          v_target.target_version + 1
        );
        IF p_force_local_error THEN
          RAISE EXCEPTION 'w4 deterministic local inverse error' USING ERRCODE = 'W4001';
        END IF;
      EXCEPTION WHEN SQLSTATE 'W4001' THEN
        v_compensation_error := SQLERRM;
      END;

      IF v_compensation_error IS NOT NULL THEN
        v_failure_kind := 'deterministic_local_inverse_error';
        v_failure_code := 'DETERMINISTIC_LOCAL_INVERSE_ERROR';
      END IF;
    END IF;
  END IF;

  IF v_failure_kind IS NOT NULL THEN
    v_failure_diagnostic := jsonb_build_object(
      'failure_kind',v_failure_kind,
      'ownership_comparison',v_ownership_comparison,
      'compensation_error',v_compensation_error,
      'target_write',false,
      'compensation_dml_rolled_back',(v_failure_kind = 'deterministic_local_inverse_error'),
      'position',v_requested_position::text,
      'inverse_seq',p_inverse_seq::text
    );

    -- Ordinary inverse failure is a write-bearing outcome.  If this is the
    -- first sealing consumption, the seal UPDATE is part of the same atomic
    -- top-level write set as inverse_failed+diagnostic+progress.
    IF v_needs_seal THEN
      v_sealed_in_this_tx := w4spike.w4seal_inverse_intake(p_fiber_id, p_episode_id);
    END IF;
    v_seal_json := jsonb_set(v_seal_json, '{sealed_in_this_tx}', to_jsonb(v_sealed_in_this_tx), true);

    SELECT COALESCE(max(progress_index), 0) + 1 INTO v_progress_index
    FROM w4spike.lifecycle_progress
    WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;
    v_step_key := 'inverse:' || p_fiber_id || ':' || p_episode_id || ':' || p_inverse_seq::text;
    v_receipt_id := 'w4spike:inverse-failure:' || p_fiber_id || ':' || p_episode_id || ':' || p_inverse_seq::text;

    PERFORM w4spike.w4write_inverse_outcome(
      p_fiber_id, p_episode_id, p_inverse_seq, 'inverse_failed',
      v_failure_code, v_failure_diagnostic, NULL
    );
    PERFORM w4spike.w4write_receipt_row(
      v_receipt_id, p_fiber_id, p_episode_id, v_step_key, p_input_hash, 'diagnostic',
      v_failure_diagnostic
    );
    PERFORM w4spike.w4write_progress_row(
      p_fiber_id, p_episode_id, v_progress_index, 'W4-Inverse-Consume', 'RetirementTx',
      v_step_key, 'no-advance', v_receipt_id,
      jsonb_build_object('failure',v_failure_diagnostic,'observed_prefix',v_observed_prefix,'seal',v_seal_json)
    );

    -- Keep the already-acquired authority/episode/inverse/target locks held
    -- for a deterministic pre-commit window in the inverse-error schedule.
    IF p_postfailure_precommit_delay_ms > 0 THEN
      PERFORM pg_sleep(p_postfailure_precommit_delay_ms / 1000.0);
    END IF;

    RETURN jsonb_build_object(
      'outcome','inverse_failed',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('inverse_ledger_updated',1,'receipt_journal_inserted',1,'lifecycle_progress_inserted',1,'effect_target_updated',0,'episode_seal_updated',CASE WHEN v_sealed_in_this_tx THEN 1 ELSE 0 END),
      'receipt_id',v_receipt_id,
      'diagnostic',v_failure_diagnostic,
      'observed_episode_version',v_episode.episode_version::text,
      'observed_prefix',v_observed_prefix,
      'position',v_requested_position::text,
      'inverse_seq',p_inverse_seq::text,
      'seal',v_seal_json,
      'failure',jsonb_build_object('failure_kind',v_failure_kind,'failure_code',v_failure_code,'target_write',false,'inverse_status','inverse_failed','diagnostic_receipt',true,'no_advance_progress',true)
    );
  END IF;

  -- Ownership is exact and the local inverse restoration has not raised an
  -- ordinary error.  consumed+target restoration+receipt+progress are one
  -- atomic top-level write set; an outer error aborts all of them together.
  IF v_needs_seal THEN
    v_sealed_in_this_tx := w4spike.w4seal_inverse_intake(p_fiber_id, p_episode_id);
  END IF;
  v_seal_json := jsonb_set(v_seal_json, '{sealed_in_this_tx}', to_jsonb(v_sealed_in_this_tx), true);

  SELECT COALESCE(max(progress_index), 0) + 1 INTO v_progress_index
  FROM w4spike.lifecycle_progress
  WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;
  v_step_key := 'inverse:' || p_fiber_id || ':' || p_episode_id || ':' || p_inverse_seq::text;
  v_receipt_id := 'w4spike:consume-inverse:' || p_fiber_id || ':' || p_episode_id || ':' || p_inverse_seq::text;

  PERFORM w4spike.w4write_inverse_outcome(
    p_fiber_id, p_episode_id, p_inverse_seq, 'consumed',
    NULL,
    jsonb_build_object('ownership_comparison',v_ownership_comparison,'position',v_requested_position::text),
    v_receipt_id
  );
  PERFORM w4spike.w4write_receipt_row(
    v_receipt_id, p_fiber_id, p_episode_id, v_step_key, p_input_hash, 'compensation',
    jsonb_build_object('ownership_comparison',v_ownership_comparison,'position',v_requested_position::text,'seal',v_seal_json)
  );
  PERFORM w4spike.w4write_progress_row(
    p_fiber_id, p_episode_id, v_progress_index, 'W4-Inverse-Consume', 'RetirementTx',
    v_step_key, 'advance', v_receipt_id,
    jsonb_build_object('ownership_comparison',v_ownership_comparison,'observed_prefix',v_observed_prefix,'position',v_requested_position::text,'seal',v_seal_json)
  );

  RETURN jsonb_build_object(
    'outcome','CONSUMED',
    'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
    'write_summary',jsonb_build_object('inverse_ledger_updated',1,'effect_target_updated',1,'receipt_journal_inserted',1,'lifecycle_progress_inserted',1,'episode_seal_updated',CASE WHEN v_sealed_in_this_tx THEN 1 ELSE 0 END),
    'receipt_id',v_receipt_id,
    'diagnostic',jsonb_build_object(),
    'observed_episode_version',v_episode.episode_version::text,
    'observed_prefix',v_observed_prefix,
    'position',v_requested_position::text,
    'inverse_seq',p_inverse_seq::text,
    'settlement_receipt_id',v_receipt_id,
    'seal',v_seal_json,
    'decision_facts',jsonb_build_object('target_key',v_inverse.target_key,'target_keys_ascending',jsonb_build_array(v_inverse.target_key),'ownership_exact',true,'new_target_version',(v_target.target_version + 1)::text)
  );
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4ep_consume_inverse(text,text,bigint,text,text,boolean,integer,integer) FROM PUBLIC;

RESET ROLE;
