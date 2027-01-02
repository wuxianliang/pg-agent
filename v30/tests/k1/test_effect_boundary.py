#!/usr/bin/env python3
"""K1.5 offline gate for the compiled Blood dispatcher and its exact PG boundary."""
from __future__ import annotations

import argparse
import fcntl
import json
import os
from pathlib import Path
import select
import shutil
import signal
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from uuid import UUID

import test_accept_branches as k14

k13,k12,k11 = k14.k13,k14.k12,k14.k11
ROOT,require,h,si,lit,SCHEMA = k14.ROOT,k14.require,k14.h,k14.si,k14.lit,k14.SCHEMA
SQL = ROOT/'v30/pg/migrations/0005_k1_effect_boundary.sql'
HOST = ROOT/'v30/host/agentd'
OWNERS = ROOT/'v30/owners'
THIS = Path(__file__).resolve()
BRIDGE_SHA = 'c2dc94a872feaf9cd525abdf409fbfa30753d1c5d810dadf6865bc034f83ba02'
STD_SHA = '60156da72b6bda14456e110a2c700bc80bce8487ad4e5c731ca0c4bd580deb66'
NOT_RUN = ['durable_outcome', 'receipt', 'settlement', 'batch_barrier', 'candidate_review_publish',
           'real_provider', 'network_tool', 'real_owner_subprocess', 'multi_owner', 'epoch_rotation',
           'lease_reclaim', 'send_window_sigkill', 'recovery_replay', 'waiting_delegation_activation']


def build(root, kit, bundle, clang, sdk):
    require(kit.is_absolute() and kit.resolve(strict=True)==kit and not kit.is_relative_to(ROOT)
            and not kit.is_relative_to(k11.TMP),'UNSTABLE_BLOOD_KIT')
    compiler=kit/'bridge-blood'; require(h(compiler.read_bytes()).hex()==BRIDGE_SHA,'BRIDGE_DRIFT')
    def std_digest(std):
        paths=sorted(std.rglob('*')); require(not any(p.is_symlink() for p in paths),'STD_SYMLINK')
        return h(b''.join(p.relative_to(std).as_posix().encode()+b'\0'+h(p.read_bytes()) for p in paths if p.is_file())).hex()
    require(std_digest(kit/'std')==STD_SHA,'STD_DRIFT')
    work=root/'work'; home=root/'home'; tmp=root/'tmp'
    for path in (work,home,tmp): path.mkdir(mode=0o700)
    shutil.copytree(kit/'std',work/'std'); require(std_digest(work/'std')==STD_SHA,'STD_COPY_DRIFT')
    files={HOST:('package.blood','main.blood'),OWNERS/'scripted_model':('package.blood','owner.blood'),
           OWNERS/'readonly_tools':('package.blood','owner.blood')}
    for src,names in files.items():
        out=work/src.name; out.mkdir(mode=0o700)
        for name in names: shutil.copyfile(src/name,out/name)
    (work/'workspace.blood').write_text('Workspace { members: ["std", "agentd", "scripted_model", "readonly_tools"] }\n')
    env={'HOME':str(home),'TMPDIR':str(tmp),'PATH':f'{clang.parent}:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin',
         'LC_ALL':'C','BLOOD_CC':str(clang),'BLOOD_OFFLINE':'1','BLOOD_TOOLCHAIN':'local','BLOOD_JOBS':'2'}
    def run(label,*argv):
        with (root/(label+'.log')).open('xb') as log:
            p=subprocess.run(argv,cwd=work,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=240)
        require(p.returncode==0,'NATIVE_BUILD:'+label+':'+str(p.returncode))
    hdr,lib=work/'k15.h',work/'libagentd.a'
    run('blood-check',compiler,'check','agentd','--offline'); run('blood-lint',compiler,'lint','agentd')
    run('blood-build',compiler,'build','agentd','--dev','--offline','--emit','staticlib','--emit-header',hdr,'-o',lib)
    c_sources=[HOST/'host.c', ROOT/'v30/host/cli/local_io.c', ROOT/'v30/host/cli/artifact_store.c',ROOT/'v30/kernel/start/start_contract.c']
    required_lib=bundle/'lib/libpq.5.dylib'
    flags=[clang,'-std=c17','-D_DARWIN_C_SOURCE','-Wall','-Wextra','-Werror','-Wno-deprecated-declarations',
           '-isysroot',sdk,'-mmacosx-version-min=26.0','-I',work,'-I',bundle/'include','-I',ROOT/'v30/host/cli','-I',ROOT/'v30/kernel/start']
    for name,extra in [('agentd',[]),('agentd-gate',['-DK15_TEST_GATE'])]:
        run('link-'+name,*flags,*extra,*c_sources,lib,required_lib,'-o',root/name)
        raw=subprocess.check_output(['/usr/bin/otool','-L',root/name],env=env,timeout=10).decode()
        deps=[line.strip().split(' (compatibility version ',1)[0] for line in raw.splitlines()[1:]]
        db_libs=[Path(s) for s in deps if 'libpq' in s]
        require(len(db_libs)==1 and db_libs[0].is_absolute() and db_libs[0].resolve(strict=True)==required_lib
                and all(s.startswith(('/usr/lib/','/System/Library/')) or s==str(db_libs[0]) for s in deps),'LINK_CLOSURE:'+name)
    manifest={p.name:h(p.read_bytes()).hex() for p in (hdr,lib,root/'agentd',root/'agentd-gate')}
    require(manifest['agentd']!=manifest['agentd-gate'],'CLEAN_AND_GATE_NOT_DISTINCT')
    k12.file_exclusive(root/'compiled-digests.json',k11.encoded(manifest).encode())
    pins={p.relative_to(ROOT).as_posix():h(p.read_bytes()).hex() for p in [SQL,THIS,HOST/'README.md',*c_sources,*[src/n for src,names in files.items() for n in names]]}
    return root/'agentd',root/'agentd-gate',pins


