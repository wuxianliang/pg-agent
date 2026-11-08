#!/usr/bin/env python3
"""M0 capacity measurement: no thresholds, fresh owner process per sample."""
from __future__ import annotations

import argparse
from contextlib import closing
from dataclasses import asdict
import json
import math
import os
from pathlib import Path
import random
import resource
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v25.harness.common import EvidenceStore, cancellation_scope, clean_env, sha256
from v24.host.db import HostDB

WORKLOADS = ('single-final', 'tool-batch', 'no-io', 'finished-restart',
             *(f'fair-{scopes}-{profile}' for scopes in (1, 3, 16)
               for profile in ('blocked', 'manual', 'mixed')))


def _dsn(prefix):
    return (f"host={os.environ[prefix + '_HOST']} port={os.environ[prefix + '_PORT']} "
            f"dbname={os.environ[prefix + '_DB']} user={os.environ[prefix + '_USER']}")


def _child_env():
    from v24.ui.env import UiEnv
    data = Path(os.environ['V25_MEASURE_DATA'])
    return UiEnv(ROOT, data, os.environ['V25_MEASURE_DB'],
                 Path(os.environ['V25_MEASURE_HOST']), int(os.environ['V25_MEASURE_PORT']),
                 _dsn('V25_MEASURE_ADMIN'), _dsn('V25_MEASURE_ADMIN'),
                 _dsn('V25_MEASURE_SERVICE'), data / 'journal.jsonl', data / 'spawn',
                 (data / 'workspace').resolve(), (data / 'spill').resolve(),
                 (ROOT / 'v24/ui/skills').resolve())


def _quantiles(values):
    values = sorted(values)
    if not values:
        return None
    return dict(min=values[0], median=(values[14] + values[15]) / 2 if len(values) == 30
                else statistics.median(values),
                p95=values[math.ceil(len(values) * .95) - 1],
                max=values[-1])


def _setup(fixture, workload, seed, ordinal, data):
    from psycopg2.extras import Json
    from v24.ui.control import AgentRuntime
    from v24.ui.fake import ScriptedUiAdapter
    from v25.harness.capture import _environment
    runtime = AgentRuntime(_environment(fixture, data),
                           adapter=ScriptedUiAdapter([{'kind': 'final', 'text': 'done'}] * 32))
    rng = random.Random(seed)
    scopes = []
    effects = []
    try:
        fair = workload.startswith('fair-')
        count = int(workload.split('-')[1]) if fair else 1
        profile = workload.rsplit('-', 1)[-1] if fair else None
        for index in range(count):
            scope = runtime.create_scope('measure')
            scopes.append(scope)
            key = f'v25-measure-{workload}-{seed}-{ordinal}-{index}-{rng.getrandbits(64):016x}'
            if workload == 'single-final':
                continue
            if workload == 'tool-batch':
                from v24.ui import catalog
                runtime.install_tools(scope, catalog.families('measure', 'read'))
                owner = runtime.fiber_for(scope, 'v24.ui.pi_tools')
                response = runtime._rpc('SELECT v24.start(%s,%s,%s,%s,%s)',
                    (scope, owner, Json({'messages': [{'role': 'user', 'content': 'measure'}],
                                         'requires': [{'key': 'read'}], 'max_output_tokens': 512}),
                     Json({'steps': 8, 'tool_calls': 4, 'tokens': 10000, 'wall_ms': 60000}), key))
            else:
                response = runtime._rpc('SELECT v24.start(%s,NULL,%s,%s,%s)',
                    (scope, Json({'messages': [{'role': 'user', 'content': 'measure'}],
                                  'max_output_tokens': 64}),
                     Json({'steps': 8, 'tool_calls': 0, 'tokens': 1000, 'wall_ms': 60000}), key))
            if response.get('disposition') != 'committed':
                raise RuntimeError('measure setup start failed')
            runtime._active_run = response['emitted'][0]
            effects.append(response['emitted'][1])
            (data / 'workspace' / 'fixture.txt').write_text('measure')
        if workload == 'finished-restart':
            runtime.worker.crash_after = 'finished'
            try:
                runtime.worker.run_once(scopes[0])
            except Exception as exc:
                if type(exc).__name__ != 'HostCrash':
                    raise
        if fair and profile in ('blocked', 'manual', 'mixed'):
            targets = []
            if profile == 'blocked':
                targets = [(0, 'blocked')]
            elif profile == 'manual':
                targets = [(0, 'manual')]
            else:
                targets = [(index, ('host-business', 'blocked', 'manual')[index % 3])
                           for index in range(count)]
            for index, kind in targets:
                if kind == 'host-business':
                    # Leave real host_prepare effects ready beside the model effect.
                    from v24.ui import catalog
                    from v24.host.canonical import compact_json
                    for family in catalog.families('measure', 'read'):
                        plugin = catalog.build_plugin(family, runtime.env)
                        admitted = runtime._rpc('SELECT v24.install(%s,%s,%s,%s,%s)',
                            (scopes[index], None, compact_json(catalog.manifest(family)),
                             bytes.fromhex(plugin.artifact_digest), f'v25-mixed-{seed}-{ordinal}-{index}-' + family.identity))
                        if admitted.get('disposition') != 'committed':
                            raise RuntimeError('mixed host fixture install failed')
                    continue
                claimed = runtime.db.claim(effects[index], 300000)
                from v24.host.journal import request_digest
                effect = runtime.db.host_effect(effects[index])['effect']
                runtime.journal.append('dispatch_started', effects[index],
                                       request_digest(effect['request']), {'kind': 'model_call'},
                                       run_id=effect['run_id'], claim=claimed['claim'])
                if kind == 'manual':
                    import psycopg2
                    from psycopg2.extensions import parse_dsn
                    params = parse_dsn(fixture.db.maintenance_dsn)
                    params['dbname'] = fixture.db.name
                    with closing(psycopg2.connect(**params)) as connection:
                        with connection.cursor() as cursor:
                            cursor.execute("UPDATE v24.effects SET replay_policy='manual', "
                                           "lease_until=now()-interval '1 second' WHERE effect_id=%s",
                                           (effects[index],))
                        connection.commit()
        return scopes, effects
    finally:
        runtime.close()


