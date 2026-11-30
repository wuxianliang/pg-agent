"""Slice B: brownfield facts -> cognition -> recovered skeleton -> drift/CAS."""
from __future__ import annotations

import hashlib
import sys
import tempfile
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from cogcode.alignment.service import AlignmentService, ComputeRequest  # noqa: E402
from cogcode.analysis.service import AnalysisRunner  # noqa: E402
from cogcode.analysis.sitting_duck import SittingDuckAdapter  # noqa: E402
from cogcode.analysis.writer import ResultWriter  # noqa: E402
from cogcode.cognition.models import (  # noqa: E402
    Binding, CognitionCandidate, CognitionEdge, CognitionNode, ManagedScope,
    Provenance,
)
from cogcode.cognition.service import (  # noqa: E402
    ApprovalRequest, build_approved_revision,
)
from cogcode.cognition.store import CognitionStore  # noqa: E402
from cogcode.compiler.design import (  # noqa: E402
    DesignCandidate, DesignModule, DesignSection, DesignTraceRow,
    compile_design,
)
from cogcode.compiler.skeleton import compile_skeleton  # noqa: E402
from cogcode.domain.canonical import content_hash  # noqa: E402
from cogcode.domain.envelope import BaseCoordinate, Envelope  # noqa: E402
from cogcode.domain.errors import CogcodeError  # noqa: E402
from cogcode.domain.evidence import EvidenceKind, EvidenceRef  # noqa: E402
from cogcode.domain.ids import new_uuid, symbol_key  # noqa: E402
from cogcode.egm.fixtures import FixtureReviewerFactory  # noqa: E402
from cogcode.egm.review import run_review  # noqa: E402
from cogcode.skeleton.ir import (  # noqa: E402
    GlobalInvariant, LocalContract, ModuleIR, SkeletonIR, SymbolIR, TraceRow,
)
from cogcode.skeleton.signature import REQUIRED, UNSPECIFIED, Param  # noqa: E402
from cogcode.snapshot.model import SnapshotManifest, SourceBlob  # noqa: E402
from cogcode.snapshot.service import SnapshotStore  # noqa: E402
from cogcode.storage.db import connect, transaction  # noqa: E402
from cogcode.verification.manifest import (  # noqa: E402
    TestEntry, TestManifest, behavior_status,
)
from cogcode.verification.runner import PytestRunner  # noqa: E402
from cogcode.verification.writer import VerificationWriter  # noqa: E402
from tests.support import builders  # noqa: E402
from tests.support.check import case, check, equal, main, raises  # noqa: E402
from tests.support.pg import fresh_database  # noqa: E402

PROJECT = builders.PROJECT
ACTOR = builders.ACTOR
MAP = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"
ORIGIN = "11111111-aaaa-4aaa-8aaa-111111111111"
RECOVERED = "22222222-bbbb-4bbb-8bbb-222222222222"
EVOLVED = "33333333-cccc-4ccc-8ccc-333333333333"
ORIGIN_ANALYSIS = "44444444-dddd-4ddd-8ddd-444444444444"
RECOVERED_ANALYSIS = "55555555-eeee-4eee-8eee-555555555555"
EVOLVED_ANALYSIS = "66666666-ffff-4fff-8fff-666666666666"
VERIFICATION = "77777777-aaaa-4aaa-8aaa-777777777777"
VERIFICATION2 = "88888888-bbbb-4bbb-8bbb-888888888888"

MODEL = '''"""Legacy task model."""


class Task:
    def __init__(self, blocked: bool = False):
        self.blocked = blocked

    def is_blocked(self) -> bool:
        return self.blocked
'''
MODEL_V2 = MODEL.replace("return self.blocked", "return bool(self.blocked)")

PRIORITY = '''"""Legacy priority rules."""
from __future__ import annotations

from datetime import datetime

from legacy_tasks.model import Task


def prioritize(task: Task, *, now: datetime) -> int:
    if task.is_blocked():
        return 0
    return 1
'''

