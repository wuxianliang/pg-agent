-- v26 W5 Lane A scratch-only positive grant closure.  Every function file
-- revokes default PUBLIC EXECUTE immediately after creation; this file adds
-- only exact role-specific grants.  No LOGIN role receives direct base-table
-- writes.  w5_ordinary in particular cannot bypass the approved read face.

SET ROLE w5_catalog_owner;

REVOKE ALL ON SCHEMA w5spike FROM PUBLIC;
REVOKE ALL ON SCHEMA w5spike FROM w5_owner, w5_fixture, w5_ordinary, w5_auditor;
GRANT USAGE ON SCHEMA w5spike TO w5_owner, w5_fixture, w5_ordinary, w5_auditor;

REVOKE ALL ON SCHEMA w5public FROM PUBLIC;
REVOKE ALL ON SCHEMA w5public FROM w5_owner, w5_fixture, w5_ordinary, w5_auditor;
GRANT USAGE ON SCHEMA w5public TO w5_ordinary, w5_auditor;

REVOKE ALL ON ALL TABLES IN SCHEMA w5spike FROM PUBLIC, w5_owner, w5_fixture, w5_ordinary, w5_auditor;
GRANT SELECT ON ALL TABLES IN SCHEMA w5spike TO w5_auditor;

REVOKE ALL ON ALL SEQUENCES IN SCHEMA w5spike FROM PUBLIC, w5_owner, w5_fixture, w5_ordinary, w5_auditor;

REVOKE ALL ON w5public.episode_status FROM PUBLIC, w5_owner, w5_fixture, w5_ordinary, w5_auditor;
GRANT SELECT ON w5public.episode_status TO w5_ordinary, w5_auditor;

-- Runtime authority write entrypoints: w5_owner only.
GRANT EXECUTE ON FUNCTION w5spike.w5ep_consume_inverse(text,text,bigint,text,text,boolean,integer) TO w5_owner;
GRANT EXECUTE ON FUNCTION w5spike.w5ep_final_close(text,text) TO w5_owner;
GRANT EXECUTE ON FUNCTION w5spike.w5cs_create_intent(text,text,bigint,text,integer,text,text,text,bigint,text) TO w5_owner;
GRANT EXECUTE ON FUNCTION w5spike.w5cs_control_transition(text,text,bigint,text,integer,text,text,bigint,text) TO w5_owner;
GRANT EXECUTE ON FUNCTION w5spike.w5cs_settle(text,text,bigint,text,integer,text,text,bigint,jsonb) TO w5_owner;
GRANT EXECUTE ON FUNCTION w5spike.w5cs_reconcile(text,text,bigint,text,integer,text,text,bigint) TO w5_owner;

-- Fixture-control closed set: w5_fixture only.  These are fixture_injected
-- control operations, not runtime lifecycle writes.
GRANT EXECUTE ON FUNCTION w5spike.w5fx_seed_episode(text,text,text,boolean,boolean,text,bigint) TO w5_fixture;
GRANT EXECUTE ON FUNCTION w5spike.w5fx_update_episode(text,text,text,boolean,boolean) TO w5_fixture;
GRANT EXECUTE ON FUNCTION w5spike.w5fx_write_target(text,text,bigint,jsonb,bigint) TO w5_fixture;
GRANT EXECUTE ON FUNCTION w5spike.w5fx_update_target(text,text,bigint,jsonb,bigint) TO w5_fixture;
GRANT EXECUTE ON FUNCTION w5spike.w5fx_delete_target(text) TO w5_fixture;
GRANT EXECUTE ON FUNCTION w5spike.w5fx_write_inverse(text,text,bigint,text,bigint,text,text,jsonb,text,jsonb,text) TO w5_fixture;
GRANT EXECUTE ON FUNCTION w5spike.w5fx_update_inverse_status(text,text,bigint,text,text,jsonb,text) TO w5_fixture;
GRANT EXECUTE ON FUNCTION w5spike.w5fx_write_acquire_intent(text,integer,text,text,text,text,bigint,text,jsonb) TO w5_fixture;
GRANT EXECUTE ON FUNCTION w5spike.w5fx_write_compensation_intent(text,integer,text,text,bigint,text,text,bigint,text,jsonb) TO w5_fixture;
GRANT EXECUTE ON FUNCTION w5spike.w5fx_write_compensation_debt(text,text,bigint,text,text,jsonb) TO w5_fixture;
GRANT EXECUTE ON FUNCTION w5spike.w5fx_write_pinc_rely(text,text,text,text,text,text,text,boolean,text,jsonb,text) TO w5_fixture;
GRANT EXECUTE ON FUNCTION w5spike.w5fx_set_pinc_relied(text,boolean,text) TO w5_fixture;
GRANT EXECUTE ON FUNCTION w5spike.w5fx_write_step_checkpoint(text,text,text,text,text) TO w5_fixture;
GRANT EXECUTE ON FUNCTION w5spike.w5fx_set_episode_fence(text,text,bigint) TO w5_fixture;
GRANT EXECUTE ON FUNCTION w5spike.w5fx_write_degraded_projection(text,text,bigint,text,integer,jsonb) TO w5_fixture;

-- Approved ordinary/auditor read face.  w5_ordinary receives EXECUTE only on
-- these narrow functions and SELECT only on w5public.episode_status.
GRANT EXECUTE ON FUNCTION w5spike.w5read_episode_status(text,text) TO w5_ordinary, w5_auditor;
GRANT EXECUTE ON FUNCTION w5spike.w5read_ordinary_target(text,text,text) TO w5_ordinary;
GRANT EXECUTE ON FUNCTION w5spike.w5read_teardown_safe_pin(text) TO w5_ordinary;
GRANT EXECUTE ON FUNCTION w5spike.w5ordinary_admission(text,text,text,text,text,text,text,boolean,text,text,text,text) TO w5_ordinary;
GRANT EXECUTE ON FUNCTION w5spike.w5ordinary_forward_write(text,text,text,text,text,text,text,boolean,text,text,text,text,text,bigint,jsonb,text,text,text) TO w5_ordinary;

RESET ROLE;
