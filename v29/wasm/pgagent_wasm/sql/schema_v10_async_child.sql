-- v29-migration-step: 0036_wasm_async_child

-- Additive profile-v2 child admission/pin successor. Frozen v1 WIT, admission
-- gate, artifact_admissions constraints and step 35 bytes stay unchanged. All
-- four tables are append-only and default closed (no open event means closed).


CREATE TABLE pgagent_wasm.async_child_profile_pins (
  pin_id uuid NOT NULL PRIMARY KEY,
  admission_id uuid NOT NULL REFERENCES pgagent_wasm.artifact_admissions(admission_id),
  approval_id uuid NOT NULL REFERENCES v29_cordis.wasm_artifact_approvals(approval_id),
  profile_id text NOT NULL CHECK (profile_id = 'v29-wasm-async-admission-profile-v2'),
  profile_digest text NOT NULL CHECK (profile_digest = '9086a3da9024c8b1a4739c447204555763ba2d4871578b8bc4fd326b4938a1e9'),
  op_registry_digest text NOT NULL CHECK (op_registry_digest = '7d18042664abc074742b59125723ac0b3f143aca092199ac688b6d9e12679d18'),
  artifact_digest text NOT NULL CHECK (artifact_digest ~ '^[0-9a-f]{64}$'),
  surface_digest text NOT NULL CHECK (surface_digest ~ '^[0-9a-f]{64}$'),
  binding_generation bigint NOT NULL CHECK (binding_generation >= 1),
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by text NOT NULL DEFAULT session_user,
  CONSTRAINT async_child_profile_pins_gen_unique UNIQUE (admission_id, binding_generation)
);
CREATE TABLE pgagent_wasm.async_child_pin_events (
  event_id uuid NOT NULL PRIMARY KEY,
  pin_id uuid NOT NULL REFERENCES pgagent_wasm.async_child_profile_pins(pin_id),
  event_kind text NOT NULL CHECK (event_kind IN ('open', 'close', 'revoke')),
  reason text NOT NULL CHECK (reason IN ('explicit_open', 'explicit_close', 'explicit_revoke')),
  created_at timestamptz NOT NULL DEFAULT now(),
  actor text NOT NULL DEFAULT session_user
);
CREATE TABLE pgagent_wasm.async_child_edges (
  edge_id uuid NOT NULL PRIMARY KEY,
  parent_pin_id uuid NOT NULL REFERENCES pgagent_wasm.async_child_profile_pins(pin_id),
  child_pin_id uuid NOT NULL REFERENCES pgagent_wasm.async_child_profile_pins(pin_id),
  handle_id bigint NOT NULL CHECK (handle_id > 0 AND handle_id <= 4294967295),
  operation text NOT NULL CHECK (operation = 'child.step'),
  op_code integer NOT NULL CHECK (op_code = 1),
  edge_generation bigint NOT NULL CHECK (edge_generation >= 1),
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT async_child_edges_handle_gen_unique UNIQUE (parent_pin_id, handle_id, edge_generation),
  CONSTRAINT async_child_edges_no_self CHECK (parent_pin_id <> child_pin_id)
);
CREATE TABLE pgagent_wasm.async_child_edge_events (
  event_id uuid NOT NULL PRIMARY KEY,
  edge_id uuid NOT NULL REFERENCES pgagent_wasm.async_child_edges(edge_id),
  event_kind text NOT NULL CHECK (event_kind IN ('open', 'close', 'revoke')),
  created_at timestamptz NOT NULL DEFAULT now(),
  actor text NOT NULL DEFAULT session_user
);


CREATE TRIGGER async_child_profile_pins_no_update
  BEFORE UPDATE ON pgagent_wasm.async_child_profile_pins
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

CREATE TRIGGER async_child_profile_pins_no_delete
  BEFORE DELETE ON pgagent_wasm.async_child_profile_pins
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

CREATE TRIGGER async_child_profile_pins_no_truncate
  BEFORE TRUNCATE ON pgagent_wasm.async_child_profile_pins
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

ALTER TABLE pgagent_wasm.async_child_profile_pins OWNER TO v29_wasm_extension_owner;

REVOKE ALL ON TABLE pgagent_wasm.async_child_profile_pins FROM PUBLIC;

GRANT SELECT ON TABLE pgagent_wasm.async_child_profile_pins TO v29_readonly, v29_cordis_executor;

CREATE TRIGGER async_child_pin_events_no_update
  BEFORE UPDATE ON pgagent_wasm.async_child_pin_events
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

CREATE TRIGGER async_child_pin_events_no_delete
  BEFORE DELETE ON pgagent_wasm.async_child_pin_events
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

CREATE TRIGGER async_child_pin_events_no_truncate
  BEFORE TRUNCATE ON pgagent_wasm.async_child_pin_events
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

ALTER TABLE pgagent_wasm.async_child_pin_events OWNER TO v29_wasm_extension_owner;

REVOKE ALL ON TABLE pgagent_wasm.async_child_pin_events FROM PUBLIC;

GRANT SELECT ON TABLE pgagent_wasm.async_child_pin_events TO v29_readonly, v29_cordis_executor;

CREATE TRIGGER async_child_edges_no_update
  BEFORE UPDATE ON pgagent_wasm.async_child_edges
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

CREATE TRIGGER async_child_edges_no_delete
  BEFORE DELETE ON pgagent_wasm.async_child_edges
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

CREATE TRIGGER async_child_edges_no_truncate
  BEFORE TRUNCATE ON pgagent_wasm.async_child_edges
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

ALTER TABLE pgagent_wasm.async_child_edges OWNER TO v29_wasm_extension_owner;

REVOKE ALL ON TABLE pgagent_wasm.async_child_edges FROM PUBLIC;

GRANT SELECT ON TABLE pgagent_wasm.async_child_edges TO v29_readonly, v29_cordis_executor;

CREATE TRIGGER async_child_edge_events_no_update
  BEFORE UPDATE ON pgagent_wasm.async_child_edge_events
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

CREATE TRIGGER async_child_edge_events_no_delete
  BEFORE DELETE ON pgagent_wasm.async_child_edge_events
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

CREATE TRIGGER async_child_edge_events_no_truncate
  BEFORE TRUNCATE ON pgagent_wasm.async_child_edge_events
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();

ALTER TABLE pgagent_wasm.async_child_edge_events OWNER TO v29_wasm_extension_owner;

