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
    OR r.rolreplication OR r.rolbypassrls OR NOT r.rolinherit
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
DECLARE p_outcome jsonb; cls text; body jsonb; token jsonb; kind text; v_principal uuid; bytes bytea; canonical bytea;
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
 v_principal:=v29_cordis.principal_id(session_user);
 IF NOT v29_cordis.role_allowed(session_user,cls,coalesce(kind,'host_io'),CASE WHEN cls='command' THEN 'admit_and_apply' ELSE cls END) THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('unauthorized')); END IF;
 IF cls='command' THEN
  IF p_effect_id<>v29_cordis.effect_id_for(v_principal,body->>'request_key',kind) THEN
   RETURN v29_cordis.respond(v29_cordis.error_v1('effect_id_conflict')); END IF;
  SELECT * INTO req FROM v29_cordis.requests request_row
   WHERE request_row.principal=v_principal::text AND request_row.request_key=body->>'request_key' FOR UPDATE;
  IF FOUND THEN
   IF req.verb=kind AND req.effect_id=p_effect_id AND req.request_canonical_bytes=bytes
    AND req.request_digest=encode(sha256(bytes),'hex') THEN
    IF kind='command_install' AND req.request_state='committed' AND jsonb_typeof(req.response_envelope)='object' THEN
     RETURN convert_to(v29_cordis.canonical_json(req.response_envelope||jsonb_build_object('disposition','replay')),'UTF8');
    END IF;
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
   state:=v29_cordis.continuation_state(p_effect_id,v_principal,body);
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
  state:=v29_cordis.continuation_state(p_effect_id,v_principal,body);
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
  delta:=v29_cordis.interpret_settlement(p_effect_id,v_principal,p_outcome,closure);
 ELSE
  delta:=v29_cordis.interpret_command(p_effect_id,v_principal,p_outcome,closure);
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
 RETURN v29_cordis.respond(v29_cordis.validate_and_apply_delta(p_effect_id,v_principal,p_outcome,delta,closure));
END $$;

-- ==== generated ports from v24/cordis (tools/port_v24_cordis.py) ====
CREATE FUNCTION v29_cordis.activation_bubble(p_err jsonb) RETURNS jsonb
LANGUAGE plpgsql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
BEGIN
 IF p_err IS NULL THEN RETURN NULL; END IF;
 IF p_err->>'code'='0A000' THEN RAISE EXCEPTION '%',p_err->>'reason' USING ERRCODE='0A000'; END IF;
 RETURN v29_cordis.error_v1(p_err->>'code',jsonb_build_object('reason',p_err->>'reason'));
END $$;
CREATE FUNCTION v29_cordis.activation_dag(p_consumer uuid,p_providers uuid[]) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE seen uuid[]:=ARRAY[p_consumer]; q uuid[]:=ARRAY[]::uuid[]; idx int:=1; node uuid; parent uuid; n int:=1;
BEGIN
 p_providers:=coalesce(p_providers,ARRAY[]::uuid[]);
 SELECT coalesce(array_agg(x),ARRAY[]::uuid[]) INTO q FROM (
  SELECT f.owner_fiber_id AS x FROM v29_cordis.fibers f WHERE f.fiber_id=p_consumer AND f.owner_fiber_id IS NOT NULL AND f.disposed_at IS NULL
  UNION SELECT c.fiber_id FROM v29_cordis.pins p JOIN v29_cordis.contributions c ON c.contribution_id=p.contribution_id
   JOIN v29_cordis.fibers cf ON cf.fiber_id=p.consumer_fiber_id AND cf.disposed_at IS NULL
   JOIN v29_cordis.fibers pf ON pf.fiber_id=c.fiber_id AND pf.disposed_at IS NULL
   WHERE p.consumer_fiber_id=p_consumer AND p.released_at IS NULL
  UNION SELECT c.fiber_id FROM v29_cordis.pins p JOIN v29_cordis.runs r ON r.run_id=p.consumer_run_id
   JOIN v29_cordis.contributions c ON c.contribution_id=p.contribution_id
   JOIN v29_cordis.fibers rf ON rf.fiber_id=r.owner_fiber_id AND rf.disposed_at IS NULL
   JOIN v29_cordis.fibers pf ON pf.fiber_id=c.fiber_id AND pf.disposed_at IS NULL
   WHERE r.owner_fiber_id=p_consumer AND p.released_at IS NULL
  UNION SELECT unnest(p_providers)) s WHERE x IS NOT NULL;
 WHILE idx<=coalesce(cardinality(q),0) LOOP
  node:=q[idx]; idx:=idx+1;
  IF node IS NULL THEN CONTINUE; END IF;
  IF node=p_consumer THEN RETURN jsonb_build_object('code','cleanup_cycle','reason','activation_cycle'); END IF;
  IF node=ANY(seen) THEN CONTINUE; END IF;
  n:=n+1;
  IF n>512 THEN RETURN jsonb_build_object('code','retry_with_closure','reason','activation_dag'); END IF;
  seen:=array_append(seen,node);
  FOR parent IN
   SELECT f.owner_fiber_id FROM v29_cordis.fibers f WHERE f.fiber_id=node AND f.owner_fiber_id IS NOT NULL AND f.disposed_at IS NULL
   UNION SELECT c.fiber_id FROM v29_cordis.pins p JOIN v29_cordis.contributions c ON c.contribution_id=p.contribution_id
    JOIN v29_cordis.fibers cf ON cf.fiber_id=p.consumer_fiber_id AND cf.disposed_at IS NULL
    JOIN v29_cordis.fibers pf ON pf.fiber_id=c.fiber_id AND pf.disposed_at IS NULL
    WHERE p.consumer_fiber_id=node AND p.released_at IS NULL
   UNION SELECT c.fiber_id FROM v29_cordis.pins p JOIN v29_cordis.runs r ON r.run_id=p.consumer_run_id
    JOIN v29_cordis.contributions c ON c.contribution_id=p.contribution_id
    JOIN v29_cordis.fibers rf ON rf.fiber_id=r.owner_fiber_id AND rf.disposed_at IS NULL
    JOIN v29_cordis.fibers pf ON pf.fiber_id=c.fiber_id AND pf.disposed_at IS NULL
    WHERE r.owner_fiber_id=node AND p.released_at IS NULL
  LOOP
   q:=q||ARRAY[parent];
  END LOOP;
 END LOOP;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.activation_fail(p_reason text) RETURNS jsonb
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT jsonb_build_object('code','0A000','reason',p_reason)
$$;
CREATE FUNCTION v29_cordis.activation_scope_chain(p_scope uuid) RETURNS uuid[]
LANGUAGE sql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 WITH RECURSIVE a(id,parent_id,depth,path,cycle) AS ( SELECT s.scope_id,s.parent_scope_id,0,ARRAY[s.scope_id],false FROM v29_cordis.scopes s WHERE s.scope_id=p_scope
  UNION ALL
  SELECT s.scope_id,s.parent_scope_id,a.depth+1,a.path||s.scope_id,s.scope_id=ANY(a.path)
   FROM a JOIN v29_cordis.scopes s ON s.scope_id=a.parent_id WHERE NOT a.cycle AND a.depth<512)
 SELECT coalesce(array_agg(id ORDER BY depth),ARRAY[]::uuid[]) FROM a WHERE NOT cycle
$$;
CREATE FUNCTION v29_cordis.barrier_ready(p_effect_id uuid,p_closure jsonb) RETURNS boolean
LANGUAGE sql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$ SELECT true $$;
CREATE FUNCTION v29_cordis.branch_divert(p_ep v29_cordis.episodes,p_reason text,p_retire boolean) RETURNS jsonb
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT jsonb_build_object('kind','divert','outcome','divert','reason',p_reason,'episode_id',to_jsonb(p_ep.episode_id),
  'epoch',to_jsonb(p_ep.epoch),'control_seq',to_jsonb((p_ep.iterator->>'control_seq')::bigint),
  'retire',p_retire,'withdraw_ids','[]'::jsonb,'failure','null'::jsonb)
$$;
CREATE FUNCTION v29_cordis.branch_error(p_code text,p_reason text,p_key text DEFAULT NULL) RETURNS jsonb
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT jsonb_build_object('kind','error','code',p_code,'reason',p_reason,
  'detail',CASE WHEN p_key IS NULL THEN jsonb_build_object('reason',p_reason)
   ELSE jsonb_build_object('reason',p_reason,'key',p_key) END)
$$;
CREATE FUNCTION v29_cordis.chat_tool_schema() RETURNS jsonb
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT jsonb_build_object('v',1,'name','chat_tool_v1',
  'fields',jsonb_build_array('text','tool_calls','interaction','final','usage'))
$$;
CREATE FUNCTION v29_cordis.check_policy_valid(p_policy jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce(p_policy='null'::jsonb OR (
  v29_cordis.exact_keys(p_policy,ARRAY['v','op','path','value'])
  AND p_policy->'v'='1'::jsonb AND p_policy->>'op'='equals'
  AND jsonb_typeof(p_policy->'path')='array'
  AND jsonb_array_length(p_policy->'path') BETWEEN 1 AND 8
  AND NOT EXISTS(SELECT 1 FROM jsonb_array_elements(p_policy->'path') x
   WHERE jsonb_typeof(x)<>'string' OR length(x#>>'{}') NOT BETWEEN 1 AND 128)),false)
$$;
CREATE FUNCTION v29_cordis.claim_contract(p_eff v29_cordis.effects) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE c jsonb;
BEGIN
 IF p_eff.kind IN ('host_io','run_start') THEN
  SELECT i.contracts->p_eff.kind INTO c FROM v29_cordis.fibers f
   JOIN v29_cordis.installs i ON i.install_id=f.install_id WHERE f.fiber_id=p_eff.fiber_id;
  RETURN c;
 END IF;
 IF p_eff.kind='listener_call' AND p_eff.parent_effect_id IS NOT NULL
  AND p_eff.input->'descriptor'->'exec'->>'type'='host'
  AND v29_cordis.json_uuid(p_eff.input->'provider_fiber_id') THEN
  SELECT i.contracts->'listener_call' INTO c FROM v29_cordis.effects d
   JOIN v29_cordis.effects p ON p.effect_id=d.parent_effect_id AND p.kind='dispatch'
   JOIN v29_cordis.fibers f ON f.fiber_id=(d.input->>'provider_fiber_id')::uuid
   JOIN v29_cordis.installs i ON i.install_id=f.install_id
   WHERE d.effect_id=p_eff.effect_id AND d.input->'contract'->>'contract_version'
     =i.contracts->'listener_call'->>'contract_version'
    AND d.input->'contract'->>'handler_digest'=i.contracts->'listener_call'->>'handler_digest';
  RETURN c;
 END IF;
 IF p_eff.kind IN ('model_call','tool_call') THEN
  IF p_eff.run_id IS NULL OR NOT v29_cordis.json_uuid(p_eff.input->'pin_id') THEN RETURN NULL; END IF;
  SELECT i.contracts->(c2.descriptor->>'capability') INTO c FROM v29_cordis.pins p
   JOIN v29_cordis.contributions c2 ON c2.contribution_id=p.contribution_id
   JOIN v29_cordis.fibers f ON f.fiber_id=c2.fiber_id
   JOIN v29_cordis.installs i ON i.install_id=f.install_id
   WHERE p.pin_id=(p_eff.input->>'pin_id')::uuid AND p.consumer_run_id=p_eff.run_id
    AND c2.descriptor->>'capability'=p_eff.kind;
  RETURN c;
 END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.closing_delta(p_fiber uuid,p_branch jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE domain jsonb:='[]'::jsonb; failure jsonb; ids jsonb:=coalesce(p_branch->'withdraw_ids','[]'::jsonb);
 v_outcome text;
BEGIN
 -- B5.3: a normal retire is projected to the persistent outcome 'ok'; divert/error pass through.
 v_outcome:=CASE WHEN p_branch->>'outcome'='retire' THEN 'ok' ELSE p_branch->>'outcome' END;
 IF coalesce((p_branch->>'retire')::boolean,false) THEN
  domain:=domain||jsonb_build_array(jsonb_build_object('op','fiber_retire','fiber_id',to_jsonb(p_fiber),
   'episode_id',p_branch->'episode_id'));
 END IF;
 failure:=CASE WHEN p_branch->>'outcome'='error' THEN p_branch->'failure' ELSE 'null'::jsonb END;
 domain:=domain||jsonb_build_array(jsonb_build_object('op','episode_close_start','fiber_id',to_jsonb(p_fiber),
  'episode_id',p_branch->'episode_id','outcome',to_jsonb(v_outcome),'failure',failure));
 IF jsonb_array_length(ids)>0 THEN
  domain:=domain||jsonb_build_array(jsonb_build_object('op','contributions_withdraw','fiber_id',to_jsonb(p_fiber),
   'episode_id',p_branch->'episode_id','contribution_ids',ids));
 END IF;
 RETURN jsonb_build_object('domain',domain,'receipt',jsonb_build_object('status','succeeded'),
  'events',jsonb_build_array(jsonb_build_object('entity_type','fiber','entity_id',to_jsonb(p_fiber),
   'event_kind','episode_closing','payload',jsonb_build_object(
    'episode_id',p_branch->'episode_id','epoch',p_branch->'epoch','control_seq',p_branch->'control_seq',
    'outcome',to_jsonb(v_outcome),'reason',to_jsonb(p_branch->>'reason'),'failure',failure,'withdrawn_ids',ids))),
  'successors','[]'::jsonb);
END $$;
CREATE FUNCTION v29_cordis.command_binding(p_body jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE inst v29_cordis.installs%ROWTYPE;
BEGIN
 IF p_body->>'kind'='command_install' THEN
  IF p_body->'payload' ? 'mode' THEN
   -- A reuse effect is bound to the immutable install's owner, exactly like the
   -- original install command was; it never impersonates the target instance.
   IF NOT v29_cordis.json_uuid(p_body->'payload'->'install_id') THEN
    RETURN jsonb_build_object('fiber',NULL,'episode',NULL); END IF;
   SELECT * INTO inst FROM v29_cordis.installs
    WHERE install_id=(p_body->'payload'->>'install_id')::uuid;
   IF NOT FOUND THEN RETURN jsonb_build_object('fiber',NULL,'episode',NULL); END IF;
   RETURN jsonb_build_object('fiber',inst.owner_fiber_id::text,
    'episode',inst.owner_episode_id::text);
  END IF;
  RETURN CASE WHEN p_body->'payload'->'owner'='null'::jsonb
   THEN jsonb_build_object('fiber',p_body->'payload'->>'fiber_id','episode',NULL)
   ELSE jsonb_build_object('fiber',p_body->'payload'->'owner'->>'fiber_id',
    'episode',p_body->'payload'->'owner'->>'episode_id') END;
 ELSIF p_body->>'kind'='command_reconcile' THEN
  RETURN jsonb_build_object('fiber',p_body->'payload'->>'fiber_id','episode',NULL);
 END IF;
 RETURN jsonb_build_object('fiber',NULL,'episode',NULL);
END $$;
CREATE FUNCTION v29_cordis.command_control(p_kind text,p_barrier jsonb,p_delta jsonb) RETURNS jsonb
LANGUAGE plpgsql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE disposition text;
BEGIN
 IF p_barrier IS NULL THEN
  RETURN jsonb_build_object('kind','ready','step',to_jsonb(p_kind),'barrier','null'::jsonb,'context',p_delta);
 END IF;
 IF NOT coalesce(v29_cordis.exact_keys(p_barrier,ARRAY['disposition']),false)
  OR p_barrier->>'disposition' NOT IN ('deferred','blocked_unknown','unsupported') THEN
  RAISE EXCEPTION 'command barrier result' USING ERRCODE='0A000';
 END IF;
 disposition:=p_barrier->>'disposition';
 RETURN jsonb_build_object('kind',disposition,'step','null'::jsonb,'barrier',p_barrier,'context','null'::jsonb);
END $$;
CREATE FUNCTION v29_cordis.delta_write_closure_ok(p_delta jsonb,p_closure jsonb) RETURNS boolean
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE item jsonb; ref jsonb; pair record; refs jsonb; target uuid; present boolean; v_pk text;
BEGIN
 IF jsonb_typeof(p_closure)<>'array' OR jsonb_array_length(p_closure)>512 THEN RETURN false; END IF;
 FOR item IN SELECT value FROM jsonb_array_elements(p_delta->'domain') LOOP
  refs:='[]'::jsonb;
  IF item ? 'fiber_id' THEN refs:=refs||jsonb_build_array(jsonb_build_object('t','fibers','id',item->'fiber_id')); END IF;
  IF item ? 'episode_id' THEN refs:=refs||jsonb_build_array(jsonb_build_object('t','episodes','id',item->'episode_id')); END IF;
  IF item->>'op' IN ('contributions_withdraw','contribution_inverse') THEN
   SELECT refs||coalesce(jsonb_agg(jsonb_build_object('t','contributions','id',value)),'[]'::jsonb) INTO refs
    FROM jsonb_array_elements(item->'contribution_ids');
  END IF;
  IF item->>'op'='pins_release' THEN
   SELECT refs||coalesce(jsonb_agg(jsonb_build_object('t','pins','id',value)),'[]'::jsonb) INTO refs
    FROM jsonb_array_elements(item->'pin_ids');
  END IF;
  FOR pair IN SELECT * FROM (VALUES
    ('scope_id','scopes'),('install_id','installs'),('parent_id','scopes'),
    ('owner_id','fibers'),('owner_fiber_id','fibers'),('owner_episode_id','episodes'),
    ('run_id','runs'),('effect_id','effects'),
    ('prev_contribution_id','contributions')) pairs(col,t) LOOP
   IF item->>pair.col IS NOT NULL THEN
    refs:=refs||jsonb_build_array(jsonb_build_object('t',pair.t,'id',item->pair.col)); END IF;
  END LOOP;
  IF item->>'op'='episode_begin' THEN
   SELECT refs||coalesce(jsonb_agg(jsonb_build_object('t','contributions','id',value->'contribution_id')),'[]'::jsonb)
    INTO refs FROM jsonb_array_elements(item->'pins');
  END IF;
  IF item->>'op'='run_pin_bind' THEN
   SELECT refs||coalesce(jsonb_agg(jsonb_build_object('t','contributions','id',value->'contribution_id')),'[]'::jsonb)
     ||coalesce(jsonb_agg(jsonb_build_object('t','episodes','id',value->'provider_episode_id')),'[]'::jsonb)
    INTO refs FROM jsonb_array_elements(item->'pins');
  END IF;
  FOR ref IN SELECT value FROM jsonb_array_elements(refs) LOOP
   target:=(ref->>'id')::uuid;
   CASE ref->>'t'
    WHEN 'scopes' THEN v_pk:='scope_id';
    WHEN 'runs' THEN v_pk:='run_id';
    WHEN 'effects' THEN v_pk:='effect_id';
    WHEN 'installs' THEN v_pk:='install_id';
    WHEN 'fibers' THEN v_pk:='fiber_id';
    WHEN 'episodes' THEN v_pk:='episode_id';
    WHEN 'contributions' THEN v_pk:='contribution_id';
    WHEN 'pins' THEN v_pk:='pin_id';
    ELSE RETURN false;
   END CASE;
   EXECUTE format('SELECT EXISTS(SELECT 1 FROM v29_cordis.%I WHERE %I=$1)',ref->>'t',v_pk) INTO present USING target;
   IF present AND NOT (p_closure @> jsonb_build_array(ref)) THEN RETURN false; END IF;
  END LOOP;
 END LOOP;
 RETURN true;
END $$;
CREATE FUNCTION v29_cordis.descriptor_depth(p_value jsonb) RETURNS int
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE v text:=jsonb_typeof(p_value); d int; m int:=0;
BEGIN
 IF v NOT IN ('object','array') THEN RETURN 0; END IF;
 IF v='object' THEN
  FOR d IN SELECT v29_cordis.descriptor_depth(x.value) FROM jsonb_each(p_value) x LOOP
   m:=greatest(m,d); END LOOP;
 ELSE
  FOR d IN SELECT v29_cordis.descriptor_depth(x.value) FROM jsonb_array_elements(p_value) x LOOP
   m:=greatest(m,d); END LOOP;
 END IF;
 RETURN m+1;
END $$;
CREATE FUNCTION v29_cordis.descriptor_merge(p_base jsonb,p_patch jsonb) RETURNS jsonb
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE out jsonb; k text; v jsonb;
BEGIN
 IF jsonb_typeof(p_patch)<>'object' THEN RETURN p_patch; END IF;
 out:=CASE WHEN jsonb_typeof(p_base)='object' THEN p_base ELSE '{}'::jsonb END;
 FOR k,v IN SELECT e.key,e.value FROM jsonb_each(p_patch) e LOOP
  IF jsonb_typeof(p_base->k)='object' AND jsonb_typeof(v)='object' THEN
   out:=out||jsonb_build_object(k,v29_cordis.descriptor_merge(p_base->k,v));
  ELSE out:=out||jsonb_build_object(k,v); END IF;
 END LOOP;
 RETURN out;
END $$;
CREATE FUNCTION v29_cordis.descriptor_patch_ok(p_base jsonb,p_patch jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce(jsonb_typeof(p_patch)='object'
  AND v29_cordis.descriptor_depth(p_patch)<=4
  AND NOT (p_patch ?| ARRAY['capability','contract_version','identity','version','artifact_digest'])
  AND v29_cordis.json_text(p_base->'capability')
  AND v29_cordis.descriptor_depth(v29_cordis.descriptor_merge(p_base,p_patch))<=4
  AND (v29_cordis.descriptor_merge(p_base,p_patch)->>'capability')=(p_base->>'capability'),false)
$$;
CREATE FUNCTION v29_cordis.dispatch_fold(p_input jsonb,p_rows jsonb) RETURNS jsonb
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE snap jsonb:=p_input->'listeners'; mode text:=p_input->>'mode'; n int; i int; m jsonb;
 row jsonb; status text; src text; value jsonb; proj jsonb; first jsonb:='null'::jsonb;
 projections jsonb:='[]'; called jsonb:='[]'; joined int:=0; unknown boolean:=false;
 bailed boolean:=false; next_ord int; prefix boolean:=true; sealed boolean:=false; seq boolean;
 has_failure boolean:=false; stopped boolean:=false; classification text;
BEGIN
 IF mode NOT IN ('emit','parallel','serial','bail','waterfall') OR jsonb_typeof(snap)<>'array' THEN
  RETURN jsonb_build_object('invalid',true); END IF;
 n:=jsonb_array_length(snap); next_ord:=n; seq:=mode IN ('serial','bail','waterfall');
 SELECT coalesce(jsonb_object_agg(r->>'ordinal',r),'{}') INTO m FROM jsonb_array_elements(p_rows) r;
 FOR i IN 0..n-1 LOOP
  row:=m->(i::text);
  IF row IS NULL THEN IF seq THEN next_ord:=i; EXIT; END IF; CONTINUE; END IF;
  status:=row->>'status';
  IF status IN ('ready','claimed') THEN IF seq THEN next_ord:=i; EXIT; END IF; CONTINUE; END IF;
  -- B5.3 accounting: every terminal child counts toward joined, including unknown.
  joined:=joined+1; src:=row->>'source';
  IF status='unknown' THEN
   unknown:=true;
   projections:=projections||jsonb_build_array(jsonb_build_object('error',row->'outcome'->'body'->'error'));
   IF seq THEN next_ord:=i; EXIT; END IF; CONTINUE;
  END IF;
  IF status IN ('failed','not_sent','cancelled') THEN has_failure:=true; END IF;
  IF src<>'unavailable' THEN called:=called||jsonb_build_array(row->'listener_id'); END IF;
  IF status='succeeded' THEN value:=row->'outcome'->'body'->'result'->'value';
  ELSE value:='null'::jsonb; END IF;
  proj:=CASE WHEN status='succeeded' THEN value
   ELSE jsonb_build_object('error',row->'outcome'->'body'->'error') END;
  projections:=projections||jsonb_build_array(proj);
  -- B5.3: bail=true is a bail-mode signal only; serial must not misread it.
  IF mode='bail' AND status='succeeded' AND jsonb_typeof(value)='object'
   AND jsonb_typeof(value->'bail')='boolean' AND value->'bail'='true' THEN
   IF NOT bailed THEN first:=value; END IF; bailed:=true; END IF;
 END LOOP;
 IF seq AND next_ord<n AND EXISTS(SELECT 1 FROM jsonb_array_elements(p_rows) r
  WHERE (r->>'ordinal')::int>next_ord) THEN prefix:=false; END IF;
 -- B5.3: serial/bail stop at the first failure or unknown; waterfall passes failure
 -- as the error acc but cannot forge an acc across an unknown child.
 stopped:=CASE WHEN mode='waterfall' THEN unknown ELSE has_failure OR unknown END;
 sealed:=CASE mode WHEN 'emit' THEN true
  WHEN 'parallel' THEN joined=n
  WHEN 'serial' THEN stopped OR joined=n
  WHEN 'bail' THEN bailed OR stopped OR joined=n
  ELSE unknown OR joined=n END;
 classification:=CASE WHEN unknown THEN 'blocked_unknown' WHEN has_failure THEN 'partial' ELSE 'complete' END;
 RETURN jsonb_build_object('mode',mode,'n',n,'joined',joined,'called',called, 'projections',projections,'unknown',unknown,'bailed',bailed,'next_ordinal',next_ord,
  'prefix_ok',prefix,'sealed',sealed,'classification',classification,'stopped',stopped,
  'acc',CASE mode WHEN 'parallel' THEN projections
   WHEN 'serial' THEN projections WHEN 'bail' THEN first
   WHEN 'waterfall' THEN CASE WHEN joined=0 THEN p_input->'params' ELSE proj END
   ELSE projections END);
END $$;
CREATE FUNCTION v29_cordis.dispatch_progress(p_dispatch_id uuid,p_virtual jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE d v29_cordis.effects%ROWTYPE; rows jsonb; v jsonb;
BEGIN
 SELECT * INTO d FROM v29_cordis.effects WHERE effect_id=p_dispatch_id AND kind='dispatch';
 IF NOT FOUND THEN RETURN jsonb_build_object('invalid',true); END IF;
 SELECT coalesce(jsonb_agg(jsonb_build_object('ordinal',x.ordinal,'effect_id',x.effect_id, 'listener_id',x.input->>'listener_id','source',CASE
   WHEN x.outcome->'body'->'error'->>'code'='listener_unavailable' THEN 'unavailable'
   WHEN x.input->'descriptor'->'exec'->>'type'='host' THEN 'host' ELSE 'in_db' END, 'status',x.status,'outcome',x.outcome) ORDER BY x.ordinal),'[]')
  INTO rows FROM v29_cordis.effects x WHERE x.parent_effect_id=d.effect_id AND x.kind='listener_call';
 FOR v IN SELECT value FROM jsonb_array_elements(coalesce(p_virtual,'[]')) LOOP
  rows:=coalesce((SELECT jsonb_agg(CASE WHEN (r->>'effect_id')=(v->>'effect_id') THEN r||v ELSE r END
   ORDER BY (r->>'ordinal')::int) FROM jsonb_array_elements(rows) r),'[]');
  IF NOT EXISTS(SELECT 1 FROM jsonb_array_elements(rows) r WHERE (r->>'effect_id')=(v->>'effect_id')) THEN
   rows:=rows||jsonb_build_array(v); END IF;
 END LOOP;
 RETURN v29_cordis.dispatch_fold(d.input,rows);
END $$;
CREATE FUNCTION v29_cordis.dispose_block_kind(p_reason text) RETURNS jsonb
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT CASE
  WHEN p_reason='host_io' THEN jsonb_build_object('kind','unsupported','reason','host_io')
  WHEN p_reason='unknown' THEN jsonb_build_object('kind','blocked_unknown','reason','effect')
  WHEN p_reason IN ('run','pin','live_effect','child_install','child_fiber')
   THEN jsonb_build_object('kind','deferred','reason',p_reason)
  ELSE jsonb_build_object('kind','deferred','reason',p_reason) END
$$;
CREATE FUNCTION v29_cordis.dispose_block_reason(p_install uuid) RETURNS text
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE fids uuid[];
BEGIN
 SELECT coalesce(array_agg(fiber_id),ARRAY[]::uuid[]) INTO fids FROM v29_cordis.fibers WHERE install_id=p_install;
 IF EXISTS(SELECT 1 FROM v29_cordis.fibers WHERE fiber_id=ANY(fids) AND want_on) THEN RETURN 'want_on'; END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.episodes WHERE fiber_id=ANY(fids) AND closed_at IS NULL) THEN RETURN 'open_episode'; END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.contributions WHERE fiber_id=ANY(fids) AND released_at IS NULL) THEN RETURN 'contribution'; END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.pins p WHERE p.released_at IS NULL AND (
   p.consumer_fiber_id=ANY(fids)
   OR p.contribution_id IN (SELECT contribution_id FROM v29_cordis.contributions WHERE fiber_id=ANY(fids))
   OR p.consumer_run_id IN (SELECT run_id FROM v29_cordis.runs WHERE owner_fiber_id=ANY(fids)))) THEN
  RETURN 'pin'; END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.runs WHERE owner_fiber_id=ANY(fids) AND ended_at IS NULL) THEN RETURN 'run'; END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.fibers c WHERE c.owner_fiber_id=ANY(fids) AND c.install_id<>p_install
  AND c.disposed_at IS NULL) THEN RETURN 'child_fiber'; END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.installs i WHERE i.owner_fiber_id=ANY(fids) AND i.install_id<>p_install
  AND i.state<>'disposed') THEN RETURN 'child_install'; END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.effects x WHERE x.status IN ('ready','claimed') AND (
   x.fiber_id=ANY(fids)
   OR x.episode_id IN (SELECT episode_id FROM v29_cordis.episodes WHERE fiber_id=ANY(fids))
   OR x.run_id IN (SELECT run_id FROM v29_cordis.runs WHERE owner_fiber_id=ANY(fids)))) THEN
  RETURN 'live_effect'; END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.effects x WHERE x.kind='host_io' AND (
   x.fiber_id=ANY(fids)
   OR x.episode_id IN (SELECT episode_id FROM v29_cordis.episodes WHERE fiber_id=ANY(fids))
   OR x.run_id IN (SELECT run_id FROM v29_cordis.runs WHERE owner_fiber_id=ANY(fids)))) THEN
  RETURN 'host_io'; END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.dispose_preflight(p_payload jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
BEGIN
 IF NOT EXISTS(SELECT 1 FROM v29_cordis.installs WHERE install_id=(p_payload->>'install_id')::uuid) THEN
  RETURN jsonb_build_object('code','not_found_or_denied','reason','dispose_install');
 END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.dispose_subtree(p_install uuid)
RETURNS TABLE(id uuid,install_id uuid,depth int)
LANGUAGE sql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 WITH RECURSIVE t(id,install_id,depth) AS (
  SELECT f.fiber_id,f.install_id,0 FROM v29_cordis.fibers f WHERE f.install_id=p_install
  UNION ALL
  SELECT c.fiber_id,c.install_id,t.depth+1 FROM v29_cordis.fibers c JOIN t ON c.owner_fiber_id=t.id
 ) SELECT * FROM t
$$;
CREATE FUNCTION v29_cordis.empty_success() RETURNS jsonb
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT jsonb_build_object('domain','[]'::jsonb,'receipt',jsonb_build_object('status','succeeded'),
  'events','[]'::jsonb,'successors','[]'::jsonb)
$$;
CREATE FUNCTION v29_cordis.event_payload_valid(p_kind text,p_payload jsonb) RETURNS boolean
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
  ELSE false END,false)
$$;
CREATE FUNCTION v29_cordis.event_policy() RETURNS jsonb
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT jsonb_build_object('listeners',16,'created',16,'cascade',16,'depth',4, 'modes',jsonb_build_array('emit','parallel','serial','bail','waterfall'))
$$;
CREATE FUNCTION v29_cordis.failure_v1(p_control bigint,p_episode uuid,p_phase text,p_code text,p_reason text,p_key text) RETURNS jsonb
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
BEGIN
 IF p_control IS NULL OR p_control<0 OR p_episode IS NULL OR p_key IS NULL OR length(p_key) NOT BETWEEN 1 AND 128 THEN
  RAISE EXCEPTION 'failure v1 is not exact' USING ERRCODE='22023'; END IF;
 IF NOT coalesce(((p_phase='p2' AND p_code='provide_conflict' AND p_reason='address_conflict')
   OR (p_phase='p2' AND p_code='registration_stale' AND p_reason='contract_drift')
   OR (p_phase='p3' AND p_code='registration_stale' AND p_reason='contract_drift')
   OR (p_phase='p3' AND p_code='provider_unavailable' AND p_reason='check_failed')
   OR (p_phase='p4' AND p_code='registration_stale' AND p_reason='totality_failed')),false) THEN
  RAISE EXCEPTION 'failure v1 is not exact' USING ERRCODE='22023'; END IF;
 RETURN jsonb_build_object('v',1,'control_seq',to_jsonb(p_control),'episode_id',to_jsonb(p_episode),
  'phase',p_phase,'code',p_code,'reason',p_reason,'key',p_key);
END $$;
CREATE FUNCTION v29_cordis.failure_v1_valid(p_failure jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
BEGIN
 IF NOT coalesce(v29_cordis.exact_keys(p_failure,ARRAY['v','control_seq','episode_id','phase','code','reason','key']),false)
  OR p_failure->'v' IS DISTINCT FROM '1'::jsonb
  OR NOT v29_cordis.json_int(p_failure->'control_seq',0,9223372036854775807)
  OR NOT v29_cordis.json_uuid(p_failure->'episode_id')
  OR NOT v29_cordis.json_text(p_failure->'phase')
  OR NOT v29_cordis.json_text(p_failure->'code')
  OR NOT v29_cordis.json_text(p_failure->'reason')
  OR NOT v29_cordis.json_text(p_failure->'key') THEN RETURN false; END IF;
 RETURN (p_failure->>'phase',p_failure->>'code',p_failure->>'reason') IN (
  ('p2','provide_conflict','address_conflict'),('p2','registration_stale','contract_drift'),
  ('p3','registration_stale','contract_drift'),('p3','provider_unavailable','check_failed'),
  ('p4','registration_stale','totality_failed'));
END $$;
CREATE FUNCTION v29_cordis.fiber_chain(p_fiber uuid) RETURNS TABLE(
 depth int,fiber_id uuid,owner_id uuid,install_id uuid,scope_id uuid,
 dispose_requested_at timestamptz,disposed_at timestamptz,retire_started_at timestamptz,
 cycle boolean,overflow boolean)
LANGUAGE sql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 WITH RECURSIVE a(depth,fiber_id,owner_id,install_id,scope_id,dispose_requested_at,disposed_at,
  retire_started_at,path,cycle,overflow) AS (
  SELECT 0,f.fiber_id,f.owner_fiber_id,f.install_id,f.scope_id,f.dispose_requested_at,f.disposed_at,
   f.retire_started_at,ARRAY[f.fiber_id],false,false
   FROM v29_cordis.fibers f WHERE f.fiber_id=p_fiber
  UNION ALL
  SELECT a.depth+1,f.fiber_id,f.owner_fiber_id,f.install_id,f.scope_id,f.dispose_requested_at,f.disposed_at,
   f.retire_started_at,a.path||f.fiber_id,f.fiber_id=ANY(a.path),
   (a.depth+1>=512 AND NOT f.fiber_id=ANY(a.path))
   FROM a JOIN v29_cordis.fibers f ON f.fiber_id=a.owner_id
   WHERE NOT a.cycle AND NOT a.overflow AND a.depth<512)
 SELECT a.depth,a.fiber_id,a.owner_id,a.install_id,a.scope_id,a.dispose_requested_at,
  a.disposed_at,a.retire_started_at,a.cycle,a.overflow FROM a
$$;
CREATE FUNCTION v29_cordis.fiber_in_install_subtree(p_fiber uuid,p_install uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT EXISTS(SELECT 1 FROM v29_cordis.fiber_chain(p_fiber) c
  WHERE NOT c.cycle AND NOT c.overflow AND c.install_id=p_install)
$$;
CREATE FUNCTION v29_cordis.guard_contribution_release() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
BEGIN
 IF EXISTS(SELECT 1 FROM v29_cordis.contributions c JOIN v29_cordis.pins p ON p.contribution_id=c.contribution_id
   WHERE c.contribution_id=NEW.contribution_id AND c.released_at IS NOT NULL AND p.released_at IS NULL) THEN
  RAISE EXCEPTION 'released contribution has live pin' USING ERRCODE='23514';
 END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.guard_current_episode() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE fiber uuid; target uuid; closed timestamptz;
BEGIN
  IF TG_TABLE_NAME='fibers' THEN
    fiber:=NEW.fiber_id;
    SELECT f.current_episode_id INTO target FROM v29_cordis.fibers f WHERE f.fiber_id=fiber;
    IF target IS NULL THEN RETURN NEW; END IF;
    SELECT e.closed_at INTO closed FROM v29_cordis.episodes e
      WHERE e.episode_id=target AND e.fiber_id=fiber;
    IF NOT FOUND OR closed IS NOT NULL THEN
      RAISE EXCEPTION 'current episode must be open and belong to fiber' USING ERRCODE='23514';
    END IF;
  ELSE
    fiber:=NEW.fiber_id; target:=NEW.episode_id;
    SELECT e.closed_at INTO closed FROM v29_cordis.episodes e WHERE e.episode_id=target;
    IF closed IS NULL THEN RETURN NEW; END IF;
    IF EXISTS (SELECT 1 FROM v29_cordis.fibers f WHERE f.fiber_id=fiber AND f.current_episode_id=target) THEN
      RAISE EXCEPTION 'current episode must remain open' USING ERRCODE='23514';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE FUNCTION v29_cordis.guard_failure() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE fact jsonb;
BEGIN
 SELECT failure INTO fact FROM v29_cordis.fibers WHERE fiber_id=NEW.fiber_id;
 IF fact IS NOT NULL AND NOT coalesce(v29_cordis.failure_v1_valid(fact),false) THEN
  RAISE EXCEPTION 'failure must be exact v1' USING ERRCODE='23514'; END IF;
 IF fact IS NOT NULL AND NOT EXISTS(
  SELECT 1 FROM v29_cordis.episodes e WHERE e.episode_id=(fact->>'episode_id')::uuid AND e.fiber_id=NEW.fiber_id
   AND e.iterator->'control_seq'=fact->'control_seq') THEN
  RAISE EXCEPTION 'failure must identify its frozen episode generation' USING ERRCODE='23514';
 END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.guard_fiber_graph() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE roots int; has_cycle boolean; too_deep boolean; elements bigint;
BEGIN
 SELECT count(*) INTO roots FROM v29_cordis.fibers WHERE owner_fiber_id IS NULL;
 IF roots>1 THEN RAISE EXCEPTION 'fiber graph multiple roots' USING ERRCODE='23514'; END IF;
 SELECT (SELECT count(*) FROM v29_cordis.fibers)
       +(SELECT count(*) FROM v29_cordis.pins)
       +(SELECT count(*) FROM v29_cordis.runs) INTO elements;
 IF elements>262144 THEN
  RAISE EXCEPTION 'fiber graph validation limit' USING ERRCODE='23514';
 END IF;
 WITH RECURSIVE edges(child,parent) AS (
   SELECT f.fiber_id,f.owner_fiber_id FROM v29_cordis.fibers f
    WHERE f.owner_fiber_id IS NOT NULL AND f.disposed_at IS NULL
   UNION
   SELECT p.consumer_fiber_id,c.fiber_id FROM v29_cordis.pins p
    JOIN v29_cordis.contributions c ON c.contribution_id=p.contribution_id
    JOIN v29_cordis.fibers cf ON cf.fiber_id=p.consumer_fiber_id AND cf.disposed_at IS NULL
    JOIN v29_cordis.fibers pf ON pf.fiber_id=c.fiber_id AND pf.disposed_at IS NULL
    WHERE p.released_at IS NULL AND p.consumer_fiber_id IS NOT NULL
   UNION
   SELECT r.owner_fiber_id,c.fiber_id FROM v29_cordis.pins p
    JOIN v29_cordis.runs r ON r.run_id=p.consumer_run_id
    JOIN v29_cordis.fibers rf ON rf.fiber_id=r.owner_fiber_id AND rf.disposed_at IS NULL
    JOIN v29_cordis.contributions c ON c.contribution_id=p.contribution_id
    JOIN v29_cordis.fibers pf ON pf.fiber_id=c.fiber_id AND pf.disposed_at IS NULL
    WHERE p.released_at IS NULL AND p.consumer_run_id IS NOT NULL
 ), reach(root,node,depth) AS (
   SELECT f.fiber_id,f.fiber_id,0 FROM v29_cordis.fibers f
   UNION
   SELECT r.root,e.parent,r.depth+1
    FROM reach r JOIN edges e ON e.child=r.node
    WHERE r.depth<512
 )
 SELECT coalesce(bool_or(root=node AND depth>0),false),
        coalesce(max(depth)>=512,false)
  INTO has_cycle,too_deep FROM reach;
 IF has_cycle THEN RAISE EXCEPTION 'fiber graph cycle' USING ERRCODE='23514'; END IF;
 IF too_deep THEN
  RAISE EXCEPTION 'fiber graph validation limit' USING ERRCODE='23514';
 END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.guard_immutable() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
BEGIN
  IF TG_TABLE_NAME='installs' THEN
    IF ROW(NEW.install_id,NEW.scope_id,NEW.owner_fiber_id,NEW.owner_episode_id,NEW.identity,
           NEW.version,NEW.manifest,NEW.artifact_bytes_digest,NEW.contracts,NEW.policy_ref,NEW.overlay)
       IS DISTINCT FROM
       ROW(OLD.install_id,OLD.scope_id,OLD.owner_fiber_id,OLD.owner_episode_id,OLD.identity,
           OLD.version,OLD.manifest,OLD.artifact_bytes_digest,OLD.contracts,OLD.policy_ref,OLD.overlay) THEN
      RAISE EXCEPTION 'install declaration is immutable' USING ERRCODE='55000';
    END IF;
  ELSIF TG_TABLE_NAME='fibers' THEN
    IF ROW(NEW.fiber_id,NEW.install_id,NEW.owner_fiber_id,NEW.owner_episode_id,NEW.scope_id)
       IS DISTINCT FROM ROW(OLD.fiber_id,OLD.install_id,OLD.owner_fiber_id,OLD.owner_episode_id,OLD.scope_id) THEN
      RAISE EXCEPTION 'fiber identity is immutable' USING ERRCODE='55000';
    END IF;
    IF OLD.failure IS NOT NULL AND NEW.failure IS NULL THEN
      RAISE EXCEPTION 'failure history cannot be cleared' USING ERRCODE='55000';
    END IF;
    IF NEW.control_seq < OLD.control_seq THEN
      RAISE EXCEPTION 'fiber control sequence cannot decrease' USING ERRCODE='23514';
    END IF;
    IF (OLD.dispose_requested_at IS NOT NULL AND NEW.dispose_requested_at IS DISTINCT FROM OLD.dispose_requested_at)
       OR (OLD.disposed_at IS NOT NULL AND NEW.disposed_at IS DISTINCT FROM OLD.disposed_at) THEN
      RAISE EXCEPTION 'fiber disposal tombstone cannot change' USING ERRCODE='55000';
    END IF;
  ELSIF TG_TABLE_NAME='episodes' THEN
    IF ROW(NEW.episode_id,NEW.fiber_id,NEW.epoch) IS DISTINCT FROM ROW(OLD.episode_id,OLD.fiber_id,OLD.epoch) THEN
      RAISE EXCEPTION 'episode identity is immutable' USING ERRCODE='55000';
    END IF;
    IF OLD.closed_at IS NOT NULL AND NEW.closed_at IS DISTINCT FROM OLD.closed_at THEN
      RAISE EXCEPTION 'episode close tombstone cannot change' USING ERRCODE='55000';
    END IF;
    IF (OLD.state='closing'
       AND NOT (NEW.state='closed' AND OLD.closed_at IS NULL AND NEW.closed_at IS NOT NULL)
       AND (NEW.state IS DISTINCT FROM OLD.state OR NEW.outcome IS DISTINCT FROM OLD.outcome
         OR NEW.iterator IS DISTINCT FROM OLD.iterator))
       OR (OLD.state='closing' AND (NEW.outcome IS DISTINCT FROM OLD.outcome
         OR NEW.iterator IS DISTINCT FROM OLD.iterator))
       OR (OLD.state='active' AND NEW.state='reloading')
       OR (OLD.closed_at IS NOT NULL AND ROW(NEW.state,NEW.outcome,NEW.iterator)
         IS DISTINCT FROM ROW(OLD.state,OLD.outcome,OLD.iterator)) THEN
      RAISE EXCEPTION 'episode lifecycle cannot reopen or rewrite closing facts' USING ERRCODE='55000';
    END IF;
    IF NEW.committed_view IS DISTINCT FROM OLD.committed_view THEN
      RAISE EXCEPTION 'episode committed view is immutable' USING ERRCODE='55000';
    END IF;
  ELSIF TG_TABLE_NAME='contributions' THEN
    IF ROW(NEW.contribution_id,NEW.fiber_id,NEW.episode_id,NEW.seq,NEW.kind,NEW.realm,NEW.key,
           NEW.descriptor,NEW.prev_contribution_id,NEW.inverse,NEW.contract_version)
       IS DISTINCT FROM
       ROW(OLD.contribution_id,OLD.fiber_id,OLD.episode_id,OLD.seq,OLD.kind,OLD.realm,OLD.key,
           OLD.descriptor,OLD.prev_contribution_id,OLD.inverse,OLD.contract_version) THEN
      RAISE EXCEPTION 'contribution identity and inverse are immutable' USING ERRCODE='55000';
    END IF;
    IF (OLD.withdrawn_at IS NOT NULL AND NEW.withdrawn_at IS DISTINCT FROM OLD.withdrawn_at)
       OR (OLD.released_at IS NOT NULL AND NEW.released_at IS DISTINCT FROM OLD.released_at) THEN
      RAISE EXCEPTION 'contribution tombstone cannot change' USING ERRCODE='55000';
    END IF;
  ELSIF TG_TABLE_NAME='runs' THEN
    IF ROW(NEW.run_id,NEW.owner_fiber_id,NEW.owner_episode_id,NEW.scope_id,NEW.parent_run_id,NEW.spawn_key)
       IS DISTINCT FROM ROW(OLD.run_id,OLD.owner_fiber_id,OLD.owner_episode_id,OLD.scope_id,OLD.parent_run_id,OLD.spawn_key) THEN
      RAISE EXCEPTION 'run identity and ownership are immutable' USING ERRCODE='55000';
    END IF;
    IF OLD.ended_at IS NOT NULL AND NEW.ended_at IS DISTINCT FROM OLD.ended_at THEN
      RAISE EXCEPTION 'run end tombstone cannot change' USING ERRCODE='55000';
    END IF;
  ELSIF TG_TABLE_NAME='pins' THEN
    IF ROW(NEW.pin_id,NEW.consumer_fiber_id,NEW.consumer_episode_id,NEW.consumer_run_id,NEW.key,
           NEW.contribution_id,NEW.provider_epoch,NEW.created_at)
       IS DISTINCT FROM ROW(OLD.pin_id,OLD.consumer_fiber_id,OLD.consumer_episode_id,OLD.consumer_run_id,OLD.key,
           OLD.contribution_id,OLD.provider_epoch,OLD.created_at) THEN
      RAISE EXCEPTION 'pin identity and provider epoch are immutable' USING ERRCODE='55000';
    END IF;
    IF OLD.released_at IS NOT NULL AND NEW.released_at IS DISTINCT FROM OLD.released_at THEN
      RAISE EXCEPTION 'pin release tombstone cannot change' USING ERRCODE='55000';
    END IF;
  ELSIF TG_TABLE_NAME='effects' THEN
    IF ROW(NEW.effect_id,NEW.parent_effect_id,NEW.ordinal,NEW.fiber_id,NEW.episode_id,NEW.run_id,
           NEW.kind,NEW.input,NEW.request_actor)
       IS DISTINCT FROM
       ROW(OLD.effect_id,OLD.parent_effect_id,OLD.ordinal,OLD.fiber_id,OLD.episode_id,OLD.run_id,
           OLD.kind,OLD.input,OLD.request_actor) THEN
      RAISE EXCEPTION 'effect identity and input are immutable' USING ERRCODE='55000';
    END IF;
    -- A terminal receipt is durable: no reopen and no outcome/settlement replacement (plan 3.13).
    -- Check it before the non-terminal monotonic rule so every terminal attempt/fence edit is 55000.
    IF OLD.status IN ('succeeded','failed','unknown','cancelled') THEN
      IF NEW.status IS DISTINCT FROM OLD.status OR NEW.outcome IS DISTINCT FROM OLD.outcome
        OR NEW.settled_at IS DISTINCT FROM OLD.settled_at
        OR NEW.attempt IS DISTINCT FROM OLD.attempt OR NEW.fence IS DISTINCT FROM OLD.fence
        OR NEW.claim_owner IS DISTINCT FROM OLD.claim_owner
        OR NEW.lease_until IS DISTINCT FROM OLD.lease_until THEN
        RAISE EXCEPTION 'terminal effect receipt is immutable' USING ERRCODE='55000';
      END IF;
    ELSEIF NEW.attempt < OLD.attempt OR NEW.fence < OLD.fence THEN
      RAISE EXCEPTION 'effect attempt and fence cannot decrease' USING ERRCODE='23514';
    END IF;
  ELSIF TG_TABLE_NAME='scopes' THEN
    IF NEW.scope_id IS DISTINCT FROM OLD.scope_id OR NEW.parent_scope_id IS DISTINCT FROM OLD.parent_scope_id THEN
      RAISE EXCEPTION 'scope identity and parent are immutable' USING ERRCODE='55000';
    END IF;
    IF NEW.realm_overrides IS DISTINCT FROM OLD.realm_overrides
     OR NEW.intercept IS DISTINCT FROM OLD.intercept THEN
      RAISE EXCEPTION 'scope routing rules are immutable' USING ERRCODE='55000';
    END IF;
    IF OLD.closed_at IS NOT NULL AND NEW.closed_at IS DISTINCT FROM OLD.closed_at THEN
      RAISE EXCEPTION 'scope close tombstone cannot change' USING ERRCODE='55000';
    END IF;
  ELSIF TG_TABLE_NAME='requests' THEN
    RAISE EXCEPTION 'request receipt is immutable' USING ERRCODE='55000';
  END IF;
  RETURN NEW;
END $$;
CREATE FUNCTION v29_cordis.guard_pin_epoch() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE actual_epoch int; final_pin v29_cordis.pins%ROWTYPE; contribution_released timestamptz;
BEGIN
  SELECT * INTO final_pin FROM v29_cordis.pins WHERE pin_id=NEW.pin_id;
  IF NOT FOUND THEN RETURN NEW; END IF;
  SELECT e.epoch,c.released_at INTO actual_epoch,contribution_released
    FROM v29_cordis.contributions c JOIN v29_cordis.episodes e
      ON e.fiber_id=c.fiber_id AND e.episode_id=c.episode_id
    WHERE c.contribution_id=final_pin.contribution_id;
  IF NOT FOUND OR actual_epoch IS DISTINCT FROM final_pin.provider_epoch THEN
    RAISE EXCEPTION 'pin provider epoch mismatch' USING ERRCODE='23514';
  END IF;
  IF final_pin.released_at IS NULL AND contribution_released IS NOT NULL THEN
    RAISE EXCEPTION 'live pin cannot reference released contribution' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
CREATE FUNCTION v29_cordis.guard_scope_tree() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE has_cycle boolean;
BEGIN
  IF NEW.parent_scope_id IS NULL THEN RETURN NEW; END IF;
  IF NEW.parent_scope_id=NEW.scope_id THEN
    RAISE EXCEPTION 'scope parent cycle' USING ERRCODE='23514';
  END IF;
  WITH RECURSIVE ancestors(id,path,cycle) AS (
    SELECT s.scope_id,ARRAY[s.scope_id],false FROM v29_cordis.scopes s WHERE s.scope_id=NEW.parent_scope_id
    UNION ALL
    SELECT p.scope_id,a.path||p.scope_id,p.scope_id=ANY(a.path)
      FROM ancestors a JOIN v29_cordis.scopes s ON s.scope_id=a.id
      JOIN v29_cordis.scopes p ON p.scope_id=s.parent_scope_id
      WHERE NOT a.cycle
  ) SELECT coalesce(bool_or(id=NEW.scope_id OR cycle),false) INTO has_cycle FROM ancestors;
  IF has_cycle THEN RAISE EXCEPTION 'scope parent cycle' USING ERRCODE='23514'; END IF;
  RETURN NEW;
END $$;
CREATE FUNCTION v29_cordis.install_command_seed(p_payload jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE result jsonb:='[]'; item jsonb; v_scope jsonb:=p_payload->'scope'; v_owner jsonb:=p_payload->'owner';
 v_scope_id uuid; v_owner_ep uuid; v_install uuid; inst v29_cordis.installs%ROWTYPE;
BEGIN
 -- A reuse payload has no scope object: seed the immutable declaration and every
 -- current/former instance so admission's sibling drain check is locked and rechecked.
 IF p_payload ? 'mode' THEN
  IF v29_cordis.json_uuid(p_payload->'install_id') THEN
   v_install:=(p_payload->>'install_id')::uuid;
   result:=result||jsonb_build_array(jsonb_build_object('t','installs','id',v_install::text));
   SELECT * INTO inst FROM v29_cordis.installs WHERE install_id=v_install;
   IF FOUND THEN
    result:=result||jsonb_build_array(jsonb_build_object('t','scopes','id',inst.scope_id::text));
    IF inst.owner_fiber_id IS NOT NULL THEN
     result:=result||jsonb_build_array(jsonb_build_object('t','fibers','id',inst.owner_fiber_id::text),
      jsonb_build_object('t','episodes','id',inst.owner_episode_id::text));
     FOR item IN SELECT jsonb_build_object('t','contributions','id',c.contribution_id)
      FROM v29_cordis.contributions c WHERE c.episode_id=inst.owner_episode_id LOOP
      result:=result||jsonb_build_array(item);
     END LOOP;
    END IF;
    FOR item IN SELECT jsonb_build_object('t','fibers','id',f.fiber_id)
     FROM v29_cordis.fibers f WHERE f.install_id=v_install LOOP
     result:=result||jsonb_build_array(item);
    END LOOP;
   END IF;
   RETURN (SELECT coalesce(jsonb_agg(x ORDER BY x->>'t',x->>'id'),'[]')
    FROM (SELECT DISTINCT value x FROM jsonb_array_elements(result)) s);
  END IF;
  RETURN '[]';
 END IF;
 IF jsonb_typeof(p_payload)<>'object' OR jsonb_typeof(v_scope)<>'object' THEN RETURN '[]'; END IF;
 IF v29_cordis.json_uuid(v_scope->'id') THEN
  v_scope_id:=(v_scope->>'id')::uuid;
  IF v_scope->>'mode'='existing' THEN
   result:=result||jsonb_build_array(jsonb_build_object('t','scopes','id',v_scope_id::text));
  ELSIF v_scope->>'mode'='child' AND v29_cordis.json_uuid(v_scope->'parent_id') THEN
   result:=result||jsonb_build_array(jsonb_build_object('t','scopes','id',v_scope->>'parent_id'));
  END IF;
  IF v29_cordis.json_text(p_payload->'identity') AND v29_cordis.json_text(p_payload->'version') THEN
   FOR item IN SELECT jsonb_build_object('t','installs','id',i.install_id)
    FROM v29_cordis.installs i WHERE i.scope_id=v_scope_id
     AND i.identity=p_payload->>'identity' AND i.version=p_payload->>'version' LOOP
    result:=result||jsonb_build_array(item);
   END LOOP;
  END IF;
 END IF;
 IF jsonb_typeof(v_owner)='object' THEN
  IF v29_cordis.json_uuid(v_owner->'fiber_id') THEN
   result:=result||jsonb_build_array(jsonb_build_object('t','fibers','id',v_owner->>'fiber_id'));
  END IF;
  IF v29_cordis.json_uuid(v_owner->'episode_id') THEN
   v_owner_ep:=(v_owner->>'episode_id')::uuid;
   result:=result||jsonb_build_array(jsonb_build_object('t','episodes','id',v_owner_ep::text));
   FOR item IN SELECT jsonb_build_object('t','contributions','id',c.contribution_id)
    FROM v29_cordis.contributions c WHERE c.episode_id=v_owner_ep LOOP
    result:=result||jsonb_build_array(item);
   END LOOP;
  END IF;
 ELSE
  FOR item IN SELECT jsonb_build_object('t','fibers','id',f.fiber_id)
   FROM v29_cordis.fibers f WHERE f.owner_fiber_id IS NULL LOOP
   result:=result||jsonb_build_array(item);
  END LOOP;
 END IF;
 RETURN (SELECT coalesce(jsonb_agg(x ORDER BY x->>'t',x->>'id'),'[]')
  FROM (SELECT DISTINCT value x FROM jsonb_array_elements(result)) s);
END $$;
CREATE FUNCTION v29_cordis.install_delta(p_payload jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE v_scope jsonb:=p_payload->'scope'; v_owner jsonb:=p_payload->'owner';
 v_scope_id uuid:=(v_scope->>'id')::uuid; v_install uuid:=(p_payload->>'install_id')::uuid;
 v_fiber uuid:=(p_payload->>'fiber_id')::uuid; v_owner_fiber uuid; v_owner_ep uuid;
 v_ep v29_cordis.episodes%ROWTYPE; v_seq bigint; v_next int; v_child uuid; v_created boolean;
 v_domain jsonb:='[]'; v_event jsonb; inst v29_cordis.installs%ROWTYPE;
BEGIN
 v_created:=v_scope->>'mode'<>'existing';
 IF p_payload ? 'mode' THEN
  SELECT * INTO inst FROM v29_cordis.installs WHERE install_id=v_install;
  v_owner_fiber:=inst.owner_fiber_id; v_owner_ep:=inst.owner_episode_id;
  SELECT * INTO v_ep FROM v29_cordis.episodes WHERE episode_id=v_owner_ep AND fiber_id=v_owner_fiber;
  v_next:=(v_ep.iterator->>'next_index')::int;
  SELECT coalesce(max(seq),-1)::bigint+1 INTO v_seq FROM v29_cordis.contributions
   WHERE fiber_id=v_owner_fiber AND episode_id=v_owner_ep;
  v_child:=gen_random_uuid();
  v_domain:=jsonb_build_array(
   jsonb_build_object('op','fiber_create','id',v_fiber,'install_id',v_install,
    'owner_id',to_jsonb(v_owner_fiber),'owner_episode_id',to_jsonb(v_owner_ep),
    'scope_id',inst.scope_id),
   jsonb_build_object('op','contribution_append','id',v_child,'fiber_id',v_owner_fiber,
    'episode_id',v_owner_ep,'seq',v_seq,'kind','child','realm','null'::jsonb,'key','null'::jsonb,
    'descriptor',jsonb_build_object('child_fiber_id',to_jsonb(v_fiber)),
    'prev_contribution_id','null'::jsonb,'inverse',jsonb_build_object('op','dispose_child'),
    'contract_version','1'),
   jsonb_build_object('op','episode_progress','episode_id',v_owner_ep,'next_index',v_next,
    'registered_through',v_seq));
  v_event:=jsonb_build_object('entity_type','install','entity_id',to_jsonb(v_install),
   'event_kind','install_reused','payload',jsonb_build_object('scope_id',to_jsonb(inst.scope_id),
    'fiber_id',to_jsonb(v_fiber),'owner_fiber_id',to_jsonb(v_owner_fiber),
    'owner_episode_id',to_jsonb(v_owner_ep),'child_contribution_id',to_jsonb(v_child)));
  RETURN jsonb_build_object('domain',v_domain,'receipt',jsonb_build_object('status','succeeded'),
   'events',jsonb_build_array(v_event),'successors','[]'::jsonb);
 END IF;
 IF v_created THEN
  v_domain:=v_domain||jsonb_build_array(jsonb_build_object('op','scope_create','id',v_scope_id,
   'parent_id',CASE WHEN v_scope->>'mode'='child' THEN v_scope->'parent_id' ELSE 'null'::jsonb END,
   'realm_overrides',v_scope->'realm_overrides')
   ||CASE WHEN v_scope ? 'intercept' AND v_scope->'intercept'<>'{}'::jsonb
     THEN jsonb_build_object('intercept',v_scope->'intercept') ELSE '{}'::jsonb END);
 END IF;
 IF v_owner<>'null'::jsonb THEN
  v_owner_fiber:=(v_owner->>'fiber_id')::uuid; v_owner_ep:=(v_owner->>'episode_id')::uuid;
 ELSE
  v_owner_fiber:=NULL; v_owner_ep:=NULL;
 END IF;
 v_domain:=v_domain||jsonb_build_array(jsonb_build_object('op','install_create',
  'id',v_install,'scope_id',v_scope_id,
  'owner_fiber_id',CASE WHEN v_owner='null'::jsonb THEN 'null'::jsonb ELSE to_jsonb(v_owner_fiber) END,
  'owner_episode_id',CASE WHEN v_owner='null'::jsonb THEN 'null'::jsonb ELSE to_jsonb(v_owner_ep) END,
  'identity',p_payload->>'identity','version',p_payload->>'version',
  'manifest',p_payload->'manifest','artifact_digest',p_payload->>'artifact_digest',
  'artifact_kind',p_payload->>'artifact_kind','contracts',p_payload->'contracts','policy_ref',p_payload->'policy_ref','overlay',p_payload->'overlay'));
 v_domain:=v_domain||jsonb_build_array(jsonb_build_object('op','fiber_create',
  'id',v_fiber,'install_id',v_install,
  'owner_id',CASE WHEN v_owner='null'::jsonb THEN 'null'::jsonb ELSE to_jsonb(v_owner_fiber) END,
  'owner_episode_id',CASE WHEN v_owner='null'::jsonb THEN 'null'::jsonb ELSE to_jsonb(v_owner_ep) END,
  'scope_id',v_scope_id));
 IF v_owner<>'null'::jsonb THEN
  SELECT * INTO v_ep FROM v29_cordis.episodes WHERE episode_id=v_owner_ep AND fiber_id=v_owner_fiber;
  v_next:=(v_ep.iterator->>'next_index')::int;
  SELECT coalesce(max(seq),-1)::bigint+1 INTO v_seq FROM v29_cordis.contributions
   WHERE fiber_id=v_owner_fiber AND episode_id=v_owner_ep;
  v_child:=gen_random_uuid();
  v_domain:=v_domain||jsonb_build_array(jsonb_build_object('op','contribution_append',
   'id',v_child,'fiber_id',v_owner_fiber,'episode_id',v_owner_ep,'seq',v_seq,'kind','child',
   'realm','null'::jsonb,'key','null'::jsonb,
   'descriptor',jsonb_build_object('child_fiber_id',to_jsonb(v_fiber)),
   'prev_contribution_id','null'::jsonb,'inverse',jsonb_build_object('op','dispose_child'),
   'contract_version','1'));
  v_domain:=v_domain||jsonb_build_array(jsonb_build_object('op','episode_progress',
   'episode_id',v_owner_ep,'next_index',v_next,'registered_through',v_seq));
 ELSE
  v_child:=NULL;
 END IF;
 v_event:=jsonb_build_object('entity_type','install','entity_id',to_jsonb(v_install),
  'event_kind','install_created','payload',jsonb_build_object('scope_id',to_jsonb(v_scope_id),
   'scope_created',v_created,'fiber_id',to_jsonb(v_fiber),
   'owner_fiber_id',CASE WHEN v_owner='null'::jsonb THEN 'null'::jsonb ELSE to_jsonb(v_owner_fiber) END,
   'owner_episode_id',CASE WHEN v_owner='null'::jsonb THEN 'null'::jsonb ELSE to_jsonb(v_owner_ep) END,
   'child_contribution_id',CASE WHEN v_child IS NULL THEN 'null'::jsonb ELSE to_jsonb(v_child) END));
 RETURN jsonb_build_object('domain',v_domain,'receipt',jsonb_build_object('status','succeeded'),
  'events',jsonb_build_array(v_event),'successors','[]'::jsonb);
END $$;
CREATE FUNCTION v29_cordis.install_references(p_payload jsonb) RETURNS text
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE s jsonb:=p_payload->'scope'; o jsonb:=p_payload->'owner'; inst v29_cordis.installs%ROWTYPE;
BEGIN
 IF p_payload ? 'mode' THEN
  SELECT * INTO inst FROM v29_cordis.installs WHERE install_id=(p_payload->>'install_id')::uuid;
  IF NOT FOUND THEN RETURN 'install_reuse_install'; END IF;
  IF NOT EXISTS(SELECT 1 FROM v29_cordis.scopes WHERE scope_id=inst.scope_id) THEN
   RETURN 'install_reuse_scope'; END IF;
  IF NOT EXISTS(SELECT 1 FROM v29_cordis.fibers WHERE fiber_id=inst.owner_fiber_id) THEN
   RETURN 'install_reuse_owner'; END IF;
  IF EXISTS(SELECT 1 FROM v29_cordis.fibers WHERE fiber_id=(p_payload->>'fiber_id')::uuid) THEN
   RETURN 'fiber_id'; END IF;
  RETURN NULL;
 END IF;
 IF s->>'mode'='existing' AND NOT EXISTS(SELECT 1 FROM v29_cordis.scopes WHERE scope_id=(s->>'id')::uuid) THEN RETURN 'install_scope'; END IF;
 IF s->>'mode'='child' AND NOT EXISTS(SELECT 1 FROM v29_cordis.scopes WHERE scope_id=(s->>'parent_id')::uuid) THEN RETURN 'install_parent'; END IF;
 IF jsonb_typeof(o)='object' THEN
  IF NOT EXISTS(SELECT 1 FROM v29_cordis.fibers f JOIN v29_cordis.episodes e ON e.fiber_id=f.fiber_id
   WHERE f.fiber_id=(o->>'fiber_id')::uuid AND e.episode_id=(o->>'episode_id')::uuid) THEN RETURN 'install_owner'; END IF;
 END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.json_bool(p_value jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce(jsonb_typeof(p_value)='boolean',false)
$$;
CREATE FUNCTION v29_cordis.json_key(p_value jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT CASE WHEN jsonb_typeof(p_value)='string'
  THEN length(p_value#>>'{}') BETWEEN 1 AND 256 ELSE false END
$$;
CREATE FUNCTION v29_cordis.json_text_map(p_value jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce(jsonb_typeof(p_value)='object' AND NOT EXISTS(
  SELECT 1 FROM jsonb_each(p_value) e
   WHERE jsonb_typeof(e.value)<>'string' OR length(e.value#>>'{}') NOT BETWEEN 1 AND 128),false)
$$;
CREATE FUNCTION v29_cordis.lifecycle_step(p_effect_id uuid,p_outcome jsonb,p_closure jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
BEGIN
 -- Selector tag only. advance and interpret_command do not call this function.
 RETURN jsonb_build_object('tag','idle');
END $$;
CREATE FUNCTION v29_cordis.lineage_fault(p_fiber uuid) RETURNS text
LANGUAGE sql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT CASE WHEN bool_or(c.cycle) THEN 'cycle'
  WHEN bool_or(c.overflow) THEN 'closure_overflow' END
 FROM v29_cordis.fiber_chain(p_fiber) c
$$;
CREATE FUNCTION v29_cordis.listener_available(p_facts jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce((p_facts->>'found')::boolean,false) AND NOT (p_facts->>'released')::boolean
  AND NOT (p_facts->>'episode_closed')::boolean AND NOT (p_facts->>'fiber_disposed')::boolean
  AND NOT (p_facts->>'fiber_retire')::boolean AND NOT (p_facts->>'fiber_dispose')::boolean
  AND p_facts->>'install_state'='installed' AND p_facts->>'episode_state'='active'
  AND (p_facts->>'fiber_current')=(p_facts->>'episode_id') AND (p_facts->>'want_on')::boolean
$$;
CREATE FUNCTION v29_cordis.listener_contract(p_desc jsonb,p_contracts jsonb) RETURNS jsonb
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT CASE WHEN p_desc->'exec'->>'type'='in_db' THEN jsonb_build_object('contract_version','in_db_v1',
   'handler_digest',encode(sha256(convert_to(v29_cordis.canonical_json(p_desc->'exec'),'UTF8')),'hex'))
  WHEN p_desc->'exec'->>'type'='host' AND p_contracts ? 'listener_call' THEN
   jsonb_build_object('contract_version',p_contracts->'listener_call'->>'contract_version', 'handler_digest',p_contracts->'listener_call'->>'handler_digest') END
$$;
CREATE FUNCTION v29_cordis.listener_exec(p_exec jsonb,p_params jsonb,p_acc jsonb) RETURNS jsonb
LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,v29_cordis,pg_temp
BEGIN ATOMIC
 SELECT CASE
  WHEN p_exec->>'type'<>'in_db' THEN jsonb_build_object('ok',false,'error',jsonb_build_object('code','invalid_exec'))
  WHEN p_exec->>'op'='const' THEN jsonb_build_object('ok',true,'value',p_exec->'value')
  WHEN p_exec->>'op'='acc' THEN jsonb_build_object('ok',true,'value',p_acc)
  WHEN p_exec->>'op'='append' THEN CASE WHEN jsonb_typeof(p_acc)='array'
   THEN jsonb_build_object('ok',true,'value',p_acc||jsonb_build_array(p_exec->'value'))
   ELSE jsonb_build_object('ok',false,'error',jsonb_build_object('code','invalid_acc')) END
  WHEN p_exec->>'op'='fail' THEN jsonb_build_object('ok',false,'error',jsonb_build_object('code',p_exec->>'code'))
  ELSE jsonb_build_object('ok',false,'error',jsonb_build_object('code','invalid_exec')) END; END;
CREATE FUNCTION v29_cordis.listener_exec_valid(p_exec jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce(CASE p_exec->>'type'
  WHEN 'in_db' THEN CASE p_exec->>'op'
   WHEN 'const' THEN v29_cordis.exact_keys(p_exec,ARRAY['type','op','value'])
   WHEN 'acc' THEN v29_cordis.exact_keys(p_exec,ARRAY['type','op'])
   WHEN 'append' THEN v29_cordis.exact_keys(p_exec,ARRAY['type','op','value'])
   WHEN 'fail' THEN v29_cordis.exact_keys(p_exec,ARRAY['type','op','code'])
    AND v29_cordis.json_text(p_exec->'code')
   ELSE false END
  WHEN 'host' THEN v29_cordis.exact_keys(p_exec,ARRAY['type','capability'])
   AND p_exec->>'capability'='listener_call'
  ELSE false END,false)
$$;
CREATE FUNCTION v29_cordis.listener_facts(p_contribution uuid) RETURNS jsonb
LANGUAGE sql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT jsonb_build_object('found',true,'contribution_id',c.contribution_id,'fiber_id',c.fiber_id, 'episode_id',c.episode_id,'epoch',e.epoch,'seq',c.seq,'descriptor',c.descriptor,
  'descriptor_digest',encode(sha256(convert_to(v29_cordis.canonical_json(c.descriptor),'UTF8')),'hex'),
  'contract_version',c.contract_version,'withdrawn',c.withdrawn_at IS NOT NULL, 'released',c.released_at IS NOT NULL,'episode_closed',e.closed_at IS NOT NULL,
  'episode_state',e.state,'fiber_current',f.current_episode_id,'want_on',f.want_on,
  'fiber_disposed',f.disposed_at IS NOT NULL,'fiber_retire',f.retire_started_at IS NOT NULL,
  'fiber_dispose',f.dispose_requested_at IS NOT NULL,'install_state',i.state,'contracts',i.contracts)
 FROM v29_cordis.contributions c JOIN v29_cordis.episodes e ON e.episode_id=c.episode_id
 JOIN v29_cordis.fibers f ON f.fiber_id=c.fiber_id JOIN v29_cordis.installs i ON i.install_id=f.install_id
 WHERE c.contribution_id=p_contribution
$$;
CREATE FUNCTION v29_cordis.lock_closure(p_targets jsonb) RETURNS boolean
LANGUAGE plpgsql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE target record; parent uuid; seen uuid[]; depth int; ordered jsonb:='[]'; item jsonb; got uuid; v_pk text;
BEGIN
 FOR item IN SELECT value FROM jsonb_array_elements(p_targets) LOOP
  depth:=0;
  IF item->>'t' IS NULL OR item->>'t'<>ALL(ARRAY['scopes','runs','effects','installs','fibers','episodes','contributions','pins']) THEN
   RETURN false;
  END IF;
  IF item->>'t'='scopes' THEN
   parent:=(item->>'id')::uuid; seen:=ARRAY[]::uuid[];
   WHILE parent IS NOT NULL LOOP
    IF parent=ANY(seen) OR cardinality(seen)>=512 THEN RETURN false; END IF;
    seen:=array_append(seen,parent); depth:=depth+1;
    SELECT s.parent_scope_id INTO parent FROM v29_cordis.scopes s WHERE s.scope_id=parent;
    IF NOT FOUND THEN RETURN false; END IF;
   END LOOP;
  END IF;
  ordered:=ordered||jsonb_build_array(item||jsonb_build_object('depth',depth));
 END LOOP;
 FOR target IN SELECT x->>'t' AS t,(x->>'id')::uuid AS id FROM jsonb_array_elements(ordered) x
  ORDER BY array_position(ARRAY['scopes','runs','effects','installs','fibers','episodes','contributions','pins'],x->>'t'),
           (x->>'depth')::int,(x->>'id')::uuid LOOP
  CASE target.t
   WHEN 'scopes' THEN v_pk:='scope_id';
   WHEN 'runs' THEN v_pk:='run_id';
   WHEN 'effects' THEN v_pk:='effect_id';
   WHEN 'installs' THEN v_pk:='install_id';
   WHEN 'fibers' THEN v_pk:='fiber_id';
   WHEN 'episodes' THEN v_pk:='episode_id';
   WHEN 'contributions' THEN v_pk:='contribution_id';
   WHEN 'pins' THEN v_pk:='pin_id';
  END CASE;
  EXECUTE format('SELECT %I FROM v29_cordis.%I WHERE %I=$1 FOR UPDATE',v_pk,target.t,v_pk) INTO got USING target.id;
  IF got IS NULL THEN RETURN false; END IF;
 END LOOP;
 RETURN true;
END $$;
CREATE FUNCTION v29_cordis.model_receipt_valid(p_class text,p_body jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp
BEGIN ATOMIC
 SELECT coalesce(CASE p_class
  WHEN 'success' THEN v29_cordis.exact_keys(p_body,ARRAY['kind','result'])
   AND p_body->>'kind'='model_call'
   AND coalesce(v29_cordis.exact_keys(p_body->'result',ARRAY['text','tool_calls','interaction','final','usage']),false)
   AND jsonb_typeof(p_body->'result'->'text')='string'
   AND jsonb_typeof(p_body->'result'->'interaction')='null'
   AND jsonb_typeof(p_body->'result'->'final')='boolean'
   AND jsonb_typeof(p_body->'result'->'tool_calls')='array'
   AND jsonb_array_length(p_body->'result'->'tool_calls')<=16
   AND (p_body->'result'->'final'<>'true'::jsonb OR jsonb_array_length(p_body->'result'->'tool_calls')=0)
   AND (p_body->'result'->'usage'='null'::jsonb OR (jsonb_typeof(p_body->'result'->'usage')='object'
    AND NOT EXISTS(SELECT 1 FROM jsonb_each(p_body->'result'->'usage') u
     WHERE jsonb_typeof(u.value)<>'number' OR (u.value#>>'{}')!~'^(0|[1-9][0-9]*)$')))
   AND NOT EXISTS(SELECT 1 FROM jsonb_array_elements(p_body->'result'->'tool_calls') x
    WHERE NOT coalesce(v29_cordis.exact_keys(x,ARRAY['call_id','key','args']),false)
     OR NOT v29_cordis.json_text(x->'call_id') OR NOT v29_cordis.json_text(x->'key')
     OR jsonb_typeof(x->'args')<>'object')
   AND (SELECT count(*)=count(DISTINCT x->>'key') AND count(*)=count(DISTINCT x->>'call_id')
    FROM jsonb_array_elements(p_body->'result'->'tool_calls') x)
  WHEN 'failure' THEN v29_cordis.exact_keys(p_body,ARRAY['kind','error'])
   AND p_body->>'kind'='model_call' AND jsonb_typeof(p_body->'error')='object'
   AND ((p_body->'error') ? 'code') AND ((p_body->'error')-ARRAY['code','detail']='{}'::jsonb)
   AND v29_cordis.json_text(p_body->'error'->'code')
   AND (NOT ((p_body->'error') ? 'detail') OR jsonb_typeof(p_body->'error'->'detail')='object')
  ELSE false END,false);
END;
CREATE FUNCTION v29_cordis.owner_shape_valid(p_owner jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce(p_owner='null'::jsonb OR (
  v29_cordis.exact_keys(p_owner,ARRAY['fiber_id','episode_id'])
  AND v29_cordis.json_uuid(p_owner->'fiber_id')
  AND v29_cordis.json_uuid(p_owner->'episode_id')),false)
$$;
CREATE FUNCTION v29_cordis.pin_readable(p_pin uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 -- B5.3 teardown read: frozen pin tuple is verified against the authoritative
 -- provider contribution; a withdrawn (but not released) provider remains readable.
 SELECT EXISTS(SELECT 1 FROM v29_cordis.pins p
  JOIN v29_cordis.contributions c ON c.contribution_id=p.contribution_id
  JOIN v29_cordis.episodes e ON e.episode_id=c.episode_id AND e.fiber_id=c.fiber_id
  WHERE p.pin_id=p_pin AND p.released_at IS NULL AND c.released_at IS NULL
    AND e.epoch=p.provider_epoch
    AND p.provider_fiber_id=c.fiber_id AND p.provider_episode_id=c.episode_id
    AND p.contract_digest=c.contract_digest AND p.frozen_descriptor=c.descriptor)
$$;
CREATE FUNCTION v29_cordis.reconcile_payload_valid(p_payload jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce(v29_cordis.exact_keys(p_payload,ARRAY['fiber_id','action','expected_control_seq'])
  AND v29_cordis.json_uuid(p_payload->'fiber_id')
  AND jsonb_typeof(p_payload->'action')='string'
  AND p_payload->>'action' IN ('on','advance','off','retry','ensure')
  AND v29_cordis.json_int(p_payload->'expected_control_seq',0,9223372036854775807),false)
$$;
CREATE FUNCTION v29_cordis.reconcile_preflight(p_payload jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
BEGIN
 IF NOT EXISTS(SELECT 1 FROM v29_cordis.fibers WHERE fiber_id=(p_payload->>'fiber_id')::uuid) THEN
  RETURN jsonb_build_object('code','not_found_or_denied','reason','reconcile_fiber');
 END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.reconcile_slot_open(p_fiber uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT EXISTS(SELECT 1 FROM v29_cordis.effects WHERE fiber_id=p_fiber AND kind='command_reconcile'
  AND status IN ('ready','claimed'))
$$;
CREATE FUNCTION v29_cordis.reconcile_successor(p_fiber uuid,p_seq bigint) RETURNS jsonb
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT jsonb_build_array(jsonb_build_object('ordinal',0,'kind','command_reconcile','input',
  jsonb_build_object('fiber_id',to_jsonb(p_fiber),'action','advance','expected_control_seq',to_jsonb(p_seq))))
$$;
CREATE FUNCTION v29_cordis.reject_append_only_change() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
BEGIN
  RAISE EXCEPTION '% is append-only',TG_TABLE_NAME USING ERRCODE='55000';
END $$;
CREATE FUNCTION v29_cordis.require_key(p_item jsonb) RETURNS text
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT CASE WHEN jsonb_typeof(p_item)='string' THEN p_item#>>'{}'
  WHEN jsonb_typeof(p_item)='object' THEN p_item->>'key' END
$$;
CREATE FUNCTION v29_cordis.run_bindings_valid(p_bindings jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce(jsonb_array_length(p_bindings) BETWEEN 1 AND 32
  AND (SELECT count(*) FROM jsonb_array_elements(p_bindings) b WHERE b->>'capability'='model_call')=1
  AND NOT EXISTS(SELECT 1 FROM jsonb_array_elements(p_bindings) b WHERE b->'contract' IS NULL
   OR b->>'capability' NOT IN ('model_call','tool_call')),false)
$$;
CREATE FUNCTION v29_cordis.run_id_for(p_effect uuid) RETURNS uuid
LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT substr(encode(sha256(convert_to('run:'||p_effect::text,'UTF8')),'hex'),1,32)::uuid
$$;
CREATE FUNCTION v29_cordis.run_pin_id_for(p_run uuid,p_key text) RETURNS uuid
LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT substr(encode(sha256(convert_to('run-pin:'||p_run::text||':'||p_key,'UTF8')),'hex'),1,32)::uuid
$$;
CREATE FUNCTION v29_cordis.run_pin_release_delta(p_run uuid) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE r v29_cordis.runs%ROWTYPE; pins jsonb;
BEGIN
 -- Trusted terminal run facts only: caller proves owner/episode alignment.
 SELECT * INTO r FROM v29_cordis.runs WHERE run_id=p_run;
 IF NOT FOUND OR r.ended_at IS NULL THEN RETURN '[]'::jsonb; END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.effects x WHERE x.run_id=p_run
  AND (x.kind='host_io' OR x.status IN ('ready','claimed','unknown'))) THEN
  RETURN '[]'::jsonb; END IF;
 SELECT coalesce(jsonb_agg(pin_id ORDER BY key,pin_id),'[]'::jsonb) INTO pins FROM (
  SELECT pin_id,key FROM v29_cordis.pins WHERE consumer_run_id=p_run AND released_at IS NULL
  ORDER BY key,pin_id LIMIT 32) q;
 RETURN pins;
END $$;
CREATE FUNCTION v29_cordis.run_policy() RETURNS jsonb
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT jsonb_build_object('v',1,'max_steps',64,'max_state_bytes',65536,
  'max_tool_calls',16,'max_successors',16,'max_run_pins',32)
$$;
CREATE FUNCTION v29_cordis.run_progress(p_run uuid,p_eff uuid,p_kind text,p_step int,p_budget int,
 p_phase text,p_sealed boolean,p_reason text) RETURNS jsonb
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT jsonb_build_object('entity_type','run','entity_id',to_jsonb(p_run),'event_kind','run_progress',
  'payload',jsonb_build_object('run_id',to_jsonb(p_run),'effect_id',to_jsonb(p_eff),
   'effect_kind',p_kind,'step',p_step,'remaining_steps',p_budget,'phase',p_phase,
   'sealed',p_sealed,'reason',CASE WHEN p_reason IS NULL THEN 'null'::jsonb ELSE to_jsonb(p_reason) END))
$$;
CREATE FUNCTION v29_cordis.run_refused(p_eff uuid,p_reason text) RETURNS jsonb
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT jsonb_build_object('entity_type','run','entity_id',to_jsonb(p_eff),'event_kind','run_refused',
  'payload',jsonb_build_object('run_id','null'::jsonb,'effect_id',to_jsonb(p_eff),'reason',p_reason))
$$;
CREATE FUNCTION v29_cordis.run_seal_result(p_body jsonb,p_intent jsonb) RETURNS jsonb
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT jsonb_build_object('v',1,'reason',p_intent->>'reason',
  'output',CASE p_intent->>'reason' WHEN 'final' THEN p_body->'result'
   WHEN 'model_failed' THEN p_body->'error' ELSE '{}'::jsonb END,
  'dropped_tool_calls',(p_intent->>'dropped_tool_calls')::int)
$$;
CREATE FUNCTION v29_cordis.run_state_valid(p_state jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce(v29_cordis.exact_keys(p_state,ARRAY['v','origin','step','phase','batch','final'])
  AND p_state->'v'='1'::jsonb AND v29_cordis.json_uuid(p_state->'origin')
  AND v29_cordis.json_int(p_state->'step',0,64)
  AND p_state->>'phase' IN ('model','tools','sealed')
  AND jsonb_typeof(p_state->'final')='boolean'
  AND jsonb_typeof(p_state->'batch')='array' AND jsonb_array_length(p_state->'batch')<=16
  AND NOT EXISTS(SELECT 1 FROM jsonb_array_elements(p_state->'batch') x
   WHERE NOT coalesce(v29_cordis.exact_keys(x,ARRAY['ordinal','key','call_id']),false)
    OR NOT v29_cordis.json_int(x->'ordinal',0,15)
    OR NOT v29_cordis.json_text(x->'key') OR NOT v29_cordis.json_text(x->'call_id'))
  AND (SELECT count(*)=count(DISTINCT x->>'ordinal') AND count(*)=count(DISTINCT x->>'key')
   AND count(*)=count(DISTINCT x->>'call_id') FROM jsonb_array_elements(p_state->'batch') x)
  AND octet_length(p_state::text)<=(v29_cordis.run_policy()->>'max_state_bytes')::int
  AND (p_state->>'phase'<>'model' OR p_state->'batch'='[]'::jsonb)
  AND (p_state->>'phase'<>'sealed' OR p_state->'batch'='[]'::jsonb)
  AND (p_state->'final'<>'true'::jsonb OR p_state->>'phase'='sealed'),false)
$$;
CREATE FUNCTION v29_cordis.scope_intercept_valid(p_intercept jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE rule jsonb; seen text[]:=ARRAY[]::text[]; k text;
BEGIN
 IF p_intercept IS NULL THEN RETURN false; END IF;
 IF p_intercept='{}'::jsonb THEN RETURN true; END IF;
 IF NOT coalesce(v29_cordis.exact_keys(p_intercept,ARRAY['v','rules']),false)
  OR p_intercept->'v' IS DISTINCT FROM '1'::jsonb
  OR jsonb_typeof(p_intercept->'rules')<>'array'
  OR jsonb_array_length(p_intercept->'rules') NOT BETWEEN 1 AND 16 THEN RETURN false; END IF;
 FOR rule IN SELECT value FROM jsonb_array_elements(p_intercept->'rules') LOOP
  IF NOT v29_cordis.json_text(rule->'realm') OR NOT v29_cordis.json_text(rule->'key') THEN RETURN false; END IF;
  k:=(rule->>'realm')||'/'||(rule->>'key');
  IF k=ANY(seen) THEN RETURN false; END IF;
  seen:=array_append(seen,k);
  IF rule->>'action'='reject' THEN
   IF NOT coalesce(v29_cordis.exact_keys(rule,ARRAY['realm','key','action']),false) THEN RETURN false; END IF;
  ELSIF rule->>'action'='replace' THEN
   IF NOT coalesce(v29_cordis.exact_keys(rule,ARRAY['realm','key','action','descriptor',
     'descriptor_digest','contract_version']),false)
    OR jsonb_typeof(rule->'descriptor')<>'object'
    OR NOT v29_cordis.json_text(rule->'descriptor'->'capability')
    OR NOT v29_cordis.json_text(rule->'contract_version')
    OR NOT v29_cordis.json_hex64(rule->'descriptor_digest')
    OR v29_cordis.descriptor_depth(rule->'descriptor')>4
    OR (rule->>'descriptor_digest')<>encode(sha256(convert_to(
      v29_cordis.canonical_json(rule->'descriptor'),'UTF8')),'hex') THEN RETURN false; END IF;
  ELSE RETURN false; END IF;
 END LOOP;
 RETURN true;
END $$;
CREATE FUNCTION v29_cordis.scope_lineage_open(p_scope uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 WITH RECURSIVE a(id,parent_id,closed_at,depth,path,cycle) AS (
  SELECT s.scope_id,s.parent_scope_id,s.closed_at,0,ARRAY[s.scope_id],false FROM v29_cordis.scopes s WHERE s.scope_id=p_scope
  UNION ALL
  SELECT s.scope_id,s.parent_scope_id,s.closed_at,a.depth+1,a.path||s.scope_id,s.scope_id=ANY(a.path)
   FROM a JOIN v29_cordis.scopes s ON s.scope_id=a.parent_id
   WHERE NOT a.cycle AND a.depth<512)
 SELECT coalesce(count(*)>0 AND NOT bool_or(cycle OR closed_at IS NOT NULL)
  AND max(depth)<512,false) FROM a
$$;
CREATE FUNCTION v29_cordis.scope_live_fault(p_scope uuid) RETURNS text
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE node uuid:=p_scope; seen uuid[]:=ARRAY[]::uuid[]; s v29_cordis.scopes%ROWTYPE;
BEGIN
 WHILE node IS NOT NULL LOOP
  IF node=ANY(seen) THEN RETURN 'cycle'; END IF;
  IF cardinality(seen)=512 THEN RETURN 'closure_overflow'; END IF;
  seen:=array_append(seen,node);
  SELECT * INTO s FROM v29_cordis.scopes WHERE scope_id=node;
  IF NOT FOUND OR s.closed_at IS NOT NULL THEN RETURN 'scope'; END IF;
  IF NOT v29_cordis.scope_intercept_valid(s.intercept) THEN RETURN 'intercept'; END IF;
  node:=s.parent_scope_id;
 END LOOP;
 IF cardinality(seen)=0 THEN RETURN 'scope'; END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.scope_shape_valid(p_scope jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce(
  jsonb_typeof(p_scope)='object'
  AND jsonb_typeof(p_scope->'mode')='string'
  AND v29_cordis.json_uuid(p_scope->'id')
  AND CASE p_scope->>'mode'
   WHEN 'existing' THEN v29_cordis.exact_keys(p_scope,ARRAY['mode','id'])
   WHEN 'root' THEN
    (v29_cordis.exact_keys(p_scope,ARRAY['mode','id','realm_overrides'])
     AND v29_cordis.json_text_map(p_scope->'realm_overrides'))
    OR (v29_cordis.exact_keys(p_scope,ARRAY['mode','id','realm_overrides','intercept'])
     AND v29_cordis.json_text_map(p_scope->'realm_overrides')
     AND v29_cordis.scope_intercept_valid(p_scope->'intercept'))
   WHEN 'child' THEN
    (v29_cordis.exact_keys(p_scope,ARRAY['mode','id','parent_id','realm_overrides'])
     AND v29_cordis.json_uuid(p_scope->'parent_id')
     AND v29_cordis.json_text_map(p_scope->'realm_overrides'))
    OR (v29_cordis.exact_keys(p_scope,ARRAY['mode','id','parent_id','realm_overrides','intercept'])
     AND v29_cordis.json_uuid(p_scope->'parent_id')
     AND v29_cordis.json_text_map(p_scope->'realm_overrides')
     AND v29_cordis.scope_intercept_valid(p_scope->'intercept'))
   ELSE false END,false)
$$;
CREATE FUNCTION v29_cordis.service_realm(p_scope uuid,p_key text) RETURNS text
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE v_n int; v_bad boolean; v_realm text;
BEGIN
 IF p_key IS NULL OR length(p_key) NOT BETWEEN 1 AND 128 THEN RETURN NULL; END IF;
 WITH RECURSIVE a(id,parent_id,realm_overrides,closed_at,depth,path,cycle) AS (
  SELECT s.scope_id,s.parent_scope_id,s.realm_overrides,s.closed_at,0,ARRAY[s.scope_id],false
   FROM v29_cordis.scopes s WHERE s.scope_id=p_scope
  UNION ALL
  SELECT s.scope_id,s.parent_scope_id,s.realm_overrides,s.closed_at,a.depth+1,a.path||s.scope_id,s.scope_id=ANY(a.path)
   FROM a JOIN v29_cordis.scopes s ON s.scope_id=a.parent_id WHERE NOT a.cycle AND a.depth<512)
 SELECT count(*), coalesce(bool_or(cycle OR depth>=512 OR closed_at IS NOT NULL),true),
  (SELECT e.value#>>'{}' FROM a x CROSS JOIN LATERAL jsonb_each(CASE WHEN jsonb_typeof(x.realm_overrides)='object'
    THEN x.realm_overrides ELSE '{}'::jsonb END) e
   WHERE e.key=p_key AND jsonb_typeof(e.value)='string' AND length(e.value#>>'{}') BETWEEN 1 AND 128
   ORDER BY x.depth LIMIT 1)
  INTO v_n,v_bad,v_realm FROM a;
 IF v_n=0 OR v_bad THEN RETURN NULL; END IF;
 RETURN coalesce(v_realm,'root');
END $$;
CREATE FUNCTION v29_cordis.successor_request_key(p_parent uuid,p_ordinal int) RETURNS text
LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT 'cordis/reconcile/'||p_parent::text||'/'||p_ordinal::text
$$;
CREATE FUNCTION v29_cordis.target_refs(p_table text,p_id uuid) RETURNS jsonb
LANGUAGE plpgsql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE rowdata jsonb; result jsonb:='[]'; ref record; v_pk text;
BEGIN
 IF p_table IS NULL OR p_table<>ALL(ARRAY['scopes','runs','effects','installs','fibers','episodes','contributions','pins']) THEN
  RAISE EXCEPTION 'invalid typed target' USING ERRCODE='22023';
 END IF;
 CASE p_table
  WHEN 'scopes' THEN v_pk:='scope_id';
  WHEN 'runs' THEN v_pk:='run_id';
  WHEN 'effects' THEN v_pk:='effect_id';
  WHEN 'installs' THEN v_pk:='install_id';
  WHEN 'fibers' THEN v_pk:='fiber_id';
  WHEN 'episodes' THEN v_pk:='episode_id';
  WHEN 'contributions' THEN v_pk:='contribution_id';
  WHEN 'pins' THEN v_pk:='pin_id';
 END CASE;
 EXECUTE format('SELECT to_jsonb(t) FROM v29_cordis.%I t WHERE %I=$1',p_table,v_pk) INTO rowdata USING p_id;
 IF rowdata IS NULL THEN RETURN NULL; END IF;
 IF p_table='effects' AND rowdata->>'status' IN ('succeeded','failed','unknown','cancelled') THEN
  RETURN '[]'::jsonb; END IF;
 FOR ref IN SELECT * FROM (VALUES
  ('scopes','parent_scope_id','scopes'),
  ('runs','owner_fiber_id','fibers'),('runs','owner_episode_id','episodes'),('runs','scope_id','scopes'),('runs','parent_run_id','runs'),
  ('effects','parent_effect_id','effects'),('effects','fiber_id','fibers'),('effects','episode_id','episodes'),('effects','run_id','runs'),
  ('installs','scope_id','scopes'),('installs','owner_fiber_id','fibers'),('installs','owner_episode_id','episodes'),
  ('fibers','install_id','installs'),('fibers','owner_fiber_id','fibers'),('fibers','owner_episode_id','episodes'),('fibers','scope_id','scopes'),('fibers','current_episode_id','episodes'),
  ('episodes','fiber_id','fibers'),
  ('contributions','fiber_id','fibers'),('contributions','episode_id','episodes'),
  ('pins','consumer_fiber_id','fibers'),('pins','consumer_episode_id','episodes'),('pins','consumer_run_id','runs'),('pins','contribution_id','contributions')
 ) AS refs(src,col,dst) WHERE src=p_table LOOP
  IF rowdata->>ref.col IS NOT NULL THEN
   result:=result||jsonb_build_array(jsonb_build_object('t',ref.dst,'id',rowdata->>ref.col));
  END IF;
 END LOOP;
 RETURN result;
END $$;
CREATE FUNCTION v29_cordis.tool_receipt_valid(p_class text,p_body jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp
BEGIN ATOMIC
 SELECT coalesce(v29_cordis.exact_keys(p_body,ARRAY['kind','result'])
  AND p_body->>'kind'='tool_call'
  AND coalesce(v29_cordis.exact_keys(p_body->'result',ARRAY['status','output','usage']),false)
  AND p_body->'result'->>'status'=CASE p_class WHEN 'success' THEN 'ok' WHEN 'failure' THEN 'error' END
  AND jsonb_typeof(p_body->'result'->'output')='object'
  AND (p_body->'result'->'usage'='null'::jsonb
   OR (v29_cordis.exact_keys(p_body->'result'->'usage',ARRAY['wall_ms'])
    AND v29_cordis.json_int(p_body->'result'->'usage'->'wall_ms',0,9223372036854775807))),false);
END;
CREATE FUNCTION v29_cordis.unknown_body_valid(p_kind text,p_body jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce(v29_cordis.exact_keys(p_body,ARRAY['kind']),false)
  AND p_body->>'kind' IS NOT DISTINCT FROM p_kind
$$;
CREATE FUNCTION v29_cordis.unknown_delta() RETURNS jsonb
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT jsonb_build_object('domain','[]'::jsonb,'receipt',jsonb_build_object('status','unknown'),
  'events','[]'::jsonb,'successors','[]'::jsonb)
$$;
CREATE FUNCTION v29_cordis.withdraw_ids(p_fiber uuid,p_episode uuid) RETURNS jsonb
LANGUAGE sql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce(jsonb_agg(contribution_id ORDER BY contribution_id::text),'[]'::jsonb) FROM v29_cordis.contributions
  WHERE fiber_id=p_fiber AND episode_id=p_episode AND kind IN ('service','cell','listener')
   AND withdrawn_at IS NULL AND released_at IS NULL
$$;
CREATE FUNCTION v29_cordis.branch_raise(p_ep v29_cordis.episodes,p_phase text,p_code text,p_reason text,p_key text,p_retire boolean) RETURNS jsonb
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT jsonb_build_object('kind','raise','outcome','error','reason','failure','phase',p_phase,
  'failure_code',p_code,'failure_reason',p_reason,'key',p_key,'episode_id',to_jsonb(p_ep.episode_id),
  'epoch',to_jsonb(p_ep.epoch),'control_seq',to_jsonb((p_ep.iterator->>'control_seq')::bigint),
  'retire',p_retire,'withdraw_ids','[]'::jsonb,
  'failure',v29_cordis.failure_v1((p_ep.iterator->>'control_seq')::bigint,p_ep.episode_id,p_phase,p_code,p_reason,p_key))
$$;
CREATE FUNCTION v29_cordis.check_policy_ok(p_policy jsonb,p_descriptor jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE v jsonb:=p_descriptor; part text;
BEGIN
 IF p_policy='null'::jsonb THEN RETURN true; END IF;
 IF NOT coalesce(v29_cordis.check_policy_valid(p_policy),false) OR jsonb_typeof(p_descriptor)<>'object' THEN
  RETURN false;
 END IF;
 FOR part IN SELECT value FROM jsonb_array_elements_text(p_policy->'path') LOOP
  IF jsonb_typeof(v)<>'object' OR NOT (v ? part) THEN RETURN false; END IF;
  v:=v->part;
 END LOOP;
 RETURN v=p_policy->'value';
END $$;
CREATE FUNCTION v29_cordis.continuation_state(p_effect_id uuid,p_principal uuid,p_body jsonb) RETURNS jsonb
LANGUAGE plpgsql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE e v29_cordis.effects%ROWTYPE; par v29_cordis.effects%ROWTYPE; f v29_cordis.fibers%ROWTYPE;
 ep v29_cordis.episodes%ROWTYPE; k text; m text[]; pid uuid; ord int;
BEGIN
 k:=p_body->>'request_key';
 m:=regexp_match(k,'^cordis/reconcile/([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})/([0-9]{1,2})$');
 IF m IS NULL THEN RETURN jsonb_build_object('code','invalid_args','reason','reserved_key_shape'); END IF;
 pid:=m[1]::uuid; ord:=m[2]::int;
 IF k<>v29_cordis.successor_request_key(pid,ord) OR ord NOT BETWEEN 0 AND 15 THEN
  RETURN jsonb_build_object('code','invalid_args','reason','reserved_key_shape');
 END IF;
 SELECT * INTO e FROM v29_cordis.effects WHERE effect_id=p_effect_id FOR UPDATE;
 IF NOT FOUND THEN RETURN jsonb_build_object('code','not_found_or_denied','reason','continuation_absent'); END IF;
 IF e.kind<>'command_reconcile' OR e.status<>'ready' OR e.parent_effect_id IS DISTINCT FROM pid
  OR e.ordinal IS DISTINCT FROM ord OR e.request_actor IS DISTINCT FROM session_user
  OR e.attempt<>0 OR e.fence<>0 OR e.outcome IS NOT NULL OR e.settled_at IS NOT NULL
  OR e.claim_owner IS NOT NULL OR e.lease_until IS NOT NULL OR e.input IS DISTINCT FROM p_body->'payload'
  OR p_principal IS DISTINCT FROM v29_cordis.principal_id(e.request_actor) THEN
  RETURN jsonb_build_object('code','effect_id_conflict','reason','continuation_identity');
 END IF;
 SELECT * INTO par FROM v29_cordis.effects WHERE effect_id=pid;
 IF NOT FOUND OR par.status<>'succeeded' OR par.request_actor IS DISTINCT FROM e.request_actor THEN
  RETURN jsonb_build_object('code','effect_id_conflict','reason','continuation_parent');
 END IF;
 IF par.kind='command_reconcile' THEN
  IF par.fiber_id IS DISTINCT FROM e.fiber_id THEN
   RETURN jsonb_build_object('code','effect_id_conflict','reason','continuation_parent'); END IF;
 ELSIF par.kind='command_dispose' THEN
  -- A dispose parent may only have its own ordinal-0 successor, inside its sealed
  -- owner subtree, and the parent receipt must name this exact effect.
  IF ord<>0 OR NOT v29_cordis.json_uuid(par.input->'install_id')
   OR NOT v29_cordis.fiber_in_install_subtree(e.fiber_id,(par.input->>'install_id')::uuid)
   OR NOT EXISTS(SELECT 1 FROM v29_cordis.installs WHERE install_id=(par.input->>'install_id')::uuid
     AND state IN ('dispose_pending','disposed'))
   OR NOT EXISTS(SELECT 1 FROM v29_cordis.requests rq WHERE rq.effect_id=pid
     AND rq.response_envelope->'emitted' @> jsonb_build_array(e.effect_id::text)) THEN
   RETURN jsonb_build_object('code','effect_id_conflict','reason','continuation_parent'); END IF;
 ELSE
  RETURN jsonb_build_object('code','effect_id_conflict','reason','continuation_parent');
 END IF;
 SELECT * INTO f FROM v29_cordis.fibers WHERE fiber_id=e.fiber_id;
 IF NOT FOUND OR e.input->>'fiber_id' IS DISTINCT FROM f.fiber_id::text THEN
  RETURN jsonb_build_object('code','effect_id_conflict','reason','continuation_binding');
 END IF;
 IF e.episode_id IS NULL THEN
  IF f.current_episode_id IS NOT NULL THEN RETURN jsonb_build_object('code','effect_id_conflict','reason','continuation_binding'); END IF;
 ELSE
  SELECT * INTO ep FROM v29_cordis.episodes WHERE episode_id=e.episode_id AND fiber_id=f.fiber_id;
  IF NOT FOUND OR ep.closed_at IS NOT NULL OR f.current_episode_id IS DISTINCT FROM ep.episode_id THEN
   RETURN jsonb_build_object('code','effect_id_conflict','reason','continuation_binding'); END IF;
 END IF;
 -- Identity stayed above. control_seq, want_on and legal active/closing are not identity failures.
 IF (e.input->>'expected_control_seq')::bigint<>f.control_seq THEN
  RETURN jsonb_build_object('class','control','reason','generation');
 END IF;
 IF NOT f.want_on THEN
  RETURN jsonb_build_object('class','control','reason','target');
 END IF;
 IF f.current_episode_id IS NULL THEN
  IF EXISTS(SELECT 1 FROM v29_cordis.episodes WHERE fiber_id=f.fiber_id AND closed_at IS NULL) THEN
   RETURN jsonb_build_object('class','control','reason','phase'); END IF;
 ELSIF ep.state<>'reloading' THEN
  RETURN jsonb_build_object('class','control','reason','phase');
 END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.contracts_valid(p_contracts jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce(jsonb_typeof(p_contracts)='object' AND NOT EXISTS(
  SELECT 1 FROM jsonb_each(p_contracts) c
   WHERE length(c.key) NOT BETWEEN 1 AND 128
    OR NOT coalesce(v29_cordis.exact_keys(c.value,ARRAY['contract_version','handler_digest','replay']),false)
    OR NOT v29_cordis.json_text(c.value->'contract_version')
    OR NOT v29_cordis.json_hex64(c.value->'handler_digest')
    OR NOT coalesce(v29_cordis.exact_keys(c.value->'replay',ARRAY['repeat','concurrent']),false)
    OR NOT v29_cordis.json_bool(c.value->'replay'->'repeat')
    OR NOT v29_cordis.json_bool(c.value->'replay'->'concurrent')),false)
$$;
CREATE FUNCTION v29_cordis.discover_closure(p_seed jsonb) RETURNS jsonb
LANGUAGE plpgsql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE targets jsonb:='[]'; todo jsonb:=p_seed; item jsonb; refs jsonb; i int:=0;
BEGIN
 WHILE i<jsonb_array_length(todo) LOOP
  item:=todo->i; i:=i+1;
  IF targets @> jsonb_build_array(item) THEN CONTINUE; END IF;
  IF jsonb_array_length(targets)=512 THEN RETURN NULL; END IF;
  targets:=targets||jsonb_build_array(item);
  refs:=v29_cordis.target_refs(item->>'t',(item->>'id')::uuid);
  IF refs IS NULL THEN RETURN NULL; END IF;
  todo:=todo||refs;
 END LOOP;
 RETURN (SELECT coalesce(jsonb_agg(x ORDER BY x->>'t',x->>'id'),'[]') FROM jsonb_array_elements(targets) x);
END $$;
CREATE FUNCTION v29_cordis.dispose_ancestor_sealed(p_fiber uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 WITH c AS (SELECT * FROM v29_cordis.fiber_chain(p_fiber))
 SELECT CASE WHEN p_fiber IS NULL THEN false
  WHEN NOT EXISTS(SELECT 1 FROM c) THEN true
  ELSE coalesce(bool_or(c.cycle OR c.overflow
   OR c.dispose_requested_at IS NOT NULL OR c.disposed_at IS NOT NULL
   OR i.state IN ('dispose_pending','disposed')),false) END
 FROM c LEFT JOIN v29_cordis.installs i ON i.install_id=c.install_id
$$;
CREATE FUNCTION v29_cordis.dispose_fiber_next(p_install uuid,p_fiber uuid) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE f v29_cordis.fibers%ROWTYPE; ep v29_cordis.episodes%ROWTYPE; child uuid;
BEGIN
 SELECT * INTO f FROM v29_cordis.fibers WHERE fiber_id=p_fiber;
 IF NOT FOUND OR f.disposed_at IS NOT NULL THEN RETURN jsonb_build_object('kind','none'); END IF;
 child:=CASE WHEN f.install_id<>p_install THEN f.install_id ELSE NULL END;
 IF v29_cordis.reconcile_slot_open(f.fiber_id) THEN
  RETURN jsonb_build_object('kind','wait_slot','fiber_id',f.fiber_id,'child_install_id',child); END IF;
 IF f.current_episode_id IS NOT NULL THEN
  SELECT * INTO ep FROM v29_cordis.episodes WHERE episode_id=f.current_episode_id AND fiber_id=f.fiber_id;
  IF NOT FOUND OR ep.closed_at IS NOT NULL THEN
   RETURN jsonb_build_object('kind','unsupported','reason','episode'); END IF;
  IF f.want_on THEN
   IF f.control_seq=9223372036854775807 THEN
    RETURN jsonb_build_object('kind','budget','reason','control_seq'); END IF;
   RETURN jsonb_build_object('kind','fiber_request','fiber_id',f.fiber_id,'child_install_id',child,
    'control_seq',f.control_seq+1);
  END IF;
  RETURN jsonb_build_object('kind','schedule','fiber_id',f.fiber_id,'child_install_id',child,
   'control_seq',f.control_seq);
 END IF;
 IF f.want_on THEN
  IF f.control_seq=9223372036854775807 THEN
   RETURN jsonb_build_object('kind','budget','reason','control_seq'); END IF;
  RETURN jsonb_build_object('kind','fiber_control','fiber_id',f.fiber_id,'child_install_id',child,
   'control_seq',f.control_seq+1);
 END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.episodes WHERE fiber_id=f.fiber_id AND closed_at IS NULL) THEN
  RETURN jsonb_build_object('kind','unsupported','reason','episode'); END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.contributions WHERE fiber_id=f.fiber_id AND released_at IS NULL) THEN
  RETURN jsonb_build_object('kind','unsupported','reason','contribution'); END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.pins p WHERE p.released_at IS NULL AND (p.consumer_fiber_id=f.fiber_id
  OR p.contribution_id IN (SELECT contribution_id FROM v29_cordis.contributions WHERE fiber_id=f.fiber_id))) THEN
  RETURN jsonb_build_object('kind','deferred','reason','pin'); END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.runs WHERE owner_fiber_id=f.fiber_id AND ended_at IS NULL) THEN
  RETURN jsonb_build_object('kind','deferred','reason','run'); END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.effects WHERE fiber_id=f.fiber_id AND status IN ('ready','claimed')) THEN
  RETURN jsonb_build_object('kind','deferred','reason','effect'); END IF;
 RETURN jsonb_build_object('kind','fiber_finish','fiber_id',f.fiber_id,'child_install_id',child);
END $$;
CREATE FUNCTION v29_cordis.dispose_plan(p_install uuid) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE inst v29_cordis.installs%ROWTYPE; rec record; reason text; first_block jsonb;
BEGIN
 SELECT * INTO inst FROM v29_cordis.installs WHERE install_id=p_install;
 IF NOT FOUND THEN RETURN jsonb_build_object('kind','missing'); END IF;
 IF inst.state='disposed' THEN RETURN jsonb_build_object('kind','terminal'); END IF;
 IF inst.state='installed' THEN RETURN jsonb_build_object('kind','request'); END IF;
 IF inst.state<>'dispose_pending' THEN
  RETURN jsonb_build_object('kind','unsupported','reason','state'); END IF;
 -- Conservatively block the whole sealed subtree on non-disposable external IO or unknown runs.
 IF EXISTS(SELECT 1 FROM v29_cordis.effects x WHERE x.kind='host_io' AND (
  x.fiber_id IN (SELECT id FROM v29_cordis.dispose_subtree(p_install))
  OR x.episode_id IN (SELECT e.episode_id FROM v29_cordis.episodes e
   WHERE e.fiber_id IN (SELECT id FROM v29_cordis.dispose_subtree(p_install)))
  OR x.run_id IN (SELECT r.run_id FROM v29_cordis.runs r
   WHERE r.owner_fiber_id IN (SELECT id FROM v29_cordis.dispose_subtree(p_install))))) THEN
  RETURN jsonb_build_object('kind','unsupported','reason','host_io'); END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.effects x WHERE x.kind<>'host_io' AND x.status='unknown' AND (
  x.fiber_id IN (SELECT id FROM v29_cordis.dispose_subtree(p_install))
  OR x.episode_id IN (SELECT e.episode_id FROM v29_cordis.episodes e
   WHERE e.fiber_id IN (SELECT id FROM v29_cordis.dispose_subtree(p_install)))
  OR x.run_id IN (SELECT r.run_id FROM v29_cordis.runs r
   WHERE r.owner_fiber_id IN (SELECT id FROM v29_cordis.dispose_subtree(p_install))))) THEN
  RETURN jsonb_build_object('kind','blocked_unknown','reason','effect'); END IF;
 -- An unverifiable external inverse is the same terminal debt for the sealed subtree:
 -- no tombstone can be honest while it is unreleased, so block before any progress
 -- write instead of re-scheduling a successor that P6 must reject forever.
 IF EXISTS(SELECT 1 FROM v29_cordis.contributions c WHERE c.released_at IS NULL
  AND c.inverse->>'op'='unknown'
  AND c.fiber_id IN (SELECT id FROM v29_cordis.dispose_subtree(p_install))) THEN
  RETURN jsonb_build_object('kind','blocked_unknown','reason','inverse'); END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.effects x WHERE x.status IN ('ready','claimed')
  AND x.kind<>'command_reconcile' AND (
  x.fiber_id IN (SELECT id FROM v29_cordis.dispose_subtree(p_install))
  OR x.episode_id IN (SELECT e.episode_id FROM v29_cordis.episodes e
   WHERE e.fiber_id IN (SELECT id FROM v29_cordis.dispose_subtree(p_install)))
  OR x.run_id IN (SELECT r.run_id FROM v29_cordis.runs r
   WHERE r.owner_fiber_id IN (SELECT id FROM v29_cordis.dispose_subtree(p_install))))) THEN
  RETURN jsonb_build_object('kind','deferred','reason','effect'); END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.runs r WHERE r.ended_at IS NULL
  AND r.owner_fiber_id IN (SELECT id FROM v29_cordis.dispose_subtree(p_install))) THEN
  RETURN jsonb_build_object('kind','deferred','reason','run'); END IF;
 FOR rec IN
  SELECT t.id FROM v29_cordis.dispose_subtree(p_install) t
  JOIN v29_cordis.fibers f ON f.fiber_id=t.id
  WHERE f.disposed_at IS NULL AND t.depth>0 ORDER BY t.depth DESC,t.id LOOP
  RETURN v29_cordis.dispose_fiber_next(p_install,rec.id);
 END LOOP;
 FOR rec IN
  SELECT i.install_id FROM (SELECT install_id,max(depth) AS depth
   FROM v29_cordis.dispose_subtree(p_install)
   WHERE install_id<>p_install GROUP BY install_id) t
  JOIN v29_cordis.installs i ON i.install_id=t.install_id
  WHERE i.state<>'disposed'
   AND NOT EXISTS(SELECT 1 FROM v29_cordis.fibers f WHERE f.install_id=i.install_id AND f.disposed_at IS NULL)
  ORDER BY t.depth DESC,i.install_id LOOP
  reason:=v29_cordis.dispose_block_reason(rec.install_id);
  IF reason IS NULL THEN
   RETURN jsonb_build_object('kind','child_install_finish','install_id',rec.install_id);
  ELSIF first_block IS NULL THEN
   first_block:=v29_cordis.dispose_block_kind(reason);
  END IF;
 END LOOP;
 IF first_block IS NOT NULL THEN RETURN first_block; END IF;
 FOR rec IN
  SELECT t.id FROM v29_cordis.dispose_subtree(p_install) t
  JOIN v29_cordis.fibers f ON f.fiber_id=t.id
  WHERE f.disposed_at IS NULL AND t.depth=0 ORDER BY t.id LOOP
  RETURN v29_cordis.dispose_fiber_next(p_install,rec.id);
 END LOOP;
 reason:=v29_cordis.dispose_block_reason(p_install);
 IF reason IS NULL THEN RETURN jsonb_build_object('kind','install_finish'); END IF;
 RETURN v29_cordis.dispose_block_kind(reason);
END $$;
CREATE FUNCTION v29_cordis.ensure_emission_missing(p_fiber uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT EXISTS (
  SELECT 1
  FROM (
   SELECT p.effect_id FROM v29_cordis.effects p
    WHERE p.kind='command_reconcile' AND p.status='succeeded' AND p.fiber_id=p_fiber
   UNION
   SELECT p.effect_id FROM v29_cordis.effects p
    JOIN v29_cordis.events ev ON ev.effect_id=p.effect_id
    WHERE p.kind='command_dispose' AND p.status='succeeded'
     AND v29_cordis.json_uuid(p.input->'install_id')
     AND ev.entity_type='install' AND ev.entity_id=(p.input->>'install_id')::uuid
     AND ev.event_kind='install_dispose_progress'
     AND ev.payload->>'phase' IN ('fiber_requested','work_scheduled')
     AND ev.payload->>'fiber_id'=p_fiber::text
     AND ev.payload->'scheduled_targets' @> jsonb_build_array(p_fiber::text)
     AND v29_cordis.fiber_in_install_subtree(p_fiber,(p.input->>'install_id')::uuid)
  ) par
  LEFT JOIN v29_cordis.requests rq ON rq.effect_id=par.effect_id
  WHERE rq.effect_id IS NULL
     OR rq.response_envelope->>'v' IS DISTINCT FROM '1'
     OR rq.response_envelope->>'disposition' IS DISTINCT FROM 'committed'
     OR rq.response_envelope->>'effect_id' IS DISTINCT FROM par.effect_id::text
     OR jsonb_typeof(rq.response_envelope->'emitted') IS DISTINCT FROM 'array'
     OR EXISTS (
      SELECT 1 FROM jsonb_array_elements(
       CASE WHEN jsonb_typeof(rq.response_envelope->'emitted')='array'
        THEN rq.response_envelope->'emitted' ELSE '[]'::jsonb END) x(value)
      WHERE NOT v29_cordis.json_uuid(x.value)
         OR NOT EXISTS (SELECT 1 FROM v29_cordis.effects child
          WHERE child.effect_id=CASE WHEN v29_cordis.json_uuid(x.value)
           THEN (x.value#>>'{}')::uuid END))
 )
$$;
CREATE FUNCTION v29_cordis.fiber_lineage_open(p_fiber uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT CASE WHEN p_fiber IS NULL THEN true ELSE
  coalesce(bool_and(NOT c.cycle AND NOT c.overflow
   AND c.dispose_requested_at IS NULL AND c.disposed_at IS NULL
   AND c.retire_started_at IS NULL
   AND coalesce(i.state='installed',false)
   AND v29_cordis.scope_lineage_open(c.scope_id)),false) END
 FROM v29_cordis.fiber_chain(p_fiber) c
 LEFT JOIN v29_cordis.installs i ON i.install_id=c.install_id
$$;
CREATE FUNCTION v29_cordis.intercept_for(p_scope uuid,p_realm text,p_key text) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE node uuid:=p_scope; seen uuid[]:=ARRAY[]::uuid[]; s v29_cordis.scopes%ROWTYPE; rule jsonb;
BEGIN
 IF p_realm IS NULL OR p_key IS NULL THEN RETURN jsonb_build_object('action','invalid'); END IF;
 WHILE node IS NOT NULL LOOP
  IF node=ANY(seen) OR cardinality(seen)>=512 THEN RETURN jsonb_build_object('action','invalid'); END IF;
  seen:=array_append(seen,node);
  SELECT * INTO s FROM v29_cordis.scopes WHERE scope_id=node;
  IF NOT FOUND THEN RETURN jsonb_build_object('action','invalid'); END IF;
  IF s.intercept<>'{}'::jsonb THEN
   IF NOT v29_cordis.scope_intercept_valid(s.intercept) THEN
    RETURN jsonb_build_object('action','invalid'); END IF;
   SELECT value INTO rule FROM jsonb_array_elements(s.intercept->'rules') x
    WHERE x.value->>'realm'=p_realm AND x.value->>'key'=p_key LIMIT 1;
   IF rule IS NOT NULL THEN RETURN rule; END IF;
  END IF;
  node:=s.parent_scope_id;
 END LOOP;
 RETURN jsonb_build_object('action','none');
END $$;
CREATE FUNCTION v29_cordis.listener_call_input(p_dispatch jsonb,p_item jsonb,p_facts jsonb,p_acc jsonb)
RETURNS jsonb LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT jsonb_build_object('v',1,'dispatch_id',(p_dispatch->>'dispatch_id')::uuid,'event','fiber.activated',
  'mode',p_dispatch->>'mode','ordinal',(p_item->>'ordinal')::int,'listener_id',p_item->>'listener_id',
  'contribution_id',p_item->>'contribution_id','provider_fiber_id',p_item->>'provider_fiber_id',
  'provider_episode_id',p_item->>'provider_episode_id','provider_epoch',(p_item->>'provider_epoch')::int,
  'descriptor',p_facts->'descriptor','descriptor_digest',p_item->>'descriptor_digest', 'params',p_dispatch->'params','acc',p_acc,'contract',
  v29_cordis.listener_contract(p_facts->'descriptor',p_facts->'contracts'))
$$;
CREATE FUNCTION v29_cordis.listener_call_readable(p_input jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE d v29_cordis.effects%ROWTYPE; snap jsonb; item jsonb; facts jsonb; contract jsonb;
BEGIN
 IF NOT coalesce(v29_cordis.exact_keys(p_input,ARRAY['v','dispatch_id','event','mode','ordinal',
  'listener_id','contribution_id','provider_fiber_id','provider_episode_id','provider_epoch', 'descriptor','descriptor_digest','params','acc','contract']),false)
  OR p_input->'v'<>'1'::jsonb OR NOT v29_cordis.json_uuid(p_input->'dispatch_id')
  OR NOT v29_cordis.json_int(p_input->'ordinal',0,15)
  OR NOT v29_cordis.json_uuid(p_input->'contribution_id')
  OR NOT v29_cordis.json_hex64(p_input->'descriptor_digest')
  OR jsonb_typeof(p_input->'params')<>'object'
  OR NOT coalesce(v29_cordis.exact_keys(p_input->'contract',ARRAY['contract_version','handler_digest']),false)
  OR NOT v29_cordis.json_text(p_input->'contract'->'contract_version')
  OR NOT v29_cordis.json_hex64(p_input->'contract'->'handler_digest') THEN
  RETURN jsonb_build_object('ok',false,'reason','input'); END IF;
 SELECT * INTO d FROM v29_cordis.effects WHERE effect_id=(p_input->>'dispatch_id')::uuid AND kind='dispatch';
 IF NOT FOUND OR jsonb_typeof(d.input->'listeners')<>'array' THEN
  RETURN jsonb_build_object('ok',false,'reason','dispatch'); END IF;
 snap:=d.input->'listeners'; item:=snap->(p_input->>'ordinal')::int;
 IF item IS NULL OR item->>'listener_id' IS DISTINCT FROM p_input->>'listener_id'
  OR item->>'contribution_id' IS DISTINCT FROM p_input->>'contribution_id'
  OR item->>'provider_fiber_id' IS DISTINCT FROM p_input->>'provider_fiber_id'
  OR item->>'provider_episode_id' IS DISTINCT FROM p_input->>'provider_episode_id'
  OR (item->>'provider_epoch')::int IS DISTINCT FROM (p_input->>'provider_epoch')::int
  OR item->>'descriptor_digest' IS DISTINCT FROM p_input->>'descriptor_digest'
  OR d.input->>'mode' IS DISTINCT FROM p_input->>'mode'
  OR d.input->'params' IS DISTINCT FROM p_input->'params' THEN
  RETURN jsonb_build_object('ok',false,'reason','snapshot'); END IF;
 facts:=v29_cordis.listener_facts((p_input->>'contribution_id')::uuid);
 IF facts IS NULL OR (facts->>'fiber_id') IS DISTINCT FROM p_input->>'provider_fiber_id'
  OR (facts->>'episode_id') IS DISTINCT FROM p_input->>'provider_episode_id'
  OR (facts->>'epoch')::int IS DISTINCT FROM (p_input->>'provider_epoch')::int
  OR facts->>'descriptor_digest' IS DISTINCT FROM p_input->>'descriptor_digest'
  OR facts->'descriptor' IS DISTINCT FROM p_input->'descriptor'
  OR facts->>'contract_version' IS DISTINCT FROM p_input->'contract'->>'contract_version'
  OR (facts->>'released')::boolean OR (facts->>'episode_closed')::boolean
  OR (facts->>'fiber_disposed')::boolean OR facts->>'install_state'<>'installed' THEN
  RETURN jsonb_build_object('ok',false,'reason','provider'); END IF;
 contract:=v29_cordis.listener_contract(facts->'descriptor',facts->'contracts');
 IF contract IS DISTINCT FROM p_input->'contract' THEN
  RETURN jsonb_build_object('ok',false,'reason','contract'); END IF;
 RETURN jsonb_build_object('ok',true,'facts',facts);
END $$;
CREATE FUNCTION v29_cordis.listener_desc_shape(p_desc jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
BEGIN
 RETURN coalesce(
  v29_cordis.exact_keys(p_desc,ARRAY['listener_id','event','mode','priority','filter','exec','sync_reads'])
  AND v29_cordis.json_text(p_desc->'listener_id') AND v29_cordis.json_text(p_desc->'event')
  AND p_desc->>'mode' IN ('emit','parallel','serial','bail','waterfall')
  AND v29_cordis.json_int(p_desc->'priority',-2147483648,2147483647)
  AND v29_cordis.check_policy_valid(p_desc->'filter')
  AND v29_cordis.listener_exec_valid(p_desc->'exec')
  AND p_desc->'sync_reads'='false'::jsonb,false);
END $$;
CREATE FUNCTION v29_cordis.listener_desc_valid(p_desc jsonb,p_contracts jsonb,p_cv text) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce(v29_cordis.listener_desc_shape(p_desc)
  AND p_cv IS NOT NULL AND length(p_cv) BETWEEN 1 AND 128
  AND CASE WHEN p_desc->'exec'->>'type'='host' THEN
   p_contracts ? 'listener_call'
   AND p_cv=p_contracts->'listener_call'->>'contract_version'
  ELSE p_cv='in_db_v1' END,false)
$$;
CREATE FUNCTION v29_cordis.listener_patch_ok(p_base jsonb,p_patch jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
BEGIN
 RETURN coalesce(jsonb_typeof(p_patch)='object'
  AND p_patch-ARRAY['priority','filter']='{}'::jsonb
  AND (NOT p_patch ? 'priority' OR v29_cordis.json_int(p_patch->'priority',-2147483648,2147483647))
  AND v29_cordis.descriptor_depth(p_patch)<=4
  AND v29_cordis.descriptor_depth(v29_cordis.descriptor_merge(p_base,p_patch))<=4
  AND v29_cordis.listener_desc_shape(v29_cordis.descriptor_merge(p_base,p_patch)),false);
END $$;
CREATE FUNCTION v29_cordis.overlay_apply(p_manifest jsonb,p_overlay jsonb,p_item jsonb) RETURNS jsonb
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE base jsonb:=p_item->'descriptor'; patch jsonb; key text:=p_item->>'key';
BEGIN
 IF p_overlay='{}'::jsonb THEN RETURN base; END IF;
 IF p_overlay->'v' IS DISTINCT FROM '1'::jsonb
  OR jsonb_typeof(p_overlay->'services')<>'object'
  OR jsonb_typeof(p_overlay->'listeners')<>'object' THEN RETURN NULL; END IF;
 IF p_item->>'kind'='listener' THEN
  IF NOT (p_overlay->'listeners' ? key) THEN RETURN base; END IF;
  patch:=p_overlay->'listeners'->key;
  IF NOT v29_cordis.listener_patch_ok(base,patch) THEN RETURN NULL; END IF;
  RETURN v29_cordis.descriptor_merge(base,patch);
 END IF;
 IF NOT (p_overlay->'services' ? key) THEN RETURN base; END IF;
 patch:=p_overlay->'services'->key;
 IF NOT v29_cordis.descriptor_patch_ok(base,patch) THEN RETURN NULL; END IF;
 RETURN v29_cordis.descriptor_merge(base,patch);
END $$;
CREATE FUNCTION v29_cordis.p0_delta(p_fiber uuid,p_branch jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE domain jsonb:='[]'::jsonb; mode text:=p_branch->>'mode'; seq bigint;
BEGIN
 IF mode IN ('noop','schedule') OR p_branch->>'kind'='active_noop' THEN
  IF mode='schedule' THEN
   RETURN jsonb_build_object('domain','[]'::jsonb,'receipt',jsonb_build_object('status','succeeded'),
    'events','[]'::jsonb,'successors',v29_cordis.reconcile_successor(p_fiber,(p_branch->>'control_seq')::bigint));
  END IF;
  RETURN v29_cordis.empty_success();
 END IF;
 seq:=(p_branch->>'control_seq')::bigint;
 domain:=jsonb_build_array(jsonb_build_object('op','fiber_control','fiber_id',to_jsonb(p_fiber),
  'want_on',p_branch->'want_on','control_seq',to_jsonb(seq)));
 IF coalesce((p_branch->>'retire')::boolean,false) THEN
  domain:=domain||jsonb_build_array(jsonb_build_object('op','fiber_retire','fiber_id',to_jsonb(p_fiber),
   'episode_id',p_branch->'episode_id'));
 END IF;
 RETURN jsonb_build_object('domain',domain,'receipt',jsonb_build_object('status','succeeded'),
  'events',jsonb_build_array(jsonb_build_object('entity_type','fiber','entity_id',to_jsonb(p_fiber),
   'event_kind','fiber_target_requested','payload',jsonb_build_object('want_on',p_branch->'want_on','control_seq',to_jsonb(seq)))),
  'successors',CASE WHEN coalesce((p_branch->>'coalesce')::boolean,false) THEN '[]'::jsonb
   ELSE v29_cordis.reconcile_successor(p_fiber,seq) END);
END $$;
CREATE FUNCTION v29_cordis.p6_plan(p_effect_id uuid,p_fiber uuid) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE f v29_cordis.fibers%ROWTYPE; ep v29_cordis.episodes%ROWTYPE;
 batch jsonb:='[]'::jsonb; batch_ids uuid[]; n_contrib int; run_pins jsonb:='[]'::jsonb;
 act_pins jsonb:='[]'::jsonb; item jsonb; rv record; remaining int;
BEGIN
 SELECT * INTO f FROM v29_cordis.fibers WHERE fiber_id=p_fiber;
 IF NOT FOUND OR f.current_episode_id IS NULL THEN RETURN jsonb_build_object('kind','none'); END IF;
 SELECT * INTO ep FROM v29_cordis.episodes WHERE episode_id=f.current_episode_id AND fiber_id=f.fiber_id;
 IF NOT FOUND OR ep.closed_at IS NOT NULL OR ep.state<>'closing' THEN
  RETURN jsonb_build_object('kind','none'); END IF;
 IF ep.outcome IS NULL THEN RETURN jsonb_build_object('kind','unsupported','reason','closing_outcome'); END IF;
 SELECT coalesce(jsonb_agg(contribution_id ORDER BY seq DESC),'[]'::jsonb) INTO batch FROM (
  SELECT contribution_id,seq FROM v29_cordis.contributions WHERE fiber_id=f.fiber_id AND episode_id=ep.episode_id
   AND released_at IS NULL ORDER BY seq DESC LIMIT 32) q;
 batch_ids:=ARRAY(SELECT jsonb_array_elements_text(batch)::uuid);
 SELECT count(*) INTO n_contrib FROM v29_cordis.contributions
  WHERE fiber_id=f.fiber_id AND episode_id=ep.episode_id AND released_at IS NULL;
 IF EXISTS(SELECT 1 FROM v29_cordis.effects x WHERE x.kind='host_io' AND (x.fiber_id=f.fiber_id
   OR x.run_id IN (SELECT run_id FROM v29_cordis.runs WHERE owner_fiber_id=f.fiber_id))) THEN
  RETURN jsonb_build_object('kind','unsupported','reason','host_io'); END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.effects x WHERE x.effect_id IS DISTINCT FROM p_effect_id
   AND x.status='unknown' AND (x.fiber_id=f.fiber_id
   OR x.run_id IN (SELECT run_id FROM v29_cordis.runs WHERE owner_fiber_id=f.fiber_id)))
  OR EXISTS(SELECT 1 FROM v29_cordis.effects x JOIN v29_cordis.effects p ON p.effect_id=x.parent_effect_id
   WHERE x.kind='listener_call' AND x.status='unknown' AND p.kind='dispatch'
    AND p.fiber_id=f.fiber_id AND p.episode_id=ep.episode_id AND p.input->>'mode'<>'emit') THEN
  RETURN jsonb_build_object('kind','blocked_unknown','reason','effect'); END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.contributions c WHERE c.contribution_id=ANY(batch_ids)
   AND NOT ((c.inverse->>'op'='delete_row' AND c.kind IN ('service','listener'))
    OR (c.inverse->>'op'='dispose_child' AND c.kind='child')
    OR c.inverse->>'op'='unknown')) THEN
  RETURN jsonb_build_object('kind','unsupported','reason','inverse'); END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.contributions c
   WHERE c.contribution_id=ANY(batch_ids) AND c.inverse->>'op'='unknown') THEN
  RETURN jsonb_build_object('kind','blocked_unknown','reason','inverse'); END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.effects x WHERE x.effect_id IS DISTINCT FROM p_effect_id
   AND x.status IN ('ready','claimed') AND (x.fiber_id=f.fiber_id
   OR x.run_id IN (SELECT run_id FROM v29_cordis.runs WHERE owner_fiber_id=f.fiber_id))) THEN
  RETURN jsonb_build_object('kind','deferred','reason','effect'); END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.runs r WHERE r.owner_fiber_id=f.fiber_id AND r.ended_at IS NULL) THEN
  RETURN jsonb_build_object('kind','deferred','reason','run'); END IF;
 FOR rv IN SELECT run_id FROM v29_cordis.runs WHERE owner_fiber_id=f.fiber_id
  AND owner_episode_id=ep.episode_id AND ended_at IS NOT NULL ORDER BY run_id LOOP
  FOR item IN SELECT value FROM jsonb_array_elements(v29_cordis.run_pin_release_delta(rv.run_id)) LOOP
   run_pins:=run_pins||jsonb_build_array(item);
   EXIT WHEN jsonb_array_length(run_pins)>=32;
  END LOOP;
  EXIT WHEN jsonb_array_length(run_pins)>=32;
 END LOOP;
 IF n_contrib>0 THEN
  IF jsonb_array_length(run_pins)>0 THEN
   RETURN jsonb_build_object('kind','pins_release','run_pin_ids',run_pins,
    'activation_pin_ids','[]'::jsonb); END IF;
  IF EXISTS(SELECT 1 FROM v29_cordis.contributions c WHERE c.fiber_id=f.fiber_id
    AND c.episode_id=ep.episode_id AND c.kind='child'
    AND NOT (v29_cordis.json_uuid(c.descriptor->'child_fiber_id') AND EXISTS(
     SELECT 1 FROM v29_cordis.fibers cf WHERE cf.fiber_id=(c.descriptor->>'child_fiber_id')::uuid
      AND cf.disposed_at IS NOT NULL))) THEN
   RETURN jsonb_build_object('kind','deferred','reason','child'); END IF;
  IF EXISTS(SELECT 1 FROM v29_cordis.pins p WHERE p.released_at IS NULL
    AND p.contribution_id=ANY(batch_ids)) THEN
   RETURN jsonb_build_object('kind','deferred','reason','pin'); END IF;
  RETURN jsonb_build_object('kind','inverse','contribution_ids',batch);
 END IF;
 SELECT coalesce(jsonb_agg(pin_id ORDER BY key,pin_id),'[]'::jsonb) INTO act_pins FROM (
  SELECT pin_id,key FROM v29_cordis.pins WHERE consumer_fiber_id=f.fiber_id
   AND consumer_episode_id=ep.episode_id AND released_at IS NULL ORDER BY key,pin_id LIMIT 32) q;
 remaining:=32-jsonb_array_length(run_pins);
 IF jsonb_array_length(act_pins)>0 AND remaining<jsonb_array_length(act_pins) THEN
  SELECT coalesce(jsonb_agg(value ORDER BY ord),'[]'::jsonb) INTO act_pins
   FROM (SELECT value,ord FROM jsonb_array_elements(act_pins) WITH ORDINALITY x(value,ord)
    WHERE ord<=remaining ORDER BY ord) q;
 END IF;
 IF jsonb_array_length(run_pins)>0 OR jsonb_array_length(act_pins)>0 THEN
  RETURN jsonb_build_object('kind','pins_release','run_pin_ids',run_pins,
   'activation_pin_ids',act_pins); END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.pins p WHERE p.released_at IS NULL
  AND p.contribution_id IN (SELECT contribution_id FROM v29_cordis.contributions
   WHERE fiber_id=f.fiber_id AND episode_id=ep.episode_id)) THEN
  RETURN jsonb_build_object('kind','deferred','reason','pin'); END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.contributions c WHERE c.fiber_id=f.fiber_id AND c.episode_id=ep.episode_id
  AND c.kind='child' AND NOT (v29_cordis.json_uuid(c.descriptor->'child_fiber_id') AND EXISTS(
   SELECT 1 FROM v29_cordis.fibers cf WHERE cf.fiber_id=(c.descriptor->>'child_fiber_id')::uuid
    AND cf.disposed_at IS NOT NULL))) THEN
  RETURN jsonb_build_object('kind','deferred','reason','child'); END IF;
 RETURN jsonb_build_object('kind','close');
END $$;
CREATE FUNCTION v29_cordis.reduce_chat_tool(p_state jsonb,p_fact jsonb) RETURNS jsonb
LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,v29_cordis,pg_temp
BEGIN ATOMIC
 WITH b AS (
  SELECT (p_state->>'step')::int AS step,
   (p_fact->>'remaining_steps')::int AS r,
   coalesce((p_fact->>'live_siblings')::int,0) AS live,
   coalesce((p_fact->>'unknown_in_run')::boolean,false) AS unknown_run,
   p_fact->>'effect_kind' AS kind, p_fact->>'class' AS cls,
   p_fact->'receipt'->'result' AS res,
   CASE WHEN jsonb_typeof(p_fact->'receipt'->'result'->'tool_calls')='array'
    THEN p_fact->'receipt'->'result'->'tool_calls' ELSE '[]'::jsonb END AS tc,
   coalesce(p_fact->'receipt'->'result'->'final','false'::jsonb)='true'::jsonb AS final,
   CASE WHEN jsonb_typeof(p_fact->'tools')='array' THEN p_fact->'tools' ELSE '[]'::jsonb END AS tools
 ), v AS (
  SELECT b.*, jsonb_array_length(tc) AS n,
   NOT (cls='success' AND (NOT CASE kind
    WHEN 'model_call' THEN v29_cordis.model_receipt_valid(cls,p_fact->'receipt')
    WHEN 'tool_call' THEN v29_cordis.tool_receipt_valid(cls,p_fact->'receipt')
    ELSE false END
    OR EXISTS(SELECT 1 FROM jsonb_array_elements(tc) x
     WHERE NOT EXISTS(SELECT 1 FROM jsonb_array_elements(tools) t WHERE t->>'key'=x->>'key')))) AS valid
  FROM b
 )
 SELECT CASE
  WHEN kind='model_call' AND cls='failure' THEN
   jsonb_build_object('v',1,'state',p_state||jsonb_build_object('step',step+1,'phase','sealed','batch','[]'::jsonb,'final',false),
    'intents',jsonb_build_array(jsonb_build_object('type','close_run','reason','model_failed','text','','dropped_tool_calls',0)))
  WHEN kind='model_call' AND cls='success' AND NOT valid THEN '{"invalid":true}'::jsonb
  WHEN kind='model_call' AND cls='success' AND final THEN
   jsonb_build_object('v',1,'state',p_state||jsonb_build_object('step',step+1,'phase','sealed','batch','[]'::jsonb,'final',true),
    'intents',jsonb_build_array(jsonb_build_object('type','close_run','reason','final','text',coalesce(res->>'text',''),'dropped_tool_calls',0)))
  WHEN kind='model_call' AND cls='success' AND r=0 THEN
   jsonb_build_object('v',1,'state',p_state||jsonb_build_object('step',step+1,'phase','sealed','batch','[]'::jsonb,'final',false),
    'intents',jsonb_build_array(jsonb_build_object('type','close_run','reason','budget_exhausted','text','','dropped_tool_calls',n)))
  WHEN kind='model_call' AND cls='success' AND n=0 THEN '{"invalid":true}'::jsonb
  WHEN kind='model_call' AND cls='success' AND n>r THEN
   jsonb_build_object('v',1,'state',p_state||jsonb_build_object('step',step+1,'phase','sealed','batch','[]'::jsonb,'final',false),
    'intents',jsonb_build_array(jsonb_build_object('type','close_run','reason','budget_exhausted','text','','dropped_tool_calls',n)))
  WHEN kind='model_call' AND cls='success' THEN
   jsonb_build_object('v',1,'state',p_state||jsonb_build_object('step',step+1,'phase','tools','batch',
     (SELECT jsonb_agg(jsonb_build_object('ordinal',ord-1,'key',x->>'key','call_id',x->>'call_id') ORDER BY ord)
      FROM jsonb_array_elements(tc) WITH ORDINALITY t(x,ord))),
    'intents',(SELECT jsonb_agg(jsonb_build_object('type','emit_tool','ordinal',ord-1,
      'key',x->>'key','call_id',x->>'call_id','args',x->'args') ORDER BY ord)
      FROM jsonb_array_elements(tc) WITH ORDINALITY t(x,ord)))
  WHEN kind='tool_call' AND cls IN ('success','failure') AND live>0 THEN
   jsonb_build_object('v',1,'state',p_state||jsonb_build_object('step',step+1,'phase','tools'),'intents','[]'::jsonb)
  WHEN kind='tool_call' AND cls IN ('success','failure') AND unknown_run THEN
   jsonb_build_object('v',1,'state',p_state||jsonb_build_object('step',step+1,'phase','tools'),'intents','[]'::jsonb)
  WHEN kind='tool_call' AND cls IN ('success','failure') AND r=0 THEN
   jsonb_build_object('v',1,'state',p_state||jsonb_build_object('step',step+1,'phase','sealed','batch','[]'::jsonb,'final',false),
    'intents',jsonb_build_array(jsonb_build_object('type','close_run','reason','budget_exhausted','text','','dropped_tool_calls',0)))
  WHEN kind='tool_call' AND cls IN ('success','failure') THEN
   jsonb_build_object('v',1,'state',p_state||jsonb_build_object('step',step+1,'phase','model','batch','[]'::jsonb),
    'intents',jsonb_build_array(jsonb_build_object('type','emit_model')))
  ELSE '{"invalid":true}'::jsonb
 END
 FROM v;
END;
CREATE FUNCTION v29_cordis.registration_plan(p_install v29_cordis.installs) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE result jsonb:='[]'::jsonb; item jsonb; v_desc jsonb; i int:=0;
BEGIN
 IF jsonb_typeof(p_install.manifest->'provides')<>'array' THEN RETURN NULL; END IF;
 FOR item IN SELECT value FROM jsonb_array_elements(p_install.manifest->'provides') LOOP
  v_desc:=v29_cordis.overlay_apply(p_install.manifest,p_install.overlay,item);
  IF v_desc IS NULL THEN RETURN NULL; END IF;
  result:=result||jsonb_build_array(jsonb_build_object('kind','service','index',to_jsonb(i),
   'key',item->>'key','descriptor',v_desc,'contract_version',item->>'contract_version'));
  i:=i+1;
 END LOOP;
 IF p_install.manifest ? 'listeners' THEN
  IF jsonb_typeof(p_install.manifest->'listeners')<>'array' THEN RETURN NULL; END IF;
  FOR item IN SELECT value FROM jsonb_array_elements(p_install.manifest->'listeners') LOOP
   v_desc:=v29_cordis.overlay_apply(p_install.manifest,p_install.overlay,
    jsonb_build_object('kind','listener','key',item->>'listener_id',
     'descriptor',item-'contract_version'));
   IF v_desc IS NULL THEN RETURN NULL; END IF;
   result:=result||jsonb_build_array(jsonb_build_object('kind','listener','index',to_jsonb(i),
    'key',item->>'listener_id','descriptor',v_desc,'contract_version',item->>'contract_version'));
   i:=i+1;
  END LOOP;
 END IF;
 RETURN result;
END $$;
CREATE FUNCTION v29_cordis.run_digests_of(p_pins jsonb) RETURNS jsonb
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT jsonb_build_object(
  'policy',encode(sha256(convert_to(v29_cordis.run_policy()::text,'UTF8')),'hex'),
  'schema',encode(sha256(convert_to(v29_cordis.chat_tool_schema()::text,'UTF8')),'hex'),
  'toolset',encode(sha256(convert_to((SELECT coalesce(jsonb_agg(jsonb_build_object(
    'key',x->>'key','descriptor_digest',x->>'descriptor_digest') ORDER BY x->>'key'),'[]'::jsonb)
   FROM jsonb_array_elements(CASE WHEN jsonb_typeof(p_pins)='array' THEN p_pins ELSE '[]'::jsonb END) x)::text,'UTF8')),'hex'))
$$;
CREATE FUNCTION v29_cordis.successor_effect_id(p_actor text,p_parent uuid,p_ordinal int,
 p_kind text DEFAULT 'command_reconcile') RETURNS uuid
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT v29_cordis.effect_id_for(v29_cordis.principal_id(p_actor::name),
   v29_cordis.successor_request_key(p_parent,p_ordinal),p_kind)
$$;
CREATE FUNCTION v29_cordis.command_barrier(p_effect_id uuid,p_outcome jsonb,p_closure jsonb) RETURNS jsonb
LANGUAGE plpgsql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE kind text:=p_outcome->'body'->>'kind'; payload jsonb:=p_outcome->'body'->'payload';
 f v29_cordis.fibers%ROWTYPE; ep v29_cordis.episodes%ROWTYPE; plan jsonb;
BEGIN
 -- NULL means the command may proceed. Only a closing P6 advance or a dispose refresh
 -- has a DB barrier here.
 IF kind='command_dispose' AND jsonb_typeof(payload)='object'
  AND v29_cordis.json_uuid(payload->'install_id') THEN
  plan:=v29_cordis.dispose_plan((payload->>'install_id')::uuid);
  IF plan->>'kind'='deferred' THEN RETURN jsonb_build_object('disposition','deferred'); END IF;
  IF plan->>'kind'='blocked_unknown' THEN RETURN jsonb_build_object('disposition','blocked_unknown'); END IF;
  IF plan->>'kind'='unsupported' THEN RETURN jsonb_build_object('disposition','unsupported'); END IF;
  RETURN NULL;
 END IF;
 IF kind IS DISTINCT FROM 'command_reconcile' OR jsonb_typeof(payload)<>'object'
  OR payload->>'action' IS DISTINCT FROM 'advance' OR NOT v29_cordis.json_uuid(payload->'fiber_id') THEN
  RETURN NULL; END IF;
 SELECT * INTO f FROM v29_cordis.fibers WHERE fiber_id=(payload->>'fiber_id')::uuid;
 IF NOT FOUND OR f.current_episode_id IS NULL THEN RETURN NULL; END IF;
 SELECT * INTO ep FROM v29_cordis.episodes WHERE episode_id=f.current_episode_id AND fiber_id=f.fiber_id;
 IF NOT FOUND OR ep.closed_at IS NOT NULL OR ep.state<>'closing' THEN RETURN NULL; END IF;
 plan:=v29_cordis.p6_plan(p_effect_id,f.fiber_id);
 IF plan->>'kind'='deferred' THEN RETURN jsonb_build_object('disposition','deferred'); END IF;
 IF plan->>'kind'='blocked_unknown' THEN RETURN jsonb_build_object('disposition','blocked_unknown'); END IF;
 IF plan->>'kind'='unsupported' THEN RETURN jsonb_build_object('disposition','unsupported'); END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.descriptor_effective(p_scope uuid,p_realm text,p_key text,
 p_descriptor jsonb,p_contract_version text) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE rule jsonb; eff jsonb;
BEGIN
 rule:=v29_cordis.intercept_for(p_scope,p_realm,p_key);
 IF rule->>'action'='invalid' THEN
  RETURN jsonb_build_object('available',false,'reason','intercept_invalid'); END IF;
 IF rule->>'action'='reject' THEN
  RETURN jsonb_build_object('available',false,'reason','intercepted'); END IF;
 IF rule->>'action'='replace' THEN
  IF jsonb_typeof(rule->'descriptor')<>'object'
   OR v29_cordis.descriptor_depth(rule->'descriptor')>4
   OR NOT v29_cordis.json_text(rule->'descriptor'->'capability')
   OR (rule->'descriptor'->>'capability') IS DISTINCT FROM (p_descriptor->>'capability')
   OR (rule->>'contract_version') IS DISTINCT FROM p_contract_version
   OR (rule->>'descriptor_digest')<>encode(sha256(convert_to(
     v29_cordis.canonical_json(rule->'descriptor'),'UTF8')),'hex') THEN
   RETURN jsonb_build_object('available',false,'reason','intercept_incompatible'); END IF;
  eff:=rule->'descriptor';
 ELSE eff:=p_descriptor; END IF;
 IF jsonb_typeof(eff)<>'object' THEN
  RETURN jsonb_build_object('available',false,'reason','descriptor'); END IF;
 RETURN jsonb_build_object('available',true,'descriptor',eff,'descriptor_digest',
  encode(sha256(convert_to(v29_cordis.canonical_json(eff),'UTF8')),'hex'));
END $$;
CREATE FUNCTION v29_cordis.dispose_command_seed(p_payload jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE result jsonb:='[]'::jsonb; iid uuid; plan jsonb; fid uuid; n int;
BEGIN
 IF NOT v29_cordis.json_uuid(p_payload->'install_id') THEN RETURN '[]'::jsonb; END IF;
 iid:=(p_payload->>'install_id')::uuid;
 result:=result||jsonb_build_array(jsonb_build_object('t','installs','id',iid::text));
 plan:=v29_cordis.dispose_plan(iid);
 -- Only the object this step can write is locked. History, pins, runs, effects and
 -- contribution proof sets are read under G; released/settled history never inflates closure.
 IF plan->>'kind' IN ('fiber_request','fiber_control','schedule','fiber_finish','wait_slot') THEN
  fid:=(plan->>'fiber_id')::uuid;
  result:=result||jsonb_build_array(jsonb_build_object('t','fibers','id',fid::text));
 ELSIF plan->>'kind'='child_install_finish' THEN
  result:=result||jsonb_build_array(jsonb_build_object('t','installs','id',plan->>'install_id'));
 END IF;
 SELECT count(*) INTO n FROM (SELECT DISTINCT value FROM jsonb_array_elements(result)) s;
 IF n>512 THEN RETURN NULL; END IF;
 RETURN (SELECT coalesce(jsonb_agg(x ORDER BY x->>'t',x->>'id'),'[]'::jsonb)
  FROM (SELECT DISTINCT value x FROM jsonb_array_elements(result)) s);
END $$;
CREATE FUNCTION v29_cordis.dispose_delta(p_install uuid) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE plan jsonb; fid uuid; child uuid; seq bigint;
BEGIN
 plan:=v29_cordis.dispose_plan(p_install);
 IF plan->>'kind'='request' THEN
  RETURN jsonb_build_object('domain',jsonb_build_array(jsonb_build_object('op','install_dispose_request',
    'install_id',to_jsonb(p_install))),'receipt',jsonb_build_object('status','succeeded'),
   'events',jsonb_build_array(jsonb_build_object('entity_type','install','entity_id',to_jsonb(p_install),
    'event_kind','install_dispose_progress','payload',jsonb_build_object('phase','requested',
     'fiber_id','null'::jsonb,'child_install_id','null'::jsonb,'scheduled_targets','null'::jsonb))),
   'successors','[]'::jsonb);
 ELSIF plan->>'kind' IN ('fiber_request','fiber_control','schedule','fiber_finish') THEN
  fid:=(plan->>'fiber_id')::uuid;
  child:=CASE WHEN plan->'child_install_id'='null'::jsonb THEN NULL
   ELSE (plan->>'child_install_id')::uuid END;
  IF plan->>'kind' IN ('fiber_request','fiber_control') THEN
   seq:=(plan->>'control_seq')::bigint;
   RETURN jsonb_build_object('domain',jsonb_build_array(jsonb_build_object('op','fiber_dispose_request',
     'install_id',to_jsonb(p_install),'fiber_id',to_jsonb(fid),'want_on',false,'control_seq',to_jsonb(seq))),
    'receipt',jsonb_build_object('status','succeeded'),
    'events',jsonb_build_array(jsonb_build_object('entity_type','install','entity_id',to_jsonb(p_install),
     'event_kind','install_dispose_progress','payload',jsonb_build_object('phase','fiber_requested',
      'fiber_id',to_jsonb(fid),'child_install_id',to_jsonb(child),'scheduled_targets',
      CASE WHEN plan->>'kind'='fiber_control' THEN 'null'::jsonb
       ELSE jsonb_build_array(fid) END))),
    'successors',CASE WHEN plan->>'kind'='fiber_control' THEN '[]'::jsonb
     ELSE v29_cordis.reconcile_successor(fid,seq) END);
  ELSIF plan->>'kind'='schedule' THEN
   seq:=(plan->>'control_seq')::bigint;
   RETURN jsonb_build_object('domain','[]'::jsonb,'receipt',jsonb_build_object('status','succeeded'),
    'events',jsonb_build_array(jsonb_build_object('entity_type','install','entity_id',to_jsonb(p_install),
     'event_kind','install_dispose_progress','payload',jsonb_build_object('phase','work_scheduled',
      'fiber_id',to_jsonb(fid),'child_install_id',to_jsonb(child),'scheduled_targets',jsonb_build_array(fid)))),
    'successors',v29_cordis.reconcile_successor(fid,seq));
  END IF;
  RETURN jsonb_build_object('domain',jsonb_build_array(jsonb_build_object('op','fiber_dispose_finish',
    'install_id',to_jsonb(p_install),'fiber_id',to_jsonb(fid))),
   'receipt',jsonb_build_object('status','succeeded'),
   'events',jsonb_build_array(jsonb_build_object('entity_type','install','entity_id',to_jsonb(p_install),
    'event_kind','install_dispose_progress','payload',jsonb_build_object('phase','fiber_disposed',
     'fiber_id',to_jsonb(fid),'child_install_id',to_jsonb(child),'scheduled_targets','null'::jsonb))),
   'successors','[]'::jsonb);
 ELSIF plan->>'kind'='child_install_finish' THEN
  child:=(plan->>'install_id')::uuid;
  RETURN jsonb_build_object('domain',jsonb_build_array(jsonb_build_object('op','install_dispose_finish',
    'install_id',to_jsonb(child))),'receipt',jsonb_build_object('status','succeeded'),
   'events',jsonb_build_array(jsonb_build_object('entity_type','install','entity_id',to_jsonb(p_install),
    'event_kind','install_dispose_progress','payload',jsonb_build_object('phase','completed',
     'fiber_id','null'::jsonb,'child_install_id',to_jsonb(child),'scheduled_targets','null'::jsonb))),
   'successors','[]'::jsonb);
 ELSIF plan->>'kind'='install_finish' THEN
  RETURN jsonb_build_object('domain',jsonb_build_array(jsonb_build_object('op','install_dispose_finish',
    'install_id',to_jsonb(p_install))),'receipt',jsonb_build_object('status','succeeded'),
   'events',jsonb_build_array(jsonb_build_object('entity_type','install','entity_id',to_jsonb(p_install),
    'event_kind','install_dispose_progress','payload',jsonb_build_object('phase','completed',
     'fiber_id','null'::jsonb,'child_install_id','null'::jsonb,'scheduled_targets','null'::jsonb))),
   'successors','[]'::jsonb);
 END IF;
 RETURN v29_cordis.empty_success();
END $$;
CREATE FUNCTION v29_cordis.event_apply_postconditions(p_delta jsonb) RETURNS void
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE item jsonb; d v29_cordis.effects%ROWTYPE; x v29_cordis.effects%ROWTYPE;
BEGIN
 FOR item IN SELECT value FROM jsonb_array_elements(p_delta->'domain') LOOP
  IF item->>'op' NOT IN ('dispatch_open','listener_append','listener_settle','dispatch_settle') THEN
   CONTINUE; END IF;
  IF item->>'op'='dispatch_open' THEN
   SELECT * INTO d FROM v29_cordis.effects WHERE effect_id=(item->>'dispatch_id')::uuid AND kind='dispatch';
   IF NOT FOUND THEN RAISE EXCEPTION 'dispatch open postcondition' USING ERRCODE='23514'; END IF;
  ELSIF item->>'op'='listener_append' THEN
   SELECT * INTO x FROM v29_cordis.effects WHERE effect_id=v29_cordis.successor_effect_id(
    (SELECT request_actor FROM v29_cordis.effects WHERE effect_id=(item->>'dispatch_id')::uuid),
    (item->>'dispatch_id')::uuid,(item->>'ordinal')::int,'listener_call');
   IF NOT FOUND OR x.parent_effect_id<>(item->>'dispatch_id')::uuid OR x.ordinal<>(item->>'ordinal')::int
    OR x.kind<>'listener_call' OR x.input IS DISTINCT FROM item->'input'
    OR x.run_id IS NOT NULL OR x.fiber_id IS NULL OR x.episode_id IS NULL THEN
    RAISE EXCEPTION 'listener append postcondition' USING ERRCODE='23514'; END IF;
  ELSIF item->>'op'='listener_settle' THEN
   SELECT * INTO x FROM v29_cordis.effects WHERE effect_id=(item->>'effect_id')::uuid;
   IF NOT FOUND OR x.kind<>'listener_call' OR x.status NOT IN ('succeeded','failed')
    OR x.outcome IS DISTINCT FROM item->'outcome' OR x.attempt<>0 OR x.fence<>0
    OR x.claim_owner IS NOT NULL OR x.lease_until IS NOT NULL OR x.settled_at IS NULL THEN
    RAISE EXCEPTION 'listener settle postcondition' USING ERRCODE='23514'; END IF;
  ELSE
   SELECT * INTO d FROM v29_cordis.effects WHERE effect_id=(item->>'dispatch_id')::uuid AND kind='dispatch';
   IF NOT FOUND OR d.status<>'succeeded' OR d.outcome IS DISTINCT FROM jsonb_build_object(
    'v',1,'class','success','claim','null'::jsonb,'body',jsonb_build_object('kind','dispatch',
     'result',item->'result')) OR d.attempt<>0 OR d.fence<>0 OR d.claim_owner IS NOT NULL
    OR d.settled_at IS NULL THEN
    RAISE EXCEPTION 'dispatch settle postcondition' USING ERRCODE='23514'; END IF;
  END IF;
 END LOOP;
END $$;
CREATE FUNCTION v29_cordis.event_delta(p_effect_id uuid,p_outcome jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE eff v29_cordis.effects%ROWTYPE; d v29_cordis.effects%ROWTYPE; snap jsonb; item jsonb;
 mode text; cls text:=p_outcome->>'class'; rstatus text; body jsonb:=p_outcome->'body'; read jsonb; facts jsonb;
 rows jsonb; fold jsonb; ops jsonb:='[]'; ev jsonb:='[]'; input jsonb; contract jsonb; exec jsonb;
 outcome jsonb; acc jsonb; next int; n int; i int; created int:=0; result jsonb; src text; cstatus text;
 status text; err jsonb; payload jsonb;
BEGIN
 SELECT * INTO eff FROM v29_cordis.effects WHERE effect_id=p_effect_id;
 IF NOT FOUND OR eff.kind<>'listener_call' OR eff.parent_effect_id IS NULL THEN
  RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','listener_call')); END IF;
 SELECT * INTO d FROM v29_cordis.effects WHERE effect_id=eff.parent_effect_id AND kind='dispatch';
 IF NOT FOUND THEN RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','dispatch')); END IF;
 read:=v29_cordis.listener_call_readable(eff.input);
 IF NOT coalesce((read->>'ok')::boolean,false) THEN
  RETURN v29_cordis.error_v1('dependency_unresolved',jsonb_build_object('reason','listener_provider')); END IF;
 IF cls='unknown' THEN
  IF NOT coalesce(v29_cordis.exact_keys(body,ARRAY['kind']),false) OR body->>'kind'<>'listener_call' THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','listener_body')); END IF;
  -- B5.3: an unknown child is terminal accounting input.  The fold below counts it,
  -- stops sequential creation and can seal the dispatch as blocked_unknown instead of
  -- leaving the dispatch unsettleable forever.
 ELSIF cls='success' THEN
  IF NOT coalesce(v29_cordis.exact_keys(body,ARRAY['kind','result']),false) OR body->>'kind'<>'listener_call'
   OR NOT coalesce(v29_cordis.exact_keys(body->'result',ARRAY['value']),false) THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','listener_body')); END IF;
 ELSIF cls='failure' THEN
  IF NOT coalesce(v29_cordis.exact_keys(body,ARRAY['kind','error']),false) OR body->>'kind'<>'listener_call'
   OR NOT v29_cordis.json_text(body->'error'->'code')
   OR NOT (v29_cordis.exact_keys(body->'error',ARRAY['code'])
    OR v29_cordis.exact_keys(body->'error',ARRAY['code','detail']))
   OR (body->'error' ? 'detail' AND jsonb_typeof(body->'error'->'detail')<>'object') THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','listener_body')); END IF;
 ELSE RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','listener_class')); END IF;
 mode:=d.input->>'mode'; snap:=d.input->'listeners';
 IF mode NOT IN ('emit','parallel','serial','bail','waterfall') OR jsonb_typeof(snap)<>'array' THEN
  RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','dispatch_mode')); END IF;
 n:=jsonb_array_length(snap);
 SELECT coalesce(jsonb_agg(jsonb_build_object('ordinal',x.ordinal,'effect_id',x.effect_id, 'listener_id',x.input->>'listener_id','source',CASE
   WHEN x.outcome->'body'->'error'->>'code'='listener_unavailable' THEN 'unavailable'
   WHEN x.input->'descriptor'->'exec'->>'type'='host' THEN 'host' ELSE 'in_db' END, 'status',x.status,'outcome',x.outcome) ORDER BY x.ordinal),'[]')
  INTO rows FROM v29_cordis.effects x WHERE x.parent_effect_id=d.effect_id AND x.kind='listener_call';
 rstatus:=CASE cls WHEN 'success' THEN 'succeeded' WHEN 'unknown' THEN 'unknown' ELSE 'failed' END;
 SELECT coalesce(jsonb_agg(CASE WHEN (r->>'effect_id')=eff.effect_id::text
  THEN r||jsonb_build_object('status',rstatus,'outcome',p_outcome-'receipt_key') ELSE r END
  ORDER BY (r->>'ordinal')::int),'[]') INTO rows FROM jsonb_array_elements(rows) r;
 fold:=v29_cordis.dispatch_fold(d.input,rows);
 IF fold ? 'invalid' OR fold->>'prefix_ok'<>'true' THEN
  RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','listener_prefix')); END IF;
 IF mode<>'emit' AND (fold->>'unknown'='true' OR fold->>'sealed'='true') THEN
  next:=n;
 ELSIF mode='emit' THEN
  next:=n;
 ELSE
  next:=(fold->>'next_ordinal')::int;
  IF mode NOT IN ('serial','bail','waterfall') THEN next:=n; END IF;
  IF next<=eff.ordinal THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','listener_next')); END IF;
  acc:=CASE WHEN mode='waterfall' THEN fold->'acc' ELSE 'null'::jsonb END;
  WHILE next<n LOOP
   item:=snap->next;
   facts:=v29_cordis.listener_facts((item->>'contribution_id')::uuid);
   IF facts IS NULL THEN RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','listener_facts')); END IF;
   IF NOT coalesce(v29_cordis.listener_available(facts),false)
    OR facts->>'descriptor_digest' IS DISTINCT FROM item->>'descriptor_digest'
    OR (facts->>'fiber_id') IS DISTINCT FROM item->>'provider_fiber_id'
    OR (facts->>'episode_id') IS DISTINCT FROM item->>'provider_episode_id' THEN
    src:='unavailable';
    input:=v29_cordis.listener_call_input(d.input,item,facts,CASE WHEN mode='waterfall' THEN acc ELSE 'null'::jsonb END);
    IF NOT v29_cordis.valid_body(input) THEN RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','listener_input')); END IF;
    outcome:=jsonb_build_object('v',1,'class','failure','claim','null'::jsonb,
     'body',jsonb_build_object('kind','listener_call','error',jsonb_build_object('code','listener_unavailable')));
    ops:=ops||jsonb_build_array(jsonb_build_object('op','listener_append','dispatch_id',d.effect_id,
      'ordinal',next,'input',input),jsonb_build_object('op','listener_settle','effect_id', v29_cordis.successor_effect_id(eff.request_actor,d.effect_id,next,'listener_call'),
      'source','unavailable','outcome',outcome));
    rows:=rows||jsonb_build_array(jsonb_build_object('ordinal',next,'effect_id', v29_cordis.successor_effect_id(eff.request_actor,d.effect_id,next,'listener_call'),
      'listener_id',item->>'listener_id','source','unavailable','status','failed','outcome',outcome));
    created:=created+1;
    IF mode='waterfall' THEN acc:=jsonb_build_object('error',outcome->'body'->'error'); END IF;
   ELSE
    input:=v29_cordis.listener_call_input(d.input,item,facts,CASE WHEN mode='waterfall' THEN acc ELSE 'null'::jsonb END);
    IF NOT v29_cordis.valid_body(input) THEN RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','listener_input')); END IF;
    ops:=ops||jsonb_build_array(jsonb_build_object('op','listener_append','dispatch_id',d.effect_id, 'ordinal',next,'input',input));
    created:=created+1;
    IF facts->'descriptor'->'exec'->>'type'='host' THEN
     rows:=rows||jsonb_build_array(jsonb_build_object('ordinal',next,'effect_id',
      v29_cordis.successor_effect_id(eff.request_actor,d.effect_id,next,'listener_call'),
      'listener_id',item->>'listener_id','source','host','status','ready','outcome','null'::jsonb));
     next:=n; EXIT;
    END IF;
    exec:=v29_cordis.listener_exec(facts->'descriptor'->'exec',d.input->'params',acc);
    IF (exec->>'ok')::boolean THEN
     outcome:=jsonb_build_object('v',1,'class','success','claim','null'::jsonb,
      'body',jsonb_build_object('kind','listener_call','result',jsonb_build_object('value',exec->'value')));
     cstatus:='succeeded';
    ELSE
     outcome:=jsonb_build_object('v',1,'class','failure','claim','null'::jsonb,
      'body',jsonb_build_object('kind','listener_call','error',exec->'error'));
     cstatus:='failed';
    END IF;
    ops:=ops||jsonb_build_array(jsonb_build_object('op','listener_settle','effect_id',
      v29_cordis.successor_effect_id(eff.request_actor,d.effect_id,next,'listener_call'),
      'source','in_db','outcome',outcome));
    rows:=rows||jsonb_build_array(jsonb_build_object('ordinal',next,'effect_id',
      v29_cordis.successor_effect_id(eff.request_actor,d.effect_id,next,'listener_call'),
      'listener_id',item->>'listener_id','source','in_db','status',cstatus,'outcome',outcome));
    IF mode='waterfall' THEN acc:=CASE WHEN cstatus='succeeded' THEN exec->'value'
      ELSE jsonb_build_object('error',exec->'error') END; END IF;
    IF mode='bail' AND cstatus='succeeded' AND jsonb_typeof(exec->'value')='object'
     AND jsonb_typeof(exec->'value'->'bail')='boolean' AND exec->'value'->'bail'='true' THEN
     EXIT; END IF;
   END IF;
   fold:=v29_cordis.dispatch_fold(d.input,rows);
   IF fold->>'sealed'='true' OR fold->>'unknown'='true' THEN EXIT; END IF;
   next:=(fold->>'next_ordinal')::int;
  END LOOP;
 END IF;
 IF created>16 THEN RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','listener_budget')); END IF;
 fold:=v29_cordis.dispatch_fold(d.input,rows);
 IF mode<>'emit' AND fold->>'sealed'='true' THEN
  result:=jsonb_build_object('v',1,'mode',mode,'acc',fold->'acc',
   'joined',(fold->>'joined')::int,'called',fold->'called','bailed',(fold->>'bailed')::boolean,
   'classification',fold->'classification');
  ops:=ops||jsonb_build_array(jsonb_build_object('op','dispatch_settle','dispatch_id',d.effect_id,'result',result));
 END IF;
 IF cls IN ('success','failure','unknown') THEN
  payload:=jsonb_build_object('dispatch_id',d.effect_id,'effect_id',eff.effect_id,'ordinal',eff.ordinal,
   'mode',mode,'joined',(fold->>'joined')::int,'sealed',(fold->>'sealed')::boolean,
   'bailed',(fold->>'bailed')::boolean);
  ev:=jsonb_build_array(jsonb_build_object('entity_type','effect','entity_id',d.effect_id,
   'event_kind','dispatch_progress','payload',payload));
 END IF;
 RETURN jsonb_build_object('domain',ops,'receipt',jsonb_build_object('status',rstatus),
  'events',ev,'successors','[]'::jsonb);
END $$;
CREATE FUNCTION v29_cordis.install_overlay_valid(p_manifest jsonb,p_overlay jsonb,p_contracts jsonb)
RETURNS text LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE k text; patch jsonb; item jsonb; merged jsonb;
BEGIN
 IF p_overlay='{}'::jsonb THEN RETURN NULL; END IF;
 IF NOT coalesce(v29_cordis.exact_keys(p_overlay,ARRAY['v','services','listeners']),false)
  OR p_overlay->'v' IS DISTINCT FROM '1'::jsonb
  OR jsonb_typeof(p_overlay->'services')<>'object'
  OR jsonb_typeof(p_overlay->'listeners')<>'object' THEN RETURN 'overlay_shape'; END IF;
 IF jsonb_typeof(p_manifest->'provides')<>'array' THEN RETURN 'overlay_manifest'; END IF;
 FOR k,patch IN SELECT e.key,e.value FROM jsonb_each(p_overlay->'services') e LOOP
  SELECT value INTO item FROM jsonb_array_elements(p_manifest->'provides') x
   WHERE x.value->>'key'=k LIMIT 1;
  IF item IS NULL THEN RETURN 'overlay_target'; END IF;
  IF NOT v29_cordis.descriptor_patch_ok(item->'descriptor',patch) THEN RETURN 'overlay_patch'; END IF;
 END LOOP;
 IF EXISTS(SELECT 1 FROM jsonb_object_keys(p_overlay->'listeners')) THEN
  IF jsonb_typeof(p_manifest->'listeners')<>'array' THEN RETURN 'overlay_target'; END IF;
  FOR k,patch IN SELECT e.key,e.value FROM jsonb_each(p_overlay->'listeners') e LOOP
   SELECT value INTO item FROM jsonb_array_elements(p_manifest->'listeners') x
    WHERE x.value->>'listener_id'=k LIMIT 1;
   IF item IS NULL THEN RETURN 'overlay_target'; END IF;
   IF NOT v29_cordis.listener_patch_ok(item-'contract_version',patch) THEN RETURN 'overlay_patch'; END IF;
   merged:=v29_cordis.descriptor_merge(item-'contract_version',patch);
   IF NOT v29_cordis.listener_desc_valid(merged,p_contracts,item->>'contract_version') THEN
    RETURN 'overlay_patch'; END IF;
  END LOOP;
 END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.interpret_dispose(p_effect_id uuid,p_principal uuid,p_outcome jsonb,p_closure jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE inst v29_cordis.installs%ROWTYPE; payload jsonb:=p_outcome->'body'->'payload'; plan jsonb;
BEGIN
 SELECT * INTO inst FROM v29_cordis.installs WHERE install_id=(payload->>'install_id')::uuid;
 IF NOT FOUND THEN RETURN v29_cordis.error_v1('not_found_or_denied',jsonb_build_object('reason','dispose_install')); END IF;
 IF inst.state='disposed' THEN RETURN v29_cordis.error_v1('already_terminal',jsonb_build_object('reason','dispose_terminal')); END IF;
 IF inst.state NOT IN ('installed','dispose_pending') THEN RAISE EXCEPTION 'install_state' USING ERRCODE='0A000'; END IF;
 plan:=v29_cordis.dispose_plan(inst.install_id);
 IF plan->>'kind'='missing' THEN RETURN v29_cordis.error_v1('not_found_or_denied',jsonb_build_object('reason','dispose_install')); END IF;
 IF plan->>'kind'='terminal' THEN RETURN v29_cordis.error_v1('already_terminal',jsonb_build_object('reason','dispose_terminal')); END IF;
 IF plan->>'kind'='unsupported' THEN RAISE EXCEPTION '%',plan->>'reason' USING ERRCODE='0A000'; END IF;
 IF plan->>'kind'='budget' THEN RETURN v29_cordis.error_v1('budget_exceeded',jsonb_build_object('reason',plan->>'reason')); END IF;
 IF plan->>'kind'='blocked_unknown' THEN RETURN v29_cordis.error_v1('blocked_unknown',jsonb_build_object('reason',plan->>'reason')); END IF;
 IF plan->>'kind'='deferred' THEN RETURN v29_cordis.empty_success(); END IF;
 RETURN v29_cordis.dispose_delta(inst.install_id);
END $$;
CREATE FUNCTION v29_cordis.listener_decl_valid(p_item jsonb,p_contracts jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce(v29_cordis.exact_keys(p_item,ARRAY['listener_id','event','mode','priority',
   'filter','exec','contract_version','sync_reads'])
  AND v29_cordis.listener_desc_valid(p_item-'contract_version',p_contracts,p_item->>'contract_version'),false)
$$;
CREATE FUNCTION v29_cordis.manifest_shape_valid(p_manifest jsonb,p_contracts jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE item jsonb; key text; seen text[]:=ARRAY[]::text[]; v_keys text[]:=ARRAY['requires','provides','priority','check'];
BEGIN
 IF p_manifest ? 'listeners' THEN v_keys:=v_keys||ARRAY['listeners']; END IF;
 IF NOT coalesce(v29_cordis.exact_keys(p_manifest,v_keys),false)
  OR jsonb_typeof(p_manifest->'requires')<>'array'
  OR jsonb_typeof(p_manifest->'provides')<>'array'
  OR jsonb_array_length(p_manifest->'requires')>256
  OR jsonb_array_length(p_manifest->'provides')>256
  OR NOT v29_cordis.json_int(p_manifest->'priority',-2147483648,2147483647)
  OR jsonb_typeof(p_manifest->'check')<>'object'
  OR NOT coalesce(v29_cordis.contracts_valid(p_contracts),false) THEN RETURN false; END IF;
 FOR item IN SELECT value FROM jsonb_array_elements(p_manifest->'requires') LOOP
  IF NOT v29_cordis.json_key(item) OR (item#>>'{}')=ANY(seen) THEN RETURN false; END IF;
  seen:=array_append(seen,item#>>'{}');
 END LOOP;
 seen:=ARRAY[]::text[];
 FOR item IN SELECT value FROM jsonb_array_elements(p_manifest->'provides') LOOP
  IF NOT coalesce(v29_cordis.exact_keys(item,ARRAY['key','descriptor','contract_version']),false)
   OR NOT v29_cordis.json_key(item->'key') OR NOT v29_cordis.json_text(item->'contract_version')
   OR jsonb_typeof(item->'descriptor')<>'object'
   OR NOT v29_cordis.json_text(item->'descriptor'->'capability')
   OR (item->>'key')=ANY(seen) THEN RETURN false; END IF;
  seen:=array_append(seen,item->>'key');
  IF NOT (p_contracts ? (item->'descriptor'->>'capability'))
   OR p_contracts->(item->'descriptor'->>'capability')->>'contract_version' IS DISTINCT FROM item->>'contract_version' THEN
   RETURN false;
  END IF;
 END LOOP;
 IF p_manifest ? 'listeners' THEN
  IF jsonb_typeof(p_manifest->'listeners')<>'array'
   OR jsonb_array_length(p_manifest->'listeners')>16 THEN RETURN false; END IF;
  seen:=ARRAY[]::text[];
  FOR item IN SELECT value FROM jsonb_array_elements(p_manifest->'listeners') LOOP
   IF NOT v29_cordis.listener_decl_valid(item,p_contracts)
    OR (item->>'listener_id')=ANY(seen) THEN RETURN false; END IF;
   seen:=array_append(seen,item->>'listener_id');
  END LOOP;
 END IF;
 FOR key IN SELECT jsonb_object_keys(p_manifest->'check') LOOP
  IF NOT (p_manifest->'requires' @> jsonb_build_array(key))
   OR NOT coalesce(v29_cordis.check_policy_valid(p_manifest->'check'->key),false) THEN RETURN false; END IF;
 END LOOP;
 RETURN true;
END $$;
CREATE FUNCTION v29_cordis.p6_delta(p_effect_id uuid,p_fiber uuid) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE plan jsonb; f v29_cordis.fibers%ROWTYPE; ep v29_cordis.episodes%ROWTYPE;
 ids jsonb; run_ids jsonb; act_ids jsonb; seq_from bigint; seq_through bigint;
BEGIN
 plan:=v29_cordis.p6_plan(p_effect_id,p_fiber);
 SELECT * INTO f FROM v29_cordis.fibers WHERE fiber_id=p_fiber;
 SELECT * INTO ep FROM v29_cordis.episodes WHERE episode_id=f.current_episode_id AND fiber_id=f.fiber_id;
 IF plan->>'kind'='inverse' THEN
  ids:=plan->'contribution_ids';
  SELECT max(seq),min(seq) INTO seq_from,seq_through FROM v29_cordis.contributions
   WHERE contribution_id IN (SELECT jsonb_array_elements_text(ids)::uuid);
  IF seq_from IS NULL THEN RETURN NULL; END IF;
  RETURN jsonb_build_object('domain',jsonb_build_array(jsonb_build_object('op','contribution_inverse',
    'fiber_id',to_jsonb(f.fiber_id),'episode_id',to_jsonb(ep.episode_id),'contribution_ids',ids)),
   'receipt',jsonb_build_object('status','succeeded'),
   'events',jsonb_build_array(jsonb_build_object('entity_type','fiber','entity_id',to_jsonb(f.fiber_id),
    'event_kind','contributions_released','payload',jsonb_build_object('episode_id',to_jsonb(ep.episode_id),
     'contribution_ids',ids,'seq_from',to_jsonb(seq_from),'seq_through',to_jsonb(seq_through)))),
   'successors',v29_cordis.reconcile_successor(f.fiber_id,f.control_seq));
 ELSIF plan->>'kind'='pins_release' THEN
  run_ids:=plan->'run_pin_ids'; act_ids:=plan->'activation_pin_ids';
  RETURN jsonb_build_object('domain',jsonb_build_array(jsonb_build_object('op','pins_release',
    'fiber_id',to_jsonb(f.fiber_id),'episode_id',to_jsonb(ep.episode_id),'pin_ids',run_ids||act_ids)),
   'receipt',jsonb_build_object('status','succeeded'),
   'events',jsonb_build_array(jsonb_build_object('entity_type','fiber','entity_id',to_jsonb(f.fiber_id),
    'event_kind','pins_released','payload',jsonb_build_object('episode_id',to_jsonb(ep.episode_id),
     'activation_pin_ids',act_ids,'run_pin_ids',run_ids))),
   'successors',v29_cordis.reconcile_successor(f.fiber_id,f.control_seq));
 ELSIF plan->>'kind'='close' THEN
  IF ep.episode_id IS NULL OR ep.outcome IS NULL
   OR NOT v29_cordis.json_int(ep.iterator->'control_seq',0,9223372036854775807) THEN
   RETURN NULL; END IF;
  RETURN jsonb_build_object('domain',jsonb_build_array(jsonb_build_object('op','episode_close',
    'fiber_id',to_jsonb(f.fiber_id),'episode_id',to_jsonb(ep.episode_id))),
   'receipt',jsonb_build_object('status','succeeded'),
   'events',jsonb_build_array(jsonb_build_object('entity_type','fiber','entity_id',to_jsonb(f.fiber_id),
    'event_kind','episode_closed','payload',jsonb_build_object('episode_id',to_jsonb(ep.episode_id),
     'epoch',to_jsonb(ep.epoch),'outcome',to_jsonb(ep.outcome),
     'control_seq',to_jsonb((ep.iterator->>'control_seq')::bigint)))),
   'successors','[]'::jsonb);
 END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.run_binding_desc(p_run uuid,p_pin uuid,p_key text) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE r v29_cordis.runs%ROWTYPE; c v29_cordis.contributions%ROWTYPE; frozen text; frozen_cv text; eff jsonb;
BEGIN
 SELECT * INTO r FROM v29_cordis.runs WHERE run_id=p_run;
 IF NOT FOUND THEN RETURN jsonb_build_object('available',false,'reason','run'); END IF;
 SELECT ct.* INTO c FROM v29_cordis.pins p JOIN v29_cordis.contributions ct
  ON ct.contribution_id=p.contribution_id
  WHERE p.pin_id=p_pin AND p.consumer_run_id=p_run AND p.key=p_key AND ct.key=p_key
   AND p.released_at IS NULL AND ct.released_at IS NULL;
 IF NOT FOUND THEN RETURN jsonb_build_object('available',false,'reason','pin'); END IF;
 SELECT e.value->>'descriptor_digest',e.value->>'contract_version' INTO frozen,frozen_cv
  FROM v29_cordis.episodes ep CROSS JOIN LATERAL jsonb_each(ep.committed_view) e
  WHERE ep.episode_id=r.owner_episode_id AND e.key=p_key;
 IF frozen IS NULL THEN RETURN jsonb_build_object('available',false,'reason','view'); END IF;
 eff:=v29_cordis.descriptor_effective(r.scope_id,
  coalesce(v29_cordis.service_realm(r.scope_id,p_key),'root'),p_key,
  c.descriptor,c.contract_version);
 IF NOT coalesce((eff->>'available')::boolean,false)
  OR c.contract_version IS DISTINCT FROM frozen_cv
  OR eff->>'descriptor_digest' IS DISTINCT FROM frozen THEN
  RETURN jsonb_build_object('available',false,'reason','effective'); END IF;
 RETURN jsonb_build_object('available',true,'descriptor',eff->'descriptor',
  'descriptor_digest',frozen,'contract_version',c.contract_version,
  'capability',eff->'descriptor'->>'capability');
END $$;
CREATE FUNCTION v29_cordis.run_bindings(p_episode uuid) RETURNS jsonb
LANGUAGE sql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce(jsonb_agg(jsonb_build_object(
  'key',e.key,'contribution_id',c.contribution_id,'provider_fiber_id',c.fiber_id,
  'provider_episode_id',c.episode_id,'provider_epoch',pe.epoch,
  'descriptor_digest',e.value->>'descriptor_digest',
  'capability',x.eff->'descriptor'->>'capability','contract_version',c.contract_version,
  'contract',i.contracts->(x.eff->'descriptor'->>'capability')) ORDER BY e.key),'[]'::jsonb)
 FROM v29_cordis.episodes ep
 JOIN v29_cordis.fibers cf ON cf.fiber_id=ep.fiber_id
 CROSS JOIN LATERAL jsonb_each(ep.committed_view) e
 JOIN v29_cordis.contributions c ON c.contribution_id=(e.value->>'contribution_id')::uuid
 JOIN v29_cordis.episodes pe ON pe.episode_id=c.episode_id
 JOIN v29_cordis.fibers pf ON pf.fiber_id=c.fiber_id
 JOIN v29_cordis.installs i ON i.install_id=pf.install_id
 CROSS JOIN LATERAL v29_cordis.descriptor_effective(cf.scope_id,
  coalesce(v29_cordis.service_realm(cf.scope_id,e.key),'root'),e.key,
  c.descriptor,c.contract_version) x(eff)
 WHERE ep.episode_id=p_episode AND ep.closed_at IS NULL
  AND c.released_at IS NULL AND c.contract_version=e.value->>'contract_version'
  AND x.eff->>'available'='true'
  AND x.eff->>'descriptor_digest'=e.value->>'descriptor_digest'
  AND x.eff->'descriptor'->>'capability' IN ('model_call','tool_call')
  AND i.contracts ? (x.eff->'descriptor'->>'capability')
$$;
CREATE FUNCTION v29_cordis.run_digests(p_run uuid) RETURNS jsonb
LANGUAGE sql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT v29_cordis.run_digests_of(coalesce(jsonb_agg(jsonb_build_object(
  'key',p.key,'descriptor_digest',e.value->>'descriptor_digest') ORDER BY p.key),'[]'::jsonb))
 FROM v29_cordis.runs r
 JOIN v29_cordis.episodes ep ON ep.episode_id=r.owner_episode_id
 JOIN v29_cordis.pins p ON p.consumer_run_id=r.run_id AND p.released_at IS NULL
 JOIN v29_cordis.contributions c ON c.contribution_id=p.contribution_id
 CROSS JOIN LATERAL v29_cordis.descriptor_effective(r.scope_id,
  coalesce(v29_cordis.service_realm(r.scope_id,p.key),'root'),p.key,
  c.descriptor,c.contract_version) x(eff)
 CROSS JOIN LATERAL jsonb_each(ep.committed_view) e
 WHERE r.run_id=p_run AND e.key=p.key AND c.released_at IS NULL
  AND c.contract_version=e.value->>'contract_version'
  AND x.eff->>'available'='true'
  AND x.eff->>'descriptor_digest'=e.value->>'descriptor_digest'
$$;
CREATE FUNCTION v29_cordis.run_settle_facts(p_eff v29_cordis.effects,p_r v29_cordis.runs,p_outcome jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE body jsonb:=p_outcome->'body'; pin_id uuid; pin_key text; pin_contrib uuid; pin_released timestamptz;
 newr int; live int:=0; fact jsonb; red jsonb; desc_ jsonb; b jsonb;
BEGIN
 IF p_outcome->>'class' NOT IN ('success','failure') THEN RETURN v29_cordis.error_v1('invalid_outcome'); END IF;
 IF p_eff.kind='tool_call' AND (p_r.state->>'phase'<>'tools' OR NOT EXISTS(
  SELECT 1 FROM jsonb_array_elements(p_r.state->'batch') bs WHERE bs->>'ordinal'=p_eff.ordinal::text
   AND bs->>'key'=p_eff.input->>'key' AND bs->>'call_id'=p_eff.input->>'call_id')) THEN
  RETURN v29_cordis.error_v1('invalid_outcome'); END IF;
 IF NOT coalesce(CASE p_eff.kind
  WHEN 'model_call' THEN v29_cordis.exact_keys(p_eff.input,
   ARRAY['v','run_id','pin_id','key','digests','contract'])
  ELSE v29_cordis.exact_keys(p_eff.input,
   ARRAY['v','run_id','pin_id','key','descriptor_digest','call_id','args','contract']) END,false)
  OR p_eff.input->'v'<>'1'::jsonb OR NOT v29_cordis.json_uuid(p_eff.input->'run_id')
  OR (p_eff.input->>'run_id')::uuid<>p_r.run_id OR NOT v29_cordis.json_uuid(p_eff.input->'pin_id')
  OR NOT v29_cordis.json_text(p_eff.input->'key')
  OR (p_eff.kind='tool_call' AND (NOT v29_cordis.json_hex64(p_eff.input->'descriptor_digest')
   OR NOT v29_cordis.json_text(p_eff.input->'call_id') OR jsonb_typeof(p_eff.input->'args')<>'object'))
  OR NOT coalesce(v29_cordis.exact_keys(p_eff.input->'contract',
   ARRAY['contract_version','handler_digest']),false)
  OR NOT v29_cordis.run_state_valid(p_r.state) THEN RETURN v29_cordis.error_v1('invalid_outcome'); END IF;
 SELECT p.pin_id,p.key,p.contribution_id,p.released_at,mc.descriptor
  INTO pin_id,pin_key,pin_contrib,pin_released,desc_
  FROM v29_cordis.pins p JOIN v29_cordis.contributions mc ON mc.contribution_id=p.contribution_id
  WHERE p.pin_id=(p_eff.input->>'pin_id')::uuid AND p.consumer_run_id=p_r.run_id AND p.key=p_eff.input->>'key';
 IF NOT FOUND THEN RETURN v29_cordis.error_v1('invalid_outcome'); END IF;
 IF pin_released IS NOT NULL OR NOT v29_cordis.pin_readable(pin_id) THEN
  RETURN v29_cordis.error_v1('dependency_unresolved'); END IF;
 IF p_eff.kind='model_call' THEN
  IF p_eff.input->'digests' IS DISTINCT FROM v29_cordis.run_digests(p_r.run_id)
   OR NOT v29_cordis.model_receipt_valid(p_outcome->>'class',body) THEN
   RETURN v29_cordis.error_v1('invalid_outcome'); END IF;
 ELSE
  b:=v29_cordis.run_binding_desc(p_r.run_id,pin_id,p_eff.input->>'key');
  IF desc_->>'capability'<>'tool_call'
   OR NOT coalesce((b->>'available')::boolean,false)
   OR b->>'descriptor_digest'<>p_eff.input->>'descriptor_digest' THEN
   RETURN v29_cordis.error_v1('dependency_unresolved'); END IF;
  IF NOT v29_cordis.tool_receipt_valid(p_outcome->>'class',body) THEN
   RETURN v29_cordis.error_v1('invalid_outcome'); END IF;
  SELECT count(*) INTO live FROM v29_cordis.effects x WHERE x.parent_effect_id=p_eff.parent_effect_id
   AND x.kind='tool_call' AND x.status IN ('ready','claimed') AND x.effect_id<>p_eff.effect_id;
 END IF;
 IF p_r.remaining_steps<1 THEN RETURN v29_cordis.error_v1('budget_exceeded'); END IF;
 newr:=p_r.remaining_steps-1;
 fact:=jsonb_build_object('v',1,'effect_kind',p_eff.kind,'class',p_outcome->>'class',
  'receipt',body,'remaining_steps',newr,'tools',(SELECT coalesce(jsonb_agg(jsonb_build_object(
   'key',p.key,'pin_id',p.pin_id) ORDER BY p.key),'[]'::jsonb) FROM v29_cordis.pins p
    JOIN v29_cordis.contributions mc ON mc.contribution_id=p.contribution_id WHERE p.consumer_run_id=p_r.run_id
     AND p.released_at IS NULL AND mc.descriptor->>'capability'='tool_call'),'live_siblings',live,
  'unknown_in_run',EXISTS(SELECT 1 FROM v29_cordis.effects x WHERE x.run_id=p_r.run_id AND x.status='unknown'));
 red:=v29_cordis.reduce_chat_tool(p_r.state,fact);
 IF red ? 'invalid' THEN RETURN v29_cordis.error_v1('invalid_outcome'); END IF;
 RETURN jsonb_build_object('newr',newr,'state',red->'state','intents',red->'intents',
  'status',CASE p_outcome->>'class' WHEN 'success' THEN 'succeeded' ELSE 'failed' END);
END $$;
CREATE FUNCTION v29_cordis.run_successor_binding(p_run uuid,p_key text,p_cap text) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE pin_id uuid; pin_key text; pin_contrib uuid; pin_desc jsonb; contract jsonb; b jsonb;
BEGIN
 SELECT p.pin_id,p.key,p.contribution_id,mc.descriptor
  INTO pin_id,pin_key,pin_contrib,pin_desc
  FROM v29_cordis.pins p JOIN v29_cordis.contributions mc ON mc.contribution_id=p.contribution_id
  WHERE p.consumer_run_id=p_run AND p.released_at IS NULL AND mc.released_at IS NULL
   AND mc.descriptor->>'capability'=p_cap
   AND (p_key IS NULL OR p.key=p_key)
   AND (p_cap<>'model_call' OR v29_cordis.pin_readable(p.pin_id));
 IF NOT FOUND THEN RETURN v29_cordis.error_v1('dependency_unresolved'); END IF;
 SELECT i.contracts->p_cap INTO contract
  FROM v29_cordis.contributions cc JOIN v29_cordis.fibers f ON f.fiber_id=cc.fiber_id
  JOIN v29_cordis.installs i ON i.install_id=f.install_id WHERE cc.contribution_id=pin_contrib;
 IF contract IS NULL THEN RETURN v29_cordis.error_v1('invalid_outcome'); END IF;
 b:=v29_cordis.run_binding_desc(p_run,pin_id,pin_key);
 IF NOT coalesce((b->>'available')::boolean,false)
  OR b->>'capability' IS DISTINCT FROM p_cap THEN
  RETURN v29_cordis.error_v1('dependency_unresolved'); END IF;
 RETURN jsonb_build_object('pin_id',to_jsonb(pin_id),'key',pin_key,
  'descriptor_digest',b->>'descriptor_digest',
  'contract',jsonb_build_object('contract_version',contract->>'contract_version',
   'handler_digest',contract->>'handler_digest'));
END $$;
CREATE FUNCTION v29_cordis.run_successors(p_eff v29_cordis.effects,p_intents jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE it jsonb; out jsonb:='[]'::jsonb; b jsonb;
BEGIN
 FOR it IN SELECT value FROM jsonb_array_elements(p_intents) LOOP
  IF it->>'type' NOT IN ('emit_tool','emit_model') THEN CONTINUE; END IF;
  b:=v29_cordis.run_successor_binding(p_eff.run_id,
   CASE WHEN it->>'type'='emit_tool' THEN it->>'key' END,
   CASE WHEN it->>'type'='emit_tool' THEN 'tool_call' ELSE 'model_call' END);
  IF b ? 'error' THEN RETURN b; END IF;
  IF it->>'type'='emit_tool' THEN
   out:=out||jsonb_build_array(jsonb_build_object('ordinal',(it->>'ordinal')::int,'kind','tool_call',
    'input',jsonb_build_object('v',1,'run_id',to_jsonb(p_eff.run_id),'pin_id',b->'pin_id',
     'key',b->>'key','descriptor_digest',b->>'descriptor_digest','call_id',it->>'call_id',
     'args',it->'args','contract',b->'contract')));
  ELSE
   out:=jsonb_build_array(jsonb_build_object('ordinal',0,'kind','model_call','input',
    jsonb_build_object('v',1,'run_id',to_jsonb(p_eff.run_id),'pin_id',b->'pin_id',
     'key',b->>'key','digests',v29_cordis.run_digests(p_eff.run_id),'contract',b->'contract')));
  END IF;
 END LOOP;
 RETURN out;
END $$;
CREATE FUNCTION v29_cordis.settlement_seed(p_effect_id uuid) RETURNS jsonb
LANGUAGE sql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 WITH eff AS (SELECT * FROM v29_cordis.effects WHERE effect_id=p_effect_id),
 rb AS (SELECT b FROM eff CROSS JOIN LATERAL jsonb_array_elements(
   CASE WHEN eff.kind='run_start' THEN v29_cordis.run_bindings(eff.episode_id)
    ELSE '[]'::jsonb END) b),
 rp AS (SELECT p.pin_id AS pin,c.contribution_id AS contrib,c.episode_id AS ep FROM eff
   JOIN v29_cordis.pins p ON p.consumer_run_id=eff.run_id AND p.released_at IS NULL
   JOIN v29_cordis.contributions c ON c.contribution_id=p.contribution_id
   WHERE eff.kind IN ('model_call','tool_call') AND eff.run_id IS NOT NULL),
 lc AS (SELECT d.effect_id AS disp,jsonb_array_elements(d.input->'listeners') AS item
   FROM eff JOIN v29_cordis.effects d ON d.effect_id=eff.parent_effect_id AND d.kind='dispatch'
   WHERE eff.kind='listener_call'), seed AS (
  SELECT 'effects'::text AS t,p_effect_id::text AS id
  UNION ALL SELECT 'effects',eff.parent_effect_id::text FROM eff WHERE eff.kind='listener_call'
  UNION ALL SELECT 'effects',x.effect_id::text FROM eff JOIN v29_cordis.effects x
   ON x.parent_effect_id=eff.parent_effect_id AND x.kind='listener_call' WHERE eff.kind='listener_call'
  UNION ALL SELECT 'contributions',item->>'contribution_id' FROM lc
  UNION ALL SELECT 'fibers',item->>'provider_fiber_id' FROM lc
  UNION ALL SELECT 'episodes',item->>'provider_episode_id' FROM lc
  UNION ALL SELECT 'pins',p.pin_id::text FROM lc JOIN v29_cordis.pins p
   ON p.consumer_fiber_id=(item->>'provider_fiber_id')::uuid
    AND p.consumer_episode_id=(item->>'provider_episode_id')::uuid AND p.released_at IS NULL
  UNION ALL SELECT 'contributions',b->>'contribution_id' FROM rb
  UNION ALL SELECT 'fibers',b->>'provider_fiber_id' FROM rb
  UNION ALL SELECT 'episodes',b->>'provider_episode_id' FROM rb
  UNION ALL SELECT 'runs',eff.run_id::text FROM eff
   WHERE eff.kind IN ('model_call','tool_call') AND eff.run_id IS NOT NULL
  UNION ALL SELECT 'pins',pin::text FROM rp
  UNION ALL SELECT 'contributions',contrib::text FROM rp
  UNION ALL SELECT 'episodes',ep::text FROM rp
 )
 SELECT coalesce(jsonb_agg(jsonb_build_object('t',t,'id',id) ORDER BY t,id),'[]'::jsonb)
 FROM (SELECT DISTINCT t,id FROM seed) q
$$;
CREATE FUNCTION v29_cordis.validate_delta(p_delta jsonb,p_class text,p_structure_only boolean DEFAULT false,
 p_kind text DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE item jsonb; sub jsonb; op text; ordinal int; ordinals int[]:=ARRAY[]::int[]; status text;
 n_scope int:=0; n_install int:=0; n_fiber int:=0; n_begin int:=0; n_service int:=0; n_child int:=0; n_listener int:=0;
 n_progress int:=0; n_control int:=0; n_activate int:=0; n_dispose int:=0; n_retire int:=0;
 n_close_start int:=0; n_withdraw int:=0; n_inverse int:=0; n_pin_release int:=0; n_close_ep int:=0;
 i int;
BEGIN
 IF NOT coalesce(v29_cordis.exact_keys(p_delta,ARRAY['domain','receipt','events','successors']),false)
  OR jsonb_typeof(p_delta->'domain')<>'array' OR jsonb_typeof(p_delta->'events')<>'array'
  OR jsonb_typeof(p_delta->'successors')<>'array' OR NOT coalesce(v29_cordis.exact_keys(p_delta->'receipt',ARRAY['status']),false) THEN
  RETURN v29_cordis.error_v1('invalid_outcome');
 END IF;
 status:=CASE p_class WHEN 'command' THEN 'succeeded' WHEN 'success' THEN 'succeeded' WHEN 'failure' THEN 'failed' WHEN 'unknown' THEN 'unknown' END;
 IF status IS NULL OR p_delta->'receipt'->>'status' IS DISTINCT FROM status
  OR jsonb_array_length(p_delta->'events')>1 OR jsonb_array_length(p_delta->'successors')>16
  OR jsonb_array_length(p_delta->'domain')>512 THEN
  RETURN v29_cordis.error_v1('invalid_outcome');
 END IF;
 FOR item IN SELECT value FROM jsonb_array_elements(p_delta->'events') LOOP
  IF NOT coalesce(v29_cordis.exact_keys(item,ARRAY['entity_type','entity_id','event_kind','payload']),false)
   OR jsonb_typeof(item->'entity_type')<>'string' OR jsonb_typeof(item->'event_kind')<>'string'
   OR NOT v29_cordis.json_uuid(item->'entity_id') OR NOT v29_cordis.event_payload_valid(item->>'event_kind',item->'payload') THEN
   RETURN v29_cordis.error_v1('invalid_outcome');
  END IF;
 END LOOP;
 FOR item IN SELECT value FROM jsonb_array_elements(p_delta->'successors') LOOP
  IF NOT coalesce(v29_cordis.exact_keys(item,ARRAY['ordinal','kind','input']),false)
   OR NOT v29_cordis.json_int(item->'ordinal',0,15) OR jsonb_typeof(item->'kind')<>'string'
   OR jsonb_typeof(item->'input')<>'object'
   OR item->>'kind'<>ALL(ARRAY['dispatch','listener_call','model_call','tool_call','run_start','host_io','command_reconcile']) THEN
   RETURN v29_cordis.error_v1('invalid_outcome');
  END IF;
  ordinal:=(item->>'ordinal')::int;
  IF ordinal=ANY(ordinals) THEN RETURN v29_cordis.error_v1('invalid_outcome'); END IF;
  ordinals:=array_append(ordinals,ordinal);
  IF item->>'kind'='command_reconcile' THEN
   IF ordinal<>0 OR NOT coalesce(v29_cordis.exact_keys(item->'input',ARRAY['fiber_id','action','expected_control_seq']),false)
    OR NOT v29_cordis.json_uuid(item->'input'->'fiber_id')
    OR item->'input'->>'action' IS DISTINCT FROM 'advance'
    OR NOT v29_cordis.json_int(item->'input'->'expected_control_seq',0,9223372036854775807) THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF item->>'kind'='run_start' THEN
   IF ordinal<>0 OR NOT coalesce(v29_cordis.exact_keys(item->'input',ARRAY['v','fiber_id','episode_id','contract']),false)
    OR item->'input'->'v'<>'1'::jsonb OR NOT v29_cordis.json_uuid(item->'input'->'fiber_id')
    OR NOT v29_cordis.json_uuid(item->'input'->'episode_id')
    OR NOT coalesce(v29_cordis.exact_keys(item->'input'->'contract',ARRAY['contract_version','handler_digest']),false)
    OR NOT v29_cordis.json_text(item->'input'->'contract'->'contract_version')
    OR NOT v29_cordis.json_hex64(item->'input'->'contract'->'handler_digest') THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF item->>'kind'='model_call' THEN
   IF NOT coalesce(v29_cordis.exact_keys(item->'input',ARRAY['v','run_id','pin_id','key','digests','contract']),false)
    OR item->'input'->'v'<>'1'::jsonb OR NOT v29_cordis.json_uuid(item->'input'->'run_id')
    OR NOT v29_cordis.json_uuid(item->'input'->'pin_id') OR NOT v29_cordis.json_text(item->'input'->'key')
    OR NOT coalesce(v29_cordis.exact_keys(item->'input'->'digests',ARRAY['policy','schema','toolset']),false)
    OR NOT v29_cordis.json_hex64(item->'input'->'digests'->'policy')
    OR NOT v29_cordis.json_hex64(item->'input'->'digests'->'schema')
    OR NOT v29_cordis.json_hex64(item->'input'->'digests'->'toolset')
    OR NOT coalesce(v29_cordis.exact_keys(item->'input'->'contract',ARRAY['contract_version','handler_digest']),false)
    OR NOT v29_cordis.json_text(item->'input'->'contract'->'contract_version')
    OR NOT v29_cordis.json_hex64(item->'input'->'contract'->'handler_digest') THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF item->>'kind'='dispatch' THEN
   IF NOT coalesce(v29_cordis.exact_keys(item->'input',ARRAY['v','dispatch_id','event','mode',
     'params','bail','listeners']),false)
    OR item->'input'->'v'<>'1'::jsonb OR NOT v29_cordis.json_uuid(item->'input'->'dispatch_id')
    OR item->'input'->>'event'<>'fiber.activated' OR jsonb_typeof(item->'input'->'listeners')<>'array' THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF item->>'kind'='tool_call' THEN
   IF NOT coalesce(v29_cordis.exact_keys(item->'input',ARRAY['v','run_id','pin_id','key',
     'descriptor_digest','call_id','args','contract']),false)
    OR item->'input'->'v'<>'1'::jsonb OR NOT v29_cordis.json_uuid(item->'input'->'run_id')
    OR NOT v29_cordis.json_uuid(item->'input'->'pin_id') OR NOT v29_cordis.json_text(item->'input'->'key')
    OR NOT v29_cordis.json_hex64(item->'input'->'descriptor_digest')
    OR NOT v29_cordis.json_text(item->'input'->'call_id')
    OR jsonb_typeof(item->'input'->'args')<>'object'
    OR NOT coalesce(v29_cordis.exact_keys(item->'input'->'contract',ARRAY['contract_version','handler_digest']),false)
    OR NOT v29_cordis.json_text(item->'input'->'contract'->'contract_version')
    OR NOT v29_cordis.json_hex64(item->'input'->'contract'->'handler_digest') THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  END IF;
 END LOOP;
 FOR item IN SELECT value FROM jsonb_array_elements(p_delta->'domain') LOOP
  IF jsonb_typeof(item)<>'object' OR jsonb_typeof(item->'op')<>'string' THEN
   RETURN v29_cordis.error_v1('invalid_outcome');
  END IF;
  op:=item->>'op';
  IF op='scope_create' THEN
   n_scope:=n_scope+1;
   IF n_scope>1 OR NOT coalesce(
     v29_cordis.exact_keys(item,ARRAY['op','id','parent_id','realm_overrides'])
     OR v29_cordis.exact_keys(item,ARRAY['op','id','parent_id','realm_overrides','intercept']),false)
    OR NOT v29_cordis.json_uuid(item->'id')
    OR NOT (item->'parent_id'='null'::jsonb OR v29_cordis.json_uuid(item->'parent_id'))
    OR jsonb_typeof(item->'realm_overrides')<>'object'
    OR (item ? 'intercept' AND NOT v29_cordis.scope_intercept_valid(item->'intercept')) THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
   IF EXISTS(SELECT 1 FROM jsonb_each(item->'realm_overrides') e
     WHERE jsonb_typeof(e.value)<>'string' OR length(e.value#>>'{}') NOT BETWEEN 1 AND 128) THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF op='install_create' THEN
   n_install:=n_install+1;
   IF n_install>1 OR NOT coalesce(v29_cordis.exact_keys(item,ARRAY['op','id','scope_id','owner_fiber_id',
     'owner_episode_id','identity','version','manifest','artifact_digest','artifact_kind','contracts','policy_ref','overlay']),false)
    OR NOT v29_cordis.json_uuid(item->'id') OR NOT v29_cordis.json_uuid(item->'scope_id')
    OR NOT ((item->'owner_fiber_id'='null'::jsonb AND item->'owner_episode_id'='null'::jsonb)
         OR (v29_cordis.json_uuid(item->'owner_fiber_id') AND v29_cordis.json_uuid(item->'owner_episode_id')))
    OR NOT v29_cordis.json_text(item->'identity') OR NOT v29_cordis.json_text(item->'version')
    OR jsonb_typeof(item->'manifest')<>'object' OR NOT v29_cordis.json_hex64(item->'artifact_digest')
    OR jsonb_typeof(item->'artifact_kind')<>'string'
    OR item->>'artifact_kind' NOT IN ('wasm_component','process_invoke')
    OR jsonb_typeof(item->'contracts')<>'object' OR jsonb_typeof(item->'overlay')<>'object'
    OR v29_cordis.install_overlay_valid(item->'manifest',item->'overlay',item->'contracts') IS NOT NULL
    OR NOT (item->'policy_ref'='null'::jsonb
         OR (jsonb_typeof(item->'policy_ref')='string' AND length(item->'policy_ref'#>>'{}') BETWEEN 1 AND 128)) THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF op='fiber_create' THEN
   n_fiber:=n_fiber+1;
   IF n_fiber>1 OR NOT coalesce(v29_cordis.exact_keys(item,ARRAY['op','id','install_id','owner_id',
     'owner_episode_id','scope_id']),false)
    OR NOT v29_cordis.json_uuid(item->'id') OR NOT v29_cordis.json_uuid(item->'install_id')
    OR NOT v29_cordis.json_uuid(item->'scope_id')
    OR NOT ((item->'owner_id'='null'::jsonb AND item->'owner_episode_id'='null'::jsonb)
         OR (v29_cordis.json_uuid(item->'owner_id') AND v29_cordis.json_uuid(item->'owner_episode_id'))) THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF op='fiber_control' THEN
   n_control:=n_control+1;
   IF n_control>1 OR NOT coalesce(v29_cordis.exact_keys(item,ARRAY['op','fiber_id','want_on','control_seq']),false)
    OR NOT v29_cordis.json_uuid(item->'fiber_id') OR jsonb_typeof(item->'want_on')<>'boolean'
    OR NOT v29_cordis.json_int(item->'control_seq',0,9223372036854775807) THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF op='episode_begin' THEN
   n_begin:=n_begin+1;
   IF n_begin>1 OR NOT coalesce(v29_cordis.exact_keys(item,ARRAY['op','id','fiber_id','epoch',
     'committed_view','iterator','pins']),false)
    OR NOT v29_cordis.json_uuid(item->'id') OR NOT v29_cordis.json_uuid(item->'fiber_id')
    OR NOT v29_cordis.json_int(item->'epoch',1,2147483647)
    OR jsonb_typeof(item->'committed_view')<>'object' OR jsonb_typeof(item->'iterator')<>'object'
    OR jsonb_typeof(item->'pins')<>'array' OR jsonb_array_length(item->'pins')>256 THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
   IF NOT coalesce(v29_cordis.exact_keys(item->'iterator',ARRAY['v','next_index','registered_through','control_seq']),false)
    OR item->'iterator'->'v' IS DISTINCT FROM '1'::jsonb
    OR NOT v29_cordis.json_int(item->'iterator'->'next_index',0,2147483647)
    OR NOT v29_cordis.json_int(item->'iterator'->'registered_through',-1,2147483647)
    OR NOT v29_cordis.json_int(item->'iterator'->'control_seq',0,9223372036854775807) THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
   IF EXISTS(SELECT 1 FROM jsonb_each(item->'committed_view') e WHERE
     NOT coalesce(v29_cordis.exact_keys(e.value,ARRAY['contribution_id','provider_fiber_id',
       'provider_episode_id','provider_epoch','descriptor_digest','contract_version']),false)
     OR NOT v29_cordis.json_uuid(e.value->'contribution_id')
     OR NOT v29_cordis.json_uuid(e.value->'provider_fiber_id')
     OR NOT v29_cordis.json_uuid(e.value->'provider_episode_id')
     OR NOT v29_cordis.json_int(e.value->'provider_epoch',0,2147483647)
     OR NOT v29_cordis.json_hex64(e.value->'descriptor_digest')
     OR NOT v29_cordis.json_text(e.value->'contract_version')
     OR length(e.key) NOT BETWEEN 1 AND 128) THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
   FOR i IN 0..jsonb_array_length(item->'pins')-1 LOOP
    sub:=item->'pins'->i;
    IF NOT coalesce(v29_cordis.exact_keys(sub,ARRAY['id','key','contribution_id',
      'provider_episode_id','provider_epoch']),false)
     OR NOT v29_cordis.json_uuid(sub->'id') OR NOT v29_cordis.json_text(sub->'key')
     OR NOT v29_cordis.json_uuid(sub->'contribution_id')
     OR NOT v29_cordis.json_uuid(sub->'provider_episode_id')
     OR NOT v29_cordis.json_int(sub->'provider_epoch',0,2147483647)
     OR NOT (item->'committed_view' ? (sub->>'key'))
     OR EXISTS(SELECT 1 FROM jsonb_array_elements(item->'pins') p
       WHERE p->>'key'=sub->>'key' AND p<>sub) THEN
     RETURN v29_cordis.error_v1('invalid_outcome');
    END IF;
   END LOOP;
   IF (SELECT count(*) FROM jsonb_object_keys(item->'committed_view'))
      <> jsonb_array_length(item->'pins') THEN RETURN v29_cordis.error_v1('invalid_outcome'); END IF;
  ELSIF op='contribution_append' THEN
   IF NOT coalesce(v29_cordis.exact_keys(item,ARRAY['op','id','fiber_id','episode_id','seq','kind',
     'realm','key','descriptor','prev_contribution_id','inverse','contract_version']),false)
    OR NOT v29_cordis.json_uuid(item->'id') OR NOT v29_cordis.json_uuid(item->'fiber_id')
    OR NOT v29_cordis.json_uuid(item->'episode_id') OR NOT v29_cordis.json_int(item->'seq',0,2147483647)
    OR jsonb_typeof(item->'kind')<>'string' OR item->>'kind' NOT IN ('service','listener','child')
    OR jsonb_typeof(item->'descriptor')<>'object'
    OR NOT (item->'prev_contribution_id'='null'::jsonb OR v29_cordis.json_uuid(item->'prev_contribution_id'))
    OR jsonb_typeof(item->'inverse')<>'object' OR NOT v29_cordis.json_text(item->'contract_version') THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
   IF (SELECT count(*) FROM jsonb_array_elements(p_delta->'domain') d
     WHERE d->>'op'='contribution_append' AND d->>'id'=item->>'id')<>1 THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
   IF item->>'kind'='service' THEN
    n_service:=n_service+1;
    IF n_service+n_listener>32 OR NOT v29_cordis.json_text(item->'realm') OR NOT v29_cordis.json_text(item->'key')
     OR item->'prev_contribution_id'<>'null'::jsonb
     OR NOT coalesce(v29_cordis.exact_keys(item->'inverse',ARRAY['op']),false)
     OR item->'inverse'->>'op' IS DISTINCT FROM 'delete_row' THEN
     RETURN v29_cordis.error_v1('invalid_outcome');
    END IF;
   ELSIF item->>'kind'='listener' THEN
    n_listener:=n_listener+1;
    IF n_service+n_listener>32 OR NOT v29_cordis.listener_desc_shape(item->'descriptor')
     OR item->'realm'<>'null'::jsonb OR item->'key'<>'null'::jsonb
     OR item->'prev_contribution_id'<>'null'::jsonb
     OR NOT coalesce(v29_cordis.exact_keys(item->'inverse',ARRAY['op']),false)
     OR item->'inverse'->>'op' IS DISTINCT FROM 'delete_row' THEN
     RETURN v29_cordis.error_v1('invalid_outcome');
    END IF;
   ELSE
    n_child:=n_child+1;
    IF n_child>1 OR item->'realm'<>'null'::jsonb OR item->'key'<>'null'::jsonb
     OR item->'prev_contribution_id'<>'null'::jsonb
     OR NOT coalesce(v29_cordis.exact_keys(item->'inverse',ARRAY['op']),false)
     OR item->'inverse'->>'op' IS DISTINCT FROM 'dispose_child'
     OR NOT coalesce(v29_cordis.exact_keys(item->'descriptor',ARRAY['child_fiber_id']),false)
     OR NOT v29_cordis.json_uuid(item->'descriptor'->'child_fiber_id') THEN
     RETURN v29_cordis.error_v1('invalid_outcome');
    END IF;
   END IF;
  ELSIF op='fiber_retire' THEN
   n_retire:=n_retire+1;
   IF n_retire>1 OR NOT coalesce(v29_cordis.exact_keys(item,ARRAY['op','fiber_id','episode_id']),false)
    OR NOT v29_cordis.json_uuid(item->'fiber_id') OR NOT v29_cordis.json_uuid(item->'episode_id') THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF op='episode_close_start' THEN
   n_close_start:=n_close_start+1;
   IF n_close_start>1 OR NOT coalesce(v29_cordis.exact_keys(item,ARRAY['op','fiber_id','episode_id','outcome','failure']),false)
    OR NOT v29_cordis.json_uuid(item->'fiber_id') OR NOT v29_cordis.json_uuid(item->'episode_id')
    OR NOT v29_cordis.json_text(item->'outcome') OR item->>'outcome' NOT IN ('divert','error','ok')
    OR (item->>'outcome'='error' AND NOT v29_cordis.failure_v1_valid(item->'failure'))
    OR (item->>'outcome'<>'error' AND item->'failure'<>'null'::jsonb) THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF op='contributions_withdraw' THEN
   n_withdraw:=n_withdraw+1;
   IF n_withdraw>1 OR NOT coalesce(v29_cordis.exact_keys(item,ARRAY['op','fiber_id','episode_id','contribution_ids']),false)
    OR NOT v29_cordis.json_uuid(item->'fiber_id') OR NOT v29_cordis.json_uuid(item->'episode_id')
    OR NOT v29_cordis.json_array_valid(item->'contribution_ids','uuid',256)
    OR jsonb_array_length(item->'contribution_ids')=0 THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF op='contribution_inverse' THEN
   n_inverse:=n_inverse+1;
   IF n_inverse>1 OR NOT coalesce(v29_cordis.exact_keys(item,ARRAY['op','fiber_id','episode_id','contribution_ids']),false)
    OR NOT v29_cordis.json_uuid(item->'fiber_id') OR NOT v29_cordis.json_uuid(item->'episode_id')
    OR NOT coalesce(v29_cordis.json_uuid_set(item->'contribution_ids',32),false) THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF op='pins_release' THEN
   n_pin_release:=n_pin_release+1;
   IF n_pin_release>1 OR NOT coalesce(v29_cordis.exact_keys(item,ARRAY['op','fiber_id','episode_id','pin_ids']),false)
    OR NOT v29_cordis.json_uuid(item->'fiber_id') OR NOT v29_cordis.json_uuid(item->'episode_id')
    OR NOT coalesce(v29_cordis.json_uuid_set(item->'pin_ids',32),false) THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF op='episode_close' THEN
   n_close_ep:=n_close_ep+1;
   IF n_close_ep>1 OR NOT coalesce(v29_cordis.exact_keys(item,ARRAY['op','fiber_id','episode_id']),false)
    OR NOT v29_cordis.json_uuid(item->'fiber_id') OR NOT v29_cordis.json_uuid(item->'episode_id') THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF op='episode_progress' THEN
   n_progress:=n_progress+1;
   IF n_progress>1 OR NOT coalesce(v29_cordis.exact_keys(item,ARRAY['op','episode_id','next_index','registered_through']),false)
    OR NOT v29_cordis.json_uuid(item->'episode_id')
    OR NOT v29_cordis.json_int(item->'next_index',0,2147483647)
    OR NOT v29_cordis.json_int(item->'registered_through',-1,2147483647) THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF op='episode_activate' THEN
   n_activate:=n_activate+1;
   IF n_activate>1 OR NOT coalesce(v29_cordis.exact_keys(item,ARRAY['op','episode_id']),false)
    OR NOT v29_cordis.json_uuid(item->'episode_id') THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF op='run_create' THEN
   IF NOT coalesce(v29_cordis.exact_keys(item,ARRAY['op','id','owner_fiber_id','owner_episode_id',
     'scope_id','state','remaining_steps']),false)
    OR NOT v29_cordis.json_uuid(item->'id') OR NOT v29_cordis.json_uuid(item->'owner_fiber_id')
    OR NOT v29_cordis.json_uuid(item->'owner_episode_id') OR NOT v29_cordis.json_uuid(item->'scope_id')
    OR NOT v29_cordis.run_state_valid(item->'state')
    OR NOT v29_cordis.json_int(item->'remaining_steps',1,64) THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF op='run_pin_bind' THEN
   IF NOT coalesce(v29_cordis.exact_keys(item,ARRAY['op','run_id','pins']),false)
    OR NOT v29_cordis.json_uuid(item->'run_id') OR jsonb_typeof(item->'pins')<>'array'
    OR jsonb_array_length(item->'pins') NOT BETWEEN 1 AND 32
    OR EXISTS(SELECT 1 FROM jsonb_array_elements(item->'pins') p
     WHERE NOT coalesce(v29_cordis.exact_keys(p,ARRAY['id','key','contribution_id',
      'provider_episode_id','provider_epoch']),false)
      OR NOT v29_cordis.json_uuid(p->'id') OR NOT v29_cordis.json_text(p->'key')
      OR NOT v29_cordis.json_uuid(p->'contribution_id')
      OR NOT v29_cordis.json_uuid(p->'provider_episode_id')
      OR NOT v29_cordis.json_int(p->'provider_epoch',0,2147483647)) THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF op='run_state' THEN
   IF NOT coalesce(v29_cordis.exact_keys(item,ARRAY['op','run_id','state']),false)
    OR NOT v29_cordis.json_uuid(item->'run_id') OR NOT v29_cordis.run_state_valid(item->'state') THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF op='run_budget' THEN
   IF NOT coalesce(v29_cordis.exact_keys(item,ARRAY['op','run_id','remaining_steps']),false)
    OR NOT v29_cordis.json_uuid(item->'run_id')
    OR NOT v29_cordis.json_int(item->'remaining_steps',0,64) THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF op='run_seal' THEN
   IF NOT coalesce(v29_cordis.exact_keys(item,ARRAY['op','run_id','effect_id','result']),false)
    OR NOT v29_cordis.json_uuid(item->'run_id') OR NOT v29_cordis.json_uuid(item->'effect_id')
    OR NOT coalesce(v29_cordis.exact_keys(item->'result',ARRAY['v','reason','output','dropped_tool_calls']),false)
    OR item->'result'->'v'<>'1'::jsonb
    OR item->'result'->>'reason' NOT IN ('final','budget_exhausted','model_failed')
    OR jsonb_typeof(item->'result'->'output')<>'object'
    OR NOT v29_cordis.json_int(item->'result'->'dropped_tool_calls',0,16) THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF op='install_dispose_request' THEN
   n_dispose:=n_dispose+1;
   IF n_dispose>1 OR NOT coalesce(v29_cordis.exact_keys(item,ARRAY['op','install_id']),false)
    OR NOT v29_cordis.json_uuid(item->'install_id') THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF op='fiber_dispose_request' THEN
   n_dispose:=n_dispose+1;
   IF n_dispose>1 OR NOT coalesce(v29_cordis.exact_keys(item,
     ARRAY['op','install_id','fiber_id','want_on','control_seq']),false)
    OR NOT v29_cordis.json_uuid(item->'install_id') OR NOT v29_cordis.json_uuid(item->'fiber_id')
    OR item->'want_on' IS DISTINCT FROM 'false'::jsonb
    OR NOT v29_cordis.json_int(item->'control_seq',0,9223372036854775807) THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF op='fiber_dispose_finish' THEN
   n_dispose:=n_dispose+1;
   IF n_dispose>1 OR NOT coalesce(v29_cordis.exact_keys(item,
     ARRAY['op','install_id','fiber_id']),false)
    OR NOT v29_cordis.json_uuid(item->'install_id') OR NOT v29_cordis.json_uuid(item->'fiber_id') THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF op='install_dispose_finish' THEN
   n_dispose:=n_dispose+1;
   IF n_dispose>1 OR NOT coalesce(v29_cordis.exact_keys(item,ARRAY['op','install_id']),false)
    OR NOT v29_cordis.json_uuid(item->'install_id') THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
  ELSIF op IN ('dispatch_open','listener_append','listener_settle','dispatch_settle') THEN
   NULL;
  ELSE
   RETURN v29_cordis.error_v1('invalid_outcome');
  END IF;
 END LOOP;
 IF n_service>0 AND n_child>0 THEN RETURN v29_cordis.error_v1('invalid_outcome'); END IF;
 IF NOT p_structure_only AND p_class<>'command'
  AND coalesce(p_kind,'') NOT IN ('run_start','model_call','tool_call','listener_call')
  AND (p_delta->'domain'<>'[]'::jsonb OR p_delta->'successors'<>'[]'::jsonb) THEN
  RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','settlement_has_no_domain'));
 END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.validate_event_domain(p_effect_id uuid,p_principal uuid,p_outcome jsonb,
 p_delta jsonb,p_closure jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE eff v29_cordis.effects%ROWTYPE; d v29_cordis.effects%ROWTYPE; expect jsonb; cls text;
 read jsonb; fold jsonb; rows jsonb; ops jsonb; item jsonb; created int:=0; v_input jsonb;
 exec jsonb; outcome jsonb; payload jsonb; result jsonb; status text; n int;
BEGIN
 expect:=v29_cordis.event_delta(p_effect_id,p_outcome);
 IF expect ? 'error' THEN RETURN expect; END IF;
 IF p_delta IS DISTINCT FROM expect THEN
  RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','event_delta')); END IF;
 SELECT * INTO eff FROM v29_cordis.effects WHERE effect_id=p_effect_id;
 SELECT * INTO d FROM v29_cordis.effects WHERE effect_id=eff.parent_effect_id AND kind='dispatch';
 IF NOT FOUND THEN RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','dispatch')); END IF;
 read:=v29_cordis.listener_call_readable(eff.input);
 IF NOT coalesce((read->>'ok')::boolean,false) THEN
  RETURN v29_cordis.error_v1('dependency_unresolved',jsonb_build_object('reason','listener_provider')); END IF;
 cls:=p_outcome->>'class';
 IF cls='unknown' THEN RETURN NULL; END IF;
 status:=CASE cls WHEN 'success' THEN 'succeeded' ELSE 'failed' END; n:=jsonb_array_length(d.input->'listeners');
 SELECT coalesce(jsonb_agg(jsonb_build_object('ordinal',x.ordinal,'effect_id',x.effect_id,
  'listener_id',x.input->>'listener_id','source',CASE
   WHEN x.outcome->'body'->'error'->>'code'='listener_unavailable' THEN 'unavailable'
   WHEN x.input->'descriptor'->'exec'->>'type'='host' THEN 'host' ELSE 'in_db' END,
  'status',x.status,'outcome',x.outcome) ORDER BY x.ordinal),'[]')
  INTO rows FROM v29_cordis.effects x WHERE x.parent_effect_id=d.effect_id AND x.kind='listener_call';
 SELECT coalesce(jsonb_agg(CASE WHEN (r->>'effect_id')=eff.effect_id::text
  THEN r||jsonb_build_object('status',status,'outcome',p_outcome-'receipt_key') ELSE r END
  ORDER BY (r->>'ordinal')::int),'[]') INTO rows FROM jsonb_array_elements(rows) r;
 fold:=v29_cordis.dispatch_fold(d.input,rows);
 IF fold ? 'invalid' OR fold->>'prefix_ok'<>'true' THEN
  RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','listener_prefix')); END IF;
 FOR item IN SELECT value FROM jsonb_array_elements(p_delta->'domain') LOOP
  IF item->>'op'='listener_append' THEN
   created:=created+1; v_input:=item->'input';
   IF created>16 OR NOT coalesce(v29_cordis.exact_keys(item,ARRAY['op','dispatch_id','ordinal','input']),false)
    OR item->>'dispatch_id' IS DISTINCT FROM d.effect_id::text
    OR NOT v29_cordis.json_int(item->'ordinal',0,n-1) THEN
    RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','listener_append')); END IF;
   IF NOT coalesce((v29_cordis.listener_call_readable(v_input)->>'ok')::boolean,false)
    AND NOT EXISTS(SELECT 1 FROM jsonb_array_elements(p_delta->'domain') z
     WHERE z->>'op'='listener_settle' AND z->>'source'='unavailable'
      AND (z->>'effect_id')=v29_cordis.successor_effect_id(eff.request_actor,d.effect_id,
       (item->>'ordinal')::int,'listener_call')::text
      AND z->'outcome'->'body'->'error'->>'code'='listener_unavailable') THEN
    RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','listener_input')); END IF;
   IF EXISTS(SELECT 1 FROM v29_cordis.effects x WHERE x.effect_id=v29_cordis.successor_effect_id(
     eff.request_actor,d.effect_id,(item->>'ordinal')::int,'listener_call') AND (x.parent_effect_id<>d.effect_id
     OR x.ordinal<>(item->>'ordinal')::int OR x.kind<>'listener_call' OR x.input<>v_input
     OR x.run_id IS NOT NULL)) THEN
    RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','listener_row')); END IF;
   rows:=rows||jsonb_build_array(jsonb_build_object('ordinal',(item->>'ordinal')::int,
    'effect_id',v29_cordis.successor_effect_id(eff.request_actor,d.effect_id,(item->>'ordinal')::int,'listener_call'),
    'listener_id',v_input->>'listener_id','source',CASE WHEN v_input->'descriptor'->'exec'->>'type'='host'
     THEN 'host' ELSE 'in_db' END,'status','ready','outcome','null'::jsonb,'input',v_input));
   fold:=v29_cordis.dispatch_fold(d.input,rows);
  ELSIF item->>'op'='listener_settle' THEN
   outcome:=item->'outcome';
   IF NOT coalesce(v29_cordis.exact_keys(item,ARRAY['op','effect_id','source','outcome']),false)
    OR item->>'source' NOT IN ('in_db','unavailable') OR NOT v29_cordis.json_uuid(item->'effect_id')
    OR jsonb_typeof(outcome)<>'object' OR NOT coalesce(v29_cordis.exact_keys(outcome,
      ARRAY['v','class','claim','body']),false) OR outcome->'claim'<>'null'::jsonb
    OR outcome->'body'->>'kind'<>'listener_call' THEN
    RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','listener_settle')); END IF;
   SELECT r->'input' INTO v_input FROM jsonb_array_elements(rows) r
    WHERE (r->>'effect_id')=(item->>'effect_id');
   IF v_input IS NULL THEN RETURN v29_cordis.error_v1('invalid_outcome',
    jsonb_build_object('reason','listener_settle_row')); END IF;
   IF item->>'source'='in_db' THEN
    exec:=v29_cordis.listener_exec(v_input->'descriptor'->'exec',v_input->'params',v_input->'acc');
    IF (exec->>'ok')::boolean THEN
     IF outcome->>'class'<>'success' OR outcome->'body'->'result'->'value' IS DISTINCT FROM exec->'value' THEN
      RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','listener_exec')); END IF;
    ELSIF outcome->>'class'<>'failure' OR outcome->'body'->'error' IS DISTINCT FROM exec->'error' THEN
     RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','listener_exec')); END IF;
   ELSIF outcome->>'class'<>'failure' OR outcome->'body'->'error'->>'code'<>'listener_unavailable'
    OR coalesce((v29_cordis.listener_call_readable(v_input)->>'ok')::boolean,false) THEN
    RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','listener_unavailable')); END IF;
   SELECT coalesce(jsonb_agg(CASE WHEN (r->>'effect_id')=(item->>'effect_id')
    THEN r||jsonb_build_object('status',CASE WHEN outcome->>'class'='success' THEN 'succeeded' ELSE 'failed' END,
     'outcome',outcome,'source',CASE WHEN item->>'source'='unavailable' THEN 'unavailable' ELSE r->>'source' END)
    ELSE r END ORDER BY (r->>'ordinal')::int),'[]') INTO rows FROM jsonb_array_elements(rows) r;
   fold:=v29_cordis.dispatch_fold(d.input,rows);
  ELSIF item->>'op'='dispatch_settle' THEN
   result:=item->'result';
   IF NOT coalesce(v29_cordis.exact_keys(item,ARRAY['op','dispatch_id','result']),false)
    OR item->>'dispatch_id' IS DISTINCT FROM d.effect_id::text OR jsonb_typeof(result)<>'object'
    OR result->>'mode' IS DISTINCT FROM d.input->>'mode'
    OR (result->>'joined')::int<>(fold->>'joined')::int
    OR result->'acc' IS DISTINCT FROM fold->'acc' OR result->'called' IS DISTINCT FROM fold->'called'
    OR (result->>'bailed')::boolean<>(fold->>'bailed')::boolean
    OR (d.input->>'mode'<>'emit' AND result->>'classification' IS DISTINCT FROM fold->>'classification') THEN
    RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','dispatch_result')); END IF;
  ELSE
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','event_write_set')); END IF;
 END LOOP;
 IF cls IN ('success','failure','unknown') THEN
  payload:=jsonb_build_object('dispatch_id',d.effect_id,'effect_id',eff.effect_id,'ordinal',eff.ordinal,
   'mode',d.input->>'mode','joined',(fold->>'joined')::int,'sealed',(fold->>'sealed')::boolean,
   'bailed',(fold->>'bailed')::boolean);
  IF jsonb_array_length(p_delta->'events')<>1 OR p_delta->'events'->0->>'entity_type'<>'effect'
   OR (p_delta->'events'->0->>'entity_id')::uuid<>d.effect_id
   OR p_delta->'events'->0->>'event_kind'<>'dispatch_progress'
   OR p_delta->'events'->0->'payload' IS DISTINCT FROM payload THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','dispatch_event')); END IF;
 END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.activation_total(p_fiber uuid) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE f v29_cordis.fibers%ROWTYPE; ep v29_cordis.episodes%ROWTYPE; inst v29_cordis.installs%ROWTYPE;
 c v29_cordis.contributions%ROWTYPE; item jsonb; plan jsonb; v_i int; v_n int; v_kind text; v_realm text;
BEGIN
 SELECT * INTO f FROM v29_cordis.fibers WHERE fiber_id=p_fiber;
 SELECT * INTO ep FROM v29_cordis.episodes WHERE episode_id=f.current_episode_id AND fiber_id=f.fiber_id;
 SELECT * INTO inst FROM v29_cordis.installs WHERE install_id=f.install_id;
 IF NOT FOUND OR NOT coalesce(v29_cordis.manifest_shape_valid(inst.manifest,inst.contracts),false)
  OR v29_cordis.install_overlay_valid(inst.manifest,inst.overlay,inst.contracts) IS NOT NULL THEN
  RETURN v29_cordis.activation_fail('totality'); END IF;
 plan:=v29_cordis.registration_plan(inst);
 IF plan IS NULL THEN RETURN v29_cordis.activation_fail('totality'); END IF;
 v_n:=jsonb_array_length(plan);
 IF EXISTS(SELECT 1 FROM v29_cordis.contributions WHERE fiber_id=f.fiber_id AND episode_id=ep.episode_id
  AND kind IN ('service','listener') AND (withdrawn_at IS NOT NULL OR released_at IS NOT NULL)) THEN
  RETURN v29_cordis.activation_fail('totality'); END IF;
 IF (SELECT count(*) FROM v29_cordis.contributions WHERE fiber_id=f.fiber_id AND episode_id=ep.episode_id
  AND kind IN ('service','listener') AND withdrawn_at IS NULL AND released_at IS NULL)<>v_n THEN
  RETURN v29_cordis.activation_fail('totality'); END IF;
 FOR v_i IN 0..v_n-1 LOOP
  item:=plan->v_i; v_kind:=item->>'kind';
  SELECT * INTO c FROM v29_cordis.contributions WHERE fiber_id=f.fiber_id AND episode_id=ep.episode_id
   AND seq=v_i AND kind=v_kind AND withdrawn_at IS NULL AND released_at IS NULL;
  IF NOT FOUND OR c.descriptor IS DISTINCT FROM item->'descriptor'
   OR c.contract_version IS DISTINCT FROM item->>'contract_version'
   OR c.prev_contribution_id IS NOT NULL OR c.inverse IS DISTINCT FROM '{"op":"delete_row"}'::jsonb THEN
   RETURN v29_cordis.activation_fail('totality'); END IF;
  IF v_kind='service' THEN
   v_realm:=v29_cordis.service_realm(f.scope_id,item->>'key');
   IF c.key IS DISTINCT FROM item->>'key' OR c.realm IS DISTINCT FROM v_realm THEN
    RETURN v29_cordis.activation_fail('totality'); END IF;
  ELSIF c.realm IS NOT NULL OR c.key IS NOT NULL THEN
   RETURN v29_cordis.activation_fail('totality'); END IF;
 END LOOP;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.claim_execution(p_eff v29_cordis.effects) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE b jsonb; overlay jsonb; rule jsonb; r v29_cordis.runs%ROWTYPE; k text;
BEGIN
 IF p_eff.kind='listener_call' THEN
  IF p_eff.parent_effect_id IS NULL OR p_eff.input->'descriptor'->'exec'->>'type'<>'host'
   OR NOT EXISTS(SELECT 1 FROM v29_cordis.effects d WHERE d.effect_id=p_eff.parent_effect_id
    AND d.kind='dispatch' AND (d.input->'listeners'->(p_eff.ordinal))->>'contribution_id'
     =p_eff.input->>'contribution_id') THEN RETURN jsonb_build_object('invalid',true); END IF;
  RETURN jsonb_build_object('execution',jsonb_build_object('descriptor',p_eff.input->'descriptor',
   'descriptor_digest',p_eff.input->>'descriptor_digest'));
 END IF;
 IF p_eff.kind NOT IN ('model_call','tool_call') OR p_eff.run_id IS NULL THEN RETURN NULL; END IF;
 SELECT * INTO r FROM v29_cordis.runs WHERE run_id=p_eff.run_id;
 IF NOT FOUND THEN RETURN jsonb_build_object('invalid',true); END IF;
 k:=p_eff.input->>'key';
 SELECT i.overlay INTO overlay FROM v29_cordis.pins p
  JOIN v29_cordis.contributions c ON c.contribution_id=p.contribution_id
  JOIN v29_cordis.fibers f ON f.fiber_id=c.fiber_id
  JOIN v29_cordis.installs i ON i.install_id=f.install_id
  WHERE p.pin_id=(p_eff.input->>'pin_id')::uuid AND p.consumer_run_id=p_eff.run_id;
 IF NOT FOUND THEN RETURN jsonb_build_object('invalid',true); END IF;
 rule:=v29_cordis.intercept_for(r.scope_id,
  coalesce(v29_cordis.service_realm(r.scope_id,k),'root'),k);
 IF (jsonb_typeof(overlay->'services')='object' AND overlay->'services' ? k)
  OR rule->>'action' IN ('replace','reject','invalid') THEN
  b:=v29_cordis.run_binding_desc(p_eff.run_id,(p_eff.input->>'pin_id')::uuid,k);
  IF NOT coalesce((b->>'available')::boolean,false) THEN
   RETURN jsonb_build_object('dependency',true); END IF;
  IF b->>'capability' IS DISTINCT FROM p_eff.kind THEN
   RETURN jsonb_build_object('invalid',true); END IF;
  RETURN jsonb_build_object('execution',jsonb_build_object('descriptor',b->'descriptor',
   'descriptor_digest',b->'descriptor_digest'));
 END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.install_payload_valid(p_payload jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce(CASE
  WHEN v29_cordis.exact_keys(p_payload,ARRAY['mode','install_id','fiber_id','expected_digest']) THEN
   p_payload->>'mode'='reuse'
   AND v29_cordis.json_uuid(p_payload->'install_id')
   AND v29_cordis.json_uuid(p_payload->'fiber_id')
   AND v29_cordis.json_hex64(p_payload->'expected_digest')
  ELSE
   v29_cordis.exact_keys(p_payload,ARRAY['install_id','fiber_id','scope','owner','identity','version',
    'manifest','artifact_digest','artifact_kind','contracts','policy_ref','overlay'])
   AND v29_cordis.json_uuid(p_payload->'install_id')
   AND v29_cordis.json_uuid(p_payload->'fiber_id')
   AND v29_cordis.scope_shape_valid(p_payload->'scope')
   AND v29_cordis.owner_shape_valid(p_payload->'owner')
   AND v29_cordis.json_text(p_payload->'identity')
   AND v29_cordis.json_text(p_payload->'version')
   AND jsonb_typeof(p_payload->'manifest')='object'
   AND v29_cordis.json_hex64(p_payload->'artifact_digest')
   AND jsonb_typeof(p_payload->'artifact_kind')='string'
   AND p_payload->>'artifact_kind' IN ('wasm_component','process_invoke')
   AND jsonb_typeof(p_payload->'contracts')='object'
   AND (p_payload->'policy_ref'='null'::jsonb OR p_payload->'policy_ref'='"chat_tool"'::jsonb)
   AND jsonb_typeof(p_payload->'overlay')='object'
   AND v29_cordis.install_overlay_valid(p_payload->'manifest',p_payload->'overlay',p_payload->'contracts') IS NULL
   AND v29_cordis.manifest_shape_valid(p_payload->'manifest',p_payload->'contracts')
  END,false)
$$;
CREATE FUNCTION v29_cordis.install_preflight(p_payload jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE ref text; inst v29_cordis.installs%ROWTYPE;
BEGIN
 IF NOT coalesce(v29_cordis.install_payload_valid(p_payload),false) THEN
  RETURN jsonb_build_object('code','invalid_args','reason','install_payload');
 END IF;
 IF NOT (p_payload ? 'mode')
  AND (p_payload->'policy_ref' IS DISTINCT FROM 'null'::jsonb
   OR p_payload->'overlay' IS DISTINCT FROM '{}'::jsonb) THEN
  RETURN jsonb_build_object('code','invalid_args','reason','install_policy_overlay');
 END IF;
 IF p_payload ? 'mode' THEN
  SELECT * INTO inst FROM v29_cordis.installs WHERE install_id=(p_payload->>'install_id')::uuid;
  IF NOT FOUND THEN
   RETURN jsonb_build_object('code','not_found_or_denied','reason','install_reuse_install'); END IF;
  IF inst.artifact_bytes_digest IS DISTINCT FROM p_payload->>'expected_digest' THEN
   RETURN jsonb_build_object('code','install_identity_conflict','reason','install_reuse_digest'); END IF;
  IF inst.state<>'installed' THEN
   RETURN jsonb_build_object('code','install_not_ready','reason','install_reuse_state'); END IF;
  IF inst.owner_fiber_id IS NULL THEN
   RETURN jsonb_build_object('code','invalid_args','reason','install_reuse_root'); END IF;
  IF EXISTS(SELECT 1 FROM v29_cordis.fibers WHERE fiber_id=(p_payload->>'fiber_id')::uuid) THEN
   RETURN jsonb_build_object('code','invalid_args','reason','fiber_id'); END IF;
  IF NOT EXISTS(SELECT 1 FROM v29_cordis.scopes WHERE scope_id=inst.scope_id) THEN
   RETURN jsonb_build_object('code','not_found_or_denied','reason','install_reuse_scope'); END IF;
  IF NOT EXISTS(SELECT 1 FROM v29_cordis.fibers WHERE fiber_id=inst.owner_fiber_id) THEN
   RETURN jsonb_build_object('code','not_found_or_denied','reason','install_reuse_owner'); END IF;
  RETURN NULL;
 END IF;
 ref:=v29_cordis.install_references(p_payload);
 IF ref IS NOT NULL THEN
  RETURN jsonb_build_object('code','not_found_or_denied','reason',ref);
 END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.live_node_fault(p_fiber uuid,p_episode uuid) RETURNS text
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE f v29_cordis.fibers%ROWTYPE; e v29_cordis.episodes%ROWTYPE; i v29_cordis.installs%ROWTYPE;
 o v29_cordis.fibers%ROWTYPE; oe v29_cordis.episodes%ROWTYPE; fault text;
BEGIN
 SELECT * INTO f FROM v29_cordis.fibers WHERE fiber_id=p_fiber;
 IF NOT FOUND THEN RETURN 'missing'; END IF;
 SELECT * INTO e FROM v29_cordis.episodes WHERE episode_id=p_episode AND fiber_id=f.fiber_id;
 IF NOT FOUND OR e.closed_at IS NOT NULL OR e.state<>'active' OR f.current_episode_id IS DISTINCT FROM e.episode_id THEN
  RETURN 'not_active'; END IF;
 IF NOT f.want_on THEN RETURN 'want_off'; END IF;
 IF NOT v29_cordis.json_int(e.iterator->'control_seq',0,9223372036854775807)
  OR (e.iterator->>'control_seq')::bigint IS DISTINCT FROM f.control_seq THEN RETURN 'control_drift'; END IF;
 IF f.retire_started_at IS NOT NULL THEN RETURN 'retire'; END IF;
 IF f.dispose_requested_at IS NOT NULL OR f.disposed_at IS NOT NULL THEN RETURN 'dispose'; END IF;
 SELECT * INTO i FROM v29_cordis.installs WHERE install_id=f.install_id;
 IF NOT FOUND OR i.state<>'installed' THEN RETURN 'install'; END IF;
 fault:=v29_cordis.lineage_fault(f.owner_fiber_id);
 IF fault IS NOT NULL THEN RETURN fault; END IF;
 IF v29_cordis.dispose_ancestor_sealed(f.owner_fiber_id) THEN RETURN 'lineage'; END IF;
 IF v29_cordis.install_overlay_valid(i.manifest,i.overlay,i.contracts) IS NOT NULL THEN RETURN 'overlay'; END IF;
 fault:=v29_cordis.scope_live_fault(f.scope_id);
 IF fault IS NOT NULL THEN RETURN fault; END IF;
 IF v29_cordis.activation_total(f.fiber_id) IS NOT NULL THEN RETURN 'totality'; END IF;
 IF jsonb_typeof(f.failure)='object' AND v29_cordis.json_int(f.failure->'control_seq',0,9223372036854775807)
  AND (f.failure->>'control_seq')::bigint=f.control_seq THEN RETURN 'failure'; END IF;
 IF f.owner_fiber_id IS NOT NULL THEN
  SELECT * INTO o FROM v29_cordis.fibers WHERE fiber_id=f.owner_fiber_id;
  SELECT * INTO oe FROM v29_cordis.episodes WHERE episode_id=f.owner_episode_id AND fiber_id=o.fiber_id;
  IF NOT FOUND OR oe.closed_at IS NOT NULL OR oe.state<>'active' OR o.current_episode_id IS DISTINCT FROM oe.episode_id
   OR NOT o.want_on OR o.retire_started_at IS NOT NULL OR o.dispose_requested_at IS NOT NULL
   OR o.disposed_at IS NOT NULL THEN RETURN 'lineage'; END IF;
  IF jsonb_typeof(o.failure)='object' AND v29_cordis.json_int(o.failure->'control_seq',0,9223372036854775807)
   AND (o.failure->>'control_seq')::bigint=o.control_seq THEN RETURN 'failure'; END IF;
 END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.run_start_successor(p_fiber uuid) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE f v29_cordis.fibers%ROWTYPE; bindings jsonb; c jsonb; policy text;
BEGIN
 SELECT * INTO f FROM v29_cordis.fibers fb WHERE fb.fiber_id=p_fiber
  AND EXISTS(SELECT 1 FROM v29_cordis.episodes e WHERE e.episode_id=fb.current_episode_id
   AND e.fiber_id=fb.fiber_id AND e.closed_at IS NULL AND e.state='reloading');
 IF NOT FOUND THEN RETURN '[]'::jsonb; END IF;
 SELECT i.contracts->'run_start',i.policy_ref INTO c,policy FROM v29_cordis.installs i WHERE i.install_id=f.install_id;
 IF NOT FOUND OR policy IS DISTINCT FROM 'chat_tool' THEN RETURN '[]'::jsonb; END IF;
 IF NOT coalesce(v29_cordis.contracts_valid(jsonb_build_object('run_start',c)),false)
  THEN RETURN '[]'::jsonb; END IF;
 IF v29_cordis.activation_total(f.fiber_id) IS NOT NULL THEN RETURN '[]'::jsonb; END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.runs WHERE owner_fiber_id=f.fiber_id AND ended_at IS NULL)
  OR EXISTS(SELECT 1 FROM v29_cordis.effects WHERE fiber_id=f.fiber_id
   AND kind IN ('run_start','model_call','tool_call') AND status IN ('ready','claimed')) THEN
  RETURN '[]'::jsonb; END IF;
 bindings:=v29_cordis.run_bindings(f.current_episode_id);
 IF NOT v29_cordis.run_bindings_valid(bindings) THEN RETURN '[]'::jsonb; END IF;
 RETURN jsonb_build_array(jsonb_build_object('ordinal',0,'kind','run_start','input',
  jsonb_build_object('v',1,'fiber_id',f.fiber_id,'episode_id',f.current_episode_id,
   'contract',jsonb_build_object('contract_version',c->>'contract_version',
    'handler_digest',c->>'handler_digest'))));
END $$;
CREATE FUNCTION v29_cordis.fiber_live_state(p_fiber uuid,p_episode uuid) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE sf uuid[]:=ARRAY[p_fiber]; se uuid[]:=ARRAY[p_episode]; st int[]:=ARRAY[0];
 gray jsonb:='{}'::jsonb; seen jsonb:='{}'::jsonb; node uuid; ep uuid; stage int; token text;
 n int:=0; fault text; pin record; view jsonb; digest text; have int; want int; eff jsonb; frozen_eff jsonb;
BEGIN
 IF p_fiber IS NULL OR p_episode IS NULL THEN
  RETURN jsonb_build_object('live',false,'reason','missing','visited_count',0,'closure_overflow',false,'cycle',false);
 END IF;
 WHILE coalesce(cardinality(sf),0)>0 LOOP
  node:=sf[cardinality(sf)]; ep:=se[cardinality(se)]; stage:=st[cardinality(st)];
  sf:=sf[1:cardinality(sf)-1]; se:=se[1:cardinality(se)-1]; st:=st[1:cardinality(st)-1];
  token:=node::text||'/'||ep::text;
  IF stage=1 THEN gray:=gray-token; CONTINUE; END IF;
  IF gray ? token THEN
   RETURN jsonb_build_object('live',false,'reason','cycle','visited_count',n,'closure_overflow',false,'cycle',true);
  END IF;
  IF seen ? token THEN CONTINUE; END IF;
  n:=n+1;
  IF n>512 THEN
   RETURN jsonb_build_object('live',false,'reason','closure_overflow','visited_count',n,'closure_overflow',true,'cycle',false);
  END IF;
  seen:=seen||jsonb_build_object(token,true); gray:=gray||jsonb_build_object(token,true);
  sf:=array_append(sf,node); se:=array_append(se,ep); st:=array_append(st,1);
  fault:=v29_cordis.live_node_fault(node,ep);
  IF fault IS NOT NULL THEN
   RETURN jsonb_build_object('live',false,'reason',fault,'visited_count',n,'closure_overflow',fault='closure_overflow','cycle',fault='cycle');
  END IF;
  SELECT e.committed_view INTO view FROM v29_cordis.episodes e WHERE e.episode_id=ep AND e.fiber_id=node;
  SELECT count(*) INTO have FROM v29_cordis.pins p
   WHERE p.consumer_fiber_id=node AND p.consumer_episode_id=ep AND p.released_at IS NULL;
  SELECT count(*) INTO want FROM jsonb_object_keys(coalesce(view,'{}'::jsonb));
  IF jsonb_typeof(view)<>'object' OR want<>(SELECT jsonb_array_length(i.manifest->'requires')
    FROM v29_cordis.fibers f JOIN v29_cordis.installs i ON i.install_id=f.install_id WHERE f.fiber_id=node)
    OR have<>want OR EXISTS(
     SELECT 1 FROM v29_cordis.fibers f JOIN v29_cordis.installs i ON i.install_id=f.install_id
      CROSS JOIN LATERAL jsonb_array_elements(i.manifest->'requires') r(value)
      WHERE f.fiber_id=node AND (v29_cordis.require_key(r.value) IS NULL
       OR NOT (view ? v29_cordis.require_key(r.value)))) THEN
   RETURN jsonb_build_object('live',false,'reason','pin_mismatch','visited_count',n,'closure_overflow',false,'cycle',false);
  END IF;
  FOR pin IN
   SELECT p.key,p.provider_epoch,p.provider_fiber_id,p.provider_episode_id,p.contract_digest,p.frozen_descriptor,
    c.contribution_id AS contribution_id,c.fiber_id,c.episode_id,c.kind,
    c.withdrawn_at,c.released_at,c.descriptor,c.contract_digest AS contribution_contract_digest,
    c.contract_version,e.epoch,c.key AS contribution_key,c.realm,
    (SELECT scope_id FROM v29_cordis.fibers WHERE fiber_id=node) AS consumer_scope
    FROM v29_cordis.pins p JOIN v29_cordis.contributions c ON c.contribution_id=p.contribution_id
    JOIN v29_cordis.episodes e ON e.episode_id=c.episode_id AND e.fiber_id=c.fiber_id
    WHERE p.consumer_fiber_id=node AND p.consumer_episode_id=ep AND p.released_at IS NULL
  LOOP
   IF pin.provider_fiber_id IS DISTINCT FROM pin.fiber_id
    OR pin.provider_episode_id IS DISTINCT FROM pin.episode_id
    OR pin.provider_epoch IS DISTINCT FROM pin.epoch
    OR pin.contract_digest IS DISTINCT FROM pin.contribution_contract_digest
    OR pin.frozen_descriptor IS DISTINCT FROM pin.descriptor
    OR pin.contract_digest IS DISTINCT FROM encode(sha256(convert_to(
      v29_cordis.canonical_json(to_jsonb(pin.contract_version)),'UTF8')),'hex')
    OR pin.contribution_id::text IS DISTINCT FROM view->pin.key->>'contribution_id'
    OR pin.provider_fiber_id::text IS DISTINCT FROM view->pin.key->>'provider_fiber_id'
    OR pin.provider_episode_id::text IS DISTINCT FROM view->pin.key->>'provider_episode_id'
    OR pin.provider_epoch IS DISTINCT FROM (view->pin.key->>'provider_epoch')::int
    OR pin.contract_version IS DISTINCT FROM view->pin.key->>'contract_version' THEN
    RETURN jsonb_build_object('live',false,'reason','pin_forgery','visited_count',n,'closure_overflow',false,'cycle',false);
   END IF;
   frozen_eff:=v29_cordis.descriptor_effective(pin.consumer_scope,pin.realm,pin.key,
    pin.frozen_descriptor,pin.contract_version);
   IF NOT coalesce((frozen_eff->>'available')::boolean,false)
    OR (frozen_eff->>'descriptor_digest') IS DISTINCT FROM view->pin.key->>'descriptor_digest' THEN
    RETURN jsonb_build_object('live',false,'reason','pin_forgery','visited_count',n,'closure_overflow',false,'cycle',false);
   END IF;
   IF pin.kind<>'service' OR pin.contribution_key IS DISTINCT FROM pin.key
    OR pin.realm IS DISTINCT FROM v29_cordis.service_realm(pin.consumer_scope,pin.key)
    OR pin.withdrawn_at IS NOT NULL OR pin.released_at IS NOT NULL
    OR pin.epoch IS DISTINCT FROM pin.provider_epoch OR NOT (view ? pin.key) THEN
    RETURN jsonb_build_object('live',false,'reason',CASE WHEN pin.withdrawn_at IS NOT NULL THEN 'pin_withdrawn' ELSE 'pin_mismatch' END,
     'visited_count',n,'closure_overflow',false,'cycle',false); END IF;
   eff:=v29_cordis.descriptor_effective(pin.consumer_scope,pin.realm,pin.key,
    pin.descriptor,pin.contract_version);
   digest:=eff->>'descriptor_digest';
   IF NOT coalesce((eff->>'available')::boolean,false)
    OR pin.contribution_id::text IS DISTINCT FROM view->pin.key->>'contribution_id'
    OR pin.provider_epoch IS DISTINCT FROM (view->pin.key->>'provider_epoch')::int
    OR pin.contract_version IS DISTINCT FROM view->pin.key->>'contract_version'
    OR digest IS DISTINCT FROM view->pin.key->>'descriptor_digest'
    OR pin.fiber_id::text IS DISTINCT FROM view->pin.key->>'provider_fiber_id'
    OR pin.episode_id::text IS DISTINCT FROM view->pin.key->>'provider_episode_id' THEN
    RETURN jsonb_build_object('live',false,'reason','pin_mismatch','visited_count',n,'closure_overflow',false,'cycle',false);
   END IF;
   IF NOT v29_cordis.check_policy_ok(coalesce((SELECT i.manifest->'check'->pin.key FROM v29_cordis.fibers f
     JOIN v29_cordis.installs i ON i.install_id=f.install_id WHERE f.fiber_id=node),'null'::jsonb),
     eff->'descriptor') THEN
    RETURN jsonb_build_object('live',false,'reason','check_failed','visited_count',n,'closure_overflow',false,'cycle',false);
   END IF;
   sf:=array_append(sf,pin.fiber_id); se:=array_append(se,pin.episode_id); st:=array_append(st,0);
  END LOOP;
  -- Owned fibers depend on their frozen owner activation as well as their direct pins.
  SELECT f.owner_fiber_id,f.owner_episode_id INTO pin FROM v29_cordis.fibers f
   WHERE f.fiber_id=node AND f.owner_fiber_id IS NOT NULL;
  IF FOUND THEN sf:=array_append(sf,pin.owner_fiber_id); se:=array_append(se,pin.owner_episode_id); st:=array_append(st,0); END IF;
 END LOOP;
 RETURN jsonb_build_object('live',true,'reason','ok','visited_count',n,'closure_overflow',false,'cycle',false);
END $$;
CREATE FUNCTION v29_cordis.provider_closure_ok(p_fiber uuid,p_episode uuid) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE state jsonb;
BEGIN
 state:=v29_cordis.fiber_live_state(p_fiber,p_episode);
 IF coalesce((state->>'closure_overflow')::boolean,false) OR coalesce((state->>'cycle')::boolean,false) THEN
  RETURN jsonb_build_object('code','retry_with_closure','reason','provider_closure');
 END IF;
 IF NOT coalesce((state->>'live')::boolean,false) THEN RETURN v29_cordis.activation_fail('provider_closure'); END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.activation_candidates(p_fiber uuid) RETURNS jsonb
LANGUAGE sql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 WITH src AS (SELECT f.fiber_id,f.scope_id,f.current_episode_id,f.want_on,f.disposed_at,f.retire_started_at,
   f.dispose_requested_at FROM v29_cordis.fibers f WHERE f.fiber_id=p_fiber)
 SELECT coalesce(jsonb_agg(jsonb_build_object('listener_id',c.descriptor->>'listener_id',
  'contribution_id',c.contribution_id,'provider_fiber_id',c.fiber_id,'provider_episode_id',c.episode_id, 'provider_epoch',e.epoch,'descriptor',c.descriptor,
  'descriptor_digest',encode(sha256(convert_to(v29_cordis.canonical_json(c.descriptor),'UTF8')),'hex'),
  'contract_version',c.contract_version,'mode',c.descriptor->>'mode','seq',c.seq, 'filter',c.descriptor->'filter','contracts',i.contracts,'install_id',i.install_id)
  ORDER BY (c.descriptor->>'priority')::int DESC,c.seq,c.fiber_id,c.episode_id,c.contribution_id),'[]')
 FROM src s JOIN v29_cordis.fibers f ON f.scope_id=ANY(v29_cordis.activation_scope_chain(s.scope_id))
 JOIN v29_cordis.episodes e ON e.fiber_id=f.fiber_id
 JOIN v29_cordis.contributions c ON c.episode_id=e.episode_id AND c.fiber_id=f.fiber_id
 JOIN v29_cordis.installs i ON i.install_id=f.install_id
 WHERE c.kind='listener' AND c.descriptor->>'event'='fiber.activated'
  AND c.withdrawn_at IS NULL AND c.released_at IS NULL AND e.closed_at IS NULL
  AND i.state='installed' AND s.want_on AND s.disposed_at IS NULL
  AND s.retire_started_at IS NULL AND s.dispose_requested_at IS NULL
  AND (f.fiber_id=s.fiber_id AND e.episode_id=s.current_episode_id
   OR f.fiber_id<>s.fiber_id AND e.state='active' AND f.current_episode_id=e.episode_id AND f.want_on
    AND f.retire_started_at IS NULL AND f.dispose_requested_at IS NULL AND f.disposed_at IS NULL
    AND coalesce((v29_cordis.fiber_live_state(f.fiber_id,e.episode_id)->>'live')::boolean,false))
$$;
CREATE FUNCTION v29_cordis.activation_event_plan(p_fiber uuid,p_effect uuid,p_actor text) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE f v29_cordis.fibers%ROWTYPE; ep v29_cordis.episodes%ROWTYPE; start jsonb; cands jsonb;
 params jsonb; modes text[]:=ARRAY['emit','parallel','serial','bail','waterfall']; mode text;
 items jsonb; n int; i int; it jsonb; snap jsonb; dinput jsonb; input jsonb; did uuid; ord int; m int:=0;
 r int; rows jsonb; selected jsonb; exec jsonb; outcome jsonb; acc jsonb; contract jsonb;
 fold jsonb; result jsonb; succ jsonb:='[]'; ops jsonb:='[]'; gops jsonb; created int:=0;
 bail_hit boolean; total int; source text;
BEGIN
 SELECT * INTO f FROM v29_cordis.fibers WHERE fiber_id=p_fiber;
 SELECT * INTO ep FROM v29_cordis.episodes WHERE episode_id=f.current_episode_id AND fiber_id=f.fiber_id;
 IF NOT FOUND OR ep.closed_at IS NOT NULL OR ep.state<>'reloading' THEN
  RETURN jsonb_build_object('error','phase'); END IF;
 start:=v29_cordis.run_start_successor(f.fiber_id); r:=jsonb_array_length(start);
 params:=jsonb_build_object('fiber_id',f.fiber_id,'episode_id',ep.episode_id,'epoch',ep.epoch);
 cands:=v29_cordis.activation_candidates(f.fiber_id);
 FOR mode IN SELECT unnest(modes) LOOP
  items:='[]';
  FOR it IN SELECT value FROM jsonb_array_elements(cands) c LOOP
   IF it->>'mode'=mode AND (it->'filter'='null'::jsonb OR
    v29_cordis.check_policy_ok(it->'filter',params)) THEN items:=items||jsonb_build_array(it); END IF;
  END LOOP;
  n:=jsonb_array_length(items);
  IF n=0 THEN CONTINUE; END IF;
  IF n>16 THEN RETURN jsonb_build_object('error','budget'); END IF;
  snap:='[]';
  FOR i IN 0..n-1 LOOP
   it:=items->i;
   snap:=snap||jsonb_build_array(jsonb_build_object('listener_id',it->>'listener_id',
    'contribution_id',it->>'contribution_id','provider_fiber_id',it->>'provider_fiber_id',
    'provider_episode_id',it->>'provider_episode_id','provider_epoch',(it->>'provider_epoch')::int, 'descriptor_digest',it->>'descriptor_digest','ordinal',i));
  END LOOP;
  ord:=r+m; did:=v29_cordis.successor_effect_id(p_actor,p_effect,ord,'dispatch');
  dinput:=jsonb_build_object('v',1,'dispatch_id',did,'event','fiber.activated','mode',mode, 'params',params,'bail',mode IN ('serial','bail'),'listeners',snap);
  IF NOT v29_cordis.valid_body(dinput) THEN RETURN jsonb_build_object('error','input'); END IF;
  rows:='[]'; selected:='[]'; gops:=jsonb_build_array(jsonb_build_object('op','dispatch_open','dispatch_id',did));
  acc:=CASE WHEN mode='waterfall' THEN params ELSE 'null'::jsonb END;
  bail_hit:=false;
  FOR i IN 0..n-1 LOOP
   it:=items->i;
   EXIT WHEN mode NOT IN ('emit','parallel') AND i>0 AND
    (EXISTS(SELECT 1 FROM jsonb_array_elements(rows) x WHERE (x->>'ordinal')::int=i-1 AND x->>'source'='host')
     OR bail_hit);
   contract:=v29_cordis.listener_contract(it->'descriptor',it->'contracts');
   input:=jsonb_build_object('v',1,'dispatch_id',did,'event','fiber.activated','mode',mode,
    'ordinal',i,'listener_id',it->>'listener_id','contribution_id',it->>'contribution_id',
    'provider_fiber_id',it->>'provider_fiber_id','provider_episode_id',it->>'provider_episode_id',
    'provider_epoch',(it->>'provider_epoch')::int,'descriptor',it->'descriptor',
    'descriptor_digest',it->>'descriptor_digest','params',params,'acc',acc,'contract',contract);
   IF NOT v29_cordis.valid_body(input) THEN RETURN jsonb_build_object('error','input'); END IF;
   gops:=gops||jsonb_build_array(jsonb_build_object('op','listener_append','dispatch_id',did, 'ordinal',i,'input',input));
   selected:=selected||jsonb_build_array(i::text); created:=created+1;
   IF it->'descriptor'->'exec'->>'type'='in_db' THEN
    exec:=v29_cordis.listener_exec(it->'descriptor'->'exec',params,acc);
    IF (exec->>'ok')::boolean THEN
     outcome:=jsonb_build_object('v',1,'class','success','claim','null'::jsonb,
      'body',jsonb_build_object('kind','listener_call','result',jsonb_build_object('value',exec->'value')));
     rows:=rows||jsonb_build_array(jsonb_build_object('ordinal',i,'effect_id',
      v29_cordis.successor_effect_id(p_actor,did,i,'listener_call'),'listener_id',it->>'listener_id', 'source','in_db','status','succeeded','outcome',outcome));
     gops:=gops||jsonb_build_array(jsonb_build_object('op','listener_settle', 'effect_id',v29_cordis.successor_effect_id(p_actor,did,i,'listener_call'),
      'source','in_db','outcome',outcome));
     IF mode='waterfall' THEN acc:=exec->'value'; END IF;
     IF mode='bail' AND jsonb_typeof(exec->'value')='object'
      AND jsonb_typeof(exec->'value'->'bail')='boolean' AND exec->'value'->'bail'='true' THEN
      bail_hit:=true; END IF;
    ELSE
     outcome:=jsonb_build_object('v',1,'class','failure','claim','null'::jsonb, 'body',jsonb_build_object('kind','listener_call','error',exec->'error'));
     rows:=rows||jsonb_build_array(jsonb_build_object('ordinal',i,'effect_id',
      v29_cordis.successor_effect_id(p_actor,did,i,'listener_call'),'listener_id',it->>'listener_id', 'source','in_db','status','failed','outcome',outcome));
     gops:=gops||jsonb_build_array(jsonb_build_object('op','listener_settle', 'effect_id',v29_cordis.successor_effect_id(p_actor,did,i,'listener_call'),
      'source','in_db','outcome',outcome));
     IF mode='waterfall' THEN acc:=jsonb_build_object('error',exec->'error'); END IF;
    END IF;
   ELSE
    rows:=rows||jsonb_build_array(jsonb_build_object('ordinal',i,'effect_id',
     v29_cordis.successor_effect_id(p_actor,did,i,'listener_call'),'listener_id',it->>'listener_id', 'source','host','status','ready','outcome','null'::jsonb));
   END IF;
  END LOOP;
  fold:=v29_cordis.dispatch_fold(dinput,rows);
  IF fold ? 'invalid' THEN RETURN jsonb_build_object('error','fold'); END IF;
  result:=CASE WHEN mode='emit' THEN jsonb_build_object('v',1,'mode','emit', 'generated',(SELECT jsonb_agg(x->'listener_id' ORDER BY (x->>'ordinal')::int)
     FROM jsonb_array_elements(snap) x))
   WHEN fold->>'sealed'='true' THEN jsonb_build_object('v',1,'mode',mode,'acc',fold->'acc',
    'joined',(fold->>'joined')::int,'called',fold->'called','bailed',(fold->>'bailed')::boolean,
    'classification',fold->'classification') END;
  IF result IS NOT NULL THEN
   gops:=gops||jsonb_build_array(jsonb_build_object('op','dispatch_settle','dispatch_id',did,'result',result));
  END IF;
  ops:=ops||gops; succ:=succ||jsonb_build_array(jsonb_build_object('ordinal',ord,'kind','dispatch','input',dinput));
  m:=m+1;
  total:=r+m+created;
  IF total>16 THEN RETURN jsonb_build_object('error','budget'); END IF;
 END LOOP;
 RETURN jsonb_build_object('successors',start||succ,'ops',ops);
END $$;
CREATE FUNCTION v29_cordis.activation_successors(p_fiber uuid,p_effect uuid,p_actor text) RETURNS jsonb
LANGUAGE sql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT v29_cordis.activation_event_plan(p_fiber,p_effect,p_actor)->'successors'
$$;
CREATE FUNCTION v29_cordis.fiber_live_resolve_ok(p_fiber uuid,p_episode uuid) RETURNS boolean
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE state jsonb;
BEGIN
 state:=v29_cordis.fiber_live_state(p_fiber,p_episode);
 IF coalesce((state->>'closure_overflow')::boolean,false) OR coalesce((state->>'cycle')::boolean,false) THEN
  RAISE EXCEPTION 'provider closure requires retry' USING ERRCODE='P0401';
 END IF;
 RETURN coalesce((state->>'live')::boolean,false);
END $$;
CREATE FUNCTION v29_cordis.install_admission(p_payload jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE v_scope jsonb:=p_payload->'scope'; v_owner jsonb:=p_payload->'owner';
 v_mode text; v_scope_id uuid; v_install uuid; v_fiber uuid; v_parent uuid;
 s v29_cordis.scopes%ROWTYPE; f v29_cordis.fibers%ROWTYPE; e v29_cordis.episodes%ROWTYPE;
 inst v29_cordis.installs%ROWTYPE; v_seq bigint;
BEGIN
 IF NOT coalesce(v29_cordis.install_payload_valid(p_payload),false) THEN
  RETURN jsonb_build_object('code','invalid_args','reason','install_payload');
 END IF;
 v_install:=(p_payload->>'install_id')::uuid; v_fiber:=(p_payload->>'fiber_id')::uuid;
 -- DP6 W4 reuse declaration: an existing immutable install gets one new fiber instance.
 -- It creates no scope/install row and never rewrites the declaration. Root installs are
 -- rejected because a second ownerless fiber would violate the single-root invariant.
 IF p_payload ? 'mode' THEN
  SELECT * INTO inst FROM v29_cordis.installs WHERE install_id=v_install;
  IF NOT FOUND THEN
   RETURN jsonb_build_object('code','not_found_or_denied','reason','install_reuse_install'); END IF;
  IF inst.artifact_bytes_digest IS DISTINCT FROM p_payload->>'expected_digest' THEN
   RETURN jsonb_build_object('code','install_identity_conflict','reason','install_reuse_digest'); END IF;
  IF inst.state<>'installed' THEN
   RETURN jsonb_build_object('code','install_not_ready','reason','install_reuse_state'); END IF;
  IF inst.owner_fiber_id IS NULL THEN
   RETURN jsonb_build_object('code','invalid_args','reason','install_reuse_root'); END IF;
  IF NOT v29_cordis.scope_lineage_open(inst.scope_id) THEN
   RETURN jsonb_build_object('code','scope_closed','reason','install_reuse_scope'); END IF;
  IF EXISTS(SELECT 1 FROM v29_cordis.fibers WHERE fiber_id=v_fiber) THEN
   RETURN jsonb_build_object('code','invalid_args','reason','fiber_id'); END IF;
  SELECT * INTO f FROM v29_cordis.fibers WHERE fiber_id=inst.owner_fiber_id;
  IF NOT FOUND THEN
   RETURN jsonb_build_object('code','not_found_or_denied','reason','install_reuse_owner'); END IF;
  SELECT * INTO e FROM v29_cordis.episodes
   WHERE episode_id=inst.owner_episode_id AND fiber_id=f.fiber_id;
  IF NOT FOUND OR e.closed_at IS NOT NULL OR e.state<>'active'
   OR f.current_episode_id IS DISTINCT FROM e.episode_id THEN
   RETURN jsonb_build_object('code','owner_closing','reason','install_reuse_owner'); END IF;
  IF NOT f.want_on OR f.dispose_requested_at IS NOT NULL OR f.disposed_at IS NOT NULL
   OR f.retire_started_at IS NOT NULL THEN
   RETURN jsonb_build_object('code','owner_closing','reason','install_reuse_owner'); END IF;
  IF jsonb_typeof(f.failure)='object'
   AND v29_cordis.json_int(f.failure->'control_seq',0,9223372036854775807)
   AND (f.failure->>'control_seq')::bigint=f.control_seq THEN
   RETURN jsonb_build_object('code','owner_closing','reason','install_owner_failure'); END IF;
  IF NOT EXISTS(SELECT 1 FROM v29_cordis.installs WHERE install_id=f.install_id AND state='installed') THEN
   RETURN jsonb_build_object('code','owner_closing','reason','install_owner_install'); END IF;
  IF jsonb_typeof(e.iterator)<>'object'
   OR NOT coalesce(v29_cordis.exact_keys(e.iterator,
     ARRAY['v','next_index','registered_through','control_seq']),false)
   OR e.iterator->'v' IS DISTINCT FROM '1'::jsonb
   OR NOT v29_cordis.json_int(e.iterator->'next_index',0,2147483647)
   OR NOT v29_cordis.json_int(e.iterator->'registered_through',-1,2147483647)
   OR NOT v29_cordis.json_int(e.iterator->'control_seq',0,9223372036854775807) THEN
   RETURN jsonb_build_object('code','invalid_args','reason','install_owner_iterator'); END IF;
  SELECT coalesce(max(seq),-1)::bigint+1 INTO v_seq FROM v29_cordis.contributions
   WHERE fiber_id=f.fiber_id AND episode_id=e.episode_id;
  IF v_seq>2147483647 THEN
   RETURN jsonb_build_object('code','budget_exceeded','reason','install_owner_seq'); END IF;
  BEGIN
   IF NOT v29_cordis.fiber_live_resolve_ok(f.fiber_id,e.episode_id) THEN
    RETURN jsonb_build_object('code','owner_closing','reason','install_owner_live'); END IF;
  EXCEPTION WHEN SQLSTATE 'P0401' THEN
   RETURN jsonb_build_object('code','retry_with_closure','reason','provider_closure');
  END;
  IF EXISTS(SELECT 1 FROM v29_cordis.effects x JOIN v29_cordis.fibers xf ON xf.fiber_id=x.fiber_id
   WHERE xf.install_id=v_install AND x.status='unknown') THEN
   RETURN jsonb_build_object('code','blocked_unknown','reason','install_reuse_debt'); END IF;
  IF EXISTS(SELECT 1 FROM v29_cordis.fibers x WHERE x.install_id=v_install AND (
   x.want_on OR x.current_episode_id IS NOT NULL OR x.retire_started_at IS NOT NULL
   OR (x.disposed_at IS NULL AND (
    EXISTS(SELECT 1 FROM v29_cordis.episodes ex WHERE ex.fiber_id=x.fiber_id AND ex.closed_at IS NULL)
    OR EXISTS(SELECT 1 FROM v29_cordis.contributions cx WHERE cx.fiber_id=x.fiber_id AND cx.released_at IS NULL)
    OR EXISTS(SELECT 1 FROM v29_cordis.pins px WHERE px.released_at IS NULL AND (px.consumer_fiber_id=x.fiber_id
     OR px.contribution_id IN (SELECT contribution_id FROM v29_cordis.contributions WHERE fiber_id=x.fiber_id)))
    OR EXISTS(SELECT 1 FROM v29_cordis.runs rx WHERE rx.owner_fiber_id=x.fiber_id AND rx.ended_at IS NULL)
    OR EXISTS(SELECT 1 FROM v29_cordis.effects xx WHERE xx.status IN ('ready','claimed')
     AND (xx.fiber_id=x.fiber_id OR xx.episode_id IN (SELECT episode_id FROM v29_cordis.episodes WHERE fiber_id=x.fiber_id)
      OR xx.run_id IN (SELECT run_id FROM v29_cordis.runs WHERE owner_fiber_id=x.fiber_id))))))) THEN
   RETURN jsonb_build_object('code','install_not_ready','reason','install_reuse_fibers'); END IF;
  RETURN NULL;
 END IF;
 v_mode:=v_scope->>'mode'; v_scope_id:=(v_scope->>'id')::uuid;
 v_install:=(p_payload->>'install_id')::uuid; v_fiber:=(p_payload->>'fiber_id')::uuid;
 IF v_mode='existing' THEN
  SELECT * INTO s FROM v29_cordis.scopes WHERE scope_id=v_scope_id;
  IF NOT FOUND THEN RETURN jsonb_build_object('code','not_found_or_denied','reason','install_scope'); END IF;
  IF NOT v29_cordis.scope_lineage_open(v_scope_id) THEN
   RETURN jsonb_build_object('code','scope_closed','reason','install_scope');
  END IF;
  IF NOT v29_cordis.scope_intercept_valid(s.intercept) THEN
   RETURN jsonb_build_object('code','invalid_args','reason','install_scope');
  END IF;
 ELSE
  IF EXISTS(SELECT 1 FROM v29_cordis.scopes WHERE scope_id=v_scope_id) THEN
   RETURN jsonb_build_object('code','invalid_args','reason','scope_id');
  END IF;
  IF v_mode='child' THEN
   v_parent:=(v_scope->>'parent_id')::uuid;
   SELECT * INTO s FROM v29_cordis.scopes WHERE scope_id=v_parent;
   IF NOT FOUND THEN RETURN jsonb_build_object('code','not_found_or_denied','reason','install_parent'); END IF;
   IF NOT v29_cordis.scope_lineage_open(v_parent) THEN
    RETURN jsonb_build_object('code','scope_closed','reason','install_parent');
   END IF;
   IF NOT v29_cordis.scope_intercept_valid(s.intercept) THEN
    RETURN jsonb_build_object('code','invalid_args','reason','install_parent');
   END IF;
  END IF;
 END IF;
 IF v_owner='null'::jsonb AND v_mode='child' THEN
  RETURN jsonb_build_object('code','invalid_args','reason','install_scope_mode');
 END IF;
 IF v_owner<>'null'::jsonb AND v_mode='root' THEN
  RETURN jsonb_build_object('code','invalid_args','reason','install_scope_mode');
 END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.installs WHERE install_id=v_install) THEN
  RETURN jsonb_build_object('code','invalid_args','reason','install_id');
 END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.fibers WHERE fiber_id=v_fiber) THEN
  RETURN jsonb_build_object('code','invalid_args','reason','fiber_id');
 END IF;
 IF EXISTS(SELECT 1 FROM v29_cordis.installs WHERE scope_id=v_scope_id
  AND identity=p_payload->>'identity' AND version=p_payload->>'version') THEN
  RETURN jsonb_build_object('code','install_identity_conflict','reason','install_address');
 END IF;
 IF v_owner='null'::jsonb THEN
  IF EXISTS(SELECT 1 FROM v29_cordis.fibers WHERE owner_fiber_id IS NULL) THEN
   RETURN jsonb_build_object('code','invalid_args','reason','unique_root');
  END IF;
 ELSE
  SELECT * INTO f FROM v29_cordis.fibers WHERE fiber_id=(v_owner->>'fiber_id')::uuid;
  IF NOT FOUND THEN RETURN jsonb_build_object('code','not_found_or_denied','reason','install_owner'); END IF;
  SELECT * INTO e FROM v29_cordis.episodes
   WHERE episode_id=(v_owner->>'episode_id')::uuid AND fiber_id=f.fiber_id;
  IF NOT FOUND OR e.closed_at IS NOT NULL OR e.state<>'active'
   OR f.current_episode_id IS DISTINCT FROM e.episode_id THEN
   RETURN jsonb_build_object('code','owner_closing','reason','install_owner');
  END IF;
  IF NOT f.want_on OR f.dispose_requested_at IS NOT NULL OR f.disposed_at IS NOT NULL
   OR f.retire_started_at IS NOT NULL THEN
   RETURN jsonb_build_object('code','owner_closing','reason','install_owner');
  END IF;
  IF jsonb_typeof(f.failure)='object'
   AND v29_cordis.json_int(f.failure->'control_seq',0,9223372036854775807)
   AND (f.failure->>'control_seq')::bigint=f.control_seq THEN
   RETURN jsonb_build_object('code','owner_closing','reason','install_owner_failure');
  END IF;
  SELECT * INTO inst FROM v29_cordis.installs WHERE install_id=f.install_id;
  IF NOT FOUND OR inst.state<>'installed' THEN
   RETURN jsonb_build_object('code','owner_closing','reason','install_owner_install');
  END IF;
  IF jsonb_typeof(e.iterator)<>'object'
   OR NOT coalesce(v29_cordis.exact_keys(e.iterator,
     ARRAY['v','next_index','registered_through','control_seq']),false)
   OR e.iterator->'v' IS DISTINCT FROM '1'::jsonb
   OR NOT v29_cordis.json_int(e.iterator->'next_index',0,2147483647)
   OR NOT v29_cordis.json_int(e.iterator->'registered_through',-1,2147483647)
   OR NOT v29_cordis.json_int(e.iterator->'control_seq',0,9223372036854775807) THEN
   RETURN jsonb_build_object('code','invalid_args','reason','install_owner_iterator');
  END IF;
  SELECT coalesce(max(seq),-1)::bigint+1 INTO v_seq FROM v29_cordis.contributions
   WHERE fiber_id=f.fiber_id AND episode_id=e.episode_id;
  IF v_seq>2147483647 THEN
   RETURN jsonb_build_object('code','budget_exceeded','reason','install_owner_seq');
  END IF;
  BEGIN
   IF NOT v29_cordis.fiber_live_resolve_ok(f.fiber_id,e.episode_id) THEN
    RETURN jsonb_build_object('code','owner_closing','reason','install_owner_live'); END IF;
  EXCEPTION WHEN SQLSTATE 'P0401' THEN
   RETURN jsonb_build_object('code','retry_with_closure','reason','provider_closure');
  END;
 END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.interpret_install(p_effect_id uuid,p_principal uuid,p_outcome jsonb,p_closure jsonb)
RETURNS jsonb LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE err jsonb; payload jsonb:=p_outcome->'body'->'payload';
BEGIN
 err:=v29_cordis.install_admission(payload);
 IF err IS NOT NULL THEN
  IF err->>'code'='0A000' THEN RAISE EXCEPTION '%',err->>'reason' USING ERRCODE='0A000'; END IF;
  RETURN v29_cordis.error_v1(err->>'code',jsonb_build_object('reason',err->>'reason'));
 END IF;
 RETURN v29_cordis.install_delta(payload);
END $$;
CREATE FUNCTION v29_cordis.resolve(p_scope uuid,p_keys text[])
RETURNS TABLE(pkey text,contribution_id uuid,provider_fiber_id uuid,provider_episode_id uuid,
 provider_epoch int,descriptor jsonb,descriptor_digest text,contract_version text,available boolean)
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE scopes jsonb; bad boolean; v_key text; v_realm text; v_row record; v_i int; v_eff jsonb;
BEGIN
 IF p_keys IS NULL OR cardinality(p_keys)>256 OR array_position(p_keys,NULL) IS NOT NULL THEN RETURN; END IF;
 IF v29_cordis.scope_live_fault(p_scope) IN ('cycle','closure_overflow') THEN
  RAISE EXCEPTION 'scope closure requires retry' USING ERRCODE='P0401'; END IF;
 WITH RECURSIVE a(id,parent_id,closed_at,realm_overrides,depth,path,cycle) AS (
  SELECT s.scope_id,s.parent_scope_id,s.closed_at,s.realm_overrides,0,ARRAY[s.scope_id],false
   FROM v29_cordis.scopes s WHERE s.scope_id=p_scope
  UNION ALL
  SELECT s.scope_id,s.parent_scope_id,s.closed_at,s.realm_overrides,a.depth+1,a.path||s.scope_id,s.scope_id=ANY(a.path)
   FROM a JOIN v29_cordis.scopes s ON s.scope_id=a.parent_id
   WHERE NOT a.cycle AND a.depth<512)
 SELECT coalesce(jsonb_agg(jsonb_build_object('id',id,'overrides',realm_overrides) ORDER BY depth),'[]'::jsonb),
  coalesce(bool_or(cycle OR closed_at IS NOT NULL) OR max(depth)>=512,false)
  INTO scopes,bad FROM a;
 IF scopes='[]'::jsonb OR bad THEN
  FOR v_key IN SELECT unnest(p_keys) LOOP
   pkey:=v_key; contribution_id:=NULL; provider_fiber_id:=NULL; provider_episode_id:=NULL;
   provider_epoch:=NULL; descriptor:=NULL; descriptor_digest:=NULL; contract_version:=NULL;
   available:=false; RETURN NEXT;
  END LOOP;
  RETURN;
 END IF;
 FOR v_i IN 1..cardinality(p_keys) LOOP
  v_key:=p_keys[v_i]; v_realm:=NULL;
  SELECT realm INTO v_realm FROM (
   SELECT e.value#>>'{}' AS realm FROM jsonb_array_elements(scopes) WITH ORDINALITY s(x,ord)
    CROSS JOIN LATERAL jsonb_each(CASE WHEN jsonb_typeof(x->'overrides')='object'
      THEN x->'overrides' ELSE '{}'::jsonb END) e
    WHERE e.key=v_key AND jsonb_typeof(e.value)='string'
     AND length(e.value#>>'{}') BETWEEN 1 AND 128
    ORDER BY ord LIMIT 1) q;
  v_realm:=coalesce(v_realm,'root');
  SELECT c.contribution_id,c.fiber_id,c.episode_id,e.epoch,c.descriptor,c.contract_version INTO v_row
   FROM v29_cordis.contributions c JOIN v29_cordis.episodes e ON e.episode_id=c.episode_id
   JOIN v29_cordis.fibers f ON f.fiber_id=c.fiber_id
   JOIN v29_cordis.installs i ON i.install_id=f.install_id
   WHERE c.kind='service' AND c.realm=v_realm AND c.key=v_key
    AND c.withdrawn_at IS NULL AND c.released_at IS NULL
    AND e.closed_at IS NULL AND e.state='active' AND f.current_episode_id=e.episode_id
    AND f.want_on AND f.dispose_requested_at IS NULL AND f.disposed_at IS NULL
    AND f.retire_started_at IS NULL AND i.state='installed'
    AND v29_cordis.fiber_live_resolve_ok(f.fiber_id,e.episode_id)
    AND NOT (jsonb_typeof(f.failure)='object' AND v29_cordis.json_int(f.failure->'control_seq',0,9223372036854775807)
      AND (f.failure->>'control_seq')::bigint=f.control_seq)
   LIMIT 1;
  pkey:=v_key;
  IF FOUND THEN
   v_eff:=v29_cordis.descriptor_effective(p_scope,v_realm,v_key,v_row.descriptor,v_row.contract_version);
  END IF;
  IF FOUND AND coalesce((v_eff->>'available')::boolean,false) THEN
   contribution_id:=v_row.contribution_id; provider_fiber_id:=v_row.fiber_id;
   provider_episode_id:=v_row.episode_id; provider_epoch:=v_row.epoch;
   descriptor:=v_eff->'descriptor'; descriptor_digest:=v_eff->>'descriptor_digest';
   contract_version:=v_row.contract_version; available:=true;
  ELSE
   contribution_id:=NULL; provider_fiber_id:=NULL; provider_episode_id:=NULL;
   provider_epoch:=NULL; descriptor:=NULL; descriptor_digest:=NULL;
   contract_version:=NULL; available:=false;
  END IF;
  RETURN NEXT;
 END LOOP;
END $$;
CREATE FUNCTION v29_cordis.run_delta(p_effect_id uuid,p_outcome jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE eff v29_cordis.effects%ROWTYPE; r v29_cordis.runs%ROWTYPE; i v29_cordis.installs%ROWTYPE;
 fact jsonb; newstate jsonb; result jsonb; succs jsonb:='[]'::jsonb; it jsonb;
 body jsonb:=p_outcome->'body'; newr int; ev jsonb;
 f v29_cordis.fibers%ROWTYPE; ep v29_cordis.episodes%ROWTYPE; inst v29_cordis.installs%ROWTYPE;
 bindings jsonb; model jsonb; runid uuid; steps int; pins jsonb; contract jsonb; state jsonb;
 reason text; live_ok boolean:=false;
BEGIN
 SELECT * INTO eff FROM v29_cordis.effects WHERE effect_id=p_effect_id;
 IF NOT FOUND THEN RETURN v29_cordis.error_v1('not_found_or_denied'); END IF;
 IF eff.kind IN ('model_call','tool_call') THEN
  IF eff.run_id IS NULL THEN RETURN v29_cordis.error_v1('invalid_outcome'); END IF;
  SELECT * INTO r FROM v29_cordis.runs WHERE run_id=eff.run_id;
  IF NOT FOUND THEN RETURN v29_cordis.error_v1('invalid_outcome'); END IF;
  IF r.ended_at IS NOT NULL OR r.result IS NOT NULL THEN RETURN v29_cordis.error_v1('already_terminal'); END IF;
  IF p_outcome->>'class'='unknown' THEN
   IF v29_cordis.unknown_body_valid(eff.kind,body) IS NOT TRUE THEN
    RETURN v29_cordis.error_v1('invalid_outcome'); END IF;
   RETURN v29_cordis.unknown_delta();
  END IF;
  fact:=v29_cordis.run_settle_facts(eff,r,p_outcome);
  IF fact ? 'error' THEN RETURN fact; END IF;
  newr:=(fact->>'newr')::int; newstate:=fact->'state';
  IF fact->'intents' @> '[{"type":"close_run"}]'::jsonb THEN
   it:=fact->'intents'->0; result:=v29_cordis.run_seal_result(body,it);
   RETURN jsonb_build_object('domain',jsonb_build_array(
     jsonb_build_object('op','run_state','run_id',to_jsonb(r.run_id),'state',newstate),
     jsonb_build_object('op','run_budget','run_id',to_jsonb(r.run_id),'remaining_steps',newr),
     jsonb_build_object('op','run_seal','run_id',to_jsonb(r.run_id),'effect_id',to_jsonb(eff.effect_id),'result',result),
     jsonb_build_object('op','pins_release','fiber_id',to_jsonb(r.owner_fiber_id),
      'episode_id',to_jsonb(r.owner_episode_id),
      'pin_ids',(SELECT coalesce(jsonb_agg(p.pin_id ORDER BY p.key,p.pin_id),'[]'::jsonb)
       FROM v29_cordis.pins p WHERE p.consumer_run_id=r.run_id AND p.released_at IS NULL))),
    'receipt',jsonb_build_object('status',fact->>'status'),
    'events',jsonb_build_array(v29_cordis.run_progress(r.run_id,eff.effect_id,eff.kind,(newstate->>'step')::int,
     newr,newstate->>'phase',true,it->>'reason')),'successors','[]'::jsonb);
  END IF;
  succs:=v29_cordis.run_successors(eff,fact->'intents');
  IF succs ? 'error' THEN RETURN succs; END IF;
  RETURN jsonb_build_object('domain',jsonb_build_array(
    jsonb_build_object('op','run_state','run_id',to_jsonb(r.run_id),'state',newstate),
    jsonb_build_object('op','run_budget','run_id',to_jsonb(r.run_id),'remaining_steps',newr)),
   'receipt',jsonb_build_object('status',fact->>'status'),
   'events',jsonb_build_array(v29_cordis.run_progress(r.run_id,eff.effect_id,eff.kind,(newstate->>'step')::int,
    newr,newstate->>'phase',false,NULL)),'successors',succs);
 END IF;
 IF eff.kind<>'run_start' THEN
  RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','run_settlement_unimplemented'));
 END IF;
 IF NOT coalesce(CASE p_outcome->>'class'
  WHEN 'success' THEN v29_cordis.exact_keys(p_outcome->'body',ARRAY['v','request','steps'])
   AND p_outcome->'body'->'v'='1'::jsonb AND jsonb_typeof(p_outcome->'body'->'request')='object'
   AND v29_cordis.json_int(p_outcome->'body'->'steps',1,(v29_cordis.run_policy()->>'max_steps')::int)
  WHEN 'failure' THEN v29_cordis.exact_keys(p_outcome->'body',ARRAY['v','error'])
   AND p_outcome->'body'->'v'='1'::jsonb
   AND coalesce(v29_cordis.exact_keys(p_outcome->'body'->'error',ARRAY['code']),false)
   AND v29_cordis.json_text(p_outcome->'body'->'error'->'code')
  ELSE false END,false)
  OR NOT coalesce(v29_cordis.exact_keys(eff.input,ARRAY['v','fiber_id','episode_id','contract']),false)
  OR NOT v29_cordis.json_uuid(eff.input->'fiber_id') OR NOT v29_cordis.json_uuid(eff.input->'episode_id')
  OR eff.fiber_id IS DISTINCT FROM (eff.input->>'fiber_id')::uuid
  OR eff.episode_id IS DISTINCT FROM (eff.input->>'episode_id')::uuid THEN
  RETURN v29_cordis.error_v1('invalid_outcome'); END IF;
 IF p_outcome->>'class'='failure' THEN
  RETURN jsonb_build_object('domain','[]'::jsonb,'receipt',jsonb_build_object('status','failed'),
   'events',jsonb_build_array(v29_cordis.run_refused(eff.effect_id,'start_failed')),'successors','[]'::jsonb);
 END IF;
 SELECT * INTO f FROM v29_cordis.fibers WHERE fiber_id=eff.fiber_id;
 SELECT * INTO ep FROM v29_cordis.episodes WHERE episode_id=eff.episode_id AND fiber_id=eff.fiber_id;
 SELECT * INTO inst FROM v29_cordis.installs WHERE install_id=f.install_id;
 IF NOT FOUND OR inst.policy_ref IS DISTINCT FROM 'chat_tool' THEN
  RETURN v29_cordis.error_v1('invalid_outcome'); END IF;
 IF f.current_episode_id=eff.episode_id AND ep.state='active' AND ep.closed_at IS NULL THEN
  BEGIN live_ok:=v29_cordis.fiber_live_resolve_ok(f.fiber_id,ep.episode_id);
  EXCEPTION WHEN SQLSTATE 'P0401' THEN RETURN v29_cordis.error_v1('retry_with_closure'); END;
 END IF;
 IF NOT live_ok THEN reason:='owner_closing';
 ELSE
  bindings:=v29_cordis.run_bindings(ep.episode_id);
  IF NOT v29_cordis.run_bindings_valid(bindings)
   THEN RETURN v29_cordis.error_v1('invalid_outcome'); END IF;
  IF EXISTS(SELECT 1 FROM jsonb_array_elements(bindings) x
   WHERE x->'contract'->'replay'->'repeat' IS DISTINCT FROM 'true'::jsonb
    OR x->'contract'->'replay'->'concurrent' IS DISTINCT FROM 'true'::jsonb) THEN
   reason:='replay_right_missing';
  END IF;
 END IF;
 IF reason IS NOT NULL THEN
  RETURN jsonb_build_object('domain','[]'::jsonb,'receipt',jsonb_build_object('status','succeeded'),
   'events',jsonb_build_array(v29_cordis.run_refused(eff.effect_id,reason)),'successors','[]'::jsonb);
 END IF;
 SELECT x INTO model FROM jsonb_array_elements(bindings) x WHERE x->>'capability'='model_call' LIMIT 1;
 runid:=v29_cordis.run_id_for(eff.effect_id); steps:=(p_outcome->'body'->>'steps')::int;
 SELECT jsonb_agg(jsonb_build_object('id',v29_cordis.run_pin_id_for(runid,x->>'key'),
   'key',x->>'key','contribution_id',x->'contribution_id',
   'provider_episode_id',x->'provider_episode_id','provider_epoch',x->'provider_epoch')
   ORDER BY x->>'key') INTO pins FROM jsonb_array_elements(bindings) x;
 state:=jsonb_build_object('v',1,'origin',eff.effect_id,'step',0,'phase','model',
  'batch','[]'::jsonb,'final',false);
 contract:=jsonb_build_object('contract_version',model->'contract'->>'contract_version',
  'handler_digest',model->'contract'->>'handler_digest');
 ev:=v29_cordis.run_progress(runid,eff.effect_id,'run_start',0,steps,'model',false,NULL);
 RETURN jsonb_build_object('domain',jsonb_build_array(
   jsonb_build_object('op','run_create','id',to_jsonb(runid),'owner_fiber_id',to_jsonb(f.fiber_id),
    'owner_episode_id',to_jsonb(ep.episode_id),'scope_id',to_jsonb(f.scope_id),'state',state,
    'remaining_steps',steps),
   jsonb_build_object('op','run_pin_bind','run_id',to_jsonb(runid),'pins',pins)),
  'receipt',jsonb_build_object('status','succeeded'),
  'events',jsonb_build_array(ev),
  'successors',jsonb_build_array(jsonb_build_object('ordinal',0,'kind','model_call',
   'input',jsonb_build_object('v',1,'run_id',to_jsonb(runid),
    'pin_id',v29_cordis.run_pin_id_for(runid,model->>'key'),'key',model->>'key',
    'digests',v29_cordis.run_digests_of(bindings),'contract',contract))));
END $$;
CREATE FUNCTION v29_cordis.validate_activation_event(p_effect_id uuid,p_fiber uuid,p_delta jsonb,
 p_actor text) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE plan jsonb; ops jsonb; item jsonb; actual jsonb:='[]'; input jsonb; facts jsonb;
 exec jsonb; created int:=0;
BEGIN
 plan:=v29_cordis.activation_event_plan(p_fiber,p_effect_id,p_actor);
 IF plan ? 'error' THEN RETURN v29_cordis.error_v1('invalid_outcome',
  jsonb_build_object('reason',plan->>'error')); END IF;
 IF p_delta->'successors' IS DISTINCT FROM plan->'successors' THEN
  RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','activation_successors')); END IF;
 ops:=plan->'ops';
 SELECT coalesce(jsonb_agg(x.value ORDER BY x.ord),'[]') INTO actual
  FROM jsonb_array_elements(p_delta->'domain') WITH ORDINALITY x(value,ord)
  WHERE x.value->>'op' IN ('dispatch_open','listener_append','listener_settle','dispatch_settle');
 IF actual IS DISTINCT FROM ops THEN
  RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','activation_ops')); END IF;
 FOR item IN SELECT value FROM jsonb_array_elements(ops) LOOP
  IF item->>'op'='listener_append' THEN
   created:=created+1; input:=item->'input';
   facts:=v29_cordis.listener_facts((input->>'contribution_id')::uuid);
   IF facts IS NULL OR NOT (coalesce(v29_cordis.listener_available(facts),false)
    OR ((facts->>'fiber_id')=p_fiber::text
     AND (facts->>'episode_id')=(p_delta->'events'->0->'payload'->>'episode_id')
     AND facts->>'episode_state'='reloading'))
    OR facts->'descriptor' IS DISTINCT FROM input->'descriptor'
    OR facts->>'descriptor_digest' IS DISTINCT FROM input->>'descriptor_digest'
    OR v29_cordis.listener_contract(facts->'descriptor',facts->'contracts')
     IS DISTINCT FROM input->'contract' THEN
    RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','activation_input')); END IF;
  ELSIF item->>'op'='listener_settle' THEN
   IF item->>'source'='in_db' THEN
    SELECT x->'input' INTO input FROM jsonb_array_elements(ops) x
     WHERE x->>'op'='listener_append' AND v29_cordis.successor_effect_id(p_actor,
      (x->'input'->>'dispatch_id')::uuid,(x->>'ordinal')::int,'listener_call')=(item->>'effect_id')::uuid;
    IF input IS NULL THEN RETURN v29_cordis.error_v1('invalid_outcome',
     jsonb_build_object('reason','activation_settle')); END IF;
    exec:=v29_cordis.listener_exec(input->'descriptor'->'exec',input->'params',input->'acc');
    IF ((exec->>'ok')::boolean AND (item->'outcome'->>'class'<>'success'
      OR item->'outcome'->'body'->'result'->'value' IS DISTINCT FROM exec->'value'))
     OR (NOT (exec->>'ok')::boolean AND (item->'outcome'->>'class'<>'failure'
      OR item->'outcome'->'body'->'error' IS DISTINCT FROM exec->'error')) THEN
     RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','activation_exec')); END IF;
   ELSIF item->'outcome'->'body'->'error'->>'code'<>'listener_unavailable' THEN
    RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','activation_unavailable')); END IF;
  ELSIF item->>'op'='dispatch_settle' AND NOT coalesce(v29_cordis.exact_keys(item,
    ARRAY['op','dispatch_id','result']),false) THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','activation_settle')); END IF;
 END LOOP;
 IF created>16 THEN RETURN v29_cordis.error_v1('invalid_outcome',
  jsonb_build_object('reason','activation_budget')); END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.validate_install_domain(p_outcome jsonb,p_delta jsonb,p_closure jsonb)
RETURNS jsonb LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE payload jsonb:=p_outcome->'body'->'payload'; v_scope jsonb:=payload->'scope';
 v_owner jsonb:=payload->'owner'; err jsonb; v_scope_id uuid:=(v_scope->>'id')::uuid;
 v_install uuid:=(payload->>'install_id')::uuid; v_fiber uuid:=(payload->>'fiber_id')::uuid;
 v_created boolean:=v_scope->>'mode'<>'existing'; v_ops text[]; v_item jsonb; v_cnt int;
 v_child uuid; v_seq bigint; v_next int; v_owner_fiber uuid; v_owner_ep uuid;
 inst v29_cordis.installs%ROWTYPE;
BEGIN
 err:=v29_cordis.install_admission(payload);
 IF err IS NOT NULL THEN
  IF err->>'code'='0A000' THEN RAISE EXCEPTION '%',err->>'reason' USING ERRCODE='0A000'; END IF;
  RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','install_admission'));
 END IF;
 IF payload ? 'mode' THEN
  SELECT * INTO inst FROM v29_cordis.installs WHERE install_id=v_install;
  IF NOT FOUND THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','install_admission')); END IF;
  v_owner:=jsonb_build_object('fiber_id',to_jsonb(inst.owner_fiber_id),
   'episode_id',to_jsonb(inst.owner_episode_id));
  v_scope_id:=inst.scope_id; v_created:=false;
 END IF;
 IF v_owner<>'null'::jsonb THEN
  v_owner_fiber:=(v_owner->>'fiber_id')::uuid; v_owner_ep:=(v_owner->>'episode_id')::uuid;
 END IF;
 v_ops:=ARRAY(SELECT x->>'op' FROM jsonb_array_elements(p_delta->'domain') x);
 IF payload ? 'mode' THEN
  -- A reuse delta is fiber-only: no scope/install create, exactly one child ledger entry.
  IF (SELECT count(*) FROM unnest(v_ops) o
      WHERE o NOT IN ('fiber_create','contribution_append','episode_progress'))<>0
   OR (SELECT count(*) FROM unnest(v_ops) o WHERE o='fiber_create')<>1
   OR (SELECT count(*) FROM unnest(v_ops) o WHERE o='contribution_append')<>1
   OR (SELECT count(*) FROM unnest(v_ops) o WHERE o='episode_progress')<>1 THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','install_rows'));
  END IF;
 ELSE
  IF v_created THEN
  IF (SELECT count(*) FROM unnest(v_ops) o WHERE o='scope_create')<>1 THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','install_scope'));
  END IF;
  SELECT value INTO v_item FROM jsonb_array_elements(p_delta->'domain') x
   WHERE x.value->>'op'='scope_create' LIMIT 1;
  IF (v_item->>'id')::uuid<>v_scope_id
   OR v_item->'parent_id' IS DISTINCT FROM (CASE WHEN v_scope->>'mode'='child'
     THEN v_scope->'parent_id' ELSE 'null'::jsonb END)
   OR v_item->'realm_overrides' IS DISTINCT FROM v_scope->'realm_overrides'
   OR coalesce(v_item->'intercept','{}'::jsonb) IS DISTINCT FROM
     (CASE WHEN v_scope ? 'intercept' THEN v_scope->'intercept' ELSE '{}'::jsonb END) THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','install_scope'));
  END IF;
 ELSE
  IF (SELECT count(*) FROM unnest(v_ops) o WHERE o='scope_create')<>0 THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','install_scope'));
  END IF;
 END IF;
 IF (SELECT count(*) FROM unnest(v_ops) o WHERE o='install_create')<>1
  OR (SELECT count(*) FROM unnest(v_ops) o WHERE o='fiber_create')<>1 THEN
  RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','install_rows'));
 END IF;
 SELECT value INTO v_item FROM jsonb_array_elements(p_delta->'domain') x
  WHERE x.value->>'op'='install_create' LIMIT 1;
 IF (v_item->>'id')::uuid<>v_install OR (v_item->>'scope_id')::uuid<>v_scope_id
  OR v_item->'owner_fiber_id' IS DISTINCT FROM (CASE WHEN v_owner='null'::jsonb
    THEN 'null'::jsonb ELSE to_jsonb(v_owner_fiber) END)
  OR v_item->'owner_episode_id' IS DISTINCT FROM (CASE WHEN v_owner='null'::jsonb
    THEN 'null'::jsonb ELSE to_jsonb(v_owner_ep) END)
  OR v_item->>'identity' IS DISTINCT FROM payload->>'identity'
  OR v_item->>'version' IS DISTINCT FROM payload->>'version'
  OR v_item->'manifest' IS DISTINCT FROM payload->'manifest'
  OR v_item->>'artifact_digest' IS DISTINCT FROM payload->>'artifact_digest'
  OR v_item->>'artifact_kind' IS DISTINCT FROM payload->>'artifact_kind'
  OR v_item->'contracts' IS DISTINCT FROM payload->'contracts'
  OR v_item->'policy_ref' IS DISTINCT FROM payload->'policy_ref'
  OR v_item->'overlay' IS DISTINCT FROM payload->'overlay' THEN
  RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','install_rows'));
  END IF;
 END IF;
 SELECT value INTO v_item FROM jsonb_array_elements(p_delta->'domain') x
  WHERE x.value->>'op'='fiber_create' LIMIT 1;
 IF (v_item->>'id')::uuid<>v_fiber OR (v_item->>'install_id')::uuid<>v_install
  OR (v_item->>'scope_id')::uuid<>v_scope_id
  OR v_item->'owner_id' IS DISTINCT FROM (CASE WHEN v_owner='null'::jsonb
    THEN 'null'::jsonb ELSE to_jsonb(v_owner_fiber) END)
  OR v_item->'owner_episode_id' IS DISTINCT FROM (CASE WHEN v_owner='null'::jsonb
    THEN 'null'::jsonb ELSE to_jsonb(v_owner_ep) END) THEN
  RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','install_rows'));
 END IF;
 v_child:=NULL;
 IF v_owner='null'::jsonb THEN
  IF (SELECT count(*) FROM unnest(v_ops) o WHERE o IN ('contribution_append','episode_progress'))<>0 THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','install_ledger'));
  END IF;
 ELSE
  IF (SELECT count(*) FROM unnest(v_ops) o WHERE o='contribution_append')<>1
   OR (SELECT count(*) FROM unnest(v_ops) o WHERE o='episode_progress')<>1 THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','install_ledger'));
  END IF;
  SELECT value INTO v_item FROM jsonb_array_elements(p_delta->'domain') x
   WHERE x.value->>'op'='contribution_append' LIMIT 1;
  v_child:=(v_item->>'id')::uuid;
  IF EXISTS(SELECT 1 FROM v29_cordis.contributions WHERE contribution_id=v_child) THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','install_ledger'));
  END IF;
  SELECT coalesce(max(seq),-1)::bigint+1 INTO v_seq FROM v29_cordis.contributions
   WHERE fiber_id=(v_owner->>'fiber_id')::uuid AND episode_id=(v_owner->>'episode_id')::uuid;
  SELECT (iterator->>'next_index')::int INTO v_next FROM v29_cordis.episodes
   WHERE episode_id=(v_owner->>'episode_id')::uuid;
  IF (v_item->>'fiber_id')::uuid<>(v_owner->>'fiber_id')::uuid
   OR (v_item->>'episode_id')::uuid<>(v_owner->>'episode_id')::uuid
   OR (v_item->>'seq')::bigint<>v_seq OR v_item->>'kind'<>'child'
   OR v_item->'realm'<>'null'::jsonb OR v_item->'key'<>'null'::jsonb
   OR v_item->'descriptor' IS DISTINCT FROM jsonb_build_object('child_fiber_id',to_jsonb(v_fiber))
   OR v_item->'prev_contribution_id'<>'null'::jsonb
   OR v_item->'inverse' IS DISTINCT FROM jsonb_build_object('op','dispose_child')
   OR v_item->>'contract_version'<>'1' THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','install_ledger'));
  END IF;
  SELECT value INTO v_item FROM jsonb_array_elements(p_delta->'domain') x
   WHERE x.value->>'op'='episode_progress' LIMIT 1;
  IF (v_item->>'episode_id')::uuid<>(v_owner->>'episode_id')::uuid
   OR (v_item->>'next_index')::int<>v_next OR (v_item->>'registered_through')::bigint<>v_seq THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','install_ledger'));
  END IF;
 END IF;
 IF jsonb_array_length(p_delta->'events')<>1 THEN
  RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','event_cardinality'));
 END IF;
 v_item:=p_delta->'events'->0;
 IF payload ? 'mode' THEN
  IF v_item->>'entity_type'<>'install' OR (v_item->>'entity_id')::uuid<>v_install
   OR v_item->>'event_kind'<>'install_reused'
   OR v_item->'payload'->'scope_id' IS DISTINCT FROM to_jsonb(v_scope_id)
   OR v_item->'payload'->'fiber_id' IS DISTINCT FROM to_jsonb(v_fiber)
   OR v_item->'payload'->'owner_fiber_id' IS DISTINCT FROM to_jsonb(v_owner_fiber)
   OR v_item->'payload'->'owner_episode_id' IS DISTINCT FROM to_jsonb(v_owner_ep)
   OR v_item->'payload'->'child_contribution_id' IS DISTINCT FROM to_jsonb(v_child) THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','event_shape'));
  END IF;
 ELSIF v_item->>'entity_type'<>'install' OR (v_item->>'entity_id')::uuid<>v_install
  OR v_item->>'event_kind'<>'install_created'
  OR v_item->'payload'->'scope_id' IS DISTINCT FROM to_jsonb(v_scope_id)
  OR v_item->'payload'->'scope_created' IS DISTINCT FROM to_jsonb(v_created)
  OR v_item->'payload'->'fiber_id' IS DISTINCT FROM to_jsonb(v_fiber)
  OR v_item->'payload'->'owner_fiber_id' IS DISTINCT FROM (CASE WHEN v_owner='null'::jsonb
    THEN 'null'::jsonb ELSE to_jsonb(v_owner_fiber) END)
  OR v_item->'payload'->'owner_episode_id' IS DISTINCT FROM (CASE WHEN v_owner='null'::jsonb
    THEN 'null'::jsonb ELSE to_jsonb(v_owner_ep) END)
  OR v_item->'payload'->'child_contribution_id' IS DISTINCT FROM (CASE WHEN v_child IS NULL
    THEN 'null'::jsonb ELSE to_jsonb(v_child) END) THEN
  RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','event_shape'));
 END IF;
 IF p_delta->'successors'<>'[]'::jsonb THEN
  RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','install_successor'));
 END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.validate_run_domain(p_effect_id uuid,p_principal uuid,p_outcome jsonb,p_delta jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE eff v29_cordis.effects%ROWTYPE; r v29_cordis.runs%ROWTYPE; expect jsonb;
 f v29_cordis.fibers%ROWTYPE; bindings jsonb; model jsonb; runid uuid; reason text;
 live_ok boolean; n_seal int; fact jsonb; newstate jsonb; intents jsonb; newr int; pins jsonb; state jsonb;
BEGIN
 SELECT * INTO eff FROM v29_cordis.effects WHERE effect_id=p_effect_id;
 IF NOT FOUND THEN RETURN v29_cordis.error_v1('invalid_outcome'); END IF;
 expect:=v29_cordis.run_delta(p_effect_id,p_outcome);
 IF expect IS NULL OR expect ? 'error' OR p_delta IS DISTINCT FROM expect THEN
  RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','run_delta')); END IF;
 IF eff.kind='run_start' THEN
  SELECT * INTO f FROM v29_cordis.fibers WHERE fiber_id=eff.fiber_id;
  IF NOT FOUND OR NOT EXISTS(SELECT 1 FROM v29_cordis.installs i
   WHERE i.install_id=f.install_id AND i.policy_ref='chat_tool') THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','run_start_delta')); END IF;
  runid:=v29_cordis.run_id_for(eff.effect_id);
  IF p_outcome->>'class'='success' THEN
   bindings:=v29_cordis.run_bindings(eff.episode_id);
   live_ok:=f.current_episode_id=eff.episode_id AND EXISTS(SELECT 1 FROM v29_cordis.episodes e
   WHERE e.episode_id=eff.episode_id AND e.fiber_id=eff.fiber_id AND e.state='active' AND e.closed_at IS NULL)
    AND v29_cordis.fiber_live_resolve_ok(f.fiber_id,eff.episode_id);
  END IF;
  IF p_delta->'domain'<>'[]'::jsonb THEN
   SELECT b INTO model FROM jsonb_array_elements(bindings) b WHERE b->>'capability'='model_call';
   IF NOT coalesce(v29_cordis.json_int(p_outcome->'body'->'steps',1,64),false)
    OR live_ok IS NOT TRUE OR NOT v29_cordis.run_bindings_valid(bindings)
    OR EXISTS(SELECT 1 FROM jsonb_array_elements(bindings) b WHERE b->'contract'->'replay'
     IS DISTINCT FROM '{"repeat":true,"concurrent":true}'::jsonb) THEN
    RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','run_start_delta')); END IF;
   state:=jsonb_build_object('v',1,'origin',eff.effect_id,'step',0,'phase','model','batch','[]'::jsonb,'final',false);
   pins:=(SELECT jsonb_agg(jsonb_build_object('id',v29_cordis.run_pin_id_for(runid,b->>'key'),
     'key',b->>'key','contribution_id',b->'contribution_id','provider_episode_id',
     b->'provider_episode_id','provider_epoch',b->'provider_epoch') ORDER BY b->>'key')
    FROM jsonb_array_elements(bindings) b);
   IF p_delta IS DISTINCT FROM jsonb_build_object('domain',jsonb_build_array(
     jsonb_build_object('op','run_create','id',to_jsonb(runid),'owner_fiber_id',to_jsonb(eff.fiber_id),
      'owner_episode_id',to_jsonb(eff.episode_id),'scope_id',to_jsonb(f.scope_id),'state',state,
      'remaining_steps',(p_outcome->'body'->>'steps')::int),
     jsonb_build_object('op','run_pin_bind','run_id',to_jsonb(runid),'pins',pins)),
    'receipt',jsonb_build_object('status','succeeded'),
    'events',jsonb_build_array(v29_cordis.run_progress(runid,eff.effect_id,'run_start',0,
     (p_outcome->'body'->>'steps')::int,'model',false,NULL)),
    'successors',jsonb_build_array(jsonb_build_object('ordinal',0,'kind','model_call','input',
     jsonb_build_object('v',1,'run_id',to_jsonb(runid),'pin_id',v29_cordis.run_pin_id_for(runid,model->>'key'),
      'key',model->>'key','digests',v29_cordis.run_digests_of(bindings),'contract',jsonb_build_object(
       'contract_version',model->'contract'->>'contract_version',
       'handler_digest',model->'contract'->>'handler_digest'))))) THEN
    RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','run_start_delta')); END IF;
  ELSE
   reason:=CASE WHEN p_outcome->>'class'<>'success' THEN 'start_failed'
    WHEN NOT live_ok THEN 'owner_closing'
    WHEN NOT v29_cordis.run_bindings_valid(bindings) THEN NULL
    WHEN EXISTS(SELECT 1 FROM jsonb_array_elements(bindings) b WHERE b->'contract'->'replay'
     IS DISTINCT FROM '{"repeat":true,"concurrent":true}'::jsonb) THEN 'replay_right_missing' END;
   IF reason IS NULL OR p_delta IS DISTINCT FROM jsonb_build_object('domain','[]'::jsonb,
    'receipt',jsonb_build_object('status',CASE p_outcome->>'class' WHEN 'success' THEN 'succeeded'
     ELSE 'failed' END),'events',jsonb_build_array(v29_cordis.run_refused(eff.effect_id,reason)),
    'successors','[]'::jsonb) THEN
    RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','run_start_refusal')); END IF;
  END IF;
 ELSIF eff.kind IN ('model_call','tool_call') THEN
  SELECT * INTO r FROM v29_cordis.runs WHERE run_id=eff.run_id;
  IF NOT FOUND THEN RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','run_state')); END IF;
  IF p_outcome->>'class'='unknown' THEN
   IF v29_cordis.unknown_body_valid(eff.kind,p_outcome->'body') IS NOT TRUE
    OR p_delta IS DISTINCT FROM v29_cordis.unknown_delta() THEN
    RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','run_unknown')); END IF;
  ELSE
   fact:=v29_cordis.run_settle_facts(eff,r,p_outcome);
   IF fact ? 'error' THEN RETURN v29_cordis.error_v1('invalid_outcome',
    jsonb_build_object('reason','run_facts')); END IF;
   newstate:=fact->'state'; intents:=fact->'intents'; newr:=(fact->>'newr')::int;
   n_seal:=CASE WHEN intents @> '[{"type":"close_run"}]'::jsonb THEN 2 ELSE 0 END;
   expect:=jsonb_build_object('domain',jsonb_build_array(
     jsonb_build_object('op','run_state','run_id',to_jsonb(r.run_id),'state',newstate),
     jsonb_build_object('op','run_budget','run_id',to_jsonb(r.run_id),'remaining_steps',newr))
    || CASE WHEN n_seal=2 THEN jsonb_build_array(
     jsonb_build_object('op','run_seal','run_id',to_jsonb(r.run_id),'effect_id',to_jsonb(p_effect_id),
      'result',v29_cordis.run_seal_result(p_outcome->'body',intents->0)),
     jsonb_build_object('op','pins_release','fiber_id',to_jsonb(r.owner_fiber_id),
      'episode_id',to_jsonb(r.owner_episode_id),'pin_ids',(SELECT coalesce(jsonb_agg(p.pin_id ORDER BY p.key,p.pin_id),
       '[]'::jsonb) FROM v29_cordis.pins p WHERE p.consumer_run_id=r.run_id AND p.released_at IS NULL)))
     ELSE '[]'::jsonb END,
    'receipt',jsonb_build_object('status',fact->>'status'),
    'events',jsonb_build_array(v29_cordis.run_progress(r.run_id,eff.effect_id,eff.kind,(newstate->>'step')::int,
     newr,newstate->>'phase',n_seal=2,CASE WHEN n_seal=2 THEN intents->0->>'reason' END)),
    'successors',v29_cordis.run_successors(eff,intents));
   IF p_delta IS DISTINCT FROM expect THEN
    RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','run_state_delta')); END IF;
  END IF;
 END IF; RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.activation_admission(p_fiber uuid,p_control boolean DEFAULT false) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE f v29_cordis.fibers%ROWTYPE; inst v29_cordis.installs%ROWTYPE;
 o v29_cordis.fibers%ROWTYPE; oe v29_cordis.episodes%ROWTYPE; oi v29_cordis.installs%ROWTYPE;
BEGIN
 SELECT * INTO f FROM v29_cordis.fibers WHERE fiber_id=p_fiber;
 IF NOT FOUND THEN RETURN jsonb_build_object('code','not_found_or_denied','reason','reconcile_fiber'); END IF;
 SELECT * INTO inst FROM v29_cordis.installs WHERE install_id=f.install_id;
 IF NOT FOUND OR inst.state<>'installed' THEN
  RETURN jsonb_build_object('code','install_not_ready','reason','reconcile_install'); END IF;
 IF v29_cordis.install_overlay_valid(inst.manifest,inst.overlay,inst.contracts) IS NOT NULL THEN
  RETURN v29_cordis.activation_fail('install_overlay'); END IF;
 IF v29_cordis.scope_live_fault(f.scope_id) IN ('cycle','closure_overflow') THEN
  RETURN jsonb_build_object('code','retry_with_closure','reason','provider_closure');
 ELSIF v29_cordis.scope_live_fault(f.scope_id)='intercept' THEN
  RETURN v29_cordis.activation_fail('install_intercept'); END IF;
 IF NOT v29_cordis.scope_lineage_open(f.scope_id) THEN
  RETURN jsonb_build_object('code','scope_closed','reason','reconcile_scope'); END IF;
 IF v29_cordis.lineage_fault(f.fiber_id) IS NOT NULL THEN
  RETURN jsonb_build_object('code','retry_with_closure','reason','provider_closure'); END IF;
 IF f.dispose_requested_at IS NOT NULL OR f.disposed_at IS NOT NULL
  OR v29_cordis.dispose_ancestor_sealed(f.fiber_id)
  OR (NOT p_control AND f.retire_started_at IS NOT NULL) THEN
  RETURN jsonb_build_object('code','owner_closing','reason','fiber_closed'); END IF;
 IF f.owner_fiber_id IS NOT NULL THEN
  SELECT * INTO o FROM v29_cordis.fibers WHERE fiber_id=f.owner_fiber_id;
  SELECT * INTO oe FROM v29_cordis.episodes WHERE episode_id=f.owner_episode_id AND fiber_id=o.fiber_id;
  IF NOT FOUND OR oe.closed_at IS NOT NULL OR oe.state<>'active' OR o.current_episode_id IS DISTINCT FROM oe.episode_id
   OR NOT o.want_on OR o.dispose_requested_at IS NOT NULL OR o.disposed_at IS NOT NULL
   OR o.retire_started_at IS NOT NULL THEN
   RETURN jsonb_build_object('code','owner_closing','reason','reconcile_owner'); END IF;
  IF jsonb_typeof(o.failure)='object' AND v29_cordis.json_int(o.failure->'control_seq',0,9223372036854775807)
   AND (o.failure->>'control_seq')::bigint=o.control_seq THEN
   RETURN jsonb_build_object('code','owner_closing','reason','reconcile_owner_failure'); END IF;
  SELECT * INTO oi FROM v29_cordis.installs WHERE install_id=o.install_id;
  IF NOT FOUND OR oi.state<>'installed' THEN
   RETURN jsonb_build_object('code','owner_closing','reason','reconcile_owner_install'); END IF;
  BEGIN
   IF NOT v29_cordis.fiber_live_resolve_ok(o.fiber_id,oe.episode_id) THEN
    RETURN jsonb_build_object('code','owner_closing','reason','reconcile_owner_live'); END IF;
  EXCEPTION WHEN SQLSTATE 'P0401' THEN
   RETURN jsonb_build_object('code','retry_with_closure','reason','provider_closure');
  END;
 END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.activation_bindings(p_fiber uuid,p_scope uuid,p_requires jsonb,p_check jsonb) RETURNS jsonb
LANGUAGE plpgsql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE v_i int; v_key text; v_row record; v_view jsonb:='{}'::jsonb; v_pins jsonb:='[]'::jsonb;
 v_keys jsonb:='[]'::jsonb; v_pin_ids jsonb:='[]'::jsonb; v_providers uuid[]:=ARRAY[]::uuid[];
 v_pin uuid; v_err jsonb; v_policy jsonb;
BEGIN
 IF jsonb_typeof(p_requires)<>'array' THEN RETURN v29_cordis.activation_fail('requires_shape'); END IF;
 FOR v_i IN 0..jsonb_array_length(p_requires)-1 LOOP
  v_key:=v29_cordis.require_key(p_requires->v_i);
  IF v_key IS NULL OR length(v_key) NOT BETWEEN 1 AND 128 THEN RETURN v29_cordis.activation_fail('require_key'); END IF;
  SELECT * INTO v_row FROM v29_cordis.resolve(p_scope,ARRAY[v_key]);
  IF NOT FOUND OR NOT v_row.available THEN RETURN v29_cordis.activation_fail('dependency_missing'); END IF;
  v_policy:=coalesce(p_check->v_key,'null'::jsonb);
  IF NOT v29_cordis.check_policy_ok(v_policy,v_row.descriptor) THEN RETURN v29_cordis.activation_fail('check_failed'); END IF;
  v_err:=v29_cordis.provider_closure_ok(v_row.provider_fiber_id,v_row.provider_episode_id);
  IF v_err IS NOT NULL THEN RETURN v_err; END IF;
  v_pin:=gen_random_uuid();
  v_view:=v_view||jsonb_build_object(v_key,jsonb_build_object(
   'contribution_id',to_jsonb(v_row.contribution_id),'provider_fiber_id',to_jsonb(v_row.provider_fiber_id),
   'provider_episode_id',to_jsonb(v_row.provider_episode_id),'provider_epoch',to_jsonb(v_row.provider_epoch),
   'descriptor_digest',to_jsonb(v_row.descriptor_digest),'contract_version',to_jsonb(v_row.contract_version)));
  v_pins:=v_pins||jsonb_build_array(jsonb_build_object('id',to_jsonb(v_pin),'key',to_jsonb(v_key),
   'contribution_id',to_jsonb(v_row.contribution_id),'provider_episode_id',to_jsonb(v_row.provider_episode_id),
   'provider_epoch',to_jsonb(v_row.provider_epoch)));
  v_keys:=v_keys||jsonb_build_array(to_jsonb(v_key));
  v_pin_ids:=v_pin_ids||jsonb_build_array(to_jsonb(v_pin));
  v_providers:=v_providers||ARRAY[v_row.provider_fiber_id];
 END LOOP;
 v_err:=v29_cordis.activation_dag(p_fiber,v_providers);
 IF v_err IS NOT NULL THEN RETURN v_err; END IF;
 RETURN jsonb_build_object('view',v_view,'pins',v_pins,'keys',v_keys,'pin_ids',v_pin_ids);
END $$;
CREATE FUNCTION v29_cordis.activation_candidate_refs(p_fiber uuid) RETURNS jsonb
LANGUAGE sql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 WITH src AS (SELECT f.fiber_id,f.scope_id,f.current_episode_id FROM v29_cordis.fibers f WHERE f.fiber_id=p_fiber),
 cand AS (SELECT value c FROM jsonb_array_elements(v29_cordis.activation_candidates(p_fiber))), refs AS ( SELECT jsonb_build_object('t','scopes','id',s::text) r FROM src
   CROSS JOIN LATERAL unnest(v29_cordis.activation_scope_chain(src.scope_id)) s
  UNION ALL SELECT jsonb_build_object('t','fibers','id',src.fiber_id::text) FROM src
  UNION ALL SELECT jsonb_build_object('t','episodes','id',src.current_episode_id::text) FROM src
  UNION ALL SELECT jsonb_build_object('t',v.t,'id',v.id) FROM cand CROSS JOIN LATERAL (VALUES
   ('installs',c->>'install_id'),('fibers',c->>'provider_fiber_id'), ('episodes',c->>'provider_episode_id'),('contributions',c->>'contribution_id')) v(t,id))
 SELECT coalesce(jsonb_agg(DISTINCT r),'[]') FROM refs
$$;
CREATE FUNCTION v29_cordis.activation_consistent(p_fiber uuid) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE f v29_cordis.fibers%ROWTYPE; ep v29_cordis.episodes%ROWTYPE; inst v29_cordis.installs%ROWTYPE;
 v_key text; v_i int; v_row record; v_bind jsonb; v_pin v29_cordis.pins%ROWTYPE; v_n int; v_err jsonb;
BEGIN
 SELECT * INTO f FROM v29_cordis.fibers WHERE fiber_id=p_fiber;
 IF NOT FOUND OR NOT f.want_on OR f.current_episode_id IS NULL THEN RETURN v29_cordis.activation_fail('phase_drift'); END IF;
 SELECT * INTO ep FROM v29_cordis.episodes WHERE episode_id=f.current_episode_id AND fiber_id=f.fiber_id;
 IF NOT FOUND OR ep.closed_at IS NOT NULL OR ep.state<>'reloading' THEN RETURN v29_cordis.activation_fail('phase_drift'); END IF;
 IF jsonb_typeof(ep.iterator)<>'object' OR NOT v29_cordis.exact_keys(ep.iterator,ARRAY['v','next_index','registered_through','control_seq'])
  OR ep.iterator->'v' IS DISTINCT FROM '1'::jsonb
  OR NOT v29_cordis.json_int(ep.iterator->'next_index',0,2147483647)
  OR NOT v29_cordis.json_int(ep.iterator->'registered_through',-1,2147483647)
  OR NOT v29_cordis.json_int(ep.iterator->'control_seq',0,9223372036854775807)
  OR (ep.iterator->>'control_seq')::bigint<>f.control_seq THEN
  RETURN v29_cordis.activation_fail('iterator_drift'); END IF;
 v_err:=v29_cordis.activation_admission(f.fiber_id);
 IF v_err IS NOT NULL THEN RETURN v29_cordis.activation_fail(coalesce(v_err->>'reason','admission_drift')); END IF;
 SELECT * INTO inst FROM v29_cordis.installs WHERE install_id=f.install_id;
 IF jsonb_typeof(inst.manifest->'requires')<>'array' OR jsonb_typeof(ep.committed_view)<>'object'
  OR (SELECT count(*) FROM jsonb_object_keys(ep.committed_view))<>jsonb_array_length(inst.manifest->'requires') THEN
  RETURN v29_cordis.activation_fail('view_drift'); END IF;
 FOR v_i IN 0..jsonb_array_length(inst.manifest->'requires')-1 LOOP
  v_key:=v29_cordis.require_key(inst.manifest->'requires'->v_i);
  IF v_key IS NULL OR NOT (ep.committed_view ? v_key) THEN RETURN v29_cordis.activation_fail('view_drift'); END IF;
  v_bind:=ep.committed_view->v_key;
  SELECT * INTO v_row FROM v29_cordis.resolve(f.scope_id,ARRAY[v_key]);
  IF NOT FOUND OR NOT v_row.available
   OR v_row.contribution_id IS DISTINCT FROM (v_bind->>'contribution_id')::uuid
   OR v_row.provider_fiber_id IS DISTINCT FROM (v_bind->>'provider_fiber_id')::uuid
   OR v_row.provider_episode_id IS DISTINCT FROM (v_bind->>'provider_episode_id')::uuid
   OR v_row.provider_epoch IS DISTINCT FROM (v_bind->>'provider_epoch')::int
   OR v_row.descriptor_digest IS DISTINCT FROM v_bind->>'descriptor_digest'
   OR v_row.contract_version IS DISTINCT FROM v_bind->>'contract_version'
   OR NOT v29_cordis.check_policy_ok(coalesce(inst.manifest->'check'->v_key,'null'::jsonb),v_row.descriptor) THEN
   RETURN v29_cordis.activation_fail('binding_drift'); END IF;
  SELECT * INTO v_pin FROM v29_cordis.pins WHERE consumer_fiber_id=f.fiber_id AND consumer_episode_id=ep.episode_id
   AND key=v_key AND released_at IS NULL;
  IF NOT FOUND OR v_pin.contribution_id IS DISTINCT FROM v_row.contribution_id
   OR v_pin.provider_epoch IS DISTINCT FROM v_row.provider_epoch
   OR v_pin.provider_fiber_id IS DISTINCT FROM v_row.provider_fiber_id
   OR v_pin.provider_episode_id IS DISTINCT FROM v_row.provider_episode_id
   OR v_pin.frozen_descriptor IS DISTINCT FROM (SELECT c.descriptor FROM v29_cordis.contributions c
    WHERE c.contribution_id=v_pin.contribution_id)
   OR v_pin.contract_digest IS DISTINCT FROM (SELECT c.contract_digest FROM v29_cordis.contributions c
    WHERE c.contribution_id=v_pin.contribution_id) THEN
   RETURN v29_cordis.activation_fail('pin_drift'); END IF;
  v_err:=v29_cordis.provider_closure_ok(v_row.provider_fiber_id,v_row.provider_episode_id);
  IF v_err IS NOT NULL THEN RETURN v_err; END IF;
 END LOOP;
 SELECT count(*) INTO v_n FROM v29_cordis.pins WHERE consumer_fiber_id=f.fiber_id AND consumer_episode_id=ep.episode_id AND released_at IS NULL;
 IF v_n<>jsonb_array_length(inst.manifest->'requires') THEN RETURN v29_cordis.activation_fail('pin_drift'); END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.assert_delta_applied(p_delta jsonb) RETURNS void
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE item jsonb; ok boolean;
BEGIN
 FOR item IN SELECT value FROM jsonb_array_elements(p_delta->'domain') LOOP
  IF item->>'op' IN ('dispatch_open','listener_append','listener_settle','dispatch_settle') THEN
   CONTINUE; END IF;
  ok:=true;
  CASE item->>'op'
  WHEN 'scope_create' THEN
   SELECT parent_scope_id IS NOT DISTINCT FROM (item->>'parent_id')::uuid
    AND realm_overrides=item->'realm_overrides'
    AND intercept=coalesce(item->'intercept','{}'::jsonb) INTO ok
    FROM v29_cordis.scopes WHERE scope_id=(item->>'id')::uuid;
  WHEN 'install_create' THEN
   SELECT i.state='installed' AND i.scope_id=(item->>'scope_id')::uuid
    AND i.owner_fiber_id IS NOT DISTINCT FROM CASE WHEN item->'owner_fiber_id'='null'::jsonb
      THEN NULL ELSE (item->>'owner_fiber_id')::uuid END
    AND i.owner_episode_id IS NOT DISTINCT FROM CASE WHEN item->'owner_episode_id'='null'::jsonb
      THEN NULL ELSE (item->>'owner_episode_id')::uuid END
    AND i.identity=item->>'identity' AND i.version=item->>'version'
    AND i.manifest=item->'manifest' AND i.contracts=item->'contracts'
    AND i.artifact_kind=item->>'artifact_kind'
    AND i.artifact_bytes_digest=item->>'artifact_digest'
    AND i.manifest_digest=digests.manifest_digest
    AND i.contracts_digest=digests.contracts_digest
    AND i.logical_artifact_id=artifact_identity.logical_artifact_id
    AND i.build_id IS NULL AND i.approval_id IS NULL AND i.attestation_id IS NULL
    AND i.policy_ref IS NOT DISTINCT FROM CASE WHEN item->'policy_ref'='null'::jsonb
      THEN NULL ELSE item->>'policy_ref' END
    AND i.overlay=item->'overlay' INTO ok
    FROM v29_cordis.installs i
    CROSS JOIN LATERAL (
     SELECT encode(sha256(convert_to(v29_cordis.canonical_json(item->'manifest'),'UTF8')),'hex') AS manifest_digest,
      encode(sha256(convert_to(v29_cordis.canonical_json(item->'contracts'),'UTF8')),'hex') AS contracts_digest
    ) digests
    CROSS JOIN LATERAL (
     SELECT encode(sha256(convert_to('v29.artifact.v1','UTF8') || '\x00'::bytea ||
       convert_to(v29_cordis.canonical_json(jsonb_build_object(
        'artifact_kind',item->>'artifact_kind',
        'artifact_digest',item->>'artifact_digest',
        'manifest_digest',digests.manifest_digest,
        'contracts_digest',digests.contracts_digest)),'UTF8')),'hex') AS logical_artifact_id
    ) artifact_identity
    WHERE i.install_id=(item->>'id')::uuid;
  WHEN 'fiber_create' THEN
   SELECT install_id=(item->>'install_id')::uuid AND scope_id=(item->>'scope_id')::uuid
    AND owner_fiber_id IS NOT DISTINCT FROM (item->>'owner_id')::uuid AND NOT want_on AND control_seq=0 INTO ok
    FROM v29_cordis.fibers WHERE fiber_id=(item->>'id')::uuid;
  WHEN 'episode_begin' THEN
   SELECT e.committed_view=item->'committed_view' AND e.iterator=item->'iterator'
    AND f.current_episode_id=e.episode_id AND e.state='reloading'
    AND v29_cordis.activation_consistent(f.fiber_id) IS NULL INTO ok
    FROM v29_cordis.episodes e JOIN v29_cordis.fibers f ON f.fiber_id=e.fiber_id
    WHERE e.episode_id=(item->>'id')::uuid;
  WHEN 'install_dispose_request' THEN
   SELECT state='dispose_pending' INTO ok FROM v29_cordis.installs
    WHERE install_id=(item->>'install_id')::uuid;
  WHEN 'fiber_dispose_request' THEN
   SELECT NOT want_on AND control_seq=(item->>'control_seq')::bigint
    AND dispose_requested_at IS NOT NULL INTO ok
    FROM v29_cordis.fibers WHERE fiber_id=(item->>'fiber_id')::uuid;
  WHEN 'fiber_dispose_finish' THEN
   SELECT dispose_requested_at IS NOT NULL AND disposed_at IS NOT NULL INTO ok
    FROM v29_cordis.fibers WHERE fiber_id=(item->>'fiber_id')::uuid;
  WHEN 'install_dispose_finish' THEN
   SELECT state='disposed' AND v29_cordis.dispose_block_reason(install_id) IS NULL
    AND NOT EXISTS(SELECT 1 FROM v29_cordis.fibers f WHERE f.install_id=i.install_id
     AND f.disposed_at IS NULL) INTO ok
    FROM v29_cordis.installs i WHERE install_id=(item->>'install_id')::uuid;
  WHEN 'fiber_control' THEN
   SELECT want_on=(item->>'want_on')::boolean AND control_seq=(item->>'control_seq')::bigint INTO ok
    FROM v29_cordis.fibers WHERE fiber_id=(item->>'fiber_id')::uuid;
  WHEN 'fiber_retire' THEN
   SELECT retire_started_at IS NOT NULL INTO ok FROM v29_cordis.fibers WHERE fiber_id=(item->>'fiber_id')::uuid;
  WHEN 'episode_close_start' THEN
   SELECT e.state='closing' AND e.outcome=item->>'outcome' AND e.closed_at IS NULL
    AND (item->'failure'='null'::jsonb OR f.failure=item->'failure') INTO ok
    FROM v29_cordis.episodes e JOIN v29_cordis.fibers f ON f.current_episode_id=e.episode_id
    WHERE e.episode_id=(item->>'episode_id')::uuid AND f.fiber_id=(item->>'fiber_id')::uuid;
  WHEN 'contributions_withdraw' THEN
   SELECT count(*)=jsonb_array_length(item->'contribution_ids') AND coalesce(bool_and(
    state='withdrawn' AND withdrawn_at IS NOT NULL AND released_at IS NULL
    AND fiber_id=(item->>'fiber_id')::uuid
    AND episode_id=(item->>'episode_id')::uuid),true) INTO ok FROM v29_cordis.contributions
    WHERE contribution_id IN (SELECT jsonb_array_elements_text(item->'contribution_ids')::uuid);
  WHEN 'contribution_append' THEN
   SELECT descriptor=item->'descriptor' AND inverse=item->'inverse' AND seq=(item->>'seq')::int
    AND fiber_id=(item->>'fiber_id')::uuid AND episode_id=(item->>'episode_id')::uuid
    AND state='active' AND withdrawn_at IS NULL AND released_at IS NULL AND kind=item->>'kind'
    AND realm IS NOT DISTINCT FROM item->>'realm' AND key IS NOT DISTINCT FROM item->>'key'
    AND contract_version=item->>'contract_version'
    AND descriptor_digest=encode(sha256(convert_to(v29_cordis.canonical_json(item->'descriptor'),'UTF8')),'hex')
    AND inverse_digest=encode(sha256(convert_to(v29_cordis.canonical_json(item->'inverse'),'UTF8')),'hex')
    AND contract_digest=encode(sha256(convert_to(v29_cordis.canonical_json(to_jsonb(item->>'contract_version')),'UTF8')),'hex')
    AND prev_contribution_id IS NOT DISTINCT FROM (item->>'prev_contribution_id')::uuid
    INTO ok FROM v29_cordis.contributions WHERE contribution_id=(item->>'id')::uuid;
  WHEN 'episode_progress' THEN
   SELECT iterator->'next_index'=item->'next_index' AND iterator->'registered_through'=item->'registered_through'
    INTO ok FROM v29_cordis.episodes WHERE episode_id=(item->>'episode_id')::uuid;
  WHEN 'episode_activate' THEN
   SELECT state='active' AND v29_cordis.fiber_live_resolve_ok(fiber_id,episode_id)
    INTO ok FROM v29_cordis.episodes WHERE episode_id=(item->>'episode_id')::uuid;
  WHEN 'contribution_inverse' THEN
   SELECT count(*)=jsonb_array_length(item->'contribution_ids') AND coalesce(bool_and(
    c.state='released' AND c.released_at IS NOT NULL AND c.withdrawn_at IS NOT NULL
    AND c.released_at>=c.withdrawn_at
    AND c.fiber_id=(item->>'fiber_id')::uuid AND c.episode_id=(item->>'episode_id')::uuid
    AND (c.prev_contribution_id IS NULL OR EXISTS(
     SELECT 1 FROM v29_cordis.contributions p WHERE p.contribution_id=c.prev_contribution_id))),true)
    INTO ok FROM v29_cordis.contributions c
    WHERE c.contribution_id IN (SELECT jsonb_array_elements_text(item->'contribution_ids')::uuid);
   IF ok THEN
    SELECT NOT EXISTS(SELECT 1 FROM v29_cordis.pins p WHERE p.released_at IS NULL
      AND p.contribution_id IN (SELECT jsonb_array_elements_text(item->'contribution_ids')::uuid)) INTO ok;
   END IF;
  WHEN 'pins_release' THEN
   SELECT count(*)=jsonb_array_length(item->'pin_ids') AND coalesce(bool_and(
    released_at IS NOT NULL AND ((consumer_fiber_id=(item->>'fiber_id')::uuid
      AND consumer_episode_id=(item->>'episode_id')::uuid)
     OR consumer_run_id IN (SELECT run_id FROM v29_cordis.runs
      WHERE owner_fiber_id=(item->>'fiber_id')::uuid AND owner_episode_id=(item->>'episode_id')::uuid))),true)
    INTO ok FROM v29_cordis.pins
    WHERE pin_id IN (SELECT jsonb_array_elements_text(item->'pin_ids')::uuid);
  WHEN 'run_create' THEN
   SELECT status='running' AND state=item->'state' AND remaining_steps=(item->>'remaining_steps')::int
    AND owner_fiber_id=(item->>'owner_fiber_id')::uuid
    AND owner_episode_id=(item->>'owner_episode_id')::uuid
    AND scope_id=(item->>'scope_id')::uuid AND ended_at IS NULL
    INTO ok FROM v29_cordis.runs WHERE run_id=(item->>'id')::uuid;
  WHEN 'run_pin_bind' THEN
   SELECT count(*)=jsonb_array_length(item->'pins') AND coalesce(bool_and(
    p.released_at IS NULL AND p.consumer_run_id=(item->>'run_id')::uuid
    AND p.key=x->>'key' AND p.contribution_id=(x->>'contribution_id')::uuid
    AND p.provider_epoch=(x->>'provider_epoch')::int
    AND p.provider_fiber_id=c.fiber_id AND p.provider_episode_id=c.episode_id
    AND p.frozen_descriptor=c.descriptor AND p.contract_digest=c.contract_digest
    AND c.released_at IS NULL AND e.epoch=p.provider_epoch
    AND c.contribution_id=p.contribution_id AND e.episode_id=c.episode_id),true)
    INTO ok FROM jsonb_array_elements(item->'pins') x
    JOIN v29_cordis.pins p ON p.pin_id=(x->>'id')::uuid
    JOIN v29_cordis.contributions c ON c.contribution_id=p.contribution_id
    JOIN v29_cordis.episodes e ON e.episode_id=c.episode_id;
  WHEN 'run_state' THEN
   SELECT state=item->'state' INTO ok FROM v29_cordis.runs WHERE run_id=(item->>'run_id')::uuid;
  WHEN 'run_budget' THEN
   SELECT remaining_steps=(item->>'remaining_steps')::int AND remaining_steps>=0
    INTO ok FROM v29_cordis.runs WHERE run_id=(item->>'run_id')::uuid;
  WHEN 'run_seal' THEN
   SELECT ended_at IS NOT NULL AND result=item->'result'
    AND status=CASE item->'result'->>'reason' WHEN 'final' THEN 'terminal_success' ELSE 'terminal_failure' END
    AND NOT EXISTS(SELECT 1 FROM v29_cordis.effects x WHERE x.run_id=r.run_id
     AND x.effect_id IS DISTINCT FROM (item->>'effect_id')::uuid
     AND (x.kind='host_io' OR x.status IN ('ready','claimed','unknown')))
    INTO ok FROM v29_cordis.runs r WHERE r.run_id=(item->>'run_id')::uuid;
  WHEN 'episode_close' THEN
   SELECT e.closed_at IS NOT NULL AND e.state='closed'
    AND f.current_episode_id IS NULL AND f.retire_started_at IS NULL
    AND NOT EXISTS(SELECT 1 FROM v29_cordis.contributions c
     WHERE c.fiber_id=f.fiber_id AND c.episode_id=e.episode_id AND c.released_at IS NULL)
    AND NOT EXISTS(SELECT 1 FROM v29_cordis.runs r
     WHERE r.owner_fiber_id=f.fiber_id AND r.owner_episode_id=e.episode_id AND r.ended_at IS NULL)
    AND NOT EXISTS(SELECT 1 FROM v29_cordis.pins p WHERE p.released_at IS NULL AND (
      (p.consumer_fiber_id=f.fiber_id AND p.consumer_episode_id=e.episode_id)
      OR p.consumer_run_id IN (SELECT run_id FROM v29_cordis.runs
        WHERE owner_fiber_id=f.fiber_id AND owner_episode_id=e.episode_id)
      OR p.contribution_id IN (SELECT contribution_id FROM v29_cordis.contributions
        WHERE fiber_id=f.fiber_id AND episode_id=e.episode_id)))
    AND NOT EXISTS(SELECT 1 FROM v29_cordis.contributions c WHERE c.fiber_id=f.fiber_id
      AND c.episode_id=e.episode_id AND c.kind='child'
      AND NOT (v29_cordis.json_uuid(c.descriptor->'child_fiber_id') AND EXISTS(
       SELECT 1 FROM v29_cordis.fibers cf WHERE cf.fiber_id=(c.descriptor->>'child_fiber_id')::uuid
        AND cf.disposed_at IS NOT NULL)))
    INTO ok FROM v29_cordis.episodes e JOIN v29_cordis.fibers f ON f.fiber_id=e.fiber_id
    WHERE e.episode_id=(item->>'episode_id')::uuid AND f.fiber_id=(item->>'fiber_id')::uuid;
  ELSE NULL;
  END CASE;
  IF ok IS DISTINCT FROM true THEN
   RAISE EXCEPTION 'domain postcondition failed: %',item->>'op' USING ERRCODE='23514'; END IF;
 END LOOP;
END $$;
CREATE FUNCTION v29_cordis.interpret_settlement(p_effect_id uuid,p_principal uuid,p_outcome jsonb,p_closure jsonb) RETURNS jsonb
LANGUAGE plpgsql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE k text;
BEGIN
 SELECT kind INTO k FROM v29_cordis.effects WHERE effect_id=p_effect_id;
 IF k IN ('run_start','model_call','tool_call') THEN
  RETURN v29_cordis.run_delta(p_effect_id,p_outcome);
 ELSIF k='listener_call' THEN
  RETURN v29_cordis.event_delta(p_effect_id,p_outcome);
 END IF;
 RAISE EXCEPTION 'DP1 lifecycle settlement is not implemented' USING ERRCODE='0A000';
END $$;
CREATE FUNCTION v29_cordis.ensure_branch(p_fiber uuid,p_expected bigint) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE f v29_cordis.fibers%ROWTYPE; inst v29_cordis.installs%ROWTYPE;
 ep v29_cordis.episodes%ROWTYPE; built jsonb; slot boolean; failed boolean;
BEGIN
 SELECT * INTO f FROM v29_cordis.fibers WHERE fiber_id=p_fiber;
 IF NOT FOUND THEN RETURN v29_cordis.branch_error('not_found_or_denied','reconcile_fiber',NULL); END IF;
 SELECT * INTO inst FROM v29_cordis.installs WHERE install_id=f.install_id;
 IF NOT FOUND THEN
  RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason','install_missing'); END IF;
 IF f.current_episode_id IS NOT NULL THEN
  SELECT * INTO ep FROM v29_cordis.episodes WHERE episode_id=f.current_episode_id AND fiber_id=f.fiber_id;
  IF NOT FOUND OR ep.closed_at IS NOT NULL THEN
   RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason','phase_drift'); END IF;
 ELSIF EXISTS(SELECT 1 FROM v29_cordis.episodes WHERE fiber_id=f.fiber_id AND closed_at IS NULL) THEN
  RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason','phase_drift');
 ELSIF f.retire_started_at IS NOT NULL THEN
  RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason','phase_drift'); END IF;
 IF v29_cordis.ensure_emission_missing(f.fiber_id) THEN
  RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason','missing_reconcile_successor'); END IF;
 slot:=v29_cordis.reconcile_slot_open(f.fiber_id);
 IF inst.state='disposed' AND f.disposed_at IS NULL THEN
  RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason','phase_drift'); END IF;
 IF (f.disposed_at IS NOT NULL OR inst.state='disposed')
  AND (f.current_episode_id IS NOT NULL OR slot) THEN
  RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason','phase_drift'); END IF;
 IF f.current_episode_id IS NOT NULL AND ep.state='reloading' AND NOT slot THEN
  RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason','missing_reconcile_successor'); END IF;
 IF f.current_episode_id IS NOT NULL AND ep.state='closing' AND NOT slot
  AND EXISTS(SELECT 1 FROM v29_cordis.events ev WHERE ev.entity_type='fiber' AND ev.entity_id=f.fiber_id
   AND ev.event_kind IN ('contributions_released','pins_released')
   AND ev.payload->>'episode_id'=ep.episode_id::text) THEN
  RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason','missing_reconcile_successor'); END IF;
 IF p_expected IS DISTINCT FROM f.control_seq THEN
  RETURN v29_cordis.branch_error('stale_generation','reconcile_generation',NULL); END IF;
 IF slot THEN RETURN v29_cordis.branch_error('stale_generation','ensure_slot_present',NULL); END IF;
 IF f.disposed_at IS NOT NULL OR inst.state='disposed' THEN
  RETURN v29_cordis.branch_error('stale_generation','ensure_no_work',NULL); END IF;
 built:=v29_cordis.reconcile_branch(f.fiber_id,'advance',p_expected);
 IF built->>'kind'='error' THEN
  IF built->>'sqlstate'='0A000' THEN RETURN built; END IF;
  IF built->>'code' IN ('already_terminal','owner_closing') THEN
   RETURN v29_cordis.branch_error('stale_generation','ensure_no_work',NULL); END IF;
  RETURN built;
 END IF;
 IF built->>'kind' IN ('active_noop','idle_noop') THEN
  RETURN v29_cordis.branch_error('stale_generation','ensure_no_work',NULL); END IF;
 IF built->>'kind'='p1' THEN
  failed:=jsonb_typeof(f.failure)='object'
   AND v29_cordis.json_int(f.failure->'control_seq',0,9223372036854775807)
   AND (f.failure->>'control_seq')::bigint=f.control_seq;
  IF failed THEN RETURN v29_cordis.branch_error('stale_generation','ensure_failure_suppressed',NULL); END IF;
 ELSIF built->>'kind' NOT IN ('leave','p6') THEN
  RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason','ensure_branch'); END IF;
 RETURN jsonb_build_object('kind','p0','mode','schedule','control_seq',to_jsonb(f.control_seq));
END $$;
CREATE FUNCTION v29_cordis.reconcile_branch(p_fiber uuid,p_action text,p_expected bigint) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE f v29_cordis.fibers%ROWTYPE; ep v29_cordis.episodes%ROWTYPE; inst v29_cordis.installs%ROWTYPE;
 err jsonb; item jsonb; bind jsonb; row record; live jsonb; ids jsonb; k text; v_realm text; plan jsonb; v_kind text;
 pinrec record; frozen_eff jsonb;
 v_i int; v_next int; v_len int; seen text[]:=ARRAY[]::text[]; retire boolean; slot boolean;
BEGIN
 IF p_action NOT IN ('on','off','retry','advance','ensure') THEN
  RETURN v29_cordis.branch_error('invalid_args','reconcile_action',NULL); END IF;
 SELECT * INTO f FROM v29_cordis.fibers WHERE fiber_id=p_fiber;
 IF NOT FOUND THEN RETURN v29_cordis.branch_error('not_found_or_denied','reconcile_fiber',NULL); END IF;
 IF p_action='ensure' THEN RETURN v29_cordis.ensure_branch(f.fiber_id,p_expected); END IF;
 SELECT * INTO inst FROM v29_cordis.installs WHERE install_id=f.install_id;
 IF p_action IN ('on','off','retry') AND p_expected IS DISTINCT FROM f.control_seq THEN
  RETURN v29_cordis.branch_error('stale_generation','reconcile_generation',NULL); END IF;
 IF p_action IN ('on','off','retry') AND (f.disposed_at IS NOT NULL OR inst.state='disposed') THEN
  RETURN v29_cordis.branch_error('already_terminal','reconcile_terminal',NULL); END IF;
 IF p_action IN ('on','off','retry') AND (f.dispose_requested_at IS NOT NULL OR inst.state='dispose_pending') THEN
  RETURN v29_cordis.branch_error('owner_closing','reconcile_dispose',NULL); END IF;
 slot:=v29_cordis.reconcile_slot_open(f.fiber_id);
 IF f.current_episode_id IS NOT NULL THEN
  SELECT * INTO ep FROM v29_cordis.episodes WHERE episode_id=f.current_episode_id AND fiber_id=f.fiber_id;
 END IF;
 retire:=f.current_episode_id IS NOT NULL AND f.retire_started_at IS NULL;
 IF p_action='on' THEN
  IF f.want_on THEN RETURN jsonb_build_object('kind','p0','mode','noop'); END IF;
  err:=v29_cordis.activation_admission(f.fiber_id,true);
  IF err IS NOT NULL THEN
   IF err->>'code'='0A000' THEN RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason',err->>'reason'); END IF;
   RETURN v29_cordis.branch_error(err->>'code',err->>'reason',NULL); END IF;
  IF f.control_seq=9223372036854775807 THEN RETURN v29_cordis.branch_error('budget_exceeded','control_seq',NULL); END IF;
  RETURN jsonb_build_object('kind','p0','mode','on','want_on',true,'control_seq',to_jsonb(f.control_seq+1),
   'coalesce',slot,'retire',false);
 END IF;
 IF p_action='off' THEN
  IF f.want_on THEN
   IF f.control_seq=9223372036854775807 THEN RETURN v29_cordis.branch_error('budget_exceeded','control_seq',NULL); END IF;
   RETURN jsonb_build_object('kind','p0','mode','off','want_on',false,'control_seq',to_jsonb(f.control_seq+1),
    'coalesce',slot,'retire',retire,'episode_id',to_jsonb(f.current_episode_id));
  END IF;
  IF NOT slot AND f.current_episode_id IS NOT NULL AND ep.closed_at IS NULL THEN
   RETURN jsonb_build_object('kind','p0','mode','schedule','control_seq',to_jsonb(f.control_seq));
  END IF;
  RETURN jsonb_build_object('kind','p0','mode','noop');
 END IF;
 IF p_action='retry' THEN
  err:=v29_cordis.activation_admission(f.fiber_id,true);
  IF err IS NOT NULL THEN
   IF err->>'code'='0A000' THEN RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason',err->>'reason'); END IF;
   RETURN v29_cordis.branch_error(err->>'code',err->>'reason',NULL); END IF;
  IF NOT f.want_on OR NOT (
    (jsonb_typeof(f.failure)='object' AND v29_cordis.json_int(f.failure->'control_seq',0,9223372036854775807)
     AND (f.failure->>'control_seq')::bigint=f.control_seq)
    OR (f.current_episode_id IS NOT NULL AND ep.state='closing')) THEN
   RETURN v29_cordis.branch_error('stale_generation','retry_generation',NULL); END IF;
  IF f.control_seq=9223372036854775807 THEN RETURN v29_cordis.branch_error('budget_exceeded','control_seq',NULL); END IF;
  RETURN jsonb_build_object('kind','p0','mode','retry','want_on',true,'control_seq',to_jsonb(f.control_seq+1),
   'coalesce',slot,'retire',retire AND ep.state IS DISTINCT FROM 'closing','episode_id',to_jsonb(f.current_episode_id));
 END IF;
 IF f.current_episode_id IS NOT NULL AND (NOT FOUND OR ep.closed_at IS NOT NULL) THEN
  RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason','phase_drift'); END IF;
 IF f.current_episode_id IS NOT NULL AND ep.state='closing' THEN
  RETURN jsonb_build_object('kind','p6'); END IF;
 IF f.current_episode_id IS NULL THEN
  IF EXISTS(SELECT 1 FROM v29_cordis.episodes WHERE fiber_id=f.fiber_id AND closed_at IS NULL) THEN
   RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason','phase_drift'); END IF;
  IF f.disposed_at IS NOT NULL OR inst.state='disposed' THEN
   RETURN v29_cordis.branch_error('already_terminal','reconcile_terminal',NULL); END IF;
  -- Settle an obsolete NULL-fence slot without letting its frozen input begin a new generation.
  IF p_expected IS DISTINCT FROM f.control_seq OR NOT f.want_on THEN
   RETURN jsonb_build_object('kind','idle_noop'); END IF;
  err:=v29_cordis.activation_admission(f.fiber_id);
  IF err IS NOT NULL THEN
   IF err->>'code'='0A000' THEN RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason',err->>'reason'); END IF;
   RETURN v29_cordis.branch_error(err->>'code',err->>'reason',NULL); END IF;
  IF NOT v29_cordis.manifest_shape_valid(inst.manifest,inst.contracts) THEN
   RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason','manifest_drift'); END IF;
  IF jsonb_typeof(inst.manifest->'requires')<>'array' THEN
   RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason','requires_shape'); END IF;
  FOR v_i IN 0..jsonb_array_length(inst.manifest->'requires')-1 LOOP
   k:=v29_cordis.require_key(inst.manifest->'requires'->v_i);
   IF k IS NULL OR length(k) NOT BETWEEN 1 AND 128 THEN
    RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason','require_key'); END IF;
   BEGIN
    SELECT * INTO row FROM v29_cordis.resolve(f.scope_id,ARRAY[k]);
   EXCEPTION WHEN SQLSTATE 'P0401' THEN
    RETURN v29_cordis.branch_error('retry_with_closure','provider_closure',NULL);
   END;
   IF NOT FOUND OR NOT row.available THEN
    RETURN v29_cordis.branch_error('dependency_unresolved','dependency_missing',k); END IF;
   IF NOT v29_cordis.check_policy_ok(coalesce(inst.manifest->'check'->k,'null'::jsonb),row.descriptor) THEN
    RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason','check_failed'); END IF;
  END LOOP;
  RETURN jsonb_build_object('kind','p1');
 END IF;
 IF ep.state='active' THEN
  live:=v29_cordis.fiber_live_state(f.fiber_id,ep.episode_id);
  IF coalesce((live->>'closure_overflow')::boolean,false) OR coalesce((live->>'cycle')::boolean,false) THEN
   RETURN v29_cordis.branch_error('retry_with_closure','provider_closure',NULL); END IF;
  IF live->>'reason'='pin_forgery' THEN
   RETURN v29_cordis.branch_error('receipt_conflict','pin_drift',NULL); END IF;
  IF coalesce((live->>'live')::boolean,false) THEN RETURN jsonb_build_object('kind','active_noop'); END IF;
  ids:=v29_cordis.withdraw_ids(f.fiber_id,ep.episode_id);
  IF jsonb_array_length(ids)>256 THEN RETURN v29_cordis.branch_error('retry_with_closure','withdraw_budget',NULL); END IF;
  RETURN jsonb_build_object('kind','leave','outcome','retire','reason',CASE
    WHEN NOT f.want_on THEN 'target_drift'
    WHEN f.retire_started_at IS NOT NULL THEN 'control_drift'
    WHEN f.dispose_requested_at IS NOT NULL OR f.disposed_at IS NOT NULL THEN 'dispose'
    WHEN live->>'reason'='failure' THEN 'failure' ELSE 'dependency_lost' END,
   'episode_id',to_jsonb(ep.episode_id),'epoch',to_jsonb(ep.epoch),
   'control_seq',to_jsonb((ep.iterator->>'control_seq')::bigint),'retire',f.retire_started_at IS NULL,
   'withdraw_ids',ids,'failure','null'::jsonb);
 END IF;
 IF ep.state<>'reloading' THEN RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason','phase_drift'); END IF;
 IF jsonb_typeof(ep.iterator)<>'object' OR NOT v29_cordis.json_int(ep.iterator->'control_seq',0,9223372036854775807) THEN
  RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason','iterator_drift'); END IF;
 IF NOT f.want_on THEN RETURN v29_cordis.branch_divert(ep,'target_drift',retire); END IF;
 IF p_expected IS DISTINCT FROM f.control_seq
  OR (ep.iterator->>'control_seq')::bigint IS DISTINCT FROM f.control_seq THEN
  RETURN v29_cordis.branch_divert(ep,'control_drift',retire); END IF;
 err:=v29_cordis.activation_admission(f.fiber_id);
 IF err IS NOT NULL THEN
  IF err->>'code'='retry_with_closure' THEN RETURN v29_cordis.branch_error('retry_with_closure','provider_closure'); END IF;
  RETURN v29_cordis.branch_divert(ep,CASE WHEN err->>'reason' LIKE '%dispose%' OR f.dispose_requested_at IS NOT NULL
   THEN 'dispose' ELSE 'control_drift' END,retire); END IF;
 IF jsonb_typeof(ep.committed_view)<>'object' OR jsonb_typeof(inst.manifest->'requires')<>'array'
  OR (SELECT count(*) FROM jsonb_object_keys(ep.committed_view))<>jsonb_array_length(inst.manifest->'requires') THEN
  RETURN v29_cordis.branch_divert(ep,'target_drift',retire); END IF;
 IF (SELECT count(*) FROM v29_cordis.pins WHERE consumer_fiber_id=f.fiber_id AND consumer_episode_id=ep.episode_id
   AND released_at IS NULL)<>jsonb_array_length(inst.manifest->'requires') THEN
  RETURN v29_cordis.branch_error('receipt_conflict','pin_drift',NULL); END IF;
 IF jsonb_typeof(inst.manifest->'requires')='array' AND jsonb_typeof(ep.committed_view)='object' THEN
  FOR v_i IN 0..jsonb_array_length(inst.manifest->'requires')-1 LOOP
   k:=v29_cordis.require_key(inst.manifest->'requires'->v_i);
   bind:=ep.committed_view->k;
   IF k IS NULL OR bind IS NULL THEN RETURN v29_cordis.branch_divert(ep,'target_drift',retire); END IF;
   SELECT p.contribution_id,p.provider_fiber_id,p.provider_episode_id,p.provider_epoch,p.contract_digest,
    p.frozen_descriptor,c.fiber_id AS contribution_fiber_id,c.episode_id AS contribution_episode_id,
    c.kind AS contribution_kind,c.key AS contribution_key,c.realm AS contribution_realm,
    c.descriptor AS contribution_descriptor,c.contract_digest AS contribution_contract_digest,
    c.contract_version AS contribution_contract_version,c.released_at AS contribution_released_at,
    pe.epoch AS contribution_epoch
    INTO pinrec
    FROM v29_cordis.pins p JOIN v29_cordis.contributions c ON c.contribution_id=p.contribution_id
    JOIN v29_cordis.episodes pe ON pe.episode_id=c.episode_id AND pe.fiber_id=c.fiber_id
    WHERE p.consumer_fiber_id=f.fiber_id AND p.consumer_episode_id=ep.episode_id
     AND p.key=k AND p.released_at IS NULL;
   IF NOT FOUND
    OR pinrec.contribution_kind<>'service'
    OR pinrec.contribution_key IS DISTINCT FROM k
    OR pinrec.contribution_realm IS DISTINCT FROM v29_cordis.service_realm(f.scope_id,k)
    OR pinrec.provider_fiber_id IS DISTINCT FROM pinrec.contribution_fiber_id
    OR pinrec.provider_episode_id IS DISTINCT FROM pinrec.contribution_episode_id
    OR pinrec.provider_epoch IS DISTINCT FROM pinrec.contribution_epoch
    OR pinrec.contract_digest IS DISTINCT FROM pinrec.contribution_contract_digest
    OR pinrec.frozen_descriptor IS DISTINCT FROM pinrec.contribution_descriptor
    OR pinrec.contribution_released_at IS NOT NULL
    OR pinrec.contract_digest IS DISTINCT FROM encode(sha256(convert_to(
     v29_cordis.canonical_json(to_jsonb(pinrec.contribution_contract_version)),'UTF8')),'hex')
    OR pinrec.contribution_id IS DISTINCT FROM (bind->>'contribution_id')::uuid
    OR pinrec.provider_fiber_id IS DISTINCT FROM (bind->>'provider_fiber_id')::uuid
    OR pinrec.provider_episode_id IS DISTINCT FROM (bind->>'provider_episode_id')::uuid
    OR pinrec.provider_epoch IS DISTINCT FROM (bind->>'provider_epoch')::int
    OR pinrec.contribution_contract_version IS DISTINCT FROM bind->>'contract_version' THEN
    RETURN v29_cordis.branch_error('receipt_conflict','pin_drift',k);
   END IF;
   frozen_eff:=v29_cordis.descriptor_effective(f.scope_id,pinrec.contribution_realm,k,
    pinrec.frozen_descriptor,pinrec.contribution_contract_version);
   IF NOT coalesce((frozen_eff->>'available')::boolean,false)
    OR (frozen_eff->>'descriptor_digest') IS DISTINCT FROM bind->>'descriptor_digest' THEN
    RETURN v29_cordis.branch_error('receipt_conflict','pin_drift',k);
   END IF;
   BEGIN
    SELECT * INTO row FROM v29_cordis.resolve(f.scope_id,ARRAY[k]);
   EXCEPTION WHEN SQLSTATE 'P0401' THEN
    RETURN v29_cordis.branch_error('retry_with_closure','provider_closure',NULL);
   END;
   IF NOT FOUND OR NOT row.available
    OR row.contribution_id IS DISTINCT FROM (bind->>'contribution_id')::uuid
    OR row.provider_fiber_id IS DISTINCT FROM (bind->>'provider_fiber_id')::uuid
    OR row.provider_episode_id IS DISTINCT FROM (bind->>'provider_episode_id')::uuid
    OR row.provider_epoch IS DISTINCT FROM (bind->>'provider_epoch')::int
    OR row.descriptor_digest IS DISTINCT FROM bind->>'descriptor_digest'
    OR row.contract_version IS DISTINCT FROM bind->>'contract_version' THEN
    RETURN v29_cordis.branch_divert(ep,'target_drift',retire); END IF;
   IF NOT EXISTS(SELECT 1 FROM v29_cordis.pins p WHERE p.consumer_fiber_id=f.fiber_id
     AND p.consumer_episode_id=ep.episode_id AND p.key=k AND p.released_at IS NULL
     AND p.contribution_id=row.contribution_id AND p.provider_epoch=row.provider_epoch) THEN
    RETURN v29_cordis.branch_divert(ep,'target_drift',retire); END IF;
   IF NOT v29_cordis.check_policy_ok(coalesce(inst.manifest->'check'->k,'null'::jsonb),row.descriptor) THEN
    RETURN v29_cordis.branch_raise(ep,'p3','provider_unavailable','check_failed',k,retire); END IF;
   IF jsonb_typeof(inst.manifest->'requires'->v_i)='object'
    AND inst.manifest->'requires'->v_i->>'contract_version' IS NOT NULL
    AND inst.manifest->'requires'->v_i->>'contract_version' IS DISTINCT FROM row.contract_version THEN
    RETURN v29_cordis.branch_raise(ep,'p3','registration_stale','contract_drift',k,retire); END IF;
  END LOOP;
 END IF;
 plan:=v29_cordis.registration_plan(inst);
 IF plan IS NULL THEN
  RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason','manifest_drift'); END IF;
 v_next:=(ep.iterator->>'next_index')::int; v_len:=jsonb_array_length(plan);
 IF v_next<v_len THEN
  FOR v_i IN 0..least(32,v_len-v_next)-1 LOOP
   item:=plan->(v_next+v_i); k:=item->>'key'; v_kind:=item->>'kind';
   IF v_kind='service' THEN
    v_realm:=v29_cordis.service_realm(f.scope_id,k);
    IF k IS NULL OR length(k) NOT BETWEEN 1 AND 128 OR v_realm IS NULL THEN
     RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason','realm_unavailable'); END IF;
    IF (v_realm||'/'||k)=ANY(seen) OR EXISTS(SELECT 1 FROM v29_cordis.contributions c WHERE c.kind='service'
     AND c.realm=v_realm AND c.key=k AND c.released_at IS NULL) THEN
     RETURN v29_cordis.branch_raise(ep,'p2','provide_conflict','address_conflict',k,retire); END IF;
    seen:=array_append(seen,v_realm||'/'||k);
    IF NOT coalesce(v29_cordis.contracts_valid(inst.contracts),false)
     OR item->'descriptor' IS NULL OR inst.contracts->(item->'descriptor'->>'capability')->>'contract_version'
     IS DISTINCT FROM item->>'contract_version' THEN
     RETURN v29_cordis.branch_raise(ep,'p2','registration_stale','contract_drift',k,retire); END IF;
   ELSIF NOT v29_cordis.contracts_valid(inst.contracts)
    OR NOT v29_cordis.listener_desc_valid(item->'descriptor',inst.contracts,item->>'contract_version') THEN
    RETURN v29_cordis.branch_raise(ep,'p2','registration_stale','contract_drift',k,retire); END IF;
  END LOOP;
  RETURN jsonb_build_object('kind','p2');
 END IF;
 IF v29_cordis.activation_total(f.fiber_id) IS NOT NULL THEN
  FOR v_i IN 0..v_len-1 LOOP
   item:=plan->v_i; k:=item->>'key'; v_kind:=item->>'kind';
   IF NOT EXISTS(SELECT 1 FROM v29_cordis.contributions c WHERE c.fiber_id=f.fiber_id AND c.episode_id=ep.episode_id
    AND c.seq=v_i AND c.kind=v_kind AND c.withdrawn_at IS NULL AND c.released_at IS NULL
    AND c.key IS NOT DISTINCT FROM CASE WHEN v_kind='service' THEN k END
    AND c.realm IS NOT DISTINCT FROM CASE WHEN v_kind='service'
     THEN v29_cordis.service_realm(f.scope_id,k) END
    AND c.descriptor IS NOT DISTINCT FROM item->'descriptor'
    AND c.contract_version IS NOT DISTINCT FROM item->>'contract_version'
    AND c.prev_contribution_id IS NULL AND c.inverse='{"op":"delete_row"}'::jsonb) THEN
    IF k IS NULL OR length(k) NOT BETWEEN 1 AND 128 THEN
     RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason','totality'); END IF;
    RETURN v29_cordis.branch_raise(ep,'p4','registration_stale','totality_failed',k,retire); END IF;
  END LOOP;
  RETURN jsonb_build_object('kind','error','sqlstate','0A000','reason','totality'); END IF;
 RETURN jsonb_build_object('kind','p4');
END $$;
CREATE FUNCTION v29_cordis.interpret_reconcile(p_effect_id uuid,p_principal uuid,p_outcome jsonb,p_closure jsonb) RETURNS jsonb
LANGUAGE plpgsql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE payload jsonb:=p_outcome->'body'->'payload'; action text:=payload->>'action';
 f v29_cordis.fibers%ROWTYPE; ep v29_cordis.episodes%ROWTYPE; inst v29_cordis.installs%ROWTYPE;
 err jsonb; built jsonb; v_epoch bigint; v_episode uuid; v_next int; v_len int; v_batch int; v_i int;
 v_reg bigint; v_seq int; item jsonb; v_key text; v_realm text; v_desc jsonb; seen text[]:=ARRAY[]::text[];
  v_plan jsonb; v_kind text; v_plan_event jsonb;
  v_domain jsonb:='[]'::jsonb; v_ids jsonb:='[]'::jsonb; v_first int; v_last int; cid uuid;
BEGIN
 IF action NOT IN ('on','off','retry','advance','ensure') THEN RETURN v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','reconcile_action')); END IF;
 SELECT * INTO f FROM v29_cordis.fibers WHERE fiber_id=(payload->>'fiber_id')::uuid;
 IF NOT FOUND THEN RETURN v29_cordis.error_v1('not_found_or_denied',jsonb_build_object('reason','reconcile_fiber')); END IF;
 IF action='ensure' THEN
  built:=v29_cordis.reconcile_branch(f.fiber_id,'ensure',(payload->>'expected_control_seq')::bigint);
  IF built->>'kind'='error' THEN
   IF built->>'sqlstate'='0A000' THEN RAISE EXCEPTION '%',built->>'reason' USING ERRCODE='0A000'; END IF;
   RETURN v29_cordis.error_v1(built->>'code',built->'detail');
  END IF;
  RETURN v29_cordis.p0_delta(f.fiber_id,built);
 END IF;
 IF action IN ('on','off','retry') THEN
  built:=v29_cordis.reconcile_branch(f.fiber_id,action,(payload->>'expected_control_seq')::bigint);
  IF built->>'kind'='error' THEN
   IF built->>'sqlstate'='0A000' THEN RAISE EXCEPTION '%',built->>'reason' USING ERRCODE='0A000'; END IF;
   RETURN v29_cordis.error_v1(built->>'code',built->'detail');
  END IF;
  RETURN v29_cordis.p0_delta(f.fiber_id,built);
 END IF;
 IF action='advance' AND f.current_episode_id IS NOT NULL THEN
  SELECT * INTO ep FROM v29_cordis.episodes WHERE episode_id=f.current_episode_id AND fiber_id=f.fiber_id;
  IF FOUND AND ep.state='active' THEN
   built:=v29_cordis.reconcile_branch(f.fiber_id,action,(payload->>'expected_control_seq')::bigint);
   IF built->>'kind'='error' THEN
    IF built->>'sqlstate'='0A000' THEN RAISE EXCEPTION '%',built->>'reason' USING ERRCODE='0A000'; END IF;
    RETURN v29_cordis.error_v1(built->>'code',built->'detail');
   END IF;
   IF built->>'kind' IN ('active_noop','idle_noop') THEN RETURN v29_cordis.empty_success(); END IF;
   IF built->>'kind'='leave' THEN RETURN v29_cordis.closing_delta(f.fiber_id,built); END IF;
  END IF;
  IF ep.episode_id IS NOT NULL AND ep.closed_at IS NULL AND ep.state='closing' THEN
   -- P6 selects exactly one branch; deferred/blocked/unsupported are classified by the barrier.
   built:=v29_cordis.p6_plan(p_effect_id,f.fiber_id);
   IF built->>'kind'='blocked_unknown' THEN
    RETURN v29_cordis.error_v1('blocked_unknown',jsonb_build_object('reason',built->>'reason'));
   ELSIF built->>'kind'='unsupported' THEN
    RAISE EXCEPTION '%',built->>'reason' USING ERRCODE='0A000';
   ELSIF built->>'kind' IN ('inverse','pins_release','close') THEN
    RETURN v29_cordis.p6_delta(p_effect_id,f.fiber_id);
   ELSE
    RETURN v29_cordis.empty_success();
   END IF;
  END IF;
 END IF;
 built:=v29_cordis.reconcile_branch(f.fiber_id,action,(payload->>'expected_control_seq')::bigint);
 IF built->>'kind'='error' THEN
  IF built->>'sqlstate'='0A000' THEN RAISE EXCEPTION '%',built->>'reason' USING ERRCODE='0A000'; END IF;
  RETURN v29_cordis.error_v1(built->>'code',built->'detail');
 END IF;
 IF built->>'kind' IN ('divert','raise','leave') THEN RETURN v29_cordis.closing_delta(f.fiber_id,built); END IF;
 IF built->>'kind' IN ('active_noop','idle_noop') THEN RETURN v29_cordis.empty_success(); END IF;
 err:=v29_cordis.activation_admission(f.fiber_id);
 IF action='advance' AND err IS NOT NULL THEN RAISE EXCEPTION '%',err->>'reason' USING ERRCODE='0A000'; END IF;
 err:=v29_cordis.activation_bubble(err);
 IF err IS NOT NULL THEN RETURN err; END IF;
 IF action='on' THEN
  IF f.want_on THEN RETURN v29_cordis.empty_success(); END IF;
  IF EXISTS(SELECT 1 FROM v29_cordis.episodes WHERE fiber_id=f.fiber_id AND closed_at IS NULL) THEN
   RAISE EXCEPTION 'target_drift' USING ERRCODE='0A000'; END IF;
  IF f.control_seq=9223372036854775807 THEN
   RETURN v29_cordis.error_v1('budget_exceeded',jsonb_build_object('reason','control_seq')); END IF;
  IF EXISTS(SELECT 1 FROM v29_cordis.effects WHERE fiber_id=f.fiber_id AND kind='command_reconcile' AND status IN ('ready','claimed')) THEN
   RAISE EXCEPTION 'reconcile_slot' USING ERRCODE='0A000'; END IF;
  RETURN jsonb_build_object('domain',jsonb_build_array(jsonb_build_object('op','fiber_control','fiber_id',to_jsonb(f.fiber_id),
    'want_on',true,'control_seq',to_jsonb(f.control_seq+1))),
   'receipt',jsonb_build_object('status','succeeded'),
   'events',jsonb_build_array(jsonb_build_object('entity_type','fiber','entity_id',to_jsonb(f.fiber_id),
    'event_kind','fiber_target_requested','payload',jsonb_build_object('want_on',true,'control_seq',to_jsonb(f.control_seq+1)))),
   'successors',v29_cordis.reconcile_successor(f.fiber_id,f.control_seq+1));
 END IF;
 SELECT * INTO inst FROM v29_cordis.installs WHERE install_id=f.install_id;
 IF f.current_episode_id IS NULL THEN
  IF EXISTS(SELECT 1 FROM v29_cordis.episodes WHERE fiber_id=f.fiber_id AND closed_at IS NULL) THEN
   RAISE EXCEPTION 'phase_drift' USING ERRCODE='0A000'; END IF;
  IF NOT v29_cordis.manifest_shape_valid(inst.manifest,inst.contracts) THEN
   RAISE EXCEPTION 'manifest_drift' USING ERRCODE='0A000'; END IF;
  built:=v29_cordis.activation_bindings(f.fiber_id,f.scope_id,inst.manifest->'requires',inst.manifest->'check');
  err:=v29_cordis.activation_bubble(CASE WHEN built ? 'code' THEN built END);
  IF err IS NOT NULL THEN RETURN err; END IF;
  SELECT coalesce(max(epoch),0)::bigint+1 INTO v_epoch FROM v29_cordis.episodes WHERE fiber_id=f.fiber_id;
  IF v_epoch>2147483647 THEN RETURN v29_cordis.error_v1('budget_exceeded',jsonb_build_object('reason','episode_epoch')); END IF;
  v_episode:=gen_random_uuid();
  RETURN jsonb_build_object('domain',jsonb_build_array(jsonb_build_object('op','episode_begin','id',to_jsonb(v_episode),
    'fiber_id',to_jsonb(f.fiber_id),'epoch',to_jsonb(v_epoch),'committed_view',built->'view','pins',built->'pins',
    'iterator',jsonb_build_object('v',1,'next_index',0,'registered_through',-1,'control_seq',to_jsonb(f.control_seq)))),
   'receipt',jsonb_build_object('status','succeeded'),
   'events',jsonb_build_array(jsonb_build_object('entity_type','fiber','entity_id',to_jsonb(f.fiber_id),'event_kind','episode_begun',
    'payload',jsonb_build_object('episode_id',to_jsonb(v_episode),'epoch',to_jsonb(v_epoch),'control_seq',to_jsonb(f.control_seq),
     'require_keys',built->'keys','pin_ids',built->'pin_ids'))),
   'successors',v29_cordis.reconcile_successor(f.fiber_id,f.control_seq));
 END IF;
 SELECT * INTO ep FROM v29_cordis.episodes WHERE episode_id=f.current_episode_id AND fiber_id=f.fiber_id;
 IF NOT FOUND OR ep.closed_at IS NOT NULL OR ep.state<>'reloading' THEN RAISE EXCEPTION 'phase_drift' USING ERRCODE='0A000'; END IF;
 err:=v29_cordis.activation_bubble(v29_cordis.activation_consistent(f.fiber_id));
 IF err IS NOT NULL THEN RETURN err; END IF;
 v_plan:=v29_cordis.registration_plan(inst);
 IF v_plan IS NULL THEN RAISE EXCEPTION 'manifest_drift' USING ERRCODE='0A000'; END IF;
 v_next:=(ep.iterator->>'next_index')::int; v_len:=jsonb_array_length(v_plan);
 v_reg:=(ep.iterator->>'registered_through')::bigint;
 IF v_next<v_len THEN
  v_batch:=least(32,v_len-v_next);
  IF v_reg+v_batch>2147483647 THEN RETURN v29_cordis.error_v1('budget_exceeded',jsonb_build_object('reason','contribution_seq')); END IF;
  FOR v_i IN 0..v_batch-1 LOOP
   item:=v_plan->(v_next+v_i); v_kind:=item->>'kind'; v_desc:=item->'descriptor';
   v_key:=CASE WHEN v_kind='service' THEN item->>'key' END;
   v_realm:=CASE WHEN v_kind='service' THEN v29_cordis.service_realm(f.scope_id,v_key) END;
   IF v_kind='service' THEN
    IF v_realm IS NULL OR v_key IS NULL OR length(v_key) NOT BETWEEN 1 AND 128 THEN RAISE EXCEPTION 'realm_unavailable' USING ERRCODE='0A000'; END IF;
    IF (v_realm||'/'||v_key)=ANY(seen) OR EXISTS(SELECT 1 FROM v29_cordis.contributions c WHERE c.kind='service'
     AND c.realm=v_realm AND c.key=v_key AND c.released_at IS NULL) THEN
     RAISE EXCEPTION 'address_conflict' USING ERRCODE='0A000'; END IF;
    seen:=array_append(seen,v_realm||'/'||v_key);
   END IF;
    IF v_desc IS NULL OR NOT (CASE WHEN v_kind='service'
      THEN inst.contracts->(v_desc->>'capability')->>'contract_version' IS NOT DISTINCT FROM item->>'contract_version'
      ELSE v29_cordis.listener_desc_valid(v_desc,inst.contracts,item->>'contract_version') END)
     THEN RAISE EXCEPTION 'contract_drift' USING ERRCODE='0A000'; END IF;
   v_seq:=(v_reg+1+v_i)::int; cid:=gen_random_uuid();
   IF v_i=0 THEN v_first:=v_seq; END IF; v_last:=v_seq;
   v_ids:=v_ids||jsonb_build_array(to_jsonb(cid));
   v_domain:=v_domain||jsonb_build_array(jsonb_build_object('op','contribution_append','id',to_jsonb(cid),
    'fiber_id',to_jsonb(f.fiber_id),'episode_id',to_jsonb(ep.episode_id),'seq',to_jsonb(v_seq),'kind',v_kind,
    'realm',CASE WHEN v_kind='service' THEN to_jsonb(v_realm) ELSE 'null'::jsonb END,
    'key',CASE WHEN v_kind='service' THEN to_jsonb(v_key) ELSE 'null'::jsonb END,
    'descriptor',v_desc,'prev_contribution_id','null'::jsonb,
    'inverse',jsonb_build_object('op','delete_row'),'contract_version',to_jsonb(item->>'contract_version')));
  END LOOP;
  v_domain:=v_domain||jsonb_build_array(jsonb_build_object('op','episode_progress','episode_id',to_jsonb(ep.episode_id),
   'next_index',to_jsonb(v_next+v_batch),'registered_through',to_jsonb(v_reg+v_batch)));
  RETURN jsonb_build_object('domain',v_domain,'receipt',jsonb_build_object('status','succeeded'),
   'events',jsonb_build_array(jsonb_build_object('entity_type','fiber','entity_id',to_jsonb(f.fiber_id),
    'event_kind','contributions_appended','payload',jsonb_build_object('episode_id',to_jsonb(ep.episode_id),
     'contribution_ids',v_ids,'seq_from',to_jsonb(v_first),'seq_through',to_jsonb(v_last),'next_index',to_jsonb(v_next+v_batch)))),
   'successors',v29_cordis.reconcile_successor(f.fiber_id,f.control_seq));
 END IF;
 err:=v29_cordis.activation_bubble(v29_cordis.activation_total(f.fiber_id));
 IF err IS NOT NULL THEN RETURN err; END IF;
 v_plan_event:=v29_cordis.activation_event_plan(f.fiber_id,p_effect_id,session_user);
 IF v_plan_event ? 'error' THEN RETURN v29_cordis.error_v1('invalid_outcome',
  jsonb_build_object('reason',v_plan_event->>'error')); END IF;
 RETURN jsonb_build_object('domain',jsonb_build_array(jsonb_build_object('op','episode_activate',
   'episode_id',to_jsonb(ep.episode_id)))||(v_plan_event->'ops'),
  'receipt',jsonb_build_object('status','succeeded'),
  'events',jsonb_build_array(jsonb_build_object('entity_type','fiber','entity_id',to_jsonb(f.fiber_id),
   'event_kind','episode_activated','payload',jsonb_build_object('episode_id',to_jsonb(ep.episode_id),'epoch',to_jsonb(ep.epoch)))),
  'successors',v_plan_event->'successors');
END $$;
CREATE FUNCTION v29_cordis.reconcile_command_seed(p_payload jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE result jsonb:='[]'::jsonb; fid uuid; n int; k text; v_realm text; scope uuid;
 reqs jsonb; provs jsonb; v_have boolean:=false; r record; item jsonb; sub jsonb; v_branch jsonb;
BEGIN
 IF NOT v29_cordis.reconcile_payload_valid(p_payload) THEN RETURN '[]'::jsonb; END IF;
 fid:=(p_payload->>'fiber_id')::uuid;
 result:=result||jsonb_build_array(jsonb_build_object('t','fibers','id',fid::text));
 FOR item IN
  SELECT jsonb_build_object('t','episodes','id',e.episode_id) FROM v29_cordis.episodes e
   JOIN v29_cordis.fibers f ON f.current_episode_id=e.episode_id WHERE f.fiber_id=fid
  UNION ALL SELECT jsonb_build_object('t','contributions','id',c.contribution_id) FROM v29_cordis.contributions c
   JOIN v29_cordis.fibers f ON f.current_episode_id=c.episode_id
   WHERE f.fiber_id=fid AND c.fiber_id=fid AND c.released_at IS NULL
    AND p_payload->>'action' IN ('advance','ensure')
  UNION ALL SELECT jsonb_build_object('t','runs','id',rr.run_id) FROM v29_cordis.runs rr
   JOIN v29_cordis.fibers f ON f.fiber_id=rr.owner_fiber_id
   WHERE f.fiber_id=fid AND rr.owner_episode_id=f.current_episode_id
    AND p_payload->>'action' IN ('advance','ensure')
  UNION ALL SELECT jsonb_build_object('t','pins','id',pp.pin_id) FROM v29_cordis.pins pp
   JOIN v29_cordis.runs rr ON rr.run_id=pp.consumer_run_id
   JOIN v29_cordis.fibers f ON f.fiber_id=rr.owner_fiber_id
   WHERE f.fiber_id=fid AND rr.owner_episode_id=f.current_episode_id AND pp.released_at IS NULL
    AND p_payload->>'action' IN ('advance','ensure')
  UNION ALL SELECT jsonb_build_object('t','effects','id',x.effect_id) FROM v29_cordis.effects x
   WHERE x.fiber_id=fid AND x.kind='command_reconcile' AND x.status IN ('ready','claimed')
  UNION ALL SELECT jsonb_build_object('t','pins','id',p.pin_id) FROM v29_cordis.pins p
   JOIN v29_cordis.fibers f ON f.current_episode_id=p.consumer_episode_id
   WHERE f.fiber_id=fid AND p.consumer_fiber_id=fid AND p.released_at IS NULL
 LOOP
  result:=result||jsonb_build_array(item);
  IF jsonb_array_length(result)>512 THEN RETURN NULL; END IF;
 END LOOP;
 SELECT f.scope_id,i.manifest->'requires',i.manifest->'provides' INTO scope,reqs,provs
  FROM v29_cordis.fibers f JOIN v29_cordis.installs i ON i.install_id=f.install_id WHERE f.fiber_id=fid;
 v_have:=FOUND;
 IF v_have AND jsonb_typeof(reqs)='array' THEN
  FOR item IN SELECT value FROM jsonb_array_elements(reqs) LOOP
   k:=v29_cordis.require_key(item);
   IF k IS NULL THEN CONTINUE; END IF;
   FOR r IN SELECT * FROM v29_cordis.resolve(scope,ARRAY[k]) LOOP
    IF r.available THEN
     result:=result||jsonb_build_array(jsonb_build_object('t','contributions','id',r.contribution_id),
      jsonb_build_object('t','fibers','id',r.provider_fiber_id),jsonb_build_object('t','episodes','id',r.provider_episode_id));
     FOR sub IN SELECT jsonb_build_object('t','pins','id',p.pin_id) FROM v29_cordis.pins p
      WHERE p.consumer_fiber_id=r.provider_fiber_id AND p.consumer_episode_id=r.provider_episode_id AND p.released_at IS NULL
      UNION ALL SELECT jsonb_build_object('t','contributions','id',c.contribution_id) FROM v29_cordis.pins p
       JOIN v29_cordis.contributions c ON c.contribution_id=p.contribution_id
       WHERE p.consumer_fiber_id=r.provider_fiber_id AND p.consumer_episode_id=r.provider_episode_id AND p.released_at IS NULL
     LOOP
      result:=result||jsonb_build_array(sub);
      IF jsonb_array_length(result)>512 THEN RETURN NULL; END IF;
     END LOOP;
    END IF;
   END LOOP;
   IF jsonb_array_length(result)>512 THEN RETURN NULL; END IF;
  END LOOP;
 END IF;
 IF v_have AND jsonb_typeof(provs)='array' THEN
  FOR item IN SELECT value FROM jsonb_array_elements(provs) LOOP
   v_realm:=v29_cordis.service_realm(scope,item->>'key');
   IF v_realm IS NULL THEN CONTINUE; END IF;
   FOR r IN SELECT c.contribution_id FROM v29_cordis.contributions c WHERE c.kind='service' AND c.realm=v_realm
    AND c.key=item->>'key' AND c.released_at IS NULL LOOP
    result:=result||jsonb_build_array(jsonb_build_object('t','contributions','id',r.contribution_id));
    IF jsonb_array_length(result)>512 THEN RETURN NULL; END IF;
   END LOOP;
  END LOOP;
 END IF;
 IF p_payload->>'action'='advance' THEN
  v_branch:=v29_cordis.reconcile_branch(fid,'advance',(p_payload->>'expected_control_seq')::bigint);
  IF v_branch->>'kind'='p4' THEN result:=result||v29_cordis.activation_candidate_refs(fid); END IF;
 END IF;
 SELECT count(*) INTO n FROM (SELECT DISTINCT value FROM jsonb_array_elements(result)) s;
 IF n>512 THEN RETURN NULL; END IF;
 RETURN (SELECT coalesce(jsonb_agg(x ORDER BY x->>'t',x->>'id'),'[]'::jsonb)
  FROM (SELECT DISTINCT value x FROM jsonb_array_elements(result)) s);
EXCEPTION WHEN SQLSTATE 'P0401' THEN RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.validate_domain(p_effect_id uuid,p_principal uuid,p_outcome jsonb,p_delta jsonb,p_closure jsonb,p_address_conflict text DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE v_kind text; v_payload jsonb; v_action text; v_branch text; v_domain jsonb:=p_delta->'domain'; v_req_key text; v_dag jsonb; v_dag_ids uuid[];
 v_fiber uuid; f v29_cordis.fibers%ROWTYPE; ep v29_cordis.episodes%ROWTYPE; inst v29_cordis.installs%ROWTYPE; v_item jsonb; v_op text; v_allowed text[]; v_i int; v_n int; v_seq bigint; v_old_next int; v_old_reg int;
 v_requires jsonb; v_prov jsonb; v_scope jsonb; v_install jsonb; v_fiberc jsonb; v_begin jsonb; v_control jsonb; v_activate jsonb;
 v_plan jsonb; v_progress jsonb; v_retire jsonb; v_close_start jsonb; v_withdraw jsonb; v_ev jsonb; v_pin jsonb; v_bind jsonb; v_scope_id uuid; v_install_id uuid; v_fiber_id uuid; v_episode_id uuid; v_epoch int; v_count int;
 v_contrib_ids jsonb:='[]'; v_pin_ids jsonb:='[]'; v_require_keys jsonb:='[]'; v_first bigint; v_last bigint; v_ctl bigint; v_maxbig bigint;
 v_prov_epoch int; v_prov_fiber uuid; v_prov_ep uuid; v_prov_cv text; v_prov_digest text; v_expected jsonb;
 v_eff jsonb; v_realm text; v_err jsonb;
 v_resolved record;
BEGIN
 IF p_principal IS DISTINCT FROM v29_cordis.principal_id(session_user) THEN
  RETURN v29_cordis.error_v1('unauthorized');
 END IF;
 IF NOT v29_cordis.delta_write_closure_ok(p_delta,p_closure) THEN
  RETURN v29_cordis.error_v1('retry_with_closure',jsonb_build_object('reason','write_target'));
 END IF;
 FOR v_item IN SELECT value FROM jsonb_array_elements(p_delta->'successors') LOOP
  IF v_item->>'kind'='command_reconcile' THEN
   IF v_item->>'ordinal'<>'0'
    OR NOT coalesce(v29_cordis.exact_keys(v_item->'input',ARRAY['fiber_id','action','expected_control_seq']),false)
    OR v_item->'input'->>'action' IS DISTINCT FROM 'advance' OR NOT v29_cordis.json_uuid(v_item->'input'->'fiber_id')
    OR NOT v29_cordis.json_int(v_item->'input'->'expected_control_seq',0,9223372036854775807) THEN
    RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','successor_kind'));
   END IF;
  ELSIF v_item->>'kind'='run_start' THEN
   IF v_item->>'ordinal'<>'0'
    OR NOT coalesce(v29_cordis.exact_keys(v_item->'input',ARRAY['v','fiber_id','episode_id','contract']),false)
    OR v_item->'input'->'v'<>'1'::jsonb OR NOT v29_cordis.json_uuid(v_item->'input'->'fiber_id')
    OR NOT v29_cordis.json_uuid(v_item->'input'->'episode_id')
    OR NOT coalesce(v29_cordis.exact_keys(v_item->'input'->'contract',
      ARRAY['contract_version','handler_digest']),false)
    OR NOT v29_cordis.json_text(v_item->'input'->'contract'->'contract_version')
    OR NOT v29_cordis.json_hex64(v_item->'input'->'contract'->'handler_digest') THEN
    RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','successor_kind'));
   END IF;
  ELSIF v_item->>'kind'='dispatch' THEN
   NULL;
  ELSE
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','successor_kind'));
  END IF;
 END LOOP;
 v_kind:=p_outcome->'body'->>'kind'; v_payload:=p_outcome->'body'->'payload';
 IF v_kind='command_install' THEN
  v_branch:='install';
 ELSIF v_kind='command_dispose' THEN
  v_branch:='dispose';
  IF NOT coalesce(v29_cordis.exact_keys(v_payload,ARRAY['install_id']),false) OR NOT v29_cordis.json_uuid(v_payload->'install_id') THEN RETURN v29_cordis.error_v1('invalid_outcome'); END IF;
  SELECT * INTO inst FROM v29_cordis.installs WHERE install_id=(v_payload->>'install_id')::uuid;
  IF NOT FOUND THEN RETURN v29_cordis.error_v1('invalid_outcome'); END IF;
 ELSIF v_kind='command_reconcile' THEN
  IF NOT coalesce(v29_cordis.reconcile_payload_valid(v_payload),false) THEN RETURN v29_cordis.error_v1('invalid_outcome'); END IF;
  v_action:=v_payload->>'action';
  v_fiber:=(v_payload->>'fiber_id')::uuid;
  SELECT * INTO f FROM v29_cordis.fibers WHERE fiber_id=v_fiber;
  IF NOT FOUND THEN RETURN v29_cordis.error_v1('invalid_outcome'); END IF;
  SELECT value INTO v_close_start FROM jsonb_array_elements(v_domain) x WHERE x.value->>'op'='episode_close_start' LIMIT 1;
  SELECT value INTO v_withdraw FROM jsonb_array_elements(v_domain) x WHERE x.value->>'op'='contributions_withdraw' LIMIT 1;
  v_expected:=v29_cordis.reconcile_branch(v_fiber,v_action,(v_payload->>'expected_control_seq')::bigint);
  IF p_address_conflict IS NOT NULL THEN
   SELECT * INTO ep FROM v29_cordis.episodes WHERE episode_id=f.current_episode_id AND fiber_id=f.fiber_id;
   IF v_action<>'advance' OR v_expected->>'kind'<>'p2' OR NOT EXISTS(
    SELECT 1 FROM v29_cordis.installs i CROSS JOIN LATERAL jsonb_array_elements(i.manifest->'provides')
     WITH ORDINALITY q(value,ord) WHERE i.install_id=f.install_id AND q.value->>'key'=p_address_conflict
     AND q.ord BETWEEN (ep.iterator->>'next_index')::int+1 AND (ep.iterator->>'next_index')::int+32) THEN
    RAISE EXCEPTION 'invalid after-write conflict evidence' USING ERRCODE='23514';
   END IF;
   v_expected:=v29_cordis.branch_raise(ep,'p2','provide_conflict','address_conflict',p_address_conflict,
    f.retire_started_at IS NULL);
  END IF;
  IF v_expected->>'kind' IN ('error') THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','selector_rejected'));
  END IF;
  IF v_expected->>'kind' IN ('divert','raise','leave') THEN
   v_branch:='teardown';
  ELSIF v_expected->>'kind' IN ('active_noop','idle_noop') THEN
   v_branch:='noop';
  ELSIF v_expected->>'kind'='p0' THEN
   v_branch:='p0';
  ELSIF v_expected->>'kind'='p1' THEN
   v_branch:='p1';
  ELSIF v_expected->>'kind'='p2' THEN
   v_branch:='p2';
  ELSIF v_expected->>'kind'='p4' THEN
   v_branch:='p4';
  ELSIF v_expected->>'kind'='p6' THEN
   v_branch:='p6';
  END IF;
  IF v_branch IN ('teardown','noop','p6') THEN
   NULL;
  ELSIF v_branch='p1' THEN
   IF EXISTS(SELECT 1 FROM v29_cordis.episodes WHERE fiber_id=f.fiber_id AND closed_at IS NULL) THEN
    RAISE EXCEPTION 'continuation phase drift' USING ERRCODE='0A000';
   END IF;
  ELSIF v_branch IN ('p2','p4') THEN
   SELECT * INTO ep FROM v29_cordis.episodes WHERE episode_id=f.current_episode_id AND fiber_id=f.fiber_id;
   IF NOT FOUND OR ep.closed_at IS NOT NULL OR ep.state<>'reloading' THEN
    RAISE EXCEPTION 'continuation phase drift' USING ERRCODE='0A000';
   END IF;
   SELECT * INTO inst FROM v29_cordis.installs WHERE install_id=f.install_id;
   IF NOT FOUND OR jsonb_typeof(inst.manifest->'provides')<>'array' THEN
    RETURN v29_cordis.error_v1('invalid_outcome');
   END IF;
   v_old_next:=(ep.iterator->>'next_index')::int;
  END IF;
 ELSE
  RETURN v29_cordis.error_v1('invalid_outcome');
 END IF;
 IF v_branch<>'p4' AND EXISTS(SELECT 1 FROM jsonb_array_elements(p_delta->'successors') x
  WHERE x->>'kind'<>'command_reconcile') THEN
  RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','successor_kind'));
 END IF;
 IF v_branch IS NULL THEN
  RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','branch_missing'));
 END IF;
 v_allowed:=CASE v_branch
  WHEN 'install' THEN ARRAY['scope_create','install_create','fiber_create','contribution_append','episode_progress']
  WHEN 'p0' THEN ARRAY['fiber_control','fiber_retire']
  WHEN 'p1' THEN ARRAY['episode_begin']
  WHEN 'p2' THEN ARRAY['contribution_append','episode_progress']
  WHEN 'p4' THEN ARRAY['episode_activate','dispatch_open','listener_append','listener_settle','dispatch_settle']
  WHEN 'dispose' THEN ARRAY['install_dispose_request','fiber_dispose_request',
   'fiber_dispose_finish','install_dispose_finish']
  WHEN 'teardown' THEN ARRAY['fiber_retire','episode_close_start','contributions_withdraw']
  WHEN 'p6' THEN ARRAY['contribution_inverse','pins_release','episode_close']
  ELSE ARRAY[]::text[] END;
 FOR v_item IN SELECT value FROM jsonb_array_elements(v_domain) LOOP
  IF NOT (v_item->>'op'=ANY(v_allowed)) THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','branch_write_set'));
  END IF;
 END LOOP;
 SELECT value INTO v_scope FROM jsonb_array_elements(v_domain) x WHERE x.value->>'op'='scope_create' LIMIT 1;
 SELECT value INTO v_install FROM jsonb_array_elements(v_domain) x WHERE x.value->>'op'='install_create' LIMIT 1;
 SELECT value INTO v_fiberc FROM jsonb_array_elements(v_domain) x WHERE x.value->>'op'='fiber_create' LIMIT 1;
 SELECT value INTO v_begin FROM jsonb_array_elements(v_domain) x WHERE x.value->>'op'='episode_begin' LIMIT 1;
 SELECT value INTO v_control FROM jsonb_array_elements(v_domain) x WHERE x.value->>'op'='fiber_control' LIMIT 1;
 SELECT value INTO v_activate FROM jsonb_array_elements(v_domain) x WHERE x.value->>'op'='episode_activate' LIMIT 1;
 SELECT value INTO v_progress FROM jsonb_array_elements(v_domain) x WHERE x.value->>'op'='episode_progress' LIMIT 1;
 SELECT value INTO v_retire FROM jsonb_array_elements(v_domain) x WHERE x.value->>'op'='fiber_retire' LIMIT 1;
 SELECT value INTO v_close_start FROM jsonb_array_elements(v_domain) x WHERE x.value->>'op'='episode_close_start' LIMIT 1;
 SELECT value INTO v_withdraw FROM jsonb_array_elements(v_domain) x WHERE x.value->>'op'='contributions_withdraw' LIMIT 1;
 -- Event contract: a domain change has exactly one event. A successor-only dispose schedule
 -- has exactly one work_scheduled event. Other no-op/schedule/replay states have none.
 IF jsonb_array_length(v_domain)>0 AND jsonb_array_length(p_delta->'events')=0 THEN
  RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','event_cardinality'));
 END IF;
 IF jsonb_array_length(v_domain)=0 AND jsonb_array_length(p_delta->'events')>0 THEN
  IF v_branch<>'dispose' OR p_delta->'events'->0->>'event_kind' IS DISTINCT FROM 'install_dispose_progress'
   OR p_delta->'events'->0->'payload'->>'phase' IS DISTINCT FROM 'work_scheduled'
   OR jsonb_array_length(p_delta->'successors')<>1 THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','event_cardinality'));
  END IF;
 END IF;
 v_ev:=p_delta->'events'->0;
 IF v_branch='install' THEN
  RETURN v29_cordis.validate_install_domain(p_outcome,p_delta,p_closure);
 ELSIF v_branch='teardown' THEN
  IF p_delta IS DISTINCT FROM v29_cordis.closing_delta(f.fiber_id,v_expected) THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','teardown_diagnosis'));
  END IF;
  RETURN NULL;
 ELSIF v_branch='p0' THEN
  IF p_delta IS DISTINCT FROM v29_cordis.p0_delta(f.fiber_id,v_expected) THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','p0_diagnosis'));
  END IF;
  RETURN NULL;
 ELSIF v_branch='noop' THEN
  IF p_delta IS DISTINCT FROM v29_cordis.empty_success() THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','active_noop'));
  END IF;
  RETURN NULL;
 ELSIF v_branch='p1' THEN
  IF f.want_on IS NOT TRUE THEN RAISE EXCEPTION 'continuation target drift' USING ERRCODE='0A000'; END IF;
  IF v_begin IS NULL OR (v_begin->>'fiber_id')::uuid<>f.fiber_id THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','p1_context'));
  END IF;
  SELECT coalesce(max(epoch),0)::bigint+1 INTO v_maxbig FROM v29_cordis.episodes WHERE fiber_id=f.fiber_id;
  IF v_maxbig>2147483647 THEN RETURN v29_cordis.error_v1('budget_exceeded'); END IF;
  v_epoch:=(v_begin->>'epoch')::int;
  IF v_epoch<>v_maxbig THEN RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','p1_epoch')); END IF;
  IF v_begin->'iterator'->'next_index' IS DISTINCT FROM '0'::jsonb
   OR v_begin->'iterator'->'registered_through' IS DISTINCT FROM '-1'::jsonb
   OR (v_begin->'iterator'->>'control_seq')::bigint<>f.control_seq THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','p1_iterator'));
  END IF;
  SELECT * INTO inst FROM v29_cordis.installs WHERE install_id=f.install_id;
  IF NOT FOUND OR jsonb_typeof(inst.manifest->'requires')<>'array' THEN
   RETURN v29_cordis.error_v1('invalid_outcome');
  END IF;
  v_requires:=inst.manifest->'requires';
  IF jsonb_array_length(v_begin->'pins')<>jsonb_array_length(v_requires) THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','p1_pins'));
  END IF;
  FOR v_i IN 0..jsonb_array_length(v_requires)-1 LOOP
   v_pin:=v_begin->'pins'->v_i;
   v_req_key:=v29_cordis.require_key(v_requires->v_i);
   IF v_pin->>'key' IS DISTINCT FROM v_req_key
    OR v_req_key IS NULL OR NOT (v_begin->'committed_view' ? v_req_key) THEN
    RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','p1_pins'));
   END IF;
   v_bind:=v_begin->'committed_view'->(v_pin->>'key');
   -- Recompute the selected target independently; a real but unrelated ledger row is not a binding.
   SELECT * INTO v_resolved FROM v29_cordis.resolve(f.scope_id,ARRAY[v_req_key]);
   IF NOT FOUND OR NOT v_resolved.available
    OR (v_pin->>'contribution_id')::uuid IS DISTINCT FROM v_resolved.contribution_id
    OR NOT v29_cordis.check_policy_ok(coalesce(inst.manifest->'check'->v_req_key,'null'::jsonb),v_resolved.descriptor) THEN
    RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','p1_target'));
   END IF;
   SELECT e.epoch,c.fiber_id,c.episode_id,c.contract_version,c.descriptor
    INTO v_prov_epoch,v_prov_fiber,v_prov_ep,v_prov_cv,v_eff
    FROM v29_cordis.contributions c JOIN v29_cordis.episodes e ON e.episode_id=c.episode_id
    WHERE c.contribution_id=(v_pin->>'contribution_id')::uuid;
   IF NOT FOUND THEN
    RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','p1_binding'));
   END IF;
   v_realm:=v29_cordis.service_realm(f.scope_id,v_req_key);
   v_prov_digest:=v29_cordis.descriptor_effective(f.scope_id,coalesce(v_realm,'root'),
    v_req_key,v_eff,v_prov_cv)->>'descriptor_digest';
   IF (v_pin->>'provider_episode_id')::uuid<>v_prov_ep
    OR (v_pin->>'provider_epoch')::int<>v_prov_epoch
    OR (v_bind->>'contribution_id')::uuid<>((v_pin->>'contribution_id')::uuid)
    OR (v_bind->>'provider_fiber_id')::uuid<>v_prov_fiber
    OR (v_bind->>'provider_episode_id')::uuid<>v_prov_ep
    OR (v_bind->>'provider_epoch')::int<>v_prov_epoch
    OR v_resolved.descriptor_digest IS DISTINCT FROM v_bind->>'descriptor_digest'
    OR v_bind->>'descriptor_digest' IS DISTINCT FROM v_prov_digest
    OR v_bind->>'contract_version'<>v_prov_cv THEN
    RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','p1_binding'));
   END IF;
   v_pin_ids:=v_pin_ids||jsonb_build_array(v_pin->'id');
   v_require_keys:=v_require_keys||jsonb_build_array(to_jsonb(v_req_key));
  END LOOP;
  SELECT coalesce(array_agg((e.value->>'provider_fiber_id')::uuid),ARRAY[]::uuid[]) INTO v_dag_ids
   FROM jsonb_each(coalesce(v_begin->'committed_view','{}'::jsonb)) e;
  v_dag:=v29_cordis.activation_dag(f.fiber_id,v_dag_ids);
  IF v_dag IS NOT NULL THEN
   RETURN v29_cordis.error_v1(v_dag->>'code',jsonb_build_object('reason',v_dag->>'reason'));
  END IF;
  IF v_ev IS NULL OR v_ev->>'entity_type' IS DISTINCT FROM 'fiber' OR (v_ev->>'entity_id')::uuid IS DISTINCT FROM f.fiber_id
   OR v_ev->>'event_kind' IS DISTINCT FROM 'episode_begun'
   OR NOT coalesce(v29_cordis.exact_keys(v_ev->'payload',ARRAY['episode_id','epoch','control_seq','require_keys','pin_ids']),false)
   OR (v_ev->'payload'->>'episode_id')::uuid IS DISTINCT FROM (v_begin->>'id')::uuid
   OR (v_ev->'payload'->>'epoch')::int IS DISTINCT FROM v_epoch
   OR (v_ev->'payload'->>'control_seq')::bigint IS DISTINCT FROM f.control_seq
   OR v_ev->'payload'->'require_keys' IS DISTINCT FROM v_require_keys
   OR v_ev->'payload'->'pin_ids' IS DISTINCT FROM v_pin_ids THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','event_shape'));
  END IF;
  IF jsonb_array_length(p_delta->'successors')<>1
   OR (p_delta->'successors'->0->'input'->>'fiber_id')::uuid<>f.fiber_id
   OR (p_delta->'successors'->0->'input'->>'expected_control_seq')::bigint<>f.control_seq THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','p1_successor'));
  END IF;
 ELSIF v_branch='p2' THEN
  v_plan:=v29_cordis.registration_plan(inst);
  IF v_plan IS NULL THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','p2_provide'));
  END IF;
  v_old_next:=(ep.iterator->>'next_index')::int; v_old_reg:=(ep.iterator->>'registered_through')::int;
  v_count:=0;
  FOR v_item IN SELECT value FROM jsonb_array_elements(v_domain) WITH ORDINALITY x(value,ord)
   WHERE x.value->>'op'='contribution_append' ORDER BY ord LOOP
   v_count:=v_count+1;
   IF (v_item->>'fiber_id')::uuid<>f.fiber_id OR (v_item->>'episode_id')::uuid<>ep.episode_id
    OR v_item->>'kind' NOT IN ('service','listener') THEN
    RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','p2_context'));
   END IF;
   v_seq:=v_old_reg+v_count;
   IF (v_item->>'seq')::bigint<>v_seq OR v_seq>2147483647 THEN
    RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','p2_seq'));
   END IF;
   v_prov:=v_plan->(v_old_next+v_count-1);
   IF v_prov IS NULL OR v_prov->>'kind' IS DISTINCT FROM v_item->>'kind' THEN
    RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','p2_provide'));
   END IF;
   IF v_item->>'kind'='service' THEN
    IF v_item->>'key' IS DISTINCT FROM v_prov->>'key'
     OR v_item->'descriptor' IS DISTINCT FROM v_prov->'descriptor'
     OR v_item->>'contract_version' IS DISTINCT FROM v_prov->>'contract_version'
     OR v_item->>'realm' IS DISTINCT FROM v29_cordis.service_realm(f.scope_id,v_item->>'key') THEN
     RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','p2_provide'));
    END IF;
   ELSIF v_item->'realm'<>'null'::jsonb OR v_item->'key'<>'null'::jsonb
    OR v_item->'descriptor' IS DISTINCT FROM v_prov->'descriptor'
    OR v_item->>'contract_version' IS DISTINCT FROM v_prov->>'contract_version'
    OR NOT v29_cordis.listener_desc_valid(v_item->'descriptor',inst.contracts,v_item->>'contract_version') THEN
    RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','p2_provide'));
   END IF;
   v_contrib_ids:=v_contrib_ids||jsonb_build_array(v_item->'id');
   IF v_count=1 THEN v_first:=v_seq; END IF;
   v_last:=v_seq;
  END LOOP;
  IF v_count=0 OR v_old_next+v_count>jsonb_array_length(v_plan) THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','p2_batch'));
  END IF;
  IF v_progress IS NULL OR (v_progress->>'episode_id')::uuid<>ep.episode_id
   OR (v_progress->>'next_index')::int<>v_old_next+v_count
   OR (v_progress->>'registered_through')::int<>v_old_reg+v_count THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','p2_progress'));
  END IF;
  IF v_ev IS NULL OR v_ev->>'entity_type' IS DISTINCT FROM 'fiber' OR (v_ev->>'entity_id')::uuid IS DISTINCT FROM f.fiber_id
   OR v_ev->>'event_kind' IS DISTINCT FROM 'contributions_appended'
   OR NOT coalesce(v29_cordis.exact_keys(v_ev->'payload',ARRAY['episode_id','contribution_ids','seq_from','seq_through','next_index']),false)
   OR (v_ev->'payload'->>'episode_id')::uuid IS DISTINCT FROM ep.episode_id
   OR v_ev->'payload'->'contribution_ids' IS DISTINCT FROM v_contrib_ids
   OR (v_ev->'payload'->>'seq_from')::bigint IS DISTINCT FROM v_first
   OR (v_ev->'payload'->>'seq_through')::bigint IS DISTINCT FROM v_last
   OR (v_ev->'payload'->>'next_index')::int IS DISTINCT FROM v_old_next+v_count THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','event_shape'));
  END IF;
  IF jsonb_array_length(p_delta->'successors')<>1
   OR (p_delta->'successors'->0->'input'->>'fiber_id')::uuid<>f.fiber_id
   OR (p_delta->'successors'->0->'input'->>'expected_control_seq')::bigint<>f.control_seq THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','p2_successor'));
  END IF;
 ELSIF v_branch='p4' THEN
  IF v_activate IS NULL OR (v_activate->>'episode_id')::uuid<>ep.episode_id THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','p4_context'));
  END IF;
  v_plan:=v29_cordis.registration_plan(inst);
  IF v_plan IS NULL OR (ep.iterator->>'next_index')::int<jsonb_array_length(v_plan)
   OR v29_cordis.activation_total(f.fiber_id) IS NOT NULL THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','p4_totality'));
  END IF;
  IF v_ev IS NULL OR v_ev->>'entity_type' IS DISTINCT FROM 'fiber' OR (v_ev->>'entity_id')::uuid IS DISTINCT FROM f.fiber_id
   OR v_ev->>'event_kind' IS DISTINCT FROM 'episode_activated'
   OR NOT coalesce(v29_cordis.exact_keys(v_ev->'payload',ARRAY['episode_id','epoch']),false)
   OR (v_ev->'payload'->>'episode_id')::uuid IS DISTINCT FROM ep.episode_id
   OR (v_ev->'payload'->>'epoch')::int IS DISTINCT FROM ep.epoch THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','event_shape'));
  END IF;
  v_err:=v29_cordis.validate_activation_event(p_effect_id,f.fiber_id,p_delta,session_user);
  IF v_err IS NOT NULL THEN RETURN v_err; END IF;
 ELSIF v_branch='p6' THEN
  IF p_delta IS DISTINCT FROM v29_cordis.p6_delta(p_effect_id,f.fiber_id) THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','p6_diagnosis'));
  END IF;
  RETURN NULL;
 ELSIF v_branch='dispose' THEN
  v_plan:=v29_cordis.dispose_plan(inst.install_id);
  IF v_plan->>'kind' NOT IN ('request','fiber_request','fiber_control','schedule',
    'fiber_finish','child_install_finish','install_finish','wait_slot') THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','dispose_state'));
  END IF;
  IF p_delta IS DISTINCT FROM v29_cordis.dispose_delta(inst.install_id) THEN
   RETURN v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','dispose_diagnosis'));
  END IF;
 END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION v29_cordis.command_seed(p_kind text,p_payload jsonb) RETURNS jsonb
LANGUAGE plpgsql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE result jsonb:='[]'; item jsonb; iid uuid; fibs jsonb:='[]';
BEGIN
 IF p_kind='command_install' THEN
  RETURN v29_cordis.install_command_seed(p_payload);
 ELSIF p_kind='command_reconcile' THEN
  RETURN v29_cordis.reconcile_command_seed(p_payload);
 ELSIF p_kind='command_dispose' THEN
  RETURN v29_cordis.dispose_command_seed(p_payload);
 ELSE RETURN NULL;
 END IF;
 IF jsonb_array_length(result)>512 THEN RETURN NULL; END IF;
 RETURN (SELECT coalesce(jsonb_agg(x ORDER BY x->>'t',x->>'id'),'[]')
   FROM (SELECT DISTINCT value x FROM jsonb_array_elements(result)) s);
END $$;
CREATE FUNCTION v29_cordis.interpret_command(p_effect_id uuid,p_principal uuid,p_outcome jsonb,p_closure jsonb) RETURNS jsonb
LANGUAGE plpgsql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE kind text; payload jsonb; delta jsonb; barrier jsonb;
BEGIN
 kind:=p_outcome->'body'->>'kind'; payload:=p_outcome->'body'->'payload';
 IF kind='command_reconcile' THEN
  IF NOT coalesce(v29_cordis.reconcile_payload_valid(payload),false) THEN
   RETURN v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','reconcile_payload'));
  END IF;
  delta:=v29_cordis.interpret_reconcile(p_effect_id,p_principal,p_outcome,p_closure);
 ELSIF kind='command_install' THEN
  delta:=v29_cordis.interpret_install(p_effect_id,p_principal,p_outcome,p_closure);
 ELSIF kind='command_dispose' THEN
  IF NOT coalesce(v29_cordis.exact_keys(payload,ARRAY['install_id']) AND v29_cordis.json_uuid(payload->'install_id'),false) THEN
   RETURN v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','dispose_payload'));
  END IF;
  delta:=v29_cordis.interpret_dispose(p_effect_id,p_principal,p_outcome,p_closure);
 ELSE
  RETURN v29_cordis.error_v1('invalid_args',jsonb_build_object('reason','command_body'));
 END IF;
 IF delta IS NULL OR jsonb_typeof(delta)<>'object' OR delta ? 'error' THEN RETURN delta; END IF;
 barrier:=v29_cordis.command_barrier(p_effect_id,p_outcome,p_closure);
 RETURN v29_cordis.command_control(kind,barrier,delta);
END $$;
CREATE FUNCTION v29_cordis.validate_and_apply_delta(p_effect_id uuid,p_principal uuid,p_outcome jsonb,p_delta jsonb,p_closure jsonb,p_address_conflict text DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE err jsonb; response jsonb; body jsonb:=p_outcome->'body'; item jsonb; v_pinrow jsonb;
 bytes bytea; sequence bigint; v_op text; v_actor text; v_cont boolean; v_emitted jsonb:='[]';
 v_sid uuid; v_ord int; v_fiber uuid; v_ep uuid; v_new_fiber uuid; v_new_ep uuid;
 v_constraint text; v_conflict_key text; v_branch jsonb; v_failure_ep v29_cordis.episodes%ROWTYPE;
 v_cid uuid; v_ok boolean; v_kind text; v_run v29_cordis.runs%ROWTYPE;
 v_ready jsonb; v_dispatch_actor text; v_child uuid; v_event boolean:=false; v_n int; v_dispatch uuid;
 v_manifest_digest text; v_contracts_digest text; v_logical_artifact_id text; v_outcome jsonb;
 v_global_seq bigint; v_allocator_rows int; v_allocator_table_rows int;
 v_descriptor_digest text; v_inverse_digest text; v_contract_digest text;
 v_provider_fiber uuid; v_provider_episode uuid; v_provider_epoch int;
 v_provider_descriptor jsonb; v_provider_contract text; v_terminal_status text;
 v_debt_id uuid; v_debt_kind text; v_eff_kind text; v_debt_actor text;
 v_debt_fiber uuid; v_debt_episode uuid; v_debt_run uuid; v_debt_cid uuid;
BEGIN
 SELECT EXISTS(SELECT 1 FROM v29_cordis.effects WHERE effect_id=p_effect_id) INTO v_cont;
 IF v_cont THEN
  SELECT request_actor,kind INTO v_actor,v_kind FROM v29_cordis.effects WHERE effect_id=p_effect_id;
 ELSE
  v_actor:=session_user;
 END IF;
 err:=v29_cordis.validate_delta(p_delta,p_outcome->>'class',false,v_kind);
 IF err IS NOT NULL THEN RETURN err; END IF;
 IF v_kind IN ('run_start','model_call','tool_call') THEN
  err:=v29_cordis.validate_run_domain(p_effect_id,p_principal,p_outcome,p_delta);
  IF err IS NOT NULL THEN RETURN err; END IF;
 ELSIF v_kind='listener_call' THEN
  err:=v29_cordis.validate_event_domain(p_effect_id,p_principal,p_outcome,p_delta,p_closure);
  IF err IS NOT NULL THEN RETURN err; END IF;
 ELSIF p_outcome->>'class'='command' THEN
  err:=v29_cordis.validate_domain(p_effect_id,p_principal,p_outcome,p_delta,p_closure,p_address_conflict);
  IF err IS NOT NULL THEN RETURN err; END IF;
 END IF;
 IF NOT v_cont AND p_outcome->>'class'='command' THEN
  SELECT (x->>'fiber')::uuid,(x->>'episode')::uuid INTO v_new_fiber,v_new_ep
   FROM (SELECT v29_cordis.command_binding(body) x) q;
 END IF;
 v_event:=EXISTS(SELECT 1 FROM jsonb_array_elements(p_delta->'domain') x
  WHERE x.value->>'op' IN ('dispatch_open','listener_append','listener_settle','dispatch_settle'));
 FOR item IN SELECT value FROM jsonb_array_elements(p_delta->'successors') x
  ORDER BY (x.value->>'ordinal')::int LOOP
  v_sid:=v29_cordis.successor_effect_id(v_actor,p_effect_id,(item->>'ordinal')::int,item->>'kind');
  v_emitted:=v_emitted||jsonb_build_array(v_sid::text);
 END LOOP;
 FOR item IN SELECT value FROM jsonb_array_elements(p_delta->'domain') WITH ORDINALITY x(value,ord)
  WHERE x.value->>'op'='listener_append' ORDER BY ord LOOP
  v_dispatch_actor:=v_actor;
  IF v_kind='listener_call' THEN
   SELECT request_actor INTO v_dispatch_actor FROM v29_cordis.effects
    WHERE effect_id=(item->>'dispatch_id')::uuid; END IF;
  v_emitted:=v_emitted||jsonb_build_array(v29_cordis.successor_effect_id(v_dispatch_actor,
   (item->>'dispatch_id')::uuid,(item->>'ordinal')::int,'listener_call')::text);
 END LOOP;
 response:=jsonb_build_object('v',1,'disposition','committed','effect_id',p_effect_id,
  'emitted',v_emitted,'revision',0,'claim',NULL);
 IF p_delta->'events'->0->>'event_kind'='run_refused' THEN
  response:=response||jsonb_build_object('reason',p_delta->'events'->0->'payload'->>'reason');
 END IF;
 -- Domain rows follow FK order: scope, install, fiber, episode+pins+current, contributions, iterator,
 -- target control, activation, dispose tombstone. No effect/request row exists before this point.
 BEGIN
 FOREACH v_op IN ARRAY ARRAY['scope_create','install_create','fiber_create','episode_begin',
  'run_create','run_pin_bind','run_state','run_budget',
  'contribution_append','episode_progress','fiber_control','fiber_retire','episode_close_start',
  'contributions_withdraw','contribution_inverse','run_seal','pins_release','episode_close',
  'episode_activate','install_dispose_request','fiber_dispose_request','fiber_dispose_finish',
  'install_dispose_finish'] LOOP
  FOR item IN SELECT value FROM jsonb_array_elements(p_delta->'domain') WITH ORDINALITY x(value,ord)
   WHERE x.value->>'op'=v_op ORDER BY ord LOOP
   IF v_op='scope_create' THEN
    INSERT INTO v29_cordis.scopes(scope_id,parent_scope_id,realm_overrides,intercept)
     VALUES((item->>'id')::uuid,
      CASE WHEN item->'parent_id'='null'::jsonb THEN NULL ELSE (item->>'parent_id')::uuid END,
      item->'realm_overrides',coalesce(item->'intercept','{}'::jsonb));
   ELSIF v_op='install_create' THEN
    v_manifest_digest:=encode(sha256(convert_to(v29_cordis.canonical_json(item->'manifest'),'UTF8')),'hex');
    v_contracts_digest:=encode(sha256(convert_to(v29_cordis.canonical_json(item->'contracts'),'UTF8')),'hex');
    v_logical_artifact_id:=encode(sha256(convert_to('v29.artifact.v1','UTF8') || '\x00'::bytea ||
     convert_to(v29_cordis.canonical_json(jsonb_build_object(
      'artifact_kind',item->>'artifact_kind',
      'artifact_digest',item->>'artifact_digest',
      'manifest_digest',v_manifest_digest,
      'contracts_digest',v_contracts_digest)),'UTF8')),'hex');
    INSERT INTO v29_cordis.installs(install_id,scope_id,owner_fiber_id,owner_episode_id,identity,version,
      manifest,manifest_digest,contracts,contracts_digest,logical_artifact_id,artifact_kind,artifact_bytes_digest,state,
      policy_ref,overlay)
     VALUES((item->>'id')::uuid,(item->>'scope_id')::uuid,
      CASE WHEN item->'owner_fiber_id'='null'::jsonb THEN NULL ELSE (item->>'owner_fiber_id')::uuid END,
      CASE WHEN item->'owner_episode_id'='null'::jsonb THEN NULL ELSE (item->>'owner_episode_id')::uuid END,
      item->>'identity',item->>'version',item->'manifest',v_manifest_digest,
      item->'contracts',v_contracts_digest,v_logical_artifact_id,item->>'artifact_kind',
      item->>'artifact_digest','installed',
      CASE WHEN item->'policy_ref'='null'::jsonb THEN NULL ELSE item->>'policy_ref' END,
      item->'overlay');
   ELSIF v_op='fiber_create' THEN
    INSERT INTO v29_cordis.fibers(fiber_id,install_id,owner_fiber_id,owner_episode_id,scope_id,want_on,control_seq)
     VALUES((item->>'id')::uuid,(item->>'install_id')::uuid,
      CASE WHEN item->'owner_id'='null'::jsonb THEN NULL ELSE (item->>'owner_id')::uuid END,
      CASE WHEN item->'owner_episode_id'='null'::jsonb THEN NULL ELSE (item->>'owner_episode_id')::uuid END,
      (item->>'scope_id')::uuid,false,0);
   ELSIF v_op='episode_begin' THEN
    v_ep:=(item->>'id')::uuid; v_fiber:=(item->>'fiber_id')::uuid;
    INSERT INTO v29_cordis.episodes(episode_id,fiber_id,epoch,state,committed_view,iterator)
     VALUES(v_ep,v_fiber,(item->>'epoch')::int,'reloading',item->'committed_view',item->'iterator');
    FOR v_pinrow IN SELECT value FROM jsonb_array_elements(item->'pins') LOOP
     SELECT c.fiber_id,c.episode_id,e.epoch,c.descriptor,c.contract_version,c.contract_digest
      INTO v_provider_fiber,v_provider_episode,v_provider_epoch,v_provider_descriptor,
       v_provider_contract,v_contract_digest
      FROM v29_cordis.contributions c JOIN v29_cordis.episodes e
       ON e.episode_id=c.episode_id AND e.fiber_id=c.fiber_id
      WHERE c.contribution_id=(v_pinrow->>'contribution_id')::uuid AND c.released_at IS NULL;
     IF NOT FOUND OR v_provider_episode<>(v_pinrow->>'provider_episode_id')::uuid
      OR v_provider_epoch<>(v_pinrow->>'provider_epoch')::int
      OR v_contract_digest<>encode(sha256(convert_to(v29_cordis.canonical_json(to_jsonb(v_provider_contract)),'UTF8')),'hex') THEN
      RAISE EXCEPTION 'pin provider freeze source' USING ERRCODE='23514';
     END IF;
     INSERT INTO v29_cordis.pins(pin_id,consumer_fiber_id,consumer_episode_id,key,contribution_id,
       provider_fiber_id,provider_episode_id,provider_epoch,contract_digest,frozen_descriptor)
      VALUES((v_pinrow->>'id')::uuid,v_fiber,v_ep,v_pinrow->>'key',(v_pinrow->>'contribution_id')::uuid,
       v_provider_fiber,v_provider_episode,v_provider_epoch,v_contract_digest,v_provider_descriptor);
    END LOOP;
    UPDATE v29_cordis.fibers SET current_episode_id=v_ep WHERE fiber_id=v_fiber;
   ELSIF v_op='run_create' THEN
    INSERT INTO v29_cordis.runs(run_id,owner_fiber_id,owner_episode_id,scope_id,status,state,remaining_steps)
     VALUES((item->>'id')::uuid,(item->>'owner_fiber_id')::uuid,(item->>'owner_episode_id')::uuid,
      (item->>'scope_id')::uuid,'running',item->'state',(item->>'remaining_steps')::int);
   ELSIF v_op='run_pin_bind' THEN
    FOR v_pinrow IN SELECT value FROM jsonb_array_elements(item->'pins') LOOP
     SELECT c.fiber_id,c.episode_id,e.epoch,c.descriptor,c.contract_version,c.contract_digest
      INTO v_provider_fiber,v_provider_episode,v_provider_epoch,v_provider_descriptor,
       v_provider_contract,v_contract_digest
      FROM v29_cordis.contributions c JOIN v29_cordis.episodes e
       ON e.episode_id=c.episode_id AND e.fiber_id=c.fiber_id
      WHERE c.contribution_id=(v_pinrow->>'contribution_id')::uuid AND c.released_at IS NULL;
     IF NOT FOUND OR v_provider_episode<>(v_pinrow->>'provider_episode_id')::uuid
      OR v_provider_epoch<>(v_pinrow->>'provider_epoch')::int
      OR v_contract_digest<>encode(sha256(convert_to(v29_cordis.canonical_json(to_jsonb(v_provider_contract)),'UTF8')),'hex') THEN
      RAISE EXCEPTION 'run pin provider freeze source' USING ERRCODE='23514';
     END IF;
     INSERT INTO v29_cordis.pins(pin_id,consumer_run_id,key,contribution_id,
       provider_fiber_id,provider_episode_id,provider_epoch,contract_digest,frozen_descriptor)
      VALUES((v_pinrow->>'id')::uuid,(item->>'run_id')::uuid,v_pinrow->>'key',
       (v_pinrow->>'contribution_id')::uuid,v_provider_fiber,v_provider_episode,v_provider_epoch,
       v_contract_digest,v_provider_descriptor);
    END LOOP;
   ELSIF v_op='run_state' THEN
    UPDATE v29_cordis.runs SET state=item->'state' WHERE run_id=(item->>'run_id')::uuid;
   ELSIF v_op='run_budget' THEN
    UPDATE v29_cordis.runs SET remaining_steps=(item->>'remaining_steps')::int
     WHERE run_id=(item->>'run_id')::uuid
      AND remaining_steps=(item->>'remaining_steps')::int+1;
   ELSIF v_op='run_seal' THEN
    v_terminal_status:=CASE item->'result'->>'reason'
     WHEN 'final' THEN 'terminal_success'
     WHEN 'budget_exhausted' THEN 'terminal_failure'
     WHEN 'model_failed' THEN 'terminal_failure' ELSE NULL END;
    IF v_terminal_status IS NULL THEN RAISE EXCEPTION 'run seal terminal status' USING ERRCODE='23514'; END IF;
    UPDATE v29_cordis.runs SET status=v_terminal_status,ended_at=clock_timestamp(),result=item->'result'
     WHERE run_id=(item->>'run_id')::uuid AND ended_at IS NULL;
   ELSIF v_op='contribution_append' THEN
    v_conflict_key:=item->>'key';
    v_descriptor_digest:=encode(sha256(convert_to(v29_cordis.canonical_json(item->'descriptor'),'UTF8')),'hex');
    v_inverse_digest:=encode(sha256(convert_to(v29_cordis.canonical_json(item->'inverse'),'UTF8')),'hex');
    v_contract_digest:=encode(sha256(convert_to(v29_cordis.canonical_json(to_jsonb(item->>'contract_version')),'UTF8')),'hex');
    INSERT INTO v29_cordis.contributions(contribution_id,fiber_id,episode_id,seq,kind,realm,key,descriptor,
      descriptor_digest,inverse,inverse_digest,contract_version,contract_digest,state,prev_contribution_id)
     VALUES((item->>'id')::uuid,(item->>'fiber_id')::uuid,(item->>'episode_id')::uuid,
      (item->>'seq')::int,item->>'kind',
      CASE WHEN item->'realm'='null'::jsonb THEN NULL ELSE item->>'realm' END,
      CASE WHEN item->'key'='null'::jsonb THEN NULL ELSE item->>'key' END,
      item->'descriptor',v_descriptor_digest,item->'inverse',v_inverse_digest,
      item->>'contract_version',v_contract_digest,'active',
      CASE WHEN item->'prev_contribution_id'='null'::jsonb THEN NULL ELSE (item->>'prev_contribution_id')::uuid END);
   ELSIF v_op='episode_progress' THEN
    UPDATE v29_cordis.episodes SET iterator=iterator||jsonb_build_object(
      'next_index',(item->>'next_index')::int,'registered_through',(item->>'registered_through')::int)
     WHERE episode_id=(item->>'episode_id')::uuid;
   ELSIF v_op='fiber_control' THEN
    UPDATE v29_cordis.fibers SET want_on=(item->'want_on')::boolean,
     control_seq=(item->>'control_seq')::bigint WHERE fiber_id=(item->>'fiber_id')::uuid;
   ELSIF v_op='fiber_retire' THEN
    UPDATE v29_cordis.fibers SET retire_started_at=coalesce(retire_started_at,clock_timestamp())
     WHERE fiber_id=(item->>'fiber_id')::uuid;
   ELSIF v_op='episode_close_start' THEN
    UPDATE v29_cordis.episodes SET state='closing',outcome=item->>'outcome'
     WHERE episode_id=(item->>'episode_id')::uuid;
    IF item->'failure'<>'null'::jsonb THEN
     UPDATE v29_cordis.fibers SET failure=item->'failure' WHERE fiber_id=(item->>'fiber_id')::uuid;
    END IF;
   ELSIF v_op='contributions_withdraw' THEN
    UPDATE v29_cordis.contributions SET state='withdrawn',withdrawn_at=clock_timestamp()
     WHERE contribution_id IN (SELECT jsonb_array_elements_text(item->'contribution_ids')::uuid);
   ELSIF v_op='contribution_inverse' THEN
    FOR v_cid IN SELECT jsonb_array_elements_text(item->'contribution_ids')::uuid LOOP
     IF EXISTS(SELECT 1 FROM v29_cordis.contributions c WHERE c.contribution_id=v_cid AND c.kind='child'
      AND NOT (v29_cordis.json_uuid(c.descriptor->'child_fiber_id') AND EXISTS(
       SELECT 1 FROM v29_cordis.fibers cf WHERE cf.fiber_id=(c.descriptor->>'child_fiber_id')::uuid
        AND cf.disposed_at IS NOT NULL))) THEN
      RAISE EXCEPTION 'child is not tombstoned' USING ERRCODE='23514'; END IF;
     UPDATE v29_cordis.contributions SET state='released',withdrawn_at=coalesce(withdrawn_at,clock_timestamp()),
      released_at=clock_timestamp() WHERE contribution_id=v_cid;
     SELECT released_at IS NOT NULL AND withdrawn_at IS NOT NULL INTO v_ok
      FROM v29_cordis.contributions WHERE contribution_id=v_cid;
     IF v_ok IS DISTINCT FROM true THEN
      RAISE EXCEPTION 'inverse postcondition' USING ERRCODE='23514'; END IF;
     IF EXISTS(SELECT 1 FROM v29_cordis.pins WHERE contribution_id=v_cid AND released_at IS NULL) THEN
      RAISE EXCEPTION 'inverse leaves live pin' USING ERRCODE='23514'; END IF;
    END LOOP;
   ELSIF v_op='pins_release' THEN
    FOR v_cid IN SELECT jsonb_array_elements_text(item->'pin_ids')::uuid LOOP
     IF NOT EXISTS(SELECT 1 FROM v29_cordis.pins p WHERE p.pin_id=v_cid AND p.released_at IS NULL
      AND ((p.consumer_fiber_id=(item->>'fiber_id')::uuid
        AND p.consumer_episode_id=(item->>'episode_id')::uuid)
       OR (p.consumer_run_id IN (SELECT run_id FROM v29_cordis.runs
         WHERE owner_fiber_id=(item->>'fiber_id')::uuid
          AND owner_episode_id=(item->>'episode_id')::uuid AND ended_at IS NOT NULL)
        AND NOT EXISTS(SELECT 1 FROM v29_cordis.effects x WHERE x.effect_id IS DISTINCT FROM p_effect_id
         AND x.run_id=p.consumer_run_id
         AND (x.kind='host_io' OR x.status IN ('ready','claimed','unknown')))))) THEN
      RAISE EXCEPTION 'pin release target' USING ERRCODE='23514'; END IF;
     UPDATE v29_cordis.pins SET released_at=clock_timestamp() WHERE pin_id=v_cid;
     SELECT released_at IS NOT NULL INTO v_ok FROM v29_cordis.pins WHERE pin_id=v_cid;
     IF v_ok IS DISTINCT FROM true THEN
      RAISE EXCEPTION 'pin release postcondition' USING ERRCODE='23514'; END IF;
    END LOOP;
   ELSIF v_op='episode_close' THEN
    UPDATE v29_cordis.episodes SET state='closed',closed_at=clock_timestamp()
     WHERE episode_id=(item->>'episode_id')::uuid AND state='closing' AND closed_at IS NULL;
    UPDATE v29_cordis.fibers SET current_episode_id=NULL,retire_started_at=NULL
     WHERE fiber_id=(item->>'fiber_id')::uuid;
   ELSIF v_op='episode_activate' THEN
    UPDATE v29_cordis.episodes SET state='active' WHERE episode_id=(item->>'episode_id')::uuid;
   ELSIF v_op='install_dispose_request' THEN
    UPDATE v29_cordis.installs SET state='dispose_pending'
     WHERE install_id=(item->>'install_id')::uuid AND state='installed';
   ELSIF v_op='fiber_dispose_request' THEN
    UPDATE v29_cordis.fibers SET want_on=false,control_seq=(item->>'control_seq')::bigint,
     dispose_requested_at=coalesce(dispose_requested_at,clock_timestamp())
     WHERE fiber_id=(item->>'fiber_id')::uuid;
   ELSIF v_op='fiber_dispose_finish' THEN
    UPDATE v29_cordis.fibers SET dispose_requested_at=coalesce(dispose_requested_at,clock_timestamp()),
     disposed_at=clock_timestamp()
     WHERE fiber_id=(item->>'fiber_id')::uuid AND disposed_at IS NULL;
   ELSIF v_op='install_dispose_finish' THEN
    UPDATE v29_cordis.installs SET state='disposed' WHERE install_id=(item->>'install_id')::uuid;
   END IF;
  END LOOP;
 END LOOP;
 -- B5.3 G: unknown-debt projection inside the authoritative transaction.  One
 -- deterministic debt per fact; conflicts must bind identically, never ignored.
 IF p_outcome->>'class'='unknown' THEN
  SELECT e.kind,e.fiber_id,e.episode_id,e.run_id,e.request_actor
   INTO v_eff_kind,v_debt_fiber,v_debt_episode,v_debt_run,v_debt_actor
   FROM v29_cordis.effects e WHERE e.effect_id=p_effect_id;
  v_debt_kind:=CASE v_eff_kind WHEN 'listener_call' THEN 'dispatch'
   WHEN 'host_io' THEN 'execution' WHEN 'run_start' THEN 'execution'
   WHEN 'model_call' THEN 'execution' WHEN 'tool_call' THEN 'execution' ELSE NULL END;
  IF v_debt_kind IS NOT NULL THEN
   v_debt_id:=md5('v29.debt.unknown_effect.v1/'||p_effect_id::text)::uuid;
   INSERT INTO v29_cordis.debts(debt_id,kind,state,principal,fiber_id,episode_id,run_id,effect_id,reason_code)
    VALUES(v_debt_id,v_debt_kind,'open',v_debt_actor,v_debt_fiber,v_debt_episode,v_debt_run,p_effect_id,
     'unknown_effect_debt')
    ON CONFLICT (debt_id) DO NOTHING;
   IF NOT EXISTS(SELECT 1 FROM v29_cordis.debts d WHERE d.debt_id=v_debt_id AND d.kind=v_debt_kind
    AND d.state='open' AND d.effect_id=p_effect_id AND d.principal=v_debt_actor
    AND d.fiber_id IS NOT DISTINCT FROM v_debt_fiber AND d.episode_id IS NOT DISTINCT FROM v_debt_episode
    AND d.run_id IS NOT DISTINCT FROM v_debt_run AND d.reason_code='unknown_effect_debt') THEN
    RAISE EXCEPTION 'unknown effect debt binding conflict' USING ERRCODE='23514';
   END IF;
  END IF;
 END IF;
 FOR item IN SELECT value FROM jsonb_array_elements(p_delta->'domain') LOOP
  IF item->>'op'='episode_close_start' THEN
   FOR v_debt_cid IN SELECT c.contribution_id FROM v29_cordis.contributions c
    WHERE c.fiber_id=(item->>'fiber_id')::uuid AND c.episode_id=(item->>'episode_id')::uuid
     AND c.released_at IS NULL AND c.inverse->>'op'='unknown' LOOP
    v_debt_id:=md5('v29.debt.inverse_unknown.v1/'||v_debt_cid::text)::uuid;
    INSERT INTO v29_cordis.debts(debt_id,kind,state,principal,fiber_id,episode_id,reason_code)
     VALUES(v_debt_id,'inverse','open',session_user,(item->>'fiber_id')::uuid,
      (item->>'episode_id')::uuid,'inverse_unknown_debt')
     ON CONFLICT (debt_id) DO NOTHING;
    IF NOT EXISTS(SELECT 1 FROM v29_cordis.debts d WHERE d.debt_id=v_debt_id AND d.kind='inverse'
     AND d.state='open' AND d.fiber_id=(item->>'fiber_id')::uuid
     AND d.episode_id=(item->>'episode_id')::uuid AND d.effect_id IS NULL
     AND d.reason_code='inverse_unknown_debt') THEN
     RAISE EXCEPTION 'inverse unknown debt binding conflict' USING ERRCODE='23514';
    END IF;
   END LOOP;
  END IF;
 END LOOP;
 PERFORM v29_cordis.assert_delta_applied(p_delta);
 EXCEPTION WHEN unique_violation THEN
  GET STACKED DIAGNOSTICS v_constraint=CONSTRAINT_NAME;
  IF v_constraint IS DISTINCT FROM 'contributions_service_addr' OR v_op<>'contribution_append'
   OR item->>'kind'<>'service' OR p_address_conflict IS NOT NULL
   OR p_outcome->'body'->>'kind'<>'command_reconcile' THEN RAISE; END IF;
  -- This subtransaction contains domain DML only. Its failed batch and iterator
  -- have rolled back before the same advance validates and commits Raise.
  v_fiber:=(p_outcome->'body'->'payload'->>'fiber_id')::uuid;
  SELECT e.* INTO v_failure_ep FROM v29_cordis.episodes e JOIN v29_cordis.fibers f
   ON f.current_episode_id=e.episode_id WHERE f.fiber_id=v_fiber;
  v_branch:=v29_cordis.branch_raise(v_failure_ep,'p2','provide_conflict','address_conflict',v_conflict_key,
   (SELECT retire_started_at IS NULL FROM v29_cordis.fibers WHERE fiber_id=v_fiber));
  RETURN v29_cordis.validate_and_apply_delta(p_effect_id,p_principal,p_outcome,
   v29_cordis.closing_delta(v_fiber,v_branch),p_closure,v_conflict_key);
 END;
 IF p_outcome->>'class'='command' THEN
  IF v_cont THEN
   UPDATE v29_cordis.effects SET status='succeeded',outcome=p_outcome-'receipt_key',
    outcome_digest=encode(sha256(convert_to(v29_cordis.canonical_json(p_outcome-'receipt_key'),'UTF8')),'hex'),
    claim_owner=NULL,lease_until=NULL,settled_at=clock_timestamp() WHERE effect_id=p_effect_id;
  ELSE
   INSERT INTO v29_cordis.effects(effect_id,kind,status,fiber_id,episode_id,input,input_digest,request_actor,outcome,outcome_digest,settled_at)
    VALUES(p_effect_id,body->>'kind','succeeded',v_new_fiber,v_new_ep,body->'payload',
     encode(sha256(convert_to(v29_cordis.canonical_json(body->'payload'),'UTF8')),'hex'),session_user,
     p_outcome-'receipt_key',
     encode(sha256(convert_to(v29_cordis.canonical_json(p_outcome-'receipt_key'),'UTF8')),'hex'),clock_timestamp());
  END IF;
 ELSE
  UPDATE v29_cordis.effects SET status=p_delta->'receipt'->>'status',outcome=p_outcome-'receipt_key',
   outcome_digest=encode(sha256(convert_to(v29_cordis.canonical_json(p_outcome-'receipt_key'),'UTF8')),'hex'),
   claim_owner=NULL,lease_until=NULL,settled_at=clock_timestamp() WHERE effect_id=p_effect_id;
 END IF;
 FOR item IN SELECT value FROM jsonb_array_elements(p_delta->'events') LOOP
  SELECT coalesce(max(entity_seq),0)+1 INTO sequence FROM v29_cordis.events
   WHERE entity_type=item->>'entity_type' AND entity_id=(item->>'entity_id')::uuid;
  UPDATE v29_cordis.event_allocator SET next_global_seq=next_global_seq+1
   WHERE singleton=true RETURNING next_global_seq-1 INTO v_global_seq;
  GET DIAGNOSTICS v_allocator_rows=ROW_COUNT;
  SELECT count(*) INTO v_allocator_table_rows FROM v29_cordis.event_allocator;
  IF v_allocator_rows<>1 OR v_allocator_table_rows<>1 OR v_global_seq IS NULL THEN
   RAISE EXCEPTION 'event allocator state' USING ERRCODE='23514';
  END IF;
  INSERT INTO v29_cordis.events(event_id,global_seq,effect_id,entity_seq,entity_type,entity_id,event_kind,payload,payload_digest)
   VALUES(gen_random_uuid(),v_global_seq,p_effect_id,sequence,item->>'entity_type',(item->>'entity_id')::uuid,
    item->>'event_kind',item->'payload',
    encode(sha256(convert_to(v29_cordis.canonical_json(item->'payload'),'UTF8')),'hex'));
 END LOOP;
 FOR item IN SELECT value FROM jsonb_array_elements(p_delta->'successors') x
  ORDER BY (x.value->>'ordinal')::int LOOP
  v_ord:=(item->>'ordinal')::int;
  IF item->>'kind'='command_reconcile' THEN
   v_fiber:=(item->'input'->>'fiber_id')::uuid;
   SELECT current_episode_id INTO v_ep FROM v29_cordis.fibers WHERE fiber_id=v_fiber;
   INSERT INTO v29_cordis.effects(effect_id,parent_effect_id,ordinal,fiber_id,episode_id,kind,status,input,input_digest,request_actor)
    VALUES(v29_cordis.successor_effect_id(v_actor,p_effect_id,v_ord,'command_reconcile'),
     p_effect_id,v_ord,v_fiber,v_ep,'command_reconcile','ready',item->'input',encode(sha256(convert_to(v29_cordis.canonical_json(item->'input'),'UTF8')),'hex'),v_actor);
  ELSIF item->>'kind'='run_start' THEN
   v_fiber:=(item->'input'->>'fiber_id')::uuid; v_ep:=(item->'input'->>'episode_id')::uuid;
   INSERT INTO v29_cordis.effects(effect_id,parent_effect_id,ordinal,fiber_id,episode_id,kind,status,input,input_digest,request_actor)
    VALUES(v29_cordis.successor_effect_id(v_actor,p_effect_id,v_ord,'run_start'),
     p_effect_id,v_ord,v_fiber,v_ep,'run_start','ready',item->'input',encode(sha256(convert_to(v29_cordis.canonical_json(item->'input'),'UTF8')),'hex'),v_actor);
  ELSIF item->>'kind' IN ('model_call','tool_call') THEN
   SELECT * INTO v_run FROM v29_cordis.runs WHERE run_id=(item->'input'->>'run_id')::uuid;
   IF NOT FOUND THEN RAISE EXCEPTION 'run successor target' USING ERRCODE='23514'; END IF;
   INSERT INTO v29_cordis.effects(effect_id,parent_effect_id,ordinal,fiber_id,episode_id,run_id,kind,status,input,input_digest,request_actor)
    VALUES(v29_cordis.successor_effect_id(v_actor,p_effect_id,v_ord,item->>'kind'),
     p_effect_id,v_ord,v_run.owner_fiber_id,v_run.owner_episode_id,v_run.run_id,
     item->>'kind','ready',item->'input',encode(sha256(convert_to(v29_cordis.canonical_json(item->'input'),'UTF8')),'hex'),v_actor);
  ELSIF item->>'kind'='dispatch' THEN
   SELECT fiber_id,episode_id INTO v_fiber,v_ep FROM v29_cordis.effects WHERE effect_id=p_effect_id;
   v_dispatch:=(item->'input'->>'dispatch_id')::uuid;
   IF v_dispatch<>v29_cordis.successor_effect_id(v_actor,p_effect_id,v_ord,'dispatch') THEN
    RAISE EXCEPTION 'dispatch successor identity' USING ERRCODE='23514'; END IF;
   INSERT INTO v29_cordis.effects(effect_id,parent_effect_id,ordinal,fiber_id,episode_id,kind,status,input,input_digest,request_actor)
    VALUES(v_dispatch,p_effect_id,v_ord,v_fiber,v_ep,'dispatch','ready',item->'input',encode(sha256(convert_to(v29_cordis.canonical_json(item->'input'),'UTF8')),'hex'),v_actor);
  ELSE
   RAISE EXCEPTION 'unsupported lifecycle successor kind' USING ERRCODE='0A000';
  END IF;
 END LOOP;
 FOREACH v_op IN ARRAY ARRAY['dispatch_open','listener_append','listener_settle','dispatch_settle'] LOOP
  FOR item IN SELECT value FROM jsonb_array_elements(p_delta->'domain') WITH ORDINALITY x(value,ord)
   WHERE x.value->>'op'=v_op ORDER BY ord LOOP
   IF v_op='dispatch_open' THEN
    IF NOT EXISTS(SELECT 1 FROM v29_cordis.effects WHERE effect_id=(item->>'dispatch_id')::uuid
     AND kind='dispatch') THEN RAISE EXCEPTION 'dispatch open target' USING ERRCODE='23514'; END IF;
   ELSIF v_op='listener_append' THEN
    SELECT request_actor INTO v_dispatch_actor FROM v29_cordis.effects
     WHERE effect_id=(item->>'dispatch_id')::uuid AND kind='dispatch';
    IF NOT FOUND THEN RAISE EXCEPTION 'listener append parent' USING ERRCODE='23514'; END IF;
    v_child:=v29_cordis.successor_effect_id(v_dispatch_actor,(item->>'dispatch_id')::uuid,
     (item->>'ordinal')::int,'listener_call');
    INSERT INTO v29_cordis.effects(effect_id,parent_effect_id,ordinal,fiber_id,episode_id,kind,status,input,input_digest,request_actor)
     VALUES(v_child,(item->>'dispatch_id')::uuid,(item->>'ordinal')::int,
      (item->'input'->>'provider_fiber_id')::uuid,(item->'input'->>'provider_episode_id')::uuid,
      'listener_call','ready',item->'input',encode(sha256(convert_to(v29_cordis.canonical_json(item->'input'),'UTF8')),'hex'),v_dispatch_actor);
   ELSIF v_op='listener_settle' THEN
    UPDATE v29_cordis.effects SET status=CASE item->'outcome'->>'class'
      WHEN 'success' THEN 'succeeded' ELSE 'failed' END,outcome=item->'outcome',
      outcome_digest=encode(sha256(convert_to(v29_cordis.canonical_json(item->'outcome'),'UTF8')),'hex'),
      claim_owner=NULL,lease_until=NULL,settled_at=clock_timestamp()
     WHERE effect_id=(item->>'effect_id')::uuid AND kind='listener_call' AND status='ready'
      AND attempt=0 AND fence=0 AND claim_owner IS NULL AND lease_until IS NULL;
    IF NOT FOUND THEN RAISE EXCEPTION 'listener settle target' USING ERRCODE='23514'; END IF;
   ELSE
    v_outcome:=jsonb_build_object('v',1,
      'class','success','claim','null'::jsonb,'body',jsonb_build_object('kind','dispatch',
      'result',item->'result'));
    UPDATE v29_cordis.effects SET status='succeeded',outcome=v_outcome,
      outcome_digest=encode(sha256(convert_to(v29_cordis.canonical_json(v_outcome),'UTF8')),'hex'),
      claim_owner=NULL,lease_until=NULL,settled_at=clock_timestamp()
     WHERE effect_id=(item->>'dispatch_id')::uuid AND kind='dispatch' AND status='ready'
      AND attempt=0 AND fence=0;
    IF NOT FOUND THEN RAISE EXCEPTION 'dispatch settle target' USING ERRCODE='23514'; END IF;
   END IF;
  END LOOP;
 END LOOP;
 PERFORM v29_cordis.event_apply_postconditions(p_delta);
 IF v_event OR v_kind='listener_call' THEN
  SELECT count(*) INTO v_n FROM v29_cordis.effects
   WHERE effect_id IN (SELECT jsonb_array_elements_text(v_emitted)::uuid);
  IF v_n<>jsonb_array_length(v_emitted) THEN
   RAISE EXCEPTION 'emitted set mismatch' USING ERRCODE='23514'; END IF;
  SELECT coalesce(jsonb_agg(jsonb_build_object('effect_id',x.effect_id,'kind',x.kind) ORDER BY x.effect_id),'[]')
   INTO v_ready FROM v29_cordis.effects x
   WHERE x.effect_id IN (SELECT jsonb_array_elements_text(v_emitted)::uuid) AND x.kind='listener_call'
    AND x.status='ready' AND x.input->'descriptor'->'exec'->>'type'='host';
  response:=response||jsonb_build_object('ready_effects',v_ready);
 END IF;
 IF p_outcome->>'class'='command' THEN
  bytes:=convert_to(v29_cordis.canonical_json(body->'payload'),'UTF8');
  INSERT INTO v29_cordis.requests(principal,request_key,verb,request_canonical_bytes,request_digest,effect_id,response_envelope)
   VALUES(p_principal::text,body->>'request_key',body->>'kind',bytes,encode(sha256(bytes),'hex'),p_effect_id,response);
 END IF;
 RETURN response;
END $$;
CREATE FUNCTION v29_cordis.command_closure(p_kind text,p_payload jsonb) RETURNS jsonb
LANGUAGE plpgsql SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE seed jsonb;
BEGIN
 seed:=v29_cordis.command_seed(p_kind,p_payload);
 IF seed IS NULL THEN RETURN NULL; END IF;
 RETURN v29_cordis.discover_closure(seed);
END $$;

-- ==== declared DDL delta (v29 additive columns/constraints) ====
ALTER TABLE v29_cordis.installs
  ADD COLUMN policy_ref text,
  ADD COLUMN overlay jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE v29_cordis.installs
  ADD CONSTRAINT installs_overlay_object CHECK (jsonb_typeof(overlay) = 'object'),
  ADD CONSTRAINT installs_policy_ref_closed CHECK (policy_ref IS NULL OR policy_ref = 'chat_tool');
ALTER TABLE v29_cordis.contributions
  ADD COLUMN prev_contribution_id uuid;
ALTER TABLE v29_cordis.contributions
  ADD CONSTRAINT contributions_prev_contribution_fk
  FOREIGN KEY (prev_contribution_id) REFERENCES v29_cordis.contributions (contribution_id)
  ON UPDATE RESTRICT ON DELETE RESTRICT;
ALTER TABLE v29_cordis.installs OWNER TO v29_cordis_executor;
ALTER TABLE v29_cordis.contributions OWNER TO v29_cordis_executor;
GRANT EXECUTE ON FUNCTION v29_cordis.debt_resolve(bytea) TO v29_operator;
REVOKE INSERT ON TABLE v29_cordis.installs FROM v29_loader_admin;
REVOKE INSERT ON TABLE v29_cordis.compensation_policies FROM v29_loader_admin;

-- ==== declared trigger attachments ====
CREATE TRIGGER installs_immutable BEFORE UPDATE ON v29_cordis.installs FOR EACH ROW EXECUTE FUNCTION v29_cordis.guard_immutable();
CREATE TRIGGER fibers_immutable BEFORE UPDATE ON v29_cordis.fibers FOR EACH ROW EXECUTE FUNCTION v29_cordis.guard_immutable();
CREATE TRIGGER episodes_immutable BEFORE UPDATE ON v29_cordis.episodes FOR EACH ROW EXECUTE FUNCTION v29_cordis.guard_immutable();
CREATE TRIGGER contributions_immutable BEFORE UPDATE ON v29_cordis.contributions FOR EACH ROW EXECUTE FUNCTION v29_cordis.guard_immutable();
CREATE TRIGGER effects_immutable BEFORE UPDATE ON v29_cordis.effects FOR EACH ROW EXECUTE FUNCTION v29_cordis.guard_immutable();
CREATE TRIGGER runs_immutable BEFORE UPDATE ON v29_cordis.runs FOR EACH ROW EXECUTE FUNCTION v29_cordis.guard_immutable();
CREATE TRIGGER pins_immutable BEFORE UPDATE ON v29_cordis.pins FOR EACH ROW EXECUTE FUNCTION v29_cordis.guard_immutable();
CREATE TRIGGER scopes_immutable BEFORE UPDATE ON v29_cordis.scopes FOR EACH ROW EXECUTE FUNCTION v29_cordis.guard_immutable();
CREATE TRIGGER requests_immutable BEFORE UPDATE ON v29_cordis.requests FOR EACH ROW EXECUTE FUNCTION v29_cordis.guard_immutable();
CREATE CONSTRAINT TRIGGER fibers_failure AFTER INSERT OR UPDATE OF failure ON v29_cordis.fibers DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION v29_cordis.guard_failure();
CREATE CONSTRAINT TRIGGER scopes_acyclic AFTER INSERT OR UPDATE OF parent_scope_id ON v29_cordis.scopes DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION v29_cordis.guard_scope_tree();
CREATE CONSTRAINT TRIGGER fibers_current_open AFTER INSERT OR UPDATE OF current_episode_id ON v29_cordis.fibers DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION v29_cordis.guard_current_episode();
CREATE CONSTRAINT TRIGGER episodes_current_open AFTER UPDATE OF closed_at ON v29_cordis.episodes DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION v29_cordis.guard_current_episode();
CREATE CONSTRAINT TRIGGER pins_provider_epoch AFTER INSERT OR UPDATE ON v29_cordis.pins DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION v29_cordis.guard_pin_epoch();
CREATE CONSTRAINT TRIGGER contributions_pin_release AFTER UPDATE OF released_at ON v29_cordis.contributions DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION v29_cordis.guard_contribution_release();
CREATE CONSTRAINT TRIGGER fibers_graph AFTER INSERT OR UPDATE OR DELETE ON v29_cordis.fibers DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION v29_cordis.guard_fiber_graph();
CREATE CONSTRAINT TRIGGER pins_graph AFTER INSERT OR UPDATE OR DELETE ON v29_cordis.pins DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION v29_cordis.guard_fiber_graph();
CREATE CONSTRAINT TRIGGER runs_graph AFTER INSERT OR UPDATE OR DELETE ON v29_cordis.runs DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION v29_cordis.guard_fiber_graph();
CREATE TRIGGER events_no_update BEFORE UPDATE ON v29_cordis.events FOR EACH STATEMENT EXECUTE FUNCTION v29_cordis.reject_append_only_change();
CREATE TRIGGER events_no_delete BEFORE DELETE ON v29_cordis.events FOR EACH STATEMENT EXECUTE FUNCTION v29_cordis.reject_append_only_change();
CREATE TRIGGER events_no_truncate BEFORE TRUNCATE ON v29_cordis.events FOR EACH STATEMENT EXECUTE FUNCTION v29_cordis.reject_append_only_change();
CREATE TRIGGER requests_no_delete BEFORE DELETE ON v29_cordis.requests FOR EACH STATEMENT EXECUTE FUNCTION v29_cordis.reject_append_only_change();

-- ==== declared G1 stub replacements ====
CREATE OR REPLACE FUNCTION v29_cordis.debt_resolve(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = v29_cordis, v29_exec, pg_catalog
AS $$
DECLARE
  req jsonb; d v29_cordis.debts%ROWTYPE; r v29_cordis.debt_resolutions%ROWTYPE;
  res text; ref text; ev text; rid uuid; payload jsonb; digest text;
BEGIN
  IF request_canonical IS NULL OR octet_length(request_canonical) = 0
     OR octet_length(request_canonical) > 1048576 THEN
    RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args'));
  END IF;
  BEGIN
    req := convert_from(request_canonical, 'UTF8')::jsonb;
  EXCEPTION WHEN others THEN
    RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args'));
  END;
  IF jsonb_typeof(req) <> 'object'
     OR convert_to(v29_cordis.canonical_json(req), 'UTF8') <> request_canonical THEN
    RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args'));
  END IF;
  IF NOT coalesce(v29_cordis.exact_keys(req, ARRAY['schema','v','principal','request_key','method','payload']), false)
     OR req->>'schema' IS DISTINCT FROM 'v29-cordis-command-request/v1'
     OR req->'v' <> '1'::jsonb
     OR req->>'method' IS DISTINCT FROM 'debt_resolve'
     OR jsonb_typeof(req->'principal') <> 'string'
     OR jsonb_typeof(req->'request_key') <> 'string'
     OR jsonb_typeof(req->'payload') <> 'object' THEN
    RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args'));
  END IF;
  IF NOT coalesce(v29_cordis.exact_keys(req->'payload',
       ARRAY['debt_id','resolution_kind','resolution_ref','evidence_ref']), false)
     OR NOT v29_cordis.json_uuid(req->'payload'->'debt_id')
     OR jsonb_typeof(req->'payload'->'resolution_kind') <> 'string'
     OR (req->'payload'->>'resolution_kind') NOT IN ('resolved','accepted_unknown')
     OR jsonb_typeof(req->'payload'->'resolution_ref') <> 'string'
     OR length(req->'payload'->>'resolution_ref') NOT BETWEEN 1 AND 128
     OR jsonb_typeof(req->'payload'->'evidence_ref') <> 'string'
     OR length(req->'payload'->>'evidence_ref') NOT BETWEEN 1 AND 128 THEN
    RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args'));
  END IF;
  -- Authorization is the operator authority group, never the declared principal.
  IF NOT pg_has_role(session_user, 'v29_operator'::name, 'USAGE') THEN
    RETURN v29_cordis.respond(v29_cordis.error_v1('unauthorized'));
  END IF;
  res := req->'payload'->>'resolution_kind';
  ref := req->'payload'->>'resolution_ref';
  ev  := req->'payload'->>'evidence_ref';
  SELECT * INTO d FROM v29_cordis.debts
    WHERE debt_id = (req->'payload'->>'debt_id')::uuid FOR UPDATE;
  IF NOT FOUND THEN
    RETURN v29_cordis.respond(v29_cordis.error_v1('not_found_or_denied'));
  END IF;
  SELECT * INTO r FROM v29_cordis.debt_resolutions
    WHERE debt_id = d.debt_id AND resolution_ref = ref;
  IF FOUND THEN
    RETURN v29_cordis.respond(jsonb_build_object('schema','v29-cordis-response/v1','v',1,
      'ok',true,'disposition','replay',
      'result',jsonb_build_object('debt_id', d.debt_id, 'state', r.resolution_kind,
                                  'resolution_id', r.resolution_id),
      'error',null));
  END IF;
  IF d.state = 'resolved' THEN
    RETURN v29_cordis.respond(v29_cordis.error_v1('already_terminal'));
  END IF;
  rid := gen_random_uuid();
  payload := jsonb_build_object('resolution_kind', res, 'resolution_ref', ref, 'evidence_ref', ev);
  digest := encode(sha256(convert_to(v29_cordis.canonical_json(payload), 'UTF8')), 'hex');
  INSERT INTO v29_cordis.debt_resolutions
    (resolution_id, debt_id, principal, resolution_kind, resolution_ref, evidence_ref, payload, payload_digest)
  VALUES (rid, d.debt_id, v29_cordis.principal_id(session_user)::text, res, ref, ev, payload, digest);
  UPDATE v29_cordis.debts
     SET state = res, resolution_ref = ref, resolved_at = clock_timestamp(), updated_at = clock_timestamp()
   WHERE debt_id = d.debt_id;
  RETURN v29_cordis.respond(jsonb_build_object('schema','v29-cordis-response/v1','v',1,
    'ok',true,'disposition','committed',
    'result',jsonb_build_object('debt_id', d.debt_id, 'state', res, 'resolution_id', rid),
    'error',null));
END $$;

-- generated ports: ownership and PUBLIC revocation
ALTER FUNCTION v29_cordis.activation_admission(uuid,boolean) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.activation_admission(uuid,boolean) FROM PUBLIC;
ALTER FUNCTION v29_cordis.activation_bindings(uuid,uuid,jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.activation_bindings(uuid,uuid,jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.activation_bubble(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.activation_bubble(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.activation_candidate_refs(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.activation_candidate_refs(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.activation_candidates(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.activation_candidates(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.activation_consistent(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.activation_consistent(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.activation_dag(uuid,uuid[]) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.activation_dag(uuid,uuid[]) FROM PUBLIC;
ALTER FUNCTION v29_cordis.activation_event_plan(uuid,uuid,text) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.activation_event_plan(uuid,uuid,text) FROM PUBLIC;
ALTER FUNCTION v29_cordis.activation_fail(text) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.activation_fail(text) FROM PUBLIC;
ALTER FUNCTION v29_cordis.activation_scope_chain(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.activation_scope_chain(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.activation_successors(uuid,uuid,text) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.activation_successors(uuid,uuid,text) FROM PUBLIC;
ALTER FUNCTION v29_cordis.activation_total(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.activation_total(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.advance(uuid,bytea) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.advance(uuid,bytea) FROM PUBLIC;
ALTER FUNCTION v29_cordis.assert_delta_applied(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.assert_delta_applied(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.barrier_ready(uuid,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.barrier_ready(uuid,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.branch_divert(v29_cordis.episodes,text,boolean) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.branch_divert(v29_cordis.episodes,text,boolean) FROM PUBLIC;
ALTER FUNCTION v29_cordis.branch_error(text,text,text) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.branch_error(text,text,text) FROM PUBLIC;
ALTER FUNCTION v29_cordis.branch_raise(v29_cordis.episodes,text,text,text,text,boolean) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.branch_raise(v29_cordis.episodes,text,text,text,text,boolean) FROM PUBLIC;
ALTER FUNCTION v29_cordis.canonical_json(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.canonical_json(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.canonical_text(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.canonical_text(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.chat_tool_schema() OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.chat_tool_schema() FROM PUBLIC;
ALTER FUNCTION v29_cordis.check_policy_ok(jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.check_policy_ok(jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.check_policy_valid(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.check_policy_valid(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.claim_contract(v29_cordis.effects) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.claim_contract(v29_cordis.effects) FROM PUBLIC;
ALTER FUNCTION v29_cordis.claim_execution(v29_cordis.effects) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.claim_execution(v29_cordis.effects) FROM PUBLIC;
ALTER FUNCTION v29_cordis.closing_delta(uuid,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.closing_delta(uuid,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.command_barrier(uuid,jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.command_barrier(uuid,jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.command_binding(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.command_binding(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.command_closure(text,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.command_closure(text,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.command_control(text,jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.command_control(text,jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.command_seed(text,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.command_seed(text,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.continuation_state(uuid,uuid,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.continuation_state(uuid,uuid,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.contracts_valid(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.contracts_valid(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.debt_resolve(bytea) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.debt_resolve(bytea) FROM PUBLIC;
ALTER FUNCTION v29_cordis.delta_write_closure_ok(jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.delta_write_closure_ok(jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.descriptor_depth(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.descriptor_depth(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.descriptor_effective(uuid,text,text,jsonb,text) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.descriptor_effective(uuid,text,text,jsonb,text) FROM PUBLIC;
ALTER FUNCTION v29_cordis.descriptor_merge(jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.descriptor_merge(jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.descriptor_patch_ok(jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.descriptor_patch_ok(jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.discover_closure(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.discover_closure(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.dispatch_fold(jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.dispatch_fold(jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.dispatch_progress(uuid,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.dispatch_progress(uuid,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.dispose_ancestor_sealed(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.dispose_ancestor_sealed(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.dispose_block_kind(text) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.dispose_block_kind(text) FROM PUBLIC;
ALTER FUNCTION v29_cordis.dispose_block_reason(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.dispose_block_reason(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.dispose_command_seed(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.dispose_command_seed(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.dispose_delta(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.dispose_delta(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.dispose_fiber_next(uuid,uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.dispose_fiber_next(uuid,uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.dispose_plan(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.dispose_plan(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.dispose_preflight(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.dispose_preflight(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.dispose_subtree(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.dispose_subtree(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.effect_id_for(uuid,text,text) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.effect_id_for(uuid,text,text) FROM PUBLIC;
ALTER FUNCTION v29_cordis.empty_success() OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.empty_success() FROM PUBLIC;
ALTER FUNCTION v29_cordis.ensure_branch(uuid,bigint) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.ensure_branch(uuid,bigint) FROM PUBLIC;
ALTER FUNCTION v29_cordis.ensure_emission_missing(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.ensure_emission_missing(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.error_v1(text,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.error_v1(text,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.event_apply_postconditions(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.event_apply_postconditions(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.event_delta(uuid,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.event_delta(uuid,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.event_payload_valid(text,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.event_payload_valid(text,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.event_policy() OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.event_policy() FROM PUBLIC;
ALTER FUNCTION v29_cordis.exact_keys(jsonb,text[]) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.exact_keys(jsonb,text[]) FROM PUBLIC;
ALTER FUNCTION v29_cordis.failure_v1(bigint,uuid,text,text,text,text) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.failure_v1(bigint,uuid,text,text,text,text) FROM PUBLIC;
ALTER FUNCTION v29_cordis.failure_v1_valid(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.failure_v1_valid(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.fiber_chain(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.fiber_chain(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.fiber_in_install_subtree(uuid,uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.fiber_in_install_subtree(uuid,uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.fiber_lineage_open(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.fiber_lineage_open(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.fiber_live_resolve_ok(uuid,uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.fiber_live_resolve_ok(uuid,uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.fiber_live_state(uuid,uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.fiber_live_state(uuid,uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.guard_contribution_release() OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.guard_contribution_release() FROM PUBLIC;
ALTER FUNCTION v29_cordis.guard_current_episode() OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.guard_current_episode() FROM PUBLIC;
ALTER FUNCTION v29_cordis.guard_failure() OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.guard_failure() FROM PUBLIC;
ALTER FUNCTION v29_cordis.guard_fiber_graph() OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.guard_fiber_graph() FROM PUBLIC;
ALTER FUNCTION v29_cordis.guard_immutable() OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.guard_immutable() FROM PUBLIC;
ALTER FUNCTION v29_cordis.guard_pin_epoch() OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.guard_pin_epoch() FROM PUBLIC;
ALTER FUNCTION v29_cordis.guard_scope_tree() OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.guard_scope_tree() FROM PUBLIC;
ALTER FUNCTION v29_cordis.install_admission(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.install_admission(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.install_command_seed(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.install_command_seed(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.install_delta(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.install_delta(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.install_overlay_valid(jsonb,jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.install_overlay_valid(jsonb,jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.install_payload_valid(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.install_payload_valid(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.install_preflight(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.install_preflight(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.install_references(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.install_references(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.intercept_for(uuid,text,text) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.intercept_for(uuid,text,text) FROM PUBLIC;
ALTER FUNCTION v29_cordis.interpret_command(uuid,uuid,jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.interpret_command(uuid,uuid,jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.interpret_dispose(uuid,uuid,jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.interpret_dispose(uuid,uuid,jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.interpret_install(uuid,uuid,jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.interpret_install(uuid,uuid,jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.interpret_reconcile(uuid,uuid,jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.interpret_reconcile(uuid,uuid,jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.interpret_settlement(uuid,uuid,jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.interpret_settlement(uuid,uuid,jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.json_array_valid(jsonb,text,int) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.json_array_valid(jsonb,text,int) FROM PUBLIC;
ALTER FUNCTION v29_cordis.json_bool(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.json_bool(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.json_hex64(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.json_hex64(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.json_int(jsonb,bigint,bigint) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.json_int(jsonb,bigint,bigint) FROM PUBLIC;
ALTER FUNCTION v29_cordis.json_key(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.json_key(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.json_text(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.json_text(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.json_text_map(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.json_text_map(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.json_uuid(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.json_uuid(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.json_uuid_set(jsonb,int) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.json_uuid_set(jsonb,int) FROM PUBLIC;
ALTER FUNCTION v29_cordis.lifecycle_step(uuid,jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.lifecycle_step(uuid,jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.lineage_fault(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.lineage_fault(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.listener_available(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.listener_available(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.listener_call_input(jsonb,jsonb,jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.listener_call_input(jsonb,jsonb,jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.listener_call_readable(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.listener_call_readable(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.listener_contract(jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.listener_contract(jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.listener_decl_valid(jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.listener_decl_valid(jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.listener_desc_shape(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.listener_desc_shape(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.listener_desc_valid(jsonb,jsonb,text) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.listener_desc_valid(jsonb,jsonb,text) FROM PUBLIC;
ALTER FUNCTION v29_cordis.listener_exec(jsonb,jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.listener_exec(jsonb,jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.listener_exec_valid(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.listener_exec_valid(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.listener_facts(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.listener_facts(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.listener_patch_ok(jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.listener_patch_ok(jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.live_node_fault(uuid,uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.live_node_fault(uuid,uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.lock_closure(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.lock_closure(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.manifest_shape_valid(jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.manifest_shape_valid(jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.model_receipt_valid(text,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.model_receipt_valid(text,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.overlay_apply(jsonb,jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.overlay_apply(jsonb,jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.owner_shape_valid(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.owner_shape_valid(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.p0_delta(uuid,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.p0_delta(uuid,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.p6_delta(uuid,uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.p6_delta(uuid,uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.p6_plan(uuid,uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.p6_plan(uuid,uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.pin_readable(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.pin_readable(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.principal_id(name) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.principal_id(name) FROM PUBLIC;
ALTER FUNCTION v29_cordis.provider_closure_ok(uuid,uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.provider_closure_ok(uuid,uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.reconcile_branch(uuid,text,bigint) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.reconcile_branch(uuid,text,bigint) FROM PUBLIC;
ALTER FUNCTION v29_cordis.reconcile_command_seed(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.reconcile_command_seed(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.reconcile_payload_valid(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.reconcile_payload_valid(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.reconcile_preflight(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.reconcile_preflight(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.reconcile_slot_open(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.reconcile_slot_open(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.reconcile_successor(uuid,bigint) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.reconcile_successor(uuid,bigint) FROM PUBLIC;
ALTER FUNCTION v29_cordis.reduce_chat_tool(jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.reduce_chat_tool(jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.registration_plan(v29_cordis.installs) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.registration_plan(v29_cordis.installs) FROM PUBLIC;
ALTER FUNCTION v29_cordis.reject_append_only_change() OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.reject_append_only_change() FROM PUBLIC;
ALTER FUNCTION v29_cordis.require_key(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.require_key(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.resolve(uuid,text[]) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.resolve(uuid,text[]) FROM PUBLIC;
ALTER FUNCTION v29_cordis.respond(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.respond(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.role_allowed(name,text,text,text) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.role_allowed(name,text,text,text) FROM PUBLIC;
ALTER FUNCTION v29_cordis.role_family() OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.role_family() FROM PUBLIC;
ALTER FUNCTION v29_cordis.run_binding_desc(uuid,uuid,text) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.run_binding_desc(uuid,uuid,text) FROM PUBLIC;
ALTER FUNCTION v29_cordis.run_bindings(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.run_bindings(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.run_bindings_valid(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.run_bindings_valid(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.run_delta(uuid,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.run_delta(uuid,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.run_digests(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.run_digests(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.run_digests_of(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.run_digests_of(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.run_id_for(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.run_id_for(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.run_pin_id_for(uuid,text) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.run_pin_id_for(uuid,text) FROM PUBLIC;
ALTER FUNCTION v29_cordis.run_pin_release_delta(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.run_pin_release_delta(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.run_policy() OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.run_policy() FROM PUBLIC;
ALTER FUNCTION v29_cordis.run_progress(uuid,uuid,text,int,int,text,boolean,text) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.run_progress(uuid,uuid,text,int,int,text,boolean,text) FROM PUBLIC;
ALTER FUNCTION v29_cordis.run_refused(uuid,text) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.run_refused(uuid,text) FROM PUBLIC;
ALTER FUNCTION v29_cordis.run_seal_result(jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.run_seal_result(jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.run_settle_facts(v29_cordis.effects,v29_cordis.runs,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.run_settle_facts(v29_cordis.effects,v29_cordis.runs,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.run_start_successor(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.run_start_successor(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.run_state_valid(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.run_state_valid(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.run_successor_binding(uuid,text,text) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.run_successor_binding(uuid,text,text) FROM PUBLIC;
ALTER FUNCTION v29_cordis.run_successors(v29_cordis.effects,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.run_successors(v29_cordis.effects,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.scope_intercept_valid(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.scope_intercept_valid(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.scope_lineage_open(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.scope_lineage_open(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.scope_live_fault(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.scope_live_fault(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.scope_shape_valid(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.scope_shape_valid(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.service_realm(uuid,text) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.service_realm(uuid,text) FROM PUBLIC;
ALTER FUNCTION v29_cordis.settlement_seed(uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.settlement_seed(uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.successor_effect_id(text,uuid,int,text) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.successor_effect_id(text,uuid,int,text) FROM PUBLIC;
ALTER FUNCTION v29_cordis.successor_request_key(uuid,int) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.successor_request_key(uuid,int) FROM PUBLIC;
ALTER FUNCTION v29_cordis.target_refs(text,uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.target_refs(text,uuid) FROM PUBLIC;
ALTER FUNCTION v29_cordis.tool_receipt_valid(text,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.tool_receipt_valid(text,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.unknown_body_valid(text,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.unknown_body_valid(text,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.unknown_delta() OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.unknown_delta() FROM PUBLIC;
ALTER FUNCTION v29_cordis.valid_body(jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.valid_body(jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.validate_activation_event(uuid,uuid,jsonb,text) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.validate_activation_event(uuid,uuid,jsonb,text) FROM PUBLIC;
ALTER FUNCTION v29_cordis.validate_and_apply_delta(uuid,uuid,jsonb,jsonb,jsonb,text) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.validate_and_apply_delta(uuid,uuid,jsonb,jsonb,jsonb,text) FROM PUBLIC;
ALTER FUNCTION v29_cordis.validate_delta(jsonb,text,boolean,text) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.validate_delta(jsonb,text,boolean,text) FROM PUBLIC;
ALTER FUNCTION v29_cordis.validate_domain(uuid,uuid,jsonb,jsonb,jsonb,text) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.validate_domain(uuid,uuid,jsonb,jsonb,jsonb,text) FROM PUBLIC;
ALTER FUNCTION v29_cordis.validate_event_domain(uuid,uuid,jsonb,jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.validate_event_domain(uuid,uuid,jsonb,jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.validate_install_domain(jsonb,jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.validate_install_domain(jsonb,jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.validate_run_domain(uuid,uuid,jsonb,jsonb) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.validate_run_domain(uuid,uuid,jsonb,jsonb) FROM PUBLIC;
ALTER FUNCTION v29_cordis.withdraw_ids(uuid,uuid) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.withdraw_ids(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.advance(uuid,bytea) TO v29_loader_admin;
GRANT EXECUTE ON FUNCTION v29_cordis.advance(uuid,bytea) TO v29_runtime;
-- v29-migration-step-end: 0007_cordis_kernel
