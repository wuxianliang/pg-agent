-- v29-migration-step: 0027_wasm_host_admission

-- Additive host admission/approval surface. Core step 14/25/26 bytes stay unchanged.

-- Host profile and contract are accepted only as the exact pair declared by G7.

CREATE FUNCTION pgagent_wasm.host_admission_context_digest(profile_id text, schema_id text, schema_version integer, parser_coordinate text, surface_model_version integer)
RETURNS text
LANGUAGE plpgsql
IMMUTABLE
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $ctx$
DECLARE
  payload bytea;
  profile_raw bytea;
  schema_raw bytea;
  parser_raw bytea;
BEGIN
  profile_raw := convert_to(profile_id, 'UTF8');
  schema_raw := convert_to(schema_id, 'UTF8');
  parser_raw := convert_to(parser_coordinate, 'UTF8');
  payload := convert_to('v29-wasm-host-admission-profile-v1/admission-context', 'UTF8') || '\x00'::bytea
    || pgagent_wasm.be64(octet_length(profile_raw)) || profile_raw
    || pgagent_wasm.be64(octet_length(schema_raw)) || schema_raw
    || pgagent_wasm.be32(schema_version)
    || pgagent_wasm.be64(octet_length(parser_raw)) || parser_raw
    || pgagent_wasm.be32(surface_model_version);
  RETURN encode(sha256(payload), 'hex');
END;
$ctx$;

CREATE FUNCTION pgagent_wasm.host_section_digest(section_key text, records bytea[])
RETURNS text
LANGUAGE plpgsql
IMMUTABLE
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $sec$
DECLARE
  payload bytea;
  rec bytea;
  count integer := coalesce(array_length(records, 1), 0);
BEGIN
  payload := pgagent_wasm.be64(octet_length(convert_to(section_key, 'UTF8')))
    || convert_to(section_key, 'UTF8')
    || pgagent_wasm.be32(count);
  IF count > 0 THEN
    FOREACH rec IN ARRAY records LOOP
      payload := payload || pgagent_wasm.be64(octet_length(rec)) || rec;
    END LOOP;
  END IF;
  RETURN encode(sha256(convert_to('v29-wasm-host-admission-profile-v1/section', 'UTF8') || '\x00'::bytea || payload), 'hex');
END;
$sec$;

CREATE OR REPLACE FUNCTION pgagent_wasm.classify_declaration(payload bytea)
RETURNS text
LANGUAGE plpgsql
IMMUTABLE
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $cls$
DECLARE
  text_body text;
  doc jsonb;
  canonical text;
  keys text[];
  component jsonb;
  package text;
  version_text text;
  world text;
  namespace text;
  name text;
  arr jsonb;
  item jsonb;
  items text[];
  sorted text[];
  key text;
  limit_reason text;
  raw_item text;
  i integer;
  n integer;
