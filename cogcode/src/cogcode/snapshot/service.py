"""PostgreSQL snapshot persistence and byte materialization (§10.2)."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg2
from psycopg2 import Binary

from ..domain.errors import CogcodeError, ErrorCode
from ..storage.db import connect, jsonb, transaction
from .model import SnapshotManifest, SourceBlob, materialize

__all__ = ["SnapshotStore"]


def _uuid(value: object, path: str = "$") -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
        raise CogcodeError(ErrorCode.INVALID_REQUEST, "invalid UUID",
                           path=path) from None


class SnapshotStore:
    def __init__(self, dsn: str):
        if not isinstance(dsn, str) or not dsn:
            raise ValueError("dsn is required")
        self.dsn = dsn

    # -- freeze / read ---------------------------------------------------
    def freeze(self, manifest: SnapshotManifest) -> str:
        """Insert immutably; return the existing id for the same content hash."""
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        "select snapshot_id, snapshot_hash from code_snapshots "
                        "where project_id = %s and snapshot_hash = %s",
                        (manifest.project_id, manifest.snapshot_hash),
                    )
                    existing = cur.fetchone()
                    if existing is not None:
                        if existing["snapshot_hash"] != manifest.snapshot_hash:
                            raise CogcodeError(
                                ErrorCode.STATE_CONFLICT,
                                "snapshot hash collision",
                                path="$.snapshot_hash")
                        return str(existing["snapshot_id"])
                    cur.execute(
                        "select snapshot_hash from code_snapshots "
                        "where snapshot_id = %s", (manifest.snapshot_id,))
                    row = cur.fetchone()
                    if row is not None:
                        if row["snapshot_hash"] != manifest.snapshot_hash:
                            raise CogcodeError(
                                ErrorCode.STATE_CONFLICT,
                                "snapshot id already has a different hash",
                                path="$.snapshot_id")
                        return manifest.snapshot_id
                    for blob in manifest.files:
                        cur.execute(
                            "insert into source_blobs (blob_sha256, content, size) "
                            "values (%s, %s, %s) on conflict (blob_sha256) do nothing",
                            (blob.blob_sha256, Binary(blob.content),
                             len(blob.content)),
                        )
                    cur.execute(
                        """
                        insert into code_snapshots
                            (snapshot_id, project_id, snapshot_hash,
                             cognition_revision_id, design_revision_ids,
                             skeleton_revision_ids, origin_snapshot_id,
                             external, publish_status)
                        values (%s, %s, %s, %s, %s::uuid[], %s::uuid[], %s, %s, 'candidate')
                        """,
                        (
                            manifest.snapshot_id, manifest.project_id,
                            manifest.snapshot_hash,
                            manifest.cognition_revision_id,
                            list(manifest.design_revision_ids),
                            list(manifest.skeleton_revision_ids),
                            manifest.origin_snapshot_id,
                            jsonb(dict(manifest.external)),
                        ),
                    )
                    for blob in manifest.files:
                        cur.execute(
                            "insert into snapshot_files "
                            "(snapshot_id, path, blob_sha256) values (%s, %s, %s)",
                            (manifest.snapshot_id, blob.path, blob.blob_sha256),
                        )
                    for design_id in manifest.design_revision_ids:
                        cur.execute(
                            "insert into snapshot_designs "
                            "(snapshot_id, design_revision_id) values (%s, %s) "
                            "on conflict do nothing",
                            (manifest.snapshot_id, design_id))
                    for skeleton_id in manifest.skeleton_revision_ids:
                        cur.execute(
                            "insert into snapshot_skeletons "
                            "(snapshot_id, skeleton_revision_id) values (%s, %s) "
                            "on conflict do nothing",
                            (manifest.snapshot_id, skeleton_id))
            return manifest.snapshot_id
        finally:
            conn.close()

    def get(self, snapshot_id: str) -> SnapshotManifest:
        snapshot = _uuid(snapshot_id, "$.snapshot_id")
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        "select snapshot_id, project_id, snapshot_hash, "
                        "cognition_revision_id, "
                        "array_to_json(design_revision_ids)::text as design_revision_ids, "
                        "array_to_json(skeleton_revision_ids)::text as skeleton_revision_ids, "
                        "origin_snapshot_id, external, publish_status "
                        "from code_snapshots where snapshot_id = %s",
                        (snapshot,))
                    row = cur.fetchone()
                    if row is None:
                        raise CogcodeError(ErrorCode.NOT_FOUND,
                                           "snapshot not found",
                                           path="$.snapshot_id")
                    cur.execute(
                        "select f.path, b.content from snapshot_files f "
                        "join source_blobs b on b.blob_sha256 = f.blob_sha256 "
                        "where f.snapshot_id = %s order by f.path", (snapshot,))
                    files = cur.fetchall()
            import json as _json
            design_ids = row["design_revision_ids"]
            skeleton_ids = row["skeleton_revision_ids"]
            if isinstance(design_ids, str):
                design_ids = _json.loads(design_ids)
            if isinstance(skeleton_ids, str):
                skeleton_ids = _json.loads(skeleton_ids)
            return SnapshotManifest(
                snapshot_id=str(row["snapshot_id"]),
                project_id=str(row["project_id"]),
                cognition_revision_id=(None if row["cognition_revision_id"] is None
                                       else str(row["cognition_revision_id"])),
                design_revision_ids=tuple(str(item) for item in design_ids),
                skeleton_revision_ids=tuple(str(item) for item in skeleton_ids),
                files=tuple(SourceBlob(item["path"], bytes(item["content"]))
                            for item in files),
                origin_snapshot_id=(None if row["origin_snapshot_id"] is None
                                    else str(row["origin_snapshot_id"])),
                external=dict(row["external"] or {}),
                publish_status=row["publish_status"],
                snapshot_hash=row["snapshot_hash"],
            )
        finally:
            conn.close()

    def mark_published(self, snapshot_id: str) -> None:
        snapshot = _uuid(snapshot_id, "$.snapshot_id")
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        "update code_snapshots set publish_status = 'published' "
                        "where snapshot_id = %s and publish_status <> 'published'",
                        (snapshot,))
                    if cur.rowcount == 0:
                        cur.execute("select publish_status from code_snapshots "
                                    "where snapshot_id = %s", (snapshot,))
                        row = cur.fetchone()
                        if row is None:
                            raise CogcodeError(ErrorCode.NOT_FOUND,
                                               "snapshot not found")
        finally:
            conn.close()

    def materialize(self, snapshot_id: str, destination: str | Path) -> dict[str, str]:
        manifest = self.get(snapshot_id)
        return materialize(manifest.files, destination)

    def file_map(self, snapshot_id: str) -> dict[str, str]:
        return self.get(snapshot_id).blob_map

    def row(self, snapshot_id: str) -> dict[str, Any]:
        snapshot = _uuid(snapshot_id, "$.snapshot_id")
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute("select * from code_snapshots where snapshot_id = %s",
                                (snapshot,))
                    row = cur.fetchone()
            if row is None:
                raise CogcodeError(ErrorCode.NOT_FOUND, "snapshot not found")
            return dict(row)
        finally:
            conn.close()
