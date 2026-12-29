-- v29-migration-step: 0026_wasm_host_import
-- G7-1 synchronous host import catalog (additive, default closed).
--
-- This step installs catalog, registration and audit surfaces only. It does
-- not install, enable or call a host native symbol: the controlled public
-- entry `pgagent_wasm.execute_host_step(bytea)` refuses with
-- `host_import_disabled` while no enable policy exists and with
-- `host_native_unwired` when the policy exists but the private native symbol
-- declared by extension script 1.1.0 is absent. No enable row is inserted
-- here, no core `execute_step` byte is edited, and no role is created.
-- The schema-wide default privileges were already installed by step 14; this
-- step adds no global default-privilege side effect of its own.
--
CREATE TABLE pgagent_wasm.host_import_policy (
  policy_id uuid NOT NULL,
  policy_version integer NOT NULL,
  environment text NOT NULL,
  host_contract_id text NOT NULL,
  host_runtime_manifest_digest text NOT NULL,
  resolver_manifest_digest text NOT NULL,
  native_build_digest text NOT NULL,
  callback_set_digest text NOT NULL,
  reentry_evidence_digest text,
  qualification_cluster_nonce text,
  action text NOT NULL,
  supersedes_policy_version integer,
  reason_digest text,
  decision_seq bigint GENERATED ALWAYS AS IDENTITY,
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT host_import_policy_pkey PRIMARY KEY (policy_id, policy_version),
  CONSTRAINT host_import_policy_environment CHECK (environment IN ('qualification', 'production')),
  CONSTRAINT host_import_policy_action CHECK (action IN ('enable', 'revoke')),
  CONSTRAINT host_import_policy_contract CHECK (
    host_contract_id ~ '^pgagent:fiber-host@[0-9]+[.][0-9]+[.][0-9]+#fiber$'
  ),
  CONSTRAINT host_import_policy_digests CHECK (
    host_runtime_manifest_digest ~ '^[0-9a-f]{64}$'
    AND resolver_manifest_digest ~ '^[0-9a-f]{64}$'
    AND native_build_digest ~ '^[0-9a-f]{64}$'
    AND callback_set_digest ~ '^[0-9a-f]{64}$'
    AND (reentry_evidence_digest IS NULL OR reentry_evidence_digest ~ '^[0-9a-f]{64}$')
    AND (reason_digest IS NULL OR reason_digest ~ '^[0-9a-f]{64}$')
  ),
  CONSTRAINT host_import_policy_version CHECK (
    policy_version > 0
    AND (supersedes_policy_version IS NULL OR supersedes_policy_version = policy_version - 1)
  ),
  CONSTRAINT host_import_policy_qualification CHECK (
    environment <> 'qualification' OR action = 'revoke'
    OR (qualification_cluster_nonce IS NOT NULL AND reentry_evidence_digest IS NULL)
  ),
  CONSTRAINT host_import_policy_production CHECK (
    environment <> 'production' OR action = 'revoke'
    OR (qualification_cluster_nonce IS NULL AND reentry_evidence_digest IS NOT NULL)
  ),
  CONSTRAINT host_import_policy_actor CHECK (btrim(created_by) <> '')
);
ALTER TABLE pgagent_wasm.host_import_policy OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON TABLE pgagent_wasm.host_import_policy FROM PUBLIC;
GRANT SELECT ON TABLE pgagent_wasm.host_import_policy TO v29_readonly;
CREATE TRIGGER host_import_policy_no_update
  BEFORE UPDATE ON pgagent_wasm.host_import_policy
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER host_import_policy_no_delete
  BEFORE DELETE ON pgagent_wasm.host_import_policy
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER host_import_policy_no_truncate
  BEFORE TRUNCATE ON pgagent_wasm.host_import_policy
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

