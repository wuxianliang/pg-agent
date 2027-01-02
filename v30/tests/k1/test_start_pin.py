#!/usr/bin/env python3
"""K1.2: native Unix CLI → single-request host → private PostgreSQL, twice offline."""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import re
import select
import signal
import subprocess
import sys
import tempfile
import time
import tomllib
from contextlib import contextmanager
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_schema_writer as k11

ROOT = k11.ROOT
CLI = ROOT / 'v30/host/cli'
KERNEL = ROOT / 'v30/kernel/start'
SQL = ROOT / 'v30/pg/migrations/0002_k1_start.sql'
LOCK = ROOT / 'v30/contracts/runner/engine.lock.json'
MANIFEST = ROOT / 'v30/contracts/manifest.toml'
PREFIX = ('policy', 'model', 'tool-a', 'tool-b', 'wit', 'golden')
NOT_RUN = ['claim_freeze', 'evaluation', 'model_calls', 'agentd_loop', 'k2_reconciliation',
           'different_os_uid_runtime', 'same_uid_adversary_isolation', 'power_loss', 'real_provider']


def h(b):
    return hashlib.sha256(b).digest()


def sid(n):
    return str(UUID(int=n))


def file_exclusive(path, data, mode=0o400):
    with path.open('xb') as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
        os.fchmod(out.fileno(), mode)
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def inputs(args):
    bundle, pins = k11.inputs(args.pgembed_source, args.native_install)
    lock = json.loads(LOCK.read_bytes())
    manifest = tomllib.loads(MANIFEST.read_text(encoding='utf-8'))
    delivery = args.policy_delivery
    k11.require(delivery.is_absolute() and delivery.resolve(strict=True) == delivery and
                not delivery.is_relative_to(ROOT) and not delivery.is_relative_to(k11.TMP), 'UNSTABLE_POLICY_DELIVERY')
    read = lambda p: p.read_bytes()
    policy = [read(delivery / f'{name}.wasm') for name in ('direct', 'review')]
    k11.require(h(read(delivery / 'build.json')).hex() == lock['artifact_report_sha256'] and
                [h(p).hex() for p in policy] == [lock['artifact_sha256'][n] for n in ('direct', 'review')], 'POLICY_DELIVERY_DRIFT')
    leaf_bytes = [policy[0], *(read(KERNEL/'profiles'/f'{slot}.v1') for slot in PREFIX[1:4]),
                  read(ROOT/manifest['wit']['path']), read(MANIFEST)]
    k11.require(h(leaf_bytes[4]).hex() == manifest['wit']['sha256'] == lock['wit_sha256'], 'WIT_DRIFT')
    vectors = manifest['vectors']
    k11.require(len(vectors) == 16 and all(h(read(ROOT/x['path'])).hex() == x['sha256'] for x in vectors), 'GOLDEN_DRIFT')
    expected = manifest['expected']
    k11.require(h(read(ROOT/expected['path'])).hex() == expected['sha256'], 'GOLDEN_EXPECTED_DRIFT')
    clang = args.clang.resolve(strict=True)
    k11.require(args.clang.is_absolute() and h(read(clang)).hex() == lock['clang_sha256'], 'CLANG_DRIFT')
    env = k11.pg_boot.dev_env(k11.TMP)
    sdk_ver = subprocess.check_output(['/usr/bin/xcrun', '--show-sdk-version'], env=env, timeout=10, text=True).strip()
    sdk = subprocess.check_output(['/usr/bin/xcrun', '--show-sdk-path'], env=env, timeout=10, text=True).strip()
    k11.require(sdk_ver == lock['sdk_version'], 'SDK_DRIFT')
    pins['k12_migration'] = h(read(SQL)).hex()
    pins['k12_gate'] = h(read(Path(__file__))).hex()
    pins['k12_sources'] = {p.relative_to(ROOT).as_posix(): h(read(p)).hex()
                           for directory in (KERNEL, CLI) for p in sorted(directory.rglob('*')) if p.is_file()}
    pins['policy_delivery'] = lock['artifact_report_sha256']
    return bundle, clang, sdk, leaf_bytes, pins


