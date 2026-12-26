"""P0 reference validators and detector negatives; never M1 acceptance."""
from __future__ import annotations
import argparse
from copy import deepcopy
from dataclasses import replace
import importlib.util
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from v25.harness.common import ContractError,EvidenceStore,canonical,clean_env,sha256
from v25.harness.m1_pgnum_probe import files_identity,require,ProbeClient,build_probe,PROBE,SOURCES
from unittest.mock import patch
import v25.harness.m1_pgnum_probe as probe_module
from v25.harness.m1_pgnum_reference import exact_text
from v25.harness.m1_pgnum_gate import (FrozenApproval,RawPin,freeze_approvals,approval_document,
    old_chain,validate_approval,negative_sources,TOKENS,INPUTS as MATRIX_INPUTS,load_approvals,batch_document,
    construction_code,ReferenceApprovalBatch)
from v25.harness.m1_ipc_schema import schemas,validate,parse_request,audit,UUID_PATTERN
from v24.host.journal import canonical_json
from v24.host.deepseek import _canonical as provider_canonical
from v24.host.canonical import strict_loads,CanonicalError

spec=importlib.util.spec_from_file_location('v25_m1_vector_generator',ROOT/'v25/vectors/generate_m1.py')
generator=importlib.util.module_from_spec(spec);spec.loader.exec_module(generator)

NEGATIVES=[]


def rejects(name,call,expected_reason=None):
    try: call()
    except (ContractError,CanonicalError) as exc:
        if expected_reason is not None: require(str(exc)==expected_reason,'negative_wrong_reason:'+name)
        NEGATIVES.append(dict(id=name,reason=str(exc)))
    else: raise ContractError('negative_escaped:'+name)


# Both public checking entry points use the same strict full-corpus validator.
numeric_row=generator.numeric_row
numeric_document=generator.numeric_document


def matrix_document(document,directory):
    trusted=ROOT/'v25/vectors/v6/registry/approval_source.json'
    batch,approvals=load_approvals(trusted)
    require(document['source_batch']==batch_document(batch) and
            document['approval_source_sha256']==sha256(trusted.read_bytes()),'matrix_snapshot_integrity')
    from v25.harness.m1_bootstrap_schema import validate_matrix_sources
    bootstrap_source=ROOT/'v25/vectors/v6/registry/bootstrap_approval_source.json'
    require(document['bootstrap_source_sha256']==sha256(bootstrap_source.read_bytes()),'matrix_bootstrap_source_identity')
    validate_matrix_sources(json.loads(bootstrap_source.read_bytes()),json.loads(batch.source_bytes))
    expected_ids={f'APPROVAL-{i:02}-{o}-{d}' for i in range(len(TOKENS)) for o in ('O','R') for d in ('H','P')}
    rows=document['cases'];require(len(rows)==len(expected_ids) and {r['id'] for r in rows}==expected_ids,'matrix_case_set')
    by_id={r['id']:r for r in rows}
    approved_by_id={json.loads(a.batch.source_bytes)[a.index]['id']:a for a in approvals}
    counts={method:0 for method in ('match_pin','match_tool')}
    for index,token in enumerate(TOKENS):
      for origin in ('O','R'):
       for digest_kind in ('H','P'):
        row=by_id[f'APPROVAL-{index:02}-{origin}-{digest_kind}']
        require((row['token'],row['origin'],row['digest_kind'])==(token,origin,digest_kind),'matrix_cell_binding')
        approval=approved_by_id[row['id']];candidate=approval_document(approval,row['target_capture_id'])
        require(all(row[k]==v for k,v in candidate.items()),'matrix_approval_not_independent')
        require(row['reference_fixture_closed_before_target'] is True,'matrix_reference_still_alive')
        pin=RawPin(row['target_capture_id'],bytes.fromhex(row['target_wire_hex']),bytes.fromhex(row['P_hex']),
                   bytes.fromhex(row['target_semantic_hex']),row['pin_digest'],tuple(row['target_descriptor_span']))
        current=dict(key=json.loads(pin.wire[1:])['items'][0]['key'],descriptor=json.loads(pin.semantic_bytes),
                     descriptor_digest=pin.digest)
        require(row['I_reader']==row['I'],'matrix_install_five_fields')
        require(len(document['manifest_sources'])==len(TOKENS) and
            sha256(bytes.fromhex(document['manifest_sources'][index]))==row['I']['manifest_digest'],'matrix_manifest_source_identity')
        a=bytes.fromhex(row['A_hex'])
        require(row['N_hex']==exact_text(a).hex(),'matrix_pg_source')
        from v24.host.canonical import pg_jsonb_text
        require(row['H_hex']==pg_jsonb_text(json.loads(a)).encode().hex(),'matrix_helper_source')
        for method in ('match_pin','match_tool'):
            old=old_chain(candidate,current,row['I_reader'],directory,method)
            new=validate_approval(approval,pin,row['I_reader'],directory,method)
            require(row['methods'][method]==dict(old=old,reference=new) and old==new,'matrix_original_behavior')
            if index<6:
                expected=(row['token'] in ('1','1.0','1.25') or row['token'] in ('-0.0','1e16') and row['origin']=='R')
                require((new['status']=='accepted')==expected,'matrix_required_cells')
                counts[method]+=new['status']=='accepted'
        from v24.host.registry import ApprovedTool,RegistryError
        try:
            ApprovedTool(key='p0.probe',descriptor=json.loads(bytes.fromhex(candidate['A_hex'])),
                descriptor_digest=candidate['D'],timeout_ms=5000,render=None,output_schema=None)
            tool=dict(status='accepted',stage='ApprovedTool',reason=None)
        except RegistryError as exc:
            tool=dict(status='rejected',stage='ApprovedTool',reason=construction_code(exc))
        tool['match_applicability']='not_applicable_v1_tool_is_not_registry_entry'
        require(row['tool_constructor']==tool,'matrix_tool_constructor')
        from v25.harness.m1_p0_schemas import schemas as case_schemas
        validate(case_schemas()['oneOf'][2],row)
    require(counts==dict(match_pin=16,match_tool=16),'matrix_actual_16_8')
    require(document['primary_cells']==24 and document['primary_accept']==16 and document['primary_reject']==8,
            'matrix_primary_profile')
    require(document['source_before']==document['source_after']==files_identity(ROOT,MATRIX_INPUTS),'matrix_source_drift')
    from v25.harness.m1_reference_capabilities import validate_capabilities
    capability=document['reference_capabilities']
    require(len(capability['probes'])==2,'matrix_capability_probe_set')
    for probe_capability in capability['probes']:
        validate_capabilities(dict(**probe_capability,python=capability['python']),mode='reader',expected_queries=len(TOKENS))
    return batch,approvals,rows


