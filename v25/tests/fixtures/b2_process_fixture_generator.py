#!/usr/bin/env python3
"""Generate B2 L1 process fixtures into a fresh private scratch directory.

Behavior IDs, byte templates, readiness gating and birth registration are part
of this tracked generator. The generated scripts never use readiness sleeps.
"""
import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from v24.host import canonical as v24_canonical, line_json
from v25.harness.common import canonical, sha256

BEHAVIORS = ('stdout_valid_65536', 'stdout_valid_65537', 'stderr_valid_16384',
    'stderr_valid_16385', 'abnormal_exit_v2_success', 'stdin_not_read_exit0',
    'stdin_not_read_hold', 'dual_output_backpressure', 'closed_outputs_leader_alive',
    'leader_exit_descendant_hold', 'descendant_hold_both_pipes',
    'env_secret_probe', 'fd_probe')

SCRIPT = r'''import fcntl
import json
import os
import signal
import sys
import time


def ready(path, behavior, descendant=None):
    document = {
        'behavior': behavior,
        'pid': os.getpid(),
        'ppid': os.getppid(),
        'pgid': os.getpgid(0),
        'descendant_pid': descendant,
        'descendant_pgid': os.getpgid(descendant) if descendant is not None else None,
        'stage': 'descendant_birth_registered' if descendant is not None else 'direct_birth_registered',
    }
    raw = json.dumps(document, sort_keys=True, separators=(',', ':')).encode() + b'\n'
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    with os.fdopen(fd, 'wb') as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def write_all(fd, raw):
    view = memoryview(raw)
    while view:
        written = os.write(fd, view)
        if written <= 0:
            raise OSError('short_write')
        view = view[written:]


def main():
    behavior, ready_path, payload_path = sys.argv[1:4]
    if behavior == 'leader_exit_descendant_hold':
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        descendant = os.fork()
        if descendant < 0:
            raise OSError('fork_failed')
        if descendant == 0:
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            while True:
                signal.pause()
        ready(ready_path, behavior, descendant)
        return 0
    if behavior == 'stdin_not_read_hold':
        ready(ready_path, behavior)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        while True:
            signal.pause()
    if behavior == 'closed_outputs_leader_alive':
        ready(ready_path, behavior)
        os.close(1)
        os.close(2)
        time.sleep(0.2)
        return 0
    if behavior == 'env_secret_probe':
        ready(ready_path, behavior)
        keys = ('HARMLESS', 'INNOCUOUS_NAME', 'DEEPSEEK_API_KEY', 'PGHOST', 'MY_DSN', 'BOOTSTRAP_FD', 'IPC_FD')
        write_all(1, json.dumps({key: os.environ.get(key) for key in keys}, sort_keys=True).encode())
        return 0
    if behavior == 'fd_probe':
        ready(ready_path, behavior)
        fd = int(sys.argv[4])
        try:
            fcntl.fcntl(fd, fcntl.F_GETFD)
            inherited = True
        except OSError:
            inherited = False
        write_all(1, json.dumps({'inherited': inherited}, sort_keys=True).encode())
        return 0
    if behavior == 'descendant_hold_both_pipes':
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        descendant = os.fork()
        if descendant < 0:
            raise OSError('fork_failed')
        # Both generations keep the inherited stdout/stderr descriptors open.
        # The leader alone writes the birth record, then both wait indefinitely.
        if descendant == 0:
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            while True:
                signal.pause()
        ready(ready_path, behavior, descendant)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        while True:
            signal.pause()
    # Direct-child registration is complete before any payload read/write or exit.
    ready(ready_path, behavior)
    if behavior in ('stderr_valid_16384', 'dual_output_backpressure'):
        with open(payload_path, 'rb') as stream:
            document = json.load(stream)
        write_all(1, bytes.fromhex(document['stdout_hex']))
        write_all(2, bytes.fromhex(document['stderr_hex']))
        return 0
    if behavior == 'stderr_valid_16385':
        with open(payload_path, 'rb') as stream:
            document = json.load(stream)
        write_all(1, bytes.fromhex(document['stdout_hex']))
        write_all(2, bytes.fromhex(document['stderr_hex']))
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        while True:
            signal.pause()
    with open(payload_path, 'rb') as stream:
        raw = stream.read()
    write_all(1, raw)
    if behavior == 'abnormal_exit_v2_success':
        return 17
    if behavior == 'stdin_not_read_exit0':
        return 0
    if behavior == 'stdout_valid_65536':
        return 0
    if behavior == 'stdout_valid_65537':
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        while True:
            signal.pause()
    raise ValueError('unknown_behavior')


if __name__ == '__main__':
    raise SystemExit(main())
'''


def write(path, raw):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def frame(inner):
    result = json.dumps(inner, ensure_ascii=False, sort_keys=True,
        separators=(',', ':'), allow_nan=False)
    outer = json.dumps({'ok': True, 'result': result}, ensure_ascii=False,
        sort_keys=True, separators=(',', ':'), allow_nan=False)
    return outer.encode('utf-8') + b'\n'


