#!/usr/bin/env python3
"""B2 prepare/replay/controls/lifecycle/L2 single-file contract gate.

Every receipt except a candidate-kind L2 pass asserts b2_acceptance=false.
Preflight covers five families, named native tests, three mutants and the
fake-child harness; lifecycle and L2 bind the final candidate only.
"""
from __future__ import annotations

import argparse
import ast
import contextlib
import ctypes
import ctypes.util
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import re
import selectors
import signal
import shutil
import subprocess
import sys
import tempfile
import time
import threading
import tomllib
import traceback

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v25.harness.common import ContractError, Unverified, canonical, sha256
from v25.harness.m1_a1_identity import package_rows, require
from v25.harness.m1_b1_contracts import strict_json, typed_equal
from v25.harness.m1_build import cache_inventory, tree_identity

BASE_COMMIT = 'e2dd713c973428e849f698a4bd7197f96995d1bb'
SIGNATURE_COMMIT = 'dc73fdfe2558ac0c4a629ac46bf9152f5049bc3f'
BRANCH = 'v25/m1-b2-2026-11-25'
WIP1_COMMIT = '217088ad6ed78c623fbc99440537295fad7e6b37'
WIP1_PATHS = [['A', 'v25/gate/b2_build_profile.json'],
    ['A', 'v25/harness/m1_b2_reference.py'],
    ['M', 'v25/rust/crates/pump/src/lib.rs'],
    ['A', 'v25/rust/crates/pump/src/line_json.rs'],
    ['A', 'v25/rust/crates/pump/src/process_io.rs'],
    ['A', 'v25/rust/crates/pump/tests/b2_contract_driver.rs'],
    ['A', 'v25/rust/crates/pump/tests/b2_native.rs'],
    ['A', 'v25/tests/fixtures/b2_process_fixture_generator.py'],
    ['A', 'v25/tests/test_b2_contract.py']]
WIP2_COMMIT = 'b7641a4b7d902e3fb5b6814ee4ea8ee9e625e2fc'
WIP3_COMMIT = '637ed15eea19ac23010cef628b2dae63783824a6'
WIP2_SEGMENT = [('100644', '100644', 'M', 'v25/tests/test_b2_contract.py')]
WIP3_SEGMENT = [('100644', '100644', 'M', 'v25/tests/test_b2_contract.py')]
HEAD_DIFF = [('100644', '100644', 'M', 'v25/tests/test_b2_contract.py')]
MANIFEST = 'v25/gate/b2_identity_manifest.json'
PROFILE = 'v25/gate/b2_build_profile.json'
FIXTURE_GENERATOR = 'v25/tests/fixtures/b2_process_fixture_generator.py'
FIXTURE_BEHAVIOR_IDS = ['stdout_valid_65536', 'stdout_valid_65537', 'stderr_valid_16384',
    'stderr_valid_16385', 'abnormal_exit_v2_success', 'stdin_not_read_exit0',
    'stdin_not_read_hold', 'dual_output_backpressure', 'closed_outputs_leader_alive',
    'leader_exit_descendant_hold', 'descendant_hold_both_pipes', 'env_secret_probe', 'fd_probe']
FIXTURE_PAYLOAD_IDS = {'stdout_valid_65536', 'stdout_valid_65537', 'stderr_valid_16384',
    'stderr_valid_16385', 'abnormal_exit_v2_success', 'stdin_not_read_exit0',
    'dual_output_backpressure'}
PLAN = 'docs/plans/v25-m1-b2-wire-process-plan-2026-11-25.md'
S_PATH = 'docs/reviews/v25-m1-b1-acceptance-contract-supersede-2026-11-24.md'
D_PATH = 'docs/plans/v25-m1-resource-efficient-test-design-2026-11-24.md'
S_SHA256 = '6054ec3d732868b208a62d43346f459b1d52232ff1d1ec621ddd4bd3497476c8'
D_SHA256 = '64be40c308dd4cd0b48bf694712212cf8eb42b3ac33de6118519facf5e23b8e5'
LOCK_SHA256 = '4fb7b1467879ab44c3ad32a5a67e9de61e9e92f09d3fb013e7b1c6fff496cd8f'
CACHE_HOME_REL = 'prompt-exports/v25-m1-a2-20261109-01/candidate-01/cargo-home'
A2_BUILD = 'prompt-exports/v25-m1-a2-20261109-01/candidate-01/build-identity.json'
A2_TOOLS = 'prompt-exports/v25-m1-a2-20261109-01/candidate-01/tools.json'
A2_TOOLS_RESOLVED = 'prompt-exports/v25-m1-a2-20261109-01/candidate-01/tools-resolved.json'
PROBE = 'prompt-exports/v25-b2-e1-spawn-creation-0a9f5f54-bc9e-4c32-a2a7-be6df0b43c0d/probe-receipt.json'
DRAFT_ROOT = 'prompt-exports/v25-m1-b2-source-draft-20261111-01'
TOOLBIN = Path('/Users/wxl/.rustup/toolchains/1.96.0-aarch64-apple-darwin/bin')
L2_SEEDS = (0, 25)
EXPECTED_V24 = [f'v24/host/{name}.py' for name in (
    '__init__', 'canonical', 'line_json', 'process_io', 'tool_results')]
REFERENCE_SOURCES = [f'v24/host/{name}.py' for name in (
    '__init__', 'canonical', 'tool_results', 'line_json', 'process_io')]
V1_SOURCES = ['v24/b0/golden_cases.py', 'v24/s13/test_line_json.py',
    'v24/b0/golden/frames_v1.json']
MIB = 1024 ** 2
GIB = 1024 ** 3
BUDGETS = dict(unit_policy='binary', global_free_floor_bytes=4 * GIB,
    l0_family_seconds_exclusive=10, l0_scratch_bytes_exclusive=100 * MIB,
    l1_seconds_exclusive=600, l1_scratch_bytes_exclusive=2 * GIB,
    l2_seconds_inclusive=1800, l2_evidence_bytes_inclusive=512 * MIB,
    l3_seconds_inclusive=3600, l3_fixture_rss_bytes_inclusive=GIB,
    protocol_frame_bytes_inclusive=16 * MIB, protocol_total_bytes_inclusive=512 * MIB,
    first_error_bytes_inclusive=MIB)
PIN_LOG = {}
COMMAND_LOG = []


class Incomplete(ContractError):
    pass


class EvidenceFailure(Incomplete):
    pass


class ParentInterrupted(Incomplete):
    pass


def file_record(path):
    path = Path(path)
    require(not path.is_symlink() and path.is_file(), 'b2_pin_not_regular')
    before = path.stat()
    raw = path.read_bytes()
    after = path.stat()
    require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) ==
        (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns), 'b2_pin_stat_drift')
    return dict(path=str(path), size=len(raw), sha256=sha256(raw), mode=after.st_mode & 0o7777)


def pinned(row):
    require(type(row) is dict and row.get('accepted', True) is True, 'b2_input_not_accepted')
    relative = Path(row['path'])
    require(not relative.is_absolute() and '..' not in relative.parts, 'b2_unsafe_input_path')
    path = ROOT / relative
    current = file_record(path)
    require(current['size'] == row['size'] and current['sha256'] == row['sha256'],
        'b2_private_input_drift:' + relative.as_posix())
    previous = PIN_LOG.get(relative.as_posix())
    identity = {key: row[key] for key in ('path', 'size', 'sha256')}
    require(previous is None or all(previous[key] == row[key] for key in identity),
        'b2_pin_conflict')
    PIN_LOG[relative.as_posix()] = deepcopy(row)
    return row


def bind_current(relative, authority):
    row = file_record(ROOT / relative)
    row = dict(path=relative, size=row['size'], sha256=row['sha256'], binding_authority=authority)
    pinned(row)
    return row


def git_run(arguments, *, decode=True, root=None, env=None):
    result = subprocess.run(['/usr/bin/git', *arguments], cwd=root or ROOT, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    require(result.returncode == 0, 'b2_git_read_failed:' + arguments[0])
    return result.stdout.decode().strip() if decode else result.stdout


def tracked_rows(paths, authority):
    rows = []
    for path in paths:
        current = file_record(ROOT / path)
        blob = git_run(['rev-parse', f'{BASE_COMMIT}:{path}'])
        committed = git_run(['cat-file', 'blob', f'{BASE_COMMIT}:{path}'], decode=False)
        require(committed == (ROOT / path).read_bytes(), 'b2_tracked_external_worktree_drift:' + path)
        rows.append(dict(path=path, commit=BASE_COMMIT, blob=blob,
            size=current['size'], sha256=current['sha256'], authority=authority))
    return rows


def bind_authorities():
    for path in (PLAN, A2_BUILD, A2_TOOLS, A2_TOOLS_RESOLVED, PROBE):
        bind_current(path, 'B2 E1 authorization/build/probe input')
    for relative in ('draft/line_json.rs', 'draft/process_io.rs', 'draft/b1_binding.rs',
            'drivers/wire_driver.rs', 'drivers/process_driver.rs', 'UNBOUND.json',
            'DONE-WHEN.md', 'contract-cases-commands.json'):
        bind_current(DRAFT_ROOT + '/' + relative, '11-11 private method/case rebase source')
    for path, expected in ((S_PATH, S_SHA256), (D_PATH, D_SHA256)):
        raw = git_run(['cat-file', 'blob', f'{SIGNATURE_COMMIT}:{path}'], decode=False)
        require(sha256(raw) == expected, 'b2_signed_byte_drift')


def private_dir(path):
    path = Path(os.path.abspath(path))
    require(path.is_relative_to(ROOT / 'prompt-exports') and path.name.startswith('v25-b2-'),
        'b2_evidence_path')
    require(not path.exists() and not path.is_symlink() and path.parent.is_dir() and
        not any(item.is_symlink() for item in (path, *path.parents)), 'b2_evidence_fresh_path')
    require(free_bytes(path.parent) >= BUDGETS['global_free_floor_bytes'], 'b2_free_floor')
    flags = os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0) | getattr(os, 'O_NOFOLLOW', 0)
    parent_fd = os.open(path.parent, flags)
    try:
        os.mkdir(path.name, 0o700, dir_fd=parent_fd)
    finally:
        os.close(parent_fd)
    os.chmod(path, 0o700)
    for name in ('home', 'xdg', 'tmp', 'scratch'):
        (path / name).mkdir(mode=0o700)
    return path


def public_secret_scan(raw):
    # Local public-evidence scan. Deliberately do not import v24.host.journal:
    # the measured oracle closure is exactly five host files.
    patterns = (rb'postgres(?:ql)?://', rb'\bbearer\s+\S+',
        rb'\bauthorization\s*[:=]', rb'\b(?:api[_-]?key|password)\s*[:=]\s*\S+',
        rb'\bsk-[A-Za-z0-9_-]{8,}')
    if any(re.search(pattern, raw, re.I) for pattern in patterns):
        raise EvidenceFailure('b2_secret_in_evidence')


def private_write(path, raw):
    path = Path(path)
    require(not path.exists() and not any(item.is_symlink() for item in (path, *path.parents)),
        'b2_evidence_write_path')
    public_secret_scan(raw)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0)
    try:
        fd = os.open(path, flags, 0o600)
        with os.fdopen(fd, 'wb') as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError as error:
        raise EvidenceFailure('b2_evidence_write_failed') from error
    return dict(path=str(path), size=len(raw), sha256=sha256(raw))


def write_json(path, value):
    return private_write(path, canonical(value) + b'\n')


def finalize(path, record, *, acceptance=False):
    raw = canonical(record) + b'\n'
    require(raw.endswith(b'\n') and raw.count(b'\n') == 1, 'b2_receipt_single_line')
    typed_equal(strict_json(raw), record)
    require(record.get('b2_acceptance') is False or acceptance, 'b2_e1_acceptance_forbidden')
    temporary = path.with_name('.' + path.name + '.tmp.' + str(os.getpid()))
    try:
        reference = private_write(temporary, raw)
        require(temporary.read_bytes() == raw and not path.exists(), 'b2_receipt_writeback')
        try:
            os.link(temporary, path, follow_symlinks=False)
            temporary.unlink()
        except OSError as error:
            raise EvidenceFailure('b2_receipt_link_failed') from error
    finally:
        if temporary.exists():
            temporary.unlink()
    require(path.read_bytes() == raw, 'b2_receipt_final_readback')
    typed_equal(strict_json(path.read_bytes()), record)
    return dict(path=str(path), size=reference['size'], sha256=reference['sha256'])


def free_bytes(path):
    state = os.statvfs(path)
    return state.f_frsize * state.f_bavail


def normalize_evidence_modes(root):
    for path in Path(root).rglob('*'):
        require(not path.is_symlink(), 'b2_evidence_symlink')
        if path.is_dir():
            path.chmod(0o700)
        elif path.is_file():
            path.chmod(0o700 if os.access(path, os.X_OK) else 0o600)
    Path(root).chmod(0o700)


def tree_usage(path):
    logical = allocated = files = 0
    if not Path(path).exists():
        return dict(files=0, logical_bytes=0, allocated_bytes=0)
    for item in Path(path).rglob('*'):
        if item.is_file():
            state = item.stat()
            logical += state.st_size
            allocated += state.st_blocks * 512
            files += 1
    return dict(files=files, logical_bytes=logical, allocated_bytes=allocated)


def prune_target_to_driver(target, driver):
    before = tree_usage(target)
    require(driver.is_relative_to(target) and driver.is_file() and not driver.is_symlink(),
        'b2_prune_driver')
    for path in target.rglob('*'):
        if path.is_file() or path.is_symlink():
            require(not path.is_symlink(), 'b2_target_symlink')
            if path != driver:
                path.unlink()
    for path in sorted((path for path in target.rglob('*') if path.is_dir()),
            key=lambda path: len(path.parts), reverse=True):
        if path != driver.parent and path not in driver.parents:
            path.rmdir()
        else:
            path.chmod(0o700)
    driver.chmod(0o700)
    target.chmod(0o700)
    after = tree_usage(target)
    require(after['files'] == 1, 'b2_target_prune_membership')
    return before, after


def group_gone(pgid):
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return True
    except OSError:
        return False
    return False


def run_command(label, argv, env, *, cwd=ROOT, timeout, sandbox=True, output_limit=MIB, pass_fds=()):
    """Bounded incremental drain; no unbounded communicate() at any cleanup edge."""
    guarded = (['/usr/bin/sandbox-exec', '-p', '(version 1)\n(allow default)\n(deny network*)',
        *map(str, argv)] if sandbox else list(map(str, argv)))
    started = time.monotonic()
    deadline = started + timeout
    require(timeout > 0 and free_bytes(cwd) >= BUDGETS['global_free_floor_bytes'], 'b2_parent_command_budget')
    process = subprocess.Popen(guarded, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True, pass_fds=tuple(pass_fds))
    for stream in (process.stdout, process.stderr):
        os.set_blocking(stream.fileno(), False)
    selector = selectors.DefaultSelector()
    for stream, name in ((process.stdout, 'stdout'), (process.stderr, 'stderr')):
        selector.register(stream, selectors.EVENT_READ, name)
    buffers = {'stdout': bytearray(), 'stderr': bytearray()}
    streams = {'stdout': process.stdout, 'stderr': process.stderr}
    signals = []
    signal_errors = []
    residual_killed = False
    timed_out = limited = interrupted = cleanup_expired = False
    interrupted_error = None

    def send(sig):
        try:
            os.killpg(process.pid, sig)
            signals.append(sig.name)
        except ProcessLookupError:
            pass
        except PermissionError:
            signal_errors.append(sig.name + ':EPERM')

    def drain(until):
        nonlocal limited, cleanup_expired
        while selector.get_map():
            remaining = until - time.monotonic()
            if remaining <= 0:
                return False
            events = selector.select(min(remaining, 0.1))
            for key, _ in events:
                name = key.fileobj if isinstance(key.fileobj, str) else key.data
                try:
                    block = os.read(streams[name].fileno(), 65536)
                except BlockingIOError:
                    continue
                except OSError:
                    block = b''
                if not block:
                    selector.unregister(streams[name])
                    streams[name].close()
                    continue
                room = output_limit + 1 - len(buffers[name])
                buffers[name].extend(block[:max(0, room)])
                if len(buffers[name]) > output_limit:
                    limited = True
                    return False
            if process.poll() is not None and not events:
                # Continue only to actual EOF; an exited leader is not pipe EOF.
                continue
        return True

    try:
        while selector.get_map() and not limited:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                break
            events = selector.select(min(remaining, 0.1))
            for key, _ in events:
                name = key.data
                try:
                    block = os.read(streams[name].fileno(), 65536)
                except BlockingIOError:
                    continue
                except OSError:
                    block = b''
                if not block:
                    selector.unregister(streams[name])
                    streams[name].close()
                    continue
                room = output_limit + 1 - len(buffers[name])
                buffers[name].extend(block[:max(0, room)])
                if len(buffers[name]) > output_limit:
                    limited = True
                    break
        if timed_out or limited:
            send(signal.SIGTERM)
            if not drain(time.monotonic() + 2):
                send(signal.SIGKILL)
                cleanup_expired |= not drain(time.monotonic() + 3)
    except BaseException as error:
        interrupted = True
        interrupted_error = error
        send(signal.SIGTERM)
        if not drain(time.monotonic() + 2):
            send(signal.SIGKILL)
            cleanup_expired |= not drain(time.monotonic() + 3)
    finally:
        selector.close()
        for stream in streams.values():
            if not stream.closed:
                stream.close()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            send(signal.SIGKILL)
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                cleanup_expired = True
        residual_killed = (not timed_out and not limited and not interrupted and
            process.poll() is not None and not group_gone(process.pid))
        if residual_killed:
            send(signal.SIGKILL)
        group_deadline = time.monotonic() + 2
        while not group_gone(process.pid) and time.monotonic() < group_deadline:
            time.sleep(0.01)
        gone = group_gone(process.pid)
        cleanup_expired |= not gone or process.poll() is None
    record = dict(label=label, argv=list(map(str, argv)), guarded_argv=guarded,
        cwd=str(cwd), pid=process.pid, pgid=process.pid, exit=process.returncode,
        signal=-process.returncode if process.returncode < 0 else None,
        parent_timed_out=timed_out, output_limited=limited, parent_interrupted=interrupted,
        duration_s=time.monotonic() - started,
        stdout=dict(size=len(buffers['stdout']), sha256=sha256(bytes(buffers['stdout']))),
        stderr=dict(size=len(buffers['stderr']), sha256=sha256(bytes(buffers['stderr']))),
        signals=signals, signal_errors=signal_errors, residual_killed=residual_killed,
        leader_reaped=process.poll() is not None, group_gone=gone,
        cleanup_deadline_expired=cleanup_expired,
        network_denial='sandbox-exec deny network*' if sandbox else 'not_requested')
    if timed_out or limited or interrupted or process.returncode != 0 or cleanup_expired:
        for name in ('stdout', 'stderr'):
            record[name + '_prefix'] = bytes(buffers[name][:4096]).decode('utf-8', errors='replace')
    COMMAND_LOG.append(record)
    if interrupted:
        raise ParentInterrupted('b2_parent_interrupted:' + label) from interrupted_error
    return record, bytes(buffers['stdout']), bytes(buffers['stderr'])


def require_command(record, reason):
    require(record['exit'] == 0 and not record['parent_timed_out'] and
        not record['output_limited'] and record['leader_reaped'] and
        record['group_gone'] and not record['cleanup_deadline_expired'] and
        not record.get('residual_killed', False), reason + ':' + record['label'])


def child_env(evidence, *, seed=0, cargo=None):
    env = dict(PATH=str(TOOLBIN) + ':/usr/bin:/bin:/usr/sbin:/sbin',
        HOME=str(evidence / 'home'), XDG_CONFIG_HOME=str(evidence / 'xdg'),
        XDG_CACHE_HOME=str(evidence / 'xdg'), TMPDIR=str(evidence / 'tmp'),
        PYTHONDONTWRITEBYTECODE='1', PYTHONPYCACHEPREFIX=str(evidence / 'xdg/pycache'),
        PYTHONHASHSEED=str(seed), PYTHONINTMAXSTRDIGITS='4300',
        UV_NO_ENV_FILE='1', UV_OFFLINE='1', UV_NO_SYNC='1', LC_ALL='C', LANG='C',
        RUSTUP_AUTO_INSTALL='0', RUSTUP_TOOLCHAIN='1.96.0', V24_UI_MODE='fake')
    if cargo is not None:
        env.update(CARGO_HOME=str(cargo['home']), CARGO_TARGET_DIR=str(cargo['target']),
            CARGO_BUILD_JOBS='1', CARGO_NET_OFFLINE='true', CARGO_INCREMENTAL='0',
            RUSTC=str(TOOLBIN / 'rustc'), RUSTDOC=str(TOOLBIN / 'rustdoc'), CC='/usr/bin/cc')
    return env


def v25_files(exclude_parts, exclude_names):
    result = set()
    for path in (ROOT / 'v25').rglob('*'):
        relative = path.relative_to(ROOT)
        if set(relative.parts) & set(exclude_parts) or path.name in exclude_names:
            continue
        require(not path.is_symlink(), 'b2_v25_symlink')
        if path.is_file():
            result.add(relative.as_posix())
    return result


def static_reference_closure():
    seen = set()
    pending = ['v24/host/line_json.py', 'v24/host/process_io.py']
    while pending:
        path = pending.pop()
        if path in seen:
            continue
        seen.add(path)
        tree = ast.parse((ROOT / path).read_bytes(), filename=path)
        package = path.rsplit('/', 1)[0]
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom) or node.level != 1:
                continue
            if node.module:
                candidates = [package + '/' + node.module + '.py']
            else:
                candidates = [package + '/' + alias.name + '.py' for alias in node.names]
            for candidate in candidates:
                if (ROOT / candidate).is_file():
                    pending.append(candidate)
    # Importing either entry initializes the package itself.
    seen.add('v24/host/__init__.py')
    return sorted(seen)


def fixed_reservation():
    values = []
    for path, name in (('v24/b0/golden_cases.py', 'FIXED_RESERVATION'),
            ('v24/s13/test_line_json.py', 'V1_RESERVATION')):
        tree = ast.parse((ROOT / path).read_bytes(), filename=path)
        assigned = [node.value for node in ast.walk(tree) if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == name for target in node.targets)]
        require(len(assigned) == 1 and isinstance(assigned[0], ast.Constant) and
            type(assigned[0].value) is str, 'b2_v1_reservation_source')
        values.append(assigned[0].value)
        if name == 'FIXED_RESERVATION':
            calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute) and node.func.attr == 'build_frame'
                and len(node.args) >= 2 and isinstance(node.args[1], ast.Name)
                and node.args[1].id == name]
            require(bool(calls), 'b2_v1_reservation_not_original_input')
    require(values[0] == values[1], 'b2_v1_reservation_source_divergence')
    return values[0]


