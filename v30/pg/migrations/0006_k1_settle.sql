-- K1.6: authenticated outcome evidence, one logical receipt, and the batch barrier.
-- Install transactionally after 0005; no owner rotation, recovery writer or Claim mapping.
SET LOCAL search_path=pg_catalog,pg_temp;
DO $install$
BEGIN
    IF to_regprocedure('pgagent_v30.authorize_once_v1(uuid,integer,bigint,bigint,bytea,text)') IS NULL
       OR to_regprocedure('pgagent_v30.k15_owner(uuid)') IS NULL THEN
        RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K16_REQUIRES_0005';
    END IF;
    IF EXISTS (SELECT FROM pgagent_v30.send_outcome) OR EXISTS (SELECT FROM pgagent_v30.receipt) THEN
        RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K16_UNQUALIFIED_OUTCOME_HISTORY';
    END IF;
END
$install$;
SET LOCAL ROLE pgagent_v30_owner;
ALTER TABLE pgagent_v30.send_outcome ADD COLUMN evidence_bytes bytea NOT NULL
    CHECK (evidence_digest IS NOT NULL AND evidence_digest=sha256(evidence_bytes)
      AND ((outcome_kind='known' AND octet_length(evidence_bytes)=128) OR
           (outcome_kind='unknown' AND octet_length(evidence_bytes)=118)));

-- This is a scoped observation of the original committed authorization, not
-- LIVE_WITNESS, a lease renewal, a permit, or authority to record the result.
CREATE FUNCTION pgagent_v30.k16_identity(eid uuid,num integer) RETURNS bytea
LANGUAGE sql STABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
    SELECT '\x4b31364901'::bytea||uuid_send(e.effect_id)||uuid_send(e.run_id)||int8send(e.point_no)||int4send(e.ordinal)
        ||int4send(a.attempt_no)||uuid_send(a.owner_id)||int8send(a.owner_epoch)||int8send(a.fence)||z.request_digest
    FROM pgagent_v30.effect e JOIN pgagent_v30.runs r USING (run_id)
    JOIN pgagent_v30.attempt a USING (effect_id)
    JOIN pgagent_v30.send_authorization z USING (effect_id,attempt_no,owner_epoch,fence)
    JOIN LATERAL pgagent_v30.k15_owner(r.session_id) o ON (a.owner_id,a.owner_epoch)=(o.owner_id,o.owner_epoch)
    WHERE (e.effect_id,a.attempt_no)=(eid,num) AND num=1 AND z.request_digest=sha256(e.request_frame)
$fn$;

CREATE FUNCTION pgagent_v30.settlement_identity_v1(effect_id uuid,attempt_no integer)
RETURNS TABLE(status text,code text,result_frame bytea)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $fn$
    SELECT CASE WHEN p IS NULL THEN 'rejected' ELSE 'accepted' END,
        CASE WHEN p IS NULL THEN 'UNAVAILABLE' ELSE NULL END, p
    FROM (SELECT pgagent_v30.k16_identity(effect_id,attempt_no) p) v
$fn$;

CREATE FUNCTION pgagent_v30.k16_u32(b bytea,i integer) RETURNS bigint
LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
    SELECT (get_byte(b,i)::bigint<<24)|(get_byte(b,i+1)::bigint<<16)|(get_byte(b,i+2)::bigint<<8)|get_byte(b,i+3)::bigint
$fn$;

-- Closed, deterministic K1 synthetic owners only. A predicate over the exact
-- committed request and the complete observed result, not authority to invent one.
CREATE FUNCTION pgagent_v30.k16_result_matches(q bytea,evidence bytea) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    class integer;
    family integer;
    kind integer;
    operand bigint;
    amount bigint;
    args bigint;
    actual bigint;
