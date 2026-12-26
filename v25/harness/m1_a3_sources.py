"""Real unchanged HostWorker helper/recovery writers with inert DB facts.

No HostWorker constructor, database, provider, socket or scheduler execution.
The helper projection and recovery methods themselves produce these payloads.
"""
from pathlib import Path
import tempfile
import ast
import sys
from v24.host.worker import HostWorker
from v24.host.journal import HostJournal
from v25.harness.common import sha256

ROOT=Path(__file__).resolve().parents[2]

def production_payloads():
    token=dict(attempt=2,fence=1,owner='fixed-fake-owner')
    effect_id='00000000-0000-0000-0000-000000000001';scope='00000000-0000-0000-0000-000000000002'
    request=dict(business={'wide':2**90,'value':1.0,'text':'雪'})
    outcome=dict(v=1,**{'class':'success'},claim=token,body=dict(kind='model_call',result=dict(value=1.0)))
    worker=HostWorker.__new__(HostWorker)
    rows=[];called=[]
    def invoke(method,*args):
        def trace(frame,event,arg):
            if event=='call' and frame.f_code is HostWorker._record_settlement.__code__: called.append(frame.f_back.f_lineno)
            return trace
        old=sys.gettrace();sys.settrace(trace)
        try: return method(*args)
        finally: sys.settrace(old)
    def base(label,event,kind,**extra):
        payload=worker._base_payload(kind,request,token,**extra)
        rows.append(dict(id=label,event=event,payload=payload,producer='HostWorker._base_payload'))
    for kind in ('model_call','tool_call','host_prepare','host_release','inspect_resource'):
        base(kind+'-prepared','effect_prepared',kind,**(dict(seed_messages=None,appended_messages=[]) if kind=='model_call' else {}))
        base(kind+'-local','effect_prepared',kind,local_failure='fixed_fake_failure')
        base(kind+'-started','dispatch_started',kind,**(dict(prepared={}) if kind=='model_call' else dict(provider_tool_call_id='fake-call') if kind=='tool_call' else {}))
        extra=dict(outcome=outcome)
        if kind=='model_call': extra.update(http_status=None,raw_response_base64='',wall_ms=0,mapping={},assistant_message=None,tool_calls=None,reason=None)
        elif kind=='tool_call': extra.update(tool_result={},tool_message={},parent_effect_id=None,ordinal=None,reason=None)
        else: extra.update(resource_result={},reason=None)
        base(kind+'-finished','dispatch_finished',kind,**extra)
    class DB:
        effect={}
        def host_effect(self,_): return dict(v=1,effect=self.effect)
        def settle(self,*_): return dict(v=1,disposition='committed',effect_id=effect_id,emitted=[],revision=1)
        def assert_all_idle(self): pass
    # These branches call the original journal writer, not a replacement
    # payload builder. Each private journal is reopened through normal Python.
    for variant in ('reconciled','claim-changed','terminal-same','terminal-other','no-dispatch','settle-no-io','fair-reconciled','fair-claim-changed','fair-terminal-same','fair-terminal-other','fair-no-dispatch','terminal-no-outcome'):
        with tempfile.TemporaryDirectory(prefix='a3-source-') as directory:
            parent=Path(directory).resolve();parent.chmod(0o700)
            with HostJournal.open(parent/'journal.jsonl') as journal:
                worker.journal=journal;worker.db=DB();worker.inflight=None;worker._fair_active=True
                worker._resume_cursor={}
                effect=dict(effect_id=effect_id,scope_id=scope,status='claimed',attempt_no=2,fence=1,claim_owner='fixed-fake-owner',request=request,outcome=outcome,kind='model_call',replay_policy='no_replay',lease_until='2030-01-01T00:00:00+00:00')
                worker.db.effect=effect
                called.clear()
                if variant=='settle-no-io':
                    invoke(worker._settle,effect_id,'r',token,'0'*64,'model_call','success',{},outcome)
                    produced=journal.records;producer='_settle'
                elif variant.endswith('no-dispatch'):
                    journal.append('effect_prepared',effect_id,'0'*64,{},claim=token,run_id='r')
                    effect['status']='succeeded'
                    if variant.startswith('fair-'): invoke(worker._fair_prepared,scope,set());producer='_fair_prepared'
                    else: invoke(worker._resume_prepared,scope);producer='_resume_prepared'
                    produced=journal.records[1:]
                elif variant=='terminal-no-outcome':
                    journal.append('dispatch_started',effect_id,'0'*64,{},claim=token,run_id='r')
                    effect['status']='succeeded';invoke(worker._fair_close_orphan,effect);produced=journal.records[1:];producer='_fair_close_orphan'
                else:
                    journal.append('dispatch_finished',effect_id,'0'*64,dict(outcome=outcome),claim=token,run_id='r')
                    if variant.endswith('claim-changed'): effect['fence']=2
                    elif 'terminal' in variant:
                        effect['status']='succeeded'
                        if variant.endswith('other'): effect['outcome']={}
                    if variant.startswith('fair-'): invoke(worker._fair_reconcile,scope);producer='_fair_reconcile'
                    else: invoke(worker._reconcile,scope);producer='_reconcile'
                    produced=journal.records[1:]
                assert produced, 'production writer did not append'
                for i,record in enumerate(produced):
                    rows.append(dict(id=variant+'-'+str(i),event=record['event_type'],payload=record['payload'],producer='HostWorker.'+producer,settlement_sites=sorted(set(called))))
    required={n.lineno for n in ast.walk(ast.parse((ROOT/'v24/host/worker.py').read_text())) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='_record_settlement'}
    observed={line for row in rows for line in row.get('settlement_sites',[])}
    assert observed==required, 'not all original settlement call sites executed'
    return rows

def provenance():
    path=ROOT/'v24/host/worker.py'
    tree=ast.parse(path.read_text());sites=[]
    for method in [n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef)]:
        for call in [n for n in ast.walk(method) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr in ('append','_record_settlement')]:
            if call.func.attr=='_record_settlement' or isinstance(call.func.value,ast.Attribute) and call.func.value.attr=='journal': sites.append(dict(method=method.name,line=call.lineno,call=call.func.attr))
    return dict(path='v24/host/worker.py',size=path.stat().st_size,sha256=sha256(path.read_bytes()),writer_sites=sorted(sites,key=lambda r:r['line']),db='inert fixed fake facts; no connection',provider='absent')
