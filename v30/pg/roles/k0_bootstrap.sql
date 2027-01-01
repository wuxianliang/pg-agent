-- K0.5-only installation transaction body. The native bootstrap owns BEGIN/COMMIT and credentials.
CREATE ROLE k0_diag LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
REVOKE ALL ON DATABASE postgres FROM PUBLIC;
GRANT CONNECT ON DATABASE postgres TO k0_diag;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
ALTER ROLE k0_diag SET search_path TO pg_catalog;
ALTER ROLE k0_diag SET default_transaction_read_only TO on;
