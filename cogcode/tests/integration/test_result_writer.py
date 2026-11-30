"""I-WRITE: analysis Result Writer, lease/idempotency and projections."""
from __future__ import annotations

import dataclasses
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from cogcode.analysis.service import AnalysisRunner  # noqa: E402
from cogcode.analysis.sitting_duck import SittingDuckAdapter  # noqa: E402
from cogcode.analysis.writer import ResultWriter  # noqa: E402
from cogcode.domain.errors import CogcodeError  # noqa: E402
from cogcode.snapshot.service import SnapshotStore  # noqa: E402
from cogcode.storage.db import connect, transaction  # noqa: E402
from tests.integration.test_analysis_service import snapshot  # noqa: E402
from tests.support import builders  # noqa: E402
from tests.support.pg import fresh_database  # noqa: E402
from tests.support.check import case, check, equal, main, raises  # noqa: E402


def seed_project(dsn: str) -> None:
    conn = connect(dsn)
    try:
        with transaction(conn):
            with conn.cursor() as cur:
                cur.execute("insert into projects (project_id, name) values (%s, %s)",
                            (builders.PROJECT, "task-system"))
    finally:
        conn.close()


def run(db) -> None:
    seed_project(db["dsn"])
    manifest = snapshot()
    SnapshotStore(db["dsn"]).freeze(manifest)
    adapter = SittingDuckAdapter()
    try:
        bundle = AnalysisRunner(sitting_duck=adapter).run(
            manifest, analysis_run_id=builders.ANALYSIS,
            skeleton=builders.skeleton_ir())
    finally:
        adapter.close()
    writer = ResultWriter(db["dsn"])
    run_id = writer.ensure_run(snapshot_id=manifest.snapshot_id,
                               run_key=bundle.run_key,
                               config_hash=bundle.config_hash,
                               analysis_run_id=builders.ANALYSIS)
    equal(run_id, builders.ANALYSIS)
    lease = writer.claim(run_id, owner="gate")
    equal(lease.attempt, 1)
    equal(writer.write(bundle, lease_token=lease.lease_token,
                       attempt=lease.attempt), bundle.bundle_sha256)
    # Idempotent replay of the same bundle.
    equal(writer.write(bundle), bundle.bundle_sha256)
    # A different bundle cannot overwrite an accepted run.
    changed = dataclasses.replace(bundle, diagnostics=({"code": "x"},))
    raises(CogcodeError, lambda: writer.write(changed), "different bundle")
    # A claimed run cannot be claimed again while the lease is live.
    raises(CogcodeError, lambda: writer.claim(run_id, owner="other"),
           "live lease")
    conn = connect(db["dsn"])
    try:
        with transaction(conn):
            with conn.cursor() as cur:
                for table in ("analysis_files", "code_entities", "code_edges",
                              "evidence_nodes", "structural_checks",
                              "raw_artifacts"):
                    cur.execute(f"select count(*) as n from {table}")
                    check(cur.fetchone()["n"] > 0, table)
                cur.execute("select status, bundle_sha256 from analysis_runs")
                row = cur.fetchone()
                equal(row["status"], "succeeded")
                equal(row["bundle_sha256"], bundle.bundle_sha256)
                cur.execute("select event_type from events")
                equal([item["event_type"] for item in cur.fetchall()],
                      ["analysis.succeeded"])
                cur.execute("select count(*) as n from v_traceability")
                check(cur.fetchone()["n"] >= 0)
    finally:
        conn.close()


def bad_lease(db) -> None:
    seed_project(db["dsn"])
    manifest = snapshot()
    SnapshotStore(db["dsn"]).freeze(manifest)
    adapter = SittingDuckAdapter()
    try:
        bundle = AnalysisRunner(sitting_duck=adapter).run(
            manifest, analysis_run_id=builders.ANALYSIS)
    finally:
        adapter.close()
    writer = ResultWriter(db["dsn"])
    writer.ensure_run(snapshot_id=manifest.snapshot_id,
                      run_key=bundle.run_key, config_hash=bundle.config_hash,
                      analysis_run_id=builders.ANALYSIS)
    lease = writer.claim(builders.ANALYSIS, owner="gate")
    raises(CogcodeError, lambda: writer.write(
        bundle, lease_token="stale", attempt=lease.attempt), "stale token")
    raises(CogcodeError, lambda: writer.write(
        bundle, lease_token=lease.lease_token, attempt=99), "stale attempt")


def main_entry() -> None:
    with fresh_database() as db:
        case("writer_idempotency", lambda: run(db))
    with fresh_database() as db:
        case("writer_stale_lease", lambda: bad_lease(db))
    main("I-WRITE analysis result writer")


if __name__ == "__main__":
    main_entry()
