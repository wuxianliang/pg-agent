"""P0 argument-schema freeze and mechanical oracle-surface audit.

No IPC server or product facade is installed. Business JSON stays in its own
codec/semantic validator; it never inherits J's safe-integer/no-float domain.
"""
from __future__ import annotations
import argparse
import ast
from copy import deepcopy
from dataclasses import fields
import inspect
import json
import math
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from v25.harness.common import ContractError, canonical, sha256, private_file_excl
from v24.host.db import HostDB, _READS, _READ_ARGS
from v24.host.worker import HostWorker, RoundStats
from v24.host.journal import canonical_json

OPERATIONS=('replace_registry','run_once','run_until_idle','run_scopes_until_idle','prepare','finish','lease_ok',
 'execute_ticket','ticket_status','host_scopes','host_runs','host_effects','host_run_effects','host_effect',
 'host_scope_installs','host_install_fibers','host_run_pins','host_request','command_recover','scope_control',
 'install','fiber_control','dispose','start','cancel','steer','respond','poll','wait_check','journal_snapshot','status','shutdown')
STATS=('rounds','claimed','executed','settled','reconciled','recovered','skipped','idle','last_reply','scope_visits',
 'new_opportunities','claim_conflicts','prepared_attempts','orphan_blocked','recovery_commands','recovery_applied',
 'recovery_has_more','manual_debt_ids','pending_work','stop_reason')
UUID_PATTERN=r'^(?:[0-9a-fA-F]{4}(?:-?[0-9a-fA-F]{4}){7}|\{[0-9a-fA-F]{4}(?:-?[0-9a-fA-F]{4}){7}\})$'
UUID={'type':'string','pattern':UUID_PATTERN}
TEXT={'type':'string'}
KEY={'type':'string','minLength':1,'maxLength':512}
INT={'type':'integer','minimum':-(2**63),'maximum':2**63-1}
NONNEG={**INT,'minimum':0}
BOOL={'type':'boolean'}
HEX={'type':'string','pattern':'^(?:[0-9a-fA-F]{2})*$'}
SHA={'type':'string','pattern':'^[0-9a-f]{64}$'}
JSON_VALUE={'x-codec':'finite Python JSON; duplicate keys and lone surrogates rejected at framing'}
OBJECT={'type':'object'}
TICKET={'type':'string','minLength':1,'x-semantic-validator':'owner epoch/effect/task/original-token binding'}


def nullable(schema,default=None):
    return dict(anyOf=[deepcopy(schema),{'type':'null'}],default=default)


def obj(properties,required=None):
    return dict(type='object',properties=properties,required=list(properties) if required is None else required,
                additionalProperties=False)


def schemas():
    from v25.harness.m1_bootstrap_schema import snapshot_schema
    token=obj(dict(attempt=deepcopy(NONNEG),fence=deepcopy(NONNEG),owner={**TEXT,'minLength':1}))
    result={
      'replace_registry':obj(dict(expected_revision=TEXT,snapshot=snapshot_schema(),snapshot_digest=SHA)),
      'run_once':obj(dict(scope=UUID)),
      'run_until_idle':obj(dict(scope=UUID,max_rounds={**NONNEG,'minimum':1,'default':16}),['scope']),
      'run_scopes_until_idle':obj(dict(scope_ids=nullable(dict(type='array',items=UUID)),
                                     max_rounds={**NONNEG,'minimum':1,'default':16}),[]),
      'prepare':obj(dict(scope=UUID,allow_dispatch={**BOOL,'default':True},fair={**BOOL,'default':False},
          offload_kinds=nullable(dict(type='array',items={'type':'string'}))),['scope']),
      'finish':obj(dict(ticket=TICKET)),
      'lease_ok':obj(dict(effect_id=UUID,token=token,timeout_s={'type':'number'})),
      'execute_ticket':obj(dict(ticket=TICKET)), 'ticket_status':obj(dict(ticket=TICKET)),
      'command_recover':obj(dict(scope_id=UUID,request_key=KEY,limit={**INT,'default':16}),['scope_id','request_key']),
      'scope_control':dict(oneOf=[
          obj(dict(action={'const':'create_root'},scope_id={'const':None},realm_routes={'const':{}},
                   default_realm={**TEXT,'minLength':1},request_key=KEY)),
          obj(dict(action={'const':'close'},scope_id=UUID,realm_routes={'const':None},
                   default_realm={'const':None},request_key=KEY))]),
      'install':obj(dict(scope_id=UUID,owner_fiber_id={'const':None},manifest_bytes=HEX,
                         artifact_digest={**HEX,'minLength':64,'maxLength':64},request_key=KEY)),
      'fiber_control':obj(dict(fiber_id=UUID,action={'type':'string','enum':['on','off']},control_seq=NONNEG,request_key=KEY)),
      'dispose':obj(dict(install_id=UUID,request_key=KEY)),
      'start':obj(dict(scope_id=UUID,owner_fiber_id=UUID,input=OBJECT,budget=OBJECT,request_key=KEY)),
      'cancel':obj(dict(run_id=UUID,generation=NONNEG,request_key=KEY)),
      'steer':obj(dict(run_id=UUID,generation=NONNEG,instruction={**TEXT,'minLength':1,'maxLength':8192},request_key=KEY)),
      'respond':obj(dict(run_id=UUID,interaction_id=UUID,response=OBJECT,generation=NONNEG,request_key=KEY)),
      'poll':obj(dict(run_id=UUID,after_revision={**NONNEG,'default':0}),['run_id']),
      'wait_check':obj(dict(run_id=UUID,registration_generation=NONNEG,epoch_no=NONNEG,after_event_seq=NONNEG)),
      'journal_snapshot':obj(dict(after_seq={**NONNEG,'default':0},upper_seq=nullable(NONNEG)),[]),
      'status':obj({}),'shutdown':obj({}),
    }
    for name in _READS:
        signature=inspect.signature(getattr(HostDB,name))
        properties={};required=[]
        for param in list(signature.parameters.values())[1:]:
            schema=KEY if param.name=='request_key' else INT if param.name=='limit' else TEXT if param.name=='after_created_at' else UUID
            if param.default is None: schema=nullable(schema)
            elif param.default is not inspect.Parameter.empty: schema={**schema,'default':param.default}
            else: required.append(param.name)
            properties[param.name]=schema
        result[name]=obj(properties,required)
    if set(result)!=set(OPERATIONS) or len(result)!=32:
        raise ContractError('ipc_operation_set')
    return result


