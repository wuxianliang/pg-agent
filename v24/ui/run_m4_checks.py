#!/usr/bin/env python3
"""Authoritative 48-command M4 gate; private PGDATA, fake providers, no skips.

Use --log-dir with a fresh directory. --only produces an incomplete receipt.
The historical M5 checkpoint_m4 (16 commands) is never read or rebuilt here.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SOURCE_MANIFEST = 'v24/ui/m4_source_manifest.json'
RECEIPT_FORMAT = 'v24-session-m4-acceptance-v1'
RECEIPT_NAME = 'acceptance-receipt.json'
S13 = ('contracts', 'descriptor', 'pages', 'registry', 'renderers', 'results',
       'schema', 'tools', 'vectors', 'line_json', 'lifecycle', 'wiring', 'node')
# Entry shape: (group, argv, expect_exit=0, expect_last_contains=None).
# The two module-entry assertions run inside test_real_entry.py (section 7.2).
CHECKS = (
    ('kernel', ['v24/kernel/test_m0_inventory.py'], 0, None),
    ('kernel', ['v24/kernel/test_m1_contracts.py'], 0, None),
    ('kernel', ['v24/kernel/test_m1_driver.py'], 0, None),
    ('kernel', ['v24/kernel/test_m1_hostdb_surface.py'], 0, None),
    ('kernel', ['v24/kernel/test_m2_session_sql.py'], 0, None),
    ('kernel', ['v24/kernel/test_m2_permissions.py'], 0, None),
    ('kernel', ['v24/kernel/test_m2_concurrency.py'], 0, None),
    ('kernel', ['v24/kernel/test_m2_migration.py'], 0, None),
    ('kernel', ['v24/kernel/test_m2_import.py'], 0, None),
    ('kernel', ['v24/kernel/test_m2_session_port.py'], 0, None),
    ('kernel', ['v24/kernel/test_m3_import.py'], 0, None),
    ('kernel', ['v24/kernel/test_m3_cutover.py'], 0, None),
    ('kernel', ['v24/kernel/test_m3_v27_contract.py'], 0, None),
    ('kernel', ['v24/kernel/test_m4_closeout.py'], 0, None),
    ('ui', ['v24/ui/test_ui_gate.py'], 0, None),
    *(('s13', [f'v24/s13/test_{name}.py', *(['--node'] if name == 'node' else [])], 0, None)
      for name in S13),
    ('backend', ['v24/ui/test_backend_regressions.py'], 0, None),
    ('artifacts', ['v24/ui/test_artifact_regressions.py'], 0, None),
    ('session', ['v24/session/test_session_verbs.py'], 0, None),
    ('session', ['v24/session/test_session_driver.py'], 0, None),
    ('host', ['v24/host/test_worker_phases.py'], 0, None),
    ('session', ['v24/ui/test_session_backend.py'], 0, None),
    ('session', ['v24/ui/test_session_api.py'], 0, None),
    ('contracts', ['v24/ui/test_m4_checks.py'], 0, None),
    ('entry', ['v24/ui/test_real_entry.py'], 0, None),
    *(('host', [f'v24/{stage}/test_{gate}.py'], 0, None)
      for stage, gate in (('s4', 'g2b'), ('s5', 'g4'), ('s7', 'g6'),
                          ('s10', 'g9'), ('s11', 'g10'), ('s12', 'g11'))),
    ('frozen', ['v24/cordis/dp4/test_closeout.py'], 0, None),
    ('frozen', ['v24/cordis/dp5/test_boundaries.py'], 0, None),
    ('frozen', ['v24/cordis/dp6/test_boundaries.py'], 0, None),
    ('manifest', ['v24/load.py'], 0, None),
    ('manifest', ['v24/s1/setup_db.py', '--self-check'], 0, None),
)
GROUPS = tuple(dict.fromkeys(row[0] for row in CHECKS))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_hashes(root, manifest):
    paths = {root / SOURCE_MANIFEST}
    for pattern in manifest['include']:
        # Include files recursively for the explicit SQL tree, not directories.
        paths.update(root.glob(pattern + '/*' if pattern.endswith('/**') else pattern))
        if not any(char in pattern for char in '*?['):
            paths.add(root / pattern)
    return {str(path.relative_to(root)): digest(path) if path.is_file() else None
            for path in sorted(paths)
            if not path.is_dir()
            and not set(path.relative_to(root).parts) & set(manifest['exclude_parts'])
            and path.name not in manifest['exclude_names']}


def private_file(path, raw):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(raw)
    path.chmod(0o600)


def check_id(index, group, argv):
    target = argv[1] if argv[0] == '-m' else argv[0]
    name = Path(target).stem if argv[0] != '-m' else target.replace('.', '-')
    return f'{index:02d}-{group}-{name}'


def validate_log_dir(logs, root, manifest):
    historical = (root / 'prompt-exports/v24-m5-evidence').resolve()
    if logs.is_relative_to(historical):
        raise ValueError('historical_evidence_log_dir')
    for pattern in manifest['include']:
        parent = (root / pattern.split('*', 1)[0]).parent
        if '*' in pattern:
            parent = root / pattern.split('*', 1)[0].rstrip('/')
        parent = parent.resolve()
        if logs == parent or logs.is_relative_to(parent):
            raise ValueError('log_dir_inside_source_set')
    # A fresh directory also prevents overwriting any existing receipt or log.
    logs.mkdir(parents=True, mode=0o700, exist_ok=False)
    logs.chmod(0o700)


def run_checks(checks, log_dir, *, only=None, root=ROOT):
    root = Path(root).resolve()
    logs = Path(log_dir).resolve()
    manifest = json.loads((root / SOURCE_MANIFEST).read_text())
    validate_log_dir(logs, root, manifest)
    before = source_hashes(root, manifest)
    results = []
    selected = [(i, entry) for i, entry in enumerate(checks, 1)
                if only is None or entry[0] == only]
    failures = ['source_missing'] if any(value is None for value in before.values()) else []
    try:
        with tempfile.TemporaryDirectory(prefix='v24-session-m4-private-') as directory:
            private = Path(directory)
            private.chmod(0o700)
            bootstrap = private / 'bootstrap'
            bootstrap.mkdir(mode=0o700)
            private_file(bootstrap / 'sitecustomize.py', (
                'import os\nfrom pathlib import Path\n'
                'try:\n'
                '    import server\n'
                '    server.PGDATA = Path(os.environ["V24_M4_CHECK_PGDATA"]).resolve()\n'
                'except BaseException:\n'
                '    os.write(2, b"private_pgdata_bootstrap_failed\\n")\n'
                '    os._exit(97)\n'
            ).encode())
            environment = {key: value for key, value in os.environ.items()
                           if not key.startswith(('PG', 'DEEPSEEK_', 'OPENAI_', 'V24_'))}
            environment.update(PYTHONPATH=os.pathsep.join((str(bootstrap), str(root), str(ROOT))),
                               V24_M4_CHECK_PGDATA=str(private / 'pgdata'),
                               UV_NO_ENV_FILE='1', UV_OFFLINE='1',
                               PYTHONDONTWRITEBYTECODE='1', V24_UI_MODE='fake')
            for index, entry in selected:
                if failures:
                    break
                group, argv, *expect = entry
                expect_exit = expect[0] if expect else 0
                expect_last_contains = expect[1] if len(expect) > 1 else None
                identifier = check_id(index, group, argv)
                command = [sys.executable, *argv]
                log = logs / (identifier + '.log')
                source_before = source_hashes(root, manifest)
                fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, 'wb') as output:
                    try:
                        process = subprocess.run(command, cwd=root, env=environment,
                                                 stdout=output, stderr=subprocess.STDOUT)
                        code = process.returncode
                    except OSError:
                        output.write(b'command_launch_failed\n')
                        code = None
                log.chmod(0o600)
                raw = log.read_bytes()
                lines = raw.decode('utf-8', errors='replace').splitlines()
                last = lines[-1] if lines else ''
                source_after = source_hashes(root, manifest)
                errors = []
                if code != expect_exit:
                    errors.append('unexpected_exit')
                if b'[SKIP]' in raw:
                    errors.append('skip_in_log')
                if expect_last_contains is not None and expect_last_contains not in last:
                    errors.append('unexpected_last_line')
                if source_before != before or source_after != before:
                    errors.append('source_drift')
                row = dict(id=identifier, group=group, argv=argv, command=command,
                           reproduce_command=['uv', 'run', 'python', *argv],
                           expect_exit=expect_exit, expect_last_contains=expect_last_contains,
                           exit=code, last_line=last, log=str(log), sha256=digest(log),
                           source_before=source_before, source_after=source_after,
                           source_unchanged=source_before == source_after == before,
                           errors=errors, passed=not errors)
                results.append(row)
                print(json.dumps({k: row[k] for k in ('id', 'exit', 'last_line', 'log', 'errors')}), flush=True)
                if errors:
                    failures.extend(errors)
                    break
    except OSError:
        failures.append("runner_io_error")
    after = source_hashes(root, manifest)
    if before != after and 'source_drift' not in failures:
        failures.append('source_drift')
    complete = (only is None and checks == CHECKS and len(results) == len(CHECKS)
                and not failures and len(CHECKS) == 48)
    receipt = dict(format=RECEIPT_FORMAT, status='complete' if complete else 'incomplete',
                   milestone_acceptance=complete, only=only, expected_checks=len(selected),
                   executed_checks=len(results), checks_passed=not failures and bool(results),
                   source_manifest=SOURCE_MANIFEST, source_before=before, source_after=after,
                   source_unchanged=before == after, errors=failures, results=results)
    receipt_path = logs / RECEIPT_NAME
    private_file(receipt_path, (json.dumps(receipt, indent=2) + '\n').encode())
    passed = receipt['checks_passed']
    print(f'[{"passed" if passed else "failed"}] M4 {receipt["status"]}; '
          f'commands={len(results)}; receipt={receipt_path}', flush=True)
    return 0 if passed else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--log-dir', type=Path, required=True)
    parser.add_argument('--only', choices=GROUPS)
    args = parser.parse_args(argv)
    try:
        return run_checks(CHECKS, args.log_dir, only=args.only)
    except (OSError, ValueError) as exc:
        print(f'[failed] M4 runner: {type(exc).__name__}: {exc}', flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
