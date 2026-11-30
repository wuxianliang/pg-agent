"""I-VERIFY: verification bundle persistence and contract projections."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from cogcode.domain.errors import CogcodeError  # noqa: E402
from cogcode.domain.fourstate import FourState  # noqa: E402
from cogcode.snapshot.model import SnapshotManifest, SourceBlob  # noqa: E402
from cogcode.snapshot.service import SnapshotStore  # noqa: E402
from cogcode.storage.db import connect, transaction  # noqa: E402
from cogcode.verification.manifest import (  # noqa: E402
    TestEntry, TestManifest, behavior_status,
)
from cogcode.verification.runner import PytestRunner  # noqa: E402
from cogcode.verification.writer import VerificationWriter  # noqa: E402
from tests.support import builders  # noqa: E402
from tests.support.pg import fresh_database  # noqa: E402
from tests.support.check import case, check, equal, main, raises  # noqa: E402

TEST = '''
def test_priority():
    assert 1 == 1
'''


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
    snapshot = SnapshotManifest(
        snapshot_id=builders.SNAPSHOT, project_id=builders.PROJECT,
        cognition_revision_id=None, design_revision_ids=(),
        skeleton_revision_ids=(),
        files=(SourceBlob("src/task_system/priority.py", b"x = 1\n"),
               SourceBlob("tests/test_priority.py", TEST.encode())),
    )
    SnapshotStore(db["dsn"]).freeze(snapshot)
    manifest = TestManifest(
        snapshot_hash=snapshot.snapshot_hash,
        test_paths=("tests/test_priority.py::test_priority",),
        entries=(TestEntry("tests/test_priority.py::test_priority",
                           ("priority.deterministic",)),),
        dependency_lock_sha256="d" * 64,
        runner_config_hash=builders.CONFIG,
    )
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        (root / "tests").mkdir()
        (root / "tests" / "test_priority.py").write_text(TEST)
        (root / "src").mkdir()
        (root / "src" / "task_system").mkdir()
        (root / "src" / "task_system" / "priority.py").write_text("x = 1\n")
        bundle = PytestRunner().run(
            root, manifest, snapshot_id=builders.SNAPSHOT,
            verification_run_id=builders.VERIFICATION)
    equal(behavior_status(bundle, manifest), FourState.PASS)
    writer = VerificationWriter(db["dsn"])
    run_id = writer.ensure_run(
        snapshot_id=builders.SNAPSHOT, run_key=bundle.run_key,
        config_hash=bundle.config_hash,
        test_manifest_sha256=bundle.test_manifest_sha256,
        verification_run_id=builders.VERIFICATION)
    equal(run_id, builders.VERIFICATION)
    lease = writer.claim(run_id, owner="gate")
    equal(writer.write(bundle, lease_token=lease.lease_token,
                       attempt=lease.attempt), bundle.bundle_sha256)
    equal(writer.write(bundle), bundle.bundle_sha256)
    conn = connect(db["dsn"])
    try:
        with transaction(conn):
            with conn.cursor() as cur:
                cur.execute("select status, exit_code, bundle_sha256 "
                            "from verification_runs")
                row = cur.fetchone()
                equal(row["status"], "passed")
                equal(row["exit_code"], 0)
                cur.execute("select count(*) as n from verification_cases")
                equal(cur.fetchone()["n"], 1)
                cur.execute("select contract_key, status "
                            "from verification_case_contracts")
                row = cur.fetchone()
                equal(row["contract_key"], "priority.deterministic")
                equal(row["status"], "passed")
                cur.execute("select event_type from events")
                equal([item["event_type"] for item in cur.fetchall()],
                      ["verification.completed"])
    finally:
        conn.close()
    equal(writer.write(bundle), bundle.bundle_sha256)
    import dataclasses
    changed = dataclasses.replace(bundle, truncated=not bundle.truncated)
    raises(CogcodeError, lambda: writer.write(changed), "different bundle")


def main_entry() -> None:
    with fresh_database() as db:
        case("verification_writer", lambda: run(db))
    main("I-VERIFY writer")


if __name__ == "__main__":
    main_entry()
