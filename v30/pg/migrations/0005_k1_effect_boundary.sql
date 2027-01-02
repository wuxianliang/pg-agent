-- K1.5: single synthetic owner generation. Install transactionally after 0004.
SET LOCAL search_path=pg_catalog,pg_temp;
DO $install$
BEGIN
    IF to_regprocedure('pgagent_v30.accept_v1(uuid,bigint,integer,bigint,bytea,bytea,bigint,bytea,text)') IS NULL
       OR to_regprocedure('pgagent_v30.k14_balanced(uuid)') IS NULL
       OR to_regclass('pgagent_v30.accept_once') IS NULL OR to_regclass('pgagent_v30.accept_profile') IS NULL
       OR to_regclass('pgagent_v30.run_budget') IS NULL OR to_regclass('pgagent_v30.budget_hold') IS NULL THEN
        RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K15_REQUIRES_0004';
    END IF;
    IF to_regprocedure('pgagent_v30.claim_effect_v1(uuid,text)') IS NOT NULL
       OR to_regprocedure('pgagent_v30.authorize_once_v1(uuid,integer,bigint,bigint,bytea,text)') IS NOT NULL THEN
        RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K15_WRITER_ALREADY_PRESENT';
    END IF;
END
$install$;
SET LOCAL ROLE pgagent_v30_owner;

-- Provisioned in the private deployment by the owner, not by the execution login.
-- There is no activation/rotation/reclaim API in K1.5.
CREATE TABLE pgagent_v30.execution_owner (
    session_id uuid PRIMARY KEY REFERENCES pgagent_v30.sessions,
    login_oid oid NOT NULL,
    login_name name NOT NULL,
    owner_id uuid NOT NULL UNIQUE,
    owner_epoch bigint NOT NULL CHECK (owner_epoch>0),
    FOREIGN KEY (session_id,login_oid) REFERENCES pgagent_v30.session_binding (session_id,login_oid)
);
CREATE INDEX effect_ready_due ON pgagent_v30.effect (run_id,available_at,point_no,ordinal,effect_id)
    WHERE state='ready';

-- No credentials are projected. Compare the authenticated session user; SET ROLE
-- or a claimed UUID from a caller is not owner identity.
CREATE FUNCTION pgagent_v30.k15_owner(sid uuid) RETURNS SETOF pgagent_v30.execution_owner
LANGUAGE sql STABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
    SELECT o.* FROM pgagent_v30.execution_owner o JOIN pgagent_v30.sessions s USING (session_id)
      JOIN pgagent_v30.session_binding b USING (session_id,login_oid,login_name)
      JOIN pg_roles l ON l.oid=b.login_oid AND l.rolname=b.login_name
    WHERE o.session_id=sid AND s.active AND b.active AND b.principal_id=s.principal_id AND l.rolcanlogin
      AND l.rolname=session_user AND pg_has_role(l.oid,'pgagent_v30_execution'::regrole,'USAGE')
$fn$;

-- Reconstruct the closed K1.4 request and the K1.2 bundle, not mutable current
-- context. Callers serialize writes by run; the read-only witness uses one MVCC snapshot.
CREATE FUNCTION pgagent_v30.k15_payload(rid uuid,eid uuid) RETURNS bytea
LANGUAGE plpgsql STABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    r pgagent_v30.runs%ROWTYPE;
    e pgagent_v30.effect%ROWTYPE;
    d pgagent_v30.decision%ROWTYPE;
    o pgagent_v30.offer%ROWTYPE;
    accepted pgagent_v30.accept_once%ROWTYPE;
    deploy pgagent_v30.start_profile%ROWTYPE;
    profile pgagent_v30.accept_profile%ROWTYPE;
    row_pin pgagent_v30.run_pin%ROWTYPE;
    member pgagent_v30.batch_member%ROWTYPE;
    hold pgagent_v30.budget_hold%ROWTYPE;
    start_wire bytea;
    leaves bytea;
    graph_material bytea;
    graph_digest bytea;
    input_leaf bytea;
    input_ref bytea;
    pub_id bytea;
    dig bytea;
    slot bytea;
    family integer;
    deadline_ms bigint;
    effect_body bytea;
    member_bytes bytea;
    descriptors bytea:=''::bytea;
    member_count integer:=0;
    fact_frame bytea;
    mask integer;
    expected bytea;
    request_bytes bytea;
    prices bigint[];
    caps bigint[];
    dims constant text[]:=ARRAY['steps','tokens','tool_calls'];
    slots constant text[]:=ARRAY['policy','model','tool-a','tool-b','wit','golden','input','bundle'];
    zero_id constant bytea:=decode(repeat('00',16),'hex');
    model_normal constant bytea:='\xf2505e62fa5d78fc7b206ca2e942b6d0710fe685ddf053efae62aa0b511b9282';
    tool_a constant bytea:='\x405e1bec5a673d31f1f18f00d8e3187e743920854ea2113ae97859a7d85e73eb';
    tool_b constant bytea:='\x25e77d7671cc05051e37efb9bc1b38ccb111d759379bddaccbc61fba0c174daf';
