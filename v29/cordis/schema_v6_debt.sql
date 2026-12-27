-- v29-migration-step: 0020_cordis_cleanup_debt
--
-- G5H H4-00: additive narrow cleanup debt writer.
-- This step installs exactly one SECURITY DEFINER function that records a
-- kind='cleanup' debt for a teardown failure or an unknown cleanup outcome.
-- It creates no table, trigger, index, schema, role, sequence, allocator or
-- general debt DML surface; the frozen v29_cordis.debts schema is unchanged.
--
-- Idempotency is deterministic: debt_id is md5() of the canonical key
--   episode_id|fiber_id|effect_id|contribution_id|contribution_seq|reason_code
-- so repeated requests return the same row and never reopen a resolved or
-- accepted_unknown debt.

CREATE FUNCTION v29_cordis.harness_record_cleanup_debt(request bytea) RETURNS bytea
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE
  req jsonb;
  v_episode_id uuid;
  v_fiber_id uuid;
  v_effect_id uuid;
  v_contribution_id uuid;
  v_contribution_seq integer;
  v_reason_code text;
  v_evidence_digest text;
  v_episode v29_cordis.episodes%ROWTYPE;
  v_contribution v29_cordis.contributions%ROWTYPE;
  v_effect v29_cordis.effects%ROWTYPE;
  v_run v29_cordis.runs%ROWTYPE;
  v_debt v29_cordis.debts%ROWTYPE;
  v_principal text;
  v_debt_id uuid;
  v_inserted integer := 0;
