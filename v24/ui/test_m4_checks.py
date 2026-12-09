#!/usr/bin/env python3
"""M4 runner contracts; all mutations and Git operations use disposable fixtures."""
from __future__ import annotations

from contextlib import redirect_stdout
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('m4_runner_contract_target', ROOT / 'v24/ui/run_m4_checks.py')
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def fixture(directory):
    root = Path(directory) / 'repo'
    source = root / 'v24/ui/control.py'
    source.parent.mkdir(parents=True)
    source.write_text('# tracked fixture source\n')
    manifest = dict(format='v24-session-m4-source-v1',
                    include=['v24/ui/control.py', 'v24/session/*.py', 'v24/sql/**',
                             runner.SOURCE_MANIFEST],
                    exclude_parts=['__pycache__', '.pgdata', '.venv', '.uidata',
                                   'prompt-exports', 'logs', 'scratch'],
                    exclude_names=['uv.lock'])
    (root / runner.SOURCE_MANIFEST).write_text(json.dumps(manifest))
    return root


def execute(root, logs, checks, *, only=None):
    with redirect_stdout(io.StringIO()):
        code = runner.run_checks(checks, logs, root=root, only=only)
    return code, json.loads((logs / runner.RECEIPT_NAME).read_text())


def authoritative_manifest():
    expected = [
        ('kernel', 'v24/kernel/test_m0_inventory.py'),
        ('kernel', 'v24/kernel/test_m1_contracts.py'),
        ('kernel', 'v24/kernel/test_m1_driver.py'),
        ('kernel', 'v24/kernel/test_m1_hostdb_surface.py'),
        ('kernel', 'v24/kernel/test_m2_session_sql.py'),
        ('kernel', 'v24/kernel/test_m2_permissions.py'),
        ('kernel', 'v24/kernel/test_m2_concurrency.py'),
        ('kernel', 'v24/kernel/test_m2_migration.py'),
        ('kernel', 'v24/kernel/test_m2_import.py'),
        ('kernel', 'v24/kernel/test_m2_session_port.py'),
        ('kernel', 'v24/kernel/test_m3_import.py'),
        ('kernel', 'v24/kernel/test_m3_cutover.py'),
        ('kernel', 'v24/kernel/test_m3_v27_contract.py'),
        ('kernel', 'v24/kernel/test_m4_closeout.py'),
        ('ui', 'v24/ui/test_ui_gate.py'),
        *[('s13', f'v24/s13/test_{name}.py') for name in
          ('contracts', 'descriptor', 'pages', 'registry', 'renderers', 'results',
           'schema', 'tools', 'vectors', 'line_json', 'lifecycle', 'wiring', 'node')],
        ('backend', 'v24/ui/test_backend_regressions.py'),
        ('artifacts', 'v24/ui/test_artifact_regressions.py'),
        ('session', 'v24/session/test_session_verbs.py'),
        ('session', 'v24/session/test_session_driver.py'),
        ('host', 'v24/host/test_worker_phases.py'),
        ('session', 'v24/ui/test_session_backend.py'),
        ('session', 'v24/ui/test_session_api.py'),
        ('contracts', 'v24/ui/test_m4_checks.py'),
        ('entry', 'v24/ui/test_real_entry.py'),
        ('host', 'v24/s4/test_g2b.py'), ('host', 'v24/s5/test_g4.py'),
        ('host', 'v24/s7/test_g6.py'), ('host', 'v24/s10/test_g9.py'),
        ('host', 'v24/s11/test_g10.py'), ('host', 'v24/s12/test_g11.py'),
        ('frozen', 'v24/cordis/dp4/test_closeout.py'),
        ('frozen', 'v24/cordis/dp5/test_boundaries.py'),
        ('frozen', 'v24/cordis/dp6/test_boundaries.py'),
        ('manifest', 'v24/load.py'), ('manifest', 'v24/s1/setup_db.py'),
    ]
    assert len(runner.CHECKS) == 48
    assert [(g, argv[0]) for g, argv, _, _ in runner.CHECKS] == expected
    assert all((ROOT / path).is_file() for _, path in expected)
    assert all(code == 0 and last is None for _, _, code, last in runner.CHECKS)
    for _, argv, _, _ in runner.CHECKS:
        extra = ['--node'] if argv[0].endswith('test_node.py') else (
            ['--self-check'] if argv[0].endswith('setup_db.py') else [])
        assert argv[1:] == extra
    assert set(runner.GROUPS) == {'kernel', 'ui', 's13', 'backend', 'artifacts', 'session',
                                  'host', 'frozen', 'entry', 'contracts', 'manifest'}
    manifest = json.loads((ROOT / runner.SOURCE_MANIFEST).read_text())
    assert manifest['include'] == [
        'v24/kernel/*.py', 'v24/kernel/*.sql', 'v24/session/*.py', 'v24/host/db.py', 'v24/host/worker.py',
        'v24/host/journal.py', 'v24/host/deepseek.py', 'v24/host/plugins.py',
        'v24/host/test_worker_phases.py', 'v24/s13/test_wiring.py',
        'v24/ui/control.py', 'v24/ui/session_backend.py', 'v24/ui/session_app.py',
        'v24/ui/app.py', 'v24/ui/real.py', 'v24/ui/test_ui_gate.py', 'v24/ui/run_m4_checks.py',
        'v24/ui/test_m4_checks.py', 'v24/sql/**', 'v24/load.py',
        'v24/s1/setup_db.py', runner.SOURCE_MANIFEST]
    hashed = runner.source_hashes(ROOT, manifest)
    assert runner.SOURCE_MANIFEST in hashed and all(hashed.values())
    assert 'v24/session/driver.py' in hashed and 'v24/sql/47_verbs.sql' in hashed
    assert not any(Path(p).name == 'uv.lock' for p in hashed)
    assert not any(set(Path(p).parts) & set(manifest['exclude_parts']) for p in hashed)


