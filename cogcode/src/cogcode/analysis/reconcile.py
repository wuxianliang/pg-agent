"""Sitting Duck <-> CPython definition reconciliation (blueprint §8.2).

The two extractors intentionally disagree in vocabulary: Sitting Duck reports
raw tree-sitter-style node types (``class_definition``, ``function_definition``)
while the CPython extractor reports logical kinds (``class``, ``function``,
``method``).  This module matches definition inventories without hiding a
disagreement:

* a unique match is ``AGREED``;
* an unmatched CPython definition is ``CPYTHON_ONLY``;
* an unmatched raw definition is ``SITTING_DUCK_ONLY`` and is reported as a
  diagnostic;
* duplicate definitions (the extractor already marks them ``ambiguous``) and
  multiple raw candidates are ``UNKNOWN``;
* a same-kind, same-position definition whose normalized name conflicts is
  ``DISAGREED``.

Any mismatch adds at least one diagnostic; callers carry the whole
reconciliation into the analysis bundle so a run with a disagreement can never
be advertised as completely unquestioned.

Name normalization
------------------
A qualified name is split on ``.`` (and ``::`` for raw trees that use that
separator), ``<locals>`` markers are removed, and a leading module path is
stripped.  The raw tree may include the full module path while the CPython
definition only carries ``Outer.method``; a suffix comparison after stripping
the known module path covers that.  Comparison is case-sensitive.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from .model import Definition, ExtractorStatus

__all__ = [
    "SittingDuckDefinition",
    "Reconciliation",
    "reconcile_definitions",
    "normalize_kind",
]

#: Raw-tree spellings seen in Sitting Duck / tree-sitter inventories.
_KIND_MAP = {
    "class": "class",
    "class_definition": "class",
    "class_declaration": "class",
    "classdef": "class",
    "function": "function",
    "function_definition": "function",
    "function_declaration": "function",
    "functiondef": "function",
    "asyncfunctiondef": "function",
    "method": "method",
    "method_definition": "method",
    "method_declaration": "method",
    "module": "module",
    "module_definition": "module",
    "module_declaration": "module",
}


def normalize_kind(raw: object) -> str | None:
    """Map a raw node type to ``class``/``function``/``method``/``module``."""
    if not isinstance(raw, str):
        return None
    key = raw.strip().lower()
    if key in _KIND_MAP:
        return _KIND_MAP[key]
    # Tolerate a trailing *_statement_suffix without pretending every unknown
    # raw type is a definition; unknown types stay unmatched and diagnostic.
    return None


@dataclass(frozen=True)
class SittingDuckDefinition:
    """The definition fields the raw-tree adapter can promise.

    All position fields are optional because Sitting Duck parse variants do
    not expose identical schemas (blueprint §8.1); matching falls back from
    ``start_byte`` to ``start_line`` accordingly.
    """

    type: str
    name: str | None = None
    qualified_name: str | None = None
    start_line: int | None = None
    end_line: int | None = None
    start_byte: int | None = None
    end_byte: int | None = None
    parent_id: str | None = None
    depth: int | None = None


@dataclass(frozen=True)
class Reconciliation:
    """Per-definition status plus run-level counts and diagnostics."""

    statuses: dict[tuple[str, int, int], ExtractorStatus] = field(
        default_factory=dict)
    diagnostics: tuple[dict[str, Any], ...] = ()
    cpython_count: int = 0
    duck_count: int = 0
    agreed: int = 0
    cpython_only: int = 0
    sitting_duck_only: int = 0
    disagreed: int = 0
    unknown: int = 0
    duck_only_definitions: tuple[SittingDuckDefinition, ...] = ()

    def status_for(self, definition: Definition) -> ExtractorStatus:
        key = (getattr(definition, "semantic_key", ""),
               getattr(definition, "start_byte", -1),
               getattr(definition, "end_byte", -1))
        return self.statuses.get(key, ExtractorStatus.UNKNOWN)

    @property
    def counts(self) -> dict[str, int]:
        return {
            "cpython": self.cpython_count,
            "sitting_duck": self.duck_count,
            "agreed": self.agreed,
            "cpython_only": self.cpython_only,
            "sitting_duck_only": self.sitting_duck_only,
            "disagreed": self.disagreed,
            "unknown": self.unknown,
        }

    @property
    def has_disagreement(self) -> bool:
        return bool(self.diagnostics)


def _qname_parts(value: str | None) -> tuple[str, ...]:
    if not value:
        return ()
    text = value.replace("::", ".")
    return tuple(part for part in text.split(".")
                 if part and part != "<locals>")


def _strip_module_prefix(parts: tuple[str, ...], module_parts: tuple[str, ...],
                         *, allow_full: bool = False) -> tuple[str, ...]:
    if not parts or not module_parts:
        return parts
    maximum = min(len(parts), len(module_parts))
    if not allow_full:
        maximum = min(maximum, len(parts) - 1)
    for length in range(maximum, 0, -1):
        if parts[:length] == module_parts[-length:]:
            return parts[length:]
    return parts


def _names_match(duck_name: str | None, cpython_qualname: str,
                 module: str) -> bool:
    duck = _qname_parts(duck_name)
    own = _qname_parts(cpython_qualname)
    module_parts = _qname_parts(module)
    # A module definition may consume the entire module path; a class or
    # function must retain at least its own name.
    duck = _strip_module_prefix(duck, module_parts, allow_full=not own)
    if not own:
        # Module definition: the raw tree may name it after the module path.
        if not duck:
            return True
        return (tuple(module_parts[-len(duck):]) == duck
                if len(duck) <= len(module_parts) else False)
    if not duck:
        return False
    if duck == own:
        return True
    # The raw tree may keep a module prefix that is not exactly the known
    # module (or the CPython qualname may be more specific than the raw one).
    if len(duck) > len(own) and duck[-len(own):] == own:
        return True
    if len(own) > len(duck) and own[-len(duck):] == duck:
        return True
    return False


def _positions_match(duck: SittingDuckDefinition,
                     cpython: Definition) -> bool:
    if duck.start_byte is not None and cpython.start_byte is not None:
        return duck.start_byte == cpython.start_byte
    if duck.start_line is not None and cpython.lineno is not None:
        return duck.start_line == cpython.lineno
    # No comparable position: do not manufacture a match.
    return False


def _definition_key(definition: Definition) -> tuple[str, int, int]:
    return (definition.semantic_key, definition.start_byte, definition.end_byte)


def _diagnostic(reason: str, **fields: Any) -> dict[str, Any]:
    result: dict[str, Any] = {
        "kind": "extractor_disagreement",
        "reason": reason,
    }
    result.update(fields)
    return result


def reconcile_definitions(
        duck_defs: Iterable[SittingDuckDefinition],
        cpython_defs: Iterable[Definition]) -> Reconciliation:
    """Match two definition inventories and report every mismatch.

    Module definitions are synthetic: both extractors know a file is a module
    from its path, so some raw-tree adapters do not emit a module node.  When
    the raw inventory contains no module definitions, the CPython module entity
    is marked ``AGREED`` and excluded from the count comparison instead of
    producing a permanent false disagreement.  If the raw tree does include
    module nodes, they participate in matching like any other definition.
    """
    raw_ducks = list(duck_defs)
    raw_own = list(cpython_defs)
    duck_modules = [duck for duck in raw_ducks
                    if normalize_kind(duck.type) == "module"]
    module_is_synthetic = not duck_modules
    if module_is_synthetic:
        own = [definition for definition in raw_own
               if normalize_kind(definition.kind) != "module"]
        ducks = raw_ducks
    else:
        own = raw_own
        ducks = raw_ducks

    diagnostics: list[dict[str, Any]] = []
    statuses: dict[tuple[str, int, int], ExtractorStatus] = {}
    used: set[int] = set()

    agreed = cpython_only = duck_only = disagreed = unknown = 0
    if module_is_synthetic:
        for definition in raw_own:
            if normalize_kind(definition.kind) == "module":
                statuses[_definition_key(definition)] = ExtractorStatus.AGREED
                agreed += 1

    base_counts: dict[tuple[str, str, str], int] = {}
    for definition in own:
        base = (definition.module, definition.qualname, definition.kind)
        base_counts[base] = base_counts.get(base, 0) + 1

    for definition in own:
        key = _definition_key(definition)
        kind = normalize_kind(definition.kind)
        base = (definition.module, definition.qualname, definition.kind)
        duplicate_base = base_counts.get(base, 0) > 1
        if kind is None:
            statuses[key] = ExtractorStatus.UNKNOWN
            unknown += 1
            diagnostics.append(_diagnostic(
                "unsupported_cpython_kind",
                semantic_key=definition.semantic_key,
                definition_kind=definition.kind,
            ))
            continue
        candidates = [
            (index, duck) for index, duck in enumerate(ducks)
            if index not in used
            and normalize_kind(duck.type) == kind
            and _positions_match(duck, definition)
            and _names_match(duck.qualified_name or duck.name,
                             definition.qualname, definition.module)
        ]
        if definition.ambiguous or duplicate_base:
            # Duplicate occurrence groups are structurally unknown even when
            # one raw node happens to coincide with each occurrence.
            if len(candidates) == 1:
                used.add(candidates[0][0])
            else:
                used.update(index for index, _ in candidates)
            statuses[key] = ExtractorStatus.UNKNOWN
            unknown += 1
            diagnostics.append(_diagnostic(
                "ambiguous_duplicate",
                semantic_key=definition.semantic_key,
                occurrence=definition.occurrence,
                candidate_count=len(candidates),
            ))
            continue
        if len(candidates) == 1:
            used.add(candidates[0][0])
            statuses[key] = ExtractorStatus.AGREED
            agreed += 1
            continue
        if len(candidates) > 1:
            used.update(index for index, _ in candidates)
            statuses[key] = ExtractorStatus.UNKNOWN
            unknown += 1
            diagnostics.append(_diagnostic(
                "ambiguous_match",
                semantic_key=definition.semantic_key,
                candidate_count=len(candidates),
                candidates=[
                    {"type": duck.type,
                     "qualified_name": duck.qualified_name,
                     "start_line": duck.start_line,
                     "start_byte": duck.start_byte}
                    for _, duck in candidates
                ],
            ))
            continue

        # No name match.  A same-kind node at the same position with a
        # different name is a direct conflict, not merely a missing node.
        conflicts = [
            (index, duck) for index, duck in enumerate(ducks)
            if index not in used
            and normalize_kind(duck.type) == kind
            and _positions_match(duck, definition)
        ]
        if conflicts:
            used.update(index for index, _ in conflicts)
            statuses[key] = ExtractorStatus.DISAGREED
            disagreed += 1
            diagnostics.append(_diagnostic(
                "name_mismatch",
                semantic_key=definition.semantic_key,
                qualified_name=definition.qualname,
                sitting_duck_names=[
                    duck.qualified_name or duck.name for _, duck in conflicts
                ],
            ))
        else:
            statuses[key] = ExtractorStatus.CPYTHON_ONLY
            cpython_only += 1
            diagnostics.append(_diagnostic(
                "cpython_only",
                semantic_key=definition.semantic_key,
                path=definition.path,
                definition_kind=definition.kind,
            ))

    duck_only_defs: list[SittingDuckDefinition] = []
    for index, duck in enumerate(ducks):
        if index in used:
            continue
        duck_only_defs.append(duck)
        duck_only += 1
        diagnostics.append(_diagnostic(
            "sitting_duck_only",
            raw_type=duck.type,
            name=duck.name,
            qualified_name=duck.qualified_name,
            start_line=duck.start_line,
            start_byte=duck.start_byte,
        ))

    if len(own) != len(ducks):
        diagnostics.insert(0, _diagnostic(
            "count_mismatch",
            cpython_count=len(own),
            sitting_duck_count=len(ducks),
            raw_cpython_count=len(raw_own),
            raw_sitting_duck_count=len(raw_ducks),
        ))

    return Reconciliation(
        statuses=statuses,
        diagnostics=tuple(diagnostics),
        cpython_count=len(raw_own),
        duck_count=len(raw_ducks),
        agreed=agreed,
        cpython_only=cpython_only,
        sitting_duck_only=duck_only,
        disagreed=disagreed,
        unknown=unknown,
        duck_only_definitions=tuple(duck_only_defs),
    )