BEGIN
    SELECT q.* INTO e FROM pgagent_v30.effect q WHERE q.effect_id=eid AND q.run_id=rid;
    IF NOT FOUND OR e.ordinal NOT BETWEEN 1 AND 2 THEN RETURN NULL; END IF;
    SELECT q.* INTO r FROM pgagent_v30.runs q WHERE q.run_id=rid AND q.stage='executing'
        AND q.required_consumer='agent' AND q.required_requirement='bundle';
    IF NOT FOUND THEN RETURN NULL; END IF;
    SELECT q.* INTO d FROM pgagent_v30.decision q WHERE (q.run_id,q.point_no)=(rid,e.point_no)
        AND q.status='consumed' AND q.accepted_try IS NOT NULL AND q.accepted_offer IS NOT NULL;
    IF NOT FOUND OR d.binding IS DISTINCT FROM sha256(convert_to('pgagent:v30:point.binding:v1','UTF8')||'\x00'::bytea||d.snapshot_frame)
        THEN RETURN NULL; END IF;
    SELECT q.* INTO accepted FROM pgagent_v30.accept_once q WHERE (q.run_id,q.point_no)=(rid,e.point_no);
    IF NOT FOUND OR substring(accepted.result_frame FROM 1 FOR 38)<>'\x4b3134520101'::bytea||d.binding
        OR substring(accepted.result_frame FROM 43+16*(e.ordinal-1) FOR 16)<>uuid_send(eid)
        OR NOT EXISTS (SELECT FROM pgagent_v30.run_fact f WHERE (f.run_id,f.fact_seq)=(rid,accepted.fact_seq)
             AND f.kind='accepted' AND f.private_frame='\x4b31344101'::bytea||int4send(octet_length(accepted.proposal_frame))
                 ||accepted.proposal_frame||accepted.result_frame) THEN RETURN NULL;
    END IF;
    SELECT q.* INTO o FROM pgagent_v30.offer q WHERE (q.run_id,q.point_no,q.offer_id)=(rid,e.point_no,d.accepted_offer);
    IF NOT FOUND OR octet_length(o.offer_frame) NOT BETWEEN 10 AND 9000 THEN RETURN NULL; END IF;
    family:=get_byte(o.offer_frame,9);
    IF family NOT IN (0,1) THEN RETURN NULL; END IF;
    SELECT q.* INTO deploy FROM pgagent_v30.start_profile q JOIN pgagent_v30.sessions s USING (session_id)
        WHERE q.session_id=r.session_id AND q.principal_id=s.principal_id AND q.workspace_id=s.workspace_id;
    leaves:=deploy.leaves;
    SELECT f.private_frame INTO start_wire FROM pgagent_v30.run_fact f
        WHERE f.run_id=rid AND f.fact_seq=1 AND f.kind='started';
    IF leaves IS NULL OR octet_length(start_wire) IS DISTINCT FROM 54 OR substring(start_wire FROM 1 FOR 3)<>'\x840150'::bytea
       OR substring(start_wire FROM 4 FOR 16)<>deploy.profile_id OR substring(start_wire FROM 20 FOR 2)<>'\x5820'::bytea THEN RETURN NULL; END IF;
    mask:=get_byte(start_wire,53);
    IF mask>3 OR (mask & deploy.ceiling)<>mask THEN RETURN NULL; END IF;
    input_leaf:=substring(start_wire FROM 22 FOR 32);
    SELECT substring(q.pin_frame FROM 56 FOR 16) INTO pub_id FROM pgagent_v30.run_pin q WHERE q.run_id=rid
        AND q.consumer='agent' AND q.requirement='input' AND octet_length(q.pin_frame)=71;
    IF pub_id IS NULL OR pub_id=zero_id THEN RETURN NULL; END IF;
    graph_material:='\x4b31324701'::bytea||deploy.profile_id||set_byte('\x00'::bytea,0,mask);
    FOR i IN 1..8 LOOP
        IF i=8 THEN graph_digest:=sha256(graph_material); END IF;
        dig:=CASE WHEN i<=6 THEN substring(leaves FROM 1+(i-1)*32 FOR 32) WHEN i=7 THEN input_leaf ELSE graph_digest END;
        slot:=set_byte('\x00'::bytea,0,i);
        IF i<8 THEN graph_material:=graph_material||slot||dig; END IF;
        SELECT q.* INTO row_pin FROM pgagent_v30.run_pin q WHERE q.run_id=rid AND q.consumer='agent' AND q.requirement=slots[i];
        IF NOT FOUND OR row_pin.artifact_digest<>dig OR row_pin.pin_frame<>'\x4b31324201'::bytea||slot||deploy.profile_id
             ||set_byte('\x00'::bytea,0,mask)||dig||(CASE WHEN i<7 THEN zero_id ELSE pub_id END) THEN RETURN NULL; END IF;
    END LOOP;
    IF (SELECT count(*) FROM pgagent_v30.run_pin p WHERE p.run_id=rid)<>8
        OR substring(accepted.proposal_frame FROM 74 FOR 32)<>substring(leaves FROM 1 FOR 32) THEN RETURN NULL; END IF;
    SELECT q.input_digest INTO input_ref FROM pgagent_v30.input_snapshot q WHERE q.run_id=rid AND q.consumer='agent'
        AND q.requirement='input' AND q.input_frame='\x4b31324901'::bytea||input_leaf;
    IF NOT FOUND OR substring(leaves FROM 33 FOR 32)<>model_normal THEN RETURN NULL; END IF;
    SELECT q.* INTO profile FROM pgagent_v30.accept_profile q WHERE q.run_id=rid;
    IF (FOUND AND (profile.bundle_digest<>graph_digest OR profile.tool_cap>((mask & 1)+(mask >> 1))))
        OR (family=1 AND NOT coalesce(profile.tool_cap>0,false)) THEN RETURN NULL; END IF;
    caps:=ARRAY[coalesce(profile.step_cap,8),coalesce(profile.token_cap,4096),coalesce(profile.tool_cap,0)];
    deadline_ms:=floor(extract(epoch FROM r.deadline)*1000);
    IF family=0 THEN
        IF e.ordinal<>1 OR e.point_no<>1 OR d.trigger_fact_seq<>1 OR substring(leaves FROM 33 FOR 32)<>model_normal THEN RETURN NULL; END IF;
        expected:='\x4b31334f01'::bytea||substring(int8send(o.offer_id) FROM 5)||'\x0000'::bytea
            ||int4send(1)||int8send(1024::bigint)||model_normal||input_ref||int8send(deadline_ms)||'\x0100'::bytea;
        effect_body:=expected; prices:=ARRAY[1,1024,0]::bigint[];
    ELSE
        SELECT f.private_frame INTO fact_frame FROM pgagent_v30.run_fact f WHERE f.run_id=rid
            AND f.fact_seq=d.trigger_fact_seq AND f.kind='model-batch';
        IF NOT FOUND OR d.trigger_fact_seq>4294967295 THEN RETURN NULL; END IF;
        FOR member IN SELECT m.* FROM pgagent_v30.batch_member m WHERE (m.run_id,m.point_no,m.offer_id)=(rid,e.point_no,o.offer_id)
          ORDER BY m.ordinal LOOP
            member_count:=member_count+1;
            IF member_count<>member.ordinal OR (mask & (1 << (member.slot-3)))=0
                OR member.target_digest<>(CASE WHEN member.slot=3 THEN tool_a ELSE tool_b END)
                OR member.target_digest<>substring(leaves FROM 1+(member.slot-1)*32 FOR 32) THEN RETURN NULL; END IF;
            member_bytes:=int4send(member.ordinal)||set_byte('\x00'::bytea,0,member.slot)||member.target_digest
                ||int4send(octet_length(member.argument))||member.argument||int8send(1::bigint)||int8send(0::bigint)||int8send(1::bigint);
            descriptors:=descriptors||member_bytes;
            IF member.ordinal=e.ordinal THEN effect_body:=member_bytes; END IF;
        END LOOP;
        IF effect_body IS NULL THEN RETURN NULL; END IF;
        expected:='\x4b31344f01'::bytea||substring(int8send(o.offer_id) FROM 5)||'\x01'::bytea
            ||int8send(deadline_ms)||'\x0100'::bytea||sha256(fact_frame)||substring(int8send(d.trigger_fact_seq) FROM 5)
            ||int4send(member_count)||descriptors;
        prices:=ARRAY[1,0,1]::bigint[];
    END IF;
    IF o.offer_frame<>expected OR NOT pgagent_v30.k14_balanced(rid) THEN RETURN NULL; END IF;
    FOR i IN 1..3 LOOP
        IF NOT EXISTS (SELECT FROM pgagent_v30.run_budget b WHERE (b.run_id,b.unit,b.cap)=(rid,dims[i],caps[i])) THEN RETURN NULL; END IF;
        SELECT h.* INTO hold FROM pgagent_v30.budget_hold h WHERE (h.run_id,h.point_no,h.ordinal,h.unit)=(rid,e.point_no,e.ordinal,dims[i])
            AND h.purpose='member';
        IF prices[i]>0 THEN
            IF NOT FOUND OR hold.reserved<>prices[i] OR hold.held<>prices[i] THEN RETURN NULL; END IF;
        ELSIF FOUND THEN RETURN NULL;
        END IF;
    END LOOP;
    request_bytes:='\x4b31345101'::bytea||d.binding||sha256(expected)||set_byte('\x00'::bytea,0,family)||int4send(e.ordinal)
        ||int4send(octet_length(effect_body))||effect_body;
    IF e.request_frame<>request_bytes OR e.reservation_frame<>'\x4b31344801'::bytea
       ||int8send(prices[1])||int8send(prices[2])||int8send(prices[3]) THEN RETURN NULL; END IF;
    RETURN sha256(request_bytes)||start_wire||pub_id||graph_digest||leaves||int4send(octet_length(request_bytes))||request_bytes;
