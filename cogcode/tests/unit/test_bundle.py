"""U-BND: Result Bundle assembly, validation and snapshot coverage."""
from __future__ import annotations

import dataclasses
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from cogcode.analysis.bundle import (  # noqa: E402
    build_bundle, verify_bundle_against_snapshot,
)
from cogcode.analysis.cpython_extract import (  # noqa: E402
    CPythonExtractor, FileExtraction,
)
from cogcode.analysis.model import (  # noqa: E402
    FileStatus, NormalizedEntity,
)
from cogcode.analysis.resolver import module_path_index, resolve_file  # noqa: E402
from cogcode.domain.errors import CogcodeError, ErrorCode  # noqa: E402
from tests.support.check import (  # noqa: E402
    case, check, equal, main, raises,
)

RUN = "analysis-run-1"
RUN_KEY = "run-key-1"
SNAPSHOT = "snapshot-1"
SNAPSHOT_HASH = "b" * 64
CONFIG_HASH = "c" * 64
TOOLCHAIN = {"python": "3.12.11", "extractor": "cpython-ast"}

SOURCE = (
    "def f(x: int = 1) -> int:\n"
    "    return x\n\n"
    "class C:\n"
    "    def m(self):\n"
    "        return 1\n"
)
PATH = "src/pkg/mod.py"
MODULE = "pkg.mod"


def extraction(source: str = SOURCE, *, path: str = PATH,
               module: str = MODULE) -> FileExtraction:
    blob = hashlib.sha256(source.encode("utf-8")).hexdigest()
    return CPythonExtractor().extract(module, path, blob, source)


def bundle_for(files, *, edges=(), diagnostics=(), structural_checks=(),
               raw_artifact=None):
    return build_bundle(
        RUN, RUN_KEY, SNAPSHOT, SNAPSHOT_HASH, CONFIG_HASH, TOOLCHAIN,
        list(files), list(edges), list(structural_checks), list(diagnostics),
        raw_artifact,
    )


def stats_for(bundle, *, entities: int | None = None) -> dict[str, int]:
    stats = dict(bundle.stats)
    if entities is not None:
        stats["entities"] = entities
    return stats


def test_basic_rows_stats_and_hash() -> None:
    ex = extraction()
    bundle = bundle_for([ex])
    equal(bundle.analysis_run_id, RUN)
    equal(bundle.run_key, RUN_KEY)
    equal(bundle.snapshot_id, SNAPSHOT)
    equal(bundle.snapshot_hash, SNAPSHOT_HASH)
    equal(bundle.config_hash, CONFIG_HASH)
    equal(bundle.toolchain, TOOLCHAIN)
    equal(len(bundle.files), 1)
    row = bundle.files[0]
    equal(row["path"], PATH)
    equal(row["blob_sha256"], ex.file.blob_sha256)
    equal(row["status"], "parsed")
    equal(row["raw_nodes"], 4)
    equal(row["entities"], 4)

    equal(bundle.stats, {
        "files": 1, "parsed": 1, "failed": 0,
        "entities": 4, "edges": 0,
    })
    equal(len(bundle.entities), 4)
    equal(len(bundle.evidence_nodes), 4)
    equal(bundle.validate(), bundle)

    by_key = {entity.semantic_key: entity for entity in bundle.entities}
    module = by_key["pkg.mod::module"]
    function = by_key["pkg.mod:f:function"]
    method = by_key["pkg.mod:C.m:method"]
    equal(module.kind, "module")
    equal(module.signature_json, None)
    check(function.signature_hash is not None)
    check(function.body_hash is not None)
    equal(function.signature_json["params"][0]["name"], "x")
    equal(function.signature_json["params"][0]["annotation"], "int")
    equal(function.signature_json["params"][0]["default"], "1")
    equal(function.signature_json["returns"], "int")
    check(method.signature_hash is not None)
    check(method.body_hash is not None)
    for entity in bundle.entities:
        equal(entity.analysis_run_id, RUN)
        equal(entity.snapshot_id, SNAPSHOT)
        equal(entity.path, PATH)
        equal(entity.blob_sha256, ex.file.blob_sha256)
        equal(entity.match_ambiguous, False)

    for evidence in bundle.evidence_nodes:
        equal(evidence["analysis_run_id"], RUN)
        equal(evidence["snapshot_id"], SNAPSHOT)
        equal(evidence["path"], PATH)
        equal(evidence["blob_sha256"], ex.file.blob_sha256)
        check(len(evidence["node_key"]) == 64)

    equal(len(bundle.bundle_sha256), 64)
    check(int(bundle.bundle_sha256, 16) >= 0)
    equal(bundle.to_dict()["bundle_sha256"], bundle.bundle_sha256)
    check(bundle.to_dict()["stats"] == bundle.stats)

    # Same inputs always produce the same content hash, including when the
    # caller passes files in a different order.
    equal(bundle.bundle_sha256, bundle_for([extraction()]).bundle_sha256)
    other = extraction("def other():\n    pass\n", path="src/app.py",
                       module="app")
    forward = bundle_for([ex, other])
    reverse = bundle_for([other, ex])
    equal(forward.bundle_sha256, reverse.bundle_sha256)
    equal([row["path"] for row in forward.files],
          ["src/app.py", "src/pkg/mod.py"])

    raw = {"workspace_path": "analysis/run-1/raw_ast_nodes.parquet",
           "sha256": "d" * 64}
    check_with_raw = bundle_for(
        [ex], structural_checks=({"subject_key": "pkg.mod:f:function",
                                  "status": "pass"},),
        diagnostics=({"kind": "note", "message": "ok"},),
        raw_artifact=raw)
    equal(check_with_raw.raw_artifact, raw)
    equal(check_with_raw.structural_checks[0]["status"], "pass")
    check(any(item["kind"] == "note"
              for item in check_with_raw.diagnostics))


