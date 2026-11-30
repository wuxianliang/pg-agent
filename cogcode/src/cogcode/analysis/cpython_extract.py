"""CPython 3.12 definition extraction (blueprint §8.1-§8.2).

This module is the deterministic, non-executing half of the dual extractor.  It
parses source text with :func:`cogcode.skeleton.signature.parse_python` and
produces:

* one :class:`cogcode.analysis.model.Definition` per module, class and
  function (methods are functions that are directly lexically inside a class),
* absolute UTF-8 byte spans for every definition,
* one evidence row per definition whose ``node_key`` is stable across runs.

Nothing in this module imports, compiles or executes the analysed source.  The
only consumer of the source is :mod:`ast`.

Qualified names
---------------
Module scope has qualname ``""``.  Nested definitions use CPython's real
``__qualname__`` convention:

``Outer.Inner``
    a class nested in class ``Outer``;
``Outer.method``
    a method directly in class ``Outer``;
``outer.<locals>.inner``
    a function nested directly in function ``outer``.

``<locals>`` is kept because it disambiguates a nested function from a method
of the same name and because it is the runtime ``__qualname__`` of the object.
:mod:`cogcode.analysis.reconcile` strips it when comparing against a raw tree
that only knows the dotted name.

Occurrence and ambiguity
------------------------
The base key is ``module:qualname:kind``.  When a file contains more than one
definition with the same base key, every member of that group gets a 0-based
occurrence suffix **and** ``ambiguous=True``::

    demo.mod::module
    demo.mod:dup:function:0      # occurrence 0, ambiguous
    demo.mod:dup:function:1      # occurrence 1, ambiguous

A singleton keeps the suffix-free base key, occurrence ``0`` and
``ambiguous=False``.  This follows blueprint §8.2: a duplicate occurrence is
never resolved by silently picking one of the definitions.

Bytes and lines
---------------
``ast`` reports ``col_offset``/``end_col_offset`` as UTF-8 byte offsets within
the line (Python 3.8+).  ``line_starts`` therefore indexes the encoded UTF-8
source on ``b"\\n"`` boundaries; CRLF is handled because the ``\\r`` belongs to
the preceding line and is excluded from the end-of-line bounds check.

Module keys
-----------
:func:`module_key_for_path` removes the conventional ``src/`` source root,
keeps the project package name (``src/cogcode/analysis/model.py`` ->
``cogcode.analysis.model``), keeps ``tests/`` as a package prefix
(``tests/unit/test_x.py`` -> ``tests.unit.test_x``) and maps ``__init__.py`` to
the directory package.  The project package name is intentionally retained so
imports such as ``from cogcode.analysis import model`` resolve against the same
index.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from typing import Any, Sequence

from ..domain.errors import CogcodeError, ErrorCode
from ..domain.ids import node_key, semantic_key as make_semantic_key
from ..domain.ids import validate_relative_path
from ..skeleton.signature import (
    Signature,
    body_hash as compute_body_hash,
    canonical_expr,
    normalize_signature,
    parse_python,
)
from .model import Definition, ExtractorStatus, FileAnalysis, FileStatus

__all__ = [
    "ExtractedDefinition",
    "FileExtraction",
    "CPythonExtractor",
    "module_key_for_path",
    "class_bases",
    "line_starts",
    "absolute_offsets",
]

_HEX64 = re.compile(r"^[0-9a-f]{64}$")


# ---------------------------------------------------------------------------
# Path -> module key
# ---------------------------------------------------------------------------
def module_key_for_path(path: str) -> str:
    """Return the dotted module key for a repository-relative ``.py`` path.

    Rules (in order):

    * the path must be a canonical repository-relative POSIX path;
    * one leading ``src/`` source root is removed;
    * ``tests/`` is *not* removed, so tests become the ``tests`` package;
    * ``pkg/__init__.py`` becomes ``pkg`` (the repository-root
      ``__init__.py`` becomes the empty module key);
    * every other ``.py`` file drops its suffix and uses ``.`` separators.

    The project package name is kept.  For example
    ``src/cogcode/analysis/model.py`` becomes ``cogcode.analysis.model``.
    """
    if not isinstance(path, str) or not path:
        raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                           "path must be a non-empty string", path=str(path))
    try:
        validate_relative_path(path)
    except ValueError as exc:
        raise CogcodeError(ErrorCode.INVALID_CANDIDATE, str(exc),
                           path=path) from None
    if not path.endswith(".py"):
        raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                           "module path must end with .py", path=path)
    parts = path.split("/")
    if parts and parts[0] == "src":
        parts = parts[1:]
    if not parts:
        raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                           "path does not name a module", path=path)
    filename = parts[-1]
    if filename == "__init__.py":
        package = parts[:-1]
        return ".".join(package)
    parts[-1] = filename[:-3]
    return ".".join(parts)


# ---------------------------------------------------------------------------
# Byte offsets
# ---------------------------------------------------------------------------
def line_starts(source_bytes: bytes) -> tuple[int, ...]:
    """Return the absolute byte offset of every physical line start."""
    starts = [0]
    for index, byte in enumerate(source_bytes):
        if byte == 0x0A:  # b"\n"
            starts.append(index + 1)
    return tuple(starts)


def _line_content_length(source_bytes: bytes, starts: Sequence[int],
                         lineno: int) -> int:
    begin = starts[lineno - 1]
    next_begin = starts[lineno] if lineno < len(starts) else len(source_bytes)
    end = next_begin
    if end > begin and source_bytes[end - 1] == 0x0A:
        end -= 1
    if end > begin and source_bytes[end - 1] == 0x0D:
        end -= 1
    return end - begin


def absolute_offsets(node: ast.AST, source_bytes: bytes,
                     starts: Sequence[int] | None = None,
                     *, path: str = "<unknown>") -> tuple[int, int]:
    """Convert an AST node's line/column pair to absolute UTF-8 byte offsets.

    ``col_offset`` values are UTF-8 byte offsets, not character offsets, so
    summing ``line_starts`` is sufficient for ASCII and non-ASCII lines alike.
    Raises ``INVALID_CANDIDATE`` when the AST reports a position outside the
    encoded source; that indicates a mismatched source/AST pair.
    """
    if starts is None:
        starts = line_starts(source_bytes)
    lineno = getattr(node, "lineno", None)
    end_lineno = getattr(node, "end_lineno", None)
    col = getattr(node, "col_offset", None)
    end_col = getattr(node, "end_col_offset", None)
    name = type(node).__name__
    if (not isinstance(lineno, int) or not isinstance(end_lineno, int)
            or not isinstance(col, int) or not isinstance(end_col, int)
            or lineno < 1 or end_lineno < 1 or col < 0 or end_col < 0):
        raise CogcodeError(
            ErrorCode.INVALID_CANDIDATE,
            "AST node is missing a usable source position",
            path=path,
            details={"node": name, "lineno": lineno, "end_lineno": end_lineno,
                     "col_offset": col, "end_col_offset": end_col},
        )
    if lineno > len(starts) or end_lineno > len(starts):
        raise CogcodeError(
            ErrorCode.INVALID_CANDIDATE,
            "AST line position outside source",
            path=path,
            details={"node": name, "lineno": lineno,
                     "end_lineno": end_lineno, "lines": len(starts)},
        )
    if col > _line_content_length(source_bytes, starts, lineno):
        raise CogcodeError(
            ErrorCode.INVALID_CANDIDATE,
            "AST column position outside source line",
            path=path,
            details={"node": name, "lineno": lineno, "col_offset": col},
        )
    if end_col > _line_content_length(source_bytes, starts, end_lineno):
        raise CogcodeError(
            ErrorCode.INVALID_CANDIDATE,
            "AST end column position outside source line",
            path=path,
            details={"node": name, "end_lineno": end_lineno,
                     "end_col_offset": end_col},
        )
    start = starts[lineno - 1] + col
    end = starts[end_lineno - 1] + end_col
    if start > end or end > len(source_bytes):
        raise CogcodeError(
            ErrorCode.INVALID_CANDIDATE,
            "AST byte span is inconsistent",
            path=path,
            details={"node": name, "start_byte": start, "end_byte": end,
                     "source_bytes": len(source_bytes)},
        )
    return start, end


# ---------------------------------------------------------------------------
# Extraction result
# ---------------------------------------------------------------------------
#: ``model.Definition`` is the wire shape; the alias documents the extractor
#: vocabulary used by callers that want to distinguish extraction from other
#: producers of ``Definition`` values.
ExtractedDefinition = Definition


@dataclass(frozen=True)
class FileExtraction:
    """A :class:`FileAnalysis` plus extractor-side evidence.

    ``file.entities`` and :attr:`definitions` are the same tuple.  Body hashes
    and class bases are kept beside the definitions because ``model.Definition``
    (the frozen wire model) intentionally has no ``metadata`` field.
    """

    file: FileAnalysis
    definitions: tuple[Definition, ...]
    evidence: tuple[dict[str, Any], ...] = ()
    module_key: str = ""
    body_hashes: dict[str, str | None] = field(default_factory=dict)
    class_bases: dict[str, tuple[str, ...]] = field(default_factory=dict)
    @property
    def evidence_nodes(self) -> tuple[dict[str, Any], ...]:
        """Alias used by the bundle builder and its callers."""
        return self.evidence

    @property
    def entities(self) -> tuple[Definition, ...]:
        """Alias for callers that treat the extraction as its analysis alone."""
        return self.definitions

    @property
    def path(self) -> str:
        return self.file.path

    @property
    def blob_sha256(self) -> str:
        return self.file.blob_sha256

    @property
    def diagnostics(self) -> tuple[dict[str, Any], ...]:
        return self.file.diagnostics

    @property
    def status(self) -> FileStatus:
        return self.file.status

    @property
    def parsed(self) -> bool:
        return self.file.parsed

    @property
    def raw_nodes(self) -> int:
        return self.file.raw_nodes

    @property
    def content(self) -> str | None:
        return self.file.content

    def body_hash_for(self, definition: Definition | str) -> str | None:
        key = definition if isinstance(definition, str) else definition.semantic_key
        return self.body_hashes.get(key)

    def bases_for(self, definition: Definition | str) -> tuple[str, ...]:
        key = definition if isinstance(definition, str) else definition.semantic_key
        return self.class_bases.get(key, ())


def class_bases(extraction: FileExtraction) -> dict[str, tuple[str, ...]]:
    """Return ``semantic_key -> declared base expressions`` for every class.

    The keys are the final (occurrence-aware) semantic keys.  Base expressions
    are canonicalised with :func:`ast.unparse`; ``class C(Base, Generic[T])``
    yields ``("Base", "Generic[T]")``.  Skeleton comparison can use this to
    distinguish a class with no base from a class with an unresolved one.
    """
    return dict(extraction.class_bases)


# ---------------------------------------------------------------------------
# Visitor
# ---------------------------------------------------------------------------
@dataclass
class _Scope:
    kind: str                       # "module" | "class" | "function"
    qualname: str
    draft_index: int
    next_child: int = 0


@dataclass
class _Draft:
    module: str
    qualname: str
    kind: str
    path: str
    start_byte: int
    end_byte: int
    lineno: int
    end_lineno: int
    depth: int
    sibling_index: int
    parent_index: int | None
    raw_type: str
    signature: Signature | None
    function_body_hash: str | None
    bases: tuple[str, ...]


class _DefinitionVisitor(ast.NodeVisitor):
    def __init__(self, module: str, path: str, source_bytes: bytes,
                 starts: Sequence[int]) -> None:
        self._module = module
        self._path = path
        self._source = source_bytes
        self._starts = starts
        self.drafts: list[_Draft] = []
        self._scopes: list[_Scope] = []

    # -- module ---------------------------------------------------------
    def visit_Module(self, node: ast.Module) -> None:
        draft_index = len(self.drafts)
        if self._source.endswith(b"\n"):
            # ``line_starts`` has a phantom start after a trailing newline;
            # the module still ends on the last physical content line.
            end_line = max(1, len(self._starts) - 1)
        else:
            end_line = max(1, len(self._starts))
        self.drafts.append(_Draft(
            module=self._module,
            qualname="",
            kind="module",
            path=self._path,
            start_byte=0,
            end_byte=len(self._source),
            lineno=1,
            end_lineno=end_line,
            depth=0,
            sibling_index=0,
            parent_index=None,
            raw_type="Module",
            signature=None,
            function_body_hash=None,
            bases=(),
        ))
        self._scopes.append(_Scope("module", "", draft_index))
        try:
            for statement in node.body:
                self.visit(statement)
        finally:
            self._scopes.pop()

    # -- classes --------------------------------------------------------
    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._define(node, kind="class", bases=tuple(
            canonical_expr(base) for base in node.bases))
        scope_kind = "class"
        # The declaration is emitted before its children (source pre-order).
        self._scopes.append(_Scope(scope_kind, self.drafts[-1].qualname,
                                   len(self.drafts) - 1))
        try:
            self.generic_visit(node)
        finally:
            self._scopes.pop()

    # -- functions and methods ------------------------------------------
    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        parent = self._scopes[-1]
        kind = "method" if parent.kind == "class" else "function"
        self._define(node, kind=kind, bases=())
        self._scopes.append(_Scope("function", self.drafts[-1].qualname,
                                   len(self.drafts) - 1))
        try:
            self.generic_visit(node)
        finally:
            self._scopes.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node)

    # -- shared ---------------------------------------------------------
    def _define(self, node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef,
                *, kind: str, bases: tuple[str, ...]) -> None:
        parent = self._scopes[-1]
        sibling_index = parent.next_child
        parent.next_child += 1
        if parent.kind == "function":
            qualname = f"{parent.qualname}.<locals>.{node.name}"
        elif parent.kind == "class":
            qualname = f"{parent.qualname}.{node.name}"
        else:
            qualname = node.name
        start, end = absolute_offsets(node, self._source, self._starts,
                                      path=self._path)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            signature = normalize_signature(node)
            function_body_hash = compute_body_hash(node)
        else:
            signature = None
            function_body_hash = None
        self.drafts.append(_Draft(
            module=self._module,
            qualname=qualname,
            kind=kind,
            path=self._path,
            start_byte=start,
            end_byte=end,
            lineno=node.lineno,
            end_lineno=node.end_lineno if node.end_lineno is not None else node.lineno,
            depth=len(self._scopes),
            sibling_index=sibling_index,
            parent_index=parent.draft_index,
            raw_type=type(node).__name__,
            signature=signature,
            function_body_hash=function_body_hash,
            bases=bases,
        ))


# ---------------------------------------------------------------------------
# Public extractor
# ---------------------------------------------------------------------------
class CPythonExtractor:
    """Parse one Python blob and project its definitions and evidence.

    ``extract`` never raises for a syntax error; it returns a
    ``FileExtraction`` whose ``file.status`` is ``SYNTAX_ERROR`` and whose
    diagnostics explain the failure.  Invalid UTF-8 and inconsistent AST
    positions are caller bugs/repair-required inputs and raise
    ``INVALID_CANDIDATE`` instead.
    """

    feature_version = (3, 12)

    def extract(self, module_key: str, path: str,
                blob_sha256: str, source: str | bytes) -> FileExtraction:
        if not isinstance(module_key, str):
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               "module_key must be a string", path=path)
        if not isinstance(path, str) or not path:
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               "path must be a non-empty string", path=str(path))
        if not isinstance(blob_sha256, str) or not _HEX64.fullmatch(blob_sha256):
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               "blob_sha256 must be lowercase sha256 hex",
                               path=path, details={"blob_sha256": blob_sha256})
        try:
            validate_relative_path(path)
        except ValueError as exc:
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE, str(exc),
                               path=path) from None

        text, raw = _decode_source(source, path)

        empty_analysis = FileAnalysis(
            path=path, blob_sha256=blob_sha256, status=FileStatus.EMPTY,
            raw_nodes=0, entities=(), diagnostics=(), content=None,
        )
        if not text.strip():
            return FileExtraction(module_key=module_key, file=empty_analysis,
                                  definitions=(), evidence=())

        try:
            tree = parse_python(text, filename=path)
        except CogcodeError as exc:
            if "lineno" not in exc.details:
                raise
            diagnostic = {
                "kind": "syntax_error",
                "severity": "error",
                "path": path,
                "message": exc.message,
                "lineno": exc.details.get("lineno"),
                "offset": exc.details.get("offset"),
            }
            analysis = FileAnalysis(
                path=path, blob_sha256=blob_sha256,
                status=FileStatus.SYNTAX_ERROR, raw_nodes=0, entities=(),
                diagnostics=(diagnostic,), content=None,
            )
            return FileExtraction(module_key=module_key, file=analysis,
                                  definitions=())

        starts = line_starts(raw)
        visitor = _DefinitionVisitor(module_key, path, raw, starts)
        visitor.visit(tree)
        definitions, body_hashes, bases = _finalize(visitor.drafts)
        raw_nodes = len(definitions)

        evidence: list[dict[str, Any]] = []
        for draft, definition in zip(visitor.drafts, definitions):
            parent_key = (None if draft.parent_index is None
                          else definitions[draft.parent_index].semantic_key)
            evidence.append({
                "path": path,
                "blob_sha256": blob_sha256,
                "module": module_key,
                "semantic_key": definition.semantic_key,
                "kind": definition.kind,
                "raw_type": draft.raw_type,
                "start_byte": definition.start_byte,
                "end_byte": definition.end_byte,
                "start_line": draft.lineno,
                "end_line": draft.end_lineno,
                "depth": draft.depth,
                "sibling_index": draft.sibling_index,
                "parent_semantic_key": parent_key,
                "node_key": node_key(blob_sha256, draft.raw_type,
                                     definition.start_byte,
                                     definition.end_byte,
                                     draft.sibling_index),
            })

        analysis = FileAnalysis(
            path=path, blob_sha256=blob_sha256, status=FileStatus.PARSED,
            raw_nodes=raw_nodes, entities=definitions, diagnostics=(),
            content=None,
        )
        return FileExtraction(
            module_key=module_key, file=analysis, definitions=definitions,
            evidence=tuple(evidence), body_hashes=body_hashes,
            class_bases=bases,
        )


def _decode_source(source: str | bytes, path: str) -> tuple[str, bytes]:
    if isinstance(source, str):
        try:
            return source, source.encode("utf-8")
        except UnicodeEncodeError:
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               "source is not valid UTF-8", path=path) from None
    if isinstance(source, (bytes, bytearray)):
        raw = bytes(source)
        try:
            return raw.decode("utf-8"), raw
        except UnicodeDecodeError:
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               "source is not valid UTF-8", path=path) from None
    raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                       "source must be str or bytes", path=path)


def _finalize(drafts: list[_Draft]
              ) -> tuple[tuple[Definition, ...], dict[str, str | None],
                         dict[str, tuple[str, ...]]]:
    groups: dict[str, list[int]] = {}
    for index, draft in enumerate(drafts):
        base = make_semantic_key(draft.module, draft.qualname, draft.kind)
        groups.setdefault(base, []).append(index)

    keys: list[str] = [""] * len(drafts)
    ambiguous: list[bool] = [False] * len(drafts)
    occurrence: list[int] = [0] * len(drafts)
    for base, indices in groups.items():
        duplicated = len(indices) > 1
        for position, draft_index in enumerate(indices):
            draft = drafts[draft_index]
            if duplicated:
                keys[draft_index] = make_semantic_key(
                    draft.module, draft.qualname, draft.kind, position)
                occurrence[draft_index] = position
                ambiguous[draft_index] = True
            else:
                keys[draft_index] = base
                occurrence[draft_index] = 0
                ambiguous[draft_index] = False

    definitions = [
        Definition(
            semantic_key=keys[index],
            module=draft.module,
            qualname=draft.qualname,
            kind=draft.kind,
            path=draft.path,
            occurrence=occurrence[index],
            ambiguous=ambiguous[index],
            start_byte=draft.start_byte,
            end_byte=draft.end_byte,
            lineno=draft.lineno,
            signature=draft.signature,
            extractor_status=ExtractorStatus.UNKNOWN,
        )
        for index, draft in enumerate(drafts)
    ]
    body_hashes: dict[str, str | None] = {}
    bases: dict[str, tuple[str, ...]] = {}
    for index, draft in enumerate(drafts):
        if draft.function_body_hash is not None:
            body_hashes[keys[index]] = draft.function_body_hash
        if draft.kind == "class":
            bases[keys[index]] = draft.bases
    return tuple(definitions), body_hashes, bases
