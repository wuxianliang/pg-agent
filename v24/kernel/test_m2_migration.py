#!/usr/bin/env python3
"""M2 migration gate: mechanical artifact, exact baseline gate, wide equality."""
from __future__ import annotations
import json,subprocess,sys,tempfile,uuid
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path
import psycopg2
from psycopg2 import sql as psql
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from v24.s1.setup_db import server_helper_scope,_server_and_base_dsn,_dsn,_create_or_check_group,setup_db
from v24.kernel.migrate_schema_m2 import M1_WIDE_FINGERPRINT,MIGRATION_SQL,migrate,catalog_fingerprint,wide_catalog

M1_COMMIT='94a9d02c24307ca0fc530fe41b285c66805602f2'
M1_ORDER=('00_schema.sql','10_schema.sql','20_triggers.sql','30_advance.sql','40_interpreters.sql','45_capability.sql','46_cleanup.sql','47_verbs.sql','48_loop.sql','49_recovery.sql','49_host_reads.sql','50_permissions.sql')
def check(v,d=''):
    if not v: raise AssertionError(d or 'check failed')
def marked(path,label):
    text=(ROOT/'v24/sql'/path).read_text(); b=f'-- M2-ADDITIVE-BEGIN {label}\n'; e=f'-- M2-ADDITIVE-END {label}\n'
    a=text.index(b)+len(b); return text[a:text.index(e,a)].strip('\n')+'\n'
def test_mechanical_consistency():
    artifact=MIGRATION_SQL.read_text()
    for label in ('session_tables','session_effect_fk'):
        check(marked('10_schema.sql',label) in artifact,label)
    for label in ('session_triggers',): check(marked('20_triggers.sql',label) in artifact,label)
    check((ROOT/'v24/sql/48_session.sql').read_text().strip('\n')+'\n' in artifact,'48_session not byte-embedded')
    check(marked('49_recovery.sql','recovery_cursor') in artifact,'recovery block drift')
    check(marked('50_permissions.sql','session_grants') in artifact,'grant block drift')
    forbidden=('DROP TABLE','DROP FUNCTION','ALTER TABLE v24.runs','ALTER TABLE v24.effects','CREATE OR REPLACE FUNCTION v24.recoverable_effects(uuid, integer')
    check(not any(x in artifact for x in forbidden),'migration artifact is not additive')
    print('[passed] mechanical_additivity')

def create_m1(base,name):
    maintenance=_dsn(base,'postgres'); adm=psycopg2.connect(maintenance); adm.autocommit=True
    with adm.cursor() as cur:
        for group in ('v24_owner','v24_admin','v24_service','v24_operator'): _create_or_check_group(adm,group)
        cur.execute(psql.SQL('CREATE DATABASE {} TEMPLATE template0').format(psql.Identifier(name)))
        cur.execute(psql.SQL('GRANT CREATE ON DATABASE {} TO v24_owner').format(psql.Identifier(name)))
    conn=psycopg2.connect(_dsn(base,name))
    with conn.cursor() as cur: cur.execute('SET ROLE v24_owner')
    for filename in M1_ORDER:
        blob=subprocess.check_output(['git','show',f'{M1_COMMIT}:v24/sql/{filename}'],text=True)
        with conn.cursor() as cur: cur.execute(blob)
    conn.commit(); conn.close()
    return adm,_dsn(base,name)

def drop_db(adm,name):
    adm.autocommit=True
    with adm.cursor() as cur: cur.execute(psql.SQL('DROP DATABASE IF EXISTS {} WITH (FORCE)').format(psql.Identifier(name)))
    adm.close()

