-- v29-migration-step: 0034_wasm_async_admission

-- The g9-only provisioning path upgrades the installed extension in the same
-- short transaction before this step body runs. The SQL itself never runs
-- the extension upgrade and refuses to proceed on any other installed version.
DO $async_admission_version$
DECLARE
  installed text;
BEGIN
  SELECT ext.extversion INTO installed
    FROM pg_extension AS ext
   WHERE ext.extname = 'pgagent_wasm';
  IF installed IS DISTINCT FROM '1.1.0' THEN
    RAISE EXCEPTION 'async admission requires pgagent_wasm 1.1.0 before step 34'
      USING ERRCODE = '55000';
  END IF;
END;
$async_admission_version$;

-- Additive async admission successor. Core/host step 14/25/26/27/28 bytes stay
-- unchanged. This step admits the frozen async contract only; it installs no
-- executor, no native symbol and no extension member, and inserts no policy,
-- approval or admission row (default deny).

ALTER TABLE pgagent_wasm.expected_wit_contracts
  ADD COLUMN IF NOT EXISTS resolver_coordinate text;
ALTER TABLE pgagent_wasm.expected_wit_contracts
  ADD COLUMN IF NOT EXISTS resolver_digest text;

CREATE TABLE pgagent_wasm.async_admission_policy (
  policy_id uuid NOT NULL,
  policy_version integer NOT NULL,
  environment text NOT NULL,
  profile_id text NOT NULL,
  contract_id text NOT NULL,
  artifact_digest text NOT NULL,
  surface_digest text NOT NULL,
  expected_wit_source_digest text NOT NULL,
  contract_document_digest text NOT NULL,
  resolver_coordinate text NOT NULL,
  resolver_digest text NOT NULL,
  parser_coordinate text NOT NULL,
  abi_coordinate text NOT NULL,
  candidate_digest text NOT NULL,
  provisioning_digest text NOT NULL,
  build_id uuid NOT NULL,
  target text NOT NULL,
  work_order_id uuid NOT NULL,
  action text NOT NULL,
  supersedes_policy_version integer,
  revocation_generation bigint NOT NULL,
  not_before timestamptz NOT NULL,
  not_after timestamptz NOT NULL,
  reason_digest text,
  decision_seq bigint GENERATED ALWAYS AS IDENTITY,
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT async_admission_policy_pkey PRIMARY KEY (policy_id, policy_version),
  CONSTRAINT async_admission_policy_environment CHECK (environment IN ('qualification', 'production')),
  CONSTRAINT async_admission_policy_action CHECK (action IN ('enable', 'revoke')),
  CONSTRAINT async_admission_policy_profile CHECK (
    profile_id = 'v29-wasm-async-admission-profile-v1'
    AND contract_id = 'pgagent:fiber-async@1.0.0#fiber'
    AND parser_coordinate = 'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0'
    AND resolver_coordinate = parser_coordinate
    AND target = 'pg18-aarch64-apple-darwin'
  ),
  CONSTRAINT async_admission_policy_hex CHECK (
    artifact_digest ~ '^[0-9a-f]{64}$'
    AND surface_digest ~ '^[0-9a-f]{64}$'
    AND expected_wit_source_digest ~ '^[0-9a-f]{64}$'
    AND contract_document_digest ~ '^[0-9a-f]{64}$'
    AND resolver_digest ~ '^[0-9a-f]{64}$'
    AND candidate_digest ~ '^[0-9a-f]{64}$'
    AND provisioning_digest ~ '^[0-9a-f]{64}$'
    AND artifact_digest IN ('3ebdad50680c9c6fe84777a347f72af7e649e84c88bde5576097385dd9ff2973','715efa46c51e469d321332d3a4bfb2d71498faa2e37663e91871b8fc8ac3e9bd','bf893856554e3de46e81f2dab41c2ba7f3b5ff91e2dec3057a1a3596a299d9ad','581e9de061d79bdf49349b553754ba3593a9caf9bfb922f82c340f7086598d4d')
    AND (reason_digest IS NULL OR reason_digest ~ '^[0-9a-f]{64}$')
  ),
  CONSTRAINT async_admission_policy_production CHECK (
    NOT (action = 'enable' AND environment = 'production')
  ),
  CONSTRAINT async_admission_policy_generation CHECK (
    (action = 'enable' AND revocation_generation = 0 AND reason_digest IS NULL)
    OR (action = 'revoke' AND revocation_generation >= 1 AND reason_digest IS NOT NULL)
  ),
  CONSTRAINT async_admission_policy_version CHECK (
    policy_version > 0
    AND (supersedes_policy_version IS NULL OR supersedes_policy_version = policy_version - 1)
  ),
  CONSTRAINT async_admission_policy_window CHECK (not_after > not_before),
  CONSTRAINT async_admission_policy_actor CHECK (btrim(created_by) <> '')
);
CREATE UNIQUE INDEX async_admission_policy_one_enable_per_work_order
  ON pgagent_wasm.async_admission_policy (work_order_id)
  WHERE action = 'enable';
CREATE INDEX async_admission_policy_chain
  ON pgagent_wasm.async_admission_policy (policy_id, policy_version DESC);
ALTER TABLE pgagent_wasm.async_admission_policy OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON TABLE pgagent_wasm.async_admission_policy FROM PUBLIC;
GRANT SELECT ON TABLE pgagent_wasm.async_admission_policy TO v29_readonly;
CREATE TRIGGER async_admission_policy_no_update
  BEFORE UPDATE ON pgagent_wasm.async_admission_policy
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER async_admission_policy_no_delete
  BEFORE DELETE ON pgagent_wasm.async_admission_policy
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER async_admission_policy_no_truncate
  BEFORE TRUNCATE ON pgagent_wasm.async_admission_policy
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

CREATE FUNCTION pgagent_wasm.async_admission_context_digest(profile_id text, schema_id text, schema_version integer, parser_coordinate text, surface_model_version integer)
RETURNS text
LANGUAGE plpgsql
IMMUTABLE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $actx$
DECLARE
  payload bytea;
  profile_raw bytea;
  schema_raw bytea;
  parser_raw bytea;
BEGIN
  profile_raw := convert_to(profile_id, 'UTF8');
  schema_raw := convert_to(schema_id, 'UTF8');
  parser_raw := convert_to(parser_coordinate, 'UTF8');
  payload := convert_to('v29-wasm-async-admission-profile-v1/admission-context', 'UTF8') || '\x00'::bytea
    || pgagent_wasm.be64(octet_length(profile_raw)) || profile_raw
    || pgagent_wasm.be64(octet_length(schema_raw)) || schema_raw
    || pgagent_wasm.be32(schema_version)
    || pgagent_wasm.be64(octet_length(parser_raw)) || parser_raw
    || pgagent_wasm.be32(surface_model_version);
  RETURN encode(sha256(payload), 'hex');
END;
$actx$;

CREATE FUNCTION pgagent_wasm.async_section_digest(section_key text, records bytea[])
RETURNS text
LANGUAGE plpgsql
IMMUTABLE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $asec$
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
  RETURN encode(sha256(convert_to('v29-wasm-async-admission-profile-v1/section', 'UTF8') || '\x00'::bytea || payload), 'hex');
END;
$asec$;

CREATE FUNCTION pgagent_wasm.async_policy_id(profile_id text, artifact_digest text, surface_digest text, parser_coordinate text, abi_coordinate text, environment text)
RETURNS uuid
LANGUAGE sql
IMMUTABLE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $apid$
  SELECT pgagent_wasm.uuid5_url(
    'v29-wasm-async-policy:' || profile_id || ':' || artifact_digest || ':' || surface_digest
    || ':' || parser_coordinate || ':' || abi_coordinate || ':' || environment
  );
$apid$;

CREATE FUNCTION pgagent_wasm.async_candidate_digest(profile_id text, contract_id text, artifact_digest text, build_id text, target text, environment text, expected_wit_source_digest text, expected_surface_digest text, contract_document_digest text, resolver_coordinate text, resolver_digest text, parser_coordinate text, abi_coordinate text)
RETURNS text
LANGUAGE plpgsql
IMMUTABLE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $acd$
DECLARE
  payload bytea := convert_to('v29-wasm-async-admission-policy-v1/candidate', 'UTF8') || '\x00'::bytea;
  field bytea;
BEGIN
  FOREACH field IN ARRAY ARRAY[
    convert_to(profile_id, 'UTF8'), convert_to(contract_id, 'UTF8'),
    convert_to(artifact_digest, 'UTF8'), convert_to(build_id, 'UTF8'),
    convert_to(target, 'UTF8'), convert_to(environment, 'UTF8'),
    convert_to(expected_wit_source_digest, 'UTF8'), convert_to(expected_surface_digest, 'UTF8'),
    convert_to(contract_document_digest, 'UTF8'), convert_to(resolver_coordinate, 'UTF8'),
    convert_to(resolver_digest, 'UTF8'), convert_to(parser_coordinate, 'UTF8'),
    convert_to(abi_coordinate, 'UTF8')
  ] LOOP
    IF field IS NULL THEN
      RETURN NULL;
    END IF;
    payload := payload || pgagent_wasm.be64(octet_length(field)) || field;
  END LOOP;
  RETURN encode(sha256(payload), 'hex');
END;
$acd$;

CREATE FUNCTION pgagent_wasm.async_provisioning_digest(cluster_name text, server_version_num integer, in_recovery boolean, listen_addresses text, database_oid oid, database_name text, postmaster_start_time timestamptz)
RETURNS text
LANGUAGE plpgsql
IMMUTABLE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $apd$
DECLARE
  payload bytea;
  name_raw bytea;
  cluster_raw bytea;
BEGIN
  name_raw := convert_to(database_name, 'UTF8');
  cluster_raw := convert_to(cluster_name, 'UTF8');
  payload := convert_to('v29-wasm-g9-provisioning-v1', 'UTF8') || '\\x00'::bytea
    || pg_catalog.int8send(pg_catalog.length(cluster_raw)) || cluster_raw
    || pg_catalog.int4send(server_version_num)
    || pg_catalog.boolsend(in_recovery)
    || pg_catalog.int8send(pg_catalog.length(convert_to(listen_addresses, 'UTF8'))) || convert_to(listen_addresses, 'UTF8')
    || pg_catalog.oidsend(database_oid)
    || pg_catalog.int8send(pg_catalog.length(name_raw)) || name_raw
    || pg_catalog.timestamptz_send(postmaster_start_time);
  RETURN encode(sha256(payload), 'hex');
END;
$apd$;

