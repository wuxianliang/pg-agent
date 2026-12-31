-- v29-migration-step: 0031_cordis_native_service_v1
--
-- G10 N1: the Cordis install/pin/RuntimeBinding surface for the host-owned
-- native `native_service` artifact lane.  Additive only:
--
--   * no frozen step (7 / 12 / 23 / 24 / 29 …) is edited; `schema_v2.sql`,
--     `schema_v2_adaptations.sql` and `schema_v9_install_artifact.sql` keep
--     their exact bytes;
--   * no second owner, scheduler, server, receipt authority or process table;
--   * `command_install` / `v29_cordis.advance` stay the only writers of the
--     install projection and of the settlement receipt for their own paths;
--   * this step adds one widened CHECK (a strict superset), six tables, one
--     settle guard trigger and a set of SECURITY DEFINER narrow entries.
--
-- Wire form: canonical JSON bytes in, canonical JSON bytes out, exactly like
-- `v29_cordis.advance`.  A refusal is always `v29_cordis.error_v1(code,
-- {"reason": <token>})` so no new error vocabulary leaks into the frozen
-- command port.
--
-- Evidence/authority split: the `native_service_descriptors` row is the typed
-- declaration, `native_service_approvals` is the host-owned admission ticket,
-- `native_runtime_bindings` is the availability fact, and a successful settle
-- still writes its one receipt through `v29_cordis.advance`.

-- ---------------------------------------------------------------------------
-- 1. artifact_kind closed set: strict superset, existing two kinds unchanged.
-- ---------------------------------------------------------------------------
ALTER TABLE v29_cordis.installs DROP CONSTRAINT installs_artifact_kind_closed;
ALTER TABLE v29_cordis.installs ADD CONSTRAINT installs_artifact_kind_closed
  CHECK (artifact_kind IN ('wasm_component', 'process_invoke', 'native_service'));

-- ---------------------------------------------------------------------------
-- 2. Tables
-- ---------------------------------------------------------------------------