BEGIN
    IF octet_length(evidence) NOT IN (118,128) OR octet_length(q)<78 THEN RETURN false; END IF;
    IF substring(q FROM 1 FOR 5)<>'\x4b31345101'::bytea OR pgagent_v30.k16_u32(q,74)<>octet_length(q)-78 THEN RETURN false; END IF;
    class:=get_byte(evidence,117);
    IF class=3 THEN RETURN octet_length(evidence)=118; END IF;
    IF octet_length(evidence)<>128 OR class NOT IN (1,2) OR get_byte(evidence,127)<>1 THEN RETURN false; END IF;
    family:=get_byte(q,69);
    IF family=0 AND octet_length(q)=175 AND substring(q FROM 79 FOR 5)='\x4b31334f01'::bytea THEN
        kind:=0; operand:=get_byte(q,133); amount:=x'53030400'::bit(32)::bigint+operand;
    ELSIF family=1 AND octet_length(q)>=143 THEN
        kind:=get_byte(q,82); args:=pgagent_v30.k16_u32(q,115);
        IF kind NOT IN (3,4) OR args<>octet_length(q)-143 THEN RETURN false; END IF;
        operand:=CASE WHEN args>0 THEN get_byte(q,119) ELSE 255 END;
        amount:=CASE WHEN operand>=4 THEN 0 WHEN kind=3 THEN x'41000000'::bit(32)::bigint+4352*(1+operand)
                     ELSE x'42000000'::bit(32)::bigint+4096*(1+operand) END;
    ELSE RETURN false;
    END IF;
    actual:=pgagent_v30.k16_u32(evidence,123);
    RETURN get_byte(evidence,118)=kind AND pgagent_v30.k16_u32(evidence,119)=operand AND actual=amount
        AND class=CASE WHEN amount=0 THEN 2 ELSE 1 END;
END
$fn$;

CREATE FUNCTION pgagent_v30.record_outcome_v1(effect_id uuid,attempt_no integer,owner_epoch bigint,
    fence bigint,evidence_ref bytea,request_key text) RETURNS TABLE(status text,code text,result_frame bytea)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    eid ALIAS FOR $1; num ALIAS FOR $2; epoch ALIAS FOR $3; guard ALIAS FOR $4; wire ALIAS FOR $5; rk ALIAS FOR $6;
    rid uuid;
    sid uuid;
    s pgagent_v30.sessions%ROWTYPE;
    r pgagent_v30.runs%ROWTYPE;
    e pgagent_v30.effect%ROWTYPE;
    a pgagent_v30.attempt%ROWTYPE;
    old pgagent_v30.command_request%ROWTYPE;
    prior pgagent_v30.send_outcome%ROWTYPE;
    identity bytea;
    proof bytea;
    reply bytea;
    class integer;