def test_hash_changes_with_entity() -> None:
    original = extraction()
    changed_source = SOURCE.replace("def f(x: int = 1)",
                                    "def f(x: int = 2)")
    changed = extraction(changed_source)
    left = bundle_for([original])
    right = bundle_for([changed])
    check(left.bundle_sha256 != right.bundle_sha256)
    left_entity = next(item for item in left.entities
                       if item.semantic_key == "pkg.mod:f:function")
    right_entity = next(item for item in right.entities
                        if item.semantic_key == "pkg.mod:f:function")
    check(left_entity.signature_hash != right_entity.signature_hash)
    equal(left_entity.body_hash, right_entity.body_hash,
          "default-only change keeps the body hash")

    body_changed = bundle_for([extraction(SOURCE.replace("return x",
                                                         "return x + 1"))])
    body_entity = next(item for item in body_changed.entities
                       if item.semantic_key == "pkg.mod:f:function")
    check(body_entity.body_hash != left_entity.body_hash)
    check(body_changed.bundle_sha256 != left.bundle_sha256)


def test_edges_are_included() -> None:
    source = (
        "def f():\n"
        "    return 1\n\n"
        "def caller():\n"
        "    return f()\n"
    )
    ex = extraction(source)
    index = module_path_index({PATH: source})
    edges = resolve_file(MODULE, source, index, RUN, SNAPSHOT)
    equal(len(edges), 1)
    bundle = bundle_for([ex], edges=edges)
    equal(bundle.stats["edges"], 1)
    equal(len(bundle.edges), 1)
    equal(bundle.edges[0].target_semantic_key, "pkg.mod:f:function")
    equal(bundle.edges[0].confidence.value, "resolved")


def test_empty_and_syntax_error_statuses() -> None:
    empty = extraction("")
    bundle = bundle_for([empty])
    equal(bundle.files[0]["status"], "empty")
    equal(bundle.files[0]["entities"], 0)
    equal(bundle.stats["parsed"], 1,
          "empty is a successful parse with zero entities")
    equal(bundle.stats["failed"], 0)
    equal(bundle.entities, ())

    broken = extraction("def broken(:\n")
    equal(broken.file.status, FileStatus.SYNTAX_ERROR)
    bundle = bundle_for([broken])
    equal(bundle.files[0]["status"], "syntax_error")
    equal(bundle.stats["failed"], 1)
    equal(bundle.stats["parsed"], 0)
    equal(len(bundle.entities), 0)
    check(any(item["kind"] == "syntax_error"
              for item in bundle.diagnostics))


def test_stats_mismatch_rejected() -> None:
    bundle = bundle_for([extraction()])
    bad = dataclasses.replace(
        bundle, stats={**bundle.stats, "files": 99})
    exc = raises(CogcodeError, bad.validate, "stats mismatch")
    equal(exc.code, ErrorCode.RESULT_BUNDLE_INVALID)
    equal(exc.path, "$.stats")

    bad_entities = dataclasses.replace(
        bundle, stats={**bundle.stats, "entities": 3})
    exc = raises(CogcodeError, bad_entities.validate, "entity count mismatch")
    equal(exc.code, ErrorCode.RESULT_BUNDLE_INVALID)


def test_duplicate_occurrence_rejected() -> None:
    bundle = bundle_for([extraction()])
    duplicated = (bundle.entities[1], bundle.entities[1])
    bad = dataclasses.replace(
        bundle, entities=duplicated,
        stats=stats_for(bundle, entities=2))
    exc = raises(CogcodeError, bad.validate, "duplicate occurrence")
    equal(exc.code, ErrorCode.RESULT_BUNDLE_INVALID)

    # build_bundle rejects the same inconsistency before returning.
    ex = extraction()
    duplicate_definitions = (*ex.definitions, ex.definitions[1])
    duplicate_file = dataclasses.replace(
        ex.file, entities=duplicate_definitions,
        raw_nodes=len(duplicate_definitions))
    duplicate_extraction = dataclasses.replace(
        ex, file=duplicate_file, definitions=duplicate_definitions)
    exc = raises(CogcodeError,
                 lambda: bundle_for([duplicate_extraction]),
                 "bundle builder duplicate")
    equal(exc.code, ErrorCode.RESULT_BUNDLE_INVALID)


