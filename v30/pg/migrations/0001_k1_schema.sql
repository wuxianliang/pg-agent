-- K1.1 bootstrap for a dedicated product database. The installer owns BEGIN/COMMIT.
SET LOCAL search_path = pg_catalog, pg_temp;

DO $preflight$
DECLARE
    extension_oid oid;
    extension_version text;
    ext_function oid;
    product_roles name[] := ARRAY[
        'pgagent_v30_owner', 'pgagent_v30_command', 'pgagent_v30_evaluation',
        'pgagent_v30_execution', 'pgagent_v30_recovery', 'pgagent_v30_readonly'
    ]::name[];
    role_name name;
    role_count integer;
BEGIN
    IF current_setting('server_version_num')::integer <> 180004 THEN
        RAISE EXCEPTION USING ERRCODE = '0A000', MESSAGE = 'K1_REQUIRES_PINNED_POSTGRES';
    END IF;
    SELECT oid, extversion INTO extension_oid, extension_version
    FROM pg_extension WHERE extname = 'pgagent_blood';
    IF NOT FOUND THEN
        RAISE EXCEPTION USING ERRCODE = '42704', MESSAGE = 'K1_EXTENSION_NOT_INSTALLED';
    END IF;
    ext_function := to_regprocedure('pgagent_native.check_offer(bytea,bytea,bigint,integer)');
    IF extension_version <> '0.1.0' OR NOT EXISTS (
        SELECT 1 FROM pg_proc p
        JOIN pg_namespace n ON n.oid = p.pronamespace
        JOIN pg_language l ON l.oid = p.prolang
        JOIN pg_depend d ON d.classid = 'pg_proc'::regclass AND d.objid = p.oid
            AND d.objsubid = 0 AND d.refclassid = 'pg_extension'::regclass
            AND d.refobjid = extension_oid AND d.refobjsubid = 0 AND d.deptype = 'e'
        WHERE p.oid = ext_function AND n.nspname = 'pgagent_native' AND p.prokind = 'f'
            AND p.prorettype = 'int4'::regtype AND NOT p.proretset AND l.lanname = 'c'
            AND p.prosrc = 'pgagent_check_offer' AND p.probin = '$libdir/pgagent_blood'
            AND NOT p.prosecdef AND NOT p.proisstrict AND p.proparallel = 'u'
            AND p.proconfig = ARRAY['search_path=pg_catalog']::text[]
            AND NOT EXISTS (
                SELECT 1 FROM aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a
                WHERE a.grantee = 0
            ) AND NOT EXISTS (
                SELECT 1 FROM aclexplode(coalesce(n.nspacl, acldefault('n', n.nspowner))) a
                WHERE a.grantee = 0
            )
    ) THEN
        RAISE EXCEPTION USING ERRCODE = '55000', MESSAGE = 'K1_EXTENSION_CONTRACT_MISMATCH';
    END IF;
    IF to_regnamespace('pgagent_v30') IS NOT NULL THEN
        RAISE EXCEPTION USING ERRCODE = '42P06', MESSAGE = 'K1_PRODUCT_SCHEMA_EXISTS';
    END IF;

    -- A fresh installation owns cluster provisioning; concurrent name claims fail closed.
    SELECT count(*) INTO role_count FROM pg_roles WHERE rolname = ANY (product_roles);
    IF role_count = 0 THEN
        FOREACH role_name IN ARRAY product_roles LOOP
            EXECUTE format('CREATE ROLE %I NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS', role_name);
        END LOOP;
    ELSIF role_count <> cardinality(product_roles) THEN
        RAISE EXCEPTION USING ERRCODE = '55000', MESSAGE = 'K1_ROLE_SET_PARTIAL';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_roles r WHERE r.rolname = ANY (product_roles)
            AND (r.rolcanlogin OR r.rolinherit OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole
                 OR r.rolreplication OR r.rolbypassrls)
    ) OR EXISTS (
        SELECT 1 FROM pg_auth_members m JOIN pg_roles r ON r.oid IN (m.member, m.roleid)
        WHERE r.rolname = ANY (product_roles)
    ) OR EXISTS (
        SELECT 1 FROM unnest(product_roles) a(role_name)
        WHERE has_schema_privilege(a.role_name, 'pgagent_native', 'USAGE,CREATE')
           OR has_function_privilege(a.role_name, ext_function, 'EXECUTE')
    ) THEN
        RAISE EXCEPTION USING ERRCODE = '55000', MESSAGE = 'K1_ROLE_AUTHORITY_DRIFT';
    END IF;
    EXECUTE format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database());
    REVOKE ALL ON SCHEMA public FROM PUBLIC;
    -- Reused group roles must not bring database/schema grants or a widened
    -- owner default ACL into future migrations. Existing PUBLIC defaults above
    -- are a property of a fresh database, not a reason to accept direct grants.
    IF EXISTS (
        SELECT 1 FROM unnest(product_roles) a(role_name)
        WHERE has_database_privilege(a.role_name, current_database(), 'CREATE,TEMPORARY')
           OR has_schema_privilege(a.role_name, 'public', 'USAGE,CREATE')
    ) OR EXISTS (
        SELECT 1 FROM pg_default_acl d CROSS JOIN LATERAL aclexplode(d.defaclacl) x
        WHERE d.defaclrole = 'pgagent_v30_owner'::regrole AND x.grantee <> d.defaclrole
    ) THEN
        RAISE EXCEPTION USING ERRCODE = '55000', MESSAGE = 'K1_ROLE_GRANT_DRIFT';
    END IF;
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO pgagent_v30_command, pgagent_v30_evaluation, pgagent_v30_execution, pgagent_v30_recovery, pgagent_v30_readonly', current_database());
END
$preflight$;

