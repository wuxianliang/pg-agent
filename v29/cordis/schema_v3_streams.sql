-- v29-migration-step: 0017_cordis_durable_run_streams
--
-- G8-S WP1/WP2: additive durable run stream schema contract.  This step installs
-- the stream projection tables, the six Harness stream-kind registry rows, the
-- run_stream_closed marker validator, the minimal seal_run_stream helper, and
-- the internal run_stream_append producer CAS/append seam.  Cursor/read
-- projection, the terminal trigger, and durable text byte storage are
-- deliberately not implemented by this step.

CREATE TABLE v29_cordis.run_stream_event_kinds (
  kind text NOT NULL,
  schema_id text NOT NULL,
  validator_version integer NOT NULL DEFAULT 1,
  enabled boolean NOT NULL DEFAULT true,
  CONSTRAINT run_stream_event_kinds_pkey PRIMARY KEY (kind),
  CONSTRAINT run_stream_event_kinds_kind_nonempty CHECK (kind ~ '[^[:space:]]'),
  CONSTRAINT run_stream_event_kinds_schema_id_nonempty CHECK (schema_id ~ '[^[:space:]]'),
  CONSTRAINT run_stream_event_kinds_validator_version_positive CHECK (validator_version >= 1)
);
ALTER TABLE v29_cordis.run_stream_event_kinds OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.run_stream_event_kinds IS 'G8-S stream kind registry. The six Harness stream schemas are registered here; registry membership is not a publish authorization.';
COMMENT ON COLUMN v29_cordis.run_stream_event_kinds.schema_id IS 'Schema identifier frozen by the G5H/G8-S interface addendum six-kind mapping.';

INSERT INTO v29_cordis.run_stream_event_kinds (kind, schema_id, validator_version, enabled) VALUES
  ('harness.prepared', 'v29-harness-prepared-v1', 1, true),
  ('harness.dispatched', 'v29-harness-dispatched-v1', 1, true),
  ('harness.settled', 'v29-harness-settled-v1', 1, true),
  ('harness.unknown', 'v29-harness-unknown-v1', 1, true),
  ('harness.inverse', 'v29-harness-inverse-v1', 1, true),
  ('harness.teardown', 'v29-harness-teardown-v1', 1, true);

