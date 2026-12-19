-- v29-migration-step: 0008_exec_obligations
-- V29 G3-S5 base: the receipt surface and the closed transition matrix that the
-- ExternalObligationService dispatcher relies on.
--
-- The three business tables (external_obligations, compensation_attempts,
-- operator_approvals) already exist in the frozen baseline.  This step adds only
-- what G3 needs on top: an idempotency/receipt surface and the shared helpers.

CREATE TABLE v29_exec.obligation_receipts (
  obligation_id uuid NOT NULL,
  principal text NOT NULL,
  request_key text NOT NULL,
  method text NOT NULL,
  payload_digest text NOT NULL,
  disposition text NOT NULL,
  error_code text,
  generation bigint NOT NULL,
  result jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT obligation_receipts_pkey PRIMARY KEY (principal, request_key),
  CONSTRAINT obligation_receipts_principal_nonempty CHECK (principal ~ '[^[:space:]]'),
  CONSTRAINT obligation_receipts_key_nonempty CHECK (request_key ~ '[^[:space:]]'),
  CONSTRAINT obligation_receipts_method_closed CHECK (method IN (
    'create', 'mark_boundary_committed', 'mark_executing', 'mark_evidence_ready',
    'mark_settled', 'mark_visibility_unknown', 'mark_unknown', 'start_compensation',
    'mark_compensated', 'mark_compensation_failed', 'mark_compensation_not_sent',
    'mark_not_sent', 'resolve', 'classify_visibility', 'reconcile_orphan', 'get',
    'operator_reconcile', 'restore_epoch_record_check')),
  CONSTRAINT obligation_receipts_disposition_closed CHECK (disposition IN (
    'committed', 'replay', 'deferred', 'invalid')),
  CONSTRAINT obligation_receipts_digest_format CHECK (payload_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT obligation_receipts_error_shape CHECK (
    (disposition = 'invalid' AND error_code IS NOT NULL)
    OR (disposition <> 'invalid' AND error_code IS NULL)),
  CONSTRAINT obligation_receipts_generation_positive CHECK (generation >= 1)
);

ALTER TABLE v29_exec.obligation_receipts OWNER TO v29_exec_owner;
COMMENT ON TABLE v29_exec.obligation_receipts IS 'Replay surface for ExternalObligationService: one row per (principal, request_key). A replayed request returns the stored result and writes nothing else.';
CREATE INDEX obligation_receipts_obligation_idx ON v29_exec.obligation_receipts (obligation_id);

-- The closed transition matrix from the frozen API contract, expressed as data so a
-- wrong edge is a query, not a code path.
CREATE TABLE v29_exec.obligation_transitions (
  from_state text NOT NULL,
  to_state text NOT NULL,
  method text NOT NULL,
  CONSTRAINT obligation_transitions_pkey PRIMARY KEY (from_state, to_state, method)
);

ALTER TABLE v29_exec.obligation_transitions OWNER TO v29_exec_owner;
COMMENT ON TABLE v29_exec.obligation_transitions IS 'Closed obligation state machine. A transition missing here is rejected with invalid_state.';

INSERT INTO v29_exec.obligation_transitions (from_state, to_state, method) VALUES
  ('planned', 'boundary_committed', 'mark_boundary_committed'),
  ('planned', 'executing', 'mark_executing'),
  ('planned', 'visibility_unknown', 'mark_visibility_unknown'),
  ('planned', 'resolved_not_sent', 'mark_not_sent'),
  ('planned', 'unknown', 'mark_unknown'),
  ('boundary_committed', 'executing', 'mark_executing'),
  ('boundary_committed', 'evidence_ready', 'mark_evidence_ready'),
  ('boundary_committed', 'unknown', 'mark_unknown'),
  ('boundary_committed', 'visibility_unknown', 'mark_visibility_unknown'),
  ('executing', 'evidence_ready', 'mark_evidence_ready'),
  ('executing', 'unknown', 'mark_unknown'),
  ('executing', 'settled', 'mark_settled'),
  ('executing', 'visibility_unknown', 'mark_visibility_unknown'),
  ('evidence_ready', 'settled', 'mark_settled'),
  ('evidence_ready', 'compensating', 'start_compensation'),
  ('evidence_ready', 'unknown', 'mark_unknown'),
  ('settled', 'compensating', 'start_compensation'),
  ('settled', 'resolved', 'resolve'),
  ('settled', 'visibility_unknown', 'classify_visibility'),
  ('visibility_unknown', 'boundary_committed', 'mark_boundary_committed'),
  ('visibility_unknown', 'resolved_not_sent', 'mark_not_sent'),
  ('visibility_unknown', 'unknown', 'mark_unknown'),
  ('visibility_unknown', 'compensating', 'start_compensation'),
  ('visibility_unknown', 'visibility_unknown', 'classify_visibility'),
  ('unknown', 'settled', 'mark_settled'),
  ('unknown', 'resolved', 'resolve'),
  ('unknown', 'compensating', 'start_compensation'),
  ('unknown', 'unknown', 'mark_unknown'),
  ('compensating', 'resolved', 'mark_compensated'),
  ('compensating', 'unknown', 'mark_compensation_failed'),
  ('compensating', 'compensation_not_sent', 'mark_compensation_not_sent'),
  ('compensation_not_sent', 'compensating', 'start_compensation'),
  ('compensation_not_sent', 'resolved', 'mark_compensated'),
  ('compensation_not_sent', 'compensation_not_sent', 'mark_compensation_not_sent'),
  ('resolved_not_sent', 'resolved', 'resolve'),
  ('resolved', 'resolved', 'resolve');

REVOKE ALL ON TABLE v29_exec.obligation_receipts FROM PUBLIC;
REVOKE ALL ON TABLE v29_exec.obligation_transitions FROM PUBLIC;
GRANT SELECT ON TABLE v29_exec.obligation_transitions TO
  v29_obligation_service, v29_runtime, v29_operator, v29_readonly;

-- Canonical JSON text: object keys sorted by UTF-8 byte order, matching the
-- V29 canonical form used by the Cordis kernel.
CREATE FUNCTION v29_exec.canonical_text(payload jsonb)
RETURNS text
LANGUAGE plpgsql IMMUTABLE
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE rendered text;
BEGIN
  IF payload IS NULL THEN RETURN 'null'; END IF;
  IF jsonb_typeof(payload) = 'object' THEN
    SELECT '{' || coalesce(string_agg(
             to_jsonb(key)::text || ':' || v29_exec.canonical_text(value), ',' ORDER BY key COLLATE "C"
           ), '') || '}'
      INTO rendered
      FROM jsonb_each(payload) AS item(key, value);
    RETURN rendered;
  ELSIF jsonb_typeof(payload) = 'array' THEN
    SELECT '[' || coalesce(string_agg(v29_exec.canonical_text(value), ',' ORDER BY ordinal), '') || ']'
      INTO rendered
      FROM jsonb_array_elements(payload) WITH ORDINALITY AS item(value, ordinal);
    RETURN rendered;
  END IF;
  RETURN payload::text;
END $$;

ALTER FUNCTION v29_exec.canonical_text(jsonb) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.canonical_text(jsonb) FROM PUBLIC;

CREATE FUNCTION v29_exec.payload_digest(payload jsonb)
RETURNS text
LANGUAGE sql IMMUTABLE
SET search_path = pg_catalog, pg_temp
AS $$
  SELECT encode(sha256(convert_to(v29_exec.canonical_text(payload), 'UTF8')), 'hex')
$$;

ALTER FUNCTION v29_exec.payload_digest(jsonb) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.payload_digest(jsonb) FROM PUBLIC;

-- A transition is legal only when the matrix says so; the caller keeps the lock.
CREATE FUNCTION v29_exec.transition_allowed(p_from text, p_to text, p_method text)
RETURNS boolean
LANGUAGE sql STABLE
SET search_path = pg_catalog, pg_temp
AS $$
  SELECT EXISTS (
    SELECT 1 FROM v29_exec.obligation_transitions
     WHERE from_state = p_from AND to_state = p_to AND method = p_method
  )
$$;

ALTER FUNCTION v29_exec.transition_allowed(text, text, text) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.transition_allowed(text, text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.transition_allowed(text, text, text) TO v29_obligation_service;

-- Canonical response envelope shared by every service method.
CREATE FUNCTION v29_exec.respond(p_disposition text, p_result jsonb, p_error jsonb DEFAULT NULL)
RETURNS bytea
LANGUAGE sql IMMUTABLE
SET search_path = pg_catalog, pg_temp
AS $$
  SELECT convert_to(v29_exec.canonical_text(jsonb_build_object(
    'disposition', p_disposition,
    'error', coalesce(p_error, 'null'::jsonb),
    'ok', p_error IS NULL,
    'result', coalesce(p_result, '{}'::jsonb),
    'schema', 'v29-exec-obligation-response/v1'
  )), 'UTF8')
$$;

ALTER FUNCTION v29_exec.respond(text, jsonb, jsonb) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.respond(text, jsonb, jsonb) FROM PUBLIC;

CREATE FUNCTION v29_exec.error_v1(p_code text, p_detail jsonb DEFAULT NULL)
RETURNS jsonb
LANGUAGE sql IMMUTABLE
SET search_path = pg_catalog, pg_temp
AS $$
  SELECT jsonb_build_object(
    'code', p_code,
    'detail', coalesce(p_detail, '{}'::jsonb),
    'schema', 'v29-exec-obligation-error/v1'
  )
$$;

ALTER FUNCTION v29_exec.error_v1(text, jsonb) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.error_v1(text, jsonb) FROM PUBLIC;

-- Admission budget: at most three compensation attempts and five minutes of wall
-- clock per obligation, counted from the first attempt.
CREATE FUNCTION v29_exec.compensation_budget_ok(p_obligation_id uuid)
RETURNS boolean
LANGUAGE sql STABLE
SET search_path = pg_catalog, pg_temp
AS $$
  SELECT coalesce((
    SELECT count(*) < 3 AND coalesce(now() - min(created_at), '0 seconds'::interval) < interval '5 minutes'
      FROM v29_exec.compensation_attempts
     WHERE obligation_id = p_obligation_id
  ), true)
$$;

ALTER FUNCTION v29_exec.compensation_budget_ok(uuid) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.compensation_budget_ok(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION v29_exec.compensation_budget_ok(uuid) TO v29_obligation_service;

-- v29-migration-step-end: 0008_exec_obligations
