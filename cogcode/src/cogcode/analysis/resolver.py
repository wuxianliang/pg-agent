"""Import and call resolution (blueprint §8.3).

The resolver is deliberately conservative.  It has two phases:

1. build a ``module -> paths`` index from the analysed snapshot and parse every
   ``import``/``from ... import ...`` statement, including aliases, relative
   imports, wildcard imports and imports nested in ``if``/``try``/``match``;
2. emit one ``NormalizedEdge`` for every call site.  A call is ``resolved``
   only when there is exactly one static candidate and the binding is
   unambiguous; several candidates become ``inferred``; everything else is
   ``unresolved``.

Method calls are intentionally narrow: only ``self.name`` inside a method of
the same class is resolved.  ``obj.name`` is not guessed from a local
assignment or from construction sites, and inherited methods are not followed.
Attribute chains are resolved only when their root is an imported *module*.
This keeps dynamic dispatch, re-exported names and decorator replacement out of
the "resolved" bucket.

Wildcard and conditional imports are recorded on their :class:`ImportBinding`
(``wildcard``/``conditional``) and reported by :func:`import_diagnostics`.
Conditional bindings never produce a ``resolved`` edge; calls that depend on
them are ``unresolved`` with reason ``conditional_import``.
"""
from __future__ import annotations

import ast
import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from ..domain.errors import CogcodeError, ErrorCode
from ..domain.ids import node_key
from ..skeleton.signature import parse_python
from .cpython_extract import (
    CPythonExtractor,
    FileExtraction,
    absolute_offsets,
    line_starts,
    module_key_for_path,
)
from .model import Confidence, Definition, NormalizedEdge

__all__ = [
    "ModuleIndex",
    "ImportBinding",
    "CallCandidate",
    "CallSite",
    "module_path_index",
    "collect_imports",
    "import_diagnostics",
    "build_call_sites",
    "resolve_call",
    "resolve_file",
]

_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_DYNAMIC_NAMES = frozenset({
    "getattr", "setattr", "delattr", "eval", "exec", "compile",
    "__import__", "globals", "locals", "vars",
})


# ---------------------------------------------------------------------------
# Module index
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ModuleIndex:
    """Dotted-module index built from the snapshot's path -> source map.

    ``modules`` maps a module key to every path with that key (sorted).  A
    duplicate key is retained rather than dropped; resolution treats it as
    ambiguous.  ``packages`` includes both explicit ``__init__.py`` packages
    and namespace-package prefixes inferred from deeper module keys.
    """

    files: Mapping[str, str]
    modules: Mapping[str, list[str]]
    packages: frozenset[str]
    path_modules: Mapping[str, str] = field(default_factory=dict)
    _definitions: dict[str, tuple[Definition, ...]] = field(
        default_factory=dict, compare=False, repr=False)
    _imports: dict[str, tuple["ImportBinding", ...]] = field(
        default_factory=dict, compare=False, repr=False)

    def paths_for(self, module: str) -> tuple[str, ...]:
        return tuple(self.modules.get(module, ()))

    def path_for(self, module: str) -> str | None:
        paths = self.modules.get(module, ())
        return paths[0] if paths else None

    def module_for_path(self, path: str) -> str | None:
        return self.path_modules.get(path)

    def source_for(self, path: str) -> str | None:
        return self.files.get(path)

    def has_module(self, module: str) -> bool:
        return module in self.modules

    def is_package(self, module: str) -> bool:
        if module in self.packages:
            return True
        if module == "":
            return "" in self.modules
        return any(name.startswith(module + ".") for name in self.modules)

    def definitions_for(self, module: str) -> tuple[Definition, ...]:
        """Parse (once) every path for ``module`` and concatenate definitions."""
        cached = self._definitions.get(module)
        if cached is not None:
            return cached
        result: list[Definition] = []
        for path in self.modules.get(module, ()):
            source = self.files.get(path)
            if source is None:
                continue
            extraction = CPythonExtractor().extract(
                module, path, _blob_sha256(source), source)
            result.extend(extraction.definitions)
        self._definitions[module] = tuple(result)
        return tuple(result)

    def imports_for(self, path: str) -> tuple["ImportBinding", ...]:
        cached = self._imports.get(path)
        if cached is not None:
            return cached
        module = self.module_for_path(path)
        source = self.files.get(path)
        if module is None or source is None:
            self._imports[path] = ()
            return ()
        result = collect_imports(module, path, source, self)
        self._imports[path] = result
        return result

    @property
    def module_keys(self) -> tuple[str, ...]:
        return tuple(sorted(self.modules))