def test_entity_path_not_in_files_rejected() -> None:
    bundle = bundle_for([extraction()])
    moved = dataclasses.replace(bundle.entities[1], path="src/other.py")
    bad = dataclasses.replace(
        bundle, entities=(moved,), stats=stats_for(bundle, entities=1))
    exc = raises(CogcodeError, bad.validate, "entity path")
    equal(exc.code, ErrorCode.RESULT_BUNDLE_INVALID)
    check("path" in exc.message or "missing" in exc.message)

    # A definition whose path disagrees with its FileAnalysis is rejected at
    # construction time (before it can hide in an unrelated file row).
    ex = extraction()
    wrong_definition = dataclasses.replace(ex.definitions[1],
                                           path="src/other.py")
    wrong_file = dataclasses.replace(
        ex.file, entities=(ex.definitions[0], wrong_definition,
                           *ex.definitions[2:]))
    wrong_extraction = dataclasses.replace(
        ex, file=wrong_file,
        definitions=(ex.definitions[0], wrong_definition,
                     *ex.definitions[2:]))
    exc = raises(CogcodeError, lambda: bundle_for([wrong_extraction]),
                 "entity/file path mismatch")
    equal(exc.code, ErrorCode.RESULT_BUNDLE_INVALID)


def test_complete_snapshot_check() -> None:
    ex = extraction()
    bundle = bundle_for([ex])
    path_hash = {PATH: ex.file.blob_sha256}
    verify_bundle_against_snapshot(bundle, path_hash)
    verify_bundle_against_snapshot(bundle, {PATH: SOURCE})

    missing = dict(path_hash)
    missing["src/extra.py"] = "e" * 64
    exc = raises(CogcodeError,
                 lambda: verify_bundle_against_snapshot(bundle, missing),
                 "snapshot extra file must be in bundle")
    equal(exc.code, ErrorCode.RESULT_BUNDLE_INVALID)

    wrong_hash = {PATH: "0" * 64}
    exc = raises(CogcodeError,
                 lambda: verify_bundle_against_snapshot(bundle, wrong_hash),
                 "blob mismatch")
    equal(exc.code, ErrorCode.RESULT_BUNDLE_INVALID)

    second = extraction("def other():\n    pass\n", path="src/app.py",
                        module="app")
    two = bundle_for([ex, second])
    only_one = {PATH: ex.file.blob_sha256}
    exc = raises(CogcodeError,
                 lambda: verify_bundle_against_snapshot(two, only_one),
                 "bundle file missing from snapshot")
    equal(exc.code, ErrorCode.RESULT_BUNDLE_INVALID)
    full = {
        PATH: ex.file.blob_sha256,
        "src/app.py": second.file.blob_sha256,
    }
    verify_bundle_against_snapshot(two, full)


def test_evidence_integrity() -> None:
    ex = extraction()
    tampered = dataclasses.replace(
        ex,
        evidence=({**ex.evidence[0], "path": "src/elsewhere.py"},
                  *ex.evidence[1:]))
    exc = raises(CogcodeError, lambda: bundle_for([tampered]),
                 "evidence path mismatch")
    equal(exc.code, ErrorCode.RESULT_BUNDLE_INVALID)

    missing_key = dataclasses.replace(
        ex,
        evidence=({key: value for key, value in ex.evidence[0].items()
                   if key != "node_key"}, *ex.evidence[1:]))
    exc = raises(CogcodeError, lambda: bundle_for([missing_key]),
                 "missing node key")
    equal(exc.code, ErrorCode.RESULT_BUNDLE_INVALID)


def main_entry() -> None:
    case("basic_rows_stats_and_hash", test_basic_rows_stats_and_hash)
    case("hash_changes_with_entity", test_hash_changes_with_entity)
    case("edges_are_included", test_edges_are_included)
    case("empty_and_syntax_error_statuses", test_empty_and_syntax_error_statuses)
    case("stats_mismatch_rejected", test_stats_mismatch_rejected)
    case("duplicate_occurrence_rejected", test_duplicate_occurrence_rejected)
    case("entity_path_not_in_files_rejected", test_entity_path_not_in_files_rejected)
    case("complete_snapshot_check", test_complete_snapshot_check)
    case("evidence_integrity", test_evidence_integrity)
    main("U-BND Result Bundle")


if __name__ == "__main__":
    main_entry()
