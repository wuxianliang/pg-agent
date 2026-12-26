"""A3 exact source/workspace closure; A1/A2 validators remain unchanged."""
from copy import deepcopy
from dataclasses import dataclass
import json
from pathlib import Path
from v25.harness.common import source_identity, sha256
from v25.harness.m1_a1_identity import WORKSPACE, validate_configuration, require
from v25.harness.m1_a2_identity import RUST_FILES as A2_FILES, python_input_identity

ROOT = Path(__file__).resolve().parents[2]
RUST_FILES = A2_FILES | frozenset(('crates/pump/src/journal.rs', 'crates/pump/tests/a3_journal_driver.rs'))
MANIFEST = 'v25/gate/source_manifest_a3.json'
PROFILE = 'v25/gate/a3_build_profile.json'

def validate_workspace(base, recipe, *, pending_lock=False):
    paths = list(base.rglob('*'))
    require(not base.is_symlink() and not any(p.is_symlink() for p in paths), 'a3_workspace_symlink')
    require({p.relative_to(base).as_posix() for p in paths if p.is_file()} ==
        RUST_FILES - ({'Cargo.lock'} if pending_lock else set()), 'a3_workspace_file_set')
    validate_configuration(base, recipe)

def a3_source_identity(*, root=ROOT):
    validate_workspace(root/WORKSPACE, json.loads((root/'v25/gate/rust_deps.json').read_bytes()))
    manifest = json.loads((root/MANIFEST).read_bytes())
    require(manifest['format'] == 'v25-a3-source', 'a3_source_format')
    require(manifest['include'][-len(RUST_FILES):] == [WORKSPACE+'/'+p for p in sorted(RUST_FILES)], 'a3_manifest_workspace_closure')
    adapted = deepcopy(manifest); adapted['format'] = 'v25-m0-source'
    identity = source_identity(adapted, root=root, manifest_path=MANIFEST)
    identity['format'] = 'v25-a3-source-identity'
    return identity

@dataclass
class A3Inputs:
    source: dict
    python: dict
    root: Path = ROOT
    @classmethod
    def capture(cls, *, root=ROOT):
        return cls(a3_source_identity(root=root), python_input_identity(root=root), root)
    def check(self):
        require(self.source == a3_source_identity(root=self.root), 'a3_source_drift')
        require(self.python == python_input_identity(root=self.root), 'a3_python_input_drift')

def validate_profile(base, graphs):
    profile = json.loads((ROOT/PROFILE).read_bytes())
    a2 = json.loads((ROOT/'v25/gate/a2_build_profile.json').read_bytes())
    expected = dict(a2, format='v25-a3-build-profile', stage='A3', rust_files=sorted(RUST_FILES),
        gate_entry='a3_journal_driver::replay', a2_profile_sha256=sha256((ROOT/'v25/gate/a2_build_profile.json').read_bytes()),
        regression_cases=224813, journal_faults='gate-only; cleanup closes are separately counted',
        journal_cases_sha256=sha256((ROOT/'v25/tests/fixtures/m1_a3_cases.json').read_bytes()))
    require(profile == expected and graphs == profile['graphs'], 'a3_build_profile')
    for row in profile['config']:
        require(sha256((base/row['path']).read_bytes()) == row['sha256'], 'a3_config_drift')
    return profile
