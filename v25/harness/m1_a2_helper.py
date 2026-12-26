"""Gate-only fixed-context legacy H oracle; never a registry admission path.

Each profile is independent. Required resource failures block the family, even
when Rust could encode the value or a different context succeeds.
"""
import argparse
import json
from pathlib import Path
import sys
import traceback

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from v24.host.canonical import CanonicalError, pg_jsonb_text, strict_loads
from v25.harness.common import canonical, sha256, Unverified, clean_env
from v25.harness.m1_a1_identity import require
from v25.harness.m1_a1_process import owned_command
from v25.harness.m1_a2_identity import python_input_identity
from v25.harness.network_guard import guarded_command

PROFILE = ROOT / 'v25/gate/a2_helper_profile.json'


def profile_identity(*, padding=0):
    declared = json.loads(PROFILE.read_bytes())
    require(type(padding) is int and padding >= 0, 'a2_helper_padding')
    require(declared['recursion_limit'] == sys.getrecursionlimit() == 1000 and
        declared['trace_enabled'] == (sys.gettrace() is not None) == False and
        declared['profile_enabled'] == (sys.getprofile() is not None) == False and
        declared['optimization'] == sys.flags.optimize == 0 and
        sys.get_int_max_str_digits() == 4300, 'a2_helper_runtime')
    sources = []
    for path in (PROFILE, Path(__file__), ROOT/'v24/host/canonical.py', ROOT/declared['runtime_profile']):
        raw = path.read_bytes()
        sources.append(dict(path=path.relative_to(ROOT).as_posix(), size=len(raw), sha256=sha256(raw)))
    context = dict(declared=declared, padding=padding,
        role='required-primary' if padding == 0 else 'diagnostic-only',
        runtime=python_input_identity(), sources=sources)
    return dict(id=sha256(canonical(context)), context=context)


def _encode(value, state):
    # Frame depth measured immediately before the actual original helper call.
    frame = sys._getframe()
    depth = 0
    names = []
    while frame is not None:
        depth += 1
        names.append(frame.f_code.co_name)
        frame = frame.f_back
    state['entry_frame_depth'] = depth
    state['entry_frames'] = names
    return pg_jsonb_text(value).encode('utf-8')


def _padding(value, remaining, state):
    if remaining:
        return _padding(value, remaining-1, state)
    return _encode(value, state)


def observe(request, binding, padding):
    raw = bytes.fromhex(request['hex'])
    row = dict(id=request['id'], profile_id=binding['id'], source_sha256=sha256(raw),
        request_sha256=sha256(canonical(request)),
        entry='pg_jsonb_text(value).encode(utf-8)', reason=None,
        entry_frame_depth='not_entered', entry_frames=[], effective_int_limit=None)
    phase = 'python_decode'
    previous = sys.get_int_max_str_digits()
    try:
        sys.set_int_max_str_digits(request.get('int_limit', 4300))
        row['effective_int_limit'] = sys.get_int_max_str_digits()
        value = strict_loads(raw) if request['codec'] == 'strict-helper' else json.loads(raw)
        phase = 'helper_utf8_encode'
        encoded = _padding(value, padding-1, row) if padding else _encode(value, row)
        row.update(status='accepted', hex=encoded.hex(), phase=phase)
    except (RecursionError, MemoryError) as error:
        row.update(status='resource_failure', error=type(error).__name__, phase=phase,
            traceback=[dict(file=Path(f.filename).name, name=f.name, line=f.lineno)
                       for f in traceback.extract_tb(error.__traceback__)])
    except (CanonicalError, ValueError, UnicodeError) as error:
        if isinstance(error, CanonicalError):
            reason = error.reason
        elif phase == 'python_decode':
            reason = ('invalid_utf8' if isinstance(error, UnicodeError) else
                      'invalid_json' if isinstance(error, json.JSONDecodeError) else 'python_integer_limit')
        else:
            reason = 'lone_surrogate' if isinstance(error, UnicodeError) else 'non_finite_number'
        row.update(status='rejected', reason=reason, phase=phase, error=type(error).__name__)
    finally:
        sys.set_int_max_str_digits(previous)
    return row


