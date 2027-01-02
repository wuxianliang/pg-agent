-- K1.7 candidate storage, answer/review dispatch, and sealed Publish.
-- Only the bound execution owner can attest private readback before Accept.
SET LOCAL search_path=pg_catalog,pg_temp;
DO $prerequisite$
BEGIN
    IF to_regprocedure('pgagent_v30.settle_v1(uuid,integer,bigint,bigint,text)') IS NULL
       OR to_regprocedure('pgagent_v30.k13_head(integer,bigint)') IS NULL
       OR to_regprocedure('pgagent_v30.k13_blob(integer,bytea)') IS NULL
       OR NOT EXISTS (SELECT FROM pg_attribute a WHERE a.attrelid=to_regclass('pgagent_v30.send_outcome')
                     AND a.attname='evidence_bytes' AND a.attnotnull AND NOT a.attisdropped) THEN
        RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K17_REQUIRES_0006';
    END IF;
    -- An open p3 from the tools barrier is valid. An accepted later effect
    -- belongs to another generation; do not reinterpret or strand its history.
    IF EXISTS (SELECT FROM pgagent_v30.effect e WHERE e.point_no>=3) THEN
        RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K17_UNQUALIFIED_LATER_EFFECT_HISTORY';
    END IF;
END
$prerequisite$;
SET LOCAL ROLE pgagent_v30_owner;

-- Same bounded canonical CBOR primitives as the frozen point codec. Only the
-- descriptor is stored; none of these fields contains candidate text.
CREATE FUNCTION pgagent_v30.k17_candidate_descriptor(rid uuid, epoch bigint, source uuid, bytes integer, digest bytea)
RETURNS bytea LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
    SELECT CASE WHEN epoch>0 AND bytes BETWEEN 1 AND 65536 AND octet_length(digest)=32
             AND rid<>'00000000-0000-0000-0000-000000000000'::uuid AND source<>'00000000-0000-0000-0000-000000000000'::uuid
         THEN '\x4b3137430185'::bytea||pgagent_v30.k13_blob(2,uuid_send(rid))
           ||pgagent_v30.k13_head(0,epoch)||pgagent_v30.k13_blob(2,uuid_send(source))
           ||pgagent_v30.k13_head(0,bytes)||pgagent_v30.k13_blob(2,digest)
         ELSE NULL::bytea END
$fn$;

-- Referencing the original effect and its receipt does not grant either a
-- receipt or a candidate: the later registration writer must prove source
-- mode, known typed evidence, private object publication and current scope.
ALTER TABLE pgagent_v30.effect ADD CONSTRAINT k17_effect_same_run UNIQUE (run_id,effect_id);
CREATE TABLE pgagent_v30.candidate_private (
    run_id uuid NOT NULL,
    source_effect uuid NOT NULL REFERENCES pgagent_v30.receipt (effect_id),
    object_epoch bigint NOT NULL CHECK (object_epoch=1),
    byte_length integer NOT NULL CHECK (byte_length BETWEEN 1 AND 65536),
    object_digest bytea NOT NULL CHECK (octet_length(object_digest)=32),
    descriptor bytea GENERATED ALWAYS AS
        (pgagent_v30.k17_candidate_descriptor(run_id,object_epoch,source_effect,byte_length,object_digest)) STORED NOT NULL,
    PRIMARY KEY (run_id,source_effect),
    FOREIGN KEY (run_id,source_effect) REFERENCES pgagent_v30.effect (run_id,effect_id)
);
CREATE TABLE pgagent_v30.candidate_current (
    run_id uuid PRIMARY KEY,
    source_effect uuid NOT NULL,
    FOREIGN KEY (run_id,source_effect) REFERENCES pgagent_v30.candidate_private
);

-- A unique review request for one immutable candidate generation. This is
-- neither a verdict nor a second receipt. An eventual verifier must join the
-- original fenced send_authorization and known receipt of review_effect.
CREATE TABLE pgagent_v30.candidate_review (
    run_id uuid NOT NULL,
    source_effect uuid NOT NULL,
    review_effect uuid NOT NULL UNIQUE,
    review_request_digest bytea NOT NULL CHECK (octet_length(review_request_digest)=32),
    PRIMARY KEY (run_id,source_effect),
    CHECK (review_effect<>source_effect),
    FOREIGN KEY (run_id,source_effect) REFERENCES pgagent_v30.candidate_private,
    FOREIGN KEY (run_id,review_effect) REFERENCES pgagent_v30.effect (run_id,effect_id)
);
-- A private, short-lived observation of full object readback after Claim.
-- Only the enrolled execution owner can report it through the typed port.
-- SQL authenticates that report and its scope; it cannot prove that the
-- trusted owner's process performed filesystem I/O. Evaluators cannot attest.
CREATE TABLE pgagent_v30.publish_artifact_check (
    run_id uuid NOT NULL,
    point_no bigint NOT NULL CHECK (point_no IN (4,5)),
    try_no integer NOT NULL CHECK (try_no BETWEEN 1 AND 2),
    source_effect uuid NOT NULL,
    owner_id uuid NOT NULL,
    owner_epoch bigint NOT NULL CHECK (owner_epoch>0),
    binding bytea NOT NULL CHECK (octet_length(binding)=32),
    offer_digest bytea NOT NULL CHECK (octet_length(offer_digest)=32),
    descriptor_digest bytea NOT NULL CHECK (octet_length(descriptor_digest)=32),
    checked_at timestamptz NOT NULL CHECK (isfinite(checked_at)),
    PRIMARY KEY (run_id,point_no,try_no),
    FOREIGN KEY (run_id,point_no,try_no) REFERENCES pgagent_v30.evaluation,
    FOREIGN KEY (run_id,source_effect) REFERENCES pgagent_v30.candidate_private
);
REVOKE ALL ON pgagent_v30.publish_artifact_check
    FROM PUBLIC,pgagent_v30_command,pgagent_v30_evaluation,pgagent_v30_execution,pgagent_v30_recovery,pgagent_v30_readonly;

-- An unchanged Started branch, with no runtime route directly to its old name.
ALTER FUNCTION pgagent_v30.claim_decision_v1(uuid,bigint,text) RENAME TO k17_claim_started;
REVOKE ALL ON FUNCTION pgagent_v30.k17_claim_started(uuid,bigint,text)
    FROM PUBLIC,pgagent_v30_command,pgagent_v30_evaluation,pgagent_v30_execution,pgagent_v30_recovery,pgagent_v30_readonly;

-- Consume one real K1.6 settled initial model result. Rebuild the whole K16G
-- from rows rather than trusting a parsed slot list or a syntactic magic prefix.
CREATE FUNCTION pgagent_v30.k17_batch_seed(rid uuid, fact_no bigint, body bytea)
RETURNS integer LANGUAGE sql STABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
    SELECT get_byte(o.evidence_bytes,122)
    FROM pgagent_v30.effect e
    JOIN pgagent_v30.decision d ON (d.run_id,d.point_no)=(e.run_id,e.point_no)
    JOIN pgagent_v30.accept_once a ON (a.run_id,a.point_no)=(e.run_id,e.point_no)
    JOIN pgagent_v30.receipt r ON r.effect_id=e.effect_id
    JOIN pgagent_v30.send_outcome o ON (o.effect_id,o.attempt_no,o.outcome_kind)=(r.effect_id,r.attempt_no,r.outcome_kind)
    JOIN pgagent_v30.attempt t ON (t.effect_id,t.attempt_no)=(o.effect_id,o.attempt_no)
    JOIN pgagent_v30.send_authorization z
      ON (z.effect_id,z.attempt_no,z.owner_epoch,z.fence)=(t.effect_id,t.attempt_no,t.owner_epoch,t.fence)
    CROSS JOIN LATERAL (SELECT uuid_send(e.effect_id)||uuid_send(e.run_id)||int8send(e.point_no)||int4send(e.ordinal)
       ||int4send(t.attempt_no)||uuid_send(t.owner_id)||int8send(t.owner_epoch)||int8send(t.fence)||z.request_digest AS bytes) i
    WHERE e.run_id=rid AND e.point_no=1 AND e.ordinal=1 AND e.state='settled' AND d.status='consumed'
       AND r.attempt_no=1 AND r.outcome_kind='known' AND octet_length(e.request_frame)=175
       AND substring(e.request_frame FROM 70 FOR 1)='\x00'::bytea
       AND a.result_frame='\x4b3134520101'::bytea||d.binding||int4send(1)||uuid_send(e.effect_id)
       AND EXISTS (SELECT FROM pgagent_v30.run_fact f WHERE (f.run_id,f.fact_seq,f.kind)=(rid,a.fact_seq,'accepted')
                   AND f.private_frame='\x4b31344101'::bytea||int4send(octet_length(a.proposal_frame))||a.proposal_frame||a.result_frame)
       AND substring(e.request_frame FROM 1 FOR 37)='\x4b31345101'::bytea||d.binding
       AND z.request_digest=sha256(e.request_frame)
       AND octet_length(o.evidence_bytes)=128 AND substring(o.evidence_bytes FROM 1 FOR 118)='\x4b31364501'::bytea||i.bytes||'\x01'::bytea
       AND pgagent_v30.k16_result_matches(e.request_frame,o.evidence_bytes)
       AND r.settlement_frame='\x4b31365201'::bytea||i.bytes||o.evidence_digest||int8send(fact_no-1)||int8send(2::bigint)
       AND EXISTS (SELECT FROM pgagent_v30.run_fact f WHERE (f.run_id,f.fact_seq)=(rid,fact_no-1)
                   AND f.kind='settled' AND f.private_frame=r.settlement_frame)
       AND EXISTS (SELECT FROM pgagent_v30.run_fact f WHERE (f.run_id,f.fact_seq,f.kind)=(rid,fact_no,'model-batch')
                    AND f.private_frame=body AND f.producer_id=encode(substring(
                      sha256('\x4b31364201'::bytea||uuid_send(rid)||int8send(1::bigint)) FROM 1 FOR 16),'hex')::uuid)
       AND body='\x4b31364701'::bytea||int8send(1::bigint)||int4send(1)||int4send(1)||uuid_send(e.effect_id)
          ||sha256(r.settlement_frame)||int4send(128)||o.evidence_bytes
$fn$;

CREATE FUNCTION pgagent_v30.claim_decision_v1(run_id uuid, point_no bigint, request_key text)
RETURNS TABLE(status text,code text,result_frame bytea)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    rid ALIAS FOR $1; pno ALIAS FOR $2; rk ALIAS FOR $3;
    sid uuid;
    s pgagent_v30.sessions%ROWTYPE;
    r pgagent_v30.runs%ROWTYPE;
    d pgagent_v30.decision%ROWTYPE;
    f pgagent_v30.run_fact%ROWTYPE;
    deploy pgagent_v30.start_profile%ROWTYPE;
    policy pgagent_v30.accept_profile%ROWTYPE;
    pin pgagent_v30.run_pin%ROWTYPE;
    old pgagent_v30.command_request%ROWTYPE;
    ev pgagent_v30.evaluation%ROWTYPE;
    seed integer;
    slot_names constant text[]:=ARRAY['policy','model','tool-a','tool-b','wit','golden','input','bundle'];
    model_pin constant bytea:='\xf2505e62fa5d78fc7b206ca2e942b6d0710fe685ddf053efae62aa0b511b9282';
    tool_a constant bytea:='\x405e1bec5a673d31f1f18f00d8e3187e743920854ea2113ae97859a7d85e73eb';
    tool_b constant bytea:='\x25e77d7671cc05051e37efb9bc1b38ccb111d759379bddaccbc61fba0c174daf';
    runner_pin constant bytea:='\x1140d2ec3a2ed2d77b97552b3c09e75ac1bfea29261d9a6c1fa75b563942e03b';
    bind_domain constant bytea:=convert_to('pgagent:v30:point.binding:v1','UTF8')||'\x00'::bytea;
    zero_id constant bytea:=decode(repeat('00',16),'hex');
    now_at timestamptz;
    deadline_ms bigint;
    left_ms bigint;
    steps bigint;
    tokens bigint;
    start_wire bytea;
    graph_wire bytea;
    material bytea;
    input_ref bytea;
    graph bytea;
    publication bytea;
    leaf bytea;
    slot_byte bytea;
    tool_args bytea[];
    offer_no integer;
    offer_bytes bytea;
    member_bytes bytea:=''::bytea;
    offer_sha bytea;
    frame bytea;
    bound bytea;
    req bytea;
    reply bytea;
    fund bytea;
    used integer:=0;
    request_exists boolean;