class CountingDB(HostDB):
    def __init__(self, control, service):
        super().__init__(control, service)
        self.rpc = []
        self.logical_bytes = 0
        self.enabled = True

    def _call(self, conn, sql, params, *, many=False, scalar=False):
        from v25.harness.capture import lossless
        from v25.harness.common import canonical
        if not self.enabled:
            return super()._call(conn, sql, params, many=many, scalar=scalar)
        started = time.monotonic_ns()
        try:
            result = super()._call(conn, sql, params, many=many, scalar=scalar)
        finally:
            elapsed = time.monotonic_ns() - started
            operation = sql.split('(', 1)[0].replace('SELECT ', '')
            self.rpc.append(dict(operation=operation, elapsed_ns=elapsed))
            self.logical_bytes += len(canonical(lossless(params)))
        self.logical_bytes += len(canonical(lossless(result)))
        return result


def _child(workload, scopes):
    from v24.ui.control import AgentRuntime
    from v24.ui.fake import ScriptedUiAdapter
    from v24.host import line_json
    from v25.harness.capture import _batch_adapter, _start
    from v25.harness.network_guard import guarded_command
    from dataclasses import replace
    from v24.host.worker import RoundStats
    env = _child_env()
    if workload == 'no-io':
        adapter = None
    elif workload == 'tool-batch':
        adapter = _batch_adapter()
    else:
        adapter = ScriptedUiAdapter([{'kind': 'final', 'text': 'done'}] * 32)
    from unittest.mock import patch
    init_started = time.monotonic_ns()
    with patch('v24.ui.control.HostDB', CountingDB):
        runtime = AgentRuntime(env, adapter=adapter)
    if workload.startswith('fair-') and workload.endswith('-mixed'):
        from v24.ui import catalog
        # Approval is per install key, shared across scopes; duplicate approvals
        # for identical five-part keys are intentionally rejected by the registry.
        for family in catalog.families('measure', 'read'):
            runtime.plugins[(scopes[0], family.identity)] = catalog.build_plugin(family, env)
        runtime._refresh_registry()
    if workload == 'tool-batch':
        runtime.rehydrate(scopes[0], 'measure', str(env.workspace_root), 'read')
    counters = dict(spawn_attempts=0, spawn_success=0, provider_requests=0,
                    host_requests=0, host_success=0,
                    provider_bytes=0, backend_stdin=0, backend_stdout=0, backend_stderr=0)
    original_resource = runtime.worker.resource_handler
    def resource_handler(effect):
        counters['host_requests'] += 1
        result = original_resource(effect)
        counters['host_success'] += int(result[0] == 'success')
        return result
    runtime.worker.resource_handler = resource_handler
    original_process = line_json.run_process
    def process(spec):
        counters['spawn_attempts'] += 1
        counters['backend_stdin'] += len(spec.stdin)
        # sandbox-exec cannot re-enter sandbox_init from a sandboxed process.
        # This backend inherits the actual owner's deny-network profile; spec.env still
        # strips every PG/provider credential. Only the private PG Unix socket is allowed.
        inherited_profile = os.environ.get('V25_MEASURE_PROFILE_SHA256')
        if not inherited_profile:
            raise RuntimeError('measurement child has no bound OS guard')
        counters.setdefault('guard_profiles', []).append(inherited_profile)
        result = original_process(spec)
        counters['spawn_success'] += 1
        counters['backend_stdout'] += len(result.stdout)
        counters['backend_stderr'] += len(result.stderr)
        return result
    original_send = adapter.send if adapter is not None else None
    if adapter is not None:
        def send(prepared):
            from v25.harness.common import canonical
            counters['provider_requests'] += 1
            counters['provider_bytes'] += len(canonical(prepared.body))
            return original_send(prepared)
        adapter.send = send
    journal = env.journal_path
    before_bytes = journal.stat().st_size if journal.exists() else 0
    before_lines = len(journal.read_bytes().splitlines()) if journal.exists() else 0
    total = RoundStats()
    setup_rpc = list(runtime.db.rpc)
    if workload != 'finished-restart':
        runtime.db.rpc.clear()
        runtime.db.logical_bytes = 0
    started = init_started if workload == 'finished-restart' else time.monotonic_ns()
    infrastructure_ns = 0
    with patch('v24.host.line_json.run_process', process):
        if workload == 'single-final':
            original_rpc = runtime._rpc
            def counted_start(statement, params=()):
                from v25.harness.capture import lossless
                from v25.harness.common import canonical
                begin = time.monotonic_ns()
                result = original_rpc(statement, params)
                runtime.db.rpc.append(dict(operation=statement.split('(', 1)[0].replace('SELECT ', ''),
                                           elapsed_ns=time.monotonic_ns() - begin))
                runtime.db.logical_bytes += len(canonical(lossless(params))) + len(canonical(lossless(result)))
                return result
            runtime._rpc = counted_start
            _start(runtime, scopes[0], 'measure-child-start')
        if workload.startswith('fair-'):
            total = runtime.worker.run_scopes_until_idle(scopes, 16 * len(scopes))
        else:
            for _ in range(16):
                one = runtime.worker.run_once(scopes[0])
                total.merge(one)
                audit_start = time.monotonic_ns()
                runtime.db.enabled = False
                run = runtime.db.host_runs(scopes[0])['items'][0]
                runtime.db.enabled = True
                infrastructure_ns += time.monotonic_ns() - audit_start
                if run['status'] in ('completed', 'failed', 'blocked_unknown', 'cancelled'):
                    break
    elapsed = time.monotonic_ns() - started - infrastructure_ns
    rpc = list(runtime.db.rpc)
    logical_bytes = runtime.db.logical_bytes
    runtime.db.enabled = False
    if workload == 'tool-batch' and (counters['spawn_attempts'] != 3
                                     or counters['provider_requests'] != 2):
        raise RuntimeError('tool batch did not execute three tools and one continuation')
    if workload.startswith('fair-') and workload.endswith('-blocked') and total.orphan_blocked < 1:
        raise RuntimeError('blocked workload has no live orphan')
    after_bytes = journal.stat().st_size if journal.exists() else 0
    after_lines = len(journal.read_bytes().splitlines()) if journal.exists() else 0
    statuses = []
    for scope in scopes:
        statuses.extend(row['status'] for row in runtime.db.host_runs(scope)['items'])
    validate_sample(workload, counters, total)
    runtime.close()
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    stats = asdict(total)
    stats['manual_debt_ids'] = sorted(stats['manual_debt_ids'])
    terminal = sum(status in ('completed', 'failed', 'blocked_unknown', 'cancelled')
                   for status in statuses)
    seconds = elapsed / 1e9
    return dict(format='v25-measure-sample', v=1, workload=workload,
                elapsed_ns=elapsed, infrastructure_ns=infrastructure_ns, setup_rpc=setup_rpc,
                invariants_verified=True, peak_rss_bytes=usage if sys.platform == 'darwin' else usage * 1024,
                rss_os=sys.platform, rss_unit='bytes',
                terminal_runs=terminal, statuses=statuses,
                throughput=dict(terminal_runs_s=terminal / seconds,
                                settled_effects_s=total.settled / seconds,
                                visits_s=total.scope_visits / seconds),
                stats=stats, rpc=rpc, logical_rpc_bytes=logical_bytes,
                journal_appends=after_lines - before_lines,
                journal_bytes=after_bytes - before_bytes,
                **counters)


