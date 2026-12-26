"""A4 concrete recipes and strict comparators; no fixture is opened on import.

Every preparation ID has an execution binding. Numeric oracle SQL is fixture-only;
reader/install source qualification is a separate evidence domain. No P->A grant.
"""
from copy import deepcopy
from dataclasses import dataclass
import json
import math
from pathlib import Path
import struct

from v25.harness.common import ContractError, canonical, sha256
from v25.harness.m1_a1_identity import require

ROOT = Path(__file__).resolve().parents[2]
READERS = {
    'host_scopes': ('scope', 'after', 'limit'),
    'host_runs': ('scope', 'after_created_at', 'after_run_id', 'limit'),
    'host_effects': ('scope', 'after_created_at', 'after_effect_id', 'limit'),
    'host_run_effects': ('run', 'after_created_at', 'after_effect_id', 'limit'),
    'host_effect': ('effect',), 'host_scope_installs': ('scope', 'after', 'limit'),
    'host_install_fibers': ('install', 'after', 'limit'),
    'host_run_pins': ('run', 'after', 'limit'), 'host_request': ('request_key',),
}
READER_SQL = {name: 'SELECT v24.'+name+'('+','.join('$'+str(i+1) for i in range(len(args)))+'),pg_catalog.clock_timestamp()'
              for name,args in READERS.items()}
MUTATIONS = ('SELECT v24.advance($1,$2)', 'SELECT v24.command_recover($1,$2,$3)')
NUMERIC_SQL = "SELECT $1::jsonb,jsonb_build_object('items',jsonb_build_array(jsonb_build_object('descriptor',$1::jsonb))),pg_catalog.clock_timestamp()"
IDENTITY_SQL = 'SELECT session_user::text,pg_catalog.pg_backend_pid()'
PGNUM = dict(path='v25/vectors/v6/canonical/pg_numeric.json', size=111716756,
    sha256='b174de1df6ebea6d64db7f131e796515cf98e76d367475e0ffbf07a7ae8fd792', required_cases=24672,
    server_version_num=180004, seeds=[0,1,25], reference_pass_substitution=False, resource_failure_as_rejection=False)
TIMEOUT_BITS = ('0000000000000001','3f1a36e2eb1c432d','3f50624dd2f1a9fb','3f50624dd2f1a9fc',
    '3f50624dd2f1a9fd','3f5205bc01a36e2f','3fb999999999999a','3fb999999999999b','3fb9a027525460aa',
    '3ff00068db8bac71','3ff8000000000000','405e0001a36e2eb2','406ddfffffffffff','406de00000000000')
FAULTS = dict(NORMAL_COMMIT=None, DOMAIN_ERROR_COMMIT=None, COMMIT_RFQ_HELD_PENDING='held_commit',
    SQL_ERROR_BEFORE_RFQ='early_error', ROLLBACK_RFQ_HELD_PENDING='held_rollback', SQL_ERROR_ROLLBACK_IDLE=None,
    UNCLOSED_TX_STALE_CHECKPOINT='unclosed', COMMIT_REPLY_LOST='lost_commit', ROLLBACK_FAILURE='rollback_failure',
    DRIVER_ERR='driver_error', DRIVER_OK_UNEXPECTED='driver_ok', DRIVER_ABORT_BEFORE_FIRST_POLL='abort_startup',
    DRIVER_ABORT_ACTIVE='driver_abort', DRIVER_PANIC='driver_panic', DRIVER_UNKNOWN_DROP='driver_drop',
    CANCEL_BEGIN='cancel_begin', CANCEL_QUERY='cancel_query', CANCEL_COMMIT='cancel_commit',
    CANCEL_ROLLBACK='cancel_rollback', CANCEL_DRAINED_AND_CLEANED_STILL_POISONED='cancel_query')