BEGIN
    IF rid IS NULL OR pno IS NULL OR pno<=0 OR rk IS NULL OR rk COLLATE "C" !~ '^[a-zA-Z0-9._-]{1,64}$' THEN
        RETURN QUERY SELECT 'rejected'::text,'INVALID_REQUEST'::text,NULL::bytea; RETURN;
    END IF;
    IF pno=1 THEN
        RETURN QUERY SELECT x.status,x.code,x.result_frame FROM pgagent_v30.k17_claim_started(rid,pno,rk) x; RETURN;
    END IF;
    SELECT q.session_id INTO sid FROM pgagent_v30.runs q WHERE q.run_id=rid;
    SELECT q.* INTO s FROM pgagent_v30.sessions q WHERE q.session_id=sid AND q.active FOR UPDATE OF q;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'UNAVAILABLE'::text,NULL::bytea; RETURN; END IF;
    PERFORM b.session_id FROM pgagent_v30.session_binding b JOIN pg_roles l ON l.oid=b.login_oid AND l.rolname=b.login_name
     WHERE (b.session_id,b.principal_id)=(sid,s.principal_id) AND b.active AND l.rolcanlogin AND l.rolname=session_user
       AND pg_has_role(l.oid,'pgagent_v30_evaluation'::regrole,'USAGE') FOR SHARE OF b;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'UNAVAILABLE'::text,NULL::bytea; RETURN; END IF;
    SELECT q.* INTO r FROM pgagent_v30.runs q WHERE (q.run_id,q.session_id)=(rid,sid) FOR UPDATE OF q;
    SELECT q.* INTO d FROM pgagent_v30.decision q WHERE (q.run_id,q.point_no)=(rid,pno) FOR UPDATE OF q;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'POINT_NOT_FOUND'::text,NULL::bytea; RETURN; END IF;
    now_at:=clock_timestamp();
    IF now_at>=r.deadline OR d.status='expired' THEN RETURN QUERY SELECT 'rejected'::text,'DEADLINE'::text,NULL::bytea; RETURN; END IF;
    IF r.stage<>'deciding' OR d.status<>'open' OR d.revision<>r.revision THEN
        RETURN QUERY SELECT 'rejected'::text,'POINT_NOT_OPEN'::text,NULL::bytea; RETURN;
    END IF;
    SELECT q.* INTO f FROM pgagent_v30.run_fact q WHERE (q.run_id,q.fact_seq)=(rid,d.trigger_fact_seq);
    IF FOUND AND ((pno=3 AND f.kind='tools-done') OR (pno IN (4,5) AND f.kind='answer-candidate')) THEN
        RETURN QUERY SELECT x.status,x.code,x.result_frame FROM pgagent_v30.k17_claim_answer(rid,pno,rk,s.principal_id,sid,now_at) x;
        RETURN;
    END IF;
    IF pno<>2 OR d.predecessor_point_no IS DISTINCT FROM 1::bigint OR NOT FOUND OR f.kind<>'model-batch' THEN
        RETURN QUERY SELECT 'rejected'::text,'UNSUPPORTED_FACT'::text,NULL::bytea; RETURN;
    END IF;
    IF f.fact_seq<2 OR f.fact_seq>4294967295 OR f.fact_seq<>r.fact_hi THEN
        RETURN QUERY SELECT 'rejected'::text,'BAD_PREDECESSOR'::text,NULL::bytea; RETURN;
    END IF;
    seed:=pgagent_v30.k17_batch_seed(rid,f.fact_seq,f.private_frame);
    IF seed IS NULL THEN RETURN QUERY SELECT 'rejected'::text,'BAD_PREDECESSOR'::text,NULL::bytea; RETURN; END IF;
    req:='\x4b31334301'::bytea||uuid_send(rid)||int8send(pno);
    SELECT q.* INTO old FROM pgagent_v30.command_request q WHERE (q.principal_id,q.session_id,q.request_key)=(s.principal_id,sid,rk);
    request_exists:=FOUND;
    IF request_exists AND (old.operation<>'claim_decision' OR old.request_frame<>req) THEN
        RETURN QUERY SELECT 'conflict'::text,'CONFLICT'::text,NULL::bytea; RETURN;
    END IF;
    SELECT q.* INTO deploy FROM pgagent_v30.start_profile q WHERE (q.session_id,q.principal_id,q.workspace_id)=(sid,s.principal_id,s.workspace_id);
    SELECT q.private_frame INTO start_wire FROM pgagent_v30.run_fact q WHERE (q.run_id,q.fact_seq,q.kind)=(rid,1,'started');
    SELECT substring(q.pin_frame FROM 56 FOR 16) INTO publication FROM pgagent_v30.run_pin q
        WHERE (q.run_id,q.consumer,q.requirement)=(rid,'agent','input') AND octet_length(q.pin_frame)=71;
    IF deploy.profile_id IS NULL OR octet_length(start_wire) IS DISTINCT FROM 54 OR publication IS NULL OR publication=zero_id
       OR (r.required_consumer,r.required_requirement)<>('agent','bundle') THEN
        RETURN QUERY SELECT 'rejected'::text,'ARTIFACT_BLOCKED'::text,NULL::bytea; RETURN;
    END IF;
    IF substring(start_wire FROM 1 FOR 21)<>'\x840150'::bytea||deploy.profile_id||'\x5820'::bytea
       OR get_byte(start_wire,53)<>3 OR deploy.ceiling<>3 OR substring(deploy.leaves FROM 33 FOR 96)<>model_pin||tool_a||tool_b THEN
        RETURN QUERY SELECT 'rejected'::text,'ARTIFACT_BLOCKED'::text,NULL::bytea; RETURN;
    END IF;
    graph_wire:='\x4b31324701'::bytea||deploy.profile_id||'\x03'::bytea;
    FOR j IN 1..8 LOOP
        IF j=8 THEN graph:=sha256(graph_wire); END IF;
        leaf:=CASE WHEN j<=6 THEN substring(deploy.leaves FROM 1+(j-1)*32 FOR 32) WHEN j=7 THEN substring(start_wire FROM 22 FOR 32) ELSE graph END;
        slot_byte:=set_byte('\x00'::bytea,0,j);
        IF j<8 THEN graph_wire:=graph_wire||slot_byte||leaf; END IF;
        SELECT q.* INTO pin FROM pgagent_v30.run_pin q WHERE (q.run_id,q.consumer,q.requirement)=(rid,'agent',slot_names[j]);
        IF NOT FOUND OR pin.artifact_digest<>leaf OR pin.pin_frame<>'\x4b31324201'::bytea||slot_byte||deploy.profile_id||'\x03'::bytea
            ||leaf||(CASE WHEN j<7 THEN zero_id ELSE publication END) THEN
            RETURN QUERY SELECT 'rejected'::text,'ARTIFACT_BLOCKED'::text,NULL::bytea; RETURN;
        END IF;
    END LOOP;
    SELECT q.input_digest INTO input_ref FROM pgagent_v30.input_snapshot q WHERE (q.run_id,q.consumer,q.requirement)=(rid,'agent','input')
        AND q.input_frame='\x4b31324901'::bytea||substring(start_wire FROM 22 FOR 32);
    IF input_ref IS NULL OR (SELECT count(*) FROM pgagent_v30.run_pin q WHERE q.run_id=rid)<>8 THEN
        RETURN QUERY SELECT 'rejected'::text,'ARTIFACT_BLOCKED'::text,NULL::bytea; RETURN;
    END IF;
    SELECT q.* INTO policy FROM pgagent_v30.accept_profile q WHERE q.run_id=rid FOR SHARE OF q;
    IF NOT FOUND OR policy.bundle_digest<>graph OR policy.tool_cap<>2 THEN
        RETURN QUERY SELECT 'rejected'::text,'PROFILE_UNAUTHORIZED'::text,NULL::bytea; RETURN;
    END IF;
    PERFORM q.unit FROM pgagent_v30.run_budget q WHERE q.run_id=rid ORDER BY q.unit COLLATE "C" FOR SHARE OF q;
    IF (SELECT count(*) FROM pgagent_v30.run_budget q WHERE q.run_id=rid AND q.cap=CASE q.unit
        WHEN 'steps' THEN policy.step_cap WHEN 'tokens' THEN policy.token_cap WHEN 'tool_calls' THEN policy.tool_cap END)<>3
        OR NOT pgagent_v30.k14_balanced(rid) THEN RETURN QUERY SELECT 'rejected'::text,'BAD_BUDGET'::text,NULL::bytea; RETURN; END IF;
    SELECT q.cap-q.used-q.held INTO steps FROM pgagent_v30.run_budget q WHERE (q.run_id,q.unit)=(rid,'steps');
    SELECT q.cap-q.used-q.held INTO tokens FROM pgagent_v30.run_budget q WHERE (q.run_id,q.unit)=(rid,'tokens');
    IF steps<2 OR NOT EXISTS (SELECT FROM pgagent_v30.run_budget q WHERE (q.run_id,q.unit)=(rid,'tool_calls') AND q.cap-q.used-q.held=2) THEN
        RETURN QUERY SELECT 'rejected'::text,'BUDGET_EXCEEDED'::text,NULL::bytea; RETURN;
    END IF;
    deadline_ms:=floor(extract(epoch FROM r.deadline)*1000);
    left_ms:=floor(extract(epoch FROM (r.deadline-now_at))*1000);
    IF left_ms NOT BETWEEN 1 AND 3600000 OR deadline_ms<0 THEN RETURN QUERY SELECT 'rejected'::text,'DEADLINE'::text,NULL::bytea; RETURN; END IF;
    offer_no:=get_byte(sha256(uuid_send(rid)||int8send(pno)),0);
    -- The script's committed input byte selects two bounded pure table indices;
    -- the slot order is fixed by the validated 0x530304xx model plan.
    tool_args:=ARRAY[set_byte('\x00'::bytea,0,seed%4),set_byte('\x00'::bytea,0,(seed+1)%4)];
    FOR j IN 1..2 LOOP
        leaf:=CASE WHEN j=1 THEN tool_a ELSE tool_b END;
        member_bytes:=member_bytes||int4send(j)||set_byte('\x00'::bytea,0,j+2)||leaf||int4send(1)||tool_args[j]
            ||int8send(1::bigint)||int8send(0::bigint)||int8send(1::bigint);
    END LOOP;
    offer_bytes:='\x4b31344f01'::bytea||int4send(offer_no)||'\x01'::bytea||int8send(deadline_ms)||'\x0100'::bytea
        ||sha256(f.private_frame)||substring(int8send(f.fact_seq) FROM 5)||int4send(2)||member_bytes;
    offer_sha:=sha256('\x4b31334c01'::bytea||int4send(1)||offer_bytes);
    fund:=sha256('\x4b31334401'::bytea||runner_pin||model_pin);
    IF d.snapshot_frame IS NULL THEN
        IF d.current_try IS NOT NULL OR request_exists OR EXISTS (SELECT FROM pgagent_v30.offer q WHERE (q.run_id,q.point_no)=(rid,pno))
            OR EXISTS (SELECT FROM pgagent_v30.evaluation q WHERE (q.run_id,q.point_no)=(rid,pno)) THEN
            RETURN QUERY SELECT 'rejected'::text,'CLAIM_STATE_INCONSISTENT'::text,NULL::bytea; RETURN;
        END IF;
        material:=sha256('\x4b31334601'::bytea||int8send(f.fact_seq)||uuid_send(f.producer_id)
            ||pgagent_v30.k13_blob(3,convert_to(f.kind,'UTF8'))||pgagent_v30.k13_blob(2,f.private_frame));
        frame:='\xb6000101'::bytea||pgagent_v30.k13_blob(3,convert_to(pgagent_v30.k13_lineage(),'UTF8'))
            ||'\x02'::bytea||pgagent_v30.k13_blob(3,convert_to(s.principal_id::text,'UTF8'))
            ||'\x03'::bytea||pgagent_v30.k13_blob(3,convert_to(s.workspace_id::text,'UTF8'))
            ||'\x04'::bytea||pgagent_v30.k13_blob(3,convert_to(sid::text,'UTF8'))
            ||'\x05'::bytea||pgagent_v30.k13_blob(3,convert_to(rid::text,'UTF8'))
            ||'\x06'::bytea||pgagent_v30.k13_head(0,pno)||'\x07'::bytea||pgagent_v30.k13_head(0,d.revision)
            ||'\x085820'::bytea||graph||'\x095820'::bytea||substring(deploy.leaves FROM 1 FOR 32)
            ||'\x0a5820'::bytea||sha256(convert_to('pgagent:v30:policy-state:opaque:v1','UTF8'))
            ||'\x0b5820'::bytea||sha256(r.state_frame)||'\x0c5820'::bytea||material||'\x0df60e5820'::bytea||offer_sha
            ||'\x0f5820'::bytea||input_ref||'\x10'::bytea||pgagent_v30.k13_head(0,deadline_ms)
            ||'\x115820'::bytea||sha256('\x4b31334201'::bytea||int4send(steps::integer)||int8send(tokens)||int8send(left_ms)||model_pin)
            ||'\x1283'::bytea||pgagent_v30.k13_head(0,steps)||pgagent_v30.k13_head(0,tokens)||pgagent_v30.k13_head(0,left_ms)
            ||'\x13818401'::bytea||pgagent_v30.k13_head(0,f.fact_seq)||'\x60f4148183'::bytea||pgagent_v30.k13_head(0,offer_no)
            ||'\x8201'::bytea||pgagent_v30.k13_head(0,f.fact_seq)||'\x0115'::bytea||pgagent_v30.k13_blob(2,r.state_frame);
        bound:=sha256(bind_domain||frame);
    ELSE
        frame:=d.snapshot_frame; bound:=d.binding;
        IF bound IS DISTINCT FROM sha256(bind_domain||frame)
           OR (SELECT count(*) FROM pgagent_v30.offer q WHERE (q.run_id,q.point_no)=(rid,pno))<>1
           OR NOT EXISTS (SELECT FROM pgagent_v30.offer q WHERE (q.run_id,q.point_no,q.offer_id,q.offer_frame)=(rid,pno,offer_no,offer_bytes))
           OR (SELECT count(*) FROM pgagent_v30.batch_member m WHERE (m.run_id,m.point_no)=(rid,pno))<>2
           OR EXISTS (SELECT FROM pgagent_v30.batch_member m WHERE (m.run_id,m.point_no)=(rid,pno) AND
                (m.offer_id<>offer_no OR m.slot<>m.ordinal+2 OR m.argument<>tool_args[m.ordinal]
                 OR m.target_digest<>(CASE WHEN m.ordinal=1 THEN tool_a ELSE tool_b END))) THEN
            RETURN QUERY SELECT 'rejected'::text,'FROZEN_STATE_INCONSISTENT'::text,NULL::bytea; RETURN;
        END IF;
        FOR ev IN SELECT q.* FROM pgagent_v30.evaluation q WHERE (q.run_id,q.point_no)=(rid,pno) ORDER BY q.try_no LOOP
            used:=used+1;
            IF ev.try_no<>used OR ev.charge_frame IS DISTINCT FROM pgagent_v30.k13_charge(fund,used,bound,offer_sha) THEN
                RETURN QUERY SELECT 'rejected'::text,'CLAIM_LEDGER_INCONSISTENT'::text,NULL::bytea; RETURN;
            END IF;
        END LOOP;
        IF used=0 OR d.current_try IS DISTINCT FROM used THEN RETURN QUERY SELECT 'rejected'::text,'CLAIM_LEDGER_INCONSISTENT'::text,NULL::bytea; RETURN; END IF;
        IF request_exists THEN
            IF octet_length(old.result_frame)<>38+octet_length(frame) THEN
                RETURN QUERY SELECT 'rejected'::text,'CLAIM_RECEIPT_INCONSISTENT'::text,NULL::bytea; RETURN;
            END IF;
            IF substring(old.result_frame FROM 1 FOR 5)<>'\x4b31335201'::bytea OR get_byte(old.result_frame,5) NOT BETWEEN 1 AND used
               OR substring(old.result_frame FROM 7)<>bound||frame THEN
                RETURN QUERY SELECT 'rejected'::text,'CLAIM_RECEIPT_INCONSISTENT'::text,NULL::bytea; RETURN;
            END IF;
            RETURN QUERY SELECT 'replay'::text,NULL::text,old.result_frame; RETURN;
        END IF;
    END IF;
    IF used>=2 THEN RETURN QUERY SELECT 'rejected'::text,'TRY_LIMIT'::text,NULL::bytea; RETURN; END IF;
    IF clock_timestamp()>=r.deadline THEN RETURN QUERY SELECT 'rejected'::text,'DEADLINE'::text,NULL::bytea; RETURN; END IF;
    IF used=0 THEN
        INSERT INTO pgagent_v30.offer VALUES (rid,pno,offer_no,offer_bytes);
        INSERT INTO pgagent_v30.batch_member VALUES (rid,pno,offer_no,1,3,tool_a,tool_args[1]),(rid,pno,offer_no,2,4,tool_b,tool_args[2]);
    END IF;
    used:=used+1;
    INSERT INTO pgagent_v30.evaluation VALUES (rid,pno,used,pgagent_v30.k13_charge(fund,used,bound,offer_sha));
    UPDATE pgagent_v30.decision q SET snapshot_frame=frame,binding=bound,current_try=used WHERE (q.run_id,q.point_no)=(rid,pno);
    reply:='\x4b31335201'::bytea||set_byte('\x00'::bytea,0,used)||bound||frame;
    INSERT INTO pgagent_v30.command_request VALUES (s.principal_id,sid,rk,'claim_decision',req,sha256(req),reply);
    RETURN QUERY SELECT 'accepted'::text,NULL::text,reply;
END
$fn$;

-- Private projection for the next synthetic model. It is derived from the
-- accepted batch and original settled evidence, not from caller samples, a
-- mutable result cache or the fact's summary. No writer or send permit here.
CREATE FUNCTION pgagent_v30.k17_tools_context(rid uuid, pno bigint)
RETURNS bytea LANGUAGE plpgsql STABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    d pgagent_v30.decision%ROWTYPE;
    parent pgagent_v30.decision%ROWTYPE;
    fact pgagent_v30.run_fact%ROWTYPE;
    accepted pgagent_v30.accept_once%ROWTYPE;
    off pgagent_v30.offer%ROWTYPE;
    e pgagent_v30.effect%ROWTYPE;
    t pgagent_v30.attempt%ROWTYPE;
    a pgagent_v30.send_authorization%ROWTYPE;
    o pgagent_v30.send_outcome%ROWTYPE;
    receipt pgagent_v30.receipt%ROWTYPE;
    m pgagent_v30.batch_member%ROWTYPE;
    settle_seq bigint;
    earlier_seq bigint;
    count_seen int:=0;
    tail_count int:=0;
    tuple bytea;
    member_bytes bytea;
    ordered bytea:=''::bytea;
    context_bytes bytea:=''::bytea;
    ought_to_open bigint;
    output_kind integer;
    committed_offer_sha bytea;
    accepted_members bytea:=''::bytea;
    predecessor_frame bytea;
    seed integer;
BEGIN
    IF pno<>3 THEN RETURN NULL; END IF;
    SELECT q.* INTO d FROM pgagent_v30.decision q WHERE (q.run_id,q.point_no)=(rid,pno);
    IF NOT FOUND OR d.predecessor_point_no IS DISTINCT FROM 2::bigint THEN RETURN NULL; END IF;
    SELECT q.* INTO fact FROM pgagent_v30.run_fact q WHERE (q.run_id,q.fact_seq)=(rid,d.trigger_fact_seq);
    IF NOT FOUND OR fact.kind<>'tools-done' OR fact.fact_seq NOT BETWEEN 3 AND 4294967295
       OR octet_length(fact.private_frame)<>385 OR fact.producer_id IS DISTINCT FROM
          encode(substring(sha256('\x4b31364201'::bytea||uuid_send(rid)||int8send(2::bigint)) FROM 1 FOR 16),'hex')::uuid THEN RETURN NULL; END IF;
    SELECT q.* INTO parent FROM pgagent_v30.decision q WHERE (q.run_id,q.point_no,q.status)=(rid,2,'consumed');
    IF NOT FOUND OR parent.binding IS NULL OR parent.accepted_offer IS NULL OR parent.accepted_try IS NULL
       OR parent.predecessor_point_no IS DISTINCT FROM 1::bigint THEN RETURN NULL; END IF;
    SELECT q.private_frame INTO predecessor_frame FROM pgagent_v30.run_fact q
       WHERE (q.run_id,q.fact_seq,q.kind)=(rid,parent.trigger_fact_seq,'model-batch');
    IF NOT FOUND OR parent.trigger_fact_seq NOT BETWEEN 2 AND 4294967295 THEN RETURN NULL; END IF;
    seed:=pgagent_v30.k17_batch_seed(rid,parent.trigger_fact_seq,predecessor_frame);
    IF seed IS NULL THEN RETURN NULL; END IF;
    SELECT q.* INTO accepted FROM pgagent_v30.accept_once q WHERE (q.run_id,q.point_no)=(rid,2);
    IF NOT FOUND OR accepted.fact_seq<>parent.trigger_fact_seq+1 OR fact.fact_seq<>accepted.fact_seq+3
       OR octet_length(accepted.result_frame)<>74 OR octet_length(accepted.proposal_frame) NOT BETWEEN 113 AND 65649 THEN RETURN NULL; END IF;
    IF substring(accepted.result_frame FROM 1 FOR 42)<>('\x4b3134520101'::bytea||parent.binding||int4send(2))
       OR pgagent_v30.k16_u32(accepted.proposal_frame,109)<>octet_length(accepted.proposal_frame)-113
       OR substring(accepted.proposal_frame FROM 1 FOR 73) IS DISTINCT FROM
          ('\x4b31345001'::bytea||uuid_send(rid)||int8send(2::bigint)||int4send(parent.accepted_try)||int8send(parent.revision)||parent.binding)
       OR substring(accepted.proposal_frame FROM 106 FOR 4)<>substring(int8send(parent.accepted_offer) FROM 5)
       OR NOT EXISTS(SELECT FROM pgagent_v30.run_fact f WHERE (f.run_id,f.fact_seq,f.kind)=(rid,accepted.fact_seq,'accepted')
           AND f.producer_id=encode(substring(sha256('\x4b31344601'::bytea||uuid_send(rid)||int8send(2::bigint)) FROM 1 FOR 16),'hex')::uuid
           AND f.private_frame='\x4b31344101'::bytea||int4send(octet_length(accepted.proposal_frame))||accepted.proposal_frame||accepted.result_frame) THEN RETURN NULL; END IF;
    SELECT q.* INTO off FROM pgagent_v30.offer q WHERE (q.run_id,q.point_no,q.offer_id)=(rid,2,parent.accepted_offer);
    IF NOT FOUND OR substring(off.offer_frame FROM 1 FOR 10) IS DISTINCT FROM
       ('\x4b31344f01'::bytea||substring(int8send(parent.accepted_offer) FROM 5)||'\x01'::bytea) THEN RETURN NULL; END IF;
    committed_offer_sha:=sha256(off.offer_frame);
    -- Rebuild both known entries even when completion/settlement was B then A.
    FOR e IN SELECT q.* FROM pgagent_v30.effect q WHERE (q.run_id,q.point_no)=(rid,2) ORDER BY q.ordinal LOOP
        count_seen:=count_seen+1;
        IF count_seen>2 OR e.ordinal<>count_seen OR e.state<>'settled'
           OR substring(accepted.result_frame FROM 43+16*(count_seen-1) FOR 16)<>uuid_send(e.effect_id) THEN RETURN NULL; END IF;
        SELECT q.* INTO m FROM pgagent_v30.batch_member q WHERE (q.run_id,q.point_no,q.offer_id,q.ordinal)=(rid,2,parent.accepted_offer,e.ordinal);
        IF NOT FOUND OR m.slot<>e.ordinal+2 OR m.argument<>set_byte('\x00'::bytea,0,(seed+e.ordinal-1)%4)
           OR m.target_digest<>(CASE WHEN m.slot=3 THEN
               '\x405e1bec5a673d31f1f18f00d8e3187e743920854ea2113ae97859a7d85e73eb'::bytea
               ELSE '\x25e77d7671cc05051e37efb9bc1b38ccb111d759379bddaccbc61fba0c174daf'::bytea END)
           OR NOT EXISTS(SELECT FROM pgagent_v30.run_pin q WHERE (q.run_id,q.consumer,q.requirement,q.artifact_digest)=
               (rid,'agent',CASE WHEN m.slot=3 THEN 'tool-a' ELSE 'tool-b' END,m.target_digest)) THEN RETURN NULL; END IF;
        member_bytes:=int4send(e.ordinal)||set_byte('\x00'::bytea,0,m.slot)||m.target_digest||int4send(octet_length(m.argument))
                   ||m.argument||int8send(1::bigint)||int8send(0::bigint)||int8send(1::bigint);
        accepted_members:=accepted_members||member_bytes;
        IF e.request_frame IS DISTINCT FROM ('\x4b31345101'::bytea||parent.binding||committed_offer_sha||'\x01'::bytea
                ||int4send(e.ordinal)||int4send(octet_length(member_bytes))||member_bytes) THEN RETURN NULL; END IF;
        SELECT q.* INTO t FROM pgagent_v30.attempt q WHERE (q.effect_id,q.attempt_no)=(e.effect_id,1);
        IF NOT FOUND THEN RETURN NULL; END IF;
        SELECT q.* INTO a FROM pgagent_v30.send_authorization q WHERE (q.effect_id,q.attempt_no,q.owner_epoch,q.fence)=
             (e.effect_id,t.attempt_no,t.owner_epoch,t.fence);
        IF NOT FOUND OR a.request_digest<>sha256(e.request_frame) THEN RETURN NULL; END IF;
        tuple:=uuid_send(e.effect_id)||uuid_send(rid)||int8send(2::bigint)||int4send(e.ordinal)||int4send(t.attempt_no)
            ||uuid_send(t.owner_id)||int8send(t.owner_epoch)||int8send(t.fence)||a.request_digest;
        SELECT q.* INTO receipt FROM pgagent_v30.receipt q WHERE (q.effect_id,q.attempt_no,q.outcome_kind)=(e.effect_id,1,'known');
        IF NOT FOUND OR octet_length(receipt.settlement_frame)<>165 THEN RETURN NULL; END IF;
        SELECT q.* INTO o FROM pgagent_v30.send_outcome q WHERE (q.effect_id,q.attempt_no,q.outcome_kind)=(e.effect_id,1,'known');
        IF NOT FOUND OR octet_length(o.evidence_bytes)<>128 OR o.evidence_digest IS DISTINCT FROM sha256(o.evidence_bytes)
           OR EXISTS(SELECT FROM pgagent_v30.send_outcome u WHERE (u.effect_id,u.attempt_no,u.outcome_kind)=(e.effect_id,1,'unknown')) THEN RETURN NULL; END IF;
        IF substring(o.evidence_bytes FROM 1 FOR 117)<>('\x4b31364501'::bytea||tuple)
           OR get_byte(o.evidence_bytes,117) NOT IN (1,2) OR get_byte(o.evidence_bytes,118)<>m.slot
           OR pgagent_v30.k16_result_matches(e.request_frame,o.evidence_bytes) IS DISTINCT FROM true THEN RETURN NULL; END IF;
        SELECT q.fact_seq INTO settle_seq FROM pgagent_v30.run_fact q WHERE q.run_id=rid AND q.kind='settled'
           AND q.producer_id=encode(substring(sha256('\x4b31364601'::bytea||uuid_send(rid)||uuid_send(e.effect_id)) FROM 1 FOR 16),'hex')::uuid
           AND q.private_frame=receipt.settlement_frame;
        IF NOT FOUND OR settle_seq NOT BETWEEN accepted.fact_seq+1 AND fact.fact_seq-1
           OR settle_seq IS NOT DISTINCT FROM earlier_seq THEN RETURN NULL; END IF;
        earlier_seq:=settle_seq;
        ought_to_open:=CASE WHEN settle_seq=fact.fact_seq-1 THEN pno ELSE 0 END;
        IF ought_to_open<>0 THEN tail_count:=tail_count+1; END IF;
        IF receipt.settlement_frame<>('\x4b31365201'::bytea||tuple||o.evidence_digest||int8send(settle_seq)||int8send(ought_to_open)) THEN RETURN NULL; END IF;
        ordered:=ordered||int4send(e.ordinal)||uuid_send(e.effect_id)||sha256(receipt.settlement_frame)||int4send(128)||o.evidence_bytes;
        output_kind:=get_byte(o.evidence_bytes,117);
        context_bytes:=context_bytes||int4send(e.ordinal)||set_byte('\x00'::bytea,0,m.slot)||set_byte('\x00'::bytea,0,output_kind)
            ||substring(o.evidence_bytes FROM 120 FOR 8)||a.request_digest||sha256(receipt.settlement_frame);
    END LOOP;
    IF count_seen<>2 OR tail_count<>1 OR fact.private_frame<>('\x4b31364701'::bytea||int8send(2::bigint)||int4send(2)||ordered)
       OR substring(off.offer_frame FROM 19)<>('\x0100'::bytea||sha256(predecessor_frame)||substring(int8send(parent.trigger_fact_seq) FROM 5)
           ||int4send(2)||accepted_members) THEN RETURN NULL; END IF;
    RETURN '\x4b31375401'::bytea||uuid_send(rid)||int8send(2::bigint)||int8send(fact.fact_seq)||int4send(2)||context_bytes;
