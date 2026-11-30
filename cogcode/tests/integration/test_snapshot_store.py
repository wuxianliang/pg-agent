"""I-SNAPSHOT: PostgreSQL blob/snapshot persistence and reuse."""
from __future__ import annotations

import sys
import tempfile
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from cogcode.domain.errors import CogcodeError  # noqa: E402
from cogcode.snapshot.model import SnapshotManifest, SourceBlob  # noqa: E402
from cogcode.snapshot.service import SnapshotStore  # noqa: E402
from cogcode.storage.db import connect, transaction  # noqa: E402
from tests.support.pg import fresh_database  # noqa: E402
from tests.support.check import case, check, equal, main, raises  # noqa: E402

PROJECT = "11111111-1111-4111-8111-111111111111"
SNAPSHOT = "22222222-2222-4222-8222-222222222222"
OTHER = "33333333-3333-4333-8333-333333333333"


def manifest(snapshot_id: str = SNAPSHOT, content: bytes = b"x = 1\n") -> SnapshotManifest:
    return SnapshotManifest(
        snapshot_id=snapshot_id, project_id=PROJECT,
        cognition_revision_id=None, design_revision_ids=(),
        skeleton_revision_ids=(),
        files=(SourceBlob("src/a.py", content),
               SourceBlob("tests/test_a.py", b"def test_a(): pass\n")),
        external={"branch": "main", "coordinate": "0/1"},
    )


def seed_project(dsn: str) -> None:
    conn = connect(dsn)
    try:
        with transaction(conn):
            with conn.cursor() as cur:
                cur.execute("insert into projects (project_id, name) values (%s, %s)",
                            (PROJECT, "task-system"))
    finally:
        conn.close()


def run(db) -> None:
    seed_project(db["dsn"])
    store = SnapshotStore(db["dsn"])
    snapshot_id = store.freeze(manifest())
    equal(snapshot_id, SNAPSHOT)
    loaded = store.get(SNAPSHOT)
    equal(loaded.snapshot_hash, manifest().snapshot_hash)
    equal([blob.path for blob in loaded.files],
          ["src/a.py", "tests/test_a.py"])
    equal(loaded.external["branch"], "main")
    # Same content hash under another id reuses the frozen snapshot.
    equal(store.freeze(manifest(snapshot_id=OTHER)), SNAPSHOT)
    # Same id with different content is a conflict, not an overwrite.
    raises(CogcodeError, lambda: store.freeze(
        manifest(snapshot_id=SNAPSHOT, content=b"x = 2\n")), "conflict")
    # Materialize exact bytes.
    with tempfile.TemporaryDirectory() as temp:
        written = store.materialize(SNAPSHOT, temp)
        equal(sorted(written), ["src/a.py", "tests/test_a.py"])
        equal((Path(temp) / "src/a.py").read_bytes(), b"x = 1\n")
    # Publication is a one-way status transition; content stays immutable.
    store.mark_published(SNAPSHOT)
    equal(store.row(SNAPSHOT)["publish_status"], "published")
    store.mark_published(SNAPSHOT)  # idempotent
    conn = connect(db["dsn"])
    try:
        from psycopg2 import errors
        with transaction(conn):
            with conn.cursor() as cur:
                try:
                    cur.execute("update snapshot_files set path = 'bad.py' "
                                "where snapshot_id = %s", (SNAPSHOT,))
                except errors.Error as exc:
                    check(getattr(exc, "pgcode", None) == "45000", str(exc))
                else:
                    raise AssertionError("snapshot_files update was accepted")
    finally:
        conn.close()
    raises(CogcodeError, lambda: store.get(str(uuid.uuid4())), "missing")


def main_entry() -> None:
    with fresh_database() as db:
        case("freeze_get_materialize", lambda: run(db))
    main("I-SNAPSHOT store")


if __name__ == "__main__":
    main_entry()
