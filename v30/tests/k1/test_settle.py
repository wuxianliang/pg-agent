#!/usr/bin/env python3
"""K1.6: real accumulated evidence, ordinal barrier, and private receipt recovery."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from uuid import UUID

import test_effect_boundary as k15

k14,k13,k12,k11=k15.k14,k15.k13,k15.k12,k15.k11
ROOT,require,h,si,lit,SCHEMA=k15.ROOT,k15.require,k15.h,k15.si,k15.lit,k15.SCHEMA
THIS=Path(__file__).resolve()
SQL=ROOT/'v30/pg/migrations/0006_k1_settle.sql'
PRODUCER=ROOT/'v30/host/settlement/main.c'
NAMES=('pgembed-source','native-install','policy-delivery','clang','rustc','engine-deps','wasm-tools','blood-kit')
NOT_RUN=['later_claim_mapping','continuous_loop','candidate_review_publish','real_provider','external_network',
         'real_owner_lifecycle','epoch_rotation','reclaim','send_window_sigkill','unknown_reconciliation','waiting_delegation_activation']


def build(args,root):
    bundle,clang,sdk,_,pins,tc=k13.inputs(args)
    clean=root/'owner'; clean.mkdir(mode=0o700)
    _,_,owner_sources=k15.build(clean,args.blood_kit,bundle,clang,sdk)
    k12.compile_tools(root,bundle,clang,sdk)
    dispatch_binary,normal_binary,_=k13.native_build(root,tc)
    flags=[clang,'-std=c17','-D_DARWIN_C_SOURCE','-Wall','-Wextra','-Werror','-Wno-deprecated-declarations',
           '-isysroot',sdk,'-mmacosx-version-min=26.0','-I',bundle/'include','-I',ROOT/'v30/host/cli','-I',ROOT/'v30/kernel/start']
    c_files=[PRODUCER,ROOT/'v30/host/cli/local_io.c',ROOT/'v30/kernel/start/start_contract.c']
    pinned_lib=bundle/'lib/libpq.5.dylib'
    env=k11.pg_boot.dev_env(root)
    for name,extra in [('settle',[]),('settle-gate',['-DK16_TEST_GATE'])]:
        result=subprocess.run([*flags,*extra,*c_files,pinned_lib,'-o',root/name],env=env,cwd=root,capture_output=True,timeout=50)
        k12.file_exclusive(root/(name+'.build.log'),result.stdout+result.stderr)
        require(result.returncode==0,'SETTLEMENT_COMPILE:'+name)
        out=subprocess.check_output(['/usr/bin/otool','-L',root/name],timeout=10,env=env).decode()
        links=[q.strip().split(' (compatibility version ',1)[0] for q in out.splitlines()[1:]]
        db_libs=[Path(d) for d in links if 'libpq' in d]
        require(len(db_libs)==1 and db_libs[0].is_absolute() and db_libs[0].resolve(strict=True)==pinned_lib
                and all(d.startswith(('/usr/lib/','/System/Library/')) or d==str(db_libs[0]) for d in links),'SETTLEMENT_LINK:'+name)
    files=[SQL,THIS,*c_files,ROOT/'v30/host/settlement/README.md']
    sources=owner_sources | {p.relative_to(ROOT).as_posix():h(p.read_bytes()).hex() for p in files}
    dispatch_path=dispatch_binary.relative_to(root).as_posix(); normal_path=normal_binary.relative_to(root).as_posix()
    executables=('build/cli','build/host','build/pair','build/drop','owner/agentd','owner/agentd-gate',dispatch_path,normal_path,
                 'settle','settle-gate')
    manifest={p:h((root/p).read_bytes()).hex() for p in executables}
    require(manifest['settle']!=manifest['settle-gate'],'FAULT_ARTIFACT_NOT_DISTINCT')
    k12.file_exclusive(root/'source-and-build.json',k11.encoded({'sources':sources,'artifacts':manifest,
                         'dispatch':dispatch_path,'normal_runner':normal_path,'prerequisites':pins}).encode())
    print('Built private, pinned Blood/C predecessors and settlement adapter.')


def decode_next(blob):
    require(blob[:5]==b'K16G\x01' and len(blob)>=17,'FOLLOWUP_HEADER')
    n=int.from_bytes(blob[13:17]); at=17; out=[]
    for i in range(1,n+1):
        ordinal=int.from_bytes(blob[at:at+4]); effect=blob[at+4:at+20]; rcpt=blob[at+20:at+52]; size=int.from_bytes(blob[at+52:at+56]); at+=56
        data=blob[at:at+size]; at+=size
        require(ordinal==i and len(data)==size and data[5:21]==effect,'FOLLOWUP_ORDINAL_IDENTITY')
        out.append((ordinal,effect,rcpt,data))
    require(at==len(blob),'FOLLOWUP_TRAILING_BYTES')
    return out


def one(args,root,built):
    bundle,_,_,leaves,pins,_=k13.inputs(args)
    manifest=json.loads((built/'source-and-build.json').read_bytes())
    require(manifest['prerequisites']==pins and all(h((ROOT/p).read_bytes()).hex()==sha for p,sha in manifest['sources'].items())
            and all(h((built/p).read_bytes()).hex()==sha for p,sha in manifest['artifacts'].items()),'FROZEN_INPUT_DRIFT')
    witness=k11.witness(root,root.with_name(root.name+'-denied'))
    require(witness=={'inet_denials':8,'private_unix':True,'outside_unix_denied':True},'OFFLINE_BOUNDARY')
    pg=root/'pg'; pg.mkdir(mode=0o700)
    cases={}; command_seq=0; n=0
    with k11.cluster(pg,bundle,args.native_install) as (db,a,admin_pw):
        db.sql(a,'CREATE EXTENSION pgagent_blood')
        for p in (k11.MIGRATION,k12.SQL,k13.SQL,k14.SQL,k15.SQL,SQL):
            db.sql(a,'BEGIN;\n'+p.read_text()+'\nCOMMIT',label=p.name)
        obs=db.connect('postgres','k11_install',admin_pw)
        cmd='k16_cmd'; pw_cmd=db.create_login(a,cmd,k11.GROUPS['command']); k12.file_exclusive(root/(cmd+'.pw'),pw_cmd.encode())
        ex='k16_exec'; pw_ex=db.create_login(a,ex,k11.GROUPS['execution']); secret=root/'owner.pw'; k12.file_exclusive(secret,pw_ex.encode())
        ev_name='k16_eval'; pw_ev=db.create_login(a,ev_name,k11.GROUPS['evaluation'])
        ev=db.connect('postgres',ev_name,pw_ev); live=db.connect('postgres',ex,pw_ex)
        abi=k14.DeployedGate(db,a,root,built/'build',leaves)
        env=k11.pg_boot.dev_env(root)|{'PGHOSTADDR':'127.0.0.1','PGSERVICE':'not-admitted'}
        normal=built/manifest['normal_runner']; dispatch=built/manifest['dispatch']

        def fresh(mode='batch'):
            nonlocal n,ev
            n+=1; abi.provision(n,cmd)
            sid,principal=k12.sid(n),k12.sid(n+100)
            db.sql(a,f"INSERT INTO {SCHEMA}.session_binding SELECT '{sid}','{principal}',oid,rolname,true FROM pg_roles WHERE rolname IN ('{ex}','{ev_name}');"
                     f"INSERT INTO {SCHEMA}.execution_owner SELECT '{sid}',oid,rolname,'{k12.sid(1000+n)}',7 FROM pg_roles WHERE rolname='{ex}'")
            run=abi.once(n,'start',login=cmd,payload=abi.input(f'i{n}',b'K1.6 private synthetic input'),mask='3')['run_id']
            if mode=='ask':
                point,raw=k14.claimant(db,a,ev,run)
                require(db.transactionStatus(ev)==0,'DECISION_CONN_BUSY'); db.connections.remove(ev); db.finish(ev)
                state=k14.runner(db,a,abi,n,point,normal,dispatch,env,raw)
                ev=db.connect('postgres',ev_name,pw_ev)
            else:
                point=k14.trusted_later(db,a,run,'model-batch',[(31,1)])
                state=b''
            k15.bytes_result(db.sql(ev,point.query('accept',state=state)),'accepted')
            return n,run,point.point

        def spawn(work,limit=1, *, uncertain=False, no_send=False):
            nonlocal command_seq
            command_seq+=1
            idx,run,_=work
            host=built/'owner'/('agentd-gate' if uncertain else 'agentd')
            argv=[host,abi.workspace[idx][0],run,db.sock,k11.PORT,'postgres',ex,secret,str(limit)]
            if uncertain: argv.append('drop-local-result')
            p=subprocess.run(argv,env=env,cwd=root,capture_output=True,timeout=20)
            k12.file_exclusive(root/f'owner-{command_seq}.json',p.stdout); k12.file_exclusive(root/f'owner-{command_seq}.log',p.stderr)
            x=json.loads(p.stdout)
            require(x['trap']==0 and x['receipts']==0 and p.returncode==int(x['status']!=0),'OWNER_EXECUTION')
            if no_send: require(x['sends']==x['effects']==0 and not x['results'],'RECOVERY_DISPATCHED')
            elif uncertain: require(x['sends']==1 and x['effects']==0 and not x['results'][0]['completed'],'UNCERTAIN_NOT_OBSERVED')
            else: require(x['sends']==x['effects']==limit and all(v['completed'] for v in x['results']),'OWNER_RESULT_COUNT')
            return x['results']

        def port(op,key,raw,*,drop=False):
            path=built/('settle-gate' if drop else 'settle'); argv=[path,op,key,db.sock,k11.PORT,'postgres',ex,secret]
            if drop: argv.append('drop-settle-ack')
            p=subprocess.run(argv,input=raw,env=env,cwd=root,capture_output=True,timeout=18)
            x=json.loads(p.stdout)
            require(p.returncode==(0 if x['status'] in ('accepted','replay') else 3 if x['status']=='in_doubt' else 1),'PORT_EXIT:'+op)
            return x

        def identity(o):
            result=port('identity','lookup',UUID(o['effect']).bytes+si(1,4)); require(result['status']=='accepted','IDENTITY_UNAVAILABLE')
            identity=bytes.fromhex(result['frame'])
            require(identity[:5]==b'K16I\x01' and len(identity)==117 and identity[5:21]==UUID(o['effect']).bytes and
                    int.from_bytes(identity[45:49])==o['ordinal'] and identity[85:117].hex()==o['request_sha256'],'ORIGINAL_OBSERVATION_IDENTITY')
            return identity

        def evidence(o,original):
            if not o['completed']:
                return b'K16E\x01'+original[5:]+b'\x03'
            tag=2 if o['business_error'] else 1
            return b'K16E\x01'+original[5:]+bytes([tag,o['kind']])+si(o['operand'],4)+si(o['value'],4)+b'\x01'

        def record(o,key='record'):
            old=identity(o); packet=evidence(o,old)
            capture=b'K16L\x01'+UUID(o['effect']).bytes+bytes.fromhex(o['request_sha256'])+si(o['ordinal'],4) \
                +bytes([o['kind']])+si(o['operand'],4)+si(o['value'],4)+bytes([o['business_error'],int(o['completed'])])
            v=port('ingest',key,capture); require(v['status']=='accepted','RECORD_OUTCOME:'+v['code'])
            require(bytes.fromhex(v['frame'])==b'K16O\x01'+old[5:]+packet[117:118]+h(packet),'OUTCOME_REPLY_BINDING')
            return old,packet

        def settled(p,key='settle',expect='accepted'):
            v=port('settle',key,p)
            require(v['status']==expect,'SETTLE_RESULT:'+v['status']+':'+v['code'])
            return bytes.fromhex(v['frame'])

        def snap(work):
            return k15.databases(db,obs,work[1]) | {t:db.sql(obs,f"SELECT to_jsonb(r)::text FROM {SCHEMA}.{t} r WHERE r.run_id='{work[1]}' ORDER BY 1")
                                                   for t in ('session_record','accept_once')}

        def point_counts(work):
            return [int(x) for x in db.sql(obs,f"SELECT count(*),count(*) FILTER (WHERE status='open'),count(*) FILTER (WHERE predecessor_point_no={work[2]}) "
                                             f"FROM {SCHEMA}.decision WHERE run_id='{work[1]}'")[0]]

        def totals(work):
            stub=k14.Point(work[1],work[2],1,1,b'',b'',b'',0)
            return k14.totals(db,obs,stub)

        def next_fact(work,wanted,expected):
            rid=work[1]; seq,data,nxt,stage,head=db.sql(obs,f"SELECT f.fact_seq,encode(f.private_frame,'hex'),d.point_no,r.stage,r.fact_hi "
                f"FROM {SCHEMA}.run_fact f JOIN {SCHEMA}.decision d ON (d.run_id,d.trigger_fact_seq)=(f.run_id,f.fact_seq) "
                f"JOIN {SCHEMA}.runs r ON r.run_id=f.run_id WHERE r.run_id='{rid}' AND d.predecessor_point_no={work[2]} AND f.kind='{wanted}' "
                "AND d.status='open' AND d.snapshot_frame IS NULL AND d.current_try IS NULL")[0]
            items=decode_next(bytes.fromhex(data)); require(int(nxt)==work[2]+1 and stage=='deciding' and seq==head,'SUCCESSOR_STATE_OR_HEAD')
            require([t[3] for t in items]==expected,'SUCCESSOR_OBSERVED_EVIDENCE_ORDER')
            for _,eid,digest,_ in items:
                z=db.scalar(obs,f"SELECT encode(sha256(settlement_frame),'hex') FROM {SCHEMA}.receipt WHERE effect_id='{UUID(bytes=eid)}'")
                require(bytes.fromhex(z)==digest,'FOLLOWUP_RECEIPT_PAIR')
            return len(items)

        def pair(work):
            return [record(o,'record-'+str(o['ordinal'])) for o in spawn(work,2)]

        start=fresh('ask'); a_in,a_wire=record(spawn(start)[0]); rr=settled(a_in)
        require(rr[-8:]==si(2,8) and next_fact(start,'model-batch',[a_wire])==1,'MISSING_PRODUCTION_MODEL_BATCH')
        require(totals(start)=={'steps':[8,2,1,0,1],'tokens':[4096,1024,1024,0,0],'tool_calls':[0,0,0,0,0]},'MODEL_HOLD')
        k15.bytes_result(k13.claim(db,ev,start[1],'later-claim',2),'rejected','UNSUPPORTED_FACT')
        duplicate=abi.input('started-still-active',b'a different synthetic run')
        require(abi.once(start[0],'start-while-pending',login=cmd,payload=duplicate,mask='3',expected=6)=={'status':'ACTIVE_RUN'},
                'PENDING_SUCCESSOR_ADMISSION_DRIFT')
        cases['started-owner-successor']={'counts':point_counts(start),'budget':totals(start),'successor_kind':'model-batch',
                                         'later_claim':'UNSUPPORTED_FACT','parallel_start':'ACTIVE_RUN'}

        inverse=fresh(); rows=spawn(inverse,2); require([o['business_error'] for o in rows]==[0,1],'REAL_TOOL_ERROR_POSITIVE')
        claims={}
        for o in reversed(rows):
            ord=o['ordinal']; claims[ord]=record(o,'record-'+str(ord)); p,evidence_bytes=claims[ord]
            result=settled(p,'settle-'+str(ord))
            if ord==2:
                require(result[-8:]==si(0,8) and point_counts(inverse)==[2,0,0],'HALF_BATCH_OPENED')
                require(totals(inverse)=={'steps':[8,3,1,0,2],'tokens':[4096,0,0,0,0],'tool_calls':[2,2,1,0,1]},'HALF_BATCH_COST')
        require(next_fact(inverse,'tools-done',[claims[1][1],claims[2][1]])==2,'INVERSE_ORDER')
        cases['reverse-with-business-error']={'counts':point_counts(inverse),'ordinal_status':[1,2],'budget':totals(inverse)}
        forward=fresh(); rr=pair(forward)
        for i,(p,_) in enumerate(rr): settled(p,'settle-'+str(i))
        require(next_fact(forward,'tools-done',[q for _,q in rr])==2,'FORWARD_ORDER')
        cases['forward']={'counts':point_counts(forward),'budget':totals(forward)}

        def race(work,tasks):
            db.sql(a,f"BEGIN; SELECT session_id FROM {SCHEMA}.runs WHERE run_id='{work[1]}'")
            db.sql(a,f"SELECT session_id FROM {SCHEMA}.sessions WHERE session_id='{k12.sid(work[0])}' FOR UPDATE")
            blocked=False
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures=[pool.submit(port,'settle',key,raw) for key,raw in tasks]
                try:
                    until=time.monotonic()+2
                    while time.monotonic()<until:
                        if db.scalar(obs,f"SELECT count(*)::text FROM pg_stat_activity WHERE usename='{ex}' AND wait_event_type='Lock'")=='2':
                            blocked=True;break
                        time.sleep(.015)
                finally: db.sql(a,'COMMIT')
                results=[f.result(timeout=10) for f in futures]
            require(blocked,'RACE_NOT_OBSERVED');return results

        together=fresh(); rr=pair(together); x=race(together,[('race-a',rr[0][0]),('race-b',rr[1][0])])
        require([v['status'] for v in x]==['accepted','accepted'] and sorted(int(v['frame'][-16:],16) for v in x)==[0,3],'CONCURRENT_SIBLINGS')
        require(next_fact(together,'tools-done',[q for _,q in rr])==2,'CONCURRENT_BARRIER'); cases['concurrent-siblings']={'contenders':2,'counts':point_counts(together)}
        same=fresh('ask'); p,w=record(spawn(same)[0]); x=race(same,[('same',p),('same',p)])
        require(sorted(v['status'] for v in x)==['accepted','replay'] and x[0]['frame']==x[1]['frame'] and next_fact(same,'model-batch',[w])==1,'CONCURRENT_SETTLE_REPLAY')
        cases['concurrent-duplicate']={'accepted':1,'replay':1,'counts':point_counts(same)}

        ack=fresh('ask'); p,w=record(spawn(ack)[0]); x=port('settle','lost-ack',p,drop=True)
        require(x=={'status':'in_doubt','code':'ACK_UNAVAILABLE','frame':''},'ACK_NOT_LOST')
        committed=snap(ack); v=port('read','lost-ack',p); again=port('read','lost-ack',p)
        require(v==again and v['status']=='replay' and v['code']=='RECEIPT_READBACK' and snap(ack)==committed,'ACK_READBACK_NOT_HISTORICAL')
        require(v['frame']==db.scalar(obs,f"SELECT encode(z.settlement_frame,'hex') FROM {SCHEMA}.receipt z JOIN {SCHEMA}.effect e USING(effect_id) WHERE e.run_id='{ack[1]}'"),'ACK_WRONG_DURABLE_RECEIPT')
        spawn(ack,no_send=True); require(snap(ack)==committed,'ACK_RECOVERY_REDISPATCH')
        cases['lost-settlement-ack']={'commit_present':True,'same_receipt':True,'writes_on_read':0,'repeat_send':0}

        late=fresh(); rr=pair(late); settled(rr[1][0],'prior-b'); before=snap(late); eid=UUID(bytes=rr[0][0][5:21])
        db.sql(a,f"""CREATE FUNCTION {SCHEMA}.k16_test_late() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $f$
         BEGIN
           IF NOT EXISTS (SELECT FROM {SCHEMA}.receipt WHERE effect_id='{eid}') OR
              NOT EXISTS (SELECT FROM {SCHEMA}.decision WHERE run_id='{late[1]}' AND predecessor_point_no={late[2]} AND status='open') OR
              (SELECT count(*) FROM {SCHEMA}.budget_hold WHERE run_id='{late[1]}' AND purpose='member' AND used=reserved)<>4 OR
              NOT EXISTS (SELECT FROM {SCHEMA}.run_fact WHERE run_id='{late[1]}' AND kind='tools-done') THEN
               RAISE EXCEPTION USING ERRCODE='P1602',MESSAGE='late fixture did not see writes';
           END IF;
           RAISE EXCEPTION USING ERRCODE='P1601',MESSAGE='late settle rollback';
         END $f$;
         CREATE CONSTRAINT TRIGGER k16_test_late AFTER INSERT ON {SCHEMA}.command_request
          DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.request_key='late-settle') EXECUTE FUNCTION {SCHEMA}.k16_test_late()""")
        req=f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.settle_v1('{eid}',1,7,1,'late-settle')"
        backend=db.backendPID(live); db.sql(live,'BEGIN'); k15.bytes_result(db.sql(live,req),'accepted')
        require(snap(late)==before,'HALF_SETTLE_VISIBLE')
        db.sql(live,'COMMIT',expected='P1601',label='settle.late_commit')
        require(db.backendPID(live)==backend and db.transactionStatus(live)==0 and snap(late)==before,'LATE_ROLLBACK_OR_PID_CHANGE')
        observed_late=port('settle','late-settle',rr[0][0]); require(observed_late=={'status':'rejected','code':'P1601','frame':''}
                and snap(late)==before,'PORT_EXPOSED_UNCOMMITTED_RECEIPT')
        db.sql(a,f'DROP TRIGGER k16_test_late ON {SCHEMA}.command_request; DROP FUNCTION {SCHEMA}.k16_test_late()')
        k15.bytes_result(db.sql(live,req),'accepted'); require(next_fact(late,'tools-done',[q for _,q in rr])==2,'RETRY_AFTER_ROLLBACK')
        cases['late-rollback']={'sqlstate':'P1601','writes_after_rollback':0,'same_backend_retry':True}

        uncertain=fresh(); known=spawn(uncertain)[0]; uncertain_b=spawn(uncertain,uncertain=True)[0]
        ub,uw=record(uncertain_b,'unknown'); ka,kw=record(known,'known-sibling'); settled(ka,'settle-sibling')
        before=snap(uncertain); v=port('settle','unknown-settle',ub)
        require(v['code']=='NO_KNOWN_OUTCOME' and snap(uncertain)==before and point_counts(uncertain)==[2,0,0],'UNKNOWN_SETTLED_OR_ADVANCED')
        db.yes(obs,f"SELECT stage='blocked_unknown' FROM {SCHEMA}.runs WHERE run_id='{uncertain[1]}'",'UNKNOWN_UNBLOCKED')
        require(totals(uncertain)['tool_calls']==[2,2,1,0,1],'UNKNOWN_RELEASED')
        changed=uw[:117]+bytes([2,4])+si(4,4)+si(0,4)+b'\x01'
        v=port('record','unknown-reclassified',changed); require(v['code']=='OUTCOME_RECOVERY_NOT_ENABLED' and snap(uncertain)==before,'UNKNOWN_RESOLUTION_IN_K16')
        cases['unknown-with-known-sibling']={'counts':point_counts(uncertain),'budget':totals(uncertain),'recovery_scope':'not_run'}
        stopping=fresh('ask'); stop_observation=spawn(stopping,uncertain=True)[0]
        db.sql(a,f"UPDATE {SCHEMA}.runs SET stage='stopping' WHERE run_id='{stopping[1]}'")
        budget_before=totals(stopping); record(stop_observation,'unknown-after-stop')
        db.yes(obs,f"SELECT stage='stopping' FROM {SCHEMA}.runs WHERE run_id='{stopping[1]}'",'UNKNOWN_REOPENED_STOP')
        require(totals(stopping)==budget_before and point_counts(stopping)==[1,0,0],'STOPPING_UNKNOWN_USED_BUDGET')
        cases['unknown-preserves-stopping']={'stage':'stopping','unchanged_budget':True,'new_points':0}
        refuse=fresh(); x=spawn(refuse,uncertain=True)[0]
        p=k15.bytes_result(k15.claim(db,live,refuse[1],'preclaim-b'),'accepted')
        no_auth=UUID(bytes=p[37:53]); before=snap(refuse)
        db.yes(obs,f"SELECT state='claimed' FROM {SCHEMA}.effect WHERE effect_id='{no_auth}'",'CLAIM_FIXTURE_NOT_READY')
        blocked_identity=port('identity','lookup',no_auth.bytes+si(1,4))
        require(blocked_identity=={'status':'rejected','code':'UNAVAILABLE','frame':''} and snap(refuse)==before,'CLAIM_IS_NOT_OUTCOME_IDENTITY')
        record(x,'unknown-a'); before=snap(refuse)
        k15.bytes_result(k15.claim(db,live,refuse[1],'try-new-claim'),'rejected','RUN_NOT_EXECUTABLE')
        k15.bytes_result(k15.auth(db,live,p,'forbidden-new-auth'),'rejected','NOT_CLAIMED')
        spawn(refuse,no_send=True); require(snap(refuse)==before and point_counts(refuse)==[2,0,0],'UNKNOWN_NEW_PERMIT')
        cases['unknown-blocks-permit']={'claims_or_auth':0,'sends':0,'counts':point_counts(refuse)}

        expired=fresh('ask'); old=spawn(expired)[0]
        db.sql(a,f"UPDATE {SCHEMA}.attempt SET lease_until=clock_timestamp()-interval '1 second' WHERE effect_id='{old['effect']}';"
                 f"UPDATE {SCHEMA}.runs SET deadline=clock_timestamp()-interval '1 second' WHERE run_id='{expired[1]}'")
        p,_=record(old); identity_for_expired=p; t=settled(p)
        require(t[-8:]==si(0,8) and point_counts(expired)==[1,0,0],'EXPIRED_DEADLINE_ADVANCED')
        db.yes(obs,f"SELECT stage='stopping' FROM {SCHEMA}.runs WHERE run_id='{expired[1]}'",'EXPIRED_NOT_STOPPING')
        cases['late-known-original-owner']={'counts':point_counts(expired),'receipt':1,'stage':'stopping'}
        base=snap(expired); v=port('settle','settle',p); alias=port('settle','alias',p)
        require(v['status']==alias['status']=='replay' and v['frame']==alias['frame']==t.hex(),'HISTORICAL_RECEIPT_BYTES')
        after=snap(expired); require(all(before==after[k] for k,before in base.items() if k!='command_request')
              and len(after['command_request'])==len(base['command_request'])+1,'HISTORICAL_DOUBLE_SETTLE')
        cases['terminal-replay-and-alias']={'same_receipt':True,'business_writes':0,'transport_aliases':1}

        negative=fresh(); o=spawn(negative,1)[0]; p=identity(o); w=evidence(o,p); before=snap(negative)
        def refused(label,raw,reason,*,key=None):
            v=port('record',key or label,raw)
            require(v['status'] in ('rejected','conflict') and v['code']==reason and snap(negative)==before,'RECORD_REFUSAL:'+label+':'+v['code'])
            cases[label]={'code':reason,'writes':0}
        refused('cross-point',w[:37]+si(1,8)+w[45:],'BAD_EVIDENCE')
        refused('forged-fence',w[:77]+si(9,8)+w[85:],'STALE_ATTEMPT')
        refused('altered-sha',w[:85]+bytes([w[85]^1])+w[86:],'BAD_EVIDENCE')
        refused('incomplete-as-known',w[:-1]+b'\x00','BAD_EVIDENCE')
        def direct_record(raw,key):
            return db.sql(live,f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.record_outcome_v1('{o['effect']}',1,7,1,{lit(raw)},'{key}')")
        k15.bytes_result(direct_record(w+b'\x00','trailing'),'rejected','INVALID_REQUEST'); require(snap(negative)==before,'TRAILING_BYTES_WROTE')
        cases['trailing-bytes']={'code':'INVALID_REQUEST','writes':0}
        require(port('record','same-key',w)['status']=='accepted','VALID_EVIDENCE_DENIED'); before=snap(negative)
        refused('changed-key-payload',w[:-2]+bytes([w[-2]^1])+w[-1:],'KEY_CONFLICT',key='same-key')
        db.sql(ev,f"SELECT * FROM {SCHEMA}.record_outcome_v1('{o['effect']}',1,7,1,{lit(w)},'no')",label='acl.eval.record',expected='42501')
        db.sql(ev,f"SELECT * FROM {SCHEMA}.settlement_identity_v1('{o['effect']}',1)",label='acl.eval.identity',expected='42501')
        db.sql(live,f'SELECT evidence_bytes FROM {SCHEMA}.send_outcome',label='acl.execution.evidence',expected='42501')
        db.sql(a,f"UPDATE {SCHEMA}.session_binding SET active=false WHERE session_id='{k12.sid(expired[0])}' AND login_name='{ex}'")
        prior=snap(expired); v=port('read','settle',identity_for_expired)
        require(v['status']=='rejected' and v['code']=='RECEIPT_NOT_VISIBLE' and snap(expired)==prior,'REVOKED_HISTORY_LEAK')
        cases['role-and-revoked-history']={'replay_visible':False,'writes':0,'sqlstates':3}
        for table in ('entry','stream_head'):
            db.yes(obs,f'SELECT NOT EXISTS (SELECT FROM {SCHEMA}.{table})','PUBLIC_PROJECTION_LEAK')
        sqlstates=db.states
    require(len(cases)==19 and len(sqlstates)==4,'DENOMINATOR:'+str((len(cases),len(sqlstates))))
    return {'cases':cases,'sqlstates':sqlstates,'offline':witness,'input_manifest':manifest,'owned_postmaster_stopped':True}


def main():
    os.umask(0o077)
    ap=argparse.ArgumentParser(description=__doc__)
    for name in NAMES: ap.add_argument('--'+name,type=Path,required=True)
    ap.add_argument('--child',type=Path); ap.add_argument('--build',type=Path); ap.add_argument('--compiled',type=Path)
    args=ap.parse_args(); schema='v30-k1-6-settle-v1'
    try:
        if args.build:
            os.environ.update(k13.env_for(args.build,args))
            build(args,args.build); return 0
        if args.child:
            signal.signal(signal.SIGTERM,k11.close_on_timeout); os.environ.update(k13.env_for(args.child,args))
            print(k11.encoded(one(args,args.child,args.compiled)),end=''); return 0
        # The normal top-level gate must not fill the protected retention reserve.
        require(shutil.disk_usage(k11.TMP).free>=11*1024**3,'CAPACITY_BELOW_1GIB_PEAK_PLUS_10GIB_RESERVE')
        root=Path(tempfile.mkdtemp(prefix='pg30-k16-',dir=k11.TMP)); print(f'Private retained evidence: {root}',file=sys.stderr,flush=True)
        base=[Path(sys.executable).resolve(),'-B',THIS]
        for name in NAMES: base.extend(('--'+name,getattr(args,name.replace('-','_'))))
        compiled=root/'compiled'; compiled.mkdir(mode=0o700)
        # Build once in an independently isolated current root; no existing target is reused.
        p=subprocess.run([k11.SANDBOX,'-p','(version 1) (allow default) (deny network*)',*base,'--build',compiled],
                         cwd=root,env=k11.pg_boot.dev_env(root),capture_output=True,timeout=185)
        k12.file_exclusive(compiled/'build.stdout',p.stdout); k12.file_exclusive(compiled/'build.stderr',p.stderr)
        require(p.returncode==0,'PINNED_BUILD_FAILED')
        rounds=[]
        for n in (1,2):
            sub=root/f'r{n}'; sub.mkdir(mode=0o700); sub.with_name(sub.name+'-denied').mkdir(mode=0o700)
            profile=sub/'offline.sb'; profile.write_text(k11.offline_profile(sub),encoding='utf-8')
            rc,raw=k11.run_child([k11.SANDBOX,'-f',profile,*base,'--child',sub,'--compiled',compiled],sub)
            require(rc==0,'ROUND_FAILED:'+str(n)); rounds.append(json.loads(raw))
        require(rounds[0]==rounds[1],'SEMANTIC_ROUND_DRIFT')
        print(k11.encoded({'status':'pass','schema':schema,'rounds':2,'observations':rounds[0],'not_run':NOT_RUN}),end=''); return 0
    except (k11.pg_boot.GateError,ValueError,KeyError,OSError,subprocess.SubprocessError) as e:
        print(k11.encoded({'status':'fail','schema':schema,'reason':str(e) if isinstance(e,ValueError) else type(e).__name__,'not_run':NOT_RUN}),end=''); return 2


if __name__=='__main__':
    raise SystemExit(main())