REVOKE ALL ON TABLE pgagent_wasm.async_child_edge_events FROM PUBLIC;

GRANT SELECT ON TABLE pgagent_wasm.async_child_edge_events TO v29_readonly, v29_cordis_executor;

CREATE INDEX async_child_pin_events_pin_idx ON pgagent_wasm.async_child_pin_events (pin_id);

CREATE INDEX async_child_edge_events_edge_idx ON pgagent_wasm.async_child_edge_events (edge_id);

CREATE FUNCTION pgagent_wasm.async_child_profile_pin_bind(p_admission_id uuid, p_approval_id uuid, p_binding_generation bigint)
RETURNS uuid
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $fn_async_child_profile_pin_bind$
DECLARE
  v_pin_id uuid;
  v_artifact text;
  v_surface text;
BEGIN
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    RAISE EXCEPTION 'async child operation requires read committed' USING ERRCODE = '55000';
  END IF;
  IF p_binding_generation IS NULL OR p_binding_generation < 1 THEN
    RAISE EXCEPTION 'invalid child binding generation' USING ERRCODE = '22023';
  END IF;
  PERFORM pg_catalog.pg_advisory_xact_lock(829051036, pg_catalog.hashtext('async_child_adm_pin:' || (p_admission_id)::text));
  SELECT aa.artifact_digest, aa.surface_digest INTO v_artifact, v_surface
    FROM pgagent_wasm.artifact_admissions AS aa
    JOIN v29_cordis.wasm_artifact_approvals AS ap
      ON ap.admission_id = aa.admission_id AND ap.approval_id = p_approval_id
   WHERE aa.admission_id = p_admission_id AND ap.state = 'active'
     AND aa.profile_id = 'v29-wasm-async-admission-profile-v1';
  IF v_artifact IS NULL OR v_surface IS NULL THEN
    RAISE EXCEPTION 'child profile pin requires a current active root approval' USING ERRCODE = '55000';
  END IF;
  v_pin_id := pgagent_wasm.uuid5_url(
    'v29-g9-async-child-pin:' || p_admission_id::text || ':' || p_approval_id::text || ':' || p_binding_generation::text);
  IF EXISTS (SELECT 1 FROM pgagent_wasm.async_child_profile_pins AS x WHERE x.pin_id = v_pin_id) THEN
    IF NOT EXISTS (
      SELECT 1 FROM pgagent_wasm.async_child_profile_pins AS x
       WHERE x.pin_id = v_pin_id AND x.admission_id = p_admission_id
         AND x.approval_id = p_approval_id AND x.binding_generation = p_binding_generation
         AND x.artifact_digest = v_artifact AND x.surface_digest = v_surface
    ) THEN
      RAISE EXCEPTION 'child profile pin identity conflict' USING ERRCODE = '55000';
    END IF;
    RETURN v_pin_id;
  END IF;
  INSERT INTO pgagent_wasm.async_child_profile_pins (
    pin_id, admission_id, approval_id, profile_id, profile_digest, op_registry_digest,
    artifact_digest, surface_digest, binding_generation
  ) VALUES (
    v_pin_id, p_admission_id, p_approval_id, 'v29-wasm-async-admission-profile-v2',
    '9086a3da9024c8b1a4739c447204555763ba2d4871578b8bc4fd326b4938a1e9', '7d18042664abc074742b59125723ac0b3f143aca092199ac688b6d9e12679d18', v_artifact, v_surface, p_binding_generation
  );
  RETURN v_pin_id;
END;
$fn_async_child_profile_pin_bind$;

ALTER FUNCTION pgagent_wasm.async_child_profile_pin_bind(p_admission_id uuid, p_approval_id uuid, p_binding_generation bigint) OWNER TO v29_wasm_extension_owner;

REVOKE ALL ON FUNCTION pgagent_wasm.async_child_profile_pin_bind(p_admission_id uuid, p_approval_id uuid, p_binding_generation bigint) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION pgagent_wasm.async_child_profile_pin_bind(p_admission_id uuid, p_approval_id uuid, p_binding_generation bigint) TO v29_loader_admin;

CREATE FUNCTION pgagent_wasm.async_child_profile_pin_open(p_pin_id uuid)
RETURNS jsonb
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $fn_async_child_profile_pin_open$
DECLARE
  v_adm uuid;
  v_gen bigint;
  v_max_opened bigint;
BEGIN
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    RAISE EXCEPTION 'async child operation requires read committed' USING ERRCODE = '55000';
  END IF;
  IF p_pin_id IS NULL THEN
    RAISE EXCEPTION 'child profile pin id is null' USING ERRCODE = '55000';
  END IF;
  SELECT admission_id INTO v_adm FROM pgagent_wasm.async_child_profile_pins WHERE pin_id = p_pin_id;
  IF v_adm IS NULL THEN
    RAISE EXCEPTION 'child profile pin is absent' USING ERRCODE = '55000';
  END IF;
  PERFORM pg_catalog.pg_advisory_xact_lock(829051036, pg_catalog.hashtext('async_child_adm_pin:' || (v_adm)::text));
  IF ((EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = p_pin_id AND pe.event_kind = 'open') AND NOT EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = p_pin_id AND pe.event_kind IN ('close', 'revoke')))) IS TRUE THEN
    RAISE EXCEPTION 'child profile pin is already open' USING ERRCODE = '55000';
  END IF;
  IF EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS ev WHERE ev.pin_id = p_pin_id AND ev.event_kind IN ('close', 'revoke')) THEN
    RAISE EXCEPTION 'child profile pin is permanently closed' USING ERRCODE = '55000';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pgagent_wasm.async_child_profile_pins AS other
     WHERE other.admission_id = v_adm AND other.pin_id <> p_pin_id AND (EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = other.pin_id AND pe.event_kind = 'open') AND NOT EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = other.pin_id AND pe.event_kind IN ('close', 'revoke')))
  ) THEN
    RAISE EXCEPTION 'another child profile pin is already open for this admission' USING ERRCODE = '55000';
  END IF;
  SELECT binding_generation INTO v_gen FROM pgagent_wasm.async_child_profile_pins WHERE pin_id = p_pin_id;
  SELECT coalesce(max(x.binding_generation), 0) INTO v_max_opened
    FROM pgagent_wasm.async_child_profile_pins AS x
    JOIN pgagent_wasm.async_child_pin_events AS oe ON oe.pin_id = x.pin_id AND oe.event_kind = 'open'
   WHERE x.admission_id = v_adm;
  IF v_gen IS NULL OR v_gen < v_max_opened THEN
    RAISE EXCEPTION 'child profile pin generation rollback refused' USING ERRCODE = '55000';
  END IF;
  IF ((EXISTS (SELECT 1 FROM pgagent_wasm.async_child_profile_pins AS pf JOIN v29_cordis.wasm_artifact_approvals AS ap ON ap.approval_id = pf.approval_id AND ap.admission_id = pf.admission_id AND ap.state = 'active' WHERE pf.pin_id = p_pin_id AND (pgagent_wasm.async_admission_facts(pf.admission_id) ->> 'artifact_digest') IS NOT DISTINCT FROM pf.artifact_digest AND (pgagent_wasm.async_admission_facts(pf.admission_id) ->> 'surface_digest') IS NOT DISTINCT FROM pf.surface_digest AND (pgagent_wasm.async_admission_facts(pf.admission_id) ->> 'profile_id') IS NOT DISTINCT FROM 'v29-wasm-async-admission-profile-v1'))) IS NOT TRUE THEN
    RAISE EXCEPTION 'child profile pin authority is not current' USING ERRCODE = '55000';
  END IF;
  INSERT INTO pgagent_wasm.async_child_pin_events (event_id, pin_id, event_kind, reason)
  VALUES (pg_catalog.gen_random_uuid(), p_pin_id, 'open', 'explicit_open');
  RETURN jsonb_build_object('pin_id', p_pin_id::text, 'open', true);