def validate(schema,value):
    if 'anyOf' in schema or 'oneOf' in schema:
        key='anyOf' if 'anyOf' in schema else 'oneOf'
        accepted=0
        for alternative in schema[key]:
            try: validate(alternative,value);accepted+=1
            except ContractError: pass
        if (key=='oneOf' and accepted!=1) or (key=='anyOf' and accepted==0):
            raise ContractError('ipc_schema_union')
        return
    kind=schema.get('type')
    allowed=(kind is None or kind=='null' and value is None or kind=='object' and type(value) is dict or
        kind=='array' and type(value) is list or kind=='string' and type(value) is str or
        kind=='integer' and type(value) is int or kind=='number' and type(value) in (int,float) or
        kind=='boolean' and type(value) is bool)
    if not allowed: raise ContractError('ipc_schema_type')
    if 'const' in schema and (type(value) is not type(schema['const']) or value!=schema['const']): raise ContractError('ipc_schema_const')
    if 'enum' in schema and not any(type(value) is type(item) and value==item for item in schema['enum']): raise ContractError('ipc_schema_enum')
    if type(value) in (int,float):
        if type(value) is float and not math.isfinite(value): raise ContractError('ipc_nonfinite')
        if 'minimum' in schema and value<schema['minimum'] or 'maximum' in schema and value>schema['maximum']:
            raise ContractError('ipc_schema_range')
    if type(value) is str:
        if len(value)<schema.get('minLength',0) or len(value)>schema.get('maxLength',float('inf')):
            raise ContractError('ipc_schema_length')
        if 'pattern' in schema and re.fullmatch(schema['pattern'],value) is None: raise ContractError('ipc_schema_pattern')
    if type(value) is dict:
        props=schema.get('properties',{})
        if not set(schema.get('required',()))<=set(value): raise ContractError('ipc_schema_required')
        if schema.get('additionalProperties') is False and not set(value)<=set(props): raise ContractError('ipc_schema_extra')
        for key,item in value.items():
            if key in props: validate(props[key],item)
    if type(value) is list:
        if len(value)<schema.get('minItems',0) or len(value)>schema.get('maxItems',float('inf')):raise ContractError('ipc_schema_items')
        if 'items' in schema:
            for item in value: validate(schema['items'],item)


