"""P0-only journal observations, V4 target traces and exact v5 audit.

No product workspace/runner is created. V4 traces are target contracts, never
represented as runtime observations. The named count adjudication binds 30+1.
"""
from __future__ import annotations
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import subprocess
import shutil

ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from v25.harness.common import ContractError,EvidenceStore,canonical,sha256,private_file_excl,clean_env
from v25.harness.m1_pgnum_probe import files_identity,require
from v25.harness.m1_pgnum_reference import exact_text
from v25.harness.m1_ipc_schema import schemas,obj,validate,HEX,SHA,TEXT
from v24.host.journal import HostJournal,JournalError,EVENT_TYPES,canonical_json

V5=ROOT/'v25/vectors/v5'
V6=ROOT/'v25/vectors/v6'
INPUTS=('v25/harness/m1_p0_supplements.py','v25/harness/m1_ipc_schema.py',
 'v25/harness/m1_pgnum_reference.py','v25/harness/m1_p0_schemas.py','v24/host/journal.py',
 'docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md',
 'docs/reviews/v25-m1-pgnum-adjudication-2026-11-09.md',
 'docs/reviews/v25-m1-v5-count-adjudication-2026-11-09.md')
INDEX_SHA='ec8c1588797a7e998ee3ff3eaf0bf9eb27cd772764262b6fd71b32bcacd8942f'
INDEX_SIZE=3718


def journal_sources():
    record=dict(v=1,seq=1,event_type='effect_prepared',effect_id='p0-synthetic',request_digest='0'*64,payload={})
    for event in sorted(EVENT_TYPES):
        yield 'V1-EVENT-'+event,canonical({**record,'event_type':event})+b'\n','accepted',None
    for event in ('settlement_conflict','dispatch_failed'):
        yield 'V1-PSEUDO-'+event,canonical({**record,'event_type':event})+b'\n','rejected','JournalCorrupt'
    for value in (2,None,'1'):
        yield 'V1-VERSION-'+str(value),canonical({**record,'v':value})+b'\n','rejected','JournalVersionError'
    for name,changed in [('v-true',{**record,'v':True}),('v-float',{**record,'v':1.0}),
        ('seq-float',{**record,'seq':1.0}),('seq-true',{**record,'seq':True}),
        ('open-payload',{**record,'payload':{'historical_extension':{'x':[1.0,-0.0,2**90]}}})]:
        yield 'V1-WIDE-'+name,canonical(changed)+b'\n','accepted',None
    raw=canonical(record)
    for name,source,status,error in [
        ('LF',raw+b'\n','accepted',None),('CRLF',raw+b'\r\n','accepted',None),
        ('CR-only-tail',raw+b'\r','accepted',None),
        ('internal-CR',raw+b'\r'+canonical({**record,'seq':2})+b'\n','accepted',None),
        ('blank',b' \t\r\n','rejected','JournalCorrupt'),
        ('blank-internal',raw+b'\n\n','rejected','JournalCorrupt'),
        ('incomplete-tail',raw+b'\n'+b'{bad','accepted',None),
        ('duplicate-key',raw.replace(b'"v":1',b'"v":2,"v":1')+b'\n','accepted',None),
        ('legacy-constant',raw.replace(b'"payload":{}',b'"payload":{"x":NaN}')+b'\n','accepted',None),
        ('legacy-surrogate',raw.replace(b'"payload":{}',b'"payload":{"x":"\\ud800"}')+b'\n','accepted',None),
        ('bad-complete',b'{bad}\n','rejected','JournalCorrupt')]:
        yield 'V1-READER-'+name,source,status,error


def journal_observation(source):
    with tempfile.TemporaryDirectory(prefix='v25-p0-journal-') as temporary:
        directory=Path(temporary).resolve();directory.chmod(0o700);path=directory/'journal.jsonl'
        private_file_excl(path,source)
        try:
            journal=HostJournal.open(path)
        except JournalError as exc:
            return dict(status='rejected',error=type(exc).__name__,records=None,
                        retained_hex=path.read_bytes().hex())
        try:
            return dict(status='accepted',error=None,records=len(journal._records),
                        retained_hex=path.read_bytes().hex())
        finally: journal.close()


