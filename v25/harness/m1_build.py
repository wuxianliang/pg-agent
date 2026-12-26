"""A1-only offline workspace/config/build validation; NOT the full M1 runner.

cache: copy existing checksum-verified archives/index, never download.
freeze: independently generate workspace lock and seal config/feature graphs.
verify: recheck frozen inputs, build Fake binaries, test, compile-only live.
Every Cargo/rustc/binary command is OS network-denied and has private evidence.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v25.harness.common import (Cancelled, ContractError, EvidenceStore, Unverified,
    assert_import_closure, canonical, clean_env, private_dir, private_file_excl, sha256)
from v25.harness.m1_a1_identity import (PROFILE, RUST_FILES, WORKSPACE,
    a1_source_identity, compare_graph, compare_packages, feature_graph, load,
    package_rows, profile_document, require, validate_workspace)
from v25.harness.m1_a1_deps import DependencySources
from v25.harness.m1_a1_process import owned_command
from v25.harness.network_guard import guarded_command, probe_guard
from v25.harness.probes import candidate_manifest

# Deliberately fixed to this machine's approved A1 stable/aarch64-Darwin profile;
# cross-platform tool discovery is outside A1. Real paths/hashes are recorded.
TOOLBIN = Path('/Users/wxl/.rustup/toolchains/1.96.0-aarch64-apple-darwin/bin')
TOOLS = ('cargo', 'rustc', 'rustdoc', 'cargo-fmt', 'rustfmt', 'cargo-clippy', 'clippy-driver')
REGISTRY = 'index.crates.io-1949cf8c6b5b557f'
PROBE_LOCK = 'v25/gate/rust_probe_lock.txt'


def approved_packages():
    return package_rows(load(ROOT / PROBE_LOCK))


def index_entry(name):
    if len(name) == 1:
        return '1/' + name
    if len(name) == 2:
        return '2/' + name
    if len(name) == 3:
        return '3/' + name[0] + '/' + name
    return name[:2] + '/' + name[2:4] + '/' + name


def cache_inventory(home, packages):
    """Verify archive AND sparse-index version/checksum before invoking Cargo."""
    require(home.is_absolute() and home.is_dir() and not home.is_symlink(), 'a1_cargo_home')
    require(not any((home / name).exists() for name in ('config', 'config.toml', 'credentials', 'credentials.toml')),
            'a1_cargo_home_configuration')
    registry = home / 'registry'
    require(registry.is_dir() and not registry.is_symlink(), 'a1_registry_directory')
    rows, missing = [], []
    for package in packages:
        name, version = package['name'], package['version']
        archive = registry / 'cache' / REGISTRY / f'{name}-{version}.crate'
        index = registry / 'index' / REGISTRY / '.cache' / index_entry(name)
        if not archive.is_file() or not index.is_file():
            missing.append(dict(name=name, version=version, archive=archive.is_file(), index=index.is_file()))
            continue
        for path in (archive, index):
            require(not any(p.is_symlink() for p in (path, *path.parents)), 'a1_cache_symlink')
        raw = archive.read_bytes()
        require(sha256(raw) == package['checksum'], 'a1_archive_checksum')
        records = []
        for part in index.read_bytes().split(b'\0'):
            if part.startswith(b'{'):
                records.append(json.loads(part))
        matches = [r for r in records if r.get('name') == name and r.get('vers') == version]
        require(len(matches) == 1 and matches[0]['cksum'] == package['checksum'], 'a1_index_checksum')
        rows.append(dict(**package, size=len(raw), index_sha256=sha256(index.read_bytes())))
    return dict(packages=rows, missing=missing)


def tree_identity(path):
    entries = list(path.rglob('*'))
    require(not any(p.is_symlink() for p in entries), 'a1_cache_tree_symlink')
    return [dict(path=p.relative_to(path).as_posix(), sha256=sha256(p.read_bytes()), size=p.stat().st_size)
            for p in sorted(entries) if p.is_file()]


def copy_cache(source, destination, store):
    packages = approved_packages()
    before = cache_inventory(source, packages)
    store.write('cache/source-inventory.json', before)
    if before['missing']:
        raise Unverified('a1_offline_cache_missing')
    source_index = source / 'registry/index' / REGISTRY
    index_before = tree_identity(source_index)
    destination = private_dir(destination)
    for row in packages:
        name = row['name'] + '-' + row['version'] + '.crate'
        target = destination / 'registry/cache' / REGISTRY / name
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Binary crate archives are hash-verified above; not text evidence.
        with target.open('xb') as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write((source / 'registry/cache' / REGISTRY / name).read_bytes())
    shutil.copytree(source_index, destination / 'registry/index' / REGISTRY)
    for path in (destination, *destination.rglob('*')):
        path.chmod(0o700 if path.is_dir() else 0o600)
    after = cache_inventory(source, packages)
    require(before == after == cache_inventory(destination, packages), 'a1_cache_copy_drift')
    require(index_before == tree_identity(source_index) == tree_identity(destination / 'registry/index' / REGISTRY),
            'a1_index_copy_drift')
    store.write('cache/copy.json', dict(source=str(source), destination=str(destination),
        original_before=before, original_after=after, index=index_before,
        index_aggregate=sha256(canonical(index_before)),
        download_conclusion='no download path: verified local archive/index copy only',
        conclusion_kind='derived from code/input closure; not a network counter'))
    return dict(status='PASS_A1_CACHE', packages=len(packages),
                download_conclusion='local copy only; Cargo separately OS network-denied')


def build_environment(home, target, config):
    # No ambient HOME/XDG, Cargo overrides, rustflags/wrappers, compiler/linker
    # injection, provider/PG credentials, UV settings or proxy configuration.
    env = clean_env({})
    env.update(PATH=str(TOOLBIN) + ':/usr/bin:/bin:/usr/sbin:/sbin',
               HOME=str(config / 'home'), XDG_CONFIG_HOME=str(config / 'xdg'),
               TMPDIR=str(config / 'tmp'), CLIPPY_CONF_DIR=str(config / 'lint'),
               CARGO_HOME=str(home), CARGO_TARGET_DIR=str(target), CARGO_NET_OFFLINE='true',
               CARGO_INCREMENTAL='0', RUSTUP_AUTO_INSTALL='0', RUSTUP_TOOLCHAIN='1.96.0',
               RUSTC=str(TOOLBIN / 'rustc'), RUSTDOC=str(TOOLBIN / 'rustdoc'))
    return env


def configure_tools(config):
    config.mkdir(mode=0o700)
    for name in ('home', 'xdg', 'tmp', 'lint'):
        (config / name).mkdir(mode=0o700)
    private_file_excl(config / 'rustfmt.toml', b'')
    private_file_excl(config / 'lint/clippy.toml', b'')


def reference_manifest(recipe, *, gate=False):
    approved = {row['package']: dict(version='=' + row['version'],
        **{'default-features': False, 'features': row['features']}) for row in recipe['candidates']}
    require(tomllib.loads(candidate_manifest()) == dict(package=dict(name='v25-m0-subset',
        version='0.0.0', edition='2024'), dependencies=approved), 'a1_probe_recipe_drift')
    dependencies = [(row['package'], row['version'], tuple(row['features'])) for row in recipe['candidates']
                    if not gate or row['package'] not in ('ureq', 'rustls')]
    return candidate_manifest(dependencies)


def package_diff(actual, approved):
    def keys(rows):
        return {tuple(row[key] for key in ('name', 'version', 'source', 'checksum')) for row in rows}
    fields = ('name', 'version', 'source', 'checksum')
    return dict(added=[dict(zip(fields, key)) for key in sorted(keys(actual) - keys(approved))],
                removed=[dict(zip(fields, key)) for key in sorted(keys(approved) - keys(actual))])


def publication_state(root):
    result = {}
    for label, relative in (('lock', WORKSPACE + '/Cargo.lock'), ('profile', PROFILE)):
        path = root / relative
        kind = ('symlink' if path.is_symlink() else 'regular' if path.is_file() else
                'directory' if path.is_dir() else 'other' if path.exists() else 'missing')
        result[label] = dict(path=relative, exists=path.exists(), symlink=path.is_symlink(), kind=kind)
        if path.is_file() and not path.is_symlink():
            raw = path.read_bytes()
            result[label].update(size=len(raw), sha256=sha256(raw))
    return result


def publication_guard(root, store):
    state = publication_state(root)
    if state['lock']['exists'] != state['profile']['exists'] or any(row['symlink'] for row in state.values()):
        store.write('publication-state.json', state)
        raise ContractError('a1_publication_repair_required')
    return state


def publish_configuration(root, lock_bytes, profile_bytes, store):
    state = publication_guard(root, store)
    require(not any(row['exists'] or row['symlink'] for row in state.values()), 'a1_freeze_refuses_overwrite')
    try:
        private_file_excl(root / WORKSPACE / 'Cargo.lock', lock_bytes)
        private_file_excl(root / PROFILE, profile_bytes)
    except Exception:
        # No rollback, overwrite, or deletion of a partially published candidate.
        store.write('publication-state.json', publication_state(root))
        raise ContractError('a1_publication_repair_required') from None


def stable_reason(error):
    if isinstance(error, ContractError):
        reason = str(error)
        prefixes = ('a1_', 'source_', 'normative_', 'import_', 'evidence_', 'symlink_',
                    'secret_', 'journal_', 'os_', 'network_', 'unix_', 'guard_')
        if reason.startswith(prefixes) and re.fullmatch(r'[A-Za-z0-9_:-]{1,160}', reason):
            return reason
    return type(error).__name__


def validate_version(name, raw):
    patterns = dict(rustc=rb'^rustc 1\.96\.0 \(', cargo=rb'^cargo 1\.96\.0 \(',
                    rustfmt=rb'^rustfmt 1\.9\.0-stable \(', clippy=rb'^clippy 0\.1\.96 \(')
    require(bool(re.match(patterns[name], raw)) and b'nightly' not in raw, 'a1_wrong_' + name + '_version')
    if name in ('rustc', 'cargo'):
        require(b'host: aarch64-apple-darwin' in raw, 'a1_wrong_target')


class Build:
    # Explicit subclass seams share the reviewed build safeguards. Defaults
    # retain the historical A1 exact workspace and identity semantics.
    rust_files = RUST_FILES

    def source_identity(self):
        return a1_source_identity()

    def validate_workspace(self, base, recipe, *, pending_lock=False):
        return validate_workspace(base, recipe, pending_lock=pending_lock)

    def __init__(self, home, store):
        self.store = store
        self.input_home = home
        self.packages = approved_packages()
        self.recipe = json.loads((ROOT / 'v25/gate/rust_deps.json').read_bytes())
        reference_manifest(self.recipe)  # Fail before commands if frozen recipes disagree.
        self.source = self.source_identity()
        assert_import_closure(self.source)
        store.write('source-before.json', self.source)
        self.home = store.path / 'cargo-home'
        # Every batch copies only verified archives/index. An input home may
        # contain old src/target data, but none of it is reused for compilation.
        copy_cache(home, self.home, store)
        self.cache = cache_inventory(self.home, self.packages)
        self.index = tree_identity(self.home / 'registry/index')
        self.dependencies = DependencySources(self.home, self.packages)
        self.dependencies.unpack_fresh()
        store.write('dependency-archive-files.json', self.dependencies.manifests)
        store.write('dependency-source-before.json', self.dependencies.verify())
        self.tool_paths = {name: TOOLBIN / name for name in TOOLS}
        self.tool_paths.update(cc=Path('/usr/bin/cc'), ld=Path('/usr/bin/ld'), xcrun=Path('/usr/bin/xcrun'))
        if not all(path.is_file() for path in self.tool_paths.values()):
            raise Unverified('a1_stable_component_missing')
        self.tools = self.tool_identity()
        self.work = private_dir(store.path / 'work')
        self.config = self.work / 'tool-config'
        configure_tools(self.config)
        # Explicit empty rustfmt config and CLIPPY_CONF_DIR take precedence over
        # source/manifest ancestors; private HOME/XDG also exclude user config.
        self.config_files = [self.config / 'rustfmt.toml', self.config / 'lint/clippy.toml']
        self.commands = []
        self.copies = {}
        self.pending_lock_copies = set()
        self.binaries = None
        self.cwd = Path(tempfile.mkdtemp(prefix='v25-a1-cwd-', dir='/private/tmp')).resolve()
        self.cwd.chmod(0o700)
        try:
            for parent in (self.cwd, *self.cwd.parents):
                require(not (parent / '.cargo/config').exists() and not (parent / '.cargo/config.toml').exists(),
                        'a1_ancestor_cargo_config')
            store.write('tools.json', self.tools)
            store.write('guard.json', probe_guard())
        except BaseException:
            self.close()
            raise

    def tool_identity(self):
        return [dict(name=name, path=str(path), resolved=str(path.resolve()), sha256=sha256(path.read_bytes()))
                for name, path in sorted(self.tool_paths.items())]

    def close(self):
        if getattr(self, 'cwd', None) is not None:
            directory = self.cwd
            directory.rmdir()
            self.cwd = None
            if not self.store.poisoned:
                self.store.write('cleanup.json', dict(temporary_cwd=str(directory), removed=True,
                    evidence_and_build_inputs_retained=True))

    def copy_snapshot(self, path):
        rows = tree_identity(path)
        if str(path) in self.pending_lock_copies:
            rows = [r for r in rows if r['path'] != 'Cargo.lock']
        return rows

    def assert_stable(self):
        for path, expected in self.copies.items():
            require(expected == self.copy_snapshot(Path(path)), 'a1_copied_build_input_drift')
        require(self.source == self.source_identity(), 'a1_source_drift')
        require(self.cache == cache_inventory(self.home, self.packages), 'a1_cache_drift')
        require(self.index == tree_identity(self.home / 'registry/index'), 'a1_index_drift')
        require(self.tools == self.tool_identity(), 'a1_tool_drift')
        require(all(not path.is_symlink() and path.read_bytes() == b'' for path in self.config_files),
                'a1_tool_config_drift')
        dependency_snapshot = self.dependencies.verify()
        if self.binaries is not None:
            require(self.binaries == self.binary_identity(), 'a1_binary_drift')
        return dependency_snapshot

    def command_environment(self, target):
        return build_environment(self.home, self.work / target, self.config)

    def command(self, label, argv, *, cwd=None, target='checks-target', expected=0, diagnostic=None):
        dependency_before = self.assert_stable()
        env = self.command_environment(target)
        guarded = guarded_command(argv, env)
        self.store.write('commands/' + label + '-intent.json', dict(argv=list(map(str, argv)),
            guarded_argv=guarded.argv, environment=env, cwd=str(cwd or self.cwd),
            expected_exit=expected, profile_sha256=guarded.profile_sha256,
            source_aggregate=self.source['aggregate'], dependency_before=dependency_before))
        execution = owned_command(guarded.argv, env, cwd=cwd or self.cwd, store=self.store)
        out = self.store.write('commands/' + label + '.stdout', execution['stdout'], raw=True)
        err = self.store.write('commands/' + label + '.stderr', execution['stderr'], raw=True)
        input_error = None
        try:
            dependency_after = self.assert_stable()
        except Exception as error:
            input_error = error
            dependency_after = dict(status='FAIL', reason=stable_reason(error))
        row = dict(label=label, argv=list(map(str, argv)), guarded_argv=guarded.argv,
                   cwd=str(cwd or self.cwd), environment=env, exit=execution['exit'], expected_exit=expected,
                   timeout=execution['timeout'], cancelled=execution['cancelled'], stdout=out, stderr=err,
                   cleanup=execution['cleanup'], elapsed_ns=execution['elapsed_ns'],
                   profile_sha256=guarded.profile_sha256, source_aggregate=self.source['aggregate'],
                   dependency_before=dependency_before, dependency_after=dependency_after)
        self.store.write('commands/' + label + '.json', row)
        self.commands.append(row)
        if input_error is not None:
            raise input_error
        if execution['cancelled']:
            raise Cancelled('a1_command_cancelled')
        require(not execution['timeout'] and execution['exit'] == expected, 'a1_command_failed:' + label)
        require(not execution['cleanup']['found_after_leader_reap'] or execution['timeout'],
                'a1_unexpected_build_descendants:' + label)
        if diagnostic:
            require(diagnostic.encode() in execution['stderr'], 'a1_missing_expected_diagnostic:' + label)
        return execution['stdout']

    def toolchain(self):
        for name, executable, arguments in (
            ('rustc', 'rustc', ['--version', '--verbose']),
            ('cargo', 'cargo', ['--version', '--verbose']),
            ('rustfmt', 'rustfmt', ['--version']),
            ('clippy', 'cargo-clippy', ['--version']),
        ):
            raw = self.command(name + '-version', [TOOLBIN / executable, *arguments])
            validate_version(name, raw)
        for name, lookup in (('cc-resolved', 'clang'), ('linker-resolved', 'ld')):
            raw = self.command(name + '-path', ['/usr/bin/xcrun', '--find', lookup])
            path = Path(raw.decode().strip())
            require(path.is_absolute() and path.is_file(), 'a1_c_tool_path')
            self.tool_paths[name] = path.resolve()
            self.tools = self.tool_identity()
        self.command('cc-version', [self.tool_paths['cc-resolved'], '--version'])
        self.command('linker-version', [self.tool_paths['linker-resolved'], '-version_details'])
        self.store.write('tools-resolved.json', self.tools)

    def workspace_copy(self, directory_name, *, pending_lock=False):
        base = ROOT / WORKSPACE
        self.validate_workspace(base, self.recipe, pending_lock=not (base / 'Cargo.lock').exists())
        destination = self.work / directory_name
        captured = {row['path']: row for row in self.source['files']}
        expected = []
        for relative in sorted(self.rust_files - ({'Cargo.lock'} if pending_lock else set())):
            source_name = WORKSPACE + '/' + relative
            row = captured[source_name]
            raw = (base / relative).read_bytes()
            require(len(raw) == row['size'] and sha256(raw) == row['sha256'], 'a1_copy_source_identity_mismatch')
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            private_file_excl(target, raw)
            expected.append(dict(path=relative, size=row['size'], sha256=row['sha256']))
        if pending_lock:
            self.pending_lock_copies.add(str(destination))
        require(expected == self.copy_snapshot(destination), 'a1_copy_destination_identity_mismatch')
        self.copies[str(destination)] = expected
        return destination

    def cargo(self, label, crate, args, **kwargs):
        return self.command(label, [TOOLBIN / 'cargo', args[0], '--manifest-path', crate / 'Cargo.toml', *args[1:]],
                            cwd=self.cwd, **kwargs)

    def graphs(self, crate):
        # Recreate the APPROVED probe recipe only to measure its external graph.
        # Its historical lock never becomes the workspace lock.
        reference = self.work / 'approved-probe'
        (reference / 'src').mkdir(parents=True, mode=0o700)
        private_file_excl(reference / 'Cargo.toml', reference_manifest(self.recipe).encode())
        private_file_excl(reference / 'Cargo.lock', (ROOT / PROBE_LOCK).read_bytes())
        private_file_excl(reference / 'src/main.rs', b'fn main() {}\n')
        self.copies[str(reference)] = self.copy_snapshot(reference)
        raw = self.cargo('probe-metadata', reference, ['metadata', '--format-version', '1', '--locked', '--offline'])
        graphs = {'probe': feature_graph(json.loads(raw))}
        # Independent six-root resolution, not reachability guessed from names
        # or from the candidate gate graph. No inherited probe lock is supplied.
        gate_reference = self.work / 'approved-gate-reference'
        (gate_reference / 'src').mkdir(parents=True, mode=0o700)
        private_file_excl(gate_reference / 'Cargo.toml', reference_manifest(self.recipe, gate=True).encode())
        private_file_excl(gate_reference / 'src/main.rs', b'fn main() {}\n')
        self.pending_lock_copies.add(str(gate_reference))
        self.copies[str(gate_reference)] = self.copy_snapshot(gate_reference)
        self.cargo('gate-reference-lock', gate_reference, ['generate-lockfile', '--offline'])
        self.pending_lock_copies.remove(str(gate_reference))
        self.copies[str(gate_reference)] = self.copy_snapshot(gate_reference)
        gate_packages = package_rows(load(gate_reference / 'Cargo.lock'))
        require(not package_diff(gate_packages, self.packages)['added'], 'a1_gate_reference_package_added')
        gate_raw = self.cargo('gate-reference-metadata', gate_reference,
            ['metadata', '--format-version', '1', '--locked', '--offline'])
        expected_gate = feature_graph(json.loads(gate_raw))
        self.gate_reference = expected_gate
        differences = {}
        for mode in ('gate-fake', 'live-http'):
            raw = self.cargo(mode + '-metadata', crate, ['metadata', '--format-version', '1',
                '--no-default-features', '--features', mode, '--locked', '--offline'])
            metadata = json.loads(raw)
            members = {p['name'] for p in metadata['packages'] if p['id'] in metadata['workspace_members']}
            require(members == {'pg-agent-pump', 'pg-agent-backend-launcher'}, 'a1_metadata_members')
            pump = next(p for p in metadata['packages'] if p['name'] == 'pg-agent-pump')
            node = next(n for n in metadata['resolve']['nodes'] if n['id'] == pump['id'])
            require(node['features'] == [mode], 'a1_metadata_transport_features')
            graphs[mode] = feature_graph(metadata)
            differences[mode] = compare_graph(graphs[mode], graphs['probe'], mode, expected_gate=expected_gate)
        actual = package_rows(load(crate / 'Cargo.lock'))
        delta = package_diff(actual, self.packages)
        self.store.write('feature-comparison.json', dict(graphs=graphs, differences=differences,
            independent_gate_reference=expected_gate, independent_gate_packages=gate_packages,
            external_packages=actual, added_packages=delta['added'], removed_lock_packages=delta['removed']))
        return graphs

    def binary_identity(self):
        return [dict(name=name, path=str(self.work / 'candidate-target/debug' / name),
                     sha256=sha256((self.work / 'candidate-target/debug' / name).read_bytes()),
                     size=(self.work / 'candidate-target/debug' / name).stat().st_size)
                for name in ('pg-agent-pump', 'pg-agent-backend-launcher')]

    def freeze(self):
        state = publication_guard(ROOT, self.store)
        require(not any(row['exists'] for row in state.values()), 'a1_freeze_refuses_overwrite')
        crate = self.workspace_copy('workspace', pending_lock=True)
        self.toolchain()
        self.cargo('generate-workspace-lock', crate, ['generate-lockfile', '--offline'])
        self.pending_lock_copies.remove(str(crate))
        self.copies[str(crate)] = self.copy_snapshot(crate)
        compare_packages(package_rows(load(crate / 'Cargo.lock')), self.packages)
        graphs = self.graphs(crate)
        profile = profile_document(crate, self.packages, graphs)
        self.assert_stable()
        # First-time config publication only; verify is a separate sealed batch.
        publish_configuration(ROOT, (crate / 'Cargo.lock').read_bytes(), canonical(profile) + b'\n', self.store)
        after = a1_source_identity()
        self.store.write('source-after-config-publication.json', after)
        self.store.write('freeze.json', dict(status='FROZEN_CONFIG_ONLY', source_before=self.source,
            source_after=after, profile=profile, commands=self.commands, milestone_acceptance=False))
        return dict(status='FROZEN_CONFIG_ONLY', source_aggregate=after['aggregate'], milestone_acceptance=False)

    def verify(self):
        publication_guard(ROOT, self.store)
        crate = self.workspace_copy('workspace', pending_lock=True)
        self.toolchain()
        self.cargo('regenerate-formal-lock', crate, ['generate-lockfile', '--offline'])
        regenerated = (crate / 'Cargo.lock').read_bytes()
        captured = next(row for row in self.source['files'] if row['path'] == WORKSPACE + '/Cargo.lock')
        require(len(regenerated) == captured['size'] and sha256(regenerated) == captured['sha256'],
                'a1_regenerated_formal_lock_drift')
        self.pending_lock_copies.remove(str(crate))
        self.copies[str(crate)] = self.copy_snapshot(crate)
        compare_packages(package_rows(load(crate / 'Cargo.lock')), self.packages)
        graphs = self.graphs(crate)
        profile = json.loads((ROOT / PROFILE).read_bytes())
        require(profile == profile_document(crate, self.packages, graphs), 'a1_frozen_profile_drift')
        self.cargo('offline-fetch', crate, ['fetch', '--locked', '--offline'])
        self.cargo('fmt', crate, ['fmt', '--all', '--', '--check', '--config-path', self.config / 'rustfmt.toml'])
        self.cargo('clippy-fake', crate, ['clippy', '--workspace', '--all-targets', '--no-default-features',
            '--features', 'gate-fake', '--locked', '--offline', '--', '-D', 'warnings'])
        self.cargo('build-fake-binaries', crate, ['build', '--workspace', '--bins', '--no-default-features',
            '--features', 'gate-fake', '--locked', '--offline'], target='candidate-target')
        self.cargo('rust-tests-fake', crate, ['test', '--workspace', '--no-default-features',
            '--features', 'gate-fake', '--locked', '--offline'])
        self.binaries = self.binary_identity()
        self.store.write('candidate-binaries.json', dict(source_aggregate=self.source['aggregate'],
            binaries=self.binaries, build_command=next(r for r in self.commands if r['label'] == 'build-fake-binaries')))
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
            output = self.command('refusal-' + binary['name'], [binary['path'], '--a1-no-runtime'], expected=2,
                                  diagnostic='a1_skeleton_incomplete')
            require(output == b'', 'a1_skeleton_protocol_stdout')
        self.assert_stable()
        assert_import_closure(self.source)
        self.store.write('source-after.json', a1_source_identity())
        identity = dict(format='v25-a1-build-identity', v=1, stage='A1', status='PASS_A1_BUILD',
            milestone_acceptance=False, m1_complete=False, product_state='a1_skeleton_incomplete',
            source_before=self.source, source_after=a1_source_identity(), tools=self.tools,
            cache=self.cache, batch_cargo_home=str(self.home), input_cargo_home=str(self.input_home),
            dependency_sources=self.dependencies.verify(),
            dependency_manifest_sha256=self.dependencies.manifest_sha256,
            independent_gate_reference=self.gate_reference,
            tool_configuration=dict(home=str(self.config / 'home'), clippy_config=str(self.config / 'lint/clippy.toml'),
                                    rustfmt_config=str(self.config / 'rustfmt.toml'), empty_config_sha256=sha256(b'')),
            config_profile=profile, copied_build_inputs=self.copies,
            binaries=self.binaries, commands=self.commands,
            target='aarch64-apple-darwin', live_http='compiled_only_never_run')
        self.store.write('build-identity.json', identity)
        return dict(status='PASS_A1_BUILD', source_aggregate=self.source['aggregate'],
                    build_identity_sha256=sha256(canonical(identity) + b'\n'), milestone_acceptance=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phase', choices=('cache', 'freeze', 'verify'), required=True)
    parser.add_argument('--prepared-cargo-home', type=Path, required=True)
    parser.add_argument('--copy-cache-from', type=Path)
    parser.add_argument('--evidence-dir', type=Path, required=True)
    args = parser.parse_args(argv)
    store = EvidenceStore(args.evidence_dir)
    try:
        if args.phase == 'cache':
            require(args.copy_cache_from is not None, 'a1_cache_source_required')
            result = copy_cache(args.copy_cache_from.absolute(), args.prepared_cargo_home.absolute(), store)
        else:
            require(args.copy_cache_from is None, 'a1_unexpected_cache_source')
            publication_guard(ROOT, store)
            builder = Build(args.prepared_cargo_home.absolute(), store)
            try:
                result = builder.freeze() if args.phase == 'freeze' else builder.verify()
            finally:
                builder.close()
        store.write('result.json', result)
        print(json.dumps(result))
        return 0
    except Exception as error:
        status = 'UNVERIFIED' if isinstance(error, Unverified) else 'FAIL'
        # Stable errors only, never echo library exception payloads.
        reason = stable_reason(error)
        result = dict(status=status, reason=reason, milestone_acceptance=False, m1_complete=False)
        if not store.poisoned:
            store.write('result.json', result)
        print(json.dumps(result))
        return 2 if status == 'UNVERIFIED' else 1


if __name__ == '__main__':
    raise SystemExit(main())