BEGIN
  IF octet_length(payload) > 4096 THEN
    RETURN 'declaration_size_limit';
  END IF;
  IF octet_length(payload) >= 3 AND substring(payload FROM 1 FOR 3) = '\xefbbbf'::bytea THEN
    RETURN 'bom_not_allowed';
  END IF;
  BEGIN
    text_body := convert_from(payload, 'UTF8');
  EXCEPTION
    WHEN others THEN
      RETURN 'invalid_utf8';
  END;
  IF text_body <> '' AND substr(text_body, 1, 1) IN (' ', E'\t', E'\n', E'\r', E'\f', E'\v') THEN
    RETURN 'leading_whitespace';
  END IF;
  BEGIN
    doc := text_body::jsonb;
  EXCEPTION
    WHEN others THEN
      RETURN 'noncanonical_encoding';
  END;
  IF jsonb_typeof(doc) <> 'object' THEN
    RETURN 'invalid_type';
  END IF;
  IF pgagent_wasm.declaration_has_duplicate_key(text_body) THEN
    RETURN 'duplicate_key';
  END IF;
  canonical := pgagent_wasm.canonical_json(doc);
  IF canonical IS NULL OR convert_to(canonical, 'UTF8') IS DISTINCT FROM payload THEN
    RETURN 'noncanonical_encoding';
  END IF;
  SELECT coalesce(array_agg(object_key ORDER BY object_key), ARRAY[]::text[])
    INTO keys
    FROM jsonb_object_keys(doc) AS object_key;
  IF EXISTS (
    SELECT 1 FROM unnest(keys) AS present(object_key)
    WHERE present.object_key NOT IN ('capabilities', 'component', 'exports', 'imports', 'profile', 'schema', 'schema_version')
  ) THEN
    RETURN 'unknown_field';
  END IF;
  IF keys IS DISTINCT FROM ARRAY['capabilities', 'component', 'exports', 'imports', 'profile', 'schema', 'schema_version']::text[] THEN
    RETURN 'missing_field';
  END IF;
  IF jsonb_typeof(doc -> 'schema') <> 'string' OR (doc ->> 'schema') <> 'v29-wasm-admission-declaration-v1' THEN
    RETURN 'schema_mismatch';
  END IF;
  IF jsonb_typeof(doc -> 'schema_version') <> 'number'
     OR (doc ->> 'schema_version') !~ '^(0|[1-9][0-9]*)$'
     OR (doc ->> 'schema_version')::numeric <> 1 THEN
    RETURN 'schema_version_unsupported';
  END IF;
  IF jsonb_typeof(doc -> 'profile') <> 'string'
     OR (doc ->> 'profile') NOT IN ('v29-wasm-admission-profile-v1', 'v29-wasm-host-admission-profile-v1') THEN
    RETURN 'unsupported_profile';
  END IF;
  component := doc -> 'component';
  IF jsonb_typeof(component) <> 'object' THEN
    RETURN 'invalid_component_identity';
  END IF;
  SELECT coalesce(array_agg(object_key ORDER BY object_key), ARRAY[]::text[])
    INTO keys
    FROM jsonb_object_keys(component) AS object_key;
  IF keys IS DISTINCT FROM ARRAY['package', 'version', 'world']::text[] THEN
    RETURN 'invalid_component_identity';
  END IF;
  IF jsonb_typeof(component -> 'package') <> 'string'
     OR jsonb_typeof(component -> 'version') <> 'string'
     OR jsonb_typeof(component -> 'world') <> 'string' THEN
    RETURN 'invalid_component_identity';
  END IF;
  package := component ->> 'package';
  version_text := component ->> 'version';
  world := component ->> 'world';
  IF position(':' IN package) = 0 THEN
    RETURN 'invalid_component_identity';
  END IF;
  namespace := substring(package FROM 1 FOR position(':' IN package) - 1);
  name := substring(package FROM position(':' IN package) + 1);
  IF namespace !~ '^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$'
     OR name !~ '^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$'
     OR version_text !~ '^(0|[1-9][0-9]*)[.](0|[1-9][0-9]*)[.](0|[1-9][0-9]*)$'
     OR world !~ '^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$' THEN
    RETURN 'invalid_component_identity';
  END IF;
  FOR key, limit_reason IN
    SELECT column1, column2 FROM (VALUES
      ('imports', 'import_count_limit'),
      ('exports', 'export_count_limit'),
      ('capabilities', 'capability_count_limit')
    ) AS limits(column1, column2)
  LOOP
    arr := doc -> key;
    IF jsonb_typeof(arr) <> 'array' THEN
      RETURN 'invalid_type';
    END IF;
    IF jsonb_array_length(arr) > 64 THEN
      RETURN limit_reason;
    END IF;
    items := ARRAY[]::text[];
    FOR item IN SELECT jsonb_array_elements(arr) LOOP
      IF jsonb_typeof(item) <> 'string' THEN
        RETURN 'invalid_string';
      END IF;
      raw_item := item #>> '{}';
      IF raw_item = '' THEN
        RETURN 'invalid_string';
      END IF;
      n := length(raw_item);
      i := 1;
      WHILE i <= n LOOP
        IF ascii(substr(raw_item, i, 1)) < 32 THEN
          RETURN 'invalid_string';
        END IF;
        i := i + 1;
      END LOOP;
      IF octet_length(convert_to(raw_item, 'UTF8')) > 256 THEN
        RETURN 'string_size_limit';
      END IF;
      items := items || raw_item;
    END LOOP;
    IF coalesce(array_length(items, 1), 0) = 0 THEN
      sorted := ARRAY[]::text[];
    ELSE
      SELECT array_agg(present ORDER BY present) INTO sorted FROM unnest(items) AS present;
    END IF;
    IF items IS DISTINCT FROM sorted THEN
      RETURN 'noncanonical_array_order';
    END IF;
    IF (SELECT count(*) FROM unnest(items) AS present) <> (SELECT count(DISTINCT present) FROM unnest(items) AS present) THEN
      RETURN 'duplicate_entry';
    END IF;
  END LOOP;
  IF (doc ->> 'profile') = 'v29-wasm-host-admission-profile-v1' THEN
    IF package <> 'pgagent:fiber-host' OR version_text <> '1.1.0' OR world <> 'fiber' THEN
      RETURN 'invalid_component_identity';
    END IF;
    IF (doc -> 'imports') IS DISTINCT FROM '["invoke","query"]'::jsonb THEN
      RETURN 'imports_mismatch';
    END IF;
    IF (doc -> 'exports') IS DISTINCT FROM '["step"]'::jsonb THEN
      RETURN 'exports_mismatch';
    END IF;
    IF (doc -> 'capabilities') IS DISTINCT FROM '["invoke","query"]'::jsonb THEN
      RETURN 'capabilities_mismatch';
    END IF;
    RETURN NULL;
  END IF;
  IF jsonb_array_length(doc -> 'capabilities') > 0 THEN
    RETURN 'capabilities_not_empty';
  END IF;
  IF package <> 'pgagent:fiber-core' OR version_text <> '1.0.0' OR world <> 'fiber' THEN
    RETURN 'invalid_component_identity';
  END IF;
  IF jsonb_array_length(doc -> 'imports') > 0 THEN
    RETURN 'imports_mismatch';
  END IF;
  IF jsonb_array_length(doc -> 'exports') <> 1 OR (doc -> 'exports' ->> 0) <> 'step' THEN
    RETURN 'exports_mismatch';
  END IF;
  RETURN NULL;