def py_spec(value):
    raw = json.dumps(value, ensure_ascii=True, separators=(',', ':'), allow_nan=False).encode()
    return dict(kind='python_bytes', raw_hex=raw.hex(),
        int_max_str_digits=4300, max_container_depth=9997)


def build_request(case_id, version, operation, reservation, args, tool=None, present=False):
    spec = dict(operation=operation, reservation=py_spec(reservation), args=py_spec(args))
    if present:
        spec['tool'] = py_spec(tool)
    return dict(case_id=case_id, op=f'wire.v{version}.build', input=spec)


def classify_request(case_id, version, raw_hex, exit_code, operation='invoke'):
    spec = dict(raw_hex=raw_hex, exit_code=exit_code)
    if version == 1:
        spec.update(int_max_str_digits=4300, max_container_depth=9997)
    else:
        spec['operation'] = operation
    return dict(case_id=case_id, op=f'wire.v{version}.classify', input=spec)


METHOD_REBASE = [
    dict(old='build_request', current='build_v1/build_v2',
        difference='split protocol entry; explicit null tool is present; both enforce full-frame 1MiB',
        authority='plan §3.2; v24 build_frame/build_frame_v2'),
    dict(old='legacy_lines/python_whitespace', current='legacy_lines/python_whitespace',
        difference='retain CPython separators; U+001F strips but does not split', authority='v24 _frames/CPython splitlines'),
    dict(old='inner_python_string', current='inner_python_string',
        difference='retain UTF32BE transport BOM to preserve lone surrogates', authority='B1 canonical.py + v24 json.loads'),
    dict(old='parse_v1', current='classify_v1',
        difference='abnormal exit precedes parsing; success/known_error decoded flat-projection capable', authority='v24 run/_frames/_success_frame/_error_frame'),
    dict(old='parse_v2 + V2ErrorValidator trait', current='classify_v2 + internal validate_v2_error',
        difference='replace UNBOUND trait with released schema::Value::from_python + tool_results::assert_error',
        authority='B1 released methods; v24 _classify_v2'),
    dict(old='classify(ProcessFacts)', current='interpret_attempt(ProcessCompletion)',
        difference='execution reason precedence; DispatchOutcome KnownNotSent/SendUncertain/Responded',
        authority='plan §3.2/§3.3; types.rs'),
    dict(old='ProcessSpec::validate', current='OwnedProcessSpec + validate',
        difference='absolute executable/cwd, caps, 5s cleanup, owned excluded_fds', authority='plan §3.3'),
    dict(old='FdBoundary/UNBOUND refusal', current='OwnedFd + narrow pre_exec close',
        difference='registered descriptors held through spawn; production path re-probed, no CLOEXEC_DEFAULT assumption',
        authority='E1 pre_exec probe + plan §3.3 FD/secret'),
    dict(old='ExecutionOwner tokio::spawn JoinHandle', current='dedicated OS thread + oneshot waiter + spawn_blocking D supervision',
        difference='caller drop/runtime shutdown cannot abandon supervisor; raw-pipe PID/PGID registration and D kill bound pre-exec stalls', authority='final three-scene E1 creation probe + plan §3.3'),
    dict(old='synchronous command.spawn before child identity', current='spawn_blocking + raw-pipe pre_exec registration',
        difference='pre_exec setpgid/verify/write/deadline-check; no COW atomic registration and no late exec', authority=PROBE),
    dict(old='poll child.wait throughout execute', current='waitid WNOWAIT observation + post-signal Tokio reap',
        difference='WNOWAIT observation, bounded registration drain, coordinated pre-reap interrupt kills; normal zombie reap precedes final ESRCH; no stale PGID kill', authority='plan §3.3 PGID ownership + production process smoke'),
    dict(old='Output::poll_one', current='Output::poll_one',
        difference='retain cap+1 and bounded discard-to-real-EOF during cleanup', authority='plan §3.3 +1 byte/EOF'),
    dict(old='wire_driver/process_driver', current='ignored b2_contract_stream',
        difference='V25_B2 request/response files; flat lossless v1 projection; no private draft imports',
        authority='plan §3.4/§3.5'),
]

UNBOUND_DISPOSITION = [
    dict(id='B1-REBASE', disposition='REBOUND_E1', detail='released constructors/subtree/schema/assert_error; no draft adapter file'),
    dict(id='FD-SECURITY', disposition='MECHANISM_GO_E1_CONTROLS_E3', detail='OwnedFd plus raw-pipe pre_exec path probe; sentinel negative family remains E3'),
    dict(id='OWNER-C2', disposition='B2_MECHANISM_GO_E1', detail='dedicated supervisor thread; C2 permits/journal remain out of scope'),
    dict(id='BLOCKED-SPAWN', disposition='GO_E1', detail=PROBE),
    dict(id='LEGACY-PROFILE', disposition='FROZEN_E1', detail='int_max_str_digits=4300,max_container_depth=9997 from A2 profile'),
    dict(id='CLEANUP-PROFILE', disposition='FROZEN_E1', detail='independent cleanup C=5000ms'),
    dict(id='OS-GUARD-GUARDIAN', disposition='FRAMEWORK_E1_CONTROLS_E3', detail='bounded parent runner present; full fake-child suite not run in E1'),
    dict(id='RECEIPTS', disposition='SKELETON_E1', detail='canonical LF/O_EXCL receipts; C2 operation intents out of scope'),
    dict(id='RESOURCE-FAULTS', disposition='MAPPED_E1_CONTROLS_E3', detail='ResourceFailure/CleanupUnverified mappings; reached-site native controls later'),
    dict(id='EARLY-INVARIANTS', disposition='MECHANISM_GO_E1_CONTROLS_E3', detail='fail-closed spawn/pipe/supervisor states; panic fault suite later'),
]


def expand_profile():
    reservation = fixed_reservation()
    vectors = {}
    top = []
    nested = []
    for version, filename in ((1, 'v1.json'), (2, 'v2.json')):
        relative = 'v25/vectors/v5/wire/' + filename
        document = strict_json((ROOT / relative).read_bytes())
        vectors[relative] = file_record(ROOT / relative)
        for index, case in enumerate(document['cases']):
            pointer = f'cases[{index}]'
            original_id = case['id']
            case_id = original_id if original_id.startswith(('wire.v2.', 'process.')) else f'v{version}.{original_id}'
            base = dict(case_id=case_id, original_id=original_id,
                source=dict(path=relative, pointer=pointer, original_source=case.get('source')),
                family=f'WIRE-V{version}', execution=True)
            request = expected = None
            members = []
            if version == 1 and case['domain'] == 'line_json_v1_request':
                semantic = case['semantic']
                request = build_request(case_id, 1, semantic['operation'], reservation, semantic['args'])
                expected = dict(frame_hex=case['expected_hex'], length=case['expected_length'],
                    sha256=case['expected_sha256'])
                base['role'] = 'build'
            elif version == 1:
                exit_code = case['semantic'].get('returncode', 0)
                request = classify_request(case_id, 1, case['expected_hex'], exit_code)
                if case['domain'] == 'plugin_v1_stdout':
                    classification = 'known_error' if case['semantic']['exit_class'] == 'failure' else 'success'
                    expected = dict(classification=classification,
                        decoded_python=case['semantic']['result'])
                else:
                    observed = case['semantic']['classification']
                    expected = dict(classification='success' if observed == 'accepted' else observed)
                base['role'] = 'classify'
            elif case.get('domain') == 'line_json_v2_request':
                data = case['input']
                request = build_request(case_id, 2, data['operation'], data['reservation'], data['args'],
                    data.get('tool'), 'tool' in data)
                expected = dict(frame_hex=case['expected_hex'], length=case['expected_length'],
                    sha256=case['expected_sha256'])
                base['role'] = 'build'
            elif case.get('domain') == 'line_json_v2_response':
                data = case['input']
                request = classify_request(case_id, 2, case['expected_hex'], data['exit_code'], data['operation'])
                expected = dict(classification=case['classification'])
                base['role'] = 'classify'
            elif original_id in ('frame.response.whitespace_corpus', 'frame.response.invalid_corpus'):
                base['execution'] = False
                base['role'] = 'nested_table'
                for child_index, child in enumerate(case['input']):
                    child_id = f'{case_id}.{child["id"]}'
                    child_request = classify_request(child_id, 2, child['hex'], child['exit_code'], child['operation'])
                    members.append(child_id)
                    nested.append(dict(case_id=child_id, original_id=child['id'], parent_id=case_id,
                        source=dict(path=relative, pointer=f'{pointer}.input[{child_index}]',
                            original_source=case.get('source')),
                        family='WIRE-V2', role='classify', execution=True,
                        request=child_request, expected=dict(classification=child['classification'])))
                base['execution_member_ids'] = members
            elif original_id == 'frame.process.unknown_outcomes':
                base['execution'] = False
                base['role'] = 'nested_process_table'
                base['family'] = 'PROCESS-DEADLINE'
                for child_index, outcome in enumerate(case['input']['outcomes']):
                    child_id = f'{case_id}.{outcome}'
                    members.append(child_id)
                    nested.append(dict(case_id=child_id, original_id=outcome, parent_id=case_id,
                        source=dict(path=relative, pointer=f'{pointer}.input.outcomes[{child_index}]',
                            original_source=case.get('source')),
                        family='PROCESS-GROUP' if outcome == 'abnormal_exit' else 'PROCESS-DEADLINE',
                        role='process_witness', execution=True, request=None,
                        expected=dict(classification='unknown', reason=outcome)))
                for child_index, child in enumerate(case['input']['preflight']):
                    child_id = f'{case_id}.preflight.{child["id"]}'
                    data = child['input']
                    child_request = build_request(child_id, 2, data['operation'], data['reservation'],
                        data['args'], data.get('tool'), 'tool' in data)
                    members.append(child_id)
                    nested.append(dict(case_id=child_id, original_id=child['id'], parent_id=case_id,
                        source=dict(path=relative, pointer=f'{pointer}.input.preflight[{child_index}]',
                            original_source=case.get('source')),
                        family='WIRE-V2', role='zero_spawn_preflight', execution=True,
                        request=child_request, expected=dict(classification=child['expected'])))
                base['execution_member_ids'] = members
            elif original_id.startswith('wire.v2.'):
                exits = {'wire.v2.known_error': 3, 'wire.v2.exit_mismatch': 3,
                    'wire.v2.unknown_with_content': 3}
                request = classify_request(case_id, 2, case['input'], exits.get(original_id, 0), 'invoke')
                expected = deepcopy(case['expected'])
                base['role'] = 'synthetic_classify'
                base['synthetic_role'] = dict(operation='invoke', exit_code=request['input']['exit_code'])
            else:
                raise ContractError('b2_unknown_v2_case:' + original_id)
            base['request'] = request
            base['expected'] = expected
            top.append(base)
    relative = 'v25/vectors/v5/wire/process.json'
    document = strict_json((ROOT / relative).read_bytes())
    vectors[relative] = file_record(ROOT / relative)
    for index, case in enumerate(document['cases']):
        family = 'PROCESS-LIMITS' if case['id'].startswith('process.stdout') else 'PROCESS-DEADLINE'
        top.append(dict(case_id=case['id'], original_id=case['id'],
            source=dict(path=relative, pointer=f'cases[{index}]', original_source=case.get('source')),
            family=family, role='process_witness', execution=True, request=None,
            expected=deepcopy(case['expected'])))
    historical_document = strict_json((ROOT / DRAFT_ROOT / 'contract-cases-commands.json').read_bytes())
    require(historical_document['new_case_count'] == len(historical_document['new_cases']) == 163 and
        historical_document['original_top_count'] == len(historical_document['original_top_rows']) == 46 and
        historical_document['original_nested_count'] == len(historical_document['original_nested_rows']) == 64,
        'b2_historical_case_count')
    historical = [dict(case_id=row['id'], test_source=row['test_source'], contract=row['contract'],
        parameter=row['parameter'], disposition='historical_only',
        reason='E1 original-vector closure only; E2/E3 must rebind any promoted synthetic control')
        for row in historical_document['new_cases']]
    execution_count = sum(row['execution'] for row in top) + len(nested)
    require(len(top) == 46 and len(nested) == 64 and execution_count == 107,
        'b2_profile_member_count')
    synthetic = {row['case_id']: dict(operation=row['synthetic_role']['operation'],
        exit_code=row['synthetic_role']['exit_code'],
        expected_classification=row['expected']['classification'])
        for row in top if 'synthetic_role' in row}
    require(len(synthetic) == 9, 'b2_synthetic_role_count')
    return dict(format='v25-b2-build-profile-dev', v=1, stage='B2', development_only=True,
        b2_acceptance=False, source_vectors=vectors,
        reservation=dict(pointer='v24/b0/golden_cases.py:FIXED_RESERVATION',
            confirmation='v24/s13/test_line_json.py:V1_RESERVATION', value=reservation,
            not_derived_from_expected_bytes=True),
        legacy_profile=dict(int_max_str_digits=4300, max_container_depth=9997,
            authority='v25/gate/a2_python_profile.json'),
        cleanup_profile=dict(grace_ms=5000, independent_absolute_deadline=True),
        top_cases=top, nested_execution_members=nested,
        counts=dict(top_level=46, nested=64, execution_members=execution_count,
            historical_only=len(historical), synthetic_v2=9),
        wire_v2_synthetic_roles=synthetic,
        historical_case_rebase=historical,
        method_rebase=METHOD_REBASE, unbound_disposition=UNBOUND_DISPOSITION,
        native_selectors=dict(target='b2_native', mode='include_ignored',
            flags=['--include-ignored'], names=[
                'b2_wire_v1_splitlines_contract',
                'b2_wire_v1_legacy_domain',
                'b2_wire_v2_version_j_and_envelope',
                'b2_wire_v2_operation_result_shapes',
                'b2_process_validate_zero_spawn_bounds',
                'b2_process_stdout_stderr_boundaries',
                'b2_process_stdin_not_read_and_hold',
                'b2_process_deadline_closed_outputs_and_backpressure',
                'b2_process_group_descendant_and_leader_exit',
                'b2_process_env_and_fd_boundary',
                'b2_process_cancel_before_and_after',
                'b2_interpret_abnormal_exit_and_signal',
            ]),
        mutant_anchors={
            'b2_v1_require_terminal_lf': dict(
                source='crates/pump/src/line_json.rs',
                before='    let lines = legacy_lines(text);',
                after='    if !raw.ends_with(b"\\n") {\n        return Ok(reject("bad_frame"));\n    }\n    let lines = legacy_lines(text);',
                replacement_count=1, discriminant='v1.parser.missing_lf',
                positive_case_ids=['v1.parser.crlf', 'v1.stdout.python.prepare']),
            'b2_v2_allow_missing_lf': dict(
                source='crates/pump/src/line_json.rs',
                before='    if lf_count != 1 || !raw.ends_with(b"\\n") || text.starts_with(\'\\u{feff}\') {\n        return Ok(reject("bad_frame"));\n    }\n    let body = text[..text.len() - 1].trim_matches([\' \', \'\\t\', \'\\r\']);',
                after='    if text.starts_with(\'\\u{feff}\') {\n        return Ok(reject("bad_frame"));\n    }\n    let body = text.strip_suffix(\'\\n\').unwrap_or(text).trim_matches([\' \', \'\\t\', \'\\r\']);',
                replacement_count=1, discriminant='wire.v2.missing_lf',
                positive_case_ids=['wire.v2.valid', 'wire.v2.cr_whitespace']),
            'b2_stdout_limit_off_by_one': dict(
                source='crates/pump/src/process_io.rs',
                before='                    self.limited |= self.bytes.len() > self.cap;',
                after='                    self.limited |= self.bytes.len() >= self.cap;',
                replacement_count=1, discriminant='process.stdout.65536',
                positive_case_ids=['process.stdout.65537', 'process.stdin.not_read']),
        },
        fixture_generators=dict(path=FIXTURE_GENERATOR,
            behavior_ids=FIXTURE_BEHAVIOR_IDS,
            readiness='O_NOFOLLOW JSON+LF fsync; direct/descendant birth registration before business action',
            direct_reap_only=True))


def all_execution_cases(profile):
    rows = [row for row in profile['top_cases'] if row['execution']]
    rows.extend(profile['nested_execution_members'])
    require(len(rows) == profile['counts']['execution_members'], 'b2_execution_members')
    return rows


def load_profile():
    profile = expand_profile()
    actual = strict_json((ROOT / PROFILE).read_bytes())
    typed_equal(profile, actual)
    return actual


def write_manifest(document):
    path = ROOT / MANIFEST
    require(not path.is_symlink() and path.parent.is_dir(), 'b2_manifest_path')
    raw = (json.dumps(document, ensure_ascii=False, sort_keys=True, indent=2,
        allow_nan=False) + '\n').encode()
    temporary = path.with_name('.b2_identity_manifest.json.tmp.' + str(os.getpid()))
    try:
        private_write(temporary, raw)
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()
    return sha256(raw)


def generate_manifest(profile):
    exclude_parts = ['__pycache__', '.pgdata', '.venv', 'node_modules', 'prompt-exports', 'target']
    excludes = [dict(path='v25/README.md', reason='closeout prose'),
        dict(path=MANIFEST, reason='self digest only in receipts')]
    excluded = {row['path'] for row in excludes}
    include = []
    for path in sorted(v25_files(exclude_parts, [])):
        if path in excluded:
            continue
        row = file_record(ROOT / path)
        include.append(dict(path=path, size=row['size'], sha256=row['sha256']))
    b1 = strict_json((ROOT / 'v25/gate/b1_identity_manifest.json').read_bytes())
    retired = b1['retired']
    require(len(retired) == 47 and all(not (ROOT / row['path']).exists() for row in retired),
        'b2_retired_path_restored')
    tools = deepcopy(b1['toolchain'])
    require(len(tools) == 13, 'b2_toolchain_profile')
    for row in tools:
        current = file_record(row['path'])
        require(current['size'] == row['size'] and current['sha256'] == row['sha256'],
            'b2_toolchain_drift')
    lock = file_record(ROOT / 'v25/rust/Cargo.lock')
    require(lock['sha256'] == LOCK_SHA256, 'b2_cargo_lock_changed')
    references = tracked_rows(REFERENCE_SOURCES + V1_SOURCES, 'B2 static/oracle/original-input closure')
    kind, source_control, _ = source_control_audit()
    return dict(format='v25-b2-identity-manifest-dev', v=1, stage='B2', identity_variant='development',
        b2_acceptance=False,
        source_control=dict(source_control, reference_closure=references),
        signature=dict(S_path=S_PATH, S_sha256=S_SHA256, D_path=D_PATH, D_sha256=D_SHA256,
            signature_commit=SIGNATURE_COMMIT, signed_at='2026-11-24T15:38:33Z',
            authorization='B1 signed blobs; B2 authorization separately recorded'),
        b2_authorization=dict(plan=PIN_LOG[PLAN], stage='E2_FULL_L1', probe=PIN_LOG[PROBE],
            owner_approval='2026-11-26 E2 dev candidate and tracked fixture generator authorization',
            no_git_write=True, no_full_l1=False, no_controls=True),
        budgets=BUDGETS, include=include, exclude=excludes, retired_source='v25/gate/b1_identity_manifest.json',
        retired_count=47, exclude_parts=exclude_parts, exclude_names=[],
        private_inputs=sorted(PIN_LOG.values(), key=lambda row: row['path']),
        cargo_lock=dict(path='v25/rust/Cargo.lock', size=lock['size'], sha256=lock['sha256']),
        cache=dict(selection='preferred_A2', root=CACHE_HOME_REL, packages=125,
            package_cache_identity_required=True, allowed_nonsemantic_drift=['.global-cache']),
        toolchain=tools,
        roles=dict(profile=PROFILE, top_level=46, nested=64,
            execution_members=profile['counts']['execution_members'],
            reference_v24=EXPECTED_V24, historical_only=163),
        l2=dict(seeds=list(L2_SEEDS), ordered=True, subset_allowed=False,
            identity_check_count=4, lifecycle_receipt_required=True,
            final_receipt='v25-b2-l2-receipt'))


def name_status_rows(reference, *, root=None, env=None):
    return [line.split('\t') for line in git_run(
        ['diff', '--name-status', '--no-renames', *reference.split()],
        root=root, env=env).splitlines()]


def diff_tree_rows(ref_a, ref_b, *, root=None, env=None):
    """Per-segment raw rows as (old_mode, new_mode, status, path); blob shas
    are deliberately excluded (adjudication 3.2 compares status+path+mode)."""
    rows = []
    for line in git_run(['diff-tree', '--no-renames', '-r', '--raw', ref_a, ref_b],
            root=root, env=env).splitlines():
        if not line.startswith(':'):
            continue
        meta, _, path = line.partition('\t')
        old_mode, new_mode, _, _, status = meta.split(' ')
        rows.append((old_mode[1:], new_mode, status, path))
    return rows


