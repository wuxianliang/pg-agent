"""U-RES: module index, import parsing and conservative call resolution."""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from cogcode.analysis.model import Confidence  # noqa: E402
from cogcode.analysis.resolver import (  # noqa: E402
    build_call_sites, collect_imports, import_diagnostics, module_path_index,
    resolve_call, resolve_file,
)
from cogcode.domain.ids import node_key  # noqa: E402
from tests.support.check import (  # noqa: E402
    case, check, equal, main,
)

RUN = "analysis-run"
SNAPSHOT = "snapshot-1"

BASE_FILES = {
    "src/pkg/__init__.py": "class C:\n    pass\n\ndef init_func():\n    pass\n",
    "src/pkg/mod.py": (
        "def f():\n"
        "    return 1\n\n"
        "def g():\n"
        "    return 2\n\n"
        "class C:\n"
        "    def m(self):\n"
        "        return 1\n"
    ),
    "src/pkg/other.py": "def f():\n    return 3\n",
    "src/pkg/sub/__init__.py": "",
    "src/pkg/target.py": "def target():\n    return 4\n",
    "src/ns/p/deep.py": "x = 1\n",
}


def make(source: str, *, module: str = "app", path: str = "src/app.py",
         extra: dict[str, str] | None = None):
    files = dict(BASE_FILES)
    if extra:
        files.update(extra)
    files[path] = source
    index = module_path_index(files)
    edges = resolve_file(module, source, index, RUN, SNAPSHOT)
    bindings = collect_imports(module, path, source, index)
    return index, edges, bindings


def one(edges, raw: str):
    matches = [edge for edge in edges
               if edge.evidence_json["raw_callee"] == raw]
    if len(matches) != 1:
        raise AssertionError(
            f"expected exactly one {raw!r} edge, got {len(matches)}")
    return matches[0]


def test_module_index() -> None:
    files = {
        "src/pkg/__init__.py": "",
        "src/pkg/mod.py": "value = 1\n",
        "pkg/mod.py": "value = 2\n",
        "src/pkg/sub/__init__.py": "",
        "src/pkg/sub/deep.py": "value = 3\n",
        "src/ns/p/deep.py": "value = 4\n",
        "src/app.py": "value = 5\n",
        "tests/unit/test_x.py": "value = 6\n",
        "README.md": "not python\n",
    }
    index = module_path_index(files)
    equal(index.paths_for("pkg"), ("src/pkg/__init__.py",))
    equal(index.paths_for("pkg.mod"),
          ("pkg/mod.py", "src/pkg/mod.py"), "duplicate keys keep both paths")
    equal(index.paths_for("pkg.sub"), ("src/pkg/sub/__init__.py",))
    equal(index.paths_for("pkg.sub.deep"), ("src/pkg/sub/deep.py",))
    equal(index.paths_for("ns.p.deep"), ("src/ns/p/deep.py",))
    equal(index.paths_for("tests.unit.test_x"), ("tests/unit/test_x.py",))
    equal(index.paths_for("README"), ())
    equal(index.module_for_path("src/ns/p/deep.py"), "ns.p.deep")
    check(index.is_package("pkg"))
    check(index.is_package("pkg.sub"))
    check(index.is_package("ns"))
    check(index.is_package("ns.p"), "namespace package without __init__.py")
    check(index.is_package("tests"))
    check(index.is_package("tests.unit"))
    check(not index.is_package("app"))
    equal(index.path_for("pkg"), "src/pkg/__init__.py")
    check("pkg.mod" in index.module_keys)
    equal(index.source_for("src/app.py"), "value = 5\n")
    check(index.source_for("missing.py") is None)


