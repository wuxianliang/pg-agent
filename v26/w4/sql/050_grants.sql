-- v26 W4 spike-only positive grant closure.  Every function file explicitly
-- revokes the PostgreSQL default PUBLIC EXECUTE grant immediately after
-- creation; this file adds only the frozen role-specific positive grants.
-- Leaf writers intentionally receive no LOGIN-role EXECUTE grant.

SET ROLE w4_catalog_owner;

-- Schema access is lookup-only.  CREATE remains exclusively with the catalog
-- owner; USAGE does not confer table SELECT/DML or sequence usage.
REVOKE ALL ON SCHEMA w4spike FROM PUBLIC;
REVOKE ALL ON SCHEMA w4spike FROM w4_owner, w4_fixture, w4_caller, w4_observer, w4_auditor;
GRANT USAGE ON SCHEMA w4spike TO w4_owner, w4_fixture, w4_caller, w4_auditor;

REVOKE ALL ON SCHEMA w4public FROM PUBLIC;
REVOKE ALL ON SCHEMA w4public FROM w4_owner, w4_fixture, w4_caller, w4_observer, w4_auditor;
GRANT USAGE ON SCHEMA w4public TO w4_observer;

-- Base-table closure.  Runtime owner, fixture control, ordinary caller, and
-- ordinary observer have no direct base-table SELECT/DML.  The auditor is the
-- sole read-only base-table role.  There are no table WRITE grants to any
-- LOGIN role.
REVOKE ALL ON w4spike.cordis_authority FROM PUBLIC, w4_owner, w4_fixture, w4_caller, w4_observer, w4_auditor;
REVOKE ALL ON w4spike.fiber_registry FROM PUBLIC, w4_owner, w4_fixture, w4_caller, w4_observer, w4_auditor;
REVOKE ALL ON w4spike.episode FROM PUBLIC, w4_owner, w4_fixture, w4_caller, w4_observer, w4_auditor;
REVOKE ALL ON w4spike.effect_target FROM PUBLIC, w4_owner, w4_fixture, w4_caller, w4_observer, w4_auditor;
REVOKE ALL ON w4spike.effect_journal FROM PUBLIC, w4_owner, w4_fixture, w4_caller, w4_observer, w4_auditor;
REVOKE ALL ON w4spike.inverse_ledger FROM PUBLIC, w4_owner, w4_fixture, w4_caller, w4_observer, w4_auditor;
REVOKE ALL ON w4spike.lifecycle_progress FROM PUBLIC, w4_owner, w4_fixture, w4_caller, w4_observer, w4_auditor;
REVOKE ALL ON w4spike.receipt_journal FROM PUBLIC, w4_owner, w4_fixture, w4_caller, w4_observer, w4_auditor;
REVOKE ALL ON w4spike.acquire_intent FROM PUBLIC, w4_owner, w4_fixture, w4_caller, w4_observer, w4_auditor;
REVOKE ALL ON w4spike.compensation_intent FROM PUBLIC, w4_owner, w4_fixture, w4_caller, w4_observer, w4_auditor;

GRANT SELECT ON w4spike.cordis_authority TO w4_auditor;
GRANT SELECT ON w4spike.fiber_registry TO w4_auditor;
GRANT SELECT ON w4spike.episode TO w4_auditor;
GRANT SELECT ON w4spike.effect_target TO w4_auditor;
GRANT SELECT ON w4spike.effect_journal TO w4_auditor;
GRANT SELECT ON w4spike.inverse_ledger TO w4_auditor;
GRANT SELECT ON w4spike.lifecycle_progress TO w4_auditor;
GRANT SELECT ON w4spike.receipt_journal TO w4_auditor;
GRANT SELECT ON w4spike.acquire_intent TO w4_auditor;
GRANT SELECT ON w4spike.compensation_intent TO w4_auditor;

-- inverse_seq is allocation-only inside w4append_inverse_row.  No LOGIN role
-- receives SELECT/USAGE/UPDATE on it, so direct nextval is unreachable.
REVOKE ALL ON SEQUENCE w4spike.inverse_seq FROM PUBLIC, w4_owner, w4_fixture, w4_caller, w4_observer, w4_auditor;

-- Public projection closure.  The view is deliberately non-updatable; only
-- w4_observer receives SELECT on it.
REVOKE ALL ON w4public.episode_status FROM PUBLIC, w4_owner, w4_fixture, w4_caller, w4_observer, w4_auditor;
GRANT SELECT ON w4public.episode_status TO w4_observer;

-- Approved runtime transaction entrypoints: exact signatures only, w4_owner only.
GRANT EXECUTE ON FUNCTION w4spike.w4ep_register_fiber(text,text,text,bigint,integer) TO w4_owner;
GRANT EXECUTE ON FUNCTION w4spike.w4ep_begin_episode(text,text,integer) TO w4_owner;
GRANT EXECUTE ON FUNCTION w4spike.w4ep_change_target(text,bigint,text,integer) TO w4_owner;
GRANT EXECUTE ON FUNCTION w4spike.w4ep_transition_unloading(text,text,integer) TO w4_owner;
GRANT EXECUTE ON FUNCTION w4spike.w4ep_invoke_inverse_write(jsonb,integer) TO w4_owner;
GRANT EXECUTE ON FUNCTION w4spike.w4ep_process_intent_planned(text,integer,text,text,text,text,bigint) TO w4_owner;
GRANT EXECUTE ON FUNCTION w4spike.w4ep_compensation_intent_planned(text,integer,text,text,bigint,text,text,bigint,text) TO w4_owner;
GRANT EXECUTE ON FUNCTION w4spike.w4ep_consume_inverse(text,text,bigint,text,text,boolean,integer,integer) TO w4_owner;

-- Fixture/corruption control closed set: exact signatures only, w4_fixture only.
GRANT EXECUTE ON FUNCTION w4spike.w4fx_write_inverse_row(text,text,bigint,text,bigint,text,text,text,text,bigint,text,bigint,jsonb,text,text,text,jsonb,text) TO w4_fixture;
GRANT EXECUTE ON FUNCTION w4spike.w4fx_update_inverse_status(text,text,bigint,text,text,jsonb,text) TO w4_fixture;
GRANT EXECUTE ON FUNCTION w4spike.w4fx_write_effect_target(text,text,text,bigint,jsonb,bigint) TO w4_fixture;
GRANT EXECUTE ON FUNCTION w4spike.w4fx_delete_effect_target(text) TO w4_fixture;
GRANT EXECUTE ON FUNCTION w4spike.w4fx_write_acquire_intent(text,integer,text,text,text,text,bigint,text,jsonb) TO w4_fixture;
GRANT EXECUTE ON FUNCTION w4spike.w4fx_write_compensation_intent(text,integer,text,text,bigint,text,text,bigint,text,jsonb) TO w4_fixture;
GRANT EXECUTE ON FUNCTION w4spike.w4fx_write_progress_row(text,text,bigint,text,text,text,text,text,jsonb) TO w4_fixture;
GRANT EXECUTE ON FUNCTION w4spike.w4fx_write_receipt_row(text,text,text,text,text,text,jsonb) TO w4_fixture;
GRANT EXECUTE ON FUNCTION w4spike.w4probe_lock_row(text,text,text,bigint,text,text) TO w4_fixture;

RESET ROLE;
