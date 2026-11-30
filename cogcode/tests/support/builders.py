"""Shared deterministic builders for unit/integration/slice gates."""
from __future__ import annotations

import uuid

from cogcode.cognition.models import (
    Binding, CognitionCandidate, CognitionEdge, CognitionNode, ManagedScope,
    Provenance, RequirementCoverage, ReviewConclusion, ReviewReport,
)
from cogcode.compiler.design import (
    DesignCandidate, DesignModule, DesignSection, DesignTraceRow,
)
from cogcode.domain.envelope import BaseCoordinate, Envelope
from cogcode.domain.evidence import EvidenceKind, EvidenceRef
from cogcode.domain.ids import symbol_key
from cogcode.skeleton.ir import (
    GlobalInvariant, LocalContract, ModuleIR, SkeletonIR, SymbolIR, TraceRow,
)
from cogcode.skeleton.signature import REQUIRED, UNSPECIFIED, Param

PROJECT = "33333333-3333-4333-8333-333333333333"
CORRELATION = "44444444-4444-4444-8444-444444444444"
ACTOR = "55555555-5555-4555-8555-555555555555"
SNAPSHOT = "11111111-1111-4111-8111-111111111111"
ANALYSIS = "77777777-7777-4777-8777-777777777777"
VERIFICATION = "22222222-2222-4222-8222-222222222222"
CANDIDATE_ID = "66666666-6666-4666-8666-666666666666"
BLOB = "a" * 64
CONFIG = "c" * 64
IDEMPOTENCY = "b" * 64


def envelope(*, base: BaseCoordinate | None = None) -> Envelope:
    return Envelope(project_id=PROJECT, correlation_id=CORRELATION,
                    actor_id=ACTOR, idempotency_key=IDEMPOTENCY,
                    base=base or BaseCoordinate(), config_hash=CONFIG)


def test_evidence(testcase_id: str = "tests/test_priority.py::test_blocked") -> EvidenceRef:
    return EvidenceRef(kind=EvidenceKind.TEST, verification_run_id=VERIFICATION,
                       testcase_id=testcase_id)


def source_evidence(path: str = "src/task_system/priority.py") -> EvidenceRef:
    return EvidenceRef(kind=EvidenceKind.SOURCE, snapshot_id=SNAPSHOT,
                       path=path, blob_sha256=BLOB, start_byte=0, end_byte=10)


def cognition_candidate() -> CognitionCandidate:
    nodes = (
        CognitionNode(
            concept_key="task", kind="entity", title="Task",
            responsibility="Represent a task and its blocked state",
            public_contract={"inputs": [], "output": "Task",
                             "deterministic": True},
            constraints=(), provenance=Provenance.MODEL_INFERRED,
        ),
        CognitionNode(
            concept_key="task.priority", kind="domain_rule",
            title="Task priority", relations=("task",),
            responsibility="Compute a stable integer priority from deadline and blocked state",
            public_contract={"inputs": ["Task", "now"], "output": "int",
                             "deterministic": True},
            constraints=("blocked tasks must not rank above executable tasks",
                         "now must be injected"),
            provenance=Provenance.MODEL_INFERRED,
        ),
        CognitionNode(
            concept_key="priority.deterministic", kind="invariant",
            title="Priority determinism", relations=("task.priority",),
            responsibility="Same task and now produce the same score",
            public_contract={"inputs": ["Task", "now"], "output": "bool",
                             "deterministic": True},
            constraints=(), provenance=Provenance.MODEL_INFERRED,
        ),
    )
    edges = (
        CognitionEdge(from_key="task.priority", to_key="task",
                      kind="read_with", evidence=(test_evidence(),),
                      reason="priority reads the task's blocked state"),
    )
    bindings = (
        Binding(concept_key="task.priority",
                target="design:priority-design:priority.rules",
                binding_kind="realizes"),
    )
    return CognitionCandidate(
        envelope=envelope(), origin="greenfield", map_key="task-system",
        nodes=nodes,
        managed_scope=(
            ManagedScope("src/**", "index", "product source"),
            ManagedScope("tests/**", "observe", "behaviour evidence only"),
            ManagedScope(".venv/**", "exclude", "third-party environment"),
        ),
        edges=edges, bindings=bindings,
        requirement_coverage=(
            RequirementCoverage("REQ-1", concept_key="task.priority"),
            RequirementCoverage("REQ-2", concept_key="task"),
            RequirementCoverage("REQ-3", concept_key="priority.deterministic"),
        ),
        author_context_id="ctx-elephant",
        candidate_id=CANDIDATE_ID,
    ).with_hash()


