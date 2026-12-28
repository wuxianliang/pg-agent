-- v29-migration-step: 0025_wasm_parser_v2
-- parser-v2: move the wasm admission surface from the wasmparser/wit-parser 0.263
-- generation to the 0.264 generation that the Wasmtime 52 engine already carries.
--
-- Additive only: no step 14/15/16 SQL byte is edited.  Table CHECK constraints
-- accept the legacy 0.263 coordinate next to the new 0.264 coordinate so rows
-- written by an earlier generation stay valid; the four replaced functions emit
-- and enforce the new coordinate only, so no new row can be admitted under the
-- old parser.
--
-- Replaced functions (the only ones that hardcode the parser coordinate):
--   pgagent_wasm.record_rejection(text, text, text)
--   pgagent_wasm.artifact_admit(bytea)
--   pgagent_wasm.expected_contract_register(bytea)
--   pgagent_wasm.artifact_admission_rules()
--
-- The admission context digest derived from the 0.264 coordinate is
--   cf9cdfa0535c9dff5d8f4a0af2b3a13320930c12fb48bd43b86a524e3942959b

-- Legacy (0.263 generation) and current (0.264 generation) parser coordinates.
-- New rows are written with the current coordinate by the functions below; the
-- legacy value is retained only so pre-existing rows keep satisfying the CHECK.

ALTER TABLE pgagent_wasm.expected_wit_contracts
  DROP CONSTRAINT expected_wit_contracts_parser;
ALTER TABLE pgagent_wasm.expected_wit_contracts
  ADD CONSTRAINT expected_wit_contracts_parser CHECK (
    parser_coordinate IN (
      'wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0',
      'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0'
    )
  );

ALTER TABLE pgagent_wasm.artifact_admissions
  DROP CONSTRAINT artifact_admissions_profile;
ALTER TABLE pgagent_wasm.artifact_admissions
  ADD CONSTRAINT artifact_admissions_profile CHECK (
    profile_id = 'v29-wasm-admission-profile-v1'
    AND schema_id = 'v29-wasm-admission-declaration-v1'
    AND schema_version = 1
    AND surface_model_version = 1
    AND parser_coordinate IN (
      'wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0',
      'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0'
    )
    AND resolver_coordinate = parser_coordinate
  );

ALTER TABLE pgagent_wasm.artifact_admission_rejections
  DROP CONSTRAINT artifact_admission_rejections_profile;
ALTER TABLE pgagent_wasm.artifact_admission_rejections
  ADD CONSTRAINT artifact_admission_rejections_profile CHECK (
    profile_id = 'v29-wasm-admission-profile-v1'
    AND schema_id = 'v29-wasm-admission-declaration-v1'
    AND schema_version = 1
    AND surface_model_version = 1
    AND parser_coordinate IN (
      'wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0',
      'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0'
    )
  );

ALTER TABLE v29_cordis.wasm_artifact_approvals
  DROP CONSTRAINT wasm_artifact_approvals_profile;
ALTER TABLE v29_cordis.wasm_artifact_approvals
  ADD CONSTRAINT wasm_artifact_approvals_profile CHECK (
    profile_id = 'v29-wasm-admission-profile-v1'
    AND schema_id = 'v29-wasm-admission-declaration-v1'
    AND schema_version = 1
    AND surface_model_version = 1
    AND parser_coordinate IN (
      'wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0',
      'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0'
    )
  );

ALTER TABLE v29_cordis.wasm_artifact_approvals
  DROP CONSTRAINT wasm_artifact_approvals_context;
ALTER TABLE v29_cordis.wasm_artifact_approvals
  ADD CONSTRAINT wasm_artifact_approvals_context CHECK (
    admission_context_digest IN (
      '3fdd25bf1a224773603176c93c6ed80693a3fe5a6b6bcc6150a8ff08988b0700',
      'cf9cdfa0535c9dff5d8f4a0af2b3a13320930c12fb48bd43b86a524e3942959b'
    )
  );

