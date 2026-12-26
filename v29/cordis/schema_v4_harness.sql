-- v29-migration-step: 0018_cordis_harness_attempts
--
-- G5H H1-01: additive Harness event business schema registration.  This step
-- replaces the closed Cordis event payload validator with the same 15 legacy
-- branches plus exactly the seven Harness attempt event kinds.  It does not
-- implement harness_event_append (H1-02), attempt tables, stream writes,
-- allocators, debt writers, or episode snapshot schema.

CREATE OR REPLACE FUNCTION v29_cordis.event_payload_valid(p_kind text,p_payload jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce(CASE
  WHEN p_payload IS NULL OR jsonb_typeof(p_payload)<>'object' THEN false
  WHEN p_kind='install_created' THEN
   coalesce(v29_cordis.exact_keys(p_payload,ARRAY['scope_id','scope_created','fiber_id','owner_fiber_id','owner_episode_id','child_contribution_id']),false)
   AND v29_cordis.json_uuid(p_payload->'scope_id') AND jsonb_typeof(p_payload->'scope_created')='boolean' AND v29_cordis.json_uuid(p_payload->'fiber_id')
   AND (p_payload->'owner_fiber_id'='null'::jsonb OR v29_cordis.json_uuid(p_payload->'owner_fiber_id'))
   AND (p_payload->'owner_episode_id'='null'::jsonb OR v29_cordis.json_uuid(p_payload->'owner_episode_id'))
   AND (p_payload->'child_contribution_id'='null'::jsonb OR v29_cordis.json_uuid(p_payload->'child_contribution_id'))
   WHEN p_kind='install_reused' THEN
    coalesce(v29_cordis.exact_keys(p_payload,ARRAY['scope_id','fiber_id','owner_fiber_id',
     'owner_episode_id','child_contribution_id']),false)
    AND v29_cordis.json_uuid(p_payload->'scope_id') AND v29_cordis.json_uuid(p_payload->'fiber_id')
    AND v29_cordis.json_uuid(p_payload->'owner_fiber_id')
    AND v29_cordis.json_uuid(p_payload->'owner_episode_id')
    AND v29_cordis.json_uuid(p_payload->'child_contribution_id')
   WHEN p_kind='fiber_target_requested' THEN
   coalesce(v29_cordis.exact_keys(p_payload,ARRAY['want_on','control_seq']),false)
   AND jsonb_typeof(p_payload->'want_on')='boolean'
   AND v29_cordis.json_int(p_payload->'control_seq',0,9223372036854775807)
  WHEN p_kind='episode_begun' THEN
   coalesce(v29_cordis.exact_keys(p_payload,ARRAY['episode_id','epoch','control_seq','require_keys','pin_ids']),false)
   AND v29_cordis.json_uuid(p_payload->'episode_id') AND v29_cordis.json_int(p_payload->'epoch',1,2147483647)
   AND v29_cordis.json_int(p_payload->'control_seq',0,9223372036854775807)
   AND v29_cordis.json_array_valid(p_payload->'require_keys','text',256) AND v29_cordis.json_array_valid(p_payload->'pin_ids','uuid',256)
  WHEN p_kind='contributions_appended' THEN
   coalesce(v29_cordis.exact_keys(p_payload,ARRAY['episode_id','contribution_ids','seq_from','seq_through','next_index']),false)
   AND v29_cordis.json_uuid(p_payload->'episode_id')
   AND v29_cordis.json_array_valid(p_payload->'contribution_ids','uuid',32)
   AND v29_cordis.json_int(p_payload->'seq_from',0,9223372036854775807) AND v29_cordis.json_int(p_payload->'seq_through',0,9223372036854775807)
   AND v29_cordis.json_int(p_payload->'next_index',0,2147483647)
  WHEN p_kind='episode_activated' THEN coalesce(v29_cordis.exact_keys(p_payload,ARRAY['episode_id','epoch']),false)
   AND v29_cordis.json_uuid(p_payload->'episode_id') AND v29_cordis.json_int(p_payload->'epoch',1,2147483647)
  WHEN p_kind='episode_closing' THEN
   coalesce(v29_cordis.exact_keys(p_payload,ARRAY['episode_id','epoch','control_seq','outcome','reason','failure','withdrawn_ids']),false)
   AND v29_cordis.json_uuid(p_payload->'episode_id') AND v29_cordis.json_int(p_payload->'epoch',1,2147483647)
   AND v29_cordis.json_int(p_payload->'control_seq',0,9223372036854775807)
   AND p_payload->>'outcome' IN ('divert','error','ok')
   AND p_payload->>'reason' IN ('control_drift','target_drift','dependency_lost','dispose','failure')
   AND (p_payload->'failure'='null'::jsonb OR (jsonb_typeof(p_payload->'failure')='object'
    AND v29_cordis.exact_keys(p_payload->'failure',ARRAY['v','control_seq','episode_id','phase','code','reason','key'])))
   AND v29_cordis.json_array_valid(p_payload->'withdrawn_ids','uuid',256)
  WHEN p_kind='contributions_released' THEN
   coalesce(v29_cordis.exact_keys(p_payload,ARRAY['episode_id','contribution_ids','seq_from','seq_through']),false)
   AND v29_cordis.json_uuid(p_payload->'episode_id')
   AND v29_cordis.json_uuid_set(p_payload->'contribution_ids',32)
   AND v29_cordis.json_int(p_payload->'seq_from',0,9223372036854775807)
   AND v29_cordis.json_int(p_payload->'seq_through',0,9223372036854775807)
  WHEN p_kind='pins_released' THEN
   coalesce(v29_cordis.exact_keys(p_payload,ARRAY['episode_id','activation_pin_ids','run_pin_ids']),false)
   AND v29_cordis.json_uuid(p_payload->'episode_id')
   AND jsonb_typeof(p_payload->'activation_pin_ids')='array'
   AND jsonb_typeof(p_payload->'run_pin_ids')='array'
   AND jsonb_array_length(p_payload->'activation_pin_ids')
     +jsonb_array_length(p_payload->'run_pin_ids') BETWEEN 1 AND 32
   AND NOT EXISTS(SELECT 1 FROM jsonb_array_elements(p_payload->'activation_pin_ids') e
    WHERE NOT v29_cordis.json_uuid(e.value))
   AND NOT EXISTS(SELECT 1 FROM jsonb_array_elements(p_payload->'run_pin_ids') e
    WHERE NOT v29_cordis.json_uuid(e.value))
  WHEN p_kind='episode_closed' THEN
   coalesce(v29_cordis.exact_keys(p_payload,ARRAY['episode_id','epoch','outcome','control_seq']),false)
   AND v29_cordis.json_uuid(p_payload->'episode_id')
   AND v29_cordis.json_int(p_payload->'epoch',1,2147483647)
   AND p_payload->>'outcome' IN ('divert','error','ok')
   AND v29_cordis.json_int(p_payload->'control_seq',0,9223372036854775807)
  WHEN p_kind='install_dispose_progress' THEN
   coalesce(v29_cordis.exact_keys(p_payload,ARRAY['phase','fiber_id','child_install_id','scheduled_targets']),false)
   AND p_payload->>'phase' IN ('requested','fiber_requested','fiber_disposed','work_scheduled','completed')
   AND (p_payload->'fiber_id'='null'::jsonb OR v29_cordis.json_uuid(p_payload->'fiber_id'))
   AND (p_payload->'child_install_id'='null'::jsonb OR v29_cordis.json_uuid(p_payload->'child_install_id'))
   AND (p_payload->'scheduled_targets'='null'::jsonb
    OR (jsonb_typeof(p_payload->'scheduled_targets')='array'
     AND jsonb_array_length(p_payload->'scheduled_targets')<=1
     AND NOT EXISTS(SELECT 1 FROM jsonb_array_elements(p_payload->'scheduled_targets') e
      WHERE NOT v29_cordis.json_uuid(e.value))))
  WHEN p_kind='run_progress' THEN
   coalesce(v29_cordis.exact_keys(p_payload,ARRAY['run_id','effect_id','effect_kind','step',
    'remaining_steps','phase','sealed','reason']),false)
   AND v29_cordis.json_uuid(p_payload->'run_id') AND v29_cordis.json_uuid(p_payload->'effect_id')
   AND p_payload->>'effect_kind' IN ('run_start','model_call','tool_call')
   AND v29_cordis.json_int(p_payload->'step',0,64)
   AND v29_cordis.json_int(p_payload->'remaining_steps',0,64)
   AND p_payload->>'phase' IN ('model','tools','sealed')
   AND jsonb_typeof(p_payload->'sealed')='boolean'
   AND (p_payload->'reason'='null'::jsonb OR p_payload->>'reason' IN ('final','budget_exhausted','model_failed'))
  WHEN p_kind='run_refused' THEN
   coalesce(v29_cordis.exact_keys(p_payload,ARRAY['run_id','effect_id','reason']),false)
   AND p_payload->'run_id'='null'::jsonb AND v29_cordis.json_uuid(p_payload->'effect_id')
   AND p_payload->>'reason' IN ('owner_closing','start_failed','replay_right_missing')
  WHEN p_kind='dispatch_progress' THEN
   coalesce(v29_cordis.exact_keys(p_payload,ARRAY['dispatch_id','effect_id','ordinal','mode',
    'joined','sealed','bailed']),false)
   AND v29_cordis.json_uuid(p_payload->'dispatch_id') AND v29_cordis.json_uuid(p_payload->'effect_id')
   AND v29_cordis.json_int(p_payload->'ordinal',0,15)
   AND p_payload->>'mode' IN ('emit','parallel','serial','bail','waterfall')
   AND v29_cordis.json_int(p_payload->'joined',0,16)
   AND jsonb_typeof(p_payload->'sealed')='boolean' AND jsonb_typeof(p_payload->'bailed')='boolean'
  WHEN p_kind='receipt' THEN jsonb_typeof(p_payload)='object'
  WHEN p_kind IN ('harness.prepared','harness.dispatched','harness.settled','harness.unknown',
    'harness.inverse_started','harness.inverse_done','harness.torn_down') THEN
   coalesce(v29_cordis.exact_keys(p_payload,
    ARRAY['v','harness_attempt_id','effect_id','request_kind','fiber_id','episode_id',
     'episode_epoch','attempt','fence','binding_digest','request_digest','input_digest']
    || CASE WHEN p_payload ? 'run_id' OR p_payload ? 'driving_generation'
       THEN ARRAY['run_id','driving_generation'] ELSE ARRAY[]::text[] END
    || CASE WHEN p_payload ? 'build_id' THEN ARRAY['build_id']
       WHEN p_payload ? 'external_execution_id' OR p_payload ? 'external_obligation_id'
       THEN ARRAY['external_execution_id','external_obligation_id'] ELSE ARRAY[]::text[] END
    || CASE WHEN p_payload ? 'pin_id' THEN ARRAY['pin_id'] ELSE ARRAY[]::text[] END
    || CASE p_payload->>'request_kind'
       WHEN 'inverse' THEN ARRAY['origin_effect_id','contribution_id','contribution_seq']
       WHEN 'teardown' THEN ARRAY['origin_effect_id']
       ELSE ARRAY[]::text[] END
    || CASE p_kind
       WHEN 'harness.prepared' THEN
        ARRAY['profile','logical_artifact_id','abi_version','contract_digest',
         'descriptor_digest','budget_digest','state_revision']
        || CASE WHEN p_payload ? 'state_digest' THEN ARRAY['state_digest'] ELSE ARRAY[]::text[] END
        || CASE WHEN p_payload ? 'supersedes_attempt_id' THEN ARRAY['supersedes_attempt_id'] ELSE ARRAY[]::text[] END
        || CASE WHEN p_payload ? 'inverse_op' OR p_payload ? 'inverse_digest'
           THEN ARRAY['inverse_op','inverse_digest'] ELSE ARRAY[]::text[] END
       WHEN 'harness.dispatched' THEN
        ARRAY['execution_lane']
        || CASE WHEN p_payload ? 'boundary_digest' THEN ARRAY['boundary_digest'] ELSE ARRAY[]::text[] END
       WHEN 'harness.settled' THEN
        ARRAY['outcome','audit_only']
        || CASE WHEN p_payload ? 'step_execution_id' THEN ARRAY['step_execution_id'] ELSE ARRAY[]::text[] END
        || CASE WHEN p_payload ? 'response_digest' THEN ARRAY['response_digest'] ELSE ARRAY[]::text[] END
        || CASE WHEN p_payload ? 'output_digest' THEN ARRAY['output_digest'] ELSE ARRAY[]::text[] END
        || CASE WHEN p_payload ? 'reason_code' THEN ARRAY['reason_code'] ELSE ARRAY[]::text[] END
        || CASE WHEN p_payload ? 'receipt_digest' THEN ARRAY['receipt_digest'] ELSE ARRAY[]::text[] END
        || CASE WHEN p_payload ? 'state_revision_after' OR p_payload ? 'state_digest_after'
           THEN ARRAY['state_revision_after','state_digest_after'] ELSE ARRAY[]::text[] END
       WHEN 'harness.unknown' THEN
        ARRAY['reason_code','debt_id','debt_kind']
        || CASE WHEN p_payload ? 'step_execution_id' THEN ARRAY['step_execution_id'] ELSE ARRAY[]::text[] END
        || CASE WHEN p_payload ? 'evidence_digest' THEN ARRAY['evidence_digest'] ELSE ARRAY[]::text[] END
       WHEN 'harness.inverse_started' THEN ARRAY['inverse_op','inverse_digest']
       WHEN 'harness.inverse_done' THEN
        ARRAY['inverse_op','result','audit_only']
        || CASE WHEN p_payload ? 'step_execution_id' THEN ARRAY['step_execution_id'] ELSE ARRAY[]::text[] END
        || CASE WHEN p_payload ? 'receipt_digest' THEN ARRAY['receipt_digest'] ELSE ARRAY[]::text[] END
        || CASE WHEN p_payload ? 'response_digest' THEN ARRAY['response_digest'] ELSE ARRAY[]::text[] END
        || CASE WHEN p_payload ? 'reason_code' THEN ARRAY['reason_code'] ELSE ARRAY[]::text[] END
        || CASE WHEN p_payload ? 'debt_id' THEN ARRAY['debt_id'] ELSE ARRAY[]::text[] END
       WHEN 'harness.torn_down' THEN
        ARRAY['result','audit_only']
        || CASE WHEN p_payload ? 'step_execution_id' THEN ARRAY['step_execution_id'] ELSE ARRAY[]::text[] END
        || CASE WHEN p_payload ? 'receipt_digest' THEN ARRAY['receipt_digest'] ELSE ARRAY[]::text[] END
        || CASE WHEN p_payload ? 'response_digest' THEN ARRAY['response_digest'] ELSE ARRAY[]::text[] END
        || CASE WHEN p_payload ? 'reason_code' THEN ARRAY['reason_code'] ELSE ARRAY[]::text[] END
        || CASE WHEN p_payload ? 'debt_id' THEN ARRAY['debt_id'] ELSE ARRAY[]::text[] END
       ELSE ARRAY[]::text[] END),false)
   AND v29_cordis.json_int(p_payload->'v',1,1)
   AND v29_cordis.json_uuid(p_payload->'harness_attempt_id')
   AND (p_payload->>'harness_attempt_id')=lower(p_payload->>'harness_attempt_id')
   AND v29_cordis.json_uuid(p_payload->'effect_id')
   AND (p_payload->>'effect_id')=lower(p_payload->>'effect_id')
   AND p_payload->>'request_kind' IN ('dispatch','inverse','teardown')
   AND v29_cordis.json_uuid(p_payload->'fiber_id')
   AND (p_payload->>'fiber_id')=lower(p_payload->>'fiber_id')
   AND v29_cordis.json_uuid(p_payload->'episode_id')
   AND (p_payload->>'episode_id')=lower(p_payload->>'episode_id')
   AND v29_cordis.json_int(p_payload->'episode_epoch',1,9007199254740991)
   AND v29_cordis.json_int(p_payload->'attempt',1,9007199254740991)
   AND v29_cordis.json_int(p_payload->'fence',0,9007199254740991)
   AND v29_cordis.json_hex64(p_payload->'binding_digest')
   AND v29_cordis.json_hex64(p_payload->'request_digest')
   AND v29_cordis.json_hex64(p_payload->'input_digest')
   AND (p_payload ? 'run_id')=(p_payload ? 'driving_generation')
   AND (NOT (p_payload ? 'run_id') OR (v29_cordis.json_uuid(p_payload->'run_id')
    AND (p_payload->>'run_id')=lower(p_payload->>'run_id')
    AND v29_cordis.json_int(p_payload->'driving_generation',0,9007199254740991)))
   AND (p_payload ? 'build_id')<>(p_payload ? 'external_execution_id')
   AND (NOT (p_payload ? 'build_id') OR (v29_cordis.json_uuid(p_payload->'build_id')
    AND (p_payload->>'build_id')=lower(p_payload->>'build_id')))
   AND (NOT (p_payload ? 'external_execution_id') OR (v29_cordis.json_text(p_payload->'external_execution_id')
    AND v29_cordis.json_uuid(p_payload->'external_obligation_id')
    AND (p_payload->>'external_obligation_id')=lower(p_payload->>'external_obligation_id')))
   AND (NOT (p_payload ? 'pin_id') OR (v29_cordis.json_uuid(p_payload->'pin_id')
    AND (p_payload->>'pin_id')=lower(p_payload->>'pin_id')))
   AND (p_payload->>'request_kind'<>'inverse' OR (v29_cordis.json_uuid(p_payload->'origin_effect_id')
    AND (p_payload->>'origin_effect_id')=lower(p_payload->>'origin_effect_id')
    AND v29_cordis.json_uuid(p_payload->'contribution_id')
    AND (p_payload->>'contribution_id')=lower(p_payload->>'contribution_id')
    AND v29_cordis.json_int(p_payload->'contribution_seq',0,9007199254740991)))
   AND (p_payload->>'request_kind'<>'teardown' OR (v29_cordis.json_uuid(p_payload->'origin_effect_id')
    AND (p_payload->>'origin_effect_id')=lower(p_payload->>'origin_effect_id')))
   AND (p_kind<>'harness.dispatched' OR p_payload->>'request_kind' IN ('dispatch','teardown'))
   AND (p_kind<>'harness.settled' OR p_payload->>'request_kind'='dispatch')
   AND (p_kind NOT IN ('harness.inverse_started','harness.inverse_done') OR p_payload->>'request_kind'='inverse')
   AND (p_kind<>'harness.torn_down' OR p_payload->>'request_kind'='teardown')
   AND CASE p_kind
    WHEN 'harness.prepared' THEN
     p_payload->>'profile' IN ('s1_wasm','s3_process')
     AND ((p_payload->>'profile'='s1_wasm' AND p_payload ? 'build_id'
       AND NOT (p_payload ? 'external_execution_id')
       AND v29_cordis.json_uuid(p_payload->'logical_artifact_id')
       AND (p_payload->>'logical_artifact_id')=lower(p_payload->>'logical_artifact_id')
       AND p_payload->>'abi_version'='pgagent:fiber-core@1.0.0#fiber')
      OR (p_payload->>'profile'='s3_process' AND NOT (p_payload ? 'build_id')
       AND p_payload ? 'external_execution_id'
       AND (v29_cordis.json_hex64(p_payload->'logical_artifact_id')
        OR (v29_cordis.json_uuid(p_payload->'logical_artifact_id')
         AND (p_payload->>'logical_artifact_id')=lower(p_payload->>'logical_artifact_id')))
       AND p_payload->>'abi_version'='v25-process-invoke-v1'))
     AND v29_cordis.json_hex64(p_payload->'contract_digest')
     AND v29_cordis.json_hex64(p_payload->'descriptor_digest')
     AND v29_cordis.json_hex64(p_payload->'budget_digest')
     AND v29_cordis.json_int(p_payload->'state_revision',0,9007199254740991)
     AND (NOT (p_payload ? 'state_digest') OR v29_cordis.json_hex64(p_payload->'state_digest'))
     AND (NOT (p_payload ? 'supersedes_attempt_id') OR (v29_cordis.json_uuid(p_payload->'supersedes_attempt_id')
       AND (p_payload->>'supersedes_attempt_id')=lower(p_payload->>'supersedes_attempt_id')))
     AND (p_payload->>'request_kind'<>'inverse' OR (p_payload ? 'inverse_op' AND p_payload ? 'inverse_digest'))
     AND (p_payload->>'request_kind'='inverse' OR NOT (p_payload ? 'inverse_op'))
     AND (NOT (p_payload ? 'inverse_op') OR p_payload->>'inverse_op' IN ('delete_row','dispose_child'))
     AND (NOT (p_payload ? 'inverse_digest') OR v29_cordis.json_hex64(p_payload->'inverse_digest'))
    WHEN 'harness.dispatched' THEN
     p_payload->>'execution_lane' IN ('g5','v25')
     AND (NOT (p_payload ? 'boundary_digest') OR (p_payload->>'execution_lane'='v25'
       AND v29_cordis.json_hex64(p_payload->'boundary_digest')))
    WHEN 'harness.settled' THEN
     p_payload->>'outcome' IN ('succeeded','failed','not_sent','cancelled')
     AND jsonb_typeof(p_payload->'audit_only')='boolean'
     AND (p_payload->>'outcome'<>'succeeded' OR p_payload ? 'output_digest')
     AND (p_payload->>'outcome'='succeeded' OR (p_payload ? 'reason_code' AND NOT (p_payload ? 'output_digest')))
     AND (NOT (p_payload ? 'reason_code') OR p_payload->>'reason_code'=ANY(h.reason_codes))
     AND (NOT (p_payload ? 'step_execution_id') OR (v29_cordis.json_uuid(p_payload->'step_execution_id')
       AND (p_payload->>'step_execution_id')=lower(p_payload->>'step_execution_id')))
     AND (NOT (p_payload ? 'response_digest') OR v29_cordis.json_hex64(p_payload->'response_digest'))
     AND (NOT (p_payload ? 'output_digest') OR v29_cordis.json_hex64(p_payload->'output_digest'))
     AND (NOT (p_payload ? 'receipt_digest') OR v29_cordis.json_hex64(p_payload->'receipt_digest'))
     AND ((p_payload ? 'state_revision_after')=(p_payload ? 'state_digest_after'))
     AND (NOT (p_payload ? 'state_revision_after') OR (p_payload->>'outcome'='succeeded'
       AND p_payload->'audit_only'='false'::jsonb
       AND v29_cordis.json_int(p_payload->'state_revision_after',0,9007199254740991)))
     AND (NOT (p_payload ? 'state_digest_after') OR v29_cordis.json_hex64(p_payload->'state_digest_after'))
    WHEN 'harness.unknown' THEN
     p_payload->>'reason_code'=ANY(h.reason_codes)
     AND v29_cordis.json_uuid(p_payload->'debt_id')
     AND (p_payload->>'debt_id')=lower(p_payload->>'debt_id')
     AND p_payload->>'debt_kind' IN ('execution','dispatch','inverse','cleanup','settlement')
     AND (NOT (p_payload ? 'step_execution_id') OR (v29_cordis.json_uuid(p_payload->'step_execution_id')
       AND (p_payload->>'step_execution_id')=lower(p_payload->>'step_execution_id')))
     AND (NOT (p_payload ? 'evidence_digest') OR v29_cordis.json_hex64(p_payload->'evidence_digest'))
    WHEN 'harness.inverse_started' THEN
     p_payload->>'inverse_op' IN ('delete_row','dispose_child')
     AND v29_cordis.json_hex64(p_payload->'inverse_digest')
    WHEN 'harness.inverse_done' THEN
     p_payload->>'inverse_op' IN ('delete_row','dispose_child')
     AND p_payload->>'result' IN ('applied','failed')
     AND jsonb_typeof(p_payload->'audit_only')='boolean'
     AND (p_payload->>'result'<>'failed' OR (p_payload ? 'reason_code' AND p_payload ? 'debt_id'))
     AND (NOT (p_payload ? 'reason_code') OR p_payload->>'reason_code'=ANY(h.reason_codes))
     AND (NOT (p_payload ? 'debt_id') OR (v29_cordis.json_uuid(p_payload->'debt_id')
       AND (p_payload->>'debt_id')=lower(p_payload->>'debt_id')))
     AND (NOT (p_payload ? 'step_execution_id') OR (v29_cordis.json_uuid(p_payload->'step_execution_id')
       AND (p_payload->>'step_execution_id')=lower(p_payload->>'step_execution_id')))
     AND (NOT (p_payload ? 'receipt_digest') OR v29_cordis.json_hex64(p_payload->'receipt_digest'))
     AND (NOT (p_payload ? 'response_digest') OR v29_cordis.json_hex64(p_payload->'response_digest'))
    WHEN 'harness.torn_down' THEN
     p_payload->>'result' IN ('applied','failed')
     AND jsonb_typeof(p_payload->'audit_only')='boolean'
     AND (p_payload->>'result'<>'failed' OR (p_payload ? 'reason_code' AND p_payload ? 'debt_id'))
     AND (NOT (p_payload ? 'reason_code') OR p_payload->>'reason_code'=ANY(h.reason_codes))
     AND (NOT (p_payload ? 'debt_id') OR (v29_cordis.json_uuid(p_payload->'debt_id')
       AND (p_payload->>'debt_id')=lower(p_payload->>'debt_id')))
     AND (NOT (p_payload ? 'step_execution_id') OR (v29_cordis.json_uuid(p_payload->'step_execution_id')
       AND (p_payload->>'step_execution_id')=lower(p_payload->>'step_execution_id')))
     AND (NOT (p_payload ? 'receipt_digest') OR v29_cordis.json_hex64(p_payload->'receipt_digest'))
     AND (NOT (p_payload ? 'response_digest') OR v29_cordis.json_hex64(p_payload->'response_digest'))
    ELSE false END
  ELSE false END,false)
 FROM (SELECT ARRAY[
   'invalid_input',
   'invalid_state',
   'handler_failed',
   'inverse_failed',
   'teardown_failed',
   'unsupported_operation',
   'unsupported_schema',
   'state_required',
   'operation_refused',
   'outcome_unknown',
   'result_unavailable',
   'malformed_cbor',
   'noncanonical_cbor',
   'duplicate_key',
   'trailing_bytes',
   'unknown_field',
   'missing_field',
   'invalid_type',
   'invalid_value',
   'unsupported_version',
   'invalid_kind',
   'document_too_large',
   'depth_exceeded',
   'node_limit_exceeded',
   'input_too_large',
   'output_too_large',
   'state_too_large',
   'budget_exceeded',
   'association_unverified',
   'pin_mismatch',
   'artifact_mismatch',
   'operation_not_allowed',
   'profile_not_admitted',
   'invalid_response',
   'output_schema_mismatch',
   'invalid_inverse_hint',
   'unauthorized',
   'stale_claim',
   'stale_generation',
   'state_conflict',
   'request_conflict',
   'attempt_conflict',
   'event_conflict',
   'sequence_gap',
   'invalid_transition',
   'terminal_immutable',
   'evidence_missing',
   'evidence_mismatch',
   'stream_sealed',
   'projection_unavailable',
   'integrity_error',
   'executor_unwired',
   'guest_trap',
   'guest_denied',
   'guest_error',
   'execution_interrupted',
   'execution_uncertain',
   'settlement_unavailable',
   'reconcile_required',
   'internal_error',
   'prepared_interrupted',
   'dispatch_interrupted',
   'receipt_unavailable',
   'settlement_interrupted',
   'late_evidence',
   'restore_ambiguous'
 ]::text[] AS reason_codes) h
$$;
ALTER FUNCTION v29_cordis.event_payload_valid(text,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.event_payload_valid(text,jsonb) FROM PUBLIC;
COMMENT ON FUNCTION v29_cordis.event_payload_valid(text,jsonb) IS 'Closed Cordis event payload validator. Migration 18 preserves the 14 legacy business kinds and receipt behavior, adds the seven Harness attempt event shapes, and keeps unknown kinds false.';
CREATE FUNCTION v29_cordis.harness_event_append(request bytea) RETURNS bytea
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE
  req jsonb;
  v_operation text;
  v_effect_id uuid;
  v_attempt_id uuid;
  v_expected_seq bigint;
  v_event_kind text;
  v_payload jsonb;
  v_payload_digest text;
  v_binding_digest text;
  v_request_kind text;
  v_audit_only boolean;
  v_effect v29_cordis.effects%ROWTYPE;
  v_run v29_cordis.runs%ROWTYPE;
  v_prepared v29_cordis.events%ROWTYPE;
  v_prepared_found boolean := false;
  v_slot_event v29_cordis.events%ROWTYPE;
  v_slot_count integer := 0;
  v_slot_kind text;
  v_terminal v29_cordis.events%ROWTYPE;
  v_terminal_count integer := 0;
  v_last v29_cordis.events%ROWTYPE;
  v_current_seq bigint := 0;
  v_event_id uuid;
  v_global_seq bigint;
  v_entity_seq bigint;
  v_allocator_rows integer;
  v_allocator_table_rows integer;
  v_producer_seq bigint;
  v_stream_kind text;
  v_project boolean := false;
  v_project_request bytea;
  v_project_response bytea;
  v_project_json jsonb;
  v_projection_failed boolean := false;
  v_projection_disposition text;
  v_projection_reason text;
  v_field text;
BEGIN
  IF request IS NULL OR octet_length(request)=0 OR octet_length(request)>1048576 THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_request'));
  END IF;
  BEGIN
    req := convert_from(request,'UTF8')::jsonb;
  EXCEPTION WHEN others THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_request'));
  END;
  IF jsonb_typeof(req)<>'object'
   OR convert_to(v29_cordis.canonical_json(req),'UTF8')<>request
  THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_request'));
  END IF;
  IF NOT v29_cordis.json_text(req->'operation')
   OR (req->>'operation') NOT IN ('append','audit')
  THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_request'));
  END IF;
  v_operation := req->>'operation';
  IF v_operation='audit' THEN
    IF NOT coalesce(v29_cordis.exact_keys(req,ARRAY['v','operation','effect_id',
      'harness_attempt_id','expected_entity_seq','event_kind','payload',
      'binding_digest','historical_evidence_digest']),false)
     OR NOT v29_cordis.json_hex64(req->'historical_evidence_digest')
    THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_request'));
    END IF;
  ELSE
    IF NOT coalesce(v29_cordis.exact_keys(req,ARRAY['v','operation','effect_id',
      'harness_attempt_id','expected_entity_seq','event_kind','payload',
      'binding_digest']),false)
    THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_request'));
    END IF;
  END IF;
  IF req->'v'<>'1'::jsonb
   OR NOT v29_cordis.json_uuid(req->'effect_id')
   OR (req->>'effect_id')<>lower(req->>'effect_id')
   OR NOT v29_cordis.json_uuid(req->'harness_attempt_id')
   OR (req->>'harness_attempt_id')<>lower(req->>'harness_attempt_id')
   OR NOT v29_cordis.json_int(req->'expected_entity_seq',0,9007199254740991)
   OR NOT v29_cordis.json_text(req->'event_kind')
   OR NOT v29_cordis.json_hex64(req->'binding_digest')
   OR jsonb_typeof(req->'payload')<>'object'
  THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_request'));
  END IF;
  v_event_kind := req->>'event_kind';
  IF v_event_kind NOT IN ('harness.prepared','harness.dispatched','harness.settled',
    'harness.unknown','harness.inverse_started','harness.inverse_done','harness.torn_down')
  THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_request'));
  END IF;
  v_payload := req->'payload';
  IF NOT v29_cordis.event_payload_valid(v_event_kind,v_payload)
   OR octet_length(convert_to(v29_cordis.canonical_json(v_payload),'UTF8'))>65536
  THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_request'));
  END IF;
  IF (v_payload->>'harness_attempt_id')<> (req->>'harness_attempt_id')
   OR (v_payload->>'effect_id')<> (req->>'effect_id')
   OR (v_payload->>'binding_digest')<> (req->>'binding_digest')
  THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_request'));
  END IF;
  v_request_kind := v_payload->>'request_kind';
  v_audit_only := coalesce((v_payload->>'audit_only')='true',false);
  IF v_operation='audit' THEN
    IF v_event_kind NOT IN ('harness.settled','harness.inverse_done','harness.torn_down')
     OR NOT v_audit_only
    THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_transition'));
    END IF;
  ELSE
    IF v_audit_only THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_transition'));
    END IF;
  END IF;
  v_effect_id := (req->>'effect_id')::uuid;
  v_attempt_id := (req->>'harness_attempt_id')::uuid;
  v_expected_seq := (req->>'expected_entity_seq')::bigint;
  v_binding_digest := req->>'binding_digest';
  v_payload_digest := encode(sha256(convert_to(v29_cordis.canonical_json(v_payload),'UTF8')),'hex');

  PERFORM pg_advisory_xact_lock(24,1);

  SELECT * INTO v_effect FROM v29_cordis.effects e WHERE e.effect_id=v_effect_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','state_conflict'));
  END IF;
  IF v_payload ? 'run_id' THEN
    SELECT * INTO v_run FROM v29_cordis.runs r
     WHERE r.run_id=(v_payload->>'run_id')::uuid FOR UPDATE;
    IF NOT FOUND THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','projection_unavailable'));
    END IF;
  END IF;
  IF v_effect.attempt IS DISTINCT FROM (v_payload->>'attempt')::bigint
   OR v_effect.fence IS DISTINCT FROM (v_payload->>'fence')::bigint
  THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','stale',
     'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','stale_claim'));
  END IF;

  SELECT * INTO v_prepared FROM v29_cordis.events e
   WHERE e.entity_type='harness_attempt' AND e.entity_id=v_attempt_id
     AND e.event_kind='harness.prepared' ORDER BY e.entity_seq LIMIT 1;
  v_prepared_found := FOUND;
  SELECT coalesce(max(e.entity_seq),0) INTO v_current_seq FROM v29_cordis.events e
   WHERE e.entity_type='harness_attempt' AND e.entity_id=v_attempt_id;
  SELECT * INTO v_last FROM v29_cordis.events e
   WHERE e.entity_type='harness_attempt' AND e.entity_id=v_attempt_id
   ORDER BY e.entity_seq DESC LIMIT 1;

  IF v_event_kind='harness.prepared' THEN
    v_slot_kind := 'prepare';
  ELSIF v_event_kind IN ('harness.dispatched','harness.inverse_started') THEN
    v_slot_kind := 'start';
  ELSIF v_event_kind='harness.unknown' THEN
    v_slot_kind := 'terminal';
  ELSE
    IF v_audit_only THEN v_slot_kind := 'late_audit'; ELSE v_slot_kind := 'terminal'; END IF;
  END IF;

  IF v_slot_kind='prepare' THEN
    SELECT count(*) INTO v_slot_count FROM v29_cordis.events e
     WHERE e.entity_type='harness_attempt' AND e.entity_id=v_attempt_id
       AND e.event_kind='harness.prepared';
    IF v_slot_count>0 THEN
      SELECT * INTO v_slot_event FROM v29_cordis.events e
       WHERE e.entity_type='harness_attempt' AND e.entity_id=v_attempt_id
         AND e.event_kind='harness.prepared' ORDER BY e.entity_seq LIMIT 1;
    END IF;
  ELSIF v_slot_kind='start' THEN
    SELECT count(*) INTO v_slot_count FROM v29_cordis.events e
     WHERE e.entity_type='harness_attempt' AND e.entity_id=v_attempt_id
       AND e.event_kind IN ('harness.dispatched','harness.inverse_started');
    IF v_slot_count>0 THEN
      SELECT * INTO v_slot_event FROM v29_cordis.events e
       WHERE e.entity_type='harness_attempt' AND e.entity_id=v_attempt_id
         AND e.event_kind IN ('harness.dispatched','harness.inverse_started')
       ORDER BY e.entity_seq LIMIT 1;
    END IF;
  ELSIF v_slot_kind='terminal' THEN
    SELECT count(*) INTO v_slot_count FROM v29_cordis.events e
     WHERE e.entity_type='harness_attempt' AND e.entity_id=v_attempt_id
       AND e.event_kind IN ('harness.settled','harness.unknown','harness.inverse_done','harness.torn_down')
       AND coalesce(e.payload->>'audit_only','false')<>'true';
    IF v_slot_count>0 THEN
      SELECT * INTO v_slot_event FROM v29_cordis.events e
       WHERE e.entity_type='harness_attempt' AND e.entity_id=v_attempt_id
         AND e.event_kind IN ('harness.settled','harness.unknown','harness.inverse_done','harness.torn_down')
         AND coalesce(e.payload->>'audit_only','false')<>'true'
       ORDER BY e.entity_seq LIMIT 1;
    END IF;
  ELSE
    SELECT count(*) INTO v_slot_count FROM v29_cordis.events e
     WHERE e.entity_type='harness_attempt' AND e.entity_id=v_attempt_id
       AND e.event_kind IN ('harness.settled','harness.inverse_done','harness.torn_down')
       AND e.payload->>'audit_only'='true';
    IF v_slot_count>0 THEN
      SELECT * INTO v_slot_event FROM v29_cordis.events e
       WHERE e.entity_type='harness_attempt' AND e.entity_id=v_attempt_id
         AND e.event_kind IN ('harness.settled','harness.inverse_done','harness.torn_down')
         AND e.payload->>'audit_only'='true'
       ORDER BY e.entity_seq LIMIT 1;
    END IF;
  END IF;

  IF v_slot_count>1 THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','integrity_error'));
  END IF;
  IF v_slot_count=1 THEN
    IF v_slot_event.event_kind=v_event_kind AND v_slot_event.effect_id=v_effect_id
     AND v29_cordis.canonical_json(v_slot_event.payload)=v29_cordis.canonical_json(v_payload)
    THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','replay',
       'entity_seq',v_slot_event.entity_seq,'global_seq',v_slot_event.global_seq,
       'event_id',v_slot_event.event_id,'reason',NULL));
    END IF;
    IF v_slot_event.event_kind=v_event_kind THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','conflict',
       'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','event_conflict'));
    END IF;
    IF v_slot_kind='terminal' THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','terminal_immutable'));
    END IF;
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','conflict',
     'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','event_conflict'));
  END IF;

  SELECT count(*) INTO v_terminal_count FROM v29_cordis.events e
   WHERE e.entity_type='harness_attempt' AND e.entity_id=v_attempt_id
     AND e.event_kind IN ('harness.settled','harness.unknown','harness.inverse_done','harness.torn_down')
     AND coalesce(e.payload->>'audit_only','false')<>'true';
  IF v_terminal_count>1 THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','integrity_error'));
  END IF;
  IF v_terminal_count=1 THEN
    SELECT * INTO v_terminal FROM v29_cordis.events e
     WHERE e.entity_type='harness_attempt' AND e.entity_id=v_attempt_id
       AND e.event_kind IN ('harness.settled','harness.unknown','harness.inverse_done','harness.torn_down')
       AND coalesce(e.payload->>'audit_only','false')<>'true'
     ORDER BY e.entity_seq LIMIT 1;
  END IF;

  IF v_operation='append' AND (v_payload ? 'run_id') THEN
    IF v29_cordis.run_stream_is_sealed((v_payload->>'run_id')::uuid) THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','stream_sealed'));
    END IF;
  END IF;

  IF v_terminal_count=1 THEN
    IF v_operation='append' THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','terminal_immutable'));
    END IF;
    IF v_terminal.event_kind<>'harness.unknown' THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','terminal_immutable'));
    END IF;
    IF v_event_kind<>(CASE v_terminal.payload->>'request_kind'
      WHEN 'dispatch' THEN 'harness.settled'
      WHEN 'inverse' THEN 'harness.inverse_done'
      WHEN 'teardown' THEN 'harness.torn_down'
      ELSE '' END) THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_transition'));
    END IF;
  ELSIF v_operation='audit' THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_transition'));
  END IF;

  IF v_expected_seq<v_current_seq THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','stale',
     'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','stale_claim'));
  END IF;
  IF v_expected_seq>v_current_seq THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','sequence_gap'));
  END IF;

  IF v_current_seq=0 THEN
    IF v_event_kind<>'harness.prepared' THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_transition'));
    END IF;
  ELSE
    IF NOT v_prepared_found THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','integrity_error'));
    END IF;
    IF v_event_kind='harness.prepared' THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_transition'));
    END IF;
    FOREACH v_field IN ARRAY ARRAY['v','harness_attempt_id','effect_id','request_kind',
      'fiber_id','episode_id','episode_epoch','attempt','fence','binding_digest',
      'request_digest','input_digest','run_id','driving_generation','build_id',
      'external_execution_id','external_obligation_id','origin_effect_id',
      'contribution_id','contribution_seq','pin_id'] LOOP
      IF (v_payload -> v_field) IS DISTINCT FROM (v_prepared.payload -> v_field) THEN
        RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
         'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','state_conflict'));
      END IF;
    END LOOP;
    IF (v_payload ? 'inverse_op')
     AND (v_payload -> 'inverse_op') IS DISTINCT FROM (v_prepared.payload -> 'inverse_op') THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','state_conflict'));
    END IF;
    IF (v_payload ? 'inverse_digest')
     AND (v_payload -> 'inverse_digest') IS DISTINCT FROM (v_prepared.payload -> 'inverse_digest') THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','state_conflict'));
    END IF;
  END IF;

  IF v_current_seq>0 THEN
    IF v_event_kind='harness.dispatched' THEN
      IF v_audit_only OR v_last.event_kind<>'harness.prepared'
       OR v_request_kind NOT IN ('dispatch','teardown') THEN
        RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
         'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_transition'));
      END IF;
    ELSIF v_event_kind='harness.inverse_started' THEN
      IF v_audit_only OR v_last.event_kind<>'harness.prepared' OR v_request_kind<>'inverse' THEN
        RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
         'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_transition'));
      END IF;
    ELSIF v_event_kind='harness.settled' THEN
      IF v_audit_only THEN
        IF v_last.event_kind<>'harness.unknown' OR v_request_kind<>'dispatch' THEN
          RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
           'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_transition'));
        END IF;
      ELSE
        IF v_last.event_kind NOT IN ('harness.prepared','harness.dispatched')
         OR v_request_kind<>'dispatch' THEN
          RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
           'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_transition'));
        END IF;
      END IF;
    ELSIF v_event_kind='harness.inverse_done' THEN
      IF v_audit_only THEN
        IF v_last.event_kind<>'harness.unknown' OR v_request_kind<>'inverse' THEN
          RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
           'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_transition'));
        END IF;
      ELSE
        IF v_last.event_kind<>'harness.inverse_started' OR v_request_kind<>'inverse' THEN
          RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
           'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_transition'));
        END IF;
      END IF;
    ELSIF v_event_kind='harness.torn_down' THEN
      IF v_audit_only THEN
        IF v_last.event_kind<>'harness.unknown' OR v_request_kind<>'teardown' THEN
          RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
           'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_transition'));
        END IF;
      ELSE
        IF v_last.event_kind<>'harness.dispatched' OR v_request_kind<>'teardown' THEN
          RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
           'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_transition'));
        END IF;
      END IF;
    ELSIF v_event_kind='harness.unknown' THEN
      IF v_audit_only OR v_last.event_kind NOT IN ('harness.prepared','harness.dispatched','harness.inverse_started') THEN
        RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
         'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_transition'));
      END IF;
    ELSE
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','invalid_transition'));
    END IF;
  END IF;

  v_entity_seq := v_expected_seq + 1;
  IF (v_payload ? 'run_id') AND NOT v_audit_only THEN
    v_project := true;
    SELECT count(*) INTO v_producer_seq FROM v29_cordis.events e
     WHERE e.entity_type='harness_attempt' AND e.entity_id=v_attempt_id
       AND NOT (e.event_kind IN ('harness.settled','harness.inverse_done','harness.torn_down')
                AND e.payload->>'audit_only'='true');
    v_producer_seq := v_producer_seq + 1;
    v_stream_kind := CASE v_event_kind
      WHEN 'harness.prepared' THEN 'harness.prepared'
      WHEN 'harness.dispatched' THEN 'harness.dispatched'
      WHEN 'harness.settled' THEN 'harness.settled'
      WHEN 'harness.unknown' THEN 'harness.unknown'
      WHEN 'harness.inverse_started' THEN 'harness.inverse'
      WHEN 'harness.inverse_done' THEN 'harness.inverse'
      WHEN 'harness.torn_down' THEN 'harness.teardown'
    END;
  END IF;

  BEGIN
    UPDATE v29_cordis.event_allocator SET next_global_seq=next_global_seq+1
     WHERE singleton=true RETURNING next_global_seq-1 INTO v_global_seq;
    GET DIAGNOSTICS v_allocator_rows=ROW_COUNT;
    SELECT count(*) INTO v_allocator_table_rows FROM v29_cordis.event_allocator;
    IF v_allocator_rows<>1 OR v_allocator_table_rows<>1 OR v_global_seq IS NULL THEN
      RAISE EXCEPTION 'event allocator state' USING ERRCODE='23514';
    END IF;
    v_event_id := gen_random_uuid();
    INSERT INTO v29_cordis.events
      (event_id,global_seq,effect_id,entity_type,entity_id,entity_seq,event_kind,payload,payload_digest)
    VALUES
      (v_event_id,v_global_seq,v_effect_id,'harness_attempt',v_attempt_id,v_entity_seq,
       v_event_kind,v_payload,v_payload_digest);
    IF v_project THEN
      v_project_request := v29_cordis.respond(jsonb_build_object(
        'v',1,
        'global_seq',v_global_seq,
        'run_id',v_payload->>'run_id',
        'stream_id','control:'||(v_payload->>'run_id'),
        'producer_id','harness:'||v_attempt_id::text,
        'producer_seq',v_producer_seq,
        'kind',v_stream_kind,
        'payload_digest',v_payload_digest,
        'payload_ref',NULL,
        'byte_length',0));
      v_project_response := v29_cordis.run_stream_project_entry(v_project_request);
      v_project_json := convert_from(v_project_response,'UTF8')::jsonb;
      IF (v_project_json->>'disposition')<>'committed' THEN
        v_projection_failed := true;
        v_projection_disposition := v_project_json->>'disposition';
        v_projection_reason := v_project_json->>'reason';
        RAISE EXCEPTION 'harness projection rollback' USING ERRCODE='P0001';
      END IF;
    END IF;
  EXCEPTION WHEN SQLSTATE 'P0001' THEN
    IF v_projection_failed THEN
      IF v_projection_disposition='conflict' THEN
        RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','conflict',
         'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','event_conflict'));
      ELSIF v_projection_disposition='gap' THEN
        RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
         'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','sequence_gap'));
      ELSIF v_projection_disposition='sealed' THEN
        RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
         'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,'reason','stream_sealed'));
      ELSE
        RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
         'entity_seq',NULL,'global_seq',NULL,'event_id',NULL,
         'reason',CASE v_projection_reason
           WHEN 'producer_identity_conflict' THEN 'event_conflict'
           WHEN 'producer_sequence_conflict' THEN 'event_conflict'
           WHEN 'producer_payload_conflict' THEN 'event_conflict'
           WHEN 'sequence_gap' THEN 'sequence_gap'
           WHEN 'stream_sealed' THEN 'stream_sealed'
           WHEN 'event_mismatch' THEN 'integrity_error'
           WHEN 'event_not_found' THEN 'integrity_error'
           WHEN 'invalid_request' THEN 'integrity_error'
           WHEN 'invalid_producer_identity' THEN 'integrity_error'
           WHEN 'invalid_stream_identity' THEN 'integrity_error'
           ELSE 'projection_unavailable' END));
      END IF;
    ELSE
      RAISE;
    END IF;
  END;

  RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','committed',
   'entity_seq',v_entity_seq,'global_seq',v_global_seq,'event_id',v_event_id,'reason',NULL));