END;
$fn_async_child_profile_pin_open$;

ALTER FUNCTION pgagent_wasm.async_child_profile_pin_open(p_pin_id uuid) OWNER TO v29_wasm_extension_owner;

REVOKE ALL ON FUNCTION pgagent_wasm.async_child_profile_pin_open(p_pin_id uuid) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION pgagent_wasm.async_child_profile_pin_open(p_pin_id uuid) TO v29_loader_admin;

CREATE FUNCTION pgagent_wasm.async_child_profile_pin_close(p_pin_id uuid, p_event_kind text)
RETURNS jsonb
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $fn_async_child_profile_pin_close$
DECLARE
  v_kind text := coalesce(p_event_kind, 'close');
  v_adm uuid;
BEGIN
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    RAISE EXCEPTION 'async child operation requires read committed' USING ERRCODE = '55000';
  END IF;
  IF v_kind NOT IN ('close', 'revoke') THEN
    RAISE EXCEPTION 'invalid child pin close event kind' USING ERRCODE = '22023';
  END IF;
  IF p_pin_id IS NULL THEN
    RAISE EXCEPTION 'child profile pin id is null' USING ERRCODE = '55000';
  END IF;
  SELECT admission_id INTO v_adm FROM pgagent_wasm.async_child_profile_pins WHERE pin_id = p_pin_id;
  IF v_adm IS NULL THEN
    RAISE EXCEPTION 'child profile pin is absent' USING ERRCODE = '55000';
  END IF;
  PERFORM pg_catalog.pg_advisory_xact_lock(829051036, pg_catalog.hashtext('async_child_adm_pin:' || (v_adm)::text));
  PERFORM pg_catalog.pg_advisory_xact_lock(829051036, pg_catalog.hashtext('async_child_pin_row:' || p_pin_id::text));
  IF ((EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = p_pin_id AND pe.event_kind = 'open') AND NOT EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = p_pin_id AND pe.event_kind IN ('close', 'revoke')))) IS NOT TRUE THEN
    RAISE EXCEPTION 'child profile pin is not currently open' USING ERRCODE = '55000';
  END IF;
  INSERT INTO pgagent_wasm.async_child_pin_events (event_id, pin_id, event_kind, reason)
  VALUES (pg_catalog.gen_random_uuid(), p_pin_id, v_kind, CASE WHEN v_kind = 'revoke' THEN 'explicit_revoke' ELSE 'explicit_close' END);
  RETURN jsonb_build_object('pin_id', p_pin_id::text, 'open', false);
END;
$fn_async_child_profile_pin_close$;

ALTER FUNCTION pgagent_wasm.async_child_profile_pin_close(p_pin_id uuid, p_event_kind text) OWNER TO v29_wasm_extension_owner;

REVOKE ALL ON FUNCTION pgagent_wasm.async_child_profile_pin_close(p_pin_id uuid, p_event_kind text) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION pgagent_wasm.async_child_profile_pin_close(p_pin_id uuid, p_event_kind text) TO v29_loader_admin;

CREATE FUNCTION pgagent_wasm.async_child_edge_bind(p_parent_pin_id uuid, p_child_pin_id uuid, p_handle_id bigint, p_edge_generation bigint)
RETURNS uuid
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $fn_async_child_edge_bind$
DECLARE
  v_edge_id uuid;
BEGIN
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    RAISE EXCEPTION 'async child operation requires read committed' USING ERRCODE = '55000';
  END IF;
  IF p_parent_pin_id IS NULL OR p_child_pin_id IS NULL OR p_parent_pin_id = p_child_pin_id THEN
    RAISE EXCEPTION 'child edge endpoint pins must be distinct and non-null' USING ERRCODE = '22023';
  END IF;
  IF p_handle_id IS NULL OR p_handle_id <= 0 OR p_handle_id > 4294967295 OR p_edge_generation IS NULL OR p_edge_generation < 1 THEN
    RAISE EXCEPTION 'invalid child handle or generation' USING ERRCODE = '22023';
  END IF;
  PERFORM pg_catalog.pg_advisory_xact_lock(829051036, pg_catalog.hashtext('async_child_edge_slot:' || (p_parent_pin_id)::text || ':' || (p_handle_id)::text));
  IF NOT EXISTS (SELECT 1 FROM pgagent_wasm.async_child_profile_pins AS p WHERE p.pin_id = p_parent_pin_id)
     OR NOT EXISTS (SELECT 1 FROM pgagent_wasm.async_child_profile_pins AS c WHERE c.pin_id = p_child_pin_id) THEN
    RAISE EXCEPTION 'child edge pin endpoint is absent' USING ERRCODE = '55000';
  END IF;
  v_edge_id := pgagent_wasm.uuid5_url(
    'v29-g9-async-child-edge:' || p_parent_pin_id::text || ':' || p_child_pin_id::text || ':' ||
    p_handle_id::text || ':' || p_edge_generation::text);
  IF EXISTS (SELECT 1 FROM pgagent_wasm.async_child_edges AS e WHERE e.edge_id = v_edge_id) THEN
    IF NOT EXISTS (
      SELECT 1 FROM pgagent_wasm.async_child_edges AS e
       WHERE e.edge_id = v_edge_id AND e.parent_pin_id = p_parent_pin_id AND e.child_pin_id = p_child_pin_id
         AND e.handle_id = p_handle_id AND e.edge_generation = p_edge_generation
    ) THEN
      RAISE EXCEPTION 'child edge identity conflict' USING ERRCODE = '55000';
    END IF;
    RETURN v_edge_id;
  END IF;
  INSERT INTO pgagent_wasm.async_child_edges (
    edge_id, parent_pin_id, child_pin_id, handle_id, operation, op_code, edge_generation
  ) VALUES (v_edge_id, p_parent_pin_id, p_child_pin_id, p_handle_id, 'child.step', 1, p_edge_generation);
  RETURN v_edge_id;
