"""Exact index for the currently implemented P0 reference payloads.

This is not commands_m1/scenarios_m1, a product runner, or an acceptance grant.
The target inventory and bootstrap are separately validated; product execution remains disabled.
"""
from __future__ import annotations
import argparse
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from v25.harness.common import ContractError,EvidenceStore,canonical,private_file_excl,sha256
from v25.harness.m1_pgnum_probe import require,files_identity
from v25.harness.m1_pgnum_gate import TOKENS
from v25.harness.m1_ipc_schema import OPERATIONS
from v25.harness.m1_p0_supplements import journal_sources,phase_contract,INDEX_SHA,INDEX_SIZE

V6=ROOT/'v25/vectors/v6'
PAYLOADS=('canonical/pg_numeric.json','deltas/p0_phase.json','ipc/argument_schema.json',
 'ipc/bootstrap_registry.schema.json','journal/p0_reader.json','pgnum-cases.schema.json','registry/approval_source.json',
 'registry/bootstrap_approval_source.json','registry/pg_numeric_identity.json','v5-applicability.json','wire/p0_codec_isolation.json')
INPUTS=('v25/harness/m1_p0_index.py','v25/harness/m1_bootstrap_schema.py',
 'v25/harness/m1_p0_contracts.py','v25/harness/m1_reference_capabilities.py','v25/harness/m1_reference_os.py',
 'v25/tests/fixtures/m1_p0_case_ids.json','v25/harness/m1_p0_supplements.py','v25/harness/m1_p0_schemas.py','v25/harness/m1_ipc_schema.py',
 'v25/vectors/generate_m1.py','v25/harness/m1_pgnum_gate.py','v25/tests/test_m1_codec_isolation.py',
 'docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md',
 'docs/reviews/v25-m1-pgnum-adjudication-2026-11-09.md',
 'docs/reviews/v25-m1-v5-count-adjudication-2026-11-09.md')
SCHEMAS=('numeric_pair','invalid_source','approval_matrix','v5_applicability')


def expected_ids():
    spec=importlib.util.spec_from_file_location('p0_index_generator',ROOT/'v25/vectors/generate_m1.py')
    generator=importlib.util.module_from_spec(spec);spec.loader.exec_module(generator)
    numeric=[row[0] for row in generator.deterministic_sources()]
    numeric += [f'SEED-{seed}-{i:04}-{shape}' for seed in (0,1,25) for i in range(4096)
                for shape in ('scalar','descriptor')]
    return {
      'canonical/pg_numeric.json':numeric,
      'registry/pg_numeric_identity.json':[f'APPROVAL-{i:02}-{o}-{d}' for i in range(len(TOKENS))
          for o in ('O','R') for d in ('H','P')],
      'journal/p0_reader.json':[row[0] for row in journal_sources()],
      'deltas/p0_phase.json':[row['id'] for row in phase_contract()['cases']],
      'ipc/argument_schema.json':list(OPERATIONS),
      'registry/bootstrap_approval_source.json':[f'APPROVAL-{i:02}-{o}-{d}' for i in range(len(TOKENS))
          for o in ('O','R') for d in ('H','P')],
      'wire/p0_codec_isolation.json':[row[0] for row in __import__('v25.tests.test_m1_codec_isolation',fromlist=['sources']).sources()],
    }


