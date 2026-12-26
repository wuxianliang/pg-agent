"""P0 target contracts: exact cases/families/14 IDs, never product dispatch.

The manifests describe mandatory future execution. Their explicit disabled bit
is required by this P0 validator. The original run_checks M1 refusal remains.
P0 source expansion delegates every original strict rule without modifying M0.
"""
from __future__ import annotations
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from v25.harness.common import ContractError,canonical,source_identity,sha256
from v25.harness.m1_pgnum_probe import require
from v25.harness.m1_p0_supplements import journal_sources,phase_contract,case_rows,INDEX_SHA,INDEX_SIZE
from v25.harness.m1_ipc_schema import OPERATIONS
from v25.harness.m1_pgnum_gate import TOKENS

PROFILE=ROOT/'v25/tests/fixtures/m1_p0_case_ids.json'
PLAN='docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md'
COMMANDS=('M1-PREFLIGHT','M1-LOCK','M1-FMT','M1-CLIPPY','M1-RUST','M1-HTTP-COMPILE','M1-VECTORS',
 'M1-CONTRACTS','M1-PUMP','M1-SQL','M1-LANGUAGES','M1-COMPILE-FAIL','M1-PRESERVATION','M1-RUNNER-CONTRACT')
FAMILIES=('SOURCE-CHAIN','NUMERIC-DOMAIN','PG-BOUNDARY','IDENTITY-BYTES','APPROVAL-MATRIX',
 'SQL-LIFECYCLE','NONNUMERIC-LIMITS','CODEC-ISOLATION','ZERO-CAPABILITY','DETECTOR-NEGATIVE')
SCHEMAS=('numeric_pair','approval_matrix','invalid_source','v5_applicability')
FILES=('commands_m1.json','scenarios_m1.json','contract_inventory_m1.json','source_manifest_m1.json')
NORMATIVE=(PLAN,'docs/reviews/v25-m1-pgnum-adjudication-2026-11-09.md',
 'docs/reviews/v25-m1-anchor-recovery-adjudication-2026-11-09.md',
 'docs/reviews/v25-m1-v5-count-adjudication-2026-11-09.md')