CREATE TABLE pgagent_wasm.host_callback_registrations (
  registration_id uuid NOT NULL,
  registration_version integer NOT NULL,
  target_kind text NOT NULL,
  artifact_approval_id text NOT NULL,
  op text NOT NULL,
  resource text NOT NULL,
  principal_scope text NOT NULL,
  status text NOT NULL,
  expires_at timestamptz NOT NULL,
  registration_digest text NOT NULL,
  supersedes_registration_version integer,
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT host_callback_registrations_pkey PRIMARY KEY (registration_id, registration_version),
  CONSTRAINT host_callback_registrations_target_kind CHECK (target_kind IN ('invoke', 'query')),
  CONSTRAINT host_callback_registrations_status CHECK (status IN ('registered', 'revoked')),
  CONSTRAINT host_callback_registrations_digest CHECK (registration_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT host_callback_registrations_scope CHECK (
    btrim(artifact_approval_id) <> '' AND btrim(op) <> '' AND btrim(resource) <> ''
    AND btrim(principal_scope) <> '' AND btrim(created_by) <> ''
  ),
  CONSTRAINT host_callback_registrations_version CHECK (
    registration_version > 0
    AND (supersedes_registration_version IS NULL
         OR supersedes_registration_version = registration_version - 1)
  )
);
ALTER TABLE pgagent_wasm.host_callback_registrations OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON TABLE pgagent_wasm.host_callback_registrations FROM PUBLIC;
GRANT SELECT ON TABLE pgagent_wasm.host_callback_registrations TO v29_readonly;
CREATE TRIGGER host_callback_registrations_no_update
  BEFORE UPDATE ON pgagent_wasm.host_callback_registrations
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER host_callback_registrations_no_delete
  BEFORE DELETE ON pgagent_wasm.host_callback_registrations
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER host_callback_registrations_no_truncate
  BEFORE TRUNCATE ON pgagent_wasm.host_callback_registrations
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

CREATE TABLE pgagent_wasm.query_registrations (
  query_id uuid NOT NULL,
  query_version integer NOT NULL,
  sql_text text NOT NULL,
  sql_digest text NOT NULL,
  param_schema_digest text NOT NULL,
  result_schema_digest text NOT NULL,
  role_name text NOT NULL,
  max_rows integer NOT NULL,
  max_bytes bigint NOT NULL,
  timeout_ms integer NOT NULL,
  status text NOT NULL,
  supersedes_query_version integer,
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT query_registrations_pkey PRIMARY KEY (query_id, query_version),
  CONSTRAINT query_registrations_status CHECK (status IN ('registered', 'revoked')),
  CONSTRAINT query_registrations_digests CHECK (
    sql_digest ~ '^[0-9a-f]{64}$'
    AND param_schema_digest ~ '^[0-9a-f]{64}$'
    AND result_schema_digest ~ '^[0-9a-f]{64}$'
  ),
  CONSTRAINT query_registrations_caps CHECK (
    max_rows > 0 AND max_rows <= 100000
    AND max_bytes > 0 AND max_bytes <= 16777216
    AND timeout_ms > 0 AND timeout_ms <= 60000
  ),
  CONSTRAINT query_registrations_actor CHECK (role_name ~ '^v29_[a-z_]+$' AND btrim(created_by) <> ''),
  CONSTRAINT query_registrations_version CHECK (
    query_version > 0
    AND (supersedes_query_version IS NULL OR supersedes_query_version = query_version - 1)
  )
);
ALTER TABLE pgagent_wasm.query_registrations OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON TABLE pgagent_wasm.query_registrations FROM PUBLIC;
GRANT SELECT ON TABLE pgagent_wasm.query_registrations TO v29_readonly;
CREATE TRIGGER query_registrations_no_update
  BEFORE UPDATE ON pgagent_wasm.query_registrations
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER query_registrations_no_delete
  BEFORE DELETE ON pgagent_wasm.query_registrations
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER query_registrations_no_truncate
  BEFORE TRUNCATE ON pgagent_wasm.query_registrations
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

CREATE TABLE pgagent_wasm.step_execution_links (
  step_execution_id uuid NOT NULL,
  root_step_execution_id uuid NOT NULL,
  parent_step_execution_id uuid,
  depth integer NOT NULL,
  backend_pid integer NOT NULL,
  context_digest text NOT NULL,
  snapshot_digest text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT step_execution_links_pkey PRIMARY KEY (step_execution_id),
  CONSTRAINT step_execution_links_root_fkey FOREIGN KEY (root_step_execution_id)
    REFERENCES pgagent_wasm.step_execution_links (step_execution_id),
  CONSTRAINT step_execution_links_parent_fkey FOREIGN KEY (parent_step_execution_id)
    REFERENCES pgagent_wasm.step_execution_links (step_execution_id),
  CONSTRAINT step_execution_links_digests CHECK (
    context_digest ~ '^[0-9a-f]{64}$' AND snapshot_digest ~ '^[0-9a-f]{64}$'
  ),
  CONSTRAINT step_execution_links_depth CHECK (
    (depth = 1 AND parent_step_execution_id IS NULL AND root_step_execution_id = step_execution_id)
    OR (depth > 1 AND parent_step_execution_id IS NOT NULL
        AND parent_step_execution_id <> step_execution_id
        AND root_step_execution_id <> step_execution_id)
  ),
  CONSTRAINT step_execution_links_backend CHECK (backend_pid > 0)
);
ALTER TABLE pgagent_wasm.step_execution_links OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON TABLE pgagent_wasm.step_execution_links FROM PUBLIC;
GRANT SELECT ON TABLE pgagent_wasm.step_execution_links TO v29_readonly;
CREATE TRIGGER step_execution_links_no_update
  BEFORE UPDATE ON pgagent_wasm.step_execution_links
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER step_execution_links_no_delete
  BEFORE DELETE ON pgagent_wasm.step_execution_links
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER step_execution_links_no_truncate
  BEFORE TRUNCATE ON pgagent_wasm.step_execution_links
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

CREATE TABLE pgagent_wasm.step_query_logs (
  step_execution_id uuid NOT NULL,
  query_seq smallint NOT NULL,
  query_id uuid,
  handle_digest text NOT NULL,
  params_digest text NOT NULL,
  result_digest text,
  snapshot_digest text NOT NULL,
  row_count integer,
  byte_count bigint,
  outcome text NOT NULL,
  logged_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT step_query_logs_pkey PRIMARY KEY (step_execution_id, query_seq),
  CONSTRAINT step_query_logs_step_fkey FOREIGN KEY (step_execution_id)
    REFERENCES pgagent_wasm.step_execution_links (step_execution_id),
  CONSTRAINT step_query_logs_seq CHECK (query_seq >= 0 AND query_seq < 256),
  CONSTRAINT step_query_logs_outcome CHECK (
    outcome IN ('ok', 'refused', 'error', 'external_target_requires_commit')
  ),
  CONSTRAINT step_query_logs_digests CHECK (
    handle_digest ~ '^[0-9a-f]{64}$'
    AND params_digest ~ '^[0-9a-f]{64}$'
    AND snapshot_digest ~ '^[0-9a-f]{64}$'
    AND (result_digest IS NULL OR result_digest ~ '^[0-9a-f]{64}$')
  ),
  CONSTRAINT step_query_logs_counts CHECK (
    (row_count IS NULL OR row_count >= 0) AND (byte_count IS NULL OR byte_count >= 0)
  )
);
ALTER TABLE pgagent_wasm.step_query_logs OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON TABLE pgagent_wasm.step_query_logs FROM PUBLIC;
GRANT SELECT ON TABLE pgagent_wasm.step_query_logs TO v29_readonly;
CREATE TRIGGER step_query_logs_no_update
  BEFORE UPDATE ON pgagent_wasm.step_query_logs
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER step_query_logs_no_delete
  BEFORE DELETE ON pgagent_wasm.step_query_logs
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER step_query_logs_no_truncate
  BEFORE TRUNCATE ON pgagent_wasm.step_query_logs
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

CREATE FUNCTION pgagent_wasm.host_digest_text(value text)
RETURNS text
LANGUAGE sql
IMMUTABLE
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $hdt$
  SELECT encode(public.digest(convert_to(value, 'UTF8'), 'sha256'), 'hex');
$hdt$;
ALTER FUNCTION pgagent_wasm.host_digest_text(text) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.host_digest_text(text) FROM PUBLIC;

CREATE FUNCTION pgagent_wasm.host_envelope_document(envelope bytea, required_keys text[])
RETURNS jsonb
LANGUAGE plpgsql
IMMUTABLE
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $env$
DECLARE
  body text;
  doc jsonb;
  observed text[];
  wanted text[];
BEGIN
  IF envelope IS NULL OR octet_length(envelope) = 0 OR octet_length(envelope) > 1048576 THEN
    RETURN NULL;
  END IF;
  BEGIN
    body := convert_from(envelope, 'UTF8');
    doc := body::jsonb;
  EXCEPTION
    WHEN others THEN
      RETURN NULL;
  END;
  IF doc IS NULL OR jsonb_typeof(doc) <> 'object' THEN
    RETURN NULL;
  END IF;
  IF pgagent_wasm.declaration_has_duplicate_key(body) THEN
    RETURN NULL;
  END IF;
  SELECT coalesce(array_agg(object_key ORDER BY object_key), ARRAY[]::text[])
    INTO observed
    FROM jsonb_object_keys(doc) AS object_key;
  SELECT coalesce(array_agg(key ORDER BY key), ARRAY[]::text[])
    INTO wanted
    FROM unnest(required_keys) AS key;
  IF observed IS DISTINCT FROM wanted THEN
    RETURN NULL;
  END IF;
  RETURN doc;
END;
$env$;
ALTER FUNCTION pgagent_wasm.host_envelope_document(bytea, text[]) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.host_envelope_document(bytea, text[]) FROM PUBLIC;

CREATE FUNCTION pgagent_wasm.host_callback_binding_digest(
  registration_id uuid,
  registration_version integer,
  target_kind text,
  artifact_approval_id text,
  op text,
  resource text,
  principal_scope text,
  expires_at timestamptz
)
RETURNS text
LANGUAGE sql
IMMUTABLE
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $cbd$
  SELECT pgagent_wasm.host_digest_text(
    pgagent_wasm.canonical_json(jsonb_build_object(
      'artifact_approval_id', artifact_approval_id,
      'expires_at', (extract(epoch FROM expires_at) * 1000000)::bigint,
      'op', op,
      'principal_scope', principal_scope,
      'registration_id', registration_id::text,
      'registration_version', registration_version,
      'resource', resource,
      'target_kind', target_kind
    ))
  );
$cbd$;
ALTER FUNCTION pgagent_wasm.host_callback_binding_digest(uuid, integer, text, text, text, text, text, timestamptz) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.host_callback_binding_digest(uuid, integer, text, text, text, text, text, timestamptz) FROM PUBLIC;

CREATE FUNCTION pgagent_wasm.host_import_decision(policy_id uuid)
RETURNS bytea
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $dec$
DECLARE
  decision record;
BEGIN
  -- Scoped decision: only this policy chain can speak for this policy id, so
  -- two independent policy ids can never enable or revoke each other. Within
  -- one chain the append-only supersede order decides.
  SELECT p.policy_id, p.policy_version, p.environment, p.host_contract_id,
         p.host_runtime_manifest_digest, p.resolver_manifest_digest, p.native_build_digest,
         p.callback_set_digest, p.action
    INTO decision
    FROM pgagent_wasm.host_import_policy AS p
   WHERE p.policy_id = host_import_decision.policy_id
   ORDER BY policy_version DESC
   LIMIT 1;
  IF NOT FOUND THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused',
      'policy_id', host_import_decision.policy_id::text,
      'policy_present', 'false',
      'reason_code', 'host_import_disabled'
    ));
  END IF;
  RETURN pgagent_wasm.closed_response(jsonb_build_object(
    'action', decision.action,
    'callback_set_digest', decision.callback_set_digest,
    'disposition', CASE WHEN decision.action = 'enable' THEN 'enabled' ELSE 'revoked' END,
    'environment', decision.environment,
    'host_contract_id', decision.host_contract_id,
    'host_runtime_manifest_digest', decision.host_runtime_manifest_digest,
    'native_build_digest', decision.native_build_digest,
    'policy_id', decision.policy_id::text,
    'policy_version', decision.policy_version,
    'reason_code', CASE
        WHEN decision.action = 'enable' AND decision.environment = 'production'
          THEN 'production_activation_unavailable'
        WHEN decision.action = 'enable' THEN 'host_import_enabled'
        ELSE 'host_import_revoked'
      END,
    'resolver_manifest_digest', decision.resolver_manifest_digest
  ));
