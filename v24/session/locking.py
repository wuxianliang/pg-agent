"""Deprecated lock helper for the v24 legacy session-control compatibility store.

SQL session bindings/commands are authoritative; this lock only coordinates the
legacy/disposable file store and never fences control authority. Compatibility
status: deprecated-control-plane.

One data-directory flock shared by UI, headless service and rollback.

Ownership rule: the composition root that calls acquire_lock releases that
same descriptor exactly once, after quiescence. A borrowed descriptor is
never re-acquired, unlocked or closed by its borrower (including hosted
SessionDriver). There is no process-local bypass for an existing lock.
"""
from __future__ import annotations

import fcntl
import os
from pathlib import Path


class AlreadyRunning(RuntimeError):
    def __init__(self, pid): self.pid = pid; super().__init__("already_running")


def acquire_lock(data_dir):
    path = Path(data_dir) / "lock"; fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try: fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        try: pid = int(os.pread(fd, 32, 0).decode())
        except (ValueError, OSError): pid = "unknown"
        os.close(fd); raise AlreadyRunning(pid)
    os.ftruncate(fd, 0); os.write(fd, str(os.getpid()).encode()); os.fsync(fd); return fd


def release_lock(fd):
    if fd is not None:
        try: fcntl.flock(fd, fcntl.LOCK_UN)
        finally: os.close(fd)
