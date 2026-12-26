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
-- v29-migration-step-end: 0018_cordis_harness_attempts
