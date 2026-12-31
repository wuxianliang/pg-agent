-- v29-migration-step: 0029_cordis_model_text
--
-- G8-S S1/S2: additive durable model-text append contract.
--
-- This step adds exactly one narrow, effect-bound business write entrypoint for
-- model text chunks on top of the frozen G8-S stream contract (step 17) and the
-- G5H runtime prerequisites (step 22).  It never edits the bytes of steps 14,
-- 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27 or 28, adds no second event
-- authority, and adds no second global allocator: every accepted chunk takes
-- its global_seq from the single v29_cordis.event_allocator row.
--
-- What this step owns
-- -------------------
-- 1. The closed stream kind registry row ``model_text_chunk/v1``.  Registry
--    membership is not a publish authorization: only append_model_text writes
--    this kind.
-- 2. Two nullable additive producer columns plus one index so a chunk producer
--    incantation is (effect_id, claim attempt, claim fence) and a retired
--    incantation is recognizable from the frozen producer watermark table.
-- 3. ``model_text_chunk_payload_valid(jsonb)``: the closed payload validator.
-- 4. ``append_model_text(bytea)``: SECURITY DEFINER, owned by
--    v29_cordis_executor, EXECUTE only to v29_runtime.  The request is the
--    closed v29-append-model-text/v1 document; the function derives
--    ``stream_id = model:<effect_id>`` and the producer identity itself.
--
-- What this step deliberately does not own
-- ----------------------------------------
-- * No exact UTF-8 text bytes.  R2 bytes are persisted by the trusted writer
--   outside any database transaction; this step only accepts the
--   ``payload_ref {sha256, byte_length}`` reference and records it (R1).
-- * No reader/cursor projection, no terminal trigger, no automatic seal
--   wiring, no payload (R2) store and no deletion.  Those are separate slices.
-- * No direct table DML grant.  v29_runtime keeps SELECT only; loader, readonly
--   and PUBLIC get no write path and cannot EXECUTE the new function or the
--   internal step-17 seam.
--
-- R1 field mapping for one accepted chunk (frozen for readers and indexes)
-- ---------------------------------------------------------------------
--   event.payload        = the closed model_text_chunk/v1 descriptor above
--   event.payload_digest = sha256(canonical event payload)
--   entry.payload_ref    = 'sha256:<digest>' of the exact R2 bytes
--   entry.payload_digest = <digest> of the exact R2 bytes
--   entry.byte_length    = byte length of the exact R2 bytes
-- A reader can therefore verify the R2 bytes from the entry alone and the
-- descriptor from the event alone, and neither column can carry text.

-- Concurrency and transaction shape
-- ---------------------------------
-- The function takes the frozen stream advisory lock (24,1) before any row
-- lock, then locks run -> producer -> stream state -> allocator, which is the
-- exact step-17 order.  The claimed effect row is read without a row lock so a
-- concurrent ``advance`` (which locks the effect first and then its closure)
-- cannot deadlock with an in-flight chunk append; the run row lock is what
-- serializes a chunk against a terminal seal.  Every non-committed disposition
-- returns before the allocator update and therefore consumes no sequence and
-- advances no producer watermark.

INSERT INTO v29_cordis.run_stream_event_kinds (kind, schema_id, validator_version, enabled)
VALUES ('model_text_chunk/v1', 'v29-model-text-chunk-v1', 1, true);

ALTER TABLE v29_cordis.run_stream_producers
  ADD COLUMN claim_attempt bigint,
  ADD COLUMN claim_fence bigint;

ALTER TABLE v29_cordis.run_stream_producers
  ADD CONSTRAINT run_stream_producers_claim_pair
  CHECK ((claim_attempt IS NULL) = (claim_fence IS NULL));

ALTER TABLE v29_cordis.run_stream_producers
  ADD CONSTRAINT run_stream_producers_claim_attempt_range
  CHECK (claim_attempt IS NULL OR claim_attempt >= 1);

ALTER TABLE v29_cordis.run_stream_producers
  ADD CONSTRAINT run_stream_producers_claim_fence_range
  CHECK (claim_fence IS NULL OR claim_fence >= 1);

COMMENT ON COLUMN v29_cordis.run_stream_producers.claim_attempt IS 'Model-text only: the exact effect claim attempt this producer incantation was admitted under. NULL for every pre-29 producer row.';
COMMENT ON COLUMN v29_cordis.run_stream_producers.claim_fence IS 'Model-text only: the exact effect claim fence this producer incantation was admitted under. NULL for every pre-29 producer row.';

CREATE INDEX run_stream_producers_claim_idx
  ON v29_cordis.run_stream_producers (run_id, stream_id, claim_attempt, claim_fence);

