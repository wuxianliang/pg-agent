"""A4 exact source/runner/detector controls, separate from PG acceptance."""
import ast
from copy import deepcopy
import json
from pathlib import Path
import re
import sys

from v25.harness.common import ContractError, Unverified, sha256
from v25.harness.m1_a1_identity import require
from v25.harness.m1_a4_pg import DuplexDriver, Limits, DriverFailure, audit_idle

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = 'v25/tests/fixtures/m1_a4_cases.json'
LOCAL_TESTS = (
    'local_protocol_frames', 'local_timeout_source_boundaries', 'local_monotonic_and_binding',
    'local_time_and_private_unix_policy', 'local_ascii_transmission_and_secret_sentinel',
    'local_recovery_envelope_and_duplicates',
)
CORE = frozenset(('host_scopes', 'host_runs', 'host_effects', 'host_run_effects', 'host_effect',
    'host_scope_installs', 'host_install_fibers', 'host_run_pins', 'host_request', 'advance', 'command_recover'))


def case_plan():
    document = json.loads((ROOT/FIXTURE).read_bytes())
    require(document['format'] == 'v25-a4-exact-cases' and document['v'] == 1, 'a4_case_format')
    require(tuple(document['local_rust_tests']) == LOCAL_TESTS, 'a4_local_test_set')
    from v25.harness.m1_a4_cases import case_document
    require(document == case_document(document['required_ids']), 'a4_case_recipe_drift')
    require(document['pgnum'] == dict(path='v25/vectors/v6/canonical/pg_numeric.json', size=111716756,
        sha256='b174de1df6ebea6d64db7f131e796515cf98e76d367475e0ffbf07a7ae8fd792', required_cases=24672,
        server_version_num=180004, seeds=[0,1,25], reference_pass_substitution=False, resource_failure_as_rejection=False), 'a4_pgnum_obligation')
    return document


def require_acceptance_ready():
    return case_plan()


def source_controls(store):
    rust = ROOT/'v25/rust/crates/pump'
    db = (rust/'src/db.rs').read_text()
    product = db.split('#[cfg(feature = "gate-fake")]\npub mod gate {')[0]
    functions = re.findall(r'"SELECT v24\.([a-z_]+)\(', product)
    require(len(functions) == 11 and frozenset(functions) == CORE, 'a4_core_sql_set')
    require(len(re.findall(r'"SET (?:SESSION|default_|statement_|lock_|idle_)', product)) == 5, 'a4_setup_count')
    require(not any(literal[1:].startswith('SET ROLE') for literal in re.findall(r'"[^"\n]*"', product)), 'a4_set_role')
    require('pub fn client' not in product and 'pub async fn call' not in product, 'a4_public_sql_escape')
    require('fn postgres(error: tokio_postgres::Error)' in db and 'Postgres(tokio_postgres::Error)' not in db,
        'a4_error_free_text')
    require('let result = &result.ascii;' in db and 'result.canonical_bytes()' not in db, 'a4_settle_transmission')
    protocol = (rust/'src/db/protocol.rs').read_text()
    require('i32::MAX' in protocol and '1048576' not in protocol and '1024*1024' not in protocol, 'a4_frame_cap')
    require('self.batch(sql).await?' in db and 'protocol::checkpoint' in db and "point.status != Some(b'I')" in db,
        'a4_completion_checkpoint_source')
    clock = (rust/'src/clock.rs').read_text()
    require('SystemTime' not in clock and 'UNIX_EPOCH' not in clock, 'a4_wallclock_dependency')
    driver = (rust/'tests/a4_db_clock_driver.rs').read_text()
    actual = tuple(re.findall(r'#\[test\]\s*fn ([a-z_]+)\(', driver))
    require(actual == ('replay', *LOCAL_TESTS), 'a4_driver_test_set')
    # Exercise the unchanged private-copy scanner before spending an isolated
    # compilation batch. Fixture literals must also be safe to archive/copy.
    from v25.harness.common import scan_secrets
    from v25.harness.m1_a4_identity import RUST_FILES
    for relative in sorted(RUST_FILES):scan_secrets((ROOT/'v25/rust'/relative).read_bytes())
    python_paths = [*sorted((ROOT/'v25/harness').glob('m1_a4_*.py')), ROOT/'v25/tests/test_m1_a4_db_clock.py']
    for path in python_paths:
        ast.parse(path.read_bytes(), filename=str(path))
    document = case_plan()
    claim_boundaries=claim_boundary_controls(store)
    copy_order=copy_order_controls(store)
    result = dict(status='PASS_SOURCE_CHECKS_ONLY',copy_order_controls=copy_order,claim_boundary_controls=claim_boundaries, core_functions=sorted(CORE), setup_actions=5,
        python_ast_files=len(python_paths), local_rust_tests=list(actual), rust_tests_executed=False,
        exact_responsibilities=len(document['required_ids']), pg_executed=False,
        a4_acceptance=False, m1_complete=False)
    result['repair_controls']=repair_controls(store)
    result['int_limit_controls']=int_limit_controls(store)
    result['bootstrap_retention_controls']=bootstrap_retention_controls(store)
    result['held_commit_controls']=held_commit_controls(store)
    result['sql_witness_controls']=sql_witness_controls(store)
    result['evidence_namespace_controls']=evidence_namespace_controls(store)
    result['sql_call_projection_controls']=sql_call_projection_controls(store)
    result['install_source_controls']=install_source_controls(store)
    store.write('source-controls.json', result)
    return result


def held_commit_controls(store):
    """E08 real Replay.event, synthetic audit IO only; no fixture or PG.

    Every semantic rejection must first preserve its actual supplied rows.
    These controls are additional harness checks, not formal PG detectors.
    """
    import os,stat
    from types import SimpleNamespace
    from v25.harness.common import EvidenceStore,canonical
    from v25.harness.m1_a4_suite import Replay
    root=store.path/'held-commit-controls';root.mkdir(mode=0o700)
    users=dict(control='held_control',service='held_service');pair=[201,202]
    checks=[];sequence=0
    frozen=[(spec,req) for spec in case_plan()['cases'] for req in spec.get('requests',[])
        if req.get('fault') in ('bad_z_status','bad_z_length')]
    require(len(frozen)==6 and {spec['id'] for spec,req in frozen}=={
        'A4-PROTOCOL-Z_T_REJECT','A4-PROTOCOL-Z_E_REJECT','A4-PROTOCOL-Z_UNKNOWN_STATUS',
        'A4-PROTOCOL-Z_BAD_LENGTH','A4-PROTOCOL-FRAME_LENGTH_LT4','A4-PROTOCOL-FRAME_LENGTH_OVERFLOW'},'a4_held_frozen_cases')
    def invoke(label,request,rows,*,output=None,reason=None,pids=None):
        nonlocal sequence
        sequence+=1;s=EvidenceStore(root/str(sequence))
        req=deepcopy(request);req['id']=label
        r=Replay.__new__(Replay);r.current=req;r.held=[];r.audit_rows=[];r.store=s
        r.original_pairs=[list(pair if pids is None else pids)];r.witness=SimpleNamespace(users=users)
        queried=[]
        def activity(pids):queried.append(deepcopy(pids));return deepcopy(rows)
        r.audit=SimpleNamespace(activity=activity)
        actual=dict(stage='commit',pending=True) if output is None else output
        try:ack=r.event(dict(event='fault-held',id=label,output=actual))
        except ContractError as error:
            require(reason is not None and str(error)==reason,'a4_held_control_wrong_rejection:'+label)
        else:
            require(reason is None and ack==canonical(dict(ack=label))+b'\n' and len(r.audit_rows)==1,'a4_held_control_false_accept:'+label)
        path=s.path/'fault-held-observations'/(sha256(label.encode('utf-8'))+'.json')
        require(path.is_file() and stat.S_IMODE(path.lstat().st_mode)==0o600 and
            stat.S_IMODE(path.parent.lstat().st_mode)==0o700 and stat.S_IMODE(s.path.lstat().st_mode)==0o700,'a4_held_private_observation')
        data=path.read_bytes();observed=json.loads(data)
        wanted=[{k:row[k] for k in ('pid','usename','state','xact_start') if k in row} if isinstance(row,dict)
            else dict(invalid_row_type=type(row).__name__) for row in rows]
        require(observed==dict(id=label,fault=req.get('fault','postconsume_checkpoint'),role=req.get('role','control'),
            stage=actual.get('stage'),pending=actual.get('pending'),rows=wanted) and queried==r.original_pairs,'a4_held_prevalidation_actual_rows')
        checks.append(dict(id=label,rejected=reason,observation=str(path.relative_to(store.path)),size=len(data),sha256=sha256(data)))
        return r,s,path,data
    def activity(role,state='idle'):
        rows=[dict(pid=p,usename=users[login],state='idle',xact_start=None) for p,login in zip(pair,('control','service'))]
        rows[int(role=='service')].update(state=state,xact_start=None if state=='idle' else '2030-01-01T00:00:00+00:00')
        return rows
    for spec,raw in frozen:
        for role in ('control','service'):
            req=dict(raw,role=role)
            for state in ('idle','idle in transaction','idle in transaction (aborted)'):
                invoke(spec['id']+':'+role+':'+state,req,activity(role,state),reason=None if state=='idle' else 'a4_fault_audit_state')
            base=activity(role)
            for label,out in [('stage-begin',dict(stage='begin',pending=True)),('stage-missing',dict(pending=True)),
                ('pending-false',dict(stage='commit',pending=False)),('pending-int',dict(stage='commit',pending=1)),('pending-missing',dict(stage='commit'))]:
                invoke(spec['id']+':'+role+':'+label,req,base,output=out,reason='a4_fault_commit_hold')
            mutations=[]
            for label,change,reason in [
                ('wrong-login',lambda rows:rows[int(role=='service')].update(usename=users['control' if role=='service' else 'service']),'a4_fault_role_binding'),
                ('wrong-pid',lambda rows:rows[int(role=='service')].update(pid=999),'a4_fault_audit_pid'),
                ('duplicate-pid',lambda rows:rows[1].update(pid=rows[0]['pid']),'a4_fault_audit_pid'),
                ('bool-pid',lambda rows:rows[0].update(pid=True),'a4_fault_audit_pid'),
                ('idle-xact',lambda rows:rows[int(role=='service')].update(xact_start='2030-01-01T00:00:00+00:00'),'a4_fault_idle_transaction'),
                ('missing-xact',lambda rows:rows[int(role=='service')].pop('xact_start'),'a4_fault_audit_pid'),
                ('missing-login',lambda rows:rows[int(role=='service')].pop('usename'),'a4_fault_audit_pid'),
                ('missing-state',lambda rows:rows[int(role=='service')].pop('state'),'a4_fault_audit_pid'),
                ('missing-row',lambda rows:rows.pop(),'a4_fault_audit_pid'),
                ('extra-row',lambda rows:rows.append(deepcopy(rows[0])),'a4_fault_audit_pid'),
                ('nondict-row',lambda rows:rows.__setitem__(0,None),'a4_fault_audit_pid')]:
                rows=deepcopy(base);change(rows);mutations.append((label,rows,reason))
            for label,rows,reason in mutations:invoke(spec['id']+':'+role+':'+label,req,rows,reason=reason)
            invoke(spec['id']+':'+role+':wrong-role',dict(req,role='other'),base,reason='a4_fault_role_binding')
            invoke(spec['id']+':'+role+':swapped-pair',req,base,pids=pair[::-1],reason='a4_fault_role_binding')
            # A selected role whose row is nonidle must not borrow the other idle row.
            invoke(spec['id']+':'+role+':selected-role',req,activity(role,'idle in transaction'),reason='a4_fault_audit_state')
    idle={'held_commit','held_rollback','lost_commit','rollback_failure','cancel_commit','cancel_rollback','notice','delivered_completion','postconsume_checkpoint'}
    faults=({req.get('fault','postconsume_checkpoint') for spec in case_plan()['cases'] for req in spec.get('requests',[]) if req.get('action')=='fault'}|{'postconsume_checkpoint'})-{'bad_z_status','bad_z_length'}
    require(idle<=faults,'a4_held_old_idle_coverage')
    for fault in sorted(faults):
        for role in ('control','service'):
            for state in ('idle','idle in transaction','idle in transaction (aborted)'):
                accepted=(state=='idle') if fault in idle else state!='idle'
                invoke('old:'+fault+':'+role+':'+state,dict(fault=fault,role=role),activity(role,state),reason=None if accepted else 'a4_fault_audit_state')
    # Unknown columns never reach storage. Duplicate observation cannot overwrite.
    rows=activity('control');rows[0]['unrelated_business_value']='not-retained'
    r,s,path,data=invoke('private-exact',dict(fault='bad_z_status'),rows)
    require('unrelated_business_value' not in json.loads(data)['rows'][0],'a4_held_row_whitelist')
    r.held=[]
    try:r.event(dict(event='fault-held',id='private-exact',output=dict(stage='commit',pending=True)))
    except FileExistsError:pass
    else:raise ContractError('a4_held_duplicate_overwrite')
    require(path.read_bytes()==data and s.poisoned,'a4_held_duplicate_changed_bytes')
    # Exercise the original scanner, without persisting the synthetic sentinel.
    secret=EvidenceStore(root/'secret-negative');r.store=secret;r.held=[];r.current=dict(id='secret-negative',fault='bad_z_status')
    unsafe=activity('control');unsafe[0]['usename']='postgres'+'ql://synthetic:sentinel@invalid.invalid/db'
    r.audit=SimpleNamespace(activity=lambda pids:unsafe)
    try:r.event(dict(event='fault-held',id='secret-negative',output=dict(stage='commit',pending=True)))
    except Exception as error:require(type(error).__name__=='SecretDetected','a4_held_secret_reason')
    else:raise ContractError('a4_held_secret_accepted')
    require(secret.poisoned and not list(secret.path.rglob('*.json')),'a4_held_secret_written')
    result=dict(status='PASS_NO_PG_HELD_COMMIT_CONTROLS',frozen_bad_z_cases=6,roles=2,checks=checks,
        duplicate_o_excl=True,secret_rejected=True,other_faults=sorted(faults),pg_executed=False,original_failed_rows_reconstructed=False,formal_pg_detectors_added=0)
    store.write('held-commit-controls.json',result);return result


