-- K1.4. Install in one transaction after 0003 and the certified native extension.
SET LOCAL search_path = pg_catalog, pg_temp;
DO $install$
BEGIN
    IF to_regprocedure('pgagent_v30.claim_decision_v1(uuid,bigint,text)') IS NULL
       OR NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname='pgagent_blood' AND extversion='0.1.0') THEN
        RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K14_PREREQUISITES';
    END IF;
END
$install$;
GRANT USAGE ON SCHEMA pgagent_native TO pgagent_v30_owner;
GRANT EXECUTE ON FUNCTION pgagent_native.check_offer(bytea,bytea,bigint,integer) TO pgagent_v30_owner;
DO $native_acl$
DECLARE
    trusted constant oid := 'pgagent_v30_owner'::regrole;
    verifier constant oid := 'pgagent_native.check_offer(bytea,bytea,bigint,integer)'::regprocedure;
BEGIN
    IF EXISTS (SELECT FROM pg_namespace n CROSS JOIN LATERAL aclexplode(coalesce(n.nspacl,acldefault('n',n.nspowner))) a
               WHERE n.nspname='pgagent_native' AND a.grantee NOT IN (n.nspowner,trusted))
       OR EXISTS (SELECT FROM pg_proc p CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a
                  WHERE p.oid=verifier AND a.grantee NOT IN (p.proowner,trusted))
       OR EXISTS (SELECT FROM pg_roles l WHERE l.rolname IN ('pgagent_v30_command','pgagent_v30_evaluation',
              'pgagent_v30_execution','pgagent_v30_recovery','pgagent_v30_readonly') AND
            (has_schema_privilege(l.oid,'pgagent_native','USAGE') OR has_function_privilege(l.oid,verifier,'EXECUTE')
             OR pg_has_role(l.oid,trusted,'MEMBER'))) THEN
        RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K14_NATIVE_ACL';
    END IF;
END
$native_acl$;
SET LOCAL ROLE pgagent_v30_owner;

-- Provisioning only. Neither the evaluator nor a future effect owner can set policy or limits.
CREATE TABLE pgagent_v30.accept_profile (
    run_id uuid PRIMARY KEY REFERENCES pgagent_v30.runs,
    bundle_digest bytea NOT NULL CHECK (octet_length(bundle_digest)=32),
    review_required boolean NOT NULL,
    tool_cap bigint NOT NULL CHECK (tool_cap BETWEEN 0 AND 2),
    step_cap bigint NOT NULL DEFAULT 8 CHECK (step_cap BETWEEN 0 AND 8),
    token_cap bigint NOT NULL DEFAULT 4096 CHECK (token_cap BETWEEN 0 AND 4096)
);
CREATE TABLE pgagent_v30.batch_member (
    run_id uuid NOT NULL,
    point_no bigint NOT NULL,
    offer_id bigint NOT NULL,
    ordinal integer NOT NULL CHECK (ordinal BETWEEN 1 AND 2),
    slot integer NOT NULL CHECK (slot IN (3,4)),
    target_digest bytea NOT NULL CHECK (octet_length(target_digest)=32),
    argument bytea NOT NULL CHECK (octet_length(argument)<=4096),
    PRIMARY KEY (run_id,point_no,offer_id,ordinal),
    UNIQUE (run_id,point_no,offer_id,slot),
    FOREIGN KEY (run_id,point_no,offer_id) REFERENCES pgagent_v30.offer
);
CREATE TABLE pgagent_v30.accept_once (
    run_id uuid NOT NULL,
    point_no bigint NOT NULL,
    fact_seq bigint NOT NULL,
    proposal_frame bytea NOT NULL,
    result_frame bytea NOT NULL,
    PRIMARY KEY (run_id,point_no),
    UNIQUE (run_id,fact_seq),
    FOREIGN KEY (run_id,point_no) REFERENCES pgagent_v30.decision,
    FOREIGN KEY (run_id,fact_seq) REFERENCES pgagent_v30.run_fact
);
CREATE TABLE pgagent_v30.run_budget (
    run_id uuid NOT NULL REFERENCES pgagent_v30.runs,
    unit text NOT NULL CHECK (unit IN ('steps','tokens','tool_calls')),
    cap bigint NOT NULL CHECK (cap>=0),
    reserved bigint NOT NULL DEFAULT 0 CHECK (reserved>=0),
    used bigint NOT NULL DEFAULT 0 CHECK (used>=0),
    released bigint NOT NULL DEFAULT 0 CHECK (released>=0),
    held bigint NOT NULL DEFAULT 0 CHECK (held>=0),
    PRIMARY KEY (run_id,unit),
    CHECK (reserved=used::numeric+released+held AND used::numeric+held<=cap)
);
CREATE TABLE pgagent_v30.budget_hold (
    run_id uuid NOT NULL,
    purpose text NOT NULL CHECK (purpose IN ('member','closing','review')),
    point_no bigint,
    ordinal integer,
    unit text NOT NULL,
    reserved bigint NOT NULL CHECK (reserved>0),
    used bigint NOT NULL DEFAULT 0 CHECK (used>=0),
    released bigint NOT NULL DEFAULT 0 CHECK (released>=0),
    held bigint NOT NULL CHECK (held>=0),
    CONSTRAINT budget_hold_identity UNIQUE NULLS NOT DISTINCT (run_id,purpose,point_no,ordinal,unit),
    FOREIGN KEY (run_id,unit) REFERENCES pgagent_v30.run_budget,
    FOREIGN KEY (run_id,point_no,ordinal) REFERENCES pgagent_v30.effect (run_id,point_no,ordinal),
    CHECK ((point_no IS NULL)=(ordinal IS NULL)),
    CHECK ((purpose='member')=(ordinal IS NOT NULL)),
    CHECK (reserved=used::numeric+released+held)
);