BEGIN
  IF request IS NULL OR octet_length(request)=0 OR octet_length(request)>1048576 THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'debt_id',NULL,'reason','invalid_request'));
  END IF;
  BEGIN
    req := convert_from(request,'UTF8')::jsonb;
  EXCEPTION WHEN others THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'debt_id',NULL,'reason','invalid_request'));
  END;
  IF jsonb_typeof(req)<>'object'
   OR convert_to(v29_cordis.canonical_json(req),'UTF8')<>request
  THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'debt_id',NULL,'reason','invalid_request'));
  END IF;
  IF NOT coalesce(v29_cordis.exact_keys(req,ARRAY['v','episode_id','fiber_id',
    'effect_id','contribution_id','contribution_seq','reason_code','evidence_digest']),false)
  THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'debt_id',NULL,'reason','invalid_request'));
  END IF;
  IF req->'v'<>'1'::jsonb
   OR NOT v29_cordis.json_uuid(req->'episode_id')
   OR (req->>'episode_id')<>lower(req->>'episode_id')
   OR NOT v29_cordis.json_uuid(req->'fiber_id')
   OR (req->>'fiber_id')<>lower(req->>'fiber_id')
   OR NOT v29_cordis.json_text(req->'reason_code')
   OR NOT v29_cordis.json_hex64(req->'evidence_digest')
  THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'debt_id',NULL,'reason','invalid_request'));
  END IF;
  v_reason_code := req->>'reason_code';
  IF v_reason_code NOT IN ('teardown_failed','cleanup_unknown') THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'debt_id',NULL,'reason','invalid_request'));
  END IF;
  v_evidence_digest := req->>'evidence_digest';
  v_episode_id := (req->>'episode_id')::uuid;
  v_fiber_id := (req->>'fiber_id')::uuid;

  IF req->'effect_id' IS NULL OR req->'effect_id'='null'::jsonb THEN
    v_effect_id := NULL;
  ELSE
    IF NOT v29_cordis.json_uuid(req->'effect_id')
     OR (req->>'effect_id')<>lower(req->>'effect_id')
    THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'debt_id',NULL,'reason','invalid_request'));
    END IF;
    v_effect_id := (req->>'effect_id')::uuid;
  END IF;
  IF req->'contribution_id' IS NULL OR req->'contribution_id'='null'::jsonb THEN
    v_contribution_id := NULL;
  ELSE
    IF NOT v29_cordis.json_uuid(req->'contribution_id')
     OR (req->>'contribution_id')<>lower(req->>'contribution_id')
    THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'debt_id',NULL,'reason','invalid_request'));
    END IF;
    v_contribution_id := (req->>'contribution_id')::uuid;
  END IF;
  IF req->'contribution_seq' IS NULL OR req->'contribution_seq'='null'::jsonb THEN
    v_contribution_seq := NULL;
  ELSE
    IF NOT v29_cordis.json_int(req->'contribution_seq',0,2147483647) THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'debt_id',NULL,'reason','invalid_request'));
    END IF;
    v_contribution_seq := (req->>'contribution_seq')::integer;
  END IF;

  SELECT * INTO v_episode FROM v29_cordis.episodes e
   WHERE e.episode_id=v_episode_id;
  IF NOT FOUND THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'debt_id',NULL,'reason','episode_not_found'));
  END IF;
  IF v_episode.fiber_id<>v_fiber_id THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'debt_id',NULL,'reason','fiber_mismatch'));
  END IF;
  IF v_episode.state NOT IN ('closing','closed') THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'debt_id',NULL,'reason','episode_not_closing'));
  END IF;
  IF v_contribution_id IS NOT NULL THEN
    SELECT * INTO v_contribution FROM v29_cordis.contributions c
     WHERE c.contribution_id=v_contribution_id;
    IF NOT FOUND THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'debt_id',NULL,'reason','contribution_not_found'));
    END IF;
    IF v_contribution.episode_id<>v_episode_id
     OR v_contribution.fiber_id<>v_fiber_id
    THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'debt_id',NULL,'reason','contribution_mismatch'));
    END IF;
  END IF;
  IF v_effect_id IS NOT NULL THEN
    SELECT * INTO v_effect FROM v29_cordis.effects ef
     WHERE ef.effect_id=v_effect_id;
    IF NOT FOUND THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'debt_id',NULL,'reason','effect_not_found'));
    END IF;
    IF v_effect.episode_id IS DISTINCT FROM v_episode_id
     OR v_effect.fiber_id IS DISTINCT FROM v_fiber_id
    THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'debt_id',NULL,'reason','effect_mismatch'));
    END IF;
    IF v_effect.run_id IS NOT NULL THEN
      SELECT * INTO v_run FROM v29_cordis.runs r
       WHERE r.run_id=v_effect.run_id;
      IF NOT FOUND
       OR v_run.owner_fiber_id<>v_fiber_id
       OR v_run.owner_episode_id<>v_episode_id
      THEN
        RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
         'debt_id',NULL,'reason','run_mismatch'));
      END IF;
    END IF;
  END IF;

  v_principal := v29_cordis.principal_id(session_user)::text;
  v_debt_id := md5(
    v_episode_id::text||'|'||v_fiber_id::text||'|'||
    coalesce(v_effect_id::text,'')||'|'||
    coalesce(v_contribution_id::text,'')||'|'||
    coalesce(v_contribution_seq::text,'')||'|'||v_reason_code
  )::uuid;
  INSERT INTO v29_cordis.debts
    (debt_id,kind,state,principal,fiber_id,episode_id,run_id,effect_id,
     external_obligation_id,evidence_ref,reason_code,resolved_at,resolution_ref)
  VALUES
    (v_debt_id,'cleanup','open',v_principal,v_fiber_id,v_episode_id,
     CASE WHEN v_effect_id IS NOT NULL THEN v_effect.run_id ELSE NULL END,
     v_effect_id,NULL,left(v_evidence_digest,128),v_reason_code,NULL,NULL)
  ON CONFLICT (debt_id) DO NOTHING;
  GET DIAGNOSTICS v_inserted = ROW_COUNT;
  SELECT * INTO v_debt FROM v29_cordis.debts d WHERE d.debt_id=v_debt_id;
  IF NOT FOUND THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'debt_id',NULL,'reason','debt_conflict'));
  END IF;
  IF v_inserted>0 THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','created',
     'debt_id',to_jsonb(v_debt_id),'reason',NULL));
  END IF;
  IF v_debt.kind<>'cleanup'
   OR v_debt.reason_code<>v_reason_code
   OR v_debt.episode_id IS DISTINCT FROM v_episode_id
   OR v_debt.fiber_id IS DISTINCT FROM v_fiber_id
   OR v_debt.effect_id IS DISTINCT FROM v_effect_id
  THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'debt_id',NULL,'reason','debt_conflict'));
  END IF;
  RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','existing',
   'debt_id',to_jsonb(v_debt_id),'reason',NULL));
END $$;
ALTER FUNCTION v29_cordis.harness_record_cleanup_debt(bytea) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.harness_record_cleanup_debt(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.harness_record_cleanup_debt(bytea) TO v29_runtime;
COMMENT ON FUNCTION v29_cordis.harness_record_cleanup_debt(bytea) IS 'G5H H4-00 narrow cleanup debt writer. Records kind=cleanup debts for teardown failure or unknown cleanup with a deterministic debt_id and no reopen of resolved or accepted_unknown rows.';
-- v29-migration-step-end: 0020_cordis_cleanup_debt