def document():
    expected=expected_ids();rows=[]
    actual={p.relative_to(V6).as_posix() for p in V6.rglob('*') if p.is_file()}
    require(not any(p.is_symlink() for p in V6.rglob('*')),'p0_v6_symlink')
    require(actual-set(('index.json',))==set(PAYLOADS),'p0_v6_physical_set')
    for path in PAYLOADS:
        raw=(V6/path).read_bytes();data=json.loads(raw)
        if path in expected:
            ids=list(data['operations']) if path=='ipc/argument_schema.json' else [r['id'] for r in data['cases']]
            require(len(ids)==len(set(ids)) and set(ids)==set(expected[path]),'p0_v6_case_set:'+path)
        elif path=='ipc/bootstrap_registry.schema.json':
            from v25.harness.m1_bootstrap_schema import schema_document
            require(canonical(data)==canonical(schema_document()),'p0_v6_bootstrap_schema')
            ids=['BOOTSTRAP-SCHEMA','SNAPSHOT-SCHEMA']
        elif path=='pgnum-cases.schema.json':
            ids=[branch['properties']['kind']['const'] for branch in data['oneOf']]
            require(len(ids)==len(SCHEMAS) and set(ids)==set(SCHEMAS),'p0_v6_schema_set')
        elif path=='v5-applicability.json':
            ids=[r['entry_id'] for r in data['entries']]
            original=json.loads((ROOT/'v25/vectors/v5/index.json').read_bytes())
            require(set(ids)=={'v5:'+r['path'] for r in original['files']}|{'v5:index.json'} and
                len(ids)==31,'p0_v6_v5_entry_set')
        else:
            # Independent approval source is bytes/identity, not a new case.
            ids=[]
        rows.append(dict(path=path,size=len(raw),sha256=sha256(raw),case_ids=sorted(ids)))
    numeric=json.loads((V6/'canonical/pg_numeric.json').read_bytes())
    return dict(format='v25-m1-p0-reference-index',v=1,scope='implemented P0 reference payloads only',
        files=rows,seed_profiles=numeric['seed_profiles'],case_schemas=list(SCHEMAS),
        v5_index=dict(path='v25/vectors/v5/index.json',size=INDEX_SIZE,sha256=INDEX_SHA),
        source_identity=files_identity(ROOT,INPUTS),p0_complete=False,milestone_acceptance=False,
        outstanding=['Product Rust replay belongs to A2/A4/B3 and full M1 execution to G; P0 status is in the independent Result'])


def validate(candidate):
    require(type(candidate) is dict and canonical(candidate)==canonical(document()),'p0_v6_index_exact')


def check(store):
    candidate=json.loads((V6/'index.json').read_bytes());validate(candidate)
    negatives=[]
    def reject(name,change):
        broken=deepcopy(candidate);change(broken)
        try: validate(broken)
        except ContractError: negatives.append(name)
        else: raise ContractError('p0_v6_negative_escaped:'+name)
    for i,path in enumerate(PAYLOADS):
        reject('file_deleted:'+path,lambda d,n=i:d['files'].pop(n))
    reject('duplicate_file',lambda d:d['files'].append(deepcopy(d['files'][0])))
    reject('wrong_size',lambda d:d['files'][0].update(size=d['files'][0]['size']+1))
    reject('wrong_sha',lambda d:d['files'][0].update(sha256='0'*64))
    reject('case_deleted',lambda d:d['files'][0]['case_ids'].pop())
    reject('same_count_wrong_case',lambda d:d['files'][0]['case_ids'].__setitem__(0,'invented'))
    reject('seed_profile_deleted',lambda d:d['seed_profiles'].pop())
    reject('seed_pattern_deleted',lambda d:d['seed_profiles'][0]['patterns'].pop())
    reject('schema_deleted',lambda d:d['case_schemas'].pop())
    reject('v5_index_tamper',lambda d:d['v5_index'].update(size=INDEX_SIZE+1))
    reject('false_p0_complete',lambda d:d.update(p0_complete=True))
    report=dict(format='v25-m1-p0-index-validation',v=1,status='PASS',negative_cases=negatives,
       files=len(PAYLOADS),p0_complete=False,milestone_acceptance=False)
    if store is not None: store.write('v6-index-validation.json',report)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--freeze',action='store_true')
    parser.add_argument('--evidence-dir',type=Path,required=True);args=parser.parse_args()
    store=EvidenceStore(args.evidence_dir)
    if args.freeze: private_file_excl(V6/'index.json',canonical(document())+b'\n')
    result=check(store)
    print(json.dumps(dict(status=result['status'],files=result['files'],negatives=len(result['negative_cases']),p0_complete=False)))

if __name__=='__main__':main()