def numeric_negatives(document,cases):
    # Full-set checks exercise completeness. Row checks exercise bytes and
    # provenance even when an attacker recomputes unrelated outer file hashes.
    small=deepcopy(cases['NUMERIC-009'])
    source=bytes.fromhex(small['source']['hex'])
    for name,mutate in [
        ('lose_scale',lambda r:r['pg'].update(text_hex=b'1.23'.hex())),
        ('wire_version',lambda r:r['pg'].update(wire_hex='02'+r['pg']['wire_hex'][2:])),
        ('source_forged',lambda r:r['source'].update(hex=b'1.23'.hex(),sha256=sha256(b'1.23'))),
        ('view_category',lambda r:r['python_view'].update(category='int')),
        ('view_precision',lambda r:r['python_view'].update(canonical_hex=b'1.2300'.hex())),
        ('pg_sha_tamper',lambda r:r['pg'].update(sha256='0'*64)),
        ('extra_field',lambda r:r.update(unapproved=True)),
    ]:
        row=deepcopy(small);mutate(row);rejects(name,lambda r=row:numeric_row(r,source))
    for suffix in ('scalar','descriptor'):
        broken={**document,'cases':[r for r in document['cases'] if r['id']!=f'SEED-25-4095-{suffix}']}
        rejects('missing_seed_'+suffix,lambda b=broken:numeric_document(b))
    broken={**document,'seed_profiles':deepcopy(document['seed_profiles'])}
    broken['seed_profiles'][0]['patterns'][0]='7ff0000000000000'
    rejects('nonfinite_seed_substitution',lambda:numeric_document(broken))
    row=deepcopy(cases['SOURCE-nul']);row['pg']['sqlstate']='22P02'
    rejects('sqlstate_tamper',lambda:numeric_row(row,b'"\\u0000"',family='NONNUMERIC-LIMITS'))
    from v25.harness.m1_reference_capabilities import validate_capabilities
    for name,field,value,reason in [
        ('numeric_process_nonzero','process',dict(process_forks=1,process_execs=0),'reference_process_zero'),
        ('numeric_canary_forged','canary',{},'reference_canary')]:
        broken=deepcopy(document['reference_capabilities']);broken[field]=value
        rejects(name,lambda b=broken:validate_capabilities(b,mode='numeric',expected_queries=len(cases)),reason)
    seed=deepcopy(cases['SEED-0-0000-scalar']);seed['source']['binary64_bits']='0000000000000000'
    original=cases['SEED-0-0000-scalar']
    rejects('binary64_source_bits',lambda:numeric_row(seed,bytes.fromhex(original['source']['hex']),
        bits=original['source']['binary64_bits'],seed=0,shape='scalar'))