END;
$dec$;
ALTER FUNCTION pgagent_wasm.host_import_decision(uuid) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.host_import_decision(uuid) FROM PUBLIC;

CREATE FUNCTION pgagent_wasm.execute_host_step(payload bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $host$
<<fn>>
DECLARE
  body text;
  doc jsonb;
  wanted_policy uuid;
  decision record;
  native_oid regprocedure;
BEGIN
  IF payload IS NULL OR octet_length(payload) = 0 OR octet_length(payload) > 1048576 THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused',
      'reason_code', 'malformed_envelope'
    ));
  END IF;
  BEGIN
    body := convert_from(payload, 'UTF8');
    doc := body::jsonb;
  EXCEPTION
    WHEN others THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object(
        'disposition', 'refused',
        'reason_code', 'malformed_envelope'
      ));
  END;
  IF doc IS NULL OR jsonb_typeof(doc) <> 'object' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused',
      'reason_code', 'malformed_envelope'
    ));
  END IF;
  BEGIN
    wanted_policy := (doc ->> 'policy_id')::uuid;
  EXCEPTION
    WHEN others THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object(
        'disposition', 'refused',
        'reason_code', 'malformed_envelope'
      ));
  END;
  IF wanted_policy IS NULL THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused',
      'reason_code', 'malformed_envelope'
    ));
  END IF;
  -- Root policy gate, scoped to the policy id named by the root envelope. The
  -- advisory key serializes publication against root admission for that policy
  -- so a committed revoke is never bypassed by a root that read an older row.
  -- M6: one global advisory key shared with publish/revoke. The decision is
  -- scoped by policy_id, but the lock must not be: a per-policy key would let a
  -- revoke commit between this read and the native call under READ COMMITTED.
  PERFORM pg_advisory_xact_lock(829051026, hashtext('host_import_policy'));
  SELECT p.policy_id, p.policy_version, p.environment, p.host_contract_id,
         p.host_runtime_manifest_digest, p.resolver_manifest_digest, p.native_build_digest,
         p.callback_set_digest, p.qualification_cluster_nonce, p.action
    INTO decision
    FROM pgagent_wasm.host_import_policy AS p
   WHERE p.policy_id = wanted_policy
   ORDER BY policy_version DESC
   LIMIT 1;
  IF NOT FOUND THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused',
      'policy_id', wanted_policy::text,
      'policy_present', 'false',
      'reason_code', 'host_import_disabled'
    ));
  END IF;
  IF decision.action <> 'enable' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused',
      'policy_id', decision.policy_id::text,
      'policy_present', 'true',
      'policy_version', decision.policy_version,
      'reason_code', 'host_import_disabled'
    ));
  END IF;
  -- Synchronous G7 only performs qualification enable. A production enable is
  -- a valid published shape but is never executable from this entry: it needs
  -- the G7-5 re-qualified native generation and an explicit activation step, so
  -- the entry refuses with a typed reason instead of downgrading production to
  -- qualification.
  IF decision.environment = 'production' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused',
      'policy_id', decision.policy_id::text,
      'policy_present', 'true',
      'policy_version', decision.policy_version,
      'reason_code', 'production_activation_unavailable'
    ));
  END IF;
  -- Qualification enable still needs its full candidate binding: this entry
  -- reads the policy row that a CHECK-guarded publisher wrote, and a row
  -- without the cluster nonce and candidate digests cannot exist.
  IF decision.environment <> 'qualification'
     OR decision.qualification_cluster_nonce IS NULL
     OR decision.host_contract_id IS NULL
     OR decision.host_runtime_manifest_digest IS NULL
     OR decision.resolver_manifest_digest IS NULL
     OR decision.native_build_digest IS NULL
     OR decision.callback_set_digest IS NULL THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused',
      'policy_id', decision.policy_id::text,
      'policy_present', 'true',
      'policy_version', decision.policy_version,
      'reason_code', 'qualification_binding_incomplete'
    ));
  END IF;
  -- The private native symbol belongs to extension script 1.1.0. Until that
  -- script is installed and the control surface is re-pinned, this entry stays
  -- closed: no guest, callback, query, child frame or receipt is produced.
  native_oid := to_regprocedure('pgagent_wasm._execute_host_step_native(bytea)');
  IF native_oid IS NULL THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused',
      'policy_id', decision.policy_id::text,
      'policy_present', 'true',
      'policy_version', decision.policy_version,
      'reason_code', 'host_native_unwired'
    ));
  END IF;
  RETURN pgagent_wasm._execute_host_step_native(payload);