def validate_sample(workload, counters, total):
    if workload in ('no-io', 'finished-restart'):
        if counters['spawn_attempts'] or counters['provider_requests']:
            raise RuntimeError('no-call workload performed external dispatch')
    if workload.endswith('-manual') and not total.manual_debt_ids:
        raise RuntimeError('manual workload has no manual debt')
    if workload.startswith('fair-') and workload.endswith('-mixed'):
        count = int(workload.split('-')[1])
        expected_host = 2 * math.ceil(count / 3)
        if (counters['host_requests'] != expected_host or counters['host_success'] != expected_host
                or counters['provider_requests'] != math.ceil(count / 3)):
            raise RuntimeError('mixed workload did not execute host and business effects')
        if count >= 3 and (not total.manual_debt_ids or not total.orphan_blocked):
            raise RuntimeError('mixed workload missing blocked/manual facts')
    if workload == 'finished-restart' and not total.reconciled:
        raise RuntimeError('restart did not reconcile')


def _parent_environment(fixture, data, workload):
    from psycopg2.extensions import parse_dsn
    admin = parse_dsn(fixture.db.admin_dsn)
    service = parse_dsn(fixture.db.role_dsn('service'))
    environment = clean_env()
    environment['PYTHONPATH'] = str(ROOT)
    values = dict(V25_MEASURE_HOST=admin['host'], V25_MEASURE_PORT=str(admin['port']),
                  V25_MEASURE_DB=admin['dbname'], V25_MEASURE_ADMIN_USER=admin['user'],
                  V25_MEASURE_SERVICE_USER=service['user'], V25_MEASURE_DATA=str(data),
                  V25_MEASURE_WORKLOAD=workload)
    environment.update(values)
    environment.update(V25_MEASURE_ADMIN_HOST=admin['host'], V25_MEASURE_ADMIN_PORT=str(admin['port']),
                       V25_MEASURE_ADMIN_DB=admin['dbname'],
                       V25_MEASURE_SERVICE_HOST=service['host'], V25_MEASURE_SERVICE_PORT=str(service['port']),
                       V25_MEASURE_SERVICE_DB=service['dbname'])
    return environment


