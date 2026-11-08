"""W6 observed-Python defect traces and closed expected-Rust constraints."""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v25.harness.common import EvidenceStore, cancellation_scope, sha256

DELTA_IDS = ('D-LEASE', 'D-RECOVER', 'D-TOKEN', 'D-NOIO', 'D-ERROR', 'D-TOOLLEASE')


def _token(item):
    return {'attempt': item['attempt_no'], 'fence': item['fence'], 'owner': item['claim_owner']}


def d_lease():
    from v24.host.test_worker_phases import rig
    from v24.host.worker import _NOTHING, PendingDispatch
    worker, scope, item, db, journal, adapter, calls = rig()
    token = _token(item)
    item['status'] = 'claimed'
    item['lease_until'] = datetime.now(timezone.utc) + timedelta(days=1)
    db.effects[item['effect_id']] = item
    plus = worker.lease_ok(item['effect_id'], token, 1)
    item['lease_until'] = datetime.now(timezone.utc) - timedelta(days=1)
    db.effects[item['effect_id']] = item
    minus = worker.lease_ok(item['effect_id'], token, 1)
    if not plus or minus:
        raise AssertionError('wall clock flip did not occur')
    rows = []
    for path in ('resume_prepared', 'prepare_model', 'lease_ok'):
        for required in (5000, 5001, 6000):
            for remaining in (required - 1, required, required + 1):
                worker, scope, item, db, journal, adapter, calls = rig()
                token = _token(item)
                item['status'] = 'claimed'
                db.effects[item['effect_id']] = item
                db.remaining_lease_ms = lambda _lease, value=remaining: value
                adapter.timeout_s = (required - 5000) / 1000
                if path == 'lease_ok':
                    admitted = worker.lease_ok(item['effect_id'], token, (required - 5000) / 1000)
                    expected = remaining >= required
                elif path == 'prepare_model':
                    admitted = isinstance(worker._prepare_model(item['effect_id'], item, token, '0' * 64), PendingDispatch)
                    expected = remaining >= required
                else:
                    journal.append('effect_prepared', item['effect_id'], '0' * 64,
                                   {'kind': item['kind']}, claim=token)
                    admitted = worker._resume_prepared(scope) is not _NOTHING
                    expected = remaining > required
                if admitted != expected:
                    raise AssertionError((path, required, remaining, admitted, expected))
                rows.append(dict(path=path, required=required, remaining=remaining,
                                 admitted=admitted, expected=expected))
    return dict(wall_clock_24h=dict(plus_24h=plus, minus_24h=minus), boundaries=rows)