def example(schema):
    if 'oneOf' in schema:return example(schema['oneOf'][0])
    if 'anyOf' in schema:return example(schema['anyOf'][0])
    if 'const' in schema:return schema['const']
    if 'enum' in schema:return schema['enum'][0]
    t=schema.get('type')
    if t=='object':return {k:example(schema['properties'][k]) for k in schema.get('required',())}
    if t=='array':return []
    if t=='boolean':return True
    if t in ('integer','number'):return max(1,schema.get('minimum',1))
    if t=='null':return None
    if schema.get('pattern')==UUID_PATTERN:return '11111111-1111-1111-1111-111111111111'
    if schema.get('pattern')=='^[0-9a-f]{64}$':return '1'*64
    if schema.get('pattern')=='^(?:[0-9a-fA-F]{2})*$':return '22'*32 if schema.get('minLength')==64 else '7b7d'
    return 'test'


def ipc_tests():
    inventory=audit();frozen=json.loads((ROOT/'v25/vectors/v6/ipc/argument_schema.json').read_bytes())
    require(inventory==frozen,'ipc_inventory_drift')
    for operation,schema in schemas().items():
        request=dict(v=1,request_id='id-'+operation,operation=operation,args=example(schema))
        parsed,identity=parse_request(canonical(request));require(parsed==request,'ipc_positive')
        wrong=deepcopy(request);wrong['args']['dispatch_outcome']={}
        rejects('ipc-extra-'+operation,lambda r=wrong:parse_request(canonical(r)))
    from v24.host.worker import HostWorker
    token=dict(attempt=1,fence=1,owner='v25_fixture_service_login')
    require(HostWorker._fair_token(token)==token,'ipc_real_claim_token')
    validate(schemas()['lease_ok']['properties']['token'],token)
    base=dict(v=1,request_id='same',operation='respond',args=example(schemas()['respond']))
    base['args']['response']={'x':1}
    c=parse_request(canonical(base))[1]
    reordered=json.dumps(dict(reversed(list(base.items())))).encode()
    require(parse_request(reordered)[1]==c,'ipc_key_order_identity')
    for name,a,b in [('integer_float',1,1.0),('negative_zero',-0.0,0.0),('wide_integer',2**90,2**90+1)]:
        one=deepcopy(base);two=deepcopy(base);one['args']['response']={'x':a};two['args']['response']={'x':b}
        require(parse_request(canonical(one))[1]!=parse_request(canonical(two))[1],'ipc_distinct_'+name)
    omitted=dict(v=1,request_id='same',operation='poll',args={'run_id':base['args']['run_id']})
    explicit=deepcopy(omitted);explicit['args']['after_revision']=0
    require(parse_request(canonical(omitted))[1]!=parse_request(canonical(explicit))[1],'ipc_defaults_identity')
    for name,raw in [('duplicate',b'{"v":1,"v":1}'),('constant',canonical(base).replace(b'"x":1',b'"x":NaN')),
        ('overflow',canonical(base).replace(b'"x":1',b'"x":1e999')),
        ('surrogate',canonical(base).replace(b'"x":1',b'"x":"\\ud800"')),
        ('utf8',b'\xff'),('too_large',b' '*(16*1024*1024+1))]:
        rejects('ipc-'+name,lambda r=raw:parse_request(r))
    for operation,field,value,reason in [
        ('run_once','scope','bad','ipc_schema_pattern'),
        ('run_until_idle','max_rounds',True,'ipc_schema_type'),
        ('run_until_idle','max_rounds',-1,'ipc_schema_range'),
        ('install','manifest_bytes','f','ipc_schema_pattern'),
        ('install','artifact_digest','1'*63,'ipc_schema_length'),
        ('fiber_control','action','suspend','ipc_schema_enum'),
        ('scope_control','realm_routes',None,'ipc_schema_union'),
        ('poll','run_id',None,'ipc_schema_type'),
    ]:
        args=example(schemas()[operation]);args[field]=value
        rejects('ipc-type-'+operation+'-'+field+'-'+reason,lambda a=args,o=operation:validate(schemas()[o],a),reason)
    args=example(schemas()['run_once']);args.pop('scope')
    rejects('ipc-missing-required',lambda:validate(schemas()['run_once'],args),'ipc_schema_required')
    for name,mutation,reason in [
        ('weaken_digest',lambda s:s['install']['properties']['artifact_digest'].pop('minLength'),'ipc_artifact_digest_contract'),
        ('swap_fields',lambda s:s['poll'].update(properties=dict(reversed(list(s['poll']['properties'].items())))),'ipc_sql_field_order'),
        ('worker_default',lambda s:s['prepare']['properties']['fair'].update(default=True),'ipc_worker_default')]:
        changed=schemas();mutation(changed)
        rejects('ipc-binding-'+name,lambda s=changed:audit(s),reason)
    for value in (1,1.0,-0.0,2**90,{'雪':'é'},[1e-5,1e16]):
        require(canonical(value)==canonical_json(value).encode(),'ipc_python_canonical_crosscheck')
    return dict(operations=32,production_templates=12,raw_rpc_sites=15,stats_fields=20)


