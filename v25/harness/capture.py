"""W3 boundary capture over the frozen v24 runtime, without changing dispatch semantics."""
from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager, ExitStack
from copy import deepcopy
from dataclasses import asdict, replace
from datetime import datetime
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import threading
import time
from unittest.mock import patch
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v25.harness.common import (
    BASELINE, ContractError, EvidenceStore, cancellation_scope, canonical, sha256, scan_secrets,
)
from v25.harness.fixture import PrivateFixture
from v24.host.db import HostDB as FrozenDB
from v24.host.worker import HostWorker as FrozenWorker
from v25.harness.network_guard import guarded_command

TABLE_KEYS = {
    'scopes': 'scope_id', 'runs': 'run_id', 'effects': 'effect_id', 'pins': 'pin_id',
    'episodes': 'episode_id', 'fibers': 'fiber_id', 'slots': 'slot_id',
    'installs': 'install_id', 'events': 'seq', 'requests': 'effect_id',
}


def lossless(value):
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, int):
        if abs(value) <= 2**53 - 1:
            return value
        return {'$int': str(value)}
    if isinstance(value, float):
        return {'$float': base64.b64encode(struct.pack('>d', value)).decode('ascii')}
    if isinstance(value, bytes):
        return {'$bytes': base64.b64encode(value).decode('ascii'), 'length': len(value)}
    if isinstance(value, (UUID, datetime)):
        return {'$' + type(value).__name__: str(value)}
    if isinstance(value, Path):
        return {'$path': str(value)}
    from psycopg2.extras import Json
    if isinstance(value, Json):
        return {'$json': lossless(value.adapted)}
    if isinstance(value, dict):
        return {str(key): lossless(nested) for key, nested in value.items()}
    if isinstance(value, tuple):
        return {'$tuple': [lossless(item) for item in value]}
    if isinstance(value, list):
        return [lossless(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return {'$set': sorted((lossless(item) for item in value), key=canonical)}
    if hasattr(value, '__dataclass_fields__'):
        return {'$dataclass': type(value).__name__, 'value': lossless(asdict(value))}
    if callable(value) and hasattr(value, '__code__'):
        import marshal
        return {'$callable': value.__module__ + '.' + value.__qualname__,
                'code_sha256': sha256(marshal.dumps(value.__code__))}
    return {'$object': type(value).__name__, 'repr': repr(value)}


class CaptureSession:
    def __init__(self, store, scenario, seed, capture_id):
        self.store = store
        self.scenario = scenario
        self.seed = seed
        self.capture_id = capture_id
        self.events = []
        self.owner = threading.get_ident()
        self.lock = threading.Lock()
        self.state = 'ACTIVE'
        self.started_ns = time.monotonic_ns()

    def encode(self, value):
        try:
            scan_secrets(value)
            return lossless(value)
        except BaseException:
            self.state = 'POISONED'
            self.store.poisoned = True
            raise

    def start(self, port, operation, arguments, *, tx_before=None):
        if self.state != 'ACTIVE':
            raise ContractError('capture_poisoned')
        if threading.get_ident() != self.owner and not (port == 'provider' and operation == 'adapter_send'):
            raise ContractError('capture_wrong_owner_thread')
        with self.lock:
            seq = len(self.events) + 1
            event = dict(seq=seq, parent_seq=None, phase='execution', kind='call',
                         port=port, operation=operation, arguments=self.encode(arguments),
                         tx_before=tx_before, tx_after=None,
                         mono_ms=(time.monotonic_ns() - self.started_ns) / 1_000_000, raw_bytes_ref=None)
            self.events.append(event)
            return seq

    def finish(self, seq, port, operation, result=None, error=None, *,
               tx_before=None, tx_after=None, raw=None):
        if threading.get_ident() != self.owner and not (port == 'provider' and operation == 'adapter_send'):
            raise ContractError('capture_wrong_owner_thread')
        with self.lock:
            event = dict(seq=len(self.events) + 1, parent_seq=seq, phase='execution',
                         kind='raise' if error else 'return', port=port, operation=operation,
                         arguments=None, result=self.encode(result),
                         error=None if error is None else self.encode(error),
                         tx_before=tx_before, tx_after=tx_after, mono_ms=(time.monotonic_ns() - self.started_ns) / 1_000_000,
                         raw_bytes_ref=self.encode(raw) if raw is not None else None)
            self.events.append(event)

    def observation(self, port, operation, value, *, phase='setup'):
        with self.lock:
            self.events.append(dict(seq=len(self.events) + 1, parent_seq=None,
                                    phase=phase, kind='observation', port=port,
                                    operation=operation, arguments=self.encode(value),
                                    result=None, error=None, tx_before=None,
                                    tx_after=None, mono_ms=(time.monotonic_ns() - self.started_ns) / 1_000_000, raw_bytes_ref=None))

    def invoke(self, port, operation, arguments, function, *, connection=None, raw_reader=None):
        before = connection.get_transaction_status() if connection is not None else None
        seq = self.start(port, operation, arguments, tx_before=before)
        try:
            result = function()
        except Exception as exc:
            after = connection.get_transaction_status() if connection is not None else None
            self.finish(seq, port, operation, error=dict(type=type(exc).__name__, args=exc.args),
                        tx_before=before, tx_after=after)
            raise
        after = connection.get_transaction_status() if connection is not None else None
        raw = raw_reader(result) if raw_reader else None
        self.finish(seq, port, operation, result=result, tx_before=before,
                    tx_after=after, raw=raw)
        return result

    def seal(self, metadata):
        self.state = 'SEALED'
        tape = dict(format='v25-raw-capture', v=1, baseline_commit=BASELINE,
                    scenario_id=self.scenario, seed=self.seed, capture_id=self.capture_id,
                    scenario_manifest_sha256=metadata['scenario_manifest_sha256'],
                    vector_version='v5', delta_rules_sha256=sha256((ROOT / 'v25/gate/delta_rules.json').read_bytes()),
                    events=self.events, final=metadata['final'])
        reference = self.store.write('raw-tape.json', tape)
        return tape, reference


class CapturingDB(FrozenDB):
    session = None

    def __init__(self, control, service):
        super().__init__(control, service)

    def _invoke(self, operation, args, function, connection=None):
        return self.session.invoke('db', operation, args, function, connection=connection)

    def _call(self, conn, sql, params, *, many=False, scalar=False):
        captured_params = params
        if any(sql.startswith('SELECT v24.' + name + '(') for name in
               ('host_runs', 'host_effects', 'host_run_effects')):
            captured_params = tuple({'$timestamp_string': value} if index == 1 and value is not None else value
                                    for index, value in enumerate(params))
        return self._invoke('sql:' + sql.split('(', 1)[0].replace('SELECT ', ''),
                            dict(sql=sql, params=captured_params, many=many, scalar=scalar,
                                 effect_id=str(params[0]) if 'v24.advance(' in sql and params else None),
                            lambda: super(CapturingDB, self)._call(conn, sql, params, many=many, scalar=scalar), conn)

    def read(self, name, **kwargs):
        return self._invoke('rpc:' + name, kwargs, lambda: super(CapturingDB, self).read(name, **kwargs), self.control)

    def host_scopes(self, scope=None, after=None, limit=64):
        return self.read('host_scopes', p_scope=scope, p_after=after, p_limit=limit)

    def host_runs(self, scope, after_created_at=None, after_run_id=None, limit=64):
        return self.read('host_runs', p_scope=scope, p_after_created_at=after_created_at,
                         p_after_run_id=after_run_id, p_limit=limit)

    def host_effects(self, scope, after_created_at=None, after_effect_id=None, limit=64):
        return self.read('host_effects', p_scope=scope, p_after_created_at=after_created_at,
                         p_after_effect_id=after_effect_id, p_limit=limit)

    def host_run_effects(self, run, after_created_at=None, after_effect_id=None, limit=64):
        return self.read('host_run_effects', p_run=run, p_after_created_at=after_created_at,
                         p_after_effect_id=after_effect_id, p_limit=limit)

    def host_effect(self, effect):
        return self.read('host_effect', p_effect=effect)

    def host_scope_installs(self, scope, after=None, limit=64):
        return self.read('host_scope_installs', p_scope=scope, p_after=after, p_limit=limit)

    def host_install_fibers(self, install, after=None, limit=64):
        return self.read('host_install_fibers', p_install=install, p_after=after, p_limit=limit)

    def host_run_pins(self, run, after=None, limit=64):
        return self.read('host_run_pins', p_run=run, p_after=after, p_limit=limit)

    def host_request(self, request_key):
        return self.read('host_request', p_request_key=request_key)

    def claim(self, effect_id, lease_ms):
        return self._invoke('claim', dict(effect_id=effect_id, lease_ms=lease_ms),
                            lambda: super(CapturingDB, self).claim(effect_id, lease_ms), self.service)

    def settle(self, effect_id, class_name, claim, kind, result):
        return self._invoke('settle', dict(effect_id=effect_id, class_name=class_name,
                                          claim=claim, kind=kind, result=result),
                            lambda: super(CapturingDB, self).settle(effect_id, class_name, claim, kind, result), self.service)

    def recover(self, scope, request_key, limit=16):
        return self._invoke('recover', dict(scope=scope, request_key=request_key, limit=limit),
                            lambda: super(CapturingDB, self).recover(scope, request_key, limit), self.control)

    def remaining_lease_ms(self, lease_until):
        return self._invoke('lease_sample', dict(lease_until=lease_until),
                            lambda: super(CapturingDB, self).remaining_lease_ms(lease_until))

    def assert_all_idle(self):
        return self._invoke('idle_check', {}, super().assert_all_idle)

    def close(self):
        return super().close()


class CapturingJournal:
    session = None

    @classmethod
    def open(cls, path):
        from v24.host.journal import HostJournal
        delegate = HostJournal.open(path)
        instance = cls.__new__(cls)
        instance._delegate = delegate
        return instance

    def __getattr__(self, name):
        return getattr(self._delegate, name)

    def append(self, event_type, effect_id, digest, payload, *, run_id=None, claim=None):
        offset = os.lseek(self._delegate._fd, 0, os.SEEK_END)
        def append():
            return self._delegate.append(event_type, effect_id, digest, payload,
                                         run_id=run_id, claim=claim)
        def raw(record):
            size = os.lseek(self._delegate._fd, 0, os.SEEK_END) - offset
            return os.pread(self._delegate._fd, size, offset)
        return self.session.invoke('journal', 'journal_append',
                                   dict(event_type=event_type, effect_id=effect_id,
                                        request_digest=digest, payload=payload,
                                        run_id=run_id, claim=claim, offset=offset),
                                   append, raw_reader=raw)

    def close(self):
        return self._delegate.close()


class CapturingWorker(FrozenWorker):
    session = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

    def _invoke(self, operation, args, function):
        return self.session.invoke('worker', operation, args, function)

    def run_once(self, scope):
        return self._invoke('run_once', dict(scope=scope), lambda: super(CapturingWorker, self).run_once(scope))

    def run_until_idle(self, scope, max_rounds=16):
        return self._invoke('run_until_idle', dict(scope=scope, max_rounds=max_rounds),
                            lambda: super(CapturingWorker, self).run_until_idle(scope, max_rounds))

    def run_scopes_until_idle(self, scope_ids=None, max_rounds=16):
        return self._invoke('run_scopes_until_idle', dict(scope_ids=scope_ids, max_rounds=max_rounds),
                            lambda: super(CapturingWorker, self).run_scopes_until_idle(scope_ids, max_rounds))

    def prepare(self, scope, **kwargs):
        return self._invoke('prepare', dict(scope=scope, **kwargs),
                            lambda: super(CapturingWorker, self).prepare(scope, **kwargs))

    def finish(self, prepared, result):
        dispatch = prepared.dispatch
        return self._invoke('finish', dict(effect_id=dispatch.effect_id if dispatch else None,
                                          kind=dispatch.kind if dispatch else None, result=result),
                            lambda: super(CapturingWorker, self).finish(prepared, result))

    def _fair_visit(self, scope, attempted):
        return self._invoke('visit', dict(scope=scope, attempted=attempted),
                            lambda: super(CapturingWorker, self)._fair_visit(scope, attempted))

    def _fair_pick(self, scope, klass, candidates):
        return self.session.invoke('fair', 'pick', dict(scope=scope, klass=klass, candidates=candidates),
                                   lambda: super(CapturingWorker, self)._fair_pick(scope, klass, candidates))

    def _fair_claim(self, item, attempted):
        return self.session.invoke('fair', 'claim', dict(item=item, attempted=attempted),
                                   lambda: super(CapturingWorker, self)._fair_claim(item, attempted))


class CapturingAdapter:
    def __init__(self, delegate, session):
        self.delegate = delegate
        self.session = session

    @property
    def timeout_s(self):
        return self.delegate.timeout_s

    def preflight(self):
        return self.session.invoke('provider', 'adapter_preflight', {}, self.delegate.preflight)

    def build(self, effect, history, pins):
        return self.session.invoke('provider', 'adapter_build',
                                   dict(effect=effect, history=history, pins=pins),
                                   lambda: self.delegate.build(effect, history, pins))

    def send(self, prepared):
        return self.session.invoke('provider', 'adapter_send', dict(body=prepared.body),
                                   lambda: self.delegate.send(prepared))

    def interpret(self, prepared, status, raw, wall_ms):
        return self.session.invoke('provider', 'adapter_interpret',
                                   dict(status=status, raw=raw, wall_ms=wall_ms),
                                   lambda: self.delegate.interpret(prepared, status, raw, wall_ms))


class ProcessTap:
    def __init__(self, session):
        from v24.host import line_json
        self.session = session
        self.delegate = line_json.run_process

    def __call__(self, spec):
        guarded = guarded_command(spec.argv, spec.env)
        executable = replace(spec, argv=tuple(guarded.argv), env=guarded.environment)
        return self.session.invoke('process', 'process_spawn',
                                   dict(spec=spec, guard_profile_sha256=guarded.profile_sha256),
                                   lambda: self.delegate(executable))


class CountingTap:
    def __init__(self):
        from v24.host import line_json
        self.session = None
        self.delegate = line_json.run_process
        self.calls = 0

    def __call__(self, spec):
        self.calls += 1
        guarded = guarded_command(spec.argv, spec.env)
        return self.delegate(replace(spec, argv=tuple(guarded.argv), env=guarded.environment))


def _environment(fixture, data):
    data = data.resolve()
    from psycopg2.extensions import parse_dsn
    from v24.ui.env import UiEnv
    params = parse_dsn(fixture.db.admin_dsn)
    data.mkdir(mode=0o700, exist_ok=True)
    for name in ('spawn', 'workspace', 'spill'):
        (data / name).mkdir(mode=0o700)
    return UiEnv(ROOT, data, fixture.db.name, Path(params['host']), int(params['port']),
                 fixture.db.maintenance_dsn, fixture.db.admin_dsn,
                 fixture.db.role_dsn('service'), data / 'journal.jsonl', data / 'spawn',
                 (data / 'workspace').resolve(), (data / 'spill').resolve(),
                 (ROOT / 'v24/ui/skills').resolve())


def _start(runtime, scope, key, *, messages=None):
    from psycopg2.extras import Json
    value = runtime._rpc('SELECT v24.start(%s,NULL,%s,%s,%s)',
                         (scope, Json({'messages': messages or [{'role': 'user', 'content': 'synthetic'}],
                                      'max_output_tokens': 64}),
                          Json({'steps': 8, 'tool_calls': 4, 'tokens': 1000, 'wall_ms': 60000}), key))
    if value.get('disposition') != 'committed':
        raise ContractError('capture_start_failed')
    runtime._active_run = value['emitted'][0]
    return value['emitted']


def _snapshot(runtime):
    result = {}
    for table, key in TABLE_KEYS.items():
        result[table] = runtime.db._call(runtime.db.control,
            f'SELECT to_jsonb(t) FROM v24.{table} t ORDER BY {key}', (), many=True)
    return result


def _summary(runtime, adapter, process_tap):
    final = _snapshot(runtime)
    effects = [row for row in final['effects']]
    runs = [row for row in final['runs']]
    adapter_calls = 0
    if adapter is not None:
        target = adapter.delegate if hasattr(adapter, 'delegate') else adapter
        adapter_calls = len(getattr(target, 'calls', ()))
    if process_tap.session is not None:
        process_calls = len([event for event in process_tap.session.events
                             if event['port'] == 'process' and event['kind'] == 'call'])
    else:
        process_calls = process_tap.calls
    return dict(final=final,
                statuses=dict(runs=sorted(row['status'] for row in runs),
                              effects=sorted(row['status'] for row in effects)),
                adapter_calls=adapter_calls, process_calls=process_calls)


def _batch_adapter():
    from v24.ui.fake import ScriptedUiAdapter
    adapter = ScriptedUiAdapter([{'kind': 'final', 'text': 'done'}])
    original = adapter.interpret
    calls = {'first': True}
    def interpret(prepared, status, raw, wall_ms):
        if calls['first']:
            calls['first'] = False
            tool_calls = []
            provider = []
            for index in range(3):
                args = {'path': 'fixture.txt'}
                provider.append({'id': f'call_{index}', 'type': 'function',
                                 'name': 'read', 'arguments': json.dumps(args, separators=(',', ':'))})
                tool_calls.append({'key': 'read', 'args': args})
            return {'class': 'success', 'result': {'tool_calls': tool_calls,
                    'usage': {'tokens': 5, 'wall_ms': wall_ms}}, 'reply': None,
                    'assistant_message': {'role': 'assistant', 'content': None,
                                          'reasoning_content': 'scripted', 'tool_calls': provider},
                    'tool_calls': [{'provider_id': item['id'], 'provider_name': 'read',
                                    'key': 'read', 'args': {'path': 'fixture.txt'},
                                    'arguments': item['arguments']} for item in provider],
                    'reason': None}
        return original(prepared, status, raw, wall_ms)
    adapter.interpret = interpret
    return adapter


def run_scenario(fixture, env, scenario, seed, session=None, process_tap=None):
    from v24.host.deepseek import AdapterFailure
    from v24.ui.control import AgentRuntime
    from v24.ui.fake import ScriptedUiAdapter
    adapter = None
    if scenario == 'tool-batch':
        adapter = _batch_adapter()
    elif scenario != 'no-io':
        outcomes = [{'kind': 'final', 'text': 'done'} for _ in range(3)]
        adapter = ScriptedUiAdapter(outcomes)
    if session and adapter:
        adapter = CapturingAdapter(adapter, session)
    runtime = AgentRuntime(env, adapter=adapter)
    process_tap = process_tap or (ProcessTap(session) if session else CountingTap())
    try:
        if scenario == 'restart-finished':
            runtime.worker.crash_after = 'finished'
        if session:
            session.observation('db', 'initial_snapshot', _snapshot(runtime), phase='startup')
            session.observation('journal', 'initial_bytes', env.journal_path.read_bytes(), phase='startup')
            session.observation('worker', 'configuration', dict(runtime_root=str(env.data_root) if hasattr(env, 'data_root') else str(env.journal_path.parent)), phase='startup')
        scope = runtime.create_scope('capture')
        if scenario == 'tool-batch':
            (env.workspace_root / 'fixture.txt').write_text('synthetic')
            runtime.install_tools(scope, __import__('v24.ui.catalog', fromlist=['families']).families('capture', 'read'))
            owner = runtime.fiber_for(scope, 'v24.ui.pi_tools')
            from psycopg2.extras import Json
            started = runtime._rpc('SELECT v24.start(%s,%s,%s,%s,%s)',
                (scope, owner, Json({'messages': [{'role': 'user', 'content': 'synthetic'}],
                                     'requires': [{'key': 'read'}], 'max_output_tokens': 512}),
                 Json({'steps': 8, 'tool_calls': 4, 'tokens': 10000, 'wall_ms': 60000}),
                 'capture-tool-start'))
            if started.get('disposition') != 'committed':
                raise ContractError('capture_start_failed')
            runtime._active_run = started['emitted'][0]
        else:
            _start(runtime, scope, 'capture-start')
        if scenario == 'fair-three':
            scopes = [scope]
            for index in range(2):
                other = runtime.create_scope('capture')
                _start(runtime, other, f'capture-start-{index + 1}')
                scopes.append(other)
            runtime.worker.run_scopes_until_idle(scopes)
        elif scenario == 'restart-finished':
            try:
                runtime.worker.run_once(scope)
            except Exception as exc:
                if type(exc).__name__ != 'HostCrash':
                    raise
            runtime.close()
            runtime = AgentRuntime(env, adapter=CapturingAdapter(
                ScriptedUiAdapter([]), session) if session else ScriptedUiAdapter([]))
            runtime.worker.run_once(scope)
        else:
            runtime.drive(scope)
        final = _summary(runtime, adapter, process_tap)
        if session:
            session.observation('journal', 'final_bytes', env.journal_path.read_bytes(), phase='audit')
        return final
    finally:
        runtime.close()


def unwrapped_scenario(scenario, seed):
    with PrivateFixture() as fixture, tempfile.TemporaryDirectory(prefix='v25-capture-runtime-') as directory:
        env = _environment(fixture, Path(directory))
        counter = iter(range(1000))
        def deterministic_uuid4():
            return UUID(int=(seed << 64) + next(counter))
        tap = CountingTap()
        with patch('v24.ui.control.uuid.uuid4', deterministic_uuid4), \
             patch('v24.host.line_json.run_process', tap):
            return run_scenario(fixture, env, scenario, seed, process_tap=tap)


def capture_scenario(scenario, seed, evidence_dir):
    store = EvidenceStore(Path(evidence_dir))
    capture_id = str(uuid4())
    session = CaptureSession(store, scenario, seed, capture_id)
    with PrivateFixture() as fixture, tempfile.TemporaryDirectory(prefix='v25-capture-runtime-') as directory:
        env = _environment(fixture, Path(directory))
        counter = iter(range(1000))
        def deterministic_uuid4():
            return UUID(int=(seed << 64) + next(counter))
        from v24.ui.control import AgentRuntime
        from v24.host.registry import ApprovedAdapterRegistry
        with ExitStack() as boundary:
            original_rpc = AgentRuntime._rpc
            def rpc(owner, statement, params=(), *, service=False):
                conn = owner.db.service if service else owner.db.control
                return session.invoke('db', 'sql:ui', dict(sql=statement, params=params),
                                      lambda: original_rpc(owner, statement, params, service=service),
                                      connection=conn)
            boundary.enter_context(patch.object(AgentRuntime, '_rpc', rpc))
            for name in ('lookup_install', 'match_pin', 'match_tool'):
                original = getattr(ApprovedAdapterRegistry, name)
                def approve(owner, *args, _name=name, _original=original, **kwargs):
                    return session.invoke('registry', _name, dict(args=args, kwargs=kwargs),
                                          lambda: _original(owner, *args, **kwargs))
                boundary.enter_context(patch.object(ApprovedAdapterRegistry, name, approve))
            return _capture_boundaries(fixture, env, scenario, seed, session, store, capture_id, deterministic_uuid4)


def _capture_boundaries(fixture, env, scenario, seed, session, store, capture_id, deterministic_uuid4):
        with patch('v24.ui.control.HostDB', CapturingDB), \
             patch('v24.ui.control.HostJournal', CapturingJournal), \
             patch('v24.ui.control.HostWorker', CapturingWorker), \
             patch('v24.ui.control.uuid.uuid4', deterministic_uuid4), \
             patch('v24.host.line_json.run_process', ProcessTap(session)):
            CapturingDB.session = CapturingJournal.session = CapturingWorker.session = session
            session.observation('worker', 'scope_input', dict(scenario=scenario, seed=seed), phase='startup')
            final = run_scenario(fixture, env, scenario, seed, session)
            session.observation('db', 'final_snapshot', final['final'], phase='audit')
        metadata = dict(scenario_manifest_sha256=sha256((ROOT / 'v25/gate/scenarios.json').read_bytes()),
                        final=final)
        tape, reference = session.seal(metadata)
        from v25.harness.normalize import normalize_capture
        store.write('normalized-tape.json', normalize_capture(tape))
        return tape, reference


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scenario', choices=['single-final', 'tool-batch', 'no-io',
                                               'restart-finished', 'fair-three'], required=True)
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--evidence-dir', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        _, reference = capture_scenario(args.scenario, args.seed, args.evidence_dir)
    except Exception as exc:
        print('[failed] capture: ' + type(exc).__name__, flush=True)
        return 1
    print(json.dumps(dict(status='PASS', evidence=reference)))
    return 0


if __name__ == '__main__':
    with cancellation_scope():
        raise SystemExit(main())
