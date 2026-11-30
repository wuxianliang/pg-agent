"""Sitting Duck AST adapter (blueprint §8.1, P0-02).

Sitting Duck 1.19.0 is a DuckDB community extension.  The adapter owns one
in-memory DuckDB connection, loads the extension from a dedicated extension
directory, and parses literal source with ``parse_ast_list_table(source,
'python')``.  It never parses a repository file by path: the source always
comes from the snapshot blob, so the literal-source table function is the
production path.  ``read_ast(path)`` was probed during P0-02 and has these
columns::

    node_id, type, semantic_type, flags, name, qualified_name, signature_type,
    parameters, modifiers, annotations, receiver, file_path, language,
    start_line, end_line, parent_id, depth, sibling_index, children_count,
    descendant_count, scope, peek

It adds ``receiver`` but still has no byte or column offsets; it is not used
here.

Pinned toolchain (P0-01/P0-02)::

    duckdb            2.0.1
    sitting_duck      v1.19.0 (community)

Observed schema (P0-02, verified against the real extension)::

    node_id, type, name, qualified_name, start_line, end_line, parent_id,
    depth, sibling_index, children_count, descendant_count, scope, peek,
    semantic_type, flags, signature_type, parameters, modifiers, annotations,
    file_path, language

There are **no byte or column fields** in ``parse_ast_list_table``.  RawNode
``start_column``/``end_column`` therefore stay ``None``.  ``start_byte``/
``end_byte`` are derived here from the 1-based line range and the UTF-8 source
(the raw table only carries lines); ranges are half-open ``[start, end)`` and
exclude the line terminator of ``end_line``.  Byte ranges in EvidenceRef that
must be exact CPython coordinates come from the CPython extractor; the derived
ranges are for AST evidence and must not be treated as a byte-for-byte
replacement for CPython's offsets.

Syntax status is tree-based.  ``parse_ast_list_table`` generally does not
raise for malformed Python; tree-sitter recovery either emits one or more
``ERROR`` nodes or silently inserts a missing token (for example ``def f(:``
yields a synthetic ``)`` and no ``ERROR`` node).  ``classify`` reports
``SYNTAX_ERROR`` when an ``ERROR`` node exists anywhere in the tree, including
as an ancestor of another node.  Files whose malformed syntax is fully
recovered without an ``ERROR`` node are reported as ``PARSED`` here; CPython's
syntax check, not this adapter, is the authority for that residual case.

The connection is locked down after the extension is loaded: parsing uses
literal strings only and must not read files, URLs or a second extension.
DuckDB 2.0.1 enforces two constraints that shape ``open``:

* with ``enable_external_access=false`` a connection refuses *all* extension
  loads, including ``LOAD '<abs path>'``, so external access is disabled only
  after LOAD;
* with ``allow_unsigned_extensions=false`` a cold ``LOAD '<abs path>'`` of a
  community extension is refused because the repository signature metadata is
  not used for a direct path load; the signed path is ``LOAD sitting_duck`` by
  name from the dedicated ``extension_directory``.

``extension_path`` therefore accepts the already-installed signed extension
path and is verified against ``duckdb_extensions().install_path`` before the
named LOAD; it does not bypass DuckDB's signature check.  See the P0-02
integration test for the recorded probe.
"""
from __future__ import annotations

import hashlib
import math
import re
import shutil
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence

import duckdb

from ..domain.canonical import CanonicalError, canonical_json
from ..domain.errors import CogcodeError, ErrorCode
from .model import FileStatus, RawNode

__all__ = [
    "DUCKDB_VERSION",
    "SITTING_DUCK_VERSION",
    "SittingDuckAdapter",
    "SittingDuckFile",
    "SittingDuckRun",
]

#: Pinned by P0-01; ``open`` refuses to run on any other DuckDB.
DUCKDB_VERSION = "2.0.1"
#: Pinned by P0-01/P0-02; the version reported by ``duckdb_extensions()``.
SITTING_DUCK_VERSION = "v1.19.0"

_EXTENSION_NAME = "sitting_duck"
_INSTALL_SQL = f"INSTALL {_EXTENSION_NAME} FROM community"
_LOAD_SQL = f"LOAD {_EXTENSION_NAME}"
_PARSE_SQL = "SELECT * FROM parse_ast_list_table(?, 'python')"

#: Guard against runaway expression trees from a hostile/huge source.
_MAX_EXPRESSION_DEPTH = 1000
_MAX_DIAGNOSTICS = 32
_MAX_MESSAGE_CHARS = 240