END $$;
ALTER FUNCTION v29_cordis.harness_event_append(bytea) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.harness_event_append(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.harness_event_append(bytea) TO v29_runtime;
COMMENT ON FUNCTION v29_cordis.harness_event_append(bytea) IS 'Narrow G5H Harness attempt event writer. It takes the shared advisory lock before any row lock, validates the claim/fence, semantic slot, terminal/sealed state and transition, allocates one global_seq, writes one authoritative harness_attempt event, and composes migration 17 entry projection for run-scoped non-audit events. Audit-only completions are events-only.';

CREATE FUNCTION v29_cordis.harness_attempt_fold(attempt_id uuid) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE
  ev v29_cordis.events%ROWTYPE;
  v_prepared jsonb;
  v_has_prepared boolean := false;
  v_operation text;
  v_expected_seq bigint := 1;
  v_state text := 'initial';
  v_ordinary_terminal boolean := false;
  v_terminal_kind text;
  v_outcome text;
  v_cleanup text := 'pending';
  v_late_audit jsonb;
  v_late_audit_count integer := 0;
  v_debt_ids text[] := ARRAY[]::text[];
  v_audit_only boolean;
  v_payload jsonb;
  v_digest text;
  v_kind text;
  v_request_kind text;
  v_field text;
  v_first boolean := true;
BEGIN
  IF attempt_id IS NULL THEN
    RETURN jsonb_build_object('integrity_error',true,'reason','invalid_attempt_id');
  END IF;
  FOR ev IN
    SELECT * FROM v29_cordis.events e
     WHERE e.entity_type='harness_attempt' AND e.entity_id=attempt_id
     ORDER BY e.entity_seq ASC
  LOOP
    IF ev.entity_seq<>v_expected_seq THEN
      RETURN jsonb_build_object('integrity_error',true,'reason','sequence_gap');
    END IF;
    v_expected_seq := v_expected_seq + 1;
    v_kind := ev.event_kind;
    IF v_kind NOT IN ('harness.prepared','harness.dispatched','harness.settled',
      'harness.unknown','harness.inverse_started','harness.inverse_done','harness.torn_down') THEN
      RETURN jsonb_build_object('integrity_error',true,'reason','invalid_event_kind');
    END IF;
    v_payload := ev.payload;
    IF NOT v29_cordis.event_payload_valid(v_kind,v_payload) THEN
      RETURN jsonb_build_object('integrity_error',true,'reason','invalid_payload');
    END IF;
    IF octet_length(convert_to(v29_cordis.canonical_json(v_payload),'UTF8'))>65536 THEN
      RETURN jsonb_build_object('integrity_error',true,'reason','payload_too_large');
    END IF;
    v_digest := encode(sha256(convert_to(v29_cordis.canonical_json(v_payload),'UTF8')),'hex');
    IF v_digest<>ev.payload_digest THEN
      RETURN jsonb_build_object('integrity_error',true,'reason','payload_digest_mismatch');
    END IF;
    IF ev.effect_id IS NULL
     OR (v_payload->>'harness_attempt_id')<>attempt_id::text
     OR (v_payload->>'effect_id')<>ev.effect_id::text
    THEN
      RETURN jsonb_build_object('integrity_error',true,'reason','cross_identity');
    END IF;
    v_audit_only := coalesce((v_payload->>'audit_only')='true',false);
    v_request_kind := v_payload->>'request_kind';
    IF v_first THEN
      IF v_kind<>'harness.prepared' OR ev.entity_seq<>1 THEN
        RETURN jsonb_build_object('integrity_error',true,'reason','invalid_transition');
      END IF;
      v_first := false;
      v_has_prepared := true;
      v_prepared := v_payload;
      v_operation := v_request_kind;
      v_state := 'prepared';
      IF v_operation='dispatch' THEN
        v_cleanup := 'not_applicable';
      ELSE
        v_cleanup := 'pending';
      END IF;
    ELSE
      FOREACH v_field IN ARRAY ARRAY['v','harness_attempt_id','effect_id','request_kind',
        'fiber_id','episode_id','episode_epoch','attempt','fence','binding_digest',
        'request_digest','input_digest','run_id','driving_generation','build_id',
        'external_execution_id','external_obligation_id','origin_effect_id',
        'contribution_id','contribution_seq','pin_id'] LOOP
        IF (v_payload -> v_field) IS DISTINCT FROM (v_prepared -> v_field) THEN
          RETURN jsonb_build_object('integrity_error',true,'reason','cross_identity');
        END IF;
      END LOOP;
      IF (v_payload ? 'inverse_op')
       AND (v_payload -> 'inverse_op') IS DISTINCT FROM (v_prepared -> 'inverse_op') THEN
        RETURN jsonb_build_object('integrity_error',true,'reason','cross_identity');
      END IF;
      IF (v_payload ? 'inverse_digest')
       AND (v_payload -> 'inverse_digest') IS DISTINCT FROM (v_prepared -> 'inverse_digest') THEN
        RETURN jsonb_build_object('integrity_error',true,'reason','cross_identity');
      END IF;
      IF v_kind='harness.prepared' THEN
        RETURN jsonb_build_object('integrity_error',true,'reason','duplicate_slot');
      ELSIF v_kind='harness.dispatched' THEN
        IF v_audit_only OR v_state<>'prepared' OR v_operation NOT IN ('dispatch','teardown') THEN
          RETURN jsonb_build_object('integrity_error',true,'reason','invalid_transition');
        END IF;
        v_state := 'dispatched';
      ELSIF v_kind='harness.inverse_started' THEN
        IF v_audit_only OR v_state<>'prepared' OR v_operation<>'inverse' THEN
          RETURN jsonb_build_object('integrity_error',true,'reason','invalid_transition');
        END IF;
        v_state := 'inverse_started';
      ELSIF v_kind='harness.unknown' THEN
        IF v_audit_only OR v_ordinary_terminal
         OR v_state NOT IN ('prepared','dispatched','inverse_started') THEN
          RETURN jsonb_build_object('integrity_error',true,'reason','invalid_transition');
        END IF;
        v_state := 'unknown';
        v_ordinary_terminal := true;
        v_terminal_kind := 'harness.unknown';
        v_outcome := 'unknown';
        IF v_operation IN ('inverse','teardown') THEN
          v_cleanup := 'unknown';
        END IF;
      ELSIF v_kind IN ('harness.settled','harness.inverse_done','harness.torn_down') THEN
        IF v_audit_only THEN
          IF v_late_audit_count<>0 OR v_state<>'unknown' OR NOT v_ordinary_terminal
           OR v_terminal_kind<>'harness.unknown' THEN
            RETURN jsonb_build_object('integrity_error',true,'reason','invalid_transition');
          END IF;
          IF (v_kind='harness.settled' AND v_operation<>'dispatch')
           OR (v_kind='harness.inverse_done' AND v_operation<>'inverse')
           OR (v_kind='harness.torn_down' AND v_operation<>'teardown') THEN
            RETURN jsonb_build_object('integrity_error',true,'reason','invalid_transition');
          END IF;
          v_late_audit_count := 1;
          v_late_audit := jsonb_build_object(
            'event_kind',ev.event_kind,
            'entity_seq',ev.entity_seq,
            'global_seq',ev.global_seq,
            'event_id',ev.event_id,
            'payload_digest',ev.payload_digest,
            'payload',v_payload);
        ELSE
          IF v_ordinary_terminal THEN
            RETURN jsonb_build_object('integrity_error',true,'reason','terminal_immutable');
          END IF;
          IF v_kind='harness.settled' THEN
            IF v_operation<>'dispatch' OR v_state NOT IN ('prepared','dispatched') THEN
              RETURN jsonb_build_object('integrity_error',true,'reason','invalid_transition');
            END IF;
            v_state := 'completed';
            v_ordinary_terminal := true;
            v_terminal_kind := 'harness.settled';
            v_outcome := v_payload->>'outcome';
            v_cleanup := 'not_applicable';
          ELSIF v_kind='harness.inverse_done' THEN
            IF v_operation<>'inverse' OR v_state<>'inverse_started' THEN
              RETURN jsonb_build_object('integrity_error',true,'reason','invalid_transition');
            END IF;
            v_state := 'completed';
            v_ordinary_terminal := true;
            v_terminal_kind := 'harness.inverse_done';
            v_outcome := v_payload->>'result';
            v_cleanup := v_payload->>'result';
          ELSE
            IF v_operation<>'teardown' OR v_state<>'dispatched' THEN
              RETURN jsonb_build_object('integrity_error',true,'reason','invalid_transition');
            END IF;
            v_state := 'completed';
            v_ordinary_terminal := true;
            v_terminal_kind := 'harness.torn_down';
            v_outcome := v_payload->>'result';
            v_cleanup := v_payload->>'result';
          END IF;
        END IF;
      END IF;
    END IF;
    IF v_payload ? 'debt_id' THEN
      IF NOT (v_payload->>'debt_id' = ANY(v_debt_ids)) THEN
        v_debt_ids := array_append(v_debt_ids,v_payload->>'debt_id');
      END IF;
    END IF;
  END LOOP;
  IF NOT v_has_prepared THEN
    RETURN jsonb_build_object('integrity_error',true,'reason','missing_events');
  END IF;
  RETURN jsonb_build_object(
    'operation',v_operation,
    'execution_state',v_state,
    'outcome',v_outcome,
    'cleanup_result',v_cleanup,
    'debt_ids',to_jsonb(v_debt_ids),
    'last_entity_seq',v_expected_seq - 1,
    'late_audit',v_late_audit);
END $$;
ALTER FUNCTION v29_cordis.harness_attempt_fold(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.harness_attempt_fold(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.harness_attempt_fold(uuid) TO v29_runtime;
COMMENT ON FUNCTION v29_cordis.harness_attempt_fold(uuid) IS 'Read-only Harness attempt fold. It validates entity_seq continuity, frozen identity, legal transitions, terminal immutability and at most one late audit; it returns integrity_error instead of guessing.';
-- v29-migration-step-end: 0018_cordis_harness_attempts