def test_import_variants() -> None:
    source = (
        "import pkg.mod\n"
        "import pkg.mod as pm\n"
        "from pkg import mod\n"
        "from pkg.mod import f, g as gg\n"
        "from . import sibling\n"
        "from ..target import target\n"
        "from ..pkg import (b as c)\n"
        "from pkg import *\n"
        "if FLAG:\n"
        "    from pkg.mod import conditional_name\n"
        "try:\n"
        "    from pkg.mod import risky\n"
        "except ImportError:\n"
        "    pass\n"
    )
    _, _, bindings = make(
        source, module="pkg.sub.app", path="src/pkg/sub/app.py",
        extra={"src/pkg/sub/sibling.py": "value = 1\n"})
    by_local = {binding.local_name: binding for binding in bindings}
    check("pkg" in by_local)
    equal(by_local["pkg"].target_module, "pkg.mod")
    equal(by_local["pkg"].bound_module, "pkg")
    equal(by_local["pm"].target_module, "pkg.mod")
    equal(by_local["pm"].bound_module, "pkg.mod")
    equal(by_local["mod"].target_module, "pkg")
    equal(by_local["mod"].target_name, "mod")
    equal(by_local["f"].target_module, "pkg.mod")
    equal(by_local["f"].target_name, "f")
    equal(by_local["gg"].target_module, "pkg.mod")
    equal(by_local["gg"].target_name, "g")
    equal(by_local["sibling"].target_module, "pkg.sub")
    equal(by_local["sibling"].target_name, "sibling")
    equal(by_local["target"].target_module, "pkg.target")
    equal(by_local["target"].target_name, "target")
    equal(by_local["c"].target_module, "pkg.pkg",
          "Python resolves ..pkg from pkg.sub.app to pkg.pkg")
    equal(by_local["c"].target_name, "b")
    equal(by_local["*"].wildcard, True)
    equal(by_local["conditional_name"].conditional, True)
    equal(by_local["risky"].conditional, True)
    equal(by_local["f"].conditional, False)
    equal(by_local["f"].level, 0)
    equal(by_local["sibling"].level, 1)
    equal(by_local["target"].level, 2)
    equal(by_local["pkg"].target_paths, ("src/pkg/mod.py",))

    diagnostics = import_diagnostics(bindings)
    kinds = [item["kind"] for item in diagnostics]
    check("wildcard_import" in kinds)
    check(kinds.count("conditional_import") == 2)
    check(all(item["path"] == "src/pkg/sub/app.py"
              for item in diagnostics))

    beyond = "from .. import nothing\n"
    _, _, beyond_bindings = make(
        beyond, module="pkg.app", path="src/pkg/app.py")
    equal(beyond_bindings[0].reason, "relative_import_beyond_top_level")
    equal(beyond_bindings[0].target_module, None)
    check(beyond_bindings[0].ambiguous)


def test_unique_resolved_and_node_key() -> None:
    source = (
        "from pkg.mod import f\n\n"
        "def run():\n"
        "    return f()\n"
    )
    index, edges, _ = make(source)
    equal(len(edges), 1)
    edge = edges[0]
    equal(edge.confidence, Confidence.RESOLVED)
    equal(edge.target_semantic_key, "pkg.mod:f:function")
    equal(edge.candidate_keys, ())
    equal(edge.reason, None)
    equal(edge.source_semantic_key, "app:run:function")
    equal(edge.evidence_json["raw_callee"], "f")
    equal(edge.evidence_json["path"], "src/app.py")
    raw = source.encode("utf-8")
    blob = hashlib.sha256(raw).hexdigest()
    start = edge.evidence_json["start_byte"]
    end = edge.evidence_json["end_byte"]
    equal(raw[start:end], b"f()")
    equal(edge.callsite_node_key, node_key(blob, "call", start, end, 0))

    # resolve_call is also usable directly on an extracted call site.
    sites = build_call_sites("app", "src/app.py", blob, source, index,
                             RUN, SNAPSHOT)
    equal(len(sites), 1)
    direct = resolve_call(sites[0], index)
    equal(direct, edge)

    aliased = (
        "from pkg.mod import f as renamed\n\n"
        "def run():\n"
        "    renamed()\n"
    )
    _, alias_edges, _ = make(aliased)
    equal(alias_edges[0].target_semantic_key, "pkg.mod:f:function")
    equal(alias_edges[0].confidence, Confidence.RESOLVED)

    local = "def local():\n    pass\n\ndef run():\n    local()\n"
    _, local_edges, _ = make(local)
    equal(local_edges[0].target_semantic_key, "app:local:function")
    equal(local_edges[0].confidence, Confidence.RESOLVED)

    builtin_source = "print('hello')\n"
    _, builtin_edges, _ = make(builtin_source)
    equal(builtin_edges[0].confidence, Confidence.UNRESOLVED)
    equal(builtin_edges[0].reason, "no_static_target")
    equal(builtin_edges[0].target_semantic_key, None)

    # resolve_file supplies the current source separately; it must not depend
    # on that file already being present in the snapshot index.
    partial = module_path_index({"src/pkg/mod.py": BASE_FILES["src/pkg/mod.py"]})
    edges = resolve_file("app", source, partial, RUN, SNAPSHOT)
    equal(edges[0].target_semantic_key, "pkg.mod:f:function")
    equal(edges[0].confidence, Confidence.RESOLVED)
    equal(edges[0].evidence_json["path"], "app.py")