CREATE FUNCTION pgagent_v30.k14_balanced(rid uuid) RETURNS boolean
LANGUAGE sql STABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
SELECT NOT EXISTS (
    SELECT FROM pgagent_v30.run_budget a
    CROSS JOIN LATERAL (
        SELECT coalesce(sum(h.reserved),0) reserved,coalesce(sum(h.used),0) used,
            coalesce(sum(h.released),0) released,coalesce(sum(h.held),0) held
        FROM pgagent_v30.budget_hold h WHERE (h.run_id,h.unit)=(a.run_id,a.unit)
    ) b
    WHERE a.run_id=rid AND (a.reserved,a.used,a.released,a.held)<>(b.reserved,b.used,b.released,b.held)
)
$fn$;

-- Decode one complete canonical nonnegative CBOR integer, only after deriving
-- its bounded location from the known frame prefix, budget shape, and suffix.
CREATE FUNCTION pgagent_v30.k14_time(wire bytea) RETURNS bigint
LANGUAGE plpgsql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    tag integer;
    n numeric := 0;
BEGIN
    IF octet_length(wire) NOT BETWEEN 1 AND 9 THEN RETURN NULL; END IF;
    tag:=get_byte(wire,0);
    IF tag<24 THEN n:=tag;
    ELSIF tag BETWEEN 24 AND 27 THEN
        FOR i IN 1..octet_length(wire)-1 LOOP n:=256*n+get_byte(wire,i); END LOOP;
    ELSE RETURN NULL;
    END IF;
    IF n>9223372036854775807 THEN RETURN NULL; END IF;
    IF pgagent_v30.k13_head(0,n::bigint)<>wire THEN RETURN NULL; END IF;
    RETURN n::bigint;
END
$fn$;

CREATE FUNCTION pgagent_v30.accept_v1(
    run_id uuid, point_no bigint, try_no integer, revision bigint,
    binding bytea, loaded_policy_digest bytea, offer_id bigint, next_state bytea, request_key text
) RETURNS TABLE(status text,code text,result_frame bytea)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $fn$
DECLARE
    rid ALIAS FOR $1; pno ALIAS FOR $2; attempt ALIAS FOR $3; rev ALIAS FOR $4;
    bound ALIAS FOR $5; loaded ALIAS FOR $6; selected ALIAS FOR $7; st ALIAS FOR $8; rk ALIAS FOR $9;
    sid uuid;
    sess pgagent_v30.sessions%ROWTYPE;
    r pgagent_v30.runs%ROWTYPE;
    d pgagent_v30.decision%ROWTYPE;
    f pgagent_v30.run_fact%ROWTYPE;
    deploy pgagent_v30.start_profile%ROWTYPE;
    spec pgagent_v30.accept_profile%ROWTYPE;
    old pgagent_v30.command_request%ROWTYPE;
    once_row pgagent_v30.accept_once%ROWTYPE;
    prior boolean;
    plan_present boolean;
    held_row pgagent_v30.budget_hold%ROWTYPE;
    acct pgagent_v30.run_budget%ROWTYPE;
    off pgagent_v30.offer%ROWTYPE;
    member pgagent_v30.batch_member%ROWTYPE;
    ev pgagent_v30.evaluation%ROWTYPE;
    units constant text[] := ARRAY['steps','tokens','tool_calls'];
    slots constant text[] := ARRAY['policy','model','tool-a','tool-b','wit','golden','input','bundle'];
    tool_a constant bytea := '\x405e1bec5a673d31f1f18f00d8e3187e743920854ea2113ae97859a7d85e73eb';
    tool_b constant bytea := '\x25e77d7671cc05051e37efb9bc1b38ccb111d759379bddaccbc61fba0c174daf';
    model_normal constant bytea := '\xf2505e62fa5d78fc7b206ca2e942b6d0710fe685ddf053efae62aa0b511b9282';
    model_disabled constant bytea := '\x52ab98b958be9d38a16d9b9bcfb42eae6f1fd244aa1381ef34525df42d885d2f';
    runner_profile constant bytea := '\x1140d2ec3a2ed2d77b97552b3c09e75ac1bfea29261d9a6c1fa75b563942e03b';
    bind_domain constant bytea := convert_to('pgagent:v30:point.binding:v1','UTF8')||'\x00'::bytea;
    zero_id constant bytea := decode(repeat('00',16),'hex');
    caps bigint[] := ARRAY[0,0,0]::bigint[];
    free bigint[] := ARRAY[0,0,0]::bigint[];
    need bigint[] := ARRAY[0,0,0]::bigint[];
    closing bigint[] := ARRAY[1,0,0]::bigint[];
    review bigint[] := ARRAY[1,1024,0]::bigint[];
    special bigint[];
    cost bigint[];
    snap_steps bigint;
    snap_tokens bigint;
    left_wire bytea;
    left_ms bigint;
    acct_count integer := 0;
    fact_kind integer;
    fact_body bytea;
    candidate bytea := '\xf6';
    model bytea;
    policy bytea;
    graph bytea;
    input_leaf bytea;
    input_pin bytea;
    input_sha bytea;
    publication bytea;
    graph_bytes bytea;
    dig bytea;
    slot_octet bytea;
    mask integer;
    deadline_ms bigint;
    offer_count integer;
    seen_tries integer := 0;
    offers bytea := ''::bytea;
    choices bytea := ''::bytea;
    members bytea[];
    action bytea;
    args bigint;
    tag integer;
    min_steps integer;
    n integer;
    family integer;
    body bytea[];
    pick bytea;
    expected bytea;
    offer_sha bytea;
    frame_prefix bytea;
    frame_tail bytea;
    budget_wire bytea;
    request_bytes bytea;
    out_bytes bytea;
    effects bytea := ''::bytea;
    fact_frame bytea;
    purpose_name text;
    eid uuid;
    seq bigint;
    stamp timestamptz;
