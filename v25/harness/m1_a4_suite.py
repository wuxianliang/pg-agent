"""A4 serial real-PG and A2/A3 regression orchestration.

Import is inert. Only run_pg owns a PrivateFixture. The coordinator must supply
an explicit sole-owner token; no fallback to P0/reference PASS or reduced corpus.
"""
from contextlib import closing
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import select
import shutil
import stat
import tempfile
import time
from uuid import uuid4

from v25.harness.common import ContractError, Unverified, canonical, sha256, private_file_excl
from v25.harness.m1_a1_identity import require
from v25.harness.m1_a4_cases import (READERS, READER_SQL, MUTATIONS, NUMERIC_SQL, IDENTITY_SQL,
    PGNUM, compare_reader, compare_numeric, compare_math, compare_fault, exact_case_set)
from v25.harness.m1_a4_pg import DuplexDriver, Limits, audit_idle, DriverFailure
from v25.harness.fixture import PrivateFixture

ROOT=Path(__file__).resolve().parents[2]

import sys,json.scanner,json.decoder,types,resource,threading,gc,signal,sysconfig
from v25.harness import common
from v24.host import journal

# E11 evidence-only profile; never a business/helper JSON profile.
SQL_EVIDENCE_NATIVE_PROFILE = {'files': [{'path': '/Users/wxl/.local/share/uv/python/cpython-3.12.11-macos-aarch64-none/bin/python3.12', 'size': 49968, 'sha256': 'd049fa6d31f8075e3fcb76517ddaaa666fc2344768d6e7698d3263f79b49db8f'}, {'path': '/Users/wxl/.local/share/uv/python/cpython-3.12.11-macos-aarch64-none/lib/libpython3.12.dylib', 'size': 18037904, 'sha256': 'fbc1492c74309aefca8fa5f0671333155d748b47ab3e48230dd5fc40f69ecbe0'}, {'path': '/Users/wxl/.local/share/uv/python/cpython-3.12.11-macos-aarch64-none/include/python3.12/cpython/pystate.h', 'size': 17228, 'sha256': '11494795dd1d6945fbf8036af5ccf247463e94d405a760924a1c78f78ebfc4ec'}, {'path': '/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/harness/common.py', 'size': 12654, 'sha256': '15187fda5d86b7503ef3d6d8f587ba28a5df22eccb43aa5ea5217c3883d3dcf6'}, {'path': '/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/journal.py', 'size': 12473, 'sha256': 'fd359802212da0ac8217aa262f4c5af5f0a10dc5126afc31074d5a950ce6599d'}, {'path': '/Users/wxl/.local/share/uv/python/cpython-3.12.11-macos-aarch64-none/lib/python3.12/json/__init__.py', 'size': 14020, 'sha256': 'd5d41e2c29049515d295d81a6d40b4890fbec8d8482cfb401630f8ef2f77e4d5'}, {'path': '/Users/wxl/.local/share/uv/python/cpython-3.12.11-macos-aarch64-none/lib/python3.12/json/decoder.py', 'size': 12525, 'sha256': '382cd02af6f7efede5a6d4abbcda1015e5c7a75794b0016022878f9cf32a24f6'}, {'path': '/Users/wxl/.local/share/uv/python/cpython-3.12.11-macos-aarch64-none/lib/python3.12/json/scanner.py', 'size': 2434, 'sha256': '572958017eae8842eeddd0e3d18d3c56cc0a197348224915e1d87ce937841764'}, {'path': '/Users/wxl/.local/share/uv/python/cpython-3.12.11-macos-aarch64-none/lib/python3.12/json/encoder.py', 'size': 16075, 'sha256': '52bfb1b66029cc70fa3bd7fe11df9f2e03922d413407a341b387a22c987f24f8'}], 'json_accelerator_origin': 'built-in', 'python_version': '3.12.11 (main, Sep 18 2025, 19:41:45) [Clang 20.1.4 ]'}
SQL_EVIDENCE_RESOURCES = dict(recursionlimit=32768, operation_seconds=180, rss_bytes=4294967296,
    file_bytes=536870912, native_profile='CPython-3.12.11-original-code-C-first-local-fallback')

def _evidence_native_inputs():
    import _json
    std=Path(sysconfig.get_path('stdlib'))
    paths=[Path(sys.executable).resolve(),Path(sys.base_prefix)/'lib/libpython3.12.dylib',
        Path(sys.base_prefix)/'include/python3.12/cpython/pystate.h',ROOT/'v25/harness/common.py',
        ROOT/'v24/host/journal.py',*[std/'json'/n for n in ('__init__.py','decoder.py','scanner.py','encoder.py')]]
    if _json.__spec__.origin not in ('built-in','frozen'):paths.append(Path(_json.__spec__.origin))
    return dict(files=[dict(path=str(x),size=x.stat().st_size,sha256=hashlib.sha256(x.read_bytes()).hexdigest()) for x in paths],
        json_accelerator_origin=_json.__spec__.origin,python_version=sys.version)

LIMIT=32768;WALL=180.;RSS=4*1024**3;MAX_FILE_BYTES=512*1024**2
NAMES=frozenset(('a4-sql-observations-before-validation.json','a4-sql-witness.json'))
_LOCK=threading.Lock();_ACTIVE=None;_FATAL=False;_LAST_OBSERVATION=None
_clock=time.monotonic
_STDLIB=str(Path(sysconfig.get_path('stdlib')).resolve())+'/'
_SOURCE=__file__
_ORIG_LOADS=json.loads
_ORIG_DEFAULT=json._default_decoder
_ORIG_SCANSTRING=json.decoder.scanstring
_ORIG_FACTORY=json.scanner.make_scanner
_ORIG_DECODER=json.JSONDecoder
_ORIG_SCAN=common.scan_secrets
_ORIG_FILE=common.private_file_excl
_ORIG_WRITE=common.EvidenceStore.write
_ORIG_CANONICAL=common.canonical

def _codes(code):
 out={code}
 for item in code.co_consts:
  if isinstance(item,types.CodeType):out.update(_codes(item))
 return out

class BoundaryError(common.ContractError):pass
class ResourceError(common.Unverified):pass
class RestoreFatal(BaseException):pass

class _PyDecoder(json.JSONDecoder):
 def __init__(self,**kwargs):
  super().__init__(**kwargs)
  self.scan_once=json.scanner.py_make_scanner(self)

class _Shim:
 __slots__=('stats',)
 def __init__(self,stats):self.stats=stats
 def loads(self,raw):
  self.stats['loads']+=1
  try:return _ORIG_LOADS(raw)
  except RecursionError:
   self.stats['fallbacks']+=1
   self.stats['fallback_inputs'].append(dict(size=len(raw),sha256=hashlib.sha256(raw if type(raw) is bytes else bytes(raw) if type(raw) is bytearray else raw.encode('utf8',errors='surrogatepass')).hexdigest()))
   return _ORIG_LOADS(raw,cls=_PyDecoder)
 dumps=staticmethod(json.dumps)


def _file_limit():
 # Fixed production evidence budget. No callable/configuration argument.
 return MAX_FILE_BYTES

def _clone(original,namespace):
 fn=types.FunctionType(original.__code__,namespace,original.__name__,original.__defaults__,original.__closure__)
 fn.__kwdefaults__=original.__kwdefaults__;fn.__annotations__=original.__annotations__
 fn.__qualname__=original.__qualname__
 return fn

def _namespace(stats):
 g=common.__dict__.copy();g['json']=_Shim(stats)
 g['scan_secrets']=_clone(_ORIG_SCAN,g);g['private_file_excl']=_clone(_ORIG_FILE,g)
 write=_clone(_ORIG_WRITE,g)
 assert set(g)==set(common.__dict__) and {k for k in g if g[k] is not common.__dict__[k]}=={'json','scan_secrets','private_file_excl'}
 for orig,clone in ((_ORIG_SCAN,g['scan_secrets']),(_ORIG_FILE,g['private_file_excl']),(_ORIG_WRITE,write)):
  assert clone is not orig and clone.__code__ is orig.__code__ and clone.__defaults__ is orig.__defaults__ and clone.__kwdefaults__ is orig.__kwdefaults__ and clone.__closure__ is orig.__closure__ and clone.__globals__ is g
 assert g['canonical'] is _ORIG_CANONICAL and _ORIG_CANONICAL.__globals__ is common.__dict__
 return g,write


def _json_identity():
 return (json.loads,json._default_decoder,json._default_decoder.scan_once,json.decoder.scanstring,json.scanner.make_scanner,json.JSONDecoder,json.decoder.JSONDecoder,json.scanner.c_make_scanner)

def _monitoring():
 return tuple((sys.monitoring.get_tool(i),sys.monitoring.get_events(i)) for i in range(6))

def _signals():
 return tuple((int(n),signal.getsignal(n)) for n in sorted(signal.valid_signals(),key=int) if n not in (signal.SIGKILL,signal.SIGSTOP))

def _state():
 return (sys.getrecursionlimit(),sys.gettrace(),sys.getprofile(),sys.get_int_max_str_digits(),_json_identity(),_monitoring(),_signals(),signal.getitimer(signal.ITIMER_REAL),gc.isenabled())

def _same_state(before,after):
 # An unsupported inherited timer is REFUSED without changing it. Its natural
 # countdown is not a restoration failure; no timer is reset or extended.
 if before[:7]!=after[:7] or before[8:]!=after[8:]:return False
 a,b=before[7],after[7]
 return a==b if a[0]==0 else (a[1]==b[1] and 0<=b[0]<=a[0])

def _native(value,deadline):
 work=[(value,False)];ancestors=set();ticks=0
 while work:
  v,leave=work.pop();ty=type(v);ticks+=1
  if ticks%2048==0 and (_clock()>deadline or resource.getrusage(resource.RUSAGE_SELF).ru_maxrss>RSS):raise ResourceError('e11_evidence_budget')
  if ty in (dict,list,tuple,set,frozenset):
   if leave:ancestors.remove(id(v));continue
   if id(v) in ancestors:raise BoundaryError('e11_cyclic_metadata')
   ancestors.add(id(v));work.append((v,True))
   if ty is dict:
    for k,x in v.items():work.append((k,False));work.append((x,False))
   else:work.extend((x,False) for x in v)
  elif ty not in (str,bytes,bytearray,int,float,bool,type(None)):
   raise BoundaryError('e11_custom_metadata')

_ALLOWED=set();_CLONE_CODES=set()
for fn in (_ORIG_SCAN,_ORIG_FILE,_ORIG_WRITE):
 _CLONE_CODES.update(_codes(fn.__code__))
_ALLOWED.update(_CLONE_CODES)
for fn in (_ORIG_CANONICAL,common.sha256,common._no_symlink_components,journal._scan_secrets):_ALLOWED.update(_codes(fn.__code__))
_CANCEL_CODES=_codes(common.cancellation_scope.__wrapped__.__code__)
_ALLOWED.update(_CANCEL_CODES)


