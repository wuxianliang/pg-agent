#!/usr/bin/env python3
"""Standalone W3 capture/normalization checks; never a milestone receipt."""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys
import threading

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v25.harness.capture import CaptureSession, capture_scenario, unwrapped_scenario
from v25.harness.common import ContractError, EvidenceStore, cancellation_scope
from v25.harness.normalize import compare_captures, normalize_capture, verify_raw_capture

SCENARIOS = ('single-final', 'tool-batch', 'no-io', 'restart-finished', 'fair-three')
SEEDS = (0, 1, 25)


def rejects(action):
    try:
        action()
    except ContractError:
        return
    raise AssertionError('negative control unexpectedly accepted')


def negative_controls(left_raw, right_raw):
    normalized_left = normalize_capture(left_raw)
    normalized_right = normalize_capture(right_raw)
    assert compare_captures(normalized_left, normalized_right)['equal']

    dropped = deepcopy(left_raw)
    dropped['events'] = [event for event in dropped['events'] if event['port'] != 'journal']
    rejects(lambda: verify_raw_capture(dropped))
    # Repair the sequence too: completeness, rather than a numbering gap, must reject.
    index = {event['seq']: number for number, event in enumerate(dropped['events'], 1)}
    for event in dropped['events']:
        event['seq'] = index[event['seq']]
        if event['parent_seq'] is not None:
            event['parent_seq'] = index[event['parent_seq']]
    rejects(lambda: verify_raw_capture(dropped))

    journal = deepcopy(left_raw)
    from v24.host.journal import canonical_json
    from v25.harness.normalize import _encode_bytes
    for event in journal['events']:
        if event['port'] == 'journal' and event['kind'] == 'return':
            event['result']['request_digest'] = '0' * 64
            event['raw_bytes_ref'] = _encode_bytes((canonical_json(event['result']) + '\n').encode())
            break
    rejects(lambda: verify_raw_capture(journal))

    from v25.harness.normalize import IdentityMap
    identities = IdentityMap()
    identities.prime(left_raw)
    for value in ('20261107', '2026-01-01', '2027-01-01',
                  '00000000-0000-0000-0000-000000000001',
                  'text ' + identities.runtime_root + '/wrong'):
        assert identities.walk({'content': value}) == {'content': value}
    arbitrary = '12345678-1234-1234-1234-123456789abc'
    assert identities.walk({'business_value': arbitrary}) == {'business_value': arbitrary}
    assert identities.walk({'cwd': identities.runtime_root + '/a'}) != identities.walk({'cwd': identities.runtime_root + '/b'})

    tampered = deepcopy(left_raw)
    tampered['final']['final']['effects'][0]['request_digest'] = '\\x' + '0' * 64
    rejects(lambda: verify_raw_capture(tampered))

    merged = deepcopy(normalized_left)
    ids = sorted({nested for row in merged['final']['final']['scopes'] for nested in row.values()
                  if isinstance(nested, str) and nested.startswith('id:')})
    assert len(ids) >= 2
    current = merged['final']['final']['scopes'][0]['scope_id']
    merged['final']['final']['scopes'][0]['scope_id'] = next(item for item in ids if item != current)
    assert not compare_captures(merged, normalized_right)['equal']

    token = deepcopy(normalized_left)
    for event in token['events']:
        if event['port'] == 'journal' and event['kind'] == 'return':
            event['result'].pop('claim', None)
            break
    assert not compare_captures(token, normalized_right)['equal']

    wall = deepcopy(normalized_left)
    for event in wall['events']:
        if event['operation'] == 'adapter_interpret':
            event['arguments']['wall_ms'] += 1
            break
    assert not compare_captures(wall, normalized_right)['equal']

    moved = deepcopy(normalized_left)
    moved['events'][0]['mono_ms'] = 999
    assert not compare_captures(moved, normalized_right)['equal']
    rejects(lambda: compare_captures(normalized_left, normalized_right, ignore={'capture_id': True}))
    return ['drop_event', 'tamper_digest', 'merge_ids', 'drop_token', 'wall_ms_1ms',
            'undeclared_location', 'broad_ignore', 'renumbered_missing_journal',
            'journal_digest', 'opaque_text', 'path_suffix']


