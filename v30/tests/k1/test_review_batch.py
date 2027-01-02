#!/usr/bin/env python3
"""K1.7 scoped production continuation check, not the final two-round gate."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
import shutil
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time
from uuid import UUID

import test_settle as k16

k15,k14,k13,k12,k11=k16.k15,k16.k14,k16.k13,k16.k12,k16.k11
ROOT,require,h,si,lit,SCHEMA=k16.ROOT,k16.require,k16.h,k16.si,k16.lit,k16.SCHEMA
SQL=ROOT/'v30/pg/migrations/0007_k1_review.sql'
NAMES=k16.NAMES
CONTEXT_SHARED=(ROOT/'v30/host/candidate/tools_context.c',ROOT/'v30/host/candidate/tools_context.h',ROOT/'v30/kernel/start/start_contract.c')
COMPONENTS={
    'tools-context-check':(*CONTEXT_SHARED,ROOT/'v30/tests/k1/tools_context_check.c'),
    'answer-evidence-check':(*CONTEXT_SHARED,ROOT/'v30/host/candidate/answer_evidence.c',ROOT/'v30/host/candidate/answer_evidence.h',
        ROOT/'v30/host/candidate/store.c',ROOT/'v30/host/candidate/store.h',ROOT/'v30/host/cli/local_io.c',
        ROOT/'v30/host/agentd/answer_store_port.c',ROOT/'v30/host/agentd/answer_store_port.h',
        ROOT/'v30/host/candidate/review_evidence.c',ROOT/'v30/host/candidate/review_evidence.h',
        ROOT/'v30/tests/k1/answer_evidence_check.c'),
}
PUBLICATION=(ROOT/'v30/host/candidate/published_reader.c',ROOT/'v30/host/candidate/published_reader.h')
AGENTD=ROOT/'v30/host/agentd'
sys.path.insert(0,str(AGENTD))
import candidate_generation as generation

ANSWER_CASES=('normal','ack','unknown','review-unknown','direct','optional-review','review-denied')
NOT_RUN=['draft_leakage_stage_gate','k1.7_dual_gate','k1.8','k2']


def build_candidate(args,root,bundle,clang,sdk):
    kit=args.blood_kit
    require(kit.is_absolute() and kit.resolve(strict=True)==kit and not kit.is_relative_to(ROOT)
            and not kit.is_relative_to(k11.TMP),'K17_UNSTABLE_BLOOD_KIT')
    compiler=kit/'bridge-blood'
    require(h(compiler.read_bytes()).hex()==k15.BRIDGE_SHA,'K17_BRIDGE_DRIFT')
    def tree_digest(directory):
        paths=sorted(directory.rglob('*'))
        require(not any(p.is_symlink() for p in paths),'K17_STD_SYMLINK')
        return h(b''.join(p.relative_to(directory).as_posix().encode()+b'\0'+h(p.read_bytes()) for p in paths if p.is_file())).hex()
    require(tree_digest(kit/'std')==k15.STD_SHA,'K17_STD_DRIFT')
    work=root/'sender-src'; home=root/'sender-home'; tmp=root/'sender-tmp'
    for p in (work,home,tmp): p.mkdir(mode=0o700)
    shutil.copytree(kit/'std',work/'std')
    require(tree_digest(work/'std')==k15.STD_SHA,'K17_STD_COPY_DRIFT')
    for name in ('agentd','scripted_model','readonly_tools'):
        (work/name).mkdir(mode=0o700)
    rendered=generation.render()
    for name,data in rendered.items():
        package='scripted_model' if name=='answer_owner.blood' else 'agentd'
        k12.file_exclusive(work/package/name,data)
    for name in ('scripted_model','readonly_tools'):
        for file in ('owner.blood','package.blood'):
            k12.file_exclusive(work/name/file,(generation.OWNERS/name/file).read_bytes())
    k12.file_exclusive(work/'workspace.blood',b'Workspace { members: ["std", "agentd", "scripted_model", "readonly_tools"] }\n')
    env={'HOME':str(home),'TMPDIR':str(tmp),'PATH':f'{clang.parent}:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin',
         'LC_ALL':'C','BLOOD_CC':str(clang),'BLOOD_OFFLINE':'1','BLOOD_TOOLCHAIN':'local','BLOOD_JOBS':'2'}
    def run(label,*argv):
        with (root/('k17-'+label+'.log')).open('xb') as log:
            proc=subprocess.run(argv,cwd=work,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=240)
        require(proc.returncode==0,'K17_AGENTD_BUILD:'+label)
    header,lib=work/'k15.h',work/'libagentd.a'
    run('check',compiler,'check','agentd','--offline')
    run('lint',compiler,'lint','agentd')
    run('build',compiler,'build','agentd','--dev','--offline','--emit','staticlib','--emit-header',header,'-o',lib)
    pg_lib=bundle/'lib/libpq.5.dylib'
    srcs=[p for p in COMPONENTS['answer-evidence-check'] if p.suffix=='.c' and p.parent!=ROOT/'v30/tests/k1']
    srcs += [ROOT/'v30/host/cli/artifact_store.c',PUBLICATION[0]]
    flags=[clang,'-std=c17','-D_DARWIN_C_SOURCE','-Wall','-Wextra','-Werror','-Wno-deprecated-declarations',
           '-isysroot',sdk,'-mmacosx-version-min=26.0','-I',work,'-I',AGENTD,'-I',bundle/'include',
           '-I',ROOT/'v30/host/cli','-I',ROOT/'v30/kernel/start','-I',ROOT/'v30/host/candidate']
    bins={}
    for name,extras in (('agentd-candidate',()),('agentd-candidate-gate',('-DK15_TEST_GATE',))):
        output=root/name
        run('link-'+name,*flags,*extras,work/'agentd/host.c',*srcs,lib,pg_lib,'-o',output)
        lines=subprocess.check_output(['/usr/bin/otool','-L',output],env=env,timeout=10).decode().splitlines()[1:]
        links=[line.strip().split(' (compatibility version ',1)[0] for line in lines]
        pg=[Path(d) for d in links if 'libpq' in d]
        require(len(pg)==1 and pg[0].is_absolute() and pg[0].resolve(strict=True)==pg_lib
                and all(d.startswith(('/usr/lib/','/System/Library/')) or d==str(pg[0]) for d in links),'K17_AGENTD_LIBPQ_LINK')
        bins[name]=h(output.read_bytes()).hex()
    require(len(set(bins.values()))==2,'K17_AGENTD_FAULT_ARTIFACT_NOT_DISTINCT')
    return bins,{name:h(data).hex() for name,data in rendered.items()}



def build(args,root):
    k16.build(args,root)
    bundle,clang,sdk,_,_,_=k13.inputs(args)
    env=k11.pg_boot.dev_env(root)
    paths={SQL,Path(__file__).resolve(),Path(generation.__file__).resolve(),generation.INCLUDE,generation.MODEL,
           *(AGENTD/name for name in generation.BASE),*(p for sources in COMPONENTS.values() for p in sources),*PUBLICATION}
    pins={p.relative_to(ROOT).as_posix():h(p.read_bytes()).hex() for p in paths}
    binaries={}
    for name,sources in COMPONENTS.items():
        target=root/name
        linked_lib=bundle/'lib/libpq.5.dylib' if name=='answer-evidence-check' else None
        extra=['-I',bundle/'include',linked_lib] if linked_lib else []
        result=subprocess.run([clang,'-std=c17','-D_DARWIN_C_SOURCE','-Wall','-Wextra','-Werror','-Wno-deprecated-declarations',
            '-isysroot',sdk,'-mmacosx-version-min=26.0','-I',ROOT/'v30/host/candidate','-I',ROOT/'v30/kernel/start',
            '-I',ROOT/'v30/host/cli','-I',ROOT/'v30/host/agentd',*[p for p in sources if p.suffix=='.c'],*extra,'-o',target],
            cwd=root,env=env,capture_output=True,timeout=45)
        k12.file_exclusive(root/(name+'.build.log'),result.stdout+result.stderr)
        require(result.returncode==0,'CANDIDATE_COMPONENT_COMPILER:'+name)
        if linked_lib:
            links=subprocess.check_output(['/usr/bin/otool','-L',target],env=env,timeout=10).decode().splitlines()[1:]
            deps=[line.strip().split(' (compatibility version ',1)[0] for line in links]
            pg_libs=[Path(d) for d in deps if 'libpq' in d]
            require(len(pg_libs)==1 and pg_libs[0].is_absolute() and pg_libs[0].resolve(strict=True)==linked_lib
                    and all(d.startswith(('/usr/lib/','/System/Library/')) or d==str(pg_libs[0]) for d in deps),'K17_RECORD_PORT_LINK')
        binaries[name]=h(target.read_bytes()).hex()
    sender,rendered=build_candidate(args,root,bundle,clang,sdk)
    k12.file_exclusive(root/'k17-component-manifest.json',k11.encoded({'source_pins':pins,'binaries':binaries,'sender':sender,'rendered':rendered}).encode())


def one(args,root,built):
    bundle,_,_,leaves,pins,_=k13.inputs(args)
    dedicated=args.answer_case not in ('direct','optional-review')
    denied=args.answer_case=='review-denied'
    review_step=int(dedicated)
    review_tokens=1024*review_step
    if args.answer_case in ('ack','review-unknown','optional-review','review-denied'):
        # Both release Wasm artifacts were pinned and checked by inputs().
        leaves=[(args.policy_delivery/'review.wasm').read_bytes(),*leaves[1:]]
    manifest=json.loads((built/'source-and-build.json').read_bytes())
    require(manifest['prerequisites']==pins and all(h((ROOT/p).read_bytes()).hex()==sha for p,sha in manifest['sources'].items())
            and all(h((built/p).read_bytes()).hex()==sha for p,sha in manifest['artifacts'].items()),'INPUT_DRIFT')
    offline=k11.witness(root,root.with_name(root.name+'-denied'))
    require(offline=={'inet_denials':8,'private_unix':True,'outside_unix_denied':True},'OFFLINE_BOUNDARY')
    env=k11.pg_boot.dev_env(root)
    components=json.loads((built/'k17-component-manifest.json').read_bytes())
    require(set(components['binaries'])==set(COMPONENTS) and set(components['sender'])=={'agentd-candidate','agentd-candidate-gate'} and
            components['rendered']=={name:h(data).hex() for name,data in generation.render().items()} and
            all(h((built/p).read_bytes()).hex()==sha for p,sha in (components['binaries']|components['sender']).items()) and
            all(h((ROOT/p).read_bytes()).hex()==sha for p,sha in components['source_pins'].items()),'K17_COMPONENT_INPUT_DRIFT')
    private_fixture=root/'private-evidence-object'; private_fixture.mkdir(mode=0o700)
    for name in COMPONENTS:
        extra=[private_fixture] if name=='answer-evidence-check' else []
        check=subprocess.run([built/name,*extra],cwd=root,env=env,capture_output=True,timeout=10)
        k12.file_exclusive(root/(name+'.stdout'),check.stdout); k12.file_exclusive(root/(name+'.stderr'),check.stderr)
        require(check.returncode==0 and b'K17 private canary draft' not in check.stdout+check.stderr,'COMPILED_COMPONENT:'+name)
    pg=root/'pg'; pg.mkdir(mode=0o700)
    sources=components['source_pins']
    pre_checks=[]
    with k11.cluster(pg,bundle,args.native_install) as (db,a,admin_pw):
        db.sql(a,'CREATE EXTENSION pgagent_blood')
        for p in (k11.MIGRATION,k12.SQL,k13.SQL,k14.SQL,k15.SQL): db.sql(a,'BEGIN;\n'+p.read_text()+'\nCOMMIT',label=p.name)
        migration=SQL.read_text()
        db.sql(a,'BEGIN;\n'+migration+'\nCOMMIT',label='install.missing_0006',expected='55000',field=('M','K17_REQUIRES_0006'))
        db.sql(a,'ROLLBACK')
        db.sql(a,'BEGIN;\n'+k16.SQL.read_text()+'\nCOMMIT',label=k16.SQL.name)
        db.sql(a,f'BEGIN; ALTER TABLE {SCHEMA}.send_outcome ADD CONSTRAINT k17_test_surplus CHECK (octet_length(evidence_bytes)>0);\n'
                 +migration+'\nCOMMIT',label='install.ambiguous_evidence_check',expected='55000',field=('M','K17_EXPECTS_0006_EVIDENCE_CHECK'))
        db.sql(a,'ROLLBACK')
        db.yes(a,f"SELECT to_regclass('{SCHEMA}.candidate_private') IS NULL AND NOT EXISTS "
                 "(SELECT FROM pg_constraint WHERE conname='k17_test_surplus')",'INSTALL_REJECTION_NOT_ATOMIC')
        db.sql(a,'BEGIN;\n'+migration+'\nCOMMIT',label=SQL.name)
        obs=db.connect('postgres','k11_install',admin_pw)
        cmd='k17_cmd'; cmd_pw=db.create_login(a,cmd,k11.GROUPS['command']); k12.file_exclusive(root/(cmd+'.pw'),cmd_pw.encode())
        ev_name='k17_eval'; ev_pw=db.create_login(a,ev_name,k11.GROUPS['evaluation']); ev=db.connect('postgres',ev_name,ev_pw)
        ex='k17_exec'; ex_pw=db.create_login(a,ex,k11.GROUPS['execution']); secret=root/'owner.pw'; k12.file_exclusive(secret,ex_pw.encode())
        abi=k14.DeployedGate(db,a,root,built/'build',leaves); abi.provision(1,cmd)
        sid,principal=k12.sid(1),k12.sid(101)
        db.sql(a,f"INSERT INTO {SCHEMA}.session_binding SELECT '{sid}','{principal}',oid,rolname,true FROM pg_roles WHERE rolname IN ('{ex}','{ev_name}');"
                 f"INSERT INTO {SCHEMA}.execution_owner SELECT '{sid}',oid,rolname,'{k12.sid(1001)}',7 FROM pg_roles WHERE rolname='{ex}'")
        data=(b'K1.7 closed reviewer denial fixture 2' if denied else b'K1.7 exact production batch integration'); n=1
        run=abi.once(n,'start',login=cmd,payload=abi.input('input',data),mask='3')['run_id']
        graph=db.scalar(obs,f"SELECT encode(artifact_digest,'hex') FROM {SCHEMA}.run_pin WHERE run_id='{run}' AND consumer='agent' AND requirement='bundle'")
        # Static owner provisioning only; no fixture writes a point, offer, or owner result.
        db.sql(a,f"INSERT INTO {SCHEMA}.accept_profile (run_id,bundle_digest,review_required,tool_cap) VALUES ('{run}',decode('{graph}','hex'),{str(dedicated).lower()},2)")
        env=k11.pg_boot.dev_env(root)|{'PGHOSTADDR':'127.0.0.1','PGSERVICE':'not-admitted'}
        dispatch=built/manifest['dispatch']; normal=built/manifest['normal_runner']
        owner_fault={'normal':(), 'ack':('answer-hide-settle-ack',), 'unknown':('answer-unknown',),
                     'review-unknown':('review-unknown',), 'direct':(), 'optional-review':(), 'review-denied':()}[args.answer_case]
        sender=built/('agentd-candidate-gate' if owner_fault else 'agentd-candidate')
        counter=0
        def invoke(argv,proof=None,*,expected_exit=0):
            nonlocal counter
            counter+=1
            result=subprocess.run(argv,input=proof,capture_output=True,cwd=root,env=env,timeout=20)
            k12.file_exclusive(root/f'output-{counter}.json',result.stdout); k12.file_exclusive(root/f'output-{counter}.log',result.stderr)
            require(result.returncode==expected_exit and b'K17 private candidate' not in result.stdout+result.stderr,
                    'PORT_EXIT_OR_PRIVATE_LEAK:'+Path(argv[0]).name+':'+str(result.returncode)); return json.loads(result.stdout)
        def owner(limit):
            report=invoke([sender,abi.workspace[n][0],run,db.sock,k11.PORT,'postgres',ex,secret,str(limit),*owner_fault])
            require(report['sends']==report['effects']==limit and report['trap']==0 and report['receipts']==0,'ACTUAL_OWNER_COUNT')
            require(len(report['results'])==limit and all(o['completed'] and not o['business_error'] for o in report['results']),'OWNER_OUTCOME')
            return report['results']
        def port(op,key,body):
            result=invoke([built/'settle',op,key,db.sock,k11.PORT,'postgres',ex,secret],body)
            require(result['status']=='accepted','SETTLEMENT_OPERATION:'+op); return bytes.fromhex(result['frame'])
        def ingest_and_settle(o,key):
            eid=UUID(o['effect']).bytes; dig=bytes.fromhex(o['request_sha256']); ordinal=si(o['ordinal'],4)
            identity=port('identity','lookup',eid+si(1,4))
            observed=b'K16L\x01'+eid+dig+ordinal+bytes([o['kind']])+si(o['operand'],4)+si(o['value'],4)+b'\x00\x01'
            outcome=port('ingest','record-'+key,observed); receipt=port('settle','settle-'+key,identity)
            require(identity[85:]==dig and identity[45:49]==ordinal and receipt[117:149]==outcome[118:],'RECEIPT_TUPLE')
            return receipt
        def native(p,raw,allowed=('selection',None)):
            nonlocal ev
            require(db.transactionStatus(ev)==0,'EVALUATOR_NOT_IDLE'); db.connections.remove(ev); db.finish(ev)
            state=k14.runner(db,a,abi,n,p,normal,dispatch,env,raw,allowed=allowed)
            ev=db.connect('postgres',ev_name,ev_pw); return state
        first,claim=k14.claimant(db,a,ev,run)
        next_state=native(first,claim)
        k15.bytes_result(db.sql(ev,first.query('accept-start',state=next_state)),'accepted')
        model=owner(1)[0]; initial=ingest_and_settle(model,'start'); require(initial[-8:]==si(2,8),'INITIAL_SUCCESSOR')
        seq,body=db.sql(obs,f"SELECT fact_seq,encode(private_frame,'hex') FROM {SCHEMA}.run_fact WHERE run_id='{run}' AND kind='model-batch'")[0]
        db.sql(ev,f"SELECT {SCHEMA}.k17_batch_seed('{run}',{seq},decode('{body}','hex'))",label='acl.batch_seed',expected='42501')
        db.sql(ev,f"SELECT * FROM {SCHEMA}.k17_claim_started('{run}',1,'x')",label='acl.old_claim',expected='42501')
        # A committed-looking point with altered predecessor bytes may not mint a try.
        db.sql(a,f"UPDATE {SCHEMA}.run_fact SET private_frame=private_frame||'x'::bytea WHERE run_id='{run}' AND fact_seq={seq}")
        before=k15.databases(db,obs,run)
        k15.bytes_result(k13.claim(db,ev,run,'bad-predecessor',2),'rejected','BAD_PREDECESSOR')
        require(k15.databases(db,obs,run)==before,'BAD_PREDECESSOR_WROTE')
        db.sql(a,f"UPDATE {SCHEMA}.run_fact SET private_frame=decode('{body}','hex') WHERE run_id='{run}' AND fact_seq={seq}")
        before=k15.databases(db,obs,run)
        k15.bytes_result(k13.claim(db,ev,run,'claim-one',2),'conflict','CONFLICT')
        require(k15.databases(db,obs,run)==before,'CROSS_POINT_KEY_WROTE')
        p1=k13.decode_reply(k13.claim(db,ev,run,'batch-first',2),'accepted')
        before=k15.databases(db,obs,run)
        require(k13.decode_reply(k13.claim(db,ev,run,'batch-first',2),'replay')==p1 and k15.databases(db,obs,run)==before,'LATER_REPLAY_WROTE')
        p2=k13.decode_reply(k13.claim(db,ev,run,'batch-second',2),'accepted')
        require((p1[5],p2[5])==(1,2) and p1[6:]==p2[6:],'NEW_TRY_CHANGED_FREEZE')
        k15.bytes_result(k13.claim(db,ev,run,'batch-third',2),'rejected','TRY_LIMIT')
        fields=k13.ref.inspect(p2[38:]); seed=model['operand']; offer=fields[20][0][0]
        require(seed%4==(2 if denied else 0),'REVIEW_FIXTURE_CLASS')
        require(fields[19]==((1,int(seq),'',False),) and fields[20]==((offer,(1,int(seq)),1),)
                and fields[18][:2]==(6-review_step,3072-review_tokens),'WRONG_POLICY_PROJECTION_OR_FREE_BUDGET')
        expected_args=(bytes([seed%4]),bytes([(seed+1)%4]))
        rows=db.sql(obs,f"SELECT ordinal,slot,encode(target_digest,'hex'),encode(argument,'hex') FROM {SCHEMA}.batch_member "
                        f"WHERE (run_id,point_no,offer_id)=('{run}',2,{offer}) ORDER BY ordinal")
        require(rows==[[str(i),str(i+2),h(leaves[i+1]).hex(),expected_args[i-1].hex()] for i in (1,2)],'BAD_PRODUCTION_MEMBER_BINDINGS')
        wire=b'K14O\x01'+si(offer,4)+b'\x01'+si(fields[16],8)+b'\x01\x00'+h(bytes.fromhex(body))+si(int(seq),4)+si(2,4)
        wire+=b''.join(k14.member_wire(i,i+2,h(leaves[i+1]),expected_args[i-1]) for i in (1,2))
        require(h(b'K13L\x01'+si(1,4)+wire)==fields[14],'MODEL_BATCH_OFFER_DIGEST')
        # Unlike the frozen point-one helper, the charge oracle is scoped to point 2.
        charges=[x[0] for x in db.sql(obs,f"SELECT encode(charge_frame,'hex') FROM {SCHEMA}.evaluation WHERE run_id='{run}' AND point_no=2 ORDER BY try_no")]
        require(charges==[k14.charge(h(leaves[1]),i,p2[6:38],fields[14]).hex() for i in (1,2)],'LATER_CHARGE_MISMATCH')
        batch=k14.Point(run,2,fields[7],2,p2[6:38],p2[38:],fields[9],offer)
        st=native(batch,p2)
        accepted=k15.bytes_result(db.sql(ev,batch.query('accept-batch',state=st)),'accepted')
        require(int.from_bytes(accepted[38:42])==2,'BATCH_NOT_ACCEPTED')
        effects=owner(2)
        require([(o['ordinal'],o['kind'],o['operand']) for o in effects]==[(1,3,seed%4),(2,4,(seed+1)%4)],'AUTHORISED_TOOL_SCOPE')
        receipts={o['ordinal']:ingest_and_settle(o,str(o['ordinal'])) for o in reversed(effects)}
        seq,wire=db.sql(obs,f"SELECT fact_seq,encode(private_frame,'hex') FROM {SCHEMA}.run_fact WHERE run_id='{run}' AND kind='tools-done'")[0]
        got=k16.decode_next(bytes.fromhex(wire)); require([str(UUID(bytes=row[1])) for row in got]==[o['effect'] for o in effects],'TOOLS_DONE_ORDER')
        tools_context=f"{SCHEMA}.k17_tools_context('{run}',3)"
        context=b'K17T\x01'+UUID(run).bytes+si(2,8)+si(int(seq),8)+si(2,4)
        for o in effects:
            context+=si(o['ordinal'],4)+bytes([o['kind'],1+o['business_error']])+si(o['operand'],4)+si(o['value'],4) \
                +bytes.fromhex(o['request_sha256'])+h(receipts[o['ordinal']])
        require(len(context)==197 and db.scalar(obs,f"SELECT encode({tools_context},'hex')")==context.hex(),'AUTHORISED_TOOL_CONTEXT')
        deadline_ms=int(db.scalar(obs,f"SELECT floor(extract(epoch FROM deadline)*1000)::bigint FROM {SCHEMA}.runs WHERE run_id='{run}'"))
        answer_offer=f"{SCHEMA}.k17_answer_offer('{run}',3,4294967295)"
        expected_offer=b'K17O\x01'+si(4294967295,4)+b'\x00\x00'+si(3,8)+si(int(seq),4)+h(leaves[1])+h(context)+si(deadline_ms,8)
        require(len(expected_offer)==95 and db.scalar(obs,f"SELECT encode({answer_offer},'hex')")==expected_offer.hex(),'BOUND_ANSWER_OFFER')
        db.sql(ev,'SELECT '+tools_context,label='acl.tools_context',expected='42501')
        db.sql(ev,'SELECT '+answer_offer,label='acl.answer_offer',expected='42501')
        db.yes(obs,f"SELECT {SCHEMA}.k17_tools_context('{run}',2) IS NULL AND {SCHEMA}.k17_answer_offer('{run}',3,4294967296) IS NULL",'OTHER_POINT_OR_ID_ACCEPTED')
        db.sql(a,f"UPDATE {SCHEMA}.run_fact SET private_frame=private_frame||'x'::bytea WHERE run_id='{run}' AND fact_seq={seq}")
        db.yes(obs,f"SELECT {tools_context} IS NULL AND {answer_offer} IS NULL",'TAMPERED_TOOLS_FACT_ACCEPTED')
        db.sql(a,f"UPDATE {SCHEMA}.run_fact SET private_frame=decode('{wire}','hex') WHERE run_id='{run}' AND fact_seq={seq}")
        first_eid=effects[0]['effect']
        db.sql(a,f"UPDATE {SCHEMA}.receipt SET settlement_frame={lit(receipts[2])} WHERE effect_id='{first_eid}'")
        db.yes(obs,f"SELECT {tools_context} IS NULL",'SUBSTITUTED_SIBLING_RECEIPT_ACCEPTED')
        db.sql(a,f"UPDATE {SCHEMA}.receipt SET settlement_frame={lit(receipts[1])} WHERE effect_id='{first_eid}'")
        require(db.scalar(obs,f"SELECT encode({tools_context},'hex')")==context.hex(),'CONTEXT_RESTORE_CHANGED')
        db.sql(a,f"UPDATE {SCHEMA}.batch_member SET argument=argument||'x'::bytea WHERE run_id='{run}' AND point_no=2 AND ordinal=1")
        db.yes(obs,f"SELECT {tools_context} IS NULL",'NONCANONICAL_TOOL_ARGUMENT_ACCEPTED')
        db.sql(a,f"UPDATE {SCHEMA}.batch_member SET argument={lit(expected_args[0])} WHERE run_id='{run}' AND point_no=2 AND ordinal=1")
        db.sql(a,f"UPDATE {SCHEMA}.runs SET stage='stopping' WHERE run_id='{run}'")
        db.yes(obs,f"SELECT {answer_offer} IS NULL AND {tools_context} IS NOT NULL",'STOPPING_OFFER_OR_LOST_HISTORY')
        db.sql(a,f"UPDATE {SCHEMA}.runs SET stage='deciding' WHERE run_id='{run}'")
        db.yes(obs,f"SELECT {answer_offer} IS NOT NULL",'CURRENT_OFFER_NOT_RESTORED')
        require(k14.totals(db,obs,batch)=={'steps':[8,4+review_step,3,0,1+review_step],
                                           'tokens':[4096,1024+review_tokens,1024,0,review_tokens],
                                           'tool_calls':[2,2,2,0,0]},'BUDGET_DRIFT')
        db.sql(ev,f"SELECT * FROM {SCHEMA}.k17_accept_legacy('{run}',3,1,1,decode('00','hex'),decode('00','hex'),0,decode('','hex'),'x')",
               label='acl.old_accept',expected='42501')
        db.sql(ev,f"SELECT left_ms FROM {SCHEMA}.answer_freeze WHERE run_id='{run}'",label='acl.answer_freeze',expected='42501')
        c1=k13.decode_reply(k13.claim(db,ev,run,'answer-first',3),'accepted')
        require(k13.decode_reply(k13.claim(db,ev,run,'answer-first',3),'replay')==c1,'ANSWER_CLAIM_REPLAY')
        c2=k13.decode_reply(k13.claim(db,ev,run,'answer-second',3),'accepted')
        require((c1[5],c2[5])==(1,2) and c1[6:]==c2[6:],'ANSWER_TRY_CHANGED_FRAME')
        k15.bytes_result(k13.claim(db,ev,run,'answer-third',3),'rejected','TRY_LIMIT')
        af=k13.ref.inspect(c2[38:]); aid=af[20][0][0]
        p3=k14.Point(run,3,af[7],2,c2[6:38],c2[38:],af[9],aid)
        require(af[19]==((2,int(seq),'',False),) and af[20]==((aid,(0,0),1),)
                and af[18][:2]==(4-review_step,3072-review_tokens) and af[13] is None,'ANSWER_FROZEN_PROJECTION')
        actual_offer=expected_offer[:5]+si(aid,4)+expected_offer[9:]
        require(af[14]==h(b'K13L\x01'+si(1,4)+actual_offer),'ANSWER_OFFER_COMMITMENT')
        state=native(p3,c2)
        before=k15.databases(db,obs,run)
        older=k14.Point(run,3,af[7],1,c1[6:38],c1[38:],af[9],aid)
        k15.bytes_result(db.sql(ev,older.query('answer-stale',state=state)),'rejected','STALE_TRY')
        k15.bytes_result(db.sql(ev,p3.query('answer-wrong-offer',state=state,offer=aid+1)),'rejected','BAD_OFFER')
        k15.bytes_result(db.sql(ev,p3.query('answer-wrong-policy',state=state,policy=h(b'wrong policy'))),'rejected','BAD_LOADED_POLICY')
        k15.bytes_result(db.sql(ev,p3.query('answer-wrong-binding',state=state,binding=h(b'wrong binding'))),'rejected','BAD_BINDING')
        require(k15.databases(db,obs,run)==before,'REJECTED_ANSWER_WROTE')
        pre_checks.append('answer-wrong-offer-policy-binding-stale-try')
        accepted_answer=k15.bytes_result(db.sql(ev,p3.query('accept-answer',state=state)),'accepted')
        answer_effect=UUID(bytes=accepted_answer[42:])
        require(accepted_answer[:42]==b'K14R\x01\x01'+p3.binding+si(1,4),'ANSWER_ACCEPT_RECEIPT')
        expected_body=b'K17Q\x01'+actual_offer+context
        expected_request=b'K14Q\x01'+p3.binding+h(actual_offer)+b'\x00'+si(1,4)+si(len(expected_body),4)+expected_body
        require(bytes.fromhex(db.scalar(obs,f"SELECT encode(request_frame,'hex') FROM {SCHEMA}.effect WHERE effect_id='{answer_effect}' AND state='ready'"))==expected_request,
                'ANSWER_EFFECT_BOUND_INPUT')
        material=f"{SCHEMA}.k17_answer_material('{run}','{answer_effect}')"
        starter=bytes.fromhex(db.scalar(obs,f"SELECT encode(private_frame,'hex') FROM {SCHEMA}.run_fact WHERE run_id='{run}' AND fact_seq=1"))
        input_pin=bytes.fromhex(db.scalar(obs,f"SELECT encode(pin_frame,'hex') FROM {SCHEMA}.run_pin WHERE run_id='{run}' AND requirement='input'"))
        expected_material=h(expected_request)+starter+input_pin[55:71]+bytes.fromhex(graph)+b''.join(h(x) for x in leaves) \
            +si(len(expected_request),4)+expected_request
        live_payload=f"{SCHEMA}.k17_answer_send_payload('{run}','{answer_effect}')"
        require(len(expected_material)==705 and
                db.scalar(obs,f"SELECT encode({material},'hex')")==expected_material.hex() and
                db.scalar(obs,f"SELECT encode({live_payload},'hex')")==expected_material.hex(),'EXACT_ANSWER_BOUNDARY_MATERIAL')
        db.sql(ev,'SELECT '+material,label='acl.answer_material',expected='42501')
        db.sql(ev,'SELECT '+live_payload,label='acl.answer_send_payload',expected='42501')
        db.sql(a,f"BEGIN; UPDATE {SCHEMA}.budget_hold SET held=0,released=1 WHERE (run_id,point_no,ordinal,purpose,unit)=('{run}',3,1,'member','steps');"
                 f"UPDATE {SCHEMA}.run_budget SET held=held-1,released=released+1 WHERE (run_id,unit)=('{run}','steps'); COMMIT")
        db.yes(obs,f"SELECT {material} IS NOT NULL AND {live_payload} IS NULL",'RELEASED_ANSWER_HOLD_STILL_EXECUTABLE')
        db.sql(a,f"BEGIN; UPDATE {SCHEMA}.budget_hold SET held=1,released=0 WHERE (run_id,point_no,ordinal,purpose,unit)=('{run}',3,1,'member','steps');"
                 f"UPDATE {SCHEMA}.run_budget SET held=held+1,released=released-1 WHERE (run_id,unit)=('{run}','steps'); COMMIT")
        db.sql(a,f"UPDATE {SCHEMA}.effect SET request_frame=substring(request_frame FROM 1 FOR 374)||'x'::bytea WHERE effect_id='{answer_effect}'")
        db.yes(obs,f"SELECT {material} IS NULL",'ALTERED_ANSWER_REQUEST_ACCEPTED')
        db.sql(a,f"UPDATE {SCHEMA}.effect SET request_frame={lit(expected_request)} WHERE effect_id='{answer_effect}'")
        require(db.scalar(obs,f"SELECT encode({material},'hex')")==expected_material.hex(),'ANSWER_MATERIAL_CHANGED_ON_RESTORE')
        # Only the candidate generation may claim p3; absence of the original
        # authorization cannot be rescued by valid-looking descriptor bytes.
        descriptor=db.scalar(obs,f"SELECT encode({SCHEMA}.k17_candidate_descriptor('{run}',1,'{answer_effect}',25,sha256('private-test'::bytea)),'hex')")
        dbytes=bytes.fromhex(descriptor)
        candidate=b'K17E\x01'+answer_effect.bytes+UUID(run).bytes+si(3,8)+si(1,4)*2+UUID(k12.sid(1001)).bytes \
            +si(7,8)+si(1,8)+h(expected_request)+b'\x01'+si(len(dbytes),4)+dbytes
        db.yes(obs,f"SELECT {SCHEMA}.k17_candidate_evidence('{answer_effect}',1,{lit(candidate)}) IS NULL",'UNAUTHORISED_CANDIDATE_PROOF')
        db.sql(ev,f"SELECT {SCHEMA}.k17_candidate_evidence('{answer_effect}',1,{lit(candidate)})",label='acl.candidate_evidence',expected='42501')
        after=k15.databases(db,obs,run)
        require(k15.bytes_result(db.sql(ev,p3.query('accept-answer',state=state)),'replay')==accepted_answer
                and k15.databases(db,obs,run)==after,'ANSWER_ACCEPT_DOUBLE_RESERVE')
        k15.bytes_result(db.sql(ev,p3.query('accept-answer-changed',state=state+b'x')),'conflict','PROPOSAL_CONFLICT')
        require(k15.databases(db,obs,run)==after,'CHANGED_ANSWER_PROPOSAL_WROTE')
        require(k15.bytes_result(db.sql(ev,p3.query('accept-answer-alias',state=state)),'replay')==accepted_answer,'ANSWER_ALIAS_RECEIPT')
        alias_state=k15.databases(db,obs,run)
        require([t for t in after if after[t]!=alias_state[t]]==['command_request']
                and len(alias_state['command_request'])==len(after['command_request'])+1,'ANSWER_ALIAS_NOT_TRANSPORT_ONLY')
        after=alias_state
        require(k14.totals(db,obs,p3)=={'steps':[8,5+review_step,3,0,2+review_step],
                                         'tokens':[4096,2048+review_tokens,1024,0,1024+review_tokens],
                                         'tool_calls':[2,2,2,0,0]},'ANSWER_BUDGET_DRIFT')
        exec_conn=db.connect('postgres',ex,ex_pw)
        k15.bytes_result(k15.claim(db,exec_conn,run,'answer-sender-not-wired'),'rejected','ACTION_BLOCKED')
        qrec=f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.record_outcome_v1('{answer_effect}',1,7,1,{lit(candidate)},'unobserved-candidate')"
        qset=f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.settle_v1('{answer_effect}',1,7,1,'unobserved-settlement')"
        k15.bytes_result(db.sql(exec_conn,qrec),'rejected','STALE_ATTEMPT')
        k15.bytes_result(db.sql(exec_conn,qset),'rejected','STALE_ATTEMPT')
        db.sql(ev,qrec,label='acl.answer_record',expected='42501')
        db.sql(ev,qset,label='acl.answer_settle',expected='42501')
        db.sql(exec_conn,f"SELECT descriptor FROM {SCHEMA}.candidate_private",label='acl.candidate_descriptor_rows',expected='42501')
        db.sql(exec_conn,f"SELECT evidence_bytes FROM {SCHEMA}.send_outcome",label='acl.candidate_outcome_rows',expected='42501')
        db.sql(exec_conn,f"SELECT private_frame FROM {SCHEMA}.run_fact",label='acl.candidate_fact_rows',expected='42501')
        db.sql(ev,f"SELECT * FROM {SCHEMA}.k17_candidate_anchor('{run}')",label='acl.candidate_anchor',expected='42501')
        require(k15.databases(db,obs,run)==after,'UNAUTHORISED_CANDIDATE_MUTATED_RUNTIME')
        db.yes(obs,f"SELECT NOT EXISTS (SELECT FROM {SCHEMA}.entry) AND NOT EXISTS (SELECT FROM {SCHEMA}.candidate_private) "
                   f"AND NOT EXISTS (SELECT FROM {SCHEMA}.decision WHERE run_id='{run}' AND point_no=4)",'PREMATURE_DISCLOSURE')
        is_unknown=args.answer_case=='unknown'
        cmdline=[sender,abi.workspace[n][0],run,db.sock,k11.PORT,'postgres',ex,secret,'1',*owner_fault]
        answer_report=invoke(cmdline,expected_exit=int(is_unknown))
        require(answer_report['sends']==1 and answer_report['effects']==int(not is_unknown)
                and answer_report['receipts']==int(not is_unknown) and answer_report['trap']==0
                and answer_report['answer_readbacks']==int(args.answer_case=='ack'),'ONE_ACTUAL_ANSWER_INVOCATION')
        actual,=answer_report['results']
        require(actual['effect']==str(answer_effect) and actual['kind']==5 and actual['ordinal']==1
                and actual['request_sha256']==h(expected_request).hex() and actual['writer_status']==actual['observer_status']==0
                and actual['completed'] is not is_unknown,'ANSWER_SEND_BOUNDARY')
        ident=k15.bytes_result(db.sql(exec_conn,f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.settlement_identity_v1('{answer_effect}',1)"),'accepted')
        require(ident==b'K16I\x01'+candidate[5:117],'ANSWER_IDENTITY_DRIFT')
        record_key='o17-'+answer_effect.hex; settle_key='s17-'+answer_effect.hex
        read_settle=f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.settle_v1('{answer_effect}',1,7,1,'{settle_key}')"
        seed_outcomes=db.sql(obs,f"SELECT outcome_kind,encode(evidence_bytes,'hex') FROM {SCHEMA}.send_outcome WHERE effect_id='{answer_effect}'")
        require(len(seed_outcomes)==1,'ANSWER_OUTCOME_COUNT')
        outcome_kind,wire_hex=seed_outcomes[0]; actual_wire=bytes.fromhex(wire_hex)
        expected_record=b'K16O\x01'+ident[5:]+actual_wire[117:118]+h(actual_wire)
        db.yes(obs,f"SELECT EXISTS (SELECT FROM {SCHEMA}.command_request WHERE session_id='{sid}' "
                   f"AND request_key='{record_key}' AND operation='record_outcome' "
                   f"AND request_frame={lit(actual_wire)} AND result_frame={lit(expected_record)})",'ANSWER_RECORD_KEY_SCOPE')
        candidate_root=Path(abi.workspace[n][0])/'candidates-v1'
        if is_unknown:
            require(outcome_kind=='unknown' and actual_wire==b'K16E\x01'+ident[5:]+b'\x03' and not candidate_root.exists(),'UNEXPECTED_UNKNOWN_CANDIDATE')
            require(answer_report['code']=='ANSWER_BLOCKED_UNKNOWN','UNKNOWN_NOT_REPORTED')
            stable=k15.databases(db,obs,run)
            k15.bytes_result(db.sql(exec_conn,read_settle),'rejected','NO_KNOWN_OUTCOME')
            k15.bytes_result(db.sql(exec_conn,qrec),'conflict','OUTCOME_RECOVERY_NOT_ENABLED')
            require(k15.databases(db,obs,run)==stable,'UNKNOWN_MUTATED_ON_RETRY')
            db.yes(obs,f"SELECT stage='blocked_unknown' FROM {SCHEMA}.runs WHERE run_id='{run}'",'UNKNOWN_RUN_NOT_BLOCKED')
            repeat=invoke(cmdline,expected_exit=1)
            require(repeat['sends']==repeat['receipts']==0 and k15.databases(db,obs,run)==stable,'UNKNOWN_REDISPATCHED')
            db.yes(obs,f"SELECT NOT EXISTS (SELECT FROM {SCHEMA}.receipt WHERE effect_id='{answer_effect}') "
                       f"AND NOT EXISTS (SELECT FROM {SCHEMA}.candidate_private) "
                       f"AND NOT EXISTS (SELECT FROM {SCHEMA}.decision WHERE run_id='{run}' AND point_no=4)",'UNKNOWN_ADVANCED')
            final_checks=['actual-answer-unknown','no-recovery-or-successor']
        else:
            draft=b'K17 private candidate\n'+''.join(
                f"{name}:{1+o['business_error']:x}:{o['operand']:02x}:{o['value']:08x}\n" for name,o in zip('AB',effects,strict=True)).encode('ascii')
            digest=h(draft); stored=candidate_root/UUID(run).hex/'1'/answer_effect.hex/digest.hex()
            require(stored.is_file() and not stored.is_symlink() and stored.stat().st_mode&0o777==0o400 and stored.read_bytes()==draft,'ACTUAL_PRIVATE_CANDIDATE')
            require(outcome_kind=='known' and len(draft)<256,'KNOWN_CANDIDATE_KIND_OR_BOUNDS')
            expected_desc=b'K17C\x01\x85\x50'+UUID(run).bytes+b'\x01\x50'+answer_effect.bytes+b'\x18'+si(len(draft),1)+b'\x58\x20'+digest
            require(actual_wire==b'K17E\x01'+ident[5:]+b'\x01'+si(len(expected_desc),4)+expected_desc,'AUTHORITATIVE_PRIVATE_DESCRIPTOR')
            z=bytes.fromhex(db.scalar(obs,f"SELECT encode(settlement_frame,'hex') FROM {SCHEMA}.receipt WHERE effect_id='{answer_effect}'"))
            require(len(z)==165 and z[:149]==b'K16R\x01'+ident[5:]+h(actual_wire) and z[-8:]==si(4,8),'CANDIDATE_RECEIPT')
            candidate_fact=b'K17F\x01'+h(z)+si(len(expected_desc),4)+expected_desc
            db.yes(obs,f"SELECT EXISTS(SELECT FROM {SCHEMA}.candidate_private c JOIN {SCHEMA}.candidate_current t USING(run_id,source_effect) "
                       f"JOIN {SCHEMA}.decision p USING(run_id) JOIN {SCHEMA}.run_fact f ON (f.run_id,f.fact_seq)=(p.run_id,p.trigger_fact_seq) "
                       f"WHERE (c.run_id,c.source_effect,c.descriptor)=('{run}','{answer_effect}',{lit(expected_desc)}) "
                       f"AND (p.point_no,p.predecessor_point_no,p.status)=(4,3,'open') AND f.kind='answer-candidate' "
                       f"AND f.private_frame={lit(candidate_fact)})",'CANDIDATE_POINT_NOT_BOUND')
            require(k14.totals(db,obs,p3)=={'steps':[8,5+review_step,4,0,1+review_step],
                                             'tokens':[4096,2048+review_tokens,2048,0,review_tokens],
                                             'tool_calls':[2,2,2,0,0]},'KNOWN_ANSWER_BUDGET')
            stable=k15.databases(db,obs,run)
            db.sql(exec_conn,'BEGIN READ ONLY')
            require(k15.bytes_result(db.sql(exec_conn,read_settle),'replay','RECEIPT_READBACK')==z,'EXACT_ANSWER_RECEIPT_REREAD')
            db.sql(exec_conn,'COMMIT')
            require(k15.bytes_result(db.sql(exec_conn,read_settle),'replay')==z and k15.databases(db,obs,run)==stable,'ANSWER_DOUBLE_SETTLEMENT')
            final_checks=['actual-answer-known','candidate-file-from-two-actual-tools','one-original-receipt','point-4-bound-to-candidate']
            db.sql(a,f"UPDATE {SCHEMA}.candidate_private SET object_digest=sha256('other-object'::bytea) WHERE run_id='{run}'")
            stable=k15.databases(db,obs,run)
            k15.bytes_result(k13.claim(db,ev,run,'bad-candidate-scope',4),'rejected','ANSWER_INPUT_BLOCKED')
            require(k15.databases(db,obs,run)==stable,'OTHER_DESCRIPTOR_MINTED_TRY')
            pre_checks.append('wrong-candidate-scope')
            db.sql(a,f"UPDATE {SCHEMA}.candidate_private SET object_digest={lit(digest)} WHERE run_id='{run}'")
            race_a=db.connect('postgres',ev_name,ev_pw); race_b=db.connect('postgres',ev_name,ev_pw)
            barrier=threading.Barrier(2)
            def race_claim(conn):
                barrier.wait(timeout=5)
                return k13.claim(db,conn,run,'review-try-one',4)
            pool=ThreadPoolExecutor(max_workers=2)
            raced=[]
            db.sql(a,f"BEGIN; SELECT session_id FROM {SCHEMA}.sessions WHERE session_id='{sid}' FOR UPDATE")
            try:
                futures=(pool.submit(race_claim,race_a),pool.submit(race_claim,race_b))
                blocked=False
                until=time.monotonic()+3
                while time.monotonic()<until:
                    if db.scalar(obs,f"SELECT count(*)::text FROM pg_stat_activity WHERE usename='{ev_name}' AND wait_event_type='Lock'")=='2':
                        blocked=True; break
                    time.sleep(.015)
                db.sql(a,'COMMIT')
                raced=[future.result(timeout=15) for future in futures]
            finally:
                if db.transactionStatus(a)!=0: db.sql(a,'ROLLBACK')
                pool.shutdown(wait=True,cancel_futures=True)
                for conn in (race_a,race_b):
                    db.connections.remove(conn); db.finish(conn)
            require(blocked,'CONCURRENT_REVIEW_CLAIM_NOT_OBSERVED')
            require(sorted(row[0][0] for row in raced)==['accepted','replay'],'CONCURRENT_REVIEW_CLAIM')
            rp1=k13.decode_reply(next(row for row in raced if row[0][0]=='accepted'),'accepted')
            require(all(k13.decode_reply(row,row[0][0])==rp1 for row in raced),'CONCURRENT_REVIEW_CLAIM_FRAME')
            require(k13.decode_reply(k13.claim(db,ev,run,'review-try-one',4),'replay')==rp1,'REVIEW_CLAIM_REPLAY')
            rp2=k13.decode_reply(k13.claim(db,ev,run,'review-try-two',4),'accepted')
            require((rp1[5],rp2[5])==(1,2) and rp1[6:]==rp2[6:],'REVIEW_FREEZE_CHANGED')
            final_checks+=['concurrent-claim-same-key']
            k15.bytes_result(k13.claim(db,ev,run,'review-try-three',4),'rejected','TRY_LIMIT')
            rfields=k13.ref.inspect(rp2[38:]); ref=h(expected_desc)[0]
            mandatory=bytes([int(dedicated)])
            review_offer=(b'K17V\x01'+si(0,4)+b'\x00\x02'+si(4,8)+si(ref,4)+h(leaves[1])+h(expected_desc)+h(z)+si(deadline_ms,8)+mandatory)
            publish_offer=(b'K17V\x01'+si(1,4)+b'\x02\x00'+si(4,8)+si(ref,4)+h(leaves[1])+h(expected_desc)+h(z)+si(deadline_ms,8)+mandatory)
            expected_choices=((0,(0,2),1),) if dedicated else ((0,(0,2),1),(1,(2,ref),1))
            expected_projection=(1,1024) if dedicated else (3,2048)
            expected_offer_sha=(h(b'K13L\x01'+si(1,4)+review_offer) if dedicated else
                                h(b'K13L\x01'+si(2,4)+review_offer+publish_offer))
            require(len(review_offer)==len(publish_offer)==128 and rfields[13]==digest
                    and rfields[19]==((3,ref,'',False),) and rfields[20]==expected_choices
                    and rfields[18][:2]==expected_projection and rfields[14]==expected_offer_sha,
                    'REVIEW_OR_PUBLISH_OFFER_REFERENCE')
            p4=k14.Point(run,4,rfields[7],2,rp2[6:38],rp2[38:],rfields[9],int(args.answer_case=='direct'))
            budgets=k14.totals(db,obs,p4); stable=k15.databases(db,obs,run)
            if dedicated:
                k15.bytes_result(db.sql(ev,p4.query('force-publish',state=b'\x01',offer=1)),'rejected','REVIEW_REQUIRED')
                require(k15.databases(db,obs,run)==stable and k14.totals(db,obs,p4)==budgets,'FORGED_REVIEW_STATE_MUTATED')
                final_checks+=['forced-review-only-canonical-frame','wrong-candidate-refused','strategy-state-not-approval']
            if args.answer_case=='normal':
                native(p4,rp2,allowed=('fault','no-choice'))
                require(k15.databases(db,obs,run)==stable,'DIRECT_NO_CHOICE_WROTE')
                final_checks.append('direct-policy-no-fallback')
            elif args.answer_case=='direct':
                state4=native(p4,rp2)
                old=k15.databases(db,obs,run)
                k15.bytes_result(db.sql(ev,p4.query('publish-direct-without-readback',state=state4)),'rejected','PUBLISH_ARTIFACT_UNVERIFIED')
                require(k15.databases(db,obs,run)==old,'BLOCKED_DIRECT_PUBLISH_WROTE')
                viewer='k17_viewer'; outsider='k17_outside'
                credentials={name:db.create_login(a,name,k11.GROUPS['readonly']) for name in (viewer,outsider)}
                db.sql(a,f"INSERT INTO {SCHEMA}.session_binding SELECT '{sid}','{principal}',oid,rolname,true FROM pg_roles WHERE rolname='{viewer}'")
                for name,pw in credentials.items(): k12.file_exclusive(root/(name+'.pw'),pw.encode())
                def read_direct(name,answer,store=abi.workspace[n][0]):
                    result=subprocess.run([sender,store,run,db.sock,k11.PORT,'postgres',name,root/(name+'.pw'),'read-published'],
                                          capture_output=True,cwd=root,env=env,timeout=20)
                    require(result.returncode==int(not answer) and result.stdout==answer and result.stderr==b'','DIRECT_READER_BOUNDARY')
                empty=root/'empty-direct-store'; empty.mkdir(mode=0o700)
                corrupt=root/'corrupt-direct-store'; corrupt.mkdir(mode=0o700)
                corrupt_file=corrupt/stored.relative_to(abi.workspace[n][0]); corrupt_file.parent.mkdir(parents=True,mode=0o700)
                k12.file_exclusive(corrupt_file,draft[:-1]+b'!'); corrupt_file.chmod(0o400)
                direct_args=[sender,abi.workspace[n][0],run,db.sock,k11.PORT,'postgres',ex,secret,'check-publish-4']
                require(invoke([sender,empty,*direct_args[2:]],expected_exit=1)=={'artifact_verified':False},'MISSING_DIRECT_OBJECT')
                require(invoke([sender,corrupt,*direct_args[2:]],expected_exit=1)=={'artifact_verified':False},'CORRUPT_DIRECT_OBJECT')
                require(invoke(direct_args)=={'artifact_verified':True},'DIRECT_ARTIFACT_READBACK')
                part=b'K17P\x01'+si(len(expected_desc),4)+expected_desc
                seal=b'K17Z\x01'+UUID(run).bytes+si(1,8)+si(2,8)+h(part)
                reply=b'K17U\x01'+p4.binding+si(1,8)+si(2,8)+h(part)
                db.sql(ev,'BEGIN')
                require(k15.bytes_result(db.sql(ev,p4.query('publish-direct-rollback',state=state4)),'accepted')==reply,'DIRECT_PUBLISH_ROLLBACK_SHAPE')
                read_direct(viewer,b'')
                db.sql(ev,'ROLLBACK')
                require(k15.databases(db,obs,run)==old,'ROLLED_BACK_DIRECT_PUBLISH_WROTE')
                require(k15.bytes_result(db.sql(ev,p4.query('publish-direct',state=state4)),'accepted')==reply,'DIRECT_PUBLISH_REPLY')
                read_direct(viewer,draft); read_direct(outsider,b'')
                read_direct(viewer,b'',store=empty); read_direct(viewer,b'',store=corrupt)
                require(k14.totals(db,obs,p4)=={'steps':[8,5,5,0,0],'tokens':[4096,2048,2048,0,0],
                                              'tool_calls':[2,2,2,0,0]},'DIRECT_PUBLISH_CLOSING_ACCOUNTING')
                after=k15.databases(db,obs,run)
                require(all(after[k]==old[k] for k in ('attempt','send_authorization','send_outcome','receipt','effect')),'DIRECT_PUBLISH_MINTED_EXTERNAL_WORK')
                require(k15.bytes_result(db.sql(ev,p4.query('publish-direct',state=state4)),'replay')==reply
                        and k15.databases(db,obs,run)==after,'DIRECT_PUBLISH_SAME_KEY_MUTATED')
                k15.bytes_result(db.sql(ev,p4.query('publish-direct',state=b'different')),'conflict','KEY_CONFLICT')
                require(k15.bytes_result(db.sql(ev,p4.query('publish-direct-alias',state=state4)),'replay')==reply,'DIRECT_PUBLISH_ALIAS_FAILED')
                require(db.sql(obs,f"SELECT encode(public_frame,'hex') FROM {SCHEMA}.entry WHERE run_id='{run}' ORDER BY seq")
                        ==[[part.hex()],[seal.hex()]],'DIRECT_PUBLISH_WRONG_STREAM')
                db.yes(obs,f"SELECT EXISTS(SELECT FROM {SCHEMA}.stream_head WHERE (run_id,stream_epoch,hi,sealed)=('{run}',1,2,true)) "
                           f"AND NOT EXISTS(SELECT FROM {SCHEMA}.candidate_review WHERE run_id='{run}')",'DIRECT_PUBLISH_SEAL_OR_REVIEW')
                final_checks+=['direct-publish-at-point-four','direct-artifact-readback-required','direct-atomic-seal-without-external-work',
                               'direct-publish-rollback-hidden','direct-same-key-and-alias-replay','direct-approved-reader-only']
            else:
                state=native(p4,rp2)
                require(state==b'\x01','REVIEW_POLICY_STATE')
                receipt=k15.bytes_result(db.sql(ev,p4.query('accept-review',state=state)),'accepted')
                review_effect=UUID(bytes=receipt[42:]); require(receipt[:42]==b'K14R\x01\x01'+p4.binding+si(1,4),'REVIEW_ACCEPT_FRAME')
                review_body=b'K17W\x01'+review_offer+si(len(expected_desc),4)+expected_desc
                review_wire=b'K14Q\x01'+p4.binding+h(review_offer)+b'\x00'+si(1,4)+si(len(review_body),4)+review_body
                db.yes(obs,f"SELECT EXISTS(SELECT FROM {SCHEMA}.candidate_review v JOIN {SCHEMA}.effect e ON e.effect_id=v.review_effect "
                           f"WHERE (v.run_id,v.source_effect,e.point_no,e.ordinal,e.state)=('{run}','{answer_effect}',4,1,'ready') "
                           f"AND e.effect_id='{review_effect}' AND e.request_frame={lit(review_wire)} AND v.review_request_digest=sha256(e.request_frame))",'ONE_BOUND_REVIEW_EFFECT')
                review_material=f"{SCHEMA}.k17_review_material('{run}','{review_effect}')"
                expected_review=h(review_wire)+expected_material[32:326]+si(len(review_wire),4)+review_wire
                wrong_attempt=b'K16E\x01'+bytes(112)+b'\x03'
                k15.bytes_result(db.sql(exec_conn,f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.record_outcome_v1('{review_effect}',2,7,1,{lit(wrong_attempt)},'wrong-review-attempt')"),
                                 'rejected','INVALID_REQUEST')
                db.yes(obs,f"SELECT {SCHEMA}.k17_review_send_payload('{run}','{answer_effect}') IS NULL",'WRONG_REVIEW_EFFECT')
                profile_leaves=bytes.fromhex(db.scalar(obs,f"SELECT encode(leaves,'hex') FROM {SCHEMA}.start_profile WHERE session_id='{sid}'"))
                wrong_model=bytearray(profile_leaves); wrong_model[32]^=1
                db.sql(a,f"UPDATE {SCHEMA}.start_profile SET leaves={lit(bytes(wrong_model))} WHERE session_id='{sid}'")
                db.yes(obs,f"SELECT {review_material} IS NULL",'WRONG_REVIEW_MODEL')
                db.sql(a,f"UPDATE {SCHEMA}.start_profile SET leaves={lit(profile_leaves)} WHERE session_id='{sid}'")
                require(db.scalar(obs,f"SELECT encode({review_material},'hex')")==expected_review.hex(),'REVIEW_MODEL_RESTORE_CHANGED')
                pre_checks+=['wrong-review-attempt','wrong-review-effect','wrong-review-model']
                require(db.scalar(obs,f"SELECT encode({review_material},'hex')")==expected_review.hex(),'HISTORICAL_REVIEW_REQUEST_PROOF')
                live_review=f"{SCHEMA}.k17_review_send_payload('{run}','{review_effect}')"
                require(db.scalar(obs,f"SELECT encode({live_review},'hex')")==expected_review.hex(),'BOUNDED_LIVE_REVIEW_REQUEST_PROOF')
                db.yes(obs,f"SELECT NOT EXISTS(SELECT FROM {SCHEMA}.k17_qualifying_review('{run}'))",'ACCEPTED_REVIEW_COUNTED_AS_VERDICT')
                db.sql(ev,'SELECT '+review_material,label='acl.review_material',expected='42501')
                db.sql(exec_conn,'SELECT '+live_review,label='acl.review_live_payload',expected='42501')
                db.sql(ev,f"SELECT * FROM {SCHEMA}.k17_qualifying_review('{run}')",label='acl.qualifying_review',expected='42501')
                expected_review_budget=(budgets if dedicated else
                                        {'steps':[8,6,4,0,2],'tokens':[4096,3072,2048,0,1024],'tool_calls':[2,2,2,0,0]})
                require(k14.totals(db,obs,p4)==expected_review_budget,'REVIEW_RESERVED_TWICE')
                transferred=db.sql(obs,f"SELECT unit,reserved,used,released,held FROM {SCHEMA}.budget_hold "
                                    f"WHERE (run_id,purpose,point_no,ordinal)=('{run}','member',4,1) ORDER BY unit")
                require(transferred==[['steps','1','0','0','1'],['tokens','1024','0','0','1024']],'REVIEW_MEMBER_HOLD_MISSING')
                stable=k15.databases(db,obs,run)
                require(k15.bytes_result(db.sql(ev,p4.query('accept-review',state=state)),'replay')==receipt
                        and k15.databases(db,obs,run)==stable,'REVIEW_ACCEPT_REPLAY_WROTE')
                k15.bytes_result(k15.claim(db,exec_conn,run,'legacy-review-sender'),'rejected','ACTION_BLOCKED')
                require(k15.databases(db,obs,run)==stable,'LEGACY_REVIEW_MINTED_ATTEMPT')
                review_unknown=args.answer_case=='review-unknown'
                reviewed=invoke(cmdline,expected_exit=int(review_unknown))
                observation,=reviewed['results']
                require(reviewed['sends']==1 and reviewed['receipts']==int(not review_unknown)
                        and reviewed['effects']==int(not review_unknown) and reviewed['trap']==0
                        and observation['effect']==str(review_effect) and observation['kind']==6
                        and observation['writer_status']==observation['observer_status']==0
                        and observation['request_sha256']==h(review_wire).hex(),'ACTUAL_REVIEW_SEND_BOUNDARY')
                review_id=k15.bytes_result(db.sql(exec_conn,f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.settlement_identity_v1('{review_effect}',1)"),'accepted')
                counted=db.sql(obs,f"SELECT outcome_kind,encode(evidence_bytes,'hex') FROM {SCHEMA}.send_outcome WHERE effect_id='{review_effect}'")
                if review_unknown:
                    expected=b'K16E\x01'+review_id[5:]+b'\x03'
                    require(counted==[['unknown',expected.hex()]],'REVIEW_UNKNOWN_OBSERVATION')
                    db.yes(obs,f"SELECT stage='blocked_unknown' FROM {SCHEMA}.runs WHERE run_id='{run}'",'REVIEW_UNKNOWN_NOT_BLOCKED')
                    db.yes(obs,f"SELECT NOT EXISTS(SELECT FROM {SCHEMA}.receipt WHERE effect_id='{review_effect}') "
                               f"AND NOT EXISTS(SELECT FROM {SCHEMA}.decision WHERE (run_id,point_no)=('{run}',5)) "
                               f"AND NOT EXISTS(SELECT FROM {SCHEMA}.stream_head WHERE run_id='{run}')",'UNKNOWN_REVIEW_ADVANCED')
                    require(invoke(cmdline,expected_exit=1)['sends']==0,'UNKNOWN_REVIEW_REDISPATCHED')
                    final_checks+=['actual-review-unknown','unknown-review-no-successor-or-publication']
                elif denied:
                    expected=b'K17J\x01'+review_id[5:]+b'\x04'+h(expected_desc)
                    require(counted==[['known',expected.hex()]],'REVIEW_DENIAL_OBSERVATION')
                    z4=bytes.fromhex(db.scalar(obs,f"SELECT encode(settlement_frame,'hex') FROM {SCHEMA}.receipt WHERE effect_id='{review_effect}'"))
                    seq4=int.from_bytes(z4[149:157],'big')
                    require(z4[:149]==b'K16R\x01'+review_id[5:]+h(expected) and z4[157:]==si(0,8),'BOUND_REVIEW_DENIAL_RECEIPT')
                    db.yes(obs,f"SELECT {SCHEMA}.k17_review_receipt('{run}','{review_effect}',{lit(expected)},{lit(z4)})",'DENIAL_RECEIPT_NOT_READABLE')
                    db.yes(obs,f"SELECT stage='failed' FROM {SCHEMA}.runs WHERE run_id='{run}'",'DENIAL_NOT_FAILED')
                    db.yes(obs,f"SELECT EXISTS(SELECT FROM {SCHEMA}.stream_head WHERE (run_id,stream_epoch,hi,sealed)=('{run}',1,0,true)) "
                               f"AND NOT EXISTS(SELECT FROM {SCHEMA}.entry WHERE run_id='{run}') "
                               f"AND NOT EXISTS(SELECT FROM {SCHEMA}.decision WHERE run_id='{run}' AND point_no=5) "
                               f"AND NOT EXISTS(SELECT FROM {SCHEMA}.k17_qualifying_review('{run}'))",'DENIAL_ADVANCED_OR_PUBLISHED')
                    db.yes(obs,f"SELECT EXISTS(SELECT FROM {SCHEMA}.run_fact WHERE (run_id,fact_seq,kind)=('{run}',{seq4+1},'review-denied') "
                               f"AND private_frame={lit(b'K17N\x01'+h(z4)+h(expected))} "
                               f"AND producer_id=encode(substring(sha256('\\x4b31374e01'::bytea||uuid_send('{run}'::uuid)||uuid_send('{review_effect}'::uuid)) FROM 1 FOR 16),'hex')::uuid)",'DENIAL_FACT_MISSING')
                    require(k14.totals(db,obs,p4)=={'steps':[8,6,5,1,0],'tokens':[4096,3072,3072,0,0],
                                                  'tool_calls':[2,2,2,0,0]},'DENIAL_ACCOUNTING')
                    db.yes(obs,f"SELECT NOT EXISTS(SELECT FROM {SCHEMA}.budget_hold WHERE run_id='{run}' AND held<>0)",'DENIAL_LEFT_HOLD')
                    require(invoke(cmdline,expected_exit=1)['sends']==0,'DENIAL_REVIEW_REDISPATCHED')
                    final_checks+=['actual-review-denial','denial-failed-empty-seal','denial-no-successor-or-publication',
                                   'denial-closing-released','denial-no-resend']
                else:
                    expected=b'K17J\x01'+review_id[5:]+b'\x02'+h(expected_desc)
                    require(counted==[['known',expected.hex()]],'REVIEW_AFFIRMATIVE_OBSERVATION')
                    z4=bytes.fromhex(db.scalar(obs,f"SELECT encode(settlement_frame,'hex') FROM {SCHEMA}.receipt WHERE effect_id='{review_effect}'"))
                    require(z4[:149]==b'K16R\x01'+review_id[5:]+h(expected) and z4[157:]==si(5,8),'BOUND_REVIEW_RECEIPT')
                    db.yes(obs,f"SELECT EXISTS(SELECT FROM {SCHEMA}.k17_qualifying_review('{run}') q "
                               f"WHERE (q.source_effect,q.review_effect,q.descriptor,q.verdict_bytes)=('{answer_effect}','{review_effect}',{lit(expected_desc)},{lit(expected)}))",'LIVE_AFFIRMATIVE_NOT_QUALIFIED')
                    db.sql(a,f"UPDATE {SCHEMA}.decision SET status='voided' WHERE (run_id,point_no)=('{run}',5)")
                    db.yes(obs,f"SELECT NOT EXISTS(SELECT FROM {SCHEMA}.k17_qualifying_review('{run}'))",'HISTORICAL_REVIEW_REQUALIFIED')
                    db.sql(a,f"UPDATE {SCHEMA}.decision SET status='open' WHERE (run_id,point_no)=('{run}',5)")
                    final_checks+=['actual-review-affirmative','exact-review-receipt','closed-point-never-requalifies']

                    db.sql(a,f"UPDATE {SCHEMA}.effect SET state='authorized' WHERE effect_id='{model['effect']}'")
                    k15.bytes_result(k13.claim(db,ev,run,'publish-pending-effect',5),'rejected','ANSWER_INPUT_BLOCKED')
                    db.sql(a,f"UPDATE {SCHEMA}.effect SET state='settled' WHERE effect_id='{model['effect']}'")
                    pre_checks.append('publish-rejects-unsettled-effect')
                    pub1=k13.decode_reply(k13.claim(db,ev,run,'publish-try-one',5),'accepted')
                    pub2=k13.decode_reply(k13.claim(db,ev,run,'publish-try-two',5),'accepted')
                    require(pub1[5]==1 and pub2[5]==2 and pub1[6:]==pub2[6:],'PUBLISH_FREEZE_CHANGED')
                    pf=k13.ref.inspect(pub2[38:]); pub_offer=b'K17V\x01'+si(1,4)+b'\x02\x00'+si(5,8)+si(ref,4)+h(leaves[1])+h(expected_desc)+h(z4)+si(deadline_ms,8)+mandatory
                    require(pf[13]==digest and pf[19]==rfields[19] and pf[20]==((1,(2,ref),1),)
                            and pf[18][:2]==(1,0) and pf[14]==h(b'K13L\x01'+si(1,4)+pub_offer),'PUBLISH_NOT_SAME_CANDIDATE')
                    p5=k14.Point(run,5,pf[7],2,pub2[6:38],pub2[38:],pf[9],1)
                    state5=native(p5,pub2)
                    old=k15.databases(db,obs,run)
                    deadline=db.scalar(obs,f"SELECT deadline::text FROM {SCHEMA}.runs WHERE run_id='{run}'")
                    db.sql(a,f"UPDATE {SCHEMA}.runs SET deadline=clock_timestamp()-interval '1 second' WHERE run_id='{run}'")
                    k15.bytes_result(db.sql(ev,p5.query('publish-expired',state=state5)),'rejected','DEADLINE')
                    pre_checks.append('publish-deadline')
                    db.sql(a,f"UPDATE {SCHEMA}.runs SET deadline='{deadline}'::timestamptz WHERE run_id='{run}'")
                    db.sql(a,f"BEGIN; UPDATE {SCHEMA}.budget_hold SET held=0,released=1 WHERE run_id='{run}' AND purpose='closing'; "
                             f"UPDATE {SCHEMA}.run_budget SET held=0,released=1 WHERE run_id='{run}' AND unit='steps'; COMMIT")
                    k15.bytes_result(db.sql(ev,p5.query('publish-without-closing',state=state5)),'rejected','ANSWER_INPUT_BLOCKED')
                    pre_checks.append('publish-closing')
                    db.sql(a,f"BEGIN; UPDATE {SCHEMA}.budget_hold SET held=1,released=0 WHERE run_id='{run}' AND purpose='closing'; "
                             f"UPDATE {SCHEMA}.run_budget SET held=1,released=0 WHERE run_id='{run}' AND unit='steps'; COMMIT")
                    k15.bytes_result(db.sql(ev,p5.query('publish-unknown-offer',state=state5,offer=0)),'rejected','BAD_OFFER')
                    k15.bytes_result(db.sql(ev,p5.query('publish-without-readback',state=state5)),'rejected','PUBLISH_ARTIFACT_UNVERIFIED')
                    require(k15.databases(db,obs,run)==old,'BLOCKED_PUBLISH_WROTE')
                    db.sql(ev,f"SELECT {SCHEMA}.publish_check_target_v1('{run}',5)",label='acl.publish_proof_target',expected='42501')
                    db.sql(exec_conn,f"SELECT * FROM {SCHEMA}.publish_artifact_check",label='acl.publish_proof_table',expected='42501')
                    viewer='k17_viewer'; outsider='k17_outside'
                    credentials={name:db.create_login(a,name,k11.GROUPS['readonly']) for name in (viewer,outsider)}
                    db.sql(a,f"INSERT INTO {SCHEMA}.session_binding SELECT '{sid}','{principal}',oid,rolname,true FROM pg_roles WHERE rolname='{viewer}'")
                    for name,pw in credentials.items(): k12.file_exclusive(root/(name+'.pw'),pw.encode())
                    def read_published(name,answer,store=abi.workspace[n][0]):
                        result=subprocess.run([sender,store,run,db.sock,k11.PORT,'postgres',name,root/(name+'.pw'),'read-published'],
                                              capture_output=True,cwd=root,env=env,timeout=20)
                        require(result.returncode==int(not answer) and result.stdout==answer and result.stderr==b'','PUBLISHED_READER_BOUNDARY')
                    read_published(viewer,b'')
                    pre_checks.append('zero-draft-before-approval')
                    empty=root/'empty-publish-store'; empty.mkdir(mode=0o700)
                    publish_args=[sender,abi.workspace[n][0],run,db.sock,k11.PORT,'postgres',ex,secret,'check-publish-5']
                    require(invoke([sender,empty,*publish_args[2:]],expected_exit=1)=={'artifact_verified':False},'MISSING_PUBLISH_OBJECT')
                    corrupt=root/'corrupt-publish-store'; corrupt.mkdir(mode=0o700)
                    corrupt_file=corrupt/stored.relative_to(abi.workspace[n][0]); corrupt_file.parent.mkdir(parents=True,mode=0o700)
                    k12.file_exclusive(corrupt_file,draft[:-1]+b'!'); corrupt_file.chmod(0o400)
                    require(invoke([sender,corrupt,*publish_args[2:]],expected_exit=1)=={'artifact_verified':False},'CORRUPT_PUBLISH_OBJECT')
                    k15.bytes_result(db.sql(ev,p5.query('publish-after-invalid-object',state=state5)),'rejected','PUBLISH_ARTIFACT_UNVERIFIED')
                    require(invoke(publish_args)=={'artifact_verified':True},'PUBLISH_ARTIFACT_READBACK')
                    part=b'K17P\x01'+si(len(expected_desc),4)+expected_desc
                    seal=b'K17Z\x01'+UUID(run).bytes+si(1,8)+si(2,8)+h(part)
                    reply=b'K17U\x01'+p5.binding+si(1,8)+si(2,8)+h(part)
                    db.sql(ev,'BEGIN')
                    require(k15.bytes_result(db.sql(ev,p5.query('publish-rollback',state=state5)),'accepted')==reply,'PUBLISH_ROLLBACK_SHAPE')
                    read_published(viewer,b'')
                    db.sql(ev,'ROLLBACK')
                    require(k15.databases(db,obs,run)==old,'ROLLED_BACK_PUBLISH_WROTE')
                    require(k15.bytes_result(db.sql(ev,p5.query('publish',state=state5)),'accepted')==reply,'PUBLISH_REPLY')
                    read_published(viewer,draft)
                    read_published(outsider,b'')
                    read_published(viewer,b'',store=empty)
                    read_published(viewer,b'',store=corrupt)
                    require(k14.totals(db,obs,p5)=={'steps':[8,6,6,0,0],'tokens':[4096,3072,3072,0,0],
                                                  'tool_calls':[2,2,2,0,0]},'PUBLISH_CLOSING_ACCOUNTING')
                    after=k15.databases(db,obs,run)
                    require(all(after[k]==old[k] for k in ('attempt','send_authorization','send_outcome','receipt','effect')),'PUBLISH_MINTED_EXTERNAL_WORK')
                    require(k15.bytes_result(db.sql(ev,p5.query('publish',state=state5)),'replay')==reply
                            and k15.databases(db,obs,run)==after,'PUBLISH_SAME_KEY_MUTATED')
                    k15.bytes_result(db.sql(ev,p5.query('publish',state=b'different')),'conflict','KEY_CONFLICT')
                    require(k15.bytes_result(db.sql(ev,p5.query('publish-alias',state=state5)),'replay')==reply,'PUBLISH_ALIAS_FAILED')
                    require(db.sql(obs,f"SELECT encode(public_frame,'hex') FROM {SCHEMA}.entry WHERE run_id='{run}' ORDER BY seq")
                            ==[[part.hex()],[seal.hex()]],'PUBLISH_WRONG_STREAM')
                    db.yes(obs,f"SELECT EXISTS(SELECT FROM {SCHEMA}.stream_head WHERE (run_id,stream_epoch,hi,sealed)=('{run}',1,2,true)) "
                               f"AND NOT EXISTS(SELECT FROM {SCHEMA}.k17_qualifying_review('{run}'))",'PUBLISH_SEAL_OR_REOPEN')
                    final_checks+=[('mandatory-review-then-publish' if dedicated else 'optional-review-then-publish'),
                                   'same-candidate-publish-only','artifact-readback-required','atomic-seal-without-external-work',
                                   'publish-rollback-hidden','same-key-and-alias-replay','approved-reader-only']
                final_checks+=['actual-review-policy-accept',
                               'mandatory-review-hold-transfer' if dedicated else 'optional-review-ordinary-reserve']
        if args.answer_case in ('ack','direct','optional-review'):
            db.yes(obs,f"SELECT (SELECT count(*) FROM {SCHEMA}.entry WHERE run_id='{run}')=2",'PUBLISHED_STREAM_MISSING')
        else:
            db.yes(obs,f"SELECT NOT EXISTS (SELECT FROM {SCHEMA}.entry)",'UNPUBLISHED_STREAM_LEAK')
        db.yes(obs,f"SELECT (SELECT count(*) FROM {SCHEMA}.attempt WHERE effect_id='{answer_effect}')=1",'ANSWER_RETRY')
        draft_bytes=locals().get('draft')
        if draft_bytes:
            for table,column in (('run_fact','private_frame'),('send_outcome','evidence_bytes'),('effect','request_frame'),
                                 ('effect','reservation_frame'),('command_request','request_frame'),('command_request','result_frame'),
                                 ('entry','public_frame'),('candidate_private','descriptor'),('offer','offer_frame'),
                                 ('decision','snapshot_frame'),('evaluation','charge_frame'),('receipt','settlement_frame'),
                                 ('run_pin','pin_frame'),('input_snapshot','input_frame')):
                db.yes(obs,f"SELECT NOT EXISTS(SELECT FROM {SCHEMA}.{table} WHERE position(encode({lit(draft_bytes)},'hex') in encode({column},'hex'))>0)",
                       'DRAFT_IN_'+table.upper()+'_'+column.upper())
            pre_checks.append('zero-draft-pg-surfaces')
        states=db.states
    require(all(h((ROOT/p).read_bytes()).hex()==v for p,v in sources.items()),'SOURCE_DRIFT')
    return {'status':'pass','scope':'k1.7-production-continuation-slice','answer_case':args.answer_case,'acl_sqlstates':states,'offline':offline,'sources':sources,
            'checks':['install-requires-0006','ambiguous-evidence-check-rollback','bad-predecessor','exact-replay','two-charged-tries','production-offer','real-native-select','real-tools-and-barrier',
                      'compiled-context','private-tools-context','bound-answer-offer','wrong-batch-proof',
                      'answer-claim-replay-and-two-tries','answer-accept-replay','legacy-sender-stays-closed',
                      'exact-answer-request-verifier','candidate-proof-needs-original-authorization',
                                            'unobserved-record-and-settle-refused','candidate-writer-acl','private-evidence-component',*pre_checks,*final_checks],
            'not_run':NOT_RUN}


def main():
    os.umask(0o077)
    ap=argparse.ArgumentParser(description=__doc__)
    for name in NAMES: ap.add_argument('--'+name,type=Path,required=True)
    ap.add_argument('--child',type=Path); ap.add_argument('--build',type=Path); ap.add_argument('--compile-only',type=Path)
    ap.add_argument('--answer-case',choices=ANSWER_CASES,default='normal')
    args=ap.parse_args()
    try:
        if args.compile_only:
            os.environ.update(k13.env_for(args.compile_only,args)); build(args,args.compile_only); return 0
        if args.child:
            signal.signal(signal.SIGTERM,k11.close_on_timeout); os.environ.update(k13.env_for(args.child,args))
            print(k11.encoded(one(args,args.child,args.build)),end='');return 0
        # Both historical and candidate agentd are rebuilt; retain all seven PG
        # traces. Three GiB covers the two generations plus the added cases;
        # the ten-GiB reserve remains enforced by the retention preflight.
        subprocess.run([sys.executable,'-B',ROOT/'tools/retention.py','preflight','--peak-gib','3'],cwd=ROOT,check=True)
        root=Path(tempfile.mkdtemp(prefix='pg30-k17-batch-',dir=k11.TMP)); print('Private retained component evidence:',root,file=sys.stderr,flush=True)
        built=root/'compiled'; built.mkdir(mode=0o700)
        flags=[]
        for name in NAMES: flags.extend(('--'+name,getattr(args,name.replace('-','_'))))
        p=subprocess.run([k11.SANDBOX,'-p','(version 1) (allow default) (deny network*)',sys.executable,'-B',Path(__file__).resolve(),*flags,'--compile-only',built],
                cwd=root,env=k11.pg_boot.dev_env(root),capture_output=True,timeout=660)
        k12.file_exclusive(root/'build.stdout',p.stdout); k12.file_exclusive(root/'build.stderr',p.stderr)
        require(p.returncode==0,'PINNED_BUILD_FAILED')
        results=[]
        for case in ANSWER_CASES:
            sub=root/case;sub.mkdir(mode=0o700);sub.with_name(sub.name+'-denied').mkdir(mode=0o700)
            profile=sub/'offline.sb';profile.write_text(k11.offline_profile(sub),encoding='utf-8')
            rc,raw=k11.run_child([k11.SANDBOX,'-f',profile,sys.executable,'-B',Path(__file__).resolve(),*flags,
                                  '--child',sub,'--build',built,'--answer-case',case],sub)
            if rc:
                if raw: sys.stdout.buffer.write(raw)
                return rc
            result=json.loads(raw)
            require(result['status']=='pass' and result['answer_case']==case,'ANSWER_CASE_READBACK')
            results.append(result)
        print(k11.encoded({'status':'pass','scope':'k1.7-production-continuation-slice','answer_cases':results,'not_run':NOT_RUN}),end='')
        return 0
    except (ValueError,OSError,KeyError,threading.BrokenBarrierError,subprocess.SubprocessError,k11.pg_boot.GateError) as exc:
        print(k11.encoded({'status':'fail','scope':'k1.7-production-continuation-slice','reason':str(exc),'not_run':NOT_RUN}),end='');return 2


if __name__=='__main__': raise SystemExit(main())