PROTOCOL = {
    'FRAGMENT_HEADER_EACH_BYTE': ('fragment', {'fragment':1}),
    'FRAGMENT_BODY_EACH_BYTE': ('fragment', {'fragment':1}),
    'COALESCED_FRAMES': ('fragment', {'fragment':8192}), 'Z_I': ('held_commit', {}),
    'Z_T_REJECT': ('bad_z_status', {'status':84}), 'Z_E_REJECT': ('bad_z_status', {'status':69}),
    'Z_UNKNOWN_STATUS': ('bad_z_status', {'status':88}), 'Z_BAD_LENGTH': ('bad_z_length', {'length':6}),
    'FRAME_LENGTH_LT4': ('bad_z_length', {'length':3}), 'FRAME_LENGTH_OVERFLOW': ('bad_z_length', {'length':2147483648}),
    'EOF_HEADER': ('eof_after', {'bytes':3}), 'EOF_BODY': ('eof_after', {'bytes':5}),
    'ERROR_RESPONSE_E_BEFORE_Z': ('early_error', {}), 'NOTICE_NOT_PROOF': ('notice', {}),
    'STALE_I_PRIOR_OPERATION': ('unclosed', {}), 'EXTRA_RFQ_CHECKPOINT_DRIFT': ('extra_rfq', {}),
    'DELIVERY_NOT_CONSUMPTION': ('delivered_completion', {}), 'DRIVER_CHANNEL_CLOSED': ('channel_closed', {}),
}


def request(reader='host_scopes', **args):
    base={key:'$'+key for key in READERS[reader] if key not in ('after','after_created_at','after_run_id','after_effect_id','limit')}
    if reader=='host_scopes': base={}
    base.update(args)
    return dict(action='rpc', op='read', reader=reader, args=base)


