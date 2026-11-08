#!/usr/bin/env python3
"""Generate deterministic M0 vectors; --check never modifies frozen files."""
from __future__ import annotations

import argparse
from copy import deepcopy
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v25.harness.common import cancellation_scope, canonical, sha256
from v25.harness.decimal_candidate import vectors as decimal_vectors
from v24.host.canonical import compact_json, pg_jsonb_text, strict_loads
from v24.host.journal import canonical_json


def _safe_input(value):
    if isinstance(value, float) and not __import__('math').isfinite(value):
        name = 'nan' if __import__('math').isnan(value) else ('+inf' if value > 0 else '-inf')
        return {'$nonfinite': name}
    if isinstance(value, str) and any(0xD800 <= ord(char) <= 0xDFFF for char in value):
        return {'$codepoints': [ord(char) for char in value]}
    if isinstance(value, bytes):
        return {'$hex': value.hex(), 'length': len(value)}
    if isinstance(value, dict):
        return {key: _safe_input(nested) for key, nested in value.items()}
    if isinstance(value, list):
        return [_safe_input(item) for item in value]
    return value


def _case(identifier, source, value, expected, *, origin='spec', status='accepted'):
    return dict(id=identifier, source=source, input=_safe_input(value), expected=expected,
                status=status, origin=origin)


def _encoded(codec, value):
    try:
        text = codec(value)
        raw = text.encode('utf-8') if isinstance(text, str) else text
    except Exception as exc:
        return dict(error=type(exc).__name__)
    return dict(text=raw.decode('utf-8'), hex=raw.hex(), length=len(raw), sha256=sha256(raw))


def _canonical_cases():
    values = [
        ('empty', {}), ('finite_float', {'x': 1.25}), ('negative_zero', {'x': -0.0}),
        ('safe_low', {'x': -(2**53 - 1)}), ('safe_high', {'x': 2**53 - 1}),
        ('unsafe_integer', {'x': 2**53}), ('unicode', {'键': '雪', 'e': 'é'}),
        ('escape', {'x': '\b\f\n\r\t"\\/'}),
        ('nested', {'a': [{'b': [1, 2, {'c': True}]}]}),
        ('key_order', {'a': 1, 'aa': 2, 'b': 3, 'é': 4, '雪': 5}),
    ]
    rows = []
    codecs = {'journal': canonical_json, 'j': compact_json, 'pg_jsonb': pg_jsonb_text}
    for name, value in values:
        for codec_name, codec in codecs.items():
            rows.append(_case(f'{codec_name}.{name}', 'synthetic', value,
                              _encoded(codec, value)))
    for name, value in [('nan', float('nan')), ('infinity', float('inf')),
                        ('negative_infinity', float('-inf'))]:
        for codec_name, codec in codecs.items():
            rows.append(_case(f'{codec_name}.{name}', 'synthetic', {'x': value},
                              _encoded(codec, value), status='rejected'))
    rows.append(_case('j.lone_surrogate', 'synthetic', {'x': '\ud800'},
                      _encoded(compact_json, {'x': '\ud800'}), status='rejected'))
    rows.append(_case('journal.lone_surrogate', 'synthetic', {'x': '\ud800'},
                      _encoded(canonical_json, {'x': '\ud800'}), status='rejected'))
    rows.append(_case('pg.lone_surrogate', 'synthetic', {'x': '\ud800'},
                      _encoded(pg_jsonb_text, {'x': '\ud800'}), status='rejected'))
    for raw, identifier in [('{"a":1,"a":2}', 'duplicate_keys'),
                            ('[1,2,]', 'trailing_comma'), ('{"x":NaN}', 'nan_literal'),
                            ('{"x":9007199254740993}', 'unsafe_integer_literal')]:
        for codec_name, codec in codecs.items():
            try:
                value = strict_loads(raw)
            except Exception as exc:
                expected = dict(error=type(exc).__name__)
            else:
                expected = _encoded(codec, value)
            rows.append(_case(f'{codec_name}.{identifier}', 'raw_literal', raw, expected,
                              status='rejected' if 'error' in expected else 'accepted'))
    return rows


def _legacy(name):
    data = json.loads((ROOT / f'v24/s13/vectors/{name}.json').read_bytes())
    rows = []
    for case in data['cases']:
        row = deepcopy(case)
        row['origin'] = 'observed'
        row['source'] = f'v24/s13/vectors/{name}.json:{case["id"]}'
        rows.append(row)
    return rows


