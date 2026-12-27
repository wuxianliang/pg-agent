-- v29-migration-step: 0021_cordis_harness_event_bindings
-- V29 G5H WP2a: durable Harness event bindings (migration 21).
--
-- The Harness event payload already carries the authoritative attempt, effect
-- and fence identity.  This step persists that identity next to the event's
-- global_seq so inverse/teardown readers can recover it without synthesizing a
-- binding.  It is additive: no earlier migration is edited and no history is
-- backfilled.

CREATE TABLE v29_cordis.harness_event_bindings (
  global_seq bigint NOT NULL,
  harness_attempt_id uuid NOT NULL,
  effect_id uuid NOT NULL,
  fence bigint NOT NULL,
  binding_digest text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT harness_event_bindings_pkey PRIMARY KEY (global_seq),
  CONSTRAINT harness_event_bindings_event_fk FOREIGN KEY (global_seq)
    REFERENCES v29_cordis.events (global_seq)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT harness_event_bindings_fence_nonnegative CHECK (fence >= 0),
  CONSTRAINT harness_event_bindings_digest_sha256_hex CHECK (binding_digest ~ '^[0-9a-f]{64}$')
);

ALTER TABLE v29_cordis.harness_event_bindings OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.harness_event_bindings IS 'Durable attempt/effect/fence binding for one Harness event global_seq. Written only through harness_bind_event; no direct DML grant.';

CREATE FUNCTION v29_cordis.harness_bind_event(request bytea)
RETURNS bytea LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
#variable_conflict use_variable
DECLARE
  doc jsonb;
  v_seq bigint;
  v_attempt uuid;
  v_effect uuid;
  v_fence bigint;
  v_digest text;
  ev v29_cordis.events%ROWTYPE;
  existing v29_cordis.harness_event_bindings%ROWTYPE;
BEGIN
  IF request IS NULL OR octet_length(request) = 0 OR octet_length(request) > 65536 THEN
    RETURN convert_to('{"binding_digest":null,"disposition":"refused","reason":"invalid_request","v":1}', 'UTF8');
  END IF;
  BEGIN
    doc := convert_from(request, 'UTF8')::jsonb;
  EXCEPTION WHEN others THEN
    RETURN convert_to('{"binding_digest":null,"disposition":"refused","reason":"invalid_request","v":1}', 'UTF8');
  END;
  IF jsonb_typeof(doc) <> 'object'
     OR NOT coalesce(v29_cordis.exact_keys(doc, ARRAY['v','global_seq','harness_attempt_id','effect_id','fence','binding_digest']), false)
     OR doc->'v' <> '1'::jsonb THEN
    RETURN convert_to('{"binding_digest":null,"disposition":"refused","reason":"invalid_request","v":1}', 'UTF8');
  END IF;
  IF NOT v29_cordis.json_text(doc->'binding_digest')
     OR (doc->>'binding_digest') !~ '^[0-9a-f]{64}$'
     OR jsonb_typeof(doc->'global_seq') <> 'number'
     OR jsonb_typeof(doc->'fence') <> 'number'
     OR jsonb_typeof(doc->'harness_attempt_id') <> 'string'
     OR jsonb_typeof(doc->'effect_id') <> 'string' THEN
    RETURN convert_to('{"binding_digest":null,"disposition":"refused","reason":"invalid_request","v":1}', 'UTF8');
  END IF;
  v_seq := (doc->>'global_seq')::bigint;
  v_fence := (doc->>'fence')::bigint;
  v_digest := doc->>'binding_digest';
  BEGIN
    v_attempt := (doc->>'harness_attempt_id')::uuid;
    v_effect := (doc->>'effect_id')::uuid;
  EXCEPTION WHEN others THEN
    RETURN convert_to('{"binding_digest":null,"disposition":"refused","reason":"invalid_request","v":1}', 'UTF8');
  END;

  SELECT * INTO ev FROM v29_cordis.events e WHERE e.global_seq = v_seq FOR SHARE;
  IF NOT FOUND OR ev.entity_type <> 'harness_attempt' THEN
    RETURN convert_to('{"binding_digest":null,"disposition":"refused","reason":"event_not_found","v":1}', 'UTF8');
  END IF;
  IF ev.entity_id <> v_attempt
     OR ev.payload->>'harness_attempt_id' IS DISTINCT FROM v_attempt::text
     OR ev.payload->>'effect_id' IS DISTINCT FROM v_effect::text
     OR (ev.payload->>'fence')::bigint IS DISTINCT FROM v_fence THEN
    RETURN convert_to('{"binding_digest":null,"disposition":"refused","reason":"identity_mismatch","v":1}', 'UTF8');
  END IF;

  SELECT * INTO existing FROM v29_cordis.harness_event_bindings b WHERE b.global_seq = v_seq FOR UPDATE;
  IF FOUND THEN
    IF existing.binding_digest = v_digest
       AND existing.harness_attempt_id = v_attempt
       AND existing.effect_id = v_effect
       AND existing.fence = v_fence THEN
      RETURN convert_to(jsonb_build_object('v',1,'disposition','replay','binding_digest',v_digest,'reason',null)::text, 'UTF8');
    END IF;
    RETURN convert_to('{"binding_digest":null,"disposition":"conflict","reason":"binding_conflict","v":1}', 'UTF8');
  END IF;

  INSERT INTO v29_cordis.harness_event_bindings
    (global_seq, harness_attempt_id, effect_id, fence, binding_digest)
  VALUES (v_seq, v_attempt, v_effect, v_fence, v_digest);

  RETURN convert_to(jsonb_build_object('v',1,'disposition','committed','binding_digest',v_digest,'reason',null)::text, 'UTF8');
END $$;

ALTER FUNCTION v29_cordis.harness_bind_event(bytea) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.harness_bind_event(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.harness_bind_event(bytea) TO v29_runtime;

CREATE FUNCTION v29_cordis.harness_read_binding(global_seq bigint)
RETURNS bytea LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
#variable_conflict use_variable
DECLARE
  b v29_cordis.harness_event_bindings%ROWTYPE;
BEGIN
  SELECT * INTO b FROM v29_cordis.harness_event_bindings x WHERE x.global_seq = global_seq;
  IF NOT FOUND THEN
    RETURN convert_to('{"binding_digest":null,"effect_id":null,"fence":null,"found":false,"harness_attempt_id":null,"v":1}', 'UTF8');
  END IF;
  RETURN convert_to(jsonb_build_object(
    'v', 1, 'found', true,
    'global_seq', b.global_seq,
    'harness_attempt_id', b.harness_attempt_id::text,
    'effect_id', b.effect_id::text,
    'fence', b.fence,
    'binding_digest', b.binding_digest)::text, 'UTF8');
END $$;

ALTER FUNCTION v29_cordis.harness_read_binding(bigint) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.harness_read_binding(bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.harness_read_binding(bigint) TO v29_runtime;

REVOKE ALL ON TABLE v29_cordis.harness_event_bindings FROM PUBLIC;
-- v29-migration-step-end: 0021_cordis_harness_event_bindings
