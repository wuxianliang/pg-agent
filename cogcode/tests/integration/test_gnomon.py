"""P0-04 / I-SNAPSHOT: gnomon branch/as-of coordinate resolution."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from cogcode.domain.errors import CogcodeError, ErrorCode  # noqa: E402
from cogcode.snapshot.model import SourceBlob  # noqa: E402
from cogcode.snapshot.resolver import (  # noqa: E402
    GnomonResolver, ResolveRequest, write_source_files,
)
from tests.support.pg import fresh_database  # noqa: E402
from tests.support.check import case, check, equal, main, raises  # noqa: E402

PROJECT = "11111111-1111-4111-8111-111111111111"
OTHER_REV = "22222222-2222-4222-8222-222222222222"


def _branch(dsn: str, name: str) -> None:
    from cogcode.storage.db import connect, transaction
    conn = connect(dsn)
    try:
        with transaction(conn):
            with conn.cursor() as cur:
                cur.execute("select gnomon.create_branch(%s)", (name,))
    finally:
        conn.close()


def run(db) -> None:
    dsn = db["dsn"]
    main_files = (SourceBlob("src/a.py", b"x = 1\n"),
                  SourceBlob("tests/test_a.py", b"def test_a(): pass\n"))
    equal(write_source_files(dsn, PROJECT, main_files), 2)
    resolver = GnomonResolver(dsn)
    main1 = resolver.resolve(ResolveRequest(PROJECT))
    equal([blob.path for blob in main1.files],
          ["src/a.py", "tests/test_a.py"])
    check(main1.external["coordinate"])
    equal(main1.external["branch"], "main")
    equal(len(main1.files), 2)
    # Same content/coordinates -> same snapshot hash.
    main2 = resolver.resolve(ResolveRequest(PROJECT))
    equal(main1.snapshot_hash, main2.snapshot_hash)
    # New cognition coordinates produce a new hash without touching source.
    reviewed = resolver.resolve(ResolveRequest(PROJECT,
                                               cognition_revision_id=OTHER_REV))
    check(reviewed.snapshot_hash != main1.snapshot_hash)
    # Branch isolation.
    _branch(dsn, "feature")
    equal(write_source_files(dsn, PROJECT,
                             (SourceBlob("src/a.py", b"x = 2\n"),),
                             branch="feature"), 1)
    feature = resolver.resolve(ResolveRequest(PROJECT, branch="feature"))
    by_path = {blob.path: blob.content for blob in feature.files}
    equal(by_path["src/a.py"], b"x = 2\n")
    equal(by_path["tests/test_a.py"], b"def test_a(): pass\n")
    equal(main1.blob_map["src/a.py"], main1.files[0].blob_sha256)
    unchanged = resolver.resolve(ResolveRequest(PROJECT))
    equal(unchanged.files[0].content, b"x = 1\n")
    # Selector.
    selected = resolver.resolve(ResolveRequest(PROJECT,
                                               selector=("src/*",)))
    equal([blob.path for blob in selected.files], ["src/a.py"])
    # As-of coordinate stays on the old content.
    old_coord = main1.external["coordinate"]
    write_source_files(dsn, PROJECT, (SourceBlob("src/a.py", b"x = 3\n"),))
    latest = resolver.resolve(ResolveRequest(PROJECT))
    equal(latest.files[0].content, b"x = 3\n")
    as_of = resolver.resolve(ResolveRequest(PROJECT, as_of=old_coord))
    equal(as_of.files[0].content, b"x = 1\n")
    # A missing source row is a coordinate loss, not an empty snapshot.
    raises(CogcodeError, lambda: resolver.resolve(
        ResolveRequest(PROJECT, branch="no-such-branch")), "branch")


def run_invalid_base64(db) -> None:
    from cogcode.storage.db import connect, transaction
    dsn = db["dsn"]
    conn = connect(dsn)
    try:
        with transaction(conn):
            with conn.cursor() as cur:
                cur.execute("select gnomon.begin('main', null)")
                cur.execute(
                    "insert into spec.source_files (project_id, path, content_base64) "
                    "values (%s, 'src/bad.py', '***')", (PROJECT,))
    finally:
        conn.close()
    exc = raises(CogcodeError, lambda: GnomonResolver(dsn).resolve(
        ResolveRequest(PROJECT)), "base64")
    equal(exc.code, ErrorCode.EXTERNAL_COORDINATE_LOST)


def main_entry() -> None:
    with fresh_database() as db:
        case("branches_as_of", lambda: run(db))
        case("invalid_base64", lambda: run_invalid_base64(db))
    main("I-SNAPSHOT gnomon resolver")


if __name__ == "__main__":
    main_entry()
