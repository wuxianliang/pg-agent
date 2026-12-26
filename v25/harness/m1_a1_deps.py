"""Bind Cargo's actual extracted sources to checksum-approved crate archives."""
from __future__ import annotations

import os
from pathlib import PurePosixPath
import tarfile

from v25.harness.common import canonical, sha256
from v25.harness.m1_a1_identity import require

REGISTRY = 'index.crates.io-1949cf8c6b5b557f'
CARGO_MARKER = b'{"v":1}'  # Installed Cargo 1.96.0 extraction-completion marker.


def archive_files(archive, package):
    require(sha256(archive.read_bytes()) == package['checksum'], 'a1_archive_checksum')
    prefix = package['name'] + '-' + package['version']
    files, directories, folded = {}, set(), set()
    with tarfile.open(archive, 'r:gz') as stream:
        for member in stream.getmembers():
            path = PurePosixPath(member.name)
            require(not path.is_absolute() and '..' not in path.parts and path.parts[0] == prefix,
                    'a1_archive_path')
            relative = PurePosixPath(*path.parts[1:])
            if relative == PurePosixPath('.'):
                require(member.isdir(), 'a1_archive_root')
                continue
            name = relative.as_posix()
            require(name != '.cargo-ok', 'a1_archive_reserved_marker')
            require(member.isdir() or member.isfile(), 'a1_archive_nonregular')
            if member.isdir():
                directories.add(name)
                continue
            require(name not in files and name.casefold() not in folded, 'a1_archive_duplicate')
            folded.add(name.casefold())
            raw = stream.extractfile(member).read()
            files[name] = dict(path=name, size=len(raw), sha256=sha256(raw))
            for parent in relative.parents:
                if parent != PurePosixPath('.'):
                    directories.add(parent.as_posix())
    require(bool(files), 'a1_archive_empty')
    return dict(package=prefix, archive_sha256=package['checksum'],
                files=[files[name] for name in sorted(files)], directories=sorted(directories))


class DependencySources:
    def __init__(self, home, packages):
        self.home = home
        self.manifests = {}
        self.markers_seen = set()
        for package in packages:
            archive = home / 'registry/cache' / REGISTRY / (package['name'] + '-' + package['version'] + '.crate')
            manifest = archive_files(archive, package)
            self.manifests[manifest['package']] = manifest
        self.manifest_sha256 = sha256(canonical(self.manifests))

    def unpack_fresh(self):
        source = self.home / 'registry/src'
        require(not source.exists() and not source.is_symlink(), 'a1_dependency_sources_not_fresh')
        source.mkdir(mode=0o700)
        registry = source / REGISTRY
        registry.mkdir(mode=0o700)
        for name, manifest in self.manifests.items():
            destination = registry / name
            destination.mkdir(mode=0o700)
            for directory in manifest['directories']:
                (destination / directory).mkdir(parents=True, exist_ok=True, mode=0o700)
            archive = self.home / 'registry/cache' / REGISTRY / (name + '.crate')
            expected = {row['path']: row for row in manifest['files']}
            with tarfile.open(archive, 'r:gz') as stream:
                for member in stream.getmembers():
                    if not member.isfile():
                        continue
                    relative = PurePosixPath(*PurePosixPath(member.name).parts[1:]).as_posix()
                    raw = stream.extractfile(member).read()
                    row = expected[relative]
                    require(len(raw) == row['size'] and sha256(raw) == row['sha256'], 'a1_archive_unpack_drift')
                    target = destination / relative
                    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                    with target.open('xb') as output:
                        os.fchmod(output.fileno(), 0o600)
                        output.write(raw)
        # No fabricated Cargo completion marker: Cargo may add its exact v1
        # marker during metadata. Approved file bytes must remain identical.
        return self.verify()

    def verify(self):
        source = self.home / 'registry/src'
        require(source.is_dir() and not source.is_symlink(), 'a1_dependency_source_root')
        entries = list(source.rglob('*'))
        require(not any(path.is_symlink() for path in entries), 'a1_dependency_source_symlink')
        require({p.name for p in source.iterdir()} == {REGISTRY}, 'a1_dependency_registry_set')
        registry = source / REGISTRY
        require({p.name for p in registry.iterdir()} == set(self.manifests), 'a1_dependency_package_set')
        markers = set()
        for name, manifest in self.manifests.items():
            base = registry / name
            require(base.is_dir(), 'a1_dependency_package_directory')
            files, directories = [], []
            for path in base.rglob('*'):
                relative = path.relative_to(base).as_posix()
                if path.is_dir():
                    directories.append(relative)
                else:
                    require(path.is_file(), 'a1_dependency_source_nonregular')
                    raw = path.read_bytes()
                    if relative == '.cargo-ok':
                        require(raw == CARGO_MARKER, 'a1_dependency_cargo_marker')
                        markers.add(name)
                    else:
                        files.append(dict(path=relative, size=len(raw), sha256=sha256(raw)))
            require(sorted(files, key=lambda row: row['path']) == manifest['files'], 'a1_dependency_source_drift')
            require(sorted(directories) == manifest['directories'], 'a1_dependency_directory_drift')
        require(self.markers_seen <= markers, 'a1_dependency_marker_removed')
        self.markers_seen = markers
        return dict(archive_manifest_sha256=self.manifest_sha256, packages=len(self.manifests),
                    files=sum(len(m['files']) for m in self.manifests.values()), cargo_markers=sorted(markers))