CREATE OR REPLACE FUNCTION pgagent_wasm.record_rejection(artifact text, contract_id text, reason text)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $rej$
DECLARE
  context text;
  rid uuid;
BEGIN
  context := pgagent_wasm.admission_context_digest(
    'v29-wasm-admission-profile-v1',
    'v29-wasm-admission-declaration-v1',
    1,
    'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0',
    1
  );
  rid := pgagent_wasm.uuid5_url(
    'v29-wasm-rejection:' || context || ':' || artifact || ':' || contract_id || ':' || reason
  );
  PERFORM pg_advisory_xact_lock(829051014, hashtext('rej:' || rid::text));
  PERFORM 1 FROM pgagent_wasm.artifact_admission_rejections WHERE rejection_id = rid;
  IF FOUND THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'replay',
      'reason_code', reason,
      'rejection_id', rid::text
    ));
  END IF;
  INSERT INTO pgagent_wasm.artifact_admission_rejections (
    rejection_id, admission_context_digest, profile_id, schema_id, schema_version,
    parser_coordinate, surface_model_version, artifact_digest, expected_contract_id,
    reason_code, detail, rejected_by
  ) VALUES (
    rid, context,
    'v29-wasm-admission-profile-v1',
    'v29-wasm-admission-declaration-v1',
    1,
    'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0',
    1,
    artifact, contract_id, reason, '{}'::jsonb, session_user::text
  );
  RETURN pgagent_wasm.closed_response(jsonb_build_object(
    'disposition', 'committed',
    'reason_code', reason,
    'rejection_id', rid::text
  ));
EXCEPTION
  WHEN unique_violation THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'replay',
      'reason_code', reason,
      'rejection_id', rid::text
    ));
END;
$rej$;

