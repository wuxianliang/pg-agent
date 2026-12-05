-- v26 W4 spike-only runtime transaction entrypoints: lifecycle surrogates.
-- These functions are the only runtime-approved paths for their write sets.
-- They use static SQL only, take the frozen contract first lock before the
-- transaction root marker, perform all authoritative rereads after locking,
-- and return jsonb evidence with bigint values encoded as decimal strings.

SET ROLE w4_catalog_owner;

CREATE FUNCTION w4spike.w4ep_register_fiber(
  p_fiber_id text,
  p_parent_fiber_id text,
  p_target_digest text,
  p_target_version bigint,
  p_prewrite_delay_ms integer
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = w4spike, pg_catalog
AS $$
DECLARE
  v_authority_scope text;
  v_marker_held boolean;
  v_fiber_exists boolean;
  v_parent RECORD;
  v_progress_index bigint;
  v_receipt_id text;
  v_input_hash text;
  v_step_key text;
BEGIN
  IF p_fiber_id IS NULL OR btrim(p_fiber_id) = ''
     OR p_target_digest IS NULL OR btrim(p_target_digest) = ''
     OR p_target_version IS NULL OR p_target_version < 0
     OR p_prewrite_delay_ms IS NULL OR p_prewrite_delay_ms < 0
     OR (p_parent_fiber_id IS NOT NULL AND (btrim(p_parent_fiber_id) = '' OR p_parent_fiber_id = p_fiber_id)) THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_INPUT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','invalid w4ep_register_fiber input')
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

  -- Post-authority-lock rereads: parent existence/retirement and duplicate
  -- fiber identity are never trusted from caller-supplied pre-lock facts.
  SELECT EXISTS (
    SELECT 1 FROM w4spike.fiber_registry WHERE fiber_id = p_fiber_id
  ) INTO v_fiber_exists;
  IF v_fiber_exists THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_INPUT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','fiber identity already exists')
    );
  END IF;

  IF p_parent_fiber_id IS NOT NULL THEN
    SELECT fiber_id, retired INTO v_parent
    FROM w4spike.fiber_registry
    WHERE fiber_id = p_parent_fiber_id;
    IF NOT FOUND OR v_parent.retired THEN
      RETURN jsonb_build_object(
        'outcome','INVALID_INPUT',
        'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
        'write_summary',jsonb_build_object('zero_delta',true),
        'receipt_id',NULL,
        'diagnostic',jsonb_build_object('reason','parent fiber missing or retired','parent_fiber_id',p_parent_fiber_id)
      );
    END IF;
  END IF;

  IF p_prewrite_delay_ms > 0 THEN
    PERFORM pg_sleep(p_prewrite_delay_ms / 1000.0);
  END IF;

  SELECT COALESCE(max(progress_index), 0) + 1 INTO v_progress_index
  FROM w4spike.lifecycle_progress
  WHERE fiber_id = p_fiber_id AND episode_id = 'w4-fiber-control';

  v_step_key := 'fiber:' || p_fiber_id || ':register';
  v_receipt_id := 'w4spike:register-fiber:' || p_fiber_id;
  v_input_hash := 'sha256:' || encode(sha256(convert_to(
    'w4ep_register_fiber|' || p_fiber_id || '|' || COALESCE(p_parent_fiber_id, '<null>') || '|' ||
    p_target_digest || '|' || p_target_version::text,
    'UTF8'
  )), 'hex');

  PERFORM w4spike.w4write_fiber_row(p_fiber_id, p_parent_fiber_id, p_target_digest, p_target_version);
  PERFORM w4spike.w4write_receipt_row(
    v_receipt_id, p_fiber_id, 'w4-fiber-control', v_step_key, v_input_hash, 'lifecycle',
    jsonb_build_object('operation','register_fiber','parent_fiber_id',p_parent_fiber_id)
  );
  PERFORM w4spike.w4write_progress_row(
    p_fiber_id, 'w4-fiber-control', v_progress_index, 'O-Insert', 'LifecycleTx',
    v_step_key, 'advance', v_receipt_id,
    jsonb_build_object('operation','register_fiber','target_version',p_target_version::text)
  );

  RETURN jsonb_build_object(
    'outcome','lifecycle_control_success',
    'operation','register_fiber',
    'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
    'write_summary',jsonb_build_object('fiber_registry_inserted',1,'receipt_journal_inserted',1,'lifecycle_progress_inserted',1),
    'receipt_id',v_receipt_id,
    'diagnostic',jsonb_build_object(),
    'decision_facts',jsonb_build_object('fiber_id',p_fiber_id,'parent_fiber_id',p_parent_fiber_id,'post_lock_duplicate',false,'target_version',p_target_version::text)
  );
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4ep_register_fiber(text,text,text,bigint,integer) FROM PUBLIC;

