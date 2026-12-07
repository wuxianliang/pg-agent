"""Scratch PostgreSQL lifecycle and libpq access for W7.

The low-level copied-libpq and scratch-cluster implementations are reused
read-only from the independently green W5 spike.  W7 adds a fail-closed close
check: a surviving postmaster is an error, never a successful stop event.
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from v26.w5.lane_a.pg_scratch import EvidenceLog, ScratchPostgres
from v26.w5.lane_a.pq_ctypes import CopiedLibpq, LibpqConnection

REPO_ROOT = Path(__file__).resolve().parents[3]


class W7Scratch:
    def __init__(self) -> None:
        self.log = EvidenceLog("w7-scratch-postgres", repo_root=REPO_ROOT)
        self.pg = ScratchPostgres(evidence=self.log, prefix="v26-w7-pg-")

    def __enter__(self) -> "W7Scratch":
        self.pg.start()
        return self

    def connect(self, application_name: str) -> LibpqConnection:
        if self.pg.socket_dir is None or self.pg.port is None:
            raise RuntimeError("scratch PostgreSQL is not started")
        libpq = CopiedLibpq(self.pg.copied_libpq_path())
        return libpq.connect(
            socket_dir=self.pg.socket_dir,
            port=self.pg.port,
            dbname="postgres",
            user="postgres",
            application_name=application_name,
        )

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.pg.stop()
        if self.pg.postmaster_pid() is not None:
            raise RuntimeError("scratch PostgreSQL postmaster survived stop")
        self.pg.close()


@contextmanager
def scratch_postgres() -> Iterator[W7Scratch]:
    with W7Scratch() as scratch:
        yield scratch


def execute_script(conn: LibpqConnection, sql: str, *, label: str) -> dict[str, Any]:
    result = conn.execute(sql)
    return {
        "label": label,
        "ok": result.ok,
        "status": result.status_name,
        "sqlstate": result.sqlstate,
        "error": result.error_message,
        "command_status": result.command_status,
    }