def test_imported_module_attributes() -> None:
    source = (
        "import pkg.mod as pm\n"
        "import pkg.mod\n"
        "from pkg import mod\n\n"
        "def run():\n"
        "    pm.f()\n"
        "    pkg.mod.f()\n"
        "    mod.f()\n"
    )
    _, edges, _ = make(source)
    equal(len(edges), 3)
    for edge in edges:
        equal(edge.confidence, Confidence.RESOLVED)
        equal(edge.target_semantic_key, "pkg.mod:f:function")
        equal(edge.source_semantic_key, "app:run:function")

    # An attribute on an imported class/function is not resolved; only module
    # objects participate in attribute-chain resolution.
    source = (
        "from pkg import C\n\n"
        "def run():\n"
        "    C.m()\n"
    )
    _, edges, _ = make(source)
    equal(edges[0].confidence, Confidence.UNRESOLVED)
    equal(edges[0].reason, "attribute_on_non_module")
    equal(edges[0].target_semantic_key, None)


def test_multiple_candidates_inferred() -> None:
    source = (
        "from pkg.mod import f\n"
        "from pkg.other import f\n\n"
        "def run():\n"
        "    f()\n"
    )
    _, edges, _ = make(source)
    equal(len(edges), 1)
    edge = edges[0]
    equal(edge.confidence, Confidence.INFERRED)
    equal(edge.reason, "multiple_static_candidates")
    equal(edge.target_semantic_key, None)
    equal(edge.candidate_keys,
          ("pkg.mod:f:function", "pkg.other:f:function"))
    equal(edge.evidence_json["candidate_count"]
          if "candidate_count" in edge.evidence_json else len(
              edge.evidence_json["candidates"]), 2)

    duplicated = (
        "if FLAG:\n"
        "    def dup():\n"
        "        return 1\n"
        "else:\n"
        "    def dup():\n"
        "        return 2\n\n"
        "def run():\n"
        "    dup()\n"
    )
    _, duplicate_edges, _ = make(duplicated)
    edge = duplicate_edges[-1]
    equal(edge.evidence_json["raw_callee"], "dup")
    equal(edge.confidence, Confidence.INFERRED)
    equal(len(edge.candidate_keys), 2)
    equal(edge.candidate_keys,
          tuple(sorted(edge.candidate_keys)))


def test_dynamic_and_unresolved() -> None:
    source = (
        "getattr(obj, 'f')()\n"
        "obj.f()\n"
        "factory()()\n"
    )
    _, edges, _ = make(source)
    by_raw = {edge.evidence_json["raw_callee"]: edge for edge in edges}
    equal(by_raw["getattr"].confidence, Confidence.UNRESOLVED)
    equal(by_raw["getattr"].reason, "dynamic_getattr")
    equal(by_raw["getattr(obj, 'f')"].confidence, Confidence.UNRESOLVED)
    equal(by_raw["getattr(obj, 'f')"].reason, "dynamic_callee")
    equal(by_raw["obj.f"].confidence, Confidence.UNRESOLVED)
    equal(by_raw["obj.f"].reason, "attribute_without_static_type")
    equal(by_raw["factory"].confidence, Confidence.UNRESOLVED)
    equal(by_raw["factory"].reason, "no_static_target")
    equal(by_raw["factory()"].confidence, Confidence.UNRESOLVED)
    equal(by_raw["factory()"].reason, "dynamic_callee")
    for edge in edges:
        equal(edge.target_semantic_key, None)
        equal(edge.candidate_keys, ())