def write_sql_evidence(store,name,record):
 """Fixed synchronous API. Original receipt only; decoded values stay in evidence scanning."""
 global _ACTIVE,_FATAL,_LAST_OBSERVATION
 acquired=False;guard_installed=False;limit_obligation=False;gc_obligation=False;before=None;result=None;original_error=None;restore_errors=[];deadline=None;native_before=None
 stats=dict(loads=0,fallbacks=0,fallback_inputs=[],original_scan_calls=0,original_file_calls=0,original_write_calls=0,canonical_calls=0,journal_calls=0,fsync_calls=0,entry_frames=0,guard_calls=0,unexpected_calls=0)
 try:
  deadline=_clock()+WALL
  if type(store) is not common.EvidenceStore:raise BoundaryError('e11_store_type')
  if _FATAL:raise RestoreFatal('e11_process_tainted')
  if _ACTIVE is not None:_ACTIVE['tainted']=True
  if type(name) is not str or name not in NAMES:raise BoundaryError('e11_fixed_name')
  if threading.current_thread() is not threading.main_thread() or set(sys._current_frames())!={threading.get_ident()}:raise BoundaryError('e11_threads')
  acquired=_LOCK.acquire(blocking=False)
  if not acquired:raise BoundaryError('e11_nonreentrant')
  before=_state()
  if before[0]!=1000 or before[1] is not None or before[2] is not None or before[3]!=4300 or before[4]!=(_ORIG_LOADS,_ORIG_DEFAULT,_ORIG_DEFAULT.scan_once,_ORIG_SCANSTRING,_ORIG_FACTORY,_ORIG_DECODER,_ORIG_DECODER,json.scanner.c_make_scanner):raise BoundaryError('e11_entry_profile')
  if any(tool is not None or events for tool,events in before[5]) or before[7]!=(0.,0.):raise BoundaryError('e11_instrumentation_or_timer')
  for _,handler in before[6]:
   if callable(handler) and handler is not signal.default_int_handler and getattr(handler,'__code__',None) not in _CANCEL_CODES:raise BoundaryError('e11_signal_handler')
  if sys.unraisablehook is not sys.__unraisablehook__ or sys.excepthook is not sys.__excepthook__ or 'sitecustomize' in sys.modules or 'usercustomize' in sys.modules:raise BoundaryError('e11_unknown_lifecycle')
  if gc.callbacks or sys.get_asyncgen_hooks()!=(None,None):raise BoundaryError('e11_unknown_gc_or_async_hooks')
  native_before=_evidence_native_inputs()
  if native_before!=SQL_EVIDENCE_NATIVE_PROFILE:raise BoundaryError('e11_native_profile')
  _native(record,deadline)
  frame=sys._getframe()
  while frame:stats['entry_frames']+=1;frame=frame.f_back
  if stats['entry_frames']>=256:raise BoundaryError('e11_entry_depth')
  namespace,write=_namespace(stats);active=dict(tainted=False);_ACTIVE=active
  def guard(frame,event,arg):
   stats['guard_calls']+=1
   if event=='call':
    code=frame.f_code;filename=code.co_filename
    if code in _CLONE_CODES and frame.f_globals is not namespace:
     active['tainted']=True;raise BoundaryError('e11_wrong_clone_namespace')
    if code is _ORIG_FILE.__code__:
     encoded=frame.f_locals['raw']
     if type(encoded) is bytes and len(encoded)>_file_limit():raise ResourceError('e11_evidence_file_budget')
    for co,key in ((_ORIG_SCAN.__code__,'original_scan_calls'),(_ORIG_FILE.__code__,'original_file_calls'),(_ORIG_WRITE.__code__,'original_write_calls'),(_ORIG_CANONICAL.__code__,'canonical_calls'),(journal._scan_secrets.__code__,'journal_calls')):
     if code is co:stats[key]+=1
    allowed=code in _ALLOWED or code in _OWN_CODES or (filename.startswith(_STDLIB) and '/site-packages/' not in filename) or (filename.startswith('<frozen ') and (frame.f_globals.get('__name__','').split('.')[0] in sys.stdlib_module_names or frame.f_globals.get('__name__','').startswith(('importlib.','_frozen_importlib'))))
    if not allowed:
     active['tainted']=True;stats['unexpected_calls']+=1;raise BoundaryError('e11_business_origin')
   elif event=='c_call':
    fn=getattr(arg,'__name__','')
    if fn=='fsync':stats['fsync_calls']+=1
    if fn in ('start_new_thread','start','exec','eval','addaudithook','settrace','setprofile','setrecursionlimit','set_int_max_str_digits') and frame.f_code is not write_sql_evidence.__code__:
     active['tainted']=True;raise BoundaryError('e11_forbidden_c_call')
   if stats['guard_calls']%2048==0 and (_clock()>deadline or resource.getrusage(resource.RUSAGE_SELF).ru_maxrss>RSS):raise ResourceError('e11_evidence_budget')
  # All obligations precede mutations; origin guard stays until final restore.
  guard_installed=True;sys.setprofile(guard)
  sys.audit('e11.namespace.lifecycle_probe')
  gc_obligation=True;gc.disable()
  limit_obligation=True;sys.setrecursionlimit(LIMIT)
  if sys.getrecursionlimit()!=LIMIT:raise BoundaryError('e11_install_limit')
  result=types.MethodType(write,store)(name,record)
  if active['tainted'] or sys.getprofile() is not guard:raise BoundaryError('e11_guard_tainted')
  if _clock()>deadline or resource.getrusage(resource.RUSAGE_SELF).ru_maxrss>RSS:raise ResourceError('e11_evidence_budget')
 except BaseException as error:
  original_error=error
  if type(store) is common.EvidenceStore:store.poisoned=True
 finally:
  # Each restore is independent. No decoded state escapes; no global JSON writes.
  if limit_obligation:
   try:sys.setrecursionlimit(before[0])
   except BaseException as error:restore_errors.append(type(error).__name__)
  if gc_obligation:
   try:
    if before[8]:gc.enable()
    else:gc.disable()
   except BaseException as error:restore_errors.append(type(error).__name__)
  if native_before is not None:
   try:
    if _evidence_native_inputs()!=native_before:raise BoundaryError('e11_native_drift')
   except BaseException as error:restore_errors.append(type(error).__name__)
  if guard_installed:
   try:
    if sys.gettrace() is not before[1]:sys.settrace(before[1])
   except BaseException as error:restore_errors.append(type(error).__name__)
   try:sys.setprofile(before[2])
   except BaseException as error:restore_errors.append(type(error).__name__)
  if acquired:
   try:
    if before is not None and not _same_state(before,_state()):restore_errors.append('StateMismatch')
   except BaseException as error:restore_errors.append(type(error).__name__)
   _ACTIVE=None
   try:_LOCK.release()
   except BaseException as error:restore_errors.append(type(error).__name__)
  if restore_errors:
   _FATAL=True
   if type(store) is common.EvidenceStore:store.poisoned=True
   # Non-recoverable teardown: no caller can catch and continue business.
   os.write(2,b'E11_RESTORE_FATAL '+json.dumps(dict(poisoned=bool(store.poisoned),errors=restore_errors,original=None if original_error is None else type(original_error).__name__),sort_keys=True).encode()+b'\n')
   os._exit(74)
 if original_error is None and (_clock()>deadline or resource.getrusage(resource.RUSAGE_SELF).ru_maxrss>RSS):
  store.poisoned=True;original_error=ResourceError('e11_evidence_budget')
 _LAST_OBSERVATION=dict(stats,native_profile_verified=native_before is not None,terminal_error=None if original_error is None else type(original_error).__name__)
 if original_error is not None:raise original_error
 return result

# Explicit candidate helper objects ONLY. Safe if transplanted beside suite business code.
_OWN_FUNCTIONS=(_evidence_native_inputs,_codes,_file_limit,_clone,_namespace,_json_identity,_monitoring,_signals,_state,_same_state,_native,write_sql_evidence,_PyDecoder.__init__,_Shim.__init__,_Shim.loads)
_OWN_CODES=set()
for _function in _OWN_FUNCTIONS:_OWN_CODES.update(_codes(_function.__code__))



def file_identity(path):
    digest=hashlib.sha256();size=0
    with path.open('rb') as source:
        for chunk in iter(lambda:source.read(1024*1024),b''):digest.update(chunk);size+=len(chunk)
    return dict(size=size,sha256=digest.hexdigest())


class AsyncAudit:
    """Fixture-only libpq connection. Connect/query both have absolute deadlines.

    No cancellation socket: timeout closes this fixture connection and fails.
    It never grants product admission, and is registered by actual backend PID.
    """
    def __init__(self,dsn,witness,seconds=4,deadline=None):
        import psycopg2
        self.seconds,self.callback_limit=seconds,deadline or [None]
        self.in_transaction=False
        self.connection=psycopg2.connect(dsn,async_=True)
        self.poll(self.deadline())
        witness.register_observer(self.connection)
    def deadline(self):
        local=time.monotonic()+self.seconds
        return min(local,self.callback_limit[0]) if self.callback_limit[0] is not None else local
    def poll(self,deadline):
        from psycopg2.extensions import POLL_OK,POLL_READ,POLL_WRITE
        while True:
            if time.monotonic()>=deadline:
                self.connection.close()
                raise ContractError('a4_audit_deadline')
            state=self.connection.poll()
            if state==POLL_OK:return
            require(state in (POLL_READ,POLL_WRITE),'a4_audit_poll_state')
            select.select([self.connection.fileno()] if state==POLL_READ else [],[self.connection.fileno()] if state==POLL_WRITE else [],[],max(0,deadline-time.monotonic()))
    def query(self,sql,params=()):
        deadline=self.deadline()
        if time.monotonic()>=deadline:
            self.connection.close();raise ContractError('a4_audit_deadline')
        try:
            with self.connection.cursor() as cursor:
                cursor.execute(sql,params);self.poll(deadline)
                return cursor.fetchall() if cursor.description else []
        except BaseException as error:
            # Preserve ordinary SQLSTATE/rollback behavior. Cancellation and
            # unknown failures close this nonblocking libpq connection now.
            if getattr(error,'pgcode',None) is None:self.connection.close()
            raise
    def activity(self,pids):
        rows=self.query('SELECT pid,usename,state,xact_start FROM pg_catalog.pg_stat_activity WHERE pid=ANY(%s::int4[]) ORDER BY pid',(list(pids),))
        return [dict(pid=r[0],usename=r[1],state=r[2],xact_start=r[3].isoformat() if r[3] is not None else None) for r in rows]
    def get_backend_pid(self):return self.connection.get_backend_pid()
    def cursor(self):
        parent=self
        class Cursor:
            def __enter__(self):return self
            def __exit__(self,*args):return False
            def execute(self,sql,params=()):
                if not parent.in_transaction:
                    parent.query('BEGIN');parent.in_transaction=True
                self.rows=parent.query(sql,params);self.index=0
            def fetchone(self):
                if self.index>=len(self.rows):return None
                row=self.rows[self.index];self.index+=1;return row
            def fetchall(self):
                rows=self.rows[self.index:];self.index=len(self.rows);return rows
        return Cursor()
    def commit(self):
        if self.in_transaction:
            self.query('COMMIT');self.in_transaction=False
    def rollback(self):
        if self.in_transaction:
            self.query('ROLLBACK');self.in_transaction=False
    def close(self):self.connection.close()


PARAMETER_DETAIL_PREFIXES=('DETAIL:  parameters: ','DETAIL:  Parameters: ')


