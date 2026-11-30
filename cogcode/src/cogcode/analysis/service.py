"""Analysis orchestration: CPython + Sitting Duck + reconciliation + bundle."""
from __future__ import annotations

import dataclasses
import hashlib
import uuid
from dataclasses import dataclass, field
from typing import Any, Iterable

from ..domain.canonical import content_hash
from ..domain.errors import CogcodeError, ErrorCode
from ..domain.fourstate import FourState
from ..skeleton.compare import CheckResult, compare_symbol
from ..skeleton.ir import SkeletonIR, SymbolIR
from ..skeleton.stub import StubSymbol
from ..snapshot.model import SnapshotManifest
from .bundle import build_bundle, verify_bundle_against_snapshot
from .cpython_extract import (
    CPythonExtractor, FileExtraction, module_key_for_path,
)
from .model import (
    AnalysisResultBundle, Definition, ExtractorStatus, FileAnalysis,
    FileStatus,
)
from .reconcile import reconcile_definitions, SittingDuckDefinition, normalize_kind
from .resolver import module_path_index, resolve_file
from .sitting_duck import SittingDuckAdapter

__all__ = ["AnalysisConfig", "AnalysisRunner"]



@dataclass(frozen=True)
class AnalysisConfig:
    python: str = "3.12"
    duckdb: str = "2.0.1"
    sitting_duck: str = "v1.19.0"
    tree_sitter_python: str = "locked-version"
    normalizer: str = "normalizer-v1"
    resolver: str = "resolver-v1"
    schema_version: int = 1

    def content(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "toolchain": {
                "python": self.python,
                "duckdb": self.duckdb,
                "sitting_duck": self.sitting_duck,
                "tree_sitter_python": self.tree_sitter_python,
                "normalizer": self.normalizer,
                "resolver": self.resolver,
            },
        }

    @property
    def config_hash(self) -> str:
        return content_hash(self.content())


def _definition_symbol_key(definition: Definition) -> str:
    kind = ("function" if definition.kind in ("function", "method")
            else definition.kind)
    base = f"{definition.module}:{definition.qualname}:{kind}"
    if definition.occurrence > 0 or definition.ambiguous:
        return f"{base}:{definition.occurrence}"
    return base


def _definition_to_stub(definition: Definition,
                        extraction: FileExtraction) -> StubSymbol | None:
    kind = ("function" if definition.kind in ("function", "method")
            else definition.kind)
    if kind not in ("function", "class"):
        return None
    signature = definition.signature
    return StubSymbol(
        symbol_key=_definition_symbol_key(definition),
        kind=kind,
        qualname=definition.qualname,
        async_=bool(signature.async_) if signature else False,
        params=tuple(signature.params) if signature else (),
        returns=(signature.returns if signature else "UNSPECIFIED"),
        decorators=(tuple(signature.decorators) if signature else ()),
        bases=(extraction.class_bases.get(definition.semantic_key, ())
               if kind == "class" else ()),
    )


def _compare_entity(expected: SymbolIR, definition: Definition | None,
                    extraction: FileExtraction | None) -> CheckResult:
    if expected.kind == "constant":
        return CheckResult(FourState.UNKNOWN, "unsupported:constant",
                           expected.symbol_key)
    if definition is None or extraction is None:
        return CheckResult(FourState.FAIL, "missing_symbol",
                           expected.symbol_key)
    if definition.extractor_status is not ExtractorStatus.AGREED:
        return CheckResult(FourState.UNKNOWN,
                           f"extractor:{definition.extractor_status.value}",
                           expected.symbol_key)
    actual = _definition_to_stub(definition, extraction)
    if actual is None:
        return CheckResult(FourState.UNKNOWN, "unsupported:kind",
                           expected.symbol_key)
    return compare_symbol(expected, actual)


