-- K1.2. Apply transactionally after 0001. API and byte layout: kernel/start/contract.md.
SET LOCAL search_path = pg_catalog, pg_temp;
DO $preflight$
BEGIN
    IF to_regclass('pgagent_v30.sessions') IS NULL OR to_regclass('pgagent_v30.input_snapshot') IS NULL THEN
        RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K12_REQUIRES_0001';
    END IF;
END
$preflight$;
SET LOCAL ROLE pgagent_v30_owner;

CREATE TABLE pgagent_v30.start_profile (
    session_id uuid PRIMARY KEY REFERENCES pgagent_v30.sessions,
    principal_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    login_oid oid NOT NULL,
    login_name name NOT NULL,
    profile_id bytea NOT NULL CHECK (octet_length(profile_id) = 16),
    leaves bytea NOT NULL CHECK (octet_length(leaves) = 192),
    ceiling integer NOT NULL CHECK (ceiling BETWEEN 0 AND 3),
    duration_s integer NOT NULL CHECK (duration_s BETWEEN 1 AND 3600),
    FOREIGN KEY (session_id, principal_id) REFERENCES pgagent_v30.sessions (session_id, principal_id),
    FOREIGN KEY (session_id, login_oid) REFERENCES pgagent_v30.session_binding (session_id, login_oid)
);

-- Owner-only deployment of a verified, already provisioned session. Not a runtime endpoint.
CREATE FUNCTION pgagent_v30.register_start_profile_v1(
    p_session uuid, p_login name, p_leaves bytea, p_ceiling integer, p_duration_s integer
) RETURNS bytea LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $fn$
DECLARE
    s pgagent_v30.sessions%ROWTYPE;
    b pgagent_v30.session_binding%ROWTYPE;
    material bytea := decode('4b31325001', 'hex');
    id bytea;
BEGIN
    IF p_leaves IS NULL OR octet_length(p_leaves) <> 192 OR p_ceiling IS NULL
       OR p_ceiling NOT BETWEEN 0 AND 3 OR p_duration_s IS NULL OR p_duration_s NOT BETWEEN 1 AND 3600 THEN
        RAISE EXCEPTION USING ERRCODE = '22023', MESSAGE = 'K12_BAD_PROFILE';
    END IF;
    SELECT * INTO STRICT s FROM pgagent_v30.sessions WHERE session_id = p_session AND active FOR UPDATE;
    SELECT sb.* INTO STRICT b FROM pgagent_v30.session_binding sb JOIN pg_roles l ON l.oid = sb.login_oid
    WHERE sb.session_id = p_session AND sb.principal_id = s.principal_id AND sb.active
      AND sb.login_name = p_login AND l.rolname = p_login AND l.rolcanlogin
      AND NOT (l.rolsuper OR l.rolcreaterole OR l.rolcreatedb OR l.rolreplication OR l.rolbypassrls)
      AND pg_has_role(l.oid, 'pgagent_v30_command'::regrole, 'USAGE') FOR SHARE OF sb;
    FOR slot IN 1..6 LOOP
        material := material || set_byte('\x00'::bytea, 0, slot) || substring(p_leaves FROM 1 + (slot-1)*32 FOR 32);
    END LOOP;
    id := substring(sha256(material) FROM 1 FOR 16);
    INSERT INTO pgagent_v30.start_profile VALUES
        (p_session, s.principal_id, s.workspace_id, b.login_oid, b.login_name, id, p_leaves, p_ceiling, p_duration_s);
    RETURN id;
END
$fn$;