END;
$cls$;

CREATE OR REPLACE FUNCTION pgagent_wasm.record_rejection(artifact text, contract_id text, reason text)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $rej$
DECLARE
  context text;
  selected_profile text;
  rid uuid;
BEGIN
  IF contract_id NOT IN ('pgagent:fiber-core@1.0.0#fiber', 'pgagent:fiber-host@1.1.0#fiber') THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'expected_contract_mismatch'));
  END IF;
  selected_profile := CASE WHEN contract_id = 'pgagent:fiber-host@1.1.0#fiber'
    THEN 'v29-wasm-host-admission-profile-v1' ELSE 'v29-wasm-admission-profile-v1' END;
  IF selected_profile = 'v29-wasm-host-admission-profile-v1' THEN
    context := pgagent_wasm.host_admission_context_digest(
      selected_profile, 'v29-wasm-admission-declaration-v1', 1,
      'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0', 1
    );
  ELSE
    context := pgagent_wasm.admission_context_digest(
      selected_profile, 'v29-wasm-admission-declaration-v1', 1,
      'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0', 1
    );
  END IF;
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
    selected_profile,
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
  IF jsonb_typeof(doc -> 'profile_id') <> 'string'
     OR profile_id NOT IN ('v29-wasm-admission-profile-v1', 'v29-wasm-host-admission-profile-v1') THEN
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
  IF (decl ->> 'profile') IS DISTINCT FROM profile_id THEN
    RETURN pgagent_wasm.record_rejection(artifact, contract_id, 'unsupported_profile');
  END IF;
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
  IF profile_id = 'v29-wasm-host-admission-profile-v1' THEN
    sections := jsonb_build_object(
      'capabilities', pgagent_wasm.host_section_digest('capabilities', ARRAY[span]),
      'exports', pgagent_wasm.host_section_digest('exports', exports),
      'imports', pgagent_wasm.host_section_digest('imports', imports),
      'pgagent_component', pgagent_wasm.host_section_digest('pgagent_component', declarations)
    );
  ELSE
    sections := jsonb_build_object(
      'capabilities', pgagent_wasm.section_digest('capabilities', ARRAY[span]),
      'exports', pgagent_wasm.section_digest('exports', exports),
      'imports', pgagent_wasm.section_digest('imports', imports),
      'pgagent_component', pgagent_wasm.section_digest('pgagent_component', declarations)
    );
  END IF;
  IF profile_id = 'v29-wasm-host-admission-profile-v1' THEN
    context := pgagent_wasm.host_admission_context_digest(
      profile_id, 'v29-wasm-admission-declaration-v1', 1,
      'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0', 1
    );
  ELSE
    context := pgagent_wasm.admission_context_digest(
      profile_id, 'v29-wasm-admission-declaration-v1', 1,
      'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0', 1
    );
  END IF;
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
      fn.profile_id,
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

