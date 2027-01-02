#!/usr/bin/env python3
"""K1.8 C-segment owner invocation observer (supervisor-owned evidence).

The worker never calls ``agentd-candidate`` directly; it invokes this proxy with
the exact same argv. Before returning anything to the worker, the proxy records
the invocation AND the owner report in an append-only log outside the worker's
lifetime and advances a hash chain stored in a separate state file.

Env:
  K18_PROXY_LOG    absolute path of the append-only JSONL log (O_APPEND + flock)
  K18_PROXY_CHAIN  absolute path holding the current chain head digest
  K18_REAL_SENDER  absolute path of the real agentd-candidate binary
"""

import fcntl
import hashlib
import json
import os
import sys
import subprocess
import time

GENESIS = '0' * 64


def main(argv):
    log_path = os.environ['K18_PROXY_LOG']
    chain_path = os.environ['K18_PROXY_CHAIN']
    real = os.environ['K18_REAL_SENDER']
    started = time.time()
    t0 = time.monotonic()
    proc = subprocess.run([real, *argv], input=None, capture_output=True, timeout=60)
    elapsed_ms = int((time.monotonic() - t0) * 1000)
    report = None
    if proc.stdout:
        try:
            report = json.loads(proc.stdout.decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            report = None
    fd = os.open(log_path, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        prev = open(chain_path, encoding='ascii').read().strip() if os.path.exists(chain_path) else GENESIS
        seq = sum(1 for _ in open(log_path, 'rb'))
        entry = {
            'seq': seq,
            'proxy_pid': os.getpid(),
            'worker_pid': os.getppid(),
            'started_epoch': started,
            'elapsed_ms': elapsed_ms,
            'mode': argv[7] if len(argv) >= 8 else None,
            'rc': proc.returncode,
            'report': report,
            'stdout_sha256': hashlib.sha256(proc.stdout).hexdigest(),
            'stderr_sha256': hashlib.sha256(proc.stderr).hexdigest(),
        }
        line = json.dumps(entry, sort_keys=True, separators=(',', ':')).encode()
        os.write(fd, line + b'\n')
        digest = hashlib.sha256(bytes.fromhex(prev) + line).hexdigest()
        tmp = f'{chain_path}.{os.getpid()}.tmp'
        with open(tmp, 'w', encoding='ascii') as f:
            f.write(digest)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, chain_path)
        os.fsync(fd)
        fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)
    os.write(1, proc.stdout)
    os.write(2, proc.stderr)
    return proc.returncode


def verify_chain(log_path, chain_path):
    """Supervisor-side independent recomputation of the proxy hash chain."""
    prev = bytes.fromhex(GENESIS)
    worker_pids = []
    entries = []
    with open(log_path, 'rb') as f:
        raw_lines = [line for line in f.read().splitlines() if line]
    for index, line in enumerate(raw_lines):
        d = json.loads(line.decode('utf-8'))
        assert d['seq'] == index, 'PROXY_SEQ_GAP'
        prev = hashlib.sha256(prev + line).digest()
        entries.append(d)
        worker_pids.append(d['worker_pid'])
    actual = open(chain_path, encoding='ascii').read().strip() if os.path.exists(chain_path) else GENESIS
    assert prev.hex() == actual, 'PROXY_CHAIN_BROKEN'
    return entries


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