TESTS = '''"""Legacy behaviour tests."""
import pathlib
import sys
from datetime import datetime, timezone

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from legacy_tasks.model import Task
from legacy_tasks.priority import prioritize

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_blocked():
    assert prioritize(Task(True), now=NOW) == 0


def test_deterministic():
    task = Task(False)
    assert prioritize(task, now=NOW) == prioritize(task, now=NOW)
'''

DYNAMIC = '''"""A deliberately dynamic call that must stay unresolved."""
from legacy_tasks import priority


def dispatch(name: str):
    return getattr(priority, name)
'''

README = "# legacy tasks\n\nPriority rises with urgency and blocked tasks rank lowest.\n"

FILES = {
    "src/legacy_tasks/model.py": MODEL,
    "src/legacy_tasks/priority.py": PRIORITY,
    "src/legacy_tasks/dynamic.py": DYNAMIC,
    "tests/test_priority.py": TESTS,
    "README.md": README,
}


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _evidence(snapshot_id: str, path: str) -> EvidenceRef:
    text = FILES[path]
    return EvidenceRef(kind=EvidenceKind.SOURCE, snapshot_id=snapshot_id,
                       path=path, blob_sha256=_sha(text), start_byte=0,
                       end_byte=len(text.encode()))


def _envelope() -> Envelope:
    return Envelope(project_id=PROJECT, correlation_id=str(new_uuid()),
                    actor_id=ACTOR, idempotency_key=builders.IDEMPOTENCY,
                    base=BaseCoordinate(), config_hash=builders.CONFIG)


def candidate(origin_snapshot: str) -> CognitionCandidate:
    nodes = (
        CognitionNode(
            concept_key="legacy.task", kind="entity", title="Legacy task",
            responsibility="Represent a task and its blocked flag",
            public_contract={"inputs": [], "output": "Task",
                             "deterministic": True},
            provenance=Provenance.SOURCE_OBSERVED,
            evidence=(_evidence(origin_snapshot, "src/legacy_tasks/model.py"),)),
        CognitionNode(
            concept_key="legacy.priority", kind="domain_rule",
            title="Legacy priority",
            responsibility="Rank tasks and keep blocked tasks lowest",
            relations=("legacy.task",),
            public_contract={"inputs": ["Task", "now"], "output": "int",
                             "deterministic": True},
            constraints=("blocked tasks rank below executable tasks",),
            provenance=Provenance.SOURCE_OBSERVED,
            evidence=(_evidence(origin_snapshot,
                                "src/legacy_tasks/priority.py"),)),
    )
    edge = CognitionEdge(
        "legacy.priority", "legacy.task", "read_with",
        evidence=(_evidence(origin_snapshot, "src/legacy_tasks/priority.py"),),
        reason="priority reads the task's blocked state")
    binding = Binding(
        "legacy.priority",
        "code:src/legacy_tasks/priority.py#legacy_tasks.priority:prioritize:function",
        "realizes")
    return CognitionCandidate(
        envelope=_envelope(), origin="brownfield", map_key="legacy-tasks",
        nodes=nodes,
        managed_scope=(ManagedScope("src/**", "index", "legacy source"),
                       ManagedScope("tests/**", "observe", "behaviour only"),
                       ManagedScope(".venv/**", "exclude", "environment")),
        edges=(edge,), bindings=(binding,),
        author_context_id="ctx-elephant",
        candidate_id=str(new_uuid()),
    ).with_hash()


