"""U-AST: CPython 3.12 definition extraction and raw-tree reconciliation."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from cogcode.analysis.cpython_extract import (  # noqa: E402
    CPythonExtractor, FileExtraction, class_bases, module_key_for_path,
)
from cogcode.analysis.model import ExtractorStatus, FileStatus  # noqa: E402
from cogcode.analysis.reconcile import (  # noqa: E402
    SittingDuckDefinition, reconcile_definitions,
)
from cogcode.domain.errors import CogcodeError, ErrorCode  # noqa: E402
from cogcode.domain.ids import node_key  # noqa: E402
from tests.support.check import (  # noqa: E402
    case, check, equal, main, raises,
)

SOURCE = '''"""module doc"""
from functools import lru_cache


class Base:
    pass


@lru_cache(maxsize=None)
class Outer(Base, Generic[T]):
    """class doc"""

    def method(self, a: int = 1) -> str:
        def inner():
            return 1

        async def ainner():
            return 2

        return ""

    class Inner:
        def deep(self):
            pass


async def afunc(x: bytes) -> None:
    await x


@lru_cache(maxsize=None)
def top():
    pass
'''
PATH = "src/demo/mod.py"
MODULE = "demo.mod"
BLOB = "a" * 64


def extract(source: str | bytes = SOURCE, *, module: str = MODULE,
            path: str = PATH, blob: str = BLOB) -> FileExtraction:
    return CPythonExtractor().extract(module, path, blob, source)


def by_qualname(extraction: FileExtraction) -> dict[str, object]:
    return {definition.qualname: definition
            for definition in extraction.definitions}


def test_inventory() -> None:
    extraction = extract()
    equal(extraction.file.status, FileStatus.PARSED)
    check(extraction.file.parsed)
    equal(extraction.file.raw_nodes, len(extraction.definitions))
    equal(len(extraction.definitions), 10)
    equal(extraction.file.entities, extraction.definitions)

    definitions = by_qualname(extraction)
    equal(definitions[""].kind, "module")
    equal(definitions[""].semantic_key, "demo.mod::module")
    equal(definitions["Base"].kind, "class")
    equal(definitions["Outer"].kind, "class")
    equal(definitions["Outer.method"].kind, "method")
    equal(definitions["Outer.method.<locals>.inner"].kind, "function")
    equal(definitions["Outer.method.<locals>.ainner"].kind, "function")
    equal(definitions["Outer.Inner"].kind, "class")
    equal(definitions["Outer.Inner.deep"].kind, "method")
    equal(definitions["afunc"].kind, "function")
    equal(definitions["top"].kind, "function")

    equal(definitions["Outer.method"].semantic_key,
          "demo.mod:Outer.method:method")
    equal(definitions["Outer.method.<locals>.inner"].semantic_key,
          "demo.mod:Outer.method.<locals>.inner:function")
    equal(definitions["Outer.Inner.deep"].semantic_key,
          "demo.mod:Outer.Inner.deep:method")
    for definition in extraction.definitions:
        equal(definition.extractor_status, ExtractorStatus.UNKNOWN)
        equal(definition.occurrence, 0)
        check(not definition.ambiguous)


def test_signatures_bodies_bases() -> None:
    extraction = extract()
    definitions = by_qualname(extraction)

    check(definitions[""].signature is None)
    check(definitions["Outer"].signature is None)
    check(definitions["Base"].signature is None)

    method = definitions["Outer.method"].signature
    assert method is not None
    equal([param.name for param in method.params], ["self", "a"])
    equal(method.params[1].default, "1")
    equal(method.params[1].annotation, "int")
    equal(method.returns, "str")

    async_sig = definitions["Outer.method.<locals>.ainner"].signature
    assert async_sig is not None
    check(async_sig.async_ is True)
    afunc = definitions["afunc"].signature
    assert afunc is not None
    check(afunc.async_ is True)
    equal(afunc.params[0].annotation, "bytes")

    top = definitions["top"].signature
    assert top is not None
    equal(top.decorators, ("lru_cache(maxsize=None)",))

    equal(class_bases(extraction)["demo.mod:Outer:class"],
          ("Base", "Generic[T]"))
    equal(class_bases(extraction)["demo.mod:Base:class"], ())
    equal(class_bases(extraction)["demo.mod:Outer.Inner:class"], ())
    equal(extraction.bases_for("demo.mod:Outer:class"),
          ("Base", "Generic[T]"))

    check(extraction.body_hash_for("demo.mod:Outer.method:method"))
    check(extraction.body_hash_for("demo.mod:Outer.method:method")
          != extraction.body_hash_for("demo.mod:Outer.Inner.deep:method"))
    check(extraction.body_hash_for("demo.mod:Outer:class") is None)
    check(extraction.body_hash_for("demo.mod::module") is None)
    equal(set(extraction.body_hashes), {
        definition.semantic_key for definition in extraction.definitions
        if definition.kind in {"function", "method"}
    })


def test_byte_offsets_unicode_crlf() -> None:
    source = 'def f():\n    return "é"\n'
    raw = source.encode("utf-8")
    extraction = extract(source)
    function = by_qualname(extraction)["f"]
    equal(raw[function.start_byte:function.end_byte],
          b'def f():\n    return "\xc3\xa9"')
    equal(function.lineno, 1)
    equal(function.start_byte, 0)
    equal(function.end_byte, len(raw) - 1)
    # col_offset/end_col_offset are UTF-8 bytes: the tail after the indented
    # ``return`` is 11 bytes long because ``é`` takes two bytes.
    equal(raw[raw.index(b"return"):function.end_byte],
          b'return "\xc3\xa9"')
    equal(function.end_byte - raw.index(b"return"), 11)

    source = 'name = "é"\ndef f():\n    pass\n'
    raw = source.encode("utf-8")
    function = by_qualname(extract(source))["f"]
    equal(function.start_byte, raw.index(b"def f"))
    equal(raw[function.start_byte:function.end_byte], b"def f():\n    pass")
    equal(function.lineno, 2)

    source = "def f():\r\n    pass\r\n"
    raw = source.encode("utf-8")
    function = by_qualname(extract(source))["f"]
    equal(raw[function.start_byte:function.end_byte],
          b"def f():\r\n    pass")
    equal(function.lineno, 1)


def test_duplicates_occurrence_ambiguity() -> None:
    source = (
        "if FLAG:\n"
        "    def dup():\n"
        "        return 1\n"
        "else:\n"
        "    def dup():\n"
        "        return 2\n"
    )
    extraction = extract(source)
    duplicates = [definition for definition in extraction.definitions
                  if definition.qualname == "dup"]
    equal([definition.occurrence for definition in duplicates], [0, 1])
    equal([definition.semantic_key for definition in duplicates], [
        "demo.mod:dup:function:0",
        "demo.mod:dup:function:1",
    ])
    check(all(definition.ambiguous for definition in duplicates))
    module = extraction.definitions[0]
    equal(module.semantic_key, "demo.mod::module")
    equal(module.occurrence, 0)
    check(not module.ambiguous)
    # Evidence follows the final keys, including the occurrence suffix.
    evidence = {row["semantic_key"] for row in extraction.evidence}
    check("demo.mod:dup:function:0" in evidence)
    check("demo.mod:dup:function:1" in evidence)


def test_syntax_error_and_empty() -> None:
    bad = extract("def f(:\n")
    equal(bad.file.status, FileStatus.SYNTAX_ERROR)
    check(not bad.file.parsed)
    equal(bad.file.raw_nodes, 0)
    equal(bad.definitions, ())
    equal(bad.evidence, ())
    equal(len(bad.file.diagnostics), 1)
    equal(bad.file.diagnostics[0]["kind"], "syntax_error")
    check(bad.file.diagnostics[0]["lineno"] is not None)

    for source in ("", "   \n\t\r\n"):
        empty = extract(source)
        equal(empty.file.status, FileStatus.EMPTY)
        equal(empty.file.raw_nodes, 0)
        equal(empty.definitions, ())
        equal(empty.evidence, ())
        equal(empty.file.diagnostics, ())

    comment_only = extract("# only a comment\n")
    equal(comment_only.file.status, FileStatus.PARSED)
    equal(len(comment_only.definitions), 1)
    equal(comment_only.definitions[0].kind, "module")

    exc = raises(CogcodeError,
                 lambda: extract(b"def f():\n    return '\xff'\n"),
                 "invalid utf-8")
    equal(exc.code, ErrorCode.INVALID_CANDIDATE)


def test_never_executes_source() -> None:
    source = (
        "raise SystemExit(9)\n"
        "import os\n"
        "os._exit(7)\n"
        "def still_parsed():\n"
        "    raise RuntimeError('never run')\n"
    )
    extraction = extract(source)
    equal(extraction.file.status, FileStatus.PARSED)
    equal(by_qualname(extraction)["still_parsed"].kind, "function")


def test_determinism_and_evidence() -> None:
    left = extract()
    right = extract()
    from_bytes = extract(SOURCE.encode("utf-8"))
    equal(left.file, right.file)
    equal(left.definitions, right.definitions)
    equal(left.evidence, right.evidence)
    equal(left.body_hashes, right.body_hashes)
    equal(left.class_bases, right.class_bases)
    equal(left.definitions, from_bytes.definitions)
    equal(left.evidence, from_bytes.evidence)
    equal(from_bytes.file.blob_sha256, BLOB)

    raw = SOURCE.encode("utf-8")
    equal([row["start_byte"] for row in left.evidence],
          [definition.start_byte for definition in left.definitions])
    for row in left.evidence:
        equal(row["node_key"], node_key(
            BLOB, row["raw_type"], row["start_byte"], row["end_byte"],
            row["sibling_index"]))
        equal(row["path"], PATH)
        equal(row["blob_sha256"], BLOB)

    definitions = by_qualname(left)
    row_by_key = {row["semantic_key"]: row for row in left.evidence}
    module_row = row_by_key["demo.mod::module"]
    equal(module_row["raw_type"], "Module")
    equal(module_row["depth"], 0)
    equal(module_row["sibling_index"], 0)
    check(module_row["parent_semantic_key"] is None)
    outer_row = row_by_key["demo.mod:Outer:class"]
    equal(outer_row["parent_semantic_key"], "demo.mod::module")
    equal(outer_row["depth"], 1)
    method_row = row_by_key["demo.mod:Outer.method:method"]
    equal(method_row["parent_semantic_key"], "demo.mod:Outer:class")
    equal(method_row["depth"], 2)
    nested_row = row_by_key[
        "demo.mod:Outer.method.<locals>.inner:function"]
    equal(nested_row["parent_semantic_key"],
          "demo.mod:Outer.method:method")
    equal(nested_row["depth"], 3)
    inner_row = row_by_key["demo.mod:Outer.Inner:class"]
    equal(inner_row["sibling_index"], 1, "method is sibling 0")
    equal(definitions["Outer"].start_byte,
          raw.index(b"class Outer"))
    equal(definitions["Outer"].end_byte > definitions["Outer"].start_byte,
          True)


def test_module_key_for_path() -> None:
    equal(module_key_for_path("src/cogcode/analysis/model.py"),
          "cogcode.analysis.model")
    equal(module_key_for_path("src/pkg/mod.py"), "pkg.mod")
    equal(module_key_for_path("src/pkg/__init__.py"), "pkg")
    equal(module_key_for_path("pkg/__init__.py"), "pkg")
    equal(module_key_for_path("__init__.py"), "")
    equal(module_key_for_path("script.py"), "script")
    equal(module_key_for_path("tests/unit/test_x.py"),
          "tests.unit.test_x")
    equal(module_key_for_path("src/tests/test_x.py"), "tests.test_x")
    for bad in ("/abs/x.py", "../x.py", "a/../b.py", "README.md", ""):
        exc = raises(CogcodeError, lambda bad=bad: module_key_for_path(bad),
                     f"reject {bad!r}")
        equal(exc.code, ErrorCode.INVALID_CANDIDATE)


def _duck_type(kind: str) -> str:
    return {
        "module": "module",
        "class": "class_definition",
        "function": "function_definition",
        "method": "method_definition",
    }[kind]


def test_reconcile() -> None:
    extraction = extract()
    ducks = [
        SittingDuckDefinition(
            type=_duck_type(definition.kind),
            name=definition.qualname.rpartition(".")[2] or None,
            qualified_name=(
                "demo.mod" if definition.kind == "module"
                else "demo.mod." + definition.qualname.replace(
                    ".<locals>", "")),
            start_line=definition.lineno,
            start_byte=definition.start_byte,
            end_byte=definition.end_byte,
        )
        for definition in extraction.definitions
    ]
    result = reconcile_definitions(ducks, extraction.definitions)
    equal(result.cpython_count, len(extraction.definitions))
    equal(result.duck_count, len(ducks))
    equal(result.agreed, len(extraction.definitions))
    equal(result.counts["agreed"], len(extraction.definitions))
    equal(result.diagnostics, ())
    check(not result.has_disagreement)
    for definition in extraction.definitions:
        equal(result.status_for(definition), ExtractorStatus.AGREED)

    # Raw-tree adapters that do not emit a module node must not turn the
    # synthetic CPython module entity into a permanent disagreement.
    no_module_ducks = [duck for duck in ducks if duck.type != "module"]
    synthetic = reconcile_definitions(no_module_ducks, extraction.definitions)
    equal(synthetic.diagnostics, ())
    equal(synthetic.status_for(extraction.definitions[0]),
          ExtractorStatus.AGREED)
    equal(synthetic.agreed, len(extraction.definitions))
    equal(synthetic.cpython_count, len(extraction.definitions))
    equal(synthetic.duck_count, len(no_module_ducks))

    partial = reconcile_definitions(ducks[:-1], extraction.definitions)
    check(partial.has_disagreement)
    equal(partial.status_for(extraction.definitions[-1]),
          ExtractorStatus.CPYTHON_ONLY)
    equal(partial.sitting_duck_only, 0)
    check(any(item["reason"] == "count_mismatch"
              for item in partial.diagnostics))

    # Same position and kind but a different name is a direct conflict.
    conflicted = list(ducks)
    conflicted[1] = SittingDuckDefinition(
        type="class_definition", name="Renamed", qualified_name="Renamed",
        start_line=conflicted[1].start_line,
        start_byte=conflicted[1].start_byte,
        end_byte=conflicted[1].end_byte)
    conflict = reconcile_definitions(conflicted, extraction.definitions)
    equal(conflict.status_for(extraction.definitions[1]),
          ExtractorStatus.DISAGREED)
    equal(conflict.disagreed, 1)

    duplicate_source = (
        "if FLAG:\n"
        "    def dup():\n"
        "        return 1\n"
        "else:\n"
        "    def dup():\n"
        "        return 2\n"
    )
    duplicated = extract(duplicate_source)
    duplicate_ducks = [
        SittingDuckDefinition(
            type="function_definition", name="dup",
            qualified_name="demo.mod.dup",
            start_line=definition.lineno,
            start_byte=definition.start_byte)
        for definition in duplicated.definitions if definition.kind != "module"
    ]
    reconciled = reconcile_definitions(
        [SittingDuckDefinition(type="module", qualified_name="demo.mod",
                               start_line=1, start_byte=0),
         *duplicate_ducks],
        duplicated.definitions)
    equal(reconciled.unknown, 2)
    for definition in duplicated.definitions:
        if definition.kind != "module":
            equal(reconciled.status_for(definition),
                  ExtractorStatus.UNKNOWN)


def main_entry() -> None:
    case("inventory", test_inventory)
    case("signatures_bodies_bases", test_signatures_bodies_bases)
    case("byte_offsets_unicode_crlf", test_byte_offsets_unicode_crlf)
    case("duplicates_occurrence_ambiguity", test_duplicates_occurrence_ambiguity)
    case("syntax_error_and_empty", test_syntax_error_and_empty)
    case("never_executes_source", test_never_executes_source)
    case("determinism_and_evidence", test_determinism_and_evidence)
    case("module_key_for_path", test_module_key_for_path)
    case("reconcile", test_reconcile)
    main("U-AST CPython extraction/reconciliation")


if __name__ == "__main__":
    main_entry()