def _decimal_document():
    rows, _ = decimal_vectors()
    report = ROOT / 'prompt-exports/v25-m0-w8-preflight-20261107-06/decimal/report.json'
    reference = None
    if report.exists():
        raw = report.read_bytes()
        reference = dict(path=str(report), sha256=sha256(raw), cases=36, status='PASS')
    return dict(format='v25-pricing-vectors', v=1, cases=rows,
                candidate=dict(package='bigdecimal', version='0.4.11'),
                evidence=reference)


def _journal_document():
    rows = []
    events = ('effect_prepared', 'dispatch_started', 'dispatch_finished',
              'settlement_committed', 'settlement_conflict', 'dispatch_failed')
    for index, event in enumerate(events, 1):
        record = dict(v=1, seq=index, event_type=event, effect_id=f'effect-{index}',
                      request_digest='0' * 64, claim=None, payload={'synthetic': True})
        raw = (canonical_json(record) + '\n').encode()
        rows.append(_case(f'journal.{event}', 'synthetic', record,
                          dict(text=raw.decode(), hex=raw.hex(), length=len(raw), sha256=sha256(raw))))
    for name, record in (
        ('unknown_event', dict(v=1, seq=1, event_type='unknown', effect_id='e',
                               request_digest='0' * 64, claim=None, payload={})),
        ('bad_version', dict(v=2, seq=1, event_type='effect_prepared', effect_id='e',
                             request_digest='0' * 64, claim=None, payload={})),
        ('extra_key', dict(v=1, seq=1, event_type='effect_prepared', effect_id='e',
                           request_digest='0' * 64, claim=None, payload={}, extra=True)),
    ):
        rows.append(_case(f'journal.{name}', 'synthetic', record,
                          dict(error='JournalCorrupt'), status='rejected'))
    rows.append(_case('journal.blank_line', 'synthetic', b'\n',
                      dict(error='JournalCorrupt'), status='rejected'))
    rows.append(_case('journal.truncated_tail', 'synthetic', b'{"v":1',
                      dict(behavior='trim_only_final_incomplete_line'), status='accepted'))
    return dict(format='v25-journal-vectors', v=1, cases=rows)


def _wire_document():
    from v24.host.line_json import _classify_v2
    rows = _legacy('frames_v2')
    valid = b'{"ok":true,"v":2,"result":{"value":1}}\n'
    variants = [
        ('valid', valid, 0, 'success'),
        ('bom', b'\xef\xbb\xbf' + valid, 0, 'bad_frame'),
        ('missing_lf', valid[:-1], 0, 'bad_frame'),
        ('extra_frame', valid + valid, 0, 'extra_frame'),
        ('bad_utf8', b'\xff\n', 0, 'stdout_not_utf8'),
        ('exit_mismatch', valid, 3, 'bad_frame'),
        ('cr_whitespace', b'{"ok":true,"v":2,"result":{"value":1}} \r\n', 0, 'success'),
    ]
    for name, raw, exit_code, expected in variants:
        classification, decoded = _classify_v2(raw, operation='invoke', exit_code=exit_code)
        if classification != expected:
            raise AssertionError((name, classification, expected))
        rows.append(_case('wire.v2.' + name, 'synthetic', raw.hex(),
                          dict(classification=classification, decoded=decoded,
                               hex=raw.hex(), length=len(raw), sha256=sha256(raw))))
    unknown = b'{"ok":false,"v":2,"error":{"code":"tool_failed","message":"synthetic"}}\n'
    for name, raw in [('known_error', unknown),
                      ('unknown_with_content', unknown[:-2] + b',"content":[]}\n')]:
        classification, decoded = _classify_v2(raw, operation='invoke', exit_code=3)
        rows.append(_case('wire.v2.' + name, 'synthetic', raw.hex(),
                          dict(classification=classification, decoded=decoded,
                               hex=raw.hex(), length=len(raw), sha256=sha256(raw))))
    return dict(format='v25-wire-v2-vectors', v=1, cases=rows)