CREATE OR REPLACE FUNCTION pgagent_wasm.artifact_admit(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $admit$
<<fn>>
DECLARE
  body text;
  doc jsonb;
  keys text[];
  raw bytea;
  claimed text;
  artifact text;
  contract_id text;
  surface text;
  resolver text;
  resolver_digest text;
  profile_id text;
  schema_id text;
  parser text;
  idx integer;
  section_id integer;
  section_size integer;
  size_leb bytea;
  payload bytea;
  rec bytea;
  imports bytea[] := ARRAY[]::bytea[];
  exports bytea[] := ARRAY[]::bytea[];
  declarations bytea[] := ARRAY[]::bytea[];
  decl_json bytea;
  decl_count integer := 0;
  name_len integer;
  name_end integer;
  section_name bytea;
  reason text;
  decl jsonb;
  package text;
  version_text text;
  world text;
  abi text;
  wit text;
  pin_surface text;
  pin_package text;
  pin_version text;
  pin_world text;
  span bytea;
  sections jsonb;
  context text;
  admission uuid;
  existing record;
BEGIN
  IF envelope IS NULL OR octet_length(envelope) = 0 OR octet_length(envelope) > 1048576 THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  BEGIN
    body := convert_from(envelope, 'UTF8');
  EXCEPTION
    WHEN others THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END;
  BEGIN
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
    'artifact_b64', 'artifact_digest', 'expected_contract_id', 'parser_coordinate',
    'profile_id', 'resolver_coordinate', 'resolver_digest', 'schema_id',
    'schema_version', 'surface_digest', 'surface_model_version', 'v'
  ]::text[] THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  IF jsonb_typeof(doc -> 'v') <> 'number' OR (doc ->> 'v') <> '1' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  profile_id := doc ->> 'profile_id';
  schema_id := doc ->> 'schema_id';
  parser := doc ->> 'parser_coordinate';
  IF jsonb_typeof(doc -> 'profile_id') <> 'string' OR profile_id <> 'v29-wasm-admission-profile-v1' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'unsupported_profile'));
  END IF;
  IF jsonb_typeof(doc -> 'schema_id') <> 'string' OR schema_id <> 'v29-wasm-admission-declaration-v1' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'schema_mismatch'));
  END IF;
  IF jsonb_typeof(doc -> 'schema_version') <> 'number' OR (doc ->> 'schema_version') <> '1' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'schema_version_unsupported'));
  END IF;
  IF jsonb_typeof(doc -> 'parser_coordinate') <> 'string'
     OR parser <> 'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'unsupported_parser_coordinate'));
  END IF;
  IF jsonb_typeof(doc -> 'surface_model_version') <> 'number' OR (doc ->> 'surface_model_version') <> '1' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'unsupported_surface_model_version'));
  END IF;
  claimed := doc ->> 'artifact_digest';
  contract_id := doc ->> 'expected_contract_id';
  surface := doc ->> 'surface_digest';
  resolver := doc ->> 'resolver_coordinate';
  resolver_digest := doc ->> 'resolver_digest';
  IF jsonb_typeof(doc -> 'artifact_b64') <> 'string'
     OR jsonb_typeof(doc -> 'artifact_digest') <> 'string'
     OR jsonb_typeof(doc -> 'expected_contract_id') <> 'string'
     OR jsonb_typeof(doc -> 'surface_digest') <> 'string'
     OR jsonb_typeof(doc -> 'resolver_coordinate') <> 'string'
     OR jsonb_typeof(doc -> 'resolver_digest') <> 'string'
     OR claimed !~ '^[0-9a-f]{64}$'
     OR surface !~ '^[0-9a-f]{64}$'
     OR resolver_digest !~ '^[0-9a-f]{64}$'
     OR contract_id = ''
     OR resolver = '' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  BEGIN
    raw := decode(doc ->> 'artifact_b64', 'base64');
  EXCEPTION
    WHEN others THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END;
  artifact := encode(sha256(raw), 'hex');
  IF artifact <> claimed THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'artifact_digest_mismatch'));
  END IF;
  IF octet_length(raw) > 65536 THEN
    RETURN pgagent_wasm.record_rejection(artifact, contract_id, 'binary_size_limit');
  END IF;
  IF octet_length(raw) < 8
     OR substring(raw FROM 1 FOR 4) <> '\x0061736d'::bytea
     OR substring(raw FROM 5 FOR 4) <> '\x0d000100'::bytea THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'not_a_component'));
  END IF;
  BEGIN
    idx := 8;
    WHILE idx < octet_length(raw) LOOP
      SELECT decoded.val, decoded.nxt INTO section_id, idx
      FROM pgagent_wasm.read_leb128(raw, idx) AS decoded;
      SELECT decoded.val, decoded.nxt, decoded.leb INTO section_size, idx, size_leb
      FROM pgagent_wasm.read_leb128(raw, idx) AS decoded;
      IF section_id < 0 OR section_id > 255 OR section_size < 0 OR idx + section_size > octet_length(raw) THEN
        RAISE EXCEPTION 'malformed_component' USING ERRCODE = '22000';
      END IF;
      payload := substring(raw FROM idx + 1 FOR section_size);
      idx := idx + section_size;
      rec := set_byte('\x00'::bytea, 0, section_id) || size_leb || payload;
      IF section_id = 10 THEN
        imports := imports || rec;
      ELSIF section_id = 11 THEN
        exports := exports || rec;
      ELSIF section_id = 0 THEN
        SELECT decoded.val, decoded.nxt INTO name_len, name_end
        FROM pgagent_wasm.read_leb128(payload, 0) AS decoded;
        IF name_len < 0 OR name_end + name_len > octet_length(payload) THEN
          RAISE EXCEPTION 'malformed_component' USING ERRCODE = '22000';
        END IF;
        section_name := substring(payload FROM name_end + 1 FOR name_len);
        IF section_name = convert_to('pgagent:component', 'UTF8') THEN
          decl_count := decl_count + 1;
          declarations := declarations || rec;
          decl_json := substring(payload FROM name_end + name_len + 1);
        END IF;
      END IF;
    END LOOP;
  EXCEPTION
    WHEN SQLSTATE '22000' THEN
      RETURN pgagent_wasm.record_rejection(artifact, contract_id, 'malformed_component');
  END;
  IF decl_count > 1 THEN
    RETURN pgagent_wasm.record_rejection(artifact, contract_id, 'duplicate_component_declaration');
  END IF;
  IF decl_count = 0 THEN
    RETURN pgagent_wasm.record_rejection(artifact, contract_id, 'missing_component_declaration');
  END IF;
  reason := pgagent_wasm.classify_declaration(decl_json);
  IF reason IS NOT NULL THEN
    RETURN pgagent_wasm.record_rejection(artifact, contract_id, reason);
  END IF;
  IF resolver <> 'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0' THEN
    RETURN pgagent_wasm.record_rejection(artifact, contract_id, 'resolver_coordinate_unsupported');
  END IF;
  decl := convert_from(decl_json, 'UTF8')::jsonb;
  package := decl #>> '{component,package}';
  version_text := decl #>> '{component,version}';
  world := decl #>> '{component,world}';
  abi := package || '@' || version_text || '#' || world;
  IF contract_id <> abi THEN
    RETURN pgagent_wasm.record_rejection(artifact, contract_id, 'expected_contract_mismatch');
  END IF;
  SELECT pin.expected_wit_source_digest, pin.expected_surface_digest, pin.package, pin.version, pin.world
    INTO wit, pin_surface, pin_package, pin_version, pin_world
  FROM pgagent_wasm.expected_wit_contracts AS pin
  WHERE pin.contract_id = fn.contract_id;
  IF NOT FOUND THEN
    RETURN pgagent_wasm.record_rejection(artifact, contract_id, 'expected_contract_absent');
  END IF;
  IF pin_package <> package OR pin_version <> version_text OR pin_world <> world OR surface <> pin_surface THEN
    RETURN pgagent_wasm.record_rejection(artifact, contract_id, 'expected_contract_mismatch');
  END IF;
  span := pgagent_wasm.array_span(convert_from(decl_json, 'UTF8'), 'capabilities');
  IF span IS NULL THEN
    RETURN pgagent_wasm.record_rejection(artifact, contract_id, 'malformed_component');
  END IF;
  sections := jsonb_build_object(
    'capabilities', pgagent_wasm.section_digest('capabilities', ARRAY[span]),
    'exports', pgagent_wasm.section_digest('exports', exports),
    'imports', pgagent_wasm.section_digest('imports', imports),
    'pgagent_component', pgagent_wasm.section_digest('pgagent_component', declarations)
  );
  context := pgagent_wasm.admission_context_digest(
    'v29-wasm-admission-profile-v1',
    'v29-wasm-admission-declaration-v1',
    1,
    'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0',
    1
  );
  admission := pgagent_wasm.uuid5_url('v29-wasm-admission:' || context || ':' || artifact || ':' || contract_id);
  PERFORM pg_advisory_xact_lock(829051014, hashtext('adm:' || admission::text));
  SELECT * INTO existing FROM pgagent_wasm.artifact_admissions WHERE admission_id = fn.admission;
  IF FOUND THEN
    IF existing.admission_context_digest = context
       AND existing.artifact_digest = artifact
       AND existing.expected_contract_id = contract_id
       AND existing.expected_wit_source_digest = wit
       AND existing.abi_coordinate = abi
       AND existing.component_package = package
       AND existing.component_version = version_text
       AND existing.component_world = world
       AND existing.surface_digest = surface
       AND existing.section_digests = sections
       AND existing.resolver_coordinate = resolver
       AND existing.resolver_digest = resolver_digest THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object('admission_id', admission::text, 'disposition', 'replay'));
    END IF;
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'admission_id', admission::text,
      'disposition', 'conflict',
      'reason_code', 'admission_conflict'
    ));
  END IF;
  BEGIN
    INSERT INTO pgagent_wasm.artifact_admissions (
      admission_id, admission_context_digest, profile_id, schema_id, schema_version,
      parser_coordinate, surface_model_version, artifact_digest, expected_contract_id,
      expected_wit_source_digest, abi_coordinate, component_package, component_version,
      component_world, surface_digest, section_digests, resolver_coordinate, resolver_digest,
      admitted_by
    ) VALUES (
      admission, context,
      'v29-wasm-admission-profile-v1',
      'v29-wasm-admission-declaration-v1',
      1,
      'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0',
      1,
      artifact, fn.contract_id, wit, abi, package, version_text, world, surface, sections,
      resolver, fn.resolver_digest, session_user::text
    );
  EXCEPTION
    WHEN unique_violation THEN
      SELECT * INTO existing FROM pgagent_wasm.artifact_admissions WHERE admission_id = fn.admission;
      IF FOUND
         AND existing.artifact_digest = artifact
         AND existing.surface_digest = surface
         AND existing.section_digests = sections
         AND existing.resolver_digest = resolver_digest THEN
        RETURN pgagent_wasm.closed_response(jsonb_build_object('admission_id', admission::text, 'disposition', 'replay'));
      END IF;
      RETURN pgagent_wasm.closed_response(jsonb_build_object(
        'admission_id', admission::text,
        'disposition', 'conflict',
        'reason_code', 'admission_conflict'
      ));
  END;
  RETURN pgagent_wasm.closed_response(jsonb_build_object('admission_id', admission::text, 'disposition', 'committed'));
