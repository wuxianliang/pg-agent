#!/usr/bin/env python3
"""K1.3 live claim, independent canonical-frame oracle, normal native runner."""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
from uuid import UUID

sys.path.insert(0,str(Path(__file__).resolve().parent))
import test_start_pin as k12
import test_schema_writer as k11
import test_engine_admission as engine

ROOT=k11.ROOT
sys.path.insert(0,str(ROOT/'v30/contracts/tools'))
import refcodec as ref

SQL=ROOT/'v30/pg/migrations/0003_k1_claim.sql'
CLAIM=ROOT/'v30/kernel/claim'
GOLD=ROOT/'v30/contracts/golden/snapshot/v1'
DISPATCH=ROOT/'v30/host/claim/dispatch.rs'
PROFILE=ROOT/'v30/contracts/runner/profile.json'
NOT_RUN=['accept','model_calls','effect_scheduling','k2_owner_recovery','host_hard_realtime']


def require(ok, code):
    k11.require(ok,code)


def h(x):
    return hashlib.sha256(x).digest()


def si(n, width):
    return int(n).to_bytes(width,'big')


def frame_sources(lineage, principal, workspace, session, run, point, revision, graph, policy,
                  fact_seq, producer, private_frame, input_sha, deadline, left, model, enabled):
    steps,tokens=(8,4096) if enabled else (0,0)
    local=h(UUID(run).bytes+si(point,8))[0]
    has_offer=enabled and left>0
    offer=(b'K13O\x01'+si(local,4)+b'\x00\x00'+si(1,4)+si(1024,8)+model+input_sha+si(deadline,8)+b'\x01\x00') if has_offer else b''
    # The oracle uses the existing independent writer, never production SQL CBOR.
    w=ref.Writer(); w.blob('started','text'); w.arg(2,len(private_frame)); w.append(private_frame)
    fact=h(b'K13F\x01'+si(fact_seq,8)+UUID(producer).bytes+bytes(w.data))
    fields={0:1,1:lineage,2:principal,3:workspace,4:session,5:run,6:point,7:revision,
            8:graph,9:policy,10:h(b'pgagent:v30:policy-state:opaque:v1'),12:fact,13:None,
            14:h(b'K13L\x01'+si(int(has_offer),4)+offer),15:input_sha,16:deadline,
            17:h(b'K13B\x01'+si(steps,4)+si(tokens,8)+si(left,8)+model),18:[steps,tokens,left],
            19:[[0,1,'',False]],20:[[local,[0,0],1]] if has_offer else [],21:b''}
    return fields,offer


def golden():
    rows={}
    for name,enabled in [('started-ask',True),('started-empty',False),('started-near-deadline',True)]:
        vector=json.loads((GOLD/(name+'.json')).read_bytes())
        q=vector['sources']
        fields,offer=frame_sources(q['lineage'],q['principal'],q['workspace'],q['session'],q['run'],q['point'],q['revision'],
                                  bytes.fromhex(q['graph']),bytes.fromhex(q['policy']),q['fact_seq'],q['producer'],
                                  bytes.fromhex(q['private_frame']),bytes.fromhex(q['input_sha']),q['deadline'],q['left'],
                                  bytes.fromhex(q['model']),enabled)
        s=ref.seal(fields)
        require((s.canonical.hex(),s.binding.hex(),offer.hex())==(vector['frame_hex'],vector['binding_hex'],vector['offer_hex']),
                'FIXED_GOLDEN:' + name)
        rows[name]=s.binding.hex()
    return rows


def claim(db,c,rid,key,pno=1,*,label='',expected=None):
    require(key.isascii() and key.replace('-','').isalnum(),'TEST_CLAIM_KEY_INVALID')
    return db.sql(c,f"SELECT status,code,encode(result_frame,'hex') FROM pgagent_v30.claim_decision_v1('{rid}',{pno},'{key}')",
                  label=label,expected=expected)


def reading(db,a,n):
    run=k12.sid(n)
    return {t:db.sql(a,f'SELECT to_jsonb(t)::text FROM pgagent_v30.{t} t WHERE '+
          (f"session_id='{run}'" if t in ('sessions','runs','command_request') else
           f"run_id IN (SELECT run_id FROM pgagent_v30.runs WHERE session_id='{run}')")+' ORDER BY 1')
            for t in ('sessions','runs','command_request','decision','offer','evaluation','run_fact','input_snapshot','effect')}