-- Host-owned artifact approval: the only admission ticket this lane accepts.
-- `trust_class` is a closed set with one member; a third-party artifact cannot
-- be described here at all.
CREATE TABLE v29_cordis.native_service_approvals (
  approval_id uuid NOT NULL,
  artifact_digest text NOT NULL,
  artifact_size_bytes bigint NOT NULL,
  platform text NOT NULL,
  signer text NOT NULL,
  trust_class text NOT NULL,
  protocol text NOT NULL,
  protocol_digest text NOT NULL,
  implemented_catalog_digest text NOT NULL,
  source_catalog_digest text NOT NULL,
  state text NOT NULL DEFAULT 'active',
  approved_by text NOT NULL,
  approved_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT native_service_approvals_pkey PRIMARY KEY (approval_id),
  CONSTRAINT native_service_approvals_digest_sha256_hex CHECK (artifact_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT native_service_approvals_size_positive CHECK (artifact_size_bytes > 0),
  CONSTRAINT native_service_approvals_platform_closed CHECK (platform IN ('macos-arm64')),
  CONSTRAINT native_service_approvals_trust_closed CHECK (trust_class IN ('host_owned')),
  CONSTRAINT native_service_approvals_protocol_closed CHECK (protocol = 'repoprompt-tool-framed-json@1'),
  CONSTRAINT native_service_approvals_protocol_digest_sha256_hex CHECK (protocol_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT native_service_approvals_implemented_sha256_hex CHECK (implemented_catalog_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT native_service_approvals_source_sha256_hex CHECK (source_catalog_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT native_service_approvals_state_closed CHECK (state IN ('active', 'revoked')),
  CONSTRAINT native_service_approvals_signer_nonempty CHECK (signer ~ '[^[:space:]]')
);

ALTER TABLE v29_cordis.native_service_approvals OWNER TO v29_cordis_executor;
REVOKE ALL ON TABLE v29_cordis.native_service_approvals FROM PUBLIC;
COMMENT ON TABLE v29_cordis.native_service_approvals IS
  'G10 N1 host-owned artifact approvals. Insert-only; only native_service_approve_v1 writes here.';

-- Default-closed lane switch. A single row, created disabled.
CREATE TABLE v29_cordis.native_service_qualification (
  singleton boolean NOT NULL DEFAULT true,
  enabled boolean NOT NULL DEFAULT false,
  updated_at timestamptz NOT NULL DEFAULT now(),
  updated_by text,
  CONSTRAINT native_service_qualification_pkey PRIMARY KEY (singleton),
  CONSTRAINT native_service_qualification_singleton CHECK (singleton)
);

ALTER TABLE v29_cordis.native_service_qualification OWNER TO v29_cordis_executor;
REVOKE ALL ON TABLE v29_cordis.native_service_qualification FROM PUBLIC;
INSERT INTO v29_cordis.native_service_qualification (singleton, enabled, updated_by)
VALUES (true, false, 'migration_default_closed');
COMMENT ON TABLE v29_cordis.native_service_qualification IS
  'G10 N1 qualification policy. Default closed: the native_service lane is disabled until a loader-admin flips it explicitly.';

-- The typed body of one native install. One row per install, insert-only.
CREATE TABLE v29_cordis.native_service_descriptors (
  install_id uuid NOT NULL,
  approval_id uuid NOT NULL,
  descriptor jsonb NOT NULL,
  descriptor_digest text NOT NULL,
  manifest_digest text NOT NULL,
  contracts_digest text NOT NULL,
  artifact_digest text NOT NULL,
  artifact_size_bytes bigint NOT NULL,
  platform text NOT NULL,
  signer text NOT NULL,
  trust_class text NOT NULL,
  protocol text NOT NULL,
  protocol_digest text NOT NULL,
  source_catalog_digest text NOT NULL,
  implemented_catalog_digest text NOT NULL,
  effective_catalog_digest text NOT NULL,
  root_binding text NOT NULL,
  tools jsonb NOT NULL,
  resource_policy jsonb NOT NULL,
  installed_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT native_service_descriptors_pkey PRIMARY KEY (install_id),
  CONSTRAINT native_service_descriptors_install_fk FOREIGN KEY (install_id)
    REFERENCES v29_cordis.installs (install_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT native_service_descriptors_approval_fk FOREIGN KEY (approval_id)
    REFERENCES v29_cordis.native_service_approvals (approval_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT native_service_descriptors_descriptor_object CHECK (jsonb_typeof(descriptor) = 'object'),
  CONSTRAINT native_service_descriptors_tools_array CHECK (jsonb_typeof(tools) = 'array' AND jsonb_array_length(tools) = 2),
  CONSTRAINT native_service_descriptors_policy_object CHECK (jsonb_typeof(resource_policy) = 'object'),
  CONSTRAINT native_service_descriptors_digest_sha256_hex CHECK (descriptor_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT native_service_descriptors_manifest_sha256_hex CHECK (manifest_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT native_service_descriptors_contracts_sha256_hex CHECK (contracts_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT native_service_descriptors_artifact_sha256_hex CHECK (artifact_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT native_service_descriptors_platform_closed CHECK (platform IN ('macos-arm64')),
  CONSTRAINT native_service_descriptors_trust_closed CHECK (trust_class IN ('host_owned')),
  CONSTRAINT native_service_descriptors_protocol_closed CHECK (protocol = 'repoprompt-tool-framed-json@1'),
  CONSTRAINT native_service_descriptors_protocol_sha256_hex CHECK (protocol_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT native_service_descriptors_source_sha256_hex CHECK (source_catalog_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT native_service_descriptors_implemented_sha256_hex CHECK (implemented_catalog_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT native_service_descriptors_effective_sha256_hex CHECK (effective_catalog_digest ~ '^[0-9a-f]{64}$')
);

ALTER TABLE v29_cordis.native_service_descriptors OWNER TO v29_cordis_executor;
REVOKE ALL ON TABLE v29_cordis.native_service_descriptors FROM PUBLIC;
COMMENT ON TABLE v29_cordis.native_service_descriptors IS
  'G10 N1 typed native_service descriptor: artifact identity, protocol, three catalogues, root binding, resource policy and the two tool contributions.';

-- RuntimeBindingV1: the controlled Cordis activation extension. The process
-- handle / PID is deliberately absent: it belongs to the executor and is never
-- accepted as identity from a child, a model, a browser or a descriptor.
CREATE TABLE v29_cordis.native_runtime_bindings (
  binding_id uuid NOT NULL,
  activation_id uuid NOT NULL,
  run_id uuid NOT NULL,
  pin_id uuid NOT NULL,
  install_id uuid NOT NULL,
  pinned_descriptor_digest text NOT NULL,
  artifact_digest text NOT NULL,
  implemented_catalog_digest text NOT NULL,
  effective_catalog_digest text NOT NULL,
  owner_epoch bigint NOT NULL,
  generation_id bigint NOT NULL,
  state text NOT NULL,
  cleanup_status text NOT NULL,
  revoke_reason text,
  started_at timestamptz NOT NULL DEFAULT now(),
  ready_at timestamptz,
  revoked_at timestamptz,
  released_at timestamptz,
  CONSTRAINT native_runtime_bindings_pkey PRIMARY KEY (binding_id),
  CONSTRAINT native_runtime_bindings_run_pin_unique UNIQUE (run_id, pin_id),
  CONSTRAINT native_runtime_bindings_activation_generation_unique UNIQUE (activation_id, generation_id),
  CONSTRAINT native_runtime_bindings_install_fk FOREIGN KEY (install_id)
    REFERENCES v29_cordis.installs (install_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT native_runtime_bindings_run_fk FOREIGN KEY (run_id)
    REFERENCES v29_cordis.runs (run_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT native_runtime_bindings_pin_fk FOREIGN KEY (pin_id)
    REFERENCES v29_cordis.pins (pin_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT native_runtime_bindings_activation_fk FOREIGN KEY (activation_id)
    REFERENCES v29_cordis.episodes (episode_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT native_runtime_bindings_state_closed CHECK (state IN ('starting', 'ready', 'revoked', 'released')),
  CONSTRAINT native_runtime_bindings_cleanup_closed CHECK (cleanup_status IN ('none', 'pending', 'unknown', 'confirmed')),
  CONSTRAINT native_runtime_bindings_generation_positive CHECK (generation_id >= 1),
  CONSTRAINT native_runtime_bindings_owner_epoch_nonnegative CHECK (owner_epoch >= 0),
  CONSTRAINT native_runtime_bindings_pinned_sha256_hex CHECK (pinned_descriptor_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT native_runtime_bindings_artifact_sha256_hex CHECK (artifact_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT native_runtime_bindings_implemented_sha256_hex CHECK (implemented_catalog_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT native_runtime_bindings_effective_sha256_hex CHECK (effective_catalog_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT native_runtime_bindings_live_cleanup CHECK (state NOT IN ('starting', 'ready') OR cleanup_status = 'none'),
  CONSTRAINT native_runtime_bindings_revoked_cleanup CHECK (state <> 'revoked' OR cleanup_status IN ('pending', 'unknown')),
  CONSTRAINT native_runtime_bindings_release_cleanup CHECK ((state = 'released') = (cleanup_status = 'confirmed')),
  CONSTRAINT native_runtime_bindings_release_time CHECK ((state = 'released') = (released_at IS NOT NULL)),
  CONSTRAINT native_runtime_bindings_ready_time CHECK (ready_at IS NULL OR state <> 'starting')
);

ALTER TABLE v29_cordis.native_runtime_bindings OWNER TO v29_cordis_executor;
REVOKE ALL ON TABLE v29_cordis.native_runtime_bindings FROM PUBLIC;
COMMENT ON TABLE v29_cordis.native_runtime_bindings IS
  'G10 N1 RuntimeBindingV1: activation_id/run_id/pin_id/pinned descriptor digest/artifact+catalog digests/owner_epoch/generation/state/cleanup. No PID and no process handle is stored as identity.';

-- The dispatch association: which exact effect a binding serves.
CREATE TABLE v29_cordis.native_effect_bindings (
  effect_id uuid NOT NULL,
  binding_id uuid NOT NULL,
  attempt bigint NOT NULL,
  fence bigint NOT NULL,
  claim_owner text NOT NULL,
  outcome_digest text,
  settled_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT native_effect_bindings_pkey PRIMARY KEY (effect_id),
  CONSTRAINT native_effect_bindings_effect_fk FOREIGN KEY (effect_id)
    REFERENCES v29_cordis.effects (effect_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT native_effect_bindings_binding_fk FOREIGN KEY (binding_id)
    REFERENCES v29_cordis.native_runtime_bindings (binding_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT native_effect_bindings_attempt_nonnegative CHECK (attempt >= 0),
  CONSTRAINT native_effect_bindings_fence_valid CHECK (fence >= 0 AND fence <= attempt),
  CONSTRAINT native_effect_bindings_outcome_sha256_hex CHECK (outcome_digest IS NULL OR outcome_digest ~ '^[0-9a-f]{64}$')
);

ALTER TABLE v29_cordis.native_effect_bindings OWNER TO v29_cordis_executor;
REVOKE ALL ON TABLE v29_cordis.native_effect_bindings FROM PUBLIC;
COMMENT ON TABLE v29_cordis.native_effect_bindings IS
  'G10 N1 dispatch association for one tool_call effect. Insert-only; outcome_digest is written once by native_effect_settle.';

-- The one-transaction settle permit. The effects guard accepts a terminal
-- transition of a native-bound effect only while a row exists here with the
-- exact outcome digest. The permitting entry deletes it before returning, so
-- the permit can never outlive its transaction or be replayed.
CREATE TABLE v29_cordis.native_settle_permits (
  effect_id uuid NOT NULL,
  binding_id uuid NOT NULL,
  generation_id bigint NOT NULL,
  owner_epoch bigint NOT NULL,
  attempt bigint NOT NULL,
  fence bigint NOT NULL,
  outcome_digest text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT native_settle_permits_pkey PRIMARY KEY (effect_id),
  CONSTRAINT native_settle_permits_outcome_sha256_hex CHECK (outcome_digest ~ '^[0-9a-f]{64}$')
);

ALTER TABLE v29_cordis.native_settle_permits OWNER TO v29_cordis_executor;
REVOKE ALL ON TABLE v29_cordis.native_settle_permits FROM PUBLIC;
COMMENT ON TABLE v29_cordis.native_settle_permits IS
  'G10 N1 same-transaction settle permit. Rows only exist inside native_effect_settle; the effects guard refuses a native-bound terminal transition without one.';

-- ---------------------------------------------------------------------------
-- 3. Pure helpers
-- ---------------------------------------------------------------------------

CREATE FUNCTION v29_cordis.native_digest(p_value jsonb) RETURNS text
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT encode(sha256(convert_to(v29_cordis.canonical_json(p_value),'UTF8')),'hex')
$$;

-- The effective catalogue V29 recomputes independently. Python's
-- `v29.native.contracts.effective_catalog_from_tools` is the mirror.
CREATE FUNCTION v29_cordis.native_effective_catalog(p_tools jsonb) RETURNS jsonb
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT jsonb_build_object(
  'catalog_version','1',
  'protocol','repoprompt-tool-framed-json@1',
  'tools',coalesce((
   SELECT jsonb_agg(jsonb_build_object(
     'capability',t.value->>'capability',
     'name',t.value->>'name',
     'schema_digest',t.value->>'schema_digest',
     'side_effect',t.value->>'side_effect',
     'slot',t.value->>'slot') ORDER BY convert_to(t.value->>'name','UTF8'))
    FROM jsonb_array_elements(CASE WHEN jsonb_typeof(p_tools)='array' THEN p_tools ELSE '[]'::jsonb END) t(value)),
   '[]'::jsonb))
$$;

CREATE FUNCTION v29_cordis.native_effective_catalog_digest(p_tools jsonb) RETURNS text
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT v29_cordis.native_digest(v29_cordis.native_effective_catalog(p_tools))
$$;

-- Closed-shape descriptor validation. Mirrors `NativeServiceDescriptorV1`.
CREATE FUNCTION v29_cordis.native_descriptor_valid(p_descriptor jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE t jsonb; names text[]; slots text[]; i int; v_name text; v_slot text;
BEGIN
 IF jsonb_typeof(p_descriptor)<>'object'
  OR NOT coalesce(v29_cordis.exact_keys(p_descriptor,ARRAY['artifact','catalogs','identity',
   'protocol','resource_policy','root_binding','tools']),false) THEN RETURN false; END IF;
 IF NOT coalesce(v29_cordis.exact_keys(p_descriptor->'artifact',ARRAY['digest','kind','platform',
   'signer','size_bytes','trust_class']),false)
  OR NOT v29_cordis.json_hex64(p_descriptor->'artifact'->'digest')
  OR p_descriptor->'artifact'->>'kind' IS DISTINCT FROM 'native_service'
  OR p_descriptor->'artifact'->>'platform' IS DISTINCT FROM 'macos-arm64'
  OR p_descriptor->'artifact'->>'trust_class' IS DISTINCT FROM 'host_owned'
  OR NOT v29_cordis.json_text(p_descriptor->'artifact'->'signer')
  OR NOT v29_cordis.json_int(p_descriptor->'artifact'->'size_bytes',1,9223372036854775807) THEN
  RETURN false; END IF;
 IF NOT coalesce(v29_cordis.exact_keys(p_descriptor->'protocol',ARRAY['digest','id','version']),false)
  OR p_descriptor->'protocol'->>'id' IS DISTINCT FROM 'repoprompt-tool-framed-json@1'
  OR p_descriptor->'protocol'->'version' IS DISTINCT FROM '1'::jsonb
  OR NOT v29_cordis.json_hex64(p_descriptor->'protocol'->'digest') THEN RETURN false; END IF;
 IF NOT coalesce(v29_cordis.exact_keys(p_descriptor->'catalogs',ARRAY['effective','implemented','source']),false)
  OR NOT v29_cordis.json_hex64(p_descriptor->'catalogs'->'source')
  OR NOT v29_cordis.json_hex64(p_descriptor->'catalogs'->'implemented')
  OR NOT v29_cordis.json_hex64(p_descriptor->'catalogs'->'effective') THEN RETURN false; END IF;
 IF NOT coalesce(v29_cordis.exact_keys(p_descriptor->'identity',ARRAY['name','version']),false)
  OR NOT v29_cordis.json_text(p_descriptor->'identity'->'name')
  OR NOT v29_cordis.json_text(p_descriptor->'identity'->'version') THEN RETURN false; END IF;
 IF NOT v29_cordis.json_text(p_descriptor->'root_binding') THEN RETURN false; END IF;
 IF NOT coalesce(v29_cordis.exact_keys(p_descriptor->'resource_policy',
   ARRAY['deadline_ms','max_in_flight','max_output_bytes','max_request_bytes']),false)
  OR NOT v29_cordis.json_int(p_descriptor->'resource_policy'->'deadline_ms',1,30000)
  OR NOT v29_cordis.json_int(p_descriptor->'resource_policy'->'max_in_flight',1,1)
  OR NOT v29_cordis.json_int(p_descriptor->'resource_policy'->'max_output_bytes',1,262144)
  OR NOT v29_cordis.json_int(p_descriptor->'resource_policy'->'max_request_bytes',1,65536) THEN
  RETURN false; END IF;
 IF jsonb_typeof(p_descriptor->'tools')<>'array' OR jsonb_array_length(p_descriptor->'tools')<>2 THEN
  RETURN false; END IF;
 names:=ARRAY[]::text[]; slots:=ARRAY[]::text[];
 FOR i IN 0..1 LOOP
  t:=p_descriptor->'tools'->i;
  IF NOT coalesce(v29_cordis.exact_keys(t,ARRAY['capability','name','schema_digest',
    'side_effect','slot']),false)
   OR t->>'capability' IS DISTINCT FROM 'tool_call'
   OR t->>'side_effect' IS DISTINCT FROM 'none'
   OR NOT v29_cordis.json_hex64(t->'schema_digest')
   OR NOT v29_cordis.json_text(t->'name')
   OR NOT v29_cordis.json_text(t->'slot') THEN RETURN false; END IF;
  v_name:=t->>'name'; v_slot:=t->>'slot';
  IF NOT ((v_name='read_file' AND v_slot='slot:tools:repo_read_file')
       OR (v_name='get_code_structure' AND v_slot='slot:tools:repo_get_code_structure')) THEN
   RETURN false; END IF;
  IF v_name=ANY(names) THEN RETURN false; END IF;
  names:=array_append(names,v_name); slots:=array_append(slots,v_slot);
 END LOOP;
 IF NOT (names @> ARRAY['read_file','get_code_structure']) THEN RETURN false; END IF;
 -- The declared effective digest must be the one V29 recomputes.
 IF (p_descriptor->'catalogs'->>'effective')
  IS DISTINCT FROM v29_cordis.native_effective_catalog_digest(p_descriptor->'tools') THEN
  RETURN false; END IF;
 RETURN true;
END $$;

-- Cordis install manifest derived from the descriptor (single source: the
-- descriptor). Two service contributions, one per tool slot.
CREATE FUNCTION v29_cordis.native_descriptor_manifest(p_descriptor jsonb) RETURNS jsonb
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT jsonb_build_object(
  'check','{}'::jsonb,
  'priority',0,
  'provides',coalesce((
   SELECT jsonb_agg(jsonb_build_object(
     'contract_version','native-service-v1',
     'descriptor',jsonb_build_object(
       'capability','tool_call',
       'native_service',true,
       'schema_digest',t.value->>'schema_digest',
       'tool',t.value->>'name'),
     'key',t.value->>'slot') ORDER BY convert_to(t.value->>'slot','UTF8'))
    FROM jsonb_array_elements(p_descriptor->'tools') t(value)),'[]'::jsonb),
  'requires','[]'::jsonb)
$$;

CREATE FUNCTION v29_cordis.native_descriptor_contracts(p_descriptor jsonb) RETURNS jsonb
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT jsonb_build_object('tool_call',jsonb_build_object(
  'contract_version','native-service-v1',
  'handler_digest',v29_cordis.native_digest(p_descriptor),
  'replay',jsonb_build_object('concurrent',true,'repeat',true)))
$$;

CREATE FUNCTION v29_cordis.native_qualification_enabled() RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce((SELECT q.enabled FROM v29_cordis.native_service_qualification q
  WHERE q.singleton), false)
$$;

CREATE FUNCTION v29_cordis.native_require_group(p_group text) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 -- Exactly one group membership, and it must be the expected v29 group. Mirrors
 -- the frozen `role_allowed` single-membership rule so a dual-member login cannot
 -- reach the loader-only or runtime-only narrow entries.
 SELECT coalesce((
  SELECT count(*)=1 FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.member
   WHERE r.rolname=session_user::text)
  AND pg_has_role(session_user,p_group,'USAGE'), false)
$$;

-- The contribution descriptor digest for one tool, from the frozen descriptor.
CREATE FUNCTION v29_cordis.native_contribution_digest(p_descriptor jsonb,p_key text) RETURNS text
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce((
  SELECT v29_cordis.native_digest(p.value->'descriptor')
   FROM jsonb_array_elements(v29_cordis.native_descriptor_manifest(p_descriptor)->'provides') p(value)
  WHERE p.value->>'key'=p_key), '')
$$;

-- ---------------------------------------------------------------------------
-- 4. Narrow writers
-- ---------------------------------------------------------------------------

CREATE FUNCTION v29_cordis.native_service_approve_v1(request bytea) RETURNS bytea
LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE doc jsonb; v_approval uuid;
BEGIN
 IF request IS NULL OR octet_length(request)=0 OR octet_length(request)>8192 THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','request_size'))); END IF;
 BEGIN doc:=convert_from(request,'UTF8')::jsonb;
 EXCEPTION WHEN others THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','json'))); END;
 IF convert_to(v29_cordis.canonical_json(doc),'UTF8')<>request THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',
   jsonb_build_object('reason','non_canonical'))); END IF;
 IF jsonb_typeof(doc)<>'object'
  OR NOT coalesce(v29_cordis.exact_keys(doc,ARRAY['v','approval_id','artifact_digest',
   'artifact_size_bytes','platform','signer','trust_class','protocol','protocol_digest',
   'implemented_catalog_digest','source_catalog_digest','state']),false)
  OR doc->'v' IS DISTINCT FROM '1'::jsonb
  OR NOT v29_cordis.json_uuid(doc->'approval_id')
  OR NOT v29_cordis.json_hex64(doc->'artifact_digest')
  OR NOT v29_cordis.json_int(doc->'artifact_size_bytes',1,9223372036854775807)
  OR NOT v29_cordis.json_text(doc->'platform')
  OR NOT v29_cordis.json_text(doc->'signer')
  OR NOT v29_cordis.json_text(doc->'trust_class')
  OR NOT v29_cordis.json_text(doc->'protocol')
  OR NOT v29_cordis.json_hex64(doc->'protocol_digest')
  OR NOT v29_cordis.json_hex64(doc->'implemented_catalog_digest')
  OR NOT v29_cordis.json_hex64(doc->'source_catalog_digest')
  OR NOT v29_cordis.json_text(doc->'state') THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','approval_payload')));
 END IF;
 PERFORM pg_advisory_xact_lock(24,1);
 IF NOT coalesce(v29_cordis.native_require_group('v29_loader_admin'),false) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('unauthorized',
   jsonb_build_object('reason','role')));
 END IF;
 IF doc->>'platform'<>'macos-arm64' THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','platform')));
 END IF;
 IF doc->>'trust_class'<>'host_owned' THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('unauthorized',jsonb_build_object('reason','trust_class')));
 END IF;
 IF doc->>'protocol'<>'repoprompt-tool-framed-json@1' THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','protocol')));
 END IF;
 IF doc->>'state' NOT IN ('active','revoked') THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','state')));
 END IF;
 v_approval:=(doc->>'approval_id')::uuid;
 IF EXISTS(SELECT 1 FROM v29_cordis.native_service_approvals a WHERE a.approval_id=v_approval) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('request_conflict',
   jsonb_build_object('reason','approval_exists')));
 END IF;
 INSERT INTO v29_cordis.native_service_approvals(approval_id,artifact_digest,artifact_size_bytes,
  platform,signer,trust_class,protocol,protocol_digest,implemented_catalog_digest,
  source_catalog_digest,state,approved_by)
 VALUES(v_approval,doc->>'artifact_digest',(doc->>'artifact_size_bytes')::bigint,
  doc->>'platform',doc->>'signer',doc->>'trust_class',doc->>'protocol',doc->>'protocol_digest',
  doc->>'implemented_catalog_digest',doc->>'source_catalog_digest',doc->>'state',session_user);
 RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','committed',
  'kind','native_service_approve','approval_id',v_approval::text,'state',doc->>'state'));
END $$;

CREATE FUNCTION v29_cordis.native_service_qualification_v1(request bytea) RETURNS bytea
LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE doc jsonb; v_enabled boolean;
BEGIN
 IF request IS NULL OR octet_length(request)=0 OR octet_length(request)>2048 THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','request_size'))); END IF;
 BEGIN doc:=convert_from(request,'UTF8')::jsonb;
 EXCEPTION WHEN others THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','json'))); END;
 IF convert_to(v29_cordis.canonical_json(doc),'UTF8')<>request THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',
   jsonb_build_object('reason','non_canonical'))); END IF;
 IF jsonb_typeof(doc)<>'object'
  OR NOT coalesce(v29_cordis.exact_keys(doc,ARRAY['v','action']),false)
  OR doc->'v' IS DISTINCT FROM '1'::jsonb
  OR jsonb_typeof(doc->'action')<>'string'
  OR doc->>'action' NOT IN ('enable','disable') THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','qualification_payload')));
 END IF;
 v_enabled:=(doc->>'action')='enable';
 UPDATE v29_cordis.native_service_qualification
  SET enabled=v_enabled,updated_at=now(),updated_by=session_user
  WHERE singleton;
 IF NOT FOUND THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('not_found_or_denied',
   jsonb_build_object('reason','qualification_row'))); END IF;
 RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','committed',
  'kind','native_service_qualification','enabled',v_enabled));
END $$;

-- The single native install writer. It never touches the frozen
-- `command_install` payload validator: a `native_service` payload is refused by
-- the legacy entry and accepted only here.
CREATE FUNCTION v29_cordis.install_native_v1(request bytea) RETURNS bytea
LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE doc jsonb; d jsonb; v_scope jsonb; v_owner jsonb; v_install uuid; v_fiber uuid;
 v_approval uuid; v_scope_id uuid; v_owner_fiber uuid; v_owner_ep uuid; v_manifest jsonb;
 v_contracts jsonb; v_manifest_digest text; v_contracts_digest text; v_logical text;
 v_descriptor_digest text; a v29_cordis.native_service_approvals%ROWTYPE;
 i v29_cordis.installs%ROWTYPE;
BEGIN
 IF request IS NULL OR octet_length(request)=0 OR octet_length(request)>65536 THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','request_size'))); END IF;
 BEGIN doc:=convert_from(request,'UTF8')::jsonb;
 EXCEPTION WHEN others THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','json'))); END;
 IF convert_to(v29_cordis.canonical_json(doc),'UTF8')<>request THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',
   jsonb_build_object('reason','non_canonical'))); END IF;
 IF jsonb_typeof(doc)<>'object'
  OR NOT coalesce(v29_cordis.exact_keys(doc,ARRAY['v','approval_id','descriptor','fiber_id',
   'identity','install_id','owner','scope','version']),false)
  OR doc->'v' IS DISTINCT FROM '1'::jsonb THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','install_payload')));
 END IF;
 PERFORM pg_advisory_xact_lock(24,1);
 IF NOT coalesce(v29_cordis.native_require_group('v29_loader_admin'),false) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('unauthorized',
   jsonb_build_object('reason','role')));
 END IF;
 IF NOT coalesce(v29_cordis.native_qualification_enabled(),false) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('unauthorized',
   jsonb_build_object('reason','qualification_disabled')));
 END IF;
 IF NOT coalesce(v29_cordis.native_descriptor_valid(doc->'descriptor'),false) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',
   jsonb_build_object('reason','descriptor')));
 END IF;
 IF NOT v29_cordis.json_uuid(doc->'install_id') OR NOT v29_cordis.json_uuid(doc->'fiber_id')
  OR NOT v29_cordis.json_uuid(doc->'approval_id')
  OR NOT v29_cordis.json_text(doc->'identity') OR NOT v29_cordis.json_text(doc->'version') THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',
   jsonb_build_object('reason','install_identity')));
 END IF;
 v_scope:=doc->'scope'; v_owner:=doc->'owner';
 IF NOT coalesce(v29_cordis.scope_shape_valid(v_scope),false)
  OR NOT coalesce(v29_cordis.owner_shape_valid(v_owner),false) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',
   jsonb_build_object('reason','install_scope')));
 END IF;
 v_install:=(doc->>'install_id')::uuid; v_fiber:=(doc->>'fiber_id')::uuid;
 v_approval:=(doc->>'approval_id')::uuid; v_scope_id:=(v_scope->>'id')::uuid;
 d:=doc->'descriptor';
 SELECT * INTO a FROM v29_cordis.native_service_approvals x WHERE x.approval_id=v_approval;
 IF NOT FOUND THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('not_found_or_denied',
   jsonb_build_object('reason','approval_not_found'))); END IF;
 IF a.state<>'active' THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('unauthorized',
   jsonb_build_object('reason','approval_state'))); END IF;
 IF a.artifact_digest IS DISTINCT FROM (d->'artifact'->>'digest')
  OR a.artifact_size_bytes IS DISTINCT FROM (d->'artifact'->>'size_bytes')::bigint
  OR a.platform IS DISTINCT FROM (d->'artifact'->>'platform')
  OR a.signer IS DISTINCT FROM (d->'artifact'->>'signer')
  OR a.protocol_digest IS DISTINCT FROM (d->'protocol'->>'digest')
  OR a.implemented_catalog_digest IS DISTINCT FROM (d->'catalogs'->>'implemented')
  OR a.source_catalog_digest IS DISTINCT FROM (d->'catalogs'->>'source') THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('install_identity_conflict',
   jsonb_build_object('reason','approval_mismatch'))); END IF;
 IF NOT EXISTS(SELECT 1 FROM v29_cordis.scopes s WHERE s.scope_id=v_scope_id) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('not_found_or_denied',
   jsonb_build_object('reason','scope_missing'))); END IF;
 IF v_owner<>'null'::jsonb THEN
  v_owner_fiber:=(v_owner->>'fiber_id')::uuid; v_owner_ep:=(v_owner->>'episode_id')::uuid;
  IF NOT EXISTS(SELECT 1 FROM v29_cordis.episodes e WHERE e.episode_id=v_owner_ep
   AND e.fiber_id=v_owner_fiber AND e.closed_at IS NULL AND e.state='active') THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('not_found_or_denied',
    jsonb_build_object('reason','owner_inactive'))); END IF;
 ELSE
  v_owner_fiber:=NULL; v_owner_ep:=NULL;
 END IF;
 SELECT * INTO i FROM v29_cordis.installs x WHERE x.install_id=v_install FOR UPDATE;
 IF FOUND THEN
  IF i.artifact_kind='native_service' AND i.artifact_bytes_digest=d->'artifact'->>'digest'
   AND i.identity=doc->>'identity' AND i.version=doc->>'version' THEN
   RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','replay',
    'kind','install_native','install_id',v_install::text));
  END IF;
  RETURN v29_cordis.respond(v29_cordis.error_v1('install_identity_conflict',
   jsonb_build_object('reason','install_exists')));
 END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.fibers f WHERE f.fiber_id=v_fiber) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',
   jsonb_build_object('reason','fiber_exists'))); END IF;
 v_manifest:=v29_cordis.native_descriptor_manifest(d);
 v_contracts:=v29_cordis.native_descriptor_contracts(d);
 IF NOT coalesce(v29_cordis.manifest_shape_valid(v_manifest,v_contracts),false)
  OR NOT coalesce(v29_cordis.contracts_valid(v_contracts),false)
  OR v29_cordis.install_overlay_valid(v_manifest,'{}'::jsonb,v_contracts) IS NOT NULL THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',
   jsonb_build_object('reason','derived_manifest'))); END IF;
 v_manifest_digest:=v29_cordis.native_digest(v_manifest);
 v_contracts_digest:=v29_cordis.native_digest(v_contracts);
 v_descriptor_digest:=v29_cordis.native_digest(d);
 v_logical:=encode(sha256(convert_to('v29.artifact.v1','UTF8') || '\x00'::bytea ||
  convert_to(v29_cordis.canonical_json(jsonb_build_object(
   'artifact_kind','native_service',
   'artifact_digest',d->'artifact'->>'digest',
   'manifest_digest',v_manifest_digest,
   'contracts_digest',v_contracts_digest)),'UTF8')),'hex');
 INSERT INTO v29_cordis.installs(install_id,scope_id,owner_fiber_id,owner_episode_id,identity,
  version,manifest,manifest_digest,contracts,contracts_digest,logical_artifact_id,artifact_kind,
  artifact_bytes_digest,state,policy_ref,overlay)
 VALUES(v_install,v_scope_id,v_owner_fiber,v_owner_ep,
  doc->>'identity',doc->>'version',v_manifest,v_manifest_digest,v_contracts,v_contracts_digest,
  v_logical,'native_service',d->'artifact'->>'digest','installed',NULL,'{}'::jsonb);
 INSERT INTO v29_cordis.fibers(fiber_id,install_id,owner_fiber_id,owner_episode_id,scope_id,want_on,control_seq)
 VALUES(v_fiber,v_install,v_owner_fiber,v_owner_ep,v_scope_id,false,0);
 INSERT INTO v29_cordis.native_service_descriptors(install_id,approval_id,descriptor,
  descriptor_digest,manifest_digest,contracts_digest,artifact_digest,artifact_size_bytes,platform,
  signer,trust_class,protocol,protocol_digest,source_catalog_digest,implemented_catalog_digest,
  effective_catalog_digest,root_binding,tools,resource_policy,installed_by)
 VALUES(v_install,v_approval,d,v_descriptor_digest,v_manifest_digest,v_contracts_digest,
  d->'artifact'->>'digest',(d->'artifact'->>'size_bytes')::bigint,d->'artifact'->>'platform',
  d->'artifact'->>'signer',d->'artifact'->>'trust_class',d->'protocol'->>'id',
  d->'protocol'->>'digest',d->'catalogs'->>'source',d->'catalogs'->>'implemented',
  d->'catalogs'->>'effective',d->>'root_binding',d->'tools',d->'resource_policy',session_user);
 RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','committed',
  'kind','install_native','install_id',v_install::text,'fiber_id',v_fiber::text,
  'descriptor_digest',v_descriptor_digest,'approval_id',v_approval::text,
  'manifest_digest',v_manifest_digest,'contracts_digest',v_contracts_digest,
  'logical_artifact_id',v_logical,
  'effective_catalog_digest',d->'catalogs'->>'effective'));
