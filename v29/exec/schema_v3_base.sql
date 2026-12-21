-- v29-migration-step: 0010_exec_obligation_contract_v2
-- V29 GC-05 additive contract-v2 surface: strict canonical admission and a
-- receipt store whose replay bytes are immutable.  The legacy step-0008 tables
-- and helper functions remain in place; this step adds only the v2 surface.

CREATE TABLE v29_exec.obligation_receipts_v2 (
  principal text NOT NULL,
  request_key text NOT NULL,
  method text NOT NULL,
  payload_digest text NOT NULL,
  obligation_id uuid,
  generation bigint,
  receipt jsonb NOT NULL,
  replay_response bytea NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT obligation_receipts_v2_pkey PRIMARY KEY (principal, request_key),
  CONSTRAINT obligation_receipts_v2_principal_nonempty CHECK (principal ~ '[^[:space:]]'),
  CONSTRAINT obligation_receipts_v2_key_nonempty CHECK (request_key ~ '[^[:space:]]'),
  CONSTRAINT obligation_receipts_v2_method_closed CHECK (method IN (
    'create', 'mark_boundary_committed', 'mark_executing', 'mark_evidence_ready',
    'mark_settled', 'mark_visibility_unknown', 'mark_unknown', 'start_compensation',
    'mark_compensated', 'mark_compensation_failed', 'mark_compensation_not_sent',
    'mark_not_sent', 'resolve', 'classify_visibility', 'reconcile_orphan',
    'operator_reconcile', 'operator_obligation_reconcile',
    'restore', 'restore_epoch_record_check', 'approval_issue', 'approval_revoke')),
  CONSTRAINT obligation_receipts_v2_digest_format CHECK (payload_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT obligation_receipts_v2_receipt_object CHECK (jsonb_typeof(receipt) = 'object'),
  CONSTRAINT obligation_receipts_v2_generation_positive CHECK (generation IS NULL OR generation >= 1)
);

ALTER TABLE v29_exec.obligation_receipts_v2 OWNER TO v29_exec_owner;
COMMENT ON TABLE v29_exec.obligation_receipts_v2 IS 'Contract-v2 request receipt surface. Only durably committed request results are stored; replay, conflict, stale and unknown are derived wire outcomes and are never stored as receipt dispositions.';
CREATE INDEX obligation_receipts_v2_obligation_idx ON v29_exec.obligation_receipts_v2 (obligation_id);
REVOKE ALL ON TABLE v29_exec.obligation_receipts_v2 FROM PUBLIC;

-- Additive contract-v2 canonical renderer.  The legacy canonical_text helper
-- remains byte-for-byte available to the step-0008 implementation; this v2 copy renders control characters with exactly one lowercase \u00xx escape, while
-- non-control Unicode remains raw UTF-8.  jsonb's textual output uses shorthand
-- escapes such as \n, which must not be treated as canonical input bytes.
CREATE FUNCTION v29_exec.canonical_text_v2(payload jsonb)
RETURNS text
LANGUAGE plpgsql IMMUTABLE
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
  rendered text;
  source text;
  i integer;
  ch text;
  codepoint integer;
BEGIN
  IF payload IS NULL THEN RETURN 'null'; END IF;
  IF jsonb_typeof(payload) = 'object' THEN
    SELECT '{' || coalesce(string_agg(
             v29_exec.canonical_text_v2(to_jsonb(key)) || ':' || v29_exec.canonical_text_v2(value), ',' ORDER BY key COLLATE "C"
           ), '') || '}'
      INTO rendered
      FROM jsonb_each(payload) AS item(key, value);
    RETURN rendered;
  ELSIF jsonb_typeof(payload) = 'array' THEN
    SELECT '[' || coalesce(string_agg(v29_exec.canonical_text_v2(value), ',' ORDER BY ordinal), '') || ']'
      INTO rendered
      FROM jsonb_array_elements(payload) WITH ORDINALITY AS item(value, ordinal);
    RETURN rendered;
  ELSIF jsonb_typeof(payload) = 'string' THEN
    source := payload #>> '{}';
    rendered := '"';
    i := 1;
    WHILE i <= length(source) LOOP
      ch := substr(source, i, 1);
      codepoint := ascii(ch);
      IF ch = '"' THEN
        rendered := rendered || chr(92) || '"';
      ELSIF ch = chr(92) THEN
        rendered := rendered || chr(92) || chr(92);
      ELSIF codepoint < 32 THEN
        rendered := rendered || chr(92) || 'u' || lpad(to_hex(codepoint), 4, '0');
      ELSE
        rendered := rendered || ch;
      END IF;
      i := i + 1;
    END LOOP;
    RETURN rendered || '"';
  END IF;
  RETURN payload::text;
END $$;

ALTER FUNCTION v29_exec.canonical_text_v2(jsonb) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.canonical_text_v2(jsonb) FROM PUBLIC;


-- Lexical validation of the strict canonical JSON subset.  This runs on the
-- bytes decoded as strict UTF-8 before any jsonb cast.  It rejects floats,
-- exponents, unsafe integers, non-canonical or unnecessary escapes, lone
-- surrogates and malformed string/number tokens.  Object order, duplicate keys,
-- whitespace and every other byte-normalization difference are rejected by the
-- byte-equality check in strict_canonical_error below.
CREATE FUNCTION v29_exec.strict_canonical_scan(p_request bytea)
RETURNS text
LANGUAGE plpgsql IMMUTABLE
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
  body text;
  i integer := 1;
  j integer;
  n integer;
  ch text;
  token text;
  digits text;
  in_string boolean := false;
  escaped boolean := false;
  escape_remaining integer := 0;
  unicode_digits text := '';
BEGIN
  BEGIN
    body := convert_from(p_request, 'UTF8');
  EXCEPTION WHEN others THEN
    RETURN 'invalid_utf8';
  END;
  n := length(body);
  WHILE i <= n LOOP
    ch := substr(body, i, 1);
    IF in_string THEN
      IF escape_remaining > 0 THEN
        IF ch !~ '^[0-9a-f]$' THEN
          RETURN 'alternate_or_unnecessary_escape_form';
        END IF;
        unicode_digits := unicode_digits || ch;
        escape_remaining := escape_remaining - 1;
        IF escape_remaining = 0 THEN
          -- Canonical JSON admits the \u00xx form only for control characters.
          -- Every non-control escape, including surrogate halves, is unnecessary
          -- or invalid in the strict subset.
          IF unicode_digits !~ '^00[01][0-9a-f]$' THEN
            IF unicode_digits ~ '^(d[89ab][0-9a-f]{2})$' THEN
              RETURN 'lone_surrogate';
            END IF;
            RETURN 'alternate_or_unnecessary_escape_form';
          END IF;
          unicode_digits := '';
        END IF;
      ELSIF escaped THEN
        IF ch = '"' OR ch = '\' THEN
          escaped := false;
        ELSIF ch = 'u' THEN
          escaped := false;
          escape_remaining := 4;
          unicode_digits := '';
        ELSE
          RETURN 'alternate_or_unnecessary_escape_form';
        END IF;
      ELSIF ch = '\' THEN
        escaped := true;
      ELSIF ch = '"' THEN
        in_string := false;
      ELSIF ascii(ch) < 32 THEN
        RETURN 'malformed_json';
      END IF;
    ELSE
      IF ch = '"' THEN
        in_string := true;
      ELSIF (ch >= '0' AND ch <= '9') OR ch = '-' THEN
        token := ch;
        j := i + 1;
        WHILE j <= n AND substr(body, j, 1) ~ '^[0-9eE+\-.]$' LOOP
          token := token || substr(body, j, 1);
          j := j + 1;
        END LOOP;
        IF token ~ '\.' OR token ~ '[eE]' THEN
          RETURN 'floating_point_or_exponent_number';
        END IF;
        IF token !~ '^-?(0|[1-9][0-9]*)$' THEN
          RETURN 'malformed_json';
        END IF;
        digits := regexp_replace(token, '^-', '');
        IF length(digits) > 16
           OR (length(digits) = 16 AND digits > '9007199254740991') THEN
          RETURN 'unsafe_integer';
        END IF;
        i := j;
        CONTINUE;
      END IF;
    END IF;
    i := i + 1;
  END LOOP;
  IF in_string OR escaped OR escape_remaining > 0 THEN
    RETURN 'malformed_json';
  END IF;
  RETURN NULL;
END $$;

ALTER FUNCTION v29_exec.strict_canonical_scan(bytea) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.strict_canonical_scan(bytea) FROM PUBLIC;

-- Validate strict canonical request bytes before any jsonb normalization.  The
-- final byte equality check is deliberately against the raw request bytes, not
-- against a jsonb-reserialized value alone.
CREATE FUNCTION v29_exec.strict_canonical_error(p_request bytea)
RETURNS text
LANGUAGE plpgsql IMMUTABLE
SET search_path = v29_exec, pg_catalog, pg_temp
AS $$
DECLARE
  scan_error text;
  parsed jsonb;
BEGIN
  scan_error := v29_exec.strict_canonical_scan(p_request);
  IF scan_error IS NOT NULL THEN
    RETURN scan_error;
  END IF;
  BEGIN
    parsed := convert_from(p_request, 'UTF8')::jsonb;
  EXCEPTION WHEN others THEN
    RETURN 'malformed_json';
  END;
  IF convert_to(v29_exec.canonical_text_v2(parsed), 'UTF8') <> p_request THEN
    RETURN 'noncanonical_bytes';
  END IF;
  RETURN NULL;
END $$;

ALTER FUNCTION v29_exec.strict_canonical_error(bytea) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.strict_canonical_error(bytea) FROM PUBLIC;

-- Digest exactly the strict canonical payload bytes.  Because the complete
-- request has already passed byte canonical equality, canonical_text(payload)
-- is byte-identical to the payload slice of the original request.
CREATE FUNCTION v29_exec.payload_digest_v2(payload jsonb)
RETURNS text
LANGUAGE sql IMMUTABLE
SET search_path = v29_exec, pg_catalog, pg_temp
AS $$
  SELECT encode(sha256(convert_to(v29_exec.canonical_text_v2(payload), 'UTF8')), 'hex')
$$;

ALTER FUNCTION v29_exec.payload_digest_v2(jsonb) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.payload_digest_v2(jsonb) FROM PUBLIC;

CREATE FUNCTION v29_exec.error_v2(p_code text, p_detail text DEFAULT NULL, p_retryable boolean DEFAULT false)
RETURNS jsonb
LANGUAGE sql IMMUTABLE
SET search_path = pg_catalog, pg_temp
AS $$
  SELECT CASE WHEN p_detail IS NULL THEN
    jsonb_build_object('code', p_code, 'retryable', p_retryable)
  ELSE
    jsonb_build_object('code', p_code, 'detail', p_detail, 'retryable', p_retryable)
  END
$$;

ALTER FUNCTION v29_exec.error_v2(text, text, boolean) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.error_v2(text, text, boolean) FROM PUBLIC;

-- Normal contract-v2 response shape.  The six keys are always present; absent
-- obligation/receipt values are JSON null rather than omitted keys.
CREATE FUNCTION v29_exec.response_v2(p_disposition text, p_obligation jsonb, p_receipt jsonb, p_error jsonb)
RETURNS bytea
LANGUAGE sql IMMUTABLE
SET search_path = v29_exec, pg_catalog, pg_temp
AS $$
  SELECT convert_to(v29_exec.canonical_text_v2(jsonb_build_object(
    'v', 1,
    'ok', p_error IS NULL,
    'disposition', p_disposition,
    'error', coalesce(p_error, 'null'::jsonb),
    'obligation', coalesce(p_obligation, 'null'::jsonb),
    'receipt', coalesce(p_receipt, 'null'::jsonb)
  )), 'UTF8')
$$;

ALTER FUNCTION v29_exec.response_v2(text, jsonb, jsonb, jsonb) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.response_v2(text, jsonb, jsonb, jsonb) FROM PUBLIC;

-- A zero-write refusal has no disposition and no obligation/receipt keys.
CREATE FUNCTION v29_exec.refusal_v2(p_code text, p_detail text, p_retryable boolean DEFAULT false)
RETURNS bytea
LANGUAGE sql IMMUTABLE
SET search_path = v29_exec, pg_catalog, pg_temp
AS $$
  SELECT convert_to(v29_exec.canonical_text_v2(jsonb_build_object(
    'v', 1,
    'ok', false,
    'error', v29_exec.error_v2(p_code, p_detail, p_retryable)
  )), 'UTF8')
$$;

ALTER FUNCTION v29_exec.refusal_v2(text, text, boolean) OWNER TO v29_exec_owner;
REVOKE ALL ON FUNCTION v29_exec.refusal_v2(text, text, boolean) FROM PUBLIC;

-- v29-migration-step-end: 0010_exec_obligation_contract_v2
