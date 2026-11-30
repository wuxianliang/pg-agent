"""Cognition/design/skeleton persistence and projections."""
from __future__ import annotations

import uuid
from typing import Any

from ..compiler.design import DesignCandidate
from ..cognition.models import CognitionCandidate, CognitionRevision, ReviewReport
from ..domain.canonical import content_hash
from ..domain.errors import CogcodeError, ErrorCode
from ..domain.ids import new_uuid, stable_uuid
from ..skeleton.ir import SkeletonIR, SymbolIR
from ..storage.db import connect, jsonb, transaction

__all__ = ["CognitionStore"]


def _uuid(value: object, path: str = "$") -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
        raise CogcodeError(ErrorCode.INVALID_REQUEST, "invalid UUID",
                           path=path) from None


def _semantic_key(symbol: SymbolIR) -> str:
    if symbol.kind == "function" and "." in symbol.qualname:
        return f"{symbol.module}:{symbol.qualname}:method"
    return symbol.symbol_key


class CognitionStore:
    def __init__(self, dsn: str):
        if not isinstance(dsn, str) or not dsn:
            raise ValueError("dsn is required")
        self.dsn = dsn

    # -- identity --------------------------------------------------------
    def create_project(self, project_id: str, name: str) -> str:
        project = _uuid(project_id, "$.project_id")
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        "insert into projects (project_id, name) values (%s, %s) "
                        "on conflict (project_id) do nothing", (project, name))
            return project
        finally:
            conn.close()

    def create_actor(self, actor_id: str, kind: str, display: str) -> str:
        actor = _uuid(actor_id, "$.actor_id")
        if kind not in ("human", "model", "system"):
            raise CogcodeError(ErrorCode.INVALID_REQUEST, "invalid actor kind")
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        "insert into actors (actor_id, kind, display) "
                        "values (%s, %s, %s) on conflict (actor_id) do nothing",
                        (actor, kind, display))
            return actor
        finally:
            conn.close()

    def create_map(self, map_id: str, project_id: str, map_key: str,
                   current_revision_id: str | None = None) -> str:
        identifier = _uuid(map_id, "$.map_id")
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        "insert into maps (map_id, project_id, map_key, "
                        "current_revision_id) values (%s, %s, %s, %s) "
                        "on conflict (map_id) do nothing",
                        (identifier, project_id, map_key,
                         None if current_revision_id is None
                         else _uuid(current_revision_id,
                                    "$.current_revision_id")))
            return identifier
        finally:
            conn.close()

    # -- cognition -------------------------------------------------------
    def insert_candidate(self, candidate: CognitionCandidate,
                         *, author_actor_id: str | None = None) -> str:
        candidate_id = candidate.candidate_id or str(new_uuid())
        _uuid(candidate_id, "$.candidate_id")
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        "select candidate_hash from cognition_candidates "
                        "where candidate_id = %s", (candidate_id,))
                    row = cur.fetchone()
                    if row is not None:
                        if row["candidate_hash"] != candidate.content_hash:
                            raise CogcodeError(
                                ErrorCode.STATE_CONFLICT,
                                "candidate id already has different content")
                        return candidate_id
                    cur.execute(
                        """
                        insert into cognition_candidates
                            (candidate_id, project_id, candidate_hash, content,
                             author_actor_id, author_context_id, status)
                        values (%s, %s, %s, %s, %s, %s, 'draft')
                        """,
                        (candidate_id, candidate.envelope.project_id,
                         candidate.content_hash, jsonb(candidate.content()),
                         author_actor_id, candidate.author_context_id),
                    )
            return candidate_id
        finally:
            conn.close()

    def insert_review(self, candidate_id: str,
                      report: ReviewReport) -> str:
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        "select report_id from review_reports where report_hash = %s",
                        (report.content_hash,))
                    row = cur.fetchone()
                    if row is not None:
                        return str(row["report_id"])
                    report_id = str(new_uuid())
                    cur.execute(
                        """
                        insert into review_reports
                            (report_id, candidate_id, candidate_hash,
                             reviewer_context_id, persona_hash, prompt_hash,
                             input_hash, output_hash, report_hash, decision,
                             findings)
                        values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (report_id, candidate_id, report.candidate_hash,
                         report.reviewer_context_id, report.persona_hash,
                         report.prompt_hash, report.input_hash,
                         report.output_hash, report.content_hash,
                         report.decision.value,
                         jsonb([item.to_dict() for item in report.findings])),
                    )
                    return report_id
        finally:
            conn.close()

    def insert_decision(self, actor_id: str, subject_hash: str,
                        decision: str, rationale: str) -> str:
        decision_id = str(new_uuid())
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        insert into decisions
                            (decision_record_id, actor_id, subject_hash,
                             decision, rationale)
                        values (%s, %s, %s, %s, %s)
                        """,
                        (decision_id, actor_id, subject_hash, decision,
                         rationale),
                    )
            return decision_id
        finally:
            conn.close()

    def insert_revision(self, candidate: CognitionCandidate,
                        revision: CognitionRevision, *,
                        report_id: str, decision_id: str,
                        status: str = "approved") -> str:
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        "select revision_id from cognition_revisions "
                        "where content_hash = %s", (revision.content_hash,))
                    row = cur.fetchone()
                    if row is not None:
                        return str(row["revision_id"])
                    cur.execute(
                        """
                        insert into cognition_revisions
                            (revision_id, project_id, revision_no, content_hash,
                             candidate_id, review_report_id, decision_record_id,
                             content, status)
                        values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (revision.revision_id, revision.project_id,
                         revision.revision_no, revision.content_hash,
                         candidate.candidate_id or revision.candidate_id,
                         report_id, decision_id, jsonb(revision.content),
                         status),
                    )
                    for node in candidate.nodes:
                        cur.execute(
                            """
                            insert into cognition_nodes
                                (revision_id, concept_key, kind, title,
                                 responsibility, public_contract, constraints,
                                 side_effects, provenance, confidence, node_hash,
                                 status)
                            values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                            """,
                            (revision.revision_id, node.concept_key,
                             node.kind, node.title, node.responsibility,
                             jsonb(node.public_contract),
                             jsonb(list(node.constraints)),
                             jsonb(list(node.side_effects)),
                             node.provenance.value, node.confidence,
                             node.node_hash, node.status.value),
                        )
                    for edge in candidate.edges:
                        cur.execute(
                            """
                            insert into cognition_edges
                                (revision_id, from_key, to_key, kind, strength,
                                 evidence)
                            values (%s, %s, %s, %s, %s, %s)
                            """,
                            (revision.revision_id, edge.from_key, edge.to_key,
                             edge.kind, edge.strength.value,
                             jsonb([item.to_dict() for item in edge.evidence])),
                        )
                    for binding in candidate.bindings:
                        cur.execute(
                            """
                            insert into cognition_bindings
                                (revision_id, concept_key, target, binding_kind,
                                 evidence)
                            values (%s, %s, %s, %s, %s)
                            """,
                            (revision.revision_id, binding.concept_key,
                             binding.target, binding.binding_kind,
                             jsonb([item.to_dict()
                                    for item in binding.evidence])),
                        )
            return revision.revision_id
        finally:
            conn.close()

    def set_current_revision(self, map_id: str, revision_id: str,
                             *, expected: str | None = None) -> None:
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute("select current_revision_id from maps "
                                "where map_id = %s for update", (map_id,))
                    row = cur.fetchone()
                    if row is None:
                        raise CogcodeError(ErrorCode.NOT_FOUND, "map not found")
                    current = (None if row["current_revision_id"] is None
                               else str(row["current_revision_id"]))
                    if expected is not None and current != expected:
                        raise CogcodeError(ErrorCode.BASELINE_CONFLICT,
                                           "map baseline changed")
                    cur.execute(
                        "update maps set current_revision_id = %s where map_id = %s",
                        (revision_id, map_id))
        finally:
            conn.close()

    def get_map(self, map_id: str) -> dict[str, Any]:
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute("select * from maps where map_id = %s", (map_id,))
                    row = cur.fetchone()
                    if row is None:
                        raise CogcodeError(ErrorCode.NOT_FOUND, "map not found")
                    return dict(row)
        finally:
            conn.close()

    # -- design / skeleton ----------------------------------------------
    def insert_design(self, design: DesignCandidate, *,
                      base_revision_id: str | None = None,
                      status: str = "approved") -> str:
        revision_id = str(stable_uuid("design-revision", design.content_hash))
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute("select revision_id from design_revisions "
                                "where content_hash = %s", (design.content_hash,))
                    row = cur.fetchone()
                    if row is not None:
                        return str(row["revision_id"])
                    cur.execute(
                        """
                        insert into design_revisions
                            (revision_id, content_hash, content, status)
                        values (%s, %s, %s, %s)
                        """,
                        (revision_id, design.content_hash,
                         jsonb(design.content()), status),
                    )
                    for section in design.sections:
                        cur.execute(
                            "insert into design_sections "
                            "(design_revision_id, section_key, module, content) "
                            "values (%s, %s, %s, %s)",
                            (revision_id, section.section_key, section.module,
                             jsonb(section.content)))
            return revision_id
        finally:
            conn.close()

    def insert_skeleton(self, ir: SkeletonIR, *, design_revision_id: str,
                        status: str = "approved") -> str:
        revision_id = str(stable_uuid("skeleton-revision", ir.content_hash))
        design_revision_id = _uuid(design_revision_id, "$.design_revision_id")
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute("select revision_id from skeleton_revisions "
                                "where content_hash = %s", (ir.content_hash,))
                    row = cur.fetchone()
                    if row is not None:
                        return str(row["revision_id"])
                    cur.execute(
                        """
                        insert into skeleton_revisions
                            (revision_id, content_hash, content, status)
                        values (%s, %s, %s, %s)
                        """,
                        (revision_id, ir.content_hash, jsonb(ir.content()),
                         status),
                    )
                    for module in ir.modules:
                        for symbol in module.symbols:
                            signature = symbol.expected_signature()
                            cur.execute(
                                """
                                insert into skeleton_symbols
                                    (skeleton_revision_id, symbol_key,
                                     semantic_key, module, path, kind,
                                     signature, allowed_calls, write_scope)
                                values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                                """,
                                (revision_id, symbol.symbol_key,
                                 _semantic_key(symbol), module.module,
                                 module.path, symbol.kind,
                                 jsonb({} if signature is None
                                       else signature.to_dict()),
                                 jsonb(list(symbol.allowed_calls)),
                                 jsonb(list(module.write_scope))),
                            )
                    for row in ir.trace_matrix:
                        for symbol_key in row.symbol_keys:
                            cur.execute(
                                """
                                insert into skeleton_trace
                                    (skeleton_revision_id, design_revision_id,
                                     concept_key, design_section_key, symbol_key)
                                values (%s, %s, %s, %s, %s)
                                on conflict do nothing
                                """,
                                (revision_id, design_revision_id,
                                 row.concept_key, row.design_section,
                                 symbol_key),
                            )
                    for symbol in ir.all_symbols():
                        for contract in symbol.local_contracts:
                            cur.execute(
                                """
                                insert into contract_bindings
                                    (skeleton_revision_id, contract_key,
                                     symbol_key, check_mode, required_evidence)
                                values (%s, %s, %s, %s, %s)
                                on conflict do nothing
                                """,
                                (revision_id, contract.contract_key,
                                 symbol.symbol_key, contract.check_mode,
                                 jsonb([])),
                            )
                    for invariant in ir.global_invariants:
                        for symbol_key in invariant.applies_to:
                            cur.execute(
                                """
                                insert into contract_bindings
                                    (skeleton_revision_id, contract_key,
                                     symbol_key, check_mode, required_evidence)
                                values (%s, %s, %s, %s, %s)
                                on conflict do nothing
                                """,
                                (revision_id, invariant.invariant_key,
                                 symbol_key, invariant.check_mode,
                                 jsonb(list(invariant.required_evidence))),
                            )
            return revision_id
        finally:
            conn.close()
