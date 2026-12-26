"""P0 witnesses: complete PG records, exact process approvals and OS guards.

This is a reference harness, not a product owner. Negative detector windows are
separate from reference ZERO windows. No constant provider/backend counters are
used: all process entries are closed, all Internet entries denied, and raw native
processes have inherited OS network/fork denial plus an independent kernel sensor.
"""
from __future__ import annotations
from contextlib import closing
from pathlib import Path
import inspect
import json
import os
import re
import shutil
import sys

ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from v25.harness.common import ContractError,canonical,sha256

SETS=("SET SESSION CHARACTERISTICS AS TRANSACTION ISOLATION LEVEL READ COMMITTED",
 "SET default_transaction_isolation = 'read committed'","SET statement_timeout = '30s'",
 "SET lock_timeout = '5s'","SET idle_in_transaction_session_timeout = '5s'")
READER='SELECT v24.host_run_pins($1,$2,$3)'
ORACLE="SELECT $1::jsonb, jsonb_build_object('items',jsonb_build_array(jsonb_build_object('descriptor',$1::jsonb)))"


def log_records(raw):
    records=[]
    for line in raw.decode('utf-8','strict').splitlines():
        match=re.fullmatch(r'P0SQL (\d+) (.*?) (\S+) (.*)',line)
        if match:
            pid,app,login,message=match.groups()
            records.append(dict(pid=int(pid),application=app,login=login,message=message))
        elif records:
            # Preserve ALL continuation bytes, including newlines in parameters,
            # ERROR CONTEXT and SQL. Only complete SQL text is allowlisted.
            records[-1]['message']+='\n'+line
        elif line:raise ContractError('sql_witness_record')
    return records


def sql_events(records,pids):
    events=[];last={};errors=set();duplicates=0
    for record in records:
        pid=record['pid'];message=record['message']
        if pid not in pids:continue
        if message.startswith('ERROR:'):errors.add(pid)
        if '\n' in message and re.match(r'^(?:LOG:\s+(?:statement:|execute [^:]+:)|STATEMENT:)',message):
            raise ContractError('sql_witness_multiline_statement')
        match=re.match(r'^(LOG:\s+(?:statement:|execute [^:]+:)|STATEMENT:)\s*([^\r\n]*)([\s\S]*)$',message)
        if not match:continue
        kind,sql,continuation=match.groups()
        if continuation:raise ContractError('sql_witness_multiline_statement')
        if kind=='STATEMENT:':
            if pid not in errors:raise ContractError('sql_witness_statement_without_error')
            errors.discard(pid)
            if last.get(pid)==sql:
                duplicates+=1;continue
        else:errors.discard(pid)
        events.append({k:record[k] for k in ('pid','application','login')}|dict(sql=sql))
        last[pid]=sql
    return events,duplicates


