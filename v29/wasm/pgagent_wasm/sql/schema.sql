-- v29-migration-step: 0014_wasm_admission
CREATE SCHEMA pgagent_wasm AUTHORIZATION v29_wasm_extension_owner;
REVOKE ALL ON SCHEMA pgagent_wasm FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA pgagent_wasm TO v29_migration_admin;
GRANT USAGE ON SCHEMA pgagent_wasm TO v29_runtime, v29_loader_admin, v29_wasm_executor, v29_wasm_receipt_writer, v29_readonly, v29_cordis_executor;
ALTER DEFAULT PRIVILEGES FOR ROLE v29_wasm_extension_owner IN SCHEMA pgagent_wasm
  REVOKE ALL ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE v29_wasm_extension_owner IN SCHEMA pgagent_wasm
  REVOKE ALL ON FUNCTIONS FROM PUBLIC;

CREATE FUNCTION pgagent_wasm.reject_append_only_change()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pgagent_wasm, pg_catalog
AS $$
BEGIN
  RAISE EXCEPTION '% is append-only', TG_TABLE_NAME USING ERRCODE = '55000';
END;
$$;
ALTER FUNCTION pgagent_wasm.reject_append_only_change() OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm.reject_append_only_change() FROM PUBLIC;

CREATE TABLE pgagent_wasm.expected_wit_contracts (
  contract_id text NOT NULL,
  expected_wit_source_digest text NOT NULL,
  expected_surface_digest text NOT NULL,
  parser_coordinate text NOT NULL,
  surface_model_version integer NOT NULL,
  package text NOT NULL,
  version text NOT NULL,
  world text NOT NULL,
  contract_document_digest text NOT NULL,
  registered_at timestamptz NOT NULL DEFAULT now(),
  registered_by text NOT NULL,
  CONSTRAINT expected_wit_contracts_pkey PRIMARY KEY (contract_id),
  CONSTRAINT expected_wit_contracts_digest_hex CHECK (
    expected_wit_source_digest ~ '^[0-9a-f]{64}$'
    AND expected_surface_digest ~ '^[0-9a-f]{64}$'
    AND contract_document_digest ~ '^[0-9a-f]{64}$'
  ),
  CONSTRAINT expected_wit_contracts_parser CHECK (
    parser_coordinate = 'wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0'
  ),
  CONSTRAINT expected_wit_contracts_surface_model CHECK (surface_model_version = 1),
  CONSTRAINT expected_wit_contracts_identity CHECK (
    contract_id = package || '@' || version || '#' || world
    AND package ~ '^[a-z][a-z0-9]*(?:-[a-z0-9]+)*:[a-z][a-z0-9]*(?:-[a-z0-9]+)*$'
    AND version ~ '^(0|[1-9][0-9]*)[.](0|[1-9][0-9]*)[.](0|[1-9][0-9]*)$'
    AND world ~ '^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$'
  )
);
ALTER TABLE pgagent_wasm.expected_wit_contracts OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON TABLE pgagent_wasm.expected_wit_contracts FROM PUBLIC;
GRANT SELECT ON TABLE pgagent_wasm.expected_wit_contracts TO
  v29_loader_admin, v29_cordis_executor, v29_wasm_executor, v29_readonly;
CREATE TRIGGER expected_wit_contracts_no_update
  BEFORE UPDATE ON pgagent_wasm.expected_wit_contracts
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER expected_wit_contracts_no_delete
  BEFORE DELETE ON pgagent_wasm.expected_wit_contracts
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
CREATE TRIGGER expected_wit_contracts_no_truncate
  BEFORE TRUNCATE ON pgagent_wasm.expected_wit_contracts
  FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change();
-- v29-migration-step-end: 0014_wasm_admission