def decode_reply(reply,status):
    require(len(reply)==1 and reply[0][0]==status and reply[0][1] is None,'CLAIM_REPLY:'+status)
    b=bytes.fromhex(reply[0][2]); require(b[:5]==b'K13R\x01' and b[5] in (1,2) and len(b)>38,'CLAIM_RESULT_FRAME')
    return b


def verify_frozen(db,a,rid,first,low,high,enabled):
    bounds=lambda v: low<=v<=high
    row=db.sql(a,f"""SELECT s.principal_id,s.workspace_id,s.session_id,r.run_id,d.point_no,d.revision,
      encode(g.artifact_digest,'hex'),encode(p.artifact_digest,'hex'),f.fact_seq,f.producer_id,encode(f.private_frame,'hex'),
      encode(i.input_digest,'hex'),floor(extract(epoch FROM r.deadline)*1000)::bigint,
      encode(m.artifact_digest,'hex'),encode(d.snapshot_frame,'hex'),encode(d.binding,'hex'),r.state_frame::text
      FROM pgagent_v30.runs r JOIN pgagent_v30.sessions s USING (session_id)
      JOIN pgagent_v30.decision d USING (run_id)
      JOIN pgagent_v30.run_fact f ON f.run_id=r.run_id AND f.fact_seq=d.trigger_fact_seq
      JOIN pgagent_v30.run_pin g ON g.run_id=r.run_id AND g.consumer='agent' AND g.requirement='bundle'
      JOIN pgagent_v30.run_pin p ON p.run_id=r.run_id AND p.consumer='agent' AND p.requirement='policy'
      JOIN pgagent_v30.run_pin m ON m.run_id=r.run_id AND m.consumer='agent' AND m.requirement='model'
      JOIN pgagent_v30.input_snapshot i ON i.run_id=r.run_id AND i.consumer='agent' AND i.requirement='input'
      WHERE r.run_id='{rid}' AND d.point_no=1""")[0]
    logical=ref.inspect(first[38:]); left=logical[18][2]
    require(bounds(int(row[12])-left) and row[16]==r'\x','FROZEN_CLOCK_OR_INITIAL_STATE')
    lineage=db.scalar(a,"SELECT c.system_identifier::text || ':' || d.oid::text FROM pg_control_system() c CROSS JOIN pg_database d WHERE d.datname=current_database()")
    fields,offer=frame_sources(lineage,*row[:4],int(row[4]),int(row[5]),bytes.fromhex(row[6]),bytes.fromhex(row[7]),
                              int(row[8]),row[9],bytes.fromhex(row[10]),bytes.fromhex(row[11]),int(row[12]),left,bytes.fromhex(row[13]),enabled)
    sealed=ref.seal(fields)
    require(sealed.canonical==first[38:]==bytes.fromhex(row[14]) and sealed.binding==first[6:38]==bytes.fromhex(row[15]),
            'INDEPENDENT_CBOR_BINDING_MISMATCH')
    offers=db.sql(a,f"SELECT encode(offer_frame,'hex') FROM pgagent_v30.offer WHERE run_id='{rid}'")
    require(offers==([[offer.hex()]] if enabled and left>0 else []),'INDEPENDENT_OFFER_COMMITMENT')
    request=b'K13C\x01'+UUID(rid).bytes+si(int(row[4]),8)
    db.yes(a, f"SELECT request_frame=decode('{request.hex()}','hex') AND request_digest=decode('{h(request).hex()}','hex') "
           f"FROM pgagent_v30.command_request WHERE result_frame=decode('{first.hex()}','hex') AND operation='claim_decision'", 'INDEPENDENT_REQUEST_FRAME')
    return fields


