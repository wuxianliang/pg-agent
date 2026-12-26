"""A3 frozen exact cases, independent real Python oracle, and IO postconditions.

Historical lines are never re-encoded for observations. All subprocesses are
launched by the stage builder with the reviewed OS guard/owned-group runner.
"""
from copy import deepcopy
import fcntl
import json
import os
from pathlib import Path
import random
import stat
import tempfile
from v24.host.journal import HostJournal, canonical_json, EVENT_TYPES
from v25.harness.common import canonical, sha256, private_file_excl, ContractError
from v25.harness.m1_a1_identity import require

ROOT=Path(__file__).resolve().parents[2]
FIXTURE='v25/tests/fixtures/m1_a3_cases.json'
QUERY_EFFECTS=['e','a','b','c','missing']; QUERY_RUNS=['r','other','missing']
# This order reconstructs the already approved Random(25) INDEX inputs.
# Never derive it from the hash-randomized Python frozenset.
INDEX_EVENTS=('effect_prepared','dispatch_started','command_committed','settlement_committed','dispatch_finished','command_prepared')
QUERY_EVENTS=('command_prepared','command_committed','effect_prepared','dispatch_started','dispatch_finished','settlement_committed')
LOCK_CASES=[dict(id='LOCK:python-holder-rust-contender',expected_error='JournalLocked',new_write=0),
    dict(id='LOCK:after-python-release',expected_error=None,same_inode=True,actual_python_read=True),
    dict(id='LOCK:rust-holder-python-contender',expected_error='JournalLocked',after_release_read=True)]

def fixture_bytes(path,raw):
    # Explicit raw historical fixtures include synthetic credential-shaped
    # keys. EvidenceStore stays strict; this is not its publication API.
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    try:
        with os.fdopen(fd,'wb',closefd=False) as stream: stream.write(raw);stream.flush();os.fsync(fd)
    finally: os.close(fd)

def line(record):
    return json.dumps(record,ensure_ascii=True,separators=(',',':'),allow_nan=True).encode()+b'\n'
def record(**changed):
    return dict(v=1,seq=1,event_type='effect_prepared',effect_id='e',request_digest='0'*64,payload={},**changed)
def changed_record(**changed):
    return dict(record(),**changed)
def append(event='effect_prepared',payload=None,**changed):
    return dict(event=event,effect='e',digest='0'*64,payload_hex=canonical(payload or {}).hex(),**changed)
def fault(operation,occurrence=1,action='fail'):
    return dict(operation=operation,occurrence=occurrence,action=action)
def points(values): return [list(map(ord,s)) for s in values]
def event_queries(journal,effect,records,raw_lines):
    rows=[]
    for event in QUERY_EVENTS:
        last=journal.last(event,effect)
        index=next((i for i,r in enumerate(records) if r is last),None)
        rows.append(dict(event=event,has=journal.has(event,effect),last=raw_lines[index] if index is not None else None))
    return rows

def snapshot(journal, raw):
    records=journal.records
    raw_lines=[b.hex() for b in raw.splitlines()]
    # Includes leading/trailing JSON whitespace: compare exact original lines.
    require(len(raw_lines)==len(records),'a3_python_line_count')
    queries=[]
    for effect in QUERY_EFFECTS:
        indexes=[i for i,r in enumerate(records) if r['effect_id']==effect]
        finishes=[i for i in indexes if records[i]['event_type']=='dispatch_finished']
        queries.append(dict(effect=list(map(ord,effect)),records=[raw_lines[i] for i in indexes],last=raw_lines[finishes[-1]] if finishes else None,has=bool(finishes),events=event_queries(journal,effect,records,raw_lines)))
    runs=[]
    for run in QUERY_RUNS:
        runs.append(dict(run=list(map(ord,run)),records=[raw_lines[i] for i,r in enumerate(records) if r.get('run_id')==run]))
    identities=[]
    for record in records:
        effect=record['effect_id'];run=record.get('run_id')
        identities.append(dict(effect=list(map(ord,effect)),events=event_queries(journal,effect,records,raw_lines),records=[raw_lines[i] for i,r in enumerate(records) if r['effect_id']==effect],
            run=list(map(ord,run)) if run is not None else None,run_records=[raw_lines[i] for i,r in enumerate(records) if r.get('run_id')==run] if run is not None else None))
    return dict(sequence=len(records),records=raw_lines,prepared=points(journal.prepared_without_dispatch()),pending=points(journal.pending_settlements()),unfinished=points(journal.unfinished_dispatches()),queries=queries,runs=runs,identities=identities)

