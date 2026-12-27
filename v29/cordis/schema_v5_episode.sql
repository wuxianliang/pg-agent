-- v29-migration-step: 0019_cordis_episode_snapshots
--
-- G5H H3-01: additive episode snapshot storage, revision CAS and read path.
-- The snapshot is authoritative byte storage (bytea) with its own revision,
-- digest and stable snapshot_binding_digest.  It never reuses committed_view,
-- iterator or any jsonb column as a stand-in for bytes.  This step installs
-- exactly one table and one narrow SECURITY DEFINER CAS/read entrypoint; it
-- creates no trigger, index, role, schema, allocator or general DML surface.

CREATE TABLE v29_cordis.episode_snapshots (
  episode_id uuid NOT NULL,
  fiber_id uuid NOT NULL,
  episode_epoch integer NOT NULL,
  snapshot_binding_digest text NOT NULL,
  revision bigint NOT NULL,
  state_bytes bytea NOT NULL,
  state_digest text NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT episode_snapshots_pkey PRIMARY KEY (episode_id),
  CONSTRAINT episode_snapshots_episode_fk FOREIGN KEY (episode_id)
    REFERENCES v29_cordis.episodes (episode_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT episode_snapshots_episode_fiber_fk FOREIGN KEY (fiber_id, episode_id)
    REFERENCES v29_cordis.episodes (fiber_id, episode_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT episode_snapshots_episode_epoch_fk FOREIGN KEY (fiber_id, episode_epoch)
    REFERENCES v29_cordis.episodes (fiber_id, epoch)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT episode_snapshots_episode_epoch_nonnegative CHECK (episode_epoch >= 0),
  CONSTRAINT episode_snapshots_binding_digest_sha256_hex CHECK (snapshot_binding_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT episode_snapshots_revision_nonnegative CHECK (revision >= 0),
  CONSTRAINT episode_snapshots_state_bytes_limit CHECK (octet_length(state_bytes) <= 65536),
  CONSTRAINT episode_snapshots_state_digest_sha256_hex CHECK (state_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT episode_snapshots_state_digest_matches_bytes CHECK (
    state_digest = encode(
      sha256(convert_to('v29.harness.state.v1','UTF8') || '\x00'::bytea || state_bytes),
      'hex'
    )
  )
);
ALTER TABLE v29_cordis.episode_snapshots OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.episode_snapshots IS 'G5H H3-01 episode Harness snapshot. One current snapshot per episode; revision is the CAS authority and state_bytes is authoritative byte storage, not jsonb.';
COMMENT ON COLUMN v29_cordis.episode_snapshots.snapshot_binding_digest IS 'Stable snapshot identity digest (domain v29.harness.snapshot-binding.v1). It is not the attempt/fence binding_digest.';
COMMENT ON COLUMN v29_cordis.episode_snapshots.revision IS 'CAS revision. Absent row means no snapshot; the first CAS with expected_revision 0 inserts revision 1 and every success increments by exactly one.';
COMMENT ON COLUMN v29_cordis.episode_snapshots.state_bytes IS 'Authoritative snapshot bytes (0..65,536 octets). Empty bytes are distinct from an absent snapshot row.';
COMMENT ON COLUMN v29_cordis.episode_snapshots.state_digest IS 'SHA-256 of domain prefix v29.harness.state.v1 + NUL + state_bytes.';

CREATE FUNCTION v29_cordis.harness_episode_snapshot_cas(request bytea) RETURNS bytea
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE
  req jsonb;
  v_operation text;
  v_episode_id uuid;
  v_episode v29_cordis.episodes%ROWTYPE;
  v_snapshot v29_cordis.episode_snapshots%ROWTYPE;
  v_has_snapshot boolean := false;
  v_expected_revision bigint;
  v_binding_digest text;
  v_state_digest text;
  v_state_bytes bytea;
  v_computed_digest text;
  v_current_revision bigint := 0;
  v_current_digest text;
  v_new_revision bigint;
BEGIN
  IF request IS NULL OR octet_length(request)=0 OR octet_length(request)>1048576 THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'revision',NULL,'state_digest',NULL,'reason','invalid_request'));
  END IF;
  BEGIN
    req := convert_from(request,'UTF8')::jsonb;
  EXCEPTION WHEN others THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'revision',NULL,'state_digest',NULL,'reason','invalid_request'));
  END;
  IF jsonb_typeof(req)<>'object'
   OR convert_to(v29_cordis.canonical_json(req),'UTF8')<>request
  THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'revision',NULL,'state_digest',NULL,'reason','invalid_request'));
  END IF;
  IF NOT v29_cordis.json_text(req->'operation')
   OR (req->>'operation') NOT IN ('compare_and_set','read')
  THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'revision',NULL,'state_digest',NULL,'reason','invalid_request'));
  END IF;
  v_operation := req->>'operation';
  IF v_operation='read' THEN
    IF NOT coalesce(v29_cordis.exact_keys(req,ARRAY['v','operation','episode_id']),false) THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'revision',NULL,'state_digest',NULL,'reason','invalid_request'));
    END IF;
  ELSE
    IF NOT coalesce(v29_cordis.exact_keys(req,ARRAY['v','operation','episode_id','fiber_id',
      'episode_epoch','snapshot_binding_digest','expected_revision','state_bytes','state_digest']),false)
    THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'revision',NULL,'state_digest',NULL,'reason','invalid_request'));
    END IF;
  END IF;
  IF req->'v'<>'1'::jsonb
   OR NOT v29_cordis.json_uuid(req->'episode_id')
   OR (req->>'episode_id')<>lower(req->>'episode_id')
  THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'revision',NULL,'state_digest',NULL,'reason','invalid_request'));
  END IF;
  v_episode_id := (req->>'episode_id')::uuid;
  IF v_operation='compare_and_set' THEN
    IF NOT v29_cordis.json_uuid(req->'fiber_id')
     OR (req->>'fiber_id')<>lower(req->>'fiber_id')
     OR NOT v29_cordis.json_int(req->'episode_epoch',0,2147483647)
     OR NOT v29_cordis.json_hex64(req->'snapshot_binding_digest')
     OR NOT v29_cordis.json_int(req->'expected_revision',0,9223372036854775807)
     OR jsonb_typeof(req->'state_bytes')<>'string'
     OR NOT v29_cordis.json_hex64(req->'state_digest')
    THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'revision',NULL,'state_digest',NULL,'reason','invalid_request'));
    END IF;
    v_binding_digest := req->>'snapshot_binding_digest';
    v_expected_revision := (req->>'expected_revision')::bigint;
    v_state_digest := req->>'state_digest';
    BEGIN
      v_state_bytes := decode(req->>'state_bytes','base64');
    EXCEPTION WHEN others THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'revision',NULL,'state_digest',NULL,'reason','invalid_request'));
    END;
    IF replace(encode(v_state_bytes,'base64'),E'\n','')<>req->>'state_bytes' THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'revision',NULL,'state_digest',NULL,'reason','invalid_request'));
    END IF;
    IF octet_length(v_state_bytes)>65536 THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'revision',NULL,'state_digest',NULL,'reason','state_too_large'));
    END IF;
    v_computed_digest := encode(
      sha256(convert_to('v29.harness.state.v1','UTF8') || '\x00'::bytea || v_state_bytes),
      'hex'
    );
    IF v_computed_digest<>v_state_digest THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'revision',NULL,'state_digest',NULL,'reason','digest_mismatch'));
    END IF;
  END IF;

  IF v_operation='compare_and_set' THEN
    SELECT * INTO v_episode FROM v29_cordis.episodes e
     WHERE e.episode_id=v_episode_id FOR UPDATE;
    IF NOT FOUND THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','not_found',
       'revision',NULL,'state_digest',NULL,'reason','episode_not_found'));
    END IF;
    IF v_episode.state='closed' THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'revision',NULL,'state_digest',NULL,'reason','episode_closed'));
    END IF;
    IF v_episode.fiber_id<>(req->>'fiber_id')::uuid
     OR v_episode.epoch<>(req->>'episode_epoch')::integer
    THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'revision',NULL,'state_digest',NULL,'reason','binding_mismatch'));
    END IF;
    SELECT * INTO v_snapshot FROM v29_cordis.episode_snapshots s
     WHERE s.episode_id=v_episode_id FOR UPDATE;
    v_has_snapshot := FOUND;
    IF v_has_snapshot THEN
      IF v_snapshot.fiber_id<>(req->>'fiber_id')::uuid
       OR v_snapshot.episode_epoch<>(req->>'episode_epoch')::integer
       OR v_snapshot.snapshot_binding_digest<>v_binding_digest
      THEN
        RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
         'revision',NULL,'state_digest',NULL,'reason','binding_mismatch'));
      END IF;
      v_current_revision := v_snapshot.revision;
      v_current_digest := v_snapshot.state_digest;
    ELSE
      v_current_revision := 0;
      v_current_digest := NULL;
    END IF;
    IF v_current_revision<>v_expected_revision THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','conflict',
       'revision',v_current_revision,'state_digest',v_current_digest,'reason','revision_conflict'));
    END IF;
    IF v_current_revision>=9223372036854775807 THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'revision',NULL,'state_digest',NULL,'reason','revision_overflow'));
    END IF;
    v_new_revision := v_current_revision+1;
    IF v_has_snapshot THEN
      UPDATE v29_cordis.episode_snapshots s
       SET revision=v_new_revision,state_bytes=v_state_bytes,state_digest=v_state_digest,
           updated_at=now()
       WHERE s.episode_id=v_episode_id;
    ELSE
      INSERT INTO v29_cordis.episode_snapshots
        (episode_id,fiber_id,episode_epoch,snapshot_binding_digest,revision,
         state_bytes,state_digest,updated_at)
      VALUES
        (v_episode_id,v_episode.fiber_id,v_episode.epoch,v_binding_digest,v_new_revision,
         v_state_bytes,v_state_digest,now());
    END IF;
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','ok',
     'revision',v_new_revision,'state_digest',v_state_digest,'reason',NULL));
  ELSE
    SELECT * INTO v_snapshot FROM v29_cordis.episode_snapshots s
     WHERE s.episode_id=v_episode_id;
    IF NOT FOUND THEN
      SELECT * INTO v_episode FROM v29_cordis.episodes e
       WHERE e.episode_id=v_episode_id;
      IF NOT FOUND THEN
        RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','not_found',
         'revision',NULL,'state_digest',NULL,'reason','episode_not_found'));
      END IF;
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','not_found',
       'revision',NULL,'state_digest',NULL,'reason','snapshot_not_found'));
    END IF;
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','ok',
     'revision',v_snapshot.revision,'state_digest',v_snapshot.state_digest,'reason',NULL));
  END IF;
END $$;
ALTER FUNCTION v29_cordis.harness_episode_snapshot_cas(bytea) OWNER TO v29_cordis_executor;
REVOKE ALL ON FUNCTION v29_cordis.harness_episode_snapshot_cas(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.harness_episode_snapshot_cas(bytea) TO v29_runtime;
COMMENT ON FUNCTION v29_cordis.harness_episode_snapshot_cas(bytea) IS 'G5H H3-01 episode snapshot CAS and read path. compare_and_set locks the episode and snapshot rows, requires a non-closed episode, matching fiber/epoch/binding, and revision == expected_revision; success increments revision by exactly one. read returns the authoritative revision and state digest without writing. The first expected_revision 0 inserts revision 1.';
-- v29-migration-step-end: 0019_cordis_episode_snapshots