END;
$host$;
ALTER FUNCTION pgagent_wasm.execute_host_step(bytea) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.execute_host_step(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_host_step(bytea) TO v29_wasm_executor;

CREATE FUNCTION pgagent_wasm.host_import_policy_publish(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $pub$
<<fn>>
DECLARE
  doc jsonb;
  rid uuid;
  rversion integer;
  renvironment text;
  raction text;
  rcontract text;
  runtime_digest text;
  resolver_digest text;
  native_digest text;
  callback_digest text;
  evidence_digest text;
  cluster_nonce text;
  supersedes integer;
  reason text;
  current_max integer;
BEGIN
  doc := pgagent_wasm.host_envelope_document(envelope, ARRAY[
    'action', 'callback_set_digest', 'environment', 'host_contract_id',
    'host_runtime_manifest_digest', 'native_build_digest', 'policy_id',
    'policy_version', 'qualification_cluster_nonce', 'reason_digest',
    'reentry_evidence_digest', 'resolver_manifest_digest', 'supersedes_policy_version', 'v'
  ]);
  IF doc IS NULL THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  IF coalesce(doc ->> 'v', '') <> '1' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'unsupported_version'));
  END IF;
  BEGIN
    rid := (doc ->> 'policy_id')::uuid;
    rversion := (doc ->> 'policy_version')::integer;
    supersedes := NULLIF(doc ->> 'supersedes_policy_version', '')::integer;
  EXCEPTION
    WHEN others THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object(
        'disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END;
  renvironment := doc ->> 'environment';
  raction := doc ->> 'action';
  rcontract := doc ->> 'host_contract_id';
  runtime_digest := nullif(doc ->> 'host_runtime_manifest_digest', '');
  resolver_digest := nullif(doc ->> 'resolver_manifest_digest', '');
  native_digest := nullif(doc ->> 'native_build_digest', '');
  callback_digest := nullif(doc ->> 'callback_set_digest', '');
  evidence_digest := nullif(doc ->> 'reentry_evidence_digest', '');
  cluster_nonce := nullif(doc ->> 'qualification_cluster_nonce', '');
  reason := nullif(doc ->> 'reason_digest', '');
  IF renvironment NOT IN ('qualification', 'production') OR raction NOT IN ('enable', 'revoke') THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  -- Closed prechecks mirror every table CHECK so a caller receives a typed
  -- reason instead of a raw constraint violation.
  IF rcontract IS NULL
     OR rcontract !~ '^pgagent:fiber-host@[0-9]+[.][0-9]+[.][0-9]+#fiber$' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'invalid_host_contract'));
  END IF;
  IF runtime_digest IS NULL OR resolver_digest IS NULL OR native_digest IS NULL
     OR callback_digest IS NULL
     OR runtime_digest !~ '^[0-9a-f]{64}$' OR resolver_digest !~ '^[0-9a-f]{64}$'
     OR native_digest !~ '^[0-9a-f]{64}$' OR callback_digest !~ '^[0-9a-f]{64}$' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'invalid_digest'));
  END IF;
  IF evidence_digest IS NOT NULL AND evidence_digest !~ '^[0-9a-f]{64}$' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'invalid_digest'));
  END IF;
  IF reason IS NOT NULL AND reason !~ '^[0-9a-f]{64}$' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'invalid_digest'));
  END IF;
  IF raction = 'enable' AND renvironment = 'production' AND evidence_digest IS NULL THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'production_evidence_incomplete'));
  END IF;
  IF raction = 'enable' AND renvironment = 'qualification' AND cluster_nonce IS NULL THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'qualification_binding_incomplete'));
  END IF;
  -- Qualification must not smuggle production evidence, and a production
  -- binding must not carry a qualification cluster nonce.
  IF renvironment = 'qualification' AND evidence_digest IS NOT NULL THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'qualification_binding_conflict'));
  END IF;
  IF renvironment = 'production' AND cluster_nonce IS NOT NULL THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'production_binding_conflict'));
  END IF;
  PERFORM pg_advisory_xact_lock(829051026, hashtext('host_import_policy'));
  SELECT coalesce(max(policy_version), 0) INTO current_max
    FROM pgagent_wasm.host_import_policy WHERE policy_id = rid;
  IF rversion <> current_max + 1 THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'policy_version_out_of_order'));
  END IF;
  IF (current_max = 0 AND supersedes IS NOT NULL)
     OR (current_max > 0 AND supersedes IS DISTINCT FROM current_max) THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'supersedes_mismatch'));
  END IF;
  INSERT INTO pgagent_wasm.host_import_policy (
    policy_id, policy_version, environment, host_contract_id,
    host_runtime_manifest_digest, resolver_manifest_digest, native_build_digest,
    callback_set_digest, reentry_evidence_digest, qualification_cluster_nonce,
    action, supersedes_policy_version, reason_digest, created_by
  ) VALUES (
    rid, rversion, renvironment, rcontract,
    runtime_digest, resolver_digest, native_digest,
    callback_digest, evidence_digest, cluster_nonce,
    raction, supersedes, reason, session_user::text
  );
  RETURN pgagent_wasm.closed_response(jsonb_build_object(
    'action', raction,
    'disposition', 'committed',
    'environment', renvironment,
    'policy_id', rid::text,
    'policy_version', rversion,
    'reason_code', 'host_import_policy_published'
  ));
