#!/usr/bin/env python3
"""M0 py→py seed-0 reachability for all six durable crash windows."""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v25.harness.common import EvidenceStore, cancellation_scope, clean_env, sha256
from v25.harness.fixture import PrivateFixture

WINDOWS = ('effect_prepared', 'dispatch_started', 'dispatch_finished',
           'settle_before_commit', 'settle_commit_receipt_lost', 'settlement_committed')


def _ready(fd, child, timeout=30):
    ready, _, _ = select.select([fd], [], [], timeout)
    if not ready:
        raise RuntimeError('crash child READY timeout')
    raw = os.read(fd, 65536)
    if not raw.endswith(b'\n'):
        raise RuntimeError('crash child READY framing')
    value = json.loads(raw)
    if value['pid'] != child.pid:
        raise RuntimeError('crash child PID mismatch')
    return value


def _environment(fixture, window, data, extra=None):
    from psycopg2.extensions import parse_dsn
    admin = parse_dsn(fixture.db.admin_dsn)
    service = parse_dsn(fixture.db.role_dsn('service'))
    environment = clean_env()
    environment['PYTHONPATH'] = str(ROOT)
    environment.update(
        V25_CRASH_HOST=admin['host'], V25_CRASH_PORT=str(admin['port']),
        V25_CRASH_DB=admin['dbname'], V25_CRASH_ADMIN=admin['user'],
        V25_CRASH_SERVICE=service['user'], V25_CRASH_WINDOW=window,
        V25_CRASH_DATA=str(data), V25_CRASH_CALLS=str(data / 'provider.calls'),
        V25_CRASH_BODY=str(data / 'provider-body.json'))
    if extra:
        environment.update(extra)
    return environment


def _launch(fixture, window, data, extra=None):
    ready_r, ready_w = os.pipe()
    go_r, go_w = os.pipe()
    environment = _environment(fixture, window, data)
    environment.update(V25_CRASH_READY_FD=str(ready_w), V25_CRASH_GO_FD=str(go_r))
    if extra:
        environment.update(extra)
    child = subprocess.Popen([sys.executable, str(ROOT / 'v25/harness/crash_child.py')],
                             cwd=ROOT, env=environment, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, pass_fds=(ready_w, go_r))
    os.close(ready_w)
    os.close(go_r)
    return child, ready_r, go_w


def _kill(child, ready_r, go_w, window):
    try:
        ready = _ready(ready_r, child)
        if ready['window'] != window:
            raise RuntimeError('wrong crash window')
        os.kill(child.pid, signal.SIGKILL)
        stdout, stderr = child.communicate(timeout=30)
        if child.returncode != -signal.SIGKILL:
            raise RuntimeError('child did not die from OS SIGKILL')
        return ready, sha256(stdout), sha256(stderr)
    finally:
        os.close(ready_r)
        os.close(go_w)
        if child.poll() is None:
            child.kill()
            child.communicate(timeout=30)