END
$fn$;

CREATE FUNCTION pgagent_v30.k15_frame(e pgagent_v30.effect,a pgagent_v30.attempt,sid uuid,kind bytea,payload bytea)
RETURNS bytea LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
    SELECT '\x4b3135'::bytea||kind||'\x01'::bytea||uuid_send(sid)||uuid_send(e.run_id)||uuid_send(e.effect_id)
        ||uuid_send(a.owner_id)||int8send(e.point_no)||int4send(e.ordinal)||int4send(a.attempt_no)
        ||int8send(a.owner_epoch)||int8send(a.fence)||int8send(floor(extract(epoch FROM a.lease_until)*1000000)::bigint)||payload
$fn$;

CREATE FUNCTION pgagent_v30.claim_effect_v1(run_id uuid,request_key text)
RETURNS TABLE(status text,code text,result_frame bytea)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    rid ALIAS FOR $1; rk ALIAS FOR $2;
    sid uuid;
    s pgagent_v30.sessions%ROWTYPE;
    own pgagent_v30.execution_owner%ROWTYPE;
    r pgagent_v30.runs%ROWTYPE;
    e pgagent_v30.effect%ROWTYPE;
    a pgagent_v30.attempt%ROWTYPE;
    old pgagent_v30.command_request%ROWTYPE;
    p bytea;
    req bytea;
    reply bytea;
    now_at timestamptz;