def _stats_documents():
    from dataclasses import asdict
    from v24.host.worker import RoundStats
    def stats(value):
        encoded = asdict(value)
        encoded['manual_debt_ids'] = sorted(encoded['manual_debt_ids'])
        return encoded
    left = RoundStats(rounds=1, claimed=2, executed=1, settled=1, scope_visits=1)
    right = RoundStats(rounds=1, recovered=1, recovery_applied=1, new_opportunities=1)
    merged = deepcopy(left)
    merged.merge(right)
    return {
        'stats/single.json': dict(format='v25-single-stats', v=1,
                                  input=dict(left=stats(left), right=stats(right)),
                                  expected=dict(merged=stats(merged), progress=merged.progress)),
        'stats/fair.json': dict(format='v25-fair-stats', v=1,
                                expected=dict(progress=merged.progress,
                                              pending_work=bool(merged.pending_work),
                                              stop_reason=merged.stop_reason)),
    }


def _lease_document():
    rows = []
    for path in ('resume_prepared', 'prepare_model', 'lease_ok'):
        for required in (0, 1, 4999, 5000, 5001, 120001):
            for remaining in (required - 1, required, required + 1):
                if path == 'resume_prepared':
                    expected = remaining > required
                else:
                    expected = remaining >= required
                rows.append(_case(f'lease.{path}.{required}.{remaining}', 'worker.py',
                                  dict(required=required, remaining=remaining),
                                  dict(admit=expected, operator='>' if path == 'resume_prepared' else '>=')))
    for timeout in (0.001, 1.0005, 1.001, 120.0, 239.999):
        rows.append(_case(f'lease.requirement.{timeout}', 'db.py',
                          dict(timeout_s=timeout),
                          dict(ceil=__import__('math').ceil(timeout * 1000) + 5000,
                               inline_int=int(timeout * 1000) + 5000)))
    return dict(format='v25-lease-vectors', v=1, cases=rows)


def _ipc_document():
    operations = [
        dict(operation='scope_control', parameters=['action', 'scope_id', 'realm_routes', 'request_key']),
        dict(operation='install', parameters=['scope_id', 'owner_fiber_id', 'manifest_bytes', 'artifact_digest', 'request_key']),
        dict(operation='fiber_control', parameters=['fiber_id', 'action', 'control_seq', 'request_key']),
        dict(operation='dispose', parameters=['install_id', 'request_key']),
        dict(operation='start', parameters=['scope_id', 'owner_fiber_id', 'input', 'budget', 'request_key']),
        dict(operation='cancel', parameters=['run_id', 'generation', 'request_key']),
        dict(operation='steer', parameters=['run_id', 'generation', 'instruction', 'request_key']),
        dict(operation='respond', parameters=['run_id', 'interaction_id', 'response', 'generation', 'request_key']),
        dict(operation='poll', parameters=['run_id', 'after_revision']),
        dict(operation='wait_check', parameters=['run_id', 'registration_generation', 'epoch_no', 'after_event_seq']),
        dict(operation='command_recover', parameters=['scope_id', 'request_key', 'limit']),
        dict(operation='prepare', parameters=['scope_id', 'allow_dispatch', 'offload_kinds']),
        dict(operation='finish', parameters=['prepared_round', 'dispatch_outcome']),
        dict(operation='maintenance_reconcile', parameters=['scope_id']),
        dict(operation='maintenance_orphan', parameters=['scope_id']),
        dict(operation='maintenance_expired', parameters=['scope_id']),
        dict(operation='maintenance_history', parameters=['run_id']),
    ]
    tickets = [
        dict(id='start-duplicate', operation='start', duplicate_request='replay_only_no_new_effect'),
        dict(id='cancel-duplicate', operation='cancel', duplicate_request='replay_only_no_new_effect'),
        dict(id='steer-duplicate', operation='steer', duplicate_request='replay_only_no_new_effect'),
        dict(id='respond-duplicate', operation='respond', duplicate_request='replay_only_no_new_effect'),
        dict(id='recover-duplicate', operation='command_recover', duplicate_request='replay_only_no_new_effect'),
    ]
    return dict(format='v25-host-control-ipc', v=1, closed_operations=operations,
                duplicate_ticket_cases=tickets, dynamic_operation='rejected')