def python_observe(spec):
    """Fixed top-level entry profile: strict UTF8 -> original json.loads -> validate."""
    with tempfile.TemporaryDirectory(prefix='v25-a3-python-') as temporary:
        parent=Path(temporary).resolve();parent.chmod(0o700);path=parent/'journal.jsonl'
        raw=bytes.fromhex(spec['source_hex']);fixture_bytes(path,raw)
        try: journal=HostJournal.open(path)
        except Exception as error:
            result=dict(error=type(error).__name__,retained_hex=path.read_bytes().hex())
        else:
            try:
                initial=snapshot(journal,path.read_bytes());appends=[]
                for call in spec.get('appends',[]):
                    payload=json.loads(bytes.fromhex(call['payload_hex']).decode('utf-8'))
                    claim=json.loads(bytes.fromhex(call['claim_hex']).decode('utf-8')) if call.get('claim_hex') else None
                    effect=bytes.fromhex(call['effect_hex']).decode() if 'effect_hex' in call else call['effect']
                    run=bytes.fromhex(call['run_hex']).decode() if 'run_hex' in call else call.get('run')
                    wrote=journal.append(call['event'],effect,call['digest'],payload,run_id=run,claim=claim)
                    appends.append(dict(hex=canonical_json(wrote).encode().hex()))
                result=dict(error=None,initial=initial,after=snapshot(journal,path.read_bytes()),appends=appends,retained_hex=path.read_bytes().hex())
            finally: journal.close()
        with path.open('rb') as stream: fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        return result

