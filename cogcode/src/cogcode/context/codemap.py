"""Codemap construction and the disposable DuckDB retrieval index.

Python facts come from the exact CPython extractor already used by
``cogcode_analyze``.  Other languages are parsed by Sitting Duck and rendered
through ``duck_block_utils``; the extractor is always recorded, and a missing
language/extension is a diagnostic rather than a fabricated symbol.
"""
from __future__ import annotations

import json
import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from ..domain.canonical import content_hash, sha256_hex
from .model import (
    CodeEdge,
    CodeSymbol,
    Codemap,
    ContextError,
    Selection,
    SelectionEntry,
)

__all__ = [
    "build_codemap",
    "DuckContextIndex",
    "open_index",
    "EXTENSION_VERSIONS",
]

EXTENSION_VERSIONS = {"sitting_duck": "v1.19.0",
                      "duck_block_utils": "v4.1.0"}
_SYMBOL_TYPES = frozenset({
    "function_definition", "class_definition", "method_definition",
    "function_declaration", "class_declaration",
})
_MAX_FILE_BYTES = 1_048_576


def _read(workspace: Path, entry: SelectionEntry) -> tuple[bytes | None, dict[str, Any] | None]:
    target = workspace / entry.path
    try:
        info = target.lstat()
    except FileNotFoundError:
        return None, {"code": "not_found", "path": entry.path}
    except OSError:
        return None, {"code": "io_error", "path": entry.path}
    if stat.S_ISLNK(info.st_mode):
        return None, {"code": "symlink_refused", "path": entry.path}
    if not stat.S_ISREG(info.st_mode):
        return None, {"code": "not_regular", "path": entry.path}
    if info.st_size > _MAX_FILE_BYTES:
        return None, {"code": "too_large", "path": entry.path}
    try:
        raw = target.read_bytes()
    except OSError:
        return None, {"code": "io_error", "path": entry.path}
    if entry.blob_sha256 and sha256_hex(raw) != entry.blob_sha256:
        return None, {"code": "stale_blob", "path": entry.path}
    return raw, None


def _line_of_byte(source: str, offset: int) -> int:
    if offset <= 0:
        return 1
    return source.encode("utf-8")[:offset].count(b"\n") + 1


def _signature_text(definition) -> str | None:
    signature = definition.signature
    if signature is None:
        return None
    from ..skeleton.stub import _render_params
    prefix = "async def" if signature.async_ else "def"
    text = f"{prefix} {definition.qualname.split('.')[-1]}({_render_params(signature.params)})"
    from ..skeleton.signature import UNSPECIFIED
    if signature.returns != UNSPECIFIED:
        text += f" -> {signature.returns}"
    return text


def _python_file(workspace: Path, entry: SelectionEntry, raw: bytes,
                 index: dict, sources: dict[str, str]) -> tuple[list[CodeSymbol], list[dict], list[dict]]:
    from ..analysis.cpython_extract import CPythonExtractor, module_key_for_path
    from ..analysis.resolver import module_path_index, resolve_file
    try:
        source = raw.decode("utf-8")
    except UnicodeDecodeError:
        return [], [], [{"code": "invalid_utf8", "path": entry.path}]
    digest = sha256_hex(raw)
    extractor = CPythonExtractor()
    extraction = extractor.extract(module_key_for_path(entry.path), entry.path,
                                   digest, source)
    symbols = []
    for definition in extraction.definitions:
        if definition.kind == "module":
            continue
        start = definition.lineno
        end = _line_of_byte(source, definition.end_byte)
        symbols.append(CodeSymbol(
            symbol_key=definition.semantic_key,
            kind=definition.kind,
            qualname=definition.qualname,
            path=entry.path,
            signature=_signature_text(definition),
            start_line=start,
            end_line=max(start, end),
            visibility="private" if definition.qualname.split(".")[-1].startswith("_")
            else "public",
            body_hash=extraction.body_hash_for(definition),
            extractor="cogcode",
        ))
    sources[entry.path] = source
    index[entry.path] = {"module_key": extraction.module_key,
                         "status": extraction.file.status.value,
                         "symbols": len(symbols)}
    diagnostics = [dict(item) for item in extraction.diagnostics]
    return symbols, diagnostics, []


def _sitting_symbols(con, path: str, source: str) -> tuple[list[CodeSymbol], list[dict]]:
    language = None
    for row in con.execute("SELECT language, extensions FROM ast_supported_languages()").fetchall():
        if not isinstance(row[0], str):
            continue
        ext = Path(path).suffix.lower().lstrip(".")
        if any(str(item).lower() == ext for item in (row[1] or [])):
            language = row[0]
            break
    if language is None:
        return [], [{"code": "language_unsupported", "path": path}]
    table = "ast_ctx"
    con.execute(f"DROP TABLE IF EXISTS {table}")
    con.execute(f"CREATE TEMP TABLE {table} AS SELECT * FROM parse_ast(?, ?, peek := 'full')",
                [source, language])
    rows = con.execute(
        f"SELECT type, name, start_line, end_line FROM {table} "
        "WHERE name IS NOT NULL AND name <> '' AND type IN "
        "('function_definition','class_definition','method_definition',"
        "'function_declaration','class_declaration') ORDER BY start_line, name"
    ).fetchall()
    symbols = []
    for kind, name, start, end in rows:
        kind_name = ("class" if "class" in kind else "function")
        symbols.append(CodeSymbol(
            symbol_key=f"{path}#{name}:{kind_name}",
            kind=kind_name,
            qualname=name,
            path=path,
            signature=None,
            start_line=int(start) if start is not None else None,
            end_line=int(end) if end is not None else None,
            visibility="public",
            extractor="sitting_duck",
        ))
    con.execute(f"DROP TABLE IF EXISTS {table}")
    return symbols, []