CREATE FUNCTION w4spike.w4ep_begin_episode(
  p_fiber_id text,
  p_episode_id text,
  p_prewrite_delay_ms integer
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = w4spike, pg_catalog
AS $$
DECLARE
  v_authority_scope text;
  v_marker_held boolean;
  v_fiber RECORD;
  v_episode_exists boolean;
  v_committed_view_digest text;
  v_progress_index bigint;
  v_receipt_id text;
  v_input_hash text;
  v_step_key text;
BEGIN
  IF p_fiber_id IS NULL OR btrim(p_fiber_id) = ''
     OR p_episode_id IS NULL OR btrim(p_episode_id) = ''
     OR p_prewrite_delay_ms IS NULL OR p_prewrite_delay_ms < 0 THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_INPUT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','invalid w4ep_begin_episode input')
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

  -- Authority is held, so these identity facts are authoritative post-lock reads.
  SELECT fiber_id, retired, target_digest, target_version INTO v_fiber
  FROM w4spike.fiber_registry
  WHERE fiber_id = p_fiber_id;
  IF NOT FOUND OR v_fiber.retired THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_INPUT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','fiber missing or retired','fiber_id',p_fiber_id)
    );
  END IF;

  SELECT EXISTS (
    SELECT 1 FROM w4spike.episode WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id
  ) INTO v_episode_exists;
  IF v_episode_exists THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_INPUT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','episode identity already exists')
    );
  END IF;

  v_committed_view_digest := encode(sha256(convert_to(
    p_fiber_id || ':' || p_episode_id || ':w4-spike-initial-view', 'UTF8'
  )), 'hex');

  IF p_prewrite_delay_ms > 0 THEN
    PERFORM pg_sleep(p_prewrite_delay_ms / 1000.0);
  END IF;

  SELECT COALESCE(max(progress_index), 0) + 1 INTO v_progress_index
  FROM w4spike.lifecycle_progress
  WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;

  v_step_key := 'episode:' || p_fiber_id || ':' || p_episode_id || ':begin';
  v_receipt_id := 'w4spike:begin-episode:' || p_fiber_id || ':' || p_episode_id;
  v_input_hash := 'sha256:' || encode(sha256(convert_to(
    'w4ep_begin_episode|' || p_fiber_id || '|' || p_episode_id || '|' || v_committed_view_digest,
    'UTF8'
  )), 'hex');

  PERFORM w4spike.w4write_episode_row(p_fiber_id, p_episode_id, v_committed_view_digest);
  PERFORM w4spike.w4write_receipt_row(
    v_receipt_id, p_fiber_id, p_episode_id, v_step_key, v_input_hash, 'lifecycle',
    jsonb_build_object('operation','begin_episode','committed_view_digest',v_committed_view_digest)
  );
  PERFORM w4spike.w4write_progress_row(
    p_fiber_id, p_episode_id, v_progress_index, 'L-Begin', 'LifecycleTx',
    v_step_key, 'advance', v_receipt_id,
    jsonb_build_object('operation','begin_episode','episode_version','1')
  );

  RETURN jsonb_build_object(
    'outcome','lifecycle_control_success',
    'operation','begin_episode',
    'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
    'write_summary',jsonb_build_object('episode_inserted',1,'receipt_journal_inserted',1,'lifecycle_progress_inserted',1),
    'receipt_id',v_receipt_id,
    'diagnostic',jsonb_build_object(),
    'observed_episode_version','1',
    'decision_facts',jsonb_build_object('fiber_id',p_fiber_id,'episode_id',p_episode_id,'committed_view_digest',v_committed_view_digest,'post_lock_target_version',v_fiber.target_version::text)
  );
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4ep_begin_episode(text,text,integer) FROM PUBLIC;