CREATE OR REPLACE FUNCTION pgagent_wasm.admission_binding(admission uuid, payload bytea)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $bind$
<<fn>>
DECLARE
  existing record;
  artifact text;
  idx integer;
  section_id integer;
  section_size integer;
  size_leb bytea;
  body bytea;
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
  span bytea;
  sections jsonb;
BEGIN
  SELECT * INTO existing
    FROM pgagent_wasm.artifact_admissions AS pin
   WHERE pin.admission_id = admission;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('status', 'admission_required');
  END IF;
  IF payload IS NULL OR octet_length(payload) = 0 OR octet_length(payload) > 65536 THEN
    RETURN jsonb_build_object('status', 'admission_digest_mismatch');
  END IF;
  artifact := encode(sha256(payload), 'hex');
  IF artifact <> existing.artifact_digest THEN
    RETURN jsonb_build_object('status', 'admission_digest_mismatch');
  END IF;
  BEGIN
    idx := 8;
    IF octet_length(payload) < 8
       OR substring(payload FROM 1 FOR 4) <> '\x0061736d'::bytea
       OR substring(payload FROM 5 FOR 4) <> '\x0d000100'::bytea THEN
      RAISE EXCEPTION 'malformed_component' USING ERRCODE = '22000';
    END IF;
    WHILE idx < octet_length(payload) LOOP
      SELECT decoded.val, decoded.nxt INTO section_id, idx
      FROM pgagent_wasm.read_leb128(payload, idx) AS decoded;
      SELECT decoded.val, decoded.nxt, decoded.leb INTO section_size, idx, size_leb
      FROM pgagent_wasm.read_leb128(payload, idx) AS decoded;
      IF section_id < 0 OR section_id > 255 OR section_size < 0 OR idx + section_size > octet_length(payload) THEN
        RAISE EXCEPTION 'malformed_component' USING ERRCODE = '22000';
      END IF;
      body := substring(payload FROM idx + 1 FOR section_size);
      idx := idx + section_size;
      rec := set_byte('\x00'::bytea, 0, section_id) || size_leb || body;
      IF section_id = 10 THEN
        imports := imports || rec;
      ELSIF section_id = 11 THEN
        exports := exports || rec;
      ELSIF section_id = 0 THEN
        SELECT decoded.val, decoded.nxt INTO name_len, name_end
        FROM pgagent_wasm.read_leb128(body, 0) AS decoded;
        IF name_len < 0 OR name_end + name_len > octet_length(body) THEN
          RAISE EXCEPTION 'malformed_component' USING ERRCODE = '22000';
        END IF;
        section_name := substring(body FROM name_end + 1 FOR name_len);
        IF section_name = convert_to('pgagent:component', 'UTF8') THEN
          decl_count := decl_count + 1;
          declarations := declarations || rec;
          decl_json := substring(body FROM name_end + name_len + 1);
        END IF;
      END IF;
    END LOOP;
  EXCEPTION
    WHEN SQLSTATE '22000' THEN
      RETURN jsonb_build_object('status', 'admission_digest_mismatch');
  END;
  IF decl_count <> 1 THEN
    RETURN jsonb_build_object('status', 'admission_digest_mismatch');
  END IF;
  reason := pgagent_wasm.classify_declaration(decl_json);
  IF reason IS NOT NULL THEN
    RETURN jsonb_build_object('status', 'admission_digest_mismatch');
  END IF;
  decl := convert_from(decl_json, 'UTF8')::jsonb;
  IF (decl ->> 'profile') IS DISTINCT FROM existing.profile_id THEN
    RETURN jsonb_build_object('status', 'admission_digest_mismatch');
  END IF;
  package := decl #>> '{component,package}';
  version_text := decl #>> '{component,version}';
  world := decl #>> '{component,world}';
  abi := package || '@' || version_text || '#' || world;
  span := pgagent_wasm.array_span(convert_from(decl_json, 'UTF8'), 'capabilities');
  IF span IS NULL OR abi <> existing.abi_coordinate THEN
    RETURN jsonb_build_object('status', 'admission_digest_mismatch');
  END IF;
  IF existing.profile_id = 'v29-wasm-host-admission-profile-v1' THEN
    sections := jsonb_build_object(
      'capabilities', pgagent_wasm.host_section_digest('capabilities', ARRAY[span]),
      'exports', pgagent_wasm.host_section_digest('exports', exports),
      'imports', pgagent_wasm.host_section_digest('imports', imports),
      'pgagent_component', pgagent_wasm.host_section_digest('pgagent_component', declarations)
    );
  ELSE
    sections := jsonb_build_object(
      'capabilities', pgagent_wasm.section_digest('capabilities', ARRAY[span]),
      'exports', pgagent_wasm.section_digest('exports', exports),
      'imports', pgagent_wasm.section_digest('imports', imports),
      'pgagent_component', pgagent_wasm.section_digest('pgagent_component', declarations)
    );
  END IF;
  IF sections <> existing.section_digests THEN
    RETURN jsonb_build_object('status', 'admission_digest_mismatch');
  END IF;
  RETURN jsonb_build_object(
    'abi_coordinate', existing.abi_coordinate,
    'admission_context_digest', existing.admission_context_digest,
    'admission_id', existing.admission_id::text,
    'artifact_digest', existing.artifact_digest,
    'expected_contract_id', existing.expected_contract_id,
    'expected_wit_source_digest', existing.expected_wit_source_digest,
    'parser_coordinate', existing.parser_coordinate,
    'profile_id', existing.profile_id,
    'schema_id', existing.schema_id,
    'schema_version', existing.schema_version,
    'section_digests', existing.section_digests,
    'status', 'ok',
    'surface_digest', existing.surface_digest,
    'surface_model_version', existing.surface_model_version
  );