def design_candidate() -> DesignCandidate:
    sections = (
        DesignSection("priority.rules", "Priority rules", "task_system.priority",
                      {"rules": ["blocked ranks lower", "now is injected"]}),
        DesignSection("priority.interface", "Priority interface",
                      "task_system.priority", {"functions": ["prioritize"]}),
        DesignSection("priority.tests", "Priority tests", "task_system.priority",
                      {"contracts": ["priority.deterministic"]}),
    )
    modules = (
        DesignModule("task_system.model", "src/task_system/model.py",
                     ("task",), ()),
        DesignModule("task_system.priority", "src/task_system/priority.py",
                     ("task.priority", "priority.deterministic"),
                     ("task_system.model",)),
    )
    rows = (
        DesignTraceRow(
            "task.priority", "priority.rules", "task_system.priority",
            symbol_keys=(symbol_key("task_system.priority", "prioritize",
                                    "function"),),
            contract_keys=("priority.aware_now", "priority.blocked"),
            constraints=("blocked tasks must not rank above executable tasks",
                         "now must be injected"),
            check_mode="test"),
        DesignTraceRow(
            "task.priority", "priority.interface", "task_system.priority",
            symbol_keys=(symbol_key("task_system.priority", "prioritize",
                                    "function"),),
            contract_keys=("priority.aware_now",), constraints=(),
            check_mode="test"),
        DesignTraceRow(
            "task", "priority.interface", "task_system.model",
            symbol_keys=(symbol_key("task_system.model", "Task", "class"),
                         symbol_key("task_system.model", "Task.is_blocked",
                                    "function")),
            contract_keys=(), constraints=(), check_mode="ast"),
        DesignTraceRow(
            "priority.deterministic", "priority.tests",
            "task_system.priority",
            symbol_keys=(symbol_key("task_system.priority", "prioritize",
                                    "function"),),
            contract_keys=("priority.deterministic",), constraints=(),
            check_mode="test"),
    )
    return DesignCandidate(
        design_key="priority-design", sections=sections, modules=modules,
        trace_matrix=rows,
        module_assignments={
            "task": "task_system.model",
            "task.priority": "task_system.priority",
            "priority.deterministic": "task_system.priority",
        },
    )


def skeleton_ir() -> SkeletonIR:
    model_module = ModuleIR(
        module="task_system.model", path="src/task_system/model.py",
        stub_path="skeleton/task_system/model.pyi",
        responsibility_concepts=("task",), write_scope=("src/task_system/model.py",),
        symbols=(
            SymbolIR(symbol_key=symbol_key("task_system.model", "Task", "class"),
                     kind="class", qualname="Task"),
            SymbolIR(symbol_key=symbol_key("task_system.model",
                                           "Task.is_blocked", "function"),
                     kind="function", qualname="Task.is_blocked",
                     params=(Param("self", "positional_or_keyword",
                                   UNSPECIFIED, REQUIRED),),
                     returns="bool"),
        ),
    )
    priority_module = ModuleIR(
        module="task_system.priority", path="src/task_system/priority.py",
        stub_path="skeleton/task_system/priority.pyi",
        responsibility_concepts=("task.priority", "priority.deterministic"),
        allowed_imports=("datetime", "task_system.model"),
        write_scope=("src/task_system/priority.py", "tests/test_priority.py"),
        symbols=(
            SymbolIR(symbol_key=symbol_key("task_system.priority",
                                           "prioritize", "function"),
                     kind="function", qualname="prioritize",
                     params=(Param("task", "positional_or_keyword", "Task",
                                   REQUIRED),
                             Param("now", "keyword_only", "datetime",
                                   REQUIRED)),
                     returns="int",
                     allowed_calls=("task_system.model.Task.is_blocked",),
                     local_contracts=(
                         LocalContract("priority.aware_now", "precondition",
                                       "now.tzinfo is not None", "test"),
                         LocalContract("priority.blocked", "postcondition",
                                       "blocked(task) implies lower_rank(result)",
                                       "test"),
                     )),
        ),
    )
    return SkeletonIR(
        skeleton_key="task-core", modules=(model_module, priority_module),
        global_invariants=(
            GlobalInvariant("priority.deterministic",
                            "same_task_and_now_implies_same_score",
                            (symbol_key("task_system.priority", "prioritize",
                                        "function"),),
                            ("property_test",), "test"),
        ),
        trace_matrix=(
            TraceRow("task.priority", "priority.rules",
                     (symbol_key("task_system.priority", "prioritize",
                                 "function"),)),
            TraceRow("task", "priority.interface",
                     (symbol_key("task_system.model", "Task", "class"),
                      symbol_key("task_system.model", "Task.is_blocked",
                                 "function"))),
            TraceRow("priority.deterministic", "priority.tests",
                     (symbol_key("task_system.priority", "prioritize",
                                 "function"),)),
        ),
    )


def approved_report(candidate: CognitionCandidate) -> ReviewReport:
    return ReviewReport(
        candidate_id=CANDIDATE_ID, candidate_hash=candidate.content_hash,
        reviewer_context_id="ctx-goldfish", decision=ReviewConclusion.APPROVE,
        findings=(), persona_hash="d" * 64, prompt_hash="e" * 64,
        input_hash="f" * 64, output_hash="0" * 64,
    )


def stable(name: str, value: object) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"cogcode:{name}:{value}"))