BEGIN
    IF eid IS NULL OR num IS DISTINCT FROM 1 OR epoch IS NULL OR epoch<=0 OR guard IS NULL OR guard<=0
       OR wire IS NULL OR octet_length(wire) NOT IN (118,128) OR rk IS NULL OR rk COLLATE "C" !~ '^[a-zA-Z0-9._-]{1,64}$' THEN
        RETURN QUERY SELECT 'rejected'::text,'INVALID_REQUEST'::text,NULL::bytea; RETURN;
    END IF;
    SELECT x.run_id,y.session_id INTO rid,sid FROM pgagent_v30.effect x JOIN pgagent_v30.runs y USING(run_id) WHERE x.effect_id=eid;
    SELECT q.* INTO s FROM pgagent_v30.sessions q WHERE q.session_id=sid AND q.active FOR UPDATE OF q;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'UNAVAILABLE'::text,NULL::bytea; RETURN; END IF;
    PERFORM o.session_id FROM pgagent_v30.execution_owner o JOIN pgagent_v30.session_binding b USING(session_id,login_oid,login_name)
      WHERE o.session_id=sid AND b.active AND b.login_name=session_user AND b.principal_id=s.principal_id FOR SHARE OF o,b;
    IF NOT FOUND OR NOT EXISTS(SELECT FROM pgagent_v30.k15_owner(sid)) THEN
        RETURN QUERY SELECT 'rejected'::text,'UNAVAILABLE'::text,NULL::bytea; RETURN;
    END IF;
    SELECT q.* INTO r FROM pgagent_v30.runs q WHERE q.run_id=rid AND q.session_id=sid FOR UPDATE OF q;
    SELECT q.* INTO e FROM pgagent_v30.effect q WHERE q.effect_id=eid AND q.run_id=rid FOR UPDATE OF q;
    SELECT q.* INTO a FROM pgagent_v30.attempt q WHERE (q.effect_id,q.attempt_no)=(eid,num) FOR SHARE OF q;
    IF NOT FOUND OR (a.owner_epoch,a.fence) IS DISTINCT FROM (epoch,guard) THEN
        RETURN QUERY SELECT 'rejected'::text,'STALE_ATTEMPT'::text,NULL::bytea; RETURN;
    END IF;
    identity:=pgagent_v30.k16_identity(eid,num);
    IF identity IS NULL THEN RETURN QUERY SELECT 'rejected'::text,'NOT_AUTHORIZED'::text,NULL::bytea; RETURN; END IF;
    SELECT q.* INTO old FROM pgagent_v30.command_request q WHERE (q.principal_id,q.session_id,q.request_key)=(s.principal_id,sid,rk);
    IF FOUND AND (old.operation<>'record_outcome' OR old.request_frame<>wire) THEN
        RETURN QUERY SELECT 'conflict'::text,'KEY_CONFLICT'::text,NULL::bytea; RETURN;
    END IF;
    IF substring(wire FROM 1 FOR 5)<>'\x4b31364501'::bytea OR substring(wire FROM 6 FOR 112)<>substring(identity FROM 6)
       OR pgagent_v30.k16_result_matches(e.request_frame,wire) IS DISTINCT FROM true THEN
        RETURN QUERY SELECT 'rejected'::text,'BAD_EVIDENCE'::text,NULL::bytea; RETURN;
    END IF;
    class:=get_byte(wire,117); proof:=sha256(wire);
    reply:='\x4b31364f01'::bytea||substring(identity FROM 6)||set_byte('\x00'::bytea,0,class)||proof;
    SELECT q.* INTO prior FROM pgagent_v30.send_outcome q WHERE (q.effect_id,q.attempt_no)=(eid,num)
        AND q.outcome_kind=(CASE WHEN class=3 THEN 'unknown' ELSE 'known' END);
    IF FOUND THEN
        IF prior.evidence_bytes<>wire OR prior.evidence_digest<>proof THEN
            RETURN QUERY SELECT 'conflict'::text,'OUTCOME_CONFLICT'::text,NULL::bytea; RETURN;
        END IF;
        IF old.result_frame IS NOT NULL AND old.result_frame<>reply THEN
            RETURN QUERY SELECT 'rejected'::text,'OUTCOME_RECEIPT_INCONSISTENT'::text,NULL::bytea; RETURN;
        END IF;
        IF old.result_frame IS NULL THEN
            INSERT INTO pgagent_v30.command_request VALUES(s.principal_id,sid,rk,'record_outcome',wire,proof,reply);
        END IF;
        RETURN QUERY SELECT 'replay'::text,NULL::text,reply; RETURN;
    END IF;
    -- Preserve 0001's ability to retain observations append-only. This card
    -- provides no transition between unknown and known for the same attempt.
    IF EXISTS (SELECT FROM pgagent_v30.send_outcome q WHERE (q.effect_id,q.attempt_no)=(eid,num)) THEN
        RETURN QUERY SELECT 'conflict'::text,'OUTCOME_RECOVERY_NOT_ENABLED'::text,NULL::bytea; RETURN;
    END IF;
    IF old.result_frame IS NOT NULL OR e.state<>'authorized' OR r.stage NOT IN ('executing','blocked_unknown','stopping') THEN
        RETURN QUERY SELECT 'rejected'::text,'OUTCOME_NOT_OPEN'::text,NULL::bytea; RETURN;
    END IF;
    INSERT INTO pgagent_v30.send_outcome(effect_id,attempt_no,outcome_kind,evidence_digest,evidence_bytes)
        VALUES(eid,num,CASE WHEN class=3 THEN 'unknown' ELSE 'known' END,proof,wire);
    UPDATE pgagent_v30.effect q SET state=CASE WHEN class=3 THEN 'unknown' ELSE 'known_outcome' END
        WHERE q.effect_id=eid AND q.state='authorized';
    IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K16_OUTCOME_CAS'; END IF;
    IF class=3 AND r.stage='executing' THEN
        UPDATE pgagent_v30.runs q SET stage='blocked_unknown' WHERE q.run_id=rid AND q.stage='executing';
        IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K16_UNKNOWN_CAS'; END IF;
    END IF;
    INSERT INTO pgagent_v30.command_request VALUES(s.principal_id,sid,rk,'record_outcome',wire,proof,reply);
    RETURN QUERY SELECT 'accepted'::text,NULL::text,reply;
