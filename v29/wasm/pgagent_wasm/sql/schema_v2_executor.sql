-- v29-migration-step: 0015_wasm_executor
CREATE EXTENSION pgagent_wasm WITH SCHEMA pgagent_wasm VERSION '1.0.0';
ALTER FUNCTION pgagent_wasm.pgagent_wasm_smoke() OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.pgagent_wasm_smoke() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm.pgagent_wasm_smoke() TO v29_migration_admin;
ALTER FUNCTION pgagent_wasm._execute_step_native(bytea) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm._execute_step_native(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm._execute_step_native(bytea) TO v29_wasm_extension_owner;

CREATE FUNCTION pgagent_wasm.receipt_budget_closed(doc jsonb)
RETURNS boolean
LANGUAGE sql
IMMUTABLE
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $bud$
  SELECT doc IS NOT NULL
    AND jsonb_typeof(doc) = 'object'
    AND (
      SELECT coalesce(array_agg(object_key ORDER BY object_key), ARRAY[]::text[])
      FROM jsonb_object_keys(doc) AS object_key
    ) = ARRAY['depth', 'fuel', 'input_bytes', 'memory_bytes', 'output_bytes', 'table_elements']::text[]
    AND (
      SELECT coalesce(bool_and(
        jsonb_typeof(value) = 'number'
        AND (value #>> '{}') ~ '^(0|[1-9][0-9]*)$'
        AND (value #>> '{}')::numeric >= 0
      ), false)
      FROM jsonb_each(doc)
    )
    AND (doc ->> 'fuel')::numeric <= 1000000000
    AND (doc ->> 'memory_bytes')::numeric <= 16777216
    AND (doc ->> 'table_elements')::numeric <= 1024
    AND (doc ->> 'input_bytes')::numeric <= 1048576
    AND (doc ->> 'output_bytes')::numeric <= 1048576
    AND (doc ->> 'depth')::numeric <= 1;
$bud$;

ALTER FUNCTION pgagent_wasm.receipt_budget_closed(jsonb) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.receipt_budget_closed(jsonb) FROM PUBLIC;

CREATE TABLE pgagent_wasm.artifact (
  logical_artifact_id uuid NOT NULL,
  admission_id uuid NOT NULL,
  artifact_digest text NOT NULL,
  descriptor_bytes bytea NOT NULL,
  descriptor_digest text NOT NULL,
  abi_coordinate text NOT NULL,
  world text NOT NULL,
  language text NOT NULL,
  build_policy_digest text NOT NULL,
  build_policy_version text NOT NULL,
  cas_digest text NOT NULL,
  CONSTRAINT artifact_pkey PRIMARY KEY (logical_artifact_id),
  CONSTRAINT artifact_admission_fk FOREIGN KEY (admission_id)
    REFERENCES pgagent_wasm.artifact_admissions (admission_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT artifact_hex CHECK (
    artifact_digest ~ '^[0-9a-f]{64}$'
    AND descriptor_digest ~ '^[0-9a-f]{64}$'
    AND build_policy_digest ~ '^[0-9a-f]{64}$'
    AND cas_digest ~ '^[0-9a-f]{64}$'
  ),
  CONSTRAINT artifact_descriptor_bytes CHECK (
    octet_length(descriptor_bytes) BETWEEN 1 AND 4096
    AND descriptor_digest = encode(public.digest(descriptor_bytes, 'sha256'), 'hex')
  ),
  CONSTRAINT artifact_text CHECK (
    abi_coordinate ~ '[^[:space:]]'
    AND char_length(abi_coordinate) <= 256
    AND world ~ '^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$'
    AND language ~ '^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$'
    AND build_policy_version ~ '^[a-z0-9][a-z0-9._:-]{0,127}$'
  )
);
ALTER TABLE pgagent_wasm.artifact OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON TABLE pgagent_wasm.artifact FROM PUBLIC;
CREATE TRIGGER artifact_no_update
  BEFORE UPDATE ON pgagent_wasm.artifact
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER artifact_no_delete
  BEFORE DELETE ON pgagent_wasm.artifact
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER artifact_no_truncate
  BEFORE TRUNCATE ON pgagent_wasm.artifact
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

CREATE TABLE pgagent_wasm.artifact_build (
  build_id uuid NOT NULL,
  logical_artifact_id uuid NOT NULL,
  engine_fingerprint text NOT NULL,
  compiler_options_digest text NOT NULL,
  cwasm_digest text NOT NULL,
  build_status text NOT NULL,
  cas_digest text NOT NULL,
  CONSTRAINT artifact_build_pkey PRIMARY KEY (build_id),
  CONSTRAINT artifact_build_artifact_fk FOREIGN KEY (logical_artifact_id)
    REFERENCES pgagent_wasm.artifact (logical_artifact_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT artifact_build_exact_unique UNIQUE (build_id, logical_artifact_id, cwasm_digest),
  CONSTRAINT artifact_build_coordinate_unique UNIQUE (
    logical_artifact_id, engine_fingerprint, compiler_options_digest, cwasm_digest
  ),
  CONSTRAINT artifact_build_status CHECK (build_status = 'sealed'),
  CONSTRAINT artifact_build_hex CHECK (
    engine_fingerprint ~ '^[0-9a-f]{64}$'
    AND compiler_options_digest ~ '^[0-9a-f]{64}$'
    AND cwasm_digest ~ '^[0-9a-f]{64}$'
    AND cas_digest ~ '^[0-9a-f]{64}$'
  )
);
ALTER TABLE pgagent_wasm.artifact_build OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON TABLE pgagent_wasm.artifact_build FROM PUBLIC;
CREATE TRIGGER artifact_build_no_update
  BEFORE UPDATE ON pgagent_wasm.artifact_build
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER artifact_build_no_delete
  BEFORE DELETE ON pgagent_wasm.artifact_build
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER artifact_build_no_truncate
  BEFORE TRUNCATE ON pgagent_wasm.artifact_build
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

CREATE TABLE pgagent_wasm.artifact_build_attestation (
  attestation_id uuid NOT NULL,
  build_id uuid NOT NULL,
  logical_artifact_id uuid NOT NULL,
  cwasm_digest text NOT NULL,
  approval_id uuid NOT NULL,
  builder_identity text NOT NULL,
  evidence_digest text NOT NULL,
  CONSTRAINT artifact_build_attestation_pkey PRIMARY KEY (attestation_id),
  CONSTRAINT artifact_build_attestation_exact_build_fk FOREIGN KEY (build_id, logical_artifact_id, cwasm_digest)
    REFERENCES pgagent_wasm.artifact_build (build_id, logical_artifact_id, cwasm_digest)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT artifact_build_attestation_receipt_unique UNIQUE (attestation_id, build_id, approval_id),
  CONSTRAINT artifact_build_attestation_hex CHECK (
    cwasm_digest ~ '^[0-9a-f]{64}$'
    AND evidence_digest ~ '^[0-9a-f]{64}$'
  ),
  CONSTRAINT artifact_build_attestation_builder CHECK (
    builder_identity ~ '^[a-z0-9][a-z0-9._:-]{0,127}$'
  )
);
ALTER TABLE pgagent_wasm.artifact_build_attestation OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON TABLE pgagent_wasm.artifact_build_attestation FROM PUBLIC;
CREATE TRIGGER artifact_build_attestation_no_update
  BEFORE UPDATE ON pgagent_wasm.artifact_build_attestation
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER artifact_build_attestation_no_delete
  BEFORE DELETE ON pgagent_wasm.artifact_build_attestation
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER artifact_build_attestation_no_truncate
  BEFORE TRUNCATE ON pgagent_wasm.artifact_build_attestation
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

CREATE TABLE pgagent_wasm.step_receipts (
  step_execution_id uuid NOT NULL,
  build_id uuid NOT NULL,
  attestation_id uuid NOT NULL,
  approval_id uuid NOT NULL,
  abi_coordinate text NOT NULL,
  input_commitment text NOT NULL,
  output_commitment text NOT NULL,
  fuel_limit bigint NOT NULL,
  fuel_consumed bigint NOT NULL,
  budget jsonb NOT NULL,
  outcome text NOT NULL,
  CONSTRAINT step_receipts_pkey PRIMARY KEY (step_execution_id),
  CONSTRAINT step_receipts_build_fk FOREIGN KEY (build_id)
    REFERENCES pgagent_wasm.artifact_build (build_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT step_receipts_exact_attestation_fk FOREIGN KEY (attestation_id, build_id, approval_id)
    REFERENCES pgagent_wasm.artifact_build_attestation (attestation_id, build_id, approval_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT step_receipts_outcome CHECK (outcome IN ('ok', 'trap', 'denied')),
  CONSTRAINT step_receipts_hex CHECK (
    input_commitment ~ '^[0-9a-f]{64}$'
    AND output_commitment ~ '^[0-9a-f]{64}$'
  ),
  CONSTRAINT step_receipts_abi CHECK (
    abi_coordinate ~ '[^[:space:]]'
    AND char_length(abi_coordinate) <= 256
  ),
  CONSTRAINT step_receipts_fuel CHECK (
    fuel_limit >= 0
    AND fuel_limit <= 1000000000
    AND fuel_consumed >= 0
    AND fuel_consumed <= fuel_limit
  ),
  CONSTRAINT step_receipts_budget CHECK (
    pgagent_wasm.receipt_budget_closed(budget)
    AND (budget ->> 'fuel')::bigint = fuel_limit
  )
);
ALTER TABLE pgagent_wasm.step_receipts OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON TABLE pgagent_wasm.step_receipts FROM PUBLIC;
CREATE TRIGGER step_receipts_no_update
  BEFORE UPDATE ON pgagent_wasm.step_receipts
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER step_receipts_no_delete
  BEFORE DELETE ON pgagent_wasm.step_receipts
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER step_receipts_no_truncate
  BEFORE TRUNCATE ON pgagent_wasm.step_receipts
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

CREATE FUNCTION v29_cordis.wasm_build_binding_guard()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, pg_catalog
AS $bg$
BEGIN
  RAISE EXCEPTION '% is append-only', TG_TABLE_NAME USING ERRCODE = '55000';
END;
$bg$;

ALTER FUNCTION v29_cordis.wasm_build_binding_guard() OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.wasm_build_binding_guard() FROM PUBLIC;

CREATE TABLE v29_cordis.wasm_build_bindings (
  approval_id uuid NOT NULL,
  admission_id uuid NOT NULL,
  logical_artifact_id uuid NOT NULL,
  approved_builder_identity text NOT NULL,
  build_policy_digest text NOT NULL,
  build_policy_version text NOT NULL,
  CONSTRAINT wasm_build_bindings_pkey PRIMARY KEY (approval_id),
  CONSTRAINT wasm_build_bindings_approval_fk FOREIGN KEY (approval_id)
    REFERENCES v29_cordis.wasm_artifact_approvals (approval_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT wasm_build_bindings_hex CHECK (build_policy_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT wasm_build_bindings_builder CHECK (
    approved_builder_identity ~ '^[a-z0-9][a-z0-9._:-]{0,127}$'
  ),
  CONSTRAINT wasm_build_bindings_version CHECK (
    build_policy_version ~ '^[a-z0-9][a-z0-9._:-]{0,127}$'
  )
);
ALTER TABLE v29_cordis.wasm_build_bindings OWNER TO v29_cordis_executor;
REVOKE ALL ON TABLE v29_cordis.wasm_build_bindings FROM PUBLIC;
CREATE TRIGGER wasm_build_bindings_no_update
  BEFORE UPDATE ON v29_cordis.wasm_build_bindings
  FOR EACH STATEMENT EXECUTE FUNCTION v29_cordis.wasm_build_binding_guard();
CREATE TRIGGER wasm_build_bindings_no_delete
  BEFORE DELETE ON v29_cordis.wasm_build_bindings
  FOR EACH STATEMENT EXECUTE FUNCTION v29_cordis.wasm_build_binding_guard();
CREATE TRIGGER wasm_build_bindings_no_truncate
  BEFORE TRUNCATE ON v29_cordis.wasm_build_bindings
  FOR EACH STATEMENT EXECUTE FUNCTION v29_cordis.wasm_build_binding_guard();

CREATE FUNCTION pgagent_wasm.execute_step(payload bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pgagent_wasm, v29_cordis, pg_catalog
AS $step$
<<fn>>
DECLARE
  caller_name text;
  native_result bytea;
  native_text text;
  unwired bytea;
BEGIN
  caller_name := session_user::text;
  IF caller_name IS NULL OR btrim(caller_name) = '' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused',
      'reason_code', 'malformed_envelope'
    ));
  END IF;
  -- Identity fields in a caller envelope are not read. Ok guest output and
  -- typed trap or denied results pass through. A trust-chain denial has no
  -- outcome and stays unwired. This function does not insert a receipt.
  native_result := pgagent_wasm._execute_step_native(payload);
  unwired := pgagent_wasm.closed_response(jsonb_build_object(
    'disposition', 'refused',
    'reason_code', 'executor_unwired'
  ));
  IF native_result IS NULL THEN
    RETURN unwired;
  END IF;
  BEGIN
    native_text := convert_from(native_result, 'UTF8');
  EXCEPTION
    WHEN others THEN
      RETURN unwired;
  END;
  IF position('"disposition":"ok"' IN native_text) > 0
     OR position('"outcome":"trap"' IN native_text) > 0
     OR position('"outcome":"denied"' IN native_text) > 0 THEN
    RETURN native_result;
  END IF;
  RETURN unwired;
END;
$step$;

ALTER FUNCTION pgagent_wasm.execute_step(bytea) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.execute_step(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_step(bytea) TO v29_wasm_executor;

CREATE FUNCTION pgagent_wasm.step_receipt_append(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $rcpt$
<<fn>>
DECLARE
  body text;
  doc jsonb;
  keys text[];
  step_id uuid;
  build uuid;
  attestation uuid;
  approval uuid;
  existing record;
  attested record;
BEGIN
  IF envelope IS NULL OR octet_length(envelope) = 0 OR octet_length(envelope) > 65536 THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  BEGIN
    body := convert_from(envelope, 'UTF8');
    doc := body::jsonb;
  EXCEPTION
    WHEN others THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END;
  IF jsonb_typeof(doc) <> 'object'
     OR pgagent_wasm.declaration_has_duplicate_key(body)
     OR pgagent_wasm.canonical_json(doc) IS DISTINCT FROM body THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  SELECT coalesce(array_agg(object_key ORDER BY object_key), ARRAY[]::text[])
    INTO keys
    FROM jsonb_object_keys(doc) AS object_key;
  IF keys IS DISTINCT FROM ARRAY[
    'abi_coordinate', 'approval_id', 'attestation_id', 'budget', 'build_id',
    'fuel_consumed', 'fuel_limit', 'input_commitment', 'outcome', 'output_commitment',
    'step_execution_id', 'v'
  ]::text[]
     OR jsonb_typeof(doc -> 'v') <> 'number' OR (doc ->> 'v') <> '1'
     OR jsonb_typeof(doc -> 'budget') <> 'object'
     OR NOT pgagent_wasm.receipt_budget_closed(doc -> 'budget')
     OR jsonb_typeof(doc -> 'fuel_limit') <> 'number'
     OR jsonb_typeof(doc -> 'fuel_consumed') <> 'number'
     OR (doc ->> 'fuel_limit') !~ '^(0|[1-9][0-9]*)$'
     OR (doc ->> 'fuel_consumed') !~ '^(0|[1-9][0-9]*)$'
     OR (doc ->> 'outcome') NOT IN ('ok', 'trap', 'denied')
     OR (doc ->> 'abi_coordinate') !~ '[^[:space:]]'
     OR char_length(doc ->> 'abi_coordinate') > 256
     OR (doc ->> 'input_commitment') !~ '^[0-9a-f]{64}$'
     OR (doc ->> 'output_commitment') !~ '^[0-9a-f]{64}$'
     OR (doc ->> 'step_execution_id') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
     OR (doc ->> 'build_id') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
     OR (doc ->> 'attestation_id') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
     OR (doc ->> 'approval_id') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
     OR (doc ->> 'fuel_limit')::bigint > 1000000000
     OR (doc ->> 'fuel_consumed')::bigint > (doc ->> 'fuel_limit')::bigint
     OR (doc -> 'budget' ->> 'fuel')::bigint IS DISTINCT FROM (doc ->> 'fuel_limit')::bigint THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  step_id := (doc ->> 'step_execution_id')::uuid;
  build := (doc ->> 'build_id')::uuid;
  attestation := (doc ->> 'attestation_id')::uuid;
  approval := (doc ->> 'approval_id')::uuid;
  PERFORM pg_advisory_xact_lock(829051015, hashtext('rcpt:' || fn.step_id::text));
  SELECT * INTO existing
    FROM pgagent_wasm.step_receipts AS pin
   WHERE pin.step_execution_id = fn.step_id;
  IF FOUND THEN
    IF existing.build_id = fn.build
       AND existing.attestation_id = fn.attestation
       AND existing.approval_id = fn.approval
       AND existing.abi_coordinate = (doc ->> 'abi_coordinate')
       AND existing.input_commitment = (doc ->> 'input_commitment')
       AND existing.output_commitment = (doc ->> 'output_commitment')
       AND existing.fuel_limit = (doc ->> 'fuel_limit')::bigint
       AND existing.fuel_consumed = (doc ->> 'fuel_consumed')::bigint
       AND existing.budget = (doc -> 'budget')
       AND existing.outcome = (doc ->> 'outcome') THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object(
        'disposition', 'replay',
        'step_execution_id', fn.step_id::text
      ));
    END IF;
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'conflict',
      'reason_code', 'receipt_conflict',
      'step_execution_id', fn.step_id::text
    ));
  END IF;
  SELECT * INTO attested
    FROM pgagent_wasm.artifact_build_attestation AS pin
   WHERE pin.attestation_id = fn.attestation;
  IF NOT FOUND THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'attestation_absent'));
  END IF;
  IF attested.build_id IS DISTINCT FROM fn.build OR attested.approval_id IS DISTINCT FROM fn.approval THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'attestation_absent'));
  END IF;
  INSERT INTO pgagent_wasm.step_receipts (
    step_execution_id, build_id, attestation_id, approval_id, abi_coordinate,
    input_commitment, output_commitment, fuel_limit, fuel_consumed, budget, outcome
  ) VALUES (
    fn.step_id, fn.build, fn.attestation, fn.approval, doc ->> 'abi_coordinate',
    doc ->> 'input_commitment', doc ->> 'output_commitment',
    (doc ->> 'fuel_limit')::bigint, (doc ->> 'fuel_consumed')::bigint,
    doc -> 'budget', doc ->> 'outcome'
  );
  RETURN pgagent_wasm.closed_response(jsonb_build_object(
    'disposition', 'committed',
    'step_execution_id', fn.step_id::text
  ));
END;
$rcpt$;

ALTER FUNCTION pgagent_wasm.step_receipt_append(bytea) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.step_receipt_append(bytea) FROM PUBLIC;

CREATE FUNCTION v29_cordis.wasm_artifact_approve_for_execution(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, pgagent_wasm, pg_catalog
AS $ax$
<<fn>>
DECLARE
  body text;
  doc jsonb;
  keys text[];
  approve_doc jsonb;
  approve_body text;
  result bytea;
  result_body text;
  result_doc jsonb;
  approval uuid;
  existing record;
BEGIN
  IF envelope IS NULL OR octet_length(envelope) = 0 OR octet_length(envelope) > 1048576 THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  BEGIN
    body := convert_from(envelope, 'UTF8');
    doc := body::jsonb;
  EXCEPTION
    WHEN others THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END;
  IF jsonb_typeof(doc) <> 'object'
     OR pgagent_wasm.declaration_has_duplicate_key(body)
     OR pgagent_wasm.canonical_json(doc) IS DISTINCT FROM body THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  SELECT coalesce(array_agg(object_key ORDER BY object_key), ARRAY[]::text[])
    INTO keys
    FROM jsonb_object_keys(doc) AS object_key;
  IF keys IS DISTINCT FROM ARRAY[
    'admission_id', 'approved_builder_identity', 'artifact_b64', 'build_policy_digest',
    'build_policy_version', 'logical_artifact_id', 'surface_digest', 'v'
  ]::text[]
     OR jsonb_typeof(doc -> 'v') <> 'number' OR (doc ->> 'v') <> '1'
     OR jsonb_typeof(doc -> 'admission_id') <> 'string'
     OR jsonb_typeof(doc -> 'artifact_b64') <> 'string'
     OR jsonb_typeof(doc -> 'surface_digest') <> 'string'
     OR jsonb_typeof(doc -> 'logical_artifact_id') <> 'string'
     OR jsonb_typeof(doc -> 'approved_builder_identity') <> 'string'
     OR jsonb_typeof(doc -> 'build_policy_digest') <> 'string'
     OR jsonb_typeof(doc -> 'build_policy_version') <> 'string'
     OR (doc ->> 'admission_id') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
     OR (doc ->> 'logical_artifact_id') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
     OR (doc ->> 'surface_digest') !~ '^[0-9a-f]{64}$'
     OR (doc ->> 'build_policy_digest') !~ '^[0-9a-f]{64}$'
     OR (doc ->> 'approved_builder_identity') !~ '^[a-z0-9][a-z0-9._:-]{0,127}$'
     OR (doc ->> 'build_policy_version') !~ '^[a-z0-9][a-z0-9._:-]{0,127}$'
     OR octet_length(doc ->> 'artifact_b64') = 0 THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  approve_doc := jsonb_build_object(
    'admission_id', doc -> 'admission_id',
    'artifact_b64', doc -> 'artifact_b64',
    'surface_digest', doc -> 'surface_digest',
    'v', doc -> 'v'
  );
  approve_body := pgagent_wasm.canonical_json(approve_doc);
  result := v29_cordis.wasm_artifact_approve(convert_to(approve_body, 'UTF8'));
  BEGIN
    result_body := convert_from(result, 'UTF8');
    result_doc := result_body::jsonb;
  EXCEPTION
    WHEN others THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END;
  IF (result_doc ->> 'disposition') IS DISTINCT FROM 'committed'
     AND (result_doc ->> 'disposition') IS DISTINCT FROM 'replay' THEN
    RETURN result;
  END IF;
  IF (result_doc ->> 'approval_id') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  approval := (result_doc ->> 'approval_id')::uuid;
  PERFORM pg_advisory_xact_lock(829051014, hashtext('bind:' || fn.approval::text));
  SELECT * INTO existing
    FROM v29_cordis.wasm_build_bindings AS pin
   WHERE pin.approval_id = fn.approval;
  IF (result_doc ->> 'disposition') = 'committed' THEN
    IF FOUND THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object(
        'approval_id', fn.approval::text,
        'disposition', 'conflict',
        'reason_code', 'binding_conflict'
      ));
    END IF;
    INSERT INTO v29_cordis.wasm_build_bindings (
      approval_id, admission_id, logical_artifact_id, approved_builder_identity,
      build_policy_digest, build_policy_version
    ) VALUES (
      fn.approval,
      (doc ->> 'admission_id')::uuid,
      (doc ->> 'logical_artifact_id')::uuid,
      doc ->> 'approved_builder_identity',
      doc ->> 'build_policy_digest',
      doc ->> 'build_policy_version'
    );
    RETURN result;
  END IF;
  IF NOT FOUND THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'approval_id', fn.approval::text,
      'disposition', 'refused',
      'reason_code', 'binding_upgrade_forbidden'
    ));
  END IF;
  IF existing.admission_id = (doc ->> 'admission_id')::uuid
     AND existing.logical_artifact_id = (doc ->> 'logical_artifact_id')::uuid
     AND existing.approved_builder_identity = (doc ->> 'approved_builder_identity')
     AND existing.build_policy_digest = (doc ->> 'build_policy_digest')
     AND existing.build_policy_version = (doc ->> 'build_policy_version') THEN
    RETURN result;
  END IF;
  RETURN pgagent_wasm.closed_response(jsonb_build_object(
    'approval_id', fn.approval::text,
    'disposition', 'conflict',
    'reason_code', 'binding_conflict'
  ));
END;
$ax$;

ALTER FUNCTION v29_cordis.wasm_artifact_approve_for_execution(bytea) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.wasm_artifact_approve_for_execution(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.wasm_artifact_approve_for_execution(bytea) TO v29_loader_admin;

CREATE FUNCTION v29_cordis.wasm_execution_share_lock(target_admission uuid, target_approval uuid)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, pgagent_wasm, pg_catalog
AS $lock$
<<fn>>
DECLARE
  approval_pin record;
  binding_pin record;
  active_count integer := 0;
  binding_count integer := 0;
  active_id text;
  locked_approval text;
  builder text;
  policy_digest text;
  policy_version text;
  logical_id text;
  binding_admission text;
BEGIN
  FOR approval_pin IN
    SELECT pin.approval_id::text AS approval_id
      FROM v29_cordis.wasm_artifact_approvals AS pin
     WHERE pin.admission_id = target_admission
       AND pin.state = 'active'
       FOR SHARE
  LOOP
    active_count := active_count + 1;
    active_id := approval_pin.approval_id;
  END LOOP;
  IF active_count = 0 THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('rows', 0));
  END IF;
  IF active_count <> 1 THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('rows', 2));
  END IF;
  FOR binding_pin IN
    SELECT pin.approval_id::text AS approval_id,
           pin.approved_builder_identity,
           pin.build_policy_digest,
           pin.build_policy_version,
           pin.logical_artifact_id::text AS logical_artifact_id,
           pin.admission_id::text AS admission_id
      FROM v29_cordis.wasm_build_bindings AS pin
     WHERE pin.approval_id = target_approval
       FOR SHARE
  LOOP
    binding_count := binding_count + 1;
    locked_approval := binding_pin.approval_id;
    builder := binding_pin.approved_builder_identity;
    policy_digest := binding_pin.build_policy_digest;
    policy_version := binding_pin.build_policy_version;
    logical_id := binding_pin.logical_artifact_id;
    binding_admission := binding_pin.admission_id;
  END LOOP;
  IF binding_count = 0 THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'active_approval_id', active_id,
      'binding_rows', 0,
      'rows', 1
    ));
  END IF;
  IF binding_count <> 1 THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'active_approval_id', active_id,
      'binding_rows', 2,
      'rows', 1
    ));
  END IF;
  RETURN pgagent_wasm.closed_response(jsonb_build_object(
    'active_approval_id', active_id,
    'admission_id', binding_admission,
    'approval_id', locked_approval,
    'approved_builder_identity', builder,
    'binding_rows', 1,
    'build_policy_digest', policy_digest,
    'build_policy_version', policy_version,
    'logical_artifact_id', logical_id,
    'rows', 1
  ));
END;
$lock$;

ALTER FUNCTION v29_cordis.wasm_execution_share_lock(uuid,uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.wasm_execution_share_lock(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.wasm_execution_share_lock(uuid,uuid) TO v29_wasm_extension_owner;

GRANT EXECUTE ON FUNCTION pgagent_wasm.artifact_admission_verify(bytea) TO v29_wasm_extension_owner;
GRANT EXECUTE ON FUNCTION v29_cordis.wasm_artifact_approval_require(bytea) TO v29_wasm_extension_owner;
GRANT USAGE ON SCHEMA v29_cordis TO v29_wasm_extension_owner;
GRANT SELECT ON TABLE v29_cordis.wasm_artifact_approvals TO v29_wasm_extension_owner;
GRANT SELECT ON TABLE v29_cordis.wasm_build_bindings TO v29_wasm_extension_owner;
-- v29-migration-step-end: 0015_wasm_executor