def owner_controls(store):
    session = CaptureSession(store, 'synthetic', 0, 'synthetic')
    errors = []
    def wrong_thread():
        try:
            session.start('db', 'rpc:synthetic', {})
        except ContractError as exc:
            errors.append(str(exc))
    thread = threading.Thread(target=wrong_thread)
    thread.start()
    thread.join(timeout=5)
    assert errors == ['capture_wrong_owner_thread'] and not thread.is_alive()
    seq = session.start('provider', 'adapter_send', {})
    session.finish(seq, 'provider', 'adapter_send', result={})
    assert [event['seq'] for event in session.events] == [1, 2]
    assert session.events[1]['parent_seq'] == 1
    from dataclasses import dataclass
    @dataclass
    class RawResponse:
        stdout: bytes
    from v25.harness.common import SecretDetected
    for index, value in enumerate((b'Bearer synthetic-secret-value',
                                   {'raw': b'postgresql://synthetic'},
                                   RawResponse(b'{"resume_token":"synthetic"}'))):
        private = EvidenceStore(store.path / f'poison-control-{index}')
        captured = CaptureSession(private, 'synthetic', 0, 'synthetic')
        try:
            captured.start('provider', 'adapter_send', value)
        except SecretDetected:
            pass
        else:
            raise AssertionError('raw capture secret was encoded before scanning')
        assert captured.state == 'POISONED' and private.poisoned
        rejects(lambda: captured.start('provider', 'adapter_send', {}))
    return ['wrong_owner_rejected', 'unique_start_seq', 'parent_resolved', 'raw-byte-poison']


def compare_wrapped(scenario, seed, first, second):
    left = json.loads((first / 'normalized-tape.json').read_bytes())
    right = json.loads((second / 'normalized-tape.json').read_bytes())
    comparison = compare_captures(left, right)
    if not comparison['equal']:
        raise AssertionError(f'normalized mismatch: {scenario}/{seed}: {comparison["first_difference"]}')
    return comparison


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence-dir', type=Path, required=True)
    parser.add_argument('--skip-unwrapped', action='store_true')
    args = parser.parse_args(argv)
    store = EvidenceStore(args.evidence_dir)
    rows = []
    for scenario in SCENARIOS:
        for seed in SEEDS:
            paths = []
            for repeat in range(2):
                directory = store.path / f'{scenario}-seed-{seed}-repeat-{repeat}'
                capture_scenario(scenario, seed, directory)
                paths.append(directory)
            observed = json.loads((paths[0] / 'raw-tape.json').read_bytes())['final']
            expected_runs = ['failed'] if scenario == 'no-io' else ['completed'] * (3 if scenario == 'fair-three' else 1)
            assert observed['statuses']['runs'] == expected_runs, (scenario, observed['statuses'])
            if scenario == 'tool-batch':
                assert observed['adapter_calls'] == 2 and observed['process_calls'] == 5
            comparison = compare_wrapped(scenario, seed, *paths)
            rows.append(dict(scenario=scenario, seed=seed, comparison=comparison))
            print(f'[passed] W3.{scenario}.seed-{seed}.normalized-repeat', flush=True)
        if not args.skip_unwrapped:
            wrapped = json.loads((store.path / f'{scenario}-seed-0-repeat-0/raw-tape.json').read_bytes())['final']
            baseline = unwrapped_scenario(scenario, 0)
            for key in ('statuses', 'adapter_calls', 'process_calls'):
                assert wrapped[key] == baseline[key], (scenario, key, wrapped[key], baseline[key])
            for table in baseline['final']:
                assert len(wrapped['final'][table]) == len(baseline['final'][table]), (scenario, table)
            print(f'[passed] W3.{scenario}.unwrapped-equivalence', flush=True)
    first_raw = json.loads((store.path / 'single-final-seed-0-repeat-0/raw-tape.json').read_bytes())
    second_raw = json.loads((store.path / 'single-final-seed-0-repeat-1/raw-tape.json').read_bytes())
    negatives = negative_controls(first_raw, second_raw)
    print('[passed] W3.negative-controls:' + ','.join(negatives), flush=True)
    owner = owner_controls(store)
    print('[passed] W3.owner-controls:' + ','.join(owner), flush=True)
    report = dict(format='v25-w3-development', v=1, status='PASS',
                  scenarios=len(SCENARIOS), seeds=list(SEEDS), repeats=2,
                  comparisons=rows, negative_controls=negatives, owner_controls=owner,
                  unwrapped=not args.skip_unwrapped, milestone_acceptance=False)
    store.write('w3-result.json', report)
    print('[passed] W3 development checks; M0 acceptance not claimed', flush=True)
    return 0


if __name__ == '__main__':
    with cancellation_scope():
        raise SystemExit(main())