END
$fn$;

-- Normal second-model offer material for a currently open, in-time point.
-- Historical context remains available to the private future sender after
-- Accept. Offer construction itself still conveys no evaluation/send permit.
CREATE FUNCTION pgagent_v30.k17_answer_offer(rid uuid,pno bigint,local_id bigint)
RETURNS bytea LANGUAGE plpgsql STABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    context_bytes bytea;
    model bytea;
    end_ms bigint;
BEGIN
    IF pno<>3 OR local_id NOT BETWEEN 0 AND 4294967295 THEN RETURN NULL; END IF;
    SELECT p.artifact_digest,floor(extract(epoch FROM r.deadline)*1000) INTO model,end_ms
      FROM pgagent_v30.runs r JOIN pgagent_v30.run_pin p USING(run_id)
      JOIN pgagent_v30.decision d ON (d.run_id,d.point_no)=(r.run_id,pno)
      WHERE r.run_id=rid AND (p.consumer,p.requirement)=('agent','model') AND r.stage='deciding'
        AND r.deadline>statement_timestamp() AND (d.status,d.revision,d.trigger_fact_seq)=('open',r.revision,r.fact_hi);
    IF NOT FOUND OR model<>'\xf2505e62fa5d78fc7b206ca2e942b6d0710fe685ddf053efae62aa0b511b9282'::bytea OR end_ms<0 THEN RETURN NULL; END IF;
    context_bytes:=pgagent_v30.k17_tools_context(rid,pno);
    IF context_bytes IS NULL THEN RETURN NULL; END IF;
    RETURN '\x4b31374f01'::bytea||substring(int8send(local_id) FROM 5)||'\x0000'::bytea||int8send(pno)
         ||substring(context_bytes FROM 34 FOR 4)||model||sha256(context_bytes)||int8send(end_ms);
END
$fn$;

-- Seal-time clock projection is an immutable, private input of the point, not
-- an execution lease. Accept rebuilds the entire frame with this exact value.
CREATE TABLE pgagent_v30.answer_freeze (
    run_id uuid NOT NULL,
    point_no bigint NOT NULL CHECK (point_no IN (3,4,5)),
    left_ms bigint NOT NULL CHECK (left_ms BETWEEN 1 AND 3600000),
    PRIMARY KEY (run_id,point_no),
    FOREIGN KEY (run_id,point_no) REFERENCES pgagent_v30.decision
);

-- Caller holds session -> run -> point locks. This private function computes
-- the same projection for both claim and accept and performs no writes.
CREATE FUNCTION pgagent_v30.k17_answer_projection(rid uuid, left_ms bigint)
RETURNS TABLE(local_id bigint,offer_bytes bytea,frame bytea,policy_sha bytea,accounting bytea,offer_sha bytea,context_bytes bytea)
LANGUAGE plpgsql STABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    r pgagent_v30.runs%ROWTYPE;
    s pgagent_v30.sessions%ROWTYPE;
    d pgagent_v30.decision%ROWTYPE;
    f pgagent_v30.run_fact%ROWTYPE;
    deploy pgagent_v30.start_profile%ROWTYPE;
    profile pgagent_v30.accept_profile%ROWTYPE;
    pin pgagent_v30.run_pin%ROWTYPE;
    start_wire bytea;
    location bytea;
    input_ref bytea;
    graph_wire bytea;
    graph bytea;
    leaf bytea;
    slot bytea;
    model bytea;
    fact_hash bytea;
    steps bigint;
    tokens bigint;
    deadline_ms bigint;
    slots constant text[]:=ARRAY['policy','model','tool-a','tool-b','wit','golden','input','bundle'];
    zero_id constant bytea:=decode(repeat('00',16),'hex');
    runner_pin constant bytea:='\x1140d2ec3a2ed2d77b97552b3c09e75ac1bfea29261d9a6c1fa75b563942e03b';
BEGIN
    IF left_ms NOT BETWEEN 1 AND 3600000 THEN RETURN; END IF;
    SELECT q.* INTO r FROM pgagent_v30.runs q WHERE q.run_id=rid AND q.stage='deciding'
        AND (q.required_consumer,q.required_requirement)=('agent','bundle');
    IF NOT FOUND THEN RETURN; END IF;
    SELECT q.* INTO s FROM pgagent_v30.sessions q WHERE q.session_id=r.session_id AND q.active;
    IF NOT FOUND THEN RETURN; END IF;
    SELECT q.* INTO d FROM pgagent_v30.decision q WHERE (q.run_id,q.point_no,q.status,q.revision,q.trigger_fact_seq)=(rid,3,'open',r.revision,r.fact_hi);
    IF NOT FOUND THEN RETURN; END IF;
    SELECT q.* INTO f FROM pgagent_v30.run_fact q WHERE (q.run_id,q.fact_seq,q.kind)=(rid,d.trigger_fact_seq,'tools-done');
    IF NOT FOUND THEN RETURN; END IF;
    context_bytes:=pgagent_v30.k17_tools_context(rid,3);
    IF context_bytes IS NULL THEN RETURN; END IF;
    SELECT q.* INTO deploy FROM pgagent_v30.start_profile q WHERE (q.session_id,q.principal_id,q.workspace_id)=(s.session_id,s.principal_id,s.workspace_id);
    SELECT q.private_frame INTO start_wire FROM pgagent_v30.run_fact q WHERE (q.run_id,q.fact_seq,q.kind)=(rid,1,'started');
    SELECT substring(q.pin_frame FROM 56 FOR 16) INTO location FROM pgagent_v30.run_pin q
           WHERE (q.run_id,q.consumer,q.requirement)=(rid,'agent','input') AND octet_length(q.pin_frame)=71;
    IF deploy.profile_id IS NULL OR octet_length(start_wire) IS DISTINCT FROM 54 OR location IS NULL OR location=zero_id THEN RETURN; END IF;
    IF substring(start_wire FROM 1 FOR 21)<>'\x840150'::bytea||deploy.profile_id||'\x5820'::bytea
       OR get_byte(start_wire,53)<>3 OR deploy.ceiling<>3 THEN RETURN; END IF;
    graph_wire:='\x4b31324701'::bytea||deploy.profile_id||'\x03'::bytea;
    FOR j IN 1..8 LOOP
        IF j=8 THEN graph:=sha256(graph_wire); END IF;
        leaf:=CASE WHEN j<=6 THEN substring(deploy.leaves FROM 1+(j-1)*32 FOR 32)
                  WHEN j=7 THEN substring(start_wire FROM 22 FOR 32) ELSE graph END;
        slot:=set_byte('\x00'::bytea,0,j);
        IF j<8 THEN graph_wire:=graph_wire||slot||leaf; END IF;
        SELECT q.* INTO pin FROM pgagent_v30.run_pin q WHERE (q.run_id,q.consumer,q.requirement)=(rid,'agent',slots[j]);
        IF NOT FOUND OR pin.artifact_digest<>leaf OR pin.pin_frame<>'\x4b31324201'::bytea||slot||deploy.profile_id||'\x03'::bytea
           ||leaf||(CASE WHEN j<7 THEN zero_id ELSE location END) THEN RETURN; END IF;
    END LOOP;
    SELECT q.input_digest INTO input_ref FROM pgagent_v30.input_snapshot q WHERE (q.run_id,q.consumer,q.requirement)=(rid,'agent','input')
        AND q.input_frame='\x4b31324901'::bytea||substring(start_wire FROM 22 FOR 32);
    IF input_ref IS NULL OR (SELECT count(*) FROM pgagent_v30.run_pin q WHERE q.run_id=rid)<>8 THEN RETURN; END IF;
    SELECT q.* INTO profile FROM pgagent_v30.accept_profile q WHERE (q.run_id,q.bundle_digest,q.tool_cap)=(rid,graph,2);
    IF NOT FOUND OR NOT pgagent_v30.k14_balanced(rid) THEN RETURN; END IF;
    IF (SELECT count(*) FROM pgagent_v30.run_budget q WHERE q.run_id=rid AND q.cap=CASE q.unit
          WHEN 'steps' THEN profile.step_cap WHEN 'tokens' THEN profile.token_cap WHEN 'tool_calls' THEN profile.tool_cap END)<>3 THEN RETURN; END IF;
    IF EXISTS (SELECT FROM pgagent_v30.effect e WHERE e.run_id=rid AND e.state NOT IN ('settled','abandoned_not_sent'))
       OR EXISTS (SELECT FROM pgagent_v30.budget_hold b WHERE b.run_id=rid AND b.purpose='member' AND b.held>0) THEN RETURN; END IF;
    -- Closing is already held at Start; mandatory review budget must remain
    -- untouched through the second Normal call, not be spent or recreated here.
    IF NOT EXISTS (SELECT FROM pgagent_v30.budget_hold b WHERE b.run_id=rid AND b.purpose='closing' AND b.unit='steps'
                    AND b.reserved=1 AND b.held=1)
       OR (profile.review_required AND (SELECT count(*) FROM pgagent_v30.budget_hold b WHERE b.run_id=rid AND b.purpose='review'
              AND ((b.unit='steps' AND b.reserved=1 AND b.held=1) OR (b.unit='tokens' AND b.reserved=1024 AND b.held=1024)))<>2) THEN RETURN; END IF;
    SELECT q.cap-q.held-q.used INTO steps FROM pgagent_v30.run_budget q WHERE (q.run_id,q.unit)=(rid,'steps');
    SELECT q.cap-q.held-q.used INTO tokens FROM pgagent_v30.run_budget q WHERE (q.run_id,q.unit)=(rid,'tokens');
    IF steps<1 OR tokens<1024 THEN RETURN; END IF;
    model:=substring(deploy.leaves FROM 33 FOR 32); policy_sha:=substring(deploy.leaves FROM 1 FOR 32);
    local_id:=get_byte(sha256(uuid_send(rid)||int8send(3::bigint)),0);
    offer_bytes:=pgagent_v30.k17_answer_offer(rid,3,local_id);
    IF offer_bytes IS NULL OR substring(offer_bytes FROM 56 FOR 32)<>sha256(context_bytes) THEN RETURN; END IF;
    offer_sha:=sha256('\x4b31334c01'::bytea||int4send(1)||offer_bytes);
    accounting:=sha256('\x4b31334401'::bytea||runner_pin||model);
    fact_hash:=sha256('\x4b31334601'::bytea||int8send(f.fact_seq)||uuid_send(f.producer_id)
        ||pgagent_v30.k13_blob(3,convert_to(f.kind,'UTF8'))||pgagent_v30.k13_blob(2,f.private_frame));
    deadline_ms:=floor(extract(epoch FROM r.deadline)*1000);
    frame:='\xb6000101'::bytea||pgagent_v30.k13_blob(3,convert_to(pgagent_v30.k13_lineage(),'UTF8'))
       ||'\x02'::bytea||pgagent_v30.k13_blob(3,convert_to(s.principal_id::text,'UTF8'))
       ||'\x03'::bytea||pgagent_v30.k13_blob(3,convert_to(s.workspace_id::text,'UTF8'))
       ||'\x04'::bytea||pgagent_v30.k13_blob(3,convert_to(s.session_id::text,'UTF8'))
       ||'\x05'::bytea||pgagent_v30.k13_blob(3,convert_to(rid::text,'UTF8'))
       ||'\x060307'::bytea||pgagent_v30.k13_head(0,d.revision)||'\x085820'::bytea||graph||'\x095820'::bytea||policy_sha
       ||'\x0a5820'::bytea||sha256(convert_to('pgagent:v30:policy-state:opaque:v1','UTF8'))
       ||'\x0b5820'::bytea||sha256(r.state_frame)||'\x0c5820'::bytea||fact_hash||'\x0df60e5820'::bytea||offer_sha
       ||'\x0f5820'::bytea||input_ref||'\x10'::bytea||pgagent_v30.k13_head(0,deadline_ms)
       ||'\x115820'::bytea||sha256('\x4b31334201'::bytea||int4send(steps::integer)||int8send(tokens)||int8send(left_ms)||model)
       ||'\x1283'::bytea||pgagent_v30.k13_head(0,steps)||pgagent_v30.k13_head(0,tokens)||pgagent_v30.k13_head(0,left_ms)
       ||'\x13818402'::bytea||pgagent_v30.k13_head(0,f.fact_seq)||'\x60f4148183'::bytea||pgagent_v30.k13_head(0,local_id)
       ||'\x8200000115'::bytea||pgagent_v30.k13_blob(2,r.state_frame);
    IF frame IS NOT NULL THEN RETURN NEXT; END IF;
END
$fn$;

-- Called only by the authenticated Claim wrapper, within its run/point locks.
CREATE FUNCTION pgagent_v30.k17_claim_answer(rid uuid,pno bigint,rk text,principal uuid,sid uuid,now_at timestamptz)
RETURNS TABLE(status text,code text,result_frame bytea)
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    d pgagent_v30.decision%ROWTYPE;
    r pgagent_v30.runs%ROWTYPE;
    old pgagent_v30.command_request%ROWTYPE;
    e pgagent_v30.evaluation%ROWTYPE;
    projection record;
    prior boolean;
    left_ms bigint;
    used integer:=0;
    req bytea;
    bound bytea;
    reply bytea;
BEGIN
    SELECT q.* INTO d FROM pgagent_v30.decision q WHERE (q.run_id,q.point_no)=(rid,pno);
    SELECT q.* INTO r FROM pgagent_v30.runs q WHERE (q.run_id,q.session_id)=(rid,sid);
    req:='\x4b31334301'::bytea||uuid_send(rid)||int8send(pno);
    SELECT q.* INTO old FROM pgagent_v30.command_request q WHERE (q.principal_id,q.session_id,q.request_key)=(principal,sid,rk);
    prior:=FOUND;
    IF prior AND (old.operation<>'claim_decision' OR old.request_frame<>req) THEN
        RETURN QUERY SELECT 'conflict'::text,'CONFLICT'::text,NULL::bytea; RETURN;
    END IF;
    IF d.snapshot_frame IS NULL THEN
        IF prior OR d.current_try IS NOT NULL OR EXISTS(SELECT FROM pgagent_v30.offer q WHERE (q.run_id,q.point_no)=(rid,pno))
           OR EXISTS(SELECT FROM pgagent_v30.evaluation q WHERE (q.run_id,q.point_no)=(rid,pno))
           OR EXISTS(SELECT FROM pgagent_v30.answer_freeze q WHERE (q.run_id,q.point_no)=(rid,pno)) THEN
            RETURN QUERY SELECT 'rejected'::text,'CLAIM_STATE_INCONSISTENT'::text,NULL::bytea; RETURN;
        END IF;
        left_ms:=floor(extract(epoch FROM (r.deadline-now_at))*1000);
    ELSE
        SELECT q.left_ms INTO left_ms FROM pgagent_v30.answer_freeze q WHERE (q.run_id,q.point_no)=(rid,pno);
        IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'FROZEN_STATE_INCONSISTENT'::text,NULL::bytea; RETURN; END IF;
    END IF;
    PERFORM q.unit FROM pgagent_v30.run_budget q WHERE q.run_id=rid ORDER BY q.unit COLLATE "C" FOR SHARE OF q;
    SELECT q.* INTO projection FROM pgagent_v30.k17_later_projection(rid,pno,left_ms) q;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'ANSWER_INPUT_BLOCKED'::text,NULL::bytea; RETURN; END IF;
    bound:=sha256(convert_to('pgagent:v30:point.binding:v1','UTF8')||'\x00'::bytea||projection.frame);
    IF d.snapshot_frame IS NOT NULL THEN
        IF d.snapshot_frame IS DISTINCT FROM projection.frame OR d.binding IS DISTINCT FROM bound
           OR (SELECT count(*) FROM pgagent_v30.offer q WHERE (q.run_id,q.point_no)=(rid,pno))
                <>num_nonnulls(projection.offer_bytes,projection.alternate_bytes)
           OR EXISTS(SELECT FROM pgagent_v30.offer q WHERE (q.run_id,q.point_no)=(rid,pno)
                AND (q.offer_id,q.offer_frame) IS DISTINCT FROM (projection.local_id,projection.offer_bytes)
                AND (q.offer_id,q.offer_frame) IS DISTINCT FROM (1::bigint,projection.alternate_bytes)) THEN
            RETURN QUERY SELECT 'rejected'::text,'FROZEN_STATE_INCONSISTENT'::text,NULL::bytea; RETURN;
        END IF;
        FOR e IN SELECT q.* FROM pgagent_v30.evaluation q WHERE (q.run_id,q.point_no)=(rid,pno) ORDER BY q.try_no LOOP
            used:=used+1;
            IF e.try_no<>used OR e.charge_frame IS DISTINCT FROM pgagent_v30.k13_charge(projection.accounting,used,bound,projection.offer_sha) THEN
                RETURN QUERY SELECT 'rejected'::text,'CLAIM_LEDGER_INCONSISTENT'::text,NULL::bytea; RETURN;
            END IF;
        END LOOP;
        IF used=0 OR d.current_try IS DISTINCT FROM used THEN RETURN QUERY SELECT 'rejected'::text,'CLAIM_LEDGER_INCONSISTENT'::text,NULL::bytea; RETURN; END IF;
        IF prior THEN
            IF octet_length(old.result_frame)<>38+octet_length(projection.frame) THEN
                RETURN QUERY SELECT 'rejected'::text,'CLAIM_RECEIPT_INCONSISTENT'::text,NULL::bytea; RETURN;
            END IF;
            IF substring(old.result_frame FROM 1 FOR 5)<>'\x4b31335201'::bytea OR get_byte(old.result_frame,5) NOT BETWEEN 1 AND used
                OR substring(old.result_frame FROM 7)<>bound||projection.frame THEN
                RETURN QUERY SELECT 'rejected'::text,'CLAIM_RECEIPT_INCONSISTENT'::text,NULL::bytea; RETURN;
            END IF;
            RETURN QUERY SELECT 'replay'::text,NULL::text,old.result_frame; RETURN;
        END IF;
    END IF;
    IF used>=2 THEN RETURN QUERY SELECT 'rejected'::text,'TRY_LIMIT'::text,NULL::bytea; RETURN; END IF;
    IF clock_timestamp()>=r.deadline THEN RETURN QUERY SELECT 'rejected'::text,'DEADLINE'::text,NULL::bytea; RETURN; END IF;
    IF used=0 THEN
        INSERT INTO pgagent_v30.answer_freeze VALUES(rid,pno,left_ms);
        IF projection.offer_bytes IS NOT NULL THEN
            INSERT INTO pgagent_v30.offer VALUES(rid,pno,projection.local_id,projection.offer_bytes);
        END IF;
        IF projection.alternate_bytes IS NOT NULL THEN
            INSERT INTO pgagent_v30.offer VALUES(rid,pno,1,projection.alternate_bytes);
        END IF;
    END IF;
    used:=used+1;
    INSERT INTO pgagent_v30.evaluation VALUES(rid,pno,used,pgagent_v30.k13_charge(projection.accounting,used,bound,projection.offer_sha));
    UPDATE pgagent_v30.decision q SET snapshot_frame=projection.frame,binding=bound,current_try=used WHERE (q.run_id,q.point_no)=(rid,pno);
    reply:='\x4b31335201'::bytea||set_byte('\x00'::bytea,0,used)||bound||projection.frame;
    INSERT INTO pgagent_v30.command_request VALUES(principal,sid,rk,'claim_decision',req,sha256(req),reply);
    RETURN QUERY SELECT 'accepted'::text,NULL::text,reply;
END
$fn$;

ALTER FUNCTION pgagent_v30.accept_v1(uuid,bigint,integer,bigint,bytea,bytea,bigint,bytea,text) RENAME TO k17_accept_legacy;
REVOKE ALL ON FUNCTION pgagent_v30.k17_accept_legacy(uuid,bigint,integer,bigint,bytea,bytea,bigint,bytea,text)
    FROM PUBLIC,pgagent_v30_command,pgagent_v30_evaluation,pgagent_v30_execution,pgagent_v30_recovery,pgagent_v30_readonly;

CREATE FUNCTION pgagent_v30.accept_v1(run_id uuid,point_no bigint,try_no integer,revision bigint,
    binding bytea,loaded_policy_digest bytea,offer_id bigint,next_state bytea,request_key text)