def recipe(case_id):
    """Closed dispatch: an unknown proposal has no fallback recipe."""
    if case_id.startswith('A4-READER-'):
        reader,variant=case_id[len('A4-READER-'):].split('-',1);reader=reader.lower()
        require(reader in READERS,'a4_case_reader')
        req=request(reader)
        if variant=='ARG_ORDER':
            req['args'].update({k:('$cursor_time' if 'created_at' in k else '$cursor_id') for k in READERS[reader] if k.startswith('after')})
            if 'limit' in READERS[reader]:req['args']['limit']=1
        elif variant=='DOMAIN_OR_EMPTY':
            req['args'].update({k:'$missing' for k in READERS[reader] if k in ('scope','run','effect','install')})
            if reader=='host_request':req['args']['request_key']='a4-no-such-request'
            if reader=='host_scopes':req['args']['scope']='$missing'
        elif variant=='SERVICE_R15_EXECUTE':req['op']='service_reader'
        else:require(variant in ('DEFAULTS','CONTROL_ROUTE'),'a4_reader_variant')
        return dict(executor='reader', requests=[req], checks=['raw_reference','python_reference','reader_time','original_login','commit_idle','sql_parameters'])
    if case_id.startswith('A4-TX-'):
        role,name=case_id[len('A4-TX-'):].split('-',1);require(name in FAULTS,'a4_tx_variant')
        rpc=request('host_effect',effect='$effect') if role=='CONTROL' else dict(action='rpc',op='claim',effect='$ready_effect',lease_ms=30000)
        if name=='DOMAIN_ERROR_COMMIT':rpc=request('host_effect',effect='$missing') if role=='CONTROL' else dict(action='rpc',op='claim',effect='$missing',lease_ms=30000)
        if name in ('SQL_ERROR_BEFORE_RFQ','ROLLBACK_RFQ_HELD_PENDING','SQL_ERROR_ROLLBACK_IDLE','ROLLBACK_FAILURE','CANCEL_ROLLBACK'):
            rpc=request('host_effect',effect='invalid-uuid') if role=='CONTROL' else dict(action='rpc',op='claim',effect='invalid-uuid',lease_ms=30000)
        fault=FAULTS[name]
        req=rpc if fault is None else dict(action='fault',fault=fault,role=role.lower(),rpc=rpc,fresh_after=True)
        if fault=='abort_startup':req=dict(action='abort_startup',role=role.lower())
        return dict(executor='transaction',requests=[req],variant=name,checks=['future_consumed','delivered_rfq','driver_terminal','checkpoint','independent_audit','zero_io_if_unknown'])
    if case_id.startswith('A4-PROTOCOL-'):
        name=case_id[len('A4-PROTOCOL-'):];require(name in PROTOCOL,'a4_protocol_variant')
        fault,extra=PROTOCOL[name]
        rpc=request('host_effect',effect='invalid-uuid' if fault=='early_error' else '$effect')
        return dict(executor='protocol',requests=[dict(action='fault',fault=fault,role='control',rpc=rpc,fresh_after=True,**extra)],
                    variant=name,checks=['real_driver_stream','parser_local_pair','fault_reached','audit','bounded_close'])
    if case_id.startswith('A4-LEASE-'):
        name=case_id[len('A4-LEASE-'):]
        if name.rsplit('-',1)[-1] in ('MINUS1','EQUAL','PLUS1'):
            path,edge=name.rsplit('-',1);delta={'MINUS1':-1,'EQUAL':0,'PLUS1':1}[edge]
            index=0 if path in ('SINGLE_RESUME','FAIR_RESUME') else 1 if path=='PREPARE_MODEL' else 2 if path=='LEASE_OK' else 3
            return dict(executor='clock_math',requests=[dict(action='clock_math',mode='sample',lease_us=(5000+delta)*1000,required_ms=5000)],guard_index=index,expected=delta>0 if index==0 else delta>=0,checks=['signed_us','path_operator','no_io_below_boundary'])
        variants={
            'FRACTIONAL_TIMEOUT_TRUNC_VS_CEIL':[dict(action='clock_math',mode='timeout',bits=b) for b in TIMEOUT_BITS],
            'NONMODEL_RESUME_REQUIRED_ZERO':[dict(action='clock_math',mode='sample',lease_us=n,required_ms=r) for r in (0,5000) for n in (r*1000,r*1000+1,r*1000+999,r*1000+1000)],
            'MODEL_CLAIM_CEIL_SECONDS_PLUS60_CAP300000':[dict(action='clock_math',mode='timeout',bits=b) for b in TIMEOUT_BITS+('406de00000000001','0000000000000000','7ff0000000000000','7ff8000000000000')],
            'MODEL_NOADAPTER_DEFAULT30000':[dict(action='clock_math',mode='formula')],
            'TOOL_TIMEOUT_PLUS5000':[dict(action='clock_math',mode='formula',tool_ms=n) for n in (1,1000,300000,0,-1,300001)],
        }
        require(name in variants,'a4_formula_variant')
        return dict(executor='clock_math',requests=variants[name],checks=['python_source_formula','binary64_bits','distinct_claim_domain'])
    if case_id.startswith('A4-CLOCK-'):
        name=case_id[len('A4-CLOCK-'):]
        mode={'MONOTONIC_RECEIVE_BEFORE_START':'reversed','MONOTONIC_DISPATCH_BEFORE_RECEIVE':'dispatch_before',
            'OLD_EPOCH_RESTART':'restart','EFFECT_MISMATCH':'effect','TOKEN_ATTEMPT_CHANGED':'attempt',
            'TOKEN_FENCE_CHANGED':'fence','TOKEN_OWNER_CHANGED':'owner','READER_QUALIFICATION_STALE':'stale'}
        if name in mode:return dict(executor='clock_math',requests=[dict(action='clock_math',mode=mode[name])],checks=['stable_clock_error','zero_io'])
        deterministic={
            'WALL_MINUS24H':dict(lease_us=20000000,wall_shift_seconds=-86400),
            'WALL_PLUS24H':dict(lease_us=20000000,wall_shift_seconds=86400),
            'NEGATIVE_LEASE_DELTA_CLAMP':dict(lease_us=-1,server_us=1),
            'SIGNED_CROSS_EPOCH_DIFF':dict(lease_us=5000000,server_us=-5000000),
            'MICRO_OVERFLOW':dict(lease_us=9223372036854775807,server_us=-9223372036854775808),
            'SUBMICRO_CONSERVATIVE':dict(lease_us=1001,rtt_ns=1,age_ns=1),
            'NO_FIXED_TTL_SUBSTITUTION':dict(lease_us=2000,rtt_ns=1000000,age_ns=1000000),
        }
        if name in deterministic:return dict(executor='clock_math',requests=[dict(action='clock_math',mode='sample',**deterministic[name])],checks=['signed_us','wall_independent','checked_arithmetic'])
        if name in ('TIMESTAMP_INVALID','TIMESTAMP_NAIVE_OR_INFINITY'):
            texts=['not-a-time','2000-02-30T00:00:00Z'] if name=='TIMESTAMP_INVALID' else ['infinity','-infinity','2000-01-01T00:00:00']
            return dict(executor='clock_math',requests=[dict(action='clock_math',mode='timestamp',text=t) for t in texts],checks=['invalid_time_zero_io'])
        actual={
            'FULL_RTT_INCLUDES_COMMIT':dict(commit_delay_ms=75), 'FULL_RTT_INCLUDES_IDLE_ACK':dict(checkpoint_delay_ms=125),
            'WAIT_DECREASE_ONLY':dict(wait_ms=50), 'PREFLIGHT_COST':dict(wait_ms=25),
            'JOURNAL_FSYNC_COST':dict(journal_path='$journal_path'), 'QUEUE_COST':dict(wait_ms=75),
            'READER_NOT_CLAIMED':dict(effect='$ready_effect'), 'SPAWN_FINAL_GUARD_NO_INTERVENING_ADMISSION':{},
        }
        require(name in actual,'a4_clock_variant')
        req=dict(action='clock',effect='$effect',token='$token',required_ms=0);req.update(actual[name])
        requests=[req]
        if name=='SPAWN_FINAL_GUARD_NO_INTERVENING_ADMISSION':requests.append(dict(req,boundary_nonidle=True,fresh_after=True))
        return dict(executor='clock',requests=requests,checks=['same_select','full_rpc_through_idle','real_journal_fsync','monotonic_cost','final_guard','io_boundary_audit_ack'])
    parameters={
        'PAGINATION_AFTER_CURSOR_EMPTY_TAIL':[request('host_scopes',after='$scope',limit=1),request('host_scopes',after='ffffffff-ffff-ffff-ffff-ffffffffffff',limit=1)],
        'LIMIT_ZERO_NEGATIVE_NULL':[request(limit=n) for n in (0,-1,None)],
        'LIMIT_64_65_CLAMP':[request(limit=n) for n in (64,65,2147483647)],
        'INT4_OVERFLOW_SQLSTATE':[request(limit=n) for n in (2147483648,-2147483649,9223372036854775807)],
        'UUID_ALL_FROZEN_FORMS':[request('host_effect',effect=s) for s in ('$effect','$uuid_upper','$uuid_braces','$uuid_compact','invalid-uuid')],
        'TIMESTAMP_INPUT_POSTGRES_SEMANTICS':[request('host_runs',after_created_at=t,after_run_id='$run') for t in ('2000-01-01T00:00:00Z','2000-01-01 00:00:00+00','infinity','not-a-timestamp')],
    }
    if case_id.startswith('A4-DB-') and case_id[6:] in parameters:
        return dict(executor='reader',requests=parameters[case_id[6:]],checks=['raw_reference','original_sqlstate','rollback_idle','no_narrowing'])
    sql_names=('TWO_ORIGINAL_LOGINS','SESSION_USER_PID','SESSION_FIVE_EXACT_ORDER','NO_SET_ROLE','NO_THIRD_PRODUCT_CONNECTION','CORE_EXACT_11','NO_PRIVATE_TABLE_OR_SQL_ESCAPE','READER_CLOCK_SAME_SELECT')
    if case_id in ('A4-DB-'+n for n in sql_names):
        return dict(executor='sql_witness',requests=[request()],checks=[case_id[6:].lower(),'complete_pg_log','all_opened_pid_pairs'])
    if case_id in ('A4-DB-DENIED_LOGIN_PRIVATE_TABLE','A4-DB-SERVICE_DOMAIN_WRITE_PERMISSION_NEGATIVE'):
        return dict(executor='permissions',requests=[],checks=['fixture_original_login','fixed_denied_sql','42501','rollback'])
    if case_id.startswith('A4-RPC-'):
        name=case_id[7:]
        known=('ORIGINAL_TOKEN_SETTLE','TOKEN_CHANGED_ZERO_OLD_SETTLE','STALE_CLAIM_DOMAIN_ERROR','CLAIM_LEASE_INT_BOOL_NEGATIVE','RECOVER_DEFAULT16_ORIGINAL_KEY','RECOVER_APPLIED0','RECOVER_APPLIED16','RECOVER_HAS_MORE','RECOVER_MANUAL_ONLY','RECOVER_DOMAIN_ERROR','RECOVER_MALFORMED','RECOVER_DUP_EFFECT','COMMIT_UNCERTAIN_NO_NEW_KEY','SQLSTATE_PRESERVED')
        require(name in known,'a4_rpc_variant')
        return dict(executor='rpc_fixture',variant=name,requests=[],checks=['fixed_template','original_key_token','typed_recovery','domain_commit','sqlstate','zero_unknown_io'])
    if case_id.startswith('A4-PGNUM-'):
        name=case_id[9:]
        known=('FROM_SQL_RAW_VERSION','SAME_ROW_ENVELOPE_AND_SNAPSHOT','DESCRIPTOR_TOKEN_LOCAL_ABSOLUTE_SPANS','SEMANTIC_VIEW_FROM_RETURNED_BYTES','SOURCE_MISSING','WRONG_VERSION','TRUNCATED_JSONB','FAKE_RAW_FROM_VALUE','SQLSTATE_RESOURCE_SEPARATE','ACTUAL_INSTALL_FIVE_FIELDS','PUBLIC_INSTALL_LIFECYCLES','READER_APPROVAL_INDEPENDENT_A_NO_P_TO_A')
        require(name in known,'a4_pgnum_variant')
        return dict(executor='pgnum_sources',variant=name,requests=[],checks=['actual_fromsql','frozen_24672','actual_install_i','independent_descriptor_text','no_p_to_a'])
    if case_id.startswith('A4-DETECTOR-'):
        return dict(executor='detector',variant=case_id[12:],requests=[],checks=['positive_before_negative','exact_reason','owned_cleanup','retained_failure'])
    raise ContractError('a4_unbound_case:'+case_id)