def _blob_sha256(source: str) -> str:
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def _normalize_sources(files: Mapping[str, str]) -> dict[str, str]:
    normalized: dict[str, str] = {}
    for path, source in files.items():
        if not isinstance(path, str):
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               "file path must be a string", path=str(path))
        if isinstance(source, str):
            normalized[path] = source
        elif isinstance(source, (bytes, bytearray)):
            try:
                normalized[path] = bytes(source).decode("utf-8")
            except UnicodeDecodeError:
                raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                                   "source is not valid UTF-8",
                                   path=path) from None
        else:
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               "source must be str or bytes", path=path)
    return normalized


def module_path_index(files: Mapping[str, str]) -> ModuleIndex:
    """Build the dotted-module index for every ``.py`` file in ``files``.

    ``module_key_for_path`` removes ``src/``, keeps the project package and
    maps ``__init__.py`` to its directory.  A directory below a known module
    is a namespace package even without ``__init__.py``.
    """
    normalized = _normalize_sources(files)
    modules: dict[str, list[str]] = {}
    path_modules: dict[str, str] = {}
    packages: set[str] = set()
    for path in sorted(normalized):
        if not path.endswith(".py"):
            continue
        module = module_key_for_path(path)
        modules.setdefault(module, []).append(path)
        path_modules[path] = module
        parts = module.split(".") if module else []
        for length in range(1, len(parts)):
            packages.add(".".join(parts[:length]))
        if path == "__init__.py" or path.endswith("/__init__.py"):
            packages.add(module)
    return ModuleIndex(
        files=normalized,
        modules={module: list(paths) for module, paths in modules.items()},
        packages=frozenset(packages),
        path_modules=path_modules,
    )


def _index_with_source(index: ModuleIndex, module_key: str, path: str,
                       text: str) -> ModuleIndex:
    """Return an index that definitely contains ``path -> text``.

    ``resolve_file`` receives the current source separately from the snapshot
    index.  Resolution must use that exact source (not a stale copy from the
    index) for local definitions, imports and module keys.
    """
    if (index.files.get(path) == text
            and index.module_for_path(path) == module_key
            and path in index.paths_for(module_key)):
        return index
    files = dict(index.files)
    files[path] = text
    modules = {module: list(paths) for module, paths in index.modules.items()}
    for module, paths in list(modules.items()):
        if path in paths:
            paths.remove(path)
            if not paths:
                del modules[module]
    modules.setdefault(module_key, []).append(path)
    modules = {module: sorted(set(paths))
               for module, paths in modules.items()}
    path_modules = dict(index.path_modules)
    path_modules[path] = module_key
    packages = set(index.packages)
    parts = module_key.split(".") if module_key else []
    for length in range(1, len(parts)):
        packages.add(".".join(parts[:length]))
    if path == "__init__.py" or path.endswith("/__init__.py"):
        packages.add(module_key)
    return ModuleIndex(
        files=files,
        modules=modules,
        packages=frozenset(packages),
        path_modules=path_modules,
    )


# ---------------------------------------------------------------------------
# Imports
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ImportBinding:
    """One local name introduced by an import statement.

    ``target_module`` is the module named by the import (for ``from m import
    a`` it is ``m``; for ``import pkg.mod`` it is ``pkg.mod``).
    ``bound_module`` is the module object actually bound to ``local_name``
    (``pkg`` for an unaliased ``import pkg.mod``).  ``target_name`` is the
    from-import attribute (``a`` above), or ``None`` for plain imports and
    wildcard imports.
    """

    local_name: str
    target_module: str | None
    target_name: str | None
    bound_module: str | None
    level: int
    wildcard: bool
    conditional: bool
    path: str
    scope_key: str
    scope_kind: str
    scope_qualname: str
    start_byte: int
    end_byte: int
    lineno: int
    target_paths: tuple[str, ...] = ()
    ambiguous: bool = False
    reason: str | None = None

    @property
    def qualified_name(self) -> str | None:
        if self.target_module is None:
            return None
        if self.target_name is None:
            return self.target_module
        return f"{self.target_module}.{self.target_name}"