def d_recover():
    from uuid import UUID
    from v24.host.db import HostContractError
    from v24.host.test_worker_phases import rig
    rows = []
    for mode in ('legacy', 'fair'):
        for applied_count, has_more in ((0, False), (16, True)):
            worker, scope, item, db, journal, adapter, calls = rig()
            item['status'] = 'claimed'
            item.update(attempt_no=1, fence=1, claim_owner='original')
            item['lease_until'] = datetime.now(timezone.utc) - timedelta(days=1)
            db.effects[item['effect_id']] = item
            applied = [dict(effect_id=str(UUID(int=index + 1)), kind='model_call',
                            action='reset_ready') for index in range(applied_count)]
            db.recover = lambda *args: {'v': 1, 'disposition': 'committed', 'recovery': {
                'scope_id': scope, 'limit': 16, 'candidates': [], 'applied': applied,
                'skipped': [], 'manual_debt': 0, 'has_more': has_more}}
            stats = worker.run_scopes_until_idle([scope], 1) if mode == 'fair' else worker.run_once(scope)
            expected_applied = applied_count if mode == 'fair' else 0
            expected_settled = 0 if mode == 'fair' else 1
            if (stats.recovered, stats.settled, stats.recovery_applied) != (
                    1, expected_settled, expected_applied):
                raise AssertionError((mode, applied_count, stats))
            rows.append(dict(mode=mode, applied=applied_count, has_more=has_more,
                             recovered=stats.recovered, settled=stats.settled,
                             recovery_applied=stats.recovery_applied,
                             recovery_has_more=stats.recovery_has_more,
                             recover_seq=worker.recover_seq))
    worker, scope, item, db, journal, adapter, calls = rig()
    db.recover = lambda *args: {'v': 1, 'error': {'code': 'unauthorized'}}
    if worker._recover(scope) != 0:
        raise AssertionError('domain error counted as progress')
    rows.append(dict(mode='legacy', domain_error=True, recovered=0, settled=0,
                     recover_seq=worker.recover_seq))
    for kind, response in (
            ('manual_only', {'v': 1, 'disposition': 'committed', 'recovery': {
                'scope_id': None, 'limit': 16, 'candidates': [], 'applied': [],
                'skipped': [], 'manual_debt': 1, 'has_more': False}}),
            ('malformed', {'v': 1, 'disposition': 'committed'}),
            ('duplicate', {'v': 1, 'disposition': 'committed', 'recovery': {
                'scope_id': None, 'limit': 16, 'candidates': [],
                'applied': [dict(effect_id=str(UUID(int=1)), kind='model_call', action='reset_ready'),
                            dict(effect_id=str(UUID(int=1)), kind='model_call', action='reset_ready')],
                'skipped': [], 'manual_debt': 0, 'has_more': False}})):
        worker, scope, item, db, journal, adapter, calls = rig()
        if response.get('recovery'):
            response['recovery']['scope_id'] = scope
        db.recover = lambda *args, response=response: response
        if kind == 'manual_only':
            recovery = worker._fair_recover(scope)
            rows.append(dict(mode='fair', kind=kind, manual_debt=recovery['manual_debt'],
                             applied=len(recovery['applied']), has_more=recovery['has_more']))
            continue
        legacy = worker._recover(scope)
        try:
            worker._fair_recover(scope)
        except HostContractError as exc:
            fair = str(exc)
        else:
            fair = 'accepted'
        if legacy != 1 or fair == 'accepted':
            raise AssertionError((kind, legacy, fair))
        rows.append(dict(mode='legacy_and_fair', kind=kind, legacy_recovered=legacy,
                         fair_error=fair))
    return dict(cases=rows, no_op_assignment='if self.recover_seq == 0: self.recover_seq = 0')


def d_token():
    from v24.host.test_worker_phases import rig
    from v24.host.journal import request_digest
    rows = []
    for changed in (False, True):
        worker, scope, item, db, journal, adapter, calls = rig()
        original = dict(attempt=1, fence=1, owner='original')
        outcome = {'class': 'success', 'body': {'kind': item['kind'], 'result': {'final': {'text': 'done'}}}}
        item['status'] = 'claimed'
        item['attempt_no'] = 2 if changed else 1
        item['fence'] = 2 if changed else 1
        item['claim_owner'] = 'replacement' if changed else 'original'
        db.effects[item['effect_id']] = item
        journal.append('dispatch_finished', item['effect_id'], request_digest(item['request']),
                       {'outcome': outcome}, claim=original)
        claimed_snapshot = deepcopy(item)
        settled = worker._reconcile(scope)
        marker = journal.last('settlement_committed', item['effect_id'])
        fair_worker, fair_scope, fair_item, fair_db, fair_journal, fair_adapter, fair_calls = rig()
        fair_scope = scope
        fair_item.update(claimed_snapshot)
        fair_item['lease_until'] = datetime.now(timezone.utc) + timedelta(days=1)
        fair_db.effects[fair_item['effect_id']] = fair_item
        original_settle = fair_db.settle
        fair_db.settle = lambda *args: dict(original_settle(*args), emitted=[], revision=0)
        fair_journal.append('dispatch_finished', fair_item['effect_id'], request_digest(fair_item['request']),
                            {'outcome': outcome}, claim=original)
        fair_count, fair_progress = fair_worker._fair_reconcile(fair_scope)
        rows.append(dict(changed=changed, legacy_settled=settled,
                         legacy_claim=marker['claim'], stored_claim=original,
                         fair_reconciled=fair_count, fair_progressed=fair_progress,
                         settle_rpc_count=db.rpc_log.count('advance')))
    for same in (True, False):
        worker, scope, item, db, journal, adapter, calls = rig()
        original = dict(attempt=1, fence=1, owner='original')
        outcome = {'class': 'success', 'body': {'kind': item['kind'], 'result': {'final': {'text': 'done'}}}}
        item['status'] = 'succeeded'
        item['outcome'] = outcome if same else {'class': 'failure', 'body': {'kind': item['kind'], 'result': {}}}
        db.effects[item['effect_id']] = item
        journal.append('dispatch_finished', item['effect_id'], request_digest(item['request']),
                       {'outcome': outcome}, claim=original)
        worker._reconcile(scope)
        marker = journal.last('settlement_committed', item['effect_id'])
        rows.append(dict(terminal=True, same_outcome=same,
                         conflict=marker['payload']['conflict'],
                         reason=marker['payload']['reason']))
    return dict(cases=rows)


