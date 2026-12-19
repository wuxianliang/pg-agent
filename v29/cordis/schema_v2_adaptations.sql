-- V29 G2 slice B4.2 semantic adaptations.
--
-- Composition input only: this file is not a registered migration, not a
-- standalone loader, and not a second writer.  tools/compose_schema_v2.py
-- suppresses exactly one same-signature original definition before emitting
-- each replacement below in the final step-7 inventory.
--
-- Fixed replacement set: role_family, advance, install_payload_valid,
-- install_preflight, install_delta, validate_delta, validate_install_domain,
-- target_refs, lock_closure, delta_write_closure_ok, validate_and_apply_delta,
-- assert_delta_applied.
--
-- ACL contract: ownership and PUBLIC revocation are derived by the composer
-- for every final function.  The single B4 grant,
-- GRANT EXECUTE ON FUNCTION v29_cordis.advance(uuid,bytea) TO v29_loader_admin,
-- is intentionally not duplicated as executable SQL here because the composer
-- appends it once when this adaptation source is present.
--
-- Authorization baseline measured by B4.1: all five fixed NOLOGIN group roles
-- have rolinherit=true.  role_family therefore requires that exact fixed
-- configuration while retaining the NOLOGIN, unprivileged and memberless-role
-- checks.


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


-- ============================================================================
-- K-3 pin-forgery boundary.  The branch planner must distinguish a frozen pin
-- that remains internally authoritative but is no longer live-resolvable
-- (legitimate recovery) from a mismatch among pin ownership, provider episode
-- identity/epoch, contract digest/version, or frozen descriptor (forgery).
-- Forgery is rejected zero-write before divert planning; resolution mismatch
-- after this authentication remains ordinary drift and can still recover.
-- ============================================================================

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

-- ============================================================================
-- B5.1 deviation closure: restore the three v24 persistence columns that v29
-- did not carry.  They are immutability / storage surfaces only — no state
-- machine reads them — so the ported v24 code keeps working unchanged.
-- ============================================================================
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

-- ============================================================================
-- B6.A operator authority surface: replace the G1 fail-closed stub
-- v29_cordis.debt_resolve(bytea) with a real implementation.
--
-- The frozen G0 contract (docs/designs/v29-g0/sql/security_definer_api.sql)
-- fixes the signature, SECURITY DEFINER, search_path, owner and the
-- `GRANT EXECUTE ... TO v29_operator`. Only the body is v29-specific: v24 had no
-- operator commands, so this entrypoint has no v24 counterpart to port.
--
-- Idempotency: a repeat of the same (debt_id, resolution_ref) returns the
-- existing resolution instead of appending a second history row.
-- ============================================================================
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

ALTER FUNCTION v29_cordis.debt_resolve(bytea) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.debt_resolve(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.debt_resolve(bytea) TO v29_operator;



-- ==== ported trigger attachments (v24/cordis/sql/30_triggers.sql) ====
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

-- ==== G2 write-boundary closure (D-G2-16, Oracle-ruled) ====
-- The frozen G1 baseline granted v29_loader_admin table-level INSERT on these two
-- relations, which bypassed v29_cordis.advance.  G2 revokes exactly that privilege;
-- the SECURITY DEFINER owner keeps whatever the writer needs internally.
REVOKE INSERT ON TABLE v29_cordis.installs FROM v29_loader_admin;
REVOKE INSERT ON TABLE v29_cordis.compensation_policies FROM v29_loader_admin;
