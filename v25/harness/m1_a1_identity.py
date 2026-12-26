"""A1-only source/config closure. Does not enable M1 or call P0 identity.

Reuse the unchanged strict M0 expansion algorithm through an explicit format
adapter; the public manifest/identity are A1 candidates, never M0/P0 receipts.
"""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import tomllib

from v25.harness.common import ContractError, canonical, sha256, source_identity

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = 'v25/gate/source_manifest_a1.json'
PROFILE = 'v25/gate/a1_build_profile.json'
WORKSPACE = 'v25/rust'
RUST_FILES = frozenset((
    'Cargo.toml', 'Cargo.lock', 'rust-toolchain.toml',
    'crates/pump/Cargo.toml', 'crates/pump/src/lib.rs', 'crates/pump/src/main.rs',
    'crates/backend-launcher/Cargo.toml', 'crates/backend-launcher/src/main.rs',
))
FEATURES = {'default': ['gate-fake'], 'gate-fake': [],
            'live-http': ['dep:ureq', 'dep:rustls']}


def require(condition, reason):
    if not condition:
        raise ContractError(reason)


def load(path):
    return tomllib.loads(Path(path).read_text())


def a1_source_identity(*, root=ROOT):
    manifest = json.loads((root / MANIFEST).read_bytes())
    require(manifest.get('format') == 'v25-a1-source', 'a1_source_format')
    adapted = deepcopy(manifest)
    adapted['format'] = 'v25-m0-source'
    identity = source_identity(adapted, root=root, manifest_path=MANIFEST)
    identity['format'] = 'v25-a1-source-identity'
    return identity


def validate_workspace(base, recipe, *, pending_lock=False):
    """A1 exact inputs: no Cargo auto-discovered build.rs/config/extra member."""
    paths = list(base.rglob('*'))
    require(not any(p.is_symlink() for p in paths), 'a1_workspace_symlink')
    files = {p.relative_to(base).as_posix() for p in paths if p.is_file()}
    expected = RUST_FILES - ({'Cargo.lock'} if pending_lock else set())
    require(files == expected, 'a1_workspace_file_set')
    validate_configuration(base, recipe)


def validate_configuration(base, recipe):
    """Shared fixed Cargo policy; callers separately enforce their exact files."""
    dependencies = {}
    for row in recipe['candidates']:
        dep = dict(version='=' + row['version'], **{'default-features': False})
        if row['features']:
            dep['features'] = row['features']
        dependencies[row['package']] = dep
    workspace = load(base / 'Cargo.toml')
    require(workspace == dict(workspace=dict(
        members=['crates/pump', 'crates/backend-launcher'], resolver='3',
        package=dict(version='0.1.0', edition='2024', **{'rust-version': '1.96', 'publish': False}),
        dependencies=dependencies)), 'a1_workspace_recipe')
    require(load(base / 'rust-toolchain.toml') == dict(toolchain=dict(
        channel='1.96.0', profile='minimal', components=['clippy', 'rustfmt'])),
        'a1_toolchain_policy')
    common = {key: {'workspace': True} for key in ('version', 'edition', 'rust-version', 'publish')}
    pump = dict(package=dict(name='pg-agent-pump', **common),
                lib=dict(path='src/lib.rs'), bin=[dict(name='pg-agent-pump', path='src/main.rs')],
                features=FEATURES,
                dependencies={name: dict(workspace=True, **({'optional': True}
                              if name in ('ureq', 'rustls') else {})) for name in dependencies})
    require(load(base / 'crates/pump/Cargo.toml') == pump, 'a1_pump_features_or_dependencies')
    launcher = dict(package=dict(name='pg-agent-backend-launcher', **common),
                    bin=[dict(name='pg-agent-backend-launcher', path='src/main.rs')])
    require(load(base / 'crates/backend-launcher/Cargo.toml') == launcher,
            'a1_launcher_dependency_direction')


def package_rows(lock):
    rows = []
    seen = set()
    require(isinstance(lock, dict) and isinstance(lock.get('package'), list), 'a1_lock_package_field')
    for package in lock['package']:
        require(isinstance(package, dict), 'a1_lock_package_type')
        if 'source' not in package:
            require('checksum' not in package, 'a1_local_checksum')
            continue
        require(all(isinstance(package.get(key), str) and package[key]
                    for key in ('name', 'version', 'source', 'checksum')), 'a1_package_field')
        row = {key: package[key] for key in ('name', 'version', 'source', 'checksum')}
        key = (row['name'], row['version'], row['source'])
        require(key not in seen, 'a1_package_duplicate')
        seen.add(key)
        rows.append(row)
    return sorted(rows, key=lambda row: (row['name'], row['version'], row['source']))


def compare_packages(actual, approved):
    require(actual == approved, 'a1_external_package_drift')


def feature_graph(metadata):
    packages = {p['id']: p for p in metadata['packages']}
    nodes = metadata['resolve']['nodes']
    def key(package_id):
        package = packages[package_id]
        return package['name'] + '@' + package['version'] + '|' + (package['source'] or 'workspace')
    graph = []
    for node in nodes:
        package = packages[node['id']]
        if package['source'] is None:
            continue
        graph.append(dict(package=key(node['id']), features=sorted(node['features']),
                          dependencies=sorted(key(d) for d in node['dependencies'])))
    return sorted(graph, key=lambda row: row['package'])


def compare_graph(actual, approved, mode, *, expected_gate=None):
    """Compare live to full probe, gate to an independently resolved six-root recipe."""
    reference = {row['package']: row for row in approved}
    require(len({r['package'] for r in actual}) == len(actual), 'a1_graph_duplicate')
    for row in actual:
        old = reference.get(row['package'])
        require(old is not None, 'a1_graph_package_added')
        require(set(row['features']) <= set(old['features']), 'a1_graph_feature_added')
        require(set(row['dependencies']) <= set(old['dependencies']), 'a1_graph_edge_added')
    if mode == 'live-http':
        require(actual == approved, 'a1_live_graph_differs_from_probe')
    else:
        require(mode == 'gate-fake', 'a1_graph_mode')
        require(expected_gate is not None, 'a1_gate_reference_missing')
        require(actual == expected_gate, 'a1_gate_closure_incomplete')
    return dict(added=[], removed_packages=sorted(set(reference) - {r['package'] for r in actual}),
                removed_features=[dict(package=r['package'], features=sorted(
                    set(reference[r['package']]['features']) - set(r['features'])))
                    for r in actual if set(reference[r['package']]['features']) != set(r['features'])],
                reason='gate-fake exactly matches independent metadata without the ureq/rustls roots'
                       if mode == 'gate-fake' else 'all approved probe dependencies and features retained')


def config_identity(base):
    names = sorted(p for p in RUST_FILES if not p.endswith('.rs'))
    return [dict(path=name, sha256=sha256((base / name).read_bytes())) for name in names]


def profile_document(base, packages, graphs):
    return dict(format='v25-a1-build-profile', v=1, stage='A1', m1_complete=False,
                config=config_identity(base), external_packages=packages,
                graphs=graphs, features=FEATURES,
                graph_sha256={key: sha256(canonical(value)) for key, value in graphs.items()},
                product_state='a1_skeleton_incomplete')
