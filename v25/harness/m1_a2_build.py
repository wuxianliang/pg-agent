"""A2 offline builds using the reviewed A1 input/process safeguards.

This explicit stage does not enable the M1 runner or weaken A1's exact files.
"""
import argparse
import json
import shutil
import re
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from v25.harness.common import EvidenceStore, canonical, sha256, assert_import_closure, Unverified
from v25.harness.m1_build import Build, publication_guard, stable_reason as a1_stable_reason
from v25.harness.m1_a1_identity import package_rows, load, compare_packages, require
from v25.harness.m1_a2_identity import A2Inputs, validate_workspace, RUST_FILES, validate_profile


def stable_reason(error):
    reason = str(error)
    if reason.startswith('a2_') and re.fullmatch(r'[A-Za-z0-9_:-]{1,160}', reason):
        return reason
    return a1_stable_reason(error)


class A2Build(Build):
    rust_files = RUST_FILES
    replay_files = None
    python_env_limit = None

    def __init__(self, home, store, *, inputs=None):
        self.input_snapshot = inputs if inputs is not None else A2Inputs.capture()
        self.input_snapshot.check()
        self.disk_sequence = 0
        self.driver = None
        self.request_identity = None
        self.disk_store = store
        self.disk_check('before-cache-copy', minimum=2 * 1024**3)
        super().__init__(home, store)

    def disk_check(self, phase, *, minimum=1024**3):
        free = shutil.disk_usage(ROOT).free
        self.disk_store.write(f'disk/{self.disk_sequence:04}.json', dict(phase=phase, free_bytes=free, minimum_free_bytes=minimum))
        self.disk_sequence += 1
        if free < minimum:
            raise Unverified('a2_disk_floor')

    def assert_stable(self):
        self.input_snapshot.check()
        self.disk_check('command-or-seal-boundary')
        if self.driver is not None:
            path = Path(self.driver['path'])
            require(path.is_file() and not path.is_symlink() and path.stat().st_size == self.driver['size'] and
                sha256(path.read_bytes()) == self.driver['sha256'], 'a2_driver_binary_drift')
        if self.request_identity is not None:
            path = Path(self.request_identity['path'])
            require(path.is_file() and not path.is_symlink() and path.stat().st_size == self.request_identity['size'] and
                sha256(path.read_bytes()) == self.request_identity['sha256'], 'a2_replay_input_drift')
        return super().assert_stable()

    def source_identity(self):
        self.input_snapshot.check()
        return self.input_snapshot.source

    def freeze(self, *args, **kwargs):
        require(False, 'a2_a1_freeze_forbidden')

    def verify(self, *args, **kwargs):
        require(False, 'a2_a1_verify_forbidden')

    def validate_workspace(self, base, recipe, *, pending_lock=False):
        return validate_workspace(base, recipe, pending_lock=pending_lock)

    def command_environment(self, target):
        env = super().command_environment(target)
        if self.python_env_limit is not None:
            env['PYTHONINTMAXSTRDIGITS'] = str(self.python_env_limit)
        if self.replay_files is not None:
            env.update(V25_A2_REQUEST_FILE=str(self.replay_files[0]), V25_A2_RESPONSE_FILE=str(self.replay_files[1]))
        return env

    def verify_a2(self, request, response):
        self.request_identity = dict(path=str(request), size=request.stat().st_size, sha256=sha256(request.read_bytes()))
        self.store.write('replay-input-identity.json', self.request_identity)
        publication_guard(ROOT, self.store)
        crate = self.workspace_copy('workspace', pending_lock=True)
        self.crate = crate
        self.toolchain()
        self.cargo('regenerate-formal-lock', crate, ['generate-lockfile', '--offline'])
        expected = next(row for row in self.source['files'] if row['path'] == 'v25/rust/Cargo.lock')
        raw = (crate / 'Cargo.lock').read_bytes()
        require(len(raw) == expected['size'] and sha256(raw) == expected['sha256'], 'a2_formal_lock_drift')
        self.pending_lock_copies.remove(str(crate))
        self.copies[str(crate)] = self.copy_snapshot(crate)
        compare_packages(package_rows(load(crate / 'Cargo.lock')), self.packages)
        graphs = self.graphs(crate)
        profile = validate_profile(crate, graphs)
        self.cargo('offline-fetch', crate, ['fetch', '--locked', '--offline'])
        self.cargo('fmt', crate, ['fmt', '--all', '--', '--check', '--config-path', self.config / 'rustfmt.toml'])
        self.cargo('clippy-fake', crate, ['clippy', '--workspace', '--all-targets', '--no-default-features',
            '--features', 'gate-fake', '--locked', '--offline', '--', '-D', 'warnings'])
        self.cargo('build-fake-binaries', crate, ['build', '--workspace', '--bins', '--no-default-features',
            '--features', 'gate-fake', '--locked', '--offline'], target='candidate-target')
        require(request.is_file() and not response.exists(), 'a2_replay_files')
        self.replay_files = (request, response)
        try:
            self.cargo('rust-tests-fake', crate, ['test', '--workspace', '--no-default-features', '--features', 'gate-fake', '--locked', '--offline', '--', '--nocapture'])
        finally:
            self.replay_files = None
        drivers = [p for p in (self.work / 'checks-target/debug/deps').glob('a2_contract_driver-*') if p.is_file() and p.stat().st_mode & 0o111]
        require(len(drivers) == 1, 'a2_driver_binary_set')
        self.driver = dict(path=str(drivers[0]), size=drivers[0].stat().st_size, sha256=sha256(drivers[0].read_bytes()))
        self.store.write('driver-binary.json', self.driver)
        self.binaries = self.binary_identity()
        self.cargo('default-fake', crate, ['check', '--workspace', '--all-targets', '--locked', '--offline'])
        self.cargo('live-http-compile-only', crate, ['check', '-p', 'pg-agent-pump', '--bin', 'pg-agent-pump',
            '--no-default-features', '--features', 'live-http', '--locked', '--offline'])
        for label, features, marker in (
            ('both-features', ['--features', 'gate-fake,live-http'], 'a1_transport_features_mutually_exclusive'),
            ('neither-feature', [], 'a1_transport_feature_required'),
        ):
            self.cargo(label, crate, ['check', '-p', 'pg-agent-pump', '--lib', '--no-default-features',
                *features, '--locked', '--offline'], expected=101, diagnostic=marker)
        for binary in self.binaries:
            require(self.command('refusal-' + binary['name'], [binary['path'], '--a1-no-runtime'], expected=2,
                diagnostic='a1_skeleton_incomplete') == b'', 'a2_product_stdout')
        self.profile = profile
        self.python_integer_environments()
        self.seal('build-identity.json', 'PASS_A2_BUILD')

    def python_integer_environments(self):
        program = '''import json,sys
rows=[]
for n in (639,640,641,4299,4300,4301,4999,5000,5001):
    try:
        value=json.loads('7'*n)
        rendered=json.dumps(value)
        result='accepted' if len(rendered)==n else 'wrong_length'
    except ValueError:
        result='ValueError'
    rows.append([n,result])
print(json.dumps(dict(limit=sys.get_int_max_str_digits(),rows=rows)))
'''
        observations = []
        for limit in (None, 0, 640, 5000):
            self.python_env_limit = limit
            try:
                raw = self.command('python-integer-env-' + str(limit), [sys.executable, '-s', '-c', program])
            finally:
                self.python_env_limit = None
            actual = json.loads(raw)
            expected_limit = 4300 if limit is None else limit
            require(actual == dict(limit=expected_limit, rows=[[n, 'accepted' if expected_limit == 0 or n <= expected_limit else 'ValueError']
                for n in (639,640,641,4299,4300,4301,4999,5000,5001)]), 'a2_python_integer_environment')
            observations.append(actual)
        self.store.write('python-integer-environments.json', observations)

    def seal(self, name, status):
        self.assert_stable()
        after = self.source_identity()
        require(after == self.source, 'a2_source_drift')
        assert_import_closure(after)
        identity = dict(format='v25-a2-build-identity', v=1, stage='A2', status=status,
            source_before=self.source, source_after=after, python_inputs=self.input_snapshot.python, tools=self.tools, cache=self.cache,
            dependency_sources=self.dependencies.verify(), dependency_manifest_sha256=self.dependencies.manifest_sha256,
            copied_build_inputs=self.copies, config_profile=self.profile,
            binaries=self.binaries, driver_binary=self.driver, replay_input=self.request_identity,
            commands=self.commands, live_http='compiled_only_never_run',
            milestone_acceptance=False, m1_complete=False)
        self.store.write(name, identity)
        return identity


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepared-cargo-home', type=Path, required=True)
    parser.add_argument('--evidence-dir', type=Path, required=True)
    args = parser.parse_args()
    store = EvidenceStore(args.evidence_dir)
    builder = None
    try:
        from v25.harness.m1_a2_contracts import prepare, compare
        inputs = A2Inputs.capture()
        store.write('inputs-before.json',dict(source=inputs.source,python=inputs.python))
        cases, request = prepare(store)
        inputs.check()
        builder = A2Build(args.prepared_cargo_home.absolute(), store, inputs=inputs)
        response = store.path / 'responses.jsonl'
        builder.verify_a2(request, response)
        mismatches = compare(cases, response)
        inputs.check()
        store.write('inputs-after.json',dict(source=inputs.source,python=inputs.python))
        store.write('mismatches.json', mismatches)
        require(not mismatches, 'a2_rust_differential_mismatch')
        result = dict(status='PASS_A2_BUILD', source_aggregate=builder.source['aggregate'], milestone_acceptance=False)
        code = 0
    except Exception as error:
        code = 2 if isinstance(error, Unverified) else 1
        result = dict(status='UNVERIFIED' if code == 2 else 'FAIL', reason=stable_reason(error), milestone_acceptance=False)
    finally:
        if builder is not None:
            builder.close()
    if not store.poisoned:
        store.write('result.json', result)
    print(json.dumps(result))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