END;
$bind$;

ALTER TABLE pgagent_wasm.artifact_admissions
  DROP CONSTRAINT artifact_admissions_profile;
ALTER TABLE pgagent_wasm.artifact_admissions
  ADD CONSTRAINT artifact_admissions_profile CHECK (
    profile_id IN ('v29-wasm-admission-profile-v1', 'v29-wasm-host-admission-profile-v1')
    AND schema_id = 'v29-wasm-admission-declaration-v1'
    AND schema_version = 1
    AND surface_model_version = 1
    AND parser_coordinate IN (
      'wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0',
      'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0'
    )
    AND resolver_coordinate = parser_coordinate
    AND ((profile_id = 'v29-wasm-admission-profile-v1' AND expected_contract_id = 'pgagent:fiber-core@1.0.0#fiber')
      OR (profile_id = 'v29-wasm-host-admission-profile-v1' AND expected_contract_id = 'pgagent:fiber-host@1.1.0#fiber'))
  );
ALTER TABLE pgagent_wasm.artifact_admission_rejections
  DROP CONSTRAINT artifact_admission_rejections_profile;
ALTER TABLE pgagent_wasm.artifact_admission_rejections
  ADD CONSTRAINT artifact_admission_rejections_profile CHECK (
    profile_id IN ('v29-wasm-admission-profile-v1', 'v29-wasm-host-admission-profile-v1')
    AND schema_id = 'v29-wasm-admission-declaration-v1'
    AND schema_version = 1
    AND surface_model_version = 1
    AND parser_coordinate IN (
      'wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0',
      'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0'
    )
    AND ((profile_id = 'v29-wasm-admission-profile-v1' AND expected_contract_id = 'pgagent:fiber-core@1.0.0#fiber')
      OR (profile_id = 'v29-wasm-host-admission-profile-v1' AND expected_contract_id = 'pgagent:fiber-host@1.1.0#fiber'))
  );