CREATE TABLE v29_cordis.run_stream_entries (
  global_seq bigint NOT NULL,
  run_id uuid NOT NULL,
  stream_id text NOT NULL,
  producer_id text NOT NULL,
  producer_seq bigint NOT NULL,
  kind text NOT NULL,
  payload_ref text,
  payload_digest text NOT NULL,
  byte_length integer NOT NULL,
  retention_class text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT run_stream_entries_pkey PRIMARY KEY (global_seq),
  CONSTRAINT run_stream_entries_event_fk FOREIGN KEY (global_seq)
    REFERENCES v29_cordis.events (global_seq)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT run_stream_entries_kind_fk FOREIGN KEY (kind)
    REFERENCES v29_cordis.run_stream_event_kinds (kind)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT run_stream_entries_dedupe_unique UNIQUE (run_id, stream_id, producer_id, producer_seq),
  CONSTRAINT run_stream_entries_stream_id_nonempty CHECK (stream_id ~ '[^[:space:]]'),
  CONSTRAINT run_stream_entries_producer_id_nonempty CHECK (producer_id ~ '[^[:space:]]'),
  CONSTRAINT run_stream_entries_producer_seq_positive CHECK (producer_seq >= 1),
  CONSTRAINT run_stream_entries_payload_digest_sha256_hex CHECK (payload_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT run_stream_entries_byte_length_nonnegative CHECK (byte_length >= 0),
  CONSTRAINT run_stream_entries_retention_class_nonempty CHECK (retention_class ~ '[^[:space:]]'),
  CONSTRAINT run_stream_entries_payload_ref_nonempty CHECK (payload_ref IS NULL OR payload_ref ~ '[^[:space:]]')
);
ALTER TABLE v29_cordis.run_stream_entries OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.run_stream_entries IS 'G8-S stream projection index. global_seq is the same allocator sequence as v29_cordis.events; entries are a derived projection, not a second event authority.';
COMMENT ON COLUMN v29_cordis.run_stream_entries.payload_ref IS 'Optional durable payload reference. Control payload content authority remains the referenced event payload.';
CREATE INDEX run_stream_entries_run_global_idx ON v29_cordis.run_stream_entries (run_id, global_seq);
CREATE INDEX run_stream_entries_stream_global_idx ON v29_cordis.run_stream_entries (run_id, stream_id, global_seq);

CREATE TABLE v29_cordis.run_stream_producers (
  run_id uuid NOT NULL,
  stream_id text NOT NULL,
  producer_id text NOT NULL,
  identity_kind text NOT NULL,
  identity_id text NOT NULL,
  next_seq bigint NOT NULL,
  last_payload_digest text,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT run_stream_producers_pkey PRIMARY KEY (run_id, stream_id, producer_id),
  CONSTRAINT run_stream_producers_stream_id_nonempty CHECK (stream_id ~ '[^[:space:]]'),
  CONSTRAINT run_stream_producers_producer_id_nonempty CHECK (producer_id ~ '[^[:space:]]'),
  CONSTRAINT run_stream_producers_identity_kind_nonempty CHECK (identity_kind ~ '[^[:space:]]'),
  CONSTRAINT run_stream_producers_identity_id_nonempty CHECK (identity_id ~ '[^[:space:]]'),
  CONSTRAINT run_stream_producers_next_seq_positive CHECK (next_seq >= 1),
  CONSTRAINT run_stream_producers_last_digest_sha256_hex CHECK (last_payload_digest IS NULL OR last_payload_digest ~ '^[0-9a-f]{64}$')
);
ALTER TABLE v29_cordis.run_stream_producers OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.run_stream_producers IS 'G8-S producer dedupe watermark. The table stores producer identity and the next accepted producer_seq; it is not a second event log.';

CREATE TABLE v29_cordis.run_stream_state (
  run_id uuid NOT NULL,
  principal_id text NOT NULL,
  session_id uuid NOT NULL,
  binding_generation bigint NOT NULL,
  closed boolean NOT NULL DEFAULT false,
  terminal_global_seq bigint,
  created_at timestamptz NOT NULL DEFAULT now(),
  closed_at timestamptz,
  CONSTRAINT run_stream_state_pkey PRIMARY KEY (run_id),
  CONSTRAINT run_stream_state_principal_nonempty CHECK (principal_id ~ '[^[:space:]]'),
  CONSTRAINT run_stream_state_binding_generation_positive CHECK (binding_generation >= 1),
  CONSTRAINT run_stream_state_terminal_global_seq_positive CHECK (terminal_global_seq IS NULL OR terminal_global_seq >= 1),
  CONSTRAINT run_stream_state_closed_terminal_pair CHECK ((closed = false AND terminal_global_seq IS NULL) OR (closed = true AND terminal_global_seq IS NOT NULL)),
  CONSTRAINT run_stream_state_closed_time_pair CHECK ((closed = false AND closed_at IS NULL) OR (closed = true AND closed_at IS NOT NULL))
);
ALTER TABLE v29_cordis.run_stream_state OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.run_stream_state IS 'G8-S stream incarnation state and terminal fence. Historical run authorization uses the recorded principal, session, and binding generation.';
COMMENT ON COLUMN v29_cordis.run_stream_state.terminal_global_seq IS 'Final stream high watermark allocated for the run_stream_closed marker event.';

CREATE TABLE v29_cordis.run_stream_payloads (
  payload_ref text NOT NULL,
  cas_digest text NOT NULL,
  cas_offset bigint NOT NULL,
  byte_length integer NOT NULL,
  visibility text NOT NULL,
  retention_class text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT run_stream_payloads_pkey PRIMARY KEY (payload_ref),
  CONSTRAINT run_stream_payloads_ref_nonempty CHECK (payload_ref ~ '[^[:space:]]'),
  CONSTRAINT run_stream_payloads_cas_digest_sha256_hex CHECK (cas_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT run_stream_payloads_cas_offset_nonnegative CHECK (cas_offset >= 0),
  CONSTRAINT run_stream_payloads_byte_length_nonnegative CHECK (byte_length >= 0),
  CONSTRAINT run_stream_payloads_visibility_nonempty CHECK (visibility ~ '[^[:space:]]'),
  CONSTRAINT run_stream_payloads_retention_class_nonempty CHECK (retention_class ~ '[^[:space:]]')
);
ALTER TABLE v29_cordis.run_stream_payloads OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.run_stream_payloads IS 'G8-S durable payload index. Immutable bytes live in the content-addressed store; this table is an index, not a second CAS root.';
CREATE INDEX run_stream_payloads_digest_idx ON v29_cordis.run_stream_payloads (cas_digest);

CREATE TABLE v29_cordis.run_stream_retention (
  run_id uuid NOT NULL,
  stream_id text NOT NULL,
  retention_class text NOT NULL,
  earliest_global_seq bigint,
  latest_global_seq bigint,
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT run_stream_retention_pkey PRIMARY KEY (run_id, stream_id, retention_class),
  CONSTRAINT run_stream_retention_stream_id_nonempty CHECK (stream_id ~ '[^[:space:]]'),
  CONSTRAINT run_stream_retention_class_nonempty CHECK (retention_class ~ '[^[:space:]]'),
  CONSTRAINT run_stream_retention_earliest_positive CHECK (earliest_global_seq IS NULL OR earliest_global_seq >= 1),
  CONSTRAINT run_stream_retention_latest_positive CHECK (latest_global_seq IS NULL OR latest_global_seq >= 1),
  CONSTRAINT run_stream_retention_window_order CHECK (earliest_global_seq IS NULL OR latest_global_seq IS NULL OR earliest_global_seq <= latest_global_seq)
);
ALTER TABLE v29_cordis.run_stream_retention OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.run_stream_retention IS 'G8-S retained-stream watermark. A missing row means no retained data; nullable bounds allow a recorded class with no admitted window. Deletion stays disabled until the retention contract is frozen.';

CREATE FUNCTION v29_cordis.run_stream_closed_payload_valid(p_payload jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce(
  jsonb_typeof(p_payload)='object'
  AND coalesce(v29_cordis.exact_keys(p_payload,ARRAY['v','run_id','terminal_global_seq']),false)
  AND p_payload->'v'='1'::jsonb
  AND v29_cordis.json_uuid(p_payload->'run_id')
  AND v29_cordis.json_int(p_payload->'terminal_global_seq',1,9223372036854775807),
  false)
$$;
ALTER FUNCTION v29_cordis.run_stream_closed_payload_valid(jsonb) OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.run_stream_closed_payload_valid(jsonb) IS 'Validator for the run_stream_closed marker payload. The marker is event-only and is not a stream entry kind.';
REVOKE ALL ON FUNCTION v29_cordis.run_stream_closed_payload_valid(jsonb) FROM PUBLIC;

CREATE FUNCTION v29_cordis.run_stream_is_sealed(p_run_id uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce((SELECT s.closed FROM v29_cordis.run_stream_state s WHERE s.run_id=p_run_id), false)
$$;
ALTER FUNCTION v29_cordis.run_stream_is_sealed(uuid) OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.run_stream_is_sealed(uuid) IS 'Returns whether the run stream incarnation exists and is sealed. A run without a stream state is not sealed.';
REVOKE ALL ON FUNCTION v29_cordis.run_stream_is_sealed(uuid) FROM PUBLIC;

CREATE FUNCTION v29_cordis.seal_run_stream(p_run_id uuid) RETURNS bigint
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE
  v_run v29_cordis.runs%ROWTYPE;
  v_state v29_cordis.run_stream_state%ROWTYPE;
  v_global_seq bigint;
  v_entity_seq bigint;
  v_rows integer;
  v_payload jsonb;
  v_digest text;
BEGIN
  IF p_run_id IS NULL THEN
    RETURN NULL;
  END IF;
  SELECT * INTO v_run FROM v29_cordis.runs r WHERE r.run_id=p_run_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN NULL;
  END IF;
  SELECT * INTO v_state FROM v29_cordis.run_stream_state s WHERE s.run_id=p_run_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN NULL;
  END IF;
  IF v_state.closed THEN
    RETURN v_state.terminal_global_seq;
  END IF;
  IF v_run.status NOT IN ('terminal_success','terminal_failure','terminal_cancelled','terminal_blocked') THEN
    RETURN NULL;
  END IF;
  UPDATE v29_cordis.event_allocator SET next_global_seq=next_global_seq+1
   WHERE singleton=true RETURNING next_global_seq-1 INTO v_global_seq;
  GET DIAGNOSTICS v_rows=ROW_COUNT;
  IF v_rows<>1 OR v_global_seq IS NULL THEN
    RAISE EXCEPTION 'event allocator state' USING ERRCODE='23514';
  END IF;
  SELECT coalesce(max(e.entity_seq),0)+1 INTO v_entity_seq FROM v29_cordis.events e
   WHERE e.entity_type='run' AND e.entity_id=p_run_id;
  v_payload:=jsonb_build_object('v',1,'run_id',to_jsonb(p_run_id),
   'terminal_global_seq',v_global_seq);
  IF NOT v29_cordis.run_stream_closed_payload_valid(v_payload) THEN
    RAISE EXCEPTION 'run_stream_closed payload invalid' USING ERRCODE='23514';
  END IF;
  v_digest:=encode(sha256(convert_to(v29_cordis.canonical_json(v_payload),'UTF8')),'hex');
  INSERT INTO v29_cordis.events(event_id,global_seq,effect_id,entity_type,entity_id,
   entity_seq,event_kind,payload,payload_digest)
  VALUES(gen_random_uuid(),v_global_seq,NULL,'run',p_run_id,v_entity_seq,
   'run_stream_closed',v_payload,v_digest);
  UPDATE v29_cordis.run_stream_state SET terminal_global_seq=v_global_seq,closed=true,
   closed_at=clock_timestamp() WHERE run_id=p_run_id AND closed=false;
  GET DIAGNOSTICS v_rows=ROW_COUNT;
  IF v_rows<>1 THEN
    RAISE EXCEPTION 'run_stream_state seal conflict' USING ERRCODE='23514';
  END IF;
  RETURN v_global_seq;
END $$;
ALTER FUNCTION v29_cordis.seal_run_stream(uuid) OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.seal_run_stream(uuid) IS 'Minimal terminal seal helper. It seals only an existing stream state for a run in the four frozen terminal statuses, allocates one run_stream_closed marker global_seq, and is idempotent. It does not create a stream state or attach a terminal trigger.';
REVOKE ALL ON FUNCTION v29_cordis.seal_run_stream(uuid) FROM PUBLIC;

CREATE FUNCTION v29_cordis.run_stream_append(request bytea) RETURNS bytea
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE
  req jsonb;
  v_run_id uuid;
  v_stream_id text;
  v_producer_id text;
  v_producer_seq bigint;
  v_kind text;
  v_payload_digest text;
  v_payload_ref text;
  v_byte_length integer;
  v_identity_kind text;
  v_identity_id text;
  v_entity_type text;
  v_entity_id uuid;
  v_run v29_cordis.runs%ROWTYPE;
  v_producer v29_cordis.run_stream_producers%ROWTYPE;
  v_producer_found boolean := false;
  v_state v29_cordis.run_stream_state%ROWTYPE;
  v_entry v29_cordis.run_stream_entries%ROWTYPE;
  v_event_id uuid;
  v_global_seq bigint;
  v_entity_seq bigint;
  v_rows integer;
  v_allocator_rows integer;
  v_allocator_table_rows integer;
  v_event_digest text;
BEGIN
  IF request IS NULL OR octet_length(request)=0 OR octet_length(request)>1048576 THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'global_seq',NULL,'entry_id',NULL,'reason','invalid_request'));
  END IF;
  BEGIN
    req := convert_from(request,'UTF8')::jsonb;
  EXCEPTION WHEN others THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'global_seq',NULL,'entry_id',NULL,'reason','invalid_request'));
  END;
  IF jsonb_typeof(req)<>'object'
   OR convert_to(v29_cordis.canonical_json(req),'UTF8')<>request
   OR NOT coalesce(v29_cordis.exact_keys(req,ARRAY['v','run_id','stream_id','producer_id',
    'producer_seq','kind','payload_digest','payload_ref','byte_length']),false)
   OR req->'v'<>'1'::jsonb
   OR NOT v29_cordis.json_uuid(req->'run_id')
   OR NOT v29_cordis.json_text(req->'stream_id')
   OR (req->>'stream_id') !~ '[^[:space:]]'
   OR NOT v29_cordis.json_text(req->'producer_id')
   OR (req->>'producer_id') !~ '[^[:space:]]'
   OR NOT v29_cordis.json_int(req->'producer_seq',1,9223372036854775807)
   OR NOT v29_cordis.json_text(req->'kind')
   OR NOT v29_cordis.json_hex64(req->'payload_digest')
   OR NOT (req->'payload_ref'='null'::jsonb
    OR (jsonb_typeof(req->'payload_ref')='string'
     AND length(req->>'payload_ref') BETWEEN 1 AND 512
     AND (req->>'payload_ref') ~ '[^[:space:]]'))
   OR NOT v29_cordis.json_int(req->'byte_length',0,2147483647)
  THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'global_seq',NULL,'entry_id',NULL,'reason','invalid_request'));
  END IF;
  IF NOT EXISTS(SELECT 1 FROM v29_cordis.run_stream_event_kinds k
   WHERE k.kind=req->>'kind' AND k.enabled) THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'global_seq',NULL,'entry_id',NULL,'reason','unknown_kind'));
  END IF;

  v_run_id := (req->>'run_id')::uuid;
  v_stream_id := req->>'stream_id';
  v_producer_id := req->>'producer_id';
  v_producer_seq := (req->>'producer_seq')::bigint;
  v_kind := req->>'kind';
  v_payload_digest := req->>'payload_digest';
  v_byte_length := (req->>'byte_length')::integer;
  IF req->'payload_ref'='null'::jsonb THEN
    v_payload_ref := NULL;
  ELSE
    v_payload_ref := req->>'payload_ref';
  END IF;

  IF v_producer_id ~ '^harness:' THEN
    IF v_producer_id !~ '^harness:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'global_seq',NULL,'entry_id',NULL,'reason','invalid_producer_identity'));
    END IF;
    v_identity_kind := 'harness_attempt';
    v_identity_id := substr(v_producer_id,9);
    v_entity_type := 'harness_attempt';
    v_entity_id := v_identity_id::uuid;
    IF v_stream_id <> 'control:' || v_run_id::text THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'global_seq',NULL,'entry_id',NULL,'reason','invalid_stream_identity'));
    END IF;
  ELSE
    v_identity_kind := 'producer';
    v_identity_id := v_producer_id;
    v_entity_type := 'run';
    v_entity_id := v_run_id;
  END IF;

  PERFORM pg_advisory_xact_lock(24,1);

  SELECT * INTO v_run FROM v29_cordis.runs r WHERE r.run_id=v_run_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'global_seq',NULL,'entry_id',NULL,'reason','run_not_found'));
  END IF;

  SELECT * INTO v_producer FROM v29_cordis.run_stream_producers p
   WHERE p.run_id=v_run_id AND p.stream_id=v_stream_id AND p.producer_id=v_producer_id
   FOR UPDATE;
  v_producer_found := FOUND;

  SELECT * INTO v_state FROM v29_cordis.run_stream_state s
   WHERE s.run_id=v_run_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'global_seq',NULL,'entry_id',NULL,'reason','stream_state_missing'));
  END IF;

  SELECT * INTO v_entry FROM v29_cordis.run_stream_entries e
   WHERE e.run_id=v_run_id AND e.stream_id=v_stream_id
     AND e.producer_id=v_producer_id AND e.producer_seq=v_producer_seq;
  IF FOUND THEN
    SELECT ev.event_id INTO v_event_id FROM v29_cordis.events ev
     WHERE ev.global_seq=v_entry.global_seq;
    IF v_entry.payload_digest=v_payload_digest THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','replay',
       'global_seq',v_entry.global_seq,'entry_id',v_event_id,'reason',NULL));
    END IF;
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','conflict',
     'global_seq',NULL,'entry_id',NULL,'reason','producer_payload_conflict'));
  END IF;

  IF v_state.closed THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','sealed',
     'global_seq',NULL,'entry_id',NULL,'reason','stream_sealed'));
  END IF;

  IF v_producer_found THEN
    IF v_producer.identity_kind<>v_identity_kind OR v_producer.identity_id<>v_identity_id THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','conflict',
       'global_seq',NULL,'entry_id',NULL,'reason','producer_identity_conflict'));
    END IF;
    IF v_producer_seq>v_producer.next_seq THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','gap',
       'global_seq',NULL,'entry_id',NULL,'reason','sequence_gap'));
    END IF;
    IF v_producer_seq<v_producer.next_seq THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','conflict',
       'global_seq',NULL,'entry_id',NULL,'reason','producer_sequence_conflict'));
    END IF;
  ELSE
    IF v_producer_seq>1 THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','gap',
       'global_seq',NULL,'entry_id',NULL,'reason','sequence_gap'));
    END IF;
  END IF;

  IF v_producer_found THEN
    UPDATE v29_cordis.run_stream_producers
       SET next_seq=v_producer_seq+1,last_payload_digest=v_payload_digest
     WHERE run_id=v_run_id AND stream_id=v_stream_id AND producer_id=v_producer_id
       AND next_seq=v_producer_seq
    RETURNING * INTO v_producer;
    GET DIAGNOSTICS v_rows=ROW_COUNT;
    IF v_rows<>1 THEN
      RAISE EXCEPTION 'run_stream_producers CAS conflict' USING ERRCODE='23514';
    END IF;
  ELSE
    INSERT INTO v29_cordis.run_stream_producers
      (run_id,stream_id,producer_id,identity_kind,identity_id,next_seq,last_payload_digest)
    VALUES
      (v_run_id,v_stream_id,v_producer_id,v_identity_kind,v_identity_id,
       v_producer_seq+1,v_payload_digest)
    RETURNING * INTO v_producer;
  END IF;

  SELECT coalesce(max(ev.entity_seq),0)+1 INTO v_entity_seq
    FROM v29_cordis.events ev
   WHERE ev.entity_type=v_entity_type AND ev.entity_id=v_entity_id;

  UPDATE v29_cordis.event_allocator SET next_global_seq=next_global_seq+1
   WHERE singleton=true RETURNING next_global_seq-1 INTO v_global_seq;
  GET DIAGNOSTICS v_allocator_rows=ROW_COUNT;
  SELECT count(*) INTO v_allocator_table_rows FROM v29_cordis.event_allocator;
  IF v_allocator_rows<>1 OR v_allocator_table_rows<>1 OR v_global_seq IS NULL THEN
    RAISE EXCEPTION 'event allocator state' USING ERRCODE='23514';
  END IF;

  v_event_id := gen_random_uuid();
  v_event_digest := encode(sha256(convert_to(v29_cordis.canonical_json(req),'UTF8')),'hex');
  INSERT INTO v29_cordis.events
    (event_id,global_seq,effect_id,entity_type,entity_id,entity_seq,event_kind,payload,payload_digest)
  VALUES
    (v_event_id,v_global_seq,NULL,v_entity_type,v_entity_id,v_entity_seq,v_kind,req,v_event_digest);

  INSERT INTO v29_cordis.run_stream_entries
    (global_seq,run_id,stream_id,producer_id,producer_seq,kind,payload_ref,
     payload_digest,byte_length,retention_class)
  VALUES
    (v_global_seq,v_run_id,v_stream_id,v_producer_id,v_producer_seq,v_kind,
     v_payload_ref,v_payload_digest,v_byte_length,'R1 authority');

  RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','committed',
   'global_seq',v_global_seq,'entry_id',v_event_id,'reason',NULL));
