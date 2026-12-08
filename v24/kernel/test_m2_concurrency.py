#!/usr/bin/env python3
"""M2 concurrency gate: single binding/successor under same-key races."""
from __future__ import annotations
import sys,threading
from pathlib import Path
from uuid import uuid4
from psycopg2.extras import Json,register_uuid
register_uuid()
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from v24.s1.setup_db import server_helper_scope,setup_db

def check(v,d=''):
    if not v: raise AssertionError(d or 'check failed')
def one(c,q,p=()):
    with c.cursor() as cur: cur.execute(q,p); return cur.fetchone()[0]
def principal(c): return one(c,'SELECT v24.principal_id(session_user)')
def count(c,t):
    v=one(c,f'SELECT count(*) FROM v24.{t}'); c.rollback(); return v
BUDGET={'steps':1,'tokens':20,'tool_calls':1,'wall_ms':200}

def race(db,worker):
    barrier=threading.Barrier(3)
    results=[None,None]; errors=[]
    def run(i):
        conn=db.connect('admin')
        try:
            barrier.wait(); results[i]=worker(conn); conn.commit()
        except Exception as exc:
            conn.rollback(); errors.append(exc)
        finally: conn.close()
    ts=[threading.Thread(target=run,args=(i,)) for i in range(2)]
    for t in ts:t.start()
    barrier.wait()
    for t in ts:t.join(20)
    check(not errors,errors)
    check(all(r is not None for r in results),results)
    return results

def test_concurrent_start(db):
    admin=db.connect('admin'); owner=db.connect()
    scope=one(admin,"SELECT v24.scope_control('create_root',NULL,'{}',NULL,'m2-race-root')")['emitted'][0]
    sid=uuid4(); admin.commit()
    before_runs=count(owner,'runs')
    def worker(conn):
        return one(conn,'SELECT v24.session_start(%s,%s,%s,NULL,%s,%s,%s)',(principal(conn),sid,scope,Json({}),Json(BUDGET),'race-start'))
    a,b=race(db,worker)
    check(a==b and a.get('disposition')=='committed',(a,b))
    check(count(owner,'runs')==before_runs+1,'concurrent starts created multiple runs')
    check(count(owner,'session_bindings')==1 and count(owner,'session_commands')==1,'outer authority duplicated')
    admin.close();owner.close()
    print('[passed] concurrent_first_start_single_binding')

def test_concurrent_terminal_successor(db):
    admin=db.connect('admin'); owner=db.connect(); pa=principal(admin)
    scope=one(admin,"SELECT v24.scope_control('create_root',NULL,'{}',NULL,'m2-race-root2')")['emitted'][0]
    sid=uuid4()
    start=one(admin,'SELECT v24.session_start(%s,%s,%s,NULL,%s,%s,%s)',(pa,sid,scope,Json({}),Json(BUDGET),'term-start'))
    run=start['emitted'][0]
    cancel=one(admin,'SELECT v24.session_cancel(%s,%s,%s,%s,%s)',(pa,sid,run,1,'term-cancel'))
    check(cancel['disposition']=='committed',cancel)
    generation=one(admin,'SELECT v24.resolve_session(%s,%s)',(pa,sid))['run']['driving_generation']
    admin.commit(); before_runs=count(owner,'runs')
    def worker(conn):
        return one(conn,'SELECT v24.session_steer(%s,%s,%s,%s,%s,%s,%s,%s)',(principal(conn),sid,'next',Json({'prompt':'n'}),Json(BUDGET),run,generation,'race-terminal'))
    a,b=race(db,worker)
    check(a==b and a.get('disposition')=='committed',(a,b))
    check(count(owner,'runs')==before_runs+1,'concurrent terminal steers created multiple successors')
    resolved=one(admin,'SELECT v24.resolve_session(%s,%s)',(pa,sid))
    check(resolved['session']['current_run_id']==a['emitted'][0] and resolved['session']['binding_generation']==2,resolved)
    admin.close();owner.close()
    print('[passed] concurrent_terminal_successor_single_switch')

def test_lock_order_static():
    sql=(ROOT/'v24/sql/48_session.sql').read_text()
    session_lock="pg_catalog.pg_advisory_xact_lock(hashtextextended("
    global_lock='pg_catalog.pg_advisory_xact_lock(24, 1)'
    check(sql.count(session_lock)==4 and sql.count(global_lock)==4,(sql.count(session_lock),sql.count(global_lock)))
    pos=0
    for _ in range(4):
        sidx=sql.index(session_lock,pos); gidx=sql.index(global_lock,sidx)
        check(sidx<gidx,'global advance lock precedes session lock')
        pos=gidx+len(global_lock)
    check('hashtextextended(\n    \'v24-session:\'' in sql or "hashtextextended('v24-session:" in sql,'lock expression is not single-bigint shape')
    print('[passed] lock_order_static')

def main():
    test_lock_order_static()
    with server_helper_scope(),setup_db() as db:
        test_concurrent_start(db); test_concurrent_terminal_successor(db)
    print('[passed] v24 kernel M2 concurrency')
if __name__=='__main__': main()