def validate_observations(requests, expected, document, binding):
    require(document['profile'] == binding, 'a2_helper_profile_identity')
    request_map = {r['id']:r for r in requests}
    require(len(request_map) == len(requests), 'a2_helper_request_duplicate')
    require(set(request_map) == set(expected), 'a2_helper_required_set')
    rows = document['observations']
    ids = [r['id'] for r in rows]
    require(len(ids) == len(set(ids)), 'a2_helper_duplicate')
    require(not (set(ids)-set(request_map)), 'a2_helper_unknown')
    require(set(ids) == set(request_map), 'a2_helper_missing')
    resources = []
    for row in rows:
        request = request_map[row['id']]
        require(row['profile_id'] == binding['id'], 'a2_helper_profile_identity')
        require(row['source_sha256'] == sha256(bytes.fromhex(request['hex'])), 'a2_helper_source_identity')
        require(row.get('request_sha256') == sha256(canonical(request)), 'a2_helper_request_identity')
        require(row.get('effective_int_limit') == request.get('int_limit',4300), 'a2_helper_integer_policy')
        require(row.get('phase') in ('python_decode','helper_utf8_encode'), 'a2_helper_failure_phase')
        expected_depth = (binding['context']['declared']['helper_entry_frame_depth']+binding['context']['padding']
            if row.get('phase') != 'python_decode' else 'not_entered')
        expected_frames = (['_encode']+['_padding']*binding['context']['padding']+['observe','main','<module>']
            if expected_depth != 'not_entered' else [])
        require(row.get('entry_frame_depth') == expected_depth and row.get('entry_frames') == expected_frames,
            'a2_helper_call_chain')
        require(not any(k in row for k in ('pass','skip','eligible','rust_hex','qualification')), 'a2_helper_conclusion')
        status = row['status']
        if status == 'resource_failure':
            require(row.get('reason') is None and row.get('error') in ('RecursionError','MemoryError') and
                row.get('phase') in ('python_decode','helper_utf8_encode') and row.get('traceback') and
                'hex' not in row, 'a2_helper_resource_classification')
            resources.append(row['id'])
            continue
        target = expected[row['id']]
        if status == 'accepted':
            require(row.get('reason') is None, 'a2_helper_success_reason')
            target_hex = target.get('negative_actual_hex') if target.get('negative') else target.get('hex')
            if target.get('helper_pending'):
                target.clear(); target.update(negative=False,hex=row['hex'])
            else:
                require(row['hex'] == target_hex, 'a2_helper_bytes_mismatch')
        elif status == 'rejected':
            require(row.get('error') not in ('RecursionError','MemoryError') and row.get('reason') is not None and
                'hex' not in row, 'a2_helper_resource_classification')
            if target.get('helper_pending'):
                target.clear();target.update(negative=False,reason=row['reason'])
                if row['error'] != 'CanonicalError':
                    phase = 'python_decode' if row['phase']=='python_decode' else 'python_canonical_encode'
                    target['python_failure'] = dict(failure_phase=phase,error=row['error'])
            else:
                require(row['reason'] == target.get('reason'), 'a2_helper_rejection_mismatch')
                failure = target.get('python_failure',{})
                phase = 'python_decode' if row['phase']=='python_decode' else 'python_canonical_encode'
                require(all(dict(failure_phase=phase,error=row['error']).get(k)==v for k,v in failure.items()),
                    'a2_helper_failure_mismatch')
        else:
            require(False, 'a2_helper_status')
    return dict(required=len(requests), resources=resources, blocked=bool(resources),
        oracle_complete=not resources, product_differential_complete=False, registry_qualification=False)


def run_oracle(requests, store, *, prefix='helper-primary', padding=0):
    binding = profile_identity(padding=padding)
    store.write(prefix+'/profile-before.json', binding)
    request_raw = b''.join(canonical(r)+b'\n' for r in requests)
    request_identity = store.write(prefix+'/requests.jsonl', request_raw, raw=True)
    destination = store.path/(prefix+'/observations.json')
    argv = [sys.executable, str(Path(__file__)), '--requests', str(store.path/(prefix+'/requests.jsonl')),
            '--output', str(destination), '--padding', str(padding)]
    environment = clean_env()
    environment.update(PYTHONDONTWRITEBYTECODE='1',UV_NO_ENV_FILE='1',UV_NO_SYNC='1',UV_OFFLINE='1')
    guarded = guarded_command(argv, environment)
    result = owned_command(guarded.argv, guarded.environment, cwd=ROOT, timeout=30, store=store)
    for stream in ('stdout','stderr'):
        store.write(prefix+'/'+stream, result[stream], raw=True)
    store.write(prefix+'/command.json', dict(argv=argv,guarded_argv=guarded.argv,
        profile_sha256=guarded.profile_sha256,**{k:v for k,v in result.items() if k not in ('stdout','stderr')},
        logs={k:dict(size=len(result[k]),sha256=sha256(result[k])) for k in ('stdout','stderr')}))
    require(result['exit'] == 0 and not result['timeout'] and not result['cancelled'], 'a2_helper_process')
    after = profile_identity(padding=padding)
    store.write(prefix+'/profile-after.json', after)
    require(after == binding, 'a2_helper_input_drift')
    raw = destination.read_bytes()
    require((store.path/(prefix+'/requests.jsonl')).read_bytes() == request_raw, 'a2_helper_requests_drift')
    store.write(prefix+'/artifacts.json',dict(request=request_identity,
        observations=dict(path=prefix+'/observations.json',size=len(raw),sha256=sha256(raw))))
    return json.loads(raw), binding


def bind_required(cases, store):
    requests = [r for r in cases.requests if r['codec'] in ('helper','strict-helper')]
    expected = {r['id']:cases.expected[r['id']] for r in requests}
    store.write('helper-primary/required-set.json',dict(count=len(requests),
        requests=[dict(id=r['id'],request_sha256=sha256(canonical(r))) for r in requests]))
    document, binding = run_oracle(requests, store)
    result = validate_observations(requests, expected, document, binding)
    store.write('helper-primary/result.json',result)
    if result['blocked']:
        raise Unverified('a2_required_helper_resource_failure')
    for row in cases.coverage:
        row['expectation_sha256'] = sha256(canonical(cases.expected[row['id']]))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--requests',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--padding',type=int,default=0)
    args = parser.parse_args()
    binding = profile_identity(padding=args.padding)
    from v25.harness.common import private_file_excl
    requests = [json.loads(line) for line in args.requests.read_bytes().splitlines()]
    rows = []
    for request in requests:
        rows.append(observe(request,binding,args.padding))
    require(profile_identity(padding=args.padding) == binding, 'a2_helper_input_drift')
    private_file_excl(args.output,canonical(dict(profile=binding,observations=rows))+b'\n')
    print(json.dumps(dict(observations=len(rows),profile_id=binding['id'])))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