_RAW_ARTIFACT_DDL = """
CREATE OR REPLACE TABLE {name} (
    analysis_run_id VARCHAR NOT NULL,
    path VARCHAR NOT NULL,
    blob_sha256 VARCHAR NOT NULL,
    node_id VARCHAR,
    parent_id VARCHAR,
    type VARCHAR,
    semantic_type INTEGER,
    name VARCHAR,
    qualified_name VARCHAR,
    scope VARCHAR,
    start_line INTEGER,
    end_line INTEGER,
    start_column INTEGER,
    end_column INTEGER,
    start_byte BIGINT,
    end_byte BIGINT,
    depth INTEGER,
    sibling_index INTEGER
)
"""

_INSERT_SQL = (
    "INSERT INTO {name} VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
)

_MEMORY_LIMIT = re.compile(r"^[0-9]+(?:\.[0-9]+)?\s*(?:B|KB|MB|GB|TB)$", re.I)
_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
_WHITESPACE = re.compile(r"\s+")


# ---------------------------------------------------------------------------
# Public result shapes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SittingDuckFile:
    """One file's raw tree and file-level status."""

    path: str
    blob_sha256: str
    status: FileStatus
    nodes: tuple[RawNode, ...] = ()
    diagnostics: tuple[dict[str, Any], ...] = ()

    @property
    def raw_nodes(self) -> int:
        return len(self.nodes)


@dataclass(frozen=True)
class SittingDuckRun:
    """Per-file results for one analysis run."""

    files: tuple[SittingDuckFile, ...] = ()

    @property
    def raw_nodes(self) -> int:
        return sum(len(item.nodes) for item in self.files)


# ---------------------------------------------------------------------------
# Adapter
# ---------------------------------------------------------------------------


