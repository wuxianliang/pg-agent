"""OS enforcement entry point. Python canaries do NOT attest six backends."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import platform
import select
import shutil
import socket
import subprocess
import sys
import tempfile
import threading

from v25.harness.common import ContractError, Unverified, clean_env, sha256


@dataclass(frozen=True)
class GuardedCommand:
    argv: list[str]
    environment: dict[str, str]
    profile_sha256: str


def guarded_command(argv, environment, unix_socket_allowlist=()):
    executable = shutil.which('sandbox-exec')
    if platform.system() != 'Darwin' or not executable:
        raise Unverified('os_network_guard_unavailable')
    rules = ['(version 1)', '(allow default)', '(deny network*)']
    for path in unix_socket_allowlist:
        path = Path(path)
        if not path.is_absolute():
            raise ContractError('socket_allowlist_not_absolute')
        rules.append('(allow network-outbound (remote unix-socket (literal '
                     + json.dumps(str(path), ensure_ascii=False) + ')))')
    profile = '\n'.join(rules)
    return GuardedCommand([executable, '-p', profile, *map(str, argv)],
                          dict(environment), sha256(profile.encode()))


def probe_guard(toolchain=None, evidence_dir=None):
    """Actual Python parent/descendant canaries; L3 backends remain pending.

    Proves listening endpoints first, then checks rejection and zero accepts.
    No real provider is involved. Output is only statuses and numeric errno.
    """
    with tempfile.TemporaryDirectory(prefix='v25-guard-') as directory:
        unix_path = Path(directory).resolve() / 'echo.sock'
        network = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        unix = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            network.bind(('127.0.0.1', 0))
            network.listen(8)
            port = network.getsockname()[1]
            # Unguarded positive control eliminates connection-refused false positives.
            with socket.create_connection(('127.0.0.1', port), timeout=3):
                accepted, _ = network.accept()
                accepted.close()
            unix.bind(str(unix_path))
            unix.listen(1)
            unix.settimeout(10)
            echo_errors = []
            def echo():
                try:
                    connection, _ = unix.accept()
                    with connection:
                        connection.settimeout(5)
                        received = connection.recv(4)
                        connection.sendall(received)
                except Exception as exc:
                    echo_errors.append(type(exc).__name__)
            thread = threading.Thread(target=echo, daemon=True)
            thread.start()
            code = (
                'import socket,sys\n'
                's=socket.socket();s.settimeout(3)\n'
                'try:\n s.connect(("127.0.0.1",int(sys.argv[1])))\n'
                'except PermissionError:\n print("inet_denied")\n'
                'else:\n raise SystemExit(9)\n'
            )
            environment = clean_env()
            observations = []
            for descendant in (False, True):
                command = [sys.executable, '-c', code, str(port)]
                if descendant:
                    command = [sys.executable, '-c',
                               'import subprocess,sys;raise SystemExit(subprocess.call(sys.argv[1:]))',
                               *command]
                guarded = guarded_command(command, environment)
                result = subprocess.run(guarded.argv, env=guarded.environment,
                                        capture_output=True, timeout=15)
                if result.returncode or result.stdout.strip() != b'inet_denied':
                    raise ContractError('network_rejection_canary_failed')
                if select.select([network], [], [], 0)[0]:
                    raise ContractError('guard_listener_accepted')
                observations.append(dict(descendant=descendant, denied=True, accepts=0))
            unix_code = ('import socket,sys\n'
                         's=socket.socket(socket.AF_UNIX);s.settimeout(3)\n'
                         's.connect(sys.argv[1]);s.sendall(b"ping")\n'
                         'assert s.recv(4)==b"ping"\nprint("unix_allowed")\n')
            guarded = guarded_command([sys.executable, '-c', unix_code, str(unix_path)],
                                      environment, [unix_path])
            result = subprocess.run(guarded.argv, env=environment, capture_output=True, timeout=15)
            thread.join(timeout=12)
            if (result.returncode or result.stdout.strip() != b'unix_allowed'
                    or thread.is_alive() or echo_errors):
                raise ContractError('unix_echo_positive_failed')
            report = dict(format='v25-guard-capability', v=1, os=platform.system(),
                          python_canaries='PASS', inet=observations, unix_echo=True,
                          descendants_inherit=True, profile_sha256=guarded.profile_sha256,
                          six_language_attestation='UNVERIFIED')
            if evidence_dir is not None:
                evidence_dir.write('guard-python.json', report)
            return report
        finally:
            network.close()
            unix.close()