def source_control_audit(*, root=None, env=None, branch=BRANCH, base=BASE_COMMIT,
        wip1=WIP1_COMMIT, wip2=WIP2_COMMIT, wip3=WIP3_COMMIT,
        wip1_paths=WIP1_PATHS, wip2_segment=WIP2_SEGMENT,
        wip3_segment=WIP3_SEGMENT, head_diff=HEAD_DIFF, clean_subtree='v25',
        manifest_rel=MANIFEST,
        signature=(SIGNATURE_COMMIT, S_PATH, S_SHA256, D_PATH, D_SHA256)):
    """Attempt the candidate-kind checks R1-R9 (plan 3.7.2 item 3; adjudication
    untitled-69DFC4 extends the chain to linear WIPs, currently four). Any
    failure selects the development kind, which records HEAD and dirty paths
    only. Root and constants are injectable for the C6 simulated drill; the
    defaults are the real pins."""
    work = Path(root) if root is not None else ROOT

    def git(*arguments, decode=True):
        return git_run(list(arguments), decode=decode, root=work, env=env)

    head = git('rev-parse', 'HEAD')
    failures = []
    if git('branch', '--show-current') != branch:
        failures.append('R1_branch')
    if git('rev-list', '--count', f'{base}..{head}') != '4' or \
            git('rev-list', '--merges', f'{base}..{head}'):
        failures.append('R2_four_linear_commits')
    if git('rev-list', '--reverse', f'{base}..{head}').splitlines() != \
            [wip1, wip2, wip3, head]:
        failures.append('R2_commit_order')
    for commit in (wip1, wip2, wip3, head):
        if len(git('rev-list', '--parents', '-n', '1', commit).split()) != 2:
            failures.append('R2_single_parent:' + commit[:8])
    if head in (base, wip1, wip2, wip3):
        failures.append('R3_head_beyond_priors')
    if name_status_rows(f'{base} {wip1}', root=work, env=env) != \
            [list(row) for row in wip1_paths]:
        failures.append('R4_wip1_paths')
    if diff_tree_rows(wip1, wip2, root=work, env=env) != \
            [tuple(row) for row in wip2_segment]:
        failures.append('R5_wip2_segment')
    if diff_tree_rows(wip2, wip3, root=work, env=env) != \
            [tuple(row) for row in wip3_segment]:
        failures.append('R5_wip3_segment')
    if diff_tree_rows(wip3, head, root=work, env=env) != \
            [tuple(row) for row in head_diff]:
        failures.append('R5_head_segment')
    segment_names = ({row[1] for row in wip1_paths} |
        {row[3] for row in wip2_segment} | {row[3] for row in wip3_segment} |
        {row[3] for row in head_diff})
    if segment_names != {row[1] for row in wip1_paths}:
        failures.append('R6_segment_union')
    if subprocess.run(['/usr/bin/git', 'diff', '--cached', '--exit-code'],
            cwd=work, env=env, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE).returncode != 0:
        failures.append('R7_index_empty')
    if git('diff', '--name-only', 'HEAD') or git('ls-files', '--others',
            '--exclude-standard', '--', clean_subtree) != manifest_rel:
        failures.append('R8_v25_clean')
    signature_commit, s_path, s_sha256, d_path, d_sha256 = signature
    for path, expected in ((s_path, s_sha256), (d_path, d_sha256)):
        if sha256(git('cat-file', 'blob', f'{signature_commit}:{path}',
                decode=False)) != expected:
            failures.append('R9_signature_blob:' + path)
    if failures:
        dirty = sorted(set(git('diff', '--name-only', 'HEAD').splitlines()) |
            set(git('ls-files', '--others', '--exclude-standard', '--',
                clean_subtree).splitlines()))
        return 'development', dict(kind='development', base_commit=base,
            branch=branch, commit=head, dirty_paths=dirty), failures
    return 'candidate', dict(kind='candidate', base_commit=base, branch=branch,
        commit=head, wip_commits=[wip1, wip2, wip3, head],
        wip1_paths=[list(row) for row in wip1_paths],
        wip2_segment=[list(row) for row in wip2_segment],
        wip3_segment=[list(row) for row in wip3_segment],
        head_diff=[list(row) for row in head_diff]), []

def require_candidate_block(block, current):
    """Adjudication 3.1: the candidate manifest block must carry exactly the
    audit record plus the reference_closure key - no other asymmetry passes,
    no missing key crashes, and filtering can never become a no-op (a block
    without reference_closure is rejected outright)."""
    extra = set(block) - set(current)
    require(extra == {'reference_closure'} and set(current) <= set(block) and
        all(block.get(key) == current[key] for key in current),
        'b2_candidate_state_drift')


def verify_source_control(manifest, *, root=None, env=None, base=BASE_COMMIT,
        branch=BRANCH, audit=None, closure_paths=None):
    """C4 hardening: the reference closure must be a non-empty row list whose
    paths match the expected closure exactly; per-row blob/byte drift keeps
    its own codes, independent of the candidate comparison."""
    work = Path(root) if root is not None else ROOT
    if closure_paths is None:
        closure_paths = REFERENCE_SOURCES + V1_SOURCES
    head = git_run(['rev-parse', 'HEAD'], root=work, env=env)
    block = manifest['source_control']
    require(block.get('kind') in ('development', 'candidate') and
        block.get('commit') == head and block.get('branch') == branch,
        'b2_head_or_branch_drift')
    kind, current, _ = (audit() if audit is not None else
        source_control_audit(root=work, env=env))
    if block['kind'] == 'candidate':
        require(kind == 'candidate', 'b2_candidate_state_drift')
        require_candidate_block(block, current)
    else:
        require(kind == 'development' and
            set(block.get('dirty_paths', [])) == set(current['dirty_paths']),
            'b2_dev_dirty_paths_drift')
    closure = block.get('reference_closure')
    require(type(closure) is list and closure and
        all(type(row) is dict for row in closure), 'b2_reference_closure_rows')
    require([row.get('path') for row in closure] == closure_paths,
        'b2_reference_closure_membership')
    for row in closure:
        require(git_run(['rev-parse', f'{base}:' + row['path']], root=work, env=env) ==
            row['blob'], 'b2_reference_blob_drift:' + row['path'])
        current_row = file_record(work / row['path'])
        require(current_row['size'] == row['size'] and
            current_row['sha256'] == row['sha256'],
            'b2_reference_byte_drift:' + row['path'])
    return True



def verify_manifest(manifest, profile):
    require(manifest['format'] == 'v25-b2-identity-manifest-dev' and
        manifest['b2_acceptance'] is False and manifest['budgets'] == BUDGETS,
        'b2_manifest_format')
    actual = v25_files(manifest['exclude_parts'], manifest['exclude_names'])
    included = [row['path'] for row in manifest['include']]
    excluded = {row['path'] for row in manifest['exclude']}
    require(included == sorted(included) and set(included) | excluded == actual and
        not set(included) & excluded, 'b2_manifest_unclassified_v25_file')
    for row in manifest['include']:
        current = file_record(ROOT / row['path'])
        require(current['size'] == row['size'] and current['sha256'] == row['sha256'],
            'b2_include_drift:' + row['path'])
    require(manifest['private_inputs'] == sorted(PIN_LOG.values(), key=lambda row: row['path']),
        'b2_actual_pin_closure_drift')
    for row in manifest['private_inputs']:
        pinned(row)
    for row in manifest['toolchain']:
        current = file_record(row['path'])
        require(current['size'] == row['size'] and current['sha256'] == row['sha256'],
            'b2_toolchain_drift')
    require(manifest['cargo_lock']['sha256'] == LOCK_SHA256 and
        file_record(ROOT / 'v25/rust/Cargo.lock')['sha256'] == LOCK_SHA256, 'b2_lock_drift')
    require(manifest['roles']['execution_members'] == profile['counts']['execution_members'],
        'b2_manifest_roles')
    b1 = strict_json((ROOT / manifest['retired_source']).read_bytes())
    require(len(b1['retired']) == 47 and all(not (ROOT / row['path']).exists()
        for row in b1['retired']), 'b2_retired_dependency')
    verify_source_control(manifest)
    identities = [*manifest['include'], *manifest['private_inputs'],
        *[dict(path=row['path'], size=row['size'], sha256=row['sha256']) for row in manifest['toolchain']]]
    identities.sort(key=lambda row: row['path'])
    return dict(manifest_sha256=sha256((ROOT / MANIFEST).read_bytes()),
        ordered_input_identities=identities, cargo_lock_digest=LOCK_SHA256)


def cache_snapshot(home, packages):
    inventory = cache_inventory(home, packages)
    require(not inventory['missing'], 'b2_cache_missing')
    rows = tree_identity(home)
    direct = [row for row in rows if '/' not in row['path']]
    return dict(inventory=inventory, rows=rows,
        summary=dict(files=len(rows), aggregate=sha256(canonical(rows)), direct_files=direct,
            package_cache=next((row for row in direct if row['path'] == '.package-cache'), None)))


def cache_after_equal(before, after):
    require(before['inventory'] == after['inventory'] and
        before['summary']['package_cache'] == after['summary']['package_cache'],
        'b2_cache_inventory_or_package_lock_drift')
    left = {row['path']: row for row in before['rows']}
    right = {row['path']: row for row in after['rows']}
    drift = sorted(path for path in set(left) | set(right) if left.get(path) != right.get(path))
    require(set(drift) <= {'.global-cache'}, 'b2_unapproved_cache_drift')
    return drift


def run_reference(request_path, response_path, evidence, timeout=60, script=None):
    python = next(row['path'] for row in strict_json((ROOT / MANIFEST).read_bytes())['toolchain']
        if row['name'] == 'python_provenance')
    script = script or ROOT / 'v25/harness/m1_b2_reference.py'
    record, stdout, stderr = run_command('b2-reference', [python, '-B',
        script, '--requests-file', request_path,
        '--responses-file', response_path], child_env(evidence), timeout=timeout)
    require_command(record, 'b2_reference_command')
    require(not stdout and not stderr, 'b2_reference_unexpected_output')
    return record


def read_responses(path, cases):
    expected = {case['request']['case_id']: case for case in cases}
    require(len(expected) == len(cases), 'b2_duplicate_case_selection')
    responses = {}
    with Path(path).open('rb') as stream:
        while True:
            line = stream.readline(BUDGETS['protocol_frame_bytes_inclusive'] + 1)
            if not line:
                break
            require(len(line) <= BUDGETS['protocol_frame_bytes_inclusive'] and line.endswith(b'\n'),
                'b2_response_frame')
            value = strict_json(line)
            require(line == canonical(value) + b'\n', 'b2_response_not_canonical')
            case_id = value.get('case_id')
            require(case_id in expected and case_id not in responses, 'b2_response_membership')
            validate_response(expected[case_id]['request'], value)
            responses[case_id] = value
    require(responses.keys() == expected.keys(), 'b2_missing_response')
    return responses


def validate_response(request, response):
    require(type(response) is dict and response.get('case_id') == request['case_id'] and
        type(response.get('ok')) is bool, 'b2_response_envelope')
    if response['ok']:
        require(set(response) == {'case_id', 'ok', 'data'}, 'b2_success_envelope')
        data = response['data']
        expected = {
            'wire.v1.build': {'frame_hex', 'length', 'sha256'},
            'wire.v2.build': {'frame_hex', 'length', 'sha256'},
            'wire.v1.classify': {'classification', 'decoded'},
            'wire.v2.classify': {'classification', 'decoded_j_hex'},
            'reference.closure': {'v24_modules', 'v24_reads'},
            'process.run': {'class', 'reason', 'wall_ms', 'facts'},
            'process.common': {'class', 'reason', 'wall_ms', 'facts'},
            'wire.v1.interpret': {'outcome', 'classification', 'reason'},
            'wire.v2.interpret': {'outcome', 'classification', 'reason'},
        }
        require(request['op'] in expected and type(data) is dict and set(data) == expected[request['op']],
            'b2_success_data_fields')
    else:
        require(set(response) == {'case_id', 'ok', 'failure'}, 'b2_failure_envelope')
        failure = response['failure']
        require(type(failure) is dict and set(failure) == {'class', 'reason', 'stage', 'path_points', 'rule'},
            'b2_failure_fields')
        require(type(failure['class']) is str and type(failure['stage']) is str and
            (failure['reason'] is None or type(failure['reason']) is str), 'b2_failure_types')


def tagged_key_identity(projection):
    """Normalize flat tagged objects by key identity, never array order."""
    nodes = projection['nodes']
    normalized = [None] * len(nodes)
    for index in range(len(nodes) - 1, -1, -1):
        node = nodes[index]
        kind = node['t']
        if kind == 'object':
            members = [(tuple(member['key_points']), normalized[member['value']])
                for member in node['members']]
            members.sort(key=lambda member: member[0])
            normalized[index] = (kind, tuple(members))
        elif kind == 'array':
            normalized[index] = (kind, tuple(normalized[child] for child in node['items']))
        else:
            normalized[index] = (kind, tuple(sorted((key, value) for key, value in node.items() if key != 't')))
    return normalized[projection['root']]


def check_expected(case, response):
    expected = case['expected']
    request = case['request']
    require(response['ok'], 'b2_case_failed:' + case['case_id'])
    data = response['data']
    if request['op'].endswith('.build'):
        require(data == expected, 'b2_original_build_mismatch:' + case['case_id'])
    elif request['op'].endswith('.classify'):
        require(data['classification'] == expected['classification'],
            'b2_original_classification_mismatch:' + case['case_id'])
        if 'decoded_python' in expected:
            # Compare the lossless tagged projection with original semantics.
            from v25.harness.m1_b2_reference import tagged
            typed_equal(tagged_key_identity(data['decoded']),
                tagged_key_identity(tagged(expected['decoded_python'])))
        if 'decoded' in expected and request['op'] == 'wire.v2.classify':
            if expected['decoded'] is None:
                require(data['decoded_j_hex'] is None, 'b2_synthetic_unexpected_decoded')
            else:
                require(data['decoded_j_hex'] == canonical(expected['decoded']).hex(),
                    'b2_synthetic_decoded_mismatch')


def generate_process_fixtures(evidence):
    python = next(row['path'] for row in strict_json((ROOT / MANIFEST).read_bytes())['toolchain']
        if row['name'] == 'python_provenance')
    output = evidence / 'fixture'
    command, stdout, stderr = run_command('b2-fixture-generate', [python, '-B',
        ROOT / FIXTURE_GENERATOR, '--output-dir', output], child_env(evidence),
        cwd=evidence / 'scratch', timeout=30)
    require_command(command, 'b2_fixture_generate')
    behavior_path = output / 'behavior-manifest.json'
    behavior = strict_json(behavior_path.read_bytes())
    require(behavior['format'] == 'v25-b2-process-fixture-behaviors' and
        behavior['behavior_ids'] == FIXTURE_BEHAVIOR_IDS and
        behavior['readiness']['sleep_used'] is False and
        behavior['birth_ownership']['direct_reap_only'] is True and
        behavior['birth_ownership']['non_direct_wait_claimed'] is False,
        'b2_fixture_behavior_contract')
    generator = file_record(ROOT / FIXTURE_GENERATOR)
    require(behavior['generator_sha256'] == generator['sha256'], 'b2_fixture_generator_drift')
    script = file_record(behavior['script']['path'])
    require(script['size'] == behavior['script']['size'] and
        script['sha256'] == behavior['script']['sha256'], 'b2_fixture_script_drift')
    payloads = {}
    for behavior_id, expected in behavior['payloads'].items():
        current = file_record(expected['path'])
        require(current['size'] == expected['size'] and current['sha256'] == expected['sha256'],
            'b2_fixture_payload_drift:' + behavior_id)
        payloads[behavior_id] = current
    require(payloads['stdout_valid_65536']['size'] == 65536 and
        payloads['stdout_valid_65537']['size'] == 65537, 'b2_fixture_payload_sizes')
    python_record = next(row for row in strict_json((ROOT / MANIFEST).read_bytes())['toolchain']
        if row['name'] == 'python_provenance')
    return dict(generator=generator, script=script,
        behavior_manifest=file_record(behavior_path), payloads=payloads,
        python_executable=dict(path=python_record['path'], size=python_record['size'],
            sha256=python_record['sha256']), command=command)


def prepare_build(evidence):
    started = time.monotonic()
    profile = load_profile()
    require(static_reference_closure() == EXPECTED_V24, 'b2_static_v24_closure')
    manifest_sha = write_manifest(generate_manifest(profile))
    manifest_snapshot = private_write(evidence / 'identity-manifest.json',
        (ROOT / MANIFEST).read_bytes())
    manifest = strict_json((ROOT / MANIFEST).read_bytes())
    identity_before = verify_manifest(manifest, profile)
    require(identity_before['manifest_sha256'] == manifest_sha, 'b2_manifest_writeback')
    rebase = write_json(evidence / 'rebase-reconciliation.json', dict(
        format='v25-b2-e1-rebase-reconciliation', method_rebase=profile['method_rebase'],
        unbound_disposition=profile['unbound_disposition'],
        historical_case_rebase=profile['historical_case_rebase'],
        source_identities=[PIN_LOG[path] for path in sorted(PIN_LOG) if path.startswith(DRAFT_ROOT)]))
    # Measure runtime imports/reads and run exactly the nine role-binding oracle
    # cases. This is profile validation, not full L1.
    synthetic_cases = [row for row in all_execution_cases(profile)
        if row['case_id'].startswith('wire.v2.')]
    closure_case = dict(case_id='reference.closure', request=dict(case_id='reference.closure',
        op='reference.closure', input={}), expected=None)
    oracle_cases = [closure_case, *synthetic_cases]
    oracle_request = evidence / 'scratch/profile-oracle.requests.jsonl'
    oracle_response = evidence / 'profile-oracle.responses.jsonl'
    private_write(oracle_request, b''.join(canonical(case['request']) + b'\n' for case in oracle_cases))
    oracle_command = run_reference(oracle_request, oracle_response, evidence)
    oracle = read_responses(oracle_response, oracle_cases)
    closure = oracle['reference.closure']['data']
    require(closure['v24_modules'] == EXPECTED_V24 and closure['v24_reads'] == EXPECTED_V24,
        'b2_runtime_v24_closure')
    for case in synthetic_cases:
        check_expected(case, oracle[case['case_id']])
    home = (ROOT / CACHE_HOME_REL).resolve()
    packages = package_rows(tomllib.loads((ROOT / 'v25/rust/Cargo.lock').read_text()))
    before = cache_snapshot(home, packages)
    target = evidence / 'target'
    argv = [TOOLBIN / 'cargo', 'test', '--manifest-path', ROOT / 'v25/rust/Cargo.toml',
        '-p', 'pg-agent-pump', '--test', 'b2_contract_driver', '--no-run',
        '--no-default-features', '--features', 'gate-fake', '--locked', '--offline']
    cargo_cwd = Path(tempfile.mkdtemp(prefix='v25-b2-cargo-cwd-', dir='/private/tmp'))
    os.chmod(cargo_cwd, 0o700)
    require(not any(cargo_cwd.iterdir()), 'b2_cargo_cwd_not_empty')
    try:
        command, stdout, stderr = run_command('cargo-b2-driver-no-run', argv,
            child_env(evidence, cargo=dict(home=home, target=target)), cwd=cargo_cwd, timeout=600)
    finally:
        cargo_cwd.rmdir()
    require_command(command, 'b2_cargo_build')
    matches = re.findall(rb'Executable tests/b2_contract_driver\.rs \(([^)]+)\)', stdout + stderr)
    require(len(matches) == 1, 'b2_driver_product_not_unique')
    driver = Path(matches[0].decode())
    if not driver.is_absolute():
        driver = target / driver
    driver = driver.resolve()
    require(driver.is_file() and os.access(driver, os.X_OK) and driver.parent.name == 'deps' and
        driver.name.startswith('b2_contract_driver-') and driver.is_relative_to(target),
        'b2_driver_not_real_libtest')
    driver_record = file_record(driver)
    list_command, list_stdout, _ = run_command('b2-driver-list', [driver, '--list'],
        child_env(evidence), timeout=30)
    require_command(list_command, 'b2_driver_list')
    require(list_stdout.count(b'b2_contract_stream: test') == 1, 'b2_driver_stream_selector')
    fixture = generate_process_fixtures(evidence)
    fixture_command = fixture.pop('command')
    after = cache_snapshot(home, packages)
    drift = cache_after_equal(before, after)
    target_high_water, target_retained = prune_target_to_driver(target, driver)
    identity_after = verify_manifest(manifest, profile)
    require(identity_after == identity_before, 'b2_prepare_identity_drift')
    record = dict(format='v25-b2-build-record', v=1, stage='B2', layer='prepare',
        outcome='pass', exit_code=0, b2_acceptance=False,
        candidate_kind=manifest['source_control']['kind'],
        duration_s=time.monotonic() - started, evidence_dir=str(evidence),
        manifest_sha256=identity_before['manifest_sha256'],
        manifest_snapshot=manifest_snapshot,
        ordered_input_identities=identity_before['ordered_input_identities'],
        cargo_lock_digest=LOCK_SHA256, signature=manifest['signature'],
        b2_authorization=manifest['b2_authorization'],
        source_control=manifest['source_control'],
        driver=dict(path=str(driver), size=driver_record['size'], sha256=driver_record['sha256'],
            cargo_product=matches[0].decode(), stream_selector='b2_contract_stream'),
        cache=dict(home=str(home), packages=before['inventory']['packages'],
            before=before['summary'], after=after['summary'], full_tree_drift_paths=drift,
            cache_inventory_and_package_cache_equal=True),
        toolchain=manifest['toolchain'], commands=[oracle_command, command, list_command, fixture_command],
        fixture=fixture,
        result_files=[rebase, file_record(oracle_response), manifest_snapshot],
        reference_closure=closure, synthetic_oracle_count=9,
        target=target_retained, target_build_high_water=target_high_water,
        target_pruned_to_driver=True, free_bytes_before=free_bytes(evidence),
        free_bytes_after=free_bytes(evidence), identity_checks_before_after=[identity_before, identity_after],
        not_run=['full_L1', 'controls', 'native', 'mutants', 'lifecycle', 'L2'])
    require(record['free_bytes_after'] >= BUDGETS['global_free_floor_bytes'], 'b2_free_floor_after')
    return record


def load_build_record(path):
    path = Path(os.path.abspath(path))
    require_unverified(path.is_file() and path.name == 'build-record.json', 'b2_build_record_unavailable')
    raw = path.read_bytes()
    record = strict_json(raw)
    require(record.get('format') == 'v25-b2-build-record', 'b2_build_record_format_superseded')
    require(raw == canonical(record) + b'\n' and
        record['outcome'] == 'pass' and record['exit_code'] == 0 and record['b2_acceptance'] is False and
        record.get('candidate_kind') in ('development', 'candidate'),
        'b2_build_record_readback')
    evidence = Path(record['evidence_dir'])
    require(evidence == path.parent and evidence.is_relative_to(ROOT / 'prompt-exports'),
        'b2_build_evidence_binding')
    profile = load_profile()
    manifest = strict_json((ROOT / MANIFEST).read_bytes())
    require(record['manifest_snapshot']['path'] == str(path.parent / 'identity-manifest.json') and
        Path(record['manifest_snapshot']['path']).read_bytes() == (ROOT / MANIFEST).read_bytes(),
        'b2_build_manifest_snapshot_drift')
    require(record['manifest_sha256'] == sha256((ROOT / MANIFEST).read_bytes()),
        'b2_build_manifest_drift')
    identity = verify_manifest(manifest, profile)
    require(identity['ordered_input_identities'] == record['ordered_input_identities'] and
        record['identity_checks_before_after'][0] == record['identity_checks_before_after'][1],
        'b2_build_identity_drift')
    current_kind, _, _ = source_control_audit()
    require(current_kind == record['candidate_kind'], 'b2_candidate_kind_drift')
    driver = Path(record['driver']['path'])
    current = file_record(driver)
    require(driver.is_relative_to(evidence / 'target') and current['size'] == record['driver']['size'] and
        current['sha256'] == record['driver']['sha256'] and os.access(driver, os.X_OK),
        'b2_build_driver_drift')
    require(record.get('target_pruned_to_driver') is True and
        tree_usage(evidence / 'target') == record['target'], 'b2_build_target_drift')
    fixture = record.get('fixture')
    require(type(fixture) is dict and fixture['generator']['path'] == str(ROOT / FIXTURE_GENERATOR),
        'b2_build_fixture_binding')
    for key in ('generator', 'script', 'behavior_manifest', 'python_executable'):
        expected = fixture[key]
        current = file_record(expected['path'])
        require(current['size'] == expected['size'] and current['sha256'] == expected['sha256'],
            'b2_build_fixture_drift:' + key)
    manifest_python = next(row for row in manifest['toolchain'] if row['name'] == 'python_provenance')
    require(fixture['python_executable']['path'] == manifest_python['path'] and
        fixture['python_executable']['size'] == manifest_python['size'] and
        fixture['python_executable']['sha256'] == manifest_python['sha256'],
        'b2_build_fixture_python_mismatch')
    require(set(fixture['payloads']) == FIXTURE_PAYLOAD_IDS, 'b2_build_fixture_payloads')
    for behavior_id, expected in fixture['payloads'].items():
        current = file_record(expected['path'])
        require(current['size'] == expected['size'] and current['sha256'] == expected['sha256'],
            'b2_build_fixture_payload_drift:' + behavior_id)
        require(Path(expected['path']).parent == evidence / 'fixture',
            'b2_build_fixture_payload_scratch_binding:' + behavior_id)
    require(Path(fixture['script']['path']).parent == evidence / 'fixture' and
        Path(fixture['behavior_manifest']['path']).parent == evidence / 'fixture',
        'b2_build_fixture_scratch_binding')
    return record


