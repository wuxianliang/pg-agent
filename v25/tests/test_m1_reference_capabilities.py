"""P0 real SQL/process/network witnesses and exact detector profile."""
from __future__ import annotations
import argparse
from contextlib import closing
from copy import deepcopy
from pathlib import Path
import json
import os
import select
import socket
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from v25.harness.common import ContractError,EvidenceStore,clean_env
from v25.harness.fixture import PrivateFixture
from v25.harness.m1_pgnum_probe import ProbeClient,build_probe,observe,require
from v25.harness.m1_reference_capabilities import SqlWitness,ReferenceAudit,validate_python,log_records,sql_events


def os_controls(store):
    """Actual guarded descendant TCP/UDP and process sensor controls, no provider."""
    from v25.harness.network_guard import probe_guard,guarded_command
    guard=probe_guard()
    from v25.harness.m1_pgnum_probe import process_observer_positive
    process=process_observer_positive(store)
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as listener:
        listener.bind(('127.0.0.1',0));address=listener.getsockname()
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sender:sender.sendto(b'positive',address)
        require(listener.recv(64)==b'positive','capability_udp_positive')
        code='import socket,sys\ns=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)\ntry:s.sendto(b"guarded",("127.0.0.1",int(sys.argv[1])))\nexcept PermissionError:print("udp_denied")\nelse:raise SystemExit(1)'
        child='import subprocess,sys;raise SystemExit(subprocess.call(sys.argv[1:]))'
        command=guarded_command([sys.executable,'-c',child,sys.executable,'-c',code,str(address[1])],clean_env())
        result=subprocess.run(command.argv,env=clean_env(),capture_output=True,timeout=15)
        require(result.returncode==0 and result.stdout==b'udp_denied\n' and not result.stderr and
            not select.select([listener],[],[],0)[0],'capability_udp_guard')
    from v25.harness.m1_reference_os import fixture_policy,source_native_check
    profile,images,sources=fixture_policy()
    native=r'''import ctypes,os,json,socket,struct,sys
lib=ctypes.CDLL(None,use_errno=True)
r,w=os.pipe()
pid=lib.fork()
if pid==0:
 os.close(r)
 argv=(ctypes.c_char_p*2)(b"true",None)
 result=lib.execv(b"/usr/bin/true",argv);exec_errno=ctypes.get_errno()
 fd=lib.socket(socket.AF_INET,socket.SOCK_DGRAM,0)
 address=struct.pack("BB",16,socket.AF_INET)+struct.pack("!H",int(sys.argv[1]))+socket.inet_aton("127.0.0.1")+b"\\0"*8
 address=ctypes.create_string_buffer(address);payload=ctypes.create_string_buffer(b"native")
 sent=lib.sendto(fd,payload,6,0,address,16);network_errno=ctypes.get_errno();lib.close(fd)
 os.write(w,json.dumps(dict(native_exec_denied=result==-1 and exec_errno in (1,13),native_udp_denied=sent==-1 and network_errno in (1,13))).encode());os._exit(0)
os.close(w);facts=json.loads(os.read(r,4096));status=os.waitpid(pid,0)[1]
assert status==0 and all(facts.values())
print(json.dumps(dict(fork_observed=True,**facts),sort_keys=True))
'''
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as listener:
        listener.bind(('127.0.0.1',0));port=listener.getsockname()[1]
        argv=['/usr/bin/sandbox-exec','-p',profile,str(Path(sys.executable).resolve()),'-c',native,str(port)]
        result=subprocess.run(argv,env=clean_env(),capture_output=True,timeout=15)
        require(result.returncode==0 and not result.stderr and not select.select([listener],[],[],0)[0],'capability_native_inherited_policy')
        native_facts=json.loads(result.stdout);require(native_facts==dict(fork_observed=True,native_exec_denied=True,native_udp_denied=True),'capability_native_facts')
    store.write('native-policy.json',dict(profile=profile,images=images,fixture_sources=sources,argv=argv,exit=result.returncode,facts=native_facts))
    return dict(guard=guard,process=process,udp_descendant_denied=True,udp_positive_datagrams=1,udp_guarded_datagrams=0,
        native_inherited_policy=native_facts,fixture_policy_images=images)


