-- v29-migration-step: 0033_cordis_model_text_final
--
-- G8-S S6 final-only: additive R1 degradation fact for a successful model run
-- whose committed text prefix is shorter than the final model text.
--
-- The sink freezes a producer when a chunk cannot be committed.  The terminal
-- run result still carries the real successful model text (`runs.result.output.
-- text`).  This step records, in the *same transaction* as the terminal write,
-- the one R1 fact a reader needs to replace the short committed prefix:
--
--   message_id, settled_model_effect, replaces_through_seq, outcome_digest
--
-- It never stores the final text a second time.  The reader reads the text from
-- the already-authoritative `runs.result` (and verifies the settled effect's
-- outcome digest); this table is only the closed replacement descriptor.
--
-- What this step owns
-- -------------------
-- 1. ``run_stream_model_final``: one additive R1 table (no entry, no producer
--    seq, no global_seq).  It is SELECT-only to runtime/readonly.
-- 2. ``run_stream_terminal_final()``: one SECURITY DEFINER trigger function on
--    ``runs``; its constraint trigger is DEFERRED so it runs at commit, after
--    the same transaction has updated the settled model effect, and only on the
--    first transition to ``terminal_success``.  It derives the effect outcome
--    digest, the committed producer prefix and the marker, then inserts the fact
--    only when the committed prefix byte sum is *shorter* than the real final
--    text.  If the prefix is complete (normal run), no fact is written and the
--    reader keeps the normal `model_text_chunk/v1` projection.
--
-- Same-transaction and lock order
-- -------------------------------
-- The deferred trigger runs at commit in the same transaction that already
-- applied the run-seal and the effect outcome.  It takes no advisory lock and
-- no row lock; it calls the frozen step-17 ``seal_run_stream`` helper
-- (idempotent) for the one marker, reads effects and entries, and inserts the
-- fact.  The immediate step-30 seal trigger already sealed the stream; the
-- deferred helper returns the existing marker, so the fact and the marker
-- always commit together.
--
-- What this step deliberately does not own
-- ----------------------------------------
-- * No frozen step byte (17/22/29/30/31/32 and 14/18/19/20/21/23/25/26/27/28).
-- * No new entry, producer sequence, global sequence, event, cursor or stream
--   authority.
-- * No second copy of the final text; no direct table DML grant.
-- * No change to normal (non-degraded) runs: they never get a final-only row.

CREATE TABLE v29_cordis.run_stream_model_final (
  run_id uuid NOT NULL,
  message_id uuid NOT NULL,
  settled_model_effect uuid NOT NULL,
  replaces_through_seq bigint NOT NULL,
  outcome_digest text NOT NULL,
  terminal_global_seq bigint NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT run_stream_model_final_pkey PRIMARY KEY (run_id, message_id, terminal_global_seq),
  CONSTRAINT run_stream_model_final_message_effect CHECK (message_id = settled_model_effect),
  CONSTRAINT run_stream_model_final_seq_positive CHECK (replaces_through_seq >= 1),
  CONSTRAINT run_stream_model_final_outcome_digest CHECK (outcome_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT run_stream_model_final_terminal_positive CHECK (terminal_global_seq >= 1)
);
ALTER TABLE v29_cordis.run_stream_model_final OWNER TO v29_cordis_executor;
COMMENT ON TABLE v29_cordis.run_stream_model_final IS 'G8-S S6 final-only R1 fact. It records the message/effect, committed prefix high-water and settled outcome digest needed to replace a short committed prefix; the final text itself stays only in runs.result. No entry, producer seq or global seq is created.';
GRANT SELECT ON v29_cordis.run_stream_model_final TO v29_runtime, v29_readonly;

CREATE FUNCTION v29_cordis.run_stream_terminal_final() RETURNS trigger
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
DECLARE
  v_text text;
  v_marker bigint;
  v_effect uuid;
  v_digest text;
  v_stream text;
  v_seq bigint;
  v_bytes bigint;
BEGIN
  IF NEW.status <> 'terminal_success' THEN
    RETURN NULL;
  END IF;
  IF NEW.result IS NULL OR jsonb_typeof(NEW.result) <> 'object'
     OR NEW.result->>'reason' IS DISTINCT FROM 'final' THEN
    RETURN NULL;
  END IF;
  v_text := NEW.result->'output'->>'text';
  IF v_text IS NULL OR v_text = '' THEN
    RETURN NULL;
  END IF;
  v_marker := v29_cordis.seal_run_stream(NEW.run_id);
  IF v_marker IS NULL THEN
    RETURN NULL;
  END IF;
  SELECT e.effect_id, e.outcome_digest
    INTO v_effect, v_digest
    FROM v29_cordis.effects AS e
   WHERE e.run_id = NEW.run_id
     AND e.kind = 'model_call'
     AND e.status = 'succeeded'
     AND e.outcome->'body'->'result'->>'text' = v_text
   ORDER BY e.settled_at DESC NULLS LAST, e.effect_id DESC
   LIMIT 1;
  IF v_effect IS NULL OR v_digest IS NULL THEN
    RETURN NULL;
  END IF;
  v_stream := 'model:' || v_effect::text;
  SELECT max(x.producer_seq), coalesce(sum(x.byte_length), 0)::bigint
    INTO v_seq, v_bytes
    FROM v29_cordis.run_stream_entries AS x
   WHERE x.run_id = NEW.run_id
     AND x.stream_id = v_stream
     AND x.kind = 'model_text_chunk/v1';
  IF v_seq IS NULL THEN
    RETURN NULL;
  END IF;
  -- A complete prefix is the normal case: the reader keeps the chunk
  -- projection.  Only a strictly shorter committed prefix needs replacement.
  IF v_bytes >= octet_length(v_text) THEN
    RETURN NULL;
  END IF;
  INSERT INTO v29_cordis.run_stream_model_final
    (run_id, message_id, settled_model_effect, replaces_through_seq,
     outcome_digest, terminal_global_seq)
  VALUES
    (NEW.run_id, v_effect, v_effect, v_seq, v_digest, v_marker)
  ON CONFLICT (run_id, message_id, terminal_global_seq) DO NOTHING;
  RETURN NULL;
END $$;
ALTER FUNCTION v29_cordis.run_stream_terminal_final() OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.run_stream_terminal_final() IS 'G8-S S6 final-only bridge. On the first real terminal_success transition it derives the settled model effect and shorter committed prefix, seals the marker through the frozen step-17 helper, and inserts the one R1 replacement fact in the same transaction. It takes no advisory or row lock and stores no text.';
REVOKE ALL ON FUNCTION v29_cordis.run_stream_terminal_final() FROM PUBLIC;

CREATE CONSTRAINT TRIGGER runs_terminal_stream_final
  AFTER UPDATE ON v29_cordis.runs
  DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW
  WHEN (NEW.status = 'terminal_success'
        AND OLD.status IS DISTINCT FROM NEW.status)
  EXECUTE FUNCTION v29_cordis.run_stream_terminal_final();
COMMENT ON TRIGGER runs_terminal_stream_final ON v29_cordis.runs IS 'G8-S S6 final-only: writes the replacement descriptor in the same transaction as the first successful terminal transition. Normal complete prefixes produce no row.';
-- v29-migration-step-end: 0033_cordis_model_text_final