def bytes_result(rows, status, code=None):
    require(len(rows)==1 and rows[0][:2]==[status,code],'SQL_RESULT:'+str([r[:2] for r in rows]))
    return bytes.fromhex(rows[0][2]) if rows[0][2] is not None else None


def claim(db,c,rid,key):
    return db.sql(c,f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.claim_effect_v1('{rid}','{key}')")


def auth(db,c,frame,key,*,epoch=None,fence=None,ref=None):
    eid=UUID(bytes=frame[37:53]); a=int.from_bytes(frame[81:85]); ep=int.from_bytes(frame[85:93]); f=int.from_bytes(frame[93:101]); raw=frame[439:]
    require(frame[:5]==b'K15C\x01' and int.from_bytes(frame[435:439])==len(raw) and h(raw)==frame[109:141],'CLAIM_WIRE')
    return db.sql(c,f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.authorize_once_v1('{eid}',{a},"
                  f"{epoch if epoch is not None else ep},{fence if fence is not None else f},{lit(ref if ref is not None else raw)},'{key}')")


def databases(db,observer,rid):
    by_effect=f"effect_id IN (SELECT effect_id FROM {SCHEMA}.effect WHERE run_id='{rid}')"
    by_run=f"run_id='{rid}'"
    by_session=f"session_id=(SELECT session_id FROM {SCHEMA}.runs WHERE run_id='{rid}')"
    tables={'attempt':by_effect,'send_authorization':by_effect,'send_outcome':by_effect,'receipt':by_effect,
            'effect':by_run,'run_budget':by_run,'budget_hold':by_run,'run_fact':by_run,'decision':by_run,
            'entry':by_run,'stream_head':by_run,'runs':by_run,'command_request':by_session,'execution_owner':by_session}
    return {k:db.sql(observer,f'SELECT to_jsonb(x)::text FROM {SCHEMA}.{k} x WHERE {w} ORDER BY 1') for k,w in tables.items()}


def one(args,root):
    bundle,clang,sdk,leaves,pins,tc=k13.inputs(args)
    offline=k11.witness(root,root.with_name(root.name+'-denied'))
    require(offline=={'inet_denials':8,'private_unix':True,'outside_unix_denied':True},'OFFLINE_BOUNDARY')
    build_root=root/'build-agentd'; build_root.mkdir(mode=0o700)
    clean,gate,src_pins=build(build_root,args.blood_kit,bundle,clang,sdk)
    start_tools=k12.compile_tools(root,bundle,clang,sdk)
    dispatch,normal,env=k13.native_build(root,tc)
    pg=root/'pg'; pg.mkdir(mode=0o700)
    cases={}
    with k11.cluster(pg,bundle,args.native_install) as (db,a,admin_secret):
        db.sql(a,'CREATE EXTENSION pgagent_blood')
        for path in (k11.MIGRATION,k12.SQL,k13.SQL): db.sql(a,'BEGIN;\n'+path.read_text()+'\nCOMMIT',label=path.name)
        migration='BEGIN;\n'+SQL.read_text()+'\nCOMMIT'
        db.sql(a,migration,label='scope.missing_predecessor',expected='55000',field=('M','K15_REQUIRES_0004'))
        db.sql(a,'ROLLBACK')
        db.yes(a,f"SELECT to_regclass('{SCHEMA}.execution_owner') IS NULL AND "
                 f"to_regprocedure('{SCHEMA}.claim_effect_v1(uuid,text)') IS NULL",'INSTALL_FAILURE_WROTE')
        db.sql(a,'BEGIN;\n'+k14.SQL.read_text()+'\nCOMMIT',label=k14.SQL.name)
        db.sql(a,migration,label=SQL.name)
        observer=db.connect('postgres','k11_install',admin_secret)
        require(db.backendPID(a)!=db.backendPID(observer),'NO_INDEPENDENT_OBSERVER')
        cmd='k15_command'; cmd_pw=db.create_login(a,cmd,k11.GROUPS['command']); k12.file_exclusive(root/(cmd+'.pw'),cmd_pw.encode())
        exec_name='k15_execution'; exec_pw=db.create_login(a,exec_name,k11.GROUPS['execution']); secret=root/'agentd.pw'; k12.file_exclusive(secret,exec_pw.encode())
        ev_name='k15_evaluation'; ev_pw=db.create_login(a,ev_name,k11.GROUPS['evaluation'])
        ev=db.connect('postgres',ev_name,ev_pw); er=db.connect('postgres',exec_name,exec_pw)
        other='k15_alternate'; pw2=db.create_login(a,other,k11.GROUPS['execution']); err=db.connect('postgres',other,pw2)
        abi=k14.DeployedGate(db,a,root,start_tools,leaves)
        instance=0; serial=0

        def new(*,mode='ask',actual=False,reuse=None):
            nonlocal ev,instance
            if reuse is None:
                instance+=1; n=instance; abi.provision(n,cmd)
                sid,principal=k12.sid(n),k12.sid(n+100)
                db.sql(a,f"INSERT INTO {SCHEMA}.session_binding SELECT '{sid}','{principal}',oid,rolname,true FROM pg_roles "
                         f"WHERE rolname IN ('{exec_name}','{ev_name}','{other}'); "
                         f"INSERT INTO {SCHEMA}.execution_owner SELECT '{sid}',oid,rolname,'{k12.sid(800+n)}',7 FROM pg_roles WHERE rolname='{exec_name}'")
            else: n=reuse
            suffix=f'{n}-{1 if reuse is not None else 0}'
            rid=abi.once(n,'start-'+suffix,login=cmd,payload=abi.input('payload-'+suffix,b'K1.5 scoped synthetic input'),mask='3')['run_id']
            if mode=='batch':
                p=k14.trusted_later(db,a,rid,'model-batch',[(31,1)])
                frozen=None
            else:
                frozen=k13.decode_reply(k13.claim(db,ev,rid,'decision-'+suffix),'accepted')
                fields=k13.ref.inspect(frozen[38:]); oid=fields[20][0][0]
                p=k14.Point(rid,1,1,frozen[5],frozen[6:38],frozen[38:],fields[9],oid)
            state=b''
            if actual:
                require(db.transactionStatus(ev)==0,'LIVE_EVAL_TX'); db.connections.remove(ev); db.finish(ev)
                state=k14.runner(db,a,abi,n,p,normal,dispatch,env,frozen)
                ev=db.connect('postgres',ev_name,ev_pw)
            bytes_result(db.sql(ev,p.query('accept-'+suffix,state=state)),'accepted')
            return n,rid

        def args_for(work,binary,limit):
            n,rid=work
            return [binary,abi.workspace[n][0],rid,db.sock,k11.PORT,'postgres',exec_name,secret,str(limit)]

        def call_host(work,limit=1,*,fault=None,window=None):
            nonlocal serial
            serial+=1
            e=k11.pg_boot.dev_env(root)|{'PGHOSTADDR':'127.0.0.1','PGSERVICE':'not-admitted'}
            argv=args_for(work,clean if fault is None else gate,limit)
            if fault is not None: argv.append(fault)
            with subprocess.Popen(argv,cwd=root,env=e,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as proc:
                lines=b''; observation=[]
                try:
                    if window:
                        ready,_,_=select.select([proc.stderr],[],[],8); require(ready,'AGENTD_WINDOW_TIMEOUT')
                        lines=proc.stderr.readline(); marker,w,o=lines.decode().strip().split()
                        require(marker==window and int(w)!=int(o),'UNEXPECTED_GATE_WINDOW')
                        for pid in (int(w),int(o)):
                            row=db.sql(observer,f"SELECT state,(xact_start IS NULL)::text,(backend_xid IS NULL)::text "
                                       f"FROM pg_stat_activity WHERE pid={pid} AND usename='{exec_name}'")
                            require(len(row)==1,'AGENTD_PID_NOT_FOUND'); observation.append(row[0])
                        if window=='K15_UNCOMMITTED':
                            require(observation[0]==['idle in transaction','false','false'],'WRITER_XID_NOT_ASSIGNED')
                            db.yes(observer,f"SELECT NOT EXISTS (SELECT FROM {SCHEMA}.send_authorization a JOIN {SCHEMA}.effect e USING (effect_id) "
                                            f"WHERE e.run_id='{work[1]}')",'UNCOMMITTED_BOUNDARY_VISIBLE')
                        elif window=='K15_NONIDLE':
                            held=0 if fault in ('writer-nonidle','enter-nonidle') else 1
                            require(observation[held][:2]==['idle in transaction','false'] and observation[1-held]==['idle','true','true'],
                                    'NONIDLE_GUARD_UNPROVEN')
                        else:
                            require(observation==[['idle','true','true']]*2,'OWNER_ACTIVE_SERVER_TRANSACTION')
                            db.yes(observer,f"SELECT count(*)=1 FROM {SCHEMA}.send_authorization a JOIN {SCHEMA}.effect e USING (effect_id) "
                                            f"WHERE e.run_id='{work[1]}' AND e.state='authorized' AND a.request_digest=sha256(e.request_frame)",'OWNER_BOUNDARY_NOT_VISIBLE')
                    raw,err=proc.communicate(input=b'G' if window else None,timeout=18)
                finally:
                    if proc.poll() is None: proc.terminate(); proc.wait(timeout=6)
                k12.file_exclusive(root/f'agentd-{serial}.stdout',raw)
                k12.file_exclusive(root/f'agentd-{serial}.stderr',lines+err)
                require(proc.returncode in (0,1) and bool(raw),'AGENTD_FAILED_TO_REPORT')
                data=json.loads(raw); require(proc.returncode==int(data['status']!=0) and data['trap']==0,'AGENTD_TRAP_OR_EXIT')
                return data,observation

        def counts(work):
            rows=databases(db,observer,work[1]); return {t:len(rows[t]) for t in ('attempt','send_authorization','send_outcome','receipt')}

        def negative_host(label,work,fault,code,*,claimed=1,authorized=0,window=None,sqlstate=''):
            b=databases(db,observer,work[1]); report,observed=call_host(work,fault=fault,window=window)
            require((report['code'],report['sqlstate'])==(code,sqlstate),'HOST_CODE:'+label+':'+report['code'])
            require((report['sends'],report['effects'],report['receipts'],report['results'])==(0,0,0,[]),'NEGATIVE_OWNER:'+label)
            c=counts(work); require(c=={'attempt':claimed,'send_authorization':authorized,'send_outcome':0,'receipt':0},'NEGATIVE_DB:'+label+':'+str(c))
            after=databases(db,observer,work[1]); require(all(after[t]==b[t] for t in ('run_budget','budget_hold','run_fact','decision','entry','stream_head')),'NEGATIVE_WROTE_LEDGER:'+label)
            if fault in ('writer-nonidle','enter-nonidle'): require([report['writer_status'],report['observer_status']]==[2,0],'WRITER_NONIDLE_UNOBSERVED')
            if fault=='observer-nonidle': require([report['writer_status'],report['observer_status']]==[0,2],'OBSERVER_NONIDLE_UNOBSERVED')
            cases[label]={'code':code,'sqlstate':sqlstate,'invocations':0,'pg_status':[report['writer_status'],report['observer_status']],
                          'server_observer':observed,'counts':c}

        def assert_output(label,work,data,index,kind,ordinal):
            row=data['results'][index]; require((row['kind'],row['ordinal'])==(kind,ordinal),'OWNER_ROUTING:'+label)
            rows=db.sql(observer,f"SELECT e.effect_id,encode(sha256(e.request_frame),'hex'),encode(e.request_frame,'hex') FROM {SCHEMA}.effect e "
                        f"JOIN {SCHEMA}.send_authorization a USING (effect_id) WHERE e.run_id='{work[1]}' AND e.ordinal={ordinal} "
                        "AND e.state='authorized' AND a.request_digest=sha256(e.request_frame)")
            require(len(rows)==1 and rows[0][0]==row['effect'] and row['completed'] is True,'OWNER_EFFECT_IDENTITY:'+label)
            _,sha,arg=rows[0]
            payload=bytes.fromhex(arg)[78:]
            operand=payload[55] if kind==0 else (payload[41] if int.from_bytes(payload[37:41]) else 255)
            expected=((0x53030400+operand) if kind==0 else ((0x41000000 if kind==3 else 0x42000000)+
                        ((0x1100 if kind==3 else 0x1000)*(operand+1))) if operand<4 else 0)
            require(row['request_sha256']==sha and row['operand']==operand and row['value']==expected
                   and row['business_error']==int(expected==0) and row['writer_status']==row['observer_status']==0,'OWNER_RESULT:'+label)
            cases[label]={'kind':kind,'ordinal':ordinal,'sends':1,'effects':1,'receipts':0,'business_error':int(expected==0),'idle':True}

        model=new(actual=True); report,_=call_host(model)
        require((report['status'],report['sends'],report['effects'])==(0,1,1),'CLEAN_MODEL_NOT_INVOCATED:'+report['code'])
        assert_output('clean-ask',model,report,0,0,1)
        retry,_=call_host(model); require(retry['code']=='NO_READY' and retry['sends']==0 and counts(model)['send_authorization']==1,'CLEAN_REPEAT_SEND')
        cases['clean-ask']['rerun_sends']=retry['sends']

        tools=new(mode='batch',actual=True); report,_=call_host(tools,limit=2)
        require((report['status'],report['sends'],report['effects'],report['business_errors'])==(0,2,2,1),'CLEAN_TOOLS_NOT_INVOCATED:'+report['code'])
        assert_output('clean-tool-a',tools,report,0,3,1); assert_output('clean-tool-b-error',tools,report,1,4,2)
        retry,_=call_host(tools,limit=2); require(retry['sends']==0 and counts(tools)['send_authorization']==2,'TOOL_REPEAT_SEND')

        skip=new(mode='batch'); db.sql(a,f"BEGIN; SELECT effect_id FROM {SCHEMA}.effect WHERE run_id='{skip[1]}' AND ordinal=1 FOR UPDATE")
        try:
            report,servers=call_host(skip,fault='pause-owner',window='K15_WINDOW')
            require(report['status']==0 and report['sends']==1,'SKIP_LOCKED_NO_OWNER')
            assert_output('ordered-skip-locked',skip,report,0,4,2)
            cases['ordered-skip-locked']['server_observer']=servers
            db.yes(observer,f"SELECT state='ready' FROM {SCHEMA}.effect WHERE run_id='{skip[1]}' AND ordinal=1",'SKIPPED_ROW_CLAIMED')
        finally: db.sql(a,'COMMIT')

        cases['empty-queue']={'code':retry['code'],'sends':retry['sends'],'effects':retry['effects']}
        barred=new()
        lock=os.open(db.sock/'agentd.k15.lock',os.O_RDONLY|os.O_CLOEXEC|os.O_NOFOLLOW)
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            negative_host('second-sender',barred,None,'SENDER_LOCK',claimed=0)
        finally: os.close(lock)
        later=new(); db.sql(a,f"UPDATE {SCHEMA}.effect SET available_at=clock_timestamp()+interval '1 hour' WHERE run_id='{later[1]}'")
        negative_host('future-ready',later,None,'NO_READY',claimed=0)
        locked=new(); db.sql(a,f"BEGIN; SELECT effect_id FROM {SCHEMA}.effect WHERE run_id='{locked[1]}' FOR UPDATE")
        try: negative_host('all-ready-locked',locked,None,'NO_READY',claimed=0)
        finally: db.sql(a,'COMMIT')

        def zero_sql(label, work, rows_fn, status, code=None):
            original=databases(db,observer,work[1]); rows=rows_fn(); saved=bytes_result(rows,status,code)
            require(original==databases(db,observer,work[1]),'SQL_NEGATIVE_CHANGED:'+label)
            cases[label]={'status':status,'code':code,'writes':0,'sends':0}
            return saved

        forbidden=new(); zero_sql('unregistered-execution-login',forbidden,lambda:claim(db,err,forbidden[1],'other'), 'rejected','UNAVAILABLE')
        original=new(); orig=bytes_result(claim(db,er,original[1],'stable-claim-key'),'accepted'); require(orig is not None,'CLAIM_REQUIRED')
        db.sql(a,f"UPDATE {SCHEMA}.runs SET stage='failed' WHERE run_id='{original[1]}'")
        same_session=new(reuse=original[0]); zero_sql('cross-run-key',same_session,lambda:claim(db,er,same_session[1],'stable-claim-key'),'conflict','KEY_CONFLICT')
        mut=new(); pledged=bytes_result(claim(db,er,mut[1],'negative-claim'),'accepted'); require(pledged is not None,'NEGATIVE_CLAIM_EMPTY')
        zero_sql('stale-epoch',mut,lambda:auth(db,er,pledged,'old-epoch',epoch=6),'rejected','STALE_ATTEMPT')
        zero_sql('stale-fence',mut,lambda:auth(db,er,pledged,'old-fence',fence=2),'rejected','STALE_ATTEMPT')
        wrong=pledged[439:-1]+bytes([pledged[-1]^1]); zero_sql('request-drift',mut,lambda:auth(db,er,pledged,'wrong-request',ref=wrong),'rejected','REQUEST_MISMATCH')
        before_offer=bytes.fromhex(db.scalar(a,f"SELECT encode(offer_frame,'hex') FROM {SCHEMA}.offer WHERE run_id='{mut[1]}'"))
        db.sql(a,f"UPDATE {SCHEMA}.offer SET offer_frame=offer_frame||'\\x00'::bytea WHERE run_id='{mut[1]}'")
        zero_sql('offer-drift',mut,lambda:auth(db,er,pledged,'wrong-offer'),'rejected','ACTION_BLOCKED')
        db.sql(a,f"UPDATE {SCHEMA}.offer SET offer_frame={lit(before_offer)} WHERE run_id='{mut[1]}'")
        dig=bytes.fromhex(db.scalar(a,f"SELECT encode(artifact_digest,'hex') FROM {SCHEMA}.run_pin WHERE run_id='{mut[1]}' AND requirement='policy'"))
        db.sql(a,f"UPDATE {SCHEMA}.run_pin SET artifact_digest=sha256('wrong policy'::bytea) WHERE run_id='{mut[1]}' AND requirement='policy'")
        zero_sql('pinned-release-drift',mut,lambda:auth(db,er,pledged,'wrong-pin'),'rejected','ACTION_BLOCKED')
        db.sql(a,f"UPDATE {SCHEMA}.run_pin SET artifact_digest={lit(dig)} WHERE run_id='{mut[1]}' AND requirement='policy'")
        db.sql(a,f"BEGIN; UPDATE {SCHEMA}.budget_hold SET released=held,held=0 WHERE run_id='{mut[1]}' AND unit='tokens'; "
                 f"UPDATE {SCHEMA}.run_budget SET released=held,held=0 WHERE run_id='{mut[1]}' AND unit='tokens'; COMMIT")
        zero_sql('released-typed-hold',mut,lambda:auth(db,er,pledged,'released-hold'),'rejected','ACTION_BLOCKED')
        db.sql(a,f"UPDATE {SCHEMA}.attempt SET lease_until=clock_timestamp()-interval '1 second' WHERE effect_id='{UUID(bytes=pledged[37:53])}'")
        zero_sql('expired-no-reclaim',mut,lambda:auth(db,er,pledged,'expired-claim'),'rejected','EXPIRED')
        bad_caps=new(); p=bytes_result(claim(db,er,bad_caps[1],'valid-claim'),'accepted')
        db.sql(a,f"UPDATE {SCHEMA}.start_profile SET ceiling=1 WHERE session_id='{k12.sid(bad_caps[0])}'")
        zero_sql('capability-narrowed',bad_caps,lambda:auth(db,er,p,'narrowed-caps'),'rejected','ACTION_BLOCKED')
        tool_profile=new(mode='batch'); p=bytes_result(claim(db,er,tool_profile[1],'valid-claim'),'accepted')
        db.sql(a,f"UPDATE {SCHEMA}.accept_profile SET tool_cap=1 WHERE run_id='{tool_profile[1]}'")
        zero_sql('approved-budget-cap-drift',tool_profile,lambda:auth(db,er,p,'different-approved-budget'),'rejected','ACTION_BLOCKED')
        missing=new(); directory=abi.workspace[missing[0]][2]; exact=directory/abi.leaves[1].hex()
        exact.chmod(0o600); exact.write_bytes(b'private changed fixture profile bytes'); exact.chmod(0o400)
        negative_host('actual-artifact-drift',missing,None,'ARTIFACT_OR_FRAME')
        boundary=new(); p=bytes_result(claim(db,er,boundary[1],'claim'),'accepted')
        proof=bytes_result(auth(db,er,p,'one-auth'),'accepted'); require(proof[:5]==b'K15A\x01' and proof[5:]==p[5:],'AUTH_PROOF_SHAPE')
        require(zero_sql('same-key-replay',boundary,lambda:auth(db,er,p,'one-auth'),'replay')==proof,'AUTH_REPLAY_BYTES')
        zero_sql('new-key-repeat',boundary,lambda:auth(db,er,p,'second-auth'),'rejected','ALREADY_AUTHORIZED')
        db.sql(er,'BEGIN READ ONLY')
        require(bytes_result(auth(db,er,p,'one-auth'),'replay','LIVE_WITNESS')==proof,'READONLY_REPLAY_BYTES')
        bytes_result(auth(db,er,p,'unknown-observer-key'),'rejected','AUTH_NOT_VISIBLE'); db.sql(er,'COMMIT')
        report,_=call_host(boundary); require(counts(boundary)=={'attempt':1,'send_authorization':1,'send_outcome':0,'receipt':0}
                   and report['sends']==0,'HISTORICAL_BOUNDARY_RESENT')
        cases['new-key-repeat']['host_sends']=report['sends']
        db.sql(a,f"UPDATE {SCHEMA}.session_binding SET active=false WHERE session_id='{k12.sid(boundary[0])}' AND login_name='{exec_name}'")
        zero_sql('revoked-auth-replay',boundary,lambda:auth(db,er,p,'one-auth'),'rejected','UNAVAILABLE')
        db.sql(er,'BEGIN READ ONLY'); bytes_result(auth(db,er,p,'one-auth'),'rejected','AUTH_NOT_VISIBLE'); db.sql(er,'COMMIT')
        cases['revoked-auth-replay']['readonly_code']='AUTH_NOT_VISIBLE'
        db.sql(a,f"UPDATE {SCHEMA}.session_binding SET active=true WHERE session_id='{k12.sid(boundary[0])}' AND login_name='{exec_name}'")
        db.sql(a,f"UPDATE {SCHEMA}.runs SET stage='failed' WHERE run_id='{boundary[1]}'")
        require(zero_sql('terminal-historical-readback',boundary,lambda:auth(db,er,p,'one-auth'),'replay')==proof,'HISTORICAL_BYTES_LOST')
        db.sql(er,'BEGIN READ ONLY'); bytes_result(auth(db,er,p,'one-auth'),'rejected','AUTH_NOT_VISIBLE'); db.sql(er,'COMMIT')
        cases['terminal-historical-readback']['readonly_code']='AUTH_NOT_VISIBLE'
        db.sql(a,f"UPDATE {SCHEMA}.command_request SET result_frame='corrupt private authorization'::bytea "
                 f"WHERE session_id='{k12.sid(boundary[0])}' AND request_key='one-auth'")
        zero_sql('bad-auth-receipt',boundary,lambda:auth(db,er,p,'one-auth'),'rejected','AUTH_RECEIPT_INCONSISTENT')

        pre=new(); negative_host('precommit',pre,'precommit','AUTH_NOT_COMMITTED',window='K15_UNCOMMITTED')
        late=new()
        db.sql(a,f"""CREATE FUNCTION {SCHEMA}.k15_fail_commit() RETURNS trigger LANGUAGE plpgsql
            SET search_path=pg_catalog,pg_temp AS $x$
          BEGIN
            IF NOT EXISTS(SELECT FROM {SCHEMA}.effect e WHERE e.effect_id=NEW.effect_id AND e.state='authorized'
                AND NEW.request_digest=sha256(e.request_frame)) THEN RAISE EXCEPTION USING ERRCODE='P1502',MESSAGE='fixture did not see boundary'; END IF;
            RAISE EXCEPTION USING ERRCODE='P1501',MESSAGE='fixture rollback';
          END $x$;
          CREATE CONSTRAINT TRIGGER k15_fail_commit AFTER INSERT ON {SCHEMA}.send_authorization
              DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {SCHEMA}.k15_fail_commit()""")
        negative_host('late-rollback',late,None,'COMMIT_REFUSED',sqlstate='P1501')
        db.yes(observer,f"SELECT state='claimed' FROM {SCHEMA}.effect WHERE run_id='{late[1]}'",'PARTIAL_AUTHORIZED_STATE')
        db.sql(a,f'DROP TRIGGER k15_fail_commit ON {SCHEMA}.send_authorization; DROP FUNCTION {SCHEMA}.k15_fail_commit()')
        hidden=new(); negative_host('hidden-successful-commit',hidden,'hide-commit','COMMIT_ACK_UNAVAILABLE',authorized=1)
        report,_=call_host(hidden); require(report['sends']==0 and counts(hidden)['send_authorization']==1,'ACK_LOSS_RETRIED')
        negative_host('observer-identity-mismatch',new(),'observer-mismatch','OBSERVE_MISMATCH',authorized=1)
        negative_host('writer-nonidle',new(),'writer-nonidle','ACTIVE_CONNECTION',authorized=1,window='K15_NONIDLE')
        negative_host('observer-nonidle',new(),'observer-nonidle','ACTIVE_CONNECTION',authorized=1,window='K15_NONIDLE')
        negative_host('empty-authorization',new(),'empty-auth','AUTH_EMPTY')
        negative_host('actual-rollback-tag',new(),'abort-commit-tag','COMMIT_ROLLBACK_TAG')
        negative_host('observer-must-be-readonly',new(),'observer-readwrite','OBSERVE_NOT_READONLY',authorized=1)
        negative_host('late-nonidle',new(),'enter-nonidle','ACTIVE_CONNECTION',authorized=1,window='K15_NONIDLE')
        negative_host('lease-clock-cutoff',new(),'lease-clock-cutoff','PERMIT_EXPIRED',authorized=1)
        drop=new(); local,_=call_host(drop,fault='drop-local-result')
        require(local['code']=='LOCAL_RESULT_UNAVAILABLE' and local['status']==19 and local['sends']==1 and local['effects']==0
                and len(local['results'])==1 and local['results'][0]['completed'] is False
                and counts(drop)=={'attempt':1,'send_authorization':1,'send_outcome':0,'receipt':0},'DROPPED_LOCAL_RESULT_CLAIMED_SUCCESS')
        retry,_=call_host(drop); require(retry['sends']==0,'DROPPED_RESULT_RETRIED')
        cases['local-result-unobserved']={'entered':1,'completed':0,'receipts':0,'rerun_sends':0}
        clean_fault_args=args_for(model,clean,1)+['precommit']
        retired=subprocess.run(clean_fault_args,cwd=root,env=k11.pg_boot.dev_env(root),capture_output=True,timeout=10)
        require(retired.returncode==2 and not retired.stdout,'FAULT_ENABLED_IN_CLEAN_BINARY')
        cases['clean-rejects-fault-arg']={'exit_code':retired.returncode,'request_started':False}

        wrong_password=root/'wrong-agentd.pw'; k12.file_exclusive(wrong_password,b'wrong-password')
        argv=args_for(model,clean,1); argv[7]=wrong_password
        p=subprocess.run(argv,cwd=root,env=k11.pg_boot.dev_env(root),capture_output=True,timeout=10)
        require(p.returncode==1 and json.loads(p.stdout)['sends']==0,'SCRAM_WRONG_PASSWORD_ACCEPTED')
        cases['wrong-password']={'sends':0,'login_refused':True}
        db.sql(ev,f"SELECT * FROM {SCHEMA}.claim_effect_v1('{model[1]}','acl-test')",label='acl.evaluation.claim',expected='42501')
        db.sql(er,f"SELECT private_frame FROM {SCHEMA}.run_fact WHERE run_id='{model[1]}'",label='acl.execution.table',expected='42501')
        db.sql(er,f"SELECT * FROM {SCHEMA}.record_outcome_v1('{UUID(bytes=proof[37:53])}',1,7,1,'x'::bytea,'later')",
               label='scope.outcome_absent',expected='42883')
        db.sql(er,f"SELECT * FROM {SCHEMA}.settle_v1('{UUID(bytes=proof[37:53])}',1,7,1,'later')",
               label='scope.settle_absent',expected='42883')
        for table in ('send_outcome','receipt','entry','stream_head'):
            db.yes(observer,f'SELECT NOT EXISTS (SELECT FROM {SCHEMA}.{table})','OUT_OF_SCOPE_WRITE:'+table)
        sqlstates=db.states
    for f,sha in src_pins.items(): require(h((ROOT/f).read_bytes()).hex()==sha,'BUILD_SOURCE_DRIFT')
    require(len(cases)==39 and len(sqlstates)==5,'DENOMINATOR:'+str((len(cases),len(sqlstates))))
    return {'cases':cases,'sqlstates':sqlstates,'sources':src_pins,'k14_and_prerequisite_pins':pins,
            'offline':offline,'blood_bridge_sha256':BRIDGE_SHA,'blood_std_sha256':STD_SHA,'owned_postmaster_stopped':True}


def main():
    os.umask(0o077)
    ap=argparse.ArgumentParser(description=__doc__)
    names=('pgembed-source','native-install','policy-delivery','clang','rustc','engine-deps','wasm-tools','blood-kit')
    for name in names: ap.add_argument('--'+name,type=Path,required=True)
    ap.add_argument('--child',type=Path,help=argparse.SUPPRESS)
    args=ap.parse_args(); schema='v30-k1-5-effect-boundary-v1'
    try:
        if args.child:
            signal.signal(signal.SIGTERM,k11.close_on_timeout)
            os.environ.update(k13.env_for(args.child,args))
            print(k11.encoded(one(args,args.child)),end=''); return 0
        root=Path(tempfile.mkdtemp(prefix='pg30-k15-',dir=k11.TMP)); print(f'Private retained evidence: {root}',file=sys.stderr,flush=True)
        rounds=[]; binaries=[]
        for n in (1,2):
            sub=root/f'r{n}'; sub.mkdir(mode=0o700); sub.with_name(sub.name+'-denied').mkdir(mode=0o700)
            profile=sub/'offline.sb'; profile.write_text(k11.offline_profile(sub),encoding='utf-8')
            argv=[k11.SANDBOX,'-f',profile,Path(sys.executable).resolve(),'-B',THIS]
            for name in names: argv.extend(('--'+name,getattr(args,name.replace('-','_'))))
            rc,raw=k11.run_child([*argv,'--child',sub],sub); require(rc==0,'ROUND_FAILED:'+str(n)); rounds.append(json.loads(raw))
            binaries.append(json.loads((sub/'build-agentd/compiled-digests.json').read_bytes()))
        require(rounds[0]==rounds[1],'SEMANTIC_ROUND_DRIFT')
        print(k11.encoded({'status':'pass','schema':schema,'rounds':2,'observations':rounds[0],
                          'compiled_artifacts':binaries,'not_run':NOT_RUN}),end=''); return 0
    except (k11.pg_boot.GateError,ValueError,KeyError,OSError,subprocess.SubprocessError) as e:
        print(k11.encoded({'status':'fail','schema':schema,'reason':str(e) if isinstance(e,ValueError) else type(e).__name__,'not_run':NOT_RUN}),end=''); return 2


if __name__=='__main__':
    raise SystemExit(main())