def verify_charge(db,a,rid,receipt,num,fields):
    raw=PROFILE.read_bytes(); limits=json.loads(raw); debit,wall=limits['fuel'],limits['wall_ms']
    profile=h(b'K13D\x01'+h(raw)+bytes.fromhex(db.scalar(a,f"SELECT encode(artifact_digest,'hex') FROM pgagent_v30.run_pin WHERE run_id='{rid}' AND requirement='model'")))
    expected=[(b'K13E\x01'+bytes([i])+receipt[6:38]+profile+fields[14]+si(debit,8)+si(wall,4)+
               si((3-i)*debit,8)+si((2-i)*debit,8)).hex() for i in range(1,num+1)]
    got=[x[0] for x in db.sql(a,f"SELECT encode(charge_frame,'hex') FROM pgagent_v30.evaluation WHERE run_id='{rid}' ORDER BY try_no")]
    require(got==expected,'CHARGE_LEDGER_MISMATCH')


def env_for(root,args):
    return k11.pg_boot.dev_env(root)|{'PATH':f'{args.clang.parent}:{args.wasm_tools.parent}:/usr/bin:/bin:/usr/sbin:/sbin',
                                     'CARGO_NET_OFFLINE':'true','RUSTUP_AUTO_INSTALL':'0'}


def inputs(args):
    bundle,clang,sdk,leaves,pins=k12.inputs(args)
    tc=engine.toolchain(json.loads(k12.LOCK.read_bytes()),SimpleNamespace(rustc=args.rustc,deps=args.engine_deps,
         delivery=args.policy_delivery,current_delivery_sha256=None,historical_receipt=None))
    require(tc[0]==args.rustc and tc[1]==args.engine_deps and tc[3]==clang and tc[4]==sdk and
            tc[5]==args.wasm_tools.resolve(strict=True),'TOOLCHAIN_ROUTE')
    paths=[SQL,PROFILE,DISPATCH,Path(__file__),*(x for x in CLAIM.rglob('*') if x.is_file()),*(x for x in GOLD.rglob('*') if x.is_file())]
    pins['k13_sources']={p.relative_to(ROOT).as_posix():h(p.read_bytes()).hex() for p in sorted(paths)}
    return bundle,clang,sdk,leaves,pins,tc


def native_build(root,tc):
    target=root/'runner'
    drivers,_,env=engine.stage_build(target,tc,ROOT/'v30/contracts/wit/harness.wit',allow_fixture=False)
    rust,closure,externs,clang,_,_,_=tc
    output=target/'claim-dispatch'
    argv=[rust,'--edition=2024','-D','warnings','-C',f'linker={clang}','-L',f'dependency={closure}',
          f'--extern=k04_host={target/"libk04_host_normal.rlib"}',
          *(f'--extern={k}={v}' for k,v in externs.items()),DISPATCH,'-o',output]
    p=subprocess.run(argv,cwd=target,env=env,capture_output=True,timeout=140)
    k12.file_exclusive(target/'dispatch-build.log',p.stdout+p.stderr)
    require(p.returncode==0,'DISPATCH_BUILD_FAILED')
    return output,drivers['normal'],env