def parse_request(raw):
    if not 0<len(raw)<=16*1024*1024: raise ContractError('ipc_frame_length')
    def pairs(rows):
        d={}
        for key,value in rows:
            if key in d: raise ContractError('ipc_duplicate_key')
            d[key]=value
        return d
    def constant(_): raise ContractError('ipc_constant')
    try: request=json.loads(raw.decode('utf-8'),object_pairs_hook=pairs,parse_constant=constant)
    except (ValueError,UnicodeError): raise ContractError('ipc_json') from None
    schema=obj(dict(v={'const':1},request_id={'type':'string','pattern':'^[!-~]{1,128}$'},
                    operation={'type':'string','enum':list(OPERATIONS)},args=OBJECT))
    validate(schema,request)
    # Python's parser can produce nonfinite values from a finite exponent token
    # and permits lone surrogate escapes. Reject both before cache admission.
    stack=[request]
    while stack:
        value=stack.pop()
        if type(value) is dict:
            stack.extend(value.keys());stack.extend(value.values())
        elif type(value) is list: stack.extend(value)
        elif type(value) is float and not math.isfinite(value): raise ContractError('ipc_nonfinite')
        elif type(value) is str and any(0xd800<=ord(c)<=0xdfff for c in value): raise ContractError('ipc_surrogate')
    validate(schemas()[request['operation']],request['args'])
    # Identity uses all original four fields; defaults are not applied here.
    return request,canonical_json(request).encode()


def mechanical_bindings(inventory,calls):
    aliases={'parent_scope_id':'scope_id','expected_control_seq':'control_seq','expected_generation':'generation','epoch':'epoch_no'}
    signatures={}
    for source in sorted((ROOT/'v24/sql').glob('*.sql')):
        for name,args in re.findall(r'CREATE(?: OR REPLACE)? FUNCTION v24\.([a-z_]+)\(([^)]*)\)\s*RETURNS',source.read_text(),re.I):
            if name not in {re.search(r'v24\.([a-z_]+)',r['sql']).group(1) for r in calls}: continue
            signatures[name]=[(p.split()[0].removeprefix('p_'),p.split()[1].lower()) for p in args.split(',')]
    rows=[]
    for call in calls:
        name=re.search(r'v24\.([a-z_]+)',call['sql']).group(1)
        sql_args=call['sql'].split('(',1)[1].rsplit(')',1)[0].split(',')
        signature=signatures[name];require(len(sql_args)==len(signature),'ipc_sql_arity')
        schema=inventory[name]
        if name=='scope_control':
            action=sql_args[0].strip("'")
            schema=next(s for s in schema['oneOf'] if s['properties']['action']['const']==action)
        properties=schema['properties'];names=[aliases.get(n,n) for n,_ in signature]
        require(list(properties)==names,'ipc_sql_field_order')
        parameters=ast.parse(call['parameters'],mode='eval').body
        require(isinstance(parameters,ast.Tuple) and len(parameters.elts)==sql_args.count('%s'),'ipc_template_parameter_arity')
        bindings=[];position=0
        for field,(_,sql_type),token in zip(names,signature,sql_args):
            field_schema=properties[field]
            alternatives=field_schema.get('anyOf',[field_schema])
            if token!='%s':
                literal=None if token=='NULL' else {} if token=="'{}'" else token.strip("'")
                validate(field_schema,literal)
                require('const' in field_schema or 'enum' in field_schema,'ipc_template_fixed_contract')
                expression=None
            else:
                expected={'uuid':'string','text':'string','bigint':'integer','jsonb':'object','bytea':'string'}[sql_type]
                require(any(s.get('type')==expected or 'const' in s and s['const'] is None for s in alternatives),'ipc_sql_type_binding')
                expression=ast.unparse(parameters.elts[position]);position+=1
            bindings.append(dict(field=field,sql_type=sql_type,sql_token=token,python_expression=expression))
        rows.append(dict(line=call['line'],operation=name,bindings=bindings))
    require(inventory['install']['properties']['artifact_digest']=={**HEX,'minLength':64,'maxLength':64},'ipc_artifact_digest_contract')
    require(inventory['fiber_control']['properties']['action']=={'type':'string','enum':['on','off']},'ipc_action_contract')
    for name in ('run_once','run_until_idle','run_scopes_until_idle','prepare','lease_ok'):
        signature=inspect.signature(getattr(HostWorker,name));parameters=list(signature.parameters.values())[1:]
        schema=inventory[name];require(list(schema['properties'])==[p.name for p in parameters],'ipc_worker_signature')
        for parameter in parameters:
            if parameter.default is not inspect.Parameter.empty:
                require(schema['properties'][parameter.name].get('default')==parameter.default,'ipc_worker_default')
            else: require(parameter.name in schema['required'],'ipc_worker_required')
    recover=list(inspect.signature(HostDB.recover).parameters.values())[1:]
    require([p.name for p in recover]==['scope','request_key','limit'] and recover[-1].default==
            inventory['command_recover']['properties']['limit']['default'],'ipc_recover_signature')
    require(inventory['finish']==obj(dict(ticket=TICKET)),'ipc_ticket_only_finish')
    sql=(ROOT/'v24/sql/10_schema.sql').read_text()
    require(re.search(r'claim_owner\s+text\s*[,\n]',sql) is not None and
        inventory['lease_ok']['properties']['token']['properties']['owner']=={**TEXT,'minLength':1},'ipc_claim_owner_text')
    return rows