def _resolve_relative(module_key: str, is_package: bool, level: int,
                      raw_module: str | None) -> str | None:
    """Mirror ``importlib.util.resolve_name`` for a source-level import."""
    if level == 0:
        return raw_module
    package = module_key if is_package else module_key.rpartition(".")[0]
    if not package:
        return None
    bits = package.rsplit(".", level - 1)
    if len(bits) < level:
        return None
    base = bits[0]
    return f"{base}.{raw_module}" if raw_module else base


class _ScopeEntry:
    __slots__ = ("key", "kind", "qualname")

    def __init__(self, key: str, kind: str, qualname: str) -> None:
        self.key = key
        self.kind = kind
        self.qualname = qualname


class _ImportCollector(ast.NodeVisitor):
    def __init__(self, module_key: str, path: str, raw: bytes,
                 starts: tuple[int, ...], index: ModuleIndex,
                 definitions: tuple[Definition, ...]) -> None:
        self._module_key = module_key
        self._path = path
        self._raw = raw
        self._starts = starts
        self._index = index
        self._by_start = {definition.start_byte: definition
                          for definition in definitions}
        self._scope: list[_ScopeEntry] = []
        self._conditional = 0
        self.bindings: list[ImportBinding] = []
        module_definition = next(
            (item for item in definitions if item.kind == "module"), None)
        if module_definition is None:
            self._module_scope = _ScopeEntry(
                f"{module_key}::module", "module", "")
        else:
            self._module_scope = _ScopeEntry(
                module_definition.semantic_key, "module",
                module_definition.qualname)

    # -- scope tracking -------------------------------------------------
    def visit_Module(self, node: ast.Module) -> None:
        self._scope.append(self._module_scope)
        try:
            self.generic_visit(node)
        finally:
            self._scope.pop()

    def _visit_scoped(self, node: ast.ClassDef | ast.FunctionDef
                      | ast.AsyncFunctionDef) -> None:
        start, _ = absolute_offsets(node, self._raw, self._starts,
                                    path=self._path)
        definition = self._by_start.get(start)
        if definition is None:
            # The extractor always emits every definition; a missing map entry
            # means the AST/source pair changed between calls, so fall back to
            # a stable synthetic scope rather than crashing.
            entry = _ScopeEntry(f"{self._module_key}:{start}", "function",
                                getattr(node, "name", ""))
        else:
            entry = _ScopeEntry(definition.semantic_key, definition.kind,
                                definition.qualname)
        self._scope.append(entry)
        try:
            self.generic_visit(node)
        finally:
            self._scope.pop()

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._visit_scoped(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_scoped(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_scoped(node)

    # -- conditional blocks ---------------------------------------------
    def _visit_conditional(self, node: ast.AST) -> None:
        self._conditional += 1
        try:
            self.generic_visit(node)
        finally:
            self._conditional -= 1

    def visit_If(self, node: ast.If) -> None:
        self._visit_conditional(node)

    def visit_Try(self, node: ast.Try) -> None:
        self._visit_conditional(node)

    def visit_TryStar(self, node: ast.AST) -> None:  # Python 3.11+
        self._visit_conditional(node)

    def visit_Match(self, node: ast.AST) -> None:
        self._visit_conditional(node)

    # -- imports --------------------------------------------------------
    def _scope_entry(self) -> _ScopeEntry:
        return self._scope[-1] if self._scope else self._module_scope

    def _record(self, node: ast.AST, *, local_name: str,
                target_module: str | None, target_name: str | None,
                bound_module: str | None, level: int, wildcard: bool,
                reason: str | None) -> None:
        start, end = absolute_offsets(node, self._raw, self._starts,
                                      path=self._path)
        target_paths = (() if target_module is None
                        else self._index.paths_for(target_module))
        if reason is None and target_module is not None:
            if not target_paths:
                reason = "module_not_in_index"
            elif len(target_paths) > 1:
                reason = "ambiguous_module_paths"
        scope = self._scope_entry()
        ambiguous = reason in {"relative_import_beyond_top_level",
                               "ambiguous_module_paths"}
        self.bindings.append(ImportBinding(
            local_name=local_name,
            target_module=target_module,
            target_name=target_name,
            bound_module=bound_module,
            level=level,
            wildcard=wildcard,
            conditional=self._conditional > 0,
            path=self._path,
            scope_key=scope.key,
            scope_kind=scope.kind,
            scope_qualname=scope.qualname,
            start_byte=start,
            end_byte=end,
            lineno=getattr(node, "lineno", 1),
            target_paths=target_paths,
            ambiguous=ambiguous,
            reason=reason,
        ))

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.asname:
                local_name = alias.asname
                bound_module = alias.name
            else:
                local_name = alias.name.split(".")[0]
                bound_module = local_name
            self._record(
                node, local_name=local_name, target_module=alias.name,
                target_name=None, bound_module=bound_module, level=0,
                wildcard=False, reason=None,
            )

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        raw_module = node.module
        if node.level:
            resolved = _resolve_relative(
                self._module_key,
                self._index.is_package(self._module_key),
                node.level, raw_module)
            target_module = resolved
            reason = (None if resolved is not None
                      else "relative_import_beyond_top_level")
        else:
            target_module = raw_module
            reason = None
        for alias in node.names:
            wildcard = alias.name == "*"
            local_name = "*" if wildcard else (alias.asname or alias.name)
            self._record(
                node, local_name=local_name, target_module=target_module,
                target_name=None if wildcard else alias.name,
                bound_module=None, level=node.level, wildcard=wildcard,
                reason=reason,
            )


def collect_imports(module_key: str, path: str, source: str | bytes,
                    index: ModuleIndex) -> tuple[ImportBinding, ...]:
    """Parse one file's imports into deterministic, source-ordered bindings."""
    if isinstance(source, str):
        text = source
        raw = source.encode("utf-8")
    elif isinstance(source, (bytes, bytearray)):
        raw = bytes(source)
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               "source is not valid UTF-8", path=path) from None
    else:
        raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                           "source must be str or bytes", path=path)
    tree = parse_python(text, filename=path)
    definitions = CPythonExtractor().extract(
        module_key, path, _blob_sha256(text), text).definitions
    collector = _ImportCollector(module_key, path, raw,
                                 line_starts(raw), index, definitions)
    collector.visit(tree)
    collector.bindings.sort(key=lambda binding: (
        binding.start_byte, binding.end_byte))
    return tuple(collector.bindings)