RETURNS TABLE(status text,code text,result_frame bytea)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    rid ALIAS FOR $1; pno ALIAS FOR $2; attempt ALIAS FOR $3; rev ALIAS FOR $4; bound ALIAS FOR $5;
    loaded ALIAS FOR $6; selected ALIAS FOR $7; st ALIAS FOR $8; rk ALIAS FOR $9;
    sid uuid;
    s pgagent_v30.sessions%ROWTYPE;
    r pgagent_v30.runs%ROWTYPE;
    d pgagent_v30.decision%ROWTYPE;
    old pgagent_v30.command_request%ROWTYPE;
    accepted pgagent_v30.accept_once%ROWTYPE;
    ev pgagent_v30.evaluation%ROWTYPE;
    projection record;
    prior boolean;
    req bytea;
    reply bytea;
    body bytea;
    effect_request bytea;
    chosen_offer bytea;
    transferred integer;
    eid uuid;
    producer uuid;
    public_answer bytea;
    seq bigint;
    stamp timestamptz;
    checked_at timestamptz;
    left_ms bigint;
    used integer:=0;
    publishing boolean;
BEGIN
    IF pno IS NULL OR pno NOT IN (3,4,5) THEN
        IF pno>=3 THEN RETURN QUERY SELECT 'rejected'::text,'UNSUPPORTED_FACT'::text,NULL::bytea; RETURN; END IF;
        RETURN QUERY SELECT x.status,x.code,x.result_frame FROM pgagent_v30.k17_accept_legacy(rid,pno,attempt,rev,bound,loaded,selected,st,rk) x;
        RETURN;
    END IF;
    IF attempt IS NULL OR attempt NOT BETWEEN 1 AND 2 OR rev IS NULL OR rev NOT BETWEEN 1 AND 9223372036854775806
       OR bound IS NULL OR octet_length(bound)<>32 OR loaded IS NULL OR octet_length(loaded)<>32
       OR selected IS NULL OR selected NOT BETWEEN 0 AND 4294967295 OR st IS NULL OR rk IS NULL OR rk COLLATE "C" !~ '^[a-zA-Z0-9._-]{1,64}$' THEN
        RETURN QUERY SELECT 'rejected'::text,'INVALID_REQUEST'::text,NULL::bytea; RETURN;
    END IF;
    IF octet_length(st)>65536 THEN RETURN QUERY SELECT 'rejected'::text,'BAD_STATE'::text,NULL::bytea; RETURN; END IF;
    SELECT q.session_id INTO sid FROM pgagent_v30.runs q WHERE q.run_id=rid;
    SELECT q.* INTO s FROM pgagent_v30.sessions q WHERE q.session_id=sid AND q.active FOR UPDATE OF q;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'UNAVAILABLE'::text,NULL::bytea; RETURN; END IF;
    PERFORM b.session_id FROM pgagent_v30.session_binding b JOIN pg_roles l ON l.oid=b.login_oid AND l.rolname=b.login_name
      WHERE (b.session_id,b.principal_id)=(sid,s.principal_id) AND b.active AND l.rolcanlogin AND l.rolname=session_user
        AND pg_has_role(l.oid,'pgagent_v30_evaluation'::regrole,'USAGE') FOR SHARE OF b;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'UNAVAILABLE'::text,NULL::bytea; RETURN; END IF;
    SELECT q.* INTO r FROM pgagent_v30.runs q WHERE (q.run_id,q.session_id)=(rid,sid) FOR UPDATE OF q;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'UNAVAILABLE'::text,NULL::bytea; RETURN; END IF;
    SELECT q.* INTO d FROM pgagent_v30.decision q WHERE (q.run_id,q.point_no)=(rid,pno) FOR UPDATE OF q;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'POINT_NOT_FOUND'::text,NULL::bytea; RETURN; END IF;
    IF NOT EXISTS (SELECT FROM pgagent_v30.run_fact f WHERE (f.run_id,f.fact_seq,f.kind)=
            (rid,d.trigger_fact_seq,CASE WHEN pno=3 THEN 'tools-done' ELSE 'answer-candidate' END)) THEN
        RETURN QUERY SELECT 'rejected'::text,'UNSUPPORTED_FACT'::text,NULL::bytea; RETURN;
    END IF;
    req:='\x4b31345001'::bytea||uuid_send(rid)||int8send(pno)||int4send(attempt)||int8send(rev)||bound||loaded
        ||substring(int8send(selected) FROM 5)||int4send(octet_length(st))||st;
    SELECT q.* INTO old FROM pgagent_v30.command_request q WHERE (q.principal_id,q.session_id,q.request_key)=(s.principal_id,sid,rk);
    prior:=FOUND;
    IF prior AND (old.operation<>'accept' OR old.request_frame<>req) THEN
        RETURN QUERY SELECT 'conflict'::text,'KEY_CONFLICT'::text,NULL::bytea; RETURN;
    END IF;
    SELECT q.* INTO accepted FROM pgagent_v30.accept_once q WHERE (q.run_id,q.point_no)=(rid,pno);
    IF FOUND THEN
        publishing:=pno IN (4,5) AND d.accepted_offer=1;
        IF d.status<>'consumed' OR d.accepted_try IS NULL OR d.accepted_offer IS NULL
           OR substring(accepted.proposal_frame FROM 1 FOR 73) IS DISTINCT FROM
                ('\x4b31345001'::bytea||uuid_send(rid)||int8send(pno)||int4send(d.accepted_try)||int8send(d.revision)||d.binding)
           OR substring(accepted.proposal_frame FROM 106 FOR 4)<>substring(int8send(d.accepted_offer) FROM 5)
           OR (prior AND (old.request_digest<>sha256(req) OR old.result_frame<>accepted.result_frame))
           OR (publishing AND pgagent_v30.k17_published_descriptor(rid,pno) IS NULL)
           OR (NOT publishing AND (pno=5 OR octet_length(accepted.result_frame)<>58
               OR substring(accepted.result_frame FROM 1 FOR 42)<>('\x4b3134520101'::bytea||d.binding||int4send(1))
               OR NOT EXISTS(SELECT FROM pgagent_v30.effect e WHERE (e.run_id,e.point_no,e.ordinal)=(rid,pno,1)
                               AND uuid_send(e.effect_id)=substring(accepted.result_frame FROM 43 FOR 16)
                                AND (pno<>4 OR EXISTS(SELECT FROM pgagent_v30.candidate_review v
                                   WHERE (v.run_id,v.review_effect,v.review_request_digest)=(rid,e.effect_id,sha256(e.request_frame)))))))
           OR (NOT publishing AND NOT EXISTS(SELECT FROM pgagent_v30.run_fact f WHERE (f.run_id,f.fact_seq,f.kind)=(rid,accepted.fact_seq,'accepted')
                 AND f.private_frame='\x4b31344101'::bytea||int4send(octet_length(accepted.proposal_frame))||accepted.proposal_frame||accepted.result_frame)) THEN
            RETURN QUERY SELECT 'rejected'::text,'ACCEPT_RECEIPT_INCONSISTENT'::text,NULL::bytea; RETURN;
        END IF;
        IF accepted.proposal_frame<>req THEN RETURN QUERY SELECT 'conflict'::text,'PROPOSAL_CONFLICT'::text,NULL::bytea; RETURN; END IF;
        IF NOT prior THEN
            INSERT INTO pgagent_v30.command_request VALUES(s.principal_id,sid,rk,'accept',req,sha256(req),accepted.result_frame);
        END IF;
        RETURN QUERY SELECT 'replay'::text,NULL::text,accepted.result_frame; RETURN;
    END IF;
    IF prior OR d.accepted_offer IS NOT NULL THEN RETURN QUERY SELECT 'rejected'::text,'ACCEPT_RECEIPT_INCONSISTENT'::text,NULL::bytea; RETURN; END IF;
    IF clock_timestamp()>=r.deadline OR d.status='expired' THEN RETURN QUERY SELECT 'rejected'::text,'DEADLINE'::text,NULL::bytea; RETURN; END IF;
    IF d.status<>'open' OR r.stage<>'deciding' THEN RETURN QUERY SELECT 'rejected'::text,'POINT_NOT_OPEN'::text,NULL::bytea; RETURN; END IF;
    IF (r.revision,d.revision)<>(rev,rev) THEN RETURN QUERY SELECT 'rejected'::text,'STALE_REVISION'::text,NULL::bytea; RETURN; END IF;
    IF d.current_try IS DISTINCT FROM attempt THEN RETURN QUERY SELECT 'rejected'::text,'STALE_TRY'::text,NULL::bytea; RETURN; END IF;
    IF d.binding IS DISTINCT FROM bound OR sha256(convert_to('pgagent:v30:point.binding:v1','UTF8')||'\x00'::bytea||d.snapshot_frame) IS DISTINCT FROM bound THEN
        RETURN QUERY SELECT 'rejected'::text,'BAD_BINDING'::text,NULL::bytea; RETURN;
    END IF;
    SELECT q.left_ms INTO left_ms FROM pgagent_v30.answer_freeze q WHERE (q.run_id,q.point_no)=(rid,pno);
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'FROZEN_STATE_INCONSISTENT'::text,NULL::bytea; RETURN; END IF;
    PERFORM q.unit FROM pgagent_v30.run_budget q WHERE q.run_id=rid ORDER BY q.unit COLLATE "C" FOR UPDATE OF q;
    SELECT q.* INTO projection FROM pgagent_v30.k17_later_projection(rid,pno,left_ms) q;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'ANSWER_INPUT_BLOCKED'::text,NULL::bytea; RETURN; END IF;
    IF loaded IS DISTINCT FROM projection.policy_sha THEN RETURN QUERY SELECT 'rejected'::text,'BAD_LOADED_POLICY'::text,NULL::bytea; RETURN; END IF;
    IF pno=4 AND selected=1 AND projection.dedicated_review THEN
        RETURN QUERY SELECT 'rejected'::text,'REVIEW_REQUIRED'::text,NULL::bytea; RETURN;
    END IF;
    chosen_offer:=CASE WHEN selected=projection.local_id THEN projection.offer_bytes
                       WHEN pno IN (4,5) AND selected=1 THEN projection.alternate_bytes END;
    IF chosen_offer IS NULL THEN RETURN QUERY SELECT 'rejected'::text,'BAD_OFFER'::text,NULL::bytea; RETURN; END IF;
    IF d.snapshot_frame IS DISTINCT FROM projection.frame
       OR (SELECT count(*) FROM pgagent_v30.offer q WHERE (q.run_id,q.point_no)=(rid,pno))
                <>num_nonnulls(projection.offer_bytes,projection.alternate_bytes)
           OR EXISTS(SELECT FROM pgagent_v30.offer q WHERE (q.run_id,q.point_no)=(rid,pno)
                AND (q.offer_id,q.offer_frame) IS DISTINCT FROM (projection.local_id,projection.offer_bytes)
                AND (q.offer_id,q.offer_frame) IS DISTINCT FROM (1::bigint,projection.alternate_bytes)) THEN
        RETURN QUERY SELECT 'rejected'::text,'BAD_SEAL'::text,NULL::bytea; RETURN;
    END IF;
    FOR ev IN SELECT q.* FROM pgagent_v30.evaluation q WHERE (q.run_id,q.point_no)=(rid,pno) ORDER BY q.try_no LOOP
        used:=used+1;
        IF ev.try_no<>used OR ev.charge_frame IS DISTINCT FROM pgagent_v30.k13_charge(projection.accounting,used,bound,projection.offer_sha) THEN
            RETURN QUERY SELECT 'rejected'::text,'BAD_SEAL'::text,NULL::bytea; RETURN;
        END IF;
    END LOOP;
    IF used<>attempt OR r.fact_hi>=9223372036854775807 THEN RETURN QUERY SELECT 'rejected'::text,'BAD_SEAL'::text,NULL::bytea; RETURN; END IF;
    publishing:=pno IN (4,5) AND selected=1;
    IF pgagent_native.check_offer(d.snapshot_frame,bound,selected,CASE WHEN publishing THEN 2 ELSE 0 END) IS DISTINCT FROM 1 THEN
        RAISE EXCEPTION USING ERRCODE='22023', MESSAGE='K17_NATIVE_NO_MATCH';
    END IF;
    stamp:=clock_timestamp();
    IF stamp>=r.deadline THEN RETURN QUERY SELECT 'rejected'::text,'DEADLINE'::text,NULL::bytea; RETURN; END IF;
    IF publishing THEN
        -- K1 has a closed local graph: no children/waits or external cleanup
        -- producer. Every exact member must be settled, with no unaccounted
        -- authorization or hold beyond the reserved closing step.
        IF EXISTS(SELECT FROM pgagent_v30.stream_head h WHERE h.run_id=rid)
           OR EXISTS(SELECT FROM pgagent_v30.decision q WHERE q.run_id=rid AND (q.point_no>pno OR (q.point_no<>pno AND q.status<>'consumed')))
           OR (SELECT count(*) FROM pgagent_v30.effect e WHERE e.run_id=rid)<>pno
           OR EXISTS(SELECT FROM pgagent_v30.effect e WHERE e.run_id=rid AND
               (e.state<>'settled' OR e.point_no>=pno OR NOT EXISTS(SELECT FROM pgagent_v30.receipt z WHERE z.effect_id=e.effect_id)
                OR EXISTS(SELECT FROM pgagent_v30.send_outcome o WHERE o.effect_id=e.effect_id AND o.outcome_kind='unknown')
                OR EXISTS(SELECT FROM pgagent_v30.attempt t WHERE t.effect_id=e.effect_id AND NOT EXISTS(
                    SELECT FROM pgagent_v30.receipt z WHERE (z.effect_id,z.attempt_no)=(t.effect_id,t.attempt_no)))))
           OR EXISTS(SELECT FROM pgagent_v30.budget_hold h WHERE h.run_id=rid AND h.held>0 AND h.purpose<>'closing')
           OR NOT pgagent_v30.k14_balanced(rid) THEN
            RETURN QUERY SELECT 'rejected'::text,'PUBLISH_NOT_CLOSED'::text,NULL::bytea; RETURN;
        END IF;
        SELECT v.checked_at INTO checked_at FROM pgagent_v30.publish_artifact_check v
            JOIN pgagent_v30.execution_owner x ON (x.session_id,x.owner_id,x.owner_epoch)=(sid,v.owner_id,v.owner_epoch)
            JOIN pgagent_v30.session_binding b USING (session_id,login_oid,login_name)
            JOIN pg_roles l ON l.oid=b.login_oid AND l.rolname=b.login_name
            WHERE (v.run_id,v.point_no,v.try_no,v.source_effect,v.binding,v.offer_digest,v.descriptor_digest)
                =(rid,pno,attempt,projection.source_effect,bound,sha256(chosen_offer),sha256(projection.context_bytes))
              AND b.active AND b.principal_id=s.principal_id AND l.rolcanlogin
              AND pg_has_role(l.oid,'pgagent_v30_execution'::regrole,'USAGE') FOR SHARE OF v;
        stamp:=clock_timestamp();
        IF stamp>=r.deadline THEN RETURN QUERY SELECT 'rejected'::text,'DEADLINE'::text,NULL::bytea; RETURN; END IF;
        IF checked_at IS NULL OR checked_at>stamp OR checked_at<=stamp-interval '30 seconds' THEN
            RETURN QUERY SELECT 'rejected'::text,'PUBLISH_ARTIFACT_UNVERIFIED'::text,NULL::bytea; RETURN;
        END IF;
        UPDATE pgagent_v30.budget_hold h SET held=0,used=1 WHERE (h.run_id,h.purpose,h.unit,h.reserved,h.held,h.used,h.released)
            =(rid,'closing','steps',1,1,0,0);
        IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K17_PUBLISH_CLOSING_HOLD'; END IF;
        UPDATE pgagent_v30.run_budget q SET held=q.held-1,used=q.used+1 WHERE (q.run_id,q.unit,q.held)=(rid,'steps',1);
        IF NOT FOUND OR NOT pgagent_v30.k14_balanced(rid) OR EXISTS(SELECT FROM pgagent_v30.run_budget q WHERE q.run_id=rid AND q.held<>0) THEN
            RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K17_PUBLISH_BUDGET';
        END IF;
        public_answer:=pgagent_v30.k17_public_answer(projection.context_bytes);
        reply:=pgagent_v30.k17_publish_reply(bound,public_answer);
        producer:=pgagent_v30.k17_publish_producer(rid,pno);
        UPDATE pgagent_v30.decision q SET status='consumed',accepted_try=attempt,accepted_offer=selected
            WHERE (q.run_id,q.point_no,q.status)=(rid,pno,'open');
        IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K17_PUBLISH_CAS'; END IF;
        UPDATE pgagent_v30.runs q SET state_frame=st,revision=q.revision+1,fact_hi=q.fact_hi+1,stage='succeeded'
            WHERE q.run_id=rid RETURNING q.fact_hi INTO STRICT seq;
        INSERT INTO pgagent_v30.run_fact VALUES(rid,seq,producer,'published',
            '\x4b31344101'::bytea||int4send(octet_length(req))||req||reply);
        INSERT INTO pgagent_v30.stream_head VALUES(rid,1,2,true);
        INSERT INTO pgagent_v30.entry VALUES
            (rid,1,1,producer,1,public_answer),
            (rid,1,2,producer,2,pgagent_v30.k17_public_seal(rid,public_answer));
        INSERT INTO pgagent_v30.accept_once VALUES(rid,pno,seq,req,reply);
        INSERT INTO pgagent_v30.command_request VALUES(s.principal_id,sid,rk,'accept',req,sha256(req),reply);
        RETURN QUERY SELECT 'accepted'::text,NULL::text,reply; RETURN;
    END IF;
    body:=CASE WHEN pno=3 THEN '\x4b31375101'::bytea||chosen_offer||projection.context_bytes
               ELSE '\x4b31375701'::bytea||chosen_offer||int4send(octet_length(projection.context_bytes))||projection.context_bytes END;
    effect_request:='\x4b31345101'::bytea||bound||sha256(chosen_offer)||'\x00'::bytea||int4send(1)||int4send(octet_length(body))||body;
    eid:=gen_random_uuid();
    INSERT INTO pgagent_v30.effect VALUES (eid,rid,pno,1,'ready',effect_request,
        '\x4b31344801'::bytea||int8send(1::bigint)||int8send(1024::bigint)||int8send(0::bigint),stamp);
    IF pno=4 THEN
        INSERT INTO pgagent_v30.candidate_review VALUES(rid,projection.source_effect,eid,sha256(effect_request));
    END IF;
    IF pno=4 AND projection.dedicated_review THEN
        UPDATE pgagent_v30.budget_hold q SET purpose='member',point_no=pno,ordinal=1
            WHERE q.run_id=rid AND q.purpose='review' AND q.held=q.reserved AND q.used=0 AND q.released=0
              AND ((q.unit,q.reserved)=('steps',1) OR (q.unit,q.reserved)=('tokens',1024));
        GET DIAGNOSTICS transferred=ROW_COUNT;
        IF transferred<>2 THEN RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K17_REVIEW_HOLD_TRANSFER'; END IF;
    ELSE
        UPDATE pgagent_v30.run_budget q SET reserved=q.reserved+CASE q.unit WHEN 'steps' THEN 1 ELSE 1024 END,
            held=q.held+CASE q.unit WHEN 'steps' THEN 1 ELSE 1024 END WHERE q.run_id=rid AND q.unit IN ('steps','tokens');
        INSERT INTO pgagent_v30.budget_hold (run_id,purpose,point_no,ordinal,unit,reserved,held)
            VALUES (rid,'member',pno,1,'steps',1,1),(rid,'member',pno,1,'tokens',1024,1024);
    END IF;
    IF NOT pgagent_v30.k14_balanced(rid) THEN RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K17_BUDGET_INCONSISTENT'; END IF;
    reply:='\x4b3134520101'::bytea||bound||int4send(1)||uuid_send(eid);
    UPDATE pgagent_v30.decision q SET status='consumed',accepted_try=attempt,accepted_offer=selected
       WHERE (q.run_id,q.point_no,q.status)=(rid,pno,'open');
    IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K17_ANSWER_ACCEPT_CAS'; END IF;
    UPDATE pgagent_v30.runs q SET state_frame=st,revision=q.revision+1,fact_hi=q.fact_hi+1,stage='executing'
        WHERE q.run_id=rid RETURNING q.fact_hi INTO STRICT seq;
    INSERT INTO pgagent_v30.run_fact VALUES(rid,seq,
        encode(substring(sha256('\x4b31344601'::bytea||uuid_send(rid)||int8send(pno)) FROM 1 FOR 16),'hex')::uuid,
        'accepted','\x4b31344101'::bytea||int4send(octet_length(req))||req||reply);
    INSERT INTO pgagent_v30.accept_once VALUES(rid,pno,seq,req,reply);
    INSERT INTO pgagent_v30.command_request VALUES(s.principal_id,sid,rk,'accept',req,sha256(req),reply);
    RETURN QUERY SELECT 'accepted'::text,NULL::text,reply;