def design() -> DesignCandidate:
    return DesignCandidate(
        design_key="legacy-design",
        sections=(
            DesignSection("legacy.rules", "Recovered rules",
                          "legacy_tasks.priority",
                          {"rules": ["blocked ranks lowest"]}),
            DesignSection("legacy.interface", "Recovered interface",
                          "legacy_tasks.priority", {}),
            DesignSection("legacy.tests", "Recovered tests",
                          "legacy_tasks.priority", {}),
        ),
        modules=(
            DesignModule("legacy_tasks.model",
                         "src/legacy_tasks/model.py", ("legacy.task",), ()),
            DesignModule("legacy_tasks.priority",
                         "src/legacy_tasks/priority.py",
                         ("legacy.priority",), ("legacy_tasks.model",)),
        ),
        trace_matrix=(
            DesignTraceRow(
                "legacy.priority", "legacy.rules", "legacy_tasks.priority",
                symbol_keys=(symbol_key("legacy_tasks.priority", "prioritize",
                                        "function"),),
                contract_keys=("legacy.blocked",),
                constraints=("blocked tasks rank below executable tasks",)),
            DesignTraceRow(
                "legacy.priority", "legacy.interface", "legacy_tasks.priority",
                symbol_keys=(symbol_key("legacy_tasks.priority", "prioritize",
                                        "function"),),
                contract_keys=("legacy.blocked",)),
            DesignTraceRow(
                "legacy.task", "legacy.interface", "legacy_tasks.model",
                symbol_keys=(symbol_key("legacy_tasks.model", "Task", "class"),
                             symbol_key("legacy_tasks.model", "Task.is_blocked",
                                        "function")),
                contract_keys=()),
        ),
        module_assignments={
            "legacy.task": "legacy_tasks.model",
            "legacy.priority": "legacy_tasks.priority",
        },
    )


def skeleton() -> SkeletonIR:
    model = ModuleIR(
        module="legacy_tasks.model", path="src/legacy_tasks/model.py",
        stub_path="skeleton/legacy_tasks/model.pyi",
        responsibility_concepts=("legacy.task",),
        write_scope=("src/legacy_tasks/model.py",),
        symbols=(
            SymbolIR(symbol_key=symbol_key("legacy_tasks.model", "Task",
                                           "class"), kind="class",
                     qualname="Task"),
            SymbolIR(symbol_key=symbol_key("legacy_tasks.model",
                                           "Task.is_blocked", "function"),
                     kind="function", qualname="Task.is_blocked",
                     params=(Param("self", "positional_or_keyword",
                                   UNSPECIFIED, REQUIRED),),
                     returns="bool"),
        ),
    )
    priority = ModuleIR(
        module="legacy_tasks.priority", path="src/legacy_tasks/priority.py",
        stub_path="skeleton/legacy_tasks/priority.pyi",
        responsibility_concepts=("legacy.priority",),
        allowed_imports=("datetime", "legacy_tasks.model"),
        write_scope=("src/legacy_tasks/priority.py",),
        symbols=(
            SymbolIR(symbol_key=symbol_key("legacy_tasks.priority",
                                           "prioritize", "function"),
                     kind="function", qualname="prioritize",
                     params=(Param("task", "positional_or_keyword", "Task",
                                   REQUIRED),
                             Param("now", "keyword_only", "datetime",
                                   REQUIRED)),
                     returns="int",
                     local_contracts=(
                         LocalContract("legacy.blocked", "postcondition",
                                       "blocked(task) implies lower_rank(result)",
                                       "test"),
                     )),
        ),
    )
    return SkeletonIR(
        skeleton_key="legacy-core", modules=(model, priority),
        trace_matrix=(
            TraceRow("legacy.priority", "legacy.rules",
                     (symbol_key("legacy_tasks.priority", "prioritize",
                                 "function"),)),
            TraceRow("legacy.task", "legacy.interface",
                     (symbol_key("legacy_tasks.model", "Task", "class"),
                      symbol_key("legacy_tasks.model", "Task.is_blocked",
                                 "function"))),
        ),
    )


def _analysis(dsn, manifest, analysis_run_id, skeleton_ir=None):
    adapter = SittingDuckAdapter()
    try:
        bundle = AnalysisRunner(sitting_duck=adapter).run(
            manifest, analysis_run_id=analysis_run_id,
            skeleton=skeleton_ir)
    finally:
        adapter.close()
    writer = ResultWriter(dsn)
    writer.ensure_run(snapshot_id=manifest.snapshot_id,
                      run_key=bundle.run_key, config_hash=bundle.config_hash,
                      analysis_run_id=analysis_run_id)
    lease = writer.claim(analysis_run_id, owner="slice-b")
    writer.write(bundle, lease_token=lease.lease_token, attempt=lease.attempt)
    return bundle