def journal_document():
    rows=[]
    for case_id,source,status,error in journal_sources():
        observed=journal_observation(source)
        require((observed['status'],observed['error'])==(status,error),'p0_journal_oracle:'+case_id)
        retained=source if not source or source.endswith(b'\n') else source[:source.rfind(b'\n')+1]
        require(bytes.fromhex(observed['retained_hex'])==retained,'p0_journal_rewrite:'+case_id)
        rows.append(dict(id=case_id,source_hex=source.hex(),source_sha256=sha256(source),
                         expected=observed,entry='HostJournal.open/_load/_validate',origin='current_frozen_python'))
    return dict(format='v25-m1-p0-journal-reference',v=1,event_types=sorted(EVENT_TYPES),
        cases=rows,source_identity=files_identity(ROOT,INPUTS),milestone_acceptance=False)


def phase_contract():
    # Spec expectations, deliberately no PASS/result/observed-runtime field.
    rows=[
      dict(id='V4-PREPARED-EOF',qualification='execute_ticket never admitted in this owner epoch',
           trace=['effect_prepared','dispatch_started','KnownNotSent failure','dispatch_finished','settle original token'],
           no_io_field='absent',new_send=0,token='original'),
      dict(id='V4-EXECUTE-WINS-EOF',qualification='execute admitted before EOF in owner order',
           trace=['Prepared','Running','await finite transport deadline','retain original facts','finish original token'],
           no_io_field='absent',new_send=0,token='original'),
      dict(id='V4-TOKEN-REPLACED',qualification='original token no longer current',
           trace=['retain original facts','zero old outcome RPC','original token conflict'],
           no_io_field='absent',new_send=0,token='original_not_rewritten'),
      dict(id='V4-PREPARED-SIGKILL',qualification='in-memory never-executed proof lost',
           trace=['started without finished','original unknown/debt recovery','no replay'],
           no_io_field='absent',new_send=0,token='no_new_ticket'),
      dict(id='V4-PRESTART-NOIO',qualification='local determination before dispatch_started',
           trace=['effect_prepared','dispatch_finished no_io:true','settle original token'],
           no_io_field='true',new_send=0,token='original'),
      dict(id='V4-STORAGE-FAILURE',qualification='journal/DB/invariant failure at any phase',
           trace=['stop admission','retain facts/debt','no invented settlement'],
           no_io_field='not_invented',new_send=0,token='not_rewritten'),
    ]
    return dict(format='v25-m1-p0-phase-target',v=1,origin='M1-ADJ-PHASE-20261108 plan section 3.11',
        cases=rows,execution_stage='C4/A4; not a P0 product execution result',
        source_identity=files_identity(ROOT,INPUTS),milestone_acceptance=False)


def case_rows(path,data):
    if path.endswith('.jsonl'):
        for i,row in enumerate(data): yield '/'+str(i),row.get('id'),row
        return
    if 'delta_id' in data:
        yield '',data['delta_id'],data;return
    found=False
    for name,value in data.items():
        if isinstance(value,list) and value and all(isinstance(row,dict) and ('id' in row or 'operation' in row) for row in value):
            for i,row in enumerate(value):
                found=True;yield '/'+name+'/'+str(i),row.get('id',row.get('operation')),row
    if not found: yield '',None,data


def replacement(pointer,old,new,authority,domain):
    return dict(pointer=pointer,old_value_hex=canonical(old).hex(),target_value_hex=canonical(new).hex(),
                authority=authority,domain=domain)