def bootstrap_retention_controls(store):
    """Real inherited startup/cleanup, failing before setup or any PG launch.

    Only server_helper_scope's entry is replaced. run_pg, the A4 subclass,
    PrivateFixture.__enter__, environment restoration, lock release and the
    real failure receipt all execute. The failed runtime remains on disk.
    These named controls are additional to the 229/27 formal obligations.
    """
    import os
    import shutil
    import stat
    import tempfile
    import time
    from types import SimpleNamespace
    from unittest.mock import patch
    from v24.s1 import setup_db as setup
    from v25.harness.common import EvidenceStore,private_file_excl
    from v25.harness.fixture import PrivateFixture
    from v25.harness.m1_a4_suite import run_pg,fixture_failure_receipt,owned_runtime_path,RetainedFixture,fixture_runtime_ownership
    child=EvidenceStore(store.path/'bootstrap-retention-control')
    before=dict(os.environ);events=[];disk=[];started=time.time_ns()
    historical={str(p) for p in Path(tempfile.gettempdir()).resolve().glob('v25-m0-pg-*')}
    class FailOnEnter:
        def __enter__(self):
            events.append('scope-enter-failed')
            raise ContractError('a4_bootstrap_retention_injected')
        def __exit__(self,*args):
            raise ContractError('a4_bootstrap_failed_scope_unexpected_exit')
    def disk_check(phase,*,minimum):
        free=shutil.disk_usage(tempfile.gettempdir()).free
        require(minimum==2*1024**3 and free>=minimum,'a4_bootstrap_control_disk_floor')
        disk.append(dict(phase=phase,minimum=minimum,free_bytes=free))
    with patch.object(setup,'server_helper_scope',return_value=FailOnEnter()):
        try:run_pg(SimpleNamespace(disk_check=disk_check),child,{},pg_owner='A4_COORDINATOR_SOLE_PG_OWNER')
        except ContractError as error:require(str(error)=='a4_bootstrap_retention_injected','a4_bootstrap_control_reason')
        else:raise ContractError('a4_bootstrap_control_not_failed')
    require(events==['scope-enter-failed'] and len(disk)==1,'a4_bootstrap_control_path')
    require(dict(os.environ)==before,'a4_bootstrap_environment_restore')
    acquired=PrivateFixture._lock.acquire(blocking=False)
    require(acquired,'a4_bootstrap_lock_release')
    PrivateFixture._lock.release()
    receipt=json.loads((child.path/'pg-failure-retained.json').read_bytes())
    directory=Path(receipt['runtime_directory']);bootstrap=directory/'bootstrap';original=bootstrap/'sitecustomize.py'
    require(receipt['exists'] is True and receipt['retained'] is True and receipt['private_directory'] is True and
        receipt['cleanup_failed'] is True and receipt['state']=='FAILED','a4_bootstrap_truthful_retention')
    require(not directory.is_symlink() and not bootstrap.is_symlink() and not original.is_symlink() and
        stat.S_IMODE(directory.lstat().st_mode)==0o700 and stat.S_IMODE(bootstrap.lstat().st_mode)==0o700 and
        stat.S_IMODE(original.lstat().st_mode)==0o600,'a4_bootstrap_retained_modes')
    require({p.name for p in directory.iterdir()}=={'bootstrap'} and
        {p.name for p in bootstrap.iterdir()}=={'sitecustomize.py'},'a4_bootstrap_unexpected_runtime')
    source=ast.parse((ROOT/'v25/harness/fixture.py').read_bytes())
    literals=[node.args[1].func.value.value.encode() for node in ast.walk(source)
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='private_file_excl' and
        isinstance(node.args[1],ast.Call) and isinstance(node.args[1].func,ast.Attribute) and
        isinstance(node.args[1].func.value,ast.Constant)]
    require(len(literals)==1 and original.read_bytes()==literals[0],'a4_bootstrap_original_bytes')
    child.write('retained-bootstrap.py',original.read_bytes(),raw=True)
    require(not (directory/'pgdata').exists() and not (child.path/'pg-fixture-launch.json').exists() and
        not (child.path/'pg-runtime-ownership.json').exists(),'a4_bootstrap_unexpected_helper')
    record=receipt['ownership']
    def validate(value,history=historical):
        return owned_runtime_path(value,outer_pid=os.getppid(),not_before_ns=started,historical_paths=history)
    require(validate(record)==directory,'a4_bootstrap_monitor_positive')
    failed_terminal=json.loads((child.path/'pg-fixture-terminal.json').read_bytes())
    require(failed_terminal['disposition']=='FAILED_RUNTIME_RETAINED' and
        failed_terminal['actual']['runtime_directory']==str(directory) and
        failed_terminal['actual']['exists'] is True and failed_terminal['actual']['retained'] is True,
        'a4_bootstrap_failed_terminal')
    checks=[dict(id='failed-terminal-matches-actual-retained-runtime',passed=True),
        dict(id='inherited-enter-failure-retains-original-bootstrap',reason='a4_bootstrap_retention_injected'),
        dict(id='environment-restored-and-fixture-lock-released',passed=True),
        dict(id='actual-receipt-exists-equals-retained',passed=True),
        dict(id='owned-temporary-runtime-monitor-positive',passed=True)]
    negatives=[
        ('historical-directory',lambda r:None,'a4_runtime_historical_directory',{str(directory)}),
        ('wrong-parent-owner',lambda r:r.update(owner_parent_pid=-1),'a4_runtime_owner_identity',historical),
        ('wrong-start-time',lambda r:r.update(instance_started_wall_ns=0),'a4_runtime_start_identity',historical),
        ('wrong-temp-root',lambda r:r.update(trusted_temp_root=str(child.path)),'a4_runtime_untrusted_temp_root',historical),
        ('outside-temp-root',lambda r:r.update(runtime_directory=str(child.path)),'a4_runtime_untrusted_path',historical),
        ('wrong-inode',lambda r:r.update(inode=r['inode']+1),'a4_runtime_inode_identity',historical),
        ('nonprivate-record',lambda r:r.update(mode=0o755),'a4_runtime_not_private',historical),
        ('missing-directory',lambda r:r.update(runtime_directory=str(directory.parent/(directory.name+'-missing'))),'a4_runtime_directory_missing',historical),
    ]
    for name,mutate,wanted,history in negatives:
        altered=deepcopy(record);mutate(altered)
        try:validate(altered,history)
        except ContractError as error:require(str(error)==wanted,'a4_bootstrap_monitor_negative_reason')
        else:raise ContractError('a4_bootstrap_monitor_negative_accepted')
        checks.append(dict(id=name,reason=wanted))
    missing=fixture_failure_receipt(SimpleNamespace(directory=directory/'never-created',state='FAILED',cleanup_failed=True))
    require(missing['exists'] is False and missing['retained'] is False and missing['ownership'] is None,
        'a4_bootstrap_missing_receipt')
    child.write('missing-runtime-receipt.json',missing)
    checks.append(dict(id='absent-runtime-reports-not-retained',passed=True))
    # Metadata/lifecycle simulation only: no successful __enter__, setup, DB or
    # server. An empty real ExitStack and the inherited normal __exit__ remove
    # this freshly owned disposable directory and release the real fixture lock.
    normal=EvidenceStore(child.path/'normal-cleanup')
    normal_fixture=RetainedFixture(store=normal,policy=('not-executed',[],[]))
    normal_fixture.directory=Path(tempfile.mkdtemp(prefix='v25-m0-pg-')).resolve()
    normal_fixture.directory.chmod(0o700)
    normal_bootstrap=normal_fixture.directory/'bootstrap';normal_bootstrap.mkdir(mode=0o700)
    private_file_excl(normal_bootstrap/'sitecustomize.py',literals[0])
    require(PrivateFixture._lock.acquire(blocking=False),'a4_bootstrap_normal_lock_acquire')
    normal_fixture.state='ACTIVE'
    normal_record=fixture_runtime_ownership(normal_fixture)
    normal.write('pg-runtime-ownership.json',normal_record)
    require(validate(normal_record)==normal_fixture.directory,'a4_bootstrap_normal_owned_path')
    normal_fixture.__exit__(None,None,None)
    normal_terminal=json.loads((normal.path/'pg-fixture-terminal.json').read_bytes())
    require(normal_fixture.state=='CLOSED' and not normal_fixture.cleanup_failed and
        not normal_fixture.directory.exists() and normal_terminal['disposition']=='NORMAL_DISPOSABLE_REMOVED' and
        normal_terminal['actual']['exists'] is False and normal_terminal['actual']['retained'] is False,
        'a4_bootstrap_normal_cleanup')
    try:validate(normal_record)
    except ContractError as error:require(str(error)=='a4_runtime_directory_missing','a4_bootstrap_normal_absence_reason')
    else:raise ContractError('a4_bootstrap_normal_runtime_still_exists')
    acquired=PrivateFixture._lock.acquire(blocking=False)
    require(acquired and dict(os.environ)==before,'a4_bootstrap_normal_restore')
    PrivateFixture._lock.release()
    checks.extend(dict(id=name,passed=True) for name in ('normal-inherited-exit-removes-disposable-runtime',
        'normal-terminal-records-actual-absence','normal-absence-is-observation-not-foreign-path',
        'normal-exit-releases-fixture-lock'))
    child.write('result.json',dict(status='PASS_NO_PG_INHERITED_FAILURE_CONTROLS',checks=checks,disk=disk,
        normal_cleanup=dict(simulation_only=True,successful_enter_not_executed=True,
            runtime_directory=str(normal_fixture.directory),actual_exists=False,terminal=normal_terminal),
        runtime_directory=str(directory),retained=True,bootstrap=dict(size=original.stat().st_size,sha256=sha256(original.read_bytes())),
        environment_restored=True,fixture_lock_released=True,scope_enter_calls=1,helper_started=False,
        no_get_server=True,no_setup_db=True,no_pgdata=True,a4_acceptance=False,m1_complete=False))
    return len(checks)


def copy_order_controls(store):
    """Use the real workspace copy/assertion path, without a build or cache.

    Missing/extra/bytes mutate private copied files before snapshot comparison;
    duplicate injects a repeated snapshot row, which a filesystem cannot hold.
    The inherited exact list comparison must reject all four, not deduplicate.
    """
    from v25.harness.common import private_file_excl
    from v25.harness.m1_a4_build import A4Build
    from v25.harness.m1_a4_identity import a4_source_identity
    root=store.path/'copy-order-controls';root.mkdir(mode=0o700)
    source=a4_source_identity();recipe=json.loads((ROOT/'v25/gate/rust_deps.json').read_bytes())
    checks=[]
    class MutatedCopy(A4Build):
        mutation=None
        def copy_snapshot(self,path):
            target=path/'crates/pump/src/db.rs'
            if self.mutation=='missing':target.unlink()
            elif self.mutation=='extra':private_file_excl(path/'extra.rs',b'// extra negative\n')
            elif self.mutation=='bytes':
                with target.open('ab') as stream:stream.write(b'\n// copied bytes negative\n')
            elif self.mutation=='symlink':(path/'extra.rs').symlink_to(target)
            rows=super().copy_snapshot(path)
            return rows+[dict(rows[0])] if self.mutation=='duplicate' else rows
    def builder(name,mutation=None):
        # Avoid __init__: only the production copy method and snapshot method
        # are exercised; no dependency copy, tool process or compilation.
        build=MutatedCopy.__new__(MutatedCopy);build.mutation=mutation
        build.work=root/name;build.work.mkdir(mode=0o700)
        build.source=source;build.recipe=recipe
        build.pending_lock_copies=set();build.copies={}
        return build
    good=builder('positive');copied=good.workspace_copy('workspace')
    require((copied/'crates/pump/src/db.rs').is_file() and
        (copied/'crates/pump/src/db/params.rs').is_file(),'a4_copy_order_fixture')
    actual=good.copy_snapshot(copied)
    require(actual==good.copies[str(copied)] and
        [row['path'] for row in actual]==sorted(row['path'] for row in actual),'a4_copy_order_positive')
    checks.append(dict(id='real-workspace-db-file-and-directory',rows=actual))
    for name in ('missing','extra','duplicate','bytes','symlink'):
        build=builder(name,name)
        wanted='a1_cache_tree_symlink' if name=='symlink' else 'a1_copy_destination_identity_mismatch'
        try:build.workspace_copy('workspace')
        except ContractError as error:require(str(error)==wanted,'a4_copy_order_reason')
        else:raise ContractError('a4_copy_order_negative_accepted')
        require(not build.copies,'a4_copy_order_failed_copy_registered')
        checks.append(dict(id=name,reason=wanted,copied_path=str((build.work/'workspace').relative_to(store.path))))
    pending=builder('pending-lock');copied=pending.workspace_copy('workspace',pending_lock=True)
    before=pending.copy_snapshot(copied)
    require(not any(row['path']=='Cargo.lock' for row in before),'a4_copy_order_lock_filter')
    private_file_excl(copied/'Cargo.lock',(ROOT/'v25/rust/Cargo.lock').read_bytes())
    require(pending.copy_snapshot(copied)==before,'a4_copy_order_pending_lock_drift')
    pending.pending_lock_copies.remove(str(copied))
    require(any(row['path']=='Cargo.lock' for row in pending.copy_snapshot(copied)),'a4_copy_order_lock_restored')
    checks.append(dict(id='inherited-pending-lock-filter',rows_without_lock=len(before)))
    result=dict(status='PASS_REAL_COPY_CONTROLS_ONLY',checks=checks,
        rust_executed=False,pg_executed=False,a4_acceptance=False)
    store.write('copy-order-controls.json',result)
    return len(checks)


