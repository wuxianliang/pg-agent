-- v29-migration-step: 0007_cordis_kernel
-- Creation-time function body checking stays enabled.  The only residual
-- PL/pgSQL call SCC is creation-order independent; SQL bodies are topologically
-- ordered and checked by PostgreSQL during this step.
-- G2 slice B1: pure preflight, identity and authorization layer of the ported
-- v24_cordis.advance kernel.
--
-- Port rules (docs/designs/v29-g2-advance-port.md):
--   * every function is SECURITY INVOKER and owned by v29_cordis_executor;
--   * semantics are copied verbatim from v24/cordis/sql/40_advance.sql except for
--     the two documented adaptations below;
--   * the 24 error codes are frozen: adding or renaming one is a contract change.
--
-- Adaptation A1 (identity of the executing login):
--   v24 derives an installation-scoped role family from the schema owner name
--   (`v24_cordis_<n>_<hex>_owner`).  V29 uses fixed NOLOGIN group roles, so the
--   family check is replaced by an exact executor-role check.
--
-- Adaptation A2 (authorization groups):
--   v24 maps admin/service/operator onto family members.  V29 maps them onto the
--   G1 roles v29_loader_admin / v29_runtime / v29_operator.  The policy itself
--   (exactly one grant, no superuser, same class x kind x action allowlist) is
--   unchanged.
--
-- This step creates helpers only.  `v29_cordis.advance` itself lands in slice B2;
-- no command, no table write and no event is produced by this step.

CREATE FUNCTION v29_cordis.principal_id(p_login name) RETURNS uuid
LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT md5(p_login::text)::uuid
$$;