def exact_case_set(rows, wanted):
    seen=set()
    for row in rows:
        name=row['id'];require(name in wanted,'a4_response_unknown')
        require(name not in seen,'a4_response_duplicate');seen.add(name)
    require(seen==set(wanted),'a4_response_missing')


def compare_reader(expected, output, *, reader_clock=True):
    if 'sqlstate' in expected:
        require(output.get('error',{}).get('reason')=='db_postgres','a4_reader_error_class')
        require(output['error'].get('sqlstate')==expected['sqlstate'],'a4_reader_sqlstate')
        return
    value=output.get('value',{});wire=bytes.fromhex(value.get('wire_hex',''))
    require(wire==b'\x01'+bytes.fromhex(expected['text_hex']),'a4_reader_wire')
    require(value.get('python_hex')==expected['python_hex'],'a4_reader_python')
    require((type(value.get('server_micros')) is int) if reader_clock else value.get('server_micros') is None,'a4_reader_clock_projection')


def compare_numeric(case, output):
    pg=case['pg'];source=bytes.fromhex(case['source']['hex'])
    require(sha256(source)==case['source']['sha256'],'a4_numeric_source')
    require(pg['server_version_num']==180004,'a4_numeric_version')
    if pg['status']=='rejected':
        require(output.get('error',{}).get('reason')=='db_postgres','a4_numeric_error_class')
        require(output['error'].get('sqlstate')==pg['sqlstate'],'a4_numeric_sqlstate')
        return
    value=output.get('value',{});require(bool(value),'a4_numeric_missing_value')
    for key in ('wire_hex','text_hex','wrapped_wire_hex','descriptor_span'):
        require(value.get(key)==pg[key],'a4_numeric_'+key)
    require(value.get('descriptor_hex')==(pg['descriptor_hex'] if pg['descriptor_hex'] is not None else pg['text_hex']),'a4_numeric_descriptor_hex')
    wire=bytes.fromhex(value['wrapped_wire_hex']);start,end=value['descriptor_span']
    require(wire[0:1]==b'\x01' and wire[start:end].hex()==value['descriptor_hex'],'a4_numeric_absolute_span')
    # Span is absolute in JSONB wire (includes version); token-local source is
    # exactly the PostgreSQL scalar text, not a reconstructed Python Value.
    require(value['descriptor_hex']==value['text_hex'],'a4_numeric_local_token')
    expected=case['python_view'];actual=value.get('python_view',{})
    require(actual.get('class')!='resource','a4_numeric_resource_as_data')
    for key in ('status','canonical_hex','category','error','failure_phase'):
        require(actual.get(key)==expected.get(key),'a4_numeric_python_'+key)