CREATE SCHEMA pgagent_v30 AUTHORIZATION pgagent_v30_owner;
SET LOCAL ROLE pgagent_v30_owner;
REVOKE ALL ON SCHEMA pgagent_v30 FROM PUBLIC;
-- Global defaults for this owner in this database, not a no-op schema-local REVOKE.
ALTER DEFAULT PRIVILEGES REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
ALTER DEFAULT PRIVILEGES REVOKE ALL ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES REVOKE ALL ON SEQUENCES FROM PUBLIC;

CREATE TABLE pgagent_v30.sessions (
    session_id uuid PRIMARY KEY,
    principal_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    active boolean NOT NULL DEFAULT true,
    record_hi bigint NOT NULL DEFAULT 0 CHECK (record_hi >= 0),
    UNIQUE (session_id, principal_id)
);
CREATE TABLE pgagent_v30.session_binding (
    session_id uuid NOT NULL,
    principal_id uuid NOT NULL,
    login_oid oid NOT NULL,
    login_name name NOT NULL,
    active boolean NOT NULL DEFAULT true,
    PRIMARY KEY (session_id, login_oid),
    FOREIGN KEY (session_id, principal_id) REFERENCES pgagent_v30.sessions (session_id, principal_id)
);
CREATE TABLE pgagent_v30.command_request (
    principal_id uuid NOT NULL,
    session_id uuid NOT NULL,
    request_key text NOT NULL CHECK (request_key <> ''),
    operation text NOT NULL CHECK (operation <> ''),
    request_frame bytea NOT NULL CHECK (octet_length(request_frame) > 0),
    request_digest bytea NOT NULL CHECK (request_digest = sha256(request_frame)),
    result_frame bytea NOT NULL,
    PRIMARY KEY (principal_id, session_id, request_key),
    FOREIGN KEY (session_id, principal_id) REFERENCES pgagent_v30.sessions (session_id, principal_id)
);
CREATE TABLE pgagent_v30.runs (
    run_id uuid PRIMARY KEY,
    session_id uuid NOT NULL REFERENCES pgagent_v30.sessions,
    stage text NOT NULL CHECK (stage IN ('deciding','executing','stopping','blocked_unknown','succeeded','failed','cancelled')),
    revision bigint NOT NULL DEFAULT 0 CHECK (revision >= 0),
    fact_hi bigint NOT NULL DEFAULT 0 CHECK (fact_hi >= 0),
    state_frame bytea NOT NULL DEFAULT ''::bytea CHECK (octet_length(state_frame) <= 65536),
    required_consumer text NOT NULL CHECK (required_consumer <> ''),
    required_requirement text NOT NULL CHECK (required_requirement <> ''),
    deadline timestamptz NOT NULL CHECK (isfinite(deadline)),
    UNIQUE (run_id, session_id)
);
CREATE UNIQUE INDEX runs_one_active_session ON pgagent_v30.runs (session_id)
    WHERE stage NOT IN ('succeeded','failed','cancelled');
