#!/usr/bin/env python3
"""V29 G8-S S7a: reproducible cold-copy restore fixture.

The fixture owns one disposable :class:`~v29.migrations.ScratchCluster` and
performs a *cold copy* drill:

    pg_ctl -m fast stop  ->  cp -a data_dir  ->  pg_ctl start (same socket/port/db)

It deliberately does not implement PITR/WAL archive and does not change
``ScratchCluster.create`` semantics.  ``close()`` still uses ``-m immediate``
for test teardown; the drill's stop is ``-m fast``.

Self-check (also the W2b gate argv)::

    uv run --frozen python v29/tests/stream_restore_fixture.py

The self-check writes one probe row before the copy and proves it survives; it
does not claim stream-level restore (``test_stream_restore.py`` owns the
``G8S-RR-003`` / ``G8S-RESTORE-001`` vectors in W4).
"""
from __future__ import annotations

import json
import shutil
import sys
import time
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402

SCHEMA = "v29-stream-restore-fixture/v1"


class RestoreDrillError(RuntimeError):
    """The cold-copy drill could not be completed."""


class ColdCopyRestore:
    """One cold-copy drill over an existing scratch cluster."""

    def __init__(self, cluster: migrations.ScratchCluster) -> None:
        if not isinstance(cluster, migrations.ScratchCluster):
            raise RestoreDrillError("cluster")
        self.cluster = cluster
        self.copy_dir = cluster.root / "data-restore"
        self.active_data_dir = cluster.data_dir
        self.stopped = False
        self.started = False
        self.elapsed_ms: float | None = None

    @property
    def pg_ctl(self) -> Path:
        return self.cluster.install_dir / "bin" / "pg_ctl"

    def _run(self, command: list[str], *, timeout: int = 120) -> None:
        try:
            migrations._run_copied_binary(command, timeout=timeout)
        except Exception as exc:  # noqa: BLE001 - surface one drill error
            raise RestoreDrillError(f"pg_ctl failed: {type(exc).__name__}") from exc

    def stop(self) -> None:
        """Stop the active data directory with ``-m fast`` (not immediate)."""

        if self.stopped:
            return
        self._run([str(self.pg_ctl), "-D", str(self.active_data_dir), "-m", "fast", "-w", "stop"])
        self.stopped = True

    def copy_datadir(self) -> Path:
        """Copy the stopped data directory; never overwrite an existing copy."""

        if not self.stopped:
            raise RestoreDrillError("stop_before_copy")
        if self.copy_dir.exists():
            raise RestoreDrillError("copy_exists")
        try:
            shutil.copytree(self.active_data_dir, self.copy_dir, symlinks=True)
        except OSError as exc:
            raise RestoreDrillError(f"copy_failed: {exc}") from exc
        return self.copy_dir

    def start(self) -> None:
        """Start the copied data directory on the same socket/port/database."""

        if self.started:
            return
        log_file = self.cluster.root / "restore.log"
        log_file.touch(mode=0o600, exist_ok=True)
        options = (
            f"-k {self.cluster.socket_dir} -c listen_addresses='' "
            f"-p {self.cluster.port}"
        )
        self._run(
            [
                str(self.pg_ctl),
                "-D",
                str(self.copy_dir),
                "-l",
                str(log_file),
                "-o",
                options,
                "-w",
                "start",
            ]
        )
        self.active_data_dir = self.copy_dir
        # Keep close()/destroy() pointed at the running copy, not the stopped
        # original.  This does not change ScratchCluster.create semantics.
        self.cluster.data_dir = self.copy_dir
        self.started = True

    def reconnect(self):
        return self.cluster.connect()

    def drill(self) -> dict[str, Any]:
        """Run stop -> copy -> start and return a redacted receipt."""

        started = time.monotonic()
        self.stop()
        self.copy_dir_path = self.copy_datadir()
        self.start()
        self.elapsed_ms = (time.monotonic() - started) * 1000.0
        return {
            "schema": SCHEMA,
            "restore_method": "cold_copy",
            "restore_elapsed_ms": round(self.elapsed_ms, 3),
            "copy_dir": str(self.copy_dir),
            "socket_dir": str(self.cluster.socket_dir),
            "port": self.cluster.port,
            "database": self.cluster.database,
        }


def main() -> int:
    run_id = str(uuid.uuid4())
    with migrations.ScratchCluster.create(run_id, "g8s-restore-fixture") as cluster:
        connection = cluster.connect()
        try:
            with connection.cursor() as cursor:
                cursor.execute("CREATE TABLE restore_probe (id integer PRIMARY KEY, note text NOT NULL)")
                cursor.execute("INSERT INTO restore_probe(id, note) VALUES (1, 'before-copy')")
            connection.commit()
        finally:
            connection.close()

        drill = ColdCopyRestore(cluster)
        receipt = drill.drill()
        connection = drill.reconnect()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT id, note FROM restore_probe ORDER BY id")
                rows = cursor.fetchall()
                cursor.execute("SELECT pg_is_in_recovery()")
                in_recovery = cursor.fetchone()[0]
            if rows != [(1, "before-copy")]:
                raise RestoreDrillError(f"probe rows changed after restore: {rows}")
            if in_recovery:
                raise RestoreDrillError("restored server is unexpectedly in recovery")
            receipt["probe_rows"] = len(rows)
            receipt["in_recovery"] = bool(in_recovery)
            receipt["restore_ok"] = True
            print(json.dumps(receipt, sort_keys=True, separators=(",", ":")))
        finally:
            connection.close()
    if not migrations._cleanup_proof_ok(cluster.cleanup_proof):
        raise RestoreDrillError("scratch cleanup proof failed")
    print("[passed] v29 g8s cold-copy restore fixture; cases=1; live=true")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