END;
$fn_async_child_edge_bind$;

ALTER FUNCTION pgagent_wasm.async_child_edge_bind(p_parent_pin_id uuid, p_child_pin_id uuid, p_handle_id bigint, p_edge_generation bigint) OWNER TO v29_wasm_extension_owner;

REVOKE ALL ON FUNCTION pgagent_wasm.async_child_edge_bind(p_parent_pin_id uuid, p_child_pin_id uuid, p_handle_id bigint, p_edge_generation bigint) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION pgagent_wasm.async_child_edge_bind(p_parent_pin_id uuid, p_child_pin_id uuid, p_handle_id bigint, p_edge_generation bigint) TO v29_loader_admin;

CREATE FUNCTION pgagent_wasm.async_child_edge_open(p_edge_id uuid)
RETURNS jsonb
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $fn_async_child_edge_open$
DECLARE
  v_pp uuid;
  v_handle bigint;
  v_cp uuid;
  v_gen bigint;
  v_max_opened bigint;
BEGIN
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    RAISE EXCEPTION 'async child operation requires read committed' USING ERRCODE = '55000';
  END IF;
  IF p_edge_id IS NULL THEN
    RAISE EXCEPTION 'child edge id is null' USING ERRCODE = '55000';
  END IF;
  SELECT parent_pin_id, child_pin_id, handle_id INTO v_pp, v_cp, v_handle FROM pgagent_wasm.async_child_edges WHERE edge_id = p_edge_id;
  IF v_pp IS NULL THEN
    RAISE EXCEPTION 'child edge is absent' USING ERRCODE = '55000';
  END IF;
  PERFORM pg_catalog.pg_advisory_xact_lock(829051036, pg_catalog.hashtext('async_child_edge_slot:' || (v_pp)::text || ':' || (v_handle)::text));
  IF ((EXISTS (SELECT 1 FROM pgagent_wasm.async_child_edge_events AS ee WHERE ee.edge_id = p_edge_id AND ee.event_kind = 'open') AND NOT EXISTS (SELECT 1 FROM pgagent_wasm.async_child_edge_events AS ee WHERE ee.edge_id = p_edge_id AND ee.event_kind IN ('close', 'revoke')))) IS TRUE THEN
    RAISE EXCEPTION 'child edge is already open' USING ERRCODE = '55000';
  END IF;
  IF EXISTS (SELECT 1 FROM pgagent_wasm.async_child_edge_events AS ev WHERE ev.edge_id = p_edge_id AND ev.event_kind IN ('close', 'revoke')) THEN
    RAISE EXCEPTION 'child edge is permanently closed' USING ERRCODE = '55000';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pgagent_wasm.async_child_edges AS other
     WHERE other.parent_pin_id = v_pp AND other.handle_id = v_handle AND other.edge_id <> p_edge_id
       AND (EXISTS (SELECT 1 FROM pgagent_wasm.async_child_edge_events AS ee WHERE ee.edge_id = other.edge_id AND ee.event_kind = 'open') AND NOT EXISTS (SELECT 1 FROM pgagent_wasm.async_child_edge_events AS ee WHERE ee.edge_id = other.edge_id AND ee.event_kind IN ('close', 'revoke')))
  ) THEN
    RAISE EXCEPTION 'another child edge is already open for this parent handle' USING ERRCODE = '55000';
  END IF;
  SELECT edge_generation INTO v_gen FROM pgagent_wasm.async_child_edges WHERE edge_id = p_edge_id;
  SELECT coalesce(max(x.edge_generation), 0) INTO v_max_opened
    FROM pgagent_wasm.async_child_edges AS x
    JOIN pgagent_wasm.async_child_edge_events AS oe ON oe.edge_id = x.edge_id AND oe.event_kind = 'open'
   WHERE x.parent_pin_id = v_pp AND x.handle_id = v_handle;
  IF v_gen IS NULL OR v_gen < v_max_opened THEN
    RAISE EXCEPTION 'child edge generation rollback refused' USING ERRCODE = '55000';
  END IF;
  IF ((EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = v_pp AND pe.event_kind = 'open') AND NOT EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = v_pp AND pe.event_kind IN ('close', 'revoke')))) IS NOT TRUE OR ((EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = v_cp AND pe.event_kind = 'open') AND NOT EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = v_cp AND pe.event_kind IN ('close', 'revoke')))) IS NOT TRUE THEN
    RAISE EXCEPTION 'child edge endpoint pin is closed' USING ERRCODE = '55000';
  END IF;
  INSERT INTO pgagent_wasm.async_child_edge_events (event_id, edge_id, event_kind)
  VALUES (pg_catalog.gen_random_uuid(), p_edge_id, 'open');
  RETURN jsonb_build_object('edge_id', p_edge_id::text, 'open', true);
END;
$fn_async_child_edge_open$;

ALTER FUNCTION pgagent_wasm.async_child_edge_open(p_edge_id uuid) OWNER TO v29_wasm_extension_owner;

REVOKE ALL ON FUNCTION pgagent_wasm.async_child_edge_open(p_edge_id uuid) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION pgagent_wasm.async_child_edge_open(p_edge_id uuid) TO v29_loader_admin;