def _restart(fixture, window, data, scope):
    child = subprocess.Popen([sys.executable, str(ROOT / 'v25/harness/crash_child.py')],
                             cwd=ROOT, env=_environment(fixture, window, data, dict(
                                 V25_CRASH_RESTART='1', V25_CRASH_SCOPE=scope)),
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        stdout, stderr = child.communicate(timeout=90)
    finally:
        if child.poll() is None:
            child.kill()
            child.communicate(timeout=30)
    if child.returncode or not stdout.strip().endswith(b'}'):
        raise RuntimeError('restart failed: ' + type(child.returncode).__name__)
    report = json.loads(stdout.splitlines()[-1])
    if report.get('status') != 'PASS' or report['pid'] != child.pid:
        raise RuntimeError('restart receipt')
    return child.pid, sha256(stderr)


def _journal(store, window, phase, path):
    from v24.host.journal import HostJournal
    raw = path.read_bytes()
    journal = HostJournal.open(path)
    try:
        records = list(journal.records)
    finally:
        journal.close()
    store.write(f'{window}/{phase}-journal.jsonl', raw, raw=True)
    return dict(sha256=sha256(raw), records=len(records),
                events=[row['event_type'] for row in records])


def one(store, window):
    import psycopg2
    from psycopg2.extensions import parse_dsn
    with PrivateFixture() as fixture, tempfile.TemporaryDirectory(prefix='v25-crash-data-') as directory:
        data = Path(directory)
        data.chmod(0o700)
        maintenance = parse_dsn(fixture.db.maintenance_dsn)
        maintenance['dbname'] = fixture.db.name
        child, ready_r, go_w = _launch(fixture, window, data)
        ready, stdout_hash, stderr_hash = _kill(child, ready_r, go_w, window)
        initial = _journal(store, window, 'initial', data / 'journal.jsonl')
        initial_body = sha256((data / 'provider-body.json').read_bytes())
        if window == 'dispatch_started':
            with closing(psycopg2.connect(**maintenance)) as connection:
                with connection.cursor() as cursor:
                    cursor.execute("UPDATE v24.effects SET lease_until=now()-interval '1 second' "
                                   'WHERE effect_id=%s', (ready['effect'],))
                connection.commit()
        restart_pid, restart_stderr = _restart(fixture, window, data, ready['scope'])
        if restart_pid == child.pid:
            raise RuntimeError('restart PID was not new')
        final = _journal(store, window, 'restart', data / 'journal.jsonl')
        final_body = sha256((data / 'provider-body.json').read_bytes())
        calls = len((data / 'provider.calls').read_bytes()) if (data / 'provider.calls').exists() else 0
        with closing(psycopg2.connect(**maintenance)) as connection:
            with connection.cursor() as cursor:
                cursor.execute('SELECT status FROM v24.runs WHERE run_id=%s', (ready['run'],))
                run_status = cursor.fetchone()[0]
                cursor.execute('SELECT status FROM v24.effects WHERE effect_id=%s', (ready['effect'],))
                effect_status = cursor.fetchone()[0]
        expected_run = 'blocked_unknown' if window == 'dispatch_started' else 'completed'
        expected_effect = 'unknown' if window == 'dispatch_started' else 'succeeded'
        expected_calls = 0 if window == 'dispatch_started' else 1
        if (run_status, effect_status, calls, initial_body, final_body) != (
                expected_run, expected_effect, expected_calls, initial_body, initial_body):
            raise RuntimeError('crash convergence mismatch')
        report = dict(window=window, crashed='py', restarted='py', seed=0,
                      ready=ready, crashed_pid=child.pid, restart_pid=restart_pid,
                      signal='SIGKILL', returncode=-signal.SIGKILL,
                      initial_stderr_sha256=stderr_hash, restart_stderr_sha256=restart_stderr,
                      initial_stdout_sha256=stdout_hash,
                      initial_journal=initial, final_journal=final,
                      provider_calls_total=calls, second_external_call=calls > expected_calls,
                      initial_request_sha256=initial_body,
                      provider_request_sha256=final_body, request_unchanged=initial_body == final_body,
                      run_status=run_status, effect_status=effect_status, status='PASS')
        store.write(f'{window}/report.json', report)
        print('[passed] W5.crash.' + window, flush=True)
        return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence-dir', type=Path, required=True)
    parser.add_argument('--only', choices=WINDOWS)
    args = parser.parse_args(argv)
    store = EvidenceStore(args.evidence_dir)
    try:
        rows = [one(store, window) for window in ((args.only,) if args.only else WINDOWS)]
        report = dict(format='v25-crash-reachability', v=1, status='PASS',
                      full_matrix='py-py-seed-0-only', windows=rows)
        store.write('crash-result.json', report)
    except Exception as exc:
        print('[failed] crash probe: ' + type(exc).__name__, flush=True)
        return 1
    print(json.dumps(dict(status='PASS', windows=len(rows))))
    return 0


if __name__ == '__main__':
    with cancellation_scope():
        raise SystemExit(main())