def d_noio():
    from v24.host.deepseek import AdapterFailure
    from v24.host.test_worker_phases import rig
    from v25.harness.common import canonical
    rows = []
    for reason in ('adapter_absent', 'preflight', 'build', 'missing_parent',
                   'lease_insufficient', 'settle_receipt_lost'):
        for fair in (False, True):
            kind = 'tool_call' if reason == 'missing_parent' else 'model_call'
            worker, scope, item, db, journal, adapter, calls = rig(
                kind, adapter=reason != 'adapter_absent')
            before = None
            if reason == 'preflight':
                adapter.failure = {'class': 'preflight'}
            elif reason == 'build':
                adapter.failure = AdapterFailure('build')
            elif reason == 'missing_parent':
                journal.records.clear()
            elif reason == 'lease_insufficient':
                db.remaining_lease_ms = lambda _lease: 1
            elif reason == 'settle_receipt_lost':
                db.settle = lambda *args: {'v': 1, 'error': {'code': 'stale_claim'}}
            if fair:
                db.host_run_pins = lambda *args: {
                    'v': 1, 'items': [], 'limit': 64, 'has_more': False, 'next_cursor': None}
            if fair and reason != 'settle_receipt_lost':
                original_settle = db.settle
                db.settle = lambda *args: dict(original_settle(*args), emitted=[], revision=0)
            if adapter is not None and reason != 'build':
                before = canonical(adapter.build(item, None, []).body)
            stats = worker.run_scopes_until_idle([scope], 1) if fair else worker.run_once(scope)
            after = canonical(adapter.build(item, None, []).body) if before is not None else None
            if before is not None and before != after:
                raise AssertionError('next provider request changed after no-I/O outcome')
            if reason != 'settle_receipt_lost' and adapter is not None and adapter.calls:
                raise AssertionError((reason, 'provider call unexpectedly observed'))
            if reason in ('adapter_absent', 'preflight', 'build', 'missing_parent', 'lease_insufficient') and calls:
                raise AssertionError((reason, 'tool spawn unexpectedly observed'))
            rows.append(dict(reason=reason, fair=fair,
                             prepared=journal.has('effect_prepared', item['effect_id']),
                             started=journal.has('dispatch_started', item['effect_id']),
                             finished=journal.has('dispatch_finished', item['effect_id']),
                             settled=journal.has('settlement_committed', item['effect_id']),
                             provider_calls=len(adapter.calls) if adapter is not None else 0,
                             spawn_count=len(calls), next_request_unchanged=before == after,
                             stats=stats))
    return dict(cases=rows,
                crash_windows=['effect_prepared', 'dispatch_finished', 'settle_receipt_lost'],
                real_pg_trace_ref='prompt-exports/v25-m0-w3-suite-20261108-06/no-io-seed-0-repeat-0/raw-tape.json')