def _open_sitting(install_missing: bool = False):
    import duckdb
    con = duckdb.connect()
    for name in ("sitting_duck", "duck_block_utils"):
        try:
            con.execute(f"LOAD {name}")
        except Exception:
            if not install_missing:
                con.close()
                raise ContextError("duck_extension_missing", path=f"$.extensions.{name}") from None
            con.execute(f"INSTALL {name} FROM community")
            con.execute(f"LOAD {name}")
    rows = con.execute(
        "SELECT extension_name, extension_version FROM duckdb_extensions() "
        "WHERE extension_name IN ('sitting_duck','duck_block_utils')").fetchall()
    found = {row[0]: row[1] for row in rows}
    for name, version in EXTENSION_VERSIONS.items():
        if found.get(name) != version:
            con.close()
            raise ContextError("duck_extension_version", path=f"$.extensions.{name}")
    return con


def build_codemap(workspace: str | Path, selection: Selection,
                  *, install_missing: bool = False) -> Codemap:
    root = Path(workspace)
    if not root.is_absolute() or not root.is_dir() or root.is_symlink():
        raise ContextError("workspace must be an absolute directory", path="$.workspace")
    files: list[dict[str, Any]] = []
    symbols: list[CodeSymbol] = []
    edges: list[CodeEdge] = []
    diagnostics: list[dict[str, Any]] = []
    sources: dict[str, str] = {}
    index: dict[str, dict[str, Any]] = {}
    sitting = None
    try:
        for entry in selection.entries:
            raw, problem = _read(root, entry)
            if problem is not None:
                diagnostics.append(problem)
                files.append({"path": entry.path, "language": Path(entry.path).suffix.lstrip("."),
                              "blob_sha256": entry.blob_sha256 or "", "status": "failed"})
                continue
            assert raw is not None
            digest = sha256_hex(raw)
            if entry.path.endswith(".py"):
                file_symbols, file_diags, _ = _python_file(root, entry, raw, index, sources)
                symbols.extend(file_symbols)
                diagnostics.extend(file_diags)
                files.append({"path": entry.path, "language": "python",
                              "blob_sha256": digest, "status": index[entry.path]["status"]})
            else:
                if sitting is None:
                    sitting = _open_sitting(install_missing=install_missing)
                try:
                    source = raw.decode("utf-8")
                except UnicodeDecodeError:
                    diagnostics.append({"code": "invalid_utf8", "path": entry.path})
                    files.append({"path": entry.path, "language": Path(entry.path).suffix.lstrip("."),
                                  "blob_sha256": digest, "status": "failed"})
                    continue
                file_symbols, file_diags = _sitting_symbols(sitting, entry.path, source)
                symbols.extend(file_symbols)
                diagnostics.extend(file_diags)
                files.append({"path": entry.path, "language": Path(entry.path).suffix.lstrip("."),
                              "blob_sha256": digest,
                              "status": "parsed" if file_symbols else "unsupported"})
        if len(sources) > 1:
            from ..analysis.cpython_extract import module_key_for_path
            from ..analysis.resolver import module_path_index, resolve_file
            index_map = module_path_index(sources)
            for path, source in sorted(sources.items()):
                try:
                    resolved = resolve_file(
                        module_key_for_path(path), source, index_map,
                        "00000000-0000-4000-8000-000000000000",
                        "00000000-0000-4000-8000-000000000001",
                        path=path, blob_sha256=sha256_hex(source.encode()))
                except Exception as exc:  # noqa: BLE001
                    diagnostics.append({"code": "resolver_error", "path": path,
                                        "message": type(exc).__name__})
                    continue
                for edge in resolved:
                    edges.append(CodeEdge(
                        source=edge.source_semantic_key,
                        target=edge.target_semantic_key,
                        kind="calls",
                        confidence=edge.confidence.value,
                        reason=edge.reason,
                    ))
    finally:
        if sitting is not None:
            sitting.close()
    return Codemap(files=tuple(files), symbols=tuple(symbols),
                   edges=tuple(edges), diagnostics=tuple(diagnostics))


def open_index(path: str | Path):
    """Open a built index read-only with external file access disabled."""
    import duckdb
    return duckdb.connect(str(path), read_only=True,
                          config={"enable_external_access": False})