def a4_log_records(raw):
    """A4 PG records: only physical LF separates lines; preserve all content."""
    text=raw.decode('utf-8','strict');records=[]
    if not text:return records
    for line in text.removesuffix('\n').split('\n'):
        match=re.fullmatch(r'P0SQL (\d+) (.*?) (\S+) (.*)',line)
        if match:
            pid,app,login,message=match.groups()
            records.append(dict(pid=int(pid),application=app,login=login,message=message))
        else:
            require(not line.startswith('P0SQL '),'a4_sql_record_header')
            if records:records[-1]['message']+='\n'+line
            elif line:raise ContractError('a4_sql_record_header')
    return records


def parameter_detail(message):
    prefix=next((p for p in PARAMETER_DETAIL_PREFIXES if message.startswith(p)),None)
    require(prefix is not None,'a4_sql_parameter_detail')
    text=message[len(prefix):];values=[];at=0
    while at<len(text):
        match=re.match(r'\$(\d+) = ',text[at:]);require(match is not None,'a4_sql_parameter_frame')
        require(int(match[1])==len(values)+1,'a4_sql_parameter_index');at+=match.end()
        if text.startswith('NULL',at):value=None;at+=4
        else:
            require(text[at:at+1]=="'",'a4_sql_parameter_quote');at+=1;parts=[]
            while True:
                require(at<len(text),'a4_sql_parameter_truncated')
                if text[at]=="'":
                    if text[at+1:at+2]=="'":parts.append("'");at+=2;continue
                    at+=1;break
                parts.append(text[at]);at+=1
            value=''.join(parts)
        values.append(value)
        if at==len(text):break
        require(text[at:at+2]==', ','a4_sql_parameter_separator');at+=2
    return values


def actual_sql_events(records,pids):
    # Retain original records; enrich only A4's copy with the immediately
    # correlated PID DETAIL. No modification of the old parser/validator.
    from v25.harness.m1_reference_capabilities import sql_events
    statements,duplicates=sql_events(records,pids);by_pid={};index=0;last={};errors=set();parse_errors={};statement_index={}
    for record_index,row in enumerate(records):
        pid=row['pid'];message=row['message']
        if pid not in pids:continue
        if message.startswith('ERROR:'):
            errors.add(pid)
            match=re.fullmatch(r'ERROR:\s+function (v24\.[a-z_]+)\(([^()\r\n]*)\) does not exist(?: at character [1-9][0-9]*)?',message)
            parse_errors[pid]=dict(phase='function_lookup',function=match[1],argument_types=match[2].split(', ')) if match else None
        if re.match(r'^(?:LOG:\s+(?:statement:|execute [^:]+:)|STATEMENT:)',message):
            sql=re.split(r'^(?:LOG:\s+(?:statement:|execute [^:]+:)|STATEMENT:)\s*',message,maxsplit=1)[-1]
            if message.startswith('STATEMENT:') and pid in errors and last.get(pid)==sql:
                errors.discard(pid);continue
            require(index<len(statements),'a4_sql_event_alignment')
            event=statements[index];index+=1;require(event['pid']==pid and event['sql']==sql,'a4_sql_event_alignment')
            event['parameters']=None;event['executed']=not message.startswith('STATEMENT:')
            event['parse_error']=parse_errors.pop(pid,None) if not event['executed'] else None
            if event['executed']:parse_errors.pop(pid,None)
            by_pid[pid]=event;last[pid]=sql;statement_index[pid]=record_index
        elif message.startswith(PARAMETER_DETAIL_PREFIXES):
            require(pid in by_pid,'a4_sql_parameter_without_statement')
            require(by_pid[pid]['parameters'] is None,'a4_sql_parameter_duplicate')
            require(statement_index[pid]==record_index-1,'a4_sql_parameter_correlation')
            by_pid[pid]['parameters']=parameter_detail(message)
    require(index==len(statements),'a4_sql_event_alignment')
    return statements,duplicates


def validate_sql_record(record):
    from v25.harness.m1_reference_capabilities import SETS
    pairs=record['pairs'];connections=record['connections'];statements=record['statements']
    allowed=set(SETS)|set(READER_SQL.values())|set(MUTATIONS)|{NUMERIC_SQL,IDENTITY_SQL,'BEGIN','COMMIT','ROLLBACK'}
    product_pids={p for pair in pairs for p in pair}
    require(len(product_pids)==2*len(pairs),'a4_sql_pid_reuse')
    # Startup-abort partitions have one authenticated connection, no setup/RPC.
    require({r['pid'] for r in connections}==product_pids|set(record['startup_pids']),'a4_sql_third_connection')
    roles={pid:role for pair in pairs for pid,role in zip(pair,('control','service'))}
    for row in statements:
        require(row['sql'] in allowed,'a4_sql_escape')
        if row['pid'] in record['startup_pids']:require(False,'a4_sql_aborted_startup_executed')
        role=roles[row['pid']]
        require(row['login']==record['users'][role],'a4_sql_login')
        if row['sql'] in MUTATIONS:
            require(role==('service' if row['sql']==MUTATIONS[0] else 'control'),'a4_sql_mutation_route')

    for pid in product_pids:
        sql=[r['sql'] for r in statements if r['pid']==pid]
        require(sql[:8]==['BEGIN',*SETS,IDENTITY_SQL,'COMMIT'],'a4_sql_session_five')
        require(not any(s.startswith('SET ') for s in sql[8:]),'a4_sql_extra_setup')
        state='idle'
        for statement in sql[8:]:
            if statement=='BEGIN' and state=='idle':state='begun'
            elif statement in set(READER_SQL.values())|set(MUTATIONS)|{NUMERIC_SQL} and state=='begun':state='queried'
            elif statement=='COMMIT' and state=='queried':state='idle'
            elif statement=='ROLLBACK' and (state in ('begun','queried') or pid in record['poisoned_pids']):state='idle'
            else:raise ContractError('a4_sql_transaction_sequence')
        require(state=='idle' or pid in record['poisoned_pids'],'a4_sql_transaction_tail')
    actual_core=set();calls=record['calls']
    require(len({c['id'] for c in calls})==len(calls),'a4_sql_call_duplicate')
    for pid in product_pids:
        transactions=[]
        for row in [r for r in statements if r['pid']==pid][8:]:
            if row['sql']=='BEGIN':transactions.append([])
            elif row['sql'] in set(READER_SQL.values())|set(MUTATIONS)|{NUMERIC_SQL}:
                require(bool(transactions),'a4_sql_query_without_begin');transactions[-1].append(row)
        ledger=[c for c in calls if c['pid']==pid]
        require(len(transactions)==len(ledger),'a4_sql_call_count')
        for call,queries in zip(ledger,transactions):
            if call['optional'] and not queries:continue
            require(len(queries)==1,'a4_sql_call_missing');row=queries[0]
            require(row['sql']==call['sql'],'a4_sql_call_template')
            if row['sql'] in READER_SQL.values():
                name=next(n for n,s in READER_SQL.items() if s==row['sql']);actual_core.add(name)
                r15=call['op']=='service_reader' and call['id']==('A4-READER-'+name.upper()+'-SERVICE_R15_EXECUTE:0')
                require(roles[pid]==('service' if r15 else 'control'),'a4_sql_reader_route')
            elif row['sql'] in MUTATIONS:actual_core.add('advance' if row['sql']==MUTATIONS[0] else 'command_recover')
            if call.get('parse_rejection') is not None:
                validate_limit_parse_rejection(call,row)
            elif call['parameters'] is None:
                frozen_utf8=(call['id']=='A4-PGNUM:SOURCE-invalid-utf8' and call['op']=='numeric' and
                    call['role']=='control' and roles[pid]=='control' and call['sql']==NUMERIC_SQL and call['bind_error']=='22021' and
                    row.get('parse_error') is None)
                require((call['bind_error'] in ('22P02','22003','22007','22008','22023','22P05') or frozen_utf8) and
                    not row['executed'] and row['parameters'] is None,'a4_sql_unwitnessed_parameters')
            else:require(row['parameters']==call['parameters'],'a4_sql_parameter_values')
    require(actual_core==set(READERS)|{'advance','command_recover'},'a4_sql_core11')
    return True


class A4Witness:
    """Reuse logging bootstrap, NOT P0's narrower finish validator."""
    def __init__(self,fixture,store):
        from v25.harness.m1_reference_capabilities import SqlWitness
        self.base=SqlWitness(fixture,store,label='a4-sql');self.store=store
        self.pairs=[];self.startup_pids=[];self.calls=[];self.poisoned_pids=set();self.callback_limit=[None]
        from psycopg2.extensions import parse_dsn
        self.users={role:parse_dsn(fixture.db.role_dsn('admin' if role=='control' else 'service'))['user'] for role in ('control','service')}
    def register_observer(self,connection):self.base.register_observer(connection)
    def finish(self):
        raw=self.base.log.read_bytes()[self.base.offset:];self.store.write('a4-server-log.txt',raw,raw=True)
        records=a4_log_records(raw);connections=[]
        for row in records:
            match=re.match(r'^LOG:\s+connection authorized: user=(\S+) database=(\S+)(?: application_name=(\S+))?$',row['message'])
            if match and row['pid'] not in self.base.maintenance:
                require(match[1] in self.users.values(),'a4_sql_unregistered_connection')
                connections.append(dict(pid=row['pid'],login=match[1],application=match[3]))
        pids={r['pid'] for r in connections}
        statements,duplicates=actual_sql_events(records,pids)
        startup=sorted(pids-{p for pair in self.pairs for p in pair})
        require(len(startup)==2 and startup==sorted(self.startup_pids),'a4_sql_startup_abort_count')
        record=dict(pairs=self.pairs,connections=connections,statements=statements,startup_pids=startup,
            calls=self.calls,users=self.users,poisoned_pids=sorted(self.poisoned_pids),
            duplicate_error_statements=duplicates,raw_log=file_identity(self.store.path/'a4-server-log.txt'))
        write_sql_evidence(self.store,'a4-sql-observations-before-validation.json',record)
        validate_sql_record(record);write_sql_evidence(self.store,'a4-sql-witness.json',record);return record


def resolve(value,context):
    if isinstance(value,str) and value.startswith('$'):
        require(value[1:] in context,'a4_fixture_binding:'+value[1:]);return deepcopy(context[value[1:]])
    if isinstance(value,list):return [resolve(v,context) for v in value]
    if isinstance(value,dict):return {k:resolve(v,context) for k,v in value.items()}
    return value