class SqlWitness:
    def __init__(self,fixture,store=None,label='sql'):
        self.store=store;self.label=label;self.maintenance={}
        import psycopg2
        from psycopg2 import sql
        from psycopg2.extensions import parse_dsn
        self.fixture=fixture;self.log=fixture.directory/'pgdata/log'
        self.logins=[parse_dsn(fixture.db.role_dsn(role))['user'] for role in ('admin','service')]
        with closing(psycopg2.connect(fixture.db.admin_dsn)) as connection:
            connection.autocommit=True
            with connection.cursor() as cursor:
                cursor.execute("ALTER SYSTEM SET log_line_prefix = 'P0SQL %p %a %u '")
                cursor.execute("ALTER SYSTEM SET log_connections = 'on'")
                cursor.execute('SELECT pg_reload_conf()')
                for login in self.logins:
                    cursor.execute(sql.SQL("ALTER ROLE {} SET log_statement = 'all'").format(sql.Identifier(login)))
                import time
                deadline=time.monotonic()+3
                while True:
                    cursor.execute('SHOW log_line_prefix')
                    if cursor.fetchone()[0]=='P0SQL %p %a %u ':break
                    if time.monotonic()>deadline:raise ContractError('sql_witness_reload')
        self.offset=self.log.stat().st_size

    def register_observer(self,connection):
        # PID comes from the actual libpq connection, never a login-wide bypass.
        from psycopg2.extensions import parse_dsn
        self.maintenance[connection.get_backend_pid()]=parse_dsn(connection.dsn)['user']

    def finish(self,tag,*,mode,expected_queries=None,expected_tail='idle'):
        raw=self.log.read_bytes()[self.offset:]
        artifact=self.store.write(self.label+'-server-log.txt',raw,raw=True) if self.store is not None else None
        if artifact is not None:artifact['root_relative_path']=(self.store.path/(self.label+'-server-log.txt')).relative_to(ROOT).as_posix()
        records=log_records(raw);connections=[];maintenance=[]
        for record in records:
            match=re.match(r'^LOG:\s+connection authorized: user=(\S+) database=(\S+)(?: application_name=(\S+))?$',record['message'])
            if not match:continue
            login,_,application=match.groups();pid=record['pid']
            row=dict(pid=pid,application=application or 'startup',login=login)
            if pid in self.maintenance:
                if login!=self.maintenance[pid]:raise ContractError('sql_witness_maintenance_identity')
                maintenance.append(row)
            else:connections.append(row)
        if len(connections)!=2 or {r['login'] for r in connections}!=set(self.logins) or len({r['pid'] for r in connections})!=2:
            raise ContractError('sql_witness_connection_set')
        expected_apps={tag+'-'+suffix:login for suffix,login in zip(('control','service'),self.logins)}
        if {r['application']:r['login'] for r in connections}!=expected_apps:raise ContractError('sql_witness_application_set')
        pids={r['pid'] for r in connections}
        statements,duplicates=sql_events(records,pids)
        if {r['pid'] for r in statements}!=pids:raise ContractError('sql_witness_statement_pids')
        allowed=set(SETS)|{'BEGIN','COMMIT','ROLLBACK',READER}
        if mode=='numeric':allowed.add(ORACLE)
        if mode not in ('numeric','reader'):raise ContractError('sql_witness_mode')
        unapproved=[r for r in statements if r['sql'] not in allowed]
        if not statements or unapproved:raise ContractError('sql_witness_unapproved_statement')
        query=ORACLE if mode=='numeric' else READER
        for suffix in ('control','service'):
            actual=[r['sql'] for r in statements if r['application']==tag+'-'+suffix]
            if actual[:5]!=list(SETS):raise ContractError('sql_witness_session_five')
            if suffix=='service' and len(actual)!=5:raise ContractError('sql_witness_service_query')
            if suffix=='control':
                state='idle'
                for sql in actual[5:]:
                    if sql=='BEGIN' and state=='idle':state='begun'
                    elif sql==query and state=='begun':state='queried'
                    elif sql in ('COMMIT','ROLLBACK') and state=='queried':state='idle'
                    else:raise ContractError('sql_witness_transaction_sequence')
                target={'idle':'idle','held':'begun','cancelled':'queried'}.get(expected_tail)
                if target is None or state!=target:raise ContractError('sql_witness_transaction_tail')
        if any(r['application'] not in expected_apps or r['login']!=expected_apps[r['application']] for r in statements):
            raise ContractError('sql_witness_route')
        count=sum(r['sql']==query for r in statements)
        if expected_queries is not None and count!=expected_queries:raise ContractError('sql_witness_query_count')
        from collections import Counter
        return dict(observer='PostgreSQL complete log records; actual maintenance connection PIDs',mode=mode,
            raw_log_artifact=artifact,product_connections=len(connections),connections=connections,tag=tag,
            maintenance_connections=maintenance,registered_maintenance=[dict(pid=k,login=v) for k,v in sorted(self.maintenance.items())],
            expected_tail=expected_tail,executed_query_count=count,duplicate_error_statements=duplicates,
            statement_counts=dict(Counter(r['sql'] for r in statements)),new_product_sql_rpc=len(unapproved),
            raw_log_sha256=sha256(raw),raw_log_size=len(raw),
            fixture_only_setup='ALTER SYSTEM logging prefix/connections; ALTER ROLE log_statement; pg_reload_conf',
            statement_set_sha256=sha256(canonical(sorted(allowed))))