def specifications(coordinator=None):
    if coordinator is None: coordinator=json.loads((ROOT/'v25/tests/fixtures/m1_a3_reader_inputs.json').read_bytes())
    specs=[]
    def add(case_id,raw=b'',**fields): specs.append(dict(id=case_id,source_hex=raw.hex(),family='reader',**fields))
    v6=json.loads((ROOT/'v25/vectors/v6/journal/p0_reader.json').read_bytes())
    require(len(v6['cases'])==27,'a3_v6_exact_set')
    for row in v6['cases']: add(row['id'],bytes.fromhex(row['source_hex']))
    extra=[r for r in coordinator if r['id'].startswith('COORD-')]
    require(len(extra)==11,'a3_coordinator_exact_set')
    for row in extra: add(row['id'],bytes.fromhex(row['source_hex']))
    # All original v5 bytes are exercised as material, with only the named V1
    # classification correction. Sequence remains the actual original value.
    v5=json.loads((ROOT/'v25/vectors/v5/journal/records.json').read_bytes())
    for row in v5['cases']:
        if 'hex' in row['expected']: raw=bytes.fromhex(row['expected']['hex'])
        elif '$hex' in row['input']: raw=bytes.fromhex(row['input']['$hex'])
        else: raw=line(row['input'])
        add('V5:'+row['id'],raw)
        if 'hex' in row['expected']:
            seq=json.loads(raw)['seq']
            if seq>1:
                prefix=b''.join(line(changed_record(seq=n)) for n in range(1,seq))
                add('V5-CONTEXT:'+row['id'],prefix+raw)
    for key in ('v','seq','event_type','effect_id','request_digest','payload'):
        value=record();value.pop(key);add('READ:missing-'+key,line(value))
    for key,values in [('v',[False,0,2,None,'1',[],{}]),('seq',[False,0,2,None,'1',[],{},1.5]),
            ('event_type',[None,False,1,[],{},'dispatch_failed','settlement_conflict']),
            ('effect_id',[None,False,1,[],{},'']),('request_digest',[None,1,'','A'*64,'0'*63,'0'*65,'g'*64]),
            ('payload',[None,1,[],False]),('run_id',[None,1,{},[]]),('claim',[False,1,[], 'owner'])]:
        for i,value in enumerate(values): add('READ:type-'+key+'-'+str(i),line(changed_record(**{key:value})))
    add('READ:extra',line(changed_record(extra=True)))
    for root in ([],None,True,1,'x'): add('READ:root-'+type(root).__name__,line(root))
    raw=line(record())
    for byte in (9,11,12,28,29,30,31,32,133): add('READ:blank-'+str(byte),bytes([byte])+b'\n')
    add('READ:unicode-blank','\u00a0\n'.encode());add('READ:internal-bad',raw+b'{broken}\n'+line(changed_record(seq=3)))
    for tail in (b'\r',b'no-lf',b'\xff',b'{}',b' \t'):
        add('READ:tail-'+tail.hex(),raw+tail)
    add('READ:full-then-partial-internal-bad',raw+b'{bad}\n'+b'unfinished')
    add('READ:whitespace-json',b' \t'+raw[:-1]+b' \t\r\n')
    add('READ:escaped-duplicate',raw.replace(b'"v":1',b'"\\u0076":2,"v":1'))
    for length in (4299,4300,4301):
        add('READ:integer-'+str(length),raw.replace(b'"payload":{}',b'"payload":{"n":'+b'7'*length+b'}'))
    for depth in (9989,9990,9991,9992,9993,9994,9995,9996,9997,9998):
        add('READ:depth-'+str(depth),raw.replace(b'"payload":{}',b'"payload":{"x":'+b'['*depth+b'0'+b']'*depth+b'}'))
    # Interleaving and out-of-order lifecycles deliberately include started+
    # settled without finished, finished without prepared, and duplicates.
    names=INDEX_EVENTS
    histories=[[],[('b','effect_prepared'),('a','effect_prepared'),('b','effect_prepared'),('c','dispatch_finished'),('a','dispatch_started'),('a','settlement_committed'),('b','dispatch_finished'),('c','dispatch_started')],
        [('e','dispatch_started'),('e','settlement_committed')], [('e','dispatch_finished')]]
    rng=random.Random(25)
    histories += [[(rng.choice(['a','b','c','e']),rng.choice(names)) for _ in range(rng.randrange(1,65))] for _ in range(64)]
    for i,history in enumerate(histories):
        content=b''.join(line(changed_record(seq=n,event_type=event,effect_id=effect,run_id='r' if n%2 else 'other')) for n,(effect,event) in enumerate(history,1))
        add('INDEX:'+str(i),content)
    # Actual Python-produced bytes -> Rust; Rust append -> actual Python.
    for event in sorted(EVENT_TYPES):
        add('WRITE:compat-'+event,raw,appends=[append(event,{'business':{'wide':2**90,'float':-0.0,'unicode':'雪'}} ,run='r',claim_hex=canonical({'attempt':1,'fence':2,'owner':None}).hex())])
    add('WRITE:opaque-history',raw.replace(b'"payload":{}',b'"payload":{"x":NaN,"s":"\\ud800"}'),appends=[append('command_committed',{'value':1.0})])
    for op in ('parent_exists','parent_stat','open','fchmod','flock','fstat','seek_load','read','initial_fsync','parent_open','parent_fsync','parent_close'):
        add('FAULT:open-'+op,b'',family_override='fault-open',faults=[fault(op)],expected_error='JournalError')
    for op in ('ftruncate','tail_fsync'):
        add('FAULT:tail-'+op,raw+b'partial',family_override='fault-open',faults=[fault(op)],expected_error='JournalError')
    for op in ('seek_append','write','append_fsync','read_back'):
        add('FAULT:append-'+op,raw,family_override='fault-append',faults=[fault(op)],appends=[append()],expected_error='JournalError')
    add('FAULT:read-back-short',raw,family_override='fault-append',faults=[fault('read_back',action='short')],appends=[append()],expected_error='JournalCorrupt')
    add('FAULT:mkdir',b'',family_override='fault-open',faults=[fault('mkdir')],new_parent=True,new_file=True,expected_error='JournalError')
    add('FAULT:read-back-mismatch',raw,family_override='fault-append',faults=[fault('read_back',action='corrupt')],appends=[append()],expected_error='JournalCorrupt')
    add('FAULT:write-zero',raw,family_override='fault-append',faults=[fault('write',action='zero')],appends=[append()],expected_error='JournalError')
    add('FAULT:write-partial-error',raw,family_override='fault-append',faults=[fault('write',action='short'),fault('write',2)],appends=[append()],expected_error='JournalError')
    add('WRITE:short-completes',raw,appends=[append()],faults=[fault('write',action='short')])
    for op in ('unlock','close'):
        add('FAULT:cleanup-'+op,raw,family_override='cleanup',faults=[fault(op)])
    # Directory/new file behavior: preserve the initial-size criterion even if
    # trimming makes a nonempty file empty. Explicit mode failure is not repair.
    add('OPEN:new-directory',b'',new_parent=True,new_file=True)
    add('OPEN:existing-empty',b'')
    add('OPEN:trim-to-empty',b'partial')
    add('OPEN:file-mode-repair',raw,file_mode=0o644)
    for mode in (0o750,0o701,0o777): add('OPEN:bad-parent-'+oct(mode),raw,parent_mode=mode,family_override='parent-error',expected_error='JournalError')
    # Secrets win over encoder failures: no nonfinite/surrogate encoding may
    # obscure credential-shaped data. Secret values are synthetic fixtures.
    for i,payload in enumerate([{'api'+'_key':'fixture'},{'x':[{'Auth'+'orization':'fixture'}]},{'x':'postgres'+':'+'//fixture'},{'x':'POSTGRESQL'+':'+'//fixture'},{'x':'bearer'+'\u001cfixture'},{'x':'Bearer'+'\u00a0fixture'},{'x':'poſtgres'+':'+'//fixture'}, {'x':float('nan'),'Auth'+'orization':'fixture'},{'x':'\ud800','dsn':'fixture'}]):
        add('SECRET:'+str(i),raw,family_override='reject-write',appends=[append(payload={})|{'payload_hex':json.dumps(payload,ensure_ascii=True,allow_nan=True).encode().hex()}],expected_error='JournalError',expected_reason='journal_secret')
    for i,payload in enumerate([{'x':float('nan')},{'x':float('inf')},{'x':'\ud800'}]):
        add('ENCODE:'+str(i),raw,family_override='reject-write',appends=[append()|{'payload_hex':json.dumps(payload,ensure_ascii=True,allow_nan=True).encode().hex()}],expected_error='JournalError',expected_reason='journal_encoding')
    token={'attempt':1,'fence':2,'owner':None};outcome={'v':1,'class':'success','claim':token,'body':{'kind':'model_call','result':{'value':2**90,'x':1.0}}}
    payloads=[]
    for kind in ('model_call','tool_call','host_prepare','host_release','inspect_resource'):
        base=dict(kind=kind,request={'business':{'any':['雪',1.0,-0.0,2**90]}},claim=token)
        prepared=dict(base,**(dict(seed_messages=[],appended_messages=[]) if kind=='model_call' else {}))
        payloads.append(('effect_prepared',prepared));payloads.append(('effect_prepared',dict(base,local_failure='fixture')))
        started=dict(base,**(dict(prepared={}) if kind=='model_call' else dict(provider_tool_call_id='call-1') if kind=='tool_call' else {}))
        payloads.append(('dispatch_started',started))
        finished=dict(base,outcome=outcome)
        if kind=='model_call': finished.update(http_status=200,raw_response_base64='',wall_ms=0,mapping={},assistant_message=None,tool_calls=[],reason=None)
        elif kind=='tool_call': finished.update(tool_result={},tool_message={},parent_effect_id=None,ordinal=0,reason=None)
        else: finished.update(resource_result={},reason=None)
        payloads.append(('dispatch_finished',finished));payloads.append(('dispatch_finished',dict(kind=kind,outcome=outcome,no_io=True)))
    payloads += [('settlement_committed',dict(outcome=outcome,response={})),('settlement_committed',dict(outcome=outcome,response={},reconciled=True)),('settlement_committed',dict(conflict=True,reason='claim_token_changed',outcome=outcome,stored_claim=token)),('settlement_committed',dict(conflict=False,reason='database_terminal',outcome=outcome))]
    for i,(event,payload) in enumerate(payloads):
        add('HOST:accept-'+str(i),raw,appends=[append(event,payload,host=True)])
        add('HOST:extra-'+str(i),raw,family_override='reject-write',appends=[append(event,dict(payload,unexpected=True),host=True)],expected_error='JournalError',expected_reason='journal_host_payload')
    for event in ('command_prepared','command_committed'):
        add('HOST:no-product-'+event,raw,family_override='reject-write',appends=[append(event,{},host=True)],expected_error='JournalError',expected_reason='journal_host_payload')
    # Preserve the approved original order: compatibility cases followed HOST.
    host_payload=dict(kind='host_prepare',request={},claim={'attempt':1,'fence':2,'owner':None})
    for event in sorted(EVENT_TYPES):
        add('COMPAT:opaque-claim-'+event,raw,appends=[append(event,host_payload,claim_hex=canonical({'opaque':[1,{'value':True}]}).hex())])
        variants=[('claim',dict(claim_hex=canonical({'api'+'_key':'a3-fixed-fake-not-a-credential'}).hex())),
            ('effect',dict(effect_hex=('postgres'+':'+'//a3-fixed-fake.invalid').encode().hex())),
            ('run',dict(run_hex=('Bearer'+' '+'a3-fixed-fake-not-a-credential').encode().hex()))]
        for field,changed in variants:
            call=append(event,host_payload,**changed)
            add('COMPAT:fake-'+field+'-'+event,raw,appends=[call])
            add('PRODUCT:reject-fake-'+field+'-'+event,raw,family_override='reject-write',appends=[dict(call,host=True)],expected_error='JournalError',expected_reason='journal_secret')
    # Review additions follow all 367 immutable original inputs.
    from v25.harness.m1_a3_sources import production_payloads
    sources=production_payloads()
    for item in sources:
        add('SOURCE:'+item['id'],raw,appends=[append(item['event'],item['payload'],host=True)],producer=item['producer'],production_sites=item.get('settlement_sites',[]))
    for i,(event,payload) in enumerate(payloads+[(r['event'],r['payload']) for r in sources]):
        optional={'seed_messages','appended_messages'} if event=='effect_prepared' and 'local_failure' not in payload else set()
        # Model normal preparation requires both fields; optional is empty.
        if payload.get('kind')=='model_call': optional=set()
        if event=='settlement_committed': optional={'reconciled','stored_claim'}
        for key in sorted(set(payload)-optional):
            changed=dict(payload);changed.pop(key)
            if event=='effect_prepared' and key=='local_failure' and payload.get('kind')!='model_call':
                # Removing the local-failure tag selects the existing normal
                # base variant; retain this input as an explicit cross positive.
                add('HOST-MISSING:'+str(i)+':'+key,raw,appends=[append(event,changed,host=True)],alternate_valid_variant='normal_base_without_local_failure')
            else:
                add('HOST-MISSING:'+str(i)+':'+key,raw,family_override='reject-write',appends=[append(event,changed,host=True)],expected_error='JournalError',expected_reason='journal_host_payload')
        if 'kind' in payload:
            add('HOST-KIND:'+str(i),raw,family_override='reject-write',appends=[append(event,dict(payload,kind='unknown_kind'),host=True)],expected_error='JournalError',expected_reason='journal_host_payload')
        if event=='effect_prepared' and payload.get('kind')!='model_call':
            for key in ('seed_messages','appended_messages'):
                add('HOST-CROSS:'+str(i)+':'+key,raw,family_override='reject-write',appends=[append(event,dict(payload,**{key:[]}),host=True)],expected_error='JournalError',expected_reason='journal_host_payload')
        if 'no_io' in payload:
            for value in (False,None,1):
                add('HOST-NOIO:'+str(i)+':'+str(value),raw,family_override='reject-write',appends=[append(event,dict(payload,no_io=value),host=True)],expected_error='JournalError',expected_reason='journal_host_payload')
        if 'conflict' in payload:
            add('HOST-MIXED:'+str(i),raw,family_override='reject-write',appends=[append(event,dict(payload,response={}),host=True)],expected_error='JournalError',expected_reason='journal_host_payload')
    large=line(changed_record(payload={'block':'x'*140000}))
    add('READ:multi-block',large)
    add('FAULT:second-read',large,family_override='fault-open',faults=[fault('read',2)],expected_error='JournalError')
    add('OPEN:mkdir-race-private',b'',new_parent=True,new_file=True,mkdir_peer_mode=0o700)
    add('OPEN:mkdir-race-weak',b'',new_parent=True,new_file=True,mkdir_peer_mode=0o755,family_override='parent-error',expected_error='JournalError')
    for i,configuration in enumerate([fault('unknown'),fault('write',0),fault('write',-1),fault('write',action='corrupt'),fault('read',action='short'),fault('write',action='normal'),fault('write',action='unknown'),fault('write','1')]):
        add('FAULT-CONFIG:'+str(i),raw,family_override='invalid-fault',faults=[configuration],expected_error='JournalError')
    for spec in specs:
        if 'family_override' in spec: spec['family']=spec.pop('family_override')
    return specs