def run(db) -> None:
    dsn = db["dsn"]
    store = CognitionStore(dsn)
    store.create_project(PROJECT, "legacy")
    store.create_actor(ACTOR, "human", "gate")
    store.create_map(MAP, PROJECT, "legacy-tasks")

    # 1-2: freeze origin bytes and produce facts; dynamic call stays unresolved.
    origin = SnapshotManifest(
        snapshot_id=ORIGIN, project_id=PROJECT, cognition_revision_id=None,
        design_revision_ids=(), skeleton_revision_ids=(),
        files=tuple(SourceBlob(path, text.encode())
                    for path, text in sorted(FILES.items())))
    SnapshotStore(dsn).freeze(origin)
    facts = _analysis(dsn, origin, ORIGIN_ANALYSIS)
    dynamic = [edge for edge in facts.edges
               if edge.evidence_json.get("path", "").endswith("dynamic.py")]
    check(dynamic and all(edge.confidence.value == "unresolved"
                          for edge in dynamic), dynamic)

    # 3-4: source-observed cognition -> independent review -> approval.
    candidate_obj = candidate(ORIGIN)
    candidate_id = store.insert_candidate(candidate_obj,
                                          author_actor_id=ACTOR)
    report = run_review(candidate_obj, "ctx-elephant",
                        FixtureReviewerFactory())
    report_id = store.insert_review(candidate_id, report)
    request = ApprovalRequest(
        actor_id=ACTOR, actor_kind="human",
        decision_record_id=str(new_uuid()), expected_base_revision_id=None,
        current_revision_id=None, rationale="current state accepted")
    decision_id = store.insert_decision(ACTOR, candidate_obj.content_hash,
                                        "approve", request.rationale)
    revision = build_approved_revision(
        candidate_obj, report, request, project_id=PROJECT, revision_no=1)
    revision_id = store.insert_revision(candidate_obj, revision,
                                        report_id=report_id,
                                        decision_id=decision_id)

    # 5: compile the recovered design and skeleton from the approved baseline.
    design_candidate = compile_design(
        {"status": "approved", "content": candidate_obj.content()},
        design())
    design_id = store.insert_design(design_candidate)
    ir = compile_skeleton(
        {"status": "approved", "content": design_candidate.to_dict()},
        {"status": "approved", "content": candidate_obj.content()},
        skeleton())
    skeleton_id = store.insert_skeleton(ir, design_revision_id=design_id)

    # 6: same Blob bytes, new cognition/design/skeleton coordinates.
    recovered = SnapshotManifest(
        snapshot_id=RECOVERED, project_id=PROJECT,
        cognition_revision_id=revision_id,
        design_revision_ids=(design_id,),
        skeleton_revision_ids=(skeleton_id,),
        files=origin.files)
    SnapshotStore(dsn).freeze(recovered)
    check(recovered.snapshot_hash != origin.snapshot_hash)
    equal(SnapshotStore(dsn).get(ORIGIN).cognition_revision_id, None)
    conn = connect(dsn)
    try:
        with transaction(conn):
            with conn.cursor() as cur:
                cur.execute("select count(distinct blob_sha256) as n from source_blobs")
                equal(cur.fetchone()["n"], len(FILES))
    finally:
        conn.close()
    recovered_bundle = _analysis(dsn, recovered, RECOVERED_ANALYSIS, ir)
    # 7: same source passes behaviour evidence on the new coordinates.
    manifest = TestManifest(
        snapshot_hash=recovered.snapshot_hash,
        test_paths=("tests/test_priority.py",),
        entries=(
            TestEntry("tests/test_priority.py::test_blocked",
                      ("legacy.blocked",)),
            TestEntry("tests/test_priority.py::test_deterministic",
                      ("legacy.blocked",)),
        ),
        dependency_lock_sha256="d" * 64,
        runner_config_hash=builders.CONFIG,
    )
    with tempfile.TemporaryDirectory() as temp:
        SnapshotStore(dsn).materialize(RECOVERED, temp)
        verification = PytestRunner().run(
            temp, manifest, snapshot_id=RECOVERED,
            verification_run_id=VERIFICATION)
    equal(behavior_status(verification, manifest).value, "pass")
    vwriter = VerificationWriter(dsn)
    vwriter.ensure_run(snapshot_id=RECOVERED, run_key=verification.run_key,
                       config_hash=verification.config_hash,
                       test_manifest_sha256=verification.test_manifest_sha256,
                       verification_run_id=VERIFICATION)
    vlease = vwriter.claim(VERIFICATION, owner="slice-b")
    vwriter.write(verification, lease_token=vlease.lease_token,
                  attempt=vlease.attempt)
    alignment = AlignmentService(dsn)
    plan = alignment.compute(ComputeRequest(
        project_id=PROJECT, map_id=MAP, old_snapshot_id=ORIGIN,
        new_snapshot_id=RECOVERED, base_revision_id=None,
        candidate_revision_id=revision_id,
        analysis_run_id=RECOVERED_ANALYSIS,
        verification_run_id=VERIFICATION))
    approval_hash = content_hash({"plan": plan.plan_hash, "human": "recover"})
    alignment.approve_plan(plan.plan_id, approval_hash)
    receipt = alignment.publish(plan.plan_id, map_id=MAP,
                                plan_hash=plan.plan_hash,
                                approval_hash=approval_hash,
                                expected_base_revision_id=None)
    equal(receipt.revision_id, revision_id)

    # 8-9: one function body changes; impact is bounded to the strong edge.
    evolved_files = dict(FILES)
    evolved_files["src/legacy_tasks/model.py"] = MODEL_V2
    evolved = SnapshotManifest(
        snapshot_id=EVOLVED, project_id=PROJECT,
        cognition_revision_id=revision_id,
        design_revision_ids=(design_id,),
        skeleton_revision_ids=(skeleton_id,),
        files=tuple(SourceBlob(path, text.encode())
                    for path, text in sorted(evolved_files.items())))
    SnapshotStore(dsn).freeze(evolved)
    evolved_bundle = _analysis(dsn, evolved, EVOLVED_ANALYSIS, ir)
    changed = [item for item in evolved_bundle.entities
               if item.semantic_key.endswith("Task.is_blocked:method")]
    equal(len(changed), 1)
    unchanged = [item for item in evolved_bundle.entities
                 if item.semantic_key.endswith("prioritize:function")]
    equal(len(unchanged), 1)
    # CAS: a stale expected base must not overwrite the recovered baseline.
    stale_plan = alignment.compute(ComputeRequest(
        project_id=PROJECT, map_id=MAP, old_snapshot_id=RECOVERED,
        new_snapshot_id=EVOLVED, base_revision_id=revision_id,
        candidate_revision_id=revision_id,
        analysis_run_id=EVOLVED_ANALYSIS,
        verification_run_id=VERIFICATION))
    stale_approval = content_hash({"plan": stale_plan.plan_hash, "human": "evolve"})
    alignment.approve_plan(stale_plan.plan_id, stale_approval)
    raises(CogcodeError, lambda: alignment.publish(
        stale_plan.plan_id, map_id=MAP, plan_hash=stale_plan.plan_hash,
        approval_hash=stale_approval,
        expected_base_revision_id=None), "stale CAS")
    # Recompute against the actual baseline and publish if no overlap.
    rebound = alignment.compute(ComputeRequest(
        project_id=PROJECT, map_id=MAP, old_snapshot_id=RECOVERED,
        new_snapshot_id=EVOLVED, base_revision_id=revision_id,
        candidate_revision_id=revision_id,
        analysis_run_id=EVOLVED_ANALYSIS,
        verification_run_id=VERIFICATION))
    rebound_approval = content_hash({"plan": rebound.plan_hash,
                                     "human": "rebased"})
    alignment.approve_plan(rebound.plan_id, rebound_approval)
    published = alignment.publish(
        rebound.plan_id, map_id=MAP, plan_hash=rebound.plan_hash,
        approval_hash=rebound_approval,
        expected_base_revision_id=revision_id)
    equal(published.snapshot_id, EVOLVED)


def main_entry() -> None:
    with fresh_database() as db:
        case("slice_b", lambda: run(db))
    main("Slice B brownfield")


if __name__ == "__main__":
    main_entry()
