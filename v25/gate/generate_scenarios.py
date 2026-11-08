#!/usr/bin/env python3
"""Generate the closed M0 scenario manifest without executing its cases."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v25.harness.common import cancellation_scope, canonical, sha256
from v25.harness.oracle import enumerate_entry, enumerate_selection


def scenario(identifier, family, source, milestones, lanes, seeds, vector,
             observations, postconditions, status='required_M0', applicability='required'):
    return dict(id=identifier, family=family, source=source, milestones=milestones,
                lanes=lanes, seeds=seeds, input_vector=vector, expected_case_count=1,
                applicability=applicability, required_observations=observations,
                expected_postconditions=postconditions, status=status)


def rows():
    result = []
    for name in ('single-final', 'tool-batch', 'no-io', 'restart-finished', 'fair-three'):
        for seed in (0, 1, 25):
            for repeat in (0, 1):
                result.append(scenario(
                    f'capture.{name}.seed-{seed}.repeat-{repeat}', 'capture',
                    'v25/tests/test_capture.py', ['M0'], ['W3'], [seed],
                    f'v25/vectors/v5/capture/{name}',
                    ['raw_tape', 'normalized_tape', 'journal_bytes', 'transaction_boundaries'],
                    ['normalized_repeats_byte_equal', 'no_secret_evidence']))
    for identifier in ('G9-A', 'G9-B', 'G9-C', 'G9-D', 'G9-E', 'G9-F',
                       'G9-L', 'G9-J1', 'G9-J2', 'G9-J3', 'G9-R'):
        result.append(scenario(identifier, 'inherited_G9', 'v24/s10/test_g9.py',
                               ['M0'], ['W11'], [0], identifier,
                               ['exit_0', 'case_output'], ['inherited_assertions_pass']))
    for identifier in 'ABCDEFGH':
        result.append(scenario('G10-' + identifier, 'inherited_G10', 'v24/s11/test_g10.py',
                               ['M0'], ['W11'], [0], 'G10-' + identifier,
                               ['exit_0', 'case_output'], ['inherited_assertions_pass']))
    for identifier in 'ABCDEFGHIJKL':
        result.append(scenario('G11-' + identifier, 'inherited_G11', 'v24/s12/test_g11.py',
                               ['M0'], ['W11'], [0], 'G11-' + identifier,
                               ['exit_0', 'case_output'], ['inherited_assertions_pass']))
    for name in ('contracts', 'descriptor', 'pages', 'registry', 'renderers', 'results',
                 'schema', 'tools', 'vectors', 'line_json', 'lifecycle', 'wiring', 'node'):
        result.append(scenario('s13.' + name, 'inherited_s13', f'v24/s13/test_{name}.py',
                               ['M0'], ['W11'], [0], 's13.' + name,
                               ['m4_receipt_row'], ['inherited_assertions_pass']))
    for name in ('prepare_offload_policy', 'inflight_same_scope_noop', 'stale_lease_guard_skips',
                 'inflight_other_scope_host_only', 'inflight_rejects_fair_loop',
                 'crash_hooks_positions', 'exec_has_no_db_or_journal_access',
                 'reentrant_sync_drive_rejected', 'cancel_during_execute_preserves_late_settlement',
                 'outcome_semantics', 'seam_equivalence', 'handler_failure_equivalence',
                 'split_equivalence', 'inflight_other_scope_install_completes'):
        result.append(scenario('worker.' + name, 'worker_phases', 'v24/host/test_worker_phases.py',
                               ['M0'], ['W11'], [0], 'worker.' + name,
                               ['exit_0'], ['inherited_assertions_pass']))
    for row in enumerate_selection():
        result.append(scenario(row['id'], 'fair_selection', 'v25/harness/oracle.py',
                               ['M0'], ['W5'], [0, 1, 25], 'v25/vectors/v5/fair/selection.jsonl',
                               ['cleanroom_choice', 'legacy_crosscheck'],
                               ['count_104', 'choice_equal']))
    for row in enumerate_entry():
        result.append(scenario(row['id'], 'fair_entry', 'v25/harness/oracle.py',
                               ['M0'], ['W5'], [0, 1, 25], 'v25/vectors/v5/fair/entry.jsonl',
                               ['cleanroom_trace', 'legacy_model_enum'],
                               ['count_3168', 'chain_digest_equal']))
    for delta in ('D-LEASE', 'D-RECOVER', 'D-TOKEN', 'D-NOIO', 'D-ERROR', 'D-TOOLLEASE'):
        for kind in ('positive', 'boundary', 'failure'):
            result.append(scenario(f'{delta}.{kind}', 'delta', 'v25/harness/deltas.py',
                                   ['M0', 'M1', 'M2'], ['W6'], [0],
                                   f'v25/vectors/v5/deltas/{delta}.json',
                                   ['observed_python', 'expected_rust', 'exact_divergence'],
                                   ['no_global_ignore', 'named_postconditions_hold']))
    for language in ('python', 'javascript', 'typescript', 'go', 'rust', 'swift'):
        for operation in ('prepare', 'invoke', 'release', 'inspect'):
            result.append(scenario(f'backend.{language}.{operation}', 'backend',
                                   'v25/harness/backend_probe.py', ['M0'], ['W8'], [0],
                                   'v25/tests/fixtures/backends/recipes.json',
                                   ['artifact_attestation', 'loopback_denied', 'unix_echo',
                                    'descendant_inheritance'],
                                   ['isolated_operation_success', 'zero_inet_accept']))
    for number in range(1, 11):
        result.append(scenario(f'G5-K{number}', 'crash_inherited', 'v24/s6/test_g5.py',
                               ['M0'], ['W11'], [0], f'G5-K{number}',
                               ['inherited_barrier_evidence'], ['inherited_assertions_pass'],
                               applicability='K2_covered_by_G5_and_lease_expiry' if number == 2 else 'required'))
    windows = ('effect_prepared', 'dispatch_started', 'dispatch_finished',
               'settle_before_commit', 'settle_commit_receipt_lost', 'settlement_committed')
    for crashed, restarted in (('py', 'py'), ('py', 'rs'), ('rs', 'py'), ('rs', 'rs')):
        for window in windows:
            for seed in (0, 1, 25):
                current = crashed == restarted == 'py' and seed == 0
                result.append(scenario(
                    f'crash.{crashed}-{restarted}.{window}.seed-{seed}', 'crash_matrix',
                    'docs/designs/v25-rust-control-pump-2026-11-06.md:336',
                    ['M0'] if current else ['M2'], ['W5'] if current else ['M2'],
                    [seed], f'crash.{window}',
                    ['READY_barrier', 'OS_SIGKILL', 'new_PID', 'journal_bytes',
                     'external_call_dedup'],
                    ['same_convergence', 'zero_second_external_call'],
                    status='required_M0' if current else 'planned_M2',
                    applicability='delta_free_and_named_delta_triggers'))
    workloads = ['single-final', 'tool-batch', 'no-io', 'finished-restart']
    workloads += [f'fair-{scopes}-{profile}' for scopes in (1, 3, 16)
                  for profile in ('blocked', 'manual', 'mixed')]
    for workload in workloads:
        for seed in (0, 1, 25):
            result.append(scenario(f'measure.{workload}.seed-{seed}', 'measurement',
                                   'v25/harness/measure.py', ['M0'], ['W10'], [seed],
                                   'v25/gate/commands.json:' + workload,
                                   ['5_warmup_30_samples', 'quantiles', 'peak_rss',
                                    'rpc_journal_spawn_counts', 'logical_utf8_bytes'],
                                   ['no_missing_sample', 'no_performance_threshold']))
    for entry in ('v24.host.smoke', 'v24.ui.app', 'v24.ui.real', 'demo_v15.drive'):
        result.append(scenario('real-entry.' + entry, 'real_entry_audit', 'AGENTS.md',
                               ['M0'], ['W9'], [0], entry,
                               ['key_before_adapter', 'preflight_before_db', 'empty_scratch',
                                'missing_key_no_resources'],
                               ['compatible_or_named_blocker']))
    return result


def document():
    scenarios = rows()
    identifiers = [row['id'] for row in scenarios]
    if len(identifiers) != len(set(identifiers)):
        raise AssertionError('duplicate scenario id')
    return dict(format='v25-m0-scenarios', v=1, count=len(scenarios), scenarios=scenarios)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args(argv)
    target = ROOT / 'v25/gate/scenarios.json'
    encoded = canonical(document()) + b'\n'
    if args.check:
        if target.read_bytes() != encoded:
            print('[failed] scenario manifest mismatch', flush=True)
            return 1
        print(json.dumps(dict(status='PASS', scenarios=len(document()['scenarios']),
                              sha256=sha256(encoded))))
        return 0
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(encoded)
    print(json.dumps(dict(status='PASS', output=str(target), sha256=sha256(encoded))))
    return 0


if __name__ == '__main__':
    with cancellation_scope():
        raise SystemExit(main())