def claim_boundary_controls(store):
    """Small fixture/comparator controls; no PG result is inferred."""
    from types import SimpleNamespace
    from unittest.mock import patch
    from datetime import datetime,timedelta,timezone
    from v25.harness.common import canonical
    from v25.harness.m1_a4_suite import rpc_requests,assert_rpc
    commits=[];effects=['00000000-0000-0000-0000-'+str(i).zfill(12) for i in range(1,7)]
    with patch('v24.s6.g5_support.new_scope',return_value='scope'),patch('v24.s6.g5_support.seed_claim',side_effect=effects):
        requests,expected=rpc_requests('CLAIM_LEASE_INT_BOOL_NEGATIVE',None,{},None,SimpleNamespace(commit=lambda:commits.append(True)))
    require([r['effect'] for r in requests]==effects and len(commits)==1,'a4_claim_boundary_fixture_control')
    require([r['lease_ms'] for r in requests]==[True,0,-1,1,300000,300001],'a4_claim_boundary_input_control')
    checks=[];now=datetime(2000,1,1,tzinfo=timezone.utc);token=dict(attempt=2,fence=2,owner='service_fixture')
    for req in requests:
        n=req['lease_ms'];valid=type(n) is int and 1<=n<=300000
        observation=dict(before=now.isoformat(),after=(now+timedelta(seconds=1)).isoformat(),service_user=token['owner'],row=['claimed',2,2,token['owner'],(now+timedelta(milliseconds=n)).isoformat()] if valid else ['ready',1,1,None,None])
        exp=dict(expected,claim_observation=observation)
        envelope=dict(v=1,disposition='committed',effect_id=req['effect'],claim=token) if valid else dict(v=1,error=dict(code='invalid_args'))
        out=dict(value=dict(python_hex=canonical(envelope).hex(),server_micros=None)) if type(n) is int else dict(error=dict(reason='db_lease_integer'))
        assert_rpc(exp,req,out,{})
        checks.append(dict(lease_ms=n,positive=True))
        if valid:
            for name,change,reason in [('already-claimed',lambda e:e.update(disposition='deferred',claim=None),'a4_claim_success_required'),('domain-error',lambda e:e.update(error=dict(code='invalid_args')),'a4_claim_success_required'),('wrong-token',lambda e:e['claim'].update(attempt=1),'a4_claim_boundary_token')]:
                altered=deepcopy(envelope);change(altered)
                try:assert_rpc(exp,req,dict(value=dict(python_hex=canonical(altered).hex(),server_micros=None)),{})
                except ContractError as error:require(str(error)==reason,'a4_claim_boundary_control_reason')
                else:raise ContractError('a4_claim_boundary_control_accepted')
                checks.append(dict(lease_ms=n,mutation=name,reason=reason))
    store.write('claim-boundary-controls.json',dict(status='PASS_COMPARATOR_ONLY',checks=checks,pg_executed=False))
    return len(checks)


def audit_detector_controls(store):
    traces = [dict(pid=101+i, user=user, operation=1, rfq=7, driver_polls=10, completed=True, status='I', driver_terminal='Running')
        for i,user in enumerate(('original_control','original_service'))]
    rows = [dict(pid=t['pid'], usename=t['user'], state='idle', xact_start=None) for t in traces]
    require(audit_idle(rows, traces), 'a4_audit_canary')
    tests = []
    for name, mutate, wanted in [
        ('missing-audit', lambda r,t:r.pop(), 'a4_audit_row_set'),
        ('wrong-pid', lambda r,t:r[0].update(pid=999), 'a4_audit_pid_binding'),
        ('wrong-login', lambda r,t:r[0].update(usename='other'), 'a4_audit_login'),
        ('in-transaction', lambda r,t:r[0].update(state='idle in transaction'), 'a4_audit_not_idle'),
        ('xact-start', lambda r,t:r[0].update(xact_start='present'), 'a4_audit_not_idle'),
        ('bool-rfq', lambda r,t:t[0].update(rfq=True), 'a4_audit_missing_local_trace'),
        ('missing-consumption', lambda r,t:t[0].pop('completed'), 'a4_audit_missing_consumption'),
        ('wrong-z', lambda r,t:t[0].update(status='T'), 'a4_audit_missing_consumption'),
    ]:
        changed_rows, changed_traces = deepcopy(rows), deepcopy(traces)
        mutate(changed_rows, changed_traces)
        try:
            audit_idle(changed_rows, changed_traces)
        except DriverFailure as error:
            require(str(error) == wanted, 'a4_audit_detector_reason')
            tests.append(dict(id=name, reason=wanted))
        else:
            raise ContractError('a4_audit_detector_accepted')
    result = dict(status='PASS_DETECTOR_UNIT_ONLY', tests=tests, real_pg_audit_executed=False, a4_acceptance=False)
    store.write('audit-detector-controls.json', result)
    return result


def runner_controls(store):
    """Small Python children only: no Rust, PG, socket or fixture startup."""
    root = store.path/'runner-controls'; root.mkdir(mode=0o700)
    env = {'PATH':'/usr/bin:/bin', 'PYTHONDONTWRITEBYTECODE':'1', 'PYTHONHASHSEED':'0'}
    tool = Path(sys.executable).resolve()
    tool_before = dict(path=str(tool), size=tool.stat().st_size, sha256=sha256(tool.read_bytes()))
    rows = []
    def child(name, program, *, expected=None, stderr_bound=256*1024):
        evidence = root/name; evidence.mkdir(mode=0o700)
        from v25.harness.network_guard import guarded_command
        guarded=guarded_command([sys.executable, '-B', '-c', program],env)
        runner = DuplexDriver(guarded.argv, cwd=root, env=guarded.environment, evidence=evidence,
            limits=Limits(total_seconds=3, frame_seconds=0.3, cleanup_seconds=0.3,
                frame_bytes=4096, stdout_bytes=65536, stderr_bytes=stderr_bound, outbound_bytes=4096))
        try:
            output = runner.run(b'boot\n', lambda event: b'ack\n' if event == {'event':'ready'} else None)
        except DriverFailure as error:
            require(expected is not None and str(error) == expected, 'a4_runner_control_reason')
            output = json.loads((evidence/'command.json').read_bytes())
        else:
            require(expected is None, 'a4_runner_control_accepted')
        require(output['groupgone'], 'a4_runner_control_group')
        for name, identity in output['logs'].items():
            raw = (evidence/name).read_bytes()
            require(len(raw) == identity['size'] and sha256(raw) == identity['sha256'], 'a4_runner_log_identity')
        rows.append(dict(id=evidence.name, command=output))
    child('duplex-fragment-backpressure', "import os,sys\nassert sys.stdin.buffer.readline()==b'boot\\n'\nos.write(1,b'{\\\"event\\\":')\nos.write(2,b'x'*98304)\nos.write(1,b'\\\"ready\\\"}\\n')\nassert sys.stdin.buffer.readline()==b'ack\\n'\n")
    child('partial-line-deadline', "import os,time\nos.write(1,b'{')\nos.write(2,b'x'*131072)\ntime.sleep(10)\n", expected='a4_driver_frame_deadline')
    child('partial-eof', "import os\nos.write(1,b'{')\n", expected='a4_driver_truncated_frame')
    child('oversize-frame', "import os,time\nos.write(1,b'x'*8192)\ntime.sleep(10)\n", expected='a4_driver_frame_bound')
    child('descendant-timeout', "import os,time\npid=os.fork()\nif pid==0: time.sleep(10);os._exit(0)\ntime.sleep(10)\n", expected='a4_driver_frame_deadline')
    child('stderr-byte-bound', "import os,time\nos.write(2,b'x'*131072)\ntime.sleep(10)\n", expected='a4_driver_stderr_bound', stderr_bound=32768)
    class CleanupFault(DuplexDriver):
        def _cleanup(self):
            super()._cleanup()
            raise DriverFailure('a4_injected_cleanup_failure')
    failed=store.path/'cleanup-negative';failed.mkdir(mode=0o700)
    from v25.harness.network_guard import guarded_command
    guarded=guarded_command([sys.executable,'-B','-c',"import os\nos.write(1,b'{')\n"],env)
    runner=CleanupFault(guarded.argv,cwd=root,env=guarded.environment,evidence=failed,
        limits=Limits(total_seconds=3,frame_seconds=.3,cleanup_seconds=.3))
    try:runner.run(b'',lambda event:None)
    except DriverFailure as error:require(str(error)=='a4_driver_group_not_gone','a4_cleanup_negative_reason')
    else:raise ContractError('a4_cleanup_negative_accepted')
    receipt=json.loads((failed/'command.json').read_bytes())
    require(receipt['reason']=='a4_driver_truncated_frame' and receipt['groupgone'] is False and receipt['cleanup_errors'][0]['reason']=='a4_injected_cleanup_failure','a4_cleanup_primary_retention')
    require(runner.process.poll() is not None and receipt['launch']['leader_pid']==runner.process.pid,'a4_cleanup_negative_reaped')
    require(tool_before == dict(path=str(tool), size=tool.stat().st_size, sha256=sha256(tool.read_bytes())), 'a4_runner_tool_drift')
    result = dict(status='PASS_RUNNER_CANARIES_ONLY', cases=rows, tool_before=tool_before, tool_after=tool_before,
        pg_executed=False, rust_executed=False, a4_acceptance=False)
    store.write('runner-controls.json', result)
    return result


