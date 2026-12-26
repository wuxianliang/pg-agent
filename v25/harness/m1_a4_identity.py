"""A4-only exact closure. Old A1/A2/A3 validators remain strict and unchanged."""
from copy import deepcopy
from dataclasses import dataclass
import json
from pathlib import Path

from v25.harness.common import source_identity, sha256
from v25.harness.m1_a1_identity import WORKSPACE, validate_configuration, require
from v25.harness.m1_a2_identity import python_input_identity
from v25.harness.m1_a3_identity import RUST_FILES as A3_FILES

ROOT = Path(__file__).resolve().parents[2]
RUST_FILES = A3_FILES | frozenset((
    'crates/pump/src/clock.rs', 'crates/pump/src/db.rs',
    'crates/pump/src/db/params.rs', 'crates/pump/src/db/protocol.rs',
    'crates/pump/tests/a4_db_clock_driver.rs',
))
MANIFEST = 'v25/gate/source_manifest_a4.json'
PROFILE = 'v25/gate/a4_build_profile.json'
A3_SOURCE = '2d1b2eef9279c776e52f67a6a4fcb4d231a9474a5b714850f35e937400fdc77c'
A3_RELEASE = '2d4adb3294eda2a2328268cc48e4229cb5f59d28d9c0f084c07c34ac9ed6e798'


def validate_workspace(base, recipe, *, pending_lock=False):
    paths = list(base.rglob('*'))
    require(not base.is_symlink() and not any(p.is_symlink() for p in paths), 'a4_workspace_symlink')
    expected = RUST_FILES - ({'Cargo.lock'} if pending_lock else set())
    require({p.relative_to(base).as_posix() for p in paths if p.is_file()} == expected, 'a4_workspace_file_set')
    validate_configuration(base, recipe)


def a4_source_identity(*, root=ROOT):
    recipe = json.loads((root/'v25/gate/rust_deps.json').read_bytes())
    validate_workspace(root/WORKSPACE, recipe)
    manifest = json.loads((root/MANIFEST).read_bytes())
    require(manifest['format'] == 'v25-a4-source', 'a4_source_format')
    require(manifest['include'][-len(RUST_FILES):] == [WORKSPACE+'/'+p for p in sorted(RUST_FILES)], 'a4_manifest_workspace_closure')
    adapted = deepcopy(manifest); adapted['format'] = 'v25-m0-source'
    identity = source_identity(adapted, root=root, manifest_path=MANIFEST)
    identity['format'] = 'v25-a4-source-identity'
    return identity


@dataclass
class A4Inputs:
    source: dict
    python: dict
    root: Path = ROOT

    @classmethod
    def capture(cls, *, root=ROOT):
        return cls(a4_source_identity(root=root), python_input_identity(root=root), root)

    def check(self):
        require(self.source == a4_source_identity(root=self.root), 'a4_source_drift')
        require(self.python == python_input_identity(root=self.root), 'a4_python_input_drift')


def validate_profile(base, graphs):
    profile = json.loads((ROOT/PROFILE).read_bytes())
    a3 = json.loads((ROOT/'v25/gate/a3_build_profile.json').read_bytes())
    expected = dict(a3, format='v25-a4-build-profile', stage='A4', rust_files=sorted(RUST_FILES),
        gate_entry='a4_db_clock_driver', a3_profile_sha256=sha256((ROOT/'v25/gate/a3_build_profile.json').read_bytes()),
        a3_source_aggregate=A3_SOURCE, a3_release_sha256=A3_RELEASE,
        a3_journal_cases=762, pg_server_version_num=180004, pgnum_cases=24672, seeds=[0, 1, 25],
        implementation_state='SOURCE_WIRED_EXECUTION_REQUIRED',
        exact_responsibilities=229, canonical_input_order_hook=True,
        a4_cases_sha256=sha256((ROOT/'v25/tests/fixtures/m1_a4_cases.json').read_bytes()))
    require(profile == expected and graphs == profile['graphs'], 'a4_build_profile')
    for row in profile['config']:
        require(sha256((base/row['path']).read_bytes()) == row['sha256'], 'a4_config_drift')
    return profile
