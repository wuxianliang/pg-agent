-- v29-migration-step: 0010_exec_obligation_contract_v2 (adaptations)
-- Contract-v2 replacements for the eighteen same-signature entrypoints.  The
-- step-0008 implementation function remains present for lineage, but no v3
-- entrypoint calls it.

-- Contract-v2 classification is fact-producing rather than a visibility_unknown
-- self-loop.  Step 0008 had no reconcile_orphan production rows and only a
-- classify_visibility self-loop; the successor closes those dead ends and keeps
-- every fact-producing transfer explicit in the same closed matrix.  Nine dead
-- or lifecycle-bypass legacy edges are replaced in-place so the closed matrix
-- retains its frozen cardinality while following the authoritative lifecycle:
-- classification self-loops/backward movement, direct compensation after a
-- not-sent attempt, compensation guessing from visibility_unknown, bypasses of
-- boundary/executing/evidence_ready, and the terminal resolve self-loop.
DELETE FROM v29_exec.obligation_transitions
 WHERE (from_state, to_state, method) IN (
   ('settled', 'visibility_unknown', 'classify_visibility'),
   ('visibility_unknown', 'visibility_unknown', 'classify_visibility'),
   ('visibility_unknown', 'compensating', 'start_compensation'),
   ('compensation_not_sent', 'compensation_not_sent', 'mark_compensation_not_sent'),
   ('compensation_not_sent', 'resolved', 'mark_compensated'),
   ('planned', 'executing', 'mark_executing'),
   ('boundary_committed', 'evidence_ready', 'mark_evidence_ready'),
   ('executing', 'settled', 'mark_settled'),
   ('resolved', 'resolved', 'resolve')
 );

INSERT INTO v29_exec.obligation_transitions (from_state, to_state, method) VALUES
  ('visibility_unknown', 'boundary_committed', 'classify_visibility'),
  ('visibility_unknown', 'resolved_not_sent', 'classify_visibility'),
  ('visibility_unknown', 'unknown', 'classify_visibility'),
  ('planned', 'boundary_committed', 'reconcile_orphan'),
  ('planned', 'resolved_not_sent', 'reconcile_orphan'),
  ('planned', 'unknown', 'reconcile_orphan'),
  ('visibility_unknown', 'boundary_committed', 'reconcile_orphan'),
  ('visibility_unknown', 'resolved_not_sent', 'reconcile_orphan'),
  ('visibility_unknown', 'unknown', 'reconcile_orphan')
ON CONFLICT DO NOTHING;

