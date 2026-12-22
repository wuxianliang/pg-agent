-- v29-migration-step: 0011_exec_new_attempt_policy
-- V29 GC-05 additive migration 11: durable, explicit new-attempt authorization.
--
-- The policy surface is internal to the exec service.  It does not widen the
-- frozen owner callback wire, the process frame, contract v2, or any legacy G3
-- object.  A commit admits one proposed physical retry only after binding the
-- original ProcessDescriptorV1 bytes/digest, a digest-bound peer-dedup binding,
-- exact prior/next invoke frames, and the durable trusted known_not_sent facts.
-- Successful admissions are replayable receipts; every refusal is zero-write.

CREATE TABLE v29_exec.new_attempt_authorizations (
  principal text NOT NULL,
  request_key text NOT NULL,
  method text NOT NULL,
  payload_digest text NOT NULL,
  authorization_id uuid NOT NULL,
  execution_id text NOT NULL,
  prior_attempt integer NOT NULL,
  next_attempt integer NOT NULL,
  next_record jsonb NOT NULL,
  next_record_digest text NOT NULL,
  prior_input_bytes_sha256 text NOT NULL,
  next_input_bytes_sha256 text NOT NULL,
  descriptor_digest text NOT NULL,
  peer_dedup_binding jsonb NOT NULL,
  wire_key_field text NOT NULL,
  wire_key_sha256 text NOT NULL,
  state text NOT NULL,
  receipt jsonb NOT NULL,
  replay_response bytea NOT NULL,
  issued_at_ms bigint NOT NULL,
  consumed_at_ms bigint,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT new_attempt_authorizations_pkey PRIMARY KEY (principal, request_key),
  CONSTRAINT new_attempt_authorizations_authorization_unique UNIQUE (authorization_id),
  CONSTRAINT new_attempt_authorizations_next_unique UNIQUE (execution_id, next_attempt),
  CONSTRAINT new_attempt_authorizations_prior_fk FOREIGN KEY (execution_id, prior_attempt)
    REFERENCES v29_exec.execution_records (execution_id, attempt)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT new_attempt_authorizations_principal_nonempty CHECK (principal ~ '[^[:space:]]'),
  CONSTRAINT new_attempt_authorizations_key_nonempty CHECK (request_key ~ '[^[:space:]]'),
  CONSTRAINT new_attempt_authorizations_method_closed CHECK (method = 'commit'),
  CONSTRAINT new_attempt_authorizations_payload_digest_hex CHECK (payload_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT new_attempt_authorizations_attempts_positive CHECK (prior_attempt >= 1 AND next_attempt >= 2),
  CONSTRAINT new_attempt_authorizations_attempt_order CHECK (next_attempt = prior_attempt + 1),
  CONSTRAINT new_attempt_authorizations_next_record_object CHECK (jsonb_typeof(next_record) = 'object'),
  CONSTRAINT new_attempt_authorizations_record_digest_hex CHECK (next_record_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT new_attempt_authorizations_input_digests_hex CHECK (
    prior_input_bytes_sha256 ~ '^[0-9a-f]{64}$' AND next_input_bytes_sha256 ~ '^[0-9a-f]{64}$'),
  CONSTRAINT new_attempt_authorizations_descriptor_digest_hex CHECK (descriptor_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT new_attempt_authorizations_binding_object CHECK (jsonb_typeof(peer_dedup_binding) = 'object'),
  CONSTRAINT new_attempt_authorizations_wire_key_field_nonempty CHECK (wire_key_field ~ '[^[:space:]]'),
  CONSTRAINT new_attempt_authorizations_wire_key_digest_hex CHECK (wire_key_sha256 ~ '^[0-9a-f]{64}$'),
  CONSTRAINT new_attempt_authorizations_state_closed CHECK (state IN ('issued', 'consumed')),
  CONSTRAINT new_attempt_authorizations_receipt_object CHECK (jsonb_typeof(receipt) = 'object'),
  CONSTRAINT new_attempt_authorizations_times_nonnegative CHECK (
    issued_at_ms >= 0 AND (consumed_at_ms IS NULL OR consumed_at_ms >= 0)),
  CONSTRAINT new_attempt_authorizations_consumption_shape CHECK (
    (state = 'issued' AND consumed_at_ms IS NULL) OR (state = 'consumed' AND consumed_at_ms IS NOT NULL))
);

ALTER TABLE v29_exec.new_attempt_authorizations OWNER TO v29_exec_owner;
COMMENT ON TABLE v29_exec.new_attempt_authorizations IS 'Durable internal authorization receipts for explicit policy-approved physical retry attempts. Wire bytes and wire-key bytes are never stored; only exact canonical record facts and digests are retained.';
REVOKE ALL ON TABLE v29_exec.new_attempt_authorizations FROM PUBLIC;
CREATE INDEX new_attempt_authorizations_state_idx
  ON v29_exec.new_attempt_authorizations (execution_id, state, next_attempt);

CREATE FUNCTION v29_exec.jsonb_exact_keys_v1(payload jsonb, expected text[])
RETURNS boolean
LANGUAGE sql IMMUTABLE
SET search_path = pg_catalog, pg_temp
AS $$
  SELECT jsonb_typeof(payload) = 'object'
     AND (SELECT count(*) FROM jsonb_object_keys(payload)) = cardinality(expected)
     AND NOT EXISTS (
           SELECT 1 FROM jsonb_object_keys(payload) AS item(key)
            WHERE NOT (item.key = ANY(expected)))
$$;

ALTER FUNCTION v29_exec.jsonb_exact_keys_v1(jsonb, text[]) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.jsonb_exact_keys_v1(jsonb, text[]) FROM PUBLIC;

CREATE FUNCTION v29_exec.jsonb_nonnegative_integer_v1(value jsonb)
RETURNS boolean
LANGUAGE sql IMMUTABLE
SET search_path = pg_catalog, pg_temp
AS $$
  SELECT jsonb_typeof(value) = 'number'
     AND (value #>> '{}')::numeric >= 0
     AND (value #>> '{}')::numeric = floor((value #>> '{}')::numeric)
$$;

ALTER FUNCTION v29_exec.jsonb_nonnegative_integer_v1(jsonb) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.jsonb_nonnegative_integer_v1(jsonb) FROM PUBLIC;

CREATE FUNCTION v29_exec.process_descriptor_error_v1(descriptor jsonb)
RETURNS text
LANGUAGE plpgsql IMMUTABLE
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
  args_schema jsonb;
  properties jsonb;
  required jsonb;
  limits jsonb;
  resource jsonb;
  retry jsonb;
  env_entry record;
  required_key text;
  path_value text;
  required_count integer;
  required_distinct integer;
BEGIN
  IF jsonb_typeof(descriptor) IS DISTINCT FROM 'object'
     OR NOT v29_exec.jsonb_exact_keys_v1(descriptor, ARRAY[
       'approval_id', 'args_schema', 'artifact_mode', 'artifact_path', 'argv0', 'cwd',
       'env', 'limits', 'profile', 'resource', 'retry_policy', 'schema_version', 'tool']) THEN
    RETURN 'descriptor object key closure mismatch';
  END IF;
  IF descriptor->>'schema_version' IS DISTINCT FROM 'v25-process-descriptor-v1'
     OR descriptor->>'profile' IS DISTINCT FROM 'v25-process-invoke-v1' THEN
    RETURN 'descriptor schema or profile constant mismatch';
  END IF;
  IF descriptor->>'artifact_mode' NOT IN ('script', 'executable') THEN
    RETURN 'descriptor artifact_mode is outside the closed enum';
  END IF;
  IF descriptor->>'approval_id' IS NULL
     OR octet_length(convert_to(descriptor->>'approval_id', 'UTF8')) NOT BETWEEN 1 AND 128
     OR descriptor->>'approval_id' ~ '[[:cntrl:]]' THEN
    RETURN 'descriptor approval_id is invalid';
  END IF;
  IF descriptor->>'tool' IS NULL
     OR descriptor->>'tool' !~ '^[a-z][a-z0-9_.-]{0,127}$'
     OR descriptor->>'tool' = 'agent.spawn' THEN
    RETURN 'descriptor tool is invalid';
  END IF;
  FOREACH path_value IN ARRAY ARRAY[
    descriptor->>'argv0', descriptor->>'artifact_path', descriptor->>'cwd'] LOOP
    IF path_value IS NULL OR path_value = '' OR path_value !~ '^/'
       OR EXISTS (
         SELECT 1 FROM unnest(string_to_array(path_value, '/')) AS component(part)
          WHERE component.part IN ('.', '..')) THEN
      RETURN 'descriptor path is not an absolute canonical POSIX path';
    END IF;
  END LOOP;

  IF jsonb_typeof(descriptor->'env') IS DISTINCT FROM 'object' THEN
    RETURN 'descriptor env must be an object';
  END IF;
  FOR env_entry IN SELECT item.key, item.value FROM jsonb_each(descriptor->'env') AS item LOOP
    IF env_entry.key = '' OR position('=' IN env_entry.key) <> 0
       OR jsonb_typeof(env_entry.value) IS DISTINCT FROM 'string'
       OR upper(env_entry.key) ~ '^(PG|LD_|DYLD_)'
       OR upper(env_entry.key) IN ('NODE_OPTIONS', 'BASH_ENV', 'ENV', 'PYTHONINSPECT')
       OR upper(env_entry.key) ~ '(KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|AUTH|OPENAI|DEEPSEEK|ANTHROPIC|GEMINI|COHERE|MISTRAL|OPENROUTER|STEPFUN|MOONSHOT|KIMI)' THEN
      RETURN 'descriptor env entry is forbidden by the process profile';
    END IF;
  END LOOP;

  limits := descriptor->'limits';
  IF jsonb_typeof(limits) IS DISTINCT FROM 'object'
     OR NOT v29_exec.jsonb_exact_keys_v1(limits, ARRAY[
       'cleanup_margin_ms', 'max_action_deadline_ms', 'stderr_bytes', 'stdout_bytes', 'timeout_ms'])
     OR NOT v29_exec.jsonb_nonnegative_integer_v1(limits->'cleanup_margin_ms')
     OR NOT v29_exec.jsonb_nonnegative_integer_v1(limits->'max_action_deadline_ms')
     OR NOT v29_exec.jsonb_nonnegative_integer_v1(limits->'stderr_bytes')
     OR NOT v29_exec.jsonb_nonnegative_integer_v1(limits->'stdout_bytes')
     OR NOT v29_exec.jsonb_nonnegative_integer_v1(limits->'timeout_ms')
     OR (limits->>'max_action_deadline_ms')::numeric = 0
     OR (limits->>'stderr_bytes')::numeric = 0
     OR (limits->>'stdout_bytes')::numeric = 0
     OR (limits->>'timeout_ms')::numeric = 0 THEN
    RETURN 'descriptor limits closure or integer bounds are invalid';
  END IF;

  resource := descriptor->'resource';
  IF jsonb_typeof(resource) IS DISTINCT FROM 'object'
     OR NOT v29_exec.jsonb_exact_keys_v1(resource, ARRAY['fd_policy', 'process_group'])
     OR resource->>'fd_policy' IS DISTINCT FROM 'stdio_only'
     OR resource->>'process_group' IS DISTINCT FROM 'new' THEN
    RETURN 'descriptor resource closure mismatch';
  END IF;

  retry := descriptor->'retry_policy';
  IF jsonb_typeof(retry) IS DISTINCT FROM 'object'
     OR NOT v29_exec.jsonb_exact_keys_v1(retry, ARRAY['automatic_retry', 'new_attempt', 'schema_version'])
     OR retry->>'schema_version' IS DISTINCT FROM 'v25-retry-policy-v1'
     OR retry->>'automatic_retry' IS DISTINCT FROM 'forbidden'
     OR retry->>'new_attempt' IS DISTINCT FROM 'requires_new_policy_commit' THEN
    RETURN 'descriptor retry_policy is not the closed v1 no-retry declaration';
  END IF;

  args_schema := descriptor->'args_schema';
  IF jsonb_typeof(args_schema) IS DISTINCT FROM 'object'
     OR NOT v29_exec.jsonb_exact_keys_v1(args_schema, ARRAY['properties', 'required', 'schema_version'])
     OR args_schema->>'schema_version' IS DISTINCT FROM 'v25-args-schema-v1' THEN
    RETURN 'descriptor args_schema closure mismatch';
  END IF;
  properties := args_schema->'properties';
  required := args_schema->'required';
  IF jsonb_typeof(properties) IS DISTINCT FROM 'object'
     OR jsonb_typeof(required) IS DISTINCT FROM 'array'
     OR NOT (properties ? 'input') THEN
    RETURN 'descriptor args_schema properties/required shape is invalid';
  END IF;
  IF EXISTS (
       SELECT 1 FROM jsonb_each(properties) AS item(key, value)
        WHERE item.key = '' OR jsonb_typeof(item.value) IS DISTINCT FROM 'string'
           OR item.value #>> '{}' NOT IN ('any', 'object', 'array', 'string', 'integer', 'boolean', 'null')) THEN
    RETURN 'descriptor args_schema properties use a non-closed type';
  END IF;
  SELECT count(*), count(DISTINCT item.value)
    INTO required_count, required_distinct
    FROM jsonb_array_elements_text(required) AS item(value);
  IF required_count <> required_distinct THEN
    RETURN 'descriptor args_schema required keys are not unique';
  END IF;
  FOR required_key IN SELECT item.value FROM jsonb_array_elements_text(required) AS item(value) LOOP
    IF required_key = '' OR NOT (properties ? required_key) THEN
      RETURN 'descriptor args_schema required key is missing from properties';
    END IF;
  END LOOP;
  IF NOT EXISTS (
       SELECT 1 FROM jsonb_array_elements_text(required) AS item(value)
        WHERE item.value = 'input') THEN
    RETURN 'descriptor args_schema required keys must contain input';
  END IF;
  RETURN NULL;
END $$;

ALTER FUNCTION v29_exec.process_descriptor_error_v1(jsonb) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.process_descriptor_error_v1(jsonb) FROM PUBLIC;

CREATE FUNCTION v29_exec.args_schema_error_v1(args_schema jsonb, args jsonb)
RETURNS text
LANGUAGE plpgsql IMMUTABLE
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
  properties jsonb := args_schema->'properties';
  arg_entry record;
  required_key text;
  type_name text;
  actual_type text;
BEGIN
  IF jsonb_typeof(args) IS DISTINCT FROM 'object' THEN
    RETURN 'invoke args must be an object';
  END IF;
  FOR arg_entry IN SELECT item.key, item.value FROM jsonb_each(args) AS item LOOP
    IF NOT (properties ? arg_entry.key) THEN
      RETURN 'invoke args contain a key not declared by the descriptor';
    END IF;
    type_name := properties->>arg_entry.key;
    actual_type := jsonb_typeof(arg_entry.value);
    IF type_name = 'object' AND actual_type <> 'object' THEN
      RETURN 'invoke args value does not match descriptor type object';
    ELSIF type_name = 'array' AND actual_type <> 'array' THEN
      RETURN 'invoke args value does not match descriptor type array';
    ELSIF type_name = 'string' AND actual_type <> 'string' THEN
      RETURN 'invoke args value does not match descriptor type string';
    ELSIF type_name = 'boolean' AND actual_type <> 'boolean' THEN
      RETURN 'invoke args value does not match descriptor type boolean';
    ELSIF type_name = 'null' AND actual_type <> 'null' THEN
      RETURN 'invoke args value does not match descriptor type null';
    ELSIF type_name = 'integer' THEN
      IF actual_type <> 'number'
         OR (arg_entry.value #>> '{}')::numeric <> floor((arg_entry.value #>> '{}')::numeric) THEN
        RETURN 'invoke args value does not match descriptor type integer';
      END IF;
    ELSIF type_name NOT IN ('any', 'object', 'array', 'string', 'integer', 'boolean', 'null') THEN
      RETURN 'descriptor args_schema type is outside the closed enum';
    END IF;
  END LOOP;
  FOR required_key IN SELECT item.value FROM jsonb_array_elements_text(args_schema->'required') AS item(value) LOOP
    IF NOT (args ? required_key) THEN
      RETURN 'invoke args missing a required descriptor key';
    END IF;
  END LOOP;
  RETURN NULL;
END $$;

ALTER FUNCTION v29_exec.args_schema_error_v1(jsonb, jsonb) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.args_schema_error_v1(jsonb, jsonb) FROM PUBLIC;

CREATE FUNCTION v29_exec.invoke_wire_error_v1(wire jsonb, descriptor jsonb, expected_reservation text)
RETURNS text
LANGUAGE plpgsql IMMUTABLE
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
  -- This is the frozen v25-process-invoke-v1 frame profile.  Its line-json
  -- scalar is v=2; migration 11 does not add acquire/inspect or any new key.
  IF jsonb_typeof(wire) IS DISTINCT FROM 'object'
     OR NOT v29_exec.jsonb_exact_keys_v1(wire, ARRAY['args', 'operation', 'reservation', 'tool', 'v']) THEN
    RETURN 'invoke frame key closure mismatch';
  END IF;
  IF jsonb_typeof(wire->'v') IS DISTINCT FROM 'number'
     OR (wire->>'v')::numeric <> 2 THEN
    RETURN 'invoke frame v has wrong constant value';
  END IF;
  IF wire->>'operation' IS DISTINCT FROM 'invoke' THEN
    RETURN 'invoke frame operation has wrong constant value';
  END IF;
  IF wire->>'reservation' IS DISTINCT FROM expected_reservation
     OR wire->>'reservation' !~ '^[A-Za-z0-9][A-Za-z0-9._:@-]{0,255}$' THEN
    RETURN 'invoke frame reservation is not the exact attempt reservation';
  END IF;
  IF wire->>'tool' IS DISTINCT FROM descriptor->>'tool'
     OR wire->>'tool' !~ '^[a-z][a-z0-9_.-]{0,127}$'
     OR wire->>'tool' = 'agent.spawn' THEN
    RETURN 'invoke frame tool does not match the approved descriptor';
  END IF;
  RETURN v29_exec.args_schema_error_v1(descriptor->'args_schema', wire->'args');
END $$;

ALTER FUNCTION v29_exec.invoke_wire_error_v1(jsonb, jsonb, text) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.invoke_wire_error_v1(jsonb, jsonb, text) FROM PUBLIC;

CREATE FUNCTION v29_exec.process_wire_bytes_v1(wire jsonb)
RETURNS bytea
LANGUAGE sql IMMUTABLE
SET search_path = v29_exec, pg_catalog, pg_temp
AS $$
  SELECT convert_to(v29_exec.canonical_text_v2(wire), 'UTF8') || '\x0a'::bytea
$$;

ALTER FUNCTION v29_exec.process_wire_bytes_v1(jsonb) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.process_wire_bytes_v1(jsonb) FROM PUBLIC;

CREATE FUNCTION v29_exec.process_input_digest_v1(wire jsonb)
RETURNS text
LANGUAGE sql IMMUTABLE
SET search_path = v29_exec, pg_catalog, pg_temp
AS $$
  SELECT encode(sha256(
    convert_to('v25.input.v1', 'UTF8') || '\x00'::bytea || v29_exec.process_wire_bytes_v1(wire)), 'hex')
$$;

ALTER FUNCTION v29_exec.process_input_digest_v1(jsonb) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.process_input_digest_v1(jsonb) FROM PUBLIC;

CREATE FUNCTION v29_exec.process_wire_sha256_v1(wire jsonb)
RETURNS text
LANGUAGE sql IMMUTABLE
SET search_path = v29_exec, pg_catalog, pg_temp
AS $$
  SELECT encode(sha256(v29_exec.process_wire_bytes_v1(wire)), 'hex')
$$;

ALTER FUNCTION v29_exec.process_wire_sha256_v1(jsonb) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.process_wire_sha256_v1(jsonb) FROM PUBLIC;

CREATE FUNCTION v29_exec.process_descriptor_digest_v1(descriptor jsonb)
RETURNS text
LANGUAGE sql IMMUTABLE
SET search_path = v29_exec, pg_catalog, pg_temp
AS $$
  SELECT encode(sha256(
    convert_to('v25.process.descriptor.v1', 'UTF8') || '\x00'::bytea ||
    convert_to(v29_exec.canonical_text_v2(descriptor), 'UTF8')), 'hex')
$$;

ALTER FUNCTION v29_exec.process_descriptor_digest_v1(jsonb) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.process_descriptor_digest_v1(jsonb) FROM PUBLIC;

CREATE FUNCTION v29_exec.new_attempt_record_digest_v1(record jsonb)
RETURNS text
LANGUAGE sql IMMUTABLE
SET search_path = v29_exec, pg_catalog, pg_temp
AS $$
  SELECT encode(sha256(
    convert_to('v25.ticket.v1', 'UTF8') || '\x00'::bytea ||
    convert_to(v29_exec.canonical_text_v2(record), 'UTF8')), 'hex')
$$;

ALTER FUNCTION v29_exec.new_attempt_record_digest_v1(jsonb) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.new_attempt_record_digest_v1(jsonb) FROM PUBLIC;

CREATE FUNCTION v29_exec.new_attempt_record_error_v1(record jsonb, expected_execution_id text, expected_attempt integer)
RETURNS text
LANGUAGE plpgsql IMMUTABLE
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
  artifact jsonb;
  retry jsonb;
BEGIN
  IF jsonb_typeof(record) IS DISTINCT FROM 'object'
     OR NOT v29_exec.jsonb_exact_keys_v1(record, ARRAY[
       'artifact_ref', 'attempt', 'budget', 'deadline', 'execution_id', 'idempotency_key',
       'input_bytes_sha256', 'original_fence', 'original_owner', 'retry_policy']) THEN
    RETURN 'execution record key closure mismatch';
  END IF;
  IF record->>'execution_id' IS DISTINCT FROM expected_execution_id
     OR jsonb_typeof(record->'attempt') IS DISTINCT FROM 'number'
     OR (record->>'attempt')::integer <> expected_attempt THEN
    RETURN 'execution record identity or attempt mismatch';
  END IF;
  IF record->>'idempotency_key' !~ '[^[:space:]]'
     OR record->>'original_fence' !~ '[^[:space:]]'
     OR record->>'original_owner' !~ '[^[:space:]]'
     OR record->>'input_bytes_sha256' !~ '^[0-9a-f]{64}$' THEN
    RETURN 'execution record identity fields are invalid';
  END IF;
  artifact := record->'artifact_ref';
  IF jsonb_typeof(artifact) IS DISTINCT FROM 'object'
     OR NOT v29_exec.jsonb_exact_keys_v1(artifact, ARRAY[
       'approval_id', 'artifact_digest', 'artifact_mode', 'descriptor_digest', 'runtime_digest'])
     OR artifact->>'artifact_digest' !~ '^[0-9a-f]{64}$'
     OR artifact->>'runtime_digest' !~ '^[0-9a-f]{64}$'
     OR artifact->>'descriptor_digest' !~ '^[0-9a-f]{64}$'
     OR artifact->>'artifact_mode' NOT IN ('script', 'executable')
     OR artifact->>'approval_id' !~ '[^[:space:]]' THEN
    RETURN 'execution record artifact binding is invalid';
  END IF;
  IF jsonb_typeof(record->'budget') IS DISTINCT FROM 'object'
     OR jsonb_typeof(record->'deadline') IS DISTINCT FROM 'object' THEN
    RETURN 'execution record budget/deadline must be objects';
  END IF;
  retry := record->'retry_policy';
  IF jsonb_typeof(retry) IS DISTINCT FROM 'object'
     OR NOT v29_exec.jsonb_exact_keys_v1(retry, ARRAY['automatic_retry', 'new_attempt', 'schema_version'])
     OR retry->>'schema_version' IS DISTINCT FROM 'v25-retry-policy-v1'
     OR retry->>'automatic_retry' IS DISTINCT FROM 'forbidden'
     OR retry->>'new_attempt' IS DISTINCT FROM 'requires_new_policy_commit' THEN
    RETURN 'execution record retry policy is not closed v1';
  END IF;
  RETURN NULL;
END $$;

ALTER FUNCTION v29_exec.new_attempt_record_error_v1(jsonb, text, integer) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.new_attempt_record_error_v1(jsonb, text, integer) FROM PUBLIC;

CREATE FUNCTION v29_exec.new_attempt_policy_response(p_disposition text, p_authorization jsonb, p_receipt jsonb, p_error jsonb)
RETURNS bytea
LANGUAGE sql IMMUTABLE
SET search_path = v29_exec, pg_catalog, pg_temp
AS $$
  SELECT convert_to(v29_exec.canonical_text_v2(jsonb_build_object(
    'v', 1,
    'ok', p_error IS NULL,
    'disposition', p_disposition,
    'error', coalesce(p_error, 'null'::jsonb),
    'authorization', coalesce(p_authorization, 'null'::jsonb),
    'receipt', coalesce(p_receipt, 'null'::jsonb)
  )), 'UTF8')
$$;

ALTER FUNCTION v29_exec.new_attempt_policy_response(text, jsonb, jsonb, jsonb) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.new_attempt_policy_response(text, jsonb, jsonb, jsonb) FROM PUBLIC;

CREATE FUNCTION v29_exec.new_attempt_policy_apply(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, pg_catalog
AS $$
DECLARE
  request jsonb;
  payload jsonb;
  descriptor jsonb;
  binding jsonb;
  args_schema jsonb;
  prior_wire jsonb;
  next_wire jsonb;
  next_record jsonb;
  artifact jsonb;
  v_principal text;
  v_request_key text;
  digest text;
  strict_error text;
  validation_error text;
  stored record;
  duplicate_auth record;
  prior_row record;
  v_execution_id text;
  v_prior_attempt integer;
  v_next_attempt integer;
  wire_key_field text;
  prior_key_text text;
  next_key_text text;
  descriptor_digest text;
  prior_input_digest text;
  next_input_digest text;
  prior_wire_sha text;
  next_record_digest text;
  boundary_count integer;
  restore_epoch_count integer;
  discontinuous_owner_count integer;
  visible_evidence_count integer;
  compatible_evidence_count integer;
  unreadable_evidence_count integer;
  authorization_id uuid;
  now_ms bigint;
  auth_document jsonb;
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
  EXCEPTION WHEN others THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'malformed_json');
  END;

  IF jsonb_typeof(request) IS DISTINCT FROM 'object'
     OR NOT v29_exec.jsonb_exact_keys_v1(request, ARRAY['schema', 'v', 'principal', 'request_key', 'method', 'payload'])
     OR request->>'schema' IS DISTINCT FROM 'v29-new-attempt-policy/v1'
     OR request->>'method' IS DISTINCT FROM 'commit'
     OR jsonb_typeof(request->'payload') IS DISTINCT FROM 'object' THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'new-attempt policy envelope rejected');
  END IF;
  IF jsonb_typeof(request->'v') IS DISTINCT FROM 'number' THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'v must be integer 1');
  END IF;
  IF (request->>'v')::numeric <> 1 THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'v must be integer 1');
  END IF;
  IF request->>'principal' IS NULL OR request->>'principal' !~ '[^[:space:]]' THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'principal required');
  END IF;
  v_principal := session_user;
  v_request_key := request->>'request_key';
  IF v_request_key IS NULL OR v_request_key !~ '[^[:space:]]' THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'request_key required');
  END IF;
  payload := request->'payload';
  digest := v29_exec.payload_digest_v2(payload);

  PERFORM pg_advisory_xact_lock(hashtextextended(v_principal || chr(31) || v_request_key, 829051003));
  SELECT * INTO stored
    FROM v29_exec.new_attempt_authorizations
   WHERE principal = v_principal AND request_key = v_request_key
   FOR UPDATE;
  IF FOUND THEN
    IF stored.payload_digest <> digest OR stored.method <> 'commit' THEN
      RETURN v29_exec.new_attempt_policy_response('conflict', NULL, NULL,
        v29_exec.error_v2('request_conflict', 'request_key reused with a different payload'));
    END IF;
    RETURN stored.replay_response;
  END IF;

  IF NOT v29_exec.jsonb_exact_keys_v1(payload, ARRAY[
       'descriptor', 'execution_id', 'next_attempt', 'next_record', 'next_wire',
       'peer_dedup_binding', 'policy_commit', 'prior_attempt', 'prior_wire']) THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'new-attempt policy payload key closure mismatch');
  END IF;
  IF payload->>'execution_id' IS NULL OR payload->>'execution_id' !~ '[^[:space:]]' THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'execution_id required');
  END IF;
  v_execution_id := payload->>'execution_id';
  IF jsonb_typeof(payload->'prior_attempt') IS DISTINCT FROM 'number'
     OR jsonb_typeof(payload->'next_attempt') IS DISTINCT FROM 'number' THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'attempt ordinals must be integers');
  END IF;
  v_prior_attempt := (payload->>'prior_attempt')::integer;
  v_next_attempt := (payload->>'next_attempt')::integer;
  IF v_prior_attempt < 1 OR v_next_attempt <> v_prior_attempt + 1 THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'next_attempt must be the immediate successor of prior_attempt');
  END IF;
  IF jsonb_typeof(payload->'policy_commit') IS DISTINCT FROM 'boolean'
     OR (payload->>'policy_commit')::boolean IS NOT TRUE THEN
    RETURN v29_exec.refusal_v2('policy_commit_required', 'explicit policy commit is required');
  END IF;

  PERFORM pg_advisory_xact_lock(hashtextextended('v29-new-attempt:' || v_execution_id, 829051004));
  SELECT dup.* INTO duplicate_auth
    FROM v29_exec.new_attempt_authorizations AS dup
   WHERE dup.execution_id = v_execution_id
     AND dup.next_attempt = v_next_attempt;
  IF FOUND THEN
    RETURN v29_exec.new_attempt_policy_response('conflict', NULL, NULL,
      v29_exec.error_v2('authorization_conflict', 'a new-attempt authorization already exists for this attempt'));
  END IF;

  descriptor := payload->'descriptor';
  validation_error := v29_exec.process_descriptor_error_v1(descriptor);
  IF validation_error IS NOT NULL THEN
    RETURN v29_exec.refusal_v2('invalid_args', validation_error);
  END IF;
  descriptor_digest := v29_exec.process_descriptor_digest_v1(descriptor);
  args_schema := descriptor->'args_schema';

  binding := payload->'peer_dedup_binding';
  IF jsonb_typeof(binding) IS DISTINCT FROM 'object'
     OR NOT v29_exec.jsonb_exact_keys_v1(binding, ARRAY[
       'descriptor_digest', 'peer_promise', 'schema_version', 'wire_key_field']) THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'peer-dedup binding key closure mismatch');
  END IF;
  IF binding->>'schema_version' IS DISTINCT FROM 'v29-peer-dedup-descriptor-binding-v1' THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'peer-dedup binding schema mismatch');
  END IF;
  IF binding->>'descriptor_digest' !~ '^[0-9a-f]{64}$'
     OR binding->>'descriptor_digest' <> descriptor_digest THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'peer-dedup binding does not match exact descriptor bytes/digest');
  END IF;
  IF binding->>'peer_promise' IS DISTINCT FROM 'same_key_non_repetition' THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'peer promise is outside the closed enum');
  END IF;
  wire_key_field := binding->>'wire_key_field';
  IF wire_key_field IS NULL OR wire_key_field = '' THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'wire_key_field required');
  END IF;
  IF wire_key_field <> 'reservation' THEN
    IF NOT EXISTS (
         SELECT 1 FROM jsonb_array_elements_text(args_schema->'required') AS item(value)
          WHERE item.value = wire_key_field)
       OR (args_schema->'properties'->>wire_key_field) IS DISTINCT FROM 'string' THEN
      RETURN v29_exec.refusal_v2('invalid_args', 'wire_key_field must be reservation or a required string descriptor arg');
    END IF;
  END IF;

  next_record := payload->'next_record';
  validation_error := v29_exec.new_attempt_record_error_v1(next_record, v_execution_id, v_next_attempt);
  IF validation_error IS NOT NULL THEN
    RETURN v29_exec.refusal_v2('invalid_args', validation_error);
  END IF;
  artifact := next_record->'artifact_ref';
  IF artifact->>'descriptor_digest' <> descriptor_digest
     OR artifact->>'artifact_mode' IS DISTINCT FROM descriptor->>'artifact_mode'
     OR artifact->>'approval_id' IS DISTINCT FROM descriptor->>'approval_id'
     OR next_record->'retry_policy' <> descriptor->'retry_policy' THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'record artifact binding does not match the approved descriptor');
  END IF;
  next_record_digest := v29_exec.new_attempt_record_digest_v1(next_record);

  prior_wire := payload->'prior_wire';
  next_wire := payload->'next_wire';
  validation_error := v29_exec.invoke_wire_error_v1(
    prior_wire, descriptor, 'v25:' || v_execution_id || ':' || v_prior_attempt::text);
  IF validation_error IS NOT NULL THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'prior wire rejected: ' || validation_error);
  END IF;
  validation_error := v29_exec.invoke_wire_error_v1(
    next_wire, descriptor, 'v25:' || v_execution_id || ':' || v_next_attempt::text);
  IF validation_error IS NOT NULL THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'next wire rejected: ' || validation_error);
  END IF;
  prior_input_digest := v29_exec.process_input_digest_v1(prior_wire);
  next_input_digest := v29_exec.process_input_digest_v1(next_wire);
  prior_wire_sha := v29_exec.process_wire_sha256_v1(prior_wire);
  IF next_input_digest IS DISTINCT FROM next_record->>'input_bytes_sha256' THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'next wire sha does not match next record input_bytes_sha256');
  END IF;
  IF v29_exec.canonical_text_v2(prior_wire->'args') <> v29_exec.canonical_text_v2(next_wire->'args') THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'prior/next args canonical bytes differ');
  END IF;

  SELECT * INTO prior_row
    FROM v29_exec.execution_records
   WHERE execution_records.execution_id = v_execution_id
     AND execution_records.attempt = v_prior_attempt
   FOR UPDATE;
  IF NOT FOUND THEN
    RETURN v29_exec.refusal_v2('invalid_state', 'prior attempt is absent');
  END IF;
  IF prior_row.input_bytes_sha256 <> prior_input_digest THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'prior wire sha does not match prior record input_bytes_sha256');
  END IF;
  IF prior_row.core_state IS DISTINCT FROM 'SETTLED'
     OR prior_row.outcome IS DISTINCT FROM 'known_not_sent' THEN
    RETURN v29_exec.refusal_v2('invalid_state', 'prior attempt is not SETTLED known_not_sent');
  END IF;

  SELECT count(*) INTO boundary_count
    FROM v29_exec.dispatch_boundaries
   WHERE dispatch_boundaries.execution_id = v_execution_id
     AND dispatch_boundaries.attempt = v_prior_attempt;
  IF boundary_count <> 0 THEN
    RETURN v29_exec.refusal_v2('invalid_state', 'prior attempt has a dispatch boundary');
  END IF;

  SELECT count(*) FILTER (WHERE evidence_index.visibility = 'visible'),
         count(*) FILTER (WHERE evidence_index.visibility <> 'visible'),
         count(*) FILTER (WHERE evidence_index.visibility = 'visible'
                          AND evidence_index.observation = 'known_not_sent'
                          AND evidence_index.boundary_id IS NULL
                          AND evidence_index.idempotency_key = prior_row.idempotency_key
                          AND evidence_index.original_fence = prior_row.original_fence
                          AND evidence_index.current_fence = prior_row.original_fence
                          AND evidence_index.ticket_digest = prior_row.ticket_digest
                          AND evidence_index.artifact_digest = prior_row.artifact_digest
                          AND evidence_index.runtime_digest = prior_row.runtime_digest
                          AND evidence_index.wire_sha256 = prior_wire_sha)
    INTO visible_evidence_count, unreadable_evidence_count, compatible_evidence_count
    FROM v29_exec.evidence_index
   WHERE evidence_index.execution_id = v_execution_id
     AND evidence_index.attempt = v_prior_attempt;
  IF unreadable_evidence_count <> 0 THEN
    RETURN v29_exec.refusal_v2('invalid_state', 'prior evidence is unreadable or ambiguous');
  END IF;
  IF compatible_evidence_count = 0 THEN
    RETURN v29_exec.refusal_v2('invalid_state', 'trusted visible known_not_sent evidence is missing');
  END IF;
  IF visible_evidence_count <> compatible_evidence_count THEN
    RETURN v29_exec.refusal_v2('invalid_state', 'prior evidence is contradictory or not artifact-bound');
  END IF;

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
  IF restore_epoch_count <> 0 OR discontinuous_owner_count <> 0 THEN
    RETURN v29_exec.refusal_v2('invalid_state', 'restore or owner-generation ambiguity prevents retry admission');
  END IF;

  IF next_record->>'idempotency_key' IS DISTINCT FROM prior_row.idempotency_key
     OR next_record->>'original_fence' IS DISTINCT FROM prior_row.original_fence
     OR next_record->>'original_owner' IS DISTINCT FROM prior_row.original_owner
     OR artifact->>'artifact_digest' IS DISTINCT FROM prior_row.artifact_digest
     OR artifact->>'artifact_mode' IS DISTINCT FROM prior_row.artifact_mode
     OR artifact->>'runtime_digest' IS DISTINCT FROM prior_row.runtime_digest
     OR artifact->>'approval_id' IS DISTINCT FROM prior_row.approval_id
     OR artifact->>'descriptor_digest' IS DISTINCT FROM prior_row.descriptor_digest
     OR next_record->'budget' <> prior_row.budget
     OR next_record->'deadline' <> prior_row.deadline
     OR next_record->'retry_policy' <> prior_row.retry_policy THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'next record does not preserve identity, artifact, and policy');
  END IF;

  IF wire_key_field = 'reservation' THEN
    prior_key_text := prior_wire->>'reservation';
    next_key_text := next_wire->>'reservation';
  ELSE
    prior_key_text := prior_wire->'args'->>wire_key_field;
    next_key_text := next_wire->'args'->>wire_key_field;
  END IF;
  IF prior_key_text IS NULL OR next_key_text IS NULL THEN
    RETURN v29_exec.refusal_v2('invalid_args', 'wire key is missing or not a string');
  END IF;
  IF convert_to(prior_key_text, 'UTF8') <> convert_to(next_key_text, 'UTF8') THEN
    RETURN v29_exec.refusal_v2('wire_key_bytes_differ', 'wire-key decoded bytes differ across attempts');
  END IF;

  authorization_id := gen_random_uuid();
  SELECT floor(extract(epoch from clock_timestamp()) * 1000)::bigint INTO now_ms;
  auth_document := jsonb_build_object(
    'authorization_id', authorization_id,
    'descriptor_digest', descriptor_digest,
    'execution_id', v_execution_id,
    'next_attempt', v_next_attempt,
    'prior_attempt', v_prior_attempt,
    'state', 'issued',
    'wire_key_field', wire_key_field);
  receipt := jsonb_build_object(
    'authorization_id', authorization_id,
    'disposition', 'committed',
    'method', 'commit',
    'payload_digest', digest,
    'principal', v_principal,
    'request_key', v_request_key);
  committed_response := v29_exec.new_attempt_policy_response('committed', auth_document, receipt, NULL);
  replay_response := v29_exec.new_attempt_policy_response('replay', auth_document, receipt, NULL);
  INSERT INTO v29_exec.new_attempt_authorizations (
    principal, request_key, method, payload_digest, authorization_id,
    execution_id, prior_attempt, next_attempt, next_record, next_record_digest,
    prior_input_bytes_sha256, next_input_bytes_sha256, descriptor_digest,
    peer_dedup_binding, wire_key_field, wire_key_sha256, state, receipt,
    replay_response, issued_at_ms)
  VALUES (
    v_principal, v_request_key, 'commit', digest, authorization_id,
    v_execution_id, v_prior_attempt, v_next_attempt, next_record, next_record_digest,
    prior_input_digest, next_input_digest, descriptor_digest,
    binding, wire_key_field,
    encode(sha256(convert_to(prior_key_text, 'UTF8')), 'hex'), 'issued', receipt,
    replay_response, now_ms);
  RETURN committed_response;