END;
$admit$;

CREATE OR REPLACE FUNCTION pgagent_wasm.expected_contract_register(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $reg$
<<fn>>
DECLARE
  body text;
  doc jsonb;
  keys text[];
  contract_id text;
  package text;
  version_text text;
  world text;
  wit text;
  surface text;
  document_digest text;
  parser_text text;
  existing record;
BEGIN
  IF envelope IS NULL OR octet_length(envelope) = 0 OR octet_length(envelope) > 1048576 THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  BEGIN
    body := convert_from(envelope, 'UTF8');
  EXCEPTION
    WHEN others THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END;
  BEGIN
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
    'contract_document_digest', 'contract_id', 'expected_surface_digest',
    'expected_wit_source_digest', 'package', 'parser_coordinate',
    'surface_model_version', 'v', 'version', 'world'
  ]::text[] THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  IF jsonb_typeof(doc -> 'v') <> 'number' OR (doc ->> 'v') <> '1'
     OR jsonb_typeof(doc -> 'contract_document_digest') <> 'string'
     OR jsonb_typeof(doc -> 'contract_id') <> 'string'
     OR jsonb_typeof(doc -> 'expected_surface_digest') <> 'string'
     OR jsonb_typeof(doc -> 'expected_wit_source_digest') <> 'string'
     OR jsonb_typeof(doc -> 'package') <> 'string'
     OR jsonb_typeof(doc -> 'parser_coordinate') <> 'string'
     OR jsonb_typeof(doc -> 'version') <> 'string'
     OR jsonb_typeof(doc -> 'world') <> 'string' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  IF jsonb_typeof(doc -> 'surface_model_version') <> 'number' OR (doc ->> 'surface_model_version') <> '1' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'unsupported_surface_model_version'));
  END IF;
  parser_text := doc ->> 'parser_coordinate';
  IF parser_text <> 'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'unsupported_parser_coordinate'));
  END IF;
  contract_id := doc ->> 'contract_id';
  package := doc ->> 'package';
  version_text := doc ->> 'version';
  world := doc ->> 'world';
  wit := doc ->> 'expected_wit_source_digest';
  surface := doc ->> 'expected_surface_digest';
  document_digest := doc ->> 'contract_document_digest';
  IF wit !~ '^[0-9a-f]{64}$'
     OR surface !~ '^[0-9a-f]{64}$'
     OR document_digest !~ '^[0-9a-f]{64}$'
     OR contract_id <> package || '@' || version_text || '#' || world
     OR package !~ '^[a-z][a-z0-9]*(?:-[a-z0-9]+)*:[a-z][a-z0-9]*(?:-[a-z0-9]+)*$'
     OR version_text !~ '^(0|[1-9][0-9]*)[.](0|[1-9][0-9]*)[.](0|[1-9][0-9]*)$'
     OR world !~ '^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  PERFORM pg_advisory_xact_lock(829051014, hashtext('pin:' || fn.contract_id));
  SELECT * INTO existing
    FROM pgagent_wasm.expected_wit_contracts AS pin
   WHERE pin.contract_id = fn.contract_id;
  IF FOUND THEN
    IF existing.expected_wit_source_digest = fn.wit
       AND existing.expected_surface_digest = fn.surface
       AND existing.parser_coordinate = fn.parser_text
       AND existing.surface_model_version = 1
       AND existing.package = fn.package
       AND existing.version = fn.version_text
       AND existing.world = fn.world
       AND existing.contract_document_digest = fn.document_digest THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object('contract_id', fn.contract_id, 'disposition', 'replay'));
    END IF;
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'contract_id', fn.contract_id,
      'disposition', 'conflict',
      'reason_code', 'expected_contract_mismatch'
    ));
  END IF;
  BEGIN
    INSERT INTO pgagent_wasm.expected_wit_contracts (
      contract_id, expected_wit_source_digest, expected_surface_digest, parser_coordinate,
      surface_model_version, package, version, world, contract_document_digest, registered_by
    ) VALUES (
      fn.contract_id, fn.wit, fn.surface, fn.parser_text,
      1, fn.package, fn.version_text, fn.world, fn.document_digest, session_user::text
    );
  EXCEPTION
    WHEN unique_violation THEN
      SELECT * INTO existing
        FROM pgagent_wasm.expected_wit_contracts AS pin
       WHERE pin.contract_id = fn.contract_id;
      IF FOUND
         AND existing.expected_wit_source_digest = fn.wit
         AND existing.expected_surface_digest = fn.surface
         AND existing.parser_coordinate = fn.parser_text
         AND existing.surface_model_version = 1
         AND existing.package = fn.package
         AND existing.version = fn.version_text
         AND existing.world = fn.world
         AND existing.contract_document_digest = fn.document_digest THEN
        RETURN pgagent_wasm.closed_response(jsonb_build_object('contract_id', fn.contract_id, 'disposition', 'replay'));
      END IF;
      RETURN pgagent_wasm.closed_response(jsonb_build_object(
        'contract_id', fn.contract_id,
        'disposition', 'conflict',
        'reason_code', 'expected_contract_mismatch'
      ));
  END;
  RETURN pgagent_wasm.closed_response(jsonb_build_object('contract_id', fn.contract_id, 'disposition', 'committed'));