def probe_input_and_cleanup_negatives(store):
    with tempfile.TemporaryDirectory(prefix='v25-p0-probe-negatives-') as temporary:
        scratch=Path(temporary);source=scratch/PROBE
        for name in SOURCES:
            target=source/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((ROOT/PROBE/name).read_bytes())
        extra=source/'build.rs';extra.write_text('fn main(){}')
        with patch.object(probe_module,'ROOT',scratch):
            rejects('probe_implicit_build_input',lambda:build_probe(store,scratch/'build'),'probe_unregistered_build_input')
        extra.unlink();extra=source/'extra';extra.symlink_to(source/'Cargo.toml')
        with patch.object(probe_module,'ROOT',scratch):
            rejects('probe_implicit_source_symlink',lambda:build_probe(store,scratch/'build'),'probe_source_symlink')
        for name,payload in [('invalid_ready',b'{"ready":false,"connections_opened":2}'),('malformed',b'{'),('eof',b'')]:
            fake=scratch/('fake-'+name)
            fake.write_text('#!'+sys.executable+'\nimport sys\nsys.stdin.buffer.readline()\nsys.stdout.buffer.write('+repr(payload+b'\n' if payload else payload)+')\nsys.stdout.buffer.flush()\n')
            fake.chmod(0o700)
            from v25.harness.m1_reference_capabilities import register_probe
            register_probe(fake,store)
            client=ProbeClient.__new__(ProbeClient)
            try: client.__init__(fake,dict(admin='',service=''),scratch/'unused.sock')
            except (ContractError,ValueError):
                require(client.closed and client.process.poll() is not None and
                    all(p.closed for p in (client.process.stdin,client.process.stdout,client.process.stderr)),
                    'probe_bootstrap_cleanup_failed')
                NEGATIVES.append(dict(id='probe_bootstrap_'+name,reason='constructor_rejected_and_process_reaped'))
            else: raise ContractError('probe_bootstrap_negative_escaped')