CREATE TABLE pgagent_wasm.async_provisioning_identity (
  singleton boolean NOT NULL DEFAULT true,
  cluster_name text NOT NULL,
  server_version_num integer NOT NULL,
  in_recovery boolean NOT NULL,
  listen_addresses text NOT NULL,
  database_oid oid NOT NULL,
  database_name text NOT NULL,
  postmaster_start_time timestamptz NOT NULL,
  identity_digest text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT async_provisioning_identity_pkey PRIMARY KEY (singleton),
  CONSTRAINT async_provisioning_identity_singleton CHECK (singleton),
  CONSTRAINT async_provisioning_identity_cluster CHECK (cluster_name ~ '^g9q_[0-9a-f]{32}$'),
  CONSTRAINT async_provisioning_identity_version CHECK (server_version_num = 180004 AND in_recovery = false AND listen_addresses = ''),
  CONSTRAINT async_provisioning_identity_digest CHECK (identity_digest ~ '^[0-9a-f]{64}$')
);
ALTER TABLE pgagent_wasm.async_provisioning_identity OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON TABLE pgagent_wasm.async_provisioning_identity FROM PUBLIC;
GRANT SELECT ON TABLE pgagent_wasm.async_provisioning_identity TO v29_readonly;
CREATE TRIGGER async_provisioning_identity_no_update BEFORE UPDATE ON pgagent_wasm.async_provisioning_identity
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER async_provisioning_identity_no_delete BEFORE DELETE ON pgagent_wasm.async_provisioning_identity
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER async_provisioning_identity_no_truncate BEFORE TRUNCATE ON pgagent_wasm.async_provisioning_identity
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

INSERT INTO pgagent_wasm.async_provisioning_identity (
  singleton, cluster_name, server_version_num, in_recovery, listen_addresses,
  database_oid, database_name, postmaster_start_time, identity_digest
)
SELECT true, s.setting, current_setting('server_version_num')::integer, pg_is_in_recovery(),
       current_setting('listen_addresses'),
       (SELECT d.oid FROM pg_database AS d WHERE d.datname = current_database()),
       current_database(), pg_postmaster_start_time(),
       pgagent_wasm.async_provisioning_digest(
         s.setting, current_setting('server_version_num')::integer, pg_is_in_recovery(),
         current_setting('listen_addresses'),
         (SELECT d.oid FROM pg_database AS d WHERE d.datname = current_database()),
         current_database(), pg_postmaster_start_time())
  FROM pg_settings AS s
 WHERE s.name = 'cluster_name' AND s.setting ~ '^g9q_[0-9a-f]{32}$'
   AND s.context = 'postmaster' AND s.source = 'command line'
   AND current_setting('server_version_num')::integer = 180004
   AND pg_is_in_recovery() = false
   AND current_setting('listen_addresses') = ''
   AND NOT EXISTS (SELECT 1 FROM pgagent_wasm.async_provisioning_identity);

CREATE FUNCTION pgagent_wasm.async_qualification_identity()
RETURNS jsonb
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $aqi$
DECLARE
  pinned record;
  setting_row record;
BEGIN
  SELECT * INTO pinned FROM pgagent_wasm.async_provisioning_identity AS pin WHERE pin.singleton;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('status', 'refused', 'reason_code', 'qualification_identity_absent');
  END IF;
  SELECT s.setting, s.context, s.source INTO setting_row FROM pg_settings AS s WHERE s.name = 'cluster_name';
  IF NOT FOUND OR setting_row.setting !~ '^g9q_[0-9a-f]{32}$'
     OR setting_row.context <> 'postmaster' OR setting_row.source <> 'command line' THEN
    RETURN jsonb_build_object('status', 'refused', 'reason_code', 'qualification_identity_untrusted');
  END IF;
  IF setting_row.setting <> pinned.cluster_name
     OR current_setting('server_version_num')::integer <> pinned.server_version_num
     OR pg_is_in_recovery() <> pinned.in_recovery
     OR current_setting('listen_addresses') <> pinned.listen_addresses
     OR (SELECT d.oid FROM pg_database AS d WHERE d.datname = current_database()) <> pinned.database_oid
     OR current_database() <> pinned.database_name
     OR pg_postmaster_start_time() <> pinned.postmaster_start_time
     OR pgagent_wasm.async_provisioning_digest(
          pinned.cluster_name, pinned.server_version_num, pinned.in_recovery,
          pinned.listen_addresses, pinned.database_oid, pinned.database_name,
          pinned.postmaster_start_time) <> pinned.identity_digest THEN
    RETURN jsonb_build_object('status', 'refused', 'reason_code', 'qualification_identity_drift');
  END IF;
  RETURN jsonb_build_object('status', 'qualified', 'identity_digest', pinned.identity_digest,
    'cluster_name', pinned.cluster_name, 'database_oid', pinned.database_oid::text,
    'postmaster_start_time', to_char(pinned.postmaster_start_time AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'));
END;
$aqi$;

CREATE OR REPLACE FUNCTION pgagent_wasm.classify_declaration(payload bytea)
RETURNS text
LANGUAGE plpgsql
IMMUTABLE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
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
     OR (doc ->> 'profile') NOT IN (
       'v29-wasm-admission-profile-v1',
       'v29-wasm-host-admission-profile-v1',
       'v29-wasm-async-admission-profile-v1'
     ) THEN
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
  IF (doc ->> 'profile') = 'v29-wasm-async-admission-profile-v1' THEN
    IF package <> 'pgagent:fiber-async' OR version_text <> '1.0.0' OR world <> 'fiber' THEN
      RETURN 'invalid_component_identity';
    END IF;
    IF (doc -> 'imports') IS DISTINCT FROM '["invoke","query"]'::jsonb THEN
      RETURN 'imports_mismatch';
    END IF;
    IF (doc -> 'exports') IS DISTINCT FROM '["bounce","consume-future","consume-stream","relay","step"]'::jsonb THEN
      RETURN 'exports_mismatch';
    END IF;
    IF (doc -> 'capabilities') IS DISTINCT FROM '["invoke","query"]'::jsonb THEN
      RETURN 'capabilities_mismatch';
    END IF;
    RETURN NULL;
  END IF;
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
SET search_path = pg_catalog, pg_temp
AS $rej$
DECLARE
  context text;
  selected_profile text;
  rid uuid;
BEGIN
  IF contract_id NOT IN (
    'pgagent:fiber-core@1.0.0#fiber',
    'pgagent:fiber-host@1.1.0#fiber',
    'pgagent:fiber-async@1.0.0#fiber'
  ) THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'expected_contract_mismatch'));
  END IF;
  IF contract_id = 'pgagent:fiber-async@1.0.0#fiber' THEN
    selected_profile := 'v29-wasm-async-admission-profile-v1';
    context := pgagent_wasm.async_admission_context_digest(
      selected_profile, 'v29-wasm-admission-declaration-v1', 1,
      'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0', 1
    );
  ELSIF contract_id = 'pgagent:fiber-host@1.1.0#fiber' THEN
    selected_profile := 'v29-wasm-host-admission-profile-v1';
    context := pgagent_wasm.host_admission_context_digest(
      selected_profile, 'v29-wasm-admission-declaration-v1', 1,
      'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0', 1
    );
  ELSE
    selected_profile := 'v29-wasm-admission-profile-v1';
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


CREATE FUNCTION pgagent_wasm.async_expected_contract_register(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $areg$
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
  resolver_text text;
  resolver_digest text;
  profile_id text;
  schema_id text;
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
    'expected_wit_source_digest', 'package', 'parser_coordinate', 'profile_id',
    'resolver_coordinate', 'resolver_digest', 'schema_id', 'surface_model_version',
    'v', 'version', 'world'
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
     OR jsonb_typeof(doc -> 'profile_id') <> 'string'
     OR jsonb_typeof(doc -> 'resolver_coordinate') <> 'string'
     OR jsonb_typeof(doc -> 'resolver_digest') <> 'string'
     OR jsonb_typeof(doc -> 'schema_id') <> 'string'
     OR jsonb_typeof(doc -> 'version') <> 'string'
     OR jsonb_typeof(doc -> 'world') <> 'string' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  IF jsonb_typeof(doc -> 'surface_model_version') <> 'number' OR (doc ->> 'surface_model_version') <> '1' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'unsupported_surface_model_version'));
  END IF;
  profile_id := doc ->> 'profile_id';
  schema_id := doc ->> 'schema_id';
  parser_text := doc ->> 'parser_coordinate';
  resolver_text := doc ->> 'resolver_coordinate';
  resolver_digest := doc ->> 'resolver_digest';
  IF profile_id <> 'v29-wasm-async-admission-profile-v1'
     OR schema_id <> 'v29-wasm-async-expected-contract-v1'
     OR parser_text <> 'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0'
     OR resolver_text <> parser_text THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'unsupported_profile'));
  END IF;
  contract_id := doc ->> 'contract_id';
  package := doc ->> 'package';
  version_text := doc ->> 'version';
  world := doc ->> 'world';
  wit := doc ->> 'expected_wit_source_digest';
  surface := doc ->> 'expected_surface_digest';
  document_digest := doc ->> 'contract_document_digest';
  IF contract_id <> 'pgagent:fiber-async@1.0.0#fiber'
     OR package <> 'pgagent:fiber-async'
     OR version_text <> '1.0.0'
     OR world <> 'fiber'
     OR wit !~ '^[0-9a-f]{64}$'
     OR surface !~ '^[0-9a-f]{64}$'
     OR document_digest !~ '^[0-9a-f]{64}$'
     OR resolver_digest !~ '^[0-9a-f]{64}$' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  -- First registration is pinned to the reviewed G9-1 expected contract. A
  -- well-formed but different digest is not a trusted pin and must never be
  -- enrolled by whoever happens to run the registrar first.
  IF wit <> '8f1cde6d293ed2a0b2cc7f789cd56f8c60858d21768db2d78fd74792bd5aae3f'
     OR surface <> '5dfc843bd35aca80d069143910aa447b52ff429a1f66be65d1124d38381a6f79'
     OR document_digest <> 'db6923b742b3c2d07fb4d3c3ffd19543fdb6f5603047bf9a5aa017d06f652f56'
     OR resolver_digest <> '82b8047ffed108e0595508775f2debe83cf9c486b466fef78af8c4f25a742ff9' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'expected_contract_mismatch'));
  END IF;
  PERFORM pg_advisory_xact_lock(829051014, hashtext('pin:' || fn.contract_id));
  SELECT * INTO existing
    FROM pgagent_wasm.expected_wit_contracts AS pin
   WHERE pin.contract_id = fn.contract_id;
  IF FOUND THEN
    IF existing.expected_wit_source_digest = wit
       AND existing.expected_surface_digest = surface
       AND existing.parser_coordinate = parser_text
       AND existing.surface_model_version = 1
       AND existing.package = package
       AND existing.version = version_text
       AND existing.world = world
       AND existing.contract_document_digest = document_digest
       AND existing.resolver_coordinate = resolver_text
       AND existing.resolver_digest = resolver_digest THEN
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
      surface_model_version, package, version, world, contract_document_digest,
      resolver_coordinate, resolver_digest, registered_by
    ) VALUES (
      fn.contract_id, wit, surface, parser_text,
      1, package, version_text, world, document_digest,
      resolver_text, resolver_digest, session_user::text
    );
  EXCEPTION
    WHEN unique_violation THEN
      SELECT * INTO existing
        FROM pgagent_wasm.expected_wit_contracts AS pin
       WHERE pin.contract_id = fn.contract_id;
      IF FOUND
         AND existing.expected_wit_source_digest = wit
         AND existing.expected_surface_digest = surface
         AND existing.parser_coordinate = parser_text
         AND existing.surface_model_version = 1
         AND existing.package = package
         AND existing.version = version_text
         AND existing.world = world
         AND existing.contract_document_digest = document_digest
         AND existing.resolver_coordinate = resolver_text
         AND existing.resolver_digest = resolver_digest THEN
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
$areg$;