def compile_tools(root, bundle, clang, sdk):
    build = root/'build'
    build.mkdir(mode=0o700)
    flags = [clang, '-std=c17', '-D_DARWIN_C_SOURCE', '-Wall', '-Wextra', '-Werror', '-Wno-deprecated-declarations',
             '-isysroot', sdk, '-mmacosx-version-min=26.0', '-I', KERNEL, '-I', CLI]
    common = [KERNEL/'start_contract.c', CLI/'local_io.c']
    host = [CLI/'artifact_store.c', CLI/'start_host_once.c', bundle/'lib/libpq.5.dylib']
    env = k11.pg_boot.dev_env(root)
    for name, extra in {'cli': [CLI/'main.c'], 'host': ['-I', bundle/'include', *host],
                        'pair': ['-DK12_TEST_GATE', '-I', bundle/'include', *host],
                        'drop': ['-DK12_TEST_DROP_REPLY', '-I', bundle/'include', *host]}.items():
        out = subprocess.run([*flags,*common,*extra,'-o',build/name], timeout=50, env=env, cwd=root, capture_output=True)
        file_exclusive(build/f'{name}.log', out.stderr+out.stdout)
        k11.require(out.returncode == 0, 'C_BUILD_FAILED:' + name)
    for name in ('cli','host'):
        libs = subprocess.check_output(['/usr/bin/otool','-L',build/name], timeout=10, env=env, text=True)
        k11.require(('libpq.5.dylib' in libs) == (name == 'host'), 'LIBPQ_TRUST_BOUNDARY')
        if name=='host':
            linked = [Path(line.strip().split(' (compatibility version ',1)[0]) for line in libs.splitlines()[1:]
                      if 'libpq.5.dylib' in line]
            k11.require(len(linked)==1 and linked[0].is_absolute() and
                        linked[0].resolve(strict=True)==bundle/'lib/libpq.5.dylib', 'LIBPQ_INSTALL_ID')
    return build