def test_exact_baseline_and_wide_equality():
    name='m2mig'+uuid.uuid4().hex[:10]
    with server_helper_scope():
        _,base=_server_and_base_dsn(); adm,dsn=create_m1(base,name)
        try:
            conn=psycopg2.connect(dsn)
            try:
                pre=catalog_fingerprint(conn)
                check(pre==M1_WIDE_FINGERPRINT,(pre,M1_WIDE_FINGERPRINT))
                # Any extra object is drift: the tool must refuse and write nothing.
                with conn.cursor() as cur: cur.execute('CREATE TABLE v24.unapproved_drift(id int)')
                conn.commit()
                refused=migrate(dsn)
                check(refused['status']=='refused' and refused['reason']=='catalog_fingerprint_mismatch',refused)
                check(not _table_exists(conn,'session_bindings'),'refused migration wrote session_bindings')
                with conn.cursor() as cur: cur.execute('DROP TABLE v24.unapproved_drift')
                conn.commit()
                check(catalog_fingerprint(conn)==M1_WIDE_FINGERPRINT,'fixture could not return to baseline')
            finally: conn.close()
            result=migrate(dsn)
            check(result['status']=='migrated',result)
            conn=psycopg2.connect(dsn); migrated=wide_catalog(conn); migrated_fp=catalog_fingerprint(conn); conn.close()
            with setup_db() as fixture:
                fresh_conn=fixture.connect(); fresh=wide_catalog(fresh_conn); fresh_fp=catalog_fingerprint(fresh_conn); fresh_conn.close()
            check(migrated_fp==fresh_fp,(migrated_fp,fresh_fp))
            check(migrated==fresh,'wide catalogs differ despite equal fingerprints')
            check(set(migrated)=={'functions','columns','constraints','indexes','triggers','function_acl','table_acl','schema_acl'},set(migrated))
            print('[passed] exact_baseline_fail_closed_and_wide_equality post='+migrated_fp)
        finally: drop_db(adm,name)

def _table_exists(conn,name):
    with conn.cursor() as cur:
        cur.execute('SELECT EXISTS (SELECT 1 FROM pg_tables WHERE schemaname=%s AND tablename=%s)',('v24',name))
        value=cur.fetchone()[0]
    conn.rollback(); return value

def test_env_hook_exact_metadata():
    from v24.ui import env as env_module
    class FakeConn:
        def close(self): pass
        def cursor(self):
            class Cur:
                def __enter__(self): return self
                def __exit__(self,*args): return False
                def execute(self,*args): pass
                def fetchone(self): return (1,)
            return Cur()
    with tempfile.TemporaryDirectory() as td:
        data=Path(td); env=SimpleNamespace(data_dir=data,db_name='agent_v24_ui',maintenance_dsn='x')
        loaded=data/'loaded.json'
        old={'format_version':2,'db_name':env.db_name,'database_oid':1,
             'file_digests':{'old':'x'},'sql_manifest_digest':env_module.M1_SQL_MANIFEST_DIGEST,
             'db_fingerprint':'oldfp','ui_state_version':1,'w9_required':'v24.text.plain/v1'}
        env_module._write_json(loaded,old)
        current={'file_digests':{'new':'y'},'sql_manifest_digest':'newmanifest','db_fingerprint':'newfp'}
        migration={'status':'migrated','pre_fingerprint':'pre','post_fingerprint':'post'}
        with patch.object(env_module,'connect',return_value=FakeConn()),\
             patch.object(env_module,'migrate_schema_m2',return_value=migration),\
             patch.object(env_module,'_current',return_value=current),\
             patch.object(env_module,'_server_info',return_value={'host':'/tmp','port':'1'}):
            result=env_module.migrate_env(env)
        check(result['status']=='migrated',result)
        updated=json.loads(loaded.read_text())
        check(updated['file_digests']==current['file_digests'] and updated['sql_manifest_digest']=='newmanifest',updated)
        check(updated['migration_provenance']['pre_wide_fingerprint']=='pre' and updated['migration_provenance']['post_wide_fingerprint']=='post',updated)
        wrong=dict(old,sql_manifest_digest='0'*64); env_module._write_json(loaded,wrong)
        before=loaded.read_bytes()
        try:
            with patch.object(env_module,'connect',return_value=FakeConn()): env_module.migrate_env(env)
        except RuntimeError as exc:
            check(str(exc)=='schema_drift',exc)
        else: raise AssertionError('wrong manifest migrated')
        check(loaded.read_bytes()==before,'failed migration rewrote metadata')
    print('[passed] env_hook_exact_m1_to_m2_metadata')

def main():
    test_mechanical_consistency(); test_exact_baseline_and_wide_equality(); test_env_hook_exact_metadata()
    print('[passed] v24 kernel M2 migration')
if __name__=='__main__': main()