def import_diagnostics(bindings: Iterable[ImportBinding]
                       ) -> tuple[dict[str, Any], ...]:
    """Return diagnostics for wildcard, conditional and unresolved imports."""
    diagnostics: list[dict[str, Any]] = []
    for binding in bindings:
        if binding.wildcard:
            diagnostics.append({
                "kind": "wildcard_import",
                "severity": "warning",
                "path": binding.path,
                "lineno": binding.lineno,
                "target_module": binding.target_module,
                "conditional": binding.conditional,
            })
        if binding.conditional:
            diagnostics.append({
                "kind": "conditional_import",
                "severity": "info",
                "path": binding.path,
                "lineno": binding.lineno,
                "local_name": binding.local_name,
                "target_module": binding.target_module,
            })
        if binding.reason is not None:
            diagnostics.append({
                "kind": "unresolved_import",
                "severity": "warning",
                "path": binding.path,
                "lineno": binding.lineno,
                "local_name": binding.local_name,
                "target_module": binding.target_module,
                "reason": binding.reason,
                "ambiguous": binding.ambiguous,
            })
    return tuple(diagnostics)


# ---------------------------------------------------------------------------
# Call sites
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class CallCandidate:
    semantic_key: str
    path: str
    kind: str
    qualname: str
    start_byte: int
    end_byte: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "semantic_key": self.semantic_key,
            "path": self.path,
            "kind": self.kind,
            "qualname": self.qualname,
            "start_byte": self.start_byte,
            "end_byte": self.end_byte,
        }


@dataclass(frozen=True)
class CallSite:
    analysis_run_id: str
    snapshot_id: str
    module_key: str
    path: str
    blob_sha256: str
    start_byte: int
    end_byte: int
    start_line: int
    end_line: int
    raw_callee: str
    callee_kind: str                 # "name" | "attribute" | "dynamic"
    callee_parts: tuple[str, ...]
    source_semantic_key: str | None
    source_qualname: str
    source_kind: str                 # "module" | "class" | "function" | "method"
    class_qualname: str | None
    scope_keys: tuple[str, ...]      # outermost -> innermost
    scope_kinds: tuple[str, ...]
    scope_qualnames: tuple[str, ...]


def _callee_parts(func: ast.AST) -> tuple[str, ...] | None:
    parts: list[str] = []
    node: ast.AST = func
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return tuple(reversed(parts))
    return None


