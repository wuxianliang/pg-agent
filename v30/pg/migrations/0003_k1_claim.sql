-- K1.3: Started-point claim, exact frozen input, and irreversible pure-evaluation charge.
-- Encoding and synthetic deployment rules: v30/kernel/claim/contract.md.
SET LOCAL search_path = pg_catalog, pg_temp;
DO $install$
DECLARE lineage text;
BEGIN
    IF to_regclass('pgagent_v30.start_profile') IS NULL THEN
        RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K13_REQUIRES_0002';
    END IF;
    SELECT c.system_identifier::text || ':' || d.oid::text INTO STRICT lineage
    FROM pg_control_system() c CROSS JOIN pg_database d WHERE d.datname=current_database();
    SET LOCAL ROLE pgagent_v30_owner;
    EXECUTE format('CREATE FUNCTION pgagent_v30.k13_lineage() RETURNS text LANGUAGE sql IMMUTABLE '
                   'SET search_path=pg_catalog,pg_temp AS %L', format('SELECT %L::text', lineage));
    RESET ROLE;
END
$install$;
SET LOCAL ROLE pgagent_v30_owner;

-- Shortest unsigned head for the deliberately bounded PG numeric subset.
CREATE FUNCTION pgagent_v30.k13_head(m integer, n bigint) RETURNS bytea
LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
SELECT CASE WHEN n<0 OR m NOT BETWEEN 0 AND 5 THEN NULL
    WHEN n<24 THEN set_byte('\x00'::bytea,0,m*32+n::integer)
    WHEN n<256 THEN set_byte('\x00'::bytea,0,m*32+24) || substring(int8send(n) FROM 8)
    WHEN n<65536 THEN set_byte('\x00'::bytea,0,m*32+25) || substring(int8send(n) FROM 7)
    WHEN n<=4294967295 THEN set_byte('\x00'::bytea,0,m*32+26) || substring(int8send(n) FROM 5)
    ELSE set_byte('\x00'::bytea,0,m*32+27) || int8send(n) END
$fn$;

CREATE FUNCTION pgagent_v30.k13_blob(m integer, value bytea) RETURNS bytea
LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
SELECT pgagent_v30.k13_head(m,octet_length(value)) || value
$fn$;

CREATE FUNCTION pgagent_v30.k13_charge(
    profile bytea, attempt_no integer, bound bytea, offer_sha bytea
) RETURNS bytea LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
SELECT '\x4b31334501'::bytea || set_byte('\x00'::bytea,0,attempt_no) || bound || profile || offer_sha ||
       int8send(64000000::bigint) || int4send(250) ||
       int8send((3-attempt_no)*64000000::bigint) || int8send((2-attempt_no)*64000000::bigint)
$fn$;

CREATE FUNCTION pgagent_v30.claim_decision_v1(run_id uuid, point_no bigint, request_key text)
RETURNS TABLE(status text, code text, result_frame bytea)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    rid ALIAS FOR $1;
    pno ALIAS FOR $2;
    rk ALIAS FOR $3;
    sid uuid;
    s pgagent_v30.sessions%ROWTYPE;
    r pgagent_v30.runs%ROWTYPE;
    d pgagent_v30.decision%ROWTYPE;
    f pgagent_v30.run_fact%ROWTYPE;
    old pgagent_v30.command_request%ROWTYPE;
    ev pgagent_v30.evaluation%ROWTYPE;
    prior_found boolean;
    request_bytes bytea;
    graph bytea;
    policy_sha bytea;
    model_sha bytea;
    input_sha bytea;
    accounting_profile bytea;
    offer_bytes bytea;
    offer_sha bytea;
    projected_offers bytea;
    state_schema bytea;
    fact_sha bytea;
    budget_sha bytea;
    frozen_frame bytea;
    bound bytea;
    out_frame bytea;
    now_at timestamptz;
    deadline_ms bigint;
    left_ms bigint;
    model_allowed boolean;
    steps_left integer;
    tokens_left bigint;
    local_offer integer;
    offer_count integer;
    used integer := 0;
    next_try integer;
    runner_profile constant bytea := '\x1140d2ec3a2ed2d77b97552b3c09e75ac1bfea29261d9a6c1fa75b563942e03b'::bytea;
    bind_domain constant bytea := convert_to('pgagent:v30:point.binding:v1','UTF8') || '\x00'::bytea;