CREATE FUNCTION v29_exec.apply_obligation_v2(p_method text, p_request bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $$
DECLARE
  request jsonb;
  payload jsonb;
  v_principal text;
  v_request_key text;
  digest text;
  strict_error text;
  stored record;
  obligation record;
  target_state text;
  expected_version bigint;
  v_obligation_id uuid;
  result_obligation jsonb;
  receipt jsonb;
  committed_response bytea;
  replay_response bytea;
  next_generation bigint;
  comp_execution text;
  comp_attempt integer;
  policy_row record;
  approval_row record;
  v_approval_ref text;
  approval_invalid_detail text;
  boundary_ref text;
  approval_error jsonb;
  open_attempt record;
  open_attempt_count integer;
  terminal_attempt_state text;
  execution_row record;
  execution_found boolean;
  execution_count integer;
  execution_attempt integer;
  boundary_count integer;
  visible_not_sent_count integer;
  visible_other_count integer;
  unreadable_evidence_count integer;
  restore_epoch_count integer;
  discontinuous_owner_count integer;
  absent_record_refusal text;
  classified_state text;
BEGIN
  IF p_method NOT IN ('create', 'mark_boundary_committed', 'mark_executing', 'mark_evidence_ready',
                      'mark_settled', 'mark_visibility_unknown', 'mark_unknown', 'start_compensation',
                      'mark_compensated', 'mark_compensation_failed', 'mark_compensation_not_sent',
                      'mark_not_sent', 'resolve', 'classify_visibility', 'reconcile_orphan', 'get') THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'unknown method');
  END IF;

  strict_error := v29_exec.strict_canonical_error(p_request);
  IF strict_error IS NOT NULL THEN
    RETURN v29_exec.refusal_v2('invalid_args', strict_error);
  END IF;
  BEGIN
    request := convert_from(p_request, 'UTF8')::jsonb;
  EXCEPTION WHEN others THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'malformed_json');
  END;

  IF jsonb_typeof(request) <> 'object'
     OR request->>'schema' IS DISTINCT FROM 'v29-exec-seam/v1'
     OR coalesce((request->>'v')::int, 0) <> 1
     OR request->>'method' IS DISTINCT FROM p_method
     OR jsonb_typeof(request->'payload') <> 'object' THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'envelope rejected');
  END IF;

  -- The declared principal is advisory; replay attribution binds session_user.
  v_principal := session_user;
  v_request_key := request->>'request_key';
  payload := request->'payload';
  IF v_request_key IS NULL OR v_request_key !~ '[^[:space:]]' THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'request_key required');
  END IF;
  digest := v29_exec.payload_digest_v2(payload);

  -- obligation_get is a read-only authoritative reread.  It does not occupy the
  -- request-key receipt identity and never writes obligation_receipts_v2; the
  -- same request_key therefore remains available to a later writing method.
  IF p_method = 'get' THEN
    BEGIN
      v_obligation_id := (payload->>'obligation_id')::uuid;
    EXCEPTION WHEN others THEN
      RETURN v29_exec.refusal_v2('invalid_args', 'obligation_id required');
    END;
    SELECT * INTO obligation FROM v29_exec.external_obligations WHERE obligation_id = v_obligation_id;
    IF NOT FOUND THEN
      RETURN v29_exec.refusal_v2('not_found_or_denied', 'obligation not found');
    END IF;
    result_obligation := jsonb_build_object(
      'attribution_state', obligation.attribution_state,
      'external_execution_id', obligation.external_execution_id,
      'generation', obligation.generation,
      'obligation_id', obligation.obligation_id,
      'state', obligation.state);
    RETURN v29_exec.response_v2('committed', result_obligation, NULL, NULL);
  END IF;

  -- Replay identity is (session_user, request_key, method, strict payload digest).
  -- The lookup happens before every domain write.  A mismatch is a comparison
  -- outcome, not a stored receipt disposition.
  PERFORM pg_advisory_xact_lock(hashtextextended(v_principal || chr(31) || v_request_key, 829051002));
  SELECT * INTO stored FROM v29_exec.obligation_receipts_v2 AS receipt_row
   WHERE receipt_row.principal = v_principal AND receipt_row.request_key = v_request_key
   FOR UPDATE;
  IF FOUND THEN
    IF stored.payload_digest <> digest OR stored.method <> p_method THEN
      RETURN v29_exec.response_v2('conflict', NULL, NULL,
        v29_exec.error_v2('request_conflict', 'request_key reused with a different method or payload'));
    END IF;
    RETURN stored.replay_response;
  END IF;

  IF p_method = 'create' THEN
    BEGIN
      v_obligation_id := coalesce((payload->>'obligation_id')::uuid, gen_random_uuid());
      INSERT INTO v29_exec.external_obligations (
        obligation_id, external_execution_id, origin_execution_id, effect_id, run_id,
        episode_id, fiber_id, attribution_state, state, generation,
        compensation_policy_id, compensation_parameters)
      VALUES (
        v_obligation_id, payload->>'external_execution_id', payload->>'origin_execution_id',
        (payload->>'effect_id')::uuid, (payload->>'run_id')::uuid, (payload->>'episode_id')::uuid,
        (payload->>'fiber_id')::uuid, 'unattributed', 'planned', 1,
        payload->>'compensation_policy_id', coalesce(payload->'compensation_parameters', '{}'::jsonb));
    EXCEPTION WHEN others THEN
      RETURN v29_exec.refusal_v2('invalid_args', 'create payload rejected');
    END;
    next_generation := 1;
    result_obligation := jsonb_build_object(
      'generation', next_generation,
      'obligation_id', v_obligation_id,
      'state', 'planned');
  ELSE
    BEGIN
      v_obligation_id := (payload->>'obligation_id')::uuid;
    EXCEPTION WHEN others THEN
      RETURN v29_exec.refusal_v2('invalid_args', 'obligation_id required');
    END;
    expected_version := NULL;
    IF payload ? 'expected_version' THEN
      BEGIN
        expected_version := (payload->>'expected_version')::bigint;
      EXCEPTION WHEN others THEN
        RETURN v29_exec.refusal_v2('invalid_args', 'expected_version must be an integer');
      END;
    END IF;

    SELECT * INTO obligation FROM v29_exec.external_obligations
     WHERE obligation_id = v_obligation_id FOR UPDATE;
    IF NOT FOUND THEN
      RETURN v29_exec.refusal_v2('not_found_or_denied', 'obligation not found');
    END IF;
    IF expected_version IS NOT NULL AND expected_version <> obligation.generation THEN
      RETURN v29_exec.response_v2('stale', jsonb_build_object(
          'generation', obligation.generation,
          'obligation_id', obligation.obligation_id,
          'state', obligation.state), NULL,
        v29_exec.error_v2('stale_generation',
          'expected_version does not match the durable generation', true));
    END IF;

    -- Authoritative same-transaction reread of the original execution facts.
    -- attempt is optional because the common production chain has exactly one
    -- physical attempt; when several rows exist, omitting it is ambiguity and
    -- must never be guessed away.
    execution_found := false;
    execution_count := 0;
    execution_attempt := NULL;
    boundary_count := 0;
    visible_not_sent_count := 0;
    visible_other_count := 0;
    unreadable_evidence_count := 0;
    restore_epoch_count := 0;
    discontinuous_owner_count := 0;
    absent_record_refusal := NULL;
    classified_state := 'unknown';
    IF p_method IN ('mark_not_sent', 'classify_visibility', 'reconcile_orphan') THEN
      IF payload ? 'attempt' THEN
        BEGIN
          execution_attempt := (payload->>'attempt')::integer;
        EXCEPTION WHEN others THEN
          RETURN v29_exec.refusal_v2('invalid_args', 'attempt must be a positive integer');
        END;
        IF execution_attempt IS NULL OR execution_attempt < 1 THEN
          RETURN v29_exec.refusal_v2('invalid_args', 'attempt must be a positive integer');
        END IF;
      END IF;

      SELECT count(*) INTO execution_count
        FROM v29_exec.execution_records
       WHERE execution_id = obligation.external_execution_id;
      IF execution_attempt IS NOT NULL THEN
        SELECT * INTO execution_row
          FROM v29_exec.execution_records
         WHERE execution_id = obligation.external_execution_id
           AND attempt = execution_attempt
         FOR UPDATE;
        IF FOUND THEN
          execution_found := true;
        END IF;
      ELSIF execution_count = 1 THEN
        SELECT * INTO execution_row
          FROM v29_exec.execution_records
         WHERE execution_id = obligation.external_execution_id
         FOR UPDATE;
        IF FOUND THEN
          execution_found := true;
          execution_attempt := execution_row.attempt;
        END IF;
      END IF;

      -- Absence is a negative fact only inside the same-generation authority
      -- boundary.  Any recorded restore epoch is treated conservatively as
      -- ambiguity.  Owner incarnation chains must also be contiguous per owner;
      -- a gap means the current database cannot prove that the absence belongs
      -- to the same owner epoch rather than to a lost/restored ledger segment.
      IF NOT execution_found AND execution_count = 0 THEN
        SELECT count(*) INTO boundary_count
          FROM v29_exec.dispatch_boundaries
         WHERE execution_id = obligation.external_execution_id;
        SELECT count(*) INTO restore_epoch_count
          FROM v29_exec.restore_epochs;
        WITH owner_chain_stats AS (
          SELECT owner_id,
                 min(owner_generation) AS min_generation,
                 max(owner_generation) AS max_generation,
                 count(*) AS row_count,
                 count(DISTINCT owner_generation) AS generation_count
            FROM v29_exec.owner_incarnations
           GROUP BY owner_id
        )
        SELECT count(*) FILTER (
                 WHERE min_generation <> 1
                    OR max_generation <> row_count
                    OR generation_count <> row_count)
          INTO discontinuous_owner_count
          FROM owner_chain_stats;
        IF boundary_count <> 0 THEN
          absent_record_refusal := 'not-sent boundary already exists';
        ELSIF restore_epoch_count <> 0 OR discontinuous_owner_count <> 0 THEN
          absent_record_refusal := 'restore or owner-generation ambiguity prevents absent-record not-sent classification';
        END IF;
      END IF;

      IF execution_found THEN
        SELECT count(*) INTO boundary_count
          FROM v29_exec.dispatch_boundaries
         WHERE execution_id = obligation.external_execution_id
           AND attempt = execution_row.attempt;
        SELECT count(*) FILTER (
                 WHERE observation = 'known_not_sent'
                   AND visibility = 'visible'
                   AND boundary_id IS NULL),
               count(*) FILTER (
                 WHERE visibility = 'visible'
                   AND NOT (observation = 'known_not_sent' AND boundary_id IS NULL)),
               count(*) FILTER (WHERE visibility <> 'visible')
          INTO visible_not_sent_count, visible_other_count, unreadable_evidence_count
          FROM v29_exec.evidence_index
         WHERE execution_id = obligation.external_execution_id
           AND attempt = execution_row.attempt;

        IF boundary_count > 0 THEN
          classified_state := 'boundary_committed';
        ELSIF (execution_row.core_state = 'CLAIMED'
               OR (execution_row.core_state = 'SETTLED' AND execution_row.outcome = 'known_not_sent'))
              AND visible_not_sent_count > 0
              AND visible_other_count = 0
              AND unreadable_evidence_count = 0 THEN
          classified_state := 'resolved_not_sent';
        ELSE
          classified_state := 'unknown';
        END IF;
      ELSIF execution_count = 0
            AND absent_record_refusal IS NULL
            AND p_method = 'reconcile_orphan'
            AND obligation.state = 'planned' THEN
        -- This is the linearized negative fact: because the obligation row is
        -- already locked for update and first claim takes the same row before
        -- inserting its execution record, exactly one of planned ->
        -- resolved_not_sent or first claim can win this generation.
        classified_state := 'resolved_not_sent';
      END IF;
    END IF;

    target_state := CASE p_method
      WHEN 'mark_boundary_committed' THEN 'boundary_committed'
      WHEN 'mark_executing' THEN 'executing'
      WHEN 'mark_evidence_ready' THEN 'evidence_ready'
      WHEN 'mark_settled' THEN 'settled'
      WHEN 'mark_visibility_unknown' THEN 'visibility_unknown'
      WHEN 'mark_unknown' THEN 'unknown'
      WHEN 'start_compensation' THEN 'compensating'
      WHEN 'mark_compensated' THEN 'resolved'
      WHEN 'mark_compensation_failed' THEN 'unknown'
      WHEN 'mark_compensation_not_sent' THEN 'compensation_not_sent'
      WHEN 'mark_not_sent' THEN 'resolved_not_sent'
      WHEN 'resolve' THEN 'resolved'
      WHEN 'classify_visibility' THEN classified_state
      WHEN 'reconcile_orphan' THEN classified_state
      ELSE NULL END;

    IF target_state IS NULL THEN
      RETURN v29_exec.refusal_v2('invalid_args', 'unmapped method');
    END IF;

    IF NOT v29_exec.transition_allowed(obligation.state, target_state, p_method) THEN
      RETURN v29_exec.response_v2('stale', jsonb_build_object(
          'generation', obligation.generation,
          'obligation_id', obligation.obligation_id,
          'state', obligation.state), NULL,
        v29_exec.error_v2('invalid_state', 'transition is not in the closed matrix'));
    END IF;

    IF p_method = 'mark_not_sent' THEN
      -- The not-sent label is fact-bound.  When an execution row exists the
      -- visible pre-dispatch evidence rule below is mandatory and the absence
      -- branch must not weaken it.  Only exact absence (zero execution rows,
      -- zero boundaries, no restore/owner-generation ambiguity) may use the
      -- planned-state negative fact; that fact is linearized by the same
      -- obligation row lock/generation CAS used by first claim.
      IF execution_found THEN
        IF NOT (execution_row.core_state = 'CLAIMED'
                OR (execution_row.core_state = 'SETTLED' AND execution_row.outcome = 'known_not_sent')) THEN
          RETURN v29_exec.refusal_v2('invalid_state', 'execution is not claimed or settled known_not_sent');
        END IF;
        IF boundary_count <> 0 THEN
          RETURN v29_exec.refusal_v2('invalid_state', 'not-sent boundary already exists');
        END IF;
        IF visible_not_sent_count = 0 THEN
          RETURN v29_exec.refusal_v2('invalid_state', 'visible pre-dispatch known_not_sent evidence is missing');
        END IF;
        IF visible_other_count <> 0 OR unreadable_evidence_count <> 0 THEN
          RETURN v29_exec.refusal_v2('invalid_state', 'not-sent evidence is ambiguous');
        END IF;
      ELSIF execution_count <> 0 THEN
        RETURN v29_exec.refusal_v2('invalid_state', 'not-sent execution is missing or ambiguous');
      ELSE
        IF obligation.state <> 'planned' THEN
          RETURN v29_exec.refusal_v2('invalid_state', 'absent-record not-sent requires a planned obligation');
        END IF;
        IF NOT (payload ? 'expected_version') OR expected_version IS NULL THEN
          RETURN v29_exec.refusal_v2('invalid_args', 'expected_version is required for absent-record not-sent');
        END IF;
        IF absent_record_refusal IS NOT NULL THEN
          RETURN v29_exec.refusal_v2('invalid_state', absent_record_refusal);
        END IF;
      END IF;
    END IF;

    IF p_method = 'reconcile_orphan'
       AND NOT execution_found
       AND execution_count = 0
       AND obligation.state = 'planned' THEN
      IF NOT (payload ? 'expected_version') OR expected_version IS NULL THEN
        RETURN v29_exec.refusal_v2('invalid_args', 'expected_version is required for absent-record not-sent');
      END IF;
      IF absent_record_refusal IS NOT NULL THEN
        RETURN v29_exec.refusal_v2('invalid_state', absent_record_refusal);
      END IF;
    END IF;

    IF p_method IN ('mark_compensated', 'mark_compensation_failed', 'mark_compensation_not_sent') THEN
      terminal_attempt_state := CASE p_method
        WHEN 'mark_compensated' THEN 'compensated'
        WHEN 'mark_compensation_failed' THEN 'compensation_failed'
        ELSE 'compensation_not_sent' END;
      SELECT count(*) INTO open_attempt_count
        FROM v29_exec.compensation_attempts
       WHERE obligation_id = obligation.obligation_id
         AND settled_at IS NULL;
      IF open_attempt_count <> 1 THEN
        RETURN v29_exec.response_v2('stale', jsonb_build_object(
            'generation', obligation.generation,
            'obligation_id', obligation.obligation_id,
            'state', obligation.state), NULL,
          v29_exec.error_v2('invalid_state', 'compensation open attempt is not unique'));
      END IF;
      SELECT * INTO open_attempt
        FROM v29_exec.compensation_attempts
       WHERE obligation_id = obligation.obligation_id
         AND settled_at IS NULL
       FOR UPDATE;
      UPDATE v29_exec.compensation_attempts
         SET state = terminal_attempt_state,
             settled_at = now()
       WHERE compensation_execution_id = open_attempt.compensation_execution_id
         AND attempt = open_attempt.attempt
         AND settled_at IS NULL;
      IF NOT FOUND THEN
        RETURN v29_exec.response_v2('stale', jsonb_build_object(
            'generation', obligation.generation,
            'obligation_id', obligation.obligation_id,
            'state', obligation.state), NULL,
          v29_exec.error_v2('invalid_state', 'compensation open attempt changed during settlement'));
      END IF;
    END IF;

    IF p_method = 'mark_boundary_committed' THEN
      SELECT * INTO policy_row FROM v29_cordis.compensation_policies
       WHERE compensation_policy_id = obligation.compensation_policy_id;
      IF NOT FOUND THEN
        RETURN v29_exec.refusal_v2('policy_mismatch', 'compensation policy not found');
      END IF;
      v_approval_ref := payload->>'approval_ref';
      IF policy_row.approval_required OR payload ? 'approval_ref' THEN
        boundary_ref := payload->>'boundary_ref';
        IF boundary_ref IS NOT NULL AND boundary_ref !~ '[^[:space:]]' THEN
          RETURN v29_exec.refusal_v2('invalid_args', 'boundary_ref must be nonempty');
        END IF;
        boundary_ref := coalesce(boundary_ref, v_request_key);
        approval_invalid_detail := NULL;
        IF v_approval_ref IS NULL OR v_approval_ref !~ '^v29-approval:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' THEN
          approval_invalid_detail := 'approval_missing';
        ELSE
          SELECT * INTO approval_row FROM v29_cordis.operator_approvals
           WHERE operator_approvals.approval_ref = v_approval_ref
           FOR UPDATE;
          IF NOT FOUND THEN
            approval_invalid_detail := 'approval_missing';
          ELSIF approval_row.obligation_id <> obligation.obligation_id
             OR approval_row.run_id <> obligation.run_id
             OR approval_row.compensation_policy_id <> obligation.compensation_policy_id THEN
            approval_invalid_detail := 'approval_wrong_binding';
          ELSIF approval_row.consumed_boundary_ref IS NOT NULL THEN
            approval_invalid_detail := 'approval_already_consumed';
          ELSIF approval_row.revoked_at IS NOT NULL THEN
            approval_invalid_detail := 'approval_revoked';
          ELSIF clock_timestamp() >= approval_row.created_at + (approval_row.expiry_ms::double precision / 1000.0) * interval '1 second' THEN
            approval_invalid_detail := 'approval_expired';
          END IF;
        END IF;
        IF approval_invalid_detail IS NOT NULL THEN
          RETURN v29_exec.refusal_v2('approval_invalid', approval_invalid_detail);
        END IF;
        UPDATE v29_cordis.operator_approvals
           SET consumed_boundary_ref = boundary_ref
         WHERE operator_approvals.approval_ref = v_approval_ref;
      END IF;
    END IF;

    IF p_method = 'start_compensation' THEN
      IF NOT v29_exec.compensation_budget_ok(obligation.obligation_id) THEN
        RETURN v29_exec.refusal_v2('policy_mismatch', 'compensation budget exhausted');
      END IF;
      SELECT * INTO policy_row FROM v29_cordis.compensation_policies
       WHERE compensation_policy_id = obligation.compensation_policy_id;
      IF NOT FOUND THEN
        RETURN v29_exec.refusal_v2('policy_mismatch', 'compensation policy not found');
      END IF;
      IF payload ? 'compensation_policy_id'
         AND payload->>'compensation_policy_id' IS DISTINCT FROM obligation.compensation_policy_id THEN
        RETURN v29_exec.refusal_v2('policy_mismatch', 'payload policy does not match the frozen obligation policy');
      END IF;

      approval_invalid_detail := NULL;
      IF policy_row.approval_required THEN
        v_approval_ref := payload->>'approval_ref';
        IF v_approval_ref IS NULL OR v_approval_ref !~ '^v29-approval:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' THEN
          approval_invalid_detail := 'approval_missing';
        ELSE
          SELECT * INTO approval_row FROM v29_cordis.operator_approvals
           WHERE operator_approvals.approval_ref = v_approval_ref
           FOR UPDATE;
          IF NOT FOUND THEN
            approval_invalid_detail := 'approval_missing';
          ELSIF approval_row.obligation_id <> obligation.obligation_id
             OR approval_row.run_id <> obligation.run_id
             OR approval_row.compensation_policy_id <> obligation.compensation_policy_id THEN
            approval_invalid_detail := 'approval_wrong_binding';
          ELSIF approval_row.consumed_boundary_ref IS NOT NULL THEN
            approval_invalid_detail := 'approval_already_consumed';
          ELSIF approval_row.revoked_at IS NOT NULL THEN
            approval_invalid_detail := 'approval_revoked';
          ELSIF clock_timestamp() >= approval_row.created_at + (approval_row.expiry_ms::double precision / 1000.0) * interval '1 second' THEN
            approval_invalid_detail := 'approval_expired';
          END IF;
        END IF;
      END IF;

      comp_execution := coalesce(payload->>'compensation_execution_id', obligation.external_execution_id || '/comp');
      IF comp_execution IS NULL OR comp_execution !~ '[^[:space:]]' THEN
        RETURN v29_exec.refusal_v2('invalid_args', 'compensation_execution_id must be nonempty');
      END IF;
      IF comp_execution = obligation.external_execution_id THEN
        RETURN v29_exec.refusal_v2('invalid_args', 'compensation_execution_id reuses the original execution identity');
      END IF;
      IF EXISTS (SELECT 1 FROM v29_exec.execution_records
                  WHERE execution_id = comp_execution) THEN
        RETURN v29_exec.refusal_v2('invalid_args', 'compensation_execution_id already exists in execution_records');
      END IF;
      comp_attempt := coalesce((SELECT max(attempt) + 1 FROM v29_exec.compensation_attempts
                                 WHERE obligation_id = v_obligation_id), 1);

      IF approval_invalid_detail IS NOT NULL THEN
        -- Approval admission failure is itself a durable compensation admission:
        -- the failed attempt, budget consumption and committed negative receipt
        -- are one atomic database outcome.  The original obligation generation,
        -- state and debt are deliberately left untouched.
        result_obligation := jsonb_build_object(
          'generation', obligation.generation,
          'obligation_id', obligation.obligation_id,
          'state', obligation.state);
        approval_error := v29_exec.error_v2('approval_invalid', approval_invalid_detail);
        receipt := jsonb_build_object(
          'approval_ref', v_approval_ref,
          'detail', approval_invalid_detail,
          'disposition', 'committed',
          'error', approval_error,
          'generation', obligation.generation,
          'method', p_method,
          'obligation_id', obligation.obligation_id,
          'payload_digest', digest,
          'principal', v_principal,
          'request_key', v_request_key);
        INSERT INTO v29_exec.compensation_attempts (
          compensation_execution_id, obligation_id, attempt, state, admission_receipt_ref,
          admission_principal, admission_request_key, admission_payload_digest,
          admission_receipt, failure_error_code, settled_at)
        VALUES (comp_execution, obligation.obligation_id, comp_attempt,
                'compensation_not_sent', v_request_key, v_principal, v_request_key, digest,
                receipt, 'approval_invalid', now());
        committed_response := v29_exec.response_v2('committed', result_obligation, receipt, approval_error);
        replay_response := v29_exec.response_v2('replay', result_obligation, receipt, approval_error);
        INSERT INTO v29_exec.obligation_receipts_v2 (
          principal, request_key, method, payload_digest, obligation_id, generation,
          receipt, replay_response)
        VALUES (v_principal, v_request_key, p_method, digest, obligation.obligation_id, obligation.generation,
                receipt, replay_response);
        RETURN committed_response;
      END IF;

      INSERT INTO v29_exec.compensation_attempts (
        compensation_execution_id, obligation_id, attempt, state, admission_principal,
        admission_request_key, admission_payload_digest)
      VALUES (comp_execution, obligation.obligation_id, comp_attempt,
              'admitted', v_principal, v_request_key, digest);
    END IF;

    next_generation := obligation.generation + 1;
    UPDATE v29_exec.external_obligations
       SET state = target_state,
           generation = next_generation,
           updated_at = now(),
           resolved_at = CASE WHEN target_state IN ('resolved', 'resolved_not_sent') THEN now()
                              ELSE resolved_at END
     WHERE obligation_id = v_obligation_id;

    result_obligation := jsonb_build_object(
      'generation', next_generation,
      'obligation_id', obligation.obligation_id,
      'state', target_state);
  END IF;

  receipt := jsonb_build_object(
    'disposition', 'committed',
    'generation', next_generation,
    'method', p_method,
    'obligation_id', v_obligation_id,
    'payload_digest', digest,
    'principal', v_principal,
    'request_key', v_request_key);
  committed_response := v29_exec.response_v2('committed', result_obligation, receipt, NULL);
  replay_response := v29_exec.response_v2('replay', result_obligation, receipt, NULL);
  INSERT INTO v29_exec.obligation_receipts_v2 (
    principal, request_key, method, payload_digest, obligation_id, generation,
    receipt, replay_response)
  VALUES (v_principal, v_request_key, p_method, digest, v_obligation_id, next_generation,
          receipt, replay_response);
  RETURN committed_response;
