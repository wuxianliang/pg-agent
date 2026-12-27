-- v29-migration-step: 0024_cordis_effect_last_claim_owner
--
-- Additive: persist the owner of the claim that reaches a terminal status so
-- exact replay can verify the caller identity after settlement clears
-- effects.claim_owner.  No earlier file is edited.

ALTER TABLE v29_cordis.effects
  ADD COLUMN last_claim_owner text;

CREATE OR REPLACE FUNCTION v29_cordis.capture_last_claim_owner()
RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, v29_cordis, pg_temp AS $$
BEGIN
  IF NEW.status IN ('succeeded', 'failed', 'unknown') AND OLD.claim_owner IS NOT NULL THEN
    NEW.last_claim_owner := OLD.claim_owner;
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER effects_capture_last_claim_owner
  BEFORE UPDATE OF status ON v29_cordis.effects
  FOR EACH ROW EXECUTE FUNCTION v29_cordis.capture_last_claim_owner();

ALTER FUNCTION v29_cordis.capture_last_claim_owner() OWNER TO v29_cordis_executor;
-- v29-migration-step-end: 0024_cordis_effect_last_claim_owner