EXCEPTION
  WHEN unique_violation THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'replay',
      'policy_id', coalesce(rid::text, ''),
      'policy_version', coalesce(rversion, 0),
      'reason_code', 'host_import_policy_replay'
    ));
  WHEN check_violation THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused',
      'policy_id', coalesce(rid::text, ''),
      'reason_code', 'policy_binding_rejected'
    ));
END;
$pub$;
ALTER FUNCTION pgagent_wasm.host_import_policy_publish(bytea) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.host_import_policy_publish(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm.host_import_policy_publish(bytea) TO v29_loader_admin;

CREATE FUNCTION pgagent_wasm.host_import_policy_revoke(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $prev$
<<fn>>
DECLARE
  doc jsonb;
  rid uuid;
  current record;
  reason text;
BEGIN
  doc := pgagent_wasm.host_envelope_document(envelope, ARRAY['policy_id', 'reason_digest', 'v']);
  IF doc IS NULL THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  IF coalesce(doc ->> 'v', '') <> '1' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'unsupported_version'));
  END IF;
  BEGIN
    rid := (doc ->> 'policy_id')::uuid;
  EXCEPTION
    WHEN others THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object(
        'disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END;
  reason := nullif(doc ->> 'reason_digest', '');
  PERFORM pg_advisory_xact_lock(829051026, hashtext('host_import_policy'));
  SELECT policy_version, environment, host_contract_id, host_runtime_manifest_digest,
         resolver_manifest_digest, native_build_digest, callback_set_digest, action
    INTO current
    FROM pgagent_wasm.host_import_policy
   WHERE policy_id = rid
   ORDER BY policy_version DESC
   LIMIT 1;
  IF NOT FOUND THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'policy_not_found'));
  END IF;
  IF current.action = 'revoke' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'policy_id', rid::text,
      'policy_version', current.policy_version,
      'reason_code', 'policy_already_revoked'));
  END IF;
  INSERT INTO pgagent_wasm.host_import_policy (
    policy_id, policy_version, environment, host_contract_id,
    host_runtime_manifest_digest, resolver_manifest_digest, native_build_digest,
    callback_set_digest, reentry_evidence_digest, qualification_cluster_nonce,
    action, supersedes_policy_version, reason_digest, created_by
  ) VALUES (
    rid, current.policy_version + 1, current.environment, current.host_contract_id,
    current.host_runtime_manifest_digest, current.resolver_manifest_digest,
    current.native_build_digest, current.callback_set_digest, NULL, NULL,
    'revoke', current.policy_version, reason, session_user::text
  );
  RETURN pgagent_wasm.closed_response(jsonb_build_object(
    'action', 'revoke',
    'disposition', 'committed',
    'environment', current.environment,
    'policy_id', rid::text,
    'policy_version', current.policy_version + 1,
    'reason_code', 'host_import_policy_revoked'
  ));