def d_error():
    from v24.host.test_worker_phases import rig
    rows = []
    for stage in ('build', 'send', 'interpret', 'bad_return', 'journal_write', 'db_settle'):
        worker, scope, item, db, journal, adapter, calls = rig()
        if stage in ('build', 'send', 'interpret'):
            def fail(*args):
                raise ValueError('synthetic_' + stage)
            setattr(adapter, stage, fail)
        elif stage == 'bad_return':
            adapter.interpret = lambda *args: None
        elif stage == 'journal_write':
            original_append = journal.append
            def append(event_type, *args, **kwargs):
                if event_type == 'dispatch_finished':
                    raise OSError('synthetic_journal_write')
                return original_append(event_type, *args, **kwargs)
            journal.append = append
        else:
            db.settle = lambda *args: (_ for _ in ()).throw(OSError('synthetic_db_settle'))
        try:
            worker.run_once(scope)
        except (ValueError, TypeError, AttributeError, OSError) as exc:
            error = type(exc).__name__
        else:
            error = None
        rows.append(dict(stage=stage, exception=error,
                         started=journal.has('dispatch_started', item['effect_id']),
                         finished=journal.has('dispatch_finished', item['effect_id']),
                         settled=journal.has('settlement_committed', item['effect_id']),
                         raw_response_available=stage in ('send', 'interpret', 'bad_return',
                                                         'journal_write', 'db_settle'),
                         claim_status=item['status']))
        if error is None:
            raise AssertionError((stage, 'unexpectedly swallowed'))
    return dict(cases=rows,
                owner_rule='DB/journal/invariant failures stop the owner; unknown is never retried')


def d_toollease():
    from v24.host.test_worker_phases import rig
    rows = []
    for kind in ('tool_call', 'inspect_resource', 'host_prepare', 'host_release'):
        worker, scope, item, db, journal, adapter, calls = rig(kind)
        item['status'] = 'claimed'
        item['lease_until'] = datetime.now(timezone.utc) - timedelta(days=1)
        db.effects[item['effect_id']] = item
        token = _token(item)
        lease_ok = worker.lease_ok(item['effect_id'], token, 1)
        worker._execute_dispatch(item['effect_id'], item, token, '0' * 64)
        rows.append(dict(kind=kind, lease_ok=lease_ok, handler_calls=len(calls),
                         worker_lease_check_present=False))
    return dict(cases=rows, v2_boundary='v24/host/plugins.py:164-179 requires remaining >= timeout_ms + 5000')


def d_toollease_v2():
    from unittest.mock import patch
    from v25.harness.fixture import PrivateFixture
    from v25.harness.capture import _environment
    from v24.host.line_json import Invocation
    from v24.ui.control import AgentRuntime
    from v24.ui import catalog
    from psycopg2.extras import Json
    import tempfile
    rows = []
    with PrivateFixture() as fixture, tempfile.TemporaryDirectory(prefix='v25-toollease-') as directory:
        env = _environment(fixture, Path(directory))
        runtime = AgentRuntime(env)
        scope = runtime.create_scope('capture')
        runtime.install_tools(scope, catalog.families('capture', 'read'))
        owner = runtime.fiber_for(scope, 'v24.ui.pi_tools')
        started = runtime._rpc('SELECT v24.start(%s,%s,%s,%s,%s)',
            (scope, owner, Json({'messages': [{'role': 'user', 'content': 'synthetic'}],
                                 'requires': [{'key': 'read'}], 'max_output_tokens': 64}),
             Json({'steps': 4, 'tool_calls': 1, 'tokens': 1000, 'wall_ms': 60000}), 'v25-toollease'))
        run_id = started['emitted'][0]
        install = next(row for row in runtime.db.host_scope_installs(scope, None, 64)['items']
                       if row['identity'] == 'v24.ui.pi_tools')
        pin = runtime.db.host_run_pins(run_id, None, 64)['items'][0]
        entry = next(row for row in runtime.dispatcher.registry.entries
                     if row.identity == 'v24.ui.pi_tools')
        binding = runtime.dispatcher.registry.match_tool(install, pin, 'read')
        if binding.entry != entry:
            raise AssertionError('tool lease fixture selected wrong adapter')
        required = 10000
        for remaining in (required - 1, required, required + 1):
            effect = {'effect_id': started['emitted'][1], 'lease_until': 'synthetic'}
            runtime.db.remaining_lease_ms = lambda _value, current=remaining: current
            calls = []
            value = {'text': 'synthetic', 'truncated': False, 'spill_path': ''}
            invocation = Invocation('success', {'value': value, 'meta': {}}, True, None, 0, 1, 123, b'', b'')
            def fake_run(*args, **kwargs):
                calls.append(True)
                return invocation
            with patch('v24.host.plugins.line_json.run', fake_run):
                outcome = runtime.dispatcher._tool_v2(effect, entry, install, pin, 'read', {'path': 'fixture.txt'})
            rows.append(dict(required=required, remaining=remaining,
                             outcome_class=outcome['class'],
                             reason=(outcome.get('result') or {}).get('output', {}).get('error', {}).get('code'),
                             spawn_count=len(calls)))
    expected = ((False, 'lease_insufficient', 0), (True, None, 1), (True, None, 1))
    actual = tuple((row['outcome_class'] == 'success', row['reason'], row['spawn_count'])
                   for row in rows)
    if actual != expected:
        raise AssertionError(('v2 lease boundary', actual))
    runtime.close()
    return dict(cases=rows)