def seed_context(fixture,store,witness,install_rows):
    from v24.s6.g5_support import new_scope,seed_claim
    admin=AsyncAudit(fixture.db.role_dsn('admin'),witness,deadline=witness.callback_limit)
    owner=AsyncAudit(fixture.db.role_dsn('owner'),witness,deadline=witness.callback_limit)
    for conn in (admin,owner):
        with conn.cursor() as c:c.execute("SET statement_timeout = '4s'")
        conn.commit()
    request_key='a4-root-'+uuid4().hex
    new_scope(admin,request_key)
    # Read real run/install/fiber rows created by the public install lifecycle.
    # Positive readers must not all pass by observing nonexistent UUIDs.
    run=install_rows[0]['run']
    with owner.cursor() as cursor:
        cursor.execute('SELECT r.scope_id::text,f.install_id::text FROM v24.runs r JOIN v24.fibers f ON f.fiber_id=r.owner_fiber_id WHERE r.run_id=%s',(run,))
        row=cursor.fetchone();require(row is not None,'a4_reader_live_fixture')
    owner.rollback();scope,install=row
    effect=seed_claim(owner,scope,claim_owner='original text owner',lease_until=datetime.now(timezone.utc)+timedelta(minutes=30))
    ready=seed_claim(owner,scope,status='ready');owner.commit()
    context=dict(scope=scope,effect=effect,ready_effect=ready,run=run,
        install=install,request_key=request_key,
        missing='ffffffff-ffff-ffff-ffff-ffffffffffff',cursor_id='00000000-0000-0000-0000-000000000000',
        cursor_time='2000-01-01T00:00:00Z',token=dict(attempt=1,fence=1,owner='original text owner'),
        uuid_upper=effect.upper(),uuid_braces='{'+effect+'}',uuid_compact=effect.replace('-',''),
        journal_path=str(store.path/'clock-journal'/'journal.jsonl'))
    (store.path/'clock-journal').mkdir(mode=0o700)
    return context,admin,owner


def reference_reader(audit,req):
    name=req['reader'];args=req['args'];ordered=[]
    for key in READERS[name]:ordered.append(args.get(key,64 if key=='limit' else None))
    # Fixed template, only placeholders differ between libpq/tokio protocols.
    template=READER_SQL[name].split(',pg_catalog.clock_timestamp()')[0]
    template=re.sub(r'\$\d+','%s',template)
    template=template.replace('SELECT ','SELECT (',1)+')::text'
    try:
        rows=audit.query(template,tuple(ordered));text=rows[0][0].encode('utf-8')
    except Exception as error:
        sqlstate=getattr(error,'pgcode',None)
        if not sqlstate:raise
        return dict(sqlstate=sqlstate)
    from v24.host.journal import canonical_json
    return dict(text_hex=text.hex(),python_hex=canonical_json(json.loads(text)).encode('utf-8').hex())


def rpc_requests(variant,fixture,context,admin,owner):
    from v24.s6.g5_support import new_scope,seed_claim
    scope=new_scope(admin,'a4-recover-'+uuid4().hex)
    key='a4-original-key-'+uuid4().hex
    if variant.startswith('RECOVER_'):
        if variant in ('RECOVER_MALFORMED','RECOVER_DUP_EFFECT'):
            applied=[] if variant=='RECOVER_MALFORMED' else [dict(kind='host_prepare',action='reset_ready',effect_id=context['effect'])]*2
            envelope=dict(v=1,disposition='committed',recovery=dict(scope_id=scope,applied=applied,skipped=[],manual_debt=0,has_more=False))
            if variant=='RECOVER_MALFORMED':
                requests=[]
                for skipped,reason in [([None],'db_recovery_skipped_identity'),([1],'db_recovery_skipped_identity'),([{}],'db_recovery_skipped_identity'),([dict(effect_id='bad',reason='manual')],'db_recovery_skipped_identity'),([dict(effect_id=context['effect'])],'db_recovery_skipped_reason'),([dict(effect_id=context['effect'],reason='invented')],'db_recovery_skipped_reason'),([dict(effect_id=context['effect'],reason='manual')]*2,'db_recovery_duplicate')]:
                    altered=deepcopy(envelope);altered['recovery']['skipped']=skipped
                    requests.append(dict(action='recovery_shape',scope=scope,source_hex=canonical(altered).hex(),expected_reason=reason))
                envelope['recovery']['has_more']=0
                requests.append(dict(action='recovery_shape',scope=scope,source_hex=canonical(envelope).hex(),expected_reason='db_recovery_more'))
                return requests,{}
            return [dict(action='recovery_shape',scope=scope,source_hex=canonical(envelope).hex(),expected_reason='db_recovery_duplicate')],{}
        count=17 if variant=='RECOVER_HAS_MORE' else 16 if variant in ('RECOVER_APPLIED16','RECOVER_DEFAULT16_ORIGINAL_KEY') else 0
        for _ in range(count):seed_claim(owner,scope)
        if variant=='RECOVER_MANUAL_ONLY':
            for _ in range(3):seed_claim(owner,scope,replay_policy='manual')
        owner.commit()
        if variant=='RECOVER_DOMAIN_ERROR':scope=context['missing']
        req=dict(action='rpc',op='recover',scope=scope,request_key=key)
        if variant!='RECOVER_DEFAULT16_ORIGINAL_KEY':req['limit']=16
        requests=[req]
        if variant=='RECOVER_DEFAULT16_ORIGINAL_KEY':requests.append(deepcopy(req))
        return requests,dict(applied=min(16,count),manual_debt='3' if variant=='RECOVER_MANUAL_ONLY' else '0',has_more=count>16,domain=variant=='RECOVER_DOMAIN_ERROR')
    if variant=='CLAIM_LEASE_INT_BOOL_NEGATIVE':
        # Every boundary has its own untouched ready row. A previous claim,
        # including the TX suite's service claim, cannot satisfy this case.
        requests=[dict(action='rpc',op='claim',effect=seed_claim(owner,scope,status='ready'),lease_ms=n)
                  for n in (True,0,-1,1,300000,300001)]
        owner.commit()
        require(len({r['effect'] for r in requests})==6,'a4_claim_boundary_fixture_isolation')
        return requests,dict(claim_boundaries=True)
    if variant in ('COMMIT_UNCERTAIN_NO_NEW_KEY','SQLSTATE_PRESERVED'):
        req=dict(action='rpc',op='recover',scope=scope,request_key=key) if variant.startswith('COMMIT') else dict(action='rpc',op='claim',effect='invalid-uuid',lease_ms=30000)
        return ([dict(action='fault',fault='lost_commit',role='control',rpc=req,fresh_after=True)] if variant.startswith('COMMIT') else [req]),dict(sqlstate='22P02' if variant=='SQLSTATE_PRESERVED' else None)
    # Real public install creates a valid host_prepare effect. This setup is
    # fixture-only and finishes before the product claim/settle requests.
    from v25.harness.m1_preflight import _legacy_descriptor
    realm='a4-settle-'+uuid4().hex
    manifest=canonical(dict(identity='a4.settle',version='1',requires=[],provides=[dict(realm=realm,key='a4.probe',descriptor=_legacy_descriptor(1))],adapter_digest='\\x'+'3'*64))
    with admin.cursor() as c:
        c.execute('SELECT v24.install(%s,NULL,%s,%s,%s)',(scope,manifest,bytes.fromhex('2'*64),'a4-install-'+uuid4().hex));installed=c.fetchone()[0]
    admin.commit();require('error' not in installed,'a4_settle_install')
    iid=installed['emitted'][0]
    with owner.cursor() as c:
        c.execute("SELECT effect_id::text FROM v24.effects WHERE kind='host_prepare' AND request->>'install_id'=%s",(iid,));effect=c.fetchone()[0]
    owner.rollback()
    claim=dict(action='rpc',op='claim',effect=effect,lease_ms=30000)
    settle=dict(action='rpc',op='settle',effect=effect,token='$latest_token',kind='host_prepare',result_hex=canonical(dict(v=1)).hex(),**{'class':'success'})
    if variant=='TOKEN_CHANGED_ZERO_OLD_SETTLE':
        return [claim,dict(action='token_changed',effect=effect,token='$latest_token')],dict(token_changed=True)
    if variant=='STALE_CLAIM_DOMAIN_ERROR':
        settle['token']=dict(attempt=1,fence=1,owner='old text owner')
    if variant=='ORIGINAL_TOKEN_SETTLE':
        sources=[b'{"z":NaN,"a":"\\ud800"}',b'{"a":"\\ud800","z":NaN}',
            b'{"z":NaN,"a":"\\ud800","z":1.5e1}',b'{"a":"\\ud800","z":NaN,"a":1}',
            b'{"z":Infinity,"a":"\\ud800"}',b'{"a":"\\ud800","z":Infinity}']
        bad=[dict(settle,result_hex=s.hex(),transmission_compare=True) for s in sources]
        return [claim,*bad,settle],dict(stale=False)
    return [claim,settle],dict(stale=variant!='ORIGINAL_TOKEN_SETTLE')


def assert_rpc(expected,req,out,context):
    if req['action']=='token_changed':
        require(out==dict(reason='DifferentToken',old_settle_calls=0,fake_io=0),'a4_changed_token_zero_settle');return
    if req['action']=='recovery_shape':require(out.get('error',{}).get('reason')==req['expected_reason'],'a4_recovery_shape_reason');return
    if req['action']=='fault':return
    if expected.get('sqlstate'):
        require(out.get('error',{}).get('reason')=='db_postgres','a4_rpc_sqlstate_class')
        require(out.get('error',{}).get('sqlstate')==expected['sqlstate'],'a4_rpc_sqlstate');return
    if req['op']=='recover':
        value=out.get('value',{});response=value.get('response',{})
        require(response.get('server_micros') is None,'a4_mutation_clock_projection')
        envelope=json.loads(bytes.fromhex(response['python_hex']))
        if expected['domain']:require(value.get('domain') is True and isinstance(envelope.get('error'),dict),'a4_recovery_domain')
        else:
            report=value.get('report');require(report=={k:expected[k] for k in ('applied','manual_debt','has_more')}|dict(skipped=len(envelope['recovery']['skipped'])),'a4_recovery_report')
            require(envelope['recovery']['scope_id']==req['scope'],'a4_recovery_scope')
        return
    if expected.get('claim_boundaries') and (isinstance(req['lease_ms'],bool) or not 1<=req['lease_ms']<=300000):
        require(expected['claim_observation']['row']==['ready',1,1,None,None],'a4_claim_negative_changed_fixture')
    if expected.get('claim_boundaries') and isinstance(req['lease_ms'],bool):
        require(out.get('error',{}).get('reason')=='db_lease_integer','a4_claim_bool');return
    value=out.get('value',{});require(value.get('server_micros') is None,'a4_mutation_clock_projection')
    envelope=json.loads(bytes.fromhex(value['python_hex']))
    if req['op']=='claim':
        if expected.get('claim_boundaries') and not 1<=req['lease_ms']<=300000:require(envelope.get('error',{}).get('code')=='invalid_args','a4_claim_range')
        else:
            require('error' not in envelope and envelope.get('disposition')=='committed','a4_claim_success_required')
            require(isinstance(envelope.get('claim'),dict),'a4_claim_original_token');context['latest_token']=envelope['claim']
            if expected.get('claim_boundaries'):
                observed=expected['claim_observation'];claim=envelope['claim']
                require(envelope.get('effect_id')==req['effect'],'a4_claim_boundary_effect')
                require(claim==dict(attempt=2,fence=2,owner=observed['service_user']),'a4_claim_boundary_token')
                require(observed['row'][:4]==['claimed',claim['attempt'],claim['fence'],claim['owner']],'a4_claim_boundary_persisted_token')
                lease=datetime.fromisoformat(observed['row'][4]);begin=datetime.fromisoformat(observed['before']);end=datetime.fromisoformat(observed['after'])
                require(begin+timedelta(milliseconds=req['lease_ms'])<=lease<=end+timedelta(milliseconds=req['lease_ms']),'a4_claim_boundary_lease')
    else:
        if expected.get('stale'):require(envelope.get('error',{}).get('code')=='stale_claim','a4_stale_claim')
        else:require(envelope.get('disposition') in ('committed','replay') and envelope.get('effect_id')==req['effect'],'a4_original_token_settle')


