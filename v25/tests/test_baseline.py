#!/usr/bin/env python3
"""Standalone M0 checks. Unimplemented work never counts as acceptance.

--only W0 is a development check, not a milestone receipt.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
import os
import shutil
from pathlib import Path
import stat
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v25.harness.anchors import M4_RECEIPTS, verify_anchors, verify_m4_receipt
from v25.harness.common import (
    ContractError, EvidenceStore, Result, SecretDetected, Status,
    cancellation_scope, canonical, clean_env, require_private_tree, scan_secrets, sha256, source_identity,
)


def rejects(action, kind=ContractError):
    try:
        action()
    except kind:
        return
    raise AssertionError('negative control unexpectedly accepted')


def results():
    for order in ((Status.UNVERIFIED, Status.FAIL), (Status.FAIL, Status.UNVERIFIED)):
        result = Result()
        for status in order:
            if status == Status.FAIL:
                result.fail('synthetic_failure')
            else:
                result.missing('synthetic_missing')
        assert result.status == Status.FAIL
        assert result.errors == ['synthetic_failure']
        assert result.unverified == ['synthetic_missing']
    assert [int(status) for status in Status] == [0, 1, 2]


def environment():
    before = dict(PATH='/bin', HOME='/synthetic', PGHOST='private',
                  PGHOSTADDR='forbidden', DEEPSEEK_API_KEY='sentinel',
                  OPENAI_API_KEY='sentinel', V24_OTHER='sentinel', V25_OTHER='sentinel')
    after = clean_env(before, seed=25)
    assert before['PGHOST'] == 'private'
    assert not set(before) - {'PATH', 'HOME'} & set(after)
    assert after['PYTHONHASHSEED'] == '25'
    assert after['UV_OFFLINE'] == after['UV_NO_ENV_FILE'] == '1'
    assert after['V24_UI_MODE'] == 'fake'


def secrets():
    # Raw bytes are scanned, not their eventual base64 representation.
    leaks = [dict(env={'INNOCENT': 'postgresql://synthetic@localhost/db'}),
             dict(stderr=b'prefix Authorization: Bearer synthetic-value'),
             b'prefix postgres://synthetic@localhost/db suffix',
             {'api_key': 'synthetic'}, b'prefix sk-synthetic0123456789 suffix']
    for leak in leaks:
        rejects(lambda leak=leak: scan_secrets(leak), SecretDetected)
    from v25.harness.common import _SECRET_KEYS
    for key in _SECRET_KEYS:
        rejects(lambda key=key: scan_secrets(canonical({key: 'opaque'})), SecretDetected)
    rejects(lambda: scan_secrets(b'{"pass\\u0077ord":"opaque"}'), SecretDetected)
    rejects(lambda: scan_secrets(b'x sentinel-value x', sentinels=(b'sentinel-value',)), SecretDetected)
    scan_secrets({'status': 'complete', 'sha256': '0' * 64})


def evidence():
    with tempfile.TemporaryDirectory(prefix='v25-evidence-test-') as directory:
        base = Path(directory).resolve()
        store = EvidenceStore(base / 'fresh')
        row = store.write('nested/value.json', {'status': 'synthetic'})
        assert row['sha256'] == sha256((store.path / row['path']).read_bytes())
        require_private_tree(store.path)
        rejects(lambda: store.write('nested/value.json', {}), FileExistsError)
        assert store.poisoned
        rejects(lambda: store.write('after-poison.json', {}))
        assert not (store.path / 'after-poison.json').exists()
        rejects(lambda: EvidenceStore(store.path), FileExistsError)
        poisoned = EvidenceStore(base / 'secret')
        rejects(lambda: poisoned.write('never-written', b'postgres://synthetic/db', raw=True), SecretDetected)
        assert poisoned.poisoned and not (poisoned.path / 'never-written').exists()
        escaping = EvidenceStore(base / 'escape')
        rejects(lambda: escaping.write('../outside', {}))
        symlink = base / 'link'
        symlink.symlink_to(store.path, target_is_directory=True)
        rejects(lambda: EvidenceStore(symlink / 'child'))
        rejects(lambda: EvidenceStore(ROOT / 'v25/forbidden-evidence'))


def manifest():
    with tempfile.TemporaryDirectory(prefix='v25-manifest-test-') as directory:
        root = Path(directory).resolve()
        (root / 'src/nested/deep').mkdir(parents=True)
        (root / 'src/nested/deep/lib.rs').write_text('synthetic')
        (root / 'manifest.json').write_text('{}')
        contract = dict(format='v25-m0-source', v=1, baseline_commit='synthetic',
                        include=['src/**/*.rs'], exclude_parts=[], exclude_names=[],
                        normative_documents=[])
        identity = lambda contract=contract: source_identity(contract, root=root, manifest_path='manifest.json')
        initial = identity()
        assert [item['path'] for item in initial['files']] == ['manifest.json', 'src/nested/deep/lib.rs']
        (root / 'src/new.rs').write_text('new')
        assert identity() != initial
        (root / 'src/new.rs').unlink()
        assert identity() == initial
        for extra in ('missing.rs', '../escape', '/absolute', 'src/**/*.rs'):
            candidate = deepcopy(contract)
            candidate['include'].append(extra)
            rejects(lambda: source_identity(candidate, root=root, manifest_path='manifest.json'))
        (root / 'src/link.rs').symlink_to(root / 'src/nested/deep/lib.rs')
        rejects(identity)
        (root / 'src/link.rs').unlink()
        (root / 'src/linked-dir').symlink_to(root / 'src/nested', target_is_directory=True)
        rejects(identity)
        (root / 'src/linked-dir').unlink()
        (root / 'src/nested/deep/lib.rs').unlink()
        rejects(identity)


def historical():
    anchors = verify_anchors()
    assert anchors['frozen_v24'] and len(anchors['m4_receipts']) == 2
    from v24.ui.run_m4_checks import SOURCE_MANIFEST, source_hashes
    current = source_hashes(ROOT, json.loads((ROOT / SOURCE_MANIFEST).read_bytes()))
    raw = Path(M4_RECEIPTS[0][0]).read_bytes()
    parsed = json.loads(raw)
    for mutate in (
        lambda r: r.update(status='incomplete'),
        lambda r: r.update(results=r['results'][:-1]),
        lambda r: r['results'][0].update(exit=2),
        lambda r: r['results'][0].update(argv=['not-the-command']),
        lambda r: r['source_after'].update({'new-source': 'changed'}),
    ):
        candidate = deepcopy(parsed)
        mutate(candidate)
        encoded = canonical(candidate)
        rejects(lambda: verify_m4_receipt(encoded, sha256(encoded), current))


def fixture():
    import threading
    from v25.harness.fixture import PrivateFixture
    before = dict(os.environ)
    with PrivateFixture() as owned:
        assert owned.server_version_num == 180004
        assert set(owned.require_db().roles) == {'admin', 'owner', 'service', 'operator'}
        rejects(lambda: PrivateFixture().__enter__())
        wrong_thread = []
        def read_on_other_thread():
            try:
                owned.require_db()
            except ContractError:
                wrong_thread.append(True)
        child = threading.Thread(target=read_on_other_thread)
        child.start()
        child.join(timeout=5)
        assert wrong_thread == [True] and not child.is_alive()
        runtime = owned.directory
    assert owned.state == 'CLOSED' and not runtime.exists()
    assert dict(os.environ) == before
    rejects(owned.require_db)
    # Failure after ownership acquisition must reverse fixture/helper/env too.
    try:
        with PrivateFixture() as interrupted:
            raise ValueError('synthetic_body_failure')
    except ValueError:
        pass
    else:
        raise AssertionError('body exception swallowed')
    assert interrupted.state == 'CLOSED' and dict(os.environ) == before


def fixture_faults():
    from v25.harness import fixture as module
    class FailedQuery:
        closed = False
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def cursor(self):
            return self
        def execute(self, query):
            raise ValueError('synthetic_query_failure')
        def close(self):
            self.closed = True
    failed = FailedQuery()
    with patch('psycopg2.connect', return_value=failed):
        rejects(lambda: module._server_version('synthetic'), ValueError)
    assert failed.closed
    environment_before = dict(os.environ)
    owner = module.PrivateFixture()
    with patch.object(module, '_server_version', side_effect=ValueError('synthetic_probe_failure')):
        rejects(owner.__enter__, ValueError)
    assert owner.state == 'FAILED' and dict(os.environ) == environment_before
    assert owner._lock.acquire(blocking=False)
    owner._lock.release()
    assert not owner.directory.exists()
    # Removal failure cannot replace a primary body error or strand the lock.
    removal = module.PrivateFixture()
    try:
        with patch.object(removal, '_remove_runtime', side_effect=OSError('synthetic_removal_failure')):
            with removal:
                raise ValueError('synthetic_primary')
    except ValueError as primary:
        assert str(primary) == 'synthetic_primary'
        assert primary.__notes__ == ['fixture_cleanup_failed: OSError']
    else:
        raise AssertionError('primary exception swallowed')
    assert removal.state == 'FAILED' and dict(os.environ) == environment_before
    assert removal._lock.acquire(blocking=False)
    removal._lock.release()
    shutil.rmtree(removal.directory)


def command_contracts():
    from v25.run_checks import validate_commands
    from v25.harness.probes import cargo_failure_kind
    contract = json.loads((ROOT / 'v25/gate/commands.json').read_bytes())
    validate_commands(contract)
    mutations = (
        lambda item: item.update(extra=True),
        lambda item: item['commands'][0].pop('environment_profile'),
        lambda item: item['commands'][0].update(extra=True),
        lambda item: item['commands'][0].update(argv='not-a-list'),
        lambda item: item['commands'][0].update(required_case_ids=[1]),
        lambda item: item['commands'][0].update(id='../escape'),
        lambda item: item['commands'][0].update(environment_profile='unknown'),
        lambda item: item['commands'][0].update(timeout_s=True),
        lambda item: item['commands'][0].update(expected_exit=2),
    )
    for mutate in mutations:
        candidate = deepcopy(contract)
        mutate(candidate)
        rejects(lambda: validate_commands(candidate))
    assert cargo_failure_kind('error: failed to download `ureq v3.3.0`\n'
                              'attempting to make an HTTP request, but --offline was specified') == 'missing'
    for error in ('checksum verification failed', 'unknown feature', 'Permission denied', 'invalid manifest'):
        assert cargo_failure_kind('error: ' + error + '\nnote: offline mode') == 'failure'


def output_poison():
    from v25.harness.probes import bounded_command
    with tempfile.TemporaryDirectory(prefix='v25-output-test-') as directory:
        store = EvidenceStore(Path(directory).resolve() / 'evidence')
        command = [sys.executable, '-c', 'print(chr(123)+chr(34)+"password"+chr(34)+":"+chr(34)+"opaque"+chr(34)+chr(125))']
        rejects(lambda: bounded_command(command, clean_env(), store=store), SecretDetected)
        assert store.poisoned and not list(store.path.iterdir())
        rejects(lambda: store.write('after-poison', {}))


def process_cleanup():
    from v25.harness.probes import bounded_command
    with tempfile.TemporaryDirectory(prefix='v25-process-test-') as directory:
        pidfile = Path(directory).resolve() / 'child.pid'
        child = ('import os,signal,sys\nfrom pathlib import Path\n'
                 'Path(sys.argv[1]).write_text(str(os.getpid()))\nsignal.pause()\n')
        controller = ('import sys\nfrom v25.harness.common import cancellation_scope,clean_env\n'
                      'from v25.harness.probes import bounded_command\n'
                      'with cancellation_scope():\n'
                      ' bounded_command([sys.executable,"-c",sys.argv[1],sys.argv[2]],clean_env(),timeout=60)\n')
        result = bounded_command([sys.executable, '-c', controller, child, str(pidfile)],
                                 clean_env(), timeout=2)
        assert result['timeout'] and pidfile.exists()
        pid = int(pidfile.read_text())
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            pass
        else:
            raise AssertionError('nested owned child survived cancellation')


def scenario_contracts():
    document = json.loads((ROOT / 'v25/gate/scenarios.json').read_bytes())
    required = {'id', 'family', 'source', 'milestones', 'lanes', 'seeds', 'input_vector',
                'expected_case_count', 'applicability', 'required_observations',
                'expected_postconditions', 'status'}
    assert document['format'] == 'v25-m0-scenarios' and document['v'] == 1
    rows = document['scenarios']
    assert len(rows) == document['count'] == 3527
    assert len({row['id'] for row in rows}) == len(rows)
    assert all(set(row) == required for row in rows)
    assert sum(row['family'] == 'fair_selection' for row in rows) == 104
    assert sum(row['family'] == 'fair_entry' for row in rows) == 3168
    crashes = [row for row in rows if row['family'] == 'crash_matrix']
    assert len(crashes) == 72
    assert sum(row['status'] == 'required_M0' for row in crashes) == 6
    assert all('planned' not in row['status'] for row in rows
               if row['family'] != 'crash_matrix')
    inventory = json.loads((ROOT / 'v25/gate/contract_inventory.json').read_bytes())
    assert len(inventory['contracts']) == 10 and len(inventory['g5_windows']) == 10
    assert {row['id'] for row in inventory['g5_windows']} == {f'K{number}' for number in range(1, 11)}


def vector_contracts():
    from v25.vectors.generate import generate_documents
    from v25.harness.deltas import validate_rules
    generated = generate_documents()
    frozen_root = ROOT / 'v25/vectors/v5'
    frozen = {str(path.relative_to(frozen_root)): path.read_bytes()
              for path in frozen_root.rglob('*') if path.is_file()}
    assert frozen == generated
    assert len(frozen) == 31
    corpus = json.loads(frozen['canonical/corpus.json'])
    assert len(corpus['legacy']) == 16
    pairs = json.loads(frozen['canonical/pg_jsonb_pairs.json'])
    mismatches = [row for row in pairs['cases'] if not row['expected']['equivalent']]
    assert len(mismatches) == 1 and pairs['deviation'] == 'DEV-M0-5'
    assert mismatches[0]['expected']['text'] == '{"x": 0.0}'
    rules = json.loads(frozen['deltas/rules.json'])
    validate_rules(rules)
    for mutation in (
            lambda value: value['rules'][0]['allowed_changes'][0].update(field_path='*'),
            lambda value: value['rules'][0]['allowed_changes'][0].update(field_path='documented_by_rust_spec_trace_ref'),
            lambda value: value.update(closed_ids=value['closed_ids'] + ['D-SEVENTH'])):
        candidate = deepcopy(rules)
        mutation(candidate)
        rejects(lambda: validate_rules(candidate), ValueError)
    from v25.harness.normalize import apply_deltas
    rejects(lambda: apply_deltas({}, rules))


def real_entry_contracts():
    from v25.harness.real_entry_audit import audit
    report = audit()
    assert report['status'] == 'PASS' and len(report['entries']) == 4
    assert report['provider_sockets'] == report['database_connections'] == 0
    assert not report['blockers']


def runner_contracts():
    contract = json.loads((ROOT / 'v25/gate/commands.json').read_bytes())
    from v25.run_checks import REQUIRED_WORK_ITEMS, validate_commands
    validate_commands(contract)
    for identifier in ('W5-crash', 'W10-no-io'):
        reduced = deepcopy(contract)
        reduced['commands'] = [row for row in reduced['commands'] if row['id'] != identifier]
        rejects(lambda: validate_commands(reduced))
    assert contract['required_work_items'] == list(REQUIRED_WORK_ITEMS)
    assert len(contract['inherited_argv']) == 19
    groups = {row['group'] for row in contract['commands']}
    assert groups == set(REQUIRED_WORK_ITEMS), groups
    manifest = json.loads((ROOT / 'v25/gate/source_manifest.json').read_bytes())
    identity = source_identity(manifest)
    assert identity['aggregate'] and len(identity['files']) > 500


W0 = (results, environment, secrets, evidence, manifest, historical, fixture,
      fixture_faults, command_contracts, output_poison, process_cleanup)
GROUPS = {'W0': W0, 'W2': (scenario_contracts,), 'W4': (vector_contracts,),
          'W9': (real_entry_contracts,), 'W11': (runner_contracts,)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--only', choices=sorted(GROUPS))
    args = parser.parse_args(argv)
    selected = (args.only,) if args.only else tuple(GROUPS)
    for group in selected:
        for check in GROUPS[group]:
            try:
                check()
            except Exception as exc:
                print(f'[failed] {group}.{check.__name__}: {type(exc).__name__}', flush=True)
                return 1
            print(f'[passed] {group}.{check.__name__}', flush=True)
    if args.only:
        print(f'[passed] {args.only} development checks; M0 acceptance not claimed', flush=True)
        return 0
    print('[passed] baseline development checks; M0 acceptance requires run_checks.py', flush=True)
    return 0


if __name__ == '__main__':
    with cancellation_scope():
        raise SystemExit(main())