def applicability_document():
    index_raw=(V5/'index.json').read_bytes();index=json.loads(index_raw)
    require(len(index_raw)==INDEX_SIZE and sha256(index_raw)==INDEX_SHA,'p0_v5_index_identity')
    files=index['files'];paths=[row['path'] for row in files]
    require(len(paths)==len(set(paths))==30,'p0_v5_payload_set')
    actual={p.relative_to(V5).as_posix() for p in V5.rglob('*') if p.is_file()}
    require(actual==set(paths)|{'index.json'},'p0_v5_physical_set')
    rows=[]
    for file in files:
        path=file['path'];raw=(V5/path).read_bytes()
        require(len(raw)==file['size'] and sha256(raw)==file['sha256'],'p0_v5_file_integrity')
        data=[json.loads(line) for line in raw.splitlines()] if path.endswith('.jsonl') else json.loads(raw)
        cases=[]
        for pointer,case_id,case in case_rows(path,data):
            changes=[];domain=case.get('domain','original_entry_domain')
            if path=='canonical/corpus.json' and ((case_id or '').startswith('pg_jsonb.') or domain=='descriptor_pg_jsonb'):
                expected=case.get('expected',{})
                if 'hex' in expected or 'expected_hex' in case:
                    source=canonical_json(case['input']).encode();target=exact_text(source)
                    if 'hex' in expected:
                        old=expected;new=dict(old,hex=target.hex(),length=len(target),sha256=sha256(target),text=target.decode())
                        if old!=new: changes.append(replacement(pointer+'/expected',old,new,'M1-ADJ-PGNUM-20261109','PG exact only'))
                    else:
                        for field,new in [('expected_hex',target.hex()),('expected_text',target.decode()),('expected_length',len(target)),('expected_sha256',sha256(target))]:
                            if case[field]!=new: changes.append(replacement(pointer+'/'+field,case[field],new,'M1-ADJ-PGNUM-20261109','PG exact only'))
            if path=='journal/records.json' and case_id in ('journal.settlement_conflict','journal.dispatch_failed','journal.bad_version'):
                target=dict(error='JournalVersionError' if case_id=='journal.bad_version' else 'JournalCorrupt')
                changes.append(replacement(pointer+'/expected',case['expected'],target,'M1-ADJ-01/V1','journal reader classification'))
                if case['status']!='rejected': changes.append(replacement(pointer+'/status',case['status'],'rejected','M1-ADJ-01/V1','journal reader classification'))
            if path=='ipc/host_control.json' and 'operation' in case and 'parameters' in case:
                operation=case['operation']
                if operation in schemas():
                    schema=schemas()[operation];target=list((schema.get('properties') or schema['oneOf'][0]['properties']))
                else: target=None # explicitly internal maintenance, no IPC endpoint
                if target!=case['parameters']:
                    changes.append(replacement(pointer+'/parameters',case['parameters'],target,'M1-ADJ-04/V2','target IPC only; internal maintenance retained'))
            cases.append(dict(source_pointer=pointer,original_case_id=case_id,source_case_sha256=sha256(canonical(case)),
                domain=domain,applicability='named_revision_fields_only' if changes else 'as_frozen',replacements=changes))
        authorities={change['authority'] for case in cases for change in case['replacements']}
        disposition='as_is' if not authorities else 'pg_target_replacement' if authorities=={'M1-ADJ-PGNUM-20261109'} else 'other_named_revision'
        rows.append(dict(entry_id='v5:'+path,entry_kind='payload',listed_in_index=True,
            path=path,size=file['size'],sha256=file['sha256'],cases=cases,
            applicability=dict(disposition=disposition)))
    # Index is integrity metadata; it has no invented business case ID.
    rows.append(dict(entry_id='v5:index.json',entry_kind='index',path='index.json',listed_in_index=False,
        integrity_id='V5-INDEX-INTEGRITY',size=INDEX_SIZE,sha256=INDEX_SHA,
        applicability=dict(disposition='not_applicable_integrity_source')))
    return dict(format='v25-m1-p0-v5-applicability',kind='v5_applicability',v=1,
        entries=rows,derived_counts=dict(payload=30,index=1,physical=31),
        count_authority='M1-ADJ-V5-COUNT-20261109',
        target_ipc_operations=list(schemas()),source_identity=files_identity(ROOT,INPUTS),milestone_acceptance=False)