END $$;

CREATE FUNCTION v29_cordis.native_binding_begin(request bytea) RETURNS bytea
LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE doc jsonb; v_binding uuid; v_activation uuid; v_run uuid; v_pin uuid; v_install uuid;
 p v29_cordis.pins%ROWTYPE; c v29_cordis.contributions%ROWTYPE; f v29_cordis.fibers%ROWTYPE;
 e v29_cordis.episodes%ROWTYPE; r v29_cordis.runs%ROWTYPE; d v29_cordis.native_service_descriptors%ROWTYPE;
 a v29_cordis.native_service_approvals%ROWTYPE; v_generation bigint; b v29_cordis.native_runtime_bindings%ROWTYPE;
BEGIN
 IF request IS NULL OR octet_length(request)=0 OR octet_length(request)>8192 THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','request_size'))); END IF;
 BEGIN doc:=convert_from(request,'UTF8')::jsonb;
 EXCEPTION WHEN others THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','json'))); END;
 IF convert_to(v29_cordis.canonical_json(doc),'UTF8')<>request THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',
   jsonb_build_object('reason','non_canonical'))); END IF;
 IF jsonb_typeof(doc)<>'object'
  OR NOT coalesce(v29_cordis.exact_keys(doc,ARRAY['v','activation_id','binding_id','install_id',
   'pin_id','run_id']),false)
  OR doc->'v' IS DISTINCT FROM '1'::jsonb
  OR NOT v29_cordis.json_uuid(doc->'binding_id')
  OR NOT v29_cordis.json_uuid(doc->'activation_id')
  OR NOT v29_cordis.json_uuid(doc->'run_id')
  OR NOT v29_cordis.json_uuid(doc->'pin_id')
  OR NOT v29_cordis.json_uuid(doc->'install_id') THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','binding_begin_payload')));
 END IF;
 PERFORM pg_advisory_xact_lock(24,1);
 IF NOT coalesce(v29_cordis.native_require_group('v29_runtime'),false) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('unauthorized',
   jsonb_build_object('reason','role')));
 END IF;
 IF NOT coalesce(v29_cordis.native_qualification_enabled(),false) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('unauthorized',
   jsonb_build_object('reason','qualification_disabled')));
 END IF;
 v_binding:=(doc->>'binding_id')::uuid; v_activation:=(doc->>'activation_id')::uuid;
 v_run:=(doc->>'run_id')::uuid; v_pin:=(doc->>'pin_id')::uuid; v_install:=(doc->>'install_id')::uuid;
 SELECT * INTO b FROM v29_cordis.native_runtime_bindings x WHERE x.binding_id=v_binding;
 IF FOUND THEN
  IF b.run_id=v_run AND b.pin_id=v_pin AND b.activation_id=v_activation AND b.install_id=v_install THEN
   RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','replay',
    'kind','native_binding_begin','binding_id',v_binding::text,'generation_id',b.generation_id,
    'owner_epoch',b.owner_epoch,'state',b.state,'cleanup_status',b.cleanup_status));
  END IF;
  RETURN v29_cordis.respond(v29_cordis.error_v1('request_conflict',
   jsonb_build_object('reason','binding_exists')));
 END IF;
 SELECT * INTO r FROM v29_cordis.runs x WHERE x.run_id=v_run;
 IF NOT FOUND OR r.ended_at IS NOT NULL THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('not_found_or_denied',
   jsonb_build_object('reason','run_not_live'))); END IF;
 SELECT * INTO d FROM v29_cordis.native_service_descriptors x WHERE x.install_id=v_install;
 IF NOT FOUND THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('not_found_or_denied',
   jsonb_build_object('reason','descriptor_missing'))); END IF;
 IF d.approval_id IS NULL THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('unauthorized',
   jsonb_build_object('reason','approval_missing'))); END IF;
 SELECT * INTO a FROM v29_cordis.native_service_approvals x WHERE x.approval_id=d.approval_id;
 IF NOT FOUND OR a.state<>'active' THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('unauthorized',
   jsonb_build_object('reason','approval_revoked'))); END IF;
 IF a.artifact_digest IS DISTINCT FROM d.artifact_digest
  OR a.platform IS DISTINCT FROM d.platform
  OR a.protocol_digest IS DISTINCT FROM d.protocol_digest
  OR a.implemented_catalog_digest IS DISTINCT FROM d.implemented_catalog_digest
  OR a.source_catalog_digest IS DISTINCT FROM d.source_catalog_digest THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('install_identity_conflict',
   jsonb_build_object('reason','approval_drift'))); END IF;
 -- The declared effective catalogue must still be the recomputed one.
 IF d.effective_catalog_digest IS DISTINCT FROM
    v29_cordis.native_effective_catalog_digest(d.tools) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',
   jsonb_build_object('reason','effective_catalog_digest'))); END IF;
 -- The activation must be the live provider episode of this install's fiber.
 SELECT * INTO e FROM v29_cordis.episodes x WHERE x.episode_id=v_activation;
 IF NOT FOUND OR e.closed_at IS NOT NULL OR e.state<>'active' THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('not_found_or_denied',
   jsonb_build_object('reason','activation_not_active'))); END IF;
 IF NOT EXISTS(SELECT 1 FROM v29_cordis.fibers x WHERE x.fiber_id=e.fiber_id
   AND x.install_id=v_install AND x.current_episode_id=e.episode_id
   AND x.dispose_requested_at IS NULL AND x.disposed_at IS NULL) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('not_found_or_denied',
   jsonb_build_object('reason','activation_mismatch'))); END IF;
 -- The pin is the exact run pin actually dispatched.
 SELECT * INTO p FROM v29_cordis.pins x
  WHERE x.pin_id=v_pin AND x.consumer_run_id=v_run AND x.released_at IS NULL;
 IF NOT FOUND THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('dependency_unresolved',
   jsonb_build_object('reason','pin_not_active'))); END IF;
 IF p.key NOT IN ('slot:tools:repo_read_file','slot:tools:repo_get_code_structure') THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',
   jsonb_build_object('reason','pin_slot'))); END IF;
 SELECT * INTO c FROM v29_cordis.contributions x WHERE x.contribution_id=p.contribution_id;
 IF NOT FOUND OR c.released_at IS NOT NULL OR c.withdrawn_at IS NOT NULL THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('dependency_unresolved',
   jsonb_build_object('reason','contribution_not_live'))); END IF;
 IF c.fiber_id<>e.fiber_id OR c.episode_id<>v_activation THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('dependency_unresolved',
   jsonb_build_object('reason','contribution_activation'))); END IF;
 IF NOT coalesce(v29_cordis.pin_readable(v_pin),false) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('dependency_unresolved',
   jsonb_build_object('reason','pin_drift'))); END IF;
 IF v29_cordis.native_digest(c.descriptor)
  IS DISTINCT FROM v29_cordis.native_contribution_digest(d.descriptor,p.key) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('dependency_unresolved',
   jsonb_build_object('reason','contribution_descriptor'))); END IF;
 IF p.provider_epoch<>e.epoch THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('stale_generation',
   jsonb_build_object('reason','pin_epoch'))); END IF;
 SELECT coalesce(max(x.generation_id),0)+1 INTO v_generation
  FROM v29_cordis.native_runtime_bindings x WHERE x.activation_id=v_activation;
 INSERT INTO v29_cordis.native_runtime_bindings(binding_id,activation_id,run_id,pin_id,install_id,
  pinned_descriptor_digest,artifact_digest,implemented_catalog_digest,effective_catalog_digest,
  owner_epoch,generation_id,state,cleanup_status)
 VALUES(v_binding,v_activation,v_run,v_pin,v_install,
  v29_cordis.native_digest(c.descriptor),d.artifact_digest,d.implemented_catalog_digest,
  d.effective_catalog_digest,e.epoch,v_generation,'starting','none');
 RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','committed',
  'kind','native_binding_begin','binding_id',v_binding::text,'generation_id',v_generation,
  'owner_epoch',e.epoch,'state','starting','cleanup_status','none',
  'pinned_descriptor_digest',v29_cordis.native_digest(c.descriptor),
  'artifact_digest',d.artifact_digest,
  'implemented_catalog_digest',d.implemented_catalog_digest,
  'effective_catalog_digest',d.effective_catalog_digest));