BEGIN
    IF rid IS NULL OR pno IS NULL OR pno <= 0 OR rk IS NULL OR rk COLLATE "C" !~ '^[a-zA-Z0-9._-]{1,64}$' THEN
        RETURN QUERY SELECT 'rejected'::text,'INVALID_REQUEST'::text,NULL::bytea; RETURN;
    END IF;
    -- The unlocked lookup only resolves the session to lock first; recheck run below.
    SELECT q.session_id INTO sid FROM pgagent_v30.runs q WHERE q.run_id=rid;
    SELECT q.* INTO s FROM pgagent_v30.sessions q WHERE q.session_id=sid AND q.active FOR SHARE OF q;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'UNAVAILABLE'::text,NULL::bytea; RETURN; END IF;
    PERFORM b.session_id FROM pgagent_v30.session_binding b JOIN pg_roles l ON l.oid=b.login_oid AND l.rolname=b.login_name
    WHERE b.session_id=sid AND b.principal_id=s.principal_id AND b.active AND l.rolcanlogin
      AND l.rolname=session_user FOR SHARE OF b;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'UNAVAILABLE'::text,NULL::bytea; RETURN; END IF;
    SELECT q.* INTO r FROM pgagent_v30.runs q WHERE q.run_id=rid AND q.session_id=sid FOR UPDATE OF q;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'UNAVAILABLE'::text,NULL::bytea; RETURN; END IF;
    SELECT q.* INTO d FROM pgagent_v30.decision q WHERE q.run_id=rid AND q.point_no=pno FOR UPDATE OF q;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'POINT_NOT_FOUND'::text,NULL::bytea; RETURN; END IF;
    now_at := clock_timestamp();
    IF now_at >= r.deadline OR d.status='expired' THEN
        RETURN QUERY SELECT 'rejected'::text,'DEADLINE'::text,NULL::bytea; RETURN;
    END IF;
    IF r.stage <> 'deciding' OR d.status <> 'open' OR d.revision <> r.revision THEN
        RETURN QUERY SELECT 'rejected'::text,'POINT_NOT_OPEN'::text,NULL::bytea; RETURN;
    END IF;
    request_bytes := '\x4b31334301'::bytea || uuid_send(rid) || int8send(pno);
    SELECT q.* INTO old FROM pgagent_v30.command_request q
    WHERE q.principal_id=s.principal_id AND q.session_id=sid AND q.request_key=rk;
    prior_found := FOUND;
    IF prior_found AND (old.operation <> 'claim_decision' OR old.request_frame <> request_bytes) THEN
        RETURN QUERY SELECT 'conflict'::text,'CONFLICT'::text,NULL::bytea; RETURN;
    END IF;
    -- K1.3's certified mapping is only the untouched, Started first point.
    -- Later card migrations may add mappings, never mutate an existing freeze.
    SELECT q.* INTO f FROM pgagent_v30.run_fact q WHERE q.run_id=rid AND q.fact_seq=d.trigger_fact_seq;
    IF pno<>1 OR NOT FOUND OR f.kind<>'started' OR f.fact_seq<>1 THEN
        RETURN QUERY SELECT 'rejected'::text,'UNSUPPORTED_FACT'::text,NULL::bytea; RETURN;
    END IF;
    SELECT
        (SELECT q.artifact_digest FROM pgagent_v30.run_pin q WHERE q.run_id=rid AND q.consumer='agent' AND q.requirement='bundle'),
        (SELECT q.artifact_digest FROM pgagent_v30.run_pin q WHERE q.run_id=rid AND q.consumer='agent' AND q.requirement='policy'),
        (SELECT q.artifact_digest FROM pgagent_v30.run_pin q WHERE q.run_id=rid AND q.consumer='agent' AND q.requirement='model'),
        (SELECT q.input_digest FROM pgagent_v30.input_snapshot q JOIN pgagent_v30.run_pin i USING (run_id,consumer,requirement)
         WHERE q.run_id=rid AND q.consumer='agent' AND q.requirement='input'
           AND q.input_frame='\x4b31324901'::bytea || i.artifact_digest)
      INTO graph,policy_sha,model_sha,input_sha;
    IF graph IS NULL OR policy_sha IS NULL OR model_sha IS NULL OR input_sha IS NULL THEN
        RETURN QUERY SELECT 'rejected'::text,'ARTIFACT_BLOCKED'::text,NULL::bytea; RETURN;
    END IF;
    IF model_sha='\xf2505e62fa5d78fc7b206ca2e942b6d0710fe685ddf053efae62aa0b511b9282'::bytea THEN
        steps_left:=8; tokens_left:=4096; model_allowed:=true;
    ELSIF model_sha='\x52ab98b958be9d38a16d9b9bcfb42eae6f1fd244aa1381ef34525df42d885d2f'::bytea THEN
        steps_left:=0; tokens_left:=0; model_allowed:=false;
    ELSE
        RETURN QUERY SELECT 'rejected'::text,'PROFILE_UNAUTHORIZED'::text,NULL::bytea; RETURN;
    END IF;
    accounting_profile:=sha256('\x4b31334401'::bytea || runner_profile || model_sha);
    SELECT count(*)::integer, coalesce(string_agg(q.offer_frame,''::bytea ORDER BY q.offer_id),''::bytea)
    INTO offer_count,offer_bytes FROM pgagent_v30.offer q WHERE q.run_id=rid AND q.point_no=pno;
    IF d.snapshot_frame IS NULL THEN
        IF d.current_try IS NOT NULL OR prior_found OR offer_count<>0 OR EXISTS
            (SELECT 1 FROM pgagent_v30.evaluation e WHERE e.run_id=rid AND e.point_no=pno) THEN
            RETURN QUERY SELECT 'rejected'::text,'CLAIM_STATE_INCONSISTENT'::text,NULL::bytea; RETURN;
        END IF;
        deadline_ms:=floor(extract(epoch FROM r.deadline)*1000);
        left_ms:=greatest(0,floor(extract(epoch FROM (r.deadline-now_at))*1000));
        IF deadline_ms<0 THEN RETURN QUERY SELECT 'rejected'::text,'DEADLINE'::text,NULL::bytea; RETURN; END IF;
        projected_offers:='\x80'::bytea;
        IF model_allowed AND steps_left>=1 AND tokens_left>=1024 AND left_ms>0 THEN
            -- Per-point local ID, not a global operation tag. Static model pin is the exact target.
            local_offer:=get_byte(sha256(uuid_send(rid)||int8send(pno)),0);
            offer_count:=1;
            offer_bytes:='\x4b31334f01'::bytea || int4send(local_offer) || '\x0000'::bytea || int4send(1)
                || int8send(1024) || model_sha || input_sha || int8send(deadline_ms) || '\x0100'::bytea;
            projected_offers:='\x8183'::bytea || pgagent_v30.k13_head(0,local_offer) || '\x82000001'::bytea;
        END IF;
        offer_sha:=sha256('\x4b31334c01'::bytea||int4send(offer_count)||offer_bytes);
        budget_sha:=sha256('\x4b31334201'::bytea||int4send(steps_left)||int8send(tokens_left)||int8send(left_ms)||model_sha);
        fact_sha:=sha256('\x4b31334601'::bytea||int8send(f.fact_seq)||uuid_send(f.producer_id)
                    ||pgagent_v30.k13_blob(3,convert_to(f.kind,'UTF8'))||pgagent_v30.k13_blob(2,f.private_frame));
        state_schema:=sha256(convert_to('pgagent:v30:policy-state:opaque:v1','UTF8'));
        frozen_frame := '\xb6000101'::bytea || pgagent_v30.k13_blob(3,convert_to(pgagent_v30.k13_lineage(),'UTF8'))
          || '\x02'::bytea || pgagent_v30.k13_blob(3,convert_to(s.principal_id::text,'UTF8'))
          || '\x03'::bytea || pgagent_v30.k13_blob(3,convert_to(s.workspace_id::text,'UTF8'))
          || '\x04'::bytea || pgagent_v30.k13_blob(3,convert_to(sid::text,'UTF8'))
          || '\x05'::bytea || pgagent_v30.k13_blob(3,convert_to(rid::text,'UTF8'))
          || '\x06'::bytea || pgagent_v30.k13_head(0,pno)
          || '\x07'::bytea || pgagent_v30.k13_head(0,d.revision)
          || '\x085820'::bytea || graph || '\x095820'::bytea || policy_sha
          || '\x0a5820'::bytea || state_schema || '\x0b5820'::bytea || sha256(r.state_frame)
          || '\x0c5820'::bytea || fact_sha || '\x0df6'::bytea || '\x0e5820'::bytea || offer_sha
          || '\x0f5820'::bytea || input_sha || '\x10'::bytea || pgagent_v30.k13_head(0,deadline_ms)
          || '\x115820'::bytea || budget_sha || '\x1283'::bytea || pgagent_v30.k13_head(0,steps_left)
          || pgagent_v30.k13_head(0,tokens_left) || pgagent_v30.k13_head(0,left_ms)
          || '\x138184000160f4'::bytea || '\x14'::bytea || projected_offers
          || '\x15'::bytea || pgagent_v30.k13_blob(2,r.state_frame);
        IF frozen_frame IS NULL OR octet_length(frozen_frame)>1048576 THEN
            RETURN QUERY SELECT 'rejected'::text,'FRAME_BOUNDS'::text,NULL::bytea; RETURN;
        END IF;
        bound:=sha256(bind_domain||frozen_frame);
    ELSE
        frozen_frame:=d.snapshot_frame;
        bound:=d.binding;
        offer_sha:=sha256('\x4b31334c01'::bytea||int4send(offer_count)||offer_bytes);
        IF bound IS DISTINCT FROM sha256(bind_domain||frozen_frame) OR offer_count>1 OR EXISTS (
            SELECT 1 FROM pgagent_v30.offer q WHERE q.run_id=rid AND q.point_no=pno AND
             (octet_length(q.offer_frame)<>97 OR substring(q.offer_frame FROM 6 FOR 4)<>substring(int8send(q.offer_id) FROM 5))
        ) THEN
            RETURN QUERY SELECT 'rejected'::text,'FROZEN_STATE_INCONSISTENT'::text,NULL::bytea; RETURN;
        END IF;
        FOR ev IN SELECT e.* FROM pgagent_v30.evaluation e WHERE e.run_id=rid AND e.point_no=pno ORDER BY e.try_no LOOP
            used:=used+1;
            IF ev.try_no<>used OR ev.charge_frame IS DISTINCT FROM pgagent_v30.k13_charge(accounting_profile,used,bound,offer_sha) THEN
                RETURN QUERY SELECT 'rejected'::text,'CLAIM_LEDGER_INCONSISTENT'::text,NULL::bytea; RETURN;
            END IF;
        END LOOP;
        IF used=0 OR d.current_try IS DISTINCT FROM used THEN
            RETURN QUERY SELECT 'rejected'::text,'CLAIM_LEDGER_INCONSISTENT'::text,NULL::bytea; RETURN;
        END IF;
        IF prior_found THEN
            IF octet_length(old.result_frame)<>38+octet_length(frozen_frame) OR
               substring(old.result_frame FROM 1 FOR 5)<>'\x4b31335201'::bytea OR
               get_byte(old.result_frame,5) NOT BETWEEN 1 AND used OR
               substring(old.result_frame FROM 7 FOR 32)<>bound OR
               substring(old.result_frame FROM 39)<>frozen_frame THEN
                RETURN QUERY SELECT 'rejected'::text,'CLAIM_RECEIPT_INCONSISTENT'::text,NULL::bytea;
            ELSE
                RETURN QUERY SELECT 'replay'::text,NULL::text,old.result_frame;
            END IF;
            RETURN;
        END IF;
    END IF;
    IF used>=2 THEN RETURN QUERY SELECT 'rejected'::text,'TRY_LIMIT'::text,NULL::bytea; RETURN; END IF;
    IF clock_timestamp()>=r.deadline THEN RETURN QUERY SELECT 'rejected'::text,'DEADLINE'::text,NULL::bytea; RETURN; END IF;
    next_try := used+1;
    IF used=0 AND offer_count=1 THEN
        INSERT INTO pgagent_v30.offer VALUES (rid,pno,local_offer,offer_bytes);
    END IF;
    INSERT INTO pgagent_v30.evaluation VALUES (rid,pno,next_try,
        pgagent_v30.k13_charge(accounting_profile,next_try,bound,offer_sha));
    IF used=0 THEN
        UPDATE pgagent_v30.decision q SET snapshot_frame=frozen_frame,binding=bound,current_try=next_try
        WHERE q.run_id=rid AND q.point_no=pno;
    ELSE
        UPDATE pgagent_v30.decision q SET current_try=next_try WHERE q.run_id=rid AND q.point_no=pno;
    END IF;
    out_frame := '\x4b31335201'::bytea || set_byte('\x00'::bytea,0,next_try) || bound || frozen_frame;
    INSERT INTO pgagent_v30.command_request VALUES (s.principal_id,sid,rk,'claim_decision',request_bytes,sha256(request_bytes),out_frame);
    RETURN QUERY SELECT 'accepted'::text,NULL::text,out_frame;
END
$fn$;

REVOKE ALL ON FUNCTION pgagent_v30.k13_lineage(), pgagent_v30.k13_head(integer,bigint),
    pgagent_v30.k13_blob(integer,bytea), pgagent_v30.k13_charge(bytea,integer,bytea,bytea),
    pgagent_v30.claim_decision_v1(uuid,bigint,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_v30.claim_decision_v1(uuid,bigint,text) TO pgagent_v30_evaluation;
RESET ROLE;