def validate_applicability(document,root=V5,*,generator_check=True):
    from v25.harness.m1_p0_schemas import applicability_schema
    validate(applicability_schema(),document)
    entries=document['entries'];payload=[r for r in entries if r['entry_kind']=='payload']
    indices=[r for r in entries if r['entry_kind']=='index']
    require(len(indices)==1 and len({r['path'] for r in entries})==len(entries),'v5_mapping_unique_index')
    require(all(r['entry_id']=='v5:'+r['path'] for r in entries),'v5_mapping_entry_id')
    raw=(root/'index.json').read_bytes()
    require(len(raw)==INDEX_SIZE and sha256(raw)==INDEX_SHA,'p0_v5_index_identity')
    frozen=json.loads(raw)['files'];paths={r['path'] for r in frozen}
    require(len(paths)==len(frozen) and 'index.json' not in paths,'v5_index_no_self_reference')
    actual={p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()}
    require(not any(p.is_symlink() for p in root.rglob('*')),'v5_physical_symlink')
    require(actual==paths|{'index.json'},'v5_physical_set')
    require({r['path'] for r in payload}==paths and len(payload)==len(paths),'v5_payload_mapping_set')
    indexed={r['path']:r for r in frozen}
    for row in payload:
        content=(root/row['path']).read_bytes();original=indexed[row['path']]
        require(row['sha256']==original['sha256']==sha256(content) and
            row['size']==original['size']==len(content),'v5_payload_identity')
        require(row['cases'],'v5_payload_audit_missing')
    # Expected case mappings are regenerated from independently pinned v5 bytes,
    # never from the candidate's own count/status. Full original generator is
    # used as the oracle as required by the count adjudication.
    require(document==applicability_document(),'v5_case_mapping_exact')
    require(len(payload)==30 and len(indices)==1 and len(entries)==31,'v5_derived_counts')
    if generator_check:
        head=subprocess.run(['git','show','HEAD:v25/vectors/v5/index.json'],cwd=ROOT,
            env=clean_env(),capture_output=True,timeout=10)
        require(head.returncode==0 and head.stdout==raw,'v5_index_head_bytes')
        from v25.vectors.generate import generate_documents
        generated=generate_documents()
        require({p.relative_to(root).as_posix():p.read_bytes() for p in root.rglob('*') if p.is_file()}==generated,
                'v5_original_generator_bytes')
    return dict(payload=30,index=1,physical=31,business_case_mappings=sum(len(r['cases']) for r in payload))