BEGIN
    IF rid IS NULL OR rk IS NULL OR rk COLLATE "C" !~ '^[a-zA-Z0-9._-]{1,64}$' THEN
        RETURN QUERY SELECT 'rejected'::text,'INVALID_REQUEST'::text,NULL::bytea; RETURN;
    END IF;
    SELECT q.session_id INTO sid FROM pgagent_v30.runs q WHERE q.run_id=rid;
    SELECT q.* INTO s FROM pgagent_v30.sessions q WHERE q.session_id=sid AND q.active FOR UPDATE OF q;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'UNAVAILABLE'::text,NULL::bytea; RETURN; END IF;
    SELECT o.* INTO own FROM pgagent_v30.execution_owner o JOIN pgagent_v30.session_binding b USING (session_id,login_oid,login_name)
       WHERE o.session_id=sid AND b.active AND b.principal_id=s.principal_id AND b.login_name=session_user FOR SHARE OF o,b;
    IF NOT FOUND OR NOT EXISTS(SELECT FROM pgagent_v30.k15_owner(sid)) THEN
        RETURN QUERY SELECT 'rejected'::text,'UNAVAILABLE'::text,NULL::bytea; RETURN;
    END IF;
    SELECT q.* INTO r FROM pgagent_v30.runs q WHERE q.run_id=rid AND q.session_id=sid FOR UPDATE OF q;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'UNAVAILABLE'::text,NULL::bytea; RETURN; END IF;
    req:='\x4b31354401'::bytea||uuid_send(rid);
    SELECT q.* INTO old FROM pgagent_v30.command_request q WHERE (q.principal_id,q.session_id,q.request_key)=(s.principal_id,sid,rk);
    IF FOUND THEN
        IF old.operation<>'claim_effect' OR old.request_frame<>req THEN
            RETURN QUERY SELECT 'conflict'::text,'KEY_CONFLICT'::text,NULL::bytea;
        ELSE
            -- History is not another claim and cannot create a send permit.
            RETURN QUERY SELECT 'replay'::text,NULL::text,old.result_frame;
        END IF;
        RETURN;
    END IF;
    now_at:=clock_timestamp();
    IF r.stage<>'executing' OR now_at>=r.deadline THEN
        RETURN QUERY SELECT 'rejected'::text,'RUN_NOT_EXECUTABLE'::text,NULL::bytea; RETURN;
    END IF;
    SELECT q.* INTO e FROM pgagent_v30.effect q WHERE q.run_id=rid AND q.state='ready' AND q.available_at<=now_at
       AND NOT EXISTS (SELECT FROM pgagent_v30.attempt z WHERE z.effect_id=q.effect_id)
       ORDER BY q.available_at,q.point_no,q.ordinal,q.effect_id LIMIT 1 FOR UPDATE OF q SKIP LOCKED;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'NO_READY'::text,NULL::bytea; RETURN; END IF;
    p:=pgagent_v30.k15_payload(rid,e.effect_id);
    now_at:=clock_timestamp();
    IF p IS NULL OR now_at>=r.deadline THEN
        RETURN QUERY SELECT 'rejected'::text,'ACTION_BLOCKED'::text,NULL::bytea; RETURN;
    END IF;
    INSERT INTO pgagent_v30.attempt VALUES (e.effect_id,1,own.owner_id,own.owner_epoch,1,least(r.deadline,now_at+interval '60 seconds'))
        RETURNING * INTO STRICT a;
    UPDATE pgagent_v30.effect q SET state='claimed' WHERE q.effect_id=e.effect_id AND q.state='ready';
    IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K15_CLAIM_CAS'; END IF;
    reply:=pgagent_v30.k15_frame(e,a,sid,'\x43'::bytea,p);
    INSERT INTO pgagent_v30.command_request VALUES (s.principal_id,sid,rk,'claim_effect',req,sha256(req),reply);
    RETURN QUERY SELECT 'accepted'::text,NULL::text,reply;