END $$;
ALTER FUNCTION v29_cordis.run_stream_append(bytea) OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.run_stream_append(bytea) IS 'G8-S WP2 internal stream append seam. It takes the fixed advisory transaction lock before any row lock, then locks run, producer, and stream state, performs producer dedupe/sequence/seal checks, allocates one global_seq from event_allocator, and writes one authoritative event plus one stream entry in the caller transaction. Non-committed dispositions consume no allocator sequence and advance no producer watermark.';
REVOKE ALL ON FUNCTION v29_cordis.run_stream_append(bytea) FROM PUBLIC;

CREATE FUNCTION v29_cordis.run_stream_project_entry(request bytea) RETURNS bytea
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE
  req jsonb;
  v_global_seq bigint;
  v_run_id uuid;
  v_stream_id text;
  v_producer_id text;
  v_producer_seq bigint;
  v_kind text;
  v_payload_digest text;
  v_payload_ref text;
  v_byte_length integer;
  v_identity_kind text;
  v_identity_id text;
  v_entity_type text;
  v_entity_id uuid;
  v_event v29_cordis.events%ROWTYPE;
  v_run v29_cordis.runs%ROWTYPE;
  v_producer v29_cordis.run_stream_producers%ROWTYPE;
  v_producer_found boolean := false;
  v_state v29_cordis.run_stream_state%ROWTYPE;
  v_entry v29_cordis.run_stream_entries%ROWTYPE;
  v_entry_by_global v29_cordis.run_stream_entries%ROWTYPE;
  v_rows integer;