END $$;

ALTER FUNCTION v29_exec.apply_obligation_v2(text, bytea) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.apply_obligation_v2(text, bytea) FROM PUBLIC;

-- The sixteen service entrypoints keep the frozen bytea signature, owner,
-- search_path and grants while delegating to the contract-v2 implementation.
DO $$
DECLARE method text;
BEGIN
  FOREACH method IN ARRAY ARRAY[
    'create', 'mark_boundary_committed', 'mark_executing', 'mark_evidence_ready',
    'mark_settled', 'mark_visibility_unknown', 'mark_unknown', 'start_compensation',
    'mark_compensated', 'mark_compensation_failed', 'mark_compensation_not_sent',
    'mark_not_sent', 'resolve', 'classify_visibility', 'reconcile_orphan', 'get'
  ] LOOP
    EXECUTE format($f$
      CREATE OR REPLACE FUNCTION v29_exec.obligation_%1$s(request_canonical bytea)
      RETURNS bytea
      LANGUAGE sql
      SECURITY DEFINER
      SET search_path = v29_exec, v29_cordis, pg_catalog
      AS $body$ SELECT v29_exec.apply_obligation_v2('%1$s', request_canonical) $body$;
    $f$, method);
    EXECUTE format('ALTER FUNCTION v29_exec.%I(bytea) OWNER TO v29_exec_owner', 'obligation_' || method);
    EXECUTE format('REVOKE ALL ON FUNCTION v29_exec.%I(bytea) FROM PUBLIC', 'obligation_' || method);
    EXECUTE format('GRANT EXECUTE ON FUNCTION v29_exec.%I(bytea) TO v29_obligation_service', 'obligation_' || method);
  END LOOP;
