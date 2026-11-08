"""Read-only tool identity and actual offline Cargo capability probes.

These probes are partial W8 evidence, never M0 acceptance or Rust production.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import tomllib

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v25.harness.common import (
    ContractError, EvidenceStore, Result, SecretDetected, Status, Unverified,
    cancellation_scope, clean_env, scan_secrets, sha256,
)
from v25.harness.network_guard import guarded_command, probe_guard

DEPENDENCIES = (
    ('tokio', '1.54.1', ('rt', 'net', 'time', 'io-util', 'sync', 'process')),
    ('tokio-postgres', '0.7.18', ('runtime', 'with-serde_json-1')),
    ('serde_json', '1.0.154', ('std', 'arbitrary_precision', 'unbounded_depth')),
    ('sha2', '0.11.0', ()),
    ('rustix', '1.1.5', ('std', 'fs', 'process')),
    ('ureq', '3.3.0', ('rustls',)),
    ('rustls', '0.23.40', ('std', 'ring', 'tls12')),
    ('bigdecimal', '0.4.11', ('std',)),
)


def candidate_manifest(dependencies=DEPENDENCIES):
    lines = ['[package]', 'name = "v25-m0-subset"', 'version = "0.0.0"',
             'edition = "2024"', '[dependencies]']
    for name, version, features in dependencies:
        lines.append(name + ' = { version = "=' + version
                     + '", default-features = false, features = '
                     + json.dumps(list(features)) + ' }')
    return '\n'.join(lines) + '\n'


def _stop_owned_group(process, *, grace=10):
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        return process.communicate(timeout=grace)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        return process.communicate(timeout=10)


def bounded_command(argv, environment, *, cwd=ROOT, timeout=120, store=None, cancel_grace=10,
                    input_bytes=None):
    start = time.monotonic_ns()
    process = subprocess.Popen(argv, env=environment, cwd=cwd, stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    timed_out = False
    try:
        try:
            stdout, stderr = process.communicate(input=input_bytes, timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            stdout, stderr = _stop_owned_group(process, grace=cancel_grace)
    except BaseException:
        _stop_owned_group(process, grace=cancel_grace)
        raise
    try:
        scan_secrets(stdout)
        scan_secrets(stderr)
    except SecretDetected:
        if store is not None:
            store.poisoned = True
        raise
    return dict(argv=list(map(str, argv)), exit=process.returncode, timeout=timed_out,
                elapsed_ns=time.monotonic_ns() - start,
                stdout=stdout.decode('utf-8', errors='replace'),
                stderr=stderr.decode('utf-8', errors='replace'))


def inventory(*, esbuild_path=None, store=None):
    specs = (
        ('rustc', ['rustc', '--version']), ('cargo', ['cargo', '--version']),
        ('rustup', ['rustup', 'toolchain', 'list']), ('node', ['node', '--version']),
        ('npm', ['npm', '--version']), ('tsc', ['tsc', '--version']),
        ('esbuild', ['esbuild', '--version']), ('swift', ['swift', '--version']),
        ('swiftc', ['swiftc', '--version']), ('go', ['go', 'version']),
        ('python', [sys.executable, '--version']), ('uv', ['uv', '--version']),
        ('psql', ['psql', '--version']), ('pg_config', ['pg_config', '--version']),
    )
    result = []
    environment = clean_env()
    environment.update(RUSTUP_AUTO_INSTALL='0', CARGO_NET_OFFLINE='true',
                       GOPROXY='off', GOSUMDB='off', GOTOOLCHAIN='local')
    for name, argv in specs:
        path = shutil.which(argv[0])
        # esbuild is not on PATH; only use the plan's exact local location.
        if not path and name == 'esbuild':
            local = Path(esbuild_path) if esbuild_path else ROOT / 'v13/pi_ports/node_modules/.bin/esbuild'
            if local.is_file():
                path = str(local)
        if not path:
            result.append(dict(name=name, available=False, status='UNVERIFIED'))
            continue
        resolved = Path(path).resolve()
        guarded = guarded_command([path, *argv[1:]], environment)
        row = bounded_command(guarded.argv, guarded.environment, timeout=30, store=store)
        result.append(dict(name=name, path=str(path), resolved=str(resolved),
                           sha256=sha256(resolved.read_bytes()), available=row['exit'] == 0,
                           version=row['stdout'].strip(), exit=row['exit'],
                           status='PASS' if row['exit'] == 0 else 'UNVERIFIED',
                           usability='unusable_for_pg18_cluster' if name in ('psql', 'pg_config') else 'probe_only'))
    return dict(format='v25-toolchain-probe', v=1, os=platform.system(),
                architecture=platform.machine(), tools=result,
                pg18_runtime='attested_separately_by_W0_fixture',
                six_language_attestation='UNVERIFIED')


def _cached_packages(cargo_home=None):
    cargo_home = Path(cargo_home or os.environ.get('CARGO_HOME', Path.home() / '.cargo'))
    rows = []
    for name, version, features in DEPENDENCIES:
        source = sorted((cargo_home / 'registry/src').glob(f'*/{name}-{version}/Cargo.toml'))
        archives = sorted((cargo_home / 'registry/cache').glob(f'*/{name}-{version}.crate'))
        metadata = tomllib.loads(source[0].read_text()) if source else {}
        rows.append(dict(package=name, version=version, features=list(features),
                         default_features=False,
                         status='cached' if source and archives else 'not_cached',
                         source=str(source[0]) if source else None,
                         archive=str(archives[0]) if archives else None,
                         archive_sha256=sha256(archives[0].read_bytes()) if archives else None,
                         msrv=metadata.get('package', {}).get('rust-version'),
                         transitive_closure='UNVERIFIED'))
    return rows


def cargo_failure_kind(stderr):
    """Only explicit offline absence is UNVERIFIED; malformed input is FAIL."""
    if re.search(r'^error: no matching package named `[^`]+` found', stderr, re.M) and 'offline' in stderr:
        return 'missing'
    if re.search(r'^error: failed to download `[^`]+`', stderr, re.M) and (
            'attempting to make an HTTP request, but --offline was specified' in stderr):
        return 'missing'
    return 'failure'


def cargo_probe(store, *, canonical_cache=False, prepared_cargo_home=None):
    if canonical_cache and prepared_cargo_home:
        raise ContractError('cargo_cache_mode_conflict')
    result = Result()
    environment = clean_env()
    environment.update(RUSTUP_AUTO_INSTALL='0', RUSTUP_TOOLCHAIN='1.96.0', CARGO_NET_OFFLINE='true')
    rustup = shutil.which('rustup')
    if not rustup:
        result.missing('rustup_absent')
        return result, dict(format='v25-rust-deps-probe', v=1, status='UNVERIFIED')
    selected = bounded_command([rustup, 'which', '--toolchain', '1.96.0', 'cargo'], environment, store=store)
    if selected['exit']:
        result.missing('rust_1_96_0_absent')
        return result, dict(format='v25-rust-deps-probe', v=1, status='UNVERIFIED')
    cargo = selected['stdout'].strip()
    report = dict(format='v25-rust-deps-probe', v=1, toolchain='1.96.0',
                  candidates=[], commands=[],
                  decimal=dict(status='UNVERIFIED', reason='pricing_requires_quantize_round_half_up_and_python_decimal_context'),
                  status='UNVERIFIED')
    with tempfile.TemporaryDirectory(prefix='v25-rust-probe-') as directory:
        root = Path(directory).resolve()
        if canonical_cache:
            # A process-local CARGO_HOME uses the already present crates.io
            # index/cache without editing the user's rsproxy configuration.
            # No registry data is downloaded or copied into the repository.
            registry = Path(os.environ.get('CARGO_HOME', Path.home() / '.cargo')) / 'registry'
            isolated_home = root / 'cargo-home'
            isolated_home.mkdir(mode=0o700)
            (isolated_home / 'registry').symlink_to(registry, target_is_directory=True)
            environment['CARGO_HOME'] = str(isolated_home)
        elif prepared_cargo_home:
            prepared = Path(prepared_cargo_home).resolve()
            if not prepared.is_dir() or (prepared / 'registry/src').exists():
                raise ContractError('prepared_cargo_home_not_clean')
            environment['CARGO_HOME'] = str(prepared)
        report['registry_mode'] = ('prepared_clean_cache' if prepared_cargo_home else
                                   'existing_crates_io_cache' if canonical_cache else 'user_configuration')
        for label, dependencies in (('zero', ()), ('subset', DEPENDENCIES)):
            crate = root / label
            (crate / 'src').mkdir(parents=True)
            if label == 'zero':
                manifest = '[package]\nname = "v25-m0-zero"\nversion = "0.0.0"\nedition = "2024"\n[dependencies]\n'
            else:
                manifest = candidate_manifest(dependencies)
            (crate / 'Cargo.toml').write_text(manifest)
            # Real APIs are compiled when resolution succeeds. No socket call.
            program = 'fn main() {}\n' if label == 'zero' else (
                'use sha2::Digest;\nfn main() {\n'
                ' let _runtime=tokio::runtime::Builder::new_current_thread().enable_all().build().unwrap();\n'
                ' let mut config=tokio_postgres::Config::new();config.host_path("/tmp");\n'
                ' let _:serde_json::Value=serde_json::from_str("{\\"x\\":9007199254740993}").unwrap();\n'
                ' let _=sha2::Sha256::digest(b"fixture");\n'
                ' let _=rustls::crypto::ring::default_provider();\n'
                ' let _=ureq::Agent::config_builder().http_status_as_error(false).max_redirects(0).build();\n'
                ' let _=rustix::fs::FlockOperation::NonBlockingLockExclusive;\n'
                ' let _=rustix::process::Signal::KILL;\n}\n')
            (crate / 'src/main.rs').write_text(program)
            steps = [['build', '--offline']] if label == 'zero' else [
                ['generate-lockfile', '--offline'], ['fetch', '--locked', '--offline'],
                ['build', '--locked', '--offline']]
            for number, step in enumerate(steps):
                if label == 'subset' and step[0] != 'generate-lockfile':
                    matches = (crate / 'Cargo.lock').read_bytes() == (ROOT / 'v25/gate/rust_probe_lock.txt').read_bytes()
                    report['lock_matches_frozen'] = matches
                    if not matches:
                        result.fail('cargo_frozen_lock_mismatch')
                        break
                guarded = guarded_command([cargo, *step], environment)
                row = bounded_command(guarded.argv, guarded.environment, cwd=crate, timeout=180, store=store)
                reference = store.write(f'cargo/{label}-{number}.json', row)
                report['commands'].append(dict(label=label, step=step, exit=row['exit'],
                                               timeout=row['timeout'], evidence=reference))
                if row['timeout']:
                    result.fail('cargo_probe_timeout')
                    break
                if row['exit']:
                    if label == 'zero':
                        result.fail('cargo_zero_dependency_build_failed')
                    elif step[0] in ('generate-lockfile', 'fetch') and cargo_failure_kind(row['stderr']) == 'missing':
                        result.missing('cargo_offline_dependency_closure_missing')
                    else:
                        result.fail('cargo_subset_build_failed')
                    break
            lock = crate / 'Cargo.lock'
            if label == 'subset' and lock.exists():
                report['lock_matches_frozen'] = lock.read_bytes() == (ROOT / 'v25/gate/rust_probe_lock.txt').read_bytes()
                report['lock'] = store.write('cargo/rust_probe_lock.txt', lock.read_bytes(), raw=True)
                report['resolved_packages'] = tomllib.loads(lock.read_text())['package']
            if result.status == Status.FAIL:
                break
    report['candidates'] = _cached_packages(environment.get('CARGO_HOME'))
    if prepared_cargo_home and result.status != Status.FAIL:
        from v25.harness.decimal_candidate import probe_decimal
        decimal_result, decimal_report = probe_decimal(store, prepared_cargo_home)
        result.merge(decimal_result)
        report['decimal'] = decimal_report
    elif not prepared_cargo_home:
        result.missing('decimal_candidate_unresolved')
    report['status'] = result.status.name
    report['result'] = result.as_dict()
    return result, report


def preflight(store, *, esbuild_path=None, canonical_cache=False, prepared_cargo_home=None):
    guard = probe_guard(evidence_dir=store)
    tools = inventory(esbuild_path=esbuild_path, store=store)
    store.write('toolchain-probe.json', tools)
    result, dependencies = cargo_probe(store, canonical_cache=canonical_cache,
                                       prepared_cargo_home=prepared_cargo_home)
    store.write('rust-deps-probe.json', dependencies)
    # Absence is recorded even though the independent Cargo probe can proceed.
    for row in tools['tools']:
        if not row['available'] and row['name'] not in ('tsc',):
            result.missing('tool_absent:' + row['name'])
    return result, dict(guard=guard, tools=tools, dependencies=dependencies)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preflight', action='store_true', required=True)
    parser.add_argument('--evidence-dir', type=Path, required=True)
    parser.add_argument('--esbuild', type=Path)
    parser.add_argument('--canonical-cache', action='store_true')
    parser.add_argument('--prepared-cargo-home', type=Path)
    args = parser.parse_args(argv)
    store = EvidenceStore(args.evidence_dir)
    try:
        result, _ = preflight(store, esbuild_path=args.esbuild,
                              canonical_cache=args.canonical_cache,
                              prepared_cargo_home=args.prepared_cargo_home)
    except Unverified:
        result = Result()
        result.missing('os_network_guard_unavailable')
    except Exception as exc:
        print('[failed] preflight: ' + type(exc).__name__, flush=True)
        if store.poisoned:
            print('[failed] evidence_poisoned; no further writes permitted', flush=True)
        return 1
    if not store.poisoned:
        store.write('preflight-result.json', result.as_dict())
    print(json.dumps(result.as_dict()), flush=True)
    return int(result.status)


if __name__ == '__main__':
    with cancellation_scope():
        raise SystemExit(main())