def padded_frame(size):
    base = frame({'padding': '', 'value': 1})
    padding = size - len(base)
    if padding < 0:
        raise ValueError('frame_target_too_small')
    raw = frame({'padding': 'x' * padding, 'value': 1})
    if len(raw) != size:
        raise AssertionError('frame_padding_size')
    parsed = line_json._frames(raw)
    decoded = line_json._success_frame(parsed)
    if decoded is None or decoded['value'] != 1 or len(decoded['padding']) != padding:
        raise AssertionError('frame_not_verifiably_valid')
    return raw


def record(path):
    raw = path.read_bytes()
    return dict(path=str(path), size=len(raw), sha256=sha256(raw))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', required=True, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    if args.output_dir.exists() or args.output_dir.is_symlink():
        raise ValueError('fixture_output_not_fresh')
    args.output_dir.mkdir(mode=0o700)
    script = args.output_dir / 'b2_process_fixture.py'
    write(script, SCRIPT.encode())
    payloads = {}
    for behavior, size in (('stdout_valid_65536', 65536), ('stdout_valid_65537', 65537)):
        path = args.output_dir / (behavior + '.bin')
        write(path, padded_frame(size))
        payloads[behavior] = record(path)
    stdin = args.output_dir / 'stdin_not_read_exit0.bin'
    write(stdin, frame({}))
    payloads['stdin_not_read_exit0'] = record(stdin)
    stderr = args.output_dir / 'stderr_valid_16385.json'
    write(stderr, canonical(dict(stdout_hex=frame({}).hex(), stderr_hex=(b'x' * 16385).hex())) + b'\n')
    payloads['stderr_valid_16385'] = record(stderr)
    abnormal = args.output_dir / 'abnormal_exit_v2_success.bin'
    write(abnormal, v24_canonical.compact_json({'ok': True, 'result': {'value': 1}, 'v': 2}) + b'\n')
    payloads['abnormal_exit_v2_success'] = record(abnormal)
    stderr_positive = args.output_dir / 'stderr_valid_16384.json'
    write(stderr_positive, canonical(dict(stdout_hex=frame({}).hex(), stderr_hex=(b'x' * 16384).hex())) + b'\n')
    payloads['stderr_valid_16384'] = record(stderr_positive)
    dual = args.output_dir / 'dual_output_backpressure.json'
    write(dual, canonical(dict(stdout_hex=(b'o' * 60000).hex(), stderr_hex=(b'e' * 16000).hex())) + b'\n')
    payloads['dual_output_backpressure'] = record(dual)
    document = dict(format='v25-b2-process-fixture-behaviors', v=1,
        generator=str(Path(__file__).resolve()), generator_sha256=sha256(Path(__file__).read_bytes()),
        script=record(script), payloads=payloads,
        behavior_ids=list(BEHAVIORS),
        byte_templates=dict(
            stdout_valid_65536='canonical v1 success envelope with inner {padding,value}; exact 65536 bytes and terminal LF',
            stdout_valid_65537='same independently validated frame family; exact 65537 bytes for limit+1',
            stdin_not_read_exit0='canonical v1 success empty-object inner frame; child never reads fd0',
            stderr_valid_16385='valid v1 success stdout plus exactly 16385 stderr bytes',
            abnormal_exit_v2_success='valid v2 invoke success frame followed by exit 17; frame must not mask abnormal exit',
            stderr_valid_16384='valid v1 success stdout plus exactly 16384 stderr bytes; exits zero',
            stdin_not_read_hold='child never reads fd0 and remains alive until group KILL',
            dual_output_backpressure='60000 stdout plus 16000 stderr bytes to exercise duplex drain',
            closed_outputs_leader_alive='leader closes stdout/stderr then remains alive for 200ms before exit 0',
            leader_exit_descendant_hold='leader exits zero while descendant holds both pipes until group KILL',
            env_secret_probe='reports selected environment values after production secret stripping',
            fd_probe='reports fcntl(F_GETFD) survival for the registered sentinel descriptor',
            descendant_hold_both_pipes='leader and one descendant inherit and hold stdout+stderr; TERM ignored; KILL required'),
        readiness=dict(protocol='json+LF, O_NOFOLLOW, fsync; parent preserves each run record before next consumer',
            sleep_used=False,
            direct='direct_birth_registered before payload read/write or exit',
            descendant='descendant_birth_registered after fork and before either generation pauses',
            fields=['behavior', 'pid', 'ppid', 'pgid', 'descendant_pid', 'descendant_pgid', 'stage']),
        birth_ownership=dict(process_group='child PGID equals direct child PID',
            descendant_pgid='descendant inherits direct child PGID',
            direct_reap_only=True, non_direct_wait_claimed=False))
    manifest = args.output_dir / 'behavior-manifest.json'
    write(manifest, canonical(document) + b'\n')
    print(json.dumps(dict(script=record(script), behavior_manifest=record(manifest),
        payloads=payloads), sort_keys=True))


if __name__ == '__main__':
    main()
