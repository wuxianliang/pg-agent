#!/usr/bin/env python3
"""M2 import gate: admin-only binding registration and offline report behavior."""
from __future__ import annotations
import hashlib,json,os,subprocess,sys,tempfile
from pathlib import Path
from uuid import uuid4
import psycopg2
from psycopg2.extras import Json,register_uuid
register_uuid()
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from v24.s1.setup_db import server_helper_scope,setup_db
from v24.kernel.import_sessions import inspect_rows

def check(v,d=''):
    if not v: raise AssertionError(d or 'check failed')
def one(c,q,p=()):
    with c.cursor() as cur: cur.execute(q,p); return cur.fetchone()[0]
def principal(c): return one(c,'SELECT v24.principal_id(session_user)')
def count(c,t):
    v=one(c,f'SELECT count(*) FROM v24.{t}'); c.rollback(); return v
def make_operator_run(owner, operator_principal):
    scope_id,run_id,effect_id=uuid4(),uuid4(),uuid4()
    with owner.cursor() as cur:
        cur.execute("INSERT INTO v24.scopes(scope_id,root_id,route_path,owner_principal,created_by_effect) VALUES (%s,%s,%s,%s,%s)",(scope_id,scope_id,[scope_id],operator_principal,effect_id))
        cur.execute("INSERT INTO v24.runs(run_id,scope_id,status,remaining_steps,remaining_tool_calls,remaining_wall_ms) VALUES (%s,%s,'running',1,1,100)",(run_id,scope_id))
        cur.execute("INSERT INTO v24.effects(effect_id,requester_id,run_id,kind,status,request,request_digest,replay_policy,outcome,settled_at) VALUES (%s,%s,%s,'command_start','succeeded','{}','\\x00','no_replay','{}',now())",(effect_id,operator_principal,run_id))
    owner.commit(); return run_id

BUDGET={'steps':1,'tokens':10,'tool_calls':1,'wall_ms':100}
def make_run(conn,key):
    scope=one(conn,"SELECT v24.scope_control('create_root',NULL,'{}',NULL,%s)",(key+'-scope',))['emitted'][0]
    started=one(conn,'SELECT v24.start(%s,NULL,%s,%s,%s)',(scope,Json({}),Json(BUDGET),key))
    check(started['disposition']=='committed',started)
    conn.commit(); return started['emitted'][0]

def test_import_rpc(db):
    admin,operator,owner=db.connect('admin'),db.connect('operator'),db.connect()
    pa=principal(admin); run=make_run(admin,'import-run')
    sid=uuid4(); before={t:count(owner,t) for t in ('runs','effects','requests','session_bindings')}
    bad=one(admin,'SELECT v24.session_import_binding(%s,%s,%s,%s,%s)',(sid,run,0,None,Json({'x':1})))
    check(bad['error']['code']=='invalid_args',bad)
    missing=one(admin,'SELECT v24.session_import_binding(%s,%s,%s,%s,%s)',(sid,uuid4(),1,None,Json({'x':1})))
    check(missing['error']['code']=='not_found_or_denied',missing)
    ok=one(admin,'SELECT v24.session_import_binding(%s,%s,%s,%s,%s)',(sid,run,1,None,Json({'source':'test','derived':True})))
    check(ok['disposition']=='imported',ok); admin.commit()
    after={t:count(owner,t) for t in before}
    check(after['session_bindings']==before['session_bindings']+1,(before,after))
    check(all(after[t]==before[t] for t in ('runs','effects','requests')),(before,after))
    resolved=one(admin,'SELECT v24.resolve_session(%s,%s)',(pa,sid))
    check(resolved['session']['current_run_id']==run and resolved['session']['binding_generation']==1,resolved)
    check(resolved['session']['import_provenance']['source']=='test',resolved)
    # Duplicate/session and run ambiguity never overwrite the first binding.
    duplicate=one(admin,'SELECT v24.session_import_binding(%s,%s,%s,%s,%s)',(sid,run,9,None,Json({'source':'evil'})))
    check(duplicate['error']['code']=='request_conflict',duplicate)
    other=one(admin,'SELECT v24.session_import_binding(%s,%s,%s,%s,%s)',(uuid4(),run,1,None,Json({'source':'evil'})))
    check(other['error']['code']=='request_conflict',other)
    admin.commit()
    check(resolved['session']['binding_generation']==1,'duplicate import overwrote generation')
    # Operator-owned runs are hidden from the admin importer's owner-match check.
    op_run=make_operator_run(owner,principal(operator))
    hidden=one(admin,'SELECT v24.session_import_binding(%s,%s,%s,%s,%s)',(uuid4(),op_run,1,None,Json({'source':'test'})))
    check(hidden['error']['code']=='not_found_or_denied',hidden)
    admin.rollback()
    admin.close();operator.close();owner.close()
    print('[passed] import_rpc_constraints')

def test_inspect_apply_verify(db):
    admin=db.connect('admin'); run=make_run(admin,'tool-run'); sid=str(uuid4())
    raw={'sessions':[{'session_id':sid,'owner_principal_id':'local','active_run_id':run,
       'active_binding':{'run_id':run},'bindings':[{'run_id':run}],'counter_origin':'legacy_approx','at':'t','receipts':[],'start_index':0},
      {'session_id':str(uuid4()),'owner_principal_id':'other','active_run_id':run,'active_binding':{'run_id':run},'bindings':[]},
      {'session_id':str(uuid4()),'owner_principal_id':'local','active_run_id':None,'active_binding':None,'bindings':[]}]}
    inspected=inspect_rows(raw)
    check([r['status'] for r in inspected]==['candidate','quarantined','quarantined'],inspected)
    check(inspected[1]['reason']=='owner_mapping_required' and inspected[0]['binding_generation']==1,inspected)
    admin.close()
    with tempfile.TemporaryDirectory(prefix='v24-m2-import-') as td:
        input_path=Path(td)/'sessions.json'; input_path.write_text(json.dumps(raw),encoding='utf-8')
        before=input_path.read_bytes()
        for mode in ('inspect','apply','verify'):
            report=Path(td)/f'{mode}.json'
            cmd=[sys.executable,str(ROOT/'v24/kernel/import_sessions.py'),'--input',str(input_path),'--report',str(report)]
            if mode!='inspect': cmd += ['--dsn',db.role_dsn('admin')]
            cmd.append('--'+mode)
            proc=subprocess.run(cmd,cwd=ROOT,text=True,capture_output=True)
            check(proc.returncode==0,(mode,proc.stdout,proc.stderr))
            data=json.loads(report.read_text())
            check(data['rows'][0]['status']=={'inspect':'candidate','apply':'imported','verify':'verified'}[mode],data)
            check(oct(report.stat().st_mode & 0o777)=='0o600','report permissions')
            check(input_path.read_bytes()==before,'input mutated')
            again=subprocess.run(cmd,cwd=ROOT,text=True,capture_output=True)
            check(again.returncode!=0,'report overwritten')
    print('[passed] inspect_apply_verify_reports')

def main():
    with server_helper_scope(),setup_db() as db:
        test_import_rpc(db)
    with server_helper_scope(),setup_db() as db:
        test_inspect_apply_verify(db)
    print('[passed] v24 kernel M2 import')
if __name__=='__main__': main()