CREATE FUNCTION pgagent_wasm.async_child_edge_close(p_edge_id uuid)
RETURNS jsonb
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $fn_async_child_edge_close$
DECLARE
  v_pp uuid;
  v_handle bigint;
BEGIN
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    RAISE EXCEPTION 'async child operation requires read committed' USING ERRCODE = '55000';
  END IF;
  IF p_edge_id IS NULL THEN
    RAISE EXCEPTION 'child edge id is null' USING ERRCODE = '55000';
  END IF;
  SELECT parent_pin_id, handle_id INTO v_pp, v_handle FROM pgagent_wasm.async_child_edges WHERE edge_id = p_edge_id;
  IF v_pp IS NULL THEN
    RAISE EXCEPTION 'child edge is absent' USING ERRCODE = '55000';
  END IF;
  PERFORM pg_catalog.pg_advisory_xact_lock(829051036, pg_catalog.hashtext('async_child_edge_slot:' || (v_pp)::text || ':' || (v_handle)::text));
  PERFORM pg_catalog.pg_advisory_xact_lock(829051036, pg_catalog.hashtext('async_child_edge_lock:' || p_edge_id::text));
  IF ((EXISTS (SELECT 1 FROM pgagent_wasm.async_child_edge_events AS ee WHERE ee.edge_id = p_edge_id AND ee.event_kind = 'open') AND NOT EXISTS (SELECT 1 FROM pgagent_wasm.async_child_edge_events AS ee WHERE ee.edge_id = p_edge_id AND ee.event_kind IN ('close', 'revoke')))) IS NOT TRUE THEN
    RAISE EXCEPTION 'child edge is not currently open' USING ERRCODE = '55000';
  END IF;
  INSERT INTO pgagent_wasm.async_child_edge_events (event_id, edge_id, event_kind)
  VALUES (pg_catalog.gen_random_uuid(), p_edge_id, 'revoke');
  RETURN jsonb_build_object('edge_id', p_edge_id::text, 'open', false);
END;
$fn_async_child_edge_close$;

ALTER FUNCTION pgagent_wasm.async_child_edge_close(p_edge_id uuid) OWNER TO v29_wasm_extension_owner;

REVOKE ALL ON FUNCTION pgagent_wasm.async_child_edge_close(p_edge_id uuid) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION pgagent_wasm.async_child_edge_close(p_edge_id uuid) TO v29_loader_admin;

CREATE FUNCTION pgagent_wasm._async_child_edge_check(p_parent_pin_id uuid, p_handle_id bigint, p_op_code integer)
RETURNS TABLE(child_artifact_digest text, edge_id uuid, child_pin_id uuid, edge_generation bigint)
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $fn__async_child_edge_check$
DECLARE
  v_count bigint;