END $$;

CREATE OR REPLACE FUNCTION v29_exec.operator_obligation_reconcile(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $$
DECLARE
  request jsonb;
  payload jsonb;
  obligation record;
  stored record;
  strict_error text;
  v_method text;
  v_key text;
  digest text;
  result_obligation jsonb;
  receipt jsonb;
  committed_response bytea;
  replay_response bytea;
BEGIN
  IF NOT pg_has_role(session_user, 'v29_operator', 'USAGE') THEN
    RETURN v29_exec.refusal_v2('permission_denied', 'operator role required');
  END IF;
  strict_error := v29_exec.strict_canonical_error(request_canonical);
  IF strict_error IS NOT NULL THEN
    RETURN v29_exec.refusal_v2('invalid_args', strict_error);
  END IF;
  BEGIN
    request := convert_from(request_canonical, 'UTF8')::jsonb;
    payload := request->'payload';
  EXCEPTION WHEN others THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'request rejected');
  END;
  v_method := request->>'method';
  IF request->>'schema' IS DISTINCT FROM 'v29-exec-seam/v1'
     OR coalesce((request->>'v')::int, 0) <> 1
     OR v_method NOT IN ('operator_reconcile', 'operator_obligation_reconcile')
     OR jsonb_typeof(payload) <> 'object'
     OR payload->>'evidence_ref' IS NULL THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'operator evidence_ref required');
  END IF;
  v_key := request->>'request_key';
  IF v_key IS NULL OR v_key !~ '[^[:space:]]' THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'request_key required');
  END IF;
  digest := v29_exec.payload_digest_v2(payload);
  PERFORM pg_advisory_xact_lock(hashtextextended(session_user || chr(31) || v_key, 829051002));
  SELECT * INTO stored FROM v29_exec.obligation_receipts_v2
   WHERE principal = session_user AND request_key = v_key FOR UPDATE;
  IF FOUND THEN
    IF stored.method <> v_method OR stored.payload_digest <> digest THEN
      RETURN v29_exec.response_v2('conflict', NULL, NULL,
        v29_exec.error_v2('request_conflict', 'request_key reused with a different method or payload'));
    END IF;
    RETURN stored.replay_response;
  END IF;
  BEGIN
    SELECT * INTO obligation FROM v29_exec.external_obligations
     WHERE obligation_id = (payload->>'obligation_id')::uuid FOR UPDATE;
  EXCEPTION WHEN others THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'obligation_id required');
  END;
  IF NOT FOUND THEN
    RETURN v29_exec.refusal_v2('not_found_or_denied', 'obligation not found');
  END IF;
  result_obligation := jsonb_build_object(
    'evidence_ref', payload->>'evidence_ref',
    'generation', obligation.generation,
    'obligation_id', obligation.obligation_id,
    'state', obligation.state);
  receipt := jsonb_build_object(
    'disposition', 'committed',
    'generation', obligation.generation,
    'method', v_method,
    'obligation_id', obligation.obligation_id,
    'payload_digest', digest,
    'principal', session_user,
    'request_key', v_key);
  committed_response := v29_exec.response_v2('committed', result_obligation, receipt, NULL);
  replay_response := v29_exec.response_v2('replay', result_obligation, receipt, NULL);
  INSERT INTO v29_exec.obligation_receipts_v2 (
    principal, request_key, method, payload_digest, obligation_id, generation,
    receipt, replay_response)
  VALUES (session_user, v_key, v_method, digest, obligation.obligation_id, obligation.generation,
          receipt, replay_response);
  RETURN committed_response;