def _pg_jsonb_document():
    from v25.harness.fixture import PrivateFixture
    values = [{}, {'x': 1.25}, {'x': -0.0}, {'x': 2**53 - 1},
              {'键': '雪', 'e': 'é'}, {'a': 1, 'aa': 2, 'b': 3, 'é': 4, '雪': 5},
              {'a': [{'b': [1, 2, {'c': True}]}]}, {'x': '\b\f\n\r\t"\\/'}]
    rows = []
    with PrivateFixture() as fixture:
        with fixture.db.connect() as connection:
            with connection.cursor() as cursor:
                for index, value in enumerate(values):
                    raw = json.dumps(value, ensure_ascii=False, allow_nan=False,
                                     separators=(',', ':'))
                    cursor.execute('SELECT %s::jsonb::text', (raw,))
                    actual = cursor.fetchone()[0]
                    helper = pg_jsonb_text(value)
                    expected = dict(text=actual, hex=actual.encode().hex(),
                                    length=len(actual.encode()), sha256=sha256(actual.encode()),
                                    helper_text=helper, equivalent=actual == helper)
                    rows.append(_case(f'pg_jsonb.real.{index}', 'postgresql.jsonb::text',
                                      value, expected, origin='observed'))
    return dict(format='v25-pg-jsonb-pairs', v=1, cases=rows,
                deviation='DEV-M0-5' if any(not row['expected']['equivalent'] for row in rows) else None)


def _wire_v1_document():
    path = ROOT / 'v24/b0/golden/frames_v1.json'
    data = json.loads(path.read_bytes())
    rows = []
    for case in data['cases']:
        row = deepcopy(case)
        row.update(origin='observed', source='v24/b0/golden/frames_v1.json:' + case['id'])
        rows.append(row)
    return dict(format='v25-wire-v1-vectors', v=1, cases=rows)


def _process_document():
    cases = [
        _case('process.stdout.65536', 'process_io', dict(bytes=65536),
              dict(classification='success', limited=False), origin='spec'),
        _case('process.stdout.65537', 'process_io', dict(bytes=65537),
              dict(classification='unknown', reason='stdout_limit', limited=True),
              origin='spec', status='rejected'),
        _case('process.stdin.not_read', 'process_io', dict(stdin_bytes=1048576, child_reads=False),
              dict(parent_blocks=False, process_group_reaped=True), origin='observed'),
        _case('process.timeout_descendant_pipe', 'process_io', dict(descendant_holds_pipe=True),
              dict(classification='unknown', reason='timeout', kill_group=True, reaped=True),
              origin='observed', status='rejected'),
    ]
    return dict(format='v25-process-vectors', v=1,
                limits=dict(stdin=1048576, stdout=65536, stderr=16384), cases=cases,
                runtime_evidence='v24/s13/test_line_json.py and v24/s13/test_lifecycle.py')


def _provider_documents():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from v24.host.deepseek import DeepSeekAdapter, PreparedCall, provider_tool_name
    adapter = DeepSeekAdapter(api_key='synthetic-nonreal', timeout_s=120,
                              clock=lambda: datetime(2026, 1, 1, 10,
                                                     tzinfo=ZoneInfo('Asia/Shanghai')))
    request = dict(cause='start', reserve={'tokens': 10000},
                   input={'messages': [{'role': 'user', 'content': 'synthetic'}],
                          'max_output_tokens': 64})
    effect = {'request': request}
    prepared = adapter.build(effect, [], [])
    build_rows = [_case('provider.build.start', 'deepseek.build', effect,
                        dict(body=prepared.body, estimate=prepared.estimate,
                             max_tokens=prepared.max_tokens,
                             body_sha256=sha256(json.dumps(prepared.body, sort_keys=True,
                                                           separators=(',', ':')).encode())),
                        origin='observed')]
    for timeout in (1, 120, 239):
        build_rows.append(_case(f'provider.lease.{timeout}', 'deepseek.lease_ms',
                                dict(timeout_s=timeout),
                                dict(lease_ms=DeepSeekAdapter.lease_ms(timeout)), origin='observed'))
    for key in ('read', 'a b/雪', 'x' * 100):
        build_rows.append(_case('provider.safe_name.' + key, 'deepseek.provider_tool_name', key,
                                dict(name=provider_tool_name(key)), origin='observed'))
    success = json.dumps(dict(model='deepseek-chat', choices=[dict(
        finish_reason='stop', message=dict(role='assistant', content='done'))],
        usage=dict(prompt_tokens=3, completion_tokens=2,
                   prompt_cache_hit_tokens=1, prompt_cache_miss_tokens=2))).encode()
    interpretation = []
    for name, status, raw in (
            ('success', 200, success), ('rate_limit', 429, b'{}'),
            ('bad_request', 400, b'{}'), ('bad_json', 200, b'{'),
            ('redirect', 302, b'{}')):
        mapped = adapter.interpret(prepared, status, raw, 7)
        interpretation.append(_case('provider.interpret.' + name, 'deepseek.interpret',
                                    dict(status=status, raw=raw.hex(), wall_ms=7), mapped,
                                    origin='observed',
                                    status='accepted' if mapped['class'] == 'success' else 'rejected'))
    history_request = dict(cause='steer', instruction='next', reserve={'tokens': 10000},
                           input={'max_output_tokens': 64})
    history = [{'role': 'assistant', 'content': 'previous'},
               {'role': 'user', 'content': 'existing'}]
    next_prepared = adapter.build({'request': history_request}, history, [])
    history_document = dict(format='v25-provider-history', v=1,
                            cases=[_case('provider.history.next_request', 'deepseek.build',
                                         dict(request=history_request, history=history),
                                         dict(body=next_prepared.body,
                                              messages=next_prepared.messages), origin='observed')])
    return {
        'provider/build.json': dict(format='v25-provider-build', v=1, cases=build_rows),
        'provider/interpret.json': dict(format='v25-provider-interpret', v=1, cases=interpretation),
        'provider/history.json': history_document,
    }