def native_case(db, r, n, receipt, status, want, abi, dispatch, normal, env, *, poison=False):
    row=db.sql(r,f"SELECT q.requirement,encode(q.artifact_digest,'hex'),encode(q.pin_frame,'hex') FROM pgagent_v30.run_pin q "
                  f"JOIN pgagent_v30.runs s USING(run_id) WHERE s.session_id='{k12.sid(n)}' AND q.requirement IN ('bundle','input','policy') ORDER BY 1")
    require([x[0] for x in row]==['bundle','input','policy'],'RUNNER_PIN_READ')
    # Everything touched by the actual invocation stays within the pinned workspace.
    aid=abi.workspace[n][0]; run_input=aid/'publications'/bytes.fromhex(row[1][2])[55:71].hex()/'input'/row[1][1]
    profile_id=bytes.fromhex(row[2][2])[6:22].hex()
    policy=aid/'profiles'/profile_id/row[2][1]
    if poison:
        run_input=aid/'wrong-input-fixture'
        k12.file_exclusive(run_input,b'independent altered input bytes')
    require(all(db.transactionStatus(c)==0 for c in db.connections),'CONNECTION_NOT_IDLE_BEFORE_RUNNER')
    packet={'delivery':status,'committed':True,'connection_released':True,'reply':receipt.hex(),
            'profile':str(PROFILE),'profile_sha':h(PROFILE.read_bytes()).hex(),'policy':str(policy),
            'policy_sha':row[2][1],'input':str(run_input),'input_sha':row[1][1],'pin_graph_sha':row[0][1]}
    raw=subprocess.check_output([dispatch],input=k11.encoded(packet).encode(),env=env,timeout=12)
    obj=json.loads(raw)
    require(obj['class']==want[0] and obj['code']==want[1],'NATIVE_DISPATCH:' + obj['class'] + ':' + str(obj['code']))
    if status=='accepted' and not poison:
        arg={'op':'frame','frame':receipt[38:].hex(),'expected':receipt[6:38].hex()}
        normal_out=subprocess.check_output([normal,PROFILE,policy,row[2][1]],input=k11.encoded(arg).encode(),env=env,timeout=12)
        adm,res=map(json.loads,normal_out.splitlines()); require(adm['admitted'] and obj['call_started'] and res['call_started'], 'NORMAL_RUNNER_NOT_CALLED')
        require({k:obj[k] for k in ('class','code','selection')}=={k:res[k] for k in ('class','code','selection')},'NORMAL_SEMANTIC_MISMATCH')
        wrong=bytes([receipt[6]^1])+receipt[7:38]
        arg['expected']=wrong.hex()
        attacked=subprocess.check_output([normal,PROFILE,policy,row[2][1]],input=k11.encoded(arg).encode(),env=env,timeout=12)
        rejected=json.loads(attacked.splitlines()[-1])
        require(rejected['class']=='refusal' and rejected['code']=='BINDING_MISMATCH' and not rejected['call_started'],
                'NATIVE_EXPECTED_BINDING_IGNORED')
        replacement=packet | {'input':str(policy),'input_sha':row[2][1]}
        substituted=json.loads(subprocess.check_output([dispatch],input=k11.encoded(replacement).encode(),env=env,timeout=12))
        require(substituted=={'class':'refusal','code':'INPUT_REFERENCE_MISMATCH','call_started':False},
                'NATIVE_SUBSTITUTED_INPUT_REFERENCE_ACCEPTED')
        if want[0]=='selection':
            v=obj['selection']; actual=db.scalar(r,f"SELECT q.offer_id::text FROM pgagent_v30.offer q JOIN pgagent_v30.runs s USING(run_id) WHERE s.session_id='{k12.sid(n)}'")
            require(v['binding']==receipt[6:38].hex() and v['point_no']=='1' and v['revision']=='1'
                    and str(v['offer_id'])==actual, 'POINT_ECHO_OR_OFFER')
    else:
        require(not obj['call_started'],'UNISSUED_CALL_STARTED')
    return {k:v for k,v in obj.items() if k in ('class','code','call_started')}