END $$;

ALTER FUNCTION v29_exec.operator_obligation_reconcile(bytea) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.operator_obligation_reconcile(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.operator_obligation_reconcile(bytea) TO v29_operator;

CREATE OR REPLACE FUNCTION v29_exec.restore_epoch_record_check(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $$
DECLARE
  request jsonb;
  payload jsonb;
  stored record;
  strict_error text;
  v_method text;
  v_key text;
  digest text;
  check_name text;
  result_obligation jsonb;
  receipt jsonb;
  committed_response bytea;
  replay_response bytea;
BEGIN
  strict_error := v29_exec.strict_canonical_error(request_canonical);
  IF strict_error IS NOT NULL THEN
    RETURN v29_exec.refusal_v2('invalid_args', strict_error);
  END IF;
  BEGIN
    request := convert_from(request_canonical, 'UTF8')::jsonb;
    payload := request->'payload';
    check_name := payload->>'check_name';
  EXCEPTION WHEN others THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'request rejected');
  END;
  v_method := request->>'method';
  IF request->>'schema' IS DISTINCT FROM 'v29-exec-seam/v1'
     OR coalesce((request->>'v')::int, 0) <> 1
     OR v_method NOT IN ('restore', 'restore_epoch_record_check')
     OR jsonb_typeof(payload) <> 'object' THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'envelope rejected');
  END IF;
  IF check_name IS NULL OR check_name NOT IN (
       'ledger_readable', 'approvals_readable', 'obligations_consistent',
       'debts_consistent', 'fences_advanced', 'dispatch_closed') THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'unknown restore check');
  END IF;
  v_key := request->>'request_key';
  IF v_key IS NULL OR v_key !~ '[^[:space:]]' THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'request_key required');
  END IF;
  digest := v29_exec.payload_digest_v2(payload);
  PERFORM pg_advisory_xact_lock(hashtextextended(session_user || chr(31) || v_key, 829051002));
  SELECT * INTO stored FROM v29_exec.obligation_receipts_v2
   WHERE principal = session_user AND request_key = v_key FOR UPDATE;
  IF FOUND THEN
    IF stored.method <> v_method OR stored.payload_digest <> digest THEN
      RETURN v29_exec.response_v2('conflict', NULL, NULL,
        v29_exec.error_v2('request_conflict', 'request_key reused with a different method or payload'));
    END IF;
    RETURN stored.replay_response;
  END IF;
  result_obligation := jsonb_build_object('check_name', check_name, 'recorded', true);
  receipt := jsonb_build_object(
    'disposition', 'committed',
    'method', v_method,
    'payload_digest', digest,
    'principal', session_user,
    'request_key', v_key);
  committed_response := v29_exec.response_v2('committed', result_obligation, receipt, NULL);
  replay_response := v29_exec.response_v2('replay', result_obligation, receipt, NULL);
  INSERT INTO v29_exec.obligation_receipts_v2 (
    principal, request_key, method, payload_digest, obligation_id, generation,
    receipt, replay_response)
  VALUES (session_user, v_key, v_method, digest, NULL, NULL, receipt, replay_response);
  RETURN committed_response;