def expected_delta(delta_id, scenario_input):
    common = dict(delta_id=delta_id, scenario_input=scenario_input,
                  global_ignore=False, seventh_delta='block_and_require_named_revision')
    if delta_id not in DELTA_IDS:
        raise ValueError('unknown_delta')
    constraints = {
        'D-LEASE': dict(time_source='database_clock', preserve_existing_operators=True,
                        no_wall_clock_fallback=True),
        'D-RECOVER': dict(command_is_not_progress=True, count_applied_envelope=True,
                          manual_debt_has_more_preserved=True),
        'D-TOKEN': dict(settle_original_token_only=True, conflict_records_no_new_io=True,
                        current_token_must_not_settle_old_outcome=True),
        'D-NOIO': dict(always_write_dispatch_finished=True, no_http_spawn=True,
                       preserve_next_provider_request_bytes=True),
        'D-ERROR': dict(catch_all_adapter_failures=True, fail_stop_owner_on_invariant_error=True,
                        preserve_original_outcome_classification=True),
        'D-TOOLLEASE': dict(check_immediately_before_spawn=True, required='timeout_ms+5000',
                            equal_boundary_admits=True, stale_sample_zero_spawn=True),
    }
    return dict(**common, expected_rust=constraints[delta_id])


def build_rules(traces):
    from v25.harness.common import canonical
    changes = {
        'D-LEASE': [dict(event='db.lease_sample', field_path='/result',
                         before='host_datetime_now_minus_lease_until',
                         after='conservative_database_clock_bound',
                         constraint='preserve_path_operators_and_int_or_ceil_rounding')],
        'D-RECOVER': [dict(event='worker.round_stats', field_path='/settled',
                           before='previous_settled+recovery_command_count',
                           after='previous_settled+actual_settlement_count',
                           constraint='applied_and_has_more_change_only_through_actual_recovery_envelope')],
        'D-TOKEN': [dict(event='journal.settlement_conflict', field_path='/claim',
                         before='current_database_claim_on_legacy_token_change',
                         after='original_journal_claim',
                         constraint='zero_old_outcome_settle_under_replacement_token_and_zero_new_io')],
        'D-NOIO': [dict(event='journal.after_effect_prepared.before_settle',
                        field_path='/dispatch_finished',
                        before='absent_in_legacy_no_io',
                        after='present_with_kind_outcome_no_io_true',
                        constraint='append_only_same_effect_original_token_and_digest')],
        'D-ERROR': [dict(event='journal.after_adapter_exception',
                         field_path='/dispatch_finished/outcome',
                         before='missing_for_uncaught_build_send_interpret_exception',
                         after='classified_original_outcome_or_fail_stop_owner',
                         constraint='no_exception_reclassification_as_known_not_sent_and_no_retry_unknown')],
        'D-TOOLLEASE': [dict(event='process.before_spawn',
                             field_path='/lease_check',
                             before='absent_in_worker_tool_and_resource_paths',
                             after='fresh_sample_required_timeout_ms_plus_5000',
                             constraint='remaining_equal_admits_remaining_less_denies_and_denial_zero_spawn')],
    }
    rules = []
    for delta_id in DELTA_IDS:
        trace = traces[delta_id]
        document = dict(format='v25-observed-python', v=1, delta_id=delta_id, trace=trace)
        rules.append(dict(
            id=delta_id,
            scenario_ids=[f'{delta_id}.positive', f'{delta_id}.boundary', f'{delta_id}.failure'],
            trigger='observed_python_and_expected_rust',
            python_trace_ref=dict(path=f'deltas/{delta_id}.json', sha256=sha256(canonical(document))),
            rust_spec_trace_ref=expected_delta(delta_id, {}),
            common_prefix='same committed effect, original claim token, durable prefix and external call count',
            divergence=changes[delta_id][0]['event'],
            allowed_changes=changes[delta_id],
            invariants=['no_global_ignore', 'unknown_is_a_wall', 'external_io_outside_transaction',
                        'committed_db_facts_unchanged_except_named_recovery_or_settlement',
                        'request_batch_artifact_descriptor_digests_recomputed_not_ignored'],
            db_postconditions='same terminal business outcome and recovery debt; no replacement-token settlement',
            journal_postconditions='original records remain byte-valid; only named local evidence may be appended',
            crash_alignment=['effect_prepared', 'dispatch_started', 'dispatch_finished',
                             'settle_before_commit', 'settle_commit_receipt_lost',
                             'settlement_committed']))
    document = dict(format='v25-delta-rules', v=1, closed_ids=list(DELTA_IDS), rules=rules)
    validate_rules(document)
    return document