END $$;

ALTER FUNCTION v29_exec.new_attempt_policy_apply(bytea) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.new_attempt_policy_apply(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.new_attempt_policy_apply(bytea) TO v29_obligation_service;

CREATE FUNCTION v29_exec.new_attempt_authorization_redeem(
  p_execution_id text,
  p_attempt integer,
  p_record jsonb,
  p_record_digest text,
  p_obligation_id uuid,
  p_expected_generation bigint,
  p_now_ms bigint
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, pg_catalog
AS $$
DECLARE
  auth_row record;
  obligation_row record;
  artifact jsonb;
  validation_error text;
  actual_digest text;
  inserted_execution_id text;
BEGIN
  validation_error := v29_exec.new_attempt_record_error_v1(p_record, p_execution_id, p_attempt);
  IF validation_error IS NOT NULL THEN
    RETURN jsonb_build_object('ok', false, 'reason', 'invalid_record', 'detail', validation_error);
  END IF;
  actual_digest := v29_exec.new_attempt_record_digest_v1(p_record);
  IF p_record_digest !~ '^[0-9a-f]{64}$' OR p_record_digest <> actual_digest THEN
    RETURN jsonb_build_object('ok', false, 'reason', 'ticket_digest_mismatch');
  END IF;

  -- Retry redemption is never independent obligation authority.  The Python
  -- ledger has already locked the obligation row and won its planned-state
  -- generation CAS in this same transaction; this FOR UPDATE reread keeps that
  -- row pinned here and verifies the exact binding plus the post-CAS generation.
  SELECT obligation.* INTO obligation_row
    FROM v29_exec.external_obligations AS obligation
   WHERE obligation.external_execution_id = p_execution_id
   FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('ok', false, 'reason', 'missing_obligation');
  END IF;
  IF obligation_row.obligation_id IS DISTINCT FROM p_obligation_id THEN
    RETURN jsonb_build_object('ok', false, 'reason', 'obligation_binding_mismatch');
  END IF;
  IF obligation_row.state <> 'planned' THEN
    RETURN jsonb_build_object('ok', false, 'reason', 'invalid_obligation_state');
  END IF;
  IF p_expected_generation IS NULL OR p_expected_generation < 1
     OR obligation_row.generation <> p_expected_generation + 1 THEN
    RETURN jsonb_build_object('ok', false, 'reason', 'obligation_cas_mismatch');
  END IF;

  SELECT * INTO auth_row
    FROM v29_exec.new_attempt_authorizations
   WHERE execution_id = p_execution_id AND next_attempt = p_attempt
   FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('ok', false, 'reason', 'missing_new_attempt_authorization');
  END IF;
  IF auth_row.state <> 'issued' THEN
    RETURN jsonb_build_object('ok', false, 'reason', 'authorization_already_consumed');
  END IF;
  IF auth_row.next_record_digest <> actual_digest OR auth_row.next_record <> p_record THEN
    RETURN jsonb_build_object('ok', false, 'reason', 'authorization_record_mismatch');
  END IF;

  artifact := p_record->'artifact_ref';
  INSERT INTO v29_exec.execution_records (
    execution_id, attempt, idempotency_key, original_fence, original_owner,
    artifact_digest, artifact_mode, runtime_digest, approval_id, descriptor_digest,
    input_bytes_sha256, budget, deadline, retry_policy, ticket_digest,
    core_state, outcome, outcome_digest, created_at_ms, updated_at_ms)
  VALUES (
    p_execution_id, p_attempt, p_record->>'idempotency_key', p_record->>'original_fence',
    p_record->>'original_owner', artifact->>'artifact_digest', artifact->>'artifact_mode',
    artifact->>'runtime_digest', artifact->>'approval_id', artifact->>'descriptor_digest',
    p_record->>'input_bytes_sha256', p_record->'budget', p_record->'deadline', p_record->'retry_policy',
    actual_digest, 'CLAIMED', NULL, NULL, p_now_ms, p_now_ms)
  ON CONFLICT DO NOTHING
  RETURNING execution_id INTO inserted_execution_id;
  IF inserted_execution_id IS NULL THEN
    RETURN jsonb_build_object('ok', false, 'reason', 'intent_already_exists');
  END IF;

  UPDATE v29_exec.new_attempt_authorizations
     SET state = 'consumed', consumed_at_ms = p_now_ms
   WHERE authorization_id = auth_row.authorization_id
     AND state = 'issued';
  IF NOT FOUND THEN
    RAISE EXCEPTION 'new-attempt authorization redemption changed during atomic claim';
  END IF;
  RETURN jsonb_build_object(
    'ok', true,
    'authorization_id', auth_row.authorization_id,
    'state', 'consumed');
END $$;

ALTER FUNCTION v29_exec.new_attempt_authorization_redeem(text, integer, jsonb, text, uuid, bigint, bigint) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.new_attempt_authorization_redeem(text, integer, jsonb, text, uuid, bigint, bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.new_attempt_authorization_redeem(text, integer, jsonb, text, uuid, bigint, bigint) TO v29_obligation_service;

-- v29-migration-step-end: 0011_exec_new_attempt_policy