END
$fn$;

CREATE FUNCTION pgagent_v30.authorize_once_v1(effect_id uuid,attempt_no integer,owner_epoch bigint,fence bigint,
    request_ref bytea,request_key text) RETURNS TABLE(status text,code text,result_frame bytea)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    eid ALIAS FOR $1; num ALIAS FOR $2; epoch ALIAS FOR $3; guard ALIAS FOR $4; wire ALIAS FOR $5; rk ALIAS FOR $6;
    sid uuid;
    rid uuid;
    s pgagent_v30.sessions%ROWTYPE;
    own pgagent_v30.execution_owner%ROWTYPE;
    r pgagent_v30.runs%ROWTYPE;
    e pgagent_v30.effect%ROWTYPE;
    a pgagent_v30.attempt%ROWTYPE;
    old pgagent_v30.command_request%ROWTYPE;
    p bytea;
    req bytea;
    reply bytea;
BEGIN
    IF eid IS NULL OR num IS DISTINCT FROM 1 OR epoch IS NULL OR epoch<=0 OR guard IS NULL OR guard<=0
        OR wire IS NULL OR octet_length(wire) NOT BETWEEN 79 AND 8192 OR rk IS NULL OR rk COLLATE "C" !~ '^[a-zA-Z0-9._-]{1,64}$' THEN
        RETURN QUERY SELECT 'rejected'::text,'INVALID_REQUEST'::text,NULL::bytea; RETURN;
    END IF;
    req:='\x4b31355801'::bytea||uuid_send(eid)||int4send(num)||int8send(epoch)||int8send(guard)||int4send(octet_length(wire))||wire;
    IF current_setting('transaction_read_only')::boolean THEN
        -- Deliberately no locking clause and no writer path in the observer transaction.
        -- The frame also rechecks live, currently eligible ownership and exact material.
        SELECT q.result_frame INTO reply FROM pgagent_v30.effect x JOIN pgagent_v30.runs y USING (run_id)
          JOIN pgagent_v30.sessions z USING (session_id) JOIN pgagent_v30.command_request q USING (session_id,principal_id)
          JOIN pgagent_v30.attempt t ON (t.effect_id,t.attempt_no)=(x.effect_id,num)
          JOIN pgagent_v30.send_authorization h ON (t.effect_id,t.attempt_no,t.owner_epoch,t.fence)=(h.effect_id,h.attempt_no,h.owner_epoch,h.fence)
          JOIN LATERAL pgagent_v30.k15_owner(z.session_id) own_live ON (t.owner_id,t.owner_epoch)=(own_live.owner_id,own_live.owner_epoch)
        WHERE x.effect_id=eid AND x.state='authorized' AND y.stage='executing' AND t.lease_until>statement_timestamp()
          AND y.deadline>statement_timestamp() AND t.owner_epoch=epoch AND t.fence=guard AND x.request_frame=wire
          AND h.request_digest=sha256(wire) AND q.request_key=rk AND q.operation='authorize_once' AND q.request_frame=req
          AND q.result_frame=pgagent_v30.k15_frame(x,t,z.session_id,'\x41'::bytea,pgagent_v30.k15_payload(y.run_id,eid));
        IF FOUND THEN RETURN QUERY SELECT 'replay'::text,'LIVE_WITNESS'::text,reply;
        ELSE RETURN QUERY SELECT 'rejected'::text,'AUTH_NOT_VISIBLE'::text,NULL::bytea;
        END IF;
        RETURN;
    END IF;
    SELECT x.run_id,y.session_id INTO rid,sid FROM pgagent_v30.effect x JOIN pgagent_v30.runs y USING (run_id) WHERE x.effect_id=eid;
    SELECT q.* INTO s FROM pgagent_v30.sessions q WHERE q.session_id=sid AND q.active FOR UPDATE OF q;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'UNAVAILABLE'::text,NULL::bytea; RETURN; END IF;
    SELECT o.* INTO own FROM pgagent_v30.execution_owner o JOIN pgagent_v30.session_binding b USING (session_id,login_oid,login_name)
       WHERE o.session_id=sid AND b.active AND b.principal_id=s.principal_id AND b.login_name=session_user FOR SHARE OF o,b;
    IF NOT FOUND OR NOT EXISTS(SELECT FROM pgagent_v30.k15_owner(sid)) THEN
        RETURN QUERY SELECT 'rejected'::text,'UNAVAILABLE'::text,NULL::bytea; RETURN;
    END IF;
    SELECT q.* INTO r FROM pgagent_v30.runs q WHERE q.run_id=rid AND q.session_id=sid FOR UPDATE OF q;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'UNAVAILABLE'::text,NULL::bytea; RETURN; END IF;
    SELECT q.* INTO e FROM pgagent_v30.effect q WHERE q.effect_id=eid AND q.run_id=rid FOR UPDATE OF q;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'UNAVAILABLE'::text,NULL::bytea; RETURN; END IF;
    SELECT q.* INTO old FROM pgagent_v30.command_request q WHERE (q.principal_id,q.session_id,q.request_key)=(s.principal_id,sid,rk);
    IF FOUND AND (old.operation<>'authorize_once' OR old.request_frame<>req) THEN
        RETURN QUERY SELECT 'conflict'::text,'KEY_CONFLICT'::text,NULL::bytea; RETURN;
    END IF;
    SELECT q.* INTO a FROM pgagent_v30.attempt q WHERE (q.effect_id,q.attempt_no)=(eid,num) FOR UPDATE OF q;
    IF NOT FOUND OR (a.owner_id,a.owner_epoch,a.fence) IS DISTINCT FROM (own.owner_id,epoch,guard)
        OR own.owner_epoch<>epoch THEN RETURN QUERY SELECT 'rejected'::text,'STALE_ATTEMPT'::text,NULL::bytea; RETURN; END IF;
    IF e.request_frame<>wire THEN RETURN QUERY SELECT 'rejected'::text,'REQUEST_MISMATCH'::text,NULL::bytea; RETURN; END IF;
    IF EXISTS (SELECT FROM pgagent_v30.send_authorization q WHERE (q.effect_id,q.attempt_no)=(eid,num)) THEN
        IF old.result_frame IS NOT NULL AND EXISTS (SELECT FROM pgagent_v30.send_authorization q
            WHERE (q.effect_id,q.attempt_no,q.owner_epoch,q.fence,q.request_digest)=(eid,num,epoch,guard,sha256(wire))) THEN
            IF octet_length(old.result_frame)<>439+octet_length(wire)
               OR substring(old.result_frame FROM 1 FOR 109)<>pgagent_v30.k15_frame(e,a,sid,'\x41'::bytea,''::bytea)
               OR substring(old.result_frame FROM 110 FOR 32)<>sha256(wire)
               OR substring(old.result_frame FROM 436 FOR 4)<>int4send(octet_length(wire))
               OR substring(old.result_frame FROM 440)<>wire THEN
                RETURN QUERY SELECT 'rejected'::text,'AUTH_RECEIPT_INCONSISTENT'::text,NULL::bytea; RETURN;
            END IF;
            RETURN QUERY SELECT 'replay'::text,NULL::text,old.result_frame;
        ELSE
            RETURN QUERY SELECT 'rejected'::text,'ALREADY_AUTHORIZED'::text,NULL::bytea;
        END IF;
        RETURN;
    END IF;
    IF old.result_frame IS NOT NULL OR e.state<>'claimed' OR r.stage<>'executing' THEN
        RETURN QUERY SELECT 'rejected'::text,'NOT_CLAIMED'::text,NULL::bytea; RETURN;
    END IF;
    PERFORM q.unit FROM pgagent_v30.run_budget q WHERE q.run_id=rid ORDER BY q.unit COLLATE "C" FOR SHARE OF q;
    PERFORM q.unit FROM pgagent_v30.budget_hold q WHERE (q.run_id,q.point_no,q.ordinal)=(rid,e.point_no,e.ordinal)
       ORDER BY q.unit COLLATE "C" FOR SHARE OF q;
    IF clock_timestamp()>=least(r.deadline,a.lease_until) THEN
        RETURN QUERY SELECT 'rejected'::text,'EXPIRED'::text,NULL::bytea; RETURN;
    END IF;
    p:=pgagent_v30.k15_payload(rid,eid);
    IF p IS NULL THEN RETURN QUERY SELECT 'rejected'::text,'ACTION_BLOCKED'::text,NULL::bytea; RETURN; END IF;
    IF clock_timestamp()>=least(r.deadline,a.lease_until) THEN
        RETURN QUERY SELECT 'rejected'::text,'EXPIRED'::text,NULL::bytea; RETURN;
    END IF;
    UPDATE pgagent_v30.effect q SET state='authorized' WHERE q.effect_id=eid AND q.state='claimed';
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'NOT_CLAIMED'::text,NULL::bytea; RETURN; END IF;
    INSERT INTO pgagent_v30.send_authorization VALUES (eid,num,epoch,guard,sha256(wire));
    reply:=pgagent_v30.k15_frame(e,a,sid,'\x41'::bytea,p);
    INSERT INTO pgagent_v30.command_request VALUES (s.principal_id,sid,rk,'authorize_once',req,sha256(req),reply);
    RETURN QUERY SELECT 'accepted'::text,NULL::text,reply;
END
$fn$;

REVOKE ALL ON FUNCTION pgagent_v30.k15_owner(uuid),pgagent_v30.k15_payload(uuid,uuid),
    pgagent_v30.k15_frame(pgagent_v30.effect,pgagent_v30.attempt,uuid,bytea,bytea),
    pgagent_v30.claim_effect_v1(uuid,text),pgagent_v30.authorize_once_v1(uuid,integer,bigint,bigint,bytea,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_v30.claim_effect_v1(uuid,text),
    pgagent_v30.authorize_once_v1(uuid,integer,bigint,bigint,bytea,text) TO pgagent_v30_execution;
RESET ROLE;