def _containing(definitions: tuple[Definition, ...],
                start: int, end: int) -> list[Definition]:
    return [definition for definition in definitions
            if definition.start_byte <= start and end <= definition.end_byte]


def _scope_for(definitions: tuple[Definition, ...],
               start: int, end: int) -> tuple[Definition | None,
                                              tuple[Definition, ...]]:
    containing = _containing(definitions, start, end)
    if not containing:
        module = next((item for item in definitions
                       if item.kind == "module"), None)
        return module, (() if module is None else (module,))
    innermost = min(containing, key=lambda item: (
        item.end_byte - item.start_byte, -item.start_byte))
    outermost_first = sorted(
        containing, key=lambda item: (-(item.end_byte - item.start_byte),
                                      item.start_byte))
    return innermost, tuple(outermost_first)


def _build_callsites(module_key: str, path: str, blob_sha256: str,
                     raw: bytes, tree: ast.Module,
                     extraction: FileExtraction, analysis_run_id: str,
                     snapshot_id: str) -> tuple[CallSite, ...]:
    starts = line_starts(raw)
    definitions = extraction.definitions
    callsites: list[CallSite] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        start, end = absolute_offsets(node, raw, starts, path=path)
        func = node.func
        parts = _callee_parts(func)
        if isinstance(func, ast.Name):
            callee_kind = "name"
        elif isinstance(func, ast.Attribute) and parts is not None:
            callee_kind = "attribute"
        else:
            callee_kind = "dynamic"
            parts = ()
        raw_start, raw_end = absolute_offsets(func, raw, starts, path=path)
        raw_callee = raw[raw_start:raw_end].decode("utf-8")
        source, chain = _scope_for(definitions, start, end)
        source = source or (definitions[0] if definitions else None)
        class_qualname = None
        if source is not None and source.kind == "method":
            class_qualname = source.qualname.rpartition(".")[0]
        callsites.append(CallSite(
            analysis_run_id=analysis_run_id,
            snapshot_id=snapshot_id,
            module_key=module_key,
            path=path,
            blob_sha256=blob_sha256,
            start_byte=start,
            end_byte=end,
            start_line=node.lineno,
            end_line=node.end_lineno or node.lineno,
            raw_callee=raw_callee,
            callee_kind=callee_kind,
            callee_parts=parts,
            source_semantic_key=source.semantic_key if source else None,
            source_qualname=source.qualname if source else "",
            source_kind=source.kind if source else "module",
            class_qualname=class_qualname,
            scope_keys=tuple(item.semantic_key for item in chain),
            scope_kinds=tuple(item.kind for item in chain),
            scope_qualnames=tuple(item.qualname for item in chain),
        ))
    callsites.sort(key=lambda site: (site.start_byte, site.end_byte))
    return tuple(callsites)


def build_call_sites(module_key: str, path: str, blob_sha256: str,
                     source: str | bytes, index: ModuleIndex,
                     analysis_run_id: str, snapshot_id: str
                     ) -> tuple[CallSite, ...]:
    """Parse ``source`` and return its call sites in source order."""
    if isinstance(source, str):
        text = source
        raw = source.encode("utf-8")
    elif isinstance(source, (bytes, bytearray)):
        raw = bytes(source)
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               "source is not valid UTF-8", path=path) from None
    else:
        raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                           "source must be str or bytes", path=path)
    tree = parse_python(text, filename=path)
    extraction = CPythonExtractor().extract(module_key, path, blob_sha256, text)
    return _build_callsites(module_key, path, blob_sha256, raw, tree,
                            extraction, analysis_run_id, snapshot_id)


# ---------------------------------------------------------------------------
# Resolution
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class _Resolution:
    confidence: Confidence
    target: str | None
    candidates: tuple[CallCandidate, ...]
    reason: str | None
    detail: dict[str, Any]


def _candidate(definition: Definition) -> CallCandidate:
    return CallCandidate(
        semantic_key=definition.semantic_key,
        path=definition.path,
        kind=definition.kind,
        qualname=definition.qualname,
        start_byte=definition.start_byte,
        end_byte=definition.end_byte,
    )


def _dedupe(candidates: Iterable[CallCandidate]) -> tuple[CallCandidate, ...]:
    seen: set[tuple[str, str, int]] = set()
    result: list[CallCandidate] = []
    for candidate in candidates:
        key = (candidate.semantic_key, candidate.path, candidate.start_byte)
        if key in seen:
            continue
        seen.add(key)
        result.append(candidate)
    result.sort(key=lambda item: (item.semantic_key, item.path,
                                  item.start_byte))
    return tuple(result)