END
$fn$;

CREATE FUNCTION pgagent_v30.settle_v1(effect_id uuid,attempt_no integer,owner_epoch bigint,fence bigint,request_key text)
RETURNS TABLE(status text,code text,result_frame bytea)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    eid ALIAS FOR $1; num ALIAS FOR $2; epoch ALIAS FOR $3; guard ALIAS FOR $4; rk ALIAS FOR $5;
    rid uuid;
    sid uuid;
    s pgagent_v30.sessions%ROWTYPE;
    r pgagent_v30.runs%ROWTYPE;
    e pgagent_v30.effect%ROWTYPE;
    member pgagent_v30.effect%ROWTYPE;
    a pgagent_v30.attempt%ROWTYPE;
    d pgagent_v30.decision%ROWTYPE;
    old pgagent_v30.command_request%ROWTYPE;
    result pgagent_v30.receipt%ROWTYPE;
    outcome pgagent_v30.send_outcome%ROWTYPE;
    accepted pgagent_v30.accept_once%ROWTYPE;
    accepted_offer_sha bytea;
    sibling_identity bytea;
    hold pgagent_v30.budget_hold%ROWTYPE;
    identity bytea;
    req bytea;
    reply bytea;
    members bytea;
    ordered bytea:=''::bytea;
    member_count bigint;
    n integer:=0;
    family integer;
    unit_names constant text[]:=ARRAY['steps','tokens','tool_calls'];
    want bigint[];
    barrier boolean:=true;
    advances boolean;
    needs_stop boolean;
    seq bigint;
    next_point bigint:=0;
    next_kind text;
