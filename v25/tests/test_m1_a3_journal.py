"""Independent A3 entry. Complete journal cases plus the unchanged full A2 corpus.

No PG/provider. Fresh isolated Cargo home/target, offline guarded commands.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from v24.host.journal import HostJournal
from v25.harness.common import EvidenceStore, Unverified, ContractError, canonical, sha256, private_file_excl, scan_secrets
from v25.harness.m1_a1_identity import require
from v25.harness.m1_a2_identity import validate_workspace as validate_a2
from v25.harness.m1_a2_contracts import prepare as prepare_a2, compare as compare_a2
from v25.harness.m1_a3_identity import A3Inputs, validate_workspace
from v25.harness.m1_a3_build import A3Build, stable_reason
from v25.harness.m1_a3_contracts import prepare, compare, append, python_existing, QUERY_EFFECTS, QUERY_RUNS

A2_REQUEST=(116453488,'c9509a4f37cdd898c67767ee1883a9aa09bbd3acb47b9cab90691b5568e9d47e')
A2_RESPONSE=(159603235,'9dc30a85817e1894e04826ec2ea2f9abfd2604efd14f3c2a04de9d3ede69df6b')
A2_CASES=(57355177,'c052c969cf28daec7c659071d83d2e908b76a2865b76b4084a7538ac9d286511')
A2_EXPECTED='c5678cef34e7f7094db48014f15d75efae0558855af6c720026dee23295d7849'

def file_identity(path):
    raw=path.read_bytes();return dict(size=len(raw),sha256=sha256(raw))
def verify_a2_inputs(cases,request,store):
    require(len(cases.expected)==224813,'a3_a2_case_count')
    require(tuple(file_identity(request).values())==A2_REQUEST,'a3_a2_request_identity')
    require(tuple(file_identity(store.path/'case-set.json').values())==A2_CASES,'a3_a2_case_identity')
    require(sha256(canonical(cases.expected))==A2_EXPECTED,'a3_a2_expectation_identity')
    store.write('a2-regression-inputs.json',dict(cases=224813,requests=file_identity(request),case_set=file_identity(store.path/'case-set.json'),expected_sha256=A2_EXPECTED))

def closure_controls(builder):
    root=builder.store.path/'closure-controls';shutil.copytree(builder.crate,root)
    for path in (root,*root.rglob('*')): path.chmod(0o700 if path.is_dir() else 0o600)
    validate_workspace(root,builder.recipe)
    results=['a3-exact-positive']
    def reject(name,reason,call):
        try: call()
        except ContractError as error: require(str(error)==reason,'a3_closure_wrong_reason')
        else: raise AssertionError('closure accepted mutation')
        results.append(name)
    reject('a2-remains-exact','a2_workspace_file_set',lambda:validate_a2(root,builder.recipe))
    extra=root/'crates/pump/src/extra.rs';private_file_excl(extra,b'// undeclared\n')
    reject('undeclared-file','a3_workspace_file_set',lambda:validate_workspace(root,builder.recipe));extra.unlink()
    extra.symlink_to(root/'crates/pump/src/lib.rs')
    reject('symlink-file','a3_workspace_symlink',lambda:validate_workspace(root,builder.recipe));extra.unlink()
    required=root/'crates/pump/src/journal.rs';required.unlink()
    reject('missing-file','a3_workspace_file_set',lambda:validate_workspace(root,builder.recipe))
    reject('inherited-freeze','a3_a1_freeze_forbidden',builder.freeze)
    reject('inherited-verify','a3_a1_verify_forbidden',builder.verify)
    reject('inherited-verify-a2','a3_a2_verify_forbidden',builder.verify_a2)
    builder.store.write('closure-controls.json',dict(status='PASS',cases=results))

def comparator_controls(document,requests,response,store):
    rows=[json.loads(line) for line in response.read_bytes().splitlines()];results=[]
    for name,changed,wanted in [('missing',rows[:-1],'a3_response_missing_or_order'),('duplicate',rows+[rows[0]],'a3_response_duplicate'),('unknown',rows+[dict(id='unknown',output={})],'a3_response_unknown')]:
        path=store.path/'detectors'/name;store.write('detectors/'+name,b''.join(canonical(r)+b'\n' for r in changed),raw=True)
        try: compare(document,requests,path)
        except ContractError as error: require(str(error)==wanted,'a3_comparator_wrong_reason')
        else: raise AssertionError('comparator accepted wrong case set')
        results.append(dict(id=name,reason=wanted))
    # Mutate actual load/write/fault/index evidence; each must be detected.
    from copy import deepcopy
    from v25.harness.m1_a3_contracts import check
    changes=[('reader-bytes','V1-EVENT-command_committed',lambda o:o.update(retained_hex='00')),
        ('reader-class','V1-VERSION-2',lambda o:o.update(open=dict(error='JournalCorrupt',reason='journal_corrupt'))),
        ('index-order','INDEX:1',lambda o:o['after']['prepared'].append([1])),
        ('failed-write-advance','FAULT:append-write',lambda o:o['after'].update(sequence=999)),
        ('poison-next-io','FAULT:append-write',lambda o:o.update(poison_probe_after=o['poison_probe_after']+1)),
        ('missing-parent-sync','OPEN:existing-empty',lambda o:o.update(trace=[t for t in o['trace'] if t['operation']!='parent_fsync'])),
        ('different-lock-fd','OPEN:existing-empty',lambda o:next(t for t in o['trace'] if t['operation']=='flock').update(fd=-50))]
    by_id={r['id']:r for r in rows};specs={s['id']:s for s in document['cases']};reqs={r['id']:r for r in requests}
    def wrong_tail(output):
        tail=bytearray.fromhex(output['retained_hex']);tail[len(bytes.fromhex(specs['FAULT:append-append_fsync']['source_hex']))+1]^=1
        output['retained_hex']=tail.hex()
        for key in ('poison_file_before','poison_file_after'): output[key]['bytes_hex']=tail.hex()
    def after_failure(output):
        trace=output['trace'];index=next(i for i,t in enumerate(trace) if t['operation']=='write')
        trace.insert(index+1,dict(operation='read_back',occurrence=1,action='normal',fd=trace[index]['fd'],performed=True,injected=False,return_observed=True,success=True))
    reasons=['a3_reader_bytes','a3_reader_class','a3_reader_snapshot','a3_failed_append_advanced','a3_poison_new_io','a3_missing_io:parent_fsync','a3_different_fd_lock']
    changes=[(*row,reason) for row,reason in zip(changes,reasons,strict=True)]
    changes += [('missing-write-fault','FAULT:append-write',lambda o:o.update(trace=[t for t in o['trace'] if t['operation']!='write']),'a3_fault_not_reached'),
        ('missing-second-write','FAULT:write-partial-error',lambda o:o.update(trace=[t for t in o['trace'] if not(t['operation']=='write' and t['occurrence']==2)]),'a3_fault_not_reached'),
        ('fault-flags','FAULT:append-write',lambda o:next(t for t in o['trace'] if t['operation']=='write').update(performed=True),'a3_fault_flags'),
        ('fault-action','FAULT:append-write',lambda o:next(t for t in o['trace'] if t['operation']=='write').update(action='normal'),'a3_fault_action'),
        ('live-lock','INDEX:1',lambda o:o.update(live_lock_reacquired=False),'a3_live_lock_not_released'),
        ('poison-file','FAULT:append-write',lambda o:o['poison_file_after'].update(size=999),'a3_poison_file_changed'),
        ('fault-occurrence','FAULT:append-write',lambda o:next(t for t in o['trace'] if t['operation']=='write').update(occurrence=2),'a3_fault_not_reached'),
        ('post-failure-business-io','FAULT:append-write',after_failure,'a3_business_io_after_failure'),
        ('exact-tail','FAULT:append-append_fsync',wrong_tail,'a3_fault_tail_bytes')]
    for name,case_id,mutate,reason in changes:
        changed=deepcopy(by_id[case_id]['output']);mutate(changed)
        try: check(specs[case_id],reqs[case_id],changed)
        except ContractError as error:
            require(str(error)==reason,'a3_detector_wrong_reason:'+name)
            results.append(dict(id=name,detected=True,reason=reason))
        else: raise AssertionError('postcondition detector accepted mutation')
    store.write('detectors/result.json',results)

def python_holder_pair(builder):
    store=builder.store;root=store.path/'python-holder';root.mkdir(mode=0o700);path=root/'journal.jsonl'
    request=root/'requests.jsonl';response=root/'responses.jsonl'
    one=dict(id='LOCK:python-holder-rust-contender',path=str(path),query_effects=QUERY_EFFECTS,query_runs=QUERY_RUNS,appends=[append('command_committed',{'must_not_write':True})],faults=[])
    private_file_excl(request,canonical(one)+b'\n');builder.bind_input(request)
    with HostJournal.open(path) as journal:
        journal.append('command_prepared','py-owner','0'*64,{'python_holder':True})
        before=path.read_bytes();builder.a3_files=(request,response)
        try: builder.command('python-holder-rust-contender',[builder.journal_driver['path'],'--exact','replay','--nocapture'])
        finally: builder.a3_files=None
        rows=[json.loads(line) for line in response.read_bytes().splitlines()];output=rows[0]['output']
        require(len(rows)==1 and output['open']['error']=='JournalLocked' and output['live_lock_reacquired'] is False and path.read_bytes()==before,'a3_python_holder_lock')
        require(not any(t['operation'] in ('read','seek_append','write') for t in output['trace']),'a3_locked_zero_execution')
    # Same physical inode is handed back to Rust, then Python, with no rotation.
    inode=path.stat().st_ino;request2=root/'requests-after-release.jsonl';response2=root/'responses-after-release.jsonl'
    one['id']='LOCK:after-python-release';private_file_excl(request2,canonical(one)+b'\n');builder.bind_input(request2);builder.a3_files=(request2,response2)
    try: builder.command('python-release-rust-append',[builder.journal_driver['path'],'--exact','replay','--nocapture'])
    finally: builder.a3_files=None
    output2=json.loads(response2.read_bytes())['output'];require(output2['open'] is None and output2['live_lock_reacquired'] is True and output2['after']['sequence']==2 and path.stat().st_ino==inode,'a3_lock_handoff')
    observed=python_existing(path);require(observed['snapshot']==output2['after'],'a3_handoff_python_read')
    store.write('python-holder/result.json',dict(status='PASS',cases=[one['id'],'LOCK:python-holder-rust-contender'],same_inode=inode,actual_python_read=observed,locked_trace=output['trace'],release_response=file_identity(response2)))

def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--seeds',choices=['0,1,25'],default='0,1,25');parser.add_argument('--prepared-cargo-home',required=True,type=Path);parser.add_argument('--evidence-dir',required=True,type=Path)
    args=parser.parse_args();store=EvidenceStore(args.evidence_dir);builder=None
    store.write('private-creation-profile.json',dict(enforced_umask='0077',scope='A3 entry and all descendants',artifact_modes='measured at command boundaries and final identity'))
    try:
        inputs=A3Inputs.capture();store.write('inputs-before.json',dict(source=inputs.source,python=inputs.python))
        source_checks=list((ROOT/'v25/harness').glob('m1_a3_*.py'))+[Path(__file__),ROOT/'v25/rust/crates/pump/src/journal.rs',ROOT/'v25/rust/crates/pump/src/canonical.rs',ROOT/'v25/rust/crates/pump/src/lib.rs',ROOT/'v25/rust/crates/pump/tests/a3_journal_driver.rs',ROOT/'v25/tests/fixtures/m1_a3_cases.json',ROOT/'v25/tests/fixtures/m1_a3_reader_inputs.json',ROOT/'v25/gate/a3_build_profile.json',ROOT/'v25/gate/source_manifest_a3.json',ROOT/'v25/gate/source_manifest_m1.json']
        for path in source_checks: scan_secrets(path.read_bytes())
        store.write('source-secret-scan.json',dict(status='PASS',files=[str(p.relative_to(ROOT)) for p in source_checks]))
        free=shutil.disk_usage(ROOT).free;store.write('disk-before-inputs.json',dict(free_bytes=free,minimum_free_bytes=2*1024**3))
        if free<2*1024**3: raise Unverified('a2_disk_floor')
        # Keep A2 input/response identity verbatim while executing its actual
        # library driver in this NEW A3 closure. No A2 strict validator invoked.
        a2_cases,a2_request=prepare_a2(store);verify_a2_inputs(a2_cases,a2_request,store)
        document,requests,request=prepare(store);inputs.check()
        builder=A3Build(args.prepared_cargo_home.absolute(),store,inputs=inputs)
        response=store.path/'journal-responses.jsonl';a2_response=store.path/'responses.jsonl'
        builder.verify_stage(a2_request,a2_response,request,response)
        builder.bind_input(a2_response);builder.bind_input(response)
        mismatches_a2=compare_a2(a2_cases,a2_response);store.write('a2-mismatches.json',mismatches_a2)
        require(not mismatches_a2,'a3_a2_regression_mismatch')
        require(tuple(file_identity(a2_response).values())==A2_RESPONSE,'a3_a2_response_identity')
        mismatches=compare(document,requests,response);store.write('journal-mismatches.json',mismatches)
        require(not mismatches,'a3_journal_differential_mismatch')
        closure_controls(builder);comparator_controls(document,requests,response,store);python_holder_pair(builder)
        from v25.harness.m1_a3_review_controls import regeneration_controls,response_drift_controls,lock_pairs,host_required_mutation
        regeneration_controls(builder);response_drift_controls(builder,[a2_response,response]);lock_pairs(builder);host_required_mutation(builder,document)
        inputs.check();store.write('inputs-after.json',dict(source=inputs.source,python=inputs.python))
        builder.seal('final-build-identity.json','PASS_A3_JOURNAL')
        store.write('output-identities.json',dict(a2=file_identity(a2_response),journal=file_identity(response),journal_cases=file_identity(store.path/'journal-case-set.json')))
        builder.assert_stable()
        result=dict(status='PASS_A3_JOURNAL',journal_cases=len(document['required_ids']),a2_regression_cases=224813,source_aggregate=inputs.source['aggregate'],milestone_acceptance=False,m1_complete=False)
        code=0
    except Exception as error:
        import traceback
        if not store.poisoned:
            store.write('failure-context.json',dict(error=type(error).__name__,frames=[dict(file=f.filename,line=f.lineno,function=f.name) for f in traceback.extract_tb(error.__traceback__)]))
        code=2 if isinstance(error,Unverified) else 1
        result=dict(status='UNVERIFIED' if code==2 else 'FAIL',reason=stable_reason(error),milestone_acceptance=False,m1_complete=False)
    finally:
        if builder is not None: builder.close()
    if not store.poisoned: store.write('result.json',result)
    print(json.dumps(result));return code
if __name__=='__main__': raise SystemExit(main())
