-- v29-migration-step: 0012_cordis_settlement_projection_v2
-- GC-08 additive Cordis settlement projection.  This file is the only editable
-- source for migration 0012; schema_v1/schema_v2 remain frozen.

-- Versioned advance writer.  Version 1 is byte-for-byte delegated to the frozen
-- v29_cordis.advance implementation.  Version 2 admits exactly one new narrow
-- settlement class: not_sent for a claimed model_call/tool_call effect.  The
-- writer is deliberately smaller than advance: it creates no successors, no
-- intents, no events, and no unknown debt; it only transitions the exact claimed
-- effect to the pre-existing terminal not_sent state and records the exact
-- request in the single requests receipt authority.
CREATE FUNCTION v29_cordis.advance_v2(p_effect_id uuid, p_request bytea) RETURNS bytea
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE p_outcome jsonb; cls text; body jsonb; token jsonb; kind text; v_principal uuid;
 req v29_cordis.requests%ROWTYPE; eff v29_cordis.effects%ROWTYPE; response jsonb;
BEGIN
 IF p_effect_id IS NULL OR p_request IS NULL OR octet_length(p_request)=0 OR octet_length(p_request)>1048576 THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args')); END IF;
 BEGIN p_outcome:=convert_from(p_request,'UTF8')::jsonb;
 EXCEPTION WHEN others THEN RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args')); END;
 IF jsonb_typeof(p_outcome)<>'object'
  OR convert_to(v29_cordis.canonical_json(p_outcome),'UTF8')<>p_request THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args')); END IF;

 -- v1 is not reimplemented here.  Delegation preserves every frozen validation,
 -- replay, authorization, closure, and writer behavior of the existing writer.
 IF p_outcome->'v'='1'::jsonb THEN
  RETURN v29_cordis.advance(p_effect_id,p_request);
 END IF;

 IF NOT p_outcome ?& ARRAY['v','class','claim','body']
  OR p_outcome-ARRAY['v','class','claim','body','receipt_key']<>'{}'::jsonb
  OR p_outcome->'v'<>'2'::jsonb OR jsonb_typeof(p_outcome->'class')<>'string'
  OR (p_outcome ? 'receipt_key' AND jsonb_typeof(p_outcome->'receipt_key')<>'string')
  OR NOT v29_cordis.valid_body(p_outcome->'body') THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args')); END IF;
 cls:=p_outcome->>'class'; body:=p_outcome->'body'; token:=p_outcome->'claim';
 IF cls<>'not_sent'
  OR NOT coalesce(v29_cordis.exact_keys(body,ARRAY['kind','request_key']),false)
  OR jsonb_typeof(body->'kind')<>'string' OR body->>'kind' NOT IN ('tool_call','model_call')
  OR jsonb_typeof(body->'request_key')<>'string' OR length(body->>'request_key') NOT BETWEEN 1 AND 512
  OR NOT coalesce(v29_cordis.exact_keys(token,ARRAY['attempt','fence','owner']),false)
  OR jsonb_typeof(token->'owner')<>'string' OR length(token->>'owner') NOT BETWEEN 1 AND 63
  OR jsonb_typeof(token->'attempt')<>'number' OR jsonb_typeof(token->'fence')<>'number'
  OR token->>'attempt'!~'^[0-9]+$' OR token->>'fence'!~'^[0-9]+$'
  OR length(token->>'attempt')>19 OR length(token->>'fence')>19 THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args')); END IF;
 IF (token->>'attempt')::numeric>9223372036854775807 OR (token->>'fence')::numeric>9223372036854775807 THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_args')); END IF;
 kind:=body->>'kind';
 v_principal:=v29_cordis.principal_id(session_user);
 -- The runtime settlement authority for v1 external outcomes is the same runtime
 -- role shape.  not_sent does not widen command, operator, loader, or readonly rights.
 IF NOT v29_cordis.role_allowed(session_user,'failure',kind,'failure') THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('unauthorized')); END IF;

 -- Serialize with the existing advance writer and with other projection writers.
 PERFORM pg_advisory_xact_lock(24,1);

 -- The requests table is the only receipt authority.  Projection receipts are
 -- effect-scoped for failover: requests_effect_unique already admits at most one
 -- receipt for this effect, and two runtime workers racing the same claimed
 -- effect must linearize as one commit plus one exact replay rather than one
 -- commit plus an unattributable error.  Exact verb/effect/canonical bytes replay
 -- byte-stably; any different binding or payload is a conflict.  The principal-
 -- scoped key lookup below still prevents key reuse for another payload/effect.
 SELECT * INTO req FROM v29_cordis.requests request_row
  WHERE request_row.effect_id=p_effect_id AND request_row.verb='settlement_not_sent' FOR UPDATE;
 IF FOUND THEN
  IF req.request_canonical_bytes=p_request
   AND req.request_digest=encode(sha256(p_request),'hex')
   AND jsonb_typeof(req.response_envelope)='object' THEN
   RETURN convert_to(v29_cordis.canonical_json(req.response_envelope||jsonb_build_object('disposition','replay')),'UTF8');
  END IF;
  RETURN v29_cordis.respond(v29_cordis.error_v1('request_conflict'));
 END IF;
 SELECT * INTO req FROM v29_cordis.requests request_row
  WHERE request_row.principal=v_principal::text AND request_row.request_key=body->>'request_key' FOR UPDATE;
 IF FOUND THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('request_conflict'));
 END IF;

 SELECT * INTO eff FROM v29_cordis.effects WHERE effect_id=p_effect_id FOR UPDATE;
 IF NOT FOUND THEN RETURN v29_cordis.respond(v29_cordis.error_v1('not_found_or_denied')); END IF;
 IF eff.kind IS DISTINCT FROM kind THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('invalid_outcome',jsonb_build_object('reason','effect_kind'))); END IF;
 IF eff.status='not_sent' THEN
  -- A terminal row without its exact projection receipt is unattributable state,
  -- not a replay.  Fail closed rather than minting a second receipt authority.
  RETURN v29_cordis.respond(v29_cordis.error_v1('receipt_conflict')); END IF;
 IF eff.status IN ('succeeded','failed','unknown','cancelled') THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('receipt_conflict')); END IF;
 IF eff.status<>'claimed' OR eff.attempt<>(token->>'attempt')::bigint OR eff.fence<>(token->>'fence')::bigint
  OR eff.claim_owner IS DISTINCT FROM token->>'owner' THEN
  RETURN v29_cordis.respond(v29_cordis.error_v1('stale_claim')); END IF;

 UPDATE v29_cordis.effects
   SET status='not_sent',outcome=NULL,outcome_digest=NULL,claim_owner=NULL,lease_until=NULL,
    settled_at=clock_timestamp()
  WHERE effect_id=p_effect_id AND status='claimed'
   AND attempt=(token->>'attempt')::bigint AND fence=(token->>'fence')::bigint
   AND claim_owner=token->>'owner';
 IF NOT FOUND THEN RETURN v29_cordis.respond(v29_cordis.error_v1('stale_claim')); END IF;

 response:=jsonb_build_object('v',2,'disposition','committed','effect_id',p_effect_id,
  'emitted','[]'::jsonb,'revision',0,'claim',NULL,'terminal','not_sent');
 INSERT INTO v29_cordis.requests(principal,request_key,verb,request_canonical_bytes,request_digest,effect_id,response_envelope)
  VALUES(v_principal::text,body->>'request_key','settlement_not_sent',p_request,encode(sha256(p_request),'hex'),p_effect_id,response);
 RETURN v29_cordis.respond(response);
END $$;

ALTER FUNCTION v29_cordis.advance_v2(uuid,bytea) OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.advance_v2(uuid,bytea) IS 'GC-08 additive versioned settlement writer. v=1 delegates to advance; v=2/class=not_sent performs only exact claimed model/tool not_sent completion with requests-table replay/conflict.';
REVOKE ALL ON FUNCTION v29_cordis.advance_v2(uuid,bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.advance_v2(uuid,bytea) TO v29_loader_admin;
GRANT EXECUTE ON FUNCTION v29_cordis.advance_v2(uuid,bytea) TO v29_runtime;
-- v29-migration-step-end: 0012_cordis_settlement_projection_v2