def limit_type(value):
    return 'int8' if type(value) is int and not -(2**31)<=value<2**31 else 'int4'


def validate_limit_parse_rejection(call,row):
    """Only the original wide-limit function lookup failure may lack DETAIL.

    This is not a bind-error whitelist: both original and product SQLSTATE,
    exact typed signature and actual pre-execution PG log must agree.
    """
    proof=call['parse_rejection'];name=proof.get('reader')
    reader=name in READERS and 'limit' in READERS[name]
    recover=name=='command_recover'
    require((reader and call['op'] in ('read','service_reader') and call['sql']==READER_SQL[name]) or
        (recover and call['op']=='recover' and call['sql']==MUTATIONS[1]),'a4_sql_limit_parse_route')
    keys=READERS[name] if reader else ('scope','request_key','limit')
    value=proof.get('limit')
    require(type(value) is int and -(2**63)<=value<2**63 and limit_type(value)=='int8','a4_sql_limit_parse_width')
    types=['int8' if k=='limit' else 'timestamptz' if k=='after_created_at' else 'text' if k=='request_key' else 'uuid' for k in keys]
    require(proof.get('parameter_types')==types and call.get('parameter_types')==types,'a4_sql_limit_parse_types')
    require(proof.get('reference_expected')==dict(sqlstate='42883') and
        call.get('product_error')==dict(reason='db_postgres',sqlstate='42883'),'a4_sql_limit_parse_expected')
    require(call['bind_error'] is None and isinstance(call['parameters'],list) and
        len(call['parameters'])==len(keys) and call['parameters'][keys.index('limit')]==str(value),'a4_sql_limit_parse_values')
    signature=['bigint' if t=='int8' else 'timestamp with time zone' if t=='timestamptz' else t for t in types]
    require(row.get('parse_error')==dict(phase='function_lookup',function='v24.'+name,argument_types=signature) and
        not row['executed'] and row['parameters'] is None,'a4_sql_limit_parse_phase')


def call_projection(req,audit,expected):
    """Fixture-only typed casts normalize exactly as PG logs each bind.

    These casts never enter HostDb; the closed product SQL set is unchanged.
    Bind failures have no executed statement/DETAIL and are checked separately.
    """
    original=req;req=req.get('rpc',req);op=req.get('op')
    if original['action'] in ('raw','abort_startup','clock_math'):return None
    if original['action'] in ('clock','token_changed'):op='read';req=dict(reader='host_effect',args=dict(effect=original['effect']))
    if original['action']=='recovery_shape':op='recover';req=dict(scope=original['scope'],request_key=original['id'],limit=16)
    if original['action']=='fault' and original.get('fault')=='channel_closed':
        # The frozen driver injects this fault before first polling the RPC.
        # No BEGIN exists; optional still means a transaction with no query.
        require(original.get('id')=='A4-PROTOCOL-DRIVER_CHANNEL_CLOSED:0' and original.get('role')=='control' and
            req.get('action')=='rpc' and op=='read' and req.get('reader')=='host_effect' and
            type(req.get('args')) is dict and set(req['args'])=={'effect'} and type(req['args']['effect']) is str,
            'a4_sql_prebegin_channel_binding')
        return None
    if op=='claim' and type(req['lease_ms']) is not int:return None
    if op in ('read','service_reader'):
        reader=req['reader'];sql=READER_SQL[reader];values=[req['args'].get(k,64 if k=='limit' else None) for k in READERS[reader]]
        types=[limit_type(v) if k=='limit' else 'timestamptz' if k=='after_created_at' else 'text' if k=='request_key' else 'uuid' for k,v in zip(READERS[reader],values)]
    elif op in ('claim','settle'):
        sql=MUTATIONS[0]
        body=dict(v=1,**{'class':'claim' if op=='claim' else req['class']},claim=None if op=='claim' else req['token'],body=dict(lease_ms=req['lease_ms']) if op=='claim' else dict(kind=req['kind'],result=json.loads(bytes.fromhex(req['result_hex']))))
        values=[req['effect'],json.dumps(body)];types=['uuid','jsonb']
    elif op=='recover':sql=MUTATIONS[1];values=[req['scope'],req['request_key'],req.get('limit',16)];types=['uuid','text',limit_type(values[-1])]
    elif op=='numeric':
        pg=expected['pg'];return dict(id=original['id'],op=op,role='control',sql=NUMERIC_SQL,parameters=[bytes.fromhex(pg['text_hex']).decode()] if pg['status']=='accepted' else None,bind_error=pg.get('sqlstate'),optional=False)
    else:raise ContractError('a4_call_projection_op')
    bind_error=None;parameters=[]
    for value,ty in zip(values,types):
        try:parameters.append(audit.query({'uuid':'SELECT (%s)::uuid::text','text':'SELECT (%s)::text','int4':'SELECT (%s)::int4::text','int8':'SELECT (%s)::int8::text','timestamptz':'SELECT (%s)::timestamptz::text','jsonb':'SELECT (%s)::jsonb::text'}[ty],(value,))[0][0])
        except Exception as error:
            bind_error=getattr(error,'pgcode',None)
            if bind_error is None:raise
            parameters=None;break
    parse_rejection=None
    keys=READERS[reader] if op in ('read','service_reader') else ('scope','request_key','limit') if op=='recover' else ()
    if 'limit' in keys and 'int8' in types and expected==dict(sqlstate='42883') and bind_error is None:
        parse_rejection=dict(reader=reader if op in ('read','service_reader') else 'command_recover',
            limit=values[keys.index('limit')],parameter_types=types,reference_expected=deepcopy(expected))
    return dict(id=original['id'],op=op,role='service' if op in ('claim','settle','service_reader') else 'control',sql=sql,parameters=parameters,bind_error=bind_error,parameter_types=types,parse_rejection=parse_rejection,optional=original['action']=='fault')


def iter_numeric(path):
    """Streaming stdlib decoder: bounded single row; no large corpus copies."""
    decoder=json.JSONDecoder();prefix='';started=False;done=False
    with path.open('r',encoding='utf-8') as source:
        while True:
            chunk=source.read(1024*1024)
            if not chunk:break
            prefix+=chunk
            if not started:
                match=re.search(r'"cases"\s*:\s*\[',prefix)
                if not match:require(len(prefix)<2*1024*1024,'a4_numeric_array_header');continue
                prefix=prefix[match.end():];started=True
            while True:
                prefix=prefix.lstrip(' \t\r\n,')
                if prefix.startswith(']'):done=True;break
                try:row,end=decoder.raw_decode(prefix)
                except json.JSONDecodeError:break
                require(isinstance(row,dict),'a4_numeric_row');yield row;prefix=prefix[end:]
            if done:break
            require(len(prefix)<32*1024*1024,'a4_numeric_row_bound')
    require(started and done,'a4_numeric_truncated')


