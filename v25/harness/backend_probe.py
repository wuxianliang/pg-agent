"""W8 six-language artifact, isolated-operation and OS network-guard probe."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import socket
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v25.harness.common import (
    ContractError, Unverified, EvidenceStore, Result, cancellation_scope, clean_env, sha256,
)
from v25.harness.network_guard import guarded_command, probe_guard
from v25.harness.probes import bounded_command

ROOT = Path(__file__).resolve().parents[2]
SOURCES = ROOT / 'v25/tests/fixtures/backends'


def _private_write(path, raw, mode=0o700):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(path, flags, mode)
    with os.fdopen(fd, 'wb') as stream:
        os.fchmod(stream.fileno(), mode)
        stream.write(raw)


def _tool(name, environment, store, *args):
    path = shutil.which(name)
    if not path:
        raise Unverified('tool_absent:' + name)
    resolved = Path(path).resolve()
    return dict(path=path, resolved=str(resolved), sha256=sha256(resolved.read_bytes()),
                version=bounded_command(guarded_command([path, *args], environment).argv,
                                        environment, timeout=30, store=store)['stdout'].strip())


def _run(argv, environment, cwd, store, timeout=60, input_bytes=None):
    guarded = guarded_command(argv, environment)
    return bounded_command(guarded.argv, guarded.environment, cwd=cwd,
                           timeout=timeout, store=store, input_bytes=input_bytes)


def _build(language, source, root, environment, store, esbuild):
    required = {'python': sys.executable, 'javascript': 'node', 'typescript': 'node',
                'go': 'go', 'rust': 'rustup', 'swift': 'swiftc'}[language]
    if not shutil.which(required):
        raise Unverified('tool_absent:' + required)
    artifact = root / ('artifact' + source.suffix)
    if language in ('python', 'javascript'):
        _private_write(artifact, source.read_bytes(), 0o700)
        compiler = None
    elif language == 'typescript':
        builder = Path(esbuild).resolve()
        if not builder.is_file():
            raise Unverified('tool_absent:esbuild')
        execution = _run([str(builder), str(source), '--bundle', '--format=esm',
                          '--platform=node', f'--outfile={artifact}'], environment, root, store, 120)
        if execution['exit']:
            raise ContractError('typescript_build_failed')
        compiler = dict(path=str(builder), sha256=sha256(builder.read_bytes()))
    elif language == 'go':
        environment = dict(environment, GOPROXY='off', GOSUMDB='off', GOTOOLCHAIN='local', CGO_ENABLED='0')
        execution = _run(['go', 'build', '-o', str(artifact), str(source)], environment, root, store, 180)
        if execution['exit']:
            raise ContractError('go_build_failed')
        compiler = _tool('go', environment, store, 'version')
    elif language == 'rust':
        rustup = shutil.which('rustup')
        if not rustup:
            raise Unverified('tool_absent:rustup')
        selected = bounded_command([rustup, 'which', '--toolchain', '1.96.0', 'rustc'],
                                   environment, store=store)
        rustc = selected['stdout'].strip()
        execution = _run([rustc, '--edition=2024', '-O', str(source), '-o', str(artifact)],
                         environment, root, store, 180)
        if execution['exit']:
            raise ContractError('rust_build_failed')
        compiler = dict(path=rustc, sha256=sha256(Path(rustc).read_bytes()))
    elif language == 'swift':
        execution = _run(['swiftc', '-O', str(source), '-o', str(artifact)], environment, root, store, 180)
        if execution['exit']:
            raise ContractError('swift_build_failed')
        compiler = _tool('swiftc', environment, store, '--version')
        sdk = _run(['xcrun', '--show-sdk-path'], environment, root, store, 30)
        compiler['sdk'] = sdk['stdout'].strip()
    else:
        raise ContractError('unknown_language')
    if language in ('python', 'javascript', 'typescript'):
        argv = [sys.executable if language == 'python' else 'node', str(artifact)]
    else:
        argv = [str(artifact)]
    return artifact, argv, compiler


def _operations(argv, root, environment, store):
    from v24.host.line_json import _classify_v2, build_frame_v2
    rows = []
    for operation in ('prepare', 'invoke', 'release', 'inspect'):
        args = {'synthetic': True}
        frame = build_frame_v2(operation, 'v25-attestation', args, 'fixture' if operation == 'invoke' else None)
        execution = _run(argv, environment, root, store, input_bytes=frame)
        if execution['exit']:
            raise ContractError('operation_failed:' + operation + ':' + execution['stderr'])
        classification, decoded = _classify_v2(execution['stdout'].encode(),
                                               operation=operation, exit_code=0)
        if classification != 'success':
            raise ContractError('operation_frame_failed:' + operation + ':' + classification)
        rows.append(dict(operation=operation, classification=classification, result=decoded))
    return rows


def _network_probe(argv, root, environment, store):
    network = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    unix = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    guard_dir = Path(tempfile.mkdtemp(prefix='v25-g-', dir='/tmp')).resolve()
    try:
        network.bind(('127.0.0.1', 0))
        network.listen(8)
        port = network.getsockname()[1]
        with socket.create_connection(('127.0.0.1', port), timeout=3):
            accepted, _ = network.accept()
            accepted.close()
        # The same language fixture must demonstrably connect before its denial
        # is evidence. Exit 9 is the fixture's successful-connect sentinel.
        positive = bounded_command([*argv, '--guard-probe', 'inet', str(port)], environment,
                                   cwd=root, timeout=20, store=store)
        network.settimeout(3)
        if positive['exit'] != 9:
            raise ContractError('language_inet_positive_failed')
        accepted, _ = network.accept()
        accepted.close()
        unix_path = guard_dir / 'echo.sock'
        unix.bind(str(unix_path))
        unix.listen(8)
        errors = []
        def echo():
            try:
                connection, _ = unix.accept()
                with connection:
                    connection.settimeout(5)
                    data = connection.recv(4)
                    connection.sendall(data)
            except Exception as exc:
                errors.append(type(exc).__name__)
        thread = threading.Thread(target=echo, daemon=True)
        thread.start()
        import select
        rows = []
        for descendant in (False, True):
            if descendant:
                if len(argv) == 1:
                    command = ['/bin/sh', '-c', '"$0" --guard-probe inet "$1"', argv[0], str(port)]
                else:
                    command = ['/bin/sh', '-c', '"$0" "$1" --guard-probe inet "$2"', argv[0], argv[1], str(port)]
            else:
                command = [*argv, '--guard-probe', 'inet', str(port)]
            guarded = guarded_command(command, environment)
            execution = bounded_command(guarded.argv, guarded.environment, cwd=root,
                                        timeout=20, store=store)
            if execution['exit'] or execution['stdout'].strip() != 'inet_denied':
                raise ContractError('inet_canary_failed:' + execution['stdout'] + execution['stderr'])
            if select.select([network], [], [], 0)[0]:
                raise ContractError('guard_listener_accepted')
            rows.append(dict(descendant=descendant, denied=True, accepts=0))
        guarded = guarded_command([*argv, '--guard-probe', 'unix', str(unix_path)],
                                  environment, [unix_path])
        execution = bounded_command(guarded.argv, guarded.environment, cwd=root,
                                    timeout=20, store=store)
        thread.join(timeout=10)
        if execution['exit'] or execution['stdout'].strip() != 'unix_allowed' or thread.is_alive() or errors:
            raise ContractError('unix_positive_failed:' + execution['stdout'] + execution['stderr'])
        return dict(inet=rows, unix_echo=True, unguarded_inet_connected=True)
    finally:
        network.close()
        unix.close()
        shutil.rmtree(guard_dir, ignore_errors=True)


def _postgres_positive(store):
    from psycopg2.extensions import parse_dsn
    from v25.harness.fixture import PrivateFixture
    with PrivateFixture() as fixture:
        params = parse_dsn(fixture.db.admin_dsn)
        socket_path = Path(params['host']) / f'.s.PGSQL.{params["port"]}'
        code = ('import psycopg2,sys\n'
                'c=psycopg2.connect(host=sys.argv[1],port=int(sys.argv[2]),dbname=sys.argv[3],user=sys.argv[4])\n'
                'with c.cursor() as cur:\n cur.execute("SELECT 1"); assert cur.fetchone()==(1,)\n'
                'c.close();print("pg_unix_allowed")\n')
        command = [sys.executable, '-c', code, params['host'], str(params['port']),
                   params['dbname'], params['user']]
        environment = clean_env()
        environment['PYTHONPATH'] = str(ROOT)
        guarded = guarded_command(command, environment, [socket_path])
        execution = bounded_command(guarded.argv, guarded.environment, timeout=30, store=store)
        if execution['exit'] or execution['stdout'].strip() != 'pg_unix_allowed':
            raise ContractError('postgres_unix_positive_failed')
        report = dict(format='v25-postgres-unix-guard', v=1, status='PASS',
                      selected_one=True, socket_allowlist_count=1, inet_access='denied_by_profile')
        store.write('guard-postgres.json', report)
        return report


def probe(store, esbuild):
    result = Result()
    recipes = json.loads((SOURCES / 'recipes.json').read_bytes())
    guard = probe_guard(evidence_dir=store)
    rows = []
    for language, recipe in recipes['languages'].items():
        source = SOURCES / recipe['source']
        with tempfile.TemporaryDirectory(prefix='v25-backend-' + language + '-') as directory:
            root = Path(directory).resolve()
            root.chmod(0o700)
            environment = clean_env()
            environment.update(RUSTUP_AUTO_INSTALL='0', RUSTUP_TOOLCHAIN='1.96.0')
            artifact, argv, compiler = _build(language, source, root, environment, store, esbuild)
            isolated = root / 'isolated'
            isolated.mkdir(mode=0o700)
            target = isolated / artifact.name
            _private_write(target, artifact.read_bytes(), 0o700)
            argv = [argv[0], str(target)] if len(argv) > 1 else [str(target)]
            operations = _operations(argv, isolated, environment, store)
            network = _network_probe(argv, isolated, environment, store)
            row = dict(language=language, mode=recipe['mode'], source=recipe['source'],
                       source_sha256=sha256(source.read_bytes()),
                       artifact_sha256=sha256(target.read_bytes()),
                       runtime=argv[:-1] if len(argv) > 1 else None,
                       runtime_identity=_tool(argv[0], environment, store, '--version') if len(argv) > 1 else None,
                       compiler=compiler, operations=operations,
                       type_check=recipe.get('type_check', 'not_applicable'),
                       isolated_directory=True, network=network, status='PASS')
            store.write(f'backends/{language}.json', row)
            rows.append(row)
            print(f'[passed] W8.backend.{language}', flush=True)
    postgres = _postgres_positive(store)
    guard['six_language_attestation'] = 'PASS'
    report = dict(format='v25-backend-attestation', v=1, status='PASS',
                  os=platform.system(), architecture=platform.machine(),
                  python_guard=guard, languages=rows, host_postgres=postgres,
                  executable_argv='planned_M1', launcher_runtime_digest='planned_M1')
    store.write('backend-attestation.json', report)
    return result, report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence-dir', type=Path, required=True)
    parser.add_argument('--esbuild', type=Path, required=True)
    args = parser.parse_args(argv)
    store = EvidenceStore(args.evidence_dir)
    try:
        result, _ = probe(store, args.esbuild)
    except Unverified as exc:
        result = Result()
        result.missing(str(exc))
    except Exception as exc:
        print('[failed] backend probe: ' + type(exc).__name__, flush=True)
        return 1
    print(json.dumps(result.as_dict()))
    return int(result.status)


if __name__ == '__main__':
    with cancellation_scope():
        raise SystemExit(main())