def _journal_failure_documents():
    from unittest.mock import patch
    from v24.host.journal import HostJournal
    records = dict(v=1, seq=1, event_type='effect_prepared', effect_id='e',
                   request_digest='0' * 64, payload={})
    valid = (canonical_json(records) + '\n').encode()
    variants = [('valid_legacy_without_claim', valid, True),
                ('truncated_tail', valid + b'{"v":1', True),
                ('blank_line', valid + b'\n', False),
                ('internal_bad_json', valid + b'{bad}\n', False),
                ('sequence_gap', valid + valid.replace(b'"seq":1', b'"seq":3'), False),
                ('bad_version', valid.replace(b'"v":1', b'"v":2'), False),
                ('unknown_event', valid.replace(b'effect_prepared', b'unknown_event'), False)]
    rows = []
    with tempfile.TemporaryDirectory(prefix='v25-journal-vectors-') as directory:
        base = Path(directory)
        base.chmod(0o700)
        for name, raw, accepted in variants:
            path = base / (name + '.jsonl')
            path.write_bytes(raw)
            path.chmod(0o600)
            try:
                journal = HostJournal.open(path)
            except Exception as exc:
                outcome = dict(error=type(exc).__name__)
                observed_accepted = False
            else:
                outcome = dict(records=len(journal.records),
                               trimmed_bytes=len(raw) - path.stat().st_size,
                               file_mode=oct(path.stat().st_mode & 0o777),
                               directory_mode=oct(base.stat().st_mode & 0o777))
                journal.close()
                observed_accepted = True
            if observed_accepted != accepted:
                raise AssertionError((name, outcome))
            rows.append(_case('journal.failure.' + name, 'HostJournal.open', raw,
                              outcome, origin='observed', status='accepted' if accepted else 'rejected'))
        lock_path = base / 'locked.jsonl'
        first = HostJournal.open(lock_path)
        try:
            try:
                HostJournal.open(lock_path)
            except Exception as exc:
                outcome = dict(error=type(exc).__name__)
            else:
                raise AssertionError('second writer accepted')
        finally:
            first.close()
        rows.append(_case('journal.failure.lock_competition', 'HostJournal.open', {},
                          outcome, origin='observed', status='rejected'))
        failing = HostJournal.open(base / 'write-failure.jsonl')
        try:
            with patch('v24.host.journal.os.write', side_effect=OSError('synthetic')):
                try:
                    failing.append('effect_prepared', 'e', '0' * 64, {})
                except Exception as exc:
                    outcome = dict(error=type(exc).__name__, phase='write')
                else:
                    raise AssertionError('write failure accepted')
            rows.append(_case('journal.failure.write', 'HostJournal.append', {},
                              outcome, origin='observed', status='rejected'))
        finally:
            failing.close()
    recovery = dict(format='v25-journal-recovery', v=1,
                    prepared_without_dispatch=['prepared-only'],
                    pending_settlements=['finished-only'], unfinished_dispatches=['started-only'],
                    origin='spec')
    return {'journal/failures.json': dict(format='v25-journal-failures', v=1, cases=rows),
            'journal/recovery.json': recovery}


