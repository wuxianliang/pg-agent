"""C2: CPython codemap + Sitting Duck/duck_block_utils index."""
from __future__ import annotations

import hashlib
import tempfile
import uuid
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from cogcode.context import Codemap, Selection, SelectionEntry
from cogcode.context.codemap import (
    EXTENSION_VERSIONS, DuckContextIndex, build_codemap, open_index,
)
from tests.support.check import case, check, equal, main, raises

PYTHON = '''"""Example."""

def f(x: int) -> int:
    return x + 1

class C:
    def m(self) -> int:
        return 2
'''

JS = '''function g(x) {
  return x + 1;
}
class D {}
'''


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _selection(root: Path):
    py = root / "src" / "a.py"
    js = root / "src" / "b.js"
    return Selection(entries=(
        SelectionEntry("src/a.py", blob_sha256=_sha(py.read_bytes())),
        SelectionEntry("src/b.js", blob_sha256=_sha(js.read_bytes())),
    ))


def test_build_codemap():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        (root / "src").mkdir()
        (root / "src" / "a.py").write_text(PYTHON)
        (root / "src" / "b.js").write_text(JS)
        selection = _selection(root)
        codemap = build_codemap(root, selection)
        check(isinstance(codemap, Codemap))
        check(len(codemap.digest) == 64)
        python_symbols = [s for s in codemap.symbols if s.path == "src/a.py"]
        check(any(s.qualname == "f" and s.kind == "function" for s in python_symbols),
              [(s.qualname, s.kind) for s in python_symbols])
        check(any(s.qualname == "C" and s.kind == "class" for s in python_symbols),
              [(s.qualname, s.kind) for s in python_symbols])
        check(all(s.extractor == "cogcode" for s in python_symbols))
        js_symbols = [s for s in codemap.symbols if s.path == "src/b.js"]
        check(any(s.qualname == "g" for s in js_symbols),
              [(s.qualname, s.kind) for s in js_symbols])
        check(all(s.extractor == "sitting_duck" for s in js_symbols))
        # Same selection produces the same digest.
        again = build_codemap(root, selection)
        equal(again.digest, codemap.digest, "codemap deterministic")
        # Stale blob is a diagnostic, not silently accepted.
        (root / "src" / "a.py").write_text(PYTHON + "\n# changed\n")
        stale = build_codemap(root, selection)
        check(any(item.get("code") == "stale_blob" for item in stale.diagnostics),
              stale.diagnostics)


def test_duck_index():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        (root / "src").mkdir()
        (root / "src" / "a.py").write_text(PYTHON)
        (root / "src" / "b.js").write_text(JS)
        selection = _selection(root)
        codemap = build_codemap(root, selection)
        index_path = root / "context.duckdb"
        meta = DuckContextIndex(index_path).build(root, selection, codemap)
        equal(meta["extensions"], EXTENSION_VERSIONS)
        equal(meta["symbols"], len(codemap.symbols))
        check(meta["files"] == 2)
        check(index_path.is_file())
        con = open_index(index_path)
        try:
            equal(con.execute("SELECT count(*) FROM code_files").fetchone()[0], 2)
            equal(con.execute("SELECT count(*) FROM code_symbols").fetchone()[0],
                  len(codemap.symbols))
            blocks = con.execute("SELECT path, content FROM code_blocks ORDER BY path").fetchall()
            equal(len(blocks), 2)
            check(any("def f" in (content or "") for _, content in blocks), blocks)
            check(con.execute("SELECT count(*) FROM code_edges").fetchone()[0] >= 0)
        finally:
            con.close()


def main_() -> None:
    for name, fn in [("build_codemap", test_build_codemap),
                     ("duck_index", test_duck_index)]:
        case(name, fn)
    main("U-CTXCODEmap context codemap/index")


if __name__ == "__main__":
    main_()