class Replay:
    def __init__(self,builder,fixture,store,document):
        self.builder,self.fixture,self.store,self.document=builder,fixture,store,document
        from v25.harness.m1_pgnum_gate import setup_installs
        _,self.install_rows=setup_installs(fixture)
        self.witness=A4Witness(fixture,store);self.context,self.admin,self.owner=seed_context(fixture,store,self.witness,self.install_rows)
        self.audit=AsyncAudit(fixture.db.admin_dsn,self.witness,deadline=self.witness.callback_limit)
        self.reference=AsyncAudit(fixture.db.role_dsn('admin'),self.witness,deadline=self.witness.callback_limit)
        self.service_reference=AsyncAudit(fixture.db.role_dsn('service'),self.witness,deadline=self.witness.callback_limit)
        self.current=None;self.expected=None;self.held=[];self.results=[];self.audit_rows=[];self.original_pairs=[]
        self.sent_ids=[];self.requests=self.generate();self.counter=0;self.numeric_seen=[];self.numeric_source_seeds=set();self.numeric_canary=None
        self.source_results=[];self.numeric_case_canary=None
    def callback_deadline(self,deadline):self.witness.callback_limit[0]=deadline
    def close(self):
        for conn in (self.admin,self.owner):conn.close()
        self.audit.close();self.reference.close();self.service_reference.close()
    def generate(self):
        for spec in self.document['cases']:
            if spec['id'].endswith('READER_NOT_CLAIMED'):
                from v24.s6.g5_support import seed_claim
                self.context['ready_effect']=seed_claim(self.owner,self.context['scope'],status='ready');self.owner.commit()
            executor=spec['executor']
            if executor in ('detector','permissions','pgnum_sources'):continue
            requests=spec['requests'];expect={}
            if executor=='rpc_fixture':requests,expect=rpc_requests(spec['variant'],self.fixture,self.context,self.admin,self.owner)
            for index,raw in enumerate(requests):
                req=resolve(raw,self.context);req['id']=spec['id']+':'+str(index)
                self.current_spec=spec;self.current_parent=spec['id'];self.current=req
                self.expected=reference_reader(self.service_reference if req.get('op')=='service_reader' else self.reference,req) if executor=='reader' else deepcopy(expect)
                if expect.get('claim_boundaries'):
                    before=self.reference.query('SELECT pg_catalog.clock_timestamp()')[0][0]
                    self.expected['claim_observation']=dict(before=before.isoformat(),service_user=self.witness.users['service'])
                if req.get('transmission_compare'):
                    from psycopg2.extras import Json
                    outcome=dict(v=1,**{'class':req['class']},claim=req['token'],body=dict(kind=req['kind'],result=json.loads(bytes.fromhex(req['result_hex']))))
                    self.reference.query('BEGIN')
                    try:
                        self.reference.query('SELECT v24.advance(%s,%s)',(req['effect'],Json(outcome)))
                    except Exception as error:
                        code=getattr(error,'pgcode',None);require(code is not None,'a4_transmission_reference_error')
                        self.expected=dict(sqlstate=code)
                    else:raise ContractError('a4_transmission_reference_not_rejected')
                    finally:self.reference.query('ROLLBACK')
                self.current_call=call_projection(req,self.reference,self.expected)
                self.held=[];yield req
        # Actual public installation chain is built using the frozen helper;
        # Rust MUST independently reread I and descriptor from its own readers.
        for i,row in enumerate(self.install_rows):
            with self.owner.cursor() as c:
                c.execute('SELECT scope_id::text FROM v24.runs WHERE run_id=%s',(row['run'],));scope=c.fetchone()[0]
            self.owner.rollback()
            for name,args in [('host_run_pins',dict(run=row['run'])),('host_scope_installs',dict(scope=scope))]:
                req=dict(action='rpc',op='read',reader=name,args=args,id='A4-INSTALL:'+str(i)+':'+name)
                self.current_spec=dict(executor='install',reader=name,install_index=i);self.current_parent='install';self.current=req
                self.expected=reference_reader(self.reference,req);self.current_call=call_projection(req,self.reference,self.expected);self.held=[];yield req
        path=ROOT/PGNUM['path'];require(file_identity(path)==dict(size=PGNUM['size'],sha256=PGNUM['sha256']),'a4_numeric_corpus_identity')
        for case in iter_numeric(path):
            require(case['id'] not in self.numeric_seen,'a4_numeric_duplicate');self.numeric_seen.append(case['id']);self.numeric_source_seeds.add(case['source'].get('seed'))
            req=dict(action='rpc',op='numeric',source_hex=case['source']['hex'],id='A4-PGNUM:'+case['id'])
            self.current_spec=dict(executor='numeric');self.current_parent=case['id'];self.current=req;self.expected=case;self.current_call=call_projection(req,self.reference,case);self.held=[];yield req
        require(len(self.numeric_seen)==24672 and {0,1,25}<=self.numeric_source_seeds,'a4_numeric_full_case_set')
        require(file_identity(path)==dict(size=PGNUM['size'],sha256=PGNUM['sha256']),'a4_numeric_corpus_drift')
        require(self.numeric_canary is not None,'a4_numeric_no_actual_canary')
        # Corrupt actual captured bytes; never manufacture a Raw from Value.
        actual=bytes.fromhex(self.numeric_canary['wrapped_wire_hex'])
        mutations=[('SOURCE_MISSING',b''),('WRONG_VERSION',b'\x02'+actual[1:]),('TRUNCATED_JSONB',actual[:-1])]
        for name,wire in mutations:
            req=dict(action='raw',wire_hex=wire.hex(),id='A4-RAW:'+name)
            self.current_spec=dict(executor='raw');self.current_parent=name;self.current=req;self.current_call=None;self.held=[];yield req
    def next_request(self):
        try:
            req=next(self.requests);self.sent_ids.append(req['id']);return req
        except StopIteration:return None
    def record_audit(self,event,traces):
        rows=self.audit.activity([t['pid'] for t in traces]);audit_idle(rows,traces)
        self.audit_rows.append(dict(id=event['id'],event=event['event'],traces=traces,rows=rows))
    def event(self,event):
        name=event.get('event');id_=event.get('id');output=event.get('output')
        require(isinstance(id_,str) and isinstance(output,dict),'a4_event_shape')
        if name=='ready':
            require(id_=='bootstrap' and output==dict(protocol='a4-duplex-v1'),'a4_bootstrap_event')
            return canonical(dict(ack=id_,request=self.next_request()))+b'\n'
        if name=='opened':
            require(id_==self.current['id'],'a4_event_id');traces=output['idle'];self.record_audit(event,traces)
            pids=output['pids'];require(pids==[t['pid'] for t in traces],'a4_original_pid_binding')
            require([t['user'] for t in traces]==list(self.witness.users.values()),'a4_original_login_binding')
            self.witness.pairs.append(pids);self.original_pairs.append(pids)
        elif name=='io-boundary':
            require(id_==self.current['id'] and self.current['action']=='clock','a4_io_boundary_binding')
            require(output['kind'] in ('journal','spawn') and output['pids']==self.original_pairs[-1],'a4_io_boundary_identity')
            if self.current.get('boundary_nonidle'):
                rows=self.audit.activity(output['pids'])
                try:audit_idle(rows,output['idle'])
                except DriverFailure as failure:require(str(failure)=='a4_audit_not_idle','a4_boundary_rejection_reason')
                else:raise ContractError('a4_boundary_false_idle_accepted')
                self.audit_rows.append(dict(id=id_,event='io-boundary-rejected',rows=rows,traces=output['idle'],reason='a4_audit_not_idle',ack='rejected',fake_io=0))
                return canonical(dict(ack=id_,rejected=True))+b'\n'
            self.record_audit(event,output['idle'])
        elif name=='fault-held':
            require(id_==self.current['id'] and not self.held,'a4_fault_event_binding');self.held.append(event)
            rows=self.audit.activity(self.original_pairs[-1])
            role=self.current.get('role','control');fault=self.current.get('fault','postconsume_checkpoint')
            # Preserve this callback's actual observation before semantic rejection.
            # Only pg_stat_activity metadata is eligible, never arbitrary row fields.
            observed=[{k:r[k] for k in ('pid','usename','state','xact_start') if k in r} if isinstance(r,dict)
                else dict(invalid_row_type=type(r).__name__) for r in rows]
            self.store.write('fault-held-observations/'+sha256(id_.encode('utf-8'))+'.json',
                dict(id=id_,fault=fault,role=role,stage=output.get('stage'),pending=output.get('pending'),rows=observed))
            require(len(rows)==2,'a4_fault_audit_pid')
            if fault in ('bad_z_status','bad_z_length'):
                require(output.get('stage')=='commit' and output.get('pending') is True,'a4_fault_commit_hold')
                pair=self.original_pairs[-1]
                require(role in ('control','service') and len(pair)==2 and all(type(p) is int for p in pair) and len(set(pair))==2,'a4_fault_role_binding')
                require(all(isinstance(r,dict) and all(k in r for k in ('pid','usename','state','xact_start')) and type(r['pid']) is int for r in rows)
                    and sorted(r['pid'] for r in rows)==sorted(pair),'a4_fault_audit_pid')
                require(all(next(r for r in rows if r['pid']==p)['usename']==self.witness.users[login]
                    for p,login in zip(pair,('control','service'))),'a4_fault_role_binding')
            pid=self.original_pairs[-1][int(role=='service')];side=next(r for r in rows if r['pid']==pid)
            require(side['state']=='idle' if fault in ('held_commit','held_rollback','lost_commit','rollback_failure','cancel_commit','cancel_rollback','notice','delivered_completion','postconsume_checkpoint','bad_z_status','bad_z_length') else side['state'] in ('idle in transaction','idle in transaction (aborted)'), 'a4_fault_audit_state')
            if fault in ('bad_z_status','bad_z_length'):require(side['xact_start'] is None,'a4_fault_idle_transaction')
            self.audit_rows.append(dict(id=id_,event=name,rows=rows,local=output))
        elif name=='startup-result':
            require(self.current['action']=='abort_startup' and id_==self.current['id'],'a4_startup_binding')
            require(type(output.get('pid')) is int and output['pid']>0,'a4_startup_pid')
            require(output==dict(polls=0,terminal='Dropped',pid=output['pid'],fake_io=0),'a4_abort_before_poll')
            self.witness.startup_pids.append(output['pid'])
            deadline=time.monotonic()+2
            while self.audit.activity([output['pid']]):
                require(time.monotonic()<deadline,'a4_startup_close_audit');time.sleep(.01)
            self.results.append(dict(id=id_,parent=self.current_parent,output=output));self.counter+=1
            return canonical(dict(ack=id_,request=self.next_request()))+b'\n'
        elif name=='result':
            require(id_==self.current['id'],'a4_result_binding');req=self.current;spec=self.current_spec;out=output['output']
            if isinstance(output['idle'],list):self.record_audit(event,output['idle'])
            else:
                require(req['action'] in ('fault','recovery_shape') or req.get('boundary_nonidle'),'a4_unexpected_poison')
                self.witness.poisoned_pids.update(output['pids'])
                self.audit_rows.append(dict(id=id_,event='poison-result',rows=self.audit.activity(output['pids']),local=output['idle'],qualification=False))
            if self.current_call is not None:
                call=dict(self.current_call,pid=output['pids'][int(self.current_call['role']=='service')])
                if call.get('parse_rejection') is not None:
                    error=out.get('error',{});call['product_error']={k:error.get(k) for k in ('reason','sqlstate')}
                self.witness.calls.append(call)
                if req.get('boundary_nonidle'):
                    self.witness.calls.append(dict(call,id=id_+'-boundary-begin',optional=True))
            if req['action']=='token_changed':
                require(self.current_call is not None and self.current_call['sql']==READER_SQL['host_effect'] and not self.current_call['optional'],'a4_changed_token_reader_witness')
            if req.get('op')=='settle' and self.expected.get('stale'):
                require(self.current_call is not None and self.current_call['sql']==MUTATIONS[0],'a4_stale_settle_rpc')
                require(isinstance(output['idle'],list) and not output['idle'][1]['rollback'],'a4_stale_settle_commit')
            if spec['executor'] in ('reader','install'):
                compare_reader(self.expected,out)
                if spec['executor']=='reader' and self.current_parent.endswith(('-DEFAULTS','-CONTROL_ROUTE')):
                    envelope=json.loads(bytes.fromhex(out['value']['python_hex']))
                    require('error' not in envelope,'a4_reader_positive_domain_error')
                    field='effect' if req['reader']=='host_effect' else 'request' if req['reader']=='host_request' else 'items'
                    require(bool(envelope.get(field)),'a4_reader_positive_empty')
            elif spec['executor']=='numeric':
                compare_numeric(self.expected,out)
                if self.expected['pg']['status']=='accepted' and self.numeric_canary is None:
                    self.numeric_canary=out['value'];self.numeric_case_canary=deepcopy(self.expected)
            elif spec['executor']=='clock_math':compare_math(req,out)
            elif spec['executor']=='clock':
                if req.get('boundary_nonidle'):
                    require(out.get('boundary_rejected') is True and out.get('fake_io')==0 and out.get('cleanup_error') is None and out['restored_driver'][1]==73,'a4_boundary_negative_zero_io')
                    require(any(r['id']==id_ and r['event']=='io-boundary-rejected' for r in self.audit_rows),'a4_boundary_negative_missing_audit')
                    require(all(r['state']=='idle' and r['xact_start'] is None for r in self.audit_rows[-1]['rows']),'a4_boundary_result_restored')
                elif self.current_parent.endswith('READER_NOT_CLAIMED'):require(out.get('reason')=='StaleReader' and out.get('fake_io')==0,'a4_clock_unclaimed')
                else:
                    before,after,elapsed=[int(out[k]) for k in ('before_us','after_us','elapsed_us')]
                    require(0<=after<=before and before-after>=elapsed,'a4_clock_wait_cost')
                    require(int(out['full_rpc_us'])>=max(req.get('commit_delay_ms',0),req.get('checkpoint_delay_ms',0))*1000,'a4_clock_commit_cost')
                    if req.get('checkpoint_delay_ms'):
                        require(len(self.held)==1 and self.held[0]['output'].get('barrier')=='checkpoint' and self.held[0]['output']['driver'][1]==73,'a4_clock_checkpoint_barrier')
                    boundaries=[r for r in self.audit_rows if r['id']==id_ and r['event']=='io-boundary']
                    require(len(boundaries)==(2 if 'journal_path' in req else 1),'a4_clock_io_boundary_count')
                    require(out['fake_spawn']==int(out['guards'][3]),'a4_clock_final_spawn_guard')
                    if 'journal_path' in req:require(out['journal_fsync'] is True and Path(req['journal_path']).stat().st_size>0,'a4_clock_journal_cost')
            elif spec['executor']=='rpc_fixture':
                if req['action']=='recovery_shape':
                    require(isinstance(output['idle'],dict) and output['idle'].get('reason')=='db_poisoned','a4_recovery_malformed_admission')
                    require(out.get('fake_io')==0 and output.get('close_after') is True,'a4_recovery_malformed_external_io')
                if self.expected.get('claim_boundaries'):
                    with self.owner.cursor() as cursor:
                        cursor.execute('SELECT status,attempt_no,fence,claim_owner,lease_until,pg_catalog.clock_timestamp() FROM v24.effects WHERE effect_id=%s',(req['effect'],));row=cursor.fetchone()
                    self.owner.rollback()
                    observation=self.expected['claim_observation']
                    observation.update(row=[*row[:4],row[4].isoformat() if row[4] is not None else None],after=row[5].isoformat())
                    self.store.write('claim-boundaries/'+str(req['lease_ms'])+'.json',dict(id=id_,request=req,observation=observation,response=out))
                assert_rpc(self.expected,req,out,self.context)
            elif spec['executor']=='raw':require(out.get('error',{}).get('reason')=='db_jsonb_wire','a4_raw_negative')
            if req['action']=='fault':compare_fault(req,out,self.held)
            if spec['executor']=='transaction' and req['action']=='rpc':
                require(isinstance(output['idle'],list),'a4_transaction_idle')
                if spec['variant']=='SQL_ERROR_ROLLBACK_IDLE':require(out.get('error',{}).get('sqlstate')=='22P02','a4_transaction_sqlstate')
                if spec['variant']=='DOMAIN_ERROR_COMMIT':require(isinstance(json.loads(bytes.fromhex(out['value']['python_hex'])).get('error'),dict),'a4_domain_commit')
            if spec['executor']=='install':self.source_results.append(dict(reader=spec['reader'],index=spec['install_index'],output=out['value']))
            self.results.append(dict(id=id_,parent=self.current_parent,request=req,output=out));self.counter+=1
            return canonical(dict(ack=id_,request=self.next_request()))+b'\n'
        elif name=='closed':
            deadline=time.monotonic()+2
            while self.audit.activity(output['pids']):
                require(time.monotonic()<deadline,'a4_product_close_audit');time.sleep(.01)
        elif name=='complete':
            require(output==dict(cases=self.counter,remaining_product_connections=0),'a4_driver_case_count')
            exact_case_set(replay_rows:=self.results,self.sent_ids)
            require([r['id'] for r in replay_rows]==self.sent_ids,'a4_driver_case_order')
            return None
        else:raise ContractError('a4_event_unknown')
        return canonical(dict(ack=id_))+b'\n'