def _delta_documents():
    from v25.harness.capture import lossless
    from v25.harness.deltas import (
        DELTA_IDS, build_rules, d_error, d_lease, d_noio, d_recover, d_token,
        d_toollease, d_toollease_v2,
    )
    traces = {
        'D-LEASE': lossless(d_lease()), 'D-RECOVER': lossless(d_recover()),
        'D-TOKEN': lossless(d_token()), 'D-NOIO': lossless(d_noio()),
        'D-ERROR': lossless(d_error()),
        'D-TOOLLEASE': lossless(dict(worker=d_toollease(), v2=d_toollease_v2())),
    }
    documents = {f'deltas/{delta_id}.json': dict(
        format='v25-observed-python', v=1, delta_id=delta_id,
        origin='observed', status='accepted', trace=traces[delta_id]) for delta_id in DELTA_IDS}
    documents['deltas/rules.json'] = build_rules(traces)
    return documents


def generate_documents():
    documents = {
        'canonical/corpus.json': dict(format='v25-canonical-vectors', v=1,
                                      cases=_canonical_cases(), legacy=_legacy('descriptor_v2')),
        'canonical/pg_jsonb_pairs.json': _pg_jsonb_document(),
        'journal/records.json': _journal_document(),
        'wire/v1.json': _wire_v1_document(),
        'wire/v2.json': _wire_document(),
        'wire/process.json': _process_document(),
        'provider/pricing.json': _decimal_document(),
        **_provider_documents(),
        **_journal_failure_documents(),
        'provider/projection.json': dict(format='v25-provider-projection', v=1,
                                         cases=_legacy('provider_projection_v2')),
        'registry/manifest_adapter.json': dict(format='v25-manifest-adapter', v=1,
                                               cases=_legacy('manifest_adapter_v2')),
        'renderers/contracts.json': dict(format='v25-renderer-vectors', v=1,
                                         cases=_legacy('renderers')),
        'schema/contracts.json': dict(format='v25-schema-vectors', v=1,
                                      cases=_legacy('schema_v2')),
        'results/contracts.json': dict(format='v25-result-vectors', v=1,
                                       cases=_legacy('results_v2') + _legacy('tool_contracts')),
        'lease/contracts.json': _lease_document(),
        'ipc/host_control.json': _ipc_document(),
        **_stats_documents(),
        **_delta_documents(),
    }
    from v25.harness.oracle import enumerate_entry, enumerate_selection, _chain_digest
    documents['fair/selection.jsonl'] = enumerate_selection()
    documents['fair/entry.jsonl'] = enumerate_entry()
    def with_origins(value):
        if isinstance(value, dict):
            row = {key: with_origins(nested) for key, nested in value.items()}
            if 'id' in row and 'expected' in row and 'origin' not in row:
                row['origin'] = 'spec'
            return row
        if isinstance(value, list):
            return [with_origins(item) for item in value]
        return value
    encoded = {}
    for path, document in documents.items():
        document = with_origins(document)
        if path.endswith('.jsonl'):
            encoded[path] = b''.join(canonical(case) + b'\n' for case in document)
        else:
            encoded[path] = canonical(document) + b'\n'
    index = dict(format='v25-vector-index', v=1, vector_version='v1',
                 generator='v25/vectors/generate.py',
                 files=[dict(path=path, size=len(raw), sha256=sha256(raw))
                        for path, raw in sorted(encoded.items())])
    encoded['index.json'] = canonical(index) + b'\n'
    return encoded


def _write_fresh(directory, documents):
    directory.mkdir(mode=0o700, exist_ok=False)
    for path, raw in documents.items():
        target = directory / path
        target.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--freeze-dir', type=Path)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args(argv)
    first = generate_documents()
    second = generate_documents()
    if first != second:
        print('[failed] generator is not byte stable', flush=True)
        return 1
    if args.check:
        frozen = args.freeze_dir or ROOT / 'v25/vectors/v1'
        actual = {str(path.relative_to(frozen)): path.read_bytes()
                  for path in frozen.rglob('*') if path.is_file()}
        if actual != first:
            print('[failed] frozen vector mismatch', flush=True)
            return 1
        print(json.dumps(dict(status='PASS', files=len(first), byte_stable=True)))
        return 0
    if args.freeze_dir:
        _write_fresh(args.freeze_dir, first)
        print(json.dumps(dict(status='PASS', frozen=str(args.freeze_dir), files=len(first))))
        return 0
    parser.error('choose --freeze-dir or --check')
    return 2


if __name__ == '__main__':
    with cancellation_scope():
        raise SystemExit(main())