def isolation_and_int_profiles(store):
    # Real subprocesses freeze default, environment override, and runtime
    # override separately; no parent limit is disabled to make a case pass.
    script='''import json,sys
m=[]
for n in (639,640,641,4299,4300,4301):
 try:
  v=json.loads("7"*n);s=json.dumps(v);m.append([n,"accepted",len(s)])
 except ValueError:m.append([n,"ValueError",None])
print(json.dumps({"limit":sys.get_int_max_str_digits(),"cases":m}))
'''
    observations=[]
    for name,environment_value,args,limit in [('default',None,[],4300),('environment','640',[],640),
          ('runtime_override','640',['-X','int_max_str_digits=0'],0)]:
        env=clean_env();env.pop('PYTHONINTMAXSTRDIGITS',None)
        if environment_value is not None:env['PYTHONINTMAXSTRDIGITS']=environment_value
        from v25.harness.network_guard import guarded_command
        command=guarded_command([sys.executable,*args,'-c',script],env)
        result=subprocess.run(command.argv,env=env,capture_output=True,timeout=15)
        require(result.returncode==0 and not result.stderr,'int_profile_child')
        observed=json.loads(result.stdout);require(observed['limit']==limit,'int_profile_limit')
        for n,status,length in observed['cases']:
            expected='accepted' if limit==0 or n<=limit else 'ValueError'
            require(status==expected and (length==n if status=='accepted' else length is None),'int_profile_boundary')
        # Replay every accepted PG row under this actual Python profile. The
        # child directly calls frozen json.loads/canonical_json, not semantic_view.
        replay='''import json,sys
from v24.host.journal import canonical_json
with open(sys.argv[1],"rb") as f: document=json.load(f)
views={}
for row in document["cases"]:
 if row["pg"]["status"]!="accepted": continue
 raw=bytes.fromhex(row["pg"]["text_hex"])
 try: value=json.loads(raw)
 except (ValueError,RecursionError,UnicodeError) as e:
  views[row["id"]]=dict(status="rejected",category=None,canonical_hex=None,failure_phase="python_decode",error=type(e).__name__);continue
 try: encoded=canonical_json(value).encode()
 except (ValueError,RecursionError,UnicodeError) as e:
  views[row["id"]]=dict(status="rejected",category=None,canonical_hex=None,failure_phase="python_canonical_encode",error=type(e).__name__);continue
 kind=type(value).__name__
 if isinstance(value,dict) and "tool" in value: kind=type(value["tool"]["parameters"]["properties"]["x"]["default"]).__name__
 views[row["id"]]=dict(status="accepted",category=kind,canonical_hex=encoded.hex(),failure_phase=None,error=None)
print(json.dumps(dict(limit=sys.get_int_max_str_digits(),views=views),sort_keys=True))
'''
        vector=ROOT/'v25/vectors/v6/canonical/pg_numeric.json'
        command=guarded_command([sys.executable,*args,'-c',replay,vector],env)
        result=subprocess.run(command.argv,cwd=ROOT,env=env,capture_output=True,timeout=180)
        require(result.returncode==0 and not result.stderr,'int_profile_corpus_child')
        replayed=json.loads(result.stdout);document=json.loads(vector.read_bytes())
        expected={r['id']:r['python_view'] for r in document['cases'] if r['pg']['status']=='accepted'}
        require(replayed['limit']==limit and set(replayed['views'])==set(expected),'int_profile_full_case_set')
        if name=='default': require(replayed['views']==expected,'int_profile_default_independent_oracle')
        artifact=store.write('integer-profile-'+name+'.json',result.stdout,raw=True)
        observations.append(dict(name=name,environment_value=environment_value,runtime_args=args,**observed,
            full_pg_accepted_cases=len(expected),artifact=artifact,profile_sha256=command.profile_sha256))
    for value in (1,1.0,-0.0,2**90,1e-5,1e16,{'雪':1.25}):
        require(canonical_json(value)==provider_canonical(value),'python_provider_isolation')
    for raw in ('1.0','-0','9007199254740992','"\\ud800"','{"x":1,"x":2}'):
        rejects('J-isolation-'+sha256(raw.encode())[:8],lambda r=raw:strict_loads(r))
    store.write('integer-profiles.json',dict(observations=observations))
    return observations