CREATE FUNCTION pgagent_wasm.async_admission_policy_decision(policy_id uuid)
RETURNS jsonb
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $apd$
DECLARE
  latest record;
  policy_state text;
BEGIN
  SELECT * INTO latest
    FROM pgagent_wasm.async_admission_policy AS pin
   WHERE pin.policy_id = async_admission_policy_decision.policy_id
   ORDER BY pin.policy_version DESC
   LIMIT 1;
  IF NOT FOUND THEN
    RETURN jsonb_build_object(
      'state', 'absent',
      'policy_id', async_admission_policy_decision.policy_id::text,
      'revocation_generation', 0
    );
  END IF;
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    policy_state := 'stale_snapshot';
  ELSIF latest.action = 'revoke' THEN
    policy_state := 'revoked';
  ELSIF clock_timestamp() < latest.not_before THEN
    policy_state := 'not_yet_valid';
  ELSIF clock_timestamp() >= latest.not_after THEN
    policy_state := 'expired';
  ELSE
    policy_state := 'enabled';
  END IF;
  RETURN jsonb_build_object(
    'state', policy_state,
    'policy_id', latest.policy_id::text,
    'policy_version', latest.policy_version,
    'environment', latest.environment,
    'profile_id', latest.profile_id,
    'contract_id', latest.contract_id,
    'artifact_digest', latest.artifact_digest,
    'surface_digest', latest.surface_digest,
    'expected_wit_source_digest', latest.expected_wit_source_digest,
    'contract_document_digest', latest.contract_document_digest,
    'resolver_coordinate', latest.resolver_coordinate,
    'resolver_digest', latest.resolver_digest,
    'parser_coordinate', latest.parser_coordinate,
    'abi_coordinate', latest.abi_coordinate,
    'candidate_digest', latest.candidate_digest,
    'provisioning_digest', latest.provisioning_digest,
    'build_id', latest.build_id::text,
    'target', latest.target,
    'work_order_id', latest.work_order_id::text,
    'revocation_generation', latest.revocation_generation,
    'not_before', to_char(latest.not_before AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
    'not_after', to_char(latest.not_after AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"')
  );
END;
$apd$;

CREATE FUNCTION pgagent_wasm.async_admission_policy_publish(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $app$
<<fn>>
DECLARE
  body text;
  doc jsonb;
  keys text[];
  profile_id text;
  environment text;
  artifact text;
  build_text text;
  target_text text;
  work_text text;
  build uuid;
  work_order uuid;
  not_before timestamptz;
  not_after timestamptz;
  pin record;
  latest record;
  policy uuid;
  candidate text;
  candidate_text text;
  identity jsonb;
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
    'artifact_digest', 'build_id', 'environment', 'not_after', 'not_before',
    'profile_id', 'target', 'v', 'work_order_id'
  ]::text[] THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  IF jsonb_typeof(doc -> 'v') <> 'number' OR (doc ->> 'v') <> '1'
     OR jsonb_typeof(doc -> 'artifact_digest') <> 'string'
     OR jsonb_typeof(doc -> 'build_id') <> 'string'
     OR jsonb_typeof(doc -> 'environment') <> 'string'
     OR jsonb_typeof(doc -> 'not_after') <> 'string'
     OR jsonb_typeof(doc -> 'not_before') <> 'string'
     OR jsonb_typeof(doc -> 'profile_id') <> 'string'
     OR jsonb_typeof(doc -> 'target') <> 'string'
     OR jsonb_typeof(doc -> 'work_order_id') <> 'string' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  profile_id := doc ->> 'profile_id';
  environment := doc ->> 'environment';
  artifact := doc ->> 'artifact_digest';
  build_text := doc ->> 'build_id';
  target_text := doc ->> 'target';
  work_text := doc ->> 'work_order_id';
  IF profile_id <> 'v29-wasm-async-admission-profile-v1' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'unsupported_profile'));
  END IF;
  IF environment = 'production' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'production_activation_unavailable'));
  END IF;
  IF environment <> 'qualification' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'unsupported_environment'));
  END IF;
  IF artifact NOT IN ('3ebdad50680c9c6fe84777a347f72af7e649e84c88bde5576097385dd9ff2973','715efa46c51e469d321332d3a4bfb2d71498faa2e37663e91871b8fc8ac3e9bd','bf893856554e3de46e81f2dab41c2ba7f3b5ff91e2dec3057a1a3596a299d9ad','581e9de061d79bdf49349b553754ba3593a9caf9bfb922f82c340f7086598d4d') THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'artifact_source_untrusted'));
  END IF;
  IF artifact !~ '^[0-9a-f]{64}$'
     OR build_text !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
     OR work_text !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
     OR target_text <> 'pg18-aarch64-apple-darwin'
     OR (doc ->> 'not_before') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?Z$'
     OR (doc ->> 'not_after') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?Z$' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  build := build_text::uuid;
  work_order := work_text::uuid;
  BEGIN
    not_before := (doc ->> 'not_before')::timestamptz;
    not_after := (doc ->> 'not_after')::timestamptz;
  EXCEPTION
    WHEN others THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END;
  IF not_before > clock_timestamp() THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'policy_not_yet_valid'));
  END IF;
  IF not_after <= clock_timestamp() THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'policy_expired'));
  END IF;
  IF not_after > not_before + interval '7 days' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'policy_window_too_long'));
  END IF;
  identity := pgagent_wasm.async_qualification_identity();
  IF (identity ->> 'status') <> 'qualified' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'qualification_identity_untrusted',
      'identity_reason', identity ->> 'reason_code'));
  END IF;
  SELECT * INTO pin
    FROM pgagent_wasm.expected_wit_contracts AS expected
   WHERE expected.contract_id = 'pgagent:fiber-async@1.0.0#fiber';
  IF NOT FOUND
     OR pin.parser_coordinate <> 'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0'
     OR pin.resolver_coordinate IS NULL
     OR pin.resolver_digest IS NULL THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'expected_contract_absent'));
  END IF;
  policy := pgagent_wasm.async_policy_id(
    profile_id, artifact, pin.expected_surface_digest, pin.parser_coordinate,
    'pgagent:fiber-async@1.0.0#fiber', environment
  );
  PERFORM pg_advisory_xact_lock(829051034, hashtext('async_policy:' || policy::text));
  candidate := pgagent_wasm.async_candidate_digest(
    profile_id, 'pgagent:fiber-async@1.0.0#fiber', artifact, build::text, target_text, environment,
    pin.expected_wit_source_digest, pin.expected_surface_digest, pin.contract_document_digest,
    pin.resolver_coordinate, pin.resolver_digest, pin.parser_coordinate,
    'pgagent:fiber-async@1.0.0#fiber'
  );
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'stale_snapshot_refused'));
  END IF;
  IF clock_timestamp() < not_before THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'policy_not_yet_valid'));
  END IF;
  IF clock_timestamp() >= not_after THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'policy_expired'));
  END IF;
  IF candidate IS NULL THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  SELECT * INTO latest
    FROM pgagent_wasm.async_admission_policy AS existing
   WHERE existing.policy_id = policy
   ORDER BY existing.policy_version DESC
   LIMIT 1;
  IF FOUND THEN
    IF latest.action = 'revoke' THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object(
        'disposition', 'refused', 'reason_code', 'policy_closed', 'policy_id', policy::text
      ));
    END IF;
    IF latest.artifact_digest = artifact
       AND latest.surface_digest = pin.expected_surface_digest
       AND latest.expected_wit_source_digest = pin.expected_wit_source_digest
       AND latest.contract_document_digest = pin.contract_document_digest
       AND latest.resolver_coordinate = pin.resolver_coordinate
       AND latest.resolver_digest = pin.resolver_digest
       AND latest.parser_coordinate = pin.parser_coordinate
       AND latest.abi_coordinate = 'pgagent:fiber-async@1.0.0#fiber'
       AND latest.candidate_digest = candidate
       AND latest.build_id = build
       AND latest.target = target_text
       AND latest.environment = environment
       AND latest.work_order_id = work_order
       AND latest.not_before = not_before
       AND latest.not_after = not_after THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object(
        'disposition', 'replay', 'policy_id', policy::text,
        'policy_version', latest.policy_version,
        'revocation_generation', latest.revocation_generation
      ));
    END IF;
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'conflict', 'reason_code', 'policy_binding_conflict', 'policy_id', policy::text
    ));
  END IF;
  BEGIN
    INSERT INTO pgagent_wasm.async_admission_policy (
      policy_id, policy_version, environment, profile_id, contract_id, artifact_digest,
      surface_digest, expected_wit_source_digest, contract_document_digest, resolver_coordinate,
      resolver_digest, parser_coordinate, abi_coordinate, candidate_digest, provisioning_digest, build_id, target,
      work_order_id, action, supersedes_policy_version, revocation_generation, not_before,
      not_after, reason_digest, created_by
    ) VALUES (
      policy, 1, environment, profile_id, 'pgagent:fiber-async@1.0.0#fiber', artifact,
      pin.expected_surface_digest, pin.expected_wit_source_digest, pin.contract_document_digest,
      pin.resolver_coordinate, pin.resolver_digest, pin.parser_coordinate,
      'pgagent:fiber-async@1.0.0#fiber', candidate, identity ->> 'identity_digest', build, target_text,
      work_order, 'enable', NULL, 0, not_before,
      not_after, NULL, session_user::text
    );
  EXCEPTION
    WHEN unique_violation THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object(
        'disposition', 'conflict', 'reason_code', 'policy_binding_conflict', 'policy_id', policy::text
      ));
    WHEN check_violation THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object(
        'disposition', 'refused', 'reason_code', 'policy_binding_rejected', 'policy_id', policy::text
      ));
  END;
  RETURN pgagent_wasm.closed_response(jsonb_build_object(
    'disposition', 'committed', 'policy_id', policy::text, 'policy_version', 1,
    'candidate_digest', candidate, 'revocation_generation', 0
  ));