CREATE FUNCTION pgagent_v30.start_v1(session_id uuid, request_key text, request_frame bytea)
RETURNS TABLE(status text, code text, result_frame bytea)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $fn$
DECLARE
    sid ALIAS FOR $1;
    rk ALIAS FOR $2;
    envelope ALIAS FOR $3;
    s pgagent_v30.sessions%ROWTYPE;
    p pgagent_v30.start_profile%ROWTYPE;
    prior pgagent_v30.command_request%ROWTYPE;
    wire bytea;
    publication_id bytea;
    supplied_input bytea;
    input_material bytea;
    profile_id bytea;
    bundle bytea;
    graph bytea;
    mask integer;
    rid uuid;
    producer uuid;
    history_seq bigint;
    dig bytea;
    slot_octet bytea;
    location bytea;
    pin_material bytea;
    slot_requirement text;
    out_frame bytea;
    slots text[] := ARRAY['policy','model','tool-a','tool-b','wit','golden','input','bundle'];
    no_publication constant bytea := decode(repeat('00', 16), 'hex');
BEGIN
    -- Session is the first business lock. Authorize before examining any receipt.
    SELECT * INTO s FROM pgagent_v30.sessions q WHERE q.session_id = sid AND q.active FOR UPDATE OF q;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text, 'UNAVAILABLE'::text, NULL::bytea; RETURN; END IF;
    SELECT sp.* INTO p FROM pgagent_v30.start_profile sp
    JOIN pgagent_v30.session_binding b ON b.session_id = sp.session_id AND b.login_oid = sp.login_oid
    JOIN pg_roles l ON l.oid = b.login_oid AND l.rolname = b.login_name
    WHERE sp.session_id = sid AND sp.workspace_id = s.workspace_id AND sp.principal_id = s.principal_id
      AND b.principal_id = s.principal_id AND b.active AND b.login_name = sp.login_name
      AND l.rolcanlogin AND l.rolname = session_user FOR SHARE OF b, sp;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text, 'UNAVAILABLE'::text, NULL::bytea; RETURN; END IF;
    IF rk IS NULL OR rk COLLATE "C" !~ '^[a-zA-Z0-9._-]{1,64}$' OR envelope IS NULL OR octet_length(envelope) <> 331 THEN
        RETURN QUERY SELECT 'rejected'::text, 'INVALID_REQUEST'::text, NULL::bytea; RETURN;
    END IF;
    wire := substring(envelope FROM 6 FOR 54);
    mask := get_byte(wire,53);
    IF substring(envelope FROM 1 FOR 5) <> '\x4b31324101'::bytea OR
       substring(wire FROM 1 FOR 3) <> '\x840150'::bytea OR
       substring(wire FROM 20 FOR 2) <> '\x5820'::bytea OR mask > 3 THEN
        RETURN QUERY SELECT 'rejected'::text, 'INVALID_REQUEST'::text, NULL::bytea; RETURN;
    END IF;
    profile_id := substring(wire FROM 4 FOR 16);
    IF profile_id <> p.profile_id OR (mask & p.ceiling) <> mask THEN
        RETURN QUERY SELECT 'rejected'::text, 'POLICY_DENIED'::text, NULL::bytea; RETURN;
    END IF;
    SELECT * INTO prior FROM pgagent_v30.command_request q
    WHERE q.session_id = sid AND q.principal_id = s.principal_id AND q.request_key = rk;
    IF FOUND THEN
        IF prior.operation <> 'start' OR prior.request_frame <> wire THEN
            RETURN QUERY SELECT 'conflict'::text, 'CONFLICT'::text, NULL::bytea;
        ELSE
            RETURN QUERY SELECT 'replay'::text, NULL::text, prior.result_frame;
        END IF;
        RETURN;
    END IF;
    publication_id := substring(envelope FROM 60 FOR 16);
    supplied_input := substring(envelope FROM 268 FOR 32);
    IF publication_id = no_publication OR substring(envelope FROM 76 FOR 192) <> p.leaves OR
       supplied_input <> substring(wire FROM 22 FOR 32) THEN
        RETURN QUERY SELECT 'rejected'::text, 'ARTIFACT_BLOCKED'::text, NULL::bytea; RETURN;
    END IF;
    bundle := '\x4b31324701'::bytea || profile_id || set_byte('\x00'::bytea, 0, mask);
    FOR slot IN 1..7 LOOP
        dig := CASE WHEN slot <= 6 THEN substring(p.leaves FROM 1+(slot-1)*32 FOR 32) ELSE supplied_input END;
        bundle := bundle || set_byte('\x00'::bytea,0,slot) || dig;
    END LOOP;
    graph := sha256(bundle);
    IF graph <> substring(envelope FROM 300 FOR 32) THEN
        RETURN QUERY SELECT 'rejected'::text, 'ARTIFACT_BLOCKED'::text, NULL::bytea; RETURN;
    END IF;
    IF EXISTS (SELECT 1 FROM pgagent_v30.runs q WHERE q.session_id=sid AND q.stage NOT IN ('succeeded','failed','cancelled')) THEN
        RETURN QUERY SELECT 'rejected'::text, 'ACTIVE_RUN'::text, NULL::bytea; RETURN;
    END IF;

    rid := gen_random_uuid();
    producer := gen_random_uuid();
    INSERT INTO pgagent_v30.runs
        (run_id,session_id,stage,revision,fact_hi,required_consumer,required_requirement,deadline)
    VALUES (rid,sid,'deciding',1,1,'agent','bundle',clock_timestamp()+make_interval(secs => p.duration_s));
    FOR slot IN 1..8 LOOP
        slot_requirement := slots[slot];
        dig := CASE WHEN slot <= 6 THEN substring(p.leaves FROM 1+(slot-1)*32 FOR 32)
                    WHEN slot = 7 THEN supplied_input ELSE graph END;
        location := CASE WHEN slot <= 6 THEN no_publication ELSE publication_id END;
        slot_octet := set_byte('\x00'::bytea,0,slot);
        pin_material := '\x4b31324201'::bytea || slot_octet || profile_id ||
                        set_byte('\x00'::bytea,0,mask) || dig || location;
        INSERT INTO pgagent_v30.run_pin VALUES (rid,'agent',slot_requirement,dig,pin_material);
        IF NOT EXISTS (SELECT 1 FROM pgagent_v30.run_pin q WHERE q.run_id=rid AND q.consumer='agent'
             AND q.requirement=slot_requirement AND q.artifact_digest=dig AND q.pin_frame=pin_material) THEN
            RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K12_PIN_WRITE_INCOMPLETE';
        END IF;
    END LOOP;
    input_material := '\x4b31324901'::bytea || supplied_input;
    INSERT INTO pgagent_v30.input_snapshot VALUES (rid,'agent','input',input_material,sha256(input_material));
    INSERT INTO pgagent_v30.run_fact VALUES (rid,1,producer,'started',wire);
    INSERT INTO pgagent_v30.decision (run_id,point_no,trigger_fact_seq,revision,status) VALUES (rid,1,1,1,'open');
    UPDATE pgagent_v30.sessions q SET record_hi=q.record_hi+1 WHERE q.session_id=sid RETURNING q.record_hi INTO STRICT history_seq;
    INSERT INTO pgagent_v30.session_record VALUES (sid,history_seq,rid,producer);
    IF (SELECT count(*) FROM pgagent_v30.run_pin q WHERE q.run_id=rid) <> 8 OR
       NOT EXISTS (SELECT 1 FROM pgagent_v30.input_snapshot q WHERE q.run_id=rid AND q.consumer='agent' AND q.requirement='input' AND q.input_frame=input_material) OR
       NOT EXISTS (SELECT 1 FROM pgagent_v30.session_record q WHERE q.session_id=sid AND q.session_seq=history_seq AND q.run_id=rid AND q.producer_id=producer) OR
       NOT EXISTS (SELECT 1 FROM pgagent_v30.decision q WHERE q.run_id=rid AND q.point_no=1 AND q.trigger_fact_seq=1 AND q.revision=1 AND q.status='open' AND q.binding IS NULL) THEN
        RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K12_START_WRITE_INCOMPLETE';
    END IF;
    out_frame := '\x4b31325201'::bytea || uuid_send(rid) || '\x01'::bytea || wire || publication_id || graph;
    INSERT INTO pgagent_v30.command_request VALUES (s.principal_id,sid,rk,'start',wire,sha256(wire),out_frame);
    RETURN QUERY SELECT 'accepted'::text, NULL::text, out_frame;