def nonzero_and_skip_fail():
    cases = [(['-c', 'raise SystemExit(7)'], 0, None, 'unexpected_exit'),
             (['-c', 'print("[SKIP] deliberate fixture")'], 0, None, 'skip_in_log'),
             (['-c', 'print("wrong ending")'], 0, 'wanted ending', 'unexpected_last_line')]
    with tempfile.TemporaryDirectory(prefix='v24-m4-contract-') as directory:
        root = fixture(directory)
        for index, (argv, code, last, error) in enumerate(cases):
            exit_code, receipt = execute(root, Path(directory) / f'failure-{index}',
                                         [('entry', argv, code, last)])
            assert exit_code == 1 and error in receipt['results'][0]['errors']
            assert receipt['status'] == 'incomplete' and not receipt['milestone_acceptance']
        (root / 'fixture_module.py').write_text('print("credentials_absent")\nraise SystemExit(2)\n')
        code, receipt = execute(root, Path(directory) / 'module',
                                [('entry', ['-m', 'fixture_module'], 2, 'credentials_absent')])
        assert code == 0 and receipt['results'][0]['exit'] == 2
        # Omitted tuple fields use the documented defaults.
        code, _ = execute(root, Path(directory) / 'defaults', [('ui', ['-c', 'print("ok")'])])
        assert code == 0


def unique_receipt_paths():
    with tempfile.TemporaryDirectory(prefix='v24-m4-contract-') as directory:
        root = fixture(directory)
        logs = Path(directory) / 'logs'
        checks = [('ui', ['-c', 'print("ok")']), ('ui', ['-c', 'print("ok")']),
                  ('backend', ['-c', 'print("ok")'])]
        code, receipt = execute(root, logs, checks)
        assert code == 0 and receipt['status'] == 'incomplete'
        assert len({r['log'] for r in receipt['results']}) == 3
        assert stat.S_IMODE(logs.stat().st_mode) == 0o700
        for path in logs.iterdir():
            assert stat.S_IMODE(path.stat().st_mode) == 0o600
        before = {p.name: p.read_bytes() for p in logs.iterdir()}
        try:
            execute(root, logs, checks)
        except FileExistsError:
            pass
        else:
            raise AssertionError('existing receipt overwritten')
        assert before == {p.name: p.read_bytes() for p in logs.iterdir()}
        for row in receipt['results']:
            assert row['sha256'] == hashlib.sha256(Path(row['log']).read_bytes()).hexdigest()
            assert row['command'] == [sys.executable, *row['argv']]
            assert row['last_line'] == 'ok' and row['source_unchanged']
        code, focused = execute(root, Path(directory) / 'focused', checks, only='backend')
        assert code == 0 and focused['executed_checks'] == 1
        assert focused['status'] == 'incomplete' and not focused['milestone_acceptance']
        env_check = ('import os; assert os.environ["PYTHONDONTWRITEBYTECODE"] == "1"; '
                     'assert os.environ["V24_UI_MODE"] == "fake"; '
                     'assert not any(k.startswith(("PG", "DEEPSEEK_", "OPENAI_")) for k in os.environ); '
                     'from pathlib import Path; import server; '
                     'assert server.PGDATA == Path(os.environ["V24_M4_CHECK_PGDATA"]).resolve(); '
                     'assert server.PGDATA != Path(".pgdata").resolve()')
        code, _ = execute(root, Path(directory) / 'environment', [('ui', ['-c', env_check])])
        assert code == 0