END;
$app$;

CREATE FUNCTION pgagent_wasm.async_admission_policy_revoke(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $apr$
<<fn>>
DECLARE
  body text;
  doc jsonb;
  keys text[];
  policy uuid;
  environment text;
  reason text;
  latest record;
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
  IF keys IS DISTINCT FROM ARRAY['environment', 'policy_id', 'reason_digest', 'v']::text[] THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  IF jsonb_typeof(doc -> 'v') <> 'number' OR (doc ->> 'v') <> '1'
     OR jsonb_typeof(doc -> 'environment') <> 'string'
     OR jsonb_typeof(doc -> 'policy_id') <> 'string'
     OR jsonb_typeof(doc -> 'reason_digest') <> 'string'
     OR (doc ->> 'policy_id') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
     OR (doc ->> 'reason_digest') !~ '^[0-9a-f]{64}$' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  policy := (doc ->> 'policy_id')::uuid;
  environment := doc ->> 'environment';
  reason := doc ->> 'reason_digest';
  IF environment <> 'qualification' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'unsupported_environment'));
  END IF;
  PERFORM pg_advisory_xact_lock(829051034, hashtext('async_policy:' || policy::text));
  SELECT * INTO latest
    FROM pgagent_wasm.async_admission_policy AS existing
   WHERE existing.policy_id = policy
   ORDER BY existing.policy_version DESC
   LIMIT 1;
  IF NOT FOUND THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'policy_absent'));
  END IF;
  IF latest.environment <> environment THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'conflict', 'reason_code', 'policy_binding_conflict'));
  END IF;
  IF latest.action = 'revoke' THEN
    IF latest.reason_digest = reason THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object(
        'disposition', 'replay', 'policy_id', policy::text,
        'policy_version', latest.policy_version,
        'revocation_generation', latest.revocation_generation
      ));
    END IF;
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'conflict', 'reason_code', 'policy_binding_conflict'));
  END IF;
  BEGIN
    INSERT INTO pgagent_wasm.async_admission_policy (
      policy_id, policy_version, environment, profile_id, contract_id, artifact_digest,
      surface_digest, expected_wit_source_digest, contract_document_digest, resolver_coordinate,
      resolver_digest, parser_coordinate, abi_coordinate, candidate_digest, provisioning_digest, build_id, target,
      work_order_id, action, supersedes_policy_version, revocation_generation, not_before,
      not_after, reason_digest, created_by
    ) VALUES (
      latest.policy_id, latest.policy_version + 1, latest.environment, latest.profile_id,
      latest.contract_id, latest.artifact_digest, latest.surface_digest,
      latest.expected_wit_source_digest, latest.contract_document_digest,
      latest.resolver_coordinate, latest.resolver_digest, latest.parser_coordinate,
      latest.abi_coordinate, latest.candidate_digest, latest.provisioning_digest, latest.build_id, latest.target,
      latest.work_order_id, 'revoke', latest.policy_version, latest.revocation_generation + 1,
      latest.not_before, latest.not_after, reason, session_user::text
    );
  EXCEPTION
    WHEN unique_violation THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'conflict', 'reason_code', 'policy_binding_conflict'));
    WHEN check_violation THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'policy_binding_rejected'));
  END;
  RETURN pgagent_wasm.closed_response(jsonb_build_object(
    'disposition', 'committed', 'policy_id', policy::text,
    'policy_version', latest.policy_version + 1,
    'revocation_generation', latest.revocation_generation + 1
  ));
END;
$apr$;

CREATE OR REPLACE FUNCTION pgagent_wasm.artifact_admit(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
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
  pin_resolver text;
  pin_resolver_digest text;
  declared_policy uuid;
  pre_version integer;
  pre_candidate text;
  policy_decision jsonb;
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
     OR profile_id NOT IN (
       'v29-wasm-admission-profile-v1',
       'v29-wasm-host-admission-profile-v1',
       'v29-wasm-async-admission-profile-v1'
     ) THEN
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
  IF profile_id = 'v29-wasm-async-admission-profile-v1'
     AND artifact NOT IN ('3ebdad50680c9c6fe84777a347f72af7e649e84c88bde5576097385dd9ff2973','715efa46c51e469d321332d3a4bfb2d71498faa2e37663e91871b8fc8ac3e9bd','bf893856554e3de46e81f2dab41c2ba7f3b5ff91e2dec3057a1a3596a299d9ad','581e9de061d79bdf49349b553754ba3593a9caf9bfb922f82c340f7086598d4d') THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'artifact_source_untrusted'));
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
  SELECT pin.expected_wit_source_digest, pin.expected_surface_digest, pin.package, pin.version, pin.world,
         pin.resolver_coordinate, pin.resolver_digest
    INTO wit, pin_surface, pin_package, pin_version, pin_world, pin_resolver, pin_resolver_digest
  FROM pgagent_wasm.expected_wit_contracts AS pin
  WHERE pin.contract_id = fn.contract_id;
  IF NOT FOUND THEN
    RETURN pgagent_wasm.record_rejection(artifact, contract_id, 'expected_contract_absent');
  END IF;
  IF pin_package <> package OR pin_version <> version_text OR pin_world <> world OR surface <> pin_surface THEN
    RETURN pgagent_wasm.record_rejection(artifact, contract_id, 'expected_contract_mismatch');
  END IF;
  IF profile_id = 'v29-wasm-async-admission-profile-v1' THEN
    IF pin_resolver IS NULL OR pin_resolver_digest IS NULL
       OR pin_resolver <> resolver OR pin_resolver_digest <> resolver_digest THEN
      RETURN pgagent_wasm.record_rejection(artifact, contract_id, 'expected_contract_mismatch');
    END IF;
  END IF;
  span := pgagent_wasm.array_span(convert_from(decl_json, 'UTF8'), 'capabilities');
  IF span IS NULL THEN
    RETURN pgagent_wasm.record_rejection(artifact, contract_id, 'malformed_component');
  END IF;
  IF profile_id = 'v29-wasm-async-admission-profile-v1' THEN
    sections := jsonb_build_object(
      'capabilities', pgagent_wasm.async_section_digest('capabilities', ARRAY[span]),
      'exports', pgagent_wasm.async_section_digest('exports', exports),
      'imports', pgagent_wasm.async_section_digest('imports', imports),
      'pgagent_component', pgagent_wasm.async_section_digest('pgagent_component', declarations)
    );
  ELSIF profile_id = 'v29-wasm-host-admission-profile-v1' THEN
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
  IF profile_id = 'v29-wasm-async-admission-profile-v1' THEN
    context := pgagent_wasm.async_admission_context_digest(
      profile_id, 'v29-wasm-admission-declaration-v1', 1,
      'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0', 1
    );
  ELSIF profile_id = 'v29-wasm-host-admission-profile-v1' THEN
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
  IF profile_id = 'v29-wasm-async-admission-profile-v1' THEN
    declared_policy := pgagent_wasm.async_policy_id(
      profile_id, artifact, surface, resolver, contract_id, 'qualification'
    );
    PERFORM pg_advisory_xact_lock(829051034, hashtext('async_policy:' || declared_policy::text));
    policy_decision := pgagent_wasm.async_admission_policy_decision(declared_policy);
    pre_version := (policy_decision ->> 'policy_version')::integer;
    pre_candidate := policy_decision ->> 'candidate_digest';
    IF (policy_decision ->> 'state') <> 'enabled' THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object(
        'disposition', 'refused',
        'reason_code', CASE policy_decision ->> 'state'
          WHEN 'revoked' THEN 'async_admission_revoked'
          WHEN 'expired' THEN 'async_admission_expired'
          WHEN 'not_yet_valid' THEN 'async_admission_not_yet_valid'
          ELSE 'async_admission_disabled'
        END
      ));
    END IF;
    IF (policy_decision -> 'provisioning_digest') IS NULL
       OR (policy_decision ->> 'provisioning_digest')
          IS DISTINCT FROM (pgagent_wasm.async_qualification_identity() ->> 'identity_digest') THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object(
        'disposition', 'refused', 'reason_code', 'qualification_identity_untrusted'
      ));
    END IF;
    IF (policy_decision ->> 'artifact_digest') <> artifact
       OR (policy_decision ->> 'surface_digest') <> surface
       OR (policy_decision ->> 'parser_coordinate') <> resolver
       OR (policy_decision ->> 'abi_coordinate') <> contract_id THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object(
        'disposition', 'refused', 'reason_code', 'async_policy_binding_mismatch'
      ));
    END IF;
  END IF;
  admission := pgagent_wasm.uuid5_url('v29-wasm-admission:' || context || ':' || artifact || ':' || contract_id);
  PERFORM pg_advisory_xact_lock(829051014, hashtext('adm:' || admission::text));
  IF profile_id = 'v29-wasm-async-admission-profile-v1' THEN
    policy_decision := pgagent_wasm.async_admission_policy_decision(declared_policy);
    IF (policy_decision ->> 'state') <> 'enabled'
       OR (policy_decision ->> 'policy_version')::integer IS DISTINCT FROM pre_version
       OR (policy_decision ->> 'candidate_digest') IS DISTINCT FROM pre_candidate
       OR (policy_decision ->> 'provisioning_digest')
          IS DISTINCT FROM (pgagent_wasm.async_qualification_identity() ->> 'identity_digest') THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object(
        'disposition', 'refused', 'reason_code', 'async_admission_disabled',
        'policy_state', policy_decision ->> 'state'));
    END IF;
  END IF;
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
SET search_path = pg_catalog, pg_temp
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
  IF existing.profile_id = 'v29-wasm-async-admission-profile-v1' THEN
    sections := jsonb_build_object(
      'capabilities', pgagent_wasm.async_section_digest('capabilities', ARRAY[span]),
      'exports', pgagent_wasm.async_section_digest('exports', exports),
      'imports', pgagent_wasm.async_section_digest('imports', imports),
      'pgagent_component', pgagent_wasm.async_section_digest('pgagent_component', declarations)
    );
  ELSIF existing.profile_id = 'v29-wasm-host-admission-profile-v1' THEN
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
  IF existing.profile_id = 'v29-wasm-async-admission-profile-v1' THEN
    RETURN jsonb_build_object('status', 'async_execution_not_installed');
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



ALTER TABLE v29_cordis.wasm_artifact_approvals
  ADD COLUMN IF NOT EXISTS build_id uuid;
ALTER TABLE v29_cordis.wasm_artifact_approvals
  ADD COLUMN IF NOT EXISTS environment text;
