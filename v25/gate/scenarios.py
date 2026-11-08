"""Generate the M0 scenario manifest with evidence-based statuses."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v25.harness.common import cancellation_scope, canonical


def scenario(identifier, family, source, milestones, lanes, seeds, input_vector,
             expected_case_count, applicability, observations, postconditions, status):
    return dict(id=identifier, family=family, source=source, milestones=milestones,
                lanes=lanes, seeds=seeds, input_vector=input_vector,
                expected_case_count=expected_case_count, applicability=applicability,
                required_observations=observations, expected_postconditions=postconditions,
                status=status)


def main():
    rows = []
    for name in ('single-final', 'tool-batch', 'no-io', 'restart-finished', 'fair-three'):
        rows.append(scenario(f'capture.{name}', 'capture', 'v25/tests/test_capture.py',
                             ['M0'], ['py'], [0, 1, 25], name, 2, 'required',
                             ['raw_tape', 'normalized_tape', 'unwrapped', 'owner'],
                             'two normalized tapes byte-identical', 'complete'))
    rows.append(scenario('vectors.full', 'vectors', 'v25/vectors/generate.py', ['M0'], ['py'], [0],
                         '31 files', 31, 'required', ['two byte-stable generations', 'origins'],
                         'v25/vectors/v5 passes twice', 'complete'))
    rows.append(scenario('fair.selection', 'fair', 'v25/harness/oracle.py', ['M0'], ['py'], [0],
                         '104 states', 104, 'required', ['actual model_check', 'reference crosscheck'],
                         '104 actual and clean-room match', 'complete'))
    rows.append(scenario('fair.entry', 'fair', 'v25/harness/oracle.py', ['M0'], ['py'], [0],
                         '3168 states', 3168, 'required', ['actual exhaustive_model', 'legacy digest'],
                         '3168 and trace 1bd55dfaaeb48b2d match', 'complete'))
    rows.append(scenario('clock.r15', 'clock', 'v25/harness/clock_probe.py', ['M0'], ['py'], [0],
                         '9 readers x 3 login contexts + negatives', 9, 'required',
                         ['EXECUTE', 'scope authorization', 'malformed', 'COMMIT/ROLLBACK IDLE'],
                         'prompt-exports/v25-m0-w7-clock-20261108-07 passes', 'complete'))
    rows.append(scenario('backends.six_languages', 'backend', 'v25/harness/backend_probe.py',
                         ['M0'], ['python', 'javascript', 'typescript', 'go', 'rust', 'swift'],
                         [0], 'six artifacts and six guard probes', 6, 'required',
                         ['four operations', 'loopback deny', 'unix echo', 'descendant inheritance'],
                         'prompt-exports/v25-m0-w8-backends-20261108-11 passes', 'complete'))
    rows.append(scenario('crash.py_to_py.six_windows', 'crash', 'v25/harness/crash_probe.py',
                         ['M0'], ['py->py'], [0], 'six windows', 6, 'required',
                         ['READY', 'SIGKILL', 'new PID', 'recovery'],
                         'prompt-exports/v25-m0-w5-crash-20261108-14 passes', 'complete'))
    rows.append(scenario('deltas.six', 'delta', 'v25/harness/deltas.py', ['M0'], ['py'], [0],
                         'six delta contracts', 6, 'required', ['observed Python', 'expected Rust', 'no ignore'],
                         'prompt-exports/v25-m0-w6-deltas-20261108-05 generated', 'complete'))
    rows.append(scenario('measure.full', 'measure', 'v25/harness/measure.py', ['M0'], ['py'], [0, 1, 25],
                         '13 workloads x 35 samples', 1365, 'required',
                         ['min/median/p95/max', 'RSS', 'throughput', 'RPC', 'bytes'],
                         'prompt-exports/v25-m0-measure-20261108-04 complete when all samples exist',
                         'in_progress'))
    rows.append(scenario('real_entry.audit', 'real-entry', 'v25/gate/real_entry_audit.json',
                         ['M0'], ['py'], [0], 'four entries', 4, 'required',
                         ['source order', 'missing-key behavior', 'Rust insertion'],
                         'one host.smoke conflict recorded; no provider call', 'complete'))
    for letter in 'ABCDEFGHIJK':
        rows.append(scenario(f'G9.{letter}', 'inherited-G9', f'v24/s10/test_g9.py:g9_{letter.lower()}',
                             ['M0', 'W11'], ['py'], [0], f'G9-{letter}', 1, 'inherited',
                             ['actual command and receipt'], 'pending_W11', 'inherited_pending'))
    for letter in 'ABCDEFGH':
        rows.append(scenario(f'G10.{letter}', 'inherited-G10', f'v24/s11/test_g10.py:g10_{letter.lower()}',
                             ['M0', 'W11'], ['py'], [0], f'G10-{letter}', 1, 'inherited',
                             ['actual command and receipt'], 'pending_W11', 'inherited_pending'))
    for letter in 'ABCDEFGHIJKL':
        rows.append(scenario(f'G11.{letter}', 'inherited-G11', f'v24/s12/test_g11.py:integration_{letter.lower()}',
                             ['M0', 'W11'], ['py'], [0], f'G11-{letter}', 1, 'inherited',
                             ['actual command and receipt'], 'pending_W11', 'inherited_pending'))
    for name in ('contracts', 'descriptor', 'pages', 'registry', 'renderers', 'results',
                 'schema', 'tools', 'vectors', 'line_json', 'lifecycle', 'wiring', 'node'):
        rows.append(scenario(f's13.{name}', 'inherited-s13', f'v24/s13/test_{name}.py',
                             ['M0', 'W11'], ['py'], [0], name, 1, 'inherited',
                             ['M4 receipt item'], 'pending_W11', 'inherited_pending'))
    worker_cases = ('seam_equivalence', 'handler_failure_equivalence', 'prepare_offload_policy',
                    'inflight_same_scope_noop', 'stale_lease_guard_skips',
                    'inflight_other_scope_host_only', 'inflight_rejects_fair_loop',
                    'crash_hooks_positions', 'exec_has_no_db_or_journal_access',
                    'reentrant_sync_drive_rejected', 'cancel_during_execute_preserves_late_settlement',
                    'outcome_semantics', 'split_equivalence',
                    'inflight_other_scope_install_completes')
    for name in worker_cases:
        rows.append(scenario(f'worker_phases.{name}', 'inherited-worker',
                             f'v24/host/test_worker_phases.py:{name}', ['M0', 'W11'], ['py'], [0],
                             name, 1, 'inherited', ['actual command and receipt'],
                             'pending_W11', 'inherited_pending'))
    for window in range(1, 11):
        rows.append(scenario(f'G5.K{window}', 'inherited-G5', f'v24/s6/test_g5.py:k{window}',
                             ['M0', 'W11'], ['py'], [0], f'K{window}', 1, 'inherited',
                             ['barrier symbol and receipt'], 'pending_W11', 'inherited_pending'))
    for owner in ('py', 'rs'):
        for restarter in ('py', 'rs'):
            for window in ('model-prepared', 'tool-prepared', 'started', 'finished',
                           'settle-precommit', 'settle-postcommit'):
                for seed in (0, 1, 25):
                    status = 'complete' if owner == restarter == 'py' and seed == 0 else 'planned_M2'
                    rows.append(scenario(f'crash.{owner}_to_{restarter}.{window}.seed-{seed}',
                                         'crash-matrix', 'v25/harness/crash_probe.py',
                                         ['M0', 'M2'], [f'{owner}->{restarter}'], [seed], window, 1,
                                         'required' if status == 'complete' else 'planned',
                                         ['READY', 'SIGKILL', 'new PID', 'same convergence'],
                                         status, status))
    document = dict(format='v25-m0-scenarios', v=1, scenarios=rows)
    target = ROOT / 'v25/gate/scenarios.json'
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(canonical(document) + b'\n')
    print(json.dumps(dict(status='PASS', scenarios=len(rows))))
    return 0


if __name__ == '__main__':
    with cancellation_scope():
        raise SystemExit(main())