EXCEPTION
  WHEN unique_violation THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'replay',
      'policy_id', coalesce(rid::text, ''),
      'reason_code', 'host_import_policy_replay'
    ));
  WHEN check_violation THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused',
      'reason_code', 'policy_binding_rejected'
    ));
END;
$prev$;
ALTER FUNCTION pgagent_wasm.host_import_policy_revoke(bytea) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.host_import_policy_revoke(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm.host_import_policy_revoke(bytea) TO v29_loader_admin;

CREATE FUNCTION pgagent_wasm.host_callback_register(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $creg$
<<fn>>
DECLARE
  doc jsonb;
  rid uuid;
  rversion integer;
  target text;
  approval text;
  rop text;
  rresource text;
  scope text;
  expires timestamptz;
  claimed text;
  computed text;
  supersedes integer;
  current_max integer;
BEGIN
  doc := pgagent_wasm.host_envelope_document(envelope, ARRAY[
    'artifact_approval_id', 'expires_at', 'op', 'principal_scope',
    'registration_digest', 'registration_id', 'registration_version', 'resource',
    'supersedes_registration_version', 'target_kind', 'v'
  ]);
  IF doc IS NULL THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  IF coalesce(doc ->> 'v', '') <> '1' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'unsupported_version'));
  END IF;
  BEGIN
    rid := (doc ->> 'registration_id')::uuid;
    rversion := (doc ->> 'registration_version')::integer;
    expires := (doc ->> 'expires_at')::timestamptz;
    supersedes := NULLIF(doc ->> 'supersedes_registration_version', '')::integer;
  EXCEPTION
    WHEN others THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object(
        'disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END;
  target := doc ->> 'target_kind';
  IF target NOT IN ('invoke', 'query') THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'target_kind_mismatch'));
  END IF;
  approval := doc ->> 'artifact_approval_id';
  rop := doc ->> 'op';
  rresource := doc ->> 'resource';
  scope := doc ->> 'principal_scope';
  claimed := doc ->> 'registration_digest';
  computed := pgagent_wasm.host_callback_binding_digest(
    rid, rversion, target, approval, rop, rresource, scope, expires);
  IF claimed IS DISTINCT FROM computed THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'digest_mismatch'));
  END IF;
  PERFORM pg_advisory_xact_lock(829051026, hashtext('host_callback_registration'));
  SELECT coalesce(max(registration_version), 0) INTO current_max
    FROM pgagent_wasm.host_callback_registrations WHERE registration_id = rid;
  IF rversion <> current_max + 1 THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'registration_version_out_of_order'));
  END IF;
  IF (current_max = 0 AND supersedes IS NOT NULL)
     OR (current_max > 0 AND supersedes IS DISTINCT FROM current_max) THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'supersedes_mismatch'));
  END IF;
  INSERT INTO pgagent_wasm.host_callback_registrations (
    registration_id, registration_version, target_kind, artifact_approval_id,
    op, resource, principal_scope, status, expires_at, registration_digest,
    supersedes_registration_version, created_by
  ) VALUES (
    rid, rversion, target, approval,
    rop, rresource, scope, 'registered', expires, computed,
    supersedes, session_user::text
  );
  RETURN pgagent_wasm.closed_response(jsonb_build_object(
    'disposition', 'committed',
    'reason_code', 'host_callback_registered',
    'registration_digest', computed,
    'registration_id', rid::text,
    'registration_version', rversion
  ));