def validate_rules(document):
    required = {'id', 'scenario_ids', 'trigger', 'python_trace_ref', 'rust_spec_trace_ref',
                'common_prefix', 'divergence', 'allowed_changes', 'invariants',
                'db_postconditions', 'journal_postconditions', 'crash_alignment'}
    if (document.get('format') != 'v25-delta-rules' or document.get('v') != 1
            or document.get('closed_ids') != list(DELTA_IDS)
            or [row.get('id') for row in document.get('rules', [])] != list(DELTA_IDS)):
        raise ValueError('delta_closed_set')
    for row in document['rules']:
        if set(row) != required or len(row['allowed_changes']) != 1:
            raise ValueError('delta_rule_shape')
        for change in row['allowed_changes']:
            if set(change) not in (
                    {'event', 'field_path', 'before', 'after', 'constraint'},
                    {'event', 'field_path', 'before', 'after', 'constraint'}):
                raise ValueError('delta_change_shape')
            text = json.dumps(change)
            if '*' in text or 'documented_by' in text or 'ignore' in text or '/' not in change['field_path']:
                raise ValueError('delta_broad_change')
        if not row['python_trace_ref']['path'].startswith('deltas/'):
            raise ValueError('delta_trace_reference')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence-dir', type=Path, required=True)
    args = parser.parse_args(argv)
    store = EvidenceStore(args.evidence_dir)
    try:
        from v25.harness.capture import lossless
        traces = {
            'D-LEASE': lossless(d_lease()), 'D-RECOVER': lossless(d_recover()),
            'D-TOKEN': lossless(d_token()), 'D-NOIO': lossless(d_noio()),
            'D-ERROR': lossless(d_error()),
            'D-TOOLLEASE': lossless(dict(worker=d_toollease(), v2=d_toollease_v2())),
        }
        for delta_id, trace in traces.items():
            store.write(f'deltas/{delta_id}.json', dict(format='v25-observed-python', v=1,
                                                        delta_id=delta_id, trace=trace))
        rules = build_rules(traces)
        store.write('delta_rules.json', rules)
        report = dict(format='v25-delta-development', v=1, status='PASS',
                      observed=DELTA_IDS, expected_constraints='closed',
                      full_acceptance=False, result='delta vectors generated; M0 not complete')
        store.write('delta-result.json', report)
        print(json.dumps(report))
        return 0
    except Exception as exc:
        print('[failed] delta probes: ' + type(exc).__name__, flush=True)
        return 1


if __name__ == '__main__':
    with cancellation_scope():
        raise SystemExit(main())