END
$fn$;
-- Rebuild original authorized candidate-model material without relying on a
-- still-open point. The live dispatcher additionally checks sender support,
-- stage, deadline, hold balance and lack of a prior outcome.
CREATE FUNCTION pgagent_v30.k17_answer_material(rid uuid,eid uuid)
RETURNS bytea LANGUAGE plpgsql STABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    e pgagent_v30.effect%ROWTYPE;
    r pgagent_v30.runs%ROWTYPE;
    d pgagent_v30.decision%ROWTYPE;
    a pgagent_v30.accept_once%ROWTYPE;
    deploy pgagent_v30.start_profile%ROWTYPE;
    pin pgagent_v30.run_pin%ROWTYPE;
    f pgagent_v30.run_fact%ROWTYPE;
    ev pgagent_v30.evaluation%ROWTYPE;
    original bytea;
    location bytea;
    graph bytea;
    graph_wire bytea;
    slot bytea;
    leaf bytea;
    model bytea;
    policy bytea;
    context_wire bytea;
    offer_wire bytea;
    body bytea;
    q bytea;
    offer_sha bytea;
    accounting bytea;
    n integer:=0;
    slots constant text[]:=ARRAY['policy','model','tool-a','tool-b','wit','golden','input','bundle'];
    zero_id constant bytea:=decode(repeat('00',16),'hex');
    bind_domain constant bytea:=convert_to('pgagent:v30:point.binding:v1','UTF8')||'\x00'::bytea;
    runner_profile constant bytea:='\x1140d2ec3a2ed2d77b97552b3c09e75ac1bfea29261d9a6c1fa75b563942e03b';
BEGIN
    SELECT x.* INTO e FROM pgagent_v30.effect x WHERE (x.run_id,x.effect_id,x.point_no,x.ordinal)=(rid,eid,3,1);
    IF NOT FOUND OR octet_length(e.request_frame)<>375 THEN RETURN NULL; END IF;
    SELECT x.* INTO r FROM pgagent_v30.runs x WHERE x.run_id=rid AND (x.required_consumer,x.required_requirement)=('agent','bundle');
    IF NOT FOUND THEN RETURN NULL; END IF;
    SELECT x.* INTO d FROM pgagent_v30.decision x WHERE (x.run_id,x.point_no,x.status)=(rid,3,'consumed');
    IF NOT FOUND OR d.accepted_offer IS NULL OR d.accepted_try IS NULL OR d.current_try IS DISTINCT FROM d.accepted_try
       OR d.binding IS NULL OR d.binding IS DISTINCT FROM sha256(bind_domain||d.snapshot_frame)
       OR d.accepted_offer<>get_byte(sha256(uuid_send(rid)||int8send(3::bigint)),0) THEN RETURN NULL; END IF;
    SELECT x.* INTO a FROM pgagent_v30.accept_once x WHERE (x.run_id,x.point_no)=(rid,3);
    IF NOT FOUND OR octet_length(a.proposal_frame) NOT BETWEEN 113 AND 65649 THEN RETURN NULL; END IF;
    IF substring(a.proposal_frame FROM 1 FOR 73)<>('\x4b31345001'::bytea||uuid_send(rid)||int8send(3::bigint)
         ||int4send(d.accepted_try)||int8send(d.revision)||d.binding)
       OR substring(a.proposal_frame FROM 106 FOR 4)<>substring(int8send(d.accepted_offer) FROM 5)
       OR pgagent_v30.k16_u32(a.proposal_frame,109)<>octet_length(a.proposal_frame)-113
       OR a.result_frame<>('\x4b3134520101'::bytea||d.binding||int4send(1)||uuid_send(eid))
       OR NOT EXISTS(SELECT FROM pgagent_v30.run_fact x WHERE (x.run_id,x.fact_seq,x.kind)=(rid,a.fact_seq,'accepted')
              AND x.producer_id=encode(substring(sha256('\x4b31344601'::bytea||uuid_send(rid)||int8send(3::bigint)) FROM 1 FOR 16),'hex')::uuid
              AND x.private_frame='\x4b31344101'::bytea||int4send(octet_length(a.proposal_frame))||a.proposal_frame||a.result_frame)
       OR (SELECT count(*) FROM pgagent_v30.effect x WHERE (x.run_id,x.point_no)=(rid,3))<>1 THEN RETURN NULL; END IF;
    SELECT x.* INTO f FROM pgagent_v30.run_fact x WHERE (x.run_id,x.fact_seq,x.kind)=(rid,d.trigger_fact_seq,'tools-done');
    IF NOT FOUND OR a.fact_seq<>f.fact_seq+1 THEN RETURN NULL; END IF;
    context_wire:=pgagent_v30.k17_tools_context(rid,3);
    IF context_wire IS NULL THEN RETURN NULL; END IF;
    SELECT x.* INTO deploy FROM pgagent_v30.start_profile x JOIN pgagent_v30.sessions s USING(session_id)
      WHERE x.session_id=r.session_id AND (x.principal_id,x.workspace_id)=(s.principal_id,s.workspace_id);
    SELECT x.private_frame INTO original FROM pgagent_v30.run_fact x WHERE (x.run_id,x.fact_seq,x.kind)=(rid,1,'started');
    SELECT substring(x.pin_frame FROM 56 FOR 16) INTO location FROM pgagent_v30.run_pin x
      WHERE (x.run_id,x.consumer,x.requirement)=(rid,'agent','input') AND octet_length(x.pin_frame)=71;
    IF deploy.profile_id IS NULL OR octet_length(original) IS DISTINCT FROM 54 OR location IS NULL OR location=zero_id THEN RETURN NULL; END IF;
    IF substring(original FROM 1 FOR 21)<>'\x840150'::bytea||deploy.profile_id||'\x5820'::bytea
        OR get_byte(original,53)<>3 OR deploy.ceiling<>3 THEN RETURN NULL; END IF;
    graph_wire:='\x4b31324701'::bytea||deploy.profile_id||'\x03'::bytea;
    FOR i IN 1..8 LOOP
        IF i=8 THEN graph:=sha256(graph_wire); END IF;
        leaf:=CASE WHEN i<=6 THEN substring(deploy.leaves FROM 1+(i-1)*32 FOR 32)
              WHEN i=7 THEN substring(original FROM 22 FOR 32) ELSE graph END;
        slot:=set_byte('\x00'::bytea,0,i);
        IF i<8 THEN graph_wire:=graph_wire||slot||leaf; END IF;
        SELECT x.* INTO pin FROM pgagent_v30.run_pin x WHERE (x.run_id,x.consumer,x.requirement)=(rid,'agent',slots[i]);
        IF NOT FOUND OR pin.artifact_digest<>leaf OR pin.pin_frame<>'\x4b31324201'::bytea||slot||deploy.profile_id||'\x03'::bytea
             ||leaf||(CASE WHEN i<7 THEN zero_id ELSE location END) THEN RETURN NULL; END IF;
    END LOOP;
    IF (SELECT count(*) FROM pgagent_v30.run_pin x WHERE x.run_id=rid)<>8 OR NOT EXISTS(SELECT FROM pgagent_v30.input_snapshot x
          WHERE (x.run_id,x.consumer,x.requirement)=(rid,'agent','input') AND x.input_frame='\x4b31324901'::bytea||substring(original FROM 22 FOR 32))
       OR NOT EXISTS(SELECT FROM pgagent_v30.accept_profile x WHERE (x.run_id,x.bundle_digest,x.tool_cap)=(rid,graph,2)) THEN RETURN NULL; END IF;
    policy:=substring(deploy.leaves FROM 1 FOR 32); model:=substring(deploy.leaves FROM 33 FOR 32);
    IF substring(a.proposal_frame FROM 74 FOR 32)<>policy OR model<>'\xf2505e62fa5d78fc7b206ca2e942b6d0710fe685ddf053efae62aa0b511b9282'::bytea THEN RETURN NULL; END IF;
    SELECT x.offer_frame INTO offer_wire FROM pgagent_v30.offer x WHERE (x.run_id,x.point_no,x.offer_id)=(rid,3,d.accepted_offer);
    IF NOT FOUND OR octet_length(offer_wire)<>95 OR (SELECT count(*) FROM pgagent_v30.offer x WHERE (x.run_id,x.point_no)=(rid,3))<>1 THEN RETURN NULL; END IF;
    -- Validate the immutable deadline encoding without renewing it from the
    -- current clock. A live caller separately checks the current run deadline.
    IF substring(offer_wire FROM 1 FOR 87)<>('\x4b31374f01'::bytea||substring(int8send(d.accepted_offer) FROM 5)
             ||'\x0000'::bytea||int8send(3::bigint)||substring(int8send(f.fact_seq) FROM 5)||model||sha256(context_wire))
       OR get_byte(offer_wire,87)>=128 OR substring(offer_wire FROM 88)='\x0000000000000000'::bytea THEN RETURN NULL; END IF;
    offer_sha:=sha256('\x4b31334c01'::bytea||int4send(1)||offer_wire);
    accounting:=sha256('\x4b31334401'::bytea||runner_profile||model);
    FOR ev IN SELECT x.* FROM pgagent_v30.evaluation x WHERE (x.run_id,x.point_no)=(rid,3) ORDER BY x.try_no LOOP
        n:=n+1;
        IF ev.try_no<>n OR ev.charge_frame IS DISTINCT FROM pgagent_v30.k13_charge(accounting,n,d.binding,offer_sha) THEN RETURN NULL; END IF;
    END LOOP;
    IF n<>d.accepted_try THEN RETURN NULL; END IF;
    body:='\x4b31375101'::bytea||offer_wire||context_wire;
    q:='\x4b31345101'::bytea||d.binding||sha256(offer_wire)||'\x00'::bytea||int4send(1)||int4send(octet_length(body))||body;
    IF e.request_frame<>q OR e.reservation_frame<>('\x4b31344801'::bytea||int8send(1::bigint)||int8send(1024::bigint)||int8send(0::bigint)) THEN RETURN NULL; END IF;
    RETURN sha256(q)||original||location||graph||deploy.leaves||int4send(octet_length(q))||q;
END
$fn$;

-- Live second-model transport handoff for the future versioned sender. Run and
-- effect locks are the caller's responsibility as in 0005; this pure check
-- cannot claim, authorize, or expose bytes to any product role.
CREATE FUNCTION pgagent_v30.k17_answer_send_payload(rid uuid,eid uuid) RETURNS bytea
LANGUAGE plpgsql STABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    r pgagent_v30.runs%ROWTYPE;
    q pgagent_v30.effect%ROWTYPE;
    p pgagent_v30.accept_profile%ROWTYPE;
    material bytea;
    held_steps bigint;
    held_tokens bigint;
BEGIN
    SELECT x.* INTO r FROM pgagent_v30.runs x WHERE x.run_id=rid AND x.stage='executing' AND x.deadline>statement_timestamp();
    IF NOT FOUND THEN RETURN NULL; END IF;
    SELECT x.* INTO q FROM pgagent_v30.effect x WHERE (x.run_id,x.effect_id,x.point_no,x.ordinal)=(rid,eid,3,1)
        AND x.state IN ('ready','claimed','authorized') AND x.available_at<=statement_timestamp();
    IF NOT FOUND THEN RETURN NULL; END IF;
    material:=pgagent_v30.k17_answer_material(rid,eid);
    IF material IS NULL OR substring(q.request_frame FROM 171 FOR 8)<>int8send(floor(extract(epoch FROM r.deadline)*1000)::bigint)
       OR EXISTS(SELECT FROM pgagent_v30.candidate_current c WHERE c.run_id=rid)
       OR EXISTS(SELECT FROM pgagent_v30.send_outcome o WHERE o.effect_id=eid)
       OR NOT pgagent_v30.k14_balanced(rid) THEN RETURN NULL; END IF;
    SELECT x.* INTO p FROM pgagent_v30.accept_profile x WHERE x.run_id=rid;
    IF NOT FOUND OR (SELECT count(*) FROM pgagent_v30.run_budget x WHERE x.run_id=rid AND x.cap=CASE x.unit
        WHEN 'steps' THEN p.step_cap WHEN 'tokens' THEN p.token_cap WHEN 'tool_calls' THEN p.tool_cap END)<>3 THEN RETURN NULL; END IF;
    SELECT x.held INTO held_steps FROM pgagent_v30.budget_hold x WHERE (x.run_id,x.point_no,x.ordinal,x.purpose,x.unit)=(rid,3,1,'member','steps') AND x.reserved=1;
    SELECT x.held INTO held_tokens FROM pgagent_v30.budget_hold x WHERE (x.run_id,x.point_no,x.ordinal,x.purpose,x.unit)=(rid,3,1,'member','tokens') AND x.reserved=1024;
    IF held_steps IS DISTINCT FROM 1::bigint OR held_tokens IS DISTINCT FROM 1024::bigint
       OR EXISTS(SELECT FROM pgagent_v30.budget_hold x WHERE (x.run_id,x.point_no,x.ordinal,x.purpose,x.unit)=(rid,3,1,'member','tool_calls')) THEN RETURN NULL; END IF;
    RETURN material;
END
$fn$;

-- Historical wire validation requires the original authenticated identity,
-- not mutable pin/profile eligibility. First writes recheck K17Q separately.
-- The trusted host must already have committed the exact bytes in its store.
CREATE FUNCTION pgagent_v30.k17_candidate_evidence(eid uuid,num integer,wire bytea) RETURNS bytea
LANGUAGE plpgsql STABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    identity bytea;
    rid uuid;
    descriptor bytea;
    size_bytes bigint;
    n bigint;
BEGIN
    IF num<>1 OR octet_length(wire) NOT BETWEEN 198 AND 202 THEN RETURN NULL; END IF;
    identity:=pgagent_v30.k16_identity(eid,num);
    IF identity IS NULL OR substring(identity FROM 38 FOR 12)<>int8send(3::bigint)||int4send(1)
       OR substring(wire FROM 1 FOR 118)<>'\x4b31374501'::bytea||substring(identity FROM 6)||'\x01'::bytea THEN RETURN NULL; END IF;
    rid:=encode(substring(identity FROM 22 FOR 16),'hex')::uuid;
    n:=pgagent_v30.k16_u32(wire,118);
    IF n<>octet_length(wire)-122 OR n NOT BETWEEN 76 AND 80 THEN RETURN NULL; END IF;
    descriptor:=substring(wire FROM 123);
    size_bytes:=pgagent_v30.k14_time(substring(descriptor FROM 42 FOR (n-75)::int));
    IF size_bytes IS NULL OR size_bytes NOT BETWEEN 1 AND 65536 OR descriptor IS DISTINCT FROM
          pgagent_v30.k17_candidate_descriptor(rid,1,eid,size_bytes::int,substring(descriptor FROM (n-31)::int)) THEN RETURN NULL; END IF;
    RETURN descriptor;
END
$fn$;
REVOKE ALL ON FUNCTION pgagent_v30.k17_answer_material(uuid,uuid),pgagent_v30.k17_answer_send_payload(uuid,uuid),
    pgagent_v30.k17_candidate_evidence(uuid,integer,bytea)
    FROM PUBLIC,pgagent_v30_command,pgagent_v30_evaluation,pgagent_v30_execution,pgagent_v30_recovery,pgagent_v30_readonly;

