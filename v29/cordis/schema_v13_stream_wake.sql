-- v29-migration-step: 0032_cordis_stream_wake
--
-- G8-S S4-full: additive commit wake hint for durable run streams.
--
-- This step attaches exactly one AFTER INSERT row trigger to
-- ``v29_cordis.run_stream_entries``.  The trigger publishes a small
-- ``pg_notify`` hint after an entry is appended; the hint is delivered only
-- after the append transaction commits.  It is deliberately a *lossy
-- accelerator*, never a delivery path: readers still poll, and the read itself
-- remains the fact (G8-S common contract §2: "notifications may be lost; read
-- is the fact").
--
-- What this step owns
-- -------------------
-- 1. ``run_stream_entry_wake()``: a SECURITY DEFINER trigger function owned by
--    ``v29_cordis_executor`` with a fixed ``search_path``.  It publishes
--    ``v29_stream_entry`` with ``run_id:global_seq`` and does nothing else.
-- 2. ``run_stream_entries_wake``: one ``AFTER INSERT`` row trigger on
--    ``v29_cordis.run_stream_entries``.  It fires for every admitted entry
--    (control, harness, or model text) in the caller's transaction.
--
-- Fail-open and lock order
-- ------------------------
-- The wake is a hint, so a notification failure must never abort the append.
-- The function wraps the ``pg_notify`` call in an exception block and returns
-- NULL even when the notification is lost.  It takes no advisory lock, no row
-- lock, reads no table and writes no table; it therefore cannot participate in
-- the append/seal lock graph.  The trigger body runs after the entry insert has
-- succeeded, in the same transaction; PostgreSQL delivers the notification at
-- COMMIT and discards it on ROLLBACK.
--
-- What this step deliberately does not own
-- ----------------------------------------
-- * No table, column, index, kind registry, event, entry, state or producer
--   change.  It never edits steps 14, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26,
--   27, 28, 29, 30 or 31.
-- * No second authority, no scheduler, no LISTEN connection, no cursor or
--   receipt.  The Python subscription manager owns the LISTEN side and may
--   ignore the hint entirely.
-- * No grant: the trigger function is not callable by any business role; the
--   only path to it is the trigger.

CREATE FUNCTION v29_cordis.run_stream_entry_wake() RETURNS trigger
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,v29_cordis,pg_temp AS $$
BEGIN
  BEGIN
    PERFORM pg_notify('v29_stream_entry',
      NEW.run_id::text || ':' || NEW.global_seq::text);
  EXCEPTION WHEN others THEN
    NULL;
  END;
  RETURN NULL;
END $$;
ALTER FUNCTION v29_cordis.run_stream_entry_wake() OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.run_stream_entry_wake() IS 'G8-S S4-full wake hint. It publishes one v29_stream_entry notification for the inserted entry and swallows notification failures so a lost hint can never abort an append. It takes no lock and reads or writes no table.';
REVOKE ALL ON FUNCTION v29_cordis.run_stream_entry_wake() FROM PUBLIC;

CREATE TRIGGER run_stream_entries_wake
  AFTER INSERT ON v29_cordis.run_stream_entries
  FOR EACH ROW
  EXECUTE FUNCTION v29_cordis.run_stream_entry_wake();
COMMENT ON TRIGGER run_stream_entries_wake ON v29_cordis.run_stream_entries IS 'G8-S S4-full: publishes a lossy post-commit wake hint for one admitted entry. The trigger is an accelerator only; readers still poll and never treat a notification as a fact.';
-- v29-migration-step-end: 0032_cordis_stream_wake