def run_rust_replay(build_record, request, response, evidence, seed, label, timeout=120):
    env = child_env(evidence, seed=seed)
    env.update(V25_B2_REQUEST_FILE=str(request), V25_B2_RESPONSE_FILE=str(response))
    command, stdout, _ = run_command(label, [build_record['driver']['path'],
        '--ignored', '--exact', 'b2_contract_stream', '--nocapture', '--test-threads=1'], env,
        timeout=timeout)
    require_command(command, 'b2_rust_driver')
    require(b'test b2_contract_stream ...' in stdout and b'1 passed; 0 failed;' in stdout,
        'b2_stream_not_executed')
    return command


def replay_wire(cases, build_record, evidence, seed, label='wire'):
    if not cases:
        return [], [], []
    request = evidence / 'scratch' / (label + '.requests.jsonl')
    rust_path = evidence / (label + '.rust.jsonl')
    reference_path = evidence / (label + '.reference.jsonl')
    private_write(request, b''.join(canonical(case['request']) + b'\n' for case in cases))
    rust_command = run_rust_replay(build_record, request, rust_path, evidence, seed,
        'b2-' + label + '-rust')
    reference_command = run_reference(request, reference_path, evidence, timeout=120)
    rust = read_responses(rust_path, cases)
    reference = read_responses(reference_path, cases)
    results = []
    for case in cases:
        case_id = case['case_id']
        validate_response(case['request'], rust[case_id])
        validate_response(case['request'], reference[case_id])
        typed_equal(reference[case_id], rust[case_id])
        if case['role'] == 'zero_spawn_preflight':
            for response in (rust[case_id], reference[case_id]):
                require(not response['ok'] and response['failure']['class'] == 'LineJsonPreflight' and
                    response['failure']['reason'] == case['expected']['classification'],
                    'b2_preflight_mismatch:' + case_id)
        else:
            check_expected(case, reference[case_id])
        results.append(dict(case_id=case_id, role=case['role'], typed_equal=True,
            original_expected=True, response_sha256=sha256(canonical(rust[case_id])),
            semantic_sha256=sha256(canonical(stable_response(rust[case_id])))))
    return results, [rust_command, reference_command], [
        file_record(request), file_record(rust_path), file_record(reference_path)]


PROCESS_BEHAVIORS = {
    'process.stdout.65536': 'stdout_valid_65536',
    'process.stdout.65537': 'stdout_valid_65537',
    'process.stdin.not_read': 'stdin_not_read_exit0',
    'process.timeout_descendant_pipe': 'descendant_hold_both_pipes',
    'v2.frame.process.unknown_outcomes.timeout': 'descendant_hold_both_pipes',
    'v2.frame.process.unknown_outcomes.stdout_limit': 'stdout_valid_65537',
    'v2.frame.process.unknown_outcomes.stderr_limit': 'stderr_valid_16385',
    'v2.frame.process.unknown_outcomes.abnormal_exit': 'abnormal_exit_v2_success',
    'control.process.stderr.16384': 'stderr_valid_16384',
    'control.process.stdin.hold': 'stdin_not_read_hold',
    'control.process.dual_backpressure': 'dual_output_backpressure',
    'control.process.closed_outputs': 'closed_outputs_leader_alive',
    'control.process.leader_exit_descendant': 'leader_exit_descendant_hold',
    'control.process.env_secret': 'env_secret_probe',
    'control.process.fd_probe': 'fd_probe',
}


def process_case_request(case, build_record, evidence):
    case_id = case['case_id']
    behavior = PROCESS_BEHAVIORS[case_id]
    fixture = build_record['fixture']
    payload = fixture['payloads'].get(behavior, fixture['behavior_manifest'])['path']
    spec = dict(
        argv=[fixture['python_executable']['path'], fixture['script']['path'],
            behavior, str(evidence / 'scratch' / (case_id + '.ready.json')), payload],
        cwd=str(evidence / 'scratch'), env={'PYTHONDONTWRITEBYTECODE': '1'},
        stdin_hex=(bytes(1048576).hex() if case_id == 'process.stdin.not_read' else ''),
        timeout_ms=250 if case_id in ('control.process.stdin.hold',
            'control.process.leader_exit_descendant') else
            1000 if case_id in ('process.timeout_descendant_pipe',
            'v2.frame.process.unknown_outcomes.timeout') else 5000,
        stdout_limit=65536, stderr_limit=16384,
        known_secret_values=[], excluded_fds=[])
    return dict(case, request=dict(case_id=case_id, op='process.common', input=spec))


def preserve_ready(path, evidence, case_id, side):
    require(Path(path).is_file() and not Path(path).is_symlink(), 'b2_fixture_readiness_missing:' + case_id)
    raw = Path(path).read_bytes()
    document = strict_json(raw)
    behavior = PROCESS_BEHAVIORS[case_id]
    descendant = behavior in ('descendant_hold_both_pipes', 'leader_exit_descendant_hold')
    require(set(document) == {'behavior', 'pid', 'ppid', 'pgid', 'descendant_pid',
        'descendant_pgid', 'stage'} and document['behavior'] == behavior,
        'b2_fixture_readiness_fields:' + case_id)
    require(type(document['pid']) is int and document['pid'] > 1 and
        document['pgid'] == document['pid'], 'b2_fixture_birth_pgid:' + case_id)
    if descendant:
        require(document['stage'] == 'descendant_birth_registered' and
            type(document['descendant_pid']) is int and document['descendant_pid'] > 1 and
            document['descendant_pid'] != document['pid'] and
            document['descendant_pgid'] == document['pid'], 'b2_fixture_descendant_birth:' + case_id)
    else:
        require(document['stage'] == 'direct_birth_registered' and
            document['descendant_pid'] is None and document['descendant_pgid'] is None,
            'b2_fixture_direct_birth:' + case_id)
    target = evidence / (case_id + '.' + side + '.ready.json')
    private_write(target, raw)
    Path(path).unlink()
    return dict(document=document, file=file_record(target))


def assert_independent_absence(ready, case_id, side, timeout_s=5):
    pgid = ready['document']['pgid']
    descendant = ready['document']['descendant_pid']
    deadline = time.monotonic() + timeout_s
    rescued = False
    while True:
        try:
            os.killpg(pgid, 0)
            group_absent = False
        except ProcessLookupError:
            group_absent = True
        except PermissionError:
            group_absent = False
        descendant_absent = None
        if descendant is not None:
            try:
                os.kill(descendant, 0)
                descendant_absent = False
            except ProcessLookupError:
                descendant_absent = True
            except PermissionError:
                descendant_absent = False
        if group_absent and descendant_absent is not False:
            return dict(group_absent=True, descendant_absent=descendant_absent,
                external_rescue=False)
        if time.monotonic() >= deadline:
            # Rescue is only a safety action and can never become cleanup PASS.
            try:
                os.killpg(pgid, signal.SIGKILL)
                rescued = True
            except (ProcessLookupError, PermissionError):
                pass
            raise Incomplete('b2_process_residual:' + case_id + ':' + side +
                ':external_rescue=' + str(rescued))
        time.sleep(0.01)


def process_common(response):
    require(response['ok'], 'b2_process_operation_failed')
    data = response['data']
    facts = data['facts']
    return dict(classification=data['class'], reason=data['reason'],
        returncode=facts['returncode'], signal=facts['signal'],
        stdout_hex=facts['stdout_hex'], stderr_hex=facts['stderr_hex'],
        timed_out=facts['timed_out'], stdout_limited=facts['stdout_limited'],
        stderr_limited=facts['stderr_limited'])


def assert_process_witness(case, rust, reference, rust_ready, reference_ready,
        rust_absence, reference_absence):
    case_id = case['case_id']
    typed_equal(process_common(rust), process_common(reference))
    facts = rust['data']['facts']
    cleanup = facts['cleanup']
    require(not facts['panicked'] and not facts['io_error'] and not facts['spawn_uncertain'] and
        not facts['spawn_join_failed'] and not facts['cancelled'] and
        not cleanup['deadline_expired'], 'b2_process_negative_facts:' + case_id)
    require(cleanup['complete'] and cleanup['direct_child_reaped'] and
        cleanup['stdout_eof'] and cleanup['stderr_eof'] and cleanup['group_gone'] and
        cleanup['group_kill_errno'] is None and cleanup['group_check_errno'] is None,
        'b2_process_cleanup_witness:' + case_id)
    require(facts['pid'] == facts['pgid'] == rust_ready['document']['pid'] ==
        rust_ready['document']['pgid'], 'b2_process_rust_birth_match:' + case_id)
    require(reference['data']['facts']['pid'] == reference_ready['document']['pid'] and
        reference['data']['facts']['pgid'] == reference_ready['document']['pgid'],
        'b2_process_reference_birth_match:' + case_id)
    if case_id == 'process.stdout.65536':
        observed = dict(classification='success', limited=False)
        require(rust['data']['class'] == 'exited' and facts['returncode'] == 0 and
            facts['signal'] is None and not facts['stdout_limited'] and
            not facts['stderr_limited'], 'b2_stdout_65536_outcome')
        raw = bytes.fromhex(facts['stdout_hex'])
        require(len(raw) == 65536, 'b2_stdout_65536_length')
        from v24.host import line_json
        decoded = line_json._success_frame(line_json._frames(raw))
        require(decoded is not None and decoded['value'] == 1 and
            len(decoded['padding']) > 0, 'b2_stdout_65536_not_valid_frame')
    elif case_id in ('process.stdout.65537', 'v2.frame.process.unknown_outcomes.stdout_limit'):
        observed = dict(classification='unknown', limited=True, reason='stdout_limit')
        require(rust['data']['class'] == 'interrupted' and rust['data']['reason'] == 'stdout_limit' and
            facts['stdout_limited'] and facts['signal'] == 9 and cleanup['group_kill_attempted'] and
            len(bytes.fromhex(facts['stdout_hex'])) == 65537,
            'b2_stdout_65537_not_limited')
    elif case_id == 'v2.frame.process.unknown_outcomes.stderr_limit':
        observed = dict(classification='unknown', reason='stderr_limit')
        require(rust['data']['class'] == 'interrupted' and rust['data']['reason'] == 'stderr_limit' and
            facts['stderr_limited'] and facts['signal'] == 9 and cleanup['group_kill_attempted'] and
            len(bytes.fromhex(facts['stderr_hex'])) == 16385 and
            not facts['stdout_limited'], 'b2_stderr_16385_not_limited')
    elif case_id == 'v2.frame.process.unknown_outcomes.abnormal_exit':
        observed = dict(classification='unknown', reason='abnormal_exit')
        require(rust['data']['class'] == 'exited' and facts['returncode'] == 17 and
            facts['signal'] is None and not facts['timed_out'], 'b2_abnormal_exit_witness')
        from v24.host import canonical as v24_canonical
        expected = v24_canonical.compact_json({'ok': True, 'result': {'value': 1}, 'v': 2}) + b'\n'
        require(bytes.fromhex(facts['stdout_hex']) == expected,
            'b2_abnormal_exit_valid_frame_missing')
    elif case_id == 'control.process.stderr.16384':
        observed = dict(classification='success', limited=False)
        require(rust['data']['class'] == 'exited' and facts['returncode'] == 0 and
            not facts['stderr_limited'] and len(bytes.fromhex(facts['stderr_hex'])) == 16384,
            'b2_stderr_16384_boundary')
    elif case_id == 'control.process.dual_backpressure':
        observed = dict(classification='success', limited=False)
        require(rust['data']['class'] == 'exited' and facts['returncode'] == 0 and
            len(bytes.fromhex(facts['stdout_hex'])) == 60000 and
            len(bytes.fromhex(facts['stderr_hex'])) == 16000,
            'b2_dual_backpressure_witness')
    elif case_id == 'control.process.closed_outputs':
        observed = dict(classification='success', limited=False)
        require(rust['data']['class'] == 'exited' and facts['returncode'] == 0 and
            facts['wall_ms'] >= 150, 'b2_closed_outputs_leader_alive')
    elif case_id == 'process.stdin.not_read':
        observed = dict(parent_blocks=False, process_group_reaped=True)
        require(rust['data']['class'] == 'exited' and facts['returncode'] == 0 and
            not facts['timed_out'] and facts['stdin_broken_pipe'] and
            facts['stdin_written'] < 1048576, 'b2_stdin_not_read_witness')
    else:
        observed = dict(classification='unknown', kill_group=True, reaped=True, reason='timeout')
        require(case_id in ('process.timeout_descendant_pipe',
            'v2.frame.process.unknown_outcomes.timeout', 'control.process.stdin.hold',
            'control.process.leader_exit_descendant') and
            rust['data']['class'] == 'interrupted' and rust['data']['reason'] == 'timeout' and
            facts['timed_out'] and
            (facts['signal'] == 9 or (case_id == 'control.process.leader_exit_descendant' and
                facts['returncode'] == 0 and facts['signal'] is None)) and
            cleanup['group_kill_attempted'] and
            case['request']['input']['timeout_ms'] <= facts['wall_ms'] <=
            case['request']['input']['timeout_ms'] + 5250,
            'b2_descendant_timeout_witness')
    if case_id == 'v2.frame.process.unknown_outcomes.stdout_limit':
        observed.pop('limited', None)
    if case_id == 'v2.frame.process.unknown_outcomes.timeout':
        observed.pop('kill_group', None)
        observed.pop('reaped', None)
    typed_equal(observed, case['expected'])
    return dict(cleanup_complete=True, direct_child_reaped=True,
        stdout_eof=True, stderr_eof=True, group_gone=True,
        common_typed_equal=True, rust_birth_match=True, reference_birth_match=True,
        original_expected=True, rust_independent_absence=rust_absence,
        reference_independent_absence=reference_absence)


def assert_abnormal_classification(case, rust, build_record, evidence, seed):
    case_id = case['case_id']
    request_value = classify_request(case_id, 2,
        rust['data']['facts']['stdout_hex'], 17, 'invoke')
    classify_case = dict(case, request=request_value)
    request = evidence / 'scratch' / (case_id + '.abnormal-v2.requests.jsonl')
    rust_path = evidence / (case_id + '.abnormal-v2.rust.jsonl')
    reference_path = evidence / (case_id + '.abnormal-v2.reference.jsonl')
    private_write(request, canonical(request_value) + b'\n')
    commands = [run_rust_replay(build_record, request, rust_path, evidence, seed,
        'b2-l1-abnormal-v2-rust'),
        run_reference(request, reference_path, evidence, timeout=60)]
    rust_response = read_responses(rust_path, [classify_case])[case_id]
    reference_response = read_responses(reference_path, [classify_case])[case_id]
    typed_equal(rust_response, reference_response)
    require(rust_response['data']['classification'] == 'abnormal_exit' and
        reference_response['data']['classification'] == 'abnormal_exit',
        'b2_abnormal_exit_frame_laundering')
    return commands, [file_record(request), file_record(rust_path), file_record(reference_path)]


def run_rust_only(case, build_record, evidence, seed, label, pass_fds=()):
    request = evidence / 'scratch' / (label + '.requests.jsonl')
    response = evidence / (label + '.rust.jsonl')
    private_write(request, canonical(case['request']) + b'\n')
    env = child_env(evidence, seed=seed)
    env.update(V25_B2_REQUEST_FILE=str(request), V25_B2_RESPONSE_FILE=str(response))
    command, stdout, _ = run_command(label, [build_record['driver']['path'],
        '--ignored', '--exact', 'b2_contract_stream', '--nocapture', '--test-threads=1'],
        env, timeout=60, pass_fds=pass_fds)
    require_command(command, 'b2_rust_only')
    require(b'test b2_contract_stream ...' in stdout and b'1 passed; 0 failed;' in stdout,
        'b2_rust_only_not_executed')
    value = read_responses(response, [case])[case['request']['case_id']]
    validate_response(case['request'], value)
    return value, command, [file_record(request), file_record(response)]


def replay_process(cases, build_record, evidence, seed):
    results, commands, files = [], [], []
    for original in cases:
        case = process_case_request(original, build_record, evidence)
        case_id = case['case_id']
        request = evidence / 'scratch' / (case_id + '.requests.jsonl')
        rust_path = evidence / (case_id + '.rust.jsonl')
        reference_path = evidence / (case_id + '.reference.jsonl')
        private_write(request, canonical(case['request']) + b'\n')
        commands.append(run_rust_replay(build_record, request, rust_path, evidence, seed,
            'b2-l1-' + case_id + '-rust', timeout=60))
        rust_ready = preserve_ready(evidence / 'scratch' / (case_id + '.ready.json'),
            evidence, case_id, 'rust')
        rust_absence = assert_independent_absence(rust_ready, case_id, 'rust')
        commands.append(run_reference(request, reference_path, evidence, timeout=60))
        reference_ready = preserve_ready(evidence / 'scratch' / (case_id + '.ready.json'),
            evidence, case_id, 'reference')
        reference_absence = assert_independent_absence(reference_ready, case_id, 'reference')
        rust = read_responses(rust_path, [case])[case_id]
        reference = read_responses(reference_path, [case])[case_id]
        validate_response(case['request'], rust)
        validate_response(case['request'], reference)
        witness = assert_process_witness(case, rust, reference, rust_ready, reference_ready,
            rust_absence, reference_absence)
        if case_id == 'v2.frame.process.unknown_outcomes.abnormal_exit':
            extra_commands, extra_files = assert_abnormal_classification(
                case, rust, build_record, evidence, seed)
            commands.extend(extra_commands)
            files.extend(extra_files)
            witness['abnormal_exit_classification'] = True
        results.append(dict(case_id=case_id, role=case['role'], typed_equal=True,
            original_expected=True, response_sha256=sha256(canonical(rust)),
            semantic_sha256=sha256(canonical(stable_response(rust))), witness=witness))
        files.extend([file_record(request), file_record(rust_path), file_record(reference_path),
            rust_ready['file'], reference_ready['file']])
    return results, commands, files


def run_pair_raw(case, build_record, evidence, seed, label):
    request = evidence / 'scratch' / (label + '.requests.jsonl')
    rust_path = evidence / (label + '.rust.jsonl')
    reference_path = evidence / (label + '.reference.jsonl')
    private_write(request, canonical(case['request']) + b'\n')
    rust_command = run_rust_replay(build_record, request, rust_path, evidence, seed, label + '-rust')
    reference_command = run_reference(request, reference_path, evidence, timeout=60)
    rust = read_responses(rust_path, [case])[case['case_id']]
    reference = read_responses(reference_path, [case])[case['case_id']]
    return rust, reference, [rust_command, reference_command], [
        file_record(request), file_record(rust_path), file_record(reference_path)]


def run_process_raw(case, build_record, evidence, seed, label):
    if case['request'] is None:
        case = process_case_request(case, build_record, evidence)
    case_id = case['case_id']
    request = evidence / 'scratch' / (label + '.requests.jsonl')
    rust_path = evidence / (label + '.rust.jsonl')
    reference_path = evidence / (label + '.reference.jsonl')
    private_write(request, canonical(case['request']) + b'\n')
    rust_command = run_rust_replay(build_record, request, rust_path, evidence, seed, label + '-rust')
    rust_ready = preserve_ready(evidence / 'scratch' / (case_id + '.ready.json'), evidence, case_id, label + '-rust')
    rust_absence = assert_independent_absence(rust_ready, case_id, label + '-rust')
    reference_command = run_reference(request, reference_path, evidence, timeout=60)
    reference_ready = preserve_ready(evidence / 'scratch' / (case_id + '.ready.json'),
        evidence, case_id, label + '-reference')
    reference_absence = assert_independent_absence(reference_ready, case_id, label + '-reference')
    rust = read_responses(rust_path, [case])[case_id]
    reference = read_responses(reference_path, [case])[case_id]
    return rust, reference, [rust_command, reference_command], [
        file_record(request), file_record(rust_path), file_record(reference_path),
        rust_ready['file'], reference_ready['file'],
        dict(rust_absence=rust_absence, reference_absence=reference_absence)]


def control_process_case(case_id, expected):
    return dict(case_id=case_id, original_id=case_id, source='E3 synthetic control',
        family='PROCESS-CONTROL', role='process_witness', execution=True,
        request=None, expected=expected)