BEGIN
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    RAISE EXCEPTION 'async child operation requires read committed' USING ERRCODE = '55000';
  END IF;
  IF p_parent_pin_id IS NULL OR p_handle_id IS NULL OR p_handle_id <= 0 OR p_handle_id > 4294967295 THEN
    RAISE EXCEPTION 'async child handle or pin is invalid' USING ERRCODE = '55000';
  END IF;
  IF p_op_code IS DISTINCT FROM 1 THEN
    RAISE EXCEPTION 'unregistered child invoke operation' USING ERRCODE = '55000';
  END IF;
  SELECT count(*) INTO STRICT v_count
    FROM pgagent_wasm.async_child_edges AS e
    JOIN pgagent_wasm.async_child_profile_pins AS p ON p.pin_id = e.parent_pin_id
    JOIN pgagent_wasm.async_child_profile_pins AS c ON c.pin_id = e.child_pin_id
   WHERE e.parent_pin_id = p_parent_pin_id AND e.handle_id = p_handle_id AND e.op_code = p_op_code
     AND e.operation = 'child.step'
     AND (EXISTS (SELECT 1 FROM pgagent_wasm.async_child_edge_events AS ee WHERE ee.edge_id = e.edge_id AND ee.event_kind = 'open') AND NOT EXISTS (SELECT 1 FROM pgagent_wasm.async_child_edge_events AS ee WHERE ee.edge_id = e.edge_id AND ee.event_kind IN ('close', 'revoke')))
     AND (EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = p.pin_id AND pe.event_kind = 'open') AND NOT EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = p.pin_id AND pe.event_kind IN ('close', 'revoke'))) AND (EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = c.pin_id AND pe.event_kind = 'open') AND NOT EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = c.pin_id AND pe.event_kind IN ('close', 'revoke')))
     AND ((EXISTS (SELECT 1 FROM pgagent_wasm.async_child_profile_pins AS pf JOIN v29_cordis.wasm_artifact_approvals AS ap ON ap.approval_id = pf.approval_id AND ap.admission_id = pf.admission_id AND ap.state = 'active' WHERE pf.pin_id = p.pin_id AND (pgagent_wasm.async_admission_facts(pf.admission_id) ->> 'artifact_digest') IS NOT DISTINCT FROM pf.artifact_digest AND (pgagent_wasm.async_admission_facts(pf.admission_id) ->> 'surface_digest') IS NOT DISTINCT FROM pf.surface_digest AND (pgagent_wasm.async_admission_facts(pf.admission_id) ->> 'profile_id') IS NOT DISTINCT FROM 'v29-wasm-async-admission-profile-v1')) AND (pgagent_wasm.async_admission_gate((SELECT pg.admission_id FROM pgagent_wasm.async_child_profile_pins AS pg WHERE pg.pin_id = p.pin_id)) ->> 'status') IS NOT DISTINCT FROM 'admitted') AND ((EXISTS (SELECT 1 FROM pgagent_wasm.async_child_profile_pins AS pf JOIN v29_cordis.wasm_artifact_approvals AS ap ON ap.approval_id = pf.approval_id AND ap.admission_id = pf.admission_id AND ap.state = 'active' WHERE pf.pin_id = c.pin_id AND (pgagent_wasm.async_admission_facts(pf.admission_id) ->> 'artifact_digest') IS NOT DISTINCT FROM pf.artifact_digest AND (pgagent_wasm.async_admission_facts(pf.admission_id) ->> 'surface_digest') IS NOT DISTINCT FROM pf.surface_digest AND (pgagent_wasm.async_admission_facts(pf.admission_id) ->> 'profile_id') IS NOT DISTINCT FROM 'v29-wasm-async-admission-profile-v1')) AND (pgagent_wasm.async_admission_gate((SELECT pg.admission_id FROM pgagent_wasm.async_child_profile_pins AS pg WHERE pg.pin_id = c.pin_id)) ->> 'status') IS NOT DISTINCT FROM 'admitted');
  IF v_count IS DISTINCT FROM 1 THEN
    RAISE EXCEPTION 'async child edge or pin is absent or ambiguous' USING ERRCODE = '55000';
  END IF;
  RETURN QUERY
  SELECT c.artifact_digest, e.edge_id, e.child_pin_id, e.edge_generation
    FROM pgagent_wasm.async_child_edges AS e
    JOIN pgagent_wasm.async_child_profile_pins AS p ON p.pin_id = e.parent_pin_id
    JOIN pgagent_wasm.async_child_profile_pins AS c ON c.pin_id = e.child_pin_id
   WHERE e.parent_pin_id = p_parent_pin_id AND e.handle_id = p_handle_id AND e.op_code = p_op_code
     AND e.operation = 'child.step'
     AND (EXISTS (SELECT 1 FROM pgagent_wasm.async_child_edge_events AS ee WHERE ee.edge_id = e.edge_id AND ee.event_kind = 'open') AND NOT EXISTS (SELECT 1 FROM pgagent_wasm.async_child_edge_events AS ee WHERE ee.edge_id = e.edge_id AND ee.event_kind IN ('close', 'revoke')))
     AND (EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = p.pin_id AND pe.event_kind = 'open') AND NOT EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = p.pin_id AND pe.event_kind IN ('close', 'revoke'))) AND (EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = c.pin_id AND pe.event_kind = 'open') AND NOT EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = c.pin_id AND pe.event_kind IN ('close', 'revoke')))
     AND ((EXISTS (SELECT 1 FROM pgagent_wasm.async_child_profile_pins AS pf JOIN v29_cordis.wasm_artifact_approvals AS ap ON ap.approval_id = pf.approval_id AND ap.admission_id = pf.admission_id AND ap.state = 'active' WHERE pf.pin_id = p.pin_id AND (pgagent_wasm.async_admission_facts(pf.admission_id) ->> 'artifact_digest') IS NOT DISTINCT FROM pf.artifact_digest AND (pgagent_wasm.async_admission_facts(pf.admission_id) ->> 'surface_digest') IS NOT DISTINCT FROM pf.surface_digest AND (pgagent_wasm.async_admission_facts(pf.admission_id) ->> 'profile_id') IS NOT DISTINCT FROM 'v29-wasm-async-admission-profile-v1')) AND (pgagent_wasm.async_admission_gate((SELECT pg.admission_id FROM pgagent_wasm.async_child_profile_pins AS pg WHERE pg.pin_id = p.pin_id)) ->> 'status') IS NOT DISTINCT FROM 'admitted') AND ((EXISTS (SELECT 1 FROM pgagent_wasm.async_child_profile_pins AS pf JOIN v29_cordis.wasm_artifact_approvals AS ap ON ap.approval_id = pf.approval_id AND ap.admission_id = pf.admission_id AND ap.state = 'active' WHERE pf.pin_id = c.pin_id AND (pgagent_wasm.async_admission_facts(pf.admission_id) ->> 'artifact_digest') IS NOT DISTINCT FROM pf.artifact_digest AND (pgagent_wasm.async_admission_facts(pf.admission_id) ->> 'surface_digest') IS NOT DISTINCT FROM pf.surface_digest AND (pgagent_wasm.async_admission_facts(pf.admission_id) ->> 'profile_id') IS NOT DISTINCT FROM 'v29-wasm-async-admission-profile-v1')) AND (pgagent_wasm.async_admission_gate((SELECT pg.admission_id FROM pgagent_wasm.async_child_profile_pins AS pg WHERE pg.pin_id = c.pin_id)) ->> 'status') IS NOT DISTINCT FROM 'admitted');
END;
$fn__async_child_edge_check$;

ALTER FUNCTION pgagent_wasm._async_child_edge_check(p_parent_pin_id uuid, p_handle_id bigint, p_op_code integer) OWNER TO v29_cordis_executor;

REVOKE ALL ON FUNCTION pgagent_wasm._async_child_edge_check(p_parent_pin_id uuid, p_handle_id bigint, p_op_code integer) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION pgagent_wasm._async_child_edge_check(p_parent_pin_id uuid, p_handle_id bigint, p_op_code integer) TO v29_cordis_executor;

CREATE FUNCTION pgagent_wasm._async_child_parent_pin_check(p_admission_id uuid, p_pin_id uuid)
RETURNS boolean
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $fn__async_child_parent_pin_check$
BEGIN
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    RAISE EXCEPTION 'async child operation requires read committed' USING ERRCODE = '55000';
  END IF;
  IF (p_admission_id IS NOT NULL AND p_pin_id IS NOT NULL
       AND ((EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = p_pin_id AND pe.event_kind = 'open') AND NOT EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = p_pin_id AND pe.event_kind IN ('close', 'revoke'))))
       AND (((EXISTS (SELECT 1 FROM pgagent_wasm.async_child_profile_pins AS pf JOIN v29_cordis.wasm_artifact_approvals AS ap ON ap.approval_id = pf.approval_id AND ap.admission_id = pf.admission_id AND ap.state = 'active' WHERE pf.pin_id = p_pin_id AND (pgagent_wasm.async_admission_facts(pf.admission_id) ->> 'artifact_digest') IS NOT DISTINCT FROM pf.artifact_digest AND (pgagent_wasm.async_admission_facts(pf.admission_id) ->> 'surface_digest') IS NOT DISTINCT FROM pf.surface_digest AND (pgagent_wasm.async_admission_facts(pf.admission_id) ->> 'profile_id') IS NOT DISTINCT FROM 'v29-wasm-async-admission-profile-v1')) AND (pgagent_wasm.async_admission_gate((SELECT pg.admission_id FROM pgagent_wasm.async_child_profile_pins AS pg WHERE pg.pin_id = p_pin_id)) ->> 'status') IS NOT DISTINCT FROM 'admitted'))
       AND EXISTS (
         SELECT 1 FROM pgagent_wasm.async_child_profile_pins AS p
          WHERE p.pin_id = p_pin_id AND p.admission_id = p_admission_id
       )) IS NOT TRUE THEN
    RAISE EXCEPTION 'async child root pin is not current' USING ERRCODE = '55000';
  END IF;
  RETURN true;