def repair_controls(store):
    """Accepted R04/R06/R09/R10/R11 controls, no Rust or PostgreSQL.

    Synthetic secrets live only in child memory and isolated poisoned stores.
    The normal enclosing store receives only stable reasons and identities.
    """
    import os,time
    from types import SimpleNamespace
    from v25.harness.common import EvidenceStore,canonical
    from v25.harness.m1_a4_cases import compare_math,READERS,READER_SQL,MUTATIONS,IDENTITY_SQL
    from v25.harness.m1_a4_suite import validate_sql_record,parameter_detail,AsyncAudit
    from v25.harness.m1_reference_capabilities import SETS
    from v25.harness.network_guard import guarded_command
    root=store.path/'repair-controls';root.mkdir(mode=0o700)
    checks=[]
    def rejected(name,reason,call):
        try:call()
        except (ContractError,DriverFailure) as error:require(str(error)==reason,'a4_repair_control_reason:'+name)
        else:raise ContractError('a4_repair_control_accepted:'+name)
        checks.append(dict(id=name,reason=reason))
    for required in (0,5000):
        for remainder in (0,1,999,1000):
            n=required*1000+remainder
            req=dict(mode='sample',lease_us=n,required_ms=required)
            good=dict(receive_us=str(n),remaining_us=str(n),full_rpc_us='0',guards=[n//1000>required]+[n//1000>=required]*3)
            compare_math(req,good)
            if remainder in (1,999):
                wrong=dict(good,guards=[n>required*1000]+[n>=required*1000]*3)
                rejected('R04-us-mutant-'+str(required)+'-'+str(remainder),'a4_clock_operator',lambda:compare_math(req,wrong))
    users=dict(control='control_fixture',service='service_fixture')
    record=dict(pairs=[[101,102]],connections=[dict(pid=p,login=users[r]) for p,r in ((101,'control'),(102,'service'))],startup_pids=[],users=users,poisoned_pids=[],statements=[],calls=[])
    def statement(pid,sql,parameters=None):
        return dict(pid=pid,login=users['service' if pid==102 else 'control'],sql=sql,parameters=parameters,executed=True)
    for pid in (101,102):record['statements'] += [statement(pid,s) for s in ['BEGIN',*SETS,IDENTITY_SQL,'COMMIT']]
    def invoke(pid,sql,id_,op,parameters):
        record['statements'] += [statement(pid,'BEGIN'),statement(pid,sql,parameters),statement(pid,'COMMIT')]
        record['calls'].append(dict(pid=pid,id=id_,op=op,sql=sql,parameters=parameters,bind_error=None,optional=False))
    first=next(iter(READERS));invoke(102,READER_SQL[first],'A4-READER-'+first.upper()+'-SERVICE_R15_EXECUTE:0','service_reader',['fixture'])
    for name in READERS:invoke(101,READER_SQL[name],'control-'+name,'read',['fixture'])
    invoke(102,MUTATIONS[0],'claim','claim',['fixture','{}']);invoke(101,MUTATIONS[1],'recover','recover',['fixture','key','16'])
    validate_sql_record(record)
    wrong=deepcopy(record);row=next(r for r in wrong['statements'] if r['sql']==READER_SQL[first] and r['pid']==101)
    # Move the whole transaction and matching call to the already R15-approved
    # service PID. Sequence remains valid; only the per-call route must reject.
    at=wrong['statements'].index(row)
    for r in wrong['statements'][at-1:at+2]:r.update(pid=102,login=users['service'])
    next(c for c in wrong['calls'] if c['id']=='control-'+first)['pid']=102
    rejected('R06-service-after-r15','a4_sql_reader_route',lambda:validate_sql_record(wrong))
    missing=deepcopy(record);name=list(READERS)[-1];sql=READER_SQL[name]
    at=next(i for i,r in enumerate(missing['statements']) if r['sql']==sql);del missing['statements'][at-1:at+2]
    missing['calls']=[c for c in missing['calls'] if c['sql']!=sql];missing['core_seen']=list(READERS)+['advance','command_recover']
    rejected('R06-request-core-is-not-witness','a4_sql_core11',lambda:validate_sql_record(missing))
    replaced=deepcopy(record)
    next(r for r in replaced['statements'] if r['sql']==sql)['sql']=READER_SQL[first]
    next(c for c in replaced['calls'] if c['sql']==sql)['sql']=READER_SQL[first]
    rejected('R06-actual-core-replaced','a4_sql_core11',lambda:validate_sql_record(replaced))
    wrong=deepcopy(record);next(r for r in wrong['statements'] if r['sql']==MUTATIONS[0])['parameters']=['changed','{}']
    rejected('R06-bind-drift','a4_sql_parameter_values',lambda:validate_sql_record(wrong))
    require(parameter_detail("DETAIL:  parameters: $1 = 'a''b\nc', $2 = NULL, $3 = 'x'")==["a'b\nc",None,'x'],'a4_parameter_parser_control')
    from v25.harness.m1_a4_suite import Replay
    replay=Replay.__new__(Replay);replay.current=dict(id='boundary',action='clock',boundary_nonidle=True);replay.original_pairs=[[101,102]];replay.audit_rows=[]
    traces=[dict(pid=p,user=users[r],operation=1,rfq=7,driver_polls=9,completed=True,status='I',driver_terminal='Running') for p,r in ((101,'control'),(102,'service'))]
    activity=[dict(pid=t['pid'],usename=t['user'],state='idle',xact_start=None) for t in traces]
    activity[0].update(state='idle in transaction',xact_start='present')
    replay.audit=SimpleNamespace(activity=lambda p:deepcopy(activity))
    boundary=dict(id='boundary',event='io-boundary',output=dict(kind='spawn',pids=[101,102],idle=traces))
    require(json.loads(replay.event(boundary))==dict(ack='boundary',rejected=True),'a4_boundary_rejection_ack')
    activity[0].update(state='idle',xact_start=None)
    rejected('R08-boundary-not-reached','a4_boundary_false_idle_accepted',lambda:replay.event(boundary))
    env={'PATH':'/usr/bin:/bin','PYTHONDONTWRITEBYTECODE':'1'}
    def retain_owner(run):
        checks[-1].update(leader_pid=run.process.pid,groupgone=run.groupgone,returncode=run.returncode,cleanup_errors=run.cleanup_errors,
            launch=run.launch,logs={k:dict(size=(run.evidence/k).stat().st_size,sha256=sha256((run.evidence/k).read_bytes())) for k in ('stdout','stderr')})
    def runner(name,program,cls=DuplexDriver,**kwargs):
        evidence=root/name;evidence.mkdir(mode=0o700)
        guarded=guarded_command([sys.executable,'-B','-c',program],env)
        return cls(guarded.argv,cwd=root,env=guarded.environment,evidence=evidence,
            limits=Limits(total_seconds=2,frame_seconds=.2,cleanup_seconds=.2,stdout_bytes=32768,stderr_bytes=262144,frame_bytes=4096),**kwargs)
    # A fake libpq fd never becomes readable. Execute through the ORIGINAL
    # new_scope/seed_claim helpers and the same async facade used by callbacks.
    for helper in ('new_scope','seed_claim','commit','rollback'):
        limit=[None];fds=os.pipe();closed=[]
        class Connection:
            def poll(self):
                from psycopg2.extensions import POLL_READ
                return POLL_READ
            def fileno(self):return fds[0]
            def close(self):
                if not closed:
                    closed.append(True)
                    for fd in fds:os.close(fd)
            def cursor(self):
                class Cursor:
                    description=None
                    def __enter__(self):return self
                    def __exit__(self,*args):return False
                    def execute(self,*args):pass
                return Cursor()
        audit=AsyncAudit.__new__(AsyncAudit);audit.connection=Connection();audit.seconds=4;audit.callback_limit=limit;audit.in_transaction=True
        def callback(event):
            from v24.s6.g5_support import new_scope,seed_claim
            if helper=='new_scope':new_scope(audit,'fixture-key')
            elif helper=='seed_claim':seed_claim(audit,'00000000-0000-0000-0000-000000000001')
            else:getattr(audit,helper)()
        run=runner('R09-'+helper,"import os,sys,time\nos.write(1,b'{\"event\":\"ready\"}\\n')\nsys.stdin.buffer.readline()\ntime.sleep(10)",callback_deadline=lambda d:limit.__setitem__(0,d))
        began=time.monotonic()
        rejected('R09-'+helper,'a4_audit_deadline',lambda:run.run(b'',callback))
        require(time.monotonic()-began<2 and closed and run.groupgone,'a4_callback_deadline_cleanup')
        receipt=json.loads((run.evidence/'command.json').read_bytes());require(receipt['launch']['leader_pid']==run.process.pid and receipt['reason']=='a4_audit_deadline','a4_callback_owned_identity');retain_owner(run)
    run=runner('R09-local-callback-sleep',"import os,sys,time\nos.write(1,b'{\"event\":\"ready\"}\\n')\nsys.stdin.buffer.readline()\ntime.sleep(10)")
    began=time.monotonic()
    rejected('R09-local-callback-sleep','a4_driver_callback_deadline',lambda:run.run(b'',lambda e:time.sleep(.7)))
    require(time.monotonic()-began<.7 and run.groupgone,'a4_local_callback_bounded');retain_owner(run)
    class LaunchFailure(DuplexDriver):
        def _record_launch(self):
            end=time.monotonic()+1;ready=b''
            while b'ready' not in ready:
                require(time.monotonic()<end,'a4_launch_control_ready')
                try:chunk=os.read(self.process.stdout.fileno(),1024)
                except BlockingIOError:time.sleep(.005);continue
                ready+=chunk;self._capture('stdout',chunk)
            raise DriverFailure('a4_injected_launch_metadata')
    run=runner('R10-launch-failure',"import os,signal,time\nsignal.signal(signal.SIGTERM,signal.SIG_IGN)\npid=os.fork()\nif pid==0:\n signal.signal(signal.SIGTERM,signal.SIG_IGN)\n time.sleep(10)\n os._exit(0)\nos.write(1,b'ready')\ntime.sleep(10)",LaunchFailure)
    rejected('R10-launch-metadata','a4_injected_launch_metadata',lambda:run.run(b'',lambda e:None))
    receipt=json.loads((run.evidence/'command.json').read_bytes())
    require(run.groupgone and not receipt['cleanup_errors'] and receipt['launch']['leader_pid']==run.process.pid,'a4_launch_failure_cleanup');retain_owner(run)
    for stream,split in (('stdout',False),('stderr',False),('stdout',True),('stderr',True)):
        name='R11-'+stream+('-split' if split else '')
        secret=b'a4-'+b'synthetic-'+b'sentinel-value'
        # Keep the actual sentinel out of argv/receipts: construct it in child.
        program="import os,time\ns=b'a4-'+b'synthetic-'+b'sentinel-value'\nfd="+('1' if stream=='stdout' else '2')+"\n"
        program+=("os.write(fd,s[:9]);time.sleep(.03);os.write(fd,s[9:])\n" if split else "os.write(fd,s)\n")+"time.sleep(10)\n"
        run=runner(name,program,sentinels=(secret,))
        run.store=EvidenceStore(run.evidence/'poisoned-store')
        rejected(name,'a4_driver_secret',lambda:run.run(b'',lambda e:None))
        require(run.poisoned and run.store.poisoned and run.groupgone,'a4_secret_poison_cleanup')
        require(not (run.evidence/'command.json').exists() and all((run.evidence/k).read_bytes()==b'' for k in ('stdout','stderr')),'a4_secret_never_persisted')
        rejected(name+'-store','evidence_poisoned',lambda:run.store.write('failure-context.json',{}));retain_owner(run)
        require(not (run.store.path/'failure-context.json').exists(),'a4_secret_no_late_receipt')
    # Exercise unchanged policy patterns too, without known-sentinel assistance.
    # Construct synthetic material only inside the child, never in its argv.
    for stream in ('stdout','stderr'):
        for kind,expression in [('dsn',"b'postgres'+b'ql://synthetic:fixture@invalid/db'"),('key',"b'author'+b'ization: synthetic-fixture'")]:
            name='R11-policy-'+kind+'-'+stream
            program="import os,time\ns="+expression+"\nfd="+('1' if stream=='stdout' else '2')+"\nos.write(fd,s[:8]);time.sleep(.03);os.write(fd,s[8:]);time.sleep(10)\n"
            run=runner(name,program);run.store=EvidenceStore(run.evidence/'poisoned-store')
            rejected(name,'a4_driver_secret',lambda:run.run(b'',lambda e:None))
            require(run.groupgone and run.store.poisoned and not (run.evidence/'command.json').exists(),'a4_policy_poison_cleanup')
            require(all((run.evidence/k).read_bytes()==b'' for k in ('stdout','stderr')),'a4_policy_never_persisted');retain_owner(run)
    result=dict(status='PASS_SMALL_REPAIR_CONTROLS_ONLY',checks=checks,pg_executed=False,rust_executed=False,a4_acceptance=False)
    store.write('repair-controls.json',result);return result


def closure_controls(builder):
    import shutil
    from v25.harness.common import private_file_excl
    from v25.harness.m1_a4_identity import validate_workspace
    from v25.harness.m1_a3_identity import validate_workspace as old_validate
    root=builder.store.path/'a4-closure-controls';shutil.copytree(builder.crate,root)
    for p in (root,*root.rglob('*')):p.chmod(0o700 if p.is_dir() else 0o600)
    validate_workspace(root,builder.recipe);results=[]
    def reject(name,reason,call):
        try:call()
        except ContractError as error:require(str(error)==reason,'a4_closure_reason')
        else:raise ContractError('a4_closure_accepted')
        results.append(dict(id=name,reason=reason))
    reject('a3-remains-exact','a3_workspace_file_set',lambda:old_validate(root,builder.recipe))
    extra=root/'crates/pump/src/extra.rs';private_file_excl(extra,b'// negative\n')
    reject('undeclared','a4_workspace_file_set',lambda:validate_workspace(root,builder.recipe));extra.unlink()
    extra.symlink_to(root/'crates/pump/src/lib.rs')
    reject('symlink','a4_workspace_symlink',lambda:validate_workspace(root,builder.recipe));extra.unlink()
    (root/'crates/pump/src/clock.rs').unlink()
    reject('missing','a4_workspace_file_set',lambda:validate_workspace(root,builder.recipe))
    for name,reason,call in [('freeze','a4_inherited_freeze_forbidden',builder.freeze),('verify','a4_inherited_verify_forbidden',builder.verify),('verify-a2','a4_inherited_a2_verify_forbidden',builder.verify_a2),('seal','a4_inherited_seal_forbidden',builder.seal)]:reject(name,reason,call)
    builder.store.write('a4-closure-controls.json',dict(status='PASS',cases=results))
    return results


def prior_a2_controls(builder,store):
    """Keep old functions intact; their PRIVATE exact-A2 test tree is projected.

    Only the closure-negative control's copytree omits later stage additions.
    It does not validate/accept the A4 candidate with an old validator. The A4
    closure control separately proves the old entry rejects the full candidate.
    All oracle/comparator/helper controls use their unchanged original bodies.
    """
    import shutil
    from types import SimpleNamespace
    from unittest.mock import patch
    from v25.harness.common import EvidenceStore
    from v25.harness.m1_a2_identity import RUST_FILES as A2_FILES
    from v25.tests import test_m1_a2_contracts as old
    sub=EvidenceStore(store.path/'a2-controls')
    source=old.source_controls(sub);ids=old.comparator_controls(sub)
    origin=ROOT/'v25/rust'
    def copy_a2(source,destination,*args,**kwargs):
        require(Path(source)==origin,'a4_a2_control_copy_origin')
        def ignore(parent,names):
            rel=Path(parent).relative_to(origin)
            return [name for name in names if not any(p==str(rel/name) or p.startswith(str(rel/name)+'/') for p in A2_FILES)]
        return shutil.copytree(source,destination,*args,ignore=ignore,**kwargs)
    proxy=SimpleNamespace(copytree=copy_a2,copyfile=shutil.copyfile)
    with patch.object(old,'shutil',proxy):review=old.review_controls(sub)
    old.controls(SimpleNamespace(store=sub,crate=sub.path/'private-root/v25/rust',recipe=builder.recipe))
    closure=json.loads((sub.path/'closure-controls.json').read_bytes())
    helper=old.helper_controls(sub)
    result=dict(status='PASS_A2_APPLICABLE_CONTROLS',source=source,ids_wrong_domain=ids,review=review,helper=helper,closure=closure,
        original_bodies_unchanged=True,private_review_tree='exact A2 declared-file projection of current candidate',
        candidate_identity='A4 exact; old A2/A3 validators remain rejecting',a4_acceptance=False)
    store.write('a2-applicable-controls.json',result);return result


def detector_controls(builder,store,document,replay,sql_record):
    """Mutate ACTUAL successful evidence, check exact failure categories."""
    import copy
    import shutil
    from v25.harness.m1_a4_cases import exact_case_set,compare_numeric,compare_fault
    from v25.harness.m1_a4_suite import validate_sql_record,file_identity
    from v25.harness.common import private_file_excl
    root=store.path/'a4-detectors';root.mkdir(mode=0o700);results=[]
    def reject(name,wanted,call):
        try:call()
        except (ContractError,DriverFailure) as error:require(str(error)==wanted,'a4_detector_wrong_reason:'+name)
        else:raise ContractError('a4_detector_accepted:'+name)
        results.append(dict(id='A4-DETECTOR-'+name,reason=wanted))
    actual=replay.results;wanted_requests=replay.sent_ids
    exact_case_set(actual,wanted_requests)
    reject('DROP_CASE','a4_response_missing',lambda:exact_case_set(actual[:-1],wanted_requests))
    reject('DUP_CASE','a4_response_duplicate',lambda:exact_case_set(actual+[actual[0]],wanted_requests))
    reject('UNKNOWN_CASE','a4_response_unknown',lambda:exact_case_set(actual+[dict(id='unknown')],wanted_requests))
    case=replay.numeric_case_canary;good=dict(value=replay.numeric_canary);compare_numeric(case,good)
    for name,key,value,wanted in [
        ('WRONG_BYTES','wire_hex','0100','a4_numeric_wire_hex'),
        ('WRONG_TOKEN','descriptor_hex','00','a4_numeric_descriptor_hex'),
        ('WRONG_LOCAL_SPAN','descriptor_hex','3130','a4_numeric_descriptor_hex'),
        ('WRONG_ABSOLUTE_SPAN','descriptor_span',[0,1],'a4_numeric_descriptor_span')]:
        changed=deepcopy(good);changed['value'][key]=value
        reject(name,wanted,lambda changed=changed:compare_numeric(case,changed))
    rejected=deepcopy(case);rejected['pg'].update(status='rejected',sqlstate='22003')
    reject('WRONG_SQLSTATE','a4_numeric_sqlstate',lambda:compare_numeric(rejected,dict(error=dict(reason='db_postgres',sqlstate='22P02'))))
    reject('RESOURCE_AS_DATA_REJECTION','a4_numeric_error_class',lambda:compare_numeric(rejected,dict(error=dict(reason='allocation_failed',sqlstate='22003'))))
    audit=next(r for r in replay.audit_rows if 'traces' in r);audit_idle(audit['rows'],audit['traces'])
    changes=[('MISSING_PROTOCOL_PROOF',lambda r,t:t[0].pop('rfq'),'a4_audit_missing_local_trace'),
        ('FAKE_IDLE_BOOL',lambda r,t:t[0].update(rfq=True),'a4_audit_missing_local_trace'),
        ('MISSING_DRIVER_TERMINAL',lambda r,t:t[0].pop('driver_terminal'),'a4_audit_driver_terminal'),
        ('MISSING_AUDIT_PID',lambda r,t:r.pop(),'a4_audit_row_set')]
    for name,change,wanted in changes:
        rows,traces=deepcopy(audit['rows']),deepcopy(audit['traces']);change(rows,traces)
        reject(name,wanted,lambda rows=rows,traces=traces:audit_idle(rows,traces))
    for name,mutate,wanted in [
        ('MISSING_SESSION_STATEMENT',lambda r:r['statements'].pop(1),'a4_sql_session_five'),
        ('THIRD_PRODUCT_CONNECTION',lambda r:r['connections'].append(dict(pid=999999,login='other')),'a4_sql_third_connection'),
        ('SQL_ESCAPE',lambda r:r['statements'][0].update(sql='SELECT 1'),'a4_sql_escape')]:
        changed=deepcopy(sql_record);mutate(changed);reject(name,wanted,lambda changed=changed:validate_sql_record(changed))
    # Source/copy/binary/cache controls never mutate an approved source or cache.
    snapshot=copy.copy(builder.input_snapshot);snapshot.source=deepcopy(snapshot.source);snapshot.source['aggregate']='0'*64
    reject('SOURCE_DRIFT','a4_source_drift',snapshot.check)
    copied=builder.workspace_copy('a4-drift-copy');path=copied/'crates/pump/src/db.rs'
    with path.open('ab') as f:f.write(b'\n// drift negative\n')
    reject('COPIED_INPUT_DRIFT','a1_copied_build_input_drift',builder.assert_stable);builder.copies.pop(str(copied))
    binary=root/'driver-mutated';shutil.copyfile(builder.a4_driver['path'],binary);binary.chmod(0o700)
    before=file_identity(binary)
    with binary.open('ab') as f:f.write(b'\0')
    original=builder.a4_driver;builder.a4_driver=dict(path=str(binary),**before)
    try:reject('BINARY_DRIFT','a4_driver_drift',builder.assert_stable)
    finally:builder.a4_driver=original
    original_dependencies=builder.dependencies
    for name,build_script in [('CACHE_SOURCE_DRIFT',False),('BUILD_SCRIPT_PREEXEC_DRIFT',True)]:
        home=root/name;source=home/'registry/src';source.parent.mkdir(parents=True,mode=0o700);shutil.copytree(original_dependencies.home/'registry/src',source)
        for p in (home,*home.rglob('*')):p.chmod(0o700 if p.is_dir() else 0o600)
        dep=copy.copy(original_dependencies);dep.home=home;dep.markers_seen=set(original_dependencies.markers_seen);dep.verify()
        candidates=sorted(source.rglob('build.rs' if build_script else 'Cargo.toml'));require(bool(candidates),'a4_dependency_mutation_site')
        with candidates[0].open('ab') as f:f.write(b'\n// drift negative\n')
        builder.dependencies=dep
        commands_before=len(builder.commands)
        try:
            call=(lambda:builder.command('a4-build-script-preexec-drift',
                [sys.executable,'-c',"from pathlib import Path;Path(__import__('sys').argv[1]).write_text('executed')",home/'executed-marker'])) if build_script else builder.assert_stable
            reject(name,'a1_dependency_source_drift',call)
        finally:builder.dependencies=original_dependencies
        require(len(builder.commands)==commands_before and not (home/'executed-marker').exists(),'a4_preexec_mutation_ran')
    held_case=next(r for r in replay.results if r.get('request',{}).get('fault')=='held_commit')
    reject('MISSING_FAULT_TRACE','a4_fault_missing_trace',lambda:compare_fault(held_case['request'],held_case['output'],[]))
    # Small runner controls were ACTUALLY executed by the entry; bind their
    # exact metadata and cleanup outcome, not a numeric count or skip receipt.
    controls=json.loads((store.path/'runner-controls.json').read_bytes())
    names={r['id']:r['command'] for r in controls['cases']}
    for case,control in [('PIPE_PARTIAL_LINE_STALL','partial-line-deadline'),('PIPE_CLOSED_READ_STALL','partial-eof'),('STDERR_BACKPRESSURE','duplex-fragment-backpressure'),('TIMEOUT_CHILD_DESCENDANT','descendant-timeout')]:
        require(control in names and names[control]['groupgone'] and names[control]['cleanup_errors']==[],'a4_runner_control_receipt')
        results.append(dict(id='A4-DETECTOR-'+case,command_reason=names[control]['reason'],groupgone=True))
    require(json.loads((store.path/'cleanup-negative/command.json').read_bytes())['groupgone'] is False,'a4_cleanup_detector_receipt')
    results.append(dict(id='A4-DETECTOR-CLEANUP_INCOMPLETE',reason='a4_driver_group_not_gone'))
    wanted=[s['id'] for s in document['cases'] if s['executor']=='detector'];exact_case_set(results,wanted)
    store.write('a4-detectors/result.json',dict(status='PASS',cases=results));return results


def int_limit_controls(store):
    """E07 actual projection/log-parser/validator controls; no PG or Rust run.

    Scalar IO is replaced, not the projection or SQL witness validators. The
    original HostDB oracle separately proved integer/bigint and cast precedence.
    These controls are additional, never substitutes for the 27 PG detectors.
    """
    from v25.harness.m1_a4_suite import call_projection,actual_sql_events,validate_sql_record
    from v25.harness.m1_a4_cases import READERS,READER_SQL,MUTATIONS,IDENTITY_SQL
    from v25.harness.m1_reference_capabilities import SETS
    users=dict(control='limit_control',service='limit_service');checks=[]
    class Audit:
        def __init__(self):self.calls=[]
        def query(self,sql,params):
            require(re.fullmatch(r'SELECT \(%s\)::(?:(?:uuid|int4|int8|timestamptz|jsonb)::)?text',sql) is not None and len(params)==1,'a4_limit_scalar_parentheses')
            self.calls.append(dict(sql=sql,parameters=list(params)))
            return [(None if params[0] is None else str(params[0]),)]
    def statement(pid,sql,parameters=None):
        return dict(pid=pid,login=users['service' if pid==102 else 'control'],sql=sql,parameters=parameters,executed=True)
    def invoke(record,pid,sql,id_,op,parameters):
        record['statements'] += [statement(pid,'BEGIN'),statement(pid,sql,parameters),statement(pid,'COMMIT')]
        record['calls'].append(dict(pid=pid,id=id_,op=op,sql=sql,parameters=parameters,bind_error=None,optional=False))
    base=dict(pairs=[[101,102]],connections=[dict(pid=p,login=users[r]) for p,r in ((101,'control'),(102,'service'))],startup_pids=[],users=users,poisoned_pids=[],statements=[],calls=[])
    for pid in (101,102):base['statements'] += [statement(pid,s) for s in ['BEGIN',*SETS,IDENTITY_SQL,'COMMIT']]
    for name in READERS:invoke(base,101,READER_SQL[name],'base-'+name,'read',['fixture'])
    invoke(base,102,MUTATIONS[0],'base-claim','claim',['fixture','{}'])
    invoke(base,101,MUTATIONS[1],'base-recover','recover',['fixture','key','16'])
    validate_sql_record(base)
    def record_for(call,parse=False):
        record=deepcopy(base);call=deepcopy(call);call['pid']=101
        row=statement(101,call['sql'],deepcopy(call['parameters']))
        if parse:
            types=['bigint' if t=='int8' else 'timestamp with time zone' if t=='timestamptz' else t for t in call['parameter_types']]
            name=call['parse_rejection']['reader']
            messages=['LOG:  statement: BEGIN','ERROR:  function v24.'+name+'('+', '.join(types)+') does not exist at character 8','HINT:  No function matches the given name and argument types.','STATEMENT:  '+call['sql'],'LOG:  statement: ROLLBACK']
            events,duplicates=actual_sql_events([dict(pid=101,login=users['control'],application='fixture',message=m) for m in messages],{101})
            require(len(events)==3 and duplicates==0,'a4_limit_parse_log_events');row=events[1]
            call['product_error']=dict(reason='db_postgres',sqlstate='42883')
        record['statements'] += [statement(101,'BEGIN'),row,statement(101,'ROLLBACK' if parse else 'COMMIT')]
        record['calls'].append(call);return record
    def reject(name,record,reason):
        try:validate_sql_record(record)
        except ContractError as error:require(str(error)==reason,'a4_limit_mutant_reason:'+name)
        else:raise ContractError('a4_limit_mutant_accepted:'+name)
        checks.append(dict(id=name,reason=reason))
    values=[None,-(2**63),-(2**31)-1,-(2**31),-1,0,16,64,2**31-1,2**31,2**63-1]
    wide_records=[];positive=[]
    for name in [n for n in READERS if 'limit' in READERS[n]]+['command_recover']:
        for index,value in enumerate([*values,'default']):
            args={k:'2000-01-01T00:00:00Z' if k=='after_created_at' else 'fixture-key' if k=='request_key' else '11111111-1111-1111-1111-111111111111' for k in (READERS[name] if name in READERS else ('scope','request_key','limit')) if k!='limit'}
            if value!='default':args['limit']=value
            req=dict(action='rpc',op='read',reader=name,args=args,id='limit-'+name+'-'+str(index)) if name in READERS else dict(action='rpc',op='recover',**args,id='limit-'+name+'-'+str(index))
            effective=64 if name in READERS else 16
            if value!='default':effective=value
            wide=type(effective) is int and not -(2**31)<=effective<2**31
            audit=Audit();call=call_projection(req,audit,dict(sqlstate='42883') if wide else {})
            ty='int8' if wide else 'int4'
            require(call['parameter_types'][-1]==ty and audit.calls[-1]==dict(sql='SELECT (%s)::'+ty+'::text',parameters=[effective]),'a4_limit_projection_type_or_value')
            require(call['parameters'][-1]==(None if effective is None else str(effective)) and call['bind_error'] is None,'a4_limit_decimal_bytes')
            record=record_for(call,wide);validate_sql_record(record)
            positive.append(dict(id=req['id'],request=req,scalar_calls=audit.calls,projection=record['calls'][-1],parse_rejected=wide))
            if wide:wide_records.append(record)
    require(len(positive)==96 and len(wide_records)==32,'a4_limit_control_set')
    for n,good in enumerate(wide_records):
        def mutant():return deepcopy(good)
        wrong=mutant();wrong['calls'][-1]['parameter_types'][-1]='int4'
        reject('wrong-type-'+str(n),wrong,'a4_sql_limit_parse_types')
        wrong=mutant();wrong['statements'][-2]['parse_error']['phase']='bind'
        reject('wrong-phase-'+str(n),wrong,'a4_sql_limit_parse_phase')
        wrong=mutant();wrong['calls'][-1]['parse_rejection'].pop('reference_expected')
        reject('missing-reference-expected-'+str(n),wrong,'a4_sql_limit_parse_expected')
        wrong=mutant();wrong['calls'][-1]['product_error']['sqlstate']='22003'
        reject('wrong-product-sqlstate-'+str(n),wrong,'a4_sql_limit_parse_expected')
        wrong=mutant();wrong['calls'][-1]['parse_rejection']=None
        reject('no-parse-proof-'+str(n),wrong,'a4_sql_parameter_values')
    good=wide_records[0]
    def mutant():return deepcopy(good)
    wrong=mutant();wrong['statements'][-2]['executed']=True
    reject('executed-not-parse',wrong,'a4_sql_limit_parse_phase')
    wrong=mutant();wrong['statements'][-2]['parameters']=wrong['calls'][-1]['parameters']
    reject('parse-with-detail',wrong,'a4_sql_limit_parse_phase')
    wrong=mutant();wrong['statements'][-2]['parse_error']['function']='v24.host_effect'
    reject('wrong-function-signature',wrong,'a4_sql_limit_parse_phase')
    wrong=mutant();wrong['calls'][-1]['parse_rejection']['limit']=2**31-1
    reject('in-range-not-wide',wrong,'a4_sql_limit_parse_width')
    wrong=mutant();wrong['calls'][-1]['bind_error']='22003'
    reject('bind-error-not-parse',wrong,'a4_sql_limit_parse_values')
    wrong=mutant();wrong['calls'][-1]['op']='claim'
    reject('wrong-operation-route',wrong,'a4_sql_limit_parse_route')
    wrong=mutant()
    for row in wrong['statements'][-3:]:row.update(pid=102,login=users['service'])
    wrong['calls'][-1]['pid']=102
    reject('wrong-login-route',wrong,'a4_sql_reader_route')
    normal=record_for(call_projection(dict(action='rpc',op='read',reader='host_scopes',args=dict(limit=-1),id='normal-detail'),Audit(),{}))
    wrong=deepcopy(normal);wrong['statements'][-2]['parameters']=None
    reject('missing-real-parameter-detail',wrong,'a4_sql_parameter_values')
    wrong=deepcopy(normal);wrong['calls'][-1].update(parameters=None,bind_error='42883');wrong['statements'][-2].update(parameters=None,executed=False)
    reject('generic-42883-not-whitelisted',wrong,'a4_sql_unwitnessed_parameters')
    # Keep real scalar-input rejection distinct from function lookup.
    class InputError(Exception):pgcode='22P02'
    class BadAudit(Audit):
        def query(self,*args):raise InputError()
    call=call_projection(dict(action='rpc',op='read',reader='host_scopes',args=dict(scope='invalid'),id='input-error'),BadAudit(),dict(sqlstate='22P02'))
    require(call['parameters'] is None and call['bind_error']=='22P02' and call['parse_rejection'] is None,'a4_limit_input_error_projection')
    good_input=record_for(call);good_input['statements'][-2]['executed']=False;validate_sql_record(good_input)
    # Non-SQL errors retain their original identity, never become parse proof.
    class LocalError(Exception):pass
    error=LocalError()
    class LocalAudit(Audit):
        def query(self,*args):raise error
    try:call_projection(dict(action='rpc',op='read',reader='host_scopes',args={},id='local-error'),LocalAudit(),{})
    except LocalError as caught:require(caught is error,'a4_limit_local_error_identity')
    else:raise ContractError('a4_limit_local_error_swallowed')
    # Execute old-precedence and forced-INT4 source mutants through the SAME
    # real projection and independent scalar/type assertions above.
    import inspect
    from v25.harness import m1_a4_suite as suite
    source=inspect.getsource(call_projection)
    require(source.count('SELECT (%s)::int4::text')==1,'a4_limit_precedence_mutation_site')
    env=dict(vars(suite));exec(compile(source.replace('SELECT (%s)::int4::text','SELECT %s::int4::text'),'<e07-old-precedence>','exec'),env)
    try:env['call_projection'](dict(action='rpc',op='read',reader='host_scopes',args=dict(limit=-1),id='precedence-mutant'),Audit(),{})
    except ContractError as caught:require(str(caught)=='a4_limit_scalar_parentheses','a4_limit_precedence_mutant_reason')
    else:raise ContractError('a4_limit_precedence_mutant_accepted')
    checks.append(dict(id='actual-old-negative-precedence-source-mutant',reason='a4_limit_scalar_parentheses'))
    env=dict(vars(suite),limit_type=lambda value:'int4');exec(compile(source,'<e07-forced-int4>','exec'),env)
    forced_audit=Audit();forced=env['call_projection'](dict(action='rpc',op='read',reader='host_scopes',args=dict(limit=2**31),id='forced-int4-mutant'),forced_audit,dict(sqlstate='42883'))
    try:require(forced['parameter_types'][-1]=='int8' and forced_audit.calls[-1]==dict(sql='SELECT (%s)::int8::text',parameters=[2**31]),'a4_limit_projection_type_or_value')
    except ContractError as caught:require(str(caught)=='a4_limit_projection_type_or_value','a4_limit_forced_type_mutant_reason')
    else:raise ContractError('a4_limit_forced_type_mutant_accepted')
    checks.append(dict(id='actual-forced-int4-source-mutant',reason='a4_limit_projection_type_or_value'))
    result=dict(status='PASS_NO_PG_LIMIT_PROJECTION_WITNESS',positive=positive,positive_count=len(positive),wide_parse_count=len(wide_records),mutants_rejected=checks,mutant_count=len(checks),scalar_input_error_preserved=True,non_sql_error_identity_preserved=True,rust_tests_executed=False,pg_executed=False,a4_acceptance=False,formal_detector_substitution=False)
    store.write('int-limit-controls.json',result);return result


def sql_witness_controls(store):
    """E10 real A4 parser/finish/validator, synthetic records only; never PG."""
    import os,stat
    from types import SimpleNamespace
    from v25.harness.common import EvidenceStore
    from v25.harness.m1_a4_suite import (A4Witness,a4_log_records,actual_sql_events,
        parameter_detail,validate_sql_record,PARAMETER_DETAIL_PREFIXES)
    from v25.harness.m1_a4_cases import READERS,READER_SQL,MUTATIONS,IDENTITY_SQL
    from v25.harness.m1_reference_capabilities import SETS,log_records
    root=store.path/'sql-witness-controls';root.mkdir(mode=0o700)
    users=dict(control='witness_control',service='witness_service');checks=[];sequence=0
    values=["a'b",None,'\u2028\u2029\u0085\r\v\f\n\nend','']
    def line(pid,message):
        return 'P0SQL '+str(pid)+' fixture '+users['service' if pid==102 else 'control']+' '+message+'\n'
    def detail(prefix,params):
        return prefix+', '.join('$'+str(i)+' = '+('NULL' if v is None else "'"+v.replace("'","''")+"'") for i,v in enumerate(params,1))
    def sample(prefix,terminated=True):
        text='';calls=[]
        for pid in (101,102,103,104):text+=line(pid,'LOG:  connection authorized: user='+users['service' if pid==102 else 'control']+' database=fixture')
        for pid in (101,102):
            for sql in ['BEGIN',*SETS,IDENTITY_SQL,'COMMIT']:text+=line(pid,'LOG:  statement: '+sql)
        ops=[(101,READER_SQL[name],'control-'+name,'read') for name in READERS]
        first=next(iter(READERS));ops += [(102,READER_SQL[first],'A4-READER-'+first.upper()+'-SERVICE_R15_EXECUTE:0','service_reader'),(102,MUTATIONS[0],'advance','claim'),(101,MUTATIONS[1],'recover','recover')]
        for pid,sql,id_,op in ops:
            text+=line(pid,'LOG:  statement: BEGIN')+line(pid,'LOG:  execute <unnamed>: '+sql)+line(pid,detail(prefix,values))+line(pid,'LOG:  statement: COMMIT')
            calls.append(dict(pid=pid,id=id_,op=op,sql=sql,parameters=list(values),bind_error=None,optional=False))
        return (text if terminated else text.removesuffix('\n')).encode(),calls
    def finish(label,raw,calls,reason=None):
        nonlocal sequence
        sequence+=1;s=EvidenceStore(root/str(sequence));log=s.path/'input-log';s.write('input-log',raw,raw=True)
        w=A4Witness.__new__(A4Witness);w.base=SimpleNamespace(log=log,offset=0,maintenance={});w.store=s
        w.pairs=[[101,102]];w.startup_pids=[103,104];w.calls=deepcopy(calls);w.users=users;w.poisoned_pids=set()
        try:record=w.finish()
        except ContractError as error:
            require(reason is not None and str(error)==reason,'a4_witness_control_reason:'+label)
            if reason in ('a4_sql_parameter_values','a4_sql_reader_route','a4_sql_escape'):
                require((s.path/'a4-sql-observations-before-validation.json').exists() and not (s.path/'a4-sql-witness.json').exists(),'a4_witness_failed_record_missing')
        else:
            require(reason is None,'a4_witness_mutant_accepted:'+label)
            require(validate_sql_record(record) and all(r['parameters']==values for r in record['statements'] if r['sql'] in set(READER_SQL.values())|set(MUTATIONS)),'a4_witness_full_values')
            observed=json.loads((s.path/'a4-sql-observations-before-validation.json').read_bytes());require(observed==json.loads((s.path/'a4-sql-witness.json').read_bytes()),'a4_witness_record_roundtrip')
            require(stat.S_IMODE(s.path.lstat().st_mode)==0o700 and all(stat.S_IMODE(p.lstat().st_mode)==0o600 for p in s.path.iterdir()),'a4_witness_private_modes')
            before=(s.path/'a4-sql-observations-before-validation.json').read_bytes()
            try:s.write('a4-sql-observations-before-validation.json',{})
            except FileExistsError:pass
            else:raise ContractError('a4_witness_overwrite_accepted')
            require(before==(s.path/'a4-sql-observations-before-validation.json').read_bytes(),'a4_witness_overwrite_changed')
        checks.append(dict(id=label,reason=reason,store=s.path.relative_to(store.path).as_posix()))
    for prefix in PARAMETER_DETAIL_PREFIXES:
        require(parameter_detail(detail(prefix,values))==values,'a4_witness_detail_values')
        for terminated in (True,False):
            raw,calls=sample(prefix,terminated);finish(prefix.split(':')[1].strip()+'-lf-'+str(terminated),raw,calls)
            require(a4_log_records(raw)==a4_log_records(raw.removesuffix(b'\n')),'a4_witness_final_lf')
    for char in ('\u2028','\u2029','\u0085','\r','\v','\f'):
        raw=line(101,detail(PARAMETER_DETAIL_PREFIXES[1],[char])).encode()
        require(a4_log_records(raw)[0]['message']==detail(PARAMETER_DETAIL_PREFIXES[1],[char]),'a4_witness_non_lf_bytes')
        require(log_records(raw)!=a4_log_records(raw),'a4_witness_original_parser_repro')
    require(a4_log_records(b'')==[],'a4_witness_empty_log')
    blank=b'P0SQL 101 fixture witness_control LOG:  marker\n\n\n'
    require(a4_log_records(blank)[0]['message']=='LOG:  marker\n\n','a4_witness_blank_continuations')
    raw,calls=sample(PARAMETER_DETAIL_PREFIXES[1]);needle=line(101,detail(PARAMETER_DETAIL_PREFIXES[1],values)).encode()
    mutants=[('changed-value',raw.replace(b"a''b",b'changed',1),'a4_sql_parameter_values'),
        ('missing-detail',raw.replace(needle,b'',1),'a4_sql_parameter_values'),
        ('duplicate-detail',raw.replace(needle,needle+needle,1),'a4_sql_parameter_duplicate'),
        ('wrong-pid',raw.replace(needle,needle.replace(b'P0SQL 101 ',b'P0SQL 102 ',1),1),'a4_sql_parameter_correlation'),
        ('intervening-record',raw.replace(needle,line(101,'LOG:  marker').encode()+needle,1),'a4_sql_parameter_correlation'),
        ('bad-index',raw.replace(needle,needle.replace(b'$1 =',b'$2 =',1),1),'a4_sql_parameter_index'),
        ('bad-quote',raw.replace(needle,needle.replace(b"$1 = '",b'$1 = x',1),1),'a4_sql_parameter_quote'),
        ('bad-header',raw.replace(b'P0SQL 101 ',b'P0SQL invalid ',1),'a4_sql_record_header'),
        ('extra-sql',raw.replace(('execute <unnamed>: '+READER_SQL[next(iter(READERS))]).encode(),b'execute <unnamed>: SELECT 42',1),'a4_sql_escape'),
        ('unsupported-case',raw.replace(needle,needle.replace(b'Parameters:',b'PARAMETERS:'),1),'a4_sql_parameter_values')]
    for name,mutant,reason in mutants:finish(name,mutant,calls,reason)
    # Move a complete transaction and its ledger entry: only the route is wrong.
    raw,calls=sample(PARAMETER_DETAIL_PREFIXES[1]);first=next(iter(READERS));sql=READER_SQL[first]
    transaction=''.join(line(101,m) for m in ('LOG:  statement: BEGIN','LOG:  execute <unnamed>: '+sql,detail(PARAMETER_DETAIL_PREFIXES[1],values),'LOG:  statement: COMMIT')).encode()
    moved=transaction.replace(b'P0SQL 101 fixture witness_control ',b'P0SQL 102 fixture witness_service ')
    calls[0]['pid']=102;finish('wrong-route',raw.replace(transaction,moved,1),calls,'a4_sql_reader_route')
    # Both public spellings only; malformed frames never accepted by broad matching.
    for message in ('DETAIL: Parameters: $1 = NULL','DETAIL:  PARAMETERS: $1 = NULL','xDETAIL:  Parameters: $1 = NULL'):
        try:parameter_detail(message)
        except ContractError as error:require(str(error)=='a4_sql_parameter_detail','a4_witness_prefix_reason')
        else:raise ContractError('a4_witness_prefix_accepted')
    malformed=[("$1 = 'unclosed",'a4_sql_parameter_truncated'),
        ("$1 = NULL, $1 = 'again'",'a4_sql_parameter_index'),
        ("$0 = NULL",'a4_sql_parameter_index'),
        ("$1 = NULLx",'a4_sql_parameter_separator'),
        ("$1 = 'ok'; $2 = NULL",'a4_sql_parameter_separator')]
    for text,reason in malformed:
        try:parameter_detail(PARAMETER_DETAIL_PREFIXES[1]+text)
        except ContractError as error:require(str(error)==reason,'a4_witness_malformed_reason')
        else:raise ContractError('a4_witness_malformed_accepted')
    result=dict(status='PASS_NO_PG_SQL_WITNESS',checks=checks,positive_count=4,mutants_rejected=len(mutants)+1,malformed_parameter_frames_rejected=len(malformed),non_lf_characters_preserved=6,physical_lf_and_blank_continuations=True,original_parser_loss_reproduced=True,actual_finish_and_validator=True,prevalidation_observations_preserved=True,no_connection_constructed=True,pg_executed=False,a4_acceptance=False,formal_detector_substitution=False)
    store.write('sql-witness-controls.json',result);return result


def evidence_namespace_controls(store):
    """E11 real ROOT writer/finish at evidence-only resources; never PG.

    No scope callback API; mutations below are isolated control fault injection.
    Formal PG detectors/229 responsibilities are not substituted by these checks.
    """
    import os,types,stat
    from unittest.mock import Mock,patch
    from v25.harness import common,m1_a4_suite as suite
    root=store.path/'evidence-namespace-controls';root.mkdir(mode=0o700)
    name='a4-sql-observations-before-validation.json';checks=[]
    require(suite._evidence_native_inputs()==suite.SQL_EVIDENCE_NATIVE_PROFILE,'a4_evidence_native_profile')
    before=suite._state();require(before[0]==1000 and before[1:3]==(None,None),'a4_evidence_business_profile')
    def run(label,value,*,error=None,filename=name):
        s=common.EvidenceStore(root/label);saved=suite._state()
        try:receipt=suite.write_sql_evidence(s,filename,value)
        except BaseException as actual:
            require(error is not None and isinstance(actual,error) and s.poisoned,'a4_evidence_error:'+label)
            receipt=None
        else:
            require(error is None and type(receipt) is dict and not s.poisoned,'a4_evidence_receipt:'+label)
            require((s.path/filename).read_bytes()==common.canonical(value)+b'\n' and receipt['sha256']==sha256((s.path/filename).read_bytes()),'a4_evidence_bytes:'+label)
            require(stat.S_IMODE(s.path.lstat().st_mode)==0o700 and stat.S_IMODE((s.path/filename).lstat().st_mode)==0o600,'a4_evidence_mode')
        require(suite._state()==saved,'a4_evidence_restore:'+label)
        checks.append(dict(id=label,error=None if error is None else error.__name__,receipt=receipt));return s,receipt
    stats=dict(loads=0,fallbacks=0,fallback_inputs=[]);g,clone=suite._namespace(stats)
    require({k for k in g if g[k] is not common.__dict__[k]}=={'json','scan_secrets','private_file_excl'},'a4_evidence_three_globals')
    for a,b in ((common.scan_secrets,g['scan_secrets']),(common.private_file_excl,g['private_file_excl']),(common.EvidenceStore.write,clone)):
        require(a is not b and a.__code__ is b.__code__ and a.__defaults__ is b.__defaults__ and a.__kwdefaults__ is b.__kwdefaults__ and a.__closure__ is b.__closure__ and b.__globals__ is g,'a4_evidence_original_code')
    require(g['canonical'] is common.canonical and common.canonical.__globals__ is common.__dict__,'a4_evidence_original_canonical')
    run('shallow',{'value':[1,True,None,-0.0,'Unicode-雪']})
    deep='['*10000+'1'+']'*10000
    for i,n in enumerate(sorted(suite.NAMES)):
        run('deep-'+str(i),{'parameter':deep},filename=n)
        require(suite._LAST_OBSERVATION['original_scan_calls']==2 and suite._LAST_OBSERVATION['fallbacks']==2 and suite._LAST_OBSERVATION['native_profile_verified'],'a4_evidence_full_scan')
    run('first-secret',{'pass'+'word':'synthetic'},error=common.SecretDetected)
    run('second-secret',{'left':'ho'+'st=synthetic','right':'db'+'name=synthetic'},error=common.SecretDetected)
    require(suite._LAST_OBSERVATION['original_scan_calls']==2,'a4_evidence_second_scan')
    run('wrong-name',{},error=suite.BoundaryError,filename='unapproved.json')
    with patch.object(suite,'_evidence_native_inputs',Mock(return_value={'invalid':True})):
        run('native-profile-mutant',{},error=suite.BoundaryError)
    size=len(common.canonical({'safe':1})+b'\n')
    with patch.object(suite,'_file_limit',Mock(return_value=size-1)):
        s,_=run('preopen-file-budget',{'safe':1},error=suite.ResourceError)
    require(not (s.path/name).exists() and suite._LAST_OBSERVATION['original_scan_calls']==1 and suite._LAST_OBSERVATION['fsync_calls']==0,'a4_evidence_preopen')
    s=common.EvidenceStore(root/'exclusive');s.write(name,{'keep':True});raw=(s.path/name).read_bytes()
    try:suite.write_sql_evidence(s,name,{})
    except FileExistsError:pass
    else:raise ContractError('a4_evidence_overwrite')
    require(s.poisoned and (s.path/name).read_bytes()==raw and suite._state()==before,'a4_evidence_exclusive_retained')
    checks.append(dict(id='exclusive-original-retained',error='FileExistsError'))
    forged={};exec(compile('def business(fd):\n global executed\n executed=True\n',suite.__file__,'exec'),forged)
    for label,fn in [('same-suite-filename',forged['business']),('actual-validator',suite.validate_sql_record),('actual-event',types.MethodType(suite.Replay.event,object.__new__(suite.Replay)))]:
        with patch('os.fsync',Mock(side_effect=fn)):run(label,{'safe':1},error=suite.BoundaryError)
        require(suite._LAST_OBSERVATION['unexpected_calls']==1,'a4_evidence_origin')
    require('executed' not in forged,'a4_evidence_business_body')
    with patch('os.fsync',Mock(side_effect=KeyboardInterrupt())):run('late-interrupt',{'safe':1},error=KeyboardInterrupt)
    # Actual unchanged finish/parser/validator. Deep parameter is text, not decoded metadata.
    from types import SimpleNamespace
    from v25.harness.m1_a4_cases import READER_SQL,MUTATIONS,IDENTITY_SQL
    from v25.harness.m1_reference_capabilities import SETS
    users=dict(control='evidence_control',service='evidence_service');text='';calls=[]
    def line(pid,message):return 'P0SQL '+str(pid)+' fixture '+users['service' if pid==102 else 'control']+' '+message+'\n'
    for pid in (101,102,103,104):text+=line(pid,'LOG:  connection authorized: user='+users['service' if pid==102 else 'control']+' database=fixture')
    for pid in (101,102):
        for sql in ['BEGIN',*SETS,IDENTITY_SQL,'COMMIT']:text+=line(pid,'LOG:  statement: '+sql)
    for op,sql in [*READER_SQL.items(),('advance',MUTATIONS[0]),('command_recover',MUTATIONS[1])]:
        pid=102 if op=='advance' else 101
        text+=line(pid,'LOG:  statement: BEGIN')+line(pid,'LOG:  execute <unnamed>: '+sql)+line(pid,"DETAIL:  Parameters: $1 = '"+deep+"'")+line(pid,'LOG:  statement: COMMIT')
        calls.append(dict(id=op,pid=pid,sql=sql,parameters=[deep],optional=False,op='read',bind_error=None))
    s=common.EvidenceStore(root/'actual-finish');s.write('input-log',text.encode(),raw=True)
    w=suite.A4Witness.__new__(suite.A4Witness);w.base=SimpleNamespace(log=s.path/'input-log',offset=0,maintenance={});w.store=s;w.pairs=[[101,102]];w.startup_pids=[103,104];w.calls=calls;w.users=users;w.poisoned_pids=set()
    validator=suite.validate_sql_record;boundaries=[]
    def checked(record):
        require(suite._state()==before and json.loads is suite._ORIG_LOADS,'a4_evidence_validator_window')
        require((s.path/name).exists() and not (s.path/'a4-sql-witness.json').exists(),'a4_evidence_validation_order')
        boundaries.append(True);return validator(record)
    with patch.object(suite,'validate_sql_record',checked):record=w.finish()
    require(boundaries==[True] and suite._state()==before and (s.path/name).read_bytes()==(s.path/'a4-sql-witness.json').read_bytes(),'a4_evidence_finish_return')
    require(record['calls']==calls and all(c['parameters']==[deep] for c in record['calls']),'a4_evidence_finish_lossless')
    checks.append(dict(id='actual-finish-two-writes-validator-outside',synthetic=True,historical_calls_reconstructed=False))
    result=dict(status='PASS_NO_PG_EVIDENCE_NAMESPACE',checks=checks,native_profile=suite.SQL_EVIDENCE_NATIVE_PROFILE,resources=suite.SQL_EVIDENCE_RESOURCES,original_code_not_function_objects=True,exact_three_globals=True,receipt_api_preserved=True,business_profile_unchanged=True,actual_finish=True,no_connection_constructed=True,pg_executed=False,a4_acceptance=False,formal_detector_substitution=False)
    store.write('evidence-namespace-controls.json',result);return result


def sql_call_projection_controls(store):
    """E12 actual projection/event/validator; synthetic IO, never a fixture."""
    from types import SimpleNamespace
    from v25.harness import m1_a4_suite as suite
    from v25.harness.common import ContractError
    from v25.harness.m1_a4_cases import READERS,READER_SQL,MUTATIONS,NUMERIC_SQL,IDENTITY_SQL,PGNUM
    from v25.harness.m1_reference_capabilities import SETS
    checks=[]
    def rejected(label,operation,reason):
        try:operation()
        except ContractError as error:require(str(error)==reason,'a4_projection_control_reason:'+label)
        else:raise ContractError('a4_projection_mutant_accepted:'+label)
        checks.append(dict(id=label,rejected=reason))
    class ScalarAudit:
        def __init__(self):self.queries=[]
        def query(self,sql,args):self.queries.append((sql,args));return [(None if args[0] is None else str(args[0]),)]
    spec=next(s for s in case_plan()['cases'] if s['id']=='A4-PROTOCOL-DRIVER_CHANNEL_CLOSED')
    req=suite.resolve(spec['requests'][0],dict(effect='00000000-0000-0000-0000-000000000001'));req['id']=spec['id']+':0'
    audit=ScalarAudit();require(suite.call_projection(req,audit,{}) is None and not audit.queries,'a4_projection_prebegin_zero')
    checks.append(dict(id='frozen-channel-closed-zero-sql',scalar_queries=0))
    for label,path,value in [('wrong-id',('id',),'other'),('wrong-role',('role',),'service'),
            ('wrong-rpc-action',('rpc','action'),'raw'),('wrong-rpc-op',('rpc','op'),'recover'),
            ('wrong-reader',('rpc','reader'),'host_request'),('wrong-args',('rpc','args'),{}),
            ('wrong-argument-type',('rpc','args','effect'),7)]:
        bad=deepcopy(req);parent=bad
        for k in path[:-1]:parent=parent[k]
        parent[path[-1]]=value;a=ScalarAudit()
        rejected(label,lambda:suite.call_projection(bad,a,{}),'a4_sql_prebegin_channel_binding')
        require(not a.queries,'a4_projection_binding_before_scalar')
    for label,changes in [('wrong-action',dict(action='rpc')),('other-fault',dict(fault='driver_error'))]:
        other=dict(req,**changes);a=ScalarAudit();call=suite.call_projection(other,a,{})
        require(call is not None and len(a.queries)==1 and call['optional']==(other['action']=='fault'),'a4_projection_other_preserved')
        checks.append(dict(id=label,retained_sql_call=True,optional=call['optional']))
    def replay(request,call,*,boundary=False):
        p=suite.Replay.__new__(suite.Replay);p.current=request;p.current_call=call;p.current_spec=dict(executor='clock' if boundary else 'protocol')
        p.current_parent=spec['id'];p.held=[];p.results=[];p.counter=0;p.expected={};p.next_request=lambda:None
        p.witness=SimpleNamespace(calls=[],poisoned_pids=set());p.audit=SimpleNamespace(activity=lambda pids:[])
        p.audit_rows=[dict(event='io-boundary-rejected',id=request['id'],rows=[dict(state='idle',xact_start=None)])] if boundary else []
        return p
    inner=dict(driver=[9,73,23,'Error',False,0],fake_io=0,idle=dict(reason='db_poisoned',sqlstate=None),result=dict(error=dict(reason='db_driver_unknown',sqlstate=None)))
    event=dict(event='result',id=req['id'],output=dict(close_after=True,idle=dict(reason='db_poisoned',sqlstate=None),output=inner,pids=[201,202]))
    p=replay(req,None);p.event(deepcopy(event));require(p.counter==1 and not p.witness.calls and p.witness.poisoned_pids=={201,202},'a4_projection_event_zero')
    p.event(dict(event='closed',id=req['id'],output=dict(close_error=dict(reason='db_driver_close',sqlstate=None),pids=[201,202])))
    checks.append(dict(id='real-Replay-result-and-close-zero-ledger',original_raw_shape=True,driver=inner['driver'],fake_io=0))
    for label,path,value,reason in [('fake-io',('output','output','fake_io'),1,'a4_fault_external_io'),
            ('missing-io',('output','output','fake_io'),None,'a4_fault_missing_io_trace'),
            ('poison',('output','output','idle'),{},'a4_fault_poison_not_proven'),
            ('event-id',('id',),'wrong','a4_result_binding')]:
        bad=deepcopy(event);parent=bad
        for k in path[:-1]:parent=parent[k]
        parent[path[-1]]=value
        rejected('Replay-'+label,lambda:replay(req,None).event(bad),reason)
    other=dict(req,fault='driver_error');call=suite.call_projection(other,ScalarAudit(),{});p=replay(other,call);p.event(deepcopy(event))
    require(len(p.witness.calls)==1 and p.witness.calls[0]['optional'],'a4_projection_other_fault_ledger')
    checks.append(dict(id='real-Replay-other-fault-one-optional'))
    boundary=dict(action='clock',id='boundary',effect=req['rpc']['args']['effect'],boundary_nonidle=True)
    call=suite.call_projection(boundary,ScalarAudit(),{});p=replay(boundary,call,boundary=True)
    out=dict(boundary_rejected=True,fake_io=0,cleanup_error=None,restored_driver=[0,73])
    p.event(dict(event='result',id='boundary',output=dict(idle=dict(reason='db_poisoned'),pids=[201,202],output=out)))
    require(len(p.witness.calls)==2 and not p.witness.calls[0]['optional'] and p.witness.calls[1]['optional'],'a4_projection_boundary_ledger')
    checks.append(dict(id='real-Replay-boundary-begin-two-ledger'))
    # A complete tiny SQL ledger exercises the original eleven-core rules.
    users=dict(control='projection_control',service='projection_service');statements=[];calls=[]
    def statement(pid,sql,parameters=None,executed=True):return dict(pid=pid,login=users['control' if pid==201 else 'service'],sql=sql,parameters=parameters,executed=executed)
    for pid in (201,202):statements.extend(statement(pid,sql) for sql in ['BEGIN',*SETS,IDENTITY_SQL,'COMMIT'])
    def transaction(id_,op,sql,*,pid=201,parameters=None,bind_error=None,executed=True):
        statements.extend([statement(pid,'BEGIN'),statement(pid,sql,parameters,executed),statement(pid,'COMMIT')])
        calls.append(dict(id=id_,op=op,role='control' if pid==201 else 'service',pid=pid,sql=sql,parameters=parameters,bind_error=bind_error,optional=False,parse_rejection=None))
    for name in READERS:transaction(name,'read',READER_SQL[name],parameters=['synthetic'])
    transaction('advance','claim',MUTATIONS[0],pid=202,parameters=['synthetic'])
    transaction('recover','recover',MUTATIONS[1],parameters=['synthetic'])
    frozen=next(c for c in suite.iter_numeric(ROOT/PGNUM['path']) if c['id']=='SOURCE-invalid-utf8')
    require(frozen['source']['hex']=='22ff22' and frozen['pg']['status']=='rejected' and frozen['pg']['sqlstate']=='22021','a4_projection_frozen_utf8')
    numeric=suite.call_projection(dict(action='rpc',op='numeric',id='A4-PGNUM:'+frozen['id'],source_hex=frozen['source']['hex']),ScalarAudit(),frozen)
    transaction(numeric['id'],'numeric',NUMERIC_SQL,bind_error=numeric['bind_error'],executed=False)
    record=dict(pairs=[[201,202]],connections=[dict(pid=201),dict(pid=202)],statements=statements,calls=calls,users=users,startup_pids=[],poisoned_pids=[])
    require(suite.validate_sql_record(record),'a4_projection_complete_record')
    checks.append(dict(id='full-synthetic-eleven-core-and-frozen-22021',source_hex_sha256=frozen['source']['sha256']))
    ci=len(calls)-1;si=len(statements)-2
    first_query=next(i for i,row in enumerate(statements) if row['sql'] in READER_SQL.values())
    for label,key,value in [('utf8-id','id','A4-PGNUM:other'),('utf8-op','op','read'),('utf8-role','role','service'),('utf8-state','bind_error','22022')]:
        bad=deepcopy(record);bad['calls'][ci][key]=value
        rejected(label,lambda:suite.validate_sql_record(bad),'a4_sql_unwitnessed_parameters')
    for label,key,value in [('utf8-executed','executed',True),('utf8-row-parameters','parameters',['changed'])]:
        bad=deepcopy(record);bad['statements'][si][key]=value
        rejected(label,lambda:suite.validate_sql_record(bad),'a4_sql_unwitnessed_parameters')
    bad=deepcopy(record);bad['calls'][ci]['parameters']=['changed']
    rejected('utf8-call-parameters',lambda:suite.validate_sql_record(bad),'a4_sql_parameter_values')
    bad=deepcopy(record);bad['calls'][ci]['parse_rejection']={}
    rejected('utf8-parse-not-bind',lambda:suite.validate_sql_record(bad),'a4_sql_limit_parse_route')
    bad=deepcopy(record);bad['statements'][si]['parse_error']=dict(phase='function_lookup')
    rejected('utf8-row-parse-phase',lambda:suite.validate_sql_record(bad),'a4_sql_unwitnessed_parameters')
    bad=deepcopy(record);bad['calls'][ci]['sql']=bad['statements'][si]['sql']=READER_SQL['host_effect']
    rejected('utf8-wrong-template',lambda:suite.validate_sql_record(bad),'a4_sql_unwitnessed_parameters')
    bad=deepcopy(record);bad['calls'][ci]['pid']=202
    rejected('utf8-wrong-pid',lambda:suite.validate_sql_record(bad),'a4_sql_call_count')
    for code in ('22P02','22003','22007','22008','22023','22P05'):
        good=deepcopy(record);good['calls'][ci]['id']='legacy-'+code;good['calls'][ci]['bind_error']=code
        require(suite.validate_sql_record(good),'a4_projection_legacy_code')
        checks.append(dict(id='original-code-'+code,preserved=True))
    bad=deepcopy(record);bad['statements'].extend([statement(201,'BEGIN'),statement(201,'ROLLBACK')])
    rejected('extra-BEGIN',lambda:suite.validate_sql_record(bad),'a4_sql_call_count')
    bad=deepcopy(record);del bad['statements'][si-1]
    rejected('missing-BEGIN',lambda:suite.validate_sql_record(bad),'a4_sql_transaction_sequence')
    bad=deepcopy(record);del bad['calls'][ci]
    rejected('missing-ledger',lambda:suite.validate_sql_record(bad),'a4_sql_call_count')
    bad=deepcopy(record);bad['calls'].append(dict(calls[ci],id='extra'))
    rejected('extra-ledger',lambda:suite.validate_sql_record(bad),'a4_sql_call_count')
    bad=deepcopy(record);bad['statements'][first_query]['parameters']=None
    rejected('missing-parameters',lambda:suite.validate_sql_record(bad),'a4_sql_parameter_values')
    bad=deepcopy(record);bad['statements'][first_query]['parameters']=['changed']
    rejected('wrong-parameters',lambda:suite.validate_sql_record(bad),'a4_sql_parameter_values')
    result=dict(status='PASS_NO_PG_SQL_CALL_PROJECTION',checks=checks,checks_count=len(checks),actual_projection_event_validator=True,original_fault_comparison_retained=True,
        strict_ledger_counts_retained=True,legacy_bind_codes_retained=True,fixture_started=False,pg_executed=False,formal_detector_substitution=False,a4_acceptance=False)
    store.write('sql-call-projection-controls.json',result);return result


def install_source_controls(store):
    """E13 synthetic independent inputs and actual ROOT checks; no PG qualification."""
    import inspect
    import stat
    from types import SimpleNamespace
    from unittest.mock import patch
    from v25.harness import common,m1_a4_suite as suite
    from v25.harness.common import EvidenceStore,SecretDetected,canonical
    from v25.harness.m1_pgnum_gate import TOKENS,FIELDS
    from v25.harness.m1_pgnum_reference import exact_text,descriptor_span
    rows=[];results=[];checks=[]
    for index,token in enumerate(TOKENS):
        # Explicit synthetic raw sources; never reconstructed from old PG replies.
        p=exact_text(b'{"x":'+token.encode()+',"unicode":"雪"}'.encode())
        digest=sha256(p);manifest=b'{"synthetic-token":'+token.encode()+b'}'
        identity=dict(identity='synthetic.e13',version=str(index),manifest_digest=sha256(manifest),artifact_digest='2'*64,adapter_digest='3'*64)
        rows.append(dict(token=token,run='synthetic-run-'+str(index),manifest_hex=manifest.hex(),I=identity,P_hex=p.hex(),D_pin=digest))
        wire=b'\x01{"items": [{"descriptor": '+p+b', "descriptor_digest": "'+digest.encode()+b'"}]}'
        results.append(dict(index=index,reader='host_run_pins',output=dict(wire_hex=wire.hex(),python_hex=canonical(json.loads(wire[1:])).hex())))
        installs=canonical(dict(items=[identity]))
        results.append(dict(index=index,reader='host_scope_installs',output=dict(wire_hex=(b'\x01'+installs).hex(),python_hex=installs.hex())))
    checked=suite.check_install_sources(rows,results)
    require(len(checked)==8 and [x['token'] for x in rows]==list(TOKENS),'a4_install_control_positive')
    for index,item in enumerate(checked):
        wire=bytes.fromhex(results[2*index]['output']['wire_hex']);span=descriptor_span(wire)
        require(item['I']==rows[index]['I'] and item['D']==rows[index]['D_pin'] and item['P_sha256']==sha256(bytes.fromhex(rows[index]['P_hex'])) and
            item['absolute_span']==list(span) and item['N_span']==[span[0]-1,span[1]-1] and wire[span[0]:span[1]].hex()==rows[index]['P_hex'] and
            item['A']=='NOT_GRANTED_B3_REQUIRED','a4_install_control_original_rules')
        checks.append(dict(id='synthetic-token-'+str(index),token=TOKENS[index],original_six=index<6,raw_bytes_span_i_digest_checked=True))
    spec=next(s for s in case_plan()['cases'] if s['executor']=='pgnum_sources' and s['variant']=='READER_APPROVAL_INDEPENDENT_A_NO_P_TO_A')
    document=dict(cases=[spec],required_ids=[spec['id']])
    def receipts(rs,outputs):
        replay=SimpleNamespace(results=[],numeric_seen=['synthetic-e13']*24672,source_results=outputs,install_rows=rs)
        return suite.responsibility_receipts(document,replay,None,[],[])
    require(len(receipts(rows,results))==1,'a4_install_control_responsibility')
    checks.append(dict(id='real-responsibility-branch-synthetic-inputs',formal_receipts=False))
    def rejected(label,action):
        try:action()
        except (ContractError,StopIteration,KeyError,ValueError,TypeError) as error:
            checks.append(dict(id=label,rejected=str(error) if isinstance(error,ContractError) else type(error).__name__))
        else:raise ContractError('a4_install_control_mutant_accepted:'+label)
    mutants=[]
    def add(label,rs,outputs):mutants.append((label,rs,outputs))
    add('old-six-only',deepcopy(rows[:6]),deepcopy(results[:12]))
    add('drop-row',deepcopy(rows[:-1]),deepcopy(results))
    add('extra-row',deepcopy(rows+[rows[-1]]),deepcopy(results))
    bad=deepcopy(rows);bad[0],bad[1]=bad[1],bad[0];add('reordered-rows',bad,deepcopy(results))
    bad=deepcopy(rows);bad[-1]=deepcopy(bad[0]);add('duplicate-row',bad,deepcopy(results))
    bad=deepcopy(rows);bad[6]['token']='1.23';add('scale-token-substitution',bad,deepcopy(results))
    bad=deepcopy(rows);bad[7]['token']='0.12345678901234568';add('precision-token-substitution',bad,deepcopy(results))
    bad=deepcopy(rows);bad[0]['token']=True;add('token-type',bad,deepcopy(results))
    add('drop-result',deepcopy(rows),deepcopy(results[:-1]))
    add('extra-result',deepcopy(rows),deepcopy(results+[results[0]]))
    bad=deepcopy(results);bad[0],bad[1]=bad[1],bad[0];add('reordered-results',deepcopy(rows),bad)
    bad=deepcopy(results);bad[1]=deepcopy(bad[0]);add('duplicate-pair',deepcopy(rows),bad)
    for label,value in [('bool-index',False),('string-index','0'),('negative-index',-1),('extra-index',8),('wrong-index',1)]:
        bad=deepcopy(results);bad[0]['index']=value;add(label,deepcopy(rows),bad)
    bad=deepcopy(results);bad[0]['reader']='host_effect';add('wrong-reader',deepcopy(rows),bad)
    bad=deepcopy(results);bad[0]['output']=[];add('output-type',deepcopy(rows),bad)
    bad=deepcopy(results);bad[0]['output']['wire_hex']=False;add('wire-type',deepcopy(rows),bad)
    bad=deepcopy(rows);bad[0]=deepcopy(results[0]);add('response-used-as-source-row',bad,deepcopy(results))
    bad=deepcopy(rows);del bad[0]['P_hex'];add('missing-independent-P',bad,deepcopy(results))
    bad=deepcopy(rows);bad[0]['P_hex']+=(b' ').hex();add('independent-P-full-bytes',bad,deepcopy(results))
    bad=deepcopy(rows);bad[0]['D_pin']='0'*64;add('source-pin-digest',bad,deepcopy(results))
    for field in FIELDS:
        bad=deepcopy(rows);bad[0]['I'][field]='changed-'+bad[0]['I'][field];add('I-'+field,bad,deepcopy(results))
    bad=deepcopy(rows);bad[0]['I']['extra']='not-an-I-field';add('extra-I-field',bad,deepcopy(results))
    bad=deepcopy(rows);bad[0]['I']['identity']=False;add('I-value-type',bad,deepcopy(results))
    bad=deepcopy(results);wire=bytearray(bytes.fromhex(bad[0]['output']['wire_hex']));start,end=descriptor_span(wire);wire[start+1]^=1
    bad[0]['output']['wire_hex']=bytes(wire).hex();add('wire-descriptor-bytes',deepcopy(rows),bad)
    bad=deepcopy(results);bad[0]['output']['wire_hex']='00'+bad[0]['output']['wire_hex'][2:];add('jsonb-version',deepcopy(rows),bad)
    bad=deepcopy(results);pins=json.loads(bytes.fromhex(bad[0]['output']['python_hex']));pins['items'][0]['descriptor_digest']='0'*64
    bad[0]['output']['python_hex']=canonical(pins).hex();add('returned-pin-digest',deepcopy(rows),bad)
    for label,rs,outputs in mutants:
        rejected('checker-'+label,lambda rs=rs,outputs=outputs:suite.check_install_sources(rs,outputs))
        rejected('responsibility-'+label,lambda rs=rs,outputs=outputs:receipts(rs,outputs))
    rejected('tuple-rows',lambda:suite.check_install_sources(tuple(rows),results))
    rejected('tuple-results',lambda:suite.check_install_sources(rows,tuple(results)))
    # Execute the exact two ROOT run_pg statements at the source-input seam.
    # Fixture/driver setup is not invoked; inputs and audit IO are synthetic.
    tree=ast.parse(inspect.getsource(suite.run_pg))
    block=next(n for n in ast.walk(tree) if isinstance(n,ast.With))
    statements=block.body
    position=next(i for i,n in enumerate(statements) if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and n.value.args and isinstance(n.value.args[0],ast.Constant) and n.value.args[0].value=='a4-install-source-inputs-before-validation.json')
    hook=ast.Module(body=statements[position:position+2],type_ignores=[])
    require(len(hook.body)==2 and isinstance(hook.body[1],ast.Assign) and isinstance(hook.body[1].value,ast.Call) and
        isinstance(hook.body[1].value.func,ast.Name) and hook.body[1].value.func.id=='check_install_sources','a4_install_control_hook_order')
    hook_code=compile(hook,str(ROOT/'v25/harness/m1_a4_suite.py'),'exec')
    root=store.path/'install-source-controls';root.mkdir(mode=0o700);name='a4-install-source-inputs-before-validation.json'
    def execute(target,rs,outputs,allow_validator=True):
        payload=dict(install_rows=rs,source_results=outputs);calls=[]
        def validate(a,b):
            require(allow_validator and a is rs and b is outputs and (target.path/name).read_bytes()==canonical(payload)+b'\n','a4_install_control_hook_native_order')
            calls.append(True);return suite.check_install_sources(a,b)
        g=dict(store=target,replay=SimpleNamespace(install_rows=rs,source_results=outputs),dict=dict,check_install_sources=validate)
        exec(hook_code,g);return calls,g.get('sources')
    good=EvidenceStore(root/'good');calls,observed=execute(good,rows,results)
    require(calls==[True] and observed==checked and stat.S_IMODE(good.path.stat().st_mode)==0o700 and
        stat.S_IMODE((good.path/name).stat().st_mode)==0o600,'a4_install_control_hook_success')
    checks.append(dict(id='real-hook-first-write-native-inputs-before-check',original_bytes=True,mode0700_0600=True))
    snapshot=(good.path/name).read_bytes()
    try:execute(good,rows,results,False)
    except FileExistsError:pass
    else:raise ContractError('a4_install_control_hook_overwrite')
    require(good.poisoned and (good.path/name).read_bytes()==snapshot,'a4_install_control_hook_exclusive_poison')
    checks.append(dict(id='real-hook-O_EXCL-poison-old-bytes-retained'))
    invalid=EvidenceStore(root/'invalid');bad=deepcopy(rows[:-1])
    rejected('real-hook-captures-invalid-before-reject',lambda:execute(invalid,bad,results))
    require((invalid.path/name).read_bytes()==canonical(dict(install_rows=bad,source_results=results))+b'\n','a4_install_control_hook_failed_capture')
    secret=EvidenceStore(root/'secret');bad=deepcopy(rows);bad[0]['synthetic_secret']=dict([('pass'+'word','synthetic-e13-control')])
    try:execute(secret,bad,results,False)
    except SecretDetected:pass
    else:raise ContractError('a4_install_control_hook_secret')
    require(secret.poisoned and not (secret.path/name).exists(),'a4_install_control_hook_secret_poison')
    checks.append(dict(id='real-hook-original-scanner-secret-before-validator'))
    failed=EvidenceStore(root/'fsync-failure')
    with patch.object(common.os,'fsync',side_effect=OSError('synthetic-e13-fsync')):
        try:execute(failed,rows,results,False)
        except OSError:pass
        else:raise ContractError('a4_install_control_hook_fsync')
    require(failed.poisoned and (failed.path/name).read_bytes()==canonical(dict(install_rows=rows,source_results=results))+b'\n','a4_install_control_hook_fsync_poison')
    checks.append(dict(id='real-hook-write-failure-poison-no-validator'))
    result=dict(status='PASS_SYNTHETIC_INSTALL_SOURCE_CONTROLS_ONLY',checks=checks,checks_count=len(checks),tokens=list(TOKENS),original_six_and_scale_precision_all_covered=True,
        exact_ordered_pairs=[dict(index=i,reader=r) for i in range(8) for r in ('host_run_pins','host_scope_installs')],actual_root_checker_and_responsibility=True,
        hook_exact_root_ast_statements=True,full_run_pg_not_invoked=True,synthetic_sources_not_historical_capture=True,old_actual_install_rows_reconstructed=False,
        native_dict_shape_is_not_cryptographic_provenance=True,source_origin_is_trusted_setup_and_direct_run_hook=True,pg_executed=False,fixture_started=False,formal_detector_substitution=False,a4_acceptance=False)
    store.write('install-source-controls.json',result);return result
