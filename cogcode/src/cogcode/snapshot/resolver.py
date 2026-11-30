"""gnomon snapshot resolver (blueprint §10.1).

The resolver is the only place that turns branch/as-of coordinates into a
content snapshot.  It never trusts a caller-supplied snapshot hash: it reads
the routed source rows in one REPEATABLE READ transaction, records the exact
coordinate, and recomputes every Blob hash byte-for-byte.
"""
from __future__ import annotations

import base64
import binascii
import fnmatch
import uuid
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

import psycopg2

from ..domain.errors import CogcodeError, ErrorCode, stopped
from ..storage.db import connect, transaction
from .model import SnapshotManifest, SourceBlob

__all__ = ["ResolveRequest", "GnomonResolver", "write_source_files"]


@dataclass(frozen=True)
class ResolveRequest:
    project_id: str
    branch: str = "main"
    as_of: str | None = None
    selector: tuple[str, ...] = ()
    cognition_revision_id: str | None = None
    design_revision_ids: tuple[str, ...] = ()
    skeleton_revision_ids: tuple[str, ...] = ()
    snapshot_id: str | None = None
    origin_snapshot_id: str | None = None

    def __post_init__(self) -> None:
        try:
            object.__setattr__(self, "project_id", str(uuid.UUID(str(self.project_id))))
        except (ValueError, AttributeError, TypeError):
            raise CogcodeError(ErrorCode.INVALID_REQUEST,
                               "invalid project_id", path="$.project_id") from None
        if not isinstance(self.branch, str) or not self.branch:
            raise CogcodeError(ErrorCode.INVALID_REQUEST,
                               "invalid branch", path="$.branch")
        if self.snapshot_id is not None:
            try:
                object.__setattr__(self, "snapshot_id",
                                   str(uuid.UUID(str(self.snapshot_id))))
            except (ValueError, AttributeError, TypeError):
                raise CogcodeError(ErrorCode.INVALID_REQUEST,
                                   "invalid snapshot_id",
                                   path="$.snapshot_id") from None


class GnomonResolver:
    def __init__(self, dsn: str):
        if not isinstance(dsn, str) or not dsn:
            raise ValueError("dsn is required")
        self.dsn = dsn

    def resolve(self, request: ResolveRequest) -> SnapshotManifest:
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                    cur.execute("select gnomon.begin(%s, %s)",
                                (request.branch, request.as_of))
                    cur.execute("select gnomon.assert_routed()")
                    cur.execute("select gnomon.coordinate_text()")
                    row = cur.fetchone()
                    coordinate = row["coordinate_text"] if row else None
                    if not coordinate:
                        raise stopped(
                            ErrorCode.EXTERNAL_COORDINATE_LOST,
                            "gnomon returned no coordinate",
                        )
                    cur.execute(
                        "select path, content_base64 from spec.source_files "
                        "where project_id = %s order by path",
                        (request.project_id,),
                    )
                    rows = cur.fetchall()
            blobs = []
            for row in rows:
                path = row["path"]
                if request.selector and not any(
                        fnmatch.fnmatchcase(path, pattern)
                        for pattern in request.selector):
                    continue
                try:
                    content = base64.b64decode(row["content_base64"],
                                               validate=True)
                except (binascii.Error, ValueError):
                    raise stopped(
                        ErrorCode.EXTERNAL_COORDINATE_LOST,
                        f"source row is not valid base64: {path}",
                    ) from None
                blobs.append(SourceBlob(path, content))
            manifest = SnapshotManifest(
                snapshot_id=request.snapshot_id or str(uuid.uuid4()),
                project_id=request.project_id,
                cognition_revision_id=request.cognition_revision_id,
                design_revision_ids=request.design_revision_ids,
                skeleton_revision_ids=request.skeleton_revision_ids,
                files=tuple(blobs),
                origin_snapshot_id=request.origin_snapshot_id,
                external={"branch": request.branch,
                          "as_of": request.as_of,
                          "coordinate": coordinate,
                          "selector": list(request.selector)},
            )
            return manifest
        except CogcodeError:
            raise
        except psycopg2.Error as exc:
            raise stopped(
                ErrorCode.EXTERNAL_COORDINATE_LOST,
                "gnomon coordinate could not be read",
                details={"sqlstate": getattr(exc, "pgcode", None)},
            ) from None
        finally:
            conn.close()


def write_source_files(dsn: str, project_id: str,
                       files: Iterable[SourceBlob],
                       *, branch: str = "main",
                       as_of: str | None = None) -> int:
    """Seed/update routed source rows; used by tests and import tooling.

    This is deliberately a separate writer, not part of the resolver.  It
    still goes through ``gnomon.begin`` so unqualified writes land on the
    requested branch.
    """
    project = str(uuid.UUID(str(project_id)))
    rows = list(files)
    conn = connect(dsn)
    try:
        with transaction(conn):
            with conn.cursor() as cur:
                cur.execute("select gnomon.begin(%s, %s)", (branch, as_of))
                cur.execute("select gnomon.assert_routed()")
                for blob in rows:
                    encoded = base64.b64encode(blob.content).decode("ascii")
                    cur.execute(
                        "insert into spec.source_files "
                        "(project_id, path, content_base64) values (%s, %s, %s) "
                        "on conflict (project_id, path) do update "
                        "set content_base64 = excluded.content_base64, "
                        "updated_at = now()",
                        (project, blob.path, encoded),
                    )
        return len(rows)
    finally:
        conn.close()