def test_self_method_only() -> None:
    source = (
        "class C:\n"
        "    def m(self):\n"
        "        return self.helper()\n\n"
        "    def helper(self):\n"
        "        return 1\n\n"
        "    def other(self):\n"
        "        return self.missing()\n"
    )
    _, edges, _ = make(source)
    helper = one(edges, "self.helper")
    equal(helper.confidence, Confidence.RESOLVED)
    equal(helper.target_semantic_key, "app:C.helper:method")
    equal(helper.source_semantic_key, "app:C.m:method")
    missing = one(edges, "self.missing")
    equal(missing.confidence, Confidence.UNRESOLVED)
    equal(missing.reason, "no_static_target")

    duplicated = (
        "class C:\n"
        "    def m(self):\n"
        "        return self.helper()\n"
        "    if FLAG:\n"
        "        def helper(self):\n"
        "            return 1\n"
        "    else:\n"
        "        def helper(self):\n"
        "            return 2\n"
    )
    _, duplicate_edges, _ = make(duplicated)
    edge = one(duplicate_edges, "self.helper")
    equal(edge.confidence, Confidence.INFERRED)
    equal(len(edge.candidate_keys), 2)

    # An attribute on another object is never inferred from its name.
    source = (
        "class C:\n"
        "    def m(self, other):\n"
        "        return other.helper()\n"
    )
    _, edges, _ = make(source)
    equal(edges[0].confidence, Confidence.UNRESOLVED)
    equal(edges[0].reason, "attribute_without_static_type")


def test_relative_import_resolution() -> None:
    source = (
        "from .mod import local\n"
        "from ..target import target\n\n"
        "def run():\n"
        "    local()\n"
        "    target()\n"
    )
    _, edges, bindings = make(
        source, module="pkg.sub.app", path="src/pkg/sub/app.py",
        extra={"src/pkg/sub/mod.py": "def local():\n    return 1\n"})
    equal(len(edges), 2)
    by_raw = {edge.evidence_json["raw_callee"]: edge for edge in edges}
    equal(by_raw["local"].target_semantic_key,
          "pkg.sub.mod:local:function")
    equal(by_raw["local"].confidence, Confidence.RESOLVED)
    equal(by_raw["target"].target_semantic_key,
          "pkg.target:target:function")
    equal(by_raw["target"].confidence, Confidence.RESOLVED)
    equal(by_raw["local"].source_semantic_key, "pkg.sub.app:run:function")
    equal(bindings[0].target_module, "pkg.sub.mod")
    equal(bindings[1].target_module, "pkg.target")


def test_wildcard_conditional_and_ambiguous_imports() -> None:
    source = (
        "from pkg.mod import *\n"
        "g()\n"
        "if FLAG:\n"
        "    from pkg.other import h\n"
        "h()\n"
    )
    _, edges, bindings = make(source)
    by_raw = {edge.evidence_json["raw_callee"]: edge for edge in edges}
    equal(by_raw["g"].confidence, Confidence.UNRESOLVED)
    equal(by_raw["g"].reason, "wildcard_import")
    equal(by_raw["h"].confidence, Confidence.UNRESOLVED)
    equal(by_raw["h"].reason, "conditional_import")
    diagnostics = import_diagnostics(bindings)
    check(any(item["kind"] == "wildcard_import" for item in diagnostics))
    check(any(item["kind"] == "conditional_import" for item in diagnostics))

    # A module that is not in the index is an unresolved import, not a
    # resolved edge with a guessed module file.
    missing = "from package_that_does_not_exist import f\nf()\n"
    _, missing_edges, missing_bindings = make(missing)
    equal(missing_bindings[0].reason, "module_not_in_index")
    equal(missing_edges[0].confidence, Confidence.UNRESOLVED)
    equal(missing_edges[0].reason, "module_not_in_index")

    # Two indexed files for one module make the import target ambiguous.
    ambiguous_source = "from pkg.mod import f\nf()\n"
    _, ambiguous_edges, ambiguous_bindings = make(
        ambiguous_source,
        extra={"pkg/mod.py": "def f():\n    return 9\n"})
    equal(ambiguous_bindings[0].reason, "ambiguous_module_paths")
    equal(ambiguous_edges[0].confidence, Confidence.UNRESOLVED)
    equal(ambiguous_edges[0].reason, "ambiguous_import_target")


def main_entry() -> None:
    case("module_index", test_module_index)
    case("import_variants", test_import_variants)
    case("unique_resolved_and_node_key", test_unique_resolved_and_node_key)
    case("imported_module_attributes", test_imported_module_attributes)
    case("multiple_candidates_inferred", test_multiple_candidates_inferred)
    case("dynamic_and_unresolved", test_dynamic_and_unresolved)
    case("self_method_only", test_self_method_only)
    case("relative_import_resolution", test_relative_import_resolution)
    case("wildcard_conditional_ambiguous", test_wildcard_conditional_and_ambiguous_imports)
    main("U-RES import/call resolver")


if __name__ == "__main__":
    main_entry()
