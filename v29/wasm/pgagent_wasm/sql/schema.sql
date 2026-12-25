-- v29-migration-step: 0014_wasm_admission
CREATE SCHEMA pgagent_wasm AUTHORIZATION v29_wasm_extension_owner;
REVOKE ALL ON SCHEMA pgagent_wasm FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA pgagent_wasm TO v29_migration_admin;
GRANT USAGE ON SCHEMA pgagent_wasm TO v29_runtime, v29_loader_admin, v29_wasm_executor, v29_wasm_receipt_writer, v29_readonly, v29_cordis_executor;
ALTER DEFAULT PRIVILEGES FOR ROLE v29_wasm_extension_owner IN SCHEMA pgagent_wasm
  REVOKE ALL ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE v29_wasm_extension_owner IN SCHEMA pgagent_wasm
  REVOKE ALL ON FUNCTIONS FROM PUBLIC;

CREATE FUNCTION pgagent_wasm.reject_append_only_change()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $$
BEGIN
  RAISE EXCEPTION '% is append-only', TG_TABLE_NAME USING ERRCODE = '55000';
END;
$$;
ALTER FUNCTION pgagent_wasm.reject_append_only_change() OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.reject_append_only_change() FROM PUBLIC;

CREATE TABLE pgagent_wasm.expected_wit_contracts (
  contract_id text NOT NULL,
  expected_wit_source_digest text NOT NULL,
  expected_surface_digest text NOT NULL,
  parser_coordinate text NOT NULL,
  surface_model_version integer NOT NULL,
  package text NOT NULL,
  version text NOT NULL,
  world text NOT NULL,
  contract_document_digest text NOT NULL,
  registered_at timestamptz NOT NULL DEFAULT now(),
  registered_by text NOT NULL,
  CONSTRAINT expected_wit_contracts_pkey PRIMARY KEY (contract_id),
  CONSTRAINT expected_wit_contracts_digest_hex CHECK (
    expected_wit_source_digest ~ '^[0-9a-f]{64}$'
    AND expected_surface_digest ~ '^[0-9a-f]{64}$'
    AND contract_document_digest ~ '^[0-9a-f]{64}$'
  ),
  CONSTRAINT expected_wit_contracts_parser CHECK (
    parser_coordinate = 'wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0'
  ),
  CONSTRAINT expected_wit_contracts_surface_model CHECK (surface_model_version = 1),
  CONSTRAINT expected_wit_contracts_identity CHECK (
    contract_id = package || '@' || version || '#' || world
    AND package ~ '^[a-z][a-z0-9]*(?:-[a-z0-9]+)*:[a-z][a-z0-9]*(?:-[a-z0-9]+)*$'
    AND version ~ '^(0|[1-9][0-9]*)[.](0|[1-9][0-9]*)[.](0|[1-9][0-9]*)$'
    AND world ~ '^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$'
  )
);
ALTER TABLE pgagent_wasm.expected_wit_contracts OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON TABLE pgagent_wasm.expected_wit_contracts FROM PUBLIC;
GRANT SELECT ON TABLE pgagent_wasm.expected_wit_contracts TO
  v29_loader_admin, v29_cordis_executor, v29_wasm_executor, v29_readonly;
CREATE TRIGGER expected_wit_contracts_no_update
  BEFORE UPDATE ON pgagent_wasm.expected_wit_contracts
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER expected_wit_contracts_no_delete
  BEFORE DELETE ON pgagent_wasm.expected_wit_contracts
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER expected_wit_contracts_no_truncate
  BEFORE TRUNCATE ON pgagent_wasm.expected_wit_contracts
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
-- Layer B admission. Version 13 stays the runtime successor step.
CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA public;

CREATE FUNCTION pgagent_wasm.be32(n integer)
RETURNS bytea
LANGUAGE plpgsql
IMMUTABLE
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $be32$
BEGIN
  RETURN set_byte(set_byte(set_byte(set_byte('\x00000000'::bytea,
    0, (n >> 24) & 255),
    1, (n >> 16) & 255),
    2, (n >> 8) & 255),
    3, n & 255);
END;
$be32$;

CREATE FUNCTION pgagent_wasm.be64(n integer)
RETURNS bytea
LANGUAGE sql
IMMUTABLE
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $be64$
  SELECT '\x00000000'::bytea || pgagent_wasm.be32(n);
$be64$;

CREATE FUNCTION pgagent_wasm.json_quote(input text)
RETURNS text
LANGUAGE plpgsql
IMMUTABLE
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $jq$
DECLARE
  i integer := 1;
  n integer := length(input);
  ch text;
  code integer;
  out text := '"';
BEGIN
  WHILE i <= n LOOP
    ch := substr(input, i, 1);
    code := ascii(ch);
    IF ch = '"' THEN
      out := out || chr(92) || '"';
    ELSIF ch = '\' THEN
      out := out || chr(92) || chr(92);
    ELSIF ch = E'\b' THEN
      out := out || chr(92) || 'b';
    ELSIF ch = E'\f' THEN
      out := out || chr(92) || 'f';
    ELSIF ch = E'\n' THEN
      out := out || chr(92) || 'n';
    ELSIF ch = E'\r' THEN
      out := out || chr(92) || 'r';
    ELSIF ch = E'\t' THEN
      out := out || chr(92) || 't';
    ELSIF code < 32 THEN
      out := out || chr(92) || 'u00' || lpad(to_hex(code), 2, '0');
    ELSE
      out := out || ch;
    END IF;
    i := i + 1;
  END LOOP;
  RETURN out || '"';
END;
$jq$;

CREATE FUNCTION pgagent_wasm.canonical_json(doc jsonb)
RETURNS text
LANGUAGE plpgsql
IMMUTABLE
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $cj$
DECLARE
  kind text;
  key text;
  item jsonb;
  part text;
  parts text[] := ARRAY[]::text[];
  num text;