def fixture_runtime_ownership(fixture):
    """Describe only this instance's newly allocated, private temporary root.

    This does not start a server or authorize cleanup. The launcher publishes
    the record before Popen; the failure receipt can describe an earlier
    failure that never reached Popen, without claiming a helper was launched.
    """
    directory=fixture.directory
    require(directory is not None,'a4_runtime_not_allocated')
    trusted=Path(tempfile.gettempdir()).resolve(strict=True)
    require(directory.is_absolute() and directory.parent==trusted and
        directory.name.startswith('v25-m0-pg-') and directory.resolve(strict=True)==directory,
        'a4_runtime_untrusted_path')
    info=directory.lstat()
    require(stat.S_ISDIR(info.st_mode) and stat.S_IMODE(info.st_mode)==0o700 and info.st_uid==os.getuid(),
        'a4_runtime_not_private')
    require(info.st_ctime_ns>=fixture.started_wall_ns,'a4_runtime_historical_directory')
    return dict(format='v25-a4-owned-runtime-v1',runtime_directory=str(directory),trusted_temp_root=str(trusted),
        instance_id=fixture.instance_id,instance_started_wall_ns=fixture.started_wall_ns,
        recorded_wall_ns=time.time_ns(),owner_pid=os.getpid(),owner_parent_pid=os.getppid(),
        owner_pgid=os.getpgrp(),owner_thread=fixture.owner,device=info.st_dev,inode=info.st_ino,
        uid=info.st_uid,mode=0o700,directory_created_ctime_ns=info.st_ctime_ns)


def owned_runtime_path(record,*,outer_pid,not_before_ns,historical_paths):
    """Validate a launch record for read-only outer allocation accounting.

    The outer owner supplies its PID, start time and pre-existing paths. Never
    follow a link, accept a historical directory or use this as delete authority.
    """
    require(record.get('format')=='v25-a4-owned-runtime-v1','a4_runtime_record_format')
    require(type(record.get('owner_pid')) is int and record['owner_pid']>0 and
        record.get('owner_parent_pid')==outer_pid and record.get('owner_pgid')==record['owner_pid'],
        'a4_runtime_owner_identity')
    require(type(record.get('instance_started_wall_ns')) is int and
        record['instance_started_wall_ns']>=not_before_ns and
        type(record.get('recorded_wall_ns')) is int and
        record['recorded_wall_ns']>=record['instance_started_wall_ns'], 'a4_runtime_start_identity')
    require(isinstance(record.get('instance_id'),str) and
        re.fullmatch('[0-9a-f]{32}',record['instance_id']) is not None,'a4_runtime_instance_identity')
    trusted=Path(tempfile.gettempdir()).resolve(strict=True)
    require(record.get('trusted_temp_root')==str(trusted),'a4_runtime_untrusted_temp_root')
    value=record.get('runtime_directory')
    require(isinstance(value,str),'a4_runtime_untrusted_path')
    directory=Path(value)
    require(directory.is_absolute() and directory.parent==trusted and directory.name.startswith('v25-m0-pg-') and
        directory.as_posix()==value and '..' not in directory.parts,'a4_runtime_untrusted_path')
    require(value not in historical_paths,'a4_runtime_historical_directory')
    try:
        info=directory.lstat()
    except FileNotFoundError:
        raise ContractError('a4_runtime_directory_missing') from None
    require(stat.S_ISDIR(info.st_mode) and not directory.is_symlink() and
        stat.S_IMODE(info.st_mode)==0o700 and info.st_uid==os.getuid() and
        record.get('mode')==0o700 and record.get('uid')==info.st_uid,'a4_runtime_not_private')
    require(directory.resolve(strict=True)==directory,'a4_runtime_untrusted_path')
    require(record.get('device')==info.st_dev and record.get('inode')==info.st_ino,
        'a4_runtime_inode_identity')
    require(type(record.get('directory_created_ctime_ns')) is int and
        record['directory_created_ctime_ns']>=record['instance_started_wall_ns'],
        'a4_runtime_historical_directory')
    return directory


def fixture_failure_receipt(fixture):
    """Report actual retained bytes; cleanup_failed alone proves no retention."""
    result=dict(runtime_directory=str(fixture.directory) if fixture.directory is not None else None,
        state=fixture.state,cleanup_failed=bool(fixture.cleanup_failed),exists=False,
        private_directory=False,retained=False,ownership=None)
    if fixture.directory is None:return result
    try:
        info=fixture.directory.lstat()
    except FileNotFoundError:return result
    except OSError as error:
        result['inspection_error']=type(error).__name__
        return result
    result.update(exists=True,mode=stat.S_IMODE(info.st_mode),uid=info.st_uid,
        private_directory=stat.S_ISDIR(info.st_mode) and stat.S_IMODE(info.st_mode)==0o700 and info.st_uid==os.getuid())
    if result['private_directory']:
        try:result['ownership']=fixture_runtime_ownership(fixture)
        except (ContractError,OSError) as error:result['inspection_error']=type(error).__name__
    result['retained']=bool(result['private_directory'] and result['ownership'] is not None)
    return result


class RetainedFixture(PrivateFixture):
    """A4 retention only; inherited M0 fixture semantics are unchanged."""
    def __init__(self,*,store,policy):
        super().__init__()
        self.store,self.policy=store,policy
        self.instance_id=uuid4().hex
        self.started_wall_ns=time.time_ns()

    def _remove_runtime(self):
        # PrivateFixture.__enter__ reaches here before run_pg's except block.
        if self.state=='FAILED':self.cleanup_failed=True
        result=super()._remove_runtime()
        if not self.store.poisoned:
            actual=fixture_failure_receipt(self)
            normal=self.state=='CLOSED' and not self.cleanup_failed and not actual['exists']
            self.store.write('pg-fixture-terminal.json',dict(format='v25-a4-fixture-terminal-v1',
                instance_id=self.instance_id,owner_pid=os.getpid(),owner_parent_pid=os.getppid(),
                owner_pgid=os.getpgrp(),instance_started_wall_ns=self.started_wall_ns,
                disposition='NORMAL_DISPOSABLE_REMOVED' if normal else
                    'FAILED_RUNTIME_RETAINED' if actual['retained'] else 'FAILED_RUNTIME_NOT_RETAINED',
                actual=actual))
        return result

    def __enter__(self):
        import subprocess
        from unittest.mock import patch
        from v25.harness.m1_reference_capabilities import _caller
        profile,images,sources=self.policy
        original=subprocess.Popen
        def launch(argv,*args,**kwargs):
            require(argv==['uv','run','python','v24/s1/setup_db.py','--server-helper'] and _caller('v24/s1/setup_db.py','_server_and_base_dsn'),'a4_fixture_unapproved_process')
            self.store.write('pg-runtime-ownership.json',fixture_runtime_ownership(self))
            wrapped=['/usr/bin/sandbox-exec','-p',profile,shutil.which('uv'),*argv[1:]]
            self.store.write('pg-fixture-launch.json',dict(argv=wrapped,profile_sha256=sha256(profile.encode()),images=images,sources=sources))
            return original(wrapped,*args,**kwargs)
        with patch.object(subprocess,'Popen',launch):return super().__enter__()

    def __exit__(self,kind,value,trace):
        if kind is not None:self.cleanup_failed=True
        return super().__exit__(kind,value,trace)