def one(args,root):
    bundle,clang,sdk,leaves,pins,tc=inputs(args)
    offline=k11.witness(root,root.with_name(root.name+'-denied'))
    require(offline=={'inet_denials':8,'private_unix':True,'outside_unix_denied':True},'OFFLINE_BOUNDARY')
    vectors=golden()
    tools=k12.compile_tools(root,bundle,clang,sdk)
    dispatch,normal,env=native_build(root,tc)
    pg=root/'pg'; pg.mkdir(mode=0o700)
    checks={}
    with k11.cluster(pg,bundle,args.native_install) as (db,a,_):
        db.sql(a,'CREATE EXTENSION pgagent_blood')
        for path in (k11.MIGRATION,k12.SQL,SQL): db.sql(a,'BEGIN;\n'+path.read_text()+'\nCOMMIT',label=path.name)
        cmd_pw=db.create_login(a,'k12_host',k11.GROUPS['command'])
        ev_pw=db.create_login(a,'k13_eval',k11.GROUPS['evaluation'])
        ro_pw=db.create_login(a,'k13_read',k11.GROUPS['readonly'])
        # Provision phases separated from command/claim. K1.2 authentic native ingress is unchanged.
        abi=k12.Gate(db,a,root,tools,leaves); k12.file_exclusive(root/'k12_host.pw',cmd_pw.encode())
        empty_root=root/'e'; empty_root.mkdir(mode=0o700)
        empty=k12.Gate(db,a,empty_root,tools,[leaves[0],(CLAIM/'model-disabled.v1').read_bytes(),*leaves[2:]])
        k12.file_exclusive(empty_root/'k12_host.pw',cmd_pw.encode())
        starts={}
        for n in range(1,10):
            g=empty if n==2 else abi
            g.provision(n,'k12_host')
            if n!=7:
                db.sql(a,f"INSERT INTO pgagent_v30.session_binding SELECT '{k12.sid(n)}','{k12.sid(100+n)}',oid,rolname,true FROM pg_roles WHERE rolname='k13_eval'")
            f=g.input(f'p{n}',b'claim fixture with no model dispatch')
            starts[n]=g.once(n,'start',payload=f)['run_id']
        ev=db.connect('postgres','k13_eval',ev_pw); ro=db.connect('postgres','k13_read',ro_pw)
        require(all(db.scalar(a,f"SELECT count(*)::text FROM pgagent_v30.evaluation e WHERE e.run_id='{rid}'")=='0' for rid in starts.values()),'K12_PRECLAIM_EVALUATION')
        first_run=starts[1]
        def now_ms(): return int(db.scalar(a,'SELECT floor(extract(epoch FROM clock_timestamp())*1000)::bigint::text'))
        before_ms=now_ms(); first=decode_reply(claim(db,ev,first_run,'claim1'),'accepted'); after_ms=now_ms()
        fields=verify_frozen(db,a,first_run,first,before_ms,after_ms,True)
        verify_charge(db,a,first_run,first,1,fields)
        require(db.transactionStatus(ev)==0,'FIRST_CLAIM_NOT_IDLE'); db.connections.remove(ev); db.finish(ev)
        checks['issued_normal']=native_case(db,a,1,first,'accepted',('selection',None),abi,dispatch,normal,env)
        ev=db.connect('postgres','k13_eval',ev_pw)
        before=reading(db,a,1)
        same=decode_reply(claim(db,ev,first_run,'claim1'),'replay'); require(first==same and before==reading(db,a,1),'REPLAY_DEBIT')
        require(db.transactionStatus(ev)==0,'REPLAY_NOT_IDLE'); db.connections.remove(ev); db.finish(ev)
        checks['replay_does_not_dispatch']=native_case(db,a,1,same,'replay',('refusal','NOT_ISSUED'),abi,dispatch,normal,env)
        ev=db.connect('postgres','k13_eval',ev_pw)
        second=decode_reply(claim(db,ev,first_run,'claim2'),'accepted')
        require(first[5]==1 and second[5]==2 and first[6:]==second[6:],'SECOND_TRY_REBUILT_FRAME')
        verify_charge(db,a,first_run,second,2,fields)
        require(db.transactionStatus(ev)==0,'SECOND_CLAIM_NOT_IDLE'); db.connections.remove(ev); db.finish(ev)
        checks['new_try_same_snapshot']=native_case(db,a,1,second,'accepted',('selection',None),abi,dispatch,normal,env)
        ev=db.connect('postgres','k13_eval',ev_pw)
        before=reading(db,a,1)
        require(claim(db,ev,first_run,'claim3')==[['rejected','TRY_LIMIT',None]] and before==reading(db,a,1),'THIRD_TRY_WROTE')
        require(claim(db,ev,first_run,'start')==[['conflict','CONFLICT',None]] and before==reading(db,a,1),'KEY_CONFLICT_WROTE')
        require(claim(db,ev,first_run,'wrong-point',2)==[['rejected','POINT_NOT_FOUND',None]] and before==reading(db,a,1),'WRONG_POINT_WROTE')
        require(db.sql(a,"SELECT to_regprocedure('pgagent_v30.accept_v1(uuid,bigint,integer,bigint,bytea,bytea,bigint,bytea,text)') IS NULL")==[['t']], 'K14_OPENED_EARLY')
        checks['third_try_and_conflict_and_wrong_point']=True
        db.sql(a,f"UPDATE pgagent_v30.decision SET binding=sha256('poison'::bytea) WHERE run_id='{first_run}'")
        before=reading(db,a,1)
        require(claim(db,ev,first_run,'claim1')==[['rejected','FROZEN_STATE_INCONSISTENT',None]] and before==reading(db,a,1),'CORRUPT_BINDING_REPAIRED')
        db.sql(a,f"UPDATE pgagent_v30.decision SET binding=decode('{first[6:38].hex()}','hex') WHERE run_id='{first_run}'")
        checks['bad_binding_rejected_without_repair']=True
        db.sql(a,f"UPDATE pgagent_v30.decision SET current_try=1 WHERE run_id='{first_run}'")
        before=reading(db,a,1)
        require(claim(db,ev,first_run,'claim1')==[['rejected','CLAIM_LEDGER_INCONSISTENT',None]] and before==reading(db,a,1),'WRONG_TRY_REPAIRED')
        db.sql(a,f"UPDATE pgagent_v30.decision SET current_try=2 WHERE run_id='{first_run}'")
        db.sql(a,f"UPDATE pgagent_v30.offer SET offer_id=offer_id+1 WHERE run_id='{first_run}'")
        before=reading(db,a,1)
        require(claim(db,ev,first_run,'claim1')==[['rejected','FROZEN_STATE_INCONSISTENT',None]] and before==reading(db,a,1),'MOVED_OFFER_ID_ACCEPTED')
        db.sql(a,f"UPDATE pgagent_v30.offer SET offer_id=offer_id-1 WHERE run_id='{first_run}'")
        checks['wrong_try_and_offer_identity_rejected']=True

        before_ms=now_ms(); no=decode_reply(claim(db,ev,starts[2],'nochoice'),'accepted'); after_ms=now_ms()
        ef=verify_frozen(db,a,starts[2],no,before_ms,after_ms,False); verify_charge(db,a,starts[2],no,1,ef)
        require(db.transactionStatus(ev)==0,'EMPTY_CLAIM_NOT_IDLE'); db.connections.remove(ev); db.finish(ev)
        checks['valid_empty_offers_no_choice']=native_case(db,a,2,no,'accepted',('fault','no-choice'),empty,dispatch,normal,env)
        ev=db.connect('postgres','k13_eval',ev_pw)
        db.sql(a,f"UPDATE pgagent_v30.runs SET deadline=clock_timestamp()-interval '1 second' WHERE run_id='{starts[3]}'")
        db.sql(a,f"UPDATE pgagent_v30.decision SET status='consumed' WHERE run_id='{starts[4]}'")
        for n,code in ((3,'DEADLINE'),(4,'POINT_NOT_OPEN'),(7,'UNAVAILABLE')):
            snapshot=reading(db,a,n); require(claim(db,ev,starts[n],'refuse')==[['rejected',code,None]] and snapshot==reading(db,a,n),'REJECTION_WROTE:'+code)
        claim(db,ro,starts[7],'readonly',label='readonly.claim',expected='42501')
        checks['deadline_consumed_unbound_and_readonly']=True
        unknown_root=root/'u'; unknown_root.mkdir(mode=0o700)
        unknown=k12.Gate(db,a,unknown_root,tools,[leaves[0],b'unregistered synthetic model profile',*leaves[2:]])
        k12.file_exclusive(unknown_root/'k12_host.pw',cmd_pw.encode())
        unknown.provision(10,'k12_host')
        db.sql(a,f"INSERT INTO pgagent_v30.session_binding SELECT '{k12.sid(10)}','{k12.sid(110)}',oid,rolname,true FROM pg_roles WHERE rolname='k13_eval'")
        other=unknown.once(10,'start',payload=unknown.input('payload',b'unknown future profile worked only at start'))['run_id']
        untouched=reading(db,a,10)
        require(claim(db,ev,other,'unknown-profile')==[['rejected','PROFILE_UNAUTHORIZED',None]] and
                reading(db,a,10)==untouched,'UNAUTHORIZED_PROFILE_WROTE')
        checks['unknown_deployment_does_not_become_no_choice']=True

        # Interrupt after a real COMMIT: same-key replay is historical, new key may debit only once more.
        crash=decode_reply(claim(db,ev,starts[5],'commit-before-interrupt'),'accepted')
        require(db.transactionStatus(ev)==0,'CRASH_PROBE_NOT_IDLE'); db.connections.remove(ev); db.finish(ev)
        ev=db.connect('postgres','k13_eval',ev_pw)
        require(decode_reply(claim(db,ev,starts[5],'commit-before-interrupt'),'replay')==crash,'CRASH_REPLAY_CHANGED')
        again=decode_reply(claim(db,ev,starts[5],'recover-new-key'),'accepted')
        require(again[5]==2 and again[6:]==crash[6:],'CRASH_RECOVERY_REBUILT')
        verify_charge(db,a,starts[5],again,2,ref.inspect(again[38:]))
        require(db.transactionStatus(ev)==0,'RECOVERED_NOT_IDLE'); db.connections.remove(ev); db.finish(ev)
        checks['private_input_mismatch_blocks_issued_call']=native_case(db,a,5,again,'accepted',('refusal','ARTIFACT_BLOCKED'),abi,dispatch,normal,env,poison=True)
        ev=db.connect('postgres','k13_eval',ev_pw)
        require(claim(db,ev,starts[5],'no-refund')==[['rejected','TRY_LIMIT',None]],'REFUNDED_ABORTED_TRY')
        checks['committed_then_process_exit_no_refund']=True

        # Failure at COMMIT: prove the trigger saw the exact inserted claim/charge before abort.
        db.sql(a,"""CREATE FUNCTION pgagent_v30.k13_test_abort() RETURNS trigger LANGUAGE plpgsql
              SET search_path=pg_catalog,pg_temp AS $f$
              BEGIN
                IF NOT EXISTS (SELECT 1 FROM pgagent_v30.decision d JOIN pgagent_v30.evaluation e
                    ON (d.run_id,d.point_no,d.current_try)=(e.run_id,e.point_no,e.try_no)
                    WHERE d.run_id=encode(substring(NEW.request_frame FROM 6 FOR 16),'hex')::uuid
                    AND d.binding IS NOT NULL AND d.snapshot_frame IS NOT NULL) THEN
                    RAISE EXCEPTION USING ERRCODE='P1302', MESSAGE='fixture did not reach write boundary';
                END IF;
                RAISE EXCEPTION USING ERRCODE='P1301', MESSAGE='fixture late failure';
              END $f$;
              CREATE CONSTRAINT TRIGGER k13_test_abort AFTER INSERT ON pgagent_v30.command_request
              DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.request_key='late')
              EXECUTE FUNCTION pgagent_v30.k13_test_abort()""",label='late-abort-fixture')
        initial=reading(db,a,6); pid=db.backendPID(ev); db.sql(ev,'BEGIN'); decode_reply(claim(db,ev,starts[6],'late'),'accepted')
        require(reading(db,a,6)==initial,'UNCOMMITTED_CLAIM_VISIBLE')
        db.sql(ev,'COMMIT',label='late_failure.commit',expected='P1301')
        require(reading(db,a,6)==initial and db.backendPID(ev)==pid and db.transactionStatus(ev)==0,'PARTIAL_FREEZE_OR_DEBIT')
        db.sql(a,'DROP TRIGGER k13_test_abort ON pgagent_v30.command_request; DROP FUNCTION pgagent_v30.k13_test_abort()')
        recovered=decode_reply(claim(db,ev,starts[6],'late'),'accepted'); require(recovered[5]==1,'FAILED_TRY_CONSUMED_BUDGET')
        checks['late_rollback_and_same_backend_retry']=True

        def contenders(n, keys, *, expires=False):
            links=[db.connect('postgres','k13_eval',ev_pw) for _ in keys]
            beyond_ms=None
            if expires:
                db.sql(a,f"UPDATE pgagent_v30.runs SET deadline=clock_timestamp()+interval '1 second' WHERE run_id='{starts[n]}'")
                beyond_ms=int(db.scalar(a,f"SELECT ceil(extract(epoch FROM deadline)*1000)::bigint::text FROM pgagent_v30.runs WHERE run_id='{starts[n]}'"))
            db.sql(a,f"BEGIN; SELECT session_id FROM pgagent_v30.sessions WHERE session_id='{k12.sid(n)}' FOR UPDATE")
            with concurrent.futures.ThreadPoolExecutor(len(links)) as pool:
                fs=[pool.submit(claim,db,c,starts[n],key) for c,key in zip(links,keys,strict=True)]
                ready=False
                try:
                    deadline=time.monotonic()+3
                    while time.monotonic()<deadline:
                        blocked=int(db.scalar(ev,"SELECT count(*)::text FROM pg_stat_activity WHERE usename='k13_eval' AND wait_event_type='Lock'"))
                        ended=not expires or now_ms()>=beyond_ms
                        if blocked==len(links) and ended:
                            ready=True; break
                        time.sleep(0.015)
                finally:
                    db.sql(a,'COMMIT')
                answers=[f.result(timeout=10) for f in fs]
            require(ready,'CONTENDER_LOCK_OR_CLOCK_NOT_OBSERVED')
            return answers

        race=contenders(8,['same-race','same-race'])
        require(sorted(x[0][0] for x in race)==['accepted','replay'] and race[0][0][2]==race[1][0][2], 'SAME_KEY_COMPETITION')
        race2=contenders(8,['race-new-a','race-new-b'])
        require(sorted((x[0][0],x[0][1] or '') for x in race2)==[('accepted',''),('rejected','TRY_LIMIT')], 'DISTINCT_KEY_COMPETITION')
        require(db.scalar(a,f"SELECT count(*)::text FROM pgagent_v30.evaluation WHERE run_id='{starts[8]}'")=='2','COMPETITION_CHARGES')
        checks['real_two_connection_competition_no_duplicate_charge']=True
        require(contenders(9,['expired-on-lock'],expires=True)==[[['rejected','DEADLINE',None]]] and
                db.scalar(a,f"SELECT count(*)::text FROM pgagent_v30.evaluation WHERE run_id='{starts[9]}'")=='0', 'EXPIRED_WHILE_WAITING_WROTE')
        checks['expiry_rechecked_after_winning_lock']=True
        for t in ('effect','attempt','send_authorization','send_outcome','receipt','entry'):
            db.yes(a,f'SELECT NOT EXISTS (SELECT FROM pgagent_v30.{t})','OUT_OF_SCOPE_WRITE:' + t)
        states=db.states
    require(inputs(args)[4]==pins,'K13_INPUT_DRIFT')
    return {'pins':pins,'checks':checks,'golden':vectors,'sqlstates':states,'offline':offline,'owned_postmaster_stopped':True}