def _local_candidates(callsite: CallSite, index: ModuleIndex
                      ) -> tuple[CallCandidate, ...]:
    """Definitions of the same file that a bare name can denote."""
    name = callsite.callee_parts[0] if callsite.callee_parts else ""
    if not name:
        return ()
    definitions = index.definitions_for(callsite.module_key)
    ancestors = [item for item, kind in
                 zip(callsite.scope_qualnames, callsite.scope_kinds)
                 if kind in {"function", "method"}]
    result: list[CallCandidate] = []
    for definition in definitions:
        if definition.path != callsite.path or definition.kind == "module":
            continue
        qualname = definition.qualname
        # Module-level function/class visible to the whole module.
        if qualname == name:
            result.append(_candidate(definition))
            continue
        # A definition nested directly in any enclosing function scope.
        for ancestor in ancestors:
            if qualname == f"{ancestor}.<locals>.{name}":
                result.append(_candidate(definition))
                break
        else:
            # Direct recursion of the enclosing function/method.
            if qualname == callsite.source_qualname and \
                    qualname.rpartition(".")[2] == name:
                result.append(_candidate(definition))
    return _dedupe(result)


def _binding_visible(binding: ImportBinding, callsite: CallSite) -> bool:
    if binding.scope_key not in callsite.scope_keys:
        return False
    # Python class namespaces are not closures for methods.  A class-body
    # import is visible while the class body executes, not inside a method.
    if (binding.scope_kind == "class"
            and callsite.source_kind in {"function", "method"}
            and binding.scope_key != callsite.source_semantic_key):
        return False
    return True


def _module_definitions(index: ModuleIndex,
                        module: str) -> tuple[Definition, ...]:
    return index.definitions_for(module)


def _from_import_candidates(binding: ImportBinding, index: ModuleIndex
                            ) -> tuple[CallCandidate, ...]:
    if binding.target_module is None or binding.target_name is None:
        return ()
    result: list[CallCandidate] = []
    for definition in _module_definitions(index, binding.target_module):
        if definition.kind == "module":
            continue
        if definition.qualname != binding.target_name:
            continue
        result.append(_candidate(definition))
    return _dedupe(result)


def _module_attr_candidates(module: str, attr: str, index: ModuleIndex
                            ) -> tuple[CallCandidate, ...]:
    result: list[CallCandidate] = []
    for definition in _module_definitions(index, module):
        if definition.kind == "module":
            continue
        if definition.qualname != attr:
            continue
        result.append(_candidate(definition))
    return _dedupe(result)


def _root_module_for_binding(binding: ImportBinding,
                             index: ModuleIndex) -> str | None:
    if binding.target_name is not None:
        candidate = (f"{binding.target_module}.{binding.target_name}"
                     if binding.target_module else binding.target_name)
        return candidate if index.has_module(candidate) else None
    return binding.bound_module


def _attribute_candidates(callsite: CallSite, index: ModuleIndex
                          ) -> tuple[tuple[CallCandidate, ...],
                                     bool, str | None]:
    parts = callsite.callee_parts
    if len(parts) < 2:
        return (), False, "no_static_target"
    root, attr = parts[0], parts[-1]
    bindings = [binding for binding in index.imports_for(callsite.path)
                if binding.local_name == root
                and _binding_visible(binding, callsite)]
    if not bindings:
        return (), False, "attribute_without_static_type"
    if any(binding.conditional for binding in bindings):
        return (), True, "conditional_import"
    candidates: list[CallCandidate] = []
    ambiguous_binding = False
    found_root = False
    for binding in bindings:
        if binding.ambiguous:
            ambiguous_binding = True
        module = _root_module_for_binding(binding, index)
        if module is None:
            continue
        found_root = True
        failed = False
        for component in parts[1:-1]:
            candidate_module = f"{module}.{component}"
            if index.has_module(candidate_module):
                module = candidate_module
            else:
                failed = True
                break
        if failed:
            continue
        candidates.extend(_module_attr_candidates(module, attr, index))
    if not found_root:
        return (), ambiguous_binding, "attribute_on_non_module"
    return _dedupe(candidates), ambiguous_binding, None


