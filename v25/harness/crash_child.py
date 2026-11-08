#!/usr/bin/env python3
"""M0 crash-window child. The parent, not this script, sends OS SIGKILL."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def _dsn(role):
    return (f"host={os.environ['V25_CRASH_HOST']} port={os.environ['V25_CRASH_PORT']} "
            f"dbname={os.environ['V25_CRASH_DB']} user={os.environ['V25_CRASH_' + role]}")


def _environment():
    from v24.ui.env import UiEnv
    data = Path(os.environ['V25_CRASH_DATA'])
    for name in ('spawn', 'workspace', 'spill'):
        (data / name).mkdir(mode=0o700, exist_ok=True)
    return UiEnv(ROOT, data, os.environ['V25_CRASH_DB'],
                 Path(os.environ['V25_CRASH_HOST']), int(os.environ['V25_CRASH_PORT']),
                 _dsn('ADMIN'), _dsn('ADMIN'), _dsn('SERVICE'),
                 data / 'journal.jsonl', data / 'spawn',
                 (data / 'workspace').resolve(), (data / 'spill').resolve(),
                 (ROOT / 'v24/ui/skills').resolve())


class CountingAdapter:
    timeout_s = 1

    def __init__(self):
        from v24.ui.fake import ScriptedUiAdapter
        self.delegate = ScriptedUiAdapter([{'kind': 'final', 'text': 'done'}])
        self.calls_path = Path(os.environ['V25_CRASH_CALLS'])
        self.body_path = Path(os.environ['V25_CRASH_BODY'])

    def preflight(self):
        return self.delegate.preflight()

    def build(self, effect, history, pins):
        prepared = self.delegate.build(effect, history, pins)
        raw = json.dumps(prepared.body, sort_keys=True, separators=(',', ':')).encode()
        self.body_path.write_bytes(raw)
        return prepared

    def send(self, prepared):
        with self.calls_path.open('ab') as stream:
            stream.write(b'1')
            stream.flush()
            os.fsync(stream.fileno())
        return self.delegate.send(prepared)

    def interpret(self, prepared, status, raw, wall_ms):
        return self.delegate.interpret(prepared, status, raw, wall_ms)


class BarrierConnection:
    def __init__(self, delegate, barrier):
        self.delegate = delegate
        self.barrier = barrier

    def __getattr__(self, name):
        return getattr(self.delegate, name)

    def commit(self):
        if self.barrier.commit_window == 'settle_before_commit':
            self.barrier.stop()
        result = self.delegate.commit()
        if self.barrier.commit_window == 'settle_commit_receipt_lost':
            self.barrier.stop()
        return result


class Barrier:
    def __init__(self, window, ready):
        self.window = window
        self.ready = ready
        self.commit_window = None

    def stop(self):
        os.write(int(os.environ['V25_CRASH_READY_FD']),
                 (json.dumps(self.ready, sort_keys=True) + '\n').encode())
        if os.read(int(os.environ['V25_CRASH_GO_FD']), 1) != b'g':
            raise RuntimeError('go pipe closed')
        raise RuntimeError('parent allowed the child to cross the crash boundary')


def _start(runtime, scope, window):
    from psycopg2.extras import Json
    response = runtime._rpc('SELECT v24.start(%s,NULL,%s,%s,%s)',
        (scope, Json({'messages': [{'role': 'user', 'content': 'synthetic'}],
                      'max_output_tokens': 64}),
         Json({'steps': 8, 'tool_calls': 0, 'tokens': 1000, 'wall_ms': 60000}),
         'v25-crash-' + window))
    if response.get('disposition') != 'committed':
        raise RuntimeError('crash fixture start failed')
    runtime._active_run = response['emitted'][0]
    return response['emitted']


def main():
    from v24.ui.control import AgentRuntime
    window = os.environ['V25_CRASH_WINDOW']
    restart = os.environ.get('V25_CRASH_RESTART') == '1'
    runtime = AgentRuntime(_environment(), adapter=CountingAdapter())
    try:
        if restart:
            scope = os.environ['V25_CRASH_SCOPE']
            runtime.worker.run_until_idle(scope, max_rounds=8)
            stats = runtime.worker.run_once(scope)
            print(json.dumps(dict(status='PASS', pid=os.getpid(),
                                  run_once=stats.progress)))
            return 0
        scope = runtime.create_scope('capture')
        run_id, effect_id = _start(runtime, scope, window)
        ready = dict(window=window, pid=os.getpid(), scope=scope, run=run_id,
                     effect=effect_id)
        barrier = Barrier(window, ready)
        if window in ('settle_before_commit', 'settle_commit_receipt_lost'):
            runtime.db.service = BarrierConnection(runtime.db.service, barrier)
        original_append = runtime.worker.journal.append
        targets = {'effect_prepared': 'effect_prepared',
                   'dispatch_started': 'dispatch_started',
                   'dispatch_finished': 'dispatch_finished',
                   'settlement_committed': 'settlement_committed'}
        def append(event_type, *args, **kwargs):
            record = original_append(event_type, *args, **kwargs)
            if event_type == 'dispatch_finished':
                barrier.commit_window = window
            if targets.get(window) == event_type:
                barrier.stop()
            return record
        runtime.worker.journal.append = append
        runtime.worker.run_once(scope)
        raise RuntimeError('window did not reach its durable barrier')
    finally:
        runtime.close()


if __name__ == '__main__':
    raise SystemExit(main())