CREATE TABLE pgagent_v30.run_pin (
    run_id uuid NOT NULL REFERENCES pgagent_v30.runs,
    consumer text NOT NULL CHECK (consumer <> ''),
    requirement text NOT NULL CHECK (requirement <> ''),
    artifact_digest bytea NOT NULL CHECK (octet_length(artifact_digest) = 32),
    pin_frame bytea NOT NULL CHECK (octet_length(pin_frame) > 0),
    PRIMARY KEY (run_id, consumer, requirement)
);
ALTER TABLE pgagent_v30.runs ADD CONSTRAINT runs_required_pin_fk
    FOREIGN KEY (run_id, required_consumer, required_requirement)
    REFERENCES pgagent_v30.run_pin (run_id, consumer, requirement)
    DEFERRABLE INITIALLY DEFERRED;
CREATE TABLE pgagent_v30.input_snapshot (
    run_id uuid NOT NULL,
    consumer text NOT NULL,
    requirement text NOT NULL,
    input_frame bytea NOT NULL CHECK (octet_length(input_frame) BETWEEN 1 AND 1048576),
    input_digest bytea NOT NULL CHECK (input_digest = sha256(input_frame)),
    PRIMARY KEY (run_id, consumer, requirement),
    FOREIGN KEY (run_id, consumer, requirement) REFERENCES pgagent_v30.run_pin
);