def freeze(coordinator_rows=None):
    specs=specifications(coordinator_rows)
    for spec in specs:
        if spec['family']=='reader': spec['expected']=python_observe(spec)
        if spec['family']=='fault-append':
            successful=python_observe(dict(spec,appends=spec['appends']))
            complete=bytes.fromhex(successful['retained_hex']);raw=bytes.fromhex(spec['source_hex'])
            if spec['id'] in ('FAULT:append-seek_append','FAULT:append-write','FAULT:write-zero'): tail=raw
            elif spec['id']=='FAULT:write-partial-error': tail=complete[:len(raw)+7]
            else: tail=complete
            spec['expected_retained_hex']=tail.hex()
    return dict(format='v25-a3-journal-cases',v=1,cases=specs,required_ids=[s['id'] for s in specs],lock_cases=LOCK_CASES,
        oracle='actual unchanged v24.host.journal; Python decode profile bound separately',m1_complete=False)

def prepare(store):
    document=json.loads((ROOT/FIXTURE).read_bytes());specs=document['cases']
    require(document['lock_cases']==LOCK_CASES,'a3_lock_case_set')
    require([s['id'] for s in specs]==document['required_ids'] and len({s['id'] for s in specs})==len(specs),'a3_frozen_ids')
    profile=json.loads((ROOT/'v25/gate/a3_build_profile.json').read_bytes())
    require(sha256((ROOT/FIXTURE).read_bytes())==profile['journal_cases_sha256'],'a3_frozen_fixture_identity')
    requests=[];observations=[]
    for i,spec in enumerate(specs):
        if spec['family']=='reader':
            actual=python_observe(spec);require(actual==spec['expected'],'a3_python_oracle_drift:'+spec['id'])
            observations.append(dict(id=spec['id'],observed=actual))
        parent=store.path/'journals'/str(i);parent.mkdir(parents=True,mode=0o700)
        if spec.get('new_parent'): parent=parent/'new'
        else: parent.chmod(spec.get('parent_mode',0o700))
        path=parent/'journal.jsonl'
        if not spec.get('new_file'):
            fixture_bytes(path,bytes.fromhex(spec['source_hex']));path.chmod(spec.get('file_mode',0o600))
        requests.append(dict(id=spec['id'],path=str(path),query_effects=QUERY_EFFECTS,query_runs=QUERY_RUNS,appends=spec.get('appends',[]),faults=spec.get('faults',[]),**({'mkdir_peer_mode':spec['mkdir_peer_mode']} if 'mkdir_peer_mode' in spec else {})))
    store.write('journal-python-observations.json',observations)
    store.write('journal-case-set.json',document)
    request=store.path/'journal-requests.jsonl';store.write('journal-requests.jsonl',b''.join(canonical(r)+b'\n' for r in requests),raw=True)
    return document,requests,request

