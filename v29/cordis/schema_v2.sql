-- v29-migration-step: 0007_cordis_kernel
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

CREATE FUNCTION v29_cordis.canonical_json(p_payload jsonb) RETURNS text
LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT p_payload::text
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
-- v29-migration-step-end: 0007_cordis_kernel