ALTER TABLE pgagent_wasm.artifact_admissions
  DROP CONSTRAINT artifact_admissions_context;
ALTER TABLE pgagent_wasm.artifact_admissions
  ADD CONSTRAINT artifact_admissions_context CHECK (
    admission_context_digest ~ '^[0-9a-f]{64}$'
    AND ((profile_id = 'v29-wasm-admission-profile-v1'
          AND admission_context_digest = pgagent_wasm.admission_context_digest(
            profile_id, schema_id, schema_version, parser_coordinate, surface_model_version))
      OR (profile_id = 'v29-wasm-host-admission-profile-v1'
          AND admission_context_digest = pgagent_wasm.host_admission_context_digest(
            profile_id, schema_id, schema_version, parser_coordinate, surface_model_version)))
  );
ALTER TABLE pgagent_wasm.artifact_admission_rejections
  DROP CONSTRAINT artifact_admission_rejections_context;
ALTER TABLE pgagent_wasm.artifact_admission_rejections
  ADD CONSTRAINT artifact_admission_rejections_context CHECK (
    admission_context_digest ~ '^[0-9a-f]{64}$'
    AND ((profile_id = 'v29-wasm-admission-profile-v1'
          AND admission_context_digest = pgagent_wasm.admission_context_digest(
            profile_id, schema_id, schema_version, parser_coordinate, surface_model_version))
      OR (profile_id = 'v29-wasm-host-admission-profile-v1'
          AND admission_context_digest = pgagent_wasm.host_admission_context_digest(
            profile_id, schema_id, schema_version, parser_coordinate, surface_model_version)))
  );

ALTER TABLE v29_cordis.wasm_artifact_approvals
  DROP CONSTRAINT wasm_artifact_approvals_profile;
ALTER TABLE v29_cordis.wasm_artifact_approvals
  ADD CONSTRAINT wasm_artifact_approvals_profile CHECK (
    profile_id IN ('v29-wasm-admission-profile-v1', 'v29-wasm-host-admission-profile-v1')
    AND schema_id = 'v29-wasm-admission-declaration-v1'
    AND schema_version = 1
    AND surface_model_version = 1
    AND parser_coordinate IN (
      'wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0',
      'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0'
    )
    AND ((profile_id = 'v29-wasm-admission-profile-v1' AND expected_contract_id = 'pgagent:fiber-core@1.0.0#fiber')
      OR (profile_id = 'v29-wasm-host-admission-profile-v1' AND expected_contract_id = 'pgagent:fiber-host@1.1.0#fiber'))
  );
ALTER TABLE v29_cordis.wasm_artifact_approvals
  DROP CONSTRAINT wasm_artifact_approvals_context;
ALTER TABLE v29_cordis.wasm_artifact_approvals
  ADD CONSTRAINT wasm_artifact_approvals_context CHECK (
    ((profile_id = 'v29-wasm-admission-profile-v1' AND admission_context_digest IN (
      '3fdd25bf1a224773603176c93c6ed80693a3fe5a6b6bcc6150a8ff08988b0700',
      'cf9cdfa0535c9dff5d8f4a0af2b3a13320930c12fb48bd43b86a524e3942959b'))
      OR (profile_id = 'v29-wasm-host-admission-profile-v1'
          AND admission_context_digest = '18001ec414b8f3260549cfa41444fd560dfdb68f6d5ba4371596c5c0874c7923'))
  );

ALTER FUNCTION pgagent_wasm.host_admission_context_digest(text, text, integer, text, integer) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.host_section_digest(text, bytea[]) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.classify_declaration(bytea) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.record_rejection(text, text, text) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.artifact_admit(bytea) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.admission_binding(uuid, bytea) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.host_admission_context_digest(text, text, integer, text, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.host_section_digest(text, bytea[]) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.classify_declaration(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.record_rejection(text, text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.artifact_admit(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.admission_binding(uuid, bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm.artifact_admit(bytea) TO v29_loader_admin;
GRANT EXECUTE ON FUNCTION pgagent_wasm.admission_binding(uuid, bytea) TO v29_cordis_executor;
-- v29-migration-step-end: 0027_wasm_host_admission
