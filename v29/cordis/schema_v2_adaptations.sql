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
    OR NOT v29_cordis.json_text(item->'outcome') OR item->>'outcome' NOT IN ('divert','error','retire')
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
      manifest,manifest_digest,contracts,contracts_digest,logical_artifact_id,artifact_kind,artifact_bytes_digest,state)
     VALUES((item->>'id')::uuid,(item->>'scope_id')::uuid,
      CASE WHEN item->'owner_fiber_id'='null'::jsonb THEN NULL ELSE (item->>'owner_fiber_id')::uuid END,
      CASE WHEN item->'owner_episode_id'='null'::jsonb THEN NULL ELSE (item->>'owner_episode_id')::uuid END,
      item->>'identity',item->>'version',item->'manifest',v_manifest_digest,
      item->'contracts',v_contracts_digest,v_logical_artifact_id,item->>'artifact_kind',
      item->>'artifact_digest','installed');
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
     INSERT INTO v29_cordis.pins(pin_id,consumer_fiber_id,consumer_episode_id,key,contribution_id,provider_epoch)
      VALUES((v_pinrow->>'id')::uuid,v_fiber,v_ep,v_pinrow->>'key',(v_pinrow->>'contribution_id')::uuid,
       (v_pinrow->>'provider_epoch')::int);
    END LOOP;
    UPDATE v29_cordis.fibers SET current_episode_id=v_ep WHERE fiber_id=v_fiber;
   ELSIF v_op='run_create' THEN
    INSERT INTO v29_cordis.runs(run_id,owner_fiber_id,owner_episode_id,scope_id,state,remaining_steps)
     VALUES((item->>'id')::uuid,(item->>'owner_fiber_id')::uuid,(item->>'owner_episode_id')::uuid,
      (item->>'scope_id')::uuid,item->'state',(item->>'remaining_steps')::int);
   ELSIF v_op='run_pin_bind' THEN
    INSERT INTO v29_cordis.pins(pin_id,consumer_run_id,key,contribution_id,provider_epoch)
     SELECT (p->>'id')::uuid,(item->>'run_id')::uuid,p->>'key',(p->>'contribution_id')::uuid,
      (p->>'provider_epoch')::int FROM jsonb_array_elements(item->'pins') p;
   ELSIF v_op='run_state' THEN
    UPDATE v29_cordis.runs SET state=item->'state' WHERE run_id=(item->>'run_id')::uuid;
   ELSIF v_op='run_budget' THEN
    UPDATE v29_cordis.runs SET remaining_steps=(item->>'remaining_steps')::int
     WHERE run_id=(item->>'run_id')::uuid
      AND remaining_steps=(item->>'remaining_steps')::int+1;
   ELSIF v_op='run_seal' THEN
    UPDATE v29_cordis.runs SET ended_at=clock_timestamp(),result=item->'result'
     WHERE run_id=(item->>'run_id')::uuid AND ended_at IS NULL;
   ELSIF v_op='contribution_append' THEN
    v_conflict_key:=item->>'key';
    INSERT INTO v29_cordis.contributions(contribution_id,fiber_id,episode_id,seq,kind,realm,key,descriptor,
      prev_contribution_id,inverse,contract_version)
     VALUES((item->>'id')::uuid,(item->>'fiber_id')::uuid,(item->>'episode_id')::uuid,
      (item->>'seq')::int,item->>'kind',
      CASE WHEN item->'realm'='null'::jsonb THEN NULL ELSE item->>'realm' END,
      CASE WHEN item->'key'='null'::jsonb THEN NULL ELSE item->>'key' END,
      item->'descriptor',
      CASE WHEN item->'prev_contribution_id'='null'::jsonb THEN NULL ELSE (item->>'prev_contribution_id')::uuid END,
      item->'inverse',item->>'contract_version');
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
    UPDATE v29_cordis.contributions SET withdrawn_at=clock_timestamp()
     WHERE contribution_id IN (SELECT jsonb_array_elements_text(item->'contribution_ids')::uuid);
   ELSIF v_op='contribution_inverse' THEN
    FOR v_cid IN SELECT jsonb_array_elements_text(item->'contribution_ids')::uuid LOOP
     IF EXISTS(SELECT 1 FROM v29_cordis.contributions c WHERE c.contribution_id=v_cid AND c.kind='child'
      AND NOT (v29_cordis.json_uuid(c.descriptor->'child_fiber_id') AND EXISTS(
       SELECT 1 FROM v29_cordis.fibers cf WHERE cf.fiber_id=(c.descriptor->>'child_fiber_id')::uuid
        AND cf.disposed_at IS NOT NULL))) THEN
      RAISE EXCEPTION 'child is not tombstoned' USING ERRCODE='23514'; END IF;
     UPDATE v29_cordis.contributions SET withdrawn_at=coalesce(withdrawn_at,clock_timestamp()),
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
    UPDATE v29_cordis.episodes SET closed_at=clock_timestamp()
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
    AND i.build_id IS NULL AND i.approval_id IS NULL AND i.attestation_id IS NULL INTO ok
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
    withdrawn_at IS NOT NULL AND released_at IS NULL AND fiber_id=(item->>'fiber_id')::uuid
    AND episode_id=(item->>'episode_id')::uuid),true) INTO ok FROM v29_cordis.contributions
    WHERE contribution_id IN (SELECT jsonb_array_elements_text(item->'contribution_ids')::uuid);
  WHEN 'contribution_append' THEN
   SELECT descriptor=item->'descriptor' AND inverse=item->'inverse' AND seq=(item->>'seq')::int
    AND fiber_id=(item->>'fiber_id')::uuid AND episode_id=(item->>'episode_id')::uuid
    AND withdrawn_at IS NULL AND released_at IS NULL AND kind=item->>'kind'
    AND realm IS NOT DISTINCT FROM item->>'realm' AND key IS NOT DISTINCT FROM item->>'key'
    AND contract_version=item->>'contract_version'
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
    c.released_at IS NOT NULL AND c.withdrawn_at IS NOT NULL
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
   SELECT state=item->'state' AND remaining_steps=(item->>'remaining_steps')::int
    AND owner_fiber_id=(item->>'owner_fiber_id')::uuid
    AND owner_episode_id=(item->>'owner_episode_id')::uuid
    AND scope_id=(item->>'scope_id')::uuid AND ended_at IS NULL
    INTO ok FROM v29_cordis.runs WHERE run_id=(item->>'id')::uuid;
  WHEN 'run_pin_bind' THEN
   SELECT count(*)=jsonb_array_length(item->'pins') AND coalesce(bool_and(
    p.released_at IS NULL AND p.consumer_run_id=(item->>'run_id')::uuid
    AND p.key=x->>'key' AND p.contribution_id=(x->>'contribution_id')::uuid
    AND p.provider_epoch=(x->>'provider_epoch')::int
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
    AND NOT EXISTS(SELECT 1 FROM v29_cordis.effects x WHERE x.run_id=r.run_id
     AND x.effect_id IS DISTINCT FROM (item->>'effect_id')::uuid
     AND (x.kind='host_io' OR x.status IN ('ready','claimed','unknown')))
    INTO ok FROM v29_cordis.runs r WHERE r.run_id=(item->>'run_id')::uuid;
  WHEN 'episode_close' THEN
   SELECT e.closed_at IS NOT NULL AND e.state='closing'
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