def audit(schema_override=None):
    source=ROOT/'v24/ui/control.py';tree=ast.parse(source.read_text())
    calls=[]
    runtime=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='AgentRuntime')
    all_rpc=[n for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='_rpc']
    require(len(all_rpc)==14,'ipc_ui_raw_rpc_call_sites')
    for node in ast.walk(runtime):
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and node.func.attr=='_rpc' and node.args:
            if isinstance(node.args[0],ast.Constant) and isinstance(node.args[0].value,str):
                calls.append(dict(line=node.lineno,sql=node.args[0].value,
                    parameters=ast.unparse(node.args[1]) if len(node.args)>1 else None))
    calls.sort(key=lambda r:r['line'])
    require(len(calls)==12,'ipc_ui_template_count')
    require({re.search(r'v24\.([a-z_]+)',r['sql']).group(1) for r in calls}==
            {'scope_control','install','fiber_control','dispose','start','poll','wait_check','cancel','steer','respond'},
            'ipc_ui_function_set')
    require(tuple(f.name for f in fields(RoundStats))==STATS,'ipc_stats_20')
    surface=json.loads((ROOT/'v25/gate/call_surface_v4.json').read_bytes())
    rpc_rows=[r for r in surface['uses'] if r.get('symbol')=='_rpc']
    require(len(rpc_rows)==surface['summary']['raw_rpc_statements']==15,'ipc_frozen_rpc_count')
    for row in rpc_rows:
        source_tree=ast.parse((ROOT/row['file']).read_text())
        matches=[n for n in ast.walk(source_tree) if isinstance(n,ast.Call) and n.lineno==row['line']
                 and isinstance(n.func,ast.Attribute) and n.func.attr=='_rpc']
        require(len(matches)==1 and ast.dump(matches[0])==ast.dump(ast.parse(row['expression'],mode='eval').body),
                'ipc_frozen_rpc_source')
    binding=mechanical_bindings(schemas() if schema_override is None else schema_override,calls)
    # Twelve production calls, two control.py selftest calls, and one separate
    # test_ui_gate.py call: fifteen source call sites, ten production verbs.
    return dict(format='v25-m1-p0-ipc-argument-schema',v=1,scope='P0 argument/framing reference only',
        milestone_acceptance=False,operations=list(OPERATIONS),schemas=schemas(),
        core_reader_sql=_READS,core_reader_arguments={k:list(v) for k,v in _READ_ARGS.items()},
        ui_templates=calls,mechanical_bindings=binding,raw_rpc_call_sites=rpc_rows,stats_fields=list(STATS),
        facade_defaults={name:str(inspect.signature(getattr(HostWorker,name))) for name in
                         ('run_once','run_until_idle','run_scopes_until_idle','prepare','finish')},
        call_surface_sha256=sha256((ROOT/'v25/gate/call_surface_v4.json').read_bytes()),
        source_sha256=sha256(source.read_bytes()),
        semantic_validators=dict(registry='v24.host.registry plus M1 PGNUM/source predicate and closed immutable snapshot serialization',
            business_json='original SQL/descriptor/schema validators; Python codec, not J',
            manifest='decode hex to original bytea; never re-encode JSON',ticket='owner-only original binding'),
        remaining=['Product owner/IPC implementation and full M1 runner are subsequent stages; P0 target execution disabled',
                   'P0 validation/review status is recorded only in the independent Result'])


def require(value,reason):
    if not value: raise ContractError(reason)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--freeze',action='store_true')
    args=parser.parse_args();document=audit()
    target=ROOT/'v25/vectors/v6/ipc/argument_schema.json'
    if args.freeze:
        target.parent.mkdir(parents=True,exist_ok=True);require(not target.exists(),'ipc_schema_already_frozen')
        private_file_excl(target,canonical(document)+b'\n')
    else: require(target.read_bytes()==canonical(document)+b'\n','ipc_schema_drift')
    print(json.dumps(dict(status='PASS',scope='argument schema mechanical audit only',operations=32,templates=12,
                         stats=20,p0_complete=False)))
    return 0

if __name__=='__main__': raise SystemExit(main())