BEGIN
    IF rid IS NULL OR pno IS NULL OR pno<=0 OR attempt IS NULL OR attempt NOT BETWEEN 1 AND 2
       OR rev IS NULL OR rev NOT BETWEEN 1 AND 9223372036854775806
       OR bound IS NULL OR octet_length(bound)<>32 OR loaded IS NULL OR octet_length(loaded)<>32
       OR selected IS NULL OR selected NOT BETWEEN 0 AND 4294967295
       OR st IS NULL OR rk IS NULL OR rk COLLATE "C" !~ '^[a-zA-Z0-9._-]{1,64}$' THEN
        RETURN QUERY SELECT 'rejected'::text,'INVALID_REQUEST'::text,NULL::bytea; RETURN;
    END IF;
    IF octet_length(st)>65536 THEN RETURN QUERY SELECT 'rejected'::text,'BAD_STATE'::text,NULL::bytea; RETURN; END IF;
    SELECT q.session_id INTO sid FROM pgagent_v30.runs q WHERE q.run_id=rid;
    SELECT q.* INTO sess FROM pgagent_v30.sessions q WHERE q.session_id=sid AND q.active FOR UPDATE OF q;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'UNAVAILABLE'::text,NULL::bytea; RETURN; END IF;
    PERFORM b.session_id FROM pgagent_v30.session_binding b JOIN pg_roles l ON l.oid=b.login_oid AND l.rolname=b.login_name
    WHERE b.session_id=sid AND b.principal_id=sess.principal_id AND b.active AND l.rolcanlogin AND l.rolname=session_user
      AND pg_has_role(l.oid,'pgagent_v30_evaluation'::regrole,'USAGE') FOR SHARE OF b;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'UNAVAILABLE'::text,NULL::bytea; RETURN; END IF;
    SELECT q.* INTO r FROM pgagent_v30.runs q WHERE q.run_id=rid AND q.session_id=sid FOR UPDATE OF q;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'UNAVAILABLE'::text,NULL::bytea; RETURN; END IF;
    request_bytes:='\x4b31345001'::bytea||uuid_send(rid)||int8send(pno)||int4send(attempt)||int8send(rev)||bound||loaded
        ||substring(int8send(selected) FROM 5)||int4send(octet_length(st))||st;
    SELECT q.* INTO old FROM pgagent_v30.command_request q
    WHERE (q.principal_id,q.session_id,q.request_key)=(sess.principal_id,sid,rk);
    prior:=FOUND;
    IF prior AND (old.operation<>'accept' OR old.request_frame<>request_bytes) THEN
        RETURN QUERY SELECT 'conflict'::text,'KEY_CONFLICT'::text,NULL::bytea; RETURN;
    END IF;
    SELECT q.* INTO d FROM pgagent_v30.decision q WHERE (q.run_id,q.point_no)=(rid,pno) FOR UPDATE OF q;
    IF NOT FOUND THEN RETURN QUERY SELECT 'rejected'::text,'POINT_NOT_FOUND'::text,NULL::bytea; RETURN; END IF;
    SELECT q.* INTO once_row FROM pgagent_v30.accept_once q WHERE (q.run_id,q.point_no)=(rid,pno);
    IF FOUND THEN
        IF d.status<>'consumed' OR d.accepted_offer IS NULL OR d.accepted_try IS NULL
           OR substring(once_row.proposal_frame FROM 1 FOR 73) IS DISTINCT FROM
             ('\x4b31345001'::bytea||uuid_send(rid)||int8send(pno)||int4send(d.accepted_try)||int8send(d.revision)||d.binding)
           OR substring(once_row.proposal_frame FROM 106 FOR 4)<>substring(int8send(d.accepted_offer) FROM 5)
           OR (prior AND old.result_frame<>once_row.result_frame)
           OR NOT EXISTS (SELECT FROM pgagent_v30.run_fact q WHERE (q.run_id,q.fact_seq)=(rid,once_row.fact_seq)
              AND q.kind='accepted' AND q.private_frame='\x4b31344101'::bytea||int4send(octet_length(once_row.proposal_frame))
               ||once_row.proposal_frame||once_row.result_frame) THEN
            RETURN QUERY SELECT 'rejected'::text,'ACCEPT_RECEIPT_INCONSISTENT'::text,NULL::bytea; RETURN;
        END IF;
        IF once_row.proposal_frame<>request_bytes THEN
            RETURN QUERY SELECT 'conflict'::text,'PROPOSAL_CONFLICT'::text,NULL::bytea; RETURN;
        END IF;
        IF NOT prior THEN
            INSERT INTO pgagent_v30.command_request VALUES
                (sess.principal_id,sid,rk,'accept',request_bytes,sha256(request_bytes),once_row.result_frame);
        END IF;
        RETURN QUERY SELECT 'replay'::text,NULL::text,once_row.result_frame; RETURN;
    END IF;
    IF prior OR d.accepted_offer IS NOT NULL THEN
        RETURN QUERY SELECT 'rejected'::text,'ACCEPT_RECEIPT_INCONSISTENT'::text,NULL::bytea; RETURN;
    END IF;
    IF clock_timestamp()>=r.deadline OR d.status='expired' THEN
        RETURN QUERY SELECT 'rejected'::text,'DEADLINE'::text,NULL::bytea; RETURN;
    END IF;
    IF d.status<>'open' OR r.stage<>'deciding' THEN
        RETURN QUERY SELECT 'rejected'::text,'POINT_NOT_OPEN'::text,NULL::bytea; RETURN;
    END IF;
    IF d.revision<>rev OR r.revision<>rev THEN
        RETURN QUERY SELECT 'rejected'::text,'STALE_REVISION'::text,NULL::bytea; RETURN;
    END IF;
    IF d.current_try IS DISTINCT FROM attempt THEN
        RETURN QUERY SELECT 'rejected'::text,'STALE_TRY'::text,NULL::bytea; RETURN;
    END IF;
    IF d.binding IS DISTINCT FROM bound OR sha256(bind_domain||d.snapshot_frame) IS DISTINCT FROM bound THEN
        RETURN QUERY SELECT 'rejected'::text,'BAD_BINDING'::text,NULL::bytea; RETURN;
    END IF;
    SELECT q.* INTO f FROM pgagent_v30.run_fact q WHERE (q.run_id,q.fact_seq)=(rid,d.trigger_fact_seq);
    fact_kind:=CASE f.kind WHEN 'started' THEN 0 WHEN 'model-batch' THEN 1 WHEN 'answer-candidate' THEN 3 END;
    IF fact_kind IS NULL OR (fact_kind=0 AND (pno<>1 OR f.fact_seq<>1))
       OR f.fact_seq>4294967295 OR f.fact_seq>r.fact_hi OR octet_length(f.private_frame)>1048576 OR r.fact_hi>=9223372036854775807 THEN
        RETURN QUERY SELECT 'rejected'::text,'UNSUPPORTED_FACT'::text,NULL::bytea; RETURN;
    END IF;
    fact_body:=sha256('\x4b31334601'::bytea||int8send(f.fact_seq)||uuid_send(f.producer_id)
        ||pgagent_v30.k13_blob(3,convert_to(f.kind,'UTF8'))||pgagent_v30.k13_blob(2,f.private_frame));
    IF fact_kind=3 THEN candidate:='\x5820'::bytea||sha256(f.private_frame); END IF;

    SELECT q.* INTO deploy FROM pgagent_v30.start_profile q WHERE q.session_id=sid
      AND q.principal_id=sess.principal_id AND q.workspace_id=sess.workspace_id;
    SELECT q.artifact_digest,q.pin_frame INTO input_leaf,input_pin FROM pgagent_v30.run_pin q
      WHERE q.run_id=rid AND q.consumer='agent' AND q.requirement='input';
    IF deploy.profile_id IS NULL OR input_leaf IS NULL OR octet_length(input_pin)<>71
       OR (r.required_consumer,r.required_requirement)<>('agent','bundle') THEN
        RETURN QUERY SELECT 'rejected'::text,'ARTIFACT_BLOCKED'::text,NULL::bytea; RETURN;
    END IF;
    mask:=get_byte(input_pin,22);
    publication:=substring(input_pin FROM 56 FOR 16);
    IF mask>3 OR (mask & deploy.ceiling)<>mask OR publication=zero_id THEN
        RETURN QUERY SELECT 'rejected'::text,'ARTIFACT_BLOCKED'::text,NULL::bytea; RETURN;
    END IF;
    graph_bytes:='\x4b31324701'::bytea||deploy.profile_id||set_byte('\x00'::bytea,0,mask);
    FOR j IN 1..8 LOOP
        IF j=8 THEN graph:=sha256(graph_bytes); END IF;
        dig:=CASE WHEN j<=6 THEN substring(deploy.leaves FROM 1+(j-1)*32 FOR 32)
                  WHEN j=7 THEN input_leaf ELSE graph END;
        slot_octet:=set_byte('\x00'::bytea,0,j);
        IF j<8 THEN graph_bytes:=graph_bytes||slot_octet||dig; END IF;
        IF NOT EXISTS (SELECT FROM pgagent_v30.run_pin q WHERE q.run_id=rid AND q.consumer='agent'
          AND q.requirement=slots[j] AND q.artifact_digest=dig AND q.pin_frame='\x4b31324201'::bytea||slot_octet
          ||deploy.profile_id||set_byte('\x00'::bytea,0,mask)||dig||CASE WHEN j<7 THEN zero_id ELSE publication END) THEN
            RETURN QUERY SELECT 'rejected'::text,'ARTIFACT_BLOCKED'::text,NULL::bytea; RETURN;
        END IF;
    END LOOP;
    IF (SELECT count(*) FROM pgagent_v30.run_pin q WHERE q.run_id=rid)<>8 THEN
        RETURN QUERY SELECT 'rejected'::text,'ARTIFACT_BLOCKED'::text,NULL::bytea; RETURN;
    END IF;
    SELECT q.input_digest INTO input_sha FROM pgagent_v30.input_snapshot q WHERE q.run_id=rid
      AND q.consumer='agent' AND q.requirement='input' AND q.input_frame='\x4b31324901'::bytea||input_leaf;
    policy:=substring(deploy.leaves FROM 1 FOR 32); model:=substring(deploy.leaves FROM 33 FOR 32);
    IF loaded<>policy THEN RETURN QUERY SELECT 'rejected'::text,'BAD_LOADED_POLICY'::text,NULL::bytea; RETURN; END IF;
    IF input_sha IS NULL OR model NOT IN (model_normal,model_disabled) THEN
        RETURN QUERY SELECT 'rejected'::text,'ARTIFACT_BLOCKED'::text,NULL::bytea; RETURN;
    END IF;
    SELECT q.* INTO spec FROM pgagent_v30.accept_profile q WHERE q.run_id=rid;
    plan_present:=FOUND;
    IF (NOT plan_present AND fact_kind<>0) OR (plan_present AND (spec.bundle_digest<>graph
        OR spec.tool_cap>((mask & 1)+(mask >> 1)) OR (model=model_disabled AND
          (spec.tool_cap<>0 OR spec.step_cap<>0 OR spec.token_cap<>0)))) THEN
        RETURN QUERY SELECT 'rejected'::text,'PROFILE_UNAUTHORIZED'::text,NULL::bytea; RETURN;
    END IF;
    IF model=model_normal THEN caps:=ARRAY[coalesce(spec.step_cap,8),coalesce(spec.token_cap,4096),coalesce(spec.tool_cap,0)]; END IF;
    IF NOT coalesce(spec.review_required,false) THEN review:=ARRAY[0,0,0]::bigint[]; END IF;
    free:=caps;
    PERFORM q.unit FROM pgagent_v30.run_budget q WHERE q.run_id=rid ORDER BY q.unit COLLATE "C" FOR UPDATE OF q;
    FOR j IN 1..3 LOOP
        SELECT q.* INTO acct FROM pgagent_v30.run_budget q WHERE (q.run_id,q.unit)=(rid,units[j]);
        IF FOUND THEN
            acct_count:=acct_count+1;
            IF acct.cap<>caps[j] THEN RETURN QUERY SELECT 'rejected'::text,'BAD_BUDGET'::text,NULL::bytea; RETURN; END IF;
            free[j]:=acct.cap-acct.held-acct.used;
        END IF;
    END LOOP;
    IF acct_count NOT IN (0,3) OR NOT pgagent_v30.k14_balanced(rid) THEN
        RETURN QUERY SELECT 'rejected'::text,'BAD_BUDGET'::text,NULL::bytea; RETURN;
    END IF;
    -- K1.3 Started projections are frozen without a business budget row.
    snap_steps:=CASE WHEN fact_kind=0 THEN CASE WHEN model=model_normal THEN 8 ELSE 0 END ELSE free[1] END;
    snap_tokens:=CASE WHEN fact_kind=0 THEN CASE WHEN model=model_normal THEN 4096 ELSE 0 END ELSE free[2] END;
    deadline_ms:=floor(extract(epoch FROM r.deadline)*1000);
    SELECT count(*)::integer INTO offer_count FROM pgagent_v30.offer q WHERE (q.run_id,q.point_no)=(rid,pno);
    IF offer_count NOT BETWEEN 1 AND 64 THEN
        RETURN QUERY SELECT 'rejected'::text,'BAD_OFFER'::text,NULL::bytea; RETURN;
    END IF;
    FOR off IN SELECT q.* FROM pgagent_v30.offer q WHERE (q.run_id,q.point_no)=(rid,pno) ORDER BY q.offer_id LOOP
        IF octet_length(off.offer_frame) NOT BETWEEN 10 AND 9000 THEN
            RETURN QUERY SELECT 'rejected'::text,'BAD_SEAL'::text,NULL::bytea; RETURN;
        END IF;
        tag:=get_byte(off.offer_frame,9);
        min_steps:=CASE WHEN tag=5 THEN 0 ELSE 1 END;
        n:=0; members:=ARRAY[]::bytea[];
        IF substring(off.offer_frame FROM 1 FOR 5)='\x4b31334f01'::bytea THEN
            args:=0;
            IF tag<>0 OR fact_kind<>0 OR model<>model_normal THEN
                RETURN QUERY SELECT 'rejected'::text,'BAD_SEAL'::text,NULL::bytea; RETURN;
            END IF;
            expected:='\x4b31334f01'::bytea||substring(int8send(off.offer_id) FROM 5)||'\x0000'::bytea||int4send(1)
              ||int8send(1024::bigint)||model||input_sha||int8send(deadline_ms)||'\x0100'::bytea;
        ELSE
            args:=CASE WHEN tag=0 THEN 2 WHEN tag=5 THEN 0 ELSE f.fact_seq END;
            IF NOT ((tag=1 AND fact_kind=1) OR (tag IN (0,2) AND fact_kind=3) OR tag=5) THEN
                RETURN QUERY SELECT 'rejected'::text,'BAD_SEAL'::text,NULL::bytea; RETURN;
            END IF;
            FOR member IN SELECT m.* FROM pgagent_v30.batch_member m WHERE (m.run_id,m.point_no,m.offer_id)=(rid,pno,off.offer_id)
              ORDER BY m.ordinal LOOP
                n:=n+1;
                IF tag<>1 OR member.ordinal<>n OR (mask & (1 << (member.slot-3)))=0
                  OR member.target_digest<>(CASE WHEN member.slot=3 THEN tool_a ELSE tool_b END)
                  OR member.target_digest<>substring(deploy.leaves FROM 1+(member.slot-1)*32 FOR 32) THEN
                    RETURN QUERY SELECT 'rejected'::text,'BAD_SEAL'::text,NULL::bytea; RETURN;
                END IF;
                members:=array_append(members,int4send(n)||set_byte('\x00'::bytea,0,member.slot)||member.target_digest
                    ||int4send(octet_length(member.argument))||member.argument||int8send(1::bigint)||int8send(0::bigint)||int8send(1::bigint));
            END LOOP;
            IF tag=1 AND n=0 THEN RETURN QUERY SELECT 'rejected'::text,'BAD_SEAL'::text,NULL::bytea; RETURN; END IF;
            expected:='\x4b31344f01'::bytea||substring(int8send(off.offer_id) FROM 5)||set_byte('\x00'::bytea,0,tag)
              ||int8send(deadline_ms)||'\x0100'::bytea||sha256(f.private_frame)||substring(int8send(args) FROM 5)
              ||int4send(n)||coalesce((SELECT string_agg(t.v,''::bytea ORDER BY t.i) FROM unnest(members) WITH ORDINALITY AS t(v,i)),''::bytea);
        END IF;
        IF expected<>off.offer_frame OR (n=0 AND EXISTS (SELECT FROM pgagent_v30.batch_member m
             WHERE (m.run_id,m.point_no,m.offer_id)=(rid,pno,off.offer_id))) THEN
            RETURN QUERY SELECT 'rejected'::text,'BAD_SEAL'::text,NULL::bytea; RETURN;
        END IF;
        action:=CASE WHEN tag=5 THEN '\x8105'::bytea ELSE '\x82'::bytea||pgagent_v30.k13_head(0,tag)
            ||pgagent_v30.k13_head(0,args) END;
        choices:=choices||'\x83'::bytea||pgagent_v30.k13_head(0,off.offer_id)||action||pgagent_v30.k13_head(0,min_steps);
        offers:=offers||off.offer_frame;
        IF off.offer_id=selected THEN
            family:=tag; pick:=off.offer_frame;
            body:=CASE WHEN tag=0 AND fact_kind=0 THEN ARRAY[pick] ELSE members END;
        END IF;
    END LOOP;
    IF pick IS NULL THEN RETURN QUERY SELECT 'rejected'::text,'BAD_OFFER'::text,NULL::bytea; RETURN; END IF;
    offer_sha:=sha256('\x4b31334c01'::bytea||int4send(offer_count)||offers);
    FOR ev IN SELECT e.* FROM pgagent_v30.evaluation e WHERE (e.run_id,e.point_no)=(rid,pno) ORDER BY e.try_no LOOP
        seen_tries:=seen_tries+1;
        IF ev.try_no<>seen_tries OR ev.charge_frame<>pgagent_v30.k13_charge(
           sha256('\x4b31334401'::bytea||runner_profile||model),seen_tries,bound,offer_sha) THEN
            RETURN QUERY SELECT 'rejected'::text,'BAD_SEAL'::text,NULL::bytea; RETURN;
        END IF;
    END LOOP;
    IF seen_tries<>attempt THEN RETURN QUERY SELECT 'rejected'::text,'BAD_SEAL'::text,NULL::bytea; RETURN; END IF;
    frame_prefix:='\xb6000101'::bytea||pgagent_v30.k13_blob(3,convert_to(pgagent_v30.k13_lineage(),'UTF8'))
        ||'\x02'::bytea||pgagent_v30.k13_blob(3,convert_to(sess.principal_id::text,'UTF8'))
        ||'\x03'::bytea||pgagent_v30.k13_blob(3,convert_to(sess.workspace_id::text,'UTF8'))
        ||'\x04'::bytea||pgagent_v30.k13_blob(3,convert_to(sid::text,'UTF8'))
        ||'\x05'::bytea||pgagent_v30.k13_blob(3,convert_to(rid::text,'UTF8'))
        ||'\x06'::bytea||pgagent_v30.k13_head(0,pno)||'\x07'::bytea||pgagent_v30.k13_head(0,rev)
        ||'\x085820'::bytea||graph||'\x095820'::bytea||policy
        ||'\x0a5820'::bytea||sha256(convert_to('pgagent:v30:policy-state:opaque:v1','UTF8'))
        ||'\x0b5820'::bytea||sha256(r.state_frame)||'\x0c5820'::bytea||fact_body||'\x0d'::bytea||candidate
        ||'\x0e5820'::bytea||offer_sha||'\x0f5820'::bytea||input_sha||'\x10'::bytea||pgagent_v30.k13_head(0,deadline_ms);
    IF frame_prefix IS NULL OR substring(d.snapshot_frame FROM 1 FOR octet_length(frame_prefix))<>frame_prefix THEN
        RETURN QUERY SELECT 'rejected'::text,'BAD_SEAL'::text,NULL::bytea; RETURN;
    END IF;
    -- Real native refusal is not caught or translated into business success.
    IF pgagent_native.check_offer(d.snapshot_frame,bound,selected,family) IS DISTINCT FROM 1 THEN
        RAISE EXCEPTION USING ERRCODE='22023', MESSAGE='K14_NATIVE_NO_MATCH';
    END IF;
    -- Native verifies the full grammar and selected family. Also check the exact
    -- local argument, minimum-step and order projection independently of the native verdict.
    frame_tail:='\x138184'::bytea||pgagent_v30.k13_head(0,fact_kind)||pgagent_v30.k13_head(0,f.fact_seq)||'\x60f414'::bytea
        ||pgagent_v30.k13_head(4,offer_count)||choices||'\x15'::bytea||pgagent_v30.k13_blob(2,r.state_frame);
    n:=octet_length(d.snapshot_frame)-octet_length(frame_prefix)-octet_length(frame_tail);
    IF n<=37 OR n>64 THEN RETURN QUERY SELECT 'rejected'::text,'BAD_SEAL'::text,NULL::bytea; RETURN; END IF;
    budget_wire:=substring(d.snapshot_frame FROM 1+octet_length(frame_prefix) FOR n);
    left_wire:=substring(budget_wire FROM 38+octet_length(pgagent_v30.k13_head(0,snap_steps)||pgagent_v30.k13_head(0,snap_tokens)));
    left_ms:=pgagent_v30.k14_time(left_wire);
    expected:='\x115820'::bytea||sha256('\x4b31334201'::bytea||int4send(snap_steps::integer)||int8send(snap_tokens)||int8send(left_ms)||model)
        ||'\x1283'::bytea||pgagent_v30.k13_head(0,snap_steps)||pgagent_v30.k13_head(0,snap_tokens)||left_wire;
    IF left_ms IS NULL OR left_ms=0 OR left_ms>3600000 OR expected<>budget_wire
       OR frame_prefix||budget_wire||frame_tail<>d.snapshot_frame THEN
        RETURN QUERY SELECT 'rejected'::text,'BAD_SEAL'::text,NULL::bytea; RETURN;
    END IF;
    IF family=2 THEN
        RETURN QUERY SELECT 'rejected'::text,CASE WHEN spec.review_required THEN 'REVIEW_REQUIRED' ELSE 'PUBLISH_DISABLED' END,NULL::bytea; RETURN;
    END IF;
    IF family=0 AND fact_kind<>0 THEN
        RETURN QUERY SELECT 'rejected'::text,'REVIEW_NOT_ENABLED'::text,NULL::bytea; RETURN;
    END IF;
    n:=cardinality(body);
    IF EXISTS (SELECT FROM pgagent_v30.effect e WHERE e.run_id=rid AND e.state NOT IN ('settled','abandoned_not_sent'))
       OR EXISTS (SELECT FROM pgagent_v30.budget_hold h WHERE h.run_id=rid AND h.purpose='member' AND h.held>0) THEN
        RETURN QUERY SELECT 'rejected'::text,'ACTIVE_RESERVATION'::text,NULL::bytea; RETURN;
    END IF;
    cost:=CASE WHEN family=0 THEN ARRAY[1,1024,0] WHEN family=1 THEN ARRAY[1,0,1] ELSE ARRAY[0,0,0] END::bigint[];
    FOR j IN 1..3 LOOP
        need[j]:=n*cost[j];
        FOREACH purpose_name IN ARRAY ARRAY['closing','review'] LOOP
            special:=CASE WHEN purpose_name='closing' THEN closing ELSE review END;
            SELECT h.* INTO held_row FROM pgagent_v30.budget_hold h WHERE (h.run_id,h.purpose,h.unit)=(rid,purpose_name,units[j]);
            IF FOUND THEN
                IF held_row.reserved<>special[j] OR held_row.held<>held_row.reserved THEN
                    RETURN QUERY SELECT 'rejected'::text,'BAD_BUDGET'::text,NULL::bytea; RETURN;
                END IF;
            ELSIF family<>5 THEN
                need[j]:=need[j]+special[j];
            END IF;
        END LOOP;
        IF need[j]>free[j] THEN RETURN QUERY SELECT 'rejected'::text,'BUDGET_EXCEEDED'::text,NULL::bytea; RETURN; END IF;
    END LOOP;
    stamp:=clock_timestamp();
    IF stamp>=r.deadline THEN RETURN QUERY SELECT 'rejected'::text,'DEADLINE'::text,NULL::bytea; RETURN; END IF;

    -- No product writes above this line, except an authorized transport-only replay alias.
    IF family=5 THEN
        FOR held_row IN UPDATE pgagent_v30.budget_hold h SET released=h.reserved,held=0
            WHERE h.run_id=rid AND h.purpose IN ('closing','review') AND h.held>0 RETURNING h.* LOOP
            UPDATE pgagent_v30.run_budget q SET held=q.held-held_row.reserved,released=q.released+held_row.reserved
                WHERE (q.run_id,q.unit)=(rid,held_row.unit);
        END LOOP;
    ELSE
        FOR j IN 1..3 LOOP
            IF acct_count=0 THEN INSERT INTO pgagent_v30.run_budget (run_id,unit,cap) VALUES (rid,units[j],caps[j]); END IF;
            UPDATE pgagent_v30.run_budget q SET reserved=q.reserved+need[j],held=q.held+need[j]
                WHERE (q.run_id,q.unit)=(rid,units[j]);
            FOREACH purpose_name IN ARRAY ARRAY['closing','review'] LOOP
                special:=CASE WHEN purpose_name='closing' THEN closing ELSE review END;
                IF special[j]>0 THEN
                    INSERT INTO pgagent_v30.budget_hold (run_id,purpose,unit,reserved,held)
                        VALUES (rid,purpose_name,units[j],special[j],special[j])
                    ON CONFLICT ON CONSTRAINT budget_hold_identity DO NOTHING;
                END IF;
            END LOOP;
        END LOOP;
        FOR k IN 1..n LOOP
            eid:=gen_random_uuid(); effects:=effects||uuid_send(eid);
            INSERT INTO pgagent_v30.effect VALUES (eid,rid,pno,k,'ready',
                '\x4b31345101'::bytea||bound||sha256(pick)||set_byte('\x00'::bytea,0,family)||int4send(k)
                 ||int4send(octet_length(body[k]))||body[k],
                '\x4b31344801'::bytea||int8send(cost[1])||int8send(cost[2])||int8send(cost[3]),stamp);
            FOR j IN 1..3 LOOP
                IF cost[j]>0 THEN INSERT INTO pgagent_v30.budget_hold (run_id,purpose,point_no,ordinal,unit,reserved,held)
                    VALUES (rid,'member',pno,k,units[j],cost[j],cost[j]); END IF;
            END LOOP;
        END LOOP;
    END IF;
    IF NOT pgagent_v30.k14_balanced(rid) THEN RAISE EXCEPTION USING ERRCODE='55000', MESSAGE='K14_BUDGET_INCONSISTENT'; END IF;
    out_bytes:='\x4b31345201'::bytea||CASE WHEN family=5 THEN '\x02'::bytea ELSE '\x01'::bytea END||bound||int4send(n)||effects;
    fact_frame:='\x4b31344101'::bytea||int4send(octet_length(request_bytes))||request_bytes||out_bytes;
    UPDATE pgagent_v30.decision q SET status='consumed',accepted_try=attempt,accepted_offer=selected
        WHERE (q.run_id,q.point_no)=(rid,pno);
    UPDATE pgagent_v30.runs q SET state_frame=st,revision=q.revision+1,fact_hi=q.fact_hi+1,
        stage=CASE WHEN family=5 THEN 'failed' ELSE 'executing' END WHERE q.run_id=rid RETURNING q.fact_hi INTO STRICT seq;
    INSERT INTO pgagent_v30.run_fact VALUES (rid,seq,
        encode(substring(sha256('\x4b31344601'::bytea||uuid_send(rid)||int8send(pno)) FROM 1 FOR 16),'hex')::uuid,'accepted',fact_frame);
    INSERT INTO pgagent_v30.accept_once VALUES (rid,pno,seq,request_bytes,out_bytes);
    INSERT INTO pgagent_v30.command_request VALUES (sess.principal_id,sid,rk,'accept',request_bytes,sha256(request_bytes),out_bytes);
    RETURN QUERY SELECT 'accepted'::text,NULL::text,out_bytes;
END
$fn$;

REVOKE ALL ON FUNCTION pgagent_v30.k14_balanced(uuid), pgagent_v30.k14_time(bytea),
    pgagent_v30.accept_v1(uuid,bigint,integer,bigint,bytea,bytea,bigint,bytea,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pgagent_v30.accept_v1(uuid,bigint,integer,bigint,bytea,bytea,bigint,bytea,text)
    TO pgagent_v30_evaluation;
RESET ROLE;