CREATE FUNCTION v29_cordis.model_text_chunk_payload_valid(p_payload jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
 SELECT coalesce(
  jsonb_typeof(p_payload)='object'
  AND coalesce(v29_cordis.exact_keys(p_payload,ARRAY['v','run_id','effect_id','attempt','fence',
   'message_id','delta_index','payload_ref']),false)
  AND p_payload->'v'='1'::jsonb
  AND v29_cordis.json_uuid(p_payload->'run_id')
  AND v29_cordis.json_uuid(p_payload->'effect_id')
  AND v29_cordis.json_int(p_payload->'attempt',1,9223372036854775807)
  AND v29_cordis.json_int(p_payload->'fence',1,9223372036854775807)
  AND v29_cordis.json_uuid(p_payload->'message_id')
  AND v29_cordis.json_int(p_payload->'delta_index',1,9223372036854775807)
  AND coalesce(v29_cordis.exact_keys(p_payload->'payload_ref',ARRAY['sha256','byte_length']),false)
  AND v29_cordis.json_hex64(p_payload->'payload_ref'->'sha256')
  AND v29_cordis.json_int(p_payload->'payload_ref'->'byte_length',1,16384),
  false)
$$;
ALTER FUNCTION v29_cordis.model_text_chunk_payload_valid(jsonb) OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.model_text_chunk_payload_valid(jsonb) IS 'Closed validator for the model_text_chunk/v1 event payload. It validates identifiers, the claim incantation, the monotonic delta index and the R2 reference (sha256 + byte length) only; it never accepts text bytes.';
REVOKE ALL ON FUNCTION v29_cordis.model_text_chunk_payload_valid(jsonb) FROM PUBLIC;

CREATE FUNCTION v29_cordis.append_model_text(request bytea) RETURNS bytea
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE
  req jsonb;
  v_run_id uuid;
  v_effect_id uuid;
  v_attempt bigint;
  v_fence bigint;
  v_owner text;
  v_message_id uuid;
  v_delta_index bigint;
  v_sha256 text;
  v_byte_length integer;
  v_stream_id text;
  v_producer_id text;
  v_payload jsonb;
  v_payload_digest text;
  v_payload_ref text;
  v_effect v29_cordis.effects%ROWTYPE;
  v_run v29_cordis.runs%ROWTYPE;
  v_producer v29_cordis.run_stream_producers%ROWTYPE;
  v_producer_found boolean := false;
  v_state v29_cordis.run_stream_state%ROWTYPE;
  v_entry v29_cordis.run_stream_entries%ROWTYPE;
  v_event v29_cordis.events%ROWTYPE;
  v_event_id uuid;
  v_global_seq bigint;
  v_entity_seq bigint;
  v_rows integer;
  v_allocator_rows integer;
  v_allocator_table_rows integer;
BEGIN
  IF request IS NULL OR octet_length(request)=0 OR octet_length(request)>16384 THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'event_id',NULL,'global_seq',NULL,'delta_index',NULL));
  END IF;
  BEGIN
    req := convert_from(request,'UTF8')::jsonb;
  EXCEPTION WHEN others THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'event_id',NULL,'global_seq',NULL,'delta_index',NULL));
  END;
  IF jsonb_typeof(req)<>'object'
   OR convert_to(v29_cordis.canonical_json(req),'UTF8')<>request
   OR NOT coalesce(v29_cordis.exact_keys(req,ARRAY['schema','v','run_id','effect_id','claim',
    'message_id','delta_index','payload_ref']),false)
   OR coalesce(req->>'schema','')<>'v29-append-model-text/v1'
   OR req->'v'<>'1'::jsonb
   OR NOT v29_cordis.json_uuid(req->'run_id')
   OR NOT v29_cordis.json_uuid(req->'effect_id')
   OR NOT coalesce(v29_cordis.exact_keys(req->'claim',ARRAY['attempt','fence','owner']),false)
   OR NOT v29_cordis.json_int(req->'claim'->'attempt',1,9223372036854775807)
   OR NOT v29_cordis.json_int(req->'claim'->'fence',1,9223372036854775807)
   OR NOT v29_cordis.json_text(req->'claim'->'owner')
   OR NOT v29_cordis.json_uuid(req->'message_id')
   OR NOT v29_cordis.json_int(req->'delta_index',1,9223372036854775807)
   OR NOT coalesce(v29_cordis.exact_keys(req->'payload_ref',ARRAY['sha256','byte_length']),false)
   OR NOT v29_cordis.json_hex64(req->'payload_ref'->'sha256')
   OR NOT v29_cordis.json_int(req->'payload_ref'->'byte_length',1,16384)
  THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'event_id',NULL,'global_seq',NULL,'delta_index',NULL));
  END IF;

  v_run_id := (req->>'run_id')::uuid;
  v_effect_id := (req->>'effect_id')::uuid;
  v_attempt := (req->'claim'->>'attempt')::bigint;
  v_fence := (req->'claim'->>'fence')::bigint;
  v_owner := req->'claim'->>'owner';
  v_message_id := (req->>'message_id')::uuid;
  v_delta_index := (req->>'delta_index')::bigint;
  v_sha256 := req->'payload_ref'->>'sha256';
  v_byte_length := (req->'payload_ref'->>'byte_length')::integer;

  IF v_message_id<>v_effect_id THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'event_id',NULL,'global_seq',NULL,'delta_index',NULL));
  END IF;

  v_stream_id := 'model:' || v_effect_id::text;
  v_producer_id := 'model:' || v_effect_id::text || ':' || v_attempt::text || ':' || v_fence::text;
  v_payload_ref := 'sha256:' || v_sha256;
  v_payload := jsonb_build_object('v',1,'run_id',v_run_id,'effect_id',v_effect_id,
   'attempt',v_attempt,'fence',v_fence,'message_id',v_message_id,
   'delta_index',v_delta_index,
   'payload_ref',jsonb_build_object('sha256',v_sha256,'byte_length',v_byte_length));
  IF NOT v29_cordis.model_text_chunk_payload_valid(v_payload) THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'event_id',NULL,'global_seq',NULL,'delta_index',NULL));
  END IF;
  v_payload_digest := encode(sha256(convert_to(v29_cordis.canonical_json(v_payload),'UTF8')),'hex');

  PERFORM pg_advisory_xact_lock(24,1);

  SELECT * INTO v_run FROM v29_cordis.runs r WHERE r.run_id=v_run_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'event_id',NULL,'global_seq',NULL,'delta_index',NULL));
  END IF;

  SELECT * INTO v_producer FROM v29_cordis.run_stream_producers p
   WHERE p.run_id=v_run_id AND p.stream_id=v_stream_id AND p.producer_id=v_producer_id
   FOR UPDATE;
  v_producer_found := FOUND;

  SELECT * INTO v_state FROM v29_cordis.run_stream_state s
   WHERE s.run_id=v_run_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'event_id',NULL,'global_seq',NULL,'delta_index',NULL));
  END IF;

  SELECT * INTO v_entry FROM v29_cordis.run_stream_entries e
   WHERE e.run_id=v_run_id AND e.stream_id=v_stream_id
     AND e.producer_id=v_producer_id AND e.producer_seq=v_delta_index;
  IF FOUND THEN
    SELECT * INTO v_event FROM v29_cordis.events ev WHERE ev.global_seq=v_entry.global_seq;
    IF NOT FOUND THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
       'event_id',NULL,'global_seq',NULL,'delta_index',NULL));
    END IF;
    IF v_entry.kind='model_text_chunk/v1' AND v_entry.producer_seq=v_delta_index
     AND v_entry.payload_ref=v_payload_ref AND v_entry.payload_digest=v_sha256
     AND v_entry.byte_length=v_byte_length
     AND v_event.event_kind='model_text_chunk/v1' AND v_event.effect_id=v_effect_id
     AND v_event.entity_type='run' AND v_event.entity_id=v_run_id
     AND v_event.payload=v_payload THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','replay',
       'event_id',v_event.event_id,'global_seq',v_entry.global_seq,'delta_index',v_delta_index));
    END IF;
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','conflict',
     'event_id',NULL,'global_seq',NULL,'delta_index',NULL));
  END IF;

  IF v_state.closed THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','sealed',
     'event_id',NULL,'global_seq',NULL,'delta_index',NULL));
  END IF;

  SELECT * INTO v_effect FROM v29_cordis.effects e WHERE e.effect_id=v_effect_id;
  IF NOT FOUND THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','refused',
     'event_id',NULL,'global_seq',NULL,'delta_index',NULL));
  END IF;
  IF v_effect.run_id IS DISTINCT FROM v_run_id OR v_effect.kind<>'model_call' THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','conflict',
     'event_id',NULL,'global_seq',NULL,'delta_index',NULL));
  END IF;
  IF v_effect.status<>'claimed'
   OR v_effect.attempt<>v_attempt OR v_effect.fence<>v_fence
   OR v_effect.claim_owner IS DISTINCT FROM v_owner THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','conflict',
     'event_id',NULL,'global_seq',NULL,'delta_index',NULL));
  END IF;

  IF EXISTS (SELECT 1 FROM v29_cordis.run_stream_producers p
   WHERE p.run_id=v_run_id AND p.stream_id=v_stream_id
     AND p.producer_id<>v_producer_id AND p.claim_attempt IS NOT NULL
     AND (p.claim_attempt,p.claim_fence)>(v_attempt,v_fence)) THEN
    RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','conflict',
     'event_id',NULL,'global_seq',NULL,'delta_index',NULL));
  END IF;

  IF v_producer_found THEN
    IF v_producer.identity_kind<>'model_effect' OR v_producer.identity_id<>v_effect_id::text THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','conflict',
       'event_id',NULL,'global_seq',NULL,'delta_index',NULL));
    END IF;
    IF v_producer.claim_attempt IS DISTINCT FROM v_attempt
     OR v_producer.claim_fence IS DISTINCT FROM v_fence THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','conflict',
       'event_id',NULL,'global_seq',NULL,'delta_index',NULL));
    END IF;
    IF v_delta_index>v_producer.next_seq THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','gap',
       'event_id',NULL,'global_seq',NULL,'delta_index',NULL));
    END IF;
    IF v_delta_index<v_producer.next_seq THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','conflict',
       'event_id',NULL,'global_seq',NULL,'delta_index',NULL));
    END IF;
  ELSE
    IF v_delta_index>1 THEN
      RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','gap',
       'event_id',NULL,'global_seq',NULL,'delta_index',NULL));
    END IF;
  END IF;

  IF v_producer_found THEN
    UPDATE v29_cordis.run_stream_producers
       SET next_seq=v_delta_index+1,last_payload_digest=v_payload_digest,
           claim_attempt=v_attempt,claim_fence=v_fence
     WHERE run_id=v_run_id AND stream_id=v_stream_id AND producer_id=v_producer_id
       AND next_seq=v_delta_index
    RETURNING * INTO v_producer;
    GET DIAGNOSTICS v_rows=ROW_COUNT;
    IF v_rows<>1 THEN
      RAISE EXCEPTION 'run_stream_producers CAS conflict' USING ERRCODE='23514';
    END IF;
  ELSE
    INSERT INTO v29_cordis.run_stream_producers
      (run_id,stream_id,producer_id,identity_kind,identity_id,next_seq,
       last_payload_digest,claim_attempt,claim_fence)
    VALUES
      (v_run_id,v_stream_id,v_producer_id,'model_effect',v_effect_id::text,
       v_delta_index+1,v_payload_digest,v_attempt,v_fence)
    RETURNING * INTO v_producer;
  END IF;

  SELECT coalesce(max(ev.entity_seq),0)+1 INTO v_entity_seq
    FROM v29_cordis.events ev
   WHERE ev.entity_type='run' AND ev.entity_id=v_run_id;

  UPDATE v29_cordis.event_allocator SET next_global_seq=next_global_seq+1
   WHERE singleton=true RETURNING next_global_seq-1 INTO v_global_seq;
  GET DIAGNOSTICS v_allocator_rows=ROW_COUNT;
  SELECT count(*) INTO v_allocator_table_rows FROM v29_cordis.event_allocator;
  IF v_allocator_rows<>1 OR v_allocator_table_rows<>1 OR v_global_seq IS NULL THEN
    RAISE EXCEPTION 'event allocator state' USING ERRCODE='23514';
  END IF;

  v_event_id := gen_random_uuid();
  INSERT INTO v29_cordis.events
    (event_id,global_seq,effect_id,entity_type,entity_id,entity_seq,event_kind,payload,payload_digest)
  VALUES
    (v_event_id,v_global_seq,v_effect_id,'run',v_run_id,v_entity_seq,
     'model_text_chunk/v1',v_payload,v_payload_digest);

  INSERT INTO v29_cordis.run_stream_entries
    (global_seq,run_id,stream_id,producer_id,producer_seq,kind,payload_ref,
     payload_digest,byte_length,retention_class)
  VALUES
    (v_global_seq,v_run_id,v_stream_id,v_producer_id,v_delta_index,
     'model_text_chunk/v1',v_payload_ref,v_sha256,v_byte_length,'R1 authority');

  RETURN v29_cordis.respond(jsonb_build_object('v',1,'disposition','committed',
   'event_id',v_event_id,'global_seq',v_global_seq,'delta_index',v_delta_index));
END $$;
ALTER FUNCTION v29_cordis.append_model_text(bytea) OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.append_model_text(bytea) IS 'G8-S S1/S2 narrow model-text append. It derives stream_id=model:<effect_id> and the producer incantation from the committed effect claim, takes the fixed advisory transaction lock before any row lock, then locks run, producer and stream state, replays or rejects the exact immutable descriptor, refuses a sealed stream or a retired producer, allocates one global_seq from event_allocator, and writes one effect-bound model_text_chunk/v1 event plus one stream entry/ref in the caller transaction. Non-committed dispositions consume no allocator sequence and advance no producer watermark. Exact text bytes are R2 and are never accepted here.';
REVOKE ALL ON FUNCTION v29_cordis.append_model_text(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.append_model_text(bytea) TO v29_runtime;
-- v29-migration-step-end: 0029_cordis_model_text