CREATE FUNCTION w4spike.w4ep_change_target(
  p_fiber_id text,
  p_expected_target_version bigint,
  p_new_target_digest text,
  p_prewrite_delay_ms integer
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = w4spike, pg_catalog
AS $$
DECLARE
  v_authority_scope text;
  v_marker_held boolean;
  v_fiber RECORD;
  v_new_target_version bigint;
  v_progress_index bigint;
  v_receipt_id text;
  v_input_hash text;
  v_step_key text;
BEGIN
  IF p_fiber_id IS NULL OR btrim(p_fiber_id) = ''
     OR p_expected_target_version IS NULL OR p_expected_target_version < 0
     OR p_new_target_digest IS NULL OR btrim(p_new_target_digest) = ''
     OR p_prewrite_delay_ms IS NULL OR p_prewrite_delay_ms < 0 THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_INPUT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','invalid w4ep_change_target input')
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

  SELECT fiber_id, retired, target_digest, target_version INTO v_fiber
  FROM w4spike.fiber_registry
  WHERE fiber_id = p_fiber_id
  FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_INPUT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','fiber missing','fiber_id',p_fiber_id)
    );
  END IF;

  -- This comparison deliberately uses the row reread after authority+fiber
  -- locks, never a pre-lock caller snapshot.  The caller expectation is only
  -- a compare-and-set predicate.
  IF v_fiber.target_version <> p_expected_target_version THEN
    RETURN jsonb_build_object(
      'outcome','IDENTITY_CONFLICT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','stale expected target version','expected_target_version',p_expected_target_version::text,'post_lock_target_version',v_fiber.target_version::text),
      'observed_target_version',v_fiber.target_version::text,
      'decision_facts',jsonb_build_object('fiber_id',p_fiber_id,'post_lock_target_version',v_fiber.target_version::text,'post_lock_target_digest',v_fiber.target_digest,'stale_expected_version',true)
    );
  END IF;

  v_new_target_version := p_expected_target_version + 1;

  IF p_prewrite_delay_ms > 0 THEN
    PERFORM pg_sleep(p_prewrite_delay_ms / 1000.0);
  END IF;

  SELECT COALESCE(max(progress_index), 0) + 1 INTO v_progress_index
  FROM w4spike.lifecycle_progress
  WHERE fiber_id = p_fiber_id AND episode_id = 'w4-fiber-control';

  v_step_key := 'fiber:' || p_fiber_id || ':target:' || v_new_target_version::text;
  v_receipt_id := 'w4spike:change-target:' || p_fiber_id || ':' || v_new_target_version::text;
  v_input_hash := 'sha256:' || encode(sha256(convert_to(
    'w4ep_change_target|' || p_fiber_id || '|' || p_expected_target_version::text || '|' || p_new_target_digest,
    'UTF8'
  )), 'hex');

  PERFORM w4spike.w4write_fiber_target(p_fiber_id, p_new_target_digest, v_new_target_version);
  PERFORM w4spike.w4write_receipt_row(
    v_receipt_id, p_fiber_id, 'w4-fiber-control', v_step_key, v_input_hash, 'lifecycle',
    jsonb_build_object('operation','change_target','post_lock_target_version',v_fiber.target_version::text,'new_target_version',v_new_target_version::text)
  );
  PERFORM w4spike.w4write_progress_row(
    p_fiber_id, 'w4-fiber-control', v_progress_index, 'W4-TargetChange', 'LifecycleTx',
    v_step_key, 'advance', v_receipt_id,
    jsonb_build_object('operation','change_target','post_lock_target_version',v_fiber.target_version::text,'observed_target_version',v_new_target_version::text)
  );

  RETURN jsonb_build_object(
    'outcome','lifecycle_control_success',
    'operation','change_target',
    'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
    'write_summary',jsonb_build_object('fiber_registry_updated',1,'receipt_journal_inserted',1,'lifecycle_progress_inserted',1),
    'receipt_id',v_receipt_id,
    'diagnostic',jsonb_build_object(),
    'observed_target_version',v_new_target_version::text,
    'decision_facts',jsonb_build_object('fiber_id',p_fiber_id,'post_lock_target_version',v_fiber.target_version::text,'post_lock_target_digest',v_fiber.target_digest,'new_target_version',v_new_target_version::text,'stale_expected_version',false)
  );
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4ep_change_target(text,bigint,text,integer) FROM PUBLIC;

