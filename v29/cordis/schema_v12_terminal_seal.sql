-- v29-migration-step: 0030_cordis_terminal_seal
--
-- G8-S S5 / WP5: additive terminal seal wiring for durable run streams.
--
-- This step attaches exactly one trigger to ``v29_cordis.runs`` so a real
-- terminal run transition seals the run's text stream in the *same*
-- transaction.  It never edits the bytes of steps 14, 17, 18, 19, 20, 21, 22,
-- 23, 24, 25, 26, 27, 28 or 29, it creates no table, adds no second event
-- authority and adds no second global allocator.  The only state it mutates is
-- the stream state/authority that migration 17 already owns, through the
-- frozen ``v29_cordis.seal_run_stream(uuid)`` helper.
--
-- What this step owns
-- -------------------
-- 1. ``run_stream_terminal_seal()``: a SECURITY DEFINER trigger function owned
--    by ``v29_cordis_executor`` with a fixed ``search_path``.  It fires only
--    after a run status actually becomes one of the four frozen terminal
--    statuses, and only on the first such transition.  It performs no work for
--    ``blocked_unknown`` (a paused, non-terminal status that must stay
--    resumable), for any non-terminal status, or for a second terminal write.
-- 2. ``runs_terminal_stream_seal``: one ``AFTER UPDATE OF status`` row trigger
--    on ``v29_cordis.runs`` with an explicit ``WHEN`` predicate over the four
--    terminal statuses.  A column-specific trigger means an unrelated run
--    update (state, budget, revision, pending steer, interaction) can never
--    fire it.
--
-- Same-transaction seal and lock order
-- ------------------------------------
-- The trigger runs inside the transaction that is already updating the run row,
-- so the run row lock is held before the trigger body starts.  It therefore
-- must not (and does not) take the stream advisory lock: taking
-- ``pg_advisory_xact_lock(24,1)`` after an already-held run row lock is exactly
-- the reverse lock order the append/terminal contract forbids.  The seal helper
-- then follows the frozen append order from the row lock it already owns:
--
--     run (already locked by the updating transaction)
--       -> run_stream_state
--         -> event_allocator (one ``run_stream_closed`` marker high watermark)
--
-- while ``append_model_text(bytea)`` / ``run_stream_append(bytea)`` take
-- ``pg_advisory_xact_lock(24,1) -> run -> producer -> state -> allocator``.
-- An append for the same run blocks on the run row lock before it can touch the
-- state or the allocator, so no lock cycle exists; an append that already holds
-- the advisory lock is still waiting on that run lock and holds no object the
-- seal needs.
--
-- Marker semantics
-- ----------------
-- ``seal_run_stream`` allocates exactly one ``run_stream_closed`` event
-- global_seq, sets ``run_stream_state.terminal_global_seq`` to it and sets
-- ``closed=true`` in the caller transaction.  From that instant the same
-- transaction's appends observe ``closed`` and are refused with ``sealed``:
-- they write no new entry and do not advance the producer watermark.  A run
-- without a stream incarnation (started before migration 22 initialized one)
-- simply has no state row; the helper returns NULL and the terminal transition
-- stays valid and stream-free.

CREATE FUNCTION v29_cordis.run_stream_terminal_seal() RETURNS trigger
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
BEGIN
  -- The WHEN clause on the trigger already restricts the status set; these two
  -- guards keep the function safe even if it is ever attached differently.
  IF NEW.status NOT IN ('terminal_success','terminal_failure',
                        'terminal_cancelled','terminal_blocked') THEN
    RETURN NULL;
  END IF;
  IF OLD.status IN ('terminal_success','terminal_failure',
                    'terminal_cancelled','terminal_blocked') THEN
    RETURN NULL;
  END IF;
  -- Same transaction: close text admission, write the one marker and freeze
  -- the terminal high watermark.  No advisory lock is taken here (see above).
  PERFORM v29_cordis.seal_run_stream(NEW.run_id);
  RETURN NULL;
END $$;
ALTER FUNCTION v29_cordis.run_stream_terminal_seal() OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.run_stream_terminal_seal() IS 'G8-S S5 terminal seal bridge. It fires only on the first transition of a run into terminal_success/terminal_failure/terminal_cancelled/terminal_blocked and seals the existing stream incarnation in the same transaction. It takes no advisory lock (the run row lock is already held) and is SECURITY DEFINER so the frozen step-17 seal helper keeps its owner-only grant. blocked_unknown never seals.';
REVOKE ALL ON FUNCTION v29_cordis.run_stream_terminal_seal() FROM PUBLIC;

CREATE TRIGGER runs_terminal_stream_seal
  AFTER UPDATE OF status ON v29_cordis.runs
  FOR EACH ROW
  WHEN (NEW.status IN ('terminal_success','terminal_failure',
                       'terminal_cancelled','terminal_blocked')
        AND OLD.status IS DISTINCT FROM NEW.status)
  EXECUTE FUNCTION v29_cordis.run_stream_terminal_seal();
COMMENT ON TRIGGER runs_terminal_stream_seal ON v29_cordis.runs IS 'G8-S S5: seals the run stream in the same transaction as the first real terminal status transition. A terminal write therefore never commits without its run_stream_closed marker and terminal high watermark, and no separate after-commit seal transaction exists.';
-- v29-migration-step-end: 0030_cordis_terminal_seal
