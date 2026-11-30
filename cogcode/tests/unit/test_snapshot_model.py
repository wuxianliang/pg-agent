"""U-SNAPSHOT: immutable manifest, hashes, workspace key and materialization."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from cogcode.domain.errors import CogcodeError  # noqa: E402
from cogcode.snapshot.model import (  # noqa: E402
    SnapshotManifest, SourceBlob, freeze_directory, materialize,
    snapshot_hash_of, workspace_key_of,
)
from tests.support import builders  # noqa: E402
from tests.support.check import (  # noqa: E402
    case, check, equal, main, raises,
)

OTHER_REV = "88888888-8888-4888-8888-888888888888"


def manifest(*, cognition=None, files=None, external=None) -> SnapshotManifest:
    if files is None:
        files = (SourceBlob("src/a.py", b"x = 1\n"),
                 SourceBlob("tests/test_a.py", b"def test_a(): pass\n"))
    return SnapshotManifest(
        snapshot_id=builders.SNAPSHOT, project_id=builders.PROJECT,
        cognition_revision_id=cognition,
        design_revision_ids=(), skeleton_revision_ids=(),
        files=tuple(files), external=external or {},
    )


def test_hash_rules() -> None:
    a = manifest()
    b = manifest(external={"branch": "other", "coordinate": "x"})
    equal(a.snapshot_hash, b.snapshot_hash,
          "branch/coordinate are audit data, not content")
    c = manifest(cognition=OTHER_REV)
    check(a.snapshot_hash != c.snapshot_hash)
    # File order does not matter; content does.
    reordered = manifest(files=tuple(reversed(a.files)))
    equal(a.snapshot_hash, reordered.snapshot_hash)
    changed = manifest(files=(SourceBlob("src/a.py", b"x = 2\n"),
                              a.files[1]))
    check(a.snapshot_hash != changed.snapshot_hash)
    # Path change with identical bytes is a different file list.
    moved = manifest(files=(SourceBlob("src/b.py", b"x = 1\n"),
                            a.files[1]))
    check(a.snapshot_hash != moved.snapshot_hash)


def test_manifest_validation() -> None:
    a = manifest()
    raises(CogcodeError, lambda: SnapshotManifest(
        snapshot_id=builders.SNAPSHOT, project_id=builders.PROJECT,
        cognition_revision_id=None, design_revision_ids=(),
        skeleton_revision_ids=(), files=(a.files[0], a.files[0])), "duplicate")
    raises(CogcodeError, lambda: SnapshotManifest(
        snapshot_id=builders.SNAPSHOT, project_id=builders.PROJECT,
        cognition_revision_id=None, design_revision_ids=(),
        skeleton_revision_ids=(), files=a.files,
        snapshot_hash="0" * 64), "hash mismatch")
    raises(CogcodeError, lambda: SourceBlob("../x.py", b""), "path")
    raises(CogcodeError, lambda: SourceBlob("x.py", b"", blob_sha256="0" * 64),
           "blob")


def test_workspace_key() -> None:
    a = manifest()
    key1 = a.workspace_key(phase="source_ready", config_hash=builders.CONFIG)
    equal(key1, a.workspace_key(phase="source_ready",
                                config_hash=builders.CONFIG))
    check(key1 != a.workspace_key(phase="analyzed_ready",
                                  config_hash=builders.CONFIG))
    check(key1 != a.workspace_key(phase="source_ready",
                                  config_hash="d" * 64))
    check(key1 != a.workspace_key(
        phase="source_ready", config_hash=builders.CONFIG,
        analysis_run_ids=(builders.ANALYSIS,)))
    raises(CogcodeError, lambda: workspace_key_of(
        snapshot_hash=a.snapshot_hash, phase="bogus",
        config_hash=builders.CONFIG), "phase")


def test_freeze_materialize() -> None:
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp) / "srcroot"
        (root / "pkg").mkdir(parents=True)
        (root / "pkg" / "a.py").write_text("x = 1\n")
        (root / "top.py").write_text("y = 2\n")
        (root / ".git").mkdir()
        (root / ".git" / "config").write_text("secret")
        blobs = freeze_directory(root)
        equal([blob.path for blob in blobs], ["pkg/a.py", "top.py"])
        dest = Path(temp) / "work"
        written = materialize(blobs, dest)
        equal(sorted(written), ["pkg/a.py", "top.py"])
        equal((dest / "pkg" / "a.py").read_bytes(), b"x = 1\n")
        # Symlinks are refused.
        (root / "link.py").symlink_to(root / "top.py")
        raises(CogcodeError, lambda: freeze_directory(root), "symlink")
        # Materialization refuses an existing symlink in the destination.
        outside = Path(temp) / "outside"
        outside.mkdir()
        (dest / "pkg2").symlink_to(outside)
        raises(CogcodeError, lambda: materialize(
            (SourceBlob("pkg2/x.py", b"x"),), dest), "symlink dest")


def main_entry() -> None:
    case("hash_rules", test_hash_rules)
    case("manifest_validation", test_manifest_validation)
    case("workspace_key", test_workspace_key)
    case("freeze_materialize", test_freeze_materialize)
    main("U-SNAPSHOT manifest")


if __name__ == "__main__":
    main_entry()