CREATE FUNCTION w4spike.w4ep_transition_unloading(
  p_fiber_id text,
  p_episode_id text,
  p_prewrite_delay_ms integer
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = w4spike, pg_catalog
AS $$
DECLARE
  v_authority_scope text;
  v_marker_held boolean;
  v_episode RECORD;
  v_new_episode_version bigint;
  v_progress_index bigint;
  v_receipt_id text;
  v_input_hash text;
  v_step_key text;
BEGIN
  IF p_fiber_id IS NULL OR btrim(p_fiber_id) = ''
     OR p_episode_id IS NULL OR btrim(p_episode_id) = ''
     OR p_prewrite_delay_ms IS NULL OR p_prewrite_delay_ms < 0 THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_INPUT',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object('reason','invalid w4ep_transition_unloading input')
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

  IF NOT FOUND
     OR v_episode.lifecycle_state <> 'Active'
     OR v_episode.inverse_intake_sealed
     OR v_episode.outcome IS NOT NULL THEN
    RETURN jsonb_build_object(
      'outcome','INVALID_STATE_TRANSITION',
      'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
      'write_summary',jsonb_build_object('zero_delta',true),
      'receipt_id',NULL,
      'diagnostic',jsonb_build_object(
        'reason','episode is not exactly Active/unsealed/open after the episode lock',
        'episode_found',FOUND,
        'locked_lifecycle_state',v_episode.lifecycle_state,
        'locked_inverse_intake_sealed',v_episode.inverse_intake_sealed,
        'locked_outcome_present',(v_episode.outcome IS NOT NULL)
      ),
      'observed_episode_version',v_episode.episode_version::text,
      'decision_facts',jsonb_build_object('fiber_id',p_fiber_id,'episode_id',p_episode_id,'required_source','Active/unsealed/outcome-null')
    );
  END IF;

  v_new_episode_version := v_episode.episode_version + 1;

  IF p_prewrite_delay_ms > 0 THEN
    PERFORM pg_sleep(p_prewrite_delay_ms / 1000.0);
  END IF;

  SELECT COALESCE(max(progress_index), 0) + 1 INTO v_progress_index
  FROM w4spike.lifecycle_progress
  WHERE fiber_id = p_fiber_id AND episode_id = p_episode_id;

  v_step_key := 'episode:' || p_fiber_id || ':' || p_episode_id || ':transition-unloading:' || v_new_episode_version::text;
  v_receipt_id := 'w4spike:transition-unloading:' || p_fiber_id || ':' || p_episode_id || ':' || v_new_episode_version::text;
  v_input_hash := 'sha256:' || encode(sha256(convert_to(
    'w4ep_transition_unloading|' || p_fiber_id || '|' || p_episode_id || '|' || v_episode.episode_version::text,
    'UTF8'
  )), 'hex');

  PERFORM w4spike.w4write_episode_state(p_fiber_id, p_episode_id, 'Unloading', v_new_episode_version);
  PERFORM w4spike.w4write_receipt_row(
    v_receipt_id, p_fiber_id, p_episode_id, v_step_key, v_input_hash, 'lifecycle',
    jsonb_build_object('operation','transition_unloading','source_episode_version',v_episode.episode_version::text,'new_episode_version',v_new_episode_version::text)
  );
  PERFORM w4spike.w4write_progress_row(
    p_fiber_id, p_episode_id, v_progress_index, 'W4-Transition-Unloading', 'LifecycleTx',
    v_step_key, 'advance', v_receipt_id,
    jsonb_build_object('operation','transition_unloading','source_episode_version',v_episode.episode_version::text,'observed_episode_version',v_new_episode_version::text)
  );

  RETURN jsonb_build_object(
    'outcome','lifecycle_control_success',
    'operation','transition_unloading',
    'role_evidence',jsonb_build_object('session_user',session_user,'current_user',current_user,'transaction_isolation',current_setting('transaction_isolation')),
    'write_summary',jsonb_build_object('episode_updated',1,'receipt_journal_inserted',1,'lifecycle_progress_inserted',1),
    'receipt_id',v_receipt_id,
    'diagnostic',jsonb_build_object(),
    'observed_episode_version',v_new_episode_version::text,
    'decision_facts',jsonb_build_object('fiber_id',p_fiber_id,'episode_id',p_episode_id,'post_lock_lifecycle_state','Active','post_lock_episode_version',v_episode.episode_version::text,'new_episode_version',v_new_episode_version::text,'row_count','1')
  );
END;
$$;
REVOKE ALL ON FUNCTION w4spike.w4ep_transition_unloading(text,text,integer) FROM PUBLIC;

RESET ROLE;
