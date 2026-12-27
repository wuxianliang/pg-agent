-- v29-migration-step: 0023_cordis_install_artifact_binding
--
-- G5H R2 (owner choice A): an install may declare its G5 artifact identity once,
-- through a narrow additive binding table.  The frozen command_install writer is
-- not edited; installs stay immutable and the binding itself is insert-only.
-- harness_identity_get is replaced to read the binding first, then fall back to
-- the legacy install columns.

CREATE TABLE v29_cordis.install_artifact_bindings (
  install_id uuid NOT NULL,
  build_id uuid NOT NULL,
  approval_id uuid NOT NULL,
  attestation_id uuid NOT NULL,
  admission_id uuid NOT NULL,
  artifact_digest text NOT NULL,
  bound_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT install_artifact_bindings_pkey PRIMARY KEY (install_id),
  CONSTRAINT install_artifact_bindings_install_fk FOREIGN KEY (install_id)
    REFERENCES v29_cordis.installs (install_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT install_artifact_bindings_digest_sha256_hex CHECK (artifact_digest ~ '^[0-9a-f]{64}$')
);

ALTER TABLE v29_cordis.install_artifact_bindings OWNER TO v29_cordis_executor;
REVOKE ALL ON TABLE v29_cordis.install_artifact_bindings FROM PUBLIC;

CREATE FUNCTION v29_cordis.harness_bind_install_artifact(request bytea)
RETURNS bytea LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
#variable_conflict use_variable
DECLARE
  doc jsonb;
  v_install uuid; v_build uuid; v_approval uuid; v_attestation uuid; v_admission uuid;
  v_digest text;
  a v29_cordis.wasm_artifact_approvals%ROWTYPE;
  w v29_cordis.wasm_build_bindings%ROWTYPE;
BEGIN
  IF request IS NULL OR octet_length(request) = 0 OR octet_length(request) > 4096 THEN
    RETURN convert_to('{"reason":"invalid_request","v":1,"disposition":"refused"}', 'UTF8');
  END IF;
  BEGIN
    doc := convert_from(request, 'UTF8')::jsonb;
  EXCEPTION WHEN others THEN
    RETURN convert_to('{"reason":"invalid_request","v":1,"disposition":"refused"}', 'UTF8');
  END;
  IF jsonb_typeof(doc) <> 'object'
     OR NOT coalesce(v29_cordis.exact_keys(doc, ARRAY['v','install_id','build_id','approval_id','attestation_id','admission_id','artifact_digest']), false)
     OR doc->'v' <> '1'::jsonb
     OR NOT v29_cordis.json_uuid(doc->'install_id')
     OR NOT v29_cordis.json_uuid(doc->'build_id')
     OR NOT v29_cordis.json_uuid(doc->'approval_id')
     OR NOT v29_cordis.json_uuid(doc->'attestation_id')
     OR NOT v29_cordis.json_uuid(doc->'admission_id')
     OR NOT v29_cordis.json_hex64(doc->'artifact_digest') THEN
    RETURN convert_to('{"reason":"invalid_request","v":1,"disposition":"refused"}', 'UTF8');
  END IF;
  v_install := (doc->>'install_id')::uuid;
  v_build := (doc->>'build_id')::uuid;
  v_approval := (doc->>'approval_id')::uuid;
  v_attestation := (doc->>'attestation_id')::uuid;
  v_admission := (doc->>'admission_id')::uuid;
  v_digest := doc->>'artifact_digest';

  IF NOT EXISTS (SELECT 1 FROM v29_cordis.installs i WHERE i.install_id = v_install) THEN
    RETURN convert_to('{"reason":"install_not_found","v":1,"disposition":"refused"}', 'UTF8');
  END IF;
  IF EXISTS (SELECT 1 FROM v29_cordis.install_artifact_bindings b WHERE b.install_id = v_install) THEN
    RETURN convert_to('{"reason":"already_bound","v":1,"disposition":"refused"}', 'UTF8');
  END IF;
  SELECT * INTO a FROM v29_cordis.wasm_artifact_approvals x
   WHERE x.approval_id = v_approval AND x.state = 'active'
     AND x.admission_id = v_admission AND x.artifact_digest = v_digest;
  IF NOT FOUND THEN
    RETURN convert_to('{"reason":"approval_mismatch","v":1,"disposition":"refused"}', 'UTF8');
  END IF;
  SELECT * INTO w FROM v29_cordis.wasm_build_bindings x
   WHERE x.approval_id = v_approval AND x.admission_id = v_admission;
  IF NOT FOUND THEN
    RETURN convert_to('{"reason":"build_binding_mismatch","v":1,"disposition":"refused"}', 'UTF8');
  END IF;

  INSERT INTO v29_cordis.install_artifact_bindings
    (install_id, build_id, approval_id, attestation_id, admission_id, artifact_digest)
  VALUES (v_install, v_build, v_approval, v_attestation, v_admission, v_digest);
  RETURN convert_to(jsonb_build_object('v',1,'disposition','committed','install_id',v_install::text)::text, 'UTF8');
END $$;

ALTER FUNCTION v29_cordis.harness_bind_install_artifact(bytea) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.harness_bind_install_artifact(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.harness_bind_install_artifact(bytea) TO v29_runtime, v29_loader_admin;

CREATE FUNCTION v29_cordis.harness_identity_get_v2(request bytea)
RETURNS bytea LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
#variable_conflict use_variable
DECLARE
  doc jsonb; v_pin uuid;
  p v29_cordis.pins%ROWTYPE; c v29_cordis.contributions%ROWTYPE;
  i v29_cordis.installs%ROWTYPE; w v29_cordis.wasm_build_bindings%ROWTYPE;
  b v29_cordis.install_artifact_bindings%ROWTYPE;
  v_build uuid; v_approval uuid; v_attestation uuid; v_admission uuid; v_digest text;
BEGIN
  IF request IS NULL OR octet_length(request) = 0 OR octet_length(request) > 4096 THEN
    RETURN convert_to('{"reason":"invalid_request","v":1,"found":false}', 'UTF8');
  END IF;
  BEGIN doc := convert_from(request, 'UTF8')::jsonb;
  EXCEPTION WHEN others THEN
    RETURN convert_to('{"reason":"invalid_request","v":1,"found":false}', 'UTF8'); END;
  IF jsonb_typeof(doc) <> 'object'
     OR NOT coalesce(v29_cordis.exact_keys(doc, ARRAY['v','pin_id']), false)
     OR doc->'v' <> '1'::jsonb OR NOT v29_cordis.json_uuid(doc->'pin_id') THEN
    RETURN convert_to('{"reason":"invalid_request","v":1,"found":false}', 'UTF8'); END IF;
  v_pin := (doc->>'pin_id')::uuid;
  SELECT * INTO p FROM v29_cordis.pins x WHERE x.pin_id = v_pin;
  IF NOT FOUND OR p.released_at IS NOT NULL THEN
    RETURN convert_to('{"reason":"pin_not_found","v":1,"found":false}', 'UTF8'); END IF;
  SELECT * INTO c FROM v29_cordis.contributions x WHERE x.contribution_id = p.contribution_id;
  IF NOT FOUND OR c.state <> 'active' OR c.released_at IS NOT NULL THEN
    RETURN convert_to('{"reason":"contribution_not_active","v":1,"found":false}', 'UTF8'); END IF;
  SELECT inst.* INTO i FROM v29_cordis.fibers f
    JOIN v29_cordis.installs inst ON inst.install_id = f.install_id
   WHERE f.fiber_id = p.provider_fiber_id;
  IF NOT FOUND THEN
    RETURN convert_to('{"reason":"install_not_found","v":1,"found":false}', 'UTF8'); END IF;

  SELECT * INTO b FROM v29_cordis.install_artifact_bindings x WHERE x.install_id = i.install_id;
  IF FOUND THEN
    v_build := b.build_id; v_approval := b.approval_id; v_attestation := b.attestation_id;
    v_admission := b.admission_id; v_digest := b.artifact_digest;
  ELSE
    IF i.build_id IS NULL OR i.approval_id IS NULL OR i.attestation_id IS NULL
       OR i.artifact_bytes_digest IS NULL THEN
      RETURN convert_to('{"reason":"artifact_identity_missing","v":1,"found":false}', 'UTF8'); END IF;
    v_build := i.build_id; v_approval := i.approval_id; v_attestation := i.attestation_id;
    v_digest := i.artifact_bytes_digest;
    SELECT x.admission_id INTO v_admission FROM v29_cordis.wasm_build_bindings x WHERE x.approval_id = v_approval;
    IF NOT FOUND THEN
      RETURN convert_to('{"reason":"build_binding_missing","v":1,"found":false}', 'UTF8'); END IF;
  END IF;
  SELECT * INTO w FROM v29_cordis.wasm_build_bindings x WHERE x.approval_id = v_approval;
  IF NOT FOUND THEN
    RETURN convert_to('{"reason":"build_binding_missing","v":1,"found":false}', 'UTF8'); END IF;

  RETURN convert_to(jsonb_build_object(
    'v',1,'found',true,'pin_id',v_pin::text,
    'logical_artifact_id',w.logical_artifact_id::text,
    'build_id',v_build::text,'approval_id',v_approval::text,
    'attestation_id',v_attestation::text,'admission_id',v_admission::text,
    'artifact_digest',v_digest,
    'contract_digest',p.contract_digest,
    'descriptor_digest',c.descriptor_digest)::text, 'UTF8');
END $$;

ALTER FUNCTION v29_cordis.harness_identity_get_v2(bytea) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.harness_identity_get_v2(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.harness_identity_get_v2(bytea) TO v29_runtime;
-- v29-migration-step-end: 0023_cordis_install_artifact_binding
