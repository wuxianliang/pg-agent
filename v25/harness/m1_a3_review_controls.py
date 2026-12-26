"""A3-only review controls; no shared A1/A2 hook changes."""
import json
import os
from pathlib import Path
import shutil
import sys
from v25.harness.common import canonical,sha256,ContractError,private_file_excl
from v25.harness.m1_a1_identity import require
from v25.harness.m1_a3_contracts import check,QUERY_EFFECTS,QUERY_RUNS
from v25.harness.m1_a3_sources import provenance
ROOT=Path(__file__).resolve().parents[2]

def identity(path):
    raw=path.read_bytes();return dict(size=len(raw),sha256=sha256(raw))

def regeneration_controls(builder):
    results=[];expected=(ROOT/'v25/tests/fixtures/m1_a3_cases.json').read_bytes()
    for seed in (0,1):
        path=builder.store.path/('regenerated-seed-'+str(seed)+'.json')
        builder.fixture_seed=seed
        try: builder.command('regenerate-fixture-seed-'+str(seed),[sys.executable,'-s',ROOT/'v25/harness/m1_a3_regenerate.py','--output',path])
        finally: builder.fixture_seed=None
        actual=path.read_bytes();require(actual==expected,'a3_regeneration_drift');builder.bind_input(path)
        results.append(dict(seed=seed,**identity(path)))
    builder.store.write('regeneration-controls.json',dict(status='PASS',runs=results,independent_inputs='v6 plus separate reader inputs and explicit index event/case order; no approved full fixture read by generator'))
    builder.store.write('host-source-provenance.json',provenance())

def response_drift_controls(builder,paths):
    results=[];directory=builder.store.path/'response-drift';directory.mkdir(mode=0o700)
    for path in paths:
        target=directory/path.name
        fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'wb') as output,path.open('rb') as source:
            shutil.copyfileobj(source,output);output.flush();os.fsync(output.fileno())
        before=identity(target);require(before==identity(path),'a3_drift_copy_identity')
        bound=builder.bind_input(target)
        with target.open('ab') as output: output.write(b' ');output.flush();os.fsync(output.fileno())
        try: builder.assert_stable()
        except ContractError as error: require(str(error)=='a3_replay_input_drift','a3_drift_wrong_reason')
        else: raise ContractError('a3_response_drift_accepted')
        require(builder.extra_inputs.pop() is bound,'a3_drift_binding_order')
        require(identity(path)==before,'a3_original_response_modified')
        results.append(dict(original=str(path),private_mutated_copy=str(target),before=before,after=identity(target),reason='a3_replay_input_drift'))
    builder.store.write('response-drift-controls.json',dict(status='PASS',cases=results))

def lock_pairs(builder):
    results=[]
    for tamper in (None,'digest','whitespace','false'):
        label='rust-holder-python-contender' if tamper is None else 'rust-holder-tamper-'+tamper
        directory=builder.store.path/('rust-holder' if tamper is None else 'rust-holder-'+tamper)
        intent=builder.store.path/'commands'/(label+'-intent.json')
        argv=[sys.executable,'-s',ROOT/'v25/harness/m1_a3_locks.py','--driver',builder.journal_driver['path'],'--evidence-dir',directory,'--inherited-guard-intent',intent]
        if tamper: argv.extend(['--gate-tamper',tamper])
        raw=builder.command(label,argv,expected=1 if tamper else 0,diagnostic='a3_holder_bytes_changed' if tamper else None)
        observed=json.loads(raw)
        require(observed.get('reason')=='a3_holder_bytes_changed' if tamper else observed['status']=='PASS_LOCK_PAIR','a3_lock_control_result')
        results.append(dict(label=label,expected_exit=1 if tamper else 0,status=observed['status'],reason=observed.get('reason')))
    builder.store.write('lock-controls.json',dict(status='PASS',cases=results))

def host_required_mutation(builder,document):
    store=builder.store;directory=store.path/'required-mutant';directory.mkdir(mode=0o700)
    crate=directory/'workspace';shutil.copytree(builder.crate,crate)
    for path in (crate,*crate.rglob('*')): path.chmod(0o700 if path.is_dir() else 0o600)
    journal=crate/'crates/pump/src/journal.rs';baseline=journal.read_bytes();needle=b'&& required.iter().all(|k| value.member(k).is_some())'
    require(baseline.count(needle)==1,'a3_required_mutation_site')
    journal.write_bytes(baseline.replace(needle,b'&& true'))
    builder.validate_workspace(crate,builder.recipe)
    def snapshot(): return [dict(path=str(p.relative_to(crate)),**identity(p)) for p in sorted(crate.rglob('*')) if p.is_file()]
    before=snapshot()
    spec=next(s for s in document['cases'] if s['id']=='HOST-MISSING:0:claim')
    path=directory/'journal.jsonl';private_file_excl(path,bytes.fromhex(spec['source_hex']))
    request=dict(id=spec['id'],path=str(path),query_effects=QUERY_EFFECTS,query_runs=QUERY_RUNS,appends=spec['appends'],faults=[])
    requests=directory/'requests.jsonl';response=directory/'responses.jsonl';private_file_excl(requests,canonical(request)+b'\n');builder.bind_input(requests)
    builder.cargo('required-check-mutant-build',crate,['test','-p','pg-agent-pump','--test','a3_journal_driver','--no-default-features','--features','gate-fake','--locked','--offline','--no-run'],target='required-mutant-target')
    drivers=[p for p in (builder.work/'required-mutant-target/debug/deps').glob('a3_journal_driver-*') if p.is_file() and p.stat().st_mode & 0o111]
    require(len(drivers)==1,'a3_mutant_driver_set')
    builder.mutation_driver=dict(path=str(drivers[0]),**identity(drivers[0]))
    builder.artifact_modes()
    builder.a3_files=(requests,response)
    try: builder.command('required-check-mutant-replay',[drivers[0],'--exact','replay','--nocapture'],target='required-mutant-target')
    finally: builder.a3_files=None
    builder.bind_input(response);output=json.loads(response.read_bytes())['output']
    require(output['open'] is None and 'hex' in output['appends'][0],'a3_required_mutant_not_exercised')
    try: check(spec,request,output)
    except ContractError as error: require(str(error)=='a3_append_fault','a3_required_mutant_wrong_reason')
    else: raise ContractError('a3_required_mutant_accepted')
    require(before==snapshot(),'a3_mutant_build_input_drift')
    store.write('required-mutant/result.json',dict(status='PASS_DETECTED_REAL_MUTANT',reason='a3_append_fault',baseline_journal_sha256=sha256(baseline),mutant_inputs_before=before,mutant_inputs_after=snapshot(),request=identity(requests),response=identity(response)))