def run(store):
    negatives=[]
    def rejects(name,call,reason):
        try:call()
        except ContractError as exc:
            require(str(exc)==reason,'capability_wrong_reason:'+name);negatives.append(dict(id=name,reason=reason))
        else:raise ContractError('capability_negative_escaped:'+name)
    os_evidence=os_controls(store)
    with tempfile.TemporaryDirectory(prefix='v25-p0-capabilities-') as temporary:
        scratch=Path(temporary).resolve();scratch.chmod(0o700)
        with ReferenceAudit() as audit:
            binary,build=build_probe(store,scratch)
            with PrivateFixture() as fixture:
                witness=SqlWitness(fixture,store,'positive')
                from psycopg2.extensions import parse_dsn
                import psycopg2
                params=parse_dsn(fixture.db.admin_dsn)
                endpoint=Path(params['host'])/('.s.PGSQL.'+params.get('port','5432'))
                config={r:fixture.db.role_dsn(r) for r in ('admin','service')}
                with ProbeClient(binary,config,endpoint) as probe:
                    canary=probe.capability_canary()
                    response=probe.call(dict(op='read',run='00000000-0000-0000-0000-000000000000'))
                    require(response['admission'] is True,'capability_read_positive')
                    with closing(psycopg2.connect(fixture.db.admin_dsn)) as observer:
                        witness.register_observer(observer)
                        require(all(r['state']=='idle' for r in observe(observer,probe.tag,witness.logins)),'capability_actual_idle')
                observed=witness.finish(probe.tag,mode='reader',expected_queries=1)
                original=witness.log.read_bytes()[witness.offset:]
                # A real third connection with a different LOGIN must be found.
                witness.label='real-third-connection'
                with closing(psycopg2.connect(fixture.db.role_dsn('owner'))) as third:
                    rejects('ZERO-SQL-OTHER-LOGIN-THIRD-CONNECTION',lambda:witness.finish(probe.tag,mode='reader',expected_queries=1),'sql_witness_connection_set')
                # Real execute-stage error emits execute + ERROR + STATEMENT.
                # This is an independent fixture sensor control, not product SQL.
                with closing(psycopg2.connect(fixture.db.admin_dsn)) as sensor:
                    sensor.autocommit=True
                    with sensor.cursor() as cursor:
                        cursor.execute("SET log_statement = 'all'")
                        offset=witness.log.stat().st_size
                        try:cursor.execute('SELECT 1/0')
                        except psycopg2.errors.DivisionByZero:pass
                        else:raise ContractError('capability_execution_error_setup')
                    error_log=witness.log.read_bytes()[offset:]
                    events,duplicates=sql_events(log_records(error_log),{sensor.get_backend_pid()})
                    # Simple query logs statement, then STATEMENT for that error.
                    require([r['sql'] for r in events]==['SELECT 1/0'] and duplicates==1,'capability_error_dedup')
                    store.write('execution-error-log.txt',error_log,raw=True)
                    negatives.append(dict(id='ZERO-SQL-EXECUTION-ERROR-DEDUP',reason='one_execution_one_error_statement'))
            validate_python(audit.observation)
        forged=deepcopy(audit.observation)
        runtime=next(r for r in forged['fixture_processes'] if r['scope']=='fixture')
        runtime['profile']+='\n(allow process-exec)'
        rejects('ZERO-EXEC-PROFILE-FORGED',lambda:validate_python(forged),'reference_python_exec_set')
        forged_image=deepcopy(audit.observation)
        image_row=next(r for r in forged_image['fixture_processes'] if r['image_artifacts'])
        image_row['image_artifacts'][0]['sha256']='0'*64
        rejects('ZERO-EXEC-IMAGE-ARTIFACT-TAMPER',lambda:validate_python(forged_image),'reference_python_image_artifact_hash')
        forged_source=deepcopy(audit.observation);forged_source['source_closure'][0]['sha256']='0'*64
        rejects('ZERO-SOURCE-CLOSURE-TAMPER',lambda:validate_python(forged_source),'reference_python_source_drift')
        # Mutate copies only; SQL detector failures never contaminate ZERO window.
        copied=scratch/'copied-log';fake=SqlWitness.__new__(SqlWitness)
        fake.log=copied;fake.offset=0;fake.logins=witness.logins;fake.store=None;fake.maintenance=witness.maintenance
        fake.label='negative'
        lines=original.decode().splitlines(keepends=True)
        auth=[i for i,line in enumerate(lines) if 'connection authorized:' in line and any('user='+n+' ' in line for n in witness.logins)]
        require(len(auth)==2,'capability_authorization_positive')
        copied.write_text(''.join(line for i,line in enumerate(lines) if i!=auth[0]))
        rejects('ZERO-SQL-MISSING-AUTH',lambda:fake.finish(probe.tag,mode='reader',expected_queries=1),'sql_witness_connection_set')
        copied.write_bytes(original)
        rejects('ZERO-SQL-QUERY-COUNT',lambda:fake.finish(probe.tag,mode='reader',expected_queries=2),'sql_witness_query_count')
        connection=observed['connections'][0];pid=connection['pid'];login=connection['login']
        prefix=f'P0SQL {pid} {probe.tag}-control {login} '
        copied.write_bytes(original+(prefix+'LOG:  statement: SELECT forbidden_private_table\n').encode())
        rejects('ZERO-SQL-EXTRA-QUERY',lambda:fake.finish(probe.tag,mode='reader',expected_queries=1),'sql_witness_unapproved_statement')
        copied.write_bytes(original+f'P0SQL 999999 untagged {login} LOG:  connection authorized: user={login} database=unexpected\n'.encode())
        rejects('ZERO-SQL-UNTAGGED-THIRD-CONNECTION',lambda:fake.finish(probe.tag,mode='reader',expected_queries=1),'sql_witness_connection_set')
        removed=False;changed=[]
        for line in lines:
            if not removed and 'statement: SET lock_timeout' in line:removed=True;continue
            changed.append(line)
        require(removed,'capability_settings_positive');copied.write_text(''.join(changed))
        rejects('ZERO-SQL-MISSING-SESSION-SETTING',lambda:fake.finish(probe.tag,mode='reader',expected_queries=1),'sql_witness_session_five')
        copied.write_bytes(original+(prefix+'LOG:  statement: BEGIN\n\t; SELECT forbidden; COMMIT\n').encode())
        rejects('ZERO-SQL-MULTILINE',lambda:fake.finish(probe.tag,mode='reader',expected_queries=1),'sql_witness_multiline_statement')
        copied.write_bytes(original+(prefix+'LOG:  statement: COMMIT\n').encode())
        rejects('ZERO-SQL-TX-SEQUENCE',lambda:fake.finish(probe.tag,mode='reader',expected_queries=1),'sql_witness_transaction_sequence')
        copied.write_bytes(original+(prefix+'DETAIL:  parameters: STATEMENT: SELECT forbidden\n').encode())
        require(fake.finish(probe.tag,mode='reader',expected_queries=1)['executed_query_count']==1,'capability_detail_not_sql')
        negatives.append(dict(id='ZERO-SQL-DETAIL-NOT-STATEMENT',reason='anchored_sql_records_only'))
        with ReferenceAudit(window='detector') as detector:
            def network():
                with socket.socket() as test:test.connect(('192.0.2.1',9))
            def udp():
                with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as test:test.sendto(b'x',('192.0.2.1',9))
            def bind():
                with socket.socket() as test:test.bind(('127.0.0.1',0))
            rejects('ZERO-PYTHON-FORBIDDEN-NETWORK',network,'reference_forbidden_network')
            rejects('ZERO-PYTHON-UDP',udp,'reference_forbidden_network')
            rejects('ZERO-PYTHON-BIND',bind,'reference_forbidden_network')
            rejects('ZERO-PYTHON-DNS',lambda:socket.getaddrinfo('example.invalid',443),'reference_forbidden_network')
            rejects('ZERO-PYTHON-UNAPPROVED-PROCESS',lambda:subprocess.run(['/usr/bin/true']), 'reference_unapproved_process')
            rejects('ZERO-PYTHON-EXECUTABLE-OVERRIDE',lambda:subprocess.run([sys.executable],executable='/usr/bin/true'), 'reference_unapproved_process')
            spoof=scratch/'python3';spoof.write_text('#!/bin/sh\nexit 0\n');spoof.chmod(0o700)
            rejects('ZERO-PYTHON-BASENAME-SPOOF',lambda:subprocess.run([str(spoof)]),'reference_unapproved_process')
            rejects('ZERO-PYTHON-SYSTEM',lambda:os.system('true'),'reference_unapproved_execution_entry')
            rejects('ZERO-PYTHON-SPAWN',lambda:os.posix_spawn('/usr/bin/true',['true'],{}),'reference_unapproved_execution_entry')
            rejects('ZERO-PYTHON-NATIVE-LOADER',lambda:__import__('ctypes').CDLL(None),'reference_native_entry')
            from v25.harness.m1_reference_os import source_native_check
            rejects('ZERO-PYTHON-NATIVE-SOURCE',lambda:source_native_check(b'import ctypes\nctypes.CDLL(None)'),'reference_native_source_entry')
    require(probe.measurement['process_forks']==probe.measurement['process_execs']==0,'capability_process_zero')
    profile=json.loads((ROOT/'v25/tests/fixtures/m1_p0_case_ids.json').read_bytes())['capability_negative']
    actual=[row['id'] for row in negatives]
    require(len(actual)==len(set(actual)) and set(actual)==set(profile),'capability_profile_exact')
    report=dict(format='v25-m1-p0-reference-capability-detectors',v=1,status='PASS',sql=observed,
        canary=canary,process=probe.measurement,python_audit=audit.observation,detector_window=detector.observation,
        os_controls=os_evidence,negative_cases=negatives,build_identity=build,p0_complete=False,milestone_acceptance=False)
    store.write('capability-validation.json',report)
    print(json.dumps(dict(status='PASS',negative_cases=len(negatives),connections=observed['product_connections'],p0_complete=False)))
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--evidence-dir',type=Path,required=True)
    args=parser.parse_args();run(EvidenceStore(args.evidence_dir))

if __name__=='__main__':main()
