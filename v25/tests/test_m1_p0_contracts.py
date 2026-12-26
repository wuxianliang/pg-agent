"""Freeze/check P0 target contracts; never dispatch future product commands."""
from __future__ import annotations
import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from v25.harness.common import ContractError,EvidenceStore,canonical,private_file_excl,sha256,assert_import_closure,clean_env
from v25.harness.m1_pgnum_probe import require
from v25.harness.m1_p0_contracts import FILES,COMMANDS,FAMILIES,SCHEMAS,expected,validate,p0_source_identity


def run(store, *, freeze=False):
    expected_docs=expected()
    if freeze:
        for name in FILES:private_file_excl(ROOT/'v25/gate'/name,canonical(expected_docs[name])+b'\n')
    documents={name:json.loads((ROOT/'v25/gate'/name).read_bytes()) for name in FILES}
    count=validate(documents,expected_documents=expected_docs)
    # Freeze independent recipe bytes once; mutations never supply expectations.
    expected_bytes={name:canonical(doc) for name,doc in expected_docs.items()}
    negatives=[]
    def reject(name,file,change,reason=None):
        changed=deepcopy(documents[file]);change(changed)
        require(canonical(changed)!=expected_bytes[file],'p0_contract_negative_vacuous:'+name)
        candidate={**documents,file:changed}
        try:validate(candidate,expected_documents=expected_docs)
        except ContractError as exc:
            if reason is None:
                reason=('p0_command_exact' if name.startswith('command_deleted:') or name in ('same_count_command_replaced','duplicate_command') else
                    'p0_family_exact' if name.startswith('family_deleted:') else 'p0_schema_exact' if name.startswith('schema_deleted:') else
                    'p0_scenario_duplicate' if name=='duplicate_scenario' else 'p0_product_disabled' if name.startswith('product_enabled:') else
                    'p0_source_contract' if file==source else {
                    'command_case_deleted':'p0_command_scenario_inventory_binding','command_wrong_exit':'p0_command_exit',
                    'command_dependency_deleted':'p0_command_dependencies','scenario_deleted':'p0_command_scenario_inventory_binding',
                    'same_count_scenario_replaced':'p0_command_scenario_inventory_binding','approval_cell_deleted':'p0_primary_approval_set',
                    'approval_reclassified':'p0_primary_acceptance','seed_pattern_deleted':'p0_seed_profile',
                    'v5_payload_case_deleted':'p0_v5_business_set','index_as_business_case':'p0_v5_business_set',
                    'v5_wrong_physical_count':'p0_v5_counts'}.get(name,'p0_seed_profile' if name.startswith('seed_deleted:') else 'UNKNOWN'))
            require(str(exc)==reason,'p0_negative_reason:'+name)
            negatives.append(dict(id=name,reason=reason))
        else:raise ContractError('p0_contract_negative_escaped:'+name)
    commands,scenarios,inventory,source=FILES
    for i,command in enumerate(COMMANDS):reject('command_deleted:'+command,commands,lambda d,n=i:d['commands'].pop(n))
    reject('same_count_command_replaced',commands,lambda d:d['commands'][0].update(id='M1-INVENTED'))
    reject('duplicate_command',commands,lambda d:d['commands'].append(deepcopy(d['commands'][0])))
    reject('command_case_deleted',commands,lambda d:d['commands'][0]['required_case_ids'].pop())
    reject('command_wrong_exit',commands,lambda d:d['commands'][0].update(expected_exit=2))
    reject('command_dependency_deleted',commands,lambda d:d['commands'][-1]['dependencies'].pop())
    for family in FAMILIES:reject('family_deleted:'+family,inventory,lambda d,f=family:d['families'].pop(f))
    for schema in SCHEMAS:reject('schema_deleted:'+schema,inventory,lambda d,s=schema:d['case_schemas'].remove(s))
    reject('scenario_deleted',scenarios,lambda d:d['scenarios'].pop())
    reject('same_count_scenario_replaced',scenarios,lambda d:d['scenarios'][0].update(id='INVENTED'))
    reject('duplicate_scenario',scenarios,lambda d:d['scenarios'].append(deepcopy(d['scenarios'][0])))
    reject('approval_cell_deleted',inventory,lambda d:d['primary_approval_ids'].pop())
    reject('approval_reclassified',inventory,lambda d:d['primary_expected'].update(accepted=24,rejected=0))
    for seed in (0,1,25):
        reject('seed_deleted:'+str(seed),inventory,lambda d,s=seed:d['seed_profiles'].__setitem__(slice(None),[p for p in d['seed_profiles'] if p['seed']!=s]))
    reject('seed_pattern_deleted',inventory,lambda d:d['seed_profiles'][0]['patterns'].pop())
    reject('v5_payload_case_deleted',inventory,lambda d:d['v5']['business_case_ids'].pop())
    reject('index_as_business_case',inventory,lambda d:d['v5']['business_case_ids'].append('V5-INDEX-INTEGRITY'))
    reject('v5_wrong_physical_count',inventory,lambda d:d['v5'].update(payload_files=31,physical_files=32))
    reject('source_normative_deleted',source,lambda d:d['normative_documents'].pop())
    reject('source_vector_omitted',source,lambda d:d['include'].remove('v25/vectors/v6/**/*.json'))
    reject('source_unapproved_dependency',source,lambda d:d['include'].append('v25/rust/**'))
    for file in FILES[:3]:reject('product_enabled:'+file,file,lambda d:d.update(product_execution_enabled=True))
    # Coordinated cross-document mutation still cannot rewrite the source recipe.
    changed=deepcopy(documents);case=changed[commands]['commands'][0]['required_case_ids'].pop()
    changed[inventory]['command_case_ids'][COMMANDS[0]].remove(case)
    try:validate(changed,expected_documents=expected_docs)
    except ContractError as exc:
        require(str(exc)=='p0_manifest_exact:'+commands,'p0_coordinated_tamper_reason')
        negatives.append(dict(id='coordinated_command_inventory_tamper',reason=str(exc)))
    else:raise ContractError('p0_coordinated_tamper_escaped')
    changed=deepcopy(documents);changed[scenarios]['scenarios'].append({**deepcopy(changed[scenarios]['scenarios'][0]),'id':'UNOWNED'})
    try:validate(changed,expected_documents=expected_docs)
    except ContractError as exc:
        require(str(exc)=='p0_scenario_responsibility_coverage','p0_unowned_reason')
        negatives.append(dict(id='unowned_scenario',reason=str(exc)))
    else:raise ContractError('p0_unowned_escaped')
    changed=deepcopy(documents);changed[inventory]['families'][FAMILIES[0]].append('NONEXISTENT')
    try:validate(changed,expected_documents=expected_docs)
    except ContractError as exc:
        require(str(exc)=='p0_family_scenario_binding','p0_family_member_reason')
        negatives.append(dict(id='nonexistent_family_member',reason=str(exc)))
    else:raise ContractError('p0_family_member_escaped')
    identity=p0_source_identity(documents[source]);assert_import_closure(identity)
    selected={row['path'] for row in identity['files']}
    for path in ('v25/harness/m1_p0_contracts.py','v25/harness/m1_bootstrap_schema.py',
                 'v25/harness/m1_reference_capabilities.py','v25/harness/m1_reference_os.py','v25/tests/test_m1_p0_contracts.py',
                 'v25/tests/fixtures/m1_p0_case_ids.json','v25/tests/fixtures/pgnum_probe/Cargo.lock',
                 'v25/vectors/v6/index.json','v25/vectors/generate_m1.py','v25/tests/test_m1_codec_isolation.py',
                 'v25/harness/m1_p0_index.py',*[str(Path('v25/gate')/name) for name in FILES]):
        require(path in selected,'p0_source_closure_missing:'+path)
    require((ROOT/'v25/run_checks.py').is_file(),'p0_product_runner_missing')
    command=[sys.executable,'v25/run_checks.py','--milestone','M1','--log-dir',str(store.path/'runner-refusal')]
    process=subprocess.run(command,cwd=ROOT,env=clean_env(),capture_output=True,timeout=60)
    receipt=json.loads((store.path/'runner-refusal/acceptance-receipt.json').read_bytes())
    def refusal(exit,stdout,stderr,proof):
        require(exit==2 and stderr==b'','p0_product_runner_refusal_exit')
        result=json.loads(stdout)
        require(result==dict(status='incomplete',milestone_acceptance=False,exit=2,commands=0,inherited=0,errors=[],
            unverified=['milestone_not_implemented','commands_not_executed','inherited_not_executed']), 'p0_product_runner_refusal_class')
        require(proof['milestone']=='M1' and proof['state']=='INCOMPLETE' and proof['milestone_acceptance'] is False and
            proof['results']==proof['inherited_results']==[] and proof['source_unchanged'] is True and
            proof['unverified']==result['unverified'] and proof['errors']==[], 'p0_product_runner_refusal_receipt')
    refusal(process.returncode,process.stdout,process.stderr,receipt)
    for name,argv in [('runner_missing',[sys.executable,'v25/nonexistent-runner.py']),
                      ('runner_argparse',[sys.executable,'v25/run_checks.py','--milestone','M1'])]:
        bad=subprocess.run(argv,cwd=ROOT,env=clean_env(),capture_output=True,timeout=30)
        require(bad.returncode==2,'p0_runner_negative_setup')
        try:refusal(bad.returncode,bad.stdout,bad.stderr,{})
        except ContractError as exc:
            require(str(exc)=='p0_product_runner_refusal_exit','p0_runner_negative_reason')
            negatives.append(dict(id=name,reason=str(exc)))
        else:raise ContractError('p0_runner_negative_escaped')
    store.write('product-runner-refusal.stdout',process.stdout,raw=True)
    store.write('product-runner-refusal.stderr',process.stderr,raw=True)
    report=dict(format='v25-m1-p0-target-contract-validation',v=1,status='PASS',
        product_execution_enabled=False,milestone_acceptance=False,scenario_cases=count,command_ids=list(COMMANDS),
        families=list(FAMILIES),negative_cases=negatives,source_identity=identity,
        product_runner=dict(argv=command,exit=process.returncode),
        manifests={name:dict(size=len((ROOT/'v25/gate'/name).read_bytes()),sha256=sha256((ROOT/'v25/gate'/name).read_bytes())) for name in FILES})
    store.write('p0-contract-validation.json',report)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--freeze',action='store_true')
    parser.add_argument('--evidence-dir',type=Path,required=True);args=parser.parse_args()
    report=run(EvidenceStore(args.evidence_dir),freeze=args.freeze)
    print(json.dumps(dict(status=report['status'],scenarios=report['scenario_cases'],commands=len(report['command_ids']),negatives=len(report['negative_cases']),product_execution_enabled=False)))

if __name__=='__main__':main()