END $$;

CREATE FUNCTION v29_cordis.native_binding_publish_ready(request bytea) RETURNS bytea
LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE doc jsonb; v_binding uuid; v_generation bigint; v_epoch bigint;
 b v29_cordis.native_runtime_bindings%ROWTYPE; e v29_cordis.episodes%ROWTYPE;
 r v29_cordis.runs%ROWTYPE; i v29_cordis.installs%ROWTYPE;
BEGIN
 IF request IS NULL OR octet_length(request)=0 OR octet_length(request)>4096 THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','request_size'))); END IF;
 BEGIN doc:=convert_from(request,'UTF8')::jsonb;
 EXCEPTION WHEN others THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','json'))); END;
 IF convert_to(v29_cordis.canonical_json(doc),'UTF8')<>request THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',
   jsonb_build_object('reason','non_canonical'))); END IF;
 IF jsonb_typeof(doc)<>'object'
  OR NOT coalesce(v29_cordis.exact_keys(doc,ARRAY['v','binding_id','generation_id','owner_epoch']),false)
  OR doc->'v' IS DISTINCT FROM '1'::jsonb
  OR NOT v29_cordis.json_uuid(doc->'binding_id')
  OR NOT v29_cordis.json_int(doc->'generation_id',1,9223372036854775807)
  OR NOT v29_cordis.json_int(doc->'owner_epoch',0,9223372036854775807) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','publish_ready_payload')));
 END IF;
 PERFORM pg_advisory_xact_lock(24,1);
 IF NOT coalesce(v29_cordis.native_require_group('v29_runtime'),false) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('unauthorized',
   jsonb_build_object('reason','role')));
 END IF;
 v_binding:=(doc->>'binding_id')::uuid;
 v_generation:=(doc->>'generation_id')::bigint;
 v_epoch:=(doc->>'owner_epoch')::bigint;
 IF NOT coalesce(v29_cordis.native_qualification_enabled(),false) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('unauthorized',
   jsonb_build_object('reason','qualification_disabled')));
 END IF;
 SELECT * INTO b FROM v29_cordis.native_runtime_bindings x WHERE x.binding_id=v_binding FOR UPDATE;
 IF NOT FOUND THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('not_found_or_denied',
   jsonb_build_object('reason','binding_missing'))); END IF;
 IF b.generation_id<>v_generation OR b.owner_epoch<>v_epoch THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('stale_generation',
   jsonb_build_object('reason','binding_generation'))); END IF;
 IF b.state='ready' THEN
  RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','replay',
   'kind','native_binding_publish_ready','binding_id',v_binding::text,
   'generation_id',b.generation_id,'owner_epoch',b.owner_epoch,'state',b.state,
   'cleanup_status',b.cleanup_status));
 END IF;
 IF b.state<>'starting' THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('already_terminal',
   jsonb_build_object('reason','binding_state'))); END IF;
 -- CAS re-verification: activation active, owner epoch unchanged, pin frozen,
 -- install live, lane still qualified, approval still active.
 SELECT * INTO e FROM v29_cordis.episodes x WHERE x.episode_id=b.activation_id;
 IF NOT FOUND OR e.closed_at IS NOT NULL OR e.state<>'active' OR e.epoch<>b.owner_epoch THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('stale_generation',
   jsonb_build_object('reason','activation_drift'))); END IF;
 IF NOT EXISTS(SELECT 1 FROM v29_cordis.fibers x WHERE x.fiber_id=e.fiber_id
   AND x.install_id=b.install_id AND x.current_episode_id=e.episode_id
   AND x.dispose_requested_at IS NULL AND x.disposed_at IS NULL
   AND x.retire_started_at IS NULL) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('stale_generation',
   jsonb_build_object('reason','activation_disposed'))); END IF;
 SELECT * INTO r FROM v29_cordis.runs x WHERE x.run_id=b.run_id;
 IF NOT FOUND OR r.ended_at IS NOT NULL THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('already_terminal',
   jsonb_build_object('reason','run_terminal'))); END IF;
 SELECT * INTO i FROM v29_cordis.installs x WHERE x.install_id=b.install_id;
 IF NOT FOUND OR i.state<>'installed' THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('install_not_ready',
   jsonb_build_object('reason','install_state'))); END IF;
 IF NOT coalesce(v29_cordis.pin_readable(b.pin_id),false) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('dependency_unresolved',
   jsonb_build_object('reason','pin_drift'))); END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.pins x WHERE x.pin_id=b.pin_id
   AND (x.released_at IS NOT NULL OR x.consumer_run_id<>b.run_id)) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('dependency_unresolved',
   jsonb_build_object('reason','pin_released'))); END IF;
 UPDATE v29_cordis.native_runtime_bindings
  SET state='ready',ready_at=now()
  WHERE binding_id=v_binding AND state='starting' AND generation_id=v_generation;
 IF NOT FOUND THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('stale_generation',
   jsonb_build_object('reason','binding_race'))); END IF;
 RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','committed',
  'kind','native_binding_publish_ready','binding_id',v_binding::text,
  'generation_id',v_generation,'owner_epoch',v_epoch,'state','ready','cleanup_status','none'));