BEGIN
  IF doc IS NULL THEN
    RETURN NULL;
  END IF;
  kind := jsonb_typeof(doc);
  IF kind = 'object' THEN
    FOR key IN SELECT jsonb_object_keys(doc) AS object_key ORDER BY 1 LOOP
      part := pgagent_wasm.canonical_json(doc -> key);
      IF part IS NULL THEN
        RETURN NULL;
      END IF;
      parts := parts || (pgagent_wasm.json_quote(key) || ':' || part);
    END LOOP;
    RETURN '{' || array_to_string(parts, ',') || '}';
  ELSIF kind = 'array' THEN
    FOR item IN SELECT jsonb_array_elements(doc) LOOP
      part := pgagent_wasm.canonical_json(item);
      IF part IS NULL THEN
        RETURN NULL;
      END IF;
      parts := parts || part;
    END LOOP;
    RETURN '[' || array_to_string(parts, ',') || ']';
  ELSIF kind = 'string' THEN
    RETURN pgagent_wasm.json_quote(doc #>> '{}');
  ELSIF kind = 'number' THEN
    num := doc #>> '{}';
    IF num !~ '^-?(0|[1-9][0-9]*)$' THEN
      RETURN NULL;
    END IF;
    RETURN num;
  END IF;
  RETURN NULL;
END;
$cj$;

CREATE FUNCTION pgagent_wasm.admission_context_digest(profile_id text, schema_id text, schema_version integer, parser_coordinate text, surface_model_version integer)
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
  payload := convert_to('v29-wasm-admission-profile-v1/admission-context', 'UTF8') || '\x00'::bytea
    || pgagent_wasm.be64(octet_length(profile_raw)) || profile_raw
    || pgagent_wasm.be64(octet_length(schema_raw)) || schema_raw
    || pgagent_wasm.be32(schema_version)
    || pgagent_wasm.be64(octet_length(parser_raw)) || parser_raw
    || pgagent_wasm.be32(surface_model_version);
  RETURN encode(sha256(payload), 'hex');
END;
$ctx$;

CREATE FUNCTION pgagent_wasm.uuid5_url(name text)
RETURNS uuid
LANGUAGE plpgsql
IMMUTABLE
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $u5$
DECLARE
  hashed bytea;
BEGIN
  hashed := public.digest(decode('6ba7b8119dad11d180b400c04fd430c8', 'hex') || convert_to(name, 'UTF8'), 'sha1');
  hashed := set_byte(hashed, 6, (get_byte(hashed, 6) & 15) | 80);
  hashed := set_byte(hashed, 8, (get_byte(hashed, 8) & 63) | 128);
  RETURN encode(substring(hashed FROM 1 FOR 16), 'hex')::uuid;
END;
$u5$;

CREATE FUNCTION pgagent_wasm.section_digests_closed(doc jsonb)
RETURNS boolean
LANGUAGE sql
IMMUTABLE
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $sdc$
  SELECT doc IS NOT NULL
    AND jsonb_typeof(doc) = 'object'
    AND (
      SELECT coalesce(array_agg(object_key ORDER BY object_key), ARRAY[]::text[])
      FROM jsonb_object_keys(doc) AS object_key
    ) = ARRAY['capabilities', 'exports', 'imports', 'pgagent_component']::text[]
    AND (
      SELECT coalesce(bool_and(value ~ '^[0-9a-f]{64}$'), false)
      FROM jsonb_each_text(doc)
    );
$sdc$;

CREATE FUNCTION pgagent_wasm.closed_response(doc jsonb)
RETURNS bytea
LANGUAGE plpgsql
IMMUTABLE
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $resp$
DECLARE
  body text;
BEGIN
  body := pgagent_wasm.canonical_json(doc);
  IF body IS NULL THEN
    RAISE EXCEPTION 'response is not canonical' USING ERRCODE = '22023';
  END IF;
  RETURN convert_to(body, 'UTF8');
END;
$resp$;

CREATE FUNCTION pgagent_wasm.declaration_has_duplicate_key(payload text)
RETURNS boolean
LANGUAGE plpgsql
IMMUTABLE
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $dup$
DECLARE
  n integer := length(payload);
  i integer := 1;
  j integer;
  ch text;
  depth integer;
  max_depth integer;
  in_string boolean := false;
  escape boolean := false;
  obj text;
  k integer;
  key text;
  keys text[];
  key_escape boolean;
BEGIN
  WHILE i <= n LOOP
    ch := substr(payload, i, 1);
    IF in_string THEN
      IF escape THEN
        escape := false;
      ELSIF ch = '\' THEN
        escape := true;
      ELSIF ch = '"' THEN
        in_string := false;
      END IF;
      i := i + 1;
    ELSIF ch = '"' THEN
      in_string := true;
      escape := false;
      i := i + 1;
    ELSIF ch = '{' THEN
      j := i + 1;
      depth := 1;
      max_depth := 1;
      in_string := false;
      escape := false;
      WHILE j <= n AND depth > 0 LOOP
        ch := substr(payload, j, 1);
        IF in_string THEN
          IF escape THEN
            escape := false;
          ELSIF ch = '\' THEN
            escape := true;
          ELSIF ch = '"' THEN
            in_string := false;
          END IF;
        ELSIF ch = '"' THEN
          in_string := true;
          escape := false;
        ELSIF ch = '{' THEN
          depth := depth + 1;
          IF depth > max_depth THEN
            max_depth := depth;
          END IF;
        ELSIF ch = '}' THEN
          depth := depth - 1;
        END IF;
        j := j + 1;
      END LOOP;
      IF max_depth = 1 AND depth = 0 THEN
        obj := substr(payload, i, j - i);
        keys := ARRAY[]::text[];
        k := 2;
        WHILE k < length(obj) LOOP
          IF substr(obj, k, 1) = '"' THEN
            key := '';
            key_escape := false;
            k := k + 1;
            WHILE k <= length(obj) LOOP
              ch := substr(obj, k, 1);
              IF key_escape THEN
                key := key || ch;
                key_escape := false;
              ELSIF ch = '\' THEN
                key := key || ch;
                key_escape := true;
              ELSIF ch = '"' THEN
                EXIT;
              ELSE
                key := key || ch;
              END IF;
              k := k + 1;
            END LOOP;
            k := k + 1;
            WHILE k <= length(obj) AND substr(obj, k, 1) IN (' ', E'\t', E'\n', E'\r') LOOP
              k := k + 1;
            END LOOP;
            IF k <= length(obj) AND substr(obj, k, 1) = ':' THEN
              IF key = ANY (keys) THEN
                RETURN true;
              END IF;
              keys := keys || key;
            END IF;
          END IF;
          k := k + 1;
        END LOOP;
        i := j;
        in_string := false;
        escape := false;
      ELSE
        i := i + 1;
        in_string := false;
        escape := false;
      END IF;
    ELSE
      i := i + 1;
    END IF;
  END LOOP;
  RETURN false;
END;
$dup$;

CREATE FUNCTION pgagent_wasm.read_leb128(payload bytea, start integer)
RETURNS TABLE (val integer, nxt integer, leb bytea)
LANGUAGE plpgsql
IMMUTABLE
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $leb$
DECLARE
  acc bigint := 0;
  shift integer := 0;
  index integer := start;
  byte integer;
  raw bytea := ''::bytea;
BEGIN
  LOOP
    IF index < 0 OR index >= octet_length(payload) OR shift > 28 THEN
      RAISE EXCEPTION 'malformed_component' USING ERRCODE = '22000';
    END IF;
    byte := get_byte(payload, index);
    raw := raw || set_byte('\x00'::bytea, 0, byte);
    index := index + 1;
    acc := acc | (((byte & 127)::bigint) << shift);
    IF acc > 2147483647 THEN
      RAISE EXCEPTION 'malformed_component' USING ERRCODE = '22000';
    END IF;
    IF byte < 128 THEN
      val := acc::integer;
      nxt := index;
      leb := raw;
      RETURN NEXT;
      RETURN;
    END IF;
    shift := shift + 7;
  END LOOP;
END;
$leb$;

CREATE FUNCTION pgagent_wasm.section_digest(section_key text, records bytea[])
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
  RETURN encode(sha256(convert_to('v29-wasm-admission-profile-v1/section', 'UTF8') || '\x00'::bytea || payload), 'hex');
END;
$sec$;

CREATE FUNCTION pgagent_wasm.array_span(document text, span_key text)
RETURNS bytea
LANGUAGE plpgsql
IMMUTABLE
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $span$
DECLARE
  token text := pgagent_wasm.json_quote(span_key) || ':';
  pos integer;
  rest text;
  i integer := 1;
  depth integer := 0;
  ch text;
  in_string boolean := false;
  escape boolean := false;
BEGIN
  pos := position(token IN document);
  IF pos = 0 THEN
    RETURN NULL;
  END IF;
  rest := substr(document, pos + length(token));
  IF left(rest, 1) <> '[' THEN
    RETURN NULL;
  END IF;
  WHILE i <= length(rest) LOOP
    ch := substr(rest, i, 1);
    IF in_string THEN
      IF escape THEN
        escape := false;
      ELSIF ch = '\' THEN
        escape := true;
      ELSIF ch = '"' THEN
        in_string := false;
      END IF;
    ELSE
      IF ch = '"' THEN
        in_string := true;
      ELSIF ch = '[' THEN
        depth := depth + 1;
      ELSIF ch = ']' THEN
        depth := depth - 1;
        IF depth = 0 THEN
          RETURN convert_to(substr(rest, 1, i), 'UTF8');
        END IF;
      END IF;
    END IF;
    i := i + 1;
  END LOOP;
  RETURN NULL;
END;
$span$;

CREATE FUNCTION pgagent_wasm.classify_declaration(payload bytea)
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
  IF jsonb_typeof(doc -> 'profile') <> 'string' OR (doc ->> 'profile') <> 'v29-wasm-admission-profile-v1' THEN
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

CREATE FUNCTION pgagent_wasm.record_rejection(artifact text, contract_id text, reason text)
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
    'wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0',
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
    'wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0',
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

CREATE FUNCTION pgagent_wasm.artifact_admit(envelope bytea)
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
     OR parser <> 'wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0' THEN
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
  IF resolver <> 'wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0' THEN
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
    'wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0',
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
      'wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0',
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

ALTER FUNCTION pgagent_wasm.be32(integer) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.be64(integer) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.json_quote(text) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.canonical_json(jsonb) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.admission_context_digest(text, text, integer, text, integer) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.uuid5_url(text) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.section_digests_closed(jsonb) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.closed_response(jsonb) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.declaration_has_duplicate_key(text) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.read_leb128(bytea, integer) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.section_digest(text, bytea[]) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.array_span(text, text) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.classify_declaration(bytea) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.record_rejection(text, text, text) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.artifact_admit(bytea) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.be32(integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.be64(integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.json_quote(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.canonical_json(jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.admission_context_digest(text, text, integer, text, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.uuid5_url(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.section_digests_closed(jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.closed_response(jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.declaration_has_duplicate_key(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.read_leb128(bytea, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.section_digest(text, bytea[]) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.array_span(text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.classify_declaration(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.record_rejection(text, text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.artifact_admit(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm.artifact_admit(bytea) TO v29_loader_admin;

CREATE TABLE pgagent_wasm.artifact_admissions (
  admission_id uuid NOT NULL,
  admission_context_digest text NOT NULL,
  profile_id text NOT NULL,
  schema_id text NOT NULL,
  schema_version integer NOT NULL,
  parser_coordinate text NOT NULL,
  surface_model_version integer NOT NULL,
  artifact_digest text NOT NULL,
  expected_contract_id text NOT NULL,
  expected_wit_source_digest text NOT NULL,
  abi_coordinate text NOT NULL,
  component_package text NOT NULL,
  component_version text NOT NULL,
  component_world text NOT NULL,
  surface_digest text NOT NULL,
  section_digests jsonb NOT NULL,
  resolver_coordinate text NOT NULL,
  resolver_digest text NOT NULL,
  admitted_at timestamptz NOT NULL DEFAULT now(),
  admitted_by text NOT NULL,
  CONSTRAINT artifact_admissions_pkey PRIMARY KEY (admission_id),
  CONSTRAINT artifact_admissions_determinism UNIQUE (
    admission_context_digest, artifact_digest, expected_contract_id, expected_wit_source_digest, abi_coordinate
  ),
  CONSTRAINT artifact_admissions_profile CHECK (
    profile_id = 'v29-wasm-admission-profile-v1'
    AND schema_id = 'v29-wasm-admission-declaration-v1'
    AND schema_version = 1
    AND surface_model_version = 1
    AND parser_coordinate = 'wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0'
    AND resolver_coordinate = parser_coordinate
  ),
  CONSTRAINT artifact_admissions_context CHECK (
    admission_context_digest ~ '^[0-9a-f]{64}$'
    AND admission_context_digest = pgagent_wasm.admission_context_digest(
      profile_id, schema_id, schema_version, parser_coordinate, surface_model_version
    )
  ),
  CONSTRAINT artifact_admissions_hex CHECK (
    artifact_digest ~ '^[0-9a-f]{64}$'
    AND expected_wit_source_digest ~ '^[0-9a-f]{64}$'
    AND surface_digest ~ '^[0-9a-f]{64}$'
    AND resolver_digest ~ '^[0-9a-f]{64}$'
  ),
  CONSTRAINT artifact_admissions_abi CHECK (
    abi_coordinate = component_package || '@' || component_version || '#' || component_world
  ),
  CONSTRAINT artifact_admissions_sections CHECK (pgagent_wasm.section_digests_closed(section_digests)),
  CONSTRAINT artifact_admissions_id CHECK (
    admission_id = pgagent_wasm.uuid5_url(
      'v29-wasm-admission:' || admission_context_digest || ':' || artifact_digest || ':' || expected_contract_id
    )
  )
);
ALTER TABLE pgagent_wasm.artifact_admissions OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON TABLE pgagent_wasm.artifact_admissions FROM PUBLIC;
GRANT SELECT ON TABLE pgagent_wasm.artifact_admissions TO v29_readonly;
CREATE TRIGGER artifact_admissions_no_update
  BEFORE UPDATE ON pgagent_wasm.artifact_admissions
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER artifact_admissions_no_delete
  BEFORE DELETE ON pgagent_wasm.artifact_admissions
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER artifact_admissions_no_truncate
  BEFORE TRUNCATE ON pgagent_wasm.artifact_admissions
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

CREATE TABLE pgagent_wasm.artifact_admission_rejections (
  rejection_id uuid NOT NULL,
  admission_context_digest text NOT NULL,
  profile_id text NOT NULL,
  schema_id text NOT NULL,
  schema_version integer NOT NULL,
  parser_coordinate text NOT NULL,
  surface_model_version integer NOT NULL,
  artifact_digest text,
  expected_contract_id text,
  reason_code text NOT NULL,
  detail jsonb NOT NULL,
  rejected_at timestamptz NOT NULL DEFAULT now(),
  rejected_by text NOT NULL,
  CONSTRAINT artifact_admission_rejections_pkey PRIMARY KEY (rejection_id),
  CONSTRAINT artifact_admission_rejections_profile CHECK (
    profile_id = 'v29-wasm-admission-profile-v1'
    AND schema_id = 'v29-wasm-admission-declaration-v1'
    AND schema_version = 1
    AND surface_model_version = 1
    AND parser_coordinate = 'wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0'
  ),
  CONSTRAINT artifact_admission_rejections_context CHECK (
    admission_context_digest ~ '^[0-9a-f]{64}$'
    AND admission_context_digest = pgagent_wasm.admission_context_digest(
      profile_id, schema_id, schema_version, parser_coordinate, surface_model_version
    )
  ),
  CONSTRAINT artifact_admission_rejections_hex CHECK (
    artifact_digest IS NULL OR artifact_digest ~ '^[0-9a-f]{64}$'
  ),
  CONSTRAINT artifact_admission_rejections_detail CHECK (jsonb_typeof(detail) = 'object'),
  CONSTRAINT artifact_admission_rejections_reason CHECK (reason_code IN (
    'missing_component_declaration',
    'duplicate_component_declaration',
    'noncanonical_encoding',
    'noncanonical_array_order',
    'unknown_field',
    'duplicate_key',
    'schema_version_unsupported',
    'unsupported_profile',
    'invalid_component_identity',
    'binary_size_limit',
    'declaration_size_limit',
    'import_count_limit',
    'export_count_limit',
    'capability_count_limit',
    'string_size_limit',
    'capabilities_not_empty',
    'unexpected_component_section_count',
    'admission_conflict',
    'resolver_coordinate_unsupported',
    'expected_contract_mismatch',
    'expected_contract_absent',
    'imports_mismatch',
    'exports_mismatch',
    'unsupported_parser_coordinate',
    'unsupported_surface_model_version',
    'missing_field',
    'invalid_type',
    'invalid_string',
    'schema_mismatch',
    'duplicate_entry',
    'malformed_component',
    'bom_not_allowed',
    'invalid_utf8',
    'leading_whitespace'
  )),
  CONSTRAINT artifact_admission_rejections_id CHECK (
    rejection_id = pgagent_wasm.uuid5_url(
      'v29-wasm-rejection:' || admission_context_digest || ':' || coalesce(artifact_digest, '') || ':'
      || coalesce(expected_contract_id, '') || ':' || reason_code
    )
  )
);
ALTER TABLE pgagent_wasm.artifact_admission_rejections OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON TABLE pgagent_wasm.artifact_admission_rejections FROM PUBLIC;
GRANT SELECT ON TABLE pgagent_wasm.artifact_admission_rejections TO v29_readonly;
CREATE TRIGGER artifact_admission_rejections_no_update
  BEFORE UPDATE ON pgagent_wasm.artifact_admission_rejections
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER artifact_admission_rejections_no_delete
  BEFORE DELETE ON pgagent_wasm.artifact_admission_rejections
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER artifact_admission_rejections_no_truncate
  BEFORE TRUNCATE ON pgagent_wasm.artifact_admission_rejections
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

-- Readers and the contract-pin writer. artifact_admission_verify stays out of this step.
CREATE FUNCTION pgagent_wasm.expected_contract_register(envelope bytea)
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
  IF parser_text <> 'wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0' THEN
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

CREATE FUNCTION pgagent_wasm.artifact_admission_get(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $get$
<<fn>>
DECLARE
  body text;
  doc jsonb;
  keys text[];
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
  IF keys IS DISTINCT FROM ARRAY['admission_id', 'v']::text[] THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  IF jsonb_typeof(doc -> 'v') <> 'number' OR (doc ->> 'v') <> '1'
     OR jsonb_typeof(doc -> 'admission_id') <> 'string'
     OR (doc ->> 'admission_id') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  admission := (doc ->> 'admission_id')::uuid;
  SELECT * INTO existing
    FROM pgagent_wasm.artifact_admissions AS pin
   WHERE pin.admission_id = fn.admission;
  IF NOT FOUND THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'admission_absent'));
  END IF;
  RETURN pgagent_wasm.closed_response(jsonb_build_object(
    'abi_coordinate', existing.abi_coordinate,
    'admission_context_digest', existing.admission_context_digest,
    'admission_id', existing.admission_id::text,
    'admitted_at', to_char(existing.admitted_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
    'admitted_by', existing.admitted_by,
    'artifact_digest', existing.artifact_digest,
    'component_package', existing.component_package,
    'component_version', existing.component_version,
    'component_world', existing.component_world,
    'expected_contract_id', existing.expected_contract_id,
    'expected_wit_source_digest', existing.expected_wit_source_digest,
    'parser_coordinate', existing.parser_coordinate,
    'profile_id', existing.profile_id,
    'resolver_coordinate', existing.resolver_coordinate,
    'resolver_digest', existing.resolver_digest,
    'schema_id', existing.schema_id,
    'schema_version', existing.schema_version,
    'section_digests', existing.section_digests,
    'surface_digest', existing.surface_digest,
    'surface_model_version', existing.surface_model_version
  ));
END;
$get$;

CREATE FUNCTION pgagent_wasm.artifact_admission_rules()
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
    'parser_coordinate', 'wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0',
    'profile_id', 'v29-wasm-admission-profile-v1',
    'schema_id', 'v29-wasm-admission-declaration-v1',
    'schema_version', 1,
    'string_limit', 256,
    'surface_model_version', 1,
    'v', 1
  ));
$rules$;

ALTER FUNCTION pgagent_wasm.expected_contract_register(bytea) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.artifact_admission_get(bytea) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.artifact_admission_rules() OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.expected_contract_register(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.artifact_admission_get(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.artifact_admission_rules() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm.expected_contract_register(bytea) TO v29_migration_admin;
GRANT EXECUTE ON FUNCTION pgagent_wasm.artifact_admission_get(bytea) TO v29_loader_admin, v29_readonly;
GRANT EXECUTE ON FUNCTION pgagent_wasm.artifact_admission_rules() TO v29_readonly, v29_loader_admin, v29_migration_admin, v29_wasm_executor, v29_cordis_executor;

-- Cross-schema read for the cordis approval writer. No table grant is added.
CREATE FUNCTION pgagent_wasm.admission_binding(admission uuid, payload bytea)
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
  package := decl #>> '{component,package}';
  version_text := decl #>> '{component,version}';
  world := decl #>> '{component,world}';
  abi := package || '@' || version_text || '#' || world;
  span := pgagent_wasm.array_span(convert_from(decl_json, 'UTF8'), 'capabilities');
  IF span IS NULL OR abi <> existing.abi_coordinate THEN
    RETURN jsonb_build_object('status', 'admission_digest_mismatch');
  END IF;
  sections := jsonb_build_object(
    'capabilities', pgagent_wasm.section_digest('capabilities', ARRAY[span]),
    'exports', pgagent_wasm.section_digest('exports', exports),
    'imports', pgagent_wasm.section_digest('imports', imports),
    'pgagent_component', pgagent_wasm.section_digest('pgagent_component', declarations)
  );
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

ALTER FUNCTION pgagent_wasm.admission_binding(uuid, bytea) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.admission_binding(uuid, bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm.admission_binding(uuid, bytea) TO v29_cordis_executor;
GRANT EXECUTE ON FUNCTION pgagent_wasm.canonical_json(jsonb) TO v29_cordis_executor;
GRANT EXECUTE ON FUNCTION pgagent_wasm.closed_response(jsonb) TO v29_cordis_executor;
GRANT EXECUTE ON FUNCTION pgagent_wasm.declaration_has_duplicate_key(text) TO v29_cordis_executor;

CREATE FUNCTION v29_cordis.wasm_approval_uuid5(name text)
RETURNS uuid
LANGUAGE plpgsql
IMMUTABLE
SECURITY DEFINER
SET search_path = v29_cordis, pgagent_wasm, pg_catalog
AS $au5$
DECLARE
  hashed bytea;
BEGIN
  hashed := public.digest(decode('6ba7b8119dad11d180b400c04fd430c8', 'hex') || convert_to(name, 'UTF8'), 'sha1');
  hashed := set_byte(hashed, 6, (get_byte(hashed, 6) & 15) | 80);
  hashed := set_byte(hashed, 8, (get_byte(hashed, 8) & 63) | 128);
  RETURN encode(substring(hashed FROM 1 FOR 16), 'hex')::uuid;
END;
$au5$;

CREATE FUNCTION v29_cordis.wasm_approval_sections_closed(doc jsonb)
RETURNS boolean
LANGUAGE sql
IMMUTABLE
SECURITY DEFINER
SET search_path = v29_cordis, pgagent_wasm, pg_catalog
AS $asc$
  SELECT doc IS NOT NULL
    AND jsonb_typeof(doc) = 'object'
    AND (
      SELECT coalesce(array_agg(object_key ORDER BY object_key), ARRAY[]::text[])
      FROM jsonb_object_keys(doc) AS object_key
    ) = ARRAY['capabilities', 'exports', 'imports', 'pgagent_component']::text[]
    AND (
      SELECT coalesce(bool_and(value ~ '^[0-9a-f]{64}$'), false)
      FROM jsonb_each_text(doc)
    );
$asc$;

CREATE FUNCTION v29_cordis.wasm_artifact_approval_guard()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, pgagent_wasm, pg_catalog
AS $agd$
BEGIN
  IF TG_OP = 'DELETE' OR TG_OP = 'TRUNCATE' THEN
    RAISE EXCEPTION 'wasm artifact approval is append-only' USING ERRCODE = '55000';
  END IF;
  IF NEW.approval_id IS DISTINCT FROM OLD.approval_id
     OR NEW.admission_id IS DISTINCT FROM OLD.admission_id
     OR NEW.grant_seq IS DISTINCT FROM OLD.grant_seq
     OR NEW.admission_context_digest IS DISTINCT FROM OLD.admission_context_digest
     OR NEW.profile_id IS DISTINCT FROM OLD.profile_id
     OR NEW.schema_id IS DISTINCT FROM OLD.schema_id
     OR NEW.schema_version IS DISTINCT FROM OLD.schema_version
     OR NEW.parser_coordinate IS DISTINCT FROM OLD.parser_coordinate
     OR NEW.surface_model_version IS DISTINCT FROM OLD.surface_model_version
     OR NEW.artifact_digest IS DISTINCT FROM OLD.artifact_digest
     OR NEW.expected_contract_id IS DISTINCT FROM OLD.expected_contract_id
     OR NEW.expected_wit_source_digest IS DISTINCT FROM OLD.expected_wit_source_digest
     OR NEW.abi_coordinate IS DISTINCT FROM OLD.abi_coordinate
     OR NEW.surface_digest IS DISTINCT FROM OLD.surface_digest
     OR NEW.section_digests IS DISTINCT FROM OLD.section_digests
     OR NEW.approved_by IS DISTINCT FROM OLD.approved_by
     OR NEW.approved_at IS DISTINCT FROM OLD.approved_at THEN
    RAISE EXCEPTION 'wasm artifact approval binding is immutable' USING ERRCODE = '55000';
  END IF;
  IF NEW.state IS NOT DISTINCT FROM OLD.state
     AND NEW.state_changed_at IS NOT DISTINCT FROM OLD.state_changed_at
     AND NEW.state_reason IS NOT DISTINCT FROM OLD.state_reason
     AND NEW.superseded_by IS NOT DISTINCT FROM OLD.superseded_by
     AND NEW.revoked_by IS NOT DISTINCT FROM OLD.revoked_by THEN
    RETURN NEW;
  END IF;
  IF OLD.state = 'active' AND NEW.state = 'revoked'
     AND NEW.state_reason = 'revoked'
     AND NEW.revoked_by IS NOT NULL
     AND NEW.superseded_by IS NULL
     AND NEW.state_changed_at IS NOT NULL THEN
    RETURN NEW;
  END IF;
  IF OLD.state = 'active' AND NEW.state = 'superseded'
     AND NEW.state_reason = 'superseded'
     AND NEW.superseded_by IS NOT NULL
     AND NEW.revoked_by IS NULL
     AND NEW.state_changed_at IS NOT NULL THEN
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'wasm artifact approval state transition is closed' USING ERRCODE = '55000';
END;
$agd$;

CREATE TABLE v29_cordis.wasm_artifact_approvals (
  approval_id uuid NOT NULL,
  admission_id uuid NOT NULL,
  grant_seq integer NOT NULL,
  admission_context_digest text NOT NULL,
  profile_id text NOT NULL,
  schema_id text NOT NULL,
  schema_version integer NOT NULL,
  parser_coordinate text NOT NULL,
  surface_model_version integer NOT NULL,
  artifact_digest text NOT NULL,
  expected_contract_id text NOT NULL,
  expected_wit_source_digest text NOT NULL,
  abi_coordinate text NOT NULL,
  surface_digest text NOT NULL,
  section_digests jsonb NOT NULL,
  approved_by text NOT NULL,
  approved_at timestamptz NOT NULL DEFAULT now(),
  state text NOT NULL DEFAULT 'active',
  state_changed_at timestamptz,
  state_reason text,
  superseded_by uuid,
  revoked_by text,
  CONSTRAINT wasm_artifact_approvals_pkey PRIMARY KEY (approval_id),
  CONSTRAINT wasm_artifact_approvals_grant_positive CHECK (grant_seq >= 1),
  CONSTRAINT wasm_artifact_approvals_profile CHECK (
    profile_id = 'v29-wasm-admission-profile-v1'
    AND schema_id = 'v29-wasm-admission-declaration-v1'
    AND schema_version = 1
    AND surface_model_version = 1
    AND parser_coordinate = 'wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0'
  ),
  CONSTRAINT wasm_artifact_approvals_context CHECK (
    admission_context_digest = '3fdd25bf1a224773603176c93c6ed80693a3fe5a6b6bcc6150a8ff08988b0700'
  ),
  CONSTRAINT wasm_artifact_approvals_hex CHECK (
    artifact_digest ~ '^[0-9a-f]{64}$'
    AND expected_wit_source_digest ~ '^[0-9a-f]{64}$'
    AND surface_digest ~ '^[0-9a-f]{64}$'
  ),
  CONSTRAINT wasm_artifact_approvals_sections CHECK (v29_cordis.wasm_approval_sections_closed(section_digests)),
  CONSTRAINT wasm_artifact_approvals_id CHECK (
    approval_id = v29_cordis.wasm_approval_uuid5('v29-wasm-approval:' || admission_id::text || ':' || grant_seq::text)
  ),
  CONSTRAINT wasm_artifact_approvals_state CHECK (
    (state = 'active' AND state_reason IS NULL AND state_changed_at IS NULL AND superseded_by IS NULL AND revoked_by IS NULL)
    OR (state = 'revoked' AND state_reason = 'revoked' AND revoked_by IS NOT NULL AND superseded_by IS NULL AND state_changed_at IS NOT NULL)
    OR (state = 'superseded' AND state_reason = 'superseded' AND superseded_by IS NOT NULL AND revoked_by IS NULL AND state_changed_at IS NOT NULL AND superseded_by <> approval_id)
  )
);
CREATE UNIQUE INDEX wasm_artifact_approvals_one_active
  ON v29_cordis.wasm_artifact_approvals (admission_id)
  WHERE state = 'active';
ALTER TABLE v29_cordis.wasm_artifact_approvals OWNER TO v29_cordis_executor;
REVOKE ALL ON TABLE v29_cordis.wasm_artifact_approvals FROM PUBLIC;
GRANT SELECT ON TABLE v29_cordis.wasm_artifact_approvals TO v29_readonly;
CREATE TRIGGER wasm_artifact_approvals_guard
  BEFORE UPDATE ON v29_cordis.wasm_artifact_approvals
  FOR EACH ROW EXECUTE FUNCTION v29_cordis.wasm_artifact_approval_guard();
CREATE TRIGGER wasm_artifact_approvals_no_delete
  BEFORE DELETE ON v29_cordis.wasm_artifact_approvals
  FOR EACH ROW EXECUTE FUNCTION v29_cordis.wasm_artifact_approval_guard();
CREATE TRIGGER wasm_artifact_approvals_no_truncate
  BEFORE TRUNCATE ON v29_cordis.wasm_artifact_approvals
  FOR EACH STATEMENT EXECUTE FUNCTION v29_cordis.wasm_artifact_approval_guard();

CREATE FUNCTION v29_cordis.wasm_artifact_approve(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, pgagent_wasm, pg_catalog
AS $appr$
<<fn>>
DECLARE
  body text;
  doc jsonb;
  keys text[];
  admission uuid;
  surface text;
  raw bytea;
  binding jsonb;
  existing record;
  seq integer;
  approval uuid;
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
  IF keys IS DISTINCT FROM ARRAY['admission_id', 'artifact_b64', 'surface_digest', 'v']::text[] THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  IF jsonb_typeof(doc -> 'v') <> 'number' OR (doc ->> 'v') <> '1'
     OR jsonb_typeof(doc -> 'admission_id') <> 'string'
     OR jsonb_typeof(doc -> 'artifact_b64') <> 'string'
     OR jsonb_typeof(doc -> 'surface_digest') <> 'string'
     OR (doc ->> 'admission_id') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
     OR (doc ->> 'surface_digest') !~ '^[0-9a-f]{64}$' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  BEGIN
    raw := decode(doc ->> 'artifact_b64', 'base64');
  EXCEPTION
    WHEN others THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END;
  admission := (doc ->> 'admission_id')::uuid;
  surface := doc ->> 'surface_digest';
  binding := pgagent_wasm.admission_binding(fn.admission, raw);
  IF binding ->> 'status' <> 'ok' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', binding ->> 'status'));
  END IF;
  IF surface <> (binding ->> 'surface_digest') THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'admission_digest_mismatch'));
  END IF;
  PERFORM pg_advisory_xact_lock(829051014, hashtext('apr:' || fn.admission::text));
  SELECT * INTO existing
    FROM v29_cordis.wasm_artifact_approvals AS pin
   WHERE pin.admission_id = fn.admission AND pin.state = 'active';
  IF FOUND THEN
    IF existing.artifact_digest = (binding ->> 'artifact_digest')
       AND existing.surface_digest = (binding ->> 'surface_digest')
       AND existing.admission_context_digest = (binding ->> 'admission_context_digest')
       AND existing.expected_contract_id = (binding ->> 'expected_contract_id')
       AND existing.expected_wit_source_digest = (binding ->> 'expected_wit_source_digest')
       AND existing.abi_coordinate = (binding ->> 'abi_coordinate')
       AND existing.section_digests = (binding -> 'section_digests')
       AND existing.parser_coordinate = (binding ->> 'parser_coordinate') THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object(
        'approval_id', existing.approval_id::text,
        'disposition', 'replay',
        'grant_seq', existing.grant_seq
      ));
    END IF;
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'approval_id', existing.approval_id::text,
      'disposition', 'conflict',
      'reason_code', 'approval_conflict'
    ));
  END IF;
  SELECT coalesce(max(pin.grant_seq), 0) + 1 INTO seq
    FROM v29_cordis.wasm_artifact_approvals AS pin
   WHERE pin.admission_id = fn.admission;
  approval := v29_cordis.wasm_approval_uuid5('v29-wasm-approval:' || fn.admission::text || ':' || seq::text);
  INSERT INTO v29_cordis.wasm_artifact_approvals (
    approval_id, admission_id, grant_seq, admission_context_digest, profile_id, schema_id,
    schema_version, parser_coordinate, surface_model_version, artifact_digest, expected_contract_id,
    expected_wit_source_digest, abi_coordinate, surface_digest, section_digests, approved_by
  ) VALUES (
    fn.approval, fn.admission, seq,
    binding ->> 'admission_context_digest',
    binding ->> 'profile_id',
    binding ->> 'schema_id',
    (binding ->> 'schema_version')::integer,
    binding ->> 'parser_coordinate',
    (binding ->> 'surface_model_version')::integer,
    binding ->> 'artifact_digest',
    binding ->> 'expected_contract_id',
    binding ->> 'expected_wit_source_digest',
    binding ->> 'abi_coordinate',
    binding ->> 'surface_digest',
    binding -> 'section_digests',
    session_user::text
  );
  RETURN pgagent_wasm.closed_response(jsonb_build_object(
    'approval_id', fn.approval::text,
    'disposition', 'committed',
    'grant_seq', seq
  ));
END;
$appr$;

CREATE FUNCTION v29_cordis.wasm_artifact_approval_get(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, pgagent_wasm, pg_catalog
AS $aget$
<<fn>>
DECLARE
  body text;
  doc jsonb;
  keys text[];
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
  IF jsonb_typeof(doc -> 'v') <> 'number' OR (doc ->> 'v') <> '1' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  IF keys = ARRAY['approval_id', 'v']::text[] THEN
    IF (doc ->> 'approval_id') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
    END IF;
    SELECT * INTO existing
      FROM v29_cordis.wasm_artifact_approvals AS pin
     WHERE pin.approval_id = (doc ->> 'approval_id')::uuid;
  ELSIF keys = ARRAY['admission_id', 'v']::text[] THEN
    IF (doc ->> 'admission_id') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
    END IF;
    SELECT * INTO existing
      FROM v29_cordis.wasm_artifact_approvals AS pin
     WHERE pin.admission_id = (doc ->> 'admission_id')::uuid AND pin.state = 'active';
  ELSE
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  IF NOT FOUND THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'approval_absent'));
  END IF;
  RETURN pgagent_wasm.closed_response(jsonb_build_object(
    'abi_coordinate', existing.abi_coordinate,
    'admission_context_digest', existing.admission_context_digest,
    'admission_id', existing.admission_id::text,
    'approval_id', existing.approval_id::text,
    'approved_by', existing.approved_by,
    'artifact_digest', existing.artifact_digest,
    'expected_contract_id', existing.expected_contract_id,
    'expected_wit_source_digest', existing.expected_wit_source_digest,
    'grant_seq', existing.grant_seq,
    'parser_coordinate', existing.parser_coordinate,
    'profile_id', existing.profile_id,
    'schema_id', existing.schema_id,
    'schema_version', existing.schema_version,
    'section_digests', existing.section_digests,
    'state', existing.state,
    'surface_digest', existing.surface_digest,
    'surface_model_version', existing.surface_model_version
  ));
END;
$aget$;

CREATE FUNCTION v29_cordis.wasm_artifact_approval_revoke(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, pgagent_wasm, pg_catalog
AS $arev$
<<fn>>
DECLARE
  body text;
  doc jsonb;
  keys text[];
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
  IF keys IS DISTINCT FROM ARRAY['approval_id', 'v']::text[]
     OR jsonb_typeof(doc -> 'v') <> 'number' OR (doc ->> 'v') <> '1'
     OR (doc ->> 'approval_id') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  approval := (doc ->> 'approval_id')::uuid;
  PERFORM pg_advisory_xact_lock(829051014, hashtext('apk:' || fn.approval::text));
  SELECT * INTO existing
    FROM v29_cordis.wasm_artifact_approvals AS pin
   WHERE pin.approval_id = fn.approval
   FOR UPDATE;
  IF NOT FOUND THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'approval_absent'));
  END IF;
  IF existing.state = 'revoked' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('approval_id', fn.approval::text, 'disposition', 'replay'));
  END IF;
  IF existing.state <> 'active' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'approval_id', fn.approval::text, 'disposition', 'conflict', 'reason_code', 'approval_inactive'
    ));
  END IF;
  UPDATE v29_cordis.wasm_artifact_approvals
     SET state = 'revoked',
         state_reason = 'revoked',
         state_changed_at = now(),
         revoked_by = session_user::text
   WHERE approval_id = fn.approval;
  RETURN pgagent_wasm.closed_response(jsonb_build_object('approval_id', fn.approval::text, 'disposition', 'committed'));
END;
$arev$;

CREATE FUNCTION v29_cordis.wasm_artifact_approval_supersede(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, pgagent_wasm, pg_catalog
AS $asup$
<<fn>>
DECLARE
  body text;
  doc jsonb;
  keys text[];
  approval uuid;
  successor uuid;
  existing record;
  next_row record;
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
  IF keys IS DISTINCT FROM ARRAY['approval_id', 'superseded_by', 'v']::text[]
     OR jsonb_typeof(doc -> 'v') <> 'number' OR (doc ->> 'v') <> '1'
     OR (doc ->> 'approval_id') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
     OR (doc ->> 'superseded_by') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  approval := (doc ->> 'approval_id')::uuid;
  successor := (doc ->> 'superseded_by')::uuid;
  IF fn.approval = fn.successor THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  PERFORM pg_advisory_xact_lock(829051014, hashtext('apk:' || fn.approval::text));
  SELECT * INTO existing
    FROM v29_cordis.wasm_artifact_approvals AS pin
   WHERE pin.approval_id = fn.approval
   FOR UPDATE;
  IF NOT FOUND THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'approval_absent'));
  END IF;
  SELECT * INTO next_row
    FROM v29_cordis.wasm_artifact_approvals AS pin
   WHERE pin.approval_id = fn.successor;
  IF NOT FOUND OR next_row.state <> 'active' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'approval_absent'));
  END IF;
  IF existing.state = 'superseded' AND existing.superseded_by = fn.successor THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('approval_id', fn.approval::text, 'disposition', 'replay'));
  END IF;
  IF existing.state <> 'active' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'approval_id', fn.approval::text, 'disposition', 'conflict', 'reason_code', 'approval_inactive'
    ));
  END IF;
  UPDATE v29_cordis.wasm_artifact_approvals
     SET state = 'superseded',
         state_reason = 'superseded',
         state_changed_at = now(),
         superseded_by = fn.successor
   WHERE approval_id = fn.approval;
  RETURN pgagent_wasm.closed_response(jsonb_build_object('approval_id', fn.approval::text, 'disposition', 'committed'));
END;
$asup$;

CREATE FUNCTION v29_cordis.wasm_artifact_approval_require(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, pgagent_wasm, pg_catalog
AS $areq$
<<fn>>
DECLARE
  body text;
  doc jsonb;
  keys text[];
  existing record;
  claimed_sections jsonb;
BEGIN
  IF envelope IS NULL OR octet_length(envelope) = 0 OR octet_length(envelope) > 1048576 THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('verdict', 'denied', 'reason_code', 'malformed_envelope'));
  END IF;
  BEGIN
    body := convert_from(envelope, 'UTF8');
    doc := body::jsonb;
  EXCEPTION
    WHEN others THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object('verdict', 'denied', 'reason_code', 'malformed_envelope'));
  END;
  IF jsonb_typeof(doc) <> 'object'
     OR pgagent_wasm.declaration_has_duplicate_key(body)
     OR pgagent_wasm.canonical_json(doc) IS DISTINCT FROM body THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('verdict', 'denied', 'reason_code', 'malformed_envelope'));
  END IF;
  SELECT coalesce(array_agg(object_key ORDER BY object_key), ARRAY[]::text[])
    INTO keys
    FROM jsonb_object_keys(doc) AS object_key;
  IF keys IS DISTINCT FROM ARRAY[
    'abi_coordinate', 'admission_context_digest', 'admission_id', 'artifact_digest',
    'expected_contract_id', 'expected_wit_source_digest', 'section_digests', 'surface_digest', 'v'
  ]::text[]
     OR jsonb_typeof(doc -> 'v') <> 'number' OR (doc ->> 'v') <> '1'
     OR jsonb_typeof(doc -> 'section_digests') <> 'object'
     OR (doc ->> 'admission_id') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('verdict', 'denied', 'reason_code', 'malformed_envelope'));
  END IF;
  claimed_sections := doc -> 'section_digests';
  IF NOT pgagent_wasm.admission_exists((doc ->> 'admission_id')::uuid) THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('verdict', 'denied', 'reason_code', 'admission_absent'));
  END IF;
  SELECT * INTO existing
    FROM v29_cordis.wasm_artifact_approvals AS pin
   WHERE pin.admission_id = (doc ->> 'admission_id')::uuid AND pin.state = 'active';
  IF NOT FOUND THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('verdict', 'denied', 'reason_code', 'approval_absent'));
  END IF;
  IF existing.artifact_digest IS DISTINCT FROM (doc ->> 'artifact_digest') THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'approval_id', existing.approval_id::text, 'verdict', 'denied', 'reason_code', 'artifact_digest_mismatch'
    ));
  END IF;
  IF existing.surface_digest IS DISTINCT FROM (doc ->> 'surface_digest')
     OR existing.admission_context_digest IS DISTINCT FROM (doc ->> 'admission_context_digest')
     OR existing.expected_contract_id IS DISTINCT FROM (doc ->> 'expected_contract_id')
     OR existing.expected_wit_source_digest IS DISTINCT FROM (doc ->> 'expected_wit_source_digest')
     OR existing.abi_coordinate IS DISTINCT FROM (doc ->> 'abi_coordinate')
     OR existing.section_digests IS DISTINCT FROM claimed_sections THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'approval_id', existing.approval_id::text, 'verdict', 'denied', 'reason_code', 'admission_digest_mismatch'
    ));
  END IF;
  RETURN pgagent_wasm.closed_response(jsonb_build_object(
    'approval_id', existing.approval_id::text, 'verdict', 'approved'
  ));