def main():
    os.umask(0o077)
    ap=argparse.ArgumentParser(description=__doc__)
    for name in ('pgembed-source','native-install','policy-delivery','clang','rustc','engine-deps','wasm-tools'):
        ap.add_argument('--'+name,required=True,type=Path)
    ap.add_argument('--child',type=Path,help=argparse.SUPPRESS)
    args=ap.parse_args()
    try:
        if args.child:
            signal.signal(signal.SIGTERM,k11.close_on_timeout)
            os.environ.update(env_for(args.child,args))
            print(k11.encoded(one(args,args.child)),end=''); return 0
        root=Path(tempfile.mkdtemp(prefix='pg30-k13-',dir=k11.TMP)); print(f'Private retained evidence: {root}',file=sys.stderr,flush=True)
        result=[]
        for n in (1,2):
            sub=root/f'r{n}'; sub.mkdir(mode=0o700); sub.with_name(sub.name+'-denied').mkdir(mode=0o700)
            profile=sub/'offline.sb'; profile.write_text(k11.offline_profile(sub),encoding='utf-8')
            argv=[k11.SANDBOX,'-f',profile,Path(sys.executable).resolve(),'-B',Path(__file__).resolve(),
                  '--pgembed-source',args.pgembed_source,'--native-install',args.native_install,
                  '--policy-delivery',args.policy_delivery,'--clang',args.clang,'--rustc',args.rustc,
                  '--engine-deps',args.engine_deps,'--wasm-tools',args.wasm_tools,'--child',sub]
            rc,raw=k11.run_child(argv,sub); require(rc==0,'ROUND_FAILED:'+str(n)); result.append(json.loads(raw))
        require(result[0]==result[1],'SEMANTIC_ROUND_DRIFT')
        print(k11.encoded({'status':'pass','schema':'v30-k1-3-claim-snapshot-v1','rounds':2,'observations':result[0],'not_run':NOT_RUN}),end=''); return 0
    except (k11.pg_boot.GateError,ValueError,KeyError,OSError,subprocess.SubprocessError) as e:
        print(k11.encoded({'status':'fail','schema':'v30-k1-3-claim-snapshot-v1','reason':str(e) if isinstance(e,ValueError) else type(e).__name__,'not_run':NOT_RUN}),end=''); return 2


if __name__=='__main__':
    raise SystemExit(main())