END $$;

CREATE FUNCTION v29_cordis.native_binding_revoke(request bytea) RETURNS bytea
LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE doc jsonb; v_binding uuid; v_generation bigint;
 b v29_cordis.native_runtime_bindings%ROWTYPE;
BEGIN
 IF request IS NULL OR octet_length(request)=0 OR octet_length(request)>4096 THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','request_size'))); END IF;
 BEGIN doc:=convert_from(request,'UTF8')::jsonb;
 EXCEPTION WHEN others THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','json'))); END;
 IF convert_to(v29_cordis.canonical_json(doc),'UTF8')<>request THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',
   jsonb_build_object('reason','non_canonical'))); END IF;
 IF jsonb_typeof(doc)<>'object'
  OR NOT coalesce(v29_cordis.exact_keys(doc,ARRAY['v','binding_id','generation_id','reason']),false)
  OR doc->'v' IS DISTINCT FROM '1'::jsonb
  OR NOT v29_cordis.json_uuid(doc->'binding_id')
  OR NOT v29_cordis.json_int(doc->'generation_id',1,9223372036854775807)
  OR NOT v29_cordis.json_text(doc->'reason') THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','revoke_payload')));
 END IF;
 PERFORM pg_advisory_xact_lock(24,1);
 IF NOT coalesce(v29_cordis.native_require_group('v29_runtime'),false) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('unauthorized',
   jsonb_build_object('reason','role')));
 END IF;
 v_binding:=(doc->>'binding_id')::uuid; v_generation:=(doc->>'generation_id')::bigint;
 -- Revocation is a logical dispose: it must work with the run pin already
 -- released, so it deliberately does not re-read the pin.
 SELECT * INTO b FROM v29_cordis.native_runtime_bindings x WHERE x.binding_id=v_binding FOR UPDATE;
 IF NOT FOUND THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('not_found_or_denied',
   jsonb_build_object('reason','binding_missing'))); END IF;
 IF b.generation_id<>v_generation THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('stale_generation',
   jsonb_build_object('reason','binding_generation'))); END IF;
 IF b.state IN ('revoked','released') THEN
  RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','replay',
   'kind','native_binding_revoke','binding_id',v_binding::text,'generation_id',b.generation_id,
   'state',b.state,'cleanup_status',b.cleanup_status));
 END IF;
 UPDATE v29_cordis.native_runtime_bindings
  SET state='revoked',cleanup_status='pending',revoked_at=now(),revoke_reason=doc->>'reason'
  WHERE binding_id=v_binding AND state IN ('starting','ready') AND generation_id=v_generation;
 IF NOT FOUND THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('stale_generation',
   jsonb_build_object('reason','binding_race'))); END IF;
 RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','committed',
  'kind','native_binding_revoke','binding_id',v_binding::text,'generation_id',v_generation,
  'state','revoked','cleanup_status','pending'));
