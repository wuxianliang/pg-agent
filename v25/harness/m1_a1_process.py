"""A1 build-process ownership; extends the unchanged probe cleanup contract.

Reuse probes._stop_owned_group (the TERM/communicate/KILL/reap spine of
bounded_command), plus cancellation_scope. Also drain a group whose leader
exited after descendants closed their pipes; communicate alone misses it.
This is build infrastructure, not B2 product process handling.
"""
from __future__ import annotations

import os
import signal
import subprocess
import time

from v25.harness.common import Cancelled, ContractError, cancellation_scope, scan_secrets
from v25.harness.probes import _stop_owned_group


def group_exists(pgid):
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    return True


def require_group_gone(pgid):
    if group_exists(pgid):
        raise ContractError('a1_owned_group_still_alive')


def drain_group(pgid, *, grace=1.0):
    observations = dict(found_after_leader_reap=group_exists(pgid), extra_term=False, extra_kill=False)
    if observations['found_after_leader_reap']:
        try:
            os.killpg(pgid, signal.SIGTERM)
            observations['extra_term'] = True
        except ProcessLookupError:
            pass
        deadline = time.monotonic() + grace
        while group_exists(pgid) and time.monotonic() < deadline:
            time.sleep(0.01)
        if group_exists(pgid):
            try:
                os.killpg(pgid, signal.SIGKILL)
                observations['extra_kill'] = True
            except ProcessLookupError:
                pass
        deadline = time.monotonic() + 3.0
        while group_exists(pgid) and time.monotonic() < deadline:
            time.sleep(0.01)
    require_group_gone(pgid)
    observations['group_gone'] = True
    return observations


def owned_command(argv, environment, *, cwd, timeout=240, grace=1.0, store=None):
    started = time.monotonic_ns()
    process = subprocess.Popen(list(map(str, argv)), cwd=cwd, env=environment,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    timed_out = cancelled = term_requested = False
    stdout = stderr = b''
    try:
        with cancellation_scope():
            try:
                stdout, stderr = process.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = term_requested = True
                stdout, stderr = _stop_owned_group(process, grace=grace)
            except (Cancelled, KeyboardInterrupt):
                cancelled = term_requested = True
                stdout, stderr = _stop_owned_group(process, grace=grace)
    except BaseException:
        _stop_owned_group(process, grace=grace)
        drain_group(process.pid, grace=grace)
        raise
    cleanup = drain_group(process.pid, grace=grace)
    cleanup.update(leader_pid=process.pid, leader_reaped=process.poll() is not None,
                   term_requested=term_requested, leader_killed=process.returncode == -signal.SIGKILL)
    if process.poll() is None:
        raise ContractError('a1_owned_leader_not_reaped')
    try:
        scan_secrets(stdout)
        scan_secrets(stderr)
    except BaseException:
        if store is not None:
            store.poisoned = True
        raise
    return dict(exit=process.returncode, timeout=timed_out, cancelled=cancelled,
                stdout=stdout, stderr=stderr, cleanup=cleanup,
                elapsed_ns=time.monotonic_ns() - started)