def _sample(fixture, workload, seed, ordinal, warmup, store):
    with tempfile.TemporaryDirectory(prefix='v25-measure-sample-') as directory:
        data = Path(directory)
        data.chmod(0o700)
        scopes, _ = _setup(fixture, workload, seed, ordinal, data)
        environment = _parent_environment(fixture, data, workload)
        command = [sys.executable, str(ROOT / 'v25/harness/measure.py'), '--child',
                   '--workload', workload, '--scopes', *scopes]
        from v25.harness.network_guard import guarded_command
        socket_path = Path(environment['V25_MEASURE_HOST']) / ('.s.PGSQL.' + environment['V25_MEASURE_PORT'])
        guarded = guarded_command(command, environment, [socket_path])
        guarded.environment['V25_MEASURE_PROFILE_SHA256'] = guarded.profile_sha256
        from v25.harness.probes import bounded_command
        execution = bounded_command(guarded.argv, guarded.environment, cwd=ROOT,
                                    timeout=180, store=store, cancel_grace=25)
        if execution['exit'] or execution['timeout'] or not execution['stdout'].strip().endswith('}'):
            raise RuntimeError('measurement child failed: ' + workload + ': ' + execution['stderr'][-1000:])
        report = json.loads(execution['stdout'].splitlines()[-1])
        report.update(seed=seed, ordinal=ordinal, warmup=warmup,
                      execution_guard_profile_sha256=guarded.profile_sha256,
                      stderr_sha256=sha256(execution['stderr'].encode()))
        store.write(f'samples/{workload}/seed-{seed}/{ordinal}.json', report)
        return report