END $$;

CREATE FUNCTION v29_cordis.native_binding_confirm_release(request bytea) RETURNS bytea
LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE doc jsonb; v_binding uuid; v_generation bigint; v_cleanup text;
 b v29_cordis.native_runtime_bindings%ROWTYPE;
BEGIN
 IF request IS NULL OR octet_length(request)=0 OR octet_length(request)>4096 THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','request_size'))); END IF;
 BEGIN doc:=convert_from(request,'UTF8')::jsonb;
 EXCEPTION WHEN others THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','json'))); END;
 IF convert_to(v29_cordis.canonical_json(doc),'UTF8')<>request THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',
   jsonb_build_object('reason','non_canonical'))); END IF;
 IF jsonb_typeof(doc)<>'object'
  OR NOT coalesce(v29_cordis.exact_keys(doc,ARRAY['v','binding_id','cleanup','generation_id']),false)
  OR doc->'v' IS DISTINCT FROM '1'::jsonb
  OR NOT v29_cordis.json_uuid(doc->'binding_id')
  OR NOT v29_cordis.json_int(doc->'generation_id',1,9223372036854775807)
  OR jsonb_typeof(doc->'cleanup')<>'string'
  OR doc->>'cleanup' NOT IN ('confirmed','unknown') THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','release_payload')));
 END IF;
 PERFORM pg_advisory_xact_lock(24,1);
 IF NOT coalesce(v29_cordis.native_require_group('v29_runtime'),false) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('unauthorized',
   jsonb_build_object('reason','role')));
 END IF;
 v_binding:=(doc->>'binding_id')::uuid; v_generation:=(doc->>'generation_id')::bigint;
 v_cleanup:=doc->>'cleanup';
 SELECT * INTO b FROM v29_cordis.native_runtime_bindings x WHERE x.binding_id=v_binding FOR UPDATE;
 IF NOT FOUND THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('not_found_or_denied',
   jsonb_build_object('reason','binding_missing'))); END IF;
 IF b.generation_id<>v_generation THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('stale_generation',
   jsonb_build_object('reason','binding_generation'))); END IF;
 IF b.state='released' THEN
  RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','replay',
   'kind','native_binding_confirm_release','binding_id',v_binding::text,
   'generation_id',b.generation_id,'state',b.state,'cleanup_status',b.cleanup_status));
 END IF;
 IF b.state<>'revoked' THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('already_terminal',
   jsonb_build_object('reason','release_before_revoke'))); END IF;
 IF v_cleanup='unknown' THEN
  UPDATE v29_cordis.native_runtime_bindings
   SET cleanup_status='unknown'
   WHERE binding_id=v_binding AND state='revoked' AND generation_id=v_generation;
  IF NOT FOUND THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('stale_generation',
    jsonb_build_object('reason','binding_race'))); END IF;
  -- Not released: physical reclamation is still unproven, so the binding stays
  -- revoked/unknown for the existing debt and reconcile surface.
  RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','deferred',
   'kind','native_binding_confirm_release','binding_id',v_binding::text,
   'generation_id',v_generation,'state','revoked','cleanup_status','unknown'));
 END IF;
 UPDATE v29_cordis.native_runtime_bindings
  SET state='released',cleanup_status='confirmed',released_at=now()
  WHERE binding_id=v_binding AND state='revoked' AND generation_id=v_generation;
 IF NOT FOUND THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('stale_generation',
   jsonb_build_object('reason','binding_race'))); END IF;
 RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','committed',
  'kind','native_binding_confirm_release','binding_id',v_binding::text,
  'generation_id',v_generation,'state','released','cleanup_status','confirmed'));
END $$;

CREATE FUNCTION v29_cordis.native_effect_bind(request bytea) RETURNS bytea
LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE doc jsonb; v_effect uuid; v_binding uuid; v_attempt bigint; v_fence bigint; v_owner text;
 b v29_cordis.native_runtime_bindings%ROWTYPE; eff v29_cordis.effects%ROWTYPE;
 p v29_cordis.pins%ROWTYPE; eb v29_cordis.native_effect_bindings%ROWTYPE;