def run_native_controls(build_record, profile, evidence):
    started = time.monotonic()
    target = evidence / 'native-target'
    argv = [TOOLBIN / 'cargo', 'test', '--manifest-path', ROOT / 'v25/rust/Cargo.toml',
        '-p', 'pg-agent-pump', '--test', 'b2_native', '--no-run',
        '--no-default-features', '--features', 'gate-fake', '--locked', '--offline']
    cwd = Path(tempfile.mkdtemp(prefix='v25-b2-native-cargo-', dir='/private/tmp'))
    os.chmod(cwd, 0o700)
    try:
        command, stdout, stderr = run_command('b2-native-no-run', argv,
            child_env(evidence, cargo=dict(home=(ROOT / CACHE_HOME_REL).resolve(), target=target)),
            cwd=cwd, timeout=600)
    finally:
        cwd.rmdir()
    require_command(command, 'b2_native_build')
    matches = re.findall(rb'Executable tests/b2_native\.rs \(([^)]+)\)', stdout + stderr)
    require(len(matches) == 1, 'b2_native_binary_unique')
    driver = Path(matches[0].decode()).resolve()
    require(driver.is_file() and driver.is_relative_to(target), 'b2_native_binary_path')
    listed, listing, _ = run_command('b2-native-list', [driver, '--list'], child_env(evidence), timeout=30)
    require_command(listed, 'b2_native_list')
    names = profile['native_selectors']['names']
    listed_names = {line.rsplit(': test', 1)[0] for line in listing.decode().splitlines()
        if line.endswith(': test')}
    require(listed_names == set(names), 'b2_native_list_exact_set')
    require(profile['native_selectors']['mode'] == 'include_ignored' and
        profile['native_selectors']['flags'] == ['--include-ignored'], 'b2_native_profile_flags')
    results = []
    commands = [command, listed]
    for index, name in enumerate(names):
        require(listing.count((name + ': test').encode()) == 1, 'b2_native_selector:' + name)
        scratch = evidence / 'scratch' / f'native-{index:02d}'
        scratch.mkdir(mode=0o700)
        env = child_env(evidence)
        env.update(V25_B2_NATIVE_FIXTURE_DIR=str(Path(build_record['fixture']['script']['path']).parent),
            V25_B2_NATIVE_SCRATCH=str(scratch),
            V25_B2_PYTHON=build_record['fixture']['python_executable']['path'])
        test_command, test_stdout, _ = run_command('b2-native-' + name,
            [driver, '--include-ignored', '--exact', name, '--nocapture', '--test-threads=1'],
            env, timeout=60)
        require_command(test_command, 'b2_native_execute:' + name)
        require(b'test result: ok. 1 passed; 0 failed; 0 ignored' in test_stdout,
            'b2_native_no_witness:' + name)
        results.append(dict(selector=name, passed=True, duration_s=test_command['duration_s']))
        commands.append(test_command)
    _, retained = prune_target_to_driver(target, driver)
    return dict(selectors=results, commands=commands, target=retained,
        duration_s=time.monotonic() - started)


def controls_families(build_record, profile, evidence, seed):
    all_cases = {case['case_id']: case for case in all_execution_cases(profile)}
    families = {}
    commands, files = [], []

    def wire_family(name, positive, negative):
        started = time.monotonic()
        results, cmds, rows = replay_wire([*positive, *negative], build_record, evidence, seed,
            'control-' + name)
        commands.extend(cmds)
        files.extend(rows)
        return dict(duration_s=time.monotonic() - started,
            positive_case_ids=[case['case_id'] for case in positive],
            negative_case_ids=[case['case_id'] for case in negative], results=results)

    v1_missing = all_cases['v1.parser.missing_lf']
    strict = dict(v1_missing, case_id='control.v1.apply_v2_strictness',
        request=classify_request('control.v1.apply_v2_strictness', 2,
            v1_missing['request']['input']['raw_hex'], 0),
        expected=dict(classification='bad_frame'), role='negative_control')
    families['WIRE-V1'] = wire_family('wire-v1',
        [all_cases['v1.parser.missing_lf'], all_cases['v1.parser.crlf'], all_cases['v1.frame.prepare']],
        [strict])

    v2_positive = [all_cases[cid] for cid in ('wire.v2.valid', 'wire.v2.cr_whitespace',
        'wire.v2.known_error', 'v2.frame.response.whitespace_corpus.prepare_True',
        'v2.frame.response.whitespace_corpus.release_True',
        'v2.frame.response.whitespace_corpus.inspect_known')]
    v2_negative = [all_cases[cid] for cid in ('wire.v2.bom', 'wire.v2.missing_lf',
        'wire.v2.extra_frame', 'wire.v2.bad_utf8', 'wire.v2.exit_mismatch',
        'v2.frame.response.invalid_corpus.duplicate_keys',
        'v2.frame.response.invalid_corpus.nan', 'v2.frame.response.invalid_corpus.wrong_ok',
        'v2.frame.response.invalid_corpus.wrong_keys')]
    families['WIRE-V2'] = wire_family('wire-v2', v2_positive, v2_negative)

    started = time.monotonic()
    limit_cases = [all_cases[cid] for cid in ('process.stdout.65536', 'process.stdout.65537',
        'v2.frame.process.unknown_outcomes.stderr_limit')]
    limit_cases.append(control_process_case('control.process.stderr.16384',
        dict(classification='success', limited=False)))
    results, cmds, rows = replay_process(limit_cases, build_record, evidence, seed)
    commands.extend(cmds)
    files.extend(rows)
    oversized = process_case_request(all_cases['process.stdin.not_read'], build_record, evidence)
    oversized['request']['input']['stdin_hex'] = bytes(1048577).hex()
    oversized['case_id'] = 'control.process.stdin.1048577'
    oversized['request']['case_id'] = oversized['case_id']
    response, command, rows = run_rust_only(oversized, build_record, evidence, seed,
        'control-stdin-1048577')
    commands.append(command)
    files.extend(rows)
    require(response['data']['class'] == 'not_started' and
        response['data']['reason'] == 'stdin_limit' and response['data']['facts'] is None and
        not (evidence / 'scratch/process.stdin.not_read.ready.json').exists(),
        'b2_stdin_1048577_not_zero_spawn')
    families['PROCESS-LIMITS'] = dict(duration_s=time.monotonic() - started,
        positive_case_ids=['process.stdout.65536', 'control.process.stderr.16384'],
        negative_case_ids=['process.stdout.65537', 'v2.frame.process.unknown_outcomes.stderr_limit',
            'control.process.stdin.1048577'], results=results,
        zero_spawn_preflight='stdin_limit')
    executed = {row['case_id'] for row in results} | {'control.process.stdin.1048577'}
    require(executed == set(families['PROCESS-LIMITS']['positive_case_ids'] +
        families['PROCESS-LIMITS']['negative_case_ids']), 'b2_limits_execution_ids')

    started = time.monotonic()
    deadline_cases = [all_cases['process.stdin.not_read'],
        control_process_case('control.process.stdin.hold',
            dict(classification='unknown', kill_group=True, reaped=True, reason='timeout')),
        control_process_case('control.process.dual_backpressure',
            dict(classification='success', limited=False)),
        control_process_case('control.process.closed_outputs',
            dict(classification='success', limited=False)),
        control_process_case('control.process.leader_exit_descendant',
            dict(classification='unknown', kill_group=True, reaped=True, reason='timeout'))]
    results, cmds, rows = replay_process(deadline_cases, build_record, evidence, seed)
    commands.extend(cmds)
    files.extend(rows)
    before = process_case_request(control_process_case('control.process.stdin.hold',
        dict(classification='unknown', kill_group=True, reaped=True, reason='timeout')),
        build_record, evidence)
    before['request']['input']['cancel_before'] = True
    before['case_id'] = 'control.process.cancel_before'
    before['request']['case_id'] = before['case_id']
    response, command, rows = run_rust_only(before, build_record, evidence, seed,
        'control-cancel-before')
    commands.append(command)
    files.extend(rows)
    require(response['data']['class'] == 'not_started' and
        response['data']['reason'] == 'cancelled_before_spawn' and
        not (evidence / 'scratch/control.process.stdin.hold.ready.json').exists(),
        'b2_cancel_before_spawn')
    after = process_case_request(control_process_case('control.process.stdin.hold',
        dict(classification='unknown', kill_group=True, reaped=True, reason='timeout')),
        build_record, evidence)
    after['request']['input']['cancel_after_ms'] = 50
    after['case_id'] = 'control.process.cancel_after'
    after['request']['case_id'] = after['case_id']
    response, command, rows = run_rust_only(after, build_record, evidence, seed,
        'control-cancel-after')
    ready = preserve_ready(evidence / 'scratch/control.process.stdin.hold.ready.json',
        evidence, 'control.process.stdin.hold', 'control')
    absence = assert_independent_absence(ready, after['case_id'], 'control')
    commands.append(command)
    files.extend([*rows, ready['file']])
    require(response['data']['class'] == 'interrupted' and
        response['data']['reason'] == 'cancelled' and
        response['data']['facts']['cleanup']['complete'], 'b2_cancel_after_spawn')
    families['PROCESS-DEADLINE'] = dict(duration_s=time.monotonic() - started,
        positive_case_ids=['process.stdin.not_read', 'control.process.dual_backpressure',
            'control.process.closed_outputs'],
        negative_case_ids=['control.process.stdin.hold', 'control.process.leader_exit_descendant',
            'control.process.cancel_before', 'control.process.cancel_after'],
        results=results, cancel_after_absence=absence)
    executed = {row['case_id'] for row in results} | {'control.process.cancel_before',
        'control.process.cancel_after'}
    require(executed == set(families['PROCESS-DEADLINE']['positive_case_ids'] +
        families['PROCESS-DEADLINE']['negative_case_ids']), 'b2_deadline_execution_ids')

    started = time.monotonic()
    group_cases = [all_cases['process.timeout_descendant_pipe'],
        all_cases['v2.frame.process.unknown_outcomes.abnormal_exit']]
    results, cmds, rows = replay_process(group_cases, build_record, evidence, seed)
    commands.extend(cmds)
    files.extend(rows)
    env_case = process_case_request(control_process_case('control.process.env_secret',
        dict(classification='success', limited=False)), build_record, evidence)
    secret = b'b2-test-only-secret-sentinel'
    env_case['request']['input']['env'].update({
        'HARMLESS': 'ok', 'INNOCUOUS_NAME': secret.decode(),
        'DEEPSEEK_API_KEY': secret.decode(), 'PGHOST': secret.decode(),
        'MY_DSN': secret.decode(), 'BOOTSTRAP_FD': secret.decode(), 'IPC_FD': secret.decode()})
    env_case['request']['input']['known_secret_values'] = [secret.hex()]
    response, command, rows = run_rust_only(env_case, build_record, evidence, seed,
        'control-env-secret')
    env_ready = preserve_ready(evidence / 'scratch/control.process.env_secret.ready.json',
        evidence, env_case['case_id'], 'control')
    env_absence = assert_independent_absence(env_ready, env_case['case_id'], 'control')
    commands.append(command)
    files.extend([*rows, env_ready['file']])
    observed = json.loads(bytes.fromhex(response['data']['facts']['stdout_hex']))
    require(response['data']['class'] == 'exited' and
        response['data']['facts']['returncode'] == 0 and
        response['data']['facts']['cleanup']['complete'] and
        observed['HARMLESS'] == 'ok' and
        all(observed[key] is None for key in ('INNOCUOUS_NAME', 'DEEPSEEK_API_KEY',
            'PGHOST', 'MY_DSN', 'BOOTSTRAP_FD', 'IPC_FD')) and
        secret.decode() not in bytes.fromhex(response['data']['facts']['stdout_hex']).decode(),
        'b2_env_secret_boundary')
    fd_case = process_case_request(control_process_case('control.process.fd_probe',
        dict(classification='success', limited=False)), build_record, evidence)
    sentinel = os.open('/dev/null', os.O_RDONLY)
    try:
        fd_case['request']['input']['excluded_fds'] = [sentinel]
        fd_case['request']['input']['argv'].append(str(sentinel))
        response, command, rows = run_rust_only(fd_case, build_record, evidence, seed,
            'control-fd-sentinel', pass_fds=(sentinel,))
    finally:
        os.close(sentinel)
    fd_ready = preserve_ready(evidence / 'scratch/control.process.fd_probe.ready.json',
        evidence, fd_case['case_id'], 'control')
    fd_absence = assert_independent_absence(fd_ready, fd_case['case_id'], 'control')
    commands.append(command)
    files.extend([*rows, fd_ready['file']])
    observed = json.loads(bytes.fromhex(response['data']['facts']['stdout_hex']))
    require(observed == {'inherited': False} and response['data']['class'] == 'exited' and
        response['data']['facts']['returncode'] == 0 and
        response['data']['facts']['cleanup']['complete'], 'b2_fd_sentinel_inherited')
    families['PROCESS-GROUP'] = dict(duration_s=time.monotonic() - started,
        positive_case_ids=['control.process.env_secret', 'control.process.fd_probe'],
        negative_case_ids=['process.timeout_descendant_pipe',
            'v2.frame.process.unknown_outcomes.abnormal_exit'], results=results,
        env_secret_absence=env_absence, fd_absence=fd_absence)
    executed = {row['case_id'] for row in results} | {'control.process.env_secret',
        'control.process.fd_probe'}
    require(executed == set(families['PROCESS-GROUP']['positive_case_ids'] +
        families['PROCESS-GROUP']['negative_case_ids']), 'b2_group_execution_ids')
    for name, family in families.items():
        require(family['duration_s'] < 10, 'b2_l0_family_budget:' + name)
    return families, commands, files


def copy_minimal_rust_workspace(destination):
    original = ROOT / 'v25/rust'
    shutil.copytree(original, destination, ignore=shutil.ignore_patterns('target', '__pycache__'))
    rows = []
    for path in sorted(destination.rglob('*')):
        require(not path.is_symlink(), 'b2_mutant_workspace_symlink')
        if path.is_file():
            path.chmod(0o600)
            rows.append(dict(path=path.relative_to(destination).as_posix(),
                size=path.stat().st_size, sha256=sha256(path.read_bytes())))
        elif path.is_dir():
            path.chmod(0o700)
    destination.chmod(0o700)
    return rows


def build_mutant_driver(name, root, build_record, evidence):
    source = root / 'source'
    target = root / 'target'
    argv = [TOOLBIN / 'cargo', 'test', '--manifest-path', source / 'Cargo.toml',
        '-p', 'pg-agent-pump', '--test', 'b2_contract_driver', '--no-run',
        '--no-default-features', '--features', 'gate-fake', '--locked', '--offline']
    cwd = Path(tempfile.mkdtemp(prefix='v25-b2-mutant-cargo-', dir='/private/tmp'))
    os.chmod(cwd, 0o700)
    try:
        command, stdout, stderr = run_command('b2-mutant-' + name + '-no-run', argv,
            child_env(evidence, cargo=dict(home=(ROOT / CACHE_HOME_REL).resolve(), target=target)),
            cwd=cwd, timeout=600)
    finally:
        cwd.rmdir()
    require_command(command, 'b2_mutant_build:' + name)
    matches = re.findall(rb'Executable tests/b2_contract_driver\.rs \(([^)]+)\)', stdout + stderr)
    require(len(matches) == 1, 'b2_mutant_driver_unique:' + name)
    driver = Path(matches[0].decode()).resolve()
    require(driver.is_file() and driver.is_relative_to(target), 'b2_mutant_driver_path')
    listed, listing, _ = run_command('b2-mutant-' + name + '-list', [driver, '--list'],
        child_env(evidence), timeout=30)
    require_command(listed, 'b2_mutant_list')
    require(listing.count(b'b2_contract_stream: test') == 1, 'b2_mutant_stream_selector')
    record = dict(build_record, driver=dict(build_record['driver'], path=str(driver),
        sha256=sha256(driver.read_bytes()), size=driver.stat().st_size))
    return record, [command, listed], tree_usage(target)


def run_mutants(build_record, profile, evidence):
    cases = {case['case_id']: case for case in all_execution_cases(profile)}
    proofs, commands, files = [], [], []
    # Baseline must pass before any semantic mutant is meaningful.
    for name, anchor in profile['mutant_anchors'].items():
        selected = [cases[anchor['discriminant']], *[cases[cid] for cid in anchor['positive_case_ids']]]
        if name == 'b2_stdout_limit_off_by_one':
            _, cmds, rows = replay_process(selected, build_record, evidence, 0)
        else:
            _, cmds, rows = replay_wire(selected, build_record, evidence, 0,
                'mutant-baseline-' + name)
        commands.extend(cmds)
        files.extend(rows)
    cache = (ROOT / CACHE_HOME_REL).resolve()
    packages = package_rows(tomllib.loads((ROOT / 'v25/rust/Cargo.lock').read_text()))
    before_cache = cache_snapshot(cache, packages)
    for name, anchor in profile['mutant_anchors'].items():
        root = evidence / 'mutants' / name
        root.mkdir(parents=True, mode=0o700)
        root.parent.chmod(0o700)
        require(free_bytes(root) >= BUDGETS['global_free_floor_bytes'], 'b2_mutant_free_floor:' + name)
        copied = copy_minimal_rust_workspace(root / 'source')
        original = copy_minimal_rust_workspace(root / 'original')
        require(copied == original, 'b2_mutant_copy_identity:' + name)
        relative = Path(anchor['source'])
        original_path = root / 'original' / relative
        path = root / 'source' / relative
        before_text = original_path.read_text()
        require(before_text == path.read_text() and before_text.count(anchor['before']) == 1,
            'b2_mutant_anchor_not_unique:' + name)
        mutated = before_text.replace(anchor['before'], anchor['after'], 1)
        require(mutated != before_text and mutated.count(anchor['after']) == 1,
            'b2_mutant_replacement_shape:' + name)
        path.write_text(mutated)
        require((root / 'source/Cargo.lock').read_bytes() == (ROOT / 'v25/rust/Cargo.lock').read_bytes(),
            'b2_mutant_lock_drift')
        target = root / 'target'
        try:
            mutant_build, build_commands, target_usage = build_mutant_driver(
                name, root, build_record, evidence)
            commands.extend(build_commands)
            detections = []
            for seed in L2_SEEDS:
                seed_evidence = root / f'seed{seed}'
                seed_evidence.mkdir(mode=0o700)
                for part in ('home', 'xdg', 'tmp', 'scratch'):
                    (seed_evidence / part).mkdir(mode=0o700)
                discriminant = cases[anchor['discriminant']]
                if name == 'b2_stdout_limit_off_by_one':
                    rust, reference, cmds, rows = run_process_raw(discriminant, mutant_build,
                        seed_evidence, seed, f'{name}-seed{seed}-discriminant')
                    expected_class = 'exited'
                    actual_class = rust['data']['class']
                    require(reference['data']['class'] == expected_class and
                        actual_class == 'interrupted' and rust['data']['reason'] == 'stdout_limit',
                        'b2_mutant_stdout_direction')
                else:
                    rust, reference, cmds, rows = run_pair_raw(discriminant, mutant_build,
                        seed_evidence, seed, f'{name}-seed{seed}-discriminant')
                    expected_class = 'success' if name == 'b2_v1_require_terminal_lf' else 'bad_frame'
                    actual_class = 'bad_frame' if name == 'b2_v1_require_terminal_lf' else 'success'
                    require(reference['data']['classification'] == expected_class and
                        rust['data']['classification'] == actual_class,
                        'b2_mutant_wire_direction:' + name)
                commands.extend(cmds)
                files.extend(rows)
                if name == 'b2_stdout_limit_off_by_one':
                    require(process_common(rust) != process_common(reference),
                        'b2_mutant_not_detected:' + name)
                else:
                    require(rust != reference, 'b2_mutant_not_detected:' + name)
                detections.append(dict(seed=seed, case_id=anchor['discriminant'],
                    reference=expected_class, mutant=actual_class, detected=True))
                positives = [cases[cid] for cid in anchor['positive_case_ids']]
                if name == 'b2_stdout_limit_off_by_one':
                    _, cmds, rows = replay_process(positives, mutant_build, seed_evidence, seed)
                else:
                    _, cmds, rows = replay_wire(positives, mutant_build, seed_evidence, seed,
                        f'{name}-seed{seed}-positives')
                commands.extend(cmds)
                files.extend(rows)
            proofs.append(dict(name=name, detected=True, detections=detections,
                positive_case_ids=anchor['positive_case_ids'], positive_passed=True,
                anchor=dict(source=anchor['source'], before=anchor['before'],
                    after=anchor['after'], replacement_count=1),
                target_usage=target_usage))
        finally:
            if target.exists():
                shutil.rmtree(target)
        require(not target.exists() and free_bytes(root) >= BUDGETS['global_free_floor_bytes'],
            'b2_mutant_target_or_free:' + name)
        after_cache = cache_snapshot(cache, packages)
        drift = cache_after_equal(before_cache, after_cache)
        before_cache = after_cache
        proofs[-1]['cache_drift_paths'] = drift
        proofs[-1]['target_removed'] = True
    return proofs, commands, files


def replay(evidence, build_record, seed, case_ids):
    started = time.monotonic()
    profile = load_profile()
    cases = {case['case_id']: case for case in all_execution_cases(profile)}
    selected_ids = list(cases) if not case_ids else case_ids
    require(len(set(selected_ids)) == len(selected_ids) and
        all(case_id in cases for case_id in selected_ids), 'b2_case_selector')
    selected = [cases[case_id] for case_id in selected_ids]
    full = not case_ids
    require(not full or len(selected) == 107, 'b2_full_l1_membership')
    wire = [case for case in selected if case['request'] is not None]
    process = [case for case in selected if case['request'] is None]
    require(not full or (len(wire) == 99 and len(process) == 8), 'b2_full_l1_roles')
    wire_results, wire_commands, wire_files = replay_wire(wire, build_record, evidence, seed)
    process_results, process_commands, process_files = replay_process(process, build_record, evidence, seed)
    results = [*wire_results, *process_results]
    result_file = write_json(evidence / 'replay-results.json', results)
    duration = time.monotonic() - started
    scratch = tree_usage(evidence)
    require(duration < 600 and scratch['logical_bytes'] < 2 * GIB and
        scratch['allocated_bytes'] < 2 * GIB, 'b2_l1_resource_budget')
    commands = [*wire_commands, *process_commands]
    files = [*wire_files, *process_files, result_file]
    return dict(format='v25-b2-replay-receipt-dev', v=1, stage='B2',
        layer='E2_FULL_L1' if full else 'E1_MINIMAL', outcome='pass', exit_code=0,
        b2_acceptance=False, seed=seed, duration_s=duration,
        selected_case_ids=selected_ids,
        counts=dict(selected=len(selected), typed_equal=len(results),
            wire_typed_equal=len(wire_results), process_typed_equal=len(process_results),
            process_os_witness=len(process_results),
            zero_spawn_preflight=sum(case['role'] == 'zero_spawn_preflight' for case in wire),
            top_level=46, nested=64, execution_members=107,
            full_l1_executed=len(results) if full else 0),
        build_record_sha256=sha256(Path(build_record['evidence_dir'], 'build-record.json').read_bytes()),
        manifest_sha256=build_record['manifest_sha256'],
        fixture_generator_sha256=build_record['fixture']['generator']['sha256'],
        fixture_script_sha256=build_record['fixture']['script']['sha256'],
        commands=commands, result_files=files, results=results,
        full_l1_complete=full, budget_high_water=dict(scratch=scratch, seconds=duration),
        free_bytes_after=free_bytes(evidence),
        not_run=['controls', 'native', 'mutants', 'lifecycle', 'L2'])