BEGIN
    IF eid IS NULL OR num IS DISTINCT FROM 1 OR epoch IS NULL OR epoch<=0 OR guard IS NULL OR guard<=0
       OR rk IS NULL OR rk COLLATE "C" !~ '^[a-zA-Z0-9._-]{1,64}$' THEN
        RETURN QUERY SELECT 'rejected'::text,'INVALID_REQUEST'::text,NULL::bytea; RETURN;
    END IF;
    IF current_setting('transaction_read_only')::boolean THEN
        identity:=pgagent_v30.k16_identity(eid,num);
        IF identity IS NOT NULL AND substring(identity FROM 70 FOR 16)=int8send(epoch)||int8send(guard) THEN
            req:='\x4b31365301'::bytea||substring(identity FROM 6);
            SELECT z.settlement_frame INTO reply FROM pgagent_v30.receipt z JOIN pgagent_v30.effect x USING(effect_id)
                JOIN pgagent_v30.runs y USING(run_id) JOIN pgagent_v30.sessions ss USING(session_id)
                JOIN pgagent_v30.command_request c USING(session_id,principal_id)
                JOIN pgagent_v30.send_outcome o USING(effect_id,attempt_no,outcome_kind)
            WHERE z.effect_id=eid AND z.attempt_no=num AND x.state='settled' AND c.request_key=rk AND c.operation='settle'
              AND c.request_frame=req AND c.result_frame=z.settlement_frame AND octet_length(z.settlement_frame)=165
              AND substring(z.settlement_frame FROM 1 FOR 149)='\x4b31365201'::bytea||substring(identity FROM 6)||o.evidence_digest
              AND EXISTS (SELECT FROM pgagent_v30.run_fact f WHERE f.run_id=y.run_id AND f.kind='settled' AND f.private_frame=z.settlement_frame);
        END IF;
        IF reply IS NULL THEN RETURN QUERY SELECT 'rejected'::text,'RECEIPT_NOT_VISIBLE'::text,NULL::bytea;
        ELSE RETURN QUERY SELECT 'replay'::text,'RECEIPT_READBACK'::text,reply;
        END IF;
        RETURN;
    END IF;
    SELECT x.run_id,y.session_id INTO rid,sid FROM pgagent_v30.effect x JOIN pgagent_v30.runs y USING(run_id) WHERE x.effect_id=eid;
    SELECT q.* INTO s FROM pgagent_v30.sessions q WHERE q.session_id=sid AND q.active FOR UPDATE OF q;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'UNAVAILABLE'::text,NULL::bytea; RETURN; END IF;
    PERFORM o.session_id FROM pgagent_v30.execution_owner o JOIN pgagent_v30.session_binding b USING(session_id,login_oid,login_name)
      WHERE o.session_id=sid AND b.active AND b.login_name=session_user AND b.principal_id=s.principal_id FOR SHARE OF o,b;
    IF NOT FOUND OR NOT EXISTS(SELECT FROM pgagent_v30.k15_owner(sid)) THEN
        RETURN QUERY SELECT 'rejected'::text,'UNAVAILABLE'::text,NULL::bytea; RETURN;
    END IF;
    SELECT q.* INTO r FROM pgagent_v30.runs q WHERE q.run_id=rid AND q.session_id=sid FOR UPDATE OF q;
    SELECT q.* INTO e FROM pgagent_v30.effect q WHERE q.effect_id=eid AND q.run_id=rid;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'UNAVAILABLE'::text,NULL::bytea; RETURN; END IF;
    PERFORM q.effect_id FROM pgagent_v30.effect q WHERE (q.run_id,q.point_no)=(rid,e.point_no) ORDER BY q.ordinal FOR UPDATE OF q;
    SELECT q.* INTO e FROM pgagent_v30.effect q WHERE q.effect_id=eid;
    SELECT q.* INTO a FROM pgagent_v30.attempt q WHERE (q.effect_id,q.attempt_no)=(eid,num) FOR SHARE OF q;
    IF NOT FOUND OR (a.owner_epoch,a.fence) IS DISTINCT FROM (epoch,guard) THEN
        RETURN QUERY SELECT 'rejected'::text,'STALE_ATTEMPT'::text,NULL::bytea; RETURN;
    END IF;
    identity:=pgagent_v30.k16_identity(eid,num);
    IF identity IS NULL THEN RETURN QUERY SELECT 'rejected'::text,'NOT_AUTHORIZED'::text,NULL::bytea; RETURN; END IF;
    req:='\x4b31365301'::bytea||substring(identity FROM 6);
    SELECT q.* INTO old FROM pgagent_v30.command_request q WHERE (q.principal_id,q.session_id,q.request_key)=(s.principal_id,sid,rk);
    IF FOUND AND (old.operation<>'settle' OR old.request_frame<>req) THEN
        RETURN QUERY SELECT 'conflict'::text,'KEY_CONFLICT'::text,NULL::bytea; RETURN;
    END IF;
    SELECT q.* INTO outcome FROM pgagent_v30.send_outcome q WHERE (q.effect_id,q.attempt_no)=(eid,num) AND q.outcome_kind='known';
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'NO_KNOWN_OUTCOME'::text,NULL::bytea; RETURN; END IF;
    IF substring(outcome.evidence_bytes FROM 6 FOR 112)<>substring(identity FROM 6)
       OR pgagent_v30.k16_result_matches(e.request_frame,outcome.evidence_bytes) IS DISTINCT FROM true THEN
        RETURN QUERY SELECT 'rejected'::text,'BAD_EVIDENCE'::text,NULL::bytea; RETURN;
    END IF;
    SELECT q.* INTO result FROM pgagent_v30.receipt q WHERE q.effect_id=eid;
    IF FOUND THEN
        IF result.attempt_no<>num OR e.state<>'settled' OR octet_length(result.settlement_frame)<>165
           OR substring(result.settlement_frame FROM 1 FOR 149)<>('\x4b31365201'::bytea||substring(identity FROM 6)||outcome.evidence_digest)
           OR (old.result_frame IS NOT NULL AND old.result_frame<>result.settlement_frame)
           OR NOT EXISTS (SELECT FROM pgagent_v30.run_fact f WHERE f.run_id=rid AND f.kind='settled' AND f.private_frame=result.settlement_frame) THEN
            RETURN QUERY SELECT 'rejected'::text,'SETTLE_RECEIPT_INCONSISTENT'::text,NULL::bytea; RETURN;
        END IF;
        IF old.result_frame IS NULL THEN
            INSERT INTO pgagent_v30.command_request VALUES(s.principal_id,sid,rk,'settle',req,sha256(req),result.settlement_frame);
        END IF;
        RETURN QUERY SELECT 'replay'::text,NULL::text,result.settlement_frame; RETURN;
    END IF;
    IF old.result_frame IS NOT NULL OR e.state<>'known_outcome' OR r.stage NOT IN ('executing','blocked_unknown','stopping') THEN
        RETURN QUERY SELECT 'rejected'::text,'SETTLE_NOT_OPEN'::text,NULL::bytea; RETURN;
    END IF;
    SELECT q.* INTO d FROM pgagent_v30.decision q WHERE (q.run_id,q.point_no)=(rid,e.point_no) AND q.status='consumed';
    SELECT q.* INTO accepted FROM pgagent_v30.accept_once q WHERE (q.run_id,q.point_no)=(rid,e.point_no);
    members:=accepted.result_frame;
    IF d.binding IS NULL OR members IS NULL OR octet_length(members) NOT IN (58,74)
       OR substring(members FROM 1 FOR 38)<>('\x4b3134520101'::bytea||d.binding)
       OR accepted.fact_seq>r.fact_hi OR NOT EXISTS (SELECT FROM pgagent_v30.run_fact f
             WHERE (f.run_id,f.fact_seq)=(rid,accepted.fact_seq) AND f.kind='accepted'
               AND f.private_frame='\x4b31344101'::bytea||int4send(octet_length(accepted.proposal_frame))||accepted.proposal_frame||members) THEN
        RETURN QUERY SELECT 'rejected'::text,'BATCH_INCONSISTENT'::text,NULL::bytea; RETURN;
    END IF;
    SELECT sha256(q.offer_frame) INTO accepted_offer_sha FROM pgagent_v30.offer q
        WHERE (q.run_id,q.point_no,q.offer_id)=(rid,e.point_no,d.accepted_offer);
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'BATCH_INCONSISTENT'::text,NULL::bytea; RETURN; END IF;
    member_count:=pgagent_v30.k16_u32(members,38);
    family:=get_byte(e.request_frame,69);
    IF member_count NOT BETWEEN 1 AND 2 OR (family=0 AND member_count<>1) OR octet_length(members)<>42+16*member_count THEN
        RETURN QUERY SELECT 'rejected'::text,'BATCH_INCONSISTENT'::text,NULL::bytea; RETURN;
    END IF;
    FOR member IN SELECT q.* FROM pgagent_v30.effect q WHERE (q.run_id,q.point_no)=(rid,e.point_no) ORDER BY q.ordinal LOOP
        n:=n+1;
        IF octet_length(member.request_frame)<78 THEN
            RETURN QUERY SELECT 'rejected'::text,'BATCH_INCONSISTENT'::text,NULL::bytea; RETURN;
        END IF;
        IF member.ordinal<>n OR substring(members FROM 43+16*(n-1) FOR 16)<>uuid_send(member.effect_id)
           OR get_byte(member.request_frame,69)<>family
           OR substring(member.request_frame FROM 1 FOR 69)<>('\x4b31345101'::bytea||d.binding||accepted_offer_sha)
           OR pgagent_v30.k16_u32(member.request_frame,70)<>n
           OR pgagent_v30.k16_u32(member.request_frame,74)<>octet_length(member.request_frame)-78 THEN
            RETURN QUERY SELECT 'rejected'::text,'BATCH_INCONSISTENT'::text,NULL::bytea; RETURN;
        END IF;
        IF member.effect_id<>eid THEN
            IF member.state<>'settled' THEN barrier:=false;
            ELSE
                sibling_identity:=pgagent_v30.k16_identity(member.effect_id,1);
                IF sibling_identity IS NULL OR NOT EXISTS (SELECT FROM pgagent_v30.receipt z
                     JOIN pgagent_v30.send_outcome so USING(effect_id,attempt_no,outcome_kind)
                     WHERE z.effect_id=member.effect_id AND z.attempt_no=1 AND z.outcome_kind='known'
                       AND substring(so.evidence_bytes FROM 6 FOR 112)=substring(sibling_identity FROM 6)
                       AND pgagent_v30.k16_result_matches(member.request_frame,so.evidence_bytes)
                       AND octet_length(z.settlement_frame)=165 AND substring(z.settlement_frame FROM 1 FOR 149)=
                         ('\x4b31365201'::bytea||substring(sibling_identity FROM 6)||so.evidence_digest)
                       AND EXISTS (SELECT FROM pgagent_v30.run_fact f WHERE f.run_id=rid AND f.kind='settled' AND f.private_frame=z.settlement_frame)) THEN
                    RETURN QUERY SELECT 'rejected'::text,'BATCH_INCONSISTENT'::text,NULL::bytea; RETURN;
                END IF;
            END IF;
        END IF;
    END LOOP;
    IF n<>member_count OR r.fact_hi>9223372036854775805 THEN
        RETURN QUERY SELECT 'rejected'::text,'BATCH_INCONSISTENT'::text,NULL::bytea; RETURN;
    END IF;
    want:=CASE WHEN family=0 THEN ARRAY[1,1024,0] ELSE ARRAY[1,0,1] END::bigint[];
    IF e.reservation_frame<>'\x4b31344801'::bytea||int8send(want[1])||int8send(want[2])||int8send(want[3]) THEN
        RETURN QUERY SELECT 'rejected'::text,'BAD_RESERVATION'::text,NULL::bytea; RETURN;
    END IF;
    PERFORM q.unit FROM pgagent_v30.run_budget q WHERE q.run_id=rid ORDER BY q.unit COLLATE "C" FOR UPDATE OF q;
    PERFORM h.unit FROM pgagent_v30.budget_hold h WHERE (h.run_id,h.point_no,h.ordinal)=(rid,e.point_no,e.ordinal)
        AND h.purpose='member' ORDER BY h.unit COLLATE "C" FOR UPDATE OF h;
    IF NOT pgagent_v30.k14_balanced(rid) THEN RETURN QUERY SELECT 'rejected'::text,'BAD_RESERVATION'::text,NULL::bytea; RETURN; END IF;
    FOR i IN 1..3 LOOP
        SELECT h.* INTO hold FROM pgagent_v30.budget_hold h WHERE (h.run_id,h.point_no,h.ordinal,h.unit)=(rid,e.point_no,e.ordinal,unit_names[i]) AND h.purpose='member';
        IF (want[i]=0 AND FOUND) OR (want[i]>0 AND (NOT FOUND OR hold.reserved<>want[i] OR hold.held<>want[i])) THEN
            RETURN QUERY SELECT 'rejected'::text,'BAD_RESERVATION'::text,NULL::bytea; RETURN;
        END IF;
    END LOOP;
    advances:=barrier AND r.stage='executing' AND clock_timestamp()<r.deadline;
    needs_stop:=barrier AND r.stage='executing' AND NOT advances;
    IF advances AND (e.point_no>=9223372036854775807 OR r.revision>=9223372036854775807 OR EXISTS
           (SELECT FROM pgagent_v30.decision q WHERE q.run_id=rid AND (q.point_no=e.point_no+1 OR q.predecessor_point_no=e.point_no OR q.status='open'))) THEN
        RETURN QUERY SELECT 'rejected'::text,'SUCCESSOR_INCONSISTENT'::text,NULL::bytea; RETURN;
    END IF;
    IF advances THEN next_point:=e.point_no+1; END IF;
    seq:=r.fact_hi+1;
    reply:='\x4b31365201'::bytea||substring(identity FROM 6)||outcome.evidence_digest||int8send(seq)||int8send(next_point);

    FOR i IN 1..3 LOOP
        IF want[i]>0 THEN
            UPDATE pgagent_v30.budget_hold h SET held=0,used=h.used+want[i] WHERE
                (h.run_id,h.point_no,h.ordinal,h.unit)=(rid,e.point_no,e.ordinal,unit_names[i]) AND h.purpose='member';
            UPDATE pgagent_v30.run_budget q SET held=q.held-want[i],used=q.used+want[i] WHERE (q.run_id,q.unit)=(rid,unit_names[i]);
        END IF;
    END LOOP;
    IF NOT pgagent_v30.k14_balanced(rid) THEN RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K16_BALANCE'; END IF;
    INSERT INTO pgagent_v30.receipt VALUES(eid,num,'known',reply);
    UPDATE pgagent_v30.effect q SET state='settled' WHERE q.effect_id=eid AND q.state='known_outcome';
    IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K16_SETTLE_CAS'; END IF;
    INSERT INTO pgagent_v30.run_fact VALUES(rid,seq,encode(substring(sha256('\x4b31364601'::bytea||uuid_send(rid)||uuid_send(eid)) FROM 1 FOR 16),'hex')::uuid,'settled',reply);
    IF advances THEN
        SELECT string_agg(int4send(m.ordinal)||uuid_send(m.effect_id)||sha256(z.settlement_frame)
               ||int4send(octet_length(so.evidence_bytes))||so.evidence_bytes,''::bytea ORDER BY m.ordinal) INTO ordered
        FROM pgagent_v30.effect m JOIN pgagent_v30.receipt z USING(effect_id)
        JOIN pgagent_v30.send_outcome so USING(effect_id,attempt_no,outcome_kind)
        WHERE (m.run_id,m.point_no)=(rid,e.point_no);
        next_kind:=CASE WHEN family=1 THEN 'tools-done' ELSE 'model-batch' END;
        INSERT INTO pgagent_v30.run_fact VALUES(rid,seq+1,
            encode(substring(sha256('\x4b31364201'::bytea||uuid_send(rid)||int8send(e.point_no)) FROM 1 FOR 16),'hex')::uuid,next_kind,
            '\x4b31364701'::bytea||int8send(e.point_no)||int4send(n)||ordered);
        INSERT INTO pgagent_v30.decision(run_id,point_no,predecessor_point_no,trigger_fact_seq,revision,status)
            VALUES(rid,next_point,e.point_no,seq+1,r.revision+1,'open');
    END IF;
    UPDATE pgagent_v30.runs q SET fact_hi=seq+CASE WHEN advances THEN 1 ELSE 0 END,
        stage=CASE WHEN advances THEN 'deciding' WHEN needs_stop THEN 'stopping' ELSE q.stage END,
        revision=q.revision+CASE WHEN advances THEN 1 ELSE 0 END WHERE q.run_id=rid;
    INSERT INTO pgagent_v30.command_request VALUES(s.principal_id,sid,rk,'settle',req,sha256(req),reply);
    RETURN QUERY SELECT 'accepted'::text,NULL::text,reply;
END
$fn$;

REVOKE ALL ON FUNCTION pgagent_v30.k16_identity(uuid,integer),pgagent_v30.k16_u32(bytea,integer),
    pgagent_v30.k16_result_matches(bytea,bytea),pgagent_v30.settlement_identity_v1(uuid,integer),
    pgagent_v30.record_outcome_v1(uuid,integer,bigint,bigint,bytea,text),pgagent_v30.settle_v1(uuid,integer,bigint,bigint,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_v30.settlement_identity_v1(uuid,integer),
    pgagent_v30.record_outcome_v1(uuid,integer,bigint,bigint,bytea,text),pgagent_v30.settle_v1(uuid,integer,bigint,bigint,text) TO pgagent_v30_execution;
RESET ROLE;