REVOKE ALL ON FUNCTION pgagent_v30.accept_v1(uuid,bigint,integer,bigint,bytea,bytea,bigint,bytea,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_v30.accept_v1(uuid,bigint,integer,bigint,bytea,bytea,bigint,bytea,text) TO pgagent_v30_evaluation;

REVOKE ALL ON FUNCTION pgagent_v30.k17_answer_projection(uuid,bigint),
    pgagent_v30.k17_claim_answer(uuid,bigint,text,uuid,uuid,timestamptz)
    FROM PUBLIC,pgagent_v30_command,pgagent_v30_evaluation,pgagent_v30_execution,pgagent_v30_recovery,pgagent_v30_readonly;
REVOKE ALL ON TABLE pgagent_v30.answer_freeze
    FROM PUBLIC,pgagent_v30_command,pgagent_v30_evaluation,pgagent_v30_execution,pgagent_v30_recovery,pgagent_v30_readonly;
REVOKE ALL ON FUNCTION pgagent_v30.k17_tools_context(uuid,bigint),pgagent_v30.k17_answer_offer(uuid,bigint,bigint),
    pgagent_v30.k17_candidate_descriptor(uuid,bigint,uuid,integer,bytea),pgagent_v30.k17_batch_seed(uuid,bigint,bytea)
    FROM PUBLIC,pgagent_v30_command,pgagent_v30_evaluation,pgagent_v30_execution,pgagent_v30_recovery,pgagent_v30_readonly;
REVOKE ALL ON FUNCTION pgagent_v30.claim_decision_v1(uuid,bigint,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_v30.claim_decision_v1(uuid,bigint,text) TO pgagent_v30_evaluation;
REVOKE ALL ON TABLE pgagent_v30.candidate_private,pgagent_v30.candidate_current,pgagent_v30.candidate_review
    FROM PUBLIC,pgagent_v30_command,pgagent_v30_evaluation,pgagent_v30_execution,pgagent_v30_recovery,pgagent_v30_readonly;

-- Replace just 0006's evidence check. Keep existing K16 evidence valid.
DO $constraint$
DECLARE
    old_name name;
BEGIN
    SELECT c.conname INTO STRICT old_name FROM pg_constraint c JOIN pg_attribute a
        ON a.attrelid=c.conrelid AND a.attnum=ANY(c.conkey)
        WHERE c.conrelid='pgagent_v30.send_outcome'::regclass AND c.contype='c'
          AND a.attname='evidence_bytes' AND NOT a.attisdropped;
    IF old_name='k17_outcome_envelope' THEN
        RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K17_EXPECTS_0006_EVIDENCE_CHECK';
    END IF;
    EXECUTE format('ALTER TABLE pgagent_v30.send_outcome DROP CONSTRAINT %I',old_name);
EXCEPTION WHEN no_data_found OR too_many_rows THEN
    RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K17_EXPECTS_0006_EVIDENCE_CHECK';
END
$constraint$;
ALTER TABLE pgagent_v30.send_outcome ADD CONSTRAINT k17_outcome_envelope CHECK (
    evidence_digest IS NOT NULL AND evidence_digest=sha256(evidence_bytes)
    AND ((outcome_kind='known' AND octet_length(evidence_bytes)=128)
      OR (outcome_kind='unknown' AND octet_length(evidence_bytes)=118)
      OR (outcome_kind='known' AND octet_length(evidence_bytes)=150
          AND substring(evidence_bytes FROM 1 FOR 5)='\x4b31374a01'::bytea)
      OR (outcome_kind='known' AND octet_length(evidence_bytes) BETWEEN 198 AND 202
          AND substring(evidence_bytes FROM 1 FOR 5)='\x4b31374501'::bytea)));

-- A private fact binds the descriptor and original settlement receipt. It
-- does not attest a review or authorize publication.
CREATE FUNCTION pgagent_v30.k17_candidate_fact(descriptor bytea,receipt_bytes bytea) RETURNS bytea
LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
    SELECT '\x4b31374601'::bytea||sha256(receipt_bytes)||int4send(octet_length(descriptor))||descriptor
$fn$;

CREATE FUNCTION pgagent_v30.k17_candidate_receipt(rid uuid,eid uuid,descriptor bytea,reply bytea) RETURNS boolean
LANGUAGE plpgsql STABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    run_id_arg ALIAS FOR $1;
    effect_id_arg ALIAS FOR $2;
    descriptor_arg ALIAS FOR $3;
    reply_arg ALIAS FOR $4;
BEGIN
    IF octet_length(reply_arg)<>165 THEN RETURN false; END IF;
    IF substring(reply_arg FROM 158)=int8send(0::bigint) THEN
        RETURN EXISTS(SELECT FROM pgagent_v30.run_fact z WHERE z.run_id=run_id_arg AND z.kind='settled'
                          AND z.private_frame=reply_arg AND substring(reply_arg FROM 150 FOR 8)=int8send(z.fact_seq)
                          AND z.producer_id=encode(substring(sha256('\x4b31364601'::bytea||uuid_send(run_id_arg)||uuid_send(effect_id_arg)) FROM 1 FOR 16),'hex')::uuid)
           AND NOT EXISTS(SELECT FROM pgagent_v30.candidate_private c WHERE (c.run_id,c.source_effect)=(run_id_arg,effect_id_arg));
    END IF;
    RETURN substring(reply_arg FROM 158)=int8send(4::bigint) AND EXISTS(
        SELECT FROM pgagent_v30.candidate_private c JOIN pgagent_v30.candidate_current t USING(run_id,source_effect)
        JOIN pgagent_v30.decision d USING(run_id)
        JOIN pgagent_v30.run_fact f ON (f.run_id,f.fact_seq)=(d.run_id,d.trigger_fact_seq)
        JOIN pgagent_v30.run_fact z ON (z.run_id,z.fact_seq)=(d.run_id,d.trigger_fact_seq-1)
        WHERE (c.run_id,c.source_effect,c.object_epoch,c.descriptor)=(run_id_arg,effect_id_arg,1,descriptor_arg)
          AND (d.point_no,d.predecessor_point_no)=(4,3) AND z.kind='settled' AND z.private_frame=reply_arg
          AND z.producer_id=encode(substring(sha256('\x4b31364601'::bytea||uuid_send(run_id_arg)||uuid_send(effect_id_arg)) FROM 1 FOR 16),'hex')::uuid
          AND substring(reply_arg FROM 150 FOR 8)=int8send(z.fact_seq)
          AND f.kind='answer-candidate' AND f.private_frame=pgagent_v30.k17_candidate_fact(descriptor_arg,reply_arg)
          AND f.producer_id=encode(substring(sha256('\x4b31374601'::bytea||uuid_send(run_id_arg)||int8send(3::bigint)) FROM 1 FOR 16),'hex')::uuid);
END
$fn$;
REVOKE ALL ON FUNCTION pgagent_v30.k17_candidate_fact(bytea,bytea),pgagent_v30.k17_candidate_receipt(uuid,uuid,bytea,bytea)
    FROM PUBLIC,pgagent_v30_command,pgagent_v30_evaluation,pgagent_v30_execution,pgagent_v30_recovery,pgagent_v30_readonly;

-- Replace in place: same runtime ABI, original roles, and one writer.
CREATE OR REPLACE FUNCTION pgagent_v30.record_outcome_v1(effect_id uuid,attempt_no integer,owner_epoch bigint,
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
    answer boolean;
BEGIN
    IF eid IS NULL OR num IS DISTINCT FROM 1 OR epoch IS NULL OR epoch<=0 OR guard IS NULL OR guard<=0
       OR wire IS NULL OR (octet_length(wire) NOT IN (118,128,150) AND octet_length(wire) NOT BETWEEN 198 AND 202)
       OR rk IS NULL OR rk COLLATE "C" !~ '^[a-zA-Z0-9._-]{1,64}$' THEN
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
    answer:=e.point_no=3;
    IF e.point_no=4 AND octet_length(wire)=150 THEN
        IF pgagent_v30.k17_review_class(rid,eid,wire) IS NULL THEN
            RETURN QUERY SELECT 'rejected'::text,'BAD_EVIDENCE'::text,NULL::bytea; RETURN;
        END IF;
    ELSIF answer AND octet_length(wire) BETWEEN 198 AND 202 THEN
        IF pgagent_v30.k17_candidate_evidence(eid,num,wire) IS NULL THEN
            RETURN QUERY SELECT 'rejected'::text,'BAD_EVIDENCE'::text,NULL::bytea; RETURN;
        END IF;
    ELSIF substring(wire FROM 1 FOR 5)<>'\x4b31364501'::bytea OR substring(wire FROM 6 FOR 112)<>substring(identity FROM 6)
       OR pgagent_v30.k16_result_matches(e.request_frame,wire) IS DISTINCT FROM true
       OR (e.point_no IN (3,4) AND octet_length(wire)<>118) THEN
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
    IF (answer AND pgagent_v30.k17_answer_material(rid,eid) IS NULL)
       OR (e.point_no=4 AND pgagent_v30.k17_review_material(rid,eid) IS NULL) THEN
        RETURN QUERY SELECT 'rejected'::text,'BAD_EVIDENCE'::text,NULL::bytea; RETURN;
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

CREATE OR REPLACE FUNCTION pgagent_v30.settle_v1(effect_id uuid,attempt_no integer,owner_epoch bigint,fence bigint,request_key text)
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
    descriptor bytea;
    verdict integer;
    denied boolean;
    source_candidate record;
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
              AND EXISTS (SELECT FROM pgagent_v30.run_fact f WHERE f.run_id=y.run_id AND f.kind='settled' AND f.private_frame=z.settlement_frame)
               AND (x.point_no<>3 OR pgagent_v30.k17_candidate_receipt(x.run_id,eid,
                    pgagent_v30.k17_candidate_evidence(eid,num,o.evidence_bytes),z.settlement_frame) IS TRUE)
                AND (x.point_no<>4 OR pgagent_v30.k17_review_receipt(x.run_id,eid,o.evidence_bytes,z.settlement_frame) IS TRUE);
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
    IF e.point_no=3 THEN
        descriptor:=pgagent_v30.k17_candidate_evidence(eid,num,outcome.evidence_bytes);
    ELSIF e.point_no=4 THEN
        verdict:=pgagent_v30.k17_review_class(rid,eid,outcome.evidence_bytes);
    END IF;
    IF substring(outcome.evidence_bytes FROM 6 FOR 112)<>substring(identity FROM 6)
       OR (e.point_no=3 AND descriptor IS NULL)
       OR (e.point_no=4 AND verdict IS NULL)
       OR (e.point_no NOT IN (3,4) AND pgagent_v30.k16_result_matches(e.request_frame,outcome.evidence_bytes) IS DISTINCT FROM true) THEN
        RETURN QUERY SELECT 'rejected'::text,'BAD_EVIDENCE'::text,NULL::bytea; RETURN;
    END IF;
    SELECT q.* INTO result FROM pgagent_v30.receipt q WHERE q.effect_id=eid;
    IF FOUND THEN
        IF result.attempt_no<>num OR e.state<>'settled' OR octet_length(result.settlement_frame)<>165
           OR substring(result.settlement_frame FROM 1 FOR 149)<>('\x4b31365201'::bytea||substring(identity FROM 6)||outcome.evidence_digest)
           OR (old.result_frame IS NOT NULL AND old.result_frame<>result.settlement_frame)
           OR NOT EXISTS (SELECT FROM pgagent_v30.run_fact f WHERE f.run_id=rid AND f.kind='settled' AND f.private_frame=result.settlement_frame)
           OR (e.point_no=3 AND pgagent_v30.k17_candidate_receipt(rid,eid,descriptor,result.settlement_frame) IS DISTINCT FROM true)
           OR (e.point_no=4 AND pgagent_v30.k17_review_receipt(rid,eid,outcome.evidence_bytes,result.settlement_frame) IS DISTINCT FROM true) THEN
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
    IF e.point_no=3 AND pgagent_v30.k17_answer_material(rid,eid) IS NULL THEN
        RETURN QUERY SELECT 'rejected'::text,'BAD_EVIDENCE'::text,NULL::bytea; RETURN;
    END IF;
    IF e.point_no=4 THEN
        IF pgagent_v30.k17_review_material(rid,eid) IS NULL THEN
            RETURN QUERY SELECT 'rejected'::text,'BAD_EVIDENCE'::text,NULL::bytea; RETURN;
        END IF;
        IF verdict=4 AND r.stage<>'executing' THEN
            RETURN QUERY SELECT 'rejected'::text,'REVIEW_DENIAL_NOT_OPEN'::text,NULL::bytea; RETURN;
        END IF;
        SELECT q.* INTO source_candidate FROM pgagent_v30.k17_candidate_anchor(rid) q;
        IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'CANDIDATE_INCONSISTENT'::text,NULL::bytea; RETURN; END IF;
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
    denied:=e.point_no=4 AND verdict=4;
    IF denied THEN
        IF NOT barrier OR r.revision>=9223372036854775807
           OR EXISTS(SELECT FROM pgagent_v30.effect q WHERE q.run_id=rid AND q.effect_id<>eid AND q.state NOT IN ('settled','abandoned_not_sent'))
           OR EXISTS(SELECT FROM pgagent_v30.decision q WHERE q.run_id=rid AND (q.status='open' OR q.point_no>=5))
           OR EXISTS(SELECT FROM pgagent_v30.stream_head q WHERE q.run_id=rid) THEN
            RETURN QUERY SELECT 'rejected'::text,'REVIEW_DENIAL_INCONSISTENT'::text,NULL::bytea; RETURN;
        END IF;
        SELECT h.* INTO hold FROM pgagent_v30.budget_hold h WHERE (h.run_id,h.purpose,h.unit)=(rid,'closing','steps') FOR UPDATE OF h;
        IF NOT FOUND OR (hold.reserved,hold.held)<>(1,1) OR EXISTS(SELECT FROM pgagent_v30.budget_hold h WHERE h.run_id=rid
            AND h.held>0 AND h.purpose<>'closing' AND (h.point_no,h.ordinal) IS DISTINCT FROM (4::bigint,1)) THEN
            RETURN QUERY SELECT 'rejected'::text,'REVIEW_DENIAL_RESERVATION'::text,NULL::bytea; RETURN;
        END IF;
    END IF;
    advances:=barrier AND NOT denied AND r.stage='executing' AND clock_timestamp()<r.deadline;
    needs_stop:=barrier AND NOT denied AND r.stage='executing' AND NOT advances;
    IF advances AND (e.point_no>=9223372036854775807 OR r.revision>=9223372036854775807 OR EXISTS
           (SELECT FROM pgagent_v30.decision q WHERE q.run_id=rid AND (q.point_no=e.point_no+1 OR q.predecessor_point_no=e.point_no OR q.status='open'))) THEN
        RETURN QUERY SELECT 'rejected'::text,'SUCCESSOR_INCONSISTENT'::text,NULL::bytea; RETURN;
    END IF;
    IF e.point_no=3 AND (EXISTS(SELECT FROM pgagent_v30.candidate_private c WHERE c.run_id=rid)
                        OR EXISTS(SELECT FROM pgagent_v30.candidate_current c WHERE c.run_id=rid)) THEN
        RETURN QUERY SELECT 'rejected'::text,'CANDIDATE_INCONSISTENT'::text,NULL::bytea; RETURN;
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
    IF denied THEN
        UPDATE pgagent_v30.budget_hold h SET held=0,released=h.released+1 WHERE (h.run_id,h.purpose,h.unit)=(rid,'closing','steps');
        UPDATE pgagent_v30.run_budget q SET held=q.held-1,released=q.released+1 WHERE (q.run_id,q.unit)=(rid,'steps');
        IF EXISTS(SELECT FROM pgagent_v30.budget_hold h WHERE h.run_id=rid AND h.held<>0) THEN
            RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K17_REVIEW_DENIAL_HOLDS';
        END IF;
    END IF;
    IF NOT pgagent_v30.k14_balanced(rid) THEN RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K16_BALANCE'; END IF;
    INSERT INTO pgagent_v30.receipt VALUES(eid,num,'known',reply);
    UPDATE pgagent_v30.effect q SET state='settled' WHERE q.effect_id=eid AND q.state='known_outcome';
    IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K16_SETTLE_CAS'; END IF;
    INSERT INTO pgagent_v30.run_fact VALUES(rid,seq,encode(substring(sha256('\x4b31364601'::bytea||uuid_send(rid)||uuid_send(eid)) FROM 1 FOR 16),'hex')::uuid,'settled',reply);
    IF advances THEN
        IF e.point_no=3 THEN
            INSERT INTO pgagent_v30.candidate_private(run_id,source_effect,object_epoch,byte_length,object_digest)
                VALUES(rid,eid,1,pgagent_v30.k14_time(substring(descriptor FROM 42 FOR octet_length(descriptor)-75))::int,
                       substring(descriptor FROM octet_length(descriptor)-31));
            INSERT INTO pgagent_v30.candidate_current VALUES(rid,eid);
            INSERT INTO pgagent_v30.run_fact VALUES(rid,seq+1,
                encode(substring(sha256('\x4b31374601'::bytea||uuid_send(rid)||int8send(e.point_no)) FROM 1 FOR 16),'hex')::uuid,
                'answer-candidate',pgagent_v30.k17_candidate_fact(descriptor,reply));
        ELSIF e.point_no=4 THEN
            INSERT INTO pgagent_v30.run_fact VALUES(rid,seq+1,
                encode(substring(sha256('\x4b31374101'::bytea||uuid_send(rid)||uuid_send(eid)) FROM 1 FOR 16),'hex')::uuid,
                'answer-candidate',pgagent_v30.k17_reviewed_fact(source_candidate.descriptor,reply,outcome.evidence_bytes));
        ELSE
            SELECT string_agg(int4send(m.ordinal)||uuid_send(m.effect_id)||sha256(z.settlement_frame)
                   ||int4send(octet_length(so.evidence_bytes))||so.evidence_bytes,''::bytea ORDER BY m.ordinal) INTO ordered
            FROM pgagent_v30.effect m JOIN pgagent_v30.receipt z USING(effect_id)
            JOIN pgagent_v30.send_outcome so USING(effect_id,attempt_no,outcome_kind)
            WHERE (m.run_id,m.point_no)=(rid,e.point_no);
            next_kind:=CASE WHEN family=1 THEN 'tools-done' ELSE 'model-batch' END;
            INSERT INTO pgagent_v30.run_fact VALUES(rid,seq+1,
                encode(substring(sha256('\x4b31364201'::bytea||uuid_send(rid)||int8send(e.point_no)) FROM 1 FOR 16),'hex')::uuid,next_kind,
                '\x4b31364701'::bytea||int8send(e.point_no)||int4send(n)||ordered);
        END IF;
        INSERT INTO pgagent_v30.decision(run_id,point_no,predecessor_point_no,trigger_fact_seq,revision,status)
            VALUES(rid,next_point,e.point_no,seq+1,r.revision+1,'open');
    ELSIF denied THEN
        INSERT INTO pgagent_v30.run_fact VALUES(rid,seq+1,
            encode(substring(sha256('\x4b31374e01'::bytea||uuid_send(rid)||uuid_send(eid)) FROM 1 FOR 16),'hex')::uuid,
            'review-denied','\x4b31374e01'::bytea||sha256(reply)||outcome.evidence_digest);
        INSERT INTO pgagent_v30.stream_head VALUES(rid,1,0,true);
    END IF;
    UPDATE pgagent_v30.runs q SET fact_hi=seq+CASE WHEN advances OR denied THEN 1 ELSE 0 END,
        stage=CASE WHEN advances THEN 'deciding' WHEN denied THEN 'failed' WHEN needs_stop THEN 'stopping' ELSE q.stage END,
        revision=q.revision+CASE WHEN advances OR denied THEN 1 ELSE 0 END WHERE q.run_id=rid;
    INSERT INTO pgagent_v30.command_request VALUES(s.principal_id,sid,rk,'settle',req,sha256(req),reply);
    RETURN QUERY SELECT 'accepted'::text,NULL::text,reply;
END
$fn$;

-- The existing Claim/Authorize/LIVE_WITNESS call the same private name. Keep
-- the original byte-producing function for points 1 and 2. Generation is a
-- compatibility discriminator, not authority: the original owner, locks,
-- current holds, deadline and exact K17Q all still have to be proved.
ALTER FUNCTION pgagent_v30.k15_payload(uuid,uuid) RENAME TO k17_legacy_payload;
CREATE FUNCTION pgagent_v30.k15_payload(rid uuid,eid uuid) RETURNS bytea
LANGUAGE plpgsql STABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
BEGIN
    IF EXISTS (SELECT FROM pgagent_v30.effect e WHERE (e.run_id,e.effect_id,e.point_no)=(rid,eid,3)) THEN
        IF current_setting('pgagent_v30.sender_generation',true) IS DISTINCT FROM 'candidate-v1' THEN RETURN NULL; END IF;
        RETURN pgagent_v30.k17_answer_send_payload(rid,eid);
    END IF;
    IF EXISTS (SELECT FROM pgagent_v30.effect e WHERE (e.run_id,e.effect_id,e.point_no)=(rid,eid,4)) THEN
        IF current_setting('pgagent_v30.sender_generation',true) IS DISTINCT FROM 'candidate-v1' THEN RETURN NULL; END IF;
        RETURN pgagent_v30.k17_review_send_payload(rid,eid);
    END IF;
    RETURN pgagent_v30.k17_legacy_payload(rid,eid);
END
$fn$;
REVOKE ALL ON FUNCTION pgagent_v30.k15_payload(uuid,uuid),pgagent_v30.k17_legacy_payload(uuid,uuid)
    FROM PUBLIC,pgagent_v30_command,pgagent_v30_evaluation,pgagent_v30_execution,pgagent_v30_recovery,pgagent_v30_readonly;
-- Settle's immutable proof join for the evaluation lane. This predicate does
-- not use the current execution login as a proxy for historical authenticity.
-- Only callers which already authorize the current evaluation binding may
-- consume its output. No draft bytes, FS path or public authority.
CREATE FUNCTION pgagent_v30.k17_candidate_anchor(rid uuid)
RETURNS TABLE(source_effect uuid,descriptor bytea,object_digest bytea,candidate_ref bigint,source_receipt bytea)
LANGUAGE sql STABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
    SELECT c.source_effect,c.descriptor,c.object_digest,get_byte(sha256(c.descriptor),0)::bigint,z.settlement_frame
    FROM pgagent_v30.candidate_current k JOIN pgagent_v30.candidate_private c USING(run_id,source_effect)
    JOIN pgagent_v30.effect e ON (e.run_id,e.effect_id)=(c.run_id,c.source_effect)
    JOIN pgagent_v30.receipt z ON z.effect_id=e.effect_id
    JOIN pgagent_v30.send_outcome o ON (o.effect_id,o.attempt_no,o.outcome_kind)=(z.effect_id,z.attempt_no,z.outcome_kind)
    JOIN pgagent_v30.attempt t ON (t.effect_id,t.attempt_no)=(o.effect_id,o.attempt_no)
    JOIN pgagent_v30.send_authorization a ON (a.effect_id,a.attempt_no,a.owner_epoch,a.fence)=(t.effect_id,t.attempt_no,t.owner_epoch,t.fence)
    CROSS JOIN LATERAL (SELECT uuid_send(e.effect_id)||uuid_send(e.run_id)||int8send(e.point_no)||int4send(e.ordinal)
          ||int4send(t.attempt_no)||uuid_send(t.owner_id)||int8send(t.owner_epoch)||int8send(t.fence)||a.request_digest AS wire) i
    WHERE c.run_id=rid AND c.object_epoch=1 AND (e.point_no,e.ordinal,e.state)=(3,1,'settled')
      AND t.attempt_no=1 AND t.fence=1 AND o.outcome_kind='known' AND a.request_digest=sha256(e.request_frame)
      AND NOT EXISTS(SELECT FROM pgagent_v30.send_outcome u WHERE (u.effect_id,u.attempt_no,u.outcome_kind)=(e.effect_id,1,'unknown'))
      AND o.evidence_bytes='\x4b31374501'::bytea||i.wire||'\x01'::bytea||int4send(octet_length(c.descriptor))||c.descriptor
      AND o.evidence_digest=sha256(o.evidence_bytes)
      AND substring(z.settlement_frame FROM 1 FOR 149)='\x4b31365201'::bytea||i.wire||o.evidence_digest
      AND substring(z.settlement_frame FROM 158)=int8send(4::bigint)
      AND pgagent_v30.k17_candidate_receipt(rid,c.source_effect,c.descriptor,z.settlement_frame)
$fn$;

-- Caller holds the original session/run/point locks. Point 5 has a separate
-- proof of the actual affirmative review and can offer only Publish.
CREATE FUNCTION pgagent_v30.k17_candidate_projection(rid uuid, pno bigint, left_ms bigint)
RETURNS TABLE(local_id bigint,offer_bytes bytea,alternate_bytes bytea,frame bytea,policy_sha bytea,
    accounting bytea,offer_sha bytea,context_bytes bytea,source_effect uuid,dedicated_review boolean)
LANGUAGE plpgsql STABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    r pgagent_v30.runs%ROWTYPE;
    s pgagent_v30.sessions%ROWTYPE;
    d pgagent_v30.decision%ROWTYPE;
    f pgagent_v30.run_fact%ROWTYPE;
    profile pgagent_v30.accept_profile%ROWTYPE;
    anchor record;
    reviewed record;
    payload bytea;
    graph bytea;
    model bytea;
    input_ref bytea;
    fact_hash bytea;
    common_offer bytea;
    choices bytea:=''::bytea;
    count_offers integer:=0;
    steps bigint;
    tokens bigint;
    deadline_ms bigint;
    runner_pin constant bytea:='\x1140d2ec3a2ed2d77b97552b3c09e75ac1bfea29261d9a6c1fa75b563942e03b';
BEGIN
    IF left_ms NOT BETWEEN 1 AND 3600000 THEN RETURN; END IF;
    SELECT q.* INTO r FROM pgagent_v30.runs q WHERE q.run_id=rid AND q.stage='deciding';
    IF NOT FOUND THEN RETURN; END IF;
    SELECT q.* INTO s FROM pgagent_v30.sessions q WHERE q.session_id=r.session_id AND q.active;
    IF NOT FOUND THEN RETURN; END IF;
    IF pno NOT IN (4,5) OR EXISTS(SELECT FROM pgagent_v30.stream_head h WHERE h.run_id=rid) THEN RETURN; END IF;
    SELECT q.* INTO d FROM pgagent_v30.decision q WHERE (q.run_id,q.point_no,q.predecessor_point_no,q.status,q.revision,q.trigger_fact_seq)
        =(rid,pno,pno-1,'open',r.revision,r.fact_hi);
    IF NOT FOUND THEN RETURN; END IF;
    SELECT q.* INTO f FROM pgagent_v30.run_fact q WHERE (q.run_id,q.fact_seq,q.kind)=(rid,d.trigger_fact_seq,'answer-candidate');
    IF NOT FOUND OR f.fact_seq NOT BETWEEN 1 AND 4294967295 THEN RETURN; END IF;
    SELECT q.* INTO anchor FROM pgagent_v30.k17_candidate_anchor(rid) q;
    IF NOT FOUND THEN RETURN; END IF;
    IF pno=5 THEN
        SELECT q.* INTO reviewed FROM pgagent_v30.k17_qualifying_review(rid) q;
        IF NOT FOUND OR (reviewed.source_effect,reviewed.descriptor) IS DISTINCT FROM (anchor.source_effect,anchor.descriptor)
           OR f.private_frame IS DISTINCT FROM pgagent_v30.k17_reviewed_fact(anchor.descriptor,reviewed.receipt_bytes,reviewed.verdict_bytes)
           THEN RETURN; END IF;
    ELSIF EXISTS(SELECT FROM pgagent_v30.candidate_review v WHERE v.run_id=rid) THEN RETURN;
    END IF;
    payload:=pgagent_v30.k17_answer_material(rid,anchor.source_effect);
    IF octet_length(payload) IS DISTINCT FROM 705 THEN RETURN; END IF;
    graph:=substring(payload FROM 103 FOR 32); policy_sha:=substring(payload FROM 135 FOR 32); model:=substring(payload FROM 167 FOR 32);
    SELECT q.input_digest INTO input_ref FROM pgagent_v30.input_snapshot q WHERE (q.run_id,q.consumer,q.requirement)=(rid,'agent','input')
       AND q.input_frame='\x4b31324901'::bytea||substring(payload FROM 54 FOR 32);
    IF input_ref IS NULL THEN RETURN; END IF;
    SELECT q.* INTO profile FROM pgagent_v30.accept_profile q WHERE (q.run_id,q.bundle_digest,q.tool_cap)=(rid,graph,2);
    IF NOT FOUND OR NOT pgagent_v30.k14_balanced(rid) THEN RETURN; END IF;
    IF (SELECT count(*) FROM pgagent_v30.run_budget q WHERE q.run_id=rid AND q.cap=CASE q.unit
           WHEN 'steps' THEN profile.step_cap WHEN 'tokens' THEN profile.token_cap WHEN 'tool_calls' THEN profile.tool_cap END)<>3
       OR EXISTS (SELECT FROM pgagent_v30.effect q WHERE q.run_id=rid AND q.state NOT IN ('settled','abandoned_not_sent'))
       OR EXISTS (SELECT FROM pgagent_v30.budget_hold q WHERE q.run_id=rid AND q.purpose='member' AND q.held>0)
       OR NOT EXISTS (SELECT FROM pgagent_v30.budget_hold q WHERE (q.run_id,q.purpose,q.unit,q.reserved,q.held)=(rid,'closing','steps',1,1)) THEN RETURN; END IF;
    local_id:=0; context_bytes:=anchor.descriptor; source_effect:=anchor.source_effect;
    deadline_ms:=floor(extract(epoch FROM r.deadline)*1000);
    IF deadline_ms<=0 THEN RETURN; END IF;
    dedicated_review:=profile.review_required;
    IF pno=5 THEN
        -- Retain the same local candidate ref; bind the Publish offer to the
        -- exact affirmative review receipt instead of the original model receipt.
        IF EXISTS(SELECT FROM pgagent_v30.budget_hold q WHERE q.run_id=rid AND q.purpose='review') THEN RETURN; END IF;
        steps:=1; tokens:=0; count_offers:=1;
        alternate_bytes:='\x4b31375601'::bytea||int4send(1)||'\x0200'::bytea||int8send(pno)
          ||int4send(anchor.candidate_ref::int)||model||sha256(context_bytes)||sha256(reviewed.receipt_bytes)
          ||int8send(deadline_ms)||CASE WHEN dedicated_review THEN '\x01'::bytea ELSE '\x00'::bytea END;
        choices:='\x83018202'::bytea||pgagent_v30.k13_head(0,anchor.candidate_ref)||'\x01'::bytea;
    ELSE
        IF dedicated_review THEN
            IF (SELECT count(*) FROM pgagent_v30.budget_hold q WHERE q.run_id=rid AND q.purpose='review'
                AND ((q.unit,q.reserved,q.held)=('steps',1,1) OR (q.unit,q.reserved,q.held)=('tokens',1024,1024)))<>2 THEN RETURN; END IF;
        ELSIF EXISTS(SELECT FROM pgagent_v30.budget_hold q WHERE q.run_id=rid AND q.purpose='review') THEN RETURN;
        END IF;
        SELECT q.cap-q.held-q.used INTO steps FROM pgagent_v30.run_budget q WHERE (q.run_id,q.unit)=(rid,'steps');
        SELECT q.cap-q.held-q.used INTO tokens FROM pgagent_v30.run_budget q WHERE (q.run_id,q.unit)=(rid,'tokens');
        -- A forced review can only move its own earmark, not free funds plus the reserve.
        IF dedicated_review THEN steps:=1; tokens:=1024; END IF;
        common_offer:=int8send(pno)||int4send(anchor.candidate_ref::int)||model||sha256(context_bytes)||sha256(anchor.source_receipt)
            ||int8send(deadline_ms)||CASE WHEN dedicated_review THEN '\x01'::bytea ELSE '\x00'::bytea END;
        IF steps>=1 AND tokens>=1024 THEN
            offer_bytes:='\x4b31375601'::bytea||int4send(0)||'\x0002'::bytea||common_offer;
            choices:=choices||'\x830082000201'::bytea; count_offers:=count_offers+1;
        END IF;
        IF NOT dedicated_review THEN
            alternate_bytes:='\x4b31375601'::bytea||int4send(1)||'\x0200'::bytea||common_offer;
            choices:=choices||'\x83018202'::bytea||pgagent_v30.k13_head(0,anchor.candidate_ref)||'\x01'::bytea;
            count_offers:=count_offers+1;
            IF offer_bytes IS NULL THEN steps:=1; tokens:=0; END IF; -- only the closing step is actionable
        END IF;
    END IF;
    IF count_offers=0 THEN RETURN; END IF;
    offer_sha:=sha256('\x4b31334c01'::bytea||int4send(count_offers)||coalesce(offer_bytes,''::bytea)||coalesce(alternate_bytes,''::bytea));
    accounting:=sha256('\x4b31334401'::bytea||runner_pin||model);
    fact_hash:=sha256('\x4b31334601'::bytea||int8send(f.fact_seq)||uuid_send(f.producer_id)
        ||pgagent_v30.k13_blob(3,convert_to(f.kind,'UTF8'))||pgagent_v30.k13_blob(2,f.private_frame));
    frame:='\xb6000101'::bytea||pgagent_v30.k13_blob(3,convert_to(pgagent_v30.k13_lineage(),'UTF8'))
       ||'\x02'::bytea||pgagent_v30.k13_blob(3,convert_to(s.principal_id::text,'UTF8'))
       ||'\x03'::bytea||pgagent_v30.k13_blob(3,convert_to(s.workspace_id::text,'UTF8'))
       ||'\x04'::bytea||pgagent_v30.k13_blob(3,convert_to(s.session_id::text,'UTF8'))
       ||'\x05'::bytea||pgagent_v30.k13_blob(3,convert_to(rid::text,'UTF8'))
       ||'\x06'::bytea||pgagent_v30.k13_head(0,pno)||'\x07'::bytea||pgagent_v30.k13_head(0,d.revision)||'\x085820'::bytea||graph||'\x095820'::bytea||policy_sha
       ||'\x0a5820'::bytea||sha256(convert_to('pgagent:v30:policy-state:opaque:v1','UTF8'))
       ||'\x0b5820'::bytea||sha256(r.state_frame)||'\x0c5820'::bytea||fact_hash||'\x0d5820'::bytea||anchor.object_digest
       ||'\x0e5820'::bytea||offer_sha||'\x0f5820'::bytea||input_ref||'\x10'::bytea||pgagent_v30.k13_head(0,deadline_ms)
       ||'\x115820'::bytea||sha256('\x4b31334201'::bytea||int4send(steps::integer)||int8send(tokens)||int8send(left_ms)||model)
       ||'\x1283'::bytea||pgagent_v30.k13_head(0,steps)||pgagent_v30.k13_head(0,tokens)||pgagent_v30.k13_head(0,left_ms)
       ||'\x13818403'::bytea||pgagent_v30.k13_head(0,anchor.candidate_ref)||'\x60f414'::bytea||pgagent_v30.k13_head(4,count_offers)
       ||choices||'\x15'::bytea||pgagent_v30.k13_blob(2,r.state_frame);
    IF frame IS NOT NULL THEN RETURN NEXT; END IF;
END
$fn$;

-- Common projection shape for the bounded late decision writer (p3–p5).
CREATE FUNCTION pgagent_v30.k17_later_projection(rid uuid,pno bigint,left_ms bigint)
RETURNS TABLE(local_id bigint,offer_bytes bytea,alternate_bytes bytea,frame bytea,policy_sha bytea,
    accounting bytea,offer_sha bytea,context_bytes bytea,source_effect uuid,dedicated_review boolean)
LANGUAGE sql STABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
    SELECT q.local_id,q.offer_bytes,NULL::bytea,q.frame,q.policy_sha,q.accounting,q.offer_sha,q.context_bytes,NULL::uuid,false
      FROM pgagent_v30.k17_answer_projection(rid,CASE WHEN pno=3 THEN left_ms END) q
    UNION ALL
    SELECT q.* FROM pgagent_v30.k17_candidate_projection(rid,pno,CASE WHEN pno IN (4,5) THEN left_ms END) q
$fn$;
REVOKE ALL ON FUNCTION pgagent_v30.k17_candidate_anchor(uuid),pgagent_v30.k17_candidate_projection(uuid,bigint,bigint),
    pgagent_v30.k17_later_projection(uuid,bigint,bigint)
    FROM PUBLIC,pgagent_v30_command,pgagent_v30_evaluation,pgagent_v30_execution,pgagent_v30_recovery,pgagent_v30_readonly;

-- Historical ReviewOnly transport material. Do not derive it from a still
-- open point, strategy's next_state, an arbitrary digest, or a current tool
-- snapshot. A separate live sender gate will check the held member and clocks.
CREATE FUNCTION pgagent_v30.k17_review_material(rid uuid,eid uuid) RETURNS bytea
LANGUAGE plpgsql STABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    e pgagent_v30.effect%ROWTYPE;
    d pgagent_v30.decision%ROWTYPE;
    acceptance pgagent_v30.accept_once%ROWTYPE;
    prev record;
    link pgagent_v30.candidate_review%ROWTYPE;
    ev pgagent_v30.evaluation%ROWTYPE;
    reserved_review boolean;
    payload bytea;
    policy bytea;
    model bytea;
    offer_wire bytea;
    alternate bytea:=''::bytea;
    suffix bytea;
    offer_sha bytea;
    body bytea;
    req bytea;
    account bytea;
    n integer:=0;
BEGIN
    SELECT q.* INTO e FROM pgagent_v30.effect q WHERE (q.run_id,q.effect_id,q.point_no,q.ordinal)=(rid,eid,4,1);
    IF NOT FOUND THEN RETURN NULL; END IF;
    SELECT q.* INTO prev FROM pgagent_v30.k17_candidate_anchor(rid) q;
    IF NOT FOUND THEN RETURN NULL; END IF;
    SELECT q.* INTO link FROM pgagent_v30.candidate_review q WHERE (q.run_id,q.source_effect,q.review_effect)=(rid,prev.source_effect,eid);
    IF NOT FOUND OR link.review_request_digest<>sha256(e.request_frame) THEN RETURN NULL; END IF;
    SELECT q.* INTO d FROM pgagent_v30.decision q WHERE (q.run_id,q.point_no,q.predecessor_point_no,q.status)=(rid,4,3,'consumed');
    IF NOT FOUND OR d.accepted_offer IS DISTINCT FROM 0::bigint OR d.accepted_try IS NULL OR d.current_try IS DISTINCT FROM d.accepted_try
       OR d.binding IS NULL OR d.binding IS DISTINCT FROM sha256(convert_to('pgagent:v30:point.binding:v1','UTF8')||'\x00'::bytea||d.snapshot_frame) THEN RETURN NULL; END IF;
    SELECT q.* INTO acceptance FROM pgagent_v30.accept_once q WHERE (q.run_id,q.point_no)=(rid,4);
    IF NOT FOUND OR octet_length(acceptance.proposal_frame) NOT BETWEEN 113 AND 65649 THEN RETURN NULL; END IF;
    IF acceptance.fact_seq<>d.trigger_fact_seq+1
       OR substring(acceptance.proposal_frame FROM 1 FOR 73)<>'\x4b31345001'::bytea||uuid_send(rid)||int8send(4::bigint)
             ||int4send(d.accepted_try)||int8send(d.revision)||d.binding
       OR substring(acceptance.proposal_frame FROM 106 FOR 4)<>int4send(0)
       OR pgagent_v30.k16_u32(acceptance.proposal_frame,109)<>octet_length(acceptance.proposal_frame)-113
       OR acceptance.result_frame<>'\x4b3134520101'::bytea||d.binding||int4send(1)||uuid_send(eid)
       OR NOT EXISTS(SELECT FROM pgagent_v30.run_fact f WHERE (f.run_id,f.fact_seq,f.kind)=(rid,acceptance.fact_seq,'accepted')
            AND f.producer_id=encode(substring(sha256('\x4b31344601'::bytea||uuid_send(rid)||int8send(4::bigint)) FROM 1 FOR 16),'hex')::uuid
            AND f.private_frame='\x4b31344101'::bytea||int4send(octet_length(acceptance.proposal_frame))||acceptance.proposal_frame||acceptance.result_frame)
       OR (SELECT count(*) FROM pgagent_v30.effect q WHERE (q.run_id,q.point_no)=(rid,4))<>1 THEN RETURN NULL; END IF;
    payload:=pgagent_v30.k17_answer_material(rid,prev.source_effect);
    IF octet_length(payload) IS DISTINCT FROM 705 THEN RETURN NULL; END IF;
    policy:=substring(payload FROM 135 FOR 32); model:=substring(payload FROM 167 FOR 32);
    IF substring(acceptance.proposal_frame FROM 74 FOR 32)<>policy THEN RETURN NULL; END IF;
    SELECT q.review_required INTO reserved_review FROM pgagent_v30.accept_profile q WHERE (q.run_id,q.bundle_digest)=(rid,substring(payload FROM 103 FOR 32));
    IF NOT FOUND THEN RETURN NULL; END IF;
    SELECT q.offer_frame INTO offer_wire FROM pgagent_v30.offer q WHERE (q.run_id,q.point_no,q.offer_id)=(rid,4,0);
    IF NOT FOUND OR octet_length(offer_wire)<>128 THEN RETURN NULL; END IF;
    IF get_byte(offer_wire,119)>=128 OR substring(offer_wire FROM 120 FOR 8)='\x0000000000000000'::bytea THEN RETURN NULL; END IF;
    suffix:=int8send(4::bigint)||int4send(prev.candidate_ref::int)||model||sha256(prev.descriptor)||sha256(prev.source_receipt)
         ||substring(offer_wire FROM 120 FOR 8)||CASE WHEN reserved_review THEN '\x01'::bytea ELSE '\x00'::bytea END;
    IF offer_wire<>'\x4b31375601'::bytea||int4send(0)||'\x0002'::bytea||suffix THEN RETURN NULL; END IF;
    IF NOT reserved_review THEN
        alternate:='\x4b31375601'::bytea||int4send(1)||'\x0200'::bytea||suffix;
        IF NOT EXISTS(SELECT FROM pgagent_v30.offer q WHERE (q.run_id,q.point_no,q.offer_id,q.offer_frame)=(rid,4,1,alternate)) THEN RETURN NULL; END IF;
    END IF;
    IF (SELECT count(*) FROM pgagent_v30.offer q WHERE (q.run_id,q.point_no)=(rid,4))<>(CASE WHEN reserved_review THEN 1 ELSE 2 END) THEN RETURN NULL; END IF;
    offer_sha:=sha256('\x4b31334c01'::bytea||int4send(CASE WHEN reserved_review THEN 1 ELSE 2 END)||offer_wire||alternate);
    account:=sha256('\x4b31334401'::bytea||'\x1140d2ec3a2ed2d77b97552b3c09e75ac1bfea29261d9a6c1fa75b563942e03b'::bytea||model);
    FOR ev IN SELECT q.* FROM pgagent_v30.evaluation q WHERE (q.run_id,q.point_no)=(rid,4) ORDER BY q.try_no LOOP
        n:=n+1;
        IF ev.try_no<>n OR ev.charge_frame IS DISTINCT FROM pgagent_v30.k13_charge(account,n,d.binding,offer_sha) THEN RETURN NULL; END IF;
    END LOOP;
    IF n<>d.accepted_try THEN RETURN NULL; END IF;
    body:='\x4b31375701'::bytea||offer_wire||int4send(octet_length(prev.descriptor))||prev.descriptor;
    req:='\x4b31345101'::bytea||d.binding||sha256(offer_wire)||'\x00'::bytea||int4send(1)||int4send(octet_length(body))||body;
    IF e.request_frame<>req OR e.reservation_frame<>'\x4b31344801'::bytea||int8send(1::bigint)||int8send(1024::bigint)||int8send(0::bigint) THEN RETURN NULL; END IF;
    RETURN sha256(req)||substring(payload FROM 33 FOR 294)||int4send(octet_length(req))||req;
END
$fn$;
REVOKE ALL ON FUNCTION pgagent_v30.k17_review_material(uuid,uuid)
    FROM PUBLIC,pgagent_v30_command,pgagent_v30_evaluation,pgagent_v30_execution,pgagent_v30_recovery,pgagent_v30_readonly;
-- The known review wire carries a typed verdict and SHA256(K17C), not a
-- strategy flag or completion bit. The original request digest in the tuple
-- already commits the exact model, candidate and no-tool request body.
CREATE FUNCTION pgagent_v30.k17_review_class(rid uuid,eid uuid,wire bytea) RETURNS integer
LANGUAGE plpgsql STABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    verdict integer;
BEGIN
    IF octet_length(wire)<>150 THEN RETURN NULL; END IF;
    verdict:=get_byte(wire,117);
    IF verdict NOT IN (2,4) THEN RETURN NULL; END IF;
    IF NOT EXISTS(
        SELECT FROM pgagent_v30.effect e JOIN pgagent_v30.candidate_review v ON (v.run_id,v.review_effect)=(e.run_id,e.effect_id)
        JOIN pgagent_v30.candidate_private c ON (c.run_id,c.source_effect)=(v.run_id,v.source_effect)
        JOIN pgagent_v30.attempt t ON (t.effect_id,t.attempt_no)=(e.effect_id,1)
        JOIN pgagent_v30.send_authorization a ON (a.effect_id,a.attempt_no,a.owner_epoch,a.fence)=(e.effect_id,1,t.owner_epoch,t.fence)
        WHERE (e.run_id,e.effect_id,e.point_no,e.ordinal)=(rid,eid,4,1) AND t.fence=1
          AND a.request_digest=sha256(e.request_frame) AND v.review_request_digest=a.request_digest
          AND wire='\x4b31374a01'::bytea||uuid_send(eid)||uuid_send(rid)||int8send(4::bigint)||int4send(1)||int4send(1)
              ||uuid_send(t.owner_id)||int8send(t.owner_epoch)||int8send(t.fence)||a.request_digest
              ||set_byte('\x00'::bytea,0,verdict)||sha256(c.descriptor)) THEN RETURN NULL; END IF;
    RETURN verdict;
END
$fn$;

CREATE FUNCTION pgagent_v30.k17_reviewed_fact(descriptor bytea,receipt_bytes bytea,review_wire bytea) RETURNS bytea
LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
    SELECT '\x4b31374101'::bytea||sha256(receipt_bytes)||sha256(review_wire)||int4send(octet_length(descriptor))||descriptor
$fn$;

-- Both readback variants recheck the settled fact and the exact successor or
-- absence of one. A reported successful call alone never qualifies Publish.
CREATE FUNCTION pgagent_v30.k17_review_receipt(rid uuid,eid uuid,wire bytea,reply bytea) RETURNS boolean
LANGUAGE plpgsql STABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    verdict integer;
    seq bigint;
BEGIN
    verdict:=pgagent_v30.k17_review_class(rid,eid,wire);
    IF verdict IS NULL OR octet_length(reply)<>165 OR substring(reply FROM 1 FOR 149)<>
        '\x4b31365201'::bytea||substring(wire FROM 6 FOR 112)||sha256(wire) THEN RETURN false; END IF;
    SELECT f.fact_seq INTO seq FROM pgagent_v30.run_fact f WHERE f.run_id=rid AND f.kind='settled' AND f.private_frame=reply
       AND f.producer_id=encode(substring(sha256('\x4b31364601'::bytea||uuid_send(rid)||uuid_send(eid)) FROM 1 FOR 16),'hex')::uuid;
    IF NOT FOUND OR seq>=9223372036854775807 OR substring(reply FROM 150 FOR 8)<>int8send(seq) THEN RETURN false; END IF;
    IF substring(reply FROM 158)=int8send(0::bigint) THEN
        IF EXISTS(SELECT FROM pgagent_v30.decision d WHERE d.run_id=rid AND (d.point_no=5 OR d.predecessor_point_no=4)) THEN RETURN false; END IF;
        IF verdict=2 THEN RETURN true; END IF; -- late known confirmation, not approval
        RETURN EXISTS(SELECT FROM pgagent_v30.runs r JOIN pgagent_v30.stream_head h USING(run_id)
            JOIN pgagent_v30.run_fact f USING(run_id) WHERE r.run_id=rid AND r.stage='failed' AND h.stream_epoch=1 AND h.sealed AND h.hi=0
            AND f.fact_seq=seq+1 AND f.kind='review-denied' AND f.private_frame='\x4b31374e01'::bytea||sha256(reply)||sha256(wire)
            AND f.producer_id=encode(substring(sha256('\x4b31374e01'::bytea||uuid_send(rid)||uuid_send(eid)) FROM 1 FOR 16),'hex')::uuid);
    END IF;
    RETURN verdict=2 AND substring(reply FROM 158)=int8send(5::bigint) AND EXISTS(
        SELECT FROM pgagent_v30.candidate_review v JOIN pgagent_v30.candidate_private c USING(run_id,source_effect)
        JOIN pgagent_v30.candidate_current k USING(run_id,source_effect) JOIN pgagent_v30.decision d USING(run_id)
        JOIN pgagent_v30.run_fact f ON (f.run_id,f.fact_seq)=(d.run_id,d.trigger_fact_seq)
        WHERE (v.run_id,v.review_effect,d.point_no,d.predecessor_point_no,d.trigger_fact_seq)=(rid,eid,5,4,seq+1)
          AND f.kind='answer-candidate' AND f.private_frame=pgagent_v30.k17_reviewed_fact(c.descriptor,reply,wire)
          AND f.producer_id=encode(substring(sha256('\x4b31374101'::bytea||uuid_send(rid)||uuid_send(eid)) FROM 1 FOR 16),'hex')::uuid);
END
$fn$;
REVOKE ALL ON FUNCTION pgagent_v30.k17_review_class(uuid,uuid,bytea),pgagent_v30.k17_reviewed_fact(bytea,bytea,bytea),
    pgagent_v30.k17_review_receipt(uuid,uuid,bytea,bytea)
    FROM PUBLIC,pgagent_v30_command,pgagent_v30_evaluation,pgagent_v30_execution,pgagent_v30_recovery,pgagent_v30_readonly;
-- Closed live precondition for the future sender. In particular, a valid
-- historical request is not eligible after an outcome or deadline.
CREATE FUNCTION pgagent_v30.k17_review_send_payload(rid uuid,eid uuid) RETURNS bytea
LANGUAGE plpgsql STABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    r pgagent_v30.runs%ROWTYPE;
    e pgagent_v30.effect%ROWTYPE;
    material bytea;
BEGIN
    SELECT q.* INTO r FROM pgagent_v30.runs q WHERE q.run_id=rid AND q.stage='executing' AND q.deadline>statement_timestamp();
    IF NOT FOUND THEN RETURN NULL; END IF;
    SELECT q.* INTO e FROM pgagent_v30.effect q WHERE (q.run_id,q.effect_id,q.point_no,q.ordinal)=(rid,eid,4,1)
        AND q.state IN ('ready','claimed','authorized') AND q.available_at<=statement_timestamp();
    IF NOT FOUND OR substring(e.request_frame FROM 203 FOR 8)<>int8send(floor(extract(epoch FROM r.deadline)*1000)::bigint)
       OR EXISTS(SELECT FROM pgagent_v30.send_outcome q WHERE q.effect_id=eid)
       OR EXISTS(SELECT FROM pgagent_v30.effect q WHERE q.run_id=rid AND q.effect_id<>eid AND q.state NOT IN ('settled','abandoned_not_sent'))
       OR NOT pgagent_v30.k14_balanced(rid) THEN RETURN NULL; END IF;
    IF (SELECT count(*) FROM pgagent_v30.budget_hold q WHERE (q.run_id,q.purpose,q.point_no,q.ordinal)=(rid,'member',4,1)
           AND q.reserved=q.held AND ((q.unit,q.held)=('steps',1) OR (q.unit,q.held)=('tokens',1024)))<>2
       OR EXISTS(SELECT FROM pgagent_v30.budget_hold q WHERE (q.run_id,q.purpose,q.point_no,q.ordinal,q.unit)=(rid,'member',4,1,'tool_calls'))
       OR EXISTS(SELECT FROM pgagent_v30.budget_hold q WHERE q.run_id=rid AND q.purpose='review' AND q.held>0) THEN RETURN NULL; END IF;
    material:=pgagent_v30.k17_review_material(rid,eid);
    RETURN material;
END
$fn$;
REVOKE ALL ON FUNCTION pgagent_v30.k17_review_send_payload(uuid,uuid)
    FROM PUBLIC,pgagent_v30_command,pgagent_v30_evaluation,pgagent_v30_execution,pgagent_v30_recovery,pgagent_v30_readonly;
-- The p5 projection and Publish writer must use this live eligibility check,
-- not policy state. Historical receipt readback is separate; it cannot
-- authorize a second Publish.
CREATE FUNCTION pgagent_v30.k17_qualifying_review(rid uuid)
RETURNS TABLE(source_effect uuid,review_effect uuid,descriptor bytea,receipt_bytes bytea,verdict_bytes bytea)
LANGUAGE sql STABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
    SELECT q.source_effect,v.review_effect,q.descriptor,z.settlement_frame,o.evidence_bytes
    FROM pgagent_v30.k17_candidate_anchor(rid) q
    JOIN pgagent_v30.candidate_review v ON (v.run_id,v.source_effect)=(rid,q.source_effect)
    JOIN pgagent_v30.effect e ON (e.run_id,e.effect_id,e.point_no,e.ordinal,e.state)=(rid,v.review_effect,4,1,'settled')
    JOIN pgagent_v30.receipt z ON (z.effect_id,z.attempt_no,z.outcome_kind)=(e.effect_id,1,'known')
    JOIN pgagent_v30.send_outcome o ON (o.effect_id,o.attempt_no,o.outcome_kind)=(z.effect_id,z.attempt_no,z.outcome_kind)
    JOIN pgagent_v30.runs r ON r.run_id=rid
    JOIN pgagent_v30.decision d ON (d.run_id,d.point_no,d.predecessor_point_no,d.revision,d.trigger_fact_seq)=(rid,5,4,r.revision,r.fact_hi)
    WHERE r.stage='deciding' AND r.deadline>statement_timestamp() AND d.status='open'
      AND NOT EXISTS (SELECT FROM pgagent_v30.stream_head h WHERE h.run_id=rid)
      AND substring(z.settlement_frame FROM 158)=int8send(5::bigint) AND o.evidence_digest=sha256(o.evidence_bytes)
      AND pgagent_v30.k17_review_class(rid,e.effect_id,o.evidence_bytes)=2
      AND pgagent_v30.k17_review_receipt(rid,e.effect_id,o.evidence_bytes,z.settlement_frame)
      AND NOT EXISTS(SELECT FROM pgagent_v30.send_outcome u WHERE (u.effect_id,u.attempt_no,u.outcome_kind)=(e.effect_id,1,'unknown'))
$fn$;
REVOKE ALL ON FUNCTION pgagent_v30.k17_qualifying_review(uuid)
    FROM PUBLIC,pgagent_v30_command,pgagent_v30_evaluation,pgagent_v30_execution,pgagent_v30_recovery,pgagent_v30_readonly;

CREATE FUNCTION pgagent_v30.k17_public_answer(descriptor bytea) RETURNS bytea
LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
    SELECT '\x4b31375001'::bytea||int4send(octet_length(descriptor))||descriptor
$fn$;
CREATE FUNCTION pgagent_v30.k17_public_seal(rid uuid,answer bytea) RETURNS bytea
LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
    SELECT '\x4b31375a01'::bytea||uuid_send(rid)||int8send(1::bigint)||int8send(2::bigint)||sha256(answer)
$fn$;
CREATE FUNCTION pgagent_v30.k17_publish_reply(bound bytea,answer bytea) RETURNS bytea
LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
    SELECT '\x4b31375501'::bytea||bound||int8send(1::bigint)||int8send(2::bigint)||sha256(answer)
$fn$;
CREATE FUNCTION pgagent_v30.k17_publish_producer(rid uuid,pno bigint) RETURNS uuid
LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
    SELECT encode(substring(sha256('\x4b31375001'::bytea||uuid_send(rid)||int8send(pno)) FROM 1 FOR 16),'hex')::uuid
$fn$;

-- Historical readback is deliberately not live eligibility. In particular it
-- neither requires a fresh FS check nor validates by invoking Publish again.
CREATE FUNCTION pgagent_v30.k17_published_descriptor(rid uuid,pno bigint) RETURNS bytea
LANGUAGE sql STABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
    SELECT c.descriptor
    FROM pgagent_v30.runs r
    JOIN pgagent_v30.decision d ON (d.run_id,d.point_no,d.status,d.accepted_offer)=(r.run_id,pno,'consumed',1)
    JOIN pgagent_v30.accept_once a ON (a.run_id,a.point_no,a.fact_seq)=(d.run_id,d.point_no,r.fact_hi)
    JOIN pgagent_v30.run_fact f ON (f.run_id,f.fact_seq,f.kind)=(a.run_id,a.fact_seq,'published')
    JOIN pgagent_v30.offer o ON (o.run_id,o.point_no,o.offer_id)=(d.run_id,d.point_no,d.accepted_offer)
    JOIN pgagent_v30.publish_artifact_check v ON (v.run_id,v.point_no,v.try_no,v.binding)=(d.run_id,d.point_no,d.accepted_try,d.binding)
    JOIN pgagent_v30.candidate_private c ON (c.run_id,c.source_effect)=(v.run_id,v.source_effect)
    JOIN pgagent_v30.stream_head h ON (h.run_id,h.stream_epoch,h.hi,h.sealed)=(r.run_id,1,2,true)
    JOIN pgagent_v30.entry e ON (e.run_id,e.stream_epoch,e.seq,e.producer_id,e.part_no)=(h.run_id,1,1,f.producer_id,1)
    JOIN pgagent_v30.entry z ON (z.run_id,z.stream_epoch,z.seq,z.producer_id,z.part_no)=(h.run_id,1,2,f.producer_id,2)
    WHERE r.run_id=rid AND r.stage='succeeded' AND pno IN (4,5)
      AND r.revision-1=d.revision AND a.fact_seq-1=d.trigger_fact_seq
      AND substring(a.proposal_frame FROM 114)=r.state_frame
      AND a.result_frame=pgagent_v30.k17_publish_reply(d.binding,e.public_frame)
      AND f.producer_id=pgagent_v30.k17_publish_producer(rid,pno)
      AND f.private_frame='\x4b31344101'::bytea||int4send(octet_length(a.proposal_frame))||a.proposal_frame||a.result_frame
      AND v.offer_digest=sha256(o.offer_frame) AND v.descriptor_digest=sha256(c.descriptor)
      AND e.public_frame=pgagent_v30.k17_public_answer(c.descriptor)
      AND z.public_frame=pgagent_v30.k17_public_seal(rid,e.public_frame)
      AND (SELECT count(*) FROM pgagent_v30.stream_head q WHERE q.run_id=rid)=1
      AND (SELECT count(*) FROM pgagent_v30.entry q WHERE q.run_id=rid)=2
      AND NOT EXISTS(SELECT FROM pgagent_v30.effect q WHERE (q.run_id,q.point_no)=(rid,pno))
$fn$;
REVOKE ALL ON FUNCTION pgagent_v30.k17_public_answer(bytea),pgagent_v30.k17_public_seal(uuid,bytea),
    pgagent_v30.k17_publish_reply(bytea,bytea),pgagent_v30.k17_publish_producer(uuid,bigint),pgagent_v30.k17_published_descriptor(uuid,bigint)
    FROM PUBLIC,pgagent_v30_command,pgagent_v30_evaluation,pgagent_v30_execution,pgagent_v30_recovery,pgagent_v30_readonly;

-- A private filesystem preflight does not accept a proposal or mint an
-- external effect. Read the exact frozen Publish offer under the executing
-- owner's own login (never a caller-selected descriptor or object path).
CREATE FUNCTION pgagent_v30.publish_check_target_v1(rid uuid,pno bigint) RETURNS bytea
LANGUAGE sql STABLE STRICT SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $fn$
    SELECT '\x4b31374201'::bytea||uuid_send(rid)||int8send(pno)||int4send(d.current_try)
       ||uuid_send(x.owner_id)||int8send(x.owner_epoch)||d.binding||sha256(o.offer_frame)
       ||int4send(octet_length(p.context_bytes))||p.context_bytes
    FROM pgagent_v30.runs r JOIN pgagent_v30.decision d ON (d.run_id,d.point_no)=(r.run_id,pno)
    JOIN pgagent_v30.answer_freeze f ON (f.run_id,f.point_no)=(d.run_id,d.point_no)
    JOIN pgagent_v30.offer o ON (o.run_id,o.point_no,o.offer_id)=(d.run_id,d.point_no,1)
    JOIN pgagent_v30.evaluation a ON (a.run_id,a.point_no,a.try_no)=(d.run_id,d.point_no,d.current_try)
    CROSS JOIN LATERAL pgagent_v30.k15_owner(r.session_id) x
    CROSS JOIN LATERAL pgagent_v30.k17_later_projection(rid,pno,f.left_ms) p
    WHERE r.run_id=rid AND pno IN (4,5) AND r.stage='deciding' AND r.deadline>statement_timestamp()
      AND d.status='open' AND d.revision=r.revision AND d.trigger_fact_seq=r.fact_hi
      AND o.offer_frame=p.alternate_bytes AND d.snapshot_frame=p.frame
      AND d.binding=sha256(convert_to('pgagent:v30:point.binding:v1','UTF8')||'\x00'::bytea||p.frame)
      AND a.charge_frame=pgagent_v30.k13_charge(p.accounting,d.current_try,d.binding,p.offer_sha)
$fn$;

-- Called by the owner host after verified readback with all its PG work
-- ended. A new snapshot and the same lock order fence that observation;
-- this records only artifact readiness, never review or publication.
CREATE FUNCTION pgagent_v30.record_publish_check_v1(rid uuid,pno bigint,checked bytea) RETURNS boolean
LANGUAGE plpgsql STRICT SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    sid uuid;
    own pgagent_v30.execution_owner%ROWTYPE;
    r pgagent_v30.runs%ROWTYPE;
    d pgagent_v30.decision%ROWTYPE;
    target bytea;
    offer_wire bytea;
    src uuid;
    stamp timestamptz;
BEGIN
    IF pno NOT IN (4,5) OR octet_length(checked) NOT BETWEEN 201 AND 205 THEN RETURN false; END IF;
    SELECT q.session_id INTO sid FROM pgagent_v30.runs q WHERE q.run_id=rid;
    PERFORM 1 FROM pgagent_v30.sessions s WHERE s.session_id=sid AND s.active FOR UPDATE OF s;
    IF NOT FOUND THEN RETURN false; END IF;
    SELECT x.* INTO own FROM pgagent_v30.k15_owner(sid) x;
    IF NOT FOUND THEN RETURN false; END IF;
    SELECT q.* INTO r FROM pgagent_v30.runs q WHERE (q.run_id,q.session_id)=(rid,sid) FOR UPDATE OF q;
    IF NOT FOUND THEN RETURN false; END IF;
    SELECT q.* INTO d FROM pgagent_v30.decision q WHERE (q.run_id,q.point_no)=(rid,pno) FOR UPDATE OF q;
    IF NOT FOUND THEN RETURN false; END IF;
    target:=pgagent_v30.publish_check_target_v1(rid,pno);
    IF target IS DISTINCT FROM checked THEN RETURN false; END IF;
    SELECT c.source_effect INTO src FROM pgagent_v30.candidate_current k JOIN pgagent_v30.candidate_private c USING(run_id,source_effect)
        WHERE k.run_id=rid AND c.descriptor=substring(target FROM 126);
    IF NOT FOUND THEN RETURN false; END IF;
    SELECT o.offer_frame INTO offer_wire FROM pgagent_v30.offer o WHERE (o.run_id,o.point_no,o.offer_id)=(rid,pno,1);
    stamp:=clock_timestamp();
    IF NOT FOUND OR stamp>=r.deadline THEN RETURN false; END IF;
    INSERT INTO pgagent_v30.publish_artifact_check
        (run_id,point_no,try_no,source_effect,owner_id,owner_epoch,binding,offer_digest,descriptor_digest,checked_at)
    VALUES(rid,pno,d.current_try,src,own.owner_id,own.owner_epoch,d.binding,sha256(offer_wire),sha256(substring(target FROM 126)),stamp)
    ON CONFLICT (run_id,point_no,try_no) DO UPDATE SET checked_at=EXCLUDED.checked_at,
        owner_id=EXCLUDED.owner_id,owner_epoch=EXCLUDED.owner_epoch
    WHERE (publish_artifact_check.source_effect,publish_artifact_check.binding,publish_artifact_check.offer_digest,publish_artifact_check.descriptor_digest)
        =(EXCLUDED.source_effect,EXCLUDED.binding,EXCLUDED.offer_digest,EXCLUDED.descriptor_digest);
    RETURN FOUND;
END
$fn$;
REVOKE ALL ON FUNCTION pgagent_v30.publish_check_target_v1(uuid,bigint),pgagent_v30.record_publish_check_v1(uuid,bigint,bytea)
    FROM PUBLIC,pgagent_v30_command,pgagent_v30_evaluation,pgagent_v30_execution,pgagent_v30_recovery,pgagent_v30_readonly;
GRANT EXECUTE ON FUNCTION pgagent_v30.publish_check_target_v1(uuid,bigint),pgagent_v30.record_publish_check_v1(uuid,bigint,bytea)
    TO pgagent_v30_execution;

-- Keep the original columns, barrier, session ACL and GRANT; the new public
-- frame types additionally require the successful sealed head in this snapshot.
CREATE OR REPLACE VIEW pgagent_v30.public_stream_v1 WITH (security_barrier=true) AS
SELECT e.run_id,e.stream_epoch,e.seq,e.public_frame
FROM pgagent_v30.entry e
JOIN pgagent_v30.runs r ON r.run_id=e.run_id
JOIN pgagent_v30.sessions s ON s.session_id=r.session_id
WHERE s.active AND EXISTS (
    SELECT 1 FROM pgagent_v30.session_binding b
    JOIN pg_catalog.pg_roles l ON l.oid=b.login_oid AND l.rolname=b.login_name
    WHERE b.active AND b.session_id=s.session_id AND b.principal_id=s.principal_id
        AND l.rolcanlogin AND l.rolname=session_user
) AND (substring(e.public_frame FROM 1 FOR 5) NOT IN ('\x4b31375001'::bytea,'\x4b31375a01'::bytea)
    OR (r.stage='succeeded' AND e.stream_epoch=1 AND EXISTS (
        SELECT FROM pgagent_v30.stream_head h WHERE (h.run_id,h.stream_epoch,h.hi,h.sealed)=(e.run_id,1,2,true))));
RESET ROLE;