CREATE TABLE pgagent_v30.run_fact (
    run_id uuid NOT NULL REFERENCES pgagent_v30.runs,
    fact_seq bigint NOT NULL CHECK (fact_seq > 0),
    producer_id uuid NOT NULL UNIQUE,
    kind text NOT NULL CHECK (kind <> ''),
    private_frame bytea NOT NULL,
    PRIMARY KEY (run_id, fact_seq),
    UNIQUE (run_id, producer_id)
);
CREATE TABLE pgagent_v30.decision (
    run_id uuid NOT NULL,
    point_no bigint NOT NULL CHECK (point_no > 0),
    predecessor_point_no bigint,
    trigger_fact_seq bigint NOT NULL,
    revision bigint NOT NULL CHECK (revision >= 0),
    status text NOT NULL CHECK (status IN ('open','consumed','superseded','expired','voided')),
    snapshot_frame bytea CHECK (octet_length(snapshot_frame) BETWEEN 1 AND 1048576),
    binding bytea CHECK (octet_length(binding) = 32),
    current_try integer,
    accepted_try integer,
    accepted_offer bigint,
    PRIMARY KEY (run_id, point_no),
    UNIQUE (run_id, predecessor_point_no),
    FOREIGN KEY (run_id, trigger_fact_seq) REFERENCES pgagent_v30.run_fact,
    FOREIGN KEY (run_id, predecessor_point_no) REFERENCES pgagent_v30.decision,
    CHECK ((point_no = 1) = (predecessor_point_no IS NULL)),
    CHECK (predecessor_point_no < point_no),
    CHECK ((snapshot_frame IS NULL) = (binding IS NULL)),
    CHECK ((accepted_try IS NULL) = (accepted_offer IS NULL)),
    CHECK (accepted_try IS NULL OR (accepted_try IS NOT DISTINCT FROM current_try AND status = 'consumed'))
);
CREATE UNIQUE INDEX decision_one_open_run ON pgagent_v30.decision (run_id) WHERE status = 'open';
CREATE TABLE pgagent_v30.offer (
    run_id uuid NOT NULL,
    point_no bigint NOT NULL,
    offer_id bigint NOT NULL CHECK (offer_id BETWEEN 0 AND 4294967295),
    offer_frame bytea NOT NULL,
    PRIMARY KEY (run_id, point_no, offer_id),
    FOREIGN KEY (run_id, point_no) REFERENCES pgagent_v30.decision
);
CREATE TABLE pgagent_v30.evaluation (
    run_id uuid NOT NULL,
    point_no bigint NOT NULL,
    try_no integer NOT NULL CHECK (try_no BETWEEN 1 AND 2),
    charge_frame bytea NOT NULL,
    PRIMARY KEY (run_id, point_no, try_no),
    FOREIGN KEY (run_id, point_no) REFERENCES pgagent_v30.decision
);
ALTER TABLE pgagent_v30.decision
    ADD FOREIGN KEY (run_id, point_no, current_try) REFERENCES pgagent_v30.evaluation,
    ADD FOREIGN KEY (run_id, point_no, accepted_try) REFERENCES pgagent_v30.evaluation,
    ADD FOREIGN KEY (run_id, point_no, accepted_offer) REFERENCES pgagent_v30.offer;

CREATE TABLE pgagent_v30.effect (
    effect_id uuid PRIMARY KEY,
    run_id uuid NOT NULL,
    point_no bigint NOT NULL,
    ordinal integer NOT NULL CHECK (ordinal > 0),
    state text NOT NULL CHECK (state IN ('ready','claimed','authorized','known_outcome','unknown','settled','abandoned_not_sent')),
    request_frame bytea NOT NULL,
    reservation_frame bytea NOT NULL,
    available_at timestamptz NOT NULL,
    UNIQUE (run_id, point_no, ordinal),
    FOREIGN KEY (run_id, point_no) REFERENCES pgagent_v30.decision
);
CREATE TABLE pgagent_v30.attempt (
    effect_id uuid NOT NULL REFERENCES pgagent_v30.effect,
    attempt_no integer NOT NULL CHECK (attempt_no BETWEEN 1 AND 3),
    owner_id uuid NOT NULL,
    owner_epoch bigint NOT NULL CHECK (owner_epoch > 0),
    fence bigint NOT NULL CHECK (fence > 0),
    lease_until timestamptz NOT NULL,
    PRIMARY KEY (effect_id, attempt_no),
    UNIQUE (effect_id, fence),
    UNIQUE (effect_id, attempt_no, owner_epoch, fence)
);
CREATE TABLE pgagent_v30.send_authorization (
    effect_id uuid NOT NULL,
    attempt_no integer NOT NULL,
    owner_epoch bigint NOT NULL,
    fence bigint NOT NULL,
    request_digest bytea NOT NULL CHECK (octet_length(request_digest) = 32),
    PRIMARY KEY (effect_id, attempt_no),
    FOREIGN KEY (effect_id, attempt_no, owner_epoch, fence) REFERENCES pgagent_v30.attempt (effect_id, attempt_no, owner_epoch, fence)
);
CREATE TABLE pgagent_v30.send_outcome (
    effect_id uuid NOT NULL,
    attempt_no integer NOT NULL,
    outcome_kind text NOT NULL CHECK (outcome_kind IN ('known','unknown')),
    evidence_digest bytea CHECK (octet_length(evidence_digest) = 32),
    -- Retain an unknown observation when later evidence confirms an outcome.
    PRIMARY KEY (effect_id, attempt_no, outcome_kind),
    FOREIGN KEY (effect_id, attempt_no) REFERENCES pgagent_v30.send_authorization,
    CHECK (outcome_kind <> 'known' OR evidence_digest IS NOT NULL)
);
CREATE TABLE pgagent_v30.receipt (
    effect_id uuid PRIMARY KEY,
    attempt_no integer NOT NULL,
    outcome_kind text NOT NULL DEFAULT 'known' CHECK (outcome_kind = 'known'),
    settlement_frame bytea NOT NULL,
    FOREIGN KEY (effect_id, attempt_no, outcome_kind) REFERENCES pgagent_v30.send_outcome (effect_id, attempt_no, outcome_kind)
);