LIFECYCLE_RECEIPT_FIELDS = frozenset((
    'format', 'v', 'stage', 'layer', 'outcome', 'exit_code', 'b2_acceptance',
    'candidate_kind', 'manifest_sha256', 'build_record_path', 'build_record_sha256',
    'source_head', 'driver_sha256', 'fixture_generator_sha256', 'fixture_script_sha256',
    'fixture', 'request_file', 'response_file', 'process', 'birth',
    'independent_absence', 'rss', 'duration_s', 'commands', 'budget_high_water',
    'free_bytes_after', 'not_run'))


def validate_lifecycle_receipt_binding(receipt, build_record, receipt_path=None):
    require(set(receipt) == set(LIFECYCLE_RECEIPT_FIELDS), 'b2_lifecycle_receipt_fields')
    build_path = Path(build_record['evidence_dir']) / 'build-record.json'
    require(receipt.get('format') == 'v25-b2-lifecycle-receipt' and
        receipt.get('outcome') == 'pass' and receipt.get('exit_code') == 0 and
        receipt.get('b2_acceptance') is False and
        receipt.get('candidate_kind') == build_record['candidate_kind'] and
        receipt.get('manifest_sha256') == build_record['manifest_sha256'] and
        receipt.get('build_record_path') == str(build_path) and
        receipt.get('build_record_sha256') == sha256(build_path.read_bytes()) and
        receipt.get('source_head') == build_record['source_control']['commit'] and
        receipt.get('driver_sha256') == build_record['driver']['sha256'] and
        receipt.get('fixture_generator_sha256') == build_record['fixture']['generator']['sha256'] and
        receipt.get('fixture_script_sha256') == build_record['fixture']['script']['sha256'],
        'b2_lifecycle_receipt_binding')
    process = receipt['process']
    require(type(process) is dict and process.get('class') == 'interrupted' and
        process.get('reason') == 'timeout' and process.get('timed_out') is True and
        process.get('returncode') is None and process.get('signal') == 9 and
        type(process.get('cleanup')) is dict and
        process['cleanup'].get('complete') is True and
        process['cleanup'].get('deadline_expired') is False and
        process['cleanup'].get('direct_child_reaped') is True and
        process['cleanup'].get('stdout_eof') is True and
        process['cleanup'].get('stderr_eof') is True and
        process['cleanup'].get('group_kill_attempted') is True and
        process['cleanup'].get('group_gone') is True, 'b2_lifecycle_receipt_witness')
    absence = receipt['independent_absence']
    require(type(absence) is dict and absence.get('group_absent') is True and
        absence.get('descendant_absent') is not False and
        absence.get('external_rescue') is False, 'b2_lifecycle_receipt_absence')
    rss = receipt['rss']
    require(type(rss) is dict and rss.get('unit') == 'bytes' and
        rss.get('at_least_one_pid_sampled') is True and
        rss.get('rusage_children_used') is False and
        rss.get('method') in ('proc_pid_rusage', 'ps -o rss=') and
        type(rss.get('per_process')) is list and rss['per_process'] and
        all(type(row) is dict and row.get('samples', 0) > 0 and
            row.get('max_bytes', 0) > 0 and row.get('pid', 0) > 1
            for row in rss['per_process']), 'b2_lifecycle_receipt_rss')
    require(type(receipt.get('duration_s')) in (int, float) and
        0 < receipt['duration_s'] < BUDGETS['l3_seconds_inclusive'],
        'b2_lifecycle_receipt_budget')
    if receipt_path is not None:
        require(Path(receipt_path).name == 'lifecycle-receipt.json',
            'b2_lifecycle_receipt_path')
    return True



def synthetic_lifecycle_receipt(build_record):
    """Full closed-shape synthetic lifecycle receipt bound to the given record;
    used by the fake-suite binding pairs and by the C6/C7 synthetic probes."""
    return dict(format='v25-b2-lifecycle-receipt', v=1, stage='B2',
        layer='L3_LIFECYCLE', outcome='pass', exit_code=0, b2_acceptance=False,
        candidate_kind=build_record['candidate_kind'],
        manifest_sha256=build_record['manifest_sha256'],
        build_record_path=str(Path(build_record['evidence_dir']) / 'build-record.json'),
        build_record_sha256=sha256(Path(build_record['evidence_dir'],
            'build-record.json').read_bytes()),
        source_head=build_record['source_control']['commit'],
        driver_sha256=build_record['driver']['sha256'],
        fixture_generator_sha256=build_record['fixture']['generator']['sha256'],
        fixture_script_sha256=build_record['fixture']['script']['sha256'],
        fixture=dict(
            generator=dict(path=build_record['fixture']['generator']['path'],
                sha256=build_record['fixture']['generator']['sha256']),
            script=dict(path=build_record['fixture']['script']['path'],
                sha256=build_record['fixture']['script']['sha256']),
            behavior='descendant_hold_both_pipes',
            payload=dict(path=build_record['fixture']['behavior_manifest']['path'],
                sha256=build_record['fixture']['behavior_manifest']['sha256']),
            python=dict(path=build_record['fixture']['python_executable']['path'],
                sha256=build_record['fixture']['python_executable']['sha256'])),
        request_file=dict(path='evidence/lifecycle.requests.jsonl', size=512,
            sha256='f' * 64),
        response_file=dict(path='evidence/lifecycle.rust.jsonl', size=512,
            sha256='e' * 64),
        process=dict(**{'class': 'interrupted'}, reason='timeout',
            returncode=None, signal=9, timed_out=True, wall_ms=1004,
            cleanup=dict(complete=True, deadline_expired=False,
                direct_child_reaped=True, stdout_eof=True, stderr_eof=True,
                group_kill_attempted=True, group_gone=True)),
        birth=dict(pid=4242, pgid=4242, descendant_pid=4243,
            descendant_pgid=4242, stage='descendant_birth_registered',
            behavior='descendant_hold_both_pipes'),
        independent_absence=dict(group_absent=True, descendant_absent=True,
            external_rescue=False),
        rss=dict(method='proc_pid_rusage', unit='bytes',
            per_process=[dict(pid=4242, samples=12, max_bytes=8388608,
                method='proc_pid_rusage')],
            at_least_one_pid_sampled=True, sampled_ps_rss=False,
            rusage_children_used=False),
        duration_s=1.234, commands=[],
        budget_high_water=dict(seconds=1.234, scratch=dict(files=0,
            logical_bytes=0, allocated_bytes=0), rss_peak_bytes=8388608),
        free_bytes_after=5368709120, not_run=['L2'])


CANDIDATE_COMPARISON_SITES = 6  # registered sites (C8 tripwire):
                                # verify_source_control branch + kind-consistency
                                # require, candidate_sim_drill positive chain,
                                # run_l2 acceptance, suite C7 opposite selection,
                                # drill opposite selection
KIND_FLIP_SITES = 4             # registered flip sites (C8 tripwire): suite C7
                                # two flips + drill two flips, all via the
                                # opposite-kind idiom


