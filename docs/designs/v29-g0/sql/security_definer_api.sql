-- V29 G0 contract reference SQL — candidate / not owner-approved.
-- NOT executable G1 migration SQL. Do not load this file as-is.
-- Cross-reference: SECURITY DEFINER API entrypoints, owners, search_path, and grants.
--
-- The function bodies below deliberately fail closed. The frozen reference
-- content is the entrypoint name, canonical bytea interface, owner, SECURITY
-- DEFINER attribute, fixed search_path, REVOKE/GRANT surface, and the writer
-- boundary in comments. G1 must replace bodies with implementations that
-- satisfy the contract docs.
--
-- There is intentionally no SQL entrypoint for LedgerPort claim or
-- commit_boundary: DispatchPermit is single-use, non-cloneable,
-- non-serializable, and must not cross a SQL/API boundary. Those writes belong
-- only to v29_exec_owner-controlled transaction paths inside V25OwnerRuntime.

BEGIN;

-- Installed by migration 0002_cordis_lifecycle; execute surface: v29_runtime.
-- Session six-verb start; creates first run, SessionBinding, and Request receipt in one authority transaction.
CREATE FUNCTION v29_cordis.session_start(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_cordis.session_start';
END;
$v29_ref$;

ALTER FUNCTION v29_cordis.session_start(bytea) OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.session_start(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_cordis.session_start(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.session_start(bytea) TO v29_runtime;

-- Installed by migration 0002_cordis_lifecycle; execute surface: v29_runtime.
-- Session six-verb steer, including terminal successor linearization through SuccessorReadiness.
CREATE FUNCTION v29_cordis.session_steer(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_cordis.session_steer';
END;
$v29_ref$;

ALTER FUNCTION v29_cordis.session_steer(bytea) OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.session_steer(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_cordis.session_steer(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.session_steer(bytea) TO v29_runtime;

-- Installed by migration 0002_cordis_lifecycle; execute surface: v29_runtime.
-- Session six-verb respond for waiting interaction.
CREATE FUNCTION v29_cordis.session_respond(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_cordis.session_respond';
END;
$v29_ref$;

ALTER FUNCTION v29_cordis.session_respond(bytea) OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.session_respond(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_cordis.session_respond(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.session_respond(bytea) TO v29_runtime;

-- Installed by migration 0002_cordis_lifecycle; execute surface: v29_runtime.
-- Session six-verb poll using same-snapshot event pages.
CREATE FUNCTION v29_cordis.session_poll(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_cordis.session_poll';
END;
$v29_ref$;

ALTER FUNCTION v29_cordis.session_poll(bytea) OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.session_poll(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_cordis.session_poll(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.session_poll(bytea) TO v29_runtime;

-- Installed by migration 0002_cordis_lifecycle; execute surface: v29_runtime.
-- Session six-verb wait using same-snapshot event pages and wake metadata.
CREATE FUNCTION v29_cordis.session_wait(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_cordis.session_wait';
END;
$v29_ref$;

ALTER FUNCTION v29_cordis.session_wait(bytea) OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.session_wait(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_cordis.session_wait(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.session_wait(bytea) TO v29_runtime;

-- Installed by migration 0002_cordis_lifecycle; execute surface: v29_runtime.
-- Session six-verb cancel where contract permits session-level cancellation.
CREATE FUNCTION v29_cordis.session_cancel(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_cordis.session_cancel';
END;
$v29_ref$;

ALTER FUNCTION v29_cordis.session_cancel(bytea) OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.session_cancel(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_cordis.session_cancel(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.session_cancel(bytea) TO v29_runtime;

-- Installed by migration 0001_cordis_base; execute surface: v29_operator.
-- OperatorApprovalService issue; binds run/obligation/policy and default expiry of 15 minutes.
CREATE FUNCTION v29_cordis.approval_issue(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, v29_exec, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_cordis.approval_issue';
END;
$v29_ref$;

ALTER FUNCTION v29_cordis.approval_issue(bytea) OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.approval_issue(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_cordis.approval_issue(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.approval_issue(bytea) TO v29_operator;

-- Installed by migration 0001_cordis_base; execute surface: v29_operator.
-- Operator approval read through approved API surface.
CREATE FUNCTION v29_cordis.approval_get(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, v29_exec, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_cordis.approval_get';
END;
$v29_ref$;

ALTER FUNCTION v29_cordis.approval_get(bytea) OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.approval_get(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_cordis.approval_get(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.approval_get(bytea) TO v29_operator;

-- Installed by migration 0001_cordis_base; execute surface: v29_operator.
-- Operator approval revoke serialized on the same approval row lock as boundary consumption.
CREATE FUNCTION v29_cordis.approval_revoke(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, v29_exec, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_cordis.approval_revoke';
END;
$v29_ref$;

ALTER FUNCTION v29_cordis.approval_revoke(bytea) OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.approval_revoke(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_cordis.approval_revoke(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.approval_revoke(bytea) TO v29_operator;

-- Installed by migration 0002_cordis_lifecycle; execute surface: v29_operator.
-- Operator run_reconcile; creates bounded independent reconcile window and never resets external attempt budgets.
CREATE FUNCTION v29_cordis.run_reconcile(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, v29_exec, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_cordis.run_reconcile';
END;
$v29_ref$;

ALTER FUNCTION v29_cordis.run_reconcile(bytea) OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.run_reconcile(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_cordis.run_reconcile(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.run_reconcile(bytea) TO v29_operator;

-- Installed by migration 0002_cordis_lifecycle; execute surface: v29_operator.
-- Operator run_compensate; validates policy binding/approval prerequisites through the obligation service contract.
CREATE FUNCTION v29_cordis.run_compensate(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, v29_exec, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_cordis.run_compensate';
END;
$v29_ref$;

ALTER FUNCTION v29_cordis.run_compensate(bytea) OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.run_compensate(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_cordis.run_compensate(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.run_compensate(bytea) TO v29_operator;

-- Installed by migration 0002_cordis_lifecycle; execute surface: v29_operator.
-- Operator run_cancel; durably records Run.cancel_intent without recalling in-flight children or stopping compensation.
CREATE FUNCTION v29_cordis.run_cancel(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, v29_exec, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_cordis.run_cancel';
END;
$v29_ref$;

ALTER FUNCTION v29_cordis.run_cancel(bytea) OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.run_cancel(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_cordis.run_cancel(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.run_cancel(bytea) TO v29_operator;

-- Installed by migration 0002_cordis_lifecycle; execute surface: v29_operator.
-- Operator barrier_resolve; supplies evidence for teardown_uncertain and commits the next barrier stage.
CREATE FUNCTION v29_cordis.barrier_resolve(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, v29_exec, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_cordis.barrier_resolve';
END;
$v29_ref$;

ALTER FUNCTION v29_cordis.barrier_resolve(bytea) OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.barrier_resolve(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_cordis.barrier_resolve(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.barrier_resolve(bytea) TO v29_operator;

-- Installed by migration 0002_cordis_lifecycle; execute surface: v29_operator.
-- Operator request_resolve; appends terminal resolution to a confirmed pending Request without re-executing it.
CREATE FUNCTION v29_cordis.request_resolve(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, v29_exec, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_cordis.request_resolve';
END;
$v29_ref$;

ALTER FUNCTION v29_cordis.request_resolve(bytea) OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.request_resolve(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_cordis.request_resolve(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.request_resolve(bytea) TO v29_operator;

-- Installed by migration 0002_cordis_lifecycle; execute surface: v29_operator.
-- Operator debt_resolve; appends debt resolution, including explicitly accepted unknown risk where applicable.
CREATE FUNCTION v29_cordis.debt_resolve(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, v29_exec, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_cordis.debt_resolve';
END;
$v29_ref$;

ALTER FUNCTION v29_cordis.debt_resolve(bytea) OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.debt_resolve(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_cordis.debt_resolve(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_cordis.debt_resolve(bytea) TO v29_operator;

-- Installed by migration 0003_exec_base; execute surface: v29_exec_owner.
-- ExternalObligationService create before first V25 claim; independently commits pre-generated external_execution_id attribution.
CREATE FUNCTION v29_exec.obligation_create(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_exec.obligation_create';
END;
$v29_ref$;

ALTER FUNCTION v29_exec.obligation_create(bytea) OWNER TO v29_obligation_service;
COMMENT ON FUNCTION v29_exec.obligation_create(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_exec.obligation_create(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.obligation_create(bytea) TO v29_exec_owner;

-- Installed by migration 0003_exec_base; execute surface: v29_exec_owner.
-- Marks obligation boundary_committed after committed visible boundary.
CREATE FUNCTION v29_exec.obligation_mark_boundary_committed(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_exec.obligation_mark_boundary_committed';
END;
$v29_ref$;

ALTER FUNCTION v29_exec.obligation_mark_boundary_committed(bytea) OWNER TO v29_obligation_service;
COMMENT ON FUNCTION v29_exec.obligation_mark_boundary_committed(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_exec.obligation_mark_boundary_committed(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.obligation_mark_boundary_committed(bytea) TO v29_exec_owner;

-- Installed by migration 0003_exec_base; execute surface: v29_exec_owner.
-- Marks obligation executing immediately before the controlled external action.
CREATE FUNCTION v29_exec.obligation_mark_executing(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_exec.obligation_mark_executing';
END;
$v29_ref$;

ALTER FUNCTION v29_exec.obligation_mark_executing(bytea) OWNER TO v29_obligation_service;
COMMENT ON FUNCTION v29_exec.obligation_mark_executing(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_exec.obligation_mark_executing(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.obligation_mark_executing(bytea) TO v29_exec_owner;

-- Installed by migration 0003_exec_base; execute surface: v29_exec_owner.
-- Marks obligation evidence_ready after durable evidence.
CREATE FUNCTION v29_exec.obligation_mark_evidence_ready(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_exec.obligation_mark_evidence_ready';
END;
$v29_ref$;

ALTER FUNCTION v29_exec.obligation_mark_evidence_ready(bytea) OWNER TO v29_obligation_service;
COMMENT ON FUNCTION v29_exec.obligation_mark_evidence_ready(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_exec.obligation_mark_evidence_ready(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.obligation_mark_evidence_ready(bytea) TO v29_exec_owner;

-- Installed by migration 0003_exec_base; execute surface: v29_exec_owner.
-- Marks obligation settled after original-identity V25 settlement.
CREATE FUNCTION v29_exec.obligation_mark_settled(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_exec.obligation_mark_settled';
END;
$v29_ref$;

ALTER FUNCTION v29_exec.obligation_mark_settled(bytea) OWNER TO v29_obligation_service;
COMMENT ON FUNCTION v29_exec.obligation_mark_settled(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_exec.obligation_mark_settled(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.obligation_mark_settled(bytea) TO v29_exec_owner;

-- Installed by migration 0003_exec_base; execute surface: v29_exec_owner, v29_runtime.
-- Marks visibility_unknown when ledger visibility cannot support dispatch classification.
CREATE FUNCTION v29_exec.obligation_mark_visibility_unknown(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_exec.obligation_mark_visibility_unknown';
END;
$v29_ref$;

ALTER FUNCTION v29_exec.obligation_mark_visibility_unknown(bytea) OWNER TO v29_obligation_service;
COMMENT ON FUNCTION v29_exec.obligation_mark_visibility_unknown(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_exec.obligation_mark_visibility_unknown(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.obligation_mark_visibility_unknown(bytea) TO v29_exec_owner;
GRANT EXECUTE ON FUNCTION v29_exec.obligation_mark_visibility_unknown(bytea) TO v29_runtime;

-- Installed by migration 0003_exec_base; execute surface: v29_exec_owner, v29_runtime.
-- Marks unknown without guessing external outcome or authorizing retransmission.
CREATE FUNCTION v29_exec.obligation_mark_unknown(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_exec.obligation_mark_unknown';
END;
$v29_ref$;

ALTER FUNCTION v29_exec.obligation_mark_unknown(bytea) OWNER TO v29_obligation_service;
COMMENT ON FUNCTION v29_exec.obligation_mark_unknown(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_exec.obligation_mark_unknown(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.obligation_mark_unknown(bytea) TO v29_exec_owner;
GRANT EXECUTE ON FUNCTION v29_exec.obligation_mark_unknown(bytea) TO v29_runtime;

-- Installed by migration 0003_exec_base; execute surface: v29_exec_owner.
-- Starts compensation admission within policy, approval, 3-attempt, and 5-minute budget rules.
CREATE FUNCTION v29_exec.obligation_start_compensation(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_exec.obligation_start_compensation';
END;
$v29_ref$;

ALTER FUNCTION v29_exec.obligation_start_compensation(bytea) OWNER TO v29_obligation_service;
COMMENT ON FUNCTION v29_exec.obligation_start_compensation(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_exec.obligation_start_compensation(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.obligation_start_compensation(bytea) TO v29_exec_owner;

-- Installed by migration 0003_exec_base; execute surface: v29_exec_owner.
-- Marks successful compensation using independent compensation identity.
CREATE FUNCTION v29_exec.obligation_mark_compensated(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_exec.obligation_mark_compensated';
END;
$v29_ref$;

ALTER FUNCTION v29_exec.obligation_mark_compensated(bytea) OWNER TO v29_obligation_service;
COMMENT ON FUNCTION v29_exec.obligation_mark_compensated(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_exec.obligation_mark_compensated(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.obligation_mark_compensated(bytea) TO v29_exec_owner;

-- Installed by migration 0003_exec_base; execute surface: v29_exec_owner.
-- Marks failed compensation without rewriting the original effect/outcome.
CREATE FUNCTION v29_exec.obligation_mark_compensation_failed(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_exec.obligation_mark_compensation_failed';
END;
$v29_ref$;

ALTER FUNCTION v29_exec.obligation_mark_compensation_failed(bytea) OWNER TO v29_obligation_service;
COMMENT ON FUNCTION v29_exec.obligation_mark_compensation_failed(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_exec.obligation_mark_compensation_failed(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.obligation_mark_compensation_failed(bytea) TO v29_exec_owner;

-- Installed by migration 0003_exec_base; execute surface: v29_exec_owner.
-- Marks current compensation attempt not sent without rewriting original boundary/effect/debt.
CREATE FUNCTION v29_exec.obligation_mark_compensation_not_sent(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_exec.obligation_mark_compensation_not_sent';
END;
$v29_ref$;

ALTER FUNCTION v29_exec.obligation_mark_compensation_not_sent(bytea) OWNER TO v29_obligation_service;
COMMENT ON FUNCTION v29_exec.obligation_mark_compensation_not_sent(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_exec.obligation_mark_compensation_not_sent(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.obligation_mark_compensation_not_sent(bytea) TO v29_exec_owner;

-- Installed by migration 0003_exec_base; execute surface: v29_exec_owner.
-- Marks original obligation resolved_not_sent only through the first-claim shared obligation-state CAS.
CREATE FUNCTION v29_exec.obligation_mark_not_sent(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_exec.obligation_mark_not_sent';
END;
$v29_ref$;

ALTER FUNCTION v29_exec.obligation_mark_not_sent(bytea) OWNER TO v29_obligation_service;
COMMENT ON FUNCTION v29_exec.obligation_mark_not_sent(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_exec.obligation_mark_not_sent(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.obligation_mark_not_sent(bytea) TO v29_exec_owner;

-- Installed by migration 0003_exec_base; execute surface: v29_exec_owner.
-- Annotates/resolves obligation terminal state according to the closed migration table.
CREATE FUNCTION v29_exec.obligation_resolve(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_exec.obligation_resolve';
END;
$v29_ref$;

ALTER FUNCTION v29_exec.obligation_resolve(bytea) OWNER TO v29_obligation_service;
COMMENT ON FUNCTION v29_exec.obligation_resolve(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_exec.obligation_resolve(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.obligation_resolve(bytea) TO v29_exec_owner;

-- Installed by migration 0003_exec_base; execute surface: v29_exec_owner, v29_runtime.
-- Classifies visibility after authoritative reread; absence after restore/epoch mismatch is never not-sent evidence.
CREATE FUNCTION v29_exec.obligation_classify_visibility(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_exec.obligation_classify_visibility';
END;
$v29_ref$;

ALTER FUNCTION v29_exec.obligation_classify_visibility(bytea) OWNER TO v29_obligation_service;
COMMENT ON FUNCTION v29_exec.obligation_classify_visibility(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_exec.obligation_classify_visibility(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.obligation_classify_visibility(bytea) TO v29_exec_owner;
GRANT EXECUTE ON FUNCTION v29_exec.obligation_classify_visibility(bytea) TO v29_runtime;

-- Installed by migration 0003_exec_base; execute surface: v29_runtime.
-- Reconciles independently committed orphan obligations without creating new external attempts.
CREATE FUNCTION v29_exec.obligation_reconcile_orphan(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_exec.obligation_reconcile_orphan';
END;
$v29_ref$;

ALTER FUNCTION v29_exec.obligation_reconcile_orphan(bytea) OWNER TO v29_obligation_service;
COMMENT ON FUNCTION v29_exec.obligation_reconcile_orphan(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_exec.obligation_reconcile_orphan(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.obligation_reconcile_orphan(bytea) TO v29_runtime;

-- Installed by migration 0003_exec_base; execute surface: v29_exec_owner, v29_runtime, v29_operator.
-- Reads obligation, policy template/parameters, compensation attempts, and debt summary through the approved API.
CREATE FUNCTION v29_exec.obligation_get(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_exec.obligation_get';
END;
$v29_ref$;

ALTER FUNCTION v29_exec.obligation_get(bytea) OWNER TO v29_obligation_service;
COMMENT ON FUNCTION v29_exec.obligation_get(bytea) IS 'G0 reference SECURITY DEFINER entrypoint. Input/output are exact v29 canonical envelope bytes; body is a fail-closed placeholder, not implementation. Fixed search_path is part of the contract.';
REVOKE ALL ON FUNCTION v29_exec.obligation_get(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.obligation_get(bytea) TO v29_exec_owner;
GRANT EXECUTE ON FUNCTION v29_exec.obligation_get(bytea) TO v29_runtime;
GRANT EXECUTE ON FUNCTION v29_exec.obligation_get(bytea) TO v29_operator;

-- Operator-specific wrapper for the L4 obligation_reconcile verb. It is
-- distinct from reconcile_orphan: it accepts planned/visibility_unknown,
-- carries operator evidence_ref, and classifies only after authoritative
-- ledger reread.
CREATE FUNCTION v29_exec.operator_obligation_reconcile(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, v29_cordis, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_exec.operator_obligation_reconcile';
END;
$v29_ref$;

ALTER FUNCTION v29_exec.operator_obligation_reconcile(bytea) OWNER TO v29_obligation_service;
COMMENT ON FUNCTION v29_exec.operator_obligation_reconcile(bytea) IS 'G0 reference SECURITY DEFINER entrypoint for operator obligation_reconcile. Input/output are exact canonical envelope bytes; body is a fail-closed placeholder.';
REVOKE ALL ON FUNCTION v29_exec.operator_obligation_reconcile(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.operator_obligation_reconcile(bytea) TO v29_operator;

-- Additional fixed-search-path internal helpers. These are not public API;
-- they exist to make ownership of the event allocation and restore-checklist
-- write paths explicit without exposing table writes to runtime/operator.
CREATE FUNCTION v29_cordis.allocate_event_global_seq(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_cordis, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_cordis.allocate_event_global_seq';
END;
$v29_ref$;

ALTER FUNCTION v29_cordis.allocate_event_global_seq(bytea) OWNER TO v29_cordis_executor;
COMMENT ON FUNCTION v29_cordis.allocate_event_global_seq(bytea) IS 'Internal reference entrypoint for transaction-scoped event global_seq allocation. Not granted to non-owner roles.';
REVOKE ALL ON FUNCTION v29_cordis.allocate_event_global_seq(bytea) FROM PUBLIC;

CREATE FUNCTION v29_exec.restore_epoch_record_check(request_canonical bytea)
RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = v29_exec, pg_catalog
AS $v29_ref$
BEGIN
  RAISE EXCEPTION 'v29 G0 contract reference only: % is not executable', 'v29_exec.restore_epoch_record_check';
END;
$v29_ref$;

ALTER FUNCTION v29_exec.restore_epoch_record_check(bytea) OWNER TO v29_exec_owner;
COMMENT ON FUNCTION v29_exec.restore_epoch_record_check(bytea) IS 'Internal reference entrypoint for recording restore checklist evidence. Not granted to non-owner roles in this reference.';
REVOKE ALL ON FUNCTION v29_exec.restore_epoch_record_check(bytea) FROM PUBLIC;

COMMIT;
