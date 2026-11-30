"""Result Bundle assembly and internal validation (blueprint §8.4).

The Result Writer is the final authority, but the analysis package must not
hand it an internally inconsistent package.  :func:`build_bundle` performs the
bundle-local checks:

* one file row per analysed path, with an accurate entity count;
* one ``NormalizedEntity`` per definition, carrying the signature/body hashes
  and extractor status;
* evidence rows whose path/blob match their file row and whose entity exists;
* exact ``stats`` for every array held by the bundle;
* complete ordering so ``bundle_sha256`` is stable.

:func:`verify_bundle_against_snapshot` adds the snapshot-coverage check that
requires the bundle to contain *every* snapshot file (not just Python files)
and matching blob hashes.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Mapping, Sequence

from ..domain.canonical import canonical_json
from ..domain.errors import CogcodeError, ErrorCode
from .cpython_extract import FileExtraction
from .model import (
    AnalysisResultBundle,
    FileStatus,
    NormalizedEdge,
    NormalizedEntity,
)

__all__ = [
    "build_bundle",
    "verify_bundle_against_snapshot",
]

_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_FAILED_STATUSES = frozenset({
    FileStatus.SYNTAX_ERROR,
    FileStatus.ANALYZER_ERROR,
    FileStatus.TOO_LARGE,
})


def _invalid(message: str, path: str = "$",
             details: dict[str, Any] | None = None) -> CogcodeError:
    return CogcodeError(ErrorCode.RESULT_BUNDLE_INVALID, message,
                        path=path, details=details)


def _entity(
        definition, extraction: FileExtraction, analysis_run_id: str,
        snapshot_id: str) -> NormalizedEntity:
    signature = definition.signature
    return NormalizedEntity(
        analysis_run_id=analysis_run_id,
        snapshot_id=snapshot_id,
        path=definition.path,
        blob_sha256=extraction.file.blob_sha256,
        semantic_key=definition.semantic_key,
        occurrence_index=definition.occurrence,
        match_ambiguous=definition.ambiguous,
        kind=definition.kind,
        signature_hash=definition.signature_hash,
        body_hash=extraction.body_hash_for(definition),
        extractor_status=definition.extractor_status,
        start_byte=definition.start_byte,
        end_byte=definition.end_byte,
        signature_json=None if signature is None else signature.to_dict(),
    )


def _diagnostic_key(item: Mapping[str, Any]) -> str:
    return canonical_json(dict(item))


def _offset(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else -1


def build_bundle(
        analysis_run_id: str,
        run_key: str,
        snapshot_id: str,
        snapshot_hash: str,
        config_hash: str,
        toolchain: Mapping[str, Any],
        files: Sequence[FileExtraction],
        edges: Sequence[NormalizedEdge],
        structural_checks: Sequence[dict[str, Any]] = (),
        diagnostics: Sequence[dict[str, Any]] = (),
        raw_artifact: dict[str, Any] | None = None,
) -> AnalysisResultBundle:
    """Assemble and validate an :class:`AnalysisResultBundle`.

    File rows use the blueprint shape
    ``{path, blob_sha256, status, raw_nodes, entities}``.  File-level
    diagnostics (including syntax errors) are merged before explicit
    ``diagnostics`` and de-duplicated by canonical JSON.  File, entity,
    evidence and edge ordering is canonical so the same inputs always produce
    the same ``bundle_sha256`` regardless of caller container order.
    """
    ordered_files = sorted(files, key=lambda item: item.file.path)

    file_rows: list[dict[str, Any]] = []
    entities: list[NormalizedEntity] = []
    evidence_rows: list[dict[str, Any]] = []
    all_diagnostics: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    seen_entity: set[tuple[str, int]] = set()

    for extraction in ordered_files:
        analysis = extraction.file
        path = analysis.path
        if path in seen_paths:
            raise _invalid("duplicate file path", path="$.files",
                           details={"path": path})
        seen_paths.add(path)
        if not _HEX64.fullmatch(analysis.blob_sha256):
            raise _invalid("invalid file blob hash", path="$.files",
                           details={"path": path,
                                    "blob_sha256": analysis.blob_sha256})
        definitions = extraction.definitions
        file_rows.append({
            "path": path,
            "blob_sha256": analysis.blob_sha256,
            "status": analysis.status.value,
            "raw_nodes": analysis.raw_nodes,
            "entities": len(definitions),
        })
        for definition in definitions:
            if definition.path != path:
                raise _invalid(
                    "entity path does not match its file row",
                    path="$.entities",
                    details={"path": definition.path, "file_path": path},
                )
            key = (definition.semantic_key, definition.occurrence)
            if key in seen_entity:
                raise _invalid(
                    "duplicate entity occurrence",
                    path="$.entities",
                    details={"semantic_key": definition.semantic_key,
                             "occurrence_index": definition.occurrence},
                )
            seen_entity.add(key)
            entities.append(_entity(definition, extraction,
                                    analysis_run_id, snapshot_id))

        for raw in extraction.evidence:
            row = dict(raw)
            row["analysis_run_id"] = analysis_run_id
            row["snapshot_id"] = snapshot_id
            if row.get("path") != path:
                raise _invalid(
                    "evidence path does not match its file row",
                    path="$.evidence_nodes",
                    details={"path": row.get("path"), "file_path": path},
                )
            if row.get("blob_sha256") != analysis.blob_sha256:
                raise _invalid(
                    "evidence blob does not match its file row",
                    path="$.evidence_nodes",
                    details={"path": path},
                )
            semantic_key = row.get("semantic_key")
            if not isinstance(semantic_key, str):
                raise _invalid(
                    "evidence is missing semantic_key",
                    path="$.evidence_nodes",
                    details={"path": path},
                )
            if "node_key" not in row or not isinstance(row["node_key"], str):
                raise _invalid(
                    "evidence row is missing node_key",
                    path="$.evidence_nodes",
                    details={"semantic_key": semantic_key},
                )
            evidence_rows.append(row)

        all_diagnostics.extend(dict(item) for item in analysis.diagnostics)

    entity_keys = {item.semantic_key for item in entities}
    for row in evidence_rows:
        if row["semantic_key"] not in entity_keys:
            raise _invalid(
                "evidence has no matching entity",
                path="$.evidence_nodes",
                details={"semantic_key": row["semantic_key"]},
            )

    explicit_diagnostics = [dict(item) for item in diagnostics]
    seen_diagnostics: set[str] = set()
    deduped_diagnostics: list[dict[str, Any]] = []
    for item in [*all_diagnostics, *explicit_diagnostics]:
        key = _diagnostic_key(item)
        if key in seen_diagnostics:
            continue
        seen_diagnostics.add(key)
        deduped_diagnostics.append(item)

    for edge in edges:
        if (edge.analysis_run_id != analysis_run_id
                or edge.snapshot_id != snapshot_id):
            raise _invalid(
                "edge run/snapshot identity does not match the bundle",
                path="$.edges",
                details={"callsite_node_key": edge.callsite_node_key},
            )

    ordered_entities = tuple(sorted(
        entities,
        key=lambda item: (item.path, item.start_byte, item.semantic_key,
                          item.occurrence_index),
    ))
    ordered_evidence = tuple(sorted(
        evidence_rows,
        key=lambda item: (item["path"], item["start_byte"],
                          item["node_key"]),
    ))
    ordered_edges = tuple(sorted(
        edges,
        key=lambda item: (
            str(item.evidence_json.get("path", "")),
            _offset(item.evidence_json.get("start_byte")),
            _offset(item.evidence_json.get("end_byte")),
            item.callsite_node_key,
        ),
    ))
    total_files = len(file_rows)
    failed = sum(1 for row in file_rows
                 if row["status"] in {status.value
                                      for status in _FAILED_STATUSES})
    parsed = sum(1 for row in file_rows
                 if row["status"] in {FileStatus.PARSED.value,
                                      FileStatus.EMPTY.value})
    stats = {
        "files": total_files,
        # Empty files are successfully read/parsed with zero entities; a
        # skipped file is neither parsed nor failed and is not counted here.
        "parsed": parsed,
        "failed": failed,
        "entities": len(ordered_entities),
        "edges": len(ordered_edges),
    }
    bundle = AnalysisResultBundle(
        analysis_run_id=analysis_run_id,
        run_key=run_key,
        snapshot_id=snapshot_id,
        snapshot_hash=snapshot_hash,
        config_hash=config_hash,
        toolchain=dict(toolchain),
        files=tuple(file_rows),
        entities=ordered_entities,
        evidence_nodes=ordered_evidence,
        edges=ordered_edges,
        structural_checks=tuple(dict(item) for item in structural_checks),
        diagnostics=tuple(deduped_diagnostics),
        raw_artifact=raw_artifact,
        stats=stats,
    )
    bundle.validate()
    return bundle


def _snapshot_sha256(value: str | bytes) -> str:
    if isinstance(value, bytes):
        return hashlib.sha256(value).hexdigest()
    if _HEX64.fullmatch(value):
        # A manifest that already carries blob hashes is accepted; otherwise
        # the value is raw UTF-8 source text.
        return value
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def verify_bundle_against_snapshot(
        bundle: AnalysisResultBundle,
        snapshot_files: Mapping[str, str | bytes]) -> None:
    """Require exact snapshot coverage and matching file/entity blob hashes.

    ``snapshot_files`` is the complete snapshot manifest as either ``path ->
    blob_sha256`` or ``path -> raw UTF-8 source``.  A 64-character lowercase
    hex value is interpreted as a hash; everything else is hashed as UTF-8
    text.  Extra bundle files, missing bundle files, and hash mismatches all
    raise ``RESULT_BUNDLE_INVALID``.
    """
    bundle.validate()
    rows = {row["path"]: row for row in bundle.files}
    snapshot = dict(snapshot_files)
    missing = sorted(set(snapshot) - set(rows))
    if missing:
        raise _invalid(
            "snapshot file missing from bundle file list",
            path="$.files",
            details={"missing": missing},
        )
    unexpected = sorted(set(rows) - set(snapshot))
    if unexpected:
        raise _invalid(
            "bundle contains a file absent from the snapshot",
            path="$.files",
            details={"unexpected": unexpected},
        )
    for path in sorted(rows):
        expected = _snapshot_sha256(snapshot[path])
        actual = rows[path].get("blob_sha256")
        if actual != expected:
            raise _invalid(
                "bundle blob hash does not match the snapshot",
                path="$.files",
                details={"path": path, "expected": expected,
                         "actual": actual},
            )
    for entity in bundle.entities:
        row = rows.get(entity.path)
        if row is None:
            raise _invalid(
                "entity path missing from bundle file list",
                path="$.entities",
                details={"path": entity.path},
            )
        if entity.blob_sha256 != row.get("blob_sha256"):
            raise _invalid(
                "entity blob hash does not match its file row",
                path="$.entities",
                details={"semantic_key": entity.semantic_key,
                         "path": entity.path},
            )
    for evidence in bundle.evidence_nodes:
        path = evidence.get("path")
        row = rows.get(path)
        if row is None:
            raise _invalid(
                "evidence path missing from bundle file list",
                path="$.evidence_nodes",
                details={"path": path},
            )
        if evidence.get("blob_sha256") != row.get("blob_sha256"):
            raise _invalid(
                "evidence blob hash does not match its file row",
                path="$.evidence_nodes",
                details={"path": path},
            )