END;
$fn__async_child_parent_pin_check$;

ALTER FUNCTION pgagent_wasm._async_child_parent_pin_check(p_admission_id uuid, p_pin_id uuid) OWNER TO v29_cordis_executor;

REVOKE ALL ON FUNCTION pgagent_wasm._async_child_parent_pin_check(p_admission_id uuid, p_pin_id uuid) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION pgagent_wasm._async_child_parent_pin_check(p_admission_id uuid, p_pin_id uuid) TO v29_cordis_executor;

CREATE FUNCTION pgagent_wasm._async_child_revalidate(p_child_pin_id uuid, p_edge_id uuid)
RETURNS boolean
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $fn__async_child_revalidate$
BEGIN
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    RAISE EXCEPTION 'async child operation requires read committed' USING ERRCODE = '55000';
  END IF;
  IF (p_child_pin_id IS NOT NULL AND p_edge_id IS NOT NULL
       AND ((EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = p_child_pin_id AND pe.event_kind = 'open') AND NOT EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = p_child_pin_id AND pe.event_kind IN ('close', 'revoke')))) AND (((EXISTS (SELECT 1 FROM pgagent_wasm.async_child_profile_pins AS pf JOIN v29_cordis.wasm_artifact_approvals AS ap ON ap.approval_id = pf.approval_id AND ap.admission_id = pf.admission_id AND ap.state = 'active' WHERE pf.pin_id = p_child_pin_id AND (pgagent_wasm.async_admission_facts(pf.admission_id) ->> 'artifact_digest') IS NOT DISTINCT FROM pf.artifact_digest AND (pgagent_wasm.async_admission_facts(pf.admission_id) ->> 'surface_digest') IS NOT DISTINCT FROM pf.surface_digest AND (pgagent_wasm.async_admission_facts(pf.admission_id) ->> 'profile_id') IS NOT DISTINCT FROM 'v29-wasm-async-admission-profile-v1')) AND (pgagent_wasm.async_admission_gate((SELECT pg.admission_id FROM pgagent_wasm.async_child_profile_pins AS pg WHERE pg.pin_id = p_child_pin_id)) ->> 'status') IS NOT DISTINCT FROM 'admitted'))
       AND EXISTS (
         SELECT 1 FROM pgagent_wasm.async_child_edges AS e
          WHERE e.edge_id = p_edge_id AND e.child_pin_id = p_child_pin_id
            AND (EXISTS (SELECT 1 FROM pgagent_wasm.async_child_edge_events AS ee WHERE ee.edge_id = e.edge_id AND ee.event_kind = 'open') AND NOT EXISTS (SELECT 1 FROM pgagent_wasm.async_child_edge_events AS ee WHERE ee.edge_id = e.edge_id AND ee.event_kind IN ('close', 'revoke'))) AND (EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = e.parent_pin_id AND pe.event_kind = 'open') AND NOT EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = e.parent_pin_id AND pe.event_kind IN ('close', 'revoke')))
            AND ((EXISTS (SELECT 1 FROM pgagent_wasm.async_child_profile_pins AS pf JOIN v29_cordis.wasm_artifact_approvals AS ap ON ap.approval_id = pf.approval_id AND ap.admission_id = pf.admission_id AND ap.state = 'active' WHERE pf.pin_id = e.parent_pin_id AND (pgagent_wasm.async_admission_facts(pf.admission_id) ->> 'artifact_digest') IS NOT DISTINCT FROM pf.artifact_digest AND (pgagent_wasm.async_admission_facts(pf.admission_id) ->> 'surface_digest') IS NOT DISTINCT FROM pf.surface_digest AND (pgagent_wasm.async_admission_facts(pf.admission_id) ->> 'profile_id') IS NOT DISTINCT FROM 'v29-wasm-async-admission-profile-v1')) AND (pgagent_wasm.async_admission_gate((SELECT pg.admission_id FROM pgagent_wasm.async_child_profile_pins AS pg WHERE pg.pin_id = e.parent_pin_id)) ->> 'status') IS NOT DISTINCT FROM 'admitted')
       )) IS NOT TRUE THEN
    RAISE EXCEPTION 'async child pin changed during execution' USING ERRCODE = '55000';
  END IF;
  RETURN true;
END;
$fn__async_child_revalidate$;

ALTER FUNCTION pgagent_wasm._async_child_revalidate(p_child_pin_id uuid, p_edge_id uuid) OWNER TO v29_cordis_executor;

REVOKE ALL ON FUNCTION pgagent_wasm._async_child_revalidate(p_child_pin_id uuid, p_edge_id uuid) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION pgagent_wasm._async_child_revalidate(p_child_pin_id uuid, p_edge_id uuid) TO v29_cordis_executor;

CREATE FUNCTION pgagent_wasm.execute_async_child_step(parent_admission uuid, request bytea)
RETURNS bytea
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
SET row_security = on
AS $fn_execute_async_child_step$
DECLARE
  facts jsonb;
  gate jsonb;
  pin record;
  v_pin_count bigint;
  reply bytea;
  component_len integer;
  input_len integer;
  component bytea;
  admitted_digest text;
  v_started timestamptz := pg_catalog.clock_timestamp();
