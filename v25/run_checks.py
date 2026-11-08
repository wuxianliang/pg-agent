#!/usr/bin/env python3
"""Serial M0 acceptance runner with evidence-based completeness and three exits."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from v25.harness.anchors import verify_anchors
from v25.harness.common import (
    BASELINE, HISTORICAL, ContractError, EvidenceStore, Result, Status,
    assert_import_closure, cancellation_scope, clean_env, private_file_excl,
    require_private_tree, source_identity,
)
from v25.harness.probes import bounded_command

SOURCE_MANIFEST = ROOT / 'v25/gate/source_manifest.json'
COMMANDS = ROOT / 'v25/gate/commands.json'
REQUIRED_WORK_ITEMS = tuple(f'W{number}' for number in range(12))
PROFILES = {'fake-offline-private-pg', 'fake-offline-os-network-denied'}
IDENTIFIER = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]*\Z')
REQUIRED_COMMAND_IDS = {
    'W0-baseline', 'W1-call-surface', 'W2-contracts', 'W3-capture', 'W4-vectors',
    'W5-oracle', 'W5-crash', 'W6-deltas', 'W7-clock', 'W8-cache', 'W8-preflight',
    'W8-backends', 'W9-real-entry', 'W11-contracts',
    *(f'W10-{name}' for name in ('single-final', 'tool-batch', 'no-io', 'finished-restart')),
    *(f'W10-fair-{count}-{profile}' for count in (1, 3, 16) for profile in ('blocked', 'manual', 'mixed')),
}
DEFAULT_ESBUILD = Path('/Users/wxl/Projects/pg-agent/v13/pi_ports/node_modules/.bin/esbuild')


def validate_commands(contract):
    top_keys = {'format', 'v', 'required_work_items', 'implemented_work_items',
                'commands', 'inherited_argv'}
    if (not isinstance(contract, dict) or set(contract) != top_keys
            or contract.get('format') != 'v25-m0-commands'
            or type(contract.get('v')) is not int or contract['v'] != 1
            or contract.get('required_work_items') != list(REQUIRED_WORK_ITEMS)):
        raise ContractError('commands_contract')
    implemented = contract['implemented_work_items']
    if (not isinstance(implemented, list) or not all(isinstance(item, str) for item in implemented)
            or len(set(implemented)) != len(implemented)
            or not set(implemented) <= set(REQUIRED_WORK_ITEMS)):
        raise ContractError('commands_implementation_claim')
    if not isinstance(contract['commands'], list):
        raise ContractError('commands_type')
    def string_list(value, *, nonempty=False):
        return (isinstance(value, list) and (bool(value) or not nonempty)
                and all(isinstance(item, str) and item for item in value))
    row_keys = {'id', 'milestone', 'group', 'argv', 'environment_profile',
                'expected_exit', 'required_case_ids', 'dependencies', 'timeout_s'}
    identifiers = set()
    for row in contract['commands']:
        if (not isinstance(row, dict) or set(row) != row_keys
                or not isinstance(row['id'], str) or not IDENTIFIER.fullmatch(row['id'])
                or row['id'] in identifiers or type(row['expected_exit']) is not int or row['expected_exit'] != 0
                or row['milestone'] != 'M0' or row['group'] not in REQUIRED_WORK_ITEMS
                or not string_list(row['argv'], nonempty=True)
                or not string_list(row['required_case_ids'], nonempty=True)
                or len(set(row['required_case_ids'])) != len(row['required_case_ids'])
                or not string_list(row['dependencies'])
                or len(set(row['dependencies'])) != len(row['dependencies'])
                or type(row['timeout_s']) is not int or row['timeout_s'] <= 0
                or not isinstance(row['environment_profile'], str) or row['environment_profile'] not in PROFILES
                or not set(row['dependencies']) <= identifiers):
            raise ContractError('commands_entry')
        identifiers.add(row['id'])
    if identifiers != REQUIRED_COMMAND_IDS:
        raise ContractError('commands_required_set')
    if (not isinstance(contract['inherited_argv'], list) or len(contract['inherited_argv']) != 19
            or not all(string_list(argv, nonempty=True) for argv in contract['inherited_argv'])):
        raise ContractError('inherited_command_count')


def _json(path):
    return json.loads(Path(path).read_bytes())


def _last_json(execution):
    lines = execution['stdout'].strip().splitlines()
    if not lines:
        raise ContractError('empty_command_output')
    return json.loads(lines[-1])


def verify_command(row, execution, store):
    identifier = row['id']
    evidence = store.path / identifier
    if identifier in ('W0-baseline', 'W2-contracts', 'W11-contracts'):
        checks = {'W0-baseline': set(row['required_case_ids']),
                  'W2-contracts': {'scenario_contracts'}, 'W11-contracts': {'runner_contracts'}}[identifier]
        observed = {line.split('.')[-1] for line in execution['stdout'].splitlines()
                    if line.startswith('[passed] ' + row['group'] + '.')}
        if observed != checks:
            raise ContractError('development_case_completeness')
    elif identifier == 'W1-call-surface':
        summary = _last_json(execution)
        if (summary['definitions'], summary['uses'], summary['raw_rpc_statements'],
                summary['dynamic_production_blockers']) != (143, 964, 15, 0):
            raise ContractError('call_surface_counts')
    elif identifier == 'W3-capture':
        report = _json(evidence / 'w3-result.json')
        if (report['status'], report['scenarios'], report['seeds'], report['repeats'],
                report['unwrapped']) != ('PASS', 5, [0, 1, 25], 2, True):
            raise ContractError('capture_completeness')
        if len(report['negative_controls']) < 11 or 'raw-byte-poison' not in report['owner_controls']:
            raise ContractError('capture_negative_controls')
        if len(report['comparisons']) != 15 or not all(
                row['comparison']['equal'] for row in report['comparisons']):
            raise ContractError('capture_stability')
    elif identifier == 'W4-vectors':
        if _last_json(execution) != {'status': 'PASS', 'files': 31, 'byte_stable': True}:
            raise ContractError('vector_stability')
    elif identifier == 'W5-oracle':
        report = _json(evidence / 'fair/report.json')
        if (report['selection_count'], report['entry_count'], report['digest_matches']) != (104, 3168, True):
            raise ContractError('oracle_completeness')
    elif identifier == 'W5-crash':
        report = _json(evidence / 'crash-result.json')
        if report['status'] != 'PASS' or len(report['windows']) != 6:
            raise ContractError('crash_completeness')
        for window in report['windows']:
            if (window['returncode'] != -9 or window['restart_pid'] == window['crashed_pid']
                    or window['provider_calls_total'] != (0 if window['window'] == 'dispatch_started' else 1)
                    or window['initial_request_sha256'] != window['provider_request_sha256']):
                raise ContractError('crash_evidence')
    elif identifier == 'W6-deltas':
        report = _json(evidence / 'delta-result.json')
        rules = _json(evidence / 'delta_rules.json')
        from v25.harness.deltas import DELTA_IDS, validate_rules
        validate_rules(rules)
        if report['status'] != 'PASS' or tuple(report['observed']) != DELTA_IDS:
            raise ContractError('delta_completeness')
    elif identifier == 'W7-clock':
        report = _json(evidence / 'clock-probe.json')
        if report['status'] != 'PASS' or report['reader_count'] != 9 or not report['observations']:
            raise ContractError('clock_completeness')
        if not all(row['idle_after_commit'] for row in report['observations']):
            raise ContractError('clock_idle')
        observations = report['observations']
        if (report['contract_revision'] != 'R15'
                or len([r for r in observations if r.get('foreign_scope') == 'B']) != 9
                or len([r for r in observations if r.get('malformed')]) != 9
                or not any(r['status'] == 'error' for r in observations)
                or any(r['dispatch'] for r in report['admission_cases'][:-1])
                or not report['admission_cases'][-1]['dispatch']):
            raise ContractError('clock_negative_matrix')
    elif identifier == 'W8-cache':
        report = _json(evidence / 'prepare-result.json')
        if (report['status'] != 'PASS' or report['package_count'] != 125
                or any(row['status'] != 'existing_archive' for row in report['packages'])):
            raise ContractError('clean_cache_preparation')
    elif identifier == 'W8-preflight':
        dependencies = _json(evidence / 'rust-deps-probe.json')
        if dependencies.get('lock_matches_frozen') is not True:
            raise ContractError('preflight_frozen_lock')
        if _json(evidence / 'preflight-result.json')['status'] != 'PASS':
            raise ContractError('preflight_incomplete')
    elif identifier == 'W8-backends':
        report = _json(evidence / 'backend-attestation.json')
        if (report['status'] != 'PASS' or len(report['languages']) != 6
                or report['host_postgres']['status'] != 'PASS'):
            raise ContractError('backend_completeness')
        for language in report['languages']:
            if (len(language['operations']) != 4 or not language['network']['unix_echo']
                    or not language['network'].get('unguarded_inet_connected')
                    or any(row['accepts'] for row in language['network']['inet'])):
                raise ContractError('backend_attestation')
    elif identifier == 'W9-real-entry':
        report = _json(evidence / 'real-entry-audit.json')
        if (report['status'] != 'PASS' or len(report['entries']) != 4
                or report['provider_sockets'] or report['database_connections']):
            raise ContractError('real_entry_audit')
    elif row['group'] == 'W10':
        report = _json(evidence / 'measurement-report.json')
        if report['status'] != 'PASS' or report['workload'] != identifier.removeprefix('W10-'):
            raise ContractError('measurement_workload')
        if len(report['reports']) != 3 or report['performance_thresholds'] is not False:
            raise ContractError('measurement_completeness')
        for measurement in report['reports']:
            if (measurement['samples'] != 30 or measurement['warmup'] != 5
                    or measurement['thresholds'] is not None
                    or set(measurement['elapsed_ns']) != {'min', 'median', 'p95', 'max'}):
                raise ContractError('measurement_samples')
            if measurement.get('invariants_verified') is not True or not measurement.get('execution_guard_profiles'):
                raise ContractError('measurement_execution_contract')
            if not measurement['rpc_latency_ns'] or measurement['peak_rss_bytes'] <= 0:
                raise ContractError('measurement_metrics')
    reports = []
    if evidence.is_dir():
        from v25.harness.common import sha256
        for path in sorted(evidence.glob('*report.json')):
            raw = path.read_bytes()
            reports.append(dict(path=str(path.relative_to(store.path)), size=len(raw), sha256=sha256(raw)))
    return dict(verified=True, artifact_directory=str(evidence) if evidence.is_dir() else None,
                reports=reports)


def _inherited(store, manifest, before, contract, rows):
    with tempfile.TemporaryDirectory(prefix='v25-m0-inherited-') as directory:
        private = Path(directory).resolve()
        private.chmod(0o700)
        bootstrap = private / 'bootstrap'
        bootstrap.mkdir(mode=0o700)
        private_file_excl(bootstrap / 'sitecustomize.py', (
            'import os\nfrom pathlib import Path\n'
            'try:\n'
            '    import server\n'
            '    server.PGDATA = Path(os.environ["V25_M0_INHERITED_PGDATA"]).resolve()\n'
            'except BaseException:\n'
            '    os.write(2, b"v25_inherited_pgdata_bootstrap_failed\\n")\n'
            '    os._exit(97)\n'
        ).encode())
        environment = clean_env()
        environment.update(PYTHONPATH=os.pathsep.join((str(bootstrap), str(ROOT))),
                           V25_M0_INHERITED_PGDATA=str(private / 'pgdata'))
        for index, original in enumerate(contract['inherited_argv'], 1):
            if source_identity(manifest) != before:
                raise ContractError('source_drift')
            argv = [sys.executable, *[value.replace('{fresh_private_directory}',
                                                   str(store.path / 'inherited-m4'))
                                    for value in original]]
            execution = bounded_command(argv, environment,
                                        timeout=7200 if index == 19 else 3600,
                                        store=store, cancel_grace=25)
            if '[SKIP]' in execution['stdout']:
                raise ContractError('inherited_skip')
            log = store.write(f'inherited-{index:02d}.json', execution)
            rows.append(dict(index=index, argv=original, exit=execution['exit'],
                             timeout=execution['timeout'], evidence=log))
            if execution['timeout']:
                raise ContractError('inherited_timeout')
            if execution['exit']:
                raise ContractError(f'inherited_failed:{index}')
    receipt = _json(store.path / 'inherited-m4/acceptance-receipt.json')
    if (receipt['status'] != 'complete' or not receipt['milestone_acceptance']
            or len(receipt['results']) != 34 or not all(row['passed'] for row in receipt['results'])):
        raise ContractError('current_m4_incomplete')
    from v24.ui.run_m4_checks import source_hashes
    if receipt['source_before'] != receipt['source_after'] or receipt['source_after'] != source_hashes(ROOT, _json(ROOT / 'v24/ui/m4_source_manifest.json')):
        raise ContractError('current_m4_source_identity')
    return rows, receipt


def run_checks(log_dir, *, only=None, milestone='M0', esbuild=None):
    store = EvidenceStore(Path(log_dir))
    cargo_runtime = Path(tempfile.mkdtemp(prefix='v25-m0-cargo-runtime-')).resolve()
    result = Result()
    rows = []
    inherited_rows = []
    anchors = before = after = m4_receipt = None
    contract = {'commands': []}
    state = 'CREATED'
    try:
        state = 'PREFLIGHT'
        manifest = json.loads(SOURCE_MANIFEST.read_bytes())
        contract = json.loads(COMMANDS.read_bytes())
        validate_commands(contract)
        before = source_identity(manifest)
        anchors = verify_anchors()
        if milestone != 'M0':
            result.missing('milestone_not_implemented')
        else:
            state = 'RUNNING'
            for row in contract['commands']:
                if only is not None and row['group'] != only:
                    continue
                if source_identity(manifest) != before:
                    raise ContractError('source_drift')
                builder = DEFAULT_ESBUILD if esbuild is None else Path(esbuild)
                replacements = {'{evidence_dir}': str(store.path / row['id']),
                                '{esbuild}': str(builder),
                                '{cargo_cache}': str(cargo_runtime / 'cargo-home')}
                argv = [sys.executable, *[value if value not in replacements else replacements[value]
                                         for value in row['argv']]]
                if '{esbuild}' in row['argv'] and not builder.is_file():
                    result.missing('esbuild_unavailable')
                    break
                environment = clean_env()
                environment['PYTHONPATH'] = str(ROOT)
                execution = bounded_command(argv, environment, timeout=row['timeout_s'],
                                            store=store, cancel_grace=25)
                if '[failed] evidence_poisoned;' in execution['stdout']:
                    store.poisoned = True
                    raise ContractError('child_evidence_poisoned')
                log = store.write(row['id'] + '.json', execution)
                rows.append(dict(id=row['id'], group=row['group'], argv=row['argv'],
                                 exit=execution['exit'], timeout=execution['timeout'], evidence=log,
                                 required_case_ids=row['required_case_ids'], completeness='unverified'))
                if execution['timeout']:
                    result.fail('command_timeout:' + row['id'])
                elif execution['exit'] == 2:
                    result.missing('command_unverified:' + row['id'])
                elif execution['exit'] != row['expected_exit']:
                    result.fail('command_failed:' + row['id'])
                else:
                    verification = verify_command(row, execution, store)
                    rows[-1].update(verification, completeness='verified')
                if result.status != Status.PASS:
                    break
            if only is None and result.status == Status.PASS:
                inherited_rows, m4_receipt = _inherited(store, manifest, before, contract, inherited_rows)
        state = 'VERIFYING'
        after = source_identity(manifest)
        if after != before:
            result.fail('source_drift')
        assert_import_closure(after)
        if only is not None:
            result.missing('partial_selection')
        for item in REQUIRED_WORK_ITEMS:
            if item not in contract['implemented_work_items']:
                result.missing('not_implemented:' + item)
        if only is None and len(rows) != len(contract['commands']):
            result.missing('commands_not_executed')
        if only is None and len(inherited_rows) != 19:
            result.missing('inherited_not_executed')
    except Exception as exc:
        detail = ':' + str(exc) if isinstance(exc, ContractError) else ''
        result.fail('runner_exception:' + type(exc).__name__ + detail)
        if before is not None:
            after = source_identity(manifest)
    complete = (result.status == Status.PASS and only is None
                and len(rows) == len(contract['commands']) and len(inherited_rows) == 19)
    state = 'COMPLETE' if complete else 'INCOMPLETE'
    receipt = dict(format='v25-m0-acceptance', v=1, status=state.lower(), state=state,
                   milestone=milestone, milestone_acceptance=complete, only=only,
                   baseline_commit=BASELINE, historical_commit=HISTORICAL,
                   python_fallback_commit=BASELINE, anchors=anchors,
                   source_manifest='v25/gate/source_manifest.json',
                   commands_manifest='v25/gate/commands.json',
                   scenarios_manifest='v25/gate/scenarios.json',
                   delta_rules='v25/gate/delta_rules.json',
                   source_before=before, source_after=after,
                   source_unchanged=before is not None and before == after,
                   results=rows, inherited_results=inherited_rows,
                   inherited_commands_executed=len(inherited_rows),
                   current_m4=m4_receipt,
                   errors=result.errors, unverified=result.unverified,
                   result_exit=int(result.status), push_authorized=False)
    shutil.rmtree(cargo_runtime, ignore_errors=True)
    if store.poisoned:
        print('[failed] evidence_poisoned; no further writes permitted', flush=True)
        return 1
    store.write('acceptance-receipt.json', receipt)
    require_private_tree(store.path)
    print(json.dumps(dict(status=receipt['status'], milestone_acceptance=complete,
                          exit=int(result.status), commands=len(rows),
                          inherited=len(inherited_rows), errors=result.errors,
                          unverified=result.unverified)), flush=True)
    return int(result.status)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--milestone', choices=['M0', 'M1', 'M2', 'M3'], default='M0')
    parser.add_argument('--only', choices=REQUIRED_WORK_ITEMS)
    parser.add_argument('--log-dir', type=Path, required=True)
    parser.add_argument('--esbuild', type=Path)
    args = parser.parse_args(argv)
    try:
        return run_checks(args.log_dir, only=args.only, milestone=args.milestone, esbuild=args.esbuild)
    except Exception as exc:
        print('[failed] runner: ' + type(exc).__name__, flush=True)
        return 1


if __name__ == '__main__':
    with cancellation_scope():
        raise SystemExit(main())