class SittingDuckAdapter:
    """Own a pinned, sandboxed Sitting Duck connection.

    ``open`` is explicit and idempotent; ``parse_source``/``parse_many`` open
    lazily.  ``write_raw_artifact`` and ``copy_to_parquet`` use a fresh
    in-memory artifact connection, so the parse connection never regains file
    access.  ``close`` releases the parse connection and any extension
    directory the adapter created; a context-manager block does the same.

    ``extension_path`` must be the installed, signed extension path (normally
    ``adapter.extension_install_path``); it is checked against
    ``duckdb_extensions().install_path`` and then loaded by name so DuckDB's
    signature verification stays enabled.
    """

    def __init__(
        self,
        *,
        extension_directory: Path | None = None,
        extension_path: str | None = None,
        allow_install: bool = True,
        install_timeout_s: float = 120.0,
        query_timeout_s: float = 30.0,
        max_source_bytes: int = 1_048_576,
        memory_limit: str = "512MB",
        threads: int = 1,
    ) -> None:
        if extension_directory is not None:
            try:
                self._configured_extension_directory: Path | None = Path(
                    extension_directory
                ).expanduser()
            except TypeError:
                raise _invalid("extension_directory must be a path",
                               reason="invalid_extension_directory") from None
        else:
            self._configured_extension_directory = None
        if extension_path is not None:
            if not isinstance(extension_path, (str, Path)):
                raise _invalid("extension_path must be a path",
                               reason="invalid_extension_path")
            self._configured_extension_path: str | None = str(
                Path(extension_path).expanduser()
            )
        else:
            self._configured_extension_path = None
        if not isinstance(allow_install, bool):
            raise _invalid("allow_install must be a bool",
                           reason="invalid_allow_install")
        self.allow_install = allow_install
        self.install_timeout_s = _positive_seconds(
            install_timeout_s, "install_timeout_s"
        )
        self.query_timeout_s = _positive_seconds(query_timeout_s, "query_timeout_s")
        self.max_source_bytes = _positive_int(max_source_bytes, "max_source_bytes")
        if not isinstance(memory_limit, str) or not _MEMORY_LIMIT.fullmatch(
            memory_limit
        ):
            raise _invalid("memory_limit must look like '512MB'",
                           reason="invalid_memory_limit")
        self.memory_limit = memory_limit
        self.threads = _positive_int(threads, "threads")

        self._connection: duckdb.DuckDBPyConnection | None = None
        self._extension_directory: Path | None = None
        self._owned_extension_directory = False
        self._extension_install_path: str | None = None
        self._extension_version: str | None = None
        #: Diagnostics from the most recent ``parse_source`` call.  ``parse_many``
        #: exposes diagnostics per file instead.
        self.last_diagnostics: tuple[dict[str, Any], ...] = ()

    # -- lifecycle ----------------------------------------------------------

    @property
    def is_open(self) -> bool:
        return self._connection is not None

    @property
    def connection(self) -> duckdb.DuckDBPyConnection | None:
        return self._connection

    @property
    def extension_directory(self) -> Path | None:
        return self._extension_directory

    @property
    def extension_install_path(self) -> str | None:
        """Absolute path of the loaded extension, recorded after ``open``."""
        return self._extension_install_path

    @property
    def extension_version(self) -> str | None:
        """Version reported by ``duckdb_extensions()`` when ``open`` verified it."""
        return self._extension_version

    def open(self) -> duckdb.DuckDBPyConnection:
        """Create the connection, install/load the pinned extension, lock down.

        Raises ``CogcodeError(SANDBOX_FAILURE)`` with a stable ``reason`` in
        ``details`` for a version mismatch, a missing/broken extension, a
        failed INSTALL or a failed configuration.  Error text never includes
        the source, the extension path or credentials.
        """
        if self._connection is not None:
            return self._connection

        if duckdb.__version__ != DUCKDB_VERSION:
            raise _sandbox(
                "duckdb_version_mismatch",
                "DuckDB version does not match the pinned toolchain",
                expected=DUCKDB_VERSION,
                actual=duckdb.__version__,
            )

        owned = False
        if self._configured_extension_directory is None:
            extension_dir = Path(tempfile.mkdtemp(prefix="cogcode-sitting-duck-"))
            owned = True
        else:
            extension_dir = self._configured_extension_directory
            try:
                extension_dir.mkdir(parents=True, exist_ok=True)
            except OSError:
                raise _sandbox(
                    "extension_directory_unavailable",
                    "Sitting Duck extension directory is not writable",
                ) from None

        con: duckdb.DuckDBPyConnection | None = None
        try:
            try:
                con = duckdb.connect(
                    database=":memory:",
                    config={
                        "extension_directory": str(extension_dir),
                        "allow_unsigned_extensions": False,
                    },
                )
            except Exception:
                raise _sandbox(
                    "connection_failed",
                    "could not open the sitting_duck DuckDB connection",
                ) from None

            self._apply_limits(con)
            self._install_and_load(con)
            self._verify_extension(con)

            # Parsing is literal-source only.  After LOAD there is no reason to
            # keep file/network/extension access, so the parse connection is
            # tightened.  (A connection that starts with external access
            # disabled cannot LOAD an extension at all in DuckDB 2.0.1.)
            try:
                con.execute("SET enable_external_access=false")
            except Exception:
                raise _sandbox(
                    "sandbox_lockdown_failed",
                    "could not disable external access on the parse connection",
                ) from None

            self._connection = con
            self._extension_directory = extension_dir
            self._owned_extension_directory = owned
            return con
        except BaseException:
            self._extension_install_path = None
            self._extension_version = None
            if con is not None:
                try:
                    con.close()
                except Exception:
                    pass
            if owned:
                shutil.rmtree(extension_dir, ignore_errors=True)
            raise

    def close(self) -> None:
        con, self._connection = self._connection, None
        if con is not None:
            try:
                con.close()
            except Exception:
                pass
        if self._owned_extension_directory and self._extension_directory is not None:
            shutil.rmtree(self._extension_directory, ignore_errors=True)
        self._owned_extension_directory = False
        self._extension_directory = None
        self._extension_install_path = None
        self._extension_version = None

    def __enter__(self) -> "SittingDuckAdapter":
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        self.close()
        return False

    # -- parsing ------------------------------------------------------------

    def parse_source(
        self,
        source: str,
        *,
        path: str,
        blob_sha256: str,
        analysis_run_id: str,
    ) -> tuple[RawNode, ...]:
        """Parse one literal source string into raw nodes.

        Empty and whitespace-only sources return ``()`` before DuckDB is
        queried.  A source over ``max_source_bytes`` raises
        ``CogcodeError(INVALID_REQUEST)`` with ``details['reason'] ==
        'too_large'``.  Line-derived byte ranges that cannot be trusted are
        left as ``None`` and reported in ``last_diagnostics``.
        """
        nodes, diagnostics = self._parse_source(
            source,
            path=path,
            blob_sha256=blob_sha256,
            analysis_run_id=analysis_run_id,
        )
        self.last_diagnostics = diagnostics
        return nodes

    def classify(self, source: str, nodes: Sequence[RawNode]) -> FileStatus:
        """Return the file status implied by the source and raw tree.

        ``EMPTY`` is decided from the source, not from "no definitions";
        a file that parses cleanly but defines nothing is still ``PARSED``.
        """
        if not isinstance(source, str):
            raise _invalid("source must be a string", reason="invalid_source")
        if not source.strip():
            return FileStatus.EMPTY
        by_id = {node.node_id: node for node in nodes}
        for node in nodes:
            if _node_in_error_tree(node, by_id):
                return FileStatus.SYNTAX_ERROR
        return FileStatus.PARSED

    def parse_many(
        self,
        files: Iterable[tuple[str, str, str]],
        analysis_run_id: str,
    ) -> SittingDuckRun:
        """Parse many ``(path, blob_sha256, source)`` files on one connection.

        A too-large file becomes ``TOO_LARGE`` without parsing.  An invalid
        encoding or an extension/runtime exception becomes ``ANALYZER_ERROR``
        with a bounded diagnostic; the remaining files are still processed.
        """
        _require_text(analysis_run_id, "analysis_run_id")
        self.open()
        results: list[SittingDuckFile] = []

        for entry in files:
            try:
                path, blob_sha256, source = entry
            except (TypeError, ValueError):
                raise _invalid(
                    "files must yield (path, blob_sha256, source)",
                    reason="invalid_files_iterable",
                ) from None
            _require_text(path, "path")
            _require_text(blob_sha256, "blob_sha256")
            if not isinstance(source, str):
                raise _invalid("source must be a string", reason="invalid_source")

            try:
                encoded = source.encode("utf-8")
            except UnicodeEncodeError:
                results.append(
                    SittingDuckFile(
                        path=path,
                        blob_sha256=blob_sha256,
                        status=FileStatus.ANALYZER_ERROR,
                        diagnostics=(
                            {
                                "code": "analyzer_error",
                                "reason": "invalid_utf8",
                                "path": path,
                            },
                        ),
                    )
                )
                continue

            if len(encoded) > self.max_source_bytes:
                results.append(
                    SittingDuckFile(
                        path=path,
                        blob_sha256=blob_sha256,
                        status=FileStatus.TOO_LARGE,
                        diagnostics=(
                            {
                                "code": "source_too_large",
                                "reason": "source_too_large",
                                "path": path,
                                "max_source_bytes": self.max_source_bytes,
                                "source_bytes": len(encoded),
                            },
                        ),
                    )
                )
                continue

            if not source.strip():
                results.append(
                    SittingDuckFile(
                        path=path,
                        blob_sha256=blob_sha256,
                        status=FileStatus.EMPTY,
                    )
                )
                continue

            try:
                nodes, diagnostics = self._parse_source(
                    source,
                    path=path,
                    blob_sha256=blob_sha256,
                    analysis_run_id=analysis_run_id,
                )
                status = self.classify(source, nodes)
                if status is FileStatus.SYNTAX_ERROR:
                    diagnostics = _bound_diagnostics(
                        (*diagnostics, _syntax_diagnostic(path, nodes))
                    )
            except Exception as exc:  # noqa: BLE001 - one file must not stop the run
                nodes = ()
                status = FileStatus.ANALYZER_ERROR
                diagnostics = (
                    self._analyzer_diagnostic(exc, path, source=source),
                )

            results.append(
                SittingDuckFile(
                    path=path,
                    blob_sha256=blob_sha256,
                    status=status,
                    nodes=tuple(nodes),
                    diagnostics=diagnostics,
                )
            )

        return SittingDuckRun(files=tuple(results))

    def _parse_source(
        self,
        source: str,
        *,
        path: str,
        blob_sha256: str,
        analysis_run_id: str,
    ) -> tuple[tuple[RawNode, ...], tuple[dict[str, Any], ...]]:
        _require_text(path, "path")
        _require_text(blob_sha256, "blob_sha256")
        _require_text(analysis_run_id, "analysis_run_id")
        if not isinstance(source, str):
            raise _invalid("source must be a string", reason="invalid_source")

        try:
            source_bytes = source.encode("utf-8")
        except UnicodeEncodeError:
            raise CogcodeError(
                ErrorCode.INVALID_REQUEST,
                "source is not valid UTF-8",
                path="$.source",
                details={"reason": "invalid_utf8"},
            ) from None

        if len(source_bytes) > self.max_source_bytes:
            raise CogcodeError(
                ErrorCode.INVALID_REQUEST,
                "source exceeds max_source_bytes",
                path="$.source",
                details={
                    "reason": "too_large",
                    "max_source_bytes": self.max_source_bytes,
                    "source_bytes": len(source_bytes),
                },
            )

        if not source.strip():
            return (), ()

        self.open()
        try:
            columns, rows = self._fetch(_PARSE_SQL, [source])
        except CogcodeError:
            raise
        except Exception as exc:  # noqa: BLE001 - extension/runtime boundary
            raise _sandbox(
                "parse_failed",
                "Sitting Duck parse failed",
                error_type=type(exc).__name__,
            ) from None

        index = {name: position for position, name in enumerate(columns)}
        missing = [
            name
            for name in ("node_id", "type", "start_line", "end_line",
                         "parent_id", "depth", "sibling_index")
            if name not in index
        ]
        if missing:
            raise _sandbox(
                "schema_changed",
                "parse_ast_list_table returned an unexpected schema",
                missing=missing,
            )

        line_starts = _line_starts(source_bytes)
        diagnostics: list[dict[str, Any]] = []
        nodes: list[RawNode] = []

        for raw_row in rows:
            row = dict(zip(columns, raw_row))
            node_id = _text_or_none(row.get("node_id"))
            if node_id is None:
                diagnostics.append(
                    {"code": "missing_node_id", "path": path}
                )
                continue

            node_type = _text_or_none(row.get("type")) or ""
            if not node_type:
                diagnostics.append(
                    {"code": "missing_node_type", "path": path,
                     "node_id": node_id}
                )

            start_line = _int_or_none(row.get("start_line"))
            end_line = _int_or_none(row.get("end_line"))
            start_byte, end_byte, problem = _byte_range(
                source_bytes, line_starts, start_line, end_line
            )
            if problem is not None:
                diagnostics.append(
                    {
                        "code": "invalid_line_range",
                        "reason": problem,
                        "path": path,
                        "node_id": node_id,
                        "start_line": start_line,
                        "end_line": end_line,
                    }
                )

            try:
                qualified_name = _qualified_name_text(row.get("qualified_name"))
            except CanonicalError:
                qualified_name = None
                diagnostics.append(
                    {"code": "qualified_name_unserializable", "path": path,
                     "node_id": node_id}
                )

            nodes.append(
                RawNode(
                    analysis_run_id=analysis_run_id,
                    path=path,
                    blob_sha256=blob_sha256,
                    node_id=node_id,
                    parent_id=_text_or_none(row.get("parent_id")),
                    type=node_type,
                    semantic_type=_int_or_none(row.get("semantic_type")),
                    name=_text_or_none(row.get("name")),
                    qualified_name=qualified_name,
                    scope=row.get("scope"),
                    start_line=start_line,
                    end_line=end_line,
                    # parse_ast_list_table has no column/byte fields.  Byte
                    # evidence is derived above; byte columns stay None.
                    start_column=None,
                    end_column=None,
                    start_byte=start_byte,
                    end_byte=end_byte,
                    depth=_int_or_none(row.get("depth")),
                    sibling_index=_int_or_none(row.get("sibling_index")),
                )
            )

        return tuple(nodes), _bound_diagnostics(tuple(diagnostics))

    # -- artifacts ----------------------------------------------------------

    def write_raw_artifact(
        self,
        nodes: Iterable[RawNode],
        *,
        name: str = "raw_ast_nodes",
    ) -> dict[str, Any]:
        """Create the blueprint raw table and return its deterministic hash.

        Rows are canonicalized as JSON arrays in ``(path, node_id)`` order
        (node ids are run-local inside a file, so path is the tie-breaker) and
        the SHA-256 is taken over their concatenation.  This table hash is the
        hash used by the Result Bundle; :meth:`copy_to_parquet` offers the
        file-bytes hash separately.

        When the adapter is open, the table is created on its analysis
        connection (so ``workspace_path`` resolves there while the adapter is
        alive).  A closed adapter builds the table on a fresh in-memory
        connection instead, keeping this helper usable before/after parsing.
        """
        table = _table_name(name)
        rows = _artifact_rows(tuple(nodes))
        table_sha = _rows_sha256(rows)

        con = self._connection
        owned = con is None
        if con is None:
            con = self._artifact_connection()
        try:
            try:
                con.execute(_RAW_ARTIFACT_DDL.format(name=table))
                insert_sql = _INSERT_SQL.format(name=table)
                for start in range(0, len(rows), 500):
                    con.executemany(insert_sql, rows[start:start + 500])
            except Exception as exc:  # noqa: BLE001 - artifact boundary
                raise _invalid(
                    "could not build the raw AST artifact table",
                    reason="artifact_write_failed",
                    error_type=type(exc).__name__,
                ) from None
        finally:
            if owned:
                con.close()

        return {"workspace_path": table, "sha256": table_sha, "rows": len(rows)}

    def copy_to_parquet(
        self,
        nodes: Iterable[RawNode],
        path: str | Path,
        *,
        name: str = "raw_ast_nodes",
    ) -> dict[str, Any]:
        """Write the raw table to Parquet and hash the file bytes.

        Returns both hashes: ``sha256`` is the Parquet file hash, while
        ``table_sha256`` is the canonical row hash used by the bundle.  The
        export uses a fresh connection with external access enabled; the
        adapter's parse connection remains locked down.
        """
        table = _table_name(name)
        rows = _artifact_rows(tuple(nodes))
        table_sha = _rows_sha256(rows)
        target = Path(path).expanduser()
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            raise _invalid(
                "could not create the Parquet output directory",
                reason="parquet_output_unavailable",
            ) from None

        con = self._artifact_connection()
        try:
            try:
                con.execute(_RAW_ARTIFACT_DDL.format(name=table))
                insert_sql = _INSERT_SQL.format(name=table)
                for start in range(0, len(rows), 500):
                    con.executemany(insert_sql, rows[start:start + 500])
                con.execute(
                    f"COPY {table} TO '{_sql_literal(str(target))}' "
                    "(FORMAT PARQUET)"
                )
            except Exception as exc:  # noqa: BLE001 - export boundary
                raise _sandbox(
                    "parquet_export_failed",
                    "could not export the raw AST artifact to Parquet",
                    error_type=type(exc).__name__,
                ) from None
        finally:
            con.close()

        return {
            "workspace_path": table,
            "path": str(target),
            "sha256": _file_sha256(target),
            "table_sha256": table_sha,
            "rows": len(rows),
        }

    # -- internals ----------------------------------------------------------

    def _apply_limits(self, con: duckdb.DuckDBPyConnection) -> None:
        try:
            con.execute(f"SET memory_limit = '{self.memory_limit}'")
            con.execute(f"SET threads = {self.threads}")
            con.execute(f"SET max_expression_depth = {_MAX_EXPRESSION_DEPTH}")
            con.execute("SET autoinstall_known_extensions=false")
            con.execute("SET autoload_known_extensions=false")
        except Exception:
            raise _sandbox(
                "configuration_failed",
                "could not apply the sitting_duck DuckDB settings",
            ) from None

    def _artifact_connection(self) -> duckdb.DuckDBPyConnection:
        """Fresh in-memory connection for artifact work without a parse one.

        Used when ``write_raw_artifact`` runs on a closed adapter and for
        Parquet export (the parse connection is locked down and cannot write
        files).  It deliberately does not load a grammar extension.
        """
        try:
            con = duckdb.connect(database=":memory:")
            con.execute(f"SET memory_limit = '{self.memory_limit}'")
            con.execute(f"SET threads = {self.threads}")
            con.execute("SET preserve_insertion_order=true")
            return con
        except Exception:  # pragma: no cover - environment failure
            raise _sandbox(
                "artifact_connection_failed",
                "could not open the raw artifact DuckDB connection",
            ) from None

    def _install_and_load(self, con: duckdb.DuckDBPyConnection) -> None:
        configured_path = self._configured_extension_path
        if configured_path is not None:
            target = Path(configured_path).resolve()
            if not target.is_file():
                raise _sandbox(
                    "extension_not_found",
                    "Sitting Duck extension file does not exist",
                )
            row = self._extension_row(con)
            installed_path = row.get("install_path") if row else None
            if (
                row is not None
                and bool(row.get("installed"))
                and installed_path is not None
                and Path(str(installed_path)).resolve() == target
            ):
                # Load the installed extension through DuckDB's repository
                # signature path.  DuckDB 2.0.1 refuses a cold direct LOAD of
                # a community extension file while unsigned extensions are
                # disabled, even though the file is the signed installed one;
                # loading by name keeps signature verification enabled.
                self._execute_load(con)
                return
            raise _sandbox(
                "extension_path_not_signed",
                "explicit extension path is not the installed signed "
                "extension; DuckDB requires allow_unsigned_extensions for a "
                "direct path load",
            )

        row = self._extension_row(con)
        if row is not None and bool(row.get("installed")):
            # Load by name: a direct path LOAD is treated as unsigned by
            # DuckDB 2.0.1 and would fail allow_unsigned_extensions=false.
            self._execute_load(con)
            return

        if not self.allow_install:
            raise _sandbox(
                "extension_not_installed",
                "Sitting Duck is not installed and installation is disabled",
            )
        self._install(con)
        self._execute_load(con)

    def _install(self, con: duckdb.DuckDBPyConnection) -> None:
        fired = threading.Event()

        def _interrupt() -> None:
            fired.set()
            try:
                con.interrupt()
            except Exception:
                pass

        timer = threading.Timer(max(0.001, self.install_timeout_s), _interrupt)
        timer.daemon = True
        timer.start()
        try:
            con.execute(_INSTALL_SQL)
        except Exception as exc:  # noqa: BLE001 - network/extension boundary
            reason = (
                "extension_install_timeout"
                if fired.is_set()
                else "extension_install_failed"
            )
            raise _sandbox(
                reason,
                "Sitting Duck extension installation failed",
                error_type=type(exc).__name__,
                timeout_s=self.install_timeout_s,
            ) from None
        finally:
            timer.cancel()
        if fired.is_set():
            raise _sandbox(
                "extension_install_timeout",
                "Sitting Duck extension installation timed out",
                timeout_s=self.install_timeout_s,
            )

    def _execute_load(self, con: duckdb.DuckDBPyConnection) -> None:
        try:
            con.execute(_LOAD_SQL)
        except Exception as exc:  # noqa: BLE001 - extension boundary
            raise _sandbox(
                "extension_load_failed",
                "Sitting Duck extension failed to load",
                error_type=type(exc).__name__,
            ) from None

    def _extension_row(
        self, con: duckdb.DuckDBPyConnection
    ) -> dict[str, Any] | None:
        try:
            cursor = con.execute(
                "SELECT extension_name, installed, loaded, extension_version, "
                "install_path FROM duckdb_extensions() "
                f"WHERE extension_name = '{_EXTENSION_NAME}'"
            )
            columns = [item[0] for item in cursor.description]
            row = cursor.fetchone()
        except Exception:
            return None
        if row is None:
            return None
        return dict(zip(columns, row))

    def _verify_extension(self, con: duckdb.DuckDBPyConnection) -> None:
        row = self._extension_row(con)
        if row is None or not bool(row.get("loaded")):
            raise _sandbox(
                "extension_not_loaded",
                "Sitting Duck extension is not loaded",
            )
        version = row.get("extension_version")
        if version != SITTING_DUCK_VERSION:
            raise _sandbox(
                "extension_version_mismatch",
                "Sitting Duck version does not match the pinned toolchain",
                expected=SITTING_DUCK_VERSION,
                actual=version,
            )
        install_path = row.get("install_path")
        self._extension_install_path = (
            str(install_path) if install_path is not None else None
        )
        self._extension_version = str(version)

    def _fetch(
        self, sql: str, params: Sequence[Any]
    ) -> tuple[list[str], list[tuple]]:
        con = self._connection
        if con is None:  # pragma: no cover - callers open first
            raise _sandbox("connection_closed", "Sitting Duck connection is closed")

        fired = threading.Event()

        def _interrupt() -> None:
            fired.set()
            try:
                con.interrupt()
            except Exception:
                pass

        timer = threading.Timer(max(0.001, self.query_timeout_s), _interrupt)
        timer.daemon = True
        timer.start()
        try:
            cursor = con.execute(sql, list(params))
            columns = [item[0] for item in cursor.description]
            rows = cursor.fetchall()
        except Exception:
            if fired.is_set():
                raise _sandbox(
                    "query_timeout",
                    "Sitting Duck parse query timed out",
                    timeout_s=self.query_timeout_s,
                ) from None
            raise
        finally:
            timer.cancel()
        if fired.is_set():
            raise _sandbox(
                "query_timeout",
                "Sitting Duck parse query timed out",
                timeout_s=self.query_timeout_s,
            )
        return columns, rows

    def _analyzer_diagnostic(
        self, exc: BaseException, path: str, *, source: str
    ) -> dict[str, Any]:
        reason = "sitting_duck_error"
        if isinstance(exc, CogcodeError):
            reason = str(exc.details.get("reason") or exc.code.value)
        forbidden = [source]
        if self._extension_install_path:
            forbidden.append(self._extension_install_path)
        if self._extension_directory is not None:
            forbidden.append(str(self._extension_directory))
        if self._configured_extension_path:
            forbidden.append(self._configured_extension_path)
        return {
            "code": "analyzer_error",
            "reason": reason,
            "path": path,
            "error_type": type(exc).__name__,
            "message": self._scrub(str(exc), forbidden),
        }

    @staticmethod
    def _scrub(text: str, forbidden: Iterable[str]) -> str:
        result = text
        for value in forbidden:
            if value:
                result = result.replace(value, "<redacted>")
        return _WHITESPACE.sub(" ", result).strip()[:_MAX_MESSAGE_CHARS]