CREATE TABLE pgagent_v30.session_record (
    session_id uuid NOT NULL,
    session_seq bigint NOT NULL CHECK (session_seq > 0),
    run_id uuid NOT NULL,
    producer_id uuid NOT NULL,
    PRIMARY KEY (session_id, session_seq),
    UNIQUE (session_id, producer_id),
    FOREIGN KEY (run_id, session_id) REFERENCES pgagent_v30.runs (run_id, session_id),
    FOREIGN KEY (run_id, producer_id) REFERENCES pgagent_v30.run_fact (run_id, producer_id)
);
CREATE TABLE pgagent_v30.stream_head (
    run_id uuid NOT NULL REFERENCES pgagent_v30.runs,
    stream_epoch bigint NOT NULL CHECK (stream_epoch > 0),
    hi bigint NOT NULL DEFAULT 0 CHECK (hi >= 0),
    sealed boolean NOT NULL DEFAULT false,
    PRIMARY KEY (run_id, stream_epoch)
);
CREATE TABLE pgagent_v30.entry (
    run_id uuid NOT NULL,
    stream_epoch bigint NOT NULL,
    seq bigint NOT NULL CHECK (seq > 0),
    producer_id uuid NOT NULL,
    part_no integer NOT NULL CHECK (part_no > 0),
    public_frame bytea NOT NULL,
    PRIMARY KEY (run_id, stream_epoch, seq),
    UNIQUE (producer_id, part_no),
    FOREIGN KEY (run_id, stream_epoch) REFERENCES pgagent_v30.stream_head,
    FOREIGN KEY (run_id, producer_id) REFERENCES pgagent_v30.run_fact (run_id, producer_id)
);

CREATE VIEW pgagent_v30.public_stream_v1 WITH (security_barrier = true) AS
SELECT e.run_id, e.stream_epoch, e.seq, e.public_frame
FROM pgagent_v30.entry e
JOIN pgagent_v30.runs r ON r.run_id = e.run_id
JOIN pgagent_v30.sessions s ON s.session_id = r.session_id
WHERE s.active AND EXISTS (
    SELECT 1 FROM pgagent_v30.session_binding b
    JOIN pg_catalog.pg_roles l ON l.oid = b.login_oid AND l.rolname = b.login_name
    WHERE b.active AND b.session_id = s.session_id AND b.principal_id = s.principal_id
        AND l.rolcanlogin AND l.rolname = session_user
);

REVOKE ALL ON ALL TABLES IN SCHEMA pgagent_v30 FROM PUBLIC, pgagent_v30_command,
    pgagent_v30_evaluation, pgagent_v30_execution, pgagent_v30_recovery, pgagent_v30_readonly;
GRANT USAGE ON SCHEMA pgagent_v30 TO pgagent_v30_command, pgagent_v30_evaluation,
    pgagent_v30_execution, pgagent_v30_recovery, pgagent_v30_readonly;
GRANT SELECT ON pgagent_v30.public_stream_v1 TO pgagent_v30_readonly;
RESET ROLE;
