"""Explicit A2 source and workspace closure; A1 stays skeleton-exact."""
from copy import deepcopy
import json
import ctypes
import sys
from dataclasses import dataclass
from pathlib import Path

from v25.harness.common import source_identity, canonical, sha256
from v25.harness.m1_a1_identity import (RUST_FILES as A1_FILES, WORKSPACE,
    validate_configuration, require)

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = 'v25/gate/source_manifest_a2.json'
PROFILE = 'v25/gate/a2_build_profile.json'
RUST_FILES = A1_FILES | frozenset(('crates/pump/src/types.rs', 'crates/pump/src/canonical.rs',
                                 'crates/pump/tests/a2_contract_driver.rs'))


def validate_workspace(base, recipe, *, pending_lock=False):
    paths = list(base.rglob('*'))
    require(not base.is_symlink() and not any(p.is_symlink() for p in paths), 'a2_workspace_symlink')
    actual = {p.relative_to(base).as_posix() for p in paths if p.is_file()}
    require(actual == RUST_FILES - ({'Cargo.lock'} if pending_lock else set()), 'a2_workspace_file_set')
    validate_configuration(base, recipe)


def a2_source_identity(*, root=ROOT):
    validate_workspace(root / WORKSPACE, json.loads((root / 'v25/gate/rust_deps.json').read_bytes()))
    manifest = json.loads((root / MANIFEST).read_bytes())
    require(manifest.get('format') == 'v25-a2-source', 'a2_source_format')
    require(manifest['include'][-len(RUST_FILES):] == [WORKSPACE + '/' + p for p in sorted(RUST_FILES)],
            'a2_manifest_workspace_closure')
    adapted = deepcopy(manifest)
    adapted['format'] = 'v25-m0-source'
    identity = source_identity(adapted, root=root, manifest_path=MANIFEST)
    identity['format'] = 'v25-a2-source-identity'
    return identity


def python_input_identity(*, root=ROOT, profile=None, verify_runtime=True):
    profile = profile or json.loads((root / 'v25/gate/a2_python_profile.json').read_bytes())
    rows = []
    for expected in profile['provenance']:
        path = Path(expected['path'])
        require(path.is_file() and not path.is_symlink(), 'a2_python_provenance')
        raw = path.read_bytes()
        actual = dict(path=str(path), size=len(raw), sha256=sha256(raw))
        require(actual == expected, 'a2_python_provenance')
        rows.append(actual)
    if verify_runtime:
        import _json
        require(profile['json_accelerator_origin'] == _json.__spec__.origin, 'a2_python_runtime_profile')
        require(profile['version'] == sys.version and profile['implementation'] == sys.implementation.name,
                'a2_python_interpreter_profile')
        require(profile['sys_recursion_limit'] == sys.getrecursionlimit() and
                profile['int_max_str_digits'] == sys.get_int_max_str_digits(), 'a2_python_runtime_profile')
        # The fixed macOS profile binds the actually loaded image, not just a
        # mutable sys.version string or a declared executable path.
        libc = ctypes.CDLL(None)
        executable = ctypes.create_string_buffer(4096)
        size = ctypes.c_uint32(len(executable))
        require(libc._NSGetExecutablePath(executable, ctypes.byref(size)) == 0, 'a2_python_process_image')
        actual_executable = Path(executable.value.decode()).resolve()
        declared = Path(rows[0]['path']).resolve()
        require(actual_executable == declared == Path(sys.executable).resolve(), 'a2_python_process_image')
        libc._dyld_image_count.restype = ctypes.c_uint32
        libc._dyld_get_image_name.restype = ctypes.c_char_p
        loaded = {str(Path(libc._dyld_get_image_name(i).decode()).resolve()) for i in range(libc._dyld_image_count())}
        require(str(Path(rows[2]['path']).resolve()) in loaded, 'a2_python_loaded_library')
    return dict(provenance=rows, runtime_verified=verify_runtime)


@dataclass
class A2Inputs:
    source: dict
    python: dict
    root: Path = ROOT

    @classmethod
    def capture(cls, *, root=ROOT):
        return cls(a2_source_identity(root=root), python_input_identity(root=root), root)

    def check(self):
        require(self.source == a2_source_identity(root=self.root), 'a2_source_drift')
        require(self.python == python_input_identity(root=self.root), 'a2_python_input_drift')


def validate_profile(base, graphs):
    profile = json.loads((ROOT / PROFILE).read_bytes())
    a1 = json.loads((ROOT / 'v25/gate/a1_build_profile.json').read_bytes())
    require(profile == dict(format='v25-a2-build-profile', v=1, stage='A2', m1_complete=False,
        a1_profile_sha256=sha256((ROOT / 'v25/gate/a1_build_profile.json').read_bytes()),
        python_profile_sha256=sha256((ROOT / 'v25/gate/a2_python_profile.json').read_bytes()),
        rust_files=sorted(RUST_FILES), config=a1['config'], external_packages=a1['external_packages'],
        graphs=a1['graphs'], features=a1['features'], gate_entry='a2_contract_driver::replay',
        product_state='a1_skeleton_incomplete'), 'a2_build_profile')
    require(graphs == profile['graphs'], 'a2_feature_graph_drift')
    for row in profile['config']:
        require(sha256((base / row['path']).read_bytes()) == row['sha256'], 'a2_config_drift')
    return profile
