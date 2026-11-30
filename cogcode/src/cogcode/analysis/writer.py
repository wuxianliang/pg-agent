"""Result Writer: validate and persist an AnalysisResultBundle (§8.4, §11.2)."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from ..domain.errors import CogcodeError, ErrorCode
from ..storage.db import connect, jsonb, transaction
from .bundle import verify_bundle_against_snapshot
from .model import AnalysisResultBundle

__all__ = ["ResultWriter"]


def _uuid(value: object, path: str = "$") -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
        raise CogcodeError(ErrorCode.INVALID_REQUEST, "invalid UUID",
                           path=path) from None


@dataclass(frozen=True)
class RunLease:
    analysis_run_id: str
    attempt: int
    lease_token: str
    expires_at: str


class ResultWriter:
    def __init__(self, dsn: str):
        if not isinstance(dsn, str) or not dsn:
            raise ValueError("dsn is required")
        self.dsn = dsn

    def ensure_run(self, *, snapshot_id: str, run_key: str,
                   config_hash: str,
                   analysis_run_id: str | None = None) -> str:
        snapshot = _uuid(snapshot_id, "$.snapshot_id")
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        "select analysis_run_id, status, bundle_sha256 "
                        "from analysis_runs where run_key = %s", (run_key,))
                    row = cur.fetchone()
                    if row is not None:
                        return str(row["analysis_run_id"])
                    run_id = (str(uuid.UUID(str(analysis_run_id)))
                              if analysis_run_id is not None
                              else str(uuid.uuid4()))
                    cur.execute(
                        "select snapshot_hash from code_snapshots "
                        "where snapshot_id = %s", (snapshot,))
                    snapshot_row = cur.fetchone()
                    if snapshot_row is None:
                        raise CogcodeError(ErrorCode.NOT_FOUND,
                                           "snapshot not found",
                                           path="$.snapshot_id")
                    cur.execute(
                        """
                        insert into analysis_runs
                            (analysis_run_id, snapshot_id, snapshot_hash,
                             run_key, config_hash, status)
                        values (%s, %s, %s, %s, %s, 'queued')
                        """,
                        (run_id, snapshot, snapshot_row["snapshot_hash"],
                         run_key, config_hash),
                    )
                    return run_id
        finally:
            conn.close()

    def claim(self, analysis_run_id: str, *, owner: str,
              lease_ms: int = 30_000) -> RunLease:
        run_id = _uuid(analysis_run_id, "$.analysis_run_id")
        if not 1_000 <= lease_ms <= 300_000:
            raise CogcodeError(ErrorCode.INVALID_REQUEST,
                               "lease_ms out of range", path="$.lease_ms")
        token = str(uuid.uuid4())
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        update analysis_runs
                           set status = 'running',
                               lease_owner = %s,
                               lease_token = %s,
                               attempt = attempt + 1,
                               expires_at = now() + (%s::bigint * interval '1 millisecond')
                         where analysis_run_id = %s
                           and (status in ('queued', 'expired')
                                or (status = 'running' and expires_at < now()))
                        returning attempt, expires_at
                        """,
                        (owner, token, lease_ms, run_id),
                    )
                    row = cur.fetchone()
                    if row is None:
                        raise CogcodeError(
                            ErrorCode.STATE_CONFLICT,
                            "analysis run is not claimable",
                            path="$.analysis_run_id",
                        )
                    return RunLease(str(run_id), int(row["attempt"]), token,
                                    str(row["expires_at"]))
        finally:
            conn.close()

    def write(self, bundle: AnalysisResultBundle, *,
              lease_token: str | None = None,
              attempt: int | None = None) -> str:
        bundle.validate()
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        "select * from analysis_runs where analysis_run_id = %s "
                        "for update", (bundle.analysis_run_id,))
                    run = cur.fetchone()
                    if run is None:
                        raise CogcodeError(ErrorCode.NOT_FOUND,
                                           "analysis run not found",
                                           path="$.analysis_run_id")
                    if run["status"] == "succeeded":
                        if run["bundle_sha256"] == bundle.bundle_sha256:
                            return bundle.bundle_sha256
                        raise CogcodeError(
                            ErrorCode.RESULT_BUNDLE_INVALID,
                            "a different bundle was already accepted for this run",
                            path="$.bundle_sha256")
                    if broadcast := (run["run_key"] != bundle.run_key
                                     or run["snapshot_hash"] != bundle.snapshot_hash
                                     or run["config_hash"] != bundle.config_hash):
                        raise CogcodeError(
                            ErrorCode.RESULT_BUNDLE_INVALID,
                            "bundle coordinates do not match the run",
                            path="$",
                            details={"run_key": run["run_key"],
                                     "bundle_run_key": bundle.run_key},
                        )
                    if lease_token is not None:
                        if run["lease_token"] != lease_token:
                            raise CogcodeError(
                                ErrorCode.RESULT_BUNDLE_INVALID,
                                "late or stale lease token",
                                path="$.lease_token")
                        if attempt is not None and run["attempt"] != attempt:
                            raise CogcodeError(
                                ErrorCode.RESULT_BUNDLE_INVALID,
                                "stale attempt",
                                path="$.attempt")
                    snapshot_files = self._snapshot_files(
                        cur, bundle.snapshot_id)
                    verify_bundle_against_snapshot(bundle, snapshot_files)
                    self._insert_rows(cur, bundle)
                    cur.execute(
                        """
                        update analysis_runs
                           set status = 'succeeded',
                               bundle_sha256 = %s,
                               expires_at = null
                         where analysis_run_id = %s
                        """,
                        (bundle.bundle_sha256, bundle.analysis_run_id),
                    )
                    self._event(cur, bundle)
            return bundle.bundle_sha256
        finally:
            conn.close()

    @staticmethod
    def _snapshot_files(cur, snapshot_id: str) -> dict[str, str]:
        cur.execute("select path, blob_sha256 from snapshot_files "
                    "where snapshot_id = %s", (snapshot_id,))
        return {row["path"]: row["blob_sha256"] for row in cur.fetchall()}

    @staticmethod
    def _insert_rows(cur, bundle: AnalysisResultBundle) -> None:
        for row in bundle.files:
            cur.execute(
                """
                insert into analysis_files
                    (analysis_run_id, path, blob_sha256, status, raw_nodes, entities)
                values (%s, %s, %s, %s, %s, %s)
                """,
                (bundle.analysis_run_id, row["path"], row["blob_sha256"],
                 row["status"], int(row["raw_nodes"]), int(row["entities"])),
            )
        for entity in bundle.entities:
            cur.execute(
                """
                insert into code_entities
                    (analysis_run_id, snapshot_id, path, blob_sha256,
                     semantic_key, occurrence_index, match_ambiguous, kind,
                     signature_hash, body_hash, extractor_status,
                     start_byte, end_byte)
                values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (bundle.analysis_run_id, bundle.snapshot_id, entity.path,
                 entity.blob_sha256, entity.semantic_key,
                 entity.occurrence_index, entity.match_ambiguous,
                 entity.kind, entity.signature_hash, entity.body_hash,
                 entity.extractor_status.value, entity.start_byte,
                 entity.end_byte),
            )
        for edge in bundle.edges:
            cur.execute(
                """
                insert into code_edges
                    (analysis_run_id, snapshot_id, source_semantic_key,
                     callsite_node_key, target_semantic_key,
                     candidate_keys, confidence, reason, evidence)
                values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (bundle.analysis_run_id, bundle.snapshot_id,
                 edge.source_semantic_key, edge.callsite_node_key,
                 edge.target_semantic_key, jsonb(list(edge.candidate_keys)),
                 edge.confidence.value, edge.reason,
                 jsonb(dict(edge.evidence_json))),
            )
        for evidence in bundle.evidence_nodes:
            cur.execute(
                """
                insert into evidence_nodes
                    (analysis_run_id, snapshot_id, path, semantic_key,
                     node_key, raw_type, start_byte, end_byte, evidence)
                values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (bundle.analysis_run_id, bundle.snapshot_id,
                 evidence["path"], evidence.get("semantic_key"),
                 evidence["node_key"], evidence["raw_type"],
                 int(evidence["start_byte"]), int(evidence["end_byte"]),
                 jsonb(dict(evidence))),
            )
        for check in bundle.structural_checks:
            cur.execute(
                """
                insert into structural_checks
                    (analysis_run_id, snapshot_id, result_kind, subject_key,
                     status, reason, evidence)
                values (%s, %s, %s, %s, %s, %s, %s)
                """,
                (bundle.analysis_run_id, bundle.snapshot_id,
                 check.get("result_kind", "structural"), check["subject_key"],
                 check["status"], check.get("reason"),
                 jsonb(list(check.get("evidence") or ()))),
            )
        if bundle.raw_artifact is not None:
            cur.execute(
                """
                insert into raw_artifacts
                    (analysis_run_id, workspace_path, sha256, rows)
                values (%s, %s, %s, %s)
                """,
                (bundle.analysis_run_id,
                 str(bundle.raw_artifact.get("workspace_path")),
                 str(bundle.raw_artifact.get("sha256")),
                 int(bundle.raw_artifact.get("rows") or 0)),
            )

    @staticmethod
    def _event(cur, bundle: AnalysisResultBundle) -> None:
        cur.execute(
            """
            insert into events
                (event_id, project_id, event_type, payload)
            select %s, cs.project_id, 'analysis.succeeded', %s
              from code_snapshots cs where cs.snapshot_id = %s
            """,
            (str(uuid.uuid4()), jsonb({
                "analysis_run_id": bundle.analysis_run_id,
                "snapshot_hash": bundle.snapshot_hash,
                "bundle_sha256": bundle.bundle_sha256,
            }), bundle.snapshot_id),
        )