ALTER TABLE v29_cordis.wasm_artifact_approvals
  ADD COLUMN IF NOT EXISTS target text;
ALTER TABLE v29_cordis.wasm_artifact_approvals
  ADD COLUMN IF NOT EXISTS policy_id uuid;
ALTER TABLE v29_cordis.wasm_artifact_approvals
  ADD COLUMN IF NOT EXISTS policy_version integer;
ALTER TABLE v29_cordis.wasm_artifact_approvals
  ADD COLUMN IF NOT EXISTS candidate_digest text;

CREATE TABLE pgagent_wasm.async_admission_attestations (
  attestation_id uuid NOT NULL,
  approval_id uuid NOT NULL,
  admission_id uuid NOT NULL,
  profile_id text NOT NULL,
  artifact_digest text NOT NULL,
  surface_digest text NOT NULL,
  expected_wit_source_digest text NOT NULL,
  contract_document_digest text NOT NULL,
  resolver_coordinate text NOT NULL,
  resolver_digest text NOT NULL,
  parser_coordinate text NOT NULL,
  abi_coordinate text NOT NULL,
  build_id uuid NOT NULL,
  target text NOT NULL,
  environment text NOT NULL,
  policy_id uuid NOT NULL,
  policy_version integer NOT NULL,
  candidate_digest text NOT NULL,
  evidence_digest text NOT NULL,
  attestor_identity text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT async_admission_attestations_pkey PRIMARY KEY (attestation_id),
  CONSTRAINT async_admission_attestations_one_per_approval UNIQUE (approval_id),
  CONSTRAINT async_admission_attestations_approval_fk FOREIGN KEY (approval_id)
    REFERENCES v29_cordis.wasm_artifact_approvals (approval_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT async_admission_attestations_profile CHECK (
    profile_id = 'v29-wasm-async-admission-profile-v1'
    AND abi_coordinate = 'pgagent:fiber-async@1.0.0#fiber'
    AND parser_coordinate = 'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0'
    AND resolver_coordinate = parser_coordinate
    AND target = 'pg18-aarch64-apple-darwin'
    AND environment = 'qualification'
  ),
  CONSTRAINT async_admission_attestations_hex CHECK (
    artifact_digest ~ '^[0-9a-f]{64}$'
    AND surface_digest ~ '^[0-9a-f]{64}$'
    AND expected_wit_source_digest ~ '^[0-9a-f]{64}$'
    AND contract_document_digest ~ '^[0-9a-f]{64}$'
    AND resolver_digest ~ '^[0-9a-f]{64}$'
    AND candidate_digest ~ '^[0-9a-f]{64}$'
    AND evidence_digest ~ '^[0-9a-f]{64}$'
  ),
  CONSTRAINT async_admission_attestations_attestor CHECK (
    attestor_identity ~ '^[a-z0-9][a-z0-9._:-]{0,127}$'
  )
);
ALTER TABLE pgagent_wasm.async_admission_attestations OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON TABLE pgagent_wasm.async_admission_attestations FROM PUBLIC;
GRANT SELECT ON TABLE pgagent_wasm.async_admission_attestations TO v29_readonly;
CREATE TRIGGER async_admission_attestations_no_update
  BEFORE UPDATE ON pgagent_wasm.async_admission_attestations
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER async_admission_attestations_no_delete
  BEFORE DELETE ON pgagent_wasm.async_admission_attestations
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER async_admission_attestations_no_truncate
  BEFORE TRUNCATE ON pgagent_wasm.async_admission_attestations
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

CREATE FUNCTION pgagent_wasm.async_approval_binding_guard()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $aabg$
BEGIN
  IF TG_OP = 'DELETE' OR TG_OP = 'TRUNCATE' THEN
    RETURN OLD;
  END IF;
  IF NEW.profile_id = 'v29-wasm-async-admission-profile-v1' THEN
    IF NEW.build_id IS DISTINCT FROM OLD.build_id
       OR NEW.environment IS DISTINCT FROM OLD.environment
       OR NEW.target IS DISTINCT FROM OLD.target
       OR NEW.policy_id IS DISTINCT FROM OLD.policy_id
       OR NEW.policy_version IS DISTINCT FROM OLD.policy_version
       OR NEW.candidate_digest IS DISTINCT FROM OLD.candidate_digest THEN
      RAISE EXCEPTION 'async approval qualification binding is immutable' USING ERRCODE = '55000';
    END IF;
  END IF;
  RETURN NEW;
END;
$aabg$;

CREATE FUNCTION pgagent_wasm.async_admission_binding(admission uuid, payload bytea)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $aab$
<<fn>>
DECLARE
  existing record;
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
  SELECT * INTO existing FROM pgagent_wasm.artifact_admissions AS pin WHERE pin.admission_id = admission;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('status', 'admission_required');
  END IF;
  IF existing.profile_id <> 'v29-wasm-async-admission-profile-v1' THEN
    RETURN jsonb_build_object('status', 'unsupported_profile');
  END IF;
  IF payload IS NULL OR octet_length(payload) = 0 OR octet_length(payload) > 65536 THEN
    RETURN jsonb_build_object('status', 'admission_digest_mismatch');
  END IF;
  IF encode(sha256(payload), 'hex') <> existing.artifact_digest THEN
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
      SELECT decoded.val, decoded.nxt INTO section_id, idx FROM pgagent_wasm.read_leb128(payload, idx) AS decoded;
      SELECT decoded.val, decoded.nxt, decoded.leb INTO section_size, idx, size_leb FROM pgagent_wasm.read_leb128(payload, idx) AS decoded;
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
        SELECT decoded.val, decoded.nxt INTO name_len, name_end FROM pgagent_wasm.read_leb128(body, 0) AS decoded;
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
  sections := jsonb_build_object(
    'capabilities', pgagent_wasm.async_section_digest('capabilities', ARRAY[span]),
    'exports', pgagent_wasm.async_section_digest('exports', exports),
    'imports', pgagent_wasm.async_section_digest('imports', imports),
    'pgagent_component', pgagent_wasm.async_section_digest('pgagent_component', declarations)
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
$aab$;

CREATE FUNCTION pgagent_wasm.async_admission_approve(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $aap$
<<fn>>
DECLARE
  body text;
  doc jsonb;
  keys text[];
  admission uuid;
  build_text text;
  build uuid;
  environment text;
  target_text text;
  raw bytea;
  binding jsonb;
  facts jsonb;
  decision jsonb;
  pre_version integer;
  pre_candidate text;
  policy uuid;
  seq integer;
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
  SELECT coalesce(array_agg(object_key ORDER BY object_key), ARRAY[]::text[]) INTO keys
    FROM jsonb_object_keys(doc) AS object_key;
  IF keys IS DISTINCT FROM ARRAY['admission_id', 'artifact_b64', 'build_id', 'environment', 'target', 'v']::text[] THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  IF jsonb_typeof(doc -> 'v') <> 'number' OR (doc ->> 'v') <> '1'
     OR jsonb_typeof(doc -> 'admission_id') <> 'string'
     OR jsonb_typeof(doc -> 'artifact_b64') <> 'string'
     OR jsonb_typeof(doc -> 'build_id') <> 'string'
     OR jsonb_typeof(doc -> 'environment') <> 'string'
     OR jsonb_typeof(doc -> 'target') <> 'string'
     OR (doc ->> 'admission_id') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
     OR (doc ->> 'build_id') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
     OR (doc ->> 'environment') <> 'qualification'
     OR (doc ->> 'target') <> 'pg18-aarch64-apple-darwin'
     OR octet_length(doc ->> 'artifact_b64') = 0 THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  admission := (doc ->> 'admission_id')::uuid;
  build_text := doc ->> 'build_id';
  build := build_text::uuid;
  environment := doc ->> 'environment';
  target_text := doc ->> 'target';
  BEGIN
    raw := decode(doc ->> 'artifact_b64', 'base64');
  EXCEPTION
    WHEN others THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END;
  facts := pgagent_wasm.async_admission_facts(admission);
  IF NOT coalesce((facts ->> 'found')::boolean, false) THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'admission_absent'));
  END IF;
  IF (facts ->> 'profile_id') <> 'v29-wasm-async-admission-profile-v1' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'unsupported_profile'));
  END IF;
  binding := pgagent_wasm.async_admission_binding(admission, raw);
  IF (binding ->> 'status') <> 'ok' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', binding ->> 'status'));
  END IF;
  policy := pgagent_wasm.async_policy_id(
    facts ->> 'profile_id', facts ->> 'artifact_digest', facts ->> 'surface_digest',
    facts ->> 'parser_coordinate', facts ->> 'abi_coordinate', environment
  );
  PERFORM pg_advisory_xact_lock(829051034, hashtext('async_policy:' || policy::text));
  decision := pgagent_wasm.async_admission_policy_decision(policy);
  IF (decision ->> 'state') <> 'enabled' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'async_admission_disabled', 'policy_state', decision ->> 'state'
    ));
  END IF;
  IF (decision ->> 'provisioning_digest') IS NULL
     OR (decision ->> 'provisioning_digest')
        IS DISTINCT FROM (pgagent_wasm.async_qualification_identity() ->> 'identity_digest') THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'qualification_identity_untrusted'
    ));
  END IF;
  pre_version := (decision ->> 'policy_version')::integer;
  pre_candidate := decision ->> 'candidate_digest';
  IF (decision ->> 'artifact_digest') <> (facts ->> 'artifact_digest')
     OR (decision ->> 'surface_digest') <> (facts ->> 'surface_digest')
     OR (decision ->> 'parser_coordinate') <> (facts ->> 'parser_coordinate')
     OR (decision ->> 'abi_coordinate') <> (facts ->> 'abi_coordinate')
     OR (decision ->> 'build_id') <> build_text
     OR (decision ->> 'target') <> target_text
     OR (decision ->> 'environment') <> environment THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'async_policy_binding_mismatch'));
  END IF;
  PERFORM pg_advisory_xact_lock(829051014, hashtext('apr:' || admission::text));
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'stale_snapshot_refused'));
  END IF;
  decision := pgagent_wasm.async_admission_policy_decision(policy);
  IF (decision ->> 'state') <> 'enabled'
     OR (decision ->> 'policy_version')::integer IS DISTINCT FROM pre_version
     OR (decision ->> 'candidate_digest') IS DISTINCT FROM pre_candidate THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'async_admission_disabled', 'policy_state', decision ->> 'state'
    ));
  END IF;
  IF (decision ->> 'provisioning_digest') IS NULL
     OR (decision ->> 'provisioning_digest')
        IS DISTINCT FROM (pgagent_wasm.async_qualification_identity() ->> 'identity_digest') THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'qualification_identity_untrusted'
    ));
  END IF;
  SELECT * INTO existing FROM v29_cordis.wasm_artifact_approvals AS pin
   WHERE pin.admission_id = admission AND pin.state = 'active';
  IF FOUND THEN
    IF existing.profile_id = 'v29-wasm-async-admission-profile-v1'
       AND existing.admission_context_digest = (binding ->> 'admission_context_digest')
       AND existing.artifact_digest = (binding ->> 'artifact_digest')
       AND existing.surface_digest = (binding ->> 'surface_digest')
       AND existing.expected_contract_id = 'pgagent:fiber-async@1.0.0#fiber'
       AND existing.expected_wit_source_digest = (binding ->> 'expected_wit_source_digest')
       AND existing.abi_coordinate = (binding ->> 'abi_coordinate')
       AND existing.section_digests = (binding -> 'section_digests')
       AND existing.parser_coordinate = (binding ->> 'parser_coordinate')
       AND existing.build_id = build
       AND existing.environment = environment
       AND existing.target = target_text
       AND existing.policy_id = policy
       AND existing.policy_version = (decision ->> 'policy_version')::integer
       AND existing.candidate_digest = decision ->> 'candidate_digest' THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object(
        'approval_id', existing.approval_id::text, 'disposition', 'replay', 'grant_seq', existing.grant_seq
      ));
    END IF;
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'approval_id', existing.approval_id::text, 'disposition', 'conflict', 'reason_code', 'approval_conflict'
    ));
  END IF;
  SELECT coalesce(max(pin.grant_seq), 0) + 1 INTO seq
    FROM v29_cordis.wasm_artifact_approvals AS pin WHERE pin.admission_id = admission;
  approval := v29_cordis.wasm_approval_uuid5('v29-wasm-approval:' || admission::text || ':' || seq::text);
  BEGIN
    INSERT INTO v29_cordis.wasm_artifact_approvals (
      approval_id, admission_id, grant_seq, admission_context_digest, profile_id, schema_id,
      schema_version, parser_coordinate, surface_model_version, artifact_digest, expected_contract_id,
      expected_wit_source_digest, abi_coordinate, surface_digest, section_digests, approved_by,
      build_id, environment, target, policy_id, policy_version, candidate_digest
    ) VALUES (
      approval, admission, seq,
      binding ->> 'admission_context_digest', binding ->> 'profile_id', binding ->> 'schema_id',
      (binding ->> 'schema_version')::integer, binding ->> 'parser_coordinate',
      (binding ->> 'surface_model_version')::integer, binding ->> 'artifact_digest',
      'pgagent:fiber-async@1.0.0#fiber', binding ->> 'expected_wit_source_digest',
      binding ->> 'abi_coordinate', binding ->> 'surface_digest', binding -> 'section_digests',
      session_user::text, build, environment, target_text, policy,
      (decision ->> 'policy_version')::integer, decision ->> 'candidate_digest'
    );
  EXCEPTION
    WHEN unique_violation THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'conflict', 'reason_code', 'approval_conflict'));
    WHEN check_violation THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'approval_binding_rejected'));
  END;
  RETURN pgagent_wasm.closed_response(jsonb_build_object(
    'approval_id', approval::text, 'disposition', 'committed', 'grant_seq', seq
  ));
