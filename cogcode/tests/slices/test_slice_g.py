"""Slice G: greenfield cognition -> skeleton -> code -> AST -> tests -> aligned."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from cogcode.alignment.plan import AlignmentPlan  # noqa: E402
from cogcode.alignment.service import AlignmentService, ComputeRequest  # noqa: E402
from cogcode.analysis.service import AnalysisRunner  # noqa: E402
from cogcode.analysis.sitting_duck import SittingDuckAdapter  # noqa: E402
from cogcode.analysis.writer import ResultWriter  # noqa: E402
from cogcode.codegen.patch import ExpectedFile, apply_patch  # noqa: E402
from cogcode.cognition.service import (  # noqa: E402
    ApprovalRequest, build_approved_revision,
)
from cogcode.cognition.store import CognitionStore  # noqa: E402
from cogcode.compiler.design import compile_design  # noqa: E402
from cogcode.compiler.skeleton import compile_skeleton  # noqa: E402
from cogcode.domain.canonical import content_hash  # noqa: E402
from cogcode.domain.fourstate import FourState  # noqa: E402
from cogcode.egm.fixtures import FixtureReviewerFactory  # noqa: E402
from cogcode.egm.review import run_review  # noqa: E402
from cogcode.skeleton.signature import UNSPECIFIED  # noqa: E402
from cogcode.snapshot.model import SnapshotManifest, SourceBlob  # noqa: E402
from cogcode.snapshot.service import SnapshotStore  # noqa: E402
from cogcode.storage.db import connect, transaction  # noqa: E402
from cogcode.verification.manifest import (  # noqa: E402
    TestEntry, TestManifest, behavior_status,
)
from cogcode.verification.runner import PytestRunner  # noqa: E402
from cogcode.verification.writer import VerificationWriter  # noqa: E402
from tests.support import builders  # noqa: E402
from tests.support.check import case, check, equal, main  # noqa: E402
from tests.support.pg import fresh_database  # noqa: E402
from tests.support.python_patch import add_file_patch, sha256  # noqa: E402

MAP = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
BASE_REV = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
CAND_REV = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
ORIGIN = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"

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

TESTS = '''"""Behaviour evidence for the priority slice."""
import pathlib
import sys
from datetime import datetime, timezone

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from task_system.model import Task
from task_system.priority import prioritize

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_blocked():
    assert prioritize(Task(True), now=NOW) == 0


def test_aware_now():
    assert NOW.tzinfo is not None
    assert prioritize(Task(False), now=NOW) == 1


def test_deterministic():
    task = Task(False)
    assert prioritize(task, now=NOW) == prioritize(task, now=NOW)
'''


def _patch(files: dict[str, str]) -> str:
    return "".join(add_file_patch(path, text) for path, text in files.items())


def run(db) -> None:
    dsn = db["dsn"]
    store = CognitionStore(dsn)
    store.create_project(builders.PROJECT, "task-system")
    store.create_actor(builders.ACTOR, "human", "gate")
    store.create_map(MAP, builders.PROJECT, "task-system")

    # 1-3: candidate -> independent review -> human approval.
    candidate = builders.cognition_candidate()
    candidate_id = store.insert_candidate(candidate,
                                          author_actor_id=builders.ACTOR)
    equal(candidate_id, builders.CANDIDATE_ID)
    report = run_review(candidate, "ctx-elephant", FixtureReviewerFactory())
    report_id = store.insert_review(candidate_id, report)
    request = ApprovalRequest(
        actor_id=builders.ACTOR, actor_kind="human",
        decision_record_id=str(builders.stable("decision", "approve")),
        expected_base_revision_id=None, current_revision_id=None,
        rationale="baseline approved")
    decision_id = store.insert_decision(builders.ACTOR, candidate.content_hash,
                                        "approve", request.rationale)
    revision = build_approved_revision(
        candidate, report, request, project_id=builders.PROJECT, revision_no=1)
    revision_id = store.insert_revision(candidate, revision,
                                        report_id=report_id,
                                        decision_id=decision_id)
    equal(revision_id, revision.revision_id)

    # 4-5: two-stage compile and .pyi round-trip.
    design = compile_design(
        {"status": "approved", "content": candidate.content()},
        builders.design_candidate())
    design_id = store.insert_design(design)
    ir = compile_skeleton(
        {"status": "approved", "content": design.to_dict()},
        {"status": "approved", "content": candidate.content()},
        builders.skeleton_ir())
    from cogcode.skeleton.compare import roundtrip
    equal(roundtrip(ir).status, FourState.PASS)
    skeleton_id = store.insert_skeleton(ir, design_revision_id=design_id)

    # 6: empty origin snapshot (the source pre-image for the first change).
    origin = SnapshotManifest(
        snapshot_id=ORIGIN, project_id=builders.PROJECT,
        cognition_revision_id=None, design_revision_ids=(),
        skeleton_revision_ids=(), files=())
    SnapshotStore(dsn).freeze(origin)

    # 7: apply the unified patch into a candidate snapshot.
    files = {"src/task_system/model.py": MODEL,
             "src/task_system/priority.py": PRIORITY,
             "tests/test_priority.py": TESTS}
    expected = [ExpectedFile(path, None, sha256(text))
                for path, text in files.items()]
    applied = apply_patch({}, _patch(files), expected, tuple(files))
    new_snapshot = SnapshotManifest(
        snapshot_id=CAND_REV, project_id=builders.PROJECT,
        cognition_revision_id=revision_id,
        design_revision_ids=(design_id,),
        skeleton_revision_ids=(skeleton_id,),
        files=tuple(SourceBlob(path, content)
                    for path, content in sorted(applied.content.items())),
    )
    SnapshotStore(dsn).freeze(new_snapshot)

    # 8-9: real AST analysis and pytest evidence on the same snapshot.
    adapter = SittingDuckAdapter()
    try:
        bundle = AnalysisRunner(sitting_duck=adapter).run(
            new_snapshot, analysis_run_id=builders.ANALYSIS, skeleton=ir)
    finally:
        adapter.close()
    writer = ResultWriter(dsn)
    writer.ensure_run(snapshot_id=CAND_REV, run_key=bundle.run_key,
                      config_hash=bundle.config_hash,
                      analysis_run_id=builders.ANALYSIS)
    lease = writer.claim(builders.ANALYSIS, owner="slice-g")
    writer.write(bundle, lease_token=lease.lease_token, attempt=lease.attempt)
    statuses = {item["subject_key"]: item["status"]
                for item in bundle.structural_checks}
    equal(statuses["task_system.priority:prioritize:function"],
          FourState.PASS.value)
    equal(statuses["task_system.model:Task:class"], FourState.PASS.value)

    manifest = TestManifest(
        snapshot_hash=new_snapshot.snapshot_hash,
        test_paths=("tests/test_priority.py",),
        entries=(
            TestEntry("tests/test_priority.py::test_blocked",
                      ("priority.blocked",)),
            TestEntry("tests/test_priority.py::test_aware_now",
                      ("priority.aware_now",)),
            TestEntry("tests/test_priority.py::test_deterministic",
                      ("priority.deterministic",)),
        ),
        dependency_lock_sha256="d" * 64,
        runner_config_hash=builders.CONFIG,
    )
    with tempfile.TemporaryDirectory() as temp:
        SnapshotStore(dsn).materialize(CAND_REV, temp)
        verification = PytestRunner().run(
            temp, manifest, snapshot_id=CAND_REV,
            verification_run_id=builders.VERIFICATION)
    equal(verification.status.value, "passed")
    equal(behavior_status(verification, manifest), FourState.PASS)
    vwriter = VerificationWriter(dsn)
    vwriter.ensure_run(snapshot_id=CAND_REV, run_key=verification.run_key,
                       config_hash=verification.config_hash,
                       test_manifest_sha256=verification.test_manifest_sha256,
                       verification_run_id=builders.VERIFICATION)
    vlease = vwriter.claim(builders.VERIFICATION, owner="slice-g")
    vwriter.write(verification, lease_token=vlease.lease_token,
                  attempt=vlease.attempt)

    # 10: alignment plan and CAS publication.
    alignment = AlignmentService(dsn)
    plan = alignment.compute(ComputeRequest(
        project_id=builders.PROJECT, map_id=MAP,
        old_snapshot_id=ORIGIN, new_snapshot_id=CAND_REV,
        base_revision_id=None, candidate_revision_id=revision_id,
        analysis_run_id=builders.ANALYSIS,
        verification_run_id=builders.VERIFICATION))
    equal(plan.status, "ready")
    approval_hash = content_hash({"plan": plan.plan_hash, "human": "approved"})
    approval = alignment.approve_plan(plan.plan_id, approval_hash)
    equal(approval.approval_hash, approval_hash)
    receipt = alignment.publish(
        plan.plan_id, map_id=MAP, plan_hash=plan.plan_hash,
        approval_hash=approval_hash, expected_base_revision_id=None)
    equal(receipt.revision_id, revision_id)
    equal(receipt.snapshot_id, CAND_REV)
    conn = connect(dsn)
    try:
        with transaction(conn):
            with conn.cursor() as cur:
                cur.execute("select publish_status from code_snapshots "
                            "where snapshot_id = %s", (CAND_REV,))
                equal(cur.fetchone()["publish_status"], "published")
                cur.execute("select current_revision_id from maps where map_id = %s",
                            (MAP,))
                equal(str(cur.fetchone()["current_revision_id"]), revision_id)
                cur.execute("select event_type from events "
                            "where event_type = 'cognition.realigned'")
                equal(len(cur.fetchall()), 1)
                cur.execute("select count(*) as n from published_alignments")
                equal(cur.fetchone()["n"], 1)
    finally:
        conn.close()

    # 11: changing `now` to optional must make the structural check fail.
    mutated = builders.skeleton_ir().to_dict()
    symbol = mutated["modules"][1]["symbols"][0]
    for param in symbol["params"]:
        if param["name"] == "now":
            param["default"] = "None"
    from cogcode.skeleton.ir import SkeletonIR
    mutated_ir = SkeletonIR.from_dict(mutated)
    adapter2 = SittingDuckAdapter()
    try:
        drifted = AnalysisRunner(sitting_duck=adapter2).run(
            new_snapshot, analysis_run_id=builders.ANALYSIS,
            skeleton=mutated_ir)
    finally:
        adapter2.close()
    drifted_status = {item["subject_key"]: item["status"]
                      for item in drifted.structural_checks}
    equal(drifted_status["task_system.priority:prioritize:function"],
          FourState.FAIL.value)


def main_entry() -> None:
    with fresh_database() as db:
        case("slice_g", lambda: run(db))
    main("Slice G greenfield")


if __name__ == "__main__":
    main_entry()