# ---------------------------------------------------------------------------
# Module helpers
# ---------------------------------------------------------------------------


def _invalid(message: str, *, reason: str, **details: Any) -> CogcodeError:
    return CogcodeError(
        ErrorCode.INVALID_REQUEST,
        message,
        path="$.sitting_duck",
        details={"reason": reason, **details},
    )


def _sandbox(reason: str, message: str, **details: Any) -> CogcodeError:
    return CogcodeError(
        ErrorCode.SANDBOX_FAILURE,
        message,
        path="$.sitting_duck",
        details={"reason": reason, **details},
    )


def _positive_int(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise _invalid(f"{name} must be a positive integer",
                       reason=f"invalid_{name}")
    return value


def _positive_seconds(value: object, name: str) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value <= 0
    ):
        raise _invalid(f"{name} must be a positive number of seconds",
                       reason=f"invalid_{name}")
    return float(value)


def _require_text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value:
        raise _invalid(f"{name} must be a non-empty string",
                       reason=f"invalid_{name}")
    return value


def _text_or_none(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    return str(value)


def _int_or_none(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _line_starts(data: bytes) -> tuple[int, ...]:
    """UTF-8 byte offset of every 1-based line start."""
    starts = [0]
    for offset, byte in enumerate(data):
        if byte == 0x0A:  # b"\n"
            starts.append(offset + 1)
    return tuple(starts)


def _byte_range(
    data: bytes,
    line_starts: tuple[int, ...],
    start_line: int | None,
    end_line: int | None,
) -> tuple[int | None, int | None, str | None]:
    """Derive a half-open UTF-8 byte range from 1-based inclusive lines.

    The end excludes the line terminator of ``end_line`` (and a preceding
    ``\\r`` for CRLF input).  Invalid or zero-width ranges return
    ``(None, None, reason)`` so the caller can record a diagnostic rather than
    fabricate evidence.
    """
    if start_line is None or end_line is None:
        return None, None, "missing_lines"
    if start_line < 1 or end_line < start_line or end_line > len(line_starts):
        return None, None, "line_out_of_range"
    start = line_starts[start_line - 1]
    if end_line < len(line_starts):
        end = line_starts[end_line] - 1
    else:
        end = len(data)
        # Tree-sitter reports a final empty line when the source ends with a
        # newline (module end_line == number of line starts).  That virtual
        # line's terminator is not part of the node.
        if end > 0 and data[end - 1:end] == b"\n":
            end -= 1
    if end > start and data[end - 1:end] == b"\r":
        end -= 1
    if end <= start:
        return None, None, "empty_byte_range"
    return start, end, None


def _qualified_name_text(value: Any) -> str | None:
    """Render Sitting Duck's qualified-name struct list as a dotted path.

    The extension stores ``qualified_name`` as a list of
    ``{semantic_type, name, index}`` structs.  RawNode exposes a string, so
    ``A.m`` is used; unusual shapes fall back to canonical JSON (lossless and
    deterministic) rather than ``repr``.
    """
    if value is None:
        return None
    if isinstance(value, str):
        return value or None
    if isinstance(value, (list, tuple)):
        parts: list[str] = []
        for item in value:
            if isinstance(item, str):
                if not item:
                    return canonical_json(value)
                parts.append(item)
            elif isinstance(item, dict):
                name = item.get("name")
                if isinstance(name, str) and name:
                    parts.append(name)
                else:
                    return canonical_json(value)
            else:
                return canonical_json(value)
        return ".".join(parts) if parts else None
    return canonical_json(value)


def _node_in_error_tree(node: RawNode, by_id: dict[str, RawNode]) -> bool:
    seen: set[str] = set()
    current: RawNode | None = node
    while current is not None and current.node_id not in seen:
        if current.type.upper() == "ERROR":
            return True
        seen.add(current.node_id)
        parent_id = current.parent_id
        current = by_id.get(parent_id) if parent_id is not None else None
    return False


def _syntax_diagnostic(path: str, nodes: Sequence[RawNode]) -> dict[str, Any]:
    first = next((node for node in nodes if node.type.upper() == "ERROR"), None)
    diagnostic: dict[str, Any] = {
        "code": "syntax_error",
        "reason": "error_node",
        "path": path,
    }
    if first is not None:
        diagnostic["node_id"] = first.node_id
        diagnostic["start_line"] = first.start_line
        diagnostic["end_line"] = first.end_line
    return diagnostic


def _bound_diagnostics(
    diagnostics: Iterable[dict[str, Any]],
) -> tuple[dict[str, Any], ...]:
    items = list(diagnostics)
    if len(items) <= _MAX_DIAGNOSTICS:
        return tuple(items)
    omitted = len(items) - _MAX_DIAGNOSTICS
    return tuple(items[:_MAX_DIAGNOSTICS]) + (
        {"code": "diagnostics_truncated", "omitted": omitted},
    )


def _table_name(name: str) -> str:
    if not isinstance(name, str) or not _IDENTIFIER.fullmatch(name):
        raise _invalid("artifact table name is not a safe identifier",
                       reason="invalid_artifact_name")
    return name


def _sql_literal(value: str) -> str:
    return value.replace("'", "''")


def _scope_text(scope: Any) -> str | None:
    if scope is None:
        return None
    if isinstance(scope, str):
        return scope
    return canonical_json(scope)


def _node_sort_key(node: RawNode) -> tuple[str, int, int, str]:
    node_id = node.node_id
    if node_id.isdigit():
        return node.path, 0, int(node_id), node_id
    return node.path, 1, 0, node_id


def _artifact_rows(nodes: tuple[RawNode, ...]) -> list[tuple]:
    rows: list[tuple] = []
    seen: set[tuple[str, str]] = set()
    for node in sorted(nodes, key=_node_sort_key):
        key = (node.path, node.node_id)
        if key in seen:
            raise _invalid(
                "duplicate raw node id within a file",
                reason="duplicate_node_id",
            )
        seen.add(key)
        try:
            scope = _scope_text(node.scope)
        except CanonicalError:
            raise _invalid(
                "raw node scope is not canonical JSON",
                reason="scope_unserializable",
            ) from None
        rows.append(
            (
                node.analysis_run_id,
                node.path,
                node.blob_sha256,
                node.node_id,
                node.parent_id,
                node.type,
                node.semantic_type,
                node.name,
                node.qualified_name,
                scope,
                node.start_line,
                node.end_line,
                node.start_column,
                node.end_column,
                node.start_byte,
                node.end_byte,
                node.depth,
                node.sibling_index,
            )
        )
    return rows


def _rows_sha256(rows: Sequence[tuple]) -> str:
    digest = hashlib.sha256()
    for row in rows:
        digest.update(canonical_json(list(row)).encode("utf-8"))
    return digest.hexdigest()


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()