BEGIN
  IF request IS NULL OR octet_length(request)=0 OR octet_length(request)>1048576 THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'global_seq',NULL,'entry_id',NULL,'reason','invalid_request'));
  END IF;
  BEGIN
    req := convert_from(request,'UTF8')::jsonb;
  EXCEPTION WHEN others THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'global_seq',NULL,'entry_id',NULL,'reason','invalid_request'));
  END;
  IF jsonb_typeof(req)<>'object'
   OR convert_to(v29_cordis.canonical_json(req),'UTF8')<>request
   OR NOT coalesce(v29_cordis.exact_keys(req,ARRAY['v','global_seq','run_id','stream_id',
    'producer_id','producer_seq','kind','payload_digest','payload_ref','byte_length']),false)
   OR req->'v'<>'1'::jsonb
   OR NOT v29_cordis.json_int(req->'global_seq',1,9223372036854775807)
   OR NOT v29_cordis.json_uuid(req->'run_id')
   OR NOT v29_cordis.json_text(req->'stream_id')
   OR (req->>'stream_id') !~ '[^[:space:]]'
   OR NOT v29_cordis.json_text(req->'producer_id')
   OR (req->>'producer_id') !~ '[^[:space:]]'
   OR NOT v29_cordis.json_int(req->'producer_seq',1,9223372036854775807)
   OR NOT v29_cordis.json_text(req->'kind')
   OR NOT v29_cordis.json_hex64(req->'payload_digest')
   OR NOT (req->'payload_ref'='null'::jsonb
    OR (jsonb_typeof(req->'payload_ref')='string'
     AND length(req->>'payload_ref') BETWEEN 1 AND 512
     AND (req->>'payload_ref') ~ '[^[:space:]]'))
   OR NOT v29_cordis.json_int(req->'byte_length',0,2147483647)
  THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'global_seq',NULL,'entry_id',NULL,'reason','invalid_request'));
  END IF;
  IF NOT EXISTS(SELECT 1 FROM v29_cordis.run_stream_event_kinds k
   WHERE k.kind=req->>'kind' AND k.enabled) THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'global_seq',NULL,'entry_id',NULL,'reason','unknown_kind'));
  END IF;

  v_global_seq := (req->>'global_seq')::bigint;
  v_run_id := (req->>'run_id')::uuid;
  v_stream_id := req->>'stream_id';
  v_producer_id := req->>'producer_id';
  v_producer_seq := (req->>'producer_seq')::bigint;
  v_kind := req->>'kind';
  v_payload_digest := req->>'payload_digest';
  v_byte_length := (req->>'byte_length')::integer;
  IF req->'payload_ref'='null'::jsonb THEN
    v_payload_ref := NULL;
  ELSE
    v_payload_ref := req->>'payload_ref';
  END IF;

  IF v_producer_id ~ '^harness:' THEN
    IF v_producer_id !~ '^harness:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'global_seq',NULL,'entry_id',NULL,'reason','invalid_producer_identity'));
    END IF;
    v_identity_kind := 'harness_attempt';
    v_identity_id := substr(v_producer_id,9);
    v_entity_type := 'harness_attempt';
    v_entity_id := v_identity_id::uuid;
    IF v_stream_id <> 'control:' || v_run_id::text THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'global_seq',NULL,'entry_id',NULL,'reason','invalid_stream_identity'));
    END IF;
  ELSE
    v_identity_kind := 'producer';
    v_identity_id := v_producer_id;
    v_entity_type := 'run';
    v_entity_id := v_run_id;
  END IF;

  SELECT * INTO v_event FROM v29_cordis.events ev WHERE ev.global_seq=v_global_seq;
  IF NOT FOUND THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'global_seq',NULL,'entry_id',NULL,'reason','event_not_found'));
  END IF;
  IF NOT (
    (v_kind='harness.inverse' AND v_event.event_kind IN ('harness.inverse_started','harness.inverse_done'))
    OR (v_kind='harness.teardown' AND v_event.event_kind='harness.torn_down')
    OR (v_kind NOT IN ('harness.inverse','harness.teardown') AND v_event.event_kind=v_kind)
  ) OR v_event.payload_digest<>v_payload_digest
   OR v_event.entity_type<>v_entity_type OR v_event.entity_id<>v_entity_id
   OR coalesce(v_event.payload->>'audit_only','false')='true' THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'global_seq',NULL,'entry_id',NULL,'reason','event_mismatch'));
  END IF;

  SELECT * INTO v_run FROM v29_cordis.runs r WHERE r.run_id=v_run_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'global_seq',NULL,'entry_id',NULL,'reason','run_not_found'));
  END IF;

  SELECT * INTO v_producer FROM v29_cordis.run_stream_producers p
   WHERE p.run_id=v_run_id AND p.stream_id=v_stream_id AND p.producer_id=v_producer_id
   FOR UPDATE;
  v_producer_found := FOUND;

  SELECT * INTO v_state FROM v29_cordis.run_stream_state s
   WHERE s.run_id=v_run_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'global_seq',NULL,'entry_id',NULL,'reason','stream_state_missing'));
  END IF;

  SELECT * INTO v_entry FROM v29_cordis.run_stream_entries e
   WHERE e.run_id=v_run_id AND e.stream_id=v_stream_id
     AND e.producer_id=v_producer_id AND e.producer_seq=v_producer_seq;
  IF FOUND THEN
    IF v_entry.global_seq=v_global_seq AND v_entry.payload_digest=v_payload_digest
     AND v_entry.kind=v_kind THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','replay',
       'global_seq',v_entry.global_seq,'entry_id',v_event.event_id,'reason',NULL));
    END IF;
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','conflict',
     'global_seq',NULL,'entry_id',NULL,'reason','producer_payload_conflict'));
  END IF;

  SELECT * INTO v_entry_by_global FROM v29_cordis.run_stream_entries e
   WHERE e.global_seq=v_global_seq;
  IF FOUND THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','conflict',
     'global_seq',NULL,'entry_id',NULL,'reason','event_conflict'));
  END IF;

  IF v_state.closed THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','sealed',
     'global_seq',NULL,'entry_id',NULL,'reason','stream_sealed'));
  END IF;

  IF v_producer_found THEN
    IF v_producer.identity_kind<>v_identity_kind OR v_producer.identity_id<>v_identity_id THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','conflict',
       'global_seq',NULL,'entry_id',NULL,'reason','producer_identity_conflict'));
    END IF;
    IF v_producer_seq>v_producer.next_seq THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','gap',
       'global_seq',NULL,'entry_id',NULL,'reason','sequence_gap'));
    END IF;
    IF v_producer_seq<v_producer.next_seq THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','conflict',
       'global_seq',NULL,'entry_id',NULL,'reason','producer_sequence_conflict'));
    END IF;
  ELSE
    IF v_producer_seq>1 THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','gap',
       'global_seq',NULL,'entry_id',NULL,'reason','sequence_gap'));
    END IF;
  END IF;

  IF v_producer_found THEN
    UPDATE v29_cordis.run_stream_producers
       SET next_seq=v_producer_seq+1,last_payload_digest=v_payload_digest
     WHERE run_id=v_run_id AND stream_id=v_stream_id AND producer_id=v_producer_id
       AND next_seq=v_producer_seq
    RETURNING * INTO v_producer;
    GET DIAGNOSTICS v_rows=ROW_COUNT;
    IF v_rows<>1 THEN
      RAISE EXCEPTION 'run_stream_producers CAS conflict' USING ERRCODE='23514';
    END IF;
  ELSE
    INSERT INTO v29_cordis.run_stream_producers
      (run_id,stream_id,producer_id,identity_kind,identity_id,next_seq,last_payload_digest)
    VALUES
      (v_run_id,v_stream_id,v_producer_id,v_identity_kind,v_identity_id,
       v_producer_seq+1,v_payload_digest)
    RETURNING * INTO v_producer;
  END IF;

  INSERT INTO v29_cordis.run_stream_entries
    (global_seq,run_id,stream_id,producer_id,producer_seq,kind,payload_ref,
     payload_digest,byte_length,retention_class)
  VALUES
    (v_global_seq,v_run_id,v_stream_id,v_producer_id,v_producer_seq,v_kind,
     v_payload_ref,v_payload_digest,v_byte_length,'R1 authority');

  RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','committed',
   'global_seq',v_global_seq,'entry_id',v_event.event_id,'reason',NULL));
END $$;
ALTER FUNCTION v29_cordis.run_stream_project_entry(bytea) OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.run_stream_project_entry(bytea) IS 'G8-S controlled entry projection seam. It projects one already-authoritative event global_seq into one stream entry and advances the producer without allocating a global_seq or writing an event. Callers hold the shared advisory lock when composing it with an event writer.';
REVOKE ALL ON FUNCTION v29_cordis.run_stream_project_entry(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.run_stream_project_entry(bytea) TO v29_runtime;

GRANT SELECT ON v29_cordis.run_stream_event_kinds TO v29_runtime, v29_readonly;
GRANT SELECT ON v29_cordis.run_stream_entries TO v29_runtime, v29_readonly;
GRANT SELECT ON v29_cordis.run_stream_producers TO v29_runtime, v29_readonly;
GRANT SELECT ON v29_cordis.run_stream_state TO v29_runtime, v29_readonly;
GRANT SELECT ON v29_cordis.run_stream_payloads TO v29_runtime, v29_readonly;
GRANT SELECT ON v29_cordis.run_stream_retention TO v29_runtime, v29_readonly;
-- v29-migration-step-end: 0017_cordis_durable_run_streams
