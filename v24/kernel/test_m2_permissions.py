#!/usr/bin/env python3
"""M2 exact permission/definer contract gate."""
from __future__ import annotations
import re, sys
from pathlib import Path
from uuid import uuid4
import psycopg2
from psycopg2.extras import Json, register_uuid
register_uuid()
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from v24.s1.setup_db import server_helper_scope,setup_db

def check(v,d=''):
    if not v: raise AssertionError(d or 'check failed')
def one(c,q,p=()):
    with c.cursor() as cur: cur.execute(q,p); return cur.fetchone()[0]
def rows(c,q,p=()):
    with c.cursor() as cur: cur.execute(q,p); return cur.fetchall()
def principal(c): return one(c,'SELECT v24.principal_id(session_user)')
def denied(conn,sql,params=()):
    try:
        one(conn,sql,params)
    except psycopg2.errors.InsufficientPrivilege:
        conn.rollback(); return True
    conn.rollback(); return False

def test_role_matrix(db):
    admin,operator,service=(db.connect(x) for x in ('admin','operator','service'))
    pa=principal(admin)
    scope=one(admin,"SELECT v24.scope_control('create_root',NULL,'{}',NULL,'m2-perm-root')")['emitted'][0]
    sid=uuid4(); budget=Json({'steps':1,'tokens':10,'tool_calls':1,'wall_ms':100})
    started=one(admin,'SELECT v24.session_start(%s,%s,%s,NULL,%s,%s,%s)',(pa,sid,scope,Json({}),budget,'perm-start'))
    check(started['disposition']=='committed',started); run=started['emitted'][0]; admin.commit()
    # Direct calls prove service has no EXECUTE before any wrapper logic.
    calls=[
      ('SELECT v24.resolve_session(%s,%s)',(pa,sid)),
      ('SELECT v24.session_start(%s,%s,%s,NULL,%s,%s,%s)',(pa,uuid4(),scope,Json({}),budget,'svc-start')),
      ('SELECT v24.session_cancel(%s,%s,%s,%s,%s)',(pa,sid,run,1,'svc-cancel')),
      ('SELECT v24.session_respond(%s,%s,%s,%s,%s,%s,%s)',(pa,sid,uuid4(),Json({}),run,1,'svc-respond')),
      ('SELECT v24.session_steer(%s,%s,%s,%s,%s,%s,%s,%s)',(pa,sid,'x',Json({}),budget,run,1,'svc-steer')),
      ('SELECT v24.session_import_binding(%s,%s,%s,%s,%s)',(uuid4(),run,1,None,Json({}))),]
    for sql,args in calls: check(denied(service,sql,args),sql)
    # Operator can execute product commands, but cannot resolve admin's binding.
    po=principal(operator)
    hidden=one(operator,'SELECT v24.resolve_session(%s,%s)',(po,sid))
    check(hidden['error']['code']=='not_found_or_denied',hidden)
    hidden_cancel=one(operator,'SELECT v24.session_cancel(%s,%s,%s,%s,%s)',(po,sid,run,1,'op-hidden'))
    check(hidden_cancel['error']['code']=='not_found_or_denied',hidden_cancel)
    check(not one(operator,"SELECT has_function_privilege(session_user,'v24.session_import_binding(uuid,uuid,bigint,uuid,jsonb)','EXECUTE')"))
    operator.rollback()
    # Admin/operator EXECUTE exists; service does not, for the exact matrix.
    matrix=rows(admin,"""SELECT p.proname::text,has_function_privilege('v24_admin',p.oid,'EXECUTE'),
       has_function_privilege('v24_operator',p.oid,'EXECUTE'),has_function_privilege('v24_service',p.oid,'EXECUTE')
       FROM pg_proc p WHERE p.pronamespace='v24'::regnamespace AND p.proname IN
       ('resolve_session','session_start','session_cancel','session_respond','session_steer','session_import_binding') ORDER BY 1""")
    expected={
      'resolve_session':(True,True,False),'session_start':(True,True,False),
      'session_cancel':(True,True,False),'session_respond':(True,True,False),
      'session_steer':(True,True,False),'session_import_binding':(True,False,False)}
    check({r[0]:tuple(r[1:]) for r in matrix}==expected,matrix)
    admin.commit();operator.close();service.close();admin.close()
    print('[passed] role_matrix_and_non_owner_hiding')

def test_definer_contract(db):
    owner=db.connect()
    definers={r[0] for r in rows(owner,"SELECT DISTINCT proname::text FROM pg_proc WHERE pronamespace='v24'::regnamespace AND prosecdef")}
    expected={'advance','host_effect','host_effects','host_install_fibers','host_request','host_run_effects','host_run_pins','host_runs','host_scope_allowed','host_scope_installs','host_scopes','poll','recoverable_effects','resolve','resolve_session','run_owner','run_projection','session_cancel','session_import_binding','session_respond','session_start','session_steer','wait_check'}
    check(definers==expected,definers)
    readonly=expected-{'advance','session_cancel','session_import_binding','session_respond','session_start','session_steer'}
    for name,vol,src in rows(owner,"SELECT DISTINCT proname::text,provolatile,prosrc FROM pg_proc WHERE pronamespace='v24'::regnamespace AND prosecdef"):
        if name in readonly:
            check(vol=='s' and re.search(r'\b(insert|update|delete|pg_advisory[a-z_0-9]*)\b',src,re.I) is None,(name,vol))
        else:
            check(vol=='v',(name,vol))
        if name.startswith('session_') and name!='session_import_binding':
            check(re.search(r'\b(insert\s+into|update)\s+v24\.(scopes|runs|effects|pins|episodes|fibers|slots|installs|events|requests)\b',src,re.I) is None,name)
    resolve=rows(owner,"SELECT provolatile,prosecdef,proconfig FROM pg_proc WHERE pronamespace='v24'::regnamespace AND proname='resolve_session'")
    check(resolve==[('s',True,['search_path=pg_catalog, v24'])],resolve)
    sql=(ROOT/'v24/sql/50_permissions.sql').read_text()
    check(len(re.findall(r'(?m)^GRANT EXECUTE ON FUNCTION',sql))==34,'grant count drift')
    for table in ('session_bindings','session_commands'):
        for role in ('v24_admin','v24_service','v24_operator'):
            for priv in ('SELECT','INSERT','UPDATE','DELETE'):
                check(not one(owner,'SELECT has_table_privilege(%s,%s,%s)',(role,'v24.'+table,priv)),(role,table,priv))
    owner.rollback();owner.close()
    print('[passed] definer_acl_contract')

def main():
    with server_helper_scope(),setup_db() as db:
        test_role_matrix(db); test_definer_contract(db)
    print('[passed] v24 kernel M2 permissions')
if __name__=='__main__': main()