def _self_method_candidates(callsite: CallSite, index: ModuleIndex
                            ) -> tuple[CallCandidate, ...]:
    if callsite.source_kind != "method" or callsite.class_qualname is None:
        return ()
    parts = callsite.callee_parts
    if len(parts) != 2 or parts[0] != "self":
        return ()
    expected = f"{callsite.class_qualname}.{parts[1]}"
    result = [
        _candidate(definition)
        for definition in index.definitions_for(callsite.module_key)
        if definition.path == callsite.path
        and definition.kind == "method"
        and definition.qualname == expected
    ]
    return _dedupe(result)


def _resolve_name(callsite: CallSite, index: ModuleIndex) -> _Resolution:
    name = callsite.callee_parts[0] if callsite.callee_parts else ""
    if name in _DYNAMIC_NAMES:
        reason = "dynamic_getattr" if name == "getattr" else "dynamic_introspection"
        return _Resolution(Confidence.UNRESOLVED, None, (), reason, {})

    local = _local_candidates(callsite, index)
    bindings = [binding for binding in index.imports_for(callsite.path)
                if binding.local_name == name
                and _binding_visible(binding, callsite)]
    wildcard = [binding for binding in index.imports_for(callsite.path)
                if binding.wildcard and _binding_visible(binding, callsite)]

    if any(binding.conditional for binding in bindings):
        return _Resolution(
            Confidence.UNRESOLVED, None, (), "conditional_import",
            {"conditional_bindings": len(bindings),
             "local_candidates": [item.to_dict() for item in local]},
        )
    if not local and wildcard:
        return _Resolution(
            Confidence.UNRESOLVED, None, (), "wildcard_import",
            {"wildcard_modules": [binding.target_module
                                  for binding in wildcard]},
        )

    imported: list[CallCandidate] = []
    ambiguous_binding = False
    for binding in bindings:
        if binding.ambiguous:
            ambiguous_binding = True
        imported.extend(_from_import_candidates(binding, index))
    candidates = _dedupe([*local, *imported])
    if ambiguous_binding:
        return _Resolution(
            Confidence.UNRESOLVED, None, (), "ambiguous_import_target",
            {"candidate_count": len(candidates),
             "candidates": [item.to_dict() for item in candidates]},
        )
    if len(candidates) == 1:
        return _Resolution(Confidence.RESOLVED,
                           candidates[0].semantic_key, (), None,
                           {"candidates": [candidates[0].to_dict()]})
    if candidates:
        return _Resolution(
            Confidence.INFERRED, None, candidates,
            "multiple_static_candidates",
            {"candidates": [item.to_dict() for item in candidates]},
        )
    if bindings:
        reason = next((binding.reason for binding in bindings
                       if binding.reason is not None), "no_static_target")
        return _Resolution(
            Confidence.UNRESOLVED, None, (), reason,
            {"binding_reason": reason},
        )
    return _Resolution(Confidence.UNRESOLVED, None, (), "no_static_target", {})


def _resolve_attribute(callsite: CallSite, index: ModuleIndex) -> _Resolution:
    parts = callsite.callee_parts
    if (len(parts) == 2 and parts[0] == "self"
            and callsite.source_kind == "method"):
        candidates = _self_method_candidates(callsite, index)
        if len(candidates) == 1:
            return _Resolution(
                Confidence.RESOLVED, candidates[0].semantic_key, (), None,
                {"candidates": [candidates[0].to_dict()],
                 "resolution": "self_method"})
        if candidates:
            return _Resolution(
                Confidence.INFERRED, None, candidates,
                "multiple_static_candidates",
                {"candidates": [item.to_dict() for item in candidates],
                 "resolution": "self_method"})
        return _Resolution(
            Confidence.UNRESOLVED, None, (), "no_static_target",
            {"resolution": "self_method"})

    candidates, ambiguous_binding, reason = _attribute_candidates(
        callsite, index)
    if reason is not None:
        return _Resolution(Confidence.UNRESOLVED, None, (), reason, {})
    if ambiguous_binding:
        return _Resolution(
            Confidence.UNRESOLVED, None, (), "ambiguous_import_target",
            {"candidate_count": len(candidates),
             "candidates": [item.to_dict() for item in candidates]})
    if len(candidates) == 1:
        return _Resolution(
            Confidence.RESOLVED, candidates[0].semantic_key, (), None,
            {"candidates": [candidates[0].to_dict()],
             "resolution": "imported_module_attribute"})
    if candidates:
        return _Resolution(
            Confidence.INFERRED, None, candidates,
            "multiple_static_candidates",
            {"candidates": [item.to_dict() for item in candidates],
             "resolution": "imported_module_attribute"})
    return _Resolution(
        Confidence.UNRESOLVED, None, (), "no_static_target",
        {"resolution": "imported_module_attribute"})