def compare_math(request, output):
    mode=request['mode']
    errors={'reversed':'MonotonicOrder','dispatch_before':'MonotonicOrder','restart':'DifferentEpoch','effect':'DifferentEffect','attempt':'DifferentToken','fence':'DifferentToken','owner':'DifferentToken','stale':'StaleReader','timestamp':'InvalidTime'}
    if mode in errors:
        require(output.get('reason')==errors[mode],'a4_clock_reason')
        require(output.get('fake_io')==0,'a4_clock_negative_io');return
    if mode=='timeout':
        seconds=struct.unpack('>d',bytes.fromhex(request['bits']))[0]
        valid=math.isfinite(seconds) and seconds>0
        for key,fn in (('worker',lambda:int(seconds*1000)+5000),('helper',lambda:math.ceil(seconds*1000)+5000),('claim',lambda:min((math.ceil(seconds)+60)*1000,300000))):
            allowed=valid and (seconds<=239 if key=='claim' else seconds*1000+5000<2**63)
            require(output.get(key)==({'value':fn()} if allowed else {'reason':'InvalidTimeout'}),'a4_clock_formula_'+key)
        return
    if mode=='formula':
        ms=request.get('tool_ms',1000);expected={'value':ms+5000} if 1<=ms<=300000 else {'reason':'InvalidTimeout'}
        require(output==dict(default_claim=30000,tool=expected),'a4_clock_formula_domain');return
    lease,server=request.get('lease_us',20000000),request.get('server_us',0)
    if not (-211813488000000000<=lease<9223371331200000000 and -211813488000000000<=server<9223371331200000000):
        require(output.get('reason')=='InvalidTime' and output.get('fake_io')==0,'a4_clock_range');return
    rtt=(request.get('rtt_ns',0)+999)//1000;age=(request.get('age_ns',0)+999)//1000
    received=max(0,lease-server-rtt);remaining=max(0,received-age);required=request.get('required_ms',5000)
    require(output.get('receive_us')==str(received) and output.get('remaining_us')==str(remaining),'a4_clock_remaining')
    require(output.get('full_rpc_us')==str(rtt),'a4_clock_full_rtt')
    require(output.get('guards')==[remaining//1000>required]+[remaining//1000>=required]*3,'a4_clock_operator')


def compare_fault(req, output, held):
    name=req['fault'];healthy=name in ('fragment','held_commit','held_rollback','early_error','notice','delivered_completion','postconsume_checkpoint')
    if name in ('held_commit','held_rollback','early_error','lost_commit','rollback_failure','notice') or name.startswith('cancel_'):
        require(len(held)==1 and held[0]['output'].get('pending') is True,'a4_fault_missing_trace')
        point=held[0]['output']['driver'];require(point[3]=='Running' and point[4] is False,'a4_fault_driver_not_running')
    if name in ('delivered_completion','postconsume_checkpoint'):
        require(len(held)==1 and held[0]['output'].get('pending') is True and held[0]['output'].get('fake_io')==0,'a4_barrier_missing_pending')
        point=held[0]['output']['driver'];require(point[1]==73 and point[3]=='Running','a4_barrier_rfq_not_delivered')
        require(held[0]['output'].get('barrier')==('completion' if name=='delivered_completion' else 'checkpoint'),'a4_barrier_wrong_stage')
    require(type(output.get('fake_io')) is int,'a4_fault_missing_io_trace')
    if healthy:
        require(isinstance(output.get('idle'),list),'a4_fault_expected_idle')
        if name in ('early_error','held_rollback'):require(output['result']['error']['sqlstate']=='22P02','a4_fault_original_sqlstate')
    else:
        require(isinstance(output.get('idle'),dict) and output['idle'].get('reason','').startswith('db_'),'a4_fault_poison_not_proven')
        require(output['fake_io']==0,'a4_fault_external_io')
    if name.startswith('cancel_'):require(output.get('cancelled') is True,'a4_fault_not_cancelled')
    if name=='notice':require(held[0]['output']['driver'][5]>0,'a4_notice_not_delivered')
    if name=='unclosed':require(len(held)==1 and held[0]['output']['driver'][1]==84,'a4_fault_not_intx')


def case_document(ids):
    require(len(ids)==229 and len(set(ids))==229,'a4_proposal_identity')
    return dict(format='v25-a4-exact-cases',v=1,required_ids=ids,cases=[dict(id=i,**recipe(i)) for i in ids],
        pgnum=PGNUM,local_rust_tests=['local_protocol_frames','local_timeout_source_boundaries','local_monotonic_and_binding','local_time_and_private_unix_policy','local_ascii_transmission_and_secret_sentinel','local_recovery_envelope_and_duplicates'],
        regression=dict(a2=224813,a3=762,locks=3,seeds=[0,1,25]),acceptance_requires_actual_execution=True)
