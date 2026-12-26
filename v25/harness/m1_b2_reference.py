"""Owned B2 observation child using the unchanged v24 wire implementations.

The v24 import/read closure is measured, not inferred from registry/plugins.
No process/provider network is opened by this module. Process execution remains
an E2 comparison surface; E1 uses the original pure wire builders/classifiers.
"""
import argparse
import json
import math
import os
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
_V24_READS = set()


def _record_v24(path):
    if not isinstance(path, (str, os.PathLike)):
        return
    try:
        resolved = Path(path).resolve()
        relative = resolved.relative_to(ROOT).as_posix()
    except (OSError, ValueError):
        return
    if relative.startswith('v24/host/'):
        _V24_READS.add(relative)


def _audit(event, args):
    if event == 'open':
        _record_v24(args[0])
    elif event == 'import' and len(args) > 1:
        _record_v24(args[1])


sys.addaudithook(_audit)
sys.dont_write_bytecode = True
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v24.host import canonical as C, line_json as L, process_io as P, tool_results as T
from v25.harness.common import canonical, sha256
from v25.harness.m1_b1_contracts import strict_json
from v25.harness.m1_a1_identity import require


def decode(spec):
    kind = spec['kind']
    raw = bytes.fromhex(spec['raw_hex'])
    if kind == 'python_bytes':
        require(spec['int_max_str_digits'] == 4300 and spec['max_container_depth'] == 9997,
            'b2_legacy_profile')
        require(sys.get_int_max_str_digits() == 4300 and sys.getrecursionlimit() == 1000,
            'b2_reference_original_profile')
        return json.loads(raw)
    require(kind == 'j_bytes', 'b2_reference_recipe_kind')
    return C.strict_loads(raw)


def tagged(root):
    """Iterative flat Python-domain projection matching the Rust driver."""
    nodes = []
    pending = [(0, root)]
    while pending:
        slot, value = pending.pop()
        while len(nodes) <= slot:
            nodes.append(None)
        if value is None:
            node = {'t': 'null'}
        elif type(value) is bool:
            node = {'t': 'bool', 'value': value}
        elif type(value) is int:
            node = {'t': 'int', 'decimal': str(value)}
        elif type(value) is float:
            if math.isnan(value):
                node = {'t': 'float', 'class': 'nan'}
            elif math.isinf(value):
                node = {'t': 'float', 'class': '+infinity' if value > 0 else '-infinity'}
            else:
                node = {'t': 'float', 'class': 'finite', 'bits': struct.pack('>d', value).hex()}
        elif type(value) is str:
            node = {'t': 'str', 'points': list(map(ord, value))}
        elif type(value) is list:
            indices = []
            for child in value:
                index = len(nodes)
                nodes.append(None)
                indices.append(index)
                pending.append((index, child))
            node = {'t': 'array', 'items': indices}
        elif type(value) is dict:
            members = []
            for key, child in value.items():
                index = len(nodes)
                nodes.append(None)
                members.append({'key_points': list(map(ord, key)), 'value': index})
                pending.append((index, child))
            node = {'t': 'object', 'members': members}
        else:
            raise ValueError('b2_reference_projection_kind')
        nodes[slot] = node
    return {'root': 0, 'nodes': nodes}


def build(spec, version):
    operation = spec['operation']
    reservation = decode(spec['reservation'])
    args = decode(spec['args'])
    tool = decode(spec['tool']) if 'tool' in spec else None
    if version == 1:
        raw = L.build_frame(operation, reservation, args)
        if len(raw) > P.STDIN_LIMIT:
            raise L.LineJsonPreflight('request_too_large')
    else:
        raw = L.build_frame_v2(operation, reservation, args, tool)
    return {'frame_hex': raw.hex(), 'length': len(raw), 'sha256': sha256(raw)}


def classify_v1(spec):
    raw = bytes.fromhex(spec['raw_hex'])
    exit_code = spec['exit_code']
    if exit_code not in (0, 3):
        return {'classification': 'abnormal_exit', 'decoded': None}
    try:
        frame = L._frames(raw)
    except ValueError as error:
        return {'classification': str(error), 'decoded': None}
    decoded = L._success_frame(frame) if exit_code == 0 else L._error_frame(frame)
    if decoded is None:
        return {'classification': 'bad_frame', 'decoded': None}
    return {'classification': 'success' if exit_code == 0 else 'known_error',
        'decoded': tagged(decoded)}


def classify_v2(spec):
    raw = bytes.fromhex(spec['raw_hex'])
    exit_code = spec['exit_code']
    if exit_code not in (0, 3):
        return {'classification': 'abnormal_exit', 'decoded_j_hex': None}
    classification, decoded = L._classify_v2(raw, operation=spec['operation'], exit_code=exit_code)
    return {'classification': classification,
        'decoded_j_hex': C.compact_json(decoded).hex() if decoded is not None else None}