def measure_suite(store, workload, seeds, warmup, samples):
    from v25.harness.fixture import PrivateFixture
    rows = []
    for seed in seeds:
        for ordinal in range(warmup + samples):
            with PrivateFixture() as fixture:
                rows.append(_sample(fixture, workload, seed, ordinal,
                                    ordinal < warmup, store))
            print(f'[measured] {workload} seed={seed} ordinal={ordinal}', flush=True)
    reports = []
    for seed in seeds:
        selected = [row for row in rows if row['seed'] == seed and not row['warmup']]
        if len(selected) != samples:
            raise RuntimeError('missing measurement samples')
        rpc_names = sorted({rpc['operation'] for row in selected for rpc in row['rpc']})
        reports.append(dict(
            workload=workload, seed=seed, warmup=warmup, samples=samples,
            elapsed_ns=_quantiles([row['elapsed_ns'] for row in selected]),
            peak_rss_bytes=max(row['peak_rss_bytes'] for row in selected),
            terminal_runs=sum(row['terminal_runs'] for row in selected),
            throughput=dict(
                terminal_runs_s=sum(row['terminal_runs'] for row in selected) /
                                sum(row['elapsed_ns'] for row in selected) * 1e9,
                settled_effects_s=sum(row['stats']['settled'] for row in selected) /
                                  sum(row['elapsed_ns'] for row in selected) * 1e9,
                visits_s=sum(row['stats']['scope_visits'] for row in selected) /
                         sum(row['elapsed_ns'] for row in selected) * 1e9),
            rpc_calls=sum(len(row['rpc']) for row in selected),
            rpc_latency_ns={name: _quantiles([rpc['elapsed_ns'] for row in selected
                                              for rpc in row['rpc'] if rpc['operation'] == name])
                            for name in rpc_names},
            logical_rpc_bytes=sum(row['logical_rpc_bytes'] for row in selected),
            journal_appends=sum(row['journal_appends'] for row in selected),
            journal_bytes=sum(row['journal_bytes'] for row in selected),
            spawn_attempts=sum(row['spawn_attempts'] for row in selected),
            spawn_success=sum(row['spawn_success'] for row in selected),
            provider_requests=sum(row['provider_requests'] for row in selected),
            host_requests=sum(row['host_requests'] for row in selected),
            host_success=sum(row['host_success'] for row in selected),
            provider_bytes=sum(row['provider_bytes'] for row in selected),
            backend_stdin=sum(row['backend_stdin'] for row in selected),
            backend_stdout=sum(row['backend_stdout'] for row in selected),
            backend_stderr=sum(row['backend_stderr'] for row in selected),
            residual_statuses={status: sum(row['statuses'].count(status) for row in selected)
                               for status in sorted({status for row in selected for status in row['statuses']})},
            invariants_verified=all(row['invariants_verified'] for row in selected),
            execution_guard_profiles=sorted({row['execution_guard_profile_sha256'] for row in selected}),
            thresholds=None))
    document = dict(format='v25-capacity-measurement', v=1, status='PASS',
                    workload=workload, seeds=seeds, warmup=warmup, samples=samples,
                    reports=reports, performance_thresholds=False)
    store.write('measurement-report.json', document)
    return document


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--child', action='store_true')
    parser.add_argument('--workload', choices=WORKLOADS, required=True)
    parser.add_argument('--scopes', nargs='*')
    parser.add_argument('--seeds', default='0,1,25')
    parser.add_argument('--warmup', type=int, default=5)
    parser.add_argument('--samples', type=int, default=30)
    parser.add_argument('--evidence-dir', type=Path)
    args = parser.parse_args(argv)
    if args.child:
        report = _child(args.workload, args.scopes)
        print(json.dumps(report))
        return 0
    if not args.evidence_dir:
        parser.error('--evidence-dir is required outside --child')
    seeds = [int(value) for value in args.seeds.split(',')]
    store = EvidenceStore(args.evidence_dir)
    try:
        report = measure_suite(store, args.workload, seeds, args.warmup, args.samples)
    except Exception as exc:
        print('[failed] measurement: ' + type(exc).__name__, flush=True)
        return 1
    print(json.dumps(dict(status='PASS', workload=args.workload,
                          measured=sum(row['samples'] for row in report['reports']))))
    return 0


if __name__ == '__main__':
    with cancellation_scope():
        raise SystemExit(main())