def historical_receipts_untouched():
    # Exact historical paths only; never scan/rebuild a checkpoint manifest.
    historical = ROOT / 'prompt-exports/v24-m5-evidence/wi2a-20261103T134358Z/m4/results.json'
    assert historical.is_file(), 'evidence_missing: historical checkpoint_m4'
    raw = historical.read_bytes()
    assert len(json.loads(raw)) == 16
    with tempfile.TemporaryDirectory(prefix='v24-m4-contract-') as directory:
        root = fixture(directory)
        old = root / 'prompt-exports/v24-m5-evidence/wi2a-20261103T134358Z/m4'
        old.mkdir(parents=True)
        (old / 'results.json').write_bytes(raw)
        code, receipt = execute(root, Path(directory) / 'fresh', [('ui', ['-c', 'print("ok")'])])
        assert code == 0 and receipt['format'] == 'v24-session-m4-acceptance-v1'
        for forbidden in (old, old / 'fresh', root / 'v24/ui/logs'):
            try:
                execute(root, forbidden, [('ui', ['-c', 'print("ok")'])])
            except ValueError:
                pass
            else:
                raise AssertionError('historical/source log directory accepted')
        assert (old / 'results.json').read_bytes() == raw
    assert historical.read_bytes() == raw


def source_drift_fails():
    with tempfile.TemporaryDirectory(prefix='v24-m4-contract-') as directory:
        root = fixture(directory)
        # This source is genuinely tracked, in a disposable repo, never the worktree.
        subprocess.run(['git', 'init', '-q', '--template=', str(root)], check=True)
        subprocess.run(['git', '-C', str(root), 'add', '--', 'v24/ui/control.py'], check=True)
        tracked = subprocess.check_output(['git', '-C', str(root), 'ls-files'], text=True)
        assert tracked.splitlines() == ['v24/ui/control.py']
        mutate = 'from pathlib import Path; Path("v24/ui/control.py").write_text("# changed source\\n")'
        code, receipt = execute(root, Path(directory) / 'drift', [('ui', ['-c', mutate])])
        assert code == 1 and receipt['errors'] == ['source_drift']
        assert not receipt['source_unchanged'] and not receipt['milestone_acceptance']
        # Deleting or adding a matched source also changes the identity map.
        manifest = json.loads((root / runner.SOURCE_MANIFEST).read_text())
        add = ('from pathlib import Path; p=Path("v24/session/new.py"); '
               'p.parent.mkdir(); p.write_text("# new source\\n")')
        code, receipt = execute(root, Path(directory) / 'addition', [('ui', ['-c', add])])
        assert code == 1 and 'source_drift' in receipt['errors']


def scratch_write_not_drift():
    with tempfile.TemporaryDirectory(prefix='v24-m4-contract-') as directory:
        root = fixture(directory)
        write = ('from pathlib import Path; '
                 'paths=[".pgdata/data", ".venv/generated.py", ".uidata/session.json", '
                 '"prompt-exports/log", "scratch/output", "logs/test.log", '
                 '"v24/session/__pycache__/generated.py", "uv.lock"]; '
                 'paths += ["v24/sql/__pycache__/generated.py", "v24/sql/logs/output", '
                 '"v24/sql/scratch/output", "v24/sql/uv.lock"]; '
                 '[(p.parent.mkdir(parents=True, exist_ok=True), p.write_text("runtime")) '
                 'for p in map(Path,paths)]')
        code, receipt = execute(root, Path(directory) / 'scratch', [('ui', ['-c', write])])
        assert code == 0 and receipt['source_unchanged']
        assert receipt['errors'] == [] and receipt['results'][0]['errors'] == []
        assert not any(p.startswith('v24/sql/') for p in receipt['source_after'])


def main():
    for test in (authoritative_manifest, nonzero_and_skip_fail, unique_receipt_paths,
                 historical_receipts_untouched, source_drift_fails, scratch_write_not_drift):
        test()
        print(f'[passed] {test.__name__}')
    print('[passed] v24 M4 runner contracts; cases=6')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