def validate_python(python):
    if python['window']!='reference':raise ContractError('reference_python_window')
    for name in ('forbidden_network_attempts','denied_process_attempts'):
        if python[name]!=0:raise ContractError('reference_python_zero')
    from v25.harness.m1_reference_os import images_identity,source_native_check
    if not python['source_closure']:raise ContractError('reference_python_source_missing')
    for row in python['source_closure']:
        path=ROOT/row['path'];raw=path.read_bytes()
        if len(raw)!=row['size'] or sha256(raw)!=row['sha256']:raise ContractError('reference_python_source_drift')
        source_native_check(raw)
    for row in python['fixture_processes']:
        if not row['executable_sha256'] or not row['target_sha256']:raise ContractError('reference_python_process_evidence')
        if row['scope']!='offline_build':
            if '(deny process-exec)' not in row['profile'] or '(deny network*)' not in row['profile']:
                raise ContractError('reference_python_exec_policy')
            artifacts={a['image_path']:a for a in row['image_artifacts']}
            for image in row['allowed_images']:
                artifact=artifacts.get(image['path'])
                if artifact is None:
                    if images_identity([image['path']])!=[image]:raise ContractError('reference_python_image_drift')
                else:
                    path=ROOT/artifact['root_relative_path']
                    try:path.resolve(strict=True).relative_to(ROOT/'prompt-exports')
                    except (OSError,ValueError):raise ContractError('reference_python_image_artifact_path') from None
                    raw=path.read_bytes()
                    if len(raw)!=image['size'] or artifact['size']!=image['size'] or sha256(raw)!=image['sha256'] or artifact['sha256']!=image['sha256']:
                        raise ContractError('reference_python_image_artifact_hash')
            if sha256(Path(row['executable']).read_bytes())!=row['executable_sha256']:
                raise ContractError('reference_python_executable_drift')
            target=next((image for image in row['allowed_images'] if image['path']==row['target']),None)
            if target is None or target['sha256']!=row['target_sha256']:raise ContractError('reference_python_target_identity')
            literal_rules=['(allow process-exec (literal '+json.dumps(r['path'])+'))' for r in row['allowed_images']]
            actual_rules=[line for line in row['profile'].splitlines() if 'process-exec' in line]
            if actual_rules!=['(deny process-exec)',*literal_rules]:raise ContractError('reference_python_exec_set')
            if row['scope']=='fixture':
                from v25.harness.m1_reference_os import fixture_policy
                if row['profile']!=fixture_policy()[0]:raise ContractError('reference_fixture_policy')
            else:
                if '(deny process-fork)' not in row['profile']:raise ContractError('reference_child_fork_policy')
                expected={row['target']}
                if Path(row['target']).name.startswith('fake-'):expected.add(str(Path(sys.executable).resolve()))
                if {r['path'] for r in row['allowed_images']}!=expected:raise ContractError('reference_child_image_set')
    if images_identity(r['path'] for r in python['fixture_sources'])!=python['fixture_sources']:
        raise ContractError('reference_fixture_source_drift')


def validate_capabilities(record,*,mode,expected_queries=None):
    sql=record['sql'];artifact=sql['raw_log_artifact'];path=ROOT/artifact['root_relative_path']
    try:path.resolve(strict=True).relative_to(ROOT/'prompt-exports')
    except (OSError,ValueError):raise ContractError('reference_sql_artifact_path') from None
    raw=path.read_bytes()
    if len(raw)!=artifact['size'] or sha256(raw)!=artifact['sha256']:raise ContractError('reference_sql_artifact_hash')
    witness=SqlWitness.__new__(SqlWitness);witness.log=path;witness.offset=0;witness.store=None
    witness.logins=[row['login'] for row in sql['connections']];witness.label='replay'
    witness.maintenance={r['pid']:r['login'] for r in sql['registered_maintenance']}
    actual=witness.finish(sql['tag'],mode=mode,expected_queries=expected_queries,expected_tail=sql['expected_tail'])
    if any(sql.get(k)!=v for k,v in actual.items() if k!='raw_log_artifact'):raise ContractError('reference_sql_replay')
    process=record['process'];canary=record['canary']
    if process['process_forks']!=0 or process['process_execs']!=0:raise ContractError('reference_process_zero')
    if canary!=dict(fork_denied=True,inet_denied=True,listener_positive_accepts=1,guarded_listener_accepts=0):raise ContractError('reference_canary')
    if record.get('python') is not None:validate_python(record['python'])
    return True


_ACTIVE=None
_HOOK_INSTALLED=False
_APPROVED_PROBES={}
_PROBE_ARTIFACTS={}