class Gate:
    def __init__(self, db, admin, root, tools, leaves):
        self.db, self.admin, self.root, self.tools = db, admin, root, tools
        self.leaves = tuple(map(h, leaves))
        self.leaf_bytes = leaves
        self.material = b''.join(self.leaves)
        self.profile = h(b'K12P\x01' + b''.join(bytes([i])+d for i,d in enumerate(self.leaves,1)))[:16]
        self.checks = {}
        self.seq = 0
        self.env = k11.pg_boot.dev_env(root)
        self.workspace = {}

    def checked(self, label):
        k11.require(label not in self.checks, 'DUPLICATE_CASE:'+label)
        self.checks[label] = True

    def provision(self, n, login):
        root = self.root/f'w{n}'
        root.mkdir(mode=0o700)
        store = root/'store'
        profiles = store/'profiles'/self.profile.hex()
        profiles.mkdir(mode=0o700,parents=True)
        (store/'publications').mkdir(mode=0o700)
        for name in (store, store/'profiles'):
            name.chmod(0o700)
        for d,b in zip(self.leaves,self.leaf_bytes,strict=True):
            file_exclusive(profiles/d.hex(), b)
        a=self.admin
        self.db.sql(a, f"INSERT INTO pgagent_v30.sessions(session_id,principal_id,workspace_id) VALUES ('{sid(n)}','{sid(100+n)}','{sid(200+n)}'); "
                       f"INSERT INTO pgagent_v30.session_binding SELECT '{sid(n)}','{sid(100+n)}',oid,rolname,true FROM pg_roles WHERE rolname='{login}'")
        got=self.db.scalar(a, f"SELECT encode(pgagent_v30.register_start_profile_v1('{sid(n)}','{login}','\\x{self.material.hex()}',2,300),'hex')")
        k11.require(got==self.profile.hex(), 'INDEPENDENT_PROFILE_DIGEST')
        path=root/'admission'
        file_exclusive(path, UUID(int=n).bytes+self.profile+b'\x02'+self.material)
        self.workspace[n]=(store,path,profiles)

    def input(self, name, payload):
        p=self.root/name; file_exclusive(p,payload); return p

    @contextmanager
    def host(self, n, login, *, kind='host', admission=None):
        self.seq+=1
        loc=self.root/f'c{self.seq}'
        loc.mkdir(mode=0o700)
        sock=loc/'ipc'
        store, profile, _=self.workspace[n]
        args=[self.tools/kind,sock,store,admission or profile,self.db.sock,k11.PORT,'postgres',login,self.root/(login+'.pw')]
        with (loc/'host.log').open('xb') as log:
            # The supervised host must ignore inherited TCP/service substitutions.
            env=self.env | {'PGHOSTADDR':'127.0.0.1','PGSERVICE':'not-an-authorized-service'}
            proc=subprocess.Popen(args, env=env, cwd=loc, stdout=subprocess.PIPE, stderr=log, stdin=subprocess.DEVNULL)
            try:
                ready,_,_=select.select([proc.stdout],[],[],8)
                k11.require(ready and proc.stdout.readline()==b'READY\n', 'HOST_NOT_READY:' + loc.name)
                yield sock, proc, loc/'host.log'
                k11.require(proc.wait(timeout=12)==0, 'HOST_NOT_CLEAN:' + loc.name)
                k11.require(not sock.exists(), 'HOST_SOCKET_RESIDUE')
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=10)
                proc.stdout.close()

    def call(self, sock, n, key, *, payload=None, mask='2', expected=0, profile=None):
        args=[self.tools/'cli',sock,'start' if payload is not None else 'status',sid(n),key]
        if payload is not None:
            args.extend((str(UUID(bytes=profile or self.profile)),mask,payload))
        q=subprocess.run(args, env=self.env, cwd=self.root, capture_output=True, timeout=14)
        k11.require(q.returncode==expected, f'CLI_CODE:{key}:{expected}:{q.returncode}')
        value=json.loads(q.stdout)
        if expected==0:
            k11.require(set(value)=={'status','run_id','point_no','pin_graph_sha256'} and value['status']=='COMMITTED'
                       and value['point_no']==1, 'STATUS_PROJECTION')
        else:
            names=['COMMITTED','INVALID_REQUEST','UNAVAILABLE','CONFLICT','POLICY_DENIED','ARTIFACT_BLOCKED','ACTIVE_RUN','IN_DOUBT','ABORTED']
            k11.require(value=={'status':names[expected]}, 'ERROR_PROJECTION:' + key)
        return value

    def once(self, n, key, login='k12_host', *, kind='host', admission=None, **kwargs):
        with self.host(n, login, kind=kind, admission=admission) as (sock,_,_):
            return self.call(sock,n,key,**kwargs)

    def snapshot(self, n):
        q=f"SELECT run_id FROM pgagent_v30.runs WHERE session_id='{sid(n)}'"
        tables={x:None for x in ('runs','run_pin','input_snapshot','decision','run_fact','session_record','command_request','effect','offer','evaluation','stream_head','entry')}
        tables.update({x:f"session_id='{sid(n)}'" for x in ('runs','session_record','command_request')})
        return {t:self.db.scalar(self.admin, f'SELECT count(*)::text FROM pgagent_v30.{t} WHERE '+(where or f'run_id IN ({q})'))
                for t,where in tables.items()} | {'record_hi':self.db.scalar(self.admin, f"SELECT record_hi::text FROM pgagent_v30.sessions WHERE session_id='{sid(n)}'")}

    def pub_dirs(self,n):
        return {p.name for p in (self.workspace[n][0]/'publications').iterdir()}

    def reference(self, n, key, payload, result, mask=2):
        a=self.admin; run=result['run_id']; d=h(payload)
        wire=b'\x84\x01\x50'+self.profile+b'\x58\x20'+d+bytes([mask])
        bundle=b'K12G\x01'+self.profile+bytes([mask])+b''.join(bytes([i])+x for i,x in enumerate((*self.leaves,d),1))
        graph=h(bundle)
        k11.require(len(wire)==54 and len(bundle)==253 and result['pin_graph_sha256']==graph.hex(), 'INDEPENDENT_BUNDLE')
        after=self.snapshot(n)
        k11.require(after=={name:'0' if name in ('effect','offer','evaluation','stream_head','entry') else '1'
                            for name in after}|{'run_pin':'8'}, 'START_CARD_COUNTS')
        got=self.db.sql(a, f"SELECT consumer,requirement,encode(artifact_digest,'hex'),encode(pin_frame,'hex') "
                        f"FROM pgagent_v30.run_pin WHERE run_id='{run}' ORDER BY requirement")
        idx={name:(i+1,digest) for i,(name,digest) in enumerate(zip((*PREFIX,'input','bundle'),(*self.leaves,d,graph),strict=True))}
        raw=bytes.fromhex(self.db.scalar(a, f"SELECT encode(result_frame,'hex') FROM pgagent_v30.command_request WHERE session_id='{sid(n)}' AND request_key='{key}'"))
        publication=raw[76:92]
        k11.require(raw==b'K12R\x01'+UUID(run).bytes+b'\x01'+wire+publication+graph and any(publication), 'INDEPENDENT_RECEIPT')
        for who, name, sha, frame in got:
            i,expected=idx[name]
            k11.require(who=='agent' and sha==expected.hex() and bytes.fromhex(frame)==b'K12B\x01'+bytes([i])+self.profile+bytes([mask])+
                        expected+(b'\0'*16 if i<=6 else publication), 'PIN_FRAME:' + name)
        expected_input=b'K12I\x01'+d
        self.db.yes(a, f"SELECT input_frame=decode('{expected_input.hex()}','hex') AND input_digest=decode('{h(expected_input).hex()}','hex') "
                    f"FROM pgagent_v30.input_snapshot WHERE run_id='{run}' AND requirement='input'", 'INITIAL_INPUT_FRAME')
        self.db.yes(a, f"SELECT point_no=1 AND revision=1 AND status='open' AND trigger_fact_seq=1 AND snapshot_frame IS NULL "
                    f"AND binding IS NULL AND current_try IS NULL FROM pgagent_v30.decision WHERE run_id='{run}'", 'FIRST_POINT_SHAPE')
        self.db.yes(a, f"SELECT kind='started' AND private_frame=decode('{wire.hex()}','hex') "
                    f"FROM pgagent_v30.run_fact WHERE run_id='{run}' AND fact_seq=1", 'FIRST_FACT_SHAPE')
        checkout=self.workspace[n][0]/'publications'/publication.hex()
        k11.require((checkout/'input'/d.hex()).read_bytes()==payload and (checkout/'bundle'/graph.hex()).read_bytes()==bundle,
                    'INDEPENDENT_READABLE_REFERENCE')
        return graph.hex(), checkout/'input'/d.hex()


