"""Independent A1 drift controls. No provider/DB/runtime, no M1 acceptance."""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path
import shutil
import sys
import subprocess
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v25.harness.common import ContractError, EvidenceStore, assert_import_closure, canonical, private_file_excl
from v25.harness.m1_a1_identity import (MANIFEST, PROFILE, WORKSPACE, a1_source_identity,
    compare_graph, compare_packages, load, package_rows, profile_document, require, validate_workspace)
from v25.harness.m1_build import Build, REGISTRY, approved_packages, cache_inventory, index_entry


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepared-cargo-home', type=Path, required=True)
    parser.add_argument('--evidence-dir', type=Path, required=True)
    args = parser.parse_args(argv)
    store = EvidenceStore(args.evidence_dir)
    before = a1_source_identity()
    store.write('source-before.json', before)
    rows = []

    def reject(case, reason, call):
        try:
            call()
        except ContractError as error:
            require(str(error) == reason, 'a1_negative_wrong_reason:' + case)
        else:
            raise ContractError('a1_negative_accepted:' + case)
        rows.append(dict(id=case, expected=reason, status='PASS'))

    def positive(case, call):
        call()
        rows.append(dict(id=case, status='PASS'))

    recipe = json.loads((ROOT / 'v25/gate/rust_deps.json').read_bytes())
    base = ROOT / WORKSPACE
    positive('workspace-approved', lambda: validate_workspace(base, recipe))
    approved = approved_packages()
    positive('lock-approved', lambda: compare_packages(package_rows(load(base / 'Cargo.lock')), approved))
    for field, value in (('version', '999.0.0'), ('source', 'registry+https://invalid.example/index'),
                         ('checksum', '0' * 64), ('name', 'unapproved-package')):
        changed = deepcopy(approved)
        changed[0][field] = value
        reject('package-' + field, 'a1_external_package_drift', lambda: compare_packages(changed, approved))
    for case, changed in (('package-missing', approved[1:]), ('package-added', approved + [approved[0]])):
        reject(case, 'a1_external_package_drift', lambda: compare_packages(changed, approved))
    lock = load(base / 'Cargo.lock')
    duplicate = next(p for p in lock['package'] if p.get('source'))
    lock['package'].append(duplicate)
    reject('lock-duplicate', 'a1_package_duplicate', lambda: package_rows(lock))

    def workspace_case(case, relative, change, reason):
        destination = store.path / 'mutants' / case
        shutil.copytree(base, destination)
        target = destination / relative
        if callable(change):
            change(target)
        else:
            target.write_text(target.read_text().replace(*change))
        reject(case, reason, lambda: validate_workspace(destination, recipe))
        return destination
    workspace_case('extra-build-script', 'build.rs', lambda p: p.write_text('fn main() {}'), 'a1_workspace_file_set')
    workspace_case('extra-member', 'Cargo.toml', ('"crates/pump",', '"crates/hidden", "crates/pump",'), 'a1_workspace_recipe')
    workspace_case('nightly-toolchain', 'rust-toolchain.toml', ('1.96.0', 'nightly'), 'a1_toolchain_policy')
    workspace_case('default-live', 'crates/pump/Cargo.toml', ('default = ["gate-fake"]', 'default = ["live-http"]'), 'a1_pump_features_or_dependencies')
    workspace_case('extra-feature', 'crates/pump/Cargo.toml', ('gate-fake = []', 'gate-fake = ["tokio/macros"]'), 'a1_pump_features_or_dependencies')
    workspace_case('dependency-version', 'Cargo.toml', ('=1.54.1', '=1.54.0'), 'a1_workspace_recipe')
    workspace_case('launcher-pump-dependency', 'crates/backend-launcher/Cargo.toml',
                   lambda p: p.write_text(p.read_text() + '\n[dependencies]\npg-agent-pump = { path = "../pump" }\n'),
                   'a1_launcher_dependency_direction')
    def symlink(path):
        path.unlink()
        path.symlink_to(base / 'crates/pump/src/lib.rs')
    symlink_mutant = workspace_case('symlink-source', 'crates/pump/src/lib.rs', symlink, 'a1_workspace_symlink')
    (symlink_mutant / 'crates/pump/src/lib.rs').unlink()

    profile = json.loads((ROOT / PROFILE).read_bytes())
    lock_mutant = store.path / 'mutants/lock-bytes'
    shutil.copytree(base, lock_mutant)
    with (lock_mutant / 'Cargo.lock').open('ab') as stream:
        stream.write(b'\n')
    require(profile != profile_document(lock_mutant, approved, profile['graphs']), 'a1_lock_byte_drift_missed')
    rows.append(dict(id='frozen-lock-byte-drift', status='PASS'))
    # Exercise the actual per-command source-copy detector, including additions.
    detector = Build.__new__(Build)
    detector.pending_lock_copies = set()
    copied = store.path / 'mutants/copied-input'
    shutil.copytree(base, copied)
    detector.copies = {str(copied): detector.copy_snapshot(copied)}
    (copied / 'crates/pump/src/lib.rs').write_text('// drift\n')
    reject('copied-build-source-drift', 'a1_copied_build_input_drift', detector.assert_stable)
    (copied / 'crates/pump/src/lib.rs').write_bytes((base / 'crates/pump/src/lib.rs').read_bytes())
    (copied / 'build.rs').write_text('fn main() {}\n')
    reject('copied-build-source-added', 'a1_copied_build_input_drift', detector.assert_stable)
    graph = profile['graphs']['probe']
    positive('live-graph-approved', lambda: compare_graph(profile['graphs']['live-http'], graph, 'live-http'))
    positive('fake-graph-approved', lambda: compare_graph(profile['graphs']['gate-fake'], graph, 'gate-fake',
        expected_gate=profile['graphs']['gate-fake']))
    for case, field, value, reason in (
        ('graph-feature', 'features', 'unapproved-feature', 'a1_graph_feature_added'),
        ('graph-edge', 'dependencies', 'unapproved@1|registry', 'a1_graph_edge_added'),
    ):
        changed = deepcopy(graph)
        changed[0][field].append(value)
        reject(case, reason, lambda: compare_graph(changed, graph, 'live-http'))
    changed = deepcopy(graph)
    changed[0]['package'] = 'unapproved@1|registry'
    reject('graph-package', 'a1_graph_package_added', lambda: compare_graph(changed, graph, 'live-http'))
    reject('graph-live-missing', 'a1_live_graph_differs_from_probe', lambda: compare_graph(graph[1:], graph, 'live-http'))
    reject('graph-gate-live', 'a1_gate_closure_incomplete', lambda: compare_graph(graph, graph, 'gate-fake',
        expected_gate=profile['graphs']['gate-fake']))

    fixture = store.path / 'source-fixture'
    (fixture / 'src').mkdir(parents=True, mode=0o700)
    (fixture / MANIFEST).parent.mkdir(parents=True, mode=0o700)
    source = fixture / 'src/a.py'
    private_file_excl(source, b'x = 1\n')
    manifest = dict(format='v25-a1-source', v=1, baseline_commit='fixture', include=['src/**/*.py'],
                    exclude_parts=[], exclude_names=[], normative_documents=['src/a.py'])
    private_file_excl(fixture / MANIFEST, canonical(manifest))
    first = a1_source_identity(root=fixture)
    source.write_text('x = 2\n')
    require(first != a1_source_identity(root=fixture), 'a1_source_mutation_missed')
    rows.append(dict(id='source-content-drift', status='PASS'))
    source.write_text('x = 1\n')
    extra = fixture / 'src/b.py'
    extra.write_text('x = 3\n')
    require(first != a1_source_identity(root=fixture), 'a1_source_addition_missed')
    rows.append(dict(id='source-addition-drift', status='PASS'))
    extra.unlink()
    source.unlink()
    reject('source-missing', 'source_missing', lambda: a1_source_identity(root=fixture))
    source.symlink_to(base / 'crates/pump/src/lib.rs')
    reject('source-symlink', 'symlink_path', lambda: a1_source_identity(root=fixture))
    source.unlink()
    source.write_text('x = 1\n')
    # Force both spellings through the expander even on case-insensitive APFS.
    original_glob = Path.glob
    upper = fixture / 'src/A.py'
    created_upper = not upper.exists()
    if created_upper:
        upper.write_text('x = 1\n')
    def collision_glob(path, pattern):
        if path == fixture and pattern == 'src/**/*.py':
            return iter((source, fixture / 'src/A.py'))
        return original_glob(path, pattern)
    with patch.object(Path, 'glob', collision_glob):
        reject('source-case-collision', 'source_case_collision', lambda: a1_source_identity(root=fixture))
    if created_upper:
        upper.unlink()
    manifest['include'].append('src/a.py')
    (fixture / MANIFEST).write_bytes(canonical(manifest))
    reject('source-overlap', 'source_duplicate', lambda: a1_source_identity(root=fixture))

    package = approved[0]
    cache = store.path / 'cache-fixture'
    archive = cache / 'registry/cache' / REGISTRY / (package['name'] + '-' + package['version'] + '.crate')
    index = cache / 'registry/index' / REGISTRY / '.cache' / index_entry(package['name'])
    for target in (archive, index):
        target.parent.mkdir(parents=True, mode=0o700)
        target.write_bytes((args.prepared_cargo_home / target.relative_to(cache)).read_bytes())
    positive('cache-approved', lambda: require(not cache_inventory(cache, [package])['missing'], 'fixture_cache_missing'))
    archive.write_bytes(b'corrupt')
    reject('cache-archive-checksum', 'a1_archive_checksum', lambda: cache_inventory(cache, [package]))
    archive.write_bytes((args.prepared_cargo_home / archive.relative_to(cache)).read_bytes())
    index.write_bytes(b'\0' + canonical(dict(name=package['name'], vers=package['version'], cksum='0' * 64)))
    reject('cache-index-checksum', 'a1_index_checksum', lambda: cache_inventory(cache, [package]))
    archive.unlink()
    require(cache_inventory(cache, [package])['missing'] == [dict(name=package['name'], version=package['version'], archive=False, index=True)],
            'a1_missing_archive_missed')
    rows.append(dict(id='cache-missing-no-download', status='PASS'))
    missing_store = EvidenceStore(store.path / 'missing-cache-build')
    with patch.object(subprocess, 'run', side_effect=AssertionError('cargo_must_not_start')) as command:
        reject('cache-missing-stops-before-cargo', 'a1_offline_cache_missing', lambda: Build(cache, missing_store))
        require(command.call_count == 0, 'a1_missing_cache_started_command')
    (cache / 'config.toml').write_text('[net]\noffline = false\n')
    reject('cache-config-injection', 'a1_cargo_home_configuration', lambda: cache_inventory(cache, [package]))
    assert_import_closure(before)
    require(before == a1_source_identity(), 'a1_test_source_drift')
    store.write('source-after.json', a1_source_identity())
    report = dict(format='v25-a1-controls', v=1, status='PASS_A1_CONTROLS', cases=rows,
                  case_count=len(rows), source_aggregate=before['aggregate'], m1_complete=False, milestone_acceptance=False)
    store.write('controls.json', report)
    print(json.dumps(dict(status=report['status'], cases=len(rows))))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