BEGIN
 IF request IS NULL OR octet_length(request)=0 OR octet_length(request)>4096 THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','request_size'))); END IF;
 BEGIN doc:=convert_from(request,'UTF8')::jsonb;
 EXCEPTION WHEN others THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','json'))); END;
 IF convert_to(v29_cordis.canonical_json(doc),'UTF8')<>request THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',
   jsonb_build_object('reason','non_canonical'))); END IF;
 IF jsonb_typeof(doc)<>'object'
  OR NOT coalesce(v29_cordis.exact_keys(doc,ARRAY['v','attempt','binding_id','effect_id','fence','owner']),false)
  OR doc->'v' IS DISTINCT FROM '1'::jsonb
  OR NOT v29_cordis.json_uuid(doc->'effect_id')
  OR NOT v29_cordis.json_uuid(doc->'binding_id')
  OR NOT v29_cordis.json_int(doc->'attempt',0,9223372036854775807)
  OR NOT v29_cordis.json_int(doc->'fence',0,9223372036854775807)
  OR NOT v29_cordis.json_text(doc->'owner') THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','effect_bind_payload')));
 END IF;
 PERFORM pg_advisory_xact_lock(24,1);
 IF NOT coalesce(v29_cordis.native_require_group('v29_runtime'),false) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('unauthorized',
   jsonb_build_object('reason','role')));
 END IF;
 v_effect:=(doc->>'effect_id')::uuid; v_binding:=(doc->>'binding_id')::uuid;
 v_attempt:=(doc->>'attempt')::bigint; v_fence:=(doc->>'fence')::bigint; v_owner:=doc->>'owner';
 SELECT * INTO b FROM v29_cordis.native_runtime_bindings x WHERE x.binding_id=v_binding FOR UPDATE;
 IF NOT FOUND THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('not_found_or_denied',
   jsonb_build_object('reason','binding_missing'))); END IF;
 IF b.state<>'ready' OR b.cleanup_status<>'none' THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('unauthorized',
   jsonb_build_object('reason','binding_not_ready'))); END IF;
 SELECT * INTO eb FROM v29_cordis.native_effect_bindings y WHERE y.effect_id=v_effect;
 IF FOUND THEN
  IF eb.binding_id=v_binding AND eb.attempt=v_attempt AND eb.fence=v_fence AND eb.claim_owner=v_owner THEN
   RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','replay',
    'kind','native_effect_bind','effect_id',v_effect::text,'binding_id',v_binding::text));
  END IF;
  RETURN v29_cordis.respond(v29_cordis.error_v1('request_conflict',
   jsonb_build_object('reason','effect_bound'))); END IF;
 SELECT * INTO eff FROM v29_cordis.effects y WHERE y.effect_id=v_effect FOR UPDATE;
 IF NOT FOUND THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('not_found_or_denied',
   jsonb_build_object('reason','effect_missing'))); END IF;
 IF eff.kind<>'tool_call' THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',
   jsonb_build_object('reason','effect_kind'))); END IF;
 IF eff.status<>'claimed' OR eff.attempt<>v_attempt OR eff.fence<>v_fence
  OR eff.claim_owner IS DISTINCT FROM v_owner THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('stale_claim',
   jsonb_build_object('reason','effect_claim'))); END IF;
 IF eff.run_id IS DISTINCT FROM b.run_id THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',
   jsonb_build_object('reason','effect_run'))); END IF;
 IF (eff.input->>'pin_id')::uuid IS DISTINCT FROM b.pin_id
  OR eff.input->>'descriptor_digest' IS DISTINCT FROM b.pinned_descriptor_digest THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('dependency_unresolved',
   jsonb_build_object('reason','effect_pin'))); END IF;
 SELECT * INTO p FROM v29_cordis.pins y WHERE y.pin_id=b.pin_id;
 IF NOT FOUND OR p.key IS DISTINCT FROM eff.input->>'key' THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('dependency_unresolved',
   jsonb_build_object('reason','effect_key'))); END IF;
 INSERT INTO v29_cordis.native_effect_bindings(effect_id,binding_id,attempt,fence,claim_owner)
 VALUES(v_effect,v_binding,v_attempt,v_fence,v_owner);
 RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','committed',
  'kind','native_effect_bind','effect_id',v_effect::text,'binding_id',v_binding::text,
  'attempt',v_attempt,'fence',v_fence,
  'generation_id',b.generation_id,'owner_epoch',b.owner_epoch));
END $$;

-- The only native settlement entry. It re-verifies the binding/attempt/fence in
-- one transaction, writes a one-transaction permit, delegates the receipt to the
-- frozen `v29_cordis.advance` writer and removes the permit before returning.
CREATE FUNCTION v29_cordis.native_effect_settle(request bytea) RETURNS bytea
LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE doc jsonb; v_effect uuid; v_binding uuid; v_attempt bigint; v_fence bigint; v_owner text;
 v_class text; v_outcome jsonb; v_body jsonb; v_envelope jsonb; v_digest text; v_response bytea;
 v_doc jsonb; b v29_cordis.native_runtime_bindings%ROWTYPE; x v29_cordis.native_effect_bindings%ROWTYPE;
 eff v29_cordis.effects%ROWTYPE;
BEGIN
 IF request IS NULL OR octet_length(request)=0 OR octet_length(request)>262144 THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','request_size'))); END IF;
 BEGIN doc:=convert_from(request,'UTF8')::jsonb;
 EXCEPTION WHEN others THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','json'))); END;
 IF convert_to(v29_cordis.canonical_json(doc),'UTF8')<>request THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',
   jsonb_build_object('reason','non_canonical'))); END IF;
 IF jsonb_typeof(doc)<>'object'
  OR NOT coalesce(v29_cordis.exact_keys(doc,ARRAY['v','attempt','binding_id','class','effect_id',
   'fence','outcome','owner']),false)
  OR doc->'v' IS DISTINCT FROM '1'::jsonb
  OR NOT v29_cordis.json_uuid(doc->'effect_id')
  OR NOT v29_cordis.json_uuid(doc->'binding_id')
  OR NOT v29_cordis.json_int(doc->'attempt',0,9223372036854775807)
  OR NOT v29_cordis.json_int(doc->'fence',0,9223372036854775807)
  OR NOT v29_cordis.json_text(doc->'owner')
  OR jsonb_typeof(doc->'class')<>'string'
  OR doc->>'class' NOT IN ('success','failure','unknown') THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','settle_payload')));
 END IF;
 -- Same global writer order as the frozen advance writer: advisory lock first,
 -- then the rows. advance() re-acquires it inside the same transaction.
 PERFORM pg_advisory_xact_lock(24,1);
 IF NOT coalesce(v29_cordis.native_require_group('v29_runtime'),false) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('unauthorized',
   jsonb_build_object('reason','role')));
 END IF;
 v_effect:=(doc->>'effect_id')::uuid; v_binding:=(doc->>'binding_id')::uuid;
 v_attempt:=(doc->>'attempt')::bigint; v_fence:=(doc->>'fence')::bigint; v_owner:=doc->>'owner';
 v_class:=doc->>'class'; v_outcome:=doc->'outcome';
 IF v_class='success' THEN
  IF NOT coalesce(v29_cordis.exact_keys(v_outcome,ARRAY['status','output','usage']),false)
   OR v_outcome->>'status'<>'ok'
   OR jsonb_typeof(v_outcome->'output')<>'object'
   OR NOT (v_outcome->'usage'='null'::jsonb OR (jsonb_typeof(v_outcome->'usage')='object'
    AND v29_cordis.valid_body(v_outcome->'usage'))) THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',
    jsonb_build_object('reason','outcome_success'))); END IF;
  v_body:=jsonb_build_object('kind','tool_call','result',v_outcome);
 ELSIF v_class='failure' THEN
  -- The frozen `tool_receipt_valid('failure', body)` requires the same
  -- {kind,result{status,output,usage}} shape as a success, with status='error'.
  IF NOT coalesce(v29_cordis.exact_keys(v_outcome,ARRAY['status','output','usage']),false)
   OR v_outcome->>'status'<>'error'
   OR jsonb_typeof(v_outcome->'output')<>'object'
   OR NOT (v_outcome->'usage'='null'::jsonb OR (jsonb_typeof(v_outcome->'usage')='object'
    AND v29_cordis.valid_body(v_outcome->'usage'))) THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',
    jsonb_build_object('reason','outcome_failure'))); END IF;
  v_body:=jsonb_build_object('kind','tool_call','result',v_outcome);
 ELSE
  IF v_outcome<>'null'::jsonb AND v_outcome IS NOT NULL THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',
    jsonb_build_object('reason','outcome_unknown'))); END IF;
  v_body:=jsonb_build_object('kind','tool_call');
 END IF;
 -- Revoked or released bindings never mint a success: a late reply stays
 -- available only through the audit/recovery surface.
 SELECT * INTO b FROM v29_cordis.native_runtime_bindings y WHERE y.binding_id=v_binding FOR UPDATE;
 IF NOT FOUND THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('not_found_or_denied',
   jsonb_build_object('reason','binding_missing'))); END IF;
 IF b.state<>'ready' OR b.cleanup_status<>'none' THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('stale_generation',
   jsonb_build_object('reason','binding_not_ready'))); END IF;
 SELECT * INTO x FROM v29_cordis.native_effect_bindings y WHERE y.effect_id=v_effect FOR UPDATE;
 IF NOT FOUND THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('not_found_or_denied',
   jsonb_build_object('reason','effect_not_bound'))); END IF;
 IF x.binding_id<>v_binding OR x.attempt<>v_attempt OR x.fence<>v_fence
  OR x.claim_owner IS DISTINCT FROM v_owner THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('stale_generation',
   jsonb_build_object('reason','settle_correlation'))); END IF;
 SELECT * INTO eff FROM v29_cordis.effects y WHERE y.effect_id=v_effect FOR UPDATE;
 IF NOT FOUND THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('not_found_or_denied',
   jsonb_build_object('reason','effect_missing'))); END IF;
 IF eff.outcome IS NOT NULL OR eff.status NOT IN ('ready','claimed') THEN
  -- One receipt only: a terminal effect never accepts a second settlement, and
  -- a replayed request is answered by re-reading that receipt, not by writing.
  RETURN v29_cordis.respond(v29_cordis.error_v1('receipt_conflict',
   jsonb_build_object('reason','already_settled'))); END IF;
 IF eff.status<>'claimed' OR eff.attempt<>v_attempt OR eff.fence<>v_fence
  OR eff.claim_owner IS DISTINCT FROM v_owner THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('stale_claim',
   jsonb_build_object('reason','effect_claim'))); END IF;
 v_envelope:=jsonb_build_object('v',1,'class',v_class,'claim',jsonb_build_object(
  'attempt',v_attempt,'fence',v_fence,'owner',v_owner),'body',v_body);
 v_digest:=v29_cordis.native_digest(v_envelope);
 DELETE FROM v29_cordis.native_settle_permits y WHERE y.effect_id=v_effect;
 INSERT INTO v29_cordis.native_settle_permits(effect_id,binding_id,generation_id,owner_epoch,
  attempt,fence,outcome_digest)
 VALUES(v_effect,v_binding,b.generation_id,b.owner_epoch,v_attempt,v_fence,v_digest);
 v_response:=v29_cordis.advance(v_effect,convert_to(v29_cordis.canonical_json(v_envelope),'UTF8'));
 BEGIN v_doc:=convert_from(v_response,'UTF8')::jsonb;
 EXCEPTION WHEN others THEN
  DELETE FROM v29_cordis.native_settle_permits y WHERE y.effect_id=v_effect;
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_outcome',
   jsonb_build_object('reason','advance_response'))); END;
 IF jsonb_typeof(v_doc)='object' AND v_doc ? 'error' THEN
  DELETE FROM v29_cordis.native_settle_permits y WHERE y.effect_id=v_effect;
  RETURN v_response; END IF;
 SELECT * INTO eff FROM v29_cordis.effects y WHERE y.effect_id=v_effect;
 IF NOT FOUND OR eff.status NOT IN ('succeeded','failed','unknown') THEN
  DELETE FROM v29_cordis.native_settle_permits y WHERE y.effect_id=v_effect;
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_outcome',
   jsonb_build_object('reason','settle_not_terminal'))); END IF;
 UPDATE v29_cordis.native_effect_bindings
  SET outcome_digest=v_digest,settled_at=now()
  WHERE effect_id=v_effect AND outcome_digest IS NULL;
 DELETE FROM v29_cordis.native_settle_permits y WHERE y.effect_id=v_effect;
 RETURN v_response;