def compare(document,requests,response):
    expected_ids=document['required_ids'];rows=[json.loads(line) for line in response.read_bytes().splitlines()]
    ids=[r['id'] for r in rows]
    require(len(set(ids))==len(ids),'a3_response_duplicate')
    require(not(set(ids)-set(expected_ids)),'a3_response_unknown')
    require(ids==expected_ids,'a3_response_missing_or_order')
    mismatches=[]
    for spec,request,row in zip(document['cases'],requests,rows,strict=True):
        try: check(spec,request,row['output'])
        except ContractError as error: mismatches.append(dict(id=spec['id'],reason=str(error)))
    return mismatches

def check(spec,request,output):
    require(isinstance(output,dict) and {'fd_count_before','fd_count_after','trace','open','retained_hex','live_lock_reacquired'}<=set(output),'a3_response_shape')
    trace=output['trace']
    require(isinstance(trace,list) and all(isinstance(t,dict) and {'operation','occurrence','action','fd','performed','injected','return_observed','success'}<=set(t) for t in trace),'a3_trace_shape')
    for fault_spec in spec.get('faults',[]) if spec['family']!='invalid-fault' else []:
        matches=[t for t in trace if t['operation']==fault_spec['operation'] and t['occurrence']==fault_spec['occurrence']]
        require(len(matches)==1,'a3_fault_not_reached')
        observed=matches[0];action=fault_spec['action']
        require(observed['action']==action,'a3_fault_action')
        expected=(True,False,False,False) if action=='fail' else (True,False,False,True) if action=='zero' else (True,True,True,True)
        if fault_spec['operation'] in ('close','parent_close'): expected=(True,True,False,False)
        require(tuple(observed[k] for k in ('injected','performed','return_observed','success'))==expected,'a3_fault_flags')
        if action=='fail' or fault_spec is spec.get('faults',[])[-1] and spec['family']=='fault-append':
            later=trace[trace.index(observed)+1:]
            require(not any(t['operation'] in ('seek_append','write','append_fsync','read_back') for t in later),'a3_business_io_after_failure')
    counts={}
    for item in trace:
        op=item['operation'];counts[op]=counts.get(op,0)+1
        require(item['occurrence']==counts[op],'a3_trace_occurrence')
    if spec['family']=='invalid-fault':
        require(output['open']==dict(error='JournalError',reason='journal_fault_configuration') and trace==[] and output['retained_hex']==spec['source_hex'],'a3_invalid_fault_accepted')
    if spec.get('mkdir_peer_mode') is not None:
        require(output['mkdir_peer_exit']==0,'a3_mkdir_peer_failed')
        peer=output['mkdir_peer'];require(peer['exit']==0 and peer['leader_reaped'] and peer['binary_before']==peer['binary_after'] and peer['mode_before']==peer['mode_after']==0o700,'a3_mkdir_peer_identity')
        for stream in ('stdout','stderr'):
            raw=bytes.fromhex(peer[stream+'_hex']);require(peer[stream]==dict(size=len(raw),sha256=sha256(raw)),'a3_mkdir_peer_log_identity')
    if spec['id']=='READ:multi-block': require(counts.get('read',0)>=4,'a3_multiblock_not_read')
    if Path(request['path']).exists(): require(output['live_lock_reacquired'] is True,'a3_live_lock_not_released')
    else: require(output['live_lock_reacquired'] is None,'a3_live_lock_absent_file')
    return check_postconditions(spec,request,output)