END;
$areq$;

ALTER FUNCTION v29_cordis.wasm_approval_uuid5(text) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.wasm_approval_sections_closed(jsonb) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.wasm_artifact_approval_guard() OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.wasm_artifact_approve(bytea) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.wasm_artifact_approval_get(bytea) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.wasm_artifact_approval_revoke(bytea) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.wasm_artifact_approval_supersede(bytea) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.wasm_artifact_approval_require(bytea) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.wasm_approval_uuid5(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.wasm_approval_sections_closed(jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.wasm_artifact_approval_guard() FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.wasm_artifact_approve(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.wasm_artifact_approval_get(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.wasm_artifact_approval_revoke(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.wasm_artifact_approval_supersede(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.wasm_artifact_approval_require(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.wasm_artifact_approve(bytea) TO v29_loader_admin;
GRANT EXECUTE ON FUNCTION v29_cordis.wasm_artifact_approval_get(bytea) TO v29_loader_admin, v29_readonly, v29_wasm_executor;
GRANT EXECUTE ON FUNCTION v29_cordis.wasm_artifact_approval_revoke(bytea) TO v29_loader_admin;
GRANT EXECUTE ON FUNCTION v29_cordis.wasm_artifact_approval_supersede(bytea) TO v29_loader_admin;
GRANT EXECUTE ON FUNCTION v29_cordis.wasm_artifact_approval_require(bytea) TO v29_wasm_executor;
GRANT USAGE ON SCHEMA v29_cordis TO v29_wasm_executor;

CREATE FUNCTION pgagent_wasm.admission_exists(admission uuid)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $exists$
  SELECT EXISTS (
    SELECT 1
      FROM pgagent_wasm.artifact_admissions AS pin
     WHERE pin.admission_id = admission_exists.admission
  );
$exists$;

ALTER FUNCTION pgagent_wasm.admission_exists(uuid) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.admission_exists(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm.admission_exists(uuid) TO v29_cordis_executor;

CREATE FUNCTION pgagent_wasm.artifact_admission_verify(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $aver$
<<fn>>
DECLARE
  body text;
  doc jsonb;
  keys text[];
  admission uuid;
  surface text;
  raw bytea;
  binding jsonb;
BEGIN
  IF envelope IS NULL OR octet_length(envelope) = 0 OR octet_length(envelope) > 1048576 THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('verdict', 'denied', 'reason_code', 'malformed_envelope'));
  END IF;
  BEGIN
    body := convert_from(envelope, 'UTF8');
    doc := body::jsonb;
  EXCEPTION
    WHEN others THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object('verdict', 'denied', 'reason_code', 'malformed_envelope'));
  END;
  IF jsonb_typeof(doc) <> 'object'
     OR pgagent_wasm.declaration_has_duplicate_key(body)
     OR pgagent_wasm.canonical_json(doc) IS DISTINCT FROM body THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('verdict', 'denied', 'reason_code', 'malformed_envelope'));
  END IF;
  SELECT coalesce(array_agg(object_key ORDER BY object_key), ARRAY[]::text[])
    INTO keys
    FROM jsonb_object_keys(doc) AS object_key;
  IF keys IS DISTINCT FROM ARRAY['admission_id', 'artifact_b64', 'surface_digest', 'v']::text[]
     OR jsonb_typeof(doc -> 'v') <> 'number' OR (doc ->> 'v') <> '1'
     OR jsonb_typeof(doc -> 'admission_id') <> 'string'
     OR jsonb_typeof(doc -> 'artifact_b64') <> 'string'
     OR jsonb_typeof(doc -> 'surface_digest') <> 'string'
     OR (doc ->> 'admission_id') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
     OR (doc ->> 'surface_digest') !~ '^[0-9a-f]{64}$' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('verdict', 'denied', 'reason_code', 'malformed_envelope'));
  END IF;
  BEGIN
    raw := decode(doc ->> 'artifact_b64', 'base64');
  EXCEPTION
    WHEN others THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object('verdict', 'denied', 'reason_code', 'malformed_envelope'));
  END;
  admission := (doc ->> 'admission_id')::uuid;
  surface := doc ->> 'surface_digest';
  binding := pgagent_wasm.admission_binding(fn.admission, raw);
  IF binding ->> 'status' <> 'ok' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('verdict', 'denied', 'reason_code', binding ->> 'status'));
  END IF;
  IF surface <> (binding ->> 'surface_digest') THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('verdict', 'denied', 'reason_code', 'admission_digest_mismatch'));
  END IF;
  RETURN pgagent_wasm.closed_response(jsonb_build_object('admission_id', fn.admission::text, 'verdict', 'verified'));
END;
$aver$;

ALTER FUNCTION pgagent_wasm.artifact_admission_verify(bytea) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.artifact_admission_verify(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm.artifact_admission_verify(bytea) TO v29_loader_admin, v29_wasm_executor;
-- v29-migration-step-end: 0014_wasm_admission