END;
$aap$;

CREATE FUNCTION pgagent_wasm.async_approval_facts(approval uuid, lock_row boolean DEFAULT false)
RETURNS jsonb
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $aafacts$
DECLARE
  row_data record;
BEGIN
  IF coalesce(lock_row, false) THEN
    SELECT * INTO row_data FROM v29_cordis.wasm_artifact_approvals AS pin
     WHERE pin.approval_id = approval FOR SHARE;
  ELSE
    SELECT * INTO row_data FROM v29_cordis.wasm_artifact_approvals AS pin
     WHERE pin.approval_id = approval;
  END IF;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('found', false);
  END IF;
  RETURN jsonb_build_object(
    'found', true,
    'active', row_data.state = 'active',
    'approval_id', row_data.approval_id::text,
    'admission_id', row_data.admission_id::text,
    'profile_id', row_data.profile_id,
    'artifact_digest', row_data.artifact_digest,
    'surface_digest', row_data.surface_digest,
    'expected_wit_source_digest', row_data.expected_wit_source_digest,
    'parser_coordinate', row_data.parser_coordinate,
    'abi_coordinate', row_data.abi_coordinate,
    'build_id', row_data.build_id::text,
    'environment', row_data.environment,
    'target', row_data.target,
    'policy_id', row_data.policy_id::text,
    'policy_version', row_data.policy_version,
    'candidate_digest', row_data.candidate_digest,
    'approved_by', row_data.approved_by
  );
END;
$aafacts$;

CREATE FUNCTION pgagent_wasm.async_admission_attest(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $aat$
<<fn>>
DECLARE
  body text;
  doc jsonb;
  keys text[];
  approval uuid;
  build_text text;
  build uuid;
  evidence text;
  facts jsonb;
  decision jsonb;
  existing record;
  policy uuid;
  attestation uuid;
  attestor text;
  pre_version integer;
  signed_wit text;
  signed_doc text;
  signed_resolver text;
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
  SELECT coalesce(array_agg(object_key ORDER BY object_key), ARRAY[]::text[]) INTO keys
    FROM jsonb_object_keys(doc) AS object_key;
  IF keys IS DISTINCT FROM ARRAY['approval_id', 'build_id', 'evidence_digest', 'v']::text[] THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  IF jsonb_typeof(doc -> 'v') <> 'number' OR (doc ->> 'v') <> '1'
     OR jsonb_typeof(doc -> 'approval_id') <> 'string'
     OR jsonb_typeof(doc -> 'build_id') <> 'string'
     OR jsonb_typeof(doc -> 'evidence_digest') <> 'string'
     OR (doc ->> 'approval_id') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
     OR (doc ->> 'build_id') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
     OR (doc ->> 'evidence_digest') !~ '^[0-9a-f]{64}$' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  approval := (doc ->> 'approval_id')::uuid;
  build_text := doc ->> 'build_id';
  build := build_text::uuid;
  evidence := doc ->> 'evidence_digest';
  facts := pgagent_wasm.async_approval_facts(approval);
  IF NOT coalesce((facts ->> 'found')::boolean, false) THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'approval_absent'));
  END IF;
  IF (facts ->> 'profile_id') <> 'v29-wasm-async-admission-profile-v1' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'unsupported_profile'));
  END IF;
  policy := (facts ->> 'policy_id')::uuid;
  pre_version := (facts ->> 'policy_version')::integer;
  PERFORM pg_advisory_xact_lock(829051034, hashtext('async_policy:' || policy::text));
  PERFORM pg_advisory_xact_lock(829051014, hashtext('apr:' || (facts ->> 'admission_id')));
  PERFORM pg_advisory_xact_lock(829051014, hashtext('apk:' || approval::text));
  facts := pgagent_wasm.async_approval_facts(approval, true);
  IF NOT coalesce((facts ->> 'active')::boolean, false) THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'approval_inactive'));
  END IF;
  IF (facts ->> 'policy_version')::integer IS DISTINCT FROM pre_version THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'async_policy_binding_mismatch'));
  END IF;
  IF (facts ->> 'build_id') IS DISTINCT FROM build_text THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'approval_binding_mismatch'));
  END IF;
  decision := pgagent_wasm.async_admission_policy_decision(policy);
  IF (decision ->> 'state') <> 'enabled'
     OR (decision ->> 'artifact_digest') <> (facts ->> 'artifact_digest')
     OR (decision ->> 'surface_digest') <> (facts ->> 'surface_digest')
     OR (decision ->> 'build_id') <> (facts ->> 'build_id')
     OR (decision ->> 'target') <> (facts ->> 'target')
     OR (decision ->> 'environment') <> (facts ->> 'environment')
     OR (decision ->> 'policy_version')::integer IS DISTINCT FROM (facts ->> 'policy_version')::integer
     OR (decision ->> 'candidate_digest') <> (facts ->> 'candidate_digest') THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'async_policy_binding_mismatch', 'policy_state', decision ->> 'state'));
  END IF;
  IF (decision ->> 'provisioning_digest') IS NULL
     OR (decision ->> 'provisioning_digest')
        IS DISTINCT FROM (pgagent_wasm.async_qualification_identity() ->> 'identity_digest') THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'qualification_identity_untrusted'));
  END IF;
  attestor := session_user::text;
  IF attestor IS NULL OR btrim(attestor) = '' OR attestor = (facts ->> 'approved_by') THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'attestor_not_independent'));
  END IF;
  SELECT pin.contract_document_digest, pin.resolver_digest, pin.expected_wit_source_digest
    INTO signed_doc, signed_resolver, signed_wit
    FROM pgagent_wasm.expected_wit_contracts AS pin
   WHERE pin.contract_id = 'pgagent:fiber-async@1.0.0#fiber';
  SELECT * INTO existing FROM pgagent_wasm.async_admission_attestations AS pin
   WHERE pin.approval_id = approval;
  IF FOUND THEN
    IF existing.evidence_digest = evidence
       AND existing.build_id = build
       AND existing.attestor_identity = attestor
       AND existing.admission_id = (facts ->> 'admission_id')::uuid
       AND existing.artifact_digest = (facts ->> 'artifact_digest')
       AND existing.surface_digest = (facts ->> 'surface_digest')
       AND existing.policy_id = policy
       AND existing.policy_version = (facts ->> 'policy_version')::integer
       AND existing.candidate_digest = (facts ->> 'candidate_digest')
       AND existing.target = (facts ->> 'target')
       AND existing.environment = (facts ->> 'environment') THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object(
        'attestation_id', existing.attestation_id::text, 'disposition', 'replay'
      ));
    END IF;
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'attestation_id', existing.attestation_id::text,
      'disposition', 'conflict', 'reason_code', 'async_attestation_conflict'
    ));
  END IF;
  attestation := pgagent_wasm.uuid5_url('v29-wasm-async-attestation:' || approval::text || ':' || evidence || ':' || build_text);
  BEGIN
    INSERT INTO pgagent_wasm.async_admission_attestations (
      attestation_id, approval_id, admission_id, profile_id, artifact_digest, surface_digest,
      expected_wit_source_digest, contract_document_digest, resolver_coordinate, resolver_digest,
      parser_coordinate, abi_coordinate, build_id, target, environment, policy_id, policy_version,
      candidate_digest, evidence_digest, attestor_identity
    ) VALUES (
      attestation, approval, (facts ->> 'admission_id')::uuid, facts ->> 'profile_id',
      facts ->> 'artifact_digest', facts ->> 'surface_digest', signed_wit, signed_doc,
      facts ->> 'parser_coordinate', signed_resolver, facts ->> 'parser_coordinate',
      facts ->> 'abi_coordinate', build, facts ->> 'target', facts ->> 'environment',
      policy, (facts ->> 'policy_version')::integer, facts ->> 'candidate_digest',
      evidence, attestor
    );
  EXCEPTION
    WHEN unique_violation THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'conflict', 'reason_code', 'async_attestation_conflict'));
    WHEN check_violation THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object('disposition', 'refused', 'reason_code', 'attestation_binding_rejected'));
  END;
  RETURN pgagent_wasm.closed_response(jsonb_build_object('attestation_id', attestation::text, 'disposition', 'committed'));
