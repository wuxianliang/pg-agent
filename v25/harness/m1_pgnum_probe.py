"""P0-only offline raw-driver capability build and real private-PG witness.

This is not HostDb, an M1 runner, a public SQL interface, or a product codec.
Build/run data are private; bootstrap DSNs travel only through stdin.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v25.harness.common import (ContractError, EvidenceStore, Unverified,
    cancellation_scope, clean_env, sha256)
from v25.harness.fixture import PrivateFixture
from v25.harness.network_guard import guarded_command, probe_guard
from v25.harness.m1_preflight import _legacy_descriptor

PROBE = 'v25/tests/fixtures/pgnum_probe'
SOURCES = ('Cargo.toml', 'Cargo.lock', 'src/main.rs')
TOKENS = ('1', '1.0', '-0.0', '1e-5', '1e16', '1.25', '1.2300',
          '0.123456789012345678901234567890')


def require(condition, reason):
    if not condition:
        raise ContractError(reason)


def files_identity(base, paths):
    rows = []
    for name in paths:
        path = base / name
        require(path.is_file() and not path.is_symlink(), 'probe_source_missing_or_symlink')
        raw = path.read_bytes()
        rows.append(dict(path=name, size=len(raw), sha256=sha256(raw)))
    return rows


def build_probe(store, scratch, *, registry=Path('/Users/wxl/.cargo/registry')):
    source = ROOT / PROBE
    before = files_identity(source, SOURCES)
    crate = scratch / 'probe'
    # Cargo discovers build.rs/config automatically: reject every unregistered
    # input and copy only the closed approved source set into the scratch crate.
    entries=list(source.rglob('*'))
    require(not any(p.is_symlink() for p in entries),'probe_source_symlink')
    require({p.relative_to(source).as_posix() for p in entries if p.is_file()}==set(SOURCES),
            'probe_unregistered_build_input')
    for name in SOURCES:
        destination=crate/name;destination.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(source/name,destination)
    home = scratch / 'cargo-home'
    home.mkdir(mode=0o700)
    # Existing cached crates.io index/archives only. No user registry replacement
    # config is copied; Cargo cwd is scratch, outside the user's ancestor config.
    (home / 'registry').symlink_to(registry, target_is_directory=True)
    toolchain = Path('/Users/wxl/.rustup/toolchains/1.96.0-aarch64-apple-darwin/bin')
    cargo, rustc = toolchain / 'cargo', toolchain / 'rustc'
    if not cargo.is_file() or not rustc.is_file():
        raise Unverified('probe_stable_toolchain_missing')
    environment = clean_env()
    environment.update(CARGO_HOME=str(home), CARGO_TARGET_DIR=str(scratch / 'target'),
        RUSTUP_AUTO_INSTALL='0', RUSTUP_TOOLCHAIN='1.96.0', RUSTC=str(rustc),
        CARGO_NET_OFFLINE='true', CARGO_INCREMENTAL='0')
    lock = tomllib.loads((source / 'Cargo.lock').read_text())
    old = tomllib.loads((ROOT / 'v25/gate/rust_probe_lock.txt').read_text())
    key = lambda p: (p['name'], p['version'], p.get('source'), p.get('checksum'))
    approved = {key(p) for p in old['package'] if 'source' in p}
    actual = {key(p) for p in lock['package'] if 'source' in p}
    require(actual <= approved, 'probe_unapproved_package')
    recipe = json.loads((ROOT / 'v25/gate/rust_deps.json').read_bytes())
    candidates = {p['package']: p for p in recipe['candidates']}
    manifest = tomllib.loads((source / 'Cargo.toml').read_text())
    for name, dep in manifest['dependencies'].items():
        row = candidates[name]
        require(dep == {'version': '=' + row['version'], 'default-features': False,
                        'features': row['features']}, 'probe_unapproved_feature')
    archives = []
    for name, version, origin, checksum in sorted(actual):
        paths = list((registry / 'cache').glob(f'*/{name}-{version}.crate'))
        valid = [p for p in paths if sha256(p.read_bytes()) == checksum]
        if not valid:
            raise Unverified('probe_offline_archive_missing')
        require(len(valid) == 1, 'probe_archive_ambiguous')
        archives.append(dict(name=name, version=version, source=origin,
                             sha256=checksum, size=valid[0].stat().st_size))
    observations = []
    outputs = {}
    for label, argv in (
        ('rustc', [rustc, '--version', '--verbose']),
        ('metadata', [cargo, 'metadata', '--manifest-path', crate / 'Cargo.toml',
                      '--format-version', '1', '--locked', '--offline']),
        ('build', [cargo, 'build', '--manifest-path', crate / 'Cargo.toml', '--locked', '--offline']),
    ):
        command = guarded_command(argv, environment)
        result = subprocess.run(command.argv, cwd=crate, env=environment,
                                capture_output=True, timeout=120)
        stdout = store.write(f'build/{label}.stdout', result.stdout, raw=True)
        stderr = store.write(f'build/{label}.stderr', result.stderr, raw=True)
        observations.append(dict(label=label, argv=list(map(str, argv)), exit=result.returncode,
            stdout=stdout, stderr=stderr, profile_sha256=command.profile_sha256))
        require(result.returncode == 0, 'probe_' + label + '_failed')
        outputs[label] = result.stdout
    require(outputs['rustc'].startswith(b'rustc 1.96.0 ') and b'nightly' not in outputs['rustc'],
            'probe_wrong_toolchain')
    metadata = json.loads(outputs['metadata'])
    resolved = {(p['name'], p['version'], p.get('source')) for p in metadata['packages'] if p.get('source')}
    require(resolved == {(n, v, s) for n, v, s, _ in actual}, 'probe_metadata_lock_mismatch')
    feature_graph = sorted((dict(id=n['id'], features=sorted(n['features']))
                            for n in metadata['resolve']['nodes']), key=lambda x: x['id'])
    binary = scratch / 'target/debug/v25-p0-pgnum-probe'
    require(binary.is_file(), 'probe_binary_missing')
    require(before == files_identity(crate, SOURCES) == files_identity(source, SOURCES),
            'probe_source_drift')
    from v25.harness.m1_reference_capabilities import register_probe
    binary_artifact=register_probe(binary,store)
    report = dict(format='v25-p0-raw-probe-build', v=1, source_before=before, source_after=before,
        original_recipe_sha256=sha256((ROOT / 'v25/gate/rust_probe_lock.txt').read_bytes()),
        external_packages=archives, feature_graph=feature_graph,
        removed_packages=sorted(n + '@' + v for n, v, s, c in approved-actual),
        removal_reason='P0 raw FromSql probe needs only the three approved direct dependencies',
        toolchain=dict(version=outputs['rustc'].decode(), cargo_sha256=sha256(cargo.read_bytes()),
                       rustc_sha256=sha256(rustc.read_bytes())),
        commands=observations, binary=dict(sha256=sha256(binary.read_bytes()),size=binary.stat().st_size,artifact=binary_artifact),
        product_workspace_created=False, milestone_acceptance=False)
    store.write('build/identity.json', report)
    return binary, report


class ProbeClient:
    def __init__(self, binary, config, socket):
        from v25.harness.m1_reference_capabilities import require_probe
        require_probe(binary)
        self.tag = 'p0raw-' + uuid4().hex
        env = clean_env()
        command = guarded_command([binary], env, [socket])
        argv=list(command.argv)
        argv[2]+='\n(deny process-fork)'
        self.profile_sha256 = sha256(argv[2].encode())
        self.process = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, env=env, start_new_session=True)
        self.profile_sha256=sha256(self.process.args[2].encode())
        self.events=select.kqueue()
        self.observed_events=[]
        self.pending = bytearray()
        self.closed = False
        try:
            self.events.control([select.kevent(self.process.pid,filter=select.KQ_FILTER_PROC,
                flags=select.KQ_EV_ADD|select.KQ_EV_ENABLE,
                fflags=select.KQ_NOTE_FORK|select.KQ_NOTE_EXEC|select.KQ_NOTE_EXIT)],0,0)
            self.ready = self.call(dict(control=config['admin'], service=config['service'], tag=self.tag))
            require(self.ready['connections_opened'] == 2 and self.ready['ready'] is True,
                    'probe_declared_connection_count')
            require(self.ready['source_negatives'] == ['empty','wrong_version','truncated','bad_utf8','missing_source'],
                    'probe_source_negative_set')
            # Initial sandbox-exec -> binary exec can race registration. It is
            # bootstrap setup, not an operation; all subsequent events count.
            self.bootstrap_events=self.events.control(None,64,0)
            require(not any(e.fflags & select.KQ_NOTE_FORK for e in self.bootstrap_events) and
                    sum(bool(e.fflags & select.KQ_NOTE_EXEC) for e in self.bootstrap_events)<=1,
                    'probe_bootstrap_unexpected_execution')
            self.bootstrap_complete=True
        except BaseException:
            self.abort()
            raise

    def finish_observation(self):
        if getattr(self,'events',None) is None: return
        events=self.events.control(None,64,0);self.events.close();self.events=None
        self.observed_events.extend(dict(pid=e.ident,fflags=e.fflags,data=e.data) for e in events)
        forks=sum(bool(e['fflags'] & select.KQ_NOTE_FORK) for e in self.observed_events)
        execs=sum(bool(e['fflags'] & select.KQ_NOTE_EXEC) for e in self.observed_events) if getattr(self,'bootstrap_complete',False) else 0
        self.measurement=dict(observer='Darwin kqueue EVFILT_PROC NOTE_FORK/EXEC; no first fork implies no descendants',
            process_forks=forks,process_execs=execs,events=self.observed_events)
        require(forks==execs==0,'probe_unexpected_process_execution')

    def capability_canary(self):
        import socket
        with socket.socket() as listener:
            listener.bind(('127.0.0.1',0));listener.listen(8)
            port=listener.getsockname()[1]
            with socket.create_connection(('127.0.0.1',port),timeout=2):
                positive,_=listener.accept();positive.close()
            result=self.call(dict(op='capability_canary',port=port))
            accepted=0
            while select.select([listener],[],[],0)[0]:
                connection,_=listener.accept();connection.close();accepted+=1
            require(result==dict(fork_denied=True,inet_denied=True) and accepted==0,'probe_capability_canary_failed')
            return dict(**result,listener_positive_accepts=1,guarded_listener_accepts=accepted)

    def abort(self):
        # This P0 child has inherited OS deny-process-fork. Terminate/reap the
        # actual child PID; this cleanup does not need Darwin group signalling.
        # General product descendant/process-group ownership remains B2/C4.
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait(timeout=5)
        for pipe in (self.process.stdin,self.process.stdout,self.process.stderr):
            if pipe is not None: pipe.close()
        self.closed=True
        self.finish_observation()

    def call(self, request, *, timeout=15):
        self.process.stdin.write(json.dumps(request).encode() + b'\n')
        self.process.stdin.flush()
        deadline = time.monotonic() + timeout
        while b'\n' not in self.pending:
            remaining = deadline-time.monotonic()
            if remaining <= 0 or not select.select([self.process.stdout], [], [], remaining)[0]:
                raise ContractError('probe_response_timeout')
            raw = os.read(self.process.stdout.fileno(), 65536)
            require(raw, 'probe_response_eof')
            self.pending.extend(raw)
            require(len(self.pending) <= 1024*1024, 'probe_response_limit')
        line, _, rest = self.pending.partition(b'\n')
        self.pending = bytearray(rest)
        return json.loads(line)

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            self.process.stdin.write(b'{"op":"stop"}\n')
            self.process.stdin.close()
            self.process.wait(timeout=10)
            require(self.process.returncode == 0 and self.process.stderr.read() == b'', 'probe_process_failed')
        finally:
            if self.process.poll() is None:
                self.process.kill()
                self.process.wait(timeout=5)
            self.finish_observation()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def observe(observer, tag, logins=None):
    # Independent test observer, never a third product connection.
    with observer.cursor() as cur:
        # Random fixture LOGINs isolate the probe from fixture/maintenance roles.
        # Count every session for those LOGINs, including untagged extra sessions.
        if logins is None:
            cur.execute('SELECT DISTINCT usename FROM pg_stat_activity WHERE application_name IN (%s,%s)',
                        (tag+'-control',tag+'-service'))
            logins=[r[0] for r in cur.fetchall()]
        cur.execute('SELECT application_name,usename,state,pid FROM pg_stat_activity '
                    'WHERE usename=ANY(%s) ORDER BY application_name',(logins,))
        rows = [dict(tag=r[0].rsplit('-',1)[1], login=r[1], state=r[2], pid=r[3]) for r in cur.fetchall()]
    observer.commit()
    require(len(rows) == 2 and {r['tag'] for r in rows}=={'control','service'}, 'probe_observer_connection_count')
    return rows


def install_fixture(config):
    import psycopg2
    from v24.b0.test_multi_provides import _new_root, _activate, _start
    from v24.host.db import HostDB, error_code
    rows = []
    with closing(psycopg2.connect(config['admin'])) as admin, \
         closing(psycopg2.connect(config['owner'])) as owner, \
         HostDB(config['admin'], config['service']) as host:
        for index, token in enumerate(TOKENS):
            # Source conversion chain is deliberate: raw-driver uses actual
            # Python-produced manifest bytes; direct lexeme/scale oracle is separate.
            descriptor = _legacy_descriptor(json.loads(token))
            descriptor['tool']['description'] = 'Source span decoy: "descriptor": {"x": 9}'
            realm = 'p0-raw-' + uuid4().hex
            scope = _new_root(admin, realm, 'p0-raw-root-' + uuid4().hex)
            manifest = json.dumps(dict(identity='p0.raw',version='1',requires=[],
                provides=[dict(realm=realm,key='p0.probe',descriptor=descriptor)],
                adapter_digest='\\x'+'3'*64), sort_keys=True,separators=(',',':')).encode()
            with admin.cursor() as cur:
                cur.execute('SELECT v24.install(%s,NULL,%s,%s,%s)',
                    (scope,manifest,bytes.fromhex('2'*64),'p0-raw-install-'+uuid4().hex))
                installed = cur.fetchone()[0]
            admin.commit()
            require(error_code(installed) is None and installed['disposition']=='committed', 'probe_install')
            install_id = installed['emitted'][0]
            fiber, _ = _activate(admin, owner, host, install_id)
            started = _start(admin, scope, fiber, 'p0-raw-start-'+uuid4().hex, ('p0.probe',))
            require(error_code(started) is None and started['disposition']=='committed', 'probe_start')
            run = started['emitted'][0]
            pins = host.host_run_pins(run)['items']
            require(len(pins)==1, 'probe_pin_count')
            pin = pins[0]
            installs = host.host_scope_installs(scope)['items']
            actual_install = next(p for p in installs if p['install_id']==install_id)
            with owner.cursor() as cur:
                cur.execute('SELECT descriptor::text FROM v24.slots WHERE slot_id=%s', (pin['slot_id'],))
                independent = cur.fetchone()[0].encode()
            owner.rollback()
            require(sha256(independent)==pin['descriptor_digest'], 'probe_pin_sha')
            rows.append(dict(id=f'RAW-{index:02}',token=token,run=run,install_id=install_id,
                manifest_hex=manifest.hex(),manifest_sha256=sha256(manifest),
                independent_descriptor_hex=independent.hex(),pin_digest=pin['descriptor_digest'],
                install_reader=actual_install))
        host.assert_all_idle()
    return rows


from v25.harness.m1_reference_capabilities import audited_reference,python_observation


def run_probe(binary, fixture, store):
    import psycopg2
    from psycopg2.extensions import parse_dsn
    config = {role: fixture.db.role_dsn(role) for role in ('admin','owner','service')}
    logins=[parse_dsn(config[r])['user'] for r in ('admin','service')]
    params = parse_dsn(config['admin'])
    socket = Path(params['host']) / ('.s.PGSQL.'+params.get('port','5432'))
    fixtures = install_fixture(config)
    from v25.harness.m1_reference_capabilities import SqlWitness
    facts = [];clients=[];capabilities=[]
    def start_witness():return SqlWitness(fixture,store,'raw-'+str(len(clients)))
    def finish_witness(witness,probe,count,canary,tail='idle'):
        capabilities.append(dict(sql=witness.finish(probe.tag,mode='reader',expected_queries=count,expected_tail=tail),
                                 process=probe.measurement,canary=canary))
    with closing(psycopg2.connect(fixture.db.admin_dsn)) as observer, \
         closing(psycopg2.connect(config['owner'])) as fault:
        witness_log=start_witness()
        with ProbeClient(binary,config,socket) as probe:
            clients.append(probe)
            canary=probe.capability_canary()
            initial = observe(observer,probe.tag,logins)
            store.write('initial-witness.json',dict(rows=initial,ready=probe.ready,
                profile_sha256=probe.profile_sha256,server_version_num=fixture.server_version_num))
            require(all(r['state']=='idle' for r in initial), 'probe_initial_not_idle')
            require(next(r['login'] for r in initial if r['tag']=='service')==fixture.db.roles['service'], 'probe_service_login')
            for row in fixtures:
                response = probe.call(dict(op='read',run=row['run']))
                require(response['state']=='ProtocolComplete' and response['admission'] is True, 'probe_read_protocol')
                raw = bytes.fromhex(response['wire_hex'])
                start,end = response['descriptor_span']
                exact = bytes.fromhex(response['descriptor_hex'])
                require(raw[0]==1 and raw[start:end]==exact==bytes.fromhex(row['independent_descriptor_hex']),
                        'probe_same_response_source')
                require(sha256(exact)==row['pin_digest'], 'probe_descriptor_digest')
                view = json.loads(raw[1:])
                require(len(view['items'])==1 and view['items'][0]['descriptor_digest']==row['pin_digest'],
                        'probe_semantic_binding')
                witness = observe(observer,probe.tag,logins)
                require(all(r['state']=='idle' for r in witness), 'probe_actual_not_idle')
                facts.append(dict(**row,**response,witness=witness))
            domain = probe.call(dict(op='read',run=None))
            require(json.loads(bytes.fromhex(domain['wire_hex'])[1:])['error']['code']=='invalid_args', 'probe_domain_error')
            require(all(r['state']=='idle' for r in observe(observer,probe.tag,logins)), 'probe_domain_not_idle')
            profile = probe.profile_sha256
        finish_witness(witness_log,probe,len(fixtures)+1,canary)
        witness_log=start_witness()
        with ProbeClient(binary,config,socket) as probe:
            clients.append(probe)
            canary=probe.capability_canary()
            held = probe.call(dict(op='hold_transaction'))
            witness = observe(observer,probe.tag,logins)
            require(held==dict(state='InTx',admission=False,snapshot=None) and
                    next(r['state'] for r in witness if r['tag']=='control')=='idle in transaction',
                    'probe_open_tx_not_detected')
            denied = probe.call(dict(op='read',run=fixtures[0]['run']))
            require(denied==dict(state='Poisoned',admission=False,snapshot=None), 'probe_open_tx_admission')
        finish_witness(witness_log,probe,0,canary,'held')
        # Cancellation is injected into the actual fixed reader, blocked by a
        # fixture-owned table lock. No pg_sleep/new product SQL/cancel socket.
        witness_log=start_witness()
        with ProbeClient(binary,config,socket) as probe:
            clients.append(probe)
            canary=probe.capability_canary()
            with fault.cursor() as cur:
                cur.execute('LOCK TABLE v24.runs IN ACCESS EXCLUSIVE MODE')
            cancelled = probe.call(dict(op='cancel_read',run=fixtures[0]['run']))
            during = observe(observer,probe.tag,logins)
            fault.rollback()
            require(cancelled==dict(state='Poisoned',reason='cancelled_future',admission=False,snapshot=None),
                    'probe_cancel_snapshot_or_admission')
            require(next(r['state'] for r in during if r['tag']=='control')=='active', 'probe_cancel_not_inflight')
            require(probe.call(dict(op='read',run=fixtures[0]['run']))==dict(state='Poisoned',admission=False,snapshot=None),
                    'probe_cancel_reentry')
        finish_witness(witness_log,probe,1,canary,'cancelled')
        witness_log=start_witness()
        with ProbeClient(binary,config,socket) as probe:
            clients.append(probe)
            canary=probe.capability_canary()
            rows = observe(observer,probe.tag,logins)
            pid = next(r['pid'] for r in rows if r['tag']=='control')
            with observer.cursor() as cur:
                cur.execute('SELECT pg_terminate_backend(%s)',(pid,))
                require(cur.fetchone()[0] is True, 'probe_terminate_fixture')
            observer.commit()
            # BEGIN itself can fail after termination: process must stop without
            # publishing a snapshot. It has no provider/backend capability.
            try:
                probe.call(dict(op='read',run=fixtures[0]['run']))
            except (BrokenPipeError, ContractError) as exc:
                require(isinstance(exc,BrokenPipeError) or str(exc)=='probe_response_eof','probe_driver_fault_class')
            else:
                raise ContractError('probe_driver_fault_admitted')
            probe.process.wait(timeout=10)
            require(probe.process.returncode==1 and probe.process.stderr.read()==b'pgnum_probe_failed\n', 'probe_driver_fault_exit')
            probe.closed=True
            probe.finish_observation()
        finish_witness(witness_log,probe,0,canary)
        # The idle service driver must also propagate its error during stop.
        witness_log=start_witness()
        with ProbeClient(binary,config,socket) as probe:
            clients.append(probe)
            canary=probe.capability_canary()
            pid=next(r['pid'] for r in observe(observer,probe.tag,logins) if r['tag']=='service')
            with observer.cursor() as cur: cur.execute('SELECT pg_terminate_backend(%s)',(pid,))
            observer.commit()
            try: probe.close()
            except ContractError as exc: require(str(exc)=='probe_process_failed','probe_service_fault_class')
            else: raise ContractError('probe_service_fault_ignored')
            require(probe.process.returncode==1,'probe_service_fault_exit')
        finish_witness(witness_log,probe,0,canary)
    from v25.harness.m1_reference_capabilities import validate_capabilities
    for capability in capabilities:
        capability['python']=python_observation()
        validate_capabilities(capability,mode='reader',expected_queries=capability['sql']['executed_query_count'])
    report = dict(format='v25-p0-raw-probe-reference',v=1,status='PASS',milestone_acceptance=False,
        server_version_num=fixture.server_version_num,rows=facts,reference_capabilities=capabilities,
        cases=['RAW-SAME-RESPONSE','RAW-DESCRIPTOR-TEXT','RAW-SEMANTIC-VIEW','RAW-VERSION',
               'RAW-TRUNCATED','RAW-UTF8','RAW-MISSING-SOURCE','V5-NORMAL-IDLE',
               'V5-DOMAIN-IDLE','V5-OPEN-TX-DENY','V5-CANCEL-POISON','V5-DRIVER-STOP','V5-SERVICE-DRIVER-STOP','ZERO-OS-CANARY'],
        zero_observations=dict(processes=[p.measurement for p in clients],canary=canary,
            backend_launcher_forks=sum(p.measurement['process_forks'] for p in clients)),
        v5_scope='P0 raw source and specified idle/cancel prerequisites; product HostDb/owner remains A4',
        observed_product_connections_per_process=2,probe_processes=len(clients),observer_connections_fixture_only=True,
        declared_snapshot_reconstruction=False,declared_product_sql=["SELECT v24.host_run_pins($1,$2,$3)"],
        declared_additional_product_reader_sql=0,declared_backend_spawns=0,declared_provider_requests=0,declared_launcher_spawns=0,
        pg_guard_profile_sha256=profile,source_negatives=probe.ready['source_negatives'],
        cancellation=cancelled,cancellation_witness=during,open_transaction=held,
        limitations=['P0 disposable probe only; A4 HostDb must replay the frozen corpus',
                     'No live provider or formal Rust canonical/registry implementation'])
    store.write('raw-reference.json',report)
    return report


def process_observer_positive(store):
    # Exercise the exact independent kernel sensor with a known OS spawn.
    script='import subprocess,sys;sys.stdin.readline();subprocess.run(["/usr/bin/true"],check=True)'
    command=guarded_command([sys.executable,'-c',script],clean_env())
    process=subprocess.Popen(command.argv,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=clean_env())
    events=select.kqueue()
    try:
        events.control([select.kevent(process.pid,filter=select.KQ_FILTER_PROC,
            flags=select.KQ_EV_ADD|select.KQ_EV_ENABLE,
            fflags=select.KQ_NOTE_FORK|select.KQ_NOTE_EXEC|select.KQ_NOTE_EXIT)],0,0)
        stdout,stderr=process.communicate(b'go\n',timeout=10)
        observed=events.control(None,64,0)
        forks=sum(bool(e.fflags & select.KQ_NOTE_FORK) for e in observed)
        require(process.returncode==0 and not stdout and not stderr and forks>0,'probe_process_observer_vacuous')
        report=dict(known_child_spawn=True,observed_fork_events=forks,
                    events=[dict(pid=e.ident,fflags=e.fflags,data=e.data) for e in observed])
        store.write('zero-process-observer-positive.json',report)
        return report
    finally:
        if process.poll() is None: process.kill();process.wait(timeout=5)
        events.close()


@audited_reference
def raw_scope(store):
    with tempfile.TemporaryDirectory(prefix='v25-p0-probe-') as temporary:
        scratch=Path(temporary).resolve();scratch.chmod(0o700)
        binary,build=build_probe(store,scratch)
        frozen_binary=sha256(binary.read_bytes())
        with PrivateFixture() as fixture:report=run_probe(binary,fixture,store)
        require(sha256(binary.read_bytes())==frozen_binary,'probe_binary_drift')
    return report,build


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence-dir',type=Path,required=True)
    args=parser.parse_args(argv)
    store=EvidenceStore(args.evidence_dir)
    before=files_identity(ROOT,[PROBE+'/'+p for p in SOURCES]+['v25/harness/m1_pgnum_probe.py'])
    result=dict(status='FAIL',milestone_acceptance=False)
    try:
        guard=probe_guard()
        process_observer_positive(store)
        report,build=raw_scope(store)
        require(before==files_identity(ROOT,[PROBE+'/'+p for p in SOURCES]+['v25/harness/m1_pgnum_probe.py']),
                'probe_candidate_drift')
        result=dict(status='PASS',exit=0,milestone_acceptance=False,source_before=before,source_after=before,
                    guard=guard,build_sha256=sha256(json.dumps(build,sort_keys=True).encode()),cases=report['cases'])
    except Unverified as exc:
        result.update(status='UNVERIFIED',exit=2,reason=str(exc))
    except (ContractError, OSError, ValueError, TypeError, KeyError, subprocess.TimeoutExpired) as exc:
        reason=str(exc) if isinstance(exc,ContractError) else type(exc).__name__
        result.update(exit=1,reason=reason)
    store.write('probe-result.json',result)
    print(json.dumps(result,sort_keys=True))
    return result['exit']


if __name__=='__main__':
    with cancellation_scope():
        raise SystemExit(main())