END
$fn$;

-- The role is the trusted Unix host, not the CLI. Only an authorized host can
-- look up the internal result to reopen exactly its original publication batch.
CREATE FUNCTION pgagent_v30.status_v1(p_session uuid, p_key text)
RETURNS TABLE(status text, code text, result_frame bytea)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $fn$
DECLARE
    principal uuid;
    saved bytea;
    wire bytea;
    rid uuid;
    publication_id bytea;
    graph bytea;
BEGIN
    SELECT s.principal_id INTO principal FROM pgagent_v30.sessions s
    JOIN pgagent_v30.start_profile p ON p.session_id = s.session_id AND p.workspace_id = s.workspace_id
        AND p.principal_id = s.principal_id
    JOIN pgagent_v30.session_binding b ON b.session_id = s.session_id AND b.principal_id = s.principal_id
        AND b.login_oid = p.login_oid AND b.login_name = p.login_name
    JOIN pg_roles l ON l.oid = b.login_oid AND l.rolname = b.login_name
    WHERE s.session_id = p_session AND s.active AND b.active AND l.rolcanlogin AND l.rolname = session_user;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text, 'UNAVAILABLE'::text, NULL::bytea; RETURN; END IF;
    SELECT q.result_frame,q.request_frame INTO saved,wire FROM pgagent_v30.command_request q
    WHERE q.session_id=p_session AND q.request_key=p_key AND q.principal_id=principal AND q.operation='start';
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text, 'ABSENT'::text, NULL::bytea; RETURN; END IF;
    IF octet_length(saved) <> 124 OR substring(saved FROM 1 FOR 5) <> '\x4b31325201'::bytea
       OR substring(saved FROM 22 FOR 1) <> '\x01'::bytea OR substring(saved FROM 23 FOR 54) <> wire THEN
        RETURN QUERY SELECT 'rejected'::text, 'ARTIFACT_BLOCKED'::text, NULL::bytea; RETURN;
    END IF;
    rid := encode(substring(saved FROM 6 FOR 16),'hex')::uuid;
    publication_id := substring(saved FROM 77 FOR 16);
    graph := substring(saved FROM 93 FOR 32);
    IF NOT EXISTS (SELECT 1 FROM pgagent_v30.runs r JOIN pgagent_v30.run_pin a ON a.run_id=r.run_id
         JOIN pgagent_v30.run_pin i ON i.run_id=r.run_id
         JOIN pgagent_v30.input_snapshot q ON q.run_id=i.run_id AND q.consumer=i.consumer AND q.requirement=i.requirement
         JOIN pgagent_v30.decision d ON d.run_id=r.run_id AND d.point_no=1
         WHERE r.run_id=rid AND r.session_id=p_session AND a.consumer='agent' AND a.requirement='bundle'
           AND i.consumer='agent' AND i.requirement='input' AND a.artifact_digest=graph
           AND i.artifact_digest=substring(wire FROM 22 FOR 32)
           AND substring(a.pin_frame FROM 56 FOR 16)=publication_id
           AND substring(i.pin_frame FROM 56 FOR 16)=publication_id) THEN
        RETURN QUERY SELECT 'rejected'::text, 'ARTIFACT_BLOCKED'::text, NULL::bytea; RETURN;
    END IF;
    RETURN QUERY SELECT 'accepted'::text, NULL::text, saved;
END
$fn$;

REVOKE ALL ON pgagent_v30.start_profile FROM PUBLIC, pgagent_v30_command, pgagent_v30_readonly;
REVOKE ALL ON FUNCTION pgagent_v30.register_start_profile_v1(uuid,name,bytea,integer,integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION pgagent_v30.start_v1(uuid,text,bytea), pgagent_v30.status_v1(uuid,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_v30.start_v1(uuid,text,bytea), pgagent_v30.status_v1(uuid,text) TO pgagent_v30_command;
RESET ROLE;