END $$;

ALTER FUNCTION v29_exec.restore_epoch_record_check(bytea) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.restore_epoch_record_check(bytea) FROM PUBLIC;


-- OA-EXPIRY-002 additive action-edge approval checkpoint.  The function is
-- internal to the exec owner transport rather than a contract-v2 service
-- entrypoint.  It takes one strict canonical bytea request, locks exactly the
-- named approval row, and returns a bytea fact object; it never consumes,
-- revokes, or otherwise writes the approval.
DO $checkpoint_helper$
BEGIN
  EXECUTE 'CREATE ' || $ddl$
FUNCTION v29_exec.compensation_approval_checkpoint(p_request bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $checkpoint$
DECLARE
  request jsonb;
  strict_error text;
  key_count integer;
  approval record;
  obligation record;
  v_approval_ref text;
  v_obligation_id uuid;
  v_run_id uuid;
  v_policy_id text;
  v_boundary_ref text;
  now_ceiling_ms bigint;
  expiry_ceiling_ms bigint;
  invalid_reason text := NULL;
  valid boolean := false;
BEGIN
  SELECT ceil(extract(epoch from clock_timestamp()) * 1000)::bigint INTO now_ceiling_ms;
  strict_error := v29_exec.strict_canonical_error(p_request);
  IF strict_error IS NOT NULL THEN
    invalid_reason := 'malformed_request';
  ELSE
    BEGIN
      request := convert_from(p_request, 'UTF8')::jsonb;
    EXCEPTION WHEN others THEN
      request := NULL;
      invalid_reason := 'malformed_request';
    END;
  END IF;

  IF invalid_reason IS NULL THEN
    IF jsonb_typeof(request) <> 'object'
       OR request->>'schema' IS DISTINCT FROM 'v29-exec-approval-checkpoint/v1' THEN
      invalid_reason := 'malformed_request';
    ELSE
      SELECT count(*) INTO key_count FROM jsonb_object_keys(request) AS key(name);
      IF key_count <> 6 OR EXISTS (
        SELECT 1 FROM jsonb_object_keys(request) AS key(name)
         WHERE key.name NOT IN ('schema', 'approval_ref', 'boundary_ref', 'obligation_id', 'run_id', 'compensation_policy_id')
      ) THEN
        invalid_reason := 'malformed_request';
      END IF;
    END IF;
  END IF;

  IF invalid_reason IS NULL THEN
    v_approval_ref := request->>'approval_ref';
    v_boundary_ref := request->>'boundary_ref';
    v_policy_id := request->>'compensation_policy_id';
    BEGIN
      v_obligation_id := (request->>'obligation_id')::uuid;
      v_run_id := (request->>'run_id')::uuid;
    EXCEPTION WHEN others THEN
      invalid_reason := 'malformed_request';
    END;
    IF invalid_reason IS NULL
       AND (v_approval_ref IS NULL
            OR v_approval_ref !~ '^v29-approval:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
            OR v_boundary_ref IS NULL OR v_boundary_ref !~ '[^[:space:]]'
            OR v_policy_id IS NULL OR v_policy_id !~ '[^[:space:]]') THEN
      invalid_reason := 'approval_missing';
    END IF;
  END IF;

  IF invalid_reason IS NULL THEN
    SELECT * INTO approval FROM v29_cordis.operator_approvals
     WHERE operator_approvals.approval_ref = v_approval_ref
     FOR UPDATE;
    IF NOT FOUND THEN
      invalid_reason := 'approval_missing';
    ELSE
      SELECT * INTO obligation FROM v29_exec.external_obligations
       WHERE obligation_id = v_obligation_id;
      IF NOT FOUND
         OR obligation.run_id <> v_run_id
         OR obligation.compensation_policy_id <> v_policy_id
         OR approval.obligation_id <> v_obligation_id
         OR approval.run_id <> v_run_id
         OR approval.compensation_policy_id <> v_policy_id THEN
        invalid_reason := 'approval_wrong_binding';
      ELSIF approval.revoked_at IS NOT NULL THEN
        invalid_reason := 'approval_revoked';
      ELSIF approval.consumed_boundary_ref IS DISTINCT FROM v_boundary_ref THEN
        invalid_reason := 'approval_already_consumed';
      ELSE
        -- The row-lock wait is part of the checkpoint window: sample the trusted
        -- clock only after the lock has been acquired, never before it.
        SELECT ceil(extract(epoch from clock_timestamp()) * 1000)::bigint INTO now_ceiling_ms;
        expiry_ceiling_ms := ceil(extract(epoch from approval.created_at) * 1000)::bigint + approval.expiry_ms;
        IF now_ceiling_ms >= expiry_ceiling_ms THEN
          invalid_reason := 'approval_expired';
        ELSE
          valid := true;
        END IF;
      END IF;
    END IF;
  END IF;

  RETURN convert_to((jsonb_build_object(
    'approval_ref', v_approval_ref,
    'db_time_upper_bound_ms', now_ceiling_ms::text,
    'reason', invalid_reason,
    'schema', 'v29-exec-approval-checkpoint-result/v1',
    'valid', valid
  ))::text, 'UTF8');
END $checkpoint$;
  $ddl$;
END $checkpoint_helper$;

ALTER FUNCTION v29_exec.compensation_approval_checkpoint(bytea) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.compensation_approval_checkpoint(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.compensation_approval_checkpoint(bytea) TO v29_exec_owner;

-- Operator approval production surface.  The implementation helper is internal to
-- v29_cordis; the three frozen bytea entrypoints below keep their original owner,
-- security-definer mode, search_path and v29_operator-only execute grant.
DO $approval_helper$
BEGIN
  EXECUTE 'CREATE ' || $ddl$
FUNCTION v29_cordis.apply_approval(p_method text, p_request bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, v29_exec, pg_catalog
AS $approval$
DECLARE
  request jsonb;
  payload jsonb;
  strict_error text;
  v_key text;
  digest text;
  stored record;
  approval record;
  obligation record;
  policy record;
  v_approval_ref text;
  v_run_id uuid;
  v_obligation_id uuid;
  v_receipt_obligation_id uuid;
  v_policy_id text;
  v_expiry_ms bigint;
  v_state text;
  result_approval jsonb;
  receipt jsonb;
  committed_response bytea;
  replay_response bytea;
BEGIN
  IF p_method NOT IN ('approval_issue', 'approval_get', 'approval_revoke') THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'unknown approval method');
  END IF;
  IF NOT pg_has_role(session_user, 'v29_operator', 'USAGE') THEN
    RETURN v29_exec.refusal_v2('permission_denied', 'operator role required');
  END IF;
  strict_error := v29_exec.strict_canonical_error(p_request);
  IF strict_error IS NOT NULL THEN
    RETURN v29_exec.refusal_v2('invalid_args', strict_error);
  END IF;
  BEGIN
    request := convert_from(p_request, 'UTF8')::jsonb;
    payload := request->'payload';
  EXCEPTION WHEN others THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'request rejected');
  END;
  IF jsonb_typeof(request) <> 'object'
     OR request->>'schema' IS DISTINCT FROM 'v29-exec-seam/v1'
     OR coalesce((request->>'v')::int, 0) <> 1
     OR request->>'method' IS DISTINCT FROM p_method
     OR jsonb_typeof(payload) <> 'object' THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'envelope rejected');
  END IF;
  v_key := request->>'request_key';
  IF v_key IS NULL OR v_key !~ '[^[:space:]]' THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'request_key required');
  END IF;
  digest := v29_exec.payload_digest_v2(payload);

  IF p_method = 'approval_get' THEN
    IF EXISTS (
      SELECT 1 FROM jsonb_object_keys(payload) AS key(name)
       WHERE key.name NOT IN ('approval_ref')
    ) THEN
      RETURN v29_exec.refusal_v2('invalid_args', 'approval_get payload field rejected');
    END IF;
    v_approval_ref := payload->>'approval_ref';
    IF v_approval_ref IS NULL THEN
      RETURN v29_exec.refusal_v2('invalid_args', 'approval_ref required');
    END IF;
    SELECT * INTO approval FROM v29_cordis.operator_approvals
     WHERE operator_approvals.approval_ref = v_approval_ref;
    IF NOT FOUND THEN
      RETURN v29_exec.refusal_v2('not_found_or_denied', 'approval not found');
    END IF;
    v_state := CASE
      WHEN approval.consumed_boundary_ref IS NOT NULL THEN 'consumed'
      WHEN approval.revoked_at IS NOT NULL THEN 'revoked'
      WHEN clock_timestamp() >= approval.created_at + (approval.expiry_ms::double precision / 1000.0) * interval '1 second' THEN 'expired'
      ELSE 'active' END;
    result_approval := jsonb_build_object(
      'approval_ref', approval.approval_ref,
      'compensation_policy_id', approval.compensation_policy_id,
      'consumed_boundary_ref', approval.consumed_boundary_ref,
      'created_at', approval.created_at,
      'expiry_ms', approval.expiry_ms,
      'issued_by', approval.issued_by,
      'obligation_id', approval.obligation_id,
      'revoked', approval.revoked_at IS NOT NULL,
      'revoked_at', approval.revoked_at,
      'run_id', approval.run_id,
      'state', v_state);
    RETURN v29_exec.response_v2('committed', result_approval, NULL, NULL);
  END IF;

  PERFORM pg_advisory_xact_lock(hashtextextended(session_user || chr(31) || v_key, 829051002));
  SELECT * INTO stored FROM v29_exec.obligation_receipts_v2
   WHERE principal = session_user AND request_key = v_key;
  IF FOUND THEN
    IF stored.method <> p_method OR stored.payload_digest <> digest THEN
      RETURN v29_exec.response_v2('conflict', NULL, NULL,
        v29_exec.error_v2('request_conflict', 'request_key reused with a different method or payload'));
    END IF;
    RETURN stored.replay_response;
  END IF;

  IF p_method = 'approval_issue' THEN
    IF EXISTS (
      SELECT 1 FROM jsonb_object_keys(payload) AS key(name)
       WHERE key.name NOT IN ('run_id', 'obligation_id', 'compensation_policy_id', 'expiry_ms')
    ) THEN
      RETURN v29_exec.refusal_v2('invalid_args', 'approval_issue payload field rejected');
    END IF;
    BEGIN
      v_run_id := (payload->>'run_id')::uuid;
      v_obligation_id := (payload->>'obligation_id')::uuid;
      v_policy_id := payload->>'compensation_policy_id';
      v_expiry_ms := coalesce((payload->>'expiry_ms')::bigint, 900000);
    EXCEPTION WHEN others THEN
      RETURN v29_exec.refusal_v2('invalid_args', 'approval binding or expiry rejected');
    END;
    IF v_expiry_ms <= 0 THEN
      RETURN v29_exec.refusal_v2('invalid_args', 'expiry_ms must be positive');
    END IF;
    SELECT * INTO obligation FROM v29_exec.external_obligations
     WHERE obligation_id = v_obligation_id;
    IF NOT FOUND THEN
      RETURN v29_exec.refusal_v2('not_found_or_denied', 'obligation not found');
    END IF;
    SELECT * INTO policy FROM v29_cordis.compensation_policies
     WHERE compensation_policy_id = v_policy_id;
    IF NOT FOUND THEN
      RETURN v29_exec.refusal_v2('invalid_args', 'compensation policy not found');
    END IF;
    IF obligation.run_id <> v_run_id OR obligation.compensation_policy_id <> v_policy_id THEN
      RETURN v29_exec.refusal_v2('policy_mismatch', 'approval binding does not match the frozen obligation binding');
    END IF;

    v_approval_ref := 'v29-approval:' || gen_random_uuid()::text;
    INSERT INTO v29_cordis.operator_approvals (
      approval_ref, run_id, obligation_id, compensation_policy_id,
      issued_by, expiry_ms)
    VALUES (v_approval_ref, v_run_id, v_obligation_id, v_policy_id,
            session_user, v_expiry_ms);
    v_receipt_obligation_id := v_obligation_id;
    v_state := 'issued';
  ELSE
    IF EXISTS (
      SELECT 1 FROM jsonb_object_keys(payload) AS key(name)
       WHERE key.name NOT IN ('approval_ref')
    ) THEN
      RETURN v29_exec.refusal_v2('invalid_args', 'approval_revoke payload field rejected');
    END IF;
    v_approval_ref := payload->>'approval_ref';
    IF v_approval_ref IS NULL THEN
      RETURN v29_exec.refusal_v2('invalid_args', 'approval_ref required');
    END IF;
    SELECT * INTO approval FROM v29_cordis.operator_approvals
     WHERE operator_approvals.approval_ref = v_approval_ref
     FOR UPDATE;
    IF NOT FOUND THEN
      RETURN v29_exec.refusal_v2('not_found_or_denied', 'approval not found');
    END IF;
    v_receipt_obligation_id := approval.obligation_id;
    IF approval.consumed_boundary_ref IS NOT NULL THEN
      v_state := 'already_crossed';
    ELSE
      UPDATE v29_cordis.operator_approvals
         SET revoked_at = coalesce(revoked_at, clock_timestamp())
       WHERE operator_approvals.approval_ref = v_approval_ref;
      v_state := 'revoked';
    END IF;
  END IF;

  result_approval := jsonb_build_object(
    'approval_ref', v_approval_ref,
    'state', v_state);
  IF p_method = 'approval_issue' THEN
    result_approval := result_approval || jsonb_build_object(
      'compensation_policy_id', v_policy_id,
      'expiry_ms', v_expiry_ms,
      'issued_by', session_user,
      'obligation_id', v_obligation_id,
      'revoked', false,
      'run_id', v_run_id);
  ELSE
    result_approval := result_approval || jsonb_build_object(
      'compensation_policy_id', approval.compensation_policy_id,
      'consumed_boundary_ref', approval.consumed_boundary_ref,
      'expiry_ms', approval.expiry_ms,
      'issued_by', approval.issued_by,
      'obligation_id', approval.obligation_id,
      'revoked', v_state = 'revoked',
      'run_id', approval.run_id);
  END IF;
  receipt := jsonb_build_object(
    'approval_ref', v_approval_ref,
    'disposition', 'committed',
    'method', p_method,
    'obligation_id', v_receipt_obligation_id,
    'payload_digest', digest,
    'principal', session_user,
    'request_key', v_key,
    'state', v_state);
  committed_response := v29_exec.response_v2('committed', result_approval, receipt, NULL);
  replay_response := v29_exec.response_v2('replay', result_approval, receipt, NULL);
  INSERT INTO v29_exec.obligation_receipts_v2 (
    principal, request_key, method, payload_digest, obligation_id, generation,
    receipt, replay_response)
  VALUES (session_user, v_key, p_method, digest,
          v_receipt_obligation_id, NULL,
          receipt, replay_response);
  RETURN committed_response;