def candidate_sim_drill():
    """C6 (adjudication untitled-69DFC4 item 3.4): simulated candidate drill in
    a scratch git repo outside the worktree. No CLI/env switches; the same
    audit/verify/admission entry functions run with injected root and constants
    (defaults are the real pins); no cargo/process/PG executes, the worktree is
    untouched (invariance guarded) and the scratch is deleted afterwards."""
    read_env = dict(os.environ, GIT_OPTIONAL_LOCKS='0')
    worktree_guard = dict(
        head=git_run(['rev-parse', 'HEAD'], env=read_env),
        refs=git_run(['for-each-ref', '--format=%(refname) %(objectname)'],
            env=read_env),
        index=sha256(Path(git_run(['rev-parse', '--git-path', 'index'],
            env=read_env)).read_bytes()))
    require(git_run(['rev-parse', '--show-toplevel'], env=read_env) == str(ROOT),
        'c6_worktree_root')
    scratch = Path(tempfile.mkdtemp(prefix='v25-b2-c6-drill-', dir='/private/tmp'))
    require(not scratch.is_relative_to(ROOT), 'c6_scratch_outside_worktree')
    outcomes = {}
    try:
        os.chmod(scratch, 0o700)
        env = {key: value for key, value in os.environ.items()
            if key not in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE')}
        env.update(GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_NOSYSTEM='1')

        def git(*arguments):
            argv = ['/usr/bin/git', '-c', 'user.name=drill', '-c',
                'user.email=drill@local', *arguments]
            result = subprocess.run(argv, cwd=scratch, env=env,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
            require(result.returncode == 0, 'c6_git:' + arguments[0])
            return result.stdout.decode().strip()

        def commit(message):
            git('add', '-A')
            git('commit', '-q', '-m', message)

        def expect_reject(call, reason):
            try:
                call()
            except (ContractError, Unverified) as error:
                require(reason in str(error),
                    'c6_wrong_reason:' + reason + ':' + str(error)[:120])
                return True
            raise ContractError('c6_not_rejected:' + reason)

        git('init', '-q', '-b', 'drill')
        (scratch / 'closure.txt').write_bytes(b'closure-base\n')
        (scratch / 'keep.txt').write_bytes(b'keep-base\n')
        (scratch / 'sig.txt').write_bytes(b'drill-signature\n')
        (scratch / 'doc.txt').write_bytes(b'drill-doc\n')
        commit('base')
        base = git('rev-parse', 'HEAD')
        (scratch / 'alpha.txt').write_bytes(b'alpha-wip1\n')
        (scratch / 'beta.txt').write_bytes(b'beta-wip1\n')
        (scratch / 'keep.txt').write_bytes(b'keep-wip1\n')
        commit('wip1')
        wip1 = git('rev-parse', 'HEAD')
        (scratch / 'alpha.txt').write_bytes(b'alpha-wip2\n')
        commit('wip2')
        wip2 = git('rev-parse', 'HEAD')
        (scratch / 'alpha.txt').write_bytes(b'alpha-wip3\n')
        commit('wip3')
        wip3 = git('rev-parse', 'HEAD')
        (scratch / 'alpha.txt').write_bytes(b'alpha-head\n')
        commit('head')
        head = git('rev-parse', 'HEAD')
        (scratch / 'drill-manifest.json').write_bytes(b'{}\n')
        require(git('rev-parse', '--show-toplevel') == str(scratch),
            'c6_scratch_toplevel')
        tables = dict(
            wip1_paths=[['A', 'alpha.txt'], ['A', 'beta.txt'], ['M', 'keep.txt']],
            wip2_segment=[('100644', '100644', 'M', 'alpha.txt')],
            wip3_segment=[('100644', '100644', 'M', 'alpha.txt')],
            head_diff=[('100644', '100644', 'M', 'alpha.txt')])
        signature = (base, 'sig.txt', sha256(b'drill-signature\n'),
            'doc.txt', sha256(b'drill-doc\n'))

        def audit(**overrides):
            parameters = dict(root=scratch, env=env, branch='drill', base=base,
                wip1=wip1, wip2=wip2, wip3=wip3, clean_subtree='.',
                manifest_rel='drill-manifest.json', signature=signature, **tables)
            parameters.update(overrides)
            return source_control_audit(**parameters)

        kind, record, failures = audit()
        require(kind == 'candidate' and not failures,
            'c6_positive_chain:' + ','.join(failures))
        outcomes['positive_chain'] = True
        outcomes['R5_blob_excluded'] = not [f for f in failures if f.startswith('R5')]
        outcomes['R1_negative'] = 'R1_branch' in audit(branch='wrong')[2]
        outcomes['R2_count_two'] = 'R2_four_linear_commits' in audit(base=wip2)[2]
        outcomes['R2_count_three'] = 'R2_four_linear_commits' in audit(base=wip1)[2]
        outcomes['R2_order_swap'] = 'R2_commit_order' in \
            audit(wip1=wip2, wip2=wip1)[2]
        outcomes['R2_abbrev_sha'] = 'R2_commit_order' in audit(wip1=wip1[:8])[2]
        outcomes['R3_head_prior'] = 'R3_head_beyond_priors' in audit(wip2=head)[2]
        outcomes['R4_negative'] = 'R4_wip1_paths' in \
            audit(wip1_paths=[['A', 'alpha.txt']])[2]
        outcomes['R5_wip2_segment'] = 'R5_wip2_segment' in \
            audit(wip2_segment=[('100644', '100644', 'M', 'beta.txt')])[2]
        outcomes['R5_head_extra_file'] = 'R5_head_segment' in \
            audit(head_diff=[('100644', '100644', 'M', 'alpha.txt'),
                ('100644', '100644', 'M', 'beta.txt')])[2]
        outcomes['R5_head_status_a'] = 'R5_head_segment' in \
            audit(head_diff=[('100000', '100644', 'A', 'alpha.txt')])[2]
        outcomes['R5_head_status_d'] = 'R5_head_segment' in \
            audit(head_diff=[('100644', '000000', 'D', 'alpha.txt')])[2]
        outcomes['R5_head_mode'] = 'R5_head_segment' in \
            audit(head_diff=[('100644', '100755', 'M', 'alpha.txt')])[2]
        outcomes['R6_out_of_set'] = ('R5_head_segment' in
            audit(head_diff=[('100644', '100644', 'M', 'new-file.txt')])[2] and
            'R6_segment_union' in
            audit(head_diff=[('100644', '100644', 'M', 'new-file.txt')])[2])
        outcomes['R9_negative'] = 'R9_signature_blob:sig.txt' in \
            audit(signature=(base, 'sig.txt', '0' * 64, 'doc.txt',
                sha256(b'drill-doc\n')))[2]
        (scratch / 'second-untracked.txt').write_bytes(b'x\n')
        outcomes['R8_second_untracked'] = 'R8_v25_clean' in audit()[2]
        (scratch / 'second-untracked.txt').unlink()
        git('add', 'drill-manifest.json')
        outcomes['R7_negative'] = 'R7_index_empty' in audit()[2]
        git('reset', '-q')
        require(not audit()[2], 'c6_chain_restored:' + ','.join(audit()[2]))
        # verify half: the scratch candidate manifest is accepted as-is, and
        # the admission functions take the prefab candidate record to their
        # admission edges only (no process/cargo/PG ever starts).
        closure_row = dict(path='closure.txt', commit=base,
            blob=git('rev-parse', f'{base}:closure.txt'),
            size=(scratch / 'closure.txt').stat().st_size,
            sha256=sha256((scratch / 'closure.txt').read_bytes()),
            authority='c6 drill closure')
        scratch_manifest = dict(source_control=dict(record,
            reference_closure=[closure_row]))
        verify_source_control(scratch_manifest, root=scratch, env=env, base=base,
            branch='drill', audit=lambda: (kind, record, failures),
            closure_paths=['closure.txt'])
        outcomes['verify_positive'] = True
        prefab = dict(format='v25-b2-build-record', candidate_kind='candidate',
            manifest_sha256='0' * 64, source_control=record,
            evidence_dir=str(scratch), driver=dict(sha256='0' * 64),
            fixture=dict(generator=dict(path='generator', sha256='0' * 64),
                script=dict(path='script', sha256='0' * 64), payloads={},
                behavior_manifest=dict(path='manifest', sha256='0' * 64),
                python_executable=dict(path='python', sha256='0' * 64)))
        (scratch / 'build-record.json').write_bytes(canonical(prefab) + b'\n')
        receipt = synthetic_lifecycle_receipt(prefab)
        validate_lifecycle_receipt_binding(receipt, prefab,
            receipt_path=scratch / 'lifecycle-receipt.json')
        outcomes['c7_binding_positive'] = True
        opposite = 'development' if prefab['candidate_kind'] == 'candidate' else 'candidate'
        expect_reject(lambda: validate_lifecycle_receipt_binding(
            dict(receipt, candidate_kind=opposite), prefab),
            'b2_lifecycle_receipt_binding')
        expect_reject(lambda: validate_lifecycle_receipt_binding(receipt,
            dict(prefab, candidate_kind=opposite)), 'b2_lifecycle_receipt_binding')
        expect_reject(lambda: controls_lifecycle(scratch, dict(fixture=None)),
            'b2_lifecycle_fixture_binding')
        expect_reject(lambda: run_l2(scratch, prefab,
            scratch / 'missing-lifecycle-receipt.json'),
            'b2_l2_lifecycle_receipt_unavailable')
        outcomes['c7_admissions'] = True
        # chain-shape negatives last (they pollute the chain, no restore needed).
        (scratch / 'alpha.txt').write_bytes(b'alpha-wip4\n')
        commit('wip4')
        outcomes['R2_count_five'] = 'R2_four_linear_commits' in audit()[2]
        (scratch / 'branch.txt').write_bytes(b'side\n')
        git('checkout', '-q', '-b', 'side')
        commit('side')
        git('checkout', '-q', 'drill')
        git('merge', '-q', '--no-ff', 'side', '-m', 'merged')
        outcomes['R2_merge'] = 'R2_four_linear_commits' in audit()[2]
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    guard_after = dict(
        head=git_run(['rev-parse', 'HEAD'], env=read_env),
        refs=git_run(['for-each-ref', '--format=%(refname) %(objectname)'],
            env=read_env),
        index=sha256(Path(git_run(['rev-parse', '--git-path', 'index'],
            env=read_env)).read_bytes()))
    require(worktree_guard == guard_after, 'c6_worktree_invariance')
    return outcomes


def run_fake_child_suite(build_record, profile, evidence):
    started = time.monotonic()
    results = []
    cases = {case['case_id']: case for case in all_execution_cases(profile)}
    good_case = cases['wire.v2.valid']
    good_rust, good_reference, _, _ = run_pair_raw(good_case, build_record, evidence, 0,
        'fake-good-response')
    good = good_reference
    good_raw = canonical(good) + b'\n'

    def reject(reason, function):
        try:
            function()
        except Exception as error:
            if reason is not None and reason not in str(error):
                raise ContractError('b2_fake_wrong_rejection:' + str(reason) + ':' + str(error)) from error
            return dict(type=type(error).__name__, reason=str(error)[:500])
        raise ContractError('b2_fake_negative_not_rejected:' + str(reason))

    def detect(condition, reason):
        if not condition:
            raise ContractError(reason)
        return reason

    def pair_detect(name, positive, negative, evidence=None, kind='negative_control'):
        case_started = time.monotonic()
        positive()
        outcome = negative()
        results.append(dict(name=name, kind=kind, positive=True, negative_detected=True,
            rejection=evidence or (outcome if isinstance(outcome, str) else 'observed'),
            duration_s=time.monotonic() - case_started))

    def pair(name, positive, negative, reason):
        case_started = time.monotonic()
        positive()
        observed = reject(reason, negative)
        results.append(dict(name=name, positive=True, negative_detected=True,
            rejection=observed, duration_s=time.monotonic() - case_started))

    def rows_file(name, rows):
        path = evidence / 'scratch' / (name + '.jsonl')
        private_write(path, b''.join(rows))
        return path

    pair('missing_member',
        lambda: read_responses(rows_file('fake-missing-positive', [good_raw]), [good_case]),
        lambda: read_responses(rows_file('fake-missing-negative', []), [good_case]),
        'b2_missing_response')
    pair('duplicate_member',
        lambda: read_responses(rows_file('fake-duplicate-positive', [good_raw]), [good_case]),
        lambda: read_responses(rows_file('fake-duplicate-negative', [good_raw, good_raw]), [good_case]),
        'b2_response_membership')
    wrong = deepcopy(good)
    wrong['case_id'] = 'fake.wrong.selector'
    pair('wrong_selector',
        lambda: read_responses(rows_file('fake-selector-positive', [good_raw]), [good_case]),
        lambda: read_responses(rows_file('fake-selector-negative', [canonical(wrong) + b'\n']), [good_case]),
        'b2_response_membership')
    drift = deepcopy(good)
    del drift['data']['decoded_j_hex']
    pair('schema_drift',
        lambda: validate_response(good_case['request'], good),
        lambda: validate_response(good_case['request'], drift),
        'b2_success_data_fields')
    bad_pin = dict(path=PLAN, size=PIN_LOG[PLAN]['size'], sha256='0' * 64)
    pair('pin_drift', lambda: pinned(PIN_LOG[PLAN]), lambda: pinned(bad_pin), 'b2_private_input_drift')
    collision = evidence / 'scratch/fake-collision'
    private_write(collision, b'x')
    pair('budget_write_failure', lambda: private_write(evidence / 'scratch/fake-fresh', b'x'),
        lambda: private_write(collision, b'x'), 'b2_evidence_write_path')
    pair('receipt_readback',
        lambda: finalize(evidence / 'fake-receipt-positive.json', dict(b2_acceptance=False)),
        lambda: finalize(evidence / 'fake-receipt-negative.json', dict(b2_acceptance=True)),
        'b2_e1_acceptance_forbidden')

    def parent_interrupt():
        timer = threading.Timer(0.05, lambda: os.kill(os.getpid(), signal.SIGINT))
        timer.start()
        try:
            run_command('fake-parent-sigint', ['/usr/bin/python3', '-c', 'import time;time.sleep(5)'],
                child_env(evidence), timeout=5)
        finally:
            timer.cancel()
    pair('parent_sigint', lambda: require_command(run_command('fake-parent-positive',
        ['/usr/bin/true'], child_env(evidence), timeout=5)[0], 'fake_parent_positive'),
        parent_interrupt, 'b2_parent_interrupted')
    pair_detect('term_escalation',
        lambda: require_command(run_command('fake-term-positive', ['/usr/bin/true'],
            child_env(evidence), timeout=5)[0], 'fake_term_positive'),
        lambda: (lambda record: detect('SIGKILL' in record['signals'],
            'b2_fake_expected_kill'))(run_command('fake-term-escalation',
            ['/usr/bin/python3', '-c', 'import signal,time;signal.signal(signal.SIGTERM,signal.SIG_IGN);time.sleep(5)'],
            child_env(evidence), timeout=1)[0]),
        'b2_fake_expected_kill')
    crash_script = evidence / 'fake-reference-crash.py'
    private_write(crash_script, b'raise SystemExit(2)\n')
    malformed_script = evidence / 'fake-reference-malformed.py'
    private_write(malformed_script, b"import sys\nopen(sys.argv[4],'wb').write(b'not-json\\n')\n")
    missing_script = evidence / 'fake-reference-missing.py'
    private_write(missing_script, b"import sys\nopen(sys.argv[4],'wb').close()\n")

    def fake_reference(script, label):
        request = rows_file(label + '-request', [canonical(good_case['request']) + b'\n'])
        response = evidence / (label + '-response')
        python = next(row['path'] for row in strict_json((ROOT / MANIFEST).read_bytes())['toolchain']
            if row['name'] == 'python_provenance')
        run_reference(request, response, evidence, timeout=30, script=script)
        return read_responses(response, [good_case])
    pair('reference_crash',
        lambda: run_reference(rows_file('fake-reference-crash-positive-request', [canonical(good_case['request']) + b'\n']),
            evidence / 'fake-reference-crash-positive-response', evidence),
        lambda: fake_reference(crash_script, 'fake-reference-crash-negative'),
        'b2_reference_command:b2-reference')
    pair('reference_malformed',
        lambda: run_reference(rows_file('fake-malformed-positive-request', [canonical(good_case['request']) + b'\n']),
            evidence / 'fake-malformed-positive-response', evidence),
        lambda: fake_reference(malformed_script, 'fake-malformed-negative'),
        'Expecting value')
    pair('reference_missing',
        lambda: run_reference(rows_file('fake-missing-reference-positive-request', [canonical(good_case['request']) + b'\n']),
            evidence / 'fake-missing-reference-positive-response', evidence),
        lambda: fake_reference(missing_script, 'fake-missing-reference-negative'),
        'b2_missing_response')
    raw_duplicate = dict(good_case, case_id='fake.v1.duplicate_nan',
        request=classify_request('fake.v1.duplicate_nan', 1,
            b'{"ok":true,"result":"{\\"f\\":NaN}","ok":true}\n'.hex(), 0))
    duplicate_rust, duplicate_reference, _, _ = run_pair_raw(raw_duplicate, build_record, evidence, 0,
        'fake-v1-duplicate-nan')
    typed_equal(duplicate_rust, duplicate_reference)
    require(duplicate_rust['data']['classification'] == 'success' and
        any(node.get('class') == 'nan' for node in duplicate_rust['data']['decoded']['nodes']),
        'b2_v1_nan_projection')
    bad_utf8 = dict(good_case, case_id='fake.v1.bad_utf8',
        request=classify_request('fake.v1.bad_utf8', 1, b'\xff'.hex(), 0))
    utf8_rust, utf8_reference, _, _ = run_pair_raw(bad_utf8, build_record, evidence, 0,
        'fake-v1-bad-utf8')
    typed_equal(utf8_rust, utf8_reference)
    require(utf8_rust['data']['classification'] == 'stdout_not_utf8', 'b2_v1_bad_utf8')
    results.append(dict(name='v1_raw_duplicate_nan_utf8', positive=True,
        negative_detected=True, rejection='duplicate-last-wins/NaN-tagged/stdout_not_utf8', duration_s=0.0))
    pair_detect('output_flooding',
        lambda: require_command(run_command('fake-flood-positive', ['/usr/bin/true'],
            child_env(evidence), timeout=5)[0], 'fake_flood_positive'),
        lambda: (lambda record: detect(record['output_limited'],
            'b2_fake_flood_detected'))(run_command('fake-flood-negative',
            ['/usr/bin/python3', '-c', 'import os;os.write(1,b"x"*2000000)'],
            child_env(evidence), timeout=5, output_limit=1024)[0]),
        'b2_fake_flood_detected')
    pair_detect('cleanup_stall',
        lambda: require_command(run_command('fake-cleanup-positive', ['/usr/bin/true'],
            child_env(evidence), timeout=5)[0], 'fake_cleanup_positive'),
        lambda: (lambda record: detect(record['residual_killed'] and
            not record['parent_timed_out'], 'b2_fake_cleanup_stall'))(
            run_command('fake-cleanup-stall', ['/usr/bin/python3', '-c',
                'import subprocess;subprocess.Popen(["/usr/bin/python3","-c","import time;time.sleep(1)"],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)'],
                child_env(evidence), timeout=5)[0]),
        'b2_fake_cleanup_stall')
    pair('fixture_readiness_failure',
        lambda: preserve_ready(rows_file('fake-ready-positive', [canonical(dict(
            behavior='stdin_not_read_exit0', pid=12345, ppid=1, pgid=12345,
            descendant_pid=None, descendant_pgid=None, stage='direct_birth_registered')) + b'\n']),
            evidence, 'process.stdin.not_read', 'fake-positive'),
        lambda: preserve_ready(evidence / 'scratch/fake-ready-absent', evidence,
            'process.stdin.not_read', 'fake-negative'),
        'b2_fixture_readiness_missing')
    nonexistent = process_case_request(cases['process.stdin.not_read'], build_record, evidence)
    nonexistent['case_id'] = 'fake.spawn.uncertain'
    nonexistent['request']['case_id'] = nonexistent['case_id']
    nonexistent['request']['input']['argv'][0] = '/definitely/not/a/real/executable'
    pair_detect('spawn_uncertain',
        lambda: require(run_rust_only(dict(good_case, request=dict(case_id='fake.spawn.positive',
            op='process.common', input=dict(argv=['/usr/bin/true'], cwd='/private/tmp', env={},
                stdin_hex='', timeout_ms=5000, stdout_limit=65536, stderr_limit=16384,
                known_secret_values=[], excluded_fds=[]))), build_record, evidence, 0,
            'fake-spawn-positive')[0]['data']['class'] == 'exited', 'fake_spawn_positive'),
        lambda: require(run_rust_only(nonexistent, build_record, evidence, 0,
            'fake-spawn-negative')[0]['data']['class'] == 'cleanup_unverified',
            'fake_spawn_uncertain'), kind='product_witness')
    good_process, good_process_reference, _, good_process_files = run_process_raw(
        cases['process.stdout.65536'], build_record, evidence, 0, 'fake-cleanup-good')
    rust_ready = next(row for row in good_process_files if row['path'].endswith('fake-cleanup-good-rust.ready.json'))
    reference_ready = next(row for row in good_process_files if row['path'].endswith('fake-cleanup-good-reference.ready.json'))
    ready_rust = dict(document=strict_json(Path(rust_ready['path']).read_bytes()))
    ready_reference = dict(document=strict_json(Path(reference_ready['path']).read_bytes()))
    assert_process_witness(cases['process.stdout.65536'], good_process, good_process_reference,
        ready_rust, ready_reference, dict(group_absent=True, descendant_absent=None),
        dict(group_absent=True, descendant_absent=None))
    expired = deepcopy(good_process)
    expired['data']['facts']['cleanup']['deadline_expired'] = True
    pair('cleanup_C_expiry',
        lambda: assert_process_witness(cases['process.stdout.65536'], good_process,
            good_process_reference, ready_rust, ready_reference,
            dict(group_absent=True, descendant_absent=None), dict(group_absent=True, descendant_absent=None)),
        lambda: assert_process_witness(cases['process.stdout.65536'], expired,
            good_process_reference, ready_rust, ready_reference,
            dict(group_absent=True, descendant_absent=None), dict(group_absent=True, descendant_absent=None)),
        'b2_process_negative_facts')
    rescue_process = subprocess.Popen(['/usr/bin/python3', '-c',
        'import signal,time;signal.signal(signal.SIGTERM,signal.SIG_IGN);time.sleep(30)'],
        start_new_session=True)
    dead_process = subprocess.Popen(['/usr/bin/true'], start_new_session=True)
    dead_process.wait()
    dead_ready = dict(document=dict(pgid=dead_process.pid, descendant_pid=None))
    try:
        rescue_ready = dict(document=dict(pgid=rescue_process.pid, descendant_pid=None))
        pair('external_rescue',
            lambda: assert_independent_absence(dead_ready, 'fake.rescue.dead', 'fake',
                timeout_s=1),
            lambda: assert_independent_absence(rescue_ready, 'fake.rescue', 'fake', timeout_s=0.1),
            'external_rescue=True')
        rescue_process.wait(timeout=2)
        require(assert_independent_absence(rescue_ready, 'fake.rescue.positive', 'fake',
            timeout_s=1)['group_absent'], 'b2_fake_rescue_cleanup')
    finally:
        try:
            os.killpg(rescue_process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        if rescue_process.returncode is None:
            rescue_process.wait(timeout=2)
    lifecycle = synthetic_lifecycle_receipt(build_record)
    for name, field in (('stale_lifecycle_receipt', 'source_head'),
            ('cross_candidate_lifecycle_receipt', 'manifest_sha256'),
            ('wrong_hash_lifecycle_receipt', 'driver_sha256')):
        bad = deepcopy(lifecycle)
        bad[field] = '0' * len(bad[field])
        pair(name, lambda lifecycle=lifecycle: validate_lifecycle_receipt_binding(lifecycle, build_record),
            lambda bad=bad: validate_lifecycle_receipt_binding(bad, build_record),
            'b2_lifecycle_receipt_binding')
    superseded = evidence / 'scratch/fake-superseded'
    superseded.mkdir(mode=0o700)
    old_vocabulary = deepcopy(build_record)
    old_vocabulary['format'] = 'v25-b2-build-record-dev'
    write_json(superseded / 'build-record.json', old_vocabulary)
    pair('build_record_superseded',
        lambda: require(load_build_record(Path(build_record['evidence_dir']) /
            'build-record.json')['format'] == 'v25-b2-build-record',
            'fake_superseded_positive'),
        lambda: load_build_record(superseded / 'build-record.json'),
        'b2_build_record_format_superseded')

    def expect_rejection(call, reason):
        captured = io.StringIO()
        try:
            with contextlib.redirect_stderr(captured):
                outcome = call()
        except (ContractError, Unverified) as error:
            require(reason in str(error),
                'fake_reachability_wrong_reason:' + reason + ':' + str(error)[:200])
            return
        require(outcome not in (None, 0) and reason in captured.getvalue(),
            'fake_reachability_wrong_reason:' + reason)

    def assert_reachable():
        require(set(PHASE_SCOPE_HANDLERS) == {('prepare', ''), ('replay', ''),
            ('controls', 'preflight'), ('controls', 'lifecycle'), ('l2', '')},
            'b2_handler_table_membership')
        build_path = str(Path(build_record['evidence_dir']) / 'build-record.json')
        expect_rejection(lambda: main(['--phase', 'prepare', '--build-record', build_path,
            '--evidence-dir', str(evidence / 'scratch/fake-prepare-entry')]),
            'b2_build_record_argument')
        expect_rejection(lambda: main(['--phase', 'replay',
            '--evidence-dir', str(evidence / 'scratch/fake-replay-entry')]),
            'b2_build_record_required')
        expect_rejection(lambda: main(['--phase', 'l2', '--seeds', '0,25',
            '--build-record', build_path,
            '--evidence-dir', str(evidence / 'scratch/fake-l2-entry')]), 'b2_l2_contract')
        expect_rejection(lambda: controls_dispatch(evidence, build_record, 'bogus'),
            'b2_controls_scope')
        expect_rejection(lambda: controls_lifecycle(evidence, dict(fixture=None)),
            'b2_lifecycle_fixture_binding')
        expect_rejection(lambda: run_l2(evidence, build_record,
            evidence / 'scratch/fake-lifecycle-receipt.json'),
            'b2_l2_lifecycle_receipt_unavailable')
    case_started = time.monotonic()
    assert_reachable()
    results.append(dict(name='phase_scope_reachability', positive=True,
        negative_detected=True, rejection='five-entries-admission-verified',
        duration_s=time.monotonic() - case_started))

    def candidate_identity_suite():
        # C1: real producer <-> real verifier roundtrip on the live state; the
        # direct regression net for the WIP2 candidate-branch defect.
        verify_source_control(generate_manifest(load_profile()))
        case_started = time.monotonic()
        results.append(dict(name='candidate_identity_roundtrip', positive=True,
            negative_detected=True, rejection='roundtrip-accepted',
            kind='synthetic', duration_s=time.monotonic() - case_started))
        # C2: per-field drift on a synthetic candidate pair must all reject.
        head = git_run(['rev-parse', 'HEAD'])
        current = dict(kind='candidate', base_commit=BASE_COMMIT, branch=BRANCH,
            commit=head, wip_commits=[WIP1_COMMIT, WIP2_COMMIT, WIP3_COMMIT, head],
            wip1_paths=[list(row) for row in WIP1_PATHS],
            wip2_segment=[list(row) for row in WIP2_SEGMENT],
            wip3_segment=[list(row) for row in WIP3_SEGMENT],
            head_diff=[list(row) for row in HEAD_DIFF])
        block = dict(current, reference_closure=[])
        require_candidate_block(block, current)
        for key in sorted(current):
            bad = deepcopy(block)
            value = current[key]
            bad[key] = value + 'x' if isinstance(value, str) else [*value, 'tampered']
            expect_rejection(lambda bad=bad: require_candidate_block(bad, current),
                'b2_candidate_state_drift')
        case_started = time.monotonic()
        results.append(dict(name='candidate_field_drift', positive=True,
            negative_detected=True, rejection='per-key-drift-rejected',
            kind='synthetic', duration_s=time.monotonic() - case_started))
        # C3: key-set cases reject without crashing.
        expect_rejection(lambda: require_candidate_block(
            {k: v for k, v in block.items() if k != 'reference_closure'}, current),
            'b2_candidate_state_drift')
        expect_rejection(lambda: require_candidate_block(
            dict(block, unexpected_extra_key=True), current),
            'b2_candidate_state_drift')
        expect_rejection(lambda: require_candidate_block(
            {k: v for k, v in block.items() if k != 'commit'}, current),
            'b2_candidate_state_drift')
        case_started = time.monotonic()
        results.append(dict(name='candidate_key_sets', positive=True,
            negative_detected=True, rejection='key-set-cases-rejected',
            kind='synthetic', duration_s=time.monotonic() - case_started))
        # C4: closure integrity on the real manifest, codes independent of the
        # candidate comparison.
        document = generate_manifest(load_profile())
        for field, code in (('blob', 'b2_reference_blob_drift'),
                ('sha256', 'b2_reference_byte_drift'), ('size', 'b2_reference_byte_drift')):
            bad = deepcopy(document)
            row = bad['source_control']['reference_closure'][0]
            row[field] = row[field] + 'x' if isinstance(row[field], str) else row[field] + 1
            expect_rejection(lambda d=bad: verify_source_control(d), code)
        bad = deepcopy(document)
        bad['source_control']['reference_closure'][0]['path'] = 'docs/plans/not-real.md'
        expect_rejection(lambda d=bad: verify_source_control(d),
            'b2_reference_closure_membership')
        bad = deepcopy(document)
        del bad['source_control']['reference_closure'][0]
        expect_rejection(lambda d=bad: verify_source_control(d),
            'b2_reference_closure_membership')
        bad = deepcopy(document)
        bad['source_control']['reference_closure'].append(
            deepcopy(bad['source_control']['reference_closure'][0]))
        expect_rejection(lambda d=bad: verify_source_control(d),
            'b2_reference_closure_membership')
        bad = deepcopy(document)
        bad['source_control']['reference_closure'] = []
        expect_rejection(lambda d=bad: verify_source_control(d),
            'b2_reference_closure_rows')
        bad = deepcopy(document)
        bad['source_control']['reference_closure'] = 'not-a-list'
        expect_rejection(lambda d=bad: verify_source_control(d),
            'b2_reference_closure_rows')
        case_started = time.monotonic()
        results.append(dict(name='reference_closure_integrity', positive=True,
            negative_detected=True, rejection='closure-tamper-rejected',
            kind='synthetic', duration_s=time.monotonic() - case_started))
        # C7: kind-direction admission (synthetic receipts/records, admission
        # edges only). Flip to the OPPOSITE kind - state-independent, so the
        # negatives keep discriminating at candidate state as well.
        receipt = synthetic_lifecycle_receipt(build_record)
        opposite = 'development' if build_record['candidate_kind'] == 'candidate' else 'candidate'
        expect_rejection(lambda: validate_lifecycle_receipt_binding(receipt,
            dict(build_record, candidate_kind=opposite)),
            'b2_lifecycle_receipt_binding')
        expect_rejection(lambda: validate_lifecycle_receipt_binding(
            dict(receipt, candidate_kind=opposite), build_record),
            'b2_lifecycle_receipt_binding')
        expect_rejection(lambda: validate_lifecycle_receipt_binding(
            dict(receipt, build_record_path='/definitely/not/the/path'), build_record),
            'b2_lifecycle_receipt_binding')
        case_started = time.monotonic()
        results.append(dict(name='lifecycle_l2_kind_admission', positive=True,
            negative_detected=True, rejection='kind-direction-rejected',
            kind='synthetic', duration_s=time.monotonic() - case_started))
        # C8: comparison-site and flip-site tripwires against the registered
        # counts (state-dependency scan, adjudication follow-up).
        pattern = "== 'candi" + "date'"
        flip_pattern = "candidate_kind=oppo" + "site)"
        source = Path(__file__).read_bytes().decode()
        require(source.count(pattern) == CANDIDATE_COMPARISON_SITES,
            'c8_candidate_comparison_sites')
        require(source.count(flip_pattern) == KIND_FLIP_SITES,
            'c8_kind_flip_sites')
        case_started = time.monotonic()
        results.append(dict(name='candidate_comparison_tripwire', positive=True,
            negative_detected=True, rejection='comparison-sites-registered',
            kind='synthetic', duration_s=time.monotonic() - case_started))
    candidate_identity_suite()
    # C5/C6: simulated candidate drill (R matrix, admissions, invariance).
    case_started = time.monotonic()
    outcomes = candidate_sim_drill()
    require(all(outcomes.values()), 'c6_outcomes:' +
        ','.join(key for key, value in outcomes.items() if not value))
    results.append(dict(name='candidate_r_matrix_simulated', positive=True,
        negative_detected=True, rejection='c5-c6-drill-outcomes-all-expected',
        kind='synthetic', duration_s=time.monotonic() - case_started))
    pair_detect('stderr_boundary',
        lambda: replay_process([control_process_case('control.process.stderr.16384',
            dict(classification='success', limited=False))], build_record, evidence, 0),
        lambda: replay_process([cases['v2.frame.process.unknown_outcomes.stderr_limit']],
            build_record, evidence, 0), kind='product_witness')
    signal_spec = dict(argv=['/usr/bin/python3', '-c',
        'import os,signal;print(\'{"ok":true,"result":{"value":1},"v":2}\', flush=True);os.kill(os.getpid(),signal.SIGTERM)'],
        cwd='/private/tmp', env={}, stdin_hex='', timeout_ms=5000,
        stdout_limit=65536, stderr_limit=16384, known_secret_values=[], excluded_fds=[])
    def assert_fake_signal():
        common = run_rust_only(dict(good_case, request=dict(case_id='fake.signal.common',
            op='process.common', input=signal_spec)), build_record, evidence, 0,
            'fake-signal-common')[0]
        from v24.host import canonical as v24_canonical
        expected = v24_canonical.compact_json({'ok': True, 'result': {'value': 1}, 'v': 2}) + b'\n'
        require(bytes.fromhex(common['data']['facts']['stdout_hex']) == expected and
            common['data']['facts']['signal'] == 15, 'b2_signal_valid_frame')
        interpreted = run_rust_only(dict(good_case, request=dict(case_id='fake.signal.negative',
            op='wire.v2.interpret', input=signal_spec)), build_record, evidence, 0,
            'fake-signal-negative')[0]
        require(interpreted['data']['reason'] == 'abnormal_exit', 'fake_signal_abnormal')

    pair_detect('abnormal_exit_signal',
        lambda: require(run_rust_only(dict(good_case, request=dict(case_id='fake.signal.positive',
            op='wire.v2.interpret', input=dict(argv=['/usr/bin/python3', '-c',
                'print(\'{"ok":true,"v":2,"result":{"value":1}}\')'],
                cwd='/private/tmp', env={}, stdin_hex='', timeout_ms=5000,
                stdout_limit=65536, stderr_limit=16384, known_secret_values=[], excluded_fds=[]))),
            build_record, evidence, 0, 'fake-signal-positive')[0]['data']['classification'] == 'success',
            'fake_signal_positive'),
        assert_fake_signal, kind='product_witness')
    expected_names = {'missing_member', 'duplicate_member', 'wrong_selector', 'schema_drift',
        'pin_drift', 'budget_write_failure', 'receipt_readback', 'parent_sigint',
        'term_escalation', 'reference_crash', 'reference_malformed', 'reference_missing',
        'v1_raw_duplicate_nan_utf8', 'output_flooding', 'cleanup_stall',
        'fixture_readiness_failure', 'spawn_uncertain', 'cleanup_C_expiry', 'external_rescue',
        'stale_lifecycle_receipt', 'cross_candidate_lifecycle_receipt',
        'wrong_hash_lifecycle_receipt', 'stderr_boundary', 'abnormal_exit_signal',
        'build_record_superseded', 'phase_scope_reachability',
        'candidate_identity_roundtrip', 'candidate_field_drift',
        'candidate_key_sets', 'reference_closure_integrity',
        'lifecycle_l2_kind_admission', 'candidate_comparison_tripwire',
        'candidate_r_matrix_simulated'}
    require({row['name'] for row in results} == expected_names and len(results) == 33 and
        all(row['positive'] and row['negative_detected'] for row in results),
        'b2_fake_child_membership')
    return dict(cases=results, duration_s=time.monotonic() - started)


def phase_scratch(parent, name):
    path = parent / name
    path.mkdir(mode=0o700)
    for part in ('home', 'xdg', 'tmp', 'scratch'):
        (path / part).mkdir(mode=0o700)
    return path


def controls_preflight(evidence, build_record):
    started = time.monotonic()
    COMMAND_LOG.clear()
    profile = load_profile()
    families, family_commands, family_files = controls_families(
        build_record, profile, phase_scratch(evidence, 'families'), 0)
    native = run_native_controls(build_record, profile, phase_scratch(evidence, 'native'))
    fake = run_fake_child_suite(build_record, profile, phase_scratch(evidence, 'fake'))
    # C-suite (adjudication untitled-69DFC4) adds two manifest generations and
    # the C6 git drill; measured wall ~15.5s, so the L0 cap is 30s (2x headroom).
    require(fake['duration_s'] < 30, 'b2_fake_child_l0_budget')
    mutants, mutant_commands, mutant_files = run_mutants(
        build_record, profile, phase_scratch(evidence, 'mutants'))
    normalize_evidence_modes(evidence)
    duration = time.monotonic() - started
    usage = tree_usage(evidence)
    require(duration < 600 and usage['logical_bytes'] < 100 * MIB and
        usage['allocated_bytes'] < 100 * MIB and
        free_bytes(evidence) >= BUDGETS['global_free_floor_bytes'], 'b2_controls_resource_budget')
    summary = dict(format='v25-b2-controls-results-dev', v=1,
        families=families, native=native, fake_child=fake, mutants=mutants)
    result_file = write_json(evidence / 'controls-results.json', summary)
    # The global log includes every fake-child and helper command,
    # including commands which ended in an expected rejection.
    commands = list(COMMAND_LOG)
    return dict(format='v25-b2-controls-receipt-dev', v=1, stage='B2', layer='E3_PREFLIGHT',
        outcome='pass', exit_code=0, b2_acceptance=False,
        duration_s=duration, evidence_dir=str(evidence),
        build_record_sha256=sha256(Path(build_record['evidence_dir'], 'build-record.json').read_bytes()),
        manifest_sha256=build_record['manifest_sha256'],
        counts=dict(families=len(families), native_named=len(native['selectors']),
            fake_child=len(fake['cases']), mutants=len(mutants),
            mutant_detections=sum(len(proof['detections']) for proof in mutants)),
        families=families, native=native, fake_child=fake, mutants=mutants,
        commands=commands, result_files=[*family_files, *mutant_files, result_file],
        budget_high_water=dict(seconds=duration, scratch=usage,
            fake_child_seconds=fake['duration_s']),
        free_bytes_after=free_bytes(evidence),
        not_run=['lifecycle', 'L2'])


def stable_response(value):
    """Seed-stable projection: strip PID/timing fields before digesting."""
    stable = deepcopy(value)
    data = stable.get('data')
    if type(data) is dict:
        data.pop('wall_ms', None)
        facts = data.get('facts')
        if type(facts) is dict:
            for key in ('pid', 'pgid', 'wall_ms', 'spawn_elapsed_ms'):
                facts.pop(key, None)
    return stable


def proc_pid_phys_footprint(pid):
    """Per-process resident size (RSS bytes) via proc_pid_rusage flavor 4:
    rusage_info head is uuid[16], user_time, system_time (offsets 0-31), so
    ri_resident_size sits at offset 64 - calibrated against ps -o rss=."""
    require(sys.byteorder == 'little', 'b2_lifecycle_rss_endian')
    libc = ctypes.CDLL(ctypes.util.find_library('c'), use_errno=True)
    buffer = ctypes.create_string_buffer(512)
    try:
        if libc.proc_pid_rusage(ctypes.c_int(int(pid)), ctypes.c_int(4),
                ctypes.byref(buffer)) != 0:
            return None
    except (OSError, AttributeError, ValueError):
        return None
    return int.from_bytes(bytes(buffer.raw[64:72]), 'little')


def ps_rss_bytes(pid):
    """Marked fallback sampler (ps rss KiB -> bytes); never RUSAGE_CHILDREN."""
    try:
        result = subprocess.run(['/bin/ps', '-o', 'rss=', '-p', str(pid)],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False, timeout=5)
    except Exception:
        return None
    text = result.stdout.decode(errors='replace').strip()
    return int(text) * 1024 if text.isdigit() and int(text) > 0 else None


def lifecycle_rss_sampler(ready_path, deadline_at, samples):
    """Poll the readiness file, then per-PID peak via proc_pid_rusage; the
    ps -o rss= fallback only runs when the primary sampled no PID at all."""
    document = None
    while time.monotonic() < deadline_at:
        try:
            path = Path(ready_path)
            if path.is_file():
                document = strict_json(path.read_bytes())
                break
        except Exception:
            document = None
        time.sleep(0.005)
    if document is None:
        return
    pids = [document['pid']]
    if document.get('descendant_pid') is not None:
        pids.append(document['descendant_pid'])
    for method, sampler in (('proc_pid_rusage', proc_pid_phys_footprint),
            ('ps -o rss=', ps_rss_bytes)):
        peaks = {pid: dict(pid=pid, samples=0, max_bytes=None) for pid in pids}
        while time.monotonic() < deadline_at:
            seen = False
            for pid in pids:
                try:
                    value = sampler(pid)
                except Exception:
                    value = None
                if value is None:
                    continue
                seen = True
                peaks[pid]['samples'] += 1
                if peaks[pid]['max_bytes'] is None or value > peaks[pid]['max_bytes']:
                    peaks[pid]['max_bytes'] = value
            if not seen:
                break
            time.sleep(0.02)
        rows = [dict(row, method=method) for row in peaks.values() if row['samples']]
        if rows:
            samples.extend(rows)
            return


def controls_lifecycle(evidence, build_record):
    require(type(build_record) is dict and type(build_record.get('fixture')) is dict and
        build_record['fixture'], 'b2_lifecycle_fixture_binding')
    started = time.monotonic()
    COMMAND_LOG.clear()
    profile = load_profile()
    cases = {case['case_id']: case for case in all_execution_cases(profile)}
    scenario = 'process.timeout_descendant_pipe'
    require(scenario in cases, 'b2_lifecycle_scenario')
    case = cases[scenario]
    spec = process_case_request(case, build_record, evidence)
    request = evidence / 'scratch/lifecycle.requests.jsonl'
    response = evidence / 'lifecycle.rust.jsonl'
    request_row = private_write(request, canonical(spec['request']) + b'\n')
    ready_path = evidence / 'scratch' / (scenario + '.ready.json')
    samples = []
    sampler = threading.Thread(target=lifecycle_rss_sampler,
        args=(ready_path, started + 30, samples), daemon=True)
    sampler.start()
    try:
        command = run_rust_replay(build_record, request, response, evidence, 0,
            'b2-lifecycle-rust', timeout=120)
        sampler.join(timeout=10)
    finally:
        if sampler.is_alive():
            sampler.join(timeout=5)
    ready = preserve_ready(ready_path, evidence, scenario, 'lifecycle')
    absence = assert_independent_absence(ready, scenario, 'lifecycle')
    rust = read_responses(response, [spec])[scenario]
    validate_response(spec['request'], rust)
    facts = rust['data']['facts']
    cleanup = facts['cleanup']
    birth = dict(pid=ready['document']['pid'], pgid=ready['document']['pgid'],
        descendant_pid=ready['document']['descendant_pid'],
        descendant_pgid=ready['document']['descendant_pgid'],
        stage=ready['document']['stage'], behavior=ready['document']['behavior'])
    witness = dict(**{'class': rust['data']['class']}, reason=rust['data']['reason'],
        returncode=facts['returncode'], signal=facts['signal'], timed_out=facts['timed_out'],
        wall_ms=facts['wall_ms'],
        cleanup=dict(complete=cleanup['complete'], deadline_expired=cleanup['deadline_expired'],
            direct_child_reaped=cleanup['direct_child_reaped'], stdout_eof=cleanup['stdout_eof'],
            stderr_eof=cleanup['stderr_eof'], group_kill_attempted=cleanup['group_kill_attempted'],
            group_gone=cleanup['group_gone']))
    require(witness['class'] == 'interrupted' and witness['reason'] == 'timeout' and
        witness['timed_out'] and witness['returncode'] is None and witness['signal'] == 9 and
        witness['cleanup']['complete'] and not witness['cleanup']['deadline_expired'] and
        witness['cleanup']['direct_child_reaped'] and witness['cleanup']['stdout_eof'] and
        witness['cleanup']['stderr_eof'] and witness['cleanup']['group_kill_attempted'] and
        witness['cleanup']['group_gone'] and
        facts['pid'] == birth['pid'] and facts['pgid'] == birth['pgid'] and
        spec['request']['input']['timeout_ms'] <= witness['wall_ms'] <=
        spec['request']['input']['timeout_ms'] + 5250 and
        absence['group_absent'] and absence['descendant_absent'] is not False and
        absence['external_rescue'] is False and
        not facts['panicked'] and not facts['io_error'] and not facts['spawn_uncertain'] and
        not facts['spawn_join_failed'] and not facts['cancelled'], 'b2_lifecycle_witness')
    if not samples:
        raise Unverified('b2_lifecycle_rss_unverified')
    sampled_ps = any(row['method'] == 'ps -o rss=' for row in samples)
    rss = dict(method='ps -o rss=' if sampled_ps else 'proc_pid_rusage', unit='bytes',
        per_process=sorted(samples, key=lambda row: row['pid']),
        at_least_one_pid_sampled=True, sampled_ps_rss=sampled_ps,
        rusage_children_used=False)
    fixture = build_record['fixture']
    payload = fixture['payloads'].get(PROCESS_BEHAVIORS[scenario], fixture['behavior_manifest'])
    duration = time.monotonic() - started
    usage = tree_usage(evidence)
    require(duration < BUDGETS['l3_seconds_inclusive'] and
        free_bytes(evidence) >= BUDGETS['global_free_floor_bytes'], 'b2_lifecycle_budget')
    normalize_evidence_modes(evidence)
    return dict(format='v25-b2-lifecycle-receipt', v=1, stage='B2', layer='L3_LIFECYCLE',
        outcome='pass', exit_code=0, b2_acceptance=False,
        candidate_kind=build_record['candidate_kind'],
        manifest_sha256=build_record['manifest_sha256'],
        build_record_path=str(Path(build_record['evidence_dir']) / 'build-record.json'),
        build_record_sha256=sha256(Path(build_record['evidence_dir'],
            'build-record.json').read_bytes()),
        source_head=build_record['source_control']['commit'],
        driver_sha256=build_record['driver']['sha256'],
        fixture_generator_sha256=fixture['generator']['sha256'],
        fixture_script_sha256=fixture['script']['sha256'],
        fixture=dict(generator=dict(path=fixture['generator']['path'],
            sha256=fixture['generator']['sha256']),
            script=dict(path=fixture['script']['path'], sha256=fixture['script']['sha256']),
            behavior=PROCESS_BEHAVIORS[scenario],
            payload=dict(path=payload['path'], sha256=payload['sha256']),
            python=dict(path=fixture['python_executable']['path'],
                sha256=fixture['python_executable']['sha256'])),
        request_file=request_row, response_file=file_record(response),
        process=witness, birth=birth, independent_absence=absence, rss=rss,
        duration_s=duration, commands=list(COMMAND_LOG),
        budget_high_water=dict(seconds=duration, scratch=usage,
            rss_peak_bytes=max(row['max_bytes'] for row in rss['per_process'])),
        free_bytes_after=free_bytes(evidence), not_run=['L2'])


def identity_snapshot(lifecycle_receipt_path):
    return dict(head=git_run(['rev-parse', 'HEAD']),
        branch=git_run(['branch', '--show-current']),
        index_clean=subprocess.run(['/usr/bin/git', 'diff', '--cached', '--exit-code'],
            cwd=ROOT).returncode == 0,
        manifest_sha256=sha256((ROOT / MANIFEST).read_bytes()),
        lifecycle_receipt=dict(path=str(lifecycle_receipt_path),
            sha256=sha256(Path(lifecycle_receipt_path).read_bytes())))


def seed_stable_summary(seed_record):
    return dict(
        replay=[dict(case_id=row['case_id'], role=row['role'],
            semantic_sha256=row.get('semantic_sha256'))
            for row in seed_record['replay']['results']],
        families={name: dict(
            positive_case_ids=family['positive_case_ids'],
            negative_case_ids=family['negative_case_ids'],
            results=[dict(case_id=row['case_id'], role=row['role'],
                typed_equal=row.get('typed_equal', True),
                original_expected=row.get('original_expected', True),
                witness=row.get('witness')) for row in family['results']],
            **{key: value for key, value in family.items()
                if key not in ('duration_s', 'positive_case_ids',
                    'negative_case_ids', 'results')})
            for name, family in seed_record['families'].items()},
        native=[dict(selector=row['selector'], passed=row['passed'])
            for row in seed_record['native']['selectors']],
        mutants=[dict(name=proof['name'], detected=proof['detected'],
            detections=proof['detections'], positive_case_ids=proof['positive_case_ids'],
            positive_passed=proof['positive_passed'], anchor=proof['anchor'])
            for proof in seed_record['mutants']])


def run_l2(evidence, build_record, lifecycle_receipt):
    require(lifecycle_receipt is not None, 'b2_l2_receipt_argument')
    receipt_path = Path(os.path.abspath(lifecycle_receipt))
    require_unverified(receipt_path.is_file() and receipt_path.name == 'lifecycle-receipt.json',
        'b2_l2_lifecycle_receipt_unavailable')
    started = time.monotonic()
    COMMAND_LOG.clear()
    lifecycle_document = strict_json(receipt_path.read_bytes())
    validate_lifecycle_receipt_binding(lifecycle_document, build_record, receipt_path)
    profile = load_profile()
    snapshots = [identity_snapshot(receipt_path)]
    cache_home = (ROOT / CACHE_HOME_REL).resolve()
    packages = package_rows(tomllib.loads((ROOT / 'v25/rust/Cargo.lock').read_text()))
    before_cache = cache_snapshot(cache_home, packages)
    seed_records, seed_files = {}, []
    for seed in L2_SEEDS:
        scratch = phase_scratch(evidence, f'seed{seed}')
        replay_record = replay(scratch, build_record, seed, [])
        families, family_commands, family_files = controls_families(
            build_record, profile, phase_scratch(scratch, 'families'), seed)
        native = run_native_controls(build_record, profile, phase_scratch(scratch, 'native'))
        mutants, mutant_commands, mutant_files = run_mutants(
            build_record, profile, phase_scratch(scratch, 'mutants'))
        snapshots.append(identity_snapshot(receipt_path))
        seed_records[seed] = dict(replay=replay_record, families=families,
            native=native, mutants=mutants)
        seed_files.extend([*replay_record['result_files'], *family_files, *mutant_files])
    drift = cache_after_equal(before_cache, cache_snapshot(cache_home, packages))
    summaries = {seed: seed_stable_summary(seed_records[seed]) for seed in L2_SEEDS}
    require(canonical(summaries[0]) == canonical(summaries[25]), 'b2_l2_seed_semantic_drift')
    snapshots.append(identity_snapshot(receipt_path))
    require(len(snapshots) == 4 and all(snapshot == snapshots[0] for snapshot in snapshots),
        'b2_l2_identity_snapshots')
    duration = time.monotonic() - started
    usage = tree_usage(evidence)
    require(duration < BUDGETS['l2_seconds_inclusive'] and
        usage['logical_bytes'] < BUDGETS['l2_evidence_bytes_inclusive'] and
        usage['allocated_bytes'] < BUDGETS['l2_evidence_bytes_inclusive'] and
        free_bytes(evidence) >= BUDGETS['global_free_floor_bytes'], 'b2_l2_resource_budget')
    residual = [command['label'] for command in COMMAND_LOG if not command['group_gone']]
    mutants_removed = all(proof.get('target_removed') for record in seed_records.values()
        for proof in record['mutants'])
    require(mutants_removed and not residual, 'b2_l2_cleanup')
    manifest = strict_json((ROOT / MANIFEST).read_bytes())
    build_path = Path(build_record['evidence_dir']) / 'build-record.json'
    acceptance = build_record['candidate_kind'] == 'candidate'
    normalize_evidence_modes(evidence)
    return dict(format='v25-b2-l2-receipt', v=1, stage='B2', layer='L2_DUAL_SEED',
        contract=dict(plan=PIN_LOG[PLAN],
            adjudication='3.7.2 E5 blocker adjudication + OQ6 second dated revision',
            oracle_chat='untitled-59F6F6'),
        identity_variant=manifest['identity_variant'],
        candidate_kind=build_record['candidate_kind'],
        manifest_sha256=build_record['manifest_sha256'],
        ordered_input_identities=build_record['ordered_input_identities'],
        cargo_lock_digest=LOCK_SHA256, signature=manifest['signature'],
        b2_authorization=manifest['b2_authorization'],
        source_control=build_record['source_control'],
        command=dict(argv=[str(argument) for argument in sys.argv]),
        commands=list(COMMAND_LOG), exit_code=0, outcome='pass',
        b2_acceptance=acceptance,
        counts=dict(seeds=list(L2_SEEDS),
            replay_cases=len(seed_records[0]['replay']['results']),
            families=len(seed_records[0]['families']),
            native_named=len(seed_records[0]['native']['selectors']),
            mutants=len(seed_records[0]['mutants']),
            mutant_detections=sum(len(proof['detections']) for proof in seed_records[0]['mutants']),
            lifecycle_bound=True),
        duration_s=duration,
        budget_high_water=dict(seconds=duration, scratch=usage,
            replay_seconds={str(seed): seed_records[seed]['replay']['duration_s']
                for seed in L2_SEEDS}),
        first_error=None, evidence_dir=str(evidence),
        build_record=dict(path=str(build_path), sha256=sha256(build_path.read_bytes())),
        lifecycle_receipt=dict(path=str(receipt_path),
            sha256=sha256(receipt_path.read_bytes())),
        result_files=seed_files,
        seed_memberships_and_digests={str(seed): dict(
            replay_case_ids=[row['case_id'] for row in seed_records[seed]['replay']['results']],
            family_case_ids={name: dict(positive_case_ids=family['positive_case_ids'],
                negative_case_ids=family['negative_case_ids'])
                for name, family in seed_records[seed]['families'].items()},
            native_selectors=[row['selector']
                for row in seed_records[seed]['native']['selectors']],
            mutant_names=[proof['name'] for proof in seed_records[seed]['mutants']],
            semantic_digest=sha256(canonical(summaries[seed]))) for seed in L2_SEEDS},
        identity_checks_before_after=snapshots,
        dual_seed_comparison=dict(equal=True,
            excluded=['response_sha256', 'pid', 'pgid', 'wall_ms', 'spawn_elapsed_ms',
                'duration_s', 'target_usage', 'paths'],
            seed0_digest=sha256(canonical(summaries[0])),
            seed25_digest=sha256(canonical(summaries[25]))),
        cleanup_summary=dict(mutant_targets_removed=mutants_removed,
            residual_group_labels=residual, cache_drift_paths=drift, scratch=usage),
        self_tests=dict(lifecycle_receipt_binding=True,
            phase_scope_entries=5, identity_snapshots_equal=True,
            dual_seed_semantic_equal=True,
            baseline='E3 preflight-26: fake_child 24, families 5, mutants 3, '
                     'mutant_detections 6, native 12'),
        not_run=[])


def controls_dispatch(evidence, build_record, scope):
    require(scope in ('preflight', 'lifecycle'), 'b2_controls_scope')
    if scope == 'preflight':
        return controls_preflight(evidence, build_record)
    return controls_lifecycle(evidence, build_record)



def error_record(error, phase):
    raw = ''.join(traceback.format_exception(type(error), error, error.__traceback__))
    return dict(type=type(error).__name__, reason=str(error)[:4096], phase=phase,
        traceback=raw[:BUDGETS['first_error_bytes_inclusive']])


def classify_error(error):
    if isinstance(error, Unverified):
        return 2, 'unverified'
    if isinstance(error, (Incomplete, KeyboardInterrupt)):
        return 1, 'incomplete'
    return 1, 'fail'


def require_unverified(condition, reason):
    if not condition:
        raise Unverified(reason)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phase', required=True, choices=('prepare', 'replay', 'controls', 'l2'))
    parser.add_argument('--seed', type=int, choices=L2_SEEDS)
    parser.add_argument('--seeds')
    parser.add_argument('--build-record', type=Path)
    parser.add_argument('--evidence-dir', required=True, type=Path)
    parser.add_argument('--case-id', action='append', default=[])
    parser.add_argument('--scope', choices=('preflight', 'lifecycle'), default='preflight')
    parser.add_argument('--lifecycle-receipt', type=Path)
    args = parser.parse_args(argv)
    started = time.monotonic()
    evidence = None
    phase = args.phase

    def parent_signal(signum, _frame):
        raise ParentInterrupted('b2_parent_signal:' + signal.Signals(signum).name)

    signal.signal(signal.SIGINT, parent_signal)
    signal.signal(signal.SIGTERM, parent_signal)
    try:
        require(not args.case_id or phase == 'replay', 'b2_case_selection_phase')
        require(phase in ('replay', 'controls', 'l2') or args.build_record is None,
            'b2_build_record_argument')
        require(phase not in ('replay', 'controls', 'l2') or args.build_record is not None,
            'b2_build_record_required')
        require(phase == 'l2' or args.seeds is None, 'b2_seeds_phase')
        require(phase != 'l2' or args.seeds == '0,25' and args.lifecycle_receipt is not None,
            'b2_l2_contract')
        evidence = private_dir(args.evidence_dir)
        bind_authorities()
        scope = '' if phase != 'controls' else (args.scope or 'preflight')
        handler = PHASE_SCOPE_HANDLERS.get((phase, scope))
        require(handler is not None, 'b2_phase_scope_unmapped')
        if phase == 'prepare':
            record = handler(evidence)
        elif phase == 'replay':
            record = handler(evidence, load_build_record(args.build_record),
                0 if args.seed is None else args.seed, args.case_id)
        elif phase == 'controls':
            record = handler(evidence, load_build_record(args.build_record))
        else:
            record = handler(evidence, load_build_record(args.build_record),
                args.lifecycle_receipt)
        filename = ('build-record.json' if phase == 'prepare' else
            'lifecycle-receipt.json' if (phase, scope) == ('controls', 'lifecycle') else
            'receipt.json')
        reference = finalize(evidence / filename, record, acceptance=(phase == 'l2'))
        summary = dict(outcome=record['outcome'], phase=phase, exit=0, b2_acceptance=False,
            seconds=time.monotonic() - started, receipt=str(evidence / filename),
            receipt_sha256=reference['sha256'], evidence=tree_usage(evidence),
            free_bytes=free_bytes(evidence))
        if phase == 'replay':
            summary.update(counts=record['counts'])
        print(json.dumps(summary, sort_keys=True))
        return 0
    except (Exception, KeyboardInterrupt) as error:
        exit_code, outcome = classify_error(error)
        if evidence is not None:
            filename = ('build-record.json' if phase == 'prepare' else
                'lifecycle-receipt.json'
                if (phase, args.scope or '') == ('controls', 'lifecycle') else
                'receipt.json')
            path = evidence / filename
            if not path.exists():
                failure = dict(format='v25-b2-e1-failure', v=1, stage='B2', phase=phase,
                    outcome=outcome, exit_code=exit_code, b2_acceptance=False,
                    duration_s=time.monotonic() - started, evidence_dir=str(evidence),
                    first_error=error_record(error, phase),
                    not_run=['full_L1', 'controls', 'native', 'mutants', 'lifecycle', 'L2'])
                try:
                    finalize(path, failure)
                except Exception:
                    pass
        print(json.dumps(dict(outcome=outcome, phase=phase, exit=exit_code,
            b2_acceptance=False, error=type(error).__name__, reason=str(error)[:1000],
            evidence_dir=str(evidence) if evidence else None), sort_keys=True), file=sys.stderr)
        return exit_code


PHASE_SCOPE_HANDLERS = {
    ('prepare', ''): prepare_build,
    ('replay', ''): replay,
    ('controls', 'preflight'): controls_preflight,
    ('controls', 'lifecycle'): controls_lifecycle,
    ('l2', ''): run_l2,
}


if __name__ == '__main__':
    raise SystemExit(main())