END;
$aat$;

CREATE FUNCTION pgagent_wasm.async_admission_exists(admission uuid)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $aex$
  SELECT EXISTS (
    SELECT 1 FROM pgagent_wasm.artifact_admissions AS pin
     WHERE pin.admission_id = async_admission_exists.admission
       AND pin.profile_id = 'v29-wasm-async-admission-profile-v1'
  );
$aex$;

ALTER TABLE v29_cordis.wasm_artifact_approvals
  DROP CONSTRAINT wasm_artifact_approvals_profile;
ALTER TABLE v29_cordis.wasm_artifact_approvals
  ADD CONSTRAINT wasm_artifact_approvals_profile CHECK (
    profile_id IN (
      'v29-wasm-admission-profile-v1',
      'v29-wasm-host-admission-profile-v1',
      'v29-wasm-async-admission-profile-v1'
    )
    AND schema_id = 'v29-wasm-admission-declaration-v1'
    AND schema_version = 1
    AND surface_model_version = 1
    AND parser_coordinate IN (
      'wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0',
      'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0'
    )
    AND (
      (profile_id = 'v29-wasm-admission-profile-v1' AND expected_contract_id = 'pgagent:fiber-core@1.0.0#fiber')
      OR (profile_id = 'v29-wasm-host-admission-profile-v1' AND expected_contract_id = 'pgagent:fiber-host@1.1.0#fiber')
      OR (profile_id = 'v29-wasm-async-admission-profile-v1'
        AND expected_contract_id = 'pgagent:fiber-async@1.0.0#fiber'
        AND parser_coordinate = 'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0')
    )
  );
ALTER TABLE v29_cordis.wasm_artifact_approvals
  DROP CONSTRAINT wasm_artifact_approvals_context;
ALTER TABLE v29_cordis.wasm_artifact_approvals
  ADD CONSTRAINT wasm_artifact_approvals_context CHECK (
    (profile_id = 'v29-wasm-admission-profile-v1' AND admission_context_digest IN (
      '3fdd25bf1a224773603176c93c6ed80693a3fe5a6b6bcc6150a8ff08988b0700',
      'cf9cdfa0535c9dff5d8f4a0af2b3a13320930c12fb48bd43b86a524e3942959b'))
    OR (profile_id = 'v29-wasm-host-admission-profile-v1'
      AND admission_context_digest = '18001ec414b8f3260549cfa41444fd560dfdb68f6d5ba4371596c5c0874c7923')
    OR (profile_id = 'v29-wasm-async-admission-profile-v1'
      AND admission_context_digest = pgagent_wasm.async_admission_context_digest(
        profile_id, schema_id, schema_version, parser_coordinate, surface_model_version))
  );
ALTER TABLE v29_cordis.wasm_artifact_approvals
  DROP CONSTRAINT IF EXISTS wasm_artifact_approvals_async_binding;
ALTER TABLE v29_cordis.wasm_artifact_approvals
  ADD CONSTRAINT wasm_artifact_approvals_async_binding CHECK (
    (profile_id = 'v29-wasm-async-admission-profile-v1'
      AND build_id IS NOT NULL
      AND environment IS NOT NULL AND environment = 'qualification'
      AND target IS NOT NULL AND target = 'pg18-aarch64-apple-darwin'
      AND policy_id IS NOT NULL
      AND policy_version IS NOT NULL
      AND candidate_digest ~ '^[0-9a-f]{64}$')
    OR (profile_id <> 'v29-wasm-async-admission-profile-v1'
      AND build_id IS NULL
      AND environment IS NULL
      AND target IS NULL
      AND policy_id IS NULL
      AND policy_version IS NULL
      AND candidate_digest IS NULL)
  );
CREATE TRIGGER async_approval_binding_guard
  BEFORE UPDATE ON v29_cordis.wasm_artifact_approvals
  FOR EACH ROW EXECUTE FUNCTION pgagent_wasm.async_approval_binding_guard();

