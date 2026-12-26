"""A1 review regression controls, including real OS process cleanup.

Run this script under the outer network guard. Children inherit that policy;
no nested sandbox initialization, provider, DB or later product probes.
"""
from __future__ import annotations

import argparse
from contextlib import closing, redirect_stdout
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v25.harness.common import ContractError, EvidenceStore, sha256
from v25.harness import m1_build as build_module
from v25.harness.m1_a1_deps import DependencySources, REGISTRY
from v25.harness.m1_a1_identity import (PROFILE, RUST_FILES, WORKSPACE, a1_source_identity,
    compare_graph, package_rows, require)
from v25.harness.m1_a1_process import drain_group, group_exists, owned_command, require_group_gone
from v25.harness.m1_build import (Build, TOOLBIN, approved_packages, build_environment, configure_tools,
    copy_cache, package_diff, publication_guard, publication_state, publish_configuration,
    reference_manifest, validate_version)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepared-cargo-home', type=Path, required=True)
    parser.add_argument('--evidence-dir', type=Path, required=True)
    args = parser.parse_args(argv)
    store = EvidenceStore(args.evidence_dir)
    before = a1_source_identity()
    store.write('source-before.json', before)
    cases, executions = [], []

    def reject(case, reason, call):
        try:
            call()
        except ContractError as error:
            require(str(error) == reason, 'review_wrong_reason:' + case)
        else:
            raise ContractError('review_negative_accepted:' + case)
        cases.append(dict(id=case, status='PASS', reason=reason))

    def positive(case, call):
        call()
        cases.append(dict(id=case, status='PASS'))

    def command(case, argv, environment, cwd, **kwargs):
        execution = owned_command(argv, environment, cwd=cwd, store=store, **kwargs)
        out = store.write('commands/' + case + '.stdout', execution.pop('stdout'), raw=True)
        err = store.write('commands/' + case + '.stderr', execution.pop('stderr'), raw=True)
        row = dict(id=case, argv=list(map(str, argv)), environment=environment, cwd=str(cwd),
                   stdout=out, stderr=err, inherited_outer_network_guard=True, **execution)
        store.write('commands/' + case + '.json', row)
        executions.append(row)
        return row

    # R01: archive-unchanged mutations of the actual extracted source are rejected.
    package = next(p for p in approved_packages() if p['name'] == 'sha2')
    source_home = store.path / 'dependency-fixture'
    archive = source_home / 'registry/cache' / REGISTRY / (package['name'] + '-' + package['version'] + '.crate')
    archive.parent.mkdir(parents=True, mode=0o700)
    archive.write_bytes((args.prepared_cargo_home / archive.relative_to(source_home)).read_bytes())
    dependencies = DependencySources(source_home, [package])
    positive('R01-unpack-approved', dependencies.unpack_fresh)
    manifest = next(iter(dependencies.manifests.values()))
    base = source_home / 'registry/src' / REGISTRY / manifest['package']
    target = base / next(row['path'] for row in manifest['files'] if row['path'].endswith('.rs'))
    original = target.read_bytes()
    target.write_bytes(original + b'\n// changed extracted source\n')
    reject('R01-src-changed-archive-unchanged', 'a1_dependency_source_drift', dependencies.verify)
    require(sha256(archive.read_bytes()) == package['checksum'], 'review_archive_changed')
    target.write_bytes(original)
    extra = base / 'unregistered.rs'
    extra.write_text('// extra\n')
    reject('R01-src-added', 'a1_dependency_source_drift', dependencies.verify)
    extra.unlink()
    target.unlink()
    reject('R01-src-deleted', 'a1_dependency_source_drift', dependencies.verify)
    target.symlink_to(archive)
    reject('R01-src-symlink', 'a1_dependency_source_symlink', dependencies.verify)
    target.unlink()
    target.write_bytes(original)
    positive('R01-restored-still-approved', dependencies.verify)
    reject('R01-no-reuse-existing-src', 'a1_dependency_sources_not_fresh', dependencies.unpack_fresh)

    # R02: physically replace a fixture file at the exact read boundary and
    # restore it before the next source check. The copy must not be registered.
    fixture = store.path / 'copy-race-root'
    shutil.copytree(ROOT / WORKSPACE, fixture / WORKSPACE)
    recipe = json.loads((ROOT / 'v25/gate/rust_deps.json').read_bytes())
    captured = [dict(path=WORKSPACE + '/' + relative, size=(fixture / WORKSPACE / relative).stat().st_size,
                     sha256=sha256((fixture / WORKSPACE / relative).read_bytes())) for relative in sorted(RUST_FILES)]
    copier = Build.__new__(Build)
    copier.recipe, copier.source = recipe, dict(files=captured)
    copier.work = store.path / 'copy-race-output'
    copier.work.mkdir(mode=0o700)
    copier.copies, copier.pending_lock_copies = {}, set()
    victim = fixture / WORKSPACE / 'crates/pump/src/lib.rs'
    trusted = victim.read_bytes()
    read_bytes = Path.read_bytes
    race_observed = []
    def replace_restore(path):
        if path == victim and not race_observed:
            race_observed.append(True)
            path.write_bytes(b'// replacement during copy\n')
            try:
                return read_bytes(path)
            finally:
                path.write_bytes(trusted)
        return read_bytes(path)
    with patch.object(build_module, 'ROOT', fixture), patch.object(Path, 'read_bytes', replace_restore):
        reject('R02-replace-then-restore', 'a1_copy_source_identity_mismatch', lambda: copier.workspace_copy('bad'))
    require(race_observed == [True] and victim.read_bytes() == trusted and not copier.copies,
            'review_copy_race_not_reproduced')
    with patch.object(build_module, 'ROOT', fixture):
        positive('R02-copy-bound-to-source', lambda: copier.workspace_copy('good'))

    profile = json.loads((ROOT / PROFILE).read_bytes())
    full, gate = profile['graphs']['probe'], profile['graphs']['gate-fake']
    gate_names = {row['package'] for row in gate}
    live_only = next(row for row in full if row['package'] not in gate_names and row['package'].startswith('webpki-roots@'))
    contaminated = sorted(deepcopy(gate) + [deepcopy(live_only)], key=lambda row: row['package'])
    reject('R05-live-only-node-left-in-gate', 'a1_gate_closure_incomplete',
           lambda: compare_graph(contaminated, full, 'gate-fake', expected_gate=gate))
    reject('R05-missing-gate-reference', 'a1_gate_reference_missing', lambda: compare_graph(gate, full, 'gate-fake'))
    positive('R05-exact-reference', lambda: compare_graph(gate, full, 'gate-fake', expected_gate=gate))

    for name, raw in (
        ('rustc', b'rustc 1.96.0 (hash)\nhost: aarch64-apple-darwin\n'),
        ('cargo', b'cargo 1.96.0 (hash)\nhost: aarch64-apple-darwin\n'),
        ('rustfmt', b'rustfmt 1.9.0-stable (hash)'), ('clippy', b'clippy 0.1.96 (hash)'),
    ):
        positive('R08-version-' + name, lambda name=name, raw=raw: validate_version(name, raw))
        reject('R08-wrong-' + name, 'a1_wrong_' + name + '_version',
               lambda name=name, raw=raw: validate_version(name, raw.replace(b' (', b'-nightly (')))
    changed_recipe = deepcopy(recipe)
    changed_recipe['candidates'][0]['features'].append('unapproved')
    reject('R09-probe-recipe-drift', 'a1_probe_recipe_drift', lambda: reference_manifest(changed_recipe))
    positive('R09-approved-recipe', lambda: reference_manifest(recipe))
    actual = deepcopy(approved_packages())
    changed = deepcopy(actual)
    changed[0]['checksum'] = '0' * 64
    delta = package_diff(changed, actual)
    require(delta['added'] == [changed[0]] and delta['removed'] == [actual[0]], 'review_diff_not_computed')
    cases.append(dict(id='R07-real-set-difference', status='PASS'))

    reject('R06-missing-lock-field', 'a1_lock_package_field', lambda: package_rows({}))
    reject('R06-missing-checksum-field', 'a1_package_field', lambda: package_rows(dict(package=[dict(name='x', version='1', source='registry')])) )
    for error in (KeyError('PRIVATE_PAYLOAD'), StopIteration('PRIVATE_PAYLOAD'), TypeError('PRIVATE_PAYLOAD'),
                  ContractError('PRIVATE_PAYLOAD')):
        child_store = store.path / ('failure-' + type(error).__name__)
        output = io.StringIO()
        with patch.object(build_module, 'Build', side_effect=error), redirect_stdout(output):
            code = build_module.main(['--phase', 'verify', '--prepared-cargo-home', str(args.prepared_cargo_home),
                                      '--evidence-dir', str(child_store)])
        report = json.loads((child_store / 'result.json').read_bytes())
        require(code == 1 and report['reason'] == type(error).__name__ and 'PRIVATE_PAYLOAD' not in output.getvalue(),
                'review_unstable_exception')
        cases.append(dict(id='R06-stable-' + type(error).__name__, status='PASS'))

    publication_root = store.path / 'publication-root'
    (publication_root / WORKSPACE).mkdir(parents=True, mode=0o700)
    (publication_root / PROFILE).parent.mkdir(parents=True, mode=0o700)
    publish_store = EvidenceStore(store.path / 'partial-publication')
    original_write = build_module.private_file_excl
    def fail_second(path, raw):
        if path == publication_root / PROFILE:
            raise OSError('PRIVATE_PAYLOAD')
        return original_write(path, raw)
    with patch.object(build_module, 'private_file_excl', fail_second):
        reject('R10-second-publication-write-fails', 'a1_publication_repair_required',
               lambda: publish_configuration(publication_root, b'lock-witness', b'profile-witness', publish_store))
    state = publication_state(publication_root)
    require(state['lock']['sha256'] == sha256(b'lock-witness') and not state['profile']['exists'], 'review_partial_state')
    retry_store = EvidenceStore(store.path / 'partial-retry')
    reject('R10-partial-retry-no-overwrite', 'a1_publication_repair_required',
           lambda: publication_guard(publication_root, retry_store))
    require((publication_root / WORKSPACE / 'Cargo.lock').read_bytes() == b'lock-witness', 'review_partial_overwrite')

    config = store.path / 'tool-config'
    configure_tools(config)
    cache_store = EvidenceStore(store.path / 'control-cache-copy')
    test_home = store.path / 'control-cargo-home'
    copy_cache(args.prepared_cargo_home, test_home, cache_store)
    cwd = Path(tempfile.mkdtemp(prefix='v25-a1-controls-', dir='/private/tmp')).resolve()
    try:
        hostile = store.path / 'hostile-config'
        hostile.mkdir(mode=0o700)
        (hostile / 'clippy.toml').write_text('disallowed-names = ["a1_marker"]\n')
        with patch.dict(os.environ, HOME=str(hostile), CLIPPY_CONF_DIR=str(hostile),
                        RUSTFLAGS='--invalid', UV_PROJECT_ENVIRONMENT='/invalid'):
            env = build_environment(test_home, store.path / 'private-target', config)
        require(env['HOME'] == str(config / 'home') and env['CLIPPY_CONF_DIR'] == str(config / 'lint') and
                'RUSTFLAGS' not in env and 'UV_PROJECT_ENVIRONMENT' not in env, 'review_ambient_environment')
        cases.append(dict(id='R04-private-HOME-and-lint-environment', status='PASS'))
        fmt_root = store.path / 'fmt-ancestor'
        fmt_root.mkdir(mode=0o700)
        (fmt_root / '.rustfmt.toml').write_text('hard_tabs = true\n')
        rust_file = fmt_root / 'sample.rs'
        rust_file.write_text('fn main() {\n    println!("sample");\n}\n')
        wrong_fmt = command('R04-rustfmt-ambient-positive', [TOOLBIN / 'rustfmt', '--check', rust_file], env, cwd)
        fixed_fmt = command('R04-rustfmt-fixed-empty', [TOOLBIN / 'rustfmt', '--check', '--config-path', config / 'rustfmt.toml', rust_file], env, cwd)
        require(wrong_fmt['exit'] == 1 and fixed_fmt['exit'] == 0, 'review_rustfmt_config_not_fixed')
        cases.append(dict(id='R04-real-rustfmt-config-precedence', status='PASS'))
        lint_root = store.path / 'lint-ancestor'
        (lint_root / 'src').mkdir(parents=True, mode=0o700)
        (lint_root / 'clippy.toml').write_text('disallowed-names = ["a1_marker"]\n')
        (lint_root / 'Cargo.toml').write_text('[package]\nname="a1-lint-control"\nversion="0.0.0"\nedition="2024"\n[workspace]\n')
        (lint_root / 'src/main.rs').write_text('fn main() { let a1_marker = 1; println!("{a1_marker}"); }\n')
        lock_row = command('R04-clippy-control-lock', [TOOLBIN / 'cargo', 'generate-lockfile', '--manifest-path', lint_root / 'Cargo.toml', '--offline'], env, cwd)
        require(lock_row['exit'] == 0, 'review_control_lock_failed')
        clippy_argv = [TOOLBIN / 'cargo', 'clippy', '--manifest-path', lint_root / 'Cargo.toml', '--locked', '--offline', '--', '-D', 'clippy::disallowed_names']
        hostile_env = dict(env, CLIPPY_CONF_DIR=str(hostile), CARGO_TARGET_DIR=str(store.path / 'hostile-target'))
        wrong_clippy = command('R04-clippy-ambient-positive', clippy_argv, hostile_env, cwd)
        fixed_clippy = command('R04-clippy-fixed-empty', clippy_argv, env, cwd)
        require(wrong_clippy['exit'] == 101 and fixed_clippy['exit'] == 0, 'review_clippy_config_not_fixed')
        cases.append(dict(id='R04-real-clippy-config-precedence', status='PASS'))

        def child_program(ready, close_pipes):
            return ('import os,signal,time\nfrom pathlib import Path\n'
                'signal.signal(signal.SIGTERM,signal.SIG_IGN)\n'
                + ('os.close(1);os.close(2)\n' if close_pipes else '')
                + 'Path(' + repr(str(ready)) + ').write_text(str(os.getpid()))\n'
                'while True:time.sleep(0.1)\n')
        def tree_program(ready, close_pipes=False, parent_exits=False):
            return ('import signal,subprocess,sys,time\nfrom pathlib import Path\n'
                'signal.signal(signal.SIGTERM,signal.SIG_IGN)\n'
                'p=subprocess.Popen([sys.executable,"-c",' + repr(child_program(ready, close_pipes)) + '])\n'
                'while not Path(' + repr(str(ready)) + ').exists():time.sleep(0.01)\n'
                + ('raise SystemExit(0)\n' if parent_exits else 'while True:time.sleep(0.1)\n'))
        def watch(ready, observed, send_signal=None):
            deadline = time.monotonic() + 10
            while not ready.exists() and time.monotonic() < deadline:
                time.sleep(0.005)
            require(ready.exists(), 'review_child_not_ready')
            pid = int(ready.read_text())
            with closing(select.kqueue()) as queue:
                queue.control([select.kevent(pid, filter=select.KQ_FILTER_PROC,
                    flags=select.KQ_EV_ADD | select.KQ_EV_ENABLE, fflags=select.KQ_NOTE_EXIT)], 0, 0)
                observed.update(pid=pid, registered=True)
                if send_signal is not None:
                    os.kill(os.getpid(), send_signal)
                events = queue.control(None, 1, 12)
                observed['exit_seen'] = any(e.fflags & select.KQ_NOTE_EXIT for e in events)

        for case, cancel_signal, close_pipes, parent_exits in (
            ('R03-timeout-kill-group', None, False, False),
            ('R03-cancel-TERM', signal.SIGTERM, False, False),
            ('R03-cancel-INT', signal.SIGINT, False, False),
            ('R03-closed-pipe-descendant', None, True, True),
        ):
            ready = store.path / (case + '.pid')
            observed = {}
            # For the closed-pipe case leave time to register an independent
            # kernel exit witness before the leader returns.
            program = tree_program(ready, close_pipes, parent_exits)
            if parent_exits:
                program = program.replace('raise SystemExit(0)', 'time.sleep(0.2);raise SystemExit(0)')
            watcher = threading.Thread(target=watch, args=(ready, observed, cancel_signal))
            watcher.start()
            row = command(case, [sys.executable, '-c', program], env, cwd, timeout=1.0, grace=0.15)
            watcher.join(timeout=15)
            require(not watcher.is_alive() and observed.get('exit_seen') is True and row['cleanup']['leader_reaped'] and
                    row['cleanup']['group_gone'], 'review_cleanup_not_observed')
            if cancel_signal is not None:
                require(row['cancelled'] is True, 'review_cancel_not_handled')
            elif parent_exits:
                require(row['exit'] == 0 and row['cleanup']['found_after_leader_reap'] and row['cleanup']['extra_kill'],
                        'review_pipe_independent_cleanup_missing')
            else:
                require(row['timeout'] and row['cleanup']['leader_killed'], 'review_timeout_not_escalated')
            try:
                os.waitpid(row['cleanup']['leader_pid'], os.WNOHANG)
            except ChildProcessError:
                pass
            else:
                raise ContractError('review_direct_child_not_reaped')
            store.write(case + '-observer.json', observed)
            cases.append(dict(id=case, status='PASS'))

        # Demonstrate the original failure mode with a real descendant that
        # closed its pipes. Detect it, then perform the real cleanup as well.
        ready = store.path / 'R03-negative.pid'
        observed = {}
        watcher = threading.Thread(target=watch, args=(ready, observed))
        watcher.start()
        argv = [sys.executable, '-c', tree_program(ready, close_pipes=True)]
        leader = subprocess.Popen(argv, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
        try:
            deadline = time.monotonic() + 10
            while not observed.get('registered') and time.monotonic() < deadline:
                time.sleep(0.005)
            require(observed.get('registered'), 'review_negative_not_ready')
            leader.kill()
            stdout, stderr = leader.communicate(timeout=3)
            require(group_exists(leader.pid), 'review_negative_descendant_not_alive')
            reject('R03-direct-child-only-cleanup-rejected', 'a1_owned_group_still_alive', lambda: require_group_gone(leader.pid))
        finally:
            if leader.poll() is None:
                leader.kill()
                leader.communicate(timeout=3)
            cleanup = drain_group(leader.pid, grace=0.15)
            watcher.join(timeout=15)
        require(observed.get('exit_seen') is True and cleanup['group_gone'], 'review_negative_cleanup_failed')
        store.write('R03-negative-observer.json', dict(argv=argv, leader_exit=leader.returncode,
            stdout=store.write('R03-negative.stdout', stdout, raw=True),
            stderr=store.write('R03-negative.stderr', stderr, raw=True), observer=observed, cleanup=cleanup))
    finally:
        cwd.rmdir()
        store.write('cleanup.json', dict(temporary_cwd=str(cwd), removed=True))
    require(a1_source_identity() == before, 'review_source_drift')
    store.write('source-after.json', a1_source_identity())
    report = dict(format='v25-a1-review-controls', v=1, status='PASS_A1_REVIEW_CONTROLS',
                  case_count=len(cases), cases=cases, executions=executions,
                  source_aggregate=before['aggregate'], milestone_acceptance=False, m1_complete=False)
    store.write('review-controls.json', report)
    print(json.dumps(dict(status=report['status'], cases=len(cases))))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