END;
$reg$;

CREATE OR REPLACE FUNCTION pgagent_wasm.artifact_admission_rules()
RETURNS bytea
LANGUAGE sql
IMMUTABLE
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $rules$
  SELECT pgagent_wasm.closed_response(jsonb_build_object(
    'binary_limit', 65536,
    'contract_id', 'pgagent:fiber-core@1.0.0#fiber',
    'count_limit', 64,
    'declaration_limit', 4096,
    'parser_coordinate', 'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0',
    'profile_id', 'v29-wasm-admission-profile-v1',
    'schema_id', 'v29-wasm-admission-declaration-v1',
    'schema_version', 1,
    'string_limit', 256,
    'surface_model_version', 1,
    'v', 1
  ));
$rules$;

ALTER FUNCTION pgagent_wasm.record_rejection(text, text, text) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.artifact_admit(bytea) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.expected_contract_register(bytea) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.artifact_admission_rules() OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.record_rejection(text, text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.artifact_admit(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.expected_contract_register(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.artifact_admission_rules() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm.artifact_admit(bytea) TO v29_loader_admin;
GRANT EXECUTE ON FUNCTION pgagent_wasm.expected_contract_register(bytea) TO v29_migration_admin;
GRANT EXECUTE ON FUNCTION pgagent_wasm.artifact_admission_rules() TO v29_readonly, v29_loader_admin, v29_migration_admin, v29_wasm_executor, v29_cordis_executor;
-- v29-migration-step-end: 0025_wasm_parser_v2