ALTER FUNCTION pgagent_wasm.async_approval_binding_guard() OWNER TO v29_cordis_executor;
ALTER FUNCTION pgagent_wasm.async_admission_binding(uuid, bytea) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.async_admission_approve(bytea) OWNER TO v29_cordis_executor;
ALTER FUNCTION pgagent_wasm.async_approval_facts(uuid, boolean) OWNER TO v29_cordis_executor;
ALTER FUNCTION pgagent_wasm.async_admission_attest(bytea) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.async_admission_exists(uuid) OWNER TO v29_wasm_extension_owner;
ALTER TABLE pgagent_wasm.async_admission_attestations OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.async_approval_binding_guard() FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.async_admission_binding(uuid, bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.async_admission_approve(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.async_approval_facts(uuid, boolean) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.async_admission_attest(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.async_admission_exists(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm.async_admission_binding(uuid, bytea) TO v29_cordis_executor;
GRANT EXECUTE ON FUNCTION pgagent_wasm.async_admission_approve(bytea) TO v29_loader_admin;
GRANT EXECUTE ON FUNCTION pgagent_wasm.async_admission_attest(bytea) TO v29_migration_admin;
GRANT EXECUTE ON FUNCTION pgagent_wasm.async_approval_facts(uuid, boolean) TO v29_wasm_extension_owner;
GRANT SELECT ON TABLE pgagent_wasm.async_admission_attestations TO v29_cordis_executor;
GRANT EXECUTE ON FUNCTION pgagent_wasm.async_admission_exists(uuid) TO v29_cordis_executor;
GRANT EXECUTE ON FUNCTION pgagent_wasm.async_admission_context_digest(text, text, integer, text, integer) TO v29_cordis_executor;

CREATE FUNCTION pgagent_wasm.async_admission_facts(admission uuid)
RETURNS jsonb
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $aaf$
  SELECT coalesce(
    (SELECT jsonb_build_object(
       'found', true,
       'admission_id', pin.admission_id::text,
       'profile_id', pin.profile_id,
       'contract_id', pin.expected_contract_id,
       'abi_coordinate', pin.abi_coordinate,
       'artifact_digest', pin.artifact_digest,
       'surface_digest', pin.surface_digest,
       'parser_coordinate', pin.parser_coordinate,
       'admission_context_digest', pin.admission_context_digest
     ) FROM pgagent_wasm.artifact_admissions AS pin
      WHERE pin.admission_id = async_admission_facts.admission),
    jsonb_build_object('found', false)
  );
$aaf$;

CREATE FUNCTION pgagent_wasm.async_admission_gate(admission uuid)
RETURNS jsonb
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $agt$
DECLARE
  facts jsonb;
  approval record;
  attested record;
  decision jsonb;
  policy uuid;
BEGIN
  facts := pgagent_wasm.async_admission_facts(admission);
  IF NOT coalesce((facts ->> 'found')::boolean, false) THEN
    RETURN jsonb_build_object('status', 'denied', 'reason_code', 'admission_absent');
  END IF;
  IF (facts ->> 'profile_id') <> 'v29-wasm-async-admission-profile-v1' THEN
    RETURN jsonb_build_object('status', 'denied', 'reason_code', 'unsupported_profile');
  END IF;
  policy := pgagent_wasm.async_policy_id(
    facts ->> 'profile_id', facts ->> 'artifact_digest', facts ->> 'surface_digest',
    facts ->> 'parser_coordinate', facts ->> 'abi_coordinate', 'qualification'
  );
  decision := pgagent_wasm.async_admission_policy_decision(policy);
  IF (decision ->> 'state') <> 'enabled' THEN
    RETURN jsonb_build_object('status', 'denied', 'reason_code', 'async_admission_disabled',
      'policy_state', decision ->> 'state');
  END IF;
  IF (decision ->> 'artifact_digest') <> (facts ->> 'artifact_digest')
     OR (decision ->> 'surface_digest') <> (facts ->> 'surface_digest')
     OR (decision ->> 'parser_coordinate') <> (facts ->> 'parser_coordinate')
     OR (decision ->> 'abi_coordinate') <> (facts ->> 'abi_coordinate') THEN
    RETURN jsonb_build_object('status', 'denied', 'reason_code', 'async_policy_binding_mismatch');
  END IF;
  IF (decision ->> 'provisioning_digest') IS NULL
     OR (decision ->> 'provisioning_digest')
        IS DISTINCT FROM (pgagent_wasm.async_qualification_identity() ->> 'identity_digest') THEN
    RETURN jsonb_build_object('status', 'denied', 'reason_code', 'qualification_identity_untrusted');
  END IF;
  SELECT * INTO approval FROM v29_cordis.wasm_artifact_approvals AS pin
   WHERE pin.admission_id = admission AND pin.state = 'active';
  IF NOT FOUND THEN
    RETURN jsonb_build_object('status', 'denied', 'reason_code', 'async_approval_absent');
  END IF;
  IF approval.profile_id <> 'v29-wasm-async-admission-profile-v1'
     OR approval.build_id::text IS DISTINCT FROM (decision ->> 'build_id')
     OR approval.target IS DISTINCT FROM (decision ->> 'target')
     OR approval.environment IS DISTINCT FROM (decision ->> 'environment')
     OR approval.policy_id::text IS DISTINCT FROM (decision ->> 'policy_id')
     OR approval.policy_version IS DISTINCT FROM (decision ->> 'policy_version')::integer
     OR approval.candidate_digest IS DISTINCT FROM (decision ->> 'candidate_digest') THEN
    RETURN jsonb_build_object('status', 'denied', 'reason_code', 'async_approval_mismatch');
  END IF;
  SELECT * INTO attested FROM pgagent_wasm.async_admission_attestations AS pin
   WHERE pin.approval_id = approval.approval_id;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('status', 'denied', 'reason_code', 'async_attestation_absent');
  END IF;
  IF attested.artifact_digest IS DISTINCT FROM approval.artifact_digest
     OR attested.surface_digest IS DISTINCT FROM approval.surface_digest
     OR attested.build_id IS DISTINCT FROM approval.build_id
     OR attested.target IS DISTINCT FROM approval.target
     OR attested.environment IS DISTINCT FROM approval.environment
     OR attested.policy_id IS DISTINCT FROM approval.policy_id
     OR attested.policy_version IS DISTINCT FROM approval.policy_version
     OR attested.candidate_digest IS DISTINCT FROM approval.candidate_digest THEN
    RETURN jsonb_build_object('status', 'denied', 'reason_code', 'async_attestation_mismatch');
  END IF;
  RETURN jsonb_build_object(
    'status', 'admitted',
    'admission_id', facts ->> 'admission_id',
    'approval_id', approval.approval_id::text,
    'attestation_id', attested.attestation_id::text,
    'profile_id', facts ->> 'profile_id',
    'contract_id', facts ->> 'contract_id',
    'abi_coordinate', facts ->> 'abi_coordinate',
    'artifact_digest', facts ->> 'artifact_digest',
    'surface_digest', facts ->> 'surface_digest',
    'build_id', approval.build_id::text,
    'environment', approval.environment,
    'target', approval.target,
    'policy_id', approval.policy_id::text,
    'policy_version', approval.policy_version,
    'candidate_digest', approval.candidate_digest,
    'revocation_generation', (decision ->> 'revocation_generation')::bigint,
    'execution', 'unavailable',
    'execution_reason', 'async_executor_not_installed'
  );
END;
$agt$;

ALTER FUNCTION pgagent_wasm.async_admission_facts(uuid) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.async_admission_gate(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION pgagent_wasm.async_admission_facts(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.async_admission_gate(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm.async_admission_facts(uuid) TO v29_cordis_executor;
GRANT EXECUTE ON FUNCTION pgagent_wasm.async_admission_gate(uuid) TO v29_loader_admin, v29_readonly;
GRANT EXECUTE ON FUNCTION pgagent_wasm.async_policy_id(text, text, text, text, text, text) TO v29_cordis_executor;
GRANT EXECUTE ON FUNCTION pgagent_wasm.async_admission_policy_decision(uuid) TO v29_cordis_executor;
ALTER FUNCTION pgagent_wasm.async_provisioning_digest(text, integer, boolean, text, oid, text, timestamptz) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.async_qualification_identity() OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.async_provisioning_digest(text, integer, boolean, text, oid, text, timestamptz) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.async_qualification_identity() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm.async_qualification_identity() TO v29_readonly, v29_cordis_executor;

CREATE OR REPLACE FUNCTION v29_cordis.wasm_artifact_approve(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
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

  IF (binding ->> 'profile_id') = 'v29-wasm-async-admission-profile-v1' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'async_execution_not_installed'
    ));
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


CREATE OR REPLACE FUNCTION v29_cordis.wasm_artifact_approval_require(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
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

  IF existing.profile_id = 'v29-wasm-async-admission-profile-v1' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'approval_id', existing.approval_id::text,
      'verdict', 'denied',
      'reason_code', 'async_execution_not_installed'
    ));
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


CREATE OR REPLACE FUNCTION v29_cordis.wasm_artifact_approve_for_execution(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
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
  IF pgagent_wasm.async_admission_exists((doc ->> 'admission_id')::uuid) THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'async_execution_not_installed'
    ));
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


CREATE OR REPLACE FUNCTION v29_cordis.wasm_execution_share_lock(target_admission uuid, target_approval uuid)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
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
  IF EXISTS (
       SELECT 1 FROM v29_cordis.wasm_artifact_approvals AS pin
        WHERE pin.admission_id = target_admission
          AND pin.profile_id = 'v29-wasm-async-admission-profile-v1'
     ) OR EXISTS (
       SELECT 1 FROM v29_cordis.wasm_artifact_approvals AS pin
        WHERE pin.approval_id = target_approval
          AND pin.profile_id = 'v29-wasm-async-admission-profile-v1'
     ) THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'rows', 3, 'reason_code', 'async_execution_not_installed'
    ));
  END IF;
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


CREATE OR REPLACE FUNCTION v29_cordis.wasm_artifact_approval_supersede(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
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

  IF existing.profile_id = 'v29-wasm-async-admission-profile-v1'
     OR next_row.profile_id = 'v29-wasm-async-admission-profile-v1' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'async_execution_not_installed'
    ));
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



ALTER TABLE pgagent_wasm.expected_wit_contracts
  DROP CONSTRAINT IF EXISTS expected_wit_contracts_resolver_pin;
ALTER TABLE pgagent_wasm.expected_wit_contracts
  ADD CONSTRAINT expected_wit_contracts_resolver_pin CHECK (
    (contract_id <> 'pgagent:fiber-async@1.0.0#fiber'
      AND resolver_coordinate IS NULL
      AND resolver_digest IS NULL)
    OR (contract_id = 'pgagent:fiber-async@1.0.0#fiber'
      AND resolver_coordinate = 'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0'
      AND resolver_digest ~ '^[0-9a-f]{64}$')
  );

ALTER TABLE pgagent_wasm.artifact_admissions
  DROP CONSTRAINT artifact_admissions_profile;
ALTER TABLE pgagent_wasm.artifact_admissions
  ADD CONSTRAINT artifact_admissions_profile CHECK (
    profile_id IN (
      'v29-wasm-admission-profile-v1',
      'v29-wasm-host-admission-profile-v1',
      'v29-wasm-async-admission-profile-v1'
    )
    AND schema_id = 'v29-wasm-admission-declaration-v1'
    AND schema_version = 1
    AND surface_model_version = 1
    AND parser_coordinate IN (
      'wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0',
      'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0'
    )
    AND resolver_coordinate = parser_coordinate
    AND (
      (profile_id = 'v29-wasm-admission-profile-v1'
        AND expected_contract_id = 'pgagent:fiber-core@1.0.0#fiber')
      OR (profile_id = 'v29-wasm-host-admission-profile-v1'
        AND expected_contract_id = 'pgagent:fiber-host@1.1.0#fiber')
      OR (profile_id = 'v29-wasm-async-admission-profile-v1'
        AND expected_contract_id = 'pgagent:fiber-async@1.0.0#fiber'
        AND parser_coordinate = 'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0')
    )
  );
ALTER TABLE pgagent_wasm.artifact_admission_rejections
  DROP CONSTRAINT artifact_admission_rejections_profile;
ALTER TABLE pgagent_wasm.artifact_admission_rejections
  ADD CONSTRAINT artifact_admission_rejections_profile CHECK (
    profile_id IN (
      'v29-wasm-admission-profile-v1',
      'v29-wasm-host-admission-profile-v1',
      'v29-wasm-async-admission-profile-v1'
    )
    AND schema_id = 'v29-wasm-admission-declaration-v1'
    AND schema_version = 1
    AND surface_model_version = 1
    AND parser_coordinate IN (
      'wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0',
      'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0'
    )
    AND (
      (profile_id = 'v29-wasm-admission-profile-v1'
        AND expected_contract_id = 'pgagent:fiber-core@1.0.0#fiber')
      OR (profile_id = 'v29-wasm-host-admission-profile-v1'
        AND expected_contract_id = 'pgagent:fiber-host@1.1.0#fiber')
      OR (profile_id = 'v29-wasm-async-admission-profile-v1'
        AND expected_contract_id = 'pgagent:fiber-async@1.0.0#fiber'
        AND parser_coordinate = 'wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0')
    )
  );
ALTER TABLE pgagent_wasm.artifact_admissions
  DROP CONSTRAINT artifact_admissions_context;
ALTER TABLE pgagent_wasm.artifact_admissions
  ADD CONSTRAINT artifact_admissions_context CHECK (
    admission_context_digest ~ '^[0-9a-f]{64}$'
    AND (
      (profile_id = 'v29-wasm-admission-profile-v1'
        AND admission_context_digest = pgagent_wasm.admission_context_digest(
          profile_id, schema_id, schema_version, parser_coordinate, surface_model_version))
      OR (profile_id = 'v29-wasm-host-admission-profile-v1'
        AND admission_context_digest = pgagent_wasm.host_admission_context_digest(
          profile_id, schema_id, schema_version, parser_coordinate, surface_model_version))
      OR (profile_id = 'v29-wasm-async-admission-profile-v1'
        AND admission_context_digest = pgagent_wasm.async_admission_context_digest(
          profile_id, schema_id, schema_version, parser_coordinate, surface_model_version))
    )
  );
ALTER TABLE pgagent_wasm.artifact_admission_rejections
  DROP CONSTRAINT artifact_admission_rejections_context;
ALTER TABLE pgagent_wasm.artifact_admission_rejections
  ADD CONSTRAINT artifact_admission_rejections_context CHECK (
    admission_context_digest ~ '^[0-9a-f]{64}$'
    AND (
      (profile_id = 'v29-wasm-admission-profile-v1'
        AND admission_context_digest = pgagent_wasm.admission_context_digest(
          profile_id, schema_id, schema_version, parser_coordinate, surface_model_version))
      OR (profile_id = 'v29-wasm-host-admission-profile-v1'
        AND admission_context_digest = pgagent_wasm.host_admission_context_digest(
          profile_id, schema_id, schema_version, parser_coordinate, surface_model_version))
      OR (profile_id = 'v29-wasm-async-admission-profile-v1'
        AND admission_context_digest = pgagent_wasm.async_admission_context_digest(
          profile_id, schema_id, schema_version, parser_coordinate, surface_model_version))
    )
  );

ALTER FUNCTION pgagent_wasm.async_admission_context_digest(text, text, integer, text, integer) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.async_section_digest(text, bytea[]) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.async_policy_id(text, text, text, text, text, text) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.async_candidate_digest(text, text, text, text, text, text, text, text, text, text, text, text, text) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.async_expected_contract_register(bytea) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.async_admission_policy_decision(uuid) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.async_admission_policy_publish(bytea) OWNER TO v29_wasm_extension_owner;
ALTER FUNCTION pgagent_wasm.async_admission_policy_revoke(bytea) OWNER TO v29_wasm_extension_owner;

REVOKE ALL ON FUNCTION pgagent_wasm.async_admission_context_digest(text, text, integer, text, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.async_section_digest(text, bytea[]) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.async_policy_id(text, text, text, text, text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.async_candidate_digest(text, text, text, text, text, text, text, text, text, text, text, text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.async_expected_contract_register(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.async_admission_policy_decision(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.async_admission_policy_publish(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_wasm.async_admission_policy_revoke(bytea) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION pgagent_wasm.async_expected_contract_register(bytea) TO v29_migration_admin;
GRANT EXECUTE ON FUNCTION pgagent_wasm.async_admission_policy_publish(bytea) TO v29_loader_admin;
GRANT EXECUTE ON FUNCTION pgagent_wasm.async_admission_policy_revoke(bytea) TO v29_loader_admin;
GRANT EXECUTE ON FUNCTION pgagent_wasm.async_admission_policy_decision(uuid) TO v29_loader_admin, v29_readonly;
-- v29-migration-step-end: 0034_wasm_async_admission