def check_postconditions(spec,request,output):
    require(output['fd_count_before']==output['fd_count_after'],'a3_descriptor_leak')
    trace=output['trace'];ops=[t['operation'] for t in trace]
    if spec['family']=='invalid-fault': return
    def ordered(*operations):
        for operation in operations: require(operation in ops,'a3_missing_io:'+operation)
        require([ops.index(op) for op in operations]==sorted(ops.index(op) for op in operations),'a3_io_order')
    raw=bytes.fromhex(spec['source_hex']);family=spec['family'];path=Path(request['path'])
    if family=='reader':
        expected=spec['expected'];require((output['open'] or {}).get('error')==expected['error'],'a3_reader_class')
        require(output['retained_hex']==expected['retained_hex'],'a3_reader_bytes')
        if expected['error'] is None:
            require(output['initial']==expected['initial'] and output['after']==expected['after'],'a3_reader_snapshot')
            require(output['appends']==expected['appends'],'a3_append_bytes')
            require(not output['poisoned'] and output['close_error'] is None,'a3_success_poison')
            # Real Rust bytes re-opened by Python; do not re-encode history.
            observed=python_existing(path)
            require(observed['snapshot']==expected['after'] and observed['retained_hex']==expected['retained_hex'],'a3_rust_to_python')
    elif family in ('fault-open','parent-error'):
        require(output['open'] and output['open']['error']==spec['expected_error'],'a3_open_fault')
    else:
        require(output['open'] is None,'a3_unexpected_open_failure')
        initial=python_observe(dict(spec,appends=[]))
        require(output['initial']==initial['initial'],'a3_initial_snapshot')
        if family in ('fault-append','reject-write'):
            require(len(output['appends'])==1 and output['appends'][0].get('error')==spec['expected_error'],'a3_append_fault')
            if 'expected_reason' in spec: require(output['appends'][0]['reason']==spec['expected_reason'],'a3_append_reason')
            require(output['after']==output['initial'] and output['poisoned'],'a3_failed_append_advanced')
            require(len(output['poison_errors'])==3 and all(r['reason']=='journal_poisoned' for r in output['poison_errors']) and output['poison_probe_before']==output['poison_probe_after'],'a3_poison_new_io')
            before=output['poison_file_before'];after=output['poison_file_after']
            require(before==after and before['bytes_hex']==output['retained_hex'] and before['size']==len(bytes.fromhex(output['retained_hex'])),'a3_poison_file_changed')
        elif family=='cleanup': require(output['close_error'] and output['close_error']['error']=='JournalError','a3_cleanup_fault')
    if family=='reject-write': require(output['retained_hex']==spec['source_hex'] and not any(op in ops for op in ('seek_append','write','append_fsync','read_back')),'a3_reject_wrote')
    if family=='parent-error': require('open' not in ops,'a3_parent_weak_permission_opened')
    if family=='fault-open':
        if spec['id'].endswith('ftruncate'): require(output['retained_hex']==spec['source_hex'],'a3_failed_truncate_changed')
        if spec['id'].endswith('tail_fsync'): require(output['retained_hex']==raw[:raw.rfind(b'\n')+1].hex(),'a3_tail_fsync_lost_prefix')
        failed=next(f for f in spec['faults'] if f['action']=='fail');require(any(t['operation']==failed['operation'] and not t['success'] for t in trace),'a3_fault_not_reached')
        require('seek_append' not in ops,'a3_failed_open_executed')
    # Normal and faulted actual syscalls use one file descriptor throughout;
    # parent fsync is explicitly a different descriptor, never a second lock.
    file_ops={'fchmod','flock','fstat','seek_load','read','ftruncate','tail_fsync','initial_fsync','seek_append','write','append_fsync','read_back','unlock','close'}
    fds={t['fd'] for t in trace if t['operation'] in file_ops and t['fd'] is not None}
    require(len(fds)<=1,'a3_different_fd_lock')
    if output['open'] is None:
        require(ops.count('flock')==1 and ops.count('unlock')==1 and ops.count('close')==1,'a3_lock_lifecycle')
        require(output['mode']==0o600,'a3_file_mode')
        ordered('fchmod','flock','read')
        if not raw:
            ordered('initial_fsync','parent_open','parent_fsync','parent_close')
        else: require('initial_fsync' not in ops and 'parent_fsync' not in ops,'a3_initial_size_changed')
        if raw and not raw.endswith(b'\n'):
            ordered('ftruncate','tail_fsync')
        if any('hex' in a for a in output['appends']):
            ordered('seek_append','write','append_fsync','read_back')
    if path.exists():
        with path.open('rb') as stream: fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
    if family=='fault-append':
        tail=bytes.fromhex(output['retained_hex']);require(tail.startswith(raw),'a3_original_file_lost')
        require(output['retained_hex']==spec['expected_retained_hex'],'a3_fault_tail_bytes')
        bad=spec['id']
        if bad.endswith('write-zero'):
            zero=[t for t in trace if t['operation']=='write']
            require(len(zero)==1 and zero[0]['injected'] and not zero[0]['performed'] and not zero[0]['return_observed'],'a3_zero_not_actual_syscall')
        if bad.endswith('seek_append') or bad.endswith('write') or bad.endswith('write-zero'): require(tail==raw,'a3_prewrite_fault_changed')
        elif bad.endswith('write-partial-error'): require(len(tail)==len(raw)+7,'a3_short_partial_not_real')
        elif 'read-back' in bad or bad.endswith('read_back') or bad.endswith('append_fsync'): require(len(tail)>len(raw) and tail.endswith(b'\n'),'a3_durable_failure_missing_bytes')

def python_existing(path):
    before=path.read_bytes()
    journal=HostJournal.open(path)
    try: result=snapshot(journal,before)
    finally: journal.close()
    require(path.read_bytes()==before,'a3_python_reencoded_rust')
    return dict(snapshot=result,retained_hex=before.hex())