def process_common(spec):
    """v24 common observations only; never a full B2 cleanup oracle."""
    result = P.run_process(P.ProcessSpec(
        argv=tuple(spec['argv']), cwd=spec['cwd'], env=dict(spec['env']),
        stdin=bytes.fromhex(spec['stdin_hex']), timeout_ms=spec['timeout_ms'],
        stdout_limit=spec['stdout_limit'], stderr_limit=spec['stderr_limit']))
    reason = ('timeout' if result.timed_out else
        'stdout_limit' if result.stdout_limited else
        'stderr_limit' if result.stderr_limited else None)
    returncode = result.returncode if result.returncode is not None and result.returncode >= 0 else None
    signal = -result.returncode if result.returncode is not None and result.returncode < 0 else None
    return {
        'class': 'interrupted' if reason is not None else 'exited',
        'reason': reason,
        'wall_ms': result.wall_ms,
        'facts': {
            'pid': result.pid, 'pgid': result.pid,
            'returncode': returncode, 'signal': signal,
            'stdout_hex': result.stdout.hex(), 'stderr_hex': result.stderr.hex(),
            'timed_out': result.timed_out,
            'stdout_limited': result.stdout_limited,
            'stderr_limited': result.stderr_limited,
        },
    }


def closure():
    modules = set()
    for name, module in tuple(sys.modules.items()):
        if not name.startswith('v24.host'):
            continue
        filename = getattr(module, '__file__', None)
        if filename is not None:
            path = Path(filename).resolve()
            if path.is_relative_to(ROOT):
                modules.add(path.relative_to(ROOT).as_posix())
    return {'v24_modules': sorted(modules), 'v24_reads': sorted(_V24_READS)}


def execute(request):
    op, spec = request['op'], request['input']
    if op == 'reference.closure':
        return closure()
    if op == 'wire.v1.build':
        return build(spec, 1)
    if op == 'wire.v2.build':
        return build(spec, 2)
    if op == 'wire.v1.classify':
        return classify_v1(spec)
    if op == 'wire.v2.classify':
        return classify_v2(spec)
    if op == 'process.common':
        return process_common(spec)
    if op == 'process.run':
        # Full process cleanup is a Rust witness, not a v24 oracle claim.
        raise ValueError('b2_process_full_oracle_not_available')
    raise ValueError('b2_reference_operation')


def failure_stage(op, cls):
    if cls == 'LineJsonPreflight':
        return 'wire.preflight'
    if cls in ('RecursionError', 'MemoryError'):
        return 'reference.resource'
    if op == 'reference.closure':
        return 'reference.closure'
    if op == 'process.common':
        return 'reference.process_common'
    if op.endswith('.build'):
        return 'reference.build'
    if op.endswith('.classify'):
        return 'reference.classify'
    return 'reference.decode'


def response(request):
    try:
        return {'case_id': request['case_id'], 'ok': True, 'data': execute(request)}
    except Exception as error:
        cls = type(error).__name__
        if cls in ('RecursionError', 'MemoryError'):
            cls = 'ResourceFailure'
        reason = getattr(error, 'reason', None) if isinstance(error, (
            L.LineJsonPreflight, C.CanonicalError, T.ToolResultError)) else None
        if isinstance(error, ValueError) and str(error).startswith('b2_'):
            reason = str(error)
            cls = 'UnverifiedDomain'
        return {'case_id': request['case_id'], 'ok': False, 'failure': {
            'class': cls, 'reason': reason, 'stage': failure_stage(request['op'], type(error).__name__),
            'path_points': None, 'rule': None}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--requests-file', required=True, type=Path)
    parser.add_argument('--responses-file', required=True, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    require(sys.getrecursionlimit() == 1000 and sys.gettrace() is None and sys.getprofile() is None,
        'b2_reference_original_profile')
    require(not args.requests_file.is_symlink() and not args.responses_file.exists(),
        'b2_reference_file_state')
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(args.responses_file, flags, 0o600)
    with args.requests_file.open('rb') as source, os.fdopen(fd, 'wb') as sink:
        os.fchmod(sink.fileno(), 0o600)
        total = 0
        while True:
            line = source.readline(16 * 1024 * 1024 + 1)
            if not line:
                break
            require(len(line) <= 16 * 1024 * 1024 and line.endswith(b'\n'),
                'b2_reference_frame_budget')
            request = strict_json(line)
            require(line == canonical(request) + b'\n', 'b2_reference_canonical_request')
            raw = canonical(response(request)) + b'\n'
            total += len(raw)
            require(len(raw) <= 16 * 1024 * 1024 and total <= 512 * 1024 * 1024,
                'b2_reference_output_budget')
            sink.write(raw)
        sink.flush()
        os.fsync(sink.fileno())


if __name__ == '__main__':
    main()