def _edge(callsite: CallSite, resolution: _Resolution) -> NormalizedEdge:
    evidence: dict[str, Any] = {
        "path": callsite.path,
        "module": callsite.module_key,
        "blob_sha256": callsite.blob_sha256,
        "start_byte": callsite.start_byte,
        "end_byte": callsite.end_byte,
        "start_line": callsite.start_line,
        "end_line": callsite.end_line,
        "raw_callee": callsite.raw_callee,
        "callee_kind": callsite.callee_kind,
        "callee": ".".join(callsite.callee_parts),
        "source_semantic_key": callsite.source_semantic_key,
        "confidence": resolution.confidence.value,
        "reason": resolution.reason,
    }
    evidence.update(resolution.detail)
    return NormalizedEdge(
        analysis_run_id=callsite.analysis_run_id,
        snapshot_id=callsite.snapshot_id,
        source_semantic_key=callsite.source_semantic_key,
        callsite_node_key=node_key(
            callsite.blob_sha256, "call", callsite.start_byte,
            callsite.end_byte, 0),
        target_semantic_key=resolution.target,
        candidate_keys=tuple(item.semantic_key
                             for item in resolution.candidates),
        confidence=resolution.confidence,
        reason=resolution.reason,
        evidence_json=evidence,
    )


def resolve_call(callsite: CallSite, index: ModuleIndex) -> NormalizedEdge:
    """Resolve one call site into a normalized edge.

    ``dynamic_callee`` (``getattr(...)()``, subscript calls, calls on call
    results), wildcard imports, conditional imports and unresolved module
    targets stay ``unresolved`` with an empty target.  Exactly one candidate
    with an unambiguous binding is ``resolved``; multiple candidates are
    ``inferred`` with their sorted semantic keys.
    """
    if callsite.callee_kind == "dynamic":
        return _edge(callsite, _Resolution(
            Confidence.UNRESOLVED, None, (), "dynamic_callee", {}))
    if callsite.callee_kind == "name":
        resolution = _resolve_name(callsite, index)
    elif callsite.callee_kind == "attribute":
        resolution = _resolve_attribute(callsite, index)
    else:  # defensive: unknown callee kind
        resolution = _Resolution(
            Confidence.UNRESOLVED, None, (), "dynamic_callee", {})
    return _edge(callsite, resolution)


def resolve_file(module_key: str, source: str | bytes, index: ModuleIndex,
                 analysis_run_id: str, snapshot_id: str, *,
                 path: str | None = None,
                 blob_sha256: str | None = None
                 ) -> tuple[NormalizedEdge, ...]:
    """Resolve every call in one file, in source order.

    ``path`` and ``blob_sha256`` normally come from the snapshot manifest.  If
    omitted, the path is looked up by module key (preferring the indexed file
    whose source matches) and the blob hash is computed from the UTF-8 bytes.
    """
    if isinstance(source, str):
        text = source
        raw = source.encode("utf-8")
    elif isinstance(source, (bytes, bytearray)):
        raw = bytes(source)
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               "source is not valid UTF-8", path=module_key) from None
    else:
        raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                           "source must be str or bytes", path=module_key)

    if blob_sha256 is None:
        blob_sha256 = hashlib.sha256(raw).hexdigest()
    elif not _HEX64.fullmatch(blob_sha256):
        raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                           "blob_sha256 must be lowercase sha256 hex",
                           path=module_key,
                           details={"blob_sha256": blob_sha256})
    if path is None:
        paths = index.paths_for(module_key)
        matching = [candidate for candidate in paths
                    if index.files.get(candidate) == text]
        path = (matching[0] if matching
                else (paths[0] if paths
                      else f"{module_key.replace('.', '/')}.py"))
    local_index = _index_with_source(index, module_key, path, text)
    tree = parse_python(text, filename=path)
    extraction = CPythonExtractor().extract(module_key, path, blob_sha256, text)
    callsites = _build_callsites(module_key, path, blob_sha256, raw, tree,
                                 extraction, analysis_run_id, snapshot_id)
    return tuple(resolve_call(site, local_index) for site in callsites)