def one_round(args, root):
    bundle,clang,sdk,leaves,pins=inputs(args)
    offline=k11.witness(root,root.with_name(root.name+'-denied'))
    k11.require(offline=={'inet_denials':8,'private_unix':True,'outside_unix_denied':True},'OFFLINE_GUARD')
    tools=compile_tools(root,bundle,clang,sdk)
    pg=root/'pg'; pg.mkdir(mode=0o700)
    with k11.cluster(pg,bundle,args.native_install) as (db,a,secret):
        db.sql(a,'BEGIN')
        db.sql(a,SQL.read_text(encoding='utf-8'), label='migration.requires_0001', expected='55000', field=('M','K12_REQUIRES_0001'))
        db.sql(a,'ROLLBACK')
        db.yes(a,"SELECT to_regnamespace('pgagent_v30') IS NULL",'K12_PREFLIGHT_RESIDUE')
        db.sql(a,'CREATE EXTENSION pgagent_blood')
        for name in (k11.MIGRATION,SQL): db.sql(a,'BEGIN;\n'+name.read_text(encoding='utf-8')+'\nCOMMIT',label=name.name)
        scoped_routines=db.sql(a,"SELECT proname::text FROM pg_proc WHERE pronamespace='pgagent_v30'::regnamespace "
                                 "AND prosecdef AND proowner='pgagent_v30_owner'::regrole ORDER BY 1")
        k11.require(scoped_routines==[['register_start_profile_v1'],['start_v1'],['status_v1']] and
                    db.scalar(a,"SELECT count(*)::text FROM pg_proc WHERE pronamespace='pgagent_v30'::regnamespace")=='3',
                    'K12_COMBINED_ROUTINE_MATRIX')
        db.yes(a, "SELECT NOT EXISTS (SELECT FROM pg_proc p CROSS JOIN LATERAL "
                  "aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) x WHERE "
                  "p.pronamespace='pgagent_v30'::regnamespace AND x.grantee=0)", 'K12_COMBINED_PUBLIC_EXECUTE')
        for name,group in (('k12_host',k11.GROUPS['command']),('k12_other',k11.GROUPS['command']),('k12_read',k11.GROUPS['readonly'])):
            pw=db.create_login(a,name,group)
            file_exclusive(root/(name+'.pw'),pw.encode())
        g=Gate(db,a,root,tools,leaves)
        for n in (1,2,3,4,5,6,7): g.provision(n,'k12_other' if n==7 else 'k12_host')
        def register_case(login, ceiling, label, code):
            db.sql(a, f"SELECT pgagent_v30.register_start_profile_v1('{sid(1)}','{login}',"
                      f"decode('{g.material.hex()}','hex'),{ceiling},300)",label=label,expected=code)
        register_case('k12_other',2,'profile.unbound_login','P0002')
        register_case('k12_host',4,'profile.bad_ceiling','22023')
        register_case('k12_host',2,'profile.duplicate_registration','23505')
        db.sql(a,f"UPDATE pgagent_v30.session_binding SET active=false WHERE session_id='{sid(1)}'")
        register_case('k12_host',2,'profile.inactive_binding','P0002')
        db.sql(a,f"UPDATE pgagent_v30.session_binding SET active=true WHERE session_id='{sid(1)}'")
        g.checked('frozen_profile_registration_and_combined_acl')
        cli_db=db.connect('postgres','k12_host',(root/'k12_host.pw').read_text())
        wrong=db.connect('postgres','k12_other',(root/'k12_other.pw').read_text())
        ro=db.connect('postgres','k12_read',(root/'k12_read.pw').read_text())
        payload=g.input('input',b'alpha\x00beta'); diff=g.input('different',b'other')
        start=g.once(1,'same',payload=payload)
        graph, obj=g.reference(1,'same',payload.read_bytes(),start)
        baseline=g.snapshot(1); pubs=g.pub_dirs(1)
        k11.require(g.once(1,'same',payload=payload)==g.once(1,'same')==start and g.snapshot(1)==baseline and g.pub_dirs(1)==pubs,
                    'REPLAY_CHANGED_STATE')
        g.checked('start_reference_status_and_exact_replay')
        g.once(1,'same',payload=diff,expected=3)
        g.once(1,'same',payload=payload,mask='0',expected=3)
        g.once(1,'same',payload=payload,mask='1',expected=4)  # numerically smaller, not a bit subset
        g.once(1,'same',payload=payload,profile=bytes.fromhex('f0'*16),expected=4)
        g.once(1,'active',payload=payload,expected=6)
        k11.require(g.snapshot(1)==baseline and pubs < g.pub_dirs(1) and len(g.pub_dirs(1)-pubs)==1,
                    'ACTIVE_CANDIDATE_NOT_ISOLATED')
        pubs=g.pub_dirs(1)  # Active-run refusal can leave one new private, unreferenced batch.
        g.checked('conflict_permission_active_run')
        denied=g.once(1,'same',login='k12_other',expected=2)
        k11.require(denied==g.once(1,'absent',expected=2),'EXISTENCE_LEAK')
        db.sql(a,f"UPDATE pgagent_v30.session_binding SET active=false WHERE session_id='{sid(1)}'")
        g.once(1,'same',expected=2); g.once(1,'same',payload=payload,expected=2)
        db.sql(a,f"UPDATE pgagent_v30.session_binding SET active=true WHERE session_id='{sid(1)}'")
        k11.require(g.once(1,'same')==start and g.snapshot(1)==baseline,'RESTORED_AUTHORITY_READ')
        g.checked('binding_revocation_and_foreign_login')
        raw=b'\x84\x01\x50'+g.profile+b'\x58\x20'+h(payload.read_bytes())+b'\x02'
        def direct_frame(c,frame,key='raw'):
            return db.sql(c,f"SELECT status,code FROM pgagent_v30.start_v1('{sid(2)}','{key}',decode('{frame.hex()}','hex'))")
        k11.require(direct_frame(cli_db,raw)==[['rejected','INVALID_REQUEST']], 'BARE_REQUEST_ACCEPTED')
        leaves_wire=b''.join(g.leaves); inp=h(payload.read_bytes())
        bundle_bytes=b'K12G\x01'+g.profile+b'\x02'+b''.join(bytes([i])+d for i,d in enumerate((*g.leaves,inp),1))
        good=b'K12A\x01'+raw+b'\x01'*16+leaves_wire+inp+h(bundle_bytes)
        for bad, code in ((good[:5]+b'\x84\x01\x50'+g.profile+b'\x58\x20'+inp+b'\x18\x02'+good[59:], 'INVALID_REQUEST'),
                          (b'bad!'+good[4:], 'INVALID_REQUEST'),(good[:58]+b'\x01'+good[59:], 'POLICY_DENIED'),
                          (good[:59]+b'\0'*16+good[75:], 'ARTIFACT_BLOCKED'),
                          (good[:75]+leaves_wire[32:64]+leaves_wire[:32]+leaves_wire[64:]+good[267:], 'ARTIFACT_BLOCKED'),
                          (good[:-1]+bytes([good[-1]^1]), 'ARTIFACT_BLOCKED')):
            k11.require(direct_frame(cli_db,bad)==[['rejected',code]],'DB_FRAME_REFUSAL:'+code)
        k11.require(db.sql(wrong,f"SELECT status,code FROM pgagent_v30.status_v1('{sid(1)}','same')")==[['rejected','UNAVAILABLE']], 'FOREIGN_STATUS')
        db.sql(ro,f"SELECT * FROM pgagent_v30.start_v1('{sid(2)}','raw',NULL)",label='readonly.start',expected='42501')
        db.sql(ro,f"SELECT * FROM pgagent_v30.status_v1('{sid(1)}','same')",label='readonly.host_status',expected='42501')
        db.sql(cli_db,'SELECT * FROM pgagent_v30.start_profile',label='command.profile_direct_select',expected='42501')
        db.sql(cli_db,'UPDATE pgagent_v30.run_pin SET pin_frame=pin_frame WHERE false',label='command.pin_update',expected='42501')
        db.sql(cli_db,'TRUNCATE pgagent_v30.command_request',label='command.receipt_truncate',expected='42501')
        db.sql(cli_db,f"SELECT pgagent_v30.register_start_profile_v1('{sid(2)}','k12_host','\\x',0,300)",
               label='command.profile_registration',expected='42501')
        k11.require(set(g.snapshot(2).values())=={'0'},'FRAME_NEGATIVE_WROTE')
        g.checked('raw_frame_permissions_and_closure')
        saved=obj.with_name(obj.name+'.quarantine')
        k11.require(obj.resolve(strict=True)==obj and obj.is_relative_to(root) and not saved.exists(),'FIXTURE_MOVE_SCOPE')
        obj.rename(saved)
        g.once(1,'same',expected=5); g.once(1,'same',payload=payload,expected=5)
        k11.require(not obj.exists() and g.pub_dirs(1)==pubs and g.snapshot(1)==baseline,'REPLAY_REPAIRED_HISTORY')
        file_exclusive(obj,b'wrong but immutable')
        g.once(1,'same',expected=5)
        profile_dir=g.workspace[2][2]; static=profile_dir/g.leaves[0].hex()
        k11.require(static.resolve(strict=True)==static and static.is_relative_to(root),'FIXTURE_STATIC_SCOPE')
        static.chmod(0o600); static.write_bytes(b'wrong policy with same logical profile'); static.chmod(0o400)
        g.once(2,'artifact-mismatch',payload=payload,expected=5)
        k11.require(set(g.snapshot(2).values())=={'0'} and not g.pub_dirs(2),'WRONG_POLICY_WROTE')
        static.chmod(0o600); static.write_bytes(leaves[0]); static.chmod(0o400)
        slot_copy=static.with_name('fixture-policy-saved')
        k11.require(static.resolve(strict=True)==static and not slot_copy.exists() and static.is_relative_to(root),
                    'FIXTURE_LINK_SCOPE')
        static.rename(slot_copy)
        static.symlink_to(slot_copy.name)
        g.once(2,'linked-policy',payload=payload,expected=5)
        k11.require(set(g.snapshot(2).values())=={'0'} and not g.pub_dirs(2), 'LINKED_POLICY_WROTE')
        k11.require(static.is_symlink() and static.resolve(strict=True)==slot_copy, 'FIXTURE_LINK_DRIFT')
        static.unlink(); slot_copy.rename(static)
        g.checked('missing_and_corrupt_real_objects_no_repair')

        # A true constraint trigger sees the completed transaction before denying COMMIT.
        db.sql(a, f"""CREATE FUNCTION pgagent_v30.k12_test_late() RETURNS trigger LANGUAGE plpgsql
              SET search_path=pg_catalog,pg_temp AS $f$
              DECLARE r uuid;
              BEGIN
                r := encode(substring(NEW.result_frame FROM 6 FOR 16),'hex')::uuid;
                IF (SELECT count(*) FROM pgagent_v30.run_pin WHERE run_id=r)<>8 OR
                   NOT EXISTS (SELECT 1 FROM pgagent_v30.input_snapshot WHERE run_id=r) OR
                   NOT EXISTS (SELECT 1 FROM pgagent_v30.run_fact WHERE run_id=r AND fact_seq=1) OR
                   NOT EXISTS (SELECT 1 FROM pgagent_v30.decision WHERE run_id=r AND point_no=1) OR
                   NOT EXISTS (SELECT 1 FROM pgagent_v30.session_record WHERE run_id=r) OR
                   NOT EXISTS (SELECT 1 FROM pgagent_v30.sessions WHERE session_id=NEW.session_id AND record_hi=1) THEN
                  RAISE EXCEPTION USING ERRCODE='P1202', MESSAGE='late trigger did not observe full transaction';
                END IF;
                RAISE EXCEPTION USING ERRCODE='P1201', MESSAGE='test late commit failure';
              END $f$;
              CREATE CONSTRAINT TRIGGER k12_late AFTER INSERT ON pgagent_v30.command_request
              DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.request_key='late')
              EXECUTE FUNCTION pgagent_v30.k12_test_late()""",label='late-fail-fixture')
        with g.host(2,'k12_host',kind='pair') as (sock,proc,log):
            empty=g.snapshot(2)
            g.call(sock,2,'late',payload=payload,expected=8)
            orphan=g.pub_dirs(2)
            k11.require(len(orphan)==1 and g.snapshot(2)==empty,'LATE_FAILURE_PARTIAL_ROWS')
            g.once(2,'late',expected=2)
            db.sql(a,'DROP TRIGGER k12_late ON pgagent_v30.command_request; DROP FUNCTION pgagent_v30.k12_test_late()')
            result=g.call(sock,2,'late',payload=payload)
        lines=log.read_text(encoding='utf-8')
        pids=re.findall(r'^request_backend=(\d+)$',lines,re.M)
        k11.require(len(pids)==2 and pids[0]==pids[1] and 'late_commit_sqlstate=P1201 backend='+pids[0] in lines,
                    'LATE_FAILURE_OR_BACKEND_REUSE_UNPROVED')
        _, recovered=g.reference(2,'late',payload.read_bytes(),result)
        k11.require(recovered.parent.parent.name not in orphan and len(g.pub_dirs(2))==2,'ORPHAN_WAS_PROMOTED')
        g.checked('late_commit_failure_same_backend_and_isolated_orphan')

        # Test-only trigger removes a non-anchor slot from the real writer, not from
        # the request. The complete graph, not just the deferred anchor, is required.
        db.sql(a,"""CREATE FUNCTION pgagent_v30.k12_test_drop_pin() RETURNS trigger LANGUAGE plpgsql
            SET search_path=pg_catalog,pg_temp AS $f$ BEGIN RETURN NULL; END $f$;
            CREATE TRIGGER k12_drop_pin BEFORE INSERT ON pgagent_v30.run_pin FOR EACH ROW
            WHEN (NEW.requirement='tool-b') EXECUTE FUNCTION pgagent_v30.k12_test_drop_pin()""", label='drop-pin-fixture')
        empty_seven=g.snapshot(7)
        with g.host(7,'k12_other',kind='pair') as (sock,_,drop_log):
            g.call(sock,7,'drop-pin',payload=payload,expected=8)
            g.call(sock,7,'drop-pin',expected=2)
        k11.require('start_sqlstate=55000' in drop_log.read_text(encoding='utf-8') and g.snapshot(7)==empty_seven
                    and len(g.pub_dirs(7))==1,'NON_ANCHOR_PIN_FAILURE_PARTIAL')
        db.sql(a,'DROP TRIGGER k12_drop_pin ON pgagent_v30.run_pin; DROP FUNCTION pgagent_v30.k12_test_drop_pin()')
        g.checked('non_anchor_pin_omission_abort')

        g.once(3,'lost',payload=payload,kind='drop',expected=7)
        got=g.once(3,'lost'); g.reference(3,'lost',payload.read_bytes(),got)
        k11.require(g.once(3,'lost',payload=payload)==got and len(g.pub_dirs(3))==1,'ACK_REPLAY_DUPLICATED')
        g.checked('lost_commit_response_readback')
        empty_file=g.input('empty',b''); g.reference(4,'empty',b'',g.once(4,'empty',payload=empty_file))
        largest=g.input('largest',b'x'*(1024**2)); g.reference(5,'max',largest.read_bytes(),g.once(5,'max',payload=largest))
        oversized=g.input('oversized',b'x'*(1024**2+1))
        # The real CLI must reject before connecting. No listener should be consumed.
        g.call(root/'unused.sock',6,'too-big',payload=oversized,expected=1)
        g.call(root/'unused.sock',6,'bad key',payload=payload,expected=1)
        k11.require(set(g.snapshot(6).values())=={'0'},'OVERSIZE_WROTE')
        g.checked('bounded_binary_empty_max_oversize')

        # Force two legitimate independent writers to reach the real session lock.
        raw_session=sid(6)
        db.sql(a,f"BEGIN; SELECT session_id FROM pgagent_v30.sessions WHERE session_id='{raw_session}' FOR UPDATE")
        with g.host(6,'k12_host') as (s1,_,_), g.host(6,'k12_host') as (s2,_,_), concurrent.futures.ThreadPoolExecutor(2) as pool:
            futures=[pool.submit(g.call,s,6,'race',payload=payload) for s in (s1,s2)]
            started=False
            try:
                until=time.monotonic()+2
                while time.monotonic()<until:
                    if db.scalar(cli_db,"SELECT count(*)::text FROM pg_stat_activity WHERE usename='k12_host' AND wait_event_type='Lock'")=='2':
                        started=True; break
                    time.sleep(0.025)
            finally:
                db.sql(a,'COMMIT')
            outputs=[f.result(timeout=10) for f in futures]
        k11.require(started and outputs[0]==outputs[1], 'SIMULTANEOUS_START_NOT_PROVED')
        g.reference(6,'race',payload.read_bytes(),outputs[0]); k11.require(len(g.pub_dirs(6))==2,'RACE_CANDIDATE_BATCHES')
        g.checked('independent_connections_replay_one_committed_batch')
        k11.require(set(g.snapshot(7).values())=={'0'},'OTHER_WORKSPACE_WROTE')
        states=db.states
    k11.require(inputs(args)[-1]==pins,'FINAL_INPUT_OR_SOURCE_DRIFT')
    return {'pins':pins,'cases':g.checks,'sqlstates':states,'pin_roles':list(PREFIX)+['input','bundle'],
            'status_keys':['pin_graph_sha256','point_no','run_id','status'],'pin_graph_sha256':graph,
            'postgres_libpq_version_num':180004,'offline':offline,'owned_postmaster_stopped':True}


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('pgembed-source','native-install','policy-delivery','clang'):
        parser.add_argument('--'+name,required=True,type=Path)
    parser.add_argument('--child',type=Path,help=argparse.SUPPRESS)
    args=parser.parse_args()
    try:
        if args.child:
            signal.signal(signal.SIGTERM,k11.close_on_timeout)
            print(k11.encoded(one_round(args,args.child)),end=''); return 0
        *_,pins=inputs(args)
        k11.require(k11.SANDBOX.is_file() and os.statvfs(k11.TMP).f_bavail*os.statvfs(k11.TMP).f_frsize>=12*1024**3,'OFFLINE_OR_DISK_PRECHECK')
        root=Path(tempfile.mkdtemp(prefix='pg30-k12-',dir=k11.TMP)); print(f'Private retained evidence: {root}',file=sys.stderr,flush=True)
        records=[]
        for n in (1,2):
            sub=root/f'r{n}'; sub.mkdir(mode=0o700); sub.with_name(sub.name+'-denied').mkdir(mode=0o700)
            profile=sub/'offline.sb'; profile.write_text(k11.offline_profile(sub),encoding='utf-8')
            cmd=[k11.SANDBOX,'-f',profile,Path(sys.executable).resolve(),'-B',Path(__file__).resolve(),
                 '--pgembed-source',args.pgembed_source,'--native-install',args.native_install,
                 '--policy-delivery',args.policy_delivery,'--clang',args.clang,'--child',sub]
            code,raw=k11.run_child(cmd,sub)
            k11.require(code==0,'ROUND_FAILED:'+str(n)); records.append(json.loads(raw)); k11.require(records[-1]['pins']==pins,'ROUND_PIN_DRIFT')
        k11.require(records[0]==records[1],'ROUND_SEMANTIC_DRIFT')
        print(k11.encoded({'status':'pass','schema':'v30-k1-2-start-pin-v1','rounds':2,'observations':records[0],'not_run':NOT_RUN}),end=''); return 0
    except (k11.pg_boot.GateError,ValueError,OSError,KeyError,subprocess.SubprocessError) as e:
        print(k11.encoded({'status':'fail','schema':'v30-k1-2-start-pin-v1','reason':str(e) if isinstance(e,ValueError) else type(e).__name__,
                           'not_run':NOT_RUN}),end=''); return 2


if __name__ == '__main__':
    raise SystemExit(main())