END $$;

-- ---------------------------------------------------------------------------
-- 5. Guard: a native-bound effect is terminal only through the narrow entry.
-- ---------------------------------------------------------------------------
CREATE FUNCTION v29_cordis.native_guard_effect_settle() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
BEGIN
 IF NEW.status IN ('succeeded','failed','unknown','cancelled','not_sent')
  AND NEW.status IS DISTINCT FROM OLD.status THEN
  -- Two independent shapes are native and neither may be settled by a frozen
  -- writer: an *associated* effect (there is a native_effect_bindings row) and a
  -- *native-pinned* effect (its frozen run pin points at a native_service
  -- contribution, bound or not). The second predicate closes the hole where a
  -- caller skips the native lane entirely and calls advance on a claimed tool
  -- effect that was never bound.
  IF EXISTS(SELECT 1 FROM v29_cordis.native_effect_bindings b WHERE b.effect_id=NEW.effect_id)
   OR (NEW.kind='tool_call' AND EXISTS(
        SELECT 1 FROM v29_cordis.pins p
         JOIN v29_cordis.contributions c ON c.contribution_id=p.contribution_id
         JOIN v29_cordis.fibers f ON f.fiber_id=c.fiber_id
         JOIN v29_cordis.installs i ON i.install_id=f.install_id
        WHERE p.pin_id = NULLIF(NEW.input->>'pin_id','')::uuid
          AND i.artifact_kind='native_service')) THEN
   IF NOT EXISTS(SELECT 1 FROM v29_cordis.native_settle_permits p
    WHERE p.effect_id=NEW.effect_id AND p.attempt=NEW.attempt AND p.fence=NEW.fence
     AND p.outcome_digest IS NOT NULL AND p.outcome_digest=NEW.outcome_digest) THEN
    RAISE EXCEPTION 'native effect settlement requires native_effect_settle' USING ERRCODE='55000';
   END IF;
  END IF;
 END IF;
 RETURN NEW;
END $$;

CREATE TRIGGER native_guard_effect_settle
BEFORE UPDATE ON v29_cordis.effects
FOR EACH ROW EXECUTE FUNCTION v29_cordis.native_guard_effect_settle();

-- ---------------------------------------------------------------------------
-- 6. Controlled reads (no raw table grants)
-- ---------------------------------------------------------------------------
CREATE FUNCTION v29_cordis.native_binding_get_v1(request bytea) RETURNS bytea
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE doc jsonb; b v29_cordis.native_runtime_bindings%ROWTYPE;
BEGIN
 IF request IS NULL OR octet_length(request)=0 OR octet_length(request)>2048 THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','request_size'))); END IF;
 BEGIN doc:=convert_from(request,'UTF8')::jsonb;
 EXCEPTION WHEN others THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','json'))); END;
 IF convert_to(v29_cordis.canonical_json(doc),'UTF8')<>request THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',
   jsonb_build_object('reason','non_canonical'))); END IF;
 IF jsonb_typeof(doc)<>'object'
  OR NOT coalesce(v29_cordis.exact_keys(doc,ARRAY['v','binding_id']),false)
  OR doc->'v' IS DISTINCT FROM '1'::jsonb
  OR NOT v29_cordis.json_uuid(doc->'binding_id') THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','binding_get_payload')));
 END IF;
 SELECT * INTO b FROM v29_cordis.native_runtime_bindings x WHERE x.binding_id=(doc->>'binding_id')::uuid;
 IF NOT FOUND THEN
  RETURN v29_cordis.respond(jsonb_build_object('v',1,'found',false)); END IF;
 RETURN v29_cordis.respond(jsonb_build_object('v',1,'found',true,
  'binding_id',b.binding_id::text,'activation_id',b.activation_id::text,
  'run_id',b.run_id::text,'pin_id',b.pin_id::text,'install_id',b.install_id::text,
  'pinned_descriptor_digest',b.pinned_descriptor_digest,'artifact_digest',b.artifact_digest,
  'implemented_catalog_digest',b.implemented_catalog_digest,
  'effective_catalog_digest',b.effective_catalog_digest,
  'owner_epoch',b.owner_epoch,'generation_id',b.generation_id,
  'state',b.state,'cleanup_status',b.cleanup_status));
END $$;

CREATE FUNCTION v29_cordis.native_effective_catalog_v1(request bytea) RETURNS bytea
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE doc jsonb; d v29_cordis.native_service_descriptors%ROWTYPE;
BEGIN
 IF request IS NULL OR octet_length(request)=0 OR octet_length(request)>2048 THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','request_size'))); END IF;
 BEGIN doc:=convert_from(request,'UTF8')::jsonb;
 EXCEPTION WHEN others THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','json'))); END;
 IF convert_to(v29_cordis.canonical_json(doc),'UTF8')<>request THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',
   jsonb_build_object('reason','non_canonical'))); END IF;
 IF jsonb_typeof(doc)<>'object'
  OR NOT coalesce(v29_cordis.exact_keys(doc,ARRAY['install_id','v']),false)
  OR doc->'v' IS DISTINCT FROM '1'::jsonb
  OR NOT v29_cordis.json_uuid(doc->'install_id') THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',
   jsonb_build_object('reason','effective_catalog_payload'))); END IF;
 SELECT * INTO d FROM v29_cordis.native_service_descriptors x
  WHERE x.install_id=(doc->>'install_id')::uuid;
 IF NOT FOUND THEN
  RETURN v29_cordis.respond(jsonb_build_object('v',1,'found',false)); END IF;
 RETURN v29_cordis.respond(jsonb_build_object('v',1,'found',true,
  'install_id',d.install_id::text,'descriptor_digest',d.descriptor_digest,
  'artifact_digest',d.artifact_digest,'protocol',d.protocol,
  'implemented_catalog_digest',d.implemented_catalog_digest,
  'source_catalog_digest',d.source_catalog_digest,
  'effective_catalog_digest',d.effective_catalog_digest,
  'effective_catalog',v29_cordis.native_effective_catalog(d.tools),
  'root_binding',d.root_binding,'resource_policy',d.resource_policy));
END $$;

-- ---------------------------------------------------------------------------
-- 7. Ownership and ACL. Functions are SECURITY DEFINER with the same executor
--    owner as the frozen surface; only the listed roles may execute them and no
--    base table is granted to anyone.
-- ---------------------------------------------------------------------------
ALTER FUNCTION v29_cordis.native_digest(jsonb) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.native_effective_catalog(jsonb) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.native_effective_catalog_digest(jsonb) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.native_descriptor_valid(jsonb) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.native_descriptor_manifest(jsonb) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.native_descriptor_contracts(jsonb) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.native_qualification_enabled() OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.native_contribution_digest(jsonb,text) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.native_require_group(text) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.native_service_approve_v1(bytea) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.native_service_qualification_v1(bytea) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.install_native_v1(bytea) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.native_binding_begin(bytea) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.native_binding_publish_ready(bytea) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.native_binding_revoke(bytea) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.native_binding_confirm_release(bytea) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.native_effect_bind(bytea) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.native_effect_settle(bytea) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.native_guard_effect_settle() OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.native_binding_get_v1(bytea) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.native_effective_catalog_v1(bytea) OWNER TO v29_cordis_executor;

REVOKE ALL ON FUNCTION v29_cordis.native_digest(jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.native_effective_catalog(jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.native_effective_catalog_digest(jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.native_descriptor_valid(jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.native_descriptor_manifest(jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.native_descriptor_contracts(jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.native_qualification_enabled() FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.native_contribution_digest(jsonb,text) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.native_require_group(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.native_service_approve_v1(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.native_service_qualification_v1(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.install_native_v1(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.native_binding_begin(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.native_binding_publish_ready(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.native_binding_revoke(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.native_binding_confirm_release(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.native_effect_bind(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.native_effect_settle(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.native_guard_effect_settle() FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.native_binding_get_v1(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.native_effective_catalog_v1(bytea) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION v29_cordis.native_service_approve_v1(bytea) TO v29_loader_admin;
GRANT EXECUTE ON FUNCTION v29_cordis.native_service_qualification_v1(bytea) TO v29_loader_admin;
GRANT EXECUTE ON FUNCTION v29_cordis.install_native_v1(bytea) TO v29_loader_admin;
GRANT EXECUTE ON FUNCTION v29_cordis.native_binding_begin(bytea) TO v29_runtime;
GRANT EXECUTE ON FUNCTION v29_cordis.native_binding_publish_ready(bytea) TO v29_runtime;
GRANT EXECUTE ON FUNCTION v29_cordis.native_binding_revoke(bytea) TO v29_runtime;
GRANT EXECUTE ON FUNCTION v29_cordis.native_binding_confirm_release(bytea) TO v29_runtime;
GRANT EXECUTE ON FUNCTION v29_cordis.native_effect_bind(bytea) TO v29_runtime;
GRANT EXECUTE ON FUNCTION v29_cordis.native_effect_settle(bytea) TO v29_runtime;
GRANT EXECUTE ON FUNCTION v29_cordis.native_binding_get_v1(bytea) TO v29_runtime, v29_readonly;
GRANT EXECUTE ON FUNCTION v29_cordis.native_effective_catalog_v1(bytea) TO v29_runtime, v29_readonly;
-- v29-migration-step-end: 0031_cordis_native_service_v1