EXCEPTION
  WHEN unique_violation THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'replay',
      'reason_code', 'host_callback_registration_replay',
      'registration_id', coalesce(rid::text, '')
    ));
  WHEN check_violation THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused',
      'reason_code', 'callback_registration_rejected'
    ));
END;
$creg$;
ALTER FUNCTION pgagent_wasm.host_callback_register(bytea) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.host_callback_register(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm.host_callback_register(bytea) TO v29_loader_admin;

CREATE FUNCTION pgagent_wasm.host_callback_revoke(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $crev$
<<fn>>
DECLARE
  doc jsonb;
  rid uuid;
  current record;
BEGIN
  doc := pgagent_wasm.host_envelope_document(envelope, ARRAY['registration_id', 'v']);
  IF doc IS NULL THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  IF coalesce(doc ->> 'v', '') <> '1' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'unsupported_version'));
  END IF;
  BEGIN
    rid := (doc ->> 'registration_id')::uuid;
  EXCEPTION
    WHEN others THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object(
        'disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END;
  PERFORM pg_advisory_xact_lock(829051026, hashtext('host_callback_registration'));
  SELECT registration_version, target_kind, artifact_approval_id, op, resource,
         principal_scope, expires_at, status
    INTO current
    FROM pgagent_wasm.host_callback_registrations
   WHERE registration_id = rid
   ORDER BY registration_version DESC
   LIMIT 1;
  IF NOT FOUND THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'registration_not_found'));
  END IF;
  IF current.status = 'revoked' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused',
      'reason_code', 'registration_already_revoked',
      'registration_id', rid::text,
      'registration_version', current.registration_version));
  END IF;
  INSERT INTO pgagent_wasm.host_callback_registrations (
    registration_id, registration_version, target_kind, artifact_approval_id,
    op, resource, principal_scope, status, expires_at, registration_digest,
    supersedes_registration_version, created_by
  ) VALUES (
    rid, current.registration_version + 1, current.target_kind, current.artifact_approval_id,
    current.op, current.resource, current.principal_scope, 'revoked', current.expires_at,
    pgagent_wasm.host_callback_binding_digest(
      rid, current.registration_version + 1, current.target_kind,
      current.artifact_approval_id, current.op, current.resource,
      current.principal_scope, current.expires_at),
    current.registration_version, session_user::text
  );
  RETURN pgagent_wasm.closed_response(jsonb_build_object(
    'disposition', 'committed',
    'reason_code', 'host_callback_revoked',
    'registration_id', rid::text,
    'registration_version', current.registration_version + 1
  ));
EXCEPTION
  WHEN unique_violation THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'replay',
      'reason_code', 'host_callback_registration_replay',
      'registration_id', coalesce(rid::text, '')
    ));
  WHEN check_violation THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused',
      'reason_code', 'callback_registration_rejected'
    ));