-- v29 canonical JSON: object keys sorted by UTF-8 bytes, compact separators, no
-- trailing newline.  jsonb's own ::text ordering sorts by length first, which
-- does not match v29.contracts.envelope.canonical_json_bytes, so this surface
-- needs its own serializer.
CREATE FUNCTION v29_cordis.canonical_text(p_value jsonb) RETURNS text
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE t text; r text;
BEGIN
 IF p_value IS NULL THEN RETURN 'null'; END IF;
 t:=jsonb_typeof(p_value);
 IF t='null' THEN RETURN 'null'; END IF;
 IF t='boolean' THEN RETURN CASE WHEN p_value='true'::jsonb THEN 'true' ELSE 'false' END; END IF;
 IF t='number' THEN RETURN p_value#>>'{}'; END IF;
 IF t='string' THEN RETURN to_json(p_value#>>'{}')::text; END IF;
 IF t='array' THEN
  SELECT coalesce(string_agg(v29_cordis.canonical_text(e.value), ',' ORDER BY e.ord), '')
   INTO r FROM jsonb_array_elements(p_value) WITH ORDINALITY AS e(value, ord);
  RETURN '['||r||']';
 END IF;
 SELECT coalesce(string_agg(to_json(e.key)::text||':'||v29_cordis.canonical_text(e.value), ','
   ORDER BY convert_to(e.key,'UTF8')), '')
  INTO r FROM jsonb_each(p_value) AS e(key, value);
 RETURN '{'||r||'}';
END $$;

CREATE FUNCTION v29_cordis.canonical_json(p_payload jsonb) RETURNS text
LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT v29_cordis.canonical_text(p_payload)
$$;

CREATE FUNCTION v29_cordis.respond(p_doc jsonb) RETURNS bytea
LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT convert_to(v29_cordis.canonical_json(p_doc),'UTF8')
$$;

CREATE FUNCTION v29_cordis.effect_id_for(p_principal uuid, p_request_key text, p_kind text) RETURNS uuid
LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT substr(encode(sha256(convert_to(p_principal::text||':'||p_kind||':'||p_request_key,'UTF8')),'hex'),1,32)::uuid
$$;

CREATE FUNCTION v29_cordis.error_v1(p_code text, p_detail jsonb DEFAULT '{}') RETURNS jsonb
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
BEGIN
 IF p_code IS NULL OR p_code<>ALL(ARRAY['invalid_args','unauthorized','not_found_or_denied',
 'request_conflict','effect_id_conflict','receipt_conflict','stale_generation','registration_stale',
 'already_terminal','owner_closing','install_not_ready','interaction_mismatch','provider_unavailable',
 'scope_closed','dependency_unresolved','provide_conflict','install_identity_conflict','budget_exceeded',
 'invalid_outcome','stale_claim','cleanup_cycle','retry_with_closure','blocked_unknown','spawn_key_conflict']) THEN
  RAISE EXCEPTION 'unknown v1 error code' USING ERRCODE='22023';
 END IF;
 RETURN jsonb_build_object('v',1,'error',jsonb_build_object('code',p_code,'detail',p_detail));
END $$;

CREATE FUNCTION v29_cordis.exact_keys(p_value jsonb, p_keys text[]) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp
BEGIN ATOMIC
 SELECT jsonb_typeof(p_value)='object' AND p_value ?& p_keys AND p_value-p_keys='{}'::jsonb;
END;

CREATE FUNCTION v29_cordis.json_uuid(p_value jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce(jsonb_typeof(p_value)='string' AND (p_value#>>'{}') ~
  '^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$',false)
$$;

CREATE FUNCTION v29_cordis.json_int(p_value jsonb, p_lo bigint, p_hi bigint) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp
BEGIN ATOMIC
 SELECT CASE WHEN jsonb_typeof(p_value)='number'
  AND (p_value#>>'{}') ~ '^-?(0|[1-9][0-9]*)$' AND length(p_value#>>'{}')<=20
  THEN (p_value#>>'{}')::numeric BETWEEN p_lo AND p_hi ELSE false END;
END;

CREATE FUNCTION v29_cordis.json_text(p_value jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp
BEGIN ATOMIC
 SELECT CASE WHEN jsonb_typeof(p_value)='string'
  THEN length(p_value#>>'{}') BETWEEN 1 AND 128 ELSE false END;
END;

CREATE FUNCTION v29_cordis.json_hex64(p_value jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce(jsonb_typeof(p_value)='string' AND (p_value#>>'{}') ~ '^[0-9a-f]{64}$',false)
$$;

CREATE FUNCTION v29_cordis.json_array_valid(p_value jsonb, p_kind text, p_max int) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce(jsonb_typeof(p_value)='array' AND jsonb_array_length(p_value)<=p_max
  AND NOT EXISTS(SELECT 1 FROM jsonb_array_elements(p_value) e WHERE NOT CASE p_kind
   WHEN 'uuid' THEN v29_cordis.json_uuid(e.value) ELSE v29_cordis.json_text(e.value) END),false)
$$;

CREATE FUNCTION v29_cordis.json_uuid_set(p_value jsonb, p_max int) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce(jsonb_typeof(p_value)='array' AND jsonb_array_length(p_value) BETWEEN 1 AND p_max
  AND NOT EXISTS(SELECT 1 FROM jsonb_array_elements(p_value) e WHERE NOT v29_cordis.json_uuid(e.value))
  AND (SELECT count(DISTINCT value) FROM jsonb_array_elements_text(p_value))=jsonb_array_length(p_value),false)
$$;

-- Adaptation A1: v29 has a fixed executor owner instead of a per-install family.
-- Returns the family prefix ("v29") when every structural condition holds, else
-- NULL.  The prefix is only used to compose the authorization group names in
-- role_allowed(); it is not a trust anchor by itself.
CREATE FUNCTION v29_cordis.role_family() RETURNS text
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE owner_name text; owner_oid oid; r record; suffix text;
BEGIN
 SELECT n.nspowner, pr.rolname INTO owner_oid, owner_name
  FROM pg_namespace n JOIN pg_roles pr ON pr.oid=n.nspowner
  WHERE n.nspname='v29_cordis';
 IF owner_name IS DISTINCT FROM 'v29_cordis_executor' THEN RETURN NULL; END IF;
 IF EXISTS(SELECT 1 FROM pg_proc p
            WHERE p.pronamespace='v29_cordis'::regnamespace AND p.proowner<>owner_oid) THEN
  RETURN NULL;
 END IF;
 FOREACH suffix IN ARRAY ARRAY['v29_cordis_executor','v29_loader_admin','v29_runtime','v29_operator','v29_readonly'] LOOP
  SELECT * INTO r FROM pg_roles WHERE rolname=suffix;
  IF NOT FOUND OR r.rolcanlogin OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole
    OR r.rolreplication OR r.rolbypassrls OR r.rolinherit
    OR EXISTS(SELECT 1 FROM pg_auth_members WHERE member=r.oid) THEN
   RETURN NULL;
  END IF;
 END LOOP;
 RETURN 'v29';
END $$;

-- Adaptation A2: same policy as v24_cordis.role_allowed, mapped onto the fixed
-- v29 groups.  admin/operator may only admit commands; service may additionally
-- claim and settle executable effects.  Exactly one group membership is required.
CREATE FUNCTION v29_cordis.role_allowed(p_login name, p_class text, p_kind text, p_action text) RETURNS boolean
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE family text:=v29_cordis.role_family(); r record; alias text; grp text;
BEGIN
 IF family IS NULL THEN RETURN false; END IF;
 SELECT * INTO r FROM pg_roles WHERE rolname=p_login;
 IF NOT FOUND OR NOT r.rolcanlogin OR NOT r.rolinherit OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole
   OR r.rolreplication OR r.rolbypassrls THEN RETURN false; END IF;
 IF (SELECT count(*) FROM pg_auth_members WHERE member=r.oid)<>1 THEN RETURN false; END IF;
 FOREACH alias IN ARRAY ARRAY['loader_admin','runtime','operator'] LOOP
  grp:=CASE alias WHEN 'loader_admin' THEN 'v29_loader_admin'
                  WHEN 'runtime' THEN 'v29_runtime'
                  ELSE 'v29_operator' END;
  IF pg_has_role(p_login, grp::name, 'USAGE') THEN
   RETURN (p_class='command' AND p_kind IN ('command_install','command_reconcile','command_dispose') AND p_action='admit_and_apply')
      OR (alias='runtime' AND p_class IN ('claim','success','failure','unknown')
       AND p_kind IN ('host_io','run_start','model_call','tool_call','listener_call')
       AND p_action=p_class);
  END IF;
 END LOOP;
 RETURN false;
END $$;

CREATE FUNCTION v29_cordis.valid_body(p_body jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE ok boolean;
BEGIN
 IF p_body IS NULL OR jsonb_typeof(p_body)<>'object' OR octet_length(p_body::text)>1048576 THEN RETURN false; END IF;
 WITH RECURSIVE walk(value,depth) AS (
  SELECT p_body,1
  UNION ALL
  SELECT child.value,w.depth+1
   FROM walk w
   CROSS JOIN LATERAL (
    SELECT e.value FROM jsonb_each(CASE WHEN jsonb_typeof(w.value)='object' THEN w.value ELSE '{}'::jsonb END) e
    UNION ALL
    SELECT a.value FROM jsonb_array_elements(CASE WHEN jsonb_typeof(w.value)='array' THEN w.value ELSE '[]'::jsonb END) a
   ) child
 ) SELECT coalesce(bool_and(depth<=32),false)
    AND coalesce(sum(CASE WHEN jsonb_typeof(value)='object'
       THEN (SELECT count(*) FROM jsonb_object_keys(value)) ELSE 0 END),0)<=200
   INTO ok FROM walk;
 RETURN coalesce(ok,false);
END $$;

ALTER FUNCTION v29_cordis.principal_id(name) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.canonical_json(jsonb) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.effect_id_for(uuid,text,text) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.error_v1(text,jsonb) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.exact_keys(jsonb,text[]) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.json_uuid(jsonb) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.json_int(jsonb,bigint,bigint) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.json_text(jsonb) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.json_hex64(jsonb) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.json_array_valid(jsonb,text,int) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.json_uuid_set(jsonb,int) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.role_family() OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.role_allowed(name,text,text,text) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.valid_body(jsonb) OWNER TO v29_cordis_executor;

REVOKE ALL ON FUNCTION v29_cordis.principal_id(name) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.canonical_json(jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.effect_id_for(uuid,text,text) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.error_v1(text,jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.exact_keys(jsonb,text[]) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.json_uuid(jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.json_int(jsonb,bigint,bigint) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.json_text(jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.json_hex64(jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.json_array_valid(jsonb,text,int) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.json_uuid_set(jsonb,int) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.role_family() FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.role_allowed(name,text,text,text) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.valid_body(jsonb) FROM PUBLIC;

ALTER FUNCTION v29_cordis.canonical_text(jsonb) OWNER TO v29_cordis_executor;
ALTER FUNCTION v29_cordis.respond(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.canonical_text(jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION v29_cordis.respond(jsonb) FROM PUBLIC;

-- The single SECURITY DEFINER writer.  Ported verbatim from
-- v24/cordis/sql/40_advance.sql:1484-1690 with three adaptations:
--   * the request arrives as canonical JSON bytes and is returned as canonical
--     JSON bytes, so every response goes through v29_cordis.respond();
--   * v29_cordis.requests stores principal/verb/request_canonical_bytes/
--     response_envelope instead of principal_id/kind/request_bytes/response;
--   * replay returns the re-encoded canonical bytes of the stored envelope.
-- Command execution depends on the B3/B4 helper ports (command_seed,
-- discover_closure, continuation_state, lock_closure, interpret_command,
-- interpret_settlement, validate_and_apply_delta, barrier_ready, claim_contract,
-- claim_execution, and the per-kind preflights).
CREATE FUNCTION v29_cordis.advance(p_effect_id uuid, p_request bytea) RETURNS bytea
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE p_outcome jsonb; cls text; body jsonb; token jsonb; kind text; principal uuid; bytes bytea; canonical bytea;
 req v29_cordis.requests%ROWTYPE; eff v29_cordis.effects%ROWTYPE; closure jsonb; seed jsonb;
 delta jsonb; contract jsonb; binding jsonb; reclaim boolean; error_code text; lease int; allowed boolean;
 reserved boolean; cont boolean; action text; state jsonb; preflight jsonb; execution jsonb;
BEGIN
 IF p_request IS NULL OR octet_length(p_request)=0 OR octet_length(p_request)>1048576 THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args')); END IF;
 BEGIN p_outcome:=convert_from(p_request,'UTF8')::jsonb;
 EXCEPTION WHEN others THEN RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args')); END;
 IF jsonb_typeof(p_outcome)<>'object'
  OR convert_to(v29_cordis.canonical_json(p_outcome),'UTF8')<>p_request THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args')); END IF;
 IF p_effect_id IS NULL OR NOT p_outcome ?& ARRAY['v','class','claim','body']
  OR p_outcome-ARRAY['v','class','claim','body','receipt_key']<>'{}'::jsonb
  OR p_outcome->'v'<>'1'::jsonb OR jsonb_typeof(p_outcome->'class')<>'string'
  OR (p_outcome ? 'receipt_key' AND jsonb_typeof(p_outcome->'receipt_key')<>'string')
  OR NOT v29_cordis.valid_body(p_outcome->'body') THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args')); END IF;
 cls:=p_outcome->>'class'; body:=p_outcome->'body'; token:=p_outcome->'claim';
 IF cls NOT IN ('command','claim','success','failure','unknown') THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args')); END IF;
 IF cls IN ('command','claim') THEN
  IF token<>'null'::jsonb THEN RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args')); END IF;
 ELSE
  IF NOT coalesce(v29_cordis.exact_keys(token,ARRAY['attempt','fence','owner']),false)
   OR jsonb_typeof(token->'owner')<>'string' OR length(token->>'owner') NOT BETWEEN 1 AND 63
   OR jsonb_typeof(token->'attempt')<>'number' OR jsonb_typeof(token->'fence')<>'number'
   OR token->>'attempt'!~'^[0-9]+$' OR token->>'fence'!~'^[0-9]+$'
   OR length(token->>'attempt')>19 OR length(token->>'fence')>19 THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args')); END IF;
  IF (token->>'attempt')::numeric>9223372036854775807 OR (token->>'fence')::numeric>9223372036854775807 THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args')); END IF;
 END IF;
 IF cls='unknown' AND body ?| ARRAY['successors','intents'] THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args')); END IF;
 IF cls='command' THEN
  IF NOT coalesce(v29_cordis.exact_keys(body,ARRAY['op','kind','request_key','canonical_bytes','payload']),false)
   OR body->>'op' IS DISTINCT FROM 'admit_and_apply' OR jsonb_typeof(body->'kind')<>'string'
   OR body->>'kind' NOT IN ('command_install','command_reconcile','command_dispose')
   OR jsonb_typeof(body->'request_key')<>'string' OR length(body->>'request_key') NOT BETWEEN 1 AND 512
   OR jsonb_typeof(body->'canonical_bytes')<>'string' OR jsonb_typeof(body->'payload')<>'object' THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args')); END IF;
  canonical:=convert_to(v29_cordis.canonical_json(body->'payload'),'UTF8');
  BEGIN bytes:=decode(body->>'canonical_bytes','base64');
  EXCEPTION WHEN invalid_parameter_value OR invalid_text_representation THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args')); END;
  IF bytes<>canonical THEN RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args')); END IF;
  kind:=body->>'kind';
 ELSIF cls='claim' THEN
  IF NOT coalesce(v29_cordis.exact_keys(body,ARRAY['lease_ms']),false)
   OR jsonb_typeof(body->'lease_ms')<>'number' OR body->>'lease_ms'!~'^[0-9]+$'
   OR length(body->>'lease_ms')>6 THEN RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args')); END IF;
  lease:=(body->>'lease_ms')::int;
  IF lease NOT BETWEEN 1 AND 300000 THEN RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args')); END IF;
 END IF;
 PERFORM pg_advisory_xact_lock(24,1);
 principal:=v29_cordis.principal_id(session_user);
 IF NOT v29_cordis.role_allowed(session_user,cls,coalesce(kind,'host_io'),CASE WHEN cls='command' THEN 'admit_and_apply' ELSE cls END) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('unauthorized')); END IF;
 IF cls='command' THEN
  IF p_effect_id<>v29_cordis.effect_id_for(principal,body->>'request_key',kind) THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('effect_id_conflict')); END IF;
  SELECT * INTO req FROM v29_cordis.requests
   WHERE principal=principal::text AND request_key=body->>'request_key' FOR UPDATE;
  IF FOUND THEN
   IF req.verb=kind AND req.effect_id=p_effect_id AND req.request_canonical_bytes=bytes
    AND req.request_digest=encode(sha256(bytes),'hex') THEN
    RETURN convert_to(v29_cordis.canonical_json(req.response_envelope),'UTF8'); END IF;
   RETURN v29_cordis.respond(v29_cordis.error_v1('request_conflict'));
  END IF;
  reserved:=(body->>'request_key') LIKE 'cordis/reconcile/%';
  IF kind='command_reconcile' AND body->'payload' ? 'action' THEN
   action:=body->'payload'->>'action'; END IF;
  IF kind='command_reconcile' AND NOT coalesce(v29_cordis.reconcile_payload_valid(body->'payload'),false) THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','reconcile_payload'))); END IF;
  IF kind='command_install' THEN
   preflight:=v29_cordis.install_preflight(body->'payload');
   IF preflight IS NOT NULL THEN
    RETURN v29_cordis.respond(v29_cordis.error_v1(preflight->>'code',jsonb_build_object('reason',preflight->>'reason'))); END IF;
  END IF;
  IF reserved<>((kind='command_reconcile') AND action='advance') THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','reserved_key_pairing'))); END IF;
  IF kind='command_reconcile' AND action IN ('on','off','retry','ensure') THEN
   preflight:=v29_cordis.reconcile_preflight(body->'payload');
   IF preflight IS NOT NULL THEN
    RETURN v29_cordis.respond(v29_cordis.error_v1(preflight->>'code',jsonb_build_object('reason',preflight->>'reason'))); END IF;
  END IF;
  IF kind='command_dispose' AND v29_cordis.exact_keys(body->'payload',ARRAY['install_id'])
   AND v29_cordis.json_uuid(body->'payload'->'install_id') THEN
   preflight:=v29_cordis.dispose_preflight(body->'payload');
   IF preflight IS NOT NULL THEN
    RETURN v29_cordis.respond(v29_cordis.error_v1(preflight->>'code',jsonb_build_object('reason',preflight->>'reason'))); END IF;
  END IF;
  IF reserved THEN
   cont:=true;
   state:=v29_cordis.continuation_state(p_effect_id,principal,body);
   IF state->>'class'='control' THEN state:=NULL; END IF;
   IF state IS NOT NULL THEN
    IF state->>'code'='0A000' THEN RAISE EXCEPTION '%',state->>'reason' USING ERRCODE='0A000'; END IF;
    RETURN v29_cordis.respond(v29_cordis.error_v1(state->>'code',jsonb_build_object('reason',state->>'reason')));
   END IF;
   seed:=v29_cordis.command_seed(kind,body->'payload')
     ||jsonb_build_array(jsonb_build_object('t','effects','id',p_effect_id::text));
   IF seed IS NULL THEN RETURN v29_cordis.respond(v29_cordis.error_v1('retry_with_closure')); END IF;
  ELSE
   cont:=false;
   IF EXISTS(SELECT 1 FROM v29_cordis.effects WHERE effect_id=p_effect_id) THEN
    RETURN v29_cordis.respond(v29_cordis.error_v1('effect_id_conflict')); END IF;
   seed:=v29_cordis.command_seed(kind,body->'payload');
   IF seed IS NULL THEN RETURN v29_cordis.respond(v29_cordis.error_v1('retry_with_closure')); END IF;
  END IF;
 ELSE
  SELECT * INTO eff FROM v29_cordis.effects WHERE effect_id=p_effect_id FOR UPDATE;
  IF NOT FOUND THEN RETURN v29_cordis.respond(v29_cordis.error_v1('not_found_or_denied')); END IF;
  kind:=eff.kind;
  IF NOT v29_cordis.role_allowed(session_user,cls,kind,cls) THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('unauthorized')); END IF;
  IF eff.kind='dispatch' OR (eff.kind='listener_call'
   AND eff.input->'descriptor'->'exec'->>'type' IS DISTINCT FROM 'host') THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('unauthorized')); END IF;
  IF eff.status IN ('succeeded','failed','unknown','cancelled') THEN
   IF cls<>'claim' AND eff.outcome IS NOT NULL AND eff.outcome-'receipt_key'=p_outcome-'receipt_key' THEN
    IF eff.kind='listener_call' THEN
     RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','replay','effect_id',p_effect_id,'emitted','[]'::jsonb,
      'revision',0,'claim',NULL,'ready_effects','[]'::jsonb)); END IF;
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','replay','effect_id',p_effect_id,'emitted','[]'::jsonb,'revision',0,'claim',NULL));
   END IF;
   RETURN v29_cordis.respond(v29_cordis.error_v1('receipt_conflict'));
  END IF;
  IF cls='claim' AND eff.run_id IS NOT NULL AND EXISTS(
   SELECT 1 FROM v29_cordis.effects x WHERE x.run_id=eff.run_id AND x.status='unknown') THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('blocked_unknown')); END IF;
  seed:=v29_cordis.settlement_seed(p_effect_id);
 END IF;
 closure:=CASE WHEN cls='command' AND NOT cont THEN v29_cordis.command_closure(kind,body->'payload') ELSE v29_cordis.discover_closure(seed) END;
 IF closure IS NULL THEN RETURN v29_cordis.respond(v29_cordis.error_v1('retry_with_closure')); END IF;
 IF NOT v29_cordis.lock_closure(closure) THEN RETURN v29_cordis.respond(v29_cordis.error_v1('retry_with_closure')); END IF;
 IF cls<>'command' THEN
  IF v29_cordis.discover_closure(v29_cordis.settlement_seed(p_effect_id)) IS DISTINCT FROM closure THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('retry_with_closure')); END IF;
 ELSIF v29_cordis.discover_closure(seed) IS DISTINCT FROM closure THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('retry_with_closure'));
 END IF;
 IF cls='command' AND cont THEN
  state:=v29_cordis.continuation_state(p_effect_id,principal,body);
  IF state IS NOT NULL AND state->>'class' IS DISTINCT FROM 'control' THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('retry_with_closure')); END IF;
 END IF;
 IF cls='claim' THEN
  SELECT * INTO eff FROM v29_cordis.effects WHERE effect_id=p_effect_id;
  IF eff.status='claimed' AND eff.lease_until>clock_timestamp() THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('stale_claim','{"reason":"claim_busy"}'::jsonb)); END IF;
  reclaim:=eff.status='claimed'; error_code:=CASE WHEN reclaim THEN 'blocked_unknown' ELSE 'invalid_args' END;
  contract:=v29_cordis.claim_contract(eff);
  binding:=eff.input->'contract';
  allowed:=coalesce(jsonb_typeof(contract)='object' AND jsonb_typeof(contract->'contract_version')='string'
   AND length(contract->>'contract_version')>0 AND jsonb_typeof(contract->'handler_digest')='string'
   AND contract->>'handler_digest'~'^[0-9a-f]{64}$'
   AND v29_cordis.exact_keys(binding,ARRAY['contract_version','handler_digest'])
   AND binding->'contract_version'=contract->'contract_version' AND jsonb_typeof(binding->'handler_digest')='string'
   AND binding->'handler_digest'=contract->'handler_digest',false);
  IF NOT allowed THEN
   IF eff.kind IN ('run_start','model_call','tool_call') THEN
    RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_outcome')); END IF;
   RETURN v29_cordis.respond(v29_cordis.error_v1(error_code));
  END IF;
  IF reclaim AND (contract->'replay'->'repeat' IS DISTINCT FROM 'true'::jsonb OR contract->'replay'->'concurrent' IS DISTINCT FROM 'true'::jsonb) THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('blocked_unknown')); END IF;
  IF NOT v29_cordis.barrier_ready(p_effect_id,closure) THEN
   RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','deferred','effect_id',p_effect_id,'emitted','[]'::jsonb,'revision',0,'claim',NULL)); END IF;
  execution:=v29_cordis.claim_execution(eff);
  IF execution ? 'dependency' THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('dependency_unresolved',jsonb_build_object('reason','claim_execution')));
  ELSIF execution ? 'invalid' THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','claim_execution')));
  END IF;
  IF eff.attempt=9223372036854775807 OR eff.fence=9223372036854775807 THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('budget_exceeded')); END IF;
  UPDATE v29_cordis.effects SET status='claimed',attempt=attempt+1,fence=fence+1,claim_owner=session_user,
   lease_until=clock_timestamp()+lease*interval '1 millisecond' WHERE effect_id=p_effect_id RETURNING * INTO eff;
  RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','claimed','effect_id',p_effect_id,'emitted','[]'::jsonb,'revision',0,
   'claim',jsonb_build_object('attempt',eff.attempt,'fence',eff.fence,'owner',eff.claim_owner),
   'input',eff.input)||coalesce(execution,'{}'::jsonb));
 ELSIF cls<>'command' THEN
  SELECT * INTO eff FROM v29_cordis.effects WHERE effect_id=p_effect_id;
  IF eff.status<>'claimed' OR eff.attempt<>(token->>'attempt')::bigint OR eff.fence<>(token->>'fence')::bigint
    OR eff.claim_owner IS DISTINCT FROM token->>'owner' THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('stale_claim')); END IF;
  delta:=v29_cordis.interpret_settlement(p_effect_id,principal,p_outcome,closure);
 ELSE
  delta:=v29_cordis.interpret_command(p_effect_id,principal,p_outcome,closure);
 END IF;
 IF delta IS NULL OR jsonb_typeof(delta)<>'object' THEN
  RAISE EXCEPTION 'interpreter returned no delta' USING ERRCODE='0A000'; END IF;
 IF delta ? 'error' THEN RETURN v29_cordis.respond(delta); END IF;
 IF delta ? 'kind' THEN
  IF NOT coalesce(v29_cordis.exact_keys(delta,ARRAY['kind','step','barrier','context']),false) THEN
   RAISE EXCEPTION 'command control result' USING ERRCODE='0A000'; END IF;
  IF delta->>'kind'='ready' THEN
   delta:=delta->'context';
   IF delta IS NULL OR jsonb_typeof(delta)<>'object' THEN
    RAISE EXCEPTION 'interpreter returned no delta' USING ERRCODE='0A000'; END IF;
   IF delta ? 'error' THEN RETURN v29_cordis.respond(delta); END IF;
  ELSIF delta->>'kind'='deferred' THEN
   RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','deferred','effect_id',p_effect_id,'emitted','[]'::jsonb,'revision',0,'claim',NULL));
  ELSIF delta->>'kind'='blocked_unknown' THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('blocked_unknown'));
  ELSIF delta->>'kind'='unsupported' THEN
   RAISE EXCEPTION 'unsupported command obligation' USING ERRCODE='0A000';
  ELSE
   RAISE EXCEPTION 'command control result' USING ERRCODE='0A000';
  END IF;
 END IF;
 RETURN v29_cordis.respond(v29_cordis.validate_and_apply_delta(p_effect_id,principal,p_outcome,delta,closure));
END $$;

ALTER FUNCTION v29_cordis.advance(uuid,bytea) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.advance(uuid,bytea) FROM PUBLIC;
-- v29-migration-step-end: 0007_cordis_kernel