END $approval$;
  $ddl$;
END $approval_helper$;

ALTER FUNCTION v29_cordis.apply_approval(text, bytea) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.apply_approval(text, bytea) FROM PUBLIC;

DO $approval_entrypoints$
DECLARE method text;
BEGIN
  FOREACH method IN ARRAY ARRAY['approval_issue', 'approval_get', 'approval_revoke'] LOOP
    EXECUTE format($f$
      CREATE OR REPLACE FUNCTION v29_cordis.%1$s(request_canonical bytea)
      RETURNS bytea
      LANGUAGE sql
      SECURITY DEFINER
      SET search_path = v29_cordis, v29_exec, pg_catalog
      AS $body$ SELECT v29_cordis.apply_approval('%1$s', request_canonical) $body$;
    $f$, method);
    EXECUTE format('ALTER FUNCTION v29_cordis.%I(bytea) OWNER TO v29_cordis_executor', method);
    EXECUTE format('REVOKE ALL ON FUNCTION v29_cordis.%I(bytea) FROM PUBLIC', method);
    EXECUTE format('GRANT EXECUTE ON FUNCTION v29_cordis.%I(bytea) TO v29_operator', method);
  END LOOP;
END $approval_entrypoints$;

-- Internal service-owner grants needed by the two production paths.  Operators
-- remain API-only: these grants are to the migration/service owner roles, never
-- to v29_operator or PUBLIC.
GRANT USAGE ON SCHEMA v29_exec TO v29_cordis_executor;
GRANT USAGE ON SCHEMA v29_cordis TO v29_exec_owner;
GRANT SELECT ON TABLE v29_exec.external_obligations TO v29_cordis_executor;
GRANT SELECT, INSERT ON TABLE v29_exec.obligation_receipts_v2 TO v29_cordis_executor;
GRANT EXECUTE ON FUNCTION v29_exec.strict_canonical_error(bytea) TO v29_cordis_executor;
GRANT EXECUTE ON FUNCTION v29_exec.strict_canonical_scan(bytea) TO v29_cordis_executor;
GRANT EXECUTE ON FUNCTION v29_exec.canonical_text_v2(jsonb) TO v29_cordis_executor;
GRANT EXECUTE ON FUNCTION v29_exec.payload_digest_v2(jsonb) TO v29_cordis_executor;
GRANT EXECUTE ON FUNCTION v29_exec.error_v2(text, text, boolean) TO v29_cordis_executor;
GRANT EXECUTE ON FUNCTION v29_exec.response_v2(text, jsonb, jsonb, jsonb) TO v29_cordis_executor;
GRANT EXECUTE ON FUNCTION v29_exec.refusal_v2(text, text, boolean) TO v29_cordis_executor;

GRANT SELECT ON TABLE v29_cordis.compensation_policies TO v29_exec_owner;
GRANT SELECT, UPDATE (consumed_boundary_ref) ON TABLE v29_cordis.operator_approvals TO v29_exec_owner;

-- v29-migration-step-end: 0010_exec_obligation_contract_v2