from v25.harness.m1_reference_capabilities import ReferenceAudit,python_observation,validate_python


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--evidence-dir',type=Path,required=True)
    parser.add_argument('--capability-report',type=Path,required=True);parser.add_argument('--raw-report',type=Path,required=True)
    args=parser.parse_args();store=EvidenceStore(args.evidence_dir)
    numeric=json.loads((ROOT/'v25/vectors/v6/canonical/pg_numeric.json').read_bytes())
    cases=numeric_document(numeric);numeric_negatives(numeric,cases)
    matrix=json.loads((ROOT/'v25/vectors/v6/registry/pg_numeric_identity.json').read_bytes())
    from v25.harness.m1_p0_schemas import schemas as case_schema_factory
    case_schema=case_schema_factory()
    for name,index,mutate in [
        ('case_schema_accepted_reason',2,lambda r:r['methods']['match_pin']['old'].update(reason='descriptor_mismatch')),
        ('case_schema_rejected_reason_missing',2,lambda r:r['methods']['match_pin']['old'].update(status='rejected')),
        ('case_schema_constructor_phase',2,lambda r:r['methods']['match_pin']['old'].update(stage='ApprovedAdapter')),
        ('case_schema_tool_reason',2,lambda r:r['tool_constructor'].update(reason='constructor_descriptor_digest_mismatch')),
        ('case_schema_view_status',0,lambda r:r['python_view'].update(status='not_returned')),
        ('case_schema_span_length',0,lambda r:r['pg']['descriptor_span'].append(1)),
    ]:
        row=deepcopy(matrix['cases'][0] if index==2 else next(r for r in numeric['cases'] if r['kind']=='numeric_pair'))
        mutate(row);rejects(name,lambda r=row,i=index:validate(case_schema['oneOf'][i],r),
            'ipc_schema_items' if name=='case_schema_span_length' else 'ipc_schema_union')
    row=deepcopy(next(r for r in numeric['cases'] if r['kind']=='invalid_source'))
    row['python_view']=deepcopy(next(r for r in numeric['cases'] if r['kind']=='numeric_pair')['python_view'])
    rejects('case_schema_invalid_view',lambda:validate(case_schema['oneOf'][1],row),'ipc_schema_const')
    with tempfile.TemporaryDirectory(prefix='v25-p0-reference-validator-') as tmp:
        directory=Path(tmp)
        batch,approvals,rows=matrix_document(matrix,directory)
        first=rows[0];pin=RawPin(first['target_capture_id'],bytes.fromhex(first['target_wire_hex']),
            bytes.fromhex(first['P_hex']),bytes.fromhex(first['target_semantic_hex']),first['pin_digest'],
            tuple(first['target_descriptor_span']))
        source_negatives=negative_sources(approvals[0],pin,first['I_reader'],directory)
        from v25.harness.m1_bootstrap_schema import validate_matrix_sources
        source=json.loads((ROOT/'v25/vectors/v6/registry/bootstrap_approval_source.json').read_bytes())
        candidates=json.loads(batch.source_bytes)
        for name,mutation in [
            ('matrix_bootstrap_source_missing',lambda d:d['cases'].pop()),
            ('matrix_bootstrap_source_tamper',lambda d:d['cases'][0].update(digest='0'*64)),
            ('matrix_rejected_proposal_cannot_acquire_snapshot',lambda d:next(r for r in d['cases'] if r['constructor_status']=='rejected').update(snapshot=d['cases'][0]['snapshot']))]:
            changed=deepcopy(source);mutation(changed)
            rejects(name,lambda d=changed:validate_matrix_sources(d,candidates),'snapshot_matrix_source_binding')
        changed=deepcopy(matrix);changed['cases']=changed['cases'][:-1]
        rejects('matrix_missing_case',lambda:matrix_document(changed,directory))
        changed=deepcopy(matrix);changed['cases'][12]['methods']['match_pin']['reference']['status']='accepted'
        rejects('matrix_original_reject_bypass',lambda:matrix_document(changed,directory),'matrix_original_behavior')
        changed=deepcopy(matrix);changed['cases'][0]['D']='0'*64
        rejects('matrix_approval_digest_tamper',lambda:matrix_document(changed,directory),'matrix_approval_not_independent')
        for field,value,reason in [('tool_constructor',{},'matrix_tool_constructor'),('token','1.25','matrix_cell_binding')]:
            changed=deepcopy(matrix);changed['cases'][0][field]=value
            rejects('matrix_tamper_'+field,lambda d=changed:matrix_document(d,directory),reason)
        changed=deepcopy(numeric);changed['cases'][100]['pg'].update(status='rejected',text_hex=None,wire_hex=None,sqlstate='22003')
        rejects('numeric_false_rejection',lambda:numeric_document(changed),'ipc_schema_const')
    from v25.tests.test_m1_bootstrap_schema import run as check_bootstrap
    bootstrap=check_bootstrap(store)
    from v25.tests.test_m1_codec_isolation import run as check_codec_isolation
    codec_isolation=check_codec_isolation(store)
    from v25.harness.m1_p0_supplements import check as check_supplements
    from v25.harness.m1_p0_schemas import schemas as case_schemas
    require(json.loads((ROOT/'v25/vectors/v6/pgnum-cases.schema.json').read_bytes())==case_schemas(),'pgnum_schema_drift')
    supplements=check_supplements(store)
    ipc=ipc_tests()
    # Git integrity/manifest/runner checks are metadata detector infrastructure,
    # not reference execution. Keep the strict process window on the actual
    # probe and full-corpus Python children; never grant it arbitrary git/python.
    with ReferenceAudit() as execution_audit:
        probe_input_and_cleanup_negatives(store)
        profiles=isolation_and_int_profiles(store)
        execution_observation=python_observation()
    validate_python(execution_observation)
    from v25.harness.m1_p0_index import check as check_index
    index=check_index(store)
    # Independently executed reports are mandatory inputs, bound by path/hash;
    # reference validation does not silently substitute an advertised profile.
    evidence_root=Path(args.capability_report).resolve()
    capability_report=json.loads(evidence_root.read_bytes())
    raw_path=Path(args.raw_report).resolve();raw_report=json.loads(raw_path.read_bytes())
    require(capability_report['status']=='PASS' and raw_report['status']=='PASS','p0_actual_capability_raw_status')
    from v25.harness.m1_reference_capabilities import validate_capabilities
    validate_capabilities(dict(sql=capability_report['sql'],process=capability_report['process'],canary=capability_report['canary'],
        python=capability_report['python_audit']),mode='reader',expected_queries=1)
    require(len(raw_report['reference_capabilities'])==5,'p0_actual_raw_probe_count')
    for capability in raw_report['reference_capabilities']:
        validate_capabilities(capability,mode='reader',expected_queries=capability['sql']['executed_query_count'])
    require(len(NEGATIVES)==len({row['id'] for row in NEGATIVES}),'detector_negative_id_duplicate')
    profile=json.loads((ROOT/'v25/tests/fixtures/m1_p0_case_ids.json').read_bytes())
    for group,actual in dict(detector=[r['id'] for r in NEGATIVES],approval_source=source_negatives,
         bootstrap_positive=bootstrap['positive_cases'],bootstrap_negative=[r['id'] for r in bootstrap['negative_cases']],
         codec_isolation=codec_isolation['cases'],v5_negative=[r['id'] for r in supplements['negative_cases']],index_negative=index['negative_cases'],
         capability_negative=[r['id'] for r in capability_report['negative_cases']],raw=raw_report['cases']).items():
        require(len(actual)==len(set(actual)) and set(actual)==set(profile[group]),'p0_required_case_profile:'+group)
    from v25.tests.test_m1_p0_contracts import run as check_contracts
    contracts=check_contracts(store)
    report=dict(format='v25-m1-p0-reference-validator',v=1,status='PASS',exit=0,milestone_acceptance=False,p0_complete=False,
        capability_artifact=dict(path=str(evidence_root),sha256=sha256(evidence_root.read_bytes())),
        raw_artifact=dict(path=str(raw_path),sha256=sha256(raw_path.read_bytes())),
        numeric_cases=len(cases),seed_shapes=24576,approval_cells=32,primary_cells=24,primary_accept=16,primary_reject=8,
        detector_negatives=NEGATIVES,source_negatives=source_negatives,ipc=ipc,integer_profiles=profiles,
        reference_capabilities=execution_observation,v6_index=index,target_contracts=dict(command_ids=contracts['command_ids'],scenario_cases=contracts['scenario_cases'],negative_cases=contracts['negative_cases']),bootstrap_schema=dict(positive_cases=len(bootstrap['positive_cases']),negative_cases=len(bootstrap['negative_cases'])),
        remaining=['P0 independent closeout/review and coordinator release are recorded separately',
                   'Product Rust replay is A2/A4/B3, full M1 execution is G',
                   'PG18.4 source/version files verified; archive/runtime historical linkage not independently reverified'])
    store.write('reference-validation.json',report)
    print(json.dumps({k:report[k] for k in ('status','numeric_cases','seed_shapes','approval_cells','ipc','p0_complete')}|
                     dict(detector_negatives=len(NEGATIVES),source_negatives=len(source_negatives))))
    return 0

if __name__=='__main__':raise SystemExit(main())