def applicability_negatives(document):
    negatives=[]
    reasons={'payload_deleted':'v5_payload_mapping_set','payload_duplicate':'v5_mapping_unique_index',
        'index_missing':'v5_mapping_unique_index','index_duplicate':'v5_mapping_unique_index',
        'payload_path':'v5_mapping_entry_id','payload_sha256':'v5_payload_identity','payload_size':'v5_payload_identity',
        'payload_cases':'v5_payload_audit_missing','count_correct_set_wrong':'v5_payload_mapping_set',
        'fake_31st_payload':'v5_payload_mapping_set','extra_physical_file':'v5_physical_set',
        'index_success_cannot_replace_payload_audit':'v5_case_mapping_exact'}
    def reject(name,candidate,root=V5):
        try: validate_applicability(candidate,root,generator_check=False)
        except ContractError as exc:
            require(str(exc)==reasons.get(name,'ipc_schema_union'),'v5_negative_reason:'+name)
            negatives.append(dict(id=name,reason=str(exc)))
        else: raise ContractError('v5_negative_escaped:'+name)
    def mutate(name,change):
        candidate=deepcopy(document);change(candidate);reject(name,candidate)
    mutate('payload_deleted',lambda d:d['entries'].pop(0))
    mutate('payload_duplicate',lambda d:d['entries'].append(deepcopy(d['entries'][0])))
    mutate('index_missing',lambda d:d['entries'].pop())
    mutate('index_duplicate',lambda d:d['entries'].append(deepcopy(d['entries'][-1])))
    for name,field,value in [('unknown_kind','entry_kind','unknown'),('index_as_payload','entry_kind','payload'),
        ('index_bad_path','path','elsewhere.json'),('index_bad_sha','sha256','0'*64),('index_bad_size','size',3719),
        ('index_business_cases','cases',[]),('index_pg_replacement','codec','pg_exact')]:
        mutate(name,lambda d,k=field,v=value:d['entries'][-1].update({k:v}))
    mutate('index_as_business',lambda d:d['entries'][-1]['applicability'].update(disposition='as_is'))
    for field,value in [('path','fake-31-payload.json'),('sha256','0'*64),('size',0),('cases',[])]:
        mutate('payload_'+field,lambda d,k=field,v=value:d['entries'][0].update({k:v}))
    candidate=deepcopy(document);candidate['entries'][0]['path']='wrong-but-same-count.json';candidate['entries'][0]['entry_id']='v5:wrong-but-same-count.json'
    reject('count_correct_set_wrong',candidate)
    candidate=deepcopy(document);extra=deepcopy(candidate['entries'][0]);extra.update(path='fake-31-payload.json',entry_id='v5:fake-31-payload.json');candidate['entries'].insert(0,extra)
    reject('fake_31st_payload',candidate)
    with tempfile.TemporaryDirectory(prefix='v25-p0-v5-negative-') as temporary:
        copied=Path(temporary)/'v5';shutil.copytree(V5,copied)
        (copied/'extra.json').write_bytes(b'{}\n');reject('extra_physical_file',document,copied);(copied/'extra.json').unlink()
        index_path=copied/'index.json';original=index_path.read_bytes();forged=json.loads(original)
        forged['files'].append(dict(path='index.json',size=INDEX_SIZE,sha256=INDEX_SHA))
        changed=canonical(forged)+b'\n';index_path.write_bytes(changed)
        candidate=deepcopy(document);candidate['entries'][-1].update(sha256=sha256(changed),size=len(changed))
        reject('index_self_reference_and_mapping_co_tamper',candidate,copied)
        index_path.write_bytes(original)
        candidate=deepcopy(document);candidate['entries'][0]['cases']=deepcopy(candidate['entries'][1]['cases'])
        reject('index_success_cannot_replace_payload_audit',candidate,copied)
    return negatives


def freeze(store):
    from v25.harness.m1_p0_schemas import schemas as case_schemas
    application=applicability_document()
    counts=validate_applicability(application)
    negatives=applicability_negatives(application)
    if store is not None:
        store.write('v5-validation.json',dict(status='PASS',counts=counts,negative_cases=negatives,p0_complete=False))
    for name,document in [('pgnum-cases.schema.json',case_schemas()),('journal/p0_reader.json',journal_document()),
                          ('deltas/p0_phase.json',phase_contract()),('v5-applicability.json',application)]:
        path=V6/name;path.parent.mkdir(parents=True,exist_ok=True)
        private_file_excl(path,canonical(document)+b'\n')
        store.write(name,document)
    print(json.dumps(dict(status='reference_substeps_frozen',journal_cases=len(list(journal_sources())),
        v4_target_cases=6,v5_count_status='M1-ADJ-V5-COUNT-20261109',p0_complete=False)))


def check(store=None):
    from v25.harness.m1_p0_schemas import schemas as case_schemas
    application=applicability_document()
    counts=validate_applicability(application)
    negatives=applicability_negatives(application)
    if store is not None:
        store.write('v5-validation.json',dict(status='PASS',counts=counts,negative_cases=negatives,p0_complete=False))
    for name,document in [('pgnum-cases.schema.json',case_schemas()),('journal/p0_reader.json',journal_document()),
                          ('deltas/p0_phase.json',phase_contract()),('v5-applicability.json',application)]:
        require((V6/name).read_bytes()==canonical(document)+b'\n','p0_supplement_drift:'+name)
    print(json.dumps(dict(status='reference_substeps_match',p0_complete=False,v5_count_status='M1-ADJ-V5-COUNT-20261109')))
    return dict(counts=counts,negative_cases=negatives)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--freeze',action='store_true');parser.add_argument('--evidence-dir',type=Path)
    args=parser.parse_args()
    if args.freeze:
        if args.evidence_dir is None: parser.error('--evidence-dir required')
        freeze(EvidenceStore(args.evidence_dir))
    else: check(EvidenceStore(args.evidence_dir) if args.evidence_dir is not None else None)

if __name__=='__main__': main()