END;
$crev$;
ALTER FUNCTION pgagent_wasm.host_callback_revoke(bytea) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.host_callback_revoke(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm.host_callback_revoke(bytea) TO v29_loader_admin;

CREATE FUNCTION pgagent_wasm.host_query_register(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $qreg$
<<fn>>
DECLARE
  doc jsonb;
  rid uuid;
  rversion integer;
  statement text;
  claimed text;
  computed text;
  param_digest text;
  result_digest text;
  rrole text;
  max_rows integer;
  max_bytes bigint;
  timeout integer;
  supersedes integer;
  current_max integer;
BEGIN
  doc := pgagent_wasm.host_envelope_document(envelope, ARRAY[
    'max_bytes', 'max_rows', 'param_schema_digest', 'query_id', 'query_version',
    'result_schema_digest', 'role_name', 'sql_digest', 'sql_text',
    'supersedes_query_version', 'timeout_ms', 'v'
  ]);
  IF doc IS NULL THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  IF coalesce(doc ->> 'v', '') <> '1' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'unsupported_version'));
  END IF;
  BEGIN
    rid := (doc ->> 'query_id')::uuid;
    rversion := (doc ->> 'query_version')::integer;
    max_rows := (doc ->> 'max_rows')::integer;
    max_bytes := (doc ->> 'max_bytes')::bigint;
    timeout := (doc ->> 'timeout_ms')::integer;
    supersedes := NULLIF(doc ->> 'supersedes_query_version', '')::integer;
  EXCEPTION
    WHEN others THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object(
        'disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END;
  statement := doc ->> 'sql_text';
  claimed := doc ->> 'sql_digest';
  param_digest := doc ->> 'param_schema_digest';
  result_digest := doc ->> 'result_schema_digest';
  rrole := doc ->> 'role_name';
  IF statement IS NULL OR btrim(statement) = '' OR rrole IS NULL OR rrole !~ '^v29_[a-z_]+$' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  IF param_digest IS NULL OR result_digest IS NULL
     OR param_digest !~ '^[0-9a-f]{64}$' OR result_digest !~ '^[0-9a-f]{64}$' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'invalid_digest'));
  END IF;
  -- Closed precheck mirroring query_registrations_caps so an out-of-range cap
  -- returns a typed reason instead of a raw constraint violation.
  IF max_rows IS NULL OR max_bytes IS NULL OR timeout IS NULL
     OR max_rows <= 0 OR max_rows > 100000
     OR max_bytes <= 0 OR max_bytes > 16777216
     OR timeout <= 0 OR timeout > 60000 THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'query_caps_out_of_range'));
  END IF;
  -- The registration stores the reference text only; the digest is recomputed
  -- here and again before any execution, so a rewritten body never executes.
  computed := pgagent_wasm.host_digest_text(statement);
  IF claimed IS DISTINCT FROM computed THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'digest_mismatch'));
  END IF;
  PERFORM pg_advisory_xact_lock(829051026, hashtext('host_query_registration'));
  SELECT coalesce(max(query_version), 0) INTO current_max
    FROM pgagent_wasm.query_registrations WHERE query_id = rid;
  IF rversion <> current_max + 1 THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'registration_version_out_of_order'));
  END IF;
  IF (current_max = 0 AND supersedes IS NOT NULL)
     OR (current_max > 0 AND supersedes IS DISTINCT FROM current_max) THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'supersedes_mismatch'));
  END IF;
  INSERT INTO pgagent_wasm.query_registrations (
    query_id, query_version, sql_text, sql_digest, param_schema_digest,
    result_schema_digest, role_name, max_rows, max_bytes, timeout_ms,
    status, supersedes_query_version, created_by
  ) VALUES (
    rid, rversion, statement, computed, param_digest,
    result_digest, rrole, max_rows, max_bytes, timeout,
    'registered', supersedes, session_user::text
  );
  RETURN pgagent_wasm.closed_response(jsonb_build_object(
    'disposition', 'committed',
    'query_id', rid::text,
    'query_version', rversion,
    'reason_code', 'host_query_registered',
    'sql_digest', computed
  ));
EXCEPTION
  WHEN unique_violation THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'replay',
      'query_id', coalesce(rid::text, ''),
      'reason_code', 'host_query_registration_replay'
    ));
  WHEN check_violation THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused',
      'reason_code', 'query_registration_rejected'
    ));
END;
$qreg$;
ALTER FUNCTION pgagent_wasm.host_query_register(bytea) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.host_query_register(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm.host_query_register(bytea) TO v29_loader_admin;

CREATE FUNCTION pgagent_wasm.host_query_revoke(envelope bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $qrev$
<<fn>>
DECLARE
  doc jsonb;
  rid uuid;
  current record;
BEGIN
  doc := pgagent_wasm.host_envelope_document(envelope, ARRAY['query_id', 'v']);
  IF doc IS NULL THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END IF;
  IF coalesce(doc ->> 'v', '') <> '1' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'unsupported_version'));
  END IF;
  BEGIN
    rid := (doc ->> 'query_id')::uuid;
  EXCEPTION
    WHEN others THEN
      RETURN pgagent_wasm.closed_response(jsonb_build_object(
        'disposition', 'refused', 'reason_code', 'malformed_envelope'));
  END;
  PERFORM pg_advisory_xact_lock(829051026, hashtext('host_query_registration'));
  SELECT query_version, sql_text, sql_digest, param_schema_digest, result_schema_digest,
         role_name, max_rows, max_bytes, timeout_ms, status
    INTO current
    FROM pgagent_wasm.query_registrations
   WHERE query_id = rid
   ORDER BY query_version DESC
   LIMIT 1;
  IF NOT FOUND THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused', 'reason_code', 'registration_not_found'));
  END IF;
  IF current.status = 'revoked' THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused',
      'query_id', rid::text,
      'query_version', current.query_version,
      'reason_code', 'registration_already_revoked'));
  END IF;
  INSERT INTO pgagent_wasm.query_registrations (
    query_id, query_version, sql_text, sql_digest, param_schema_digest,
    result_schema_digest, role_name, max_rows, max_bytes, timeout_ms,
    status, supersedes_query_version, created_by
  ) VALUES (
    rid, current.query_version + 1, current.sql_text, pgagent_wasm.host_digest_text(current.sql_text),
    current.param_schema_digest, current.result_schema_digest, current.role_name,
    current.max_rows, current.max_bytes, current.timeout_ms,
    'revoked', current.query_version, session_user::text
  );
  RETURN pgagent_wasm.closed_response(jsonb_build_object(
    'disposition', 'committed',
    'query_id', rid::text,
    'query_version', current.query_version + 1,
    'reason_code', 'host_query_revoked'
  ));
EXCEPTION
  WHEN unique_violation THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'replay',
      'query_id', coalesce(rid::text, ''),
      'reason_code', 'host_query_registration_replay'
    ));
  WHEN check_violation THEN
    RETURN pgagent_wasm.closed_response(jsonb_build_object(
      'disposition', 'refused',
      'reason_code', 'query_registration_rejected'
    ));
END;
$qrev$;
ALTER FUNCTION pgagent_wasm.host_query_revoke(bytea) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.host_query_revoke(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_wasm.host_query_revoke(bytea) TO v29_loader_admin;
-- v29-migration-step-end: 0026_wasm_host_import
