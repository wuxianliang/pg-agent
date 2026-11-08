"""Prepare an exact locked Cargo cache; never resolve, build, or update crates."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import sys
import tomllib
from urllib.parse import urlparse
from urllib.request import build_opener, ProxyHandler, Request

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v25.harness.common import (
    ContractError, EvidenceStore, cancellation_scope, private_dir, sha256,
)
from v25.harness.probes import candidate_manifest

CRATES_IO_SOURCE = 'registry+https://github.com/rust-lang/crates.io-index'
STATIC_CRATES = 'https://static.crates.io/crates'
MAX_ARCHIVE_BYTES = 64 * 1024 * 1024


def _write_archive(path: Path, raw: bytes) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def _locked_packages(lock_path: Path) -> list[dict]:
    packages = []
    for row in tomllib.loads(lock_path.read_text())['package']:
        if row.get('source') is None and row['name'] == 'v25-m0-subset':
            continue
        if row.get('source') != CRATES_IO_SOURCE or not row.get('checksum'):
            raise ContractError('dependency_source_not_frozen')
        packages.append(dict(name=row['name'], version=row['version'],
                             source=row['source'], checksum=row['checksum']))
    return sorted(packages, key=lambda row: (row['name'], row['version']))


def _existing_archive(package: dict, source_home: Path) -> tuple[Path, bytes] | None:
    name = f"{package['name']}-{package['version']}.crate"
    matches = []
    for candidate in (source_home / 'registry/cache').glob(f'*/{name}'):
        raw = candidate.read_bytes()
        if sha256(raw) == package['checksum']:
            matches.append((candidate, raw))
    if len(matches) > 1 and len({str(path.parent) for path, _ in matches}) > 1:
        raise ContractError('dependency_ambiguous_registry')
    return matches[0] if matches else None


def _download(package: dict) -> tuple[str, bytes]:
    name, version = package['name'], package['version']
    url = f'{STATIC_CRATES}/{name}/{name}-{version}.crate'
    request = Request(url, headers={
        'Accept': 'application/octet-stream',
        'User-Agent': 'v25-m0-dependency-prepare/1',
    })
    with build_opener(ProxyHandler({})).open(request, timeout=30) as response:
        final = urlparse(response.geturl())
        if final.scheme != 'https' or final.hostname != 'static.crates.io':
            raise ContractError('dependency_redirect_not_allowed')
        raw = response.read(MAX_ARCHIVE_BYTES + 1)
    if len(raw) > MAX_ARCHIVE_BYTES:
        raise ContractError('dependency_archive_too_large')
    if sha256(raw) != package['checksum']:
        raise ContractError('dependency_checksum_mismatch')
    return url, raw


def prepare(lock_path: Path, source_home: Path, cache_dir: Path,
            evidence_dir: Path, *, prefetch: bool) -> int:
    store = EvidenceStore(evidence_dir)
    packages = _locked_packages(lock_path)
    manifest = candidate_manifest().encode()
    store.write('candidate-Cargo.toml', manifest, raw=True)
    store.write('frozen-Cargo.lock', lock_path.read_bytes(), raw=True)
    before = []
    present = {}
    for package in packages:
        found = _existing_archive(package, source_home)
        name = f"{package['name']}-{package['version']}.crate"
        if found:
            path, raw = found
            before.append(dict(**package, archive=name, status='present',
                               size=len(raw), actual_sha256=sha256(raw)))
            present[(package['name'], package['version'])] = (path, raw)
        else:
            before.append(dict(**package, archive=name, status='missing_archive'))
    inventory = dict(format='v25-dependency-inventory', v=1,
                     lock_sha256=sha256(lock_path.read_bytes()),
                     candidate_manifest_sha256=sha256(manifest),
                     package_count=len(packages), packages=before)
    store.write('inventory-before.json', inventory)
    missing = [row for row in before if row['status'] == 'missing_archive']
    if missing and not prefetch:
        store.write('prepare-result.json', dict(status='UNVERIFIED', missing=len(missing)))
        print(json.dumps(dict(status='UNVERIFIED', packages=len(packages), missing=len(missing))))
        return 2

    cache_root = private_dir(cache_dir)
    registry_names = sorted({path.parent.name for path, _ in present.values()})
    if len(registry_names) != 1:
        raise ContractError('dependency_registry_identity')
    registry_name = registry_names[0]
    source_index = source_home / 'registry/index' / registry_name
    if not source_index.is_dir():
        raise ContractError('dependency_index_missing')
    target_registry = cache_root / 'registry'
    shutil.copytree(source_index, target_registry / 'index' / registry_name)
    target_cache = target_registry / 'cache' / registry_name
    target_cache.mkdir(parents=True, mode=0o700)
    rows = []
    for package in before:
        target = target_cache / package['archive']
        key = (package['name'], package['version'])
        if key in present:
            _, raw = present[key]
            method = 'existing_archive'
            url = None
        else:
            url, raw = _download(package)
            method = 'controlled_prefetch'
        if sha256(raw) != package['checksum']:
            raise ContractError('dependency_checksum_mismatch')
        _write_archive(target, raw)
        identity = {key: value for key, value in package.items()
                    if key not in ('status', 'size', 'actual_sha256')}
        rows.append(dict(**identity, status=method, size=len(raw),
                         actual_sha256=sha256(raw), download_url=url))
    for directory, subdirs, files in os.walk(cache_root):
        Path(directory).chmod(0o700)
        for name in files:
            (Path(directory) / name).chmod(0o600)
    verified = []
    for package in packages:
        raw = (target_cache / f"{package['name']}-{package['version']}.crate").read_bytes()
        if sha256(raw) != package['checksum']:
            raise ContractError('dependency_prepared_checksum_mismatch')
        verified.append(dict(name=package['name'], version=package['version'],
                             size=len(raw), sha256=sha256(raw)))
    report = dict(format='v25-dependency-preparation', v=1, status='PASS',
                  prepared_at=datetime.now(timezone.utc).isoformat(),
                  lock_sha256=sha256(lock_path.read_bytes()),
                  candidate_manifest_sha256=sha256(manifest),
                  registry=registry_name, package_count=len(packages),
                  prefetched_count=sum(row['status'] == 'controlled_prefetch' for row in rows),
                  packages=rows, verification=verified,
                  network_actions='fixed_archive_downloads_only',
                  dependency_resolution='not_performed', build='not_performed')
    store.write('prepare-result.json', report)
    print(json.dumps(dict(status='PASS', packages=len(packages),
                          prefetched=report['prefetched_count'], cargo_home=str(cache_root))))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lock', type=Path, default=ROOT / 'v25/gate/rust_probe_lock.txt')
    parser.add_argument('--source-cargo-home', type=Path,
                        default=Path(os.environ.get('CARGO_HOME', Path.home() / '.cargo')))
    parser.add_argument('--cache-dir', type=Path, required=True)
    parser.add_argument('--evidence-dir', type=Path, required=True)
    parser.add_argument('--prefetch', action='store_true')
    args = parser.parse_args(argv)
    try:
        return prepare(args.lock.resolve(), args.source_cargo_home.resolve(),
                       args.cache_dir, args.evidence_dir, prefetch=args.prefetch)
    except Exception as exc:
        print('[failed] dependency preparation: ' + type(exc).__name__, flush=True)
        return 1


if __name__ == '__main__':
    with cancellation_scope():
        raise SystemExit(main())
