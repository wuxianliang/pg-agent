"""I-AST: CPython + Sitting Duck reconciliation into an AnalysisResultBundle."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from cogcode.analysis.service import AnalysisRunner  # noqa: E402
from cogcode.analysis.sitting_duck import SittingDuckAdapter  # noqa: E402
from cogcode.domain.fourstate import FourState  # noqa: E402
from cogcode.snapshot.model import SnapshotManifest, SourceBlob  # noqa: E402
from tests.support import builders  # noqa: E402
from tests.support.check import case, check, equal, main  # noqa: E402

MODEL = '''"""Task model."""


class Task:
    def __init__(self, blocked: bool = False):
        self.blocked = blocked

    def is_blocked(self) -> bool:
        return self.blocked
'''

PRIORITY = '''"""Priority rules."""
from __future__ import annotations

from datetime import datetime

from task_system.model import Task


def prioritize(task: Task, *, now: datetime) -> int:
    if task.is_blocked():
        return 0
    return 1
'''

README = "# task system\n"


def snapshot() -> SnapshotManifest:
    return SnapshotManifest(
        snapshot_id=builders.SNAPSHOT, project_id=builders.PROJECT,
        cognition_revision_id=None, design_revision_ids=(),
        skeleton_revision_ids=(),
        files=(SourceBlob("src/task_system/model.py", MODEL.encode()),
               SourceBlob("src/task_system/priority.py", PRIORITY.encode()),
               SourceBlob("README.md", README.encode())),
    )


def run() -> None:
    adapter = SittingDuckAdapter()
    try:
        runner = AnalysisRunner(sitting_duck=adapter)
        bundle = runner.run(snapshot(), analysis_run_id=builders.ANALYSIS,
                            skeleton=builders.skeleton_ir())
    finally:
        adapter.close()
    equal(bundle.snapshot_hash, snapshot().snapshot_hash)
    equal(len(bundle.files), 3)
    statuses = {row["path"]: row["status"] for row in bundle.files}
    equal(statuses["README.md"], "skipped")
    equal(statuses["src/task_system/priority.py"], "parsed")
    keys = {entity.semantic_key for entity in bundle.entities}
    check("task_system.priority:prioritize:function" in keys, keys)
    check("task_system.model:Task:class" in keys, keys)
    check("task_system.model:Task.is_blocked:method" in keys, keys)
    # Reconciliation should agree for every CPython definition in these files.
    check(bundle.entities)
    check(all(entity.extractor_status == "agreed"
              for entity in bundle.entities), [item.to_dict() for item in bundle.entities])
    checks = {item["subject_key"]: item["status"]
              for item in bundle.structural_checks}
    equal(checks.get("task_system.priority:prioritize:function"),
          FourState.PASS.value)
    equal(checks.get("task_system.model:Task:class"), FourState.PASS.value)
    equal(checks.get("task_system.model:Task.is_blocked:function"),
          FourState.PASS.value)
    check(bundle.raw_artifact and bundle.raw_artifact["rows"] > 0)
    check(bundle.bundle_sha256)
    # Deterministic replay.
    adapter2 = SittingDuckAdapter()
    try:
        second = AnalysisRunner(sitting_duck=adapter2).run(
            snapshot(), analysis_run_id=builders.ANALYSIS,
            skeleton=builders.skeleton_ir())
    finally:
        adapter2.close()
    equal(second.bundle_sha256, bundle.bundle_sha256)


def main_entry() -> None:
    case("analysis_bundle", run)
    main("I-AST analysis service")


if __name__ == "__main__":
    main_entry()