BEGIN
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    RAISE EXCEPTION 'async child operation requires read committed' USING ERRCODE = '55000';
  END IF;
  IF parent_admission IS NULL OR request IS NULL THEN
    RAISE EXCEPTION 'async execution request is null' USING ERRCODE = '22004';
  END IF;
  IF octet_length(request) < 8 OR octet_length(request) > 131080 THEN
    RAISE EXCEPTION 'async execution request length is out of range' USING ERRCODE = '22023';
  END IF;
  component_len := (get_byte(request, 0) << 24) | (get_byte(request, 1) << 16)
                 | (get_byte(request, 2) << 8) | get_byte(request, 3);
  input_len := (get_byte(request, 4) << 24) | (get_byte(request, 5) << 16)
             | (get_byte(request, 6) << 8) | get_byte(request, 7);
  IF component_len <= 0 OR component_len > 65536 OR input_len < 0 OR input_len > 65536
     OR octet_length(request) <> 8 + component_len + input_len THEN
    RAISE EXCEPTION 'async execution request frame is invalid' USING ERRCODE = '22023';
  END IF;
  facts := pgagent_wasm.async_admission_facts(parent_admission);
  IF (facts ->> 'profile_id') IS DISTINCT FROM 'v29-wasm-async-admission-profile-v1' THEN
    RAISE EXCEPTION 'async child execution requires a qualified root admission' USING ERRCODE = '55000';
  END IF;
  component := substring(request from 9 for component_len);
  admitted_digest := facts ->> 'artifact_digest';
  IF admitted_digest IS NULL OR encode(pg_catalog.sha256(component), 'hex') IS DISTINCT FROM admitted_digest THEN
    RAISE EXCEPTION 'async execution bytes do not match the admitted artifact' USING ERRCODE = '55000';
  END IF;
  gate := pgagent_wasm.async_admission_gate(parent_admission);
  IF (gate ->> 'status') IS DISTINCT FROM 'admitted' THEN
    RAISE EXCEPTION 'async child root qualification binding is not current' USING ERRCODE = '55000';
  END IF;
  SELECT count(*) INTO STRICT v_pin_count
    FROM pgagent_wasm.async_child_profile_pins AS p
   WHERE p.admission_id = parent_admission AND (EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = p.pin_id AND pe.event_kind = 'open') AND NOT EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = p.pin_id AND pe.event_kind IN ('close', 'revoke')));
  IF v_pin_count IS DISTINCT FROM 1 THEN
    RAISE EXCEPTION 'async child execution requires exactly one open profile-v2 pin' USING ERRCODE = '55000';
  END IF;
  SELECT * INTO STRICT pin
    FROM pgagent_wasm.async_child_profile_pins AS p
   WHERE p.admission_id = parent_admission AND (EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = p.pin_id AND pe.event_kind = 'open') AND NOT EXISTS (SELECT 1 FROM pgagent_wasm.async_child_pin_events AS pe WHERE pe.pin_id = p.pin_id AND pe.event_kind IN ('close', 'revoke')));
  IF pin.profile_digest <> '9086a3da9024c8b1a4739c447204555763ba2d4871578b8bc4fd326b4938a1e9' OR pin.op_registry_digest <> '7d18042664abc074742b59125723ac0b3f143aca092199ac688b6d9e12679d18' THEN
    RAISE EXCEPTION 'async child execution profile pin digest mismatch' USING ERRCODE = '55000';
  END IF;
  IF pgagent_wasm._async_child_parent_pin_check(parent_admission, pin.pin_id) IS NOT TRUE THEN
    RAISE EXCEPTION 'async child root pin check failed' USING ERRCODE = '55000';
  END IF;
  IF pg_catalog.clock_timestamp() - v_started >= interval '2 seconds' THEN
    RAISE EXCEPTION 'async child root deadline reached' USING ERRCODE = '57014';
  END IF;
  reply := pgagent_wasm._execute_async_child_step_native(
    convert_to('G9C2', 'UTF8') || pg_catalog.uuid_send(parent_admission) || pg_catalog.uuid_send(pin.pin_id)
    || pg_catalog.sha256(pg_catalog.convert_to(gate::text, 'UTF8')) || pg_catalog.uuid_send(pg_catalog.gen_random_uuid())
    || request);
  IF pg_catalog.clock_timestamp() - v_started >= interval '2 seconds' THEN
    RAISE EXCEPTION 'async child root deadline reached' USING ERRCODE = '57014';
  END IF;
  IF pgagent_wasm.async_admission_gate(parent_admission) IS DISTINCT FROM gate
     OR pgagent_wasm._async_child_parent_pin_check(parent_admission, pin.pin_id) IS NOT TRUE THEN
    RAISE EXCEPTION 'async child root qualification binding changed before return' USING ERRCODE = '55000';
  END IF;
  RETURN reply;
END;
$fn_execute_async_child_step$;

ALTER FUNCTION pgagent_wasm.execute_async_child_step(parent_admission uuid, request bytea) OWNER TO v29_cordis_executor;

REVOKE ALL ON FUNCTION pgagent_wasm.execute_async_child_step(parent_admission uuid, request bytea) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_async_child_step(parent_admission uuid, request bytea) TO v29_wasm_executor;

CREATE FUNCTION pgagent_wasm.run_async_vector_probe(admission_id uuid, probe_kind integer, grain integer, request bytea)
RETURNS bytea
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
SET row_security = on
AS $fn_run_async_vector_probe$
DECLARE
  packed bytea;
BEGIN
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    RAISE EXCEPTION 'async child operation requires read committed' USING ERRCODE = '55000';
  END IF;
  IF session_user IS DISTINCT FROM 'v29_g9_qual_diag'
     OR NOT pg_has_role(session_user, 'v29_wasm_executor', 'USAGE') THEN
    RAISE EXCEPTION 'async vector probes require qualification principal' USING ERRCODE = '42501';
  END IF;
  IF admission_id IS NULL OR probe_kind IS NULL OR probe_kind NOT IN (1, 2, 3, 4, 5, 6, 7)
     OR grain IS NULL OR request IS NULL
     OR (probe_kind IN (3, 7) AND (grain < 1 OR grain > 4096)) OR (probe_kind NOT IN (3, 7) AND grain <> 0) THEN
    RAISE EXCEPTION 'invalid async vector probe parameters' USING ERRCODE = '22023';
  END IF;
  IF octet_length(request) < 8 OR octet_length(request) > 131080 THEN
    RAISE EXCEPTION 'async vector probe request length invalid' USING ERRCODE = '22023';
  END IF;
  packed := convert_to('G9V3', 'UTF8') || pg_catalog.uuid_send(admission_id)
         || pg_catalog.int4send(probe_kind) || pg_catalog.int4send(grain) || request;
  RETURN pgagent_wasm._execute_async_vector_probe_native(packed);
END;
$fn_run_async_vector_probe$;

ALTER FUNCTION pgagent_wasm.run_async_vector_probe(admission_id uuid, probe_kind integer, grain integer, request bytea) OWNER TO v29_cordis_executor;

REVOKE ALL ON FUNCTION pgagent_wasm.run_async_vector_probe(admission_id uuid, probe_kind integer, grain integer, request bytea) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION pgagent_wasm.run_async_vector_probe(admission_id uuid, probe_kind integer, grain integer, request bytea) TO v29_wasm_executor;
-- v29-migration-step-end: 0036_wasm_async_child
