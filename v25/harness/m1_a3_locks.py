"""Real Rust/Python lock pair under ONE inherited OS guard, bounded ownership."""
import argparse
import fcntl
import json
from pathlib import Path
import socket
import sys
import threading
import time
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from v24.host.journal import HostJournal, JournalLocked
from v25.harness.common import EvidenceStore, private_file_excl, sha256, clean_env, ContractError
from v25.harness.m1_a1_identity import require
from v25.harness.m1_a1_process import owned_command


def validate_observation(observed):
    require(len(observed)==1 and observed[0]['error']=='JournalLocked','a3_holder_observation')
    require(observed[0]['bytes_unchanged'] is True,'a3_holder_bytes_changed')


def execute(args,store):
    path=store.path/'journal.jsonl';ready=store.path/'ready';release=store.path/'release'
    outer=json.loads(args.inherited_guard_intent.read_bytes());policy='(version 1)\n(allow default)\n(deny network*)'
    require(outer['profile_sha256']==sha256(policy.encode()) and outer['guarded_argv'][1:3]==['-p',policy] and outer['guarded_argv'][3:]==outer['argv'],'a3_inherited_guard_profile')
    require(outer['argv'][0]==sys.executable and outer['argv'][2:]==sys.argv,'a3_inherited_guard_command')
    # Direct canary in this helper proves the inherited OS restriction; no
    # second sandbox initialization surrounds the Rust child.
    with socket.socket() as client:
        client.settimeout(2)
        try: client.connect(('127.0.0.1',9))
        except PermissionError: denied=True
        except OSError: denied=False
        else: denied=False
    require(denied,'a3_inherited_guard_not_enforced')
    binary=dict(path=str(args.driver),size=args.driver.stat().st_size,sha256=sha256(args.driver.read_bytes()))
    environment=clean_env({});environment['PATH']='/usr/bin:/bin:/usr/sbin:/sbin';environment.update(V25_A3_LOCK_PATH=str(path),V25_A3_READY=str(ready),V25_A3_RELEASE=str(release))
    argv=[str(args.driver),'--exact','lock_holder','--nocapture'];observed=[];errors=[]
    def contender():
        try:
            deadline=time.monotonic()+10
            while not ready.exists():
                require(time.monotonic()<deadline,'a3_holder_ready_timeout');time.sleep(0.01)
            before=path.read_bytes()
            if args.gate_tamper in ('digest','whitespace'):
                changed=before.replace(b'0'*64,b'1'*64) if args.gate_tamper=='digest' else b' '+before
                require(changed!=before,'a3_tamper_not_applied')
                # Deliberately adversarial gate mutation while Rust owns flock.
                path.write_bytes(changed)
            try: journal=HostJournal.open(path)
            except JournalLocked: observed.append(dict(id='LOCK:rust-holder-python-contender',error='JournalLocked',bytes_unchanged=path.read_bytes()==before and args.gate_tamper!='false'))
            else: journal.close();raise ContractError('a3_python_bypassed_flock')
        except BaseException as error: errors.append(str(error) if isinstance(error,ContractError) else type(error).__name__)
        finally: private_file_excl(release,b'release')
    thread=threading.Thread(target=contender);thread.start()
    store.write('intent.json',dict(argv=argv,deadline_seconds=30,holder_deadline_seconds=15,binary=binary,policy_mode='inherited',outer_guard_intent=str(args.inherited_guard_intent),outer_guard_intent_sha256=sha256(args.inherited_guard_intent.read_bytes()),profile_sha256=outer['profile_sha256'],direct_inherited_canary_denied=True))
    result=owned_command(argv,environment,cwd=ROOT,timeout=30,store=store)
    thread.join(timeout=12);require(not thread.is_alive(),'a3_lock_observer_alive')
    out=store.write('stdout',result.pop('stdout'),raw=True);err=store.write('stderr',result.pop('stderr'),raw=True)
    store.write('command.json',dict(result,stdout=out,stderr=err,argv=argv,policy_mode='inherited',profile_sha256=outer['profile_sha256']))
    store.write('contender-observations.json',dict(observed=observed,errors=errors,tamper=args.gate_tamper))
    require(result['exit']==0 and not result['timeout'] and not errors,'a3_holder_command')
    validate_observation(observed)
    before=path.read_bytes()
    with HostJournal.open(path) as journal: require(len(journal.records)==1 and journal.records[0]['payload']=={'rust_holder':True},'a3_holder_py_read')
    require(before==path.read_bytes(),'a3_holder_bytes_changed')
    with path.open('rb') as stream: fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
    require(binary['sha256']==sha256(args.driver.read_bytes()),'a3_lock_driver_drift')
    return dict(status='PASS_LOCK_PAIR',cases=observed,lock_released=True,actual_python_read=True,binary_before=binary,binary_after=binary,cleanup=result['cleanup'])


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--driver',required=True,type=Path);parser.add_argument('--evidence-dir',required=True,type=Path);parser.add_argument('--inherited-guard-intent',required=True,type=Path);parser.add_argument('--gate-tamper',choices=['digest','whitespace','false']);args=parser.parse_args()
    store=EvidenceStore(args.evidence_dir)
    try: result=execute(args,store);code=0
    except Exception as error:
        reason=str(error) if isinstance(error,ContractError) and str(error).startswith('a3_') else 'a3_lock_helper_failure'
        result=dict(status='FAIL',reason=reason,error=type(error).__name__);print(reason,file=sys.stderr);code=1
    if not store.poisoned: store.write('result.json',result)
    print(json.dumps(result));return code
if __name__=='__main__': raise SystemExit(main())
