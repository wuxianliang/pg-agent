#!/usr/bin/env python3
"""K1.4 real accept, trusted later-fact fixtures, native policy and atomic holds."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from uuid import UUID

import test_claim_snapshot as k13

k11, k12, ref = k13.k11, k13.k12, k13.ref
ROOT, h, si, require = k13.ROOT, k13.h, k13.si, k13.require
SQL = ROOT / 'v30/pg/migrations/0004_k1_accept.sql'
CONTRACT = ROOT / 'v30/kernel/accept/README.md'
OWNER = 'pgagent_v30_owner'
SCHEMA = 'pgagent_v30'
BIND = 'uuid,bigint,integer,bigint,bytea,bytea,bigint,bytea,text'
DIMS = ('steps', 'tokens', 'tool_calls')
NOT_RUN = ['effect_claim', 'send_authorization', 'model_calls', 'tool_calls', 'outcome_recording',
           'effect_settlement', 'review_execution', 'candidate_publication', 'durable_wait',
           'delegation', 'revocation', 'activation_replacement', 'k2_owner_recovery', 'k2_send_faults']
TABLES = ('sessions', 'session_record', 'runs', 'run_pin', 'input_snapshot', 'decision', 'offer', 'evaluation',
          'run_fact', 'effect', 'accept_profile', 'accept_once', 'batch_member', 'run_budget',
          'budget_hold', 'command_request', 'stream_head', 'entry', 'start_profile', 'session_binding')


def lit(x):
    return f"decode('{x.hex()}','hex')"


class DeployedGate(k12.Gate):
    """Fresh owner enrollment with both read-only capabilities; no widening an old admission."""
    def provision(self, n, login):
        root = self.root / f'w{n}'
        store = root / 'store'
        profiles = store / 'profiles' / self.profile.hex()
        for directory in (root, store, store/'profiles', profiles, store/'publications'):
            directory.mkdir(mode=0o700)
        for digest, raw in zip(self.leaves, self.leaf_bytes, strict=True):
            k12.file_exclusive(profiles/digest.hex(), raw)
        sid, principal, workspace = (k12.sid(n+i) for i in (0, 100, 200))
        self.db.sql(self.admin, f"INSERT INTO {SCHEMA}.sessions(session_id,principal_id,workspace_id) "
                    f"VALUES ('{sid}','{principal}','{workspace}'); INSERT INTO {SCHEMA}.session_binding "
                    f"SELECT '{sid}','{principal}',oid,rolname,true FROM pg_roles WHERE rolname='{login}'")
        got = self.db.scalar(self.admin, f"SELECT encode({SCHEMA}.register_start_profile_v1("
                            f"'{sid}','{login}',{lit(self.material)},3,300),'hex')")
        require(got == self.profile.hex(), 'PROFILE_DIGEST')
        admission = root/'admission'
        k12.file_exclusive(admission, UUID(int=n).bytes + self.profile + b'\x03' + self.material)
        self.workspace[n] = store, admission, profiles


@dataclass(frozen=True)
class Point:
    run: str
    point: int
    revision: int
    attempt: int
    binding: bytes
    frame: bytes
    policy: bytes
    offer: int

    def query(self, key, *, state=b'z', **replace):
        q = self.__dict__ | replace
        require(key.isascii() and key.replace('-', '').isalnum(), 'TEST_KEY')
        return (f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.accept_v1("
                f"'{q['run']}',{q['point']},{q['attempt']},{q['revision']},{lit(q['binding'])},"
                f"{lit(q['policy'])},{q['offer']},{lit(state)},'{key}')")


def frame_facts(db, a, rid, point, rev, fact, seq, producer, private, caps, left):
    pin_rows = db.sql(a, f"SELECT requirement,encode(artifact_digest,'hex') FROM {SCHEMA}.run_pin WHERE run_id='{rid}'")
    pins = {key: bytes.fromhex(value) for key, value in pin_rows}
    sid, p, ws, lineage, end, state = db.sql(a, f"""SELECT r.session_id,s.principal_id,s.workspace_id,
        c.system_identifier::text||':'||d.oid::text,floor(extract(epoch FROM r.deadline)*1000)::bigint,
        encode(r.state_frame,'hex') FROM {SCHEMA}.runs r JOIN {SCHEMA}.sessions s USING (session_id)
        CROSS JOIN pg_control_system() c CROSS JOIN pg_database d WHERE d.datname=current_database()
        AND r.run_id='{rid}'""")[0]
    state = bytes.fromhex(state)
    writer = ref.Writer()
    writer.blob(fact, 'text'); writer.arg(2, len(private)); writer.append(private)
    fact_digest = h(b'K13F\x01' + si(seq,8) + UUID(producer).bytes + bytes(writer.data))
    fields = {0:1, 1:lineage, 2:p, 3:ws, 4:sid, 5:rid, 6:point, 7:rev,
              8:pins['bundle'], 9:pins['policy'], 10:h(b'pgagent:v30:policy-state:opaque:v1'),
              12:fact_digest, 13:h(private) if fact == 'answer-candidate' else None,
              15:h(b'K12I\x01'+pins['input']), 16:int(end),
              17:h(b'K13B\x01'+si(caps[0],4)+si(caps[1],8)+si(left,8)+pins['model']),
              18:[caps[0],caps[1],left], 19:[[ref.FACTS.index(fact),seq,'',False]], 21:state}
    return fields, pins


def charge(profile_model, attempt, bound, offer_sha):
    profile = h(b'K13D\x01' + h(k13.PROFILE.read_bytes()) + profile_model)
    cfg = json.loads(k13.PROFILE.read_bytes()); fuel, wall = cfg['fuel'], cfg['wall_ms']
    return b'K13E\x01'+bytes([attempt])+bound+profile+offer_sha+si(fuel,8)+si(wall,4)+si((3-attempt)*fuel,8)+si((2-attempt)*fuel,8)


def member_wire(ordinal, slot, pin, arg):
    return si(ordinal,4)+bytes([slot])+pin+si(len(arg),4)+arg+si(1,8)+si(0,8)+si(1,8)


def trusted_later(db, a, rid, fact, choices, *, tool_cap=2, step_cap=8, token_cap=4096, forced=False, existing=False, seq=2):
    """Install only a fact, committed offer/try and optional pre-existing special holds, never an effect."""
    producer = str(UUID(bytes=h(b'k14-later-fact'+UUID(rid).bytes)[:16]))
    private = b'synthetic point-level data, not a result or public stream entry'
    step_free = step_cap - (1 + forced if existing else 0)
    token_free = token_cap - (1024 if existing and forced else 0)
    fields, pins = frame_facts(db,a,rid,2,2,fact,seq,producer,private,(step_free,token_free),45000)
    descriptors, rows, projected = [], [], []
    for offer, tag in sorted(choices):
        members = b''; args = 0 if tag==5 else 2 if tag==0 else seq
        for ordinal, slot in enumerate((3,4) if tag==1 else (),1):
            pin=pins['tool-a' if slot==3 else 'tool-b']; argument=bytes([slot])+b'private fixture parameter'
            members+=member_wire(ordinal,slot,pin,argument)
            rows.append(f"INSERT INTO {SCHEMA}.batch_member VALUES ('{rid}',2,{offer},{ordinal},{slot},{lit(pin)},{lit(argument)})")
        descriptors.append(b'K14O\x01'+si(offer,4)+bytes([tag])+si(fields[16],8)+b'\x01\x00'+h(private)+
                           si(args,4)+si(2 if tag==1 else 0,4)+members)
        projected.append([offer,[5] if tag==5 else [tag,args],0 if tag==5 else 1])
    fields[14] = h(b'K13L\x01'+si(len(descriptors),4)+b''.join(descriptors))
    fields[20] = projected
    sealed = ref.seal(fields)
    ops = [f"UPDATE {SCHEMA}.decision SET status='voided' WHERE run_id='{rid}' AND point_no=1",
           f"UPDATE {SCHEMA}.runs SET fact_hi={seq},revision=2 WHERE run_id='{rid}'"]
    for i in range(2,seq):
        placeholder = UUID(bytes=h(b'k14-fixture-history'+UUID(rid).bytes+si(i,8))[:16])
        ops.append(f"INSERT INTO {SCHEMA}.run_fact VALUES ('{rid}',{i},'{placeholder}','fixture-context',''::bytea)")
    ops += [f"INSERT INTO {SCHEMA}.run_fact VALUES ('{rid}',{seq},'{producer}','{fact}',{lit(private)})",
            f"INSERT INTO {SCHEMA}.accept_profile VALUES ('{rid}',{lit(pins['bundle'])},{str(forced).lower()},{tool_cap},{step_cap},{token_cap})",
            f"INSERT INTO {SCHEMA}.decision(run_id,point_no,predecessor_point_no,trigger_fact_seq,revision,status,snapshot_frame,binding) "
            f"VALUES ('{rid}',2,1,{seq},2,'open',{lit(sealed.canonical)},{lit(sealed.binding)})"]
    ops += [f"INSERT INTO {SCHEMA}.offer VALUES ('{rid}',2,{q[0]},{lit(value)})" for q,value in zip(projected,descriptors,strict=True)]
    ops += rows
    ops += [f"INSERT INTO {SCHEMA}.evaluation VALUES ('{rid}',2,1,{lit(charge(pins['model'],1,sealed.binding,fields[14]))})",
            f"UPDATE {SCHEMA}.decision SET current_try=1 WHERE run_id='{rid}' AND point_no=2"]
    if existing:
        for unit,cap,held in zip(DIMS,(step_cap,token_cap,tool_cap),(1+forced,1024*forced,0),strict=True):
            ops.append(f"INSERT INTO {SCHEMA}.run_budget (run_id,unit,cap,reserved,held) VALUES ('{rid}','{unit}',{cap},{held},{held})")
        ops.append(f"INSERT INTO {SCHEMA}.budget_hold (run_id,purpose,unit,reserved,held) VALUES ('{rid}','closing','steps',1,1)")
        if forced:
            ops.append(f"INSERT INTO {SCHEMA}.budget_hold (run_id,purpose,unit,reserved,held) VALUES "
                       f"('{rid}','review','steps',1,1),('{rid}','review','tokens',1024,1024)")
    db.sql(a, f'BEGIN; SET LOCAL ROLE {OWNER};'+';'.join(ops)+'; COMMIT')
    return Point(rid,2,2,1,sealed.binding,sealed.canonical,pins['policy'],choices[0][0])


def bind_fixture_frame(db, a, p, frame, model):
    """Rebind only an unaccepted fixture to exercise a specific integrity check."""
    fields = ref.inspect(frame.canonical)
    db.sql(a,f"BEGIN; SET LOCAL ROLE {OWNER}; UPDATE {SCHEMA}.decision SET snapshot_frame={lit(frame.canonical)},"
             f"binding={lit(frame.binding)} WHERE run_id='{p.run}' AND point_no={p.point} AND status='open'; "
             f"UPDATE {SCHEMA}.evaluation SET charge_frame={lit(charge(model,p.attempt,frame.binding,fields[14]))} "
             f"WHERE run_id='{p.run}' AND point_no={p.point} AND try_no={p.attempt}; COMMIT")


def claimant(db, a, ev, rid, *, second=False):
    raw = k13.decode_reply(k13.claim(db,ev,rid,'claim-one'),'accepted')
    if second:
        raw = k13.decode_reply(k13.claim(db,ev,rid,'claim-two'),'accepted')
    v = ref.inspect(raw[38:]); actual_id = int(db.scalar(a, f"SELECT offer_id::text FROM {SCHEMA}.offer WHERE run_id='{rid}'"))
    return Point(rid,1,1,raw[5],raw[6:38],raw[38:],v[9],actual_id),raw


def snapshot(db, c, p):
    return {t: db.sql(c, f'SELECT to_jsonb(q)::text FROM {SCHEMA}.{t} q WHERE ' +
            (f"q.session_id=(SELECT session_id FROM {SCHEMA}.runs WHERE run_id='{p.run}')" if t in
             ('command_request','sessions','start_profile','session_binding')
             else f"q.run_id='{p.run}'")+' ORDER BY 1') for t in TABLES}


def totals(db, c, p):
    values = db.sql(c, f"""SELECT unit,cap,reserved,used,released,held FROM {SCHEMA}.run_budget WHERE run_id='{p.run}' ORDER BY unit""")
    result = {row[0]:list(map(int,row[1:])) for row in values}
    for unit,(cap,reserved,used,released,held) in result.items():
        require(reserved==used+released+held and used+held<=cap,'UNIT_CONSERVATION')
        sum_row = db.sql(c, f"SELECT coalesce(sum(reserved),0),coalesce(sum(used),0),coalesce(sum(released),0),coalesce(sum(held),0) "
                         f"FROM {SCHEMA}.budget_hold WHERE run_id='{p.run}' AND unit='{unit}'")[0]
        require(list(map(int,sum_row)) == [reserved,used,released,held], 'ITEM_LEDGER_DISAGREEMENT')
    return result


def runner(db, a, abi, n, p, normal, dispatch, env, receipt=None, allowed=('selection',None)):
    # All PG clients here are deliberately idle; the claiming writer was closed by the caller.
    require(all(db.transactionStatus(c)==0 for c in db.connections),'RUNNER_OPEN_XACT')
    policy_file = abi.workspace[n][2]/p.policy.hex()
    if receipt is not None:
        pin_rows = db.sql(a, f"SELECT requirement,encode(artifact_digest,'hex'),encode(pin_frame,'hex') FROM {SCHEMA}.run_pin "
                           f"WHERE run_id='{p.run}' AND requirement IN ('bundle','input') ORDER BY requirement")
        raw_input = abi.workspace[n][0]/'publications'/bytes.fromhex(pin_rows[1][2])[55:71].hex()/'input'/pin_rows[1][1]
        payload = {'delivery':'accepted','committed':True,'connection_released':True,'reply':receipt.hex(),
                   'profile':str(k13.PROFILE),'profile_sha':h(k13.PROFILE.read_bytes()).hex(),
                   'policy':str(policy_file),'policy_sha':p.policy.hex(),'input':str(raw_input),
                   'input_sha':pin_rows[1][1],'pin_graph_sha':pin_rows[0][1]}
        response = json.loads(subprocess.check_output([dispatch],input=k11.encoded(payload).encode(),env=env,timeout=12))
    else:
        payload = {'op':'frame','frame':p.frame.hex(),'expected':p.binding.hex()}
        output = subprocess.check_output([normal,k13.PROFILE,policy_file,p.policy.hex()],
                                         input=k11.encoded(payload).encode(),env=env,timeout=12)
        adm,response=map(json.loads,output.splitlines())
        require(adm['admitted'],'DIRECT_NOT_ADMITTED')
    require((response['class'],response['code'])==allowed and response['call_started'],'NATIVE_CLASS_OR_MISSING_CALL')
    if allowed[0]=='selection':
        x=response['selection']; require(x['point_no']==str(p.point) and x['revision']==str(p.revision)
            and x['binding']==p.binding.hex() and int(x['offer_id'])==p.offer,'NATIVE_WRONG_PROPOSAL')
        return bytes(x['next_state'])
    require(response['selection'] is None,'NO_CHOICE_FABRICATED_PROPOSAL')


def one(args, root):
    bundle,clang,sdk,leaves,pins,tc=k13.inputs(args)
    actual_paths=(SQL,CONTRACT,Path(__file__))
    pinned_files={str(p.relative_to(ROOT)):h(p.read_bytes()).hex() for p in actual_paths}
    offline=k11.witness(root,root.with_name(root.name+'-denied'))
    require(offline=={'inet_denials':8,'private_unix':True,'outside_unix_denied':True},'OFFLINE_BOUNDARY')
    tools=k12.compile_tools(root,bundle,clang,sdk)
    dispatch,normal,env=k13.native_build(root,tc)
    pg=root/'pg'; pg.mkdir(mode=0o700)
    cases={}
    with k11.cluster(pg,bundle,args.native_install) as (db,a,secret):
        db.sql(a,'CREATE EXTENSION pgagent_blood')
        for path in (k11.MIGRATION,k12.SQL,k13.SQL): db.sql(a,'BEGIN;\n'+path.read_text()+'\nCOMMIT',label=path.name)
        migrate='BEGIN;\n'+SQL.read_text()+'\nCOMMIT'
        db.sql(a,'GRANT USAGE ON SCHEMA pgagent_native TO pgagent_v30_readonly')
        db.sql(a,migrate,label='acl.install_leak',expected='55000',field=('M','K14_NATIVE_ACL'))
        db.sql(a,'ROLLBACK')
        db.yes(a,f"SELECT to_regprocedure('{SCHEMA}.accept_v1({BIND})') IS NULL AND "
                 "NOT has_function_privilege('pgagent_v30_owner','pgagent_native.check_offer(bytea,bytea,bigint,integer)','EXECUTE')",'INSTALL_LEAK_PARTIAL')
        db.sql(a,'REVOKE USAGE ON SCHEMA pgagent_native FROM pgagent_v30_readonly')
        db.sql(a,migrate,label=SQL.name)
        accounts={role:('k14_'+role,db.create_login(a,'k14_'+role,grp)) for role,grp in k11.GROUPS.items()}
        ev_login,ev_pw=accounts['evaluation']; ev=db.connect('postgres',ev_login,ev_pw)
        cmd,cmd_pw=accounts['command']; abi=DeployedGate(db,a,root,tools,leaves)
        k12.file_exclusive(root/(cmd+'.pw'),cmd_pw.encode())
        # Distinct socket/backend reads committed rows; evaluator cannot read the tables.
        obs=db.connect('postgres','k11_install',secret)
        require(db.backendPID(obs)!=db.backendPID(a),'OBSERVER_BACKEND_NOT_INDEPENDENT')
        starts={}
        for n in range(1,14):
            abi.provision(n,cmd)
            if n!=10:
                db.sql(a,f"INSERT INTO {SCHEMA}.session_binding SELECT '{k12.sid(n)}','{k12.sid(n+100)}',oid,rolname,true "
                       f"FROM pg_roles WHERE rolname='{ev_login}'")
            starts[n]=abi.once(n,'start',login=cmd,payload=abi.input(f'i{n}',b'private K1.4 input'),mask='3')['run_id']

        def inspect_case(label,p,q,before,expected,*,fresh_effects=0,alias=False):
            out=([q[0][0],q[0][1]] if q else [None,None]); require(out==list(expected), 'RETURN:'+label+':'+str(out))
            after=snapshot(db,obs,p)
            changed=sorted(t for t in before if before[t]!=after[t]); new_effects=len(after['effect'])-len(before['effect'])
            require(new_effects==fresh_effects and len(before['decision'])==len(after['decision']),'SUCCESSOR_COUNT:'+label)
            if expected[0] in ('rejected','conflict'):
                require(not changed and q[0][2] is None,'NEGATIVE_WROTE:'+label)
            if expected[0]=='replay':
                require(changed==(['command_request'] if alias else []),'REPLAY_WROTE:'+label)
            cases[label]={'status':out[0],'code':out[1],'effects':new_effects,'new_points':0,'changed':changed,'budget':totals(db,obs,p)}
            return q[0][2]

        def invoke(label,p,key,expected,*,fresh_effects=0,alias=False,state=b'z',**changes):
            before=snapshot(db,obs,p)
            q=db.sql(ev,p.query(key,state=state,**changes))
            require(db.transactionStatus(ev)==0,'EVAL_NOT_IDLE:'+label)
            return inspect_case(label,p,q,before,expected,fresh_effects=fresh_effects,alias=alias)

        def refused(label,p,code,**kw):
            return invoke(label,p,label,('rejected',code),**kw)

        def close_eval():
            require(db.transactionStatus(ev)==0,'CLOSE_OPEN_XACT')
            db.connections.remove(ev); db.finish(ev)

        first,receipt=claimant(db,a,ev,starts[1]); close_eval()
        next_state=runner(db,a,abi,1,first,normal,dispatch,env,receipt)
        ev=db.connect('postgres',ev_login,ev_pw)
        original=invoke('started-ask',first,'first-accept',('accepted',None),fresh_effects=1,state=next_state)
        raw=bytes.fromhex(original)
        require(raw[:42]==b'K14R\x01\x01'+first.binding+si(1,4) and len(raw)==58,'ASK_RESULT_WIRE')
        effect_id,req,reserve=db.sql(a,f"SELECT effect_id,encode(request_frame,'hex'),encode(reservation_frame,'hex') FROM {SCHEMA}.effect WHERE run_id='{first.run}'")[0]
        frozen_offer=bytes.fromhex(db.scalar(a,f"SELECT encode(offer_frame,'hex') FROM {SCHEMA}.offer WHERE run_id='{first.run}'"))
        require(UUID(effect_id).bytes==raw[42:] and bytes.fromhex(req)==b'K14Q\x01'+first.binding+h(frozen_offer)+b'\x00'+si(1,4)+si(97,4)+frozen_offer
                and bytes.fromhex(reserve)==b'K14H\x01'+si(1,8)+si(1024,8)+si(0,8),'ASK_REQUEST_WIRE')
        db.yes(a,f"SELECT stage='executing' AND state_frame={lit(next_state)} AND revision=2 AND fact_hi=2 FROM {SCHEMA}.runs WHERE run_id='{first.run}'",'ACCEPT_STATE_HEAD')
        # A later trusted transition can change state; historical acceptance still returns the original bytes.
        db.sql(a,f"UPDATE {SCHEMA}.runs SET revision=3,state_frame='later private state'::bytea WHERE run_id='{first.run}'")
        require(invoke('same-key',first,'first-accept',('replay',None),state=next_state)==original,'SAME_KEY_BYTES')
        require(invoke('new-key',first,'other-transmission',('replay',None),state=next_state,alias=True)==original,'ALIAS_BYTES')
        db.yes(a,f"SELECT count(*)=1 FROM {SCHEMA}.command_request x JOIN {SCHEMA}.command_request y "
                 f"USING (principal_id,session_id) WHERE x.session_id='{k12.sid(1)}' AND x.request_key='first-accept' "
                 f"AND y.request_key='other-transmission' AND (x.operation,y.operation)=('accept','accept') "
                 f"AND x.request_frame=y.request_frame AND y.request_digest=sha256(x.request_frame) "
                 f"AND x.result_frame=y.result_frame AND y.result_frame={lit(raw)}",'ALIAS_CONTENT')
        invoke('proposal-conflict',first,'different-state',('conflict','PROPOSAL_CONFLICT'),state=b'different')
        db.sql(a,f"UPDATE {SCHEMA}.session_binding SET active=false WHERE session_id='{k12.sid(1)}' AND login_name='{ev_login}'")
        invoke('revoked-replay',first,'first-accept',('rejected','UNAVAILABLE'),state=next_state)
        db.sql(a,f"UPDATE {SCHEMA}.session_binding SET active=true WHERE session_id='{k12.sid(1)}' AND login_name='{ev_login}'")
        require(invoke('reauthorized-replay',first,'first-accept',('replay',None),state=next_state)==original,'REAUTHORIZED_ORIGINAL_BYTES')

        batch=trusted_later(db,a,starts[2],'model-batch',[(0,1)],existing=True,forced=True,seq=3)
        close_eval(); adv=runner(db,a,abi,2,batch,normal,dispatch,env); ev=db.connect('postgres',ev_login,ev_pw)
        invoke('two-tools',batch,'batch',('accepted',None),fresh_effects=2,state=adv)
        require(cases['two-tools']['budget']=={'steps':[8,4,0,0,4],'tokens':[4096,1024,0,0,1024],'tool_calls':[2,2,0,0,2]},'DUPLICATE_CLOSING_OR_WRONG_BATCH_COST')
        effect_rows=db.sql(a,f"SELECT e.ordinal,e.state,m.slot,encode(m.target_digest,'hex'),encode(m.argument,'hex'),"
                           f"encode(e.request_frame,'hex'),encode(e.reservation_frame,'hex') FROM {SCHEMA}.effect e "
                           f"JOIN {SCHEMA}.batch_member m USING (run_id,point_no,ordinal) WHERE e.run_id='{batch.run}' ORDER BY e.ordinal")
        stored=bytes.fromhex(db.scalar(a,f"SELECT encode(offer_frame,'hex') FROM {SCHEMA}.offer WHERE run_id='{batch.run}'"))
        require(len(effect_rows)==2 and stored[52:56]==si(3,4) and ref.inspect(batch.frame)[19][0][1]==3,
                'BATCH_ITEM_COUNT_OR_FACT_REFERENCE')
        for ordinal,(i,s,slot,pin,arg,wire,reserve) in enumerate(effect_rows,1):
            member=member_wire(ordinal,int(slot),bytes.fromhex(pin),bytes.fromhex(arg))
            require((i,s,slot)==(str(ordinal),'ready',str(ordinal+2)) and bytes.fromhex(pin)==abi.leaves[ordinal+1]
                    and bytes.fromhex(wire)==b'K14Q\x01'+batch.binding+h(stored)+b'\x01'+si(ordinal,4)+si(len(member),4)+member
                    and bytes.fromhex(reserve)==b'K14H\x01'+si(1,8)+si(0,8)+si(1,8),'BATCH_MEMBER_BYTES')
        short=trusted_later(db,a,starts[3],'model-batch',[(17,1)],tool_cap=1)
        refused('whole-batch-budget',short,'BUDGET_EXCEEDED')
        closing_short=trusted_later(db,a,starts[12],'model-batch',[(17,1)],step_cap=2)
        refused('closing-budget',closing_short,'BUDGET_EXCEEDED')
        inflated=trusted_later(db,a,starts[13],'model-batch',[(17,1)],step_cap=3,existing=True)
        v=dict(ref.inspect(inflated.frame)); del v[11]
        available_steps,tokens,ms=v[18]
        require(available_steps==2,'BUDGET_PROJECTION_FIXTURE')
        v[18]=[available_steps+1,tokens,ms]
        v[17]=h(b'K13B\x01'+si(available_steps+1,4)+si(tokens,8)+si(ms,8)+abi.leaves[1])
        forged=ref.seal(v)
        bind_fixture_frame(db,a,inflated,forged,abi.leaves[1])
        db.yes(a,f"SELECT pgagent_native.check_offer({lit(forged.canonical)},{lit(forged.binding)},{inflated.offer},1)=1",
               'NATIVE_DOES_NOT_RECHECK_TYPED_LEDGER')
        refused('inflated-budget-projection',inflated,'BAD_SEAL',binding=forged.binding)
        db.sql(a,f"UPDATE {SCHEMA}.batch_member SET argument='substituted'::bytea WHERE run_id='{short.run}' AND ordinal=2")
        refused('changed-batch-parameter',short,'BAD_SEAL')

        full=trusted_later(db,a,starts[4],'answer-candidate',[(41,2),(73,0)],forced=True)
        refused('forced-review',full,'REVIEW_REQUIRED')
        refused('review-owner-not-installed',full,'REVIEW_NOT_ENABLED',offer=73)
        before=snapshot(db,obs,full); close_eval()
        control=runner(db,a,abi,4,full,normal,dispatch,env)
        require(control==b'','DIRECT_PUBLISH_CONTROL_STATE')
        v=dict(ref.inspect(full.frame)); del v[11]
        # Recompute the full filtered offer commitment, not just Key20's list.
        review_offer=bytes.fromhex(db.scalar(a,f"SELECT encode(offer_frame,'hex') FROM {SCHEMA}.offer WHERE run_id='{full.run}' AND offer_id=73"))
        v[14]=h(b'K13L\x01'+si(1,4)+review_offer); v[20]=[[73,[0,2],1]]
        filtered=ref.seal(v)
        runner(db,a,abi,4,Point(full.run,2,2,1,filtered.binding,filtered.canonical,full.policy,73),normal,dispatch,env,allowed=('fault','no-choice'))
        require(before==snapshot(db,obs,full),'NO_CHOICE_WRITES')
        cases['filtered-nonempty-direct']={'status':'not_applicable','code':'no-choice','effects':0,'new_points':0,'changed':[],'budget':totals(db,obs,full)}
        ev=db.connect('postgres',ev_login,ev_pw)
        optional=trusted_later(db,a,starts[5],'answer-candidate',[(41,2)])
        refused('publish-not-enabled',optional,'PUBLISH_DISABLED')
        db.sql(a,f"DELETE FROM {SCHEMA}.accept_profile WHERE run_id='{optional.run}'")
        refused('missing-later-profile',optional,'PROFILE_UNAUTHORIZED')

        stop=trusted_later(db,a,starts[6],'model-batch',[(17,5)],forced=True,existing=True)
        terminal=bytes.fromhex(invoke('stop',stop,'stop-key',('accepted',None)))
        require(terminal==b'K14R\x01\x02'+stop.binding+si(0,4),'STOP_RESULT')
        require(cases['stop']['budget']=={'steps':[8,2,0,2,0],'tokens':[4096,1024,0,1024,0],'tool_calls':[2,0,0,0,0]},'STOP_NOT_RELEASED')
        db.yes(a,f"SELECT stage='failed' AND state_frame='z'::bytea FROM {SCHEMA}.runs WHERE run_id='{stop.run}'",'STOP_NOT_TERMINAL')
        successor=abi.once(6,'new-run',login=cmd,payload=abi.input('new-run-input',b'another run same session'),mask='3')['run_id']
        cross,_=claimant(db,a,ev,successor)
        invoke('cross-run-key',cross,'stop-key',('conflict','KEY_CONFLICT'))

        mismatch,_=claimant(db,a,ev,starts[7])
        v=dict(ref.inspect(mismatch.frame)); del v[11]
        v[20]=[[mismatch.offer,[5],1]]; poison=ref.seal(v)
        bind_fixture_frame(db,a,mismatch,poison,abi.leaves[1])
        db.yes(a,f"SELECT pgagent_native.check_offer({lit(poison.canonical)},{lit(poison.binding)},{mismatch.offer},5)=1",'NATIVE_MISMATCH_CONTROL')
        before=snapshot(db,obs,mismatch); pid=db.backendPID(ev)
        db.sql(ev,mismatch.query('native-mismatch',binding=poison.binding),label='native.family_mismatch',
               expected='22023',field=('M','pgagent_blood input refused'))
        require(snapshot(db,obs,mismatch)==before and db.backendPID(ev)==pid and db.transactionStatus(ev)==0,'NATIVE_ROLLBACK')
        cases['native-mismatch']={'sqlstate':'22023','writes':0}
        v[20]=[[mismatch.offer,[0,2],1]]; wrong_mode=ref.seal(v)
        bind_fixture_frame(db,a,mismatch,wrong_mode,abi.leaves[1])
        db.yes(a,f"SELECT pgagent_native.check_offer({lit(wrong_mode.canonical)},{lit(wrong_mode.binding)},{mismatch.offer},0)=1",'NATIVE_DOES_NOT_RECHECK_MODE')
        refused('same-family-wrong-mode',mismatch,'BAD_SEAL',binding=wrong_mode.binding)

        late=trusted_later(db,a,starts[8],'model-batch',[(17,1)],forced=True)
        db.sql(a,f"""CREATE FUNCTION {SCHEMA}.k14_test_abort() RETURNS trigger LANGUAGE plpgsql
          SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $t$
          DECLARE rid uuid := encode(substring(NEW.request_frame FROM 6 FOR 16),'hex')::uuid;
          BEGIN
            IF (SELECT count(*) FROM {SCHEMA}.effect e WHERE e.run_id=rid)<>2
               OR (SELECT count(*) FROM {SCHEMA}.budget_hold h WHERE h.run_id=rid)<>7
               OR NOT EXISTS (SELECT FROM {SCHEMA}.accept_once x WHERE x.run_id=rid AND x.result_frame=NEW.result_frame)
               OR NOT EXISTS (SELECT FROM {SCHEMA}.runs r JOIN {SCHEMA}.decision d USING (run_id)
                   JOIN {SCHEMA}.run_fact f USING (run_id) WHERE r.run_id=rid AND r.stage='executing'
                   AND r.state_frame='z'::bytea AND d.status='consumed' AND f.kind='accepted') THEN
              RAISE EXCEPTION USING ERRCODE='P1402', MESSAGE='fixture did not see complete write set';
            END IF;
            RAISE EXCEPTION USING ERRCODE='P1401', MESSAGE='fixture late failure';
          END $t$;
          CREATE CONSTRAINT TRIGGER k14_test_abort AFTER INSERT ON {SCHEMA}.command_request
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.request_key='late') EXECUTE FUNCTION {SCHEMA}.k14_test_abort()""")
        before=snapshot(db,obs,late); pid=db.backendPID(ev); db.sql(ev,'BEGIN')
        require(db.sql(ev,late.query('late'))[0][0]=='accepted','LATE_TRIGGER_BEFORE_WRITES')
        require(snapshot(db,obs,late)==before,'LATE_UNCOMMITTED_VISIBLE')
        db.sql(ev,'COMMIT',label='late.commit',expected='P1401')
        require(snapshot(db,obs,late)==before and db.backendPID(ev)==pid and db.transactionStatus(ev)==0,'LATE_PARTIAL_COMMIT')
        cases['late-commit']={'sqlstate':'P1401','writes':0,'same_backend':True}
        db.sql(a,f'DROP TRIGGER k14_test_abort ON {SCHEMA}.command_request; DROP FUNCTION {SCHEMA}.k14_test_abort()')
        invoke('late-retry',late,'late',('accepted',None),fresh_effects=2)
        db.sql(a,f"UPDATE {SCHEMA}.accept_once SET result_frame='corrupt private result'::bytea WHERE run_id='{late.run}'")
        invoke('inconsistent-original-key',late,'late',('rejected','ACCEPT_RECEIPT_INCONSISTENT'))
        refused('inconsistent-new-key',late,'ACCEPT_RECEIPT_INCONSISTENT')

        race,_=claimant(db,a,ev,starts[9],second=True); peer=db.connect('postgres',ev_login,ev_pw)
        db.sql(a,f"BEGIN; SELECT session_id FROM {SCHEMA}.sessions WHERE session_id='{k12.sid(9)}' FOR UPDATE")
        counts=False
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(db.sql,c,race.query(key)) for c,key in ((ev,'race-a'),(peer,'race-b'))]
            try:
                until=time.monotonic()+3
                while time.monotonic()<until:
                    if db.scalar(obs,f"SELECT count(*)::text FROM pg_stat_activity WHERE usename='{ev_login}' AND wait_event_type='Lock'")=='2':
                        counts=True; break
                    time.sleep(.015)
            finally:
                db.sql(a,'COMMIT')
            accepted=[f.result(timeout=8)[0] for f in futures]
        require(counts and sorted(x[0] for x in accepted)==['accepted','replay'] and accepted[0][2]==accepted[1][2],'RACE_DUPLICATE_OR_UNOBSERVED')
        db.yes(obs,f"SELECT count(*)=1 FROM {SCHEMA}.effect WHERE run_id='{race.run}'",'RACE_EFFECT_COUNT')
        cases['concurrent-accept']={'blocked_contenders':2,'accepted':1,'replay':1,'effects':1,'budget':totals(db,obs,race)}

        bad,_=claimant(db,a,ev,starts[11],second=True)
        refused('missing-binding-login',Point(starts[10],bad.point,bad.revision,bad.attempt,bad.binding,bad.frame,bad.policy,bad.offer),'UNAVAILABLE')
        refused('wrong-point',bad,'POINT_NOT_FOUND',point=2)
        refused('older-try',bad,'STALE_TRY',attempt=1)
        refused('wrong-revision',bad,'STALE_REVISION',revision=2)
        refused('wrong-input-binding',bad,'BAD_BINDING',binding=b'q'*32)
        refused('wrong-artifact',bad,'BAD_LOADED_POLICY',policy=b'a'*32)
        refused('oversized-state',bad,'BAD_STATE',state=b'x'*65537)
        refused('not-offered',bad,'BAD_OFFER',offer=4294967295)
        old_charge=bytes.fromhex(db.scalar(a,f"SELECT encode(charge_frame,'hex') FROM {SCHEMA}.evaluation "
                                          f"WHERE run_id='{bad.run}' AND try_no=1"))
        db.sql(a,f"UPDATE {SCHEMA}.evaluation SET charge_frame='wrong older charge'::bytea WHERE run_id='{bad.run}' AND try_no=1")
        refused('older-charge-invalid',bad,'BAD_SEAL')
        db.sql(a,f"UPDATE {SCHEMA}.evaluation SET charge_frame={lit(old_charge)} WHERE run_id='{bad.run}' AND try_no=1")
        db.sql(a,f"UPDATE {SCHEMA}.runs SET state_frame='advanced state'::bytea WHERE run_id='{bad.run}'")
        refused('state-not-sealed',bad,'BAD_SEAL')
        db.sql(a,f"UPDATE {SCHEMA}.runs SET deadline=clock_timestamp()-interval '1 second' WHERE run_id='{bad.run}'")
        refused('past-deadline',bad,'DEADLINE')

        for role,(login,pw) in accounts.items():
            c=db.connect('postgres',login,pw)
            db.sql(c,f'SELECT pgagent_native.check_offer({lit(first.frame)},{lit(first.binding)},{first.offer},0)',
                   label='acl.native.'+role,expected='42501')
            db.sql(c,f"UPDATE {SCHEMA}.run_budget SET held=0 WHERE run_id='{first.run}'",label='acl.ledger.'+role,expected='42501')
            if role!='evaluation': db.sql(c,first.query('acl-only'),label='acl.accept.'+role,expected='42501')
            else: db.sql(c,f'SELECT {SCHEMA}.k14_time(decode(\'00\',\'hex\'))',label='acl.helper.evaluation',expected='42501')
            if role in ('evaluation','command'):
                db.sql(c,f"INSERT INTO {SCHEMA}.accept_profile (run_id,bundle_digest,review_required,tool_cap) "
                       f"VALUES ('{first.run}',sha256('fixture'::bytea),false,0)",label='acl.provision.'+role,expected='42501')
            if role=='evaluation':
                db.sql(c,f"SELECT private_frame FROM {SCHEMA}.run_fact WHERE run_id='{first.run}'",
                       label='acl.private_fact.evaluation',expected='42501')
        for table in ('attempt','send_authorization','send_outcome','receipt','stream_head','entry'):
            db.yes(a,f'SELECT NOT EXISTS (SELECT FROM {SCHEMA}.{table})','NOT_RUN_WROTE:'+table)
        require(all(db.transactionStatus(c)==0 for c in db.connections),'FINAL_OPEN_TRANSACTION')
        sqlstates=db.states
    require(k13.inputs(args)[4]==pins and all(h((ROOT/p).read_bytes()).hex()==sha for p,sha in pinned_files.items()),'INPUT_DRIFT')
    require(len(cases)==36 and len(sqlstates)==21, 'DENOMINATOR:'+str((len(cases),len(sqlstates))))
    # Case dictionaries retain only semantic results; raw identity, timing and private rows stay local.
    return {'cases':cases,'sqlstates':sqlstates,'input_pins':pins,'source_pins':pinned_files,'offline':offline,'owned_postmaster_stopped':True}


def main():
    os.umask(0o077)
    ap=argparse.ArgumentParser(description=__doc__)
    names=('pgembed-source','native-install','policy-delivery','clang','rustc','engine-deps','wasm-tools')
    for name in names: ap.add_argument('--'+name,type=Path,required=True)
    ap.add_argument('--child',type=Path,help=argparse.SUPPRESS)
    args=ap.parse_args(); schema='v30-k1-4-accept-branches-v1'
    try:
        if args.child:
            signal.signal(signal.SIGTERM,k11.close_on_timeout)
            os.environ.update(k13.env_for(args.child,args))
            print(k11.encoded(one(args,args.child)),end='')
            return 0
        root=Path(tempfile.mkdtemp(prefix='pg30-k14-',dir=k11.TMP)); print(f'Private retained evidence: {root}',file=sys.stderr,flush=True)
        rounds=[]
        for n in (1,2):
            sub=root/f'r{n}'; sub.mkdir(mode=0o700); sub.with_name(sub.name+'-denied').mkdir(mode=0o700)
            profile=sub/'offline.sb'; profile.write_text(k11.offline_profile(sub),encoding='utf-8')
            argv=[k11.SANDBOX,'-f',profile,Path(sys.executable).resolve(),'-B',Path(__file__).resolve()]
            for name in names: argv.extend(('--'+name,getattr(args,name.replace('-','_'))))
            rc,raw=k11.run_child([*argv,'--child',sub],sub); require(rc==0,'ROUND_FAILED:'+str(n)); rounds.append(json.loads(raw))
        require(rounds[0]==rounds[1],'SEMANTIC_ROUND_DRIFT')
        print(k11.encoded({'status':'pass','schema':schema,'rounds':2,'observations':rounds[0],'not_run':NOT_RUN}),end='')
        return 0
    except (k11.pg_boot.GateError,ValueError,KeyError,OSError,subprocess.SubprocessError) as e:
        print(k11.encoded({'status':'fail','schema':schema,'reason':str(e) if isinstance(e,ValueError) else type(e).__name__,'not_run':NOT_RUN}),end='')
        return 2


if __name__=='__main__':
    raise SystemExit(main())