@dataclass
class AnalysisRunner:
    extractor: CPythonExtractor = field(default_factory=CPythonExtractor)
    sitting_duck: SittingDuckAdapter | None = None
    config: AnalysisConfig = field(default_factory=AnalysisConfig)

    def run(self, snapshot: SnapshotManifest, *,
            analysis_run_id: str,
            skeleton: SkeletonIR | None = None,
            use_sitting_duck: bool | None = None) -> AnalysisResultBundle:
        run_id = str(uuid.UUID(str(analysis_run_id)))
        snapshot_id = snapshot.snapshot_id
        python_files: list[tuple[str, bytes]] = []
        sources: dict[str, str] = {}
        diagnostics: list[dict[str, Any]] = []
        skipped: list[FileExtraction] = []
        for blob in snapshot.files:
            if not blob.path.endswith(".py"):
                skipped.append(FileExtraction(
                    module_key=blob.path,
                    file=FileAnalysis(
                        path=blob.path, blob_sha256=blob.blob_sha256,
                        status=FileStatus.SKIPPED, raw_nodes=0,
                        entities=(), content=None,
                        diagnostics=({"code": "not_python",
                                      "path": blob.path},),
                    ),
                    definitions=(),
                ))
                continue
            python_files.append((blob.path, blob.content))
            try:
                sources[blob.path] = blob.content.decode("utf-8")
            except UnicodeDecodeError:
                diagnostics.append({"code": "invalid_utf8", "path": blob.path})
        extractions: list[FileExtraction] = []
        by_path: dict[str, FileExtraction] = {}
        for path, content in python_files:
            if path not in sources:
                extractions.append(FileExtraction(
                    module_key=module_key_for_path(path),
                    file=FileAnalysis(
                        path=path,
                        blob_sha256=hashlib.sha256(content).hexdigest(),
                        status=FileStatus.ANALYZER_ERROR, raw_nodes=0,
                        entities=(), content=None,
                        diagnostics=({"code": "invalid_utf8", "path": path},),
                    ),
                    definitions=(),
                ))
                continue
            extraction = self.extractor.extract(
                module_key_for_path(path), path,
                hashlib.sha256(content).hexdigest(), sources[path])
            extractions.append(extraction)
            by_path[path] = extraction

        sd_files: dict[str, Any] = {}
        raw_nodes = []
        if self.sitting_duck is not None and (
                use_sitting_duck is None or use_sitting_duck):
            parsed = self.sitting_duck.parse_many(
                [(path, hashlib.sha256(content).hexdigest(), sources[path])
                 for path, content in python_files if path in sources],
                run_id,
            )
            for item in parsed.files:
                sd_files[item.path] = item
                raw_nodes.extend(item.nodes)

        merged: list[FileExtraction] = []
        for extraction in extractions:
            path = extraction.file.path
            duck = sd_files.get(path)
            definitions = extraction.definitions
            file_diagnostics = list(extraction.file.diagnostics)
            raw_count = extraction.file.raw_nodes
            status = extraction.file.status
            if duck is not None:
                duck_defs = []
                for node in duck.nodes:
                    kind = normalize_kind(node.type)
                    if kind not in ("class", "function", "method"):
                        continue
                    # parse_ast_list_table exposes line ranges but no
                    # columns; its derived byte offsets include the line
                    # start, not CPython's col_offset.  Compare on lines so a
                    # formatting-neutral line match is not a false conflict.
                    raw_type = node.type
                    if (kind == "function"
                            and node.qualified_name
                            and "." in node.qualified_name):
                        raw_type = "method_definition"
                    duck_defs.append(SittingDuckDefinition(
                        type=raw_type, name=node.name,
                        qualified_name=node.qualified_name,
                        start_line=node.start_line, end_line=node.end_line,
                        start_byte=None, end_byte=None,
                        parent_id=node.parent_id, depth=node.depth,
                    ))
                reconciliation = reconcile_definitions(
                    duck_defs, extraction.definitions)
                definitions = tuple(
                    dataclasses.replace(
                        item,
                        extractor_status=(
                            ExtractorStatus.AGREED
                            if item.kind == "module"
                            else reconciliation.status_for(item)))
                    for item in extraction.definitions)
                raw_count = duck.raw_nodes
                file_diagnostics.extend(duck.diagnostics)
                if reconciliation.diagnostics:
                    file_diagnostics.extend(reconciliation.diagnostics)
                if duck.status is FileStatus.SYNTAX_ERROR and status is FileStatus.PARSED:
                    file_diagnostics.append({"code": "extractor_disagreement",
                                             "path": path})
            file = dataclasses.replace(
                extraction.file, raw_nodes=raw_count, entities=definitions,
                diagnostics=tuple(file_diagnostics))
            merged.append(dataclasses.replace(
                extraction, file=file, definitions=definitions))
        merged.extend(skipped)

        index = module_path_index(sources)
        edges = []
        for extraction in merged:
            if extraction.file.status is not FileStatus.PARSED:
                continue
            source = sources.get(extraction.file.path)
            if source is None:
                continue
            try:
                edges.extend(resolve_file(
                    extraction.module_key, source, index, run_id, snapshot_id,
                    path=extraction.file.path,
                    blob_sha256=extraction.file.blob_sha256))
            except CogcodeError as exc:
                diagnostics.append({"code": exc.code.value,
                                    "path": extraction.file.path,
                                    "message": exc.message})

        structural = []
        if skeleton is not None:
            definitions = {}
            extractions = {}
            for extraction in merged:
                for definition in extraction.definitions:
                    definitions.setdefault(_definition_symbol_key(definition),
                                           definition)
                    extractions[_definition_symbol_key(definition)] = extraction
            for symbol in skeleton.public_symbols():
                check = _compare_entity(symbol,
                                        definitions.get(symbol.symbol_key),
                                        extractions.get(symbol.symbol_key))
                structural.append({
                    "result_kind": "structural",
                    "subject_key": symbol.symbol_key,
                    "status": check.status.value,
                    "reason": check.reason,
                    "evidence": [],
                })

        raw_artifact = None
        if raw_nodes and self.sitting_duck is not None:
            raw_artifact = self.sitting_duck.write_raw_artifact(raw_nodes)
        toolchain = self.config.content()["toolchain"]
        bundle = build_bundle(
            analysis_run_id=run_id,
            run_key=_run_key(snapshot.snapshot_hash, self.config.config_hash),
            snapshot_id=snapshot_id,
            snapshot_hash=snapshot.snapshot_hash,
            config_hash=self.config.config_hash,
            toolchain=toolchain,
            files=merged,
            edges=edges,
            structural_checks=structural,
            diagnostics=diagnostics,
            raw_artifact=raw_artifact,
        )
        verify_bundle_against_snapshot(bundle, snapshot.blob_map)
        return bundle


def _run_key(snapshot_hash: str, config_hash: str) -> str:
    from ..domain.ids import run_key
    return run_key(snapshot_hash, "ast", config_hash)