def register_probe(binary,store):
    path=Path(binary).resolve(strict=True)
    if not (_caller('v25/harness/m1_pgnum_probe.py','build_probe') or
            _caller('v25/tests/test_m1_pgnum_gate.py','probe_input_and_cleanup_negatives')):
        raise ContractError('reference_probe_registration')
    raw=path.read_bytes();digest=sha256(raw)
    # Executable scratch is deleted on cleanup. Preserve a nonexecutable private
    # binary witness so frozen reports can revalidate its bytes afterward. The
    # compiled artifact is not JSON/log text and may contain public URL literals.
    evidence=store.path/('process-images/'+digest);evidence.parent.mkdir(mode=0o700,exist_ok=True)
    # This build output predates fixture DSNs and has no runtime input. Keep
    # binary bytes directly: applying a text-secret regex to linked public URL
    # literals rejects the executable itself. Normal log/JSON scanning remains.
    fd=os.open(evidence,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as stream:
        os.fchmod(stream.fileno(),0o600);stream.write(raw);stream.flush();os.fsync(stream.fileno())
    artifact=dict(root_relative_path=evidence.relative_to(ROOT).as_posix(),sha256=digest,size=len(raw))
    _APPROVED_PROBES[str(path)]=digest;_PROBE_ARTIFACTS[str(path)]=artifact
    return artifact


def require_probe(binary):
    path=Path(binary).resolve(strict=True)
    if _APPROVED_PROBES.get(str(path))!=sha256(path.read_bytes()):raise ContractError('reference_probe_identity')


def _caller(path,function):
    return any(Path(f.filename).resolve()==ROOT/path and f.function==function for f in inspect.stack(context=0))


def _deny(reason,field):
    _ACTIVE[field]+=1
    raise ContractError(reason)


def _audit(event,args):
    current=_ACTIVE
    if current is None:return
    if event.startswith('socket.') and event in ('socket.connect','socket.sendto','socket.bind','socket.getaddrinfo','socket.gethostbyname','socket.gethostbyaddr','socket.getnameinfo'):
        if event=='socket.connect' and isinstance(args[1],str):
            if not Path(args[1]).name.startswith('.s.PGSQL.'):_deny('reference_unapproved_unix_socket','forbidden_network_attempts')
            current['unix_connect_attempts']+=1;return
        # The canary itself is the only permitted Internet loopback activity.
        positive=_caller('v25/harness/m1_pgnum_probe.py','capability_canary')
        if positive and event in ('socket.bind','socket.connect','socket.getaddrinfo'):
            address=args[1] if event!='socket.getaddrinfo' else (args[0],args[1])
            if isinstance(address,tuple) and address[0] in ('127.0.0.1','::1'):
                current['fixture_loopback_positive_connects']+=1;return
        _deny('reference_forbidden_network','forbidden_network_attempts')
    elif event in ('ctypes.dlopen','ctypes.dlsym','ctypes.dlsym/handle'):
        _deny('reference_native_entry','denied_process_attempts')
    elif event=='subprocess.Popen':
        executable,argv,cwd,env=args
        if isinstance(argv,str) or not isinstance(argv,(tuple,list)) or not argv:_deny('reference_shell_process','denied_process_attempts')
        actual=Path(shutil.which(str(executable)) or str(executable)).resolve()
        if actual!=Path('/usr/bin/sandbox-exec') or len(argv)<4 or str(argv[0])!='/usr/bin/sandbox-exec' or argv[1]!='-p':
            _deny('reference_unapproved_process','denied_process_attempts')
        profile=argv[2]
        if '(deny network*)' not in profile:_deny('reference_process_guard','denied_process_attempts')
        target=Path(str(argv[3])).resolve()
        stable=Path('/Users/wxl/.rustup/toolchains/1.96.0-aarch64-apple-darwin/bin')
        python=Path(sys.executable).resolve()
        approved=(target in (stable/'cargo',stable/'rustc') and _caller('v25/harness/m1_pgnum_probe.py','build_probe') or
            target==python and (_caller('v25/tests/test_m1_pgnum_gate.py','isolation_and_int_profiles') or
                               _caller('v25/harness/m1_pgnum_probe.py','process_observer_positive')) or
            target==Path(shutil.which('uv') or '/missing').resolve() and _caller('v24/s1/setup_db.py','_server_and_base_dsn') or
            target.is_file() and _caller('v25/harness/m1_pgnum_probe.py','__init__') and
                _APPROVED_PROBES.get(str(target))==sha256(target.read_bytes()))
        # Probe identity is bound at build and again at launch by ProbeClient.
        if not approved:_deny('reference_unapproved_process','denied_process_attempts')
        scope='offline_build' if target in (stable/'cargo',stable/'rustc') else 'fixture' if target==Path(shutil.which('uv')).resolve() else 'reference_child'
        images=current['policy_images'].get(sha256(profile.encode()),[])
        if scope!='offline_build' and not images:_deny('reference_process_exec_policy','denied_process_attempts')
        current['fixture_processes'].append(dict(executable=str(actual),executable_sha256=sha256(actual.read_bytes()),
            target=str(target),target_sha256=sha256(target.read_bytes()),scope=scope,allowed_images=images,
            image_artifacts=[dict(image_path=str(target),**_PROBE_ARTIFACTS[str(target)])] if str(target) in _PROBE_ARTIFACTS else [],profile=profile,
            argv_sha256=sha256(canonical([str(x) for x in argv])),profile_sha256=sha256(profile.encode())))
    elif event in ('os.exec','os.posix_spawn','os.fork','os.forkpty','os.system','os.spawn'):
        _deny('reference_unapproved_execution_entry','denied_process_attempts')


def audited_reference(call):
    from functools import wraps
    @wraps(call)
    def run(*args,**kwargs):
        with ReferenceAudit():return call(*args,**kwargs)
    return run


def python_observation():
    from copy import deepcopy
    if _ACTIVE is None:raise ContractError('reference_audit_missing')
    from v25.harness.m1_reference_os import reference_source_closure
    _ACTIVE['source_closure']=reference_source_closure(ROOT)
    return deepcopy(_ACTIVE)


class ReferenceAudit:
    def __init__(self,*,window='reference'):self.window=window
    def __enter__(self):
        global _ACTIVE,_HOOK_INSTALLED
        import subprocess
        from unittest.mock import patch
        if _ACTIVE is not None:raise ContractError('reference_audit_nested')
        if not _HOOK_INSTALLED:sys.addaudithook(_audit);_HOOK_INSTALLED=True
        from v25.harness.m1_reference_os import reference_source_closure,fixture_policy,restrict_exec
        fixture_profile,fixture_images,fixture_sources=fixture_policy()
        self.observation=dict(observer='source-closed CPython entries; runtime descendants inherit deny-exec image set and deny-network',window=self.window,
            unix_connect_attempts=0,fixture_loopback_positive_connects=0,fixture_processes=[],denied_process_attempts=0,
            forbidden_network_attempts=0,source_closure=reference_source_closure(ROOT),fixture_sources=fixture_sources,policy_images={})
        self.original_popen=subprocess.Popen
        def popen(argv,*args,**kwargs):
            # Existing fixture helper uses PATH uv; wrap this exact frozen argv.
            # PG init/maintenance descendants inherit denial of Internet sockets;
            # local Unix sockets are allowed for the disposable fixture only.
            if argv==['uv','run','python','v24/s1/setup_db.py','--server-helper'] and _caller('v24/s1/setup_db.py','_server_and_base_dsn'):
                argv=['/usr/bin/sandbox-exec','-p',fixture_profile,shutil.which('uv'),*argv[1:]]
                self.observation['policy_images'][sha256(fixture_profile.encode())]=fixture_images
            elif isinstance(argv,(list,tuple)) and len(argv)>=4 and argv[0]=='/usr/bin/sandbox-exec' and argv[1]=='-p':
                target=Path(argv[3]).resolve();stable=Path('/Users/wxl/.rustup/toolchains/1.96.0-aarch64-apple-darwin/bin')
                if target not in (stable/'cargo',stable/'rustc'):
                    images=[target]
                    if str(target) in _APPROVED_PROBES and target.name.startswith('fake-'):images.append(sys.executable)
                    profile=argv[2]
                    if '(deny process-fork)' not in profile:profile+='\n(deny process-fork)'
                    profile,images=restrict_exec(profile,images)
                    argv=[*argv];argv[2]=profile
                    self.observation['policy_images'][sha256(profile.encode())]=images
            return self.original_popen(argv,*args,**kwargs)
        self.patch=patch.object(subprocess,'Popen',popen);self.patch.start()
        _ACTIVE=self.observation
        return self
    def __exit__(self,*_):
        global _ACTIVE
        try:
            if self.window=='reference':
                from v25.harness.m1_reference_os import reference_source_closure
                self.observation['source_closure']=reference_source_closure(ROOT)
        finally:_ACTIVE=None;self.patch.stop()