@dataclass
class DuckContextIndex:
    """Build a disposable ``codemap.duckdb`` from a validated codemap."""

    path: Path
    install_missing: bool = False

    def build(self, workspace: str | Path, selection: Selection,
              codemap: Codemap | None = None) -> dict[str, Any]:
        import duckdb
        if codemap is None:
            codemap = build_codemap(workspace, selection,
                                    install_missing=self.install_missing)
        root = Path(workspace)
        con = duckdb.connect(str(self.path))
        try:
            for name in ("sitting_duck", "duck_block_utils"):
                try:
                    con.execute(f"LOAD {name}")
                except Exception:
                    if not self.install_missing:
                        raise ContextError("duck_extension_missing",
                                           path=f"$.extensions.{name}") from None
                    con.execute(f"INSTALL {name} FROM community")
                    con.execute(f"LOAD {name}")
            versions = {row[0]: row[1] for row in con.execute(
                "SELECT extension_name, extension_version FROM duckdb_extensions() "
                "WHERE extension_name IN ('sitting_duck','duck_block_utils')").fetchall()}
            for name, version in EXTENSION_VERSIONS.items():
                if versions.get(name) != version:
                    raise ContextError("duck_extension_version",
                                       path=f"$.extensions.{name}")
            con.execute("CREATE TABLE code_files(path VARCHAR, language VARCHAR, blob_sha256 VARCHAR, status VARCHAR, token_estimate INTEGER)")
            con.execute("CREATE TABLE code_symbols(symbol_key VARCHAR, path VARCHAR, kind VARCHAR, qualname VARCHAR, signature VARCHAR, start_line INTEGER, end_line INTEGER, body_hash VARCHAR, extractor VARCHAR)")
            con.execute("CREATE TABLE code_edges(source VARCHAR, target VARCHAR, kind VARCHAR, confidence VARCHAR, reason VARCHAR)")
            con.execute("CREATE TABLE code_blocks(path VARCHAR, start_line INTEGER, end_line INTEGER, kind VARCHAR, content VARCHAR, token_estimate INTEGER)")
            symbol_rows = [(item.symbol_key, item.path, item.kind, item.qualname,
                            item.signature, item.start_line, item.end_line,
                            item.body_hash, item.extractor)
                           for item in codemap.symbols]
            if symbol_rows:
                con.executemany("INSERT INTO code_symbols VALUES (?,?,?,?,?,?,?,?,?)", symbol_rows)
            edge_rows = [(item.source, item.target, item.kind, item.confidence, item.reason)
                         for item in codemap.edges]
            if edge_rows:
                con.executemany("INSERT INTO code_edges VALUES (?,?,?,?,?)", edge_rows)
            for entry in selection.entries:
                raw, problem = _read(root, entry)
                if problem is not None:
                    continue
                assert raw is not None
                try:
                    source = raw.decode("utf-8")
                except UnicodeDecodeError:
                    continue
                rendered = ""
                try:
                    language = None
                    for row in con.execute("SELECT language, extensions FROM ast_supported_languages()").fetchall():
                        ext = Path(entry.path).suffix.lower().lstrip(".")
                        if any(str(item).lower() == ext for item in (row[1] or [])):
                            language = row[0]
                            break
                    if language is not None:
                        con.execute("DROP TABLE IF EXISTS ast_blocks")
                        con.execute("CREATE TEMP TABLE ast_blocks AS SELECT * FROM parse_ast(?, ?, peek := 'full')",
                                    [source, language])
                        blocks = con.execute(
                            "SELECT duck_blocks_validate(list(block ORDER BY element_order)).valid, "
                            "duck_blocks_to_text(list(block ORDER BY element_order)) "
                            "FROM ast_to_blocks_from('ast_blocks') GROUP BY file_path").fetchall()
                        rendered = "\n".join(item[1] for item in blocks if isinstance(item[1], str))
                except Exception:  # noqa: BLE001 - blocks are a projection, not truth
                    pass
                token_estimate = max(1, len(rendered.encode("utf-8")) // 4)
                con.execute("INSERT INTO code_blocks VALUES (?,?,?,?,?,?)",
                            [entry.path, 1, max(1, source.count("\n") + 1),
                             "document", rendered, token_estimate])
                con.execute("INSERT INTO code_files VALUES (?,?,?,?,?)",
                            [entry.path, Path(entry.path).suffix.lstrip("."),
                             sha256_hex(raw), "parsed", token_estimate])
            con.execute("SET enable_external_access=false")
            meta = {
                "schema": 1,
                "codemap_digest": codemap.digest,
                "selection_digest": selection.digest,
                "extensions": versions,
                "files": len(selection.entries),
                "symbols": len(codemap.symbols),
                "edges": len(codemap.edges),
            }
            meta["index_digest"] = content_hash(meta)
            meta_path = self.path.with_suffix(".meta.json")
            meta_path.write_text(json.dumps(meta, ensure_ascii=False, sort_keys=True,
                                            separators=(",", ":")) + "\n",
                                 encoding="utf-8")
            os.chmod(meta_path, 0o600)
            return meta
        finally:
            con.close()