def run_pg(builder,store,document,*,pg_owner):
    require(pg_owner=='A4_COORDINATOR_SOLE_PG_OWNER','a4_pg_owner_required')
    from v25.harness.m1_reference_os import fixture_policy
    fixture_profile,fixture_images,fixture_sources=fixture_policy()
    fixture_before=dict(profile=fixture_profile,images=fixture_images,sources=fixture_sources)
    store.write('pg-tools-before.json',fixture_before)
    builder.disk_check('before-a4-fixture-start',minimum=2*1024**3)
    fixture=RetainedFixture(store=store,policy=(fixture_profile,fixture_images,fixture_sources));replay=None
    try:
        with fixture:
            require(fixture.server_version_num==180004,'a4_requires_pg180004')
            builder.disk_check('before-a4-pg',minimum=2*1024**3)
            replay=Replay(builder,fixture,store,document)
            from psycopg2.extensions import parse_dsn
            control=fixture.db.role_dsn('admin');service=fixture.db.role_dsn('service');socket=parse_dsn(control)['host']
            bootstrap=canonical(dict(version=1,control_dsn=control,service_dsn=service,socket_dir=socket))+b'\n'
            evidence=store.path/'pg-driver';evidence.mkdir(mode=0o700)
            env=builder.command_environment('checks-target')
            from v25.harness.network_guard import guarded_command
            socket_path=Path(socket)/('.s.PGSQL.'+parse_dsn(control).get('port','5432'))
            guarded=guarded_command([builder.a4_driver['path'],'--exact','replay','--nocapture','--quiet'],env,[socket_path])
            from v25.harness.m1_reference_os import restrict_exec
            driver_policy,driver_images=restrict_exec(guarded.argv[2]+'\n(deny process-fork)',[builder.a4_driver['path']])
            argv=list(guarded.argv);argv[2]=driver_policy;env=guarded.environment
            store.write('pg-driver-policy.json',dict(argv=argv,profile_sha256=sha256(driver_policy.encode()),images=driver_images))
            builder.assert_stable();before=builder.source_identity()
            runner=DuplexDriver(argv,cwd=store.path,env=env,evidence=evidence,protocol_prefix=b'A4:',libtest=True,
                limits=Limits(total_seconds=3600,frame_seconds=15,cleanup_seconds=3,stdout_bytes=512*1024*1024),
                store=store,sentinels=(control.encode(),service.encode()),callback_deadline=replay.callback_deadline)
            try:command=runner.run(bootstrap,replay.event)
            except BaseException:
                fixture.cleanup_failed=True
                raise
            require(command['groupgone'] and command['returncode']==0,'a4_pg_owned_command')
            record=replay.witness.finish()
            builder.assert_stable();require(before==builder.source_identity(),'a4_pg_source_drift')
            profile_after,images_after,sources_after=fixture_policy()
            fixture_after=dict(profile=profile_after,images=images_after,sources=sources_after)
            store.write('pg-tools-after.json',fixture_after)
            require(fixture_before==fixture_after,'a4_pg_tool_drift')
            store.write('a4-audits.json',replay.audit_rows)
            store.write('a4-responses.json',replay.results)
            store.write('a4-install-source-inputs-before-validation.json',dict(install_rows=replay.install_rows,source_results=replay.source_results))
            sources=check_install_sources(replay.install_rows,replay.source_results)
            permissions=permission_controls(fixture,replay.witness)
            result=dict(status='PASS_A4_PG_DRIVER',cases=replay.counter,numeric_cases=len(replay.numeric_seen),
                numeric_ids_sha256=sha256(canonical(replay.numeric_seen)),source_checks=sources,permissions=permissions,
                sql_record_sha256=sha256(canonical(record)),command=command,server_version_num=fixture.server_version_num,
                approval_qualification='B3_NOT_RUN_NO_P_TO_A',a4_acceptance=False,m1_complete=False)
            store.write('a4-pg-result.json',result)
            from v25.harness.m1_a4_contracts import detector_controls
            detector_result=detector_controls(builder,store,document,replay,record)
            receipts=responsibility_receipts(document,replay,record,permissions,detector_result)
            store.write('a4-responsibility-receipts.json',receipts)
            replay.close()
            return result,replay.results,record,detector_result
    except BaseException:
        # Preserve failed PG data/log as well as all private runner artifacts.
        fixture.cleanup_failed=True
        if not store.poisoned:store.write('pg-failure-retained.json',fixture_failure_receipt(fixture))
        if replay is not None:
            try:replay.close()
            except Exception:pass
        raise


def install_source_shape(rows,results):
    """Bind the complete frozen install inputs and ordered reader observations."""
    from v25.harness.m1_pgnum_gate import FIELDS,TOKENS
    tokens=('1','1.0','-0.0','1e-5','1e16','1.25','1.2300','0.123456789012345678901234567890')
    require(type(TOKENS) is tuple and TOKENS==tokens and type(rows) is list and type(results) is list,'a4_install_source_shape')
    require(len(rows)==8 and len(results)==16,'a4_install_source_count')
    for index,row in enumerate(rows):
        require(type(row) is dict and set(row)=={'token','run','manifest_hex','I','P_hex','D_pin'},'a4_install_source_row_shape')
        require(type(row['token']) is str and row['token']==tokens[index] and
            all(type(row[k]) is str and row[k] for k in ('run','manifest_hex','P_hex','D_pin')),'a4_install_source_row_binding')
        require(type(row['I']) is dict and set(row['I'])==set(FIELDS) and
            all(type(row['I'][k]) is str and row['I'][k] for k in FIELDS),'a4_install_source_i_shape')
    pairs=[]
    for result in results:
        require(type(result) is dict and set(result)=={'index','reader','output'} and
            type(result['index']) is int and type(result['reader']) is str and
            type(result['output']) is dict and
            all(type(result['output'].get(k)) is str for k in ('python_hex','wire_hex')),'a4_install_source_result_shape')
        pairs.append((result['index'],result['reader']))
    require(pairs==[(index,reader) for index in range(8) for reader in ('host_run_pins','host_scope_installs')],'a4_install_source_pairs')


def check_install_sources(rows,results):
    from v25.harness.m1_pgnum_gate import FIELDS
    install_source_shape(rows,results);checked=[]
    for index,row in enumerate(rows):
        actual={r['reader']:r['output'] for r in results if r['index']==index}
        pins=json.loads(bytes.fromhex(actual['host_run_pins']['python_hex']))['items']
        pin=next(p for p in pins if p['descriptor_digest']==row['D_pin'])
        installs=json.loads(bytes.fromhex(actual['host_scope_installs']['python_hex']))['items']
        install=next(i for i in installs if all(i.get(k)==row['I'][k] for k in FIELDS))
        require({k:install[k] for k in FIELDS}==row['I'],'a4_install_i_fields')
        # Descriptor lexical bytes are independently found in actual raw JSONB;
        # Python descriptor reserialization is never used as their source.
        from v25.harness.m1_pgnum_reference import descriptor_span
        wire=bytes.fromhex(actual['host_run_pins']['wire_hex']);span=descriptor_span(wire)
        descriptor=wire[span[0]:span[1]]
        require(descriptor.hex()==row['P_hex'],'a4_install_descriptor_text')
        require(sha256(descriptor)==pin['descriptor_digest'],'a4_install_descriptor_digest')
        checked.append(dict(index=index,I=row['I'],D=pin['descriptor_digest'],P_sha256=sha256(descriptor),N_span=[span[0]-1,span[1]-1],absolute_span=list(span),A='NOT_GRANTED_B3_REQUIRED'))
    return checked


def permission_controls(fixture,witness):
    import psycopg2
    outcomes=[]
    for role,sql in [('admin','SELECT * FROM v24.effects'),('service',"SELECT v24.scope_control('create_root',NULL,'{}'::jsonb,NULL,'a4-denied')")]:
        with closing(psycopg2.connect(fixture.db.role_dsn(role))) as conn:
            witness.register_observer(conn)
            try:
                with conn.cursor() as c:c.execute(sql);rows=c.fetchall()
            except psycopg2.Error as error:
                require(error.pgcode=='42501','a4_permission_sqlstate');outcomes.append(dict(role=role,sqlstate=error.pgcode))
            else:
                require(role=='service' and rows[0][0].get('error',{}).get('code')=='unauthorized','a4_permission_negative')
                outcomes.append(dict(role=role,domain='unauthorized'))
            finally:conn.rollback()
    return outcomes


def run_regressions(builder,store):
    from v25.harness.m1_a2_contracts import prepare as prepare_a2,compare as compare_a2
    from v25.harness.m1_a3_contracts import prepare,compare
    from v25.tests.test_m1_a3_journal import verify_a2_inputs,comparator_controls,python_holder_pair,A2_RESPONSE
    from v25.harness.m1_a3_review_controls import regeneration_controls,response_drift_controls,lock_pairs,host_required_mutation
    a2,request2=prepare_a2(store);verify_a2_inputs(a2,request2,store)
    document,requests,request3=prepare(store)
    response2=store.path/'responses.jsonl';response3=store.path/'journal-responses.jsonl'
    builder.request_identity=builder.bind_input(request2);builder.bind_input(request3)
    builder.replay_files=(request2,response2);builder.a3_files=(request3,response3)
    try:
        builder.command('a2-full-224813',[builder.driver['path'],'--exact','replay','--nocapture'])
        builder.command('a3-full-762',[builder.journal_driver['path'],'--exact','replay','--nocapture'])
    finally:builder.replay_files=None;builder.a3_files=None
    builder.bind_input(response2);builder.bind_input(response3)
    mismatch2=compare_a2(a2,response2);mismatch3=compare(document,requests,response3)
    store.write('a2-mismatches.json',mismatch2);store.write('a3-mismatches.json',mismatch3)
    require(not mismatch2 and not mismatch3,'a4_prior_regression_mismatch')
    require(tuple(file_identity(response2).values())==A2_RESPONSE,'a4_a2_response_identity')
    require(len(document['required_ids'])==762,'a4_a3_case_count')
    comparator_controls(document,requests,response3,store);python_holder_pair(builder)
    regeneration_controls(builder);response_drift_controls(builder,[response2,response3]);lock_pairs(builder);host_required_mutation(builder,document)
    store.write('prior-regressions.json',dict(status='PASS',a2_cases=224813,a3_cases=762,locks=3,applicable_review_controls=True,seeds=[0,1,25]))
    return dict(a2=224813,a3=762,locks=3)


def responsibility_receipts(document,replay,sql,permissions,detectors):
    """Bind each of 229 proposals to actual requests or checked whole-run proof.

    A responsibility may cover several concrete requests. No N/A/count-only
    case, reference substitution or invented approval qualification is allowed.
    """
    receipts=[];by_parent={}
    for row in replay.results:by_parent.setdefault(row['parent'],[]).append(row['id'])
    detector_ids={r['id'] for r in detectors}
    for spec in document['cases']:
        executor=spec['executor'];name=spec['id'];evidence={}
        if executor=='detector':
            require(name in detector_ids,'a4_responsibility_detector');evidence=dict(file='a4-detectors/result.json',case=name)
        elif executor=='permissions':
            require(len(permissions)==2,'a4_responsibility_permission');evidence=dict(file='a4-pg-result.json',domain='fixture_permission_negative',cases=permissions)
        elif executor=='pgnum_sources':
            variant=spec['variant'];require(len(replay.numeric_seen)==24672,'a4_responsibility_numeric')
            install_source_shape(replay.install_rows,replay.source_results)
            if variant in ('SOURCE_MISSING','WRONG_VERSION','TRUNCATED_JSONB'):
                require(any(r['id']=='A4-RAW:'+variant for r in replay.results),'a4_responsibility_raw_negative')
            if variant=='FAKE_RAW_FROM_VALUE':
                case=replay.numeric_case_canary;changed=dict(value=deepcopy(replay.numeric_canary));changed['value']['wrapped_wire_hex']='017b7d'
                try:compare_numeric(case,changed)
                except ContractError as error:require(str(error)=='a4_numeric_wrapped_wire_hex','a4_source_seam_reason')
                else:raise ContractError('a4_source_seam_accepted')
            if variant=='READER_APPROVAL_INDEPENDENT_A_NO_P_TO_A':require(all(r['A']=='NOT_GRANTED_B3_REQUIRED' for r in check_install_sources(replay.install_rows,replay.source_results)),'a4_source_approval_grant')
            evidence=dict(file='a4-pg-result.json',numeric_ids_sha256=sha256(canonical(replay.numeric_seen)),source_domain='actual public install/readers I and independent descriptor::text; scalar fixed oracle separate',approval='NOT_GRANTED_B3_REQUIRED')
        else:
            require(bool(by_parent.get(name)),'a4_responsibility_missing:'+name)
            evidence=dict(file='a4-responses.json',request_ids=by_parent[name])
            if executor=='sql_witness':require(validate_sql_record(sql),'a4_responsibility_sql');evidence['sql']='a4-sql-witness.json'
        receipts.append(dict(id=name,executor=executor,checks=spec['checks'],evidence=evidence,status='PASS_EXECUTED'))
    exact_case_set(receipts,document['required_ids']);return receipts