def _generator():
    spec=importlib.util.spec_from_file_location('p0_contract_generator',ROOT/'v25/vectors/generate_m1.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def expected():
    profile=json.loads(PROFILE.read_bytes());generator=_generator();rows={};original_ids={}
    def add(case_id,family,source,vector=None,original_id=None,seed=None,role='business'):
        require(case_id not in rows,'p0_case_id_duplicate')
        original_ids[case_id]=original_id
        rows[case_id]=dict(id=case_id,family=family,source=source,milestones=['M1'],lanes=['reference','rust_target'],
            seeds=[] if seed is None else [seed],input_vector=vector,expected_case_count=1,
            applicability=role,required_observations=['exact_identity','original_stage_reason','all_bytes_when_applicable'],
            expected_postconditions=['no_skip','no_undeclared_difference'],status='required')
    deterministic=[];numeric=[];nonnumeric=[]
    for case_id,_,family in generator.deterministic_sources():
        add(case_id,family,'v25/vectors/generate_m1.py','v25/vectors/v6/canonical/pg_numeric.json',case_id)
        deterministic.append(case_id);numeric.append(case_id)
        if family=='NONNUMERIC-LIMITS':nonnumeric.append(case_id)
    for seed in (0,1,25):
        for index in range(4096):
            for shape in ('scalar','descriptor'):
                case_id=f'SEED-{seed}-{index:04}-{shape}';numeric.append(case_id)
                add(case_id,'NUMERIC-DOMAIN','v25/vectors/generate_m1.py','v25/vectors/v6/canonical/pg_numeric.json',case_id,seed)
    approval=[]
    for index in range(len(TOKENS)):
        for origin in ('O','R'):
            for digest in ('H','P'):
                case_id=f'APPROVAL-{index:02}-{origin}-{digest}';approval.append(case_id)
                add(case_id,'APPROVAL-MATRIX','v25/harness/m1_pgnum_gate.py','v25/vectors/v6/registry/pg_numeric_identity.json',case_id)
    for case_id in profile['raw']:add(case_id,'SQL-LIFECYCLE','v25/harness/m1_pgnum_probe.py',original_id=case_id)
    journal=[r[0] for r in journal_sources()]
    for case_id in journal:add(case_id,'JOURNAL-READ','v25/harness/m1_p0_supplements.py','v25/vectors/v6/journal/p0_reader.json',case_id)
    phase=[r['id'] for r in phase_contract()['cases']]
    for case_id in phase:add(case_id,'TICKET-EOF','v25/harness/m1_p0_supplements.py','v25/vectors/v6/deltas/p0_phase.json',case_id)
    ipc=['IPC:'+operation for operation in OPERATIONS]
    for case_id in ipc:add(case_id,'IPC-SCHEMA','v25/harness/m1_ipc_schema.py','v25/vectors/v6/ipc/argument_schema.json',case_id[4:])
    for name in SCHEMAS:add('SCHEMA:'+name,'CASE-SCHEMA','v25/harness/m1_p0_schemas.py','v25/vectors/v6/pgnum-cases.schema.json',name,role='schema_metadata')
    for case_id in ('BOOTSTRAP-SCHEMA','SNAPSHOT-SCHEMA'):
        add(case_id,'IPC-SCHEMA','v25/harness/m1_bootstrap_schema.py','v25/vectors/v6/ipc/bootstrap_registry.schema.json',role='schema_metadata')
    for case_id in profile['bootstrap_positive']:add(case_id,'APPROVAL-MATRIX','v25/tests/test_m1_bootstrap_schema.py',original_id=case_id)
    for case_id in profile['codec_isolation']:add(case_id,'CODEC-ISOLATION','v25/tests/test_m1_codec_isolation.py','v25/vectors/v6/wire/p0_codec_isolation.json',case_id)
    negatives=[]
    for group in ('detector','approval_source','bootstrap_negative','capability_negative','v5_negative','index_negative'):
        for original in profile[group]:
            case_id='DETECTOR:'+group+':'+original;negatives.append(case_id)
            add(case_id,'DETECTOR-NEGATIVE','v25/tests/fixtures/m1_p0_case_ids.json',original_id=original)
    v5=[];index_raw=(ROOT/'v25/vectors/v5/index.json').read_bytes()
    require(len(index_raw)==INDEX_SIZE and sha256(index_raw)==INDEX_SHA,'p0_contract_v5_index')
    for file in json.loads(index_raw)['files']:
        path=file['path'];raw=(ROOT/'v25/vectors/v5'/path).read_bytes()
        require(sha256(raw)==file['sha256'] and len(raw)==file['size'],'p0_contract_v5_payload')
        data=[json.loads(line) for line in raw.splitlines()] if path.endswith('.jsonl') else json.loads(raw)
        for pointer,original,_ in case_rows(path,data):
            case_id='V5:'+path+'#'+pointer;v5.append(case_id)
            add(case_id,'V5-APPLICABILITY','v25/vectors/v5/'+path,'v25/vectors/v6/v5-applicability.json',original)
    add('V5-INDEX-INTEGRITY','V5-INTEGRITY','v25/vectors/v5/index.json','v25/vectors/v6/v5-applicability.json',role='integrity_metadata')
    add('ANCHOR-PRE-A1-ALL','PRESERVATION','v25/tests/test_m1_anchor_recovery.py',role='fixture_integrity')
    # The original M1 family tables are normative target obligations. They are
    # required, never reported as product executions by the P0 reference gate.
    text=(ROOT/PLAN).read_text().split('### 3.13 M1 测试规格',1)[1].split('### 3.14',1)[0]
    target={}
    for name,command in [('test_contracts.py','M1-CONTRACTS'),('test_pump.py','M1-PUMP'),
                         ('test_sql_boundary.py','M1-SQL'),('test_languages.py','M1-LANGUAGES')]:
        section=text.split('#### `'+name+'`',1)[1].split('\n#### ',1)[0]
        ids=re.findall(r'^\| `([A-Z0-9-]+)` \|',section,re.M)
        require(ids,'p0_target_family_empty');target[command]=[]
        for family in ids:
            case_id='M1-TARGET:'+family;target[command].append(case_id)
            add(case_id,family,'v25/tests/'+name,role='product_stage_target')
    for command in COMMANDS:
        if command not in target:
            case_id='M1-TARGET:'+command;target[command]=[case_id]
            add(case_id,command,'v25/harness/m1_build.py',role='product_stage_target')
    families={
      'SOURCE-CHAIN':numeric+[case for case in profile['raw'] if case.startswith('RAW-')],
      'NUMERIC-DOMAIN':[x for x in numeric if x not in nonnumeric],
      'PG-BOUNDARY':deterministic,
      'IDENTITY-BYTES':numeric+approval,
      'APPROVAL-MATRIX':approval+profile['bootstrap_positive']+['SNAPSHOT-SCHEMA'],
      'SQL-LIFECYCLE':approval+profile['raw'],
      'NONNUMERIC-LIMITS':nonnumeric+profile['codec_isolation'],
      'CODEC-ISOLATION':numeric+journal+profile['codec_isolation']+v5,
      'ZERO-CAPABILITY':profile['raw']+['DETECTOR:capability_negative:'+x for x in profile['capability_negative']],
      'DETECTOR-NEGATIVE':negatives,
    }
    families={name:sorted(set(families[name])) for name in FAMILIES}
    responsibility={command:set(target[command]) for command in COMMANDS}
    for command,names in {
      'M1-PREFLIGHT':['SOURCE-CHAIN','PG-BOUNDARY','ZERO-CAPABILITY'],
      'M1-VECTORS':list(FAMILIES),
      'M1-CONTRACTS':['SOURCE-CHAIN','NUMERIC-DOMAIN','PG-BOUNDARY','IDENTITY-BYTES','APPROVAL-MATRIX','NONNUMERIC-LIMITS','CODEC-ISOLATION'],
      'M1-SQL':['SQL-LIFECYCLE','SOURCE-CHAIN','ZERO-CAPABILITY'],
      'M1-PRESERVATION':['CODEC-ISOLATION'],
      'M1-RUNNER-CONTRACT':['DETECTOR-NEGATIVE'],
    }.items():
        for name in names:responsibility[command].update(families[name])
    extras=ipc+phase+['SCHEMA:'+x for x in SCHEMAS]+['BOOTSTRAP-SCHEMA','SNAPSHOT-SCHEMA','V5-INDEX-INTEGRITY']
    responsibility['M1-VECTORS'].update(extras)
    responsibility['M1-PRESERVATION'].update(v5+['V5-INDEX-INTEGRITY','ANCHOR-PRE-A1-ALL'])
    responsibility['M1-PUMP'].update(ipc+phase+profile['bootstrap_positive'])
    responsibility['M1-RUNNER-CONTRACT'].update(extras)
    commands=[]
    for index,command in enumerate(COMMANDS):
        script={'M1-CONTRACTS':'v25/tests/test_contracts.py','M1-PUMP':'v25/tests/test_pump.py',
                'M1-SQL':'v25/tests/test_sql_boundary.py','M1-LANGUAGES':'v25/tests/test_languages.py'}.get(command)
        argv=[script] if script else ['v25/harness/m1_build.py','--command-id',command]
        commands.append(dict(id=command,milestone='M1',group='M1',argv=argv,environment_profile='offline_gate_fake',
            expected_exit=0,required_case_ids=sorted(responsibility[command]),
            dependencies=list(COMMANDS[:index]),timeout_s=1800))
    common=dict(v=1,product_execution_enabled=False,scope='P0 frozen target contract; no product command executed')
    command_doc=dict(format='v25-m1-commands',**common,commands=commands)
    scenario_doc=dict(format='v25-m1-scenarios',**common,scenarios=[rows[k] for k in sorted(rows)])
    inventory=dict(format='v25-m1-contract-inventory',**common,families=families,case_schemas=list(SCHEMAS),
        case_profile_sha256=sha256(PROFILE.read_bytes()),primary_approval_ids=approval[:24],extra_approval_ids=approval[24:],
        primary_expected=dict(accepted=16,rejected=8),seed_profiles=[generator.seed_profile(s) for s in (0,1,25)],
        v5=dict(payload_files=30,index_files=1,physical_files=31,business_case_ids=v5,index_integrity_id='V5-INDEX-INTEGRITY'),
        command_case_ids={row['id']:row['required_case_ids'] for row in commands},
        case_source={k:dict(source=row['source'],input_vector=row['input_vector'],original_case_id=original_ids[k]) for k,row in rows.items()},
        normative_documents=list(NORMATIVE))
    return dict(zip(FILES,(command_doc,scenario_doc,inventory,source_contract())))


def source_contract():
    source=json.loads((ROOT/'v25/gate/source_manifest.json').read_bytes());source['format']='v25-m1-source'
    source['include']+=list(NORMATIVE)+['v25/vectors/v6/**/*.json','v25/tests/fixtures/pgnum_probe/Cargo.toml','v25/tests/fixtures/pgnum_probe/Cargo.lock']
    source['normative_documents']+=list(NORMATIVE)
    return source


def validate(documents, *, expected_documents=None):
    require(set(documents)==set(FILES),'p0_manifest_file_set')
    expected_docs=expected() if expected_documents is None else expected_documents
    commands=documents[FILES[0]]['commands'];scenarios=documents[FILES[1]]['scenarios'];inventory=documents[FILES[2]]
    ids={r['id'] for r in scenarios}
    require(len(ids)==len(scenarios),'p0_scenario_duplicate')
    require(tuple(r['id'] for r in commands)==COMMANDS,'p0_command_exact')
    require(set(inventory['families'])==set(FAMILIES) and all(inventory['families'].values()),'p0_family_exact')
    require(set(inventory['case_schemas'])==set(SCHEMAS) and len(inventory['case_schemas'])==len(SCHEMAS),'p0_schema_exact')
    for file in FILES[:3]:require(documents[file]['product_execution_enabled'] is False,'p0_product_disabled')
    require(set(inventory['command_case_ids'])==set(COMMANDS),'p0_inventory_command_exact')
    covered=set()
    for row in commands:
        cases=row['required_case_ids']
        require(len(cases)==len(set(cases)),'p0_command_case_duplicate')
        require(set(cases)<=ids and cases==inventory['command_case_ids'][row['id']],
                'p0_command_scenario_inventory_binding')
        covered.update(cases)
    require(covered==ids,'p0_scenario_responsibility_coverage')
    for family,members in inventory['families'].items():
        require(len(members)==len(set(members)) and set(members)<=ids,'p0_family_scenario_binding')
    for index,row in enumerate(commands):
        require(row['expected_exit']==0,'p0_command_exit')
        require(row['dependencies']==list(COMMANDS[:index]),'p0_command_dependencies')
    require(inventory['primary_approval_ids']==[f'APPROVAL-{i:02}-{o}-{d}' for i in range(6) for o in ('O','R') for d in ('H','P')],'p0_primary_approval_set')
    require(inventory['primary_expected']==dict(accepted=16,rejected=8),'p0_primary_acceptance')
    require(inventory['seed_profiles']==[_generator().seed_profile(s) for s in (0,1,25)],'p0_seed_profile')
    business=inventory['v5']['business_case_ids']
    require(set(business)=={r['id'] for r in scenarios if r['family']=='V5-APPLICABILITY'} and len(business)==len(set(business)),'p0_v5_business_set')
    require({k:inventory['v5'][k] for k in ('payload_files','index_files','physical_files')}==dict(payload_files=30,index_files=1,physical_files=31),'p0_v5_counts')
    require(canonical(documents[FILES[3]])==canonical(source_contract()),'p0_source_contract')
    for name in FILES:
        require(canonical(documents[name])==canonical(expected_docs[name]),'p0_manifest_exact:'+name)
    return len(ids)


def p0_source_identity(manifest=None):
    require(not (ROOT/'v25/rust').exists(),'p0_formal_workspace_forbidden')
    source=source_contract() if manifest is None else manifest
    require(source['format']=='v25-m1-source' and canonical(source)==canonical(source_contract()),'p0_source_contract')
    # Format dispatch only. All expansion, duplicate/symlink/case/missing and
    # normative checks are the unchanged original strict implementation.
    adapted=deepcopy(source);adapted['format']='v25-m0-source'
    return source_identity(adapted,manifest_path='v25/gate/source_manifest_m1.json')
