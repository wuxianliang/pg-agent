"""Alignment computation and CAS publication (blueprint §11.3, §12)."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from ..alignment.drift import compare_drift
from ..alignment.impact import ImpactBudget, compute_impact
from ..alignment.plan import AlignmentPlan, PublishGuard, require_publishable
from ..domain.errors import CogcodeError, ErrorCode
from ..domain.ids import new_uuid
from ..storage.db import advisory_lock, connect, jsonb, transaction

__all__ = ["AlignmentService", "ComputeRequest", "PublishReceipt"]


def _uuid(value: object, path: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
        raise CogcodeError(ErrorCode.INVALID_REQUEST, "invalid UUID",
                           path=path) from None


@dataclass(frozen=True)
class ComputeRequest:
    project_id: str
    map_id: str
    old_snapshot_id: str
    new_snapshot_id: str
    base_revision_id: str | None
    candidate_revision_id: str
    analysis_run_id: str
    verification_run_id: str
    budget: ImpactBudget = ImpactBudget()


@dataclass(frozen=True)
class PublishReceipt:
    plan_id: str
    revision_id: str
    snapshot_id: str
    event_id: str
    alignment_id: str

    def to_dict(self) -> dict[str, str]:
        return {"plan_id": self.plan_id, "revision_id": self.revision_id,
                "snapshot_id": self.snapshot_id, "event_id": self.event_id,
                "alignment_id": self.alignment_id}


@dataclass
class _SnapshotInfo:
    snapshot_id: str
    snapshot_hash: str
    cognition_revision_id: str | None
    publish_status: str
    files: dict[str, str]


class AlignmentService:
    def __init__(self, dsn: str):
        if not isinstance(dsn, str) or not dsn:
            raise ValueError("dsn is required")
        self.dsn = dsn

    # -- compute ---------------------------------------------------------
    def compute(self, request: ComputeRequest) -> AlignmentPlan:
        old = self._snapshot(request.old_snapshot_id)
        new = self._snapshot(request.new_snapshot_id)
        old_entities = self._entities(request.old_snapshot_id,
                                      request.analysis_run_id)
        new_entities = self._entities(request.new_snapshot_id,
                                      request.analysis_run_id)
        # First publication may have no previous baseline; the candidate
        # revision still supplies the cognition graph and skeleton bindings.
        binding_revision = (request.base_revision_id
                            or request.candidate_revision_id)
        bound_keys, symbol_concepts = self._bindings(
            binding_revision, request.new_snapshot_id)
        old_bound, old_symbol_concepts = self._bindings(
            binding_revision, request.old_snapshot_id)
        bound = bound_keys | old_bound
        concepts: dict[str, set[str]] = {}
        for key, values in {**old_symbol_concepts, **symbol_concepts}.items():
            concepts.setdefault(key, set()).update(values)
        drift = compare_drift(old.files, new.files, old_entities, new_entities,
                              coordinate_changed=(
                                  old.cognition_revision_id
                                  != new.cognition_revision_id),
                              bound_keys=frozenset(bound))
        direct: set[str] = set()
        for change in drift.entities:
            if change.kind in ("unchanged", "added_bound"):
                continue
            direct.update(concepts.get(change.semantic_key, ()))
        for binding_concept, semantic_key in self._code_bindings(
                binding_revision):
            if semantic_key in {item.semantic_key for item in drift.entities
                                if item.kind != "unchanged"}:
                direct.add(binding_concept)
        edges = self._strong_edges(binding_revision)
        impact = compute_impact(direct, edges, request.budget)
        required = self._verified_contracts(request.verification_run_id)
        plan = AlignmentPlan(
            plan_id=str(new_uuid()),
            old_snapshot_id=old.snapshot_id,
            old_snapshot_hash=old.snapshot_hash,
            new_snapshot_id=new.snapshot_id,
            new_snapshot_hash=new.snapshot_hash,
            base_revision_id=request.base_revision_id,
            candidate_revision_id=request.candidate_revision_id,
            impact=impact.to_dict(),
            changes=drift.to_dict(),
            analysis_run_ids=(request.analysis_run_id,),
            verification_run_ids=(request.verification_run_id,),
            required_contracts=tuple(required),
            status="ready",
        )
        self._insert_plan(plan, request)
        return plan

    def approve_plan(self, plan_id: str, approval_hash: str) -> AlignmentPlan:
        plan = self.get_plan(plan_id)
        if not isinstance(approval_hash, str) or len(approval_hash) != 64:
            raise CogcodeError(ErrorCode.INVALID_REQUEST,
                               "approval_hash must be lowercase sha256")
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        "update alignment_plans set approval_hash = %s "
                        "where plan_id = %s and status = 'ready'",
                        (approval_hash, plan_id))
                    if cur.rowcount != 1:
                        raise CogcodeError(ErrorCode.STATE_CONFLICT,
                                           "plan is not ready for approval")
        finally:
            conn.close()
        return self.get_plan(plan_id)

    # -- publish ---------------------------------------------------------
    def publish(self, plan_id: str, *, map_id: str, plan_hash: str,
                approval_hash: str,
                expected_base_revision_id: str | None) -> PublishReceipt:
        plan = self.get_plan(plan_id)
        guard = PublishGuard(
            expected_base_revision_id=expected_base_revision_id,
            current_revision_id=expected_base_revision_id,
            expected_plan_hash=plan_hash, approval_hash=approval_hash)
        require_publishable(plan, guard)
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    advisory_lock(conn, f"cogcode:map:{map_id}")
                    cur.execute(
                        "select map_id, current_revision_id from maps "
                        "where map_id = %s for update", (map_id,))
                    map_row = cur.fetchone()
                    if map_row is None:
                        raise CogcodeError(ErrorCode.NOT_FOUND,
                                           "map not found", path="$.map_id")
                    if str(map_row["current_revision_id"]) != str(
                            expected_base_revision_id):
                        raise CogcodeError(
                            ErrorCode.BASELINE_CONFLICT,
                            "map baseline changed",
                            path="$.expected_base_revision_id",
                            details={"expected": expected_base_revision_id,
                                     "actual": str(map_row["current_revision_id"])},
                        )
                    cur.execute(
                        "select * from alignment_plans where plan_id = %s "
                        "for update", (plan_id,))
                    stored = cur.fetchone()
                    if stored is None or stored["status"] != "ready":
                        raise CogcodeError(ErrorCode.STATE_CONFLICT,
                                           "alignment plan is not ready")
                    if stored["plan_hash"] != plan_hash:
                        raise CogcodeError(ErrorCode.BASELINE_CONFLICT,
                                           "alignment plan hash changed")
                    if stored["approval_hash"] != approval_hash:
                        raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                                           "approval hash does not match")
                    cur.execute(
                        "select cognition_revision_id, publish_status "
                        "from code_snapshots where snapshot_id = %s for update",
                        (stored["new_snapshot_id"],))
                    snapshot = cur.fetchone()
                    if snapshot is None:
                        raise CogcodeError(ErrorCode.NOT_FOUND,
                                           "candidate snapshot not found")
                    if (snapshot["cognition_revision_id"] is None
                            or str(snapshot["cognition_revision_id"])
                            != str(stored["candidate_revision_id"])):
                        raise CogcodeError(
                            ErrorCode.INVALID_CANDIDATE,
                            "candidate snapshot has the wrong revision coordinate")
                    cur.execute(
                        "update code_snapshots set publish_status = 'published' "
                        "where snapshot_id = %s and publish_status = 'candidate'",
                        (stored["new_snapshot_id"],))
                    if cur.rowcount != 1:
                        raise CogcodeError(ErrorCode.STATE_CONFLICT,
                                           "snapshot is not publishable")
                    event_id = str(new_uuid())
                    cur.execute(
                        """
                        insert into events
                            (event_id, project_id, event_type, payload)
                        select %s, project_id, 'cognition.realigned', %s
                          from maps where map_id = %s
                        """,
                        (event_id, jsonb({
                            "map_id": map_id,
                            "plan_id": plan_id,
                            "revision_id": stored["candidate_revision_id"],
                            "snapshot_id": stored["new_snapshot_id"],
                            "plan_hash": plan_hash,
                        }), map_id),
                    )
                    alignment_id = str(new_uuid())
                    cur.execute(
                        """
                        insert into published_alignments
                            (alignment_id, map_id, revision_id, snapshot_id,
                             plan_hash, event_id)
                        values (%s, %s, %s, %s, %s, %s)
                        """,
                        (alignment_id, map_id, stored["candidate_revision_id"],
                         stored["new_snapshot_id"], plan_hash, event_id),
                    )
                    cur.execute(
                        "update maps set current_revision_id = %s where map_id = %s",
                        (stored["candidate_revision_id"], map_id))
                    cur.execute(
                        "update alignment_plans set status = 'published' "
                        "where plan_id = %s", (plan_id,))
            return PublishReceipt(plan_id=plan_id,
                                  revision_id=str(stored["candidate_revision_id"]),
                                  snapshot_id=str(stored["new_snapshot_id"]),
                                  event_id=event_id,
                                  alignment_id=alignment_id)
        finally:
            conn.close()

    # -- read helpers ----------------------------------------------------
    def get_plan(self, plan_id: str) -> AlignmentPlan:
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        "select * from alignment_plans where plan_id = %s",
                        (plan_id,))
                    row = cur.fetchone()
                    if row is None:
                        raise CogcodeError(ErrorCode.NOT_FOUND,
                                           "alignment plan not found")
                    return self._plan_from_row(row)
        finally:
            conn.close()

    @staticmethod
    def _array(value: Any) -> tuple[str, ...]:
        if value is None:
            return ()
        if isinstance(value, str):
            text = value.strip()
            if text.startswith("["):
                import json
                return tuple(str(item) for item in json.loads(text))
            if text.startswith("{") and text.endswith("}"):
                inner = text[1:-1].strip()
                return tuple(item.strip().strip('"') for item in inner.split(",")
                             if item.strip())
            return ()
        return tuple(str(item) for item in value)

    def _plan_from_row(self, row: dict[str, Any]) -> AlignmentPlan:
        return AlignmentPlan(
            plan_id=str(row["plan_id"]),
            old_snapshot_id=str(row["old_snapshot_id"]),
            old_snapshot_hash=row["old_snapshot_hash"],
            new_snapshot_id=str(row["new_snapshot_id"]),
            new_snapshot_hash=row["new_snapshot_hash"],
            base_revision_id=(None if row["base_revision_id"] is None
                              else str(row["base_revision_id"])),
            candidate_revision_id=str(row["candidate_revision_id"]),
            impact=dict(row["impact"] or {}),
            changes=dict(row["changes"] or {}),
            analysis_run_ids=self._array(row["analysis_run_ids"]),
            verification_run_ids=self._array(row["verification_run_ids"]),
            required_contracts=self._array(row["required_contracts"]),
            approval_hash=row["approval_hash"],
            status=row["status"],
            plan_hash=row["plan_hash"],
        )

    def _snapshot(self, snapshot_id: str) -> _SnapshotInfo:
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        "select snapshot_id, snapshot_hash, cognition_revision_id, "
                        "publish_status from code_snapshots where snapshot_id = %s",
                        (snapshot_id,))
                    row = cur.fetchone()
                    if row is None:
                        raise CogcodeError(ErrorCode.NOT_FOUND,
                                           "snapshot not found")
                    cur.execute(
                        "select path, blob_sha256 from snapshot_files "
                        "where snapshot_id = %s", (snapshot_id,))
                    files = {item["path"]: item["blob_sha256"]
                             for item in cur.fetchall()}
                    return _SnapshotInfo(
                        snapshot_id=str(row["snapshot_id"]),
                        snapshot_hash=row["snapshot_hash"],
                        cognition_revision_id=(None if row["cognition_revision_id"]
                                               is None else str(row["cognition_revision_id"])),
                        publish_status=row["publish_status"], files=files)
        finally:
            conn.close()

    def _entities(self, snapshot_id: str,
                  analysis_run_id: str) -> dict[str, dict[str, Any]]:
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        "select semantic_key, path, blob_sha256, occurrence_index, "
                        "match_ambiguous, signature_hash, body_hash, extractor_status "
                        "from code_entities where snapshot_id = %s "
                        "and analysis_run_id = %s", (snapshot_id, analysis_run_id))
                    result: dict[str, dict[str, Any]] = {}
                    for row in cur.fetchall():
                        key = row["semantic_key"]
                        if row["occurrence_index"]:
                            key = f"{key}:{row['occurrence_index']}"
                        result[key] = dict(row)
                    return result
        finally:
            conn.close()

    def _bindings(self, revision_id: str | None,
                  snapshot_id: str) -> tuple[set[str], dict[str, set[str]]]:
        if revision_id is None:
            return set(), {}
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        "select ss.semantic_key, st.concept_key "
                        "from snapshot_skeletons sk "
                        "join skeleton_symbols ss on ss.skeleton_revision_id = sk.skeleton_revision_id "
                        "join skeleton_trace st on st.skeleton_revision_id = sk.skeleton_revision_id "
                        "and st.symbol_key = ss.symbol_key "
                        "where sk.snapshot_id = %s", (snapshot_id,))
                    bound: set[str] = set()
                    concepts: dict[str, set[str]] = {}
                    for row in cur.fetchall():
                        bound.add(row["semantic_key"])
                        concepts.setdefault(row["semantic_key"], set()).add(
                            row["concept_key"])
                    return bound, concepts
        finally:
            conn.close()

    def _strong_edges(self, revision_id: str | None) -> list[dict[str, Any]]:
        if revision_id is None:
            return []
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        "select from_key, to_key, kind, strength "
                        "from cognition_edges where revision_id = %s "
                        "and strength = 'strong'", (revision_id,))
                    return [{"edge_id": f"{row['from_key']}->{row['to_key']}:{row['kind']}",
                             "from": row["from_key"], "to": row["to_key"],
                             "kind": row["kind"], "strength": row["strength"]}
                            for row in cur.fetchall()]
        finally:
            conn.close()

    def _code_bindings(self, revision_id: str | None):
        if revision_id is None:
            return ()
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        "select concept_key, target from cognition_bindings "
                        "where revision_id = %s and target like 'code:%%'",
                        (revision_id,))
                    result = []
                    for row in cur.fetchall():
                        target = row["target"]
                        semantic = target.rsplit("#", 1)[-1]
                        result.append((row["concept_key"], semantic))
                    return tuple(result)
        finally:
            conn.close()

    def _verified_contracts(self, verification_run_id: str) -> tuple[str, ...]:
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        "select distinct contract_key from "
                        "verification_case_contracts where verification_run_id = %s "
                        "and status = 'passed' order by contract_key",
                        (verification_run_id,))
                    return tuple(row["contract_key"] for row in cur.fetchall())
        finally:
            conn.close()

    def _insert_plan(self, plan: AlignmentPlan,
                     request: ComputeRequest) -> None:
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        insert into alignment_plans
                            (plan_id, old_snapshot_id, new_snapshot_id,
                             base_revision_id, candidate_revision_id, impact,
                             status, plan_hash, approval_hash,
                             old_snapshot_hash, new_snapshot_hash, changes,
                             analysis_run_ids, verification_run_ids,
                             required_contracts)
                        values (%s, %s, %s, %s, %s, %s, %s, %s, %s,
                                %s, %s, %s, %s::uuid[], %s::uuid[], %s::text[])
                        """,
                        (plan.plan_id, plan.old_snapshot_id,
                         plan.new_snapshot_id, plan.base_revision_id,
                         plan.candidate_revision_id, jsonb(plan.impact),
                         plan.status, plan.plan_hash, plan.approval_hash,
                         plan.old_snapshot_hash, plan.new_snapshot_hash,
                         jsonb(plan.changes), list(plan.analysis_run_ids),
                         list(plan.verification_run_ids),
                         list(plan.required_contracts)),
                    )
        finally:
            conn.close()
